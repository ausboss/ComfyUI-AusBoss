"""LaMa inference for AusBoss nodes, from the TorchScript build of big-lama."""

from __future__ import annotations

import hashlib
import logging
import zipfile
from functools import lru_cache
from pathlib import Path

import torch
import torch.nn.functional as functional

from ._execution_helpers import comfy_torch_device, progress_bar, raise_if_interrupted
from ._mask_helpers import NO_MASK_PAINTED, is_unpainted_mask
from ._status_helpers import push_node_status

try:
    import folder_paths
except ImportError:  # Offline tests import this module without ComfyUI.
    folder_paths = None


MODEL_FOLDER = "lama"
MODEL_EXTENSIONS = {".pt", ".pth"}
DEFAULT_MODEL_NAME = "big-lama.pt"
# The two builds of big-lama.pt in common use: the release the help page links,
# and the one on Hugging Face (fashn-ai/LaMa). Nothing else is opened: the
# weights are read by their number, which is only known for these two.
KNOWN_MODEL_SHA256 = {
    "344c77bbcb158f17dd143070d1e789f38a66c04202311ae3a258ef66667a9ea9",
    "7ba7aa7ac37a4d41fdbbeba3a2af7ead18058552997e3a3cd1a3b2210c9e6b4c",
}
PREVIEW_MAX_SIZE = 512


def register_lama_model_folder() -> None:
    """Expose ComfyUI/models/lama without creating or downloading files."""
    if folder_paths is None:
        return
    model_directory = str(Path(folder_paths.models_dir, MODEL_FOLDER))
    existing = folder_paths.folder_names_and_paths.get(MODEL_FOLDER)
    if existing is None:
        folder_paths.folder_names_and_paths[MODEL_FOLDER] = (
            [model_directory],
            set(MODEL_EXTENSIONS),
        )
        return
    paths, extensions = existing
    if model_directory not in paths:
        paths.append(model_directory)
    extensions.update(MODEL_EXTENSIONS)


def list_lama_models() -> list[str]:
    register_lama_model_folder()
    if folder_paths is None:
        return [DEFAULT_MODEL_NAME]
    models = folder_paths.get_filename_list(MODEL_FOLDER)
    return models or [DEFAULT_MODEL_NAME]


def resolve_lama_model(model_name: str) -> Path:
    register_lama_model_folder()
    # Only a name from ComfyUI's lama model folder: a typed path is never opened.
    if folder_paths is not None:
        resolved = folder_paths.get_full_path(MODEL_FOLDER, model_name)
        if resolved:
            return Path(resolved).resolve()
    raise FileNotFoundError(
        f"LaMa model '{model_name}' was not found. Place the TorchScript "
        f"checkpoint at ComfyUI/models/lama/{DEFAULT_MODEL_NAME}, then refresh "
        "the node's model list."
    )


def _verify_known_model(path: Path) -> None:
    """Refuse any file but a known build of the model, whatever its name."""
    digest = hashlib.sha256()
    with path.open("rb") as checkpoint:
        for chunk in iter(lambda: checkpoint.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() not in KNOWN_MODEL_SHA256:
        logging.warning("[AusBoss] LaMa Inpaint refused %s, SHA-256 %s", path, digest.hexdigest())
        raise ValueError(
            f"LaMa Inpaint did not open '{path.name}' because it is not a known "
            f"{DEFAULT_MODEL_NAME}. The node only reads the two known copies of "
            "that file. The node's help page has the download link."
        )


# SHA-256 of the model's weight names, in the order both known files number them.
WEIGHT_ORDER = "f0c6f0e04f999a09d974ff4aacd1fe5cee70a08f7bc51b4850cceb05c79465b8"


def _fill_from_file(model, path: str, order: str):
    """Give the model its weights, read as plain numbers.

    A known file holds one block of numbers per weight, numbered in the model's
    own order. Only those blocks are read. The file's other parts, which say how
    to rebuild Python objects, are never opened.
    """
    weights = model.state_dict()
    if hashlib.sha256("\n".join(weights).encode()).hexdigest() != order:
        raise RuntimeError(
            "LaMa Inpaint does not know this ComfyUI's LaMa model. Update the "
            "AusBoss nodes; if that does not help, please report it."
        )
    with zipfile.ZipFile(path) as archive:
        for number, (name, weight) in enumerate(weights.items()):
            data = bytearray(archive.read(f"big-lama/data/{number}"))
            weights[name] = torch.frombuffer(data, dtype=weight.dtype).reshape(weight.shape)
    model.load_state_dict(weights)
    return model


@lru_cache(maxsize=2)
def load_lama_model(model_path: str):
    _verify_known_model(Path(model_path))
    # Cached on CPU so ComfyUI's VRAM stays free between runs; run_lama_inpaint
    # moves the module to the compute device only for the duration of a batch.
    from spandrel.architectures.LaMa import LaMa  # comes with ComfyUI

    return _fill_from_file(LaMa(in_nc=4, out_nc=3), model_path, WEIGHT_ORDER).eval()


def frame_tensor_to_pil(frame: torch.Tensor):
    """Convert one HWC float frame in [0, 1] to a PIL RGB image."""
    from PIL import Image

    if not isinstance(frame, torch.Tensor) or frame.ndim != 3 or frame.shape[-1] < 3:
        raise ValueError("frame_tensor_to_pil expected one HWC RGB frame.")
    array = (
        frame[..., :3].detach().clamp(0.0, 1.0).mul(255).round().to(torch.uint8).cpu().numpy()
    )
    return Image.fromarray(array, "RGB")


def _validate_images(images: torch.Tensor) -> None:
    if not isinstance(images, torch.Tensor) or images.ndim != 4:
        raise ValueError("LaMa Inpaint expected images in BHWC format.")
    if images.shape[0] < 1 or images.shape[-1] < 3:
        raise ValueError("LaMa Inpaint requires at least one RGB image.")
    if not torch.isfinite(images).all():
        raise ValueError("LaMa Inpaint received non-finite image values.")


def _normalized_masks(
    masks: torch.Tensor, image_count: int, height: int, width: int
) -> torch.Tensor:
    if isinstance(masks, torch.Tensor) and masks.ndim == 2:
        masks = masks.unsqueeze(0)
    if not isinstance(masks, torch.Tensor) or masks.ndim != 3:
        raise ValueError("LaMa Inpaint expected masks in BHW format.")
    if masks.shape[0] not in {1, image_count}:
        raise ValueError(
            "LaMa Inpaint needs one mask for the whole image batch or one mask "
            "per image."
        )
    if not torch.isfinite(masks).all():
        raise ValueError("LaMa Inpaint received non-finite mask values.")
    normalized = masks.float().clamp(0.0, 1.0)
    if tuple(normalized.shape[-2:]) != (height, width) and is_unpainted_mask(normalized):
        # Resized, core Load Image's 64x64 "nothing painted" stand-in would
        # inpaint nothing and hand the picture back as if it had worked.
        raise ValueError(NO_MASK_PAINTED)
    if tuple(normalized.shape[-2:]) != (height, width):
        normalized = functional.interpolate(
            normalized.unsqueeze(1),
            size=(height, width),
            mode="bilinear",
            align_corners=False,
        ).squeeze(1)
    if normalized.shape[0] == 1 and image_count > 1:
        normalized = normalized.expand(image_count, -1, -1)
    return normalized


def _first_tensor(model_output) -> torch.Tensor:
    if isinstance(model_output, torch.Tensor):
        return model_output
    if isinstance(model_output, (tuple, list)) and model_output:
        return _first_tensor(model_output[0])
    if isinstance(model_output, dict):
        for key in ("inpainted", "image", "output"):
            if key in model_output:
                return _first_tensor(model_output[key])
    raise RuntimeError("The selected LaMa model returned an unsupported output.")


def inpaint_with_model(
    images: torch.Tensor,
    masks: torch.Tensor,
    model,
    device: torch.device,
    node_id=None,
) -> torch.Tensor:
    """Run one frame at a time and preserve pixels where the mask is zero."""
    _validate_images(images)
    image_count, height, width, _channels = images.shape
    normalized_masks = _normalized_masks(masks, image_count, height, width)
    outputs: list[torch.Tensor] = []
    progress = progress_bar(image_count)
    preview_failed = False

    for index in range(image_count):
        raise_if_interrupted()
        source = images[index].float().clamp(0.0, 1.0)
        rgb = source[..., :3].permute(2, 0, 1).unsqueeze(0).to(device)
        soft_mask = normalized_masks[index].unsqueeze(0).unsqueeze(0).to(device)
        model_mask = (soft_mask > 0.0).to(dtype=rgb.dtype)

        pad_height = (-height) % 8
        pad_width = (-width) % 8
        if pad_height or pad_width:
            rgb = functional.pad(rgb, (0, pad_width, 0, pad_height), mode="replicate")
            model_mask = functional.pad(model_mask, (0, pad_width, 0, pad_height))

        with torch.inference_mode():
            generated = _first_tensor(model(rgb, model_mask)).float()
        if generated.ndim != 4 or generated.shape[0] != 1 or generated.shape[1] < 3:
            raise RuntimeError(
                "The selected LaMa model did not return a BCHW RGB image batch."
            )
        generated = torch.nan_to_num(
            generated[:, :3, :height, :width], nan=0.0, posinf=1.0, neginf=0.0
        )
        original_rgb = rgb[:, :3, :height, :width]
        blend_mask = soft_mask[:, :, :height, :width]
        blended = generated * blend_mask + original_rgb * (1.0 - blend_mask)
        output_rgb = blended.squeeze(0).permute(1, 2, 0).to(source.device)
        if source.shape[-1] > 3:
            output_rgb = torch.cat((output_rgb, source[..., 3:]), dim=-1)
        outputs.append(output_rgb.to(dtype=images.dtype).clamp(0.0, 1.0))
        if progress is not None:
            # Attach the finished frame so long video inpaints preview live on
            # the node face. Single images already preview via the output path,
            # and at most one preview is emitted per completed frame.
            preview = None
            if image_count > 1 and not preview_failed:
                try:
                    preview = ("JPEG", frame_tensor_to_pil(outputs[-1]), PREVIEW_MAX_SIZE)
                except Exception as exc:  # Preview loss must never fail the inpaint.
                    preview_failed = True
                    detail = str(exc).encode("ascii", "replace").decode("ascii")
                    print(f"[AusBoss] LaMa frame previews unavailable: {detail}")
            progress.update_absolute(index + 1, image_count, preview)
        # Same cadence as the progress bar, but on the node's own badge, so a
        # long video inpaint says which frame it is on without the sidebar.
        push_node_status(
            node_id, f"frame {index + 1}/{image_count}", (index + 1) / image_count
        )

    return torch.stack(outputs, dim=0)


def run_lama_inpaint(
    images: torch.Tensor, masks: torch.Tensor, model_name: str, node_id=None
) -> torch.Tensor:
    model_path = resolve_lama_model(model_name)
    device = comfy_torch_device()
    model = load_lama_model(str(model_path))
    model.to(device)
    try:
        return inpaint_with_model(images, masks, model, device, node_id)
    finally:
        if device.type != "cpu":
            model.to(torch.device("cpu"))


register_lama_model_folder()

__all__ = [
    "DEFAULT_MODEL_NAME",
    "frame_tensor_to_pil",
    "inpaint_with_model",
    "list_lama_models",
    "resolve_lama_model",
    "run_lama_inpaint",
]
