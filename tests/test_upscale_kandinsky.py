"""Kandinsky SR in the pack: the model's shapes, the tile loop and the loader.

The model is built from ComfyUI's own Kandinsky 5 parts, so these tests need
ComfyUI. Point AUSBOSS_COMFY_ROOT at it, or keep it at ~/code/third-party/ComfyUI;
elsewhere the model tests skip and the tile tests still run.
"""

from __future__ import annotations

from functools import partial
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

from nodes import _upscale_kandinsky as ksr

COMFY = os.environ.get("AUSBOSS_COMFY_ROOT") or str(Path.home() / "code/third-party/ComfyUI")
HAVE_COMFY = os.path.isdir(os.path.join(COMFY, "comfy"))
if HAVE_COMFY:
    sys.path.append(COMFY)
    argv, sys.argv = sys.argv, [sys.argv[0], "--cpu"]
    try:
        import comfy.options
        comfy.options.enable_args_parsing()
        import comfy.ops
        from nodes import _kandinsky_sr_model as model_module
    except Exception:  # an older or broken ComfyUI: skip the model tests
        HAVE_COMFY = False
    finally:
        sys.argv = argv


def gradient(height, width):
    ys = torch.linspace(0, 1, height)[None, :, None, None]
    xs = torch.linspace(0, 1, width)[None, None, :, None]
    return torch.cat([ys.expand(1, height, width, 1), xs.expand(1, height, width, 1), (ys * xs).expand(1, height, width, 1)], -1)


class TileTests(unittest.TestCase):
    def test_positions(self):
        self.assertEqual(ksr.tile_positions(300, 512, 64), [0])
        self.assertEqual(ksr.tile_positions(512, 512, 64), [0])
        self.assertEqual(ksr.tile_positions(960, 512, 64), [0, 448])
        self.assertEqual(ksr.tile_positions(1000, 512, 64), [0, 244, 488])
        self.assertEqual(ksr.tile_positions(1280, 512, 64), [0, 384, 768])

    def test_positions_cover_the_side_with_the_fewest_tiles(self):
        for length in (513, 700, 1024, 1080, 1728, 1920, 2160, 3456, 3840, 5000):
            for tile, overlap in ((1024, 128), (512, 64), (256, 32)):
                starts = ksr.tile_positions(length, tile, overlap)
                if length <= tile:
                    self.assertEqual(starts, [0])
                    continue
                self.assertEqual(starts[0], 0)
                self.assertEqual(starts[-1] + tile, length, (length, tile))
                for a, b in zip(starts, starts[1:]):
                    self.assertGreaterEqual(a + tile - b, overlap, (length, tile, starts))
                # One tile fewer could not cover the side with that much shared.
                fewer = len(starts) - 1
                self.assertLess(fewer * tile - (fewer - 1) * overlap, length, (length, tile, starts))

    def test_a_4k_frame_takes_eight_tiles(self):
        seen = []
        ksr.upscale_tiles(torch.zeros((1, 960, 1728, 3)), 2, lambda tile: seen.append(1) or tile)
        self.assertEqual(len(seen), 8)

    def test_a_result_up_to_two_megapixels_is_one_piece(self):
        for height, width, factor, shape in (
                (480, 832, 2, (960, 1664)), (832, 480, 2, (1664, 960)), (1024, 1024, 1, (1024, 1024)),
                (433, 721, 2, (880, 1456)), (100, 100, 2, (512, 512))):
            seen = []
            picture = gradient(height, width)
            out = ksr.upscale_tiles(picture, factor, lambda tile: seen.append(tuple(tile.shape)) or tile)
            self.assertEqual(seen, [(1, *shape, 3)])
            self.assertEqual(tuple(out.shape), (1, height * factor, width * factor, 3))
        self.assertEqual(ksr.piece_size(720, 1280, 2), (1024, 1024))

    def test_window_edges(self):
        middle = ksr.hann_window(8, first=False, last=False)
        self.assertEqual(float(middle[0]), 0.0)
        self.assertAlmostEqual(float(middle[4]), 1.0)
        first = ksr.hann_window(8, first=True, last=False)
        self.assertTrue(torch.all(first[:4] == 1))
        alone = ksr.hann_window(8, first=True, last=True)
        self.assertTrue(torch.all(alone == 1))

    def test_tile_blend_identity(self):
        flat = torch.full((1, 1536, 2048, 3), 0.4)
        out = ksr.upscale_tiles(flat, 1, lambda tile: tile)
        self.assertEqual(tuple(out.shape), (1, 1536, 2048, 3))
        self.assertLess(float((out - 0.4).abs().max()), 1e-4)
        picture = gradient(1300, 1800)
        back = ksr.upscale_tiles(picture, 1, lambda tile: tile)
        self.assertLess(float((back - picture).abs().max()), 1e-4)

    def test_tiles_are_full_size(self):
        seen = []
        out = ksr.upscale_tiles(gradient(300, 700), 4, lambda tile: seen.append(tuple(tile.shape)) or tile)
        self.assertEqual(tuple(out.shape), (1, 1200, 2800, 3))
        self.assertTrue(seen and all(shape == (1, 1024, 1024, 3) for shape in seen))

    def test_timestep_index(self):
        self.assertEqual(ksr.timestep_index(0.244), 19)
        self.assertEqual(ksr.timestep_index(0.005), 0)
        with self.assertRaises(ValueError):
            ksr.timestep_index(0.2)

    def test_model_is_claimed_before_every_tile(self):
        """The VAE may push the model off the card between tiles (a small card)."""
        loads = []
        fake_mm = types.SimpleNamespace(load_models_gpu=lambda models: loads.append(list(models)))
        fake_comfy = types.ModuleType("comfy")
        fake_comfy.model_management = fake_mm
        fake_folders = types.SimpleNamespace(get_full_path_or_raise=lambda folder, name: name)
        patcher = types.SimpleNamespace(model=lambda z, index: torch.zeros_like(z), load_device="cpu")
        vae = types.SimpleNamespace(encode=lambda px: torch.zeros(1, 16, 8, 8), decode=lambda z: torch.zeros(1, 64, 64, 3))
        with patch.dict(sys.modules, {"comfy": fake_comfy, "comfy.model_management": fake_mm, "folder_paths": fake_folders}), \
                patch.object(ksr, "load_kandinsky_sr", lambda path: patcher), patch.object(ksr, "_vae", lambda name: vae):
            run_tile = ksr._tile_runner("k.safetensors", "ae.safetensors", 0.244)
            before = len(loads)
            run_tile(torch.zeros(1, 64, 64, 3))
            run_tile(torch.zeros(1, 64, 64, 3))
        self.assertEqual(len(loads) - before, 2)
        self.assertTrue(all(models == [patcher] for models in loads))

    def test_the_progress_bar_moves_with_every_piece(self):
        class Bar:
            def __init__(self, total):
                self.total, self.seen = total, []

            def update_absolute(self, value, total=None, preview=None):
                self.seen.append(value)

        for height, width, pieces in ((240, 416, 1), (960, 1728, 8)):
            bars = []
            with patch.object(ksr, "_tile_runner", lambda *a, **k: (lambda tile: tile)), \
                    patch.object(ksr, "progress_bar", lambda total: bars.append(Bar(total)) or bars[-1]):
                ksr.run_kandinsky(torch.zeros((2, height, width, 3)), "k.safetensors", height * 2, width * 2, vae="ae.safetensors")
            self.assertEqual([bar.total for bar in bars], [2 * pieces])
            self.assertEqual(bars[0].seen, list(range(1, 2 * pieces + 1)))

    def test_the_progress_bar_counts_the_whole_clip_frame_by_frame(self):
        # The node hands a clip over one frame at a time: a bar per frame would stand at 100% from the first one.
        self.assertIn("clip", ksr.methods.METHODS["kandinsky"].uses)
        seen = []

        class Bar:
            def __init__(self, total):
                self.total = total

            def update_absolute(self, value, total=None, preview=None):
                seen.append((value, self.total))

        with patch.object(ksr, "_tile_runner", lambda *a, **k: (lambda tile: tile)), patch.object(ksr, "progress_bar", Bar):
            for i in range(4):
                ksr.run_kandinsky(torch.zeros((1, 240, 416, 3)), "k.safetensors", 480, 832, vae="ae.safetensors", clip=(i, 4))
        self.assertEqual(seen, [(1, 4), (2, 4), (3, 4), (4, 4)])

    def test_exact_size(self):
        with patch.object(ksr, "_tile_runner", lambda *a, **k: (lambda tile: tile)):
            out = ksr.run_kandinsky(gradient(767, 1023), "k.safetensors", 1150, 1534, vae="ae.safetensors", creativity=4)
        self.assertEqual(tuple(out.shape), (1, 1150, 1534, 3))


@unittest.skipUnless(HAVE_COMFY, "ComfyUI is not here")
class ModelTests(unittest.TestCase):
    def tiny(self):
        torch.manual_seed(0)
        model = model_module.KandinskySR(model_dim=256, ff_dim=512, num_blocks=2, operations=comfy.ops.manual_cast,
                                         dtype=torch.float32)
        for param in model.parameters():
            torch.nn.init.normal_(param, std=0.02)
        return model

    def test_tiny_model_shapes(self):
        model = self.tiny()
        z = torch.randn(1, 16, 16, 24)
        with torch.no_grad():
            v = model(z, 19)
        self.assertEqual(tuple(v.shape), (1, 16, 16, 24))
        self.assertTrue(torch.isfinite(v).all())

    def test_timestep_changes_output(self):
        model = self.tiny()
        z = torch.randn(1, 16, 8, 8)
        with torch.no_grad():
            self.assertFalse(torch.allclose(model(z, 0), model(z, 25)))

    def test_the_last_layer_gets_one_number_type(self):
        """ComfyUI 0.50 fuses that layer's norm and shift, and mixing bf16 with float32 there made every picture black."""
        torch.manual_seed(0)
        model = model_module.KandinskySR(model_dim=256, ff_dim=512, num_blocks=1, operations=comfy.ops.manual_cast,
                                         dtype=torch.bfloat16)
        for param in model.parameters():
            torch.nn.init.normal_(param, std=0.02)
        seen = []
        model.out_layer.register_forward_pre_hook(lambda _, args: seen.extend(value.dtype for value in args))
        with torch.no_grad():
            out = model(torch.randn(1, 16, 8, 8), 19)
        self.assertEqual(len(set(seen)), 1, seen)
        self.assertTrue(torch.isfinite(out).all())

    def test_state_dict_names_match_the_file(self):
        model = self.tiny()
        names = set(model.state_dict())
        for name in ("visual_embeddings.in_layer.weight", "out_layer.modulation.out_layer.weight", "time_embed_table",
                     "visual_transformer_blocks.1.self_attention.query_norm.weight",
                     "visual_transformer_blocks.1.visual_modulation_table", "visual_transformer_blocks.1.xattn_bias_table",
                     "visual_transformer_blocks.0.feed_forward.out_layer.weight"):
            self.assertIn(name, names)
        self.assertFalse(any("norm.weight" in n and "query_norm" not in n and "key_norm" not in n for n in names))

    def test_cache_stamp(self):
        builds = []
        with tempfile.NamedTemporaryFile(suffix=".safetensors") as handle, \
                patch.object(ksr, "_build_patcher", lambda path: builds.append(path) or object()):
            ksr.release()
            first = ksr.load_kandinsky_sr(handle.name)
            second = ksr.load_kandinsky_sr(handle.name)
        self.assertIs(first, second)
        self.assertEqual(len(builds), 1)
        ksr.release()

    def test_the_int8_file_loads_and_matches(self):
        """ComfyUI's own template uses the 4 GB INT8 file: its layers carry a scale and a format note."""
        import json

        from safetensors.torch import save_file

        plain = self.tiny()
        weights = {name: tensor.clone().contiguous() for name, tensor in plain.state_dict().items()}
        packed = {}
        for name, tensor in weights.items():
            layer = name.rsplit(".", 1)[0]
            if "visual_transformer_blocks" not in name or tensor.ndim != 2 or not name.endswith("layer.weight"):
                packed[name] = tensor
                continue
            scale = tensor.abs().amax(dim=1, keepdim=True) / 127
            packed[name] = (tensor / scale).round().to(torch.int8)
            packed[f"{layer}.weight_scale"] = scale
            packed[f"{layer}.comfy_quant"] = torch.tensor(list(json.dumps({"format": "int8_tensorwise"}).encode()), dtype=torch.uint8)
        self.assertGreater(len(packed), len(weights))
        z = torch.randn(1, 16, 16, 16)
        small = partial(model_module.KandinskySR, model_dim=256, ff_dim=512)
        with tempfile.TemporaryDirectory() as folder:
            results = []
            for label, tensors in (("plain", weights), ("int8", packed)):
                path = os.path.join(folder, f"{label}.safetensors")
                save_file(tensors, path)
                with patch.object(ksr.methods, "KANDINSKY_SR_MARKERS", {"time_embed_table": [26, 512]}), \
                        patch.object(model_module, "KandinskySR", small):
                    patcher = ksr._build_patcher(path)
                with torch.no_grad():
                    results.append(patcher.model(z, 19))
        off = (results[0] - results[1]).abs().max() / results[0].abs().max()
        self.assertLess(float(off), 0.05)

    def test_a_vae_of_another_kind_is_refused(self):
        class Loader:
            channels = 128

            def load_vae(self, vae_name):
                return (types.SimpleNamespace(latent_channels=Loader.channels),)

        ksr.release()
        with patch.object(ksr, "_core_nodes", lambda: {"VAELoader": Loader}):
            with self.assertRaises(ksr.methods.WrongVae) as caught:
                ksr._vae("flux2-vae.safetensors")
            self.assertIn("FLUX.1", str(caught.exception))
            Loader.channels = 16
            self.assertEqual(ksr._vae("ae.safetensors").latent_channels, 16)
        ksr.release()

    def test_a_video_vae_with_16_channels_is_refused(self):
        class Loader:
            def load_vae(self, vae_name):  # Wan 2.1's VAE: 16 channels, but its latent has time in it
                return (types.SimpleNamespace(latent_channels=16, latent_dim=3),)

        ksr.release()
        with patch.object(ksr, "_core_nodes", lambda: {"VAELoader": Loader}):
            with self.assertRaises(ksr.methods.WrongVae):
                ksr._vae("Kandinsky/wan_2.1_vae.safetensors")
        ksr.release()


if __name__ == "__main__":
    unittest.main()
