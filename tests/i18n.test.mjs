// The translations of the pack's own node faces (js/shared/i18n.mjs).
//
//  - a string with no entry stays English,
//  - every language is on the list, and has no empty or outdated entry,
//  - every word a widget card shows has a Chinese entry, or is on the short
//    list of things that deliberately stay English,
//  - only displayed text is translated: nothing in a card config that names a
//    widget or a value is a key of the table by accident of spelling.

import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

import { LANGUAGES } from "../js/shared/i18n_languages.mjs";
import * as zh from "../js/shared/i18n_zh.mjs";
import { SCRUB_HINT_EN, currentLocale, followFaces, languageFor, t, translateText, useLocaleSource } from "../js/shared/i18n.mjs";
import { PANEL_LABELS } from "../js/shared/panel_controls.mjs";

const { STAYS_ENGLISH, TABLE: ZH } = zh;
const cards = fs.readFileSync(new URL("../js/widget_cards/index.js", import.meta.url), "utf8");

// Every string a card shows: row labels, group headers, pill texts, the
// words of a choice (`labels`), tooltips (`title`, `titles`), placeholders,
// button captions.
function displayedStrings(source) {
  const found = new Set();
  const literal = (raw) => JSON.parse(`"${raw}"`);
  for (const match of source.matchAll(/\b(?:label|onText|offText|placeholder|title|muteTitle|readOnlyTitle|section|text|readOnlyText)\s*:\s*"((?:[^"\\]|\\.)*)"/g)) found.add(literal(match[1]));
  for (const block of source.matchAll(/\b(?:labels|titles)\s*:\s*\{([^}]*)\}/g)) {
    for (const match of block[1].matchAll(/:\s*"((?:[^"\\]|\\.)*)"/g)) found.add(literal(match[1]));
  }
  return found;
}

test("an unknown string stays English", () => {
  assert.equal(translateText("A sentence no table has ever heard of", zh), "A sentence no table has ever heard of");
  assert.equal(translateText("", zh), "");
  assert.equal(translateText("   ", zh), "   ");
  assert.equal(translateText("constructor", zh), "constructor");
  assert.equal(translateText("toString", zh), "toString");
  assert.equal(translateText("Preview", { TABLE: {} }), "Preview");
});

test("a known string is translated and keeps the spaces around it", () => {
  assert.equal(translateText("Feather", zh), ZH.Feather);
  assert.equal(translateText("  Feather\n", zh), `  ${ZH.Feather}\n`);
  assert.notEqual(ZH.Feather, "Feather");
});

test("the scrub hint is translated around a tooltip", () => {
  const out = translateText("Feather. Drag to scrub, click to type a number or a sum (1024*1.5), arrows to step; Shift = fine.", zh);
  assert.match(out, /拖动调节/);
  assert.ok(out.startsWith("Feather."));
  const known = translateText("Do nothing Drag to scrub, click to type a number or a sum (1024*1.5), arrows to step; Shift = fine.", zh);
  assert.ok(known.startsWith(ZH["Do nothing"]) && /拖动调节/.test(known));
});

test("the language setting picks the words, English when there are none", () => {
  for (const code of ["zh", "zh-CN", "zh-TW", "zh_CN", "ZH"]) assert.equal(languageFor(code), zh, code);
  for (const code of ["en", "xx", "", undefined, null, "zhx", "constructor"]) assert.equal(languageFor(code), null, String(code));
  // A regional file wins over the language alone.
  const pt = { TABLE: {} }, ptBr = { TABLE: {} };
  assert.equal(languageFor("pt-BR", { pt, "pt-br": ptBr }), ptBr);
  assert.equal(languageFor("pt-PT", { pt, "pt-br": ptBr }), pt);
});

test("t follows ComfyUI's setting", () => {
  try {
    useLocaleSource(() => "zh-CN");
    assert.equal(currentLocale(), "zh-CN");
    assert.equal(t("Feather"), ZH.Feather);
    useLocaleSource(() => "en");
    assert.equal(t("Feather"), "Feather");
  } finally {
    useLocaleSource(null);
  }
});

test("a translated word is not translated again", () => {
  // "Format" is what "Size" becomes here, and an English word of the pack too.
  const language = { TABLE: { Size: "Format", Format: "Dateiformat" } };
  let observe;
  const kept = globalThis.MutationObserver;
  globalThis.MutationObserver = class { constructor(callback) { observe = callback; } observe() {} disconnect() {} };
  try {
    const attributes = { title: "Size" };
    const face = {
      nodeType: 1, childNodes: [], closest: (selector) => (selector === "[class*='ausboss']" ? face : null), matches: () => true,
      getAttribute: (name) => attributes[name] ?? null, setAttribute: (name, value) => { attributes[name] = value; },
      ownerDocument: { createTreeWalker: () => ({ nextNode: () => null }) },
    };
    const words = { nodeType: 3, nodeValue: "Size", parentElement: face };
    const stop = followFaces(face, language);
    observe([{ type: "childList", addedNodes: [words] }]);
    observe([{ type: "characterData", target: words }, { type: "attributes", target: face }]);
    assert.deepEqual([words.nodeValue, attributes.title], ["Format", "Format"]);
    words.nodeValue = "Size";
    observe([{ type: "characterData", target: words }]);
    assert.equal(words.nodeValue, "Format");
    stop();
  } finally {
    globalThis.MutationObserver = kept;
  }
});

test("a language needs only its table", () => {
  const partial = { TABLE: { Feather: "Weich" } };
  assert.equal(translateText("Feather", partial), "Weich");
  assert.equal(translateText("Invert", partial), "Invert");
  assert.equal(translateText(`Feather ${SCRUB_HINT_EN}`, partial), `Feather ${SCRUB_HINT_EN}`);
});

test("every file of words is on the list of languages, and the other way round", () => {
  const files = fs.readdirSync(new URL("../js/shared/", import.meta.url))
    .map((name) => /^i18n_(.+)\.mjs$/.exec(name)?.[1]).filter((code) => code && code !== "languages");
  assert.deepEqual(Object.keys(LANGUAGES).sort(), files.map((code) => code.toLowerCase().replaceAll("_", "-")).sort());
});

// Chinese is kept complete, so its keys are every string the pack translates.
// A key in another language that is not among them does nothing.
for (const [code, language] of Object.entries(LANGUAGES)) {
  test(`${code}: no empty entry, and none for text the pack no longer shows`, () => {
    for (const [english, words] of Object.entries(language.TABLE)) {
      assert.ok(typeof words === "string" && words.length > 0, `empty entry for ${english}`);
      assert.ok(Object.hasOwn(ZH, english) || STAYS_ENGLISH.has(english), `no such text: ${english}`);
    }
    for (const [pattern, build] of language.PATTERNS ?? []) {
      assert.ok(pattern instanceof RegExp && typeof build === "function");
    }
  });
}

test("every word a widget card shows has a Chinese entry or stays English on purpose", () => {
  const strings = new Set([...displayedStrings(cards), ...Object.values(PANEL_LABELS).flatMap((value) => (typeof value === "string" ? [value] : Object.values(value)))]);
  assert.ok(strings.size > 150, `only ${strings.size} strings found: the extraction broke`);
  const missing = [...strings].filter((text) => !(text in ZH) && !STAYS_ENGLISH.has(text) && !/^[^A-Za-z]*$/.test(text));
  assert.deepEqual(missing, []);
});
