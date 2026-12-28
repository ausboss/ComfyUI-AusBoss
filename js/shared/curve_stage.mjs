// The curve itself: the box with the line, its points and the mouse. Strength
// Curve shows it on its node and LoRA Loader in a row's popup, so a curve is
// drawn and edited the same way in both.
//
//   makeCurveStage({ points, minHeight, range, onEdit, onSettle, onRender, signal })
//
// range() gives the strengths at the bottom and the top of the box. onEdit
// runs at every move of a drag, onSettle once when a change is done, and
// onRender after each drawing. `stage.points` and `stage.selected` may be
// set from outside, followed by stage.render().

import {
  addPoint, curveValues, movePoint, removePoint, strengthOf, tagPlace,
} from "./strength_curve_math.mjs";
import { FONT_UI, RADIUS_CONTROL, THEME as T } from "./theme.mjs";

const CSS_ID = "ausboss-curve-stage-css";
// Room around the box inside the stage: the strengths on the left, start
// and end underneath.
const EDGE = { left: 34, right: 10, top: 10, bottom: 18 };
const GRAB_RADIUS = 9;
const SAMPLES = 120;
const SVG = "http://www.w3.org/2000/svg";

function ensureCss() {
  if (document.getElementById(CSS_ID)) return;
  const style = document.createElement("style");
  style.id = CSS_ID;
  style.textContent = `
.ausboss-curve-stage{position:relative;flex:1 1 auto;border-radius:${RADIUS_CONTROL}px;background:${T.well};overflow:hidden;cursor:crosshair;touch-action:none;pointer-events:auto}
.ausboss-curve-stage svg{position:absolute;inset:0;width:100%;height:100%;display:block}
.ausboss-curve-stage svg text{font:10px ${FONT_UI};fill:${T.faint}}
.ausboss-curve-stage svg .readout{fill:${T.ink}}
.ausboss-curve-stage.on-point{cursor:grab}
.ausboss-curve-stage.dragging{cursor:grabbing}
`;
  document.head.append(style);
}

const svgEl = (name, attrs = {}) => {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, String(value));
  return element;
};

export function makeCurveStage({ points, minHeight, range, onEdit, onSettle, onRender, signal }) {
  ensureCss();
  const stage = document.createElement("div");
  stage.className = "ausboss-curve-stage";
  stage.style.minHeight = `${minHeight}px`;
  const svg = svgEl("svg");
  stage.append(svg);
  const face = { root: stage, points, selected: 0, hover: null, drag: null, alive: true };

  // The box inside the stage, in the stage's own pixels.
  const box = () => {
    const width = stage.clientWidth || 300;
    const height = stage.clientHeight || minHeight;
    return {
      width, height,
      x: (place) => EDGE.left + place * (width - EDGE.left - EDGE.right),
      y: (level) => EDGE.top + (1 - level) * (height - EDGE.top - EDGE.bottom),
      place: (px) => (px - EDGE.left) / Math.max(1, width - EDGE.left - EDGE.right),
      level: (py) => 1 - (py - EDGE.top) / Math.max(1, height - EDGE.top - EDGE.bottom),
    };
  };
  // A pointer on the page in the stage's pixels. The classic canvas scales
  // the panel with its zoom, so the screen box and the stage's own size differ.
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
    if (!face.alive) return;
    const geo = box();
    const { low, high } = range();
    svg.setAttribute("viewBox", `0 0 ${geo.width} ${geo.height}`);
    svg.replaceChildren();
    svg.append(svgEl("rect", { x: geo.x(0), y: geo.y(1), width: geo.x(1) - geo.x(0), height: geo.y(0) - geo.y(1), fill: "none", stroke: T.rule }));
    for (const step of [0.25, 0.5, 0.75]) {
      svg.append(svgEl("line", { x1: geo.x(step), y1: geo.y(1), x2: geo.x(step), y2: geo.y(0), stroke: "#23282b" }));
      svg.append(svgEl("line", { x1: geo.x(0), y1: geo.y(step), x2: geo.x(1), y2: geo.y(step), stroke: "#23282b" }));
    }
    const places = Array.from({ length: SAMPLES + 1 }, (_, i) => i / SAMPLES);
    const levels = curveValues(face.points, places);
    const line = places.map((place, i) => `${i ? "L" : "M"}${geo.x(place).toFixed(1)},${geo.y(levels[i]).toFixed(1)}`).join("");
    svg.append(svgEl("path", { d: `${line}L${geo.x(1)},${geo.y(0)}L${geo.x(0)},${geo.y(0)}Z`, fill: T.brandSoft, stroke: "none" }));
    svg.append(svgEl("path", { d: line, fill: "none", stroke: T.brand, "stroke-width": 2 }));
    const text = (content, attrs) => {
      const element = svgEl("text", attrs);
      element.textContent = content;
      svg.append(element);
      return element;
    };
    text(high.toFixed(2), { x: EDGE.left - 5, y: geo.y(1) + 4, "text-anchor": "end" });
    text(low.toFixed(2), { x: EDGE.left - 5, y: geo.y(0) + 3, "text-anchor": "end" });
    text("start", { x: geo.x(0), y: geo.height - 5 });
    text("end", { x: geo.x(1), y: geo.height - 5, "text-anchor": "end" });
    if (face.hover !== null && !face.drag) {
      const place = face.hover;
      const level = curveValues(face.points, [place])[0];
      svg.append(svgEl("line", { x1: geo.x(place), y1: geo.y(1), x2: geo.x(place), y2: geo.y(0), stroke: T.faint, "stroke-dasharray": "3 3" }));
      const label = `${Math.round(place * 100)}% · ${strengthOf(level, low, high).toFixed(2)}`;
      const width = label.length * 6 + 12;
      // Beside the spot, on a side that leaves every point and its value in view.
      const { left, top } = tagPlace({
        x: geo.x(place), y: geo.y(level), width, height: 17,
        box: { left: geo.x(0), top: geo.y(1), right: geo.x(1), bottom: geo.y(0) },
        points: face.points.map(([px, py]) => [geo.x(px), geo.y(py)]),
      });
      svg.append(svgEl("rect", { x: left, y: top, width, height: 17, rx: 4, fill: T.fill }));
      text(label, { x: left + width / 2, y: top + 12, "text-anchor": "middle", class: "readout" });
    }
    face.points.forEach(([place, level], index) => {
      const picked = index === face.selected;
      svg.append(svgEl("circle", {
        cx: geo.x(place), cy: geo.y(level), r: picked ? 6 : 5,
        fill: picked ? T.brand : T.ink, stroke: picked ? T.ink : T.well, "stroke-width": 2,
      }));
    });
    onRender?.();
  }
  face.render = render;

  stage.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    event.stopPropagation();
    event.preventDefault();
    const index = pointUnder(local(event));
    if (index < 0) return;
    face.selected = index;
    face.drag = { pointerId: event.pointerId, moved: false };
    stage.setPointerCapture(event.pointerId);
    stage.classList.add("dragging");
    render();
  }, { signal });
  stage.addEventListener("pointermove", (event) => {
    const spot = local(event);
    const geo = box();
    if (face.drag) {
      face.drag.moved = true;
      face.points = movePoint(face.points, face.selected, geo.place(spot.x), geo.level(spot.y));
      render();
      onEdit?.();
      return;
    }
    const place = geo.place(spot.x);
    face.hover = place >= 0 && place <= 1 ? place : null;
    stage.classList.toggle("on-point", pointUnder(spot) >= 0);
    render();
  }, { signal });
  const endDrag = (event) => {
    if (!face.drag) return;
    try { stage.releasePointerCapture(event.pointerId); } catch { /* already released */ }
    const moved = face.drag.moved;
    face.drag = null;
    stage.classList.remove("dragging");
    render();
    if (moved) onSettle?.();
  };
  stage.addEventListener("pointerup", endDrag, { signal });
  stage.addEventListener("pointercancel", endDrag, { signal });
  stage.addEventListener("pointerleave", () => {
    if (face.drag) return;
    face.hover = null;
    render();
  }, { signal });
  stage.addEventListener("dblclick", (event) => {
    event.stopPropagation();
    event.preventDefault();
    const spot = local(event);
    if (pointUnder(spot) >= 0) return;
    const geo = box();
    const added = addPoint(face.points, geo.place(spot.x), geo.level(spot.y));
    if (!added) return;
    face.points = added.points;
    face.selected = added.index;
    render();
    onSettle?.();
  }, { signal });
  stage.addEventListener("contextmenu", (event) => {
    const index = pointUnder(local(event));
    if (index <= 0 || index >= face.points.length - 1) return;
    event.stopPropagation();
    event.preventDefault();
    face.points = removePoint(face.points, index);
    face.selected = index - 1;
    render();
    onSettle?.();
  }, { signal });
  // LiteGraph opens the node's menu on the pointerdown of a right click;
  // one on a point is the point's own.
  stage.addEventListener("pointerdown", (event) => {
    if (event.button !== 2) return;
    const index = pointUnder(local(event));
    if (index > 0 && index < face.points.length - 1) event.stopPropagation();
  }, { signal });

  const resize = typeof ResizeObserver === "function" ? new ResizeObserver(() => render()) : null;
  resize?.observe(stage);

  face.destroy = () => {
    face.alive = false;
    resize?.disconnect();
  };
  return face;
}
