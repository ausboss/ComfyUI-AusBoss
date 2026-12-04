"""Video Pieces 🆎."""

from __future__ import annotations

import json
import os

import torch

from ._interpolate_helpers import adjacent_frame_differences, cut_thumbnails, detect_scene_cuts, matched_frame_changes
from ._media_helpers import resolve_video_path, video_metadata
from ._video_load_helpers import decode_video_range
from ._video_pieces_helpers import longest_shot, plan_pieces, shot_changes, shot_starts

CUT_SIDE = 160  # long side, in pixels, of the frames cuts are found on when the node reads the clip itself
_LAST = {}  # the last clip seen and its cuts: a loop asks once per piece for the same clip


def find_cuts(frames: torch.Tensor, threshold: float) -> list[int]:
    """Indices a where frames a and a+1 belong to different shots: Frame Interpolate's cut finder, keeping only the
    cuts after which the picture does not come back (shot_changes)."""
    if int(frames.shape[0]) < 2 or float(threshold) <= 0.0:
        return []
    thumbnails = cut_thumbnails(frames)
    found = detect_scene_cuts(adjacent_frame_differences(frames), float(threshold), matched_frame_changes(thumbnails))
    return shot_changes(thumbnails, found)


def clip_frames(settings: dict) -> torch.Tensor:
    """A loader's whole clip (its clip_settings: file, trim window, forced rate, Every nth), read small. The frames
    come at the same moments the loader's pieces do, so a cut found here is a cut there."""
    path = resolve_video_path(settings["source_mode"], settings["video"], settings["local_path"])
    meta = video_metadata(path)
    wide = int(meta["width"]) >= int(meta["height"])
    frames, _ = decode_video_range(
        path, float(settings["start_seconds"]), float(settings["end_seconds"]),
        CUT_SIDE if wide else 0, 0 if wide else CUT_SIDE,
        int(settings["every_nth"]), 0, float(settings["force_rate"] or 0),
        source="Video Pieces",
        memory_advice="Trim a shorter clip on the loader, or raise its every_nth.",
    )
    return frames


def _clip_key(images, settings, threshold: float):
    """Tells one clip from another without reading it all."""
    if images is not None:
        sample = images[:: max(1, int(images.shape[0]) // 16), ::32, ::32].float().sum().item()
        return ("images", images.data_ptr(), tuple(images.shape), round(sample, 3), float(threshold))
    path = resolve_video_path(settings["source_mode"], settings["video"], settings["local_path"])
    stat = os.stat(path)
    window = {name: settings[name] for name in ("start_seconds", "end_seconds", "every_nth", "force_rate")}
    return ("clip", str(path), stat.st_mtime_ns, stat.st_size, json.dumps(window, sort_keys=True), float(threshold))


def clip_cuts(images, settings, threshold: float, split: bool) -> tuple[int, list[int]]:
    """The clip's frame count and its cuts, read once per clip."""
    if images is None and not settings:
        raise ValueError("Video Pieces needs your clip: wire its frames to images, or the loader's clip_settings.")
    if images is not None and (not isinstance(images, torch.Tensor) or images.ndim != 4 or int(images.shape[0]) < 1):
        raise ValueError("Video Pieces needs a clip: an IMAGE batch with at least one frame.")
    key = _clip_key(images, settings, threshold if split else 0.0)
    if _LAST.get("key") != key:
        frames = images if images is not None else clip_frames(dict(settings))
        if int(frames.shape[0]) < 1:
            raise ValueError("Video Pieces: the clip has no frames.")
        cuts = find_cuts(frames, threshold) if split else []
        _LAST.clear()
        _LAST.update(key=key, count=int(frames.shape[0]), cuts=cuts)
    return _LAST["count"], list(_LAST["cuts"])


class AusBossVideoPieces:
    CATEGORY = "🆎 AusBoss/Video"
    DESCRIPTION = (
        "Plans a long clip as pieces for a video model that makes a few seconds at a time, for a loop that makes "
        "one piece each time round. Each piece repeats the last frames of the piece before, so the two join without "
        "a jump, and a new piece starts at every cut between shots, so no piece mixes two shots. Wire pieces into "
        "Start Loop's max iteration (For, step 1) and the loop's iteration index into piece."
    )
    SEARCH_ALIASES = [
        "video pieces",
        "long video",
        "segments",
        "chunks",
        "windows",
        "shots",
        "scene cut",
        "split at cuts",
        "loop",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "piece_frames": (
                    "INT",
                    {
                        "default": 192,
                        "min": 1,
                        "max": 100000,
                        "tooltip": "Frames in each piece: as many as your video model makes at once. 192 is 8 s at 24 fps.",
                    },
                ),
                "shared_frames": (
                    "INT",
                    {
                        "default": 39,
                        "min": 0,
                        "max": 99999,
                        "tooltip": (
                            "Frames each piece repeats from the end of the piece before, so the two join without a "
                            "jump. Never shared across a cut. Keep it below Piece."
                        ),
                    },
                ),
                "split_at_cuts": (
                    "BOOLEAN",
                    {
                        "default": True,
                        "tooltip": (
                            "on: a new piece starts at every cut between shots, so no piece mixes two shots. off: a "
                            "new piece every Piece - Shared frames, cuts or not."
                        ),
                    },
                ),
                "scene_cut_threshold": (
                    "FLOAT",
                    {
                        "default": 0.35,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.01,
                        "tooltip": (
                            "How big a change between two frames counts as a cut: a change that jumps out from the "
                            "frames around it, or any change above this number. The same finder as Frame Interpolate."
                        ),
                    },
                ),
            },
            "optional": {
                "images": ("IMAGE", {"tooltip": "Your whole clip, every frame. Or wire clip_settings instead."}),
                "clip_settings": (
                    "AUSBOSS_CLIP_SETTINGS",
                    {
                        "tooltip": (
                            "The clip_settings of the Video Crop + Rotate + Pad -> Clip that loads your clip. The node "
                            "then reads the clip itself, small, so a long clip never has to sit in memory."
                        ),
                    },
                ),
                "piece": (
                    "INT",
                    {
                        "forceInput": True,
                        "tooltip": "Which piece, counting from 0: wire the loop's iteration index here. Not wired: the first piece.",
                    },
                ),
            },
        }

    RETURN_TYPES = ("INT", "INT", "INT", "INT", "BOOLEAN", "INT", "INT")
    RETURN_NAMES = ("pieces", "start", "frames", "shared", "continues", "longest_start", "longest_frames")
    OUTPUT_TOOLTIPS = (
        "How many pieces the clip makes: wire it into Start Loop's max iteration.",
        "The first frame of this piece, counting from 0.",
        "Frames in this piece.",
        "Frames this piece repeats from the end of the piece before: 0 for the first piece and right after a cut.",
        "True when this piece carries on from the piece before (Shared above 0): wire it to Follow Video Latent's hold.",
        "The first frame of the clip's longest shot, the same for every piece. A clip that opens on someone else "
        "mostly does so briefly, so this is where to look for the person the clip is about.",
        "Frames in the longest shot, at most one piece.",
    )
    FUNCTION = "plan"

    def plan(self, piece_frames, shared_frames, split_at_cuts, scene_cut_threshold, images=None, clip_settings=None,
             piece=None):
        count, cuts = clip_cuts(images, clip_settings, scene_cut_threshold, bool(split_at_cuts))
        starts = shot_starts(cuts, count)
        pieces = plan_pieces(count, piece_frames, shared_frames, starts)
        index = 0 if piece is None else int(piece)
        if not 0 <= index < len(pieces):
            raise ValueError(f"Video Pieces: piece {index} is past the last one; this clip makes {len(pieces)} "
                             f"pieces, numbered 0 to {len(pieces) - 1}.")
        start, frames, shared = pieces[index]
        longest_start, longest_frames = longest_shot(count, starts, piece_frames)
        return (len(pieces), start, frames, shared, shared > 0, longest_start, longest_frames)


NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_VideoPieces": AusBossVideoPieces}
NODE_DISPLAY_NAME_MAPPINGS = {"AUSBOSS_NODES_VideoPieces": "Video Pieces 🆎"}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
