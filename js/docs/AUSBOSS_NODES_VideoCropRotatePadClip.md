# Video Crop + Rotate + Pad → Clip

**Outputs the whole clip.** One **rotate → crop → pad** transform is applied to
every frame of the trim window. The timeline selects that window and the
playhead picks the frame you adjust the transform on.

Use it to cut a border, a logo corner, or a tilt out of a video, or to grow
fill-color bands around it for a **video outpaint**: the `mask` output marks the
bands (and rotation corners), ready for Crop For Inpaint or an in-context video
model that paints black regions.

## Clip window for App mode

In an App-mode form, this node can show a **clip window** instead of its whole
editor: the video, playing only the part that gets used on a loop, over a strip
of pictures from the video with a box over that part. Click the video to pause it. Drag
the box to pick where the clip starts; drag one of its edges to make it shorter
or longer. A line under it says what you picked, such as "8.0 s used, starting at
0:03". To put it in a form, list the field `clip_window` of this node, next to
its `video` field. On the graph the node looks the same as before: the clip
window only shows inside the form.

**Min seconds** and **max seconds** (`min_seconds`, `max_seconds`) keep the clip
inside a range, for example 5 to 8 seconds for a model that is only reliable
there. The edges stop at those lengths, in the form and on the node's own
timeline, and a run keeps to them too:

- a longer pick, or the whole video, is cut to the max;
- a shorter pick grows to the min, and where the video ends first the start
  moves back instead;
- a video shorter than the min is used whole, with no error.

Set them in the **Clip length limits** fold, under Crop, pad & resize. It starts
closed; its header shows the limits (`5 – 8 s`, `from 5 s`, `up to 8 s`, or `off`).
Open it for **Shortest** and **Longest**. 0 means no limit, and both are 0 by
default, so older workflows run as before. Typing a Shortest above the Longest
moves the Longest up with it, and the other way round. An exact **Fixed frames**
count wins over them.

## Source and window

- **Inputs**: Pick an existing input video (the list plays the clip under the pointer, muted, and filters as you type), click **Load**, or drop a video file
  onto the node. The old source widgets remain compatible with saved workflows, but
  are now driven by this compact card. Choosing another video keeps the canvas
  settings - Fill, Feather, **Align**, Resize, Every nth, Frames for, Duration - and
  fits the new clip to the lit ratio button, the way **Fit** is set. Rotation, crop,
  padding, the clip's timing and the playhead start over.
- **Outputs** (`source_mode` / `local_path`): Pick a video from ComfyUI's output folder,
  such as one you just rendered. The list shows the newest first and previews the video
  under the pointer. The video is read in place, without an upload copy. In an API prompt
  it is named the way ComfyUI names a file there: `clip.mp4 [output]`. A whole path such
  as `/home/me/ComfyUI/output/clip.mp4` is not read, for queued runs and the editor's live
  preview alike.
- **Play / Pause** beside the timeline plays the clip from its start and stops at its end. Pause and Play again to carry on from where you stopped.
- **Timeline** (right under the picture): Press or drag anywhere on it to look at
  another frame; the picture shows it. Point at the bar to see where you are, the
  clip in words and the source's frame rate. Drag the **start** handle to move the
  clip (its Duration stays), and the **end** handle to change the Duration. The
  start stops where the whole Duration still fits, and a short note says so.
  **Use as start** starts the clip at the frame on the picture.
- **Start / Duration / Ends at**: the clip in three boxes. Start and Ends at are
  places in the source video; Duration is how long the clip is. Type any of them,
  or drag over a box to scrub it. The small **s | fr** switch shows them in seconds
  or frames: Start and Ends at count source frames, Duration counts the frames the
  clip sends on, at the output rate. Point at a box for the other unit and what it
  covers. Typing a Start that leaves too little video is allowed: an amber note says
  how many frames still fit and offers to shorten the clip or move the start.
- **Linked timing**: when another node feeds `start_frame`, `end_frame`,
  `frame_load_cap` or `fixed_frames`, that box is locked and its label shows a small
  **linked** button that jumps to the node. `fixed_frames` is an exact count;
  `frame_load_cap` is only a limit, so when the video ends first the note says how
  many frames you get. A count only worked out when the graph runs (a Math
  Expression, say) shows as **at run time**, and the timeline shows striped room
  after the start instead of a clip. A rate typed inside a subgraph counts as known.
- **Technical details**: `start_seconds` / `end_seconds` are derived from the frames
  (the end is exclusive, 0 means the end of the source), and the Duration is stored
  as `max_frames`. Arrow keys on a handle move one second, Shift one frame. With
  Every nth or Frames for the end steps to the frames the run keeps, and a dim tail
  marks frames the window holds but the run drops.
  In the editor, **Set IN** / **Set OUT** (or the **I** / **O** keys) put a
  trim point at the playhead, and **Whole video** resets the clip. The editor also
  has buttons for the first and last frame, steps of 1, 25, 50 and 100 frames, and
  **Play**. Arrow keys step one frame (10 with Shift), Home and End jump to the
  ends, and Space plays or pauses. **Save & close** keeps your edits; **Cancel** or
  Escape puts everything back, and asks first if anything changed.
- **Crop, pad & resize** (collapsible group under the timeline): folds the ratio
  buttons, **Fit to ratio**, **Align** and **Center**, **Fill** and **Feather**, and
  the **Resize** switch, megapixel budget and **Step** into one drawer. While closed,
  its header bar shows the fill colour swatch and a live summary of the active
  ratio, feather, alignment and resize settings. These are what a video outpaint model keys on - the LTX IC-LoRA paints
  **pure black** at sizes rounded to 32 - so a wrong value shows here before a
  render is wasted. Feather only softens the mask and the stitch; the frames always
  meet the fill with a hard edge. The line under the picture names each step that
  sets the size (`576×1024 → pad 1821×1024 → resize 1280×704`) and warns in amber
  when the Step stretches the picture by more than 1% (`Resize makes the picture 2.2% wider`); the tooltip names a Step that avoids it, and in pad mode **Pad to keep shape**
  adds a few pixels of padding so nothing stretches. While you drag, that amber
  line keeps still and comes back for the new size when you let go. The bands are drawn in the real
  fill colour with a faint hatch, so black bands show on the black stage. A fresh clip node starts
  with black and feather 0 and the editor's **Reset transform** returns to them;
  the image nodes keep their grey fill and feathered mask.
- **Whole video / To start** (bottom right of the timing card): **Whole video**
  uses the whole source, with no Duration limit. When the length is linked, the
  button reads **To start** and moves the start to the beginning instead. The
  Duration stays when you swap the video, so a workflow built for 97 frames keeps
  taking 97.
- **Every nth** (`every_nth`): Thin the batch. The `fps` output divides to match
  every_nth, so the clip keeps real-time downstream; a Duration counts the frames kept.
- **Frames for** (`frame_snap`): Keep a frame count a video model takes:
  **LTX (8n+1)** (49, 97, 121), **Wan (4n+1)** or **H3 (17n+5)** (124, 226) for MiniMax H3.
  **any** keeps every frame in the window.
  Dragging the end and typing a Duration step through those counts.
  With it on, `frame_count`, `duration`, the audio window and the stitcher all match the
  clip the sampler hands back, so wiring `frame_count` into the empty latent's length
  never leaves the stitch with more source frames than generated ones.
- **frame_index / frame_time**: The playhead. It is a preview position, not a trim
  point: scrubbing it never invalidates the queued clip, and it is still saved with the
  workflow.

Crop squares, padding diamonds, the orange corners and the rotation handle also
work directly on the node preview. A corner makes the canvas bigger or smaller in
its own shape, for example to zoom out evenly before a video outpaint; hold **Alt**
(Option on a Mac) to change all four sides at once. **Center**, next to Fill and
Feather, centers the crop on the source and balances any padding on the selected axis.
The generated mask follows the crop and padding. The graph still owns wheel zoom and middle-button
pan. Tap a ratio
to pad the clip to it (or crop it, with **Fit** on crop); tap the lit ratio again to
go back to the whole frame. A lit ratio is the shape the canvas has now: drag a
handle to another shape and it goes dark and the row says **Custom**, and a new
clip is then no longer padded to it. A clip that already has the lit shape (within
about 1%) gets nothing added, and the size line says so ("already 9:16: pick another
ratio or turn it"); otherwise it names the lit ratio where it acted (`pad to 16:9
1821×1024`). The padlock keeps the shape while
you drag, with new bands split evenly, and the row says **Held**; Reset and tapping
the lit ratio turn it off, and it does nothing on the untouched clip. **Fit** is
ready to set before picking a ratio. The orientation button turns the shape on its side
(16:9 to 9:16), and dragging the picture itself moves it inside its padding: the
cursor and small arrows show which ways it can go.
**Reset crop** restores the full crop without changing rotation, padding or trim;
with the padlock on it also takes away the bands the lock added.
**Reset** on the node clears rotation, crop and padding and turns the padlock off;
fill, feather, **Align** and the timeline stay.
**Reset transform** in the editor resets rotation, crop, padding, fill, feather and
**Align**; it keeps the source, current frame, trim, Duration, resize and stitch
settings. **Align** makes the width and height divide evenly by the number
you pick: padding grows by a few pixels, and a side with no padding is trimmed by
a few instead. Some models need sizes divisible by 8, 16 or 32; 1 turns it off.

The **Load** button and file drop use a streaming route into ComfyUI's input folder,
so the buffered image-upload size limit does not prevent long-video uploads.

The editor's sidebar uses the node's own ratio row, padlock and **Fit** switch, and
the rotation is a number box (Shift for 0.1°). A ratio replaces the old crop and
padding, keeping rotation and resize settings.
Pixel rounding can differ by one pixel between opposite bands. **Align** and
the resize **Step** can slightly change the final aspect ratio.

## Transform and outputs

Rotation, crop, padding, feathering, fill, **Align**, and the editor's handles
match the image node. **Resize output** in the editor scales the finished frames to a
megapixel budget with a resolution step (32 keeps LTX and Wan sizes), the same trio as
the core Scale Image to Total Pixels node. The frames are resized by themselves and the
fill is put around them afterwards, so the edge between the clip and its bands stays
one clean line.

Outputs: `frames` (BHWC), `mask` (BHW, one per frame), `audio` for the same window
(silent when the source has none), `frame_count`, `fps`, `width`, `height`, `duration`,
a `stitcher`, and `original`: the same selected source frames before the spatial
transform and resize. Existing output socket positions are preserved.

## Inpaint & Stitch

The `stitcher` output goes straight into **Stitch Inpaint 🆎**: after a video model has
painted the padded bands (or rotation corners), Stitch puts the source frames back
bit-for-bit and takes the generation only inside the generated area, so no separate
Crop For Inpaint node is needed. The editor's right sidebar holds the settings:

- **Blend** (`stitch_blend`): the ramp, in output pixels, where generated pixels fade
  over the source. It is separate from the padding **Feather**, which shapes the mask
  output - a black-band outpaint does well with feather 0 and a blend of a few dozen
  pixels.
- **Show blend** tints the stage with the paste mask itself: the generated area (padding, rotation corners), the transform feather, then grow and blend applied in output pixels through any resize - the backend's mask math run at preview resolution.
- **Advanced → Grow paste** (`stitch_grow`) moves the paste boundary first: a few
  positive pixels let the generation repaint the source edge when a seam still shows.

The stitcher is built from the final resized frames, so it lines up with what the
sampler returns at this node's `width` × `height`.
Frames are transformed a few at a time so long clips do not double in memory, and the
queue's progress bar and cancel work throughout.

The node performs no remote network requests and does not rewrite the source video.


## Connected timing inputs

Optional timing inputs:

| Input | Meaning |
| --- | --- |
| `force_rate` | Sample at this fps before Every nth. 0 keeps the source rate. Drops or repeats frames to keep playback speed. Accepts FLOAT or INT. |
| `start_frame` | Zero-based source start frame. Overrides timeline IN. |
| `end_frame` | Exclusive source end frame. 0 means the end of the source. Overrides timeline OUT. |
| `fixed_frames` | Exact output frames from IN; the source must be long enough. Connected, it sets the length: Duration, Ends at and Frames for step aside. |
| `frame_load_cap` | Maximum frames after rate conversion and Every nth, before Frames for. 0 means unlimited. Connected, it sets the length in place of Duration. When the count is known, dragging the start stops at the last start that fits the kept frames. |
| `last_seconds` | Load only this many seconds from the end of the clip, or of the part before OUT. 0 loads all of it. Use it to carry on from a clip: a long clip then costs no more memory than a short one. |
| `min_seconds` / `max_seconds` | The shortest and longest the clip may be, in seconds; 0 is no limit. Applied after the window is worked out, so the start, Duration and the other inputs set the clip and these keep its length in range (see Clip window for App mode). |

Frame bounds use the source's frame-rate grid, independent of `force_rate`.
The footer labels **Source fps** separately from **Output fps**. A direct
numeric rate connection (including a reroute) can be shown before running;
calculated rates are labeled as determined at run time. `force_rate` is the
requested sampling rate before Every nth: 24 with Every nth 2 outputs 12 fps.
Connect the node's `fps` output to `CreateVideo.fps` or `Save Video.fps` so
the next node uses the actual rate rather than changing playback speed.
For example, start 24 and end 72 select two seconds from a 24 fps source.
A 12 fps forced rate returns 24 frames; a cap of 10 then keeps only the first
10 of those. Audio and duration follow the returned batch.

A connected start or end locks that handle and its box on both
the node and fullscreen editor. Hover to see why. Disconnect to restore
local control. While timing inputs are connected, the preview shows the local
trim as a reference and avoids claiming an output count before the linked
values are evaluated at run time.

**A connected length input takes over the length.** Connect a count to
`fixed_frames` (exact) or `frame_load_cap` (at most) and the end handle goes
away, Duration and Ends at lock, and only Start is left to set: the clip starts
there and the input decides where it ends. Literal Integer/Float nodes (including
AusBoss cards and reroutes) show the resulting frames on the rail before
running; calculated counts show "at run time". An older workflow that saved a
Fixed frames number without a connection reads as a Duration; the first change
here turns it into one.
