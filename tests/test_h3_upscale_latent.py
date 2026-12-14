"""H3 Upscale Latent: sizes, the upscaler's forward pass on small made-up weights, and the sound lock."""

from __future__ import annotations

from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

try:
    import torch
except ImportError:  # the standard-library run has no torch
    torch = None


def _tiny_upscaler(channels=32, blocks=2):
    """Random weights in the upscaler's layout: res blocks with a time block after every other one."""
    g = torch.Generator().manual_seed(1)

    def r(*shape):
        return torch.randn(*shape, generator=g) * 0.05

    sd = {
        "conv_in.weight": r(channels, 24, 3, 3, 3), "conv_in.bias": r(channels),
        "embed.0.weight": r(64, 1), "embed.0.bias": r(64),
        "embed.2.weight": r(64, 64), "embed.2.bias": r(64),
        "norm_out.weight": torch.ones(channels), "norm_out.bias": torch.zeros(channels),
        "conv_out.weight": r(24, channels, 3, 3, 3), "conv_out.bias": r(24),
    }
    for side in ("in_blocks", "out_blocks"):
        i = 0
        for b in range(blocks):
            p = f"{side}.{i}."
            sd.update({
                p + "in_layers.0.weight": torch.ones(channels), p + "in_layers.0.bias": torch.zeros(channels),
                p + "in_layers.2.weight": r(channels, channels, 3, 3, 3), p + "in_layers.2.bias": r(channels),
                p + "emb_layers.1.weight": r(2 * channels, 64), p + "emb_layers.1.bias": r(2 * channels),
                p + "out_norm.weight": torch.ones(channels), p + "out_norm.bias": torch.zeros(channels),
                p + "out_layers.2.weight": r(channels, channels, 3, 3, 3), p + "out_layers.2.bias": r(channels),
            })
            i += 1
            if b % 2 == 0:
                p = f"{side}.{i}."
                sd.update({
                    p + "norm.weight": torch.ones(channels), p + "norm.bias": torch.zeros(channels),
                    p + "dwconv.weight": r(channels, 1, 5, 1, 1), p + "dwconv.bias": r(channels),
                    p + "pwconv.weight": r(channels, channels, 1, 1, 1), p + "pwconv.bias": r(channels),
                })
                i += 1
    return sd


class SizeTests(unittest.TestCase):
    def setUp(self):
        from nodes import _h3_upscale_helpers as h3

        self.h3 = h3

    def test_short_edge_keeps_shape_on_multiples_of_32(self):
        # 720x1280 portrait to a 1088 short edge, as the old Regenerate maths did.
        self.assertEqual(self.h3.target_size(720, 1280, 1088), (1088, 1920))
        self.assertEqual(self.h3.target_size(1280, 704, 1088), (1984, 1088))
        w, h = self.h3.target_size(736, 1328, 1088)
        self.assertEqual((w % 32, h % 32), (0, 0))
        self.assertEqual(w, 1088)

    def test_never_smaller(self):
        self.assertEqual(self.h3.target_size(1088, 1920, 768), (1088, 1920))
        self.assertEqual(self.h3.target_size(1088, 1920, 1088), (1088, 1920))

    def test_frames_from_latent_length(self):
        # 17k + 5 frames make 5k + 2 latent frames.
        for k in range(6):
            self.assertEqual(self.h3.frames_for_latent_t(5 * k + 2), 17 * k + 5)
        self.assertEqual(self.h3.audio_latent_t(72), 120)
        self.assertEqual(self.h3.audio_latent_t(241), 402)

    def test_scale_label_is_the_mean_ratio(self):
        self.assertAlmostEqual(self.h3.scale_label(720, 1280, 1088, 1920), (1088 / 720 + 1.5) / 2)


@unittest.skipIf(torch is None, "needs torch")
class UpscalerTests(unittest.TestCase):
    def setUp(self):
        from nodes import _h3_upscale_helpers as h3

        self.h3 = h3

    def test_reads_the_layout_and_prefix(self):
        sd = {"upscaler." + k: v for k, v in _tiny_upscaler().items()}
        sd["ema.something"] = torch.zeros(1)
        net = self.h3.read_upscaler(sd)
        self.assertEqual([k for k, _ in net["in"]], ["res", "time", "res"])
        self.assertEqual(net["channels"], 32)

    def test_refuses_other_files(self):
        with self.assertRaises(ValueError) as caught:
            self.h3.read_upscaler({"model.diffusion_model.x": torch.zeros(1)}, "hunyuan.safetensors")
        self.assertIn("hunyuan.safetensors", str(caught.exception))
        wrong = _tiny_upscaler()
        wrong["conv_in.weight"] = torch.zeros(32, 16, 3, 3, 3)  # 16 channels: an LTX or Hunyuan latent
        with self.assertRaises(ValueError):
            self.h3.read_upscaler(wrong)

    def test_forward_makes_the_new_size_and_keeps_dtype(self):
        net = self.h3.read_upscaler(_tiny_upscaler())
        video = torch.randn(1, 24, 7, 4, 6, dtype=torch.float16)
        out = self.h3.upscale_video_latent(net, video, (6, 9), 1.5, device=torch.device("cpu"))
        self.assertEqual(tuple(out.shape), (1, 24, 7, 6, 9))
        self.assertEqual(out.dtype, torch.float16)
        self.assertTrue(torch.isfinite(out.float()).all())

    def test_forward_refuses_a_non_h3_latent(self):
        net = self.h3.read_upscaler(_tiny_upscaler())
        with self.assertRaises(ValueError):
            self.h3.upscale_video_latent(net, torch.zeros(1, 16, 3, 4, 4), (8, 8), 2.0)

    def test_waveform_fit_is_real_silence(self):
        mono = torch.ones(1, 1, 10)
        fitted = self.h3.fit_waveform(mono, 16)
        self.assertEqual(tuple(fitted.shape), (1, 2, 16))
        self.assertTrue((fitted[..., 10:] == 0).all())
        self.assertEqual(tuple(self.h3.fit_waveform(torch.ones(1, 2, 40), 16).shape), (1, 2, 16))

    def test_audio_latent_fit_repeats_the_last_frame(self):
        lat = torch.arange(6.0).view(1, 1, 2, 3)
        longer = self.h3.fit_audio_latent(lat, 5)
        self.assertEqual(tuple(longer.shape), (1, 1, 2, 5))
        self.assertTrue((longer[..., 3:] == lat[..., 2:3]).all())
        self.assertEqual(self.h3.fit_audio_latent(lat, 2).shape[-1], 2)


class _NestedTensor:
    def __init__(self, tensors):
        self.tensors = list(tensors)
        self.is_nested = True

    def unbind(self):
        return self.tensors


class _AudioVAE:
    audio_sample_rate = 32000

    def __init__(self):
        self.seen = []

    def encode(self, wave):  # [1, L, 2], like ComfyUI's VAE wrapper takes it
        self.seen.append(tuple(wave.shape))
        return torch.full((1, 32, 2, -(-wave.shape[1] // 800)), 0.5)


@unittest.skipIf(torch is None, "needs torch")
class NodeTests(unittest.TestCase):
    def setUp(self):
        self.saved = {k: sys.modules.get(k) for k in ("comfy", "comfy.nested_tensor", "comfy.model_management", "comfy.audio")}
        comfy = types.ModuleType("comfy")
        nested = types.ModuleType("comfy.nested_tensor")
        nested.NestedTensor = _NestedTensor
        mm = types.ModuleType("comfy.model_management")
        mm.get_torch_device = lambda: torch.device("cpu")
        mm.intermediate_device = lambda: torch.device("cpu")
        mm.free_memory = lambda *a, **k: None
        mm.soft_empty_cache = lambda *a, **k: None
        audio = types.ModuleType("comfy.audio")
        audio.resample = lambda w, a, b: w[..., :: max(1, a // b)]
        comfy.nested_tensor, comfy.model_management, comfy.audio = nested, mm, audio
        sys.modules.update({"comfy": comfy, "comfy.nested_tensor": nested, "comfy.model_management": mm, "comfy.audio": audio})
        from nodes.node_h3_upscale_latent import AusBossH3UpscaleLatent

        self.node = AusBossH3UpscaleLatent()

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    def test_contract(self):
        inputs = AusBossH3UpscaleLatentInputs()
        self.assertEqual(list(inputs["required"]), ["latent", "upscale_model", "short_edge"])
        self.assertEqual(list(inputs["optional"]), ["audio", "audio_vae"])
        from nodes.node_h3_upscale_latent import AusBossH3UpscaleLatent

        self.assertEqual(AusBossH3UpscaleLatent.RETURN_NAMES, ("latent", "width", "height", "frames"))
        self.assertIn("ausboss", AusBossH3UpscaleLatent.SEARCH_ALIASES)

    def test_same_size_locks_the_clip_sound(self):
        video = torch.randn(1, 24, 7, 45, 80)  # 720x1280, 22 frames
        vae = _AudioVAE()
        sound = {"waveform": torch.randn(1, 2, 48000), "sample_rate": 48000}
        latent, w, h, frames = self.node.upscale({"samples": video}, "x", 720, audio=sound, audio_vae=vae)
        self.assertEqual((w, h, frames), (1280, 720, 22))
        v, a = latent["samples"].unbind()
        self.assertTrue(torch.equal(v, video))
        self.assertEqual(tuple(a.shape), (1, 32, 2, 37))  # round(22 / 24 * 40)
        self.assertEqual(vae.seen, [(1, 37 * 800, 2)])
        vm, am = latent["noise_mask"].unbind()
        self.assertTrue((vm == 1).all() and (am == 0).all())
        self.assertEqual(tuple(am.shape), (1, 1, 2, 37))

    def test_h3_latent_keeps_its_own_sound(self):
        video = torch.randn(1, 24, 2, 4, 4)
        audio = torch.randn(1, 32, 2, 8)
        latent, *_ = self.node.upscale({"samples": _NestedTensor((video, audio))}, "x", 64)
        self.assertTrue(torch.equal(latent["samples"].unbind()[1], audio))
        self.assertTrue((latent["noise_mask"].unbind()[1] == 0).all())

    def test_no_sound_leaves_it_free(self):
        latent, *_ = self.node.upscale({"samples": torch.randn(1, 24, 2, 4, 4)}, "x", 64)
        self.assertTrue((latent["noise_mask"].unbind()[1] == 1).all())

    def test_audio_vae_alone_locks_silence(self):
        vae = _AudioVAE()
        latent, *_ = self.node.upscale({"samples": torch.randn(1, 24, 2, 4, 4)}, "x", 64, audio_vae=vae)
        self.assertEqual(len(vae.seen), 1)
        self.assertTrue((latent["noise_mask"].unbind()[1] == 0).all())

    def test_audio_without_vae_says_so(self):
        with self.assertRaises(ValueError) as caught:
            self.node.upscale({"samples": torch.randn(1, 24, 2, 4, 4)}, "x", 64,
                              audio={"waveform": torch.zeros(1, 2, 10), "sample_rate": 32000})
        self.assertIn("audio_vae", str(caught.exception))

    def test_refuses_a_picture_latent(self):
        with self.assertRaises(ValueError):
            self.node.upscale({"samples": torch.randn(1, 4, 64, 64)}, "x", 1088)


def AusBossH3UpscaleLatentInputs():
    from nodes.node_h3_upscale_latent import AusBossH3UpscaleLatent

    return AusBossH3UpscaleLatent.INPUT_TYPES()


if __name__ == "__main__":
    unittest.main()
