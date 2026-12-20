from __future__ import annotations

from pathlib import Path
import sys
import unittest

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from nodes import node_h3_prompt_writer as writer  # noqa: E402
from nodes._h3_cast_helpers import DESCRIBE_WHO_GOES, VIDEO_JOBS  # noqa: E402
from nodes._h3_face_job import DESCRIBE_FACE, FACE, face_wording  # noqa: E402
from nodes._h3_prompt_helpers import write_prompt  # noqa: E402
from nodes.node_h3_prompt_writer import AusBossH3PromptWriter  # noqa: E402

PICTURE = torch.zeros(1, 8, 8, 3)
CLIP = torch.zeros(40, 8, 8, 3)

# The three lines of the arm he rated best on the face crops (start 0.97 + expression lines, 2026-12-14).
NOT_TRANSFERRED = "The background, the lighting and the facial expression of <Picture 1> are not transferred."
KEPT = ("keep the original person's facial expression, mouth movement and eye direction in every frame; "
        "change only whose face it is.")
SAME = ("<Subject 2> makes exactly the facial expressions of the original performance: the mouth opens and closes at "
        "the same moments and in the same shape, and the eyes look the same way. The expression shown in <Picture 1> "
        "is not used.")


class Asked:
    """A stand-in for the model on clip: records each question and answers from a table."""

    def __init__(self, answers):
        self.answers, self.questions = answers, []

    def __enter__(self):
        self.real = writer.model_asker
        writer.model_asker = lambda clip, image: (lambda question, longest: self.questions.append(question) or self.answers[question])
        return self

    def __exit__(self, *_):
        writer.model_asker = self.real


class FaceJobTests(unittest.TestCase):
    def setUp(self):
        self.node = AusBossH3PromptWriter()

    def test_the_face_and_hair_job_brings_the_hair(self):
        from nodes._h3_face_job import face_wording
        swap = ("@1 is the person in <Picture 1>, with the same face, hair and clothes. change only the person. "
                "@1 has the face, hair and clothes of the person in <Picture 1>")
        face, hair = face_wording(swap, 1), face_wording(swap, 1, hair=True)
        self.assertIn("The hair and clothes of the original person stay.", face)
        self.assertIn("with the same face and hair. The clothes of the original person stay.", hair)
        self.assertIn("has the face and hair of the person in <Picture 1>", hair)
        self.assertIn("change only whose face and hair it is.", hair)
        self.assertNotIn("hair and clothes of the original", hair)

    def test_the_job_is_added_at_the_end(self):
        # Saved workflows keep the video job by name; the older choices keep their places.
        self.assertEqual(VIDEO_JOBS[:5], ("copy its moves", "swap the person", "keep going", "new voice", "change something"))
        self.assertEqual(VIDEO_JOBS[5:], (FACE, "swap the face and hair"))
        listed = AusBossH3PromptWriter.INPUT_TYPES()["optional"]["video_job"][0]
        self.assertEqual(listed[-2:], [FACE, "swap the face and hair"])

    def test_one_picture_writes_the_expression_lines(self):
        answers = {DESCRIBE_WHO_GOES: "The man in the grey hoodie.", DESCRIBE_FACE: "A man with round dark-rimmed glasses."}
        with Asked(answers) as asked:
            text = self.node.write("", 6, clip=object(), picture_1=PICTURE, video=CLIP, video_job=FACE)[0]
        # The face is described, never the hair or clothes: the crop keeps the clip's own.
        self.assertEqual(asked.questions, [DESCRIBE_WHO_GOES, DESCRIBE_FACE])
        self.assertIn("a man with round dark-rimmed glasses", text)
        self.assertIn(NOT_TRANSFERRED, text)
        self.assertIn(KEPT, text)
        self.assertIn(SAME, text)
        self.assertNotIn("change only the person.", text)
        self.assertNotIn("<Subject 3>", text)
        # The new sentence sits right after the one about following the original performance.
        self.assertIn("follows the same route, movements, timing and pace. " + SAME, text)

    def test_more_pictures_are_the_same_person(self):
        # Their own jobs are not used: every picture is the new face.
        out = self.node.write("", 6, picture_1=PICTURE, picture_2=PICTURE + 0.1, picture_3=PICTURE + 0.2, picture_4=PICTURE + 0.3,
                              video=CLIP, video_job=FACE, job_2="place", job_3="style", job_4="thing")
        text = out[0]
        every = "<Picture 1>, <Picture 2>, <Picture 3> and <Picture 4>"
        self.assertIn(f"is the one person shown in {every}, 4 pictures of the same person from different sides", text)
        self.assertIn(f"has the face of the person in {every}", text)
        self.assertIn("The expressions shown in the pictures are not used.", text)
        self.assertNotIn("<Subject 3>", text)
        for job in ("place", "style", "thing"):
            self.assertNotIn(f"the {job} in", text)
        # The pictures go to H3 in order, so each label is the picture it names.
        for slot in range(1, 5):
            self.assertTrue(torch.equal(out[slot], PICTURE + 0.1 * (slot - 1)))

    def test_no_model_names_the_face_only(self):
        text = self.node.write("", 6, picture_1=PICTURE, video=CLIP, video_job=FACE)[0]
        self.assertIn("has the face of the person in <Picture 1>", text)
        self.assertNotIn("hair and clothes of the person in", text)
        self.assertIn(SAME, text)

    def test_it_keeps_the_clips_length_and_sound(self):
        sound = {"waveform": torch.zeros(1, 1, 16000 * 2), "sample_rate": 16000}
        out = self.node.write("", 12, picture_1=PICTURE, video=CLIP, video_sound=sound, video_job=FACE, clip_sound=True,
                              music="soft piano")
        swap = self.node.write("", 12, picture_1=PICTURE, video=CLIP, video_sound=sound, video_job="swap the person",
                               clip_sound=True, music="soft piano")
        self.assertEqual(out[10], swap[10])  # frames: the clip's, not 12 seconds
        self.assertEqual(out[13], True)  # keeps the clip's sound
        self.assertIn("non_diegetic_music:\nN/A", out[0])
        self.assertIn("The original sound of <Video 1> continues throughout.", out[0])

    def test_without_a_video_it_writes_no_swap(self):
        text = self.node.write("@1 waves.", 6, picture_1=PICTURE, video_job=FACE)[0]
        self.assertNotIn("<Video 1>", text)
        self.assertNotIn("original performance", text)

    def test_every_sentence_it_rewords_is_still_written_by_the_swap(self):
        # The face wording replaces sentences the person swap writes. If the swap's wording moves, this fails
        # instead of the face job quietly losing a line.
        from nodes._h3_face_job import face_jobs
        jobs = face_jobs({1: PICTURE})
        typed = write_prompt("Replace the man with @1.", seconds=6, jobs=jobs, video="swap the person")
        looked = write_prompt("Replace the man with @1.\n@1 looks like a man with a beard", seconds=6, jobs=jobs,
                              video="swap the person")
        for old in ("The background and lighting of <Picture 1> are not transferred.", "has the defined appearance from <Picture 1>"):
            self.assertIn(old, looked)
        for old in ("change only the person.", "has the face, hair and clothes of the person in <Picture 1>",
                    "is the person in <Picture 1>, with the same face", "follows the same route, movements, timing and pace. ",
                    "the background of <Picture 1> is not transferred"):
            self.assertIn(old, typed)
        for one, text in ((1, typed), (3, typed), (1, looked), (3, looked)):
            worded = face_wording(text, one)
            self.assertNotIn("change only the person.", worded)
            self.assertNotIn("hair and clothes of the person in", worded)
            self.assertNotIn("The background and lighting of <Picture 1>", worded)
            self.assertEqual(worded.count("makes exactly the facial expressions"), 1)


if __name__ == "__main__":
    unittest.main()
