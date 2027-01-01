# Crop For Inpaint

Cuts out the part of a picture you masked, with some of what is around it, so
the model repaints just that part at full detail instead of the whole picture
shrunk down. Use it with **Stitch Inpaint 🆎**, which pastes the result back
exactly where it came from.

Your picture shows on the node. **Green** is your mask, the part that gets
repainted. **Blue** is the context: what the model sees around it, so the new
part fits in. Want it to see more or less? Drag a dotted edge. That is all
most pictures need.

Everything else is under **More**. **Context** there sets the blue area for
you: **tight** gives the painted part the most detail, **wide** shows the
model more of the scene, and **normal** is the start. Dragging an edge turns
it to **custom**. Picking **custom** yourself keeps the area just as it is.

With a mask painted on a Load Image the colors are there right away. With a
mask from another node, or with this node inside a subgraph, run once to see
them.

The model gets a picture of about 1 megapixel, however small the masked part
is, so lips or an eye come back clean. That is **Target**, under **More**,
then **Target size, extend**. For a large area in a big photo, raise it to 2
to keep more of the fine detail, or set it to 0 to send the crop at its own
size.

A workflow saved earlier keeps its own Target, often 0. When a small part is
sent that way it often comes back with jagged edges, and the card says so
after a run, for example "192 × 160, raise Target". Set **Target** to 1.

The **Extend** rows (`extend_*`) add new space on a
side of the picture, which is how the pair outpaints.

## Controls

All but the two inputs and **Preview** are under **More**. A workflow saved
before that fold existed opens with it open.

- **image**: BHWC image or video frames to crop around the mask.
- **mask**: White marks the area to inpaint. A multi-frame mask is unioned
  into one crop window so a whole video shares one stitcher; an empty mask
  selects the full image, and **Empty mask** on Stitch Inpaint 🆎 says
  whether the whole edit is then pasted back. A picture with no
  mask painted on it stops the run with "No mask painted" and how to paint
  one (core Load Image sends a small blank stand-in in that case). A mask
  of another size than the picture also stops the run, and the message
  gives both sizes.
- **Context** (`context`): How much picture to keep around the painted part,
  the same on every side. **tight**, **normal** and **wide** follow the size
  of what you painted. **custom** is your own area: what you dragged, or what
  the last pick gave you. Its two numbers are below. The crop
  moves over when it would pass the picture's edge. When it's bigger than the
  picture, **Stay in picture** decides what happens.
- **Context scale** (`context_factor`, in the **Target size, extend** fold):
  Counts on custom. Makes the crop this
  many times the size of what you painted. A tall mask gets more room above
  and below than at its sides.
- **Extra context** (`context_pixels`, in the same fold): Counts on
  custom. Adds this many
  pixels on every side, on top of Context scale. Dragging an edge of the
  blue area sets this, and puts Context scale at 1.
- **Preview** (`preview`): Shows your picture with the green and blue. The line on
  the left says how much of your picture the model gets, and at what size. Off
  makes the node shorter.
  The edges can't be dragged while Context or Extra context comes in on a
  wire.
- **Stay in picture** (`keep_inside`, on by default): Keeps the crop inside
  the picture. When the context would reach past an edge (a big mask, or a
  small picture), the crop stops at that edge, so the model sees only real
  picture and, after a **Target** rescale, paints the new part larger and
  sharper. Off is the old behavior: the crop runs past the edge and the
  extra space is filled with stretched copies of the edge pixels. One catch
  with it on: the model sees more of what's around your mask and carries it
  on, so paint over leftovers at the mask's edge that you don't want kept.
- **Blend** (`blend_pixels`): Feather width used *only when pasting back*:
  the paste mask is widened by this many pixels and blurred. The sampling
  mask sent to the inpainter stays hard-edged, so feathering never weakens
  what the model sees. `0` pastes with the raw mask.
- **Multiple** (`output_multiple`): The crop's size is rounded up to a
  multiple of this. Keep it at `32` (the default) for Qwen Image 2.1, Flux
  and most newer models. Their VAE trims a picture that is not a multiple
  of 16 or 32, and the trimmed result, stretched back over the crop, looks
  slightly bigger than the original. Stitch Inpaint says so in the console
  when that happens.
- **Target width / Target height** (`target_width` / `target_height`, in
  the **Target size, extend** fold): Rescale the crop to a fixed size for
  the sampler. `0` keeps the native crop size; setting only one dimension
  derives the other from the crop's aspect ratio. Explicit values here
  override `target_megapixels`. When the crop is rescaled, the crop area
  takes in a few more pixels of context on one side so it has the exact
  shape of the target size, and the picture is scaled the same amount
  both ways, never stretched.

### Shaping the mask

- **Grow** (`mask_grow`): Dilate the sampling mask by this many pixels
  (negative shrinks) so the inpainter repaints past the drawn edge. This
  reshapes what gets painted, unlike `blend_pixels`, which only feathers the
  paste-back.
- **Blur** (`mask_blur`): Gaussian sigma softening the sampling mask's
  edge, for models that honor soft masks. `0` keeps the hard edge.
- **Invert mask** (`invert_mask`): Inpaint the black area instead of the
  white area — everything outside the drawn region. Applied before growing
  or blurring.

### Sizing the crop

On the card, the **Target size, extend** fold holds these rows,
**Target width / Target height** and the **Extend** rows.

- **Target** (`target_megapixels`): Rescale the crop for the sampler so its
  area is about this many megapixels. A new node starts at `1.0`, which
  suits most models; `0` keeps the native crop size, and is what an API
  prompt without this input runs with. Explicit `target_width`/`target_height` wins.
  The "raise Target" note shows when all three are `0` and the crop is under
  512 × 512 pixels in area.
- **Rescale** (`rescale_algorithm`): Resize filter for both directions of
  the sampler round trip. `bilinear` is the safe default, `bicubic` keeps
  upscales a touch crisper, `area` suits heavy downscales, `nearest` never
  invents pixels.

### Outpainting

- **Extend left / Extend right / Extend up / Extend down** (`extend_left` /
  `extend_right` / `extend_up` / `extend_down`): Grow the picture itself by
  this many pixels on that side. The new bands are filled with stretched
  copies of the edge pixels, are always painted (even with **Invert mask**
  on), and become part of the stitched output — draw nothing and the
  extended bands alone are inpainted.

## Outputs

- **image**: The cropped region, sized for the sampler.
- **mask**: The matching hard-edged sampling mask (soft only where
  `mask_blur` says so).
- **stitcher**: Everything Stitch Inpaint needs to put the result back.

## Wiring

```text
Load Image ── Crop For Inpaint ── image ──> your inpaint ── image ──> Stitch Inpaint
                   │  └── mask ─────────────────┘                          │
                   └── stitcher ───────────────────────────────────────────┘
```

Any inpainting sampler fits between the two nodes the same way — connect
the crop's `image` and `mask` to it, then its output to Stitch Inpaint's
`inpainted` input.

A picture with see-through parts keeps them through the pair. ComfyUI's
Load Image splits them off into its `mask`; wire its `IMAGE` and `MASK`
into **Join Image with Alpha** to put them back on before the crop. The
sampler gets the colours, and Stitch Inpaint gives the result its clear
parts back.

## Technical details

- Tight, normal and wide add 10%, 25% and 60% of the painted part's mean side
  (the square root of its width × height), in steps of 8 and never under 16,
  64 and 128 pixels. The crop always keeps twice **Blend** around the painted part too.
- A workflow saved before these picks existed opens on **custom** with its own
  numbers and the preview off, so it crops as it did. An API prompt without
  `context` runs as custom.
- Picking **custom** writes the area on show into the two numbers. With no
  picture on show (**Preview** off, or a mask that needs a run first) it sets
  Context scale to 1.2, 1.5 or 2.2 instead, which is the same area for a
  square mask of a few hundred pixels and close for others.
- The preview draws the crop from the node's settings in the browser, with
  the same maths as the node. Values that come in on a wire are read from the
  last run. A negative **Grow** is exact for a solid shape; thin parts that
  vanish show after a run.
- Starting values: Context `normal`, Context scale `1.2`, Blend `16` px, Multiple `32`, Target
  `1` MP; Grow, Blur, Extra context, Target width and height and the Extend
  rows start at `0`.
- With no Target size set, the crop is still rounded up to **Multiple**, so
  with **Stay in picture** on it can still reach a few pixels (at most
  Multiple - 1) past an edge.
