"""LoRA Loader 🆎."""

from __future__ import annotations

from ._curve_helpers import as_schedule
from ._execution_helpers import ignore_extra_inputs
from ._lora_helpers import (
    MISSING_MODES,
    apply_linked_curves,
    apply_linked_strengths,
    apply_lora_stack,
    is_row_curve_input,
    is_row_strength_input,
    row_inputs_being_checked,
    collect_trigger_words,
    missing_lora_rows,
    parse_lora_stack,
    register_lora_routes,
    stack_fingerprint,
    unreadable_lora_message,
    unreadable_lora_rows,
)


class _OptionalWithRowStrengths(dict):
    """The node's optional inputs, plus strength_<row id> and curve_<row id> for any row.

    ComfyUI passes a node only the inputs it declares. A row's own inputs
    exist only while something is linked to that row, so their names are not
    known ahead: this dict answers for any such name. While ComfyUI checks a
    prompt it also lists that prompt's own (``note_row_inputs``), so the nodes
    wired to a row are checked like any other.
    """

    def __init__(self, inputs):
        super().__init__(inputs)
        for name in row_inputs_being_checked():
            self[name] = self[name]

    def __contains__(self, key):
        return super().__contains__(key) or is_row_strength_input(key) or is_row_curve_input(key)

    def __getitem__(self, key):
        if not super().__contains__(key) and is_row_curve_input(key):
            return ("FLOATS,CURVE", {
                "tooltip": "A strength curve for one row. It takes the place of the loader's curve for that row.",
            })
        if not super().__contains__(key) and is_row_strength_input(key):
            return ("FLOAT,INT", {
                "forceInput": True,
                "tooltip": "A linked strength for one row. The CLIP strength keeps its ratio.",
            })
        return super().__getitem__(key)

    def get(self, key, default=None):
        return self[key] if key in self else default


class AusBossLoraLoader:
    CATEGORY = "🆎 AusBoss/Loaders"
    DESCRIPTION = (
        "Applies a stack of LoRAs to a model and CLIP from one compact node. "
        "Each row has an enable toggle, a searchable LoRA picker, "
        "drag-to-scrub model/CLIP strengths, and a center-zero strength bar "
        "behind its name; trigger words from all enabled rows are joined "
        "into one string output. The bar's ▤ button saves and applies named "
        "templates of the whole stack, and a gear-menu action absorbs every "
        "LoRA loader wired into the model chain - upstream and downstream - "
        "into this stack and bypasses the originals. Moved LoRA files "
        "resolve by name at run time; a genuinely missing one fails validation "
        "before anything is sampled and the error names the file - turn the "
        "gear menu's Stop on missing LoRA switch off to warn and skip it instead."
    )
    SEARCH_ALIASES = [
        "lora", "lora stack", "lora loader", "trigger words",
        "strength bars", "import loras", "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": ("MODEL", {"tooltip": "The diffusion model the LoRA stack patches."}),
                "loras": (
                    "STRING",
                    {
                        "default": "[]",
                        "multiline": True,
                        "tooltip": (
                            "Serialized LoRA stack managed by the node's row "
                            "editor; edit the rows, not this value."
                        ),
                    },
                ),
            },
            "optional": _OptionalWithRowStrengths({
                "clip": ("CLIP", {"tooltip": "Optional CLIP to patch; without it, CLIP strengths are ignored."}),
                "trigger_separator": (
                    "STRING",
                    {
                        "default": ", ",
                        "tooltip": (
                            "Joins the enabled rows' trigger words into the "
                            "triggers output. Set from the node's gear "
                            "menu; hidden on the canvas."
                        ),
                    },
                ),
                "on_missing": (
                    list(MISSING_MODES),
                    {
                        "default": "error",
                        "tooltip": (
                            "What happens when an enabled row's file cannot be "
                            "found. error (the default) fails validation before "
                            "sampling and names the file, so an unattended or "
                            "scripted run never renders without a LoRA it asked "
                            "for; skip warns once in the console and applies the "
                            "rest of the stack. Set from the node's gear menu "
                            "(Stop on missing LoRA); hidden on the canvas."
                        ),
                    },
                ),
                # Appended last: saved workflows keep links by slot.
                "curve": (
                    "FLOATS,CURVE",
                    {
                        "tooltip": (
                            "A strength curve, from ComfyUI's Curve Editor or Strength "
                            "Curve 🆎. Rows marked to follow it change strength step by step: the row's strength "
                            "times the curve. To give one row a curve of its own, "
                            "drop the wire on that row."
                        ),
                    },
                ),
            }),
        }

    RETURN_TYPES = ("MODEL", "CLIP", "STRING")
    # "triggers", not "trigger_words": output links ride slot indices, so the
    # label is free to be short - and the narrow name is what leaves room for
    # the control cluster floating in the slot band on the frontend.
    RETURN_NAMES = ("model", "clip", "triggers")
    OUTPUT_TOOLTIPS = (
        "The model with every enabled LoRA applied in row order.",
        "The CLIP with every enabled LoRA applied in row order.",
        "Enabled rows' trigger words, deduplicated and joined with "
        "trigger_separator (set in the gear menu). A row skipped for a "
        "missing file adds none.",
    )
    FUNCTION = "load_loras"

    def load_loras(self, model, loras: str, clip=None, trigger_separator=", ", on_missing="error",
                   curve=None, **linked):
        rows = apply_linked_curves(apply_linked_strengths(parse_lora_stack(loras), linked), linked)
        schedule = as_schedule(curve)
        if schedule is not None and not any(
            row["curve"] and row["enabled"] and row.get("own_curve") is None and not row.get("points")
            for row in rows
        ):
            print("[AusBoss] LoRA Loader: a strength curve is wired, but no enabled row follows it. "
                  "Click a row's curve mark to make it follow.")
        missing: list[dict] = []
        model, clip = apply_lora_stack(model, clip, rows, on_missing=on_missing, missing=missing,
                                       curve=schedule)
        # A row skipped for a missing file loaded nothing, so its words stay
        # out of the prompt. A row parked at strength 0 keeps them on purpose
        # (see the node docs): comparing with and without it changes only
        # the weights.
        worded = [row for row in rows if not any(row is gone for gone in missing)]
        return model, clip, collect_trigger_words(worded, str(trigger_separator))

    @classmethod
    @ignore_extra_inputs
    def VALIDATE_INPUTS(cls, loras, on_missing="error"):
        # Structural validation always. A row whose FILE is gone blocks the
        # queue unless the node was switched to 'skip': apply_lora_stack
        # resolves moved files by basename either way, so only a genuinely
        # missing file gets this far. Old graphs saved without the input get
        # the default, which is strict. Only the two inputs read here are
        # named: ComfyUI keeps checking the rest, and files a failure once
        # per named input. The LoRA names live inside the loras text, so no
        # list check ever applied to them.
        try:
            rows = parse_lora_stack(loras)
        except ValueError as exc:
            return f"LoRA Loader: {exc}"
        # A file that is plainly not a LoRA stops the run in both modes: it
        # would fail at load either way, after the models were loaded.
        unreadable = unreadable_lora_rows(rows)
        if unreadable:
            return " ".join(unreadable_lora_message(name, reason) for name, reason in unreadable)
        if on_missing != "skip":
            missing = missing_lora_rows(rows)
            if missing:
                detail = "; ".join(f"'{name}' - {reason}" for name, reason in missing)
                return (
                    f"LoRA Loader: missing LoRA file, so the run stopped before sampling: {detail} "
                    "Stop on missing LoRA is on (the default). Fix or remove the row, or turn "
                    "'Stop on missing LoRA' off in the node's settings menu (the gear icon on "
                    "the node) to warn and skip instead; in API graphs that is on_missing: skip."
                )
        return True

    @classmethod
    def IS_CHANGED(cls, loras, **_values):
        try:
            return stack_fingerprint(parse_lora_stack(loras))
        except ValueError:
            return loras


NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_LoraLoader": AusBossLoraLoader}
NODE_DISPLAY_NAME_MAPPINGS = {"AUSBOSS_NODES_LoraLoader": "LoRA Loader 🆎"}

register_lora_routes()

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
