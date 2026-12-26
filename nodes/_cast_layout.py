"""Cast Canvas: the drawn boxes, as prompt text and as weight maps.

The prompt and the maps both start from the same whole-pixel box edges, so a
box the model reads and the area its LoRAs act on always match.

Plain Python and torch only: no ComfyUI import, so the tests run it alone.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

import torch

PERSON, THING, WORDS = "person", "object", "text"
KINDS = (PERSON, THING, WORDS)
# What MOSS-Image calls each kind in its layout prompt.
MOSS_LABEL = {PERSON: "character", THING: "object", WORDS: "text"}
# How MOSS-Image is told the picture is laid out: one picture, panels as in a comic, or a collage.
SINGLE = "single"
CANVASES = (SINGLE, "multi_panel", "collage")
STAND_IN = {PERSON: "A person.", THING: "An object.", WORDS: "Clearly readable text."}
GRID = 16  # pixels per picture token side; sizes and box snapping use it


@dataclass
class LoraPick:
    name: str
    strength: float = 1.0


@dataclass
class CastBox:
    kind: str
    caption: str
    words: str
    rect: tuple  # left, top, right, bottom as fractions of the canvas
    loras: list = field(default_factory=list)
    key: str | None = None
    number: int = 0  # the number the canvas shows, from 1, counting disabled boxes
    tags: list = field(default_factory=list)  # tags and palette: MOSS-Image only
    palette: list = field(default_factory=list)

    def pixels(self, width, height):
        """Whole-pixel edges that hold the box: left and top round down, right and bottom up."""
        left, top, right, bottom = self.rect
        # round first so 0.30000000000000004 * 1000 stays 300
        return (
            math.floor(round(left * width, 6)),
            math.floor(round(top * height, 6)),
            math.ceil(round(right * width, 6)),
            math.ceil(round(bottom * height, 6)),
        )

    @property
    def holds_ground(self):
        """A person, or any box with a LoRA, keeps its area for itself."""
        return self.kind == PERSON or bool(self.loras)


@dataclass
class Cast:
    boxes: list
    scene_loras: list
    scene_outside: bool = False  # scene LoRAs only where no box is
    chosen: dict = field(default_factory=dict)  # {frozenset({i, j}): owner index}
    canvas: str = SINGLE  # canvas, meta and palette: MOSS-Image only
    meta: list = field(default_factory=list)
    palette: list = field(default_factory=list)

    def takes_part(self, i):
        """Does box i get a share of the picture? A plain object does once someone chose it for an overlap."""
        return self.boxes[i].holds_ground or i in self.chosen.values()

    def winner(self, i, j):
        """The box that keeps the overlap of i and j: the chosen one, else the one that holds ground, else the front one."""
        pick = self.chosen.get(frozenset((i, j)))
        if pick is not None:
            return pick
        a, b = self.boxes[i].holds_ground, self.boxes[j].holds_ground
        if a != b:
            return i if a else j
        return max(i, j)


def _picks(raw):
    found = []
    for entry in raw or []:
        if not isinstance(entry, dict) or entry.get("on", True) is False:
            continue
        name = entry.get("name")
        try:
            strength = float(entry.get("strength", 1.0))
        except (TypeError, ValueError):
            strength = 1.0
        if isinstance(name, str) and name and name != "None" and strength != 0 and math.isfinite(strength):
            found.append(LoraPick(name, strength))
    return found


def _words(raw):
    """A saved list of words, without empty entries and anything that is not text."""
    if not isinstance(raw, list):
        return []
    return [entry.strip() for entry in raw if isinstance(entry, str) and entry.strip()]


def read_cast(value):
    """The canvas's saved text as a Cast. Boxes stay in canvas order: back first, front last."""
    if isinstance(value, str):
        value = json.loads(value) if value.strip() else {}
    value = value or {}
    if not isinstance(value, dict):
        raise TypeError("the canvas holds no boxes")
    boxes, slot = [], {}
    for number, raw in enumerate(value.get("boxes") or [], 1):
        if not isinstance(raw, dict) or raw.get("on", True) is False:
            continue
        left, top = float(raw["x"]), float(raw["y"])
        right, bottom = left + float(raw["w"]), top + float(raw["h"])
        left, top, right, bottom = (min(max(v, 0.0), 1.0) for v in (left, top, right, bottom))
        if right <= left or bottom <= top:
            continue
        if raw.get("id") is not None:
            slot[raw["id"]] = len(boxes)
        kind = raw.get("kind") if raw.get("kind") in KINDS else THING
        boxes.append(CastBox(
            kind,
            str(raw.get("caption") or "").strip(),
            str(raw.get("words") or ""),
            (left, top, right, bottom),
            _picks(raw.get("loras")),
            raw.get("id"),
            number,
            _words(raw.get("tags")),
            _words(raw.get("palette")),
        ))
    chosen = {}
    for entry in value.get("overlaps") or []:
        if not isinstance(entry, dict):
            continue
        a, b, owner = (slot.get(entry.get(k)) for k in ("a", "b", "owner"))
        if a is not None and b is not None and a != b and owner in (a, b):
            chosen[frozenset((a, b))] = owner
    summary = value.get("summary")
    if not isinstance(summary, dict):
        summary = {}
    canvas = next((name for name in CANVASES if name == summary.get("canvas")), SINGLE)
    return Cast(boxes, _picks(value.get("scene_loras")), value.get("scene_scope") == "outside", chosen,
                canvas, _words(summary.get("meta")), _words(summary.get("palette")))


# -- prompts. Each returns (prompt, [byte span of each box], byte span of the scene).

def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _size(text):
    return len(text.encode("utf-8"))


def moss_prompt(cast, scene, width, height):
    """The layout prompt MOSS-Image was trained on: centred pixel boxes, y before x.

    Medium, colors and tags are only written when they are set. Without a box the
    prompt is the scene as typed, since a layout needs at least one item.
    """
    scene = scene.strip()
    if not cast.boxes:
        return scene, [], (0, _size(scene))
    text = '{"summary":'
    head = _size(text)
    summary = {"meta": cast.meta} if cast.meta else {}
    summary.update(canvas=cast.canvas, caption=scene or "An image.")
    if cast.palette:
        summary["palette"] = cast.palette
    text += _json(summary)
    scene_span = (head, _size(text))
    text += ',"items":['
    spans = []
    for n, box in enumerate(cast.boxes):
        left, top, right, bottom = box.pixels(width, height)
        item = {"label": MOSS_LABEL[box.kind], "caption": box.caption or STAND_IN[box.kind]}
        if box.kind == WORDS:
            item["text"] = box.words or box.caption or "TEXT"
        item["bbox"] = [top - height // 2, left - width // 2, bottom - height // 2, right - width // 2]
        if box.tags:
            item["tags"] = box.tags
        if box.palette:
            item["palette"] = box.palette
        if n:
            text += ","
        start = _size(text)
        text += _json(item)
        spans.append((start, _size(text)))
    text += '],"bbox_coord_space":"abs_centralized","bbox_format":"yxyx"}'
    return text, spans, scene_span


_ACROSS = ((0.18, "on the far left"), (0.42, "on the left"), (0.58, "in the middle"), (0.82, "on the right"))


def where(rect):
    """A box's place in words: across the picture, and up or down when the box is short enough to have one."""
    left, top, right, bottom = rect
    middle_x, middle_y = (left + right) / 2, (top + bottom) / 2
    across = "in the middle"
    if right - left < 0.8:
        across = next((words for edge, words in _ACROSS if middle_x < edge), "on the far right")
    if bottom - top < 0.5:
        if middle_y < 0.36:
            return "at the top " + across
        if middle_y > 0.64:
            return "at the bottom " + across
    return across


def _opening(text):
    return text[:1].upper() + text[1:]


def words_prompt(cast, scene):
    """For models that only read plain language: the scene, then one line per box saying where it is."""
    text = scene.strip()
    scene_span = (0, _size(text))
    spans = []
    for box in cast.boxes:
        if text:
            text += "\n"
        place = _opening(where(box.rect))
        start = _size(text)
        if box.kind == WORDS:
            text += '{}, the text "{}". {}'.format(place, box.words or box.caption or "TEXT", box.caption).strip()
        else:
            text += "{}: {}".format(place, box.caption or STAND_IN[box.kind])
        spans.append((start, _size(text)))
    return text, spans, scene_span


def tag_prompt(cast, scene, width, height):
    """The line format of the community Krea 2 BBOX model: a tag and [x0,y0,x1,y1] from 0 to 1000, top left first."""
    text = " ".join(scene.split())
    scene_span = (0, _size(text))
    spans = []
    for box in cast.boxes:
        if text:
            text += "\n"
        left, top, right, bottom = box.pixels(width, height)
        at = "[{},{},{},{}]".format(*(round(v * 1000 / side) for v, side in (
            (left, width), (top, height), (right, width), (bottom, height))))
        caption = " ".join((box.caption or ("" if box.kind == WORDS else STAND_IN[box.kind])).split())
        start = _size(text)
        if box.kind == WORDS:
            quoted = (box.words or box.caption or "TEXT").replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            text += 't{}"{}" {}'.format(at, quoted, caption).strip()
        else:
            text += "{}{} {}".format("pe" if box.kind == PERSON else "o", at, caption)
        spans.append((start, _size(text)))
    return text, spans, scene_span


# -- weight maps

def _cover_1d(low, high, side, cells, soft):
    """How much of each of `cells` strips along one side lies between low and high pixels.

    Each strip is sampled 16 times when it is wider than a pixel. With soft > 0 the
    edge fades over that many pixels, centred on the edge; an edge on the border
    of the picture has nothing beyond it and stays hard.
    """
    samples = 16 if cells < side else 1
    at = (torch.arange(cells * samples, dtype=torch.float32) + 0.5) * (side / (cells * samples))
    if soft <= 0:
        inside = ((at >= low) & (at < high)).float()
    else:
        rise = torch.ones_like(at) if low <= 0 else ((at - low) / soft + 0.5).clamp(0, 1)
        fall = torch.ones_like(at) if high >= side else ((high - at) / soft + 0.5).clamp(0, 1)
        inside = torch.minimum(rise, fall)
    return inside.view(cells, samples).mean(dim=1)


def box_cover(box, width, height, rows, cols, soft=0.0):
    """[rows, cols]: the share of each cell inside the box."""
    left, top, right, bottom = box.pixels(width, height)
    return _cover_1d(top, bottom, height, rows, soft)[:, None] * _cover_1d(left, right, width, cols, soft)[None, :]


def share_out(cast, width, height, rows, cols, soft=0.0, bodies=None):
    """Who acts where: ([box, rows, cols] weights, [rows, cols] area no box holds).

    In an overlap the winner keeps its weight and the other box gets nothing, so a
    cell is never under the LoRAs of two boxes. bodies {box: [rows, cols]} replaces
    the box of each person whose body was found; a found body also beats the bare
    box of a person who was not found.
    """
    bodies = bodies or {}

    def beats(i, j):
        for a, b in ((i, j), (j, i)):
            if a in bodies and b not in bodies and cast.boxes[b].kind == PERSON:
                return a
        return cast.winner(i, j)

    playing = [i for i in range(len(cast.boxes)) if cast.takes_part(i)]
    cover = {
        i: bodies[i] if i in bodies else box_cover(cast.boxes[i], width, height, rows, cols, soft)
        for i in playing
    }
    open_area = torch.ones(rows, cols)
    weights = torch.zeros(len(cast.boxes), rows, cols)
    for i in playing:
        open_area = open_area * (1 - cover[i])
        weights[i] = cover[i]
        for j in playing:
            if j != i and beats(i, j) == j:
                weights[i] = weights[i] * (1 - cover[j])
    # Three boxes can be set to beat one another in a ring; where all three meet,
    # nobody would be left. The front one takes what remains.
    left_over = (1 - open_area - weights.sum(0)).clamp(min=0)
    for i in reversed(playing):
        take = left_over * (cover[i] > 0)
        weights[i] += take
        left_over = left_over - take
    return weights, open_area


def token_spans(byte_counts, offset, spans):
    """Byte spans of the prompt as [first, last) token ranges.

    byte_counts[i] is how many bytes token i stands for; the prompt starts
    `offset` bytes into the tokens. A token that crosses a span edge belongs to
    the span holding more than half of it. A span with no token gives (0, 0).
    """
    starts = [0]
    for count in byte_counts:
        starts.append(starts[-1] + count)
    ranges = []
    for low, high in spans:
        low, high = low + offset, high + offset
        hits = [i for i, count in enumerate(byte_counts)
                if count > 0 and (min(starts[i + 1], high) - max(starts[i], low)) * 2 > count]
        ranges.append((hits[0], hits[-1] + 1) if hits else (0, 0))
    return ranges
