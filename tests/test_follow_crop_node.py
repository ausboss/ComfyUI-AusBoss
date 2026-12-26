"""Offline tests for Follow Crop and Follow Paste (no ComfyUI needed)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes import node_follow_crop  # noqa: E402
from nodes.node_follow_crop import AusBossFollowCrop, AusBossFollowPaste  # noqa: E402
from test_follow_crop_helpers import make_clip, psnr  # noqa: E402


class FollowCropNodeTests(unittest.TestCase):
    def setUp(self):
        self.crop_node = AusBossFollowCrop()
        self.paste_node = AusBossFollowPaste()

    def test_inputs_and_outputs_are_the_agreed_ones(self):
        crop = AusBossFollowCrop.INPUT_TYPES()
        self.assertEqual(list(crop["required"]), ["images", "mask", "size", "room", "outline"])
        self.assertEqual(list(crop["optional"]), ["mask_backwards", "also_redraw", "show_shapes"])
        self.assertEqual(AusBossFollowCrop.RETURN_TYPES, ("IMAGE", "IMAGE", "MASK", "MASK", "AUSBOSS_FOLLOW_CROP", "STRING", "BOOLEAN"))
        self.assertEqual(AusBossFollowCrop.RETURN_NAMES, ("crop", "hidden", "redraw_mask", "keep_mask", "follow", "report", "found"))
        paste = AusBossFollowPaste.INPUT_TYPES()
        self.assertEqual(list(paste["required"]), ["images", "follow", "tone_match", "motion_smear"])
        self.assertEqual(list(paste["optional"]), ["leave_alone"])
        self.assertEqual(AusBossFollowPaste.RETURN_TYPES, ("IMAGE", "MASK", "STRING"))
        self.assertEqual(AusBossFollowPaste.RETURN_NAMES, ("images", "paste_mask", "report"))
        for cls in (AusBossFollowCrop, AusBossFollowPaste):
            self.assertEqual(len(cls.OUTPUT_TOOLTIPS), len(cls.RETURN_TYPES))
            self.assertEqual(cls.SEARCH_ALIASES[-1], "ausboss")
            for group in cls.INPUT_TYPES().values():
                for name, spec in group.items():
                    self.assertIn("tooltip", spec[1], name)

    def test_both_nodes_are_registered_under_their_keys(self):
        keys = {"AUSBOSS_NODES_FollowCrop", "AUSBOSS_NODES_FollowPaste"}
        self.assertEqual(set(node_follow_crop.NODE_CLASS_MAPPINGS), keys)
        self.assertEqual(set(node_follow_crop.NODE_DISPLAY_NAME_MAPPINGS), keys)
        self.assertEqual(node_follow_crop.NODE_DISPLAY_NAME_MAPPINGS["AUSBOSS_NODES_FollowCrop"], "Follow Crop 🆎")
        self.assertEqual(node_follow_crop.NODE_DISPLAY_NAME_MAPPINGS["AUSBOSS_NODES_FollowPaste"], "Follow Paste 🆎")

    def test_crop_then_paste_gives_the_clip_back(self):
        images, mask = make_clip()
        crop, hidden, redraw, keep, follow, report, found = self.crop_node.crop(images, mask, size=64)
        self.assertTrue(found)
        self.assertEqual(tuple(crop.shape), (48, 64, 64, 3))
        self.assertEqual(tuple(hidden.shape), (48, 64, 64, 3))
        self.assertEqual(tuple(redraw.shape), (48, 64, 64))
        self.assertEqual(tuple(keep.shape), (1, 64, 64))
        self.assertIn("44 of 48 frames", report)
        self.assertIn("Nothing found in 4 frames (21-24)", report)
        out, paste_mask, paste_report = self.paste_node.paste(crop, follow)
        self.assertGreaterEqual(psnr(out[paste_mask > 0.5], images[paste_mask > 0.5]), 40.0)
        self.assertTrue(torch.equal(out[20:24], images[20:24]))
        self.assertIn("Pasted 44 of 48 frames.", paste_report)
        self.assertNotIn("lighter or darker", paste_report)

    def test_outline_sets_how_far_the_paste_reaches(self):
        images, mask = make_clip(missing=())
        plain = self.crop_node.crop(images, mask, size=64, outline=0.0)[4]
        wide = self.crop_node.crop(images, mask, size=64, outline=30.0)[4]
        self.assertEqual(plain["grow"], 10.0)
        self.assertEqual(plain["mask"].dtype, torch.bool)
        self.assertIs(plain["images"], images)
        self.assertEqual(wide["grow"], 34.0)

    def test_one_mask_frame_is_used_for_every_frame(self):
        images, mask = make_clip(start=(60.0, 48.0), end=(60.0, 48.0), missing=())
        crop, _, _, _, follow, report, _ = self.crop_node.crop(images, mask[:1], size=64)
        self.assertEqual(crop.shape[0], 48)
        self.assertIn("48 of 48 frames", report)

    def test_a_backwards_pass_fills_what_the_forward_pass_lost(self):
        images, mask = make_clip(missing=())
        forward = mask.clone()
        forward[30:] = 0.0
        alone = self.crop_node.crop(images, forward, size=64)[5]
        self.assertIn("30 of 48 frames", alone)
        both = self.crop_node.crop(images, forward, size=64, mask_backwards=mask.flip(0))[5]
        self.assertIn("48 of 48 frames", both)

    def test_also_redraw_widens_the_redraw_but_not_the_square(self):
        # Hair around a face: the square follows the face alone, the hair is redrawn and pasted with it.
        images, mask = make_clip(start=(60.0, 48.0), end=(60.0, 48.0), missing=())
        hair = torch.zeros_like(mask); hair[:, 20:90, 44:76] = 1.0  # a tall strip through the face
        _, _, redraw, _, follow, _, _ = self.crop_node.crop(images, mask, size=64)
        _, _, redraw_more, _, follow_more, _, _ = self.crop_node.crop(images, mask, size=64, also_redraw=hair)
        self.assertTrue(torch.equal(follow["track"].sides, follow_more["track"].sides))
        self.assertTrue(torch.equal(follow["track"].centers, follow_more["track"].centers))
        self.assertGreater(float(redraw_more.sum()), float(redraw.sum()) * 1.2)
        self.assertGreater(int(follow_more["mask"].sum()), int(follow["mask"].sum()))

    def test_show_shapes_draws_white_on_the_hidden_crop_only(self):
        # A mouth inside a hidden face: white on the hidden output, the real crop and the redraw untouched.
        images, mask = make_clip(start=(60.0, 48.0), end=(60.0, 48.0), missing=())
        mouth = torch.zeros_like(mask); mouth[:, 50:53, 56:64] = 1.0
        away = torch.zeros_like(mask); away[:, 2:5, 2:5] = 1.0  # outside the hidden area: not drawn
        crop, hidden, redraw, _, _, _, _ = self.crop_node.crop(images, mask, size=64)
        crop_s, hidden_s, redraw_s, _, _, _, _ = self.crop_node.crop(images, mask, size=64, show_shapes=torch.maximum(mouth, away))
        self.assertTrue(torch.equal(crop, crop_s))
        self.assertTrue(torch.equal(redraw, redraw_s))
        changed = (hidden_s != hidden).any(dim=-1)
        self.assertTrue(bool(changed.any()))
        self.assertFalse(bool((changed & (redraw < 0.5)).any()))
        self.assertGreater(int((hidden_s == 1.0).all(dim=-1).sum()), 0)

    def test_one_search_is_used_as_it_is(self):
        images, mask = make_clip(missing=())
        mask[10] = 0.0
        mask[10, 40:46, 60:66] = 1.0  # 36 px against about 317: small, but it is what the user marked
        mask[20] = 0.0
        _, _, _, _, follow, report, _ = self.crop_node.crop(images, mask, size=64)
        self.assertTrue(torch.equal(follow["mask"], mask > 0.5))
        self.assertIn("47 of 48 frames", report)
        self.assertIn("(21)", report)

    def test_a_mask_empty_everywhere_leaves_the_video_as_it_is(self):
        # A face pass on every piece of a long clip meets pieces with no face (a back view, a cartoon the
        # face finder misses): those must come back unchanged with found off, not stop the whole run.
        images, mask = make_clip()
        for empty in (torch.zeros_like(mask), mask * 0.4):
            crop, hidden, redraw, keep, follow, report, found = self.crop_node.crop(images, empty, size=64)
            self.assertFalse(found)
            self.assertEqual(tuple(crop.shape), (48, 64, 64, 3))
            self.assertEqual(float(redraw.max()), 0.0)
            self.assertIn("empty in all 48 frames", report)
            out, paste_mask, pasted = self.paste_node.paste(crop.flip(-1), follow)
            self.assertTrue(torch.equal(out, images))
            self.assertEqual(float(paste_mask.max()), 0.0)
            self.assertIn("Pasted 0 of 48 frames", pasted)

    def test_wrong_mask_counts_and_sizes_are_plain_errors(self):
        images, mask = make_clip()
        with self.assertRaisesRegex(ValueError, "7.*48"):
            self.crop_node.crop(images, mask[:7], size=64)
        with self.assertRaisesRegex(ValueError, "The mask is 64x48 but the picture is 128x96"):
            self.crop_node.crop(images, torch.ones(48, 48, 64), size=64)
        with self.assertRaisesRegex(ValueError, "expected colour frames"):
            self.crop_node.crop(images[..., :1], mask, size=64)
        with self.assertRaisesRegex(ValueError, "Follow Crop"):
            self.paste_node.paste(images, {"not": "a record"})

    def test_paste_reports_missing_frames_and_a_redraw_that_drifted(self):
        images, mask = make_clip(missing=())
        crop, _, _, _, follow, _, _ = self.crop_node.crop(images, mask, size=64)
        out, _, report = self.paste_node.paste(crop[:40] * 0.45, follow)
        self.assertTrue(torch.equal(out[40:], images[40:]))
        self.assertIn("Pasted 40 of 48 frames.", report)
        self.assertIn("8 frames had no redrawn frame and stay as they are.", report)
        self.assertIn("came back much lighter or darker than your clip", report)
        self.assertIn("Tone match brought it to your clip's colours", report)
        _, _, kept = self.paste_node.paste(crop * 0.45, follow, tone_match=False)
        self.assertIn("Tone match is off, so it keeps the redraw's own colours.", kept)

    def test_leave_alone_must_fit_the_clip(self):
        images, mask = make_clip(missing=())
        crop, _, _, _, follow, _, _ = self.crop_node.crop(images, mask, size=64)
        hair = torch.zeros(1, 96, 128)
        hair[:, :45] = 1.0
        _, paste_mask, _ = self.paste_node.paste(1.0 - crop, follow, leave_alone=hair)
        self.assertEqual(float(paste_mask[:, :41].max()), 0.0)
        with self.assertRaisesRegex(ValueError, "5.*48"):
            self.paste_node.paste(crop, follow, leave_alone=torch.zeros(5, 96, 128))


if __name__ == "__main__":
    unittest.main()
