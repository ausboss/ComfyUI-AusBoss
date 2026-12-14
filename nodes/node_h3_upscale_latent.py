"""H3 Upscale Latent 🆎: an H3 clip's latent made bigger for a second pass, with its own sound kept."""

from __future__ import annotations

import os

import torch

from . import _h3_upscale_helpers as h3

FOLDER = "latent_upscale_models"
NO_FILE = (
    "H3 Upscale Latent: no upscaler file in models/latent_upscale_models. Download "
    "minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors into that folder and refresh."
)
SOUND_NEEDS_VAE = (
    "H3 Upscale Latent: the audio input needs audio_vae too, the H3 audio VAE that encodes the sound."
)

_CACHE: dict = {}


def _model_files() -> list[str]:
    try:
        import folder_paths

        names = folder_paths.get_filename_list(FOLDER)
    except Exception:
        return []
    return [n for n in names if os.path.splitext(n)[1].lower() in (".safetensors", ".pt", ".pth", ".ckpt", ".bin")]


def _load(name: str) -> dict:
    """The upscaler's weights, read once per file and kept on the CPU between runs."""
    import comfy.utils
    import folder_paths

    path = folder_paths.get_full_path(FOLDER, name) if name else None
    if not path:
        raise ValueError(NO_FILE)
    key = (path, os.path.getmtime(path))
    if key not in _CACHE:
        _CACHE.clear()
        sd = comfy.utils.load_torch_file(path, safe_load=True)
        if isinstance(sd, dict) and isinstance(sd.get("model"), dict):
            sd = sd["model"]
        _CACHE[key] = h3.read_upscaler(sd, name)
    return _CACHE[key]


def _split(latent) -> tuple[torch.Tensor, torch.Tensor | None]:
    """(video, audio or None) from a plain H3 video latent or an H3 picture-and-sound latent."""
    samples = latent.get("samples") if isinstance(latent, dict) else None
    if getattr(samples, "is_nested", False):
        parts = samples.unbind()
        video = parts[0]
        audio = parts[1] if len(parts) > 1 else None
    else:
        video, audio = samples, None
    if not isinstance(video, torch.Tensor) or video.ndim != 5 or video.shape[1] != len(h3.LATENT_MEAN):
        shape = list(video.shape) if isinstance(video, torch.Tensor) else type(samples).__name__
        raise ValueError(h3.NOT_H3.format(shape=shape))
    return video, audio


def _encode_sound(audio_vae, waveform: torch.Tensor, sample_rate: int, audio_t: int) -> torch.Tensor:
    import comfy.audio

    vae_rate = int(getattr(audio_vae, "audio_sample_rate", 32000))
    if int(sample_rate) != vae_rate:
        waveform = comfy.audio.resample(waveform, int(sample_rate), vae_rate)
    wave = h3.fit_waveform(waveform, round(audio_t * vae_rate / h3.AUDIO_LATENT_FPS))
    encoded = audio_vae.encode(wave.movedim(1, -1))
    return h3.fit_audio_latent(encoded, audio_t)


class AusBossH3UpscaleLatent:
    CATEGORY = "🆎 AusBoss/Video"
    DESCRIPTION = (
        "Makes a MiniMax H3 clip bigger for a second pass, in the latent. Feed it the clip's frames through VAE "
        "Encode and pick the short edge you want, and it enlarges the latent with the H3 latent upscaler, keeping "
        "the shape. Plug in the clip's sound and the audio VAE and the sound is locked: the sampler redraws the "
        "picture and leaves the sound exactly as it was, so the mouths stay in sync. Width, height and frames come "
        "out ready for the H3 conditioning node. Run the sampler at a low denoise, such as 0.3."
    )
    SEARCH_ALIASES = [
        "h3 upscale",
        "latent upscale",
        "minimax upscale",
        "second pass",
        "regenerate",
        "hires fix video",
        "keep sound",
        "audio sync",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        files = _model_files()
        return {
            "required": {
                "latent": (
                    "LATENT",
                    {"tooltip": "The clip's latent: its frames through VAE Encode with the H3 video VAE, or "
                                "the latent of an H3 node."},
                ),
                "upscale_model": (
                    files or ["(no file in models/latent_upscale_models)"],
                    {"tooltip": "The MiniMax H3 latent upscaler, from models/latent_upscale_models."},
                ),
                "short_edge": (
                    "INT",
                    {"default": 1088, "min": 256, "max": 4096, "step": 32,
                     "tooltip": "The short edge of the bigger clip in pixels. The long edge follows the "
                                "clip's shape; both end on a multiple of 32. At or under the clip's own short "
                                "edge, the size stays as it is."},
                ),
            },
            "optional": {
                "audio": (
                    "AUDIO",
                    {"tooltip": "The clip's sound. It is fitted to the clip's length and locked, so the "
                                "second pass keeps it exactly. Needs audio_vae."},
                ),
                "audio_vae": (
                    "VAE",
                    {"tooltip": "The H3 audio VAE. With no audio plugged in, the clip gets locked silence."},
                ),
            },
        }

    RETURN_TYPES = ("LATENT", "INT", "INT", "INT")
    RETURN_NAMES = ("latent", "width", "height", "frames")
    OUTPUT_TOOLTIPS = (
        "The bigger picture-and-sound latent, sound locked, for KSampler at a low denoise.",
        "The new width in pixels, for the H3 conditioning node.",
        "The new height in pixels, for the H3 conditioning node.",
        "The clip's frame count, for the H3 conditioning node's length.",
    )
    FUNCTION = "upscale"

    def upscale(self, latent, upscale_model, short_edge, audio=None, audio_vae=None):
        import comfy.model_management as mm
        import comfy.nested_tensor

        if audio is not None and audio_vae is None:
            raise ValueError(SOUND_NEEDS_VAE)
        video, audio_half = _split(latent)
        b, _, t, h, w = video.shape
        width, height = w * h3.VAE_SCALE, h * h3.VAE_SCALE
        new_w, new_h = h3.target_size(width, height, int(short_edge))
        frames = h3.frames_for_latent_t(t)
        audio_t = audio_half.shape[-1] if audio_half is not None else h3.audio_latent_t(frames)

        if (new_w, new_h) != (width, height):
            net = _load(upscale_model if upscale_model in _model_files() else "")
            device = mm.get_torch_device()
            dtype = torch.float16 if device.type == "cuda" else torch.float32
            size = (new_h // h3.VAE_SCALE, new_w // h3.VAE_SCALE)
            need = h3.upscaler_bytes(net) + h3.activation_bytes(net, video.shape, size, 2 if dtype == torch.float16 else 4)
            mm.free_memory(need, device)
            out = h3.upscale_video_latent(net, video, size, h3.scale_label(width, height, new_w, new_h),
                                          device=device, dtype=dtype)
            mm.soft_empty_cache()
            video = out.to(mm.intermediate_device())
            print(f"[AusBoss] H3 Upscale Latent: {width}x{height} -> {new_w}x{new_h}, {frames} frames")

        lock = True
        if audio is not None:
            sound = _encode_sound(audio_vae, audio["waveform"], audio["sample_rate"], audio_t)
        elif audio_half is not None:
            sound = audio_half
        elif audio_vae is not None:
            silence = torch.zeros(1, 2, 1)
            sound = _encode_sound(audio_vae, silence, int(getattr(audio_vae, "audio_sample_rate", 32000)), audio_t)
        else:
            sound, lock = torch.zeros(b, 32, 2, audio_t), False
        sound = sound.to(device=video.device, dtype=video.dtype)
        if sound.shape[0] != b:
            sound = sound[:1].expand(b, -1, -1, -1).contiguous()

        video_mask, audio_mask = h3.sound_lock_masks(video, sound, lock)
        result = {
            "samples": comfy.nested_tensor.NestedTensor((video, sound)),
            "noise_mask": comfy.nested_tensor.NestedTensor((video_mask, audio_mask)),
        }
        return (result, new_w, new_h, frames)


NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_H3UpscaleLatent": AusBossH3UpscaleLatent}
NODE_DISPLAY_NAME_MAPPINGS = {"AUSBOSS_NODES_H3UpscaleLatent": "H3 Upscale Latent 🆎"}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
