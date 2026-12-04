"""Offline tests for Video ControlNet (stubbed ComfyUI, no model)."""

from __future__ import annotations

import contextlib
import io
import sys
import types
import unittest
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]


class FakeLayout:
    """Text rows, then sound rows, then the video: 3 latent steps of 2 rows each."""

    def __init__(self):
        self.signature = (2, 3, 1, 2, 2)
        self.segments = [(0, 2, "text"), (2, 4, "audio"), (4, 10, "video")]
        self.seq_len = 10
        self.audio_pos = torch.tensor([2, 3])


class FakeControl:
    def step(self, index, stream, *rest, **kwargs):
        return stream, torch.ones(10, 4)


class FakeModelPatch:
    model = FakeControl()


class FakeCorePatch:
    """The shape of ComfyUI's patch: after a block it adds skip * strength."""

    def __init__(self, model_patch, vae, control_video, mask, source_video, strength, sigma_start, sigma_end):
        self.model_patch = model_patch
        self.mask, self.source_video = mask, source_video
        self.strength = strength
        self.active = True
        self.registered = None

    def after_block(self, block_index, args, out):
        _stream, skip = self.model_patch.model.step(0, None)
        skip[args["layout"].audio_pos] = 0
        out["img"].add_(skip, alpha=self.strength)
        return out

    def cleanup(self):
        pass

    def register(self, model):
        model.patches.append(self)


h3_mod = types.ModuleType("comfy_extras.nodes_minimax_h3")
h3_mod.MiniMaxH3FunControlPatch = FakeCorePatch
sys.modules.setdefault("comfy_extras", types.ModuleType("comfy_extras"))
sys.modules["comfy_extras.nodes_minimax_h3"] = h3_mod

from nodes._video_controlnet_helpers import (  # noqa: E402
    ask_frames,
    end_percent,
    face_shape,
    face_square,
    face_track,
    fill_boxes,
    fill_pose_frames,
    follow_one,
    grow_box,
    level_strength,
    match_box,
    pick_start,
    pose_frame_indices,
    framing_phrase,
    pose_phrase,
    read_box,
    read_number,
    read_words,
    read_yes,
    someone_else,
    step_places,
    step_weights,
)
from nodes import node_video_controlnet as vc  # noqa: E402


class FakeSampling:
    def percent_to_sigma(self, percent):
        return 1.0 - percent


class FakeModel:
    def __init__(self):
        self.patches = []

    def clone(self):
        return FakeModel()

    def get_model_object(self, name):
        return FakeSampling()


class Helpers(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(level_strength("normal"), 1.0)
        self.assertEqual(level_strength("custom", 0.42), 0.42)
        with self.assertRaises(ValueError):
            level_strength("loud")

    def test_places_run_first_to_last_frame(self):
        places = step_places(10)  # 17 frames per 5 steps: 34 frames, 0 to 33
        self.assertEqual(places[0], 0.0)
        self.assertAlmostEqual(places[1], 2.5 / 33)
        self.assertTrue(all(a < b for a, b in zip(places, places[1:])))
        self.assertLess(places[-1], 1.0)

    def test_flat_graph_is_none(self):
        self.assertIsNone(step_weights("[[0, 1], [1, 1]]", 10))
        self.assertIsNone(step_weights("", 10))

    def test_fade_out_falls(self):
        weights = step_weights("[[0, 1], [1, 0]]", 10)
        self.assertEqual(len(weights), 10)
        self.assertAlmostEqual(weights[0], 1.0)
        self.assertTrue(all(a >= b for a, b in zip(weights, weights[1:])))

    def test_guide_steps(self):
        self.assertEqual(end_percent(40), 0.4)
        self.assertEqual(end_percent(100), 1.0)


def _pose(x, y, score=0.9, people=1):
    person = {"pose_keypoints_2d": [x, y, score, x + 10, y, score], "face_keypoints_2d": []}
    return {"canvas_width": 64, "canvas_height": 64, "people": [dict(person) for _ in range(people)]}


class PoseEvery(unittest.TestCase):
    def test_indices_take_every_nth_and_the_last(self):
        self.assertEqual(pose_frame_indices(10, 1), list(range(10)))
        self.assertEqual(pose_frame_indices(10, 3), [0, 3, 6, 9])
        self.assertEqual(pose_frame_indices(10, 4), [0, 4, 8, 9])
        self.assertEqual(pose_frame_indices(1, 2), [0])
        self.assertEqual(pose_frame_indices(0, 2), [])

    def test_every_frame_is_unchanged(self):
        found = [_pose(i, i) for i in range(4)]
        self.assertEqual(fill_pose_frames(found, [0, 1, 2, 3], 4), found)

    def test_points_move_in_a_line_between_found_frames(self):
        out = fill_pose_frames([_pose(0, 0), _pose(30, 60)], [0, 3], 4)
        self.assertEqual(len(out), 4)
        self.assertEqual(out[0]["people"][0]["pose_keypoints_2d"][:3], [0, 0, 0.9])
        self.assertEqual(out[1]["people"][0]["pose_keypoints_2d"][:2], [10, 20])
        self.assertEqual(out[2]["people"][0]["pose_keypoints_2d"][:2], [20, 40])
        self.assertEqual(out[3]["people"][0]["pose_keypoints_2d"][:2], [30, 60])
        self.assertEqual(out[1]["canvas_width"], 64)

    def test_a_point_missing_at_one_end_holds_the_nearer_frame(self):
        gone = _pose(30, 60)
        gone["people"][0]["pose_keypoints_2d"][:3] = [-1, -1, 0.0]
        out = fill_pose_frames([_pose(0, 0), gone], [0, 3], 4)
        self.assertEqual(out[1]["people"][0]["pose_keypoints_2d"][:3], [0, 0, 0.9])
        self.assertEqual(out[2]["people"][0]["pose_keypoints_2d"][:3], [-1, -1, 0.0])
        self.assertEqual(out[1]["people"][0]["pose_keypoints_2d"][3:5], [20, 20])  # the other point still moves

    def test_a_different_head_count_holds_the_nearer_frame(self):
        out = fill_pose_frames([_pose(0, 0), _pose(30, 60, people=2)], [0, 3], 4)
        self.assertEqual(len(out[1]["people"]), 1)
        self.assertEqual(len(out[2]["people"]), 2)

    def test_pose_guide_finds_poses_on_picked_frames_only(self):
        seen = {}

        class Result:
            def __init__(self, value):
                self.result = (value,)

        class Extract:
            @staticmethod
            def execute(model, vae, image, batch_size):
                seen["found_on"] = image.shape[0]
                return Result([_pose(i, i) for i in range(image.shape[0])])

        class Draw:
            @staticmethod
            def execute(keypoints, **kwargs):
                seen["drawn"] = len(keypoints)
                return Result(torch.zeros(len(keypoints), 8, 8, 3))

        nodes = {"SDPoseKeypointExtractor": Extract, "SDPoseDrawKeypoints": Draw}
        old_core, old_model = vc._core_node, vc._pose_model
        vc._core_node = lambda key, method="execute": nodes.get(key)
        vc._pose_model = lambda name: (None, None)
        try:
            guide, followed, _, _ = vc._pose_guide(torch.rand(5, 8, 8, 3), "pose.safetensors", False, True, every=2)
        finally:
            vc._core_node, vc._pose_model = old_core, old_model
        self.assertEqual(seen, {"found_on": 3, "drawn": 5})
        self.assertEqual(guide.shape[0], 5)

    def test_two_people_listed_the_other_way_round_each_move_to_their_own(self):
        def figure(x):
            return {"pose_keypoints_2d": [x, 0, 0.9, x + 10, 0, 0.9], "face_keypoints_2d": []}

        a = {"canvas_width": 64, "canvas_height": 64, "people": [figure(0), figure(40)]}
        b = {"canvas_width": 64, "canvas_height": 64, "people": [figure(44), figure(4)]}  # the finder's order flipped
        out = fill_pose_frames([a, b], [0, 2], 3)
        self.assertEqual([p["pose_keypoints_2d"][0] for p in out[1]["people"]], [2, 42])

    def test_pose_guide_finds_each_person_in_their_own_box(self):
        seen = {}

        class Result:
            def __init__(self, value):
                self.result = (value,)

        class Detect:
            @staticmethod
            def execute(model, image, threshold, class_name, max_detections):
                seen["detected_on"], seen["class"] = image.shape[0], class_name
                right = {"x": 40.0, "y": 0.0, "width": 20.0, "height": 60.0, "score": 0.9}
                left = {"x": 2.0, "y": 0.0, "width": 20.0, "height": 60.0, "score": 0.8}
                return Result([[right, left] for _ in range(image.shape[0])])

        class Extract:
            @staticmethod
            def execute(model, vae, image, batch_size, bboxes=None):
                seen["boxes"] = bboxes
                return Result([_pose(i, i, people=2) for i in range(image.shape[0])])

        class Draw:
            @staticmethod
            def execute(keypoints, **kwargs):
                return Result(torch.zeros(len(keypoints), 8, 8, 3))

        nodes = {"SDPoseKeypointExtractor": Extract, "SDPoseDrawKeypoints": Draw, "RTDETR_detect": Detect}
        old = vc._core_node, vc._pose_model, vc._people_model
        vc._core_node = lambda key, method="execute": nodes.get(key)
        vc._pose_model = lambda name: (None, None)
        vc._people_model = lambda: "person finder"
        try:
            guide, followed, _, _ = vc._pose_guide(torch.rand(5, 8, 8, 3), "pose.safetensors", False, True, every=2)
        finally:
            vc._core_node, vc._pose_model, vc._people_model = old
        self.assertEqual((seen["detected_on"], seen["class"]), (3, "person"))
        self.assertEqual(len(seen["boxes"]), 3)
        self.assertEqual([box["x"] for box in seen["boxes"][0]], [2.0, 40.0])  # left to right
        self.assertEqual(guide.shape[0], 5)


def _box(x, w=20.0, y=0.0, h=60.0):
    return {"x": float(x), "y": y, "width": w, "height": h, "score": 0.9}


class PoseOf(unittest.TestCase):
    def test_picks_left_right_or_biggest_on_the_first_full_frame(self):
        frames = [[_box(40)], [_box(40, w=30), _box(2)], [_box(41, w=30), _box(3)]]
        self.assertEqual([f[0]["x"] if f else None for f in follow_one(frames, "left")], [None, 2.0, 3.0])
        self.assertEqual([f[0]["x"] if f else None for f in follow_one(frames, "right")], [40.0, 40.0, 41.0])
        self.assertEqual([f[0]["x"] if f else None for f in follow_one(frames, "biggest")], [40.0, 40.0, 41.0])

    def test_stays_on_the_same_person_when_the_list_order_flips(self):
        frames = [[_box(2), _box(40)], [_box(42), _box(4)], [_box(6), _box(44)]]
        self.assertEqual([f[0]["x"] for f in follow_one(frames, "left")], [2.0, 4.0, 6.0])

    def test_no_figure_where_the_person_is_gone(self):
        frames = [[_box(2), _box(40)], [_box(40)], [], [_box(3), _box(40)]]
        self.assertEqual([f[0]["x"] if f else None for f in follow_one(frames, "left")], [2.0, None, None, 3.0])

    def test_picks_where_people_stand_apart_not_where_they_overlap(self):
        # frame 0: two dancers overlap (one box covers both); frames 1-2: apart, the left one smaller
        frames = [[_box(0, w=60), _box(30, w=30)], [_box(4, w=20), _box(40, w=25)], [_box(6, w=20), _box(42, w=25)]]
        self.assertEqual([f[0]["x"] for f in follow_one(frames, "left")][1:], [4.0, 6.0])

    def test_a_merged_box_holds_the_last_place(self):
        frames = [[_box(0, w=64)], [_box(0, w=64)], [_box(4, w=20), _box(40, w=25)], [_box(6, w=20), _box(42, w=25)]]
        followed = follow_one(frames, "left")
        self.assertEqual([f[0]["x"] for f in followed], [4.0, 4.0, 4.0, 6.0])
        self.assertEqual([bool(f[0].get("held")) for f in followed], [True, True, False, False])

    def test_one_person_who_moves_a_lot_is_followed_not_held(self):
        # arms up and a lean toward the camera: the box doubles and moves, but nobody else is there to mix them up
        frames = [[_box(10)], [_box(4, w=40, h=90)], [_box(14, w=30)], [_box(30)]]
        followed = follow_one(frames, "biggest")
        self.assertEqual([f[0]["x"] for f in followed], [10.0, 4.0, 14.0, 30.0])
        self.assertFalse(any(f[0].get("held") for f in followed))

    def test_one_person_found_again_after_a_cut(self):
        # a cut moves the only person across the frame: their new box does not touch the old one
        frames = [[_box(0)], [_box(0)], [_box(44, w=18, h=40)], [_box(45, w=18, h=40)]]
        self.assertEqual([f[0]["x"] for f in follow_one(frames, "biggest")], [0.0, 0.0, 44.0, 45.0])

    def test_two_people_apart_the_picked_one_may_crouch_and_reach(self):
        frames = [[_box(0, w=20), _box(60, w=20)], [_box(0, w=36, h=30, y=30), _box(60, w=20)],
                  [_box(2, w=20), _box(61, w=20)]]
        followed = follow_one(frames, "left")
        self.assertEqual([f[0]["x"] for f in followed], [0.0, 0.0, 2.0])
        self.assertEqual([f[0]["width"] for f in followed], [20.0, 36.0, 20.0])
        self.assertFalse(any(f[0].get("held") for f in followed))

    def test_the_other_person_stepping_into_the_place_is_not_taken(self):
        # the picked man is hidden; the woman beside him leans into where he was: hold his place
        frames = [[_box(10), _box(34)], [_box(24)], [_box(12), _box(36)]]
        followed = follow_one(frames, "left")
        self.assertEqual([f[0]["x"] for f in followed], [10.0, 10.0, 12.0])
        self.assertEqual([bool(f[0].get("held")) for f in followed], [False, True, False])

    def test_lost_then_back_is_found_again_never_the_other_person(self):
        # the picked person runs off the left edge and comes back on the right of the other one, who stayed:
        # picked again by the same rule among the people who are not the other one
        frames = [[_box(0), _box(40)], [_box(40)], [_box(40), _box(80)], [_box(41), _box(82)]]
        self.assertEqual([f[0]["x"] if f else None for f in follow_one(frames, "left")], [0.0, None, 80.0, 82.0])

    def test_nobody_found_gives_no_figures(self):
        self.assertEqual(follow_one([[], []], "left"), [[], []])

    def test_pose_guide_draws_only_the_picked_person(self):
        seen = {}

        class Result:
            def __init__(self, value):
                self.result = (value,)

        class Detect:
            @staticmethod
            def execute(model, image, threshold, class_name, max_detections):
                found = [[_box(2), _box(40)] for _ in range(image.shape[0])]
                found[1] = [_box(2)]  # the right person steps out of frame 1
                return Result(found)

        class Extract:
            @staticmethod
            def execute(model, vae, image, batch_size, bboxes=None):
                seen["read"], seen["boxes"] = image.shape[0], bboxes
                return Result([_pose(i, i) for i in range(image.shape[0])])

        class Draw:
            @staticmethod
            def execute(keypoints, **kwargs):
                seen["people"] = [len(frame["people"]) for frame in keypoints]
                return Result(torch.zeros(len(keypoints), 8, 8, 3))

        nodes = {"SDPoseKeypointExtractor": Extract, "SDPoseDrawKeypoints": Draw, "RTDETR_detect": Detect}
        old = vc._core_node, vc._pose_model, vc._people_model
        vc._core_node = lambda key, method="execute": nodes.get(key)
        vc._pose_model = lambda name: (None, None)
        vc._people_model = lambda: "person finder"
        try:
            guide, followed, found, _ = vc._pose_guide(torch.rand(5, 8, 8, 3), "pose.safetensors", False, True,
                                                    pose_of="right person")
        finally:
            vc._core_node, vc._pose_model, vc._people_model = old
        self.assertEqual(seen["read"], 4)  # frame 1 has no right person and is not read
        self.assertEqual([[box["x"] for box in one] for one in seen["boxes"]], [[40.0]] * 4)
        self.assertEqual(seen["people"], [1, 0, 1, 1, 1])
        self.assertEqual(guide.shape[0], 5)
        self.assertEqual([box["x"] for box in followed], [40.0] * 5)  # frame 1 holds their place
        self.assertTrue(found)

    def test_alone_in_the_clip_the_whole_picture_is_drawn_anew(self):
        seen = {}

        class Result:
            def __init__(self, value):
                self.result = (value,)

        class Detect:
            @staticmethod
            def execute(model, image, threshold, class_name, max_detections):
                found = [[_box(20)] for _ in range(image.shape[0])]
                found[2] = [_box(20), _box(50)]  # one stray box: a poster, a reflection
                return Result(found)

        class Extract:
            @staticmethod
            def execute(model, vae, image, batch_size, bboxes=None):
                return Result([_pose(i, i) for i in range(image.shape[0])])

        class Draw:
            @staticmethod
            def execute(keypoints, **kwargs):
                seen["people"] = [len(frame["people"]) for frame in keypoints]
                return Result(torch.zeros(len(keypoints), 8, 8, 3))

        nodes = {"SDPoseKeypointExtractor": Extract, "SDPoseDrawKeypoints": Draw, "RTDETR_detect": Detect}
        old = vc._core_node, vc._pose_model, vc._people_model
        vc._core_node = lambda key, method="execute": nodes.get(key)
        vc._pose_model = lambda name: (None, None)
        vc._people_model = lambda: "person finder"
        try:
            guide, followed, found, _ = vc._pose_guide(torch.rand(5, 8, 8, 3), "pose.safetensors", False, True,
                                                    pose_of="biggest person")
        finally:
            vc._core_node, vc._pose_model, vc._people_model = old
        self.assertEqual(seen["people"], [1, 1, 1, 1, 1])  # their figure is still drawn on every frame
        self.assertIsNone(followed)  # nobody else to keep: no kept area, the whole picture is drawn anew
        self.assertTrue(found)

    def test_someone_else_counts_only_when_seen_on_a_few_frames(self):
        alone, stray = [[_box(1)]] * 6, [[_box(1)]] * 6
        stray[2] = [_box(1), _box(30)]
        stray[3] = [_box(1), _box(30)]
        self.assertFalse(someone_else(alone))
        self.assertFalse(someone_else(stray))  # two frames: a stray box
        stray[4] = [_box(1), _box(30)]
        self.assertTrue(someone_else(stray))  # three frames: a passer-by is kept too

    def test_picking_a_person_without_the_person_finder_stops_and_names_the_file(self):
        nodes = {"SDPoseKeypointExtractor": object, "SDPoseDrawKeypoints": object}
        old = vc._core_node, vc._pose_model, vc._people_model
        vc._core_node = lambda key, method="execute": nodes.get(key)
        vc._pose_model = lambda name: (None, None)
        vc._people_model = lambda: None
        try:
            with self.assertRaisesRegex(FileNotFoundError, "rt_detr_v4-x-hgnet_fp16.safetensors"):
                vc._pose_guide(torch.rand(3, 8, 8, 3), "pose.safetensors", False, True, pose_of="left person")
        finally:
            vc._core_node, vc._pose_model, vc._people_model = old

    def test_boxes_move_in_a_line_between_found_frames_and_hold_at_the_ends(self):
        found = [[], [_box(10)], [], [_box(30)]]
        filled = fill_boxes(found, [0, 2, 4, 6], 8)
        self.assertEqual([round(box["x"]) for box in filled], [10, 10, 10, 15, 20, 25, 30, 30])
        self.assertEqual(fill_boxes([[], []], [0, 1], 2), [None, None])

    def test_grown_box_stays_inside_the_frame(self):
        self.assertEqual(grow_box(_box(10, w=20, h=50), 64, 64), (7, 0, 33, 54))
        self.assertEqual(grow_box(_box(0, w=64, h=64), 64, 64), (0, 0, 64, 64))

    def test_one_person_redraws_their_area_and_keeps_the_rest(self):
        node, video = vc.AusBossVideoControlNet(), torch.rand(3, 64, 64, 3)
        old = vc._pose_guide
        vc._pose_guide = lambda *args, **kwargs: (torch.zeros(3, 64, 64, 3), [_box(10, w=20, h=50)] * 3, True, None)
        try:
            model, _, found, _, _ = node.apply(FakeModel(), FakeModelPatch(), None, video, "pose", "light",
                                         pose_of="left person")
        finally:
            vc._pose_guide = old
        patch = model.patches[0]
        self.assertEqual(tuple(patch.mask.shape), (3, 64, 64))
        self.assertEqual(float(patch.mask[0, 30, 20]), 1.0)  # inside the person's grown box
        self.assertEqual(float(patch.mask[0, 30, 50]), 0.0)  # the rest of the frame is kept
        self.assertTrue(torch.equal(patch.source_video, video.movedim(-1, 1)))
        self.assertTrue(found)

    def test_everyone_redraws_the_whole_frame(self):
        node = vc.AusBossVideoControlNet()
        old = vc._pose_guide
        vc._pose_guide = lambda *args, **kwargs: (torch.zeros(3, 8, 8, 3), None, True, None)
        try:
            model, _, _, _, _ = node.apply(FakeModel(), FakeModelPatch(), None, torch.rand(3, 8, 8, 3), "pose", "light")
        finally:
            vc._pose_guide = old
        self.assertIsNone(model.patches[0].mask)
        self.assertIsNone(model.patches[0].source_video)


class Result:
    def __init__(self, value):
        self.result = (value,)


class FindPerson(unittest.TestCase):
    """With frames that show the person and a vision model, each clip follows the person the model names."""

    def setUp(self):
        vc._REFERENCES.clear()
        vc._WORDS.clear()

    def _guide(self, answers, piece, reference=None, pose_of="left person", vision="vision model", times=1, who="",
               pointed=(), described=""):
        """Runs the pose guide on a 5-frame 8x8 clip whose frames show `piece` boxes; the person frames are 16x16
        and show `reference` boxes. The vision model answers from `answers` in turn, a question for a box from
        `pointed` (nothing when that runs out: a model that draws no boxes), and asked to describe the person, with
        `described` (nothing by default: a model that gives no words)."""
        seen = {"asked": 0, "images": [], "reference reads": 0, "pointed": 0, "described": 0}
        answers, pointed = list(answers), list(pointed)

        class Detect:
            @staticmethod
            def execute(model, image, threshold, class_name, max_detections):
                if image.shape[1] == 16:
                    seen["reference reads"] += 1
                    return Result([[dict(box) for box in reference] for _ in range(image.shape[0])])
                return Result([[dict(box) for box in frame] for frame in piece])

        class Extract:
            @staticmethod
            def execute(model, vae, image, batch_size, bboxes=None):
                return Result([_pose(i, i) for i in range(image.shape[0])])

        class Draw:
            @staticmethod
            def execute(keypoints, **kwargs):
                return Result(torch.zeros(len(keypoints), 8, 8, 3))

        class Generate:
            @staticmethod
            def execute(clip, prompt, max_length, sampling_mode, image):
                if "Describe the person" in prompt:
                    seen["described"] += 1
                    seen["describe image"], seen["describe length"] = tuple(image.shape), max_length
                    return Result(described)
                seen["asked"] += 1
                seen["images"].append(tuple(image.shape))
                seen["prompt"], seen["sampling"] = prompt, sampling_mode
                if "bounding box" in prompt:
                    seen["pointed"] += 1
                    seen["box length"] = max_length
                    return Result(pointed.pop(0) if pointed else "")
                return Result(answers.pop(0) if answers else "0")

        nodes = {"SDPoseKeypointExtractor": Extract, "SDPoseDrawKeypoints": Draw, "RTDETR_detect": Detect,
                 "TextGenerate": Generate}
        old = vc._core_node, vc._pose_model, vc._people_model
        vc._core_node = lambda key, method="execute": nodes.get(key)
        vc._pose_model = lambda name: (None, None)
        vc._people_model = lambda: "person finder"
        person = torch.rand(8, 16, 16, 3) if reference is not None else None
        try:
            for _ in range(times):
                out = vc._pose_guide(torch.rand(5, 8, 8, 3), "pose.safetensors", False, True, pose_of=pose_of,
                                     person=person, vision=vision if reference is not None or who else None, who=who)
        finally:
            vc._core_node, vc._pose_model, vc._people_model = old
        return out, seen

    def test_a_tiny_box_inside_a_person_gets_no_number(self):
        near, inside = _box(10, w=40), {"x": 12.0, "y": 5.0, "width": 3.0, "height": 6.0, "score": 0.9}
        (guide, followed, found, _), seen = self._guide(["1"], [[inside, near]] * 5, [_box(1)])
        self.assertTrue(found)
        self.assertEqual([box["x"] for box in followed], [10.0] * 5)  # 1 is the near person, though the tiny box is left

    def test_follows_the_box_the_model_names(self):
        (guide, followed, found, _), seen = self._guide(["2"], [[_box(2), _box(40)]] * 5, [_box(1)])
        self.assertTrue(found)
        self.assertEqual([box["x"] for box in followed], [40.0] * 5)  # the right one, though Pose for says left
        self.assertEqual(seen["asked"], 1)
        self.assertEqual(seen["images"][0][1], 448 + 44)  # both pictures 448 tall, under their names
        self.assertIn("Answer with the number only", seen["prompt"])
        self.assertEqual(seen["sampling"], {"sampling_mode": "off"})  # the same frames get the same answer

    def test_not_in_the_clip_turns_found_off(self):
        piece = [[_box(2)], [_box(2)], [_box(3)], [_box(3)], [_box(4)]]
        (guide, followed, found, _), seen = self._guide(["0", "0", "0"], piece, [_box(1)])
        self.assertFalse(found)
        self.assertIsNone(followed)
        self.assertEqual(tuple(guide.shape), (5, 8, 8, 3))
        self.assertEqual(float(guide.abs().sum()), 0.0)  # no figure to follow
        self.assertEqual(seen["asked"], 2)  # where Pose for would pick, then the last frame that shows anyone

    def test_an_answer_naming_no_box_falls_back_to_pose_for(self):
        (guide, followed, found, _), seen = self._guide(["I think so", "yes"], [[_box(2), _box(40)]] * 5, [_box(1)])
        self.assertTrue(found)
        self.assertEqual([box["x"] for box in followed], [2.0] * 5)  # the left person, as Pose for says

    def test_a_zero_among_unclear_answers_is_not_found(self):
        piece = [[_box(2)], [_box(2)], [_box(3)], [_box(3)], [_box(4)]]
        (guide, followed, found, _), seen = self._guide(["maybe", "0"], piece, [_box(1)])
        self.assertFalse(found)

    def test_nobody_in_the_clip_turns_found_off_without_a_model_too(self):
        (guide, followed, found, _), seen = self._guide([], [[]] * 5)
        self.assertFalse(found)
        self.assertIsNone(followed)

    def test_everyone_never_turns_found_off(self):
        (guide, followed, found, _), seen = self._guide(["0"], [[]] * 5, [_box(1)], pose_of="everyone")
        self.assertTrue(found)
        self.assertEqual(seen["asked"], 0)

    def test_the_person_frames_are_read_once_for_every_clip(self):
        (_g, _f, found, _), seen = self._guide(["2", "2"], [[_box(2), _box(40)]] * 5, [_box(1)], times=2)
        self.assertEqual(seen["reference reads"], 1)
        self.assertEqual(seen["asked"], 2)

    def test_nobody_in_the_person_frames_falls_back_to_pose_for(self):
        (guide, followed, found, _), seen = self._guide(["2"], [[_box(2), _box(40)]] * 5, [])
        self.assertTrue(found)
        self.assertEqual(seen["asked"], 0)
        self.assertEqual([box["x"] for box in followed], [2.0] * 5)

    def test_typed_words_find_the_person_they_name(self):
        # The H3 Prompt Writer's who_goes beats the person frames: each clip finds the person named, even when the
        # person frames show someone else (the cuts clip, 2026-12-03: its first piece shows a man, the typed words
        # name the woman in the rest of it).
        words = "the woman in the white t-shirt"
        (guide, followed, found, _), seen = self._guide(["2"], [[_box(2), _box(40)]] * 5, [_box(1)], who=words)
        self.assertTrue(found)
        self.assertEqual([box["x"] for box in followed], [40.0] * 5)
        self.assertIn(words, seen["prompt"])
        self.assertIn("Answer with the number only", seen["prompt"])
        self.assertEqual(seen["images"][0][1], 448)  # the frame alone, no person picture beside it
        self.assertEqual(seen["reference reads"], 0)  # the person frames are not looked at
        self.assertEqual(seen["described"], 0)

    def test_typed_words_follow_the_box_the_model_draws(self):
        # The model draws its own box round the person named, so no number can sit on the wrong person. Party,
        # 2026-12-03: the numbered question named the man whose number sat by the floral shirt's head; on 127 frames of
        # 11 clips the drawn box found the right person on all but one (that one it called nobody), and every piece
        two = [_box(0, w=3, h=8), _box(4, w=4, h=8)]
        (guide, followed, found, _), seen = self._guide(
            ["1"], [two] * 5, who="the man in the floral shirt",
            pointed=['```json\n{"bbox_2d": [500, 0, 1000, 1000], "label": "the man"}\n```'])
        self.assertTrue(found)
        self.assertEqual([box["x"] for box in followed], [4.0] * 5)  # not box 1, which the numbers would say
        self.assertEqual((seen["pointed"], seen["asked"]), (1, 1))  # the numbered question is not needed
        self.assertIn("the man in the floral shirt", seen["prompt"])
        self.assertGreaterEqual(seen["box length"], 32)  # room for the box's four numbers
        self.assertEqual(seen["images"][0][1], 448)  # the frame alone, no numbers on it

    def test_typed_words_the_model_finds_nowhere_turn_found_off(self):
        piece = [[_box(0, w=3, h=8)], [_box(0, w=3, h=8)], [_box(4, w=4, h=8)], [_box(4, w=4, h=8)], [_box(4, w=4, h=8)]]
        (guide, followed, found, _), seen = self._guide(["1", "1"], piece, who="the woman in the white t-shirt",
                                                        pointed=['"none"', "none"])
        self.assertFalse(found)
        self.assertIsNone(followed)
        self.assertEqual(seen["asked"], seen["pointed"])  # "none" is an answer: no numbered question after it

    def test_a_drawn_box_on_nobody_found_asks_the_numbered_question(self):
        two = [_box(0, w=3, h=8), _box(4, w=4, h=8)]
        (guide, followed, found, _), seen = self._guide(["2"], [two] * 5, who="the woman",
                                                        pointed=["[0, 900, 50, 1000]"])
        self.assertTrue(found)
        self.assertEqual([box["x"] for box in followed], [4.0] * 5)
        self.assertEqual((seen["pointed"], seen["asked"]), (1, 2))

    def test_a_model_that_gives_no_words_keeps_the_picture_question(self):
        (guide, followed, found, _), seen = self._guide(["2"], [[_box(2), _box(40)]] * 5, [_box(1)])
        self.assertEqual(seen["described"], 1)
        self.assertEqual(seen["pointed"], 0)
        self.assertEqual([box["x"] for box in followed], [40.0] * 5)

    def test_the_person_is_described_once_then_found_by_the_box_drawn(self):
        # No words typed: the vision model says in words who the person frames show, once, and each clip finds the
        # person those words name, as typed words do. On 127 frames of 11 clips (2026-12-03) the person's picture
        # beside the numbered frame got 4 of 41 pieces wrong or missed and a box drawn beside the picture 3 (look-alike
        # dancers, the boy in blue); the words got all 41.
        two = [_box(0, w=3, h=8), _box(4, w=4, h=8)]
        (guide, followed, found, _), seen = self._guide(
            ["1"], [two] * 5, [_box(1)], times=2, described="The man in the floral shirt.\n",
            pointed=['{"bbox_2d": [500, 0, 1000, 1000]}'] * 2)
        self.assertTrue(found)
        self.assertEqual([box["x"] for box in followed], [4.0] * 5)
        self.assertEqual(seen["described"], 1)  # once for both clips
        self.assertEqual(seen["describe image"][1], 448)  # the person's own picture
        self.assertGreaterEqual(seen["describe length"], 24)
        self.assertEqual((seen["pointed"], seen["asked"]), (2, 2))  # one box a clip, no numbered question
        self.assertIn("Find the man in the floral shirt in this picture", seen["prompt"])

    def test_a_described_person_with_no_box_drawn_gets_the_picture_question(self):
        (guide, followed, found, _), seen = self._guide(["2"], [[_box(2), _box(40)]] * 5, [_box(1)],
                                                        described="the woman in red")
        self.assertTrue(found)
        self.assertEqual([box["x"] for box in followed], [40.0] * 5)
        self.assertEqual((seen["pointed"], seen["asked"]), (1, 2))
        self.assertEqual(seen["images"][-1][1], 448 + 44)  # the person's picture beside the numbered frame

    def test_a_described_person_found_nowhere_turns_found_off(self):
        piece = [[_box(2)], [_box(2)], [_box(3)], [_box(3)], [_box(4)]]
        (guide, followed, found, _), seen = self._guide(["1", "1"], piece, [_box(1)], described="the man in the cap",
                                                        pointed=["none", "none"])
        self.assertFalse(found)
        self.assertIsNone(followed)
        self.assertEqual(seen["asked"], seen["pointed"])

    def test_the_words_a_person_is_looked_for_by_are_shown(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self._guide([], [[_box(2), _box(40)]] * 5, [_box(1)], described="the woman in the \u201cMOTHER\u201d top",
                        pointed=["[500, 0, 1000, 1000]"])
        self.assertIn("the woman in the", out.getvalue())
        out.getvalue().encode("ascii")  # a Windows console prints it

    def test_typed_words_naming_nobody_here_turn_found_off(self):
        piece = [[_box(2)], [_box(2)], [_box(3)], [_box(3)], [_box(4)]]
        (guide, followed, found, _), seen = self._guide(["0", "0"], piece, who="the man in the black cap")
        self.assertFalse(found)
        self.assertIsNone(followed)
        self.assertEqual(float(guide.abs().sum()), 0.0)

    def test_typed_words_without_a_vision_model_fall_back_to_pose_for(self):
        (guide, followed, found, _), seen = self._guide([], [[_box(2), _box(40)]] * 5, who="the woman", vision=None)
        self.assertTrue(found)
        self.assertEqual(seen["asked"], 0)
        self.assertEqual([box["x"] for box in followed], [2.0] * 5)

    def test_blank_words_keep_the_person_frames(self):
        (guide, followed, found, _), seen = self._guide(["2"], [[_box(2), _box(40)]] * 5, [_box(1)], who="")
        self.assertEqual(seen["reference reads"], 1)
        self.assertEqual(seen["images"][0][1], 448 + 44)

    def test_the_node_hands_who_to_the_pose_guide(self):
        node, video, calls = vc.AusBossVideoControlNet(), torch.rand(3, 64, 64, 3), []
        old = vc._pose_guide

        def guide(*args, **kwargs):
            calls.append(kwargs.get("who", args[8] if len(args) > 8 else None))
            return torch.zeros(3, 64, 64, 3), None, False, None

        vc._pose_guide = guide
        try:
            node.apply(FakeModel(), FakeModelPatch(), None, video, "pose", "light", pose_of="left person",
                       who="  the dancer in red  ")
            node.apply(FakeModel(), FakeModelPatch(), None, video, "pose", "light", pose_of="left person")
        finally:
            vc._pose_guide = old
        self.assertEqual(calls, ["the dancer in red", ""])
        self.assertIn("who", vc.AusBossVideoControlNet.INPUT_TYPES()["optional"])
        self.assertEqual(list(vc.AusBossVideoControlNet.INPUT_TYPES()["optional"])[-2:], ["who", "new_person"])

    def test_found_off_keeps_the_whole_clip(self):
        node, video = vc.AusBossVideoControlNet(), torch.rand(3, 64, 64, 3)
        old = vc._pose_guide
        vc._pose_guide = lambda *args, **kwargs: (torch.zeros(3, 64, 64, 3), None, False, None)
        try:
            model, _, found, _, _ = node.apply(FakeModel(), FakeModelPatch(), None, video, "pose", "light",
                                         pose_of="left person")
        finally:
            vc._pose_guide = old
        self.assertFalse(found)
        patch = model.patches[0]
        self.assertEqual(tuple(patch.mask.shape), (3, 64, 64))
        self.assertEqual(float(patch.mask.sum()), 0.0)  # nothing to redraw
        self.assertTrue(torch.equal(patch.source_video, video.movedim(-1, 1)))

    def test_pose_answer_as_a_phrase(self):
        self.assertEqual(pose_phrase("Medium shot, reclined in chair, head tilted back."),
                         "medium shot, reclined in chair, head tilted back")
        self.assertEqual(pose_phrase('"Full shot,\n standing upright."'), "full shot, standing upright")
        self.assertEqual(pose_phrase("  "), "")
        self.assertEqual(pose_phrase(None), "")

    def test_framing_from_the_pose_points(self):
        self.assertEqual(framing_phrase(_pose_frame(ankle=900)), "seen head to toe")
        self.assertEqual(framing_phrase(_pose_frame(knee=900)), "seen from the knees up")
        self.assertEqual(framing_phrase(_pose_frame(hip=900)), "seen from the hips up")
        self.assertEqual(framing_phrase(_pose_frame(hip=990)), "seen from the waist up")  # a hip on the edge is cut off
        self.assertEqual(framing_phrase(_pose_frame(height=600)), "seen from the waist up")  # 1.5 shoulder widths
        self.assertEqual(framing_phrase(_pose_frame(height=420)), "seen from the chest up")  # 0.6
        self.assertEqual(framing_phrase(_pose_frame(height=360)), "a close-up of the head and shoulders")  # 0.3
        self.assertEqual(framing_phrase(_pose_frame(height=400, shoulders=False)), "a close-up of the head and shoulders")
        self.assertEqual(framing_phrase(_pose_frame(height=260, shoulders=False)), "a close-up of the face")
        self.assertEqual(framing_phrase({"canvas_width": 100, "canvas_height": 100, "people": []}), "")
        self.assertEqual(framing_phrase(None), "")

    def test_pose_words_need_a_vision_model_and_one_person(self):
        node, video = vc.AusBossVideoControlNet(), torch.rand(3, 64, 64, 3)
        old = vc._pose_guide, vc._pose_words
        asked = []
        vc._pose_guide = lambda *args, **kwargs: (torch.zeros(3, 64, 64, 3), [_box(10, w=20, h=50)] * 3, True, None)
        vc._pose_words = lambda video, followed, vision, keypoints=None: asked.append(vision) or "seated, hands in the lap"
        try:
            words = node.apply(FakeModel(), FakeModelPatch(), None, video, "pose", "light", pose_of="left person",
                               vision_model="vision")[3]
            none = node.apply(FakeModel(), FakeModelPatch(), None, video, "pose", "light", pose_of="left person")[3]
            everyone = node.apply(FakeModel(), FakeModelPatch(), None, video, "pose", "light", vision_model="vision")[3]
        finally:
            vc._pose_guide, vc._pose_words = old
        self.assertEqual(words, "seated, hands in the lap")
        self.assertEqual((none, everyone), ("", ""))
        self.assertEqual(asked, ["vision"])

    def test_reading_the_answer(self):
        self.assertEqual(read_number("2", 2), 1)
        self.assertEqual(read_number("Box 1.", 3), 0)
        self.assertEqual(read_number("0", 2), -1)
        self.assertIsNone(read_number("3", 2))  # past the last box
        self.assertIsNone(read_number("yes", 2))
        self.assertIsNone(read_number(None, 1))

    def test_reading_a_description(self):
        self.assertEqual(read_words("the man in the floral shirt"), "the man in the floral shirt")
        self.assertEqual(read_words('"The woman in a white top."\nShe dances.'), "the woman in a white top")
        self.assertEqual(read_words("\n  the boy in   the blue jacket.  "), "the boy in the blue jacket")
        self.assertEqual(read_words("  "), "")
        self.assertEqual(read_words(None), "")

    def test_reading_a_box_answer(self):
        # Qwen3-VL gives its box on a 0 to 1000 grid, with or without a json fence; the 2 of "bbox_2d" is no number
        self.assertEqual(read_box('{"bbox_2d": [127, 71, 809, 998]}'), (0.127, 0.071, 0.809, 0.998))
        fenced = '```json\n{"bbox_2d": [104, 102, 866, 798], "label": "man in the floral shirt"}\n```'
        self.assertEqual(read_box(fenced), (0.104, 0.102, 0.866, 0.798))
        self.assertEqual(read_box("[300, 20, 100, 400]"), (0.1, 0.02, 0.3, 0.4))  # corners in either order
        for nobody in ("none", '"none"', "None."):
            self.assertEqual(read_box(nobody), "none")
        for unclear in ("2", "", None, "[1, 2, 3]", "[1200, 5, 1300, 40]", "[5, 5, 5, 40]"):
            self.assertIsNone(read_box(unclear))

    def test_matching_a_drawn_box_to_a_found_person(self):
        # party, 2026-12-03: the man in the floral shirt is the third box from the left; the numbered question named a
        # neighbour whose number sat by his head, the box the model drew lands on him
        people = [{"x": 0, "y": 199, "width": 61, "height": 131}, {"x": 0, "y": 303, "width": 80, "height": 308},
                  {"x": 61, "y": 62, "width": 330, "height": 804}, {"x": 399, "y": 182, "width": 92, "height": 214}]
        self.assertEqual(match_box((0.127, 0.071, 0.809, 0.998), people, 492, 874), 2)
        self.assertIsNone(match_box((0.9, 0.9, 1.0, 1.0), people, 492, 874))  # nobody found there
        twins = [_box(10, w=40), _box(11, w=40)]
        self.assertIsNone(match_box((0.1, 0.0, 0.5, 0.6), twins, 100, 100))  # too close to call

    def test_frames_to_ask_about(self):
        boxes = [[], [_box(1)], [_box(1), _box(40)], [_box(1)], []]
        self.assertEqual(ask_frames(boxes, "left"), [1, 3])  # one person is the usual: frame 1, then the last shown
        self.assertEqual(ask_frames([[], []], "left"), [])
        self.assertEqual(pick_start([[], []], "left"), None)

    def test_follow_from_a_given_start(self):
        frames = [[_box(2), _box(40)], [_box(3), _box(41)], [_box(4), _box(42)]]
        followed = follow_one(frames, "left", start=(1, frames[1][1]))
        self.assertEqual([f[0]["x"] for f in followed], [40.0, 41.0, 42.0])


def _pose_frame(height=1000, ankle=None, knee=None, hip=None, shoulders=True):
    """One person facing the camera in a 600-wide frame: nose at y 200, ears 100 apart, neck at y 300, shoulders 200
    apart; a hip, knee or ankle point only at the height given, inside a frame `height` tall."""
    points = [[0.0, 0.0, 0.0] for _ in range(18)]

    def put(i, x, y):
        if y < height:
            points[i] = [float(x), float(y), 0.9]

    put(0, 300, 200)
    put(16, 250, 200)
    put(17, 350, 200)
    if shoulders:
        put(1, 300, 300)
        put(2, 200, 300)
        put(5, 400, 300)
    for i, y in ((8, hip), (9, knee), (10, ankle)):
        if y is not None:
            put(i, 250, y)
    return {"canvas_width": 600, "canvas_height": height,
            "people": [{"pose_keypoints_2d": [v for point in points for v in point]}]}


def _red(pixel):
    return pixel[0] > 200 and pixel[1] < 60 and pixel[2] < 60


class Pictures(unittest.TestCase):
    def test_numbered_boxes_and_the_two_pictures(self):
        from PIL import Image

        from nodes._person_match_helpers import HEIGHT, numbered, person_crop, side_by_side

        frame = Image.new("RGB", (200, 100), "white")
        marked = numbered(frame, [{"x": 10, "y": 10, "width": 50, "height": 80}])
        self.assertEqual(marked.size, (896, HEIGHT))
        # the box fills the frame's height: no room above or below it, so the number sits inside, bottom left
        self.assertTrue(_red(marked.getpixel((88, 359))))
        self.assertFalse(_red(marked.getpixel((75, 75))))  # the head, top left inside the box, stays in sight
        crop = person_crop(frame, {"x": 10, "y": 10, "width": 50, "height": 80})
        self.assertEqual(crop.height, HEIGHT)
        both = side_by_side(crop, marked)
        self.assertEqual(both.size, (crop.width + 24 + marked.width, HEIGHT + 44))

    def test_the_number_sits_above_the_box_so_a_small_person_keeps_their_head(self):
        from PIL import Image

        from nodes._person_match_helpers import numbered

        frame = Image.new("RGB", (400, 200), "white")  # drawn 2.24 times bigger: the box from (224, 134) to (358, 358)
        marked = numbered(frame, [{"x": 100, "y": 60, "width": 60, "height": 100}])
        self.assertTrue(_red(marked.getpixel((268, 90))))  # the tag, just above the box's top left corner
        self.assertFalse(_red(marked.getpixel((254, 164))))  # inside the box's top left: the head

    def test_the_number_goes_below_the_box_when_there_is_no_room_above(self):
        from PIL import Image

        from nodes._person_match_helpers import numbered

        frame = Image.new("RGB", (400, 200), "white")  # the box from (224, 11) to (358, 235)
        marked = numbered(frame, [{"x": 100, "y": 5, "width": 60, "height": 100}])
        self.assertTrue(_red(marked.getpixel((268, 239))))  # the tag, just under the box's bottom left corner
        self.assertFalse(_red(marked.getpixel((254, 41))))

    def test_a_tiny_box_inside_a_much_bigger_one_is_left_out_of_the_question(self):
        from nodes._person_match_helpers import shown_boxes

        near = {"x": 53, "y": 178, "width": 250, "height": 458}
        inside = {"x": 71, "y": 261, "width": 28, "height": 70}  # someone far away, seen inside the near box
        apart = {"x": 400, "y": 300, "width": 20, "height": 50}  # someone far away, on their own
        self.assertEqual(shown_boxes([inside, near, apart]), [1, 2])
        half = {"x": 280, "y": 200, "width": 40, "height": 100}  # half behind the near person: still asked about
        self.assertEqual(shown_boxes([near, half]), [0, 1])
        pair = [{"x": 0, "y": 0, "width": 100, "height": 300}, {"x": 80, "y": 0, "width": 100, "height": 300}]
        self.assertEqual(shown_boxes(pair), [0, 1])  # two people side by side, overlapping
        self.assertEqual(shown_boxes([]), [])


class PoseWords(unittest.TestCase):
    """The followed person's pose on their first frame, in words, from the vision model."""

    def _ask(self, followed, answer="Medium shot, reclined in chair, hands resting on lap.", fail=False, keypoints=None):
        seen = {}

        class Generate:
            @staticmethod
            def execute(clip, prompt, max_length, sampling_mode, image):
                if fail:
                    raise ValueError("this model takes no pictures")
                seen.update(prompt=prompt, shape=tuple(image.shape), sampling=sampling_mode,
                            corner=float(image[0, 0, 0, 0]))
                return Result(answer)

        old = vc._core_node
        vc._core_node = lambda key, method="execute": {"TextGenerate": Generate}.get(key)
        video = torch.stack([torch.full((64, 96, 3), i / 10) for i in range(3)])  # frame i is i/10 grey
        try:
            return vc._pose_words(video, followed, "vision model", keypoints), seen
        finally:
            vc._core_node = old

    def test_alone_the_whole_first_frame_is_asked_about(self):
        words, seen = self._ask(None)
        self.assertEqual(words, "medium shot, reclined in chair, hands resting on lap")
        self.assertIn("the person in this picture", seen["prompt"])
        self.assertEqual(seen["shape"], (1, 64, 96, 3))  # the frame as it is
        self.assertAlmostEqual(seen["corner"], 0.0, places=2)  # frame 0
        self.assertEqual(seen["sampling"], {"sampling_mode": "off"})  # the same frame gets the same words

    def test_with_others_the_person_is_boxed_on_the_first_frame_they_are_followed_on(self):
        words, seen = self._ask([None, _box(40, w=20, h=50), _box(42, w=20, h=50)])
        self.assertIn("the person in red box 1", seen["prompt"])
        self.assertEqual(seen["shape"][1], 448)  # the frame drawn with the numbered box
        self.assertAlmostEqual(seen["corner"], 0.1, places=1)  # frame 1, outside the box

    def test_never_followed_asks_nothing(self):
        words, seen = self._ask([None, None, None])
        self.assertEqual(words, "")
        self.assertEqual(seen, {})

    def test_a_model_that_cannot_answer_leaves_it_empty(self):
        words, _ = self._ask(None, fail=True)
        self.assertEqual(words, "")

    def test_the_framing_comes_first(self):
        frames = [_pose_frame(height=420), _pose_frame(ankle=900), _pose_frame(ankle=900)]
        words, seen = self._ask(None, answer="Standing upright, hands out of frame.", keypoints=frames)
        self.assertEqual(words, "seen from the chest up, standing upright, hands out of frame")
        self.assertNotIn("shot", seen["prompt"].split(":")[1].split(".")[0])  # the model is asked for the posture only
        words, _ = self._ask([None, _box(40, w=20, h=50), None], keypoints=frames)
        self.assertTrue(words.startswith("seen head to toe, "))  # frame 1, the first one followed
        words, _ = self._ask(None, fail=True, keypoints=frames)
        self.assertEqual(words, "seen from the chest up")  # no answer: the framing alone


def _face_frame(cx=300.0, top=200.0, wide=100.0, tall=120.0, sure=0.9, size=600):
    """One person whose 68 face points fill a box wide x tall, from the brows at `top` to the chin, centred on cx."""
    face = []
    for i in range(68):
        face += [cx - wide / 2 + wide * (i % 10) / 9, top + tall * (i // 10) / 6, sure]
    return {"canvas_width": size, "canvas_height": size,
            "people": [{"pose_keypoints_2d": [0.0] * 54, "face_keypoints_2d": face + [0.0] * 6}]}


class FaceArea(unittest.TestCase):
    """The followed person's face on every frame, for a face pass."""

    def test_the_oval_covers_the_face_points_and_the_forehead(self):
        cx, cy, rx, ry = face_shape(_face_frame()["people"][0])
        self.assertEqual((cx, rx), (300.0, 50.0))
        self.assertAlmostEqual(cy - ry, 200 - 0.45 * 120)  # above the brows, up to the hair line
        self.assertAlmostEqual(cy + ry, 320)  # the chin

    def test_head_points_when_the_face_points_are_missing(self):
        person = _pose_frame()["people"][0]  # nose and ears only, ears 100 apart
        for got, want in zip(face_shape(person), (300.0, 200.0, 55.0, 75.0)):
            self.assertAlmostEqual(got, want)
        self.assertIsNone(face_shape(_face_frame(sure=0.1)["people"][0]))  # unsure face points, no head points

    def test_a_missed_frame_takes_the_oval_between(self):
        frames = [_face_frame(cx=300), {"people": []}, _face_frame(cx=320)]
        track = face_track(frames, smooth=0)
        self.assertAlmostEqual(track[1][0][0], 310)
        smoothed = face_track(frames, smooth=1)
        self.assertAlmostEqual(smoothed[0][0][0], 305)  # frame 0 with frame 1
        self.assertAlmostEqual(smoothed[1][0][0], 310)

    def test_a_long_absence_stays_empty(self):
        track = face_track([_face_frame()] + [{"people": []}] * 30, gap=24, smooth=0)
        self.assertEqual(len(track[24]), 1)  # held up to 24 frames
        self.assertEqual(track[25], [])

    def test_the_mask_is_one_inside_the_oval(self):
        frames = [_face_frame(size=64, cx=32, top=24, wide=20, tall=20)] * 2
        area = vc._face_area(frames, 64, 64)
        self.assertEqual(tuple(area.shape), (2, 64, 64))
        self.assertEqual(float(area[1, 34, 32]), 1.0)
        self.assertEqual(float(area[1, 34, 5]), 0.0)
        self.assertEqual(tuple(vc._face_area(None, 64, 48).shape), (1, 64, 48))

    def test_the_node_gives_the_face_of_the_pose_it_found(self):
        node, video = vc.AusBossVideoControlNet(), torch.rand(2, 64, 64, 3)
        frames = [_face_frame(size=64, cx=32, top=24, wide=20, tall=20)] * 2
        old = vc._pose_guide
        vc._pose_guide = lambda *args, **kwargs: (torch.zeros(2, 64, 64, 3), None, True, frames)
        try:
            face = node.apply(FakeModel(), FakeModelPatch(), None, video, "pose", "light")[4]
            vc._pose_guide = lambda *args, **kwargs: (torch.zeros(2, 64, 64, 3), None, False, None)
            nobody = node.apply(FakeModel(), FakeModelPatch(), None, video, "pose", "light")[4]
        finally:
            vc._pose_guide = old
        self.assertEqual(float(face[0, 34, 32]), 1.0)
        self.assertEqual(float(nobody.sum()), 0.0)


class FaceLeak(unittest.TestCase):
    """The still check's second look: a beard, a hat or glasses on the new face that the new person's picture does
    not have turns found on, so the still is made again."""

    def _run(self, face_answers, new_person=True, fail=False, times=1):
        """Runs the pose guide on a 5-frame 64x64 clip with one person, whom typed words find nowhere. Each face
        question takes the next of `face_answers`; the picture's two come first."""
        seen = {"face questions": [], "picture reads": 0}
        answers = list(face_answers)
        questions = [question for _, question in vc.FACE_CHECKS]

        class Detect:
            @staticmethod
            def execute(model, image, threshold, class_name, max_detections):
                if image.shape[1] == 48:
                    seen["picture reads"] += 1
                    return Result([[_box(5, w=30, h=45)]])
                return Result([[_box(10, w=30)] for _ in range(image.shape[0])])

        class Extract:
            @staticmethod
            def execute(model, vae, image, batch_size, bboxes=None):
                return Result([_face_frame(size=64, cx=25, top=10, wide=16, tall=16)
                               for _ in range(image.shape[0])])

        class Draw:
            @staticmethod
            def execute(keypoints, **kwargs):
                return Result(torch.zeros(len(keypoints), 8, 8, 3))

        class Generate:
            @staticmethod
            def execute(clip, prompt, max_length, sampling_mode, image):
                if prompt in questions:
                    if fail:
                        raise ValueError("no pictures")
                    seen["face questions"].append((prompt == questions[1], tuple(image.shape)))
                    return Result(answers.pop(0) if answers else "no")
                return Result("" if "bounding box" in prompt else "0")  # nobody the words name

        nodes = {"SDPoseKeypointExtractor": Extract, "SDPoseDrawKeypoints": Draw, "RTDETR_detect": Detect,
                 "TextGenerate": Generate}
        old = vc._core_node, vc._pose_model, vc._people_model
        vc._core_node = lambda key, method="execute": nodes.get(key)
        vc._pose_model = lambda name: (None, None)
        vc._people_model = lambda: "person finder"
        picture = torch.rand(1, 48, 48, 3) if new_person else None
        printed = io.StringIO()
        try:
            with contextlib.redirect_stdout(printed):
                for _ in range(times):
                    out = vc._pose_guide(torch.rand(5, 64, 64, 3), "pose.safetensors", False, True,
                                         pose_of="left person", vision="vision model", who="the man in the hat",
                                         new_person=picture)
        finally:
            vc._core_node, vc._pose_model, vc._people_model = old
        seen["printed"] = printed.getvalue()
        return out, seen

    def test_a_beard_the_picture_does_not_have_turns_found_on(self):
        n = len(vc.FACE_CHECKS)
        (guide, followed, found, keypoints), seen = self._run(["no"] * n + ["yes"])
        self.assertTrue(found)
        self.assertIsNotNone(keypoints)  # the figure is drawn, as when the person is found
        self.assertIn("the face here has facial hair", seen["printed"])
        self.assertNotIn("not in this clip", seen["printed"])
        self.assertEqual(seen["face questions"][n], (False, (1, vc.FACE_SIZE, vc.FACE_SIZE, 3)))

    def test_glasses_the_picture_does_not_have_turn_found_on(self):
        n = len(vc.FACE_CHECKS)
        (_, _, found, _), seen = self._run(["no"] * (n + 3 * (n - 1) + 2) + ["yes"])  # the last frame's glasses
        self.assertTrue(found)
        self.assertIn("the face here has glasses", seen["printed"])

    def test_a_cap_the_picture_does_not_have_turns_found_on(self):
        n = len(vc.FACE_CHECKS)
        (_, _, found, _), seen = self._run(["no"] * (n + 3 + 3) + ["yes"])  # no beard, no mustache, a cap on frame 1
        self.assertTrue(found)
        self.assertIn("the face here has a hat or cap", seen["printed"])

    def test_a_thin_mustache_turns_found_on(self):
        n = len(vc.FACE_CHECKS)
        (_, _, found, _), seen = self._run(["no"] * (n + 3) + ["no", "yes"])  # no facial hair, a mustache on frame 2
        self.assertTrue(found)
        self.assertIn("the face here has a mustache", seen["printed"])

    def test_a_face_like_the_picture_keeps_found_off(self):
        n = len(vc.FACE_CHECKS)
        (guide, _, found, _), seen = self._run(["no"] * n)
        self.assertFalse(found)
        self.assertEqual(float(guide.abs().sum()), 0.0)
        self.assertIn("not in this clip", seen["printed"])
        self.assertEqual(len(seen["face questions"]), n + 3 * n)  # the picture, then 3 frames for each question

    def test_what_the_picture_has_is_not_a_leak(self):
        n = len(vc.FACE_CHECKS)
        (_, _, found, _), seen = self._run(["yes"] * n)  # his picture has a beard, a mustache and glasses
        self.assertFalse(found)
        self.assertEqual(len(seen["face questions"]), n)  # nothing left to look for on the frames

    def test_without_new_person_nothing_is_asked(self):
        (_, _, found, _), seen = self._run(["no"] * 3 + ["yes"], new_person=False)
        self.assertFalse(found)
        self.assertEqual(seen["face questions"], [])

    def test_a_model_that_cannot_answer_keeps_found_off(self):
        (_, _, found, _), seen = self._run([], fail=True)
        self.assertFalse(found)
        self.assertIn("could not check the face (ValueError)", seen["printed"])

    def test_the_picture_is_asked_about_once(self):
        n = len(vc.FACE_CHECKS)
        _, seen = self._run(["no"] * n, times=2)
        self.assertEqual(seen["picture reads"], 1)
        self.assertEqual(len(seen["face questions"]), n + 2 * 3 * n)

    def test_the_node_hands_new_person_to_the_pose_guide(self):
        node, video, calls = vc.AusBossVideoControlNet(), torch.rand(3, 64, 64, 3), []
        picture = torch.rand(1, 48, 48, 3)
        old = vc._pose_guide

        def guide(*args, **kwargs):
            calls.append(kwargs.get("new_person"))
            return torch.zeros(3, 64, 64, 3), None, False, None

        vc._pose_guide = guide
        try:
            node.apply(FakeModel(), FakeModelPatch(), None, video, "pose", "light", pose_of="left person",
                       new_person=picture)
            node.apply(FakeModel(), FakeModelPatch(), None, video, "pose", "light", pose_of="left person")
        finally:
            vc._pose_guide = old
        self.assertIs(calls[0], picture)
        self.assertIsNone(calls[1])

    def test_reading_yes_or_no(self):
        self.assertTrue(read_yes("Yes."))
        self.assertTrue(read_yes(" **Yes**, a short beard"))
        self.assertFalse(read_yes("no"))
        self.assertFalse(read_yes("No, clean shaven."))
        self.assertIsNone(read_yes("Not sure"))
        self.assertIsNone(read_yes(""))
        self.assertIsNone(read_yes(None))

    def test_the_face_square(self):
        self.assertEqual(face_square((32, 32, 8, 10), 64, 64), (16, 17, 48, 49))  # a bit under the centre
        self.assertEqual(face_square((5, 5, 8, 10), 64, 64), (0, 0, 32, 32))  # kept inside the frame
        self.assertEqual(face_square((32, 32, 40, 40), 64, 48), (8, 0, 56, 48))  # no bigger than the frame
        self.assertIsNone(face_square((5, 5, 1, 1), 64, 64))  # too small to ask about


class Node(unittest.TestCase):
    def setUp(self):
        self.node = vc.AusBossVideoControlNet()
        self.video = torch.rand(5, 8, 8, 3)

    def test_off_passes_model_through(self):
        model = FakeModel()
        out, guide, found, pose, face = self.node.apply(model, FakeModelPatch(), None, self.video, "off", "normal")
        self.assertEqual(pose, "")
        self.assertIs(out, model)
        self.assertEqual(tuple(face.shape), (1, 8, 8))
        self.assertEqual(float(face.sum()), 0.0)
        self.assertEqual(tuple(guide.shape), (1, 64, 64, 3))
        self.assertTrue(found)

    def test_zero_custom_strength_is_off(self):
        model = FakeModel()
        out, _, _, _, _ = self.node.apply(model, FakeModelPatch(), None, self.video, "own", "custom", custom_strength=0.0,
                                    guide_video=self.video)
        self.assertIs(out, model)

    def test_own_needs_a_guide(self):
        with self.assertRaises(ValueError) as caught:
            self.node.apply(FakeModel(), FakeModelPatch(), None, self.video, "own", "normal")
        self.assertIn("guide_video", str(caught.exception))

    def test_bad_graph_names_this_node(self):
        with self.assertRaises(ValueError) as caught:
            self.node.apply(FakeModel(), FakeModelPatch(), None, self.video, "own", "normal", curve="[[0", guide_video=self.video)
        self.assertIn("Video ControlNet", str(caught.exception))

    def test_own_guide_is_returned_and_patched(self):
        model, guide, found, _, face = self.node.apply(FakeModel(), FakeModelPatch(), None, self.video, "own", "strong",
                                              guide_video=self.video)
        self.assertTrue(torch.equal(guide, self.video))
        self.assertEqual(len(model.patches), 1)
        self.assertEqual(model.patches[0].strength, 1.3)
        self.assertTrue(found)  # only Pose for one person looks for anyone
        self.assertEqual(float(face.sum()), 0.0)  # no pose points, no face

    def _push(self, curve):
        model, _, _, _, _ = self.node.apply(FakeModel(), FakeModelPatch(), None, self.video, "own", "normal", curve=curve,
                                      guide_video=self.video)
        out = {"img": torch.zeros(10, 4)}
        model.patches[0].after_block(0, {"layout": FakeLayout()}, out)
        return out["img"][:, 0].tolist()

    def test_flat_graph_pushes_evenly(self):
        self.assertEqual(self._push("[[0, 1], [1, 1]]"), [1, 1, 0, 0, 1, 1, 1, 1, 1, 1])

    def test_graph_scales_each_video_step_and_leaves_sound(self):
        rows = self._push("[[0, 1], [1, 0]]")
        self.assertEqual(rows[:4], [1, 1, 0, 0])  # text kept, sound zeroed by ComfyUI's own rule
        video = rows[4:]
        self.assertEqual(video[0], video[1])  # two rows per step share a weight
        self.assertGreater(video[0], video[2])
        self.assertGreater(video[2], video[4])

    def test_step_is_put_back_after_a_block(self):
        self._push("[[0, 1], [1, 0]]")
        self.assertNotIn("step", vars(FakeModelPatch.model))


class ReferenceCache(unittest.TestCase):
    def test_a_new_clip_of_the_same_size_finds_its_own_person(self):
        # An all-red then an all-blue clip of one size summed the same, and the second got the first clip's crop.
        vc._REFERENCES.clear()
        reads = []
        saved = vc._people_boxes, vc.pick_start, vc.person_crop
        vc._people_boxes = lambda frames: reads.append(frames.clone()) or [[{"x": 0, "y": 0, "width": 4, "height": 4}]]
        vc.pick_start = lambda boxes, pick: (0, boxes[0][0])
        vc.person_crop = lambda picture, box: picture
        try:
            red, blue = torch.zeros(4, 16, 16, 3), torch.zeros(4, 16, 16, 3)
            red[..., 0], blue[..., 2] = 1.0, 1.0
            first = vc._reference_person(red, "biggest")
            second = vc._reference_person(blue, "biggest")
            again = vc._reference_person(blue, "biggest")
        finally:
            vc._people_boxes, vc.pick_start, vc.person_crop = saved
        self.assertEqual(len(reads), 2)
        self.assertNotEqual(first.getpixel((0, 0)), second.getpixel((0, 0)))
        self.assertIs(again, second)


if __name__ == "__main__":
    unittest.main()

