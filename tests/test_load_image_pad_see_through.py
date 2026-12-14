"""Load Image + Pad: see-through parts of a picture are area to paint.

Load Image + Pad used to drop a PNG's alpha, so a cutout's see-through
pixels showed the colour they store - black for most cutouts. The model got
a black backdrop, the edge, edge pixel, mirror and pillarbox fills were
built from it, the mask covered only the padding, and Stitch Inpaint pasted
the black back. Now a file's see-through pixels (Image Crop + Rotate + Pad's
rule: less than 90% as solid as the most solid pixel) take the fill colour
before padding in every mode, the mask marks them, and the stitcher knows
them as new area. A picture at least 90% solid everywhere goes through
exactly as before; OpaqueIdentityTests pins that against the node as it was.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageFilter
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes._color_helpers import parse_fill_color  # noqa: E402
from nodes._inpaint_crop_helpers import (  # noqa: E402
    SEAM_BLEND_IN,
    apply_stitch,
    build_canvas_stitcher,
    seam_plan,
)
from nodes._krea2_helpers import build_reference_image  # noqa: E402
from nodes._media_helpers import load_image_frames  # noqa: E402
from nodes._pad_helpers import (  # noqa: E402
    PAD_MODES,
    feather_pad_mask,
    pad_image,
    plan_pad_canvas,
    resize_source,
    trim_source,
)
from nodes._unpainted_helpers import new_area_map  # noqa: E402
from nodes.node_load_image_pad import AusBossLoadImagePad  # noqa: E402

COMFY_ROOT = os.environ.get("AUSBOSS_COMFY_ROOT")
if COMFY_ROOT:
    sys.path.append(COMFY_ROOT)
    sys.argv = sys.argv[:1]  # ComfyUI's argument parser reads sys.argv
    import comfy.cli_args  # noqa: E402

    # blend in checks for a cancel through comfy.model_management, which
    # would otherwise claim the GPU; these checks need none.
    comfy.cli_args.args.cpu = True

DEFAULTS = {
    "pad_left": 0,
    "pad_top": 0,
    "pad_right": 0,
    "pad_bottom": 0,
    "mode": "color",
    "fill_color": "#808080",
    "backdrop_blur": 0.5,
    "feather": 0,
    "canvas_multiple": 8,
    "target_megapixels": 0.0,
}

LAYOUTS = {
    "no padding": {},
    "padded": dict(pad_left=40, pad_top=12, pad_right=24, pad_bottom=6),
    "padded and feathered": dict(pad_left=32, pad_right=32, feather=24),
    "an axis nobody padded trims": dict(pad_top=6, pad_bottom=10, canvas_multiple=16, feather=4),
    "budget, grown": dict(pad_left=20, pad_bottom=16, target_megapixels=0.02, feather=6),
    "budget, shrunk": dict(pad_right=30, target_megapixels=0.004, canvas_multiple=16),
    "black fill": dict(pad_right=30, fill_color="#000000", feather=8),
    "white fill, strong backdrop": dict(pad_left=10, pad_top=20, fill_color="#ffffff", backdrop_blur=0.8),
}

STITCHES = (("classic", 0.0), ("classic", 1.0), (SEAM_BLEND_IN, 0.0), (SEAM_BLEND_IN, 1.0))


def run_node(path, **values):
    """The node on a file, the way a run reaches it."""
    with patch("nodes.node_load_image_pad.resolve_input_path", side_effect=lambda selection: Path(selection)):
        return AusBossLoadImagePad().load_pad(str(path), **{**DEFAULTS, **values})


def reference_load_pad(path, **values):
    """Load Image + Pad's file path as it was before see-through parts were
    painted: the alpha dropped, then resize, trim, pad, feather. Kept
    verbatim so a picture with no see-through part is held to it."""
    values = {**DEFAULTS, **values}
    frames = torch.stack([
        torch.from_numpy((np.asarray(frame.convert("RGB"), dtype=np.float32) / 255.0).copy())
        for frame in load_image_frames(Path(path))
    ])
    plan = plan_pad_canvas(
        frames.shape[2], frames.shape[1],
        int(values["pad_left"]), int(values["pad_top"]), int(values["pad_right"]), int(values["pad_bottom"]),
        int(values["canvas_multiple"]), float(values["target_megapixels"]),
    )
    frames = resize_source(frames, plan["source_width"], plan["source_height"])
    frames = trim_source(frames, plan["trim_left"], plan["trim_top"], plan["trim_right"], plan["trim_bottom"])
    output, mask = pad_image(
        frames, plan["left"], plan["top"], plan["right"], plan["bottom"],
        str(values["mode"]), values["fill_color"], float(values["backdrop_blur"]),
    )
    mask = feather_pad_mask(mask, plan["left"], plan["top"], plan["right"], plan["bottom"], int(values["feather"]))
    bbox = (plan["left"], plan["top"], plan["left"] + frames.shape[2], plan["top"] + frames.shape[1])
    stitcher = build_canvas_stitcher(output, mask, bbox=bbox, source="Load Image + Pad")
    return output, mask, int(plan["width"]), int(plan["height"]), stitcher, build_reference_image(frames)


def opaque_sources():
    rng = np.random.default_rng(5)
    colours = rng.integers(0, 256, (70, 90, 3), dtype=np.uint8)
    yield "RGB photo", Image.fromarray(colours)
    yield "RGBA, alpha 255", Image.fromarray(np.dstack([colours, np.full((70, 90), 255, np.uint8)]), "RGBA")
    # Generated pictures often carry alpha 249-254 in places; at least 90%
    # solid everywhere means nothing is see-through and nothing changes.
    noise = rng.integers(249, 256, (70, 90), dtype=np.uint8)
    yield "RGBA, alpha 249-255", Image.fromarray(np.dstack([colours, noise]), "RGBA")
    edge = np.full((70, 90), 255, np.uint8)
    edge[:, :3] = 230  # exactly 90% solid: still kept
    yield "RGBA, edge at 90%", Image.fromarray(np.dstack([colours, edge]), "RGBA")


GREEN = (20, 190, 60)
HIDDEN = (255, 0, 0)  # what a see-through pixel stores: never seen, never pasted


def soft_alpha(width=90, height=70, blur=5, margin=(14, 20)):
    """A solid rectangle with soft edges and see-through all round it."""
    alpha = np.zeros((height, width), np.uint8)
    alpha[margin[0] : height - margin[0], margin[1] : width - margin[1]] = 255
    if blur:
        alpha = np.asarray(Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(blur)))
    return alpha


def cutout(alpha, hidden=HIDDEN):
    """A green picture whose see-through pixels store ``hidden``."""
    rgb = np.empty((*alpha.shape, 3), np.uint8)
    rgb[:] = GREEN
    rgb[alpha.astype(np.int32) * 100 < int(alpha.max()) * 90] = hidden
    return Image.fromarray(np.dstack([rgb, alpha]), "RGBA")


def see_through_of(alpha) -> torch.Tensor:
    return torch.from_numpy(alpha.astype(np.int32) * 100 < int(alpha.max()) * 90)


def colour(value) -> torch.Tensor:
    return torch.tensor([channel / 255.0 for channel in parse_fill_color(value)], dtype=torch.float32)


class FileTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def save(self, image: Image.Image, name="source.png") -> Path:
        path = Path(self.folder.name) / name
        image.save(path)
        return path


class OpaqueIdentityTests(FileTestCase):
    """A picture with no see-through part comes out exactly as before."""

    def test_every_output_and_stitch_matches_the_old_node(self):
        model = torch.from_numpy(np.random.default_rng(9).random((1, 200, 200, 3), dtype=np.float32))
        for source_name, source in opaque_sources():
            path = self.save(source)
            for mode in PAD_MODES:
                for layout_name, layout in LAYOUTS.items():
                    with self.subTest(source=source_name, mode=mode, layout=layout_name):
                        new = run_node(path, mode=mode, **layout)
                        old = reference_load_pad(path, mode=mode, **layout)
                        for index in (0, 1, 5):
                            self.assertTrue(torch.equal(new[index], old[index]), index)
                        self.assertEqual(new[2:4], old[2:4])
                        stitcher, old_stitcher = new[4], old[4]
                        self.assertEqual(set(stitcher), set(old_stitcher))
                        self.assertNotIn("generated", stitcher)
                        for key in ("canvas", "blend"):
                            self.assertTrue(torch.equal(stitcher[key], old_stitcher[key]), key)
                        for key in ("source_bbox", "bbox_normalized", "canvas_to_original", "crop_to_canvas"):
                            self.assertEqual(stitcher[key], old_stitcher[key], key)
                        result = model[:, : new[3], : new[2]].clone()
                        for seam, match in STITCHES:
                            self.assertTrue(torch.equal(
                                apply_stitch(stitcher, result, color_match=match, seam=seam),
                                apply_stitch(old_stitcher, result, color_match=match, seam=seam),
                            ), (seam, match))


class SeeThroughTests(FileTestCase):
    def test_see_through_pixels_take_the_fill_and_the_mask(self):
        alpha = np.full((8, 10), 255, np.uint8)
        alpha[:, :5] = (10, 100, 200, 229, 230)  # the last one is kept
        path = self.save(cutout(alpha))
        see_through = torch.from_numpy(alpha < 230)
        stored = torch.from_numpy(np.asarray(cutout(alpha).convert("RGB"), dtype=np.float32) / 255)
        for mode in PAD_MODES:
            for fill in ("#808080", "#ffffff"):
                with self.subTest(mode=mode, fill=fill):
                    image, mask, _, _, stitcher, _ = run_node(
                        path, mode=mode, fill_color=fill, canvas_multiple=1
                    )
                    # The fill colour in every mode, not only color.
                    self.assertTrue(torch.equal(image[0][see_through], colour(fill).expand(int(see_through.sum()), 3)))
                    self.assertTrue(bool((mask[0][see_through] == 1).all()))
                    # Kept pixels are their stored colour, 90% solid or 100%.
                    self.assertTrue(torch.equal(image[0][~see_through], stored[~see_through]))
                    self.assertTrue(bool((mask[0][~see_through] == 0).all()))
                    self.assertIs(stitcher["generated"], mask)

    def test_the_stored_colour_never_reaches_the_canvas_or_the_reference(self):
        path = self.save(cutout(soft_alpha()))
        for mode in PAD_MODES:
            for layout_name, layout in LAYOUTS.items():
                with self.subTest(mode=mode, layout=layout_name):
                    image, _, _, _, stitcher, reference = run_node(path, mode=mode, **layout)
                    fill = parse_fill_color(layout.get("fill_color", DEFAULTS["fill_color"]))
                    # Every fill, blur and resize mixes green and the fill;
                    # red above both can only come from the stored colour.
                    ceiling = (max(fill[0], GREEN[0]) + 0.5) / 255
                    for name, tensor in (("image", image), ("canvas", stitcher["canvas"]), ("reference", reference)):
                        self.assertLessEqual(float(tensor[..., 0].max()), ceiling, name)

    def test_what_a_see_through_pixel_stores_changes_nothing(self):
        # The same cutout twice, its see-through pixels storing red in one
        # and black in the other: every output and every stitch is the same.
        alpha = soft_alpha()
        red = self.save(cutout(alpha), "red.png")
        black = self.save(cutout(alpha, hidden=(0, 0, 0)), "black.png")
        model = torch.from_numpy(np.random.default_rng(2).random((1, 200, 200, 3), dtype=np.float32))
        for mode in PAD_MODES:
            for layout_name, layout in LAYOUTS.items():
                with self.subTest(mode=mode, layout=layout_name):
                    a, b = run_node(red, mode=mode, **layout), run_node(black, mode=mode, **layout)
                    for index in (0, 1, 5):
                        self.assertTrue(torch.equal(a[index], b[index]), index)
                    self.assertEqual(a[2:4], b[2:4])
                    for key in ("canvas", "blend", "generated"):
                        self.assertTrue(torch.equal(a[4][key], b[4][key]), key)
                    result = model[:, : a[3], : a[2]].clone()
                    for seam, match in STITCHES:
                        self.assertTrue(torch.equal(
                            apply_stitch(a[4], result, color_match=match, seam=seam),
                            apply_stitch(b[4], result, color_match=match, seam=seam),
                        ), (seam, match))

    def test_stitch_inpaint_hands_see_through_parts_to_the_model(self):
        # Big enough that blend in keeps some of the picture as it was.
        alpha = soft_alpha(200, 160, blur=4, margin=(20, 24))
        path = self.save(cutout(alpha))
        see_through = see_through_of(alpha)
        for mode in PAD_MODES:
            with self.subTest(mode=mode):
                image, mask, _, _, stitcher, _ = run_node(
                    path, mode=mode, pad_left=24, pad_right=24, feather=12, canvas_multiple=1
                )
                inside = torch.zeros(mask.shape[1:], dtype=torch.bool)
                inside[:, 24:-24] = see_through
                model = torch.zeros_like(image)
                model[..., 2] = 1.0  # blue: no red, no green
                for seam, match in STITCHES:
                    out = apply_stitch(stitcher, model, color_match=match, seam=seam)[0]
                    if match == 0:
                        # New area: the model's pixels, bit for bit.
                        self.assertTrue(torch.equal(out[inside], model[0][inside]), seam)
                    # The kept picture comes back as it was.
                    kept = stitcher["blend"][0] == 0
                    if seam == SEAM_BLEND_IN:
                        plan = seam_plan(stitcher)
                        kept = plan["depth"][0] >= max(plan["tone"][1], plan["detail"][1])
                    self.assertTrue(bool(kept.any()))
                    self.assertTrue(torch.equal(out[kept], image[0][kept]), (seam, match))
                # Blend in and the unpainted check read them as new area.
                self.assertTrue(bool((seam_plan(stitcher)["depth"][0][inside] < 0).all()))
                self.assertTrue(bool(new_area_map(stitcher)[0][inside].all()))

    def test_no_fill_is_built_from_the_stored_black(self):
        # A cutout whose see-through part runs to every edge: before, edge
        # and edge pixel padded with black, and mirror and pillarbox showed it.
        path = self.save(cutout(soft_alpha(blur=0), hidden=(0, 0, 0)))
        fill = colour("#808080")
        for mode in ("edge", "edge pixel", "mirror", "pillarbox blur"):
            with self.subTest(mode=mode):
                image, mask, *_ = run_node(
                    path, mode=mode, pad_left=16, pad_top=16, pad_right=16, pad_bottom=16, canvas_multiple=1
                )
                padding = image[0][mask[0] == 1]
                # Green's and the fill's green channels are 190 and 128, so
                # anything lower is the stored black (pillarbox dims by 3/4).
                floor = 128 / 255 * (0.75 if mode == "pillarbox blur" else 1.0) - 1e-5
                self.assertGreaterEqual(float(padding[:, 1].min()), floor)
                if mode != "pillarbox blur":
                    # Beside the see-through border the padding is the fill.
                    self.assertTrue(torch.equal(image[0, :16, :16], fill.expand(16, 16, 3)))

    def test_the_map_follows_a_resize_and_a_trim(self):
        alpha = np.full((70, 90), 255, np.uint8)
        alpha[:, :30] = 0
        path = self.save(cutout(alpha))
        for layout_name in ("an axis nobody padded trims", "budget, grown", "budget, shrunk"):
            layout = {**LAYOUTS[layout_name], "feather": 0}
            with self.subTest(layout=layout_name):
                image, mask, width, _, stitcher, _ = run_node(path, **layout)
                x0, y0, x1, y1 = stitcher["source_bbox"]
                seam = x0 + round((x1 - x0) * 30 / 90)
                # Well clear of the resampled edge: paint on the left, picture
                # on the right, and nothing stored reaches the canvas.
                self.assertTrue(bool((mask[0, y0:y1, x0 : seam - 2] > 0.999).all()))
                self.assertTrue(bool((mask[0, y0:y1, seam + 2 : x1] == 0).all()))
                self.assertLessEqual(float(image[..., 0].max()), 128.5 / 255)

    def test_each_frame_follows_its_own_alpha(self):
        solid = Image.new("RGBA", (40, 30), (*GREEN, 255))
        alpha = np.full((30, 40), 255, np.uint8)
        alpha[:, :10] = 0
        frames = [solid, cutout(alpha)]
        with patch("nodes.node_load_image_pad.load_image_frames", return_value=frames):
            image, mask, _, _, stitcher, _ = run_node(Path("anim.png"), pad_left=8, canvas_multiple=1)
        self.assertTrue(bool((mask[0][:, 8:] == 0).all()))
        self.assertTrue(bool((mask[1][:, 8:18] == 1).all()))
        self.assertTrue(bool((mask[1][:, 18:] == 0).all()))
        self.assertTrue(torch.equal(image[1][:, 8:18], colour("#808080").expand(30, 10, 3)))
        self.assertIs(stitcher["generated"], mask)

    def test_a_fully_see_through_picture_is_all_paint(self):
        path = self.save(cutout(np.zeros((20, 30), np.uint8)))
        image, mask, *_ = run_node(path, pad_left=10, canvas_multiple=1)
        self.assertTrue(bool((mask == 1).all()))
        self.assertTrue(torch.equal(image[0], colour("#808080").expand(20, 40, 3)))

    def test_a_wired_picture_is_padded_as_before(self):
        # A wire carries no alpha from core Load Image; a fourth channel on a
        # wire is dropped, as it always was, and nothing is marked.
        rgba = torch.from_numpy(np.asarray(cutout(soft_alpha()), dtype=np.float32) / 255).unsqueeze(0)
        image, mask, _, _, stitcher, _ = run_node(
            Path("unused.png"), source_image=rgba, pad_left=8, canvas_multiple=1
        )
        self.assertTrue(torch.equal(image[0, :, 8:], rgba[0, ..., :3]))
        self.assertEqual(float(mask[0, :, 8:].sum()), 0.0)
        self.assertNotIn("generated", stitcher)


if __name__ == "__main__":
    unittest.main()
