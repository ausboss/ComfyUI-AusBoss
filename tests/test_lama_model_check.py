from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

import torch

from nodes._lama_helpers import _fill_from_file, load_lama_model

sys.path.insert(0, str(ROOT / "scripts"))
from registry_contract import unsafe_file_reads

KNOWN = b"a known model"


class Opened(Exception):
    """The file passed the check and was about to be read."""


class KnownModelTests(unittest.TestCase):
    def setUp(self):
        load_lama_model.cache_clear()
        self.addCleanup(load_lama_model.cache_clear)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        pinned = patch(
            "nodes._lama_helpers.KNOWN_MODEL_SHA256", {hashlib.sha256(KNOWN).hexdigest()}
        )
        pinned.start()
        self.addCleanup(pinned.stop)

    def model_file(self, name: str, data: bytes) -> str:
        path = self.folder / name
        path.write_bytes(data)
        return str(path)

    def test_a_known_file_opens(self):
        path = self.model_file("big-lama.pt", KNOWN)
        with patch("nodes._lama_helpers._fill_from_file", side_effect=Opened) as opened:
            with self.assertRaises(Opened):
                load_lama_model(path)
        opened.assert_called_once()

    def test_a_renamed_known_file_opens(self):
        path = self.model_file("my copy.pth", KNOWN)
        with patch("nodes._lama_helpers._fill_from_file", side_effect=Opened) as opened:
            with self.assertRaises(Opened):
                load_lama_model(path)
        opened.assert_called_once()

    def test_any_other_file_is_refused_before_it_opens(self):
        path = self.model_file("big-lama.pt", b"something else")
        with patch("nodes._lama_helpers._fill_from_file") as opened:
            with self.assertRaisesRegex(ValueError, "not a known big-lama.pt"):
                load_lama_model(path)
        opened.assert_not_called()

    def test_the_refusal_names_the_file_not_its_folder(self):
        path = self.model_file("other.pt", b"something else")
        with self.assertRaises(ValueError) as caught:
            load_lama_model(path)
        self.assertIn("other.pt", str(caught.exception))
        self.assertNotIn(str(self.folder), str(caught.exception))


class NumberedWeightsTests(unittest.TestCase):
    """The weights are read as plain numbers; the file's own objects are never rebuilt."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name, "model.pt"))
        self.saved = torch.nn.Sequential(torch.nn.Conv2d(2, 3, 3), torch.nn.BatchNorm2d(3))
        self.saved[1].num_batches_tracked.fill_(7)
        self.order = hashlib.sha256("\n".join(self.saved.state_dict()).encode()).hexdigest()
        with zipfile.ZipFile(self.path, "w") as archive:
            archive.writestr("big-lama/data.pkl", b"never opened, so it need not be valid")
            for number, weight in enumerate(self.saved.state_dict().values()):
                archive.writestr(f"big-lama/data/{number}", weight.numpy().tobytes())

    def empty(self):
        return torch.nn.Sequential(torch.nn.Conv2d(2, 3, 3), torch.nn.BatchNorm2d(3))

    def test_every_weight_lands_in_its_place(self):
        filled = _fill_from_file(self.empty(), self.path, self.order).state_dict()
        for name, weight in self.saved.state_dict().items():
            self.assertTrue(torch.equal(filled[name], weight), name)

    def test_a_model_with_other_weights_is_refused(self):
        with self.assertRaisesRegex(RuntimeError, "Update the AusBoss nodes"):
            _fill_from_file(torch.nn.Linear(2, 2), self.path, self.order)


class NoCodeFromFilesTests(unittest.TestCase):
    """No file the pack reads can run code. The release check stops one that could."""

    def problems(self, source):
        return [problem for _, problem in unsafe_file_reads(ast.parse(source))]

    def test_nothing_shipped_does_it(self):
        found = []
        for path in [ROOT / "__init__.py", *sorted((ROOT / "nodes").rglob("*.py"))]:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            found += [f"{path.name}:{line} {problem}" for line, problem in unsafe_file_reads(tree)]
        self.assertEqual(found, [])

    def test_every_unsafe_way_is_caught(self):
        for source in (
            "import pickle",
            "from pickle import Unpickler",
            "import torch\ntorch.jit.load(path)",
            "torch.load(path)",
            "torch.load(path, weights_only=False)",
            "torch.load(path, weights_only=choice)",
            "comfy.utils.load_torch_file(path)",
            "np.load(path, allow_pickle=True)",
            "yaml.load(text)",
            "eval(text)",
            "from ultralytics import YOLO",
        ):
            self.assertEqual(len(self.problems(source)), 1, source)

    def test_the_safe_ways_pass(self):
        for source in (
            "torch.load(path, map_location='cpu', weights_only=True)",
            "comfy.utils.load_torch_file(path, safe_load=True)",
            "safetensors.torch.load_file(path)",
            "np.load(path)",
            "json.loads(text)",
            "model.eval()",
        ):
            self.assertEqual(self.problems(source), [], source)


class Retired(unittest.TestCase):
    def test_both_lama_nodes_are_hidden_from_the_search_and_still_registered(self):
        from nodes.node_lama_inpaint import NODE_CLASS_MAPPINGS

        for key in ("AUSBOSS_NODES_LaMaInpaint", "SimpleWatermarkRemover"):
            self.assertIs(NODE_CLASS_MAPPINGS[key].DEPRECATED, True, key)


if __name__ == "__main__":
    unittest.main()
