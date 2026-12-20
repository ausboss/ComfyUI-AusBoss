"""The "swap the face" video job of the H3 Prompt Writer.

It is the person swap with three changes, for a clip cut down to a face (Follow Crop):

- every connected picture is the same new person, seen from different sides;
- the new face keeps the clip's own expression, mouth and eyes in every frame;
- only the face is named: the clip keeps its hair and clothes.

The person swap writes the prompt and this module turns its wording into the face wording. Each change
replaces one sentence the swap writes, so a test fails when the swap's wording moves.
"""

from ._h3_cast_helpers import FACE, FACE_HAIR, PERSON

__all__ = ["DESCRIBE_FACE", "DESCRIBE_FACE_HAIR", "FACE", "FACE_HAIR", "face_jobs", "face_wording"]

# The swap asks the model on clip for hair, face and clothes. A face crop keeps the clip's hair and clothes.
DESCRIBE_FACE = (
    "Describe only the face of the person in this picture, in one short line for a video prompt: glasses, a beard, "
    "the eyebrows and other face details you can see. No hair, no clothes, no background, and nothing that changes "
    "from moment to moment: no expression or smile, no open or closed eyes, no gaze, no head turn. "
    "Start with 'a man' or 'a woman'."
)

# The face and hair job: the crop holds the whole head, and the new person's hair comes with the face.
DESCRIBE_FACE_HAIR = (
    "Describe only the face and hair of the person in this picture, in one short line for a video prompt: the hair's "
    "colour, length and style, glasses, a beard, the eyebrows and other face details you can see. No clothes, no "
    "background, and nothing that changes from moment to moment: no expression or smile, no open or closed eyes, "
    "no gaze, no head turn. Start with 'a man' or 'a woman'."
)

# A smiling picture turned a shocked open mouth into a smile; with these lines the clip's expression is kept
# (tested on six clips, 2026-12-14).
KEEP_EXPRESSION = (
    "keep the original person's facial expression, mouth movement and eye direction in every frame; "
    "change only whose face it is."
)
KEEP_EXPRESSION_HAIR = (
    "keep the original person's facial expression, mouth movement and eye direction in every frame; "
    "change only whose face and hair it is."
)
SAME_EXPRESSION = (
    "{subject} makes exactly the facial expressions of the original performance: the mouth opens and closes at the "
    "same moments and in the same shape, and the eyes look the same way. {not_used}"
)


def face_jobs(given):
    """The jobs the swap is written with: the first picture is the new person, the rest are more views of them."""
    first = min(given) if given else None
    return {} if first is None else {first: PERSON}


def _pictures(count):
    labels = [f"<Picture {number}>" for number in range(1, count + 1)]
    return labels[0] if count == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]


def face_wording(text, pictures, hair=False):
    """The person swap's prompt, reworded for a face: `pictures` is how many pictures show the new person.

    `hair` is the face and hair job: the new person's hair comes too, and only the clothes stay."""
    count = max(1, int(pictures))
    every = _pictures(count)
    one = count == 1
    edits = [
        # What the picture brings: its face, never its background, light or expression.
        (
            "The background and lighting of <Picture 1> are not transferred.",
            "The background, the lighting and the facial expression of <Picture 1> are not transferred." if one
            else "The backgrounds, the lighting and the facial expressions of the pictures are not transferred.",
        ),
        ("with the same face, hair and clothes.",
         "with the same face and hair. The clothes of the original person stay." if hair
         else "with the same face. The hair and clothes of the original person stay."),
        ("change only the person.", KEEP_EXPRESSION_HAIR if hair else KEEP_EXPRESSION),
        ("has the face, hair and clothes of the person in <Picture 1>",
         "has the face and hair of the person in <Picture 1>" if hair else "has the face of the person in <Picture 1>"),
    ]
    if not one:
        edits += [
            ("is the person in <Picture 1>, with the same face",
             f"is the one person shown in {every}, {count} pictures of the same person from different sides, with the same face"),
            ("the defined appearance from <Picture 1>", f"the defined appearance from {every}"),
            ("the face and hair of the person in <Picture 1>", f"the face and hair of the person in {every}"),
            ("the face of the person in <Picture 1>", f"the face of the person in {every}"),
            ("the background of <Picture 1> is not transferred", "the backgrounds of the pictures are not transferred"),
        ]
    for old, new in edits:
        text = text.replace(old, new)
    not_used = "The expression shown in <Picture 1> is not used." if one else "The expressions shown in the pictures are not used."
    lines = []
    for line in text.split("\n"):
        start = line.find(" occupies the starting position of ")
        if start > 0 and "follows the same route, movements, timing and pace. " in line:
            subject = line[:start].split("] ")[-1]
            after = line.index("follows the same route, movements, timing and pace. ") + len("follows the same route, movements, timing and pace. ")
            line = line[:after] + SAME_EXPRESSION.format(subject=subject, not_used=not_used) + " " + line[after:]
        lines.append(line)
    return "\n".join(lines)
