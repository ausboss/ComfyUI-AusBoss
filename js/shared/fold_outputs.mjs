// The rules for folding away the outputs nothing is wired to (js/fold_outputs/).
//
// A node with many outputs is tall: the frontend gives every output a row,
// and has no way to hide one. So the outputs at the end of the list that
// nothing uses are taken off the node, and a chip brings them back. Only
// the end of the list is ever taken off. A saved link remembers its output
// by its place in the list, so removing an output in the middle would point
// every link below it at the wrong one. Ending the list early moves nothing.
//
// No app import here, so the rules are tested in Node.

// Saved in the node's properties: "fewer" folds, "all" shows every output.
// A node saved before this existed has neither and shows all of them, as it
// did when it was saved.
export const FOLD_PROPERTY = "ausboss_outputs";
export const FOLD_FEWER = "fewer";
export const FOLD_ALL = "all";

// The index of the last output that has a link, or -1.
export function lastLinkedOutput(outputs) {
  const list = Array.isArray(outputs) ? outputs : [];
  for (let i = list.length - 1; i >= 0; i -= 1) {
    if (list[i]?.links?.length) return i;
  }
  return -1;
}

// How many outputs the node shows. Folded, it shows the first `keep` and
// any output with a link, plus every output above that one, so a wired
// output never hides and nothing below it moves.
export function shownOutputCount({ total, keep, outputs, open }) {
  const all = Math.max(0, Math.floor(Number(total) || 0));
  if (open) return all;
  const first = Math.max(1, Math.floor(Number(keep) || 0));
  return Math.min(all, Math.max(first, lastLinkedOutput(outputs) + 1));
}

// A saved node opens folded only when it was saved folded.
export function foldIsOpen(properties) {
  return properties?.[FOLD_PROPERTY] !== FOLD_FEWER;
}

// What the chip says, given how many outputs are off the node and how many
// folding would take off now.
export function chipState({ total, shown, foldable }) {
  const hidden = Math.max(0, total - shown);
  if (hidden > 0) {
    return { text: `+ ${hidden} outputs`, title: `Show all ${total} outputs`, disabled: false, open: false };
  }
  return {
    text: "Fewer outputs",
    title: foldable > 0 ? "Hide the outputs nothing is wired to" : "The last output is wired, so none can fold",
    disabled: foldable <= 0,
    open: true,
  };
}
