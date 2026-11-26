import assert from "node:assert/strict";
import test from "node:test";

import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import {
  canScrollFurther, dragCarriesFiles, graphDragStarts, isAppShortcut, isWeightShortcut, keepKeyInField, panelKeepsWheel,
  panelNeedsDropHelp, panelRoot, vueBoxKeepsWheel,
} from "../js/shared/canvas_passthrough.mjs";

const box = (over = {}) => ({ scrollHeight: 300, clientHeight: 100, scrollTop: 0, ...over });

test("a box that can still scroll the way the wheel turns keeps the wheel", () => {
  assert.equal(canScrollFurther(box(), 100), true, "at the top, wheel down");
  assert.equal(canScrollFurther(box(), -100), false, "at the top, wheel up");
  assert.equal(canScrollFurther(box({ scrollTop: 200 }), 100), false, "at the bottom, wheel down");
  assert.equal(canScrollFurther(box({ scrollTop: 200 }), -100), true, "at the bottom, wheel up");
  assert.equal(canScrollFurther(box({ scrollHeight: 100 }), 100), false, "nothing to scroll");
  assert.equal(canScrollFurther(null, 100), false);
});

test("the graph gets the wheel unless the panel has a use for it", () => {
  const root = { tagName: "DIV", parentElement: null };
  const stage = { tagName: "DIV", parentElement: root };
  const list = { tagName: "DIV", parentElement: root, ...box() };
  const field = { tagName: "INPUT", parentElement: root };
  const styleOf = (el) => ({ overflowY: el === list ? "auto" : "visible" });
  const ctx = (extra = {}) => ({ root, styleOf, ...extra });
  assert.equal(panelKeepsWheel(stage, { deltaY: -100 }, ctx()), false, "plain picture stage");
  assert.equal(panelKeepsWheel(list, { deltaY: 100 }, ctx()), true, "list with room to scroll");
  assert.equal(panelKeepsWheel(list, { deltaY: -100 }, ctx()), false, "list at its top, wheel up zooms");
  assert.equal(panelKeepsWheel(field, { deltaY: 100 }, ctx()), false, "idle field");
  // A text box with the cursor in it and nothing to scroll: the graph zooms
  // (issue #115, the prompt box in a workflow).
  assert.equal(panelKeepsWheel(field, { deltaY: 100 }, ctx({ activeElement: field })), false, "field being typed in, nothing to scroll");
  const prompt = { tagName: "TEXTAREA", parentElement: root, ...box() };
  const scrolls = (el) => ({ overflowY: el === prompt || el === list ? "auto" : "visible" });
  assert.equal(panelKeepsWheel(prompt, { deltaY: 100 }, ctx({ styleOf: scrolls })), true, "long text still scrolls");
  assert.equal(panelKeepsWheel(prompt, { deltaY: -100 }, ctx({ styleOf: scrolls })), false, "long text at its top, wheel up zooms");
  assert.equal(panelKeepsWheel(list, { deltaY: 100, ctrlKey: true }, ctx()), false, "Ctrl + wheel and pinch always zoom the graph");
});

test("middle button and Ctrl+Shift drag go to the graph; ordinary clicks do not", () => {
  const on = { dragZoomEnabled: true };
  assert.equal(graphDragStarts({ button: 1, buttons: 4 }, on), true);
  assert.equal(graphDragStarts({ button: 0, buttons: 1, ctrlKey: true, shiftKey: true }, on), true);
  assert.equal(graphDragStarts({ button: 0, buttons: 1, ctrlKey: true, shiftKey: true }, { dragZoomEnabled: false }), false, "shortcut switched off");
  assert.equal(graphDragStarts({ button: 0, buttons: 1, ctrlKey: true, shiftKey: true, altKey: true }, on), false);
  assert.equal(graphDragStarts({ button: 0, buttons: 1 }, on), false, "a plain click is the panel's");
  assert.equal(graphDragStarts({ button: 0, buttons: 1, ctrlKey: true }, on), false);
});

test("horizontal wheel stays in a scrollable code block until its edge", () => {
  const root = { parentElement: null };
  const code = {
    tagName: "PRE", parentElement: root,
    scrollWidth: 1000, clientWidth: 200, scrollLeft: 0,
    scrollHeight: 50, clientHeight: 50, scrollTop: 0,
  };
  const context = { root, styleOf: () => ({ overflowX: "auto", overflowY: "auto" }) };
  const keeps = (deltaX, deltaY = 0) => panelKeepsWheel(code, { deltaX, deltaY }, context);
  assert.equal(keeps(80), true);
  assert.equal(keeps(-80), false);
  code.scrollLeft = 400;
  assert.equal(keeps(-80), true);
  assert.equal(keeps(80, 80), true, "diagonal scroll with horizontal room");
  code.scrollLeft = 800;
  assert.equal(keeps(80), false);
  assert.equal(keeps(-80), true);
  code.scrollWidth = 200;
  assert.equal(keeps(80), false);
  code.scrollWidth = 1000;
  context.styleOf = () => ({ overflowX: "hidden" });
  assert.equal(keeps(-80), false, "hidden overflow cannot keep the wheel");
});

test("only the pack's own panels count, in both node renderers", () => {
  const chain = (host, ...classes) => {
    let parent = host;
    return classes.map((className) => (parent = { className, parentElement: parent, closest: (sel) => (sel === ".dom-widget, .lg-node-widgets" ? host : null) }));
  };
  const widgetHost = { className: "dom-widget", parentElement: null };
  const [root, inner] = chain(widgetHost, "ausboss-compare-root h-full", "ausboss-compare-stage");
  assert.equal(panelRoot(inner), root, "classic node: the outermost ausboss- element");
  const vueHost = { className: "lg-node-widgets grid", parentElement: null };
  const [wrap, vueRoot, vueInner] = chain(vueHost, "flex flex-col", "ausboss-card", "ausboss-card-row");
  assert.equal(panelRoot(vueInner), vueRoot, "Nodes 2.0: past the frontend's own wrapper");
  assert.equal(wrap.className, "flex flex-col");
  const [foreign] = chain(widgetHost, "comfy-multiline-input");
  assert.equal(panelRoot(foreign), null, "core widget");
  assert.equal(panelRoot({ closest: () => null }), null, "not in a widget area");
  assert.equal(panelRoot(null), null);
});

test("a pointer on the classic wrapper is over the panel inside it", () => {
  // A panel lets the mouse through where it has nothing to click: a preview
  // picture, the text of a note, the padding of a card. The frontend's
  // .dom-widget wrapper takes the mouse there, so the wheel arrives on the
  // wrapper with no panel between it and the pointer, and the graph stopped
  // zooming over the Save Image picture, the Callout's text and the strip
  // under the last Workflow Switches row.
  const wrapper = (className, ...children) => {
    const host = { tagName: "DIV", className, children: children.map((child) => ({ className: child })), parentElement: null };
    const classic = className.split(" ").includes("dom-widget");
    host.closest = (sel) => (sel === ".dom-widget, .lg-node-widgets" || (sel === ".dom-widget" && classic) ? host : null);
    host.matches = (sel) => sel === ".dom-widget" && classic;
    return host;
  };
  const classic = wrapper("dom-widget size-full", "ausboss-callout");
  assert.equal(panelRoot(classic), classic.children[0], "the wrapper of one of the pack's panels");
  assert.equal(panelNeedsDropHelp(classic), true, "a file dropped there goes to the node too");
  assert.equal(panelRoot(wrapper("dom-widget size-full", "comfy-multiline-input")), null, "the wrapper of a core widget");
  assert.equal(panelRoot(wrapper("dom-widget size-full")), null, "an empty wrapper");
  assert.equal(panelRoot(wrapper("lg-node-widgets grid", "ausboss-card")), null, "Nodes 2.0 hands the wheel on by itself");
  // Nothing inside the panel is under the pointer, so nothing keeps the
  // wheel, whatever the page around the wrapper can scroll.
  classic.parentElement = { tagName: "DIV", scrollHeight: 300, clientHeight: 100, scrollTop: 0, parentElement: null };
  const ctx = { root: classic.children[0], host: classic, styleOf: () => ({ overflowY: "auto" }), activeElement: null };
  assert.equal(panelKeepsWheel(classic, { deltaY: 100 }, ctx), false);
});

test("in Nodes 2.0 a box of the pack's that can still scroll claims the wheel before the graph does", () => {
  // Nodes 2.0 hands every wheel turn over a node to the graph on its way down
  // to the node, before any part of the node sees it, so a long script box
  // zoomed the graph instead of scrolling. The box claims the wheel first.
  const inHost = (className, ...children) => {
    const host = { className, parentElement: null };
    const answers = (sel) => sel.split(",").some((part) => className.split(" ").includes(part.trim().slice(1)));
    let parent = host;
    return children.map((child) => (parent = { ...child, parentElement: parent, closest: (sel) => (answers(sel) ? host : null) }));
  };
  const styleOf = (el) => ({ overflowY: el.tagName === "TEXTAREA" ? "auto" : "visible" });
  const [, vueScript] = inHost("lg-node-widgets grid", { className: "ausboss-card" }, { tagName: "TEXTAREA", className: "ausboss-card-area", ...box() });
  assert.equal(vueBoxKeepsWheel(vueScript, { deltaY: 100 }, { styleOf }), true, "long script, room below");
  assert.equal(vueBoxKeepsWheel(vueScript, { deltaY: -100 }, { styleOf }), false, "at its top, wheel up zooms");
  assert.equal(vueBoxKeepsWheel(vueScript, { deltaY: 100, ctrlKey: true }, { styleOf }), false, "Ctrl + wheel zooms");
  const [, shortScript] = inHost("lg-node-widgets grid", { className: "ausboss-card" }, { tagName: "TEXTAREA", className: "ausboss-card-area", ...box({ scrollHeight: 100 }) });
  assert.equal(vueBoxKeepsWheel(shortScript, { deltaY: 100 }, { styleOf }), false, "nothing to scroll zooms");
  const [, classicScript] = inHost("dom-widget", { className: "ausboss-card" }, { tagName: "TEXTAREA", className: "ausboss-card-area", ...box() });
  assert.equal(vueBoxKeepsWheel(classicScript, { deltaY: 100 }, { styleOf }), false, "the classic renderer lets the box see the wheel itself");
  const [coreBox] = inHost("lg-node-widgets grid", { tagName: "TEXTAREA", className: "comfy-multiline-input", ...box() });
  assert.equal(vueBoxKeepsWheel(coreBox, { deltaY: 100 }, { styleOf }), false, "core's own boxes are core's");
  assert.equal(vueBoxKeepsWheel(null, { deltaY: 100 }, { styleOf }), false);
});

test("the claim runs on the way down and only stops the event, so the browser still scrolls the box", () => {
  const source = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "..", "js", "canvas_passthrough", "index.js"), "utf-8");
  assert.match(source, /window\.addEventListener\("wheel", onWheelFirst, \{ capture: true, passive: true \}\)/);
  const first = source.slice(source.indexOf("function onWheelFirst"), source.indexOf("function onWheel("));
  assert.match(first, /vueBoxKeepsWheel\(/);
  assert.match(first, /event\.stopPropagation\(\)/);
  assert.doesNotMatch(first, /preventDefault/);
});

// Each place under js/ that listens for the wheel, as "file target".
function wheelListeners(js) {
  const files = readdirSync(js, { recursive: true }).map(String).filter((file) => /\.m?js$/.test(file)).map((file) => file.replaceAll("\\", "/"));
  const found = [];
  for (const file of files) {
    for (const match of readFileSync(join(js, file), "utf-8").matchAll(/([\w.$]+)\.addEventListener\(\s*"wheel"/g)) found.push(`${file} ${match[1]}`);
  }
  return found.sort();
}

test("only the listed parts of the pack listen for the wheel", () => {
  // Every wheel turn over a node zooms the graph unless one of these has a
  // use for it. A new listener goes on this list with its reason, once
  // scripts/dev/wheel_sweep.mjs shows the graph still zooms over the whole
  // face of the node.
  const js = join(dirname(fileURLToPath(import.meta.url)), "..", "js");
  const listed = [
    "canvas_passthrough/index.js window", // hands the wheel to the graph
    "canvas_passthrough/index.js window", // Nodes 2.0: a box that can still scroll keeps it
    "image_folder/index.js root", // the copy question, a window over the page
    "image_folder/index.js root", // the folder list, a window over the page
    "shared/discard_prompt.mjs backdrop", // the keep or discard question
    "shared/h3_cast_chips.mjs window", // closes a chip's job list when the graph moves
    "shared/media_picker.mjs window", // closes its list when the graph moves
    "shared/touch_stage.mjs window", // Mask by Touch: over the newest pick only, steps it bigger or smaller
    "shared/transform_editor.mjs canvas", // the full-screen editor zooms its picture
    "shared/widget_card.mjs area", // a text box scrolls its own text first
    "workflow_note/index.js overlay", // the note editor, a window over the page
  ];
  assert.deepEqual(wheelListeners(js), listed);
});

test("a drag from the desktop carries files; a row dragged inside a panel does not", () => {
  assert.equal(dragCarriesFiles({ dataTransfer: { types: ["Files"] } }), true);
  assert.equal(dragCarriesFiles({ dataTransfer: { types: ["text/plain", "Files"] } }), true);
  assert.equal(dragCarriesFiles({ dataTransfer: { types: ["text/plain"] } }), false);
  // A card dragged from the Assets panel carries the picture's name, not the file.
  assert.equal(dragCarriesFiles({ dataTransfer: { types: ["application/x-comfy-asset-info", "text/uri-list"] } }), true);
  assert.equal(dragCarriesFiles({ dataTransfer: { types: ["text/uri-list"] } }), false);
  assert.equal(dragCarriesFiles({ dataTransfer: { types: [] } }), false);
  assert.equal(dragCarriesFiles({ dataTransfer: {} }), false);
  assert.equal(dragCarriesFiles({}), false);
  assert.equal(dragCarriesFiles(null), false);
});

test("a dropped file needs handing to its node only on a classic panel of the pack", () => {
  // The frontend wraps a classic panel in a .dom-widget; in Nodes 2.0 the
  // panel sits in the node's own element, which hands a drop to the node.
  const inside = (hostClass, ...classes) => {
    const host = { className: hostClass, parentElement: null };
    const closest = (sel) => {
      if (sel === ".dom-widget, .lg-node-widgets") return host;
      if (sel === ".dom-widget") return hostClass.split(" ").includes("dom-widget") ? host : null;
      return null;
    };
    let parent = host;
    for (const className of classes) parent = { className, parentElement: parent, closest };
    return parent;
  };
  assert.equal(panelNeedsDropHelp(inside("dom-widget", "ausboss-transform-panel", "ausboss-transform-preview")), true, "classic: the picture");
  assert.equal(panelNeedsDropHelp(inside("dom-widget", "ausboss-card", "ausboss-card-row")), true, "classic: a card row");
  assert.equal(panelNeedsDropHelp(inside("lg-node-widgets grid", "flex", "ausboss-transform-panel", "ausboss-transform-preview")), false, "Nodes 2.0 hands it over itself");
  assert.equal(panelNeedsDropHelp(inside("dom-widget", "comfy-multiline-input")), false, "a core widget");
  assert.equal(panelNeedsDropHelp({ closest: () => null }), false, "the bare canvas");
  assert.equal(panelNeedsDropHelp(null), false);
});

test("the pack listens for drops before ComfyUI's own handler and only stops a drop a node took", () => {
  const source = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "..", "js", "canvas_passthrough", "index.js"), "utf-8");
  assert.match(source, /addEventListener\("dragover", onDragOver, true\)/, "dragover must be allowed in the capture phase");
  assert.match(source, /addEventListener\("drop", onDrop, true\)/, "drop must be taken in the capture phase");
  const drop = source.slice(source.indexOf("async function onDrop"), source.indexOf("function onDragEnd"));
  assert.ok(drop.indexOf("if (!node) return;") < drop.indexOf("stopPropagation"), "a drop no node takes is left to ComfyUI");
  assert.match(drop, /app\.handleFile/, "a file the node refuses still goes to ComfyUI");
});

const key = (k, mods = {}) => {
  const event = { key: k, ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, stopped: false, ...mods };
  event.stopPropagation = () => { event.stopped = true; };
  return event;
};

test("app shortcuts are told apart from the keys a field types and edits with", () => {
  assert.equal(isAppShortcut(key("Enter", { ctrlKey: true })), true, "Ctrl + Enter queues a run");
  assert.equal(isAppShortcut(key("Enter", { metaKey: true })), true, "Cmd + Enter on a Mac");
  assert.equal(isAppShortcut(key("Enter", { ctrlKey: true, shiftKey: true })), true, "Ctrl + Shift + Enter queues in front");
  assert.equal(isAppShortcut(key("Enter", { ctrlKey: true, altKey: true })), true, "Ctrl + Alt + Enter interrupts");
  assert.equal(isAppShortcut(key("s", { ctrlKey: true })), true, "Ctrl + S saves the workflow");
  for (const k of ["a", "c", "v", "x", "z", "y", "A", "Z", "Backspace", "Delete", "ArrowLeft", "ArrowRight", "Home", "End"]) {
    assert.equal(isAppShortcut(key(k, { ctrlKey: true })), false, `Ctrl + ${k} edits the text`);
  }
  for (const k of ["a", "Enter", "Delete", "Backspace", "Escape", " ", "ArrowUp"]) {
    assert.equal(isAppShortcut(key(k)), false, `plain ${JSON.stringify(k)} is typing`);
    assert.equal(isAppShortcut(key(k, { shiftKey: true })), false, `Shift + ${JSON.stringify(k)} is typing`);
  }
  assert.equal(isAppShortcut(key("r", { altKey: true })), false, "Alt alone is not an app shortcut here");
});

test("a field keeps its own keys and lets app shortcuts through", () => {
  const typed = key("Delete");
  keepKeyInField(typed);
  assert.equal(typed.stopped, true, "Delete must not reach the canvas, it would delete the node");
  const selectAll = key("a", { ctrlKey: true });
  keepKeyInField(selectAll);
  assert.equal(selectAll.stopped, true, "Ctrl + A selects the text, not every node");
  const run = key("Enter", { ctrlKey: true });
  keepKeyInField(run);
  assert.equal(run.stopped, false, "Ctrl + Enter reaches ComfyUI and queues a run");
});

test("a prompt box lets Ctrl + Up and Ctrl + Down go on to ComfyUI, which changes a word's weight", () => {
  for (const mods of [{ ctrlKey: true }, { metaKey: true }]) {
    for (const k of ["ArrowUp", "ArrowDown"]) {
      assert.equal(isWeightShortcut(key(k, mods)), true);
      const inPrompt = key(k, mods);
      keepKeyInField(inPrompt, { weights: true });
      assert.equal(inPrompt.stopped, false, `${k} reaches ComfyUI from a prompt box`);
      // Any other field keeps the key, as before: a number box steps with it.
      const elsewhere = key(k, mods);
      keepKeyInField(elsewhere);
      assert.equal(elsewhere.stopped, true, `${k} stays in a field that holds no prompt`);
    }
  }
  // Only those two keys: the caret keys and the editing keys still stop at the box.
  for (const [k, mods] of [["ArrowUp", {}], ["ArrowDown", { shiftKey: true }], ["ArrowLeft", { ctrlKey: true }], ["a", { ctrlKey: true }], ["Delete", {}]]) {
    assert.equal(isWeightShortcut(key(k, mods)), false);
    const event = key(k, mods);
    keepKeyInField(event, { weights: true });
    assert.equal(event.stopped, true, `${JSON.stringify(k)} stays in the prompt box`);
  }
});

test("only the card's multiline box passes the weight keys on", () => {
  const card = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "..", "js", "shared", "widget_card.mjs"), "utf-8");
  assert.equal(card.split("keepKeyInField(event, { weights: true })").length - 1, 1);
  const area = card.slice(card.indexOf("const buildTextarea"), card.indexOf("into.append(area)"));
  assert.match(area, /keepKeyInField\(event, \{ weights: true \}\)/);
});

test("the fields on a node face pass app shortcuts on", () => {
  // Each of these stopped every key, so Ctrl + Enter did nothing while the
  // cursor was in a Text node, a number box or the Seed box (reported on the
  // Text node). A new field on a node face uses keepKeyInField too.
  const js = join(dirname(fileURLToPath(import.meta.url)), "..", "js");
  // Load Video's typed IN/OUT went; its timing boxes are scrub inputs now.
  const fields = ["shared/widget_card.mjs", "shared/scrub_input.mjs", "seed/index.js", "save_image/index.js", "lora_loader/index.js"];
  for (const file of fields) {
    const source = readFileSync(join(js, file), "utf-8");
    assert.match(source, /keepKeyInField\(event\)/, `${file}: its field stops every key again`);
  }
  for (const file of ["shared/widget_card.mjs", "shared/scrub_input.mjs"]) {
    const source = readFileSync(join(js, file), "utf-8");
    assert.doesNotMatch(source, /addEventListener\("keydown", \(event\) => \{\s*event\.stopPropagation\(\)/, `${file}: a keydown handler stops every key`);
  }
});

// Every inline keydown handler under js/, as { target, event, body }.
function keydownHandlers(source) {
  const found = [];
  const pattern = /([\w.$]+)\.addEventListener\(\s*"keydown",\s*\(?\s*(\w+)\s*\)?\s*=>\s*/g;
  for (const match of source.matchAll(pattern)) {
    const start = match.index + match[0].length;
    let end = start;
    if (source[start] === "{") {
      for (let depth = 0; end < source.length; end++) {
        if (source[end] === "{") depth++;
        else if (source[end] === "}" && --depth === 0) break;
      }
      found.push({ target: match[1], event: match[2], body: source.slice(start + 1, end) });
    } else {
      while (end < source.length && !"\n,;".includes(source[end])) end++;
      found.push({ target: match[1], event: match[2], body: source.slice(start, end) });
    }
  }
  return found;
}

// True when the handler stops a key before it has looked at which key it is:
// a stopPropagation() at the top of the handler with no early return ahead.
function stopsEveryKey({ event, body }) {
  let top = "";
  let depth = 0;
  for (const char of body.replace(/\/\/[^\n]*/g, "")) {
    if (char === "{") { if (depth++ === 0) top += "{}"; }
    else if (char === "}") depth--;
    else if (depth === 0) top += char;
  }
  const stop = top.search(new RegExp(`(^|[;{}])\\s*${event}\\.stopPropagation\\(\\)`));
  return stop >= 0 && !/\breturn\b/.test(top.slice(0, stop));
}

test("no keydown handler stops every key, outside dialogs that own the keyboard", () => {
  // A handler that stops a key before looking at it also stops Ctrl + Enter,
  // so the workflow does not run from that box. A box uses keepKeyInField.
  const js = join(dirname(fileURLToPath(import.meta.url)), "..", "js");
  const ownTheKeyboard = [
    "callout/index.js dialog", // the tile editor: Ctrl + Enter saves the text
    "shared/discard_prompt.mjs backdrop", // the keep or discard question
    "shared/h3_writer_gear.mjs back", // the wording editor: Ctrl + Enter saves the wording
    "workflow_note/index.js overlay", // the note editor: Ctrl + Enter saves the note
  ];
  const files = readdirSync(js, { recursive: true }).map(String).filter((file) => /\.m?js$/.test(file)).map((file) => file.replaceAll("\\", "/"));
  assert.ok(files.length > 40, "the scan found the pack's scripts");
  const found = [];
  let handlers = 0;
  for (const file of files) {
    for (const handler of keydownHandlers(readFileSync(join(js, file), "utf-8"))) {
      handlers++;
      if (stopsEveryKey(handler)) found.push(`${file} ${handler.target}`);
    }
  }
  assert.ok(handlers >= 20, "the scan read the keydown handlers");
  assert.deepEqual(found.sort(), ownTheKeyboard);
});

test("the scan tells a handler that stops every key from one that picks its keys", () => {
  const stops = (code) => keydownHandlers(code).map(stopsEveryKey);
  assert.deepEqual(stops(`box.addEventListener("keydown", (event) => { event.stopPropagation(); if (event.key === "Enter") box.blur(); });`), [true]);
  assert.deepEqual(stops(`box.addEventListener("keydown", (event) => event.stopPropagation());`), [true]);
  assert.deepEqual(stops(`box.addEventListener("keydown", (event) => {\n  if (event.key === "Enter") { event.preventDefault(); save(); }\n  event.stopPropagation();\n});`), [true]);
  assert.deepEqual(stops(`box.addEventListener("keydown", (event) => { keepKeyInField(event); if (event.key === "Enter") box.blur(); });`), [false]);
  assert.deepEqual(stops(`window.addEventListener(\n  "keydown",\n  (event) => { if (event.key === "Escape") { event.stopPropagation(); close(); } },\n  { capture: true });`), [false]);
  assert.deepEqual(stops(`stage.addEventListener("keydown", (event) => {\n  if (!move(event.key)) return;\n  event.preventDefault();\n  event.stopPropagation();\n});`), [false]);
});
