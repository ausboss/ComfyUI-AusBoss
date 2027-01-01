"""Crop For Inpaint's Context picks, and the outline on its face.

The browser works the outline out itself (js/shared/crop_math.mjs) so it
moves while a setting is dragged. tests/fixtures/crop_view.json holds the
node's own answers for a spread of pictures, masks and settings, made here
from build_crop; tests/crop_view.test.mjs holds the browser to them. After a
deliberate change to the crop:

    python tests/test_crop_view.py --update
"""

from __future__ import annotations

from pathlib import Path
import json
import random
import sys
import tempfile
import types
import unittest

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nodes import _preview_helpers  # noqa: E402
from nodes._crop_view_helpers import VIEW_LONG, VIEW_VALUES, crop_view  # noqa: E402
from nodes._inpaint_crop_helpers import CONTEXT_MODES, build_crop, context_room  # noqa: E402
from nodes.node_inpaint_crop_stitch import AusBossCropForInpaint  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "crop_view.json"

BASE = {
    "context": "custom", "context_factor": 1.2, "context_pixels": 0, "blend_pixels": 16,
    "output_multiple": 32, "target_width": 0, "target_height": 0, "target_megapixels": 1.0,
    "mask_grow": 0, "mask_blur": 0.0, "invert_mask": False, "extend_left": 0,
    "extend_right": 0, "extend_up": 0, "extend_down": 0, "keep_inside": True,
    "context_left": 0, "context_right": 0, "context_up": 0, "context_down": 0,
}


def painted(width, height, box):
    mask = torch.zeros(1, height, width)
    if box:
        x, y, w, h = box
        mask[:, y : y + h, x : x + w] = 1.0
    return mask


def answer(width, height, box, values):
    """[x, y, w, h] of the crop in the picture with its Extend bands, and the
    size the model gets."""
    picture = torch.zeros(1, height, width, 3)
    crop, _mask, stitcher = build_crop(picture, painted(width, height, box), **values)
    left, top = stitcher["canvas_to_original"][:2]
    x, y, w, h = stitcher["crop_to_canvas"]
    return [x - left, y - top, w, h], [int(crop.shape[2]), int(crop.shape[1])]


def make_case(width, height, box, values):
    rect, size = answer(width, height, box, values)
    view = crop_view(torch.zeros(1, height, width, 3), painted(width, height, box), values, "unused")
    rest = view["ausboss_crop_view"][0]["rest"] if view else None
    return {"width": width, "height": height, "box": box, "rest": rest, "values": values, "rect": rect, "size": size}


def make_cases():
    draw = random.Random(645)
    sizes = [(320, 480), (512, 288), (300, 301), (200, 640), (641, 403)]
    cases = []
    for index in range(150):
        width, height = sizes[index % len(sizes)]
        w, h = draw.randint(4, width), draw.randint(4, height)
        if index % 3:
            w, h = min(w, draw.randint(4, 120)), min(h, draw.randint(4, 120))
        box = [draw.randint(0, width - w), draw.randint(0, height - h), w, h]
        values = dict(BASE, context=CONTEXT_MODES[index % len(CONTEXT_MODES)])
        values["context_factor"] = draw.choice([1.0, 1.2, 1.6, 2.0, 3.35])
        values["context_pixels"] = draw.choice([0, 0, 24, 96, 200])
        values["blend_pixels"] = draw.choice([0, 8, 16, 24])
        values["output_multiple"] = draw.choice([1, 8, 16, 32])
        values["target_megapixels"] = draw.choice([0.0, 0.25, 0.5])
        values["keep_inside"] = draw.random() < 0.75
        if index % 5 == 1:
            values[draw.choice(["target_width", "target_height"])] = draw.choice([256, 384])
        if index % 7 == 2:
            values["mask_grow"] = draw.choice([-6, 5, 20])
        if index % 11 == 3:
            values["mask_blur"] = draw.choice([0.5, 2.0])
        if index % 9 == 4:
            values[draw.choice(["extend_left", "extend_right", "extend_up", "extend_down"])] = draw.choice([8, 64])
        if index % 13 == 5:
            values["invert_mask"] = True
        if index % 29 == 6:
            box = None
        cases.append(make_case(width, height, box, values))
    # Each side on its own: some past the picture's edge, some with the two
    # all-round numbers, and a few on a pick, which reads none of them.
    for index in range(60):
        width, height = sizes[index % len(sizes)]
        w, h = draw.randint(4, 120), draw.randint(4, 120)
        box = [draw.randint(0, width - w), draw.randint(0, height - h), w, h]
        values = dict(BASE, context="wide" if index % 12 == 7 else "custom", context_factor=1.0)
        for name in ("context_left", "context_right", "context_up", "context_down"):
            values[name] = draw.choice([0, 1, 40, 97, 200, 700])
        if index % 4 == 1:
            values["context_factor"] = 1.6
            values["context_pixels"] = 24
        values["blend_pixels"] = draw.choice([0, 16])
        values["output_multiple"] = draw.choice([1, 16, 32])
        values["target_megapixels"] = draw.choice([0.0, 0.5])
        values["keep_inside"] = index % 5 != 2
        if index % 10 == 3:
            values["target_width"] = values["target_height"] = 256
        if index % 9 == 4:
            values["extend_right"] = 64
        cases.append(make_case(width, height, box, values))
    return cases


class CropViewTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.paths = _preview_helpers.folder_paths
        self.addCleanup(setattr, _preview_helpers, "folder_paths", self.paths)
        folder = self.folder.name
        self.saved = 0

        def save_path(prefix, _directory, _width, _height):
            self.saved += 1
            return folder, prefix, self.saved, "", prefix

        _preview_helpers.folder_paths = types.SimpleNamespace(
            get_temp_directory=lambda: folder, get_save_image_path=save_path
        )

    def test_the_browser_fixture_is_what_the_node_gives(self):
        self.assertEqual(json.loads(FIXTURE.read_text(encoding="utf-8")), make_cases(), "run with --update")

    def test_a_pick_is_even_on_every_side_and_follows_the_size_of_the_mask(self):
        self.assertEqual(context_room((0, 0, 400, 400), "tight"), 40)
        self.assertEqual(context_room((0, 0, 400, 400), "normal"), 104)
        self.assertEqual(context_room((0, 0, 400, 400), "wide"), 240)
        small = [context_room((0, 0, 20, 20), pick) for pick in ("tight", "normal", "wide")]
        self.assertEqual(small, [16, 64, 128], "a small mask still gets some, and the picks stay apart")
        values = dict(BASE, context="normal", blend_pixels=0, output_multiple=1, target_megapixels=0.0)
        rect, _size = answer(1000, 1000, [450, 300, 100, 400], values)
        room = context_room((450, 300, 100, 400), "normal")
        self.assertEqual(rect, [450 - room, 300 - room, 100 + 2 * room, 400 + 2 * room])

    def test_a_pick_does_not_read_the_custom_numbers(self):
        box = [200, 200, 60, 90]
        one = answer(640, 640, box, dict(BASE, context="tight"))
        other = answer(640, 640, box, dict(BASE, context="tight", context_factor=4.0, context_pixels=300))
        self.assertEqual(one, other)

    def test_one_side_moves_only_that_side(self):
        box = [400, 300, 200, 300]
        plain = dict(BASE, context_factor=1.0, blend_pixels=0, output_multiple=1, target_megapixels=0.0)
        rect, _size = answer(1000, 1000, box, dict(plain, context_right=120))
        self.assertEqual(rect, [400, 300, 320, 300])
        rect, _size = answer(1000, 1000, box, dict(plain, context_right=900, context_up=50))
        self.assertEqual(rect, [400, 250, 600, 350], "a side stops at the picture's edge and moves nothing else")
        rect, _size = answer(1000, 1000, box, dict(plain, context_pixels=10, context_down=40))
        self.assertEqual(rect, [390, 290, 220, 360], "on top of the number for every side")
        same = answer(1000, 1000, box, dict(plain, context="normal"))
        self.assertEqual(same, answer(1000, 1000, box, dict(plain, context="normal", context_left=300)), "a pick reads none")

    def test_a_prompt_without_context_crops_as_before(self):
        picture, mask = torch.rand(1, 480, 320, 3), painted(320, 480, [100, 100, 60, 90])
        node = AusBossCropForInpaint()
        old = node.run(image=picture, mask=mask, context_factor=2.0, blend_pixels=16, output_multiple=8)
        custom = build_crop(picture, mask, 2.0, 16, 8, keep_inside=True)
        self.assertTrue(torch.equal(old["result"][0], custom[0]))
        self.assertEqual(set(old["ui"]), {"ausboss_crop"}, "and writes no picture")
        unset = node.crop(picture, mask, 2.0, 16, 8, context="")
        self.assertTrue(torch.equal(unset[0], custom[0]), "a card's empty value is custom too")
        with self.assertRaisesRegex(ValueError, "context must be one of"):
            node.crop(picture, mask, 2.0, 16, 8, context="huge")

    def test_a_run_hands_back_the_picture_and_the_numbers_it_used(self):
        picture, mask = torch.rand(2, 1000, 2000, 3), painted(2000, 1000, [100, 200, 300, 400])
        ui = AusBossCropForInpaint().run(
            preview=True, image=picture, mask=mask, context_factor=1.2, blend_pixels=16,
            output_multiple=32, context="wide", context_pixels=40,
        )["ui"]
        view = ui["ausboss_crop_view"][0]
        self.assertEqual((view["width"], view["height"]), (2000, 1000))
        self.assertEqual(view["box"], [100, 200, 300, 400])
        self.assertEqual(view["rest"], [0, 0, 2000, 1000])
        self.assertEqual(view["used"]["context"], "wide")
        self.assertEqual(view["used"]["context_pixels"], 40)
        self.assertEqual(set(ui["ausboss_live"][0]), {"image", "painted"})
        self.assertEqual(ui["ausboss_live"][0]["image"]["width"], VIEW_LONG, "a small copy")
        json.dumps(ui)

    def test_the_picture_never_stops_the_crop(self):
        def broken(*_args):
            raise OSError("disk full")

        _preview_helpers.folder_paths.get_save_image_path = broken
        made = AusBossCropForInpaint().run(
            preview=True, image=torch.rand(1, 64, 64, 3), mask=painted(64, 64, [8, 8, 16, 16]),
            context_factor=1.2, blend_pixels=0, output_multiple=8,
        )
        self.assertEqual(set(made["ui"]), {"ausboss_crop"})
        self.assertEqual(len(made["result"]), 3)

    def test_every_setting_the_outline_reads_is_an_input(self):
        inputs = AusBossCropForInpaint.INPUT_TYPES()
        for name in VIEW_VALUES:
            self.assertTrue(name in inputs["required"] or name in inputs["optional"], name)


if __name__ == "__main__":
    if "--update" in sys.argv:
        case = CropViewTests()
        case.setUp()
        rows = ",\n".join(json.dumps(item) for item in make_cases())
        FIXTURE.write_text(f"[\n{rows}\n]\n", encoding="utf-8")
        case.doCleanups()
        print(f"wrote {FIXTURE}")
    else:
        unittest.main()
