"""Video Pieces: the pure parts (where each piece of a long clip starts).

A video model that makes a few seconds at a time makes a long clip in
pieces. Each piece repeats the last frames of the piece before (shared
frames), so the two join without a jump. A piece that crosses a cut between
two shots goes wrong: after the cut, MiniMax H3 can bring back what the
clip shows instead of the edit it was asked for. So a new piece starts at
every cut, and nothing is shared across one.
"""

from __future__ import annotations

import statistics

import torch

from ._interpolate_helpers import matched_frame_changes

BURST_GAP = 4  # cuts this close together are one burst: a flash, a quick transition, something passing the lens
LOOK = 4  # frames compared on each side of a burst
COMES_BACK = 0.7  # below this share of the cut's own change, the picture before the burst comes back after it
STANDOUT = 2.0  # a shot change is at least this many times the shot's own change from frame to frame
LEVEL_SPAN = 8  # frames on each side that set the shot's own change


def evened(thumbnails: torch.Tensor) -> torch.Tensor:
    """Each thumbnail with its brightness and contrast evened out, so a dip in exposure still matches its shot."""
    flat = thumbnails.flatten(1)
    mean = flat.mean(1).view(-1, 1, 1, 1)
    spread = flat.std(1).clamp_min(1e-3).view(-1, 1, 1, 1)
    return (thumbnails - mean) / spread


def _bursts(cuts) -> list[list[int]]:
    groups = []
    for cut in sorted(int(value) for value in cuts):
        if groups and cut - groups[-1][-1] <= BURST_GAP:
            groups[-1].append(cut)
        else:
            groups.append([cut])
    return groups


def shot_changes(thumbnails: torch.Tensor, cuts) -> list[int]:
    """The cuts that really change the shot, from the cut finder's (a cut a sits between frames a and a+1).

    Cuts a few frames apart are one burst, kept as its first cut. A burst changes the shot when the picture before
    it does not come back after it: no frame just before matches a frame just after, with brightness evened out
    (a flash, a dip in exposure or someone passing close to the lens comes back), and the change stands out from
    the shot's own movement (a fast move inside one shot does not). thumbnails are the finder's small BCHW copies."""
    count = int(thumbnails.shape[0])
    if count < 2:
        return []
    even = evened(thumbnails)
    own = matched_frame_changes(even)
    kept = []
    for burst in _bursts(cut for cut in cuts if 0 <= int(cut) < count - 1):
        first, last = burst[0], burst[-1]
        pairs = [(i, j) for i in range(max(0, first - LOOK + 1), first + 1)
                 for j in range(last + 1, min(count, last + 1 + LOOK))]
        across = matched_frame_changes(torch.stack([even[k] for pair in pairs for k in pair]))[0::2]
        back = min(across)
        cut = max(own[a] for a in burst)
        around = own[max(0, first - LEVEL_SPAN):first] + own[last + 1:last + 1 + LEVEL_SPAN]
        level = statistics.median(around) if around else 0.0
        if back >= COMES_BACK * cut and cut >= STANDOUT * level:
            kept.append(first)
    return kept


def shot_starts(cuts, count: int) -> list[int]:
    """The first frame of every shot: 0, and the frame after each cut (a cut a sits between frames a and a+1)."""
    count = int(count)
    starts = {0}
    for cut in cuts:
        if 0 <= int(cut) < count - 1:
            starts.add(int(cut) + 1)
    return sorted(start for start in starts if start < max(count, 1))


def longest_shot(count: int, starts=(0,), piece_frames: int = 0) -> tuple[int, int]:
    """(first frame, frames) of the clip's longest shot, the first of equals: the shot most likely to show the
    clip's main person, since a clip that opens on someone else mostly does so briefly. With piece_frames, the
    frames stop at one piece, so a long shot never has to sit in memory whole."""
    count = int(count)
    if count <= 0:
        return 0, 0
    bounds = sorted({int(start) for start in starts if 0 <= int(start) < count} | {0}) + [count]
    start, end = max(zip(bounds, bounds[1:]), key=lambda shot: (shot[1] - shot[0], -shot[0]))
    frames = end - start
    return start, min(frames, int(piece_frames)) if int(piece_frames) > 0 else frames


def plan_pieces(count: int, piece_frames: int, shared_frames: int, starts=(0,)) -> list[tuple[int, int, int]]:
    """One (start, frames, shared) per piece, in order.

    Inside a shot a piece is piece_frames long and the next one starts
    shared_frames before its end; the last piece of a shot ends where the
    shot ends. A shot's first piece shares nothing. Every piece brings at
    least one new frame, and the new frames of all pieces (frames - shared)
    add up to the clip, each frame once."""
    count = int(count)
    size = max(1, int(piece_frames))
    shared = max(0, min(int(shared_frames), size - 1))
    if count <= 0:
        return []
    bounds = sorted({int(start) for start in starts if 0 <= int(start) < count} | {0}) + [count]
    plan = []
    for shot_start, shot_end in zip(bounds, bounds[1:]):
        start, held = shot_start, 0
        while True:
            frames = min(size, shot_end - start)
            plan.append((start, frames, held))
            if start + frames >= shot_end:
                break
            start, held = start + size - shared, shared
    return plan
