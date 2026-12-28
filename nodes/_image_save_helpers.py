"""Naming, policy, and encoding for the AusBoss Save Image node. Save Video
shares its name check, output-folder check and --disable-metadata switch.

The naming and collision logic is pure so tests can drive it without a
filesystem; the encoders (PNG, WebP, JPEG XL, AVIF) sit at the
bottom and are the only functions that touch PIL.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import threading
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

import numpy as np
import torch
from PIL import Image

# Extensions recognized (and stripped) on an exact filename, so pairing a
# save with "photo123.jpg" under png format yields photo123.png, not
# photo123.jpg.png. Anything else after a dot is part of the name.
IMAGE_EXTENSIONS = {
    ".avif", ".bmp", ".gif", ".jpeg", ".jpg", ".jxl",
    ".png", ".tif", ".tiff", ".webp",
}

IMAGE_FORMATS = ("png", "webp lossless", "jxl lossless", "webp lossy", "avif lossy")
# The formats that throw detail away to make a small file; Quality is theirs.
LOSSY_FORMATS = ("webp lossy", "avif lossy")
DEFAULT_QUALITY = 90
EXISTING_POLICIES = ("overwrite", "skip", "error")

FORMAT_EXTENSIONS = {
    "png": "png", "webp lossless": "webp", "jxl lossless": "jxl",
    "webp lossy": "webp", "avif lossy": "avif",
}

COUNTER_WIDTH = 5
BATCH_WIDTH = 3
# Save Image and Compare choose counters and write under this same lock.
IMAGE_SAVE_LOCK = threading.Lock()


def metadata_disabled() -> bool:
    """True when ComfyUI was launched with --disable-metadata.

    That flag is the server owner's decision that no save embeds workflows,
    so it overrides the node's own toggle. Fail-soft outside ComfyUI.
    """
    try:
        from comfy.cli_args import args

        return bool(getattr(args, "disable_metadata", False))
    except Exception:
        return False


def jxl_available() -> bool:
    """True when the optional pillow-jxl-plugin can register the codec."""
    try:
        import pillow_jxl  # noqa: F401
    except Exception:
        return False
    return True


def avif_available() -> bool:
    """True when this Pillow can write AVIF (11.3 and newer, as a rule)."""
    try:
        from PIL import features

        return bool(features.check("avif"))
    except Exception:
        return False


def require_format(format_name: str) -> None:
    """Stop with what to install when this ComfyUI cannot write a format."""
    if format_name == "jxl lossless" and not jxl_available():
        raise RuntimeError(
            "Save Image: JPEG XL needs the optional pillow-jxl-plugin "
            "(add the pillow-jxl-plugin package to ComfyUI's python)."
        )
    if format_name == "avif lossy" and not avif_available():
        raise RuntimeError(
            "Save Image: AVIF needs Pillow 11.3 or newer in ComfyUI's python. "
            "Update the Pillow package, or pick WebP."
        )


def strip_image_extension(name: str) -> str:
    """Drop one trailing image extension; other suffixes stay part of the name."""
    text = str(name or "").strip()
    suffix = PurePosixPath(text).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return text[: -len(suffix)]
    return text


def sanitize_exact_name(name: str, source: str = "Save Image: exact_name") -> str:
    """Normalize an exact name into a safe relative subpath.

    Widget values are attacker-controlled: parent traversal, drive letters,
    and rooted paths are rejected rather than silently rewritten, so the
    save always lands inside the chosen output root. Forward and backward
    slashes both separate subfolders. ``source`` names the node and input
    in the error, as "Node: input", so Save Video's prefix is reported
    against Save Video.
    """
    text = str(name or "").strip().replace("\\", "/")
    if not text:
        return ""
    if ":" in text or PureWindowsPath(text).drive or text.startswith("/"):
        raise ValueError(f"{source} must be a relative name, not a rooted path.")
    parts = [part for part in text.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise ValueError(f"{source} may not contain '..'.")
    if not parts:
        return ""
    return "/".join(parts)


OUTPUT_DIR_RULE = (
    "Save Image saves only inside ComfyUI's output folder: output_dir takes a "
    "subfolder name such as sets/portraits, or stays empty for the output folder itself."
)


def resolve_output_root(output_dir: str, default_root: str | Path) -> Path:
    """'' -> the output folder; otherwise a subfolder inside it.

    output_dir is a widget, and widget values arrive through ComfyUI's
    unauthenticated /prompt route, so Save Image writes only inside the
    output folder, like ComfyUI's own Save Image. Rooted paths, drive
    letters, network paths, '~' and '..' are refused from the text alone,
    before anything touches the disk; a subfolder that a link would carry
    outside the output folder is refused as well.
    """
    text = str(output_dir or "").strip()
    default = Path(default_root)
    if not text:
        return default
    written = text.replace("\\", "/")
    parts = [part for part in written.split("/") if part not in ("", ".")]
    if written.startswith(("/", "~")) or ":" in written or PureWindowsPath(text).drive or ".." in parts:
        raise ValueError(OUTPUT_DIR_RULE)
    if not parts:
        return default
    root = default.resolve()
    resolved = (root / "/".join(parts)).resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError(OUTPUT_DIR_RULE)
    return resolved


def require_output_path(path: Path, output_root: Path) -> Path:
    """Check the final destination too: a filename or caption can be a symlink."""
    root = output_root.resolve()
    resolved = path.resolve()
    if root not in resolved.parents and resolved != root:
        raise ValueError("Save destination must stay inside ComfyUI's output folder.")
    return path


def plan_exact_names(base: str, extension: str, count: int) -> list[str]:
    """One exact filename, or numbered siblings for a batch.

    A single image gets exactly ``base.ext`` — the whole point of exact
    mode. A batch cannot share one name, so frames become base_001.ext …
    in a stable width that sorts correctly.
    """
    if count <= 0:
        return []
    if count == 1:
        return [f"{base}.{extension}"]
    width = max(3, len(str(count)))
    return [f"{base}_{index:0{width}}.{extension}" for index in range(1, count + 1)]


def split_prefix(prefix: str) -> tuple[str, str]:
    """A sanitized local prefix as (subfolder, basename); '' subfolder at root."""
    clean = sanitize_exact_name(prefix) or "image"
    if "/" in clean:
        folder, base = clean.rsplit("/", 1)
        return folder, base
    return "", clean


def fill_name_tokens(text: str, now: datetime, width: int, height: int) -> str:
    """Fill the name tokens ComfyUI's own Save Image fills on the server.

    %width% and %height% are the picture's size. %year% %month% %day%
    %hour% %minute% %second% are the time of the save, two digits each but
    the year. %date:...% and %Node.setting% are filled by the browser before
    a run is sent, so they do not come through here. Any other text between
    percent signs stays as typed.
    """
    text = str(text or "")
    if "%" not in text:
        return text
    values = {
        "width": str(int(width)),
        "height": str(int(height)),
        "year": f"{now.year:04d}",
        "month": f"{now.month:02d}",
        "day": f"{now.day:02d}",
        "hour": f"{now.hour:02d}",
        "minute": f"{now.minute:02d}",
        "second": f"{now.second:02d}",
    }
    for name, value in values.items():
        text = text.replace(f"%{name}%", value)
    return text


def name_stem(base: str, flags: dict, now: datetime, width: int, height: int) -> str:
    """The local filename before its counter and batch tags.

    ``flags`` holds the modifier switches (date, time, size); the parts are
    appended in that fixed order so files from one node sort together.
    """
    parts = [base]
    if flags.get("date"):
        parts.append(now.strftime("%Y-%m-%d"))
    if flags.get("time"):
        parts.append(now.strftime("%H-%M-%S"))
    if flags.get("size"):
        parts.append(f"{int(width)}x{int(height)}")
    return "_".join(parts)


def counter_pattern(stem: str) -> re.Pattern:
    """Matches ``stem_00042.ext`` and ``stem_00042_b003.ext`` for one stem."""
    return re.compile(
        rf"^{re.escape(stem)}_(\d{{{COUNTER_WIDTH},}})(?:_b\d{{{BATCH_WIDTH},}})?\.[A-Za-z0-9]+$"
    )


def next_free_counter(existing_names, stem: str) -> int:
    """One past the highest counter already used by ``stem`` in a folder."""
    pattern = counter_pattern(stem)
    highest = 0
    for name in existing_names:
        match = pattern.match(str(name))
        if match:
            highest = max(highest, int(match.group(1)))
    return highest + 1


def plan_local_names(
    stem: str, extension: str, count: int, *, counter: bool, batch: bool, next_counter: int = 1
) -> list[str]:
    """Filenames for a local-mode save of ``count`` images.

    Counter on: the next free number; a batch shares it and adds b001…
    when the batch tag is on, otherwise each frame takes the next number.
    Counter off: the stem alone (a single image reuses its path on purpose);
    a batch without the batch tag still numbers its frames, since frames
    cannot share one file.
    """
    if count <= 0:
        return []
    names = []
    for index in range(count):
        parts = [stem]
        if counter:
            number = next_counter if batch else next_counter + index
            parts.append(f"{number:0{COUNTER_WIDTH}}")
        if batch and count > 1:
            parts.append(f"b{index + 1:0{BATCH_WIDTH}}")
        elif not counter and count > 1:
            parts.append(f"{index + 1:0{max(3, len(str(count)))}}")
        names.append("_".join(parts) + f".{extension}")
    return names


def existing_action(exists: bool, policy: str) -> str:
    """'write' or 'skip'; the error policy raises so the run stops loudly."""
    if policy not in EXISTING_POLICIES:
        raise ValueError(f"Save Image: on_existing must be one of {EXISTING_POLICIES}.")
    if not exists:
        return "write"
    if policy == "overwrite":
        return "write"
    if policy == "skip":
        return "skip"
    raise ValueError("Save Image: the file already exists and on_existing is 'error'.")


def sidecar_path(image_path: Path) -> Path:
    """The caption .txt sharing the image's exact basename."""
    return image_path.with_suffix(".txt")


def frame_to_pil(frame: torch.Tensor) -> Image.Image:
    array = np.clip(frame.detach().cpu().float().numpy() * 255.0, 0, 255).astype(np.uint8)
    if array.ndim == 3 and array.shape[-1] == 1:
        array = array[..., 0]
    return Image.fromarray(array)


# A small copy of each picture, for the node's face. The saved file can be
# tens of megabytes; this one is a few hundred kilobytes, so the picture
# shows at once on a slow connection too. It lives in the temp folder, which
# ComfyUI empties when it starts.
PREVIEW_FOLDER = "ausboss_preview"
PREVIEW_EDGE = 2048


def write_light_previews(temp_root, frames) -> list[str]:
    """Write one small WebP per frame; returns each place below the temp folder.

    Never in the way of a save: if anything goes wrong the list is empty
    and the node shows the saved file itself, as it always did.
    """
    try:
        folder = Path(temp_root) / PREVIEW_FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        token = secrets.token_hex(8)
        places = []
        for index, frame in enumerate(frames):
            image = frame_to_pil(frame)
            image.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE), Image.Resampling.LANCZOS)
            name = f"{token}_{index:03d}.webp"
            image.save(folder / name, format="WEBP", quality=88, method=2)
            places.append(f"{PREVIEW_FOLDER}/{name}")
        return places
    except Exception:
        return []


def _png_info(metadata: dict | None):
    if not metadata:
        return None
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    for key, value in metadata.items():
        info.add_text(key, value)
    return info


# EXIF tags of core ComfyUI's WebP layout: the prompt in Model, then the
# workflow and any other key in Make, ImageDescription and on downwards.
EXIF_MODEL = 0x0110
EXIF_MAKE = 0x010F
EXIF_IFD = 0x8769
EXIF_USER_COMMENT = 0x9286


def exif_bytes(metadata: dict | None) -> bytes | None:
    """The workflow in EXIF, laid out exactly as core ComfyUI writes WebP:
    ``prompt:<json>`` in Model, then ``workflow:<json>`` (and any other key)
    in Make, ImageDescription and downwards. ComfyUI's canvas reads each
    entry back as ``key:value``, and civitai.com finds a ComfyUI picture by
    the ``prompt:`` in Model. A ``parameters`` entry (the Civitai line) goes
    in UserComment instead, where A1111-style readers look for it.

    Shared by Save Image's WebP and JPEG XL encoders and Save Video's
    animated WebP. Values arrive as the JSON text workflow_metadata made."""
    if not metadata:
        return None
    exif = Image.Exif()
    rest = dict(metadata)
    prompt = rest.pop("prompt", None)
    parameters = rest.pop("parameters", None)
    if prompt is not None:
        exif[EXIF_MODEL] = "prompt:" + prompt
    for tag, (key, value) in zip(range(EXIF_MAKE, 0, -1), rest.items()):
        exif[tag] = f"{key}:{value}"
    if parameters:
        exif.get_ifd(EXIF_IFD)[EXIF_USER_COMMENT] = b"UNICODE\0" + str(parameters).encode("utf-16-be")
    return exif.tobytes()


def encode_image(
    path: Path, frame: torch.Tensor, format_name: str, metadata: dict | None, quality: int = DEFAULT_QUALITY,
) -> None:
    """Write one frame; metadata=None saves clean. ``quality`` (1-100) is
    for the lossy formats and changes nothing in the others.

    The picture is written beside its place and moved in once it is whole, so
    a save that fails (a WebP over 16383 pixels, a full disk) leaves the file
    that was there as it was."""
    path = Path(path)
    if path.is_symlink():
        path = path.resolve()
    unfinished = path.with_name(f".{secrets.token_hex(8)}.part")
    try:
        _write_image(unfinished, frame, format_name, metadata, quality)
        _move_over(unfinished, path)
    finally:
        unfinished.unlink(missing_ok=True)


def _move_over(finished: Path, path: Path) -> None:
    if not path.exists():
        os.replace(finished, path)
        return
    if not os.access(path, os.W_OK):
        raise PermissionError(f"Save Image: '{path.name}' is write-protected.")
    if path.stat().st_nlink < 2:
        shutil.copymode(path, finished)
        try:
            os.replace(finished, path)
            return
        except PermissionError:
            # Windows will not swap a file another program is reading, but
            # lets it be written over.
            pass
    # Written over in place, which also keeps a file with a second name (a
    # hard link) one file. The old picture is set aside first: a disk too full
    # for that stops here, before anything is touched.
    before = path.with_name(f"{path.stem[:40]}.{secrets.token_hex(4)}.old{path.suffix}")
    try:
        before.touch(mode=0o600)
        shutil.copyfile(path, before)
        shutil.copymode(path, before)
    except OSError:
        before.unlink(missing_ok=True)
        raise
    try:
        shutil.copyfile(finished, path)
    except OSError:
        try:
            shutil.copyfile(before, path)
        except OSError as error:
            raise OSError(
                f"Save Image: '{path.name}' could not be written. The picture that was there is kept as '{before.name}'."
            ) from error
        before.unlink(missing_ok=True)
        raise
    before.unlink(missing_ok=True)


def _write_image(path: Path, frame: torch.Tensor, format_name: str, metadata: dict | None, quality: int) -> None:
    require_format(format_name)
    image = frame_to_pil(frame)
    if format_name == "png":
        image.save(path, format="PNG", pnginfo=_png_info(metadata), compress_level=4)
        return
    if format_name == "webp lossless":
        kwargs = {"format": "WEBP", "lossless": True, "quality": 100, "method": 4}
        exif = exif_bytes(metadata)
        if exif is not None:
            kwargs["exif"] = exif
        image.save(path, **kwargs)
        return
    if format_name in LOSSY_FORMATS:
        kwargs = {"quality": max(1, min(100, int(quality)))}
        if format_name == "webp lossy":
            kwargs.update(format="WEBP", lossless=False, method=4)
        else:
            # Full colour detail: the usual halved colour smears red text
            # and thin coloured lines.
            kwargs.update(format="AVIF", subsampling="4:4:4")
        exif = exif_bytes(metadata)
        if exif is not None:
            kwargs["exif"] = exif
        image.save(path, **kwargs)
        return
    if format_name == "jxl lossless":
        kwargs = {"format": "JXL", "lossless": True}
        exif = exif_bytes(metadata)
        if exif is not None:
            kwargs["exif"] = exif
        try:
            image.save(path, **kwargs)
        except TypeError:
            # A plugin build without exif passthrough: the pixels still save.
            kwargs.pop("exif", None)
            image.save(path, **kwargs)
        return
    raise ValueError(f"Save Image: unknown format '{format_name}'.")


__all__ = [
    "BATCH_WIDTH",
    "COUNTER_WIDTH",
    "DEFAULT_QUALITY",
    "EXISTING_POLICIES",
    "FORMAT_EXTENSIONS",
    "IMAGE_EXTENSIONS",
    "IMAGE_FORMATS",
    "IMAGE_SAVE_LOCK",
    "LOSSY_FORMATS",
    "OUTPUT_DIR_RULE",
    "PREVIEW_EDGE",
    "PREVIEW_FOLDER",
    "avif_available",
    "counter_pattern",
    "encode_image",
    "exif_bytes",
    "existing_action",
    "fill_name_tokens",
    "frame_to_pil",
    "jxl_available",
    "metadata_disabled",
    "name_stem",
    "next_free_counter",
    "plan_exact_names",
    "plan_local_names",
    "require_format",
    "require_output_path",
    "resolve_output_root",
    "sanitize_exact_name",
    "sidecar_path",
    "split_prefix",
    "strip_image_extension",
    "write_light_previews",
]
