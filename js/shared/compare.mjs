// Pure decision logic for the Image Compare A/B panel. No DOM in here — the
// wiring lives in js/compare/index.js so this module stays testable
// under node:test.

// "erase" is the brush mode: its canvas and tools are in compare_erase_stage.mjs.
// "diff" paints only what changed between A and B.
export const COMPARE_MODES = ["slide", "toggle", "erase", "diff"];

// "hold" was the press-and-hold mode that toggle replaced. Mapping it keeps a
// workflow saved with it on the button it became, instead of quietly dropping
// back to slide - the panel would still work, but not the way it was left.
const LEGACY_MODES = { hold: "toggle" };

export function normalizeCompareMode(value) {
  const mapped = LEGACY_MODES[value] ?? value;
  return COMPARE_MODES.includes(mapped) ? mapped : COMPARE_MODES[0];
}

// The caption under the stage: the compared resolution, or "" when nothing
// has been loaded yet. Both sides are normally the same size, so A speaks for
// the pair; when they differ, both are named rather than one quietly winning.
export function compareSizeLabel(refs) {
  const a = refs?.a;
  const b = refs?.b;
  if (!(a?.width > 0) || !(a?.height > 0)) return "";
  if (b?.width > 0 && b?.height > 0 && (b.width !== a.width || b.height !== a.height)) {
    return `A ${a.width}×${a.height} · B ${b.width}×${b.height}`;
  }
  return `${a.width}×${a.height}`;
}

// Fraction of the panel width covered by the pointer, clamped to 0..1.
// Degenerate rectangles and non-finite input resolve to 0 (no left overlay).
export function clipFraction(pointerX, rectLeft, rectWidth) {
  const width = Number(rectWidth);
  if (!Number.isFinite(width) || width <= 0) return 0;
  const fraction = (Number(pointerX) - Number(rectLeft)) / width;
  if (!Number.isFinite(fraction)) return 0;
  return Math.max(0, Math.min(1, fraction));
}

// Give both edges a forgiving 6% landing zone. Leaving through any side
// settles to the nearest full image instead of stranding a partial split.
export function slideFraction(pointerX, rectLeft, rectWidth, leaving = false) {
  const fraction = clipFraction(pointerX, rectLeft, rectWidth);
  if (leaving) return fraction < 0.5 ? 0 : 1;
  if (fraction <= 0.06) return 0;
  if (fraction >= 0.94) return 1;
  return fraction;
}

// CSS for a given reveal fraction: the overlay keeps its left portion up to the
// seam, the rest is clipped away. The seam only shows while both images are
// partially visible.
//
// A picture that is wholly covered is not drawn (showA, showB), and a
// picture shown whole has no clip. The browser draws a picture on whole
// pixels but cuts a clip where it falls, so on a stage whose width is not a
// whole number the clipped A ended up to a pixel short of B, and B showed as
// a line down the right edge of A.
export function compareClip(fraction) {
  const value = Number(fraction);
  const clamped = Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0;
  return {
    clipPath: clamped >= 1 ? "none" : `inset(0 ${((1 - clamped) * 100).toFixed(2)}% 0 0)`,
    seamLeft: `${(clamped * 100).toFixed(2)}%`,
    seamVisible: clamped > 0 && clamped < 1,
    showA: clamped > 0,
    showB: clamped < 1,
  };
}

// Pull the two preview references out of an onExecuted payload. Both must
// be present for the panel to have anything meaningful to show. `pair` is
// the run's key for Erase's Save, which sends it back in place of file
// names, and `name` is the save name the run was wired with, if any.
export function findCompareImages(message) {
  return findComparePairs(message)[0] ?? null;
}

// Every pair of a run. A list of pictures runs the node once per picture,
// and ComfyUI hands the panel all their previews in one message, in order.
export function findComparePairs(message) {
  const count = Math.min(message?.a_images?.length ?? 0, message?.b_images?.length ?? 0);
  const pairs = [];
  for (let index = 0; index < count; index += 1) {
    const a = message.a_images[index];
    const b = message.b_images[index];
    if (!a?.filename || !b?.filename) continue;
    const pair = typeof message?.pair?.[index] === "string" ? message.pair[index] : null;
    const name = typeof message?.save_name?.[index] === "string" ? message.save_name[index] : "";
    pairs.push({ a, b, pair, name });
  }
  return pairs;
}

// Where the mode switch stands for a mode and a locked side.
export function compareSwitchValue(mode, showingB) {
  if (mode === "erase" || mode === "diff") return mode;
  if (mode === "toggle") return showingB ? "b" : "a";
  return "slide";
}

// Erase grows a node too small for its tool rows; leaving Erase gives that
// size back. `record` holds the size before ({before, grown}); a side the
// user has resized since keeps the new size. Null when nothing changes.
export function sizeAfterErase(size, record) {
  const pair = (value) => Array.isArray(value) && value.length >= 2
    && value.slice(0, 2).every((side) => Number.isFinite(side) && side > 0);
  if (!pair(size) || !pair(record?.before) || !pair(record?.grown)) return null;
  const next = [0, 1].map((axis) => (
    Math.abs(size[axis] - record.grown[axis]) < 1 ? record.before[axis] : size[axis]
  ));
  return next[0] === size[0] && next[1] === size[1] ? null : next;
}

// Where the A and B labels sit: each on its own side of the split line, so
// they move with it; one label, centred, while only one picture shows. A
// side too narrow for its label drops the label rather than covering the
// line. Pixel offsets from the stage's left edge, or null for no label.
export function compareBadges(fraction, stageWidth, badgeWidth = 22, gap = 5) {
  const width = Number(stageWidth);
  const value = Number(fraction);
  if (!Number.isFinite(width) || width <= 0) return { a: null, b: null };
  const clamped = Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0;
  const centred = Math.round((width - badgeWidth) / 2);
  if (clamped <= 0) return { a: null, b: centred };
  if (clamped >= 1) return { a: centred, b: null };
  const seam = clamped * width;
  const a = Math.round(seam - gap - badgeWidth);
  const b = Math.round(seam + gap);
  return { a: a >= 4 ? a : null, b: b + badgeWidth <= width - 4 ? b : null };
}

// The node property that holds the picture the panel rests on: "A" or "B",
// saved with the workflow. A new node rests on B, the "after" picture.
export const REST_PROPERTY = "ausboss_compare_rest";

// A saved resting side, or null when the node has none yet (a workflow
// saved before the choice existed).
export function savedRestSide(value) {
  return value === "A" || value === "B" ? value : null;
}

// Node types that hand on one of their pictures and make nothing new.
export const SWITCH_NODE_TYPES = new Set(["ComfySwitchNode", "ComfySoftSwitchNode", "AUSBOSS_NODES_Switch"]);
// The inputs of a switch that choose a branch rather than carry a picture.
export const SWITCH_CONTROL_INPUTS = new Set(["switch", "select", "boolean", "index"]);

// Is `target` somewhere upstream of `start`? `feeds(id)` lists the ids of
// the nodes wired into node `id`.
function isUpstream(target, start, feeds) {
  const seen = new Set([start]);
  const queue = [start];
  while (queue.length) {
    for (const id of feeds(queue.pop()) ?? []) {
      if (id == null || seen.has(id)) continue;
      if (id === target) return true;
      seen.add(id);
      queue.push(id);
    }
  }
  return false;
}

// Is the picture out of `start` made from `target`'s picture? A switch only
// hands one of its pictures on, so it counts only when one branch is made
// from `target` and no branch can hand on a picture from before `target`.
// `branches(id)` lists a switch's picture branches, null for other nodes.
function madeFrom(start, target, graph, memo = new Map()) {
  if (start === target) return true;
  if (memo.has(start)) return memo.get(start);
  memo.set(start, false); // a loop in the links proves nothing
  const branches = graph.branches?.(start) ?? null;
  const ids = (branches ?? graph.feeds(start) ?? []).filter((id) => id != null);
  const answer = ids.some((id) => madeFrom(id, target, graph, memo))
    && !(branches && ids.some((id) => id !== target && isUpstream(id, target, graph.feeds)));
  memo.set(start, answer);
  return answer;
}

// Which input holds the result, the picture the panel rests on. B is the
// "after" picture by convention. When A is made from B's picture, they are
// wired the other way round and the result is A. A switch that can hand on
// either the other picture or the one it started from is a "before" picker:
// the picture it can hand on is the result.
//
// `a` and `b` say where the two pictures come from: { id, slot } of the node
// and output wired to each input. `graph` reads the links: feeds(id) lists
// the ids of the nodes wired into node `id`, branches(id) the picture
// branches of a switch (null for other nodes), and inside(id) opens a
// subgraph: the same calls for the graph in it, plus output(slot), where
// that output comes from in there.
export function compareResultSide(a, b, graph) {
  // Both pictures out of one subgraph: the answer is inside it.
  for (let depth = 0; a && b && a.id === b.id && depth < 16; depth += 1) {
    const inner = graph.inside?.(a.id);
    if (!inner) return "B";
    [a, b, graph] = [inner.output(a.slot), inner.output(b.slot), inner];
  }
  if (!a || !b || a.id === b.id) return "B";
  if (madeFrom(a.id, b.id, graph)) return "A";
  if (madeFrom(b.id, a.id, graph)) return "B";
  return isUpstream(a.id, b.id, graph.feeds) ? "A" : "B";
}

// A channel that moved by more than this (of 255) counts as changed. It sits
// above JPEG-style noise and the drift a VAE round trip leaves behind.
export const DIFF_THRESHOLD = 10;
// Small changes are amplified so they stand out; anything at or past
// 255 / DIFF_GAIN shows at full strength.
export const DIFF_GAIN = 4;
const DIFF_INK = [69, 214, 203];

// The Diff view of two RGBA pictures of the same size: B in dim gray, with
// every changed pixel lit in teal by how much it changed. Returns the new
// pixels and the share of pixels that changed (0..1).
export function diffPixels(a, b) {
  const out = new Uint8ClampedArray(a.length);
  let changed = 0;
  for (let i = 0; i < a.length; i += 4) {
    const delta = Math.max(Math.abs(a[i] - b[i]), Math.abs(a[i + 1] - b[i + 1]), Math.abs(a[i + 2] - b[i + 2]));
    if (delta > DIFF_THRESHOLD) changed += 1;
    const lit = Math.min(1, (delta * DIFF_GAIN) / 255);
    const gray = (0.2126 * b[i] + 0.7152 * b[i + 1] + 0.0722 * b[i + 2]) * 0.3;
    out[i] = gray + (DIFF_INK[0] - gray) * lit;
    out[i + 1] = gray + (DIFF_INK[1] - gray) * lit;
    out[i + 2] = gray + (DIFF_INK[2] - gray) * lit;
    out[i + 3] = 255;
  }
  return { pixels: out, changed: a.length ? changed / (a.length / 4) : 0 };
}

// "12.4% changed", or "No change" when nothing moved past the threshold.
export function diffLabel(changed) {
  if (!(changed > 0)) return "No change";
  const percent = changed * 100;
  return `${percent < 0.1 ? "<0.1" : percent.toFixed(percent < 10 ? 1 : 0)}% changed`;
}

// Erase's Diff overlay: teal over every pixel where A and B differ, more
// opaque the more it changed, and clear where they match. Same threshold
// and gain as the Diff view, so both light up the same places.
export const DIFF_OVERLAY_ALPHA = 0.7;

export function diffOverlay(a, b) {
  const out = new Uint8ClampedArray(a.length);
  for (let i = 0; i < a.length; i += 4) {
    const delta = Math.max(Math.abs(a[i] - b[i]), Math.abs(a[i + 1] - b[i + 1]), Math.abs(a[i + 2] - b[i + 2]));
    if (delta <= DIFF_THRESHOLD) continue;
    out[i] = DIFF_INK[0];
    out[i + 1] = DIFF_INK[1];
    out[i + 2] = DIFF_INK[2];
    out[i + 3] = 255 * DIFF_OVERLAY_ALPHA * Math.min(1, (delta * DIFF_GAIN) / 255);
  }
  return out;
}
