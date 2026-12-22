"""Mask by Name helpers: what to do with what was found.

The search itself is ComfyUI's own SAM 3 Detect, called from the node. Here
is everything around it that needs no model: cleaning the typed name, cutting
the detector's stack of masks back into one stack per picture, choosing among
several matches, the cut-out, the tinted preview and the messages. Torch only,
so tests run without ComfyUI.
"""

from __future__ import annotations

import torch
import torch.nn.functional as F

from ._mask_helpers import close_gaps, remove_specks

SEVERAL = ("all of them", "the biggest")
IF_NOTHING = ("stop the run", "empty mask")
NAME_MAX = 200
# SAM 3 returns one match per name unless it is asked for more.
MATCHES_MAX = 16
# How sure SAM 3 must be by default. Measured on 16 pictures: the right name
# scored 0.89 to 0.99 and small real things (lips, shoes, a strap) 0.67 to
# 0.79, while a name that was not in the picture scored above 0.5 half the
# time and above 0.7 in 2 of 80 tries. ComfyUI's own default of 0.5 would
# "find" something for every second wrong name.
SURENESS = 0.7

# Zoom in: the window is this many times the thing's longer side, so SAM 3
# still sees what the thing sits in. A window that would not show it at least
# ZOOM_MIN times bigger is not worth a second search.
ZOOM_CONTEXT = 3.0
ZOOM_MIN = 1.4
# A closer match counts when most of it lies on the first one, grown by half
# its size; a second look with under a third of the first lost the thing.
ZOOM_REACH = 0.5
ZOOM_MOSTLY = 0.5
ZOOM_LOST = 1.0 / 3.0
# The size SAM 3 reads every picture at.
SAM3_SIZE = 1008

# The preview tint: the pack teal, a little lighter so it reads on dark pictures.
TINT = (0.0, 0.78, 0.74)
OUTLINE = (0.47, 1.0, 0.94)
TINT_STRENGTH = 0.5

NO_NAME = 'Mask by Name: type what to find, like "the dog" or "the jacket".'
NEEDS_SAM3 = (
    "Mask by Name needs ComfyUI 0.20 or newer. It uses ComfyUI's own SAM 3 "
    "Detect node, and this ComfyUI does not have it."
)
NOT_SAM3 = (
    "Mask by Name could not search the picture. Wire model and clip from a "
    "Load Checkpoint that loads the SAM 3 file (sam3.1_multiplex_fp16.safetensors)."
)


def clean_name(name) -> str:
    """The typed name with stray spaces and line breaks gone."""
    return " ".join(str(name or "").split())[:NAME_MAX]


def search_text(name: str, limit: int = MATCHES_MAX) -> str:
    """The name as ComfyUI's SAM 3 text reader wants it.

    It takes names separated by commas and returns one match per name unless
    a name ends in ":N". Every name here asks for up to `limit`, so two
    scarves are both found; a count the person typed is left alone."""
    parts = []
    for part in clean_name(name).replace("(", "").replace(")", "").split(","):
        part = part.strip()
        if not part:
            continue
        head, colon, tail = part.rpartition(":")
        if colon and head.strip() and tail.strip().replace(".", "", 1).isdigit():
            parts.append(f"{head.strip()}:{tail.strip()}")
        else:
            parts.append(f"{part.rstrip(':').strip()}:{int(limit)}")
    return ", ".join(parts)


def nothing_message(name: str) -> str:
    """What the run stops with when the name matches nothing."""
    return (
        f'Mask by Name: nothing called "{name}" was found in the picture. '
        "Try another name, or lower Sureness under More."
    )


def split_by_frame(masks: torch.Tensor, counts: list[int]) -> list[torch.Tensor]:
    """One stack of masks per picture.

    The detector returns every match of every picture in one N x H x W stack,
    with how many each picture had. A count that does not add up (a detector
    that changed what it returns) is an error here, not a silent wrong mask.
    """
    if not isinstance(masks, torch.Tensor) or masks.ndim != 3:
        raise ValueError("Mask by Name expected the detector's masks as one N x H x W stack.")
    total = sum(int(count) for count in counts)
    if total != int(masks.shape[0]):
        raise ValueError(
            f"Mask by Name got {int(masks.shape[0])} masks for {total} matches; "
            "the detector's answer does not add up."
        )
    frames = []
    start = 0
    for count in counts:
        frames.append(masks[start:start + int(count)])
        start += int(count)
    return frames


def pick(found: torch.Tensor, several: str) -> torch.Tensor:
    """One H x W mask from a picture's matches: all of them joined, or the
    biggest one. No match gives an empty mask."""
    if found.shape[0] == 0:
        return torch.zeros(found.shape[1:], dtype=torch.float32, device=found.device)
    found = found.float().clamp(0.0, 1.0)
    if several == "the biggest" and found.shape[0] > 1:
        areas = found.flatten(1).sum(dim=1)
        return found[int(areas.argmax())]
    return found.amax(dim=0)


def _box(mask: torch.Tensor) -> tuple[int, int, int, int] | None:
    """Left, top, right and bottom of what an H x W mask holds; None for nothing."""
    solid = mask > 0.5
    rows, cols = solid.any(dim=1).nonzero().flatten(), solid.any(dim=0).nonzero().flatten()
    if rows.numel() == 0:
        return None
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def _grown(box, reach: float) -> tuple[float, float, float, float]:
    """The box with `reach` times its longer side added all round."""
    left, top, right, bottom = box
    more = reach * max(right - left, bottom - top)
    return left - more, top - more, right + more, bottom + more


def zoom_windows(found: torch.Tensor) -> list[tuple[tuple[int, int, int, int], list[int]]]:
    """Where to look a second time: ``(left, top, right, bottom)`` with the
    matches each window is for. Matches next to each other (an upper and a
    lower lip) share one. Things that already fill much of the picture get
    none, because looking closer would not show them any bigger."""
    height, width = int(found.shape[1]), int(found.shape[2])
    groups: list[tuple[tuple[int, int, int, int], list[int]]] = []
    for index in range(int(found.shape[0])):
        box = _box(found[index])
        if box is None:
            continue
        members, apart = [index], []
        for other, its in groups:
            near = _grown(other, ZOOM_REACH / 2)
            if box[0] < near[2] and near[0] < box[2] and box[1] < near[3] and near[1] < box[3]:
                box = (min(box[0], other[0]), min(box[1], other[1]), max(box[2], other[2]), max(box[3], other[3]))
                members += its
            else:
                apart.append((other, its))
        groups = apart + [(box, sorted(members))]
    windows = []
    for (left, top, right, bottom), members in groups:
        side = round(ZOOM_CONTEXT * max(right - left, bottom - top))
        if side * ZOOM_MIN > max(height, width):
            continue
        wide, tall = min(side, width), min(side, height)
        x = min(max(0, (left + right - wide) // 2), width - wide)
        y = min(max(0, (top + bottom - tall) // 2), height - tall)
        windows.append(((x, y, x + wide, y + tall), members))
    return windows


def enlarge(window: torch.Tensor) -> torch.Tensor:
    """A 1 x H x W x C window at the size SAM 3 reads, so its mask comes back
    finer than the picture's own pixels. Never made smaller."""
    height, width = int(window.shape[1]), int(window.shape[2])
    scale = SAM3_SIZE / max(height, width)
    if scale <= 1.0:
        return window
    size = (max(1, round(height * scale)), max(1, round(width * scale)))
    big = F.interpolate(window[..., :3].movedim(-1, 1).float(), size=size, mode="bicubic", align_corners=False)
    return big.clamp(0.0, 1.0).movedim(1, -1)


def closer_mask(found: torch.Tensor, first: torch.Tensor, one: bool) -> torch.Tensor | None:
    """The second look's mask for one window, at the window's own size, or None
    when it did worse than `first`. A mask made finer than the picture comes
    down as a smooth edge: a pixel half covered is half selected.

    Only matches that lie on the first look's thing count: the window shows
    its neighbours too. ``one`` keeps the single match closest to the first.
    The hairline between two parts found apart is closed, and loose dots go;
    a real opening, such as a mouth, stays."""
    if found.shape[0] == 0:
        return None
    own_size = tuple(first.shape)
    height, width = int(found.shape[1]), int(found.shape[2])
    first = F.interpolate(first.float()[None, None], size=(height, width), mode="nearest")[0, 0]
    box = _box(first)
    if box is None:
        return None
    left, top, right, bottom = _grown(box, ZOOM_REACH)
    left, top = max(0, int(left)), max(0, int(top))
    right, bottom = min(width, int(right) + 1), min(height, int(bottom) + 1)
    found = (found > 0.5).float()
    areas = found.flatten(1).sum(dim=1)
    inside = found[:, top:bottom, left:right].flatten(1).sum(dim=1)
    found = found[(areas > 0) & (inside >= ZOOM_MOSTLY * areas)]
    if found.shape[0] == 0:
        return None
    solid = (first > 0.5).float()
    if one and found.shape[0] > 1:
        shared = (found * solid).flatten(1).sum(dim=1)
        joined = torch.maximum(found, solid.unsqueeze(0)).flatten(1).sum(dim=1)
        found = found[int((shared / joined).argmax())].unsqueeze(0)
    mask = found.amax(dim=0, keepdim=True)
    longest = max(box[2] - box[0], box[3] - box[1])
    if found.shape[0] > 1:
        mask = close_gaps(mask, max(1, round(longest / 60)))
    # Loose bits under 1 % of the thing, said as a percent of the window.
    mask = remove_specks(mask, float(mask.sum()) / (height * width))[0]
    if float(mask.sum()) < ZOOM_LOST * float(solid.sum()):
        return None
    if (height, width) == own_size:
        return mask
    return F.interpolate(mask[None, None], size=own_size, mode="area")[0, 0]


def cut_out(image: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    """The picture with the mask as its see-through channel (B x H x W x 4).

    One mask for a batch of pictures is used for each of them."""
    rgb = image[..., :3]
    if rgb.shape[-1] == 1:
        rgb = rgb.expand(-1, -1, -1, 3)
    alpha = mask.to(device=rgb.device, dtype=rgb.dtype).clamp(0.0, 1.0)
    if alpha.shape[0] != rgb.shape[0]:
        alpha = alpha[:1].expand(rgb.shape[0], -1, -1)
    return torch.cat([rgb, alpha.unsqueeze(-1)], dim=-1)


def tint_preview(image: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    """The first picture with what was found tinted teal and outlined.

    The outline's width follows the picture's size, so it reads the same on
    a small preview of a large picture."""
    frame = image[:1, ..., :3].detach().float().cpu().clamp(0.0, 1.0)
    found = mask[:1].detach().float().cpu().clamp(0.0, 1.0).unsqueeze(-1)
    tint = torch.tensor(TINT, dtype=torch.float32).view(1, 1, 1, 3)
    out = frame * (1.0 - TINT_STRENGTH * found) + tint * (TINT_STRENGTH * found)
    height, width = int(frame.shape[1]), int(frame.shape[2])
    reach = max(1, round(min(height, width) / 300))
    plane = found.movedim(-1, 1)
    size = 2 * reach + 1
    grown = F.max_pool2d(plane, size, stride=1, padding=reach)
    shrunk = 1.0 - F.max_pool2d(1.0 - plane, size, stride=1, padding=reach)
    edge = ((grown - shrunk) > 0.5).float().movedim(1, -1)
    line = torch.tensor(OUTLINE, dtype=torch.float32).view(1, 1, 1, 3)
    return out * (1.0 - edge) + line * edge


__all__ = [
    "IF_NOTHING",
    "MATCHES_MAX",
    "NEEDS_SAM3",
    "NOT_SAM3",
    "NO_NAME",
    "SEVERAL",
    "SURENESS",
    "clean_name",
    "closer_mask",
    "cut_out",
    "enlarge",
    "nothing_message",
    "pick",
    "search_text",
    "split_by_frame",
    "tint_preview",
    "zoom_windows",
]
