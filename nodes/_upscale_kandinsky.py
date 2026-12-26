"""Upscale with Kandinsky ImageSR 2.0, in one step per piece.

A picture that comes out at 2 megapixels or less is one piece; a larger one is
cut into 1024 px tiles first. Each piece is enlarged plainly (bicubic), turned
into a latent by the FLUX VAE, corrected by the model in one step, and turned
back into pixels. Tiles are blended with soft edges, and the result is brought
to the exact size asked for.
No noise is added anywhere, so the same picture always gives the same result.
"""

from __future__ import annotations

import itertools
import math
import os

import torch
import torch.nn.functional as F

from . import _upscale_methods as methods
from ._execution_helpers import progress_bar
from ._resize_helpers import resample_batch
from ._upscale_classic import rgb
from ._upscale_seedvr2 import call
from .node_tiled_upscale import _core_nodes

TILE = 1024
OVERLAP = 0.125  # the least two neighbouring tiles share, as a part of a tile
# A result up to this many pixels runs as one piece: two overlapping tiles are a
# third more work for a 1664 x 960 frame.
WHOLE_PIXELS = 2 * TILE * TILE
WHOLE_STEP = 16  # the model's grid: 8 px per latent step, 2 steps per patch
WHOLE_MIN_SIDE = 512
LATENT_SCALE = 0.3611  # the VAE's scaling factor; the official pipeline uses no shift
BAKED_TIMESTEPS = (
    0.005, 0.01, 0.015, 0.02, 0.025, 0.035, 0.05, 0.07, 0.086, 0.1, 0.118, 0.134, 0.15,
    0.17, 0.18, 0.1885, 0.207, 0.21, 0.2255, 0.244, 0.27, 0.278, 0.3, 0.312, 0.346, 0.38,
)
NOT_A_KANDINSKY_FILE = "Upscale: {name} is not a Kandinsky ImageSR 2.0 file (it has no {missing})."
NEEDS_VAE = "Upscale: Kandinsky SR needs ComfyUI's Load VAE node. Update ComfyUI."
# Kandinsky SR works in FLUX.1's latent: 16 channels.
LATENT_CHANNELS = 16
WRONG_VAE = ("Upscale: Kandinsky SR needs the FLUX.1 VAE (ae.safetensors). {name} makes another kind of "
             "latent. Pick the FLUX.1 VAE in VAE.")

_loaded: dict = {}


# ---------------------------------------------------------------- tiles


def timestep_index(t: float) -> int:
    """Which baked row a timestep uses. Only the baked timesteps exist."""
    for index, baked in enumerate(BAKED_TIMESTEPS):
        if abs(baked - t) < 1e-6:
            return index
    raise ValueError(f"Upscale: Kandinsky SR has no timestep {t}.")


def tile_positions(length: int, tile: int, overlap: int) -> list[int]:
    """Where tiles start along one side: as few as cover it, spread evenly.

    Neighbours share at least ``overlap`` pixels. The first tile starts at 0
    and the last one ends flush with the end.
    """
    if length <= tile:
        return [0]
    overlap = min(max(0, overlap), tile - 1)
    count = math.ceil((length - overlap) / (tile - overlap))
    return [round(i * (length - tile) / (count - 1)) for i in range(count)]


def piece_size(height: int, width: int, factor: int) -> tuple[int, int]:
    """The enlarged piece's height and width: the whole result when it is small enough, else a tile."""
    whole = tuple(max(WHOLE_MIN_SIDE, math.ceil(side * factor / WHOLE_STEP) * WHOLE_STEP) for side in (height, width))
    return whole if whole[0] * whole[1] <= WHOLE_PIXELS else (TILE, TILE)


def piece_starts(height: int, width: int, factor: int) -> tuple[list[int], list[int]]:
    """Where the pieces of one picture start: down and across, in its own pixels."""
    lq_h, lq_w = (side // factor for side in piece_size(height, width, factor))
    return (tile_positions(max(height, lq_h), lq_h, int(lq_h * OVERLAP)),
            tile_positions(max(width, lq_w), lq_w, int(lq_w * OVERLAP)))


def hann_window(size: int, first: bool, last: bool) -> torch.Tensor:
    """A soft edge for blending; a tile at the picture's edge keeps that edge hard."""
    i = torch.arange(size, dtype=torch.float32)
    window = 0.5 - 0.5 * torch.cos(2 * math.pi * i / size)
    half = size // 2
    if first:
        window[:half] = 1.0
    if last:
        window[half:] = 1.0
    return window


def upscale_tiles(image: torch.Tensor, factor: int, run_tile, interrupt=None, progress=None) -> torch.Tensor:
    """Enlarge one picture (1, H, W, 3) by ``factor`` through ``run_tile``, whole or in 1024 px tiles."""
    _, height, width, _ = image.shape
    tile_h, tile_w = piece_size(height, width, factor)
    lq_h, lq_w = tile_h // factor, tile_w // factor
    pad_h, pad_w = max(0, lq_h - height), max(0, lq_w - width)
    work = image
    if pad_h or pad_w:
        work = F.pad(image.movedim(-1, 1), (0, pad_w, 0, pad_h), mode="replicate").movedim(1, -1)
    work_h, work_w = int(work.shape[1]), int(work.shape[2])
    rows, cols = piece_starts(height, width, factor)
    out = torch.zeros((1, work_h * factor, work_w * factor, 3), dtype=torch.float32)
    weight = torch.zeros((1, work_h * factor, work_w * factor, 1), dtype=torch.float32)
    for r, top in enumerate(rows):
        wy = hann_window(tile_h, r == 0, r == len(rows) - 1)
        for c, left in enumerate(cols):
            if interrupt:
                interrupt()
            wx = hann_window(tile_w, c == 0, c == len(cols) - 1)
            piece = work[:, top:top + lq_h, left:left + lq_w, :]
            if factor != 1:
                piece = F.interpolate(piece.movedim(-1, 1), size=(tile_h, tile_w), mode="bicubic", align_corners=False)
                piece = piece.clamp(0, 1).movedim(1, -1)
            done = run_tile(piece.contiguous()).float().cpu()
            window = (wy[:, None] * wx[None, :])[None, :, :, None]
            y, x = top * factor, left * factor
            out[:, y:y + tile_h, x:x + tile_w] += done * window
            weight[:, y:y + tile_h, x:x + tile_w] += window
            if progress:
                progress()
    out = out / weight.clamp_min(1e-6)
    return out[:, :height * factor, :width * factor].clamp(0, 1)


# ---------------------------------------------------------------- model


def release() -> None:
    """Forget the loaded model and VAE."""
    _loaded.clear()


def _operations(weights: dict, device, dtype):
    """The layers a file needs: plain ones, or ComfyUI's own for a compressed
    file (the 4 GB INT8 one), whose layers each carry a ``comfy_quant`` note."""
    import comfy.ops

    if not any(key.endswith(".comfy_quant") for key in weights):
        return comfy.ops.manual_cast
    return comfy.ops.mixed_precision_ops({"mixed_ops": True}, dtype, disabled=comfy.ops.get_disabled_quant_formats(device))


def _build_patcher(path: str):
    import comfy.model_management as mm
    import comfy.model_patcher
    import comfy.utils

    from ._kandinsky_sr_model import KandinskySR

    weights = comfy.utils.load_torch_file(path, safe_load=True)
    for key in methods.KANDINSKY_SR_MARKERS:
        if key not in weights:
            raise ValueError(NOT_A_KANDINSKY_FILE.format(name=os.path.basename(path), missing=key))
    device, offload = mm.get_torch_device(), mm.unet_offload_device()
    dtype = torch.bfloat16 if mm.should_use_bf16(device) else (torch.float16 if mm.should_use_fp16(device) else torch.float32)
    blocks = len({key.split(".")[1] for key in weights if key.startswith("visual_transformer_blocks.")})
    model = KandinskySR(num_blocks=blocks, operations=_operations(weights, device, dtype), device=offload, dtype=dtype)
    model.eval()
    wrapper = getattr(comfy.model_patcher, "CoreModelPatcher", comfy.model_patcher.ModelPatcher)
    patcher = wrapper(model, load_device=device, offload_device=offload)
    assign = bool(getattr(patcher, "is_dynamic", lambda: False)())
    model.load_state_dict(weights, strict=True, assign=assign)
    model.requires_grad_(False)
    return patcher


def load_kandinsky_sr(path: str):
    """The model behind ComfyUI's memory manager. Kept between runs."""
    stamp = (path, os.path.getmtime(path))
    if _loaded.get("stamp") != stamp:
        vae = _loaded.get("vae")
        _loaded.clear()
        if vae:
            _loaded["vae"] = vae
        _loaded.update(stamp=stamp, patcher=_build_patcher(path))
    return _loaded["patcher"]


def _vae(name: str):
    if _loaded.get("vae", (None,))[0] != name:
        loader = _core_nodes().get("VAELoader")
        if loader is None:
            raise RuntimeError(NEEDS_VAE)
        loaded = call(loader, "load_vae", vae_name=name)[0]
        # A picture VAE with 16 channels, as FLUX.1's. A video VAE (Wan 2.1's has
        # 16 channels too) makes a latent with time in it, which Kandinsky SR
        # cannot read.
        channels = getattr(loaded, "latent_channels", None)
        dims = getattr(loaded, "latent_dim", 2)
        if (isinstance(channels, int) and channels != LATENT_CHANNELS) or (isinstance(dims, int) and dims != 2):
            raise methods.WrongVae(WRONG_VAE.format(name=name))
        _loaded["vae"] = (name, loaded)
    return _loaded["vae"][1]


def _tile_runner(filename: str, vae_name: str, t: float):
    """One piece in, one corrected piece out (both 1 x H x W x 3 in 0..1)."""
    import comfy.model_management as mm
    import folder_paths

    path = folder_paths.get_full_path_or_raise("diffusion_models", filename)
    patcher = load_kandinsky_sr(path)
    vae = _vae(vae_name)
    index = timestep_index(t)
    mm.load_models_gpu([patcher])
    model, device = patcher.model, patcher.load_device

    def run_tile(piece: torch.Tensor) -> torch.Tensor:
        z = vae.encode(piece).float().to(device) * LATENT_SCALE
        # On a small card the VAE may have pushed the model off it: claim it back.
        mm.load_models_gpu([patcher])
        with torch.no_grad():
            velocity = model(z, index)
        clean = (z - t * velocity) / LATENT_SCALE
        return vae.decode(clean)[..., :3]

    return run_tile


def run_kandinsky(image: torch.Tensor, filename: str, height: int, width: int, *, vae: str,
                  creativity: int = methods.KANDINSKY_DEFAULT_LEVEL, seed=None, clip=(0, 1), **_) -> torch.Tensor:
    """Enlarge ``image`` with Kandinsky ImageSR 2.0 to exactly height x width.
    ``clip`` is which call this is and how many the node makes: it hands a clip
    over one frame at a time, and the progress bar counts the whole clip."""
    image = rgb(image)
    in_h, in_w = int(image.shape[1]), int(image.shape[2])
    factor = methods.kandinsky_step(max(height / in_h, width / in_w))
    t = methods.kandinsky_timestep(factor, creativity)
    run_tile = _tile_runner(filename, vae, t)
    try:
        import comfy.model_management as mm
        interrupt = mm.throw_exception_if_processing_interrupted
    except ImportError:
        interrupt = None
    rows, cols = piece_starts(in_h, in_w, factor)
    pieces = image.shape[0] * len(rows) * len(cols)
    bar = progress_bar(pieces * clip[1])
    done = itertools.count(pieces * clip[0] + 1)
    progress = (lambda: bar.update_absolute(next(done))) if bar else None
    # One frame at a time into a batch made once: a clip's frames are never
    # held twice, as a list and its joined copy would.
    enlarged = None
    for i in range(image.shape[0]):
        picture = upscale_tiles(image[i:i + 1].cpu(), factor, run_tile, interrupt, progress)
        if enlarged is None:
            enlarged = torch.empty((image.shape[0], *picture.shape[1:]), dtype=picture.dtype)
        enlarged[i] = picture[0]
    return resample_batch(enlarged, width, height, "lanczos").clamp(0.0, 1.0)


methods.wire("kandinsky", run_kandinsky)
