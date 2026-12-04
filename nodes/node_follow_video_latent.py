"""Follow Video Latent 🆎."""

from __future__ import annotations

import torch

from ._follow_video_latent_helpers import (
    FOLLOW_LEVELS,
    fit_frames,
    frames_needed,
    held_steps,
    level_strength,
)


def _nested():
    import comfy.nested_tensor

    return comfy.nested_tensor.NestedTensor


def _resize(images, width, height):
    """Frames to the latent's pixel size, the middle cut to its shape first. Frames already that size pass as they
    are. Others resize in float with antialiasing: ComfyUI's lanczos rounds every frame down to 8 bit on the CPU,
    which took seconds a piece and darkened the held frames a little at every join."""
    if int(images.shape[1]) == int(height) and int(images.shape[2]) == int(width):
        return images
    samples = images.movedim(-1, 1)
    old_w, old_h = int(samples.shape[-1]), int(samples.shape[-2])
    old_aspect, new_aspect = old_w / old_h, width / height
    x = y = 0
    if old_aspect > new_aspect:
        x = round((old_w - old_w * (new_aspect / old_aspect)) / 2)
    elif old_aspect < new_aspect:
        y = round((old_h - old_h * (old_aspect / new_aspect)) / 2)
    samples = samples.narrow(-2, y, old_h - y * 2).narrow(-1, x, old_w - x * 2)
    out = []
    for chunk in samples.split(16):  # a piece at a time keeps the float copy small
        out.append(torch.nn.functional.interpolate(chunk.float(), size=(int(height), int(width)), mode="bicubic",
                                                   antialias=True, align_corners=False).clamp_(0.0, 1.0))
    return torch.cat(out).movedim(1, -1).to(images.dtype)


def _keep_cells(keep, width, height):
    """One keep mask for the whole latent: white anywhere in any frame, averaged down to the latent's cells."""
    import comfy.utils

    mask = keep.reshape((-1,) + tuple(keep.shape[-2:])).float().amax(0, keepdim=True)
    return comfy.utils.common_upscale(mask[:, None], width, height, "area", "center")[0, 0].clamp(0.0, 1.0)


class AusBossFollowVideoLatent:
    CATEGORY = "🆎 AusBoss/Video"
    DESCRIPTION = (
        "Makes a MiniMax H3 video follow the moves and timing of a clip you "
        "already have. Put it between the empty video latent and the sampler, "
        "and give it the clip's frames. At every step a little of the clip is "
        "mixed back in, so a person swap stays on the beat. Normal is the "
        "right pick for most clips; Close follows tighter but the original "
        "person can come back; Custom lets you set the strength yourself. Off "
        "passes the latent through unchanged, for edits that should not copy "
        "the clip's moves."
    )
    SEARCH_ALIASES = [
        "follow video",
        "follow clip",
        "motion lock",
        "video to video",
        "video latent",
        "person swap timing",
        "h3",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "latent": ("LATENT", {"tooltip": "The empty MiniMax H3 video latent that would go to the sampler."}),
                "vae": ("VAE", {"tooltip": "The MiniMax H3 video VAE."}),
                "frames": ("IMAGE", {"tooltip": "The clip to follow, as frames. Only as many as the video needs are used."}),
                "follow": (
                    list(FOLLOW_LEVELS),
                    {
                        "default": "normal",
                        "tooltip": "How closely to follow the clip. Normal suits most clips. Close follows tighter, "
                        "but the original person can come back. Custom shows the strength. Off changes nothing.",
                    },
                ),
            },
            "optional": {
                "strength": (
                    "FLOAT",
                    {
                        "default": 0.98,
                        "min": 0.9,
                        "max": 1.0,
                        "step": 0.001,
                        "tooltip": "Used when Follow is custom. How much of each step is new video: 1 = off, "
                        "0.98 = normal. Lower follows tighter; below 0.96 the original person comes back.",
                    },
                ),
                "hold_frames": (
                    "IMAGE",
                    {
                        "lazy": True,
                        "tooltip": "Frames to keep as they are at the start, such as the end of the last piece in a "
                        "long video. Leave empty to keep none.",
                    },
                ),
                "hold": (
                    "BOOLEAN",
                    {
                        "default": True,
                        "forceInput": True,
                        "tooltip": "Wire a switch here to turn Hold frames on and off from elsewhere in the graph.",
                    },
                ),
                "keep": (
                    "MASK",
                    {
                        "tooltip": "White areas stay exactly as in the clip, such as the original half of a "
                        "side-by-side frame. The rest follows the Follow setting; custom at 1 makes it all new.",
                    },
                ),
            },
        }

    RETURN_TYPES = ("LATENT",)
    RETURN_NAMES = ("latent",)
    OUTPUT_TOOLTIPS = ("The latent for the sampler, carrying your clip and how closely to follow it.",)
    FUNCTION = "follow_video"

    def check_lazy_status(self, hold=True, follow="normal", **kwargs):
        # Hold frames are read only when they are used; they may come from a
        # branch that only runs then. An unwired input is absent from kwargs
        # (asking for it would fail the run); a wired one not run yet is None.
        wired_not_run = "hold_frames" in kwargs and kwargs["hold_frames"] is None
        return ["hold_frames"] if hold and follow != "off" and wired_not_run else []

    def follow_video(self, latent, vae, frames, follow, strength=0.98, hold_frames=None, hold=True, keep=None):
        if follow == "off":
            return (latent,)
        amount = level_strength(follow, strength)
        holding = bool(hold) and hold_frames is not None and int(hold_frames.shape[0]) > 0
        if amount >= 1.0 and not holding and keep is None:
            return (latent,)
        samples = latent["samples"]
        if not getattr(samples, "is_nested", False):
            raise ValueError("Follow Video Latent works on a MiniMax H3 audio and video latent.")
        video, audio = samples.unbind()
        if int(video.shape[0]) != 1:
            raise ValueError("Follow Video Latent makes one video at a time: set the latent's batch size to 1.")
        steps, height, width = int(video.shape[2]), int(video.shape[3]), int(video.shape[4])
        count = frames_needed(steps)
        clip = _resize(fit_frames(frames, count), width * 16, height * 16)
        held = 0
        if holding:
            if clip.untyped_storage().data_ptr() == frames.untyped_storage().data_ptr():
                clip = clip.clone()  # frames that passed as they are still belong to the loader: write into a copy
            kept = min(int(hold_frames.shape[0]), count)
            clip[:kept] = _resize(hold_frames[:kept, :, :, :3], width * 16, height * 16).to(clip)
            held = held_steps(steps, kept)
        encoded = vae.encode(clip)
        if tuple(encoded.shape[1:]) != tuple(video.shape[1:]):
            raise ValueError(
                f"Follow Video Latent: the clip encoded to {tuple(encoded.shape[1:])}, but the latent is "
                f"{tuple(video.shape[1:])}. Use the MiniMax H3 video VAE and a latent from the H3 empty latent node "
                "(its length has to be 17 x k + 5 frames)."
            )
        encoded = encoded[:1].to(video)
        video_mask = torch.full((1, 1, steps, height, width), float(amount), device=encoded.device, dtype=torch.float32)
        video_mask[:, :, :held] = 0.0
        if keep is not None:
            video_mask *= 1.0 - _keep_cells(keep, width, height).to(video_mask)
        audio_mask = torch.ones((1, 1) + tuple(audio.shape[2:]), device=audio.device, dtype=torch.float32)
        nested = _nested()
        out = latent.copy()
        out["samples"] = nested((encoded, audio))
        out["noise_mask"] = nested((video_mask, audio_mask))
        return (out,)


NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_FollowVideoLatent": AusBossFollowVideoLatent}
NODE_DISPLAY_NAME_MAPPINGS = {"AUSBOSS_NODES_FollowVideoLatent": "Follow Video Latent 🆎"}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
