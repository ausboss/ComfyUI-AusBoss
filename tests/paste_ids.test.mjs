import assert from "node:assert/strict";
import test from "node:test";

import { TARGETS_PROPERTY, describeTargets, findTargets, followTargets, onPasted } from "../js/shared/paste_ids.mjs";
import { repointSwitches, switchTargets } from "../js/shared/workflow_switches.mjs";

const node = (id, type, pos, title = type, more = {}) => ({ id, type, pos, title, ...more });
const put = (graph, ...items) => {
  for (const item of items) item.graph = graph;
  graph._nodes.push(...items);
  return graph;
};
const graphOf = (...items) => put({ _nodes: [], _groups: [] }, ...items);
const maps = (found) => [[...found.nodes], [...found.groups]];

test("a card says what its targets are: kind, title and place from the card", () => {
  const card = node(1, "Card", [100, 100]);
  const graph = graphOf(card, node(5, "Loader", [400, 90]), node(6, "9f0c-uuid", [0, 0], "Box", { subgraph: {} }));
  graph._groups.push({ id: 3, title: "Models", pos: [380, 40] });
  assert.deepEqual(describeTargets(card, { nodes: ["5", 6, 99], groups: [3] }), {
    nodes: { 5: ["Loader", "Loader", 300, -10], 6: ["subgraph", "Box", -100, -100], 99: null },
    groups: { 3: ["group", "Models", 280, -60] },
  });
  assert.equal(describeTargets(card, { nodes: [], groups: [] }), null);
});

test("a whole paste: every target is its copy, not the node that has the old number", () => {
  const source = graphOf(node(1, "Card", [0, 0]), node(39, "uuid-a", [500, 0], "Make", { subgraph: {} }), node(10, "Loader", [0, 200]));
  source._groups.push({ id: 2, title: "Models", pos: [-10, 150] });
  const described = describeTargets(source._nodes[0], { nodes: [39, 10], groups: [2] });
  const card = node(200, "Card", [9000, 50]);
  // 39 and 10 are in use here: another box, and a loader just like the source's.
  const graph = graphOf(
    node(39, "uuid-z", [1, 1], "Other", { subgraph: {} }), node(10, "Loader", [5, 5]),
    card, node(201, "uuid-new", [9500, 50], "Make", { subgraph: {} }), node(202, "Loader", [9000, 250]),
  );
  graph._groups.push({ id: 2, title: "Models", pos: [0, 0] }, { id: 7, title: "Models", pos: [8990, 200] });
  assert.deepEqual(maps(findTargets(card, described, true)), [[["10", 202], ["39", 201]], [["2", 7]]]);
});

test("a card pasted without its nodes finds the only one like it, and lets go of the rest", () => {
  const described = { nodes: { 5: ["Loader", "Main", 1, 1], 6: ["Size", "Size", 2, 2], 7: ["Loader", "Two", 3, 3] } };
  const card = node(200, "Card", [0, 0]);
  const graph = graphOf(
    node(5, "Unrelated", [900, 0]), card, node(31, "Loader", [500, 0], "Main"),
    node(32, "Loader", [600, 0], "Two"), node(33, "Loader", [700, 0], "Two"),
  );
  assert.deepEqual([...findTargets(card, described, true).nodes], [["5", 31], ["6", null], ["7", null]]);
  // On its own in the same workflow it keeps switching the same node.
  assert.deepEqual([...findTargets(node(201, "Card", [50, 50], "Card", { graph }), { nodes: { 31: ["Loader", "Main", 9, 9] } }, true).nodes], []);
});

test("a file that opens keeps its ids; a renumbered box inside a paste is followed", () => {
  const described = { nodes: { 5: ["Loader", "Main", 100, 0] } };
  const card = node(1, "Card", [0, 0]);
  graphOf(card, node(5, "Loader", [700, 0], "Renamed"), node(6, "Loader", [100, 0], "Main"));
  assert.deepEqual([...findTargets(card, described, false).nodes], []);
  const inside = node(1, "Card", [0, 0]);
  graphOf(inside, node(88, "Loader", [100, 0], "Main"));
  assert.deepEqual([...findTargets(inside, described, false).nodes], [["5", 88]]);
  const gone = node(1, "Card", [0, 0]);
  graphOf(gone, node(9, "Size", [100, 0]));
  assert.deepEqual([...findTargets(gone, described, false).nodes], []);
});

test("a target deleted before the copy is let go by the paste, never met by its number", () => {
  const source = graphOf(node(1, "Card", [0, 0]), node(2, "Upscale", [300, 0]));
  const described = JSON.parse(JSON.stringify(describeTargets(source._nodes[0], { nodes: [2, 3], groups: [4] })));
  const card = node(200, "Card", [1000, 0]);
  const graph = graphOf(node(3, "KSampler", [0, 0]), card, node(201, "Upscale", [1300, 0]));
  graph._groups.push({ id: 4, title: "Other", pos: [0, 0] });
  const { nodes, groups } = findTargets(card, described, true);
  const [entry] = repointSwitches({ switches: [{ id: 1, title: "Finish", nodes: [2, 3], groups: [4] }] }, nodes, groups).switches;
  assert.deepEqual([entry.nodes, entry.groups], [[201], []]);
  // Inside a pasted box nothing says it is a paste, but node 3 was not there.
  assert.deepEqual(maps(findTargets(card, described, false)), [[["2", 201], ["3", null]], [["4", null]]]);
  // A file that opens is left as it was saved.
  assert.deepEqual(maps(findTargets(source._nodes[0], described, false)), [[], []]);
});

// The way the frontend copies: serialize, configure a copy that is in no
// graph, serialize that one, then configure the pasted node with id -1.
test("copy, then paste, through the node's own callbacks", async () => {
  class Card {
    constructor(id, pos) {
      Object.assign(this, { id, pos, type: "Card", title: "Card", properties: {} });
    }
    serialize() {
      const saved = { id: this.id, pos: [...this.pos], properties: structuredClone(this.properties) };
      this.onSerialize?.(saved);
      return saved;
    }
    configure(saved) {
      this.properties = structuredClone(saved.properties);
      this.onConfigure?.(saved);
    }
  }
  const pastes = [];
  const chainCallback = (proto, name, fn) => {
    const prior = proto[name];
    proto[name] = function (...args) {
      prior?.apply(this, args);
      fn.apply(this, args);
    };
  };
  followTargets(Card, {
    chainCallback,
    targets: (card) => switchTargets(card.properties.set),
    follow(card, nodes, groups) {
      card.properties.set = repointSwitches(card.properties.set, nodes, groups) ?? card.properties.set;
    },
  });
  onPasted(Card, chainCallback, (cards) => pastes.push(cards.length));

  const card = new Card(1, [0, 0]);
  graphOf(card, node(39, "Loader", [300, 0]), node(40, "Size", [600, 0]));
  card.properties.set = { switches: [{ id: 1, title: "VRAM", nodes: [40], on: { 39: { name: "a" } }, off: { 39: { name: "b" } } }] };
  const copy = new Card(undefined, [0, 0]);
  copy.configure(card.serialize());
  const clip = copy.serialize();
  assert.equal(TARGETS_PROPERTY in card.properties, false);
  await null;

  const pasted = new Card(undefined, [0, 0]);
  pasted.configure({ ...clip, id: -1 });
  Object.assign(pasted, { id: 71, pos: [1000, 500] });
  graphOf(node(39, "Other", [0, 0]), pasted, node(72, "Loader", [1300, 500]));
  await null;
  const [entry] = pasted.properties.set.switches;
  assert.deepEqual(Object.keys(entry.on), ["72"]);
  assert.deepEqual(Object.keys(entry.off), ["72"]);
  // Not copied and not here: let go, so no unrelated node 40 is ever switched.
  assert.deepEqual(entry.nodes, []);
  assert.equal(TARGETS_PROPERTY in pasted.properties, false);
  assert.deepEqual(pastes, [1]);
});
