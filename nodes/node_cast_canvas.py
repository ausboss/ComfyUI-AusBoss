"""Cast Canvas 🆎: one box per person, each box with its own LoRAs.

Two nodes share one canvas: one for MOSS-Image, which reads boxes in its
prompt, and one for Krea 2, which does not, so the node holds each caption in
its place. The work is done in _cast_layout (boxes to prompt and maps),
_cast_loras (LoRA files), _cast_regions (keeping LoRAs and captions to their
boxes) and _cast_bodies (finding the people during the render).
"""

from __future__ import annotations

import logging

from ._execution_helpers import ignore_extra_inputs

CAPTION_INPUTS = 3
YOLO, SAM = "YOLO", "SAM 3.1"
SEGMENTERS = [YOLO, SAM]

# torch, ComfyUI and the working parts load when a node first runs, so the
# pack can be read (node list, inputs, help) without them.
torch = comfy = node_helpers = bodies = layout = load_loras = None
KEY = CastRun = Krea2Family = MossFamily = Use = wrap_model = None


def _load():
    global torch, comfy, node_helpers, bodies, layout, load_loras
    global KEY, CastRun, Krea2Family, MossFamily, Use, wrap_model
    if wrap_model is not None:
        return
    # `global` above makes these imports fill the module's names
    import torch
    import comfy.model_base
    import comfy.model_management
    import node_helpers

    from . import _cast_bodies as bodies
    from . import _cast_layout as layout
    from ._cast_loras import load_loras
    from ._cast_regions import KEY, CastRun, Krea2Family, MossFamily, Use, wrap_model

_SEPARATION_TIP = (
    "How strictly boxes ignore each other's captions. 1 keeps people apart. "
    "Lower it if they should look alike or touch more."
)
_SOFTNESS_TIP = "Blends each LoRA over this many pixels at its box edges. 0 follows the boxes exactly."
_FOLLOW_TIP = (
    "bodies: a few steps in, find each person in the unfinished picture and keep their LoRAs "
    "to the shape of their body instead of the box. boxes: the boxes all the way."
)
_SCAN_TIP = (
    "Find the bodies after this many steps, and again at two and four times as many. "
    "Later gives truer outlines but leaves fewer steps to use them."
)
_DRAFT_TIP = (
    "first: render up to the first look as a draft, find the bodies, then start the picture over "
    "with the body outlines from step 1. Keeps details such as glasses off the wrong person. "
    "Costs scan step extra steps, and the picture differs from one without a draft."
)
_SEGMENTER_TIP = (
    "What finds the people. YOLO is quick and uses no video memory (needs the ultralytics package "
    "and a person model in models/ultralytics/segm). SAM 3.1 keeps people who touch apart better "
    "(needs sam3.1_multiplex_fp16.safetensors in models/checkpoints and 1 to 1.5 GB of video memory)."
)
_PLAN_TIP = (
    "For this many steps at the start the whole picture reads every caption, so Krea 2 knows how many "
    "people there are and what they do together. Separation and placement start after that; LoRAs "
    "stay in their boxes all the time. 0 turns it off."
)
_PLACEMENT_TIP = (
    "For this share of the steps, what a box describes can only form inside it. Raise it when "
    "something lands outside its box; lower it when the picture looks stiff."
)
_STYLE_TIP = (
    "words: the prompt says in plain words where each box is, for Krea 2 as it comes. "
    "bbox tags: coordinates, only for the community Krea 2 BBOX model or its LoRA."
)


def _caption_inputs():
    return {
        "caption_{}".format(n): ("STRING", {
            "forceInput": True,
            "tooltip": "Text for box {n}. Empty text keeps what is typed in box {n} on the canvas.".format(n=n),
        })
        for n in range(1, CAPTION_INPUTS + 1)
    }


def _shared_inputs(model_tip, clip_tip, negative_default, negative_hint):
    return {
        "model": ("MODEL", {"tooltip": model_tip}),
        "clip": ("CLIP", {"tooltip": clip_tip}),
        "width": ("INT", {"default": 1024, "min": 256, "max": 4096, "step": 16,
                          "tooltip": "Picture width in pixels, in steps of 16. The shape and size menus on the canvas set it too."}),
        "height": ("INT", {"default": 1024, "min": 256, "max": 4096, "step": 16,
                           "tooltip": "Picture height in pixels, in steps of 16."}),
        "scene": ("STRING", {"multiline": True, "default": "", "placeholder": "The whole picture: setting, light, style",
                             "tooltip": "Describes the whole picture. Who or what is in each box is written in the box."}),
        "negative": ("STRING", {"multiline": True, "default": negative_default, "placeholder": negative_hint,
                                "tooltip": "What to keep out of the picture. Does nothing at CFG 1."}),
        "separation": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 1.0, "step": 0.05, "tooltip": _SEPARATION_TIP}),
    }


def _tail_inputs():
    return {
        "softness": ("INT", {"default": 0, "min": 0, "max": 256, "step": 16, "tooltip": _SOFTNESS_TIP}),
        "batch_size": ("INT", {"default": 1, "min": 1, "max": 64, "tooltip": "Pictures per run."}),
        "follow_bodies": ("BOOLEAN", {"default": True, "label_on": "bodies", "label_off": "boxes", "tooltip": _FOLLOW_TIP}),
        "scan_step": ("INT", {"default": 2, "min": 1, "max": 50, "tooltip": _SCAN_TIP}),
        "draft": ("BOOLEAN", {"default": False, "label_on": "first", "label_off": "off", "tooltip": _DRAFT_TIP}),
        "segmenter": (SEGMENTERS, {"default": YOLO, "tooltip": _SEGMENTER_TIP}),
    }


_CANVAS = ("STRING", {
    "default": "",
    "multiline": False,
    "tooltip": "The boxes, their captions and LoRAs, drawn on the node and saved here as text.",
})


# -- text encoding with the token range of each caption

_BYTE_FOR_CHAR = None


def _byte_table():
    """Byte-level BPE writes every byte as one printable character; this maps them back."""
    global _BYTE_FOR_CHAR
    if _BYTE_FOR_CHAR is None:
        plain = list(range(ord("!"), ord("~") + 1)) + list(range(ord("\xa1"), ord("\xac") + 1)) + list(range(ord("\xae"), ord("\xff") + 1))
        chars, extra = plain[:], 0
        for b in range(256):
            if b not in plain:
                plain.append(b)
                chars.append(256 + extra)
                extra += 1
        _BYTE_FOR_CHAR = {chr(c): b for b, c in zip(plain, chars)}
    return _BYTE_FOR_CHAR


def _hf_tokenizer(clip):
    wrapper = clip.tokenizer
    inner = getattr(wrapper, getattr(wrapper, "clip", ""), None)
    return getattr(inner, "tokenizer", None)


def _token_bytes(clip, tokens):
    """The bytes each token of the first chunk stands for; an embedding stands for none."""
    tokenizer = _hf_tokenizer(clip)
    entries = next(iter(tokens.values()))[0]
    # the word list is the one lookup every tokenizer class ComfyUI has used offers
    pieces = {} if tokenizer is None else {number: piece for piece, number in tokenizer.get_vocab().items()}
    if not entries or not isinstance(entries[0][0], int) or pieces.get(entries[0][0]) != "<|im_start|>":
        raise ValueError(
            "This text encoder does not fit. Cast Canvas · MOSS-Image needs Qwen3.5 9B loaded as type "
            "moss_image; Cast Canvas · Krea 2 needs Qwen3-VL 4B loaded as type krea2."
        )
    table = _byte_table()
    out = []
    for entry in entries:
        if not isinstance(entry[0], int):
            out.append(b"")
            continue
        # special tokens are plain ASCII, which the table maps to itself
        out.append(bytes(table.get(ch, 0x3F) for ch in pieces.get(entry[0], "")))
    return out


def encode(clip, prompt, spans=None, scene_span=None):
    tokens = clip.tokenize(prompt)
    cond = clip.encode_from_tokens_scheduled(tokens)
    if spans is None:
        return cond
    pieces = _token_bytes(clip, tokens)
    counts = [len(p) for p in pieces]
    text = prompt.encode("utf-8")
    lead = len(text) - len(text.lstrip())
    found = b"".join(pieces).find(text.strip())
    if found < 0:
        raise ValueError("Cast Canvas could not find its prompt among the encoded tokens.")
    ranges = layout.token_spans(counts, found - lead, list(spans) + [scene_span])
    dropped = len(counts) - cond[0][0].shape[1]  # some encoders drop the tokens of their fixed opening
    ranges = tuple((max(a - dropped, 0), max(b - dropped, 0)) for a, b in ranges)
    return node_helpers.conditioning_set_values(cond, {KEY: (ranges[:-1], ranges[-1])})


# -- the canvas's last outlines, for the face

def _outline_sender(node_id):
    from . import _cast_results as results

    results.remember(node_id, {})
    return lambda outlines: results.send(node_id, outlines)


def _prepare(family, title, model, width, height, canvas, captions, separation, softness, follow_bodies,
             scan_step, draft, segmenter, node_id, placement=0.0, plan_steps=0):
    if not isinstance(model.model, getattr(comfy.model_base, family.model_class)):
        raise ValueError("{} needs a {} model, but got {}.".format(title, family.title, type(model.model).__name__))
    width, height = width // layout.GRID * layout.GRID, height // layout.GRID * layout.GRID
    cast = layout.read_cast(canvas)
    for box in cast.boxes:
        wired = (captions.get("caption_{}".format(box.number)) or "").strip()
        box.caption = wired or box.caption

    # with no LoRA and only one person there is nothing an outline could change
    people = [box for box in cast.boxes if box.kind == layout.PERSON]
    follow = follow_bodies and bool(people) and (
        len(people) > 1 or any(box.loras for box in cast.boxes) or cast.scene_outside
    )
    finder = bodies.find_with_yolo
    if follow and segmenter == SAM:
        path = bodies.sam_file()
        if path is None:
            raise ValueError(
                "{}: no SAM 3.1 checkpoint was found. Put sam3.1_multiplex_fp16.safetensors in "
                "models/checkpoints, or set the segmenter to YOLO.".format(title)
            )
        finder = bodies.SamFinder(path)
    elif follow and not bodies.yolo_ready():
        logging.warning(
            "[AusBoss] %s: following bodies needs the ultralytics package and a person model such as "
            "person_yolov8m-seg.pt in models/ultralytics/segm. Using the boxes.", title
        )
        follow = False

    wanted = [(None, pick) for pick in cast.scene_loras]
    wanted += [(i, pick) for i, box in enumerate(cast.boxes) for pick in box.loras]
    loras = load_loras(list(dict.fromkeys(pick.name for _, pick in wanted)), model, family)
    uses = [Use(box, loras[pick.name], pick.strength) for box, pick in wanted]
    run = CastRun(cast, width, height, uses, separation, softness, scan_step if follow else 0,
                  _outline_sender(node_id), family, placement, plan_steps, finder, draft)
    masks = [layout.box_cover(box, width, height, height, width) for box in cast.boxes]
    masks = torch.stack(masks) if masks else torch.zeros(1, height, width)
    return cast, width, height, wrap_model(model, run), masks


def _check(canvas):
    _load()
    try:
        layout.read_cast(canvas)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return "The canvas data is damaged: {}".format(exc)
    return True


_OUTPUT_TIPS = (
    "The model with every LoRA kept to its box. Wire it to the sampler.",
    "The scene and the boxes, encoded. Wire it to the sampler's positive.",
    "The negative prompt, encoded.",
    "An empty latent at the canvas size, batch size deep.",
    "One mask per box, back to front, the box as drawn (not the body outline). For other nodes.",
    "The full prompt the model reads, to check what it got.",
)


class AusBossCastCanvasMoss:
    CATEGORY = "🆎 AusBoss/Conditioning"
    DESCRIPTION = (
        "Draw a box for each person and give each box its own LoRA. MOSS-Image reads the boxes, "
        "so everyone lands where you drew them, and each LoRA only changes its own person. "
        "A few steps in, the node finds each body and keeps the LoRAs to its shape."
    )
    SEARCH_ALIASES = [
        "regional lora", "lora per box", "character lora", "multiple characters", "boxes", "layout",
        "regional prompt", "moss", "moss-image", "cast", "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        required = _shared_inputs(
            "A MOSS-Image model. LoRAs for the whole picture can also go on it before this node.",
            "Qwen3.5 9B, loaded with CLIP Loader as type moss_image.",
            "worst quality, bad anatomy, watermark, jpeg artifact",
            "Negative prompt",
        )
        required.update(_tail_inputs())
        required["canvas"] = _CANVAS
        return {"required": required, "optional": _caption_inputs(), "hidden": {"unique_id": "UNIQUE_ID"}}

    RETURN_TYPES = ("MODEL", "CONDITIONING", "CONDITIONING", "LATENT", "MASK", "STRING")
    RETURN_NAMES = ("model", "positive", "negative", "latent", "masks", "prompt")
    OUTPUT_TOOLTIPS = _OUTPUT_TIPS
    FUNCTION = "build"

    @classmethod
    @ignore_extra_inputs
    def VALIDATE_INPUTS(cls, canvas):
        return _check(canvas)

    def build(self, model, clip, width, height, scene, negative, separation, softness, batch_size, follow_bodies,
              scan_step, draft, segmenter, canvas, unique_id=None, **captions):
        _load()
        cast, width, height, patched, masks = _prepare(
            MossFamily, "Cast Canvas · MOSS-Image", model, width, height, canvas, captions, separation, softness,
            follow_bodies, scan_step, draft, segmenter, unique_id)
        prompt, spans, scene_span = layout.moss_prompt(cast, scene, width, height)
        positive = encode(clip, prompt, spans, scene_span)
        device = comfy.model_management.intermediate_device()
        latent = torch.zeros([batch_size, 128, height // 16, width // 16], device=device)
        return {"ui": {"ausboss_cast_size": [width, height]},
                "result": (patched, positive, encode(clip, negative), {"samples": latent}, masks, prompt)}


class AusBossCastCanvasKrea2:
    CATEGORY = "🆎 AusBoss/Conditioning"
    DESCRIPTION = (
        "Draw a box for each person and give each box its own LoRA. Krea 2 cannot read boxes, so "
        "the node says where each box is in words and keeps each caption and LoRA inside its box. "
        "A few steps in, the node finds each body and keeps the LoRAs to its shape."
    )
    SEARCH_ALIASES = [
        "regional lora", "lora per box", "character lora", "multiple characters", "boxes", "layout",
        "regional prompt", "krea", "krea 2", "cast", "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        shared = _shared_inputs(
            "A Krea 2 model, Turbo or Raw. LoRAs for the whole picture can also go on it before this node.",
            "Qwen3-VL 4B, loaded with CLIP Loader as type krea2.",
            "",
            "Negative prompt (does nothing at CFG 1)",
        )
        shared["plan_steps"] = ("INT", {"default": 2, "min": 0, "max": 20, "tooltip": _PLAN_TIP})
        shared["placement"] = ("FLOAT", {"default": 0.5, "min": 0.0, "max": 1.0, "step": 0.05, "tooltip": _PLACEMENT_TIP})
        shared.update(_tail_inputs())
        shared["prompt_style"] = (["words", "bbox tags"], {"default": "words", "tooltip": _STYLE_TIP})
        shared["canvas"] = _CANVAS
        return {"required": shared, "optional": _caption_inputs(), "hidden": {"unique_id": "UNIQUE_ID"}}

    RETURN_TYPES = AusBossCastCanvasMoss.RETURN_TYPES
    RETURN_NAMES = AusBossCastCanvasMoss.RETURN_NAMES
    OUTPUT_TOOLTIPS = _OUTPUT_TIPS
    FUNCTION = "build"

    @classmethod
    @ignore_extra_inputs
    def VALIDATE_INPUTS(cls, canvas):
        return _check(canvas)

    def build(self, model, clip, width, height, scene, negative, separation, plan_steps, placement, softness,
              batch_size, follow_bodies, scan_step, draft, segmenter, prompt_style, canvas, unique_id=None, **captions):
        _load()
        cast, width, height, patched, masks = _prepare(
            Krea2Family, "Cast Canvas · Krea 2", model, width, height, canvas, captions, separation, softness,
            follow_bodies, scan_step, draft, segmenter, unique_id, placement, plan_steps)
        if prompt_style == "bbox tags":
            prompt, spans, scene_span = layout.tag_prompt(cast, scene, width, height)
        else:
            prompt, spans, scene_span = layout.words_prompt(cast, scene)
        positive = encode(clip, prompt, spans, scene_span)
        device = comfy.model_management.intermediate_device()
        latent = torch.zeros([batch_size, 16, height // 8, width // 8], device=device)
        return {"ui": {"ausboss_cast_size": [width, height]},
                "result": (patched, positive, encode(clip, negative), {"samples": latent}, masks, prompt)}


def _register_routes():
    try:
        import asyncio

        from aiohttp import web
        from server import PromptServer
    except ImportError:
        return
    server = getattr(PromptServer, "instance", None)
    if server is None or getattr(server, "_ausboss_cast_routes", False):
        return
    server._ausboss_cast_routes = True

    from . import _cast_results as results
    from ._cast_loras import lora_list
    from ._route_errors import safe_route_error

    # The LoRA picker's list: names and the model each was made for. No parameters.
    @server.routes.get("/ausboss/cast_canvas/loras")
    async def ausboss_cast_loras(request):
        try:
            found = await asyncio.get_running_loop().run_in_executor(None, lora_list)
            return web.json_response({"loras": found})
        except Exception as exc:  # noqa: BLE001 - the picker shows the message
            return web.json_response({"error": safe_route_error(exc)}, status=500)

    # The last renders of one workflow, for the picture behind the boxes after a reload.
    @server.routes.get("/ausboss/cast_canvas/renders")
    async def ausboss_cast_renders(request):
        try:
            return web.json_response({"renders": results.renders_of(str(request.query.get("workflow", ""))[:200])})
        except Exception as exc:  # noqa: BLE001
            return web.json_response({"error": safe_route_error(exc)}, status=500)


_register_routes()

NODE_CLASS_MAPPINGS = {
    "AUSBOSS_NODES_CastCanvasMoss": AusBossCastCanvasMoss,
    "AUSBOSS_NODES_CastCanvasKrea2": AusBossCastCanvasKrea2,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "AUSBOSS_NODES_CastCanvasMoss": "Cast Canvas · MOSS-Image 🆎",
    "AUSBOSS_NODES_CastCanvasKrea2": "Cast Canvas · Krea 2 🆎",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
