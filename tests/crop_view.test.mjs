// The outline on Crop For Inpaint: the browser's maths against the node's own
// answers (tests/fixtures/crop_view.json, made by tests/test_crop_view.py),
// what a dragged edge writes, and where the picture comes from.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

import { boxesFromAlpha, contextRoom, cropView, customNumbers, namePlace, pastEdge, roomToEdge, roomsAfterDrag, roomsAtStart, roomsBeforeSides, shareOf, stageBox } from "../js/shared/crop_math.mjs";
import { OLD_FACE, markOldFace, showsOldFace, startValues } from "../js/shared/crop_face.mjs";
import { dragValues } from "../js/shared/crop_stage.mjs";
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
  assert.deepEqual(namePlace([0, 0, 300, 400], 300, 400), [14, 8], "inside an area as tall as the picture");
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

// The crop after a drag, as the stage writes it.
const dragged = (view, crop, values, sides, x, y, every) => {
  const rooms = roomsAfterDrag(roomsAtStart(crop), sides, { x, y }, roomToEdge(crop), every);
  const base = roomsBeforeSides(view, values);
  const own = Object.fromEntries(Object.entries(rooms).map(([side, room]) => [`context_${side}`, Math.max(0, room - base[side])]));
  return cropView(view, { ...values, context: "custom", context_factor: 1, context_pixels: 0, ...own });
};
const edges = ({ asked: [x, y, w, h] }) => ({ left: x, up: y, right: x + w, down: y + h });

test("an edge moves its own side and a corner the two beside it", () => {
  const crop = cropView(VIEW, VALUES);
  const before = edges(crop);
  assert.deepEqual(roomsAtStart(crop), { left: 64, right: 64, up: 64, down: 64 });
  for (const [sides, x, y] of [[["left"], -40, 90], [["right"], 40, 90], [["up"], 90, -40], [["down"], 90, 40], [["up", "left"], -40, -80], [["down", "right"], 40, -24]]) {
    const after = edges(dragged(VIEW, crop, VALUES, sides, x, y));
    for (const side of Object.keys(before)) {
      const moved = sides.includes(side) ? (["left", "right"].includes(side) ? x : y) : 0;
      assert.equal(after[side], before[side] + moved, `${sides}: ${side}`);
    }
  }
});

test("Alt on a corner moves all four sides the same, by the larger of its two moves", () => {
  const crop = cropView(VIEW, VALUES);
  const grown = (x, y) => edges(dragged(VIEW, crop, VALUES, ["down", "right"], x, y, true));
  assert.deepEqual(grown(40, 16), { left: 296, up: 296, right: 704, down: 704 });
  assert.deepEqual(grown(-8, -40), { left: 376, up: 376, right: 624, down: 624 });
});

test("a side stops at the picture's edge and at the painted part", () => {
  const start = { left: 104, right: 104, up: 104, down: 104 };
  const most = { left: 400, right: 400, up: 50, down: 400 };
  assert.equal(roomsAfterDrag(start, ["left"], { x: -5000, y: 0 }, most).left, 400);
  assert.equal(roomsAfterDrag(start, ["left"], { x: 5000, y: 0 }, most).left, 0);
  assert.equal(roomsAfterDrag(start, ["up"], { x: 0, y: -80 }, most).up, 50);
});

test("the room Blend keeps and a wired Context scale stay out of the four sides", () => {
  assert.deepEqual(roomsBeforeSides(VIEW, { ...VALUES, blend_pixels: 16 }), { left: 32, right: 32, up: 32, down: 32 });
  assert.deepEqual(roomsBeforeSides(VIEW, VALUES, 1.5), { left: 50, right: 50, up: 50, down: 50 });
});

test("a drag leaves the numbers of the sides it does not hold", () => {
  const values = { ...VALUES, context: "custom", context_factor: 1, context_pixels: 0, context_left: 40, context_right: 8000, context_up: 160, context_down: 0 };
  const shown = { view: VIEW, values, crop: cropView(VIEW, values) };
  const rooms = roomsAfterDrag(roomsAtStart(shown.crop), ["left"], { x: -40, y: 0 }, roomToEdge(shown.crop));
  const written = dragValues({ inputs: [] }, shown, rooms, ["left"]);
  assert.deepEqual([written.context_left, written.context_right, written.context_up, written.context_down], [80, 8000, 160, 0]);
  // From a pick the other sides take the room the pick gave.
  const picked = { view: VIEW, values: { ...values, context: "normal" }, crop: cropView(VIEW, VALUES) };
  assert.equal(dragValues({ inputs: [] }, picked, roomsAtStart(picked.crop), ["left"]).context_right, 64);
});

test("a side's number only ever adds picture on that side, near the edge too", () => {
  const view = { ...VIEW, box: [20, 300, 200, 200] };
  const values = { ...VALUES, context: "custom", context_factor: 2, context_pixels: 0 };
  const before = edges(cropView(view, values));
  for (const more of [8, 64, 400]) {
    assert.deepEqual(edges(cropView(view, { ...values, context_right: more })), { ...before, right: before.right + more });
  }
});

test("the stage knows when the outline runs past the picture", () => {
  assert.equal(pastEdge(cropView(VIEW, VALUES)), 0);
  assert.ok(pastEdge(cropView(VIEW, { ...VALUES, context: "custom", context_factor: 1, context_pixels: 600, keep_inside: false })) >= 200);
});

test("a node saved before the picture existed keeps its old face until Preview is on", () => {
  const plain = { context: "custom", preview: false };
  const node = { properties: {} };
  assert.equal(markOldFace(node, { widgets_values: [2, 16], properties: {} }), true);
  assert.equal(showsOldFace(plain, node), true);
  assert.equal(showsOldFace({ ...plain, preview: true }, node), false);
  assert.equal(showsOldFace({ ...plain, context_left: 40 }, node), false, "the old rows have no place for a side");
  for (const saved of [{ widgets_values: [2], properties: { [OLD_FACE]: false } }, { widgets_values: [2], properties: { ausboss_show_settings: false } }, { properties: {} }]) {
    assert.equal(markOldFace({ properties: {} }, saved), false);
  }
  assert.equal(showsOldFace(plain, { properties: {} }), false);
});

test("Reset reads each input's start from the node, and leaves the picture switch", () => {
  const data = { input: { required: { image: ["IMAGE"], a: ["INT", { default: 16 }] }, optional: { b: ["BOOLEAN", { default: false }], preview: ["BOOLEAN", { default: true }] } } };
  assert.deepEqual(startValues(data, ["preview"]), { a: 16, b: false });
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

test("Crop For Inpaint gives every setting a row in both of its faces", () => {
  const card = read("js/widget_cards/index.js").split("AUSBOSS_NODES_CropForInpaint: {")[1].split("AUSBOSS_NODES_RefineMask")[0];
  const rows = card.split("\n").filter((line) => line.includes("{ widget: "));
  const named = (old) => rows.filter((line) => line.includes("when: showsOldFace") === old).map((line) => line.match(/widget: "(\w+)"/)[1]);
  const all = CASES[0].values;
  const settings = Object.keys(all).filter((name) => !["context", "context_left", "context_right", "context_up", "context_down"].includes(name));
  for (const name of settings) {
    assert.ok(named(true).includes(name), `${name} on the old face`);
    assert.ok(named(false).includes(name), `${name} on the new face`);
  }
});

test("a frame already at the picture's edges answers a drag inward at once", () => {
  const values = { ...VALUES, context: "custom", context_factor: 1, context_pixels: 4000 };
  const crop = cropView(VIEW, values);
  assert.deepEqual(crop.rect, [0, 0, 1000, 1000]);
  assert.equal(roomsAtStart(crop).left, 400);
  assert.equal(edges(dragged(VIEW, crop, values, ["left"], 80, 0)).left, 80);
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
