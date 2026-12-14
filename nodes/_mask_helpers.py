"""Mask refinement helpers shared by AusBoss nodes."""

from __future__ import annotations

import math

import torch
import torch.nn.functional as functional

from ._execution_helpers import raise_if_interrupted

try:
    from scipy.ndimage import binary_fill_holes as _scipy_fill_holes
    from scipy.ndimage import label as _scipy_label
except Exception:  # scipy is optional; the torch fallback below covers it.
    _scipy_fill_holes = None
    _scipy_label = None

_HOLE_CONNECTIVITY = ((1, 1, 1),) * 3


# Core Load Image returns a 64x64 mask of zeros when the picture has no
# painted mask (no alpha channel), whatever the picture's own size. Picking
# a new picture after painting one gives the same stand-in, because the new
# file carries no mask.
UNPAINTED_MASK_SIZE = (64, 64)
NO_MASK_PAINTED = (
    "No mask painted: right-click your picture, choose Open in MaskEditor, "
    "paint the area, then click Save."
)


def is_unpainted_mask(mask) -> bool:
    """True for core Load Image's stand-in: a 64x64 mask of zeros."""
    return (
        isinstance(mask, torch.Tensor)
        and mask.ndim in (2, 3)
        and tuple(int(side) for side in mask.shape[-2:]) == UNPAINTED_MASK_SIZE
        and not bool(mask.any())
    )


def mask_size_mismatch(mask: torch.Tensor, height: int, width: int) -> str:
    """Why this mask cannot go with a width x height picture, in plain words."""
    if is_unpainted_mask(mask):
        return NO_MASK_PAINTED
    mask_height, mask_width = (int(side) for side in mask.shape[-2:])
    return (
        f"The mask is {mask_width}x{mask_height} but the picture is {width}x{height}. "
        "Use the mask made for this picture: right-click the picture, choose "
        "Open in MaskEditor, paint the area, then click Save."
    )


def _as_bhw(mask: torch.Tensor) -> torch.Tensor:
    if isinstance(mask, torch.Tensor) and mask.ndim == 2:
        mask = mask.unsqueeze(0)
    if not isinstance(mask, torch.Tensor) or mask.ndim != 3:
        raise ValueError("Mask Refine expected a BHW MASK.")
    if mask.shape[0] == 0:
        raise ValueError("Mask Refine needs at least one mask; the mask batch is empty.")
    return mask.float().clamp(0.0, 1.0)


# Growing or blurring a whole clip at once costs the CPU many times the mask's
# own size, so long batches go a few frames at a time. Same result to the bit.
MASK_CHUNK = 8


def _within_support(mask: torch.Tensor, reach: int, run) -> torch.Tensor:
    """Run a neighbourhood filter only where it can change anything.

    ``run`` is a grow, shrink or blur whose output pixel reads the input no
    further than ``reach`` pixels away, and gives exactly 0 where all it
    reads is 0. Outside the nonzero pixels grown by ``reach`` the result is
    therefore 0, so the filter runs on a window around them, grown by twice
    the reach: every pixel kept from it reads only what it would read on the
    whole frame, and at the frame's own edge the window ends there too, so
    edge padding behaves the same. A box drawn on a big photo then costs the
    box, not the photo; an empty mask costs one scan.
    """
    if mask.ndim != 3 or mask.numel() == 0:
        return run(mask)
    height, width = int(mask.shape[1]), int(mask.shape[2])
    nonzero = (mask != 0).any(dim=0)
    rows = torch.nonzero(nonzero.any(dim=1)).flatten()
    if rows.numel() == 0:
        return torch.zeros_like(mask)
    cols = torch.nonzero(nonzero.any(dim=0)).flatten()
    top, bottom = int(rows[0]), int(rows[-1]) + 1
    left, right = int(cols[0]), int(cols[-1]) + 1
    wy0, wy1 = max(0, top - 2 * reach), min(height, bottom + 2 * reach)
    wx0, wx1 = max(0, left - 2 * reach), min(width, right + 2 * reach)
    # Most of the frame anyway: the copies would cost more than they save.
    if (wy1 - wy0) * (wx1 - wx0) * 2 > height * width:
        return run(mask)
    window = run(mask[:, wy0:wy1, wx0:wx1].contiguous())
    oy0, oy1 = max(0, top - reach), min(height, bottom + reach)
    ox0, ox1 = max(0, left - reach), min(width, right + reach)
    result = torch.zeros_like(mask)
    result[:, oy0:oy1, ox0:ox1] = window[:, oy0 - wy0 : oy1 - wy0, ox0 - wx0 : ox1 - wx0]
    return result


def grow_shrink_mask(mask: torch.Tensor, pixels: int) -> torch.Tensor:
    """Dilate (positive) or erode (negative) by whole pixels; soft values survive.

    One separable pass, not ``pixels`` iterated 3x3 pools: n 3x3 dilations
    equal a single (2n+1)-square dilation, and a square max filter splits
    into a horizontal then a vertical 1-D pass. Same result to the bit -
    max is order-free and the -inf padding composes identically - for a
    fraction of the work: two passes however far the mask moves, instead of
    2n full-image pools. Measured at 32 px on a 16-frame 1080p batch this
    is ~5x; the matting trimap, which used to pay it per frame, gains more.
    """
    steps = abs(int(pixels))
    if steps == 0:
        return mask
    return _within_support(mask, steps, lambda part: _grow_shrink_full(part, pixels, steps))


def _grow_shrink_full(mask: torch.Tensor, pixels: int, steps: int) -> torch.Tensor:
    if mask.shape[0] > MASK_CHUNK:
        return torch.cat([_grow_shrink_full(part, pixels, steps) for part in mask.split(MASK_CHUNK)])
    if pixels > 0:
        return _running_max(_running_max(mask, steps, 2), steps, 1)
    return -_running_max(_running_max(-mask, steps, 2), steps, 1)


def _running_max(values: torch.Tensor, steps: int, dim: int) -> torch.Tensor:
    """Max over the ``2 * steps + 1`` pixels centred on each pixel along ``dim``.

    The same numbers as a max pool with that kernel and ``steps`` of -inf
    padding, but by doubling: after k passes each pixel holds the max of the
    2**k pixels from it on, and two such overlapping runs cover the whole
    window. Max is exact in any order, so this matches the pool to the bit,
    in about log2 of the window passes instead of one read per window pixel.
    """
    size = 2 * steps + 1
    length = values.shape[dim]
    pad_shape = list(values.shape)
    pad_shape[dim] = steps
    edge = values.new_full(pad_shape, float("-inf"))
    run = torch.cat((edge, values, edge), dim=dim)
    width = 1
    while width * 2 <= size:
        count = run.shape[dim] - width
        run = torch.maximum(run.narrow(dim, 0, count), run.narrow(dim, width, count))
        width *= 2
    if width == size:
        return run.narrow(dim, 0, length).contiguous()
    return torch.maximum(run.narrow(dim, 0, length), run.narrow(dim, size - width, length))


def _torch_fill_holes(solid: torch.Tensor) -> torch.Tensor:
    """Flood the border-connected background; whatever is left inside is a hole."""
    background = ~solid
    reachable = torch.zeros_like(background)
    reachable[:, 0, :] = background[:, 0, :]
    reachable[:, -1, :] = background[:, -1, :]
    reachable[:, :, 0] = background[:, :, 0]
    reachable[:, :, -1] = background[:, :, -1]
    while True:
        grown = (
            functional.max_pool2d(
                reachable.float().unsqueeze(1), kernel_size=3, stride=1, padding=1
            )
            .squeeze(1)
            .bool()
            & background
        )
        if torch.equal(grown, reachable):
            break
        reachable = grown
    return solid | (background & ~reachable)


def _hole_limit(max_hole_size: float, height: int, width: int) -> float | None:
    """The largest hole to fill, in pixels; None fills every hole.

    max_hole_size is a percent of the frame's area. 0 means no limit, and so
    does anything from 100 up, since no hole is bigger than the frame; a
    value that is not a number leaves the fill unlimited too.
    """
    percent = float(max_hole_size)
    if not math.isfinite(percent) or percent <= 0.0 or percent >= 100.0:
        return None
    return percent / 100.0 * height * width


def _torch_hole_areas(holes: torch.Tensor) -> torch.Tensor:
    """Each hole pixel's hole size in pixels, 0 elsewhere, for one HW frame.

    Holes are 8-connected, the way _torch_fill_holes floods them. Every hole
    pixel starts with its own index; each pass takes the largest index in
    its 3x3 neighbourhood, then the index held by the pixel that index names
    (both stay inside the same hole), until every hole holds one index.
    """
    height, width = holes.shape
    inside = holes.reshape(-1)
    zero = torch.zeros((), dtype=torch.float64, device=holes.device)
    index = torch.arange(1, height * width + 1, dtype=torch.float64, device=holes.device)
    labels = torch.where(inside, index, zero)
    while True:
        spread = functional.max_pool2d(
            labels.view(1, 1, height, width), kernel_size=3, stride=1, padding=1
        ).reshape(-1)
        spread = torch.where(inside, spread, zero)
        spread = torch.where(inside, spread[(spread.long() - 1).clamp(min=0)], zero)
        if torch.equal(spread, labels):
            break
        labels = spread
    _, hole_of, sizes = torch.unique(labels, return_inverse=True, return_counts=True)
    return torch.where(inside, sizes[hole_of], 0).view(height, width)


def _fill_small_holes(solid: torch.Tensor, limit: float) -> torch.Tensor:
    """Fill only the enclosed holes of at most `limit` pixels, frame by frame."""
    frames = []
    for layer in solid:
        raise_if_interrupted()
        if _scipy_fill_holes is not None:
            array = layer.cpu().numpy()
            holes = _scipy_fill_holes(array, structure=_HOLE_CONNECTIVITY) & ~array
            labels, _count = _scipy_label(holes, structure=_HOLE_CONNECTIVITY)
            labels = torch.from_numpy(labels).long()
            small = torch.bincount(labels.reshape(-1)) <= limit
            small[0] = False  # label 0 is everything that is not a hole
            frames.append(torch.from_numpy(array) | small[labels])
        else:
            layer = layer.cpu()  # the sizes count in float64, which not every device has
            holes = _torch_fill_holes(layer.unsqueeze(0))[0] & ~layer
            frames.append(layer | (holes & (_torch_hole_areas(holes) <= limit)))
    return torch.stack(frames).to(solid.device)


def fill_mask_holes(mask: torch.Tensor, max_hole_size: float = 0.0) -> torch.Tensor:
    """Fill the unselected areas the mask closes all the way round.

    An area touching the frame's edge is never a hole. With max_hole_size
    (a percent of the frame's area) above 0, only holes up to that size are
    filled, so a subject someone left unselected stays out of the mask.
    """
    solid = mask >= 0.5
    limit = _hole_limit(max_hole_size, mask.shape[-2], mask.shape[-1])
    if limit is not None:
        filled = _fill_small_holes(solid, limit)
    elif _scipy_fill_holes is not None:
        filled = torch.stack(
            [torch.from_numpy(_scipy_fill_holes(layer.cpu().numpy(), structure=_HOLE_CONNECTIVITY)) for layer in solid]
        ).to(mask.device)
    else:
        filled = _torch_fill_holes(solid)
    return torch.maximum(mask, filled.to(mask.dtype))


def _island_areas(solid: torch.Tensor) -> torch.Tensor:
    """Each pixel's island size in pixels (8-connected), 0 off the islands, for one HW frame."""
    if _scipy_label is not None:
        labels, _count = _scipy_label(solid.cpu().numpy(), structure=[[1, 1, 1], [1, 1, 1], [1, 1, 1]])
        labels = torch.from_numpy(labels).long()
        sizes = torch.bincount(labels.reshape(-1))
        sizes[0] = 0
        return sizes[labels].to(solid.device)
    return _torch_hole_areas(solid.cpu()).to(solid.device)


def remove_specks(mask: torch.Tensor, max_speck_size: float = 0.0) -> torch.Tensor:
    """Drop the loose bits of the mask up to max_speck_size percent of the
    frame's area: every separate island at or under that size goes, with the
    faint pixels around it. 0 (or anything that is not a number) keeps
    everything; 100 drops every island."""
    percent = float(max_speck_size)
    if not math.isfinite(percent) or percent <= 0.0:
        return mask
    limit = min(percent, 100.0) / 100.0 * mask.shape[-2] * mask.shape[-1]
    frames = []
    for layer in mask:
        raise_if_interrupted()
        solid = layer >= 0.5
        speck = solid & (_island_areas(solid) <= limit)
        if not bool(speck.any()):
            frames.append(layer)
            continue
        # The faint rim just round a speck goes with it.
        rim = (grow_shrink_mask(speck.to(layer.dtype).unsqueeze(0), 2)[0] > 0) & ~solid
        frames.append(torch.where(speck | rim, torch.zeros_like(layer), layer))
    return torch.stack(frames)


def close_gaps(mask: torch.Tensor, pixels: int) -> torch.Tensor:
    """Join parts that nearly touch and close cracks up to about twice
    `pixels` wide: grow by `pixels`, then shrink back by as much. Outlines
    with no gap nearby end where they were."""
    steps = max(0, int(pixels))
    if steps == 0:
        return mask
    # Room round the frame, so a part near the edge is not glued to it: the
    # shrink takes nothing from the frame's own edge.
    padded = functional.pad(mask, (steps, steps, steps, steps))
    closed = grow_shrink_mask(grow_shrink_mask(padded, steps), -steps)
    return closed[:, steps:-steps, steps:-steps].contiguous()


def grow_in_time(mask: torch.Tensor, frames: int) -> torch.Tensor:
    """Each frame also takes the mask of the `frames` frames before and after
    it (the most of them at each pixel). The first and last frames use the
    neighbours they have."""
    steps = max(0, int(frames))
    if steps == 0 or mask.shape[0] < 2:
        return mask
    return _running_max(mask, min(steps, mask.shape[0] - 1), 0)


def smooth_in_time(mask: torch.Tensor, frames: int) -> torch.Tensor:
    """Each frame becomes the average of itself and the `frames` frames
    before and after it. The first and last frames average the neighbours
    they have."""
    steps = max(0, int(frames))
    count = mask.shape[0]
    if steps == 0 or count < 2:
        return mask
    # One running sum of the frames in reach, a frame at a time, so a long
    # clip needs one extra frame of memory, not a copy of the whole clip.
    out = torch.empty_like(mask)
    window = torch.zeros(mask.shape[1:], dtype=torch.float32, device=mask.device)
    first, last = 0, -1
    for index in range(count):
        raise_if_interrupted()
        while last < min(count - 1, index + steps):
            last += 1
            window += mask[last].float()
        while first < index - steps:
            window -= mask[first].float()
            first += 1
        out[index] = (window / (last - first + 1)).clamp(0.0, 1.0).to(mask.dtype)
    return out


def blur_mask(mask: torch.Tensor, sigma: float) -> torch.Tensor:
    if sigma <= 0.0:
        return mask
    radius = max(1, int(math.ceil(float(sigma) * 3.0)))
    return _within_support(mask, radius, lambda part: _blur_full(part, sigma, radius))


def _blur_full(mask: torch.Tensor, sigma: float, radius: int) -> torch.Tensor:
    if mask.shape[0] > MASK_CHUNK:
        return torch.cat([_blur_full(part, sigma, radius) for part in mask.split(MASK_CHUNK)])
    coords = torch.arange(-radius, radius + 1, dtype=torch.float32, device=mask.device)
    kernel = torch.exp(-(coords**2) / (2.0 * float(sigma) ** 2))
    kernel = kernel / kernel.sum()
    blurred = mask.unsqueeze(1)
    blurred = functional.pad(blurred, (radius, radius, 0, 0), mode="replicate")
    blurred = functional.conv2d(blurred, kernel.view(1, 1, 1, -1))
    blurred = functional.pad(blurred, (0, 0, radius, radius), mode="replicate")
    blurred = functional.conv2d(blurred, kernel.view(1, 1, -1, 1))
    return blurred.squeeze(1)


def smooth_mask(mask: torch.Tensor, pixels: int) -> torch.Tensor:
    """Melt staircase jaggies while keeping a hard edge.

    Binarize at 0.5, gaussian-blur with sigma ~ pixels, re-binarize at 0.5,
    and apply only the DIFFERENCE that made to the mask it was given. Unlike
    blur_mask this adds no softness of its own, so it de-jaggies segmentation
    edges without feathering them.

    Applying the difference rather than the re-binarized result is what lets
    a mask that is already soft - a matte, or anything that has been
    feathered upstream - keep its soft alpha. On a binary mask the difference
    is the whole change, so the result is bit-identical to a plain threshold.
    """
    if int(pixels) <= 0:
        return mask
    solid = (mask >= 0.5).to(mask.dtype)
    melted = (blur_mask(solid, float(int(pixels))) >= 0.5).to(mask.dtype)
    return (mask + (melted - solid)).clamp(0.0, 1.0)


# Below this an alpha reads as empty, above 1 - this as fully opaque. Only
# used to tell a feathered edge from a hard one when seeding a trimap.
_SOFT_EPSILON = 1e-3

EDGE_REFINE_MODES = ("off", "guided filter", "matting")

_GUIDED_FILTER_HINT = (
    "Mask Refine edge_refine 'guided filter' needs the optional "
    "opencv-contrib dependency. Add the opencv-contrib-python package to "
    "ComfyUI's python (the pack's 'guided-filter' optional-dependencies "
    "group), then restart ComfyUI."
)
_MATTING_HINT = (
    "Mask Refine edge_refine 'matting' needs the optional pymatting "
    "dependency. Add the pymatting package to ComfyUI's python (the pack's "
    "'matting' optional-dependencies group), then restart ComfyUI."
)


def _optional_import(module_name: str):
    """Import an optional dependency at call time; tests monkeypatch this."""
    import importlib

    return importlib.import_module(module_name)


def _load_guided_filter():
    try:
        cv2 = _optional_import("cv2")
    except ImportError as exc:
        raise RuntimeError(_GUIDED_FILTER_HINT) from exc
    ximgproc = getattr(cv2, "ximgproc", None)
    if ximgproc is None or not hasattr(ximgproc, "guidedFilter"):
        # Plain opencv-python ships without the contrib ximgproc module.
        raise RuntimeError(_GUIDED_FILTER_HINT)
    return ximgproc.guidedFilter


def _load_alpha_matting():
    try:
        pymatting = _optional_import("pymatting")
    except ImportError as exc:
        raise RuntimeError(_MATTING_HINT) from exc
    estimate = getattr(pymatting, "estimate_alpha_cf", None)
    fix_trimap = getattr(pymatting, "fix_trimap", None)
    if estimate is None or fix_trimap is None:
        raise RuntimeError(_MATTING_HINT)
    return estimate, fix_trimap


def _guide_frames(
    guide_image: torch.Tensor, count: int, height: int, width: int
) -> torch.Tensor:
    """Validate guide_image against the mask batch and return BHWC RGB frames."""
    if (
        not isinstance(guide_image, torch.Tensor)
        or guide_image.ndim != 4
        or guide_image.shape[-1] < 3
    ):
        raise ValueError("Mask Refine expected guide_image as a BHWC RGB IMAGE batch.")
    if tuple(guide_image.shape[1:3]) != (height, width):
        raise ValueError(
            f"Mask Refine guide_image is {guide_image.shape[2]}x{guide_image.shape[1]} "
            f"but the mask is {width}x{height}; connect the image the mask belongs to."
        )
    if guide_image.shape[0] not in {1, count}:
        raise ValueError(
            "Mask Refine needs one guide frame for the whole mask batch or one per mask."
        )
    # Validated view only - the float()/clamp() copy happens per frame at the
    # call sites, so a whole-batch duplicate of the guide (398 MB for 16
    # frames of 1080p) is never resident alongside the solve.
    frames = guide_image[..., :3]
    if frames.shape[0] == 1 and count > 1:
        frames = frames.expand(count, -1, -1, -1)
    return frames


def _odd(value: int) -> int:
    """Force a positive odd kernel size, the way cv2 and pymatting expect."""
    value = int(value)
    if value < 1:
        value = 1
    return value if value % 2 else value + 1


def guided_filter_refine(
    mask: torch.Tensor, guide_image: torch.Tensor, detail_range: int
) -> torch.Tensor:
    """Snap soft mask edges to guide-image edges with an edge-aware filter.

    A window of detail_range + 1 pixels with a firm eps (0.015) pulls a
    feathered mask onto the picture's edge; the old tiny eps (1e-4) left the
    gray ramp in place.
    """
    guided_filter = _load_guided_filter()
    count, height, width = mask.shape
    guides = _guide_frames(guide_image, count, height, width)
    radius = _odd(detail_range + 1)
    frames = []
    for index in range(count):
        raise_if_interrupted()
        guide = guides[index].detach().float().clamp(0.0, 1.0).contiguous().cpu().numpy()
        source = mask[index].detach().float().contiguous().cpu().numpy()
        frames.append(torch.from_numpy(guided_filter(guide, source, radius, 0.015)))
    return torch.stack(frames).to(device=mask.device, dtype=mask.dtype).clamp(0.0, 1.0)


def matting_refine(
    mask: torch.Tensor,
    guide_image: torch.Tensor,
    detail_range: int,
    fix_threshold: float,
) -> torch.Tensor:
    """Closed-form alpha matting around the mask edge.

    The mask alpha is blurred with a wide kernel (detail_range*5+1) to open a
    broad unknown band, fix_trimap carves that band into definite foreground,
    definite background and unknown, and pymatting's estimate_alpha_cf solves
    the unknown against the guide image. The wide blur is what lets the solve
    reach the edge; a narrow morphological band left the result ragged.
    """
    estimate_alpha_cf, fix_trimap = _load_alpha_matting()
    cv2 = _optional_import("cv2")
    count, height, width = mask.shape
    guides = _guide_frames(guide_image, count, height, width)
    kernel = _odd(detail_range * 5 + 1)
    alpha_all = mask.detach().float().cpu()
    frames = []
    for index in range(count):
        raise_if_interrupted()
        alpha_in = alpha_all[index]
        # Nothing to solve on an empty or fully solid frame.
        if not bool((alpha_in > _SOFT_EPSILON).any()) or bool(
            (alpha_in >= 1.0 - _SOFT_EPSILON).all()
        ):
            frames.append(alpha_in)
            continue
        # Below fix_threshold is definite background, above 0.99 definite
        # foreground, the rest is solved. The upper bound is fixed: a blurred
        # alpha never reaches exactly 1, and white_point stays a levels
        # control rather than also moving the solve. A high fix_threshold
        # marks the blurred rim as background and shrinks the mask, so the
        # default is the lowest value.
        lower = min(max(float(fix_threshold), 0.01), 0.98)
        upper = 0.99
        source = alpha_in.numpy().astype("float64")
        size = kernel
        while True:
            blurred = cv2.GaussianBlur(source, (size, size), 0)
            trimap = fix_trimap(blurred, lower, upper)
            # A blur wider than the subject never lets its core reach the
            # upper bound, which leaves no foreground and nothing solved.
            # Narrow the blur until the subject keeps a solid core.
            if bool((trimap >= 0.9).any()) or size <= 3:
                break
            size = _odd(size // 2)
        if not (
            bool((trimap >= 0.9).any())
            and bool((trimap <= 0.1).any())
            and bool((trimap == 0.5).any())
        ):
            # Thresholds left no usable foreground/background/unknown band
            # (e.g. a soft mask whose core never nears 1); keep the mask as it
            # arrived instead of letting pymatting raise.
            frames.append(alpha_in)
            continue
        guide = (
            guides[index].detach().float().clamp(0.0, 1.0).contiguous().cpu().numpy().astype("float64")
        )
        alpha = estimate_alpha_cf(
            guide, trimap, laplacian_kwargs={"epsilon": 1e-6}, cg_kwargs={"maxiter": 500}
        )
        frames.append(torch.from_numpy(alpha).float())
    return torch.stack(frames).to(device=mask.device, dtype=mask.dtype).clamp(0.0, 1.0)


def remap_mask(
    mask: torch.Tensor, black_point: float, white_point: float
) -> torch.Tensor:
    """Levels remap: values at or below black_point become 0, values at or
    above white_point become 1, the range between rescales linearly. Clears
    gray haze left behind by soft segmentation or feathering."""
    black = float(black_point)
    white = float(white_point)
    if black <= 0.0 and white >= 1.0:
        return mask
    span = max(white - black, 1e-6)  # degenerate points act as a threshold
    return ((mask - black) / span).clamp(0.0, 1.0)


def refine_mask(
    mask: torch.Tensor,
    expand: int,
    blur: float,
    fill_holes: bool,
    smooth: int = 0,
    black_point: float = 0.0,
    white_point: float = 1.0,
    edge_refine: str = "off",
    guide_image: torch.Tensor | None = None,
    max_hole_size: float = 0.0,
    detail_range: int = 12,
    fix_threshold: float = 0.01,
    remove_specks_size: float = 0.0,
    close_gaps_px: int = 0,
    grow_frames: int = 0,
    smooth_frames: int = 0,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Close gaps, remove specks, expand, fill holes, smooth, grow in time,
    feather, smooth in time, edge-refine, then remap levels.

    max_hole_size limits fill holes to holes up to that percent of the
    frame's area; 0 (the default) fills every hole, as before it existed.
    detail_range and fix_threshold tune the edge_refine pass: detail_range sets
    the guided-filter window and the matting unknown-band width, fix_threshold
    is the lower trimap threshold for matting (higher trims the mask inward).
    The four steps added later (close_gaps_px, remove_specks_size,
    grow_frames, smooth_frames) are off at 0, their default.
    """
    if edge_refine not in EDGE_REFINE_MODES:
        raise ValueError(
            f"Mask Refine edge_refine must be one of {EDGE_REFINE_MODES}, "
            f"not '{edge_refine}'."
        )
    if edge_refine != "off" and guide_image is None:
        raise ValueError(
            f"Mask Refine edge_refine '{edge_refine}' needs the guide_image "
            "input; connect the RGB image the mask belongs to, or set "
            "edge_refine back to 'off'."
        )
    refined = _as_bhw(mask)
    if (
        isinstance(guide_image, torch.Tensor)
        and guide_image.ndim == 4
        and tuple(guide_image.shape[1:3]) != tuple(refined.shape[1:])
        and is_unpainted_mask(refined)
    ):
        raise ValueError(NO_MASK_PAINTED)
    refined = close_gaps(refined, close_gaps_px)
    refined = remove_specks(refined, remove_specks_size)
    refined = grow_shrink_mask(refined, expand)
    if fill_holes:
        refined = fill_mask_holes(refined, max_hole_size)
    refined = smooth_mask(refined, int(smooth))
    refined = grow_in_time(refined, grow_frames)
    refined = blur_mask(refined, blur).clamp(0.0, 1.0)
    refined = smooth_in_time(refined, smooth_frames)
    if edge_refine == "guided filter":
        refined = guided_filter_refine(refined, guide_image, detail_range)
    elif edge_refine == "matting":
        refined = matting_refine(refined, guide_image, detail_range, fix_threshold)
    refined = remap_mask(refined, black_point, white_point)
    return refined, 1.0 - refined


__all__ = [
    "EDGE_REFINE_MODES",
    "blur_mask",
    "close_gaps",
    "fill_mask_holes",
    "grow_in_time",
    "grow_shrink_mask",
    "guided_filter_refine",
    "matting_refine",
    "refine_mask",
    "remap_mask",
    "remove_specks",
    "smooth_in_time",
    "smooth_mask",
]
