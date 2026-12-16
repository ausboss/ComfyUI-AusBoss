"""Two blend solvers for Stitch Inpaint, in torch alone.

``seamless_colors`` bends a pasted patch's colours so they meet the picture
at the paste edge (a Poisson blend). ``estimate_foreground`` finds the true
colour of the half-transparent pixels along a seam, so a blend does not mix
the old background in twice. Both run on whatever device the pictures are
on and need no extra package: ComfyUI always has torch.
"""

from __future__ import annotations

import math

import torch
import torch.nn.functional as functional

# --- Poisson blend -----------------------------------------------------------

_SMALLEST_SIDE = 24  # below this the coarse solve runs to the end in one go


def _neighbour_sum(values: torch.Tensor) -> torch.Tensor:
    """Sum of the four neighbours of every pixel; outside the frame adds 0."""
    padded = functional.pad(values, (1, 1, 1, 1))
    return padded[..., :-2, 1:-1] + padded[..., 2:, 1:-1] + padded[..., 1:-1, :-2] + padded[..., 1:-1, 2:]


def _in_frame_neighbours(height: int, width: int, device, dtype) -> torch.Tensor:
    ones = torch.ones((1, 1, height, width), device=device, dtype=dtype)
    return _neighbour_sum(ones)


def _membrane(edge: torch.Tensor, inside: torch.Tensor, guess: torch.Tensor | None, iterations: int) -> torch.Tensor:
    """The smoothest field inside ``inside`` that equals ``edge`` outside it.

    Solves Laplace's equation on the masked pixels by conjugate gradients.
    Pixels outside the mask are fixed at ``edge``; a pixel on the frame's
    border simply has fewer neighbours (the edge of the frame is free).
    ``edge`` is (C, H, W), ``inside`` (H, W) bool.
    """
    channels, height, width = edge.shape
    dtype, device = edge.dtype, edge.device
    m = inside.to(dtype)[None]  # 1, H, W
    degree = _in_frame_neighbours(height, width, device, dtype)[0]  # 1, H, W
    # A tiny pull toward zero keeps a region with no fixed edge solvable.
    diagonal = degree + 1e-6

    def apply(x: torch.Tensor) -> torch.Tensor:  # A x on the masked pixels
        return (diagonal * x - _neighbour_sum(x * m)) * m

    rhs = _neighbour_sum(edge * (1.0 - m)) * m
    x = (guess * m) if guess is not None else torch.zeros_like(edge)
    r = rhs - apply(x)
    z = r / diagonal
    p = z.clone()
    rz = (r * z).sum(dim=(1, 2), keepdim=True)
    scale = rhs.abs().amax().clamp_min(1e-8)
    for _ in range(iterations):
        if float(r.abs().amax()) < 1e-5 * float(scale):
            break
        q = apply(p)
        step = rz / (p * q).sum(dim=(1, 2), keepdim=True).clamp_min(1e-20)
        x = x + step * p
        r = r - step * q
        z = r / diagonal
        rz_next = (r * z).sum(dim=(1, 2), keepdim=True)
        p = z + (rz_next / rz.clamp_min(1e-20)) * p
        rz = rz_next
    return x * m + edge * (1.0 - m)


def _solve(edge: torch.Tensor, inside: torch.Tensor) -> torch.Tensor:
    """Coarse to fine: a half-size solve is the starting guess for this size."""
    _, height, width = edge.shape
    if min(height, width) <= _SMALLEST_SIDE:
        return _membrane(edge, inside, None, iterations=4 * (height + width))
    small_size = (max(1, height // 2), max(1, width // 2))
    outside = (~inside).to(edge.dtype)[None, None]
    # Average the fixed values only over pixels that are really fixed.
    weight = functional.interpolate(outside, size=small_size, mode="area")
    small_edge = functional.interpolate((edge * outside[0])[None], size=small_size, mode="area")[0]
    small_edge = small_edge / weight[0].clamp_min(1e-6)
    small_inside = weight[0, 0] < 0.5
    coarse = _solve(small_edge, small_inside)
    guess = functional.interpolate(coarse[None], size=(height, width), mode="bilinear", align_corners=False)[0]
    return _membrane(edge, inside, guess, iterations=100)


def seamless_colors(source: torch.Tensor, target: torch.Tensor, inside: torch.Tensor) -> torch.Tensor:
    """``source`` with a smooth colour shift so it meets ``target`` at the edge.

    Inside ``inside`` the result keeps every detail of ``source`` (its
    gradients) and outside it equals ``target``; the shift that makes the two
    meet is the smoothest one possible. ``source`` and ``target`` are
    (H, W, C) in 0..1, ``inside`` (H, W) bool.
    """
    if not bool(inside.any()) or bool(inside.all()):
        return source.clone()
    work = torch.float32 if source.dtype in (torch.float16, torch.bfloat16) else source.dtype
    inside = inside.to(source.device)
    # Only the box around the paste needs solving, plus one fixed pixel.
    rows = torch.nonzero(inside.any(dim=1)).flatten()
    cols = torch.nonzero(inside.any(dim=0)).flatten()
    y0, y1 = max(0, int(rows[0]) - 1), min(inside.shape[0], int(rows[-1]) + 2)
    x0, x1 = max(0, int(cols[0]) - 1), min(inside.shape[1], int(cols[-1]) + 2)
    s = source[y0:y1, x0:x1].to(work).permute(2, 0, 1)
    t = target[y0:y1, x0:x1].to(device=source.device, dtype=work).permute(2, 0, 1)
    shift = _solve(t - s, inside[y0:y1, x0:x1])
    out = source.clone()
    out[y0:y1, x0:x1] = (s + shift).permute(1, 2, 0).clamp(0.0, 1.0).to(source.dtype)
    return out


# --- foreground estimate -----------------------------------------------------


def _shifted(values: torch.Tensor):
    """The four neighbours of every pixel, an edge pixel repeating itself."""
    padded = functional.pad(values[None], (1, 1, 1, 1), mode="replicate")[0]
    return (padded[..., :-2, 1:-1], padded[..., 2:, 1:-1], padded[..., 1:-1, :-2], padded[..., 1:-1, 2:])


def estimate_foreground(
    image: torch.Tensor,
    alpha: torch.Tensor,
    smoothness: float = 1e-5,
    edge_weight: float = 1.0,
    coarse_iterations: int = 20,
    fine_iterations: int = 4,
    coarse_side: int = 32,
) -> torch.Tensor:
    """The colour each pixel would have with no background behind it.

    ``image`` is (H, W, C) and ``alpha`` (H, W), both 0..1. A seam pixel is
    ``alpha * F + (1 - alpha) * B``; this finds the F and B that explain
    every pixel while staying smooth, weighting smoothness more where alpha
    changes. It solves from a tiny copy of the picture up to full size, a
    few sweeps at each size, every pixel at once.
    """
    work = torch.float32 if image.dtype in (torch.float16, torch.bfloat16) else image.dtype
    picture = image.to(work).permute(2, 0, 1)
    matte = alpha.to(device=image.device, dtype=work).clamp(0.0, 1.0)
    channels, height, width = picture.shape
    levels = max(1, math.ceil(math.log2(max(height, width, 2))))
    fore = picture.mean(dim=(1, 2), keepdim=True).expand(channels, 1, 1).clone()
    back = fore.clone()
    for level in range(levels + 1):
        size = (max(1, round(height ** (level / levels))), max(1, round(width ** (level / levels))))
        here = functional.interpolate(picture[None], size=size, mode="area")[0]
        a = functional.interpolate(matte[None, None], size=size, mode="area")[0]  # 1, h, w
        fore = functional.interpolate(fore[None], size=size, mode="nearest")[0]
        back = functional.interpolate(back[None], size=size, mode="nearest")[0]
        a_f, a_b = a, 1.0 - a
        weights = [smoothness + edge_weight * (a - n).abs() for n in _shifted(a)]
        w_total = sum(weights)
        a11 = a_f * a_f + w_total
        a22 = a_b * a_b + w_total
        a12 = a_f * a_b
        det = (a11 * a22 - a12 * a12).clamp_min(1e-12)
        sweeps = coarse_iterations if size[0] * size[1] <= coarse_side * coarse_side else fine_iterations
        for _ in range(sweeps):
            pull_f = sum(w * n for w, n in zip(weights, _shifted(fore)))
            pull_b = sum(w * n for w, n in zip(weights, _shifted(back)))
            b1 = a_f * here + pull_f
            b2 = a_b * here + pull_b
            fore = ((a22 * b1 - a12 * b2) / det).clamp(0.0, 1.0)
            back = ((a11 * b2 - a12 * b1) / det).clamp(0.0, 1.0)
    return fore.permute(1, 2, 0).to(image.dtype)
