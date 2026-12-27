from __future__ import annotations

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


def split(k):
    """Pieces of 6 time frames (or the size asked for), sharing what was asked, like ComfyUI's auto split on a small card."""
    mode = k["chunking_mode"]
    samples = k["latent"]["samples"]
    size = 6 if mode["chunking_mode"] == "auto" else (mode["frames_per_chunk"] - 1) // 4 + 1
    if samples.shape[2] <= size:
        return [k["latent"]], 0
    overlap = min(k["temporal_overlap"], size - 1)
    return [{"samples": samples[:, :, :size]}, {"samples": samples[:, :, size - overlap:]}], overlap


def fake_mappings():
    return {
        "UNETLoader": recorder("UNETLoader", "load_unet", lambda **k: ("dit",), instance=True),
        "VAELoader": recorder("VAELoader", "load_vae", lambda **k: ("vae",), instance=True),
        "SeedVR2Preprocess": recorder("SeedVR2Preprocess", "execute", lambda resized_images: Output(resized_images * 0.5)),
        "VAEEncodeTiled": recorder("VAEEncodeTiled", "encode", lambda **k: ({"samples": k["pixels"].permute(3, 0, 1, 2).unsqueeze(0)},), instance=True),
        "SeedVR2Conditioning": recorder("SeedVR2Conditioning", "execute", lambda **k: Output("pos", "neg")),
        "KSampler": recorder("KSampler", "sample", lambda **k: (k["latent_image"],), instance=True),
        "VAEDecodeTiled": recorder("VAEDecodeTiled", "decode", lambda **k: (k["samples"]["samples"][0].permute(1, 2, 3, 0) * 2,), instance=True),
        "SeedVR2PostProcessing": recorder("SeedVR2PostProcessing", "execute", lambda **k: Output(k["images"])),
        "SeedVR2TemporalChunk": recorder("SeedVR2TemporalChunk", "execute", lambda **k: Output(*split(k))),
        "SeedVR2TemporalMerge": recorder("SeedVR2TemporalMerge", "execute", lambda **k: Output(
            {"samples": torch.cat([k["latents"][0]["samples"], k["latents"][1]["samples"][:, :, k["temporal_overlap"][0]:]], dim=2)})),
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

    def test_pictures_never_split_time(self):
        seedvr2.run_seedvr2(torch.rand(1, 32, 32, 3), "s.safetensors", 64, 64, vae="v.safetensors", seed=0)
        self.assertNotIn("SeedVR2TemporalChunk", [name for name, _ in CALLS])

    def test_clip_is_sampled_in_pieces_and_joined(self):
        clip = torch.rand(9, 32, 48, 3)
        out = seedvr2.run_seedvr2(clip, "s.safetensors", 64, 96, vae="v.safetensors", seed=5, video=True)
        names = [name for name, _ in CALLS]
        self.assertEqual(names, [
            "UNETLoader", "VAELoader", "SeedVR2Preprocess", "VAEEncodeTiled", "SeedVR2TemporalChunk",
            "SeedVR2TemporalChunk", "SeedVR2Conditioning", "KSampler", "SeedVR2Conditioning", "KSampler",
            "SeedVR2TemporalMerge", "VAEDecodeTiled", "SeedVR2PostProcessing",
        ])
        splits = [kwargs for name, kwargs in CALLS if name == "SeedVR2TemporalChunk"]
        # First asked with no overlap to learn the piece size (6), then for pieces of that
        # size sharing 3, the least that fades.
        self.assertEqual([s["temporal_overlap"] for s in splits], [0, 3])
        self.assertEqual(splits[0]["chunking_mode"], {"chunking_mode": "auto"})
        self.assertEqual(splits[1]["chunking_mode"], {"chunking_mode": "manual", "frames_per_chunk": 21})
        calls = dict(CALLS)
        self.assertEqual(calls["SeedVR2TemporalMerge"]["temporal_overlap"], [3])
        for name in ("VAEEncodeTiled", "VAEDecodeTiled"):
            self.assertEqual(calls[name]["temporal_size"], 64)
        self.assertEqual(calls["SeedVR2Preprocess"]["resized_images"].shape[0], 9)
        self.assertEqual(tuple(out.shape), (9, 64, 96, 3))

    def test_clip_needs_the_split_and_join_nodes(self):
        mappings = fake_mappings()
        del mappings["SeedVR2TemporalMerge"]
        self.pack.NODE_CLASS_MAPPINGS = mappings
        with self.assertRaisesRegex(RuntimeError, "0.28.0 or newer.*turn Video off"):
            seedvr2.run_seedvr2(torch.rand(5, 8, 8, 3), "s.safetensors", 16, 16, vae="v", seed=0, video=True)
        seedvr2.run_seedvr2(torch.rand(1, 8, 8, 3), "s.safetensors", 16, 16, vae="v", seed=0)

    def test_default_color_fix_is_lab(self):
        seedvr2.run_seedvr2(torch.rand(1, 32, 32, 3), "s.safetensors", 64, 64, vae="v.safetensors", seed=0)
        self.assertEqual(dict(CALLS)["SeedVR2PostProcessing"]["color_correction_method"], "lab")

    def test_missing_core_node(self):
        self.pack.NODE_CLASS_MAPPINGS = {}
        with self.assertRaises(RuntimeError):
            seedvr2.run_seedvr2(torch.rand(1, 8, 8, 3), "s.safetensors", 16, 16, vae="v", seed=0)

    def test_a_clip_that_fits_is_sampled_whole(self):
        seedvr2.run_seedvr2(torch.rand(5, 8, 8, 3), "s.safetensors", 16, 16, vae="v", seed=0, video=True)
        names = [name for name, _ in CALLS]
        self.assertEqual(names.count("SeedVR2TemporalChunk"), 1)
        self.assertNotIn("SeedVR2TemporalMerge", names)

    def test_a_wide_overlap_is_used_where_pieces_are_long(self):
        mappings = fake_mappings()
        seen = []

        def long_split(k):
            seen.append(k["temporal_overlap"])
            samples = k["latent"]["samples"]
            size = 18
            overlap = min(k["temporal_overlap"], size - 1)
            return [{"samples": samples[:, :, :size]}, {"samples": samples[:, :, size - overlap:]}], overlap

        mappings["SeedVR2TemporalChunk"] = recorder("SeedVR2TemporalChunk", "execute", lambda **k: Output(*long_split(k)))
        self.pack.NODE_CLASS_MAPPINGS = mappings
        seedvr2.run_seedvr2(torch.rand(30, 8, 8, 3), "s.safetensors", 16, 16, vae="v", seed=0, video=True)
        self.assertEqual(seen, [0, seedvr2.CLIP_OVERLAP])

    def test_window_size(self):
        frame = 100 * 200 * 3 * 2
        self.assertEqual(seedvr2.window_size(50, 100, 200, None), 50, "no limit: one window")
        self.assertEqual(seedvr2.window_size(50, 100, 200, frame * 100), 50, "fits on the card")
        size = seedvr2.window_size(500, 100, 200, frame * 100)
        self.assertEqual(size, 97)  # 100 frames fit; 4n+1 below it
        self.assertEqual((size - 1) % 4, 0)
        self.assertEqual(seedvr2.window_size(500, 100, 200, frame), seedvr2.MIN_WINDOW, "never under the floor")
        self.assertEqual(seedvr2.window_size(500, 100, 200, frame * 100, value_bytes=4), 49)
        self.assertEqual(seedvr2.window_size(500, 100, 200, 0), seedvr2.MIN_WINDOW, "nothing free: the floor")

    def test_memory_also_limits_the_window(self):
        copies = 100 * 200 * 3 * 4 * seedvr2.RAM_COPIES
        self.assertEqual(seedvr2.window_size(500, 100, 200, None, ram_bytes=copies * 30), 29)
        self.assertEqual(seedvr2.window_size(500, 100, 200, 10 ** 12, ram_bytes=copies * 30), 29, "the smaller limit wins")
        self.assertEqual(seedvr2.window_size(20, 100, 200, None, ram_bytes=copies * 30), 20)

    def test_overlap_always_fades(self):
        def fades(n):  # ComfyUI's merge weights for a shared stretch of n latent frames
            ramp = ((torch.linspace(0.0, 1.0, steps=n) - 1 / 3) / (1 / 3)).clamp(0.0, 1.0)
            weights = 0.5 + 0.5 * torch.cos(torch.pi * ramp)
            return bool(((weights > 0.01) & (weights < 0.99)).any())

        self.assertEqual([seedvr2.clip_overlap(size) for size in (1, 5, 6, 9, 14, 15, 40)], [0, 0, 3, 3, 3, 5, 5])
        for size in range(1, 60):
            overlap = seedvr2.clip_overlap(size)
            self.assertTrue(overlap == 0 or fades(overlap), (size, overlap))
            self.assertLess(overlap, max(size, 1) if overlap else 1)

    def test_out_of_memory_retries_in_smaller_windows(self):
        clip = torch.rand(30, 8, 8, 3)
        whole = seedvr2.run_seedvr2(clip, "s.safetensors", 16, 16, vae="v", seed=1, video=True)
        mappings = fake_mappings()
        encode = mappings["VAEEncodeTiled"]

        def tight(**k):
            if k["pixels"].shape[0] > 13:
                raise torch.cuda.OutOfMemoryError("CUDA out of memory.")
            return ({"samples": k["pixels"].permute(3, 0, 1, 2).unsqueeze(0)},)

        mappings["VAEEncodeTiled"] = recorder("VAEEncodeTiled", "encode", tight, instance=True)
        self.pack.NODE_CLASS_MAPPINGS = mappings
        CALLS.clear()
        out = seedvr2.run_seedvr2(clip, "s.safetensors", 16, 16, vae="v", seed=1, video=True)
        sizes = [kwargs["pixels"].shape[0] for name, kwargs in CALLS if name == "VAEEncodeTiled"]
        self.assertEqual(sizes[0], 30, "the whole clip is tried first")
        self.assertTrue(all(size == 13 for size in sizes[1:]) and len(sizes) > 2, sizes)
        self.assertTrue(torch.allclose(out, whole, atol=1e-5))

        def broken(**k):
            raise ValueError("not a memory problem")

        mappings["VAEEncodeTiled"] = recorder("VAEEncodeTiled", "encode", broken, instance=True)
        CALLS.clear()
        with self.assertRaisesRegex(ValueError, "not a memory problem"):
            seedvr2.run_seedvr2(clip, "s.safetensors", 16, 16, vae="v", seed=1, video=True)
        self.assertEqual(sum(1 for name, _ in CALLS if name == "VAEEncodeTiled"), 1, "other errors are not retried")
        del encode

    def test_windows_cover_the_clip_and_share_frames(self):
        for frames, size in ((107, 21), (22, 21), (300, 57), (58, 57), (21, 21), (5, 21), (1000, 97)):
            spans = seedvr2.windows(frames, size)
            self.assertEqual(spans[0][0], 0)
            self.assertEqual(spans[-1][1], frames)
            for (start, end) in spans:
                self.assertEqual(end - start, min(size, frames))
            for (a, b), (c, d) in zip(spans, spans[1:]):
                self.assertLess(a, c)
                self.assertGreaterEqual(b - c, min(seedvr2.WINDOW_OVERLAP, size // 2), (frames, size, spans))
            total = torch.zeros(frames)
            for at, (start, end) in enumerate(spans):
                weights = seedvr2.blend_weights(spans, at)
                self.assertEqual(weights.shape[0], end - start)
                self.assertTrue(bool((weights > 0).all()))
                total[start:end] += weights
            self.assertTrue(bool((total > 0).all()))
            if len(spans) == 2:
                self.assertTrue(torch.allclose(total, torch.ones(frames)), "two windows fade into each other exactly")

    def test_a_long_clip_goes_in_windows_and_blends_back(self):
        clip = torch.rand(60, 16, 16, 3)
        whole = seedvr2.run_seedvr2(clip, "s.safetensors", 32, 32, vae="v", seed=3, video=True)
        CALLS.clear()
        before = seedvr2._card_bytes, seedvr2._ram_bytes
        work_h, work_w = seedvr2.methods.seedvr2_work_size(32, 32)
        seedvr2._card_bytes = lambda: work_h * work_w * 3 * 4 * 25  # 25 frames fit
        seedvr2._ram_bytes = lambda result_bytes: None
        try:
            windowed = seedvr2.run_seedvr2(clip, "s.safetensors", 32, 32, vae="v", seed=3, video=True)
        finally:
            seedvr2._card_bytes, seedvr2._ram_bytes = before
        posts = [kwargs["original_resized_images"].shape[0] for name, kwargs in CALLS if name == "SeedVR2PostProcessing"]
        self.assertGreater(len(posts), 1)
        self.assertTrue(all(count == 25 for count in posts), posts)
        self.assertEqual(sum(1 for name, _ in CALLS if name == "UNETLoader"), 0, "the model stays loaded between windows")
        self.assertEqual(tuple(windowed.shape), (60, 32, 32, 3))
        # The fake chain changes each frame on its own, so the blend gives back the whole-clip result.
        self.assertTrue(torch.allclose(windowed, whole, atol=1e-5))

    def test_pictures_are_never_windowed(self):
        before = seedvr2._card_bytes
        seedvr2._card_bytes = lambda: 1
        try:
            seedvr2.run_seedvr2(torch.rand(30, 8, 8, 3), "s.safetensors", 16, 16, vae="v", seed=0)
        finally:
            seedvr2._card_bytes = before
        self.assertEqual(sum(1 for name, _ in CALLS if name == "SeedVR2PostProcessing"), 1)




class OtherPackFileTests(unittest.TestCase):
    """A SeedVR2 file made for another node pack has no prompt tensors; they are
    borrowed from a ComfyUI SeedVR2 file, or the error says where to get one."""

    PROMPTS = {"positive_conditioning": torch.full((2, 4), 0.25), "negative_conditioning": torch.full((3, 4), -0.5)}

    def setUp(self):
        from safetensors.torch import save_file

        self.save_file = save_file
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.pack = sys.modules["nodes"]
        self.before = getattr(self.pack, "NODE_CLASS_MAPPINGS", None)
        self.pack.NODE_CLASS_MAPPINGS = fake_mappings()
        seedvr2.release()
        getattr(seedvr2, "_borrowed", {}).clear()
        CALLS.clear()
        self.loaded: list = []

    def tearDown(self):
        seedvr2.release()
        getattr(seedvr2, "_borrowed", {}).clear()
        if self.before is None:
            del self.pack.NODE_CLASS_MAPPINGS
        else:
            self.pack.NODE_CLASS_MAPPINGS = self.before
        self.temp.cleanup()

    def file(self, name, prompts):
        weights = {"blocks.0.weight": torch.ones(2, 2)}
        if prompts:
            weights.update(self.PROMPTS)
        self.save_file(weights, str(self.root / name))

    def run_with(self, filename):
        from safetensors.torch import load_file

        root = self.root
        folders = types.SimpleNamespace(
            get_filename_list=lambda folder: sorted(p.name for p in root.iterdir()) if folder == "diffusion_models" else [],
            get_full_path=lambda folder, name: str(root / name) if (root / name).exists() else None,
        )
        utils = types.SimpleNamespace(load_torch_file=lambda path, safe_load=False, return_metadata=False: (load_file(path), None))
        sd = types.SimpleNamespace(load_diffusion_model_state_dict=lambda weights, model_options={}, metadata=None: self.loaded.append(weights) or "dit")
        comfy = types.SimpleNamespace(sd=sd, utils=utils)
        with patch.dict(sys.modules, {"folder_paths": folders, "comfy": comfy, "comfy.sd": sd, "comfy.utils": utils}):
            return seedvr2.run_seedvr2(torch.rand(1, 32, 32, 3), filename, 64, 64, vae="v.safetensors", seed=0)

    def test_other_pack_file_borrows_the_prompts_from_a_comfy_file(self):
        self.file("seedvr2_ema_7b_fp16.safetensors", prompts=False)
        self.file("seedvr2_3b_fp8_e4m3fn.safetensors", prompts=True)
        self.run_with("seedvr2_ema_7b_fp16.safetensors")
        self.assertNotIn("UNETLoader", [name for name, _ in CALLS])
        self.assertEqual(len(self.loaded), 1)
        weights = self.loaded[0]
        self.assertIn("blocks.0.weight", weights)
        for key, value in self.PROMPTS.items():
            self.assertTrue(torch.equal(weights[key], value), key)

    def test_other_pack_file_alone_says_where_to_get_a_comfy_file(self):
        self.file("seedvr2_ema_7b_fp16.safetensors", prompts=False)
        with self.assertRaises(RuntimeError) as caught:
            self.run_with("seedvr2_ema_7b_fp16.safetensors")
        self.assertIn("seedvr2_ema_7b_fp16.safetensors", str(caught.exception))
        self.assertIn("https://huggingface.co/Comfy-Org/SeedVR2", str(caught.exception))
        self.assertEqual(self.loaded, [])

    def test_comfy_file_loads_through_comfys_own_loader(self):
        self.file("seedvr2_3b_fp8_e4m3fn.safetensors", prompts=True)
        self.run_with("seedvr2_3b_fp8_e4m3fn.safetensors")
        self.assertIn(("UNETLoader", {"unet_name": "seedvr2_3b_fp8_e4m3fn.safetensors", "weight_dtype": "default"}), CALLS)
        self.assertEqual(self.loaded, [])


if __name__ == "__main__":
    unittest.main()
