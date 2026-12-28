"""Save Video 🆎."""

from __future__ import annotations

import asyncio
import atexit
from pathlib import Path
from ._image_save_helpers import metadata_disabled, require_output_path, sanitize_exact_name
from ._step_preview_helpers import STEP_PREVIEW_DEFAULT, register_step_preview_handler

from ._video_save_helpers import (
    VIDEO_FORMATS,
    PieceWriter,
    encode_video,
    pingpong_frames,
    resolve_encode_fps,
    video_components,
    workflow_metadata,
)

try:
    import folder_paths
except ImportError:  # Offline tests import this module without ComfyUI.
    folder_paths = None

# Files being written now. ComfyUI starts every save of a list together, so the
# next free number on disk is the same one for all of them.
_SAVING: set = set()
# Clips being saved a piece at a time, by (filename_prefix, format, place in a
# list, node). A loop runs a fresh copy of the node on every pass, so the open
# file is kept here; two nodes in one loop each keep their own.
_PIECE_WRITERS: dict = {}
PIECES_NEED_FRAMES = (
    "Save Video: a wired video is saved whole. To save a clip a piece at a time, wire each piece to frames."
)
PIECES_NO_PINGPONG = (
    "Save Video: pingpong needs the whole clip at once, so it cannot be used while saving a piece at a "
    "time. Turn pingpong off."
)
PIECES_NEED_LAST = (
    "Save Video: first_piece is wired but last_piece is not, so the clip would never be finished. Wire "
    "Start Loop's is_last to last_piece."
)


def _claim_file(folder, filename: str, counter: int, extension: str) -> Path:
    """The next file no other save is writing. Give it back with ``_SAVING.discard``."""
    while (path := Path(folder) / f"{filename}_{counter:05}_.{extension}") in _SAVING:
        counter += 1
    _SAVING.add(path)
    return path


def _hold_file(folder, filename: str, counter: int, extension: str) -> Path:
    """_claim_file with an empty file on disk that holds the name, and only a
    name nothing else has taken by then: another ComfyUI may share the folder."""
    Path(folder).mkdir(parents=True, exist_ok=True)
    while True:
        path = _claim_file(folder, filename, counter, extension)
        try:
            path.touch(exist_ok=False)
            return path
        except FileExistsError:
            counter = int(path.stem[len(filename) + 1:].rstrip("_")) + 1
            _SAVING.discard(path)
        except BaseException:
            _SAVING.discard(path)
            raise


def _executing():
    try:
        from comfy_execution.utils import get_executing_context

        return get_executing_context()
    except Exception:
        return None


def _run_id():
    """The id of the run executing now, or None when it cannot be told."""
    context = _executing()
    return context.prompt_id if context else None


def _place_on_graph(dynprompt):
    """Which item of a list this is, and the id the running node has on the
    graph: the same on every pass of a loop. None where it cannot be told."""
    context = _executing()
    if context is None:
        return None, None
    node_id = str(context.node_id)
    try:
        node_id = str(dynprompt.get_display_node_id(node_id))
    except Exception:
        pass
    return getattr(context, "list_index", None), node_id


def _open_clip(key, first_piece):
    """The key of the clip this pass adds to.

    A loop that does not say which node its copies stand for gives every pass
    another id. A later pass then adds to the only clip open under its name.
    """
    if key in _PIECE_WRITERS or first_piece is None or first_piece:
        return key
    alike = [other for other in _PIECE_WRITERS if other[:3] == key[:3]]
    return alike[0] if len(alike) == 1 else key


def _drop_unfinished(run) -> None:
    """Close and delete clips an earlier run started and never finished."""
    if run is None:
        return
    for key in [key for key, writer in _PIECE_WRITERS.items() if writer.run not in (None, run)]:
        _PIECE_WRITERS.pop(key).abort()


@atexit.register
def _drop_all() -> None:
    """ComfyUI is closing: a clip still open is never going to be finished."""
    while _PIECE_WRITERS:
        _PIECE_WRITERS.popitem()[1].abort()


class AusBossSaveVideo:
    CATEGORY = "🆎 AusBoss/Video"
    DESCRIPTION = (
        "Saves a frame batch as mp4 (h264/h265, CPU or NVENC), webm (vp9/av1), "
        "ProRes mov, lossless ffv1 mkv, gif or webp - with optional muxed audio "
        "and the workflow embedded, so the file drags back into ComfyUI. "
        "pingpong bounces the clip for a seamless loop. Wire fps straight from "
        "Load Video 🆎 to keep the source timing, or connect a core VIDEO to "
        "encode that whole video instead."
    )
    SEARCH_ALIASES = [
        "save video",
        "export video",
        "video combine",
        "mp4",
        "webm",
        "h265",
        "gif",
        "webp",
        "prores",
        "nvenc",
        "pingpong",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                # FLOAT, not INT, however whole the number usually looks: the
                # real broadcast rates are 23.976, 29.97 and 59.94, and Load
                # Video's fps output is a FLOAT that would no longer connect
                # here. The step is what a typed rate is rounded to; the card's
                # own arrows go by 1 (js/widget_cards).
                "fps": (
                    "FLOAT",
                    {
                        "default": 16.0,
                        "min": 0.01,
                        "max": 240.0,
                        "step": 0.001,
                        "tooltip": (
                            "Playback frame rate; wire Load Video's fps output to match "
                            "the source. A connected video input brings its own rate and "
                            "overrides this widget. Fractional rates like 23.976 and "
                            "29.97 can be typed in."
                        ),
                    },
                ),
                "filename_prefix": (
                    "STRING",
                    {
                        "default": "video",
                        "tooltip": "Saved under the output folder; subfolders are created automatically.",
                    },
                ),
                "crf": (
                    "INT",
                    {
                        "default": 19,
                        "min": 0,
                        "max": 51,
                        "step": 1,
                        "tooltip": (
                            "Encode quality: lower is better and larger. 19 is "
                            "visually lossless for h264; h265 and vp9 read the "
                            "same scale (vp9 tolerates a few points higher)."
                        ),
                    },
                ),
            },
            # frames leads the optional group so the socket order the frontend
            # draws — frames, audio, video — is the order saved workflows
            # already link against. It is optional only because a connected
            # video carries its own frames; one of the two must be present.
            "optional": {
                "frames": (
                    "IMAGE",
                    {"tooltip": "BHWC frame batch to encode. Not needed when a video is connected."},
                ),
                "audio": (
                    "AUDIO",
                    {"tooltip": "Optional track muxed into the file, e.g. Load Video's audio output."},
                ),
                "video": (
                    "VIDEO",
                    {
                        "tooltip": (
                            "Optional core VIDEO. When connected, its frames and audio "
                            "supersede the frames and audio inputs, and its own frame "
                            "rate wins over the fps widget; a differing widget rate is "
                            "logged once to the console. ComfyUI core decodes the whole "
                            "file into memory before this node sees a frame: that phase "
                            "reports no progress and does not stop on Cancel, which "
                            "takes effect once the encode starts. Wiring frames instead "
                            "keeps the whole run interruptible."
                        ),
                    },
                ),
                "format": (
                    list(VIDEO_FORMATS),
                    {
                        "default": "mp4 h264",
                        "tooltip": (
                            "Container and codec. mp4 h264 plays everywhere; mp4 h265 "
                            "halves the size at the same quality where supported; the "
                            "nvenc pair encodes on an NVIDIA GPU instead of the CPU "
                            "(much faster, slightly larger); webm vp9 and webm av1 suit "
                            "the web and mux Opus; mov prores is a ProRes HQ editing "
                            "master; mkv ffv1 is bit-exact lossless and very large. "
                            "gif and webp are silent, loop forever, and hold every "
                            "frame in memory - keep those to short clips."
                        ),
                    },
                ),
                # Appended after format on purpose: widgets_values is positional,
                # so anything inserted earlier would shift the values a saved
                # workflow already stores against fps, filename_prefix and crf.
                "pingpong": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": (
                            "Play the clip forward then backward so it loops seamlessly. "
                            "Roughly doubles the frame count and the encode time; the "
                            "first and last frames are not repeated at the turnaround."
                        ),
                    },
                ),
                "save_metadata": (
                    "BOOLEAN",
                    {
                        "default": True,
                        "tooltip": (
                            "Embed the prompt and workflow in the file, so an mp4 "
                            "dragged back onto the canvas restores its graph. Turn off "
                            "to share a file without your prompts and node graph inside "
                            "it. gif never carries metadata."
                        ),
                    },
                ),
                "step_preview": (
                    "BOOLEAN",
                    {
                        "default": STEP_PREVIEW_DEFAULT,
                        "tooltip": (
                            "Show the clip here while it is being made: after "
                            "each step, a few of its frames play in a loop, "
                            "with a Stop button. Display only: what is saved does not "
                            "change. A run with this on asks ComfyUI for the "
                            "step pictures, unless you chose a preview method "
                            "in ComfyUI's settings."
                        ),
                    },
                ),
                "first_piece": (
                    "BOOLEAN",
                    {
                        "forceInput": True,
                        "tooltip": (
                            "For a long clip made in a loop, one piece each time round. True "
                            "on the first piece: a new file starts. Wire Start Loop's is_first."
                        ),
                    },
                ),
                "last_piece": (
                    "BOOLEAN",
                    {
                        "forceInput": True,
                        "tooltip": (
                            "True on the last piece: the file is finished, the sound is added, "
                            "and the clip shows here. Wire Start Loop's is_last. With these two "
                            "wired, each piece is saved as it arrives, so a long clip never has "
                            "to fit in memory whole."
                        ),
                    },
                ),
            },
            "hidden": {"prompt": "PROMPT", "extra_pnginfo": "EXTRA_PNGINFO", "dynprompt": "DYNPROMPT"},
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("file_path",)
    OUTPUT_TOOLTIPS = (
        "Absolute path of the file this run saved, for downstream nodes "
        "that want the file itself.",
    )
    OUTPUT_NODE = True
    FUNCTION = "save"

    async def save(
        self,
        fps,
        filename_prefix,
        crf,
        frames=None,
        audio=None,
        video=None,
        format="mp4 h264",
        pingpong=False,
        save_metadata=True,
        step_preview=STEP_PREVIEW_DEFAULT,
        first_piece=None,
        last_piece=None,
        prompt=None,
        extra_pnginfo=None,
        dynprompt=None,
    ):
        if folder_paths is None:
            raise RuntimeError("Save Video requires ComfyUI's folder_paths at runtime.")
        _drop_unfinished(_run_id())
        if first_piece is not None or last_piece is not None:
            return await self._save_piece(
                fps, filename_prefix, crf, frames, audio, video, format, pingpong, save_metadata,
                first_piece, last_piece, prompt, extra_pnginfo, dynprompt,
            )
        # Pulling a VIDEO's components decodes the whole file, so it joins the
        # encode on a worker thread rather than stalling the event loop. It is
        # the one phase here that cannot be instrumented: core declares
        # VideoInput.get_components() with no arguments (comfy_api/latest/
        # _input/video_types.py) and its VideoFromFile implementation runs a
        # bare demux loop, so there is no progress or interrupt seam to pass.
        # A Cancel raised during it is only noticed by the first frame check
        # inside encode_video, once control comes back.
        source = await asyncio.to_thread(video_components, video)
        if source is not None:
            # A connected VIDEO supersedes the frames/audio inputs and keeps
            # its own timing; everything below is the unchanged encode path,
            # so bt709 tagging, metadata and the result player still apply.
            frames, audio, video_fps = source
            fps, notice = resolve_encode_fps(float(fps), video_fps)
            if notice:
                print(notice)
        elif frames is None:
            raise ValueError(
                "Save Video: connect either a frames batch or a video to encode."
            )
        # Before get_save_image_path, which reads the batch's dimensions, and
        # before the duration the preview reports: the bounce is part of the
        # clip, not a playback trick, so every frame count downstream counts it.
        if pingpong:
            frames = pingpong_frames(frames)
        filename_prefix = sanitize_exact_name(filename_prefix, "Save Video: filename_prefix")
        output_root = Path(folder_paths.get_output_directory())
        require_output_path(output_root / filename_prefix, output_root)
        full_output_folder, filename, counter, subfolder, filename_prefix = (
            folder_paths.get_save_image_path(
                filename_prefix,
                folder_paths.get_output_directory(),
                int(frames.shape[2]),
                int(frames.shape[1]),
            )
        )
        extension = VIDEO_FORMATS[format][0] if format in VIDEO_FORMATS else "mp4"
        require_output_path(Path(full_output_folder) / filename, output_root)
        output_path = _hold_file(full_output_folder, filename, counter, extension)
        file = output_path.name
        try:
            require_output_path(output_path, output_root)
            # --disable-metadata is the server owner's call and beats the widget,
            # as it does for Save Image and core's own Save Video.
            embed = save_metadata and not metadata_disabled()
            width, height, frame_count = await asyncio.to_thread(
                encode_video,
                output_path,
                frames,
                float(fps),
                audio,
                int(crf),
                workflow_metadata(prompt, extra_pnginfo) if embed else None,
                str(format),
            )
        except BaseException:
            output_path.unlink(missing_ok=True)
            raise
        finally:
            _SAVING.discard(output_path)
        return {
            "ui": {
                "images": [{
                    "filename": file,
                    "subfolder": subfolder,
                    "type": "output",
                    "width": width,
                    "height": height,
                    "frame_count": frame_count,
                    "fps": float(fps),
                    "duration": frame_count / float(fps),
                }],
                "animated": (True,),
            },
            "result": (str(output_path),),
        }

    async def _save_piece(self, fps, filename_prefix, crf, frames, audio, video, format, pingpong,
                          save_metadata, first_piece, last_piece, prompt, extra_pnginfo, dynprompt=None):
        """One piece of a clip saved through a loop: open on the first, add, finish on the last."""
        if video is not None:
            raise ValueError(PIECES_NEED_FRAMES)
        if frames is None:
            raise ValueError("Save Video: connect either a frames batch or a video to encode.")
        if pingpong:
            raise ValueError(PIECES_NO_PINGPONG)
        if last_piece is None:
            raise ValueError(PIECES_NEED_LAST)
        filename_prefix = sanitize_exact_name(filename_prefix, "Save Video: filename_prefix")
        key = _open_clip((filename_prefix, str(format), *_place_on_graph(dynprompt)), first_piece)
        writer = _PIECE_WRITERS.get(key)
        if writer is not None and (first_piece is None or first_piece):
            # A run that stopped part way left this one open: it is not a clip.
            _PIECE_WRITERS.pop(key).abort()
            writer = None
        if writer is None:
            output_root = Path(folder_paths.get_output_directory())
            require_output_path(output_root / filename_prefix, output_root)
            width, height = int(frames.shape[2]), int(frames.shape[1])
            full_output_folder, filename, counter, subfolder, _prefix = folder_paths.get_save_image_path(
                filename_prefix, folder_paths.get_output_directory(), width, height
            )
            extension = VIDEO_FORMATS[format][0] if format in VIDEO_FORMATS else "mp4"
            # The encoder may write nothing until the clip is finished. An
            # empty file holds the name until then, for every other saver.
            require_output_path(Path(full_output_folder) / filename, output_root)
            output_path = _hold_file(full_output_folder, filename, counter, extension)
            file = output_path.name
            try:
                require_output_path(output_path, output_root)
                embed = save_metadata and not metadata_disabled()
                writer = await asyncio.to_thread(
                    PieceWriter, output_path, float(fps), audio, int(crf),
                    workflow_metadata(prompt, extra_pnginfo) if embed else None, str(format), width, height,
                )
            except BaseException:
                output_path.unlink(missing_ok=True)
                raise
            finally:
                _SAVING.discard(output_path)
            writer.shown = (file, subfolder, float(fps))
            writer.run = _run_id()
            _PIECE_WRITERS[key] = writer
        try:
            await asyncio.to_thread(writer.add, frames)
            if last_piece:
                width, height, frame_count = await asyncio.to_thread(writer.finish)
        except BaseException:
            _PIECE_WRITERS.pop(key, None)
            writer.abort()
            raise
        if not last_piece:
            return {"result": (str(writer.path),)}
        _PIECE_WRITERS.pop(key, None)
        file, subfolder, rate = writer.shown
        return {
            "ui": {
                "images": [{
                    "filename": file,
                    "subfolder": subfolder,
                    "type": "output",
                    "width": width,
                    "height": height,
                    "frame_count": frame_count,
                    "fps": rate,
                    "duration": frame_count / rate,
                }],
                "animated": (True,),
            },
            "result": (str(writer.path),),
        }

    @classmethod
    def IS_CHANGED(cls, **values):
        # A clip saved in pieces needs every pass, so a loop that reuses its
        # finished passes must still run this node on each. A wired input is
        # named here with no value; one that is not wired is not named.
        if "first_piece" in values or "last_piece" in values:
            return float("nan")
        return ""

    # No VALIDATE_INPUTS: ComfyUI's own check holds a typed fps to the
    # widget's 0.01-240 and every other value to its range or list. A wired
    # fps is only known at execution, where the encoder checks it again.


register_step_preview_handler()

NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_SaveVideo": AusBossSaveVideo}
NODE_DISPLAY_NAME_MAPPINGS = {"AUSBOSS_NODES_SaveVideo": "Save Video 🆎"}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
