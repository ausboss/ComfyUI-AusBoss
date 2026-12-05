// H3 Prompt Writer 🆎 draws only the sockets in use.
//
// The node keeps every socket in its lists: a wire is saved by its socket's
// number, so taking one out would send the wrong output. A socket that is
// not in use is only left out of the drawing. The rule is in
// js/shared/h3_sockets.mjs.
//
//   classic    a hidden socket gets a position of its own, which takes it
//              out of the stacked rows, and draws nothing.
//   Nodes 2.0  one style rule hides the socket's row by its data-slot-key.
//              From frontend 1.61.10 Nodes 2.0 places every socket by its
//              number and a hidden row would move the wires off their
//              dots, so there every socket shows in Nodes 2.0.
//
// If either lever is missing in the running frontend, every socket shows,
// as it always did.
import { app } from "../../../scripts/app.js";
import { chainCallback } from "../shared/index.mjs";
import { lookupLink } from "../shared/graph_links.mjs";
import {
  SHOW_ALL, dropTarget, hiddenRowsRule, nodes2HidesRows, onLookSwitch, rowsCanHide, setSocketHidden, socketsToShow,
} from "../shared/h3_sockets.mjs";

const NODE_CLASS = "AUSBOSS_NODES_H3PromptWriter";
const STYLE_ID = "ausboss-h3-sockets";

const showAll = () => Boolean(app.extensionManager?.setting?.get?.(SHOW_ALL));
const frontendVersion = () => globalThis.__COMFYUI_FRONTEND_VERSION__;
// Every socket shows by the setting, or where the node is drawn now cannot
// leave a row out.
const everySocket = () => showAll()
  || !rowsCanHide({ nodes2: globalThis.LiteGraph?.vueNodesMode === true, version: frontendVersion() });

let warned = false;
// Nothing here may stop a node from loading: on a throw the sockets show.
function safely(run) {
  return function (...args) {
    try { return run.apply(this, args); } catch (error) {
      if (!warned) console.warn("[AusBoss] H3 Prompt Writer shows every socket:", error);
      warned = true;
    }
  };
}

const plainInputs = (node) => (node.inputs ?? []).filter((slot) => !slot.widget);
const outputWired = (slot) => (slot.links?.length ?? 0) > 0;
const shownRows = (node) => Math.max(
  plainInputs(node).filter((slot) => !slot._ausbossHidden).length,
  (node.outputs ?? []).filter((slot) => !slot._ausbossHidden).length,
  1,
);
const hiddenRows = (node) => Math.max(plainInputs(node).length, (node.outputs ?? []).length, 1) - shownRows(node);
const rowHeight = () => globalThis.LiteGraph?.NODE_SLOT_HEIGHT ?? 20;

function writerNodes(graph = app.graph, found = []) {
  for (const node of graph?._nodes ?? []) {
    if (node.type === NODE_CLASS) found.push(node);
    if (node.subgraph) writerNodes(node.subgraph, found);
  }
  return found;
}

// Nodes 2.0 draws a row for every socket of the list. One style sheet for
// the page holds each node's hidden rows.
function writeStyleRules() {
  const rules = writerNodes().map((node) => node._ausbossSocketRule ?? "").filter(Boolean).join("\n");
  let sheet = document.getElementById(STYLE_ID);
  if (!sheet && !rules) return;
  sheet ??= document.head.appendChild(Object.assign(document.createElement("style"), { id: STYLE_ID }));
  if (sheet.textContent !== rules) sheet.textContent = rules;
}

export function applySockets(node) {
  if (!node?.inputs || !node?.outputs) return;
  // The rows as this node last had them. Not counted from the sockets: a
  // paste or a copy gives the node new socket objects, with no marks.
  const rowsBefore = node._ausbossSocketRows;
  const show = socketsToShow({
    wiredInputs: plainInputs(node).filter((slot) => slot.link != null).map((slot) => slot.name),
    wiredOutputs: node.outputs.filter(outputWired).map((slot) => slot.name),
    showAll: everySocket(),
    inputNames: plainInputs(node).map((slot) => slot.name),
    outputNames: node.outputs.map((slot) => slot.name),
  });
  const hiddenKeys = [];
  node.inputs.forEach((slot, index) => {
    if (slot.widget) return;
    const hide = !show.inputs.has(slot.name);
    if (setSocketHidden(slot, hide) && hide) hiddenKeys.push(`in-${index}`);
  });
  node.outputs.forEach((slot, index) => {
    const hide = !show.outputs.has(slot.name);
    if (setSocketHidden(slot, hide) && hide) hiddenKeys.push(`out-${index}`);
  });
  // Nodes 2.0 hides rows only on a frontend that finds the dots on the page.
  // When the hidden rows change, the nudge flips, so it measures the sockets
  // again and every wire ends on its dot.
  const rowKeys = nodes2HidesRows(frontendVersion()) ? hiddenKeys : [];
  const hiddenNow = rowKeys.join(",");
  if (node._ausbossHiddenRows !== undefined && node._ausbossHiddenRows !== hiddenNow) node._ausbossNudge = !node._ausbossNudge;
  node._ausbossHiddenRows = hiddenNow;
  node._ausbossSocketRule = hiddenRowsRule(node.id, rowKeys, Boolean(node._ausbossNudge));
  writeStyleRules();

  // The node gets a row taller or shorter with its sockets, so the panel
  // keeps its size. A workflow that is loading keeps the size it was saved at.
  const rows = shownRows(node);
  if (rowsBefore != null && rows !== rowsBefore && !app.configuringGraph && node.size) {
    node.setSize([node.size[0], node.size[1] + (rows - rowsBefore) * rowHeight()]);
  }
  node._ausbossSocketRows = rows;
  node.setDirtyCanvas?.(true, true);
}

// A wire dropped on the node's body goes to the socket the frontend finds
// for its kind, and the first free one can be one nobody can see (an audio
// wire finds video_sound before voice). Nodes 2.0 then makes no wire at
// all, as a hidden row has no place to snap to. So the node answers with
// the first shown socket of that kind that can take the wire. The same goes
// for a wire pulled from another node's input, which lands on an output.
function shownSocketFor(node, found, outputs) {
  if (!found?.slot?._ausbossHidden) return found;
  const slots = outputs ? node.outputs : node.inputs;
  const target = dropTarget(slots.map((slot) => ({
    name: slot.name,
    type: slot.type,
    // A wire that is being dragged away leaves its socket free.
    wired: outputs ? outputWired(slot) : slot.link != null && !lookupLink(node.graph, slot.link)?._dragging,
    shown: !slot.widget && !slot._ausbossHidden,
  })), found.index, { shared: outputs });
  return target === found.index ? found : { index: target, slot: slots[target] };
}

app.registerExtension({
  name: "AusBoss.H3Sockets",
  settings: [
    {
      id: SHOW_ALL,
      name: "Show every socket on H3 Prompt Writer",
      type: "boolean",
      defaultValue: false,
      category: ["🆎 AusBoss", "H3 Prompt Writer", "Show every socket"],
      tooltip:
        "H3 Prompt Writer shows only the sockets and picture chips you are using. "
        + "Turn this on to see all of them all the time.",
      // The card redraws too: its row of picture chips follows the setting.
      onChange: safely(() => writerNodes().forEach((node) => { applySockets(node); node.__ausbossCard?.refresh?.(); })),
    },
  ],
  // On a newer frontend the classic look leaves out rows that Nodes 2.0
  // shows, so a switch of look runs the rule again for every writer.
  setup() {
    onLookSwitch(globalThis.LiteGraph, safely(() => writerNodes().forEach((node) => applySockets(node))));
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE_CLASS) return;
    const proto = nodeType.prototype;

    // The least height counts only the rows that are drawn.
    const computeSize = proto.computeSize;
    proto.computeSize = function (...args) {
      const size = computeSize.apply(this, args);
      try { size[1] -= hiddenRows(this) * rowHeight(); } catch { /* the full height is a safe answer */ }
      return size;
    };

    for (const [name, outputs] of [["findInputByType", false], ["findOutputByType", true]]) {
      const find = proto[name];
      if (typeof find !== "function") continue;
      proto[name] = function (...args) {
        const found = find.apply(this, args);
        try { return shownSocketFor(this, found, outputs); } catch { return found; }
      };
    }

    const apply = safely(function () { applySockets(this); });
    chainCallback(proto, "onNodeCreated", apply);
    chainCallback(proto, "onAdded", apply);
    // A node that takes a saved state (a load, a paste, a copy) keeps the
    // size that came with it.
    chainCallback(proto, "onConfigure", safely(function () { this._ausbossSocketRows = null; applySockets(this); }));
    chainCallback(proto, "onConnectionsChange", apply);
    chainCallback(proto, "onRemoved", safely(function () {
      this._ausbossSocketRule = "";
      // The node is still in the graph's list while it is being removed.
      queueMicrotask(safely(writeStyleRules));
    }));
    // The saved node is what it always was: no parked position in it.
    chainCallback(proto, "onSerialize", safely(function (saved) {
      (saved.inputs ?? []).forEach((slot, index) => { if (this.inputs?.[index]?._ausbossHidden) delete slot.pos; });
      (saved.outputs ?? []).forEach((slot, index) => { if (this.outputs?.[index]?._ausbossHidden) delete slot.pos; });
    }));
  },
});
