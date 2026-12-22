// What a card says after a run, about that run: the word Mask by Name
// searched for when it comes in on a wire, and Crop For Inpaint's hint that
// the model got a small picture. No DOM and no ComfyUI imports, so node:test
// covers it. The notes are kept on the node for this session only.

export const SEARCH_NOTE = "__ausbossSearched";
export const CROP_NOTE = "__ausbossCrop";

// The size the model gets, from the executed message, or null.
export function cropFromExecuted(message) {
  const crop = message?.ausboss_crop?.[0];
  if (!Number.isFinite(crop?.width) || !Number.isFinite(crop?.height)) return null;
  return { width: crop.width, height: crop.height, small: crop.small === true };
}

function searchFromExecuted(message) {
  const name = message?.ausboss_mask_by_name?.[0]?.name;
  return typeof name === "string" && name ? name : null;
}

const READERS = { [SEARCH_NOTE]: searchFromExecuted, [CROP_NOTE]: cropFromExecuted };

export function keepRunNote(node, key, message) {
  node[key] = READERS[key](message);
}

// Find with a wire in it: the typed word is not used, so the box shows what
// the last run searched for. "" while nothing is wired: the box is the
// person's own.
export function wiredSearchText(node) {
  const slot = node?.inputs?.find((input) => (input.widget?.name ?? input.name) === "name");
  if (slot?.link === null || slot?.link === undefined) return "";
  return node[SEARCH_NOTE] ?? "from the wire";
}

// Beside the fold that holds Target. A size set there is the person's own
// choice, so the hint goes as soon as one is.
export function cropHint(node, values) {
  const crop = node?.[CROP_NOTE];
  if (!crop?.small) return "";
  if (["target_width", "target_height", "target_megapixels"].some((name) => Number(values?.[name]) > 0)) return "";
  return `${crop.width} × ${crop.height}, raise Target`;
}
