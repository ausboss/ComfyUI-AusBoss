// Pure logic for Workflow Bookmark 🆎 — shortcut normalization, active-workflow
// bookmark discovery, smart labeling, safe-area viewport framing, paste key
// deduplication, and return-view matching. No DOM or ComfyUI imports so the
// entire module runs directly under node:test.

export const BOOKMARK_CLASS = "AUSBOSS_NODES_WorkflowBookmark";
export const BOOKMARK_DEFAULT_TITLE = "Workflow Bookmark 🆎";
export const BOOKMARK_PROPERTY = "ausboss_bookmark";

export const ZOOM_MIN = 0.15;
export const ZOOM_MAX = 4.0;
export const ZOOM_DEFAULT = 1.0;

export const FRAME_MODES = Object.freeze(["here", "group"]);

// Default auto-assigned shortcuts: digits 1-9, 0 first, then a-z.
export const SHORTCUT_POOL = Object.freeze(
  "1234567890ABCDEFGHIJKLMNOPQRSTUVWXYZ".split(""),
);

const MODIFIER_ORDER = Object.freeze(["Ctrl", "Alt", "Shift", "Meta"]);
const MODIFIER_KEYS = new Set([
  "CONTROL", "CTRL", "ALT", "SHIFT", "META", "OS", "COMMAND", "CMD", "ALTGRAPH",
]);

const TITLE_BAR_HEIGHT = 30;
const SAFE_MARGIN_X = 18;
const SAFE_MARGIN_Y = 14;
const GROUP_FILL = 0.88;
const GROUP_MARGIN = 22;

const NUMPAD_SYMBOLS = Object.freeze({
  NumpadDecimal: ".",
  NumpadAdd: "+",
  NumpadSubtract: "-",
  NumpadMultiply: "*",
  NumpadDivide: "/",
});

const SPECIAL_NAMES = Object.freeze({
  ARROWUP: "Up",
  ARROWDOWN: "Down",
  ARROWLEFT: "Left",
  ARROWRIGHT: "Right",
  UP: "Up",
  DOWN: "Down",
  LEFT: "Left",
  RIGHT: "Right",
  HOME: "Home",
  END: "End",
  PAGEUP: "PageUp",
  PAGEDOWN: "PageDown",
  INSERT: "Insert",
  TAB: "Tab",
  ENTER: "Enter",
  SPACE: "Space",
});

export function clampZoom(value, fallback = ZOOM_DEFAULT) {
  const num = Number(value);
  if (!Number.isFinite(num)) return fallback;
  const clamped = Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, num));
  return Math.round(clamped * 100) / 100;
}

export function normalizeFrameMode(value) {
  return value === "group" ? "group" : "here";
}

function normalizeModifier(token) {
  const upper = String(token ?? "").trim().toUpperCase();
  if (upper === "CTRL" || upper === "CONTROL") return "Ctrl";
  if (upper === "ALT" || upper === "OPTION") return "Alt";
  if (upper === "SHIFT") return "Shift";
  if (upper === "META" || upper === "CMD" || upper === "COMMAND" || upper === "OS" || upper === "SUPER") return "Meta";
  return null;
}

function normalizeKeyToken(raw) {
  const trimmed = String(raw ?? "").trim();
  if (!trimmed) return "";
  const upper = trimmed.toUpperCase();
  if (MODIFIER_KEYS.has(upper)) return "";
  const numMatch = /^(?:NUMPAD|NUM)\s*([0-9])$/i.exec(trimmed);
  if (numMatch) return `Num${numMatch[1]}`;
  const fMatch = /^F([1-9]|1[0-9]|2[0-4])$/i.exec(trimmed);
  if (fMatch) return `F${fMatch[1]}`;
  if (SPECIAL_NAMES[upper]) return SPECIAL_NAMES[upper];
  if (trimmed.length === 1) return trimmed.toUpperCase();
  return trimmed;
}

// Parse any user or stored shortcut string into canonical form:
//   "shift + 1" -> "Shift+1", "a" -> "A", "numpad 3" -> "Num3", "" -> "".
export function normalizeShortcut(raw) {
  const text = String(raw ?? "").trim();
  if (!text) return "";
  // Preserve a literal "+" key by replacing leading "+" or "++" temporarily.
  const encoded = text
    .replace(/\s*\+\s*/g, "+")
    .replace(/^\+$/, "__PLUS__")
    .replace(/\+\+$/, "+__PLUS__")
    .replace(/^\+\+/, "__PLUS__+");
  const parts = encoded.split("+").filter(Boolean).map((p) => (p === "__PLUS__" ? "+" : p));
  const mods = new Set();
  let key = "";
  for (const part of parts) {
    const mod = normalizeModifier(part);
    if (mod) {
      mods.add(mod);
    } else if (!key) {
      key = normalizeKeyToken(part);
    }
  }
  if (!key) return "";
  const orderedMods = MODIFIER_ORDER.filter((m) => mods.has(m));
  return orderedMods.length ? `${orderedMods.join("+")}+${key}` : key;
}

export function formatShortcut(shortcut) {
  const norm = normalizeShortcut(shortcut);
  if (!norm) return "";
  return norm.replace(/\bNum([0-9])\b/g, "Num $1").replace(/\+/g, " + ");
}

// Extract the canonical key token from a KeyboardEvent, resilient across
// keyboard layouts (Shift+1 -> "Shift+1" instead of "Shift+!", Alt+1 on Mac,
// and Numpad keys with NumLock on or off).
export function shortcutFromEvent(event, { separateNumpad = false } = {}) {
  if (!event) return "";
  if (typeof event.getModifierState === "function" && event.getModifierState("AltGraph")) {
    return "";
  }
  const rawKey = String(event.key ?? "");
  const code = String(event.code ?? "");
  if (MODIFIER_KEYS.has(rawKey.toUpperCase())) return "";
  if (rawKey === "Unidentified" || rawKey === "Dead" || rawKey === "Process") return "";

  const mods = [];
  if (event.ctrlKey) mods.push("Ctrl");
  if (event.altKey) mods.push("Alt");
  if (event.shiftKey) mods.push("Shift");
  if (event.metaKey) mods.push("Meta");

  let key = "";
  const numpadDigit = /^Numpad([0-9])$/.exec(code);
  if (numpadDigit) {
    key = separateNumpad ? `Num${numpadDigit[1]}` : numpadDigit[1];
  } else if (NUMPAD_SYMBOLS[code]) {
    key = NUMPAD_SYMBOLS[code];
  } else if (/^F([1-9]|1[0-9]|2[0-4])$/.test(code)) {
    key = code;
  } else if (mods.length > 0 && /^Digit([0-9])$/.test(code)) {
    key = code.slice(5);
  } else if (mods.length > 0 && /^Key([A-Z])$/.test(code)) {
    key = code.slice(3);
  } else if (rawKey === " ") {
    key = "Space";
  } else {
    key = normalizeKeyToken(rawKey);
  }

  if (!key) return "";
  return mods.length ? `${mods.join("+")}+${key}` : key;
}

// Fold Num0-Num9 down to 0-9 when separateNumpad is off so saved Num1
// shortcuts still match top-row 1 and vice versa.
export function canonicalMatchKey(shortcut, { separateNumpad = false } = {}) {
  const norm = normalizeShortcut(shortcut);
  if (!norm) return "";
  if (separateNumpad) return norm;
  return norm.replace(/(^|\+)Num([0-9])$/, "$1$2");
}

export function eventMatchesShortcut(event, shortcut, { separateNumpad = false } = {}) {
  const target = canonicalMatchKey(shortcut, { separateNumpad });
  if (!target) return false;
  const pressed = canonicalMatchKey(shortcutFromEvent(event, { separateNumpad }), { separateNumpad });
  return Boolean(pressed) && pressed === target;
}

export function normalizeBookmark(raw, fallbackKey = "") {
  const obj = raw && typeof raw === "object" ? raw : {};
  const hasKey = Object.prototype.hasOwnProperty.call(obj, "key");
  return {
    key: normalizeShortcut(hasKey ? obj.key : fallbackKey),
    zoom: clampZoom(obj.zoom, ZOOM_DEFAULT),
    frame: normalizeFrameMode(obj.frame),
  };
}

export function readBookmark(node) {
  return normalizeBookmark(node?.properties?.[BOOKMARK_PROPERTY]);
}

export function isBookmarkNode(node) {
  return Boolean(node) && (node.comfyClass === BOOKMARK_CLASS || node.type === BOOKMARK_CLASS);
}

// Always resolve the displayed workflow root from canvas.graph, never from a
// stale app.graph / app.rootGraph reference (ComfyUI_frontend#24509).
export function displayedRootGraph(canvas, fallbackGraph = null) {
  const current =
    (typeof canvas?.getCurrentGraph === "function" ? canvas.getCurrentGraph() : null)
    ?? canvas?.graph
    ?? fallbackGraph
    ?? null;
  if (!current) return null;
  return current.rootGraph ?? current;
}

export function sameWorkflow(graphA, graphB) {
  if (!graphA || !graphB) return false;
  const rootA = graphA.rootGraph ?? graphA;
  const rootB = graphB.rootGraph ?? graphB;
  return rootA === rootB;
}

// Walk ONLY the given root graph and its owned subgraphs, collecting every
// Workflow Bookmark node along with the subgraph path needed to open it.
export function collectBookmarks(rootGraph) {
  if (!rootGraph) return [];
  const results = [];
  const visitedGraphs = new WeakSet();
  const visitedNodes = new WeakSet();

  const walk = (graph, path) => {
    if (!graph || visitedGraphs.has(graph)) return;
    visitedGraphs.add(graph);
    const nodes = graph._nodes ?? graph.nodes ?? [];
    for (const node of nodes) {
      if (!node || visitedNodes.has(node)) continue;
      if (isBookmarkNode(node)) {
        visitedNodes.add(node);
        results.push({ node, graph, subgraphPath: path });
      }
      if (node.subgraph && typeof node.subgraph === "object") {
        walk(node.subgraph, [...path, { subgraph: node.subgraph, fromNode: node }]);
      }
    }
  };

  walk(rootGraph, []);
  return results;
}

function shortcutSortKey(shortcut) {
  const norm = normalizeShortcut(shortcut);
  if (!norm) return [9, 999, ""];
  const hasMod = norm.includes("+");
  const base = hasMod ? norm.slice(norm.lastIndexOf("+") + 1) : norm;
  if (!hasMod) {
    if (/^[1-9]$/.test(base)) return [0, Number(base), norm];
    if (base === "0") return [0, 10, norm];
    const num = /^Num([0-9])$/.exec(base);
    if (num) return [1, num[1] === "0" ? 10 : Number(num[1]), norm];
    if (/^[A-Z]$/.test(base)) return [2, base.charCodeAt(0), norm];
    const fn = /^F([0-9]+)$/.exec(base);
    if (fn) return [3, Number(fn[1]), norm];
    return [4, 0, norm];
  }
  const baseOrder = shortcutSortKey(base);
  return [5 + Math.min(baseOrder[0], 3), baseOrder[1], norm];
}

export function compareShortcutKeys(a, b) {
  const ka = shortcutSortKey(a);
  const kb = shortcutSortKey(b);
  if (ka[0] !== kb[0]) return ka[0] - kb[0];
  if (ka[1] !== kb[1]) return ka[1] - kb[1];
  return ka[2].localeCompare(kb[2]);
}

export function groupRect(group) {
  if (!group) return null;
  const pos = group.pos ?? group._pos;
  const size = group.size ?? group._size;
  const x = Number(pos?.[0]);
  const y = Number(pos?.[1]);
  const w = Number(size?.[0]);
  const h = Number(size?.[1]);
  if (![x, y, w, h].every(Number.isFinite) || w <= 0 || h <= 0) return null;
  return [x, y, w, h];
}

// Pick the smallest group whose bounding box holds the bookmark's center,
// so nested groups resolve to the innermost one.
export function containingGroup(node, graph) {
  const groups = graph?._groups ?? graph?.groups ?? [];
  if (!node || !groups.length) return null;
  const nx = Number(node.pos?.[0]);
  const ny = Number(node.pos?.[1]);
  if (!Number.isFinite(nx) || !Number.isFinite(ny)) return null;
  const nw = Number(node.size?.[0]) || 0;
  const nh = Number(node.size?.[1]) || 0;
  const cx = nx + nw * 0.5;
  const cy = ny + nh * 0.5;

  let best = null;
  let bestArea = Infinity;
  for (const group of groups) {
    const rect = groupRect(group);
    if (!rect) continue;
    const [gx, gy, gw, gh] = rect;
    const insideCenter = cx >= gx && cx <= gx + gw && cy >= gy && cy <= gy + gh;
    const insideCorner = nx >= gx && nx <= gx + gw && ny >= gy && ny <= gy + gh;
    if (!insideCenter && !insideCorner) continue;
    const area = gw * gh;
    if (area < bestArea) {
      bestArea = area;
      best = group;
    }
  }
  return best;
}

export function isDefaultTitle(title) {
  const trimmed = String(title ?? "").trim();
  return !trimmed || trimmed === BOOKMARK_DEFAULT_TITLE || trimmed === "Workflow Bookmark";
}

export function bookmarkLabel(node, graph, data = readBookmark(node)) {
  const title = String(node?.title ?? "").trim();
  if (title && !isDefaultTitle(title)) return title;
  const group = containingGroup(node, graph);
  const groupTitle = String(group?.title ?? "").trim();
  if (groupTitle) return groupTitle;
  const formatted = formatShortcut(data?.key);
  return formatted ? `Bookmark ${formatted}` : "Bookmark";
}

export function sortBookmarks(entries) {
  return [...entries].sort((a, b) => {
    const da = readBookmark(a.node);
    const db = readBookmark(b.node);
    const keyCmp = compareShortcutKeys(da.key, db.key);
    if (keyCmp !== 0) return keyCmp;
    const la = bookmarkLabel(a.node, a.graph, da);
    const lb = bookmarkLabel(b.node, b.graph, db);
    const labelCmp = la.localeCompare(lb);
    if (labelCmp !== 0) return labelCmp;
    return String(a.node?.id ?? "").localeCompare(String(b.node?.id ?? ""), undefined, { numeric: true });
  });
}

export function nextFreeShortcut(entries, excludeNode = null, { separateNumpad = false } = {}) {
  const used = new Set();
  for (const entry of entries) {
    if (excludeNode && entry.node === excludeNode) continue;
    const key = canonicalMatchKey(readBookmark(entry.node).key, { separateNumpad });
    if (key) used.add(key);
  }
  for (const candidate of SHORTCUT_POOL) {
    if (!used.has(candidate)) return candidate;
  }
  return "";
}

export function duplicateKeys(entries, { separateNumpad = false } = {}) {
  const counts = new Map();
  for (const entry of entries) {
    const key = canonicalMatchKey(readBookmark(entry.node).key, { separateNumpad });
    if (!key) continue;
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  const dupes = new Set();
  for (const [key, count] of counts) {
    if (count > 1) dupes.add(key);
  }
  return dupes;
}

// When bookmarks are pasted/duplicated into a workflow that already uses those
// keys, advance only the colliding pasted copies to the next free key. Pasting
// a set into an empty workflow keeps every original key intact.
export function reassignPastedShortcuts(pastedNodes, allEntries, { separateNumpad = false } = {}) {
  const pastedSet = new Set(pastedNodes.filter(isBookmarkNode));
  if (!pastedSet.size) return [];

  const used = new Set();
  for (const entry of allEntries) {
    if (pastedSet.has(entry.node)) continue;
    const key = canonicalMatchKey(readBookmark(entry.node).key, { separateNumpad });
    if (key) used.add(key);
  }

  const changed = [];
  for (const node of pastedNodes) {
    if (!isBookmarkNode(node)) continue;
    const data = readBookmark(node);
    const matchKey = canonicalMatchKey(data.key, { separateNumpad });
    if (matchKey && used.has(matchKey)) {
      let next = "";
      for (const candidate of SHORTCUT_POOL) {
        if (!used.has(candidate)) {
          next = candidate;
          break;
        }
      }
      changed.push({ node, previousKey: data.key, nextKey: next });
      if (next) used.add(next);
    } else if (matchKey) {
      used.add(matchKey);
    }
  }
  return changed;
}

// Safe-area-aware "Here" view: places the bookmark's title bar cleanly below
// ComfyUI's top chrome and right of the left sidebar at any zoom level.
export function computeHereView(node, zoom, inset = {}) {
  const scale = clampZoom(zoom, ZOOM_DEFAULT);
  const left = Math.max(0, Number(inset.left) || 0);
  const top = Math.max(0, Number(inset.top) || 0);
  const x = Number(node?.pos?.[0]) || 0;
  const y = Number(node?.pos?.[1]) || 0;
  return {
    scale,
    offset: [
      (left + SAFE_MARGIN_X) / scale - x,
      (top + SAFE_MARGIN_Y) / scale - y + TITLE_BAR_HEIGHT,
    ],
  };
}

// Safe-area-aware "Group" view: fits the entire group centered inside the
// unobstructed canvas area.
export function computeGroupView(group, viewSize, inset = {}) {
  const rect = groupRect(group);
  if (!rect) return null;
  const [gx, gy, gw, gh] = rect;
  const viewW = Math.max(320, Number(viewSize?.width) || 1280);
  const viewH = Math.max(240, Number(viewSize?.height) || 720);
  const left = Math.max(0, Number(inset.left) || 0) + GROUP_MARGIN;
  const top = Math.max(0, Number(inset.top) || 0) + GROUP_MARGIN;
  const right = Math.max(0, Number(inset.right) || 0) + GROUP_MARGIN;
  const bottom = Math.max(0, Number(inset.bottom) || 0) + GROUP_MARGIN;
  const openW = Math.max(180, viewW - left - right);
  const openH = Math.max(140, viewH - top - bottom);

  const rawScale = Math.min((openW * GROUP_FILL) / gw, (openH * GROUP_FILL) / gh);
  const scale = clampZoom(rawScale, ZOOM_DEFAULT);
  const centerX = left + openW * 0.5;
  const centerY = top + openH * 0.5;
  return {
    scale,
    offset: [
      centerX / scale - (gx + gw * 0.5),
      centerY / scale - (gy + gh * 0.5),
    ],
  };
}

export function computeTargetView(node, graph, data, viewSize, inset = {}) {
  const normalized = normalizeBookmark(data);
  if (normalized.frame === "group") {
    const group = containingGroup(node, graph);
    if (group) {
      const fitted = computeGroupView(group, viewSize, inset);
      if (fitted) {
        return { ...fitted, usedGroup: true, groupTitle: String(group.title ?? "").trim() };
      }
    }
  }
  return { ...computeHereView(node, normalized.zoom, inset), usedGroup: false, groupTitle: "" };
}

// Check if the viewport is already resting at `target` (within small tolerance)
// so pressing the same bookmark key a second time bounces back to previous view.
export function isAtView(current, target) {
  if (!current || !target) return false;
  if (current.graphId !== target.graphId) return false;
  if (Math.abs((Number(current.scale) || 1) - (Number(target.scale) || 1)) > 0.03) return false;
  const scale = Math.max(ZOOM_MIN, Number(target.scale) || 1);
  const dx = Math.abs(((Number(current.offset?.[0]) || 0) - (Number(target.offset?.[0]) || 0)) * scale);
  const dy = Math.abs(((Number(current.offset?.[1]) || 0) - (Number(target.offset?.[1]) || 0)) * scale);
  return dx <= 28 && dy <= 28;
}

// What sits on the canvas moves with the view, so it is never page chrome: a
// node (Nodes 2.0), a node's panel (classic) or the toolbox over a selection.
// Counted as a toolbar, the button in the bookmark's own title bar gave the
// same bookmark a second, lower view.
const GRAPH_CONTENT = ".lg-node, [data-node-id], .dom-widget, .selection-toolbox";

export function isGraphContent(element) {
  return Boolean(element?.closest?.(GRAPH_CONTENT));
}

// Where the canvas is, or is about to be: a key pressed during a glide counts
// from the glide's end, never from a spot on the way.
export function restingView(current, glide) {
  if (!current || !glide || glide.graph !== current.graph) return current;
  return { ...current, scale: glide.target.scale, offset: [...glide.target.offset] };
}

// True when a second press of a bookmark's key should go back. `trip` is what
// its jump stored. The bookmark's view is worked out from the screen as it was
// measured then, so a sidebar opened since does not make it a different place.
export function isReturnPress(current, trip, node, graph, data) {
  if (!current || !trip?.measure || trip.bookmarkId !== node?.id) return false;
  const { viewSize, inset } = trip.measure;
  const landed = computeTargetView(node, graph, data, viewSize, inset);
  return isAtView(current, { ...landed, graphId: graph?.id });
}

export function easeOutCubic(t) {
  const clamped = Math.max(0, Math.min(1, Number(t) || 0));
  return 1 - (1 - clamped) ** 3;
}

export function interpolateView(from, to, t) {
  const k = easeOutCubic(t);
  return {
    scale: from.scale + (to.scale - from.scale) * k,
    offset: [
      from.offset[0] + (to.offset[0] - from.offset[0]) * k,
      from.offset[1] + (to.offset[1] - from.offset[1]) * k,
    ],
  };
}

// When multiple bookmarks share a shortcut key, cycle through them cleanly.
export function pickMatchEntry(matches, lastNodeId = null) {
  if (!matches.length) return null;
  if (matches.length === 1 || lastNodeId == null) return matches[0];
  const index = matches.findIndex((entry) => String(entry.node?.id) === String(lastNodeId));
  if (index < 0) return matches[0];
  return matches[(index + 1) % matches.length];
}
