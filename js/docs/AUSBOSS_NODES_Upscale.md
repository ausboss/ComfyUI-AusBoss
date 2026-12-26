# Upscale

Makes a picture or a video larger and sharper with the upscaler you pick:
SeedVR2, Kandinsky SR, or an upscale model such as 4x-UltraSharp. Use it as
the last step before Save Image or Save Video.

For a video, pick SeedVR2 and turn **Video** on. SeedVR2 then works on the
frames together, so the detail holds still from frame to frame.

Not sure which upscaler suits your picture? Open **Compare**, tick a few,
and run once. Each one gets a tab, and each tab shows its result against your
picture. The tab you leave picked is what the node puts out from then on.

## Models

The **Upscaler** list shows what is installed, one entry per model file:

- **SeedVR2**: a file with `seedvr2` in its name in `models/diffusion_models`,
  such as `seedvr2_3b_int8_convrot.safetensors`, plus its VAE
  `seedvr2_ema_vae_fp16.safetensors` in `models/vae`. It cleans up blur, noise
  and blocky compression, and keeps your picture's colours. It needs ComfyUI
  0.28.0 or newer. Get the files from
  [Comfy-Org/SeedVR2](https://huggingface.co/Comfy-Org/SeedVR2/tree/main/diffusion_models).
  A SeedVR2 file made for another node pack (`seedvr2_ema_...`) works too,
  as long as one ComfyUI SeedVR2 file sits in the same folder.
- **Kandinsky SR**: the Kandinsky ImageSR 2.0 file in
  `models/diffusion_models`. Get
  `Kandinsky-ImageSR-2.0-INT8-ConvRot.safetensors` (4 GB) from
  [kandinskylab/Kandinsky-ImageSR-2.0-INT8-ConvRot](https://huggingface.co/kandinskylab/Kandinsky-ImageSR-2.0-INT8-ConvRot),
  the same file ComfyUI's own Kandinsky template uses. The full file (7.9 GB),
  `transformer/diffusion_pytorch_model.safetensors` from
  [kandinskylab/Kandinsky-ImageSR-2.0](https://huggingface.co/kandinskylab/Kandinsky-ImageSR-2.0),
  works too and looks the same. The node recognises a file by what it holds, so
  a folder or a new name is fine. A workflow saved with one of the two runs with
  the other if that is the one you have. The Flash version does not run here.
  It needs the FLUX VAE, `ae.safetensors`, in `models/vae`. It adds fine
  detail such as hair, pores and fabric.
- **Model**: any upscale model in `models/upscale_models`. It is quick and
  light, and adds no new detail of its own.

Refresh the page, or press `R`, after adding a file.

## Controls

- **image**: the picture, or a batch of pictures.
- **Upscaler** (`upscaler`): which upscaler to use.
- **Scale** (`scale`, starts at `2`): how many times larger each side gets,
  from 1 to 4. At `1` the picture keeps its size and is only cleaned up.
- **VAE** (`vae`): shown for SeedVR2 and Kandinsky SR. The list only shows
  VAEs that suit the picked upscaler.
- **Creativity** (`creativity`, starts at `4`): Kandinsky SR only. `0` stays
  closest to your picture, `8` adds the most new detail.
- **Seed** (`seed`): SeedVR2 only. The same seed gives the same result.
- **Colour fix** (`color_fix`, starts at `lab`): SeedVR2 only. How its
  colours are set back to your picture's. `lab` is the most faithful.
- **Video** (`video`, starts off): SeedVR2 only, shown while SeedVR2 is picked
  or ticked in Compare. Turn it on when the pictures are a video's frames,
  such as from Load Video. SeedVR2 then works on the frames together and the
  detail holds still. Leave it off for separate pictures, or they would be
  mixed into each other.

## Videos

Load Video → Upscale → Save Video, with SeedVR2 picked and **Video** on.
Wire the clip's audio and fps straight to Save Video. The Upscale Video
example is set up this way.

- **SeedVR2 with Video on** is the one made for video: one clip, cleaned up
  as a whole, with no flicker of its own.
- **Kandinsky SR and upscale models** work one frame at a time. They run on a
  video too, but the fine detail they add can shimmer from frame to frame.
- A long or large video needs a lot of memory (RAM): the whole clip is held
  at the new size. Trim it, or lower **Scale**, if it runs out. A clip too
  long for the graphics card or the memory at once is worked on in
  overlapping pieces by itself, and a piece that still runs out of graphics
  memory is tried again smaller.

## Compare

Open **Compare** and tick the upscalers to try. The next run makes one result
each, one after another, and each tab shows how long it took and how big the
result is. Three views:

- **Result**: the upscaled picture alone.
- **A/B**: your picture (A) and the result (B) in one frame. Drag the line to
  wipe between them.
- **Side by side**: both next to each other.

Click the picture to see it at full size (1:1) where you clicked, and drag to
look around. Click again to go back. The mouse wheel still zooms the graph.

Pick a tab to make it the node's output. If a tab's result is still held, the
next run hands it on at once.

Each upscaler you compare uses its own VAE: the one in **VAE** if it suits it,
otherwise its usual one (`ae.safetensors` for Kandinsky SR).

When an upscaler doesn't fit on your graphics card, or its file or VAE isn't
here, its tab says so and the others still run.

## Outputs

- **image**: the picture from the picked upscaler.
- **compare_images**: every compared result as one batch, in tab order. With
  Compare closed, the same picture as **image**.

## Slow computers

With Compare closed, only the picked upscaler runs. The node saves no preview
files and draws nothing extra, so it costs what that upscaler costs.

With Compare open:

- the upscalers run one at a time, and each is cleared from graphics memory
  before the next starts;
- the page only gets small previews (at most 2 megapixels);
- the full-size view asks for just the part you are looking at.

The held results are let go at the node's next run with Compare closed.
All Upscale nodes together hold at most 2 GB of them; past that, the oldest
node's results go first.

## Technical details

- **Size.** The result is exactly your size times **Scale**, rounded. Results
  over 128 megapixels are refused before anything runs, with the largest scale
  that fits.
- **SeedVR2** runs ComfyUI's own SeedVR2 nodes in the chain AusBoss
  workflows use:
  - the picture is resized to its working size, at most 12 megapixels, in
    steps of 32 pixels;
  - one sampler step, euler, simple, cfg 1;
  - tiled VAE at 512 / 128;
  - the colour fix;
  - then a lanczos resize to the exact size.
- **Kandinsky SR** works at its own x1, x2 or x4. A scale between them runs
  the next one up and is resized down. A result up to 2 megapixels goes through
  in one piece. A larger one is cut into 1024-pixel tiles, as few as cover the
  picture, each sharing at least an eighth with its neighbour. One step each. It
  uses no noise, so it needs no seed.
- **Upscale models** run through ComfyUI's Upscale Image (using Model) node,
  as many passes as the size needs, then a lanczos resize to the exact size.
- **Held results** are kept as 8-bit pixels in system memory, for the latest
  run of each Upscale node only. With Compare open, both outputs come from
  these pixels, so they are 8-bit too (Save Image writes 8-bit pixels in any
  case).
- **SeedVR2 with Video on** encodes the clip with SeedVR2's video VAE,
  samples it in pieces of time sized to the free graphics memory with
  ComfyUI's Split / Merge SeedVR2 Latents (5 latent frames shared where the
  pieces are long enough, else 3, so the merge always fades), and decodes it
  whole. The VAE takes every frame it encodes onto the graphics card at once,
  so a clip whose frames would fill more than a quarter of the card's memory
  (or half of what is free on it), or whose working copies would fill half of
  the free system memory, is worked on in windows of frames that share 8
  frames and fade from one into the next. A window that runs out of graphics
  memory is tried again at half the size, down to 5 frames. Measured
  on a 4.5 s clip, 480x864 to 960x1728: about as fast as frame by frame
  (75 s against 69 s on an RTX 5090), and the change from one frame to the
  next beyond the clip's own motion dropped from 1.63 to 1.37 times that of
  a plain resize.
