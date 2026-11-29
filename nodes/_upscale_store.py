"""What Upscale keeps between runs while its Compare section is open.

Each compared result is held as 8-bit pixels on the CPU, for one node's
latest run only, so picking another tab hands that result on at once and
the 1:1 view can cut a small patch out of the full picture. Nothing here
reads a file: a patch is cut from pixels the node made in this session.
"""

from __future__ import annotations

import hashlib
import io
import json
import threading

import numpy as np
from PIL import Image
import torch

PATCH_LIMIT = 1024


def to_u8(image: torch.Tensor) -> torch.Tensor:
    """A BHWC float batch as 8-bit pixels on the CPU."""
    return (image.detach().float().clamp(0, 1) * 255).round().to(torch.uint8).cpu()


def from_u8(pixels: torch.Tensor) -> torch.Tensor:
    return pixels.float() / 255.0


def input_key(image: torch.Tensor) -> str:
    """A fingerprint of a picture batch: its shape and every value."""
    data = image.detach().contiguous().cpu()
    digest = hashlib.sha1(str(tuple(data.shape)).encode())
    digest.update(data.numpy().tobytes())
    return digest.hexdigest()


def result_key(picture: str, choice: str, settings: dict) -> str:
    """One upscaler's result for one picture with its settings."""
    text = json.dumps({"in": picture, "choice": choice, "settings": settings}, sort_keys=True)
    return hashlib.sha1(text.encode()).hexdigest()


def _whole(value, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a whole number.")
    try:
        number = int(str(value))
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a whole number.") from None
    return number


class ResultStore:
    def __init__(self):
        self._nodes: dict = {}
        self._lock = threading.Lock()

    def begin_run(self, node_id: str, run_id: str, plain: torch.Tensor, keep: set | None = None) -> None:
        """Start a compare run: keep the held results named in ``keep``, drop the rest."""
        with self._lock:
            held = self._nodes.get(node_id, {}).get("results", {})
            kept = {key: entry for key, entry in held.items() if keep is not None and key in keep}
            self._nodes[node_id] = {"run": run_id, "plain": plain, "results": kept, "tabs": []}

    def put(self, node_id: str, key: str, result: torch.Tensor, seconds: float) -> None:
        with self._lock:
            self._nodes[node_id]["results"][key] = {"result": result, "seconds": float(seconds)}

    def set_tabs(self, node_id: str, keys: list) -> None:
        """The run's tabs in order; None marks a skipped one."""
        with self._lock:
            self._nodes[node_id]["tabs"] = list(keys)

    def get(self, node_id: str, key: str) -> dict | None:
        with self._lock:
            return self._nodes.get(node_id, {}).get("results", {}).get(key)

    def clear(self, node_id: str) -> None:
        with self._lock:
            self._nodes.pop(node_id, None)

    def cut_patch(self, run_id: str, tab, which: str, x, y, w, h) -> bytes:
        """A PNG of one part of a held result (b) or of the plainly enlarged input (a)."""
        tab, x, y, w, h = (_whole(v, n) for v, n in ((tab, "tab"), (x, "x"), (y, "y"), (w, "w"), (h, "h")))
        if which not in ("a", "b"):
            raise ValueError("which must be a or b.")
        if not (0 < w <= PATCH_LIMIT and 0 < h <= PATCH_LIMIT):
            raise ValueError(f"A patch is at most {PATCH_LIMIT} x {PATCH_LIMIT}.")
        if x < 0 or y < 0:
            raise ValueError("A patch starts inside the picture.")
        with self._lock:
            node = next((n for n in self._nodes.values() if n["run"] == run_id), None)
            if node is None:
                raise KeyError("This comparison is no longer held. Run the node again.")
            tabs = node["tabs"]
            if not 0 <= tab < len(tabs) or tabs[tab] is None or tabs[tab] not in node["results"]:
                raise KeyError("That tab has no result.")
            pixels = node["plain"] if which == "a" else node["results"][tabs[tab]]["result"]
        height, width = int(pixels.shape[1]), int(pixels.shape[2])
        w, h = min(w, width), min(h, height)
        x, y = min(x, width - w), min(y, height - h)
        patch = pixels[0, y:y + h, x:x + w].numpy()
        buffer = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(patch)).save(buffer, format="PNG", compress_level=1)
        return buffer.getvalue()


STORE = ResultStore()
