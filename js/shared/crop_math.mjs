// The part of a picture Crop For Inpaint hands the model, worked out in the
// browser so the outline on the node moves while a setting is dragged.
// The same whole-pixel maths as build_crop in nodes/_inpaint_crop_helpers.py;
// tests/crop_view.test.mjs holds it to that node's own answers
// (tests/fixtures/crop_view.json). No DOM, so node:test covers it.
//
// A box is [x, y, width, height] in picture pixels.

// How much room each pick leaves around the painted part, as a share of its size.
export const CONTEXT_SHARES = { tight: 0.1, normal: 0.25, wide: 0.6 };
export const CONTEXT_CUSTOM = "custom";
const CONTEXT_LEAST = { tight: 16, normal: 64, wide: 128 };

// Python rounds a half to the even number.
const pyRound = (value) => {
  const floor = Math.floor(value);
  const part = value - floor;
  if (part !== 0.5) return part < 0.5 ? floor : floor + 1;
  return floor % 2 ? floor + 1 : floor;
};
const upTo = (value, multiple) => Math.ceil(Math.max(1, value) / multiple) * multiple;
const least1 = (value) => Math.max(1, pyRound(value));

export function contextRoom(box, context) {
  const side = Math.sqrt(box[2] * box[3]);
  return Math.max(CONTEXT_LEAST[context], Math.floor((CONTEXT_SHARES[context] * side) / 8 + 0.5) * 8);
}

// The numbers that give the same area as a pick, so that choosing custom
// keeps what is there. Before the painted part is known (no run yet, or the
// picture is off) a scale stands in: the same room on a square mask.
export function customNumbers(context, box = null) {
  const even = { context_left: 0, context_right: 0, context_up: 0, context_down: 0 };
  if (box) return { context_factor: 1, context_pixels: contextRoom(box, context), ...even };
  return { context_factor: 1 + 2 * CONTEXT_SHARES[context], context_pixels: 0, ...even };
}

// Shift a box into the picture; one too big for it is centred.
const fit = ([x, y, w, h], W, H) => [
  w <= W ? Math.min(Math.max(x, 0), W - w) : -Math.floor((w - W) / 2),
  h <= H ? Math.min(Math.max(y, 0), H - h) : -Math.floor((h - H) / 2),
  w, h,
];
const holds = (a, b) => a[0] <= b[0] && a[1] <= b[1] && a[0] + a[2] >= b[0] + b[2] && a[1] + a[3] >= b[1] + b[3];
const around = (a, b) => {
  const x = Math.min(a[0], b[0]);
  const y = Math.min(a[1], b[1]);
  return [x, y, Math.max(a[0] + a[2], b[0] + b[2]) - x, Math.max(a[1] + a[3], b[1] + b[3]) - y];
};

function matchShape(rect, tw, th, W, H, inside, keep) {
  const [x, y, w, h] = rect;
  if (w * th === h * tw) return rect;
  const wide = w * th < h * tw;
  const grown = wide ? [least1((h * tw) / th), h] : [w, least1((w * th) / tw)];
  const shrunk = wide ? [w, least1((w * th) / tw)] : [least1((h * tw) / th), h];
  const place = (size, at) => fit([pyRound(at[0] - size[0] / 2), pyRound(at[1] - size[1] / 2), ...size], W, H);
  const middle = [x + w / 2, y + h / 2];
  const wider = place(grown, middle);
  if (!inside || (grown[0] <= W && grown[1] <= H)) return wider;
  for (const at of [middle, [keep[0] + keep[2] / 2, keep[1] + keep[3] / 2]]) {
    const narrower = place(shrunk, at);
    if (holds(narrower, keep)) return narrower;
  }
  return wider;
}

const whole = (value) => Math.max(0, Math.trunc(Number(value) || 0));

// The picture with its Extend bands, and the box of what gets painted after
// Invert, Grow and Blur. `view` is { width, height, box, rest }: the box of
// the mask as painted, and of everything it leaves out (null when empty).
// A box that Grow shrinks is exact for a solid shape; a thin one can vanish.
export function paintedBox(view, values) {
  const left = whole(values.extend_left);
  const right = whole(values.extend_right);
  const up = whole(values.extend_up);
  const down = whole(values.extend_down);
  const width = view.width + left + right;
  const height = view.height + up + down;
  const from = values.invert_mask ? view.rest : view.box;
  let box = from ? [from[0] + left, from[1] + up, from[2], from[3]] : null;
  const bands = [];
  if (left) bands.push([0, 0, left, height]);
  if (right) bands.push([width - right, 0, right, height]);
  if (up) bands.push([0, 0, width, up]);
  if (down) bands.push([0, height - down, width, down]);
  for (const band of bands) box = box ? around(box, band) : band;
  if (box) {
    const blur = Math.max(0, Number(values.mask_blur) || 0);
    const grow = Math.trunc(Number(values.mask_grow) || 0) + (blur > 0 ? Math.max(1, Math.ceil(blur * 3)) : 0);
    // An edge that lies on the picture's own edge does not move in.
    const edge = (at, far) => (grow < 0 && at === far ? 0 : grow);
    const x0 = Math.max(0, box[0] - edge(box[0], 0));
    const y0 = Math.max(0, box[1] - edge(box[1], 0));
    const x1 = Math.min(width, box[0] + box[2] + edge(box[0] + box[2], width));
    const y1 = Math.min(height, box[1] + box[3] + edge(box[1] + box[3], height));
    box = x1 > x0 && y1 > y0 ? [x0, y0, x1 - x0, y1 - y0] : null;
  }
  return { box, width, height, left, up };
}

// What the crop is: { rect, asked, size: [w, h] the model gets, box, width,
// height, left, up }. `asked` is the area before it is rounded to that size. `rect` can reach past the picture while Stay in
// picture is off.
export function cropView(view, values) {
  const frame = paintedBox(view, values);
  const { box, width: W, height: H } = frame;
  const multiple = Math.max(1, whole(values.output_multiple));
  const inside = values.keep_inside !== false;
  let rect = [0, 0, W, H];
  let keep = box;
  if (box) {
    const picked = values.context in CONTEXT_SHARES;
    const factor = picked ? 1 : Math.max(1, Number(values.context_factor) || 1);
    const extra = picked ? contextRoom(box, values.context) : whole(values.context_pixels);
    const gw = least1(box[2] * factor);
    const gh = least1(box[3] * factor);
    rect = [box[0] - Math.floor((gw - box[2]) / 2) - extra, box[1] - Math.floor((gh - box[3]) / 2) - extra, gw + 2 * extra, gh + 2 * extra];
    const blend = whole(values.blend_pixels);
    if (blend) {
      const reach = blend * 2;
      const x0 = Math.max(0, box[0] - reach);
      const y0 = Math.max(0, box[1] - reach);
      keep = [x0, y0, Math.min(W, box[0] + box[2] + reach) - x0, Math.min(H, box[1] + box[3] + reach) - y0];
      rect = around(rect, keep);
    }
    if (inside) {
      if (rect[2] > W) [rect[0], rect[2]] = [0, W];
      if (rect[3] > H) [rect[1], rect[3]] = [0, H];
    }
    rect = fit(rect, W, H);
    if (!picked) {
      const own = (side) => whole(values[`context_${side}`]);
      let [x0, y0, x1, y1] = [rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3]];
      x0 = Math.min(x0, Math.max(0, x0 - own("left")));
      y0 = Math.min(y0, Math.max(0, y0 - own("up")));
      x1 = Math.max(x1, Math.min(W, x1 + own("right")));
      y1 = Math.max(y1, Math.min(H, y1 + own("down")));
      rect = [x0, y0, x1 - x0, y1 - y0];
    }
  }
  const asked = rect;
  let tw = whole(values.target_width);
  let th = whole(values.target_height);
  const area = Math.max(0, Number(values.target_megapixels) || 0);
  if (!tw && !th && area > 0) {
    const scale = Math.sqrt((area * 1e6) / (rect[2] * rect[3]));
    tw = least1(rect[2] * scale);
    th = least1(rect[3] * scale);
  }
  if (tw || th) {
    if (!tw) tw = least1((rect[2] * th) / rect[3]);
    if (!th) th = least1((rect[3] * tw) / rect[2]);
    tw = upTo(tw, multiple);
    th = upTo(th, multiple);
    rect = matchShape(rect, tw, th, W, H, inside, keep ?? [0, 0, W, H]);
  } else {
    const w = upTo(rect[2], multiple);
    const h = upTo(rect[3], multiple);
    rect = fit([rect[0] - Math.floor((w - rect[2]) / 2), rect[1] - Math.floor((h - rect[3]) / 2), w, h], W, H);
    [tw, th] = [w, h];
  }
  // + 0 turns the minus zero a centred box can hold into a plain one.
  return { ...frame, asked, rect: rect.map((value) => value + 0), size: [tw, th] };
}

// ---------- dragging ----------

// The blue area's four sides: [axis, which way is outward].
const SIDES = { left: [0, -1], right: [0, 1], up: [1, -1], down: [1, 1] };
const eachSide = (make) => Object.fromEntries(Object.keys(SIDES).map((side) => [side, make(side)]));

// How far each side can go before it meets the picture's edge.
export const roomToEdge = ({ box, width, height }) => ({
  left: box[0], right: width - box[0] - box[2], up: box[1], down: height - box[1] - box[3],
});

// The room on each side when a drag starts, before the size is rounded for
// the model. No more than the picture holds: past its edge there is nothing
// to take hold of, and a drag inward must answer at once.
export function roomsAtStart(crop) {
  const { box, asked } = crop;
  const has = { left: box[0] - asked[0], right: asked[0] + asked[2] - box[0] - box[2], up: box[1] - asked[1], down: asked[1] + asked[3] - box[1] - box[3] };
  const most = roomToEdge(crop);
  return eachSide((side) => Math.min(most[side], Math.max(0, has[side])));
}

// The rooms once the sides in hand moved `moved` ({ x, y }, picture pixels)
// since the drag began, in steps of 8. Only those sides change. With `every`
// (Alt on a corner) all four take the larger of the corner's two moves.
export function roomsAfterDrag(start, sides, moved, most, every = false) {
  const out = (side) => SIDES[side][1] * (SIDES[side][0] ? moved.y : moved.x);
  const further = Math.max(...sides.map(out));
  const nearer = Math.min(...sides.map(out));
  const same = further >= -nearer ? further : nearer;
  return eachSide((side) => {
    if (!every && !sides.includes(side)) return start[side];
    const room = start[side] + (every ? same : out(side));
    return Math.min(most[side], Math.max(0, Math.round(room / 8) * 8));
  });
}

// The room there is before the four sides add theirs, once a drag has put
// the all-round numbers away: what Blend keeps around the painted part, and
// what Context scale gives when it comes in on a wire.
export const roomsBeforeSides = (view, values, factor = 1) => roomsAtStart(cropView(view, {
  ...values, context: "custom", context_factor: factor, context_pixels: 0, context_left: 0, context_right: 0, context_up: 0, context_down: 0,
}));

// The four sides' own numbers for this much room on each. What is there
// without them stays out, so a side nobody moved holds no number it does not
// need. `held` names the sides in hand: the others keep their number when it
// alone made their room, also where the picture's edge cuts it short.
export function sideNumbers(view, values, rooms, { factor = 1, held = null } = {}) {
  const base = roomsBeforeSides(view, values, factor);
  const alone = values.context === "custom" && !whole(values.context_pixels) && Number(values.context_factor) === Number(factor);
  return Object.fromEntries(Object.keys(rooms).map((side) => {
    const name = `context_${side}`;
    return [name, held && alone && !held.includes(side) ? whole(values[name]) : Math.max(0, rooms[side] - base[side])];
  }));
}

// How far the outline runs past the picture on its worst side, in pixels.
export function pastEdge({ rect, width, height }) {
  return Math.max(0, -rect[0], -rect[1], rect[0] + rect[2] - width, rect[1] + rect[3] - height);
}

// Share of the picture the outline takes in, in whole percent.
export function shareOf(crop) {
  const [x, y, w, h] = crop.rect;
  const seenW = Math.min(crop.width, x + w) - Math.max(0, x);
  const seenH = Math.min(crop.height, y + h) - Math.max(0, y);
  return Math.round((100 * Math.max(0, seenW) * Math.max(0, seenH)) / (crop.width * crop.height));
}

// The box around the outline and the picture, which is what the stage shows.
export const stageBox = (crop) => around([0, 0, crop.width, crop.height], crop.rect);

// The box of the painted part of an RGBA picture as core Load Image reads
// it: painted is where the picture is see-through. { box, rest }.
export function boxesFromAlpha({ w, h, data }) {
  const found = [[w, h, -1, -1], [w, h, -1, -1]];
  const add = (edge, x, y) => {
    if (x < edge[0]) edge[0] = x;
    if (y < edge[1]) edge[1] = y;
    if (x > edge[2]) edge[2] = x;
    if (y > edge[3]) edge[3] = y;
  };
  for (let y = 0; y < h; y += 1) {
    for (let x = 0; x < w; x += 1) {
      const alpha = data[(y * w + x) * 4 + 3];
      if (alpha < 255) add(found[0], x, y);
      if (alpha > 0) add(found[1], x, y);
    }
  }
  const [box, rest] = found.map(([x0, y0, x1, y1]) => (x1 < 0 ? null : [x0, y0, x1 - x0 + 1, y1 - y0 + 1]));
  return { box, rest };
}

// The word on the blue area: its height with the space to the edge, and the
// width it may need (a little over what it takes in English).
const NAME_ROOM = 20;
const NAME_WIDTH = 60;

// The word sits above the area, else below it, so it never covers a small
// mask. Only an area as tall as the picture has it inside, clear of the corner handle.
export function namePlace([left, top, width, height], viewWidth, viewHeight) {
  const inside = top < NAME_ROOM && viewHeight - top - height < NAME_ROOM;
  const y = inside ? top + 8 : top >= NAME_ROOM ? top - NAME_ROOM : top + height + 4;
  return [Math.max(0, Math.min(left + (inside ? 14 : 0), viewWidth - NAME_WIDTH)), y];
}
