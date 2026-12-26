# Cast Canvas · MOSS-Image

Draw a box for each person in your picture and give each box its own words and
its own LoRA. MOSS-Image puts everyone where you drew them, and each LoRA only
changes its own person. Use it for a picture with two or more characters, each
from a different LoRA.

## How to use it

1. Wire your MOSS-Image model into `model` and its text encoder (Qwen3.5 9B,
   loaded with CLIP Loader as type `moss_image`) into `clip`.
2. Pick the picture's shape and size in the menus above the canvas, or wire
   `width` and `height`.
3. Drag on the canvas to draw a box for each person. A new box is a **Person**.
4. Under the canvas, click a box's chip (or the box itself) and:
   - type what that person looks like, wears and does, with the LoRA's trigger
     word,
   - press **Add LoRA** and pick the LoRA for that person.
5. Describe the whole picture (the place, the light, the style) in the box above
   the canvas.
6. Wire `model`, `positive`, `negative` and `latent` into a KSampler, then decode
   the picture as usual.

After a run the picture sits behind the boxes, with an outline around each body
the node found. Use it to move a box and run again. **Load image** puts your own
picture behind the boxes to draw on; it is only a guide, the render never sees it.

## Where two boxes cross

The part where two boxes cross belongs to one of them. The other box's words and
LoRA stay out of it. The overlap shows in its owner's colour with a button such as
**2 blocks 1**; click it to give the overlap to the other box. The box editor has
the same choice under **Overlap with box N**.

A person, or any box with a LoRA, wins an overlap over a box without one. Between
two people the box in front wins, unless you pick. Only overlaps that matter are
marked: two plain objects crossing, or an object inside a person, need no choice.

## The boxes

- **Person**: someone in the picture. Their LoRAs stay on their body.
- **Object**: a thing, an animal, a prop. Its caption says what it is.
- **Text**: words written in the picture, such as a sign. Type the exact words in
  the field below the caption; the caption says how they look.

**Disable** leaves a box out of the run but keeps it and its number. **Back** and
**Front** change which box is in front. **Scene LoRAs** are LoRAs for the whole
picture: **Apply** chooses whether they also act inside the boxes or only outside
them.

## Comic pages, collages, colors and tags

Under **Canvas**, below the boxes, you tell MOSS-Image how the picture is laid out:

- **Single** is one picture. This is what you get if you leave it alone.
- **Multi panel** is for several panels, as on a comic page. Say in the scene how
  many panels there are, and draw a box for each thing where it goes.
- **Collage** is several pictures put together as one. With a few boxes it often
  looks much like Multi panel.
- **+ Medium** says what kind of picture it is, such as `poster` or
  `studio photography`.
- **+ Colors** sets the main colors of the picture, as names or hex codes such as
  `#ff8800`. **+** beside the field picks one.

A box can have its own tags and colors too: open its **⋯** menu and pick **Add
tags** or **Add colors**. Put a comma between two. An empty field sends nothing.

These need at least one box on the canvas. Without a box MOSS-Image only reads the
scene text.

Wire text into `caption_1`, `caption_2` or `caption_3` to replace the caption of
box 1, 2 or 3 from another node. Empty text keeps the caption typed on the canvas.

## Keys

Click the canvas first. Then:

- arrows move the chosen box 16 pixels, with Alt 1 pixel,
- Delete removes it, Ctrl + D copies it,
- [ and ] send it back or bring it forward,
- Ctrl + Z and Ctrl + Y undo and redo,
- Esc lets go of the box, Ctrl + Enter queues a run.

Shift + drag draws a new box over an existing one. Hold Alt while dragging to
leave the 16-pixel grid.

## Settings

- **Separation**: how strictly the boxes ignore each other's captions. 1 keeps
  people apart. Lower it if they should look alike or touch more.
- **Batch**: pictures per run.

Under **More**:

- **Softness**: blends each LoRA this many pixels past its box edges. 0 follows the
  boxes exactly.
- **Follow**: **bodies** finds each person a few steps in and keeps their LoRAs to
  the shape of their body; **boxes** keeps the boxes all the way.
- **Scan step**: after how many steps the bodies are found.
- **Draft**: **first** renders a quick draft to find the bodies, then starts the
  picture over with their outlines from the first step. It keeps small details,
  such as glasses, off the wrong person, and costs a few more steps.
- **Segmenter**: what finds the people. **YOLO** is quick and needs the
  `ultralytics` package and a person model in `models/ultralytics/segm`.
  **SAM 3.1** keeps people who touch apart better and needs
  `sam3.1_multiplex_fp16.safetensors` in `models/checkpoints`.

## Outputs

- `model`: the model with each box's LoRAs kept to that box.
- `positive`, `negative`: the prompts for the sampler.
- `latent`: an empty latent at the canvas size, batch size deep.
- `masks`: one mask per box, back to front, the box as drawn (not the body
  outline). For other nodes.
- `prompt`: the full prompt the model reads, to check what it got.

## Technical details

- Each box's LoRAs are added only to the picture tokens inside that box (or
  inside the body found there) and to that box's own caption. The model file is
  never changed, so other nodes that use the same model are not affected.
- LoRAs of the usual kind (LoRA, LoHa, LoKr) can be kept to a box. OFT, BOFT
  and GLoRA change the whole layer and cannot; the node says so if you pick one.
- Body finding looks at the sampler's guess of the finished picture after the
  scan step, and again at two and four times that step, but not past 60% of
  the steps. A person it misses keeps their box. Each body found is matched to
  the person box it overlaps most.
- YOLO runs on the CPU and uses no video memory. SAM 3.1 runs on the graphics
  card and takes about 1 to 1.5 GB while it looks.
- The **Canvas** choices are written into the prompt as MOSS-Image's own fields:
  `summary.canvas` (`single`, `multi_panel` or `collage`), `summary.meta` (Medium),
  `summary.palette`, and `tags` and `palette` on a box. The `prompt` output shows
  them. Through the API they go in the `canvas` text under the same names:
  `"summary": {"canvas": "collage", "meta": ["poster"], "palette": ["teal"]}`,
  and `"tags": [...]` and `"palette": [...]` on a box.
- Separation keeps the picture inside one box from reading the other boxes'
  captions; the scene stays readable for everyone.
