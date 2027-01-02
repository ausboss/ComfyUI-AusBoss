"""Color Match 🆎."""

from __future__ import annotations

from ._color_helpers import COLOR_MATCH_METHODS, match_colors, pick_method


class AusBossColorMatch:
    CATEGORY = "🆎 AusBoss/Image"
    DESCRIPTION = (
        "Makes one picture's colors match another's. Wire the picture from "
        "before an edit as reference to undo the color shift an edit model "
        "leaves, or any other picture to copy its look. Method auto picks "
        "what suits the two pictures. New things in an edit keep their own "
        "colors; paint them white in exclude_mask when they are big, and "
        "they are left out of the measurement but still corrected. mask "
        "limits where the correction lands. Strength blends between the "
        "original and the fully matched result. For video, "
        "reference_mode: first_frame matches every frame to the batch's own "
        "first frame, which reduces colour drift between frames without a "
        "reference; it does not stabilise motion."
    )
    SEARCH_ALIASES = [
        "color match",
        "harmonize",
        "color transfer",
        "color correction",
        "white balance",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": (
                    "IMAGE",
                    {"tooltip": "The picture whose colors get corrected."},
                ),
                "strength": (
                    "FLOAT",
                    {
                        "default": 1.0,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.01,
                        "tooltip": (
                            "Blend between the original (0) and the fully "
                            "matched image (1)."
                        ),
                    },
                ),
            },
            "optional": {
                "reference": (
                    "IMAGE",
                    {
                        "tooltip": (
                            "The picture to match. For an edit, wire the "
                            "picture from before the edit. Needed unless "
                            "reference_mode is first_frame."
                        )
                    },
                ),
                "method": (
                    ["auto", *COLOR_MATCH_METHODS],
                    {
                        "default": "auto",
                        "tooltip": (
                            "Leave it on auto: it uses local when the "
                            "reference is your picture from before an edit, "
                            "and lab for any other picture. local and kept "
                            "undo an edit's color shift; local also when it "
                            "differs across the picture. lab, rgb, mkl and "
                            "histogram copy another picture's look, from "
                            "gentle to exact."
                        ),
                    },
                ),
                "mask": (
                    "MASK",
                    {
                        "tooltip": (
                            "Only the white area gets the correction; black "
                            "pixels stay exactly as they were. Without a mask "
                            "the whole picture is matched. To leave something "
                            "out of the measurement, use exclude_mask."
                        )
                    },
                ),
                "invert_mask": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": (
                            "Treat the mask's black area as the region to "
                            "correct instead of the white area."
                        ),
                    },
                ),
                "reference_mode": (
                    ["reference", "first_frame"],
                    {
                        "default": "reference",
                        "tooltip": (
                            "Where the target statistics come from. "
                            "reference uses the connected reference image. "
                            "first_frame uses the batch's own first frame as "
                            "the target for every frame, which reduces a "
                            "video's colour drift; the reference input is "
                            "ignored."
                        ),
                    },
                ),
                "exclude_mask": (
                    "MASK",
                    {
                        "tooltip": (
                            "White = the part your edit changed. It is not "
                            "measured, so it cannot throw the colors off, and "
                            "it still gets the correction. Use the picture "
                            "from before the edit as reference."
                        )
                    },
                ),
            },
        }

    RETURN_TYPES = ("IMAGE",)
    RETURN_NAMES = ("image",)
    OUTPUT_TOOLTIPS = (
        "The color-matched image; pixels outside the mask are untouched.",
    )
    FUNCTION = "match"

    def match(
        self,
        image,
        strength,
        reference=None,
        method="lab",
        mask=None,
        invert_mask=False,
        reference_mode="reference",
        exclude_mask=None,
    ):
        if reference_mode == "first_frame":
            reference = image[:1]
        elif reference is None:
            raise ValueError(
                "Color Match needs a reference image connected, or "
                "reference_mode: first_frame to match against the batch's "
                "own first frame."
            )
        first_frame = reference_mode == "first_frame"
        used = str(method)
        if used == "auto":
            used = pick_method(image, reference, first_frame, exclude_mask is not None)
        result = (
            match_colors(
                image,
                reference,
                float(strength),
                mask,
                used,
                bool(invert_mask),
                exclude_mask,
                first_frame,
            ),
        )
        if method == "auto":
            # The node's face says which method auto went with.
            return {"ui": {"ausboss_color_match": [used]}, "result": result}
        return result


NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_ColorMatch": AusBossColorMatch}
NODE_DISPLAY_NAME_MAPPINGS = {"AUSBOSS_NODES_ColorMatch": "Color Match 🆎"}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
