// Upscale 🆎: what one entry of the upscaler list is, which settings it
// reads, which VAEs suit it, and the saved list of ticked upscalers.
//
// The entries come from the backend (nodes/_upscale_methods.py) as
// "<Method> · <file>", and the VAE hints are the backend's own, so the card
// shows the rows and VAEs a run will really use. No DOM here: node:test
// loads this file.

const SEPARATOR = " · ";
const PREFIXES = { SeedVR2: "seedvr2", "Kandinsky SR": "kandinsky", Model: "classic" };

// The settings each method reads. Kandinsky SR adds no noise, so it takes
// no seed.
export const USES = Object.freeze({
  seedvr2: Object.freeze(["vae", "seed", "color_fix", "video"]),
  kandinsky: Object.freeze(["vae", "creativity"]),
  classic: Object.freeze([]),
});

// A hint that ends in .safetensors names the file exactly; any other hint is
// looked for anywhere in the VAE's path.
const VAE_HINTS = Object.freeze({
  seedvr2: ["seedvr2"],
  kandinsky: ["ae.safetensors", "flux", "kandinsky"],
  classic: [],
});

export function methodOf(choice) {
  if (typeof choice !== "string") return null;
  const at = choice.indexOf(SEPARATOR);
  if (at < 0) return null;
  const file = choice.slice(at + SEPARATOR.length);
  const prefix = choice.slice(0, at);
  // Own keys only: a saved "constructor · x" must not find Object's own.
  return file && Object.hasOwn(PREFIXES, prefix) ? PREFIXES[prefix] : null;
}

// A setting a run reads: the picked upscaler's, or with Compare open, any
// ticked upscaler's (Video changes a ticked SeedVR2 tab too).
export function runUses(values, name) {
  if (methodUses(values?.upscaler, name)) return true;
  return values?.compare === true && parseCompareWith(values?.compare_with).some((choice) => methodUses(choice, name));
}

export function methodUses(choice, name) {
  const method = methodOf(choice);
  return Boolean(method && USES[method].includes(name));
}

// "flux" in a VAE's path means FLUX.1's, which Kandinsky SR reads; FLUX.2 and
// later VAEs make a different latent and never match it.
const LATER_FLUX = /flux[\W_]?[2-9]/;

function vaeMatches(method, name, hints = VAE_HINTS[method]) {
  const lowered = String(name).toLowerCase();
  const base = lowered.split(/[\\/]/).pop();
  return hints.some((hint) => {
    if (hint.endsWith(".safetensors")) return base === hint;
    return lowered.includes(hint) && !(hint === "flux" && LATER_FLUX.test(lowered));
  });
}

// The VAEs that suit the entry's method, in the order ComfyUI lists them.
// With `fallback`, a method that finds none (a VAE kept under another name)
// is offered the whole list, so its row never holds nothing to pick.
export function vaeOptions(choice, allVaes, { fallback = false } = {}) {
  const all = Array.isArray(allVaes) ? allVaes : [];
  const method = methodOf(choice);
  const fits = method && USES[method].includes("vae") ? all.filter((name) => vaeMatches(method, name)) : [];
  return fits.length || !fallback ? fits : all;
}

// The first VAE that suits the method, taken hint by hint: Kandinsky SR's
// own ae.safetensors comes before any other file with "flux" in its path.
export function defaultVae(choice, allVaes) {
  const method = methodOf(choice);
  const fits = vaeOptions(choice, allVaes);
  for (const hint of method ? VAE_HINTS[method] : []) {
    const found = fits.find((name) => vaeMatches(method, name, [hint]));
    if (found) return found;
  }
  return null;
}

// Whether `vae` can stay when this entry is picked. A method that reads no
// VAE keeps whatever is there.
export function vaeFits(choice, vae, allVaes) {
  if (!methodUses(choice, "vae")) return true;
  return vaeOptions(choice, allVaes).includes(vae);
}

function cleanList(list) {
  const seen = new Set();
  for (const item of Array.isArray(list) ? list : []) {
    if (typeof item === "string" && item) seen.add(item);
  }
  return [...seen];
}

// The `compare_with` text back to a list. Anything that is not a JSON list
// of names reads as nothing ticked.
export function parseCompareWith(text) {
  if (typeof text !== "string" || !text.trim()) return [];
  try {
    return cleanList(JSON.parse(text));
  } catch {
    return [];
  }
}

export function serializeCompareWith(list) {
  return JSON.stringify(cleanList(list));
}

// The rows of the Compare tick list: every installed upscaler, then any
// ticked one that is not installed here (a workflow from another computer),
// so it can still be unticked.
export function tickRows(installed, tickedList) {
  const here = cleanList(installed);
  const rows = here.map((choice) => ({ choice, missing: false }));
  for (const choice of cleanList(tickedList)) {
    if (!here.includes(choice)) rows.push({ choice, missing: true });
  }
  return rows;
}

const fileName = (choice) => choice.slice(choice.indexOf(SEPARATOR) + SEPARATOR.length).split(/[\\/]/).pop();
const kindOf = (choice) => choice.slice(0, choice.indexOf(SEPARATOR));

// Ticked upscalers saved by their file name alone (a workflow from another
// computer, or a download that sits in a subfolder here) become the one
// installed copy of that file. Two copies, or none, leave the entry as it is.
export function resolveTicks(installed, tickedList) {
  const here = cleanList(installed);
  return cleanList(cleanList(tickedList).map((choice) => {
    if (here.includes(choice) || !choice.includes(SEPARATOR)) return choice;
    const copies = here.filter((name) => kindOf(name) === kindOf(choice) && fileName(name) === fileName(choice));
    return copies.length === 1 ? copies[0] : choice;
  }));
}
