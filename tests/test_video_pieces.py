"""Offline tests for Video Pieces (no ComfyUI needed)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes._interpolate_helpers import cut_thumbnails  # noqa: E402
from nodes._video_pieces_helpers import longest_shot, plan_pieces, shot_changes, shot_starts  # noqa: E402
from nodes.node_video_pieces import AusBossVideoPieces  # noqa: E402


def picture(seed, height=48, width=64):
    """A still, busy picture: smooth blobs, so a small move of it still matches itself."""
    generator = torch.Generator().manual_seed(seed)
    coarse = torch.rand((1, 3, height // 8, width // 8), generator=generator)
    return torch.nn.functional.interpolate(coarse, size=(height, width), mode="bilinear").permute(0, 2, 3, 1)[0]


def shot(seed, frames):
    """One shot: the same picture panning slowly right, a pixel a frame."""
    still = picture(seed, 48, 96)
    return torch.stack([still[:, k:k + 64] for k in range(frames)])


def covers_once(plan, count):
    """Each frame of the clip is a new frame of exactly one piece."""
    new = []
    for start, frames, shared in plan:
        new += range(start + shared, start + frames)
    return new == list(range(count))


def two_shots(count=60, cut_after=29):
    """A clip of flat grey frames that turns to a still, busy picture after `cut_after`: one hard cut."""
    generator = torch.Generator().manual_seed(7)
    first = torch.full((cut_after + 1, 32, 48, 3), 0.3)
    second = torch.rand((1, 32, 48, 3), generator=generator).repeat(count - cut_after - 1, 1, 1, 1)
    return torch.cat([first, second])


class PlanTests(unittest.TestCase):
    def test_no_cuts_is_the_fixed_plan(self):
        # The long swap's old loop: a piece of 192 every 153 frames while the start is under count - 39.
        for count in (1, 39, 40, 192, 193, 200, 264, 576, 1000):
            plan = plan_pieces(count, 192, 39)
            old = list(range(0, max(1, count - 39), 153))
            self.assertEqual([start for start, _, _ in plan], old, count)
            self.assertTrue(covers_once(plan, count), count)

    def test_a_piece_never_crosses_a_cut(self):
        starts = shot_starts([481], 576)
        plan = plan_pieces(576, 192, 39, starts)
        self.assertEqual(plan, [(0, 192, 0), (153, 192, 39), (306, 176, 39), (482, 94, 0)])
        for start, frames, _ in plan:
            self.assertFalse(any(start < cut < start + frames for cut in starts if cut), (start, frames))
        self.assertTrue(covers_once(plan, 576))

    def test_one_piece_per_short_shot(self):
        plan = plan_pieces(264, 192, 39, shot_starts([67, 117, 185, 228], 264))
        self.assertEqual(plan, [(0, 68, 0), (68, 50, 0), (118, 68, 0), (186, 43, 0), (229, 35, 0)])
        self.assertTrue(covers_once(plan, 264))

    def test_every_piece_brings_a_new_frame(self):
        for count in (2, 50, 191, 192, 193, 230, 500):
            for cuts in ([], [0], [count // 2], [count - 2], list(range(0, count - 1, 7))):
                plan = plan_pieces(count, 64, 63, shot_starts(cuts, count))
                self.assertTrue(all(frames > shared for _, frames, shared in plan), (count, cuts))
                self.assertTrue(covers_once(plan, count), (count, cuts))

    def test_shared_frames_stay_below_a_piece(self):
        plan = plan_pieces(100, 10, 50)
        self.assertTrue(all(shared <= 9 for _, _, shared in plan))
        self.assertTrue(covers_once(plan, 100))

    def test_the_longest_shot_is_the_first_of_the_longest(self):
        self.assertEqual(longest_shot(100, [0, 10, 40, 70]), (10, 30))
        self.assertEqual(longest_shot(50, [0]), (0, 50))
        self.assertEqual(longest_shot(0, [0]), (0, 0))

    def test_the_longest_shot_stops_at_one_piece(self):
        self.assertEqual(longest_shot(500, [0], 192), (0, 192))
        self.assertEqual(longest_shot(576, [0, 46, 75, 123, 150, 208], 192), (208, 192))
        self.assertEqual(longest_shot(100, [0, 10, 40, 70], 20), (10, 20))

    def test_shot_starts_ignore_cuts_off_the_clip(self):
        self.assertEqual(shot_starts([-1, 5, 9, 99], 10), [0, 6])


class ShotChangeTests(unittest.TestCase):
    def test_a_new_shot_is_a_shot_change(self):
        clip = torch.cat([shot(1, 20), shot(2, 20)])
        self.assertEqual(shot_changes(cut_thumbnails(clip), [19]), [19])

    def test_a_flash_is_not(self):
        first = shot(1, 24)
        clip = torch.cat([first[:12], torch.ones(2, 48, 64, 3), first[14:]])
        self.assertEqual(shot_changes(cut_thumbnails(clip), [11, 13]), [])

    def test_a_dip_in_exposure_is_not(self):
        clip = shot(1, 24).clone()
        clip[12:14] *= 0.35
        self.assertEqual(shot_changes(cut_thumbnails(clip), [11, 13]), [])

    def test_a_fast_move_inside_a_shot_is_not(self):
        # Every frame jumps far (more than the finder's search reach): one jump that looked like a cut does not
        # stand out from the shot's own movement.
        still = picture(3, 48, 64 + 8 * 30)
        clip = torch.stack([still[:, 8 * k:8 * k + 64] for k in range(30)])
        self.assertEqual(shot_changes(cut_thumbnails(clip), [14]), [])

    def test_a_burst_of_cuts_is_one_kept_at_its_first(self):
        clip = torch.cat([shot(1, 20), torch.ones(2, 48, 64, 3), shot(2, 20)])
        self.assertEqual(shot_changes(cut_thumbnails(clip), [19, 21]), [19])


class NodeTests(unittest.TestCase):
    def setUp(self):
        self.node = AusBossVideoPieces()

    def run_node(self, clip, size, shared, split=True, piece=None, settings=None):
        return self.node.plan(size, shared, split, 0.35, images=clip, clip_settings=settings, piece=piece)

    def test_finds_the_cut_and_starts_a_piece_there(self):
        clip = two_shots()
        pieces, start, frames, shared, continues = self.run_node(clip, 24, 6)[:5]
        self.assertEqual((start, frames, shared, continues), (0, 24, 0, False))
        plan = [self.run_node(clip, 24, 6, piece=i)[1:4] for i in range(pieces)]
        self.assertIn((30, 24, 0), plan)
        self.assertTrue(covers_once(plan, 60))
        self.assertTrue(self.run_node(clip, 24, 6, piece=1)[4])

    def test_the_longest_shot_says_where_to_find_your_person(self):
        clip = two_shots(60, 19)  # 20 grey frames, a cut, 40 frames of a picture
        self.assertEqual(self.run_node(clip, 24, 6)[5:], (20, 24))  # its first piece
        self.assertEqual(self.run_node(clip, 100, 6, piece=1)[5:], (20, 40))  # the same for every piece

    def test_one_shot_is_the_first_piece(self):
        self.assertEqual(self.run_node(torch.zeros(10, 8, 8, 3), 192, 39)[5:], (0, 10))
        self.assertEqual(self.run_node(two_shots(60, 19), 24, 6, split=False)[5:], (0, 24))

    def test_off_ignores_the_cut(self):
        clip = two_shots()
        pieces = self.run_node(clip, 24, 6, split=False)[0]
        plan = [self.run_node(clip, 24, 6, split=False, piece=i)[1:4] for i in range(pieces)]
        self.assertEqual(plan, plan_pieces(60, 24, 6))

    def test_a_piece_past_the_end_says_how_many_there_are(self):
        with self.assertRaisesRegex(ValueError, "makes 1 pieces"):
            self.run_node(torch.zeros(10, 8, 8, 3), 192, 39, piece=1)

    def test_no_clip_names_both_ways_to_wire_one(self):
        with self.assertRaisesRegex(ValueError, "images, or the loader's clip_settings"):
            self.run_node(None, 192, 39)

    def test_a_new_clip_is_read_again(self):
        first = two_shots(60, 29)
        second = two_shots(60, 39)
        self.assertIn((30, 24, 0), [self.run_node(first, 24, 6, piece=i)[1:4] for i in range(4)])
        count = self.run_node(second, 24, 6)[0]
        self.assertIn((40, 20, 0), [self.run_node(second, 24, 6, piece=i)[1:4] for i in range(count)])

    def test_clip_settings_read_the_clip_once_for_every_piece(self):
        from nodes import node_video_pieces as module

        reads = []
        clip = two_shots()

        def fake_frames(settings):
            reads.append(dict(settings))
            return clip

        settings = {"video": "a.mp4", "source_mode": "input folder", "local_path": "", "start_seconds": 0.0,
                    "end_seconds": 0.0, "every_nth": 1, "force_rate": 24.0}
        saved = (module.clip_frames, module._clip_key)
        module.clip_frames = fake_frames
        module._clip_key = lambda images, got, threshold: ("clip", got["video"], threshold)
        try:
            pieces = self.run_node(None, 24, 6, settings=settings)[0]
            plan = [self.run_node(None, 24, 6, piece=i, settings=settings)[1:4] for i in range(pieces)]
        finally:
            module.clip_frames, module._clip_key = saved
        self.assertIn((30, 24, 0), plan)
        self.assertEqual(len(reads), 1)


if __name__ == "__main__":
    unittest.main()
