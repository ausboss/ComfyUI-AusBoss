"""The Kandinsky ImageSR 2.0 transformer, built from ComfyUI's own parts.

ImageSR 2.0 is the Kandinsky 5 image transformer with its prompt fixed to
nothing. Everything that depended only on that empty prompt and the
timestep is stored in the file as small tables, one row per timestep:
each block's modulation, the cross-attention's (constant) result, and the
output layer's time embedding. So a block here is self-attention and a
feed-forward step, steered by one table row, plus one added vector.

The attention, feed-forward, patch-embedding, output and rope parts are
ComfyUI's (comfy/ldm/kandinsky5, comfy/ldm/flux); the block around them and
the table lookups are this pack's own.
"""

from __future__ import annotations

import math

import torch
from torch import nn
import torch.nn.functional as F

from comfy.ldm.flux.layers import EmbedND
from comfy.ldm.kandinsky5.model import FeedForward, OutLayer, SelfAttention, VisualEmbeddings

HEAD_DIM = 128
STEPS = 26  # timesteps baked into the file
NORM_EPS = 1e-5


class SRBlock(nn.Module):
    """One transformer block steered by a table row instead of a time embedding."""

    def __init__(self, model_dim: int, ff_dim: int, operation_settings: dict):
        super().__init__()
        self.model_dim = model_dim
        self.self_attention = SelfAttention(model_dim, HEAD_DIM, operation_settings=operation_settings)
        self.feed_forward = FeedForward(model_dim, ff_dim, operation_settings=operation_settings)
        device, dtype = operation_settings.get("device"), operation_settings.get("dtype")
        # Row layout: attention shift, scale, gate, then feed-forward shift, scale, gate.
        self.visual_modulation_table = nn.Parameter(torch.empty(STEPS, 6 * model_dim, device=device, dtype=dtype), requires_grad=False)
        # The cross-attention branch with an empty prompt is one vector per timestep.
        self.xattn_bias_table = nn.Parameter(torch.empty(STEPS, model_dim, device=device, dtype=torch.float32), requires_grad=False)

    def _norm(self, x: torch.Tensor, shift: torch.Tensor, scale: torch.Tensor) -> torch.Tensor:
        normed = F.layer_norm(x.float(), (self.model_dim,), eps=NORM_EPS)
        return (normed * (1.0 + scale) + shift).to(x.dtype)

    def forward(self, x: torch.Tensor, freqs: torch.Tensor, index: int, transformer_options=None) -> torch.Tensor:
        row = self.visual_modulation_table[index].to(device=x.device, dtype=torch.float32)
        a_shift, a_scale, a_gate, f_shift, f_scale, f_gate = row.chunk(6)
        out = self.self_attention(self._norm(x, a_shift, a_scale), freqs, transformer_options=transformer_options or {})
        x = (x.float() + a_gate * out.float()).to(x.dtype)
        x = (x.float() + self.xattn_bias_table[index].to(device=x.device, dtype=torch.float32)).to(x.dtype)
        out = self.feed_forward(self._norm(x, f_shift, f_scale))
        return (x.float() + f_gate * out.float()).to(x.dtype)


class KandinskySR(nn.Module):
    """Predicts, for one 1024 px tile's latent, the step back to a clean picture."""

    def __init__(self, model_dim: int = 2560, ff_dim: int = 10240, num_blocks: int = 50, axes_dims=(32, 48, 48),
                 patch_size=(1, 2, 2), visual_dim: int = 16, time_dim: int = 512, operations=None, device=None,
                 dtype=None):
        super().__init__()
        settings = {"operations": operations, "device": device, "dtype": dtype}
        self.patch_size = tuple(patch_size)
        self.dtype = dtype
        self.visual_embeddings = VisualEmbeddings(visual_dim * math.prod(patch_size), model_dim, self.patch_size, operation_settings=settings)
        self.visual_transformer_blocks = nn.ModuleList(SRBlock(model_dim, ff_dim, settings) for _ in range(num_blocks))
        self.out_layer = OutLayer(model_dim, time_dim, visual_dim, self.patch_size, operation_settings=settings)
        self.time_embed_table = nn.Parameter(torch.empty(STEPS, time_dim, device=device, dtype=torch.float32), requires_grad=False)
        self.rope = EmbedND(dim=HEAD_DIM, theta=10000.0, axes_dim=list(axes_dims))

    def _freqs(self, rows: int, cols: int, device) -> torch.Tensor:
        ids = torch.zeros((1, rows, cols, 3), device=device, dtype=torch.float32)
        ids[..., 1] = torch.arange(rows, device=device, dtype=torch.float32).reshape(1, -1, 1)
        ids[..., 2] = torch.arange(cols, device=device, dtype=torch.float32).reshape(1, 1, -1)
        return self.rope(ids.reshape(1, -1, 3)).movedim(1, 2)

    def forward(self, latent: torch.Tensor, index: int, transformer_options=None) -> torch.Tensor:
        """latent (B, 16, H, W), already scaled; returns the velocity, same shape."""
        dtype = self.dtype or latent.dtype
        x = latent.to(dtype).unsqueeze(2)  # B C T H W, one frame
        embedded = self.visual_embeddings(x)  # B T H/2 W/2 D
        shape = embedded.shape[:-1]
        tokens = embedded.flatten(1, -2)
        freqs = self._freqs(shape[2], shape[3], latent.device)
        for block in self.visual_transformer_blocks:
            tokens = block(tokens, freqs, index, transformer_options)
        time_embed = self.time_embed_table[index:index + 1].to(device=latent.device, dtype=torch.float32)
        # Both in float32: ComfyUI 0.50 fuses this layer's norm and shift, and a mix
        # of bf16 and float32 comes out of that as NaN, a black picture.
        out = self.out_layer(tokens.reshape(*shape, -1).float(), time_embed)  # B C T H W
        return out.squeeze(2).float()
