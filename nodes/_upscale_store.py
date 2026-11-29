"""What Upscale keeps between runs while its Compare section is open.

Each compared result is held as 8-bit pixels on the CPU, for each node's
latest finished run only and at most HOLD_BUDGET bytes in all, so picking another tab hands that result on at once and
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
# All held comparisons together; past it the oldest node's is let go.
HOLD_BUDGET = 2 * 1024**3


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


class Run:
    """A compare run being made. It is only seen once it is published, so a
    cancelled run leaves the last finished comparison as it was."""

    def __init__(self, scope: str, run_id: str, plain: torch.Tensor):
        self.scope, self.run_id, self.plain = scope, run_id, plain
        self.results: dict = {}
        self.tabs: list = []

    def put(self, key: str, result: torch.Tensor, seconds: float) -> None:
        self.results[key] = {"result": result, "seconds": float(seconds)}

    def nbytes(self) -> int:
        held = [self.plain] + [entry["result"] for entry in self.results.values()]
        return sum(int(t.numel()) * int(t.element_size()) for t in held)


class ResultStore:
    """The latest finished comparison of each Upscale node, at most
    HOLD_BUDGET bytes in all; the oldest are let go first."""

    def __init__(self, budget: int = HOLD_BUDGET):
        self.budget = budget
        self._scopes: dict = {}  # scope -> Run, oldest first
        self._lock = threading.Lock()

    def start(self, scope: str, run_id: str, plain: torch.Tensor) -> Run:
        return Run(scope, run_id, plain)

    def held(self, scope: str, key: str) -> dict | None:
        """A result the last finished run of ``scope`` holds."""
        with self._lock:
            run = self._scopes.get(scope)
            return run.results.get(key) if run else None

    def publish(self, run: Run) -> None:
        """Make a finished run the one ``scope`` shows, keeping only the results its tabs use."""
        run.results = {key: entry for key, entry in run.results.items() if key in run.tabs}
        with self._lock:
            self._scopes.pop(run.scope, None)
            self._scopes[run.scope] = run
            total = sum(r.nbytes() for r in self._scopes.values())
            for scope in list(self._scopes):
                if total <= self.budget or scope == run.scope:
                    continue
                total -= self._scopes.pop(scope).nbytes()

    def clear(self, scope: str) -> None:
        with self._lock:
            self._scopes.pop(scope, None)

    def clear_all(self) -> None:
        with self._lock:
            self._scopes.clear()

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
            run = next((r for r in self._scopes.values() if r.run_id == run_id), None)
            if run is None:
                raise KeyError("This comparison is no longer held. Run the node again.")
            tabs = run.tabs
            if not 0 <= tab < len(tabs) or tabs[tab] is None or tabs[tab] not in run.results:
                raise KeyError("That tab has no result.")
            pixels = run.plain if which == "a" else run.results[tabs[tab]]["result"]
        height, width = int(pixels.shape[1]), int(pixels.shape[2])
        w, h = min(w, width), min(h, height)
        x, y = min(x, width - w), min(y, height - h)
        patch = pixels[0, y:y + h, x:x + w].numpy()
        buffer = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(patch)).save(buffer, format="PNG", compress_level=1)
        return buffer.getvalue()


STORE = ResultStore()
