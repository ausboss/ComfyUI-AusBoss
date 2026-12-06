# Video ControlNet

Makes a MiniMax H3 video copy the body moves of a clip you already have. Use
it for a person swap that has to stay on the beat, or any video that should
move like another one. It works through the H3 Fun ControlNet.

Wire it on the model, before the sampler. Give it the ControlNet (from
**Load Model Patch**, or any loader that gives a model patch), the H3 video
VAE and the clip.

## The two choices

- **Guide by** (`guide_by`): what it follows.
  - **pose**: the people's poses, drawn as stick figures. Best for person
    swaps: the new person keeps their own body and face.
  - **edges**: the outlines in the clip. It holds the shapes tighter, so the
    old person's clothes and build can show through.
  - **own**: a guide video you made elsewhere, wired into `guide_video`
    (a depth video, a scribble, anything).
  - **off**: changes nothing.
- **Strength** (`strength`): how hard it pushes. **normal** suits most clips.
  **strong** follows tighter, but the original person's look can come back.
  **light** leaves more freedom. **custom** shows the number (**Amount**,
  `custom_strength`; 1.0 is normal).

## Advanced

- **The graph** (`curve`): the strength over the video, from its first frame
  on the left to its last on the right. Drag a point; double-click adds one;
  right-click removes one. The chips start from a common shape: **fade out**
  holds the moves early and frees the end, **fade in** the other way round.
  The top of the graph is the Strength you picked.
- **Guides for** (`guide_steps`): guides only the first part of the steps,
  where the moves are decided. **40%** keeps the timing and leaves the new
  person's look free. **100%** guides every step; on a swap to a different
  build, that can bring back the original person's beard or shape.
- **Face points** (`face_points`, pose only): draws the face's points too.
  Off by default, so the new person keeps their own face.
- **Hands** (`hands`, pose only): draws the fingers.
- **Pose every** (`pose_every`, pose only): finds the pose on every Nth
  frame and moves the figure smoothly in between. **1** finds it on every
  frame. **2** takes about half the time and keeps everyday moves; for very
  fast moves such as a spin, stay at 1.
- **Pose model** (`pose_model`, pose only): the SDPose model in
  `models/checkpoints` (`sdpose_wholebody_fp16.safetensors` from
  Comfy-Org/SDPose on Hugging Face).
- **Pose for** (`pose_of`, pose only): whose moves to guide: **everyone**,
  the **left person**, the **right person** or the **biggest person**. For
  a person swap, pick the person being replaced. With other people in the
  clip, only that person's part of the picture is drawn anew; everyone and
  everything else is kept from your clip, so the new look cannot spread to
  the other people. Alone in the clip, there is nobody to keep, so the
  whole picture is drawn anew around them. The person is picked where the
  people stand furthest apart and followed through the clip. Alone, they
  can move, wave their arms or come close to the camera, and a cut to
  another shot of them is followed too. While they overlap someone, their
  place is held until the two stand apart again.

  With **everyone**, each person gets a figure and the whole picture is
  drawn anew, so in a swap the other people take on the new look too.

  Telling people apart needs the person finder
  `rt_detr_v4-x-hgnet_fp16.safetensors` in `models/diffusion_models` (from
  Comfy-Org/SDPose on Hugging Face). Without it the pose guide reads each
  frame as one person, which can join two people into one figure. Pose for
  then works only with **everyone**: picking a person stops the run with a
  message that names the file.

  A clip with nobody in it has no one to replace. With a person picked,
  **found** is then off, so the clip can stay as it is.

## The same person in every clip

A long clip is made in pieces, and a cut can change everything: the person
you replace may stand on the other side, or the next shot may show somebody
else. Left, right or biggest can then pick the wrong person. Two optional
inputs fix that:

- **person**: frames that show the person to replace, such as the start of
  your clip. Pose for picks them there, by its rule.
- **vision_model**: a vision model that tells people apart, such as
  Qwen3-VL 8B from **Load CLIP**.

With both wired, each clip finds that same person by their face, hair and
clothes, and follows them. When they are not in the clip, **found** is off.
The vision model first puts the person into a few words, such as "the man
with gray hair and a black-and-white floral shirt", and each clip looks for
the person those words name. The console shows the words.

- **who**: who goes, in words, such as "the woman in the white t-shirt".
  Wire H3 Prompt Writer's **who_goes** here. With the vision model wired,
  each clip finds the person these words name, in place of the one in
  **person**. That way the person you typed is the one followed, even when
  the start of your clip shows somebody else.
- **new_person**: for checking a still you made for a person swap. Wire the
  picture of the person who comes in. When the person you replace is gone
  from the still, **found** still turns on if the new face has a beard,
  a mustache, a hat or glasses that this picture does not. Part of the old person
  stayed behind, so make the still again. Leave it empty everywhere else.

## Outputs

- **model**: the model with the ControlNet on it, for the sampler.
- **guide**: the guide video it followed: the pose figures, the edges, or your
  own. Wire it to a preview to check that it saw the right person. A frame
  where the pose finder found no one is black, and that frame gets no guide.
- **found**: off when Pose for picks one person and they are not in this
  clip, or nobody is. Wire it to a **Switch** that uses your clip as it is
  when off: the video model never runs, so those clips also go faster.
  If the model runs anyway, it is told to keep the whole picture. With
  **new_person** wired, found is also on when the face has a beard, a hat or
  glasses that picture does not.
- **pose**: how much of the person the first frame shows and how they stand
  or sit, in a few words, such as "seen from the chest up, standing upright,
  hands out of frame". Wire it into your prompt so the new video starts in
  the clip's pose and framing, not in those of your picture. It needs a
  vision model and Pose for on one person; otherwise it is empty.
- **face**: where the face of the person it follows is, on every frame of
  your clip (everyone's face with **everyone**). Use it to make the face
  again bigger and paste it back: **Crop For Inpaint** cuts the face out,
  a second video run draws it, and **Stitch Inpaint** puts it back. It is
  empty with edges or your own guide, and when nobody is found.

## Tips

- Feed the clip at 24 fps, the frame rate H3 makes. The guide is matched to
  the new video frame by frame, so a 30 fps clip runs out of step.
- Keep the clip the same shape as the video you make. A different shape is
  cut down to fit, and arms or feet at the edges can be lost.
- Pose makes each run about 40% slower.
- The graph is a nudge, not a cut. H3 makes the whole video at once, so lowering
  the strength late in the video can change the start too. Check the whole clip
  after a change.

## Technical details

ComfyUI's own H3 Fun ControlNet does the work: the node builds its patch and
puts it on the model, as Apply MiniMax H3 Fun ControlNet does. The pose
figures come from ComfyUI's SDPose nodes and the edges from its Canny node.
The graph scales the ControlNet's push on each latent step of the video (one
step holds four frames, the first one frame), read at the middle of the
step's frames; sound is never touched. It uses Strength Curve's points and
line, so a curve drawn there means the same here. The ControlNet file is an
input, so any loader that gives a model patch works.

Finding the same person: the person finder reads every 4th frame of
**person**, and Pose for's rule picks the person there. ComfyUI's Generate
Text asks the vision model once to describe that person's crop in one short
line, their clothes and hair. Answers are read greedily, so the same frames
always get the same answer. The crop and its words are kept while the same
frames come in, so a loop reads and asks once. Each clip then finds the
person the words name, the same way as typed **who** words (below). It asks
about the frame Pose for would pick on; when the model says nobody is there,
it also asks about the first and the last frame that show anyone. A found
person is followed through the clip as usual. Found is off when every answer
says nobody. When the model draws no box, or one on nobody the person finder
found, the people found get red numbered boxes, left to right, and the model
is asked, with the crop beside the frame, which number is that person, or 0
when they are not there. A model that gives no words gets that numbered
question on every frame. An answer with no box number, or a model that takes
no pictures, leaves the pick to Pose for's rule, with a line in the console.
With **who** wired and not empty, **person** is not read. The vision model
sees the frame with nothing drawn on it and draws its own box round the
person the words name, or says nobody is there; the person found whose box
it overlaps most is the one followed. Numbers are not used here because in a
crowd a number can end up beside someone else's head, and the model then
names the wrong person. A model that draws no box, or a box on nobody the
person finder found, gets the numbered question instead: which number is the
person the words name, or 0 when nobody is.

On 127 frames from 11 clips (crowds at a party, two women in matching
outfits, a clip of 15 one-person shots, frames where the person named is not
there), the drawn box found the right person, or said nobody, on 122 of the
123 frames with a clear answer, and the right person in all 56 pieces. The
numbered question picked the wrong man in 2 party pieces. A drawn box takes
about a third of a second longer to answer than a number.

From the person's picture alone, on the same frames: the crop beside the
numbered frame got 4 of the 41 pieces that show the person wrong or missed,
and a box drawn on the frame beside the crop got 3 wrong (two dancers in
matching hoodies, two boys). Describing the crop first, then drawing the
box, got all 41 right, and said nobody in each of the 15 pieces without
them.

In tests on six clips (two people side by side, a man beside a woman in a
train, shot and reverse shot of two people, a selfie across five shots),
Qwen3-VL 8B named the right person, or answered 0 for a shot of someone
else, 30 times out of 30, also with the frames mirrored. Each question took
about a quarter of a second with the model loaded.

The new_person check: when the person you replace is not found, the face
of the person Pose for picks is cut out on their first, middle and last frame
(from the pose model's face points, about twice the face's width). The vision
model is asked four yes or no questions about each face and about the face
in the new_person picture: facial hair, a mustache, anything on the head
(a hat, a cap, a beanie or a headband), and glasses. A yes on a
frame where the picture says no turns found on. A feature the picture has is
never a fault. Each question names only its own feature. In tests, a made
still kept the replaced man's beard on the new woman's face in 1 of 4 seeds
while the person finder said he was gone. On a bench of 61 clean faces and
5 bad runs (a beard, a goatee, a thin dark line at the mouth corners), the
facial hair and mustache questions together caught every bad run and
flagged no clean face; the facial hair question alone missed the thin line
on 5 of its 6 frames. Wider questions (anything on the lip or chin, a wire
across the face) flagged clean faces. A cap is the same fault: when the
words named the replaced man's black cap, the new woman wore it, often with
his shirt. The head question caught 54 of 58 faces with a cap and said yes on
none of 15 without one. In one test the check caught the beard and the second
still came out clean, about a minute more for that piece; a clean still costs
about 4 s.

The pose words: the framing comes from the pose figure of the person on the
first frame they are followed on. The lowest part of the body inside the
picture decides (ankles: head to toe, knees, hips); above the hips it is how
far the picture reaches below the neck, measured in shoulder widths (chest
up, waist up, a close-up). The vision model then answers how that person
stands or sits, their head and where their hands are, read greedily. Asked
for a shot size as well, Qwen3-VL 8B often named the wrong one, so it is
only asked about the posture. In tests, a short H3 swap told nothing opened
in the pose of the picture (a raised hand, a hand at the chin, a full body
for a close-up) on some seeds; with these words it opened in the clip's.

The face: an oval over the followed person's face on each frame, from the
pose model's 68 face points (they start at the brows, so the oval reaches up
over the forehead), or from the nose, eyes and ears when the face points are
missing. A frame where the face was missed takes the oval between the frames
on either side, up to two seconds apart, or the nearest one up to one second
away, so the face does not blink; the ovals are averaged over five frames so
the edge does not shimmer.
