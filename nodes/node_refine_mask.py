"""Mask Refine 🆎."""

from __future__ import annotations

from ._mask_helpers import EDGE_REFINE_MODES, refine_mask
from ._preview_helpers import mask_to_preview_batch, preview_payload, temp_prefix


class AusBossRefineMask:
    CATEGORY = "🆎 AusBoss/Mask"
    DESCRIPTION = (
        "Cleans up a mask in one fixed-order pass: close gaps, remove "
        "specks, expand (grow/shrink by "
        "whole pixels), fill enclosed holes (all, or only those up to "
        "max_hole_size), smooth (melts staircase jaggies "
        "without feathering), grow in time, feather with a gaussian blur, "
        "smooth in time, edge-refine "
        "against the optional guide_image (guided filter or alpha matting), "
        "then remap levels with black_point/white_point to clear gray haze. "
        "detail_range and fix_threshold (under More) tune the edge-refine pass. "
        "Returns the refined mask and its inverse. An output node, so it can run "
        "on its own to check the mask before anything downstream."
    )
    # "refine mask" first: the node shipped under that display name, so the
    # phrase people already know has to keep finding it. The name itself now
    # leads with the noun because ComfyUI's search dialog cuts at 64 results
    # and only ranks a name that STARTS with the query near the top - as
    # "Refine Mask" this node came 121st for "mask" and was never on screen.
    SEARCH_ALIASES = [
        "refine mask", "grow mask", "shrink mask", "expand mask", "feather",
        "fill holes", "smooth", "levels", "guided filter", "alpha matting",
        "mask blur", "mask fix", "ausboss",
    ]
    # An output node, so the node can run on its own.
    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "mask": (
                    "MASK",
                    {"tooltip": "BHW mask; white is the selected area."},
                ),
                "expand": (
                    "INT",
                    {
                        "default": 0,
                        "min": -1024,
                        "max": 1024,
                        "step": 1,
                        "tooltip": "Pixels to grow (+) or shrink (-) the mask.",
                    },
                ),
                "blur": (
                    "FLOAT",
                    {
                        "default": 0.0,
                        "min": 0.0,
                        "max": 100.0,
                        "step": 0.1,
                        "tooltip": "Gaussian feather strength in pixels; 0 keeps hard edges.",
                    },
                ),
                "fill_holes": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": "Fill fully enclosed gaps inside the mask before feathering.",
                    },
                ),
                "smooth": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 256,
                        "step": 1,
                        "tooltip": "Melts staircase jaggies by this many pixels while keeping "
                        "a hard edge; 0 is off. Runs before the feather blur.",
                    },
                ),
                "black_point": (
                    "FLOAT",
                    {
                        "default": 0.0,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.01,
                        "tooltip": "Mask values at or below this become fully black; clears "
                        "faint gray haze outside the subject. Applied last.",
                    },
                ),
                "white_point": (
                    "FLOAT",
                    {
                        "default": 1.0,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.01,
                        "tooltip": "Mask values at or above this become fully white; "
                        "solidifies the mask core. Applied last.",
                    },
                ),
                "edge_refine": (
                    list(EDGE_REFINE_MODES),
                    {
                        "default": "off",
                        "tooltip": "Snap the mask edge to the guide_image. 'guided filter' "
                        "is fast edge-aware filtering (needs opencv-contrib-python); "
                        "'matting' solves closed-form alpha matting around the edge "
                        "(needs pymatting). Both require the guide_image input.",
                    },
                ),
            },
            "optional": {
                "preview": (
                    "BOOLEAN",
                    {
                        "default": True,
                        "tooltip": (
                            "Show this node's result on its face. Off skips "
                            "writing the preview file to ComfyUI's temp folder."
                        ),
                    },
                ),
                "guide_image": (
                    "IMAGE",
                    {
                        "tooltip": "RGB frames the mask belongs to; required when "
                        "edge_refine is 'guided filter' or 'matting'.",
                    },
                ),
                "max_hole_size": (
                    "FLOAT",
                    {
                        "default": 0.0,
                        "min": 0.0,
                        "max": 100.0,
                        "step": 0.1,
                        "tooltip": (
                            "The biggest hole fill holes fills, in percent of the "
                            "picture. 2 fills the gaps a quick brush leaves but keeps "
                            "a person or pet you left unpainted; 0 fills every hole."
                        ),
                    },
                ),
                "detail_range": (
                    "INT",
                    {
                        "default": 12,
                        "min": 1,
                        "max": 256,
                        "step": 1,
                        "tooltip": "How far from the mask's edge to look for the real "
                        "edge in the guide picture. Raise it for hair or a loose mask, "
                        "lower it for a small subject. Used only while Edge is on.",
                    },
                ),
                "fix_threshold": (
                    "FLOAT",
                    {
                        "default": 0.01,
                        "min": 0.01,
                        "max": 0.99,
                        "step": 0.01,
                        "tooltip": "How much of the softened edge matting may rework. "
                        "Low (the default) lets it fix the whole edge; higher trims "
                        "the mask inward. Used only while Edge is matting.",
                    },
                ),
                "remove_specks": (
                    "FLOAT",
                    {
                        "default": 0.0,
                        "min": 0.0,
                        "max": 100.0,
                        "step": 0.1,
                        "tooltip": (
                            "Drops loose dots and bits of the mask up to this size, in "
                            "percent of the picture. 0.1 clears stray dots; 0 keeps everything."
                        ),
                    },
                ),
                "close_gaps": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 256,
                        "step": 1,
                        "tooltip": (
                            "Joins parts that nearly touch and closes thin cracks, up to "
                            "about twice this many pixels wide. 0 is off."
                        ),
                    },
                ),
                "grow_frames": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 64,
                        "step": 1,
                        "tooltip": (
                            "For video: each frame's mask also covers where the mask is "
                            "this many frames before and after, so the edge of a moving "
                            "thing stops flickering in and out. 0 is off."
                        ),
                    },
                ),
                "smooth_frames": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 64,
                        "step": 1,
                        "tooltip": (
                            "For video: each frame's mask is averaged with this many "
                            "frames before and after it, so edges change gently. 0 is off."
                        ),
                    },
                ),
            },
        }

    RETURN_TYPES = ("MASK", "MASK")
    RETURN_NAMES = ("mask", "mask_inverted")
    OUTPUT_TOOLTIPS = (
        "The refined BHW mask.",
        "The refined mask inverted, for operations that target the background.",
    )
    FUNCTION = "refine"

    def __init__(self):
        # Per instance, so two of these in one graph never overwrite each
        # other's preview file.
        self._prefix = temp_prefix("mask_refine")

    def refine(
        self,
        mask,
        expand,
        blur,
        fill_holes,
        smooth,
        black_point,
        white_point,
        edge_refine,
        guide_image=None,
        preview=True,
        max_hole_size=0.0,
        detail_range=12,
        fix_threshold=0.01,
        remove_specks=0.0,
        close_gaps=0,
        grow_frames=0,
        smooth_frames=0,
    ):
        refined, inverted = refine_mask(
            mask,
            int(expand),
            float(blur),
            bool(fill_holes),
            smooth=int(smooth),
            black_point=float(black_point),
            white_point=float(white_point),
            edge_refine=str(edge_refine),
            guide_image=guide_image,
            max_hole_size=float(max_hole_size),
            detail_range=int(detail_range),
            fix_threshold=float(fix_threshold),
            remove_specks_size=float(remove_specks),
            close_gaps_px=int(close_gaps),
            grow_frames=int(grow_frames),
            smooth_frames=int(smooth_frames),
        )
        # The refined mask itself is the preview. Before this the panel showed
        # whatever fed the mask input, and a segmentation node upstream has no
        # picture to show, so the panel stayed empty however the mask turned
        # out - exactly the case where seeing the result matters most.
        if not preview:
            return (refined, inverted)
        return preview_payload(
            mask_to_preview_batch(refined, "Mask Refine"),
            self._prefix,
            "Mask Refine",
            (refined, inverted),
        )


NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_RefineMask": AusBossRefineMask}
NODE_DISPLAY_NAME_MAPPINGS = {"AUSBOSS_NODES_RefineMask": "Mask Refine 🆎"}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
