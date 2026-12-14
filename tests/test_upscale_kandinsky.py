"""Kandinsky SR in the pack: the model's shapes, the tile loop and the loader.

The model is built from ComfyUI's own Kandinsky 5 parts, so these tests need
ComfyUI. Point AUSBOSS_COMFY_ROOT at it, or keep it at ~/code/third-party/ComfyUI;
elsewhere the model tests skip and the tile tests still run.
"""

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
