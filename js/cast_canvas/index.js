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
import { HANDLES, HANDLE_PX, copiedRect, drawnRect, fromPixels, inputLink, movedRect, nudgedRect, resizedRect, textOn, wholePixels, wiredNumber, wiredSource } from "../shared/layout_boxes.mjs";
import { CAPTION_TYPE, HINT_TYPE, compactAction, panelSwitch } from "../shared/panel_controls.mjs";
import { WIDGET_FRAME, fillNodeHeight } from "../shared/panel_layout.mjs";
import { isForeignRun } from "../shared/prompt_scope.mjs";
import { makeScrubInput } from "../shared/scrub_input.mjs";
import { CONTROL_HEIGHT, FONT_UI, RADIUS_CARD, RADIUS_CONTROL, RADIUS_XS, SELECT_CHEVRON, THEME as T } from "../shared/theme.mjs";
import { commitWidgetValue } from "../shared/widget_card_math.mjs";
import {
  GRID, KINDS, KIND_LABELS, STRENGTH_MAX, STRENGTH_MIN, STRENGTH_STEP,
  addedBoxRect, bigEnough, createHistory, downstreamIds, loraChipText, loraLabel, newId, nextColor, parseCanvas, pickerGroups, starterBoxes,
  allOverlaps, record, redo, seal, serializeCanvas, setOwner, shapeMenu, shownOverlaps, sizeForMegapixels, sizeForPicture,
  sizeForShape, sizeMenu, snapBoxes, snapOptions, splitWords, undo,
} from "../shared/cast_canvas_math.mjs";

// The model each node's LoRAs are made for, as the LoRA list route names it.
const NODES = {
  AUSBOSS_NODES_CastCanvasMoss: { family: "moss", model: "MOSS-Image" },
  AUSBOSS_NODES_CastCanvasKrea2: { family: "krea2", model: "Krea 2" },
};
const nodeInfo = (state) => NODES[state.node.comfyClass ?? state.node.type] ?? NODES.AUSBOSS_NODES_CastCanvasMoss;
// Canvas type, medium, tags and colors are words only MOSS-Image was taught.
const readsLayout = (state) => nodeInfo(state).family === "moss";
const WIDGET_NAME = "ausboss_cast_canvas";
const GUIDE_PROPERTY = "ausboss_cast_guide";
const SHOW_PROPERTY = "ausboss_cast_backdrop";
const UPLOAD_FOLDER = "cast_canvas";
const CAPTION_INPUTS = 3;
const INPUT_SIDE = 1; // LiteGraph.INPUT

const MIN_WIDTH = 420;
const OPENING_WIDTH = 480;
const BAR_HEIGHT = CONTROL_HEIGHT;
const GAP = 6;
const STAGE_MIN = 150;
const STAGE_MARGIN = 6;
const STAGE_MAX = 900;
// Until the list under the stage is measured: its height with no boxes.
const LIST_GUESS = 90;
// A caption field is one line, and grows to two as it fills.
const CAPTION_ONE_LINE = 22;
const CAPTION_TWO_LINES = 38;
// How often each canvas looks again at its size (a wired size changes upstream).
const WIRED_SIZE_MS = 400;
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
.ausboss-cc-size.linked{flex:1 1 auto;font-size:11px;color:${T.label}}
.ausboss-cc-size.linked b{color:${T.ink}}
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
.ausboss-cc-box.sel{z-index:2;box-shadow:inset 0 0 0 calc(2.5px*var(--cc-u)) var(--c),0 0 0 calc(1px*var(--cc-u)) rgba(0,0,0,.6)}
.ausboss-cc-box.off{opacity:.38;box-shadow:inset 0 0 0 calc(1.5px*var(--cc-u)) var(--c);background:transparent;border:calc(1px*var(--cc-u)) dashed var(--c)}
.ausboss-cc-frame.pic .ausboss-cc-box{background:color-mix(in srgb,var(--c) 6%,transparent)}
.ausboss-cc-tag{position:absolute;left:0;top:0;max-width:100%;height:calc(16px*var(--cc-u));padding:0 calc(5px*var(--cc-u));border-radius:0 0 calc(4px*var(--cc-u)) 0;background:var(--c);color:var(--t);font:600 calc(10px*var(--cc-u))/calc(16px*var(--cc-u)) ${FONT_UI};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;pointer-events:none}
.ausboss-cc-box.moving>.ausboss-cc-tag{max-width:calc(100% - 70px*var(--cc-u))}
.ausboss-cc-tag b{font-weight:800;margin-right:calc(4px*var(--cc-u))}
.ausboss-cc-loras{position:absolute;left:calc(3px*var(--cc-u));bottom:calc(3px*var(--cc-u));max-width:calc(100% - 6px*var(--cc-u));height:calc(17px*var(--cc-u));padding:0 calc(7px*var(--cc-u));border-radius:999px;background:var(--c);color:var(--t);font:700 calc(10px*var(--cc-u))/calc(17px*var(--cc-u)) ${FONT_UI};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;pointer-events:none;box-shadow:0 1px 3px rgba(0,0,0,.5)}
.ausboss-cc-caption{position:absolute;left:0;right:0;top:calc(19px*var(--cc-u));bottom:calc(22px*var(--cc-u));padding:0 calc(5px*var(--cc-u));overflow:hidden;color:${T.ink};font:calc(11px*var(--cc-u))/1.3 ${FONT_UI};text-shadow:0 1px 2px rgba(0,0,0,.9),0 0 2px rgba(0,0,0,.9);white-space:pre-line;word-break:break-word;pointer-events:none}
.ausboss-cc-box:not(.chip)>.ausboss-cc-caption{bottom:calc(3px*var(--cc-u))}
.ausboss-cc-caption.empty{color:${T.faint};font-style:italic}
.ausboss-cc-frame.pic .ausboss-cc-caption{bottom:auto;max-height:calc(2.6em + 1px)}
.ausboss-cc-frame.pic .ausboss-cc-caption.empty{display:none}
.ausboss-cc-px{position:absolute;right:calc(3px*var(--cc-u));top:calc(3px*var(--cc-u));height:calc(16px*var(--cc-u));padding:0 calc(5px*var(--cc-u));border-radius:calc(4px*var(--cc-u));background:rgba(0,0,0,.72);color:${T.ink};font:600 calc(10px*var(--cc-u))/calc(16px*var(--cc-u)) ${FONT_UI};font-variant-numeric:tabular-nums;white-space:nowrap;pointer-events:none;display:none}
.ausboss-cc-box.moving>.ausboss-cc-px{display:block}
@container (max-width:110px){.ausboss-cc-box.moving>.ausboss-cc-px{display:none}.ausboss-cc-box.moving>.ausboss-cc-tag{max-width:100%}}
@container (max-width:60px){.ausboss-cc-box>.ausboss-cc-caption{display:none}}
@container (max-height:40px){.ausboss-cc-box>.ausboss-cc-caption{display:none}}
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
.ausboss-cc-rows{flex:none;display:flex;flex-direction:column;gap:4px;padding:6px 8px 7px;overflow:hidden;border-radius:${RADIUS_CARD}px;background:${T.card}}
.ausboss-cc-head{flex:none;height:24px;display:flex;align-items:center;gap:6px;min-width:0}
.ausboss-cc-head>b{flex:none;color:${T.faint};font:600 10px/1 ${FONT_UI};letter-spacing:.1em;text-transform:uppercase;white-space:nowrap}
.ausboss-cc-head>em{flex:0 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;${HINT_TYPE}font-style:normal}
.ausboss-cc-head>i{flex:1 1 8px;min-width:8px;height:1px;background:${T.rule}}
.ausboss-cc-head+.ausboss-cc-head{margin-top:3px}
.ausboss-cc-item{display:flex;flex-direction:column;gap:3px;margin:0 -4px;padding:3px 4px;border-radius:${RADIUS_CONTROL}px}
.ausboss-cc-item.sel{background:${T.brandSoft};box-shadow:inset 0 0 0 1px ${T.brand}}
.ausboss-cc-line{flex:none;display:flex;align-items:flex-start;gap:5px;min-width:0}
.ausboss-cc-line>*{flex:none}
.ausboss-cc-sub{padding-left:27px}
.ausboss-cc-num{width:22px;height:22px;padding:0;border:none;border-radius:${RADIUS_XS}px;background:var(--c);color:var(--t);font:800 11px/22px ${FONT_UI};text-align:center;cursor:pointer}
.ausboss-cc-num:focus-visible{outline:2px solid ${T.brand};outline-offset:1px}
.ausboss-cc-select.ausboss-cc-kind{width:74px}
.ausboss-cc-cap,.ausboss-cc-words{flex:1 1 auto;min-width:0;margin:0;border:1px solid transparent;border-radius:${RADIUS_XS}px;background:${T.fill};color:${T.ink};font:12px/16px ${FONT_UI}}
.ausboss-cc-cap{display:block;height:22px;padding:2px 7px;resize:none;overflow:hidden;scrollbar-width:thin;scrollbar-color:${T.fillHover} transparent}
.ausboss-cc-words{height:22px;padding:0 7px}
.ausboss-cc-listlab{width:52px}
.ausboss-cc-dots{height:22px;display:flex;align-items:center;gap:3px}
.ausboss-cc-dots:empty{display:none}
.ausboss-cc-dots span{width:12px;height:12px;border:1px solid ${T.rule};border-radius:3px}
.ausboss-cc-pick{position:relative;overflow:hidden}
.ausboss-cc-pick input{position:absolute;inset:0;width:100%;height:100%;margin:0;padding:0;border:none;opacity:0;cursor:pointer}
.ausboss-cc-cap:focus,.ausboss-cc-words:focus{outline:none;border-color:${T.brand}}
.ausboss-cc-cap::placeholder,.ausboss-cc-words::placeholder{color:${T.faint}}
.ausboss-cc-line .ausboss-panel-switch{height:22px;margin-left:0;align-self:flex-start}
.ausboss-cc-line .ausboss-scrub{height:22px}
.ausboss-cc-icon svg{display:block;margin:auto;pointer-events:none}
@container ausboss-cc (max-width:440px){.ausboss-cc-del{display:none!important}}
.ausboss-cc-item.off .ausboss-cc-kind,.ausboss-cc-item.off .ausboss-cc-cap,.ausboss-cc-item.off .ausboss-cc-sub{opacity:.45}
.ausboss-cc-lora.off .ausboss-cc-name,.ausboss-cc-lora.off .ausboss-scrub{opacity:.45}
.ausboss-cc-name{flex:1 1 auto!important;min-width:0;height:22px;padding:0 8px;border:1px solid transparent;border-radius:${RADIUS_XS}px;background:${T.fill};color:${T.ink};font:600 11px/1 ${FONT_UI};text-align:left;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer}
.ausboss-cc-name:hover{background:${T.fillHover};color:${T.inkHover}}
.ausboss-cc-lab{flex:0 1 auto!important;min-width:0;height:22px;${CAPTION_TYPE}line-height:22px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ausboss-cc-seg{flex:1 1 auto!important;min-width:0;height:22px;display:grid;grid-auto-flow:column;grid-auto-columns:1fr;padding:2px;border-radius:${RADIUS_XS}px;background:${T.fill}}
.ausboss-cc-seg button{min-width:0;padding:0 4px;border:none;border-radius:3px;background:transparent;color:${T.label};font:600 11px/1 ${FONT_UI};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer}
.ausboss-cc-seg button:hover{color:${T.inkHover}}
.ausboss-cc-seg button.on{background:${T.brand};color:${T.onBrand}}
.ausboss-cc-hint{flex:1 1 auto!important;min-width:0;${HINT_TYPE}font-size:11px;line-height:1.35;padding:1px 0}
.ausboss-cc-hint:empty{display:none}
.ausboss-cc-note{flex:1 1 auto!important;min-width:0;padding:3px 8px;border-radius:${RADIUS_XS}px;background:${T.warnSoft};color:${T.warnInk};font:11px/1.35 ${FONT_UI}}
.ausboss-cc-note:empty{display:none}
.ausboss-cc-menu{position:fixed;z-index:100000;min-width:200px;display:flex;flex-direction:column;gap:1px;padding:4px;border-radius:${RADIUS_CARD}px;background:${T.card};box-shadow:0 10px 30px rgba(0,0,0,.6);font:12px ${FONT_UI}}
.ausboss-cc-mi{display:flex;align-items:center;justify-content:space-between;gap:18px;padding:6px 8px;border:none;border-radius:${RADIUS_XS}px;background:transparent;color:${T.inkSoft};font:12px/1.2 ${FONT_UI};text-align:left;white-space:nowrap;cursor:pointer}
.ausboss-cc-mi:hover:enabled{background:${T.fill};color:${T.inkHover}}
.ausboss-cc-mi:disabled{opacity:.35;cursor:default}
.ausboss-cc-mi kbd{${HINT_TYPE}font-family:inherit}
.ausboss-cc-pop{position:fixed;z-index:100000;width:340px;max-width:calc(100vw - 12px);display:flex;flex-direction:column;gap:6px;padding:8px;border-radius:${RADIUS_CARD}px;background:${T.card};box-shadow:0 10px 30px rgba(0,0,0,.6);color:${T.inkSoft};font:12px ${FONT_UI}}
.ausboss-cc-pop input[type=text]{width:100%;height:${CONTROL_HEIGHT}px;padding:0 8px;border:1px solid transparent;border-radius:${RADIUS_CONTROL}px;background:${T.fill};color:${T.ink};font:12px ${FONT_UI}}
.ausboss-cc-pop input[type=text]:focus{outline:none;border-color:${T.brand}}
.ausboss-cc-pop label{display:flex;align-items:center;gap:6px;${HINT_TYPE}font-size:11px;cursor:pointer;user-select:none}
.ausboss-cc-pop input[type=checkbox]{accent-color:${T.brand};margin:0}
.ausboss-cc-list{max-height:320px;overflow:auto;display:flex;flex-direction:column;gap:1px;scrollbar-width:thin;scrollbar-color:${T.fillHover} transparent}
.ausboss-cc-folder{padding:6px 6px 2px;color:${T.faint};font:600 10px/1 ${FONT_UI};letter-spacing:.1em;text-transform:uppercase}
.ausboss-cc-pick{padding:5px 8px;border-radius:${RADIUS_XS}px;color:${T.inkSoft};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:pointer}
.ausboss-cc-pick:hover{background:${T.fill};color:${T.inkHover}}
.ausboss-cc-pick.hi{background:${T.brandSoft};color:${T.brandInk}}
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

// Where wired width and height come from, in words: the title of the node
// both are wired to ("Latent Size"), or null when they come from two nodes
// or a node the page cannot name.
function sizeSource(state) {
  const width = inputLink(state.node, "width") ? wiredSource(state.node, "width")?.node ?? null : null;
  const height = inputLink(state.node, "height") ? wiredSource(state.node, "height")?.node ?? null : null;
  const source = width ?? height;
  if (!source || (width && height && width !== height)) return null;
  return String(source.title || source.type || "").replace(/\s*\u{1F18E}\s*$/u, "").trim() || null;
}

// Is the size known on the page now, or only once the workflow runs?
const sizeKnown = (state) => ["width", "height"].every((name) => !inputLink(state.node, name) || wiredNumber(state.node, name) !== null);

function refreshSize(state) {
  if (state.disposed) return;
  const size = canvasSize(state);
  const linked = sizeLinked(state);
  const key = `${size.width}x${size.height}|${linked}|${linked ? `${sizeSource(state)}|${sizeKnown(state)}` : ""}`;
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
  state.fitRoom = `${state.stage.clientWidth}x${state.stage.clientHeight}`;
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

// The caption_N input that feeds box N's caption, when it is wired.
const wiredCaption = (state, index) => (index < CAPTION_INPUTS && inputLink(state.node, `caption_${index + 1}`) ? `caption_${index + 1}` : null);

// What a box says on the stage under its tag: a text box's words, then the
// caption; a grey line when there is nothing yet.
function stageWords(state, index) {
  const box = state.cast.boxes[index];
  const caption = box.caption.trim();
  if (box.kind === "text" && box.words.trim()) return { text: `"${box.words.trim()}"${caption ? `\n${caption}` : ""}`, empty: false };
  if (caption) return { text: caption, empty: false };
  const wire = wiredCaption(state, index);
  if (wire) return { text: `Caption from the ${wire} wire`, empty: true };
  return { text: box.kind === "text" ? "No words yet" : "No caption yet", empty: true };
}

function makeBoxEl(state, index) {
  const box = state.cast.boxes[index];
  const element = el("div", "ausboss-cc-box");
  element.dataset.i = String(index);
  element.style.setProperty("--c", box.color);
  element.style.setProperty("--t", textOn(box.color));
  element.classList.toggle("off", box.on === false);
  element.classList.toggle("sel", index === state.selected);
  const tag = el("div", "ausboss-cc-tag");
  tag.append(el("b", "", String(index + 1)), KIND_LABELS[box.kind] + (box.on === false ? " · off" : ""));
  const words = stageWords(state, index);
  element.append(tag, el("div", `ausboss-cc-caption${words.empty ? " empty" : ""}`, words.text));
  // Which LoRA makes this box who it is, in the box's own colour.
  const chipText = loraChipText(box.loras);
  if (chipText) {
    const chip = el("div", "ausboss-cc-loras", chipText);
    element.classList.add("chip");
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
  // shape and size menus still say it.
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
  renderList(state);
  syncUndo(state);
}

// The chosen box: lit on the stage and in the list, both ways.
function select(state, index, { focus = true } = {}) {
  if (state.selected !== index) {
    state.selected = index;
    state.boxEls.forEach((element, i) => element.classList.toggle("sel", i === index));
    markListRow(state);
    // A note about one box's kind change goes once another box is chosen.
    if (state.kindNote && state.kindNote.id !== selectedBox(state)?.id) {
      state.kindNote = null;
      renderList(state);
    }
  }
  if (focus) state.keys.focus({ preventScroll: true });
}

// ---------- changing the list ----------

function addBox(state, rect) {
  const { width, height } = state.size;
  const taken = new Set(state.cast.boxes.map((box) => box.id));
  const box = {
    id: newId(taken), kind: "person", caption: "", words: "",
    ...fromPixels(rect, width, height), color: nextColor(state.cast.boxes), on: true, loras: [], tags: [], palette: [],
  };
  state.cast.boxes.push(box);
  state.selected = state.cast.boxes.length - 1;
  state.kindNote = null;
  commit(state);
  renderAll(state);
}

// "Add a box": a person in a free spot, chosen, its caption ready for typing.
function addBoxFromList(state) {
  const { width, height } = state.size;
  const rect = addedBoxRect(state.cast.boxes, width, height);
  const pixels = wholePixels(rect, width, height);
  addBox(state, pixels);
  focusCaption(state, state.cast.boxes.length - 1);
}

function focusCaption(state, index) {
  state.list.querySelector(`.ausboss-cc-item[data-i="${index}"] .ausboss-cc-cap`)?.focus({ preventScroll: true });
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
  // Words kept from a text box get their own note in the list while the box
  // is something else (boxNotes).
  state.kindNote = kind === "text" && box.caption.trim()
    ? { id: box.id, text: `Box ${index + 1}'s caption now says how its words look. Type the words themselves in its Words field.` }
    : null;
  state.selected = index;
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
    // Its size in pixels shows while it moves or is resized.
    state.boxEls[index].classList.add("moving");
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
      state.boxEls[index]?.classList.remove("moving");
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
      focusCaption(state, state.cast.boxes.length - 1);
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

// ---------- the list under the stage ----------
//
// Every box has its row, always open: its number in its colour, what it is,
// its caption, a LoRA button, on | off, a small menu for the rest, and
// delete. The box's LoRAs sit on lines under it. Scene LoRAs have their own
// section at the end.

const TRASH_ICON = '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.5h11M6 4.5V2.8h4v1.7M4 4.5l.8 9h6.4l.8-9M6.8 7v4.2M9.2 7v4.2"/></svg>';

function iconAction(svg, title, onClick) {
  const node = action("", title, onClick);
  node.classList.add("ausboss-cc-icon");
  node.innerHTML = svg;
  node.setAttribute("aria-label", title);
  return node;
}

function line(...parts) {
  const row = el("div", "ausboss-cc-line");
  row.append(...parts);
  return row;
}

function sectionHead(title, hint, ...tools) {
  const head = el("div", "ausboss-cc-head");
  head.append(el("b", "", title));
  if (hint) head.append(el("em", "", hint));
  head.append(el("i"), ...tools);
  return head;
}

// One line per LoRA: on | off, which LoRA, how strong, remove.
function loraLine(state, list, index, { owner, sub }) {
  const item = list[index];
  const row = line();
  row.classList.add("ausboss-cc-lora");
  if (sub) row.classList.add("ausboss-cc-sub");
  if (item.on === false) row.classList.add("off");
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
    width: 64, title: "How strongly this LoRA acts. Drag, or click to type; Shift is fine. Below 0 turns a slider LoRA the other way; 0 keeps it listed but off.",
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
  return row;
}

function addLora(state, list, anchor) {
  openPicker(state, anchor, (picked) => {
    list.push({ name: picked, strength: 1, on: true });
    commit(state);
    renderAll(state);
  });
}

function segment(options, value, onPick) {
  const seg = el("div", "ausboss-cc-seg");
  for (const [key, label, title] of options) {
    seg.append(button(key === value ? "on" : "", label, title, () => { if (key !== value) onPick(key); }));
  }
  return seg;
}

const CAPTION_HINTS = {
  person: "Caption: looks, clothes, pose",
  object: "Caption: what it is",
  text: "Caption: how the words look",
};

const KIND_TITLES = {
  person: "A person: keeps the area of the box for itself.",
  object: "A thing: an animal, a prop, a place.",
  text: "Words written in the picture: a sign, a title.",
};

// A caption is one line, and grows to two as it fills; past that it scrolls.
function growCaption(area) {
  if (!area.isConnected) return;
  area.style.height = `${CAPTION_ONE_LINE}px`;
  const want = area.scrollHeight + 2;
  area.style.height = `${clamp(want, CAPTION_ONE_LINE, CAPTION_TWO_LINES)}px`;
  area.style.overflowY = want > CAPTION_TWO_LINES + 1 ? "auto" : "hidden";
}

function textField(state, element, index, field, { multiline }) {
  const box = state.cast.boxes[index];
  element.value = box[field];
  element.spellcheck = false;
  element.addEventListener("input", () => {
    setBoxField(state, index, field, element.value, { key: `${field}:${box.id}`, settle: false, repaint: false });
    if (multiline) {
      const before = element.offsetHeight;
      growCaption(element);
      if (element.offsetHeight !== before) syncEditorHeight(state);
    }
  });
  element.addEventListener("change", () => { seal(state.history); notifyAusbossChange(); });
  element.addEventListener("blur", () => seal(state.history));
  element.addEventListener("keydown", (event) => {
    keepKeyInField(event, { weights: multiline });
    if (event.key === "Escape") element.blur();
  });
  element.addEventListener("pointerdown", (event) => event.stopPropagation());
}

// ---------- medium, tags and colors (MOSS-Image) ----------

const COLORS_HINT = "e.g. teal, warm orange";
const PICTURE_LISTS = {
  meta: { label: "Medium", hint: "e.g. poster, studio photography", title: "What kind of picture this is: poster, comic page, studio photography. Put a comma between two." },
  palette: { label: "Colors", hint: COLORS_HINT, title: "The main colors of the whole picture, as hex codes or names. Put a comma between two." },
};
const BOX_LISTS = {
  tags: { label: "Tags", hint: "e.g. hero, back view", title: "Short words about what is in this box. Put a comma between two." },
  palette: { label: "Colors", hint: COLORS_HINT, title: "The colors of what is in this box, as hex codes or names. Put a comma between two." },
};

// `owner` is a box, or the summary for the whole picture. A list shows
// once it holds something or was opened, so an unused one takes no room.
const listKey = (owner, field) => `${owner.id ?? "picture"}:${field}`;
const listShown = (state, owner, field) => owner[field].length > 0 || state.openLists.has(listKey(owner, field));

function openList(state, owner, field) {
  state.openLists.add(listKey(owner, field));
  renderAll(state);
  state.list.querySelector(`[data-list="${listKey(owner, field)}"]`)?.focus();
}

function listLine(state, owner, field, { label, hint, title }) {
  const key = listKey(owner, field);
  // A new picture size replaces the boxes and leaves this row standing, so the
  // box is looked up each time and never held on to.
  const { id } = owner;
  const target = () => (id ? state.cast.boxes.find((box) => box.id === id) : state.cast.summary);
  const put = (words) => { const item = target(); if (item) item[field] = words; };
  const dots = el("span", "ausboss-cc-dots");
  const paint = () => dots.replaceChildren(...(field === "palette" ? target()?.palette ?? [] : [])
    .filter((color) => CSS.supports("color", color)).map((color) => {
      const dot = el("span");
      dot.style.background = color;
      dot.title = color;
      return dot;
    }));
  paint();
  const input = el("input", "ausboss-cc-words");
  input.type = "text";
  input.dataset.list = key;
  input.value = owner[field].join(", ");
  input.placeholder = hint;
  input.title = title;
  input.spellcheck = false;
  input.setAttribute("aria-label", label);
  input.addEventListener("input", () => {
    put(splitWords(input.value));
    state.openLists.add(key);
    paint();
    commit(state, { key, settle: false });
  });
  input.addEventListener("change", () => { seal(state.history); notifyAusbossChange(); });
  input.addEventListener("blur", () => seal(state.history));
  input.addEventListener("keydown", (event) => {
    keepKeyInField(event);
    if (event.key === "Escape") input.blur();
  });
  input.addEventListener("pointerdown", (event) => event.stopPropagation());
  const parts = [el("span", "ausboss-cc-lab ausboss-cc-listlab", label), input, dots];
  parts[0].title = title;
  if (field === "palette") {
    const pick = action("+", "Pick a color to add", () => {});
    pick.classList.add("ausboss-cc-icon", "ausboss-cc-pick");
    const picker = el("input");
    picker.type = "color";
    picker.title = "Pick a color to add";
    picker.setAttribute("aria-label", "Pick a color to add");
    picker.addEventListener("click", (event) => event.stopPropagation());
    // `change` comes once, when the picker closes; `input` comes with every move in it.
    picker.addEventListener("change", () => {
      put([...(target()?.palette ?? []), picker.value]);
      commit(state);
      renderAll(state);
    });
    pick.append(picker);
    parts.push(pick);
  }
  const remove = action("×", `Remove ${label.toLowerCase()}`, () => {
    put([]);
    state.openLists.delete(key);
    commit(state);
    renderAll(state);
  });
  remove.classList.add("ausboss-cc-icon");
  parts.push(remove);
  return line(...parts);
}

const listLines = (state, owner, lists) => Object.entries(lists)
  .filter(([field]) => listShown(state, owner, field))
  .map(([field, list]) => listLine(state, owner, field, list));

function layoutParts(state) {
  const { boxes, summary } = state.cast;
  const tools = Object.entries(PICTURE_LISTS).filter(([field]) => !listShown(state, summary, field))
    .map(([field, list]) => action(`+ ${list.label}`, list.title, () => openList(state, summary, field)));
  const parts = [
    sectionHead("Canvas", "how the picture is laid out", ...tools),
    line(segment([
      ["single", "Single", "One picture."],
      ["multi_panel", "Multi panel", "Several panels, as on a comic page. Say what the panels are in the scene, and draw boxes where things go."],
      ["collage", "Collage", "Several pictures put together as one."],
    ], summary.canvas, (value) => {
      state.cast.summary.canvas = value;
      commit(state);
      renderAll(state);
    })),
    ...listLines(state, summary, PICTURE_LISTS),
  ];
  const used = summary.canvas !== "single" || summary.meta.length || summary.palette.length;
  if (used && !boxes.some((box) => box.on !== false)) {
    parts.push(line(el("div", "ausboss-cc-note", "Draw a box first: without one, MOSS-Image only reads the scene text.")));
  }
  return parts;
}

// The rarer things to do with a box, in its menu.
function openBoxMenu(state, index, anchor) {
  const box = state.cast.boxes[index];
  if (!box) return;
  const last = state.cast.boxes.length - 1;
  openMenu(anchor, [
    { label: "Copy box", keys: "Ctrl + D", run: () => copyBox(state, index) },
    { label: "Move behind", keys: "[", disabled: index === 0, title: "One step further back. Where boxes cross, the front one keeps the overlap unless you pick otherwise.", run: () => reorderBox(state, index, -1) },
    { label: "Bring forward", keys: "]", disabled: index === last, title: "One step further forward.", run: () => reorderBox(state, index, 1) },
    { label: box.on === false ? "Use this box" : "Leave out of the render", title: "A box left out keeps its place and number.", run: () => setBoxField(state, index, "on", box.on === false) },
    { label: box.loras.length ? "Add another LoRA" : "Add a LoRA", run: () => addLora(state, box.loras, anchor) },
    ...(readsLayout(state) ? Object.entries(BOX_LISTS).map(([field, list]) => (
      { label: `Add ${list.label.toLowerCase()}`, title: list.title, disabled: listShown(state, box, field), run: () => openList(state, box, field) })) : []),
    { label: "Delete box", keys: "Delete", run: () => removeBox(state, index) },
  ]);
}

// Notes under a box's row: where its caption comes from, words a kind change
// left behind, and who keeps each overlap it has with a box before it.
function boxNotes(state, index) {
  const box = state.cast.boxes[index];
  const n = index + 1;
  const parts = [];
  const wire = wiredCaption(state, index);
  // An empty caption says where it comes from in its own placeholder.
  if (wire && box.caption.trim()) {
    parts.push(line(el("div", "ausboss-cc-hint", `Caption comes from the ${wire} wire. This text is used only when the wire sends none.`)));
  }
  const kept = box.kind !== "text" && box.words.trim()
    ? `Box ${n} keeps its words "${box.words.trim()}" but does not write them while it is a ${KIND_LABELS[box.kind].toLowerCase()}.`
    : "";
  const note = state.kindNote?.id === box.id ? state.kindNote.text : kept;
  if (note) parts.push(line(el("div", "ausboss-cc-note", note)));
  // Each crossing pair once, under the later box of the two.
  for (const { i, j, owner } of allOverlaps(state.cast.boxes, state.cast.overlaps)) {
    if (j !== index) continue;
    const label = el("span", "ausboss-cc-lab", `Overlap with box ${i + 1} goes to`);
    label.title = "Where the two boxes cross, one keeps the area: the other box's caption and LoRAs stay out of it.";
    parts.push(line(label, segment([
      ["this", `Box ${n}`, `Box ${n} keeps the overlap.`],
      ["other", `Box ${i + 1}`, `Box ${i + 1} keeps the overlap.`],
    ], owner === index ? "this" : "other", (pick) => {
      const boxes = state.cast.boxes;
      state.cast.overlaps = setOwner(state.cast.overlaps, boxes[i].id, boxes[j].id, pick === "this" ? boxes[j].id : boxes[i].id);
      commit(state);
      renderAll(state);
    })));
  }
  for (const part of parts) part.classList.add("ausboss-cc-sub");
  return parts;
}

function boxItem(state, index) {
  const box = state.cast.boxes[index];
  const n = index + 1;
  const item = el("div", "ausboss-cc-item");
  item.dataset.i = String(index);
  item.style.setProperty("--c", box.color);
  item.style.setProperty("--t", textOn(box.color));
  item.classList.toggle("sel", index === state.selected);
  item.classList.toggle("off", box.on === false);

  const num = button("ausboss-cc-num", String(n), `Box ${n}. Click to pick it on the canvas.`, () => select(state, index));
  const kind = el("select", "ausboss-cc-select ausboss-cc-kind");
  kind.title = `What box ${n} is. ${KIND_TITLES[box.kind]}`;
  kind.setAttribute("aria-label", `Box ${n} is`);
  for (const value of KINDS) {
    const option = el("option", "", KIND_LABELS[value]);
    option.value = value;
    option.title = KIND_TITLES[value];
    kind.append(option);
  }
  kind.value = box.kind;
  kind.addEventListener("change", () => setKind(state, index, kind.value));
  kind.addEventListener("keydown", (event) => keepKeyInField(event));
  const wire = wiredCaption(state, index);
  const caption = el("textarea", "ausboss-cc-cap");
  caption.rows = 1;
  caption.placeholder = wire ? `Caption comes from the ${wire} wire` : CAPTION_HINTS[box.kind];
  caption.title = `What the model is told about box ${n}. ${{
    person: "Their looks, clothes and pose, and the trigger word of their LoRA.",
    object: "What it is, e.g. a red bicycle.",
    text: "How its words look, e.g. pink neon letters. The words themselves go in the Words field.",
  }[box.kind]}`;
  textField(state, caption, index, "caption", { multiline: true });
  const loraBtn = action("+ LoRA", `Give box ${n} a LoRA from your loras folder: who this person is, or a look.`, () => addLora(state, box.loras, loraBtn));
  const onOff = panelSwitch("", box.on === false
    ? `Box ${n} is left out of the render. Click to use it again.`
    : `Box ${n} is used in the render. Click to leave it out; it keeps its place and number.`);
  onOff.setAttribute("aria-checked", String(box.on !== false));
  onOff.addEventListener("click", (event) => {
    event.stopPropagation();
    setBoxField(state, index, "on", box.on === false);
  });
  const more = action("⋯", `More for box ${n}: copy, move behind or forward, leave out`, () => openBoxMenu(state, index, more));
  more.classList.add("ausboss-cc-icon");
  // On a narrow node the caption needs the room: Delete is in the menu too.
  const remove = iconAction(TRASH_ICON, `Delete box ${n}`, () => removeBox(state, index));
  remove.classList.add("ausboss-cc-del");
  item.append(line(num, kind, caption, loraBtn, onOff, more, remove));

  if (box.kind === "text") {
    const words = el("input", "ausboss-cc-words");
    words.type = "text";
    words.placeholder = "Words: the exact text, e.g. OPEN 24 HOURS";
    words.title = "The words written in the picture, exactly as typed.";
    textField(state, words, index, "words", { multiline: false });
    const row = line(words);
    row.classList.add("ausboss-cc-sub");
    item.append(row);
  }
  if (readsLayout(state)) {
    for (const row of listLines(state, box, BOX_LISTS)) {
      row.classList.add("ausboss-cc-sub");
      item.append(row);
    }
  }
  box.loras.forEach((_, at) => item.append(loraLine(state, box.loras, at, { owner: box.id, sub: true })));
  item.append(...boxNotes(state, index));
  // A press on the row's own ground chooses the box; its fields choose it too.
  item.addEventListener("pointerdown", (event) => {
    if (!event.target.closest("button,textarea,input,select,label,.ausboss-scrub")) select(state, index, { focus: false });
  });
  item.addEventListener("focusin", () => select(state, index, { focus: false }));
  return item;
}

function sceneParts(state) {
  const add = action("+ Scene LoRA", "Pick a LoRA for the whole picture: a style, a place, a light.", () => addLora(state, state.cast.scene_loras, add));
  const parts = [sectionHead("Scene LoRAs", "for the whole picture", add)];
  state.cast.scene_loras.forEach((_, at) => parts.push(loraLine(state, state.cast.scene_loras, at, { owner: "scene", sub: false })));
  if (state.cast.scene_loras.length) {
    const label = el("span", "ausboss-cc-lab", "Apply");
    parts.push(line(label, segment([
      ["everywhere", "Everywhere", "The scene LoRAs act on the whole picture, boxes too."],
      ["outside", "Only outside the boxes", "The scene LoRAs leave the boxes alone, so each person keeps only their own LoRAs."],
    ], state.cast.scene_scope, (scope) => {
      state.cast.scene_scope = scope;
      commit(state);
      renderAll(state);
    })));
  }
  return parts;
}

function renderList(state) {
  const list = state.list;
  // A field being typed in keeps its place.
  if (list.contains(document.activeElement) && document.activeElement.matches?.("textarea,input[type=text]")) {
    state.editorStale = true;
    return;
  }
  state.editorStale = false;
  const add = action("+ Add a box", "Add a person box. You can also drag on an empty spot of the canvas to draw one.", () => addBoxFromList(state));
  const parts = [sectionHead("Boxes", "drag on the canvas to draw more", add)];
  if (!state.cast.boxes.length) parts.push(line(el("div", "ausboss-cc-hint", "No boxes yet. Drag on the canvas to draw one for each person, or add one here.")));
  state.cast.boxes.forEach((_, index) => parts.push(boxItem(state, index)));
  if (readsLayout(state)) parts.push(...layoutParts(state));
  parts.push(...sceneParts(state));
  list.replaceChildren(...parts);
  for (const area of list.querySelectorAll(".ausboss-cc-cap")) growCaption(area);
  syncEditorHeight(state);
}

function markListRow(state) {
  for (const item of state.list.querySelectorAll(".ausboss-cc-item")) {
    item.classList.toggle("sel", Number(item.dataset.i) === state.selected);
  }
}

// The list is as tall as what it holds; the node grows or shrinks with it,
// so the stage keeps its size when a row comes or goes.
function syncEditorHeight(state) {
  const height = state.list.offsetHeight;
  if (!height) return;
  const before = state.editorHeight;
  state.editorHeight = height;
  if (!before || before === height || !state.node.size) return;
  const node = state.node;
  const floor = Number(node.computeSize?.()?.[1]) || 0;
  node.setSize?.([node.size[0], Math.max(floor, node.size[1] + height - before)]);
  node.setDirtyCanvas?.(true, true);
}

const panelFloor = (state) => BAR_HEIGHT + GAP + STAGE_MIN + GAP + (state.editorHeight || LIST_GUESS) + WIDGET_FRAME;

// ---------- the box menu ----------

function openMenu(anchor, items) {
  closePop();
  const menu = el("div", "ausboss-cc-menu");
  menu.setAttribute("role", "menu");
  for (const item of items) {
    const entry = el("button", "ausboss-cc-mi");
    entry.type = "button";
    entry.setAttribute("role", "menuitem");
    entry.disabled = Boolean(item.disabled);
    if (item.title) entry.title = item.title;
    entry.append(el("span", "", item.label));
    if (item.keys) entry.append(el("kbd", "", item.keys));
    entry.addEventListener("click", (event) => {
      event.stopPropagation();
      closePop();
      item.run();
    });
    menu.append(entry);
  }
  document.body.append(menu);
  const rect = anchor.getBoundingClientRect();
  const height = menu.offsetHeight;
  const below = window.innerHeight - rect.bottom - 6;
  menu.style.left = `${clamp(rect.right - menu.offsetWidth, 6, Math.max(6, window.innerWidth - menu.offsetWidth - 6))}px`;
  menu.style.top = `${below >= height ? rect.bottom + 4 : Math.max(6, rect.top - height - 4)}px`;
  popEl = menu;
  popAbort = new AbortController();
  const { signal } = popAbort;
  document.addEventListener("pointerdown", (event) => {
    if (!menu.contains(event.target)) closePop();
  }, { capture: true, signal });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") { event.stopPropagation(); closePop(); }
  }, { capture: true, signal });
  menu.addEventListener("pointerdown", (event) => event.stopPropagation());
  menu.querySelector(".ausboss-cc-mi:enabled")?.focus({ preventScroll: true });
}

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

  const { family, model } = nodeInfo(state);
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
        const item = el("div", "ausboss-cc-pick", loraLabel(name));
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

// The size in one place. Wired: no size controls here, only where it comes
// from. Not wired: the shape and megapixel menus, and the size they make.
function syncBar(state) {
  const { width, height } = state.size;
  const linked = sizeLinked(state);
  state.shapeSel.hidden = linked;
  state.sizeSel.hidden = linked;
  state.sizeEl.classList.toggle("linked", linked);
  if (!linked) {
    fillSelect(state.shapeSel, shapeMenu(width, height));
    fillSelect(state.sizeSel, sizeMenu(width, height));
    state.sizeEl.replaceChildren(el("b", "", `${width} × ${height}`), " px");
    state.sizeEl.title = "The picture's size in pixels. Pick its shape and size in the two menus on the left.";
    return;
  }
  const source = sizeSource(state);
  const from = source ? `from ${source}` : "from the width and height wires";
  if (sizeKnown(state)) state.sizeEl.replaceChildren(el("b", "", `${width} × ${height}`), ` ${from}`);
  else if (state.runSize) state.sizeEl.replaceChildren(el("b", "", `${width} × ${height}`), ` ${from} (last run)`);
  else state.sizeEl.replaceChildren(`Size comes ${from}`);
  state.sizeEl.title = `Width and height are wired, so the picture's size is set ${source ? `on ${source}` : "where the wires come from"}. Change it there; the canvas follows.`;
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
    focusCaption(state, Number(event.target.closest(".ausboss-cc-box").dataset.i));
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

  const list = el("div", "ausboss-cc-rows");
  // Clicks on the controls under the stage stay out of the node drag.
  for (const part of [bar, list]) {
    part.addEventListener("pointerdown", (event) => {
      if (event.target.closest("button,textarea,input,select,label,.ausboss-scrub")) event.stopPropagation();
    });
  }
  // A field that was typed in while the list changed under it catches up
  // when it lets go of the focus.
  list.addEventListener("focusout", () => setTimeout(() => {
    if (state.editorStale && !list.contains(document.activeElement)) renderList(state);
  }, 0));
  Object.assign(state, { bar, stage, keys, frame, backdropEl, grid, lines, overlapLayer, empty, list });
  root.append(bar, stage, list);

  state.resizeObserver = new ResizeObserver(() => {
    fitFrame(state);
    syncZoom(state);
    if (!state.editorHeight) syncEditorHeight(state);
  });
  state.resizeObserver.observe(stage);
  // A wider or narrower node wraps the captions again.
  let listWidth = 0;
  state.listObserver = new ResizeObserver(() => {
    if (state.disposed || list.clientWidth === listWidth) return;
    listWidth = list.clientWidth;
    for (const area of list.querySelectorAll(".ausboss-cc-cap")) growCaption(area);
    syncEditorHeight(state);
  });
  state.listObserver.observe(list);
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
    runSize: null, kindNote: null, openLists: new Set(), editorHeight: 0, disposed: false, configured: false,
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
    minNodeSize: [MIN_WIDTH, BAR_HEIGHT + STAGE_MIN + LIST_GUESS + WIDGET_FRAME],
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

  // A new node opens wide and tall enough for a square picture, with two
  // people ready to run. A node from a saved workflow or a paste has been
  // configured by then and keeps what it had, an empty canvas too.
  chainCallback(node, "onAdded", () => {
    if (state.sized) return;
    state.sized = true;
    requestAnimationFrame(() => {
      if (state.disposed || state.configured) return;
      seedStarter(state);
      if (node.size[0] < OPENING_WIDTH) node.setSize?.([OPENING_WIDTH, node.size[1]]);
      requestAnimationFrame(() => fitNodeToShape(state));
    });
  });
  return state;
}

function seedStarter(state) {
  const value = findWidget(state.node, "canvas")?.value;
  if (state.cast.boxes.length || (typeof value === "string" && value.trim())) return;
  const { width, height } = state.size;
  state.cast.boxes = starterBoxes(width, height);
  state.selected = -1;
  commit(state, { settle: false });
  // The two boxes are where the node starts, not a step to undo.
  state.history = createHistory(snapshot(state));
  renderAll(state);
}

app.registerExtension({
  name: "ausboss.cast_canvas",
  setup() {
    // A size wired from another node (Latent Size), or written by anything
    // else, is followed as it changes, before any run and in both looks:
    // Nodes 2.0 does not draw the node on the canvas, so its own draw cannot
    // be the trigger. A look costs a few reads when nothing changed.
    setInterval(() => {
      for (const state of live) {
        if (state.disposed) continue;
        refreshSize(state);
        // A stage that changed size while its node was off screen fits again.
        if (state.stage.clientWidth && `${state.stage.clientWidth}x${state.stage.clientHeight}` !== state.fitRoom) fitFrame(state);
      }
    }, WIRED_SIZE_MS);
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
      state.configured = true;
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
        renderAll(state);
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
      if (state.editorStale && !state.list.contains(document.activeElement)) renderList(state);
    });
    chainCallback(nodeType.prototype, "onRemoved", function () {
      const state = this.__ausbossCastCanvas;
      if (!state) return;
      state.disposed = true;
      state.dragAbort?.abort();
      state.focusAbort?.abort();
      state.resizeObserver?.disconnect();
      state.listObserver?.disconnect();
      closePop();
      live.delete(state);
    });
  },
});
