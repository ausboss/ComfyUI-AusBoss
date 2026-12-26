"""A square that follows a mask through a video, and the way back.

Follow Crop cuts the square so a model can redraw what the mask marks (a
face, a hand) at a size it is good at; Follow Paste lays the redrawn square
back into the clip, only where the mask was.

One mapping serves both directions. For frame ``i`` with ``k = side / S``,
crop pixel ``u`` (0 to S-1) sits at clip position
``centre - side / 2 + (u + 0.5) * k - 0.5`` (pixel centres at whole
numbers). The square moves by fractions of a pixel, so a small face does not
wobble by whole pixels between frames.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np
import torch
import torch.nn.functional as functional

from ._color_helpers import lab_to_rgb, rgb_to_lab
from ._execution_helpers import raise_if_interrupted
from ._mask_helpers import _island_areas, blur_mask, grow_shrink_mask

# A lightness difference (CIELAB L, 0 to 100) between the clip and the redraw,
# inside the pasted area, above which the paste says so. Redraws that follow
# the clip closely measured 1 to 11 on real footage, whatever picture the new
# face came from, so this only catches a redraw that drifted in brightness.
TONE_WARN = 12.0

_MIN_PIXELS = 16  # Fewer mask pixels than this in a frame: nothing found there.
_SPECK_SHARE = 0.02  # Islands under this share of the frame's biggest island are ignored.
_HOLD_FRAMES = 20  # The square keeps the largest size of this many frames each way.
_STEADY = (6, 4, 2, 1, 0)  # How hard the centre is steadied, strongest first.
_SMEAR_STEPS = (0.01, 0.02, 0.03, 0.045, 0.06, 0.08)
_ROUND_REACH = 24  # Round growth past this many pixels runs on a smaller copy.
_NEAR_FRAMES = 48  # A mask's usual size is read from this many frames each way.


@dataclass
class FollowTrack:
    """Where the square is in every frame."""

    size: int  # The crop's side in pixels.
    sides: torch.Tensor  # (N,) the square's side in clip pixels.
    centers: torch.Tensor  # (N, 2) the square's centre, x then y.
    faces: torch.Tensor  # (N,) the larger side of the mask's box.
    seen: torch.Tensor  # (N,) bool: the mask was found in this frame.
    boxes: torch.Tensor  # (N, 4) the mask's box: centre x, centre y, width, height.
    steadiness: int  # The steadying that was used for the centre.


# ---------------------------------------------------------------- small tools


def _hard(mask: torch.Tensor) -> torch.Tensor:
    return mask >= 0.5


def _time_gauss(values: np.ndarray, sigma: float) -> np.ndarray:
    """A series smoothed over time, its ends held."""
    if sigma <= 0 or len(values) < 3:
        return values.copy()
    radius = int(3 * sigma)
    coords = np.arange(-radius, radius + 1)
    kernel = np.exp(-0.5 * (coords / sigma) ** 2)
    kernel /= kernel.sum()
    return np.convolve(np.pad(values, radius, mode="edge"), kernel, mode="valid")


def _blur_planes(planes: torch.Tensor, sigma: float) -> torch.Tensor:
    """C x H x W blurred by ``sigma`` pixels, edges repeated."""
    if sigma <= 0:
        return planes
    radius = max(1, int(math.ceil(sigma * 3.0)))
    coords = torch.arange(-radius, radius + 1, dtype=torch.float32, device=planes.device)
    kernel = torch.exp(-(coords**2) / (2.0 * sigma**2))
    kernel = (kernel / kernel.sum()).to(planes.dtype)
    out = planes.unsqueeze(1)
    out = functional.conv2d(functional.pad(out, (radius, radius, 0, 0), mode="replicate"), kernel.view(1, 1, 1, -1))
    out = functional.conv2d(functional.pad(out, (0, 0, radius, radius), mode="replicate"), kernel.view(1, 1, -1, 1))
    return out.squeeze(1)


def _grow_round(mask: torch.Tensor, radius: int) -> torch.Tensor:
    """An H x W mask grown by ``radius`` pixels in every direction (a disc, so corners stay round)."""
    radius = int(radius)
    if radius <= 0 or not bool(mask.any()):
        return mask
    if radius <= 2:
        return grow_shrink_mask(mask.unsqueeze(0), radius)[0]
    height, width = mask.shape
    if radius > _ROUND_REACH:  # A large reach is grown on a smaller copy: the soft edge that follows hides the steps.
        factor = int(math.ceil(radius / _ROUND_REACH))
        small = functional.max_pool2d(mask[None, None], factor, ceil_mode=True)[0, 0]
        small = _grow_round(small, int(math.ceil(radius / factor)))
        back = functional.interpolate(small[None, None], scale_factor=factor, mode="nearest")[0, 0][:height, :width]
        return torch.maximum(mask, back)
    rows = torch.nonzero(mask.amax(1) > 0).flatten()
    cols = torch.nonzero(mask.amax(0) > 0).flatten()
    top, bottom = max(0, int(rows[0]) - radius), min(height, int(rows[-1]) + 1 + radius)
    left, right = max(0, int(cols[0]) - radius), min(width, int(cols[-1]) + 1 + radius)
    part = mask[top:bottom, left:right]
    grown = part.clone()
    reach_cache: dict[int, torch.Tensor] = {}
    for dy in range(-radius, radius + 1):
        reach = int(math.floor(math.sqrt(radius * radius - dy * dy)))
        if reach not in reach_cache:
            reach_cache[reach] = (
                functional.max_pool2d(part[None, None], (1, 2 * reach + 1), stride=1, padding=(0, reach))[0, 0]
                if reach > 0
                else part
            )
        row = reach_cache[reach]
        if dy > 0:
            grown[dy:] = torch.maximum(grown[dy:], row[:-dy])
        elif dy < 0:
            grown[:dy] = torch.maximum(grown[:dy], row[-dy:])
        else:
            grown = torch.maximum(grown, row)
    out = mask.clone()
    out[top:bottom, left:right] = grown
    return out


def _sample(planes: torch.Tensor, xs: torch.Tensor, ys: torch.Tensor, mode: str, padding: str) -> torch.Tensor:
    """C x H x W read at the positions ``xs`` (columns) by ``ys`` (rows), given in pixels."""
    height, width = planes.shape[-2:]
    gx = (2.0 * xs + 1.0) / width - 1.0
    gy = (2.0 * ys + 1.0) / height - 1.0
    grid = torch.stack([gx.view(1, -1).expand(len(ys), -1), gy.view(-1, 1).expand(-1, len(xs))], dim=-1)
    out = functional.grid_sample(
        planes.unsqueeze(0).float(), grid.unsqueeze(0).float(), mode=mode, padding_mode=padding, align_corners=False
    )
    return out[0]


def _square(track: FollowTrack, index: int) -> tuple[float, float, float]:
    return float(track.centers[index, 0]), float(track.centers[index, 1]), float(track.sides[index])


# ------------------------------------------------------------------- joining


def join_masks(forward: torch.Tensor, backward: torch.Tensor | None = None, min_share: float = 0.3, max_gap: int = 3) -> torch.Tensor:
    """One mask per frame from one or two searches of the same clip.

    A tracker that loses what it follows in a fast camera move never picks it
    up again, so the clip is searched a second time played backwards;
    ``backward`` is that result, still in backwards order. A frame's mask
    piece counts only when it is not much smaller than the mask usually is
    in the two seconds around it (under ``min_share`` of that area: a wrong
    hit in a blurred frame), and a hole of up to ``max_gap`` frames is filled
    from the frames on both sides of it.
    """
    passes = [_hard(forward)]
    if backward is not None:
        if backward.shape != forward.shape:
            raise ValueError(
                f"The two mask passes do not match: {forward.shape[0]} frames of "
                f"{forward.shape[2]}x{forward.shape[1]} against {backward.shape[0]} frames of "
                f"{backward.shape[2]}x{backward.shape[1]}."
            )
        passes.append(_hard(backward).flip(0))
    count = passes[0].shape[0]
    # Every separate piece is judged by its own size: a tracker that lost its
    # subject marks hands and background bits, each small, that together
    # would pass for a face.
    sizes = []
    for one in passes:
        per_frame = []
        for index in range(count):
            raise_if_interrupted()
            per_frame.append(_island_areas(one[index]) if bool(one[index].any()) else torch.zeros_like(one[index], dtype=torch.long))
        sizes.append(per_frame)
    largest = torch.tensor([[float(frame.max()) for frame in per_frame] for per_frame in sizes])
    joined = torch.zeros_like(passes[0])
    for index in range(count):  # The usual size near this frame, so something that slowly gets smaller is kept.
        near = largest[:, max(0, index - _NEAR_FRAMES) : index + _NEAR_FRAMES + 1]
        near = near[near > 50]
        usual = float(near.median()) if near.numel() else 0.0
        for per_frame in sizes:
            joined[index] |= per_frame[index] > min_share * usual
    have = joined.flatten(1).any(1).tolist()
    count, index = len(have), 0
    while index < count:
        if have[index]:
            index += 1
            continue
        end = index
        while end < count and not have[end]:
            end += 1
        if 0 < index and end < count and end - index <= max_gap:
            joined[index:end] = joined[index - 1] | joined[end]
        index = end
    return joined.float()


# -------------------------------------------------------------- the square


def mask_boxes(mask: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Per frame the mask's box (centre x, centre y, width, height) and whether anything was found.

    Loose specks are ignored. Frames with nothing get a box that glides
    between the frames around them. When no frame has anything, every frame
    gets a box in the middle of the picture, a third of its short side, and
    none counts as found.
    """
    count = mask.shape[0]
    boxes = np.full((count, 4), np.nan)
    for index in range(count):
        raise_if_interrupted()
        solid = _hard(mask[index])
        if int(solid.sum()) < _MIN_PIXELS:
            continue
        sizes = _island_areas(solid)
        kept = sizes >= max(_MIN_PIXELS, _SPECK_SHARE * float(sizes.max()))
        if int(kept.sum()) < _MIN_PIXELS:
            continue
        rows = torch.nonzero(kept.any(1)).flatten()
        cols = torch.nonzero(kept.any(0)).flatten()
        x0, x1, y0, y1 = int(cols[0]), int(cols[-1]), int(rows[0]), int(rows[-1])
        boxes[index] = [(x0 + x1) / 2, (y0 + y1) / 2, x1 - x0 + 1, y1 - y0 + 1]
    seen = ~np.isnan(boxes[:, 0])
    if not seen.any():
        height, width = int(mask.shape[1]), int(mask.shape[2])
        side = min(height, width) / 3
        boxes[:] = [width / 2, height / 2, side, side]
        return torch.from_numpy(boxes).float(), torch.from_numpy(seen)
    frames = np.arange(count)
    for column in range(4):
        boxes[:, column] = np.interp(frames, frames[seen], boxes[seen, column])
    return torch.from_numpy(boxes).float(), torch.from_numpy(seen)


def plan_track(mask: torch.Tensor, size: int = 768, room: float = 2.2, max_up: float = 6.0) -> FollowTrack:
    """A steady square around the mask for every frame.

    The square keeps the largest size of the frames near it, so a hand over
    a face does not shrink it, and it is never smaller than ``size / max_up``
    so a tiny face gets more room instead of more enlargement. Its centre is
    steadied as hard as it can be while the mask still sits well inside.
    """
    boxes, seen = mask_boxes(mask)
    box = boxes.numpy().astype(np.float64)
    count = len(box)
    big = np.maximum(box[:, 2], box[:, 3])
    held = np.array([big[max(0, i - _HOLD_FRAMES) : i + _HOLD_FRAMES + 1].max() for i in range(count)])
    sides = np.maximum(size / max_up, np.maximum(_time_gauss(held, 8), big / 1.5) * room)
    height, width = int(mask.shape[1]), int(mask.shape[2])
    slack = (sides - big) / 2
    for steadiness in _STEADY:
        cx, cy = _time_gauss(box[:, 0], steadiness), _time_gauss(box[:, 1], steadiness)
        if (np.abs(cx - box[:, 0]) <= slack * 0.6).all() and (np.abs(cy - box[:, 1]) <= slack * 0.6).all():
            break
    # Inside the picture wherever the square fits: the thing is in the picture, so a square pushed back in
    # still holds it, and nothing past the edge has to be made up.
    if (sides <= width).all():
        cx = np.clip(cx, sides / 2, width - sides / 2)
    if (sides <= height).all():
        cy = np.clip(cy, sides / 2, height - sides / 2)
    return FollowTrack(
        size=int(size),
        sides=torch.from_numpy(sides).float(),
        centers=torch.from_numpy(np.stack([cx, cy], 1)).float(),
        faces=torch.from_numpy(big).float(),
        seen=seen,
        boxes=boxes,
        steadiness=int(steadiness),
    )


# ------------------------------------------------------ cutting and laying back


def _crop_positions(track: FollowTrack, index: int, device) -> tuple[torch.Tensor, torch.Tensor, float]:
    cx, cy, side = _square(track, index)
    scale = side / track.size
    steps = (torch.arange(track.size, dtype=torch.float32, device=device) + 0.5) * scale - 0.5
    return cx - side / 2 + steps, cy - side / 2 + steps, scale


def cut_crop(images: torch.Tensor, track: FollowTrack) -> torch.Tensor:
    """The square of every frame at ``track.size`` pixels. Past the picture's edge its last pixels repeat.

    Never a mirror: a mirrored copy of a face sits unhidden beside the hidden one, and a model that is
    shown it draws the old person again.
    """
    out = torch.empty((images.shape[0], track.size, track.size, images.shape[-1]), dtype=images.dtype, device=images.device)
    height, width = images.shape[1:3]
    for index in range(images.shape[0]):
        raise_if_interrupted()
        xs, ys, scale = _crop_positions(track, index, images.device)
        planes = images[index].movedim(-1, 0).float()
        if scale > 1.15:  # Shrinking: soften first, or fine detail shimmers.
            sigma = 0.45 * math.sqrt(scale * scale - 1.0)
            margin = int(math.ceil(sigma * 3.0)) + 3
            left = max(0, int(math.floor(float(xs[0]))) - margin)
            right = min(width, int(math.ceil(float(xs[-1]))) + 1 + margin)
            top = max(0, int(math.floor(float(ys[0]))) - margin)
            bottom = min(height, int(math.ceil(float(ys[-1]))) + 1 + margin)
            if right - left >= 2 and bottom - top >= 2:
                planes = _blur_planes(planes[:, top:bottom, left:right], sigma)
                xs, ys = xs - left, ys - top
        cut = _sample(planes, xs, ys, "bicubic", "border")
        out[index] = cut.clamp(0.0, 1.0).movedim(0, -1).to(images.dtype)
    return out


def crop_masks(mask: torch.Tensor, track: FollowTrack) -> torch.Tensor:
    """The clip's mask inside every frame's square: 1 or 0, and 0 past the picture's edge."""
    out = torch.empty((mask.shape[0], track.size, track.size), dtype=torch.float32, device=mask.device)
    for index in range(mask.shape[0]):
        raise_if_interrupted()
        xs, ys, scale = _crop_positions(track, index, mask.device)
        plane = mask[index][None].float()
        if scale >= 1.5:  # Shrinking: widen the mask first, or a thin part (a finger, a strand) falls between samples.
            reach = int(round(scale)) // 2
            plane = functional.max_pool2d(plane[None], 2 * reach + 1, stride=1, padding=reach)[0]
        out[index] = (_sample(plane, xs, ys, "bilinear", "zeros")[0] > 0.5).float()
    return out


def lay_back(crop: torch.Tensor, track: FollowTrack, index: int, height: int, width: int):
    """One crop frame in the clip's pixels.

    Returns the pixels for the square's rectangle, cut to the picture, and
    that rectangle as (top, left, bottom, right). The crop may be any size:
    a model that returned another size than it was given still lines up.
    """
    cx, cy, side = _square(track, index)
    left = max(0, int(math.ceil(cx - side / 2 - 0.5)))
    right = min(width, int(math.floor(cx + side / 2 - 0.5)) + 1)
    top = max(0, int(math.ceil(cy - side / 2 - 0.5)))
    bottom = min(height, int(math.floor(cy + side / 2 - 0.5)) + 1)
    if right <= left or bottom <= top:
        return crop.new_zeros((0, 0, crop.shape[-1])), (0, 0, 0, 0)
    planes = crop.movedim(-1, 0).float()
    if planes.shape[-2] != planes.shape[-1]:
        planes = functional.interpolate(planes[None], size=(track.size, track.size), mode="bicubic", antialias=True)[0]
    cells = planes.shape[-1]
    if side / cells < 0.9:  # The crop was enlarged: shrink it by averaging first.
        cells = max(8, int(math.ceil(side)))
        planes = functional.interpolate(planes[None], size=(cells, cells), mode="area")[0]
    scale = side / cells
    us = (torch.arange(left, right, dtype=torch.float32, device=crop.device) + 0.5 - (cx - side / 2)) / scale - 0.5
    vs = (torch.arange(top, bottom, dtype=torch.float32, device=crop.device) + 0.5 - (cy - side / 2)) / scale - 0.5
    patch = _sample(planes, us, vs, "bicubic", "border").clamp(0.0, 1.0)
    return patch.movedim(0, -1), (top, left, bottom, right)


# -------------------------------------------------------------------- hiding


_HIDE_BLOCKS = 7.0  # blur blocks across the hidden thing


def hide_area(crop: torch.Tensor, crop_mask: torch.Tensor, track: FollowTrack, outline: float):
    """The crop with the marked area blurred away, for a model that must not see what was there.

    ``outline`` (percent of the mask's size) also takes in the edge around
    the mask: jaw, chin, cheek line. Returns the blurred copy, the area to
    redraw in every frame, and one keep mask that is white where no frame
    redraws anything.
    """
    side = crop.shape[1]
    hidden = torch.empty_like(crop)
    redraw = torch.empty_like(crop_mask)
    union = torch.zeros_like(crop_mask[0])
    rim = max(1, round(0.015 * side))
    for index in range(crop.shape[0]):
        raise_if_interrupted()
        area = crop_mask[index]
        if outline > 0 and bool(area.any()):
            reach = float(track.faces[index]) / float(track.sides[index]) * side * outline / 200.0
            area = _grow_round(area, max(1, round(reach)))
        union = torch.maximum(union, area)
        redraw[index] = grow_shrink_mask(area[None], max(1, round(0.02 * side)))[0]
        if not bool(area.any()):
            hidden[index] = crop[index]
            continue
        weight = blur_mask(grow_shrink_mask(area[None], rim), 0.012 * side)[0].unsqueeze(-1)
        planes = crop[index].movedim(-1, 0).float()[None]
        # How coarse the blur is goes by the size of the thing, not of the crop: about seven blocks across
        # it. A fixed block hid a small face well and left a big one (a close-up) easy to recognise, and a
        # model that can recognise the old face keeps it.
        thing = float(track.faces[index]) / float(track.sides[index]) * side
        block = max(side / 32.0, thing / _HIDE_BLOCKS)
        cells = max(1, round(side / block))
        flat = functional.interpolate(planes, size=(cells, cells), mode="area")
        flat = functional.interpolate(flat, size=(side, side), mode="bilinear", align_corners=False)[0]
        flat = _blur_planes(flat, max(0.03 * side, 0.9 * block)).movedim(0, -1).to(crop.dtype)
        mixed = crop[index] * (1.0 - weight) + flat * weight
        hidden[index] = torch.where(weight > 0, mixed, crop[index])
    keep = 1.0 - grow_shrink_mask(union[None], max(1, round(0.03 * side)))
    return hidden, redraw, keep


def draw_shapes(hidden: torch.Tensor, shapes: torch.Tensor) -> torch.Tensor:
    """The hidden crop with ``shapes`` drawn on it as plain white, with a dark edge.

    A hidden face has no mouth or eyes, so a model that redraws it makes up how they move. The bare
    shapes of the lips and eyes tell it where they are and how open, and nothing about whose they were.
    """
    side = hidden.shape[1]
    edge = max(1, round(side / 300.0))
    out = hidden.clone()
    for index in range(hidden.shape[0]):
        raise_if_interrupted()
        shape = shapes[index] >= 0.5
        if not bool(shape.any()):
            continue
        around = grow_shrink_mask(shape[None].float(), edge)[0] >= 0.5
        out[index][around] = 0.0
        out[index][shape] = 1.0
    return out


# ------------------------------------------------------------------- pasting


def _detail(rgb: torch.Tensor, where: torch.Tensor) -> float:
    """How much fine detail a picture has where ``where`` is set."""
    grey = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    padded = functional.pad(grey[None, None], (1, 1, 1, 1), mode="replicate")[0, 0]
    edges = (padded[:-2, 1:-1] + padded[2:, 1:-1] + padded[1:-1, :-2] + padded[1:-1, 2:] - 4.0 * grey).abs()
    return float(edges[where].mean())


def _fade_at_square_edge(weight: torch.Tensor, rect, height: int, width: int, reach: int) -> torch.Tensor:
    """The paste weight brought to zero at the square's own edges.

    With little room the grown mask can reach the square's edge, and the
    redraw ends there: without this the paste would stop in a hard line. An
    edge that is the picture's own edge is left alone.
    """
    top, left, bottom, right = rect
    rows, cols = weight.shape
    for at_edge, size, dim, from_start in (
        (top > 0, rows, 0, True),
        (bottom < height, rows, 0, False),
        (left > 0, cols, 1, True),
        (right < width, cols, 1, False),
    ):
        steps = min(reach, size)
        if not at_edge or steps < 1:
            continue
        ramp = torch.ones(size, dtype=weight.dtype, device=weight.device)
        fade = torch.arange(steps, dtype=weight.dtype, device=weight.device) / steps
        if from_start:
            ramp[:steps] = fade
        else:
            ramp[size - steps :] = fade.flip(0)
        weight = weight * (ramp.view(-1, 1) if dim == 0 else ramp.view(1, -1))
    return weight


def _tone(lab: torch.Tensor, where: torch.Tensor) -> torch.Tensor:
    values = lab[where]
    return torch.cat([values.mean(0), values.std(0) + 1e-3])


def paste_back(
    frames: torch.Tensor,
    redrawn: torch.Tensor,
    mask: torch.Tensor,
    track: FollowTrack,
    grow: float,
    leave_alone: torch.Tensor | None = None,
    tone_match: bool = True,
    motion_smear: bool = True,
):
    """The redrawn squares laid back into the clip, only where the mask was.

    ``grow`` (percent of the mask's size) widens the pasted area a little so
    the old outline is not left behind. ``leave_alone`` marks what is never
    pasted over, such as the clip's own hair. Frames without a mask, and
    frames the redraw has no frame for, come back as they were. Returns the
    frames, the blend weight per frame, and a report.
    """
    count, height, width = frames.shape[:3]
    out = frames.clone()
    alpha = torch.zeros((count, height, width), dtype=torch.float32, device=frames.device)
    usable = min(count, redrawn.shape[0])
    work: dict[int, dict] = {}
    for index in range(usable):
        raise_if_interrupted()
        if not bool(track.seen[index]):
            continue
        patch, (top, left, bottom, right) = lay_back(redrawn[index][..., :3].to(frames.device), track, index, height, width)
        if patch.numel() == 0:
            continue
        face = float(track.faces[index])
        area = _grow_round(_hard(mask[index]).float(), max(1, round(face * grow / 200.0)) if grow > 0 else 0)
        if leave_alone is not None:
            spare = leave_alone[index if leave_alone.shape[0] > 1 else 0]
            area = torch.where(spare > 0.5, torch.zeros_like(area), area)
        soft = max(1.0, face * 0.035)
        weight = blur_mask(area[top:bottom, left:right][None].contiguous(), soft)[0]
        weight = _fade_at_square_edge(weight, (top, left, bottom, right), height, width, int(math.ceil(soft * 3.0)))
        if not bool((weight > 0).any()):
            continue
        strong = weight > 0.5
        item = {"rect": (top, left, bottom, right), "weight": weight, "new": patch, "strong": strong, "tone": None}
        if int(strong.sum()) >= 64:
            clip_lab = rgb_to_lab(frames[index, top:bottom, left:right, :3].float())
            item["tone"] = torch.cat([_tone(clip_lab, strong), _tone(rgb_to_lab(patch), strong)])
        work[index] = item

    toned = [index for index in sorted(work) if work[index]["tone"] is not None]
    tone_gap = 0.0
    if toned:
        table = torch.stack([work[index]["tone"] for index in toned]).cpu().numpy().astype(np.float64)
        tone_gap = float(np.median(np.abs(table[:, 0] - table[:, 6])))
        if tone_match:  # The new skin takes the clip's colour; the correction is steadied over time.
            table = np.stack([_time_gauss(table[:, column], 5) for column in range(12)], 1)
            for index, row in zip(toned, table):
                item = work[index]
                row = torch.from_numpy(row).to(item["new"])
                lab = rgb_to_lab(item["new"])
                lab = (lab - row[6:9]) * (row[3:6] / row[9:12]).clamp(0.6, 1.6) + row[0:3]
                item["new"] = lab_to_rgb(lab)

    smeared = 0
    if toned and motion_smear:  # A fast move smears the clip's face: smear the new one as much.
        clip_detail = np.array([
            _detail(frames[i, work[i]["rect"][0] : work[i]["rect"][2], work[i]["rect"][1] : work[i]["rect"][3], :3].float(), work[i]["strong"])
            for i in toned
        ])
        new_detail = np.array([_detail(work[i]["new"], work[i]["strong"]) for i in toned])
        clip_top, new_top = max(1e-9, np.percentile(clip_detail, 90)), max(1e-9, np.percentile(new_detail, 90))
        boxes = track.boxes
        step = torch.linalg.norm(boxes[1:, :2] - boxes[:-1, :2], dim=1).numpy() if count > 1 else np.zeros(0)
        step = np.concatenate([step[:1], step]) if len(step) else np.zeros(count)
        after = np.concatenate([step[1:], step[-1:]])
        speed = np.maximum(step, after) / np.maximum(1.0, track.faces.numpy())
        for place, index in enumerate(toned):
            clip_share, new_share = clip_detail[place] / clip_top, new_detail[place] / new_top
            if clip_share >= 0.75 * new_share or speed[index] < 0.05:
                continue
            item = work[index]
            planes = item["new"].movedim(-1, 0)
            best = item["new"]
            for part in _SMEAR_STEPS:
                best = _blur_planes(planes, max(0.4, part * float(track.faces[index]))).movedim(0, -1)
                if _detail(best, item["strong"]) / new_top <= clip_share * 1.1:
                    break
            item["new"] = best
            smeared += 1

    for index, item in work.items():
        top, left, bottom, right = item["rect"]
        weight = item["weight"].unsqueeze(-1)
        old = frames[index, top:bottom, left:right, :3]
        mixed = (old.float() * (1.0 - weight) + item["new"] * weight).to(frames.dtype)
        out[index, top:bottom, left:right, :3] = torch.where(weight > 0, mixed, old)
        alpha[index, top:bottom, left:right] = item["weight"]

    report = {
        "pasted": len(work),
        "left": max(0, count - redrawn.shape[0]),
        "unseen": int((~track.seen).sum()),
        "smeared": smeared,
        "tone_gap": tone_gap,
        "tone_warning": tone_gap > TONE_WARN,
    }
    return out, alpha, report
