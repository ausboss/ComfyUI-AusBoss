"""Workflow Bookmark 🆎 — mark spots in a workflow and jump to them with a key.

Drop a bookmark card beside any part of a workflow, pick a shortcut key (like
1, 2, 3 or Numpad 1, 2, 3) and either a zoom level or Fit group. Pressing that
key glides the canvas straight to that spot, scoped strictly to the workflow
tab you are looking at. Pressing the same key again returns you to where you
were before the jump.

Registered here with a literal mapping key so ComfyUI-Manager and the Comfy
Registry recognize the node from saved workflows and it carries the AusBoss
badge instead of a frontend_only pill. The frontend marks it virtual so it
never enters a prompt; with no inputs, no outputs, and OUTPUT_NODE unset it is
also harmless if named in an API prompt.
"""

from __future__ import annotations


class AusBossWorkflowBookmark:
    CATEGORY = "🆎 AusBoss/Utility"
    DESCRIPTION = (
        "Mark a spot in a workflow and jump to it with a shortcut key. "
        "Place one beside any section, click the keycap to bind a key "
        "(including number pad keys or combos), and pick either a zoom "
        "level or Group to fit the whole group on screen. Press the same "
        "key again to bounce back to where you were. Stays inside the open "
        "workflow tab and never runs."
    )
    SEARCH_ALIASES = [
        "bookmark",
        "bookmarks",
        "workflow bookmark",
        "jump",
        "navigate",
        "shortcut",
        "hotkey",
        "view",
        "camera",
        "pin",
        "waypoint",
        "go to",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}}

    RETURN_TYPES = ()
    OUTPUT_TOOLTIPS = ()
    FUNCTION = "noop"

    def noop(self):
        # Never reached: the frontend keeps the node out of the prompt, and
        # with no outputs nothing can depend on it.
        return ()


NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_WorkflowBookmark": AusBossWorkflowBookmark}
NODE_DISPLAY_NAME_MAPPINGS = {
    "AUSBOSS_NODES_WorkflowBookmark": "Workflow Bookmark 🆎"
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
