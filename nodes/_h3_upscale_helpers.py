"""Helpers for H3 Upscale Latent: sizes, the latent upscaler's forward pass, and the sound lock.

MiniMax H3 latents (ComfyUI core, comfy_extras/nodes_minimax_h3.py):

- video [B, 24, T, H/16, W/16], with T = 2 + 5k for 17k + 5 frames;
- audio [B, 32, 2, Ta], 40 latent frames a second;
- the two travel together as a NestedTensor (picture, sound).

The upscaler is a 3D convolution network trained on H3 latents (LBH-123-AI, weights Apache-2.0). Its layout and
normalization numbers are published with the weights; the forward pass below is written from that description and
reads the weights straight from the file's state dict, so no model class is needed. Pure torch: nothing here imports
ComfyUI, so the tests run without it.
"""

from __future__ import annotations

import re

import torch
import torch.nn.functional as F

VAE_SCALE = 16          # pixels per latent cell, both ways
PIXEL_MULTIPLE = 32     # H3 canvases are multiples of 32
FPS = 24
AUDIO_LATENT_FPS = 40
FRAME_PER_TOKEN = (1, 4, 4, 4, 4)
GROUPS = 32
EMBED_DIM = 64

# Per-channel statistics of H3 video latents, published with the upscaler weights. The network works on
# normalized latents: (x - mean) / std on the way in, x * std + mean on the way out.
LATENT_MEAN = (
    0.858090341091156, -0.9606591463088989, 1.0661640167236328, -0.5090325474739075,
    -0.2727581858634949, -1.3675414323806763, -0.2553254961967468, -0.26907554268836975,
    -0.5376840829849243, -0.0464097298681736, 0.6657370328903198, 0.19690127670764923,
    -0.5460608005523682, -0.4035342037677765, -0.23683024942874908, 0.25928452610969543,
    -0.30133944749832153, 0.211341992020607, -1.1206848621368408, 0.3581933379173279,
    -0.04225143790245056, 0.2604829967021942, 0.22864092886447906, 0.7056031823158264,
)
LATENT_STD = (
    1.2223774194717407, 1.2767263650894165, 1.6831774711608887, 1.7549455165863037,
    1.5636216402053833, 2.194143533706665, 0.9653137922286987, 1.0569885969161987,
    0.841948926448822, 0.7729952931404114, 1.8955937623977661, 0.946841835975647,
    0.7996809482574463, 0.44988900423049927, 0.7197399735450745, 0.6936293244361877,
    2.961095094680786, 2.7694199085235596, 3.0496184825897217, 2.1088054180145264,
    3.276226282119751, 3.1627357006073, 2.2816812992095947, 2.6127843856811523,
)

NOT_AN_UPSCALER = (
    "H3 Upscale Latent: {name} is not an H3 latent upscaler. Pick the MiniMax H3 latent upscaler file "
    "(minimax_h3_latent_upscaler_3d...safetensors) in models/latent_upscale_models."
)
NOT_H3 = (
    "H3 Upscale Latent needs a MiniMax H3 video latent: VAE Encode with the H3 video VAE, or the latent of an "
    "H3 node. This one is {shape}."
)


# ---------------------------------------------------------------- sizes

def frames_for_latent_t(latent_t: int) -> int:
    """Pixel frames held by a video latent T frames long (core's FRAME_PER_TOKEN pattern)."""
    return sum(FRAME_PER_TOKEN[k % 5] for k in range(int(latent_t)))


def audio_latent_t(frames: int) -> int:
    """Audio latent frames for a clip of `frames` pixel frames at 24fps, as core sizes it."""
    return round(frames / FPS * AUDIO_LATENT_FPS)


def target_size(width: int, height: int, short_edge: int) -> tuple[int, int]:
    """New pixel width and height with the short edge at `short_edge`, the shape kept, both multiples of 32.

    Never smaller than the input: a short edge at or under the clip's own keeps the clip's size.
    """
    short = min(width, height)
    if short_edge <= short:
        return width, height

    def fit(edge):
        return max(64, int(round(edge * short_edge / short / PIXEL_MULTIPLE)) * PIXEL_MULTIPLE)

    return max(width, fit(width)), max(height, fit(height))


def scale_label(width_in: int, height_in: int, width_out: int, height_out: int) -> float:
    """The scale the network is told: the mean of the two side ratios."""
    return (width_out / width_in + height_out / height_in) / 2.0


# ---------------------------------------------------------------- the network

def _strip_prefix(sd: dict) -> dict:
    if any(k.startswith("upscaler.") for k in sd):
        return {k[len("upscaler."):]: v for k, v in sd.items() if k.startswith("upscaler.")}
    return sd


def _blocks(sd: dict, side: str) -> list[tuple[str, str]]:
    """[(kind, prefix)] for in_blocks / out_blocks, in order. kind is "res" or "time"."""
    found = {}
    for key in sd:
        m = re.match(rf"{side}\.(\d+)\.", key)
        if m:
            found.setdefault(int(m.group(1)), set()).add(key[m.end():])
    out = []
    for index in sorted(found):
        names = found[index]
        prefix = f"{side}.{index}."
        if "in_layers.2.weight" in names:
            out.append(("res", prefix))
        elif "dwconv.weight" in names:
            out.append(("time", prefix))
        else:
            raise ValueError(f"unknown block {prefix} with {sorted(names)[:4]}")
    return out


def read_upscaler(sd: dict, name: str = "that file") -> dict:
    """Check a state dict is an H3 latent upscaler and return its weights with the block order."""
    sd = _strip_prefix(dict(sd))
    conv_in = sd.get("conv_in.weight")
    conv_out = sd.get("conv_out.weight")
    if conv_in is None or conv_out is None or conv_in.ndim != 5 or conv_in.shape[1] != len(LATENT_MEAN):
        raise ValueError(NOT_AN_UPSCALER.format(name=name))
    try:
        ins, outs = _blocks(sd, "in_blocks"), _blocks(sd, "out_blocks")
    except ValueError as exc:
        raise ValueError(NOT_AN_UPSCALER.format(name=name) + f" ({exc})") from None
    if not ins or not outs or "embed.0.weight" not in sd:
        raise ValueError(NOT_AN_UPSCALER.format(name=name))
    return {"sd": sd, "in": ins, "out": outs, "channels": int(conv_in.shape[0])}


def upscaler_bytes(net: dict) -> int:
    return sum(t.numel() * t.element_size() for t in net["sd"].values())


def _conv(x, sd, prefix, groups=1):
    w = sd[prefix + "weight"]
    pad = tuple(k // 2 for k in w.shape[2:])
    return F.conv3d(x, w, sd.get(prefix + "bias"), padding=pad, groups=groups)


def _norm(x, sd, prefix):
    return F.group_norm(x, GROUPS, sd[prefix + "weight"], sd[prefix + "bias"], eps=1e-5)


def _res_block(x, sd, p, emb):
    h = _conv(F.silu(_norm(x, sd, p + "in_layers.0.")), sd, p + "in_layers.2.")
    scale, shift = F.linear(F.silu(emb), sd[p + "emb_layers.1.weight"], sd[p + "emb_layers.1.bias"]).chunk(2, dim=1)
    h = _norm(h, sd, p + "out_norm.") * (1 + scale[..., None, None, None]) + shift[..., None, None, None]
    out = p + "out_layers.2." if (p + "out_layers.2.weight") in sd else p + "out_layers.3."
    h = _conv(F.silu(h), sd, out)
    skip = _conv(x, sd, p + "skip.") if (p + "skip.weight") in sd else x
    return skip + h


def _time_block(x, sd, p):
    h = F.silu(_norm(x, sd, p + "norm."))
    h = _conv(h, sd, p + "dwconv.", groups=x.shape[1])
    return x + _conv(h, sd, p + "pwconv.")


def _run_blocks(x, net, side, emb):
    sd = net["sd"]
    for kind, prefix in net[side]:
        x = _res_block(x, sd, prefix, emb) if kind == "res" else _time_block(x, sd, prefix)
    return x


def upscale_video_latent(net: dict, video: torch.Tensor, size_hw: tuple[int, int], scale: float,
                         device=None, dtype=None) -> torch.Tensor:
    """Enlarge a [B, 24, T, h, w] H3 video latent to [B, 24, T, H, W] with the upscaler network.

    The weights move to `device`/`dtype` for the run only; the result comes back on the input's device and dtype.
    """
    if video.ndim != 5 or video.shape[1] != len(LATENT_MEAN):
        raise ValueError(NOT_H3.format(shape=list(video.shape)))
    device = device or video.device
    dtype = dtype or torch.float32
    sd = {k: v.to(device=device, dtype=dtype) for k, v in net["sd"].items()}
    run = dict(net, sd=sd)
    mean = torch.tensor(LATENT_MEAN, device=device, dtype=dtype).view(1, -1, 1, 1, 1)
    std = torch.tensor(LATENT_STD, device=device, dtype=dtype).view(1, -1, 1, 1, 1)
    try:
        with torch.inference_mode():
            x = (video.to(device=device, dtype=dtype) - mean) / std
            emb = torch.tensor([[scale - 1.0]], device=device, dtype=dtype)
            emb = F.linear(F.silu(F.linear(emb, sd["embed.0.weight"], sd["embed.0.bias"])),
                           sd["embed.2.weight"], sd["embed.2.bias"]).expand(x.shape[0], -1)
            x = _conv(x, sd, "conv_in.")
            x = _run_blocks(x, run, "in", emb)
            x = F.interpolate(x, size=(x.shape[2], size_hw[0], size_hw[1]), mode="trilinear", align_corners=False)
            x = _run_blocks(x, run, "out", emb)
            x = _conv(F.silu(_norm(x, sd, "norm_out.")), sd, "conv_out.")
            out = (x * std + mean).to(device=video.device, dtype=video.dtype)
    finally:
        del sd, run
    return out


def activation_bytes(net: dict, video_shape, size_hw, dtype_bytes: int) -> int:
    """A rough peak for one run: a few full-size activations at the network's width."""
    b, _, t, _, _ = video_shape
    return 4 * b * net["channels"] * t * size_hw[0] * size_hw[1] * dtype_bytes


# ---------------------------------------------------------------- sound

def fit_waveform(waveform: torch.Tensor, samples: int) -> torch.Tensor:
    """[1, 2, L] cut or padded with real silence to exactly `samples` samples. Mono becomes two channels."""
    wave = waveform[:1].float()
    if wave.ndim == 2:
        wave = wave.unsqueeze(0)
    if wave.shape[1] == 1:
        wave = wave.expand(-1, 2, -1)
    elif wave.shape[1] > 2:
        wave = wave[:, :2]
    if wave.shape[-1] >= samples:
        return wave[..., :samples].contiguous()
    return F.pad(wave, (0, samples - wave.shape[-1]))


def fit_audio_latent(latent: torch.Tensor, frames: int) -> torch.Tensor:
    """An audio latent cut to `frames`, or lengthened by repeating its last frame (a zero frame is not silence)."""
    have = latent.shape[-1]
    if have >= frames:
        return latent[..., :frames]
    if have == 0:
        raise ValueError("H3 Upscale Latent: the audio VAE returned no sound for that clip.")
    return torch.cat([latent, latent[..., -1:].expand(*latent.shape[:-1], frames - have)], dim=-1)


def sound_lock_masks(video: torch.Tensor, audio: torch.Tensor, lock: bool) -> tuple[torch.Tensor, torch.Tensor]:
    """noise_mask halves: ones = the sampler may change it, zeros = kept exactly as it is."""
    video_mask = torch.ones((1, 1) + tuple(video.shape[2:]), dtype=torch.float32)
    audio_mask = (torch.zeros if lock else torch.ones)((1, 1) + tuple(audio.shape[2:]), dtype=torch.float32)
    return video_mask, audio_mask
