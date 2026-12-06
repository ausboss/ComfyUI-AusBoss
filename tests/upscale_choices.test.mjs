// Upscale 🆎: which method an upscaler entry is, which settings it reads,
// which VAEs suit it, and the saved list of ticked upscalers.
import assert from "node:assert/strict";
import test from "node:test";
import {
  USES, defaultVae, methodOf, methodUses, parseCompareWith, runUses, serializeCompareWith, resolveTicks, tickRows, vaeFits, vaeOptions,
} from "../js/shared/upscale_choices.mjs";

const SEEDVR2 = "SeedVR2 · seedvr2_3b_int8_convrot.safetensors";
const KANDINSKY = "Kandinsky SR · kandinsky_image_sr_2.0_bf16.safetensors";
const MODEL = "Model · 4x-UltraSharp.pth";
const VAES = [
  "none",
  "ae.safetensors",
  "seedvr2_ema_vae_fp16.safetensors",
  "FLUX/flux_vae.safetensors",
  "Kandinsky/kandinsky_vae.safetensors",
  "sdxl_vae.safetensors",
  "my_ae.safetensors",
  "sub/ae.safetensors",
  "SeedVR2/SEEDVR2_vae.safetensors",
];

test("an entry's method comes from its label", () => {
  assert.equal(methodOf(SEEDVR2), "seedvr2");
  assert.equal(methodOf(KANDINSKY), "kandinsky");
  assert.equal(methodOf(MODEL), "classic");
  assert.equal(methodOf("Model · Upscale-Models/4x-AnimeSharp.pth"), "classic");
  assert.equal(methodOf("SeedVR2 · seedvr/seedvr2_7b.safetensors"), "seedvr2");
  assert.equal(methodOf("(no upscaler installed)"), null);
  assert.equal(methodOf("SeedVR2 · "), null, "a label with no file");
  assert.equal(methodOf("Other · x.pth"), null);
  assert.equal(methodOf(""), null);
  assert.equal(methodOf(undefined), null);
  assert.equal(methodOf(42), null);
});

test("each method reads only its own settings", () => {
  assert.deepEqual(USES.seedvr2, ["vae", "seed", "color_fix", "video"]);
  assert.deepEqual(USES.kandinsky, ["vae", "creativity"]);
  assert.deepEqual(USES.classic, []);
  assert.equal(methodUses(SEEDVR2, "seed"), true);
  assert.equal(methodUses(SEEDVR2, "creativity"), false);
  assert.equal(methodUses(KANDINSKY, "creativity"), true);
  assert.equal(methodUses(KANDINSKY, "seed"), false, "Kandinsky SR adds no noise");
  assert.equal(methodUses(KANDINSKY, "color_fix"), false);
  for (const name of ["vae", "seed", "creativity", "color_fix", "video"]) assert.equal(methodUses(MODEL, name), false, name);
  assert.equal(methodUses(KANDINSKY, "video"), false);
  assert.equal(methodUses("(no upscaler installed)", "vae"), false);
});

test("the VAE list holds only the VAEs that suit the method, in ComfyUI's order", () => {
  assert.deepEqual(vaeOptions(SEEDVR2, VAES), ["seedvr2_ema_vae_fp16.safetensors", "SeedVR2/SEEDVR2_vae.safetensors"]);
  assert.deepEqual(
    vaeOptions(KANDINSKY, VAES),
    ["ae.safetensors", "FLUX/flux_vae.safetensors", "Kandinsky/kandinsky_vae.safetensors", "sub/ae.safetensors"],
    "ae.safetensors by its exact name (not my_ae), flux or kandinsky anywhere in the path",
  );
  assert.deepEqual(vaeOptions(MODEL, VAES), []);
  assert.deepEqual(vaeOptions(SEEDVR2, []), []);
  assert.deepEqual(vaeOptions(SEEDVR2, undefined), []);
});

test("a method with no fitting VAE still offers the full list, so the row never goes blank", () => {
  const plain = ["none", "sdxl_vae.safetensors"];
  assert.deepEqual(vaeOptions(SEEDVR2, plain, { fallback: true }), plain);
  assert.deepEqual(vaeOptions(SEEDVR2, VAES, { fallback: true }), vaeOptions(SEEDVR2, VAES));
  assert.deepEqual(vaeOptions(MODEL, plain, { fallback: true }), plain);
});

test("the default VAE is the first that suits the method", () => {
  assert.equal(defaultVae(SEEDVR2, VAES), "seedvr2_ema_vae_fp16.safetensors");
  assert.equal(defaultVae(KANDINSKY, VAES), "ae.safetensors");
  assert.equal(defaultVae(MODEL, VAES), null);
  assert.equal(defaultVae(SEEDVR2, ["none", "sdxl_vae.safetensors"]), null);
});

test("Kandinsky SR's default is the FLUX VAE by its own name before any other flux file", () => {
  const list = ["none", "ZImageTurbo/ultrafluxVAEImproved_v10.safetensors", "ae.safetensors", "flux2-vae.safetensors"];
  assert.equal(defaultVae(KANDINSKY, list), "ae.safetensors");
  assert.equal(defaultVae(KANDINSKY, ["none", "FLUX/flux_vae.safetensors", "kandinsky_vae.safetensors"]), "FLUX/flux_vae.safetensors");
  assert.equal(defaultVae(KANDINSKY, ["none", "kandinsky_vae.safetensors"]), "kandinsky_vae.safetensors");
});

test("a VAE fits a method that reads one only when it is in that method's list", () => {
  assert.equal(vaeFits(SEEDVR2, "seedvr2_ema_vae_fp16.safetensors", VAES), true);
  assert.equal(vaeFits(SEEDVR2, "ae.safetensors", VAES), false);
  assert.equal(vaeFits(KANDINSKY, "ae.safetensors", VAES), true);
  assert.equal(vaeFits(KANDINSKY, "none", VAES), false);
  assert.equal(vaeFits(MODEL, "none", VAES), true, "a method with no VAE takes whatever is there");
  assert.equal(vaeFits(MODEL, "ae.safetensors", VAES), true);
});

test("the ticked upscalers come back from their saved text", () => {
  assert.deepEqual(parseCompareWith(JSON.stringify([SEEDVR2, MODEL])), [SEEDVR2, MODEL]);
  assert.deepEqual(parseCompareWith(""), []);
  assert.deepEqual(parseCompareWith("   "), []);
  assert.deepEqual(parseCompareWith(undefined), []);
  assert.deepEqual(parseCompareWith(null), []);
  assert.deepEqual(parseCompareWith("not json"), []);
  assert.deepEqual(parseCompareWith("{\"a\": 1}"), [], "an object is not a list");
  assert.deepEqual(parseCompareWith("\"one\""), []);
  assert.deepEqual(parseCompareWith(JSON.stringify([SEEDVR2, 3, null, MODEL, SEEDVR2, ""])), [SEEDVR2, MODEL],
    "only text entries, each once, never an empty one");
});

test("the ticked upscalers are saved as a JSON list the backend reads", () => {
  assert.equal(serializeCompareWith([SEEDVR2, MODEL]), JSON.stringify([SEEDVR2, MODEL]));
  assert.equal(serializeCompareWith([]), "[]");
  assert.equal(serializeCompareWith(undefined), "[]");
  assert.equal(serializeCompareWith([MODEL, MODEL, 7, ""]), JSON.stringify([MODEL]));
  assert.deepEqual(parseCompareWith(serializeCompareWith([KANDINSKY, SEEDVR2])), [KANDINSKY, SEEDVR2]);
});

test("a ticked upscaler that is not installed stays in the list so it can be unticked", () => {
  const installed = ["Model · a.pth", "Model · b.pth"];
  const rows = tickRows(installed, ["SeedVR2 · gone.safetensors", "Model · b.pth"]);
  assert.deepEqual(rows, [
    { choice: "Model · a.pth", missing: false },
    { choice: "Model · b.pth", missing: false },
    { choice: "SeedVR2 · gone.safetensors", missing: true },
  ]);
  assert.deepEqual(tickRows(installed, []), [
    { choice: "Model · a.pth", missing: false },
    { choice: "Model · b.pth", missing: false },
  ]);
});

test("a ticked upscaler saved by its file name finds the one copy in a subfolder", () => {
  const installed = ["Kandinsky SR · kandinsky/diffusion_pytorch_model.safetensors", "Model · a/x.pth", "Model · b/x.pth"];
  assert.deepEqual(
    resolveTicks(installed, ["Kandinsky SR · diffusion_pytorch_model.safetensors", "Model · x.pth", "Model · gone.pth"]),
    ["Kandinsky SR · kandinsky/diffusion_pytorch_model.safetensors", "Model · x.pth", "Model · gone.pth"],
  );
  assert.deepEqual(resolveTicks(installed, []), []);
});

test("Video shows while any SeedVR2 the run uses reads it: picked, or ticked with Compare open", () => {
  assert.equal(runUses({ upscaler: SEEDVR2 }, "video"), true);
  assert.equal(runUses({ upscaler: MODEL }, "video"), false);
  const ticked = serializeCompareWith([MODEL, SEEDVR2]);
  assert.equal(runUses({ upscaler: MODEL, compare: true, compare_with: ticked }, "video"), true);
  assert.equal(runUses({ upscaler: MODEL, compare: false, compare_with: ticked }, "video"), false, "Compare closed: only the pick runs");
  assert.equal(runUses({ upscaler: MODEL, compare: true, compare_with: serializeCompareWith([KANDINSKY]) }, "video"), false);
  assert.equal(runUses({ upscaler: MODEL, compare: true, compare_with: "not json" }, "video"), false);
  assert.equal(runUses(undefined, "video"), false);
});

test("a saved label that names a built-in word is no method and breaks nothing", () => {
  for (const label of ["constructor · gone.safetensors", "toString · x", "__proto__ · y"]) {
    assert.equal(methodOf(label), null, label);
    assert.equal(methodUses(label, "video"), false, label);
  }
  const ticked = JSON.stringify(["constructor · gone.safetensors"]);
  assert.equal(runUses({ upscaler: MODEL, compare: true, compare_with: ticked }, "video"), false);
});
