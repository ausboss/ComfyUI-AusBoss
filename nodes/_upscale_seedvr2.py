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
longer than the card (or the computer's memory) holds is worked on in
windows of frames that overlap and are blended where they meet. A window
that still runs out of card memory is tried again in smaller windows.
"""

from __future__ import annotations

import inspect
import os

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
# keeps the outer thirds of a shared stretch as context and fades across the
# middle: 5 fades over one frame and 3 over half of one, while 4, 2 and 1 only
# switch from one piece to the next (see clip_overlap).
CLIP_OVERLAP = 5
# The clip's own pixels may take this share of the card's memory while the VAE
# encodes them, and no more than CARD_FREE_SHARE of what is free on it; a
# longer clip goes in windows of frames.
CLIP_MEMORY_SHARE = 0.25
CARD_FREE_SHARE = 0.5
# A window's frames are held in memory about this many times over as float32
# (the resized frames, the decoded ones, the colour-fixed ones, the enlarged
# ones), and may take RAM_FREE_SHARE of the memory left after the result.
RAM_COPIES = 4
RAM_FREE_SHARE = 0.5
# Windows hold at least this many frames (4n+1) and share WINDOW_OVERLAP. A
# window that runs out of card memory is retried at half its size, down to
# SMALLEST_WINDOW.
MIN_WINDOW = 21
SMALLEST_WINDOW = 5
WINDOW_OVERLAP = 8
SAMPLER = {"steps": 1, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}
NEEDS_CORE = (
    "Upscale could not find ComfyUI's SeedVR2 nodes ({missing}). "
    "SeedVR2 needs ComfyUI 0.28.0 or newer: update ComfyUI, or pick another upscaler."
)
VIDEO_NEEDS_CORE = (
    "Upscale: Video needs ComfyUI 0.28.0 or newer, which can split a clip's time for SeedVR2 "
    "({missing}). Update ComfyUI, or turn Video off."
)

# ComfyUI's own SeedVR2 files carry the model's two fixed prompts as these
# two tensors. The SeedVR2 files made for another node pack hold the same
# model without them, so ComfyUI does not know the file. The prompts are the
# same in every SeedVR2 file, so they are borrowed from one that has them.
CONDITIONING = ("positive_conditioning", "negative_conditioning")
COMFY_SEEDVR2 = "https://huggingface.co/Comfy-Org/SeedVR2/tree/main/diffusion_models"
NEEDS_CONDITIONING = (
    "Upscale: {name} is a SeedVR2 file made for another SeedVR2 node pack. It leaves out two small "
    "pieces that ComfyUI's own SeedVR2 needs, and those come from ComfyUI's SeedVR2 files. Put any "
    "file from " + COMFY_SEEDVR2 + " in models/diffusion_models and this one works too, or pick "
    "that file instead."
)

_cache: dict = {}
_borrowed: dict = {}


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
        model = _load_model(core, filename)
        loaded_vae = call(core["VAELoader"], "load_vae", vae_name=vae)[0]
        _cache.update(key=key, model=model, vae=loaded_vae)
    return _cache["model"], _cache["vae"]


def _missing_conditioning(path: str) -> list[str]:
    """The prompt tensors a SeedVR2 safetensors file leaves out (none for any other file)."""
    if not str(path).lower().endswith(".safetensors"):
        return []
    header = methods._header(path)
    if not header:
        return []
    return [key for key in CONDITIONING if key not in header]


def _conditioning_from_another_file(skip: str) -> dict | None:
    """The two prompt tensors, read from any SeedVR2 file in diffusion_models that has them."""
    if _borrowed:
        return dict(_borrowed)
    from safetensors import safe_open

    folders = methods._folders()
    for name in methods.METHODS["seedvr2"].files():
        path = folders.get_full_path("diffusion_models", name)
        if not path or os.path.abspath(path) == os.path.abspath(skip) or _missing_conditioning(path):
            continue
        if not str(path).lower().endswith(".safetensors"):
            continue
        try:
            with safe_open(path, framework="pt", device="cpu") as handle:
                found = {key: handle.get_tensor(key).clone() for key in CONDITIONING}
        except Exception:
            continue
        _borrowed.update(found)
        return dict(found)
    return None


def _load_model(core: dict, filename: str):
    """Load a SeedVR2 file through ComfyUI, giving one made for another node pack
    the two prompt tensors it leaves out."""
    try:
        path = methods._folders().get_full_path("diffusion_models", filename)
    except ImportError:
        path = None
    missing = _missing_conditioning(path) if path else []
    if not missing:
        return call(core["UNETLoader"], "load_unet", unet_name=filename, weight_dtype="default")[0]
    import comfy.sd
    import comfy.utils

    found = _conditioning_from_another_file(path)
    if found is None:
        raise RuntimeError(NEEDS_CONDITIONING.format(name=os.path.basename(filename)))
    weights, metadata = comfy.utils.load_torch_file(path, safe_load=True, return_metadata=True)
    weights.update({key: found[key] for key in missing})
    model = comfy.sd.load_diffusion_model_state_dict(weights, model_options={}, metadata=metadata)
    if model is None:
        raise RuntimeError(f"Upscale: ComfyUI could not load {os.path.basename(filename)} as a SeedVR2 model.")
    return model


def _sample(core: dict, model, latent: dict, seed: int) -> dict:
    positive, negative = call(core["SeedVR2Conditioning"], "execute", model=model, vae_conditioning=latent)[:2]
    return call(core["KSampler"], "sample", model=model, seed=int(seed), positive=positive, negative=negative,
                latent_image=latent, **SAMPLER)[0]


def _split(core: dict, latent: dict, overlap: int, size: int | None = None):
    """ComfyUI's split: pieces that fit the card, or pieces of ``size`` latent frames."""
    mode = {"chunking_mode": "auto"} if size is None else {"chunking_mode": "manual", "frames_per_chunk": 4 * (size - 1) + 1}
    return call(core["SeedVR2TemporalChunk"], "execute", latent=latent, temporal_overlap=overlap, chunking_mode=mode)[:2]


def clip_overlap(size: int) -> int:
    """Latent frames two sampled pieces of ``size`` share: CLIP_OVERLAP where it
    stays within a third of a piece, so a small card does not sample the same
    frames many times; else 3, the least that fades; else none."""
    if size >= 3 * CLIP_OVERLAP:
        return CLIP_OVERLAP
    return 3 if size >= 6 else 0


def _sample_clip(core: dict, model, latent: dict, seed: int) -> dict:
    """Sample a clip's latent in pieces of time that fit the card, then join them.
    The first split only finds the piece size; the second keeps that size, so
    the overlap is chosen for the pieces really sampled."""
    pieces, overlap = _split(core, latent, 0)
    if len(pieces) > 1:
        size = int(pieces[0]["samples"].shape[2])
        del pieces
        pieces, overlap = _split(core, latent, clip_overlap(size), size)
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


def window_size(frames: int, work_h: int, work_w: int, card_bytes: int | None, value_bytes: int = 2,
                ram_bytes: int | None = None) -> int:
    """How many frames of a clip go through the chain at once (4n+1, at least
    MIN_WINDOW): all of them when their pixels fit in ``card_bytes`` of the
    card and their working copies in ``ram_bytes`` of memory. None = no limit."""
    pixels = max(1, work_h * work_w * 3)
    limits = []
    if card_bytes is not None:
        limits.append(int(card_bytes) // (pixels * value_bytes))
    if ram_bytes is not None:
        limits.append(int(ram_bytes) // (pixels * 4 * RAM_COPIES))
    if not limits:
        return frames
    fit = max(MIN_WINDOW, (min(limits) - 1) // 4 * 4 + 1)
    return frames if frames <= fit else fit


def smaller_window(size: int) -> int:
    """The next window size to try after ``size`` ran out of card memory: about
    half, 4n+1, never under SMALLEST_WINDOW."""
    return max(SMALLEST_WINDOW, (size // 2 - 1) // 4 * 4 + 1)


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
    """Bytes a window's pixels may take on the card: CLIP_MEMORY_SHARE of it,
    and no more than CARD_FREE_SHARE of what is free once ComfyUI has made
    room the way its own VAE would (another program may hold the rest)."""
    mm = _mm()
    if mm is None:
        return None
    try:
        device = mm.get_torch_device()
        share = int(mm.get_total_memory(device) * CLIP_MEMORY_SHARE)
        try:
            mm.free_memory(share, device)
        except Exception:
            pass
        return min(share, int(mm.get_free_memory(device) * CARD_FREE_SHARE))
    except Exception:
        return None


def _ram_bytes(result_bytes: int) -> int | None:
    """Bytes a window's working copies may take in memory: RAM_FREE_SHARE of
    what is free once the result itself has its place."""
    mm = _mm()
    if mm is None:
        return None
    try:
        free = int(mm.get_free_memory(torch.device("cpu")))
    except Exception:
        return None
    return max(0, int((free - result_bytes) * RAM_FREE_SHARE))


def _is_oom(error: BaseException) -> bool:
    mm = _mm()
    check = getattr(mm, "is_oom", None)
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, torch.cuda.OutOfMemoryError) or (callable(check) and check(error)):
            return True
        error = error.__cause__ or error.__context__
    return False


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


def _in_windows(core: dict, model, loaded_vae, source: torch.Tensor, size: int, height: int, width: int,
                seed: int, color_fix: str) -> torch.Tensor:
    """A clip worked on in windows of ``size`` frames, blended into one result.
    Each window is brought to the working size on its own, so the whole clip
    is only ever held at its own size and at the size asked for."""
    work_h, work_w = methods.seedvr2_work_size(height, width)
    frames = int(source.shape[0])
    spans = windows(frames, size)
    if len(spans) > 1:
        print(f"[AusBoss] Upscale: SeedVR2 works on this clip in {len(spans)} windows of {size} frames.")
    mm = _mm()
    out = torch.zeros((frames, height, width, 3), dtype=torch.float32)
    total = torch.zeros(frames)
    for at, (start, end) in enumerate(spans):
        if mm:
            mm.throw_exception_if_processing_interrupted()
        resized = resample_batch(source[start:end], work_w, work_h, "lanczos").clamp(0.0, 1.0)
        fixed = _one_pass(core, model, loaded_vae, resized, seed, color_fix, True)
        del resized
        weights = blend_weights(spans, at)
        # A few frames at a time, so the enlarged window is never held twice.
        for first in range(0, end - start, 8):
            part = resample_batch(fixed[first:first + 8], width, height, "lanczos").clamp(0.0, 1.0).cpu()
            out[start + first:start + first + part.shape[0]].add_(part.mul_(weights[first:first + 8].view(-1, 1, 1, 1)))
            del part
        del fixed
        total[start:end] += weights
    return out.div_(total.view(-1, 1, 1, 1)).clamp_(0.0, 1.0)


def run_seedvr2(image: torch.Tensor, filename: str, height: int, width: int, *, vae: str, seed: int,
                color_fix: str = "lab", video: bool = False, **_) -> torch.Tensor:
    """Clean up and enlarge ``image`` with SeedVR2 to exactly height x width.
    With ``video`` the batch is one clip's frames, worked on together."""
    core = _chain(video)
    model, loaded_vae = _models(core, filename, vae)
    work_h, work_w = methods.seedvr2_work_size(height, width)
    if not video:
        resized = resample_batch(rgb(image), work_w, work_h, "lanczos").clamp(0.0, 1.0)
        fixed = _one_pass(core, model, loaded_vae, resized, seed, color_fix, False)
        return resample_batch(fixed, width, height, "lanczos").clamp(0.0, 1.0)

    # The clip waits in memory, not on the card, while its windows take turns.
    source = rgb(image).cpu()
    frames = int(source.shape[0])
    result_bytes = frames * height * width * 3 * 4
    size = window_size(frames, work_h, work_w, _card_bytes(), _value_bytes(loaded_vae), _ram_bytes(result_bytes))
    mm = _mm()
    while True:
        try:
            return _in_windows(core, model, loaded_vae, source, size, height, width, seed, color_fix)
        except Exception as error:
            smaller = smaller_window(size)
            if smaller >= size or not _is_oom(error):
                raise
        size = smaller
        if mm:
            mm.soft_empty_cache()
        print(f"[AusBoss] Upscale: SeedVR2 ran out of card memory; trying again in windows of {size} frames.")


methods.wire("seedvr2", run_seedvr2)
