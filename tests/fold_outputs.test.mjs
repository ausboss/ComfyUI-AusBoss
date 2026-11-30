// The rules for folding away unwired outputs (js/shared/fold_outputs.mjs).
// Only the end of the output list may come off: saved links remember an
// output by its place in the list.

import assert from "node:assert/strict";
import test from "node:test";

import {
  FOLD_ALL, FOLD_FEWER, FOLD_PROPERTY, chipState, foldIsOpen, lastLinkedOutput, shownOutputCount,
} from "../js/shared/fold_outputs.mjs";

const outputs = (...wired) => Array.from({ length: 8 }, (_, i) => ({ links: wired.includes(i) ? [i + 1] : null }));

test("a folded node shows its first outputs when nothing past them is wired", () => {
  assert.equal(shownOutputCount({ total: 8, keep: 3, outputs: outputs(), open: false }), 3);
  assert.equal(shownOutputCount({ total: 8, keep: 3, outputs: outputs(0, 1, 2), open: false }), 3);
});

test("a wired output never hides, and nor does any output above it", () => {
  assert.equal(shownOutputCount({ total: 8, keep: 3, outputs: outputs(0, 3), open: false }), 4);
  assert.equal(shownOutputCount({ total: 8, keep: 3, outputs: outputs(7), open: false }), 8);
  assert.equal(lastLinkedOutput(outputs(0, 5)), 5);
  assert.equal(lastLinkedOutput(outputs()), -1);
  // An empty links array is no link.
  assert.equal(lastLinkedOutput([{ links: [] }, { links: [] }]), -1);
});

test("open shows every output, and the count never passes the total", () => {
  assert.equal(shownOutputCount({ total: 8, keep: 3, outputs: outputs(), open: true }), 8);
  assert.equal(shownOutputCount({ total: 2, keep: 3, outputs: [], open: false }), 2);
  assert.equal(shownOutputCount({ total: 8, keep: 0, outputs: outputs(), open: false }), 1);
});

test("only a node saved folded opens folded", () => {
  assert.equal(foldIsOpen({ [FOLD_PROPERTY]: FOLD_FEWER }), false);
  assert.equal(foldIsOpen({ [FOLD_PROPERTY]: FOLD_ALL }), true);
  // Saved before folding existed: every output shows, as it was saved.
  assert.equal(foldIsOpen({}), true);
  assert.equal(foldIsOpen(undefined), true);
});

test("the chip says how many outputs are folded, or offers to fold", () => {
  assert.deepEqual(chipState({ total: 8, shown: 3, foldable: 0 }), {
    text: "+ 5 outputs", title: "Show all 8 outputs", disabled: false, open: false,
  });
  const open = chipState({ total: 8, shown: 8, foldable: 5 });
  assert.equal(open.text, "Fewer outputs");
  assert.equal(open.disabled, false);
  // The last output is wired: nothing can fold.
  assert.equal(chipState({ total: 8, shown: 8, foldable: 0 }).disabled, true);
});
