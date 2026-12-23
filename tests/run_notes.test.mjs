// What two cards say after a run: the word Mask by Name searched for when it
// comes in on a wire, and Crop For Inpaint's hint that its crop is small.
import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";

import { CROP_NOTE, SEARCH_NOTE, cropFromExecuted, cropHint, keepRunNote, wiredSearchText } from "../js/shared/run_notes.mjs";
import { translateText } from "../js/shared/i18n.mjs";
import * as zh from "../js/shared/i18n_zh.mjs";

const wired = (link = 7) => ({ inputs: [{ name: "name", widget: { name: "name" }, link }] });
const untouched = { target_width: 0, target_height: 0, target_megapixels: 0 };

test("a wired Find shows the word the run searched for, not the typed one", () => {
  const node = wired();
  assert.equal(wiredSearchText(node), "from the wire");
  keepRunNote(node, SEARCH_NOTE, { ausboss_mask_by_name: [{ found: 1, name: "lips", sure: [0.79] }] });
  assert.equal(wiredSearchText(node), "lips");
});

test("a Find that is not wired shows what is typed", () => {
  const node = wired(null);
  keepRunNote(node, SEARCH_NOTE, { ausboss_mask_by_name: [{ found: 1, name: "lips" }] });
  assert.equal(wiredSearchText(node), "");
  assert.equal(wiredSearchText({}), "");
});

test("a small crop gives its size and what to raise", () => {
  const node = {};
  assert.equal(cropHint(node, untouched), "");
  keepRunNote(node, CROP_NOTE, { ausboss_crop: [{ width: 192, height: 160, small: true }] });
  assert.equal(cropHint(node, untouched), "192 × 160, raise Target");
});

test("the hint goes once a Target is set, and never shows for a crop that is big enough", () => {
  const node = {};
  keepRunNote(node, CROP_NOTE, { ausboss_crop: [{ width: 192, height: 160, small: true }] });
  for (const key of Object.keys(untouched)) assert.equal(cropHint(node, { ...untouched, [key]: 1 }), "", key);
  keepRunNote(node, CROP_NOTE, { ausboss_crop: [{ width: 1024, height: 960, small: false }] });
  assert.equal(cropHint(node, untouched), "");
});

test("a message without a crop, or with a broken one, says nothing", () => {
  for (const message of [undefined, {}, { ausboss_crop: [] }, { ausboss_crop: [{ width: "x", height: 3, small: true }] }]) {
    assert.equal(cropFromExecuted(message), null);
  }
});

test("both notes have a Chinese text", () => {
  assert.notEqual(translateText("from the wire", zh), "from the wire");
  assert.match(translateText("192 × 160, raise Target", zh), /192 × 160/);
  assert.notEqual(translateText("192 × 160, raise Target", zh), "192 × 160, raise Target");
});

test("the two cards use them", () => {
  const cards = readFileSync(new URL("../js/widget_cards/index.js", import.meta.url), "utf8");
  assert.match(cards, /widget: "name", label: "Find", readOnlyText: wiredSearchText/);
  assert.match(cards, /label: "Target size, extend", note: cropHint/);
});

// A box showing another word than the widget holds must not write it back:
// tabbing through an enabled one would commit the shown word on blur.
test("a text box with a read-only text is disabled and keeps its widget", () => {
  const code = readFileSync(new URL("../js/shared/widget_card.mjs", import.meta.url), "utf8");
  const start = code.indexOf("const buildText = ") + "const buildText = ".length;
  const body = code.slice(start, code.indexOf("\n  };", start) + 4);
  const widget = { name: "name", value: "face" };
  const handlers = {};
  const input = { style: {}, addEventListener: (name, run) => { handlers[name] = run; } };
  const build = new Function("node", "findWidget", "el", "widgetTooltip", "keepKeyInField", "setWidget", "document", `return ${body}`)(
    {}, () => widget, () => input, () => "", () => {}, (_name, value) => { widget.value = value; }, { activeElement: null },
  );
  let shown = "lips";
  const sync = build("name", { readOnlyText: () => shown }, { append() {} });
  sync({ name: "face" });
  assert.equal(input.value, "lips");
  assert.equal(input.disabled, true);
  handlers.blur();
  assert.equal(widget.value, "face");
  shown = "";
  sync({ name: "face" });
  assert.equal(input.value, "face");
  assert.equal(input.disabled, false);
});

test("a wired single field dims once, with its row", () => {
  const code = readFileSync(new URL("../js/shared/widget_card.mjs", import.meta.url), "utf8");
  assert.match(code, /\.ausboss-card-row\.linked \.ausboss-card-field\.linked\{opacity:1\}/);
});
