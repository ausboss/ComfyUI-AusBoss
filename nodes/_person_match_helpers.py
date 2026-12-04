"""Video ControlNet: finding the same person again with a vision model (Qwen3-VL through ComfyUI's Generate Text).

The person to replace is cropped from frames that show them. In a clip, the people found get red numbered boxes,
left to right, and the model sees both side by side: PICTURE 1 the person, PICTURE 2 the frame. It answers with the
number of that person, or 0 when they are not in the frame.

On six test clips (two people in an elevator, a man in a train seat beside a woman, shot and reverse shot of two
people, a selfie through five shots) it named the right box, or said 0 for a shot of someone else, 30 times out of 30,
also with the frames mirrored and with the other person to look for. Asking about each person's crop on its own was
wrong once out of 23: where two people overlapped, the wrong crop held both faces.

When who goes is typed, the model first draws its own box round the person the words name (POINT_QUESTION), and the
person found is the box of the person finder it overlaps. No number is drawn, so none can sit on someone else: in a
crowd the number of a box that fills the frame's height sits at its feet, and the model named the neighbour whose
number sat by the person's head (party, 2026-12-03). On 127 asked frames of 11 clips (crowds, two look-alike women,
15 one-person shots, frames where the person named is not there) the drawn box found the right person, or said
nobody, on 122 of 123 frames with a clear answer, and the right person in all 56 pieces; the numbered question was
wrong in 2 pieces. A model that draws no box gets the numbered question as before.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HEIGHT = 448  # both pictures, in pixels
GROW = 0.1  # the person's crop: their box grown by this much of its size on each side
RED = (230, 20, 20)
TAG = 48  # the red square that holds a box's number, in pixels
# A box this small next to another (its area) and this far inside it gets no number of its own
NESTED_AREA, NESTED_INSIDE = 0.1, 0.9
QUESTION = (
    "This image holds two pictures side by side. PICTURE 1 (left) shows the person to look for. In PICTURE 2 (right) "
    "each person has a red box with a number. Which number is that same person? Judge by their face, hair and clothes, "
    "not by what they are doing. Answer with the number only, or 0 if that person is not in PICTURE 2."
)
# Asked when who goes is typed: the person is found by the words, in each clip, so a cut to a shot without the person
# the first frames showed still finds the one named.
WHO_QUESTION = (
    "Each person in this picture has a red box with a number. Which number is {who}? Answer with the number only, or "
    "0 if nobody in the picture is {who}."
)
# Asked first when who goes is typed: the model's own box for the person, on the frame with nothing drawn on it.
# Qwen3-VL answers {"bbox_2d": [x1, y1, x2, y2]} on a 0 to 1000 grid.
POINT_QUESTION = (
    "Find {who} in this picture. Answer with the bounding box of that person as JSON, "
    '{{"bbox_2d": [x1, y1, x2, y2]}}, or "none" if nobody in the picture is {who}.'
)
# Asked once about the person picked in the person frames when no words are typed: the answer then finds them the way
# typed words do. Compared with the person's picture, a look-alike in matching clothes was taken for them more often.
DESCRIBE_QUESTION = (
    "Describe the person in this picture in one short line that would tell them apart from other people: their "
    "clothes and hair. Start with 'the'."
)


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow before 10.1 has only the small bitmap font
        return None


def _text(draw: ImageDraw.ImageDraw, image: Image.Image, place, text: str, size: int, fill, centre=False):
    """Text at `size` pixels: Pillow's own scalable font, or its small one blown up on an old Pillow."""
    font = _font(size)
    if font is not None:
        draw.text(place, text, fill=fill, font=font, anchor="mm" if centre else "la")
        return
    small = Image.new("RGBA", (8 * len(text) + 4, 14), (0, 0, 0, 0))
    ImageDraw.Draw(small).text((1, 1), text, fill=fill)
    scale = max(1, size // 11)
    big = small.resize((small.width * scale, small.height * scale), Image.NEAREST)
    x, y = place
    if centre:
        x, y = x - big.width // 2, y - big.height // 2
    image.paste(big, (int(x), int(y)), big)


def to_picture(frame) -> Image.Image:
    """One frame (H, W, 3 floats from 0 to 1, torch or numpy) as an RGB picture."""
    array = frame.detach().cpu().numpy() if hasattr(frame, "detach") else np.asarray(frame)
    return Image.fromarray((np.clip(array[..., :3], 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)).convert("RGB")


def to_frame(picture: Image.Image):
    """A picture as a one-frame IMAGE batch (1, H, W, 3), for Generate Text."""
    import torch

    return torch.from_numpy(np.asarray(picture.convert("RGB"), dtype=np.float32) / 255.0)[None]


def person_crop(picture: Image.Image, box: dict) -> Image.Image:
    """The person in `box` ({x, y, width, height} in pixels) with some room around them, HEIGHT pixels tall."""
    gx, gy = box["width"] * GROW, box["height"] * GROW
    x0, y0 = max(0, int(box["x"] - gx)), max(0, int(box["y"] - gy))
    x1 = min(picture.width, int(box["x"] + box["width"] + gx))
    y1 = min(picture.height, int(box["y"] + box["height"] + gy))
    crop = picture.crop((x0, y0, max(x1, x0 + 1), max(y1, y0 + 1)))
    return crop.resize((max(1, round(crop.width * HEIGHT / crop.height)), HEIGHT), Image.LANCZOS)


def shown_boxes(boxes: list) -> list[int]:
    """Which of `boxes` get a number in the question, as their places in `boxes`. A tiny box that sits inside a much
    bigger one (someone far away seen within a near person's box) is left out: its number would land on the near
    person, and the model named it for them."""

    def area(box):
        return max(0.0, float(box["width"])) * max(0.0, float(box["height"]))

    def share_inside(small, big):
        x0, y0 = max(small["x"], big["x"]), max(small["y"], big["y"])
        x1 = min(small["x"] + small["width"], big["x"] + big["width"])
        y1 = min(small["y"] + small["height"], big["y"] + big["height"])
        return max(0.0, x1 - x0) * max(0.0, y1 - y0) / max(area(small), 1e-6)

    return [i for i, box in enumerate(boxes)
            if not any(j != i and area(box) <= NESTED_AREA * area(other) and share_inside(box, other) >= NESTED_INSIDE
                       for j, other in enumerate(boxes))]


def fitted(picture: Image.Image) -> Image.Image:
    """The picture HEIGHT pixels tall, as the vision model sees each frame."""
    scale = HEIGHT / picture.height
    return picture.resize((max(1, round(picture.width * scale)), HEIGHT), Image.LANCZOS)


def numbered(picture: Image.Image, boxes: list) -> Image.Image:
    """The frame HEIGHT pixels tall with a red box round each person and their number, 1 for the first box in
    `boxes`. The number sits just outside its box, above it, or under it when there is no room above, so it never
    hides a small person's head; inside the bottom left corner when the box fills the frame's height."""
    scale = HEIGHT / picture.height
    out = fitted(picture)
    draw = ImageDraw.Draw(out)
    placed = [(box["x"] * scale, box["y"] * scale, box["width"] * scale, box["height"] * scale) for box in boxes]
    for x, y, w, h in placed:
        draw.rectangle((x, y, x + w, y + h), outline=RED, width=5)
    for number, (x, y, w, h) in enumerate(placed, 1):  # the numbers last, so no other box's line crosses one
        if y - TAG >= 0:
            top = y - TAG
        elif y + h + TAG <= out.height:
            top = y + h
        else:
            top = y + h - TAG
        left = min(max(0.0, x), out.width - TAG)
        draw.rectangle((left, top, left + TAG, top + TAG), fill=RED)
        _text(draw, out, (left + TAG / 2, top + TAG / 2), str(number), 38, "white", centre=True)
    return out


def side_by_side(person: Image.Image, frame: Image.Image) -> Image.Image:
    """PICTURE 1 (the person) and PICTURE 2 (the frame) with their names above them, as the question calls them."""
    gap, top = 24, 44
    out = Image.new("RGB", (person.width + gap + frame.width, HEIGHT + top), "white")
    draw = ImageDraw.Draw(out)
    _text(draw, out, (4, 6), "PICTURE 1", 28, "black")
    _text(draw, out, (person.width + gap + 4, 6), "PICTURE 2", 28, "black")
    out.paste(person, (0, top))
    out.paste(frame, (person.width + gap, top))
    return out
