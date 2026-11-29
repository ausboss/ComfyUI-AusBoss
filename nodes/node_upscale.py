"""Upscale 🆎: one node for SeedVR2, Kandinsky SR and upscale models."""

from __future__ import annotations

import json
import math
import time
import uuid

import torch

from . import _upscale_methods as methods
from . import _upscale_classic, _upscale_seedvr2  # noqa: F401  (each wires its method in)
from ._preview_helpers import save_temp_preview, temp_prefix
from ._resize_helpers import resample_batch
from ._route_errors import safe_route_error
from ._upscale_classic import rgb
from ._upscale_store import STORE, input_key, result_key, to_u8

try:
    from . import _upscale_kandinsky  # noqa: F401
except ImportError:  # the Kandinsky method is optional until its file exists
    _upscale_kandinsky = None

PREVIEW_PIXELS = 2_000_000
NO_VAE = "none"
COLOR_FIXES = ["lab", "wavelet", "adain", "none"]
FILE_NOT_FOUND = "file not found"
OUT_OF_MEMORY = "ran out of memory on this card"
VAE_NOT_FOUND = "no VAE for it here"
NEEDS_VAE = "Upscale: {name} needs a VAE. Pick one in VAE, or put its VAE file in models/vae."
NO_UPSCALER = "(no upscaler installed)"


def _mm():
    try:
        import comfy.model_management as mm
    except ImportError:
        return None
    return mm


def _oom_types(mm) -> tuple:
    found = getattr(mm, "OOM_EXCEPTION", None) if mm else None
    if found is None or found is Exception:
        found = torch.cuda.OutOfMemoryError
    return (found, MemoryError)


def _vae_list() -> list[str]:
    try:
        names = methods._folders().get_filename_list("vae")
    except Exception:
        names = []
    return [NO_VAE] + [name for name in names if name != NO_VAE]


def _choices() -> list[str]:
    try:
        found = methods.list_choices()
    except Exception:
        found = []
    return found or [NO_UPSCALER]


def _settings(method: methods.Method, scale: float, values: dict) -> dict:
    """The settings one method takes, in the form its run function takes them."""
    settings = {name: values[name] for name in ("vae", "creativity", "seed", "color_fix") if name in method.uses}
    if "creativity" in settings:
        settings["creativity"] = int(settings["creativity"])
    if "seed" in settings:
        settings["seed"] = int(settings["seed"])
    return settings


def _tab_settings(method: methods.Method, scale: float, values: dict, picked: bool) -> dict | None:
    """A compared method's settings. The VAE row belongs to the picked
    upscaler, so another method keeps it only when it suits that method and
    otherwise takes its own usual VAE. None when it has no VAE here."""
    if picked or "vae" not in method.uses or methods.vae_matches(method, str(values.get("vae", ""))):
        return _settings(method, scale, values)
    own = methods.default_vae(method)
    if own is None:
        return None
    return _settings(method, scale, {**values, "vae": own})


def _shrunk(image: torch.Tensor, pixels: int) -> torch.Tensor:
    """The first picture of a batch, made smaller if it holds more than ``pixels``."""
    first = image[:1]
    height, width = int(first.shape[1]), int(first.shape[2])
    if height * width <= pixels:
        return first
    factor = math.sqrt(pixels / (height * width))
    return resample_batch(first, max(1, int(width * factor)), max(1, int(height * factor)), "bilinear")


def _compare_list(text) -> list[str]:
    try:
        listed = json.loads(text) if isinstance(text, str) and text.strip() else []
    except ValueError:
        listed = []
    return [item for item in listed if isinstance(item, str)] if isinstance(listed, list) else []


class AusBossUpscale:
    CATEGORY = "🆎 AusBoss/Image"
    DESCRIPTION = (
        "Enlarges a picture with the upscaler you pick: SeedVR2, Kandinsky SR, or an upscale model "
        "such as 4x-UltraSharp. Open Compare on the node to try several on the same picture and "
        "look at each one against the original. The tab you leave picked is what the node puts out. "
        "With Compare closed, only the picked upscaler runs and nothing extra is saved."
    )
    SEARCH_ALIASES = ["upscale", "upscaler", "super resolution", "seedvr2", "kandinsky sr", "enlarge", "compare upscalers", "ausboss"]
    RETURN_TYPES = ("IMAGE", "IMAGE")
    RETURN_NAMES = ("image", "compare_images")
    OUTPUT_TOOLTIPS = (
        "The picture, enlarged by the picked upscaler.",
        "Every compared result as one batch, in tab order. With Compare closed, the same picture as image.",
    )
    FUNCTION = "upscale"

    def __init__(self):
        self._prefix = temp_prefix("upscale")

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": ("IMAGE", {"tooltip": "The picture (or batch) to enlarge."}),
                "upscaler": (_choices(), {"tooltip": "Which upscaler enlarges the picture. Each entry is an upscaler and its model file."}),
                "scale": ("FLOAT", {"default": 2.0, "min": 1.0, "max": 4.0, "step": 0.5,
                                    "tooltip": "How many times larger the result is on each side. 1 cleans up at the same size."}),
                "vae": (_vae_list(), {"tooltip": "The VAE the picked upscaler needs. Upscale models need none."}),
                "creativity": ("INT", {"default": 4, "min": 0, "max": 8,
                                       "tooltip": "Kandinsky SR only. How much new detail it may add: 0 stays closest to the picture, 8 adds the most."}),
                "seed": ("INT", {"default": 0, "min": 0, "max": 0xFFFFFFFFFFFFFFFF, "control_after_generate": False, "tooltip": "SeedVR2 only. The same seed gives the same result."}),
                "color_fix": (COLOR_FIXES, {"default": "lab", "tooltip": "SeedVR2 only. How its colours are set back to your picture's. lab is the most faithful."}),
            },
            "optional": {
                "compare": ("BOOLEAN", {"default": False, "tooltip": "Run every ticked upscaler and show them side by side. Off, only the picked one runs."}),
                "compare_with": ("STRING", {"default": "", "tooltip": "The ticked upscalers, saved as a list. The Compare section fills this in."}),
            },
            "hidden": {"unique_id": "UNIQUE_ID"},
        }

    # ------------------------------------------------------------ running

    def _run_one(self, method: methods.Method, filename: str, image: torch.Tensor, height: int, width: int,
                 settings: dict) -> torch.Tensor:
        if method.run is None:
            raise RuntimeError(f"Upscale: {method.prefix} is not available in this version.")
        pictures = [method.run(rgb(image[i:i + 1]), filename, height, width, **settings) for i in range(image.shape[0])]
        return torch.cat([rgb(picture) for picture in pictures], dim=0)

    @staticmethod
    def _installed(choice: str):
        """The method and file of one entry, or None when it is not here."""
        try:
            method, filename = methods.parse_choice(choice)
        except ValueError:
            return None
        if filename not in method.files():
            return None
        return method, filename

    def upscale(self, image, upscaler, scale, vae, creativity, seed, color_fix, compare=False, compare_with="",
                unique_id=None):
        if not isinstance(image, torch.Tensor) or image.ndim != 4:
            raise ValueError("Upscale expected a BHWC IMAGE batch.")
        image = rgb(image)
        in_h, in_w = int(image.shape[1]), int(image.shape[2])
        methods.check_size(in_h, in_w, float(scale))
        height, width = methods.plan_size(in_h, in_w, float(scale))
        values = {"vae": vae, "creativity": creativity, "seed": seed, "color_fix": color_fix}
        mm = _mm()
        node_id = str(unique_id or id(self))

        picked = self._installed(upscaler)
        if picked is None:
            raise ValueError(
                f"Upscale: the upscaler {upscaler!r} is not installed here. Pick another one, "
                "or put its model file in ComfyUI's models folder."
            )

        method, _ = picked
        if "vae" in method.uses and (not vae or vae == "none"):
            raise ValueError(NEEDS_VAE.format(name=method.prefix))

        if not compare:
            STORE.clear(node_id)
            if mm:
                mm.throw_exception_if_processing_interrupted()
            method, filename = picked
            result = self._run_one(method, filename, image, height, width, _settings(method, scale, values))
            return {"result": (result, result)}

        return self._compare(image, upscaler, _compare_list(compare_with), float(scale), values, height, width, node_id, mm)

    def _compare(self, image, upscaler, listed, scale, values, height, width, node_id, mm):
        tabs = [upscaler] + [choice for choice in listed if choice != upscaler]
        tabs = list(dict.fromkeys(tabs))
        picture = input_key(image)
        keys, tab_settings = {}, {}
        for choice in tabs:
            found = self._installed(choice)
            if found:
                settings = _tab_settings(found[0], scale, values, choice == upscaler)
                tab_settings[choice] = settings
                if settings is not None:
                    keys[choice] = result_key(picture, choice, {"scale": scale, **settings})
        run_id = uuid.uuid4().hex
        plain = to_u8(resample_batch(image[:1], width, height, "bicubic").clamp(0, 1))
        STORE.begin_run(node_id, run_id, plain, keep=set(keys.values()))

        shown, results, tab_keys = [], [], []
        oom = _oom_types(mm)
        picked_result = None
        for choice in tabs:
            entry = {"choice": choice, "seconds": None, "width": width, "height": height, "preview": None, "skipped": None}
            found = self._installed(choice)
            if not found:
                entry["skipped"] = FILE_NOT_FOUND
                shown.append(entry)
                tab_keys.append(None)
                continue
            method, filename = found
            if tab_settings[choice] is None:
                entry["skipped"] = VAE_NOT_FOUND
                shown.append(entry)
                tab_keys.append(None)
                continue
            key = keys[choice]
            held = STORE.get(node_id, key)
            if held is None:
                if mm:
                    mm.throw_exception_if_processing_interrupted()
                started = time.perf_counter()
                try:
                    result = self._run_one(method, filename, image, height, width, tab_settings[choice])
                except oom:
                    if choice == upscaler:
                        raise
                    entry["skipped"] = OUT_OF_MEMORY
                    shown.append(entry)
                    tab_keys.append(None)
                    self._unload(mm)
                    continue
                seconds = time.perf_counter() - started
                STORE.put(node_id, key, to_u8(result), seconds)
                self._unload(mm)
            else:
                result = held["result"].float() / 255.0
                seconds = held["seconds"]
            entry["seconds"] = round(seconds, 1)
            entry["preview"] = save_temp_preview(_shrunk(result, PREVIEW_PIXELS), self._prefix, "Upscale")
            if choice == upscaler:
                picked_result = result
            results.append(result)
            shown.append(entry)
            tab_keys.append(key)

        STORE.set_tabs(node_id, tab_keys)
        payload = {
            "run": run_id,
            "picked": upscaler,
            "input": save_temp_preview(_shrunk(image, PREVIEW_PIXELS), self._prefix, "Upscale"),
            "tabs": shown,
        }
        return {"ui": {"upscale_compare": [payload]}, "result": (picked_result, torch.cat(results, dim=0))}

    @staticmethod
    def _unload(mm) -> None:
        _upscale_seedvr2.release()
        if _upscale_kandinsky is not None and hasattr(_upscale_kandinsky, "release"):
            _upscale_kandinsky.release()
        if mm:
            mm.unload_all_models()
            mm.soft_empty_cache()


NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_Upscale": AusBossUpscale}
NODE_DISPLAY_NAME_MAPPINGS = {"AUSBOSS_NODES_Upscale": "Upscale 🆎"}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]


def _register_routes() -> None:
    """One question from the Compare section: a small patch of a held result.

    The patch is cut from pixels this node made and holds in memory; nothing
    in the request names a file."""
    try:
        from aiohttp import web
        from server import PromptServer
    except Exception:
        return
    if getattr(PromptServer.instance, "_ausboss_upscale_routes", False):
        return
    PromptServer.instance._ausboss_upscale_routes = True

    @PromptServer.instance.routes.get("/ausboss/upscale/patch")
    async def patch(request):
        query = request.rel_url.query
        try:
            png = STORE.cut_patch(query.get("run", ""), query.get("tab", ""), query.get("which", ""),
                                  query.get("x", ""), query.get("y", ""), query.get("w", ""), query.get("h", ""))
        except KeyError as error:
            return web.json_response({"error": safe_route_error(error, "This comparison is no longer held.")}, status=404)
        except ValueError as error:
            return web.json_response({"error": safe_route_error(error, "That patch cannot be cut.")}, status=400)
        return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "no-store"})


_register_routes()
