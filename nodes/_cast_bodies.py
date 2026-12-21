"""Cast Canvas: finding the people in an unfinished picture.

A few steps into a render the model already guesses the finished picture.
That guess becomes a small preview, the way ComfyUI draws its live previews
(no VAE needed), and a segmenter outlines each person in it. Each outline
goes to the person box it overlaps best, and from then on that person's
LoRAs follow the body instead of the box.

Two segmenters: YOLO (small, on the CPU, needs the optional `ultralytics`
package and a person model in models/ultralytics/segm) and SAM 3.1 (ComfyUI's
own support for it, on the graphics card, a checkpoint in models/checkpoints).
"""

from __future__ import annotations

import os

import numpy as np
import torch
import torch.nn.functional as F

import comfy.model_management
import comfy.sd
import folder_paths

from ._cast_layout import PERSON


class Body:
    """A person found in the preview: rect (left, top, right, bottom) as fractions, mask [h, w] of 0 and 1."""

    def __init__(self, rect, mask):
        self.rect, self.mask = rect, mask


# -- YOLO

_yolo = None


def _yolo_folders():
    """Where a person model can be: folders other packs registered for ultralytics, then
    models/ultralytics/segm (and bbox) under ComfyUI's models folder and under every models
    folder that extra_model_paths.yaml adds."""
    folders = []
    for key in ("ultralytics_segm", "ultralytics_bbox"):
        if key in folder_paths.folder_names_and_paths:
            folders += folder_paths.get_folder_paths(key)
    roots = [folder_paths.models_dir]
    for key in ("checkpoints", "loras"):
        roots += [os.path.dirname(os.path.normpath(p)) for p in folder_paths.get_folder_paths(key)]
    for root in dict.fromkeys(roots):
        folders += [os.path.join(root, "ultralytics", kind) for kind in ("segm", "bbox")]
    return list(dict.fromkeys(folders))


def yolo_file():
    """The best person-outline model, or None. Bigger beats smaller: x, l, m, s, n."""
    for folder in _yolo_folders():
        if not os.path.isdir(folder):
            continue
        names = [
            n for n in sorted(os.listdir(folder))
            if n.lower().startswith("person") and "seg" in n.lower() and n.lower().endswith(".pt")
        ]
        if names:
            def rank(name):
                low = name.lower()
                return next((i for i, size in enumerate("xlmsn") if size + "-seg" in low), 9)
            return os.path.join(folder, min(names, key=rank))
    return None


def yolo_ready():
    """True when YOLO can run: the package is installed and a person model is there."""
    if yolo_file() is None:
        return False
    try:
        import ultralytics  # noqa: F401
    except ImportError:
        return False
    return True


def find_with_yolo(picture):
    """People in a picture [h, w, rgb] of bytes."""
    global _yolo
    # ComfyUI samples in inference mode, and weights made there cannot be used
    # outside it; ultralytics flips modes by where it was first imported. Load and
    # run it in plain no-grad mode so both always match.
    # ultralytics sets CUBLAS_WORKSPACE_CONFIG for the whole process when it makes
    # a model. That changes how the graphics card multiplies for everything set up
    # afterwards: the Krea 2 and MOSS-Image text encoders then returned other
    # numbers, and NaN for long prompts, which made black pictures. Put it back.
    workspace = os.environ.get("CUBLAS_WORKSPACE_CONFIG")
    try:
        with torch.inference_mode(False), torch.no_grad():
            if _yolo is None:
                from ultralytics import YOLO as Detector
                _yolo = Detector(yolo_file())
            bgr = picture.numpy()[:, :, ::-1].copy()
            result = _yolo.predict(bgr, conf=0.25, classes=[0], retina_masks=True, verbose=False, device="cpu")[0]
    finally:
        if workspace is None:
            os.environ.pop("CUBLAS_WORKSPACE_CONFIG", None)
        else:
            os.environ["CUBLAS_WORKSPACE_CONFIG"] = workspace
    if result.masks is None:
        return []
    return [
        Body(tuple(float(v) for v in rect), mask.float().cpu())
        for rect, mask in zip(result.boxes.xyxyn, result.masks.data)
    ]


# -- SAM 3.1

def sam_file():
    """A SAM 3 checkpoint in models/checkpoints, 3.1 first; None when there is none."""
    names = [
        n for n in folder_paths.get_filename_list("checkpoints")
        if os.path.basename(n.replace("\\", "/")).lower().startswith("sam3")
    ]
    if not names:
        return None
    return folder_paths.get_full_path("checkpoints", min(names, key=lambda n: ("3.1" not in n, n)))


class SamFinder:
    """SAM 3.1, asked for "person". Made before the render, since reading the file takes a while."""

    _held = None  # (path, model, the encoded word)

    def __init__(self, path):
        if SamFinder._held is None or SamFinder._held[0] != path:
            model, clip, *_ = comfy.sd.load_checkpoint_guess_config(path, output_vae=False, output_clip=True)
            if model is None or clip is None:
                raise ValueError(
                    "{} is not a whole SAM 3.1 checkpoint: it needs its text encoder inside.".format(os.path.basename(path))
                )
            # ":16" lets it return up to 16 people
            SamFinder._held = (path, model, clip.encode_from_tokens_scheduled(clip.tokenize("person:16")))
        _, self.model, self.word = SamFinder._held

    def __call__(self, picture):
        from comfy_extras.nodes_sam3 import SAM3_Detect

        manager = comfy.model_management
        in_use = [m.model for m in manager.current_loaded_models if m.currently_used and m.model is not None]
        masks, found = SAM3_Detect.execute(
            self.model, picture[None].float() / 255, self.word, refine_iterations=1, individual_masks=True
        ).args
        # Making room for SAM can push the picture model off the card, and the
        # render needs it again right after this.
        again = [m for m in in_use if m is not self.model and not m.is_dynamic()]
        if again:
            manager.load_models_gpu(again)
        height, width = picture.shape[:2]
        return [
            Body((r["x"] / width, r["y"] / height, (r["x"] + r["width"]) / width, (r["y"] + r["height"]) / height),
                 mask.float().cpu())
            for r, mask in zip(found[0], masks)
        ]


# -- turning the model's guess into a picture

def preview(latent, latent_format):
    """Latent [b, c, rows, cols] to pictures [b, h, w, rgb] of bytes, about 1024 px on the long side."""
    latent = latent_format.process_out(latent).float().cpu()
    if latent.ndim == 5:  # video latents have a time axis; a picture is one frame
        latent = latent[:, :, 0]
    if latent_format.latent_rgb_factors_reshape is not None:
        latent = latent_format.latent_rgb_factors_reshape(latent)
    factors = torch.tensor(latent_format.latent_rgb_factors)
    rgb = torch.einsum("bchw,cr->brhw", latent, factors)
    rgb = rgb + torch.tensor(latent_format.latent_rgb_factors_bias)[None, :, None, None]
    grow = max(1, round(1024 / max(rgb.shape[-2:])))
    rgb = F.interpolate(stretch((rgb + 1) / 2), scale_factor=grow, mode="bicubic").clamp(0, 1)
    return (rgb * 255).byte().movedim(1, -1)


def stretch(pictures):
    """Fit values below black and above white back into the picture.

    Early guesses, Krea 2's above all, run far past both ends; clipped, dark
    clothes become one black patch where nobody can tell people apart.
    """
    flat = pictures.flatten(1)
    low = torch.quantile(flat, 0.01, dim=1).clamp(max=0)[:, None, None, None]
    high = torch.quantile(flat, 0.99, dim=1).clamp(min=1)[:, None, None, None]
    return (pictures - low) / (high - low)


# -- from outlines to weight maps

def tidy(mask):
    """Drop specks, fill pinholes. An arm cut off by someone in front is a separate piece, so big pieces stay."""
    from scipy import ndimage

    pieces, count = ndimage.label(mask.numpy() > 0.5)
    if count == 0:
        return mask
    sizes = np.bincount(pieces.ravel())
    sizes[0] = 0
    body = (sizes >= sizes.max() * 0.02)[pieces]
    holes, _ = ndimage.label(~body)
    small = np.bincount(holes.ravel()) < body.sum() * 0.005
    small[0] = False
    return torch.from_numpy(body | small[holes]).float()


def pair_up(found, boxes):
    """(person, box) pairs with the best total overlap; both are lists of (left, top, right, bottom) fractions."""
    from scipy.optimize import linear_sum_assignment

    if not found or not boxes:
        return []
    a, b = torch.tensor(found)[:, None], torch.tensor(boxes)[None]
    side = (torch.minimum(a[..., 2:], b[..., 2:]) - torch.maximum(a[..., :2], b[..., :2])).clamp(min=0)
    shared = side.prod(-1)
    union = (a[..., 2:] - a[..., :2]).prod(-1) + (b[..., 2:] - b[..., :2]).prod(-1) - shared
    overlap = shared / union
    people, places = linear_sum_assignment(-overlap.numpy())
    return [(int(p), int(q)) for p, q in zip(people, places) if overlap[p, q] > 0.2]


def widen(covers):
    """Grow each outline by one token for hair and loose clothes, but never onto another person."""
    out = {}
    for i, cover in covers.items():
        others = sum((c for j, c in covers.items() if j != i), torch.zeros_like(cover)).clamp(max=1)
        grown = F.max_pool2d(cover[None, None], 3, 1, 1)[0, 0]
        out[i] = torch.maximum(cover, grown * (1 - others))
    return out


def outline(mask, size=256):
    """The border of the biggest piece of a mask, as [x, y] points in fractions, going round once."""
    from scipy import ndimage

    scale = min(1, size / max(mask.shape))
    rows, cols = (max(1, round(n * scale)) for n in mask.shape)
    small = F.adaptive_avg_pool2d(mask[None, None], (rows, cols))[0, 0].numpy() > 0.5
    pieces, count = ndimage.label(small)
    if count == 0:
        return []
    biggest = ndimage.sum_labels(pieces > 0, pieces, range(1, count + 1)).argmax() + 1
    inside = {(int(y), int(x)) for y, x in zip(*(pieces == biggest).nonzero())}
    # every cell side with nothing beyond it, walked clockwise; chained they close into loops
    edges = {}
    for y, x in inside:
        for beyond, start, end in (
            ((y - 1, x), (x, y), (x + 1, y)),
            ((y, x + 1), (x + 1, y), (x + 1, y + 1)),
            ((y + 1, x), (x + 1, y + 1), (x, y + 1)),
            ((y, x - 1), (x, y + 1), (x, y)),
        ):
            if beyond not in inside:
                edges.setdefault(start, []).append(end)
    loops = []
    while edges:
        at, loop = next(iter(edges)), []
        while at in edges:
            loop.append(at)
            ends = edges[at]
            nxt = ends.pop()
            if not ends:
                del edges[at]
            at = nxt
        loops.append(loop)
    return [[round(x / cols, 4), round(y / rows, 4)] for x, y in max(loops, key=len)]


def look(latent, latent_format, cast, grid, finder):
    """For each picture of the batch: ({box: weight map [rows, cols]}, {box: outline points})."""
    people = [i for i, box in enumerate(cast.boxes) if box.kind == PERSON]
    seen = []
    for picture in preview(latent, latent_format):
        found = finder(picture)
        covers, lines = {}, {}
        for person, place in pair_up([b.rect for b in found], [cast.boxes[i].rect for i in people]):
            mask, box = tidy(found[person].mask), people[place]
            covers[box] = F.adaptive_avg_pool2d(mask[None, None], grid)[0, 0]
            points = outline(mask)
            lines[box] = points[::max(1, len(points) // 120)]
        seen.append((widen(covers), lines))
    return seen
