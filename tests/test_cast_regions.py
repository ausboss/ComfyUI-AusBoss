"""Cast Canvas's attention walls and LoRA memory: the fast grouped path gives
the same attention as the plain mask, for both token orders, and a run asks
ComfyUI for room for its box LoRAs."""

from __future__ import annotations

from pathlib import Path
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

import torch

COMFY_ROOT = os.environ.get("AUSBOSS_COMFY_ROOT")
regions = None
if COMFY_ROOT:  # the attention code imports ComfyUI's own modules
    sys.path.insert(1, COMFY_ROOT)
    sys.argv = sys.argv[:1]
    import comfy.cli_args

    comfy.cli_args.args.cpu = True
    from nodes import _cast_regions as regions


def attention(q, k, v, heads, mask=None):
    """Plain attention, [batch, tokens, channels] with one head."""
    scores = q @ k.transpose(1, 2) / q.shape[-1] ** 0.5
    if mask is not None:
        scores = scores + mask.reshape(mask.shape[0], *mask.shape[-2:])
    return scores.softmax(-1) @ v


def walls(prompt_first, sealed, amount=1.0):
    """Two boxes over a 2x2 picture, built the way CastRun._walls builds them: box 1 owns the left
    column, box 2 the right. With `sealed` (placement on) each caption is also kept to its own area."""
    O, P = regions.OTHER_CAPTION, regions.OUT_OF_PLACE
    caption_of = torch.tensor([0, 1, 1, 0, 2, 2])
    area = {1: torch.tensor([True, False, True, False]), 2: torch.tensor([False, True, False, True])}
    reads = torch.zeros(1, 4, 3, dtype=torch.uint8)
    read_by = torch.zeros_like(reads)
    for n in (1, 2):
        if sealed:
            reads[0, ~area[n], n] = P
            read_by[0, ~area[n], n] = P
        reads[0, area[3 - n], n] = O
    return regions.Walls(reads, read_by, caption_of, amount, torch.device("cpu"), prompt_first, sealed)


@unittest.skipIf(regions is None, "set AUSBOSS_COMFY_ROOT to a ComfyUI checkout")
class WallTests(unittest.TestCase):
    def run_both(self, rules, length):
        torch.manual_seed(0)
        q, k, v = (torch.randn(1, length, 8, dtype=torch.float64) for _ in range(3))
        guarded = regions._guarded_attention(rules, None)
        fast = guarded(attention, q, k, v, 1)
        plain = attention(q, k, v, 1, mask=rules.bias(length, q.dtype))
        return fast, plain

    def test_grouped_path_matches_the_mask(self):
        for prompt_first in (False, True):
            for sealed in (False, True):
                with self.subTest(prompt_first=prompt_first, sealed=sealed):
                    rules = walls(prompt_first, sealed)
                    fast, plain = self.run_both(rules, rules.size)
                    self.assertTrue(torch.allclose(fast, plain, atol=1e-9))

    def test_a_wall_really_hides_the_other_caption(self):
        rules = walls(False, False)
        torch.manual_seed(1)
        q, k, v = (torch.randn(1, rules.size, 4, dtype=torch.float64) for _ in range(3))
        before = regions._guarded_attention(rules, None)(attention, q, k, v, 1)
        v2 = v.clone()
        v2[:, 4 + 4:4 + 6] += 100.0  # change box 2's caption values only
        after = regions._guarded_attention(rules, None)(attention, q, k, v2, 1)
        # box 1's picture tokens (0 and 2) never read box 2's caption
        self.assertTrue(torch.allclose(before[:, [0, 2]], after[:, [0, 2]]))
        self.assertFalse(torch.allclose(before[:, [1, 3]], after[:, [1, 3]]))

    def test_partial_separation_goes_through_the_mask(self):
        rules = walls(False, False, amount=0.5)
        self.assertFalse(rules.total)
        fast, plain = self.run_both(rules, rules.size)
        self.assertTrue(torch.allclose(fast, plain, atol=1e-9))

    def test_text_only_layers_of_krea_keep_the_caption_walls(self):
        rules = walls(True, True)
        torch.manual_seed(2)
        n = len(rules.caption_of)
        q, k, v = (torch.randn(1, n, 4, dtype=torch.float64) for _ in range(3))
        fast = regions._guarded_attention(rules, None)(attention, q, k, v, 1)
        plain = attention(q, k, v, 1, mask=rules.prompt_only().bias(n, q.dtype))
        self.assertTrue(torch.allclose(fast, plain, atol=1e-9))

    def test_other_attention_is_left_alone(self):
        rules = walls(False, False)
        q = k = v = torch.randn(1, rules.size + 3, 4, dtype=torch.float64)
        out = regions._guarded_attention(rules, None)(attention, q, k, v, 1)
        self.assertTrue(torch.allclose(out, attention(q, k, v, 1)))


class FakeLora:
    def __init__(self, size, on=()):
        self._size, self._on = size, {key: [] for key in on}

    def size(self):
        return self._size


@unittest.skipIf(regions is None, "set AUSBOSS_COMFY_ROOT to a ComfyUI checkout")
class RoomTests(unittest.TestCase):
    def test_asks_for_the_loras_not_yet_on_the_card_and_keeps_models_in_use(self):
        used, idle = mock.Mock(currently_used=True), mock.Mock(currently_used=False)
        mm = regions.comfy.model_management
        a, b = FakeLora(100), FakeLora(50, on=("cuda:0",))
        with mock.patch.object(mm, "current_loaded_models", [used, idle]), mock.patch.object(mm, "free_memory") as free:
            need = regions.make_room([a, a, b], torch.device("cuda:0"))
        self.assertEqual(need, 100)
        free.assert_called_once()
        self.assertEqual(free.call_args.args[0], 100 + 64 * 1024 * 1024)
        self.assertEqual(free.call_args.kwargs["keep_loaded"], [used])

    def test_nothing_to_do_on_the_cpu_or_when_every_copy_is_there(self):
        mm = regions.comfy.model_management
        with mock.patch.object(mm, "free_memory") as free:
            self.assertEqual(regions.make_room([FakeLora(10)], torch.device("cpu")), 0)
            self.assertEqual(regions.make_room([FakeLora(10, on=("cuda:0",))], torch.device("cuda:0")), 0)
        free.assert_not_called()


@unittest.skipIf(regions is None, "set AUSBOSS_COMFY_ROOT to a ComfyUI checkout")
class TokenBytesTests(unittest.TestCase):
    """ComfyUI's development version replaced the tokenizer class, and Cast Canvas stopped at every run."""

    PROMPT = "  Zoë in a café, 東京 at night, a sign that says \"OPEN\" 🎉\nShe's 25.  "

    def check(self, tokenizer):
        from nodes import node_cast_canvas as canvas

        clip = SimpleNamespace(tokenizer=tokenizer)
        read = b"".join(canvas._token_bytes(clip, tokenizer.tokenize_with_weights(self.PROMPT)))
        self.assertIn(self.PROMPT.strip().encode("utf-8"), read)
        self.assertTrue(read.startswith(b"<|im_start|>"), read[:40])

    def test_krea_2_prompt_is_found_among_its_tokens(self):
        from comfy.text_encoders.krea2 import Krea2Tokenizer

        self.check(Krea2Tokenizer())

    def test_moss_image_prompt_is_found_among_its_tokens(self):
        from comfy.text_encoders.moss_image import MOSSImageTokenizer

        self.check(MOSSImageTokenizer())

    def test_another_text_encoder_is_named_as_the_wrong_one(self):
        from nodes import node_cast_canvas as canvas

        for inner in (None, SimpleNamespace(get_vocab=lambda: {"hello": 7})):
            clip = SimpleNamespace(tokenizer=SimpleNamespace(clip="clip_l", clip_l=SimpleNamespace(tokenizer=inner)))
            with self.assertRaisesRegex(ValueError, "does not fit"):
                canvas._token_bytes(clip, {"l": [[(7, 1.0)]]})


if __name__ == "__main__":
    unittest.main()
