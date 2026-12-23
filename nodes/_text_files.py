"""Text files a node reads: .txt files picked from a list of ComfyUI's input folder, never a path as typed."""

from __future__ import annotations

import os

try:
    import folder_paths
except ImportError:  # offline tests
    folder_paths = None

NO_FILE = "none"


def text_files():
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


def picked(name):
    """True when `name` is a file choice rather than the empty one."""
    return isinstance(name, str) and name not in ("", NO_FILE)


def read_text_file(name, owner="This node"):
    """Reads a file picked from the list; anything that is not a .txt below the input folder is refused.

    The name is compared with the list first, so a whole path or a network share never touches the disk."""
    if str(name).replace("\\", "/") not in text_files():
        raise FileNotFoundError("{}: pick a .txt file from the list. '{}' is not one.".format(owner, name))
    root = os.path.realpath(folder_paths.get_input_directory())
    path = os.path.realpath(os.path.join(root, name))
    if os.path.commonpath([root, path]) != root or not os.path.isfile(path):
        raise FileNotFoundError("{}: pick a .txt file from the list. '{}' is not one.".format(owner, name))
    with open(path, "r", encoding="utf-8-sig") as handle:
        return handle.read()
