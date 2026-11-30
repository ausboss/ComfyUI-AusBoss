// Fold away the outputs nothing is wired to, on nodes with many of them.
//
// The frontend gives every output a row and cannot hide one, so a node with
// eight outputs is eight rows tall before its face even starts. A new node
// here shows its first few outputs and a chip, "+ 5 outputs", that brings
// back the rest. "Fewer outputs" folds them again. A wired output never
// hides, and nor does any output above it: only the end of the list comes
// off, so every saved link keeps pointing at the output it was made to
// (js/shared/fold_outputs.mjs has the rules). The backend, the API format
// and the outputs a workflow can use do not change.
//
// A workflow saved before this existed opens with every output showing, as
// it was saved.

import { app } from "../../../scripts/app.js";
import { chainCallback, keepDomWidgetWidthAuto } from "../shared/index.mjs";
import { compactAction } from "../shared/panel_controls.mjs";
import { holdNodeMinWidth, pinVuePanelHeight } from "../shared/panel_layout.mjs";
import { t } from "../shared/i18n.mjs";
import {
  FOLD_ALL, FOLD_FEWER, FOLD_PROPERTY, chipState, foldIsOpen, shownOutputCount,
} from "../shared/fold_outputs.mjs";

// Nodes whose outputs fold, and how many outputs each keeps on show.
const FOLDS = Object.freeze({
  AUSBOSS_NODES_ImageCropRotatePad: 3,
});

const WIDGET_NAME = "ausboss_fold_outputs";
// The frontend insets a DOM widget's element by options.margin on every
// side (10 by default, panel_layout.mjs WIDGET_FRAME). A thin margin keeps
// the row one button tall: 22 px of chip inside 26 px of row.
const ROW_MARGIN = 2;
const ROW_HEIGHT = 22 + 2 * ROW_MARGIN;
const ROW_MIN_WIDTH = 120;
const STATE = Symbol("ausbossFoldOutputs");

const CSS_ID = "ausboss-fold-outputs-css";
const CSS = ".ausboss-fold-outputs{box-sizing:border-box;overflow:hidden;display:flex;align-items:center;"
  + "justify-content:flex-end;width:100%;height:100%;padding:0 4px}";

function ensureCss() {
  if (document.getElementById(CSS_ID)) return;
  const style = document.createElement("style");
  style.id = CSS_ID;
  style.textContent = CSS;
  document.head.append(style);
}

// The chip row sits right under the outputs, above the node's own face,
// whichever extension added its widgets first.
function placeAboveFace(node, widget) {
  const widgets = node.widgets ?? [];
  const at = widgets.indexOf(widget);
  const face = widgets.findIndex((other) => other !== widget && other?.element);
  if (at < 0 || face < 0 || face > at) return;
  widgets.splice(at, 1);
  widgets.splice(face, 0, widget);
}

function render(node) {
  const state = node[STATE];
  if (!state) return;
  const total = state.full.length;
  const shown = node.outputs?.length ?? 0;
  const folded = shownOutputCount({ total, keep: state.keep, outputs: node.outputs, open: false });
  const chip = chipState({ total, shown, foldable: shown - folded });
  state.button.textContent = t(chip.text);
  state.button.title = t(chip.title);
  state.button.disabled = chip.disabled;
  state.button.setAttribute("aria-expanded", String(chip.open));
}

// Take outputs off the end of the list, or put them back, to match the
// node's saved choice. `resize` keeps any height the person added: the node
// changes by exactly the rows that came or went.
function apply(node, { resize = false } = {}) {
  const state = node[STATE];
  if (!state || !Array.isArray(node.outputs)) return;
  const target = shownOutputCount({
    total: state.full.length, keep: state.keep, outputs: node.outputs, open: foldIsOpen(node.properties),
  });
  const before = node.computeSize?.()?.[1];
  // Read now: addOutput already grows the node to fit each row it adds.
  const height = Number(node.size?.[1]);
  while (node.outputs.length > target && !node.outputs[node.outputs.length - 1]?.links?.length) {
    node.removeOutput(node.outputs.length - 1);
  }
  while (node.outputs.length < target) {
    const slot = state.full[node.outputs.length];
    node.addOutput(slot.name, slot.type, {
      localized_name: slot.localized_name,
      ...(slot.label ? { label: slot.label } : {}),
    });
  }
  const after = node.computeSize?.()?.[1];
  if (resize && [before, after, height].every(Number.isFinite)) {
    node.setSize?.([node.size[0], Math.max(after, height + after - before)]);
  }
  render(node);
  node.setDirtyCanvas?.(true, true);
}

function install(node, keep) {
  if (node[STATE]) return;
  const full = (node.outputs ?? []).map((slot) => ({
    name: slot.name, type: slot.type, localized_name: slot.localized_name, label: slot.label,
  }));
  ensureCss();
  const root = document.createElement("div");
  root.className = "ausboss-fold-outputs";
  const button = compactAction("", "");
  root.append(button);
  const widget = node.addDOMWidget(WIDGET_NAME, WIDGET_NAME, root, {
    serialize: false,
    hideOnZoom: false,
    margin: ROW_MARGIN,
    getMinHeight: () => ROW_HEIGHT,
  });
  keepDomWidgetWidthAuto(widget);
  // Not saved with the workflow: options.serialize only keeps it out of the
  // prompt, and saved values come back by position.
  widget.serialize = false;
  // A constant-height row: pinned on purpose (tests/panel_guards.test.mjs,
  // fixedByDesign), in Nodes 2.0 as well.
  widget.computeSize = (width) => [
    Math.max(ROW_MIN_WIDTH, Number(width || node.size?.[0] || ROW_MIN_WIDTH)),
    ROW_HEIGHT,
  ];
  pinVuePanelHeight(widget);
  widget.options.minNodeSize = [ROW_MIN_WIDTH, ROW_HEIGHT];
  holdNodeMinWidth(widget, ROW_MIN_WIDTH);
  placeAboveFace(node, widget);
  node[STATE] = { full, keep, widget, button };
  button.addEventListener("click", () => {
    const allShown = (node.outputs?.length ?? 0) >= full.length;
    node.properties ??= {};
    node.properties[FOLD_PROPERTY] = allShown ? FOLD_FEWER : FOLD_ALL;
    apply(node, { resize: true });
  });
  // A new node starts folded. A loaded, pasted or undone one takes its saved
  // choice in onConfigure.
  node.properties ??= {};
  node.properties[FOLD_PROPERTY] = FOLD_FEWER;
  apply(node, { resize: true });
}

app.registerExtension({
  name: "ausboss.fold_outputs",
  beforeRegisterNodeDef(nodeType, nodeData) {
    const keep = FOLDS[nodeData?.name];
    if (!keep) return;
    chainCallback(nodeType.prototype, "onNodeCreated", function () { install(this, keep); });
    chainCallback(nodeType.prototype, "onConfigure", function (info) {
      // configure copies saved properties over the node's, but leaves a key
      // the saved node lacks: a node saved before folding existed keeps the
      // "fewer" that creation gave it unless it is put back here.
      this.properties ??= {};
      this.properties[FOLD_PROPERTY] = foldIsOpen(info?.properties) ? FOLD_ALL : FOLD_FEWER;
      apply(this);
    });
    chainCallback(nodeType.prototype, "onConnectionsChange", function () {
      queueMicrotask(() => render(this));
    });
  },
});
