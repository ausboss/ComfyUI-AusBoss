"""Cast Prompt Sets 🆎: one text, many pictures, each with a scene and box captions."""

from __future__ import annotations

import hashlib
import os

try:
    import folder_paths
except ImportError:  # offline tests
    folder_paths = None

from ._prompt_sets_helpers import SET_PARTS, split_sets

NO_FILE = "none"
_EXAMPLE = (
    "Photo of two friends at a cafe table on a sunny terrace.\n---\n"
    "A man with short dark hair in a grey linen shirt, holding a coffee cup.\n---\n"
    "A woman with long auburn hair in a yellow dress, laughing.\n===\n"
    "Photo of two friends walking down a rainy street at night.\n---\n"
    "A man in a long black coat, carrying an umbrella.\n---\n"
    "A woman in a red raincoat, smiling at him."
)


def _text_files():
    """The .txt files in ComfyUI's input folder and its subfolders, as names below it."""
    if folder_paths is None:
        return []
    root = folder_paths.get_input_directory()
    found = []
    for folder, _dirs, files in os.walk(root):
        for name in files:
            if name.lower().endswith(".txt"):
                found.append(os.path.relpath(os.path.join(folder, name), root).replace("\\", "/"))
    return sorted(found)


def _read_file(name):
    """Reads a file picked from the list; anything that is not below the input folder is refused."""
    root = os.path.realpath(folder_paths.get_input_directory())
    path = os.path.realpath(os.path.join(root, name))
    if os.path.commonpath([root, path]) != root or not name.lower().endswith(".txt") or not os.path.isfile(path):
        raise FileNotFoundError("Cast Prompt Sets: pick a .txt file from the list. '{}' is not one.".format(name))
    with open(path, "r", encoding="utf-8-sig") as handle:
        return handle.read()


class AusBossCastPromptSets:
    CATEGORY = "🆎 AusBoss/Text"
    DESCRIPTION = (
        "Write many pictures in one text for Cast Canvas. A line of --- moves to the next part of the "
        "same picture: the scene, then box 1, 2 and 3. A line of === starts the next picture. Wire "
        "scene to the canvas's scene and box 1 to 3 to its caption inputs; one run makes them all."
    )
    SEARCH_ALIASES = [
        "prompt list", "prompt sets", "batch prompts", "multiple prompts", "captions", "cast", "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "text": ("STRING", {
                    "multiline": True,
                    "default": _EXAMPLE,
                    "tooltip": "A --- line between the parts of one picture, a === line between pictures.",
                }),
            },
            "optional": {
                "file": ([NO_FILE] + _text_files(), {
                    "default": NO_FILE,
                    "tooltip": "A .txt file from ComfyUI's input folder, in the same format. It replaces the text box.",
                }),
            },
        }

    RETURN_TYPES = ("STRING",) * SET_PARTS + ("INT", "INT")
    RETURN_NAMES = ("scene", "box_1", "box_2", "box_3", "number", "count")
    OUTPUT_IS_LIST = (True,) * SET_PARTS + (True, False)
    OUTPUT_TOOLTIPS = (
        "The scene of each picture. Wire it to Cast Canvas's scene.",
        "The caption of box 1. Empty keeps what is typed in box 1 on the canvas.",
        "The caption of box 2. Empty keeps what is typed in box 2 on the canvas.",
        "The caption of box 3. Empty keeps what is typed in box 3 on the canvas.",
        "Which picture this is, from 1. Wire it to Save Image's prompt number so each file keeps only its own prompt.",
        "How many pictures the text makes.",
    )
    FUNCTION = "split"

    @classmethod
    def IS_CHANGED(cls, text, file=NO_FILE):
        digest = hashlib.sha256(str(text).encode("utf-8"))
        if file and file != NO_FILE:
            try:
                digest.update(_read_file(file).encode("utf-8"))
            except (OSError, ValueError):
                digest.update(str(file).encode("utf-8"))
        return digest.hexdigest()

    def split(self, text, file=NO_FILE):
        source = _read_file(file) if file and file != NO_FILE else text
        sets = split_sets(source)
        if not sets:
            raise ValueError("Cast Prompt Sets has no pictures to make. Type at least one scene.")
        columns = [[s[part] for s in sets] for part in range(SET_PARTS)]
        return tuple(columns) + (list(range(1, len(sets) + 1)), len(sets))


NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_CastPromptSets": AusBossCastPromptSets}
NODE_DISPLAY_NAME_MAPPINGS = {"AUSBOSS_NODES_CastPromptSets": "Cast Prompt Sets 🆎"}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
