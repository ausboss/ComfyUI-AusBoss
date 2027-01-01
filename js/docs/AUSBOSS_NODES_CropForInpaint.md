# Crop For Inpaint

Cuts out the part of a picture you masked, with some of what is around it, so
the model repaints just that part at full detail instead of the whole picture
shrunk down. Use it with **Stitch Inpaint 🆎**, which pastes the result back
exactly where it came from.

Your picture shows at the top of the node. **Green** is your mask, the part
that gets repainted. **Blue** is the context: what the model sees around it, so
the new part fits in. Want it to see more or less? Drag the blue area:

- **An edge** moves only that side.
- **A corner** moves the two sides next to it.
- **Alt + a corner** moves all four sides.

Or pick **Context** below the picture: **tight** gives the painted part the
most detail, **wide** shows the model more of the scene, and **normal** is the
start. Dragging turns it to **custom**.

With a mask painted on a Load Image the colors are there right away. With a
mask from another node, or with this node inside a subgraph, run once to see
them.

## Which setting do I need?

- **The new part lacks detail:** raise **Target** to 2.
- **It takes too long or runs out of memory:** lower **Target**.
- **You can see the seam:** raise **Blend**.
- **A thin line of the old part is left around the new one:** raise **Grow**.
- **You want to keep what you painted and change the rest:** turn on **Invert
  mask**.
- **You want to make the picture bigger on one side:** use the **Extend** rows
  under **More**.
- **The picture says "Runs past your picture":** the blue area goes over the
  edge, and the extra space is filled with stretched edge pixels. Turn on
  **Stay in picture**. If it is on, the size you asked for doesn't fit your
  picture's shape: set **Target width** and **Target height** back to 0.
- **You changed too much:** **Reset to defaults** is at the bottom of
  **More**. It leaves anything that comes in on a wire.

## A workflow you saved before

It looks and runs the way it did, with its own numbers. The one new thing is a
small **Preview** switch beside the outputs. Turn it on to get the picture and
the layout described here. Turn it off to go back. Once you have dragged the
blue area or picked another Context, it stays on the new layout, which has the
rows for those.

Its Target is often 0. When a small part is sent that way it often comes back
with jagged edges, and the card says so after a run, for example "192 × 160,
raise Target". Set **Target** to 1.

## Controls

- **image**: The picture, or the frames of a video, to crop around the mask.
- **mask**: White marks the part to repaint. A mask for several frames makes
  one crop that fits them all. An empty mask selects the full image, and
  **Empty mask** on Stitch Inpaint 🆎 says whether the whole edit is then
  pasted back. A picture with no mask painted on it stops the run with "No
  mask painted" and how to paint one. A mask of another size than the picture
  also stops the run, and the message gives both sizes.
- **Preview** (`preview`): Shows your picture with the green and blue. The
  line on the left says how much of your picture the model gets, and at what
  size. Off makes the node shorter. The blue area can't be dragged while
  Context, Extra context or one of the four sides comes in on a wire.
- **Context** (`context`): How much picture to keep around the painted part.
  **tight**, **normal** and **wide** follow the size of what you painted, the
  same on every side. **custom** is your own area: what you dragged, or what
  the last pick gave you.
- **Target** (`target_megapixels`): How big a picture the model gets, in
  megapixels. A new node starts at `1.0`, which suits most models, however
  small the masked part is, so lips or an eye come back clean. `0` sends the
  crop at its own size.
- **Grow** (`mask_grow`): Repaints this many pixels past the edge of your
  mask. Below 0 makes the mask smaller.
- **Blend** (`blend_pixels`): Softens the seam where the new part is pasted
  back, over this many pixels. The mask the model gets stays sharp. `0` pastes
  with the mask as it is.
- **Invert mask** (`invert_mask`): Keeps what you painted and repaints
  everything else. Applied before Grow and Blur.

### More: Custom context

These show while Context is **custom**. Dragging fills in the first four.

- **Context left / right / up / down** (`context_left`, `context_right`,
  `context_up`, `context_down`): More picture on that side only, in pixels.
  Each stops at the picture's edge.
- **Extra context** (`context_pixels`): This many pixels more on every side.
- **Context scale** (`context_factor`): Makes the crop this many times the
  size of what you painted. A tall mask gets more room above and below than at
  its sides.

### More: Size

- **Target width / Target height** (`target_width`, `target_height`): The
  exact size the model gets. `0` is off. They are used instead of Target. With
  only one set, the other follows the crop's shape. With both, the crop takes
  in more picture on the short side, so nothing is stretched.
- **Multiple** (`output_multiple`): The crop's size is rounded up to a
  multiple of this. `32` suits Qwen Image 2.1, Flux and most newer models, so
  you can usually leave it.
- **Rescale** (`rescale_algorithm`): How the crop is resized on the way to the
  model and back. `bilinear` is fine for most pictures, `bicubic` is a little
  sharper, `area` suits making things much smaller, `nearest` never mixes
  pixels.
- **Stay in picture** (`keep_inside`, on by default): Keeps the crop inside
  the picture. When the context would reach past an edge, the crop stops at
  that edge, so the model sees only real picture. Off lets it run past, and
  fills the extra space with stretched copies of the edge pixels. With it on
  the model sees more of what is around your mask and carries it on, so paint
  over leftovers at the mask's edge that you don't want kept.

### More: Mask edge

- **Blur** (`mask_blur`): Softens the edge of the mask the model gets, for
  models that can use a soft mask. To hide the seam, use **Blend** instead.

### More: Extend the picture

- **Extend left / right / up / down** (`extend_left`, `extend_right`,
  `extend_up`, `extend_down`): Makes the picture bigger by this many pixels on
  that side, and the model paints the new space. Paint no mask and only the
  new space is painted. It is painted with **Invert mask** on too.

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
- The crop moves over when the context would pass the picture's edge, and
  keeps its size. The four sides are added after that, on top of the room
  **Blend** keeps, and each stops at the picture's edge.
- A model whose VAE trims a picture that is not a multiple of 16 or 32 gives
  back a slightly smaller one, and stretched over the crop it looks slightly
  bigger than the original. That is what **Multiple** prevents, and Stitch
  Inpaint says so in the console when it happens.
- The "raise Target" note shows when Target, Target width and Target height
  are all `0` and the crop is under 512 × 512 pixels in area.
- A workflow saved before these picks existed opens on **custom** with its own
  numbers and the preview off, so it crops as it did. An API prompt without
  `context` runs as custom, and one without `target_megapixels` keeps the
  crop's own size.
- Picking **custom** writes the area on show into Extra context. A drag writes
  it into the four sides. With no
  picture on show (**Preview** off, or a mask that needs a run first) it sets
  Context scale to 1.2, 1.5 or 2.2 instead, which is the same area for a
  square mask of a few hundred pixels and close for others.
- The preview draws the crop from the node's settings in the browser, with
  the same maths as the node. Values that come in on a wire are read from the
  last run. A negative **Grow** is exact for a solid shape; thin parts that
  vanish show after a run.
- Starting values: Context `normal`, Context scale `1.2`, Blend `16` px, Multiple `32`, Target
  `1` MP; Grow, Blur, Extra context, the four sides, Target width and height and the Extend
  rows start at `0`.
- With no Target size set, the crop is still rounded up to **Multiple**, so
  with **Stay in picture** on it can still reach a few pixels (at most
  Multiple - 1) past an edge.
