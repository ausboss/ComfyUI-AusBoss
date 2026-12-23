// The timing panel (js/shared/transform_trim.mjs) under a set frame rate:
// real presses, drags, keys and typed values on the panel, against a small
// stand-in for the page. What is checked is what the node stores and the
// count it promises, since that is what the run uses.
import assert from "node:assert/strict";
import test from "node:test";

class Element extends EventTarget {
  constructor(tag) {
    super();
    Object.assign(this, { tagName: tag.toUpperCase(), nodeType: 1, children: [], className: "", dataset: {}, style: { setProperty() {} }, text: "", value: "" });
  }
  get classList() {
    const names = () => this.className.split(/\s+/).filter(Boolean);
    const write = (list) => { this.className = [...new Set(list)].join(" "); };
    return {
      contains: (name) => names().includes(name),
      add: (...more) => write([...names(), ...more]),
      remove: (...gone) => write(names().filter((name) => !gone.includes(name))),
      toggle: (name, on = !names().includes(name)) => { write(on ? [...names(), name] : names().filter((item) => item !== name)); return on; },
    };
  }
  get textContent() { return this.text + this.children.map((child) => child.textContent ?? "").join(""); }
  set textContent(value) { this.text = String(value); this.children = []; }
  append(...nodes) { for (const node of nodes) { node.parentElement = this; this.children.push(node); } }
  replaceChildren(...nodes) { this.text = ""; this.children = []; this.append(...nodes); }
  all() { return this.children.flatMap((child) => [child, ...(child.all?.() ?? [])]); }
  querySelector(selector) { return this.all().find((item) => item.classList?.contains(selector.slice(1))) ?? null; }
  contains(node) { return node === this || this.all().includes(node); }
  closest() { return null; }
  setAttribute(name, value) { this[name] = value; }
  getAttribute(name) { return this[name] ?? null; }
  removeAttribute(name) { delete this[name]; }
  getBoundingClientRect() { return { left: 0, top: 0, width: 1200, height: 20 }; }
  setPointerCapture() {} releasePointerCapture() {} hasPointerCapture() { return true; }
  focus() { document.activeElement = this; this.dispatchEvent(new Event("focus")); }
  blur() { document.activeElement = null; this.dispatchEvent(new Event("blur")); }
  select() {} setSelectionRange() {}
}

globalThis.document = {
  head: new Element("head"), body: new Element("body"), activeElement: null,
  createElement: (tag) => new Element(tag), createTextNode: (text) => ({ nodeType: 3, textContent: text }),
  getElementById: () => null, addEventListener() {}, removeEventListener() {},
};
globalThis.window ??= globalThis;

const { mountTransformTrim } = await import("../js/shared/transform_trim.mjs");

// A four-second source on a 1200 px bar, so 300 px are one second.
function panel({ fps = 60, seconds = 4, linked = {}, ...stored } = {}) {
  const values = { start_seconds: 0, end_seconds: 0, max_frames: 0, every_nth: 1, force_rate: 0, frame_index: 0, ...stored };
  const writes = [];
  const read = (name, fallback) => (name in linked ? linked[name] : values[name] ?? fallback);
  const card = mountTransformTrim({
    get: (name, fallback) => values[name] ?? fallback,
    set: (name, value) => { values[name] = value; writes.push(name); },
    has: (name) => name in values,
    driven: (name) => name in linked,
    number: read,
    metadata: () => ({ fps, frame_count: fps * seconds, duration: seconds }),
    outputRate: () => (read("force_rate", 0) || fps) / read("every_nth", 1),
    isPlaying: () => false, onTogglePlayback() {}, onSeek: (frame) => { values.frame_index = frame; },
    units: () => "f",
  });
  const find = (test) => card.root.all().find(test);
  const rail = find((item) => item.className.includes("trim-rail"));
  const parts = {
    in: find((item) => item["aria-label"] === "Clip IN"), out: find((item) => item["aria-label"] === "Clip OUT"),
    grip: find((item) => item.className.includes("trim-grip")), rail,
  };
  const point = (target, type, time) => {
    const event = new Event(type, { bubbles: true, cancelable: true });
    Object.assign(event, { button: 0, pointerId: 1, clientX: time * 300 });
    Object.defineProperty(event, "target", { value: target });
    rail.dispatchEvent(event);
  };
  return {
    card, values, writes, parts, inputs: card.root.all().filter((item) => item.tagName === "INPUT"),
    press: (part, time) => { point(parts[part], "pointerdown", time); point(parts[part], "pointerup", time); },
    drag: (part, from, to) => { point(parts[part], "pointerdown", from); point(parts[part], "pointermove", to); point(parts[part], "pointerup", to); },
    key: (part, key, shiftKey = false) => { const event = new Event("keydown", { cancelable: true }); Object.assign(event, { key, shiftKey }); parts[part].dispatchEvent(event); },
    frames: () => card.plan().frames,
  };
}

test("moving the start of a whole video leaves the clip open to the end", () => {
  for (const rate of [0, 24, 30, 60, 120]) {
    const p = panel({ force_rate: rate });
    p.drag("in", 0, 0.5);
    assert.deepEqual([p.values.start_seconds, p.values.end_seconds, p.values.max_frames], [0.5, 0, 0], `rate ${rate}`);
    assert.equal(p.frames(), 3.5 * (rate || 60));
  }
});

test("a long clip at a high rate never stores more frames than the node takes", () => {
  const p = panel({ seconds: 480, force_rate: 240 });
  p.drag("in", 0, 1);
  assert.equal(p.values.max_frames, 0);
  p.key("out", "ArrowLeft");
  assert.ok(p.values.max_frames <= 100000, String(p.values.max_frames));
});

test("the arrow keys on OUT step the Duration the way they point", () => {
  const right = panel({ force_rate: 24, max_frames: 24 });
  right.key("out", "ArrowRight", true);
  assert.equal(right.values.max_frames, 25);
  right.key("out", "ArrowRight");
  assert.equal(right.values.max_frames, 49);
  const left = panel({ fps: 24, force_rate: 60, max_frames: 60 });
  left.key("out", "ArrowLeft", true);
  assert.equal(left.values.max_frames, 59);
  left.key("out", "End");
  assert.equal(left.values.max_frames, 240);
  const linked = panel({ linked: { force_rate: 24 }, max_frames: 24 });
  linked.key("out", "ArrowRight", true);
  assert.equal(linked.values.max_frames, 25);
});

test("dragging OUT to the end keeps the last frame", () => {
  const p = panel({ force_rate: 24, every_nth: 5, max_frames: 10 });
  const out = 10 / 4.8;
  p.drag("out", out, 4);
  assert.equal(p.values.max_frames, 20);
});

test("a press on a handle or the grip stores nothing", () => {
  const p = panel({ fps: 24, force_rate: 60, max_frames: 61 });
  p.press("out", 61 / 60);
  p.press("in", 0);
  assert.deepEqual(p.writes, []);
  const free = panel({ fps: 24, force_rate: 60, end_seconds: 1 });
  free.press("grip", 0.5);
  assert.deepEqual(free.writes, []);
});

test("sliding an older start and end keeps the length", () => {
  for (const fps of [24, 30]) {
    const p = panel({ fps, force_rate: 60, end_seconds: 1 });
    p.drag("grip", 0.5, 1.5);
    assert.deepEqual([p.values.start_seconds, p.values.end_seconds], [1, 2]);
    assert.equal(p.frames(), 60);
  }
});

test("OUT is drawn, pressed and played at one place", () => {
  const p = panel({ force_rate: 4, max_frames: 4 });
  assert.equal(p.parts.out.style.left, "25.000%");
  assert.deepEqual(p.card.playback(), { first: 0, last: 59, endSeconds: 1 });
  // The bar where the last sampled frame ends is not the handle.
  p.press("rail", 46 / 60);
  assert.equal(p.values.max_frames, 4);
  assert.equal(p.values.frame_index, 46);
});

test("a linked rate shows its own value", () => {
  const p = panel({ force_rate: 24, linked: { force_rate: 12 } });
  const box = p.inputs.find((input) => input.placeholder === "auto");
  assert.equal(box.value, "12");
  assert.equal(p.frames(), 48);
});
