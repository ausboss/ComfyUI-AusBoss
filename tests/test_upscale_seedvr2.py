from __future__ import annotations

from pathlib import Path
import sys
import unittest

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes import _upscale_seedvr2 as seedvr2

CALLS: list = []


class Output:
    def __init__(self, *result):
        self.result = result


def recorder(name, method, answer, instance=False):
    def call(*args, **kwargs):
        CALLS.append((name, kwargs))
        return answer(**kwargs)

    if instance:
        return type(name, (), {method: lambda self, *a, **k: call(*a, **k)})
    return type(name, (), {method: classmethod(lambda cls, *a, **k: call(*a, **k))})


def fake_mappings():
    pixels = lambda **k: k
    return {
        "UNETLoader": recorder("UNETLoader", "load_unet", lambda **k: ("dit",), instance=True),
        "VAELoader": recorder("VAELoader", "load_vae", lambda **k: ("vae",), instance=True),
        "SeedVR2Preprocess": recorder("SeedVR2Preprocess", "execute", lambda resized_images: Output(resized_images * 0.5)),
        "VAEEncodeTiled": recorder("VAEEncodeTiled", "encode", lambda **k: ({"samples": k["pixels"]},), instance=True),
        "SeedVR2Conditioning": recorder("SeedVR2Conditioning", "execute", lambda **k: Output("pos", "neg")),
        "KSampler": recorder("KSampler", "sample", lambda **k: (k["latent_image"],), instance=True),
        "VAEDecodeTiled": recorder("VAEDecodeTiled", "decode", lambda **k: (k["samples"]["samples"] * 2,), instance=True),
        "SeedVR2PostProcessing": recorder("SeedVR2PostProcessing", "execute", lambda **k: Output(k["images"])),
    }


class SeedVR2Tests(unittest.TestCase):
    def setUp(self):
        self.pack = sys.modules["nodes"]
        self.before = getattr(self.pack, "NODE_CLASS_MAPPINGS", None)
        self.pack.NODE_CLASS_MAPPINGS = fake_mappings()
        CALLS.clear()

    def tearDown(self):
        if self.before is None:
            del self.pack.NODE_CLASS_MAPPINGS
        else:
            self.pack.NODE_CLASS_MAPPINGS = self.before

    def test_seedvr2_chain_order(self):
        image = torch.rand(1, 767, 1023, 3)
        out = seedvr2.run_seedvr2(image, "seedvr2_3b.safetensors", 1534, 2046, vae="seedvr2_vae.safetensors", seed=7, color_fix="wavelet")
        self.assertEqual([name for name, _ in CALLS], [
            "UNETLoader", "VAELoader", "SeedVR2Preprocess", "VAEEncodeTiled", "SeedVR2Conditioning",
            "KSampler", "VAEDecodeTiled", "SeedVR2PostProcessing",
        ])
        calls = dict(CALLS)
        self.assertEqual(calls["UNETLoader"], {"unet_name": "seedvr2_3b.safetensors", "weight_dtype": "default"})
        self.assertEqual(calls["VAELoader"], {"vae_name": "seedvr2_vae.safetensors"})
        sampler = calls["KSampler"]
        self.assertEqual((sampler["steps"], sampler["cfg"], sampler["sampler_name"], sampler["scheduler"], sampler["denoise"], sampler["seed"]),
                         (1, 1.0, "euler", "simple", 1.0, 7))
        self.assertEqual((sampler["positive"], sampler["negative"]), ("pos", "neg"))
        for name in ("VAEEncodeTiled", "VAEDecodeTiled"):
            tiles = calls[name]
            self.assertEqual((tiles["tile_size"], tiles["overlap"], tiles["temporal_size"], tiles["temporal_overlap"]), (512, 128, 4096, 8))
        work = calls["SeedVR2Preprocess"]["resized_images"]
        self.assertEqual(tuple(work.shape[1:3]), (1536, 2048))  # seedvr2_work_size(1534, 2046)
        post = calls["SeedVR2PostProcessing"]
        self.assertEqual(post["color_correction_method"], "wavelet")
        self.assertIs(post["original_resized_images"], work)
        self.assertEqual(tuple(out.shape), (1, 1534, 2046, 3))

    def test_default_color_fix_is_lab(self):
        seedvr2.run_seedvr2(torch.rand(1, 32, 32, 3), "s.safetensors", 64, 64, vae="v.safetensors", seed=0)
        self.assertEqual(dict(CALLS)["SeedVR2PostProcessing"]["color_correction_method"], "lab")

    def test_missing_core_node(self):
        self.pack.NODE_CLASS_MAPPINGS = {}
        with self.assertRaises(RuntimeError):
            seedvr2.run_seedvr2(torch.rand(1, 8, 8, 3), "s.safetensors", 16, 16, vae="v", seed=0)


if __name__ == "__main__":
    unittest.main()
