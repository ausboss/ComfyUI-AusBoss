// Language for the pack's own node faces. ComfyUI translates node names and
// socket names from locales/<language>/nodeDefs.json; the controls the pack
// draws itself (widget cards, panels, bars, menus) are translated here.
//
//   t("Preview")            the text in ComfyUI's language, else the same text
//   translateText(text)     the lookup alone, in a language you hand it
//
// Each language is a file of words keyed by the English text
// (js/shared/i18n_zh.mjs), listed in js/shared/i18n_languages.mjs. A string
// with no entry stays English. Only what is displayed changes; widget names,
// widget values and saved workflows never go through this.

import { LANGUAGES } from "./i18n_languages.mjs";

// The hint js/shared/scrub_input.mjs adds to every number box's tooltip.
export const SCRUB_HINT_EN = "Drag to scrub, click to type a number or a sum (1024*1.5), arrows to step; Shift = fine.";

// The words for a ComfyUI language setting, null for English and for a
// language the pack does not have. An exact match wins ("pt-br"), then the
// language alone: "zh", "zh-CN", "zh-TW" ... all take the Chinese words.
export function languageFor(code, languages = LANGUAGES) {
  if (typeof code !== "string") return null;
  const full = code.trim().toLowerCase().replaceAll("_", "-");
  for (const key of [full, full.split("-")[0]]) {
    if (Object.hasOwn(languages, key)) return languages[key];
  }
  return null;
}

// ComfyUI's language setting, read each time so a changed setting is seen on
// the next call.
let localeSource = null;
// js/i18n/index.js hands over ComfyUI's own `app`, which is there before
// `window.app` is.
export function useLocaleSource(read) { localeSource = typeof read === "function" ? read : null; }

export function currentLocale() {
  try {
    const value = localeSource ? localeSource() : globalThis.app?.ui?.settings?.getSettingValue?.("Comfy.Locale");
    return typeof value === "string" ? value : "";
  } catch {
    return "";
  }
}

export const activeLanguage = () => languageFor(currentLocale());

// Look `text` up in one language, keeping any spaces around it. Returns the
// text itself when there is no entry, or no language.
export function translateText(text, language = activeLanguage()) {
  if (!language || typeof text !== "string" || text === "") return text;
  const { TABLE: table, PATTERNS: patterns = [], SCRUB_HINT: hint } = language;
  const trimmed = text.trim();
  if (trimmed === "") return text;
  // A number box's tooltip is "<its own tooltip> <the scrub hint>".
  if (hint && trimmed.endsWith(` ${SCRUB_HINT_EN}`)) {
    const own = trimmed.slice(0, -SCRUB_HINT_EN.length - 1);
    return text.replace(trimmed, () => `${translateText(own, language)} ${hint}`);
  }
  const hit = Object.hasOwn(table, trimmed) ? table[trimmed] : undefined;
  let result = typeof hit === "string" && hit !== "" ? hit : null;
  if (result === null) {
    for (const [pattern, build] of patterns) {
      const match = pattern.exec(trimmed);
      if (match) { result = build(...match); break; }
    }
  }
  if (result === null) return text;
  return text.replace(trimmed, () => result);
}

export const t = (text) => translateText(text);

// ---------- translating a face that is already built ----------

const ATTRIBUTES = ["title", "placeholder", "aria-label"];
// Text that belongs to the user or the graph, or that code reads back.
const SKIP = "[data-no-i18n],[class*='ausboss-callout'],[class*='ausboss-note'],.ausboss-show-text-body,.ausboss-lora-label";
// Text inside these is a value (what is typed, or the page's own scripts), not a label.
const VALUE_HOLDERS = "textarea,input,script,style,[contenteditable]";
const SCOPE = "[class*='ausboss']";

function inScope(element, text = false) {
  if (!element?.closest?.(SCOPE) || element.closest(SKIP)) return false;
  return !(text && element.closest(VALUE_HOLDERS));
}

// What the translator last wrote on each text and attribute. Its own writes
// come back through the observer, and a translated word can be another
// entry's English ("Format" is both): without this it would be translated
// again.
const written = new WeakMap();

function ownWrite(node, name, value) {
  return written.get(node)?.[name] === value;
}

function remember(node, name, value) {
  written.set(node, { ...written.get(node), [name]: value });
}

function translateNode(node, language) {
  if (node.nodeType === 3) {
    if (ownWrite(node, "#text", node.nodeValue)) return;
    const parent = node.parentElement;
    // An <option>'s text is what the list shows; its value is its own attribute.
    if (!parent || !inScope(parent, true)) return;
    const next = translateText(node.nodeValue, language);
    if (next !== node.nodeValue) {
      remember(node, "#text", next);
      node.nodeValue = next;
    }
    return;
  }
  if (node.nodeType !== 1 || !(node.matches?.(SCOPE) || node.querySelector?.(SCOPE) || node.closest?.(SCOPE))) return;
  const walker = node.ownerDocument.createTreeWalker(node, 1 | 4);
  const visit = (current) => {
    if (current.nodeType === 3) translateNode(current, language);
    else if (current.nodeType === 1 && inScope(current)) {
      for (const name of ATTRIBUTES) {
        const value = current.getAttribute(name);
        if (!value || ownWrite(current, name, value)) continue;
        const next = translateText(value, language);
        if (next !== value) {
          remember(current, name, next);
          current.setAttribute(name, next);
        }
      }
    }
  };
  visit(node);
  for (let current = walker.nextNode(); current; current = walker.nextNode()) visit(current);
}

// Keep every pack face in `root` translated, including text a face writes
// later. Returns a function that stops it.
export function followFaces(root = document.body, language = activeLanguage()) {
  if (!language) return () => {};
  translateNode(root, language);
  const observer = new MutationObserver((records) => {
    for (const record of records) {
      if (record.type === "characterData") translateNode(record.target, language);
      else if (record.type === "attributes") translateNode(record.target, language);
      else for (const added of record.addedNodes) translateNode(added, language);
    }
  });
  observer.observe(root, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRIBUTES });
  return () => observer.disconnect();
}
