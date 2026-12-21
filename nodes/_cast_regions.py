"""Cast Canvas: each LoRA kept to the tokens of its box.

MOSS-Image and Krea 2 run one row of tokens per step: the picture, cell by
cell, and the prompt. A linear layer treats every token on its own, and a
LoRA only adds to a linear layer's output. So a LoRA's addition can be worked
out for, and added to, just the picture tokens under its box and the prompt
tokens of that box's caption. One model pass serves any number of boxes and
the model's weights stay as they are.

Attention is where tokens read each other, and where one person's looks leak
onto another. `separation` stops the tokens of one box from reading the
caption of another. `placement` (models that cannot read boxes) keeps a
caption and the picture outside its box apart for the first share of the
steps, so what it describes can only form inside the box. `plan_steps` comes
before both: every token reads the whole prompt while the picture is first
laid out, so the model knows who else is in it.
"""

from __future__ import annotations

import logging
import math

import torch

import comfy.conds
import comfy.model_management
import comfy.ops
import comfy.patcher_extension

from . import _cast_bodies as bodies
from . import _cast_layout as layout

KEY = "ausboss_cast_canvas"
OUT_OF_PLACE, OTHER_CAPTION = 2, 1  # what an attention cell hides: out of place (always), another box's caption (by `separation`)


# -- the two models

def make_room(loras, device):
    """Frees graphics card memory for the box LoRAs before a run, keeping the models the run uses.

    The LoRAs are held by the node, not by ComfyUI, so ComfyUI does not count
    them when it loads the model. Asking for their room here lets a small card
    move other models out instead of running out of memory mid-run.
    """
    if device is None or getattr(device, "type", "cpu") == "cpu":
        return 0
    need = sum(lora.size() for lora in {id(x): x for x in loras}.values() if str(device) not in lora._on)
    if need:
        mm = comfy.model_management
        keep = [m for m in mm.current_loaded_models if m.currently_used]
        mm.free_memory(need + 64 * 1024 * 1024, device, keep_loaded=keep)
    return need


class MossFamily:
    """Tokens are [picture][prompt]. Trained to read boxes in its prompt."""

    name, title, model_class, first_block = "moss", "MOSS-Image", "MOSSImage", "layers.0."
    prompt_first = False
    options_index = 0  # where transformer_options sits among the arguments after the context

    @staticmethod
    def reach(layer):
        """Which tokens pass through a layer; None for layers every token shares (time, modulation)."""
        if layer.startswith("layers."):
            return "all"
        if layer.startswith("text_embedder."):
            return "text"
        if layer in ("video_embedder", "final_linear_video"):
            return "image"
        return None

    @staticmethod
    def cells(x):
        return x.shape[-2], x.shape[-1]


class Krea2Family:
    """Tokens are [prompt][picture]. Reads no boxes, so the node holds each caption in its place."""

    name, title, model_class, first_block = "krea2", "Krea 2", "Krea2", "blocks.0."
    prompt_first = True
    options_index = 2

    @staticmethod
    def reach(layer):
        if layer.startswith("blocks.") or layer == "last.linear":
            return "all"
        if layer.startswith("txtfusion.layerwise_blocks."):
            return "stack"  # runs on [pictures * prompt tokens, encoder layers, channels]
        if layer.startswith(("txtfusion.", "txtmlp.")):
            return "text"
        if layer == "first":
            return "image"
        return None

    @staticmethod
    def cells(x):
        return (x.shape[-2] + 1) // 2, (x.shape[-1] + 1) // 2  # one token is 2 x 2 latent pixels


# -- which tokens, how strongly

class Use:
    """One LoRA on one place: a box index, or None for the scene."""

    def __init__(self, box, lora, strength):
        self.box, self.lora, self.strength = box, lora, strength


class Slice:
    """A block of picture tokens or a run of prompt tokens, with this LoRA's weight for each."""

    def __init__(self, weight, start, grid=None, rect=None, stack=None):
        self.weight, self.start, self.grid, self.rect, self.stack = weight, start, grid, rect, stack

    def view(self, x):
        """These tokens of x [batch, tokens, channels], as a view: writing to it writes to x."""
        if self.stack is not None:
            x = x.unflatten(0, (-1, self.stack))
        if self.grid is None:
            return x[:, self.start:self.start + self.weight.shape[1]]
        top, bottom, left, right = self.rect
        rows, cols = self.grid
        return x[:, self.start:self.start + rows * cols].unflatten(1, (rows, cols))[:, top:bottom, left:right]

    def weight_like(self, target):
        return self.weight.reshape(self.weight.shape + (1,) * (target.ndim - self.weight.ndim))


def _picture_slices(weight, device, dtype):
    """The tightest block of cells around the weight; cells inside it that belong to others weigh 0."""
    used = weight.abs().amax(0) > 1e-4
    rows = torch.nonzero(used.any(1)).flatten().tolist()
    cols = torch.nonzero(used.any(0)).flatten().tolist()
    if not rows:
        return []
    rect = (rows[0], rows[-1] + 1, cols[0], cols[-1] + 1)
    grid = tuple(weight.shape[1:])
    block = weight[:, rect[0]:rect[1], rect[2]:rect[3]].to(device=device, dtype=dtype)[..., None]
    return [(block, 0, grid, rect)]


def _prompt_slices(weight, device, dtype):
    hit = torch.nonzero(weight).flatten().tolist()
    if not hit:
        return []
    run = weight[hit[0]:hit[-1] + 1].to(device=device, dtype=dtype)[None, :, None]
    return [(run, hit[0])]


class CastRun:
    """Everything one canvas needs during sampling."""

    def __init__(self, cast, width, height, uses, separation, softness, scan_step=0, on_look=None,
                 family=MossFamily, placement=0.0, plan_steps=0, finder=bodies.find_with_yolo, draft=False):
        self.cast, self.width, self.height = cast, width, height
        self.uses, self.separation, self.softness = uses, separation, softness
        self.scan_step, self.on_look = scan_step, on_look  # scan_step 0: boxes all the way
        self.finder, self.draft = finder, draft
        self.family, self.placement, self.plan_steps = family, placement, plan_steps
        self.forget()

    # following bodies

    def forget(self, keep=None):
        self.found, self.looked, self._cache = keep, set(), {}

    def sample(self, executor, guider, sigmas, *args, **kwargs):
        """Wraps one whole sampling run. With a draft, the bodies are known before the first step that counts."""
        self.forget()
        make_room([u.lora for u in self.uses], guider.model_patcher.load_device)
        try:
            # only from pure noise: a later part of a split render, or image to image, has its layout already
            fresh = float(sigmas[0]) >= 0.99 * float(guider.inner_model.model_sampling.sigma_max)
            if self.draft and fresh and 0 < self.scan_step < len(sigmas) - 1:
                executor(guider, sigmas[:self.scan_step + 1], *args, **kwargs)
                logging.info("[AusBoss] Cast Canvas (%s): draft done, starting the picture.", self.family.title)
                self.forget(self.found)
            return executor(guider, sigmas, *args, **kwargs)
        finally:
            for lora in {id(u.lora): u.lora for u in self.uses}.values():
                lora.drop_copies()

    @staticmethod
    def step_of(sigma, schedule):
        """The number of the step that runs at this noise level, from 1."""
        return int((schedule.float().cpu() - float(sigma.max())).abs().argmin()) + 1

    def after_step(self, args):
        """Sees the model's guess of the finished picture after each step; now and then, finds the people in it."""
        schedule = args["model_options"]["transformer_options"].get("sample_sigmas")
        if schedule is None:
            return
        step, total = self.step_of(args["sigma"], schedule), len(schedule) - 1
        # poses still settle after the first look, so look again at twice and four times the step
        if step in self.looked or step >= total or step not in (self.scan_step, 2 * self.scan_step, 4 * self.scan_step):
            return
        if step > self.scan_step and step > total * 0.6:
            return
        self.looked.add(step)
        seen = bodies.look(args["denoised"], args["model"].latent_format, self.cast, self.family.cells(args["denoised"]), self.finder)
        before = self.found or [{}] * len(seen)
        # someone found before and missed now keeps the earlier outline
        self.found = [{**old, **new} for old, (new, _) in zip(before, seen)]
        self._cache = {}
        logging.info("[AusBoss] Cast Canvas (%s): step %d of %d: %s", self.family.title, step, total, "; ".join(
            ("following the body in box " + ", ".join(str(self.cast.boxes[i].number) for i in sorted(f)))
            if f else "no bodies found, keeping the boxes"
            for f in self.found))
        if self.on_look is not None:
            self.on_look({self.cast.boxes[i].key: points for i, points in seen[-1][1].items()})

    def _maps(self, rows, cols, batch):
        """Weights [pictures, box, rows, cols] and open area [pictures, rows, cols]; pictures is 1 when all are alike."""
        found = self.found or [None]
        if any(f and next(iter(f.values())).shape != (rows, cols) for f in found):
            found = [None]  # another picture size than the one that was looked at
        maps = [layout.share_out(self.cast, self.width, self.height, rows, cols, self.softness, f) for f in found]
        weights, open_area = (torch.stack(m) for m in zip(*maps))
        if len(maps) > 1 and batch != len(maps):
            times = batch // len(maps)
            weights, open_area = weights.repeat(times, 1, 1, 1), open_area.repeat(times, 1, 1)
        return weights, open_area

    def _plan(self, batch, rows, cols, text_len, spans, device, dtype, placing=False, together=False):
        key = (batch, rows, cols, text_len, spans, device, dtype, placing, together)
        if key in self._cache:
            return self._cache[key]
        weights, open_area = self._maps(rows, cols, batch)
        box_spans, scene_span = spans if spans is not None else ((), None)
        per_use = []
        for use in self.uses:
            prompt = torch.zeros(text_len)
            if use.box is not None:
                picture = weights[:, use.box]
                if use.box < len(box_spans):
                    prompt[box_spans[use.box][0]:box_spans[use.box][1]] = 1
            elif self.cast.scene_outside:
                picture = open_area
                if scene_span is not None:
                    prompt[scene_span[0]:scene_span[1]] = 1
            else:
                picture = torch.ones_like(open_area)
                prompt[:] = 1
            picture = _picture_slices(picture * use.strength, device, dtype)
            prompt = _prompt_slices(prompt * use.strength, device, dtype)
            picture_at, prompt_at = (text_len, 0) if self.family.prompt_first else (0, rows * cols)
            per_use.append({
                "image": [Slice(*p) for p in picture],
                "text": [Slice(w, s) for w, s in prompt],
                "stack": [Slice(w, s, stack=text_len) for w, s in prompt],
                "all": [Slice(w, picture_at, grid, rect) for w, _, grid, rect in picture]
                       + [Slice(w, prompt_at + s) for w, s in prompt],
            })
        plan = (per_use, None if together else self._walls(weights, box_spans, text_len, device, placing))
        if len(self._cache) >= 4:
            self._cache.clear()
        self._cache[key] = plan
        return plan

    def _walls(self, weights, spans, text_len, device, placing):
        """Which tokens may not read each other; None when nothing is kept apart."""
        boxes = range(min(len(self.cast.boxes), len(spans)))
        playing = [i for i in boxes if self.cast.takes_part(i)]
        held = [i for i in boxes if placing or i in playing]
        if not held or not (placing or (self.separation > 0 and len(playing) > 1)):
            return None
        rows, cols = weights.shape[2:]
        caption_of = torch.zeros(text_len, dtype=torch.long)
        mine = {}
        for n, i in enumerate(held, 1):
            caption_of[spans[i][0]:spans[i][1]] = n
            if i in playing:
                mine[n] = weights[:, i].flatten(1) > 0.5
            else:  # a plain object or text does not take its area from the person it sits on
                cover = layout.box_cover(self.cast.boxes[i], self.width, self.height, rows, cols)
                mine[n] = (cover.flatten() > 0.5).expand(weights.shape[0], -1)
        reads = torch.zeros(weights.shape[0], rows * cols, len(held) + 1, dtype=torch.uint8)
        read_by = torch.zeros_like(reads)
        owners = {n: area for n, area in mine.items() if held[n - 1] in playing}
        for n, area in mine.items():
            if placing:
                reads[..., n][~area] = OUT_OF_PLACE
                read_by[..., n][~area] = OUT_OF_PLACE
            if n in owners:
                for m, other in owners.items():
                    if m != n:
                        reads[..., n][other] = OTHER_CAPTION
        return Walls(reads, read_by, caption_of, self.separation, device, self.family.prompt_first, placing)

    def _together(self, sigma, schedule):
        return self.plan_steps > 0 and sigma is not None and schedule is not None and self.step_of(sigma, schedule) <= self.plan_steps

    def _placing(self, sigma, schedule):
        if self.placement <= 0:
            return False
        if self.placement >= 1 or sigma is None or schedule is None:
            return True
        return self.step_of(sigma, schedule) <= math.ceil(self.placement * (len(schedule) - 1) - 1e-6)

    # one model pass

    def run(self, executor, x, timestep, context, *args, **kwargs):
        spans = kwargs.pop(KEY, None)
        args = list(args)
        at = self.family.options_index
        options = args[at] if len(args) > at else kwargs.get("transformer_options", {})
        sigma, schedule = options.get("sigmas"), options.get("sample_sigmas")
        if self.looked and sigma is not None and schedule is not None and self.step_of(sigma, schedule) == 1:
            self.forget()  # a new picture begins; what was seen in the last one no longer counts
        per_use, walls = self._plan(x.shape[0], *self.family.cells(x), context.shape[1], spans, x.device, x.dtype,
                                    self._placing(sigma, schedule), self._together(sigma, schedule))
        modules = list({id(u.lora): u.lora for u in self.uses}.values())
        if walls is not None:
            options = options.copy()
            options["optimized_attention_override"] = _guarded_attention(walls, options.get("optimized_attention_override"))
            if len(args) > at:
                args[at] = options
            else:
                kwargs["transformer_options"] = options
        per_layer = {}
        for use, slices in zip(self.uses, per_use):
            for path, adds in use.lora.layers.items():
                chosen = slices[self.family.reach(path)]
                if chosen:
                    per_layer.setdefault(path, []).extend((add, chosen) for add in adds)
        swapped = []
        try:
            for module in modules:
                module.attach(x.device)
            for path, additions in per_layer.items():
                parent_path, _, name = path.rpartition(".")
                parent = executor.class_obj.get_submodule(parent_path)
                original = parent._modules[name]
                swapped.append((parent, name, original))
                parent._modules[name] = TokenLora(original, additions)
            return executor(x, timestep, context, *args, **kwargs)
        finally:
            for parent, name, original in reversed(swapped):
                parent._modules[name] = original
            for module in modules:
                module.detach()


class TokenLora(torch.nn.Module, comfy.ops.CombinedLinear):
    """Stands in for one linear layer during a model pass and adds the LoRAs to their tokens.

    ComfyUI runs some layers fused with the activation in front of them, which
    is much faster. It hands that job to anything that is a CombinedLinear, so
    this stand-in keeps the fused path for the layer and only puts the LoRA's
    own tokens through the activation separately.
    """

    def __init__(self, layer, additions):
        torch.nn.Module.__init__(self)
        self.layer, self.additions = layer, additions

    def forward(self, x, *args, **kwargs):
        return self._add(self.layer(x, *args, **kwargs), x, lambda tokens: tokens.contiguous())

    def linear_input_act(self, x, input_act, act_weight=None, act_eps=0.0, residual=None, residual_scale=None):
        out = comfy.ops.linear_input_act(self.layer, x, input_act, act_weight, act_eps)
        out = self._add(out, x, lambda tokens: comfy.ops._eager_input_act(tokens, input_act, act_weight, act_eps))
        return comfy.ops._linear_residual(out, residual, residual_scale)

    def _add(self, out, x, prepare):
        ready = {}
        for add, slices in self.additions:
            target = out if add.start is None else out.narrow(-1, add.start, add.size)
            for piece in slices:
                if id(piece) not in ready:
                    ready[id(piece)] = prepare(piece.view(x))
                view = piece.view(target)
                view.addcmul_(add.adapter.h(ready[id(piece)], None).to(out.dtype), piece.weight_like(view))
        return out


# -- attention walls

class Walls:
    """Keeps the tokens of a box from reading the captions of other boxes."""

    def __init__(self, reads, read_by, caption_of, amount, device, prompt_first=False, sealed=False):
        """caption_of [tokens]: the number of the caption each prompt token belongs to, 0 for none.

        reads [pictures, picture tokens, captions]: 0 when the picture token may read that caption, else a wall.
        read_by, the same shape: whether the caption may read the picture token.
        sealed: the scene's own words may not read the captions, or they would pass them to the whole picture.
        """
        self.reads, self.read_by, self.caption_of = reads, read_by, caption_of
        self.amount, self.device, self.prompt_first, self.sealed = amount, device, prompt_first, sealed
        self.size = reads.shape[1] + caption_of.shape[0]
        self._grid = self._bias = self._groups = None
        self._prompt_only = None

    def prompt_only(self):
        """The same walls for layers that only see the prompt."""
        if self._prompt_only is None:
            self._prompt_only = Walls(self.reads[:1, :0], self.read_by[:1, :0], self.caption_of, self.amount,
                                      self.device, self.prompt_first, self.sealed)
        return self._prompt_only

    @property
    def total(self):
        """Every wall is whole: a token reads something fully or not at all."""
        return self.amount >= 1

    def grid(self, key_len):
        """[pictures, reading token, read token] of wall kinds."""
        if self._grid is None or self._grid.shape[-1] != key_len:
            tokens, captions = self.reads.shape[1], self.caption_of
            picture_at, prompt_at = (len(captions), 0) if self.prompt_first else (0, tokens)
            pic = slice(picture_at, picture_at + tokens)
            txt = slice(prompt_at, prompt_at + len(captions))
            out = torch.zeros(len(self.reads), self.size, key_len, dtype=torch.uint8)
            out[:, pic, txt] = self.reads[..., captions]
            out[:, txt, pic] = self.read_by[..., captions].transpose(1, 2)
            out[:, txt, txt] = ((captions[:, None] > 0) & (captions > 0) & (captions[:, None] != captions)).to(torch.uint8) * OTHER_CAPTION
            if self.sealed:
                out[:, txt, txt] += ((captions[:, None] == 0) & (captions > 0)).to(torch.uint8) * OUT_OF_PLACE
            self._grid = out
        return self._grid

    def groups(self, key_len):
        """Per picture: pairs of (tokens that read, the tokens they may read)."""
        if self._groups is None or self._groups[0] != key_len:
            tokens, count = self.reads.shape[1:]
            out = []
            for reads, read_by in zip(self.reads, self.read_by):
                # readers alike see alike: picture tokens by which captions they may not read, prompt tokens by caption
                kind = ((reads > 0).long() * 2 ** torch.arange(count)).sum(-1)
                kind = torch.cat([-1 - self.caption_of, kind] if self.prompt_first else [kind, -1 - self.caption_of])
                key_caption = torch.cat(
                    [self.caption_of, self.caption_of.new_full((tokens,), -1)] if self.prompt_first
                    else [self.caption_of.new_full((tokens,), -1), self.caption_of]
                )
                pairs = []
                for k in kind.unique().tolist():
                    visible = torch.ones(key_len, dtype=torch.bool)
                    if k >= 0:
                        for n in range(count):
                            if k >> n & 1:
                                visible[:self.size][key_caption == n] = False
                    elif k == -1:
                        if self.sealed:
                            visible[:self.size][key_caption > 0] = False
                    else:
                        n = -1 - k
                        visible[:self.size][(key_caption > 0) & (key_caption != n)] = False
                        visible[:self.size][key_caption < 0] = read_by[:, n] == 0
                    pairs.append((torch.nonzero(kind == k).flatten().to(self.device),
                                  torch.nonzero(visible).flatten().to(self.device)))
                out.append(pairs)
            self._groups = key_len, out
        return self._groups[1]

    def bias(self, key_len, dtype):
        """The walls as an additive mask; also covers partial separation."""
        if self._bias is None or self._bias.shape[-1] != key_len or self._bias.dtype != dtype:
            # 1 hides another caption fully; below that its share of attention shrinks
            other = -1e4 if self.amount >= 1 else 2 * math.log(1 - max(self.amount, 0))
            kinds = self.grid(key_len).to(self.device)
            bias = torch.zeros(kinds.shape, device=self.device, dtype=dtype)
            bias.masked_fill_(kinds == OTHER_CAPTION, other).masked_fill_(kinds == OUT_OF_PLACE, -1e4)
            self._bias, self._grid = bias[:, None], None
        return self._bias


def _guarded_attention(walls, before):
    def attend_with_walls(func, q, k, v, *args, **kwargs):
        def attend(q, k, v, **kw):
            return func(q, k, v, *args, **kw) if before is None else before(func, q, k, v, *args, **kw)

        axis = 1 if q.ndim == 3 else 2  # [batch, tokens, channels] or [batch, heads, tokens, channels]
        key_len = k.shape[axis]
        rules = walls
        if walls.prompt_first and q.shape[axis] == len(walls.caption_of) == key_len and q.shape[0] <= 64:
            rules = walls.prompt_only()
        elif q.shape[axis] != walls.size or key_len < walls.size:
            return attend(q, k, v, **kwargs)  # some other attention, such as the text embedder's
        mask = kwargs.get("mask", args[1] if len(args) > 1 else None)
        if not rules.total or mask is not None:
            bias = rules.bias(key_len, q.dtype)
            if len(args) > 1:
                return func(q, k, v, args[0], bias if mask is None else mask + bias, *args[2:], **kwargs)
            kwargs["mask"] = bias if mask is None else mask + bias
            return attend(q, k, v, **kwargs)
        # A mask makes attention much slower. Leaving out what a token may not read gives the same result.
        groups = rules.groups(key_len)
        out = None
        for n, pairs in enumerate(groups):
            rows = slice(None) if len(groups) == 1 else slice(n, n + 1)
            for readers, keys in pairs:
                every = len(keys) == key_len
                part = attend(
                    q[rows].index_select(axis, readers),
                    k[rows] if every else k[rows].index_select(axis, keys),
                    v[rows] if every else v[rows].index_select(axis, keys),
                    **kwargs,
                )
                if out is None:
                    out = part.new_empty(q.shape[0], q.shape[axis], part.shape[-1])
                out[rows].index_copy_(1, readers, part)
        return out

    return attend_with_walls


def wrap_model(model, run):
    """A clone of the model that runs the canvas."""
    pass_kind = comfy.patcher_extension.WrappersMP.DIFFUSION_MODEL
    sample_kind = comfy.patcher_extension.WrappersMP.SAMPLER_SAMPLE
    model = model.clone()
    model.remove_wrappers_with_key(pass_kind, KEY)
    model.remove_wrappers_with_key(sample_kind, KEY)

    def each_pass(executor, *args, **kwargs):
        return run.run(executor, *args, **kwargs)

    model.add_wrapper_with_key(pass_kind, KEY, each_pass)

    def whole_sampling(executor, *args, **kwargs):
        return run.sample(executor, *args, **kwargs)

    model.add_wrapper_with_key(sample_kind, KEY, whole_sampling)
    if run.scan_step > 0:
        def after_step(args):
            run.after_step(args)
            return args["denoised"]

        model.set_model_sampler_post_cfg_function(after_step)

    original = model.get_model_object("extra_conds")

    def extra_conds(**kwargs):
        out = original(**kwargs)
        if kwargs.get(KEY) is not None:
            out[KEY] = comfy.conds.CONDConstant(kwargs[KEY])
        return out

    model.add_object_patch("extra_conds", extra_conds)
    return model
