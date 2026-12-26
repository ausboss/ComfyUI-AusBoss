"""How H3 Prompt Writer reads a swap's typed lines: who goes, how each new person looks, and what it did not use.

Each row is a way people really type a swap. Before the reader, about a third of these lost words without a word
to the user, or put the new person's description where the person who goes belongs.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nodes._h3_swap_reader import read_swap, sentences

ONE = {1: "person"}
TWO = {1: "person", 2: "person"}
THREE = {1: "person", 2: "person", 3: "person"}

# (typed, jobs, who goes by slot, words each slot's look must hold, words the not-used list must hold)
ROWS = [
    ("Replace the man in red with @1", ONE, {1: "the man in red"}, {}, []),
    ("swap the guy on the left for @1", ONE, {1: "the guy on the left"}, {}, []),
    ("the guy on the left (@1)", ONE, {1: "the guy on the left"}, {}, []),
    ("@1 replaces the guy on the left", ONE, {1: "the guy on the left"}, {}, []),
    ("@1 is the new guy, replacing the old bartender", ONE, {1: "the old bartender"}, {}, []),
    ("Elon is @1, he replaces the man at the counter", ONE, {1: "the man at the counter"}, {}, []),
    ("Elon is @1 and he replaces the man at the counter", ONE, {1: "the man at the counter"}, {}, []),
    ("put @1 in place of the dancer in the back", ONE, {1: "the dancer in the back"}, {}, []),
    ("Replace the man in red with @1, a guy with a beard and glasses", ONE, {1: "the man in red"}, {1: "a guy with a beard and glasses"}, []),
    ("Replace the man in red with @1 who has a beard", ONE, {1: "the man in red"}, {1: "a beard"}, []),
    ("replace the man in red with @1 (bearded, glasses)", ONE, {1: "the man in red"}, {1: "bearded, glasses"}, []),
    ("replace the singer with @1. @1 is a tall woman with red hair.", ONE, {1: "the singer"}, {1: "a tall woman with red hair"}, []),
    ("replace the singer with @1. she has red hair", ONE, {1: "the singer"}, {1: "red hair"}, []),
    ("replace the singer with @1\nshe has red hair", ONE, {1: "the singer"}, {1: "red hair"}, []),
    ("replace the singer with @1, wearing a black suit", ONE, {1: "the singer"}, {1: "a black suit"}, []),
    ("replace the singer with @1 in a black suit", ONE, {1: "the singer"}, {1: "a black suit"}, []),
    ("replace the singer with @1\n@1 wears a black suit", ONE, {1: "the singer"}, {1: "a black suit"}, []),
    ("replace the man in the clip with @1's face", ONE, {1: "the man"}, {}, []),
    ("the barista is replaced by @1, a woman in her 40s with short grey hair", ONE, {1: "the barista"}, {1: "short grey hair"}, []),
    ("Replace the man on the left, who is wearing a hat, with @1", ONE, {1: "the man on the left, who is wearing a hat"}, {}, []),
    ("replace the woman who is walking with @1", ONE, {1: "the woman who is walking"}, {}, []),
    ("@1 replaces the man, and the camera zooms in", ONE, {1: "the man"}, {}, ["the camera zooms in"]),
    ("@1 replaces the man; the camera zooms in at 3s", ONE, {1: "the man"}, {}, ["the camera zooms in"]),
    ('replace the man with @1, a guy with a beard. he says "hi there"', ONE, {1: "the man"}, {1: "a guy with a beard"}, []),
    ('Replace the man with @1, a guy with a beard, and he says "hi there"', ONE, {1: "the man"}, {1: "a guy with a beard"}, []),
    ('replace the man at the counter with @1 and have him say "i\'ll take two"', ONE, {1: "the man at the counter"}, {}, []),
    ("replace the man with @1 (a tall woman)", ONE, {1: "the man"}, {1: "a tall woman"}, []),
    ("@1 is Elon, a man with a beard, and he replaces the man at the counter", ONE, {1: "the man at the counter"}, {1: "a man with a beard"}, []),
    ("Elon (@1) replaces the man at the counter", ONE, {1: "the man at the counter"}, {}, []),
    ("replace the man at the counter with Elon (@1)", ONE, {1: "the man at the counter"}, {}, []),
    ("replace the man at the counter with Elon, @1", ONE, {1: "the man at the counter"}, {}, []),
    ("REPLACE THE MAN WITH @1. @1 LOOKS LIKE A TALL WOMAN", ONE, {1: "THE MAN"}, {1: "A TALL WOMAN"}, []),
    ("replace the man with @1. make the background a beach", ONE, {1: "the man"}, {}, ["make the background a beach"]),
    ("replace the man with @1 and make her smile", ONE, {1: "the man"}, {}, ["make her smile"]),
    ("replace the man with @1 and add a hat", ONE, {1: "the man"}, {}, ["add a hat"]),
    ("replace the man with @1. she is happy", ONE, {1: "the man"}, {}, ["she is happy"]),
    ("replace Mr. Smith with @1", ONE, {1: "Mr. Smith"}, {}, []),
    ("@1 dances", ONE, {}, {}, ["@1 dances"]),
    ("Swap him out for @1", ONE, {}, {}, []),
    ("The man in front is replaced by @1, a 3D animated game character with a blue body suit, brown hair tied in buns.", ONE,
     {1: "the man in front"}, {1: "a 3D animated game character with a blue body suit, brown hair tied in buns"}, []),
    ("replace the singer with @1. keep the clip's clothes", ONE, {1: "the singer"}, {}, []),
    ("the man in the hat", ONE, {1: "the man in the hat"}, {}, []),
    ("Replace the woman's face with the face of @1", ONE, {1: "the woman"}, {}, []),
    ("swap the man's head for the head of @1", ONE, {1: "the man"}, {}, []),
    # Two or three people.
    ("@1 replaces the man on the left, @2 replaces the woman on the right", TWO, {1: "the man on the left", 2: "the woman on the right"}, {}, []),
    ("@1 the man on the left. @2 the woman in red.", TWO, {1: "the man on the left", 2: "the woman in red"}, {}, []),
    ("replace the man with @1 and the woman with @2", TWO, {1: "the man", 2: "the woman"}, {}, []),
    ("replace the man with @1 and replace the woman with @2", TWO, {1: "the man", 2: "the woman"}, {}, []),
    ("Replace the man in red with @1 and the girl in blue with @2", TWO, {1: "the man in red", 2: "the girl in blue"}, {}, []),
    ("swap @1 for the guy on the left and @2 for the girl on the right", TWO, {1: "the guy on the left", 2: "the girl on the right"}, {}, []),
    ("@1 is Elon, he replaces the man on the left. @2 is Dario, he replaces the woman on the right", TWO,
     {1: "the man on the left", 2: "the woman on the right"}, {}, []),
    ("the guy on the left (@1) and the guy on the right (@2)", TWO, {1: "the guy on the left", 2: "the guy on the right"}, {}, []),
    ("the guy on the left is @1, the guy on the right is @2", TWO, {1: "the guy on the left", 2: "the guy on the right"}, {}, []),
    ("left guy -> @1, right guy -> @2", TWO, {1: "left guy", 2: "right guy"}, {}, []),
    ("@1: the man on the left\n@2: the woman on the right", TWO, {1: "the man on the left", 2: "the woman on the right"}, {}, []),
    ("replace the man on the left with @1, a bearded man. replace the woman on the right with @2, a girl with pigtails", TWO,
     {1: "the man on the left", 2: "the woman on the right"}, {1: "a bearded man", 2: "a girl with pigtails"}, []),
    ("@1, a bearded man, replaces the one on the left. @2, a girl with pigtails, replaces the one on the right.", TWO,
     {1: "the one on the left", 2: "the one on the right"}, {1: "a bearded man", 2: "a girl with pigtails"}, []),
    ("@1 looks like a bearded man\n@2 looks like a girl with pigtails\nswap the left person for @1 and the right person for @2", TWO,
     {1: "the left person", 2: "the right person"}, {1: "a bearded man", 2: "a girl with pigtails"}, []),
    ("both people are replaced, @1 on the left and @2 on the right", TWO, {1: "the person on the left", 2: "the person on the right"}, {}, []),
    ('@1 replaces the man on the left and says "hello". @2 replaces the woman on the right and says "hi"', TWO,
     {1: "the man on the left", 2: "the woman on the right"}, {}, []),
    ("the woman on the right is replaced by @2 and the man on the left is replaced by @1", TWO,
     {1: "the man on the left", 2: "the woman on the right"}, {}, []),
    ("replace the man with @2 and the woman with @1", TWO, {1: "the woman", 2: "the man"}, {}, []),
    ("@2 replaces the man and @1 replaces the woman", TWO, {1: "the woman", 2: "the man"}, {}, []),
    ("@1 replaces the man on the left and @2 the woman on the right", TWO, {1: "the man on the left", 2: "the woman on the right"}, {}, []),
    ("@1 (bearded man) replaces the man on the left, @2 (girl with pigtails) replaces the woman on the right", TWO,
     {1: "the man on the left", 2: "the woman on the right"}, {1: "bearded man", 2: "girl with pigtails"}, []),
    ("Elon is @1, Dario is @2. Elon replaces the man on the left and Dario the woman on the right.", TWO,
     {1: "the man on the left", 2: "the woman on the right"}, {}, []),
    ("the man on the left becomes @1 and the woman on the right becomes @2", TWO, {1: "the man on the left", 2: "the woman on the right"}, {}, []),
    ("@1 replaces Mr. Smith. @2 replaces Dr. Jones.", TWO, {1: "Mr. Smith", 2: "Dr. Jones"}, {}, []),
    ("The young man in the grey cardigan with headphones on the left is replaced by @1, a cartoon 3D wooden log character with big eyes.\n"
     "The young woman with dark bangs in the white blouse on the right is replaced by @2, a young woman with long red hair.", TWO,
     {1: "the young man in the grey cardigan with headphones on the left", 2: "the young woman with dark bangs in the white blouse on the right"},
     {1: "a cartoon 3D wooden log character with big eyes", 2: "a young woman with long red hair"}, []),
    ("the man on the left\nthe woman on the right", TWO, {1: "the man on the left", 2: "the woman on the right"}, {}, []),
    ("@1 replaces the man at the bar, @2 replaces the woman, and @3 replaces the kid", THREE,
     {1: "the man at the bar", 2: "the woman", 3: "the kid"}, {}, []),
]


class SwapReaderTests(unittest.TestCase):
    def test_each_way_people_type_a_swap(self):
        for typed, jobs, goes, looks, unused in ROWS:
            with self.subTest(typed=typed):
                read = read_swap(typed, jobs)
                self.assertEqual({slot: who.lower() for slot, who in read.goes.items()},
                                 {slot: who.lower() for slot, who in goes.items()}, "who goes")
                for slot, words in looks.items():
                    self.assertIn(words.lower(), read.descriptions.get(slot, "").lower(), f"how @{slot} looks")
                self.assertEqual(set(read.descriptions) - set(looks), set(), "a look nobody typed")
                said = " | ".join(read.unused).lower()
                for words in unused:
                    self.assertIn(words.lower(), said, "not used")
                if not unused:
                    self.assertEqual(read.unused, [], "words left over")

    def test_clothes_after_and_are_worn_not_part_of_the_look(self):
        for typed in ("@1 has short red hair and wears a leather jacket.", "@1 is a man with short red hair and is wearing a leather jacket."):
            with self.subTest(typed=typed):
                read = read_swap("Replace the man with @1. " + typed, ONE)
                self.assertEqual(read.wears.get(1), ["a leather jacket"])
                self.assertNotIn("wear", " ".join(read.looks.get(1, [])))
                self.assertEqual(read.unused, [])

    def test_an_ask_after_a_quoted_line_is_its_own_sentence(self):
        read = read_swap('Replace the man with @1. @1 says "Thank you, Mario!" Make the camera spin around her.', ONE)
        self.assertEqual(read.unused, ["Make the camera spin around her"])
        self.assertEqual(sentences('@1 says "Hi." Then she waves.'), ['@1 says "Hi."', "Then she waves."])

    def test_a_looks_line_for_a_picture_that_is_not_connected_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "Picture 2 is not connected"):
            read_swap("@2 looks like a pilot", ONE)

    def test_a_picture_described_twice_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "once"):
            read_swap("@1 looks like a pilot\n@1 looks like a chef", ONE)

    def test_spoken_words_are_never_listed_as_not_used(self):
        read = read_swap('replace the barista with @1. 2s: "coffee is ready"', ONE)
        self.assertEqual(read.unused, [])
        self.assertEqual(read.goes, {1: "the barista"})




class ReportTests(unittest.TestCase):
    """The node's report shows what was read, from the same reading the prompt uses."""

    def test_a_line_about_the_place_is_not_who_goes(self):
        for typed in ("The background is a beach.", "The whole room looks dark", "The sky should be pink."):
            with self.subTest(typed=typed):
                read = read_swap(typed, ONE)
                self.assertEqual(read.goes, {})
                self.assertEqual(read.carried, [typed.rstrip(".")])
        # Named by where they are, a person still goes.
        for typed in ("the background dancer", "the man in the background", "the woman by the room's door"):
            with self.subTest(typed=typed):
                self.assertEqual(list(read_swap(typed, ONE).goes), [1])

    def report(self, text, jobs):
        from nodes._h3_script_helpers import script_report
        return script_report(text, 6.0, jobs, "swap the person")["read"]

    def test_the_report_says_who_goes_and_how_they_look(self):
        read = self.report("The man in front is replaced by @1, a game character with a blue suit.", ONE)
        self.assertEqual(read["people"], [{"slot": 1, "goes": "the man in front", "looks": "a game character with a blue suit", "named": True}])
        self.assertEqual(read["unused"], [])

    def test_the_report_says_when_nobody_was_named(self):
        read = self.report("", TWO)
        self.assertEqual([person["goes"] for person in read["people"]], ["the person on the left", "the person on the right"])
        self.assertEqual([person["named"] for person in read["people"]], [False, False])
        self.assertEqual(read["people"][0]["looks"], "")

    def test_the_report_lists_only_words_the_prompt_leaves_out(self):
        # "make her smile" is written into the prompt, so the report no longer calls it unused.
        read = self.report("replace the man with @1 and make her smile", ONE)
        self.assertEqual(read["unused"], [])
        # A second description of a picture that has a looks like line cannot be used, and stays listed.
        read = self.report("replace the man with @1\n@1 looks like a tall woman\n@1 is a man in a hat", ONE)
        self.assertEqual(read["unused"], ["a man in a hat"])

    def test_a_line_the_writer_would_refuse_shows_its_reason(self):
        read = self.report("@3 looks like a man in red.", ONE)
        self.assertEqual(read["people"], [])
        self.assertIn("Picture 3 is not connected", read["problem"])

    def test_the_report_gives_the_ref2va_cast_from_the_written_prompt(self):
        read = self.report(
            'Swap the woman on the left for @1 and the man on the right for @2. @1 is a knight in silver armor, '
            'and @2 has short red hair and wears a leather jacket. @2 says "We made it."', TWO)
        self.assertEqual(read["cast"], [
            "<Subject 1> the woman on the left in <Video 1> \u2192 removed",
            "<Subject 2> the man on the right in <Video 1> \u2192 removed",
            "<Subject 3> = the person in <Picture 1>, takes <Subject 1>'s place: a knight in silver armor",
            "<Subject 4> = the person in <Picture 2>, takes <Subject 2>'s place: short red hair, wearing a leather jacket",
            "<Subject 4> says <d>We made it.</d>",
        ])

    def test_the_cast_says_what_is_kept_when_nothing_is_described(self):
        read = self.report("", ONE)
        self.assertEqual(read["cast"][1], "<Subject 2> = the person in <Picture 1>, takes <Subject 1>'s place: the same face, hair and clothes")

    def test_other_jobs_have_no_reading(self):
        from nodes._h3_script_helpers import script_report
        self.assertNotIn("read", script_report("@1 waves", 6.0, ONE, ""))

    def test_the_cast_shows_every_subject_the_prompt_defines(self):
        import re
        from nodes._h3_prompt_helpers import split_sections, write_prompt
        for jobs, text in (
            ({1: "person", 2: "place", 3: "outfit", 4: "thing"}, "Replace the man with @1.\n@1 wears @3.\n@1 holds @4."),
            ({1: "person", 2: "style"}, "Replace the man with @1."),
        ):
            parts = split_sections(write_prompt(text, jobs=jobs, video="swap the person"))
            defined = re.findall(r"^(<Subject \d+>) is ", parts["subject_definitions"], re.M)
            shown = [re.match(r"<Subject \d+>", line).group(0) for line in self.report(text, jobs)["cast"] if "<d>" not in line]
            self.assertEqual(shown, defined, jobs)

    def test_the_cast_says_who_wears_an_outfit(self):
        cast = self.report("Replace the man with @1. @1 wears @2.", {1: "person", 2: "outfit"})["cast"]
        self.assertIn("<Subject 3> = the outfit in <Picture 2>, worn by <Subject 2>", cast)

    def test_a_line_the_prompt_carries_is_never_called_unused(self):
        read = self.report("Replace the man with @1.\n@1 wears @3.\n@1 holds @4.", {1: "person", 2: "place", 3: "outfit", 4: "thing"})
        self.assertEqual(read["unused"], [])

    def test_the_reading_names_the_other_pictures_and_who_speaks(self):
        read = self.report('Replace the man with @1. @1 wears @3. @1 says "Hello there."', {1: "person", 2: "place", 3: "outfit"})
        self.assertEqual(read["pictures"], [{"slot": 2, "job": "place", "worn_by": None}, {"slot": 3, "job": "outfit", "worn_by": 1}])
        self.assertEqual(read["says"], [{"slot": 1, "words": "Hello there."}])


class NothingTypedIsLostTests(unittest.TestCase):
    """A swap's typed sentences reach the written prompt, or the node says it could not use them. The sentence that
    went on describing the new person and the sentence about what stays were both dropped without a word."""

    REPRO = (
        "Replace the woman's face with the face of @1. Her hair, her hands and everything else stay as they are.\n"
        "@1 looks like a young woman with grey-blue eyes and a soft rounded face. "
        "Her skin is smooth, even and youthful, with soft light on it."
    )

    def prompt(self, text, jobs=ONE):
        from nodes._h3_prompt_helpers import split_sections, write_prompt
        return split_sections(write_prompt(text, jobs=jobs, video="swap the person"))

    def report(self, text, jobs=ONE):
        from nodes._h3_script_helpers import script_report
        return script_report(text, 6.0, jobs, "swap the person")["read"]

    def test_the_sentence_that_goes_on_describing_the_new_person_joins_their_look(self):
        parts = self.prompt(self.REPRO)
        self.assertIn("a young woman with grey-blue eyes and a soft rounded face. Her skin is smooth, even and youthful, "
                      "with soft light on it.", parts["subject_definitions"])
        self.assertIn("Her skin is smooth, even and youthful, with soft light on it.", parts["detailed_description"])

    def test_a_sentence_about_what_stays_is_written_into_the_shot(self):
        parts = self.prompt(self.REPRO)
        shot = parts["detailed_description"]
        self.assertIn("Her hair, her hands and everything else stay as they are.", shot)
        # The firm swap wording is still there, and who goes is the woman, not "the face of".
        self.assertIn("<Subject 2> occupies the starting position of the woman", shot)
        self.assertIn("Do not show the woman in that role at any time", shot)

    def test_the_report_and_the_prompt_agree(self):
        read = self.report(self.REPRO)
        self.assertEqual(read["unused"], [])
        self.assertEqual(read["people"][0]["goes"], "the woman")
        self.assertIn("Her skin is smooth", read["people"][0]["looks"])

    def test_the_looks_run_is_only_traits_of_the_person_right_after_a_looks_sentence(self):
        read = read_swap(
            "Replace the man with @1. @1 looks like a tall man with a beard. His eyes are green. His jacket is leather. "
            "Keep the lighting soft. His hat is red.", ONE)
        looks = read.descriptions[1]
        self.assertIn("His eyes are green", looks)
        self.assertIn("His jacket is leather", looks)
        self.assertNotIn("hat", looks)  # a sentence that is not about them ended the run
        self.assertEqual(read.carried, ["Keep the lighting soft", "His hat is red"])

    def test_an_action_or_an_instruction_is_not_taken_for_a_look(self):
        read = read_swap("Replace the man with @1. @1 looks like a tall man. His hands wave. Her hair, her hands and everything else stay.", ONE)
        self.assertEqual(read.descriptions[1], "a tall man")
        self.assertEqual(read.carried, ["His hands wave", "Her hair, her hands and everything else stay"])

    def test_two_people_each_keep_their_own_run(self):
        script = (
            "Replace the man on the left with @1 and the woman on the right with @2.\n"
            "@1 looks like a bearded man. His jacket is leather.\n"
            "@2 looks like a girl with pigtails. Her eyes are green.\n"
            "Keep the lighting soft."
        )
        parts = self.prompt(script, TWO)
        self.assertIn("a bearded man. His jacket is leather", parts["subject_definitions"])
        self.assertIn("a girl with pigtails. Her eyes are green", parts["subject_definitions"])
        self.assertIn("Keep the lighting soft.", parts["detailed_description"])
        self.assertEqual(self.report(script, TWO)["unused"], [])

    def test_a_spoken_line_and_a_sentence_that_names_the_picture_both_go_on(self):
        script = 'Replace the man with @1. @1 looks like a tall woman. Her skin is smooth. The sign behind @1 stays the same. @1 says "Hello there."'
        parts = self.prompt(script)
        shot = parts["detailed_description"]
        self.assertIn("The sign behind <Subject 2> stays the same.", shot)
        self.assertIn("Hello there.", shot)
        self.assertIn("Her skin is smooth", parts["subject_definitions"])
        self.assertEqual(self.report(script)["unused"], [])

    def test_keeping_the_clips_clothes_still_works_beside_a_carried_sentence(self):
        script = "Replace the man with @1. Keep the clip's clothes. The camera stays low."
        parts = self.prompt(script)
        self.assertIn("wearing the clothes of the man in <Video 1>", parts["subject_definitions"])
        self.assertIn("The camera stays low.", parts["detailed_description"])
        self.assertNotIn("Keep the clip", parts["detailed_description"])
        with self.assertRaisesRegex(ValueError, "Remove"):
            self.prompt("Replace the man with @1. @1 looks like a tall woman. Keep the clip's clothes.")

    def test_a_swap_that_was_read_is_never_repeated_as_typed(self):
        # The outfit is already worn in its own sentence, so nothing of the line is said again.
        shot = self.prompt("Replace the woman with @1 wearing @2", {1: "person", 2: "outfit"})["detailed_description"]
        self.assertNotIn("Replace the woman", shot)
        self.assertNotIn("is wearing", shot)
        self.assertEqual(shot.count("<Subject 2> wears <Subject 3>."), 1)
        # Only the words the reading left over go on, with the new person as their subject.
        script = ("Replace the young man in the Burger King uniform with @1, wearing @3 on his shirt and holding @4.\n"
                  "@1 looks like a man with short curly dark hair and dark-rimmed glasses.")
        shot = self.prompt(script, {1: "person", 2: "place", 3: "outfit", 4: "thing"})["detailed_description"]
        self.assertNotIn("Replace the young man", shot)
        self.assertIn("<Subject 2> is wearing <Subject 4> on his shirt and holding <Subject 5>.", shot)
        # An ask after the swap goes on without the swap words.
        shot = self.prompt("swap the guy on the left for @1, make it cinematic and high quality")["detailed_description"]
        self.assertNotIn("swap the guy", shot.lower())
        self.assertIn(" Make it cinematic and high quality.", shot)

    def test_what_follows_an_at_gets_it_as_the_subject(self):
        self.assertEqual(read_swap("@1 replaces the man and then dances wildly", ONE).carried, ["@1 dances wildly"])
        self.assertEqual(read_swap("replace the man with @1 and she dances", ONE).carried, ["she dances"])
        self.assertEqual(read_swap("@1 replaces the man, and the camera zooms in", ONE).carried, ["the camera zooms in"])
        self.assertEqual(read_swap("The sign behind @1 stays the same", ONE).carried, ["The sign behind @1 stays the same"])

    def test_words_that_cannot_be_used_are_still_listed(self):
        script = "Replace the man with @1\n@1 looks like a tall woman\n@1 is a man in a hat"
        parts = self.prompt(script)
        self.assertNotIn("man in a hat", " ".join(parts.values()))
        self.assertEqual(self.report(script)["unused"], ["a man in a hat"])

    def test_every_carried_sentence_is_in_the_prompt(self):
        scripts = [
            self.REPRO,
            "Replace the man with @1 and make her smile.",
            "Replace the man with @1. Make the background a beach. Add a hat.",
            "@1 replaces the man. At 2s the camera zooms in.",
        ]
        for script in scripts:
            with self.subTest(script=script):
                shot = self.prompt(script)["detailed_description"]
                for words in read_swap(script, ONE).carried:
                    self.assertIn(words.lower().replace("@1", "<subject 2>"), shot.lower())
                self.assertEqual(self.report(script)["unused"], [])


if __name__ == "__main__":
    unittest.main()
