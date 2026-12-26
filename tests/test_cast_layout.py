"""Cast Canvas's pure parts: reading the canvas, the three prompt styles, weight maps,
token ranges, prompt sets and trimming a saved file to its own prompt."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

import torch

from nodes._cast_layout import (
    PERSON, THING, WORDS, box_cover, moss_prompt, read_cast, share_out, tag_prompt, token_spans, where,
    words_prompt,
)
from nodes._prompt_sets_helpers import join_set, own_prompt, split_sets
from nodes._text_lines_helpers import split_items


def canvas(*boxes, overlaps=(), scene_loras=(), scope="everywhere"):
    raw = []
    for n, b in enumerate(boxes, 1):
        entry = {"id": "b%d" % n, "kind": PERSON, "caption": "", "x": 0, "y": 0, "w": 0.5, "h": 0.5}
        entry.update(b)
        raw.append(entry)
    return json.dumps({"boxes": raw, "overlaps": list(overlaps), "scene_loras": list(scene_loras),
                       "scene_scope": scope})


def span_text(text, span):
    return text.encode("utf-8")[span[0]:span[1]].decode("utf-8")


class ReadCastTests(unittest.TestCase):
    def test_boxes_keep_order_and_numbers_skip_disabled_ones(self):
        cast = read_cast(canvas({"caption": "a"}, {"caption": "b", "on": False}, {"caption": "c", "kind": "bogus"}))
        self.assertEqual([b.caption for b in cast.boxes], ["a", "c"])
        self.assertEqual([b.number for b in cast.boxes], [1, 3])
        self.assertEqual(cast.boxes[1].kind, THING)

    def test_boxes_are_clamped_and_empty_ones_dropped(self):
        cast = read_cast(canvas({"x": -0.2, "y": 0.9, "w": 0.5, "h": 0.5}, {"x": 1.2, "w": 0.3}))
        self.assertEqual(len(cast.boxes), 1)
        self.assertEqual(cast.boxes[0].rect, (0.0, 0.9, 0.3, 1.0))

    def test_loras_that_are_off_unnamed_or_zero_are_left_out(self):
        loras = [{"name": "a.safetensors", "strength": 0.8}, {"name": "b.safetensors", "on": False},
                 {"name": "None"}, {"name": "c.safetensors", "strength": 0}, {"name": "d.safetensors", "strength": "x"}]
        box = read_cast(canvas({"loras": loras})).boxes[0]
        self.assertEqual([(p.name, p.strength) for p in box.loras], [("a.safetensors", 0.8), ("d.safetensors", 1.0)])

    def test_overlap_choice_and_scene_scope(self):
        cast = read_cast(canvas({}, {"kind": THING}, overlaps=[{"a": "b1", "b": "b2", "owner": "b2"},
                                                                {"a": "b1", "b": "zz", "owner": "b1"}],
                                scope="outside"))
        self.assertEqual(cast.chosen, {frozenset((0, 1)): 1})
        self.assertTrue(cast.scene_outside)
        self.assertTrue(cast.takes_part(1))  # a plain object chosen for an overlap takes part

    def test_empty_canvas(self):
        self.assertEqual(read_cast("").boxes, [])
        self.assertEqual(read_cast(None).boxes, [])

    def test_winner(self):
        cast = read_cast(canvas({"kind": THING}, {"kind": THING}, {"kind": PERSON}))
        self.assertEqual(cast.winner(0, 1), 1)  # front one
        self.assertEqual(cast.winner(2, 0), 2)  # the person holds ground
        self.assertFalse(cast.takes_part(0))


class PixelEdgeTests(unittest.TestCase):
    def test_edges_round_outward_without_float_noise(self):
        box = read_cast(canvas({"x": 0.1, "y": 0.2, "w": 0.2, "h": 0.1})).boxes[0]
        self.assertEqual(box.pixels(1000, 1000), (100, 200, 300, 300))
        box = read_cast(canvas({"x": 0.1234, "y": 0, "w": 0.5, "h": 1})).boxes[0]
        self.assertEqual(box.pixels(1000, 800), (123, 0, 624, 800))


class PromptTests(unittest.TestCase):
    def setUp(self):
        self.cast = read_cast(canvas(
            {"caption": "A tall man in a coat.", "x": 0.0, "y": 0.0, "w": 0.5, "h": 1.0},
            {"caption": "A café sign.", "kind": WORDS, "words": "OPEN", "x": 0.6, "y": 0.05, "w": 0.3, "h": 0.2},
        ))

    def test_moss_layout_prompt(self):
        text, spans, scene = moss_prompt(self.cast, "A street.", 1024, 768)
        data = json.loads(text)
        self.assertEqual(data["summary"]["caption"], "A street.")
        self.assertEqual(data["bbox_coord_space"], "abs_centralized")
        self.assertEqual(data["bbox_format"], "yxyx")
        first, second = data["items"]
        self.assertEqual(first["label"], "character")
        self.assertEqual(first["bbox"], [-384, -512, 384, 0])
        self.assertEqual(second["text"], "OPEN")
        self.assertEqual(json.loads(span_text(text, spans[0])), first)
        self.assertEqual(json.loads(span_text(text, spans[1])), second)
        self.assertEqual(json.loads(span_text(text, scene))["caption"], "A street.")

    def test_moss_without_boxes_is_the_scene(self):
        self.assertEqual(moss_prompt(read_cast(""), " A street. ", 64, 64), ("A street.", [], (0, 9)))

    def test_moss_prompt_is_unchanged_when_nothing_new_is_set(self):
        text, _, _ = moss_prompt(self.cast, "A street.", 1024, 768)
        self.assertEqual(text, (
            '{"summary":{"canvas":"single","caption":"A street."},"items":['
            '{"label":"character","caption":"A tall man in a coat.","bbox":[-384,-512,384,0]},'
            '{"label":"text","caption":"A café sign.","text":"OPEN","bbox":[-346,102,-192,410]}],'
            '"bbox_coord_space":"abs_centralized","bbox_format":"yxyx"}'))
        empty = json.loads(canvas({"caption": "A tall man in a coat.", "tags": [], "palette": []}))
        empty.update(summary={"canvas": "single", "meta": [], "palette": [" "]})
        plain = canvas({"caption": "A tall man in a coat."})
        self.assertEqual(moss_prompt(read_cast(json.dumps(empty)), "A street.", 1024, 768),
                         moss_prompt(read_cast(plain), "A street.", 1024, 768))

    def test_moss_canvas_medium_colors_and_tags(self):
        raw = json.loads(canvas({"caption": "A man.", "tags": ["café", " ", 3], "palette": ["#ff8800", "teal"]},
                                {"caption": "A dog.", "kind": THING}))
        raw.update(summary={"canvas": "multi_panel", "meta": ["comic", " ink "], "palette": ["#112233"]})
        text, spans, scene = moss_prompt(read_cast(json.dumps(raw)), "A page.", 1024, 768)
        data = json.loads(text)
        self.assertEqual(data["summary"], {"meta": ["comic", "ink"], "canvas": "multi_panel", "caption": "A page.",
                                           "palette": ["#112233"]})
        self.assertEqual(data["items"][0]["tags"], ["café"])
        self.assertEqual(data["items"][0]["palette"], ["#ff8800", "teal"])
        self.assertEqual(set(data["items"][1]), {"label", "caption", "bbox"})
        # the new words belong to the box, or the scene, they were typed for
        self.assertEqual([json.loads(span_text(text, s)) for s in spans], data["items"])
        self.assertEqual(json.loads(span_text(text, scene)), data["summary"])

    def test_moss_canvas_it_does_not_know_is_single(self):
        for value in ("grid", None, ["collage"], 3):
            raw = json.loads(canvas({"caption": "A man."}))
            raw["summary"] = {"canvas": value}
            self.assertEqual(json.loads(moss_prompt(read_cast(raw), "", 512, 512)[0])["summary"]["canvas"], "single")
        raw["summary"] = {"canvas": "collage"}
        self.assertEqual(json.loads(moss_prompt(read_cast(raw), "", 512, 512)[0])["summary"]["canvas"], "collage")
        raw["summary"] = "collage"
        self.assertEqual(json.loads(moss_prompt(read_cast(raw), "", 512, 512)[0])["summary"]["canvas"], "single")

    def test_words_prompt(self):
        text, spans, scene = words_prompt(self.cast, "A street.")
        self.assertEqual(text.split("\n"), [
            "A street.",
            "On the left: A tall man in a coat.",
            'At the top on the right, the text "OPEN". A café sign.',
        ])
        self.assertEqual(span_text(text, spans[0]), "On the left: A tall man in a coat.")
        self.assertEqual(span_text(text, scene), "A street.")

    def test_tag_prompt(self):
        text, spans, _ = tag_prompt(self.cast, "A  street.", 1000, 500)
        self.assertEqual(text.split("\n"), [
            "A street.",
            "pe[0,0,500,1000] A tall man in a coat.",
            't[600,50,900,250]"OPEN" A café sign.',
        ])
        self.assertEqual(span_text(text, spans[1]), 't[600,50,900,250]"OPEN" A café sign.')

    def test_where(self):
        self.assertEqual(where((0.0, 0.0, 0.2, 1.0)), "on the far left")
        self.assertEqual(where((0.45, 0.0, 0.55, 1.0)), "in the middle")
        self.assertEqual(where((0.8, 0.0, 1.0, 1.0)), "on the far right")
        self.assertEqual(where((0.0, 0.0, 0.9, 0.2)), "at the top in the middle")
        self.assertEqual(where((0.6, 0.8, 0.8, 1.0)), "at the bottom on the right")


class WeightMapTests(unittest.TestCase):
    def test_cover_counts_the_share_of_each_cell(self):
        box = read_cast(canvas({"x": 0.0, "y": 0.0, "w": 0.375, "h": 1.0})).boxes[0]
        cover = box_cover(box, 64, 64, 4, 4)
        self.assertTrue(torch.allclose(cover[0], torch.tensor([1.0, 0.5, 0.0, 0.0])))

    def test_soft_edges_fade_but_picture_borders_stay_hard(self):
        box = read_cast(canvas({"x": 0.0, "y": 0.0, "w": 0.5, "h": 1.0})).boxes[0]
        cover = box_cover(box, 64, 64, 8, 8, soft=16)
        self.assertEqual(float(cover[0, 0]), 1.0)
        self.assertTrue(0 < float(cover[0, 4]) < 1)

    def test_overlap_goes_to_one_box(self):
        cast = read_cast(canvas({"x": 0.0, "y": 0.0, "w": 0.75, "h": 1.0}, {"x": 0.25, "y": 0.0, "w": 0.75, "h": 1.0}))
        weights, open_area = share_out(cast, 64, 64, 4, 4)
        self.assertEqual(weights[:, 0].tolist(), [[1, 0, 0, 0], [0, 1, 1, 1]])
        self.assertEqual(float(open_area.sum()), 0.0)
        self.assertLessEqual(float(weights.sum(0).max()), 1.0)

    def test_chosen_owner_keeps_the_overlap(self):
        cast = read_cast(canvas({"x": 0.0, "y": 0.0, "w": 0.75, "h": 1.0}, {"x": 0.25, "y": 0.0, "w": 0.75, "h": 1.0},
                                overlaps=[{"a": "b1", "b": "b2", "owner": "b1"}]))
        weights, _ = share_out(cast, 64, 64, 4, 4)
        self.assertEqual(weights[:, 0].tolist(), [[1, 1, 1, 0], [0, 0, 0, 1]])

    def test_found_body_replaces_the_box_and_beats_an_unfound_person(self):
        cast = read_cast(canvas({"x": 0.0, "y": 0.0, "w": 0.5, "h": 1.0}, {"x": 0.5, "y": 0.0, "w": 0.5, "h": 1.0}))
        body = torch.zeros(4, 4)
        body[:, 1:3] = 1  # box 1's body reaches into box 2
        weights, open_area = share_out(cast, 64, 64, 4, 4, bodies={0: body})
        self.assertEqual(weights[0, 0].tolist(), [0, 1, 1, 0])
        self.assertEqual(weights[1, 0].tolist(), [0, 0, 0, 1])
        self.assertEqual(open_area[0].tolist(), [1, 0, 0, 0])

    def test_plain_object_takes_no_share(self):
        cast = read_cast(canvas({"kind": THING}))
        weights, open_area = share_out(cast, 64, 64, 4, 4)
        self.assertEqual(float(weights.sum()), 0.0)
        self.assertEqual(float(open_area.sum()), 16.0)


class TokenSpanTests(unittest.TestCase):
    def test_spans_map_to_tokens(self):
        # tokens of 3, 2, 4, 1 bytes; the prompt starts 1 byte in
        self.assertEqual(token_spans([3, 2, 4, 1], 1, [(0, 4), (4, 9), (20, 30)]), [(0, 2), (2, 4), (0, 0)])

    def test_token_crossing_an_edge_goes_to_the_larger_side(self):
        self.assertEqual(token_spans([4], 0, [(0, 3)]), [(0, 1)])
        self.assertEqual(token_spans([4], 0, [(0, 2)]), [(0, 0)])


class PromptSetTests(unittest.TestCase):
    def test_split_sets(self):
        text = "a park\n---\nbox one\n---\n\n===\n\nnext\r\n----\nonly one\n===\n"
        self.assertEqual(split_sets(text), [["a park", "box one", "", ""], ["next", "only one", "", ""]])
        self.assertEqual(join_set(["a park", "box one", "", ""]), "a park\n---\nbox one")

    def test_too_many_parts_is_an_error(self):
        with self.assertRaises(ValueError):
            split_sets("a\n---\nb\n---\nc\n---\nd\n---\ne")


class OwnPromptTests(unittest.TestCase):
    def graph(self, class_type, text, extra=None):
        inputs = {"text": text}
        inputs.update(extra or {})
        prompt = {"3": {"class_type": class_type, "inputs": inputs},
                  "9": {"class_type": "AUSBOSS_NODES_SaveImage", "inputs": {"prompt_number": ["3", 4]}}}
        workflow = {"nodes": [{"id": 3, "widgets_values": [text, "none"],
                               "widgets_values_named": {"text": text, "file": "none"}}]}
        return prompt, workflow

    def test_prompt_sets_keep_only_the_runs_own_set(self):
        text = "one\n---\nA\n===\ntwo\n---\nB"
        prompt, workflow = self.graph("AUSBOSS_NODES_CastPromptSets", text)
        new_prompt, new_workflow = own_prompt(prompt, workflow, "9", 2, split_items)
        self.assertEqual(new_prompt["3"]["inputs"]["text"], "two\n---\nB")
        self.assertEqual(new_workflow["nodes"][0]["widgets_values"][0], "two\n---\nB")
        self.assertEqual(new_workflow["nodes"][0]["widgets_values_named"]["text"], "two\n---\nB")
        self.assertEqual(prompt["3"]["inputs"]["text"], text)  # the run's own graph is left alone

    def test_prompt_sets_from_a_file_write_the_set_and_clear_the_file(self):
        prompt, workflow = self.graph("AUSBOSS_NODES_CastPromptSets", "typed", {"file": "sets.txt"})
        workflow["nodes"][0]["widgets_values"] = ["typed", "sets.txt"]
        workflow["nodes"][0]["widgets_values_named"] = {"text": "typed", "file": "sets.txt"}
        read = {"sets.txt": "one\n===\ntwo"}.get
        new_prompt, new_workflow = own_prompt(prompt, workflow, "9", 2, split_items, read)
        self.assertEqual(new_prompt["3"]["inputs"], {"text": "two", "file": "none"})
        self.assertEqual(new_workflow["nodes"][0]["widgets_values"], ["two", "none"])
        # without a reader a file set is left whole
        untouched, _ = own_prompt(prompt, workflow, "9", 2, split_items)
        self.assertEqual(untouched["3"]["inputs"]["text"], "typed")

    def test_text_lines_from_a_file_write_the_line_and_clear_the_file(self):
        prompt, workflow = self.graph("AUSBOSS_NODES_TextLines", "typed",
                                      {"split": "--- line", "remove_numbering": True, "limit": 0, "file": "list.txt"})
        workflow["nodes"][0]["widgets_values"] = ["typed", "--- line", True, 0, "list.txt"]
        workflow["nodes"][0]["widgets_values_named"] = {"text": "typed", "split": "--- line", "remove_numbering": True,
                                                        "limit": 0, "file": "list.txt"}
        read = {"list.txt": "first\n---\nsecond, two lines\nlong\n---\nthird"}.get
        new_prompt, new_workflow = own_prompt(prompt, workflow, "9", 2, split_items, read)
        self.assertEqual(new_prompt["3"]["inputs"]["text"], "second, two lines\nlong")
        self.assertEqual(new_prompt["3"]["inputs"]["file"], "none")
        self.assertEqual(new_workflow["nodes"][0]["widgets_values"], ["second, two lines\nlong", "--- line", True, 0, "none"])
        self.assertEqual(new_workflow["nodes"][0]["widgets_values_named"]["file"], "none")

    def test_text_lines(self):
        prompt, workflow = self.graph("AUSBOSS_NODES_TextLines", "a\nb\nc", {"split": "each line", "limit": 2})
        new_prompt, _ = own_prompt(prompt, workflow, "9", 2, split_items)
        self.assertEqual(new_prompt["3"]["inputs"]["text"], "b")
        self.assertEqual(new_prompt["3"]["inputs"]["limit"], 0)

    def test_a_number_through_another_node_finds_its_list_upstream(self):
        text = "one\n===\ntwo"
        prompt, workflow = self.graph("AUSBOSS_NODES_CastPromptSets", text)
        prompt["5"] = {"class_type": "AUSBOSS_NODES_MathExpression", "inputs": {"a": ["3", 4], "expression": "a"}}
        prompt["6"] = {"class_type": "AUSBOSS_NODES_TextLines", "inputs": {"text": "x\ny", "split": "each line"}}
        prompt["9"]["inputs"]["prompt_number"] = ["5", 0]
        new_prompt, _ = own_prompt(prompt, workflow, "9", 2, split_items)
        self.assertEqual(new_prompt["3"]["inputs"]["text"], "two")
        self.assertEqual(new_prompt["6"]["inputs"]["text"], "x\ny")  # not upstream: left whole

    def test_a_number_with_no_list_upstream_trims_every_list(self):
        prompt, workflow = self.graph("AUSBOSS_NODES_CastPromptSets", "one\n===\ntwo")
        prompt["5"] = {"class_type": "PrimitiveInt", "inputs": {"value": 2}}
        prompt["6"] = {"class_type": "AUSBOSS_NODES_TextLines", "inputs": {"text": "x\ny", "split": "each line"}}
        prompt["9"]["inputs"]["prompt_number"] = ["5", 0]
        new_prompt, _ = own_prompt(prompt, workflow, "9", 2, split_items)
        self.assertEqual(new_prompt["3"]["inputs"]["text"], "two")
        self.assertEqual(new_prompt["6"]["inputs"]["text"], "y")

    def test_wired_text_and_unlinked_save_are_left_whole(self):
        prompt, workflow = self.graph("AUSBOSS_NODES_CastPromptSets", ["7", 0])
        self.assertEqual(own_prompt(prompt, workflow, "9", 1, split_items)[0], prompt)
        prompt["9"]["inputs"] = {}
        self.assertEqual(own_prompt(prompt, workflow, "9", 1, split_items)[0], prompt)


class DashLineSplitTests(unittest.TestCase):
    def test_dash_line_split(self):
        self.assertEqual(split_items("one\ntwo\n---\nthree\n -----  \nfour", "--- line"),
                         ["one\ntwo", "three", "four"])


if __name__ == "__main__":
    unittest.main()
