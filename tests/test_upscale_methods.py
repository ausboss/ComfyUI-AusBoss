from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes import _upscale_methods as methods


def write_header(path: Path, keys: dict) -> None:
    """A safetensors file with only a header: enough for a header read."""
    header = json.dumps({name: {"dtype": "BF16", "shape": shape, "data_offsets": [0, 0]} for name, shape in keys.items()}).encode()
    path.write_bytes(struct.pack("<Q", len(header)) + header)


class FakeFolders:
    def __init__(self, root: Path, lists: dict):
        self.root = root
        self.lists = lists

    def get_filename_list(self, folder):
        return list(self.lists.get(folder, []))

    def get_full_path(self, folder, name):
        path = self.root / folder / name
        return str(path) if path.exists() else None


class SizeTests(unittest.TestCase):
    def test_plan_size_odd(self):
        self.assertEqual(methods.plan_size(767, 1023, 2), (1534, 2046))
        self.assertEqual(methods.plan_size(767, 1023, 1.5), (1150, 1534))

    def test_check_size_refuses(self):
        with self.assertRaises(ValueError) as caught:
            methods.check_size(4000, 4000, 4)
        message = str(caught.exception)
        self.assertIn("128", message)
        self.assertIn("2.5", message)
        methods.check_size(4000, 4000, 2.5)  # 100 MP fits

    def test_kandinsky_step(self):
        for scale, step in [(1, 1), (1.5, 2), (2, 2), (2.5, 4), (4, 4)]:
            self.assertEqual(methods.kandinsky_step(scale), step, scale)

    def test_kandinsky_timestep_defaults(self):
        self.assertEqual(methods.kandinsky_timestep(1, 4), 0.05)
        self.assertEqual(methods.kandinsky_timestep(2, 4), 0.15)
        self.assertEqual(methods.kandinsky_timestep(4, 4), 0.244)
        for step in (1, 2, 4):
            levels = [methods.kandinsky_timestep(step, level) for level in range(9)]
            self.assertEqual(levels, sorted(levels))
        self.assertEqual(methods.kandinsky_timestep(2, 99), methods.kandinsky_timestep(2, 8))

    def test_seedvr2_work_size(self):
        for height, width in [(3072, 4096), (512, 512), (767, 1023)]:
            h, w = methods.seedvr2_work_size(height, width)
            self.assertLessEqual(h * w, 12_000_000)
            self.assertEqual(h % 32, 0)
            self.assertEqual(w % 32, 0)
            self.assertLess(abs((w / h) / (width / height) - 1), 0.05)
        self.assertEqual(methods.seedvr2_work_size(512, 512), (512, 512))


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        (root / "diffusion_models" / "ksr").mkdir(parents=True)
        (root / "diffusion_models" / "seedvr").mkdir(parents=True)
        write_header(root / "diffusion_models" / "ksr" / "diffusion_pytorch_model.safetensors", dict(methods.KANDINSKY_SR_MARKERS))
        write_header(root / "diffusion_models" / "flux.safetensors", {"double_blocks.0.img_attn.qkv.weight": [9216, 3072]})
        (root / "diffusion_models" / "seedvr" / "seedvr2_3b_int8_convrot.safetensors").write_bytes(b"x")
        self.folders = FakeFolders(root, {
            "diffusion_models": ["flux.safetensors", "ksr/diffusion_pytorch_model.safetensors", "seedvr/seedvr2_3b_int8_convrot.safetensors"],
            "upscale_models": ["4x-UltraSharp.pth"],
            "vae": ["ae.safetensors", "seedvr2_ema_vae_fp16.safetensors", "flux_vae.safetensors", "sdxl_vae.safetensors"],
        })
        self.old = sys.modules.get("folder_paths")
        sys.modules["folder_paths"] = self.folders
        methods._kind_cache.clear()

    def tearDown(self):
        if self.old is None:
            sys.modules.pop("folder_paths", None)
        else:
            sys.modules["folder_paths"] = self.old
        self.temp.cleanup()

    def test_choices_roundtrip(self):
        choices = methods.list_choices()
        self.assertEqual(choices, [
            "SeedVR2 · seedvr/seedvr2_3b_int8_convrot.safetensors",
            "Kandinsky SR · ksr/diffusion_pytorch_model.safetensors",
            "Model · 4x-UltraSharp.pth",
        ])
        for choice in choices:
            method, filename = methods.parse_choice(choice)
            self.assertIn(filename, choice)
            self.assertTrue(choice.startswith(method.prefix + " · "))

    def test_a_flash_file_is_not_offered(self):
        """Kandinsky ImageSR 2.0 Flash has the same tables but other layers: this node can't run it."""
        flash = {name: shape for name, shape in methods.KANDINSKY_SR_MARKERS.items() if "to_query" not in name}
        flash["visual_transformer_blocks.0.self_attention.qkv.weight"] = [4608, 2560]
        path = Path(self.temp.name) / "diffusion_models" / "flash.safetensors"
        write_header(path, flash)
        self.assertFalse(methods.is_kandinsky_sr(str(path)))

    def test_unknown_choice(self):
        for bad in ["", "Nope · x", "SeedVR2", 5]:
            with self.assertRaises(ValueError):
                methods.parse_choice(bad)

    def test_vae_choices(self):
        self.assertEqual(methods.vae_choices(methods.METHODS["seedvr2"]), ["seedvr2_ema_vae_fp16.safetensors"])
        self.assertEqual(methods.vae_choices(methods.METHODS["kandinsky"]), ["ae.safetensors", "flux_vae.safetensors"])
        self.assertEqual(methods.vae_choices(methods.METHODS["classic"]), [])

    def test_default_vae_goes_hint_by_hint(self):
        with patch.object(methods, "_folders", lambda: type("F", (), {"get_filename_list": staticmethod(
                lambda folder: ["flux/ultraflux.safetensors", "ae.safetensors", "seedvr2_ema_vae_fp16.safetensors"])})):
            self.assertEqual(methods.default_vae(methods.METHODS["kandinsky"]), "ae.safetensors")
            self.assertEqual(methods.default_vae(methods.METHODS["seedvr2"]), "seedvr2_ema_vae_fp16.safetensors")
            self.assertIsNone(methods.default_vae(methods.METHODS["classic"]))

    def test_scan_keeps_only_a_yes_or_no_and_reads_once(self):
        path = Path(self.temp.name) / "diffusion_models" / "ksr2.safetensors"
        write_header(path, dict(methods.KANDINSKY_SR_MARKERS))
        methods._kind_cache.clear()
        reads = []
        real = methods._header
        with patch.object(methods, "_header", lambda p: reads.append(p) or real(p)):
            self.assertTrue(methods.is_kandinsky_sr(str(path)))
            self.assertTrue(methods.is_kandinsky_sr(str(path)))
        self.assertEqual(len(reads), 1)
        self.assertTrue(all(isinstance(v, bool) for v in methods._kind_cache.values()))
        with patch.object(methods, "KIND_CACHE_LIMIT", 2):
            for n in range(5):
                other = path.with_name(f"x{n}.safetensors")
                write_header(other, {"a": [1]})
                methods.is_kandinsky_sr(str(other))
            self.assertLessEqual(len(methods._kind_cache), 2)

    def test_header_not_safetensors(self):
        root = Path(self.temp.name) / "diffusion_models"
        (root / "broken.safetensors").write_bytes(b"\xff" * 16)
        self.assertFalse(methods.is_kandinsky_sr(str(root / "broken.safetensors")))
        self.assertFalse(methods.is_kandinsky_sr(str(root / "missing.safetensors")))


    def test_later_flux_vaes_do_not_suit_kandinsky(self):
        kandinsky = methods.METHODS["kandinsky"]
        for name in ("flux2-vae.safetensors", "FLUX.2/flux2_vae.safetensors", "flux_2_vae.safetensors", "flux3_vae.safetensors"):
            self.assertFalse(methods.vae_matches(kandinsky, name), name)
        for name in ("flux_vae.safetensors", "FLUX/flux1-vae.safetensors", "ae.safetensors", "flux-vae-bf16.safetensors"):
            self.assertTrue(methods.vae_matches(kandinsky, name), name)


if __name__ == "__main__":
    unittest.main()
