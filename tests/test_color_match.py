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
from nodes._color_helpers import lab_to_rgb, match_colors, pick_method, rgb_to_lab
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


class ExcludeMaskTests(unittest.TestCase):
    """exclude_mask: left out of the measurement, still corrected (issue #531)."""

    SIZE = 96

    def setUp(self):
        size = self.SIZE
        y, x = torch.meshgrid(torch.linspace(0, 1, size), torch.linspace(0, 1, size), indexing="ij")
        scene = torch.stack([0.25 + 0.3 * x, 0.3 + 0.3 * y, 0.35 + 0.3 * x * y], dim=-1)
        scene = scene + (rand_image(1, size, size, seed=8)[0] - 0.5) * 0.1
        self.changed = box_mask(size, size, 24, 72, 24, 72)
        inside = self.changed[0, ..., None] > 0.5
        noise = (rand_image(1, size, size, seed=9)[0] - 0.5) * 0.08
        # Blue before the edit, warm skin after it: both far from the scene.
        self.before = torch.where(inside, torch.tensor([0.15, 0.2, 0.7]) + noise, scene)[None]
        self.wanted = torch.where(inside, torch.tensor([0.8, 0.6, 0.48]) + noise, scene)[None]
        self.edited = self.wanted + torch.tensor([0.05, -0.03, -0.05])

    def off(self, result, where, wanted=None):
        gap = (result - (self.wanted if wanted is None else wanted)).abs().mean(-1)
        return float((gap * where).sum() / where.sum()) * 255

    def test_every_method_undoes_the_shift_on_both_parts(self):
        for method in _color_helpers.COLOR_MATCH_METHODS:
            fixed = match_colors(self.edited, self.before, 1.0, None, method, exclude_mask=self.changed)
            self.assertLess(self.off(fixed, 1 - self.changed), 2.5, method)
            self.assertLess(self.off(fixed, self.changed), 5.0, method)

    def test_what_is_under_the_mask_never_steers_the_result(self):
        other = torch.where(self.changed[..., None] > 0.5, torch.tensor([0.0, 1.0, 0.0]), self.before)
        painted = torch.where(self.changed[..., None] > 0.5, torch.tensor([0.1, 0.9, 0.9]), self.edited)
        outside = self.changed[0] < 0.5
        for method in _color_helpers.COLOR_MATCH_METHODS:
            one = match_colors(self.edited, self.before, 1.0, None, method, exclude_mask=self.changed)
            two = match_colors(painted, other, 1.0, None, method, exclude_mask=self.changed)
            self.assertTrue(torch.allclose(one[0][outside], two[0][outside], atol=1e-5), method)

    def test_mask_still_decides_where_the_fix_lands(self):
        left = box_mask(self.SIZE, self.SIZE, 0, self.SIZE, 0, 48)
        for method in _color_helpers.COLOR_MATCH_METHODS:
            for invert, mask in ((False, left), (True, 1 - left)):
                fixed = match_colors(self.edited, self.before, 1.0, mask, method, invert, exclude_mask=self.changed)
                self.assertTrue(torch.equal(fixed[:, :, 48:], self.edited[:, :, 48:]), method)
                self.assertLess(self.off(fixed, left), 5.0, method)

    def test_an_empty_mask_leaves_nothing_out(self):
        empty = torch.zeros_like(self.changed)
        for method in ("rgb", "lab", "mkl", "kept"):
            plain = match_colors(self.edited, self.edited.flip(1), 1.0, None, method)
            same = match_colors(self.edited, self.edited.flip(1), 1.0, None, method, exclude_mask=empty)
            self.assertLess(float((plain - same).abs().max()), 0.01, method)

    def test_nothing_left_to_measure_returns_the_picture(self):
        everything = torch.ones_like(self.changed)
        for method in _color_helpers.COLOR_MATCH_METHODS:
            same = match_colors(self.edited, self.before, 1.0, None, method, exclude_mask=everything)
            self.assertTrue(torch.equal(same, self.edited), method)

    def test_one_mask_wired_into_both_inputs_learns_from_around_it(self):
        for method in _color_helpers.COLOR_MATCH_METHODS:
            fixed = match_colors(self.edited, self.before, 1.0, self.changed, method, exclude_mask=self.changed)
            whole = match_colors(self.edited, self.before, 1.0, None, method, exclude_mask=self.changed)
            self.assertLess(self.off(fixed, self.changed), 4.0, method)
            self.assertLess(float(((fixed - whole).abs().mean(-1) * self.changed).max()), 0.01, method)
            self.assertTrue(torch.equal(fixed[self.changed == 0], self.edited[self.changed == 0]), method)

    def test_one_covered_frame_does_not_touch_the_others(self):
        clip = self.edited.expand(3, -1, -1, -1)
        masks = torch.cat([self.changed, torch.ones_like(self.changed), self.changed])
        for method in _color_helpers.COLOR_MATCH_METHODS:
            out = match_colors(clip, self.before, 1.0, None, method, exclude_mask=masks)
            alone = match_colors(self.edited, self.before, 1.0, None, method, exclude_mask=self.changed)
            self.assertTrue(torch.equal(out[1], clip[1]), method)
            self.assertTrue(torch.allclose(out[0], alone[0], atol=1e-5), method)
            self.assertTrue(torch.allclose(out[2], alone[0], atol=1e-5), method)

    def test_a_plain_background_does_not_recolour_the_new_part(self):
        # A gray wall says nothing about how strong a colour should be.
        noise = (rand_image(1, self.SIZE, self.SIZE, seed=10) - 0.5) * 0.004
        inside = self.changed[..., None] > 0.5
        for wall in (torch.zeros_like(noise), noise):
            before = 0.5 + wall
            wanted = torch.where(inside, torch.tensor([0.8, 0.25, 0.2]), 0.5 + wall.flip(1) * 0.3)
            edited = wanted + 0.04
            for method in _color_helpers.COLOR_MATCH_METHODS:
                fixed = match_colors(edited, before, 1.0, None, method, exclude_mask=self.changed)
                self.assertLess(self.off(fixed, self.changed, wanted), 6.0, method)

    def test_first_frame_leaves_out_both_places_of_a_moving_subject(self):
        size = self.SIZE
        scene = self.before * (1 - self.changed[..., None]) + 0.45 * self.changed[..., None]
        here, there = box_mask(size, size, 30, 66, 4, 40), box_mask(size, size, 30, 66, 52, 88)
        subject = torch.tensor([0.95, 0.1, 0.1])
        frames = torch.cat([torch.where(m[..., None] > 0.5, subject, scene) for m in (here, there)])
        drifted = torch.cat([frames[:1], frames[1:] + 0.06])
        for method in _color_helpers.COLOR_MATCH_METHODS:
            (out,) = AusBossColorMatch().match(
                drifted, 1.0, method=method, reference_mode="first_frame", exclude_mask=torch.cat([here, there])
            )
            self.assertLess(float((out[1] - frames[1]).abs().mean()) * 255, 2.5, method)

    def test_sizes_must_agree(self):
        with self.assertRaisesRegex(ValueError, "same size"):
            match_colors(self.edited, self.before[:, :50], 1.0, exclude_mask=self.changed)
        with self.assertRaisesRegex(ValueError, "mask"):
            match_colors(self.edited, self.before, 1.0, exclude_mask=self.changed[:, :50])
        with self.assertRaisesRegex(ValueError, "batch"):
            match_colors(self.edited, self.before, 1.0, exclude_mask=self.changed.expand(2, -1, -1))

    def test_nearly_flat_rgb_is_not_blown_up(self):
        flat = 0.5 + (rand_image(1, 32, 32, seed=11) - 0.5) * 1e-5
        out = match_colors(flat, rand_image(1, 32, 32, seed=12), 1.0, method="rgb")
        self.assertLess(float(out.std(dim=(1, 2)).max()), 0.01)


class LocalAndAutoTests(unittest.TestCase):
    """local follows a tint that differs across the picture; auto picks it for an edit."""

    def setUp(self):
        height, width = 160, 224
        y, x = torch.meshgrid(torch.linspace(0, 1, height), torch.linspace(0, 1, width), indexing="ij")
        detail = torch.nn.functional.interpolate(
            torch.rand((1, 3, 20, 28), generator=torch.Generator().manual_seed(1)), size=(height, width), mode="bicubic"
        )[0].permute(1, 2, 0)
        self.before = (0.25 + 0.3 * detail + 0.2 * x[..., None]).clamp(0, 1)[None]
        self.changed = box_mask(height, width, 60, 110, 80, 140)
        self.wanted = torch.where(self.changed[..., None] > 0.5, torch.tensor([0.75, 0.3, 0.25]) + 0.1 * detail, self.before)
        lab = rgb_to_lab(self.wanted)
        uneven = torch.stack([6 * (x - 0.5), 8 * (y - 0.5), 8 * (x - y)], dim=-1)
        self.edited = lab_to_rgb(lab + uneven)

    def off(self, result, where):
        gap = (rgb_to_lab(result) - rgb_to_lab(self.wanted)).norm(dim=-1)
        return float((gap * where).sum() / where.sum())

    def test_local_fixes_an_uneven_tint(self):
        rest = 1 - self.changed
        for excluded in (None, self.changed):
            one_shift = match_colors(self.edited, self.before, 1.0, None, "kept", exclude_mask=excluded)
            fixed = match_colors(self.edited, self.before, 1.0, None, "local", exclude_mask=excluded)
            self.assertLess(self.off(fixed, rest), 1.5)
            self.assertGreater(self.off(one_shift, rest), 2 * self.off(fixed, rest))
            self.assertLess(self.off(fixed, self.changed), 3.0)

    def test_local_is_not_fooled_by_a_big_new_part(self):
        height, width = self.before.shape[1:3]
        big = box_mask(height, width, 40, height, 0, width)
        gray = self.before.mean(-1, keepdim=True)
        # Most of the picture is something new, or the same things recoloured.
        new = torch.tensor([0.85, 0.45, 0.1]) * (0.5 + gray.flip(1).flip(2))
        recoloured = torch.tensor([0.78, 0.25, 0.2]) + (gray - 0.5) * 0.3
        part = box_mask(height, width, 30, 130, 40, 190)
        for changed, content in ((big, new), (part, recoloured)):
            wanted = torch.where(changed[..., None] > 0.5, content, self.before).clamp(0, 1)
            edited = lab_to_rgb(rgb_to_lab(wanted) + torch.tensor([-2.0, 4.0, 6.0]))
            fixed = match_colors(edited, self.before, 1.0, None, "local")
            gap = (rgb_to_lab(fixed) - rgb_to_lab(wanted)).norm(dim=-1)
            self.assertLess(float(gap.mean()), 4.0)

    def test_an_edits_mask_wired_into_mask_does_not_recolour_the_new_part(self):
        for method, limit in (("kept", 12.0), ("local", 4.0)):
            fixed = match_colors(self.edited, self.before, 1.0, self.changed, method)
            self.assertLess(self.off(fixed, self.changed), limit, method)
            self.assertTrue(torch.equal(fixed[self.changed == 0], self.edited[self.changed == 0]), method)

    def test_a_pasted_piece_still_learns_inside_its_mask(self):
        # Only the pasted box shifted; the picture around it is the original.
        box = box_mask(160, 224, 20, 140, 30, 200)
        shifted = lab_to_rgb(rgb_to_lab(self.wanted) + torch.tensor([7.0, 4.0, 9.0]))
        pasted = torch.where(box[..., None] > 0.5, shifted, self.before)
        for method in ("kept", "local"):
            fixed = match_colors(pasted, self.before, 1.0, box, method)
            self.assertLess(self.off(fixed, box * (1 - self.changed)), 2.0, method)

    def test_local_leaves_an_unchanged_picture_alone(self):
        same = match_colors(self.before, self.before, 1.0, None, "local")
        self.assertLess(float((same - self.before).abs().max()), 0.01)

    def test_auto_tells_an_edit_from_another_picture(self):
        other = self.before.flip(1).flip(2)
        self.assertEqual(pick_method(self.edited, self.before), "local")
        self.assertEqual(pick_method(other, self.before), "lab")
        self.assertEqual(pick_method(self.edited, self.before[:, :100]), "lab")
        self.assertEqual(pick_method(self.edited, self.before, first_frame=True), "lab")
        self.assertEqual(pick_method(other, self.before, excluding=True), "local")

    def test_auto_runs_and_reports_what_it_picked(self):
        node = AusBossColorMatch()
        answer = node.match(self.edited, 1.0, reference=self.before, method="auto")
        (plain,) = node.match(self.edited, 1.0, reference=self.before, method="local")
        self.assertEqual(answer["ui"], {"ausboss_color_match": ["local"]})
        self.assertTrue(torch.equal(answer["result"][0], plain))

    def test_an_old_prompt_without_a_method_still_runs_lab(self):
        node = AusBossColorMatch()
        (old,) = node.match(self.edited, 1.0, reference=self.before)
        (lab,) = node.match(self.edited, 1.0, reference=self.before, method="lab")
        self.assertTrue(torch.equal(old, lab))

    def test_tiny_and_gray_pictures_run(self):
        for shape in ((1, 1, 1, 3), (1, 3, 200, 3), (2, 9, 9, 1)):
            image = torch.rand(shape, generator=torch.Generator().manual_seed(2))
            for method in ("local", pick_method(image, image)):
                self.assertEqual(match_colors(image, image, 1.0, None, method).shape[:3], shape[:3])


if __name__ == "__main__":
    unittest.main()
