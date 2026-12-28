from __future__ import annotations

import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from PIL import Image

from nodes._image_save_helpers import (
    encode_image,
    existing_action,
    fill_name_tokens,
    jxl_available,
    plan_exact_names,
    resolve_output_root,
    sanitize_exact_name,
    sidecar_path,
    strip_image_extension,
)
from nodes import node_save_image


def gradient_batch(count: int, height: int, width: int) -> torch.Tensor:
    ramp = torch.linspace(0.0, 1.0, width).view(1, 1, width, 1)
    return ramp.expand(count, height, width, 3).clone()


class NamingTests(unittest.TestCase):
    def test_image_extensions_strip_and_others_stay(self):
        self.assertEqual(strip_image_extension("photo123.jpg"), "photo123")
        self.assertEqual(strip_image_extension("photo123.JXL"), "photo123")
        self.assertEqual(strip_image_extension("photo123"), "photo123")
        # A dot that is not an image extension is part of the name.
        self.assertEqual(strip_image_extension("shot.v2"), "shot.v2")
        self.assertEqual(strip_image_extension("a.b.png"), "a.b")

    def test_sanitize_allows_subfolders_and_blocks_escape(self):
        self.assertEqual(sanitize_exact_name("set1/photo"), "set1/photo")
        self.assertEqual(sanitize_exact_name("  set1\\photo  "), "set1/photo")
        self.assertEqual(sanitize_exact_name("./photo"), "photo")
        with self.assertRaises(ValueError):
            sanitize_exact_name("../photo")
        with self.assertRaises(ValueError):
            sanitize_exact_name("/rooted/photo")
        with self.assertRaises(ValueError):
            sanitize_exact_name("C:\\rooted\\photo")
        for name in ("sets/C:photo", "photo:stream", "sets/photo:stream"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                sanitize_exact_name(name)

    def test_errors_name_the_calling_node_and_input(self):
        # Save Image's wording is unchanged; Save Video names itself.
        with self.assertRaisesRegex(
            ValueError, r"^Save Image: exact_name must be a relative name, not a rooted path\.$"
        ):
            sanitize_exact_name("/rooted/photo")
        with self.assertRaisesRegex(ValueError, r"^Save Image: exact_name may not contain '\.\.'\.$"):
            sanitize_exact_name("../photo")
        with self.assertRaisesRegex(ValueError, r"^Save Video: filename_prefix must be a relative"):
            sanitize_exact_name("/abs/x", "Save Video: filename_prefix")

    def test_single_image_gets_exactly_the_name(self):
        self.assertEqual(plan_exact_names("photo123", "png", 1), ["photo123.png"])

    def test_batches_number_their_frames_stably(self):
        names = plan_exact_names("clip", "jxl", 3)
        self.assertEqual(names, ["clip_001.jxl", "clip_002.jxl", "clip_003.jxl"])

    def test_existing_policies(self):
        self.assertEqual(existing_action(False, "error"), "write")
        self.assertEqual(existing_action(True, "overwrite"), "write")
        self.assertEqual(existing_action(True, "skip"), "skip")
        with self.assertRaises(ValueError):
            existing_action(True, "error")
        with self.assertRaises(ValueError):
            existing_action(False, "ask nicely")

    def test_output_root_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            default = Path(tmp)
            self.assertEqual(resolve_output_root("", default), default)
            self.assertEqual(resolve_output_root("sub/dir", default), (default / "sub/dir").resolve())
            self.assertEqual(resolve_output_root("sub\\dir/", default), (default / "sub/dir").resolve())
            self.assertEqual(resolve_output_root("./", default), default)

    def test_output_dir_never_leaves_the_output_folder(self):
        # output_dir is a widget, so it may only name a subfolder: anything
        # rooted is refused from its text, before the disk is touched.
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as elsewhere:
            default = Path(tmp)
            for refused in (
                elsewhere,
                str(Path(tmp) / "inside_but_absolute"),
                "/",
                "~/Pictures",
                r"C:\Users\me",
                "C:relative",
                r"\\host\share",
                "//host/share",
                "../outside",
                "sets/../../outside",
            ):
                with self.subTest(output_dir=refused):
                    with self.assertRaisesRegex(ValueError, "only inside ComfyUI's output folder"):
                        resolve_output_root(refused, default)
            (Path(tmp) / "link").symlink_to(elsewhere, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "only inside ComfyUI's output folder"):
                resolve_output_root("link/sets", default)

    def test_sidecar_shares_the_basename(self):
        self.assertEqual(sidecar_path(Path("/x/photo123.png")), Path("/x/photo123.txt"))


class EncodeTests(unittest.TestCase):
    def test_bfloat16_and_single_channel_frames_roundtrip(self):
        for dtype, channels in ((torch.bfloat16, 3), (torch.float32, 1), (torch.bfloat16, 1)):
            for format_name, extension in (("png", "png"), ("webp lossless", "webp")):
                with self.subTest(dtype=dtype, channels=channels, format=format_name), tempfile.TemporaryDirectory() as tmp:
                    frame = torch.full((2, 2, channels), 0.5, dtype=dtype, device="cpu")
                    path = Path(tmp) / f"frame.{extension}"
                    encode_image(path, frame, format_name, None)
                    with Image.open(path) as image:
                        self.assertEqual(image.size, (2, 2))
                        self.assertEqual(image.convert("RGB").getpixel((0, 0)), (127, 127, 127))

    def test_png_roundtrips_and_embeds_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "one.png"
            encode_image(path, gradient_batch(1, 8, 16)[0], "png", {"prompt": "{}", "workflow": "{\"a\": 1}"})
            with Image.open(path) as image:
                self.assertEqual(image.size, (16, 8))
                self.assertEqual(image.text.get("workflow"), '{"a": 1}')

    def test_png_without_metadata_is_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "one.png"
            encode_image(path, gradient_batch(1, 8, 16)[0], "png", None)
            with Image.open(path) as image:
                self.assertEqual(dict(image.text), {})

    @unittest.skipUnless(jxl_available(), "pillow-jxl-plugin not installed")
    def test_jxl_lossless_roundtrips_bit_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "one.jxl"
            frame = gradient_batch(1, 8, 16)[0]
            encode_image(path, frame, "jxl lossless", None)
            import numpy as np

            with Image.open(path) as image:
                back = np.asarray(image.convert("RGB"))
            expected = np.clip(frame.numpy() * 255.0, 0, 255).astype("uint8")
            self.assertTrue((back == expected).all())

    def test_unknown_format_is_rejected(self):
        with self.assertRaises(ValueError):
            encode_image(Path("/nonexistent/x.png"), gradient_batch(1, 4, 4)[0], "bmp", None)


class NameTokenTests(unittest.TestCase):
    NOW = datetime(2026, 3, 7, 9, 5, 2)

    def test_the_size_and_time_tokens_are_filled(self):
        self.assertEqual(fill_name_tokens("shot_%width%x%height%", self.NOW, 1024, 768), "shot_1024x768")
        self.assertEqual(
            fill_name_tokens("%year%-%month%-%day%/%hour%%minute%%second%", self.NOW, 8, 8),
            "2026-03-07/090502",
        )
        self.assertEqual(fill_name_tokens("%width%_%width%", self.NOW, 64, 32), "64_64")

    def test_other_text_between_percent_signs_stays_as_typed(self):
        for text in ("plain", "100%_wool", "%date:yyyy-MM-dd%", "%KSampler.seed%", "%Width%", "50% off %", ""):
            self.assertEqual(fill_name_tokens(text, self.NOW, 8, 8), text)
        self.assertEqual(fill_name_tokens(None, self.NOW, 8, 8), "")


class SaveImageNodeTests(unittest.TestCase):
    def test_counter_save_and_compare_save_keep_both_images(self):
        from nodes import _compare_helpers as compare

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            picture_a, picture_b = root / "a.png", root / "b.png"
            Image.new("RGB", (16, 8), "green").save(picture_a)
            Image.new("RGB", (16, 8), "blue").save(picture_b)
            entered, proceed, comparing = threading.Event(), threading.Event(), threading.Event()
            encode = node_save_image.encode_image

            def paused_encode(*args):
                entered.set()
                if not proceed.wait(5):
                    raise TimeoutError("Timed out waiting to finish encoding.")
                return encode(*args)

            def save_compare():
                comparing.set()
                return compare.save_mix(picture_a=picture_a, picture_b=picture_b, output_dir=root, name="shot")

            with patch.object(node_save_image, "encode_image", paused_encode), ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(self.run_node, root, filename_prefix="shot")
                try:
                    self.assertTrue(entered.wait(5))
                    second = pool.submit(save_compare)
                    self.assertTrue(comparing.wait(5))
                    try:
                        second.result(timeout=0.2)
                    except TimeoutError:
                        pass
                finally:
                    proceed.set()
                saved = Path(first.result(timeout=5)["result"][0])
                mixed = root / second.result(timeout=5)["files"][0]["filename"]
            self.assertNotEqual(saved, mixed)
            with Image.open(saved) as image:
                self.assertEqual(image.getpixel((0, 0)), (0, 0, 0))
            with Image.open(mixed) as image:
                self.assertEqual(image.getpixel((0, 0)), (0, 128, 0))

    def test_caption_only_collision_obeys_each_policy(self):
        for naming in ({"exact_name": "photo"}, {"filename_prefix": "photo", "name_counter": False}):
            for policy in ("error", "skip", "overwrite"):
                with self.subTest(**naming, policy=policy), tempfile.TemporaryDirectory() as tmp:
                    caption = Path(tmp) / "photo.txt"
                    caption.write_text("original", encoding="utf-8")
                    if policy == "error":
                        with self.assertRaisesRegex(ValueError, "already exists"):
                            self.run_node(tmp, caption_text="replacement", on_existing=policy, **naming)
                    else:
                        result = self.run_node(tmp, caption_text="replacement", on_existing=policy, **naming)
                        self.assertEqual(bool(result["result"][0]), policy == "overwrite")
                    self.assertEqual(caption.read_text(encoding="utf-8"), "replacement" if policy == "overwrite" else "original")
                    self.assertEqual((Path(tmp) / "photo.png").exists(), policy == "overwrite")

    def test_later_caption_collision_stops_batch_before_any_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            caption = Path(tmp) / "shot_002.txt"
            caption.write_text("original", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "already exists"):
                self.run_node(tmp, images=gradient_batch(2, 8, 16), exact_name="shot", caption_text="new", on_existing="error")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["shot_002.txt"])
            self.assertEqual(caption.read_text(encoding="utf-8"), "original")

    def test_name_tokens_in_the_prefix_and_in_an_exact_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_node(tmp, filename_prefix="sets/%width%x%height%/img_%year%", name_counter=False)
            saved = Path(result["result"][0])
            self.assertEqual(saved, Path(tmp) / "sets" / "16x8" / f"img_{datetime.now().year}.png")
            self.assertTrue(saved.exists())
            exact = self.run_node(tmp, exact_name="exact_%width%")
            self.assertEqual(Path(exact["result"][0]), Path(tmp) / "exact_16.png")

    def test_a_linked_filename_is_never_read_for_tokens(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_node(tmp, filename="from_upstream_%width%")
            self.assertEqual(Path(result["result"][0]).name, "from_upstream_%width%.png")

    def test_a_token_cannot_carry_a_save_out_of_the_output_folder(self):
        # The filled text goes through the same checks as typed text.
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                self.run_node(tmp, filename_prefix="../%width%/x")

    def run_node(self, output_root, **overrides):
        class FakeFolderPaths:
            @staticmethod
            def get_output_directory():
                return str(output_root)

            @staticmethod
            def get_save_image_path(prefix, root, _w, _h):
                folder = Path(root) / Path(prefix).parent
                folder.mkdir(parents=True, exist_ok=True)
                name = Path(prefix).name
                existing = sorted(folder.glob(f"{name}_*_.*"))
                return str(folder), name, len(existing) + 1, str(Path(prefix).parent), prefix

        values = {
            "images": gradient_batch(1, 8, 16),
            "filename_prefix": "AusBoss/image",
            "format": "png",
            "save_metadata": False,
        }
        values.update(overrides)
        with patch.object(node_save_image, "folder_paths", FakeFolderPaths):
            return node_save_image.AusBossSaveImage().save(**values)

    def test_exact_name_saves_without_any_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_node(tmp, exact_name="photo123.jpg")
            saved = Path(result["result"][0])
            self.assertEqual(saved, Path(tmp) / "photo123.png")
            self.assertTrue(saved.exists())
            # In the output root, so a preview entry is offered.
            self.assertEqual(result["ui"]["images"][0]["filename"], "photo123.png")

    def test_exact_name_skip_leaves_the_original_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "photo.png"
            target.write_bytes(b"original")
            result = self.run_node(tmp, exact_name="photo", on_existing="skip")
            self.assertEqual(target.read_bytes(), b"original")
            # No file saved: empty path, but the passthrough batch still flows.
            self.assertEqual(result["result"][0], "")
            self.assertEqual(tuple(result["result"][1].shape), (1, 8, 16, 3))

    def test_exact_name_error_policy_stops_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "photo.png").write_bytes(b"x")
            with self.assertRaises(ValueError):
                self.run_node(tmp, exact_name="photo", on_existing="error")

    def test_a_collision_later_in_the_batch_stops_the_run_before_any_write(self):
        # Frame two collides; "error" must stop the run before frame one or
        # any caption sidecar lands, not halfway through the batch.
        for naming in ({"exact_name": "shot"}, {"filename_prefix": "shot", "name_counter": False}):
            with self.subTest(**naming), tempfile.TemporaryDirectory() as tmp:
                existing = Path(tmp) / "shot_002.png"
                existing.write_bytes(b"x")
                with self.assertRaisesRegex(ValueError, "already exists"):
                    self.run_node(
                        tmp, images=gradient_batch(3, 8, 16), on_existing="error",
                        caption="a caption", **naming,
                    )
                self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["shot_002.png"])
                self.assertEqual(existing.read_bytes(), b"x")

    def test_caption_writes_the_paired_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.run_node(tmp, exact_name="photo123", caption="a red bicycle")
            self.assertEqual(
                (Path(tmp) / "photo123.txt").read_text(encoding="utf-8"),
                "a red bicycle",
            )

    def test_exact_batch_numbers_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.run_node(tmp, images=gradient_batch(2, 8, 16), exact_name="clip")
            self.assertTrue((Path(tmp) / "clip_001.png").exists())
            self.assertTrue((Path(tmp) / "clip_002.png").exists())

    def test_an_absolute_output_dir_is_refused_and_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as elsewhere:
            with self.assertRaisesRegex(ValueError, "only inside ComfyUI's output folder"):
                self.run_node(tmp, exact_name="photo", caption="x", output_dir=elsewhere)
            self.assertEqual(list(Path(elsewhere).iterdir()), [])

    def test_a_subfolder_output_dir_saves_there_with_a_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_node(tmp, exact_name="photo", output_dir="sets/portraits")
            self.assertEqual(Path(result["result"][0]).parent, (Path(tmp) / "sets" / "portraits").resolve())
            self.assertEqual(result["ui"]["images"][0]["subfolder"], "sets/portraits")

    def test_filename_and_caption_symlinks_cannot_escape(self):
        for mode in ("exact_name", "filename", "filename_prefix", "image", "caption"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
                root, other = Path(tmp), Path(outside)
                sentinel = other / "requirements.txt"
                sentinel.write_text("unchanged")
                values = {"caption": "replacement", "name_counter": False}
                if mode in ("image", "caption"):
                    (root / ("photo.png" if mode == "image" else "photo.txt")).symlink_to(sentinel)
                    values["exact_name"] = "photo"
                else:
                    (root / "link").symlink_to(other, target_is_directory=True)
                    values[mode] = "link/photo"
                with self.assertRaisesRegex(ValueError, "inside ComfyUI's output folder"):
                    self.run_node(tmp, **values)
                self.assertEqual(sentinel.read_text(), "unchanged")
                self.assertEqual(sorted(p.name for p in other.iterdir()), ["requirements.txt"])
                self.assertFalse((root / "photo.png").is_file() and mode == "caption")

    def test_validation_refuses_an_absolute_output_dir_early(self):
        class FakeFolderPaths:
            @staticmethod
            def get_output_directory():
                return "/nonexistent/comfy/output"

        node = node_save_image.AusBossSaveImage
        with patch.object(node_save_image, "folder_paths", FakeFolderPaths):
            message = node.VALIDATE_INPUTS(output_dir="/etc")
            self.assertIsInstance(message, str)
            self.assertIn("only inside ComfyUI's output folder", message)
            self.assertIs(node.VALIDATE_INPUTS(output_dir="datasets/portraits"), True)

    def test_classic_mode_counters_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = self.run_node(tmp)
            second = self.run_node(tmp)
            self.assertNotEqual(first["result"], second["result"])
            self.assertTrue(Path(first["result"][0]).exists())
            self.assertTrue(Path(second["result"][0]).exists())

    def test_validation_rejects_rooted_exact_names_early(self):
        node = node_save_image.AusBossSaveImage
        self.assertIsInstance(node.VALIDATE_INPUTS(exact_name="../x"), str)
        self.assertIs(node.VALIDATE_INPUTS(exact_name="fine/name"), True)
        self.assertIs(node.VALIDATE_INPUTS(), True)




class LocalNamingTests(unittest.TestCase):
    def test_stem_appends_tags_in_a_fixed_order(self):
        from datetime import datetime
        from nodes._image_save_helpers import name_stem
        now = datetime(2026, 9, 3, 14, 5, 9)
        self.assertEqual(name_stem("shot", {}, now, 1024, 1536), "shot")
        self.assertEqual(
            name_stem("shot", {"size": True, "time": True, "date": True}, now, 1024, 1536),
            "shot_2026-09-03_14-05-09_1024x1536",
        )

    def test_local_names_counter_and_batch_shapes(self):
        from nodes._image_save_helpers import plan_local_names
        self.assertEqual(plan_local_names("s", "png", 1, counter=True, batch=False, next_counter=4), ["s_00004.png"])
        self.assertEqual(plan_local_names("s", "png", 2, counter=True, batch=False, next_counter=4), ["s_00004.png", "s_00005.png"])
        self.assertEqual(plan_local_names("s", "png", 2, counter=True, batch=True, next_counter=4), ["s_00004_b001.png", "s_00004_b002.png"])
        self.assertEqual(plan_local_names("s", "png", 1, counter=False, batch=True), ["s.png"])
        self.assertEqual(plan_local_names("s", "png", 2, counter=False, batch=False), ["s_001.png", "s_002.png"])
        self.assertEqual(plan_local_names("s", "png", 0, counter=True, batch=False), [])

    def test_next_free_counter_reads_only_its_own_stem(self):
        from nodes._image_save_helpers import next_free_counter
        names = ["s_00003.png", "s_00007_b002.webp", "s2_00099.png", "s_00011_.png", "s_abc.png"]
        self.assertEqual(next_free_counter(names, "s"), 8)
        self.assertEqual(next_free_counter([], "s"), 1)

    def test_split_prefix(self):
        from nodes._image_save_helpers import split_prefix
        self.assertEqual(split_prefix("datasets/portraits/shot"), ("datasets/portraits", "shot"))
        self.assertEqual(split_prefix("shot"), ("", "shot"))
        self.assertEqual(split_prefix(""), ("", "image"))


class WebpEncodeTests(unittest.TestCase):
    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "needs file permissions that hold")
    def test_writing_over_a_picture_keeps_its_permissions(self):
        from nodes._image_save_helpers import encode_image
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mine.png"
            encode_image(path, torch.zeros((8, 8, 3)), "png", None)
            path.chmod(0o600)
            encode_image(path, torch.ones((8, 8, 3)), "png", None)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            path.chmod(0o444)
            before = path.read_bytes()
            with self.assertRaises(PermissionError):
                encode_image(path, torch.zeros((8, 8, 3)), "png", None)
            self.assertEqual(path.read_bytes(), before)

    def test_a_file_that_cannot_be_swapped_is_written_over_or_left_whole(self):
        from nodes import _image_save_helpers as helpers
        with tempfile.TemporaryDirectory() as tmp, patch.object(helpers.os, "replace", side_effect=PermissionError):
            path = Path(tmp) / "open.png"
            path.write_bytes(b"old")
            helpers.encode_image(path, torch.zeros((8, 8, 3)), "png", None)
            before = path.read_bytes()
            self.assertNotEqual(before, b"old")

            def half(_source, target):
                Path(target).write_bytes(b"half")
                raise OSError("disk full")

            with patch.object(helpers.shutil, "copyfile", half), self.assertRaises(OSError):
                helpers.encode_image(path, torch.ones((8, 8, 3)), "png", None)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual([entry.name for entry in Path(tmp).iterdir()], ["open.png"])

    def test_a_picture_that_cannot_be_put_back_is_kept_beside_it(self):
        from nodes import _image_save_helpers as helpers
        real = helpers.shutil.copyfile
        with tempfile.TemporaryDirectory() as tmp, patch.object(helpers.os, "replace", side_effect=PermissionError):
            path = Path(tmp) / "open.png"
            path.write_bytes(b"the old picture")

            def full(source, target):
                if Path(target) == path:
                    path.write_bytes(b"half")
                    raise OSError("disk full")
                return real(source, target)

            with patch.object(helpers.shutil, "copyfile", full), self.assertRaisesRegex(OSError, "is kept as") as caught:
                helpers.encode_image(path, torch.ones((8, 8, 3)), "png", None)
            (kept,) = [entry for entry in Path(tmp).iterdir() if entry != path]
            self.assertEqual(kept.read_bytes(), b"the old picture")
            self.assertIn(kept.name, str(caught.exception))

    @unittest.skipIf(os.name == "nt", "links need extra rights on Windows")
    def test_a_linked_file_stays_linked(self):
        from nodes._image_save_helpers import encode_image
        for link in (os.symlink, os.link):
            with tempfile.TemporaryDirectory() as tmp:
                target, path = Path(tmp) / "target.png", Path(tmp) / "shot.png"
                encode_image(target, torch.zeros((8, 8, 3)), "png", None)
                link(target, path)
                encode_image(path, torch.ones((8, 8, 3)), "png", None)
                self.assertTrue(path.samefile(target), link.__name__)
                with Image.open(target) as image:
                    self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
                self.assertEqual(len(list(Path(tmp).iterdir())), 2)

    def test_a_picture_too_wide_for_webp_leaves_the_file_that_was_there(self):
        # WebP stops at 16383 pixels. The old file was already emptied then.
        from nodes._image_save_helpers import encode_image
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "panorama.webp"
            encode_image(path, torch.zeros((8, 64, 3)), "webp lossy", None)
            before = path.read_bytes()
            with self.assertRaises(Exception):
                encode_image(path, torch.zeros((8, 16384, 3)), "webp lossy", None)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual([entry.name for entry in Path(tmp).iterdir()], ["panorama.webp"])

    def test_webp_lossless_roundtrips_bit_identical_with_exif_metadata(self):
        from nodes._image_save_helpers import encode_image
        frame = gradient_batch(1, 8, 16)[0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.webp"
            encode_image(path, frame, "webp lossless", {"prompt": "{}", "workflow": "{\"a\": 1}"})
            with Image.open(path) as image:
                back = torch.from_numpy(__import__("numpy").asarray(image.convert("RGB"))).float() / 255.0
                exif = image.getexif()
            expected = (frame * 255).round().clamp(0, 255) / 255.0
            self.assertTrue(torch.allclose(back, expected, atol=1 / 255))
            # Core ComfyUI's layout: prompt in Model, then "workflow:..." in
            # Make, which is what ComfyUI's canvas and civitai.com read.
            self.assertEqual(exif.get(0x0110), "prompt:{}")
            self.assertEqual(exif.get(0x010F), 'workflow:{"a": 1}')


class LossyEncodeTests(unittest.TestCase):
    """webp lossy and avif lossy: a smaller file, close to the original,
    with the workflow and the transparency still in it."""

    def formats(self):
        from PIL import features
        from nodes._image_save_helpers import LOSSY_FORMATS, avif_available

        # Pillow's own answer, so a broken avif_available cannot skip AVIF.
        self.assertEqual(avif_available(), bool(features.check("avif")))
        for name in LOSSY_FORMATS:
            if name == "avif lossy" and not features.check("avif"):
                with self.subTest(format=name):
                    self.skipTest("this Pillow has no AVIF")
                continue
            yield name

    def picture(self):
        yy, xx = torch.meshgrid(torch.linspace(0, 1, 128), torch.linspace(0, 1, 128), indexing="ij")
        frame = torch.stack([xx, yy, (xx * 9).sin() * 0.5 + 0.5], dim=-1)
        noise = torch.rand(frame.shape, generator=torch.Generator().manual_seed(1))
        return (frame * 0.95 + noise * 0.05).clamp(0, 1)

    def test_quality_sets_the_size_and_the_metadata_survives(self):
        from nodes._image_save_helpers import encode_image

        for name in self.formats():
            with self.subTest(format=name), tempfile.TemporaryDirectory() as tmp:
                sizes = {}
                for quality in (40, 90):
                    path = Path(tmp) / f"{quality}.img"
                    encode_image(path, self.picture(), name, {"prompt": "{}", "workflow": '{"a": 1}'}, quality)
                    sizes[quality] = path.stat().st_size
                encode_image(Path(tmp) / "x.png", self.picture(), "png", None)
                self.assertLess(sizes[40], sizes[90])
                self.assertLess(sizes[90], (Path(tmp) / "x.png").stat().st_size)
                with Image.open(path) as image:
                    self.assertEqual(image.format, "WEBP" if name == "webp lossy" else "AVIF")
                    back = torch.from_numpy(__import__("numpy").array(image.convert("RGB"))).float() / 255
                    exif = image.getexif()
                self.assertLess(float((back - self.picture()).abs().mean()), 0.02)
                self.assertEqual(exif.get(0x0110), "prompt:{}")
                self.assertEqual(exif.get(0x010F), 'workflow:{"a": 1}')

    def test_transparency_is_kept_and_a_clean_save_has_no_metadata(self):
        from nodes._image_save_helpers import encode_image

        alpha = torch.ones(128, 128, 1)
        alpha[:, :64] = 0
        for name in self.formats():
            with self.subTest(format=name), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "x.img"
                encode_image(path, torch.cat([self.picture(), alpha], dim=-1), name, None)
                with Image.open(path) as image:
                    self.assertEqual(image.mode, "RGBA")
                    self.assertLess(image.getpixel((10, 60))[3], 10)
                    self.assertGreater(image.getpixel((110, 60))[3], 245)
                    self.assertFalse(dict(image.getexif()))

    def test_avif_without_support_says_what_to_do(self):
        from unittest.mock import patch
        from nodes import _image_save_helpers as helpers

        with patch.object(helpers, "avif_available", return_value=False), tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError, "Pillow 11.3"):
                helpers.encode_image(Path(tmp) / "x.avif", self.picture(), "avif lossy", None)
            self.assertEqual(list(Path(tmp).iterdir()), [])


class SaveImageLossyTests(SaveImageNodeTests):
    def test_a_missing_encoder_only_matters_when_something_is_written(self):
        from unittest.mock import patch
        from nodes import _image_save_helpers as helpers

        with tempfile.TemporaryDirectory() as tmp, patch.object(helpers, "avif_available", return_value=False):
            images = torch.rand(1, 32, 32, 3)
            settings = {"images": images, "filename_prefix": "x", "format": "avif lossy", "name_counter": False}
            with self.assertRaisesRegex(RuntimeError, "Pillow 11.3"):
                self.run_node(tmp, **settings)
            self.assertEqual([path for path in Path(tmp).rglob("*") if path.is_file()], [])
            (Path(tmp) / "x.avif").write_bytes(b"kept")
            self.run_node(tmp, **settings, on_existing="skip")
            self.assertEqual((Path(tmp) / "x.avif").read_bytes(), b"kept")

    def test_the_node_passes_quality_on_and_names_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            images = torch.rand(1, 64, 64, 3, generator=torch.Generator().manual_seed(2))
            low = self.run_node(tmp, images=images, filename_prefix="low", format="webp lossy", quality=10)
            high = self.run_node(tmp, images=images, filename_prefix="high", format="webp lossy", quality=100)
            low, high = Path(low["result"][0]), Path(high["result"][0])
            self.assertEqual((low.name, high.name), ("low_00001.webp", "high_00001.webp"))
            self.assertLess(low.stat().st_size, high.stat().st_size)


class SaveImageLocalModeTests(SaveImageNodeTests):
    def test_local_mode_appends_tags_and_takes_the_next_free_counter(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = self.run_node(tmp, filename_prefix="sets/shot", name_size=True)
            second = self.run_node(tmp, filename_prefix="sets/shot", name_size=True)
            self.assertEqual(Path(first["result"][0]).name, "shot_16x8_00001.png")
            self.assertEqual(Path(second["result"][0]).name, "shot_16x8_00002.png")
            self.assertEqual(Path(first["result"][0]).parent, Path(tmp) / "sets")
            self.assertEqual(first["ui"]["ausboss_saved_path"], ["sets/shot_16x8_00001.png"])

    def test_batch_tag_shares_one_counter(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_node(tmp, images=gradient_batch(2, 8, 16), filename_prefix="shot", name_batch=True)
            names = sorted(p.name for p in Path(tmp).glob("*.png"))
            self.assertEqual(names, ["shot_00001_b001.png", "shot_00001_b002.png"])
            self.assertEqual(Path(result["result"][0]).name, "shot_00001_b001.png")

    def test_counter_off_reuses_the_path_and_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = self.run_node(tmp, filename_prefix="shot", name_counter=False)
            second = self.run_node(tmp, filename_prefix="shot", name_counter=False)
            self.assertEqual(first["result"][0], second["result"][0])
            self.assertEqual([p.name for p in Path(tmp).glob("*.png")], ["shot.png"])

    def test_linked_filename_wins_and_a_blank_one_stops_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_node(tmp, exact_name="legacy", filename="from_upstream.jpg")
            self.assertEqual(Path(result["result"][0]).name, "from_upstream.png")
            with self.assertRaises(ValueError):
                self.run_node(tmp, filename="   ")

    def test_linked_caption_beats_the_legacy_box(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.run_node(tmp, exact_name="photo", caption="old", caption_text="new caption")
            self.assertEqual((Path(tmp) / "photo.txt").read_text(encoding="utf-8"), "new caption")
            for index, caption in enumerate(("", "   ", "\n")):
                name = f"blank{index}"
                self.run_node(tmp, exact_name=name, caption="old", caption_text=caption)
                self.assertFalse((Path(tmp) / f"{name}.txt").exists())
            self.run_node(tmp, exact_name="legacy", caption="old", caption_text=None)
            self.assertEqual((Path(tmp) / "legacy.txt").read_text(encoding="utf-8"), "old")

    def test_prefix_validation_rejects_escapes(self):
        node = node_save_image.AusBossSaveImage
        self.assertIsInstance(node.VALIDATE_INPUTS(filename_prefix="../x"), str)
        self.assertIs(node.VALIDATE_INPUTS(filename_prefix="a/b"), True)



class SaveImageLightPreviewTests(unittest.TestCase):
    """The small copy the node shows on its face instead of the full file."""

    def run_node(self, output_root, temp_root, **overrides):
        class FakeFolderPaths:
            @staticmethod
            def get_output_directory():
                return str(output_root)

            @staticmethod
            def get_temp_directory():
                return str(temp_root)

        values = {
            "images": gradient_batch(1, 64, 4096),
            "filename_prefix": "sheet",
            "format": "png",
            "save_metadata": False,
        }
        values.update(overrides)
        with patch.object(node_save_image, "folder_paths", FakeFolderPaths):
            return node_save_image.AusBossSaveImage().save(**values)

    def test_a_big_picture_gets_a_small_copy_and_the_file_stays_full_size(self):
        from nodes._image_save_helpers import PREVIEW_EDGE
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as temp:
            result = self.run_node(out, temp)
            (place,) = result["ui"]["ausboss_preview"]
            self.assertRegex(place, r"^ausboss_preview/[0-9a-f]{16}_000\.webp$")
            with Image.open(Path(temp) / place) as small:
                self.assertEqual(small.format, "WEBP")
                self.assertEqual(small.size, (PREVIEW_EDGE, 32))
            with Image.open(result["result"][0]) as saved:
                self.assertEqual(saved.size, (4096, 64))
            # The queue still lists the saved file, not the copy.
            self.assertEqual(result["ui"]["images"], [{"filename": "sheet_00001.png", "subfolder": "", "type": "output"}])

    def test_every_saved_picture_has_its_copy_in_order(self):
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as temp:
            result = self.run_node(out, temp, images=gradient_batch(3, 8, 16))
            places = result["ui"]["ausboss_preview"]
            self.assertEqual(len(places), len(result["ui"]["images"]))
            self.assertEqual([place[-8:] for place in places], ["000.webp", "001.webp", "002.webp"])
            for place in places:
                with Image.open(Path(temp) / place) as small:
                    self.assertEqual(small.size, (16, 8))

    def test_held_pictures_get_copies_too(self):
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as temp:
            result = self.run_node(out, temp, autosave=False)
            (place,) = result["ui"]["ausboss_preview"]
            self.assertTrue((Path(temp) / place).is_file())
            self.assertEqual(len(result["ui"]["ausboss_held"]), 1)

    def test_preview_off_writes_no_copy(self):
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as temp:
            result = self.run_node(out, temp, preview=False)
            self.assertEqual(result["ui"]["ausboss_preview"], [])
            self.assertFalse((Path(temp) / "ausboss_preview").exists())
            self.assertTrue(Path(result["result"][0]).is_file())

    def test_a_skipped_file_has_no_copy(self):
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as temp:
            (Path(out) / "photo.png").write_bytes(b"original")
            result = self.run_node(out, temp, exact_name="photo", on_existing="skip")
            self.assertEqual(result["ui"]["images"], [])
            self.assertEqual(result["ui"]["ausboss_preview"], [])

    def test_a_copy_that_cannot_be_written_never_stops_the_save(self):
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as temp:
            blocked = Path(temp) / "not_a_folder"
            blocked.write_text("x", encoding="utf-8")
            result = self.run_node(out, blocked)
            self.assertEqual(result["ui"]["ausboss_preview"], [])
            self.assertTrue(Path(result["result"][0]).is_file())


if __name__ == "__main__":
    unittest.main()
