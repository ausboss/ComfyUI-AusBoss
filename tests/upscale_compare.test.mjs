// Upscale 🆎's Compare section: reading a run's message, the tab order,
// where a 1:1 patch is cut, and what a picked tab writes.
import assert from "node:assert/strict";
import test from "node:test";
import {
  PATCH_LIMIT, VIEWS, defaultTicks, fittedRect, orderTabs, panPatch, patchRequest, pickTab, tabMeta, tabName,
  tabsFromMessage, visibleTab,
} from "../js/shared/upscale_compare.mjs";

const SEEDVR2 = "SeedVR2 · seedvr2_3b_int8_convrot.safetensors";
const KANDINSKY = "Kandinsky SR · kandinsky_image_sr_2.0_bf16.safetensors";
const MODEL = "Model · Upscale-Models/4x-UltraSharp.pth";
const OTHER = "Model · 2xNomosUni_esrgan_multijpg.pth";

const preview = (name) => ({ filename: `${name}.png`, subfolder: "", type: "temp", width: 1000, height: 800 });
const message = () => ({
  upscale_compare: [{
    run: "abc123",
    picked: MODEL,
    input: preview("input"),
    tabs: [
      { choice: MODEL, seconds: 1.2, width: 2000, height: 1600, preview: preview("m"), skipped: null },
      { choice: SEEDVR2, seconds: null, width: 2000, height: 1600, preview: null, skipped: "ran out of memory on this card" },
      { choice: KANDINSKY, seconds: 30.4, width: 2000, height: 1600, preview: preview("k"), skipped: null },
    ],
  }],
});

test("three views, in the order the switch shows them", () => {
  assert.deepEqual(VIEWS, ["result", "wipe", "side"]);
  assert.equal(PATCH_LIMIT, 1024);
});

test("a run's message gives its tabs, each with the index the patch route knows it by", () => {
  const read = tabsFromMessage(message());
  assert.equal(read.run, "abc123");
  assert.equal(read.picked, MODEL);
  assert.equal(read.input.filename, "input.png");
  assert.deepEqual(read.tabs.map((tab) => [tab.index, tab.choice]), [[0, MODEL], [1, SEEDVR2], [2, KANDINSKY]]);
  assert.equal(read.tabs[1].skipped, "ran out of memory on this card");
  assert.equal(read.tabs[1].preview, null);
});

test("a message without a comparison gives nothing", () => {
  assert.equal(tabsFromMessage(null), null);
  assert.equal(tabsFromMessage(undefined), null);
  assert.equal(tabsFromMessage({}), null);
  assert.equal(tabsFromMessage({ upscale_compare: [] }), null);
  assert.equal(tabsFromMessage({ upscale_compare: [{ run: "", tabs: [] }] }), null, "no run");
  assert.equal(tabsFromMessage({ upscale_compare: [{ run: "x", tabs: "nope" }] }), null);
  assert.equal(tabsFromMessage({ images: [preview("x")] }), null);
  const odd = tabsFromMessage({ upscale_compare: [{ run: "x", tabs: [null, { choice: 5 }, { choice: MODEL }] }] });
  assert.deepEqual(odd.tabs.map((tab) => [tab.index, tab.choice]), [[2, MODEL]], "an entry with no name is dropped, the index kept");
  assert.equal(odd.input, null);
});

test("tabs show in the ticked order, the picked one included, and a new pick does not shuffle them", () => {
  const { tabs } = tabsFromMessage(message());
  const ticked = [SEEDVR2, MODEL, KANDINSKY];
  assert.deepEqual(orderTabs(tabs, ticked).map((tab) => tab.choice), ticked);
  // The server sends the picked one first; another pick changes that, not the tabs.
  const repicked = [tabs[2], tabs[0], tabs[1]].map((tab, index) => ({ ...tab, index }));
  assert.deepEqual(orderTabs(repicked, ticked).map((tab) => tab.choice), ticked);
  assert.deepEqual(orderTabs(repicked, ticked).map((tab) => tab.index), [2, 1, 0], "each keeps its own route index");
  // A picked upscaler that is not ticked leads; the rest keep the server's order.
  assert.deepEqual(orderTabs(tabs, [KANDINSKY]).map((tab) => tab.choice), [MODEL, KANDINSKY, SEEDVR2]);
  assert.deepEqual(orderTabs(tabs, []).map((tab) => tab.choice), [MODEL, SEEDVR2, KANDINSKY]);
  assert.deepEqual(orderTabs([], [MODEL]), []);
});

test("the tab on show is the picked upscaler's, else the first with a result", () => {
  const tabs = orderTabs(tabsFromMessage(message()).tabs, [SEEDVR2, MODEL, KANDINSKY]);
  assert.equal(visibleTab(tabs, MODEL), 1);
  assert.equal(visibleTab(tabs, KANDINSKY), 2);
  assert.equal(visibleTab(tabs, OTHER), 1, "not among the tabs: the first that has a result");
  assert.equal(visibleTab(tabs, SEEDVR2), 0, "a skipped tab can still be on show: it says why");
  assert.equal(visibleTab([], MODEL), -1);
});

test("picking a tab names its upscaler; a skipped tab picks nothing", () => {
  const tabs = tabsFromMessage(message()).tabs;
  assert.equal(pickTab(0, tabs), MODEL);
  assert.equal(pickTab(2, tabs), KANDINSKY);
  assert.equal(pickTab(1, tabs), null);
  assert.equal(pickTab(7, tabs), null);
  assert.equal(pickTab(-1, tabs), null);
  assert.equal(pickTab(0, null), null);
});

test("a tab is named by its file, and says how long it took and how big it is, or why it was skipped", () => {
  assert.equal(tabName(MODEL), "4x-UltraSharp");
  assert.equal(tabName(SEEDVR2), "SeedVR2 3b_int8_convrot");
  assert.equal(tabName("SeedVR2 · seedvr/seedvr2_7b.safetensors"), "SeedVR2 7b");
  assert.equal(tabName(KANDINSKY), "Kandinsky SR");
  assert.equal(tabName("odd"), "odd");
  const [done, skipped] = tabsFromMessage(message()).tabs;
  assert.equal(tabMeta(done), "1.2 s · 2000×1600");
  assert.equal(tabMeta(skipped), "ran out of memory on this card");
  assert.equal(tabMeta({ seconds: 0, width: 10, height: 20 }), "0 s · 10×20", "a held result is ready at once");
  assert.equal(tabMeta({ seconds: 75.04, width: 4096, height: 4096 }), "75 s · 4096×4096");
  assert.equal(tabMeta({ seconds: null, width: 0, height: 0, skipped: null }), "");
});

test("a fresh Compare section ticks the picked upscaler and one of another kind", () => {
  const all = [SEEDVR2, KANDINSKY, MODEL, OTHER];
  assert.deepEqual(defaultTicks(MODEL, all), [MODEL, SEEDVR2]);
  assert.deepEqual(defaultTicks(SEEDVR2, all), [SEEDVR2, KANDINSKY]);
  assert.deepEqual(defaultTicks(MODEL, [MODEL, OTHER]), [MODEL, OTHER], "only one kind: the next one");
  assert.deepEqual(defaultTicks(MODEL, [MODEL]), [MODEL]);
  assert.deepEqual(defaultTicks("(no upscaler installed)", ["(no upscaler installed)"]), []);
});

test("a picture sits in its box at its own shape, centred", () => {
  assert.deepEqual(fittedRect({ left: 0, top: 0, width: 400, height: 200 }, { width: 1000, height: 1000 }),
    { left: 100, top: 0, width: 200, height: 200 });
  assert.deepEqual(fittedRect({ left: 10, top: 20, width: 400, height: 400 }, { width: 2000, height: 1000 }),
    { left: 10, top: 120, width: 400, height: 200 });
  assert.equal(fittedRect({ left: 0, top: 0, width: 0, height: 100 }, { width: 10, height: 10 }), null);
  assert.equal(fittedRect({ left: 0, top: 0, width: 100, height: 100 }, { width: 0, height: 10 }), null);
});

test("a 1:1 patch is centred on the click, at most 1024 a side, inside the result", () => {
  const stage = { left: 0, top: 0, width: 400, height: 400 };
  const result = { width: 4000, height: 4000 };
  // The middle of the shown picture is the middle of the result.
  assert.deepEqual(patchRequest({ clickX: 200, clickY: 200, stage, result }), { x: 1488, y: 1488, w: 1024, h: 1024 });
  // The window asked for is the stage's own size when that is smaller.
  assert.deepEqual(patchRequest({ clickX: 200, clickY: 200, stage, result, view: { width: 300, height: 200 } }),
    { x: 1850, y: 1900, w: 300, h: 200 });
  // Corners clamp inside.
  assert.deepEqual(patchRequest({ clickX: 0, clickY: 0, stage, result }), { x: 0, y: 0, w: 1024, h: 1024 });
  assert.deepEqual(patchRequest({ clickX: 400, clickY: 400, stage, result }), { x: 2976, y: 2976, w: 1024, h: 1024 });
  assert.deepEqual(patchRequest({ clickX: -50, clickY: 900, stage, result }), { x: 0, y: 2976, w: 1024, h: 1024 }, "a click outside the picture clamps");
  // A result smaller than 1024 is cut whole.
  assert.deepEqual(patchRequest({ clickX: 300, clickY: 10, stage, result: { width: 600, height: 300 } }), { x: 0, y: 0, w: 600, h: 300 });
});

test("a 1:1 patch reads the click inside the letterboxed picture", () => {
  // A wide result in a square stage: the picture is 400 x 200, from y 100.
  const stage = { left: 50, top: 50, width: 400, height: 400 };
  const result = { width: 4000, height: 2000 };
  const at = patchRequest({ clickX: 50 + 100, clickY: 50 + 100 + 50, stage, result, view: { width: 200, height: 100 } });
  assert.deepEqual(at, { x: 900, y: 450, w: 200, h: 100 });
});

test("a pan moves the patch with the pointer and stays inside the result", () => {
  const result = { width: 3000, height: 2000 };
  const patch = { x: 1000, y: 1000, w: 500, h: 400 };
  // Dragging right brings in what lies to the left.
  assert.deepEqual(panPatch(patch, 100, 50, result), { x: 900, y: 950, w: 500, h: 400 });
  assert.deepEqual(panPatch(patch, -400, -300, result), { x: 1400, y: 1300, w: 500, h: 400 });
  assert.deepEqual(panPatch(patch, 5000, 5000, result), { x: 0, y: 0, w: 500, h: 400 });
  assert.deepEqual(panPatch(patch, -5000, -5000, result), { x: 2500, y: 1600, w: 500, h: 400 });
  assert.deepEqual(panPatch(patch, 10.6, 0, result), { x: 989, y: 1000, w: 500, h: 400 }, "whole pixels");
  assert.deepEqual(panPatch({ x: 0, y: 0, w: 3000, h: 2000 }, 40, 40, result), { x: 0, y: 0, w: 3000, h: 2000 }, "nothing to pan");
});

test("a list input sends one comparison per item: the last one, which the server holds, is shown", () => {
  const first = message().upscale_compare[0];
  const last = { ...first, run: "last-run" };
  assert.equal(tabsFromMessage({ upscale_compare: [first, last] }).run, "last-run");
});
