// Strength Curve 🆎: the curve is drawn on the node. Drag a point, double-
// click to add one, right-click to take one away; the chips start from a
// common shape. The points are kept in the node's hidden "points" widget,
// which is what the workflow saves and what the run reads. Top and Bottom
// (high and low) are on the card under the curve.
//
// The box with the curve is js/shared/curve_stage.mjs, shared with LoRA
// Loader. The line is the one the node outputs: strength_curve_math.mjs draws
// the same curve as nodes/_curve_helpers.py.

import { app } from "../../../scripts/app.js";
import { chainCallback, keepDomWidgetWidthAuto, notifyAusbossChange } from "../shared/index.mjs";
import { compactAction, CAPTION_TYPE, HINT_TYPE } from "../shared/panel_controls.mjs";
import { WIDGET_FRAME, fillNodeHeight } from "../shared/panel_layout.mjs";
import { makeScrubInput } from "../shared/scrub_input.mjs";
import {
  MIN_GAP, PRESETS, movePoint, parsePoints, pointsText, presetOf, strengthOf,
} from "../shared/strength_curve_math.mjs";
import { makeCurveStage } from "../shared/curve_stage.mjs";
import { FONT_UI, THEME as T } from "../shared/theme.mjs";
import { commitWidgetValue } from "../shared/widget_card_math.mjs";

const NODE_CLASS = "AUSBOSS_NODES_StrengthCurve";
const CSS_ID = "ausboss-strength-curve-css";
const WIDGET_NAME = "ausboss_strength_curve_panel";
const PANEL_MIN_WIDTH = 320;
const STAGE_MIN_HEIGHT = 130;
const PANEL_MIN_HEIGHT = 22 + 6 + STAGE_MIN_HEIGHT + 6 + 26 + 6 + 14 + 4;
const OPENING_WIDTH = 360;
const OPENING_ROOM = 40;

function ensureCss() {
  if (document.getElementById(CSS_ID)) return;
  const style = document.createElement("style");
  style.id = CSS_ID;
  style.textContent = `
.ausboss-curve{box-sizing:border-box;display:flex;flex-direction:column;gap:6px;width:100%;height:100%;padding:0 2px 4px;overflow:hidden;font:12px/1.3 ${FONT_UI};color:${T.inkSoft};pointer-events:none}
.ausboss-curve-bar{flex:none;display:flex;gap:4px;align-items:center;min-width:0;overflow:hidden}
.ausboss-curve-point{flex:none;display:flex;gap:6px;align-items:center;height:26px;pointer-events:auto}
.ausboss-curve-point>span{${CAPTION_TYPE}white-space:nowrap}
.ausboss-curve-point>.ausboss-scrub{flex:1 1 0;min-width:0}
.ausboss-curve-point>.held{opacity:.45;pointer-events:none}
.ausboss-curve-hint{flex:none;${HINT_TYPE}white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
`;
  document.head.append(style);
}

const widgetByName = (node, name) => node.widgets?.find((widget) => widget?.name === name) ?? null;
const numberOf = (node, name, fallback) => {
  const value = Number(widgetByName(node, name)?.value);
  return Number.isFinite(value) ? value : fallback;
};

// The curve sits above the card, whichever of the two was built first.
function panelFirst(node) {
  const widgets = node.widgets;
  if (!Array.isArray(widgets)) return;
  const panel = widgets.findIndex((widget) => widget?.name === WIDGET_NAME);
  const card = widgets.indexOf(node.__ausbossCard?.widget);
  if (panel < 0 || card < 0 || panel < card) return;
  widgets.splice(card, 0, widgets.splice(panel, 1)[0]);
}

function build(node) {
  if (node.__ausbossCurve) return node.__ausbossCurve;
  ensureCss();
  const abort = new AbortController();
  const { signal } = abort;
  const root = document.createElement("div");
  root.className = "ausboss-curve";

  const bar = document.createElement("div");
  bar.className = "ausboss-curve-bar";
  const chips = PRESETS.map((preset) => {
    const chip = compactAction(preset.name, preset.title);
    chip.dataset.preset = preset.name;
    chip.addEventListener("pointerdown", (event) => event.stopPropagation(), { signal });
    chip.addEventListener("click", (event) => {
      event.stopPropagation();
      face.points = preset.points.map((point) => [...point]);
      face.selected = Math.min(face.selected, face.points.length - 1);
      save();
    }, { signal });
    return chip;
  });
  bar.append(...chips);

  const row = document.createElement("div");
  row.className = "ausboss-curve-point";
  const caption = (text) => {
    const span = document.createElement("span");
    span.textContent = text;
    return span;
  };
  const at = makeScrubInput({
    value: 0, min: 0, max: 100, step: 1, fineStep: 0.1, decimals: 1, minDecimals: 0, unit: "%", unitWidth: 14,
    title: "Where the picked point sits in the run, from the start (0%) to the end (100%).",
    onChange: (value) => {
      face.points = movePoint(face.points, face.selected, value / 100, face.points[face.selected][1]);
      write();
    },
    onSettle: () => save(),
  });
  const value = makeScrubInput({
    value: 1, min: 0, max: 1, step: 0.05, fineStep: 0.01, decimals: 2,
    title: "The strength at the picked point.",
    onChange: (strength) => {
      const low = numberOf(node, "low", 0);
      const high = numberOf(node, "high", 1);
      if (high === low) return;
      const point = face.points[face.selected];
      face.points = movePoint(face.points, face.selected, point[0], (strength - low) / (high - low));
      write();
    },
    onSettle: () => save(),
  });
  for (const scrub of [at, value]) {
    scrub.root.addEventListener("pointerdown", (event) => event.stopPropagation(), { signal });
  }
  row.append(caption("Point at"), at.root, caption("value"), value.root);

  const hint = document.createElement("div");
  hint.className = "ausboss-curve-hint";
  hint.textContent = "Drag a point. Double-click adds one, right-click removes it.";

  // Drawn once the fields under it exist: each drawing fills them in.
  const face = Object.assign(makeCurveStage({
    points: parsePoints(widgetByName(node, "points")?.value ?? ""),
    minHeight: STAGE_MIN_HEIGHT,
    range: () => ({ low: numberOf(node, "low", 0), high: numberOf(node, "high", 1) }),
    onEdit: () => store(), onSettle: () => save(), onRender: () => syncFields(), signal,
  }), { node });
  const stage = face.root;
  root.append(bar, stage, row, hint);

  function syncFields() {
    const low = numberOf(node, "low", 0);
    const high = numberOf(node, "high", 1);
    const preset = presetOf(face.points);
    for (const chip of chips) chip.classList.toggle("active", chip.dataset.preset === preset);
    const point = face.points[face.selected] ?? face.points[0];
    const last = face.points.length - 1;
    const end = face.selected <= 0 || face.selected >= last;
    at.root.classList.toggle("held", end);
    at.setRange(end
      ? { min: point[0] * 100, max: point[0] * 100 }
      : { min: (face.points[face.selected - 1][0] + MIN_GAP) * 100, max: (face.points[face.selected + 1][0] - MIN_GAP) * 100 });
    at.set(point[0] * 100);
    value.root.classList.toggle("held", high === low);
    value.setRange({ min: Math.min(low, high), max: Math.max(low, high) });
    value.set(strengthOf(point[1], low, high));
  }
  const render = () => { if (face.alive) face.render(); };

  const pointsWidget = () => widgetByName(node, "points");
  // The points into the hidden widget while a drag is still going: the line
  // follows the pointer, and the change is kept as one step when it ends.
  function store() {
    const widget = pointsWidget();
    if (widget) widget.value = pointsText(face.points);
  }
  function write() {
    store();
    render();
  }
  let settledText = null;
  // Kept through the widget's own callback, then recorded as one undo
  // step, so Ctrl+Z takes the whole drag back.
  function save() {
    const widget = pointsWidget();
    const text = pointsText(face.points);
    if (widget) {
      widget.value = settledText ?? widget.value;
      if (widget.value !== text) {
        commitWidgetValue(node, widget, text, app.canvas);
        notifyAusbossChange();
      }
    }
    settledText = text;
    node.setDirtyCanvas?.(true, true);
    render();
  }
  // Read the points back from the widget: a loaded workflow, an undo.
  face.resync = () => {
    const raw = pointsWidget()?.value;
    face.points = parsePoints(raw ?? "");
    settledText = typeof raw === "string" ? raw : pointsText(face.points);
    face.selected = Math.max(0, Math.min(face.selected, face.points.length - 1));
    render();
  };

  const widget = node.addDOMWidget(WIDGET_NAME, "ausboss_strength_curve", root, {
    serialize: false,
    hideOnZoom: false,
    getMinHeight: () => PANEL_MIN_HEIGHT + WIDGET_FRAME,
  });
  keepDomWidgetWidthAuto(widget);
  widget.serialize = false;
  fillNodeHeight(widget, {
    minWidth: PANEL_MIN_WIDTH,
    minHeight: () => PANEL_MIN_HEIGHT + WIDGET_FRAME,
    minNodeSize: [PANEL_MIN_WIDTH, PANEL_MIN_HEIGHT + 40],
    exactMinWidth: true,
  });

  face.watched = new WeakSet();
  face.watch = () => {
    for (const name of ["high", "low"]) {
      const target = widgetByName(node, name);
      if (!target || face.watched.has(target)) continue;
      face.watched.add(target);
      chainCallback(target, "callback", () => render());
    }
  };
  const destroyStage = face.destroy;
  face.destroy = () => {
    destroyStage();
    abort.abort();
  };
  node.__ausbossCurve = face;
  face.watch();
  panelFirst(node);
  face.resync();
  return face;
}

app.registerExtension({
  name: "ausboss.strength_curve",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData?.name !== NODE_CLASS) return;
    chainCallback(nodeType.prototype, "onNodeCreated", function () {
      const face = build(this);
      // A new node opens with room for the curve; a loaded workflow puts its
      // own size back after this.
      chainCallback(this, "onAdded", () => {
        panelFirst(this);
        if (face.sized) return;
        face.sized = true;
        const floor = Number(this.computeSize?.()?.[1]);
        if (Number.isFinite(floor) && this.size?.[1] <= floor + 1) {
          this.setSize?.([Math.max(this.size[0], OPENING_WIDTH), floor + OPENING_ROOM]);
        }
      });
    });
    chainCallback(nodeType.prototype, "onConfigure", function (info) {
      const face = build(this);
      if (info?.size) face.sized = true;
      queueMicrotask(() => {
        if (!face.alive) return;
        face.watch();
        panelFirst(this);
        face.resync();
      });
    });
    // A wire into high or low, or one taken away.
    chainCallback(nodeType.prototype, "onConnectionsChange", function () {
      this.__ausbossCurve?.render();
    });
    chainCallback(nodeType.prototype, "onRemoved", function () {
      this.__ausbossCurve?.destroy();
      this.__ausbossCurve = null;
    });
  },
});
