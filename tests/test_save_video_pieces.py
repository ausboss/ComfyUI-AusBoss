"""Save Video, a piece at a time: a long clip written through a loop.

Each loop pass hands the node one piece. The first piece opens the file, every
piece adds its frames, and the last one finishes it and adds the sound, so the
whole clip never has to be in memory at once.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

import av

from nodes import node_save_video
from nodes._video_save_helpers import PieceWriter, encode_video


def flat_batch(values, height=32, width=48) -> torch.Tensor:
    """One flat grey frame per value, so a decoded frame says which one it is."""
    return torch.stack([torch.full((height, width, 3), float(v)) for v in values])


def tone(samples: int, sample_rate: int = 44100) -> dict:
    wave = (0.3 * np.sin(np.linspace(0, 880 * np.pi, samples))).astype(np.float32)
    return {"waveform": torch.from_numpy(wave).view(1, 1, -1), "sample_rate": sample_rate}


def decoded_levels(path) -> list[float]:
    with av.open(str(path)) as container:
        return [float(frame.to_ndarray(format="gray").mean()) / 255.0 for frame in container.decode(video=0)]


def run_node(result):
    return asyncio.run(result) if asyncio.iscoroutine(result) else result


def fake_folders(tmp):
    class Folders:
        @staticmethod
        def get_output_directory():
            return str(tmp)

        @staticmethod
        def get_save_image_path(prefix, _root, *_size):
            name = Path(prefix).name
            taken = len(list(Path(tmp).glob(f"{name}_*.mp4")))
            return str(tmp), name, taken + 1, "", prefix

    return Folders


class PieceWriterTests(unittest.TestCase):
    def test_pieces_join_into_one_file_in_order(self):
        levels = [round(0.1 + 0.06 * i, 2) for i in range(13)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "joined.mp4"
            writer = PieceWriter(path, 12.0, tone(44100), 12, None, "mp4 h264", 48, 32)
            writer.add(flat_batch(levels[:5]))
            writer.add(flat_batch(levels[5:10]))
            writer.add(flat_batch(levels[10:]))
            width, height, count = writer.finish()

            self.assertEqual((width, height, count), (48, 32, 13))
            seen = decoded_levels(path)
            self.assertEqual(len(seen), 13)
            for want, got in zip(levels, seen):
                self.assertAlmostEqual(want, got, delta=0.03)
            with av.open(str(path)) as container:
                audio = [s for s in container.streams if s.type == "audio"]
                self.assertEqual(len(audio), 1)
                self.assertGreater(float(audio[0].duration * audio[0].time_base), 0.9)

    def test_same_frames_as_saving_at_once(self):
        frames = flat_batch([0.2, 0.3, 0.4, 0.5, 0.6, 0.7])
        with tempfile.TemporaryDirectory() as tmp:
            whole, parts = Path(tmp) / "whole.mp4", Path(tmp) / "parts.mp4"
            encode_video(whole, frames, 8.0, None, 12)
            writer = PieceWriter(parts, 8.0, None, 12, None, "mp4 h264", 48, 32)
            writer.add(frames[:4])
            writer.add(frames[4:])
            writer.finish()
            self.assertEqual(decoded_levels(whole), decoded_levels(parts))
            with av.open(str(whole)) as a, av.open(str(parts)) as b:
                self.assertEqual(a.streams.video[0].average_rate, b.streams.video[0].average_rate)

    def test_a_piece_of_another_size_stops_and_leaves_no_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.mp4"
            writer = PieceWriter(path, 8.0, None, 12, None, "mp4 h264", 48, 32)
            writer.add(flat_batch([0.2, 0.3]))
            with self.assertRaisesRegex(ValueError, "48 x 32"):
                writer.add(flat_batch([0.4], height=64, width=64))
            writer.abort()
            self.assertFalse(path.exists())

    def test_odd_sizes_are_cropped_even_like_a_normal_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odd.mp4"
            writer = PieceWriter(path, 8.0, None, 12, None, "mp4 h264", 49, 33)
            writer.add(flat_batch([0.2, 0.3], height=33, width=49))
            self.assertEqual(writer.finish(), (48, 32, 2))

    def test_gif_cannot_be_written_in_pieces(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "piece"):
                PieceWriter(Path(tmp) / "x.gif", 8.0, None, 12, None, "gif", 48, 32)


class SaveVideoPiecesNodeTests(unittest.TestCase):
    def setUp(self):
        node_save_video._PIECE_WRITERS.clear()

    def save(self, node, values, first, last, **more):
        return run_node(node.save(frames=flat_batch(values), fps=12.0, filename_prefix="long", crf=12,
                                  first_piece=first, last_piece=last, save_metadata=False, **more))

    def test_three_passes_make_one_file_and_only_the_last_shows_it(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            # A loop runs a fresh copy of the node each pass.
            one = self.save(node_save_video.AusBossSaveVideo(), [0.2, 0.3, 0.4], True, False, audio=tone(22050))
            two = self.save(node_save_video.AusBossSaveVideo(), [0.5, 0.6, 0.7], False, False, audio=tone(22050))
            three = self.save(node_save_video.AusBossSaveVideo(), [0.8, 0.9], False, True, audio=tone(22050))

            self.assertNotIn("ui", one)
            self.assertNotIn("ui", two)
            self.assertEqual(one["result"], three["result"])
            self.assertEqual(two["result"], three["result"])
            shown = three["ui"]["images"][0]
            self.assertEqual((shown["filename"], shown["frame_count"]), ("long_00001_.mp4", 8))
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["long_00001_.mp4"])
            self.assertEqual(len(decoded_levels(three["result"][0])), 8)
            self.assertEqual(node_save_video._PIECE_WRITERS, {})

    def test_a_new_first_piece_drops_a_clip_that_never_finished(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            node = node_save_video.AusBossSaveVideo()
            # The encoder may not have written anything yet, so the file can be
            # missing here; what matters is that its frames are not in the clip.
            self.save(node, [0.2, 0.3], True, False)
            self.save(node, [0.5, 0.6], True, False)
            done = self.save(node, [0.7], False, True)
            self.assertEqual(len(decoded_levels(done["result"][0])), 3)
            self.assertEqual(len(list(Path(tmp).glob("*.mp4"))), 1)

    def test_the_next_run_drops_a_clip_a_stopped_run_left_open(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            with patch.object(node_save_video, "_run_id", lambda: "run-1"):
                self.save(node_save_video.AusBossSaveVideo(), [0.2, 0.3], True, False)
                # Another clip of the same run stays open beside it.
                run_node(node_save_video.AusBossSaveVideo().save(
                    frames=flat_batch([0.2]), fps=12.0, filename_prefix="other", crf=12, save_metadata=False,
                    first_piece=True, last_piece=False))
                self.assertEqual(len(node_save_video._PIECE_WRITERS), 2)
            with patch.object(node_save_video, "_run_id", lambda: "run-2"):
                # A plain save in a later run is enough to clear them.
                run_node(node_save_video.AusBossSaveVideo().save(
                    frames=flat_batch([0.5, 0.6]), fps=12.0, filename_prefix="plain", crf=12, save_metadata=False))
            self.assertEqual(node_save_video._PIECE_WRITERS, {})
            self.assertEqual(len(list(Path(tmp).glob("*.mp4"))), 1)

    def test_a_clip_that_is_still_open_keeps_its_file_name(self):
        # The encoder may write nothing until the end, so the open clip was
        # not on disk yet: another save took its name and was written over.
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            opened = self.save(node_save_video.AusBossSaveVideo(), [0.2, 0.2], True, False)
            # On disk from the first piece, for savers of other packs too.
            self.assertTrue(Path(opened["result"][0]).exists())
            whole = run_node(node_save_video.AusBossSaveVideo().save(
                frames=flat_batch([0.9]), fps=12.0, filename_prefix="long", crf=12, save_metadata=False))
            pieces = self.save(node_save_video.AusBossSaveVideo(), [0.2], False, True)
            self.assertNotEqual(whole["result"], pieces["result"])
            self.assertAlmostEqual(decoded_levels(whole["result"][0])[0], 0.9, delta=0.03)
            self.assertEqual(len(decoded_levels(pieces["result"][0])), 3)

    def test_a_file_another_program_just_made_is_never_taken(self):
        # Two ComfyUIs on one output folder: the name looked free, then the
        # other one finished a clip there.
        for video_format in ("mp4 h264", "gif"):
            extension = video_format.split()[0]
            with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
                claim, theirs = node_save_video._claim_file, Path(tmp) / f"long_00001_.{extension}"

                def late(*args):
                    path = claim(*args)
                    if not theirs.exists():
                        theirs.write_bytes(b"theirs")
                    return path

                with patch.object(node_save_video, "_claim_file", late):
                    try:
                        made = self.save(node_save_video.AusBossSaveVideo(), [0.2], True, True, format=video_format)
                    except ValueError:
                        made = None  # A gif cannot be saved in pieces.
                self.assertEqual(theirs.read_bytes(), b"theirs", video_format)
                self.assertEqual(len(list(Path(tmp).iterdir())), 2 if made else 1, video_format)
                self.assertEqual(node_save_video._SAVING, set())
                theirs.unlink()
                with patch.object(node_save_video, "_claim_file", late):
                    whole = run_node(node_save_video.AusBossSaveVideo().save(
                        frames=flat_batch([0.9]), fps=12.0, filename_prefix="long", crf=12, save_metadata=False,
                        format=video_format))
                self.assertEqual(theirs.read_bytes(), b"theirs", video_format)
                self.assertTrue(Path(whole["result"][0]).is_file())

    def test_closing_comfyui_leaves_no_empty_file(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            self.save(node_save_video.AusBossSaveVideo(), [0.2], True, False)
            node_save_video._drop_all()
            self.assertEqual(list(Path(tmp).iterdir()), [])
            self.assertEqual(node_save_video._PIECE_WRITERS, {})

    def loop_pass(self, node_id, shown_as, values, first, last, item=0):
        """One pass of a loop: a copy with its own id that stands for a node on the graph."""
        context = SimpleNamespace(prompt_id="run", node_id=node_id, list_index=item)
        graph = SimpleNamespace(get_display_node_id=lambda _id: shown_as)
        with patch.object(node_save_video, "_executing", lambda: context):
            return self.save(node_save_video.AusBossSaveVideo(), values, first, last, dynprompt=graph)["result"][0]

    def test_two_nodes_in_one_loop_with_the_same_prefix_make_two_clips(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            self.loop_pass("10", "10", [0.2, 0.2], True, False)
            self.loop_pass("11", "11", [0.8], True, False)
            dark = self.loop_pass("5.1_10", "10", [0.2], False, True)
            light = self.loop_pass("5.1_11", "11", [0.8], False, True)
            self.assertNotEqual(dark, light)
            for path, level, count in ((dark, 0.2, 3), (light, 0.8, 2)):
                seen = decoded_levels(path)
                self.assertEqual(len(seen), count)
                for value in seen:
                    self.assertAlmostEqual(value, level, delta=0.03)
            self.assertEqual(node_save_video._PIECE_WRITERS, {})

    def test_each_item_of_a_list_makes_its_own_clip(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            for item, level in enumerate((0.2, 0.8)):
                self.loop_pass("10", "10", [level], True, False, item)
            for item, level in enumerate((0.2, 0.8)):
                path = self.loop_pass("5.1_10", "10", [level], False, True, item)
                seen = decoded_levels(path)
                self.assertEqual(len(seen), 2)
                for value in seen:
                    self.assertAlmostEqual(value, level, delta=0.03)

    def test_a_clip_in_pieces_runs_on_every_pass_and_a_whole_one_is_cached(self):
        # A loop that reuses its finished passes left this node out of them,
        # and the clip held only the passes that were new.
        changed = node_save_video.AusBossSaveVideo.IS_CHANGED
        pieces = changed(fps=12.0, first_piece=None, last_piece=None)
        self.assertNotEqual(pieces, pieces)
        self.assertEqual(changed(fps=12.0), changed(fps=12.0))

    def test_a_loop_that_does_not_name_its_copies_still_makes_one_clip(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            first = self.loop_pass("10", "10", [0.2], True, False)
            self.loop_pass("5.0.10", "5", [0.4], False, False)
            last = self.loop_pass("5.0.5.0.10", "7", [0.6], False, True)
            self.assertEqual(first, last)
            self.assertEqual(len(decoded_levels(last)), 3)

    def test_a_typed_broadcast_rate_is_not_rounded_to_a_whole_number(self):
        # The frontend rounds a typed number to the step.
        step = node_save_video.AusBossSaveVideo.INPUT_TYPES()["required"]["fps"][1]["step"]
        for rate in (23.976, 29.97, 59.94, 0.25):
            self.assertAlmostEqual(round(rate / step) * step, rate, places=6)

    def test_one_pass_that_is_first_and_last_saves_like_a_normal_run(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            done = self.save(node_save_video.AusBossSaveVideo(), [0.2, 0.3, 0.4], True, True)
            self.assertEqual(done["ui"]["images"][0]["frame_count"], 3)

    def test_a_failed_piece_leaves_nothing_open_and_no_file(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            node = node_save_video.AusBossSaveVideo()
            self.save(node, [0.2, 0.3], True, False)
            with self.assertRaisesRegex(ValueError, "48 x 32"):
                run_node(node.save(frames=flat_batch([0.4], height=64, width=64), fps=12.0, filename_prefix="long",
                                   crf=12, first_piece=False, last_piece=False, save_metadata=False))
            self.assertEqual(node_save_video._PIECE_WRITERS, {})
            self.assertEqual(list(Path(tmp).glob("*.mp4")), [])

    def test_pingpong_and_a_wired_video_are_refused_in_pieces(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            node = node_save_video.AusBossSaveVideo()
            with self.assertRaisesRegex(ValueError, "pingpong"):
                self.save(node, [0.2, 0.3], True, False, pingpong=True)

    def test_without_the_piece_inputs_nothing_changes(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(node_save_video, "folder_paths", fake_folders(tmp)):
            done = run_node(node_save_video.AusBossSaveVideo().save(
                frames=flat_batch([0.2, 0.3]), fps=12.0, filename_prefix="long", crf=12, save_metadata=False))
            self.assertEqual(done["ui"]["images"][0]["frame_count"], 2)
            self.assertEqual(node_save_video._PIECE_WRITERS, {})

    def test_the_piece_inputs_are_sockets_added_at_the_end(self):
        optional = list(node_save_video.AusBossSaveVideo.INPUT_TYPES()["optional"])
        self.assertEqual(optional[-2:], ["first_piece", "last_piece"])
        for name in ("first_piece", "last_piece"):
            kind, options = node_save_video.AusBossSaveVideo.INPUT_TYPES()["optional"][name]
            self.assertEqual(kind, "BOOLEAN")
            self.assertTrue(options.get("forceInput"))
            self.assertTrue(options.get("tooltip"))


if __name__ == "__main__":
    unittest.main()
