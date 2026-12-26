# Follow Crop

Cuts a square out of a video that stays on one thing, such as a face, so a
model can redraw it large. A face that is small in your video fills the
crop, which is where image and video models draw faces best. Follow Paste
puts the redrawn square back.

Use it when you want to change or sharpen one part of a video and leave
the rest exactly as it is.

## How to wire it

1. **images**: your video's frames.
2. **mask**: the thing to follow, marked in every frame. A video tracker
   or Mask by Name makes one from a word such as "face". One mask alone is
   used for the whole video, for something that does not move.
3. Send **crop** (or **hidden**) to your model and redraw it.
4. Wire the redrawn frames and **follow** into Follow Paste.

## Controls

- **Crop size** (`size`): the crop's width and height in pixels. Pick what
  your model draws well. 768 suits MiniMax H3.
- **Room** (`room`): how much bigger the square is than the thing it
  follows. 2.2 shows a face with hair and neck around it. Lower is a
  tighter crop.
- **Outline** (`outline`): how far past the mask the redraw reaches, in
  percent of the mask's size. 30 takes in the edge around a face: jaw,
  chin and cheeks. 0 keeps to the mask.

## Outputs

- **crop**: the square, one frame per video frame.
- **hidden**: the same crop with the marked area blurred away. Give this
  to a model as its reference when it must not see what was there; a face
  swap that can see the old face tends to keep it.
- **redraw_mask**: the area to redraw in each crop frame.
- **keep_mask**: one mask for the whole crop, white where no frame redraws
  anything.
- **follow**: where the square was in every frame, for Follow Paste.
- **report**: how many frames the mask was found in, and which frames were
  left alone.
- **found**: on when the mask was found in at least one frame. When the
  mask is empty in every frame there is nothing to redraw: found is off,
  and Follow Paste gives your video back as it is. Wire found to a Switch
  to skip the redraw then, for example on a piece of a long clip where the
  face never shows.

## More to redraw: hair around a face

Wire a second mask into **also_redraw** when more than the followed thing
should change, such as the hair around a face. The square still follows the
first mask alone, so long hair does not make it huge; the extra area is
hidden, redrawn and pasted back with the rest. Hair that hangs past the
square stays the clip's.

## Keep the movement: lips and eyes

A hidden face has no mouth or eyes, so the model makes up how they move:
someone eating in your clip may just stare in the result. Wire a mask of
the lips and eyes into **show_shapes** (Mask by Name 🆎 with
"the lips, the eyes, the eyebrows" and **all of them**). They are drawn as
plain white shapes on the hidden output, so the model sees when the mouth
opens and where the eyes are, and nothing else of the old face. The crop
output and the redraw area do not change.

## Fast camera moves

A tracker that loses a face in a fast camera move often never finds it
again. Run the tracker a second time on the video played backwards and
wire that mask, still in backwards order, into **mask_backwards**. The node
joins the two and fills holes of up to three frames.

When a second search is wired, a piece of the mask is ignored when it is
under a third of the size the mask usually has in the two seconds around
it: that is a wrong hit in a blurred frame. Something that slowly gets
smaller, such as a person walking away, is kept. Without a second search
your mask is used exactly as it is.

## What it does not do

- Frames where the mask is empty are left alone: the crop still has a
  frame for them, and Follow Paste returns your clip's own frame.
- It follows one mask. With two people marked, the square covers both.

## Technical details

- The square is placed at fractions of a pixel, so a small face does not
  wobble by whole pixels from frame to frame.
- Its size is the largest of the 20 frames before and after, smoothed over
  time, so a hand passing over a face does not shrink it. It is never
  smaller than a sixth of **Crop size**: a tiny face gets more room
  instead of more enlargement.
- The centre is steadied as much as it can be while the mask stays well
  inside the square.
- Specks under 2% of the biggest marked area are ignored.
- When the square is shrunk to fit the crop, the mask is widened a little
  first so thin parts (a finger, a strand of hair) are not lost.
- Near an edge of the picture the square is pushed back inside. A square
  bigger than the picture is filled past the edge with the edge's own
  colour, never a mirror of the picture: a model that saw that second copy
  of a face drew the old person again. Follow Paste never pastes those
  pixels.
