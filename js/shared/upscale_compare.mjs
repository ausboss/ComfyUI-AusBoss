// Upscale 🆎's Compare section, the parts with no DOM: what a run's message
// holds, the order of the tabs, where a 1:1 patch is cut, and what a picked
// tab writes. js/upscale/index.js draws it; node:test loads this file.
import { methodOf } from "./upscale_choices.mjs";

// result: the upscaled picture alone. wipe: the input (A) and the result (B)
// in one frame with a line between them. side: the two next to each other.
export const VIEWS = Object.freeze(["result", "wipe", "side"]);
// The largest patch the server cuts (nodes/_upscale_store.py).
export const PATCH_LIMIT = 1024;

const isObject = (value) => value !== null && typeof value === "object";

// The comparison a run sent, or null. A list input runs the node once per
// item and the server holds only the last item's comparison, so the last
// one sent is the one shown. Each tab keeps `index`, its place in the list
// the server sent: the patch route names a tab by it.
export function tabsFromMessage(message) {
  const all = message?.upscale_compare;
  const sent = Array.isArray(all) ? all[all.length - 1] : undefined;
  if (!isObject(sent) || typeof sent.run !== "string" || !sent.run || !Array.isArray(sent.tabs)) return null;
  const tabs = [];
  sent.tabs.forEach((tab, index) => {
    if (isObject(tab) && typeof tab.choice === "string" && tab.choice) tabs.push({ ...tab, index });
  });
  return {
    run: sent.run,
    picked: typeof sent.picked === "string" ? sent.picked : "",
    input: isObject(sent.input) ? sent.input : null,
    tabs,
  };
}

// The tabs in the ticked order. The server sends the picked upscaler first,
// so a new pick would move the tabs about; this keeps them still. A tab that
// is not ticked (the picked one, which always runs) leads.
export function orderTabs(tabs, ticked) {
  const list = Array.isArray(ticked) ? ticked : [];
  const key = (tab) => {
    const at = list.indexOf(tab.choice);
    if (at >= 0) return at;
    return tab.index === 0 ? -1 : list.length + tab.index;
  };
  return [...(Array.isArray(tabs) ? tabs : [])].sort((a, b) => key(a) - key(b));
}

// Which of the (ordered) tabs is on show: the picked upscaler's, else the
// first with a result, else the first. -1 with no tabs.
export function visibleTab(tabs, upscaler) {
  if (!Array.isArray(tabs) || !tabs.length) return -1;
  const picked = tabs.findIndex((tab) => tab.choice === upscaler);
  if (picked >= 0) return picked;
  const ready = tabs.findIndex((tab) => !tab.skipped && tab.preview);
  return ready >= 0 ? ready : 0;
}

// The upscaler a click on a tab writes to `upscaler`. A skipped tab has no
// result to hand on, so it picks nothing.
export function pickTab(index, tabs) {
  const tab = Array.isArray(tabs) ? tabs[index] : null;
  return tab && !tab.skipped ? tab.choice : null;
}

// A tab's short name: the model file without its folder and ending.
export function tabName(choice) {
  const text = String(choice ?? "");
  const method = methodOf(text);
  if (!method) return text;
  const file = text.slice(text.indexOf(" · ") + 3);
  const stem = file.split(/[\\/]/).pop().replace(/\.[^.]+$/, "");
  if (method === "kandinsky") return "Kandinsky SR";
  if (method === "seedvr2") return `SeedVR2 ${stem.replace(/^seedvr2[_-]?/i, "")}`.trim();
  return stem;
}

// The line under a tab's name: how long it took and the result's size, or
// why it was skipped.
export function tabMeta(tab) {
  if (!tab) return "";
  if (tab.skipped) return String(tab.skipped);
  const seconds = Number(tab.seconds);
  const parts = [];
  if (tab.seconds !== null && tab.seconds !== undefined && Number.isFinite(seconds)) parts.push(`${Number(seconds.toFixed(1))} s`);
  if (tab.width > 0 && tab.height > 0) parts.push(`${tab.width}×${tab.height}`);
  return parts.join(" · ");
}

// The ticks of a fresh Compare section: the picked upscaler and the first
// one of another kind, or the next one when there is only one kind.
export function defaultTicks(picked, choices) {
  const all = (Array.isArray(choices) ? choices : []).filter((choice) => methodOf(choice));
  if (!methodOf(picked)) return [];
  const kind = methodOf(picked);
  const other = all.find((choice) => methodOf(choice) !== kind) ?? all.find((choice) => choice !== picked);
  return other ? [picked, other] : [picked];
}

// Where a picture of `size` is drawn in `box` with object-fit: contain.
export function fittedRect(box, size) {
  const width = Number(box?.width);
  const height = Number(box?.height);
  if (!(width > 0) || !(height > 0) || !(size?.width > 0) || !(size?.height > 0)) return null;
  const scale = Math.min(width / size.width, height / size.height);
  const drawnW = size.width * scale;
  const drawnH = size.height * scale;
  return {
    left: Number(box.left ?? 0) + (width - drawnW) / 2,
    top: Number(box.top ?? 0) + (height - drawnH) / 2,
    width: drawnW,
    height: drawnH,
  };
}

const clamp = (value, low, high) => Math.max(low, Math.min(high, value));

// The patch of the result to cut for a click on the shown picture: centred
// on the point clicked, as big as the window it fills (`view`, at most
// 1024 a side, never more than the result), and inside the result.
// `stage` is the box the picture is fitted into, in the same pixels as the
// click.
export function patchRequest({ clickX, clickY, stage, result, view = null }) {
  const width = Math.max(1, Math.round(result.width));
  const height = Math.max(1, Math.round(result.height));
  const w = Math.min(PATCH_LIMIT, width, Math.max(1, Math.round(view?.width ?? PATCH_LIMIT)));
  const h = Math.min(PATCH_LIMIT, height, Math.max(1, Math.round(view?.height ?? PATCH_LIMIT)));
  const drawn = fittedRect(stage, result);
  const fx = drawn ? clamp((clickX - drawn.left) / drawn.width, 0, 1) : 0.5;
  const fy = drawn ? clamp((clickY - drawn.top) / drawn.height, 0, 1) : 0.5;
  return {
    x: clamp(Math.round(fx * width - w / 2), 0, width - w),
    y: clamp(Math.round(fy * height - h / 2), 0, height - h),
    w,
    h,
  };
}

// The patch after a drag of (dx, dy) screen pixels at 1:1: the picture moves
// with the pointer, so the patch moves the other way.
export function panPatch(patch, dx, dy, result) {
  return {
    ...patch,
    x: clamp(Math.round(patch.x - dx), 0, Math.max(0, result.width - patch.w)),
    y: clamp(Math.round(patch.y - dy), 0, Math.max(0, result.height - patch.h)),
  };
}
