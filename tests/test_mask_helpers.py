from __future__ import annotations

import importlib
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes import _mask_helpers as mask_helpers
from nodes import node_refine_mask
from nodes._mask_helpers import (
    _guide_frames,
    _torch_fill_holes,
    blur_mask,
    fill_mask_holes,
    grow_shrink_mask,
    refine_mask,
    remap_mask,
    smooth_mask,
)


def _importable(module: str, attribute: str | None = None) -> bool:
    try:
        imported = importlib.import_module(module)
    except Exception:
        return False
    return attribute is None or hasattr(imported, attribute)


HAS_GUIDED_FILTER = _importable("cv2", "ximgproc")
HAS_MATTING = _importable("pymatting")


def donut_mask() -> torch.Tensor:
    mask = torch.zeros((1, 16, 16), dtype=torch.float32)
    mask[:, 3:13, 3:13] = 1.0
    mask[:, 6:10, 6:10] = 0.0
    return mask


class GrowShrinkTests(unittest.TestCase):
    def test_grow_and_shrink_change_area_in_the_right_direction(self):
        mask = torch.zeros((1, 12, 12), dtype=torch.float32)
        mask[:, 4:8, 4:8] = 1.0
        self.assertGreater(grow_shrink_mask(mask, 2).sum(), mask.sum())
        self.assertLess(grow_shrink_mask(mask, -1).sum(), mask.sum())
        self.assertTrue(torch.equal(grow_shrink_mask(mask, 0), mask))

    def test_grow_by_one_adds_exactly_one_pixel_ring(self):
        mask = torch.zeros((1, 9, 9), dtype=torch.float32)
        mask[:, 4, 4] = 1.0
        grown = grow_shrink_mask(mask, 1)
        self.assertEqual(int(grown.sum()), 9)


class FillHolesTests(unittest.TestCase):
    def test_enclosed_hole_is_filled_but_outside_stays_empty(self):
        filled = fill_mask_holes(donut_mask())
        self.assertTrue(torch.all(filled[:, 6:10, 6:10] == 1.0))
        self.assertTrue(torch.all(filled[:, 0:2] == 0.0))

    def test_torch_fallback_matches_expected_fill(self):
        solid = donut_mask() >= 0.5
        filled = _torch_fill_holes(solid)
        self.assertTrue(bool(filled[:, 7, 7].all()))
        self.assertFalse(bool(filled[:, 0, 0].any()))

    def test_border_connected_gap_is_not_treated_as_a_hole(self):
        opened = donut_mask()
        opened[:, 0:8, 8] = 0.0  # cut a channel from the top edge into the hole
        filled = fill_mask_holes(opened)
        self.assertEqual(float(filled[:, 7, 8]), 0.0)  # inside the (now open) gap
        self.assertEqual(float(filled[:, 1, 8]), 0.0)  # the channel itself


def kept_subject_mask(size: int = 100) -> torch.Tensor:
    """Everything painted except a kept subject, with two brush gaps.

    On a 100x100 picture: the subject is 40x40 (16% of the picture), the
    gaps 3x3 (0.09%) and 10x10 (exactly 1%). All three are enclosed.
    """
    mask = torch.ones((1, size, size), dtype=torch.float32)
    mask[:, 30:70, 30:70] = 0.0  # the subject someone left unpainted
    mask[:, 5:8, 5:8] = 0.0  # a speck the brush missed
    mask[:, 80:90, 10:20] = 0.0  # a gap between two strokes
    return mask


SUBJECT = (slice(None), slice(30, 70), slice(30, 70))
SPECK = (slice(None), slice(5, 8), slice(5, 8))
GAP = (slice(None), slice(80, 90), slice(10, 20))


class FillHolesLimitTests(unittest.TestCase):
    def test_a_hole_bigger_than_the_limit_stays(self):
        filled = fill_mask_holes(kept_subject_mask(), 2.0)
        self.assertTrue(torch.all(filled[SUBJECT] == 0.0))

    def test_holes_up_to_the_limit_fill(self):
        filled = fill_mask_holes(kept_subject_mask(), 2.0)
        self.assertTrue(torch.all(filled[SPECK] == 1.0))
        self.assertTrue(torch.all(filled[GAP] == 1.0))

    def test_zero_fills_every_hole_as_before(self):
        mask = kept_subject_mask()
        unlimited = fill_mask_holes(mask)
        self.assertTrue(torch.all(unlimited == 1.0))  # the subject is filled too
        # 0 is the default; 100 and up cannot leave a hole out either, and a
        # value that is not a number keeps the old fill rather than failing.
        for value in (0.0, 100.0, 250.0, float("nan")):
            self.assertTrue(torch.equal(fill_mask_holes(mask, value), unlimited), value)
        self.assertTrue(torch.equal(
            refine_mask(mask, 1, 1.5, True, max_hole_size=0.0)[0],
            refine_mask(mask, 1, 1.5, True)[0],
        ))

    def test_a_hole_exactly_at_the_limit_fills(self):
        mask = kept_subject_mask()
        self.assertTrue(torch.all(fill_mask_holes(mask, 1.0)[GAP] == 1.0))  # 100 px of 10000
        self.assertTrue(torch.all(fill_mask_holes(mask, 0.99)[GAP] == 0.0))

    def test_the_limit_is_a_share_of_the_whole_picture(self):
        # The same 10x10 gap is 1% of a 100x100 picture, 0.25% of 200x200.
        small = kept_subject_mask(100)
        large = kept_subject_mask(200)
        self.assertTrue(torch.all(fill_mask_holes(small, 0.5)[GAP] == 0.0))
        self.assertTrue(torch.all(fill_mask_holes(large, 0.5)[GAP] == 1.0))

    def test_an_area_touching_the_edge_is_never_filled(self):
        mask = kept_subject_mask()
        mask[:, 0:31, 48:52] = 0.0  # a channel from the top edge into the subject
        for value in (0.0, 2.0, 50.0):
            filled = fill_mask_holes(mask, value)
            self.assertTrue(torch.all(filled[SUBJECT] == 0.0), value)
            self.assertTrue(torch.all(filled[:, 0:31, 48:52] == 0.0), value)
            self.assertTrue(torch.all(filled[SPECK] == 1.0), value)

    def test_torch_fallback_gives_the_same_result(self):
        mask = torch.cat([kept_subject_mask(), kept_subject_mask().flip(-1)])
        with_scipy = fill_mask_holes(mask, 2.0)
        original = mask_helpers._scipy_fill_holes
        mask_helpers._scipy_fill_holes = None
        self.addCleanup(setattr, mask_helpers, "_scipy_fill_holes", original)
        self.assertTrue(torch.equal(fill_mask_holes(mask, 2.0), with_scipy))

    def test_each_picture_in_a_batch_is_judged_on_its_own(self):
        mask = kept_subject_mask().repeat(2, 1, 1)
        mask[1, 30:70, 30:70] = 1.0  # the second picture has no subject left out
        filled = fill_mask_holes(mask, 2.0)
        self.assertTrue(torch.all(filled[0, 30:70, 30:70] == 0.0))
        self.assertTrue(torch.all(filled[:, 80:90, 10:20] == 1.0))

    def test_only_the_big_hole_differs_from_the_old_fill(self):
        mask = kept_subject_mask()
        mask[:, 0:4, :] = 0.3  # a soft fringe along the top edge: not a hole
        mask[:, 29, 30:70] = 0.8  # a soft rim on the subject's outline: selected
        limited = fill_mask_holes(mask, 2.0)
        unlimited = fill_mask_holes(mask)
        self.assertTrue(torch.all(limited[:, 0:4, :] == 0.3))
        outside = torch.ones_like(mask, dtype=torch.bool)
        outside[SUBJECT] = False
        self.assertTrue(torch.equal(limited[outside], unlimited[outside]))
        self.assertTrue(torch.all(limited[SUBJECT] == 0.0))

    def test_mask_refine_node_takes_the_limit(self):
        node = node_refine_mask.AusBossRefineMask()
        spec = node.INPUT_TYPES()["optional"]["max_hole_size"]
        self.assertEqual(spec[0], "FLOAT")
        self.assertEqual((spec[1]["default"], spec[1]["min"], spec[1]["max"]), (0.0, 0.0, 100.0))
        settings = dict(expand=0, blur=0.0, fill_holes=True, smooth=0, black_point=0.0,
                        white_point=1.0, edge_refine="off", preview=False)
        kept, inverted = node.refine(kept_subject_mask(), max_hole_size=2.0, **settings)
        self.assertTrue(torch.all(kept[SUBJECT] == 0.0))
        self.assertTrue(torch.all(kept[GAP] == 1.0))
        torch.testing.assert_close(inverted, 1.0 - kept)
        # Without the input, as an API prompt from before it existed.
        everything, _ = node.refine(kept_subject_mask(), **settings)
        self.assertTrue(torch.all(everything == 1.0))

    def test_mask_refine_is_an_output_node_so_it_can_run_on_its_own(self):
        self.assertIs(node_refine_mask.AusBossRefineMask.OUTPUT_NODE, True)


class SmoothTests(unittest.TestCase):
    def test_zero_smooth_is_identity(self):
        mask = donut_mask()
        self.assertTrue(torch.equal(smooth_mask(mask, 0), mask))

    def test_output_stays_binary(self):
        mask = donut_mask()
        smoothed = smooth_mask(mask, 2)
        self.assertTrue(torch.all((smoothed == 0.0) | (smoothed == 1.0)))

    def test_isolated_speck_and_pinhole_are_melted(self):
        # A lone pixel blurs to a peak of K(0)^2 < 0.5, so re-binarizing at
        # 0.5 removes it; by symmetry a lone hole in a solid field closes.
        speck = torch.zeros((1, 15, 15), dtype=torch.float32)
        speck[:, 7, 7] = 1.0
        self.assertEqual(float(smooth_mask(speck, 1).sum()), 0.0)
        pinhole = 1.0 - speck
        self.assertEqual(float(smooth_mask(pinhole, 1).sum()), 15.0 * 15.0)

    def test_straight_edge_survives_unchanged(self):
        # Blurring a half-plane gives values that cross 0.5 exactly between
        # the last 0 column and the first 1 column, so the edge snaps back.
        mask = torch.zeros((1, 16, 16), dtype=torch.float32)
        mask[:, :, 8:] = 1.0
        self.assertTrue(torch.equal(smooth_mask(mask, 2), mask))

    def test_smooth_does_not_feather_but_blur_does(self):
        mask = donut_mask()
        smoothed = smooth_mask(mask, 2)
        blurred = blur_mask(mask, 2.0)
        self.assertEqual(len(torch.unique(smoothed)), 2)
        self.assertGreater(len(torch.unique(blurred)), 2)

    def test_refine_smooth_default_preserves_previous_behavior(self):
        mask = donut_mask()
        legacy = refine_mask(mask, 1, 1.5, True)
        keyword = refine_mask(mask, 1, 1.5, True, smooth=0)
        self.assertTrue(torch.equal(legacy[0], keyword[0]))


class RemapTests(unittest.TestCase):
    def test_hand_computed_levels(self):
        # (value - 0.1) / (0.9 - 0.1), clamped to [0, 1].
        values = torch.tensor([[[0.0, 0.1, 0.3, 0.5, 0.9, 1.0]]])
        expected = torch.tensor([[[0.0, 0.0, 0.25, 0.5, 1.0, 1.0]]])
        self.assertTrue(torch.allclose(remap_mask(values, 0.1, 0.9), expected))

    def test_default_points_are_an_exact_identity(self):
        mask = torch.rand((1, 8, 8))
        self.assertTrue(torch.equal(remap_mask(mask, 0.0, 1.0), mask))

    def test_degenerate_points_act_as_a_hard_threshold(self):
        values = torch.tensor([[[0.0, 0.49, 0.5, 0.51, 1.0]]])
        expected = torch.tensor([[[0.0, 0.0, 0.0, 1.0, 1.0]]])
        self.assertTrue(torch.equal(remap_mask(values, 0.5, 0.5), expected))
        self.assertTrue(torch.equal(remap_mask(values, 0.5, 0.2), expected))

    def test_refine_applies_remap_last_and_defaults_stay_identical(self):
        mask = donut_mask()
        soft, _inverted = refine_mask(mask, 0, 2.0, False)
        remapped, inverted = refine_mask(mask, 0, 2.0, False, black_point=0.2, white_point=0.8)
        self.assertTrue(torch.allclose(remapped, remap_mask(soft, 0.2, 0.8)))
        self.assertTrue(torch.allclose(remapped + inverted, torch.ones_like(remapped)))
        legacy = refine_mask(mask, 1, 1.5, True)
        keyword = refine_mask(mask, 1, 1.5, True, black_point=0.0, white_point=1.0)
        self.assertTrue(torch.equal(legacy[0], keyword[0]))


class BlurAndRefineTests(unittest.TestCase):
    def test_blur_softens_edges_and_stays_in_range(self):
        mask = torch.zeros((1, 16, 16), dtype=torch.float32)
        mask[:, :, 8:] = 1.0
        blurred = blur_mask(mask, 2.0)
        self.assertGreater(float(blurred[:, 8, 7]), 0.0)
        self.assertLess(float(blurred[:, 8, 8]), 1.0)
        self.assertGreaterEqual(float(blurred.min()), 0.0)
        self.assertLessEqual(float(blurred.max()), 1.0)
        self.assertTrue(torch.equal(blur_mask(mask, 0.0), mask))

    def test_refine_returns_mask_and_exact_inverse_and_accepts_2d(self):
        mask2d = torch.zeros((10, 10), dtype=torch.float32)
        mask2d[2:6, 2:6] = 1.0
        refined, inverted = refine_mask(mask2d, 1, 1.5, True)
        self.assertEqual(tuple(refined.shape), (1, 10, 10))
        self.assertTrue(torch.allclose(refined + inverted, torch.ones_like(refined)))

    def test_refine_rejects_wrong_rank(self):
        with self.assertRaisesRegex(ValueError, "BHW"):
            refine_mask(torch.zeros((1, 1, 4, 4)), 0, 0.0, False)


def square_mask(batch: int = 1) -> torch.Tensor:
    mask = torch.zeros((batch, 32, 32), dtype=torch.float32)
    mask[:, 8:24, 8:24] = 1.0
    return mask


def square_guide(batch: int = 1) -> torch.Tensor:
    image = torch.zeros((batch, 32, 32, 3), dtype=torch.float32)
    image[:, 8:24, 8:24, :] = 1.0
    return image


class EdgeRefineSelectionTests(unittest.TestCase):
    def test_each_tier_requires_the_guide_image(self):
        for mode in ("guided filter", "matting"):
            with self.assertRaisesRegex(ValueError, "guide_image"):
                refine_mask(square_mask(), 0, 0.0, False, edge_refine=mode)

    def test_unknown_mode_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "edge_refine"):
            refine_mask(square_mask(), 0, 0.0, False, edge_refine="sharpen")

    def test_off_ignores_a_connected_guide(self):
        plain = refine_mask(square_mask(), 0, 1.0, False)
        with_guide = refine_mask(
            square_mask(), 0, 1.0, False, edge_refine="off", guide_image=square_guide()
        )
        self.assertTrue(torch.equal(plain[0], with_guide[0]))

    def test_guide_frames_validates_rank_size_and_batch(self):
        with self.assertRaisesRegex(ValueError, "BHWC"):
            _guide_frames(torch.zeros((32, 32, 3)), 1, 32, 32)
        with self.assertRaisesRegex(ValueError, "16x16"):
            _guide_frames(torch.zeros((1, 16, 16, 3)), 1, 32, 32)
        with self.assertRaisesRegex(ValueError, "one guide frame"):
            _guide_frames(torch.zeros((3, 32, 32, 3)), 2, 32, 32)

    def test_guide_frames_broadcasts_a_single_frame(self):
        frames = _guide_frames(square_guide(1), 3, 32, 32)
        self.assertEqual(tuple(frames.shape), (3, 32, 32, 3))


class EdgeRefineDependencyTests(unittest.TestCase):
    def _patched_import(self, replacement):
        original = mask_helpers._optional_import
        mask_helpers._optional_import = replacement
        self.addCleanup(setattr, mask_helpers, "_optional_import", original)

    def test_missing_cv2_names_the_optional_install(self):
        def failing(name):
            raise ImportError(f"No module named '{name}'")

        self._patched_import(failing)
        with self.assertRaisesRegex(RuntimeError, "opencv-contrib-python"):
            refine_mask(
                square_mask(), 0, 0.0, False,
                edge_refine="guided filter", guide_image=square_guide(),
            )

    def test_cv2_without_contrib_names_the_optional_install(self):
        self._patched_import(lambda name: types.SimpleNamespace())
        with self.assertRaisesRegex(RuntimeError, "opencv-contrib-python"):
            refine_mask(
                square_mask(), 0, 0.0, False,
                edge_refine="guided filter", guide_image=square_guide(),
            )

    def test_missing_pymatting_names_the_optional_install(self):
        def failing(name):
            raise ImportError(f"No module named '{name}'")

        self._patched_import(failing)
        with self.assertRaisesRegex(RuntimeError, "pymatting"):
            refine_mask(
                square_mask(), 0, 0.0, False,
                edge_refine="matting", guide_image=square_guide(),
            )


@unittest.skipUnless(HAS_GUIDED_FILTER, "cv2.ximgproc is not installed")
class GuidedFilterSmokeTests(unittest.TestCase):
    def test_tier_runs_on_a_synthetic_mask_and_image(self):
        refined, inverted = refine_mask(
            square_mask(), 0, 2.0, False,
            edge_refine="guided filter", guide_image=square_guide(),
        )
        self.assertEqual(tuple(refined.shape), (1, 32, 32))
        self.assertGreaterEqual(float(refined.min()), 0.0)
        self.assertLessEqual(float(refined.max()), 1.0)
        self.assertTrue(torch.allclose(refined + inverted, torch.ones_like(refined)))
        self.assertGreater(float(refined[0, 16, 16]), 0.5)
        self.assertLess(float(refined[0, 2, 2]), 0.5)

    def test_single_guide_frame_serves_a_mask_batch(self):
        refined, _inverted = refine_mask(
            square_mask(batch=2), 0, 0.0, False,
            edge_refine="guided filter", guide_image=square_guide(1),
        )
        self.assertEqual(tuple(refined.shape), (2, 32, 32))


@unittest.skipUnless(HAS_MATTING, "pymatting is not installed")
class MattingSmokeTests(unittest.TestCase):
    def test_tier_runs_on_a_synthetic_mask_and_image(self):
        refined, inverted = refine_mask(
            square_mask(), 0, 0.0, False,
            edge_refine="matting", guide_image=square_guide(),
        )
        self.assertEqual(tuple(refined.shape), (1, 32, 32))
        self.assertTrue(bool(torch.isfinite(refined).all()))
        self.assertGreaterEqual(float(refined.min()), 0.0)
        self.assertLessEqual(float(refined.max()), 1.0)
        self.assertTrue(torch.allclose(refined + inverted, torch.ones_like(refined)))
        self.assertGreater(float(refined[0, 16, 16]), 0.5)
        self.assertLess(float(refined[0, 2, 2]), 0.5)

    def test_degenerate_trimap_falls_back_to_the_binarized_mask(self):
        empty = torch.zeros((1, 32, 32), dtype=torch.float32)
        refined, _inverted = refine_mask(
            empty, 0, 0.0, False, edge_refine="matting", guide_image=square_guide()
        )
        self.assertEqual(float(refined.sum()), 0.0)




class SmoothPreservesSoftAlphaTests(unittest.TestCase):
    """smooth melts jaggies; it must not flatten a mask that is already soft."""

    def soft_matte(self) -> torch.Tensor:
        box = torch.zeros((1, 64, 64))
        box[:, 16:48, 16:48] = 1.0
        return blur_mask(box, 3.0).clamp(0.0, 1.0)

    def test_a_binary_mask_is_smoothed_exactly_as_before(self):
        # The delta form must be bit-identical on the input it was written
        # for, or this fix would have changed every existing result.
        jagged = torch.zeros((1, 64, 64))
        jagged[:, 16:48, 16:48] = 1.0
        for row in range(16, 48, 4):
            jagged[:, row, 46:50] = 1.0
        got = smooth_mask(jagged, 2)
        solid = (jagged >= 0.5).to(jagged.dtype)
        want = (blur_mask(solid, 2.0) >= 0.5).to(jagged.dtype)
        self.assertTrue(torch.equal(got, want))

    def test_a_soft_matte_keeps_its_soft_alpha(self):
        soft = self.soft_matte()
        levels_in = int(torch.unique(soft).numel())
        self.assertGreater(levels_in, 100)  # genuinely soft to begin with
        out = smooth_mask(soft, 1)
        self.assertGreater(int(torch.unique(out).numel()), 100)

    def test_the_interior_of_a_soft_matte_is_untouched(self):
        soft = self.soft_matte()
        out = smooth_mask(soft, 1)
        interior = (slice(None), slice(28, 36), slice(28, 36))
        self.assertTrue(torch.equal(out[interior], soft[interior]))

    def test_output_stays_in_range(self):
        out = smooth_mask(self.soft_matte(), 3)
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)


class MattingSeesTheFeatherTests(unittest.TestCase):
    """The blur widget has to reach the matting solve, not be thresholded out.

    The trimap used to be seeded from a hard 0.5 threshold, which discarded
    the feather blur_mask had just applied: dragging blur produced almost no
    change until it grew wide enough to break the trimap outright.
    """

    def setUp(self):
        try:
            import pymatting  # noqa: F401
        except ImportError:
            self.skipTest("pymatting is not installed in this interpreter")
        torch.manual_seed(0)
        self.mask = torch.zeros((1, 64, 64))
        self.mask[:, 16:48, 16:48] = 1.0
        self.guide = torch.rand((1, 64, 64, 3)) * 0.2
        self.guide[:, 16:48, 16:48] += 0.6

    def matted(self, blur: float) -> torch.Tensor:
        return refine_mask(
            self.mask, 0, blur, False, guide_image=self.guide, edge_refine="matting"
        )[0]

    def test_the_matte_changes_materially_with_the_feather(self):
        self.assertGreater(float((self.matted(8.0) - self.matted(0.0)).abs().max()), 0.25)

    def test_an_unfeathered_hard_mask_still_solves(self):
        out = self.matted(0.0)
        self.assertEqual(out.shape, self.mask.shape)
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)
        self.assertGreater(int(torch.unique(out).numel()), 2)

    def test_matting_keeps_the_subject_its_own_size(self):
        # A high lower threshold marked the blurred rim as background and the
        # matte came back at about two thirds of the subject.
        mask = torch.zeros((1, 256, 256))
        mask[:, 64:192, 64:192] = 1.0
        guide = torch.rand((1, 256, 256, 3)) * 0.2
        guide[:, 64:192, 64:192] += 0.6
        out = refine_mask(mask, 0, 0.0, False, guide_image=guide, edge_refine="matting")[0]
        self.assertGreater(float(out.sum() / mask.sum()), 0.9)

    def test_matting_still_solves_a_subject_smaller_than_its_blur(self):
        mask = torch.zeros((1, 256, 256))
        mask[:, 113:143, 113:143] = 1.0
        guide = torch.full((1, 256, 256, 3), 0.8)
        guide[:, 113:143, 113:143] = 0.1
        out = refine_mask(mask, 0, 0.0, False, guide_image=guide, edge_refine="matting")[0]
        self.assertGreater(int(torch.unique(out).numel()), 2)
        self.assertGreater(float(out.sum() / mask.sum()), 0.8)


class SeparableMorphologyTests(unittest.TestCase):
    """grow_shrink_mask runs as one separable pass; the result must stay
    bit-identical to the iterated 3x3 definition it replaced."""

    @staticmethod
    def iterated_reference(mask: torch.Tensor, pixels: int) -> torch.Tensor:
        from torch.nn import functional
        steps = abs(int(pixels))
        if steps == 0:
            return mask
        grown = mask.unsqueeze(1)
        for _ in range(steps):
            if pixels > 0:
                grown = functional.max_pool2d(grown, kernel_size=3, stride=1, padding=1)
            else:
                grown = -functional.max_pool2d(-grown, kernel_size=3, stride=1, padding=1)
        return grown.squeeze(1)

    def test_bit_identical_to_the_iterated_definition(self):
        torch.manual_seed(0)
        hard = torch.zeros((2, 40, 56))
        hard[:, 10:30, 14:44] = 1.0
        soft = (hard + 0.3 * torch.rand_like(hard)).clamp(0.0, 1.0)
        for mask in (hard, soft):
            for pixels in (1, 3, 8, -1, -3, -8):
                with self.subTest(pixels=pixels, soft=bool(mask is soft)):
                    self.assertTrue(
                        torch.equal(
                            grow_shrink_mask(mask, pixels),
                            self.iterated_reference(mask, pixels),
                        )
                    )

    def test_zero_is_still_the_same_object(self):
        mask = torch.rand((1, 8, 8))
        self.assertIs(grow_shrink_mask(mask, 0), mask)


class LongClipTests(unittest.TestCase):
    """A long clip goes a few frames at a time, for memory, and no pixel may change."""

    @staticmethod
    def clip() -> torch.Tensor:
        torch.manual_seed(0)
        return (torch.rand((mask_helpers.MASK_CHUNK * 2 + 3, 32, 24)) > 0.7).float()

    def test_a_long_clip_matches_the_whole_clip_at_once(self):
        clip = self.clip()
        for name, fn in (("grow", lambda m: grow_shrink_mask(m, 5)),
                         ("shrink", lambda m: grow_shrink_mask(m, -5)),
                         ("blur", lambda m: blur_mask(m, 2.5))):
            with self.subTest(name):
                with mock.patch.object(mask_helpers, "MASK_CHUNK", 10**6):
                    whole = fn(clip)
                self.assertTrue(torch.equal(fn(clip), whole))

    def test_no_step_sees_more_than_a_few_frames(self):
        seen = []
        real_conv, real_pool = mask_helpers.functional.conv2d, mask_helpers.functional.max_pool2d

        def conv(image, *args, **kwargs):
            seen.append(image.shape[0])
            return real_conv(image, *args, **kwargs)

        def pool(image, *args, **kwargs):
            seen.append(image.shape[0])
            return real_pool(image, *args, **kwargs)

        with mock.patch.object(mask_helpers.functional, "conv2d", conv), mock.patch.object(
            mask_helpers.functional, "max_pool2d", pool
        ):
            blur_mask(grow_shrink_mask(self.clip(), 5), 2.5)
        self.assertEqual(max(seen), mask_helpers.MASK_CHUNK)


class CleanupAndTimeTests(unittest.TestCase):
    """Remove specks, Close gaps, Grow in time and Smooth in time."""

    def test_specks_up_to_the_size_go_and_bigger_parts_stay(self):
        mask = torch.zeros(1, 100, 100)
        mask[0, 10:40, 10:40] = 1.0  # 900 px: 9 % of the picture
        mask[0, 70, 70] = 1.0  # one stray dot
        mask[0, 80:83, 80:83] = 1.0  # 9 px
        cleaned = mask_helpers.remove_specks(mask, 0.1)  # up to 10 px
        self.assertEqual(float(cleaned[0, 70, 70]), 0.0)
        self.assertEqual(float(cleaned[0, 81, 81]), 0.0)
        self.assertTrue(torch.equal(cleaned[0, 10:40, 10:40], mask[0, 10:40, 10:40]))
        self.assertTrue(torch.equal(mask_helpers.remove_specks(mask, 0.0), mask), "0 is off")
        self.assertEqual(float(mask_helpers.remove_specks(mask, 100.0).sum()), 0.0, "100 drops every island")

    def test_specks_keep_the_soft_edge_of_what_stays(self):
        mask = blur_mask(grow_shrink_mask(torch.zeros(1, 64, 64).index_fill_(1, torch.arange(20, 44), 1.0), 0), 3.0)
        self.assertTrue(torch.equal(mask_helpers.remove_specks(mask, 1.0), mask))

    def test_close_gaps_joins_two_parts_and_keeps_the_outline(self):
        mask = torch.zeros(1, 40, 60)
        mask[0, 10:30, 5:28] = 1.0
        mask[0, 10:30, 32:55] = 1.0  # a 4 px crack between them
        closed = mask_helpers.close_gaps(mask, 3)
        self.assertTrue(bool((closed[0, 10:30, 28:32] == 1.0).all()), "the crack is closed")
        self.assertTrue(torch.equal(closed[0, :10], mask[0, :10]), "nothing grows above")
        self.assertTrue(torch.equal(closed[0, 30:], mask[0, 30:]), "nothing grows below")
        self.assertTrue(torch.equal(mask_helpers.close_gaps(mask, 0), mask))

    def test_close_gaps_does_not_glue_a_part_to_the_frame_edge(self):
        mask = torch.zeros(1, 20, 20)
        mask[0, 2, 2] = 1.0
        self.assertTrue(torch.equal(mask_helpers.close_gaps(mask, 3), mask))

    def test_grow_in_time_takes_the_neighbouring_frames(self):
        clip = torch.zeros(5, 4, 4)
        clip[2, 1, 1] = 1.0
        grown = mask_helpers.grow_in_time(clip, 1)
        self.assertEqual(grown[:, 1, 1].tolist(), [0.0, 1.0, 1.0, 1.0, 0.0])
        self.assertTrue(torch.equal(mask_helpers.grow_in_time(clip, 0), clip))
        self.assertTrue(torch.equal(mask_helpers.grow_in_time(clip[:1], 3), clip[:1]), "one picture stays")

    def test_smooth_in_time_averages_the_frames_it_has(self):
        clip = torch.zeros(4, 2, 2)
        clip[0] = 1.0
        smoothed = mask_helpers.smooth_in_time(clip, 1)
        self.assertEqual([round(value, 4) for value in smoothed[:, 0, 0].tolist()], [0.5, 0.3333, 0.0, 0.0])

    def test_smooth_in_time_matches_a_plain_average_over_a_long_clip(self):
        clip = torch.rand(23, 3, 5, generator=torch.Generator().manual_seed(4))
        smoothed = mask_helpers.smooth_in_time(clip, 3)
        for index in range(23):
            plain = clip[max(0, index - 3):index + 4].mean(dim=0)
            self.assertTrue(torch.allclose(smoothed[index], plain, atol=1e-5), index)
        self.assertEqual(smoothed.dtype, clip.dtype)

    def test_the_node_runs_every_new_step(self):
        clip = torch.zeros(3, 32, 32)
        clip[:, 8:24, 8:24] = 1.0
        clip[1, 2, 2] = 1.0
        refined, _ = node_refine_mask.AusBossRefineMask().refine(
            clip, 0, 0.0, False, 0, 0.0, 1.0, "off", preview=False,
            remove_specks=0.1, close_gaps=2, grow_frames=1, smooth_frames=1,
        )
        self.assertEqual(float(refined[1, 2, 2]), 0.0)
        self.assertEqual(tuple(refined.shape), (3, 32, 32))


if __name__ == "__main__":
    unittest.main()
