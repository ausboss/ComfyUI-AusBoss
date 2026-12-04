"""Video ControlNet 🆎."""

from __future__ import annotations

import hashlib
import logging
import os
import sys
from collections import OrderedDict

import torch
from PIL import Image

from ._person_match_helpers import (
    DESCRIBE_QUESTION,
    POINT_QUESTION,
    QUESTION,
    WHO_QUESTION,
    fitted,
    numbered,
    person_crop,
    shown_boxes,
    side_by_side,
    to_frame,
    to_picture,
)
from ._video_controlnet_helpers import (
    FACE_CHECKS,
    FACE_SIZE,
    FLAT,
    GUIDES,
    POSE_OF,
    STRENGTHS,
    ask_frames,
    end_percent,
    face_shape,
    face_square,
    face_track,
    fill_boxes,
    fill_pose_frames,
    follow_one,
    framing_phrase,
    grow_box,
    level_strength,
    pick_start,
    pose_frame_indices,
    match_box,
    pose_phrase,
    read_box,
    read_number,
    read_words,
    read_yes,
    someone_else,
    step_weights,
)

try:  # ComfyUI only; the pure tests import this file without it
    import folder_paths
except ImportError:  # pragma: no cover
    folder_paths = None

POSE_FOLDER = "checkpoints"
POSE_PREFERRED = "sdpose_wholebody_fp16.safetensors"
NO_POSE_MODEL = (
    "Video ControlNet: Guide by pose needs the SDPose model in models/checkpoints "
    "(sdpose_wholebody_fp16.safetensors from Comfy-Org/SDPose on Hugging Face)."
)
NEEDS_NEWER = "Video ControlNet needs a ComfyUI with MiniMax H3 Fun ControlNet and SDPose: update ComfyUI."
NO_OWN_GUIDE = "Video ControlNet: Guide by own needs a video wired into guide_video."
# ComfyUI's own person finder, the one its multi-person SDPose blueprint feeds the pose finder with. Without boxes
# SDPose reads the whole frame as ONE person: with two people in a shot it joins them into one figure (an arm
# reaching from one to the other's head) or jumps between them, and H3 then paints the new person's look onto
# whoever the figure covers.
PEOPLE_FOLDER = "diffusion_models"
PEOPLE_PREFERRED = "rt_detr_v4-x-hgnet_fp16.safetensors"
PEOPLE_MAX = 6
NO_PEOPLE_MODEL = (
    "[AusBoss] Video ControlNet: rt_detr_v4-x-hgnet_fp16.safetensors (models/diffusion_models, from Comfy-Org/SDPose "
    "on Hugging Face) is missing, so the pose guide sees one person per frame. With two or more people in a shot it "
    "can join them into one figure, and Pose for cannot keep the other people as they are."
)
NO_PEOPLE_FOR_POSE_OF = (
    "Video ControlNet: Pose for needs ComfyUI's person finder, the file rt_detr_v4-x-hgnet_fp16.safetensors in "
    "models/diffusion_models (from Comfy-Org/SDPose on Hugging Face). Add it, or set Pose for to everyone."
)
NEEDS_TEXT_GENERATE = "Video ControlNet: finding your person needs ComfyUI's Generate Text node. Update ComfyUI."
FOUND = "[AusBoss] Video ControlNet: your person is box {number} of {total} on frame {frame}."
NOT_HERE = "[AusBoss] Video ControlNet: your person is not in this clip, so found is off and the clip stays as it is."
NOBODY = "[AusBoss] Video ControlNet: nobody is in this clip, so found is off and the clip stays as it is."
UNSURE = "[AusBoss] Video ControlNet: the vision model named no box ({answers}), so Pose for picks the {pick} person."
NOBODY_TO_FIND = "[AusBoss] Video ControlNet: nobody was found in the person frames, so Pose for picks the {pick} person."
ASK_FAILED = "[AusBoss] Video ControlNet: the vision model could not answer ({error}), so Pose for picks the {pick} person."
DESCRIBED = "[AusBoss] Video ControlNet: each clip looks for the person in the person frames as: {words}."
LEAKED = (
    "[AusBoss] Video ControlNet: the face here has {what} and the new_person picture has none, so found is on: "
    "part of the person you replace is still here."
)
LEAK_UNCHECKED = "[AusBoss] Video ControlNet: the vision model could not check the face ({error}), so found stays off."
# Asked about the followed person on their first frame, for the pose output. Without the pose in words, a short H3
# result opened in the pose of the reference picture (a hand at the chin, a raised hand, a full body for a
# close-up); with it, in the clip's (2026-12-03). The model's shot sizes were often wrong (a chest-up shot "from the
# waist up", and H3 then drew it wider), so the framing comes from the pose points (framing_phrase) and the question
# asks for the posture only.
POSE_WORDS = (
    "In one short phrase for a video prompt, describe the posture of the person {who}: how they stand or sit, their "
    "head tilt, and where their hands are, or that the hands are out of the frame. Do not describe clothes, hair, "
    "face, expression, background or the shot."
)
POSE_WORDS_FAILED = "[AusBoss] Video ControlNet: the vision model could not put the pose into words ({error}), so pose has the framing only."
REFERENCE_EVERY = 4  # the person frames are searched on every 4th frame
_POSE_MODELS: OrderedDict = OrderedDict()
_PEOPLE_MODELS: OrderedDict = OrderedDict()
_REFERENCES: OrderedDict = OrderedDict()
_WORDS: OrderedDict = OrderedDict()
_PICTURE_FACES: OrderedDict = OrderedDict()


def _core_node(key: str, method: str = "execute"):
    """One of ComfyUI's own node classes, when it has `method`. None outside ComfyUI."""
    mappings = getattr(sys.modules.get("nodes"), "NODE_CLASS_MAPPINGS", None)
    node = mappings.get(key) if isinstance(mappings, dict) else None
    return node if hasattr(node, method) else None


def pose_models() -> list[str]:
    files = folder_paths.get_filename_list(POSE_FOLDER) if folder_paths is not None else []
    poses = [name for name in files if "sdpose" in os.path.basename(name).lower()]
    return poses or [POSE_PREFERRED]


def _pose_model(name: str):
    """The SDPose model and VAE through ComfyUI's own checkpoint loader, kept while the file stays the same."""
    loader = _core_node("CheckpointLoaderSimple", "load_checkpoint")
    if loader is None:
        raise RuntimeError(NEEDS_NEWER)
    path = folder_paths.get_full_path(POSE_FOLDER, name) if folder_paths is not None else None
    if not path:
        raise FileNotFoundError(NO_POSE_MODEL)
    stamp = (path, os.path.getmtime(path), os.path.getsize(path))
    kept = _POSE_MODELS.get(name)
    if kept is not None and kept[0] == stamp:
        return kept[1]
    model, _clip, vae = loader().load_checkpoint(ckpt_name=name)[:3]
    _POSE_MODELS[name] = (stamp, (model, vae))
    while len(_POSE_MODELS) > 1:
        _POSE_MODELS.popitem(last=False)
    return model, vae


def _people_model():
    """ComfyUI's RT-DETR model through its own diffusion model loader, kept while the file stays the same. None when
    the file or the nodes are missing."""
    loader = _core_node("UNETLoader", "load_unet")
    if loader is None or _core_node("RTDETR_detect") is None or folder_paths is None:
        return None
    files = folder_paths.get_filename_list(PEOPLE_FOLDER)
    name = next((f for f in files if os.path.basename(f) == PEOPLE_PREFERRED), None) or next(
        (f for f in files if os.path.basename(f).lower().startswith("rt_detr")), None)
    path = folder_paths.get_full_path(PEOPLE_FOLDER, name) if name else None
    if not path:
        return None
    stamp = (path, os.path.getmtime(path), os.path.getsize(path))
    kept = _PEOPLE_MODELS.get(name)
    if kept is not None and kept[0] == stamp:
        return kept[1]
    model = loader().load_unet(unet_name=name, weight_dtype="default")[0]
    _PEOPLE_MODELS.clear()
    _PEOPLE_MODELS[name] = (stamp, model)
    return model


def _people_boxes(frames):
    """Each person's box in each frame, left to right, so SDPose finds one figure per person. None without the
    person finder: SDPose then reads each whole frame as one person, as before."""
    model = _people_model()
    if model is None:
        logging.warning(NO_PEOPLE_MODEL)
        return None
    found = _core_node("RTDETR_detect").execute(
        model=model, image=frames, threshold=0.5, class_name="person", max_detections=PEOPLE_MAX).result[0]
    return [sorted(boxes or [], key=lambda box: box["x"] + box["width"] / 2) for boxes in found]


def _reference_person(person, pick):
    """The crop of the person Pose for picks in `person` (frames that show them), or None when nobody is found
    there. Kept while the same frames come in, so a loop asks for it once."""
    frames = person[..., :3]
    count = int(frames.shape[0])
    # A hash of the pixels, not their sum: an all-red and an all-blue frame of one size summed the same and got the
    # first clip's person back for the second clip.
    sample = frames[:: max(1, count // 8), ::8, ::8].contiguous().cpu().float().numpy().tobytes()
    key = (tuple(frames.shape), pick, hashlib.sha1(sample).hexdigest())
    if key in _REFERENCES:
        return _REFERENCES[key]
    picked = pose_frame_indices(count, REFERENCE_EVERY)
    boxes = _people_boxes(frames[picked])
    start = pick_start(boxes, pick) if boxes else None
    crop = None if start is None else person_crop(to_picture(frames[picked[start[0]]]), start[1])
    _REFERENCES[key] = crop
    while len(_REFERENCES) > 2:
        _REFERENCES.popitem(last=False)
    return crop


POINT_LENGTH = 48  # tokens for a drawn box's answer: its four corners come first, a label may follow
DESCRIBE_LENGTH = 40  # tokens for the person in words: a short line of their clothes and hair
# A model that takes no pictures; a stop, a memory error or a broken ComfyUI still stops the run
ASK_ERRORS = (TypeError, ValueError, KeyError, AttributeError, IndexError, NotImplementedError)


def _ask(vision, picture, question=QUESTION, length=4):
    """The vision model's answer to `question` about `picture`, read greedily so the same frames get the same answer."""
    generate = _core_node("TextGenerate")
    if generate is None:
        raise RuntimeError(NEEDS_TEXT_GENERATE)
    return generate.execute(clip=vision, prompt=question, max_length=int(length),
                            sampling_mode={"sampling_mode": "off"}, image=to_frame(picture)).result[0]


def _reference_words(vision, crop) -> str:
    """The person in `crop` in a few words (their clothes and hair), asked once for each person picture and vision
    model and shown in the console; empty when the model gives none."""
    key = (hashlib.sha1(crop.tobytes()).hexdigest(), id(vision))
    if key not in _WORDS:
        _WORDS[key] = read_words(_ask(vision, crop, DESCRIBE_QUESTION, DESCRIBE_LENGTH))
        while len(_WORDS) > 4:
            _WORDS.popitem(last=False)
        if _WORDS[key]:
            print(DESCRIBED.format(words=_WORDS[key].encode("ascii", "replace").decode("ascii")))
    return _WORDS[key]


def _find_person(frames, boxes, person, vision, pick, who=""):
    """(frame, box) of the person to follow among the people in `boxes`: the one `who` names, or else the one in
    `person`. False when the vision model says they are not in this clip; None when it cannot tell, and Pose for
    picks by its own rule."""
    if _core_node("TextGenerate") is None:
        raise RuntimeError(NEEDS_TEXT_GENERATE)
    crop, words = None, who
    if not who:
        crop = _reference_person(person, pick)
        if crop is None:
            print(NOBODY_TO_FIND.format(pick=pick))
            return None
        try:  # the person in words, so each clip finds them as typed words do: their picture took look-alikes
            words = _reference_words(vision, crop)
        except ASK_ERRORS as error:
            print(ASK_FAILED.format(error=type(error).__name__, pick=pick))
            return None
    answers, absent = [], False
    for i in ask_frames(boxes, pick):
        shown = shown_boxes(boxes[i])
        people = [boxes[i][j] for j in shown]
        try:
            picture, index = to_picture(frames[i]), None
            if words:  # the model draws its own box round the person named, so no number can sit on someone else
                answer = _ask(vision, fitted(picture), POINT_QUESTION.format(who=words), POINT_LENGTH)
                drawn = read_box(answer)
                if drawn == "none":
                    index = -1
                elif drawn is not None:
                    index = match_box(drawn, people, picture.width, picture.height)
            if index is None:  # no box drawn, or none on a person found: the numbered question
                frame = numbered(picture, people)
                if who:
                    answer = _ask(vision, frame, WHO_QUESTION.format(who=who))
                else:
                    answer = _ask(vision, side_by_side(crop, frame))
                index = read_number(answer, len(shown))
        except ASK_ERRORS as error:
            print(ASK_FAILED.format(error=type(error).__name__, pick=pick))
            return None
        if index is not None and index >= 0:
            print(FOUND.format(number=index + 1, total=len(shown), frame=i))
            return i, boxes[i][shown[index]]
        absent = absent or index == -1
        answers.append(repr(str(answer).strip())[:40])
    if absent:
        return False
    print(UNSURE.format(answers=", ".join(answers) or "no frames", pick=pick))
    return None


def _faces(frames, boxes, model, vae, extract):
    """A FACE_SIZE square picture of the face of the one person boxed on each frame (`boxes`: [box] or [] per frame),
    from SDPose's face points; frames with no box or no face showing give none."""
    keep = [i for i, one in enumerate(boxes) if one]
    if not keep:
        return []
    found = extract.execute(model=model, vae=vae, image=frames[keep], batch_size=16,
                            bboxes=[boxes[i] for i in keep]).result[0]
    height, width, faces = int(frames.shape[1]), int(frames.shape[2]), []
    for i, frame in zip(keep, found):
        ovals = [oval for oval in (face_shape(one) for one in (frame or {}).get("people") or []) if oval]
        square = face_square(ovals[0], width, height) if ovals else None
        if square is not None:
            faces.append(to_picture(frames[i]).crop(square).resize((FACE_SIZE, FACE_SIZE), Image.LANCZOS))
    return faces


def _picture_traits(picture, vision, model, vae, extract):
    """The new person picture's answer to each of FACE_CHECKS (True, False or None), asked about the face of the
    biggest person in it, or the whole picture when no face shows. Asked once for each picture and vision model."""
    image = picture[:1, ..., :3]
    key = (hashlib.sha1(image.detach().cpu().contiguous().numpy().tobytes()).hexdigest(), id(vision))
    if key not in _PICTURE_FACES:
        people = (_people_boxes(image) or [[]])[0]
        biggest = max(people, key=lambda box: box["width"] * box["height"], default=None)
        faces = _faces(image, [[biggest] if biggest else []], model, vae, extract)
        face = faces[0] if faces else fitted(to_picture(image[0]))
        _PICTURE_FACES[key] = tuple(read_yes(_ask(vision, face, question)) for _, question in FACE_CHECKS)
        while len(_PICTURE_FACES) > 4:
            _PICTURE_FACES.popitem(last=False)
    return _PICTURE_FACES[key]


def _face_leak(frames, boxes, pick, vision, new_person, model, vae, extract) -> str:
    """What the face of the person Pose for picks in `frames` has that the new person's picture does not (names
    from FACE_CHECKS joined by "and"), looked at on their first, middle and last frame. Empty when nothing is extra,
    nobody is there or the model cannot answer: the still check's second look, after the person finder found the
    person you replace gone."""
    try:
        wanted = _picture_traits(new_person, vision, model, vae, extract)
        followed = follow_one(boxes, pick)
        shown = [i for i, one in enumerate(followed) if one]
        if not shown or all(has is not False for has in wanted):
            return ""
        looked = {shown[0], shown[len(shown) // 2], shown[-1]}
        faces = _faces(frames, [one if i in looked else [] for i, one in enumerate(followed)], model, vae, extract)
        extra = [name for (name, question), has in zip(FACE_CHECKS, wanted)
                 if has is False and any(read_yes(_ask(vision, face, question)) for face in faces)]
    except ASK_ERRORS as error:
        print(LEAK_UNCHECKED.format(error=type(error).__name__))
        return ""
    return " and ".join(extra)


def _pose_words(video, followed, vision, keypoints=None):
    """How the person is framed and stands or sits on the first frame they are followed on, in a few words for a
    prompt: the framing from their pose points, then the vision model's answer about that frame, the person in a red
    box when others share it. Empty when nobody was followed."""
    generate = _core_node("TextGenerate")
    if generate is None:
        raise RuntimeError(NEEDS_TEXT_GENERATE)
    index, box = 0, None
    if followed is not None:  # None: alone in the clip, so the whole frame is about them
        index = next((i for i, one in enumerate(followed) if one is not None), None)
        if index is None:
            return ""
        box = followed[index]
    framing = framing_phrase(keypoints[index]) if keypoints and index < len(keypoints) else ""
    picture = to_picture(video[index])
    picture = numbered(picture, [box]) if box is not None else picture
    who = "in red box 1" if box is not None else "in this picture"
    try:
        answer = generate.execute(clip=vision, prompt=POSE_WORDS.format(who=who), max_length=60,
                                  sampling_mode={"sampling_mode": "off"}, image=to_frame(picture)).result[0]
    except (TypeError, ValueError, KeyError, AttributeError, IndexError, NotImplementedError) as error:
        print(POSE_WORDS_FAILED.format(error=type(error).__name__))
        answer = ""
    return ", ".join(part for part in (framing, pose_phrase(answer)) if part)


def _no_figures(video):
    return torch.zeros_like(video[..., :3])


def _pose_guide(video, model_name, face_points, hands, every=1, pose_of="everyone", person=None, vision=None, who="",
                new_person=None):
    """(the guide video, the followed person's box per frame or None to redraw everything, found, the pose points per
    frame). Found is False when Pose for picks one person and they are not in the clip, or nobody is; with
    new_person, it stays on when the face there has a beard, a hat or glasses the new_person picture does not."""
    extract = _core_node("SDPoseKeypointExtractor")
    draw = _core_node("SDPoseDrawKeypoints")
    if extract is None or draw is None:
        raise RuntimeError(NEEDS_NEWER)
    if pose_of != "everyone" and _people_model() is None:  # never fall back to redrawing everyone without saying so
        raise FileNotFoundError(NO_PEOPLE_FOR_POSE_OF)
    model, vae = _pose_model(model_name)
    frames = video[..., :3]
    picked = pose_frame_indices(frames.shape[0], every)
    if len(picked) < frames.shape[0]:
        frames = frames[picked]
    boxes = _people_boxes(frames)
    followed = None
    if boxes is None:
        found = extract.execute(model=model, vae=vae, image=frames, batch_size=16).result[0]
    elif pose_of == "everyone":  # a frame with no box is read whole by SDPose itself
        found = extract.execute(model=model, vae=vae, image=frames, batch_size=16, bboxes=boxes).result[0]
    else:  # one person: frames where they are not found get no figure at all
        pick = pose_of.split()[0]
        if not any(boxes):  # nobody to replace: redrawing the whole picture would make people up
            print(NOBODY)
            return _no_figures(video), None, False, None
        start = None
        if vision is not None and (who or person is not None):
            start = _find_person(frames, boxes, person, vision, pick, who)
            if start is False:
                leak = "" if new_person is None else _face_leak(frames, boxes, pick, vision, new_person, model, vae,
                                                                extract)
                if not leak:
                    print(NOT_HERE)
                    return _no_figures(video), None, False, None
                print(LEAKED.format(what=leak))
                start = None
        others = someone_else(boxes)
        boxes = follow_one(boxes, pick, start=start)
        # Alone in the clip there is nobody to keep: the whole picture is drawn anew around them, as with everyone.
        followed = fill_boxes(boxes, picked, video.shape[0]) if others else None
        keep = [i for i, one in enumerate(boxes) if one and not one[0].get("held")]
        some = extract.execute(model=model, vae=vae, image=frames[keep], batch_size=16,
                               bboxes=[boxes[i] for i in keep]).result[0] if keep else []
        empty = {"canvas_width": int(frames.shape[2]), "canvas_height": int(frames.shape[1]), "people": []}
        found = [dict(empty) for _ in boxes]
        for i, frame in zip(keep, some):
            found[i] = frame
    keypoints = fill_pose_frames(found, picked, video.shape[0])
    guide = draw.execute(
        keypoints=keypoints, draw_body=True, draw_hands=bool(hands), draw_face=bool(face_points), draw_feet=True,
        stick_width=4, face_point_size=3, score_threshold=0.3, draw_head=True,
    ).result[0]
    return guide, followed, True, keypoints


def _redraw_area(followed, height, width):
    """1 inside the followed person's grown box on each frame (the part H3 draws anew), 0 elsewhere (the part it is
    told to keep from the clip). None when nobody was followed."""
    if not followed or all(box is None for box in followed):
        return None
    area = torch.zeros(len(followed), int(height), int(width), dtype=torch.float32)
    for i, box in enumerate(followed):
        x0, y0, x1, y1 = grow_box(box, width, height)
        area[i, y0:y1, x0:x1] = 1.0
    return area


def _face_area(keypoints, height, width):
    """1 inside each frame's face oval (face_track: the followed person's face, or every face with everyone), 0
    elsewhere, at the clip's size. One empty frame when there are no pose points."""
    if not keypoints:
        return torch.zeros(1, int(height), int(width), dtype=torch.float32)
    area = torch.zeros(len(keypoints), int(height), int(width), dtype=torch.float32)
    for i, ovals in enumerate(face_track(keypoints)):
        for cx, cy, rx, ry in ovals:
            x0, x1 = max(0, int(cx - rx)), min(int(width), int(cx + rx) + 2)
            y0, y1 = max(0, int(cy - ry)), min(int(height), int(cy + ry) + 2)
            if x0 >= x1 or y0 >= y1:
                continue
            ys = (torch.arange(y0, y1, dtype=torch.float32) + 0.5 - cy) / ry
            xs = (torch.arange(x0, x1, dtype=torch.float32) + 0.5 - cx) / rx
            inside = (ys[:, None] ** 2 + xs[None, :] ** 2) <= 1.0
            area[i, y0:y1, x0:x1] = torch.maximum(area[i, y0:y1, x0:x1], inside.float())
    return area


def _edge_guide(video):
    canny = _core_node("Canny")
    if canny is None:
        raise RuntimeError(NEEDS_NEWER)
    return canny.execute(image=video[..., :3], low_threshold=0.4, high_threshold=0.8).result[0]


def _patch_class():
    """ComfyUI's own H3 Fun ControlNet patch, with the strength read per frame from the graph."""
    try:
        from comfy_extras.nodes_minimax_h3 import MiniMaxH3FunControlPatch
    except ImportError as error:  # pragma: no cover - old ComfyUI
        raise RuntimeError(NEEDS_NEWER) from error

    class FrameWeightedPatch(MiniMaxH3FunControlPatch):
        """Scales the ControlNet's push on each video frame by the strength graph.

        ComfyUI's patch adds the ControlNet's output, times the strength, onto
        the video rows after each control block. Here that output is first
        multiplied by one weight per latent step, so the graph can lower or
        raise the guide over the video's time. Sound rows stay as ComfyUI
        leaves them."""

        def __init__(self, *args, curve="", **kwargs):
            super().__init__(*args, **kwargs)
            self.curve = curve
            self._rows = {}

        def _row_weights(self, layout, device, dtype):
            key = (layout.signature, device, dtype)
            if key not in self._rows:
                weights = None
                video = [seg for seg in layout.segments if seg[2] == "video"]
                steps = int(layout.signature[1])
                per_step = step_weights(self.curve, steps)
                if video and per_step is not None:
                    start, stop, _ = video[-1]
                    rows_per_step = (stop - start) // steps
                    weights = torch.ones(layout.seq_len, device=device, dtype=dtype)
                    weights[start:stop] = torch.tensor(per_step, device=device, dtype=dtype).repeat_interleave(rows_per_step)
                self._rows[key] = weights
            return self._rows[key]

        def after_block(self, block_index, args, out):
            if not self.active or not self.curve:
                return super().after_block(block_index, args, out)
            inner = self.model_patch.model
            original = inner.step
            layout = args["layout"]

            def weighted(*step_args, **step_kwargs):
                stream, skip = original(*step_args, **step_kwargs)
                weights = self._row_weights(layout, skip.device, skip.dtype)
                if weights is None:
                    return stream, skip
                if skip.shape[0] == weights.shape[0]:
                    return stream, skip * weights.view(-1, *([1] * (skip.ndim - 1)))
                if skip.ndim >= 2 and skip.shape[1] == weights.shape[0]:
                    return stream, skip * weights.view(1, -1, *([1] * (skip.ndim - 2)))
                return stream, skip

            had_own = "step" in vars(inner)
            inner.step = weighted
            try:
                return super().after_block(block_index, args, out)
            finally:
                if had_own:
                    inner.step = original
                else:
                    del inner.step

        def cleanup(self):
            self._rows = {}
            super().cleanup()

    return FrameWeightedPatch


def _blank():
    return torch.zeros((1, 64, 64, 3), dtype=torch.float32)


class AusBossVideoControlNet:
    CATEGORY = "🆎 AusBoss/Video"
    DESCRIPTION = (
        "Makes a MiniMax H3 video copy the body moves of a clip you already "
        "have, through the H3 Fun ControlNet. Wire it on the model, before the "
        "sampler, and give it the clip. Guide by pose follows the people's "
        "poses; edges follows outlines; own uses a guide video you wire in "
        "(depth, scribble, anything you made elsewhere). Normal strength suits "
        "most clips. Under Advanced, a graph sets the strength over the "
        "video's time, and you choose how many of the steps it guides. The "
        "guide output shows the video it followed. For a swap in a clip with "
        "cuts, wire in the person and a vision model: each clip then follows "
        "that same person, and found is off when they are not in it."
    )
    SEARCH_ALIASES = [
        "controlnet",
        "video controlnet",
        "fun controlnet",
        "pose control",
        "h3 controlnet",
        "motion control",
        "person swap timing",
        "h3",
        "ausboss",
    ]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": ("MODEL", {"tooltip": "The MiniMax H3 video model, before the sampler."}),
                "model_patch": (
                    "MODEL_PATCH",
                    {"tooltip": "The H3 Fun ControlNet, from Load Model Patch or any loader that gives a model patch."},
                ),
                "vae": ("VAE", {"tooltip": "The MiniMax H3 video VAE."}),
                "video": ("IMAGE", {"tooltip": "The clip whose moves the new video should copy, as frames at 24 fps."}),
                "guide_by": (
                    list(GUIDES),
                    {
                        "default": "pose",
                        "tooltip": "What to follow. Pose: the people's poses (best for person swaps). Edges: outlines, "
                        "which also keep the old shapes. Own: the guide video you wire in. Off changes nothing.",
                    },
                ),
                "strength": (
                    list(STRENGTHS),
                    {
                        "default": "normal",
                        "tooltip": "How hard it pushes. Normal suits most clips. Strong follows tighter but can bring "
                        "back the original person's look. Custom shows the number.",
                    },
                ),
            },
            "optional": {
                "custom_strength": (
                    "FLOAT",
                    {
                        "default": 1.0,
                        "min": 0.0,
                        "max": 3.0,
                        "step": 0.01,
                        "tooltip": "Used when Strength is custom. 1.0 = normal; 0 = off.",
                    },
                ),
                "guide_steps": (
                    "INT",
                    {
                        "default": 40,
                        "min": 1,
                        "max": 100,
                        "step": 1,
                        "tooltip": "Guides the first part of the steps only, where the moves are decided. 40% keeps the "
                        "timing and leaves the new person's look free; 100% guides every step.",
                    },
                ),
                "curve": (
                    "STRING",
                    {
                        "default": FLAT,
                        "tooltip": "Strength over the video, from its first frame to its last, as [place, value] "
                        "points from 0 to 1. Drawn on the node under Advanced. Flat at 1 = the same strength "
                        "all the way.",
                    },
                ),
                "face_points": (
                    "BOOLEAN",
                    {
                        "default": False,
                        "tooltip": "Pose only: draw the face's points too. Off lets the new person keep their own face.",
                    },
                ),
                "hands": ("BOOLEAN", {"default": True, "tooltip": "Pose only: draw the fingers."}),
                "pose_model": (pose_models(), {"tooltip": "Pose only: the SDPose model in models/checkpoints."}),
                "guide_video": (
                    "IMAGE",
                    {"tooltip": "Used when Guide by is own: a guide video you made elsewhere, such as a depth video."},
                ),
                "pose_every": (
                    "INT",
                    {
                        "default": 1,
                        "min": 1,
                        "max": 4,
                        "step": 1,
                        "tooltip": "Pose only: find the pose on every Nth frame and move the figure smoothly in between. "
                        "2 finds poses about twice as fast.",
                    },
                ),
                "pose_of": (
                    list(POSE_OF),
                    {
                        "default": "everyone",
                        "tooltip": "Pose only: whose moves to guide. For a person swap, pick the person being replaced: "
                        "the other people in your clip are kept as they are.",
                    },
                ),
                "person": (
                    "IMAGE",
                    {
                        "tooltip": "Pose for one person: frames that show the person to replace, such as the start of "
                        "your clip. Pose for picks them there; with a vision model, each clip then finds that same "
                        "person, even after a cut.",
                    },
                ),
                "vision_model": (
                    "CLIP",
                    {
                        "tooltip": "A vision model such as Qwen3-VL 8B (from Load CLIP) that tells people apart. With "
                        "person wired, it finds that person in this clip, or finds they are not in it.",
                    },
                ),
                "who": (
                    "STRING",
                    {
                        "forceInput": True,
                        "tooltip": "Pose for one person, with a vision model: who goes, in words, such as H3 Prompt "
                        "Writer's who_goes. Each clip then finds the person these words name, in place of the one in "
                        "person. Empty: person picks as before.",
                    },
                ),
                "new_person": (
                    "IMAGE",
                    {
                        "tooltip": "For a check of a made still, with person and a vision model: the picture of the "
                        "person who comes in. When the person you replace is gone, found still turns on if the face "
                        "here has a beard, a hat or glasses this picture does not, so the still can be made again.",
                    },
                ),
            },
        }

    RETURN_TYPES = ("MODEL", "IMAGE", "BOOLEAN", "STRING", "MASK")
    RETURN_NAMES = ("model", "guide", "found", "pose", "face")
    OUTPUT_TOOLTIPS = (
        "The model with the ControlNet on it, for the sampler.",
        "The guide video it follows (pose figures, edges or your own), so you can see what it saw.",
        "Off when Pose for picks one person and they are not in this clip, or nobody is: use your clip as it is "
        "there (a Switch), and the video model never runs. With new_person, on also when the face here has a beard, "
        "a hat or glasses that picture does not.",
        "With a vision model and Pose for on one person: how much of that person the first frame shows and how they "
        "stand or sit, in a few words for a prompt. Empty otherwise.",
        "With Pose: the face of the person it follows (everyone's with everyone), on every frame of your clip, for a "
        "face pass with Crop For Inpaint and Stitch Inpaint. Empty with edges, own or nobody found.",
    )
    FUNCTION = "apply"

    def apply(self, model, model_patch, vae, video, guide_by, strength, custom_strength=1.0, guide_steps=40,
              curve=FLAT, face_points=False, hands=True, pose_model=POSE_PREFERRED, guide_video=None, pose_every=1,
              pose_of="everyone", person=None, vision_model=None, who="", new_person=None):
        amount = 0.0 if guide_by == "off" else level_strength(strength, custom_strength)
        if amount <= 0:
            return (model, _blank(), True, "", _face_area(None, video.shape[1], video.shape[2]))
        area = None
        found = True
        words = ""
        keypoints = None
        if guide_by == "pose":
            guide, followed, found, keypoints = _pose_guide(video, pose_model, face_points, hands, pose_every,
                                                            pose_of, person, vision_model,
                                                            who=" ".join(str(who or "").split()),
                                                            new_person=new_person)
            if found:
                area = _redraw_area(followed, video.shape[1], video.shape[2])
                if vision_model is not None and pose_of != "everyone":
                    words = _pose_words(video, followed, vision_model, keypoints)
            else:  # nothing to redraw: told to keep all of the clip, for a graph that runs the model anyway
                area = torch.zeros(video.shape[0], video.shape[1], video.shape[2], dtype=torch.float32)
        elif guide_by == "edges":
            guide = _edge_guide(video)
        elif guide_by == "own":
            if guide_video is None:
                raise ValueError(NO_OWN_GUIDE)
            guide = guide_video[..., :3]
        else:
            raise ValueError(f"Video ControlNet: unknown guide {guide_by!r}.")
        # Read the graph now so a bad value fails before the sampler starts.
        try:
            flat = step_weights(curve, 5) is None
        except ValueError as error:
            raise ValueError(str(error).replace("Strength Curve:", "Video ControlNet, strength graph:")) from None
        patched = model.clone()
        sampling = model.get_model_object("model_sampling")
        patch = _patch_class()(
            model_patch,
            vae,
            guide[..., :3].movedim(-1, 1),
            area,  # with one person picked: redraw their area, keep the rest of the clip as it is
            None if area is None else video[..., :3].movedim(-1, 1),
            float(amount),
            float(sampling.percent_to_sigma(0.0)),
            float(sampling.percent_to_sigma(end_percent(guide_steps))),
            curve="" if flat else str(curve),
        )
        patch.register(patched)
        face = _face_area(keypoints if guide_by == "pose" and found else None, video.shape[1], video.shape[2])
        return (patched, guide, bool(found), words, face)


NODE_CLASS_MAPPINGS = {"AUSBOSS_NODES_VideoControlNet": AusBossVideoControlNet}
NODE_DISPLAY_NAME_MAPPINGS = {"AUSBOSS_NODES_VideoControlNet": "Video ControlNet 🆎"}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
