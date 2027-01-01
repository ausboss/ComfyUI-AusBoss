// Which of its two faces Crop For Inpaint wears. A node saved by a release
// whose face had no picture opens the way it looked then: the same rows at the
// same height, and one Preview switch in the empty space beside its outputs.
// Turning the picture on brings the face of a new node, and off brings the old
// one back. No DOM, so node:test covers it.

export const OLD_FACE = "ausboss_old_face";
// The fold every node of the new face carries a note about.
const NEW_FOLD = "ausboss_show_settings";
// Where the preview panel keeps the height to open at (js/input_preview).
const PREVIEW_HEIGHT = "ausboss_preview_height";
export const FACE_HEIGHT = 600;
export const SIDE_INPUTS = ["context_left", "context_right", "context_up", "context_down"];

// Settings the old face has no row for bring the new one.
export function showsOldFace(values, node) {
  return Boolean(node?.properties?.[OLD_FACE]) && values.preview === false
    && values.context === "custom" && !SIDE_INPUTS.some((name) => Number(values[name]) > 0);
}

// A node just loaded from `saved`: note it when it comes from such a release.
export function markOldFace(node, saved) {
  if (!saved?.widgets_values || typeof saved.widgets_values !== "object") return false;
  if (saved.properties?.[OLD_FACE] !== undefined || saved.properties?.[NEW_FOLD] !== undefined) return false;
  node.properties ??= {};
  node.properties[OLD_FACE] = true;
  node.properties[PREVIEW_HEIGHT] ??= FACE_HEIGHT;
  return true;
}

// What each input starts at on a new node, from the node's definition.
export function startValues(nodeData, leave = []) {
  const found = {};
  for (const group of ["required", "optional"]) {
    for (const [name, spec] of Object.entries(nodeData?.input?.[group] ?? {})) {
      if (!leave.includes(name) && spec?.[1]?.default !== undefined) found[name] = spec[1].default;
    }
  }
  return found;
}
