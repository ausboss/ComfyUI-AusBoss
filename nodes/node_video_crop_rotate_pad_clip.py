"""Video Crop + Rotate + Pad -> Clip 🆎."""

from __future__ import annotations

import asyncio
import math
import re

import torch

from ._execution_helpers import advance_progress, frame_progress, ignore_extra_inputs, raise_if_interrupted
from ._inpaint_crop_helpers import build_transform_stitcher as clip_stitcher
from ._media_helpers import list_input_videos, register_video_routes, resolve_video_path, video_metadata
from ._transform_engine import (
    resize_then_pad,
    stable_file_fingerprint,
    transform_tensor_batch_chunked,
)
from ._transform_inputs import resize_inputs, spec_from_values, transform_inputs
from ._video_load_helpers import (
    clip_load_window,
    decode_video_range,
    fixed_clip_window,
    lazy_audio_range,
    limit_clip_length,
    start_on_frame,
)


# Full-size frames worked on at a time when the clip is also resized.
_GROUP = 4

FRAME_SNAP_RULES = ("free", "8n+1", "4n+1", "17n+5")


def snap_frame_count(count: int, rule: str) -> int:
    """The largest ``step*n + offset`` count not above ``count`` for a rule
    like ``"8n+1"``; ``"free"`` (or anything unparseable) keeps ``count``.

    Video models keep only such counts - LTX 8n+1, Wan 4n+1, MiniMax H3
    17n+5 - and drop the tail, so trimming here keeps frames, audio, and
    duration honest and the stitcher the same length as the clip that comes
    back. A clip shorter than the smallest count is kept as it is.
    """
    count = max(0, int(count))
    match = re.fullmatch(r"(\d+)n\+(\d+)", str(rule or "free").strip().lower())
    if not match:
        return count
    step, offset = int(match.group(1)), int(match.group(2))
    if step <= 0 or offset <= 0 or count <= offset:
        return count
    return ((count - offset) // step) * step + offset


def clip_window_settings(path, video, source_mode, local_path, start_seconds, end_seconds, start_frame, end_frame,
                         last_seconds, nth, force_rate, resize_to_megapixels, megapixels, resize_method,
                         resolution_steps, values, max_frames=0):
    """The whole trim window and every setting that shapes a frame, for a second loader to load pieces of it.
    A wired frame_load_cap is left out (it limits only what this node loads); Length (max_frames) ends the window,
    as the OUT handle shows it."""
    start, end, _ = clip_load_window(path, start_seconds, end_seconds, 0, start_frame, end_frame, None, last_seconds)
    if int(max_frames or 0) > 0:
        meta = video_metadata(path)
        rate = float(force_rate or 0) or float(meta["fps"])
        limit = float(start) + int(max_frames) * max(1, int(nth)) / rate
        end = min(float(end) or float(meta["duration"]), limit)
    spec = spec_from_values(**values)
    return {
        "video": video, "source_mode": source_mode, "local_path": local_path,
        "start_seconds": float(start), "end_seconds": float(end),
        "every_nth": int(nth), "force_rate": float(force_rate or 0),
        "resize_to_megapixels": bool(resize_to_megapixels), "megapixels": float(megapixels),
        "resize_method": str(resize_method), "resolution_steps": int(resolution_steps),
        "transform": {name: values[name] for name in transform_inputs() if name in values},
        "fingerprint": spec.__dict__,
    }


def window_frame_count(path, window) -> int:
    """Frames the window gives at the output rate (the forced rate, else the source's) after Every nth."""
    meta = video_metadata(path)
    end = window["end_seconds"] or float(meta["duration"])
    rate = window["force_rate"] or float(meta["fps"])
    frames = int((end - window["start_seconds"]) * rate + 1e-6)
    return max(0, -(-frames // window["every_nth"]))


def uncapped_window(metadata, limits, force_rate, nth=1, frame_snap="free"):
    """The shared window after Min and Max seconds, ``limits`` as limit_clip_length
    gives them, and the frame snap, when a wired cap kept this node from loading all of it: as many
    frames as a load without that cap reads, ending where that load ends."""
    start, end, cap = limits
    duration, fps = float(metadata["duration"]), float(metadata["fps"])
    rate = float(force_rate or 0) or fps
    end = min(end or duration, duration)
    if float(force_rate or 0) > 0:
        frames = math.ceil((end - start) * rate - 1e-6)
    else:
        frames = math.ceil(end * fps - 1e-4) - math.ceil(start * fps - 1e-4)
    frames = -(-max(0, frames) // nth)
    if cap > 0:
        frames = min(frames, cap)
    frames = snap_frame_count(frames, frame_snap)
    return {"start_seconds": start, "end_seconds": start + frames * nth / rate}


def transform_and_resize(frames, spec, resize=None):
    """The clip through the transform and then the resize; ``resize`` is
    (megapixels, method, steps) or None.

    A resized clip goes through both a few frames at a time, so the transformed
    frames never sit in memory whole at their full size. Neither step looks
    across frames: each one gets the numbers the whole clip at once gives it.
    """
    total = int(frames.shape[0])
    if not resize or not total:
        return transform_tensor_batch_chunked(frames, spec)
    output = mask = geometry = None
    progress = frame_progress(total)
    for start in range(0, total, _GROUP):
        raise_if_interrupted()
        part, part_mask, part_geometry = transform_tensor_batch_chunked(frames[start : start + _GROUP], spec, track=False)
        part, part_mask, _ = resize_then_pad(part, part_mask, part_geometry, spec.fill_color, *resize)
        if output is None:
            geometry = part_geometry
            output = torch.empty((total, *part.shape[1:]), dtype=part.dtype, device=part.device)
            mask = torch.empty((total, *part_mask.shape[1:]), dtype=part_mask.dtype, device=part_mask.device)
        done = start + int(part.shape[0])
        output[start:done] = part
        mask[start:done] = part_mask
        advance_progress(progress, done, total)
    return output, mask, geometry


class AusBossVideoCropRotatePadClip:
    CATEGORY = "🆎 AusBoss/Video"
    DESCRIPTION = (
        "Loads a trimmed video and applies one rotate, crop, and pad transform "
        "to every frame: cut a border or a corner off, straighten a tilt, or "
        "grow fill-color bands for a video outpaint. Outputs the frames, the "
        "mask of the generated area (rotation corners and padding), the audio "
        "for the same window, the frame count, fps, size, and duration, and a "
        "stitcher so Stitch Inpaint can paste the source frames back over the "
        "generated clip. Set the clip with Start, Duration and Ends at, or drag "
        "its two handles on the timeline. Min and max seconds keep the clip's "
        "length inside a range, for an App-mode form that shows only the clip window."
    )
    SEARCH_ALIASES = [
        "video crop",
        "crop video",
        "rotate video",
        "pad video",
        "video outpaint",
        "trim video",
        "straighten video",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        required = {
            "video": (
                list_input_videos(),
                {"video_upload": True, "tooltip": "Choose a video in ComfyUI's input folder or use the upload button."},
            ),
            "source_mode": (
                ["input folder", "local path"],
                {"default": "input folder", "tooltip": "Local path mode reads a video already inside ComfyUI's input, output or temp folder in place, without an upload copy."},
            ),
            "local_path": (
                "STRING",
                {
                    "default": "",
                    "tooltip": (
                        "The video picked in the node's Outputs list, named the way ComfyUI "
                        "names a file in its output folder: clip.mp4 [output]. It is read in "
                        "place, without a copy. A whole path is not read."
                    ),
                },
            ),
            "start_seconds": (
                "FLOAT",
                {
                    "default": 0.0,
                    "min": 0.0,
                    "max": 86400.0,
                    "step": 0.01,
                    "tooltip": "Skip everything before this time.",
                },
            ),
            "end_seconds": (
                "FLOAT",
                {
                    "default": 0.0,
                    "min": 0.0,
                    "max": 86400.0,
                    "step": 0.01,
                    "tooltip": "Stop at this time; 0 runs to the end of the video.",
                },
            ),
            "seek_mode": (
                ["frame index", "time seconds"],
                {
                    "default": "frame index",
                    "tooltip": (
                        "Playhead position only: frame_index or frame_time picks the frame "
                        "the node and editor show. The output covers the whole trim window."
                    ),
                },
            ),
            "frame_index": (
                "INT",
                {
                    "default": 0,
                    "min": 0,
                    "max": 100000000,
                    "step": 1,
                    "tooltip": "Zero-based playhead frame shown on the node and in the editor; does not affect the output.",
                },
            ),
            "frame_time": (
                "FLOAT",
                {
                    "default": 0.0,
                    "min": 0.0,
                    "max": 86400.0,
                    "step": 0.001,
                    "tooltip": "Playhead position in seconds for time mode; does not affect the output.",
                },
            ),
        }
        # A fresh clip starts outpaint-ready: the in-context video models
        # this feeds (LTX IC-LoRA) paint pure black and leave a grey band
        # untouched, so black and an unfeathered mask are the defaults here
        # and what the editor's Reset returns to.
        required.update(transform_inputs(feather=0, fill_color="#000000"))
        required.update(resize_inputs())
        optional = {
            "every_nth": (
                "INT",
                {
                    "default": 1,
                    "min": 1,
                    "max": 512,
                    "step": 1,
                    "tooltip": (
                        "Keep one frame in this many; 2 halves the frame count and the "
                        "fps output divides to match, so the clip still plays at real speed."
                    ),
                },
            ),
            "max_frames": (
                "INT",
                {
                    "default": 0,
                    "min": 0,
                    "max": 100000,
                    "step": 1,
                    "tooltip": (
                        "Stop after this many kept frames; 0 processes the whole trim "
                        "window. Video models want 8n+1 counts: 49, 97, 121."
                    ),
                },
            ),
            "frame_snap": (
                list(FRAME_SNAP_RULES),
                {
                    "default": "free",
                    "tooltip": (
                        "Drop trailing frames so the count is one a video model "
                        "keeps: 8n+1 for LTX (49, 97, 121), 4n+1 for Wan, 17n+5 for "
                        "MiniMax H3 (124, 226). Free keeps every frame in the window."
                    ),
                },
            ),
            "stitch_blend": (
                "INT",
                {
                    "default": 32,
                    "min": 0,
                    "max": 512,
                    "step": 1,
                    "tooltip": (
                        "Ramp of the stitcher's paste, in pixels, into the kept "
                        "frames: where generated pixels fade over the source. "
                        "Separate from feather, which shapes the mask itself."
                    ),
                },
            ),
            "stitch_grow": (
                "INT",
                {
                    "default": 0,
                    "min": -256,
                    "max": 256,
                    "step": 1,
                    "tooltip": (
                        "Moves the paste boundary before the ramp: positive lets "
                        "the generation replace a strip of the source next to "
                        "the seam, negative keeps more of the source."
                    ),
                },
            ),
        }
        # Append timing controls: saved positional widget values stay intact.
        optional.update({
            "force_rate": ("FLOAT,INT", {
                "forceInput": True,
                "tooltip": "Output sampling rate before Every nth; 0 keeps the source rate. "
                           "Frames are dropped or repeated to preserve playback speed.",
            }),
            "start_frame": ("INT", {
                "forceInput": True, "min": 0,
                "tooltip": "Zero-based source start frame; overrides and locks Start. "
                           "Uses the source frame-rate grid.",
            }),
            "end_frame": ("INT", {
                "forceInput": True, "min": 0,
                "tooltip": "Exclusive source end frame; 0 means source end. Overrides and "
                           "locks Ends at. Uses the source frame-rate grid.",
            }),
            "frame_load_cap": ("INT", {
                "forceInput": True, "min": 0,
                "tooltip": "Maximum returned frames after rate conversion and Every nth, "
                           "before Frames for. Overrides and locks Duration; 0 means unlimited.",
            }),
            "fixed_frames": ("INT", {
                "default": 0, "min": 0, "max": 100000,
                "tooltip": "Exact output frames after rate conversion and Every nth; 0 = off. "
                           "Connected, it sets the length from Start. Overrides Ends at/end_frame, Duration, "
                           "frame_load_cap and Frames for. Duration = frames / output fps; 120 frames at 24 fps = 5 seconds. "
                           "The source must be long enough. A linked Start anchors the window.",
            }),
            "last_seconds": ("FLOAT", {
                "forceInput": True, "min": 0,
                "tooltip": "Load only this many seconds from the end of the clip; 0 loads all of it. "
                           "Use it to carry on from a clip: a long clip then costs no more memory than a short one.",
            }),
            # Appended after release: an App-mode form can show only the clip
            # window, and these keep whatever is picked there inside a range.
            "min_seconds": ("FLOAT", {
                "default": 0.0, "min": 0.0, "max": 86400.0, "step": 0.1,
                "tooltip": "The shortest the clip may be, in seconds; 0 = no limit. "
                           "A shorter pick grows to this. A video shorter than this is used whole.",
            }),
            "max_seconds": ("FLOAT", {
                "default": 0.0, "min": 0.0, "max": 86400.0, "step": 0.1,
                "tooltip": "The longest the clip may be, in seconds; 0 = no limit. "
                           "A longer pick, or the whole video, is cut to this.",
            }),
        })
        # Appended: a second loader that takes another's clip and settings, for a loop that loads one piece at a time.
        optional["clip_settings"] = ("AUSBOSS_CLIP_SETTINGS", {
            "tooltip": "Connect another Video Crop + Rotate + Pad -> Clip's clip_settings to load its clip with its trim, "
                       "crop and size; this node's own clip and settings are then unused. start_frame then counts "
                       "output frames from that clip's IN, so a loop can load one piece of a long clip at a time.",
        })
        return {"required": required, "optional": optional}

    # Appended outputs only: saved workflows address these by index.
    RETURN_TYPES = ("IMAGE", "MASK", "AUDIO", "INT", "FLOAT", "INT", "INT", "FLOAT", "AUSBOSS_STITCHER", "IMAGE",
                    "AUSBOSS_CLIP_SETTINGS", "INT", "AUDIO")
    RETURN_NAMES = ("frames", "mask", "audio", "frame_count", "fps", "width", "height", "duration", "stitcher", "original",
                    "clip_settings", "window_frames", "window_audio")
    OUTPUT_TOOLTIPS = (
        "Every frame of the trim window, transformed, as a BHWC batch.",
        "BHW generated-area mask per frame: rotation corners and padding, feathered.",
        "Audio for the same window; silent when the video has no audio track.",
        "Number of frames returned.",
        "Frames per second of the returned batch: the forced rate (or source rate) divided by every_nth.",
        "Frame width after the transform and any resize.",
        "Frame height after the transform and any resize.",
        "Duration in seconds of the returned frames.",
        "For Stitch Inpaint: pastes the source frames back over a generated clip "
        "of this size, blending only across the padded and rotated-in area.",
        "The selected source frames before rotation, crop, padding, or resize; same timing as frames.",
        "This clip and its trim, crop and size, for another of these loaders to load a piece of it.",
        "How many frames the whole trim window gives at the output rate, however many this node loaded.",
        "The sound of the whole trim window, however many frames this node loaded.",
    )
    FUNCTION = "load_transform"

    async def load_transform(
        self,
        video: str,
        source_mode: str,
        local_path: str,
        start_seconds: float,
        end_seconds: float,
        seek_mode: str = "frame index",
        frame_index: int = 0,
        frame_time: float = 0.0,
        resize_to_megapixels=False,
        megapixels=1.0,
        resize_method="lanczos",
        resolution_steps=1,
        every_nth=1,
        max_frames=0,
        frame_snap="free",
        stitch_blend=32,
        stitch_grow=0,
        force_rate=0.0,
        start_frame=None,
        end_frame=None,
        frame_load_cap=None,
        fixed_frames=0,
        last_seconds=0.0,
        min_seconds=0.0,
        max_seconds=0.0,
        clip_settings=None,
        **values,
    ):
        if clip_settings:
            # Another loader's clip: its window, crop and size; start_frame counts output frames from its IN.
            got = dict(clip_settings)
            video, source_mode, local_path = got["video"], got["source_mode"], got["local_path"]
            every_nth, force_rate = got["every_nth"], got["force_rate"]
            resize_to_megapixels, megapixels = got["resize_to_megapixels"], got["megapixels"]
            resize_method, resolution_steps = got["resize_method"], got["resolution_steps"]
            values = {**values, **got["transform"]}
            window_start, window_end = float(got["start_seconds"]), float(got["end_seconds"])
            rate = float(force_rate or 0) or float(video_metadata(resolve_video_path(source_mode, video, local_path))["fps"])
            offset = max(0, int(start_frame or 0)) * max(1, int(every_nth)) / rate
            start_seconds, end_seconds = window_start + offset, window_end
            start_frame = end_frame = None
            max_frames, last_seconds, fixed_frames = 0, 0.0, 0
        path = resolve_video_path(source_mode, video, local_path)
        nth = max(1, int(every_nth))
        if float(force_rate or 0) > 0 and not clip_settings:
            start_seconds = start_on_frame(video_metadata(path), start_seconds)
        window = clip_window_settings(path, video, source_mode, local_path, start_seconds, end_seconds, start_frame,
                                      end_frame, last_seconds, nth, force_rate, resize_to_megapixels, megapixels,
                                      resize_method, resolution_steps, values, max_frames)
        start_seconds, end_seconds, cap = clip_load_window(
            path, start_seconds, end_seconds, max_frames, start_frame, end_frame, frame_load_cap, last_seconds
        )
        # The same load without the wired cap, which says whether the cap cuts anything.
        free = clip_load_window(path, window["start_seconds"], window["end_seconds"], max_frames, None, None, None, 0.0)
        fixed_frames = int(fixed_frames)
        limited = not fixed_frames and (float(min_seconds or 0) > 0 or float(max_seconds or 0) > 0)
        if not 0 <= fixed_frames <= 100000:
            raise ValueError("Fixed frames must be between 0 and 100000.")
        if fixed_frames:
            start_seconds, end_seconds, cap = fixed_clip_window(
                video_metadata(path), start_seconds, fixed_frames, force_rate, nth
            )
        elif float(min_seconds or 0) > 0 or float(max_seconds or 0) > 0:
            # An exact Fixed frames count wins over the limits.
            metadata = video_metadata(path)
            rate = float(force_rate or 0) or float(metadata.get("fps") or 0)
            limits = (metadata.get("duration") or 0, nth / rate if rate > 0 else 0.0, min_seconds, max_seconds)
            free = limit_clip_length(*free, *limits)
            start_seconds, end_seconds, cap = limit_clip_length(start_seconds, end_seconds, cap, *limits)
        own_cap = 0 if fixed_frames or clip_settings else int(frame_load_cap or 0)
        capped = 0 < own_cap == cap and not 0 < free[2] <= own_cap and abs(free[0] - start_seconds) < 1e-9
        if capped:
            # One frame more than the cap tells a cap that cuts from one that just fits.
            start_seconds, end_seconds, cap = free[0], free[1], own_cap + 1
        # The decode blocks for as long as the trim is; off the loop so the
        # executor keeps answering, with the context ComfyUI's progress and
        # interrupt hooks need carried along. Its errors name this node and
        # suggest only inputs it has - there is no custom size here.
        frames, source_fps = await asyncio.to_thread(
            decode_video_range, path, float(start_seconds), float(end_seconds), 0, 0, nth, cap, force_rate,
            source="Video Crop + Rotate + Pad -> Clip",
            memory_advice=(
                "Trim a shorter start/end window, raise every_nth, or load fewer "
                "frames with max_frames or fixed_frames."
            ),
        )
        capped = capped and int(frames.shape[0]) > own_cap
        if capped:
            frames = frames[:own_cap]
        decoded = int(frames.shape[0])
        if fixed_frames and int(frames.shape[0]) != fixed_frames:
            raise ValueError("The source did not decode enough frames for Fixed frames. Reduce the requested length.")
        keep = fixed_frames or snap_frame_count(int(frames.shape[0]), frame_snap)
        if keep < frames.shape[0]:
            frames = frames[:keep]
        # Fixed frames, the min/max limits and frame snapping move the trim after the window above was read, so the
        # next loader gets the window this node really loaded (a wired frame_load_cap stays this node's own).
        if capped:
            if limited or str(frame_snap) != "free":
                window.update(uncapped_window(video_metadata(path), free, force_rate, nth, frame_snap))
        elif not clip_settings and (fixed_frames or keep < decoded or limited):
            window["start_seconds"] = float(start_seconds)
            window["end_seconds"] = float(start_seconds) + int(frames.shape[0]) * nth / float(source_fps)
        spec = spec_from_values(**values)
        resize = (float(megapixels), str(resize_method), int(resolution_steps)) if resize_to_megapixels else None
        output, mask, geometry = await asyncio.to_thread(transform_and_resize, frames, spec, resize)
        stitcher = clip_stitcher(
            output, mask, geometry, int(stitch_blend), int(stitch_grow),
            source="Video Crop + Rotate + Pad -> Clip",
        )
        fps = source_fps / nth
        frame_count = int(output.shape[0])
        duration = frame_count / fps if fps > 0 else 0.0
        # Deferred: the track is decoded only if something reads the AUDIO
        # output, and the window ends where the kept frames end.
        audio = lazy_audio_range(path, float(start_seconds), float(start_seconds) + duration)
        return (
            output,
            mask,
            audio,
            frame_count,
            float(fps),
            int(output.shape[2]),
            int(output.shape[1]),
            float(duration),
            stitcher,
            frames,
            window,
            window_frame_count(path, window),
            lazy_audio_range(path, window["start_seconds"], window["end_seconds"] or float(video_metadata(path)["duration"])),
        )

    @classmethod
    @ignore_extra_inputs
    def VALIDATE_INPUTS(cls, video, source_mode, local_path):
        # Only the source is read here. ComfyUI files a failed check once per
        # input named here and skips its own range and list checks for them;
        # naming input_types, as this signature once did, also switched off
        # its link-type checks for the whole node. video and source_mode
        # skip the list check on purpose: in local path mode the
        # video choice is unused and may be stale. resolve_video_path reads
        # only the input folder, or a video named inside ComfyUI's input,
        # output or temp folder. The trim window, force_rate and Fixed frames
        # are checked when the node runs (clip_load_window, fixed_clip_window,
        # decode_video_range), where wired values are known; ComfyUI starts
        # async nodes such as this one ahead of the others.
        if source_mode == "input folder" and not str(video or "").strip():
            return True  # a loader fed clip_settings needs no clip of its own; without one the run names the problem
        try:
            resolve_video_path(source_mode, video, local_path)
        except Exception as exc:
            return f"Video Crop + Rotate + Pad: {exc}"
        return True

    @classmethod
    def IS_CHANGED(
        cls,
        video,
        source_mode,
        local_path,
        start_seconds,
        end_seconds,
        seek_mode="frame index",
        frame_index=0,
        frame_time=0.0,
        every_nth=1,
        max_frames=0,
        frame_snap="free",
        stitch_blend=32,
        stitch_grow=0,
        **values,
    ):
        settings = values.pop("clip_settings", None)
        if settings:
            got = dict(settings)
            try:
                path = resolve_video_path(got["source_mode"], got["video"], got["local_path"])
            except Exception:
                return float("nan")
            keep = {name: values.get(name) for name in ("start_frame", "frame_load_cap", "end_frame")}
            return stable_file_fingerprint(path, {**{k: v for k, v in got.items() if k != "fingerprint"}, **keep,
                                                  "fingerprint": str(got.get("fingerprint"))})
        # The preview position (seek_mode, frame_index, frame_time) never
        # changes the output, so it stays out of the fingerprint. That alone
        # cannot stop a scrub from re-running the clip - every input is in
        # ComfyUI's cache key - which is why the frontend queues those three
        # widgets as fixed values (installTransformNode, transform_editor.mjs).
        try:
            path = resolve_video_path(source_mode, video, local_path)
        except Exception:
            path = None  # refused: hashed by its text only, never opened
        spec = spec_from_values(**values)
        resize = {name: values.get(name) for name in resize_inputs()}
        return stable_file_fingerprint(
            path,
            {
                "video": video,
                "source_mode": source_mode,
                "local_path": local_path,
                "start_seconds": round(float(start_seconds), 6),
                "end_seconds": round(float(end_seconds), 6),
                "every_nth": max(1, int(every_nth)),
                "max_frames": max(0, int(max_frames)),
                "frame_snap": str(frame_snap),
                **{name: values.get(name) for name in ("force_rate", "start_frame", "end_frame", "frame_load_cap", "fixed_frames", "last_seconds", "min_seconds", "max_seconds")},
                "stitch_blend": int(stitch_blend),
                "stitch_grow": int(stitch_grow),
                **spec.__dict__,
                **resize,
            },
        )


register_video_routes()

NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_VideoCropRotatePadClip": AusBossVideoCropRotatePadClip}
NODE_DISPLAY_NAME_MAPPINGS = {
    "AUSBOSS_NODES_VideoCropRotatePadClip": "Video Crop + Rotate + Pad → Clip 🆎"
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
