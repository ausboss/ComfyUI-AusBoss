// Cast Canvas 🆎: the canvas on the node, for both Cast Canvas nodes.
//
// Draw a box for each person on the stage, then give each box its kind, its
// caption and its own LoRAs below the stage. Where two boxes cross, the
// overlap shows who keeps it and a click hands it to the other box. After a
// run the last picture made from this canvas sits behind the boxes, with the
// body outlines the node found.
//
// The panel drives the hidden `canvas` widget (JSON text), so saving,
// loading, ComfyUI's undo and the API format all go the usual way, in the
// classic look and in Nodes 2.0. The face keeps its own undo steps as well,
// for the keys while the canvas has the focus. The arithmetic lives in
// js/shared/cast_canvas_math.mjs; the backend reads the same form in
// nodes/_cast_layout.py.
//
// Keys while the canvas has the focus: arrows move the chosen box 16 px (Alt:
// 1 px), Delete removes it, Ctrl + D copies it, [ and ] send it back or bring
// it forward, Ctrl + Z / Ctrl + Y undo and redo, Esc lets go of it,
// Ctrl + Enter queues a run. Alt while dragging turns the grid off.

import { api } from "../../../scripts/api.js";
import { app } from "../../../scripts/app.js";
import { chainCallback, chainHandler, keepDomWidgetWidthAuto, notifyAusbossChange, showToast } from "../shared/index.mjs";
import { isAppShortcut, keepKeyInField } from "../shared/canvas_passthrough.mjs";
import { executionIdOf } from "../shared/graph_ids.mjs";
import { HANDLES, HANDLE_PX, copiedRect, drawnRect, fromPixels, inputLink, movedRect, nudgedRect, resizedRect, textOn, wholePixels, wiredNumber } from "../shared/layout_boxes.mjs";
import { CAPTION_TYPE, HINT_TYPE, compactAction, panelSwitch } from "../shared/panel_controls.mjs";
import { WIDGET_FRAME, fillNodeHeight } from "../shared/panel_layout.mjs";
import { isForeignRun } from "../shared/prompt_scope.mjs";
import { makeScrubInput } from "../shared/scrub_input.mjs";
import { CONTROL_HEIGHT, FONT_UI, RADIUS_CARD, RADIUS_CONTROL, RADIUS_XS, SELECT_CHEVRON, THEME as T } from "../shared/theme.mjs";
import { commitWidgetValue } from "../shared/widget_card_math.mjs";
import {
  GRID, KINDS, KIND_LABELS, STRENGTH_MAX, STRENGTH_MIN, STRENGTH_STEP,
  bigEnough, createHistory, downstreamIds, holdsGround, loraLabel, newId, nextColor, parseCanvas, pickerGroups,
  allOverlaps, record, redo, seal, serializeCanvas, setOwner, shapeMenu, shownOverlaps, sizeForMegapixels, sizeForPicture,
  sizeForShape, sizeMenu, snapBoxes, snapOptions, undo,
} from "../shared/cast_canvas_math.mjs";

// The model each node's LoRAs are made for, as the LoRA list route names it.
const NODES = {
  AUSBOSS_NODES_CastCanvasMoss: { family: "moss", model: "MOSS-Image" },
  AUSBOSS_NODES_CastCanvasKrea2: { family: "krea2", model: "Krea 2" },
};
const WIDGET_NAME = "ausboss_cast_canvas";
const GUIDE_PROPERTY = "ausboss_cast_guide";
const SHOW_PROPERTY = "ausboss_cast_backdrop";
const UPLOAD_FOLDER = "cast_canvas";
const CAPTION_INPUTS = 3;
const INPUT_SIDE = 1; // LiteGraph.INPUT

const MIN_WIDTH = 420;
const OPENING_WIDTH = 480;
const BAR_HEIGHT = CONTROL_HEIGHT;
const CHIPS_HEIGHT = 24;
const GAP = 6;
const STAGE_MIN = 150;
const STAGE_MARGIN = 6;
const STAGE_MAX = 900;
// Until the box editor is measured: its height with nothing chosen.
const EDITOR_GUESS = 56;
const MOVE_START = 3;
const DRAW_START = 5;
const ZOOM_SETTLE_MS = 160;

const live = new Set();
const clamp = (value, lo, hi) => Math.max(lo, Math.min(hi, value));

function el(tag, className = "", text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(className, text, title, onClick) {
  const node = el("button", className, text);
  node.type = "button";
  if (title) node.title = title;
  node.addEventListener("click", (event) => {
    event.stopPropagation();
    onClick(event);
  });
  return node;
}

function action(text, title, onClick) {
  const node = compactAction(text, title);
  node.addEventListener("click", (event) => {
    event.stopPropagation();
    onClick(event);
  });
  return node;
}

const findWidget = (node, name) => node?.widgets?.find((widget) => widget?.name === name) ?? null;
const rootGraph = () => app.rootGraph ?? app.graph;

function ensureCss() {
  if (document.getElementById("ausboss-cc-css")) return;
  const style = document.createElement("style");
  style.id = "ausboss-cc-css";
  style.textContent = `
.ausboss-cc{--cc-u:1;container:ausboss-cc/inline-size;box-sizing:border-box;width:100%;height:100%;display:flex;flex-direction:column;gap:${GAP}px;overflow:hidden;font:12px/1.3 ${FONT_UI};color:${T.inkSoft}}
.ausboss-cc *{box-sizing:border-box}
.ausboss-cc [hidden]{display:none!important}
.ausboss-cc-bar{flex:none;height:${BAR_HEIGHT}px;display:flex;align-items:center;gap:5px;min-width:0}
.ausboss-cc-select{flex:none;width:68px;height:22px;padding:0 18px 0 7px;border:1px solid transparent;border-radius:${RADIUS_XS}px;background:${T.fill} ${SELECT_CHEVRON} no-repeat right 6px center;color:${T.ink};font:600 11px ${FONT_UI};appearance:none;-webkit-appearance:none;cursor:pointer}
.ausboss-cc-select:hover:enabled{background-color:${T.fillHover}}
.ausboss-cc-select:disabled{opacity:.35;cursor:default}
.ausboss-cc-select:focus-visible{outline:2px solid ${T.brand};outline-offset:1px}
.ausboss-cc-size{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;${HINT_TYPE}font-variant-numeric:tabular-nums}
.ausboss-cc-size b{color:${T.label};font-weight:600}
@container ausboss-cc (max-width:440px){.ausboss-cc-bar.pic .ausboss-cc-size{visibility:hidden}}
.ausboss-cc-bar .ausboss-panel-switch{align-self:center;margin-left:0}
.ausboss-cc-icon{width:24px;padding:0;font-size:13px}
.ausboss-cc-stage{flex:1 1 auto;min-height:0;position:relative;overflow:hidden;border-radius:${RADIUS_CONTROL}px;background:${T.well};outline:none;touch-action:none}
.ausboss-cc-stage:focus-within{box-shadow:inset 0 0 0 2px ${T.brand}}
.ausboss-cc-keys{position:absolute;left:0;top:0;width:1px;height:1px;margin:0;padding:0;border:0;opacity:0;pointer-events:none}
.ausboss-cc-stage.drop{box-shadow:inset 0 0 0 2px ${T.brand}}
.ausboss-cc-frame{position:absolute;left:0;top:0;overflow:hidden;background:${T.fill};cursor:crosshair}
.ausboss-cc-grid{position:absolute;inset:0;pointer-events:none;opacity:.5}
.ausboss-cc-backdrop{position:absolute;inset:0;width:100%;height:100%;object-fit:fill;pointer-events:none;user-select:none;-webkit-user-drag:none}
.ausboss-cc-lines{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;overflow:visible;z-index:3}
.ausboss-cc-lines polygon{stroke-width:calc(2px*var(--cc-u));vector-effect:non-scaling-stroke;stroke-linejoin:round}
.ausboss-cc-box{position:absolute;container-type:size;box-shadow:inset 0 0 0 calc(1.5px*var(--cc-u)) var(--c);background:color-mix(in srgb,var(--c) 14%,transparent);cursor:move}
.ausboss-cc-box.lora{background:repeating-linear-gradient(135deg,color-mix(in srgb,var(--c) 30%,transparent) 0 calc(6px*var(--cc-u)),color-mix(in srgb,var(--c) 8%,transparent) calc(6px*var(--cc-u)) calc(12px*var(--cc-u)))}
.ausboss-cc-box.sel{z-index:2;box-shadow:inset 0 0 0 calc(2.5px*var(--cc-u)) var(--c),0 0 0 calc(1px*var(--cc-u)) rgba(0,0,0,.6)}
.ausboss-cc-box.off{opacity:.38;box-shadow:inset 0 0 0 calc(1.5px*var(--cc-u)) var(--c);background:transparent;border:calc(1px*var(--cc-u)) dashed var(--c)}
.ausboss-cc-frame.pic .ausboss-cc-box:not(.lora){background:color-mix(in srgb,var(--c) 6%,transparent)}
.ausboss-cc-frame.pic .ausboss-cc-box.lora{background:repeating-linear-gradient(135deg,color-mix(in srgb,var(--c) 16%,transparent) 0 calc(3px*var(--cc-u)),transparent calc(3px*var(--cc-u)) calc(14px*var(--cc-u)))}
.ausboss-cc-frame.pic .ausboss-cc-caption{display:none}
.ausboss-cc-tag{position:absolute;left:0;top:0;max-width:100%;height:calc(16px*var(--cc-u));padding:0 calc(5px*var(--cc-u));border-radius:0 0 calc(4px*var(--cc-u)) 0;background:var(--c);color:var(--t);font:600 calc(10px*var(--cc-u))/calc(16px*var(--cc-u)) ${FONT_UI};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;pointer-events:none}
.ausboss-cc-tag b{font-weight:800;margin-right:calc(4px*var(--cc-u))}
.ausboss-cc-loras{position:absolute;left:calc(3px*var(--cc-u));bottom:calc(3px*var(--cc-u));max-width:calc(100% - 6px*var(--cc-u));height:calc(16px*var(--cc-u));padding:0 calc(6px*var(--cc-u));border-radius:999px;background:rgba(0,0,0,.72);color:${T.ink};font:600 calc(10px*var(--cc-u))/calc(16px*var(--cc-u)) ${FONT_UI};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;pointer-events:none}
.ausboss-cc-caption{position:absolute;left:0;right:0;top:calc(18px*var(--cc-u));bottom:calc(20px*var(--cc-u));padding:0 calc(5px*var(--cc-u));overflow:hidden;color:${T.ink};font:calc(11px*var(--cc-u))/1.3 ${FONT_UI};text-shadow:0 1px 2px rgba(0,0,0,.9),0 0 2px rgba(0,0,0,.9);white-space:pre-line;word-break:break-word;pointer-events:none}
.ausboss-cc-px{position:absolute;right:calc(3px*var(--cc-u));bottom:calc(3px*var(--cc-u));height:calc(16px*var(--cc-u));padding:0 calc(5px*var(--cc-u));border-radius:calc(4px*var(--cc-u));background:rgba(0,0,0,.72);color:${T.ink};font:600 calc(10px*var(--cc-u))/calc(16px*var(--cc-u)) ${FONT_UI};font-variant-numeric:tabular-nums;white-space:nowrap;pointer-events:none;display:none}
.ausboss-cc-box.sel>.ausboss-cc-px{display:block}
@container (max-width:110px){.ausboss-cc-box>.ausboss-cc-caption,.ausboss-cc-box.sel>.ausboss-cc-px{display:none}}
@container (max-height:56px){.ausboss-cc-box>.ausboss-cc-caption{display:none}}
.ausboss-cc-handle{position:absolute;width:calc(${HANDLE_PX}px*var(--cc-u));height:calc(${HANDLE_PX}px*var(--cc-u));margin:calc(${-HANDLE_PX / 2}px*var(--cc-u)) 0 0 calc(${-HANDLE_PX / 2}px*var(--cc-u));display:none;z-index:6;touch-action:none}
.ausboss-cc-handle::after{content:"";position:absolute;inset:calc(3px*var(--cc-u));border-radius:calc(2px*var(--cc-u));background:${T.ink};box-shadow:0 0 0 calc(1px*var(--cc-u)) rgba(0,0,0,.8)}
.ausboss-cc-box.sel>.ausboss-cc-handle{display:block}
.ausboss-cc-handle[data-h="nw"]{left:0;top:0;cursor:nwse-resize}
.ausboss-cc-handle[data-h="n"]{left:50%;top:0;cursor:ns-resize}
.ausboss-cc-handle[data-h="ne"]{left:100%;top:0;cursor:nesw-resize}
.ausboss-cc-handle[data-h="e"]{left:100%;top:50%;cursor:ew-resize}
.ausboss-cc-handle[data-h="se"]{left:100%;top:100%;cursor:nwse-resize}
.ausboss-cc-handle[data-h="s"]{left:50%;top:100%;cursor:ns-resize}
.ausboss-cc-handle[data-h="sw"]{left:0;top:100%;cursor:nesw-resize}
.ausboss-cc-handle[data-h="w"]{left:0;top:50%;cursor:ew-resize}
.ausboss-cc-overlap{position:absolute;z-index:4;display:flex;align-items:center;justify-content:center;background:color-mix(in srgb,var(--c) 40%,transparent);box-shadow:inset 0 0 0 calc(1px*var(--cc-u)) var(--c);pointer-events:none}
.ausboss-cc-owner{flex:none;height:calc(18px*var(--cc-u));padding:0 calc(6px*var(--cc-u));border:none;border-radius:999px;background:var(--c);color:var(--t);font:700 calc(10px*var(--cc-u))/calc(18px*var(--cc-u)) ${FONT_UI};white-space:nowrap;overflow:hidden;cursor:pointer;pointer-events:auto;box-shadow:0 1px 3px rgba(0,0,0,.6)}
.ausboss-cc-owner:hover{filter:brightness(1.15)}
.ausboss-cc-ghost{position:absolute;z-index:7;border:calc(1.5px*var(--cc-u)) dashed ${T.brand};background:${T.brandSoft};pointer-events:none}
.ausboss-cc-empty{position:absolute;inset:0;display:grid;place-items:center;padding:14px;text-align:center;color:${T.faint};font:12px/1.4 ${FONT_UI};pointer-events:none}
.ausboss-cc-chips{flex:none;height:${CHIPS_HEIGHT}px;display:flex;align-items:center;gap:4px;min-width:0;overflow:hidden}
.ausboss-cc-chip{flex:0 1 auto;min-width:30px;height:22px;display:inline-flex;align-items:center;gap:5px;padding:0 8px;border:1px solid transparent;border-radius:999px;background:${T.fill};color:${T.label};font:600 11px/1 ${FONT_UI};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer}
.ausboss-cc-chip:hover{background:${T.fillHover};color:${T.inkHover}}
.ausboss-cc-chip.on{background:${T.brandSoft};color:${T.brandInk};border-color:${T.brand}}
.ausboss-cc-chip i{flex:none;width:9px;height:9px;border-radius:2px;background:var(--c)}
.ausboss-cc-chip.off i{opacity:.35}
.ausboss-cc-chip span{overflow:hidden;text-overflow:ellipsis}
.ausboss-cc-editor{flex:none;display:flex;flex-direction:column;gap:5px;padding:7px 8px;overflow:hidden;border-radius:${RADIUS_CARD}px;background:${T.card}}
.ausboss-cc-row{flex:none;min-height:${BAR_HEIGHT}px;display:flex;align-items:center;gap:5px;min-width:0}
.ausboss-cc-row>b{flex:none;${CAPTION_TYPE}white-space:nowrap}
.ausboss-cc-spacer{flex:1 1 auto;min-width:0}
.ausboss-cc-hint{${HINT_TYPE}font-size:11px;line-height:1.4;padding:2px 0}
.ausboss-cc-hint:empty{display:none}
.ausboss-cc-note{padding:4px 8px;border-radius:${RADIUS_XS}px;background:${T.warnSoft};color:${T.warnInk};font:11px/1.35 ${FONT_UI}}
.ausboss-cc-note:empty{display:none}
.ausboss-cc-seg{flex:1 1 auto;min-width:0;height:22px;display:grid;grid-auto-flow:column;grid-auto-columns:1fr;padding:2px;border-radius:${RADIUS_XS}px;background:${T.fill}}
.ausboss-cc-seg button{min-width:0;padding:0 4px;border:none;border-radius:3px;background:transparent;color:${T.label};font:600 11px/1 ${FONT_UI};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer}
.ausboss-cc-seg button:hover{color:${T.inkHover}}
.ausboss-cc-seg button.on{background:${T.brand};color:${T.onBrand}}
.ausboss-cc-words,.ausboss-cc-area{width:100%;min-width:0;margin:0;border:1px solid transparent;border-radius:${RADIUS_CONTROL}px;background:${T.fill};color:${T.ink};font:12px/1.4 ${FONT_UI}}
.ausboss-cc-words{height:${CONTROL_HEIGHT}px;padding:0 8px}
.ausboss-cc-area{display:block;height:58px;padding:5px 8px;resize:none;overflow:hidden}
.ausboss-cc-words:focus,.ausboss-cc-area:focus{outline:none;border-color:${T.brand}}
.ausboss-cc-words::placeholder,.ausboss-cc-area::placeholder{color:${T.faint}}
.ausboss-cc-lora{flex:none;height:${BAR_HEIGHT}px;display:flex;align-items:center;gap:5px;min-width:0}
.ausboss-cc-lora .ausboss-panel-switch{margin-left:0;align-self:center}
.ausboss-cc-lora .ausboss-scrub{flex:none;height:22px}
.ausboss-cc-name{flex:1 1 auto;min-width:0;height:22px;padding:0 8px;border:1px solid transparent;border-radius:${RADIUS_XS}px;background:${T.fill};color:${T.ink};font:600 11px/1 ${FONT_UI};text-align:left;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer}
.ausboss-cc-name:hover{background:${T.fillHover};color:${T.inkHover}}
.ausboss-cc-lora.off .ausboss-cc-name,.ausboss-cc-lora.off .ausboss-scrub{opacity:.45}
.ausboss-cc-add{align-self:flex-start}
.ausboss-cc-pop{position:fixed;z-index:100000;width:340px;max-width:calc(100vw - 12px);display:flex;flex-direction:column;gap:6px;padding:8px;border-radius:${RADIUS_CARD}px;background:${T.card};box-shadow:0 10px 30px rgba(0,0,0,.6);color:${T.inkSoft};font:12px ${FONT_UI}}
.ausboss-cc-pop input[type=text]{width:100%;height:${CONTROL_HEIGHT}px;padding:0 8px;border:1px solid transparent;border-radius:${RADIUS_CONTROL}px;background:${T.fill};color:${T.ink};font:12px ${FONT_UI}}
.ausboss-cc-pop input[type=text]:focus{outline:none;border-color:${T.brand}}
.ausboss-cc-pop label{display:flex;align-items:center;gap:6px;${HINT_TYPE}font-size:11px;cursor:pointer;user-select:none}
.ausboss-cc-pop input[type=checkbox]{accent-color:${T.brand};margin:0}
.ausboss-cc-list{max-height:320px;overflow:auto;display:flex;flex-direction:column;gap:1px;scrollbar-width:thin;scrollbar-color:${T.fillHover} transparent}
.ausboss-cc-folder{padding:6px 6px 2px;color:${T.faint};font:600 10px/1 ${FONT_UI};letter-spacing:.1em;text-transform:uppercase}
.ausboss-cc-item{padding:5px 8px;border-radius:${RADIUS_XS}px;color:${T.inkSoft};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer}
.ausboss-cc-item:hover{background:${T.fill};color:${T.inkHover}}
.ausboss-cc-item.hi{background:${T.brandSoft};color:${T.brandInk}}
.ausboss-cc-empty-list{padding:10px 8px;color:${T.faint};line-height:1.4}
`;
  document.head.append(style);
}

// ---------- sizes ----------

const sizeLinked = (state) => Boolean(inputLink(state.node, "width") || inputLink(state.node, "height"));

// The size the picture is made at: what width and height are wired to when
// the page can know it, the size the last run reported, or the node's own
// values. The backend rounds each side down to the 16 px grid.
function canvasSize(state) {
  const side = (name, at) => {
    const linked = Boolean(inputLink(state.node, name));
    const value = (linked ? wiredNumber(state.node, name) ?? state.runSize?.[at] : null) ?? findWidget(state.node, name)?.value;
    const number = Number(value);
    return Number.isFinite(number) && number >= GRID ? Math.floor(number / GRID) * GRID : 1024;
  };
  return { width: side("width", 0), height: side("height", 1) };
}

function refreshSize(state) {
  if (state.disposed) return;
  const size = canvasSize(state);
  const linked = sizeLinked(state);
  const key = `${size.width}x${size.height}|${linked}`;
  if (key === state.sizeKey) return;
  state.sizeKey = key;
  state.size = size;
  syncBar(state);
  fitFrame(state);
  paintAll(state);
}

// Width and height written from the menus or a guide picture, with the boxes
// put on the new grid. One undo step with the change that asked for it.
function setCanvasSize(state, width, height, { fit = true } = {}) {
  if (sizeLinked(state)) return;
  const widthWidget = findWidget(state.node, "width");
  const heightWidget = findWidget(state.node, "height");
  if (!widthWidget || !heightWidget) return;
  if (widthWidget.value === width && heightWidget.value === height) return;
  state.writingSize = true;
  commitWidgetValue(state.node, widthWidget, width, app.canvas);
  commitWidgetValue(state.node, heightWidget, height, app.canvas);
  state.writingSize = false;
  state.node.__ausbossCard?.refresh?.();
  state.cast.boxes = snapBoxes(state.cast.boxes, width, height);
  state.sizeKey = "";
  refreshSize(state);
  commit(state);
  if (fit) requestAnimationFrame(() => fitNodeToShape(state));
}

// The node grows or shrinks so the stage shows the picture's shape across
// its whole width: a tall picture makes a tall face.
function fitNodeToShape(state) {
  if (state.disposed || !state.stage.clientWidth) return;
  const { width, height } = state.size;
  const room = state.stage.clientWidth - STAGE_MARGIN * 2;
  const want = clamp(Math.round((room * height) / width), STAGE_MIN, STAGE_MAX);
  const have = state.stage.clientHeight - STAGE_MARGIN * 2;
  const change = want - have;
  if (Math.abs(change) < 4) return;
  const node = state.node;
  const floor = Number(node.computeSize?.()?.[1]) || 0;
  node.setSize?.([node.size[0], Math.max(floor, node.size[1] + change)]);
  node.setDirtyCanvas?.(true, true);
}

// ---------- the saved form and undo ----------

const snapshot = (state) => ({
  canvas: serializeCanvas(state.cast),
  width: findWidget(state.node, "width")?.value,
  height: findWidget(state.node, "height")?.value,
});

// Write the canvas to its widget. `key` folds a run of changes (typing in one
// caption, sliding one strength) into one undo step.
function commit(state, { key = null, settle = true } = {}) {
  const text = serializeCanvas(state.cast);
  state.canvasValue = text;
  const widget = findWidget(state.node, "canvas");
  if (widget && widget.value !== text) commitWidgetValue(state.node, widget, text, app.canvas);
  record(state.history, snapshot(state), key);
  syncUndo(state);
  state.node.graph?.setDirtyCanvas?.(true, true);
  if (settle) notifyAusbossChange();
}

// What the widget holds now, read again when it is not what this panel last
// wrote: a workflow opened, ComfyUI's undo, a paste.
function syncFromWidget(state, force = false) {
  if (state.disposed) return;
  const value = findWidget(state.node, "canvas")?.value;
  const text = typeof value === "string" ? value : "";
  if (!force && text === state.canvasValue) return;
  state.canvasValue = text;
  const id = selectedBox(state)?.id;
  state.cast = parseCanvas(text);
  if (typeof state.selected === "number") {
    const again = state.cast.boxes.findIndex((box) => box.id === id);
    state.selected = again >= 0 ? again : -1;
  }
  state.history.current = snapshot(state);
  state.history.key = null;
  renderAll(state);
}

// `left` is the step undo or redo moved away from: width and height are only
// written back when the two steps differ in them (a shape or size menu).
function applyStep(state, step, left) {
  if (!step) return;
  const id = selectedBox(state)?.id;
  const resized = left && (left.width !== step.width || left.height !== step.height);
  if (resized && !sizeLinked(state)) {
    state.writingSize = true;
    for (const name of ["width", "height"]) {
      const widget = findWidget(state.node, name);
      if (widget && step[name] !== undefined && widget.value !== step[name]) commitWidgetValue(state.node, widget, step[name], app.canvas);
    }
    state.writingSize = false;
    state.node.__ausbossCard?.refresh?.();
  }
  state.cast = parseCanvas(step.canvas);
  state.canvasValue = serializeCanvas(state.cast);
  const widget = findWidget(state.node, "canvas");
  if (widget && widget.value !== state.canvasValue) commitWidgetValue(state.node, widget, state.canvasValue, app.canvas);
  if (typeof state.selected === "number") {
    const again = state.cast.boxes.findIndex((box) => box.id === id);
    state.selected = again >= 0 ? again : -1;
  }
  state.sizeKey = "";
  refreshSize(state);
  renderAll(state);
  notifyAusbossChange();
}

function doUndo(state) {
  const left = state.history.current;
  applyStep(state, undo(state.history), left);
}

function doRedo(state) {
  const left = state.history.current;
  applyStep(state, redo(state.history), left);
}

function syncUndo(state) {
  if (!state.undoBtn) return;
  state.undoBtn.disabled = !state.history.past.length;
  state.redoBtn.disabled = !state.history.future.length;
}

// ---------- geometry on screen ----------

function fitFrame(state) {
  const { width, height } = state.size;
  const roomW = Math.max(20, state.stage.clientWidth - STAGE_MARGIN * 2);
  const roomH = Math.max(20, state.stage.clientHeight - STAGE_MARGIN * 2);
  const scale = Math.min(roomW / width, roomH / height);
  const w = Math.max(10, Math.floor(width * scale));
  const h = Math.max(10, Math.floor(height * scale));
  state.frameW = w;
  state.frameH = h;
  Object.assign(state.frame.style, {
    width: `${w}px`,
    height: `${h}px`,
    left: `${Math.round((state.stage.clientWidth - w) / 2)}px`,
    top: `${Math.round((state.stage.clientHeight - h) / 2)}px`,
  });
  // The 16 px grid as faint lines, where they are far enough apart to read.
  const cell = (GRID / width) * w * (state.zoom || 1);
  const step = cell >= 6 ? GRID : cell * 4 >= 6 ? GRID * 4 : 0;
  state.grid.hidden = !step || state.frame.classList.contains("pic");
  const sx = (step / width) * w;
  const sy = (step / height) * h;
  state.grid.style.backgroundImage = `linear-gradient(to right,${T.rule} 1px,transparent 1px),linear-gradient(to bottom,${T.rule} 1px,transparent 1px)`;
  state.grid.style.backgroundSize = `${sx}px ${sy}px`;
}

// Both looks draw the face at the graph's zoom through a CSS transform. The
// marks on the boxes are sized in --cc-u, one screen pixel in the face's own
// pixels, so they keep one size on the screen at any zoom.
function syncZoom(state) {
  if (state.disposed) return false;
  const width = state.root.offsetWidth;
  const zoom = width ? state.root.getBoundingClientRect().width / width : NaN;
  if (!Number.isFinite(zoom) || zoom <= 0 || Math.abs(zoom - state.zoom) < 0.001) return false;
  state.zoom = zoom;
  state.root.style.setProperty("--cc-u", String(1 / zoom));
  fitFrame(state);
  return true;
}

let zoomCanvas = null;
let zoomSeen = NaN;
let zoomFrame = 0;
let zoomTimer = null;
function watchZoom() {
  const canvas = app.canvas;
  if (!canvas || canvas === zoomCanvas) return;
  zoomCanvas = canvas;
  const all = () => { for (const state of live) syncZoom(state); };
  chainCallback(canvas, "onDrawForeground", () => {
    const scale = zoomCanvas?.ds?.scale;
    if (scale === zoomSeen) return;
    zoomSeen = scale;
    cancelAnimationFrame(zoomFrame);
    zoomFrame = requestAnimationFrame(all);
    clearTimeout(zoomTimer);
    zoomTimer = setTimeout(all, ZOOM_SETTLE_MS);
  });
}

// Picture pixels under the pointer, from the frame's place on the screen.
function pointerPixels(state, event) {
  const rect = state.frame.getBoundingClientRect();
  const { width, height } = state.size;
  return {
    x: ((event.clientX - rect.left) / Math.max(1, rect.width)) * width,
    y: ((event.clientY - rect.top) / Math.max(1, rect.height)) * height,
    inside: event.clientX >= rect.left && event.clientX <= rect.right && event.clientY >= rect.top && event.clientY <= rect.bottom,
    screen: rect.width / Math.max(1, width),
  };
}

// ---------- the stage ----------

const selectedBox = (state) => (typeof state.selected === "number" ? state.cast.boxes[state.selected] ?? null : null);

function placeEl(element, rect) {
  element.style.left = `${rect.x * 100}%`;
  element.style.top = `${rect.y * 100}%`;
  element.style.width = `${rect.w * 100}%`;
  element.style.height = `${rect.h * 100}%`;
}

function boxLorasText(box) {
  const names = box.loras.filter((item) => item.on !== false && item.name).map((item) => loraLabel(item.name));
  if (!names.length) return "";
  return names.length > 1 ? `${names[0]} +${names.length - 1}` : names[0];
}

function makeBoxEl(state, index) {
  const box = state.cast.boxes[index];
  const element = el("div", "ausboss-cc-box");
  element.dataset.i = String(index);
  element.style.setProperty("--c", box.color);
  element.style.setProperty("--t", textOn(box.color));
  const lorasText = boxLorasText(box);
  element.classList.toggle("lora", Boolean(lorasText));
  element.classList.toggle("off", box.on === false);
  element.classList.toggle("sel", index === state.selected);
  const tag = el("div", "ausboss-cc-tag");
  tag.append(el("b", "", String(index + 1)), KIND_LABELS[box.kind] + (box.on === false ? " · off" : ""));
  const words = box.kind === "text" && box.words ? `"${box.words}"${box.caption ? `\n${box.caption}` : ""}` : box.caption;
  element.append(tag, el("div", "ausboss-cc-caption", words));
  if (lorasText) {
    const chip = el("div", "ausboss-cc-loras", lorasText);
    element.append(chip);
  }
  element.append(el("div", "ausboss-cc-px"));
  for (const handle of HANDLES) {
    const grip = el("div", "ausboss-cc-handle");
    grip.dataset.h = handle;
    element.append(grip);
  }
  placeEl(element, box);
  sizeLabel(state, element, box);
  return element;
}

function sizeLabel(state, element, box) {
  const label = element.querySelector(".ausboss-cc-px");
  if (!label) return;
  const rect = wholePixels(box, state.size.width, state.size.height);
  label.textContent = `${rect.x1 - rect.x0} × ${rect.y1 - rect.y0}`;
}

function renderBoxes(state) {
  for (const element of state.boxEls) element.remove();
  state.boxEls = state.cast.boxes.map((_, index) => makeBoxEl(state, index));
  state.frame.append(...state.boxEls);
  state.empty.hidden = state.cast.boxes.length > 0;
}

// Where two boxes cross and it matters, the overlap in its owner's colour with
// a button that hands it to the other box.
function renderOverlaps(state) {
  state.overlapLayer.replaceChildren();
  const boxes = state.cast.boxes;
  for (const { i, j, rect, owner } of shownOverlaps(boxes, state.cast.overlaps)) {
    const other = owner === i ? j : i;
    const mark = el("div", "ausboss-cc-overlap");
    mark.style.setProperty("--c", boxes[owner].color);
    mark.style.setProperty("--t", textOn(boxes[owner].color));
    placeEl(mark, rect);
    const flip = button("ausboss-cc-owner", `${owner + 1} blocks ${other + 1}`,
      `Box ${owner + 1} keeps this overlap: box ${other + 1}'s caption and LoRAs stay out of it. Click to give it to box ${other + 1}.`,
      () => {
        state.cast.overlaps = setOwner(state.cast.overlaps, boxes[i].id, boxes[j].id, boxes[other].id);
        commit(state);
        renderAll(state);
      });
    flip.addEventListener("pointerdown", (event) => event.stopPropagation());
    mark.append(flip);
    state.overlapLayer.append(mark);
  }
}

// The picture behind the boxes: a guide picture someone loaded, else the last
// picture made from this canvas.
function backdrop(state) {
  const guide = state.node.properties?.[GUIDE_PROPERTY];
  if (guide?.filename) return { kind: "guide", url: viewUrl(guide) };
  if (state.render?.url) return { kind: "render", url: state.render.url };
  return null;
}

const backdropShown = (state) => state.node.properties?.[SHOW_PROPERTY] !== false;

const viewUrl = (file) => api.apiURL(`/view?${new URLSearchParams({
  filename: file.filename, subfolder: file.subfolder ?? "", type: file.type ?? "output",
})}`);

function renderBackdrop(state) {
  const picture = backdrop(state);
  const show = Boolean(picture) && backdropShown(state);
  state.frame.classList.toggle("pic", show);
  state.backdropEl.hidden = !show;
  if (show && state.backdropEl.dataset.src !== picture.url) {
    state.backdropEl.dataset.src = picture.url;
    state.backdropEl.src = picture.url;
  }
  state.showSwitch.hidden = !picture;
  // A narrow face hides the size readout to make room for the switch; the
  // card above shows the size too.
  state.bar.classList.toggle("pic", Boolean(picture));
  if (picture) {
    state.showSwitch.firstChild.textContent = picture.kind === "guide" ? "Guide" : "Last render";
    state.showSwitch.title = picture.kind === "guide"
      ? "Show the guide picture behind the boxes. It is only for drawing: the render never sees it. The next finished render takes its place."
      : "Show the last picture made from this canvas behind the boxes, with the body outlines the run found.";
    state.showSwitch.setAttribute("aria-checked", String(show));
  }
  fitFrame(state);
  renderOutlines(state);
}

// Each body the run found, in its box's colour, over the last render.
function renderOutlines(state) {
  const svg = state.lines;
  svg.replaceChildren();
  const picture = backdrop(state);
  if (picture?.kind !== "render" || !backdropShown(state)) return;
  const outlines = state.liveOutlines ?? state.render?.outlines ?? {};
  const ns = "http://www.w3.org/2000/svg";
  for (const box of state.cast.boxes) {
    const points = outlines[box.id];
    if (!Array.isArray(points) || points.length < 3) continue;
    const shape = document.createElementNS(ns, "polygon");
    shape.setAttribute("points", points.map(([x, y]) => `${Number(x)},${Number(y)}`).join(" "));
    shape.setAttribute("fill", box.color);
    shape.setAttribute("fill-opacity", "0.14");
    shape.setAttribute("stroke", box.color);
    svg.append(shape);
  }
}

function paintAll(state) {
  state.cast.boxes.forEach((box, index) => {
    const element = state.boxEls[index];
    if (!element) return;
    placeEl(element, box);
    sizeLabel(state, element, box);
  });
}

function renderAll(state) {
  if (state.disposed) return;
  renderBoxes(state);
  renderOverlaps(state);
  renderOutlines(state);
  renderChips(state);
  renderEditor(state);
  syncUndo(state);
}

function select(state, index, { focus = true } = {}) {
  if (state.selected === index) return;
  state.selected = index;
  state.kindNote = "";
  state.boxEls.forEach((element, i) => element.classList.toggle("sel", i === index));
  renderChips(state);
  renderEditor(state);
  if (focus) state.keys.focus({ preventScroll: true });
}

// ---------- changing the list ----------

function addBox(state, rect) {
  const { width, height } = state.size;
  const taken = new Set(state.cast.boxes.map((box) => box.id));
  const box = {
    id: newId(taken), kind: "person", caption: "", words: "",
    ...fromPixels(rect, width, height), color: nextColor(state.cast.boxes), on: true, loras: [],
  };
  state.cast.boxes.push(box);
  state.selected = state.cast.boxes.length - 1;
  state.kindNote = "";
  commit(state);
  renderAll(state);
}

function removeBox(state, index) {
  if (index < 0 || index >= state.cast.boxes.length) return;
  state.cast.boxes.splice(index, 1);
  state.selected = state.cast.boxes.length ? Math.min(index, state.cast.boxes.length - 1) : -1;
  commit(state);
  renderAll(state);
}

function copyBox(state, index) {
  const box = state.cast.boxes[index];
  if (!box) return;
  const { width, height } = state.size;
  const rect = copiedRect(wholePixels(box, width, height), width, height, GRID * 2, GRID * 2);
  const taken = new Set(state.cast.boxes.map((item) => item.id));
  const copy = {
    ...box, ...fromPixels(rect, width, height), id: newId(taken), color: nextColor(state.cast.boxes),
    loras: box.loras.map((item) => ({ ...item })),
  };
  state.cast.boxes.push(copy);
  state.selected = state.cast.boxes.length - 1;
  commit(state);
  renderAll(state);
}

// Earlier in the list is further back. A box takes its colour with it.
function reorderBox(state, index, step) {
  const to = index + step;
  const boxes = state.cast.boxes;
  if (index < 0 || to < 0 || to >= boxes.length) return;
  const [box] = boxes.splice(index, 1);
  boxes.splice(to, 0, box);
  state.selected = to;
  commit(state);
  renderAll(state);
}

function setBoxField(state, index, field, value, { key = null, settle = true, repaint = true } = {}) {
  const box = state.cast.boxes[index];
  if (!box || box[field] === value) return;
  box[field] = value;
  commit(state, { key, settle });
  if (repaint) renderAll(state);
  else {
    const old = state.boxEls[index];
    if (old) {
      const next = makeBoxEl(state, index);
      old.replaceWith(next);
      state.boxEls[index] = next;
    }
  }
}

// What happens to a box's text when its kind changes, in one line.
function setKind(state, index, kind) {
  const box = state.cast.boxes[index];
  if (!box || box.kind === kind) return;
  // Words kept from a text box get their own note in the editor while the
  // box is something else (boxEditor).
  state.kindNote = kind === "text" && box.caption.trim()
    ? `Box ${index + 1}'s caption now says how its words look. Type the words themselves in the field above it.`
    : "";
  setBoxField(state, index, "kind", kind);
}

// ---------- gestures ----------

function watchDrag(state, { onMove, onEnd, onCancel }) {
  state.dragAbort?.abort();
  const abort = new AbortController();
  state.dragAbort = abort;
  const { signal } = abort;
  window.addEventListener("pointermove", (event) => {
    // A release the page never saw (outside the window): end the drag here.
    if (event.buttons === 0) { abort.abort(); onEnd(event); return; }
    onMove(event);
  }, { capture: true, signal });
  window.addEventListener("pointerup", (event) => { abort.abort(); onEnd(event); }, { capture: true, signal });
  window.addEventListener("pointercancel", () => { abort.abort(); onCancel(); }, { capture: true, signal });
  window.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopImmediatePropagation();
    abort.abort();
    onCancel();
  }, { capture: true, signal });
}

function beginBoxDrag(state, index, handle, event) {
  const { width, height } = state.size;
  const box = state.cast.boxes[index];
  const startBox = { ...box };
  const start = wholePixels(box, width, height);
  const origin = pointerPixels(state, event);
  let moved = false;
  const apply = (moveEvent) => {
    if (state.cast.boxes[index] !== box || !state.boxEls[index]) return;
    const point = pointerPixels(state, moveEvent);
    const dx = point.x - origin.x;
    const dy = point.y - origin.y;
    if (!moved && Math.hypot(dx, dy) * origin.screen < MOVE_START) return;
    moved = true;
    const grid = snapOptions(!moveEvent.altKey);
    const rect = handle ? resizedRect(start, handle, dx, dy, width, height, grid) : movedRect(start, dx, dy, width, height, grid);
    Object.assign(box, fromPixels(rect, width, height));
    placeEl(state.boxEls[index], box);
    sizeLabel(state, state.boxEls[index], box);
    renderOverlaps(state);
  };
  watchDrag(state, {
    onMove: apply,
    onEnd: () => {
      if (moved && state.cast.boxes[index] === box) {
        commit(state);
        renderAll(state);
      }
    },
    onCancel: () => {
      if (state.cast.boxes[index] === box) Object.assign(box, startBox);
      paintAll(state);
      renderOverlaps(state);
    },
  });
}

function beginDraw(state, event) {
  const { width, height } = state.size;
  const origin = pointerPixels(state, event);
  const ghost = el("div", "ausboss-cc-ghost");
  let rect = null;
  const apply = (moveEvent) => {
    const point = pointerPixels(state, moveEvent);
    if (!rect && Math.hypot(point.x - origin.x, point.y - origin.y) * origin.screen < DRAW_START) return;
    if (!ghost.isConnected) state.frame.append(ghost);
    rect = drawnRect(origin.x, origin.y, point.x, point.y, width, height, snapOptions(!moveEvent.altKey));
    placeEl(ghost, fromPixels(rect, width, height));
  };
  const finish = (keep) => {
    ghost.remove();
    if (keep && rect && bigEnough(rect)) {
      addBox(state, rect);
      // The new box's caption takes the typing straight away.
      state.editor.querySelector(".ausboss-cc-area")?.focus({ preventScroll: true });
    }
    else if (!rect) select(state, -1);
  };
  watchDrag(state, { onMove: apply, onEnd: () => finish(true), onCancel: () => finish(false) });
}

function onStagePointerDown(state, event) {
  if (event.button !== 0 || state.disposed) return;
  if (event.target.closest?.(".ausboss-cc-owner")) return;
  closePop();
  // The canvas takes this press: no node drag, no graph pan.
  event.preventDefault();
  event.stopPropagation();
  state.keys.focus({ preventScroll: true });
  refreshSize(state);
  const boxEl = event.target.closest?.(".ausboss-cc-box");
  const index = boxEl ? Number(boxEl.dataset.i) : -1;
  const handle = event.target.closest?.(".ausboss-cc-handle");
  if (handle && index >= 0 && !event.shiftKey) {
    select(state, index);
    beginBoxDrag(state, index, handle.dataset.h, event);
  } else if (index >= 0 && !event.shiftKey) {
    select(state, index);
    beginBoxDrag(state, index, null, event);
  } else if (pointerPixels(state, event).inside) {
    beginDraw(state, event);
  } else {
    select(state, -1);
  }
}

function onStageKey(state, event) {
  if (event.target !== state.keys) return;
  const index = typeof state.selected === "number" ? state.selected : -1;
  const key = event.key;
  const lower = key.toLowerCase();
  const mod = event.ctrlKey || event.metaKey;
  const handled = () => {
    event.preventDefault();
    event.stopPropagation();
  };
  if (mod && lower === "z" && !event.shiftKey) { handled(); doUndo(state); return; }
  if (mod && (lower === "y" || (lower === "z" && event.shiftKey))) { handled(); doRedo(state); return; }
  // Ctrl + Enter goes on to ComfyUI, which queues the run.
  if (mod && key === "Enter") return;
  if (mod && lower === "d") { handled(); if (index >= 0) copyBox(state, index); return; }
  if (key === "Delete" || key === "Backspace") { handled(); if (index >= 0) removeBox(state, index); return; }
  if (key === "Escape") { handled(); select(state, -1); return; }
  if (key === "[" || key === "]") { handled(); if (index >= 0) reorderBox(state, index, key === "[" ? -1 : 1); return; }
  if (key.startsWith("Arrow") && !mod) {
    handled();
    const box = state.cast.boxes[index];
    if (!box) return;
    const step = event.altKey ? 1 : GRID;
    const [dx, dy] = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[key] ?? [0, 0];
    const { width, height } = state.size;
    Object.assign(box, fromPixels(nudgedRect(wholePixels(box, width, height), dx, dy, width, height), width, height));
    commit(state, { key: `nudge:${box.id}` });
    paintAll(state);
    renderOverlaps(state);
    return;
  }
  // Every other key stays here too, so ComfyUI's one-key shortcuts do not
  // fire while the canvas has the focus. Its Ctrl shortcuts (save) go on.
  if (!isAppShortcut(event)) event.stopPropagation();
}

// ---------- the chips under the stage ----------

function renderChips(state) {
  const chips = [];
  const scene = button(`ausboss-cc-chip${state.selected === "scene" ? " on" : ""}`, "",
    "LoRAs for the whole picture, and where they act.", () => select(state, state.selected === "scene" ? -1 : "scene"));
  const count = state.cast.scene_loras.length;
  scene.append(el("span", "", count ? `Scene LoRAs · ${count}` : "Scene LoRAs"));
  chips.push(scene);
  state.cast.boxes.forEach((box, index) => {
    const chip = button(`ausboss-cc-chip${index === state.selected ? " on" : ""}${box.on === false ? " off" : ""}`, "",
      `Box ${index + 1}: ${KIND_LABELS[box.kind]}${box.on === false ? ", off" : ""}. Click to set it up.`, () => select(state, index));
    chip.style.setProperty("--c", box.color);
    chip.append(el("i"), el("span", "", `${index + 1} ${KIND_LABELS[box.kind]}`));
    chips.push(chip);
  });
  state.chips.replaceChildren(...chips);
}

// ---------- the editor under the chips ----------

function loraRows(state, list, { owner }) {
  const rows = [];
  list.forEach((item, index) => {
    const row = el("div", `ausboss-cc-lora${item.on === false ? " off" : ""}`);
    const toggle = panelSwitch("", item.on === false ? "This LoRA is off. Click to turn it on." : "This LoRA is on. Click to turn it off.");
    toggle.setAttribute("aria-checked", String(item.on !== false));
    toggle.addEventListener("click", (event) => {
      event.stopPropagation();
      item.on = item.on === false;
      commit(state);
      renderAll(state);
    });
    const name = button("ausboss-cc-name", loraLabel(item.name) || "Pick a LoRA", `${item.name}\nClick to pick another LoRA.`,
      () => openPicker(state, name, (picked) => {
        item.name = picked;
        commit(state);
        renderAll(state);
      }));
    const strength = makeScrubInput({
      value: item.strength, min: STRENGTH_MIN, max: STRENGTH_MAX, step: STRENGTH_STEP, fineStep: 0.01, decimals: 2,
      width: 64, title: "How strongly this LoRA acts. Below 0 turns a slider LoRA the other way; 0 keeps it listed but off.",
      onChange: (value) => {
        item.strength = value;
        commit(state, { key: `strength:${owner}:${index}`, settle: false });
        renderBoxes(state);
        renderOverlaps(state);
      },
      onSettle: () => { seal(state.history); notifyAusbossChange(); },
    });
    const remove = action("×", "Remove this LoRA", () => {
      list.splice(index, 1);
      commit(state);
      renderAll(state);
    });
    remove.classList.add("ausboss-cc-icon");
    row.append(toggle, name, strength.root, remove);
    rows.push(row);
  });
  const add = action(list.length ? "Add another LoRA" : "Add LoRA", "Pick a LoRA from your loras folder.", () => {
    openPicker(state, add, (picked) => {
      list.push({ name: picked, strength: 1, on: true });
      commit(state);
      renderAll(state);
    });
  });
  add.classList.add("ausboss-cc-add");
  rows.push(add);
  return rows;
}

function segment(options, value, onPick) {
  const seg = el("div", "ausboss-cc-seg");
  for (const [key, label, title] of options) {
    seg.append(button(key === value ? "on" : "", label, title, () => { if (key !== value) onPick(key); }));
  }
  return seg;
}

const CAPTION_HINTS = {
  person: "Looks, clothes, pose, and the LoRA's trigger word",
  object: "What is in the box, e.g. a red bicycle",
  text: "How the words look, e.g. pink neon letters",
};

function textField(state, element, index, field, { multiline }) {
  const box = state.cast.boxes[index];
  element.value = box[field];
  element.spellcheck = false;
  element.addEventListener("input", () => setBoxField(state, index, field, element.value, { key: `${field}:${box.id}`, settle: false, repaint: false }));
  element.addEventListener("change", () => { seal(state.history); notifyAusbossChange(); renderChips(state); });
  element.addEventListener("blur", () => seal(state.history));
  element.addEventListener("keydown", (event) => {
    keepKeyInField(event, { weights: multiline });
    if (event.key === "Escape") element.blur();
  });
  element.addEventListener("pointerdown", (event) => event.stopPropagation());
}

function boxEditor(state, index) {
  const box = state.cast.boxes[index];
  const n = index + 1;
  const parts = [];

  const head = el("div", "ausboss-cc-row");
  head.append(el("b", "", `Box ${n} is`), segment(KINDS.map((kind) => [kind, KIND_LABELS[kind], {
    person: "A person: keeps the area of the box for itself.",
    object: "A thing: an animal, a prop, a place.",
    text: "Words written in the picture: a sign, a title.",
  }[kind]]), box.kind, (kind) => setKind(state, index, kind)));
  parts.push(head);

  const tools = el("div", "ausboss-cc-row");
  const back = action("Back", "Send it back one step ([)", () => reorderBox(state, index, -1));
  back.disabled = index === 0;
  const front = action("Front", "Bring it forward one step (])", () => reorderBox(state, index, 1));
  front.disabled = index === state.cast.boxes.length - 1;
  const onOff = action(box.on === false ? "Enable" : "Disable",
    box.on === false ? "Use this box in the render again." : "Leave this box out of the render. It keeps its number.",
    () => setBoxField(state, index, "on", box.on === false));
  const copy = action("Copy", "Copy this box (Ctrl + D)", () => copyBox(state, index));
  const remove = action("Delete", "Remove this box (Delete)", () => removeBox(state, index));
  tools.append(back, front, onOff, el("span", "ausboss-cc-spacer"), copy, remove);
  parts.push(tools);

  const kept = box.kind !== "text" && box.words.trim()
    ? `Box ${n} keeps its words "${box.words.trim()}" but does not write them while it is a ${KIND_LABELS[box.kind].toLowerCase()}.`
    : "";
  const note = el("div", "ausboss-cc-note", state.kindNote || kept);
  parts.push(note);

  if (box.kind === "text") {
    const words = el("input", "ausboss-cc-words");
    words.type = "text";
    words.placeholder = "The exact words, e.g. OPEN 24 HOURS";
    words.title = "The words written in the picture, exactly as typed.";
    textField(state, words, index, "words", { multiline: false });
    parts.push(words);
  }
  const caption = el("textarea", "ausboss-cc-area");
  caption.placeholder = CAPTION_HINTS[box.kind];
  caption.title = "What the model is told about this box.";
  textField(state, caption, index, "caption", { multiline: true });
  parts.push(caption);
  if (n <= CAPTION_INPUTS && inputLink(state.node, `caption_${n}`)) {
    parts.push(el("div", "ausboss-cc-hint", `caption_${n} is wired: its text replaces this caption when it is not empty.`));
  }

  for (const { i, j, owner } of allOverlaps(state.cast.boxes, state.cast.overlaps)) {
    if (i !== index && j !== index) continue;
    const other = i === index ? j : i;
    const row = el("div", "ausboss-cc-row");
    const label = el("b", "", `Overlap with box ${other + 1}`);
    label.title = "Which box keeps the area where the two cross. The other box's caption and LoRAs stay out of it.";
    row.append(label, segment([
      ["this", "This box", `Box ${n} keeps the overlap.`],
      ["other", `Box ${other + 1}`, `Box ${other + 1} keeps the overlap.`],
    ], owner === index ? "this" : "other", (pick) => {
      const boxes = state.cast.boxes;
      state.cast.overlaps = setOwner(state.cast.overlaps, boxes[index].id, boxes[other].id, pick === "this" ? boxes[index].id : boxes[other].id);
      commit(state);
      renderAll(state);
    }));
    parts.push(row);
  }

  parts.push(...loraRows(state, box.loras, { owner: box.id }));
  return parts;
}

function sceneEditor(state) {
  const parts = [];
  const head = el("div", "ausboss-cc-row");
  head.append(el("b", "", "Scene LoRAs"), el("span", "ausboss-cc-hint", "LoRAs for the whole picture."));
  parts.push(head);
  parts.push(...loraRows(state, state.cast.scene_loras, { owner: "scene" }));
  if (state.cast.scene_loras.length) {
    const scope = el("div", "ausboss-cc-row");
    scope.append(el("b", "", "Apply"), segment([
      ["everywhere", "Everywhere", "The scene LoRAs act on the whole picture, boxes too."],
      ["outside", "Only outside the boxes", "The scene LoRAs leave the boxes alone, so each person keeps only their own LoRAs."],
    ], state.cast.scene_scope, (scope_) => {
      state.cast.scene_scope = scope_;
      commit(state);
      renderAll(state);
    }));
    parts.push(scope);
  }
  return parts;
}

function renderEditor(state) {
  const editor = state.editor;
  // A field being typed in keeps its place.
  if (editor.contains(document.activeElement) && document.activeElement.matches?.("textarea,input[type=text]")) {
    state.editorStale = true;
    return;
  }
  state.editorStale = false;
  let parts;
  if (state.selected === "scene") parts = sceneEditor(state);
  else if (selectedBox(state)) parts = boxEditor(state, state.selected);
  else {
    parts = [el("div", "ausboss-cc-hint", state.cast.boxes.length
      ? "Click a box or its chip to give it a caption and LoRAs. Drag on an empty spot to draw another; Shift + drag draws over a box."
      : "Each box is one person or thing. Draw one on the canvas, then set it up here.")];
  }
  editor.replaceChildren(...parts);
  syncEditorHeight(state);
}

// The editor is as tall as what it holds; the node grows or shrinks with it,
// so the stage keeps its size when a LoRA row comes or goes.
function syncEditorHeight(state) {
  const height = state.editor.offsetHeight;
  if (!height) return;
  const before = state.editorHeight;
  state.editorHeight = height;
  if (!before || before === height || !state.node.size) return;
  const node = state.node;
  const floor = Number(node.computeSize?.()?.[1]) || 0;
  node.setSize?.([node.size[0], Math.max(floor, node.size[1] + height - before)]);
  node.setDirtyCanvas?.(true, true);
}

const panelFloor = (state) => BAR_HEIGHT + GAP + STAGE_MIN + GAP + CHIPS_HEIGHT + GAP + (state.editorHeight || EDITOR_GUESS) + WIDGET_FRAME;

// ---------- the LoRA picker ----------

let popEl = null;
let popAbort = null;

function closePop() {
  popAbort?.abort();
  popEl?.remove();
  popEl = null;
  popAbort = null;
}

async function openPicker(state, anchor, onPick) {
  closePop();
  const pop = el("div", "ausboss-cc-pop");
  const search = el("input");
  search.type = "text";
  search.placeholder = "Search LoRAs";
  search.spellcheck = false;
  const othersLabel = el("label");
  const others = el("input");
  others.type = "checkbox";
  othersLabel.append(others, "Also show LoRAs made for other models");
  const list = el("div", "ausboss-cc-list");
  list.append(el("div", "ausboss-cc-empty-list", "Reading your LoRAs..."));
  pop.append(search, othersLabel, list);
  document.body.append(pop);
  const rect = anchor.getBoundingClientRect();
  const place = () => {
    const height = pop.offsetHeight;
    const left = clamp(rect.left, 6, Math.max(6, window.innerWidth - pop.offsetWidth - 6));
    const below = window.innerHeight - rect.bottom - 6;
    pop.style.left = `${left}px`;
    pop.style.top = `${below >= height || rect.top < height ? Math.min(rect.bottom + 4, window.innerHeight - height - 6) : rect.top - height - 4}px`;
  };
  place();
  popEl = pop;
  popAbort = new AbortController();
  const { signal } = popAbort;
  document.addEventListener("pointerdown", (event) => {
    if (!pop.contains(event.target)) closePop();
  }, { capture: true, signal });
  pop.addEventListener("pointerdown", (event) => event.stopPropagation());
  setTimeout(() => search.focus(), 0);

  const { family, model } = NODES[state.node.comfyClass ?? state.node.type] ?? NODES.AUSBOSS_NODES_CastCanvasMoss;
  let loras = null;
  let failure = "";
  let shown = [];
  let highlight = 0;
  const pick = (name) => {
    closePop();
    if (!state.disposed && name) onPick(name);
  };
  const draw = () => {
    list.replaceChildren();
    shown = [];
    if (failure) {
      list.append(el("div", "ausboss-cc-empty-list", `Could not read the LoRA list: ${failure}`));
      return;
    }
    if (!loras) return;
    const groups = pickerGroups(loras, { family, others: others.checked, query: search.value });
    for (const group of groups) {
      list.append(el("div", "ausboss-cc-folder", group.folder || "loras"));
      for (const name of group.names) {
        const item = el("div", "ausboss-cc-item", loraLabel(name));
        item.title = name;
        const at = shown.length;
        item.addEventListener("click", () => pick(name));
        item.addEventListener("pointermove", () => { if (highlight !== at) { highlight = at; mark(); } });
        shown.push({ name, item });
        list.append(item);
      }
    }
    if (!shown.length) {
      const query = search.value.trim();
      list.append(el("div", "ausboss-cc-empty-list", query
        ? `No LoRA matches "${query}".${others.checked ? "" : " Tick the box above to look through the LoRAs made for other models too."}`
        : others.checked ? "Your loras folder is empty." : `No LoRAs made for ${model} were found. Tick the box above to see the others.`));
    }
    highlight = clamp(highlight, 0, Math.max(0, shown.length - 1));
    mark();
    place();
  };
  const mark = () => {
    shown.forEach(({ item }, at) => item.classList.toggle("hi", at === highlight));
    shown[highlight]?.item.scrollIntoView({ block: "nearest" });
  };
  search.addEventListener("input", () => { highlight = 0; draw(); });
  others.addEventListener("change", () => { highlight = 0; draw(); search.focus(); });
  search.addEventListener("keydown", (event) => {
    keepKeyInField(event);
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (shown.length) highlight = (highlight + (event.key === "ArrowDown" ? 1 : -1) + shown.length) % shown.length;
      mark();
    } else if (event.key === "Enter") {
      event.preventDefault();
      pick(shown[highlight]?.name);
    } else if (event.key === "Escape") {
      event.preventDefault();
      closePop();
    }
  });
  pop.addEventListener("keydown", (event) => {
    if (event.key === "Escape") { event.stopPropagation(); closePop(); }
  });
  try {
    const response = await api.fetchApi("/ausboss/cast_canvas/loras", { cache: "no-store" });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data?.error || `the server answered ${response.status}`);
    loras = Array.isArray(data?.loras) ? data.loras : [];
  } catch (error) {
    failure = String(error?.message ?? error);
  }
  if (popEl === pop) draw();
}

// ---------- the guide picture ----------

async function uploadGuide(state, file) {
  if (!file || !String(file.type).startsWith("image/")) {
    showToast({ summary: "Cast Canvas", detail: "That is not a picture.", severity: "warn" });
    return;
  }
  try {
    const body = new FormData();
    body.append("image", file);
    body.append("subfolder", UPLOAD_FOLDER);
    body.append("type", "input");
    const response = await api.fetchApi("/upload/image", { method: "POST", body });
    if (!response.ok) throw new Error(`the server answered ${response.status}`);
    const saved = await response.json();
    setGuide(state, { filename: saved.name, subfolder: saved.subfolder ?? UPLOAD_FOLDER, type: saved.type ?? "input" });
  } catch (error) {
    showToast({ summary: "Cast Canvas", detail: `Could not load the picture: ${error?.message ?? error}`, severity: "error" });
  }
}

// A guide picture sits behind the boxes for drawing only. The canvas takes
// its shape at the same megapixels, unless width and height are wired.
function setGuide(state, guide) {
  state.node.properties ??= {};
  // The newest run known now: a run after it brings its picture back in
  // place of the guide when the workflow is opened again.
  guide = { ...guide, after: state.render?.prompt ?? null };
  state.node.properties[GUIDE_PROPERTY] = guide;
  state.node.properties[SHOW_PROPERTY] = true;
  state.liveOutlines = null;
  const picture = new Image();
  picture.onload = () => {
    if (state.disposed) return;
    const { width, height } = state.size;
    const [w, h] = sizeForPicture(picture.naturalWidth, picture.naturalHeight, width, height);
    setCanvasSize(state, w, h);
  };
  picture.src = viewUrl(guide);
  renderBackdrop(state);
  notifyAusbossChange();
}

// ---------- the top bar ----------

function fillSelect(select, menu) {
  select.replaceChildren(...menu.entries.map(({ value, label }) => {
    const option = el("option", "", label);
    option.value = value;
    return option;
  }));
  select.value = menu.value;
}

function syncBar(state) {
  const { width, height } = state.size;
  const linked = sizeLinked(state);
  fillSelect(state.shapeSel, shapeMenu(width, height));
  fillSelect(state.sizeSel, sizeMenu(width, height));
  state.shapeSel.disabled = linked;
  state.sizeSel.disabled = linked;
  state.sizeEl.replaceChildren(el("b", "", `${width} × ${height}`), linked ? " (linked)" : "");
  state.sizeEl.title = linked
    ? "Width and height come from what they are wired to."
    : "The picture's size in pixels. Pick a shape and a size on the left, or change them in the card above.";
}

function buildPanel(state) {
  const root = state.root;
  const bar = el("div", "ausboss-cc-bar");
  state.shapeSel = el("select", "ausboss-cc-select");
  state.shapeSel.title = "The picture's shape. The size in megapixels stays.";
  state.shapeSel.addEventListener("change", () => {
    const { width, height } = state.size;
    const [w, h] = sizeForShape(state.shapeSel.value, width, height);
    setCanvasSize(state, w, h);
  });
  state.sizeSel = el("select", "ausboss-cc-select");
  state.sizeSel.title = "How many pixels the picture has. The shape stays.";
  state.sizeSel.addEventListener("change", () => {
    const { width, height } = state.size;
    const [w, h] = sizeForMegapixels(Number(state.sizeSel.value), width, height);
    setCanvasSize(state, w, h);
  });
  for (const select of [state.shapeSel, state.sizeSel]) {
    select.addEventListener("pointerdown", (event) => event.stopPropagation());
    select.addEventListener("keydown", (event) => keepKeyInField(event));
  }
  state.sizeEl = el("span", "ausboss-cc-size");
  const file = el("input");
  file.type = "file";
  file.accept = "image/*";
  file.hidden = true;
  file.addEventListener("change", () => {
    if (file.files?.[0]) uploadGuide(state, file.files[0]);
    file.value = "";
  });
  const load = action("Load image", "Put a picture behind the boxes to draw on. It is only a guide: the render never sees it. You can also drop a picture on the canvas.", () => file.click());
  state.showSwitch = panelSwitch("Guide", "");
  state.showSwitch.addEventListener("click", (event) => {
    event.stopPropagation();
    state.node.properties ??= {};
    state.node.properties[SHOW_PROPERTY] = !backdropShown(state);
    renderBackdrop(state);
    notifyAusbossChange();
  });
  state.undoBtn = action("↶", "Undo (Ctrl + Z while the canvas has the focus)", () => doUndo(state));
  state.redoBtn = action("↷", "Redo (Ctrl + Y)", () => doRedo(state));
  state.undoBtn.classList.add("ausboss-cc-icon");
  state.redoBtn.classList.add("ausboss-cc-icon");
  bar.append(state.shapeSel, state.sizeSel, state.sizeEl, load, file, state.showSwitch, state.undoBtn, state.redoBtn);

  const stage = el("div", "ausboss-cc-stage");
  // The canvas's keys arrive through a hidden read-only field that holds the
  // focus. ComfyUI leaves a key in a field alone, so its own Ctrl + Z (which
  // would undo the whole graph a step) and its one-key shortcuts stay out of
  // the way while the canvas is being worked on.
  const keys = el("input", "ausboss-cc-keys");
  keys.type = "text";
  keys.readOnly = true;
  keys.tabIndex = 0;
  keys.setAttribute("inputmode", "none");
  keys.setAttribute("aria-label", "Cast canvas: arrows move the chosen box, Delete removes it, Ctrl + Z undoes");
  const frame = el("div", "ausboss-cc-frame");
  const backdropEl = el("img", "ausboss-cc-backdrop");
  backdropEl.alt = "";
  backdropEl.hidden = true;
  backdropEl.draggable = false;
  const grid = el("div", "ausboss-cc-grid");
  const lines = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  lines.setAttribute("class", "ausboss-cc-lines");
  lines.setAttribute("viewBox", "0 0 1 1");
  lines.setAttribute("preserveAspectRatio", "none");
  const overlapLayer = el("div");
  overlapLayer.style.cssText = "position:absolute;inset:0;z-index:4;pointer-events:none";
  frame.append(backdropEl, grid, lines, overlapLayer);
  const empty = el("div", "ausboss-cc-empty", "Drag on the canvas to draw a box for each person");
  stage.append(frame, empty, keys);
  stage.addEventListener("pointerdown", (event) => onStagePointerDown(state, event));
  stage.addEventListener("dblclick", (event) => {
    if (!event.target.closest?.(".ausboss-cc-box")) return;
    event.preventDefault();
    event.stopPropagation();
    state.editor.querySelector(".ausboss-cc-area")?.focus();
  });
  keys.addEventListener("keydown", (event) => onStageKey(state, event));
  // While the canvas has the focus its keys are its own; a press anywhere
  // else takes the focus away, so Delete goes back to the graph.
  keys.addEventListener("focus", () => {
    state.focusAbort?.abort();
    const abort = new AbortController();
    state.focusAbort = abort;
    window.addEventListener("pointerdown", (event) => {
      if (!root.contains(event.target)) keys.blur();
    }, { capture: true, signal: abort.signal });
  });
  keys.addEventListener("blur", () => state.focusAbort?.abort());

  const chips = el("div", "ausboss-cc-chips");
  const editor = el("div", "ausboss-cc-editor");
  // Clicks on the controls under the stage stay out of the node drag.
  for (const part of [bar, chips, editor]) {
    part.addEventListener("pointerdown", (event) => {
      if (event.target.closest("button,textarea,input,select,label,.ausboss-scrub")) event.stopPropagation();
    });
  }
  // A field that was typed in while the list changed under it catches up
  // when it lets go of the focus.
  editor.addEventListener("focusout", () => setTimeout(() => {
    if (state.editorStale && !editor.contains(document.activeElement)) renderEditor(state);
  }, 0));
  Object.assign(state, { bar, stage, keys, frame, backdropEl, grid, lines, overlapLayer, empty, chips, editor });
  root.append(bar, stage, chips, editor);

  state.resizeObserver = new ResizeObserver(() => {
    fitFrame(state);
    syncZoom(state);
    if (!state.editorHeight) syncEditorHeight(state);
  });
  state.resizeObserver.observe(stage);
  root.addEventListener("pointerenter", () => {
    refreshSize(state);
    syncZoom(state);
  });
}

// ---------- what a run brings back ----------

const namesWorkflow = (detail) => detail?.workflow !== null && detail?.workflow !== undefined && detail?.workflow !== "";

// Outlines from a run that names another workflow are not this canvas's. A
// run queued without workflow info (through the API) names none: its outlines
// are taken when they are keyed by this canvas's own boxes, which only a run
// of this canvas can be.
function onOutlines(detail) {
  if (!detail) return;
  const named = namesWorkflow(detail);
  if (named && detail.workflow !== rootGraph()?.id) return;
  const outlines = detail.outlines && typeof detail.outlines === "object" ? detail.outlines : {};
  for (const state of live) {
    if (state.disposed || executionIdOf(rootGraph(), state.node) !== String(detail.node)) continue;
    if (!named && !state.cast.boxes.some((box) => Object.hasOwn(outlines, box.id))) continue;
    if (backdrop(state)?.kind === "guide") continue;
    // Such a run's picture reaches this page only when the page queued it,
    // so its outlines wait for that picture instead of landing on an older one.
    if (!named) { state.pendingOutlines = outlines; continue; }
    state.liveOutlines = outlines;
    renderOutlines(state);
  }
}

// A picture from a node after this canvas: it becomes the picture behind the
// boxes, with the outlines this run found, and takes a guide picture's place.
function onExecuted(detail) {
  if (!detail || isForeignRun(detail.prompt_id)) return;
  const images = detail.output?.images;
  if (!Array.isArray(images) || !images.length) return;
  const id = String(detail.display_node ?? detail.node ?? "");
  for (const state of live) {
    if (state.disposed || !downstreamIds(rootGraph(), state.node).includes(id)) continue;
    const url = viewUrl(images[images.length - 1]);
    // A run served from ComfyUI's cache sends the same picture again and no
    // outlines: the ones already shown still belong to it.
    const outlines = state.liveOutlines ?? state.pendingOutlines ?? (url === state.render?.url ? state.render.outlines : {});
    state.pendingOutlines = null;
    state.render = { url, outlines, prompt: detail.prompt_id ?? null };
    if (state.node.properties?.[GUIDE_PROPERTY]) delete state.node.properties[GUIDE_PROPERTY];
    renderBackdrop(state);
  }
}

// A workflow opened: the newest picture made from each canvas in it.
// A guide picture stays, unless a run finished after it was loaded (one the
// page did not see, such as a run left going when the tab closed).
async function recallRender(state) {
  if (state.disposed) return;
  const workflow = rootGraph()?.id;
  if (!workflow) return;
  try {
    const response = await api.fetchApi(`/ausboss/cast_canvas/renders?${new URLSearchParams({ workflow })}`, { cache: "no-store" });
    if (!response.ok) return;
    const { renders } = await response.json();
    const after = downstreamIds(rootGraph(), state.node);
    const own = executionIdOf(rootGraph(), state.node);
    const list = renders ?? [];
    for (const render of list) {
      const found = [...after].reverse().find((id) => render.images?.[id]?.filename);
      if (!found) continue;
      if (state.disposed || state.render) return;
      const url = viewUrl(render.images[found]);
      // A run served from ComfyUI's cache made no outlines: they are on the
      // earlier run that made the same picture.
      const hasOutlines = (item) => Object.keys(item?.outlines?.[own] ?? {}).length > 0;
      const source = hasOutlines(render) ? render
        : list.find((item) => hasOutlines(item) && item.images?.[found] && viewUrl(item.images[found]) === url);
      state.render = { url, outlines: source?.outlines?.[own] ?? {}, prompt: render.prompt ?? null };
      const guide = state.node.properties?.[GUIDE_PROPERTY];
      // A guide saved before guides kept `after` has no word on it: it stays.
      if (guide && Object.hasOwn(guide, "after") && guide.after !== render.prompt) {
        delete state.node.properties[GUIDE_PROPERTY];
      }
      renderBackdrop(state);
      return;
    }
  } catch {
    // No picture to recall: the canvas stays plain.
  }
}

// ---------- the node ----------

function install(node) {
  if (node.__ausbossCastCanvas) return node.__ausbossCastCanvas;
  ensureCss();
  const root = el("div", "ausboss-cc");
  const state = {
    node, root, cast: parseCanvas(""), selected: -1, boxEls: [], canvasValue: null,
    size: { width: 1024, height: 1024 }, sizeKey: "", zoom: 1, render: null, liveOutlines: null,
    runSize: null, kindNote: "", editorHeight: 0, disposed: false,
  };
  state.history = createHistory({ canvas: "", width: 1024, height: 1024 });
  node.__ausbossCastCanvas = state;
  live.add(state);

  const widget = node.addDOMWidget(WIDGET_NAME, WIDGET_NAME, root, {
    serialize: false,
    hideOnZoom: false,
    getMinHeight: () => panelFloor(state),
  });
  widget.serialize = false;
  keepDomWidgetWidthAuto(widget);
  fillNodeHeight(widget, {
    minWidth: MIN_WIDTH,
    minHeight: () => panelFloor(state),
    minNodeSize: [MIN_WIDTH, BAR_HEIGHT + STAGE_MIN + CHIPS_HEIGHT + EDITOR_GUESS + WIDGET_FRAME],
    exactMinWidth: true,
  });
  state.widget = widget;

  buildPanel(state);
  syncFromWidget(state, true);
  state.history = createHistory(snapshot(state));
  refreshSize(state);
  renderBackdrop(state);
  watchZoom();

  // A size typed in the card is not a step of the face's own undo: the
  // current step takes it, so an undo later does not put the old size back.
  for (const name of ["width", "height"]) {
    const target = findWidget(node, name);
    if (!target) continue;
    chainCallback(target, "callback", () => {
      if (!state.writingSize) state.history.current = { ...state.history.current, [name]: target.value };
      queueMicrotask(() => refreshSize(state));
    });
  }
  const canvas = findWidget(node, "canvas");
  if (canvas) chainCallback(canvas, "callback", () => syncFromWidget(state));

  // A new node opens wide and tall enough for a square picture.
  chainCallback(node, "onAdded", () => {
    if (state.sized) return;
    state.sized = true;
    requestAnimationFrame(() => {
      if (state.disposed) return;
      if (node.size[0] < OPENING_WIDTH) node.setSize?.([OPENING_WIDTH, node.size[1]]);
      requestAnimationFrame(() => fitNodeToShape(state));
    });
  });
  return state;
}

app.registerExtension({
  name: "ausboss.cast_canvas",
  setup() {
    api.addEventListener("ausboss.cast_canvas.outlines", ({ detail }) => onOutlines(detail));
    api.addEventListener("executed", ({ detail }) => onExecuted(detail));
    api.addEventListener("execution_start", ({ detail }) => {
      if (isForeignRun(detail?.prompt_id)) return;
      for (const state of live) {
        state.liveOutlines = null;
        state.pendingOutlines = null;
      }
    });
  },
  afterConfigureGraph() {
    for (const state of live) if (!state.disposed) recallRender(state);
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (!NODES[nodeData?.name]) return;
    chainCallback(nodeType.prototype, "onNodeCreated", function () {
      install(this);
    });
    chainCallback(nodeType.prototype, "onConfigure", function (info) {
      const state = install(this);
      if (info?.size) state.sized = true;
      // The saved values and links are on the node once configure is done.
      queueMicrotask(() => {
        if (state.disposed) return;
        syncFromWidget(state, true);
        state.history = createHistory(snapshot(state));
        state.render = null;
        state.liveOutlines = null;
        state.sizeKey = "";
        refreshSize(state);
        renderAll(state);
        renderBackdrop(state);
      });
    });
    chainCallback(nodeType.prototype, "onConnectionsChange", function (side) {
      if (side !== undefined && side !== INPUT_SIDE) return;
      const state = this.__ausbossCastCanvas;
      if (!state) return;
      queueMicrotask(() => {
        state.sizeKey = "";
        refreshSize(state);
        renderEditor(state);
      });
    });
    chainCallback(nodeType.prototype, "onExecuted", function (output) {
      if (isForeignRun()) return;
      const size = output?.ausboss_cast_size;
      const state = this.__ausbossCastCanvas;
      if (!state || !Array.isArray(size)) return;
      state.runSize = size.length === 2 ? size : Array.isArray(size[0]) ? size[0] : null;
      state.sizeKey = "";
      refreshSize(state);
    });
    // A picture dropped on the canvas becomes the guide picture.
    chainHandler(nodeType.prototype, "onDragOver", function (event) {
      return Array.from(event?.dataTransfer?.items ?? []).some((item) => item.kind === "file" && String(item.type).startsWith("image/"));
    });
    chainHandler(nodeType.prototype, "onDragDrop", function (event) {
      const file = Array.from(event?.dataTransfer?.files ?? []).find((item) => String(item.type).startsWith("image/"));
      const state = this.__ausbossCastCanvas;
      if (!file || !state) return false;
      uploadGuide(state, file);
      return true;
    });
    // The classic look draws the node every frame it changes: a cheap look
    // at the size catches a change made upstream by any means.
    chainCallback(nodeType.prototype, "onDrawForeground", function () {
      const state = this.__ausbossCastCanvas;
      if (!state) return;
      refreshSize(state);
      syncFromWidget(state);
      if (state.editorStale && !state.editor.contains(document.activeElement)) renderEditor(state);
    });
    chainCallback(nodeType.prototype, "onRemoved", function () {
      const state = this.__ausbossCastCanvas;
      if (!state) return;
      state.disposed = true;
      state.dragAbort?.abort();
      state.focusAbort?.abort();
      state.resizeObserver?.disconnect();
      closePop();
      live.delete(state);
    });
  },
});
