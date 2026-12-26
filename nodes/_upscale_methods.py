"""The upscalers Upscale can run, and the sizes it plans for them.

Every method takes a picture and a target size and returns a picture of
exactly that size. This file only knows which methods exist, which files
belong to each, and the size arithmetic; the methods themselves live in
their own helper files and are wired in through ``Method.run``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
import os
import re
import struct
import sys
from typing import Callable

TOO_BIG_MP = 128
SEEDVR2_MAX_PIXELS = 12_000_000
SEEDVR2_MULTIPLE = 32
SEPARATOR = " · "
# "flux" in a VAE's path means FLUX.1's, which Kandinsky SR reads; FLUX.2 and
# later VAEs make a different latent and never match it.
LATER_FLUX = re.compile(r"flux[\W_]?[2-9]")


class WrongVae(ValueError):
    """The VAE loaded is not the kind the upscaler reads."""

KANDINSKY_STEPS = (1, 2, 4)
# Nine creativity levels per scale, each one of the timesteps baked into the
# official model (its pipeline's presets). Level 4 is the default: 0.05 at
# x1, 0.15 at x2, 0.244 at x4.
KANDINSKY_TIMESTEPS = {
    1: (0.005, 0.015, 0.025, 0.035, 0.05, 0.07, 0.086, 0.1, 0.118),
    2: (0.07, 0.086, 0.118, 0.134, 0.15, 0.18, 0.21, 0.27, 0.3),
    4: (0.17, 0.1885, 0.207, 0.2255, 0.244, 0.278, 0.312, 0.346, 0.38),
}
KANDINSKY_DEFAULT_LEVEL = 4

# A Kandinsky ImageSR file is told apart by tensors only it carries: the
# official file has the generic diffusers name diffusion_pytorch_model.safetensors.
# The to_query layer is there because ImageSR 2.0 Flash has the same tables but
# other layers, which this node can't run. None is any shape: a compressed
# file may store the layer in another one.
KANDINSKY_SR_MARKERS = {
    "time_embed_table": [26, 512],
    "visual_transformer_blocks.0.xattn_bias_table": [26, 2560],
    "visual_transformer_blocks.0.self_attention.to_query.weight": None,
}

HEADER_LIMIT = 64 * 1024 * 1024
# Which files are Kandinsky SR, as yes or no per (path, change time, size).
KIND_CACHE_LIMIT = 4096
_kind_cache: dict = {}


def _folders():
    return sys.modules.get("folder_paths") or __import__("folder_paths")


# ---------------------------------------------------------------- sizes


def plan_size(height: int, width: int, scale: float) -> tuple[int, int]:
    """The finished size: the picture's size times ``scale``, rounded."""
    return max(1, round(height * scale)), max(1, round(width * scale))


def check_size(height: int, width: int, scale: float) -> None:
    """Refuse a result over TOO_BIG_MP before anything runs."""
    out_h, out_w = plan_size(height, width, scale)
    if out_h * out_w <= TOO_BIG_MP * 1_000_000:
        return
    fits = math.floor(math.sqrt(TOO_BIG_MP * 1_000_000 / (height * width)) * 2) / 2
    hint = f" The largest scale that fits this picture is {fits:g}." if fits >= 1 else " Make the picture smaller first."
    raise ValueError(
        f"Upscale: the result would be {out_w} x {out_h} ({out_h * out_w / 1e6:.0f} MP); "
        f"the limit is {TOO_BIG_MP} MP.{hint}"
    )


def kandinsky_step(scale: float) -> int:
    """The smallest of Kandinsky's own scales (x1, x2, x4) that reaches ``scale``."""
    for step in KANDINSKY_STEPS:
        if step >= scale - 1e-6:
            return step
    return KANDINSKY_STEPS[-1]


def kandinsky_timestep(step: int, creativity: int) -> float:
    """The baked timestep for one scale and creativity level (0 to 8)."""
    levels = KANDINSKY_TIMESTEPS[step]
    level = min(max(int(creativity), 0), len(levels) - 1)
    return levels[level]


def seedvr2_work_size(height: int, width: int) -> tuple[int, int]:
    """Where SeedVR2 works: the target size in steps of 32, at most 12 MP."""
    shrink = min(1.0, math.sqrt(SEEDVR2_MAX_PIXELS / (height * width)))
    m = SEEDVR2_MULTIPLE
    h = max(m, round(height * shrink / m) * m)
    w = max(m, round(width * shrink / m) * m)
    while h * w > SEEDVR2_MAX_PIXELS:
        if w >= h:
            w -= m
        else:
            h -= m
    return h, w


# ---------------------------------------------------------------- files


def _header(path: str) -> dict | None:
    """A safetensors file's header (names, shapes), read without the weights."""
    header = None
    try:
        with open(path, "rb") as handle:
            raw = handle.read(8)
            if len(raw) == 8:
                (length,) = struct.unpack("<Q", raw)
                if 0 < length <= HEADER_LIMIT:
                    header = json.loads(handle.read(length))
    except (OSError, ValueError, UnicodeDecodeError):
        header = None
    return header if isinstance(header, dict) else None


def is_kandinsky_sr(path: str) -> bool:
    """True when the file at ``path`` holds Kandinsky ImageSR weights.
    Each file's header is read once; only the answer is kept."""
    if not str(path).endswith(".safetensors"):
        return False
    try:
        info = os.stat(path)
    except OSError:
        return False
    stamp = (path, info.st_mtime, info.st_size)
    if stamp in _kind_cache:
        return _kind_cache[stamp]
    header = _header(path)
    found = bool(header) and all(
        isinstance(header.get(name), dict) and (shape is None or list(header[name].get("shape", [])) == shape)
        for name, shape in KANDINSKY_SR_MARKERS.items()
    )
    if len(_kind_cache) >= KIND_CACHE_LIMIT:
        _kind_cache.clear()
    _kind_cache[stamp] = found
    return found


def _is_seedvr2(name: str) -> bool:
    return "seedvr2" in os.path.basename(name).lower()


def _kandinsky_files(names: list[str]) -> list[str]:
    folders = _folders()
    found = []
    for name in names:
        if _is_seedvr2(name):
            continue
        path = folders.get_full_path("diffusion_models", name)
        if path and is_kandinsky_sr(path):
            found.append(name)
    return found


@dataclass(frozen=True)
class Method:
    key: str
    prefix: str
    folder: str
    uses: frozenset = field(default_factory=frozenset)
    vae_hint: tuple = ()
    run: Callable | None = None

    def files(self) -> list[str]:
        names = _folders().get_filename_list(self.folder)
        if self.key == "seedvr2":
            return [name for name in names if _is_seedvr2(name)]
        if self.key == "kandinsky":
            return _kandinsky_files(names)
        return list(names)


METHODS: dict[str, Method] = {
    "seedvr2": Method("seedvr2", "SeedVR2", "diffusion_models", frozenset({"vae", "seed", "color_fix", "video"}), ("seedvr2",)),
    "kandinsky": Method("kandinsky", "Kandinsky SR", "diffusion_models", frozenset({"vae", "creativity", "clip"}), ("ae.safetensors", "flux", "kandinsky")),
    "classic": Method("classic", "Model", "upscale_models"),
}


def wire(key: str, run: Callable) -> None:
    """Hand a method its run function (each method's helper file calls this)."""
    method = METHODS[key]
    METHODS[key] = Method(method.key, method.prefix, method.folder, method.uses, method.vae_hint, run)


def list_choices() -> list[str]:
    """Every upscaler that can run here: SeedVR2, then Kandinsky SR, then models."""
    choices = []
    for method in METHODS.values():
        choices.extend(f"{method.prefix}{SEPARATOR}{name}" for name in method.files())
    return choices


def parse_choice(choice) -> tuple[Method, str]:
    """The method and file named by one entry of the upscaler list."""
    if isinstance(choice, str) and SEPARATOR in choice:
        prefix, filename = choice.split(SEPARATOR, 1)
        for method in METHODS.values():
            if method.prefix == prefix and filename:
                return METHODS[method.key], filename
    raise ValueError(f"Upscale: unknown upscaler {choice!r}.")


def vae_matches(method: Method, name: str, hints=None) -> bool:
    lowered = name.lower()
    base = os.path.basename(lowered)
    for hint in method.vae_hint if hints is None else hints:
        if hint.endswith(".safetensors"):
            if base == hint:
                return True
        elif hint in lowered and not (hint == "flux" and LATER_FLUX.search(lowered)):
            return True
    return False


def vae_choices(method: Method) -> list[str]:
    """The VAEs that suit one method, in the order ComfyUI lists them."""
    if "vae" not in method.uses:
        return []
    return [name for name in _folders().get_filename_list("vae") if vae_matches(method, name)]


def default_vae(method: Method) -> str | None:
    """The usual VAE for one method, taken hint by hint (Kandinsky SR's
    ae.safetensors before any other FLUX file); None when none is here."""
    fits = vae_choices(method)
    for hint in method.vae_hint:
        for name in fits:
            if vae_matches(method, name, (hint,)):
                return name
    return None

