"""Upscale 🆎: one node for SeedVR2, Kandinsky SR and upscale models."""

from __future__ import annotations

import json
import math
import time
import uuid

import torch

from . import _upscale_methods as methods
from . import _upscale_classic, _upscale_seedvr2  # noqa: F401  (each wires its method in)
from ._execution_helpers import ignore_extra_inputs
from ._preview_helpers import save_temp_preview, temp_prefix
from ._resize_helpers import resample_batch
from ._route_errors import safe_route_error
from ._upscale_classic import rgb
from ._upscale_store import STORE, from_u8, input_key, result_key, to_u8

try:
    from . import _upscale_kandinsky  # noqa: F401
except ImportError:  # the Kandinsky method is optional until its file exists
    _upscale_kandinsky = None

PREVIEW_PIXELS = 2_000_000
# All compared results of one run together, in megapixels (pictures x tabs).
COMPARE_LIMIT_MP = 256
NO_VAE = "none"
COLOR_FIXES = ["lab", "wavelet", "adain", "none"]
FILE_NOT_FOUND = "file not found"
OUT_OF_MEMORY = "ran out of memory on this card"
VAE_NOT_FOUND = "no VAE for it here"
WRONG_VAE = "its VAE does not suit it"
NEEDS_VAE = "Upscale: {name} needs a VAE. Pick one in VAE, or put its VAE file in models/vae."
NO_UPSCALER = "(no upscaler installed)"
NOT_INSTALLED = ("Upscale: the upscaler {choice!r} is not installed here. Pick another one, "
                 "or put its model file in ComfyUI's models folder.")
VAE_MISSING = "Upscale: the VAE {vae!r} is not in models/vae here. Pick another one in VAE."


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


def _is_oom(error: BaseException, mm) -> bool:
    """Out of memory, by ComfyUI's own test where it has one, also when ComfyUI
    wraps it in another error (SeedVR2's colour fix raises a RuntimeError from
    the OOM of its last try). The words of a message are never read: a file
    name could hold them."""
    check = getattr(mm, "is_oom", None) if mm else None
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, _oom_types(mm)) or (callable(check) and check(error)):
            return True
        error = error.__cause__ or error.__context__
    return False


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
    settings = {name: values[name] for name in ("vae", "creativity", "seed", "color_fix", "video") if name in method.uses}
    if "video" in settings:
        settings["video"] = bool(settings["video"])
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


def _scope(unique_id, extra_pnginfo, fallback) -> str:
    """Which node's comparison this is: the workflow's id and the node's, so
    the same node number in two open workflows stays apart."""
    workflow = ""
    if isinstance(extra_pnginfo, dict) and isinstance(extra_pnginfo.get("workflow"), dict):
        workflow = str(extra_pnginfo["workflow"].get("id") or "")
    return f"{workflow}:{unique_id if unique_id is not None else fallback}"


def _tab_order(upscaler: str, listed: list[str], same=None) -> list[str]:
    """The tabs as they are ticked; the picked upscaler leads when it is not ticked.
    ``same(choice)`` names the file an entry runs: two entries for one file
    (a file name and its subfolder copy) make one tab, under the picked name
    when it is one of them."""
    if same is not None:
        picked = same(upscaler)
        listed = [upscaler if picked is not None and same(choice) == picked else choice for choice in listed]
        firsts: dict = {}
        for choice in listed:
            firsts.setdefault(same(choice) or ("missing", choice), choice)
        listed = [choice for choice in listed if firsts[same(choice) or ("missing", choice)] == choice]
    tabs = list(dict.fromkeys(listed))
    return tabs if upscaler in tabs else [upscaler] + tabs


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
                "video": ("BOOLEAN", {"default": False, "tooltip": "SeedVR2 only. On when the pictures are a video's frames: SeedVR2 works on them together, so the detail holds still from frame to frame. Off for separate pictures."}),
            },
            "hidden": {"unique_id": "UNIQUE_ID", "extra_pnginfo": "EXTRA_PNGINFO"},
        }

    @classmethod
    @ignore_extra_inputs
    def VALIDATE_INPUTS(cls, upscaler, vae):
        """The prompt check for these two lists. A VAE only has to be here when
        the picked upscaler reads one, so a hidden leftover never blocks a run."""
        if upscaler is None:
            return True
        found = cls._installed(upscaler)
        if found is None:
            return NOT_INSTALLED.format(choice=upscaler)
        if "vae" not in found[0].uses or vae is None:
            return True
        if not vae or vae == NO_VAE:
            return NEEDS_VAE.format(name=found[0].prefix)
        if vae not in _vae_list():
            return VAE_MISSING.format(vae=vae)
        return True

    # ------------------------------------------------------------ running

    def _run_one(self, method: methods.Method, filename: str, image: torch.Tensor, height: int, width: int,
                 settings: dict) -> torch.Tensor:
        if method.run is None:
            raise RuntimeError(f"Upscale: {method.prefix} is not available in this version.")
        if settings.get("video"):
            return rgb(method.run(rgb(image), filename, height, width, **settings))
        # A clip goes one frame at a time into a batch made once, so its
        # frames are never held twice (a list, then its joined copy).
        # An upscaler with a progress bar of its own is told which frame this is.
        place = (lambda i: {"clip": (i, image.shape[0])}) if "clip" in method.uses else (lambda i: {})
        out = None
        for i in range(image.shape[0]):
            picture = rgb(method.run(rgb(image[i:i + 1]), filename, height, width, **settings, **place(i)))
            if out is None:
                if image.shape[0] == 1:
                    return picture
                out = torch.empty((image.shape[0], *picture.shape[1:]), dtype=picture.dtype, device=picture.device)
            out[i] = picture[0]
        return out

    @classmethod
    def _runs_file(cls, choice: str):
        """The method and file an entry runs, or None when it is not here."""
        found = cls._installed(choice)
        return (found[0].key, found[1]) if found else None

    @staticmethod
    def _installed(choice: str):
        """The method and file of one entry, or None when it is not here."""
        try:
            method, filename = methods.parse_choice(choice)
        except ValueError:
            return None
        files = method.files()
        if filename in files:
            return method, filename
        # Saved by its file name (as a download names it): the one copy in a subfolder.
        base = filename.replace("\\", "/").rsplit("/", 1)[-1]
        copies = [name for name in files if name.replace("\\", "/").rsplit("/", 1)[-1] == base]
        if len(copies) == 1:
            return method, copies[0]
        # The Kandinsky files are one model, full or compressed: run the one that is here.
        return (method, files[0]) if method.key == "kandinsky" and files else None

    def upscale(self, image, upscaler, scale, vae, creativity, seed, color_fix, compare=False, compare_with="",
                video=False, unique_id=None, extra_pnginfo=None):
        if not isinstance(image, torch.Tensor) or image.ndim != 4:
            raise ValueError("Upscale expected a BHWC IMAGE batch.")
        image = rgb(image)
        in_h, in_w = int(image.shape[1]), int(image.shape[2])
        methods.check_size(in_h, in_w, float(scale))
        height, width = methods.plan_size(in_h, in_w, float(scale))
        values = {"vae": vae, "creativity": creativity, "seed": seed, "color_fix": color_fix, "video": video}
        mm = _mm()
        scope = _scope(unique_id, extra_pnginfo, id(self))

        picked = self._installed(upscaler)
        if picked is None:
            raise ValueError(NOT_INSTALLED.format(choice=upscaler))
        method, _ = picked
        if "vae" in method.uses and (not vae or vae == NO_VAE):
            raise ValueError(NEEDS_VAE.format(name=method.prefix))

        if not compare:
            STORE.clear(scope)
            if mm:
                mm.throw_exception_if_processing_interrupted()
            method, filename = picked
            result = self._run_one(method, filename, image, height, width, _settings(method, scale, values))
            return {"result": (result, result)}

        tabs = _tab_order(upscaler, _compare_list(compare_with), self._runs_file)
        running = sum(1 for choice in tabs if self._installed(choice))
        total_mp = running * image.shape[0] * height * width / 1e6
        if total_mp > COMPARE_LIMIT_MP:
            raise ValueError(
                f"Upscale: comparing {running} upscalers at this size makes {total_mp:.0f} MP of results; "
                f"the limit is {COMPARE_LIMIT_MP} MP. Tick fewer, or lower Scale."
            )
        return self._compare(image, upscaler, tabs, float(scale), values, height, width, scope, mm)

    def _compare(self, image, upscaler, tabs, scale, values, height, width, scope, mm):
        picture = input_key(image)
        found = {choice: self._installed(choice) for choice in tabs}
        settings, keys = {}, {}
        for choice, entry in found.items():
            if entry:
                settings[choice] = _tab_settings(entry[0], scale, values, choice == upscaler)
                if settings[choice] is not None:
                    keys[choice] = result_key(picture, choice, {"scale": scale, **settings[choice]})
        run = STORE.start(scope, uuid.uuid4().hex, to_u8(resample_batch(image[:1], width, height, "bicubic")))

        # The picked upscaler runs first; the tabs and the batch keep the ticked order.
        done: dict = {}
        try:
            self._run_tabs(image, upscaler, tabs, found, settings, keys, height, width, scope, run, done, mm)
        except BaseException:
            # A cancel or an error: let go of the model that was running. A
            # failure while letting go never hides the cancel or error itself.
            try:
                self._unload(mm)
            except Exception as cleanup:
                print(f"[AusBoss] Upscale: could not free memory after a stop: {cleanup}")
            raise
        return self._finish(image, upscaler, tabs, height, width, run, done)

    def _run_tabs(self, image, upscaler, tabs, found, settings, keys, height, width, scope, run, done, mm):
        for choice in sorted(tabs, key=lambda c: c != upscaler):
            if mm:
                mm.throw_exception_if_processing_interrupted()
            if not found[choice]:
                done[choice] = FILE_NOT_FOUND
                continue
            if settings[choice] is None:
                done[choice] = VAE_NOT_FOUND
                continue
            key = keys[choice]
            held = STORE.held(scope, key)
            if held is not None:
                run.put(key, held["result"], held["seconds"])
                done[choice] = key
                continue
            method, filename = found[choice]
            started = time.perf_counter()
            try:
                result = self._run_one(method, filename, image, height, width, settings[choice])
            except methods.WrongVae:
                # A compared upscaler with an unsuitable VAE is skipped; the picked one says why.
                if choice == upscaler:
                    raise
                self._unload(mm)
                done[choice] = WRONG_VAE
                continue
            except Exception as error:
                if choice == upscaler or not _is_oom(error, mm):
                    raise
                self._unload(mm)
                done[choice] = OUT_OF_MEMORY
                continue
            run.put(key, to_u8(result), time.perf_counter() - started)
            del result
            self._unload(mm)
            done[choice] = key

    def _finish(self, image, upscaler, tabs, height, width, run, done):
        shown, ready = [], []
        for choice in tabs:
            entry = {"choice": choice, "seconds": None, "width": width, "height": height, "preview": None, "skipped": None}
            key = done[choice]
            if key in run.results:
                held = run.results[key]
                entry["seconds"] = round(held["seconds"], 1)
                entry["preview"] = save_temp_preview(_shrunk(from_u8(held["result"][:1]), PREVIEW_PIXELS), self._prefix, "Upscale")
                ready.append((choice, held["result"]))
                run.tabs.append(key)
            else:
                entry["skipped"] = key
                run.tabs.append(None)
            shown.append(entry)

        # One float batch for the outputs; the picked picture is a part of it.
        count = image.shape[0]
        batch = torch.empty((len(ready) * count, height, width, 3), dtype=torch.float32)
        picked_result = None
        for at, (choice, pixels) in enumerate(ready):
            part = batch[at * count:(at + 1) * count]
            part.copy_(pixels)
            part.div_(255.0)
            if choice == upscaler:
                picked_result = part
        # Every file is written before the run replaces the last one held, so a
        # failed write leaves the comparison on screen working.
        payload = {
            "run": run.run_id,
            "picked": upscaler,
            "input": save_temp_preview(_shrunk(image, PREVIEW_PIXELS), self._prefix, "Upscale"),
            "tabs": shown,
        }
        STORE.publish(run)
        return {"ui": {"upscale_compare": [payload]}, "result": (picked_result, batch)}

    @staticmethod
    def _unload(mm) -> None:
        _upscale_seedvr2.release()
        _upscale_classic.release()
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
