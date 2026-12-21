"""ComfyUI-AusBoss entry point.

Every node lives in its own file under nodes/ and exports its own
NODE_CLASS_MAPPINGS / NODE_DISPLAY_NAME_MAPPINGS. This file merges them
and hands the result to ComfyUI. To register a new node, add its module
name to NODE_MODULES below — nothing else to wire up.

A module that fails to import is skipped with a console warning instead
of taking the whole pack down, so one broken node never hides the rest.
"""

import importlib
import os
import traceback

# One entry per file in nodes/, kept alphabetical. The order has no
# functional effect.
NODE_MODULES = [
    "node_align_image",
    "node_batch_utils",
    "node_callout",
    "node_cast_canvas",
    "node_cast_prompt_sets",
    "node_color_match",
    "node_compare",
    "node_cut_out",
    "node_edit_lock",
    "node_film_grain",
    "node_flashvsr_upscale",
    "node_frame_interpolate",
    "node_follow_crop",
    "node_follow_video_latent",
    "node_free_memory",
    "node_h3_prompt_writer",
    "node_h3_upscale_latent",
    "node_image_crop_rotate_pad",
    "node_image_folder",
    "node_image_resize",
    "node_image_size",
    "node_image_toolbox",
    "node_inpaint_crop_stitch",
    "node_keep_detail",
    "node_krea2_encode",
    "node_krea2_model_patch",
    "node_lama_inpaint",
    "node_layout_boxes",
    "node_literals",
    "node_load_image",
    "node_load_image_pad",
    "node_load_audio",
    "node_load_video",
    "node_lora_loader",
    "node_mask_by_name",
    "node_mask_by_touch",
    "node_math",
    "node_pause_shot",
    "node_photo_camera",
    "node_prompt_variations",
    "node_realign_to_source",
    "node_refine_mask",
    "node_resolution",
    "node_run_timer",
    "node_save_image",
    "node_save_video",
    "node_seed",
    "node_select_frame",
    "node_show_text",
    "node_step_preview",
    "node_strength_curve",
    "node_text_lines",
    "node_tiled_upscale",
    "node_upscale",
    "node_video_controlnet",
    "node_video_crop_rotate_pad",
    "node_video_crop_rotate_pad_clip",
    "node_video_pieces",
    "node_workflow_bookmark",
    "node_workflow_note",
    "node_workflow_switches",
]

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
_failed_modules = []

# Two copies of the pack (a Manager install beside a git clone) add every
# route twice and ComfyUI stops while starting. Only one copy loads.
_other_copy = None
try:
    from .nodes._single_copy import other_copy_that_loads

    _other_copy = other_copy_that_loads(os.path.dirname(__file__))
except Exception:
    traceback.print_exc()

for _module_name in NODE_MODULES:
    if _other_copy:
        break
    try:
        _module = importlib.import_module(f".nodes.{_module_name}", __name__)
        NODE_CLASS_MAPPINGS.update(getattr(_module, "NODE_CLASS_MAPPINGS", {}))
        NODE_DISPLAY_NAME_MAPPINGS.update(
            getattr(_module, "NODE_DISPLAY_NAME_MAPPINGS", {})
        )
    except Exception:
        _failed_modules.append(_module_name)
        traceback.print_exc()

# Folder ComfyUI serves to the browser; every .js file in it is loaded as a
# frontend extension. Shared modules use .mjs so they are import-only. A copy
# that steps aside serves only the script that warns about it in the browser,
# since the console line alone is easy to miss.
WEB_DIRECTORY = "./web_second_copy" if _other_copy else "./js"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]


def _read_version():
    """Version straight from pyproject.toml so it is never duplicated."""
    try:
        from .nodes._pyproject import read_project

        pyproject = os.path.join(os.path.dirname(__file__), "pyproject.toml")
        version = read_project(pyproject).get("version")
        return version if isinstance(version, str) and version.strip() else "unknown"
    except Exception:
        return "unknown"


def _print_banner():
    # ASCII only in here: ComfyUI on Windows often runs with a cp1252
    # console, and a UnicodeEncodeError at import time kills the whole pack.
    teal = "\033[38;2;0;180;170m"
    grey = "\033[0;37m"
    red = "\033[0;31m"
    reset = "\033[0m"
    bar = f"{teal}{'-' * 70}{reset}"

    print(bar)
    print(
        f"  {teal}AusBoss{reset} v{_read_version()}  |  "
        f"{len(NODE_CLASS_MAPPINGS)} nodes loaded"
    )
    if _failed_modules:
        print(f"  {red}Failed to load: {', '.join(_failed_modules)}{reset}")
    print(f"  {grey}https://github.com/ausboss/ComfyUI-AusBoss{reset}")
    print(bar)


def _print_second_copy():
    # ASCII only, as in the banner.
    red = "\033[0;31m"
    reset = "\033[0m"
    own = os.path.basename(os.path.dirname(os.path.realpath(__file__)))
    other = os.path.basename(_other_copy["folder"])
    print(f"{red}AusBoss: this pack is installed twice.{reset}")
    print(f"  Using:    custom_nodes/{other} (v{_other_copy['version']})")
    print(f"  Skipping: custom_nodes/{own} (v{_read_version()})")
    print("  Delete one of the two folders, then restart ComfyUI.")


if _other_copy:
    _print_second_copy()
    try:
        from .nodes._single_copy import register_second_copy_notice, second_copy_notice

        register_second_copy_notice(
            second_copy_notice(os.path.dirname(__file__), _read_version(), _other_copy)
        )
    except Exception:
        traceback.print_exc()
else:
    try:
        from .nodes._frontend_cache import register_frontend_cache_guard

        register_frontend_cache_guard()
    except Exception:
        traceback.print_exc()

    _print_banner()
