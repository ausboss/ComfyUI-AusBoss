// Upscale 🆎. The card (js/widget_cards) shows the settings; this file keeps
// the VAE in step with the picked upscaler and draws the Compare section
// under the card.
//
// Compare costs nothing while it is closed: the panel is then one row, with
// no stage and no picture on the page. Open, only the tab on show loads its
// preview (and the input, for the views that show it); moving the wipe
// line only moves a clip; 1:1 asks the server for the patch under the
// pointer. Closing drops every picture and sets `compare` off.
import { api } from "../../../scripts/api.js";
import { app } from "../../../scripts/app.js";
import { chainCallback, keepDomWidgetWidthAuto, notifyAusbossChange } from "../shared/index.mjs";
import { compareBadges, compareClip, slideFraction } from "../shared/compare.mjs";
import { WIDGET_FRAME, fillNodeHeight } from "../shared/panel_layout.mjs";
import { HINT_TYPE } from "../shared/panel_controls.mjs";
import { isForeignRun, outputKey } from "../shared/prompt_scope.mjs";
import { makeSlideSwitch } from "../shared/slide_switch.mjs";
import { FONT_UI, RADIUS_CONTROL, RADIUS_XS, THEME as T } from "../shared/theme.mjs";
import { mediaViewQuery } from "../shared/video_preview.mjs";
import { commitWidgetValue, comboValues } from "../shared/widget_card_math.mjs";
import { defaultVae, methodOf, parseCompareWith, resolveTicks, serializeCompareWith, tickRows, vaeFits } from "../shared/upscale_choices.mjs";
import {
  VIEWS, defaultTicks, orderTabs, panPatch, patchRequest, pickTab, tabMeta, tabName, tabsFromMessage, visibleTab,
} from "../shared/upscale_compare.mjs";

const NODE_CLASS = "AUSBOSS_NODES_Upscale";
const PANEL_WIDGET = "ausboss_upscale_compare";
const VIEW_PROPERTY = "ausboss_upscale_view";
const CSS_ID = "ausboss-upscale-css-v2";

const MIN_WIDTH = 320;
const PAD_TOP = 2;
const PAD_BOTTOM = 6;
const GAP = 6;
const DISCLOSURE_HEIGHT = 24;
const TICK_HEIGHT = 20;
const TICKS_SHOWN = 4;
const TABS_HEIGHT = 38;
const STAGE_MIN = 150;
const FOOTER_HEIGHT = 24;
// How much taller than its floor a node grows when Compare opens, so the
// stage starts at a useful size.
const OPEN_EXTRA = 110;
const PAN_SETTLE_MS = 120;
const CLICK_SLOP = 4;
const BADGE_WIDTH = 22;

const ICONS = {
  result: `<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><rect x="2" y="2" width="10" height="10" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>`,
  wipe: `<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><rect x="2" y="2" width="10" height="10" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M7 0.5v13" stroke="currentColor" stroke-width="1.4"/></svg>`,
  side: `<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><rect x="0.8" y="3.5" width="5.4" height="7" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.3"/><rect x="7.8" y="3.5" width="5.4" height="7" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.3"/></svg>`,
};
const VIEW_TITLES = {
  result: "Result: the upscaled picture alone",
  wipe: "A/B: your picture (A) and the result (B) in one frame; move the pointer to wipe between them",
  side: "Side by side: your picture (A) next to the result (B)",
};
const VIEW_LABELS = { result: "Result", wipe: "A/B", side: "Side by side" };

function ensureCss() {
  if (document.getElementById(CSS_ID)) return;
  const style = document.createElement("style");
  style.id = CSS_ID;
  style.textContent = `
.ausboss-upscale{box-sizing:border-box;width:100%;height:100%;display:flex;flex-direction:column;gap:${GAP}px;padding:${PAD_TOP}px 6px ${PAD_BOTTOM}px;overflow:hidden;color:${T.inkSoft};font:11px/1.3 ${FONT_UI};}
.ausboss-upscale *{box-sizing:border-box;}
.ausboss-upscale-head{flex:none;display:flex;align-items:center;gap:6px;width:100%;height:${DISCLOSURE_HEIGHT}px;margin:0;padding:0 4px;border:0;border-radius:${RADIUS_CONTROL}px;background:transparent;color:${T.faint};font:600 10px/1 ${FONT_UI};letter-spacing:.1em;text-transform:uppercase;text-align:left;cursor:pointer;pointer-events:auto;}
.ausboss-upscale-head:hover{color:${T.inkHover};}
.ausboss-upscale-head .glyph{display:inline-block;width:10px;transition:transform .12s;}
.ausboss-upscale.open .ausboss-upscale-head .glyph{transform:rotate(90deg);}
.ausboss-upscale-head .hint{margin-left:auto;${HINT_TYPE}letter-spacing:0;text-transform:none;}
.ausboss-upscale-head:focus-visible{outline:1px solid ${T.brand};outline-offset:1px;}
.ausboss-upscale-body{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;gap:${GAP}px;}
.ausboss-upscale-ticks{flex:none;display:flex;flex-direction:column;gap:0;max-height:${TICKS_SHOWN * TICK_HEIGHT + 4}px;padding:2px 0;overflow-y:auto;overflow-x:hidden;border-radius:${RADIUS_XS}px;background:${T.card};}
.ausboss-upscale-tick{flex:none;display:flex;align-items:center;gap:7px;height:${TICK_HEIGHT}px;margin:0;padding:0 6px;border:0;background:transparent;color:${T.label};font:500 11px/1 ${FONT_UI};text-align:left;cursor:pointer;pointer-events:auto;}
.ausboss-upscale-tick:hover:enabled{color:${T.inkHover};}
.ausboss-upscale-tick:disabled{cursor:default;}
.ausboss-upscale-tick .box{flex:none;width:12px;height:12px;border-radius:3px;background:${T.fill};display:flex;align-items:center;justify-content:center;}
.ausboss-upscale-tick.on .box{background:${T.brand};}
.ausboss-upscale-tick.on .box::after{content:"";width:6px;height:3px;margin-top:-2px;border-left:1.5px solid ${T.onBrand};border-bottom:1.5px solid ${T.onBrand};transform:rotate(-45deg);}
.ausboss-upscale-tick.on{color:${T.ink};}
.ausboss-upscale-tick .name{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.ausboss-upscale-tick .kind{flex:none;${HINT_TYPE}}
.ausboss-upscale-tick.missing .name{color:${T.faint};}
.ausboss-upscale-tick.missing .kind{color:${T.warn};}
.ausboss-upscale-tabs{flex:none;display:flex;gap:4px;height:${TABS_HEIGHT}px;overflow-x:auto;overflow-y:hidden;scrollbar-width:thin;}
.ausboss-upscale-tabs:empty{display:none;}
.ausboss-upscale-tab{flex:1 1 0;min-width:72px;height:${TABS_HEIGHT - 4}px;display:flex;flex-direction:column;justify-content:center;gap:3px;margin:0;padding:0 8px;border:1px solid transparent;border-radius:${RADIUS_CONTROL}px;background:${T.fill};color:${T.inkSoft};text-align:left;cursor:pointer;pointer-events:auto;}
.ausboss-upscale-tab:hover{background:${T.fillHover};}
.ausboss-upscale-tab.on{background:${T.brandSoft};border-color:${T.brand};}
.ausboss-upscale-tab .name{font:600 11px/1 ${FONT_UI};overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.ausboss-upscale-tab.on .name{color:${T.brandInk};}
.ausboss-upscale-tab .meta{${HINT_TYPE}overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.ausboss-upscale-tab.skipped .meta{color:${T.warn};}
.ausboss-upscale-tab.skipped .name{color:${T.faint};}
.ausboss-upscale-stage{position:relative;flex:1 1 auto;min-height:0;overflow:hidden;border-radius:${RADIUS_CONTROL}px;background:${T.well};touch-action:none;cursor:zoom-in;}
.ausboss-upscale-stage.zoomed{cursor:grab;}
.ausboss-upscale-stage.panning{cursor:grabbing;}
.ausboss-upscale-layer{position:absolute;inset:0;overflow:hidden;}
.ausboss-upscale-stage.side .ausboss-upscale-layer.a{right:calc(50% + 2px);}
.ausboss-upscale-stage.side .ausboss-upscale-layer.b{left:calc(50% + 2px);}
.ausboss-upscale-layer img{position:absolute;user-select:none;-webkit-user-drag:none;pointer-events:none;}
.ausboss-upscale-layer img.fit{inset:0;width:100%;height:100%;object-fit:contain;}
.ausboss-upscale-layer img.patch{left:50%;top:50%;max-width:none;max-height:none;image-rendering:pixelated;}
.ausboss-upscale-layer img:not([src]){display:none;}
.ausboss-upscale-seam{position:absolute;top:0;bottom:0;z-index:2;width:1px;margin-left:-0.5px;background:${T.brand};box-shadow:0 0 4px rgba(0,180,170,.55);pointer-events:none;}
.ausboss-upscale-badge{position:absolute;top:7px;z-index:3;width:${BADGE_WIDTH}px;height:22px;border-radius:${RADIUS_XS}px;background:rgba(0,0,0,.7);color:${T.inkSoft};font:600 11px/22px ${FONT_UI};text-align:center;pointer-events:none;}
.ausboss-upscale-badge[hidden]{display:none;}
.ausboss-upscale-status{position:absolute;left:50%;top:50%;z-index:4;max-width:86%;transform:translate(-50%,-50%);color:${T.faint};text-align:center;pointer-events:none;}
.ausboss-upscale-status:empty{display:none;}
.ausboss-upscale-foot{flex:none;display:flex;align-items:center;gap:8px;height:${FOOTER_HEIGHT}px;}
.ausboss-upscale-caption{flex:1;min-width:0;${HINT_TYPE}overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.ausboss-upscale-foot .ausboss-slide{width:102px;}
`;
  document.head.appendChild(style);
}

const findWidget = (node, name) => node.widgets?.find((widget) => widget.name === name);
const el = (tag, className = "", text = "") => {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
};

function vaeList(widget) {
  const values = widget?.options?.values;
  const list = typeof values === "function" ? values(widget) : values;
  return Array.isArray(list) ? list : [];
}

// Give the VAE row the upscaler's own VAE when the one it holds does not
// suit it. True when the VAE changed.
function suitVae(node, choice) {
  const vae = findWidget(node, "vae");
  if (!vae) return false;
  const all = vaeList(vae);
  if (vaeFits(choice, vae.value, all)) return false;
  const next = defaultVae(choice, all);
  if (!next || next === vae.value) return false;
  commitWidgetValue(node, vae, next, app.canvas);
  return true;
}

// A switch to an upscaler that the current VAE does not suit takes that
// upscaler's own VAE, and the Compare section shows that upscaler's tab.
// Loading a workflow runs no callback, so a saved VAE is never changed.
function followUpscaler(node) {
  const upscaler = findWidget(node, "upscaler");
  if (!upscaler || upscaler.__ausbossFollowsVae) return;
  upscaler.__ausbossFollowsVae = true;
  chainCallback(upscaler, "callback", function (value) {
    // One undo step with the switch itself (the record waits a moment).
    if (suitVae(node, value)) notifyAusbossChange();
    node.__ausbossUpscale?.sync();
  });
}

const getView = (node) => (VIEWS.includes(node.properties?.[VIEW_PROPERTY]) ? node.properties[VIEW_PROPERTY] : "result");
const isOpen = (node) => Boolean(findWidget(node, "compare")?.value);
const upscalerChoices = (node) => comboValues(findWidget(node, "upscaler")).filter((choice) => methodOf(choice));
const ticked = (node) => parseCompareWith(findWidget(node, "compare_with")?.value);

function setWidget(node, name, value) {
  const widget = findWidget(node, name);
  if (!widget || widget.value === value) return;
  commitWidgetValue(node, widget, value, app.canvas);
  notifyAusbossChange();
  node.__ausbossCard?.refresh?.();
  node.setDirtyCanvas?.(true, true);
}

// The panel's floor: one row while closed; open, the ticks, the tabs once
// a run has made some, a stage and the footer.
function panelFloor(state) {
  if (!state || !isOpen(state.node)) return PAD_TOP + DISCLOSURE_HEIGHT + PAD_BOTTOM + WIDGET_FRAME;
  const ticks = Math.min(TICKS_SHOWN, Math.max(1, upscalerChoices(state.node).length)) * TICK_HEIGHT + 4;
  const tabs = state.data?.tabs?.length ? TABS_HEIGHT + GAP : 0;
  return PAD_TOP + DISCLOSURE_HEIGHT + GAP + ticks + GAP + tabs + STAGE_MIN + GAP + FOOTER_HEIGHT + PAD_BOTTOM + WIDGET_FRAME;
}

// ---- the open section --------------------------------------------------------

function buildBody(state) {
  const { node } = state;
  const abort = new AbortController();
  const signal = abort.signal;
  const body = el("div", "ausboss-upscale-body");
  const ticks = el("div", "ausboss-upscale-ticks");
  ticks.setAttribute("role", "group");
  ticks.setAttribute("aria-label", "Upscalers to compare");
  const tabs = el("div", "ausboss-upscale-tabs");
  tabs.setAttribute("role", "tablist");
  const stage = el("div", "ausboss-upscale-stage");
  const layerB = el("div", "ausboss-upscale-layer b");
  const layerA = el("div", "ausboss-upscale-layer a");
  const fitB = el("img", "fit");
  const fitA = el("img", "fit");
  const patchB = el("img", "patch");
  const patchA = el("img", "patch");
  for (const img of [fitA, fitB, patchA, patchB]) { img.alt = ""; img.draggable = false; img.decoding = "async"; }
  layerB.append(fitB, patchB);
  layerA.append(fitA, patchA);
  const seam = el("div", "ausboss-upscale-seam");
  const badgeA = el("div", "ausboss-upscale-badge", "A");
  const badgeB = el("div", "ausboss-upscale-badge", "B");
  const status = el("div", "ausboss-upscale-status");
  stage.append(layerB, layerA, seam, badgeA, badgeB, status);
  const foot = el("div", "ausboss-upscale-foot");
  const caption = el("div", "ausboss-upscale-caption");
  const viewSwitch = makeSlideSwitch({
    label: "How the result is shown",
    options: VIEWS.map((value) => ({ value, label: VIEW_LABELS[value], title: VIEW_TITLES[value], icon: ICONS[value] })),
    value: getView(node),
    signal,
    onChange: (value) => setView(state, value),
  });
  foot.append(caption, viewSwitch.root);
  body.append(ticks, tabs, stage, foot);
  for (const part of [ticks, tabs, foot]) part.addEventListener("pointerdown", (event) => event.stopPropagation(), { signal });
  Object.assign(state, {
    body, abort, ticks, tabs, stage, layerA, layerB, fitA, fitB, patchA, patchB, seam, badgeA, badgeB, status, caption, viewSwitch,
    blobs: { a: null, b: null }, zoom: null, press: null, fraction: 0.5,
  });
  wireStage(state, signal);
  const seen = new ResizeObserver(() => { applyClip(state); if (state.zoom) refetchZoom(state); });
  seen.observe(stage);
  signal.addEventListener("abort", () => seen.disconnect());
  return body;
}

function renderTicks(state) {
  const { node, ticks } = state;
  if (!ticks) return;
  const picked = findWidget(node, "upscaler")?.value;
  const installed = upscalerChoices(node);
  const saved = ticked(node);
  const list = resolveTicks(installed, saved);
  if (serializeCompareWith(list) !== serializeCompareWith(saved)) setWidget(node, "compare_with", serializeCompareWith(list));
  ticks.textContent = "";
  for (const { choice, missing } of tickRows(installed, list)) {
    const isPicked = choice === picked;
    const on = isPicked || list.includes(choice);
    const button = el("button", `ausboss-upscale-tick${on ? " on" : ""}${missing ? " missing" : ""}`);
    button.type = "button";
    button.title = isPicked ? `${choice}\nThe picked upscaler always runs.`
      : missing ? `${choice}\nNot installed here. Untick it to drop its tab.` : choice;
    button.disabled = isPicked;
    button.setAttribute("role", "checkbox");
    button.setAttribute("aria-checked", String(on));
    // The file as the list names it (two copies in different folders stay
    // apart); the kind, or "picked", beside it.
    const file = choice.slice(choice.indexOf(" · ") + 3).replace(/\.[^./\\]+$/, "");
    button.append(el("span", "box"), el("span", "name", file), el("span", "kind", isPicked ? "picked" : missing ? "not here" : choice.slice(0, choice.indexOf(" · "))));
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const now = ticked(node);
      const next = now.includes(choice) ? now.filter((item) => item !== choice) : [...now, choice];
      setWidget(node, "compare_with", serializeCompareWith(next));
      sync(state);
    }, { signal: state.abort.signal });
    ticks.append(button);
  }
}

const orderedTabs = (state) => (state.data ? orderTabs(state.data.tabs, ticked(state.node)) : []);

function renderTabs(state) {
  const { node, tabs } = state;
  if (!tabs) return;
  tabs.textContent = "";
  const list = orderedTabs(state);
  const shown = visibleTab(list, findWidget(node, "upscaler")?.value);
  list.forEach((tab, at) => {
    const button = el("button", `ausboss-upscale-tab${at === shown ? " on" : ""}${tab.skipped ? " skipped" : ""}`);
    button.type = "button";
    button.setAttribute("role", "tab");
    button.setAttribute("aria-selected", String(at === shown));
    button.title = tab.skipped ? `${tab.choice}\nSkipped: ${tab.skipped}` : `${tab.choice}\nPick this tab to make it the node's output.`;
    button.append(el("span", "name", tabName(tab.choice)), el("span", "meta", tabMeta(tab)));
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const choice = pickTab(at, list);
      if (!choice) return;
      setWidget(node, "upscaler", choice);
      sync(state);
    }, { signal: state.abort.signal });
    tabs.append(button);
  });
}

// One address per preview, made once: a tab shown again comes from the
// browser's cache instead of the server.
function previewUrl(state, ref) {
  if (!ref?.filename) return "";
  const key = `${ref.type}/${ref.subfolder}/${ref.filename}`;
  let url = state.urls.get(key);
  if (!url) {
    url = api.apiURL(`/view?${mediaViewQuery(ref, "temp")}`);
    state.urls.set(key, url);
  }
  return url;
}

// Give an <img> its picture, or take it away. A src only changes when it
// differs, so a sync never reloads what is already up.
function setSrc(img, url) {
  if (!img) return;
  if (!url) { if (img.hasAttribute("src")) img.removeAttribute("src"); return; }
  if (img.getAttribute("src") !== url) img.src = url;
}

function currentTab(state) {
  const list = orderedTabs(state);
  return list[visibleTab(list, findWidget(state.node, "upscaler")?.value)] ?? null;
}

const showsA = (view) => view !== "result";

function applyClip(state) {
  if (!state.stage) return;
  const view = getView(state.node);
  const tab = currentTab(state);
  const hasA = showsA(view) && Boolean(tab?.preview && !tab.skipped);
  if (view === "wipe" && hasA) {
    const { clipPath, seamLeft, seamVisible, showA, showB } = compareClip(state.fraction);
    state.layerA.style.clipPath = clipPath;
    state.layerA.style.visibility = showA ? "" : "hidden";
    state.layerB.style.visibility = showB ? "" : "hidden";
    state.seam.style.left = seamLeft;
    state.seam.style.display = seamVisible ? "" : "none";
    const places = compareBadges(state.fraction, state.stage.clientWidth || 0, BADGE_WIDTH);
    for (const [badge, left] of [[state.badgeA, places.a], [state.badgeB, places.b]]) {
      badge.hidden = left == null;
      if (left != null) badge.style.left = `${left}px`;
    }
    return;
  }
  state.layerA.style.clipPath = "";
  state.layerA.style.visibility = hasA ? "" : "hidden";
  state.layerB.style.visibility = "";
  state.seam.style.display = "none";
  const side = view === "side" && hasA;
  state.badgeA.hidden = !side;
  state.badgeB.hidden = !side;
  if (side) {
    state.badgeA.style.left = "7px";
    state.badgeB.style.left = "calc(50% + 9px)";
  }
}

function setCaption(state, tab) {
  const view = getView(state.node);
  if (!tab) { state.caption.textContent = ""; return; }
  if (tab.skipped) { state.caption.textContent = `${tabName(tab.choice)} was skipped`; return; }
  if (state.zoom) { state.caption.textContent = "1:1 · drag to look around · click to go back"; return; }
  const size = tab.width > 0 ? `${tab.width}×${tab.height}` : "";
  const lead = view === "result" ? "Result" : "A your picture · B the result";
  state.caption.textContent = [lead, size, "click for 1:1"].filter(Boolean).join(" · ");
}

// Bring the open section in line with the node: ticks, tabs, the pictures
// the view needs, and nothing else.
function sync(state) {
  if (!state?.body) return;
  renderTicks(state);
  renderTabs(state);
  const view = getView(state.node);
  state.viewSwitch.set(view);
  state.stage.classList.toggle("side", view === "side");
  const tab = currentTab(state);
  const ready = Boolean(tab?.preview && !tab.skipped);
  if (!state.data) state.status.textContent = "Tick the upscalers to try, then run the workflow.";
  else if (!tab) state.status.textContent = "This run made no results.";
  else if (tab.skipped) state.status.textContent = `Skipped: ${tab.skipped}.`;
  else state.status.textContent = "";
  // A new tab or run asks for the patch on show again.
  const zoomKey = ready ? `${state.data.run}/${tab.index}` : "";
  if (state.zoom && state.zoom.key !== zoomKey) {
    if (ready) { state.zoom.key = zoomKey; fetchZoom(state); } else leaveZoom(state);
  }
  const zoomed = Boolean(state.zoom);
  setSrc(state.fitB, ready && !zoomed ? previewUrl(state, tab.preview) : "");
  setSrc(state.fitA, ready && !zoomed && showsA(view) ? previewUrl(state, state.data.input) : "");
  if (!zoomed) { dropBlob(state, "a"); dropBlob(state, "b"); }
  else if (!showsA(view)) dropBlob(state, "a");
  else if (!state.blobs.a) fetchZoom(state);
  state.stage.classList.toggle("zoomed", zoomed);
  applyClip(state);
  setCaption(state, tab);
}

function setView(state, value) {
  const node = state.node;
  if (!VIEWS.includes(value) || getView(node) === value) return;
  node.properties ??= {};
  node.properties[VIEW_PROPERTY] = value;
  sync(state);
  // Side by side halves the window: the patch on show is cut again.
  if (state.zoom) refetchZoom(state);
  notifyAusbossChange();
}

// ---- 1:1 ---------------------------------------------------------------------

function dropBlob(state, which) {
  const img = which === "a" ? state.patchA : state.patchB;
  if (!img) return;
  setSrc(img, "");
  img.style.transform = "";
  delete img.dataset.x;
  delete img.dataset.y;
  if (state.blobs?.[which]) URL.revokeObjectURL(state.blobs[which]);
  if (state.blobs) state.blobs[which] = null;
}

// The box one picture is drawn in: the whole stage, or its half in side by side.
const layerRect = (state, which) => (which === "a" ? state.layerA : state.layerB).getBoundingClientRect();
const graphScale = () => (app.canvas?.ds?.scale > 0 ? app.canvas.ds.scale : 1);

// The patch window: the box the picture is drawn in, in the node's own
// pixels, so one pixel of the result is one pixel of the node.
function windowSize(state) {
  const box = layerRect(state, "b");
  return { width: box.width / graphScale(), height: box.height / graphScale() };
}

function enterZoom(state, event) {
  const tab = currentTab(state);
  if (!tab?.preview || tab.skipped || !(tab.width > 0)) return;
  const which = getView(state.node) === "side" && event.clientX < layerRect(state, "b").left ? "a" : "b";
  const result = { width: tab.width, height: tab.height };
  const patch = patchRequest({ clickX: event.clientX, clickY: event.clientY, stage: layerRect(state, which), result, view: windowSize(state) });
  state.zoom = { ...patch, key: `${state.data.run}/${tab.index}` };
  sync(state);
  fetchZoom(state);
}

function leaveZoom(state) {
  state.zoom = null;
  state.press = null;
  clearTimeout(state.panTimer);
  state.fetchSerial = (state.fetchSerial ?? 0) + 1;
  dropBlob(state, "a");
  dropBlob(state, "b");
}

// The same centre at the window's new size (a resize, another view).
function refetchZoom(state) {
  const tab = currentTab(state);
  if (!state.zoom || !tab) return;
  const result = { width: tab.width, height: tab.height };
  const cx = state.zoom.x + state.zoom.w / 2;
  const cy = state.zoom.y + state.zoom.h / 2;
  const whole = { left: 0, top: 0, width: result.width, height: result.height };
  const next = patchRequest({ clickX: cx, clickY: cy, stage: whole, result, view: windowSize(state) });
  if (["x", "y", "w", "h"].every((key) => next[key] === state.zoom[key])) return;
  Object.assign(state.zoom, next);
  fetchZoom(state);
}

async function fetchPatch(state, which, zoom, tab) {
  const query = new URLSearchParams({
    run: state.data.run, tab: String(tab.index), which,
    x: String(zoom.x), y: String(zoom.y), w: String(zoom.w), h: String(zoom.h),
  });
  const response = await api.fetchApi(`/ausboss/upscale/patch?${query}`, { cache: "no-store" });
  if (!response.ok) {
    let text = "That part of the picture could not be loaded.";
    try { text = (await response.json())?.error || text; } catch { /* not JSON */ }
    throw new Error(text);
  }
  const url = URL.createObjectURL(await response.blob());
  const probe = new Image();
  probe.src = url;
  try { await probe.decode(); } catch { /* shown as it is */ }
  return url;
}

// Ask for the patch of each picture the view shows, then swap them in
// together, so a pan never shows a half-moved pair.
async function fetchZoom(state) {
  const tab = currentTab(state);
  if (!state.zoom || !state.data || !tab) return;
  const serial = state.fetchSerial = (state.fetchSerial ?? 0) + 1;
  const wanted = showsA(getView(state.node)) ? ["b", "a"] : ["b"];
  const zoom = { ...state.zoom };
  try {
    const urls = await Promise.all(wanted.map((which) => fetchPatch(state, which, zoom, tab)));
    if (serial !== state.fetchSerial || !state.zoom || !state.body) { urls.forEach((url) => URL.revokeObjectURL(url)); return; }
    wanted.forEach((which, at) => {
      const img = which === "a" ? state.patchA : state.patchB;
      if (state.blobs[which]) URL.revokeObjectURL(state.blobs[which]);
      state.blobs[which] = urls[at];
      img.src = urls[at];
      img.dataset.x = String(zoom.x);
      img.dataset.y = String(zoom.y);
      img.style.width = `${zoom.w}px`;
      img.style.height = `${zoom.h}px`;
      img.style.marginLeft = `${-zoom.w / 2}px`;
      img.style.marginTop = `${-zoom.h / 2}px`;
      // The part of a drag that came after this patch was asked for.
      img.style.transform = `translate(${zoom.x - state.zoom.x}px, ${zoom.y - state.zoom.y}px)`;
    });
  } catch (error) {
    if (serial !== state.fetchSerial || !state.body) return;
    leaveZoom(state);
    sync(state);
    state.status.textContent = String(error?.message || error);
  }
}

// ---- the stage's pointer -----------------------------------------------------

function wireStage(state, signal) {
  const { stage } = state;
  stage.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    try { stage.setPointerCapture?.(event.pointerId); } catch { /* a pointer that is already gone */ }
    state.press = { x: event.clientX, y: event.clientY, moved: false, start: state.zoom ? { ...state.zoom } : null };
  }, { signal });
  stage.addEventListener("pointermove", (event) => {
    const press = state.press;
    const dx = press ? event.clientX - press.x : 0;
    const dy = press ? event.clientY - press.y : 0;
    if (press && !press.moved) {
      if (Math.hypot(dx, dy) < CLICK_SLOP) return;
      press.moved = true;
    }
    const tab = currentTab(state);
    // At 1:1 a drag pans: the pictures follow the pointer at once, and the
    // new patch comes when the drag rests.
    if (press && state.zoom && press.start && tab) {
      const next = panPatch(press.start, dx / graphScale(), dy / graphScale(), { width: tab.width, height: tab.height });
      state.zoom.x = next.x;
      state.zoom.y = next.y;
      stage.classList.add("panning");
      for (const which of ["a", "b"]) {
        const img = which === "a" ? state.patchA : state.patchB;
        if (!state.blobs[which]) continue;
        img.style.transform = `translate(${Number(img.dataset.x) - next.x}px, ${Number(img.dataset.y) - next.y}px)`;
      }
      clearTimeout(state.panTimer);
      state.panTimer = setTimeout(() => fetchZoom(state), PAN_SETTLE_MS);
      return;
    }
    // In A/B the line follows the pointer, pressed or not.
    if (getView(state.node) !== "wipe" || !tab?.preview || tab.skipped) return;
    const rect = stage.getBoundingClientRect();
    state.fraction = slideFraction(event.clientX, rect.left, rect.width);
    applyClip(state);
  }, { signal });
  const release = (event) => {
    const press = state.press;
    state.press = null;
    stage.classList.remove("panning");
    try { stage.releasePointerCapture?.(event.pointerId); } catch { /* already released */ }
    if (!press || press.moved || event.type === "pointercancel") return;
    if (state.zoom) { leaveZoom(state); sync(state); } else enterZoom(state, event);
  };
  stage.addEventListener("pointerup", release, { signal });
  stage.addEventListener("pointercancel", release, { signal });
}

// ---- open and close ----------------------------------------------------------

function resizeNode(state, open) {
  const { node, widget } = state;
  widget.computeLayoutSize?.(node);
  const floor = node.computeSize?.()[1];
  if (!Number.isFinite(floor)) return;
  const height = open ? Math.max(node.size[1], floor + OPEN_EXTRA) : floor;
  node.setSize?.([node.size[0], height]);
  node.setDirtyCanvas?.(true, true);
}

function openSection(state) {
  if (state.body) return;
  state.root.classList.add("open");
  state.root.append(buildBody(state));
  sync(state);
}

const BODY_PARTS = ["body", "ticks", "tabs", "stage", "layerA", "layerB", "fitA", "fitB", "patchA", "patchB", "seam", "badgeA", "badgeB", "status", "caption", "viewSwitch", "abort", "blobs"];

function closeSection(state) {
  if (!state.body) return;
  leaveZoom(state);
  for (const img of [state.fitA, state.fitB, state.patchA, state.patchB]) setSrc(img, "");
  state.abort.abort();
  state.body.remove();
  state.root.classList.remove("open");
  for (const key of BODY_PARTS) state[key] = null;
  state.data = null;
  state.urls.clear();
}

function toggle(state) {
  const { node } = state;
  const open = !isOpen(node);
  if (open && !ticked(node).length) {
    const fresh = defaultTicks(findWidget(node, "upscaler")?.value, upscalerChoices(node));
    if (fresh.length) setWidget(node, "compare_with", serializeCompareWith(fresh));
  }
  setWidget(node, "compare", open);
  showOpenState(state);
  resizeNode(state, open);
}

// The section as the `compare` widget says: after a click, after a load.
function showOpenState(state) {
  const open = isOpen(state.node);
  state.head.setAttribute("aria-expanded", String(open));
  state.hint.textContent = open ? "" : "try several upscalers";
  if (open) openSection(state);
  else closeSection(state);
}

function showData(state, data) {
  if (!data || !isOpen(state.node)) return;
  const hadTabs = Boolean(state.data?.tabs?.length);
  if (state.data?.run !== data.run) { leaveZoom(state); state.urls.clear(); }
  state.data = data;
  if (!state.body) openSection(state);
  sync(state);
  if (!hadTabs && data.tabs.length) resizeNode(state, true);
}

function buildPanel(node) {
  if (node.__ausbossUpscale) return node.__ausbossUpscale;
  ensureCss();
  const root = el("div", "ausboss-upscale");
  const head = el("button", "ausboss-upscale-head");
  head.type = "button";
  head.title = "Run several upscalers on the same picture and look at each one against it. Closed, only the picked upscaler runs.";
  const hint = el("span", "hint");
  head.append(el("span", "glyph", "▸"), el("span", "", "Compare"), hint);
  root.append(head);
  const widget = node.addDOMWidget(PANEL_WIDGET, "ausboss_upscale_compare", root, {
    serialize: false,
    hideOnZoom: false,
    getMinHeight: () => panelFloor(node.__ausbossUpscale),
  });
  keepDomWidgetWidthAuto(widget);
  // Not saved with the workflow either: options.serialize only keeps it out
  // of the prompt, and saved values come back by position.
  widget.serialize = false;
  fillNodeHeight(widget, {
    minWidth: MIN_WIDTH,
    minHeight: () => panelFloor(node.__ausbossUpscale),
    minNodeSize: [MIN_WIDTH, 120],
    exactMinWidth: true,
  });
  const state = node.__ausbossUpscale = {
    node, root, head, hint, widget, data: null, body: null, urls: new Map(),
    sync: () => sync(state),
  };
  head.addEventListener("pointerdown", (event) => event.stopPropagation());
  head.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    toggle(state);
  });
  showOpenState(state);
  return state;
}

// Going back to a workflow tab puts its results back in ComfyUI's store;
// show them if the section is open and has none.
function showStored(node) {
  const state = node.__ausbossUpscale;
  if (!state || state.data || !isOpen(node)) return;
  showData(state, tabsFromMessage(app.nodeOutputs?.[outputKey(node, app.rootGraph ?? app.graph)]));
}

app.registerExtension({
  name: "ausboss.upscale",
  onNodeOutputsUpdated() {
    setTimeout(() => {
      for (const node of app.graph?._nodes ?? []) if (node?.comfyClass === NODE_CLASS) showStored(node);
    }, 0);
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData?.name !== NODE_CLASS) return;
    chainCallback(nodeType.prototype, "onNodeCreated", function () {
      followUpscaler(this);
      // A new node opens with the VAE its first upscaler needs. A loaded
      // one gets its saved values back after this.
      suitVae(this, findWidget(this, "upscaler")?.value);
      buildPanel(this);
      this.setSize?.([Math.max(MIN_WIDTH, this.size?.[0] ?? 0), this.computeSize?.()[1] ?? this.size?.[1]]);
    });
    chainCallback(nodeType.prototype, "onConfigure", function () {
      queueMicrotask(() => {
        const state = this.__ausbossUpscale;
        if (state) showOpenState(state);
      });
    });
    chainCallback(nodeType.prototype, "onExecuted", function (message) {
      if (isForeignRun()) return;
      showData(buildPanel(this), tabsFromMessage(message));
    });
    chainCallback(nodeType.prototype, "onRemoved", function () {
      const state = this.__ausbossUpscale;
      if (state) closeSection(state);
      this.__ausbossUpscale = null;
    });
  },
});
