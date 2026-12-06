"""Video ControlNet: the pure parts (levels, the strength graph over the video).

The strength graph uses Strength Curve's points: [place, value] pairs, both
from 0 to 1, joined by the same smooth line (nodes/_curve_helpers.py). Here
place 0 is the video's first frame and 1 its last, and value is a share of
the node's strength (1 = all of it). A flat line at 1 changes nothing.

A MiniMax H3 video latent packs frames into steps in a repeating 1, 4, 4, 4, 4
pattern (17 frames per 5 steps). The graph is read at the middle of each
step's frames.
"""

from __future__ import annotations

import math
import re

from ._curve_helpers import DEFAULT_POINTS, curve_values, parse_points

GUIDES = ("pose", "edges", "own", "off")
POSE_OF = ("everyone", "left person", "right person", "biggest person")
STRENGTHS = ("light", "normal", "strong", "custom")
LEVEL_STRENGTH = {"light": 0.6, "normal": 1.0, "strong": 1.3}
STEP_SPANS = (1, 4, 4, 4, 4)
FLAT = DEFAULT_POINTS


def level_strength(strength: str, custom: float = 1.0) -> float:
    """The ControlNet strength for a Strength choice; custom uses `custom`."""
    if strength == "custom":
        return float(custom)
    if strength not in LEVEL_STRENGTH:
        raise ValueError(f"Video ControlNet: unknown strength {strength!r}.")
    return LEVEL_STRENGTH[strength]


def step_places(steps: int) -> list[float]:
    """Where the middle of each latent step's frames sits in the video, 0 (first frame) to 1 (last)."""
    middles, start = [], 0
    for k in range(steps):
        span = STEP_SPANS[k % len(STEP_SPANS)]
        middles.append(start + (span - 1) / 2.0)
        start += span
    last = max(1, start - 1)
    return [m / last for m in middles]


def step_weights(points, steps: int) -> list[float] | None:
    """One share of the strength per latent step, or None when the graph is flat at 1."""
    parsed = parse_points(points or FLAT)
    if all(abs(value - 1.0) < 1e-9 for _place, value in parsed):
        return None
    return curve_values(parsed, step_places(steps))


def end_percent(guide_steps: int) -> float:
    """"Guides for the first N% of steps" -> the ControlNet's end point (0..1)."""
    return max(0.0, min(1.0, float(guide_steps) / 100.0))


def pose_frame_indices(count: int, every: int) -> list[int]:
    """The frames the pose is found on: every Nth one, and always the last."""
    every = max(1, int(every))
    picked = list(range(0, int(count), every))
    if picked and picked[-1] != count - 1:
        picked.append(int(count) - 1)
    return picked


def _between(a: list, b: list, t: float) -> list:
    """One flat [x, y, score, ...] list part way from a to b. A point missing at either end holds the nearer one."""
    near = a if t < 0.5 else b
    if len(a) != len(b) or len(a) % 3:
        return list(near)
    out = []
    for k in range(0, len(a), 3):
        xa, ya, sa = a[k:k + 3]
        xb, yb, sb = b[k:k + 3]
        if sa > 0 and sb > 0 and xa >= 0 and xb >= 0:
            out += [xa + (xb - xa) * t, ya + (yb - ya) * t, min(sa, sb)]
        else:
            out += list(near[k:k + 3])
    return out


def _box_overlap(a: dict, b: dict) -> float:
    """Intersection over union of two {x, y, width, height} boxes."""
    w = min(a["x"] + a["width"], b["x"] + b["width"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["height"], b["y"] + b["height"]) - max(a["y"], b["y"])
    inter = max(0.0, w) * max(0.0, h)
    union = a["width"] * a["height"] + b["width"] * b["height"] - inter
    return inter / union if union > 0 else 0.0


def _most_overlap(frame: list) -> float:
    """How much the two most overlapping people in a frame overlap (0 = everyone apart)."""
    return max((_box_overlap(a, b) for i, a in enumerate(frame) for b in frame[i + 1:]), default=0.0)


def _area(box: dict) -> float:
    return max(box["width"], 1e-6) * max(box["height"], 1e-6)


def _centre_x(box: dict) -> float:
    return box["x"] + box["width"] / 2


_PICK_RULES = {"left": lambda box: -_centre_x(box), "right": _centre_x, "biggest": _area}


def _same_person(box: dict, last: dict, min_overlap: float, max_growth: float, max_shift: float) -> bool:
    """Whether a box can be the person last seen at `last`: it overlaps that place, is not suddenly much bigger or
    smaller, and its middle has not jumped by more than max_shift of the last box's width or height."""
    if _box_overlap(box, last) < min_overlap:
        return False
    growth = _area(box) / _area(last)
    if not 1 / max_growth <= growth <= max_growth:
        return False
    dx = abs(box["x"] + box["width"] / 2 - last["x"] - last["width"] / 2)
    dy = abs(box["y"] + box["height"] / 2 - last["y"] - last["height"] / 2)
    return dx <= max_shift * last["width"] and dy <= max_shift * last["height"]


def _usual(boxes: list) -> int:
    """The number of people most frames show (0 when nobody is found); a tie goes to the frames showing more."""
    seen = [len(frame) for frame in boxes if frame]
    return max(set(seen), key=lambda count: (seen.count(count), count)) if seen else 0


def pick_start(boxes: list, pick: str):
    """Where Pose for picks its person: (frame, box), or None when nobody is found.

    The frame is the first of those that show the usual number of people where they stand furthest apart; the box
    is the left-most, the right-most or the biggest person in it."""
    usual = _usual(boxes)
    if not usual:
        return None
    start = min((i for i, frame in enumerate(boxes) if len(frame) == usual),
                key=lambda i: (_most_overlap(boxes[i]), i))
    return start, max(boxes[start], key=_PICK_RULES.get(pick, _PICK_RULES["biggest"]))


def ask_frames(boxes: list, pick: str, most: int = 3) -> list[int]:
    """The frames to ask a vision model about, in order: the one Pose for would pick its person on, then the first
    and the last frame that show anyone. At most `most`, each once; none when nobody is found."""
    start = pick_start(boxes, pick)
    if start is None:
        return []
    shown = [i for i, frame in enumerate(boxes) if frame]
    order = list(dict.fromkeys([start[0], shown[0], shown[-1]]))
    return order[:max(1, int(most))]


def read_number(answer, count: int):
    """The box a model's answer names, counting from 0; -1 for an answer of 0 (the person is not there); None when the
    answer names no box (no number, or a number past the last box)."""
    found = re.search(r"\d+", str(answer or ""))
    if found is None:
        return None
    number = int(found.group())
    if number == 0:
        return -1
    return number - 1 if number <= int(count) else None


# Asked about a face in the still and about the new person's picture. A still can keep part of the person it
# replaces (a beard, glasses) on the new face while the person finder rightly says they are gone; a feature the
# still has and the picture does not is that leak (2026-12-03: a beard on a woman in 1 of 4 seeds, all 4 caught on
# a bench of 43 faces with none flagged wrongly). A thin dark line left at the mouth corners got "no" to the facial
# hair question on 5 of its 6 frames and "yes" to the mustache one on 3; on 61 clean faces neither said yes. Asking
# about anything on the lip or chin, or a wire across the face, flagged clean faces. Each question names only its
# feature: a prompt that named a beard to keep it out drew one. A cap on the new face is the same leak (the man's cap,
# named in the prompt, came with his shirt and his arm): the head question caught 54 of 58 cap faces and said yes on
# none of 15 without one; "a hat or a cap" alone missed 9.
FACE_CHECKS = (
    ("facial hair", "Does this person have any facial hair, such as a beard, a mustache, a goatee or stubble? "
                    "Answer yes or no."),
    ("a mustache", "Does this person have a mustache? Answer yes or no."),
    ("a hat or cap", "Is this person wearing anything on their head, such as a hat, a cap, a beanie or a headband? "
                     "Answer yes or no."),
    ("glasses", "Is this person wearing glasses? Answer yes or no."),
)
FACE_SIZE = 448  # pixels on a side of the face picture each question is asked about


def read_yes(answer):
    """True for an answer that opens with yes, False for no, None for anything else."""
    found = re.match(r"\W*(yes|no)\b", str(answer or "").lower())
    return None if found is None else found.group(1) == "yes"


def face_square(oval, width: int, height: int):
    """(x0, y0, x1, y1) of a square round a face oval (face_shape: centre x, centre y, half width, half height) with
    room for the chin, beard and ears: about twice the face's width, a little below its centre, kept inside a width x
    height frame. None when the square would be under 8 pixels."""
    cx, cy, rx, ry = oval
    side = min(max(4.0 * rx, 2.6 * ry), float(width), float(height))
    if side < 8:
        return None
    x0 = max(0.0, min(width - side, cx - side / 2))
    y0 = max(0.0, min(height - side, cy + 0.15 * ry - side / 2))
    return int(x0), int(y0), int(x0 + side), int(y0 + side)


BOX_GRID = 1000.0  # Qwen3-VL gives a box's corners on a 0 to 1000 grid over the picture


def read_box(answer):
    """The box a model drew round a person, (x0, y0, x1, y1) as shares of the picture's width and height; "none" when
    it says nobody is there; None when the answer holds no box (a model that draws none, or a broken answer)."""
    text = str(answer or "")
    for group in re.findall(r"\[([^\[\]]*)\]", text):  # the corners' list, never the 2 of "bbox_2d"
        values = [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", group)]
        if len(values) != 4 or not all(0.0 <= value <= BOX_GRID for value in values):
            continue
        x0, x1 = sorted(values[0::2])
        y0, y1 = sorted(values[1::2])
        if x1 > x0 and y1 > y0:
            return x0 / BOX_GRID, y0 / BOX_GRID, x1 / BOX_GRID, y1 / BOX_GRID
    return "none" if re.search(r"\bnone\b", text.lower()) else None


def read_words(answer) -> str:
    """A vision model's few words about a person as one line for a question: its first line, without quotes, a full
    stop, or a capital at its opening "The"; empty when it gave none."""
    line = next((part for part in str(answer or "").splitlines() if part.strip()), "")
    line = " ".join(line.split()).strip(" \"'`*.")
    return "the" + line[3:] if line.startswith("The ") else line


def match_box(drawn, boxes: list, width: int, height: int, least: float = 0.3, ahead: float = 0.1):
    """Which of `boxes` (pixels) is the one a model drew (`drawn`, shares of a width x height picture), counting from
    0: the box it overlaps most, if that overlap is at least `least` and beats the next box by `ahead`; else None."""
    x0, y0, x1, y1 = drawn[0] * width, drawn[1] * height, drawn[2] * width, drawn[3] * height
    overlaps = []
    for i, box in enumerate(boxes):
        bx0, by0 = float(box["x"]), float(box["y"])
        bx1, by1 = bx0 + float(box["width"]), by0 + float(box["height"])
        common = max(0.0, min(x1, bx1) - max(x0, bx0)) * max(0.0, min(y1, by1) - max(y0, by0))
        union = (x1 - x0) * (y1 - y0) + (bx1 - bx0) * (by1 - by0) - common
        overlaps.append((common / union if union > 0 else 0.0, i))
    overlaps.sort(reverse=True)
    if not overlaps or overlaps[0][0] < least:
        return None
    if len(overlaps) > 1 and overlaps[0][0] - overlaps[1][0] < ahead:
        return None
    return overlaps[0][1]


def pose_phrase(answer) -> str:
    """A vision model's pose answer as a phrase that follows a colon in a prompt: one line, no quotes or closing full
    stop, a small first letter ("Medium shot, reclined in chair." -> "medium shot, reclined in chair")."""
    text = " ".join(str(answer or "").split()).strip().strip("\"'").strip()
    text = text.rstrip(". ").strip()
    if not text:
        return ""
    return text[0].lower() + text[1:]


def framing_phrase(frame, edge: float = 0.02, sure: float = 0.3) -> str:
    """How much of the person a pose frame shows, in words for a prompt ("seen from the chest up"). Empty when the
    frame has nobody.

    Read from OpenPose's 18 body points of the person found most surely (0 nose, 1 neck, 2 and 5 shoulders, 8 and 11
    hips, 9 and 12 knees, 10 and 13 ankles, 16 and 17 ears); a point counts when it is sure and inside the frame. The
    lowest one decides. Above the hips it is how far the frame reaches below the neck, in shoulder widths, or below
    the nose in ear-to-ear widths when a shoulder is cut off."""
    frame = frame or {}
    width, height = float(frame.get("canvas_width") or 0), float(frame.get("canvas_height") or 0)
    bodies = [p.get("pose_keypoints_2d") or [] for p in frame.get("people") or []]
    bodies = [k for k in bodies if len(k) >= 54]
    if not bodies or width <= 0 or height <= 0:
        return ""
    points = max(bodies, key=lambda k: sum(k[2:54:3]))

    def seen(i):
        x, y, c = points[3 * i: 3 * i + 3]
        return c > sure and edge * width < x < (1 - edge) * width and edge * height < y < (1 - edge) * height

    def apart(i, j):
        return math.hypot(points[3 * i] - points[3 * j], points[3 * i + 1] - points[3 * j + 1])

    if seen(10) or seen(13):
        return "seen head to toe"
    if seen(9) or seen(12):
        return "seen from the knees up"
    if seen(8) or seen(11):
        return "seen from the hips up"
    if seen(1) and seen(2) and seen(5) and apart(2, 5) > 0:
        reach = (height - points[4]) / apart(2, 5)
        if reach > 1.2:
            return "seen from the waist up"
        return "seen from the chest up" if reach > 0.5 else "a close-up of the head and shoulders"
    if seen(0) and seen(16) and seen(17) and apart(16, 17) > 0:
        reach = (height - points[1]) / apart(16, 17)
        return "a close-up of the face" if reach < 1.2 else "a close-up of the head and shoulders"
    if seen(0) or seen(14) or seen(15):
        return "a close-up of the face"
    return ""


def face_shape(person: dict, sure: float = 0.3):
    """(centre x, centre y, half width, half height) of an oval over one person's face, forehead included. From
    SDPose's 68 face points when 12 or more are sure (they start at the brows, so the oval reaches up by 0.45 of their
    height); else from the head points (0 nose, 14 and 15 eyes, 16 and 17 ears). None when neither shows."""
    face = person.get("face_keypoints_2d") or []
    points = [(face[i], face[i + 1]) for i in range(0, min(len(face), 68 * 3) - 2, 3) if face[i + 2] > sure]
    if len(points) >= 12:
        xs, ys = [x for x, _ in points], [y for _, y in points]
        left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
        top -= 0.45 * (bottom - top)
        return ((left + right) / 2, (top + bottom) / 2, max(1.0, (right - left) / 2), max(1.0, (bottom - top) / 2))
    body = person.get("pose_keypoints_2d") or []
    head = {i: (body[3 * i], body[3 * i + 1]) for i in (0, 14, 15, 16, 17)
            if 3 * i + 2 < len(body) and body[3 * i + 2] > sure}
    if len(head) < 2:
        return None

    def apart(i, j):
        return math.hypot(head[i][0] - head[j][0], head[i][1] - head[j][1])

    if 16 in head and 17 in head:
        across = apart(16, 17)
    elif 14 in head and 15 in head:
        across = 2.2 * apart(14, 15)
    else:
        across = 2.5 * max(apart(i, j) for i in head for j in head)
    if across <= 0:
        return None
    xs, ys = [x for x, _ in head.values()], [y for _, y in head.values()]
    return (sum(xs) / len(xs), sum(ys) / len(ys), 0.55 * across, 0.75 * across)


def face_track(frames: list, gap: int = 24, smooth: int = 2) -> list:
    """Each frame's face ovals (face_shape of every person in it), so a frame where the face was missed does not
    blink. A frame with none takes one person's oval in a straight line between the nearest frames that have it, when
    those are at most 2 * gap frames apart, else the nearest frame's ovals up to gap frames away. One person's ovals are
    then averaged over smooth frames either side, so the edge does not shimmer."""
    shapes = [[s for s in (face_shape(p) for p in (f or {}).get("people") or []) if s] for f in frames]
    known = [i for i, s in enumerate(shapes) if s]
    filled = [list(s) for s in shapes]
    for i, found in enumerate(shapes):
        if found:
            continue
        before = max((k for k in known if k < i), default=None)
        after = min((k for k in known if k > i), default=None)
        if (before is not None and after is not None and after - before <= 2 * gap
                and len(shapes[before]) == 1 and len(shapes[after]) == 1):
            t = (i - before) / (after - before)
            filled[i] = [tuple(a + (b - a) * t for a, b in zip(shapes[before][0], shapes[after][0]))]
            continue
        near = [k for k in (before, after) if k is not None and abs(k - i) <= gap]
        if near:
            filled[i] = list(shapes[min(near, key=lambda k: abs(k - i))])
    out = []
    for i, ovals in enumerate(filled):
        if len(ovals) != 1:
            out.append(ovals)
            continue
        run = [filled[j][0] for j in range(max(0, i - smooth), min(len(filled), i + smooth + 1)) if len(filled[j]) == 1]
        out.append([tuple(sum(oval[k] for oval in run) / len(run) for k in range(4))])
    return out


def follow_one(boxes: list, pick: str, min_overlap: float = 0.1, max_growth: float = 1.6,
               max_shift: float = 0.25, start=None) -> list:
    """Per frame, [the box of the one person to draw], or [] where they are not found.

    The person is picked where the people stand furthest apart (among the frames that show the clip's usual number
    of people): the left-most, the right-most or the biggest. `start`, (frame, box), picks them instead: a box a
    vision model named. From there they are followed both ways by overlap with
    where they were last seen. Their box may grow, shrink and move freely (arms up, a lean toward the camera, a cut to
    a closer shot) while nobody else is near. Near someone else, or while fewer people are found than usual (two read
    as one box, or one hidden behind the other), a box counts as them only when it stays about the same size and place;
    otherwise they hold their last place for that frame, marked held: the area is known, the figure is not. When
    nothing overlaps their last place and the people stand apart, they are picked again by the same rule, among the
    people who do not carry on someone else's place."""
    usual = _usual(boxes)
    if not usual:
        return [[] for _ in boxes]
    start, first = start if start is not None else pick_start(boxes, pick)
    rule = _PICK_RULES.get(pick, _PICK_RULES["biggest"])
    out = [[] for _ in boxes]
    out[start] = [first]
    for step in (1, -1):
        last = out[start][0]
        others = [box for box in boxes[start] if box is not last]  # everyone else, where last seen
        i = start + step
        while 0 <= i < len(boxes):
            frame = boxes[i]

            def crowded(box, frame=frame, others=others):
                rest = [other for other in frame if other is not box] + others
                return len(frame) < usual or any(_box_overlap(box, other) >= min_overlap for other in rest)

            near = sorted((box for box in frame if _box_overlap(box, last) >= min_overlap),
                          key=lambda box: -_box_overlap(box, last))
            found = next((box for box in near if not crowded(box)
                          or _same_person(box, last, min_overlap, max_growth, max_shift)), None)
            if found is None and not near and len(frame) == usual and _most_overlap(frame) < min_overlap:
                free = [box for box in frame if all(_box_overlap(box, other) < min_overlap for other in others)]
                found = max(free, key=rule) if free else None
            if found is not None:
                out[i] = [found]
                last = found
            elif near:
                out[i] = [{**last, "held": True}]
            if frame and found is not None:
                others = [box for box in frame if box is not found]
            elif frame:  # held or lost: whoever stands clear of their last place
                others = [box for box in frame if _box_overlap(box, last) < min_overlap]
            i += step
    return out


def fill_boxes(found: list, picked: list[int], count: int) -> list:
    """One box per video frame for the followed person (found holds [box] or [] per picked frame), or all None when
    they were never found. Between two frames where they were found the box moves in a straight line; before the
    first and after the last it holds the nearest one."""
    known = [(picked[j], one[0]) for j, one in enumerate(found) if one]
    if not known:
        return [None] * int(count)
    out, k = [], 0
    for i in range(int(count)):
        while k + 1 < len(known) and known[k + 1][0] <= i:
            k += 1
        a, box_a = known[k]
        if i <= a or k + 1 >= len(known):
            out.append(dict(box_a))
            continue
        b, box_b = known[k + 1]
        t = (i - a) / (b - a)
        out.append({key: box_a[key] + (box_b[key] - box_a[key]) * t for key in ("x", "y", "width", "height")})
    return out


def someone_else(boxes: list, frames: int = 3) -> bool:
    """Whether anyone besides the one person shows in the clip: more than one person on at least `frames` of the
    frames read. A box on one or two frames (a poster, a reflection, an elbow at the edge) does not count. Alone,
    there is nobody to keep, and keeping the background only risks a visible box around them (on a plain wall the
    redrawn part comes out a shade off) and the old face showing through."""
    return sum(len(frame) > 1 for frame in boxes) >= frames


def grow_box(box: dict, width: int, height: int, side: float = 0.15, ends: float = 0.08) -> tuple[int, int, int, int]:
    """The box grown by `side` of its width left and right and `ends` of its height above and below, kept inside the
    frame, as whole pixels (x0, y0, x1, y1). The room lets a new person with more hair or a wider outfit fit."""
    dx, dy = box["width"] * side, box["height"] * ends
    return (max(0, int(box["x"] - dx)), max(0, int(box["y"] - dy)),
            min(int(width), int(math.ceil(box["x"] + box["width"] + dx))),
            min(int(height), int(math.ceil(box["y"] + box["height"] + dy))))


def _centre(person: dict):
    """The middle of a figure's found body points, or None when it has none."""
    pts = person.get("pose_keypoints_2d") or []
    seen = [(pts[k], pts[k + 1]) for k in range(0, len(pts) - 2, 3) if pts[k + 2] > 0 and pts[k] >= 0]
    if not seen:
        return None
    return sum(x for x, _ in seen) / len(seen), sum(y for _, y in seen) / len(seen)


def _same_order(pa: list, pb: list) -> list:
    """pb's people in pa's order, each paired with the nearest figure: when the finder lists two people the other way
    round in the next found frame, the frames between still move each person, never one into the other."""
    rest, out = list(pb), []
    for qa in pa:
        ca = _centre(qa)

        def gap(qb, ca=ca):
            cb = _centre(qb)
            return float("inf") if ca is None or cb is None else (ca[0] - cb[0]) ** 2 + (ca[1] - cb[1]) ** 2

        out.append(rest.pop(min(range(len(rest)), key=lambda k: gap(rest[k]))))
    return out


def fill_pose_frames(found: list, picked: list[int], count: int) -> list:
    """One OpenPose frame per video frame, from the frames the pose was found on (picked, in order).

    A frame between two found ones moves every point in a straight line from the one before to the one after; with
    several people, each person moves toward their own nearest figure. A point missing at either end, or a different
    number of people, holds the nearer found frame."""
    if len(picked) >= count:
        return list(found)
    out, j = [], 0
    for i in range(int(count)):
        while j + 1 < len(picked) and picked[j + 1] <= i:
            j += 1
        a = picked[j]
        if a == i or j + 1 >= len(picked):
            out.append(found[j])
            continue
        b = picked[j + 1]
        t = (i - a) / (b - a)
        fa, fb = found[j], found[j + 1]
        near = fa if t < 0.5 else fb
        pa, pb = fa.get("people", []), fb.get("people", [])
        if len(pa) != len(pb):
            out.append(near)
            continue
        people = []
        for qa, qb in zip(pa, _same_order(pa, pb)):
            person = {}
            for key in list(dict.fromkeys(list(qa) + list(qb))):
                va, vb = qa.get(key), qb.get(key)
                if isinstance(va, list) and isinstance(vb, list):
                    person[key] = _between(va, vb, t)
                else:
                    person[key] = (qa if t < 0.5 else qb).get(key)
            people.append(person)
        out.append({**near, "people": people})
    return out
