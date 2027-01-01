// The picture on Crop For Inpaint: green is the mask, the part that gets
// repainted, and the blue area with a dotted edge is the context, what the
// model sees around it. Drag an edge to give it more or less of the picture;
// that sets Context to custom. Picking custom keeps the area as it is.
//
// It lives inside the node's preview panel (js/input_preview/index.js) and
// owns its stage. The picture and the mask come straight from a core Load
// Image, or, for anything else, from the small copies the node's last run
// left in ComfyUI's temp folder (nodes/_crop_view_helpers.py). The maths is
// crop_math.mjs.
//
// Only the four edges of the frame take the pointer. Everywhere else the
// node drags and the wheel zooms, as on the other previews.
import { FONT_UI, RADIUS_XS, THEME as T } from "./theme.mjs";
import { chainCallback, notifyAusbossChange } from "./index.mjs";
import { CONTEXT_CUSTOM, CONTEXT_SHARES, boxesFromAlpha, cropView, customNumbers, namePlace, roomAfterDrag, roomAtStart, shareOf, stageBox } from "./crop_math.mjs";
import { connectionKey, keptQuery, loadPixels, planInput, planPaintedMask } from "./live_sources.mjs";
import { inputLinked, wiredNumber } from "./transform_wired.mjs";
import { commitWidgetValue } from "./widget_card_math.mjs";

const CSS_ID = "ausboss-crop-stage-css";
const CONNECT = "Connect an image and a mask";
const RUN_ONCE = "Run once to see the context";
const NO_MASK = "No mask painted";
const SIDES = ["left", "right", "top", "bottom"];
const INPUTS = ["image", "mask"];
// The settings the frame depends on (VIEW_VALUES in the Python).
export const CROP_VALUES = [
  "context", "context_factor", "context_pixels", "blend_pixels", "output_multiple",
  "target_width", "target_height", "target_megapixels", "mask_grow", "mask_blur",
  "invert_mask", "extend_left", "extend_right", "extend_up", "extend_down", "keep_inside",
];
const GRAB = 14;
// Around the picture, so an edge that lies on its border can be taken hold of.
const PAD = 5;
// Green and blue, like the mask and image dots on the node.
const MASK = "#4fd45c";
const CONTEXT = "#3d9bf5";
const CONTEXT_EDGE = "#7cc0ff";

function ensureCss() {
  if (document.getElementById(CSS_ID)) return;
  const style = document.createElement("style");
  style.id = CSS_ID;
  style.textContent = `
.ausboss-crop-view{display:none;position:absolute;clip-path:inset(-${PAD}px);pointer-events:none}
.ausboss-input-preview-stage.crop-on .ausboss-crop-view{display:block}
.ausboss-input-preview-stage.crop-on>img,.ausboss-input-preview-stage.crop-on>video,.ausboss-input-preview-stage.crop-on>.ausboss-input-preview-hint{display:none!important}
.ausboss-input-preview-stage .ausboss-crop-view img{display:block;position:absolute;inset:auto;margin:0;max-width:none;max-height:none;object-fit:fill}
.ausboss-crop-view [hidden]{display:none!important}
.ausboss-crop-area,.ausboss-crop-mask,.ausboss-crop-bands{position:absolute}
.ausboss-crop-area{background:${CONTEXT};opacity:.4}
.ausboss-crop-mask{background:${MASK};opacity:.55}
.ausboss-crop-bands{background:${MASK};filter:brightness(.6)}
.ausboss-crop-frame{box-sizing:border-box;position:absolute;border:2px dotted ${CONTEXT_EDGE}}
.ausboss-crop-name{position:absolute;padding:0 6px;border-radius:${RADIUS_XS}px;background:#1f6fc0;color:#fff;font:700 10.5px/16px ${FONT_UI};white-space:nowrap;pointer-events:none}
.ausboss-crop-grab{position:absolute;touch-action:none}
.ausboss-crop-grab::after{content:"";position:absolute;inset:0;margin:auto;border-radius:${RADIUS_XS}px;background:${CONTEXT_EDGE}}
.ausboss-crop-grab.left,.ausboss-crop-grab.right{top:0;bottom:0;width:${GRAB}px;cursor:ew-resize}
.ausboss-crop-grab.top,.ausboss-crop-grab.bottom{left:0;right:0;height:${GRAB}px;cursor:ns-resize}
.ausboss-crop-grab.left{left:-${GRAB / 2 + 1}px}.ausboss-crop-grab.right{right:-${GRAB / 2 + 1}px}.ausboss-crop-grab.top{top:-${GRAB / 2 + 1}px}.ausboss-crop-grab.bottom{bottom:-${GRAB / 2 + 1}px}
.ausboss-crop-grab.left::after,.ausboss-crop-grab.right::after{width:5px;height:min(26px,40%)}
.ausboss-crop-grab.top::after,.ausboss-crop-grab.bottom::after{height:5px;width:min(26px,40%)}
.ausboss-crop-view.can-drag .ausboss-crop-grab{pointer-events:auto}
.ausboss-crop-view:not(.can-drag) .ausboss-crop-grab{display:none}
.ausboss-crop-tag{display:none;position:absolute;left:50%;bottom:6px;z-index:4;transform:translateX(-50%);padding:3px 9px;border-radius:999px;background:${T.card};color:${T.inkSoft};font:600 10.5px/1.3 ${FONT_UI};pointer-events:none;white-space:nowrap}
.ausboss-input-preview-stage.crop-on .ausboss-crop-tag:not(:empty){display:block}
.ausboss-crop-size{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:${T.label};font:600 10.5px/${20}px ${FONT_UI};font-variant-numeric:tabular-nums}
`;
  document.head.append(style);
}

const make = (tag, className) => Object.assign(document.createElement(tag), { className });
const widgetOf = (node, name) => node.widgets?.find((widget) => widget?.name === name) ?? null;

// Each setting as the run will use it: the widget's own, or for a wired one
// the number on the wire, or what the last run used.
export function cropValues(node, used = null) {
  const values = {};
  for (const name of CROP_VALUES) {
    values[name] = widgetOf(node, name)?.value;
    if (!inputLinked(node, name)) continue;
    const wired = typeof values[name] === "number" ? wiredNumber(node, name, values[name]) : null;
    if (wired?.known) values[name] = wired.value;
    else if (used && name in used) values[name] = used[name];
  }
  return values;
}

// An edge can be dragged while the numbers it sets are the person's own.
export const canDrag = (node) => !inputLinked(node, "context") && !inputLinked(node, "context_pixels");

// What a drag writes for this much room on every side. A wired Context scale
// keeps its part of the room, and Extra context takes the rest.
export function dragValues(node, crop, values, room) {
  if (!inputLinked(node, "context_factor")) return { context_factor: 1, context_pixels: room, context: CONTEXT_CUSTOM };
  const part = (Math.max(1, Number(values.context_factor) || 1) - 1) / 2;
  const own = Math.round(part * Math.min(crop.box[2], crop.box[3]));
  return { context_pixels: Math.max(0, room - own), context: CONTEXT_CUSTOM };
}

// What picking custom writes: the area `pick` gave, as the person's own
// numbers. `shown` is what the stage last drew, null when it shows nothing.
export function keepValues(node, pick, shown = null) {
  if (!(pick in CONTEXT_SHARES) || inputLinked(node, "context_pixels")) return {};
  const box = shown?.crop.box ?? null;
  const own = customNumbers(pick, box);
  if (!inputLinked(node, "context_factor")) return own;
  if (!box) return {};
  const { context_pixels } = dragValues(node, shown.crop, shown.values, own.context_pixels);
  return { context_pixels };
}

export function mountCropStage(state, hooks) {
  ensureCss();
  const { node, stage, bar, abort } = state;
  const view = make("div", "ausboss-crop-view");
  const picture = make("img", "ausboss-crop-picture");
  const area = make("div", "ausboss-crop-area");
  const mask = make("div", "ausboss-crop-mask");
  const bands = make("div", "ausboss-crop-bands");
  const frame = make("div", "ausboss-crop-frame");
  const name = make("div", "ausboss-crop-name");
  name.textContent = "Context";
  const tag = make("div", "ausboss-crop-tag");
  const size = make("span", "ausboss-crop-size");
  picture.alt = "";
  picture.draggable = false;
  view.append(picture, area, mask, bands, frame, name);
  stage.append(view, tag);
  bar.prepend(size);
  const crop = { state, node, hooks, alive: true, view, picture, area, mask, bands, frame, name, tag, size, boxes: null, loading: "", broken: "", run: null, shown: null, drag: null, raf: 0 };
  state.crop = crop;

  for (const side of SIDES) {
    const grab = make("div", `ausboss-crop-grab ${side}`);
    grab.title = "Drag to give the model more or less of the picture.";
    frame.append(grab);
    watchGrab(crop, grab, side, abort.signal);
  }
  const redraw = () => schedule(crop);
  // Context as it was before the change now coming in.
  const seeContext = () => { crop.context = widgetOf(node, "context")?.value; };
  const pickContext = () => {
    const before = crop.context;
    seeContext();
    // A drag writes its own numbers.
    if (crop.drag || before === crop.context || crop.context !== CONTEXT_CUSTOM) return;
    const shown = widgetOf(node, "preview")?.value === false ? null : crop.shown;
    writeValues(crop, keepValues(node, before, shown));
    node.__ausbossCard?.refresh?.();
  };
  seeContext();
  picture.addEventListener("load", redraw, { signal: abort.signal });
  const watch = () => {
    for (const name of CROP_VALUES) {
      const widget = widgetOf(node, name);
      if (!widget || widget.__ausbossCropWatch) continue;
      widget.__ausbossCropWatch = true;
      if (name === "context") chainCallback(widget, "callback", pickContext);
      chainCallback(widget, "callback", redraw);
    }
  };
  watch();
  chainCallback(node, "onConfigure", () => queueMicrotask(() => { if (crop.alive) { watch(); seeContext(); redraw(); } }));
  if (typeof ResizeObserver === "function") {
    const watcher = new ResizeObserver(redraw);
    watcher.observe(stage);
    abort.signal.addEventListener("abort", () => watcher.disconnect(), { once: true });
  }
  crop.dispose = () => {
    crop.alive = false;
    cancelAnimationFrame(crop.raf);
  };
  return crop;
}

function schedule(crop) {
  if (!crop.alive || crop.raf) return;
  crop.raf = requestAnimationFrame(() => {
    crop.raf = 0;
    if (crop.alive) crop.hooks.refresh();
  });
}

function writeValues(crop, values) {
  for (const [name, value] of Object.entries(values)) {
    const widget = widgetOf(crop.node, name);
    if (widget && widget.value !== value) commitWidgetValue(crop.node, widget, value, crop.hooks.canvas());
  }
}

function watchGrab(crop, grab, side, signal) {
  const across = side === "left" || side === "right";
  grab.addEventListener("pointerdown", (event) => {
    const shown = crop.shown;
    if (event.button !== 0 || !shown?.crop.box) return;
    event.preventDefault();
    event.stopPropagation();
    grab.setPointerCapture?.(event.pointerId);
    crop.drag = {
      side, at: across ? event.clientX : event.clientY,
      start: roomAtStart(shown.crop, shown.values, side),
      // Screen pixels to picture pixels: the graph can be zoomed.
      scale: shown.stage[2] / (crop.view.getBoundingClientRect().width || 1),
      first: true,
    };
  }, { signal });
  grab.addEventListener("pointermove", (event) => {
    const { drag, shown, node } = crop;
    if (!drag || drag.side !== side || !shown?.crop.box) return;
    event.stopPropagation();
    const moved = ((across ? event.clientX : event.clientY) - drag.at) * drag.scale;
    // A click that does not move changes nothing.
    if (drag.first && Math.abs(moved) < 4) return;
    drag.first = false;
    const most = Math.max(shown.crop.width, shown.crop.height, 8);
    const room = roomAfterDrag(drag.start, side, moved, Math.min(4096, Math.ceil(most / 8) * 8));
    writeValues(crop, dragValues(node, shown.crop, shown.values, room));
    node.__ausbossCard?.refresh?.();
    node.setDirtyCanvas?.(true, true);
    schedule(crop);
  }, { signal });
  const end = (event) => {
    if (!crop.drag) return;
    const changed = !crop.drag.first;
    crop.drag = null;
    grab.releasePointerCapture?.(event.pointerId);
    if (changed) notifyAusbossChange();
  };
  grab.addEventListener("pointerup", end, { signal });
  grab.addEventListener("pointercancel", end, { signal });
}

// What the last run left, while the wiring and the files are still the ones
// it had. A record seen for the first time belongs to them as they are now.
function keptRun(crop, sources) {
  const record = crop.hooks.record();
  const view = record?.ausboss_crop_view?.[0];
  const query = view ? keptQuery(record, "image") : null;
  if (!query) {
    crop.run = null;
    return null;
  }
  if (crop.run?.record !== record) crop.run = { record, sources };
  return crop.run.sources === sources ? { view, query, painted: keptQuery(record, "painted") } : null;
}

function say(crop, text) {
  const { stage, hint } = crop.state;
  stage.classList.remove("crop-on", "show-image", "show-video", "show-grid");
  hint.textContent = text;
  crop.size.textContent = "";
  crop.shown = null;
}

const setSource = (img, url) => {
  if (img.getAttribute("src") === url) return;
  if (url) img.src = url;
  else img.removeAttribute("src");
};

// The painted part of a Load Image's file as a picture that is solid where
// it is painted, at most 1200 px long: the page colours through it.
function paintedUrl({ w, h, data }) {
  const canvas = document.createElement("canvas");
  const scale = Math.min(1, 1200 / Math.max(w, h));
  canvas.width = Math.max(1, Math.round(w * scale));
  canvas.height = Math.max(1, Math.round(h * scale));
  const image = new ImageData(canvas.width, canvas.height);
  for (let y = 0; y < canvas.height; y += 1) {
    const sy = Math.min(h - 1, Math.floor((y + 0.5) / scale));
    for (let x = 0; x < canvas.width; x += 1) {
      const sx = Math.min(w - 1, Math.floor((x + 0.5) / scale));
      image.data[(y * canvas.width + x) * 4 + 3] = 255 - data[(sy * w + sx) * 4 + 3];
    }
  }
  canvas.getContext("2d").putImageData(image, 0, 0);
  return canvas.toDataURL("image/png");
}

// The mask painted on a Load Image, read from its file once.
async function readPainted(crop, key, url) {
  crop.loading = key;
  try {
    const pixels = await loadPixels(url);
    if (!crop.alive || crop.loading !== key) return;
    crop.boxes = { key, width: pixels.w, height: pixels.h, painted: paintedUrl(pixels), ...boxesFromAlpha(pixels) };
  } catch {
    // A browser that hides pixels from the page: the last run knows too.
    if (crop.alive && crop.loading === key) crop.broken = key;
  } finally {
    if (crop.loading === key) crop.loading = "";
  }
  if (crop.alive) crop.hooks.refresh();
}

// The panel's refresh calls this; the stage is always the crop's.
export function showCrop(state) {
  const crop = state.crop;
  const { node, hooks } = crop;
  if (crop.drag && !canDrag(node)) crop.drag = null;
  const image = planInput(node, "image");
  const mask = planPaintedMask(node, "mask");
  if (image.state === "none" || mask.state === "none") return say(crop, CONNECT);
  const sources = `${connectionKey(node, INPUTS)}|${image.key}|${mask.key}`;
  const direct = image.state === "direct" && mask.state === "direct" && image.key === mask.key && crop.broken !== mask.key;
  const run = keptRun(crop, sources);
  // The file as colour only: Load Image hands its see-through part to the mask.
  const file = image.state === "direct" ? hooks.viewUrl(`${image.query}&channel=rgb`) : "";
  let view = null;
  if (direct) {
    if (crop.boxes?.key !== mask.key) {
      if (crop.loading !== mask.key) readPainted(crop, mask.key, hooks.viewUrl(mask.query));
      return undefined; // what is on the stage stays until the file is read
    }
    view = crop.boxes;
  } else if (run) {
    view = run.view;
  }
  setSource(crop.picture, file || (run ? hooks.viewUrl(run.query) : ""));
  if (!view && !file) return say(crop, RUN_ONCE);
  const painted = direct ? view.painted : run?.painted ? hooks.viewUrl(run.painted) : "";
  return draw(crop, view, run?.view.used ?? null, direct, painted);
}

function place(element, [x, y, w, h], from, scale) {
  element.style.left = `${(x - from[0]) * scale}px`;
  element.style.top = `${(y - from[1]) * scale}px`;
  element.style.width = `${w * scale}px`;
  element.style.height = `${h * scale}px`;
}

const SOLID = "linear-gradient(#000 0 0)";

// Show an element only through the painted part, or (`out`) everywhere but
// there. `box` is the painted picture's place, `own` the element's.
function cutTo(element, url, out, box, own, scale) {
  const style = element.style;
  const image = `url("${url}")`;
  style.maskImage = out ? `${image},${SOLID}` : image;
  style.maskRepeat = "no-repeat";
  style.maskPosition = `${(box[0] - own[0]) * scale}px ${(box[1] - own[1]) * scale}px,0 0`;
  style.maskSize = `${box[2] * scale}px ${box[3] * scale}px,100% 100%`;
  style.maskComposite = out ? "exclude" : "add";
}

function draw(crop, view, used, direct, painted) {
  const { node, state, picture } = crop;
  const { stage } = state;
  const width = view?.width ?? picture.naturalWidth;
  const height = view?.height ?? picture.naturalHeight;
  // A Load Image file that has not loaded yet: its load event comes back here.
  if (!(width > 0 && height > 0)) return undefined;
  const values = cropValues(node, used);
  const found = view ? cropView(view, values) : null;
  // Load Image with nothing painted sends a blank stand-in, which stops the run.
  const unpainted = direct && !view.box;
  const outlined = Boolean(found) && !unpainted;
  const from = outlined ? stageBox(found) : [0, 0, width, height];
  const roomW = stage.clientWidth;
  const roomH = stage.clientHeight;
  if (!(roomW > 0 && roomH > 0)) return undefined;
  const scale = Math.min((roomW - 2 * PAD) / from[2], (roomH - 2 * PAD) / from[3]);
  crop.view.style.width = `${from[2] * scale}px`;
  crop.view.style.height = `${from[3] * scale}px`;
  crop.view.style.left = `${(roomW - from[2] * scale) / 2}px`;
  crop.view.style.top = `${(roomH - from[3] * scale) / 2}px`;
  const at = [outlined ? found.left : 0, outlined ? found.up : 0, width, height];
  for (const element of [picture, crop.mask]) place(element, at, from, scale);
  const invert = Boolean(values.invert_mask);
  crop.frame.hidden = !outlined;
  crop.name.hidden = !outlined;
  crop.area.hidden = !outlined || !painted;
  crop.mask.hidden = !outlined || !painted;
  // Extend's new space is always painted.
  const grown = outlined && (found.width > width || found.height > height);
  crop.bands.hidden = !grown;
  if (outlined) {
    for (const element of [crop.frame, crop.area]) place(element, found.rect, from, scale);
    const [x, y, w, h] = found.rect;
    const [left, top] = namePlace([(x - from[0]) * scale, (y - from[1]) * scale, w * scale, h * scale], from[2] * scale, from[3] * scale);
    crop.name.style.left = `${left}px`;
    crop.name.style.top = `${top}px`;
    if (painted) {
      cutTo(crop.area, painted, !invert, at, found.rect, scale);
      cutTo(crop.mask, painted, invert, at, at, scale);
    }
  }
  if (grown) {
    const whole = [0, 0, found.width, found.height];
    place(crop.bands, whole, from, scale);
    crop.bands.style.maskImage = `${SOLID},${SOLID}`;
    crop.bands.style.maskRepeat = "no-repeat";
    crop.bands.style.maskPosition = `${at[0] * scale}px ${at[1] * scale}px,0 0`;
    crop.bands.style.maskSize = `${at[2] * scale}px ${at[3] * scale}px,100% 100%`;
    crop.bands.style.maskComposite = "exclude";
  }
  crop.view.classList.toggle("can-drag", outlined && Boolean(found.box) && canDrag(node));
  crop.tag.textContent = unpainted ? NO_MASK : found ? "" : RUN_ONCE;
  crop.size.textContent = outlined ? `Context ${shareOf(found)}% · ${found.size[0]} × ${found.size[1]}` : "";
  crop.size.title = outlined ? "How much of your picture the model gets, and the size it gets it at." : "";
  crop.shown = outlined ? { crop: found, values, stage: from } : null;
  stage.classList.remove("show-image", "show-video", "show-grid");
  stage.classList.add("crop-on");
  return undefined;
}
