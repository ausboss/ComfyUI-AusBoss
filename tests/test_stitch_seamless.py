"""Stitch Inpaint 🆎 Seamless edges (seamless_patch in nodes/_inpaint_crop_helpers.py).

A patch that came back a shade off the picture leaves a visible step at the
paste edge. Seamless edges solves the patch's colours to meet the picture
there, keeps its detail, and leaves every pixel outside the paste alone."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

import torch

from nodes._inpaint_crop_helpers import build_crop
from nodes.node_inpaint_crop_stitch import AusBossStitchInpaint

H, W = 240, 320
BOX = (110, 80, 210, 160)  # x0, y0, x1, y1


def picture():
    ys = torch.linspace(0, 1, H)[:, None]
    xs = torch.linspace(0, 1, W)[None, :]
    return torch.stack([0.3 + 0.3 * xs.expand(H, W), 0.35 + 0.3 * ys.expand(H, W), torch.full((H, W), 0.5)], -1)[None]


def shifted_patch(stitcher):
    """The crop as a model gave it back: the right content, 0.15 too bright,
    with a dark dot in the middle of the box as its own detail."""
    cx, cy, cw, ch = stitcher["crop_to_canvas"]
    out = stitcher["canvas"][:, cy:cy + ch, cx:cx + cw, :].clone() + 0.15
    mid_x, mid_y = (BOX[0] + BOX[2]) // 2 - cx, (BOX[1] + BOX[3]) // 2 - cy
    out[:, mid_y - 4:mid_y + 4, mid_x - 4:mid_x + 4, :] = 0.05
    return out.clamp(0, 1)


class SeamlessEdgesTests(unittest.TestCase):
    def setUp(self):
        self.image = picture()
        mask = torch.zeros(1, H, W)
        x0, y0, x1, y1 = BOX
        mask[:, y0:y1, x0:x1] = 1
        _, _, self.stitcher = build_crop(self.image, mask, 1.0, 8, 8, context_pixels=48)
        self.patch = shifted_patch(self.stitcher)

    def stitch(self, seamless):
        return AusBossStitchInpaint().stitch(self.stitcher, self.patch, seamless_edges=seamless)

    def test_off_is_the_classic_paste(self):
        plain, _ = AusBossStitchInpaint().stitch(self.stitcher, self.patch)
        off, _ = self.stitch(False)
        self.assertTrue(torch.equal(plain, off))

    def test_outside_the_paste_stays_bit_identical(self):
        image, blend = self.stitch(True)
        outside = blend[0] == 0
        self.assertTrue(outside.any())
        self.assertTrue(torch.equal(image[0][outside], self.image[0][outside]))

    def test_the_seam_step_goes_away_and_the_detail_stays(self):
        x0, y0, x1, y1 = BOX
        row = (y0 + y1) // 2
        plain, _ = self.stitch(False)
        seamless, _ = self.stitch(True)
        # Just inside the box's left edge, against the picture beside it.
        step = lambda image: (image[0, row, x0 + 2] - self.image[0, row, x0 + 2]).abs().max().item()
        self.assertGreater(step(plain), 0.1)
        self.assertLess(step(seamless), 0.03)
        mid_x = (x0 + x1) // 2
        dot = lambda image: (image[0, row, mid_x + 12] - image[0, row, mid_x]).mean().item()
        self.assertGreater(dot(seamless), 0.2, "the dark dot the model drew is still there")

    def test_without_opencv_it_still_blends(self):
        # The blend is the pack's own: blocking OpenCV changes nothing.
        real_import = __import__

        def no_cv2(name, *args, **kwargs):
            if name == "cv2":
                raise ImportError(name)
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=no_cv2):
            blocked, _ = self.stitch(True)
        seamless, _ = self.stitch(True)
        plain, _ = self.stitch(False)
        self.assertTrue(torch.equal(blocked, seamless))
        self.assertFalse(torch.equal(seamless, plain))


if __name__ == "__main__":
    unittest.main()
