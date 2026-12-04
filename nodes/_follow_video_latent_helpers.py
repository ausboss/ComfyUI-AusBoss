"""Follow Video Latent: the pure parts (levels, frame counts, held steps).

A MiniMax H3 video latent packs frames into steps in a repeating
1, 4, 4, 4, 4 pattern (17 frames per 5 steps). Follow Video Latent
encodes the clip's own frames into that latent and sets a noise mask, so
at every step the sampler mixes a little of the clip back in and the new
run keeps the clip's layout and timing.
"""

from __future__ import annotations

import torch

FOLLOW_LEVELS = ("off", "light", "normal", "close", "custom")
# How much of each step the sampler may redraw. 1.0 = all of it (off).
# Below about 0.96 the clip's original person comes back.
LEVEL_STRENGTH = {"off": 1.0, "light": 0.99, "normal": 0.98, "close": 0.97}
STEP_SPANS = (1, 4, 4, 4, 4)


def level_strength(follow: str, number: float = 0.98) -> float:
    """The noise mask value for a Follow choice; custom uses `number`."""
    if follow == "custom":
        return float(number)
    if follow not in LEVEL_STRENGTH:
        raise ValueError(f"Follow Video Latent: unknown follow level {follow!r}.")
    return LEVEL_STRENGTH[follow]


def step_spans(steps: int) -> list[int]:
    """Frames held by each latent step, for a latent `steps` long."""
    return [STEP_SPANS[k % len(STEP_SPANS)] for k in range(steps)]


def frames_needed(steps: int) -> int:
    return sum(step_spans(steps))


def fit_frames(frames: torch.Tensor, count: int) -> torch.Tensor:
    """The first `count` RGB frames; a short clip repeats its last frame."""
    x = frames[:count, :, :, :3]
    if x.shape[0] < count:
        x = torch.cat([x, x[-1:].expand(count - x.shape[0], -1, -1, -1)], 0)
    return x


def held_steps(steps: int, held_frames: int) -> int:
    """How many whole latent steps the first `held_frames` frames fill."""
    end = held = 0
    for span in step_spans(steps):
        if end + span > held_frames:
            break
        end += span
        held += 1
    return held
