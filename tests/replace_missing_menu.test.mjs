import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import * as replaceMap from "../js/shared/replace_map.mjs";

// Run the real extension entry against a fake graph.
function menuFor(types, registered = {}) {
  const app = {
    graph: { _nodes: types.map((type, i) => ({ id: i + 1, type, title: type, widgets_values: [] })) },
    registerExtension(extension) { this.extension = extension; },
  };
  const context = vm.createContext({
    app,
    ...replaceMap,
    LiteGraph: { registered_node_types: registered },
    linkSlots() {}, restoreOutputLinks() {}, snapshotLinks() {},
    BRAND: "#2f7f7a", notifyAusbossChange() {}, showToast() {},
    console, Map,
  });
  context.globalThis = context;
  const source = readFileSync(new URL("../js/replace_missing/index.js", import.meta.url), "utf8")
    .replace(/^import[\s\S]*?;\s*/gm, "");
  vm.runInContext(source, context);
  return app.extension.getCanvasMenuItems();
}

test("the canvas menu has no Replace entry when nothing can be swapped", () => {
  const core = { CLIPLoader: {}, AUSBOSS_NODES_Seed: {} };
  assert.equal(menuFor(["CLIPLoader", "AUSBOSS_NODES_Seed"], core).length, 0);
});

test("an unknown missing node alone does not bring the entry back", () => {
  assert.equal(menuFor(["SomeOtherPack_Node"]).length, 0);
});

test("a swappable third-party node shows the entry", () => {
  const items = menuFor(["VHS_LoadVideo"]);
  assert.equal(items.length, 1);
  assert.match(items[0].content, /Replace with AusBoss nodes/);
});
