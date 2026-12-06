"""Upscale with a classic upscale model (4x-UltraSharp and the like).

ComfyUI's own Load Upscale Model and Upscale Image (using Model) nodes do
the work; this file asks them for it and brings the result to the exact
size.
"""

from __future__ import annotations

import os

import torch

from . import _upscale_methods as methods
from ._resize_helpers import resample_batch
from .node_tiled_upscale import _core_nodes, _model_enlarge

NEEDS_CORE = (
    "Upscale could not find ComfyUI's Load Upscale Model or Upscale Image (using Model) node. "
    "Update ComfyUI, or pick another upscaler."
)

# The loaded model, kept while the same file runs again: a video's frames run
# one by one, and loading the file for each frame cost more than enlarging it.
_cache: dict = {}


def release() -> None:
    """Forget the loaded upscale model."""
    _cache.clear()


def _stamp(filename: str):
    """The file and when it last changed, so a file replaced under the same
    name is loaded again."""
    try:
        path = methods._folders().get_full_path("upscale_models", filename)
        return (filename, os.path.getmtime(path), os.path.getsize(path)) if path else (filename,)
    except Exception:
        return (filename,)


def _model(loader, filename: str):
    stamp = _stamp(filename)
    if _cache.get("stamp") != stamp:
        _cache.clear()
        _cache.update(stamp=stamp, model=loader.execute(model_name=filename).result[0])
    return _cache["model"]


def rgb(image: torch.Tensor) -> torch.Tensor:
    """A BHWC float batch with exactly three channels."""
    if not isinstance(image, torch.Tensor) or image.ndim != 4:
        raise ValueError("Upscale expected a BHWC IMAGE batch.")
    image = image.float()
    if image.shape[-1] == 1:
        return image.expand(-1, -1, -1, 3).contiguous()
    return image[..., :3].contiguous()


def run_classic(image: torch.Tensor, filename: str, height: int, width: int, **_) -> torch.Tensor:
    """Enlarge ``image`` with the upscale model ``filename`` to exactly height x width."""
    core = _core_nodes()
    loader, runner = core.get("UpscaleModelLoader"), core.get("ImageUpscaleWithModel")
    if not hasattr(loader, "execute") or not hasattr(runner, "execute"):
        raise RuntimeError(NEEDS_CORE)
    model = _model(loader, filename)
    # Always one pass, so Scale 1 (or a 1x model) still cleans the picture up;
    # more passes only while the picture grows and is still too small.
    start = rgb(image)
    grown = rgb(runner.execute(upscale_model=model, image=start).result[0])
    if grown.shape[1] > start.shape[1] or grown.shape[2] > start.shape[2]:
        grown = _model_enlarge(model, grown, width, height)
    return resample_batch(grown, width, height, "lanczos").clamp(0.0, 1.0)


methods.wire("classic", run_classic)
