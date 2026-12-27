"""Cast Canvas finds people with SAM 3.1 only, from a .safetensors file.

Its older YOLO choice opened a .pt file through the ultralytics package,
which runs any code the file holds. Workflows saved with it still run. With
no SAM 3.1 file the boxes are used, as on a new node before.
"""

from __future__ import annotations

import inspect
import logging
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

COMFY_ROOT = os.environ.get("AUSBOSS_COMFY_ROOT")
canvas = bodies = None
if COMFY_ROOT:
    sys.path.insert(1, COMFY_ROOT)
    sys.argv = sys.argv[:1]
    import comfy.cli_args

    comfy.cli_args.args.cpu = True
    from nodes import _cast_bodies as bodies
    from nodes import node_cast_canvas as canvas

    canvas._load()

PEOPLE = (
    '{"boxes": ['
    '{"id": "a", "kind": "person", "caption": "a woman", "x": 0, "y": 0, "w": 0.5, "h": 1, "on": true, "loras": []},'
    '{"id": "b", "kind": "person", "caption": "a man", "x": 0.5, "y": 0, "w": 0.5, "h": 1, "on": true, "loras": []}'
    ']}'
)


class Model:
    pass


@unittest.skipIf(canvas is None, "set AUSBOSS_COMFY_ROOT to a ComfyUI checkout")
class PersonFinderTests(unittest.TestCase):
    def prepare(self, sam):
        """The CastRun the node builds, with `sam` as the checkpoint found on disk (or None)."""
        family = SimpleNamespace(model_class="Krea2", title="Krea 2")
        with (
            mock.patch.object(canvas.comfy.model_base, "Krea2", Model, create=True),
            mock.patch.object(bodies, "sam_file", return_value=sam),
            mock.patch.object(bodies, "SamFinder", side_effect=lambda path: ("sam", path)),
            mock.patch.object(canvas, "load_loras", return_value={}),
            mock.patch.object(canvas, "_outline_sender", return_value=None),
            mock.patch.object(canvas, "wrap_model", side_effect=lambda model, run: run),
        ):
            return canvas._prepare(family, "Cast Canvas", SimpleNamespace(model=Model()), 1024, 1024, PEOPLE, {},
                                   1.0, 0, True, 2, False, None)[3]

    def test_people_are_found_with_sam(self):
        run = self.prepare("sam3.1.safetensors")
        self.assertEqual((run.finder, run.scan_step), (("sam", "sam3.1.safetensors"), 2))

    def test_without_the_sam_file_the_boxes_are_used_and_the_log_names_it(self):
        with self.assertLogs(level=logging.WARNING) as said:
            run = self.prepare(None)
        self.assertEqual(run.scan_step, 0)
        self.assertIn("sam3.1_multiplex_fp16.safetensors", said.output[0])

    def test_the_old_choice_is_still_accepted_and_a_wire_too(self):
        # ComfyUI checks the list itself, and skips it for a wired value. Naming
        # segmenter in VALIDATE_INPUTS would hand a wired one over as None.
        for node in (canvas.AusBossCastCanvasMoss, canvas.AusBossCastCanvasKrea2):
            choices, options = node.INPUT_TYPES()["required"]["segmenter"]
            self.assertEqual((choices, options["default"]), (["SAM 3.1", "YOLO"], "SAM 3.1"))
            self.assertNotIn("segmenter", inspect.signature(node.VALIDATE_INPUTS).parameters)

    def test_only_a_safetensors_sam_file_is_opened(self):
        def found(*names):
            with (
                mock.patch.object(bodies.folder_paths, "get_filename_list", return_value=list(names)),
                mock.patch.object(bodies.folder_paths, "get_full_path", side_effect=lambda _kind, name: name),
            ):
                return bodies.sam_file()

        self.assertIsNone(found("sam3.1.pt", "other.safetensors"))
        self.assertEqual(found("sam3.pt", "sam3.safetensors", "x/sam3.1.safetensors"), "x/sam3.1.safetensors")


if __name__ == "__main__":
    unittest.main()
