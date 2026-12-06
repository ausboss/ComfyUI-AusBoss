"""Upscale with SeedVR2, through ComfyUI's own SeedVR2 nodes.

The same chain the released SeedVR2 boxes in AusBoss workflows wire by
hand: the picture is brought to SeedVR2's working size, cleaned up in one
step, its colours set back to the picture's, and then brought to the exact
size asked for. Nothing of ComfyUI's nodes is copied; they are called.

A clip (``video=True``) goes through the same chain as one video, the way
SeedVR2 was trained: its frames are encoded together, sampled in pieces of
time that fit the card (ComfyUI's Split / Merge SeedVR2 Latents, which blend
the pieces where they meet), and decoded together, so detail holds still
from frame to frame instead of being guessed again for every frame.

SeedVR2's VAE puts every frame it encodes on the card at once, so a clip
longer than the card holds is worked on in windows of frames that overlap
and are blended where they meet.
"""

from __future__ import annotations

import inspect

import torch

from . import _upscale_methods as methods
from ._resize_helpers import resample_batch
from ._upscale_classic import rgb
from .node_tiled_upscale import _core_nodes

TILES = {"tile_size": 512, "overlap": 128, "temporal_size": 4096, "temporal_overlap": 8}
# A clip: the VAE works through 64 frames at a time, as ComfyUI's own SeedVR2
# video template does, and the sampled pieces of time share 2 latent frames
# (8 frames of the clip), blended where they meet.
CLIP_TILES = {**TILES, "temporal_size": 64}
# Sampled pieces of time share up to this many latent frames. ComfyUI's merge
# keeps the outer thirds of a shared stretch as context and blends the middle,
# so it takes 5 to blend one frame and 2 only switches from one piece to the
# next. Kept under a third of a piece, so a small card does not sample the
# same frames many times.
CLIP_OVERLAP = 5
# The clip's own pixels may take this share of the card's memory while the VAE
# encodes them; a longer clip goes in windows of frames.
CLIP_MEMORY_SHARE = 0.25
# Windows hold at least this many frames (4n+1) and share WINDOW_OVERLAP.
MIN_WINDOW = 21
WINDOW_OVERLAP = 8
SAMPLER = {"steps": 1, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}
NEEDS_CORE = (
    "Upscale could not find ComfyUI's SeedVR2 nodes ({missing}). "
    "Update ComfyUI, or pick another upscaler."
)
VIDEO_NEEDS_CORE = (
    "Upscale: Video needs ComfyUI 0.28.0 or newer, which can split a clip's time for SeedVR2 "
    "({missing}). Update ComfyUI, or turn Video off."
)

_cache: dict = {}


def call(node_class, method: str, **inputs) -> tuple:
    """Run one of ComfyUI's nodes, old style or new style, and return its outputs."""
    if isinstance(inspect.getattr_static(node_class, method, None), (classmethod, staticmethod)):
        answer = getattr(node_class, method)(**inputs)
    else:
        answer = getattr(node_class(), method)(**inputs)
    return tuple(answer.result) if hasattr(answer, "result") else tuple(answer)


def release() -> None:
    """Forget the loaded SeedVR2 model and VAE."""
    _cache.clear()


def _chain(video: bool = False) -> dict:
    """ComfyUI's nodes the chain calls, each named once so the contract test sees it.
    The two that split and join a clip's time are needed only for a clip."""
    core = _core_nodes()
    found = {
        "UNETLoader": core.get("UNETLoader"),
        "VAELoader": core.get("VAELoader"),
        "SeedVR2Preprocess": core.get("SeedVR2Preprocess"),
        "VAEEncodeTiled": core.get("VAEEncodeTiled"),
        "SeedVR2Conditioning": core.get("SeedVR2Conditioning"),
        "KSampler": core.get("KSampler"),
        "VAEDecodeTiled": core.get("VAEDecodeTiled"),
        "SeedVR2PostProcessing": core.get("SeedVR2PostProcessing"),
        "SeedVR2TemporalChunk": core.get("SeedVR2TemporalChunk"),
        "SeedVR2TemporalMerge": core.get("SeedVR2TemporalMerge"),
    }
    clip_only = ("SeedVR2TemporalChunk", "SeedVR2TemporalMerge")
    missing = [name for name, node in found.items() if node is None and (video or name not in clip_only)]
    if missing:
        text = VIDEO_NEEDS_CORE if all(name in clip_only for name in missing) else NEEDS_CORE
        raise RuntimeError(text.format(missing=", ".join(missing)))
    return found


def _models(core: dict, filename: str, vae: str):
    key = (filename, vae)
    if _cache.get("key") != key:
        _cache.clear()
        model = call(core["UNETLoader"], "load_unet", unet_name=filename, weight_dtype="default")[0]
        loaded_vae = call(core["VAELoader"], "load_vae", vae_name=vae)[0]
        _cache.update(key=key, model=model, vae=loaded_vae)
    return _cache["model"], _cache["vae"]


def _sample(core: dict, model, latent: dict, seed: int) -> dict:
    positive, negative = call(core["SeedVR2Conditioning"], "execute", model=model, vae_conditioning=latent)[:2]
    return call(core["KSampler"], "sample", model=model, seed=int(seed), positive=positive, negative=negative,
                latent_image=latent, **SAMPLER)[0]


def _split(core: dict, latent: dict, overlap: int):
    return call(core["SeedVR2TemporalChunk"], "execute", latent=latent, temporal_overlap=overlap,
                chunking_mode={"chunking_mode": "auto"})[:2]


def _sample_clip(core: dict, model, latent: dict, seed: int) -> dict:
    """Sample a clip's latent in pieces of time that fit the card, then join them."""
    pieces, overlap = _split(core, latent, 0)
    if len(pieces) > 1:
        size = int(pieces[0]["samples"].shape[2])
        pieces, overlap = _split(core, latent, min(CLIP_OVERLAP, max(1, size // 3)))
    mm = _mm()
    sampled = []
    for piece in pieces:
        if mm:
            mm.throw_exception_if_processing_interrupted()
        sampled.append(_sample(core, model, piece, seed))
    if len(sampled) == 1:
        return sampled[0]
    return call(core["SeedVR2TemporalMerge"], "execute", latents=sampled, temporal_overlap=[int(overlap)])[0]


def _mm():
    try:
        import comfy.model_management as mm
    except ImportError:
        return None
    return mm


def window_size(frames: int, work_h: int, work_w: int, card_bytes: int | None, value_bytes: int = 2) -> int:
    """How many frames of a clip go to the card at once (4n+1, at least
    MIN_WINDOW): all of them when they fit in CLIP_MEMORY_SHARE of it."""
    if not card_bytes or card_bytes <= 0:
        return frames
    fit = int(card_bytes * CLIP_MEMORY_SHARE) // max(1, work_h * work_w * 3 * value_bytes)
    fit = max(MIN_WINDOW, (fit - 1) // 4 * 4 + 1)
    return frames if frames <= fit else fit


def windows(frames: int, size: int, overlap: int = WINDOW_OVERLAP) -> list[tuple[int, int]]:
    """The windows of frames [start, end) a clip is worked on in, each sharing
    at least ``overlap`` frames with the next; one window when it fits."""
    if frames <= size:
        return [(0, frames)]
    overlap = min(overlap, size // 2)
    starts = list(range(0, frames - size, size - overlap)) + [frames - size]
    return [(start, start + size) for start in starts]


def blend_weights(spans: list[tuple[int, int]], at: int) -> torch.Tensor:
    """Per-frame weights of window ``at``: rising across what it shares with the
    window before and falling across what it shares with the next, so each
    shared frame fades from one window into the other."""
    start, end = spans[at]
    weights = torch.ones(end - start)
    if at > 0 and spans[at - 1][1] > start:
        shared = spans[at - 1][1] - start
        weights[:shared] = torch.arange(1, shared + 1) / (shared + 1)
    if at + 1 < len(spans) and spans[at + 1][0] < end:
        shared = end - spans[at + 1][0]
        weights[-shared:] = torch.minimum(weights[-shared:], torch.arange(shared, 0, -1) / (shared + 1))
    return weights


def _card_bytes() -> int | None:
    mm = _mm()
    if mm is None:
        return None
    try:
        return int(mm.get_total_memory(mm.get_torch_device()))
    except Exception:
        return None


def _value_bytes(loaded_vae) -> int:
    """Bytes per pixel value the VAE takes the frames in; 4 when it does not say."""
    dtype = getattr(loaded_vae, "vae_dtype", None)
    if not isinstance(dtype, torch.dtype) or not dtype.is_floating_point:
        return 4
    return max(2, torch.finfo(dtype).bits // 8)


def _one_pass(core: dict, model, loaded_vae, resized: torch.Tensor, seed: int, color_fix: str, video: bool):
    """The chain on frames already at SeedVR2's working size."""
    tiles = CLIP_TILES if video else TILES
    prepared = call(core["SeedVR2Preprocess"], "execute", resized_images=resized)[0]
    latent = call(core["VAEEncodeTiled"], "encode", vae=loaded_vae, pixels=prepared, **tiles)[0]
    del prepared
    sampled = _sample_clip(core, model, latent, seed) if video else _sample(core, model, latent, seed)
    del latent
    decoded = call(core["VAEDecodeTiled"], "decode", vae=loaded_vae, samples=sampled, **tiles)[0]
    fixed = call(core["SeedVR2PostProcessing"], "execute", images=decoded, original_resized_images=resized,
                 color_correction_method=color_fix)[0]
    del decoded
    return rgb(fixed)


def run_seedvr2(image: torch.Tensor, filename: str, height: int, width: int, *, vae: str, seed: int,
                color_fix: str = "lab", video: bool = False, **_) -> torch.Tensor:
    """Clean up and enlarge ``image`` with SeedVR2 to exactly height x width.
    With ``video`` the batch is one clip's frames, worked on together."""
    core = _chain(video)
    model, loaded_vae = _models(core, filename, vae)
    work_h, work_w = methods.seedvr2_work_size(height, width)
    resized = resample_batch(rgb(image), work_w, work_h, "lanczos").clamp(0.0, 1.0)
    frames = int(resized.shape[0])
    size = window_size(frames, work_h, work_w, _card_bytes(), _value_bytes(loaded_vae)) if video else frames
    spans = windows(frames, size)
    if len(spans) == 1:
        fixed = _one_pass(core, model, loaded_vae, resized, seed, color_fix, video)
        return resample_batch(fixed, width, height, "lanczos").clamp(0.0, 1.0)

    print(f"[AusBoss] Upscale: SeedVR2 works on this clip in {len(spans)} windows of {size} frames.")
    mm = _mm()
    out = torch.zeros((frames, height, width, 3), dtype=torch.float32)
    total = torch.zeros(frames)
    for at, (start, end) in enumerate(spans):
        if mm:
            mm.throw_exception_if_processing_interrupted()
        fixed = _one_pass(core, model, loaded_vae, resized[start:end], seed, color_fix, video)
        part = resample_batch(fixed, width, height, "lanczos").clamp(0.0, 1.0).cpu()
        del fixed
        weights = blend_weights(spans, at)
        out[start:end] += part * weights.view(-1, 1, 1, 1)
        total[start:end] += weights
        del part
    return (out / total.view(-1, 1, 1, 1)).clamp(0.0, 1.0)


methods.wire("seedvr2", run_seedvr2)
