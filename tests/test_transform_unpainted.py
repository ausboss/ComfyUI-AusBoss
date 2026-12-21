"""Image Crop + Rotate + Pad's unpainted output.

After a MaskEditor save the node's file is clipspace-painted-masked-<stamp>.png:
the picture with the paint strokes in its pixels. The editor writes
clipspace-mask-<stamp>.png beside it with the same stamp, whose colours are
the picture from before the paint. The unpainted output is that clean copy,
moved by the same rotate, crop, pad and resize as image.
"""

from pathlib import Path
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nodes.node_image_crop_rotate_pad import AusBossImageCropRotatePad

COMFY_ROOT = os.environ.get("AUSBOSS_COMFY_ROOT")
if COMFY_ROOT:
    sys.path.append(COMFY_ROOT)

STAMP = 1766300000123
RED = (255, 0, 0)
LAYOUTS = {
    "as loaded": {},
    "rotated and padded": dict(rotation_degrees=-9, pad_left=24, pad_right=40),
    "cropped and padded": dict(crop_x=10, crop_y=6, crop_width=100, crop_height=80, pad_top=30),
}
# The resize runs through ComfyUI's own scaler, so it needs ComfyUI.
if importlib.util.find_spec("comfy") is not None:
    LAYOUTS["resized"] = dict(pad_bottom=20, resize_to_megapixels=True, megapixels=0.02)


def clean_picture(width=128, height=96):
    x = np.linspace(0, 255, width, dtype=np.float32)
    y = np.linspace(0, 255, height, dtype=np.float32)
    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    rgb[..., 0] = 40
    rgb[..., 1] = x[None, :]
    rgb[..., 2] = y[:, None]
    return rgb


def mask_alpha(height=96, width=128):
    """The editor's alpha: 255 - mask, here a painted box in the middle."""
    alpha = np.full((height, width), 255, dtype=np.uint8)
    alpha[30:60, 40:90] = 0
    return alpha


def save_rgba(path, rgb, alpha):
    Image.fromarray(np.dstack([rgb, alpha]), "RGBA").save(path)


class UnpaintedOutputTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.clean = clean_picture()
        self.alpha = mask_alpha()
        painted = self.clean.copy()
        painted[30:60, 40:90] = RED  # the stroke, baked into the saved pixels
        self.painted = self.folder / f"clipspace-painted-masked-{STAMP}.png"
        save_rgba(self.painted, painted, self.alpha)

    def load(self, path, **values):
        with patch("nodes.node_image_crop_rotate_pad.resolve_input_path", return_value=path):
            return AusBossImageCropRotatePad().load_transform(path.name, feather=0, **values)

    def outputs(self, path, **values):
        result = self.load(path, **values)
        names = AusBossImageCropRotatePad.RETURN_NAMES
        return dict(zip(names, result))

    def test_the_output_is_appended_last(self):
        names = AusBossImageCropRotatePad.RETURN_NAMES
        self.assertEqual(names[-1], "unpainted")
        self.assertEqual(AusBossImageCropRotatePad.RETURN_TYPES[-1], "IMAGE")
        self.assertEqual(len(AusBossImageCropRotatePad.OUTPUT_TOOLTIPS), len(names))

    def test_a_mask_editor_save_hands_on_the_picture_from_before_the_paint(self):
        save_rgba(self.folder / f"clipspace-mask-{STAMP}.png", self.clean, self.alpha)
        for name, layout in LAYOUTS.items():
            with self.subTest(layout=name):
                out = self.outputs(self.painted, **layout)
                self.assertEqual(tuple(out["unpainted"].shape), tuple(out["image"].shape))
                # The same transform, run on the clean file kept under its mask.
                clean_file = self.folder / "clean.png"
                save_rgba(clean_file, self.clean, np.full_like(self.alpha, 255))
                expected = self.outputs(clean_file, **layout)["image"]
                self.assertTrue(torch.allclose(out["unpainted"], expected, atol=1e-6))
        # No red left where the stroke was.
        out = self.outputs(self.painted)
        stroke = out["unpainted"][0, 30:60, 40:90]
        self.assertTrue(torch.allclose(stroke, torch.from_numpy(self.clean[30:60, 40:90]).float() / 255, atol=1e-6))

    def test_other_outputs_do_not_change(self):
        before = self.outputs(self.painted, rotation_degrees=12, pad_left=16)
        save_rgba(self.folder / f"clipspace-mask-{STAMP}.png", self.clean, self.alpha)
        after = self.outputs(self.painted, rotation_degrees=12, pad_left=16)
        for name in ("image", "mask", "original", "prompt_image"):
            with self.subTest(output=name):
                self.assertTrue(torch.equal(before[name], after[name]))
        self.assertEqual(before["filename"], after["filename"])

    def test_without_the_sibling_the_picture_is_kept_under_its_mask(self):
        out = self.outputs(self.painted, rotation_degrees=-9, pad_left=24)
        kept = self.outputs(self.painted, rotation_degrees=-9, pad_left=24, painted_area="keep picture")
        self.assertTrue(torch.allclose(out["unpainted"], kept["image"], atol=1e-6))

    def test_a_sibling_of_another_size_is_ignored(self):
        save_rgba(self.folder / f"clipspace-mask-{STAMP}.png", clean_picture(64, 48), mask_alpha(48, 64))
        out = self.outputs(self.painted)
        kept = self.outputs(self.painted, painted_area="keep picture")
        self.assertTrue(torch.allclose(out["unpainted"], kept["image"], atol=1e-6))

    def test_only_a_mask_editor_save_looks_for_a_sibling(self):
        other = self.folder / f"photo-{STAMP}.png"
        save_rgba(other, self.clean, self.alpha)
        save_rgba(self.folder / f"clipspace-mask-{STAMP}.png", np.zeros_like(self.clean), self.alpha)
        out = self.outputs(other)
        kept = self.outputs(other, painted_area="keep picture")
        self.assertTrue(torch.allclose(out["unpainted"], kept["image"], atol=1e-6))


if __name__ == "__main__":
    unittest.main()
