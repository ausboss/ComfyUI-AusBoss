"""Follow Crop 🆎 and Follow Paste 🆎."""

from __future__ import annotations

import torch

from ._follow_crop_helpers import (
    FollowTrack,
    crop_masks,
    cut_crop,
    draw_shapes,
    hide_area,
    join_masks,
    paste_back,
    plan_track,
)
from ._mask_helpers import mask_size_mismatch


def _frames(images, name):
    if not isinstance(images, torch.Tensor) or images.ndim != 4 or images.shape[0] == 0:
        raise ValueError(f"{name} expected the video's frames as an IMAGE batch.")
    if images.shape[-1] < 3 or not images.dtype.is_floating_point:
        raise ValueError(f"{name} expected colour frames (an IMAGE batch with red, green and blue).")
    return images


def _fit_mask(mask, count, height, width, label, expand=True):
    """A mask as one frame per video frame: a single mask is used for all of them."""
    if isinstance(mask, torch.Tensor) and mask.ndim == 2:
        mask = mask.unsqueeze(0)
    if not isinstance(mask, torch.Tensor) or mask.ndim != 3 or mask.shape[0] == 0:
        raise ValueError(f"{label} expected a MASK.")
    if tuple(mask.shape[-2:]) != (height, width):
        raise ValueError(mask_size_mismatch(mask, height, width))
    if mask.shape[0] not in (1, count):
        raise ValueError(
            f"{label} has {mask.shape[0]} frames and the video has {count}. "
            "Give it one frame, or one for every frame of the video."
        )
    mask = mask.float().clamp(0.0, 1.0)
    # One mask for every frame is a view, not a copy per frame.
    return mask.expand(count, -1, -1) if expand and mask.shape[0] == 1 and count > 1 else mask


def _ranges(flags):
    """Frames that are set, counted from 1, as "21-24, 41"."""
    parts, start = [], None
    for index, on in enumerate(list(flags) + [False]):
        if on and start is None:
            start = index
        elif not on and start is not None:
            parts.append(f"{start + 1}-{index}" if index - start > 1 else f"{start + 1}")
            start = None
    return ", ".join(parts)


class AusBossFollowCrop:
    CATEGORY = "🆎 AusBoss/Video"
    DESCRIPTION = (
        "Cuts a square out of a video that stays on whatever your mask "
        "marks, such as a face, so a model can redraw it large. Give it the "
        "video's frames and a mask of the thing in every frame (Mask by "
        "Name 🆎 or a video tracker makes one). The square moves and resizes "
        "with the thing, so it is the same size in every frame of the crop. "
        "Redraw the crop, then wire it and the follow output into Follow "
        "Paste 🆎 to put it back. The hidden output is the same crop with "
        "the marked area blurred away, for models that must not see what "
        "was there. Frames where the mask is empty are left alone; when it is "
        "empty in every frame, found is off and the video stays as it is."
    )
    SEARCH_ALIASES = [
        "follow crop",
        "tracking crop",
        "face crop video",
        "crop follows mask",
        "video inpaint crop",
        "face detailer video",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "images": ("IMAGE", {"tooltip": "The video's frames."}),
                "mask": (
                    "MASK",
                    {
                        "tooltip": "What to follow, marked in every frame. One mask alone is used for the whole "
                        "video, for something that stays put."
                    },
                ),
                "size": (
                    "INT",
                    {
                        "default": 768,
                        "min": 256,
                        "max": 2048,
                        "step": 32,
                        "tooltip": "The crop's width and height in pixels. Pick what your model draws well; 768 "
                        "suits MiniMax H3.",
                    },
                ),
                "room": (
                    "FLOAT",
                    {
                        "default": 2.2,
                        "min": 1.2,
                        "max": 4.0,
                        "step": 0.1,
                        "tooltip": "How much bigger the square is than the thing it follows. 2.2 shows a face with "
                        "hair and neck around it; lower is a tighter crop.",
                    },
                ),
                "outline": (
                    "FLOAT",
                    {
                        "default": 30.0,
                        "min": 0.0,
                        "max": 60.0,
                        "step": 1.0,
                        "tooltip": "How far past the mask the redraw reaches, in percent of the mask's size. 30 "
                        "takes in the edge around a face (jaw, chin, cheeks). 0 keeps to the mask.",
                    },
                ),
            },
            "optional": {
                "mask_backwards": (
                    "MASK",
                    {
                        "tooltip": "Optional second search for clips with fast camera moves: the mask a tracker "
                        "made from the video played backwards, still in backwards order. The two are joined."
                    },
                ),
                "also_redraw": (
                    "MASK",
                    {
                        "tooltip": "Optional: more to redraw around the thing, such as the hair around a face. "
                        "The square still follows the first mask, so long hair does not blow it up."
                    },
                ),
                "show_shapes": (
                    "MASK",
                    {
                        "tooltip": "Optional: shapes drawn in white on the hidden output, such as the lips and "
                        "eyes of a face. The model then sees how they move and nothing else of the old face."
                    },
                ),
            },
        }

    RETURN_TYPES = ("IMAGE", "IMAGE", "MASK", "MASK", "AUSBOSS_FOLLOW_CROP", "STRING", "BOOLEAN")
    RETURN_NAMES = ("crop", "hidden", "redraw_mask", "keep_mask", "follow", "report", "found")
    OUTPUT_TOOLTIPS = (
        "The square around the mask, one frame per video frame, at the size you set.",
        "The same crop with the marked area blurred away, for a model that must not see what was there.",
        "The area to redraw in each crop frame.",
        "One mask for the whole crop: white where no frame redraws anything.",
        "Where the square was in every frame. Wire it to Follow Paste 🆎.",
        "How many frames the mask was found in, and which frames were left alone.",
        "On when the mask was found in at least one frame. Off: there is nothing to redraw, so wire it to a "
        "Switch to skip the redraw; Follow Paste 🆎 gives your video back as it is.",
    )
    FUNCTION = "crop"

    def crop(
        self, images, mask, size=768, room=2.2, outline=30.0, mask_backwards=None, also_redraw=None, show_shapes=None
    ):
        images = _frames(images, "Follow Crop")
        count, height, width = (int(side) for side in images.shape[:3])
        mask = _fit_mask(mask, count, height, width, "The mask")
        if mask_backwards is not None:
            mask_backwards = _fit_mask(mask_backwards, count, height, width, "The backwards mask")
        # One search is used as it is. Only a second search brings the size
        # check and the hole filling: they exist to sort out what two
        # searches of a hard clip disagree on.
        joined = join_masks(mask, mask_backwards) if mask_backwards is not None else (mask >= 0.5).float()
        track = plan_track(joined, size=int(size), room=float(room))
        crop = cut_crop(images, track)
        area = joined
        if also_redraw is not None:
            more = (_fit_mask(also_redraw, count, height, width, "The also_redraw mask") >= 0.5).float()
            # Only in frames where the thing itself was found: the rest stay as they are.
            area = torch.maximum(joined, more * track.seen.to(more)[:, None, None])
        hidden, redraw, keep = hide_area(crop, crop_masks(area, track), track, float(outline))
        if show_shapes is not None:
            shapes = (_fit_mask(show_shapes, count, height, width, "The show_shapes mask") >= 0.5).float()
            # Only where something is hidden: a shape on a frame left alone would be a white mark on it.
            hidden = draw_shapes(hidden, crop_masks(shapes * track.seen.to(shapes)[:, None, None], track) * (redraw >= 0.5))
        follow = {
            "images": images,
            "mask": area > 0.5,  # Kept as on/off: a quarter of the memory.
            "track": track,
            "grow": max(10.0, float(outline) + 4.0),
        }
        seen = int(track.seen.sum())
        if seen == 0:
            report = (
                f"Nothing to follow: the mask is empty in all {count} frames (nothing in it is at least half "
                "white), so found is off and every frame stays as it is."
            )
            print(f"[AusBoss] Follow Crop: the mask is empty in all {count} frames, so found is off and the video stays as it is.")
            return (crop, hidden, redraw, keep, follow, report, False)
        report = (
            f"Followed the mask in {seen} of {count} frames. "
            f"Square {float(track.sides.min()):.0f} to {float(track.sides.max()):.0f} px, cut to {int(size)} px."
        )
        if seen < count:
            missing = (~track.seen).tolist()
            report += f" Nothing found in {count - seen} frames ({_ranges(missing)}); those frames stay as they are."
        return (crop, hidden, redraw, keep, follow, report, True)


class AusBossFollowPaste:
    CATEGORY = "🆎 AusBoss/Video"
    DESCRIPTION = (
        "Puts the redrawn square from Follow Crop 🆎 back into the video, "
        "only where the mask was. Everything else is your clip's own "
        "pixels. The new area takes your clip's colours, and on a fast "
        "move it gets the same blur as the clip. Wire a mask of anything "
        "that must stay yours, such as hair, into leave_alone. Frames the "
        "redraw has no frame for come back as they were."
    )
    SEARCH_ALIASES = [
        "follow paste",
        "paste back video",
        "stitch video crop",
        "face paste",
        "uncrop video",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "images": ("IMAGE", {"tooltip": "The redrawn crop, as frames."}),
                "follow": ("AUSBOSS_FOLLOW_CROP", {"tooltip": "The follow output of Follow Crop 🆎."}),
                "tone_match": (
                    "BOOLEAN",
                    {
                        "default": True,
                        "tooltip": "On: the new area takes your clip's colours and brightness, so it does not "
                        "stand out. Turn off to keep the redraw's own colours.",
                    },
                ),
                "motion_smear": (
                    "BOOLEAN",
                    {
                        "default": True,
                        "tooltip": "On: where a fast move blurs your clip, the new area is blurred as much, so "
                        "it does not look pasted on.",
                    },
                ),
            },
            "optional": {
                "leave_alone": (
                    "MASK",
                    {
                        "tooltip": "Optional. Anything marked here is never pasted over, such as the clip's own "
                        "hair. One mask, or one for every frame of the video."
                    },
                ),
            },
        }

    RETURN_TYPES = ("IMAGE", "MASK", "STRING")
    RETURN_NAMES = ("images", "paste_mask", "report")
    OUTPUT_TOOLTIPS = (
        "Your video's frames with the redrawn area in place.",
        "Where the redraw went in each frame: white is new, black is your clip.",
        "How many frames were pasted, and a note when the redraw came back much lighter or darker than your clip.",
    )
    FUNCTION = "paste"

    def paste(self, images, follow, tone_match=True, motion_smear=True, leave_alone=None):
        redrawn = _frames(images, "Follow Paste")
        if not isinstance(follow, dict) or not isinstance(follow.get("track"), FollowTrack):
            raise ValueError("Follow Paste needs the follow output of Follow Crop.")
        frames, mask, track = follow["images"], follow["mask"], follow["track"]
        count, height, width = (int(side) for side in frames.shape[:3])
        if leave_alone is not None:
            leave_alone = _fit_mask(leave_alone, count, height, width, "The leave-alone mask", expand=False)
        out, paste_mask, facts = paste_back(
            frames,
            redrawn,
            mask,
            track,
            grow=float(follow.get("grow", 10.0)),
            leave_alone=leave_alone,
            tone_match=bool(tone_match),
            motion_smear=bool(motion_smear),
        )
        report = f"Pasted {facts['pasted']} of {count} frames."
        if facts["left"] > 0:
            report += f" {facts['left']} frames had no redrawn frame and stay as they are."
        if facts["tone_warning"]:
            gap = f"{facts['tone_gap']:.0f}"
            report += f" The redrawn area came back much lighter or darker than your clip (difference {gap} of 100)."
            report += (
                " Tone match brought it to your clip's colours; turn it off to keep the redraw's own."
                if tone_match
                else " Tone match is off, so it keeps the redraw's own colours."
            )
        return (out, paste_mask, report)


NODE_CLASS_MAPPINGS = {
    "AUSBOSS_NODES_FollowCrop": AusBossFollowCrop,
    "AUSBOSS_NODES_FollowPaste": AusBossFollowPaste,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "AUSBOSS_NODES_FollowCrop": "Follow Crop 🆎",
    "AUSBOSS_NODES_FollowPaste": "Follow Paste 🆎",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
