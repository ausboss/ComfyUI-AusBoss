// The wires dropped on LoRA Loader's rows (js/lora_loader/strength_links.mjs):
// which kind a row takes, and that a wire survives a workflow being opened.
import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import vm from "node:vm";

function load() {
  const source = fs.readFileSync(new URL("../js/lora_loader/strength_links.mjs", import.meta.url), "utf8")
    .replace(/^import .*$/gm, "").replace(/^export /gm, "");
  const timers = [];
  const context = vm.createContext({ console, LiteGraph: {}, setTimeout: (run) => timers.push(run) });
  vm.runInContext(`${source}\nglobalThis.out = { rowKindOfTypes, linkedRows, syncStrengthLinks, isRowInput, dropOnRow };`, context);
  return { ...context.out, runTimers: () => { while (timers.length) timers.shift()(); } };
}

function loader(names) {
  const graph = { links: new Map(), getNodeById: (id) => ({ id, title: `node ${id}` }) };
  const node = {
    graph, pos: [0, 0], size: [320, 200],
    inputs: ["curve", ...names].map((name, index) => ({ name, link: index + 1 })),
    removeInput(index) { this.inputs.splice(index, 1); },
  };
  const state = {
    node, app: { canvas: null }, rows: [{ id: "a" }, { id: "b" }],
    widget: { value: "rows" }, renderedValue: "rows", panel: { querySelectorAll: () => [] },
  };
  return { state, node, link: (id) => graph.links.set(id, { id, origin_id: id + 10 }) };
}

const names = (node) => node.inputs.map((input) => input.name);

test("a row takes a number or a curve, and nothing else", () => {
  const { rowKindOfTypes, isRowInput } = load();
  assert.equal(rowKindOfTypes(["FLOAT"]), "strength");
  assert.equal(rowKindOfTypes(["INT,STRING", "FLOAT"]), "strength");
  assert.equal(rowKindOfTypes(["FLOATS"]), "curve");
  assert.equal(rowKindOfTypes(["CURVE"]), "curve");
  assert.equal(rowKindOfTypes(["FLOATS", "FLOAT"]), null);
  assert.equal(rowKindOfTypes(["IMAGE"]), null);
  assert.equal(rowKindOfTypes([]), null);
  assert.ok(isRowInput({ name: "curve_a" }) && isRowInput({ name: "strength_a" }));
  assert.ok(!isRowInput({ name: "curve" }));
});

test("a row's wires stay when the rows are drawn before the wires are back", () => {
  const { syncStrengthLinks, linkedRows, runTimers } = load();
  const { state, node, link } = loader(["curve_a", "strength_b"]);
  link(1); // the loader's own curve is back first, and redraws the rows
  syncStrengthLinks(state);
  assert.deepEqual(names(node), ["curve", "curve_a", "strength_b"]);
  link(2);
  link(3);
  runTimers();
  assert.deepEqual(names(node), ["curve", "curve_a", "strength_b"]);
  assert.deepEqual([...linkedRows(node, "curve").keys()], ["a"]);
  assert.deepEqual([...linkedRows(node).keys()], ["b"]);
});

test("a row input goes once its wire or its row is gone", () => {
  const { syncStrengthLinks, runTimers } = load();
  const { state, node, link } = loader(["curve_a", "strength_b", "curve_gone"]);
  link(1);
  link(3);
  link(4);
  syncStrengthLinks(state);
  runTimers();
  assert.deepEqual(names(node), ["curve", "strength_b"]);
});

test("a drop saves the row ids first, so the run finds the row", () => {
  const { dropOnRow } = load();
  const { state, node } = loader([]);
  const seen = [];
  state.keepRowIds = () => seen.push("ids");
  node.addInput = (name) => { seen.push(name); const input = { name, link: null }; node.inputs.push(input); return input; };
  const wire = { type: "FLOATS", fromSlot: { type: "FLOATS" }, connectToInput() { seen.push("wire"); } };
  state.app.canvas = { linkConnector: { isConnecting: true, renderLinks: [wire] } };
  dropOnRow(state, "a", state.app.canvas.linkConnector);
  assert.equal(seen[0], "ids");
  assert.equal(seen.at(-1), "wire");
  assert.ok(seen.includes("curve_a"));
});
