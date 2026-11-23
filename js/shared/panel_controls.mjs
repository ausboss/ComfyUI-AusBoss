// Shared controls for compact node panels. Only elements explicitly given one
// of these classes are styled; the owning panel decides where they sit.
import { FONT_UI, RADIUS_XS, THEME as T } from "./theme.mjs";

export const PANEL_LABELS = Object.freeze({
  load: "Load", sources: { input: "Inputs", output: "Outputs" },
  embed: "Embed workflow", off: "Off", on: "On",
});

const controlFont = FONT_UI;
export const CAPTION_TYPE = `font:600 11px/1.25 ${controlFont};color:${T.label};`;
export const HINT_TYPE = `font:400 10px/1.25 ${controlFont};color:${T.faint};`;

export function ensurePanelControls() {
  if (document.getElementById("ausboss-panel-controls")) return;
  const style = document.createElement("style");
  style.id = "ausboss-panel-controls";
  style.textContent = `
.ausboss-compact-action{box-sizing:border-box;flex:none;height:22px;min-width:24px;padding:0 7px;border:1px solid transparent;border-radius:${RADIUS_XS}px;background:${T.fill};color:${T.inkSoft};font:600 11px/1 ${controlFont};white-space:nowrap;cursor:pointer;pointer-events:auto}
.ausboss-compact-action:hover:enabled{color:${T.ink};background:${T.fillHover}}
.ausboss-compact-action.active{color:${T.brandInk};background:${T.brandSoft}}
.ausboss-compact-action:disabled{opacity:.5;cursor:default}
.ausboss-clear-action{box-sizing:border-box;flex:none;display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;padding:0;border:1px solid ${T.danger};border-radius:${RADIUS_XS}px;background:${T.dangerSoft};color:${T.dangerInk};font:700 14px/1 ${controlFont};cursor:pointer;pointer-events:auto}
.ausboss-clear-action:hover{background:${T.danger};color:${T.inkHover}}
.ausboss-panel-switch{display:inline-flex;align-items:center;gap:6px;align-self:flex-end;flex:none;box-sizing:border-box;min-height:20px;margin-left:auto;padding:0 2px;background:transparent;border:0;color:${T.label};font:600 11px/1 ${controlFont};cursor:pointer;user-select:none;pointer-events:auto}
.ausboss-panel-switch i{position:relative;width:24px;height:13px;border-radius:7px;background:${T.switchOff}}
.ausboss-panel-switch i::after{content:"";position:absolute;top:2px;left:2px;width:9px;height:9px;border-radius:50%;background:${T.inkSoft}}
.ausboss-panel-switch[aria-checked=true] i{background:${T.brand}}
.ausboss-panel-switch[aria-checked=true] i::after{left:13px;background:${T.inkHover}}
.ausboss-primary-action{box-sizing:border-box;flex:none;height:22px;min-width:24px;padding:0 14px;border:0;border-radius:${RADIUS_XS}px;background:${T.brand};color:${T.onBrand};font:700 11px/1 ${controlFont};white-space:nowrap;cursor:pointer;pointer-events:auto}
.ausboss-primary-action:hover:enabled{filter:brightness(1.12)}
.ausboss-primary-action.quiet{background:${T.fill};color:${T.inkSoft}}
.ausboss-primary-action:disabled{opacity:.6;cursor:default}
.ausboss-compact-action:focus-visible,.ausboss-clear-action:focus-visible,.ausboss-primary-action:focus-visible,.ausboss-panel-switch:focus-visible{outline:2px solid ${T.brand};outline-offset:1px}
`;
  document.head.append(style);
}

export function compactAction(label, title = "") {
  ensurePanelControls();
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ausboss-compact-action";
  button.textContent = label;
  button.title = title;
  return button;
}

// A small red × that empties a picked file: the picture loaders' clear.
// The word lives in the tooltip and the accessible name, not on the face.
export function clearAction(title = "") {
  ensurePanelControls();
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ausboss-clear-action";
  button.textContent = "\u00d7";
  button.title = title;
  button.setAttribute("aria-label", "Clear");
  return button;
}

// The one thing a panel wants done next, as a solid button: Save Image's
// "Save picture" over a picture that is not saved yet. `quiet` (a class the
// panel sets) is the same button once it has nothing left to do.
export function primaryAction(label, title = "") {
  ensurePanelControls();
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ausboss-primary-action";
  button.textContent = label;
  button.title = title;
  return button;
}

export function panelSwitch(label, title) {
  ensurePanelControls();
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ausboss-panel-switch";
  button.title = title;
  button.setAttribute("role", "switch");
  button.setAttribute("aria-checked", "false");
  const thumb = document.createElement("i");
  thumb.setAttribute("aria-hidden", "true");
  button.append(label, thumb);
  return button;
}
