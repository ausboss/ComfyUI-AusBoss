"""Cast Canvas: LoRA files read into adapters that run beside the model.

The model's own weights are never changed. Each LoRA's adapters are added to
chosen tokens during a model pass (_cast_regions).
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import struct

import torch

import comfy.lora
import comfy.lora_convert
import comfy.utils
import comfy.weight_adapter
import folder_paths

_ROOT = "diffusion_model."
_kept: dict = {}  # the LoRAs of the latest run, ready for the next


class LayerAdd:
    """One adapter on one linear layer. start/size pick q, k or v out of a fused qkv output."""

    def __init__(self, adapter, start=None, size=None):
        self.adapter, self.start, self.size = adapter, start, size


class CastLora:
    """A LoRA's tensors, held by the node itself.

    They are copied out of the file into memory of our own, stay on the CPU
    between runs, and one copy goes to the graphics card for each sampling
    run. ComfyUI loads a file as slices of memory it manages and reuses; a
    LoRA kept as those slices turned to garbage once other models had been
    loaded, and the picture came out black.
    """

    def __init__(self, layers, dtype):
        self.layers = {}  # layer path -> [LayerAdd]
        self._slots = []  # (adapter, index in adapter.weights, CPU tensor)
        self._on = {}  # device -> [tensor per slot]
        for path, adds in layers.items():
            for add in adds:
                adapter = copy.copy(add.adapter)
                # plain linear use, full strength: the strength is applied per token
                adapter.multiplier, adapter.is_conv, adapter.conv_dim, adapter.kw_dict = 1.0, False, 0, {}
                adapter.weights = list(adapter.weights)
                for n, tensor in enumerate(adapter.weights):
                    if isinstance(tensor, torch.Tensor):
                        # a real copy: ComfyUI may load a file as slices of memory it reuses later
                        held = tensor.detach().to("cpu", dtype=dtype if tensor.is_floating_point() else tensor.dtype,
                                                  copy=True).contiguous()
                        adapter.weights[n] = None
                        self._slots.append((adapter, n, held))
                self.layers.setdefault(path, []).append(LayerAdd(adapter, add.start, add.size))

    def size(self):
        return sum(t.numel() * t.element_size() for _, _, t in self._slots)

    def attach(self, device):
        """Point the adapters at this run's copy on `device`, making it on first use."""
        key = str(device)
        copies = self._on.get(key)
        if copies is None:
            copies = [t.to(device, non_blocking=False) for _, _, t in self._slots]
            self._on[key] = copies
        for (adapter, n, _), tensor in zip(self._slots, copies):
            adapter.weights[n] = tensor

    def detach(self):
        """Let go of the tensors after a model pass; the run's copy stays for the next step."""
        for adapter, n, _ in self._slots:
            adapter.weights[n] = None

    def drop_copies(self):
        """Free the graphics card copy at the end of a sampling run."""
        self._on.clear()


def purely_additive(adapter):
    """Only an adapter that adds to a layer's output can be kept to some of its tokens."""
    base = comfy.weight_adapter.WeightAdapterBase
    kind = type(adapter)
    return (
        isinstance(adapter, base)
        and kind.h is not base.h
        and kind.g is base.g
        and kind.bypass_forward is base.bypass_forward
    )


def _load_file(path):
    """The LoRA's tensors as plain CPU memory of our own.

    ComfyUI's own loader can hand a file over as slices of memory it manages
    and reuses. Those slices are only safe while ComfyUI holds them; read and
    let go here, they left other models' weights damaged, and text encoders
    began to return wrong numbers a few runs later.
    """
    if path.lower().endswith((".safetensors", ".sft")):
        import safetensors.torch

        return safetensors.torch.load_file(path, device="cpu")
    return comfy.utils.load_torch_file(path, safe_load=True)


def _read(path, model, family):
    raw = _load_file(path)
    names = comfy.lora.model_lora_keys_unet(model.model, {})
    loaded = comfy.lora.load_lora(comfy.lora_convert.convert_lora(raw), names, log_missing=False)
    present = dict(model.model.diffusion_model.named_modules())
    layers, left_out = {}, []
    for key, adapter in loaded.items():
        weight_key, start, size = key, None, None
        if isinstance(key, tuple):  # one of q, k, v in a fused layer
            weight_key = key[0]
            axis, start, size = key[1]
            if axis != 0:
                left_out.append(weight_key)
                continue
        layer = None
        if weight_key.startswith(_ROOT) and weight_key.endswith(".weight"):
            layer = weight_key[len(_ROOT):-len(".weight")]
        if layer not in present or family.reach(layer) is None or not purely_additive(adapter):
            left_out.append(weight_key)
            continue
        layers.setdefault(layer, []).append(LayerAdd(adapter, start, size))
    shown = os.path.basename(path)
    if not layers:
        raise ValueError(
            "'{}' is not a {} LoRA that can be kept to a box. OFT, BOFT and GLoRA files "
            "cannot be.".format(shown, family.title)
        )
    if left_out:
        logging.warning("[AusBoss] Cast Canvas: %s: %d parts cannot be kept to a box and were left out.", shown, len(left_out))
    dtype = model.model.get_dtype_inference()
    if dtype not in (torch.bfloat16, torch.float16, torch.float32):
        dtype = torch.bfloat16
    return CastLora(layers, dtype)


def load_loras(names, model, family):
    """{name: CastLora} for the LoRAs of this run. LoRAs from earlier runs that are not used again are let go."""
    layout = tuple(sorted(k for k, _ in model.model.diffusion_model.named_modules() if k.startswith(family.first_block)))
    found, keep = {}, {}
    for name in names:
        path = folder_paths.get_full_path("loras", name)
        if path is None:
            raise FileNotFoundError("The LoRA '{}' was not found. Pick it again on the canvas.".format(name))
        stamp = (path, os.path.getmtime(path), layout, str(model.load_device), str(model.model.get_dtype_inference()))
        keep[stamp] = _kept.get(stamp) or _read(path, model, family)
        found[name] = keep[stamp]
    for stamp, lora in _kept.items():
        if stamp not in keep:
            lora.drop_copies()
    _kept.clear()
    _kept.update(keep)
    return found


# -- which model a LoRA file was made for, read from its header only

_MADE_FOR = {
    "moss": re.compile(r"(^|\.|_)layers[._]\d+[._]proj[._](q|k|v|qkv|o|ffn_up_gate|ffn_down)[._]"),
    "krea2": re.compile(r"blocks[._]\d+[._]attn[._](wq|wo|gate|to_gate)[._]"),
}
_HEADER_LIMIT = 64 * 1024 * 1024
_seen: dict = {}  # path -> (modified time, family or None)


def made_for(path):
    """'moss', 'krea2' or None. Reads the safetensors header once per file version."""
    try:
        stamp = os.path.getmtime(path)
    except OSError:
        return None
    if path in _seen and _seen[path][0] == stamp:
        return _seen[path][1]
    family = None
    try:
        with open(path, "rb") as handle:
            size = struct.unpack("<Q", handle.read(8))[0]
            if size < _HEADER_LIMIT:
                keys = list(json.loads(handle.read(size)))
                family = next((name for name, pattern in _MADE_FOR.items() if any(pattern.search(k) for k in keys)), None)
    except (OSError, ValueError, struct.error):
        family = None
    _seen[path] = (stamp, family)
    return family


def lora_list():
    """Every LoRA ComfyUI knows, with the model each was made for when that can be read."""
    out = []
    for name in folder_paths.get_filename_list("loras"):
        path = folder_paths.get_full_path("loras", name)
        if path is None:
            continue
        out.append({"name": name, "family": made_for(path) if path.endswith(".safetensors") else None})
    return out
