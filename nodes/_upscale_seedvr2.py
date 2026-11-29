"""Upscale with SeedVR2, through ComfyUI's own SeedVR2 nodes.

The same chain the released SeedVR2 boxes in AusBoss workflows wire by
hand: the picture is brought to SeedVR2's working size, cleaned up in one
step, its colours set back to the picture's, and then brought to the exact
size asked for. Nothing of ComfyUI's nodes is copied; they are called.
"""

from __future__ import annotations

import inspect

import torch

from . import _upscale_methods as methods
from ._resize_helpers import resample_batch
from ._upscale_classic import rgb
from .node_tiled_upscale import _core_nodes

TILES = {"tile_size": 512, "overlap": 128, "temporal_size": 4096, "temporal_overlap": 8}
SAMPLER = {"steps": 1, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}
NEEDS_CORE = (
    "Upscale could not find ComfyUI's SeedVR2 nodes ({missing}). "
    "Update ComfyUI, or pick another upscaler."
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


def _chain() -> dict:
    """ComfyUI's nodes the chain calls, each named once so the contract test sees it."""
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
    }
    missing = [name for name, node in found.items() if node is None]
    if missing:
        raise RuntimeError(NEEDS_CORE.format(missing=", ".join(missing)))
    return found


def _models(core: dict, filename: str, vae: str):
    key = (filename, vae)
    if _cache.get("key") != key:
        _cache.clear()
        model = call(core["UNETLoader"], "load_unet", unet_name=filename, weight_dtype="default")[0]
        loaded_vae = call(core["VAELoader"], "load_vae", vae_name=vae)[0]
        _cache.update(key=key, model=model, vae=loaded_vae)
    return _cache["model"], _cache["vae"]


def run_seedvr2(image: torch.Tensor, filename: str, height: int, width: int, *, vae: str, seed: int,
                color_fix: str = "lab", **_) -> torch.Tensor:
    """Clean up and enlarge ``image`` with SeedVR2 to exactly height x width."""
    core = _chain()
    model, loaded_vae = _models(core, filename, vae)
    work_h, work_w = methods.seedvr2_work_size(height, width)
    resized = resample_batch(rgb(image), work_w, work_h, "lanczos").clamp(0.0, 1.0)
    prepared = call(core["SeedVR2Preprocess"], "execute", resized_images=resized)[0]
    latent = call(core["VAEEncodeTiled"], "encode", vae=loaded_vae, pixels=prepared, **TILES)[0]
    positive, negative = call(core["SeedVR2Conditioning"], "execute", model=model, vae_conditioning=latent)[:2]
    sampled = call(core["KSampler"], "sample", model=model, seed=int(seed), positive=positive, negative=negative,
                   latent_image=latent, **SAMPLER)[0]
    decoded = call(core["VAEDecodeTiled"], "decode", vae=loaded_vae, samples=sampled, **TILES)[0]
    fixed = call(core["SeedVR2PostProcessing"], "execute", images=decoded, original_resized_images=resized,
                 color_correction_method=color_fix)[0]
    return resample_batch(rgb(fixed), width, height, "lanczos").clamp(0.0, 1.0)


methods.wire("seedvr2", run_seedvr2)
