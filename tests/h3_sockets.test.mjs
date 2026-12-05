import assert from 'node:assert/strict';
import test from 'node:test';
import {
  INPUT_NAMES, OUTPUT_NAMES, SHOW_ALL, chipsToShow, dropTarget, hiddenRowsRule, nodes2HidesRows, onLookSwitch, rowsCanHide,
  setSocketHidden, socketsToShow,
} from '../js/shared/h3_sockets.mjs';

const BASE_IN = ['clip', 'picture_1', 'video', 'voice', 'song'];
const BASE_OUT = ['prompt', 'frames', 'width', 'height'];
const sorted = (names) => [...new Set(names)].sort();
const shows = (wiredInputs, wiredOutputs = [], showAll = false) => {
  const { inputs, outputs } = socketsToShow({ wiredInputs, wiredOutputs, showAll });
  return { inputs: sorted(inputs), outputs: sorted(outputs) };
};
const expectShown = (wiredInputs, moreInputs, moreOutputs) => {
  const got = shows(wiredInputs);
  assert.deepEqual(got.inputs, sorted([...BASE_IN, ...moreInputs]), `inputs with ${wiredInputs.join(', ') || 'nothing'} wired`);
  assert.deepEqual(got.outputs, sorted([...BASE_OUT, ...moreOutputs]), `outputs with ${wiredInputs.join(', ') || 'nothing'} wired`);
};

test('the socket names are the node\'s own, in its order', () => {
  assert.deepEqual(INPUT_NAMES, ['clip', 'picture_1', 'picture_2', 'picture_3', 'picture_4', 'video', 'video_sound', 'voice', 'song']);
  assert.deepEqual(OUTPUT_NAMES, ['prompt', 'picture_1', 'picture_2', 'picture_3', 'picture_4', 'video', 'video_sound', 'voice', 'song', 'song_under', 'frames', 'width', 'height', 'keeps_clip_sound', 'who_goes']);
});

test('a fresh node shows five inputs and four outputs', () => expectShown([], [], []));
test('one picture shows the next picture input and its own output', () => expectShown(['picture_1'], ['picture_2'], ['picture_1']));
test('two pictures show a third input and two outputs', () => expectShown(['picture_1', 'picture_2'], ['picture_2', 'picture_3'], ['picture_1', 'picture_2']));
test('a picture on the third input shows every picture input and one packed output', () => expectShown(['picture_3'], ['picture_2', 'picture_3', 'picture_4'], ['picture_1']));
test('four pictures show four inputs and four outputs', () => {
  const all = ['picture_1', 'picture_2', 'picture_3', 'picture_4'];
  expectShown(all, all, all);
});
test('a video shows its sound input, its output, the keeps-sound flag and who goes', () => expectShown(['video'], ['video_sound'], ['video', 'keeps_clip_sound', 'who_goes']));
test('a video with its sound shows both outputs', () => expectShown(['video', 'video_sound'], ['video_sound'], ['video', 'video_sound', 'keeps_clip_sound', 'who_goes']));
test('a video sound alone shows its own row but no keeps-sound flag', () => expectShown(['video_sound'], ['video_sound'], ['video_sound']));
test('a voice shows the voice output', () => expectShown(['voice'], [], ['voice']));
test('a song shows the song output', () => expectShown(['song'], [], ['song']));
test('a voice and a song show the song to mix under', () => expectShown(['voice', 'song'], [], ['voice', 'song', 'song_under']));

test('an output with a wire on it always shows', () => {
  assert.deepEqual(shows([], ['song_under']).outputs, sorted([...BASE_OUT, 'song_under']));
});

test('show all returns every socket', () => {
  const got = shows([], [], true);
  assert.deepEqual(got.inputs, sorted(INPUT_NAMES));
  assert.deepEqual(got.outputs, sorted(OUTPUT_NAMES));
});

test('pulling the second picture\'s wire drops its output again', () => {
  assert.ok(shows(['picture_1', 'picture_2']).outputs.includes('picture_2'));
  const after = shows(['picture_1']);
  assert.equal(after.outputs.includes('picture_2'), false);
  assert.equal(after.inputs.includes('picture_3'), false);
});

const audioInputs = ({ voice = false, song = false, videoSoundShown = false } = {}) => [
  { name: 'video', type: 'IMAGE', wired: false, shown: true },
  { name: 'video_sound', type: 'AUDIO', wired: true, shown: videoSoundShown },
  { name: 'voice', type: 'AUDIO', wired: voice, shown: true },
  { name: 'song', type: 'AUDIO', wired: song, shown: true },
];

test('a wire that lands on a hidden socket moves to the first shown free one of its kind', () => {
  assert.equal(dropTarget(audioInputs(), 1), 2);
  assert.equal(dropTarget(audioInputs({ voice: true }), 1), 3);
});

test('a dropped wire stays put when nothing shown is free, or when it landed on a shown socket', () => {
  assert.equal(dropTarget(audioInputs({ voice: true, song: true }), 1), 1);
  assert.equal(dropTarget(audioInputs({ videoSoundShown: true }), 1), 1);
  assert.equal(dropTarget(audioInputs(), 9), 9);
});

// A socket as the frontend makes it: draw and drawCollapsed live on its class.
class Socket {
  constructor(name) { this.name = name; }
  draw() { return 'drawn'; }
  drawCollapsed() { return 'drawn collapsed'; }
}
const own = (slot, key) => Object.prototype.hasOwnProperty.call(slot, key);

test('hiding a socket parks it and silences its drawing', () => {
  const slot = new Socket('picture_2');
  assert.equal(setSocketHidden(slot, true), true);
  assert.equal(slot._ausbossHidden, true);
  assert.ok(Array.isArray(slot.pos), 'a position takes the socket out of the stacked rows');
  assert.equal(slot.draw(), undefined);
  assert.equal(slot.drawCollapsed(), undefined);
});

test('showing a socket again leaves it exactly as the frontend made it', () => {
  const slot = new Socket('picture_2');
  setSocketHidden(slot, true);
  assert.equal(setSocketHidden(slot, false), true);
  assert.equal(slot._ausbossHidden, false);
  for (const key of ['pos', 'draw', 'drawCollapsed']) assert.equal(own(slot, key), false, key);
  assert.equal(slot.draw(), 'drawn');
});

test('a socket with no draw of its own kind is left alone and stays visible', () => {
  const slot = { name: 'x' };
  assert.equal(setSocketHidden(slot, true), false);
  assert.equal(own(slot, 'pos'), false);
  assert.equal(Boolean(slot._ausbossHidden), false);
});

test('a socket that came with its own position is never hidden and keeps it', () => {
  const slot = new Socket('placed');
  slot.pos = [10, 20];
  assert.equal(setSocketHidden(slot, true), false);
  assert.deepEqual(slot.pos, [10, 20]);
  setSocketHidden(slot, false);
  assert.deepEqual(slot.pos, [10, 20]);
});

test('a new node has no picture chip', () => {
  assert.deepEqual(chipsToShow({ wiredInputs: [] }), []);
  assert.deepEqual(chipsToShow(), []);
});

test('a chip shows for each picture and video with a wire, in the node\'s order', () => {
  assert.deepEqual(chipsToShow({ wiredInputs: ['picture_1'] }), ['picture_1']);
  assert.deepEqual(chipsToShow({ wiredInputs: ['video', 'picture_3', 'picture_1'] }), ['picture_1', 'picture_3', 'video']);
});

test('a voice, a song or a text model gets no chip', () => {
  assert.deepEqual(chipsToShow({ wiredInputs: ['clip', 'voice', 'song', 'video_sound'] }), []);
});

test('show all gives every picture chip and the video chip', () => {
  assert.deepEqual(chipsToShow({ wiredInputs: ['picture_2'], showAll: true }), ['picture_1', 'picture_2', 'picture_3', 'picture_4', 'video']);
});

test('the setting has the id the settings page lists it under', () => {
  assert.equal(SHOW_ALL, 'AusBoss.H3PromptWriter.ShowEverySocket');
});

test('the style rule hides one row for each hidden socket of a node', () => {
  assert.equal(
    hiddenRowsRule(7, ['in-2', 'out-1']),
    '.lg-slot:has([data-slot-key="7-in-2"]),.lg-slot:has([data-slot-key="7-out-1"]){display:none}',
  );
  assert.equal(hiddenRowsRule(7, []), '');
});

test('a node id from a workflow file cannot add style rules of its own', () => {
  const hostile = 'a"]){}body{background:url(https://example.com/x)}.x:has([q="';
  const rule = hiddenRowsRule(hostile, ['in-2'], true);
  assert.equal(rule.split('{').length - 1, 2, 'one block for the rows and one for the nudge, no more');
  assert.equal(rule.split('}').length - 1, 2);
  assert.equal(rule.split('"').length - 1, 4, 'only the quotes around the two attribute values');
  assert.doesNotMatch(rule, /url\(/);
});

test('the nudge adds a rule for the node\'s widget grid, so the frontend measures the rows again', () => {
  const plain = hiddenRowsRule(7, ['in-2']);
  const nudged = hiddenRowsRule(7, ['in-2'], true);
  assert.notEqual(nudged, plain);
  assert.ok(nudged.startsWith(plain));
  assert.match(nudged, /\[data-widgets-grid-node-id="7"\]\{padding-left:0\.1px\}$/);
  assert.match(hiddenRowsRule(7, [], true), /^\[data-widgets-grid-node-id="7"\]/, 'a node with nothing hidden can still be measured again');
});

const outputs = ({ voiceWired = true } = {}) => [
  { name: 'prompt', type: 'STRING', wired: false, shown: true },
  { name: 'picture_1', type: 'IMAGE', wired: false, shown: false },
  { name: 'video_sound', type: 'AUDIO', wired: false, shown: false },
  { name: 'voice', type: 'AUDIO', wired: voiceWired, shown: true },
];

test('an output can take more than one wire, so a shown one of the kind is the target even when wired', () => {
  assert.equal(dropTarget(outputs(), 2, { shared: true }), 3);
  assert.equal(dropTarget(outputs({ voiceWired: false }), 2, { shared: true }), 3);
  assert.equal(dropTarget(outputs(), 2), 2, 'an input takes one wire only');
  assert.equal(dropTarget(outputs(), 1, { shared: true }), 1, 'no picture output shows: the wire stays where it landed');
});

// A later release may give the node more pictures, added at the end of its lists.
const EIGHT_IN = [...INPUT_NAMES, 'picture_5', 'picture_6', 'picture_7', 'picture_8'];
const EIGHT_OUT = [...OUTPUT_NAMES, 'picture_5', 'picture_6', 'picture_7', 'picture_8'];
const eight = (wiredInputs) => {
  const { inputs, outputs } = socketsToShow({ wiredInputs, inputNames: EIGHT_IN, outputNames: EIGHT_OUT });
  return { inputs: sorted(inputs), outputs: sorted(outputs) };
};

test('a node with more picture sockets grows them one at a time too', () => {
  assert.deepEqual(eight([]).inputs, sorted(BASE_IN));
  const four = ['picture_1', 'picture_2', 'picture_3', 'picture_4'];
  assert.deepEqual(eight(four).inputs, sorted([...BASE_IN, ...four, 'picture_5']));
  assert.deepEqual(eight([...four, 'picture_5']).outputs, sorted([...BASE_OUT, ...four, 'picture_5']));
});

test('a socket the rule does not know is always shown', () => {
  const { inputs, outputs } = socketsToShow({ inputNames: [...INPUT_NAMES, 'new_input'], outputNames: [...OUTPUT_NAMES, 'new_output'] });
  assert.ok(inputs.has('new_input'));
  assert.ok(outputs.has('new_output'));
});

// Nodes 2.0 up to frontend 1.61.9 found each socket's dot on the page; from
// 1.61.10 it places every socket by its number in the list.
test('Nodes 2.0 leaves out rows on a frontend that finds each dot on the page', () => {
  for (const version of ['1.53.6', '1.58.5', '1.59.15', '1.60.3', '1.61.9']) assert.equal(nodes2HidesRows(version), true, version);
});

test('Nodes 2.0 shows every row from frontend 1.61.10, which places each socket by its number', () => {
  for (const version of ['1.61.10', '1.61.13', '1.62.0', '1.100.2', '2.0.0', 'v1.61.13', ' 1.61.10 ']) {
    assert.equal(nodes2HidesRows(version), false, version);
  }
});

test('a frontend that names no version shows every row in Nodes 2.0', () => {
  for (const version of [undefined, null, '', 'dev', '1.61']) assert.equal(nodes2HidesRows(version), false, String(version));
});

test('the classic look always leaves out the rows not in use, and Nodes 2.0 follows its frontend', () => {
  assert.equal(rowsCanHide(), true);
  assert.equal(rowsCanHide({ nodes2: false }), true);
  assert.equal(rowsCanHide({ nodes2: false, version: '1.61.13' }), true);
  assert.equal(rowsCanHide({ nodes2: true, version: '1.60.3' }), true);
  assert.equal(rowsCanHide({ nodes2: true, version: '1.61.13' }), false);
});

test('a switch of look runs once, after the frontend is done setting the flag', async () => {
  const liteGraph = { vueNodesMode: false };
  let runs = 0;
  assert.equal(onLookSwitch(liteGraph, () => { runs += 1; }), true);
  liteGraph.vueNodesMode = false;
  await Promise.resolve();
  assert.equal(runs, 0, 'the same look again is no switch');
  liteGraph.vueNodesMode = true;
  assert.equal(liteGraph.vueNodesMode, true, 'the flag reads back what was set');
  assert.equal(runs, 0, 'the run waits for the rest of the frontend\'s own switch');
  await Promise.resolve();
  assert.equal(runs, 1);
  liteGraph.vueNodesMode = false;
  await Promise.resolve();
  assert.equal(runs, 2);
  assert.equal(Object.keys(liteGraph).includes('vueNodesMode'), true, 'the flag is still listed on the object');
});

test('a flag another script already watches keeps its own getter and setter', async () => {
  let stored = false;
  let sets = 0;
  const liteGraph = {};
  Object.defineProperty(liteGraph, 'vueNodesMode', { configurable: true, enumerable: true, get: () => stored, set: (value) => { sets += 1; stored = value; } });
  let runs = 0;
  assert.equal(onLookSwitch(liteGraph, () => { runs += 1; }), true);
  liteGraph.vueNodesMode = true;
  await Promise.resolve();
  assert.deepEqual({ stored, sets, runs, read: liteGraph.vueNodesMode }, { stored: true, sets: 1, runs: 1, read: true });
});

test('a flag that cannot be watched is left exactly as it was', () => {
  const fixed = Object.defineProperty({}, 'vueNodesMode', { value: false, writable: true, configurable: false });
  assert.equal(onLookSwitch(fixed, () => {}), false);
  assert.deepEqual(Object.getOwnPropertyDescriptor(fixed, 'vueNodesMode'), { value: false, writable: true, enumerable: false, configurable: false });
  const readOnly = Object.defineProperty({}, 'vueNodesMode', { configurable: true, get: () => true });
  assert.equal(onLookSwitch(readOnly, () => {}), false, 'a flag with no setter');
  const frozen = Object.defineProperty({}, 'vueNodesMode', { value: true, writable: false, configurable: true });
  assert.equal(onLookSwitch(frozen, () => {}), false, 'a flag nobody can set');
  assert.equal(onLookSwitch({}, () => {}), false, 'no flag to watch');
  assert.equal(onLookSwitch(undefined, () => {}), false);
});
