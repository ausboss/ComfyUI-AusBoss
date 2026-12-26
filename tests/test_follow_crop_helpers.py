from __future__ import annotations

import math
from pathlib import Path
import sys
import unittest

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes._follow_crop_helpers import (  # noqa: E402
    TONE_WARN,
    FollowTrack,
    _grow_round,
    crop_masks,
    cut_crop,
    hide_area,
    join_masks,
    lay_back,
    mask_boxes,
    paste_back,
    plan_track,
)


def _soft(values: torch.Tensor, sigma: float) -> torch.Tensor:
    radius = int(math.ceil(sigma * 3))
    coords = torch.arange(-radius, radius + 1, dtype=torch.float32)
    kernel = torch.exp(-(coords**2) / (2 * sigma**2))
    kernel = kernel / kernel.sum()
    values = torch.nn.functional.pad(values[None, None], (radius, radius, radius, radius), mode="reflect")
    values = torch.nn.functional.conv2d(values, kernel.view(1, 1, 1, -1))
    return torch.nn.functional.conv2d(values, kernel.view(1, 1, -1, 1))[0, 0]


def make_clip(frames=48, height=96, width=128, radius=10, start=(30.0, 40.0), end=(90.0, 60.0), missing=range(20, 24)):
    """A soft textured picture sliding 1 px a frame, and a disc mask moving from start to end (x, y)."""
    generator = torch.Generator().manual_seed(7)
    wide = width + frames
    texture = torch.stack([_soft(torch.rand((height, wide), generator=generator), 1.5) for _ in range(3)], dim=-1)
    texture = (texture - texture.min()) / (texture.max() - texture.min())
    ramp = torch.linspace(0.0, 1.0, wide).view(1, wide, 1)
    picture = (0.7 * texture + 0.3 * ramp).clamp(0.0, 1.0)
    images = torch.stack([picture[:, index : index + width] for index in range(frames)])
    ys = torch.arange(height, dtype=torch.float32).view(height, 1)
    xs = torch.arange(width, dtype=torch.float32).view(1, width)
    mask = torch.zeros((frames, height, width), dtype=torch.float32)
    gone = set(missing)
    for index in range(frames):
        if index in gone:
            continue
        along = index / max(1, frames - 1)
        cx = start[0] + (end[0] - start[0]) * along
        cy = start[1] + (end[1] - start[1]) * along
        mask[index] = (((xs - cx) ** 2 + (ys - cy) ** 2) <= radius**2).float()
    return images, mask


def psnr(a: torch.Tensor, b: torch.Tensor) -> float:
    return 10 * math.log10(1.0 / max(1e-12, float(((a - b) ** 2).mean())))


class JoinMasksTests(unittest.TestCase):
    def test_join_takes_both_passes_and_fills_short_holes(self):
        forward = torch.zeros(20, 32, 32)
        forward[0:10, 8:20, 8:20] = 1.0
        real = torch.zeros(20, 32, 32)
        real[12:20, 8:20, 8:20] = 1.0
        joined = join_masks(forward, real.flip(0))
        self.assertTrue(all(bool(joined[i].any()) for i in range(20)))
        self.assertTrue(torch.equal(joined[10], joined[9]))

    def test_join_leaves_a_long_hole_open(self):
        forward = torch.zeros(20, 32, 32)
        forward[0:8, 8:20, 8:20] = 1.0
        forward[12:20, 8:20, 8:20] = 1.0
        self.assertFalse(bool(join_masks(forward)[8:12].any()))

    def test_join_drops_a_mask_much_smaller_than_usual(self):
        forward = torch.zeros(10, 32, 32)
        forward[:, 8:20, 8:20] = 1.0
        forward[5] = 0.0
        forward[5, 2:5, 2:5] = 1.0
        joined = join_masks(forward)
        self.assertFalse(bool(joined[5, 2:5, 2:5].any()))

    def test_join_keeps_something_that_slowly_gets_smaller(self):
        forward = torch.zeros(120, 64, 64)
        for index in range(120):  # A face walking away over 5 s: 48 px wide down to 12 px, a sixteenth of the area.
            half = round(24 - 18 * index / 119)
            forward[index, 32 - half : 32 + half, 32 - half : 32 + half] = 1.0
        joined = join_masks(forward)
        self.assertTrue(all(bool(joined[i].any()) for i in range(120)))

    def test_join_drops_scattered_pieces_that_together_look_big_enough(self):
        forward = torch.zeros(60, 64, 64)
        forward[:, 20:44, 20:44] = 1.0  # 576 px
        forward[30:34] = 0.0
        for y, x in ((2, 2), (2, 40), (40, 2), (50, 50)):  # four pieces of 100 px: 400 together, none a face
            forward[30:34, y : y + 10, x : x + 10] = 1.0
        joined = join_masks(forward)
        self.assertFalse(bool(joined[30:34].any()))
        self.assertTrue(bool(joined[29].any()) and bool(joined[34].any()))

    def test_join_refuses_passes_of_different_length(self):
        with self.assertRaisesRegex(ValueError, "10.*12"):
            join_masks(torch.zeros(10, 8, 8), torch.zeros(12, 8, 8))


class TrackTests(unittest.TestCase):
    def test_box_of_a_disc(self):
        _, mask = make_clip(frames=4, start=(50.0, 40.0), end=(50.0, 40.0), missing=())
        boxes, seen = mask_boxes(mask)
        self.assertTrue(bool(seen.all()))
        self.assertLess(abs(float(boxes[0, 0]) - 50.0), 0.5)
        self.assertLess(abs(float(boxes[0, 1]) - 40.0), 0.5)
        self.assertTrue(19 <= float(boxes[0, 2]) <= 21)

    def test_specks_do_not_move_the_box(self):
        _, mask = make_clip(frames=4, start=(50.0, 40.0), end=(50.0, 40.0), missing=())
        clean, _ = mask_boxes(mask)
        mask[:, 2:5, 120:123] = 1.0
        dirty, _ = mask_boxes(mask)
        self.assertTrue(torch.allclose(clean, dirty))

    def test_missing_frames_are_bridged(self):
        _, mask = make_clip()
        boxes, seen = mask_boxes(mask)
        self.assertFalse(bool(seen[20:24].any()))
        self.assertTrue(float(boxes[19, 0]) < float(boxes[21, 0]) < float(boxes[24, 0]))

    def test_empty_mask_gives_a_centred_box_and_nothing_found(self):
        boxes, seen = mask_boxes(torch.zeros(5, 30, 60))
        self.assertFalse(bool(seen.any()))
        self.assertEqual(boxes[0].tolist(), [30.0, 15.0, 10.0, 10.0])

    def test_square_size_and_steady_centre(self):
        _, mask = make_clip()
        track = plan_track(mask, size=64)
        boxes, _ = mask_boxes(mask)
        big = boxes[:, 2:].amax(1)
        # About 2.2 times the mask; the size is smoothed over time, so a frame can sit a little under.
        self.assertTrue(bool((track.sides >= big * 2.2 * 0.95).all()))
        self.assertTrue(bool((track.sides <= big.max() * 2.2 + 1e-3).all()))
        slack = (track.sides - big) / 2
        self.assertTrue(bool(((track.centers - boxes[:, :2]).abs() <= slack[:, None] * 0.6 + 1e-3).all()))
        self.assertEqual(track.size, 64)
        self.assertEqual(int(track.seen.sum()), 44)

    def test_a_hand_over_the_face_does_not_shrink_the_square(self):
        _, mask = make_clip(start=(60.0, 48.0), end=(60.0, 48.0), missing=())
        before = plan_track(mask, size=64).sides[30].item()
        mask[28:33, 48:, :] = 0.0
        self.assertGreaterEqual(plan_track(mask, size=64).sides[30].item(), before - 1e-3)

    def test_a_tiny_face_is_not_blown_up_more_than_six_times(self):
        _, mask = make_clip(radius=3, missing=())
        # 768 / 6 = 128 px, but the test clip is 96 px tall and the square never leaves the picture.
        self.assertTrue(bool((plan_track(mask, size=768).sides >= min(768 / 6, 96) - 1e-3).all()))

    def test_a_square_taller_than_the_picture_stays_on_the_thing(self):
        # Long hair down the whole frame: the square is taller than the picture, so it cannot be pushed inside.
        # It stays centred on the thing up and down, and is still pushed inside left to right where it fits.
        mask = torch.zeros(12, 96, 400); mask[:, 2:94, 4:32] = 1.0
        track = plan_track(mask, size=64, room=2.6)
        self.assertTrue(bool((track.sides > 96).all()))
        self.assertTrue(bool(((track.centers[:, 1] - 48).abs() < 2).all()))
        self.assertTrue(bool((track.centers[:, 0] - track.sides / 2 >= -1e-3).all()))


class CropTests(unittest.TestCase):
    def test_crop_then_lay_back_is_the_clip(self):
        images, mask = make_clip(missing=())
        track = plan_track(mask, size=64)
        crop = cut_crop(images, track)
        self.assertEqual(tuple(crop.shape), (48, 64, 64, 3))
        for index in (0, 17, 47):
            patch, (top, left, bottom, right) = lay_back(crop[index], track, index, 96, 128)
            inside = mask[index, top:bottom, left:right] > 0.5
            self.assertGreaterEqual(psnr(patch[inside], images[index, top:bottom, left:right][inside]), 40.0)

    def test_a_thing_in_the_corner_gets_a_square_inside_the_picture(self):
        # A square past the edge used to be filled with a mirror of the clip: a second, unhidden copy of the
        # face that the model then drew again. The square is pushed back in, so nothing has to be made up.
        images, mask = make_clip(start=(6.0, 6.0), end=(6.0, 6.0), missing=())
        track = plan_track(mask, size=64)
        half = track.sides / 2
        self.assertTrue(bool((track.centers[:, 0] - half >= -1e-3).all() and (track.centers[:, 1] - half >= -1e-3).all()))
        self.assertTrue(bool((track.centers[:, 0] + half <= 128 + 1e-3).all() and (track.centers[:, 1] + half <= 96 + 1e-3).all()))
        crop = cut_crop(images, track)
        self.assertTrue(bool(torch.isfinite(crop).all()))
        patch, (top, left, bottom, right) = lay_back(crop[0], track, 0, 96, 128)
        self.assertEqual((top, left), (0, 0))
        self.assertEqual(tuple(patch.shape[:2]), (bottom - top, right - left))
        self.assertTrue(bool(crop_masks(torch.ones_like(mask), track)[0].all()))  # every crop pixel is the clip's own
        self.assertTrue(bool((crop_masks(mask, track)[0] > 0.5).any()))  # and the thing is still in it

    def test_the_square_lands_on_the_pixels_it_was_cut_from(self):
        track = FollowTrack(
            size=64,
            sides=torch.tensor([46.2]),
            centers=torch.tensor([[50.0, 40.0]]),
            faces=torch.tensor([21.0]),
            seen=torch.tensor([True]),
            boxes=torch.tensor([[50.0, 40.0, 21.0, 21.0]]),
            steadiness=0,
        )
        patch, rect = lay_back(torch.zeros(64, 64, 3), track, 0, 96, 128)
        # The square covers clip positions 26.4 to 72.6 across and 16.4 to 62.6 down.
        self.assertEqual(rect, (17, 27, 63, 73))
        self.assertEqual(tuple(patch.shape), (46, 46, 3))

    def test_a_thin_mask_survives_a_shrinking_square(self):
        mask = torch.zeros(4, 400, 400)
        mask[:, 100:300, 100:300] = 1.0
        track = plan_track(mask, size=64, room=1.6)
        self.assertGreater(float(track.sides.min()) / 64, 3.0)
        line = torch.zeros_like(mask)
        line[:, 80:320, 199:201] = 1.0  # 2 px wide where one crop pixel spans 5
        columns = crop_masks(line, track)[0].amax(1)
        self.assertGreaterEqual(int(columns.sum()), 40)

    def test_crop_mask_lines_up_with_the_crop(self):
        _, mask = make_clip(missing=())
        track = plan_track(mask, size=64)
        centre = crop_masks(mask, track)[5].nonzero().float().mean(0)
        self.assertLess(float((centre - 31.5).abs().max()), 1.5)

    def test_a_shrunk_square_still_lines_up(self):
        images, mask = make_clip(radius=24, start=(60.0, 48.0), end=(66.0, 48.0), missing=())
        track = plan_track(mask, size=64, room=1.6)
        self.assertGreater(float(track.sides.min()), 64 * 1.15)
        crop = cut_crop(images, track)
        patch, (top, left, bottom, right) = lay_back(crop[10], track, 10, 96, 128)
        soft = _soft(images[10, :, :, 0], 1.0)[top:bottom, left:right]
        self.assertGreaterEqual(psnr(patch[..., 0], soft), 30.0)


class GrowTests(unittest.TestCase):
    def test_a_large_round_growth_is_a_disc(self):
        mask = torch.zeros(400, 400)
        mask[200, 200] = 1.0
        grown = _grow_round(mask, 90)
        ys, xs = torch.meshgrid(torch.arange(400.0), torch.arange(400.0), indexing="ij")
        far = ((xs - 200) ** 2 + (ys - 200) ** 2).sqrt()
        self.assertTrue(bool(grown[far <= 86].all()))  # within a few pixels of a true 90 px disc
        self.assertFalse(bool(grown[far >= 98].any()))


class HideTests(unittest.TestCase):
    def _hidden(self, outline):
        images, mask = make_clip(missing=())
        track = plan_track(mask, size=64)
        crop = cut_crop(images, track)
        return crop, hide_area(crop, crop_masks(mask, track), track, outline)

    def test_the_area_is_blurred_away_and_the_rest_is_untouched(self):
        crop, (hidden, redraw, keep) = self._hidden(0.0)
        inside = redraw[5] > 0.5
        self.assertLess(float(hidden[5][inside].std()), 0.5 * float(crop[5][inside].std()) + 1e-6)
        self.assertTrue(torch.equal(hidden[5, 0, 0], crop[5, 0, 0]))
        self.assertEqual(tuple(keep.shape), (1, 64, 64))
        self.assertEqual(float(keep[0, 0, 0]), 1.0)
        self.assertEqual(float(keep[0, 32, 32]), 0.0)
        self.assertFalse(bool((keep[0] > 0.5)[redraw.amax(0) > 0.5].any()))

    def test_outline_reaches_further(self):
        _, (_, plain, _) = self._hidden(0.0)
        _, (_, wide, _) = self._hidden(30.0)
        self.assertGreater(float(wide[5].sum()), float(plain[5].sum()) * 1.2)


class PasteTests(unittest.TestCase):
    def _setup(self, **clip):
        images, mask = make_clip(**clip)
        track = plan_track(mask, size=64)
        return images, mask, track, cut_crop(images, track)

    def test_an_untouched_crop_pastes_back_as_the_clip(self):
        images, mask, track, crop = self._setup()
        out, alpha, report = paste_back(images, crop, mask, track, grow=34.0)
        self.assertGreaterEqual(psnr(out[alpha > 0.5], images[alpha > 0.5]), 40.0)
        self.assertTrue(torch.equal(out[alpha == 0], images[alpha == 0]))
        self.assertTrue(torch.equal(out[20:24], images[20:24]))
        self.assertEqual(report["unseen"], 4)
        self.assertEqual(report["pasted"], 44)
        self.assertFalse(report["tone_warning"])

    def test_a_tight_square_ends_in_a_soft_edge(self):
        images, mask = make_clip(radius=20, start=(60.0, 48.0), end=(66.0, 48.0), missing=())
        track = plan_track(mask, size=64, room=1.2)
        crop = cut_crop(images, track)
        out, alpha, _ = paste_back(images, 1.0 - crop, mask, track, grow=34.0)
        _, (top, left, bottom, right) = lay_back(crop[5], track, 5, 96, 128)
        self.assertGreater(float(alpha[5].max()), 0.9)
        self.assertEqual(float(alpha[5, top, left:right].max()), 0.0)
        self.assertEqual(float(alpha[5, bottom - 1, left:right].max()), 0.0)
        self.assertEqual(float(alpha[5, top:bottom, left].max()), 0.0)
        self.assertLess(float((alpha[5, top + 1 : bottom, left:right] - alpha[5, top : bottom - 1, left:right]).abs().max()), 0.5)

    def test_never_over_the_leave_alone_mask(self):
        images, mask, track, crop = self._setup(missing=())
        hair = torch.zeros_like(mask)
        hair[:, :45, :] = 1.0
        out, alpha, _ = paste_back(images, 1.0 - crop, mask, track, grow=34.0, leave_alone=hair)
        # The soft edge reaches a few pixels in (rows 41 to 44) at under half strength; past it nothing is pasted.
        self.assertEqual(float(alpha[:, :41].max()), 0.0)
        self.assertTrue(torch.equal(out[:, :41], images[:, :41]))
        self.assertLessEqual(float(alpha[hair > 0.5].max()), 0.55)
        self.assertGreater(float(alpha.max()), 0.9)

    def test_fewer_and_wrong_sized_redrawn_frames(self):
        images, mask, track, crop = self._setup(missing=())
        small = torch.nn.functional.interpolate(crop[:40].movedim(-1, 1), size=(48, 48), mode="bilinear").movedim(1, -1)
        out, alpha, report = paste_back(images, small, mask, track, grow=10.0)
        self.assertTrue(torch.equal(out[40:], images[40:]))
        self.assertEqual(report["left"], 8)
        self.assertEqual(report["pasted"], 40)
        self.assertGreater(float(alpha[:40].amax()), 0.9)
        self.assertGreaterEqual(psnr(out[:40][alpha[:40] > 0.5], images[:40][alpha[:40] > 0.5]), 30.0)

    def test_more_redrawn_frames_than_the_clip(self):
        images, mask, track, crop = self._setup(missing=())
        out, _, report = paste_back(images, torch.cat([crop, crop[:5]]), mask, track, grow=10.0)
        self.assertEqual(tuple(out.shape), tuple(images.shape))
        self.assertEqual(report["pasted"], 48)

    def test_tone_match_and_the_warning(self):
        images, mask, track, crop = self._setup(missing=())
        dark = crop * 0.45
        out, alpha, report = paste_back(images, dark, mask, track, grow=10.0)
        inside = alpha > 0.5
        self.assertLess(abs(float(out[inside].mean()) - float(images[inside].mean())), 2 / 255)
        self.assertTrue(report["tone_warning"])
        self.assertGreater(report["tone_gap"], TONE_WARN)
        plain, _, off = paste_back(images, dark, mask, track, grow=10.0, tone_match=False)
        self.assertLess(float(plain[inside].mean()), float(images[inside].mean()) - 0.1)
        self.assertTrue(off["tone_warning"])

    def test_a_fast_move_smears_the_new_face(self):
        images, mask, _, _ = self._setup(missing=())
        sharp_track = plan_track(mask, size=64)
        crop = cut_crop(images, sharp_track)
        images = images.clone()
        kernel = torch.ones(1, 1, 1, 9) / 9
        for index in (30, 31, 32):
            planes = images[index].movedim(-1, 0)[:, None]
            images[index] = torch.nn.functional.conv2d(planes, kernel, padding=(0, 4))[:, 0].movedim(0, -1)
        jump = mask.clone()
        jump[30:33] = torch.roll(mask[30:33], shifts=8, dims=2)
        track = plan_track(jump, size=64)
        _, _, report = paste_back(images, crop, jump, track, grow=10.0)
        self.assertGreaterEqual(report["smeared"], 1)
        _, _, off = paste_back(images, crop, jump, track, grow=10.0, motion_smear=False)
        self.assertEqual(off["smeared"], 0)

    def test_a_fourth_channel_is_kept(self):
        images, mask, track, crop = self._setup(missing=())
        rgba = torch.cat([images, torch.full_like(images[..., :1], 0.25)], dim=-1)
        out, _, _ = paste_back(rgba, 1.0 - crop, mask, track, grow=10.0)
        self.assertEqual(out.shape[-1], 4)
        self.assertTrue(torch.equal(out[..., 3], rgba[..., 3]))


if __name__ == "__main__":
    unittest.main()
