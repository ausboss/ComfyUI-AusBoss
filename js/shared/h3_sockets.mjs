// Which sockets H3 Prompt Writer 🆎 shows. The node keeps every socket in
// its lists, so a saved workflow and what is sent are unchanged; the ones
// not in use are only left out of the drawing (js/h3_sockets/index.js).
//
// Kept free of /scripts/app.js imports so node:test can cover it
// (tests/h3_sockets.test.mjs).

const PICTURES = ["picture_1", "picture_2", "picture_3", "picture_4"];

export const INPUT_NAMES = ["clip", ...PICTURES, "video", "video_sound", "voice", "song"];
export const OUTPUT_NAMES = [
  "prompt", ...PICTURES, "video", "video_sound", "voice", "song", "song_under",
  "frames", "width", "height", "keeps_clip_sound", "who_goes",
];

// The setting that shows every socket, and every picture chip, all the time.
export const SHOW_ALL = "AusBoss.H3PromptWriter.ShowEverySocket";

// The sockets that come and go. Every other socket always shows, and so
// does one this rule does not know (a later release may add some).
const PICTURE = /^picture_(\d+)$/;
const inOrder = (names) => names.filter((name) => PICTURE.test(name))
  .sort((a, b) => Number(a.match(PICTURE)[1]) - Number(b.match(PICTURE)[1]));
const COMES_AND_GOES_OUT = ["video", "video_sound", "voice", "song", "song_under", "keeps_clip_sound", "who_goes"];
// An output that shows once the input of the same name has a wire.
const FOLLOWS_ITS_INPUT = ["video", "video_sound", "voice", "song"];

// The names of the sockets to draw. A socket with a wire on it always shows.
// `inputNames` and `outputNames` are the node's own sockets: a node with more
// pictures than four follows the same rule.
export function socketsToShow({
  wiredInputs = [], wiredOutputs = [], showAll = false, inputNames = INPUT_NAMES, outputNames = OUTPUT_NAMES,
} = {}) {
  if (showAll) return { inputs: new Set(inputNames), outputs: new Set(outputNames) };
  const wired = new Set(wiredInputs);
  const inputs = new Set([...inputNames.filter((name) => !PICTURE.test(name) && name !== "video_sound"), ...wired]);
  const outputs = new Set([...outputNames.filter((name) => !PICTURE.test(name) && !COMES_AND_GOES_OUT.includes(name)), ...wiredOutputs]);

  // Every picture up to the last wired one, and the next free one after it.
  const pictures = inOrder(inputNames);
  const lastWired = pictures.reduce((last, name, index) => (wired.has(name) ? index : last), -1);
  pictures.slice(0, lastWired + 2).forEach((name) => inputs.add(name));
  // The pictures come out in order, so two wired pictures are outputs 1 and
  // 2 whichever inputs they are on.
  const count = pictures.filter((name) => wired.has(name)).length;
  inOrder(outputNames).slice(0, count).forEach((name) => outputs.add(name));

  if (wired.has("video")) inputs.add("video_sound");
  FOLLOWS_ITS_INPUT.filter((name) => wired.has(name)).forEach((name) => outputs.add(name));
  if (wired.has("voice") && wired.has("song")) outputs.add("song_under");
  if (wired.has("video")) ["keeps_clip_sound", "who_goes"].forEach((name) => outputs.add(name));
  return { inputs, outputs };
}

// The chips to draw under "Pictures and settings": one for each picture and
// for the video that has a wire, in the node's order.
export function chipsToShow({ wiredInputs = [], showAll = false } = {}) {
  const wired = new Set(wiredInputs);
  return [...PICTURES, "video"].filter((name) => showAll || wired.has(name));
}

// Where a wire dropped on the node's body should go. `slots` is the node's
// input or output list as { name, type, wired, shown }, and `landed` the
// index the frontend picked. A wire never stays on a socket nobody can see
// while a shown one of the same kind can take it. An input takes one wire;
// an output takes many (`shared`), so a wired one will do when none is free.
export function dropTarget(slots, landed, { shared = false } = {}) {
  const slot = slots[landed];
  if (!slot || slot.shown) return landed;
  const fits = (other, index) => index !== landed && other.shown && other.type === slot.type;
  const free = slots.findIndex((other, index) => fits(other, index) && !other.wired);
  if (free !== -1) return free;
  const any = shared ? slots.findIndex(fits) : -1;
  return any === -1 ? landed : any;
}

// Whether Nodes 2.0 in this frontend can leave out the row of a socket not
// in use. Up to frontend 1.61.9 it found each socket's dot on the page, so
// a row the style rule hides took its wire along. From 1.61.10 it places
// every socket by its number in the list and never looks at the page: a
// hidden row still holds its place, and the wire of every socket under it
// ends a row lower for each one. There every socket shows in Nodes 2.0. A
// frontend that names no version shows them all too, as that is right on
// every frontend.
const PLACED_BY_NUMBER = [1, 61, 10];

export function nodes2HidesRows(version) {
  const parts = /^v?(\d+)\.(\d+)\.(\d+)/.exec(String(version ?? "").trim());
  if (!parts) return false;
  for (let index = 0; index < PLACED_BY_NUMBER.length; index++) {
    const part = Number(parts[index + 1]);
    if (part !== PLACED_BY_NUMBER[index]) return part < PLACED_BY_NUMBER[index];
  }
  return false;
}

// Whether the sockets not in use can be left out in the look the node is
// drawn in now. The classic look always can.
export function rowsCanHide({ nodes2 = false, version } = {}) {
  return !nodes2 || nodes2HidesRows(version);
}

// The frontend tells nobody when the look changes between classic and Nodes
// 2.0: it only sets LiteGraph.vueNodesMode. `run` is called once after each
// change of that flag, when the frontend is done with its own switch. The
// flag keeps working as before for everyone who reads or sets it. Returns
// false, and changes nothing, when the flag cannot be watched.
export function onLookSwitch(liteGraph, run) {
  const own = liteGraph ? Object.getOwnPropertyDescriptor(liteGraph, "vueNodesMode") : undefined;
  if (!own?.configurable) return false;
  if (own.get ? !own.set : !own.writable) return false;
  let stored = own.value;
  const read = own.get ? () => own.get.call(liteGraph) : () => stored;
  const write = own.set ? (value) => own.set.call(liteGraph, value) : (value) => { stored = value; };
  Object.defineProperty(liteGraph, "vueNodesMode", {
    configurable: true,
    enumerable: own.enumerable,
    get: read,
    set(value) {
      const before = read() === true;
      write(value);
      if ((read() === true) !== before) queueMicrotask(run);
    },
  });
  return true;
}

// A node's id comes from the workflow file and can be any text, so it goes
// into a style rule escaped: it can name a row and nothing else.
const cssText = (value) => String(value).replace(/[^A-Za-z0-9_-]/g, (char) => `\\${char.codePointAt(0).toString(16)} `);

// The style rule for one node in Nodes 2.0: it hides the row of each hidden
// socket. `keys` are "in-<index>" and "out-<index>". Up to frontend 1.61.9,
// Nodes 2.0 measures where the sockets are only when the node or its widget
// grid changes size, and a row that comes or goes in the shorter column
// changes neither, which left wires ending beside their dots. `nudge` makes
// the grid a tenth of a pixel narrower; flipping it makes the frontend
// measure again.
export function hiddenRowsRule(nodeId, keys, nudge = false) {
  const id = cssText(nodeId);
  const rows = keys.length ? `${keys.map((key) => `.lg-slot:has([data-slot-key="${id}-${key}"])`).join(",")}{display:none}` : "";
  return nudge ? `${rows}[data-widgets-grid-node-id="${id}"]{padding-left:0.1px}` : rows;
}

// A socket with a position of its own gets no row: the frontend only stacks
// the ones without (and writes the position into the saved file, which
// js/h3_sockets/index.js takes out again).
const PARKED = [0, -4000];
const noDraw = () => {};

// Hide or show one socket of a live node. Returns false, and changes
// nothing, when it cannot be done here: a frontend whose sockets do not draw
// themselves, or a socket that was placed by someone else.
export function setSocketHidden(slot, hidden) {
  if (!slot || typeof slot.draw !== "function") return false;
  if (!slot._ausbossHidden && slot.pos) return false;
  if (hidden === Boolean(slot._ausbossHidden)) return true;
  slot._ausbossHidden = hidden;
  if (hidden) {
    slot.pos = PARKED;
    slot.draw = noDraw;
    slot.drawCollapsed = noDraw;
  } else {
    delete slot.pos;
    delete slot.draw;
    delete slot.drawCollapsed;
  }
  return true;
}
