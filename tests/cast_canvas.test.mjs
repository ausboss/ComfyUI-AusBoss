// Cast Canvas: the face's arithmetic (js/shared/cast_canvas_math.mjs).

import assert from "node:assert/strict";
import test from "node:test";

import {
  GRID, PALETTE, STRENGTH_MAX, STRENGTH_MIN, allOverlaps, bigEnough, createHistory, downstreamIds, holdsGround, loraLabel, loraMatches, nextColor,
  ownerOf, parseCanvas, pickerGroups, record, redo, seal, serializeCanvas, setOwner, shapeMenu, shownOverlaps, splitWords,
  sizeFor, sizeForMegapixels, sizeForPicture, sizeForShape, sizeMenu, snapBoxes, undo,
  addedBoxRect, loraChipText, loraShortName, starterBoxes,
} from "../js/shared/cast_canvas_math.mjs";

const box = (id, kind, x, y, w, h, extra = {}) => ({ id, kind, caption: "", words: "", x, y, w, h, color: "#ffffff", on: true, loras: [], ...extra });
const lora = (name, extra = {}) => ({ name, strength: 1, on: true, ...extra });

test("the overlap goes to the picked box, else the one that holds ground, else the front one", () => {
  const person = box("p", "person", 0, 0, 0.5, 0.5);
  const thing = box("o", "object", 0.25, 0.25, 0.5, 0.5);
  const other = box("q", "person", 0.25, 0.25, 0.5, 0.5);
  // A person holds ground over a plain object, wherever it sits in the list.
  assert.equal(ownerOf([person, thing], [], 0, 1), 0);
  assert.equal(ownerOf([thing, person], [], 0, 1), 1);
  // Two people: the front one (later in the list).
  assert.equal(ownerOf([person, other], [], 0, 1), 1);
  // An object with a LoRA holds ground too.
  const styled = { ...thing, loras: [lora("hat.safetensors")] };
  assert.equal(ownerOf([person, styled], [], 0, 1), 1);
  // A LoRA that is off, at 0, or unnamed does not count.
  for (const dead of [lora("a", { on: false }), lora("a", { strength: 0 }), lora("")]) {
    assert.equal(holdsGround({ ...thing, loras: [dead] }), false);
  }
  // A pick wins over both rules.
  assert.equal(ownerOf([person, other], [{ a: "q", b: "p", owner: "p" }], 0, 1), 0);
  assert.equal(ownerOf([person, thing], setOwner([], "p", "o", "o"), 0, 1), 1);
});

test("only overlaps that matter are marked", () => {
  const a = box("a", "person", 0, 0, 0.5, 0.5);
  const b = box("b", "person", 0.25, 0.25, 0.5, 0.5);
  const plain = box("c", "object", 0, 0.8, 0.15, 0.15);
  const plain2 = box("d", "object", 0.1, 0.85, 0.15, 0.1);
  const hat = box("h", "object", 0.1, 0.1, 0.1, 0.1);
  const shown = shownOverlaps([a, b, plain, plain2, hat], []);
  // a×b: two people. plain×plain2: neither holds ground. hat inside a: tucked.
  assert.deepEqual(shown.map(({ i, j }) => `${i}-${j}`), ["0-1"]);
  assert.equal(shown[0].owner, 1);
  // Once an owner is picked for the hat, it is shown.
  const picked = shownOverlaps([a, b, plain, plain2, hat], [{ a: "h", b: "a", owner: "h" }]);
  assert.ok(picked.some(({ i, j, owner }) => i === 0 && j === 4 && owner === 4));
  // A box that is off takes no part.
  assert.deepEqual(shownOverlaps([a, { ...b, on: false }], []), []);
  // Boxes that only touch do not overlap.
  assert.deepEqual(shownOverlaps([a, box("e", "person", 0.5, 0, 0.5, 0.5)], []), []);
});

test("the box editor offers every crossing pair, a hat inside a person too", () => {
  const a = box("a", "person", 0, 0, 0.5, 0.5);
  const hat = box("h", "object", 0.1, 0.1, 0.1, 0.1);
  const sign = box("s", "text", 0.2, 0.2, 0.1, 0.1);
  const far = box("f", "object", 0.8, 0.8, 0.1, 0.1);
  const pairs = allOverlaps([a, hat, sign, far], []);
  assert.deepEqual(pairs.map(({ i, j }) => `${i}-${j}`), ["0-1", "0-2"]);
  // The person keeps them until the hat is picked; then the hat does.
  assert.equal(pairs[0].owner, 0);
  const picked = allOverlaps([a, hat, sign, far], setOwner([], "a", "h", "h"));
  assert.equal(picked[0].owner, 1);
  assert.equal(picked[0].chosen, true);
  assert.deepEqual(allOverlaps([a, { ...hat, on: false }], []), []);
});

test("a LoRA strength runs below 0 and past 2, for slider LoRAs", () => {
  assert.ok(STRENGTH_MIN <= -10 && STRENGTH_MAX >= 10);
  const cast = parseCanvas(JSON.stringify({ boxes: [box("a", "person", 0, 0, 0.5, 0.5, { loras: [lora("slider", { strength: -3.5 }), lora("big", { strength: 4 })] })] }));
  assert.deepEqual(cast.boxes[0].loras.map((item) => item.strength), [-3.5, 4]);
  assert.equal(holdsGround(cast.boxes[0]), true);
});

test("setOwner keeps one entry per pair, and a deleted box takes its entries along", () => {
  let overlaps = setOwner([], "a", "b", "a");
  overlaps = setOwner(overlaps, "b", "a", "b");
  assert.deepEqual(overlaps, [{ a: "b", b: "a", owner: "b" }]);
  const text = serializeCanvas({ boxes: [box("a", "person", 0, 0, 0.5, 0.5)], overlaps, scene_loras: [], scene_scope: "everywhere" });
  assert.deepEqual(JSON.parse(text).overlaps, []);
});

test("menus: every shape and size, plus the current size when it is none of them", () => {
  assert.deepEqual(sizeFor({ w: 1, h: 1 }, 1), [1024, 1024]);
  for (const [w, h] of [sizeFor({ w: 16, h: 9 }, 2), sizeFor({ w: 21, h: 9 }, 4), sizeFor({ w: 4, h: 5 }, 1.5)]) {
    assert.equal(w % GRID, 0);
    assert.equal(h % GRID, 0);
    assert.ok(w <= 4096 && h <= 4096 && w >= 256 && h >= 256);
  }
  assert.equal(shapeMenu(1024, 1024).value, "1:1");
  assert.equal(shapeMenu(...sizeFor({ w: 4, h: 5 }, 1)).value, "4:5");
  assert.equal(sizeMenu(...sizeFor({ w: 16, h: 9 }, 2)).value, "2");
  const odd = shapeMenu(1120, 800);
  assert.equal(odd.value, "custom");
  assert.equal(odd.entries[0].label, "7:5");
  assert.equal(odd.entries.length, 11);
  const big = sizeMenu(2048, 1600);
  assert.equal(big.value, "custom");
  assert.equal(big.entries[0].label, "3.13 MP");
});

test("a shape keeps the megapixels and a size keeps the shape", () => {
  const [w, h] = sizeForShape("16:9", 1024, 1024);
  assert.deepEqual([w, h], sizeFor({ w: 16, h: 9 }, 1));
  assert.deepEqual(sizeForMegapixels(2, w, h), sizeFor({ w: 16, h: 9 }, 2));
  // A picture's shape at the canvas's megapixels.
  const [pw, ph] = sizeForPicture(3000, 2000, 1024, 1024);
  assert.ok(Math.abs(pw / ph - 1.5) < 0.02);
  assert.ok(Math.abs((pw * ph) / (1024 * 1024) - 1) < 0.03);
  // Clamped to 256..4096.
  for (const side of sizeFor({ w: 21, h: 1 }, 4)) assert.ok(side >= 256 && side <= 4096);
});

test("boxes snap to the 16 px grid of a new size and never vanish", () => {
  const [snapped, thin] = snapBoxes([box("a", "person", 0.1013, 0.2, 0.3, 0.41), box("b", "object", 0.5, 0.5, 0.001, 0.001)], 1024, 768);
  for (const value of [snapped.x * 1024, (snapped.x + snapped.w) * 1024, snapped.y * 768, (snapped.y + snapped.h) * 768]) {
    assert.ok(Math.abs(value - Math.round(value / GRID) * GRID) < 1e-6, `${value} is off the grid`);
  }
  assert.ok(thin.w * 1024 >= GRID - 1e-6 && thin.h * 768 >= GRID - 1e-6);
  // A box at the far edge of a side that is not whole cells keeps the edge.
  const [edge] = snapBoxes([box("c", "person", 0.5, 0, 0.5, 1)], 1000, 1000);
  assert.ok(Math.abs(edge.x + edge.w - 1) < 1e-9);
  // A click is not a box: less than two cells either way is dropped.
  assert.equal(bigEnough({ x0: 0, y0: 0, x1: 16, y1: 64 }), false);
  assert.equal(bigEnough({ x0: 0, y0: 0, x1: 32, y1: 32 }), true);
});

test("new boxes take the first colour no box has", () => {
  assert.equal(nextColor([]), PALETTE[0]);
  assert.equal(nextColor([{ color: PALETTE[0] }, { color: PALETTE[2] }]), PALETTE[1]);
});

test("typing and sliding fold into one undo step until it is sealed", () => {
  const h = createHistory({ canvas: "0", width: 1024, height: 1024 });
  record(h, { canvas: "1", width: 1024, height: 1024 });
  record(h, { canvas: "1a", width: 1024, height: 1024 }, "caption:x");
  record(h, { canvas: "1ab", width: 1024, height: 1024 }, "caption:x");
  record(h, { canvas: "1abc", width: 1024, height: 1024 }, "caption:x");
  assert.equal(h.past.length, 2);
  seal(h);
  record(h, { canvas: "1abcd", width: 1024, height: 1024 }, "caption:x");
  assert.equal(h.past.length, 3);
  assert.equal(undo(h).canvas, "1abc");
  assert.equal(undo(h).canvas, "1");
  assert.equal(redo(h).canvas, "1abc");
  // A new change drops the redo steps; the same state is not a step.
  record(h, { canvas: "2", width: 1024, height: 1024 });
  assert.equal(redo(h), null);
  assert.equal(record(h, { canvas: "2", width: 1024, height: 1024 }), false);
  // A hundred steps at most.
  const long = createHistory({ canvas: "", width: 1, height: 1 });
  for (let n = 0; n < 150; n += 1) record(long, { canvas: String(n), width: 1, height: 1 });
  assert.equal(long.past.length, 100);
});

test("the saved form reads back what it wrote and survives junk", () => {
  const cast = parseCanvas(JSON.stringify({
    boxes: [
      { id: "a", kind: "person", caption: "a woman", x: 0.1, y: 0.1, w: 0.3, h: 0.5, color: "#AABBCC", loras: [{ name: "x.safetensors", strength: 0.8 }] },
      { id: "a", kind: "nonsense", x: 0.5, y: 0.5, w: 0.2, h: 0.2 },
      { x: "no" }, null,
    ],
    overlaps: [{ a: "a", b: "gone", owner: "a" }],
    scene_scope: "outside",
  }));
  assert.equal(cast.boxes.length, 2);
  assert.notEqual(cast.boxes[1].id, "a");
  assert.equal(cast.boxes[1].kind, "object");
  assert.equal(cast.boxes[0].color, "#aabbcc");
  assert.deepEqual(cast.boxes[0].loras, [{ name: "x.safetensors", strength: 0.8, on: true }]);
  assert.deepEqual(cast.overlaps, []);
  assert.equal(cast.scene_scope, "outside");
  assert.deepEqual(parseCanvas(serializeCanvas(cast)), cast);
  assert.deepEqual(parseCanvas("{broken").boxes, []);
  assert.deepEqual(parseCanvas("").boxes, []);
});

test("canvas type, medium, tags and colors are saved, and leave no trace when unused", () => {
  const raw = {
    boxes: [{ id: "a", kind: "person", x: 0, y: 0, w: 0.5, h: 0.5, tags: ["hero", " ", 3], palette: ["#ff8800", " teal "] }],
    summary: { canvas: "multi_panel", meta: ["comic"], palette: ["#112233"] },
  };
  const cast = parseCanvas(JSON.stringify(raw));
  assert.deepEqual(cast.summary, raw.summary);
  assert.deepEqual([cast.boxes[0].tags, cast.boxes[0].palette], [["hero"], ["#ff8800", "teal"]]);
  assert.deepEqual(parseCanvas(serializeCanvas(cast)), cast);
  assert.equal(parseCanvas('{"summary":{"canvas":"grid"}}').summary.canvas, "single");
  const plain = JSON.parse(serializeCanvas(parseCanvas({ boxes: [box("a", "person", 0, 0, 0.5, 0.5)] })));
  assert.deepEqual(Object.keys(plain), ["boxes", "overlaps", "scene_loras", "scene_scope"]);
  assert.ok(!("tags" in plain.boxes[0]) && !("palette" in plain.boxes[0]));
});

test("a typed list splits at commas and drops the empty parts", () => {
  assert.deepEqual(splitWords(" poster, studio photography ,, "), ["poster", "studio photography"]);
  assert.deepEqual(splitWords("rgb(255, 136, 0), teal"), ["rgb(255, 136, 0)", "teal"]);
  assert.deepEqual(splitWords(""), []);
});

test("the LoRA picker matches every word, keeps to the node's model, and groups by folder", () => {
  const loras = [
    { name: "people/anna_v2.safetensors", family: "moss" },
    { name: "people/bob.safetensors", family: "krea2" },
    { name: "style/anna_paint.safetensors", family: "moss" },
    { name: "loose.safetensors", family: null },
  ];
  assert.equal(loraMatches("people/anna_v2.safetensors", "ANNA v2"), true);
  assert.equal(loraMatches("people/anna_v2.safetensors", "anna bob"), false);
  assert.deepEqual(pickerGroups(loras, { family: "moss" }).map((g) => [g.folder, g.names.length]), [["people", 1], ["style", 1]]);
  assert.deepEqual(pickerGroups(loras, { family: "moss", others: true }).map((g) => g.folder), ["people", "style", ""]);
  assert.deepEqual(pickerGroups(loras, { family: "moss", query: "paint" })[0].names, ["style/anna_paint.safetensors"]);
  assert.equal(loraLabel("people/anna_v2.safetensors"), "anna_v2");
});

// A tiny graph in the shape the frontend gives: links in a Map, subgraph
// nodes holding a graph whose input node is -10 and output node -20.
function graph(nodes, links) {
  return {
    nodes,
    links: new Map(links.map(([id, origin_id, origin_slot, target_id, target_slot]) => [id, { id, origin_id, origin_slot, target_id, target_slot }])),
    getNodeById(id) { return nodes.find((node) => String(node.id) === String(id)) ?? null; },
  };
}

test("the nodes after the canvas are found through subgraphs, by slot", () => {
  const canvas = { id: 1 };
  const sampler = { id: 2 };
  const decode = { id: 4 };
  const save = { id: 5 };
  const unrelated = { id: 9 };
  // Inside subgraph node 3: input 0 goes to 4, whose picture leaves by output 0;
  // input 1 feeds node 6 only.
  const inner = graph([decode, { id: 6 }, { id: 7 }], [[1, -10, 0, 4, 0], [2, 4, 0, -20, 0], [3, -10, 1, 6, 0], [4, 7, 0, -20, 1]]);
  const box = { id: 3, subgraph: inner };
  const root = graph([canvas, sampler, box, save, unrelated, { id: 8 }], [
    [10, 1, 0, 2, 0], [11, 2, 0, 3, 0], [12, 3, 0, 5, 0], [13, 9, 0, 3, 1], [14, 3, 1, 8, 0],
  ]);
  assert.deepEqual(downstreamIds(root, canvas), ["2", "3:4", "5"]);
  // From inside the subgraph out again.
  assert.deepEqual(downstreamIds(root, decode), ["5"]);
});

test("a box's LoRA chip names the first LoRA that runs, short, with its strength and how many more", () => {
  assert.equal(loraShortName("krea2/Tifa-L-800_000003200.safetensors"), "Tifa-L-800");
  assert.equal(loraShortName("krea2\\ellieW-part2-krea-v1_000003000.safetensors"), "ellieW-part2-krea-v1");
  assert.equal(loraShortName("styles/neon-step00002000.safetensors"), "neon");
  assert.equal(loraShortName("styles/neon_epoch12.safetensors"), "neon");
  assert.equal(loraShortName("hat_123456.safetensors"), "hat");
  // A short number is part of the name; a name that is only a number keeps it.
  assert.equal(loraShortName("photo_2024.safetensors"), "photo_2024");
  assert.equal(loraShortName("style-v2.safetensors"), "style-v2");
  assert.equal(loraShortName("000003200.safetensors"), "000003200");
  assert.equal(loraChipText([]), "");
  assert.equal(loraChipText([lora("a/Tifa_000003200.safetensors")]), "Tifa");
  assert.equal(loraChipText([lora("Tifa.safetensors", { strength: 0.8 })]), "Tifa 0.8");
  assert.equal(loraChipText([lora("Tifa.safetensors", { strength: -2 }), lora("b"), lora("c")]), "Tifa -2 +2");
  // Off, at 0 or unnamed: not on the chip, as the run leaves them out.
  assert.equal(loraChipText([lora("off", { on: false }), lora("zero", { strength: 0 }), lora("Real")]), "Real");
});

test("a new canvas holds two people, one in each half, on the grid and apart", () => {
  for (const [width, height] of [[1024, 1024], [1536, 1024], [832, 1216]]) {
    const boxes = starterBoxes(width, height);
    assert.equal(boxes.length, 2);
    const [left, right] = boxes;
    assert.ok(boxes.every((box) => box.kind === "person" && box.caption === "" && box.loras.length === 0 && box.on));
    // The list draws a new box's fields before anything was read back.
    assert.deepEqual(Object.keys(left).sort(), Object.keys(parseCanvas({ boxes }).boxes[0]).sort());
    assert.notEqual(left.id, right.id);
    assert.notEqual(left.color, right.color);
    assert.ok(left.x > 0 && left.x + left.w <= 0.5 && right.x >= 0.5 && right.x + right.w < 1);
    for (const box of boxes) {
      for (const [at, side] of [[box.x, width], [box.y, height], [box.x + box.w, width], [box.y + box.h, height]]) {
        assert.equal(Math.round(at * side) % GRID, 0, `${width}x${height}: edge off the grid`);
      }
    }
    // It reads back as it was made.
    assert.equal(parseCanvas(serializeCanvas({ boxes, overlaps: [], scene_loras: [], scene_scope: "everywhere" })).boxes.length, 2);
  }
});

test("Add a box puts a new box where no box starts yet", () => {
  const first = addedBoxRect([], 1024, 1024);
  assert.ok(first.w > 0.2 && first.h > 0.5 && first.x + first.w <= 1 && first.y + first.h <= 1);
  const second = addedBoxRect([first], 1024, 1024);
  assert.ok(second.x !== first.x || second.y !== first.y);
  const third = addedBoxRect([first, second], 1024, 1024);
  assert.ok([first, second].every((box) => box.x !== third.x || box.y !== third.y));
});
