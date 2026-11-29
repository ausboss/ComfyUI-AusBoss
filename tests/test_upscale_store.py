from __future__ import annotations

import io
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes import _upscale_store as store_module
from nodes._upscale_store import PATCH_LIMIT, ResultStore, input_key, result_key, to_u8


def decode(png: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))


class KeyTests(unittest.TestCase):
    def test_input_key_changes_with_pixels_and_shape(self):
        a = torch.zeros(1, 8, 8, 3)
        b = a.clone()
        b[0, 0, 0, 0] = 1
        self.assertEqual(input_key(a), input_key(a.clone()))
        self.assertNotEqual(input_key(a), input_key(b))
        self.assertNotEqual(input_key(torch.zeros(1, 4, 16, 3)), input_key(a))

    def test_result_key_depends_on_settings(self):
        one = result_key("in", "Model · x.pth", {"scale": 2})
        self.assertEqual(one, result_key("in", "Model · x.pth", {"scale": 2}))
        self.assertNotEqual(one, result_key("in", "Model · x.pth", {"scale": 3}))
        self.assertNotEqual(one, result_key("in", "Model · y.pth", {"scale": 2}))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = ResultStore()
        result = torch.zeros(1, 2000, 3000, 3)
        result[0, :, 1500:] = 1.0  # right half white
        self.result = to_u8(result)
        self.plain = to_u8(torch.full((1, 2000, 3000, 3), 0.5))
        self.publish("node-1", "run-a", {"key-1": self.result}, ["key-1", None])

    def publish(self, scope, run_id, results, tabs, plain=None):
        run = self.store.start(scope, run_id, self.plain if plain is None else plain)
        for key, result in results.items():
            run.put(key, result, seconds=1.5)
        run.tabs = tabs
        self.store.publish(run)
        return run

    def test_held_and_clear(self):
        self.assertIs(self.store.held("node-1", "key-1")["result"], self.result)
        self.assertIsNone(self.store.held("node-2", "key-1"))
        self.store.clear("node-1")
        self.assertIsNone(self.store.held("node-1", "key-1"))
        with self.assertRaises(KeyError):
            self.store.cut_patch("run-a", 0, "b", 0, 0, 10, 10)

    def test_unpublished_run_is_not_seen(self):
        run = self.store.start("node-1", "run-b", self.plain)
        run.put("key-2", self.result, seconds=1)
        run.tabs = ["key-2"]
        self.assertIsNone(self.store.held("node-1", "key-2"))
        with self.assertRaises(KeyError):
            self.store.cut_patch("run-b", 0, "b", 0, 0, 10, 10)
        self.assertTrue(self.store.cut_patch("run-a", 0, "b", 0, 0, 10, 10))

    def test_two_scopes_apart(self):
        self.publish("node-2", "run-b", {"key-1": to_u8(torch.ones(1, 10, 10, 3))}, ["key-1"])
        self.assertIs(self.store.held("node-1", "key-1")["result"], self.result)
        self.store.clear("node-2")
        self.assertIsNotNone(self.store.held("node-1", "key-1"))

    def test_publish_keeps_only_results_its_tabs_use(self):
        self.publish("node-1", "run-c", {"key-1": self.result, "key-9": self.result}, ["key-1"])
        self.assertIsNotNone(self.store.held("node-1", "key-1"))
        self.assertIsNone(self.store.held("node-1", "key-9"))

    def test_budget_lets_the_oldest_go(self):
        small = to_u8(torch.zeros(1, 100, 100, 3))  # 30 kB
        store = ResultStore(budget=130_000)  # two runs of 60 kB (result + plain)
        self.store = store
        for n in range(3):
            self.publish(f"node-{n}", f"run-{n}", {"k": small}, ["k"], plain=small)
        self.assertIsNone(store.held("node-0", "k"))
        self.assertIsNotNone(store.held("node-1", "k"))
        self.assertIsNotNone(store.held("node-2", "k"))
        big = to_u8(torch.zeros(1, 400, 400, 3))  # over the budget alone: still the latest is kept
        self.publish("node-3", "run-3", {"k": big}, ["k"], plain=small)
        self.assertIsNotNone(store.held("node-3", "k"))
        self.assertIsNone(store.held("node-2", "k"))

    def test_patch_cut_and_clamped(self):
        png = self.store.cut_patch("run-a", 0, "b", 1400, 100, 200, 50)
        pixels = decode(png)
        self.assertEqual(pixels.shape, (50, 200, 3))
        self.assertEqual(int(pixels[0, 0, 0]), 0)
        self.assertEqual(int(pixels[0, -1, 0]), 255)
        clamped = decode(self.store.cut_patch("run-a", 0, "b", 2900, 1990, 300, 300))
        self.assertEqual(clamped.shape, (300, 300, 3))  # moved inside, same size
        plain = decode(self.store.cut_patch("run-a", 0, "a", 0, 0, 16, 16))
        self.assertTrue(np.all(np.abs(plain.astype(int) - 128) <= 1))

    def test_patch_refuses_bad_values(self):
        for args in [
            ("run-a", 0, "b", 0, 0, PATCH_LIMIT + 1, 10),
            ("run-a", 0, "b", 0, 0, 0, 10),
            ("run-a", 0, "c", 0, 0, 10, 10),
            ("run-a", 0, "b", -5, 0, 10, 10),
            ("run-a", 0, "b", "x", 0, 10, 10),
            ("run-a", 1, "b", 0, 0, 10, 10),  # a skipped tab
            ("run-a", 7, "b", 0, 0, 10, 10),
        ]:
            with self.assertRaises((KeyError, ValueError), msg=args):
                self.store.cut_patch(*args)
        with self.assertRaises(KeyError):
            self.store.cut_patch("nope", 0, "b", 0, 0, 10, 10)


if __name__ == "__main__":
    unittest.main()
