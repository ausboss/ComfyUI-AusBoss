from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if "nodes" in sys.modules and not hasattr(sys.modules["nodes"], "__path__"):
    del sys.modules["nodes"]

from nodes import _preview_helpers, _upscale_methods as methods, node_upscale
from nodes._upscale_store import STORE

CALLS: list = []
TINTS: dict = {}
SEEDVR = "SeedVR2 · seedvr2_3b.safetensors"
MODEL = "Model · 4x-UltraSharp.pth"
OTHER = "Model · 2x-Other.pth"


def fake_method(key):
    def run(image, filename, height, width, **settings):
        CALLS.append((key, filename, tuple(image.shape), settings))
        out = torch.nn.functional.interpolate(image.movedim(-1, 1), size=(height, width), mode="nearest").movedim(1, -1)
        tint = TINTS.setdefault((key, filename), 0.1 * (len(TINTS) + 1))
        return (out * 0.3 + tint).clamp(0, 1)
    return run


class Folders:
    def __init__(self, temp):
        self.temp = temp

    def get_filename_list(self, folder):
        return {
            "diffusion_models": ["seedvr2_3b.safetensors"],
            "upscale_models": ["4x-UltraSharp.pth", "2x-Other.pth"],
            "vae": ["seedvr2_vae.safetensors", "ae.safetensors"],
        }.get(folder, [])

    def get_full_path(self, folder, name):
        return None

    def get_temp_directory(self):
        return self.temp

    def get_save_image_path(self, prefix, output_dir, _w, _h):
        os.makedirs(output_dir, exist_ok=True)
        return output_dir, prefix, len(os.listdir(output_dir)), "", prefix


class FakeMM:
    OOM_EXCEPTION = torch.cuda.OutOfMemoryError
    unloads = 0
    interrupt_after = None

    @classmethod
    def unload_all_models(cls):
        cls.unloads += 1

    @classmethod
    def soft_empty_cache(cls):
        pass

    @classmethod
    def throw_exception_if_processing_interrupted(cls):
        if cls.interrupt_after is not None and len(CALLS) >= cls.interrupt_after:
            raise InterruptedError("stopped")


class NodeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        folders = Folders(self.temp.name)
        self.patches = [
            patch.dict(sys.modules, {"folder_paths": folders}),
            patch.object(_preview_helpers, "folder_paths", folders),
            patch.object(node_upscale, "_mm", lambda: FakeMM),
        ]
        for p in self.patches:
            p.start()
        self.saved = dict(methods.METHODS)
        for key in ("seedvr2", "classic", "kandinsky"):
            methods.wire(key, fake_method(key))
        CALLS.clear()
        TINTS.clear()
        STORE.clear_all()
        FakeMM.unloads = 0
        FakeMM.interrupt_after = None
        self.node = node_upscale.AusBossUpscale()

    def tearDown(self):
        methods.METHODS.clear()
        methods.METHODS.update(self.saved)
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def run_node(self, image=None, upscaler=MODEL, compare=False, compare_with=(), unique_id="7", **over):
        args = dict(image=torch.rand(1, 40, 60, 3) if image is None else image, upscaler=upscaler, scale=2.0,
                    vae="seedvr2_vae.safetensors", creativity=4, seed=3, color_fix="lab",
                    compare=compare, compare_with=json.dumps(list(compare_with)), unique_id=unique_id)
        args.update(over)
        return self.node.upscale(**args)

    def temp_files(self):
        return sorted(os.listdir(self.temp.name))

    def test_inputs_in_spec_order(self):
        types_ = node_upscale.AusBossUpscale.INPUT_TYPES()
        self.assertEqual(list(types_["required"]), ["image", "upscaler", "scale", "vae", "creativity", "seed", "color_fix"])
        self.assertEqual(list(types_["optional"]), ["compare", "compare_with", "video"])
        self.assertIs(types_["optional"]["video"][1]["default"], False)
        self.assertEqual(node_upscale.AusBossUpscale.RETURN_TYPES, ("IMAGE", "IMAGE"))
        self.assertEqual(node_upscale.AusBossUpscale.RETURN_NAMES, ("image", "compare_images"))
        self.assertEqual(types_["required"]["color_fix"][1]["default"], "lab")
        self.assertIn("none", types_["required"]["vae"][0])

    def test_closed_runs_one_and_writes_nothing(self):
        out = self.run_node(compare=False, compare_with=[SEEDVR, OTHER])
        self.assertEqual([c[0] for c in CALLS], ["classic"])
        self.assertNotIn("ui", out)
        self.assertEqual(self.temp_files(), [])
        image, compared = out["result"]
        self.assertEqual(tuple(image.shape), (1, 80, 120, 3))
        self.assertEqual(tuple(compared.shape), (1, 80, 120, 3))

    def test_settings_per_method(self):
        self.run_node(upscaler=SEEDVR)
        _, filename, _, settings = CALLS[0]
        self.assertEqual(filename, "seedvr2_3b.safetensors")
        self.assertEqual(settings, {"vae": "seedvr2_vae.safetensors", "seed": 3, "color_fix": "lab", "video": False})
        CALLS.clear()
        self.run_node(upscaler=MODEL)
        self.assertEqual(CALLS[0][3], {})

    def test_video_hands_seedvr2_the_whole_clip(self):
        clip = torch.rand(9, 40, 60, 3)
        image, _ = self.run_node(image=clip, upscaler=SEEDVR, video=True)["result"]
        self.assertEqual(len(CALLS), 1)
        self.assertEqual(CALLS[0][2], (9, 40, 60, 3))
        self.assertIs(CALLS[0][3]["video"], True)
        self.assertEqual(tuple(image.shape), (9, 80, 120, 3))

    def test_pictures_go_one_by_one(self):
        self.run_node(image=torch.rand(3, 40, 60, 3), upscaler=SEEDVR, video=False)
        self.assertEqual([c[2] for c in CALLS], [(1, 40, 60, 3)] * 3)

    def test_video_changes_nothing_for_a_model(self):
        self.run_node(image=torch.rand(3, 40, 60, 3), upscaler=MODEL, video=True)
        self.assertEqual([c[2] for c in CALLS], [(1, 40, 60, 3)] * 3)
        self.assertEqual(CALLS[0][3], {})

    def test_compare_gives_each_method_its_own_vae(self):
        out = self.run_node(upscaler=MODEL, vae="none", compare=True, compare_with=[SEEDVR])
        seedvr = [c for c in CALLS if c[0] == "seedvr2"]
        self.assertEqual(seedvr[0][3]["vae"], "seedvr2_vae.safetensors")
        self.assertIsNone(out["ui"]["upscale_compare"][0]["tabs"][1]["skipped"])

    def test_compare_keeps_a_vae_that_fits(self):
        self.run_node(upscaler=MODEL, vae="seedvr2_vae.safetensors", compare=True, compare_with=[SEEDVR])
        self.assertEqual([c for c in CALLS if c[0] == "seedvr2"][0][3]["vae"], "seedvr2_vae.safetensors")

    def test_compare_skips_a_method_without_vae(self):
        with patch.object(Folders, "get_filename_list", lambda self, folder: {
                "diffusion_models": ["seedvr2_3b.safetensors"], "upscale_models": ["4x-UltraSharp.pth"],
                "vae": ["ae.safetensors"]}.get(folder, [])):
            out = self.run_node(upscaler=MODEL, vae="none", compare=True, compare_with=[SEEDVR])
        tabs = out["ui"]["upscale_compare"][0]["tabs"]
        self.assertEqual(tabs[1]["skipped"], node_upscale.VAE_NOT_FOUND)
        self.assertFalse([c for c in CALLS if c[0] == "seedvr2"])

    def test_picked_method_needs_a_vae(self):
        with self.assertRaisesRegex(ValueError, "VAE"):
            self.run_node(upscaler=SEEDVR, vae="none")
        self.assertFalse(CALLS)

    def test_prompt_check_is_the_nodes_own(self):
        import inspect
        check = node_upscale.AusBossUpscale.VALIDATE_INPUTS
        self.assertEqual(set(inspect.signature(check).parameters) - {"cls"}, {"upscaler", "vae"})
        self.assertIn("not-here.pth", check(upscaler="Model · not-here.pth", vae="none"))
        self.assertIs(check(upscaler=MODEL, vae="gone_from_another_pc.safetensors"), True)  # unused VAE
        self.assertIn("VAE", check(upscaler=SEEDVR, vae="none"))
        self.assertIn("gone.safetensors", check(upscaler=SEEDVR, vae="gone.safetensors"))
        self.assertIs(check(upscaler=SEEDVR, vae="seedvr2_vae.safetensors"), True)
        self.assertIs(check(upscaler=None, vae=None), True)  # wired from another node

    def test_entry_by_file_name_finds_a_copy_in_a_subfolder(self):
        lists = {"diffusion_models": ["seedvr2_3b.safetensors"],
                 "upscale_models": ["sub/4x-UltraSharp.pth", "a/2x-Other.pth", "b/2x-Other.pth"],
                 "vae": ["seedvr2_vae.safetensors"]}
        with patch.object(Folders, "get_filename_list", lambda self, folder: lists.get(folder, [])):
            found = node_upscale.AusBossUpscale._installed("Model · 4x-UltraSharp.pth")
            self.assertEqual(found[1], "sub/4x-UltraSharp.pth")
            self.assertIsNone(node_upscale.AusBossUpscale._installed("Model · 2x-Other.pth"))  # two copies: ask
            self.assertIsNone(node_upscale.AusBossUpscale._installed("SeedVR2 · 4x-UltraSharp.pth"))  # another kind
            out = self.run_node(upscaler="Model · 4x-UltraSharp.pth", compare=True, compare_with=["Model · 4x-UltraSharp.pth"])
        self.assertEqual(CALLS[0][1], "sub/4x-UltraSharp.pth")
        self.assertIsNone(out["ui"]["upscale_compare"][0]["tabs"][0]["skipped"])

    def test_a_kandinsky_entry_runs_the_kandinsky_file_that_is_here(self):
        """The full and the compressed file are one model, so a workflow saved with either runs with either."""
        official = "Kandinsky-ImageSR-2.0-INT8-ConvRot.safetensors"
        saved = "Kandinsky SR · kandinsky_image_sr_2.0/diffusion_pytorch_model.safetensors"
        installed = node_upscale.AusBossUpscale._installed
        with patch.object(methods, "_kandinsky_files", lambda names: [official]):
            self.assertEqual(installed(saved)[1], official)
            self.assertIs(node_upscale.AusBossUpscale.VALIDATE_INPUTS(upscaler=saved, vae="ae.safetensors"), True)
        with patch.object(methods, "_kandinsky_files", lambda names: [official, "sr/diffusion_pytorch_model.safetensors"]):
            self.assertEqual(installed(saved)[1], "sr/diffusion_pytorch_model.safetensors")  # its own file first
        with patch.object(methods, "_kandinsky_files", lambda names: []):
            self.assertIsNone(installed(saved))

    def test_open_runs_each_once_in_order(self):
        out = self.run_node(compare=True, compare_with=[SEEDVR, MODEL, OTHER])
        self.assertEqual([(c[0], c[1]) for c in CALLS], [
            ("classic", "4x-UltraSharp.pth"), ("seedvr2", "seedvr2_3b.safetensors"), ("classic", "2x-Other.pth"),
        ])
        self.assertGreaterEqual(FakeMM.unloads, 3)
        payload = out["ui"]["upscale_compare"][0]
        self.assertEqual([tab["choice"] for tab in payload["tabs"]], [SEEDVR, MODEL, OTHER])
        for tab in payload["tabs"]:
            self.assertEqual((tab["width"], tab["height"]), (120, 80))
            self.assertIsNone(tab["skipped"])
            self.assertEqual(tab["preview"]["type"], "temp")
        self.assertEqual(payload["input"]["type"], "temp")
        self.assertEqual(tuple(out["result"][1].shape), (3, 80, 120, 3))

    def test_held_result_reused(self):
        image = torch.rand(1, 40, 60, 3)
        self.run_node(image=image, compare=True, compare_with=[SEEDVR])
        CALLS.clear()
        out = self.run_node(image=image, upscaler=SEEDVR, compare=True, compare_with=[MODEL])
        self.assertEqual(CALLS, [])
        self.assertEqual([tab["choice"] for tab in out["ui"]["upscale_compare"][0]["tabs"]], [SEEDVR, MODEL])

    def test_closing_drops_held_results(self):
        image = torch.rand(1, 40, 60, 3)
        self.run_node(image=image, compare=True, compare_with=[SEEDVR])
        self.run_node(image=image, compare=False)
        self.assertFalse(STORE._scopes)

    def test_missing_tab_skipped(self):
        out = self.run_node(compare=True, compare_with=["Model · not-here.pth", "Nope · x"])
        tabs = out["ui"]["upscale_compare"][0]["tabs"]
        self.assertEqual([tab["skipped"] for tab in tabs], [None, "file not found", "file not found"])
        self.assertIsNone(tabs[1]["preview"])
        self.assertEqual(tuple(out["result"][1].shape), (1, 80, 120, 3))

    def test_missing_picked_raises(self):
        with self.assertRaises(ValueError) as caught:
            self.run_node(upscaler="Model · not-here.pth")
        self.assertIn("not-here.pth", str(caught.exception))

    def test_oom_tab_skipped(self):
        def broke(*_, **__):
            raise torch.cuda.OutOfMemoryError("CUDA out of memory")
        methods.wire("seedvr2", broke)
        out = self.run_node(compare=True, compare_with=[SEEDVR])
        tabs = out["ui"]["upscale_compare"][0]["tabs"]
        self.assertEqual(tabs[1]["skipped"], "ran out of memory on this card")
        with self.assertRaises(torch.cuda.OutOfMemoryError):
            self.run_node(upscaler=SEEDVR)  # the picked one is not hidden

    def test_cancel_keeps_the_last_comparison(self):
        image = torch.rand(1, 40, 60, 3)
        first = self.run_node(image=image, compare=True, compare_with=[MODEL, SEEDVR])["ui"]["upscale_compare"][0]
        FakeMM.interrupt_after = len(CALLS) + 1
        with self.assertRaises(InterruptedError):
            self.run_node(image=torch.rand(1, 40, 60, 3), compare=True, compare_with=[MODEL, SEEDVR, OTHER])
        self.assertTrue(STORE.cut_patch(first["run"], 1, "b", 0, 0, 8, 8))

    def test_cancel_counts_when_everything_is_held(self):
        image = torch.rand(1, 40, 60, 3)
        self.run_node(image=image, compare=True, compare_with=[MODEL, SEEDVR])
        FakeMM.interrupt_after = 0
        with self.assertRaises(InterruptedError):
            self.run_node(image=image, compare=True, compare_with=[MODEL, SEEDVR])

    def test_batch_and_rgba(self):
        for image in (torch.rand(3, 20, 30, 4), torch.rand(2, 20, 30, 1)):
            CALLS.clear()
            out = self.run_node(image=image, compare=True, compare_with=[OTHER])
            self.assertEqual(tuple(out["result"][0].shape), (image.shape[0], 40, 60, 3))
            self.assertEqual(tuple(out["result"][1].shape), (image.shape[0] * 2, 40, 60, 3))
            self.assertTrue(all(c[2][0] == 1 and c[2][3] == 3 for c in CALLS))

    def test_two_nodes_apart(self):
        image = torch.rand(1, 40, 60, 3)
        one = self.run_node(image=image, compare=True, compare_with=[SEEDVR], unique_id="1")["ui"]["upscale_compare"][0]
        self.node = node_upscale.AusBossUpscale()
        two = self.run_node(image=image, compare=True, compare_with=[OTHER], unique_id="2")["ui"]["upscale_compare"][0]
        self.assertNotEqual(one["run"], two["run"])
        self.assertTrue(STORE.cut_patch(one["run"], 1, "b", 0, 0, 8, 8))
        self.assertTrue(STORE.cut_patch(two["run"], 1, "b", 0, 0, 8, 8))

    def test_same_node_id_in_two_workflows_apart(self):
        image = torch.rand(1, 40, 60, 3)
        runs = []
        for workflow in ("wf-a", "wf-b"):
            self.node = node_upscale.AusBossUpscale()
            out = self.run_node(image=image, compare=True, compare_with=[SEEDVR], unique_id="7",
                                extra_pnginfo={"workflow": {"id": workflow}})
            runs.append(out["ui"]["upscale_compare"][0]["run"])
        for run in runs:
            self.assertTrue(STORE.cut_patch(run, 1, "b", 0, 0, 8, 8))
        self.node = node_upscale.AusBossUpscale()
        self.run_node(image=image, compare=False, unique_id="7", extra_pnginfo={"workflow": {"id": "wf-a"}})
        self.assertTrue(STORE.cut_patch(runs[1], 1, "b", 0, 0, 8, 8))

    def test_batch_follows_the_tabs_not_the_pick(self):
        image = torch.rand(1, 40, 60, 3)
        ticks = [SEEDVR, MODEL, OTHER]
        first = self.run_node(image=image, upscaler=MODEL, compare=True, compare_with=ticks)
        self.assertEqual(CALLS[0][0:2], ("classic", "4x-UltraSharp.pth"))  # the picked one runs first
        second = self.run_node(image=image, upscaler=OTHER, compare=True, compare_with=ticks)
        names = [tab["choice"] for tab in second["ui"]["upscale_compare"][0]["tabs"]]
        self.assertEqual(names, ticks)
        self.assertTrue(torch.equal(first["result"][1], second["result"][1]))
        self.assertTrue(torch.equal(second["result"][0], second["result"][1][2:3]))

    def test_held_pick_gives_the_same_pixels(self):
        image = torch.rand(1, 40, 60, 3)
        ticks = [MODEL, SEEDVR]
        first = self.run_node(image=image, upscaler=MODEL, compare=True, compare_with=ticks)
        CALLS.clear()
        second = self.run_node(image=image, upscaler=SEEDVR, compare=True, compare_with=ticks)
        self.assertEqual(CALLS, [])
        self.assertTrue(torch.equal(second["result"][0], first["result"][1][1:2]))

    def test_compare_size_limit(self):
        with self.assertRaisesRegex(ValueError, "Tick fewer"):
            self.run_node(image=torch.rand(1, 2500, 2500, 3), scale=4.0, compare=True, compare_with=[MODEL, SEEDVR, OTHER])
        self.assertEqual(CALLS, [])

    def test_output_sizes_exact(self):
        for upscaler in (SEEDVR, MODEL):
            out = self.run_node(image=torch.rand(1, 767, 1023, 3), upscaler=upscaler, scale=1.5)
            self.assertEqual(tuple(out["result"][0].shape), (1, 1150, 1534, 3))

    def test_too_big_refused(self):
        with self.assertRaises(ValueError):
            self.run_node(image=torch.rand(1, 4000, 4000, 3), scale=4.0)
        self.assertEqual(CALLS, [])

    def test_preview_capped(self):
        out = self.run_node(image=torch.rand(1, 1200, 1600, 3), compare=True)
        preview = out["ui"]["upscale_compare"][0]["tabs"][0]["preview"]
        self.assertLessEqual(preview["width"] * preview["height"], node_upscale.PREVIEW_PIXELS)

    def test_bad_compare_with_is_empty(self):
        out = self.node.upscale(image=torch.rand(1, 40, 60, 3), upscaler=MODEL, scale=2.0, vae="none", creativity=4,
                                seed=0, color_fix="lab", compare=True, compare_with="{not json", unique_id="7")
        self.assertEqual(len(out["ui"]["upscale_compare"][0]["tabs"]), 1)


    def test_a_wrapped_out_of_memory_skips_a_compared_tab(self):
        def broke(*_, **__):
            try:
                raise torch.cuda.OutOfMemoryError("CUDA out of memory")
            except torch.cuda.OutOfMemoryError as error:
                raise RuntimeError("SeedVR2PostProcessing: color correction OOM at one frame") from error
        methods.wire("seedvr2", broke)
        out = self.run_node(compare=True, compare_with=[SEEDVR])
        self.assertEqual(out["ui"]["upscale_compare"][0]["tabs"][1]["skipped"], "ran out of memory on this card")

        def other(*_, **__):
            raise RuntimeError("something else")
        methods.wire("seedvr2", other)
        with self.assertRaisesRegex(RuntimeError, "something else"):
            self.run_node(compare=True, compare_with=[SEEDVR], unique_id="8")

    def test_a_vae_of_another_kind_skips_a_compared_tab(self):
        def wrong(*_, **__):
            node_upscale._upscale_seedvr2._cache.update(key="loaded")
            raise methods.WrongVae("Upscale: wrong VAE")
        methods.wire("seedvr2", wrong)
        out = self.run_node(compare=True, compare_with=[SEEDVR])
        self.assertEqual(out["ui"]["upscale_compare"][0]["tabs"][1]["skipped"], "its VAE does not suit it")
        self.assertEqual(node_upscale._upscale_seedvr2._cache, {}, "the skipped tab lets go of what it loaded")
        with self.assertRaises(methods.WrongVae):
            self.run_node(upscaler=SEEDVR, compare=True, compare_with=[MODEL], unique_id="8")

    def test_cancel_lets_go_of_the_running_model(self):
        def cancelled(*_, **__):
            node_upscale._upscale_seedvr2._cache.update(key="loaded")  # loaded, then stopped while sampling
            raise InterruptedError("stopped")
        methods.wire("seedvr2", cancelled)
        with self.assertRaises(InterruptedError):
            self.run_node(upscaler=SEEDVR, compare=True, compare_with=[OTHER])
        self.assertEqual(FakeMM.unloads, 1)
        self.assertEqual(node_upscale._upscale_seedvr2._cache, {})

    def test_only_a_real_out_of_memory_skips_a_tab(self):
        def named(*_, **__):
            raise RuntimeError("could not read models/Out of Memory.safetensors")
        methods.wire("seedvr2", named)
        with self.assertRaisesRegex(RuntimeError, "could not read"):
            self.run_node(compare=True, compare_with=[SEEDVR])

        class CardError(RuntimeError):
            error_code = 2  # how a newer torch reports a full card

        def full(*_, **__):
            raise CardError("terse")
        methods.wire("seedvr2", full)
        with patch.object(FakeMM, "is_oom", staticmethod(lambda error: getattr(error, "error_code", None) == 2), create=True):
            out = self.run_node(compare=True, compare_with=[SEEDVR], unique_id="8")
        self.assertEqual(out["ui"]["upscale_compare"][0]["tabs"][1]["skipped"], "ran out of memory on this card")

    def test_a_failed_clean_up_never_hides_the_cancel(self):
        def cancelled(*_, **__):
            raise InterruptedError("stopped")
        methods.wire("seedvr2", cancelled)

        def broken_unload(cls):
            raise RuntimeError("CUDA error while freeing")
        with patch.object(FakeMM, "unload_all_models", classmethod(broken_unload)), self.assertRaises(InterruptedError):
            self.run_node(upscaler=SEEDVR, compare=True, compare_with=[OTHER])

    def test_one_file_ticked_under_two_names_runs_once(self):
        lists = {"diffusion_models": ["seedvr2_3b.safetensors"],
                 "upscale_models": ["sub/4x-UltraSharp.pth", "2x-Other.pth"],
                 "vae": ["seedvr2_vae.safetensors"]}
        with patch.object(Folders, "get_filename_list", lambda self, folder: lists.get(folder, [])):
            out = self.run_node(upscaler=MODEL, compare=True, compare_with=["Model · sub/4x-UltraSharp.pth", OTHER])
        self.assertEqual([c[1] for c in CALLS], ["sub/4x-UltraSharp.pth", "2x-Other.pth"])
        self.assertEqual([tab["choice"] for tab in out["ui"]["upscale_compare"][0]["tabs"]], [MODEL, OTHER])
        self.assertEqual(tuple(out["result"][1].shape), (2, 80, 120, 3))

    def test_missing_tabs_do_not_count_toward_the_size_limit(self):
        with patch.object(node_upscale, "COMPARE_LIMIT_MP", 0.02):  # two 80 x 120 results fit, three do not
            self.run_node(compare=True, compare_with=[MODEL, "Model · gone.pth", "Model · not-here.pth"])
            with self.assertRaisesRegex(ValueError, "Tick fewer"):
                self.run_node(compare=True, compare_with=[MODEL, SEEDVR, OTHER])

    def test_a_failed_preview_write_keeps_the_last_comparison(self):
        image = torch.rand(1, 40, 60, 3)
        first = self.run_node(image=image, compare=True, compare_with=[MODEL, SEEDVR])["ui"]["upscale_compare"][0]

        real = node_upscale.save_temp_preview

        def full(picture, *args, **kwargs):
            if tuple(picture.shape[1:3]) == (40, 60):  # the input's preview, written last
                raise OSError(28, "No space left on device")
            return real(picture, *args, **kwargs)
        with patch.object(node_upscale, "save_temp_preview", full), self.assertRaises(OSError):
            self.run_node(image=torch.rand(1, 40, 60, 3), compare=True, compare_with=[MODEL, OTHER])
        self.assertTrue(STORE.cut_patch(first["run"], 1, "b", 0, 0, 8, 8))


if __name__ == "__main__":
    unittest.main()
