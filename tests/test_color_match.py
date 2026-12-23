from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes import _color_helpers
from nodes._color_helpers import lab_to_rgb, match_colors, rgb_to_lab
from nodes.node_color_match import AusBossColorMatch


def rand_image(batch: int, height: int, width: int, seed: int = 0) -> torch.Tensor:
    generator = torch.Generator().manual_seed(seed)
    return torch.rand((batch, height, width, 3), generator=generator, dtype=torch.float32)


def box_mask(height: int, width: int, y0: int, y1: int, x0: int, x1: int) -> torch.Tensor:
    mask = torch.zeros((1, height, width), dtype=torch.float32)
    mask[:, y0:y1, x0:x1] = 1.0
    return mask


class LongClipTests(unittest.TestCase):
    """A long clip is matched a few frames at a time (issue #494)."""

    def test_never_converts_the_whole_clip_at_once(self):
        clip = rand_image(40, 8, 8, seed=2)
        seen = []

        def counted(rgb):
            seen.append(rgb.shape[0])
            return rgb_to_lab(rgb)

        with mock.patch.object(_color_helpers, "rgb_to_lab", counted):
            match_colors(clip, rand_image(40, 8, 8, seed=3), 1.0)
        self.assertLessEqual(max(seen), _color_helpers._MATCH_CHUNK)

    def test_a_half_precision_clip_is_converted_in_pieces(self):
        image = rand_image(20, 8, 8, seed=3).half()
        converted, matched = [], []
        to_float, match = torch.Tensor.float, _color_helpers._match_frames

        def spy_float(tensor):
            converted.append(len(tensor))
            return to_float(tensor)

        def spy_match(frames, *rest):
            matched.append(frames.dtype)
            return match(frames, *rest)

        with mock.patch.object(torch.Tensor, "float", spy_float), mock.patch.object(_color_helpers, "_match_frames", spy_match):
            result = match_colors(image, image[:1], 1.0)
        self.assertEqual(result.dtype, torch.float32)
        self.assertEqual(set(matched), {torch.float32})
        self.assertLessEqual(max(converted), _color_helpers._MATCH_CHUNK)

    def test_gray_footage_keeps_one_colour_across_the_pieces(self):
        # A gray picture's a and b are rounding noise; stretching them to the
        # reference painted speckles that changed every 8 frames.
        for height, width in ((13, 15), (63, 65), (64, 64)):
            gray = torch.rand((1, height, width, 1), generator=torch.Generator().manual_seed(4)).expand(9, -1, -1, 3)
            result = match_colors(gray, rand_image(1, 32, 32, seed=5), 1.0)
            self.assertLess(float((result - result[:1]).abs().max()), 1e-3, (height, width))
            lab = rgb_to_lab(result[:1])
            self.assertLess(float(lab[..., 1:].std(dim=(1, 2)).max()), 12.0)

    def test_two_channel_pictures_work(self):
        pictures = torch.rand((2, 8, 8, 2), generator=torch.Generator().manual_seed(6))
        self.assertEqual(match_colors(pictures, pictures[:1], 1.0, method="rgb").shape[:3], (2, 8, 8))

    def test_every_method_gives_the_frame_by_frame_result(self):
        count = _color_helpers._MATCH_CHUNK * 2 + 3
        clip = rand_image(count, 12, 10, seed=4)
        masks = rand_image(count, 12, 10, seed=5)[..., 0]
        for method in _color_helpers.COLOR_MATCH_METHODS:
            for reference in (rand_image(1, 12, 10, seed=6), rand_image(count, 12, 10, seed=7)):
                for mask in (None, masks[:1], masks):
                    for invert in (False, True):
                        got = match_colors(clip, reference, 0.8, mask, method, invert)
                        for index in range(count):
                            alone = match_colors(
                                clip[index : index + 1],
                                reference[index : index + 1] if len(reference) > 1 else reference,
                                0.8,
                                None if mask is None else mask[index : index + 1] if len(mask) > 1 else mask,
                                method,
                                invert,
                            )
                            self.assertTrue(
                                torch.allclose(got[index], alone[0], atol=1e-5), (method, index)
                            )


class LabConversionTests(unittest.TestCase):
    def test_round_trip_is_close(self):
        image = rand_image(1, 32, 32, seed=1)
        out = lab_to_rgb(rgb_to_lab(image))
        self.assertTrue(torch.allclose(out, image, atol=2e-3))

    def test_known_anchors(self):
        anchors = torch.tensor(
            [[[[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]]], dtype=torch.float32
        )
        lab = rgb_to_lab(anchors)
        # Black is L=0, white is L=100; both are neutral (a and b near 0).
        self.assertLess(abs(float(lab[0, 0, 0, 0])), 1e-3)
        self.assertLess(abs(float(lab[0, 0, 1, 0]) - 100.0), 1e-2)
        self.assertTrue(bool((lab[..., 1:].abs() < 1e-2).all()))
        # Pure red must carry positive a (red-green axis).
        red = rgb_to_lab(torch.tensor([[[[1.0, 0.0, 0.0]]]]))
        self.assertGreater(float(red[0, 0, 0, 1]), 50.0)


class MatchColorsTests(unittest.TestCase):
    def test_mkl_preserves_tiny_variations_in_its_own_reference(self):
        import itertools

        image = torch.tensor(list(itertools.product([0.4999, 0.5001], repeat=3)))
        image = image.reshape(1, 2, 4, 3)
        out = match_colors(image, image.clone(), 1.0, method="mkl")
        self.assertTrue(torch.allclose(out, image, atol=1e-6, rtol=0))

    def test_mkl_preserves_a_nearly_singular_self_reference(self):
        ramp = torch.linspace(0.2, 0.8, 64).reshape(1, 8, 8, 1)
        image = ramp.expand(-1, -1, -1, 3) + rand_image(1, 8, 8, 10) * 1e-4
        out = match_colors(image, image.clone(), 1.0, method="mkl")
        self.assertTrue(torch.allclose(out, image, atol=1e-6, rtol=0))

    def test_histogram_preserves_equal_distributions_at_different_sizes(self):
        source = torch.tensor([0., 0., 0.5, 0.5, 1., 1.]).reshape(1, 1, 6, 1)
        reference = torch.tensor([0., 0.5, 1.]).reshape(1, 1, 3, 1)
        source = source.expand(-1, -1, -1, 3)
        reference = reference.expand(-1, -1, -1, 3)
        for image, ref in ((source, reference), (reference, source)):
            self.assertTrue(torch.equal(match_colors(image, ref, 1., method="histogram"), image))

    def test_identity_reference_is_nearly_unchanged(self):
        image = rand_image(1, 48, 48, seed=2)
        out = match_colors(image, image, 1.0)
        self.assertTrue(torch.allclose(out, image, atol=5e-3))

    def test_strength_zero_is_bit_exact_passthrough(self):
        image = rand_image(1, 32, 32, seed=3)
        reference = rand_image(1, 32, 32, seed=4) * 0.5
        out = match_colors(image, reference, 0.0)
        self.assertTrue(torch.equal(out, image))

    def test_gray_world_shift_is_corrected(self):
        base = rand_image(1, 64, 64, seed=5) * 0.6 + 0.2
        shifted = base.clone()
        shifted[..., 0] = (shifted[..., 0] + 0.15).clamp(0.0, 1.0)  # warm cast
        out = match_colors(shifted, base, 1.0)
        # The matched image's channel means land near the reference means.
        for channel in range(3):
            self.assertLess(
                abs(float(out[..., channel].mean() - base[..., channel].mean())),
                0.02,
            )
        # And the fix moved the red channel back down substantially.
        self.assertLess(
            abs(float(out[..., 0].mean() - base[..., 0].mean())),
            abs(float(shifted[..., 0].mean() - base[..., 0].mean())) / 3.0,
        )

    def test_partial_strength_lands_between(self):
        base = rand_image(1, 32, 32, seed=6) * 0.5 + 0.25
        shifted = (base + 0.2).clamp(0.0, 1.0)
        full = match_colors(shifted, base, 1.0)
        half = match_colors(shifted, base, 0.5)
        expected = shifted + 0.5 * (full - shifted)
        self.assertTrue(torch.allclose(half, expected, atol=1e-5))

    def test_mask_restricts_stats_and_application(self):
        image = rand_image(1, 40, 40, seed=7) * 0.5
        image[:, 10:30, 10:30] = (image[:, 10:30, 10:30] + 0.3).clamp(0.0, 1.0)
        reference = rand_image(1, 40, 40, seed=8) * 0.5
        mask = box_mask(40, 40, 10, 30, 10, 30)
        out = match_colors(image, reference, 1.0, mask)
        # Outside the mask: bit-identical.
        self.assertTrue(torch.equal(out[:, :10], image[:, :10]))
        self.assertTrue(torch.equal(out[:, 30:], image[:, 30:]))
        self.assertTrue(torch.equal(out[:, :, :10], image[:, :, :10]))
        self.assertTrue(torch.equal(out[:, :, 30:], image[:, :, 30:]))
        # Inside the mask: actually corrected toward the reference stats.
        self.assertFalse(torch.equal(out[:, 10:30, 10:30], image[:, 10:30, 10:30]))
        inside = out[:, 10:30, 10:30]
        for channel in range(3):
            self.assertLess(
                abs(float(inside[..., channel].mean() - reference[..., channel].mean())),
                0.05,
            )

    def test_empty_mask_is_a_clean_passthrough(self):
        image = rand_image(1, 24, 24, seed=9)
        reference = rand_image(1, 24, 24, seed=10)
        mask = torch.zeros((1, 24, 24), dtype=torch.float32)
        out = match_colors(image, reference, 1.0, mask)
        self.assertTrue(torch.equal(out, image))
        self.assertFalse(bool(out.isnan().any()))

    def test_flat_image_region_does_not_explode(self):
        image = torch.full((1, 16, 16, 3), 0.5, dtype=torch.float32)
        reference = rand_image(1, 16, 16, seed=11)
        out = match_colors(image, reference, 1.0)
        self.assertFalse(bool(out.isnan().any()))
        self.assertTrue(bool((out >= 0.0).all() and (out <= 1.0).all()))

    def test_reference_batch_one_broadcasts(self):
        image = rand_image(3, 24, 24, seed=12)
        reference = rand_image(1, 24, 24, seed=13)
        out = match_colors(image, reference, 1.0)
        self.assertEqual(out.shape, image.shape)
        # Each frame is matched independently against the same reference.
        solo = match_colors(image[1:2], reference, 1.0)
        self.assertTrue(torch.allclose(out[1:2], solo, atol=1e-6))

    def test_mismatched_reference_batch_is_rejected(self):
        with self.assertRaises(ValueError):
            match_colors(rand_image(3, 16, 16), rand_image(2, 16, 16), 1.0)

    def test_mismatched_mask_is_rejected(self):
        with self.assertRaises(ValueError):
            match_colors(
                rand_image(1, 16, 16),
                rand_image(1, 16, 16),
                1.0,
                torch.zeros((1, 8, 8)),
            )


class NodeWiringTests(unittest.TestCase):
    def test_node_mapping_and_execution(self):
        from nodes.node_color_match import (
            NODE_CLASS_MAPPINGS,
            NODE_DISPLAY_NAME_MAPPINGS,
        )

        self.assertIn("AUSBOSS_NODES_ColorMatch", NODE_CLASS_MAPPINGS)
        self.assertEqual(
            NODE_DISPLAY_NAME_MAPPINGS["AUSBOSS_NODES_ColorMatch"],
            "Color Match 🆎",
        )
        cls = NODE_CLASS_MAPPINGS["AUSBOSS_NODES_ColorMatch"]
        self.assertIn("AusBoss/Image", cls.CATEGORY)
        self.assertEqual(cls.RETURN_TYPES, ("IMAGE",))
        image = rand_image(1, 24, 24, seed=20)
        result = getattr(cls(), cls.FUNCTION)(
            image=image, reference=image, strength=0.0
        )
        self.assertEqual(len(result), 1)
        self.assertTrue(torch.equal(result[0], image))


class ReferenceModeTests(unittest.TestCase):
    def test_first_frame_mode_needs_no_reference(self):
        node = AusBossColorMatch()
        frames = rand_image(3, 24, 24, seed=21)
        (out,) = node.match(frames, 1.0, reference_mode="first_frame")
        self.assertEqual(out.shape, frames.shape)
        # The first frame is its own reference, so it barely moves.
        self.assertTrue(torch.allclose(out[0], frames[0], atol=2e-3))

    def test_first_frame_mode_matches_the_explicit_equivalent(self):
        node = AusBossColorMatch()
        frames = rand_image(4, 16, 16, seed=22)
        (auto,) = node.match(frames, 1.0, reference_mode="first_frame")
        explicit = match_colors(frames, frames[:1], 1.0)
        self.assertTrue(torch.equal(auto, explicit))

    def test_reference_mode_without_reference_raises_clearly(self):
        node = AusBossColorMatch()
        with self.assertRaisesRegex(ValueError, "first_frame"):
            node.match(rand_image(2, 8, 8), 1.0)



def drifted_edit(seed: int = 30):
    """A picture, and the same picture after an edit: the kept parts come back
    darker with more contrast and colour, and one block is new, bright green."""
    before = rand_image(1, 48, 48, seed) * 0.6 + 0.2
    lab = rgb_to_lab(before)
    lab = torch.cat([lab[..., :1] * 1.1 - 4.0, lab[..., 1:] * 1.25], dim=-1)
    after = lab_to_rgb(lab)
    after[:, 30:44, 30:44, :] = torch.tensor([0.25, 0.75, 0.2])
    new = torch.zeros((1, 48, 48), dtype=torch.bool)
    new[:, 30:44, 30:44] = True
    return before, after, new


class KeptMethodTests(unittest.TestCase):
    def test_undoes_the_drift_on_the_kept_parts(self):
        before, after, new = drifted_edit()
        out = match_colors(after, before, 1.0, method="kept")
        kept = ~new
        drift = (rgb_to_lab(after) - rgb_to_lab(before)).norm(dim=-1)[kept].mean()
        left = (rgb_to_lab(out) - rgb_to_lab(before)).norm(dim=-1)[kept].mean()
        self.assertLess(float(left), float(drift) * 0.25)

    def test_new_content_keeps_its_own_colour(self):
        before, after, new = drifted_edit()
        green = rgb_to_lab(after)[new].mean(0)
        kept = rgb_to_lab(match_colors(after, before, 1.0, method="kept"))[new].mean(0)
        lab = rgb_to_lab(match_colors(after, before, 1.0, method="lab"))[new].mean(0)
        # Still clearly green (negative a), close to its own hue...
        self.assertLess(float(kept[1]), -30.0)
        self.assertLess(float((kept[1:] - green[1:]).norm()), 20.0)
        # ...where a whole-picture statistics match drags it much further.
        self.assertGreater(float((lab[1:] - green[1:]).norm()), float((kept[1:] - green[1:]).norm()))

    def test_unchanged_picture_stays_put(self):
        image = rand_image(1, 24, 24, seed=31)
        out = match_colors(image, image.clone(), 1.0, method="kept")
        self.assertTrue(torch.allclose(out, image, atol=3e-3))

    def test_mask_limits_where_it_measures_and_fixes(self):
        before, after, _ = drifted_edit()
        mask = box_mask(48, 48, 0, 24, 0, 48)
        out = match_colors(after, before, 1.0, mask=mask, method="kept")
        self.assertTrue(torch.equal(out[:, 24:], after[:, 24:]))
        self.assertFalse(torch.allclose(out[:, :24], after[:, :24], atol=1e-3))

    def test_needs_the_same_size_reference(self):
        with self.assertRaisesRegex(ValueError, "same size"):
            match_colors(rand_image(1, 16, 16), rand_image(1, 8, 8), 1.0, method="kept")


if __name__ == "__main__":
    unittest.main()
