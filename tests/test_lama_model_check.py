from __future__ import annotations

import hashlib
import pickle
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

from nodes._lama_helpers import _read_weights, load_lama_model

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
        with patch("nodes._lama_helpers._read_weights", side_effect=Opened) as opened:
            with self.assertRaises(Opened):
                load_lama_model(path)
        opened.assert_called_once()

    def test_a_renamed_known_file_opens(self):
        path = self.model_file("my copy.pth", KNOWN)
        with patch("nodes._lama_helpers._read_weights", side_effect=Opened) as opened:
            with self.assertRaises(Opened):
                load_lama_model(path)
        opened.assert_called_once()

    def test_any_other_file_is_refused_before_it_opens(self):
        path = self.model_file("big-lama.pt", b"something else")
        with patch("nodes._lama_helpers._read_weights") as opened:
            with self.assertRaisesRegex(ValueError, "not a known big-lama.pt"):
                load_lama_model(path)
        opened.assert_not_called()

    def test_the_refusal_names_the_file_not_its_folder(self):
        path = self.model_file("other.pt", b"something else")
        with self.assertRaises(ValueError) as caught:
            load_lama_model(path)
        self.assertIn("other.pt", str(caught.exception))
        self.assertNotIn(str(self.folder), str(caught.exception))


class Saved:
    """Writes what a TorchScript file holds: modules named __torch__..., weights kept beside the pickle."""

    def __init__(self, **parts):
        self.parts = parts


class ScriptPickler(pickle._Pickler):
    dispatch = dict(pickle._Pickler.dispatch)

    def save_name(self, module, name):
        self.write(pickle.GLOBAL + f"{module}\n{name}\n".encode())

    def save(self, obj, save_persistent_id=True):
        if isinstance(obj, Saved):
            self.save_name("__torch__.model", "Module")
            self.write(pickle.EMPTY_TUPLE + pickle.NEWOBJ)
            self.save(obj.parts)
            self.write(pickle.BUILD)
        elif isinstance(obj, torch.Tensor):
            self.save_name("torch._utils", "_rebuild_tensor_v2")
            self.write(pickle.MARK + pickle.MARK)
            self.save("storage")
            self.save_name("torch", "FloatStorage")
            for part in (str(len(self.numbers)), "cpu", obj.numel()):
                self.save(part)
            self.write(pickle.TUPLE + pickle.BINPERSID)
            self.numbers.append(obj)
            for part in (0, tuple(obj.shape), tuple(obj.stride()), False):
                self.save(part)
            self.write(pickle.TUPLE + pickle.REDUCE)
        else:
            super().save(obj, save_persistent_id)


class ReadWeightsTests(unittest.TestCase):
    """PyTorch 2.16 has no torch.jit.load, so the node reads the weights itself."""

    def write(self, saved) -> str:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name, "model.pt")
        with zipfile.ZipFile(path, "w") as archive:
            with archive.open("big/data.pkl", "w") as out:
                pickler = ScriptPickler(out, 2)
                pickler.numbers = []
                pickler.dump(saved)
            for number, tensor in enumerate(pickler.numbers):
                archive.writestr(f"big/data/{number}", tensor.numpy().tobytes())
        return str(path)

    def test_weights_come_back_under_their_names(self):
        weight, bias = torch.randn(2, 3), torch.randn(3)
        path = self.write(Saved(training=False, model=Saved(weight=weight, inner=Saved(bias=bias))))
        read = _read_weights(path)
        self.assertEqual(list(read), ["model.weight", "model.inner.bias"])
        self.assertTrue(torch.equal(read["model.weight"], weight))
        self.assertTrue(torch.equal(read["model.inner.bias"], bias))

    def test_a_file_that_calls_a_function_is_refused(self):
        with self.assertRaisesRegex(pickle.UnpicklingError, "unexpected"):
            _read_weights(self.write(print))


if __name__ == "__main__":
    unittest.main()
