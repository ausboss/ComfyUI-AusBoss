"""Color helpers shared by AusBoss nodes: fill-color parsing and LAB
statistics matching.

Fill-color precedence (keep in sync with js/shared/fill_color.mjs):
  1. Hex: #RGB / #RRGGBB, and bare hex when unambiguous (6 digits, or a
     3-char form containing a-f). A bare 3-digit number like "128" is
     grayscale, not short hex.
  2. Numbers: "R, G, B" (commas or spaces) or one bare grayscale value.
     When every value is <= 1 they read as 0..1 floats, otherwise 0-255.
  3. CSS color names via PIL.ImageColor.
  4. Anything else warns once (ASCII) and falls back to mid-gray.
"""

from __future__ import annotations

import math
import re

import torch
import torch.nn.functional as F
from PIL import ImageColor

from ._execution_helpers import warn_once

FALLBACK_RGB = (128, 128, 128)

_HEX_PATTERN = re.compile(r"^#?([0-9a-f]{3}|[0-9a-f]{6})$")
_NUMBER_PATTERN = re.compile(r"^-?\d+(\.\d+)?$")

# Unparseable colors already reported. They are typed values, so past this
# many remembered notes the set starts over rather than growing all session.
_warned_values: set[str] = set()
_WARNED_VALUE_LIMIT = 256


def _channels_from_numbers(numbers: list[float]) -> tuple[int, int, int]:
    if all(number <= 1.0 for number in numbers):
        numbers = [number * 255.0 for number in numbers]
    if len(numbers) == 1:
        numbers = numbers * 3
    # floor(x + 0.5) matches JavaScript's Math.round, keeping the editor
    # preview and the backend byte-identical on .5 boundaries.
    return tuple(max(0, min(255, math.floor(number + 0.5))) for number in numbers)


def parse_fill_color(value: object, source: str = "Transform fill_color") -> tuple[int, int, int]:
    """Parse a fill color leniently; never raises, falls back to mid-gray.

    ``source`` names the node and widget in the console note, so a colour the
    parser could not read is reported against the control the user actually
    typed it into rather than against whichever node happened to be first to
    call this."""
    text = str("" if value is None else value).strip()
    lowered = text.lower()

    match = _HEX_PATTERN.match(lowered)
    if match:
        digits = match.group(1)
        unambiguous = lowered.startswith("#") or len(digits) == 6 or any(
            character in "abcdef" for character in digits
        )
        if unambiguous:
            if len(digits) == 3:
                digits = "".join(character * 2 for character in digits)
            return tuple(int(digits[index : index + 2], 16) for index in (0, 2, 4))

    parts = [part for part in lowered.replace(",", " ").split() if part]
    if len(parts) in (1, 3) and all(_NUMBER_PATTERN.match(part) for part in parts):
        return _channels_from_numbers([float(part) for part in parts])

    if text:
        try:
            rgb = ImageColor.getrgb(text)
            return tuple(int(channel) for channel in rgb[:3])
        except ValueError:
            pass

    # Keyed by widget as well as value: the same unparseable color typed into
    # two different nodes is two different mistakes to go and fix, and one
    # node staying silent because another already complained is worse than a
    # repeated line.
    safe = text.encode("ascii", "backslashreplace").decode("ascii")
    warn_once(
        f"{source}: could not parse '{safe}'; using mid-gray 128,128,128.",
        _warned_values,
        key=f"{source}\x00{text}",
        limit=_WARNED_VALUE_LIMIT,
    )
    return FALLBACK_RGB


# --- pure-torch sRGB <-> CIELAB ----------------------------------------------
#
# D65 white point, float32 throughout, BHWC in and out. No cv2 or numpy —
# the conversions run on whatever device the tensors already live on.

_D65 = (0.95047, 1.0, 1.08883)
_DELTA = 6.0 / 29.0

_RGB_TO_XYZ = (
    (0.4124564, 0.3575761, 0.1804375),
    (0.2126729, 0.7151522, 0.0721750),
    (0.0193339, 0.1191920, 0.9503041),
)
_XYZ_TO_RGB = (
    (3.2404542, -1.5371385, -0.4985314),
    (-0.9692660, 1.8760108, 0.0415560),
    (0.0556434, -0.2040259, 1.0572252),
)


def _matrix(rows, like: torch.Tensor) -> torch.Tensor:
    return torch.tensor(rows, dtype=like.dtype, device=like.device)


def rgb_to_lab(rgb: torch.Tensor) -> torch.Tensor:
    """BHWC sRGB in [0, 1] to BHWC CIELAB (L in [0, 100], a/b signed)."""
    rgb = rgb.clamp(0.0, 1.0)
    linear = torch.where(
        rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4
    )
    xyz = linear @ _matrix(_RGB_TO_XYZ, rgb).T
    scaled = xyz / _matrix([_D65], rgb)
    f = torch.where(
        scaled > _DELTA**3,
        scaled.clamp_min(1e-12) ** (1.0 / 3.0),
        scaled / (3.0 * _DELTA**2) + 4.0 / 29.0,
    )
    fx, fy, fz = f.unbind(-1)
    return torch.stack(
        [116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz)], dim=-1
    )


def lab_to_rgb(lab: torch.Tensor) -> torch.Tensor:
    """BHWC CIELAB back to BHWC sRGB, clamped to [0, 1]."""
    lightness, a, b = lab.unbind(-1)
    fy = (lightness + 16.0) / 116.0
    f = torch.stack([fy + a / 500.0, fy, fy - b / 200.0], dim=-1)
    scaled = torch.where(
        f > _DELTA, f**3, 3.0 * _DELTA**2 * (f - 4.0 / 29.0)
    )
    xyz = scaled * _matrix([_D65], lab)
    linear = (xyz @ _matrix(_XYZ_TO_RGB, lab).T).clamp_min(0.0)
    srgb = torch.where(
        linear <= 0.0031308,
        linear * 12.92,
        1.055 * linear ** (1.0 / 2.4) - 0.055,
    )
    return srgb.clamp(0.0, 1.0)


# --- color statistics matching -----------------------------------------------

# Method names are the node's combo values. All are textbook constructions
# implemented here from the math: per-channel mean/std transfer in LAB or RGB,
# the closed-form Monge-Kantorovich linear covariance mapping, and per-channel
# histogram (quantile) matching. "kept" and "local" are the pack's own: a
# robust fit on the pixels an edit left alone (see _kept_matched), and the
# same idea with a correction that may differ across the picture (see
# _local_matched). "auto" is not a method: it picks one (see pick_method).
COLOR_MATCH_METHODS = ("lab", "rgb", "mkl", "histogram", "kept", "local")

# Frames matched at a time. LAB keeps several copies of what it works on, so a
# long clip matched in one go needed many times its own size in memory.
_MATCH_CHUNK = 8


def _weighted_lab_stats(
    lab: torch.Tensor, weights: torch.Tensor | None
) -> tuple[torch.Tensor, torch.Tensor]:
    """Per-frame, per-channel (mean, std) over H and W, optionally weighted."""
    if weights is None:
        mean = lab.mean(dim=(1, 2), keepdim=True)
        std = lab.std(dim=(1, 2), keepdim=True, unbiased=False)
        return mean, std
    w = weights.unsqueeze(-1)
    total = w.sum(dim=(1, 2), keepdim=True).clamp_min(1e-8)
    mean = (lab * w).sum(dim=(1, 2), keepdim=True) / total
    var = (((lab - mean) ** 2) * w).sum(dim=(1, 2), keepdim=True) / total
    return mean, var.clamp_min(0.0).sqrt()


# A channel spread less than this is flat (L runs to 100, RGB to 1).
_FLAT_LAB_STD = 0.01
_FLAT_RGB_STD = 0.0005

# With an exclude mask the correction also lands on colours nobody measured.
# A plain gray wall then says nothing about how strong a red coat should be:
# its spread is noise. Adding this much spread to both sides keeps such a
# channel's strength as it is, and is too little to matter in a real scene.
_UNSEEN_LAB_STD = 1.5
_UNSEEN_RGB_STD = 0.01
# Histogram matching reads its first and last shift this far in from the ends
# and carries them on, so one stray pixel does not set the shift.
_UNSEEN_TAIL = 0.01
# Fewer measured pixels than this say too little: the frame stays as it is.
_MIN_MEASURED = 64
# A pixel this much under the exclude mask is left out of the measurement.
_EXCLUDED_ABOVE = 0.05


def _stats_matched(
    rgb: torch.Tensor,
    reference: torch.Tensor,
    mask: torch.Tensor | None,
    in_lab: bool,
    ref_mask: torch.Tensor | None = None,
) -> torch.Tensor:
    """Mean/std transfer per channel, in LAB or straight RGB."""
    source = rgb_to_lab(rgb) if in_lab else rgb
    ref = rgb_to_lab(reference) if in_lab else reference
    img_mean, img_std = _weighted_lab_stats(source, mask)
    ref_mean, ref_std = _weighted_lab_stats(ref, ref_mask)
    if ref_mask is not None:
        floor = _UNSEEN_LAB_STD if in_lab else _UNSEEN_RGB_STD
        gain = ((ref_std**2 + floor**2) / (img_std**2 + floor**2)).sqrt()
    else:
        # A gray picture has no colour to stretch: what its a and b hold is
        # rounding noise, and stretching that paints coloured speckles. Such
        # a channel only moves to the reference's average. A plain RGB
        # picture is the same.
        gain = ref_std / img_std.clamp_min(1e-6)
        flat = img_std < (_FLAT_LAB_STD if in_lab else _FLAT_RGB_STD)
        gain = torch.where(flat, torch.ones_like(gain), gain)
    matched = (source - img_mean) * gain + ref_mean
    return lab_to_rgb(matched) if in_lab else matched.clamp(0.0, 1.0)


def _weighted_mean_cov(
    pixels: torch.Tensor, weights: torch.Tensor | None
) -> tuple[torch.Tensor, torch.Tensor]:
    """(mean[3], covariance[3,3]) of an N x 3 pixel list, optionally weighted."""
    if weights is None:
        mean = pixels.mean(dim=0)
        centered = pixels - mean
        cov = centered.T @ centered / max(1, pixels.shape[0])
        return mean, cov
    total = weights.sum().clamp_min(1e-8)
    mean = (pixels * weights.unsqueeze(-1)).sum(dim=0) / total
    centered = pixels - mean
    cov = (centered * weights.unsqueeze(-1)).T @ centered / total
    return mean, cov


def _matrix_sqrt(matrix: torch.Tensor, inverse: bool = False) -> torch.Tensor:
    """Symmetric PSD square root (or inverse square root) via eigh."""
    values, vectors = torch.linalg.eigh(matrix.double())
    values = values.clamp_min(1e-10 if inverse else 0.0)
    roots = values.rsqrt() if inverse else values.sqrt()
    return (vectors @ torch.diag(roots) @ vectors.T).to(matrix.dtype)


def _mkl_matched(
    rgb: torch.Tensor,
    reference: torch.Tensor,
    mask: torch.Tensor | None,
    ref_mask: torch.Tensor | None = None,
) -> torch.Tensor:
    """Monge-Kantorovich linear color mapping (Pitie's closed form).

    The unique linear map A with A @ cov_img @ A = cov_ref moves the image's
    RGB covariance onto the reference's while touching pixels as little as
    any linear map can. Frames are processed one at a time; batches here are
    short next to the 3x3 eigendecompositions being cheap.
    """
    frames = []
    for index in range(rgb.shape[0]):
        pixels = rgb[index].reshape(-1, 3)
        weights = None
        if mask is not None:
            weights = mask[index if mask.shape[0] > 1 else 0].reshape(-1)
        img_mean, img_cov = _weighted_mean_cov(
            pixels.double(), weights.double() if weights is not None else None
        )
        ref_pixels = reference[index if reference.shape[0] > 1 else 0].reshape(-1, 3)
        ref_mean, ref_cov = _weighted_mean_cov(
            ref_pixels.double(), ref_mask[index].reshape(-1).double() if ref_mask is not None else None
        )
        # Regularize both covariances in the same units. Their product has
        # squared units, so its square root must not use that absolute floor.
        regularizer = torch.eye(3, dtype=img_cov.dtype, device=img_cov.device) * (
            1e-10 if ref_mask is None else _UNSEEN_RGB_STD**2
        )
        img_cov = img_cov + regularizer
        ref_cov = ref_cov + regularizer
        img_root = _matrix_sqrt(img_cov)
        img_root_inv = _matrix_sqrt(img_cov, inverse=True)
        # SVD gives the middle square root without squaring the condition
        # number of nearly singular covariances in an eigendecomposition.
        _, singular, right = torch.linalg.svd(_matrix_sqrt(ref_cov) @ img_root)
        middle = right.T @ torch.diag(singular) @ right
        mapping = img_root_inv @ middle @ img_root_inv
        matched = (pixels - img_mean) @ mapping.T + ref_mean
        frames.append(matched.to(rgb.dtype).reshape(rgb.shape[1], rgb.shape[2], 3))
    return torch.stack(frames, dim=0).clamp(0.0, 1.0)


def _interpolate(values: torch.Tensor, positions: torch.Tensor, samples: torch.Tensor) -> torch.Tensor:
    """Linear interpolation with constant endpoints, including a singleton."""
    high = torch.searchsorted(positions, values.contiguous()).clamp_max(positions.numel() - 1)
    low = (high - 1).clamp_min(0)
    fraction = ((values - positions[low]) / (positions[high] - positions[low]).clamp_min(1e-20)).clamp(0, 1)
    return samples[low] + fraction * (samples[high] - samples[low])


def _shift_past_the_ends(
    values: torch.Tensor,
    mapped: torch.Tensor,
    source_values: torch.Tensor,
    source_quantiles: torch.Tensor,
    mapping: torch.Tensor,
) -> torch.Tensor:
    """Carry the map's shift on past the colours it was measured on.

    The plain map ends at the darkest and brightest value it saw, so every
    colour beyond them came out as that one value and a new patch went flat.
    """
    last = source_values.numel() - 1
    ends = source_quantiles.new_tensor([_UNSEEN_TAIL, 1.0 - _UNSEEN_TAIL])
    low, high = torch.searchsorted(source_quantiles, ends).clamp_max(last).tolist()
    mapped = torch.where(values < source_values[low], values + (mapping[low] - source_values[low]), mapped)
    return torch.where(values > source_values[high], values + (mapping[high] - source_values[high]), mapped)


def _histogram_matched(
    rgb: torch.Tensor,
    reference: torch.Tensor,
    mask: torch.Tensor | None,
    ref_mask: torch.Tensor | None = None,
) -> torch.Tensor:
    """Per-channel quantile mapping onto the reference's distribution.

    Each image value's rank inside the (masked) region indexes the same
    quantile of the reference channel — full histogram shape transfer, the
    strongest and least linear of the methods.
    """
    frames = []
    for index in range(rgb.shape[0]):
        frame = rgb[index]
        ref = reference[index if reference.shape[0] > 1 else 0]
        selected = None
        if mask is not None:
            region = mask[index if mask.shape[0] > 1 else 0] > 0.5
            if region.any():
                selected = region
        ref_pixels = ref.reshape(-1, ref.shape[-1])
        if ref_mask is not None and selected is not None:
            ref_pixels = ref[ref_mask[index] > 0.5]
        channels = []
        for channel in range(3):
            values = frame[..., channel]
            pool = values[selected] if selected is not None else values.reshape(-1)
            source_values, source_counts = torch.unique(pool, sorted=True, return_counts=True)
            ref_values, ref_counts = torch.unique(ref_pixels[..., channel], sorted=True, return_counts=True)
            source_quantiles = source_counts.cumsum(0).float() / pool.numel()
            ref_quantiles = ref_counts.cumsum(0).float() / ref_pixels.shape[0]
            # Equal values share their cumulative probability, independent
            # of how many pixels were used to represent the distribution.
            mapping = _interpolate(source_quantiles, ref_quantiles, ref_values)
            flat_values = values.reshape(-1)
            mapped = _interpolate(flat_values, source_values, mapping)
            if ref_mask is not None:
                mapped = _shift_past_the_ends(flat_values, mapped, source_values, source_quantiles, mapping)
            channels.append(mapped.reshape(values.shape))
        frames.append(torch.stack(channels, dim=-1))
    return torch.stack(frames, dim=0).clamp(0.0, 1.0)


# A kept-pixel fit never moves contrast or saturation further than this; a
# larger number means the fit read new content as kept, not a real drift.
_KEPT_GAIN = {"lightness": (0.7, 1.3), "chroma": (0.6, 1.3)}
_KEPT_SAMPLES = 200_000


def _kept_fit(source: torch.Tensor, target: torch.Tensor, keep: float = 0.6, rounds: int = 4,
              floor: float = 0.0):
    """Robust tone fit, N x 3 LAB source onto N x 3 LAB target.

    Fits lightness gain and offset, one chroma gain about the source's mean
    colour, and an a/b offset. Each round keeps the best-fitting share
    (``keep``) of the pixels and fits again, so content the edit changed
    falls out as outliers and only the pixels it kept decide the fit.
    ``floor`` is a spread added to both sides, so noise on a plain area does
    not read as a change in contrast.
    """
    chosen = torch.ones(source.shape[0], dtype=torch.bool, device=source.device)
    params = (1.0, 0.0, 1.0, torch.zeros(2, dtype=source.dtype, device=source.device),
              source[:, 1:].mean(0))
    for _ in range(rounds):
        s, t = source[chosen], target[chosen]
        if s.shape[0] < 16:
            break
        sl, tl = s[:, 0], t[:, 0]
        sl_mean, tl_mean = sl.mean(), tl.mean()
        extra = s.shape[0] * floor**2
        var = ((sl - sl_mean) ** 2).sum() + extra
        gain_l = float((((sl - sl_mean) * (tl - tl_mean)).sum() + extra) / var) if var > 1e-6 else 1.0
        gain_l = min(max(gain_l, _KEPT_GAIN["lightness"][0]), _KEPT_GAIN["lightness"][1])
        offset_l = float(tl_mean - gain_l * sl_mean)
        centre = s[:, 1:].mean(0)
        sc, tc = s[:, 1:] - centre, t[:, 1:] - t[:, 1:].mean(0)
        cvar = (sc * sc).sum() + 2 * extra
        gain_c = float(((sc * tc).sum() + 2 * extra) / cvar) if cvar > 1e-6 else 1.0
        gain_c = min(max(gain_c, _KEPT_GAIN["chroma"][0]), _KEPT_GAIN["chroma"][1])
        tint = (t[:, 1:] - s[:, 1:]).mean(0)
        params = (gain_l, offset_l, gain_c, tint, centre)
        residual = (_kept_apply(source, params) - target).norm(dim=-1)
        limit = torch.quantile(residual[chosen], keep)
        chosen = chosen & (residual <= limit)
    return params


def _kept_apply(lab: torch.Tensor, params) -> torch.Tensor:
    gain_l, offset_l, gain_c, tint, centre = params
    lightness = lab[..., :1] * gain_l + offset_l
    colour = (lab[..., 1:] - centre) * gain_c + centre + tint
    return torch.cat([lightness, colour], dim=-1)


def _needs_the_original(method: str, rgb: torch.Tensor, reference: torch.Tensor) -> None:
    if reference.shape[1:3] != rgb.shape[1:3]:
        raise ValueError(
            f"Color Match {method} needs the picture from before the edit, at the same "
            f"size: the image is {rgb.shape[2]}x{rgb.shape[1]}, the reference "
            f"{reference.shape[2]}x{reference.shape[1]}."
        )


def _kept_matched(
    rgb: torch.Tensor,
    reference: torch.Tensor,
    mask: torch.Tensor | None,
    floor: float = 0.0,
) -> torch.Tensor:
    """Undo an edit's tone drift, learned from the pixels the edit kept.

    The reference is the same picture before the edit, pixel for pixel. An
    edit model often hands back the parts it was asked to keep a little
    darker, with more contrast and colour. Measured on those kept parts
    (inside the mask, if one is given), the drift is a lightness gain and
    offset, a saturation gain and a tint; undoing it everywhere brings the
    new content into the same tone without pulling its own colours toward
    what used to be there.
    """
    _needs_the_original("kept", rgb, reference)
    frames = []
    for index in range(rgb.shape[0]):
        lab = rgb_to_lab(rgb[index : index + 1])[0]
        pick = index if reference.shape[0] > 1 else 0
        ref = rgb_to_lab(reference[pick : pick + 1])[0]
        source, target = lab.reshape(-1, 3), ref.reshape(-1, 3)
        if mask is not None:
            region = mask[index if mask.shape[0] > 1 else 0].reshape(-1) > 0.5
            source, target = source[region], target[region]
        if source.shape[0] < 64:
            frames.append(rgb[index])
            continue
        if source.shape[0] > _KEPT_SAMPLES:
            # An even spread of pixels: the same answer every run.
            step = source.shape[0] // _KEPT_SAMPLES + 1
            source, target = source[::step], target[::step]
        params = _kept_fit(source.double(), target.double(), floor=floor)
        params = tuple(p.to(lab.dtype) if isinstance(p, torch.Tensor) else p for p in params)
        frames.append(lab_to_rgb(_kept_apply(lab, params).unsqueeze(0))[0])
    return torch.stack(frames, dim=0)


# "local" measures on a copy this many pixels on its long side.
_LOCAL_SIDE = 512
# The correction is held on a grid this many cells along the long side: fine
# enough for a tint or a shadow that drifts across the picture, too coarse to
# draw the old content back in.
_LOCAL_CELLS = 16
# How far an edit model usually moves colours, in LAB units.
_LIKELY_SHIFT = 12.0
_LOCAL_GAIN = {"lightness": (0.7, 1.4), "chroma": (0.8, 1.25)}


def _blurred(field: torch.Tensor, sigma: float) -> torch.Tensor:
    """Gaussian blur of a 1 x C x H x W field, edges repeated."""
    reach = max(1, round(1.5 * sigma))
    steps = torch.arange(-reach, reach + 1, dtype=field.dtype, device=field.device)
    kernel = torch.exp(-(steps**2) / (2 * sigma * sigma))
    kernel = kernel / kernel.sum()
    channels = field.shape[1]
    across = kernel.view(1, 1, 1, -1).expand(channels, 1, 1, -1)
    field = F.conv2d(F.pad(field, (reach, reach, 0, 0), mode="replicate"), across, groups=channels)
    return F.conv2d(F.pad(field, (0, 0, reach, reach), mode="replicate"), across.transpose(2, 3), groups=channels)


def _small_lab(picture: torch.Tensor) -> torch.Tensor:
    """H x W x 3 RGB to a small 1 x 3 x h x w LAB copy for measuring."""
    field = picture.permute(2, 0, 1).unsqueeze(0)
    scale = _LOCAL_SIDE / max(field.shape[-2:])
    if scale < 1:
        size = [max(2, round(side * scale)) for side in field.shape[-2:]]
        field = F.interpolate(field, size=size, mode="area")
    return rgb_to_lab(field.permute(0, 2, 3, 1)).permute(0, 3, 1, 2)


def _detail_band(lab: torch.Tensor, weights: torch.Tensor) -> torch.Tensor:
    """Medium-sized detail of the weighted pixels: no grain, no broad tint."""
    side = max(lab.shape[-2:])
    fine, broad = (
        _blurred(lab * weights, sigma) / _blurred(weights, sigma).clamp_min(1e-3)
        for sigma in (max(0.6, side / 256), side / 26)
    )
    return fine - broad


def _filled(values: torch.Tensor, weights: torch.Tensor) -> torch.Tensor:
    """Values where there is weight, the average of the surroundings elsewhere."""
    levels = [(values * weights, weights)]
    while min(levels[-1][0].shape[-2:]) > 2:
        size = [(side + 1) // 2 for side in levels[-1][0].shape[-2:]]
        levels.append(tuple(F.interpolate(part, size=size, mode="area") for part in levels[-1]))
    top, weight = levels[-1]
    filled = (top.sum((2, 3), keepdim=True) / weight.sum((2, 3), keepdim=True).clamp_min(1e-6)).expand_as(top)
    for part, weight in reversed(levels):
        filled = F.interpolate(filled, size=part.shape[-2:], mode="bilinear", align_corners=False)
        trust = (weight * 4).clamp(max=1.0)
        filled = filled + (part / weight.clamp_min(1e-6) - filled) * trust
    return filled


def _alike_tiles(ours: torch.Tensor, theirs: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, int]:
    """Two lightness detail bands in small tiles: (looks the same, has detail, tile size)."""
    tile = max(4, max(ours.shape[-2:]) // 24)
    mean = [F.avg_pool2d(part, tile) for part in (ours, theirs)]
    spread = [(F.avg_pool2d(part**2, tile) - m**2).clamp_min(0) for part, m in zip((ours, theirs), mean)]
    both = F.avg_pool2d(ours * theirs, tile) - mean[0] * mean[1]
    detailed = torch.maximum(*spread) > 0.25
    alike = both / (spread[0] * spread[1]).sqrt().clamp_min(1e-6) > 0.8
    return alike & detailed, detailed, tile


def _recoloured_tiles(ours: torch.Tensor, theirs: torch.Tensor, tile: int) -> torch.Tensor:
    """Tiles with clear colour detail that does not match, from two a/b bands."""
    mean = [F.avg_pool2d(part, tile) for part in (ours, theirs)]
    spread = [
        (F.avg_pool2d(part**2, tile) - m**2).sum(1, keepdim=True).clamp_min(0) for part, m in zip((ours, theirs), mean)
    ]
    both = (F.avg_pool2d(ours * theirs, tile) - mean[0] * mean[1]).sum(1, keepdim=True)
    return (torch.maximum(*spread) > 2.0) & (both / (spread[0] * spread[1]).sqrt().clamp_min(1e-6) < 0.6)


def _typical_ratio(ours: torch.Tensor, theirs: torch.Tensor, weights: torch.Tensor, grain: float) -> float:
    """How much stronger the detail is in the original, on the kept pixels.

    The middle one of many tiles, so a few that hold something new do not
    count; from all kept pixels at once when there are too few tiles.
    """
    inside = (weights > 0.5).to(ours.dtype)
    power = [(part**2).sum(1, keepdim=True) * inside for part in (ours, theirs)]
    tile = max(4, max(ours.shape[-2:]) // 24)
    if min(ours.shape[-2:]) >= tile:
        cover = F.avg_pool2d(inside, tile)
        tiles = [F.avg_pool2d(part, tile) / cover.clamp_min(1e-6) for part in power]
        clear = (cover > 0.5) & (torch.minimum(*tiles) > 4 * grain)
        if int(clear.sum()) >= 12:
            return float((tiles[1][clear] / tiles[0][clear]).sqrt().median())
    total = [float(part.sum() / inside.sum()) + grain for part in power]
    return (total[1] / total[0]) ** 0.5


def _told_by_detail(source: torch.Tensor, target: torch.Tensor, weights: torch.Tensor):
    """(surely kept, surely new) pixels of two small LAB pictures, or None.

    Colour alone cannot tell a shifted wall from a new one of nearly the same
    colour; the detail in it can. None when too little of it matches to go by.
    """
    if min(source.shape[-2:]) < 16:
        return None
    bands = [_detail_band(lab, weights) for lab in (source, target)]
    alike, detailed, tile = _alike_tiles(*(band[:, :1] for band in bands))
    # A thing recoloured where it stands keeps its light and dark detail; the
    # detail in its colour gives it away.
    recoloured = _recoloured_tiles(*(band[:, 1:] for band in bands), tile)
    alike, detailed = alike & ~recoloured, detailed | recoloured
    if int(alike.sum()) < 8:
        return None
    return tuple(
        F.interpolate(
            F.interpolate(part.to(source.dtype), scale_factor=tile, mode="nearest"), size=source.shape[-2:], mode="nearest"
        )[0, 0] > 0.5
        for part in (alike, detailed & ~alike)
    )


def _local_fit(source: torch.Tensor, target: torch.Tensor, weights: torch.Tensor):
    """(gain[3], offset field) taking a small LAB picture onto its original.

    Contrast and colour strength are read from medium-sized detail, which an
    even or uneven tint does not touch. What is left over is the tint, kept
    as a coarse grid; where the edit drew something new the grid is filled
    from around it, so new content is corrected like its surroundings.
    """
    allowed = weights[0, 0] > 0.99
    if int(allowed.sum()) < 16:
        return None
    told = _told_by_detail(source, target, (weights > 0.99).to(source.dtype))
    new = torch.zeros_like(allowed) if told is None else told[1]
    smooth = max(source.shape[-2:]) / 128
    picture = source[0].permute(1, 2, 0)
    # Where to learn the overall shift: everywhere, where the detail says
    # nothing changed, or where the colours are close as they are. A new object
    # can fool any one of them, so the best supported answer wins.
    close = _blurred(target - source, smooth).norm(dim=1)[0] < 14.0
    starts = [allowed, allowed & close & ~new]
    if told is not None:
        starts.append(allowed & told[0])
    best = None
    for start in starts:
        if int(start.sum()) < 16:
            continue
        flat = [lab[0].permute(1, 2, 0)[start].double() for lab in (source, target)]
        params = _kept_fit(*flat, floor=_UNSEEN_LAB_STD)
        params = tuple(p.to(source.dtype) if isinstance(p, torch.Tensor) else p for p in params)
        rough = _kept_apply(picture, params).permute(2, 0, 1).unsqueeze(0)
        # Pixels that the overall fit does not explain are new content,
        # whether or not somebody masked them.
        gap = _blurred(target - rough, smooth).norm(dim=1)[0]
        limit = float((torch.quantile(gap[start], 0.3) * 4).clamp(4.0, 14.0))
        explained = (gap < limit) & allowed & ~new
        count = int(explained.sum())
        if count < 16:
            continue
        # An edit shifts colours by a little: a big shift needs more proof.
        moved = float((rough - source)[0].norm(dim=0)[explained].mean())
        score = count / (1.0 + (moved / _LIKELY_SHIFT) ** 2)
        if best is None or score > best[0]:
            best = (score, gap < limit)
    if best is None:
        return None
    same = (_blurred(best[1].to(source.dtype)[None, None], smooth) > 0.9) & ~new
    weights = (same & (weights > 0.99)).to(source.dtype)
    inside = weights[0, 0] > 0.5
    if int(inside.sum()) < 16:
        return None
    ours, theirs = (_detail_band(lab, weights) for lab in (source, target))
    gain_l = _typical_ratio(ours[:, :1], theirs[:, :1], weights, 0.25)
    gain_c = _typical_ratio(ours[:, 1:], theirs[:, 1:], weights, 0.5)
    gain_l = min(max(gain_l, _LOCAL_GAIN["lightness"][0]), _LOCAL_GAIN["lightness"][1])
    gain_c = min(max(gain_c, _LOCAL_GAIN["chroma"][0]), _LOCAL_GAIN["chroma"][1])
    gain = source.new_tensor([gain_l, gain_c, gain_c]).view(1, 3, 1, 1)
    left = target - source * gain
    long_side = max(source.shape[-2:])
    size = [max(2, round(_LOCAL_CELLS * side / long_side)) for side in source.shape[-2:]]
    cover = F.interpolate(weights, size=size, mode="area")
    cell = F.interpolate(left * weights, size=size, mode="area") / cover.clamp_min(1e-6)
    # A cell that is mostly new content has too little to go by.
    cover = torch.where(cover > 0.25, cover, torch.zeros_like(cover))
    if float(cover.sum()) == 0.0:
        return None
    grid = _filled(cell, cover)
    grid = F.avg_pool2d(F.pad(grid, (1, 1, 1, 1), mode="replicate"), 3, 1)
    return gain, grid


def _local_matched(
    rgb: torch.Tensor, reference: torch.Tensor, mask: torch.Tensor | None
) -> torch.Tensor:
    """Undo an edit's colour shift, also where it differs across the picture."""
    _needs_the_original("local", rgb, reference)
    frames = []
    for index in range(rgb.shape[0]):
        pick = index if reference.shape[0] > 1 else 0
        source, target = _small_lab(rgb[index]), _small_lab(reference[pick])
        weights = torch.ones_like(source[:, :1])
        if mask is not None:
            weights = mask[index if mask.shape[0] > 1 else 0].to(source.dtype)[None, None]
            weights = F.interpolate((weights > 0.5).to(source.dtype), size=source.shape[-2:], mode="area")
        fit = _local_fit(source, target, weights)
        if fit is None:
            frames.append(rgb[index])
            continue
        gain, grid = fit
        lab = rgb_to_lab(rgb[index : index + 1])
        field = F.interpolate(grid, size=lab.shape[1:3], mode="bicubic", align_corners=False)
        frames.append(lab_to_rgb(lab * gain.view(1, 1, 1, 3) + field.permute(0, 2, 3, 1))[0])
    return torch.stack(frames, dim=0)


# "auto" looks at no more than this many frames of a clip.
_AUTO_FRAMES = 5

# The methods that undo an edit: the reference is the picture before it.
_EDIT_METHODS = ("kept", "local")


def _share_alike(ours: torch.Tensor, theirs: torch.Tensor, where: torch.Tensor | None = None) -> float:
    """Share of the detailed tiles (inside ``where``) whose detail looks the same."""
    alike, detailed, tile = _alike_tiles(ours, theirs)
    if where is not None:
        detailed = detailed & (F.avg_pool2d(where, tile) > 0.5)
    if int(detailed.sum()) < (8 if where is None else 3):
        return 1.0
    return float((alike & detailed).sum() / detailed.sum())


def _small_detail(picture: torch.Tensor) -> torch.Tensor:
    lab = _small_lab(picture)
    return _detail_band(lab, torch.ones_like(lab[:, :1]))[:, :1]


def _some_frames(count: int) -> list[int]:
    return sorted({round(i * (count - 1) / max(1, _AUTO_FRAMES - 1)) for i in range(_AUTO_FRAMES)})


def _only_inside_shifted(image: torch.Tensor, reference: torch.Tensor, mask: torch.Tensor) -> bool:
    """Whether an edit's shift has to be learned inside the mask.

    That is so for a repainted piece pasted into an untouched picture: around
    the mask there is no shift to see. When the model redrew the whole
    picture, the shift shows everywhere, and the mask may well cover nothing
    but new content, so everything is measured. One answer for a whole clip.
    """
    votes = []
    for i in _some_frames(image.shape[0]):
        rgb = _three_channels(image[i].float())
        ref = _three_channels(reference[i if reference.shape[0] > 1 else 0].float())
        where = mask[i if mask.shape[0] > 1 else 0]
        outside = where <= 0
        untouched = (rgb - ref).abs().amax(-1) <= 1.5 / 255
        if not bool(outside.any()) or float(untouched[outside].float().mean()) < 0.9:
            votes.append(False)
            continue
        ours = _small_detail(rgb)
        small = F.interpolate((where > 0.5).to(ours.dtype)[None, None], size=ours.shape[-2:], mode="area")
        votes.append(_share_alike(ours, _small_detail(ref), small) > 0.25)
    return sum(votes) * 2 > len(votes)


def _same_scene(rgb: torch.Tensor, reference: torch.Tensor) -> bool:
    """Whether one H x W x 3 picture is an edit of the other.

    Compares the detail of both in small tiles. An edit keeps the detail of
    at least part of the picture. Any two photos match in a few tiles by
    chance, so what the mirrored reference scores is taken off. Pictures too
    plain to compare count as the same: their size is all there is to go by.
    """
    ours, theirs = _small_detail(rgb), _small_detail(reference)
    if min(ours.shape[-2:]) < 16:
        return False
    score = _share_alike(ours, theirs)
    chance = max(_share_alike(ours, theirs.flip(side)) for side in (2, 3))
    return score > 0.9 or score - chance > 0.05


def pick_method(
    image: torch.Tensor, reference: torch.Tensor, first_frame: bool = False, excluding: bool = False
) -> str:
    """What "auto" runs: ``local`` for an edit of the reference, else ``lab``.

    One answer for a whole clip, so the look never jumps between frames. An
    exclude mask already says the reference is the picture before the edit.
    """
    if first_frame or image.shape[1:3] != reference.shape[1:3]:
        return "lab"
    if excluding:
        return "local"
    votes = [
        _same_scene(_three_channels(image[i].float()), _three_channels(reference[i if reference.shape[0] > 1 else 0].float()))
        for i in _some_frames(image.shape[0])
    ]
    return "local" if sum(votes) * 2 > len(votes) else "lab"


def _three_channels(picture: torch.Tensor) -> torch.Tensor:
    picture = picture[..., :3]
    return picture if picture.shape[-1] == 3 else picture[..., :1].expand(*picture.shape[:-1], 3)


def _match_frames(
    image: torch.Tensor,
    reference: torch.Tensor,
    strength: float,
    mask: torch.Tensor | None,
    method: str,
    measured: torch.Tensor | None = None,
    only_inside: bool = True,
) -> torch.Tensor:
    """Match a few frames; ``match_colors`` has checked the inputs.

    ``mask`` is where the correction lands. ``measured``, when given, is where
    both pictures are measured; without it the image is measured inside
    ``mask`` and the reference everywhere. ``kept`` and ``local`` compare the
    same place in both: inside ``mask``, or everywhere without ``only_inside``.
    """
    rgb = image[..., :3]
    ref_rgb = reference[..., :3]
    if rgb.shape[-1] == 1:
        rgb = rgb.expand(-1, -1, -1, 3)
    if ref_rgb.shape[-1] == 1:
        ref_rgb = ref_rgb.expand(-1, -1, -1, 3)
    weights = measured
    if measured is None and only_inside:
        weights = mask
    if method == "mkl":
        matched = _mkl_matched(rgb, ref_rgb, weights, measured)
    elif method == "histogram":
        matched = _histogram_matched(rgb, ref_rgb, weights, measured)
    elif method == "kept":
        matched = _kept_matched(rgb, ref_rgb, weights, 0.0 if measured is None else _UNSEEN_LAB_STD)
    elif method == "local":
        matched = _local_matched(rgb, ref_rgb, weights)
    else:
        matched = _stats_matched(rgb, ref_rgb, weights, method == "lab", measured)
    if measured is not None:
        enough = (measured > 0.5).sum(dim=(1, 2)) >= _MIN_MEASURED
        matched = torch.where(enough.view(-1, 1, 1, 1), matched, rgb)

    if mask is None:
        blend = torch.full(
            (image.shape[0], 1, 1, 1), strength, dtype=image.dtype, device=image.device
        ).expand(image.shape[0], image.shape[1], image.shape[2], 1)
    else:
        blend = (mask * strength).unsqueeze(-1)
    mixed = rgb + blend * (matched - rgb)
    # The where-guard pins zero-blend pixels bit-exactly, whatever the
    # LAB round trip produced there.
    mixed = torch.where(blend > 0, mixed, rgb)
    if image.shape[3] > 3:
        mixed = torch.cat([mixed, image[..., 3:]], dim=-1)
    return mixed


def _checked_mask(mask: torch.Tensor | None, image: torch.Tensor) -> torch.Tensor | None:
    """The mask as BHW, or a plain error when it does not fit the image."""
    if mask is None:
        return None
    if isinstance(mask, torch.Tensor) and mask.ndim == 2:
        mask = mask.unsqueeze(0)
    if not isinstance(mask, torch.Tensor) or mask.ndim != 3:
        raise ValueError("Color Match expected a BHW MASK.")
    if mask.shape[1:] != image.shape[1:3]:
        from ._mask_helpers import mask_size_mismatch

        raise ValueError(mask_size_mismatch(mask, int(image.shape[1]), int(image.shape[2])))
    if mask.shape[0] not in (1, image.shape[0]):
        raise ValueError(
            f"Mask batch {mask.shape[0]} cannot broadcast across "
            f"image batch {image.shape[0]}."
        )
    return mask


def match_colors(
    image: torch.Tensor,
    reference: torch.Tensor,
    strength: float,
    mask: torch.Tensor | None = None,
    method: str = "lab",
    invert_mask: bool = False,
    exclude_mask: torch.Tensor | None = None,
    reference_is_first_frame: bool = False,
) -> torch.Tensor:
    """Transfer the reference's color statistics onto the image.

    ``method`` picks the construction: "lab" and "rgb" move per-channel
    mean/std in that space, "mkl" maps the full RGB covariance through the
    Monge-Kantorovich linear transform, "histogram" matches each channel's
    quantiles exactly, "kept" undoes an edit's tone drift learned from the
    pixels it kept (the reference is the picture before the edit), "local"
    does the same with a correction that may differ across the picture. With a
    mask, both the measured statistics and the applied correction are
    restricted to the white region (``invert_mask`` flips which side that is);
    pixels where the mask is zero are returned bit-identical. "kept" and
    "local" measure the whole picture instead, unless only the white region
    shifted. ``strength`` lerps between the original (0) and the
    fully matched image (1). A batch-1 reference broadcasts across an
    image batch.

    ``exclude_mask`` is white where a picture changed: those pixels are left
    out of the measurement in the image and in the reference, and are still
    corrected. The two pictures must then be the same size. When that leaves
    nothing to measure inside ``mask``, the rest of the picture is measured.
    ``reference_is_first_frame`` also leaves out the place the first frame's
    mask covers, since that is where the subject stands in the reference.
    """
    if not isinstance(image, torch.Tensor) or image.ndim != 4:
        raise ValueError("Color Match expected a BHWC IMAGE batch.")
    if not isinstance(reference, torch.Tensor) or reference.ndim != 4:
        raise ValueError("Color Match expected a BHWC reference IMAGE.")
    if image.shape[0] == 0 or reference.shape[0] == 0:
        raise ValueError("Color Match needs at least one image and one reference; an image batch is empty.")
    if reference.shape[0] not in (1, image.shape[0]):
        raise ValueError(
            f"Reference batch {reference.shape[0]} cannot broadcast across "
            f"image batch {image.shape[0]}."
        )
    if method not in COLOR_MATCH_METHODS:
        raise ValueError(
            f"Color Match method must be one of {COLOR_MATCH_METHODS}, "
            f"not '{method}'."
        )
    strength = max(0.0, min(1.0, float(strength)))
    if strength == 0.0:
        return image.float()

    mask = _checked_mask(mask, image)
    exclude_mask = _checked_mask(exclude_mask, image)
    if exclude_mask is not None and reference.shape[1:3] != image.shape[1:3]:
        raise ValueError(
            "Color Match needs the image and the reference at the same size when "
            f"exclude_mask is connected: the image is {image.shape[2]}x{image.shape[1]}, "
            f"the reference {reference.shape[2]}x{reference.shape[1]}."
        )

    only_inside = True
    if method in _EDIT_METHODS and mask is not None and reference.shape[1:3] == image.shape[1:3]:
        landing = mask.float().clamp(0.0, 1.0)
        only_inside = _only_inside_shifted(image, reference, 1.0 - landing if invert_mask else landing)

    # Every method works frame by frame, so a few frames at a time give the
    # same picture as the whole clip at once.
    frames = image.shape[0]
    if reference.shape[0] == 1:
        reference = reference.float()
    result = None
    for start in range(0, frames, _MATCH_CHUNK):
        part = slice(start, min(start + _MATCH_CHUNK, frames))
        part_mask = None
        if mask is not None:
            part_mask = (mask if mask.shape[0] == 1 else mask[part]).float().clamp(0.0, 1.0)
            if invert_mask:
                part_mask = 1.0 - part_mask
            part_mask = part_mask.expand(part.stop - part.start, -1, -1)
        measured = None
        if exclude_mask is not None:
            left_out = (exclude_mask if exclude_mask.shape[0] == 1 else exclude_mask[part]) > _EXCLUDED_ABOVE
            if reference_is_first_frame:
                left_out = left_out | (exclude_mask[:1] > _EXCLUDED_ABOVE)
            measured = (~left_out).to(torch.float32).expand(part.stop - part.start, -1, -1)
            if part_mask is not None and only_inside:
                inside = measured * part_mask
                # An edit's mask wired into both inputs leaves nothing to
                # measure inside it: then the rest of the picture tells.
                enough = (inside > 0.5).sum(dim=(1, 2)) >= (part_mask > 0.5).sum(dim=(1, 2)) * 0.05
                enough &= (inside > 0.5).sum(dim=(1, 2)) >= _MIN_MEASURED
                measured = torch.where(enough.view(-1, 1, 1), inside, measured)
        matched = _match_frames(
            image[part].float(),
            reference if reference.shape[0] == 1 else reference[part].float(),
            strength,
            part_mask,
            method,
            measured,
            only_inside,
        )
        if result is None:
            result = matched.new_empty((frames, *matched.shape[1:]))
        result[part] = matched
    return result


__all__ = [
    "COLOR_MATCH_METHODS",
    "FALLBACK_RGB",
    "lab_to_rgb",
    "match_colors",
    "parse_fill_color",
    "pick_method",
    "rgb_to_lab",
]
