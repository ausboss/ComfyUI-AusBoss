"""Mask by Name: what it does with what SAM 3 finds, and what it says when it
finds nothing. ComfyUI's own detector is stood in for by a fake, so these run
without ComfyUI and without a model."""

from __future__ import annotations

from pathlib import Path
import sys
import types
import unittest

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes import node_mask_by_name  # noqa: E402
from nodes._mask_by_name_helpers import (  # noqa: E402
    IF_NOTHING,
    NEEDS_SAM3,
    NO_NAME,
    SEVERAL,
    SURENESS,
    clean_name,
    closer_mask,
    cut_out,
    nothing_message,
    pick,
    search_text,
    split_by_frame,
    tint_preview,
    zoom_windows,
)

H, W = 40, 60


def blob(top, left, height, width):
    mask = torch.zeros(H, W)
    mask[top:top + height, left:left + width] = 1.0
    return mask


SMALL = blob(2, 2, 6, 6)
BIG = blob(10, 20, 20, 30)


class FakeDetect:
    """Stands in for ComfyUI's SAM3_Detect: returns whatever `found` holds,
    one list of masks per picture, the way the real node does."""

    found: list = []
    calls: list = []

    @classmethod
    def execute(cls, model, image, conditioning=None, threshold=0.5, refine_iterations=2, individual_masks=False):
        cls.calls.append({"conditioning": conditioning, "threshold": threshold, "passes": refine_iterations, "individual": individual_masks})
        frames = cls.found
        stacks = [torch.stack(masks) if masks else torch.zeros(0, H, W) for masks in frames]
        boxes = [[{"x": 0, "y": 0, "width": 1, "height": 1, "score": 0.9 - 0.25 * k} for k, _ in enumerate(masks)] for masks in frames]
        return types.SimpleNamespace(result=(torch.cat(stacks, dim=0), boxes))


class FakeEncode:
    def encode(self, clip, text):
        return ([["conditioning for", clip, text]],)


def use_fake_core(testcase, found):
    FakeDetect.found = found
    FakeDetect.calls = []
    real = node_mask_by_name._core_nodes
    node_mask_by_name._core_nodes = lambda: {"SAM3_Detect": FakeDetect, "CLIPTextEncode": FakeEncode}
    testcase.addCleanup(setattr, node_mask_by_name, "_core_nodes", real)


def run(image=None, model="sam3 model", clip="sam3 clip", **overrides):
    values = {"name": "the dog", "several": SEVERAL[0], "grow": 0, "soften": 0.0, "if_nothing": IF_NOTHING[0], "preview": False, "threshold": 0.5}
    values.update(overrides)
    node = node_mask_by_name.AusBossMaskByName()
    picture = torch.rand(1, H, W, 3) if image is None else image
    return node.find(picture, model, clip, **values)


def use_fake_memory(testcase, management):
    """Stand in for comfy.model_management, which is not there in tests."""
    real = node_mask_by_name._model_management
    node_mask_by_name._model_management = lambda: management
    testcase.addCleanup(setattr, node_mask_by_name, "_model_management", real)


SAM3_CLIP = types.SimpleNamespace(patcher="sam3 text reader")


class HelperTests(unittest.TestCase):
    def test_the_name_is_tidied(self):
        self.assertEqual(clean_name("  the   red\n jacket "), "the red jacket")
        self.assertEqual(clean_name(None), "")
        self.assertEqual(len(clean_name("x" * 900)), 200)

    def test_every_name_asks_sam3_for_several_matches(self):
        # ComfyUI's SAM 3 text reader returns one match per name unless the
        # name ends in ":N"; without it only one of two scarves comes back.
        self.assertEqual(search_text("the scarves"), "the scarves:16")
        self.assertEqual(search_text(" the hat ,  the bag "), "the hat:16, the bag:16")
        self.assertEqual(search_text("the dog:2, the cat"), "the dog:2, the cat:16")
        self.assertEqual(search_text("(the dog)"), "the dog:16")
        self.assertEqual(search_text("the dog:"), "the dog:16")
        self.assertEqual(search_text("the dog", 4), "the dog:4")
        self.assertEqual(search_text(" , "), "")

    def test_the_default_sureness_is_above_comfyuis(self):
        self.assertEqual(SURENESS, 0.7)
        spec = node_mask_by_name.AusBossMaskByName.INPUT_TYPES()["optional"]["threshold"][1]
        self.assertEqual(spec["default"], SURENESS)

    def test_the_messages_are_plain_and_ascii(self):
        text = nothing_message("the hat")
        self.assertIn('nothing called "the hat" was found', text)
        self.assertIn("Sureness", text)
        for message in (text, NO_NAME, NEEDS_SAM3):
            message.encode("ascii")  # raised into consoles that may be cp1252

    def test_the_stack_is_cut_back_into_pictures(self):
        stack = torch.stack([SMALL, BIG, SMALL])
        first, second, third = split_by_frame(stack, [2, 0, 1])
        self.assertEqual([int(first.shape[0]), int(second.shape[0]), int(third.shape[0])], [2, 0, 1])
        self.assertTrue(torch.equal(third[0], SMALL))
        with self.assertRaises(ValueError):
            split_by_frame(stack, [1, 1])
        with self.assertRaises(ValueError):
            split_by_frame(torch.zeros(H, W), [1])

    def test_all_of_them_joins_and_the_biggest_keeps_one(self):
        both = torch.stack([SMALL, BIG])
        self.assertTrue(torch.equal(pick(both, "all of them"), torch.maximum(SMALL, BIG)))
        self.assertTrue(torch.equal(pick(both, "the biggest"), BIG))
        self.assertTrue(torch.equal(pick(torch.stack([BIG, SMALL]), "the biggest"), BIG))
        self.assertTrue(torch.equal(pick(SMALL.unsqueeze(0), "the biggest"), SMALL))
        nothing = pick(torch.zeros(0, H, W), "all of them")
        self.assertEqual(tuple(nothing.shape), (H, W))
        self.assertEqual(float(nothing.sum()), 0.0)

    def test_the_cut_out_carries_the_mask_as_its_see_through_channel(self):
        image = torch.rand(2, H, W, 3)
        cut = cut_out(image, torch.stack([SMALL, BIG]))
        self.assertEqual(tuple(cut.shape), (2, H, W, 4))
        self.assertTrue(torch.equal(cut[..., :3], image))
        self.assertTrue(torch.equal(cut[1, ..., 3], BIG))
        # One mask for several pictures is used for each.
        self.assertTrue(torch.equal(cut_out(image, BIG.unsqueeze(0))[1, ..., 3], BIG))
        # A picture that already has a see-through channel keeps only its colour.
        self.assertEqual(tuple(cut_out(torch.rand(1, H, W, 4), BIG.unsqueeze(0)).shape), (1, H, W, 4))

    def test_the_preview_tints_only_what_was_found(self):
        image = torch.full((2, H, W, 3), 0.5)
        shown = tint_preview(image, torch.stack([BIG, SMALL]))
        self.assertEqual(tuple(shown.shape), (1, H, W, 3), "the first picture only")
        self.assertTrue(torch.allclose(shown[0, 0, 0], torch.tensor([0.5, 0.5, 0.5])), "far from the thing: untouched")
        inside = shown[0, 20, 35]
        self.assertGreater(float(inside[1]), 0.6)
        self.assertLess(float(inside[0]), 0.3)
        self.assertTrue(torch.allclose(shown[0, 10, 35], torch.tensor([0.47, 1.0, 0.94])), "its edge is outlined")
        untouched = tint_preview(image, torch.zeros(1, H, W))
        self.assertTrue(torch.allclose(untouched, image[:1]))


class NodeTests(unittest.TestCase):
    def test_it_asks_comfyui_for_every_match_and_returns_mask_cut_out_and_count(self):
        use_fake_core(self, [[SMALL, BIG]])
        out = run(threshold=0.3)
        mask, cut, found = out["result"]
        self.assertEqual(found, 2)
        self.assertTrue(torch.equal(mask[0], torch.maximum(SMALL, BIG)))
        self.assertEqual(tuple(cut.shape), (1, H, W, 4))
        self.assertEqual(out["ui"], {"ausboss_mask_by_name": [{"found": 2, "name": "the dog", "sure": [0.9, 0.65]}]})
        call = FakeDetect.calls[0]
        self.assertEqual(call["conditioning"], [["conditioning for", "sam3 clip", "the dog:16"]])
        self.assertEqual((call["threshold"], call["passes"], call["individual"]), (0.3, 2, True))

    def test_the_biggest_keeps_one_thing(self):
        use_fake_core(self, [[SMALL, BIG]])
        mask, _cut, found = run(several="the biggest")["result"]
        self.assertTrue(torch.equal(mask[0], BIG))
        self.assertEqual(found, 2, "the count is what matched, not what was kept")

    def test_nothing_found_stops_the_run_with_a_plain_message(self):
        use_fake_core(self, [[]])
        with self.assertRaises(RuntimeError) as stopped:
            run(name="  the   hat ")
        self.assertEqual(str(stopped.exception), nothing_message("the hat"))

    def test_nothing_found_can_pass_an_empty_mask_on_instead(self):
        use_fake_core(self, [[]])
        out = run(if_nothing="empty mask")
        mask, cut, found = out["result"]
        self.assertEqual((found, float(mask.sum()), tuple(mask.shape)), (0, 0.0, (1, H, W)))
        self.assertEqual(float(cut[..., 3].sum()), 0.0)
        self.assertEqual(out["ui"]["ausboss_mask_by_name"], [{"found": 0, "name": "the dog", "sure": []}])

    def test_a_batch_stops_only_when_no_picture_has_it(self):
        use_fake_core(self, [[], [BIG]])
        mask, _cut, found = run(image=torch.rand(2, H, W, 3))["result"]
        self.assertEqual(tuple(mask.shape), (2, H, W))
        self.assertEqual((found, float(mask[0].sum())), (0, 0.0))
        self.assertTrue(torch.equal(mask[1], BIG))
        use_fake_core(self, [[], []])
        with self.assertRaises(RuntimeError):
            run(image=torch.rand(2, H, W, 3))

    def test_a_clip_is_searched_without_the_edge_passes(self):
        # The passes read a crop around every match as a new picture, two times: on a 4.5 s clip the
        # lips, eyes and eyebrows took 53 s with them and 16 s without, and the masks matched 99.7 %
        # (SAM 3 Detect adds its cleaned edge to the rough mask, so the rough one is nearly all of it).
        use_fake_core(self, [[BIG], [BIG], [BIG]])
        run(image=torch.rand(3, H, W, 3))
        self.assertEqual(FakeDetect.calls[0]["passes"], 0)
        use_fake_core(self, [[BIG]])
        run()
        self.assertEqual(FakeDetect.calls[0]["passes"], 2, "one picture keeps them: there they cost a moment")

    def test_an_empty_name_is_asked_for_before_any_search(self):
        use_fake_core(self, [[BIG]])
        with self.assertRaises(ValueError) as asked:
            run(name="   ")
        self.assertEqual(str(asked.exception), NO_NAME)
        self.assertEqual(FakeDetect.calls, [])

    def test_grow_reaches_past_the_edge_and_soften_blurs_it(self):
        use_fake_core(self, [[BIG]])
        grown = run(grow=3)["result"][0][0]
        self.assertEqual(float(grown[8, 30]), 1.0, "two pixels above the thing is now inside")
        self.assertEqual(float(grown[5, 30]), 0.0)
        soft = run(soften=3.0)["result"][0][0]
        self.assertTrue(0.05 < float(soft[10, 35]) < 0.95, "the edge is no longer hard")
        exact = run()["result"][0][0]
        self.assertTrue(torch.equal(exact, BIG), "0 and 0 keep the outline SAM 3 found")

    def test_fill_holes_closes_gaps_inside_the_thing_and_adds_nothing_outside(self):
        holed = BIG.clone()
        holed[17:23, 30:40] = 0.0
        use_fake_core(self, [[holed]])
        plain = run()["result"][0][0]
        self.assertEqual(float(plain[20, 35]), 0.0, "off keeps the gap SAM 3 left")
        filled = run(fill_holes=True)["result"][0][0]
        self.assertTrue(torch.equal(filled, BIG), "on gives the solid shape")
        spec = node_mask_by_name.AusBossMaskByName.INPUT_TYPES()["optional"]["fill_holes"][1]
        self.assertIs(spec["default"], False)

    def test_free_vram_unloads_sam3_and_its_text_reader_and_only_when_asked(self):
        unloaded = []
        use_fake_memory(self, types.SimpleNamespace(unload_model_and_clones=unloaded.append))
        use_fake_core(self, [[BIG]])
        run(clip=SAM3_CLIP)
        self.assertEqual(unloaded, [], "off by default: SAM 3 stays loaded for the next search")
        mask = run(clip=SAM3_CLIP, free_vram=True)["result"][0]
        self.assertEqual(unloaded, ["sam3 model", "sam3 text reader"], "only the two it was given")
        self.assertTrue(torch.equal(mask[0], BIG), "the mask is what it was")
        spec = node_mask_by_name.AusBossMaskByName.INPUT_TYPES()["optional"]["free_vram"][1]
        self.assertIs(spec["default"], False)

    def test_free_vram_also_unloads_when_the_run_stops(self):
        unloaded = []
        use_fake_memory(self, types.SimpleNamespace(unload_model_and_clones=unloaded.append))
        use_fake_core(self, [[]])
        with self.assertRaises(RuntimeError):
            run(clip=SAM3_CLIP, free_vram=True)
        self.assertEqual(unloaded, ["sam3 model", "sam3 text reader"])

    def test_free_vram_never_fails_a_run(self):
        use_fake_core(self, [[BIG]])
        # A ComfyUI without that function, and no ComfyUI at all.
        for management in (types.SimpleNamespace(), None):
            use_fake_memory(self, management)
            self.assertTrue(torch.equal(run(clip=SAM3_CLIP, free_vram=True)["result"][0][0], BIG))

        def refuses(_patcher):
            raise RuntimeError("cannot unload")

        use_fake_memory(self, types.SimpleNamespace(unload_model_and_clones=refuses))
        self.assertTrue(torch.equal(run(clip=SAM3_CLIP, free_vram=True)["result"][0][0], BIG))

    def test_without_comfyuis_sam3_it_says_what_it_needs(self):
        real = node_mask_by_name._core_nodes
        node_mask_by_name._core_nodes = lambda: {}
        self.addCleanup(setattr, node_mask_by_name, "_core_nodes", real)
        with self.assertRaises(RuntimeError) as needs:
            run()
        self.assertEqual(str(needs.exception), NEEDS_SAM3)

    def test_a_model_that_is_not_sam3_gets_wiring_advice_not_a_stack_trace(self):
        class Broken(FakeDetect):
            @classmethod
            def execute(cls, **_kwargs):
                raise AttributeError("'Flux' object has no attribute 'forward_segment'")

        real = node_mask_by_name._core_nodes
        node_mask_by_name._core_nodes = lambda: {"SAM3_Detect": Broken, "CLIPTextEncode": FakeEncode}
        self.addCleanup(setattr, node_mask_by_name, "_core_nodes", real)
        with self.assertRaises(RuntimeError) as advice:
            run()
        self.assertIn("Load Checkpoint that loads the SAM 3 file", str(advice.exception))
        self.assertIn("forward_segment", str(advice.exception))

    def test_a_stop_by_the_user_and_a_full_gpu_are_passed_on_as_they_are(self):
        class InterruptProcessingException(Exception):
            pass

        for error in (InterruptProcessingException(), RuntimeError("CUDA out of memory")):
            class Raises(FakeDetect):
                @classmethod
                def execute(cls, **_kwargs):
                    raise error

            real = node_mask_by_name._core_nodes
            node_mask_by_name._core_nodes = lambda: {"SAM3_Detect": Raises, "CLIPTextEncode": FakeEncode}
            try:
                with self.assertRaises(type(error)) as passed:
                    run()
                self.assertIs(passed.exception, error)
            finally:
                node_mask_by_name._core_nodes = real

    def test_it_is_an_output_node_so_it_can_run_on_its_own(self):
        self.assertIs(node_mask_by_name.AusBossMaskByName.OUTPUT_NODE, True)
        self.assertEqual(node_mask_by_name.AusBossMaskByName.RETURN_NAMES, ("mask", "cut_out", "found"))


class ZoomDetect:
    """A detector that sees more up close: `first` is what it finds in the
    whole 400 x 600 picture, `close(height, width)` in a cut-out."""

    first: list = []
    close = None
    calls: list = []

    @classmethod
    def execute(cls, model, image, conditioning=None, threshold=0.5, refine_iterations=2, individual_masks=False):
        size = tuple(image.shape[1:3])
        cls.calls.append(size)
        masks = cls.first if size == (400, 600) else cls.close(*size)
        stack = torch.stack(masks) if masks else torch.zeros(0, *size)
        return types.SimpleNamespace(result=(stack, [[{"score": 0.8} for _ in masks]]))


def area(height, width, top, left, tall, wide):
    mask = torch.zeros(height, width)
    mask[top:top + tall, left:left + wide] = 1.0
    return mask


def up(height, width, top, left, tall, wide):
    """An area said in a 120-pixel window's pixels, at the size it is read."""
    s = height / 120
    return area(height, width, round(top * s), round(left * s), round(tall * s), round(wide * s))


class ZoomTests(unittest.TestCase):
    def use(self, first, close):
        ZoomDetect.first, ZoomDetect.close, ZoomDetect.calls = first, staticmethod(close), []
        real = node_mask_by_name._core_nodes
        node_mask_by_name._core_nodes = lambda: {"SAM3_Detect": ZoomDetect, "CLIPTextEncode": FakeEncode}
        self.addCleanup(setattr, node_mask_by_name, "_core_nodes", real)

    def search(self, **overrides):
        return run(image=torch.rand(1, 400, 600, 3), **overrides)["result"]

    def test_a_small_thing_gets_a_square_window_around_it_inside_the_picture(self):
        ((box, members),) = zoom_windows(area(400, 600, 200, 300, 20, 40).unsqueeze(0))
        self.assertEqual(members, [0])
        self.assertEqual(box, (260, 150, 380, 270))  # three times the longer side
        ((box, _),) = zoom_windows(area(400, 600, 0, 580, 10, 20).unsqueeze(0))
        self.assertEqual(box, (540, 0, 600, 60))  # moved in, not cut off

    def test_things_side_by_side_share_a_window_and_far_ones_do_not(self):
        upper, lower = area(400, 600, 200, 300, 10, 40), area(400, 600, 211, 300, 10, 40)
        far = area(400, 600, 20, 20, 10, 40)
        windows = zoom_windows(torch.stack([upper, far, lower]))
        self.assertEqual(sorted(members for _, members in windows), [[0, 2], [1]])

    def test_a_big_thing_is_not_looked_at_again(self):
        self.assertEqual(zoom_windows(area(400, 600, 50, 50, 300, 300).unsqueeze(0)), [])
        self.assertEqual(zoom_windows(torch.zeros(0, 400, 600)), [])
        self.assertEqual(zoom_windows(torch.zeros(1, 400, 600)), [])

    def test_off_searches_once(self):
        self.use([area(400, 600, 200, 300, 20, 40)], lambda h, w: self.fail("looked twice"))
        self.search()
        self.assertEqual(ZoomDetect.calls, [(400, 600)])

    def test_zoom_in_takes_the_closer_mask_and_puts_it_back_in_place(self):
        # The first look finds only the upper lip; up close it is both.
        self.use([area(400, 600, 200, 300, 10, 40)], lambda h, w: [up(h, w, 55, 40, 22, 40)])
        mask, _, found = self.search(zoom_in=True)
        self.assertEqual(ZoomDetect.calls, [(400, 600), (1008, 1008)])
        self.assertEqual(found, 1)
        # 8.4 fine rows to a pixel: a row next to the edge may carry a trace.
        self.assertLess(float((mask[0] - area(400, 600, 200, 300, 22, 40)).abs().max()), 0.15)

    def test_an_edge_between_two_pixels_comes_back_smooth(self):
        # Half a pixel further down than the picture can hold.
        self.use([area(400, 600, 200, 300, 20, 40)], lambda h, w: [area(h, w, 420, 336, 172, 336)])
        mask = self.search(zoom_in=True)[0][0]
        self.assertAlmostEqual(float(mask[220, 320]), 172 / 8.4 - 20, delta=0.1)
        self.assertEqual(float(mask[210, 320]), 1.0)
        self.assertEqual(float(mask[222, 320]), 0.0)

    def test_a_second_look_that_finds_nothing_keeps_the_first(self):
        first = area(400, 600, 200, 300, 20, 40)
        for close in (lambda h, w: [], lambda h, w: [up(h, w, 0, 0, 10, 10)], lambda h, w: [up(h, w, 55, 50, 3, 3)]):
            self.use([first], close)
            self.assertTrue(torch.equal(self.search(zoom_in=True)[0][0], first))

    def test_the_biggest_stays_one_thing(self):
        big, small = area(400, 600, 200, 300, 20, 40), area(400, 600, 20, 20, 10, 10)
        self.use([small, big], lambda h, w: [up(h, w, 50, 40, 20, 40), up(h, w, 71, 40, 12, 40)])
        mask = self.search(zoom_in=True, several="the biggest")[0]
        self.assertLess(float((mask[0] - big).abs().max()), 0.05)

    def test_a_crack_between_two_parts_is_closed_and_a_real_opening_stays(self):
        old = area(100, 100, 40, 30, 20, 40)
        parts = torch.stack([area(100, 100, 40, 30, 9, 40), area(100, 100, 50, 30, 10, 40)])
        self.assertTrue(torch.equal(closer_mask(parts, old, one=False), old))
        ring = area(100, 100, 36, 30, 28, 40) - area(100, 100, 45, 40, 10, 20)
        kept = closer_mask(ring.unsqueeze(0), area(100, 100, 36, 30, 28, 40), one=False)
        self.assertEqual(float(kept[50, 50]), 0.0)

    def test_the_switch_is_last_and_off(self):
        optional = node_mask_by_name.AusBossMaskByName.INPUT_TYPES()["optional"]
        self.assertEqual(list(optional)[-1], "zoom_in")
        self.assertIs(optional["zoom_in"][1]["default"], False)


if __name__ == "__main__":
    unittest.main()
