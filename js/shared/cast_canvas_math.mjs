// Cast Canvas 🆎: the parts of the face that are plain arithmetic, so
// node:test can hold them (tests/cast_canvas.test.mjs). The DOM is
// js/cast_canvas/index.js; the backend that reads the same saved form is
// nodes/_cast_layout.py.
//
// The saved form (the hidden `canvas` widget, JSON text):
//   { boxes: [{ id, kind, caption, words, x, y, w, h, color, on, loras: [{ name, strength, on }] }],
//     overlaps: [{ a, b, owner }], scene_loras: [...], scene_scope: "everywhere" | "outside" }
// For MOSS-Image, when set: summary: { canvas, meta, palette }, and tags and
// palette on a box. A box's `color` is only its outline here, never sent.
// Boxes run back to front; a box's number is its place in the list + 1.
//
// No imports of the app, so the tests load this file alone.

// Picture pixels per grid cell: one picture token side. Sizes and boxes snap to it.
export const GRID = 16;
export const SIDE_MIN = 256;
export const SIDE_MAX = 4096;
// A drawn box smaller than this many cells either way is dropped: a click, not a box.
export const DRAW_MIN_CELLS = 2;
export const KINDS = ["person", "object", "text"];
export const KIND_LABELS = { person: "Person", object: "Object", text: "Text" };
// One megapixel is 1024 × 1024, as ComfyUI counts it.
export const MP_PIXELS = 1024 * 1024;
export const SHAPES = [
  { label: "1:1", w: 1, h: 1 }, { label: "4:5", w: 4, h: 5 }, { label: "3:4", w: 3, h: 4 },
  { label: "2:3", w: 2, h: 3 }, { label: "9:16", w: 9, h: 16 }, { label: "5:4", w: 5, h: 4 },
  { label: "4:3", w: 4, h: 3 }, { label: "3:2", w: 3, h: 2 }, { label: "16:9", w: 16, h: 9 },
  { label: "21:9", w: 21, h: 9 },
];
export const MEGAPIXELS = [1, 1.5, 2, 3, 4];
// A size counts as a menu entry within these shares of it (16 px rounding).
const SHAPE_TOLERANCE = 0.025;
const MP_TOLERANCE = 0.04;
// The box colours, in the order new boxes take them. They are data, not
// styling: each box saves its own.
export const PALETTE = ["#f2a03d", "#4fb3f2", "#ef6f93", "#7fd06a", "#b48cf2", "#ead24f", "#45d6cb", "#f2824f"];
// Slider LoRAs run below zero and past 2; 0 keeps a LoRA on the list but
// leaves it out of the run, as the backend reads it.
export const STRENGTH_MIN = -10;
export const STRENGTH_MAX = 10;
export const STRENGTH_STEP = 0.05;
export const HISTORY_LIMIT = 100;
export const SUBGRAPH_IN = -10;
export const SUBGRAPH_OUT = -20;

const clamp = (value, lo, hi) => Math.max(lo, Math.min(hi, value));
const finite = (value) => (typeof value === "number" ? value : Number(value));

// ---------- sizes ----------

export const roundSide = (value) => clamp(Math.round(finite(value) / GRID) * GRID || SIDE_MIN, SIDE_MIN, SIDE_MAX);

// Width and height for a shape at a number of megapixels, on the 16 px grid.
export function sizeFor(shape, megapixels) {
  const area = finite(megapixels) * MP_PIXELS;
  const ratio = shape.w / shape.h;
  return [roundSide(Math.sqrt(area * ratio)), roundSide(Math.sqrt(area / ratio))];
}

const gcd = (a, b) => (b ? gcd(b, a % b) : a);

// "7:5" for a size no entry has, or "1.37:1" when the whole numbers grow long.
export function ratioLabel(width, height) {
  const d = gcd(Math.round(width), Math.round(height)) || 1;
  const [a, b] = [Math.round(width) / d, Math.round(height) / d];
  if (a <= 32 && b <= 32) return `${a}:${b}`;
  const r = width / height;
  return r >= 1 ? `${trim(r, 2)}:1` : `1:${trim(1 / r, 2)}`;
}

const trim = (value, decimals) => String(Number(value.toFixed(decimals)));

export function shapeOf(width, height) {
  const ratio = width / height;
  return SHAPES.find((shape) => Math.abs(ratio - shape.w / shape.h) / (shape.w / shape.h) <= SHAPE_TOLERANCE) ?? null;
}

export function megapixelsOf(width, height) {
  const mp = (width * height) / MP_PIXELS;
  return MEGAPIXELS.find((entry) => Math.abs(mp - entry) / entry <= MP_TOLERANCE) ?? null;
}

// The shape menu: every shape, and the current size's own shape as an extra
// entry when it is none of them. `value` is what the menu holds now.
export function shapeMenu(width, height) {
  const entries = SHAPES.map((shape) => ({ value: shape.label, label: shape.label }));
  const shape = shapeOf(width, height);
  if (shape) return { entries, value: shape.label };
  return { entries: [{ value: "custom", label: ratioLabel(width, height) }, ...entries], value: "custom" };
}

export function sizeMenu(width, height) {
  const entries = MEGAPIXELS.map((mp) => ({ value: String(mp), label: `${mp} MP` }));
  const mp = megapixelsOf(width, height);
  if (mp !== null) return { entries, value: String(mp) };
  const own = (width * height) / MP_PIXELS;
  return { entries: [{ value: "custom", label: `${trim(own, own < 10 ? 2 : 1)} MP` }, ...entries], value: "custom" };
}

// A shape picked from the menu: the same megapixels (the menu's, or the
// exact ones of a size no entry has).
export function sizeForShape(label, width, height) {
  const shape = SHAPES.find((entry) => entry.label === label);
  if (!shape) return [roundSide(width), roundSide(height)];
  return sizeFor(shape, megapixelsOf(width, height) ?? (width * height) / MP_PIXELS);
}

// A size picked from the menu: the same shape (the menu's, or the exact one).
export function sizeForMegapixels(megapixels, width, height) {
  const shape = shapeOf(width, height) ?? { w: width, h: height };
  return sizeFor(shape, megapixels);
}

// A picture's shape at the canvas's megapixels.
export function sizeForPicture(pictureWidth, pictureHeight, width, height) {
  if (!(pictureWidth > 0 && pictureHeight > 0)) return [roundSide(width), roundSide(height)];
  return sizeFor({ w: pictureWidth, h: pictureHeight }, (width * height) / MP_PIXELS);
}

// ---------- the grid ----------

// { snap, cellX, cellY } for the box geometry of js/shared/layout_boxes.mjs.
export const snapOptions = (on = true) => ({ snap: Boolean(on), cellX: GRID, cellY: GRID });

// A drawn rectangle (picture pixels) big enough to keep.
export function bigEnough(rect) {
  return rect.x1 - rect.x0 >= GRID * DRAW_MIN_CELLS && rect.y1 - rect.y0 >= GRID * DRAW_MIN_CELLS;
}

// The nearest grid line, or the far edge when that is nearer: a side that is
// not a whole number of cells still has its edge to snap to.
function snapEdge(share, side) {
  const raw = clamp(share * side, 0, side);
  const line = clamp(Math.round(raw / GRID) * GRID, 0, side);
  return Math.abs(side - raw) < Math.abs(line - raw) ? side : line;
}

function snapSide(lo, hi, side) {
  let a = snapEdge(lo, side);
  let b = snapEdge(hi, side);
  if (b - a < GRID) {
    if (a + GRID <= side) b = a + GRID;
    else { b = side; a = Math.max(0, side - GRID); }
  }
  return [a / side, (b - a) / side];
}

// Every box put on the 16 px grid of a new canvas size. Boxes keep their
// place as shares of the picture; only their edges move to the nearest line.
export function snapBoxes(boxes, width, height) {
  return boxes.map((box) => {
    const [x, w] = snapSide(box.x, box.x + box.w, width);
    const [y, h] = snapSide(box.y, box.y + box.h, height);
    return { ...box, x, y, w, h };
  });
}

// ---------- the saved form ----------

export const hexColor = (value) => (typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value.trim()) ? value.trim().toLowerCase() : null);

export function newId(taken = new Set()) {
  for (;;) {
    const id = `b${Math.random().toString(36).slice(2, 8)}`;
    if (!taken.has(id)) return id;
  }
}

function cleanLoras(list) {
  if (!Array.isArray(list)) return [];
  return list.flatMap((item) => {
    if (!item || typeof item !== "object" || typeof item.name !== "string") return [];
    const strength = Number(item.strength ?? 1);
    return [{ name: item.name, strength: Number.isFinite(strength) ? strength : 1, on: item.on !== false }];
  });
}

// How MOSS-Image is told the picture is laid out (nodes/_cast_layout.py).
export const CANVASES = ["single", "multi_panel", "collage"];

const cleanWords = (list) => (Array.isArray(list) ? list : [])
  .flatMap((item) => (typeof item === "string" && item.trim() ? [item.trim()] : []));

// "poster, studio photography" as its parts.
// A comma inside brackets, as in rgb(255, 136, 0), does not split.
export const splitWords = (text) => cleanWords(String(text ?? "").split(/,(?![^(]*\))/));

// The widget's text as clean data; anything unreadable is left out.
export function parseCanvas(text) {
  let raw = {};
  if (typeof text === "string" && text.trim()) {
    try { raw = JSON.parse(text); } catch { raw = {}; }
  } else if (text && typeof text === "object") raw = text;
  if (!raw || typeof raw !== "object") raw = {};
  const taken = new Set();
  const boxes = [];
  for (const item of Array.isArray(raw.boxes) ? raw.boxes : []) {
    if (!item || typeof item !== "object") continue;
    const [x, y, w, h] = ["x", "y", "w", "h"].map((key) => finite(item[key]));
    if (![x, y, w, h].every(Number.isFinite) || w <= 0 || h <= 0) continue;
    let id = typeof item.id === "string" && item.id ? item.id : newId(taken);
    if (taken.has(id)) id = newId(taken);
    taken.add(id);
    boxes.push({
      id,
      kind: KINDS.includes(item.kind) ? item.kind : "object",
      caption: typeof item.caption === "string" ? item.caption : "",
      words: typeof item.words === "string" ? item.words : "",
      x, y, w, h,
      color: hexColor(item.color) ?? PALETTE[boxes.length % PALETTE.length],
      on: item.on !== false,
      loras: cleanLoras(item.loras),
      tags: cleanWords(item.tags),
      palette: cleanWords(item.palette),
    });
  }
  const overlaps = (Array.isArray(raw.overlaps) ? raw.overlaps : []).filter((entry) => entry && typeof entry === "object"
    && taken.has(entry.a) && taken.has(entry.b) && entry.a !== entry.b && (entry.owner === entry.a || entry.owner === entry.b))
    .map(({ a, b, owner }) => ({ a, b, owner }));
  return {
    boxes,
    overlaps,
    scene_loras: cleanLoras(raw.scene_loras),
    scene_scope: raw.scene_scope === "outside" ? "outside" : "everywhere",
    // MOSS-Image's own names for what it is told about the whole picture.
    summary: {
      canvas: CANVASES.includes(raw.summary?.canvas) ? raw.summary.canvas : "single",
      meta: cleanWords(raw.summary?.meta),
      palette: cleanWords(raw.summary?.palette),
    },
  };
}

const round6 = (value) => Math.round(value * 1e6) / 1e6;

// The MOSS-Image extras are written only when set, so a canvas without them
// is saved as it always was.
const setWords = (owner, ...keys) => Object.fromEntries(keys.filter((key) => owner[key]?.length).map((key) => [key, [...owner[key]]]));

export function serializeCanvas(cast) {
  const summary = {
    ...(CANVASES.includes(cast.summary?.canvas) && cast.summary.canvas !== "single" ? { canvas: cast.summary.canvas } : {}),
    ...setWords(cast.summary ?? {}, "meta", "palette"),
  };
  return JSON.stringify({
    boxes: cast.boxes.map((box) => ({
      id: box.id, kind: box.kind, caption: box.caption, words: box.words,
      x: round6(box.x), y: round6(box.y), w: round6(box.w), h: round6(box.h),
      color: box.color, on: box.on !== false,
      loras: box.loras.map(({ name, strength, on }) => ({ name, strength, on: on !== false })),
      ...setWords(box, "tags", "palette"),
    })),
    overlaps: pruneOverlaps(cast.overlaps, cast.boxes),
    scene_loras: cast.scene_loras.map(({ name, strength, on }) => ({ name, strength, on: on !== false })),
    scene_scope: cast.scene_scope === "outside" ? "outside" : "everywhere",
    ...(Object.keys(summary).length ? { summary } : {}),
  });
}

// The first colour of the palette no box has, or the next one round.
export function nextColor(boxes) {
  const used = new Set(boxes.map((box) => box.color));
  return PALETTE.find((color) => !used.has(color)) ?? PALETTE[boxes.length % PALETTE.length];
}

// ---------- who keeps an overlap ----------

// The LoRAs that run, as the backend reads them (nodes/_cast_layout.py _picks).
export function liveLoras(list) {
  return (list ?? []).filter((item) => item && item.on !== false && typeof item.name === "string" && item.name
    && item.name !== "None" && Number.isFinite(Number(item.strength ?? 1)) && Number(item.strength ?? 1) !== 0);
}

// A person, or any box with a LoRA, keeps its area for itself.
export const holdsGround = (box) => box?.kind === "person" || liveLoras(box?.loras).length > 0;

export function overlapRect(a, b) {
  const x0 = Math.max(a.x, b.x);
  const y0 = Math.max(a.y, b.y);
  const x1 = Math.min(a.x + a.w, b.x + b.w);
  const y1 = Math.min(a.y + a.h, b.y + b.h);
  return x1 - x0 > 1e-6 && y1 - y0 > 1e-6 ? { x: x0, y: y0, w: x1 - x0, h: y1 - y0 } : null;
}

const EPS = 1e-6;
export const inside = (inner, outer) => inner.x >= outer.x - EPS && inner.y >= outer.y - EPS
  && inner.x + inner.w <= outer.x + outer.w + EPS && inner.y + inner.h <= outer.y + outer.h + EPS;

const samePair = (entry, a, b) => (entry.a === a && entry.b === b) || (entry.a === b && entry.b === a);

// The owner someone picked for the overlap of boxes a and b (ids), or null.
export function chosenOwner(overlaps, a, b) {
  const entry = (overlaps ?? []).find((item) => samePair(item, a, b) && (item.owner === a || item.owner === b));
  return entry ? entry.owner : null;
}

// Who keeps the overlap of boxes i and j (places in the list): the one picked,
// else the one that holds ground, else the front one. The backend's rule.
export function ownerOf(boxes, overlaps, i, j) {
  const chosen = chosenOwner(overlaps, boxes[i].id, boxes[j].id);
  if (chosen !== null) return chosen === boxes[i].id ? i : j;
  const a = holdsGround(boxes[i]);
  const b = holdsGround(boxes[j]);
  if (a !== b) return a ? i : j;
  return Math.max(i, j);
}

// The overlaps worth a mark on the face: two boxes that are on, cross, and at
// least one of them holds ground. A plain object or text box wholly inside a
// person is how a hat or a sign is drawn, so it is only shown once someone
// picked an owner for it. Any overlap with a picked owner is shown, since the
// pick changes the picture.
export function shownOverlaps(boxes, overlaps) {
  const found = [];
  for (let i = 0; i < boxes.length; i += 1) {
    for (let j = i + 1; j < boxes.length; j += 1) {
      const a = boxes[i];
      const b = boxes[j];
      if (a.on === false || b.on === false) continue;
      const rect = overlapRect(a, b);
      if (!rect) continue;
      const chosen = chosenOwner(overlaps, a.id, b.id) !== null;
      const ha = holdsGround(a);
      const hb = holdsGround(b);
      if (!chosen) {
        if (!ha && !hb) continue;
        const tucked = (outer, inner, holds) => outer.kind === "person" && inner.kind !== "person" && !holds && inside(inner, outer);
        if (tucked(a, b, hb) || tucked(b, a, ha)) continue;
      }
      found.push({ i, j, rect, owner: ownerOf(boxes, overlaps, i, j), chosen });
    }
  }
  return found;
}

// Every pair of boxes that are on and cross, with who keeps the overlap. The
// backend honours a picked owner for any of them, so the box editor offers
// them all: a hat or a held sign inside a person can be given its overlap.
export function allOverlaps(boxes, overlaps) {
  const found = [];
  for (let i = 0; i < boxes.length; i += 1) {
    for (let j = i + 1; j < boxes.length; j += 1) {
      if (boxes[i].on === false || boxes[j].on === false) continue;
      const rect = overlapRect(boxes[i], boxes[j]);
      if (rect) found.push({ i, j, rect, owner: ownerOf(boxes, overlaps, i, j), chosen: chosenOwner(overlaps, boxes[i].id, boxes[j].id) !== null });
    }
  }
  return found;
}

// The overlaps list with `owner` keeping the overlap of a and b.
export function setOwner(overlaps, a, b, owner) {
  return [...(overlaps ?? []).filter((entry) => !samePair(entry, a, b)), { a, b, owner }];
}

// Entries that still name two boxes of the canvas.
export function pruneOverlaps(overlaps, boxes) {
  const ids = new Set(boxes.map((box) => box.id));
  return (overlaps ?? []).filter((entry) => ids.has(entry.a) && ids.has(entry.b) && ids.has(entry.owner))
    .map(({ a, b, owner }) => ({ a, b, owner }));
}

// ---------- undo ----------
//
// The face keeps its own steps: the canvas text with width and height. A
// change carrying the same `key` as the one before it (typing in one caption,
// sliding one strength) folds into one step until the step is sealed (the
// field loses focus, the slide is let go).

export function createHistory(current, limit = HISTORY_LIMIT) {
  return { past: [], future: [], current, key: null, limit };
}

const sameState = (a, b) => JSON.stringify(a) === JSON.stringify(b);

export function record(history, next, key = null) {
  if (sameState(next, history.current)) return false;
  if (key !== null && key === history.key) {
    history.current = next;
    history.future = [];
    return true;
  }
  history.past.push(history.current);
  while (history.past.length > history.limit) history.past.shift();
  history.current = next;
  history.future = [];
  history.key = key;
  return true;
}

export function seal(history) { history.key = null; }

export function undo(history) {
  if (!history.past.length) return null;
  history.future.push(history.current);
  history.current = history.past.pop();
  history.key = null;
  return history.current;
}

export function redo(history) {
  if (!history.future.length) return null;
  history.past.push(history.current);
  history.current = history.future.pop();
  history.key = null;
  return history.current;
}

// ---------- the nodes after this one ----------

function linkList(graph) {
  const links = graph?.links;
  if (!links) return [];
  if (typeof links.values === "function" && !Array.isArray(links)) return [...links.values()];
  return Object.values(links);
}

const nodesOf = (graph) => graph?.nodes ?? graph?._nodes ?? [];
const byId = (graph, id) => graph?.getNodeById?.(id) ?? nodesOf(graph).find((node) => String(node.id) === String(id)) ?? null;

// Where a node sits: its graph, the execution id prefix of that graph, and
// the subgraph nodes that hold it, outermost first.
function placeOf(rootGraph, node) {
  const walk = (graph, prefix, holders, depth) => {
    if (nodesOf(graph).includes(node)) return { graph, prefix, holders };
    if (depth > 16) return null;
    for (const holder of nodesOf(graph)) {
      if (!holder?.subgraph) continue;
      const found = walk(holder.subgraph, `${prefix}${holder.id}:`, [...holders, { graph, prefix, node: holder }], depth + 1);
      if (found) return found;
    }
    return null;
  };
  return rootGraph && node ? walk(rootGraph, "", [], 0) : null;
}

// Execution ids ("12", "5:3" inside the subgraph node 5) of every node fed,
// directly or further along, by `node`'s outputs: into a subgraph node
// through the matching input, out of one through the matching output. In the
// order they are reached, nearest first.
export function downstreamIds(rootGraph, node) {
  const start = placeOf(rootGraph, node);
  if (!start) return [];
  const found = [];
  const seen = new Set();
  const visit = (place, fromId, slot) => {
    const key = `${place.prefix}|${fromId}|${slot}`;
    if (seen.has(key)) return;
    seen.add(key);
    for (const link of linkList(place.graph)) {
      if (!link || String(link.origin_id) !== String(fromId)) continue;
      if (slot !== null && Number(link.origin_slot) !== Number(slot)) continue;
      if (Number(link.target_id) === SUBGRAPH_OUT) {
        const holder = place.holders.at(-1);
        if (holder) visit({ graph: holder.graph, prefix: holder.prefix, holders: place.holders.slice(0, -1) }, holder.node.id, link.target_slot);
        continue;
      }
      const target = byId(place.graph, link.target_id);
      if (!target) continue;
      const id = `${place.prefix}${target.id}`;
      if (target.subgraph) {
        visit({ graph: target.subgraph, prefix: `${id}:`, holders: [...place.holders, { graph: place.graph, prefix: place.prefix, node: target }] }, SUBGRAPH_IN, link.target_slot);
        continue;
      }
      if (!found.includes(id)) found.push(id);
      visit(place, target.id, null);
    }
  };
  visit(start, node.id, null);
  return found;
}

// ---------- the LoRA picker ----------

// Every word of the search is somewhere in the name.
export function loraMatches(name, query) {
  const words = String(query ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  const text = String(name ?? "").toLowerCase();
  return words.every((word) => text.includes(word));
}

// The picker's list: the LoRAs made for this node's model (all of them with
// `others`), that match the search, grouped by the folder they sit in.
export function pickerGroups(loras, { family, others = false, query = "" } = {}) {
  const groups = [];
  const index = new Map();
  for (const item of loras ?? []) {
    const name = typeof item === "string" ? item : item?.name;
    if (typeof name !== "string" || !name) continue;
    if (!others && (typeof item === "string" || item.family !== family)) continue;
    if (!loraMatches(name, query)) continue;
    const path = name.replaceAll("\\", "/");
    const cut = path.lastIndexOf("/");
    const folder = cut >= 0 ? path.slice(0, cut) : "";
    if (!index.has(folder)) {
      index.set(folder, { folder, names: [] });
      groups.push(index.get(folder));
    }
    index.get(folder).names.push(name);
  }
  return groups;
}

// A LoRA's name as a box shows it: the file name, no folder or extension.
export function loraLabel(name) {
  return String(name ?? "").split(/[\\/]/).pop().replace(/\.(safetensors|sft|ckpt|pt)$/i, "");
}

// A LoRA's name short enough for the chip on a box: the file name, no folder
// or extension, without the training step a trainer adds to the end
// ("Tifa-L-800_000003200" is "Tifa-L-800"). A name that is only a number
// keeps it.
const STEP_TAILS = [
  /[-_. ]+(?:steps?|epoch|ep|e|s)?[-_]?0\d{2,}$/i, // _000003200, -step00002000, _e000010
  /[-_. ]+(?:steps?|epoch)[-_]?\d+$/i, // -step2000, _epoch12
  /[-_. ]+\d{6,}$/, // _123456
];
export function loraShortName(name) {
  const label = loraLabel(name);
  for (const tail of STEP_TAILS) {
    const cut = label.replace(tail, "");
    if (cut !== label && cut.trim()) return cut;
  }
  return label;
}

// A strength as a box shows it: 0.8, 1.25, -2.
export const strengthText = (value) => String(Number(Number(value).toFixed(2)));

// The chip at the foot of a box: the first LoRA that runs, its strength when
// it is not 1, and "+1" for each more. Empty when no LoRA runs.
export function loraChipText(list) {
  const running = liveLoras(list);
  if (!running.length) return "";
  const [first] = running;
  const strength = Number(first.strength ?? 1);
  const parts = [loraShortName(first.name)];
  if (strength !== 1) parts.push(strengthText(strength));
  if (running.length > 1) parts.push(`+${running.length - 1}`);
  return parts.join(" ");
}

// A new node's canvas: two person boxes, one in each half, so it can run
// before anyone draws. No captions and no LoRAs; on the 16 px grid.
export function starterBoxes(width, height) {
  const taken = new Set();
  const make = (x) => {
    const id = newId(taken);
    taken.add(id);
    return { id, kind: "person", caption: "", words: "", x, y: 0.08, w: 0.38, h: 0.86, color: PALETTE[taken.size - 1], on: true, loras: [], tags: [], palette: [] };
  };
  return snapBoxes([make(0.08), make(0.54)], width, height);
}

// Where "Add a box" puts a new person: a tall box in the middle, moved along
// a step at a time while a box already starts there. Shares of the picture.
export function addedBoxRect(boxes, width, height) {
  const step = (GRID * 2) / Math.max(width, height);
  const base = { x: 0.35, y: 0.12, w: 0.3, h: 0.76 };
  const near = (a, b) => Math.abs(a - b) < step / 2;
  for (let k = 0; k < 12; k += 1) {
    const rect = { ...base, x: base.x + k * step, y: base.y + (k % 3) * step };
    if (rect.x + rect.w > 1 || rect.y + rect.h > 1) break;
    if (!(boxes ?? []).some((box) => near(box.x, rect.x) && near(box.y, rect.y))) return snapBoxes([rect], width, height)[0];
  }
  return snapBoxes([base], width, height)[0];
}
