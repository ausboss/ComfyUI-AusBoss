"""Offline tests for Follow Video Latent (stubbed ComfyUI, no model)."""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path

import torch
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]


class FakeNested:
    is_nested = True

    def __init__(self, parts):
        self.parts = tuple(parts)

    def unbind(self):
        return self.parts


def _upscale(samples, width, height, method, crop):
    # Like ComfyUI's common_upscale: "center" cuts the middle to the new shape first, and lanczos goes through
    # 8 bit, truncating.
    if crop == "center":
        old_w, old_h = samples.shape[-1], samples.shape[-2]
        old_aspect, new_aspect = old_w / old_h, width / height
        x = y = 0
        if old_aspect > new_aspect:
            x = round((old_w - old_w * (new_aspect / old_aspect)) / 2)
        elif old_aspect < new_aspect:
            y = round((old_h - old_h * (old_aspect / new_aspect)) / 2)
        samples = samples.narrow(-2, y, old_h - y * 2).narrow(-1, x, old_w - x * 2)
    if method == "lanczos":
        samples = torch.floor(samples.clamp(0, 1) * 255) / 255
    return F.interpolate(samples, size=(height, width), mode="bilinear", align_corners=False)


comfy = sys.modules.setdefault("comfy", types.ModuleType("comfy"))
nested_mod = types.ModuleType("comfy.nested_tensor")
nested_mod.NestedTensor = FakeNested
utils_mod = types.ModuleType("comfy.utils")
utils_mod.common_upscale = _upscale
sys.modules["comfy.nested_tensor"] = nested_mod
sys.modules["comfy.utils"] = utils_mod
comfy.nested_tensor = nested_mod
comfy.utils = utils_mod

from nodes._follow_video_latent_helpers import fit_frames, frames_needed, held_steps, level_strength, step_spans
from nodes.node_follow_video_latent import AusBossFollowVideoLatent


class FakeVAE:
    """Packs frames like the H3 VAE: 17 x k + 5 frames -> 5 x k + 2 steps, 16 px per cell."""

    def __init__(self, channels=4):
        self.channels = channels
        self.seen = None

    def encode(self, frames):
        self.seen = frames
        n, h, w = frames.shape[0], frames.shape[1], frames.shape[2]
        steps = total = 0
        while total < n:
            total += step_spans(steps + 1)[-1]
            steps += 1
        return torch.zeros((1, self.channels, steps, h // 16, w // 16))


def h3_latent(steps=7, height=4, width=6, batch=1):
    video = torch.zeros((batch, 4, steps, height, width))
    audio = torch.zeros((batch, 8, 30))
    return {"samples": FakeNested((video, audio))}


class HelperTests(unittest.TestCase):
    def test_spans_repeat_one_then_four_fours(self):
        self.assertEqual(step_spans(7), [1, 4, 4, 4, 4, 1, 4])

    def test_frames_needed_matches_h3_lengths(self):
        # H3 makes 5 x k + 2 steps for 17 x k + 5 frames.
        for k in range(4):
            self.assertEqual(frames_needed(5 * k + 2), 17 * k + 5)

    def test_held_steps_counts_only_whole_steps(self):
        self.assertEqual(held_steps(12, 0), 0)
        self.assertEqual(held_steps(12, 1), 1)
        self.assertEqual(held_steps(12, 4), 1)
        self.assertEqual(held_steps(12, 5), 2)
        self.assertEqual(held_steps(12, 39), 12)  # 1+4+4+4+4 + 1+4+4+4+4 + 1+4 = 39
        self.assertEqual(held_steps(12, 38), 11)

    def test_short_clip_repeats_its_last_frame(self):
        frames = torch.arange(3, dtype=torch.float32).view(3, 1, 1, 1).expand(3, 2, 2, 4)
        fitted = fit_frames(frames, 5)
        self.assertEqual(fitted.shape, (5, 2, 2, 3))
        self.assertTrue(torch.all(fitted[3:] == 2))

    def test_levels_and_custom(self):
        self.assertEqual(level_strength("normal"), 0.98)
        self.assertEqual(level_strength("off"), 1.0)
        self.assertEqual(level_strength("custom", 0.95), 0.95)
        with self.assertRaises(ValueError):
            level_strength("tight")


class NodeTests(unittest.TestCase):
    def setUp(self):
        self.node = AusBossFollowVideoLatent()
        self.frames = torch.rand((30, 70, 100, 3))

    def test_off_passes_the_latent_through(self):
        latent = h3_latent()
        vae = FakeVAE()
        (out,) = self.node.follow_video(latent, vae, self.frames, "off")
        self.assertIs(out, latent)
        self.assertIsNone(vae.seen)

    def test_normal_sets_the_mask_and_encodes_the_needed_frames(self):
        vae = FakeVAE()
        (out,) = self.node.follow_video(h3_latent(steps=7), vae, self.frames, "normal")
        self.assertEqual(vae.seen.shape, (frames_needed(7), 64, 96, 3))
        video_mask, audio_mask = out["noise_mask"].unbind()
        self.assertTrue(torch.allclose(video_mask, torch.full_like(video_mask, 0.98)))
        self.assertTrue(torch.all(audio_mask == 1))

    def test_hold_frames_zero_the_whole_steps_they_fill(self):
        (out,) = self.node.follow_video(h3_latent(steps=7), FakeVAE(), self.frames, "normal",
                                       hold_frames=torch.ones((9, 70, 100, 3)))
        video_mask = out["noise_mask"].unbind()[0]
        self.assertTrue(torch.all(video_mask[:, :, :3] == 0))
        self.assertTrue(torch.allclose(video_mask[:, :, 3:], torch.full_like(video_mask[:, :, 3:], 0.98)))

    def test_off_ignores_hold_frames(self):
        latent = h3_latent()
        (out,) = self.node.follow_video(latent, FakeVAE(), self.frames, "off", hold_frames=torch.ones((9, 70, 100, 3)))
        self.assertIs(out, latent)

    def test_custom_uses_the_strength(self):
        (out,) = self.node.follow_video(h3_latent(), FakeVAE(), self.frames, "custom", strength=0.95)
        video_mask = out["noise_mask"].unbind()[0]
        self.assertTrue(torch.allclose(video_mask, torch.full_like(video_mask, 0.95)))

    def test_hold_switch_off_holds_nothing(self):
        (out,) = self.node.follow_video(h3_latent(steps=7), FakeVAE(), self.frames, "normal",
                                       hold_frames=torch.ones((9, 70, 100, 3)), hold=False)
        self.assertTrue(torch.all(out["noise_mask"].unbind()[0] > 0))

    def test_keep_pins_the_white_area_even_at_strength_one(self):
        # Side by side: the original on the left stays as it is, the right half is all new.
        keep = torch.zeros((3, 64, 96))
        keep[1, :, :48] = 1.0  # one frame is enough: the union over frames counts
        (out,) = self.node.follow_video(h3_latent(steps=7, height=4, width=6), FakeVAE(), self.frames, "custom",
                                       strength=1.0, keep=keep)
        video_mask = out["noise_mask"].unbind()[0]
        self.assertTrue(torch.all(video_mask[..., :3] == 0))
        self.assertTrue(torch.all(video_mask[..., 3:] == 1))

    def test_keep_multiplies_into_the_follow_mask(self):
        keep = torch.zeros((64, 96))
        keep[:, 48:] = 1.0
        (out,) = self.node.follow_video(h3_latent(steps=7, height=4, width=6), FakeVAE(), self.frames, "normal",
                                       keep=keep, hold_frames=torch.ones((9, 70, 100, 3)))
        video_mask = out["noise_mask"].unbind()[0]
        self.assertTrue(torch.all(video_mask[:, :, :3] == 0))
        self.assertTrue(torch.all(video_mask[..., 3:] == 0))
        self.assertTrue(torch.allclose(video_mask[:, :, 3:, :, :3], torch.full_like(video_mask[:, :, 3:, :, :3], 0.98)))

    def test_off_ignores_keep(self):
        latent = h3_latent()
        (out,) = self.node.follow_video(latent, FakeVAE(), self.frames, "off", keep=torch.ones((64, 96)))
        self.assertIs(out, latent)

    def test_batch_above_one_stops_with_a_message(self):
        with self.assertRaisesRegex(ValueError, "batch size to 1"):
            self.node.follow_video(h3_latent(batch=2), FakeVAE(), self.frames, "normal")

    def test_a_non_h3_latent_stops_with_a_message(self):
        with self.assertRaisesRegex(ValueError, "MiniMax H3"):
            self.node.follow_video({"samples": torch.zeros((1, 4, 7, 4, 6))}, FakeVAE(), self.frames, "normal")

    def test_frames_at_the_latent_size_reach_the_vae_as_they_are(self):
        # Values between 8-bit steps: a pass through 8 bit would round them down.
        frames = torch.full((30, 64, 96, 3), 0.5 + 0.3 / 255)
        vae = FakeVAE()
        self.node.follow_video(h3_latent(steps=7, height=4, width=6), vae, frames, "normal")
        self.assertTrue(torch.equal(vae.seen, frames[:frames_needed(7)]))

    def test_held_frames_never_write_into_the_clip_frames(self):
        frames = torch.zeros((30, 64, 96, 3))
        vae = FakeVAE()
        self.node.follow_video(h3_latent(steps=7, height=4, width=6), vae, frames, "normal",
                               hold_frames=torch.ones((9, 64, 96, 3)))
        self.assertTrue(torch.all(frames == 0))
        self.assertTrue(torch.all(vae.seen[:9] == 1))
        self.assertTrue(torch.all(vae.seen[9:] == 0))

    def test_other_sizes_are_resized_without_darkening(self):
        frames = torch.full((30, 70, 100, 3), 0.5 + 0.3 / 255)
        vae = FakeVAE()
        self.node.follow_video(h3_latent(steps=7, height=4, width=6), vae, frames, "normal")
        self.assertEqual(tuple(vae.seen.shape), (frames_needed(7), 64, 96, 3))
        self.assertAlmostEqual(float(vae.seen.mean()), 0.5 + 0.3 / 255, places=5)

    def test_a_wider_clip_is_cut_to_the_middle(self):
        # 64 x 192 into 64 x 96: only the middle half is kept, as before.
        frames = torch.zeros((30, 64, 192, 3))
        frames[:, :, 48:144] = 1.0
        vae = FakeVAE()
        self.node.follow_video(h3_latent(steps=7, height=4, width=6), vae, frames, "normal")
        self.assertTrue(torch.allclose(vae.seen, torch.ones_like(vae.seen), atol=1e-5))

    def test_lazy_asks_only_for_a_wired_hold_input(self):
        # Unwired: absent from the inputs, so never asked for.
        self.assertEqual(self.node.check_lazy_status(hold=True, follow="normal"), [])
        # Wired, not run yet: asked for.
        self.assertEqual(self.node.check_lazy_status(hold=True, follow="normal", hold_frames=None), ["hold_frames"])
        # Off or switched off: not asked for.
        self.assertEqual(self.node.check_lazy_status(hold=True, follow="off", hold_frames=None), [])
        self.assertEqual(self.node.check_lazy_status(hold=False, follow="normal", hold_frames=None), [])


if __name__ == "__main__":
    unittest.main()
