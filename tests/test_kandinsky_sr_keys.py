"""The official Kandinsky ImageSR 2.0 file holds the tensors the pack's model reads.

Runs only where the file is installed (it is 7.4 GB); elsewhere it skips.
Point AUSBOSS_KANDINSKY_SR at the file, or keep it where ComfyUI next to this
pack keeps it.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes import _upscale_methods as methods

EXPECTED_KEYS_SAMPLE = {
    "visual_embeddings.in_layer.weight": [2560, 64],
    "out_layer.out_layer.weight": [64, 2560],
    "out_layer.modulation.out_layer.weight": [5120, 512],
    "time_embed_table": [26, 512],
    "visual_transformer_blocks.0.self_attention.to_query.weight": [2560, 2560],
    "visual_transformer_blocks.0.self_attention.query_norm.weight": [128],
    "visual_transformer_blocks.0.feed_forward.in_layer.weight": [10240, 2560],
    "visual_transformer_blocks.0.visual_modulation_table": [26, 15360],
    "visual_transformer_blocks.49.xattn_bias_table": [26, 2560],
    "visual_transformer_blocks.49.feed_forward.out_layer.weight": [2560, 10240],
}

CANDIDATES = [
    os.environ.get("AUSBOSS_KANDINSKY_SR", ""),
    str(ROOT.parents[3] / "third-party/ComfyUI/models/diffusion_models/kandinsky_image_sr_2.0/diffusion_pytorch_model.safetensors"),
    str(Path.home() / "code/third-party/ComfyUI/models/diffusion_models/kandinsky_image_sr_2.0/diffusion_pytorch_model.safetensors"),
]
COMFY = os.environ.get("AUSBOSS_COMFY_ROOT") or str(Path.home() / "code/third-party/ComfyUI")
FILE = next((path for path in CANDIDATES if path and os.path.isfile(path)), None)


@unittest.skipUnless(FILE, "the Kandinsky ImageSR 2.0 file is not installed here")
class KandinskyKeysTests(unittest.TestCase):
    def test_expected_keys(self):
        header = methods._header(FILE)
        for name, shape in EXPECTED_KEYS_SAMPLE.items():
            self.assertIn(name, header)
            self.assertEqual(list(header[name]["shape"]), shape, name)
        blocks = {key.split(".")[1] for key in header if key.startswith("visual_transformer_blocks.")}
        self.assertEqual(len(blocks), 50)
        self.assertFalse(any("cross_attention" in key or key.startswith("text_") for key in header))

    @unittest.skipUnless(os.path.isdir(os.path.join(COMFY, "comfy")), "ComfyUI is not here")
    def test_full_model_matches_the_file(self):
        """Every tensor the pack's model has is in the file with the same shape, and no other."""
        sys.path.append(COMFY)
        argv, sys.argv = sys.argv, [sys.argv[0], "--cpu"]
        try:
            import comfy.options
            comfy.options.enable_args_parsing()
            import comfy.ops
            from nodes._kandinsky_sr_model import KandinskySR
        finally:
            sys.argv = argv
        model = KandinskySR(operations=comfy.ops.manual_cast, device="meta", dtype=torch.bfloat16)
        ours = {name: list(tensor.shape) for name, tensor in model.state_dict().items()}
        header = {name: list(entry["shape"]) for name, entry in methods._header(FILE).items() if name != "__metadata__"}
        self.assertEqual(sorted(ours), sorted(header))
        self.assertEqual(ours, header)

    def test_recognised(self):
        self.assertTrue(methods.is_kandinsky_sr(FILE))


if __name__ == "__main__":
    unittest.main()
