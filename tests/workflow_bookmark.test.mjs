import assert from "node:assert/strict";
import test from "node:test";

import {
  BOOKMARK_CLASS,
  BOOKMARK_DEFAULT_TITLE,
  BOOKMARK_PROPERTY,
  ZOOM_DEFAULT,
  ZOOM_MAX,
  ZOOM_MIN,
  bookmarkLabel,
  clampZoom,
  collectBookmarks,
  compareShortcutKeys,
  computeGroupView,
  computeHereView,
  computeTargetView,
  containingGroup,
  displayedRootGraph,
  duplicateKeys,
  easeOutCubic,
  eventMatchesShortcut,
  formatShortcut,
  interpolateView,
  isAtView,
  isGraphContent,
  isReturnPress,
  nextFreeShortcut,
  normalizeBookmark,
  normalizeShortcut,
  pickMatchEntry,
  reassignPastedShortcuts,
  restingView,
  sameWorkflow,
  shortcutFromEvent,
  sortBookmarks,
} from "../js/shared/workflow_bookmark.mjs";

function makeBookmark(id, { key = "1", zoom = 1, frame = "here", title = BOOKMARK_DEFAULT_TITLE, pos = [0, 0], size = [248, 120] } = {}) {
  return {
    id,
    type: BOOKMARK_CLASS,
    comfyClass: BOOKMARK_CLASS,
    title,
    pos: [...pos],
    size: [...size],
    properties: { [BOOKMARK_PROPERTY]: { key, zoom, frame } },
  };
}

function makeGraph(id, nodes = [], groups = [], rootGraph = null) {
  const graph = { id, _nodes: nodes, _groups: groups, rootGraph: null };
  graph.rootGraph = rootGraph ?? graph;
  for (const node of nodes) node.graph = graph;
  return graph;
}

test("shortcut normalization handles single keys, numpad, modifiers and literal plus", () => {
  assert.equal(normalizeShortcut("1"), "1");
  assert.equal(normalizeShortcut(" a "), "A");
  assert.equal(normalizeShortcut("shift + 1"), "Shift+1");
  assert.equal(normalizeShortcut("alt + ctrl + shift + p"), "Ctrl+Alt+Shift+P");
  assert.equal(normalizeShortcut("numpad 3"), "Num3");
  assert.equal(normalizeShortcut("num5"), "Num5");
  assert.equal(normalizeShortcut("f2"), "F2");
  assert.equal(normalizeShortcut("+"), "+");
  assert.equal(normalizeShortcut("Ctrl++"), "Ctrl++");
  assert.equal(normalizeShortcut("Shift"), "");
  assert.equal(normalizeShortcut(""), "");

  assert.equal(formatShortcut("Shift+1"), "Shift + 1");
  assert.equal(formatShortcut("Num3"), "Num 3");
  assert.equal(formatShortcut(""), "");
});

test("keyboard events resolve numpad equivalence, separate numpad, and shifted digits cleanly", () => {
  // Default: top-row 1 and Numpad 1 both match shortcut "1".
  const num1 = { key: "1", code: "Numpad1", ctrlKey: false, altKey: false, shiftKey: false, metaKey: false };
  const top1 = { key: "1", code: "Digit1", ctrlKey: false, altKey: false, shiftKey: false, metaKey: false };
  assert.equal(shortcutFromEvent(num1), "1");
  assert.equal(eventMatchesShortcut(num1, "1"), true);
  assert.equal(eventMatchesShortcut(top1, "1"), true);
  assert.equal(eventMatchesShortcut(top1, "Num1"), true, "saved Num1 still matches top-row 1 when separateNumpad is off");

  // Separate numpad mode: Numpad1 binds and matches distinctly as Num1.
  assert.equal(shortcutFromEvent(num1, { separateNumpad: true }), "Num1");
  assert.equal(eventMatchesShortcut(num1, "1", { separateNumpad: true }), false);
  assert.equal(eventMatchesShortcut(num1, "Num1", { separateNumpad: true }), true);
  assert.equal(eventMatchesShortcut(top1, "Num1", { separateNumpad: true }), false);

  // Shift+1 yields "!" in event.key on US layouts, but Digit1 keeps it canonical as Shift+1.
  const shift1 = { key: "!", code: "Digit1", ctrlKey: false, altKey: false, shiftKey: true, metaKey: false };
  assert.equal(shortcutFromEvent(shift1), "Shift+1");
  assert.equal(eventMatchesShortcut(shift1, "shift + 1"), true);
  assert.equal(eventMatchesShortcut(shift1, "1"), false, "Shift+1 does not fire bare 1");

  // Bare modifier presses or AltGraph never trigger.
  assert.equal(shortcutFromEvent({ key: "Shift", code: "ShiftLeft", shiftKey: true }), "");
  assert.equal(shortcutFromEvent({ key: "@", code: "KeyQ", ctrlKey: true, altKey: true, getModifierState: (m) => m === "AltGraph" }), "");
});

test("zoom clamping and bookmark normalization enforce safe bounds", () => {
  assert.equal(clampZoom(0.01), ZOOM_MIN);
  assert.equal(clampZoom(99), ZOOM_MAX);
  assert.equal(clampZoom("bad"), ZOOM_DEFAULT);
  assert.equal(clampZoom(0.846), 0.85);

  assert.deepEqual(normalizeBookmark(null, "3"), { key: "3", zoom: 1, frame: "here" });
  assert.deepEqual(normalizeBookmark({ key: "", zoom: 2.5, frame: "group" }, "3"), { key: "", zoom: 2.5, frame: "group" });
  assert.deepEqual(normalizeBookmark({ key: "b", zoom: 0.5, frame: "unknown" }), { key: "B", zoom: 0.5, frame: "here" });
});

test("active workflow resolution ignores stale app.graph and isolates background tabs", () => {
  const bmA = makeBookmark("1", { key: "1", title: "Tab A Spot" });
  const graphA = makeGraph("wf-a", [bmA]);

  const bmB = makeBookmark("1", { key: "1", title: "Tab B Spot" });
  const graphB = makeGraph("wf-b", [bmB]);

  // Simulate ComfyUI frontend 1.62 regression where app.graph still points at
  // Tab A while canvas.graph is displaying Tab B.
  const canvas = { graph: graphB, getCurrentGraph: () => graphB };
  const root = displayedRootGraph(canvas, graphA);
  assert.equal(root, graphB);
  assert.equal(sameWorkflow(graphB, root), true);
  assert.equal(sameWorkflow(graphA, root), false);

  const visible = collectBookmarks(root);
  assert.deepEqual(visible.map((e) => e.node.title), ["Tab B Spot"]);
});

test("subgraphs inside the active workflow are traversed with their opening path", () => {
  const rootBm = makeBookmark("1", { key: "1", title: "Root" });
  const innerBm = makeBookmark("2", { key: "2", title: "Inside Subgraph" });
  const root = makeGraph("root", [rootBm]);
  const sub = makeGraph("sub-1", [innerBm], [], root);
  const subHolder = { id: "sg-node", type: "sub-1", subgraph: sub, graph: root };
  root._nodes.push(subHolder);

  assert.equal(sameWorkflow(sub, root), true);
  const found = collectBookmarks(root);
  assert.equal(found.length, 2);
  assert.equal(found[0].node, rootBm);
  assert.deepEqual(found[0].subgraphPath, []);
  assert.equal(found[1].node, innerBm);
  assert.equal(found[1].graph, sub);
  assert.equal(found[1].subgraphPath.length, 1);
  assert.equal(found[1].subgraphPath[0].subgraph, sub);
  assert.equal(found[1].subgraphPath[0].fromNode, subHolder);

  // Even while the user is currently viewing inside `sub`, displayedRootGraph
  // still resolves back to `root` so root bookmarks remain reachable.
  const canvasInsideSub = { graph: sub, getCurrentGraph: () => sub };
  assert.equal(displayedRootGraph(canvasInsideSub), root);
});

test("natural shortcut sorting orders 1-9, 0, numpad, letters, F-keys, chords, then unassigned", () => {
  const keys = ["", "Shift+1", "B", "4", "1", "F2", "0", "2", "A", "Num2"];
  const sorted = [...keys].sort(compareShortcutKeys);
  assert.deepEqual(sorted, ["1", "2", "4", "0", "Num2", "A", "B", "F2", "Shift+1", ""]);

  const b4 = makeBookmark("4", { key: "4", title: "Alpha" });
  const b1 = makeBookmark("1", { key: "1", title: "Zebra" });
  const b2 = makeBookmark("2", { key: "2", title: "Middle" });
  const graph = makeGraph("g", [b4, b1, b2]);
  const ordered = sortBookmarks(collectBookmarks(graph));
  assert.deepEqual(ordered.map((e) => e.node.properties[BOOKMARK_PROPERTY].key), ["1", "2", "4"]);
});

test("smart labeling falls back to containing group title when node title is default", () => {
  const outer = { title: "Whole Pipeline", pos: [0, 0], size: [1200, 800] };
  const inner = { title: "2. Prompt & LoRAs", pos: [100, 100], size: [400, 300] };
  const insideDefault = makeBookmark("1", { key: "2", pos: [120, 120] });
  const insideRenamed = makeBookmark("2", { key: "3", pos: [140, 140], title: "My Prompt" });
  const outsideDefault = makeBookmark("3", { key: "4", pos: [2000, 2000] });
  const graph = makeGraph("g", [insideDefault, insideRenamed, outsideDefault], [outer, inner]);

  // Picks innermost group for nested groups.
  assert.equal(containingGroup(insideDefault, graph), inner);
  assert.equal(bookmarkLabel(insideDefault, graph), "2. Prompt & LoRAs");
  assert.equal(bookmarkLabel(insideRenamed, graph), "My Prompt");
  assert.equal(bookmarkLabel(outsideDefault, graph), "Bookmark 4");
});

test("nextFreeShortcut, duplicateKeys, cycling, and paste reassignment work together", () => {
  const b1 = makeBookmark("1", { key: "1" });
  const b2 = makeBookmark("2", { key: "2" });
  const graph = makeGraph("g", [b1, b2]);
  assert.equal(nextFreeShortcut(collectBookmarks(graph)), "3");

  // Duplicating b1 into the same workflow auto-advances the copy to "3".
  const pastedCopy = makeBookmark("3", { key: "1" });
  graph._nodes.push(pastedCopy);
  const changes = reassignPastedShortcuts([pastedCopy], collectBookmarks(graph));
  assert.equal(changes.length, 1);
  assert.equal(changes[0].node, pastedCopy);
  assert.equal(changes[0].nextKey, "3");

  // Pasting a pair into a blank workflow keeps their original keys intact.
  const fresh1 = makeBookmark("10", { key: "1" });
  const fresh2 = makeBookmark("11", { key: "2" });
  const blank = makeGraph("blank", [fresh1, fresh2]);
  assert.deepEqual(reassignPastedShortcuts([fresh1, fresh2], collectBookmarks(blank)), []);

  // Manual duplicate detection + cycling.
  const dupA = makeBookmark("20", { key: "5" });
  const dupB = makeBookmark("21", { key: "5" });
  const dupGraph = makeGraph("dg", [dupA, dupB]);
  const entries = collectBookmarks(dupGraph);
  assert.deepEqual([...duplicateKeys(entries)], ["5"]);
  assert.equal(pickMatchEntry(entries, null).node, dupA);
  assert.equal(pickMatchEntry(entries, "20").node, dupB);
  assert.equal(pickMatchEntry(entries, "21").node, dupA);
});

test("Here framing clears top bar and left sidebar at any zoom", () => {
  const node = makeBookmark("1", { pos: [1000, 500] });
  const inset = { left: 60, top: 100 };
  for (const zoom of [0.5, 1.0, 2.0]) {
    const view = computeHereView(node, zoom, inset);
    assert.equal(view.scale, zoom);
    // Screen coordinates of the node's title top-left (pos[0], pos[1] - 30):
    const screenX = (node.pos[0] + view.offset[0]) * view.scale;
    const screenY = (node.pos[1] - 30 + view.offset[1]) * view.scale;
    assert.ok(Math.abs(screenX - (inset.left + 18)) < 1e-6, `screenX at ${zoom}x`);
    assert.ok(Math.abs(screenY - (inset.top + 14)) < 1e-6, `screenY at ${zoom}x`);
  }
});

test("Group framing fits and centers the containing group inside open viewport", () => {
  const group = { title: "1. Models", pos: [1000, 200], size: [800, 500] };
  const node = makeBookmark("1", { key: "1", frame: "group", zoom: 1.5, pos: [1020, 240] });
  const graph = makeGraph("g", [node], [group]);
  const viewSize = { width: 1280, height: 720 };
  const inset = { left: 60, top: 100, right: 0, bottom: 0 };

  const target = computeTargetView(node, graph, { key: "1", frame: "group", zoom: 1.5 }, viewSize, inset);
  assert.equal(target.usedGroup, true);
  assert.equal(target.groupTitle, "1. Models");

  // Group center should land at open viewport center.
  const groupCenterX = group.pos[0] + group.size[0] / 2;
  const groupCenterY = group.pos[1] + group.size[1] / 2;
  const screenCenterX = (groupCenterX + target.offset[0]) * target.scale;
  const screenCenterY = (groupCenterY + target.offset[1]) * target.scale;
  const expectedCenterX = (60 + 22) + (1280 - (60 + 22) - 22) / 2;
  const expectedCenterY = (100 + 22) + (720 - (100 + 22) - 22) / 2;
  assert.ok(Math.abs(screenCenterX - expectedCenterX) < 1e-5);
  assert.ok(Math.abs(screenCenterY - expectedCenterY) < 1e-5);

  // Entire group fits inside open viewport.
  assert.ok(group.size[0] * target.scale <= 1280 - 60 - 44 + 1);
  assert.ok(group.size[1] * target.scale <= 720 - 100 - 44 + 1);

  // Outside any group, Group mode falls back cleanly to Here view.
  const orphan = makeBookmark("2", { key: "2", frame: "group", zoom: 0.9, pos: [5000, 5000] });
  graph._nodes.push(orphan);
  const fallback = computeTargetView(orphan, graph, { key: "2", frame: "group", zoom: 0.9 }, viewSize, inset);
  assert.equal(fallback.usedGroup, false);
  assert.equal(fallback.scale, 0.9);
  assert.ok(computeGroupView(null, viewSize, inset) === null);
});

test("isAtView and interpolation support press-again-to-return and smooth glide", () => {
  const target = { graphId: "g1", scale: 1, offset: [-900, -400] };
  assert.equal(isAtView({ graphId: "g1", scale: 1.01, offset: [-895, -405] }, target), true);
  assert.equal(isAtView({ graphId: "g1", scale: 1, offset: [-700, -400] }, target), false);
  assert.equal(isAtView({ graphId: "g2", scale: 1, offset: [-900, -400] }, target), false);

  assert.equal(easeOutCubic(0), 0);
  assert.equal(easeOutCubic(1), 1);
  const mid = interpolateView({ scale: 0.5, offset: [0, 0] }, { scale: 1.5, offset: [100, 200] }, 0.5);
  assert.ok(mid.scale > 1.0 && mid.scale < 1.5);
  assert.ok(mid.offset[0] > 50 && mid.offset[0] < 100);
});

test("a key pressed during a glide counts from where the glide ends", () => {
  const graph = { id: "g1" };
  const midway = { graph, graphId: "g1", scale: 0.8, offset: [-900, -400] };
  const glide = { graph, target: { scale: 1, offset: [-2926, -1874] } };
  assert.deepEqual(restingView(midway, glide), { graph, graphId: "g1", scale: 1, offset: [-2926, -1874] });
  assert.equal(restingView(midway, null), midway);
  assert.equal(restingView(midway, { ...glide, graph: { id: "g2" } }), midway, "a glide in another graph");
  assert.equal(restingView(null, glide), null);
});

test("a second press goes back even when the screen measures differently by then", () => {
  const node = makeBookmark(5, { pos: [3000, 2000] });
  const graph = makeGraph("g1", [node]);
  const data = { key: "1", zoom: 1, frame: "here" };
  const measure = { viewSize: { width: 1800, height: 1100 }, inset: { left: 56, top: 86 } };
  const landed = { graphId: "g1", ...computeHereView(node, 1, measure.inset) };
  const trip = { bookmarkId: 5, measure };

  assert.equal(isReturnPress(landed, trip, node, graph, data), true);
  // Measured again after the landing, 38 px more at the top is another view.
  const again = computeHereView(node, 1, { left: 56, top: 124 });
  assert.equal(isAtView(landed, { graphId: "g1", ...again }), false);

  assert.equal(isReturnPress({ ...landed, offset: [0, 0] }, trip, node, graph, data), false, "panned away");
  assert.equal(isReturnPress(landed, trip, node, graph, { ...data, zoom: 2 }), false, "zoom changed since");
  assert.equal(isReturnPress(landed, { ...trip, bookmarkId: 6 }, node, graph, data), false, "another bookmark's trip");
  assert.equal(isReturnPress(landed, null, node, graph, data), false);
});

test("nodes and the selection toolbox are graph content, not page chrome", () => {
  const inside = (...own) => ({
    closest: (selector) => (selector.split(",").some((part) => own.includes(part.trim())) ? {} : null),
  });
  assert.equal(isGraphContent(inside(".lg-node")), true, "a button in a Nodes 2.0 title bar");
  assert.equal(isGraphContent(inside(".dom-widget")), true, "a panel on a classic node");
  assert.equal(isGraphContent(inside(".selection-toolbox")), true);
  assert.equal(isGraphContent(inside(".actionbar")), false);
  assert.equal(isGraphContent(null), false);
});
