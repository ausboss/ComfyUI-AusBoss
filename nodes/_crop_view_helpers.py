"""What Crop For Inpaint hands its face after a run, so the face can draw the
outline of the crop and move it while a setting is dragged, before the next
run (js/shared/crop_stage.mjs).

Small copies of the picture and the mask go to ComfyUI's temp folder; the
numbers the outline is worked out from go along as they are, so the outline
is right to the pixel however small the copy is.
"""

from __future__ import annotations

import torch

from ._inpaint_crop_helpers import _as_image, _as_mask, _resize_image, mask_bbox
from ._preview_helpers import save_live_sources

# Longest side of the copies the face draws.
VIEW_LONG = 1200
# The painted part's tint, as the face shows it before a run too.
TINT = (0.878, 0.376, 0.353)
TINT_ALPHA = 0.5

# The settings the outline depends on. What a run used goes back to the
# face, which has no other way to know a number that came in on a wire.
VIEW_VALUES = (
    "context", "context_factor", "context_pixels", "blend_pixels", "output_multiple",
    "target_width", "target_height", "target_megapixels", "mask_grow", "mask_blur",
    "invert_mask", "extend_left", "extend_right", "extend_up", "extend_down", "keep_inside",
)


def _box(mask: torch.Tensor) -> list[int] | None:
    found = mask_bbox(mask)
    return None if found is None else [int(value) for value in found]


def crop_view(image: torch.Tensor, mask: torch.Tensor, used: dict, prefix: str) -> dict:
    """{ausboss_crop_view, ausboss_live} for the ui; empty when it fails.

    The view is a convenience, never the job: whatever goes wrong here, the
    crop itself still goes on."""
    try:
        image = _as_image(image)
        mask = _as_mask(mask, image)
        height, width = int(image.shape[1]), int(image.shape[2])
        painted = mask.amax(dim=0, keepdim=True)
        view = {
            "width": width,
            "height": height,
            # The mask's box as painted, and the box of everything else, which
            # is what Invert mask works from.
            "box": _box(painted),
            "rest": _box(1.0 - mask.amin(dim=0, keepdim=True)),
            "used": used,
        }
        scale = min(1.0, VIEW_LONG / max(width, height))
        small_w, small_h = max(1, round(width * scale)), max(1, round(height * scale))
        picture = image[:1, :, :, :3]
        painted = painted.unsqueeze(-1)
        if scale < 1.0:
            picture = _resize_image(picture, small_w, small_h, "area")
            painted = _resize_image(painted, small_w, small_h, "area")
        tint = painted.new_tensor(TINT).view(1, 1, 1, 3).expand(1, small_h, small_w, 3)
        tinted = torch.cat((tint, painted.clamp(0.0, 1.0) * TINT_ALPHA), dim=-1)
        found = save_live_sources(prefix, {"image": picture, "painted": tinted}, "Crop For Inpaint", keep_alpha=True)
        if "image" not in found:
            return {}
        return {"ausboss_crop_view": [view], "ausboss_live": [found]}
    except Exception as exc:  # noqa: BLE001 - any failure here is non-fatal
        detail = str(exc).encode("ascii", "replace").decode("ascii")
        print(f"[AusBoss] Crop For Inpaint: preview unavailable ({detail}).")
        return {}


__all__ = ["VIEW_VALUES", "crop_view"]
