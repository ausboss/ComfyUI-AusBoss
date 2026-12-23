"""Cast Canvas: which body outlines belong to which render.

The face draws the outlines over the last picture. They are kept here per
run, so a reopened workflow finds them again.
"""

from __future__ import annotations

from server import PromptServer

_kept: dict = {}  # {prompt id: {node id: {box key: points}}}
_LIMIT = 200


def _workflow_id(item):
    extra = (item[3].get("extra_pnginfo") or {}) if len(item) > 3 and isinstance(item[3], dict) else {}
    return (extra.get("workflow") or {}).get("id")


def _running():
    items = PromptServer.instance.prompt_queue.get_current_queue_volatile()[0]
    return items[0] if items else None


def remember(node_id, outlines):
    """Keeps what this run found for this node. Returns the run's workflow id, or None outside a run."""
    item = _running()
    if item is None:
        return None
    _kept.setdefault(item[1], {})[str(node_id)] = outlines
    while len(_kept) > _LIMIT:
        _kept.pop(next(iter(_kept)))
    return _workflow_id(item)


def send(node_id, outlines):
    """Shows the outlines in the browser that queued the run."""
    server = PromptServer.instance
    server.send_sync(
        "ausboss.cast_canvas.outlines",
        {"node": str(node_id), "outlines": outlines, "workflow": remember(node_id, outlines)},
        getattr(server, "client_id", None),
    )


def renders_of(workflow, limit=20):
    """A workflow's renders, newest first: the last picture of each node, and each canvas's outlines."""
    if not workflow:
        return []
    queue = PromptServer.instance.prompt_queue
    with queue.mutex:
        runs = [(entry["prompt"], entry.get("outputs") or {}) for entry in queue.history.values()]
        runs += [(item, {}) for item in queue.currently_running.values()]
    found = []
    for item, outputs in reversed(runs):
        if _workflow_id(item) != workflow:
            continue
        pictures = {}
        for node, out in outputs.items():
            images = out.get("images") if isinstance(out, dict) else None
            if images:
                last = images[-1]
                pictures[node] = {k: last.get(k) for k in ("filename", "subfolder", "type")}
        found.append({"prompt": item[1], "images": pictures, "outlines": _kept.get(item[1], {})})
        if len(found) == limit:
            break
    return found
