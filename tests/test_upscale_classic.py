from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes import _upscale_classic as classic


class Output:
    def __init__(self, *result):
        self.result = result


class FakeLoader:
    loaded = []

    @classmethod
    def execute(cls, model_name):
        cls.loaded.append(model_name)
        return Output({"name": model_name, "factor": 4})


class FakeUpscale:
    calls = 0

    @classmethod
    def execute(cls, upscale_model, image):
        cls.calls += 1
        factor = upscale_model["factor"]
        moved = image.movedim(-1, 1)
        grown = torch.nn.functional.interpolate(moved, scale_factor=factor, mode="nearest")
        return Output(grown.movedim(1, -1))


class ClassicTests(unittest.TestCase):
    def setUp(self):
        self.old = sys.modules.get("nodes_core_stub")
        fake = types.ModuleType("core_nodes")
        fake.NODE_CLASS_MAPPINGS = {"UpscaleModelLoader": FakeLoader, "ImageUpscaleWithModel": FakeUpscale}
        self.saved = sys.modules.get("nodes")
        # The pack's helpers find ComfyUI's nodes through sys.modules["nodes"].
        self.real_nodes = sys.modules["nodes"]
        self.real_mappings = getattr(self.real_nodes, "NODE_CLASS_MAPPINGS", None)
        self.real_nodes.NODE_CLASS_MAPPINGS = fake.NODE_CLASS_MAPPINGS
        FakeLoader.loaded.clear()
        FakeUpscale.calls = 0
        classic.release()

    def tearDown(self):
        if self.real_mappings is None:
            del self.real_nodes.NODE_CLASS_MAPPINGS
        else:
            self.real_nodes.NODE_CLASS_MAPPINGS = self.real_mappings

    def test_classic_exact_size(self):
        image = torch.rand(1, 767, 1023, 3)
        out = classic.run_classic(image, "4x-UltraSharp.pth", 1534, 2046)
        self.assertEqual(tuple(out.shape), (1, 1534, 2046, 3))
        self.assertEqual(FakeLoader.loaded, ["4x-UltraSharp.pth"])
        self.assertEqual(FakeUpscale.calls, 1)
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)

    def test_scale_one_still_runs_the_model(self):
        out = classic.run_classic(torch.rand(1, 40, 30, 3), "4x-UltraSharp.pth", 40, 30)
        self.assertEqual(tuple(out.shape), (1, 40, 30, 3))
        self.assertEqual(FakeUpscale.calls, 1)

    def test_one_x_model_runs_once(self):
        original = FakeLoader.execute
        FakeLoader.execute = classmethod(lambda cls, model_name: Output({"name": model_name, "factor": 1}))
        try:
            out = classic.run_classic(torch.rand(1, 40, 30, 3), "1x-Denoise.pth", 80, 60)
        finally:
            FakeLoader.execute = original
        self.assertEqual(tuple(out.shape), (1, 80, 60, 3))
        self.assertEqual(FakeUpscale.calls, 1)

    def test_classic_rgba_and_gray(self):
        for channels in (1, 4):
            out = classic.run_classic(torch.rand(2, 40, 30, channels), "x.pth", 80, 60)
            self.assertEqual(tuple(out.shape), (2, 80, 60, 3))

    def test_missing_core_node(self):
        self.real_nodes.NODE_CLASS_MAPPINGS = {}
        with self.assertRaises(RuntimeError):
            classic.run_classic(torch.rand(1, 8, 8, 3), "x.pth", 16, 16)


    def test_the_model_loads_once_for_many_frames(self):
        for _ in range(5):
            classic.run_classic(torch.rand(1, 8, 8, 3), "4x-UltraSharp.pth", 16, 16)
        self.assertEqual(FakeLoader.loaded, ["4x-UltraSharp.pth"])
        classic.run_classic(torch.rand(1, 8, 8, 3), "2x-Other.pth", 16, 16)
        self.assertEqual(FakeLoader.loaded, ["4x-UltraSharp.pth", "2x-Other.pth"])
        classic.release()
        classic.run_classic(torch.rand(1, 8, 8, 3), "2x-Other.pth", 16, 16)
        self.assertEqual(FakeLoader.loaded[-1], "2x-Other.pth")
        self.assertEqual(len(FakeLoader.loaded), 3)

    def test_a_file_replaced_under_the_same_name_loads_again(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "4x-UltraSharp.pth")
            with open(path, "wb") as handle:
                handle.write(b"old")
            folders = types.SimpleNamespace(get_full_path=lambda kind, name: path)
            with patch.object(classic.methods, "_folders", lambda: folders):
                classic.run_classic(torch.rand(1, 8, 8, 3), "4x-UltraSharp.pth", 16, 16)
                classic.run_classic(torch.rand(1, 8, 8, 3), "4x-UltraSharp.pth", 16, 16)
                self.assertEqual(len(FakeLoader.loaded), 1)
                with open(path, "wb") as handle:
                    handle.write(b"new weights")
                os.utime(path, (os.path.getatime(path), os.path.getmtime(path) + 5))
                classic.run_classic(torch.rand(1, 8, 8, 3), "4x-UltraSharp.pth", 16, 16)
                self.assertEqual(len(FakeLoader.loaded), 2)


if __name__ == "__main__":
    unittest.main()
