"""Crop For Inpaint / Stitch Inpaint 🆎 — a tight node family."""

from __future__ import annotations

from ._execution_helpers import ignore_extra_inputs
from ._crop_view_helpers import VIEW_VALUES, crop_view
from ._inpaint_crop_helpers import (
    CONTEXT_CUSTOM,
    CONTEXT_MODES,
    EMPTY_MASK_KEEP,
    EMPTY_MASK_MODES,
    EMPTY_MASK_PASTE,
    PASTE_ONTO_CROP,
    PASTE_ONTO_MODES,
    PASTE_ONTO_ORIGINAL,
    RESIZE_ALGORITHMS,
    SEAM_CLASSIC,
    SEAM_MODES,
    _resize_image,
    apply_stitch,
    build_crop,
    paste_on_original,
    stitch_blend_mask,
    paste_everything,
    pastes_nothing,
)
from ._follow_changes_helpers import follow_changes as _follow_changes
from ._preview_helpers import temp_prefix
from ._unpainted_helpers import unpainted_notice, unpainted_share

# A workflow saved before Seam existed can hold the card's empty value in
# the slot Seam now takes; it loads, and stitches, as classic.
_UNSET_SEAM = ("", None)
# The same for Paste onto, the card's empty value one slot on.
_UNSET_PASTE_ONTO = ("", None)

# The same for Context, which a card's empty value can reach too.
_UNSET_CONTEXT = ("", None)

# Under this many pixels (512 x 512) a crop sent at its own size is smaller
# than any of the usual models was made for, and comes back jagged.
SMALL_CROP = 512 * 512
_TARGETS = ("target_width", "target_height", "target_megapixels")


class AusBossCropForInpaint:
    CATEGORY = "🆎 AusBoss/Inpaint"
    DESCRIPTION = (
        "Cuts the masked region plus surrounding context out of an image so "
        "an inpainter works at native resolution, and emits a stitcher that "
        "Stitch Inpaint 🆎 uses to paste the result back seamlessly. "
        "The selection can be inverted, grown or shrunk, and edge-softened "
        "before cropping. Context picks how much of the picture around it "
        "the model sees: tight, normal, wide, or custom for your own "
        "numbers; the node shows your picture with that part in blue, "
        "and each edge drags on its own. It stops at the picture's "
        "edges unless keep_inside is off. target_megapixels rescales the crop to a sampler-"
        "friendly area, and the extend inputs grow the frame itself for "
        "outpainting. By default the sampling mask stays hard-edged; "
        "feathering lives in a separate blend mask used only while pasting. "
        "An empty mask sends the full image; Empty mask on Stitch Inpaint "
        "says whether the edit is then pasted back."
    )
    SEARCH_ALIASES = [
        "inpaint crop",
        "crop and stitch",
        "context crop",
        "masked region",
        "zoom inpaint",
        "outpaint",
        "extend image",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": (
                    "IMAGE",
                    {"tooltip": "BHWC image or video frames to crop around the mask."},
                ),
                "mask": (
                    "MASK",
                    {
                        "tooltip": (
                            "White marks the area to inpaint. A multi-frame mask "
                            "is unioned into one crop window; an empty mask "
                            "selects the whole image."
                        )
                    },
                ),
                "context_factor": (
                    "FLOAT",
                    {
                        "default": 1.2,
                        "min": 1.0,
                        "max": 10.0,
                        "step": 0.05,
                        "tooltip": (
                            "How big the blue area is next to what you painted. "
                            "1.5 means one and a half times its size. Used when "
                            "Context is custom."
                        ),
                    },
                ),
                "blend_pixels": (
                    "INT",
                    {
                        "default": 16,
                        "min": 0,
                        "max": 256,
                        "step": 1,
                        "tooltip": (
                            "Softens the seam where the new part meets your "
                            "picture. Raise it if you can see a hard edge. 0 "
                            "pastes with a sharp edge."
                        ),
                    },
                ),
                "output_multiple": (
                    "INT",
                    {
                        "default": 32,
                        "min": 1,
                        "max": 128,
                        "step": 1,
                        "tooltip": (
                            "Rounds the size up to a number your model accepts. "
                            "32 suits most models, so you can usually leave it."
                        ),
                    },
                ),
            },
            "optional": {
                "target_width": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 16384,
                        "step": 8,
                        "tooltip": (
                            "The exact width the model gets, if your model needs "
                            "one. 0 is off. It is used instead of Target."
                        ),
                    },
                ),
                "target_height": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 16384,
                        "step": 8,
                        "tooltip": (
                            "The exact height the model gets, if your model needs "
                            "one. 0 is off. It is used instead of Target."
                        ),
                    },
                ),
                "mask_grow": (
                    "INT",
                    {
                        "default": 0,
                        "min": -256,
                        "max": 256,
                        "step": 1,
                        "tooltip": (
                            "Repaints a little past the edge of your mask. Raise "
                            "it if a thin line of the old part is left around the "
                            "new one. Below 0 makes the mask smaller."
                        ),
                    },
                ),
                "mask_blur": (
                    "FLOAT",
                    {
                        "default": 0.0,
                        "min": 0.0,
                        "max": 64.0,
                        "step": 0.5,
                        "tooltip": (
                            "Softens the edge of the mask the model gets, for "
                            "models that can use a soft mask. To hide the seam, "
                            "use Blend."
                        ),
                    },
                ),
                "invert_mask": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": (
                            "Keep what you painted and repaint everything else."
                        ),
                    },
                ),
                "context_pixels": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 4096,
                        "step": 8,
                        "tooltip": (
                            "Adds this many pixels of picture on every side. Used "
                            "when Context is custom."
                        ),
                    },
                ),
                # A node put on the graph starts at 1 MP. crop() keeps 0 for an
                # API prompt that leaves this out, and a saved workflow keeps
                # the value it was saved with, so neither changes.
                "target_megapixels": (
                    "FLOAT",
                    {
                        "default": 1.0,
                        "min": 0.0,
                        "max": 64.0,
                        "step": 0.05,
                        "tooltip": (
                            "How big a picture the model gets. 1 suits most "
                            "models. Raise it for more detail, lower it to save "
                            "memory. 0 sends the piece at its own size."
                        ),
                    },
                ),
                "rescale_algorithm": (
                    list(RESIZE_ALGORITHMS),
                    {
                        "default": "bilinear",
                        "tooltip": (
                            "How the piece is resized on the way to the model and "
                            "back. Bilinear is fine for most pictures, bicubic is "
                            "a little sharper."
                        ),
                    },
                ),
                "extend_left": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 8192,
                        "step": 8,
                        "tooltip": (
                            "Makes the picture bigger on the left by this many "
                            "pixels. The model paints the new space."
                        ),
                    },
                ),
                "extend_right": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 8192,
                        "step": 8,
                        "tooltip": (
                            "Makes the picture bigger on the right by this many "
                            "pixels. The model paints the new space."
                        ),
                    },
                ),
                "extend_up": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 8192,
                        "step": 8,
                        "tooltip": (
                            "Makes the picture bigger at the top by this many "
                            "pixels. The model paints the new space."
                        ),
                    },
                ),
                "extend_down": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 8192,
                        "step": 8,
                        "tooltip": (
                            "Makes the picture bigger at the bottom by this many "
                            "pixels. The model paints the new space."
                        ),
                    },
                ),
                "keep_inside": (
                    "BOOLEAN",
                    {
                        "default": True,
                        "tooltip": (
                            "On: the model only sees your real picture. Off: the "
                            "blue area can run past the edge, and the space there "
                            "is filled with stretched edge pixels."
                        ),
                    },
                ),
                # A new node starts on normal. crop() keeps custom for an API
                # prompt that leaves this out, and the card keeps it for a
                # workflow saved before the picks existed, so neither changes.
                "context": (
                    list(CONTEXT_MODES),
                    {
                        "default": "normal",
                        "tooltip": (
                            "How much of the picture around the painted part the "
                            "model sees. Tight gives the painted part the most "
                            "detail, wide helps it match the scene. Custom keeps "
                            "the area you have now as your own."
                        ),
                    },
                ),
                "preview": (
                    "BOOLEAN",
                    {
                        "default": True,
                        "tooltip": (
                            "Show your picture on the node. Green gets "
                            "repainted, blue is the context the model sees "
                            "around it."
                        ),
                    },
                ),
                "context_left": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 8192,
                        "step": 1,
                        "tooltip": (
                            "More picture on the left only, in pixels. "
                            "Dragging the left edge of the blue area sets it. "
                            "Used when Context is custom."
                        ),
                    },
                ),
                "context_right": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 8192,
                        "step": 1,
                        "tooltip": (
                            "More picture on the right only, in pixels. "
                            "Dragging the right edge of the blue area sets it. "
                            "Used when Context is custom."
                        ),
                    },
                ),
                "context_up": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 8192,
                        "step": 1,
                        "tooltip": (
                            "More picture at the top only, in pixels. "
                            "Dragging the top edge of the blue area sets it. "
                            "Used when Context is custom."
                        ),
                    },
                ),
                "context_down": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 8192,
                        "step": 1,
                        "tooltip": (
                            "More picture at the bottom only, in pixels. "
                            "Dragging the bottom edge of the blue area sets it. "
                            "Used when Context is custom."
                        ),
                    },
                ),
            },
        }

    RETURN_TYPES = ("IMAGE", "MASK", "AUSBOSS_STITCHER")
    RETURN_NAMES = ("image", "mask", "stitcher")
    OUTPUT_TOOLTIPS = (
        "Cropped BHWC region around the mask, sized for the sampler.",
        "The sampling mask, cropped like the image: the input mask after "
        "invert, grow and blur. blend_pixels never feathers it.",
        "Stitch data for Stitch Inpaint 🆎: canvas, rects, blend mask, scale.",
    )
    FUNCTION = "run"

    def __init__(self):
        self._prefix = temp_prefix("crop_for_inpaint")

    def run(self, preview=False, **inputs):
        """The crop, its size for the note on the node's card, and the
        picture its face draws on."""
        result = self.crop(**inputs)
        height, width = result[0].shape[1:3]
        sized = any(float(inputs.get(name) or 0) > 0 for name in _TARGETS)
        # The stitcher of an empty mask pastes nothing back: the whole
        # picture went through, and there is no small part to enlarge.
        small = not sized and width * height < SMALL_CROP and bool(result[2]["blend"].any())
        note = {"width": int(width), "height": int(height), "small": small}
        ui = {"ausboss_crop": [note]}
        if preview:
            used = {name: inputs[name] for name in VIEW_VALUES if name in inputs}
            ui.update(crop_view(inputs["image"], inputs["mask"], used, self._prefix))
        return {"ui": ui, "result": result}

    def crop(
        self,
        image,
        mask,
        context_factor,
        blend_pixels,
        output_multiple,
        target_width=0,
        target_height=0,
        mask_grow=0,
        mask_blur=0.0,
        invert_mask=False,
        context_pixels=0,
        target_megapixels=0.0,
        rescale_algorithm="bilinear",
        extend_left=0,
        extend_right=0,
        extend_up=0,
        extend_down=0,
        keep_inside=True,
        context=CONTEXT_CUSTOM,
        context_left=0,
        context_right=0,
        context_up=0,
        context_down=0,
    ):
        return build_crop(
            image,
            mask,
            float(context_factor),
            int(blend_pixels),
            int(output_multiple),
            int(target_width),
            int(target_height),
            int(mask_grow),
            float(mask_blur),
            bool(invert_mask),
            int(context_pixels),
            float(target_megapixels),
            str(rescale_algorithm),
            int(extend_left),
            int(extend_right),
            int(extend_up),
            int(extend_down),
            bool(keep_inside),
            CONTEXT_CUSTOM if context in _UNSET_CONTEXT else str(context),
            int(context_left or 0),
            int(context_right or 0),
            int(context_up or 0),
            int(context_down or 0),
        )


class AusBossStitchInpaint:
    CATEGORY = "🆎 AusBoss/Inpaint"
    DESCRIPTION = (
        "Pastes an inpainted crop from Crop For Inpaint 🆎, or an "
        "outpainted canvas from Load Image + Pad 🆎 or a Crop + Rotate + "
        "Pad 🆎 node, back into the original image. Seam picks how the new "
        "area joins your picture: classic, the default, blends with the "
        "feathered mask recorded in the stitcher, as every earlier "
        "workflow did; blend in fades the model's picture into yours a "
        "little way inside your picture, which suits outpaints, turned or "
        "straight. Raise color_match (Tone match) when the new area reads "
        "lighter, darker or warmer than your picture. Classic measures that "
        "drift across the seam; blend in measures it where the model "
        "repainted the edge of your picture, and leaves the colours alone "
        "when the drift does not hold up along the edge. "
        "Pixels the stitch does not reach are bit-identical to the "
        "original — they never pass through a resize. A stitcher built "
        "from one image broadcasts across an inpainted frame batch. With "
        "classic, turn on fix_edge_halo when the seam shows a dark or light "
        "rim. The blend_mask output marks what the stitch changed, in the "
        "stitched image's own coordinates, ready for a downstream color match. "
        "After a hand crop in Image Crop + Rotate + Pad 🆎, set Paste onto "
        "to original to get your whole picture back with the edit in place. "
        "Turn on Follow changes when the model draws past the box (a boot or "
        "a plate rim cut off at its edge): the paste then grows to every "
        "change that touches the box, after lining the model's crop up with "
        "your picture. When nothing was masked, Empty mask picks between "
        "pasting the whole edit and keeping your picture."
    )
    SEARCH_ALIASES = [
        "stitch inpaint",
        "paste back",
        "crop and stitch",
        "recompose",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "stitcher": (
                    "AUSBOSS_STITCHER",
                    {
                        "tooltip": (
                            "The stitcher from Crop For Inpaint 🆎, Load Image "
                            "+ Pad 🆎 or a Crop + Rotate + Pad 🆎 node."
                        )
                    },
                ),
                "inpainted": (
                    "IMAGE",
                    {
                        "tooltip": (
                            "Inpainted crop to paste back. It is resized to the "
                            "crop window if the sampler changed its size."
                        )
                    },
                ),
            },
            "optional": {
                "fix_edge_halo": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": (
                            "Recover the true color under the feathered seam "
                            "before pasting, so half-transparent edge pixels "
                            "stop blending their background in twice and "
                            "leaving a dark or light rim."
                        ),
                    },
                ),
                "color_match": (
                    "FLOAT",
                    {
                        "default": 0.0,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.05,
                        "tooltip": (
                            "Match the new area's tone to your picture when "
                            "it comes back lighter, darker or warmer. 1 is "
                            "the full match, 0 is off; it needs a feather, "
                            "since it reads the strip of your picture the "
                            "model repainted."
                        ),
                    },
                ),
                "seam": (
                    list(SEAM_MODES),
                    {
                        "default": SEAM_CLASSIC,
                        "tooltip": (
                            "How the new area joins your picture. Pick blend "
                            "in for outpaints, turned or straight; classic "
                            "keeps older workflows exactly as they were (Crop "
                            "For Inpaint always stitches classic for now)."
                        ),
                    },
                ),
                "paste_onto": (
                    list(PASTE_ONTO_MODES),
                    {
                        "default": PASTE_ONTO_CROP,
                        "tooltip": (
                            "Where the result lands. crop gives back the "
                            "framed picture. original puts the edit on your "
                            "whole picture, for a hand crop in Image Crop + "
                            "Rotate + Pad 🆎."
                        ),
                    },
                ),
                "follow_changes": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": (
                            "Paste what the model changed next to the box too, "
                            "so feet, rims and collars that reach past the box "
                            "are not cut off. It also undoes a small zoom or "
                            "shift the model drew. Turn it on for edit models "
                            "that redraw the whole crop."
                        ),
                    },
                ),
                "seamless_edges": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": (
                            "Hide a seam where the new area comes back a "
                            "little lighter, darker or a different colour: its "
                            "colours bend to meet your picture right at the "
                            "edge, and its detail stays. Classic seam only."
                        ),
                    },
                ),
                # A node put on the graph starts on paste all. stitch() keeps
                # the picture for an API prompt that leaves this out, and the
                # card does for a saved workflow, so neither changes.
                "empty_mask": (
                    list(EMPTY_MASK_MODES),
                    {
                        "default": EMPTY_MASK_PASTE,
                        "tooltip": (
                            "What to do when nothing was masked. paste all "
                            "gives you the whole edit. keep picture gives your "
                            "picture back untouched, for a mask that sometimes "
                            "finds nothing."
                        ),
                    },
                ),
            },
        }

    RETURN_TYPES = ("IMAGE", "MASK")
    RETURN_NAMES = ("image", "blend_mask")
    OUTPUT_TOOLTIPS = (
        "Original-size image with the inpainted crop blended in; pixels "
        "outside the blend region are untouched.",
        "The feathered paste mask in the stitched image's coordinates - "
        "white where the inpaint blended in, zero where the original "
        "survived. Wire it to a color-match or compositing node to treat "
        "exactly the pasted region without rebuilding the mask. With Seam "
        "on blend in it shows the blend instead: white on the new area, "
        "fading to zero where your picture is untouched. With Paste onto on "
        "original it is the size of your whole picture.",
    )
    FUNCTION = "stitch"

    def stitch(
        self, stitcher, inpainted, fix_edge_halo=False, color_match=0.0, seam=SEAM_CLASSIC, paste_onto=PASTE_ONTO_CROP,
        follow_changes=False, seamless_edges=False, empty_mask=EMPTY_MASK_KEEP,
    ):
        if seam in _UNSET_SEAM:
            seam = SEAM_CLASSIC
        if seam not in SEAM_MODES:
            raise ValueError(f"Stitch Inpaint: seam must be 'classic' or 'blend in', not {seam!r}.")
        if empty_mask not in EMPTY_MASK_MODES:
            raise ValueError(f"Stitch Inpaint: empty_mask must be 'paste all' or 'keep picture', not {empty_mask!r}.")
        if pastes_nothing(stitcher):
            if empty_mask == EMPTY_MASK_PASTE:
                # The whole edit goes in as it came back: there is no seam to
                # soften, and no kept part to match a tone to.
                stitcher = paste_everything(stitcher)
                seam, color_match = SEAM_CLASSIC, 0.0
                fix_edge_halo = follow_changes = seamless_edges = False
            else:
                print(
                    "[AusBoss] Stitch Inpaint: the mask is empty, so nothing was pasted. "
                    "Set Empty mask to paste all to get the whole edit."
                )
        if follow_changes is True and seam == SEAM_CLASSIC and isinstance(stitcher, dict) \
                and "canvas" in stitcher and stitcher.get("source_bbox") is None:
            # An inpaint crop only: an outpaint's new area has no picture
            # under it to compare against.
            inpainted, stitcher, lines = _follow_changes(stitcher, inpainted, _resize_image)
            for line in lines:
                print(f"[AusBoss] Stitch Inpaint: {line}")
        image = apply_stitch(stitcher, inpainted, bool(fix_edge_halo), float(color_match), seam, seamless_edges is True)
        if paste_onto not in _UNSET_PASTE_ONTO and paste_onto not in PASTE_ONTO_MODES:
            raise ValueError(f"Stitch Inpaint: paste_onto must be 'crop' or 'original', not {paste_onto!r}.")
        result = (image, stitch_blend_mask(stitcher, image.shape[0], seam))
        if paste_onto == PASTE_ONTO_ORIGINAL:
            result = paste_on_original(stitcher, *result)
        # Flat fill can be intentional. Keep this advisory in the console;
        # it must not interrupt a successful render with a warning popup.
        notice = unpainted_notice(unpainted_share(stitcher, inpainted))
        if notice is not None:
            print(f"[AusBoss] Stitch Inpaint: {notice}")
        return result

    @classmethod
    @ignore_extra_inputs
    def VALIDATE_INPUTS(cls, seam=SEAM_CLASSIC, paste_onto=PASTE_ONTO_CROP):
        # Naming these here takes them out of ComfyUI's own list check, so the
        # empty value an older workflow carries in their place still queues.
        if seam not in _UNSET_SEAM and seam not in SEAM_MODES:
            return f"Stitch Inpaint: seam must be 'classic' or 'blend in', not {seam!r}."
        if paste_onto not in _UNSET_PASTE_ONTO and paste_onto not in PASTE_ONTO_MODES:
            return f"Stitch Inpaint: paste_onto must be 'crop' or 'original', not {paste_onto!r}."
        return True


NODE_CLASS_MAPPINGS = {
    "AUSBOSS_NODES_CropForInpaint": AusBossCropForInpaint,
    "AUSBOSS_NODES_StitchInpaint": AusBossStitchInpaint,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "AUSBOSS_NODES_CropForInpaint": "Crop For Inpaint 🆎",
    "AUSBOSS_NODES_StitchInpaint": "Stitch Inpaint 🆎",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
