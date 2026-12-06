// Video ControlNet 🆎: the strength-over-the-video graph, a panel row of its
// card (js/widget_cards/index.js). Left is the video's first frame, right its
// last; the height is the share of the node's strength that frame gets. The
// points live in the node's hidden `curve` widget, in Strength Curve's format,
// and the line is the same one (js/shared/strength_curve_math.mjs, which
// matches nodes/_curve_helpers.py), so the run follows what is drawn.
//
// Drag a point; double-click adds one; right-click takes one away. The chips
// start from a common shape.

import { app } from "../../../scripts/app.js";
import { notifyAusbossChange } from "./index.mjs";
import { compactAction, HINT_TYPE } from "./panel_controls.mjs";
import { PRESETS, addPoint, curveValues, movePoint, parsePoints, pointsText, presetOf, removePoint } from "./strength_curve_math.mjs";
import { FONT_UI, RADIUS_CONTROL, THEME as T } from "./theme.mjs";
import { commitWidgetValue } from "./widget_card_math.mjs";

const CSS_ID = "ausboss-video-control-graph-css";
const SVG = "http://www.w3.org/2000/svg";
const EDGE = { left: 30, right: 10, top: 8, bottom: 16 };
const GRAB_RADIUS = 9;
const SAMPLES = 100;
export const GRAPH_HEIGHT = 168;

function ensureCss() {
  if (document.getElementById(CSS_ID)) return;
  const style = document.createElement("style");
  style.id = CSS_ID;
  style.textContent = `
.ausboss-vcgraph{box-sizing:border-box;display:flex;flex-direction:column;gap:5px;width:100%;height:100%;padding:2px 0 2px;font:12px/1.3 ${FONT_UI};color:${T.inkSoft};pointer-events:none}
.ausboss-vcgraph-bar{flex:none;display:flex;gap:4px;align-items:center;min-width:0;overflow:hidden;pointer-events:auto}
.ausboss-vcgraph-stage{position:relative;flex:1 1 auto;min-height:100px;border-radius:${RADIUS_CONTROL}px;background:${T.well};overflow:hidden;cursor:crosshair;touch-action:none;pointer-events:auto}
.ausboss-vcgraph-stage svg{position:absolute;inset:0;width:100%;height:100%;display:block}
.ausboss-vcgraph-stage svg text{font:10px ${FONT_UI};fill:${T.faint}}
.ausboss-vcgraph-stage.on-point{cursor:grab}
.ausboss-vcgraph-stage.dragging{cursor:grabbing}
.ausboss-vcgraph-hint{flex:none;${HINT_TYPE}white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
`;
  document.head.append(style);
}

const svgEl = (name, attrs = {}) => {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, String(value));
  return element;
};
const curveWidget = (node) => node.widgets?.find((widget) => widget?.name === "curve") ?? null;

export function videoControlGraph(node) {
  ensureCss();
  const root = document.createElement("div");
  root.className = "ausboss-vcgraph";
  const bar = document.createElement("div");
  bar.className = "ausboss-vcgraph-bar";
  const face = { points: parsePoints(curveWidget(node)?.value ?? ""), drag: null, hover: null, top: 1 };
  const chips = PRESETS.map((preset) => {
    const chip = compactAction(preset.name, preset.title);
    chip.dataset.preset = preset.name;
    chip.addEventListener("pointerdown", (event) => event.stopPropagation());
    chip.addEventListener("click", (event) => {
      event.stopPropagation();
      face.points = preset.points.map((point) => [...point]);
      save();
    });
    return chip;
  });
  bar.append(...chips);
  const stage = document.createElement("div");
  stage.className = "ausboss-vcgraph-stage";
  const svg = svgEl("svg");
  stage.append(svg);
  const hint = document.createElement("div");
  hint.className = "ausboss-vcgraph-hint";
  hint.textContent = "Drag a point. Double-click adds one, right-click removes it.";
  root.append(bar, stage, hint);

  const box = () => {
    const width = stage.clientWidth || 300;
    const height = stage.clientHeight || 110;
    return {
      width, height,
      x: (place) => EDGE.left + place * (width - EDGE.left - EDGE.right),
      y: (level) => EDGE.top + (1 - level) * (height - EDGE.top - EDGE.bottom),
      place: (px) => (px - EDGE.left) / Math.max(1, width - EDGE.left - EDGE.right),
      level: (py) => 1 - (py - EDGE.top) / Math.max(1, height - EDGE.top - EDGE.bottom),
    };
  };
  // The classic canvas scales the panel with its zoom: read the pointer in the stage's own pixels.
  const local = (event) => {
    const rect = stage.getBoundingClientRect();
    return {
      x: ((event.clientX - rect.left) / Math.max(1, rect.width)) * stage.clientWidth,
      y: ((event.clientY - rect.top) / Math.max(1, rect.height)) * stage.clientHeight,
    };
  };
  const pointUnder = (spot) => {
    const geo = box();
    let best = -1;
    let bestDistance = GRAB_RADIUS;
    face.points.forEach(([px, py], index) => {
      const distance = Math.hypot(geo.x(px) - spot.x, geo.y(py) - spot.y);
      if (distance <= bestDistance) { best = index; bestDistance = distance; }
    });
    return best;
  };

  function render() {
    const geo = box();
    svg.setAttribute("viewBox", `0 0 ${geo.width} ${geo.height}`);
    svg.replaceChildren();
    svg.append(svgEl("rect", { x: geo.x(0), y: geo.y(1), width: geo.x(1) - geo.x(0), height: geo.y(0) - geo.y(1), fill: "none", stroke: T.rule }));
    for (const step of [0.25, 0.5, 0.75]) {
      svg.append(svgEl("line", { x1: geo.x(step), y1: geo.y(1), x2: geo.x(step), y2: geo.y(0), stroke: T.rule, "stroke-opacity": 0.6 }));
      svg.append(svgEl("line", { x1: geo.x(0), y1: geo.y(step), x2: geo.x(1), y2: geo.y(step), stroke: T.rule, "stroke-opacity": 0.6 }));
    }
    const places = Array.from({ length: SAMPLES + 1 }, (_, i) => i / SAMPLES);
    const levels = curveValues(face.points, places);
    const line = places.map((place, i) => `${i ? "L" : "M"}${geo.x(place).toFixed(1)},${geo.y(levels[i]).toFixed(1)}`).join("");
    svg.append(svgEl("path", { d: `${line}L${geo.x(1)},${geo.y(0)}L${geo.x(0)},${geo.y(0)}Z`, fill: T.brandSoft, stroke: "none" }));
    svg.append(svgEl("path", { d: line, fill: "none", stroke: T.brand, "stroke-width": 2 }));
    const text = (content, attrs) => { const element = svgEl("text", attrs); element.textContent = content; svg.append(element); };
    text(face.top.toFixed(2), { x: EDGE.left - 5, y: geo.y(1) + 4, "text-anchor": "end" });
    text("0", { x: EDGE.left - 5, y: geo.y(0) + 3, "text-anchor": "end" });
    text("start", { x: geo.x(0), y: geo.height - 4 });
    text("end", { x: geo.x(1), y: geo.height - 4, "text-anchor": "end" });
    if (face.hover !== null && !face.drag) {
      const level = curveValues(face.points, [face.hover])[0];
      svg.append(svgEl("line", { x1: geo.x(face.hover), y1: geo.y(1), x2: geo.x(face.hover), y2: geo.y(0), stroke: T.faint, "stroke-dasharray": "3 3" }));
      text(`${Math.round(face.hover * 100)}% in · ${(level * face.top).toFixed(2)}`, { x: geo.x(0.5), y: geo.height - 4, "text-anchor": "middle" });
    }
    for (const [place, level] of face.points) {
      svg.append(svgEl("circle", { cx: geo.x(place), cy: geo.y(level), r: 5, fill: T.ink, stroke: T.well, "stroke-width": 2 }));
    }
    const preset = presetOf(face.points);
    for (const chip of chips) chip.classList.toggle("active", chip.dataset.preset === preset);
  }

  let settledText = null;
  function write() {
    const widget = curveWidget(node);
    if (widget) widget.value = pointsText(face.points);
    render();
  }
  // One undo step per drag: put the old text back, then commit the new one.
  function save() {
    const widget = curveWidget(node);
    const text = pointsText(face.points);
    if (widget) {
      widget.value = settledText ?? widget.value;
      if (widget.value !== text) { commitWidgetValue(node, widget, text, app.canvas); notifyAusbossChange(); }
    }
    settledText = text;
    node.setDirtyCanvas?.(true, true);
    render();
  }

  stage.addEventListener("pointerdown", (event) => {
    if (event.button === 2) {
      const index = pointUnder(local(event));
      if (index > 0 && index < face.points.length - 1) event.stopPropagation();
      return;
    }
    if (event.button !== 0) return;
    event.stopPropagation();
    event.preventDefault();
    const index = pointUnder(local(event));
    if (index < 0) return;
    face.drag = { index, moved: false };
    stage.setPointerCapture(event.pointerId);
    stage.classList.add("dragging");
  });
  stage.addEventListener("pointermove", (event) => {
    const spot = local(event);
    const geo = box();
    if (face.drag) {
      face.drag.moved = true;
      face.points = movePoint(face.points, face.drag.index, geo.place(spot.x), geo.level(spot.y));
      write();
      return;
    }
    const place = geo.place(spot.x);
    face.hover = place >= 0 && place <= 1 ? place : null;
    stage.classList.toggle("on-point", pointUnder(spot) >= 0);
    render();
  });
  const endDrag = (event) => {
    if (!face.drag) return;
    try { stage.releasePointerCapture(event.pointerId); } catch { /* already released */ }
    const moved = face.drag.moved;
    face.drag = null;
    stage.classList.remove("dragging");
    if (moved) save(); else render();
  };
  stage.addEventListener("pointerup", endDrag);
  stage.addEventListener("pointercancel", endDrag);
  stage.addEventListener("pointerleave", () => { if (!face.drag) { face.hover = null; render(); } });
  stage.addEventListener("dblclick", (event) => {
    event.stopPropagation();
    event.preventDefault();
    const spot = local(event);
    if (pointUnder(spot) >= 0) return;
    const geo = box();
    const added = addPoint(face.points, geo.place(spot.x), geo.level(spot.y));
    if (!added) return;
    face.points = added.points;
    save();
  });
  stage.addEventListener("contextmenu", (event) => {
    const index = pointUnder(local(event));
    if (index <= 0 || index >= face.points.length - 1) return;
    event.stopPropagation();
    event.preventDefault();
    face.points = removePoint(face.points, index);
    save();
  });
  if (typeof ResizeObserver === "function") new ResizeObserver(() => render()).observe(stage);

  return {
    element: root,
    // A loaded workflow, an undo or a strength change: read the widgets back.
    sync(values) {
      const top = values?.strength === "custom" ? Number(values?.custom_strength) : ({ light: 0.6, normal: 1, strong: 1.3 })[values?.strength];
      face.top = Number.isFinite(top) ? top : 1;
      if (!face.drag) {
        const raw = curveWidget(node)?.value;
        face.points = parsePoints(raw ?? "");
        settledText = typeof raw === "string" ? raw : pointsText(face.points);
      }
      render();
    },
  };
}
