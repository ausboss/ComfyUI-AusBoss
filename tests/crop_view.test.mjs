// The outline on Crop For Inpaint: the browser's maths against the node's own
// answers (tests/fixtures/crop_view.json, made by tests/test_crop_view.py),
// what a dragged edge writes, and where the picture comes from.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

import { boxesFromAlpha, contextRoom, cropView, customNumbers, roomAfterDrag, roomAtStart, shareOf, stageBox, namePlace } from "../js/shared/crop_math.mjs";
import { visibleRows } from "../js/shared/widget_card_math.mjs";
import { planPaintedMask } from "../js/shared/live_sources.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CASES = JSON.parse(readFileSync(join(ROOT, "tests", "fixtures", "crop_view.json"), "utf-8"));
const read = (path) => readFileSync(join(ROOT, path), "utf-8");

test("the outline is the node's own crop, to the pixel", () => {
  assert.ok(CASES.length >= 100);
  CASES.forEach((item, index) => {
    const found = cropView(item, item.values);
    assert.deepEqual([found.rect, found.size], [item.rect, item.size], `case ${index}: ${JSON.stringify(item)}`);
  });
});

test("the browser and the node read the same settings and the same shares", () => {
  const names = (text) => [...text.matchAll(/"(\w+)"/g)].map((match) => match[1]);
  const js = read("js/shared/crop_stage.mjs").match(/CROP_VALUES = \[([^\]]*)\]/)[1];
  const py = read("nodes/_crop_view_helpers.py").match(/VIEW_VALUES = \(([^)]*)\)/)[1];
  assert.deepEqual(names(js), names(py));
  assert.equal(contextRoom([0, 0, 400, 400], "normal"), 104);
  assert.deepEqual(["tight", "normal", "wide"].map((pick) => contextRoom([0, 0, 10, 10], pick)), [16, 64, 128], "apart on a small mask too");
});

test("the word Context never covers a small mask and stays on the picture", () => {
  assert.deepEqual(namePlace([40, 100, 90, 90], 300, 400), [40, 80], "above");
  assert.deepEqual(namePlace([40, 10, 90, 90], 300, 400), [40, 104], "below when there is no room above");
  assert.deepEqual(namePlace([0, 0, 300, 400], 300, 400), [4, 4], "inside an area as tall as the picture");
  assert.deepEqual(namePlace([280, 100, 20, 20], 300, 400), [240, 80], "kept off the right edge");
});

test("a fold inside a fold goes away with it, header and rows", () => {
  const open = (values) => values.open === true;
  const rows = [{ group: "a", label: "More" }, { widget: "x", group: "a", inGroup: "a" }, { group: "b", label: "Target", when: open }, { widget: "y", group: "b", inGroup: "b", when: open }];
  assert.equal(visibleRows(rows, { open: false }, { a: false, b: true }).length, 1);
  assert.equal(visibleRows(rows, { open: true }, { a: true, b: true }).length, 4);
});

const VALUES = { ...CASES[0].values, context: "normal", blend_pixels: 0, output_multiple: 8, target_megapixels: 1, mask_grow: 0, mask_blur: 0, invert_mask: false, keep_inside: true };
const VIEW = { width: 1000, height: 1000, box: [400, 400, 200, 200], rest: [0, 0, 1000, 1000] };

test("a drag starts from the room there is and moves with the pointer", () => {
  const crop = cropView(VIEW, VALUES);
  const room = roomAtStart(crop, VALUES, "right");
  assert.equal(room, contextRoom(VIEW.box, "normal"));
  assert.equal(roomAfterDrag(room, "right", 40), Math.round((room + 40) / 8) * 8);
  assert.equal(roomAfterDrag(room, "left", 40), Math.round((room - 40) / 8) * 8);
  assert.equal(roomAfterDrag(room, "top", -40), Math.round((room + 40) / 8) * 8);
  assert.equal(roomAfterDrag(room, "bottom", -5000), 0);
  assert.equal(roomAfterDrag(room, "bottom", 5000, 1000), 1000);
});

test("picking custom keeps the crop a pick gave, to the pixel", () => {
  let checked = 0;
  for (const item of CASES) {
    for (const context of ["tight", "normal", "wide"]) {
      const picked = cropView(item, { ...item.values, context });
      if (!picked.box) continue;
      const own = cropView(item, { ...item.values, ...customNumbers(context, picked.box), context: "custom" });
      assert.deepEqual([own.rect, own.size], [picked.rect, picked.size], `${context}: ${JSON.stringify(item)}`);
      checked += 1;
    }
  }
  assert.ok(checked > 100);
  // No painted part known yet: the same room on a square mask.
  const square = [300, 300, 400, 400];
  const view = { ...VIEW, box: square };
  const near = cropView(view, { ...VALUES, ...customNumbers("normal"), context: "custom" });
  const exact = cropView(view, VALUES);
  near.rect.forEach((value, index) => assert.ok(Math.abs(value - exact.rect[index]) <= 16, `${near.rect} / ${exact.rect}`));
});

test("Crop For Inpaint keeps its height whatever Context is", () => {
  const card = read("js/widget_cards/index.js").split("AUSBOSS_NODES_CropForInpaint: {")[1].split("AUSBOSS_NODES_RefineMask")[0];
  for (const name of ["context_factor", "context_pixels"]) {
    const row = card.split("\n").find((line) => line.includes(`widget: "${name}"`));
    assert.match(row, /group: "advanced", when: cropSettingsOpen, mute: pickedContext/);
  }
});

test("a frame already at the picture's edges answers a drag inward at once", () => {
  const values = { ...VALUES, context: "custom", context_factor: 1, context_pixels: 4000 };
  const crop = cropView(VIEW, values);
  assert.deepEqual(crop.rect, [0, 0, 1000, 1000]);
  const start = roomAtStart(crop, values, "left");
  assert.equal(start, 400);
  const after = cropView(VIEW, { ...values, context_pixels: roomAfterDrag(start, "left", 80) });
  assert.ok(after.rect[0] > 60 && after.rect[0] < 100, `the edge followed: ${after.rect}`);
});

test("the stage shows a frame that runs past the picture, and the share counts only picture", () => {
  const values = { ...VALUES, context: "custom", context_factor: 1, context_pixels: 600, keep_inside: false };
  const crop = cropView(VIEW, values);
  const [x, y, w, h] = stageBox(crop);
  assert.ok(x < 0 && y < 0 && w > 1000 && h > 1000);
  assert.equal(shareOf(crop), 100);
  assert.ok(shareOf(cropView(VIEW, VALUES)) < 15);
});

test("a mask painted on a Load Image is read from the file's see-through part", () => {
  const data = new Uint8ClampedArray(6 * 4 * 4).fill(255);
  for (const [x, y] of [[2, 1], [3, 2]]) data[(y * 6 + x) * 4 + 3] = 0;
  assert.deepEqual(boxesFromAlpha({ w: 6, h: 4, data }), { box: [2, 1, 2, 2], rest: [0, 0, 6, 4] });
  assert.equal(boxesFromAlpha({ w: 1, h: 1, data: new Uint8ClampedArray([0, 0, 0, 255]) }).box, null);
});

test("only a core Load Image's mask output is known before a run", () => {
  const origin = { id: 5, type: "LoadImage", widgets: [{ name: "image", value: "a.png" }] };
  const plan = (type, slot) => {
    const links = { 9: { id: 9, origin_id: 5, origin_slot: slot } };
    const graph = { links, getLink: (id) => links[id], getNodeById: () => ({ ...origin, type }) };
    return planPaintedMask({ graph, inputs: [{ name: "mask", link: 9 }] }, "mask").state;
  };
  assert.equal(plan("LoadImage", 1), "direct");
  assert.equal(plan("LoadImage", 0), "run");
  assert.equal(plan("AUSBOSS_NODES_MaskByTouch", 1), "run");
  assert.equal(planPaintedMask({ inputs: [{ name: "mask", link: null }] }, "mask").state, "none");
});
