// Workflow Bookmark 🆎 — mark spots in a workflow and jump to them with a key.
//
// Registered on the backend so ComfyUI-Manager and the Registry recognize saved
// workflows and the node wears the AusBoss badge; marked virtual here so it
// never enters a prompt.
//
// All keyboard shortcuts flow through one global listener that walks ONLY the
// currently displayed workflow root (app.canvas.graph.rootGraph) and its owned
// subgraphs. Background workflow tabs are never seen, preventing cross-tab
// jumps. Every pure decision lives in js/shared/workflow_bookmark.mjs under
// node:test.

import { app } from "../../../scripts/app.js";
import {
  chainCallback,
  keepDomWidgetWidthAuto,
  notifyAusbossChange,
  showToast,
} from "../shared/index.mjs";
import { onPaste } from "../shared/paste_ids.mjs";
import { holdNodeMinWidth, pinVuePanelHeight } from "../shared/panel_layout.mjs";
import { makeScrubInput } from "../shared/scrub_input.mjs";
import { makeSlideSwitch } from "../shared/slide_switch.mjs";
import {
  CONTROL_HEIGHT,
  FONT_UI,
  RADIUS_CARD,
  RADIUS_CONTROL,
  RADIUS_XS,
  THEME as T,
} from "../shared/theme.mjs";
import {
  BOOKMARK_CLASS,
  BOOKMARK_PROPERTY,
  ZOOM_DEFAULT,
  ZOOM_MAX,
  ZOOM_MIN,
  bookmarkLabel,
  canonicalMatchKey,
  clampZoom,
  collectBookmarks,
  computeTargetView,
  containingGroup,
  displayedRootGraph,
  duplicateKeys,
  eventMatchesShortcut,
  formatShortcut,
  interpolateView,
  isAtView,
  isBookmarkNode,
  nextFreeShortcut,
  normalizeBookmark,
  pickMatchEntry,
  readBookmark,
  reassignPastedShortcuts,
  sameWorkflow,
  shortcutFromEvent,
  sortBookmarks,
} from "../shared/workflow_bookmark.mjs";

const NODE_CLASS = BOOKMARK_CLASS;
const CSS_ID = "ausboss-workflow-bookmark-css";
const WIDGET_NAME = "ausboss_workflow_bookmark";

const DEFAULT_WIDTH = 248;
const MIN_WIDTH = 225;
const WIDGETS_TOP = 2;
const BOTTOM_TRIM = 10;
const CARD_PAD_Y = 7;
const ROW_GAP = 5;
const ROW_COUNT = 3;
// Card height: 3 rows of CONTROL_HEIGHT + 2 gaps + top/bottom card padding +
// 20px DOM wrapper inset.
const PANEL_HEIGHT =
  ROW_COUNT * CONTROL_HEIGHT + (ROW_COUNT - 1) * ROW_GAP + CARD_PAD_Y * 2 + 20;

const ANIMATE_MS = 180;
const PILL_MS = 1150;
const RECHECK_MS = 220;

const SETTING_ANIMATE = "AusBoss.Bookmarks.Animate";
const SETTING_TOGGLE_BACK = "AusBoss.Bookmarks.ToggleBack";
const SETTING_SEPARATE_NUMPAD = "AusBoss.Bookmarks.SeparateNumpad";
const SETTING_TOPBAR = "AusBoss.Bookmarks.TopBarButton";
const SETTING_CONTEXT_MENU = "AusBoss.Bookmarks.ContextMenu";
const SETTING_JUMP_PILL = "AusBoss.Bookmarks.JumpPill";

const ICON_JUMP =
  `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">`
  + `<circle cx="8" cy="8" r="5"/>`
  + `<path d="M8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2"/>`
  + `<circle cx="8" cy="8" r="1.2" fill="currentColor" stroke="none"/>`
  + `</svg>`;

const ICON_CAPTURE =
  `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">`
  + `<path d="M2.5 6V3.5a1 1 0 0 1 1-1H6M10 2.5h2.5a1 1 0 0 1 1 1V6M13.5 10v2.5a1 1 0 0 1-1 1H10M6 13.5H3.5a1 1 0 0 1-1-1V10"/>`
  + `<circle cx="8" cy="8" r="1.8"/>`
  + `</svg>`;

const ICON_BOOKMARK =
  `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">`
  + `<path d="M4 2.5h8a1 1 0 0 1 1 1v10.3l-5-3.1-5 3.1V3.5a1 1 0 0 1 1-1Z"/>`
  + `</svg>`;

const liveStates = new Set();
let recordingState = null;
let hookedCanvas = null;
let animFrame = null;
let pillEl = null;
let pillTimer = null;
let topBarMount = null;
let topBarPopup = null;
let syncTimer = null;
let lastSyncAt = 0;

// Per-workflow return slot (WeakMap keyed by rootGraph object so background
// tabs keep their own return slot and garbage-collect when closed).
const returnByRoot = new WeakMap();
// Last jumped bookmark id per rootGraph (for duplicate-key cycling & Next/Prev).
const lastJumpByRoot = new WeakMap();

function settingBool(id, fallback = true) {
  const value = app?.ui?.settings?.getSettingValue?.(id)
    ?? app?.extensionManager?.setting?.get?.(id);
  return typeof value === "boolean" ? value : fallback;
}

function separateNumpad() {
  return settingBool(SETTING_SEPARATE_NUMPAD, false);
}

function ensureCss() {
  if (document.getElementById(CSS_ID)) return;
  const style = document.createElement("style");
  style.id = CSS_ID;
  style.textContent = `
.ausboss-bm{box-sizing:border-box;width:100%;height:100%;overflow:hidden;pointer-events:none;font:500 12px/1.2 ${FONT_UI};color:${T.inkSoft}}
.ausboss-bm-card{box-sizing:border-box;width:100%;padding:${CARD_PAD_Y}px 8px;border-radius:${RADIUS_CARD}px;background:${T.card};display:flex;flex-direction:column;gap:${ROW_GAP}px;overflow:hidden}
.ausboss-bm-row{display:grid;grid-template-columns:36px minmax(0,1fr) ${CONTROL_HEIGHT}px;align-items:center;gap:5px;min-height:${CONTROL_HEIGHT}px}
.ausboss-bm-row.two{grid-template-columns:36px minmax(0,1fr)}
.ausboss-bm-row.dimmed{opacity:.35;pointer-events:none}
.ausboss-bm-label{color:${T.label};font:500 11px/1 ${FONT_UI};white-space:nowrap;user-select:none}
.ausboss-bm-key{box-sizing:border-box;height:${CONTROL_HEIGHT}px;min-width:0;width:100%;padding:0 8px;border:1px solid transparent;border-radius:${RADIUS_CONTROL}px;background:${T.brandSoft};color:${T.brandInk};font:700 12px/1 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.02em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer;pointer-events:auto;transition:background .12s ease,color .12s ease}
.ausboss-bm-key:hover{background:${T.brandSoftHover};color:${T.inkHover}}
.ausboss-bm-key.empty{background:${T.fill};color:${T.faint};font-family:${FONT_UI};font-weight:500}
.ausboss-bm-key.empty:hover{background:${T.fillHover};color:${T.inkSoft}}
.ausboss-bm-key.recording{background:${T.brand};color:${T.onBrand};font-family:${FONT_UI};font-weight:700}
.ausboss-bm-key.duplicate{background:${T.warnSoft};color:${T.warnInk}}
.ausboss-bm-key.duplicate:hover{background:${T.warnSoft};color:${T.inkHover}}
.ausboss-bm-key:focus-visible,.ausboss-bm-icon:focus-visible{outline:2px solid ${T.brand};outline-offset:1px}
.ausboss-bm-icon{box-sizing:border-box;display:grid;place-items:center;width:${CONTROL_HEIGHT}px;height:${CONTROL_HEIGHT}px;padding:0;border:1px solid transparent;border-radius:${RADIUS_CONTROL}px;background:${T.fill};color:${T.label};cursor:pointer;pointer-events:auto;transition:background .12s ease,color .12s ease}
.ausboss-bm-icon:hover{background:${T.fillHover};color:${T.brandInk}}
.ausboss-bm-row .ausboss-slide{width:100%;height:${CONTROL_HEIGHT}px;pointer-events:auto}
.ausboss-bm-row .ausboss-scrub{width:100%;min-width:0;height:${CONTROL_HEIGHT}px;pointer-events:auto}
.ausboss-bm-pill{position:fixed;left:50%;bottom:24px;transform:translateX(-50%) translateY(6px);z-index:10000;display:inline-flex;align-items:center;gap:8px;padding:7px 13px;border-radius:999px;background:${T.card};color:${T.ink};font:600 12px/1.2 ${FONT_UI};box-shadow:0 8px 24px rgba(0,0,0,.45);border:1px solid ${T.rule};pointer-events:none;opacity:0;transition:opacity .14s ease,transform .14s ease}
.ausboss-bm-pill.show{opacity:1;transform:translateX(-50%) translateY(0)}
.ausboss-bm-pill-key{display:inline-flex;align-items:center;justify-content:center;min-width:20px;height:20px;padding:0 6px;border-radius:${RADIUS_XS}px;background:${T.brandSoft};color:${T.brandInk};font:700 11px/1 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.ausboss-bm-pill-meta{color:${T.faint};font:500 11px/1 ${FONT_UI}}
.ausboss-bm-topbtn{box-sizing:border-box;display:inline-flex;align-items:center;gap:5px;height:32px;padding:0 9px;margin:0 4px;border:1px solid transparent;border-radius:${RADIUS_CONTROL}px;background:${T.fill};color:${T.inkSoft};font:600 12px/1 ${FONT_UI};cursor:pointer;vertical-align:middle}
.ausboss-bm-topbtn:hover,.ausboss-bm-topbtn.open{background:${T.fillHover};color:${T.brandInk}}
.ausboss-bm-topbtn[hidden]{display:none}
.ausboss-bm-topbtn-count{display:inline-flex;align-items:center;justify-content:center;min-width:16px;height:16px;padding:0 4px;border-radius:999px;background:${T.brandSoft};color:${T.brandInk};font:700 10px/1 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.ausboss-bm-menu{position:fixed;z-index:10001;min-width:210px;max-width:300px;max-height:360px;overflow-y:auto;padding:5px;border-radius:${RADIUS_CARD}px;background:${T.card};border:1px solid ${T.rule};box-shadow:0 12px 32px rgba(0,0,0,.55);font:500 12px/1.25 ${FONT_UI};color:${T.inkSoft}}
.ausboss-bm-menu-head{padding:4px 8px 6px;color:${T.faint};font:600 10px/1 ${FONT_UI};letter-spacing:.08em;text-transform:uppercase}
.ausboss-bm-menu-item{box-sizing:border-box;display:flex;align-items:center;gap:8px;width:100%;padding:6px 8px;border:0;border-radius:${RADIUS_CONTROL}px;background:transparent;color:${T.inkSoft};font:500 12px/1.2 ${FONT_UI};text-align:left;cursor:pointer}
.ausboss-bm-menu-item:hover{background:${T.fill};color:${T.inkHover}}
.ausboss-bm-menu-key{flex:none;min-width:24px;padding:2px 6px;border-radius:${RADIUS_XS}px;background:${T.brandSoft};color:${T.brandInk};font:700 11px/1.1 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;text-align:center}
.ausboss-bm-menu-key.empty{background:${T.fill};color:${T.faint}}
.ausboss-bm-menu-name{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ausboss-bm-menu-tag{flex:none;color:${T.faint};font:500 10px/1 ${FONT_UI}}
.ausboss-bm-menu-sep{height:1px;margin:4px 6px;background:${T.rule}}
@media (prefers-reduced-motion: reduce){.ausboss-bm-pill,.ausboss-bm-key,.ausboss-bm-icon{transition:none}}
`;
  document.head.append(style);
}

// ---------------------------------------------------------------------------
// Active-workflow bookmark discovery & viewport math
// ---------------------------------------------------------------------------

function activeRoot() {
  return displayedRootGraph(app?.canvas, app?.graph);
}

function activeEntries() {
  const root = activeRoot();
  if (!root) return [];
  return sortBookmarks(collectBookmarks(root));
}

function measureSafeInset() {
  const canvasEl = app?.canvas?.canvas;
  const cr = canvasEl?.getBoundingClientRect?.() ?? {
    left: 0,
    top: 0,
    right: window.innerWidth || 1280,
    bottom: window.innerHeight || 720,
    width: window.innerWidth || 1280,
    height: window.innerHeight || 720,
  };
  let left = 0;
  let top = 0;
  let right = 0;
  let bottom = 0;

  const probe = (selector, edge, maxSpan) => {
    for (const el of document.querySelectorAll(selector)) {
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) continue;
      if (edge === "top") {
        if (r.top <= cr.top + 110 && r.bottom > cr.top && r.height < maxSpan) {
          top = Math.max(top, Math.min(maxSpan, r.bottom - cr.top));
        }
      } else if (edge === "left") {
        if (r.left <= cr.left + 40 && r.right > cr.left && r.width < maxSpan) {
          left = Math.max(left, Math.min(maxSpan, r.right - cr.left));
        }
      } else if (edge === "right") {
        if (r.right >= cr.right - 40 && r.left < cr.right && r.width < maxSpan) {
          right = Math.max(right, Math.min(maxSpan, cr.right - r.left));
        }
      } else if (edge === "bottom") {
        if (r.bottom >= cr.bottom - 40 && r.top < cr.bottom && r.height < maxSpan) {
          bottom = Math.max(bottom, Math.min(maxSpan, cr.bottom - r.top));
        }
      }
    }
  };

  // Clear ComfyUI's top workflow tabs, top action bar, floating Graph bar, and
  // left sidebar rail so bookmarks never hide behind UI chrome.
  probe(".workflow-tabs-container, .comfyui-menu, .actionbar, .subgraph-breadcrumb", "top", 120);
  probe(".side-tool-bar-container", "left", 100);
  probe(".side-bar-panel", "left", Math.min(420, Math.round(cr.width * 0.36)));

  // Also check any top-left floating controls sitting directly over the canvas
  // (e.g. ComfyUI's "Graph v" breadcrumb / toolbar pill in frontend 1.55+).
  for (const el of document.querySelectorAll("[class*='top-bar'], [class*='toolbar'], .comfyui-body-top")) {
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) continue;
    if (r.top <= cr.top + 100 && r.bottom > cr.top && r.bottom - cr.top < 120) {
      top = Math.max(top, r.bottom - cr.top);
    }
  }
  // Look for the floating top-left Graph dropdown pill specifically.
  const topLeftControls = document.elementsFromPoint?.(cr.left + Math.max(left, 64) + 20, cr.top + Math.max(top, 56) + 18) ?? [];
  for (const el of topLeftControls) {
    if (el === canvasEl || el.closest?.(".ausboss-bm")) continue;
    const btn = el.closest?.("button, [role='toolbar'], .pointer-events-auto");
    if (!btn) continue;
    const r = btn.getBoundingClientRect();
    if (r.height > 0 && r.height < 64 && r.bottom > cr.top && r.bottom - cr.top < 130) {
      top = Math.max(top, r.bottom - cr.top);
    }
  }

  return {
    viewSize: { width: cr.width || 1280, height: cr.height || 720 },
    inset: { left, top, right, bottom },
  };
}

function stopAnimation() {
  if (animFrame !== null) {
    cancelAnimationFrame(animFrame);
    animFrame = null;
  }
}

function applyCanvasView(canvas, view) {
  if (!canvas?.ds?.offset) return;
  canvas.ds.scale = view.scale;
  canvas.ds.offset[0] = view.offset[0];
  canvas.ds.offset[1] = view.offset[1];
  canvas.ds.onredraw?.(canvas.ds);
  canvas.setDirty?.(true, true);
}

function moveCanvasTo(canvas, target, { animate = true } = {}) {
  if (!canvas?.ds?.offset) return;
  stopAnimation();
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  if (!animate || reduced || !settingBool(SETTING_ANIMATE, true)) {
    applyCanvasView(canvas, target);
    return;
  }
  const from = {
    scale: Number(canvas.ds.scale) || 1,
    offset: [Number(canvas.ds.offset[0]) || 0, Number(canvas.ds.offset[1]) || 0],
  };
  let expected = from;
  const start = performance.now();
  const step = (now) => {
    // Stop cleanly if the user panned or zoomed mid-glide.
    if (
      Math.abs((Number(canvas.ds.scale) || 1) - expected.scale) > 1e-3
      || Math.abs((Number(canvas.ds.offset[0]) || 0) - expected.offset[0]) > 1
      || Math.abs((Number(canvas.ds.offset[1]) || 0) - expected.offset[1]) > 1
    ) {
      animFrame = null;
      return;
    }
    const t = Math.min(1, (now - start) / ANIMATE_MS);
    const next = interpolateView(from, target, t);
    expected = next;
    applyCanvasView(canvas, next);
    if (t < 1) {
      animFrame = requestAnimationFrame(step);
    } else {
      animFrame = null;
    }
  };
  animFrame = requestAnimationFrame(step);
}

function showJumpPill(keyText, label, meta = "") {
  if (!settingBool(SETTING_JUMP_PILL, true)) return;
  ensureCss();
  if (!pillEl) {
    pillEl = document.createElement("div");
    pillEl.className = "ausboss-bm-pill";
    pillEl.setAttribute("role", "status");
    pillEl.setAttribute("aria-live", "polite");
    document.body.append(pillEl);
  }
  pillEl.replaceChildren();
  if (keyText) {
    const badge = document.createElement("span");
    badge.className = "ausboss-bm-pill-key";
    badge.textContent = keyText;
    pillEl.append(badge);
  }
  const text = document.createElement("span");
  text.textContent = label;
  pillEl.append(text);
  if (meta) {
    const right = document.createElement("span");
    right.className = "ausboss-bm-pill-meta";
    right.textContent = meta;
    pillEl.append(right);
  }
  pillEl.classList.add("show");
  if (pillTimer) clearTimeout(pillTimer);
  pillTimer = setTimeout(() => {
    pillEl?.classList.remove("show");
    pillTimer = null;
  }, PILL_MS);
}

function currentCanvasSnapshot(canvas) {
  const graph = canvas?.getCurrentGraph?.() ?? canvas?.graph;
  if (!graph || !canvas?.ds?.offset) return null;
  return {
    graph,
    graphId: graph.id,
    scale: Number(canvas.ds.scale) || 1,
    offset: [Number(canvas.ds.offset[0]) || 0, Number(canvas.ds.offset[1]) || 0],
  };
}

// Switch subgraph ONLY inside the active workflow root. Never touches another
// workflow tab.
async function openGraphInSameWorkflow(canvas, targetGraph, subgraphPath = []) {
  const current = canvas?.getCurrentGraph?.() ?? canvas?.graph;
  if (!current || !targetGraph || !sameWorkflow(current, targetGraph)) return false;
  if (current === targetGraph) return true;
  if (typeof canvas.openSubgraph === "function") {
    const root = current.rootGraph ?? current;
    if (targetGraph === root) {
      canvas.openSubgraph(root, null);
    } else if (subgraphPath.length) {
      // Navigate from root down the chain so ComfyUI's breadcrumb stack stays valid.
      if (current !== root) canvas.openSubgraph(root, null);
      for (const hop of subgraphPath) {
        canvas.openSubgraph(hop.subgraph, hop.fromNode ?? null);
      }
    } else {
      canvas.openSubgraph(targetGraph, null);
    }
    await new Promise((resolve) => requestAnimationFrame(() => resolve()));
    return true;
  }
  if (typeof canvas.setGraph === "function") {
    canvas.setGraph(targetGraph);
    await new Promise((resolve) => requestAnimationFrame(() => resolve()));
    return true;
  }
  return false;
}

async function jumpToEntry(entry, { allowToggleBack = false } = {}) {
  const canvas = app?.canvas;
  const root = activeRoot();
  if (!canvas || !root || !entry?.node || !entry?.graph) return false;
  if (!sameWorkflow(entry.graph, root)) return false;

  const data = readBookmark(entry.node);
  const { viewSize, inset } = measureSafeInset();
  const target = computeTargetView(entry.node, entry.graph, data, viewSize, inset);
  const targetWithGraph = { ...target, graphId: entry.graph.id };
  const before = currentCanvasSnapshot(canvas);

  // Press the same bookmark key again while already sitting at it -> return!
  if (
    allowToggleBack
    && settingBool(SETTING_TOGGLE_BACK, true)
    && before
    && isAtView(before, targetWithGraph)
  ) {
    const saved = returnByRoot.get(root);
    if (saved && saved.bookmarkId === entry.node.id && sameWorkflow(saved.graph, root)) {
      return await returnToPreviousView();
    }
  }

  if (before) {
    returnByRoot.set(root, {
      ...before,
      bookmarkId: entry.node.id,
      subgraphPath: [],
    });
  }

  const switched = await openGraphInSameWorkflow(canvas, entry.graph, entry.subgraphPath);
  if (!switched) return false;

  // Re-measure safe inset if we switched subgraph (breadcrumb bar height can change).
  const finalMeasure = before?.graph !== entry.graph ? measureSafeInset() : { viewSize, inset };
  const finalTarget = computeTargetView(
    entry.node,
    entry.graph,
    data,
    finalMeasure.viewSize,
    finalMeasure.inset,
  );
  moveCanvasTo(canvas, finalTarget, { animate: before?.graph === entry.graph });
  lastJumpByRoot.set(root, entry.node.id);

  const label = bookmarkLabel(entry.node, entry.graph, data);
  const keyText = formatShortcut(data.key);
  const meta = finalTarget.usedGroup
    ? "Group"
    : `${finalTarget.scale.toFixed(2)}\u00d7`;
  showJumpPill(keyText, label, meta);
  return true;
}

async function returnToPreviousView() {
  const canvas = app?.canvas;
  const root = activeRoot();
  if (!canvas || !root) return false;
  const saved = returnByRoot.get(root);
  if (!saved || !sameWorkflow(saved.graph, root)) {
    showToast({ severity: "info", summary: "Workflow Bookmark", detail: "No previous view to return to yet.", life: 2200 });
    return false;
  }
  returnByRoot.delete(root);
  const current = canvas.getCurrentGraph?.() ?? canvas.graph;
  if (current !== saved.graph) {
    // Re-find subgraph path if returning inside a subgraph.
    let path = [];
    if (saved.graph !== root) {
      const match = collectBookmarks(root).find((e) => e.graph === saved.graph);
      if (match) path = match.subgraphPath;
    }
    await openGraphInSameWorkflow(canvas, saved.graph, path);
  }
  moveCanvasTo(canvas, { scale: saved.scale, offset: saved.offset }, { animate: current === saved.graph });
  showJumpPill("\u21a9", "Previous view");
  return true;
}

async function stepBookmark(delta) {
  const root = activeRoot();
  const entries = activeEntries();
  if (!root || !entries.length) return false;
  const lastId = lastJumpByRoot.get(root);
  const currentIdx = entries.findIndex((e) => e.node.id === lastId);
  const nextIdx = currentIdx < 0
    ? (delta > 0 ? 0 : entries.length - 1)
    : (currentIdx + delta + entries.length) % entries.length;
  return await jumpToEntry(entries[nextIdx], { allowToggleBack: false });
}

function addBookmarkAtCurrentView() {
  const canvas = app?.canvas;
  const graph = canvas?.getCurrentGraph?.() ?? canvas?.graph;
  if (!canvas || !graph || !window.LiteGraph?.createNode) return null;
  const node = window.LiteGraph.createNode(NODE_CLASS);
  if (!node) return null;

  const { inset } = measureSafeInset();
  const scale = clampZoom(canvas.ds?.scale ?? ZOOM_DEFAULT);
  const ox = Number(canvas.ds?.offset?.[0]) || 0;
  const oy = Number(canvas.ds?.offset?.[1]) || 0;
  node.pos = [
    Math.round((inset.left + 18) / scale - ox),
    Math.round((inset.top + 14) / scale - oy + 30),
  ];

  const entries = activeEntries();
  const key = nextFreeShortcut(entries, null, { separateNumpad: separateNumpad() });
  node.properties ??= {};
  node.properties[BOOKMARK_PROPERTY] = normalizeBookmark({ key, zoom: scale, frame: "here" });

  graph.add(node);
  notifyAusbossChange();
  scheduleSync();
  showToast({
    severity: "success",
    summary: "Workflow Bookmark",
    detail: key
      ? `Added bookmark [${formatShortcut(key)}] at ${scale.toFixed(2)}\u00d7.`
      : `Added bookmark at ${scale.toFixed(2)}\u00d7.`,
    life: 2400,
  });
  return node;
}

// ---------------------------------------------------------------------------
// Typing / modal target guard + single global keyboard listener
// ---------------------------------------------------------------------------

function isTypingOrModalTarget(target) {
  if (!(target instanceof Element)) return false;
  if (target.closest("input, textarea, select, [contenteditable='true'], [contenteditable='']")) {
    return true;
  }
  if (target.closest(".graphdialog, .litesearchbox, .p-dialog, .comfy-modal, .comfy-command-palette")) {
    return true;
  }
  // Any open modal dialog or search box on the page blocks bare shortcuts.
  if (document.querySelector(".graphdialog, .litesearchbox, .p-dialog-mask, .comfy-modal[style*='flex']")) {
    return true;
  }
  return false;
}

function handleGlobalKeydown(event) {
  if (event.repeat || event.isComposing) return;

  // Keycap recording mode takes top priority.
  if (recordingState) {
    event.preventDefault();
    event.stopPropagation();
    const rawKey = String(event.key ?? "");
    if (rawKey === "Escape") {
      stopRecording(recordingState);
      return;
    }
    if (rawKey === "Backspace" || rawKey === "Delete") {
      const state = recordingState;
      stopRecording(state);
      writeBookmark(state, { key: "" });
      return;
    }
    const captured = shortcutFromEvent(event, { separateNumpad: separateNumpad() });
    if (!captured) return; // Bare modifier key held down — keep waiting.
    const state = recordingState;
    stopRecording(state);
    writeBookmark(state, { key: captured });
    return;
  }

  if (isTypingOrModalTarget(event.target)) return;

  const entries = activeEntries();
  if (!entries.length) return;

  const sep = separateNumpad();
  const matches = entries.filter((entry) =>
    eventMatchesShortcut(event, readBookmark(entry.node).key, { separateNumpad: sep }),
  );
  if (!matches.length) return;

  const root = activeRoot();
  const target = pickMatchEntry(matches, root ? lastJumpByRoot.get(root) : null);
  if (!target) return;

  event.preventDefault();
  event.stopPropagation();
  jumpToEntry(target, { allowToggleBack: matches.length === 1 });
}

// ---------------------------------------------------------------------------
// Top-bar Bookmark button + popup menu (fail-soft)
// ---------------------------------------------------------------------------

function closeTopBarPopup() {
  if (topBarPopup) {
    topBarPopup.remove();
    topBarPopup = null;
  }
  topBarMount?.button?.classList.remove("open");
  window.removeEventListener("pointerdown", onWindowPointerDown, true);
  window.removeEventListener("keydown", onPopupEscape, true);
}

function onWindowPointerDown(event) {
  if (!topBarPopup) return;
  if (topBarPopup.contains(event.target) || topBarMount?.button?.contains(event.target)) return;
  closeTopBarPopup();
}

function onPopupEscape(event) {
  if (event.key === "Escape") closeTopBarPopup();
}

function openTopBarPopup() {
  if (!topBarMount?.button) return;
  if (topBarPopup) {
    closeTopBarPopup();
    return;
  }
  ensureCss();
  const entries = activeEntries();
  const root = activeRoot();
  const menu = document.createElement("div");
  menu.className = "ausboss-bm-menu";
  menu.setAttribute("role", "menu");

  const head = document.createElement("div");
  head.className = "ausboss-bm-menu-head";
  head.textContent = "Workflow Bookmarks";
  menu.append(head);

  for (const entry of entries) {
    const data = readBookmark(entry.node);
    const keyText = formatShortcut(data.key);
    const label = bookmarkLabel(entry.node, entry.graph, data);
    const item = document.createElement("button");
    item.type = "button";
    item.className = "ausboss-bm-menu-item";
    item.setAttribute("role", "menuitem");

    const keyEl = document.createElement("span");
    keyEl.className = `ausboss-bm-menu-key${keyText ? "" : " empty"}`;
    keyEl.textContent = keyText || "\u2014";

    const nameEl = document.createElement("span");
    nameEl.className = "ausboss-bm-menu-name";
    nameEl.textContent = label;

    const tagEl = document.createElement("span");
    tagEl.className = "ausboss-bm-menu-tag";
    const group = data.frame === "group" ? containingGroup(entry.node, entry.graph) : null;
    tagEl.textContent = entry.subgraphPath.length
      ? "Subgraph"
      : (group ? "Group" : `${data.zoom.toFixed(2)}\u00d7`);

    item.append(keyEl, nameEl, tagEl);
    item.addEventListener("click", () => {
      closeTopBarPopup();
      jumpToEntry(entry, { allowToggleBack: false });
    });
    menu.append(item);
  }

  const hasReturn = root && returnByRoot.has(root);
  if (hasReturn) {
    const sep = document.createElement("div");
    sep.className = "ausboss-bm-menu-sep";
    menu.append(sep);

    const back = document.createElement("button");
    back.type = "button";
    back.className = "ausboss-bm-menu-item";
    back.setAttribute("role", "menuitem");
    const k = document.createElement("span");
    k.className = "ausboss-bm-menu-key";
    k.textContent = "\u21a9";
    const n = document.createElement("span");
    n.className = "ausboss-bm-menu-name";
    n.textContent = "Previous view";
    back.append(k, n);
    back.addEventListener("click", () => {
      closeTopBarPopup();
      returnToPreviousView();
    });
    menu.append(back);
  }

  document.body.append(menu);
  const br = topBarMount.button.getBoundingClientRect();
  const mr = menu.getBoundingClientRect();
  const left = Math.max(8, Math.min((window.innerWidth || 1280) - mr.width - 8, br.right - mr.width));
  const top = Math.min((window.innerHeight || 720) - mr.height - 8, br.bottom + 6);
  menu.style.left = `${Math.round(left)}px`;
  menu.style.top = `${Math.round(top)}px`;

  topBarPopup = menu;
  topBarMount.button.classList.add("open");
  window.addEventListener("pointerdown", onWindowPointerDown, true);
  window.addEventListener("keydown", onPopupEscape, true);
}

function ensureTopBarButton() {
  if (!settingBool(SETTING_TOPBAR, true)) {
    if (topBarMount?.button) topBarMount.button.hidden = true;
    closeTopBarPopup();
    return;
  }
  const anchor = app?.menu?.settingsGroup?.element;
  if (!anchor?.parentElement) return;
  ensureCss();
  if (!topBarMount || !topBarMount.button.isConnected) {
    topBarMount?.button?.remove?.();
    // Reuse an existing connected button if present; drop any extras.
    const existing = [...document.querySelectorAll(".ausboss-bm-topbtn")];
    if (existing.length) {
      const keep = existing[0];
      for (const extra of existing.slice(1)) extra.remove();
      const count = keep.querySelector(".ausboss-bm-topbtn-count");
      if (count) {
        topBarMount = { button: keep, count };
      } else {
        keep.remove();
        topBarMount = null;
      }
    }
  }
  if (!topBarMount || !topBarMount.button.isConnected) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "ausboss-bm-topbtn";
    button.title = "Workflow Bookmarks \u{1f18e}";
    button.setAttribute("aria-label", "Workflow Bookmarks");
    button.innerHTML = ICON_BOOKMARK;
    const count = document.createElement("span");
    count.className = "ausboss-bm-topbtn-count";
    button.append(count);
    button.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      openTopBarPopup();
    });
    anchor.before(button);
    topBarMount = { button, count };
  }
  const total = activeEntries().length;
  topBarMount.button.hidden = total === 0;
  topBarMount.count.textContent = String(total);
  if (total === 0) closeTopBarPopup();
}

// ---------------------------------------------------------------------------
// Card UI
// ---------------------------------------------------------------------------

function trimNodeBottom(node) {
  const inherited = node.computeSize;
  if (typeof inherited !== "function") return;
  node.computeSize = function (out) {
    const size = inherited.call(this, out);
    if (size && !this.flags?.collapsed) {
      size[1] = Math.max(PANEL_HEIGHT, size[1] - BOTTOM_TRIM);
    }
    return size;
  };
}

function startRecording(state) {
  if (recordingState && recordingState !== state) stopRecording(recordingState);
  recordingState = state;
  state.keyBtn.classList.remove("empty", "duplicate");
  state.keyBtn.classList.add("recording");
  state.keyBtn.textContent = "Press key\u2026";
}

function stopRecording(state) {
  if (recordingState === state) recordingState = null;
  state.keyBtn.classList.remove("recording");
  renderState(state);
}

function writeBookmark(state, patch) {
  const current = readBookmark(state.node);
  const next = normalizeBookmark({ ...current, ...patch });
  state.node.properties ??= {};
  state.node.properties[BOOKMARK_PROPERTY] = next;
  notifyAusbossChange();
  syncAll();
}

function renderState(state, dupes = null) {
  const { node } = state;
  const data = readBookmark(node);
  const isRec = recordingState === state;
  const formatted = formatShortcut(data.key);
  const sep = separateNumpad();
  const matchKey = canonicalMatchKey(data.key, { separateNumpad: sep });
  const isDupe = !isRec && Boolean(matchKey) && Boolean(dupes?.has(matchKey));

  if (!isRec) {
    state.keyBtn.classList.toggle("empty", !formatted);
    state.keyBtn.classList.toggle("duplicate", isDupe);
    state.keyBtn.textContent = formatted || "Set key";
    state.keyBtn.title = isDupe
      ? `Shortcut "${formatted}" is shared with another bookmark in this workflow (press repeatedly to cycle). Click to change.`
      : (formatted
        ? `Press ${formatted} to jump here. Click to change shortcut; Backspace clears.`
        : "Click, then press any key or combo to bind a shortcut.");
  }

  state.frameSwitch.set(data.frame);
  const group = containingGroup(node, node.graph);
  state.zoomRow.classList.toggle("dimmed", data.frame === "group");
  state.frameRow.title = data.frame === "group" && !group
    ? "Place this bookmark inside a Group to fit it (uses Zoom until inside a group)."
    : "Here jumps to this bookmark at Zoom; Group fits the whole group it sits inside.";

  if (Math.abs(state.zoomInput.get() - data.zoom) > 1e-4) {
    state.zoomInput.set(data.zoom);
  }
}

function syncAll() {
  lastSyncAt = Date.now();
  const entries = activeEntries();
  const dupes = duplicateKeys(entries, { separateNumpad: separateNumpad() });
  for (const state of liveStates) {
    if (!state.disposed) renderState(state, dupes);
  }
  ensureTopBarButton();
}

function scheduleSync() {
  if (syncTimer !== null) return;
  const wait = Math.max(0, RECHECK_MS - (Date.now() - lastSyncAt));
  syncTimer = setTimeout(() => {
    syncTimer = null;
    syncAll();
  }, wait);
}

function ensureRedrawHook() {
  const canvas = app?.canvas;
  if (!canvas || hookedCanvas === canvas) return;
  hookedCanvas = canvas;
  const el = canvas.canvas;
  el?.addEventListener("pointerdown", stopAnimation, { passive: true });
  chainCallback(canvas, "onDrawBackground", () => {
    scheduleSync();
  });
}

function buildPanel(node) {
  if (node.__ausbossWorkflowBookmark) return node.__ausbossWorkflowBookmark;
  ensureCss();

  const root = document.createElement("div");
  root.className = "ausboss-bm";
  const card = document.createElement("div");
  card.className = "ausboss-bm-card";

  // Row 1: Keycap + Jump button
  const keyRow = document.createElement("div");
  keyRow.className = "ausboss-bm-row";
  const keyLabel = document.createElement("span");
  keyLabel.className = "ausboss-bm-label";
  keyLabel.textContent = "Key";
  const keyBtn = document.createElement("button");
  keyBtn.type = "button";
  keyBtn.className = "ausboss-bm-key";
  const jumpBtn = document.createElement("button");
  jumpBtn.type = "button";
  jumpBtn.className = "ausboss-bm-icon";
  jumpBtn.title = "Jump to this bookmark";
  jumpBtn.setAttribute("aria-label", "Jump to this bookmark");
  jumpBtn.innerHTML = ICON_JUMP;
  keyRow.append(keyLabel, keyBtn, jumpBtn);

  // Row 2: Frame mode (Here | Group)
  const frameRow = document.createElement("div");
  frameRow.className = "ausboss-bm-row two";
  const frameLabel = document.createElement("span");
  frameLabel.className = "ausboss-bm-label";
  frameLabel.textContent = "Frame";

  // Row 3: Zoom scrub + Use current view zoom
  const zoomRow = document.createElement("div");
  zoomRow.className = "ausboss-bm-row";
  const zoomLabel = document.createElement("span");
  zoomLabel.className = "ausboss-bm-label";
  zoomLabel.textContent = "Zoom";
  const captureBtn = document.createElement("button");
  captureBtn.type = "button";
  captureBtn.className = "ausboss-bm-icon";
  captureBtn.title = "Use the canvas zoom you have now";
  captureBtn.setAttribute("aria-label", "Use current canvas zoom");
  captureBtn.innerHTML = ICON_CAPTURE;

  const state = {
    node,
    root,
    keyBtn,
    frameRow,
    zoomRow,
    frameSwitch: null,
    zoomInput: null,
    widget: null,
    disposed: false,
  };
  node.__ausbossWorkflowBookmark = state;

  state.frameSwitch = makeSlideSwitch({
    label: "Bookmark framing",
    value: readBookmark(node).frame,
    options: [
      { value: "here", label: "Here", title: "Place this bookmark in the top-left at Zoom" },
      { value: "group", label: "Group", title: "Fit the whole Group this bookmark sits inside" },
    ],
    onChange: (value) => writeBookmark(state, { frame: value }),
  });
  frameRow.append(frameLabel, state.frameSwitch.root);

  state.zoomInput = makeScrubInput({
    value: readBookmark(node).zoom,
    min: ZOOM_MIN,
    max: ZOOM_MAX,
    step: 0.05,
    fineStep: 0.01,
    decimals: 2,
    unit: "\u00d7",
    ariaLabel: "Bookmark zoom",
    tooltip: "Zoom level when jumping here. Drag to scrub, click to type; Shift = fine.",
    onChange: (value) => {
      const current = readBookmark(node);
      node.properties ??= {};
      node.properties[BOOKMARK_PROPERTY] = normalizeBookmark({ ...current, zoom: value });
    },
    onSettle: () => {
      notifyAusbossChange();
      syncAll();
    },
  });
  zoomRow.append(zoomLabel, state.zoomInput.root, captureBtn);

  card.append(keyRow, frameRow, zoomRow);
  root.append(card);

  keyBtn.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    if (recordingState === state) stopRecording(state);
    else startRecording(state);
  });

  jumpBtn.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    const entry = activeEntries().find((e) => e.node === node)
      ?? { node, graph: node.graph, subgraphPath: [] };
    jumpToEntry(entry, { allowToggleBack: false });
  });

  captureBtn.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    const scale = clampZoom(app?.canvas?.ds?.scale ?? ZOOM_DEFAULT);
    writeBookmark(state, { zoom: scale, frame: "here" });
    showToast({
      severity: "info",
      summary: "Workflow Bookmark",
      detail: `Zoom set to ${scale.toFixed(2)}\u00d7 from current view.`,
      life: 1800,
    });
  });

  // Keep clicks on controls out of node dragging; let empty card area drag.
  root.addEventListener("pointerdown", (event) => {
    if (event.target.closest("button,input")) event.stopPropagation();
  });
  root.addEventListener("dblclick", (event) => event.stopPropagation());

  const widget = node.addDOMWidget(WIDGET_NAME, WIDGET_NAME, root, {
    serialize: false,
    hideOnZoom: false,
    getMinHeight: () => PANEL_HEIGHT,
  });
  keepDomWidgetWidthAuto(widget);
  widget.serialize = false;
  widget.computeSize = (width) => [
    Math.max(MIN_WIDTH, Number(width || node.size?.[0] || DEFAULT_WIDTH)),
    PANEL_HEIGHT,
  ];
  pinVuePanelHeight(widget);
  widget.options.minNodeSize = [MIN_WIDTH, PANEL_HEIGHT];
  holdNodeMinWidth(widget, MIN_WIDTH);
  trimNodeBottom(node);
  state.widget = widget;

  ensureRedrawHook();
  renderState(state);
  return state;
}

function dispose(node) {
  const state = node.__ausbossWorkflowBookmark;
  if (!state) return;
  if (recordingState === state) recordingState = null;
  state.disposed = true;
  liveStates.delete(state);
  scheduleSync();
}

// ---------------------------------------------------------------------------
// Extension registration
// ---------------------------------------------------------------------------

app.registerExtension({
  name: "AusBoss.WorkflowBookmark",
  settings: [
    {
      id: SETTING_ANIMATE,
      name: "Smooth glide to bookmarks",
      type: "boolean",
      defaultValue: true,
      category: ["\u{1f18e} AusBoss", "Bookmarks", "Smooth glide"],
      tooltip: "Glide smoothly to each bookmark instead of snapping instantly.",
    },
    {
      id: SETTING_TOGGLE_BACK,
      name: "Press the same key again to jump back",
      type: "boolean",
      defaultValue: true,
      category: ["\u{1f18e} AusBoss", "Bookmarks", "Press again to return"],
      tooltip: "When you are already at a bookmark, pressing its shortcut key again returns you to where you were before the jump.",
    },
    {
      id: SETTING_SEPARATE_NUMPAD,
      name: "Keep number pad keys separate",
      type: "boolean",
      defaultValue: false,
      category: ["\u{1f18e} AusBoss", "Bookmarks", "Separate number pad"],
      tooltip: "Off: pressing 1 or Numpad 1 both trigger shortcut 1. On: bind Numpad 1 separately from top-row 1.",
      onChange: () => syncAll(),
    },
    {
      id: SETTING_TOPBAR,
      name: "Show bookmark menu in top bar",
      type: "boolean",
      defaultValue: true,
      category: ["\u{1f18e} AusBoss", "Bookmarks", "Top bar menu"],
      tooltip: "Shows a compact bookmark jump button in the top bar whenever the current workflow has bookmarks.",
      onChange: () => ensureTopBarButton(),
    },
    {
      id: SETTING_CONTEXT_MENU,
      name: "Show Bookmarks on right-click menu",
      type: "boolean",
      defaultValue: true,
      category: ["\u{1f18e} AusBoss", "Bookmarks", "Right-click menu"],
      tooltip: "Lists the active workflow's bookmarks when you right-click the empty canvas.",
    },
    {
      id: SETTING_JUMP_PILL,
      name: "Show jump confirmation pill",
      type: "boolean",
      defaultValue: true,
      category: ["\u{1f18e} AusBoss", "Bookmarks", "Jump pill"],
      tooltip: "Shows a brief label at the bottom of the screen when you jump to a bookmark.",
    },
  ],
  commands: [
    {
      id: "AusBoss.Bookmarks.Back",
      label: "Workflow Bookmarks: Return to previous view",
      function: () => returnToPreviousView(),
    },
    {
      id: "AusBoss.Bookmarks.Next",
      label: "Workflow Bookmarks: Jump to next bookmark",
      function: () => stepBookmark(1),
    },
    {
      id: "AusBoss.Bookmarks.Prev",
      label: "Workflow Bookmarks: Jump to previous bookmark",
      function: () => stepBookmark(-1),
    },
    {
      id: "AusBoss.Bookmarks.Add",
      label: "Workflow Bookmarks: Add bookmark at current view",
      function: () => addBookmarkAtCurrentView(),
    },
  ],
  setup() {
    ensureRedrawHook();
    window.addEventListener("keydown", handleGlobalKeydown, true);
    window.addEventListener("blur", () => {
      if (recordingState) stopRecording(recordingState);
    });

    // Auto-increment colliding shortcut keys on paste/duplicate.
    onPaste(({ created }) => {
      const pasted = created.filter(isBookmarkNode);
      if (!pasted.length) return;
      const entries = activeEntries();
      const changes = reassignPastedShortcuts(pasted, entries, { separateNumpad: separateNumpad() });
      for (const { node, nextKey } of changes) {
        const cur = readBookmark(node);
        node.properties ??= {};
        node.properties[BOOKMARK_PROPERTY] = normalizeBookmark({ ...cur, key: nextKey });
      }
      if (changes.length) notifyAusbossChange();
      syncAll();
    });

    scheduleSync();
  },
  getCanvasMenuItems() {
    if (!settingBool(SETTING_CONTEXT_MENU, true)) return [];
    const entries = activeEntries();
    if (!entries.length) return [];
    const root = activeRoot();
    const options = entries.map((entry) => {
      const data = readBookmark(entry.node);
      const keyText = formatShortcut(data.key);
      const label = bookmarkLabel(entry.node, entry.graph, data);
      return {
        content: keyText ? `[${keyText}] ${label}` : label,
        callback: () => jumpToEntry(entry, { allowToggleBack: false }),
      };
    });
    if (root && returnByRoot.has(root)) {
      options.push(null, {
        content: "\u21a9 Return to previous view",
        callback: () => returnToPreviousView(),
      });
    }
    return [{ content: "Bookmarks \u{1f18e}", submenu: { options } }];
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData?.name !== NODE_CLASS) return;
    nodeType.prototype.isVirtualNode = true;

    chainCallback(nodeType.prototype, "onNodeCreated", function () {
      this.isVirtualNode = true;
      this.widgets_start_y = WIDGETS_TOP;
      this.properties ??= {};
      if (!this.properties[BOOKMARK_PROPERTY]) {
        const key = nextFreeShortcut(activeEntries(), this, { separateNumpad: separateNumpad() });
        this.properties[BOOKMARK_PROPERTY] = normalizeBookmark({ key, zoom: ZOOM_DEFAULT, frame: "here" });
      } else {
        this.properties[BOOKMARK_PROPERTY] = normalizeBookmark(this.properties[BOOKMARK_PROPERTY]);
      }
      buildPanel(this);
      this.setSize?.([Math.max(this.size?.[0] || 0, DEFAULT_WIDTH), PANEL_HEIGHT]);
    });

    chainCallback(nodeType.prototype, "onAdded", function () {
      const state = buildPanel(this);
      state.disposed = false;
      liveStates.add(state);
      queueMicrotask(() => syncAll());
    });

    chainCallback(nodeType.prototype, "onConfigure", function () {
      this.properties ??= {};
      this.properties[BOOKMARK_PROPERTY] = normalizeBookmark(this.properties[BOOKMARK_PROPERTY]);
      const state = buildPanel(this);
      state.disposed = false;
      liveStates.add(state);
      queueMicrotask(() => syncAll());
    });

    chainCallback(nodeType.prototype, "getExtraMenuOptions", function (_canvas, options) {
      const state = this.__ausbossWorkflowBookmark;
      if (!state || !Array.isArray(options)) return;
      const data = readBookmark(this);
      const items = [
        {
          content: "Jump to this bookmark",
          callback: () => {
            const entry = activeEntries().find((e) => e.node === this)
              ?? { node: this, graph: this.graph, subgraphPath: [] };
            jumpToEntry(entry, { allowToggleBack: false });
          },
        },
        {
          content: "Use current canvas zoom",
          callback: () => {
            const scale = clampZoom(app?.canvas?.ds?.scale ?? ZOOM_DEFAULT);
            writeBookmark(state, { zoom: scale, frame: "here" });
          },
        },
      ];
      if (data.key) {
        items.push({
          content: "Clear shortcut key",
          callback: () => writeBookmark(state, { key: "" }),
        });
      }
      items.push(null);
      options.unshift(...items);
    });

    // Fixed-height card: snap any accidental vertical corner drag back cleanly.
    chainCallback(nodeType.prototype, "onDrawForeground", function () {
      if (this.flags?.collapsed || !this.__ausbossWorkflowBookmark) return;
      const natural = this.computeSize?.()[1];
      if (natural && this.size[1] !== natural) {
        this.setSize?.([this.size[0], natural]);
        this.setDirtyCanvas?.(true, false);
      }
    });

    chainCallback(nodeType.prototype, "onRemoved", function () {
      dispose(this);
    });
  },
});
