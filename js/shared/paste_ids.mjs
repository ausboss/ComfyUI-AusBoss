// Nodes that remember other nodes by id, and copy and paste. A paste gives
// every node and group a new id, and so do duplicate, Alt + drag, inserting a
// saved workflow and pasting a subgraph box whose inside clashes with ids in
// use. A card that names other nodes (Workflow Switches, a Callout's links)
// would keep naming the old ids: pasted into another workflow they name
// nothing, or an unrelated node that has the number.
//
// The frontend has no event for this, and the methods that did the work have
// moved from release to release (since 1.61 a paste passes no method of the
// canvas at all). So the card itself writes down what its targets are when it
// is serialized, which every copy does: kind, title, and where each one sits
// from the card. A paste moves everything by the same amount, so the copy of
// a target is the node of that kind at that same place.
//
// No app import, so tests/paste_ids.test.mjs runs it under node:test; the
// caller hands in chainCallback from js/shared/index.mjs.

export const TARGETS_PROPERTY = "ausboss_targets";
const PENDING = "__ausbossTargets";

// The frontend configures a pasted node with this id, and gives it a real one.
export const isPasted = (saved) => Number(saved?.id) === -1;

// A pasted subgraph box gets a new type, so every box counts as one kind.
const kindOf = (node) => (node?.isSubgraphNode?.() || node?.subgraph ? "subgraph" : String(node?.type ?? ""));

const placeOf = (item) => [Number(item?.pos?.[0]) || 0, Number(item?.pos?.[1]) || 0];

function itemsOf(graph) {
  return {
    nodes: [...(graph?._nodes ?? graph?.nodes ?? [])].map((item) => ({ item, kind: kindOf(item) })),
    groups: [...(graph?._groups ?? graph?.groups ?? [])].map((item) => ({ item, kind: "group" })),
  };
}

// What the targets of `node` are, by id: { nodes: { id: [kind, title, dx, dy] },
// groups: {...} }, or null when it names none. A target that is not in the
// graph (deleted since) is null: its number may be anybody's after a paste.
export function describeTargets(node, targets) {
  const items = itemsOf(node?.graph);
  const [x, y] = placeOf(node);
  const described = {};
  for (const side of ["nodes", "groups"]) {
    const wanted = new Set([...(targets?.[side] ?? [])].map(String));
    const gone = Object.fromEntries([...wanted].map((id) => [id, null]));
    const entries = items[side]
      .filter(({ item }) => wanted.has(String(item.id)))
      .map(({ item, kind }) => {
        const at = placeOf(item);
        return [String(item.id), [kind, String(item.title ?? ""), Math.round(at[0] - x), Math.round(at[1] - y)]];
      });
    if (wanted.size) described[side] = { ...gone, ...Object.fromEntries(entries) };
  }
  return Object.keys(described).length ? described : null;
}

// Where the described targets are now: { nodes, groups }, each a Map from the
// old id (as text) to the new one, or to null for a target that is not here
// and whose id must not be used. A target that needs no change is left out.
//
// Pasted: the copy at the same place, else the node the id names if it is the
// same kind with the same title, else the only node like it, else null.
// Not pasted (opened, undone, or inside a pasted box): the id counts unless it
// names a node of another kind, or none.
export function findTargets(node, described, pasted) {
  const items = itemsOf(node?.graph);
  const [x, y] = placeOf(node);
  const found = { nodes: new Map(), groups: new Map() };
  for (const side of ["nodes", "groups"]) {
    for (const [id, hint] of Object.entries(described?.[side] ?? {})) {
      // Not there when it was saved: a node with its number now is another
      // one (the inside of a pasted box is renumbered without saying so).
      if (hint === null && (pasted || items[side].some((entry) => String(entry.item.id) === id))) found[side].set(id, null);
      if (!Array.isArray(hint)) continue;
      const [kind, title, dx, dy] = hint;
      const alike = items[side].filter((entry) => entry.kind === kind && entry.item !== node).map((entry) => entry.item);
      const named = alike.find((item) => String(item.id) === id);
      const here = alike.filter((item) => {
        const at = placeOf(item);
        return Math.abs(at[0] - x - dx) <= 2 && Math.abs(at[1] - y - dy) <= 2;
      });
      const sameTitle = alike.filter((item) => String(item.title ?? "") === title);
      // The newest of several at one place: a second paste on top of a first.
      const copy = here.filter((item) => sameTitle.includes(item)).at(-1) ?? here.at(-1);
      let target;
      if (!pasted && named) target = named;
      else target = copy ?? (sameTitle.includes(named) ? named : undefined) ?? (sameTitle.length === 1 ? sameTitle[0] : undefined);
      if (target === undefined) {
        if (pasted) found[side].set(id, null);
      } else if (String(target.id) !== id) {
        found[side].set(id, target.id);
      }
    }
  }
  return found;
}

function settle(node, follow) {
  const pending = node[PENDING];
  // A copy being made on its way to the clipboard is in no graph.
  if (!pending || !node.graph) return;
  delete node[PENDING];
  delete node.properties?.[TARGETS_PROPERTY];
  const { nodes, groups } = findTargets(node, pending.described, pending.pasted);
  if (nodes.size || groups.size) follow(node, nodes, groups);
}

// Makes a node type follow its targets. `targets(node)` names them now, as
// { nodes: [ids], groups: [ids] }; `follow(node, nodes, groups)` gets the maps
// of findTargets when any id has to change. Call it before the type's own
// onConfigure is chained, so that one reads the new ids.
export function followTargets(nodeType, { chainCallback, targets, follow }) {
  const proto = nodeType.prototype;
  chainCallback(proto, "onSerialize", function (saved) {
    settle(this, follow);
    if (!this.graph || !saved) return;
    const described = describeTargets(this, targets(this));
    if (described) saved.properties = { ...saved.properties, [TARGETS_PROPERTY]: described };
    else if (saved.properties) delete saved.properties[TARGETS_PROPERTY];
  });
  chainCallback(proto, "onConfigure", function (saved) {
    const described = saved?.properties?.[TARGETS_PROPERTY];
    delete this[PENDING];
    if (!described || typeof described !== "object") return;
    this[PENDING] = { described, pasted: isPasted(saved) };
    // Once the whole paste or file is in and at its place.
    queueMicrotask(() => settle(this, follow));
  });
}

// Runs `handler(nodes)` once per paste, with the pasted nodes of this type.
export function onPasted(nodeType, chainCallback, handler) {
  let batch = null;
  chainCallback(nodeType.prototype, "onConfigure", function (saved) {
    if (!isPasted(saved)) return;
    if (!batch) {
      batch = [];
      queueMicrotask(() => {
        const pasted = batch.filter((node) => node.graph);
        batch = null;
        if (pasted.length) handler(pasted);
      });
    }
    batch.push(this);
  });
}
