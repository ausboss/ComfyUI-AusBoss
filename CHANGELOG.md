# Changelog

All notable changes to ComfyUI-AusBoss are documented here.

## Unreleased

- **Color Match 🆎 can leave the changed part of a picture out of its
  measurement.** Wire the edit's mask into the new `exclude_mask`: the new
  part no longer throws the colors off, and it still gets the correction.
  Works with every method (issue #531).
- **Color Match 🆎 has a new method, local, for edits whose tint is not the
  same everywhere.** It follows a shift that is stronger on one side of the
  picture, which one correction for the whole picture cannot fix.
- **A new Color Match 🆎 picks its own method.** **auto** uses local when the
  reference is your picture from before the edit and lab for any other
  picture, and the node says which one it used. Saved workflows keep the
  method they were saved with.
- **Color Match 🆎's kept method no longer recolors new content when you wire
  the edit's mask into `mask`.** It measured only the part that had changed.
  It now measures the whole picture, unless just the masked part was pasted
  in. The help page gave the wrong advice here and is corrected.
- **Color Match 🆎's rgb method no longer paints speckles on a plain
  picture.** Rounding noise was stretched to the reference's contrast.
- **Crop For Inpaint 🆎 shows you what the model gets, and you can drag it.**
  Your picture is at the top of the node: green gets repainted, blue is the
  context the model sees around it. Drag an edge to move that side, a corner
  for two sides, or Alt and a corner for all four. Or pick tight, normal or
  wide.
- **Crop For Inpaint 🆎 has its everyday settings on show and the rest under
  More.** More is sorted into groups and has a button that puts every setting
  back. Saved workflows look and run as they did. Turn on the small Preview
  switch on the node to get the picture.
- **Save Image 🆎 and Save Video 🆎 can keep your file's own name, without its
  ending in the middle.** Type `%Load Image.image%-upscaled` in Filename, with
  the title of the node that loads your picture, and `cat.png` is saved as
  `cat-upscaled`. It used to be `cat.png-upscaled`.
- **The Load button on the Crop + Rotate + Pad nodes 🆎 is easier to spot.**
  It is now solid teal, like the picked Inputs or Outputs tab above it.
- **H3 Prompt Writer 🆎 no longer tells H3 to keep a picture's colours.** The
  prompt always said so, even for a picture that only shows a person, so a
  dark photo worked against a line like "on a sunny beach". Now the light
  comes from your line. A **style** picture still sets the look.
- **LoRA Loader 🆎's templates list scrolls and has a search box.** A long
  list ran off the bottom of the window, so most of it could not be reached,
  and the only box to type in was the one that names a new template.
- **ComfyUI's own Curve Editor now works with LoRA Loader 🆎 and Krea 2
  Encode 🆎.** Wire it in wherever a Strength Curve goes. The Curve Editor
  draws in Nodes 2.0 only, so Strength Curve stays for the classic view.
- **Each LoRA in LoRA Loader 🆎 can have its own strength curve, drawn on its
  row.** Click the small line beside the strength, pick a fade or drag the
  points. No extra nodes. You can also drop a curve's wire on a row. The
  loader's `curve` input still sets one curve for several rows, and saved
  workflows run as before.
- **Load Image 🆎 can flip the picture.** Flip mirrors it left to right,
  upside down or both, before any crop, and the mask flips with it.
- **LoRA Loader 🆎 keeps a wire dropped on a row when a curve is wired in
  too.** Reopening such a workflow lost the row's number wire, so the row ran
  at its own strength.
- **ComfyUI now checks the nodes wired to a LoRA row before a run.** A
  mistake in one stops the run at once with its name, not halfway through.
- **LaMa Inpaint 🆎 is retired.** The node search no longer lists it.
  Workflows that already use it keep running. "Replace with AusBoss nodes" no
  longer swaps other LaMa nodes for it.
- **Video Crop + Rotate + Pad → Clip needs about half the memory when it
  makes a clip smaller.** 300 frames of 1080p took 22 GB on the way and now
  take about 10 GB. The frames are the same.
- **Save Video no longer writes one clip over another when a loop saves in
  pieces.** While a clip was still being put together, a second save could
  take its file name and be overwritten by it. Two Save Video nodes in one
  loop with the same prefix also mixed their frames; each now makes its own
  clip. With Cache iterations on, running the loop again no longer saves only
  the last pieces.
- **Save Video keeps a typed 23.976 or 29.97.** The box rounded it to 24 or
  30, and anything under half a frame a second to 0. The arrows still go up
  and down by 1.
- **Save Image keeps your old file when a save fails.** With Counter off, a
  WebP wider or taller than 16,383 pixels emptied the file it was meant to
  replace.
- **Save Image's Civitai choice finds the prompt in workflows with switches.**
  A prompt that passed through an If/Else Switch was left out of the picture,
  and after an upscale the settings were the upscaler's. Both are now the ones
  that made the picture. Pictures saved before keep what they have.
- **"Save this one" no longer overwrites the picture you saved before it.**
  With Auto save and Counter off, every picture of a batch was saved under the
  same name. Each now keeps its own number.
- **A preview cap no longer cuts the whole job short.** With Min or Max
  seconds on, a number wired into frame_load_cap on Video Crop + Rotate +
  Pad → Clip also shortened what Video Pieces and linked loaders got.
- **Start and end frames are right for MKV and WebM videos.** They came out
  one frame late, and picking a single frame could find nothing.
- **LoRA Loader's list stays inside its node in Nodes 2.0.** On the newest
  ComfyUI the bottom of the list hung out under the node.
- **A pasted Workflow Switches card never touches a node it did not come
  with.** If a node it switched had been deleted, the paste could switch
  another node that had the same number.

## 2.37.2 - 2026-12-27

- **Workflow Bookmark 🆎 goes back to exactly where you were.** Pressing a
  bookmark's key again and again could move the view a little down and up
  instead of going back, and quick presses lost the place you came from. Each
  second press now returns to that view, however fast you press.
- **Cast Canvas finds people with SAM 3.1 only.** The YOLO choice is gone,
  because the package it used runs any code hidden in the model file it
  opens. Workflows saved with YOLO still run, with SAM 3.1. Without the
  SAM 3.1 file the node uses your boxes.

## 2.37.1 - 2026-12-26

- **LaMa Inpaint 🆎 reads its model file as plain numbers.** Nothing else in
  the file is opened, so nothing in it can run. The same two files work and
  the pictures are the same.

## 2.37.0 - 2026-12-25

- **Save Video keeps every clip when it gets a list.** Clips made in one run
  from a list, such as Text Lines or Image Folder, were written over each
  other into one broken file. Each now gets its own number.
- **Follow Crop 🆎 no longer stops the run when the mask is empty in every
  frame.** It now gives the video back as it is, with a new found output
  that is off, so a Switch can skip the redraw. A face pass run on every
  piece of a long clip used to fail the whole run on the first piece where
  no face showed (a back view, or a cartoon face the face finder missed).
- **H3 Prompt Writer 🆎: a swap with new sound no longer repeats your line.**
  When the video has someone talking, a swap lines each typed line up with
  where the video talks, and stops with a plain message when the video has
  more spoken parts than you typed lines. Before, one typed line in a clip
  with three sentences was repeated by H3 across all three, and the prompt
  also said that no other words are spoken.
- **H3 Prompt Writer 🆎 reads a time anywhere in your text.** A scene typed
  as one paragraph, such as `0s: @2 says "I love the Smiths." 2s: @1 says
  "Sorry?"`, now gets each line at its own second, said by the right
  person. Before, only a time at the start of a line counted, so every line
  after the first reached H3 as plain text and was never spoken, and a
  sentence typed before `0s:` was also given that time. Numbers that are
  not times, like "the 2s cooldown" or "a 1990s car", and anything in
  quotes stay as typed.
- **H3 Prompt Writer: "The background is a beach." is about the place again.**
  In a swap it was read as the person to replace. It now goes into the
  prompt as you typed it.
- **Mask by Touch says what is lit when Invert is on.** The line under the
  picture still named your pick, as if she were the part being changed. It
  now says "everything else".
- **Mask by Touch keeps a name you type twice only once.** It used to add a
  second chip that did nothing.
- **Seed: Use last run no longer stays grey after a run.** It could miss the
  seed when the run finished very quickly, or when the picture came from an
  earlier run with the same seed.
- **Workflow Note shows the numbers of numbered steps, and the dots of
  lists.** They were hidden on the canvas.
- **Upscale with Kandinsky is faster on small pictures and clips.** A result up
  to 2 megapixels goes through in one piece instead of overlapping tiles. A
  5 second 832 x 480 clip at 2x took 67 seconds instead of 78 on an RTX 5090.
- **The Kandinsky progress bar moves.** It stayed at 0% until the whole clip was
  done.
- **Cast Canvas · MOSS-Image can make comic pages and collages.** Under
  **Canvas**, pick Single, Multi panel or Collage. Before, the node always told
  the model it was a single picture. You can also set the medium (such as
  poster) and the main colors, and give a box its own tags and colors from its
  **⋯** menu. A canvas that uses none of these sends the same prompt as before.

## 2.36.1 - 2026-12-25

- **Upscale with Kandinsky works again on ComfyUI 0.50.** Since that update
  every picture and video came out black.
- **Upscale runs ComfyUI's own Kandinsky file.** That is
  `Kandinsky-ImageSR-2.0-INT8-ConvRot.safetensors`, the one ComfyUI's template
  downloads. It is half the size and looks the same. A workflow saved with
  the full file runs with this one too, and the other way round. The list used to
  show it, then the run stopped with an error. Kandinsky ImageSR 2.0 Flash is
  no longer listed, since Upscale can't run it.
- **Workflow Switches keep working when you copy them into another workflow.**
  Since a recent ComfyUI update a pasted switch still pointed at the old node
  numbers, so it went grey, or changed an unrelated node that had the number.
  It now follows its own nodes, also inside a pasted subgraph box. A card
  copied without its nodes finds the matching node in the new workflow, or
  lets go. Callout links follow too, and pasted Workflow Bookmarks get a free
  key again.
- **Mask by Touch names what you typed under the picture.** After typing a
  name such as "woman", the line there said "the thing under your paint",
  though nothing was painted. It now says "every woman", like the chip below
  it, or "5 × bird" when it found five.

## 2.36.0 - 2026-12-23

- **Color Match handles long clips without filling your memory.** It worked on
  the whole clip at once: `lab` on 749 frames of 848 x 480 needed about 27 GB
  on top of the clip and could freeze a 32 GB computer. It now works on 8
  frames at a time, for every method. The result is the same, except on black
  and white footage: `lab` used to put coloured specks on it and no longer
  does.
- **Stitch Inpaint can paste the whole edit when you masked nothing.** It used
  to throw the edit away and give your picture back. A new node has **Empty
  mask** on **paste all**; **keep** is the old behaviour, and saved
  workflows and API prompts keep it.
- **Stitch Inpaint handles long clips without filling your memory.** With the
  classic seam it now works on 8 frames at a time. The result is the same.
- **Save Image can make much smaller files.** Two new formats, a smaller WebP
  and AVIF, come with a **Quality** setting. Both keep transparency and the
  workflow. AVIF needs Pillow 11.3 or newer.
- **Load Video can load any video at the frame rate you set.** Type a number
  in **Frame rate**, such as 24, and the clip comes out at that rate and
  still plays at real speed. Empty keeps the file's own rate. **Replace with
  AusBoss nodes** now carries this setting over too.
- **A wired frame rate on Video Crop + Rotate + Pad gives the frames the panel
  shows.** The clip could start one frame early, the arrow keys on the end
  handle could jump the wrong way, and a file with uneven frame times lost the
  end of its last frame.
- **Moving the start of a whole video keeps the end open.** It used to turn the
  length into a fixed number of frames, so the start could stick near zero.
- **Clicking a trim handle no longer changes the clip.** Only a drag does.
- **Fix edge halo treats every frame of a clip on its own.** One frame with a
  soft edge used to change how the others were fixed.
- **Replace with AusBoss nodes keeps the exact start of a video.** The skipped
  frames were rounded to hundredths of a second, which could skip one more.
- **The nodes can be translated into more languages.** The words on the node
  faces were wired to Chinese only. A new language is now two files of words
  and one line; `docs/adding_a_language.md` shows how.

## 2.35.0 - 2026-12-23

- **Cast Canvas runs on the newest ComfyUI again.** On ComfyUI's development
  version it stopped with "'Qwen2Tokenizer' object has no attribute
  'convert_ids_to_tokens'". Both versions of the node are fixed.
- **LaMa Inpaint works on PyTorch 2.16.** That version dropped the function the
  node opened its model with. The same model file still works, and the results
  are the same.
- **Text Lines and Cast Prompt Sets refuse a file name that is not on their
  list before looking for it.** A made-up network address no longer makes the
  server reach out to it.
- **Cast Canvas sends its body outlines only to the browser that queued the
  run.** Every open browser on the same ComfyUI used to get them.
- **Image Crop + Rotate + Pad gives your picture from before the MaskEditor
  paint.** The new `unpainted` output is the clean picture, turned, cropped,
  padded and resized like `image`, so it can sit beside the edited result.
- **A new Crop For Inpaint sends the model a 1 MP picture.** A small mask,
  such as lips, was sent at its own few pixels and often came back with jagged
  edges. **Target** now starts at 1 instead of 0. Saved workflows and API
  prompts keep the size they had.
- **Crop For Inpaint says when the model got a very small picture.** With
  Target at 0, the card shows the size after a run and points at **Target**.
- **Mask by Name can zoom in for small things.** Turn on **More → Zoom in** for
  lips and the like: it finds the thing, then looks again up close, and the
  outline comes back smoother and closer to the real edge. Off by default.
- **Mask by Name shows the word it searched for when Find is wired.** The box
  kept showing the word typed before the wire went in.
- **A wired row on a card is readable.** It was dimmed twice, so its value was
  almost gone.
- **Mask by Name's help says how to get both lips.** Type "upper lip, lower
  lip": "lips" alone often finds only one.
- **Krea 2 can follow a pose.** Krea 2 Encode has a new **Reference size**: pick
  `full` for a pose skeleton, so the result lines up with it. `small` is the
  default and works as before.
- **Krea 2 Outpaint Model Patch works without a stitcher.** Leave it unwired and
  the reference covers the whole canvas, which is what a pose LoRA needs.

## 2.34.0 - 2026-12-21

- **New node: Cast Canvas, for pictures with several characters, each from
  its own LoRA.** Draw a box for each person on the node, write who they are,
  and pick their LoRA. Each LoRA only changes its own person, and a few steps
  in the node finds each body and follows its shape. Two versions: one for
  MOSS-Image and one for Krea 2. Boxes can also hold an object or written
  text, and LoRAs for the whole picture can stay outside the boxes.
- **New node: Cast Prompt Sets, to write many Cast Canvas pictures in one
  text.** A `---` line moves to the next box, a `===` line to the next
  picture, and one run makes them all.
- **Save Image can keep only each picture's own prompt.** Wire the `number`
  output of Text Lines or Cast Prompt Sets to the new `prompt_number` input,
  and a picture dragged back into ComfyUI brings back its own prompt, not the
  whole list.
- **Text Lines can split at `---` lines.** The new **--- line** choice keeps
  a prompt with empty lines in it together.
- **Text Lines can read its lines from a text file.** Put a `.txt` file in
  ComfyUI's `input` folder and pick it in the new **File** choice; it is
  read again whenever it changes.
- **Mask by Name is about three times faster on a clip.** A clip is
  searched without SAM 3's edge passes, which read the area around every
  match again in every frame. On a 4.5 s clip the lips, eyes and eyebrows
  took 16 s instead of 53 s, and the masks came out the same. One picture
  still gets the passes.
- **H3 Prompt Writer's picture description no longer copies the photo's
  pose.** When the small picture model describes the new person, what the
  photo caught in the moment (hands on the cheeks, a smile, parted lips,
  where the eyes look) is left out, so the new person does not copy it.
  With **swap the face**, the description also leaves out the hair, so
  the clip keeps its own. A description no longer ends on a loose word
  such as "wearing".
- **A switch row now updates a node's preview switch.** When a Workflow
  Switches row turns a node's preview on or off, the switch on that node
  follows it and shows the picture.
- **H3 Prompt Writer can swap the face and the hair.** The new video job
  **swap the face and hair** also brings the hair from your picture: its
  colour, length and style. **swap the face** still keeps the clip's hair.
  Mask the hair as well as the face, or the old hair stays.
- **Follow Crop 🆎 no longer shows a model a second copy of the face.**
  On a close-up the square reached past the picture's edge and was filled
  with a mirror of the clip, so a face swap saw the old face again there
  and drew the old person. The square is now pushed back inside the
  picture where it fits, and filled with the edge's own colour where it
  does not.
- **Follow Crop 🆎 hides a big face as well as a small one.** The blur
  that hides the old face now grows with the face, so a close-up no longer
  stays recognisable through it.
- **Follow Crop 🆎 can show a model how the mouth and eyes move.** The new
  **show_shapes** input takes a mask of the lips and eyes and draws them
  as plain white shapes on the hidden output. A face swap then follows the
  clip's eating, talking and blinking, and still sees nothing else of the
  old face.
- **Follow Crop 🆎 can redraw more than it follows.** The new
  **also_redraw** input takes a second mask, such as the hair around a
  face. The square keeps following the first mask, so long hair does not
  blow it up.
- **New node: Workflow Bookmark 🆎.** Mark spots in a workflow and jump to them
  with a shortcut key, without leaving the open workflow tab. Click the key
  badge to record a key (top row, number pad or combo), pick **Here** for a
  zoom level clear of the top bar and sidebar or **Group** to fit the whole
  group on screen, and press the same key again to bounce back to your previous
  view. Bookmarks also appear sorted by key in the top bar and on the
  right-click menu, work in both Classic and Nodes 2.0, and stay inside the
  active tab across multiple open workflows.
- **Workflow Note 🆎 holds a whole user manual.** The how-to text now takes
  up to 200,000 characters instead of 20,000. Saving a longer text used to
  cut off everything past the limit without a word; the editor now says how
  far over it is and keeps your text.
- **Video Crop + Rotate + Pad (Clip) 🆎: Frames for has an H3 (17n+5)
  choice.** MiniMax H3 only makes clips of 124, 141 ... 226 frames, so a clip
  of any other length came back with its last frames untouched; in a face
  swap those frames kept the old face. With H3 picked, the clip is trimmed
  to the length H3 makes (at most 0.7 s off the end), along with its sound.

## 2.33.1 - 2026-12-16

- **The pack's tests no longer need pymatting.** One Stitch Inpaint test
  still loaded it after 2.33.0 moved the edge fix onto the pack's own code,
  so the test run failed on installs without it. The nodes are unchanged.

## 2.33.0 - 2026-12-15

- **Stitch Inpaint's Seamless edges and Fix edge halo need nothing extra to
  install.** Both used to need a package many ComfyUI installs do not have
  (OpenCV, pymatting), and without it they quietly pasted as if the switch
  were off. They now run on the pack's own code, give about the same result
  as before, and take about 0.1 s a frame.
- **New nodes: Follow Crop 🆎 and Follow Paste 🆎.** Follow Crop cuts a square
  out of a video that stays on whatever your mask marks, such as a face, so
  a model can redraw it large. Follow Paste puts the redrawn square back,
  only where the mask was, in your clip's colours.
- **H3 Prompt Writer can swap just the face.** The new video job
  **swap the face** is for a video cut down to one face. Every picture
  shows the new person, and the video keeps its expressions, mouth
  movement, hair and clothes.
- **LoRA Loader 🆎 colours the model and CLIP strengths.** With separate
  model and CLIP strengths, the model box is purple with an M and the CLIP
  box yellow with a C, the colours of their wires. With no CLIP plugged in,
  the CLIP box is hidden, since that number is not used.
- **A red × clears the picked picture or video.** Image Crop + Rotate + Pad,
  the two video crop nodes and Load Image + Pad have a small × next to the
  file name that un-picks it.
- **Save Video shows where it saves.** Before a run it shows the path the
  file will get; after a run, the name of the file it saved.
- **The video Timing card shows its boxes before a video is chosen.** They
  are empty and greyed out until there is a clip to time.
- **"Replace with AusBoss nodes" shows only when it can swap something.**
  The right-click entry stays out of the menu on a workflow with nothing to
  replace.
- **The Upscale Compare example now starts on Kandinsky SR.** In a round of
  real photos it gave the most detail; SeedVR2 came close and is faster, and
  4x-UltraSharpV2 was the softest. Both stay ticked under **Compare**, and
  the note now lists Kandinsky SR and `ae.safetensors` as the files to get.
- **H3 Prompt Writer 🆎 no longer leaves typed sentences out of a swap.** With
  **swap the person**, a sentence that only goes on describing the new person
  ("Her skin is smooth, even and youthful.") now joins their look, and any
  other sentence the writer could not place ("Her hair and hands stay as they
  are.") is written into the prompt as typed. In a sentence it did read,
  only the words left over go on, so the swap is never said twice. Before,
  both were dropped and only the not-used list on the node showed it. Words
  that truly cannot be used are still listed, and the list now matches the
  prompt. "Replace the woman's face with the face of @1" now reads as the
  woman going.
- **H3 Prompt Writer: a camera line can name a picture.** "camera: slow push
  in on @2" now counts as naming Picture 2, so it no longer stops the run
  with "no line names @2", and H3 gets the picture's label in place of a bare
  @2. When an @ number is stuck to a word, like "@2s bag" or "@2woman", the
  error now says to put a space after it.
- **Image Compare 🆎: a new Diff mode shows only what changed.** B turns dim
  gray and every spot that differs from A lights up in teal, brighter the
  more it changed. The caption says how much of the picture changed. In the
  erase view, a **Diff** switch lights up what still differs, so you can see
  where to paint; the glow is on screen only and never saved or copied.
- **Stitch Inpaint 🆎: a new Seamless option hides a leftover seam.** When
  the new area comes back a little lighter, darker or a different colour,
  its colours bend to meet your picture at the edge and its detail stays.
  It is off by default, so existing workflows paste as before, and it works
  with the classic seam only. It needs OpenCV; without it the paste is
  unchanged and the console says so once.
- **Mask by Touch 🆎: two new outputs, `masks` and `bboxes`.** `masks` is one
  mask per thing you picked, in the order of the chips under the picture, so
  each thing can go to its own node. `bboxes` is the box round each of those
  masks, in ComfyUI's own box type. Both are added after `names`; saved
  workflows keep working.
- **Mask by Touch 🆎: it finds every thing in one pass.** The first look lights
  up what is in the picture in under a second on a graphics card, instead
  of working through a long list of words and spots. Things found this way
  have no name and are picked as "thing"; type a name under the picture to
  pick by name. On the processor alone it looks only for the bigger things.
- **Mask by Touch 🆎: a click in Pick fills a hole in a pick, or a notch in its
  outline no wider than the brush.** Paint in anything else with Paint.
  Undo takes a fill back out. The mouse wheel over the node zooms the graph,
  as over any other node.
- **Mask by Touch 🆎: a thing comes without pinholes.** Small holes SAM 3
  leaves in a solid thing are closed, so one click on a house gives the
  whole house. The look also copes better when the card runs short of
  memory.
- **Mask Refine 🆎: four new rows under More: Clear specks, Close gaps, Grow in
  time and Smooth in time.** Clear specks drops loose dots, Close gaps joins
  parts that nearly touch, and the two time rows steady a mask over a video.
  All four are off at 0, so a workflow saved before them runs as it did.
- **New node: H3 Upscale Latent 🆎 makes a MiniMax H3 clip larger for a second
  pass.** The second pass adds detail at the bigger size. Wire in the clip's
  sound and the second pass keeps it as it is. It uses the MiniMax H3 latent
  upscaler file. The ? page says where to get it.
- **Save Video 🆎 can save a long clip one piece at a time.** A long clip at
  a large size does not fit in memory whole. When a loop makes it in pieces,
  wire Start Loop's is_first and is_last to the new **first_piece** and
  **last_piece** inputs. Each piece is written as it arrives, the sound is
  added at the end, and you get one file. With the two inputs left unwired
  the node saves as before.
- **Upscale 🆎: Kandinsky SR covers a picture with fewer tiles.** A
  3456 x 1920 frame takes 8 tiles where it took 15, about half the time. A
  clip's frames are also held in memory once instead of twice.
- **Mask by Touch shows what you picked in every browser.** Browsers that
  block pages from reading pictures (Brave and other privacy browsers) left
  its face saying "nothing picked" with nothing lit up, although the run
  made the right mask. It now reads the masks from the files themselves.
- **Run Timer 🆎: the time shows in Nodes 2.0 with node badges turned
  off.** With the node source badge set to None, the timer was an empty
  black box.
- **Load Image + Pad: see-through parts of a loaded PNG take the fill
  colour instead of black.** The mask marks them too, and the edge, mirror
  and pillarbox fills are no longer built from black. A part counts as
  see-through when it is less than 90% solid. Pictures without such parts
  come out exactly as before.
- **Load Audio only reads the file you picked.** A file with an audio name
  that was really a playlist could make the decoder open other files. It
  now reads that one file and nothing else.
- **Fewer crashes on unusual inputs.** Empty batches, grey pictures, a
  1x1 video, very short songs in the H3 beat finder, a picture and mask
  batch of different lengths in Image Resize, and odd numbers sent to the
  pack's media routes now give a result or a plain message instead of an
  error.
- **A restored link checks the output it comes from as well as the input
  it goes to.**
- **Upscale 🆎 runs SeedVR2 files made for another SeedVR2 node pack.**
  Files such as `seedvr2_ema_7b_fp16.safetensors` stopped with "no match"
  and "unsupported diffusion model". They hold the same model as ComfyUI's
  own SeedVR2 files, less two small prompt pieces, and those pieces are the
  same in every SeedVR2 file. Upscale now takes them from a ComfyUI SeedVR2
  file in `models/diffusion_models`. With none there, the error says which
  file to get.

## 2.32.1 - 2026-12-11

- **LoRA Loader 🆎: clicking a folder's name in the + LoRA list opens it
  instead of adding every LoRA in it.** A click on the name used to add the
  whole folder, so a click meant for the small arrow could put dozens of
  rows in the stack. Now the name opens or folds the folder, like its
  arrow, and **Add all** on the folder's row is a button that adds its
  LoRAs. The message after a folder is added says that Ctrl+Z takes the
  rows out again. To keep the old click, set Settings → 🆎 AusBoss → LoRA
  Loader → Folder name click to "Add all its LoRAs".

## 2.32.0 - 2026-12-08

- **New node: Upscale 🆎.** One node enlarges a picture or a video with the
  upscaler you pick: SeedVR2, Kandinsky SR, or an upscale model such as
  4x-UltraSharp. Open Compare to try several on the same picture. Each one
  gets a tab, and each tab shows its result on its own, wiped against your
  picture, or side by side, with a click for full size. The tab you leave
  picked is what the node puts out. With Compare closed only the picked
  upscaler runs and nothing extra is saved, so it costs a slow computer
  nothing more. Kandinsky ImageSR 2.0 runs in the pack itself, at x1, x2 or
  x4, with no other pack to install. For a video, SeedVR2 with **Video** on
  works on the frames together, so the detail holds still from frame to
  frame, and a clip too long for the graphics card or the memory goes in
  overlapping pieces. SeedVR2 needs ComfyUI 0.28.0 or newer. The ? page says
  which files to get.
- **New example: Upscale Video.** Load a video, and it comes out larger and
  sharper with its sound, through Upscale 🆎 and SeedVR2.
- **H3 Prompt Writer 🆎 wires end on their dots in Nodes 2.0 again.** On
  ComfyUI frontend 1.61.10 and newer, a wire on the Nodes 2.0 look ended a
  row or more below its socket, so a video wire looked like it sat on
  video_sound. That frontend places wires by each socket's place in the
  list, so there the node now shows every socket in Nodes 2.0. The classic
  look, and older frontends, still show only the sockets in use.
- **Video loaders always output stereo audio.** Mono and silent clips now
  output two-channel audio, so downstream video and audio nodes that expect
  stereo no longer fail.

## 2.31.0 - 2026-12-04

- **New node: Video Pieces 🆎.** It plans a long clip as pieces for a video
  model that makes only a few seconds at a time. A loop makes one piece each
  time round, and the node tells it where that piece starts and how long it
  is. Each piece repeats the last frames of the one before, so they join
  without a jump, and a new piece starts at every cut between shots.
- **New node: Follow Video Latent 🆎.** It makes a MiniMax H3 video keep the
  moves and timing of a clip you already have. Use it for a person swap on a
  dance or any clip where the new person has to hit the same beats.
- **New node: Video ControlNet 🆎.** It makes a MiniMax H3 video copy the
  body moves of a clip through the H3 Fun ControlNet, from the pose, the
  outlines or a guide of your own, with its strength set over the video's
  time. In a swap it can draw only the person you replace (the biggest, the
  one on the left or right, or someone you describe), so everyone else stays
  as they are. It can also check a still for the person you replace, or for a
  beard, a cap or glasses your picture does not have.
- **H3 Prompt Writer 🆎 writes a swap from an empty prompt box.** With one
  person in the clip it names them and describes the new person's clothes
  from your picture, so a swap needs no typing.
- **H3 Prompt Writer 🆎 keeps the new person's lips for their own lines.**
  With the clip's own sound, a voice from someone off screen no longer comes
  out of the new person's mouth.
- **H3 Prompt Writer 🆎 takes the look from a style picture in a swap.** It
  used to tell H3 to keep the clip's look as well.
- **H3 Prompt Writer 🆎 leaves a photo's passing moment out of the looks
  line.** Closed eyes, a smile or a head turn read from the picture no longer
  hold for the whole video.
- **Video Crop + Rotate + Pad → Clip 🆎 can load a piece of another loader's
  clip.** Wire its new clip_settings input from the first loader, and it
  loads that clip with the same trim, crop and size, from the frame you give
  it. Video Pieces uses it to load each piece.
- **The video loaders are faster when nothing is turned, cropped or padded.**
  192 frames of 720p took about 3 seconds and now take about 0.6.
- **Image Crop + Rotate + Pad 🆎 has a filename output.** It gives the
  picked file's name without its folder or ending, like Load Image does.
  Wire it to Save Image's filename and the result keeps the name. It is the
  last output, so saved workflows keep their links.
- **Image Crop + Rotate + Pad 🆎 folds away the outputs you don't use.** A
  new node shows image, mask and stitcher, and a "+ 5 outputs" chip under
  them brings back the rest, so the node starts 70 px shorter. An output
  with a wire on it never hides. Workflows saved before open with every
  output showing.
- **A node saved with an older version opens at the size it was saved at.**
  When a node's face gained a row in a later release, a saved node opened
  taller and could cover what sat under it in the workflow. H3 Prompt Writer
  🆎 in Person Swap opened 35 px taller and ran into the note below. The
  node's text box now gives up that space, so the node keeps its saved size.
  Drag the node taller to get the bigger text box back.

## 2.30.0 - 2026-11-28

- **H3 Prompt Writer 🆎 has a gear menu.** The gear at the top right of the
  node holds two things. Sockets picks whether the node shows only the
  sockets in use or all of them. Under it are the four things the model on
  clip is asked: describe a new person, fill in the next moments, hear the
  place, and tidy up my lines. Each can be edited, and the edit is saved in
  the node, so a shared workflow asks the same. Back to built-in undoes it,
  and Reset puts the sockets and all four back. The editor checks with you
  before Esc throws away your typing, and before Save keeps a wording that
  lost a name the node fills in, such as {lines}.
- **Mask by Touch 🆎 can use RMBG-3.0 for soft edges.** With Bria's
  RMBG-3.0 files in place, Fine edges offers RMBG-3.0 next to BiRefNet, and
  Subject and Background use it too. It keeps loose hair, fur and lace that
  BiRefNet cuts hard, at about 14 GB of files and about 2 seconds a picture
  once loaded. Its licence is non-commercial. Fine edges still starts at off,
  and Subject and Background then use BiRefNet. The ? page says where to get
  the files.
- **H3 Prompt Writer 🆎 shows how it read a swap.** A small "Read as" line
  under the script says who each new person replaces, as you type. Click it
  to open the full reading: the Ref2VA tab lists the cast lines the writer
  sends to H3, and the Plain tab says the same in everyday words. Words a
  swap can't use, such as "make the camera spin", show in amber as not
  used, and a line the writer would refuse says why before you run it. The
  writer also reads more ways of saying it: a description right after the
  picture ("replaced by @1, a game character with orange hair"), names
  ("Elon is @1"), clothes after "and wears", and one line per person when
  two people swap. Before, some of those words were dropped or the wrong
  person was replaced.
- **Undo takes back a drag on a node's face as its own step.** Moving a
  moment on H3 Prompt Writer's timeline, picking a picture's job from its
  chip, dragging Strength Curve's points, and picking the crop side or the
  next file on Load Image's strip were never kept as steps of their own.
  One Ctrl+Z took back the change before them too, and the drag could not
  be brought back. Each one is its own step now.
- **H3 Prompt Writer 🆎 shows the script's problems when the clip sets the
  length.** With copy its moves, swap the person, new voice or change
  something, a mistake such as `@5` now shows under the script, as it does
  for the other jobs. Before, the node said nothing and the run stopped.
- **H3 Prompt Writer 🆎 speaks a line whose closing quote is missing.**
  `He says "Wait for me` is spoken to the end of the line, the way the
  script box already colours it. Before, the words went in as plain action.
- **H3 Prompt Writer 🆎 asks you to change a second start or end picture.**
  Two pictures set to start on it, or two set to end on it, now say which
  one to change. Before, the second one was left out of the prompt without
  a word.
- **H3 Prompt Writer 🆎's picture chips stay on one line.** With four
  pictures and a video plugged in, the video chip dropped onto the Length
  row, where it was hard to click. The chips now share their row: on a
  narrow node the longest jobs are cut short first, and pointing at a chip
  shows its whole job.
- **H3 Prompt Writer 🆎 says when a style picture is used like a thing.** A
  line such as "@1 wears @3" with Picture 3 set to style now shows a note
  under the timeline: a style is a look, so write "in the style of @3" or
  give the picture another job. The run still goes ahead.
- **H3 Prompt Writer 🆎 gives each person named in words their own line.**
  With `A barista … says "…"` and `The customer … says "…"`, both lines
  went to the person in the picture. Each one now says their own line.
- **H3 Prompt Writer 🆎 says a shout typed without quotes.** `he yells wait`
  is spoken now. Before, it was read as something that happens, and nothing
  was said.
- **H3 Prompt Writer 🆎 keeps how a line is said.** `@1 whispers "Stay
  quiet."`, `shouts`, `sings`, `yells`, `mutters` and `asks` all reached
  the model as "says". The word you typed is kept now, and so are words
  between it and the line, as in `says quietly "Hello."`.
- **H3 Prompt Writer 🆎 reads "Close-up of her boots" as a framing.** After
  a blank line, a framing typed without "a" in front ("Close-up of...",
  "Wide shot of...", "POV from...") was sent to H3 as a cut to a new place,
  and the person could come back in other clothes. It is now a cut to that
  framing in the same place, as "a close-up of..." already was.
- **H3 Prompt Writer 🆎 ignores chat talk from its small model.** When the
  model on clip answered "Sure! Here are the next moments:" or "I'm sorry,
  but I can't help with that", those words became a moment in the clip or
  its sound. They are left out now, and so are labels such as "Moment 2:"
  in front of a line.
- **H3 Prompt Writer 🆎 keeps what someone does after they speak.** A line
  such as `@1 says "Hi" and waves.` went to H3 as "and waves." with nobody
  doing it. The writer now puts the person back and keeps the order: the
  line is said, then @1 waves. Words about how a line is said, like
  "slowly" or "to the camera", stay with the speaker too. A sign's words
  ("a sign reading "CLOSED"") end their sentence, and bold or italic marks
  pasted with a script (`**@1**`) no longer reach the prompt.
- **H3 Prompt Writer 🆎 hears a line in single quotes with an apostrophe.**
  "She says 'I don't know.'" was written as plain text, so nobody spoke it.
  The words are now a spoken line, as they are in double quotes.
- **H3 Prompt Writer 🆎: "none" in Sound turns the sound off.** Typing none,
  off, silent or no sound in Sound wrote the word "None." as the clip's
  sound. It now means no sound of the place, and the music you typed stays.
  The same words in Music mean no music.
- **H3 Prompt Writer 🆎: clearer timeline and messages.** A 4 s clip shows a
  4 s bar. The note under a clip that H3 shortens says how much is left
  out. `@5` says there are four pictures, and a line that names a missing
  picture says to connect it or turn it on.
- **Long text boxes scroll with the mouse wheel in Nodes 2.0.** In the new
  node view, turning the wheel over a text box with more lines than fit
  zoomed the graph and the text stayed put, even while typing in it. The
  box now scrolls first, and the graph zooms once the text is at its top or
  bottom, as in the classic view. This covers Text 🆎, Text Lines 🆎,
  Prompt Variations 🆎, Krea 2 Encode 🆎 and H3 Prompt Writer 🆎.
- **Mask Refine 🆎's guided and matting edges follow the picture.** Both
  edge modes now look further from the mask's edge and snap to the real
  edge in the guide image, so hair and thin parts a rough mask missed come
  back. Two new settings under More, Detail range and Fix threshold, tune
  them. Workflows that use guided or matting will give a cleaner, different
  edge after updating. The node can also run on its own now, to check a
  mask before the rest of the graph. Thanks to kajan988.
- **LoRA Loader 🆎 leaves out a skipped LoRA's trigger words on a flat
  curve too.** With Stop on missing LoRA off, a row whose file is missing is
  skipped and its trigger words stay out of `triggers`. That broke when the
  row followed a Strength Curve that holds one value the whole run: the LoRA
  was skipped, but its words still reached the prompt. They stay out now,
  as they already did with no curve or a curve that moves.
- **H3 Prompt Writer 🆎 shows only the sockets you use.** A new node has
  five inputs and four outputs, where it had nine and fourteen. Connect a
  picture and the next picture socket appears, and an output appears once
  its input is connected. The picture chips under the words do the same: a
  chip shows for each picture or video you plugged in. Saved workflows are
  unchanged: every wire stays where it was and the node sends the same
  things. To see every socket and chip all the time, turn on **Settings →
  🆎 AusBoss → H3 Prompt Writer → Show every socket**.
- **H3 Prompt Writer 🆎: the grey hints in Sound and Music read as examples.**
  They now say `(e.g. rain on a window)` and `(e.g. slow piano)` in
  italics, so an empty box no longer looks filled in. Every one-line text
  box in the pack shows its hint in italics.

## 2.29.0 - 2026-11-27

- **H3 Prompt Writer 🆎 can tidy up your lines.** Turn on **More → Tidy up
  my lines** with a small text model such as Qwen3-VL 8B on `clip`, and it
  fixes spelling, writes short sentences, and puts each spoken line right
  after whoever says it before the node reads them. Your quoted words are
  never rewritten: they stay exactly as typed. Off by default.
- **Load Audio 🆎: Clean up.** Turn on **Clean up** for a voice recording
  and it comes out as one channel, with the quiet bits at the start and end
  cut, less hum and hiss, and an even volume that never clips. A video model
  that copies the sound it is given copies its noise too, so this helps a
  phone recording. It is off by default, so saved workflows are unchanged.
- **H3 Prompt Writer 🆎 keeps to what you wrote.** It lays your notes out
  for H3 and adds no sounds or settings you didn't type. Notes are read more
  carefully too: "muted colours" no longer turns the sound off, "First
  person view" keeps its first word, a shirt or sign that says something
  stays written on it, and a "no music" said inside quotes stays part of
  the line.
- **H3 Prompt Writer 🆎 follows your layout more closely.** A `camera:` or
  `sound:` line belongs to the shot it is typed under, `Shot 2:` on its own
  line starts the next shot, and two people quoted in one sentence each get
  their line. Single quotes after "says" count as speech, "in voiceover"
  after a quote keeps the lips closed, `Cut back to` returns to a place,
  and `Start on black.` works. A number such as "7 seconds remain" stays
  part of the action, and two people are no longer placed left and right
  unless the script says where they stand. With two or more people, a
  spoken line reaches H3 as you typed it.
- **New node: Strength Curve 🆎.** Draw how strong something should be
  from the start of a run to the end, and wire it into a node that follows
  it step by step. Drag the points or start from a preset (flat, fade out,
  fade in, ease out, ease in); Top and Bottom set the strength range.
- **LoRA Loader 🆎 rows can follow a strength curve.** A new `curve` input
  takes a Strength Curve, and each row gets a curve mark: rows you mark run
  at their strength times the curve at every step, so a style LoRA can fade
  out before the last steps. It works with every model file, fp8 and int8
  included.
- **Krea 2 Encode 🆎 can change the reference's strength over the run.** A
  new `reference_curve` input takes a Strength Curve: 1 follows the
  reference as before, 0 ignores it. It also works with Krea 2 Outpaint
  Model Patch 🆎.
- **New node: Film Grain 🆎.** Adds film grain to a picture or a video.
  The grain is strongest in the midtones and gentler in deep shadows and
  highlights, as on film. Size, roughness and colour set its look, it moves
  from frame to frame on a video (or stays put), an optional mask limits
  where, and the same seed gives the same grain.
- **Film Grain has an Auto switch.** With Auto on, the node picks the grain
  for the picture: the same look on a small or a big one (the size follows the
  picture's size), and an amount that matches the grain the picture already
  has. A clean render starts at the normal 0.25. Amount and Size then count as
  multipliers ("1 × = Auto's pick"), with the real value in small type beside
  each box. Auto on and Auto off keep their own numbers, and Auto starts off,
  so saved workflows behave as before.
- **Film Grain can copy another picture's grain.** Wire a picture whose grain
  you like into `grain_from` and switch Auto on (it reads "match"). The node
  reads that picture's grain, how strong, how big and how colourful, and adds
  grain like it; Amount, Size and Color then count from the match ("1 × = the
  match"), with the real value beside each box. The picture to copy from is
  scaled to your picture's size first, so the grain matches at the same
  viewing size, and only its plainest patches are read. Roughness stays yours.
- **Film Grain, Keep Detail and Cut Out show a live preview.** After one run,
  the picture on the node redraws while you drag a value, with a "not run yet"
  tag until you queue. A Fit | 100% switch left of Preview shows the whole
  picture or real pixels; at 100% dragging the picture moves around it.
- **New node: Cut Out 🆎.** Turns a picture and a mask into a cut-out with a
  see-through background, ready to save as a PNG. Clean edges takes the old
  background's colour out of hair and soft edges so there is no halo, and
  fully kept pixels stay exactly as they were. Grow, feather, haze and
  solid-core levels, and smoothing over video frames, are on the card.
- **New node: Keep Detail 🆎.** Puts the original picture's fine detail
  back on an edit that came out too smooth. The edit keeps its shapes,
  light and colour; Light only never shifts a colour. The two pictures must
  line up.
- **Check layout 🆎 shows what makes a workflow hard to read.** Right-click
  the canvas or use the command palette. It lists overlapping nodes and
  groups, wires that run backwards or hide behind a node, nodes just under a
  preview that grows when it runs, nodes outside every group, a saved zoom
  too small to read and a missing Workflow Note, inside subgraphs too. Click
  an entry to jump to it. Nothing is moved.
- **The example workflows are tidied so Check layout finds nothing.** Only
  node and group positions and sizes, and reroute spots, changed. What each
  workflow does is the same.
- **Frame Interpolate 🆎 holds cuts between two shots of the same place.**
  It used to count a cut only when the frame changed more than **Scene
  cut**, and two shots of one place in the same light can change less
  than fast movement inside one shot, so it mixed those shots together
  for a frame or two. A change that jumps out from the frames around it
  now counts as a cut too. **Scene cut** still works as before, and `0`
  still turns cut finding off.
- **Latent Size 🆎: pick which ratio chips show.** The gear's Ratio chips
  row opens a list of every ratio with its size. Switch each on or off,
  remove one, add your own such as 21:9, or reset to the shipped list.
  5:4 and 21:9 now come in the list, switched off. A chip keeps the name
  it was given, so 21:9 no longer reads 7:3.
- **Edit Lock 🆎 says what is wrong when the VAE and model don't match.**
  The readout used to blame the VAE alone. It now says either file can be
  the wrong one, gives the two channel counts it compared, and points to
  the model and VAE in the workflow's notes. A GGUF or other converted
  model is a common cause.

## 2.28.1 - 2026-11-25

- **Image Resize 🆎 shows Fit only when it is used.** Fit, and Fill under
  pad, now show only for a Width × height target. The other targets take
  their shape from the picture and always fit it, so those rows did
  nothing there.
- **Photo Camera 🆎's More fold opens.** Crop margin and 360 width sat in
  a fold with no header, so nothing could open them. The card now has a
  More row that shows them.

## 2.28.0 - 2026-11-24

- **New node: Photo Camera 🆎.** It works out the camera your photo was
  taken with, so a 3D model of the person lines up with the photo. Wire in
  the photo, the person's mask and the photo's lens width (MoGe measures
  it). It hands Pixal3D the crop's lens, the 3D viewer your photo's own
  view, and where the photo goes on a 360 canvas so the 360 lines up
  behind the model.
- **The 3D viewer can cut the front or back off a model.** Cut front and
  Cut back on the 360 strip's Model tab take away part of the model as the
  camera sees it, such as the inside of a hat that should sit behind the
  head. Pause for Shot 🆎 gets an optional `mesh` input and output that cut
  the run's model the same way, so the shot matches the viewer.
- **Pause for Shot 🆎 keeps the viewer's 360 settings on runs that don't
  pause.** With Pause on *run through*, the backdrop now uses the Turn,
  Tilt, Shadow and the rest saved on the viewer, as a paused run does.
  Before, such a run used the 360 unturned.

- **Layout Boxes 🆎 says the boxes as sentences for any prompt.** A new
  `placement` output writes each box as a plain sentence: what goes there
  and where, such as `The words "FRESH" in bold black letters, placed top
  left, from 6% to 52% across and 6% to 25% down.` Add it to the prompt of
  a model that has no box input, and the things land where you drew them.

- **Color Match 🆎 can fix an edit that looks pasted on.** A new method,
  `kept`, takes the picture from before the edit as reference. It learns how
  the model shifted the parts it was meant to keep (darker, more contrast,
  more colour) and undoes that, so a new word or object sits in the same
  tone as the rest. New things keep their own colours.

- **Save Image 🆎 can write Civitai info.** Pick **Civitai** in the Embed
  switch (Off | On | Civitai) and a saved picture also carries its prompt,
  settings and the fingerprints of its model and LoRAs in the form
  civitai.com reads first.
  An upload then shows its prompt, lists its resources and gets the ComfyUI
  tool and txt2img or img2img technique tags, including for
  Krea 2, Qwen Image 2.1 and prompts inside subgraphs, where Civitai found no
  prompt and flagged the upload "Unable to Verify AI Generation". It is off
  by default, because Civitai then shows those settings in place of the
  ComfyUI workflow; the workflow stays in the file and still drags back into
  ComfyUI. The first save with a new model takes a moment while its file is
  fingerprinted.
- **WebP pictures from Save Image 🆎 and Save Video 🆎 carry the workflow the
  way ComfyUI's own WebP does.** ComfyUI could not read the workflow back
  out of Save Image's WebP files, and civitai.com did not see them as
  ComfyUI pictures at all. They now use core ComfyUI's layout, so a WebP
  drags back into ComfyUI with its full graph and Civitai reads its prompt.
  Save Video's animated `webp` now embeds the workflow too, as core's
  animated WebP does; its Embed workflow row shows for `webp`.

- **LoRA Loader 🆎 can fetch Civitai info for every LoRA at once.** A new
  **Fetch all LoRAs** button in a LoRA's info card (also in the gear menu) looks
  up each LoRA in the stack that has no Civitai info yet, one at a time
  with a short pause, and saves its info and picture the same way the
  one-LoRA button does. The bottom of the node shows how far it is
  (`Civitai 12 / 44 · Stop`); click it to stop. It follows the Civitai
  picture setting, never replaces a picture, and slows down or stops when
  Civitai asks it to.

- **Image Toolbox can cut a piece of your own size.** Pick the new job
  **cut a piece**, set the width and height in pixels, pick where it sits
  (a corner, an edge or the centre) and move it right or down from there.
  The piece comes out of the first output, and the rest of the picture out
  of a new second output, `rest`. A piece as tall as the picture, against
  its left or right edge, leaves the strip beside it, so one node splits a
  picture into two parts of different sizes. Width or height 0 takes the
  picture's full width or height.

## 2.27.0 - 2026-11-23

- **Video Crop + Rotate + Pad → Clip 🆎 can put a clip window in an App-mode
  form.** List the node's `clip_window` field and the form shows the video,
  playing only the part that gets used, over a strip of pictures with a box
  over that part: drag the box to pick where the clip starts, drag an edge to
  shorten it. Two new inputs, `min_seconds` and `max_seconds`, keep the clip's
  length in a range; the edges stop there, on the node's timeline too, and a
  run keeps to them. A video shorter than the minimum is used whole. Both are
  0 (no limit) by default and are set in a new **Clip length limits** fold
  under Crop, pad & resize, closed unless you open it.

- **New node: Pause for Shot 🆎.** It stops a run right after the 3D
  viewer so you can frame your shot on the model that run just made, then
  **Continue** carries on with the camera exactly as the viewer shows it.
  Nothing before the pause runs again. Wire in a 360 picture and it shows
  behind the model while you frame, and the node hands on the part of it
  the camera sees, with an optional floor shadow under the model.
- **ComfyUI's 3D viewers get Blender keys, shape chips and a 360 strip.**
  With the mouse over a viewer, G, R and S move, turn and size the model,
  as in Blender. Preview 3D (Advanced) and Save 3D (Advanced) get the shape
  chips from Latent Size above their width and height. Press N for a strip
  that turns the 360 background and changes the model's light and colours.
  The axis gizmo moves to the top-right corner, with zoom, pan and grid
  tools under it.
- **The 3D viewer's floor grid is under the model's feet.** It used to run
  through the middle of many models, such as a person built by TRELLIS 2.
  Now it sits at the model's lowest point, where the floor shadow goes.
  The pictures a run takes from the viewer stay exactly as before.

- **The step preview of a video now moves.** With **Preview steps** on in
  Save Video, or a Step Preview node in the workflow, a video model such as
  MiniMax H3 shows a few frames of the clip after each step, about one per
  second, playing in a loop. You see the motion and the shots take shape,
  not only the first frame, and can stop a clip that is going wrong. It
  costs next to nothing: a 5 second H3 clip took 53.8 s with it, 53.6 s
  with no step pictures at all.

- **The picture and video picker shows every file, in folders.** The list
  used to stop at 400 files and ask you to type to narrow it. Now you can
  scroll through all of them, open folders, and go back up with `..`.
  Typing still searches every folder. The picker opens in the folder of the
  file you picked, with that file highlighted. Thanks to TWIISTED-STUDIOS.
- **Switch names show in full again.** Workflow Switches cut its names down to
  a letter or two ("Per…" for "Blur the person"), and other node cards lost
  their row layout, once a Callout had been on the canvas. The Callout now
  keeps its styles to its own cards.

## 2.26.7 - 2026-11-21

- **An old copy of the pack that keeps loading now says so in the browser.**
  With an old git clone in `custom_nodes/ComfyUI-AusBoss` and a newer
  Manager install in `custom_nodes/ausboss-nodes`, the old clone loads,
  because copies from before 2.24.0 cannot step aside. Every node added
  since, such as Edit Lock, then shows as missing, and updating does not
  help. The newer copy now shows a message in ComfyUI that names the old
  folder to delete. Before, the only sign was a line in the console.
- **Workflow Note: a missing AusBoss node asks for an update, not a GitHub
  clone.** When a workflow needs an AusBoss node your version doesn't have,
  the note's AusBoss row now shows **Update**. It opens ComfyUI-Manager's
  updates list and says to restart afterwards. Before, the row showed
  **Get it**, which opened GitHub, and cloning from there added a second
  copy of the pack. **Detect from this workflow** now lists the pack as
  AusBoss nodes with its Comfy Registry link, whatever folder it is in.
- **LoRA Loader: set a LoRA's strength with a wire.** Drag a number wire,
  from a slider or a Float node, onto any row and that row's strength follows
  it. The row's box turns dashed teal and shows the number coming in; click
  it to find the source, or right-click the row to unlink. The CLIP strength
  keeps its ratio to the model strength (#388).
- **Node faces show Chinese when ComfyUI's language is Chinese.** The
  labels, buttons, choices and tooltips the pack draws on its nodes, such as
  the cards on FlashVSR and Image Resize, H3 Prompt Writer, Workflow Switches
  and the video and image crop faces, now follow Settings > Language
  (Chinese, in Simplified characters). Reload the page after changing the language. Nothing
  saved in a workflow changes, and text with no Chinese yet stays English.
  H3 Prompt Writer's socket names are translated too.
- **H3 Prompt Writer: see and change the full prompt.** A new **Full
  prompt** tab at the top of the node shows the prompt it wrote on its last
  run. Edit it there, for example to take out one camera move, and H3 gets
  your text as it is. An amber dot shows an edit is being sent, and **Reset
  to written** goes back to the node's own prompt. The **Simple** tab works
  as before and stays the default.
- **Latent Size's ratio chips keep your megapixels.** Clicking a ratio chip
  now changes the shape at the size you set, instead of jumping back to about
  one megapixel. The old jump is still in the gear: turn off **Chips keep
  current budget**. The setting is kept in the browser, so a private window
  forgot it every time; it now starts on.
- **The pack loads on Python 3.10 again.** On a 3.10 install, such as some
  Stability Matrix setups, the whole pack failed to load with
  `No module named 'tomllib'`. It now loads there with nothing extra to
  install (#387).
- **Workflow Note finds models in Stability Matrix's shared folders.**
  A row whose folder uses an old name, `clip` or `unet`, was never checked
  ("This install has no model folder") even with the file in place. Those
  rows are now checked like `text_encoders` and `diffusion_models`, the
  names ComfyUI files them under. When the install also reads a kind of
  model from a folder with a different name, such as Stability Matrix's
  `Data/Models/Lora`, the card names that folder under the usual one, so
  you know where your files are found and where a new one can go (#386).

## 2.26.6 - 2026-11-20

- **Image Toolbox's help page says what happens with too many pieces.**
  Asking for more pieces than the picture is wide in pixels gives one piece
  per pixel column, so fewer pieces than asked for. The page now says so.

## 2.26.5 - 2026-11-20

- **New node: Image Toolbox.** Small picture jobs in one node: pick the job
  from a list. Its first job, split sheet at gaps, cuts a row of pictures
  such as a character sheet's four views into separate pictures. Each cut
  goes to the gap between two pictures instead of an equal share of the
  width, so no piece gets part of its neighbour's sleeve. The pieces come out
  as one batch of the same size, padded with the sheet's backdrop colour.
- **Box edits on big photos start much sooner.** Crop For Inpaint,
  Image Crop + Rotate + Pad and Stitch Inpaint grew and softened their
  masks across the whole picture, even when the box was small or there was
  nothing to do. On a 17 MP photo that took about 5 seconds before the
  model started. The work now covers only the area around the mask:
  Crop For Inpaint went from 3.1 s to 0.14 s, and Image Crop + Rotate + Pad
  with nothing to do from 2.2 s to 0.5 s. The results are the same pixels.

- **Stitch Inpaint can paste past the box.** Edit models that redraw the
  whole crop, such as MiniMax H3 Image, often draw a new boot, a plate rim
  or a collar a little past the box, and the paste cut it off at the box's
  edge. Turn on the new **Follow changes** switch: the paste then grows to
  every change that touches the box, and fades out before the edge of the
  crop. It first undoes the small zoom or shift such a model can draw, so
  the wall or table around the edit lines up again. When the model redrew
  nearly everything around the box, the paste stays the box. It is off by
  default, so saved workflows paste exactly as before.

- **LoRA Loader's + LoRA list opens with its folders folded.** A big LoRA
  folder now opens as a short list of top folders. **Open all** and
  **Fold all** beside the search box open or fold every folder at once,
  and **Alt**- or **Shift**-click on a folder's arrow does the same for
  that folder and every folder inside it. **Left** on a highlighted file
  folds the folder it is in and moves up to it. To keep the old way, where
  the list opens as you left it, set **Settings → 🆎 AusBoss → LoRA Loader
  → Picker folders** to **Remember my folds**.

## 2.26.4 - 2026-11-18

- **A video upload stops at 4 GB.** Dropping a video on Load Video had no
  size limit, so a huge file could fill the input folder. An upload over
  4 GB is now refused with a message, and the partly saved file is removed.

- **Image Crop + Rotate + Pad shows your picture in every browser.** Some
  browsers and privacy add-ons (Firefox's fingerprint protection, Brave
  Shields, canvas blockers) blank a picture when a page reads its pixels.
  The node read that as a fully see-through picture and drew an empty stage,
  although the size line and the run were right. It now checks first and,
  where reads are blocked, draws the picture as it is; only the teal tint
  over see-through parts is missing there.

- **Image Compare A/B always rests on the same picture.** While the
  pointer is away, a new node shows B, the "after" picture. To show A
  instead, right-click the node; the choice is saved with the workflow.
  Earlier versions worked the side out from the links on every run, and a
  workflow whose "before" came out of a switch showed the before. A
  workflow saved by an earlier version keeps showing the picture it did.

- **Layout Boxes 🆎 places people for MiniMax H3 Image.** A new
  `h3_prompt` output says the boxes in words: who goes where, how big, and
  who stands beside whom. Describe each person in their box by their
  picture and what they do, such as "the man from <Picture 2>, sitting on
  the couch"; the scene on `background` is `<Picture 1>`. Places are said in
  words only, because H3 Image draws numbers from a prompt onto the picture.

- **H3 Prompt Writer's Camera says "from the video" when the video sets
  the camera.** With a clip wired to copy its moves, swap the person, give it
  a new voice or change something, the first Camera choice now reads "from
  the video": the camera does what it does in the clip. It is the same
  choice as "as typed", so saved workflows are unchanged.

- **A picture whose name starts with a space now shows its preview.** The
  name was trimmed before the preview was asked for, so Image Crop + Rotate
  + Pad and the other nodes that share that code looked for a file that
  did not exist.

## 2.26.3 - 2026-11-17

- **Tone match now works on inpaints.** On a Crop For Inpaint 🆎 crop,
  Stitch Inpaint 🆎 read the colour shift in the soft edge around the
  painted area. Workflows such as Krea 2 Inpaint Masked let the model paint
  a little wider than that edge, so the edge came back close to your picture
  and the slider hardly did anything: in a test on skin it took off a
  third of the shift at 1. It is now read just inside the painted area and
  takes off more than half, on a picture of any size. A workflow that already had Tone match on for
  an inpaint gives a slightly different picture, closer to the original's
  colour. When the painted area holds something new, it is matched to your
  picture right beside it where the two look alike, such as new skin where
  a shirt was. Something different from what is beside it, such as a
  swimsuit over skin, is left as painted; before, Tone match could tint the
  whole patch with the opposite colour. Outpaints, blend in and Tone match 0
  are unchanged.

- **Copy a crop node's picture without its handles.** Right-click the picture
  on Image Crop + Rotate + Pad and choose Copy image. By default it copies
  the original picture. To include crop, rotation, padding and resize, turn
  on Copy with crop, rotation and padding in the gear menu. Editing controls
  and guides are never copied. Open image provides a clean
  picture to copy with the browser on plain HTTP addresses too.

- **H3 Prompt Writer: a swap reads the new person's looks however you type
  them.** `@1 looks like ...` on the same line as the swap sentence, and
  clothes on a line of their own (`@1 is wearing a black suit.`), were
  left out of the prompt without a word, and the clip often came back
  unchanged. Both are now used.

- **H3 Prompt Writer no longer drops lines.** When one line held two
  people talking, like `The phone says: "Get a job." @1 looks up and says:
  "What?"`, only the first words reached the prompt. Each quote is its own
  moment now. A swap's `@1 looks like` line also keeps only the looks: a
  sentence after it that names an `@` again, like `The trees behind @1 stay
  the same.`, is read as its own line instead of going into the description
  with a raw `@1`. `"Hi," she says` is spoken as "Hi." instead of "Hi,.",
  and a Chinese or Japanese line keeps its own full stop: "。", not "。.".

- **H3 Prompt Writer can carry a line across a cut.** End the words with
  `...` and the person keeps talking into the next shot, without saying the
  words twice. On the last line, `...` lets the clip end mid-sentence. A line
  too long for its shot carries on the same way instead of a warning.

- **H3 Prompt Writer makes 4-second clips.** The shortest length went from
  5 to 4 seconds.

- **H3 Prompt Writer can put the person from your video somewhere new.** With
  Copy its moves and no person picture, the person in the video keeps their
  own look and moves. Give a picture the job place and type `He dances in @1.`
  Before, the node asked for a person picture and stopped. Copy its moves
  also takes its length from the video now, like Swap, Change something and
  New voice.

- **H3 Prompt Writer can restyle a video from a picture.** With Change
  something and a style or place picture, the look comes from the picture
  instead of the video. Type `It looks like @1.` A clip with nobody in it,
  like an empty hallway, no longer gets a made-up person in its prompt.

- **H3 Prompt Writer can make a thing do the moves.** With Copy its moves or
  Swap the person and no person picture, a thing picture your lines make do
  the action (a cartoon hand, a toy) takes the moves in its own look. A thing
  that is held or worn stays a prop.

- **H3 Prompt Writer's job lists take a click again.** Picking a job from a
  chip's list closed the list without changing the job.

- **H3 Prompt Writer's job lists match the node.** The pick list on each
  picture and on the video opens under its chip in the node's own colours
  and grows with the zoom. Before, it was the browser's small plain list.

- **An AI agent can now learn the video workflows from the repository.**
  `npx skills add ausboss/ComfyUI-AusBoss` gives your agent a skill for the
  MiniMax H3 Pika Person Swap and Pika Remix workflows: how to write the
  words, which model files to get, and how to run a workflow in your
  ComfyUI. The same page is at https://ausboss-examples.vercel.app/skill.md.

- **The "AusBoss was updated" message no longer asks for a reload by
  mistake.** After the Manager switched the pack to another version, a
  page reload before ComfyUI restarted brought up the message, telling you
  the page was older than the pack when it was newer. A restart was what
  was needed. Now the message only comes up when the pack really is newer
  than the page, and versions such as 2.25.10 and 2.25.9 are compared as
  numbers.

- **LoRA routes only open files on ComfyUI's LoRA list.** The LoRA
  Loader's info, hash and preview routes used to hand the name they were
  given to ComfyUI's file lookup and check the answer afterwards. Now the
  name is matched against the list first, and a name that is not on it is
  refused before anything on disk is looked up.
- **Image Folder 🆎 checks a folder or picture name as text before the
  disk.** A drive letter in the middle of a name, or a control character,
  is refused like `..`, and the joined path is checked before it is
  resolved as well as after. The list no longer sends each picture's size
  and time; the thumbnail's cache tag is a short hash instead.
- **Error messages no longer pass on server paths.** When a model,
  decoder or encoder fails, its message can name a file on the server's
  disk. SAM 3 masks, LoRA loading and video saving now keep the kind of
  error and drop its words when they name a path, since node errors reach
  the browser and stay in the history.

## 2.26.2 - 2026-11-14

- **Loaders never look up a file name they refused.** Before each run,
  Load Image 🆎, Load Image + Pad 🆎, Image Crop + Rotate + Pad 🆎 and both
  Video Crop + Rotate + Pad nodes check whether their file changed. When the
  name was one they do not accept, such as a whole path or a network share,
  that check still looked it up on disk. On Windows, looking up a share
  contacts its server and hands it the computer's login. Now a refused name
  is only compared as text.
- **The pack's scripts are found without looking up the address.** The pack
  tags its scripts with a version as the browser asks for them. It found
  each one by joining the address the browser sent to its own folder and
  looking the result up on disk, and only then checked that the file was
  its own. Now it looks the address up in a list of its scripts made when
  ComfyUI starts, so no address reaches the disk.
- **Save Image's Save button copies only pictures it holds.** With Auto
  save off, the list of a run's held pictures was a file in ComfyUI's temp
  folder. That folder takes uploads, so a planted list could copy another
  file on the server into the output folder. The list now stays in
  ComfyUI's memory, and a held picture is found only by its run, its number
  and one of Save Image's formats. The Save button works for the last 256
  runs, up to 10,000 pictures each; held pictures still go when ComfyUI
  restarts, as before.

## 2.26.1 - 2026-11-14

- **A path that starts with `~` is no longer expanded.** Image Folder used
  to turn a pasted `~/...` path into a full one before checking that it sits
  inside ComfyUI's folders; now only a path written out in full is checked.
  LaMa Inpaint only opens a model from ComfyUI's `models/lama` list. Nothing
  outside those folders could be read before either; this removes the code
  that looked as if it could.

## 2.26.0 - 2026-11-14

- **Missing LoRAs show in ComfyUI's missing-models list.** When a workflow
  needs a LoRA you don't have, ComfyUI's Issues panel now lists it with the
  other missing models, so **Download all** fetches it too. Before, the
  list skipped every LoRA in a LoRA Loader 🆎, and Run then stopped on
  "missing LoRA file". A LoRA that moved to another folder, or a row that is
  switched off, is not listed.

- **Link tiles and title tiles snap by the edge you see.** A tile draws a
  card inside a wider see-through frame, and Snap into line used that frame,
  so tiles lined up with a gap around them, and a tile you dragged never
  snapped at all. Now a dragged tile lines up, and other nodes line up with
  it, by the card's own edges.

- **Cards work in App mode.** App mode is ComfyUI's simple form view of a
  workflow: a few labelled fields and a Run button. A field from a node
  with a card (a picture or video loader, H3 Prompt Writer) used to show
  as an empty row there. Now it shows a real control: a file list with an
  upload button, a video list, a text box. Back in the graph, the node
  looks the same as before.
- **The video crop nodes take uploads in App mode.** Video Crop + Rotate +
  Pad and its Clip version now tell ComfyUI that their video list takes
  uploads, as the picture nodes do. In App mode the clip field gets the same
  picker as a picture field: your videos as thumbnails, an Upload button and
  a folder button. On the node itself nothing changes.

- **Models you already have are picked for you.** When a workflow asks for
  a model file you keep in a subfolder (`minimax-h3/model.safetensors`),
  ComfyUI used to mark its loader red until you clicked **Use it** on the
  workflow's Guide. Now the Guide switches the loader to your copy as the
  workflow opens and says so in a short message. That matters most in App
  mode, which shows no Guide to click. With two copies in different
  subfolders it still asks. Turn it off in Settings, 🆎 AusBoss, Models.

- **The video clip's timing is three boxes: Start, Duration, Ends at.** On
  Video Crop + Rotate + Pad (Clip), the Length on/off switch is gone. Drag
  the start to move the clip, drag the end or type a Duration to change how
  long it is, and switch between seconds and frames. Details sit in hover
  text; a short note shows only when something needs fixing, with a button
  to fix it. Saved workflows open with the same values and run the same.
- **A linked frame rate no longer stops the clip's start too early.** With
  a rate wired in, a typed start of frame 60 used to settle on frame 7; it
  now lands where you put it, and the start handle stops only where the
  Duration no longer fits. A rate set inside a subgraph now counts as
  known, so the clip shows its length before you run.
- **Linked clip lengths say where they come from.** A box set by another
  node shows a **linked** button that jumps to that node. A cap that the
  video cannot fill says how many frames you get, and a count only known
  when the graph runs shows the room left after the start.
- **H3 Prompt Writer says how much of the clip H3 uses.** When the video
  comes from the clip node, it shows how many of the clip's frames H3
  makes and where in the video that stops, and which Durations use all of
  it.
- **Crop + Rotate + Pad panels fill the node's width.** The rows under the
  picture used to stop at 460 px and sit in the middle of a wide node.
- **Load Video uses the same timing boxes as the clip node.** Start,
  Duration and Ends at replace the IN and OUT fields and the separate
  Limit row, with the same seconds | frames switch. Saved workflows open
  with the same values and run the same.
- **Load Video counts the frames the file really has.** The face used to
  work the count out from the length and could say one frame too many (248
  for a 247-frame clip); it now reads it from the file.
- **Load Audio has Start, Duration and Ends at boxes.** They replace the IN
  and OUT times and the separate Max length row, so the red "cut" stripe is
  gone: the Duration is the length you get.
- **A number wired through a Reroute or a subgraph now shows on the face.**
  The clip node, Load Video, Load Audio and Layout Boxes read a linked
  number the same way, so it no longer drops out behind a Reroute, a
  subgraph or an older Primitive node.

## 2.25.3 - 2026-11-13

- **The video clip's frame readout explains itself.** On Video Crop + Rotate
  + Pad (Clip), the small `fr 52 · 0:02.17` beside Play now says in plain
  words, when you point at it, which frame the picture shows and how many
  seconds into the video it is. The help page explains it too.

## 2.25.2 - 2026-11-13

- **The video clip's IN handle always drags.** On Video Crop + Rotate + Pad
  (Clip), a Length as long as the clip or longer used to lock IN, and the
  only way to trim the start was to turn Length off. Now IN drags anyway:
  the Length then only caps the clip, and the clip's own end is OUT. A
  Length shorter than the clip works as before.

## 2.25.1 - 2026-11-13

- **Edit Lock Restore 🆎 takes out the pink tint.** MiniMax H3 Image gives
  every edit a faint pink, slightly lighter tint over the whole picture.
  Edit Lock already removed it wherever it locked, but when it stepped
  aside (a new hair color, a new background, rain) the tint stayed. A new
  **Remove tint** switch, on by default, reads the tint from the part of
  the picture the edit left alone and takes it out of the whole picture.
  Edits meant to recolor everything, such as golden hour or red light, are
  left as they are. Turn it off to get the old behavior.

## 2.25.0 - 2026-11-12

- **New node: Load Image.** Loads a picture and sets its size in the same
  node, so a workflow needs no resize node after its loader. Size can be a
  megapixel count, a longest side, a scale, a box the picture fits inside, or
  a box it fills by cropping, rounded to a multiple you choose. It can also
  cut a piece or a shape such as 16:9 out of the picture without resizing,
  and you pick which part is kept: the center, a side or a corner. Arrows
  step through the pictures in the input folder. Two small pictures on the
  node show what goes in and what comes out, with both sizes and what is
  cut off, before you run. It also gives the file's name and its original
  size. With Size off the picture comes out exactly as the file has it.

- **Clear VRAM from the right-click menu.** Right-click the empty canvas
  and pick **Clear VRAM 🆎** to unload every model and free memory on the
  ComfyUI server, the same as ComfyUI's own "Unload Models and Execution
  Cache". A short message says when it is done. Turn the entry off in
  Settings, 🆎 AusBoss, Memory.

- **Callout 🆎: Info card.** Right-click a Callout and pick **Info card**
  for a small card with a title, a list of labels and values, and small
  print, such as a table of run times. Write a row as `label | value`; a
  row in **bold** is drawn in teal so the one to pick stands out. The first
  line is the title, and a ⏱️ ℹ️ ⚠️ 💡 or ✅ at its start becomes a small
  icon. An older pack shows the card as a plain note with its rows written
  out.

- **Save Image shows big pictures at once.** The node now shows a small
  copy of each picture, a few hundred kilobytes, where it used to load the
  whole file. A 30 MB sheet on a ComfyUI opened from another computer took
  half a minute to show, or never did; it now shows as the run ends. The
  saved file is the same full-size file as before.

- **Save Image: the Save button is hard to miss.** With **Auto save** off,
  a row over the picture now says **Not saved yet** and holds a solid
  **Save picture** button. Before, it was a small SAVE label in the corner.
  With several pictures the button reads **Save all 4**, or **Save this
  one** when the arrows are on one picture. After a save the row says the
  name the picture was saved under.

- **A picture that loads slowly no longer leaves the old one up.** When a
  result took more than about 16 seconds to reach the browser, the node
  kept the picture from the run before. Now the new picture always shows,
  and the old one dims while the new one loads. This fixes Select Frame,
  Mask Refine, Mask by Name and LaMa Inpaint as well as Save Image.

## 2.24.0 - 2026-11-12

- **New node: Edit Lock.** Keeps every part of your picture that an edit
  did not change exactly where it was, with the colors it had. Edit models
  redraw the whole picture, so untouched parts often come back a little
  zoomed, shifted or tinted. Put Edit Lock between the model and the
  sampler and give it the picture you are editing. It needs no mask. It
  steps aside when the edit changes the whole picture, and lets rain,
  snow and haze through while holding the picture in place. Tested on
  MiniMax-H3-Image.

- **New node: Edit Lock Restore.** Puts your picture's own pixels back in
  every part the edit did not change. Add it after the VAE Decode with
  Edit Lock's `edit_lock` output. It also gives a mask of what the edit
  changed and a one-line report.

- **New node: Text Lines.** It runs what comes after once for each line of
  your text. Type five prompts, one on each line, and one run makes five
  pictures. It also takes a list a text model wrote: empty lines are
  skipped, a leading number or bullet comes off, and **Limit** stops a list
  that ran long.

- **Save Image shows every picture of a run at once.** When a run saves
  several pictures, they now show side by side in the node, the way the
  core Save Image does. The arrows still go to each picture by itself, and
  round again to all of them. Select Frame, Mask Refine, Mask by Name and
  LaMa Inpaint show a batch the same way.

- **Save Image can wait for a click before it saves.** Switch **Auto save**
  off and a run only shows its pictures on the node. **SAVE ALL** over them
  keeps every one; step to one picture with the arrows and **SAVE** keeps
  just that one. Good for making a batch and keeping the best. Auto save is
  on unless you switch it off, so nothing changes for workflows you have.

- **New node: Prompt Variations.** A prompt box that picks one choice from
  each set in curly brackets, such as `a {red|blue|green} {sweater|jacket}`,
  on every run. The seed decides the picks, so the same seed gives the same
  prompt again. Queue 50 runs with a random seed and get 50 different
  prompts, with no wildcard pack.

- **Mask by Touch: type a name to take it out of the mask.** The name field
  under the picture now has a sign in front. Click it to switch between **+**
  (add by name) and **−** (take away by name), then type "face" or "hair" and
  press Enter. Typing "-face" takes it away whatever the sign says. Before,
  a typed name was only taken away while Erase was chosen, which nothing on
  the node said.

- **Mask by Touch: Ctrl-click only takes away what you point at.** With a
  sweater picked, a Ctrl-click on the face offered the whole person, and the
  sweater went with it. Now a spot where nothing is picked says so and
  changes nothing.

- **Mask by Touch works on big pictures.** A look at a 3840 pixel picture took
  twice as long as at 2048, and at 8192 pixels it ran a 32 GB graphics card
  out of memory. The node now asks SAM 3 about a copy of at most 2048 pixels
  and brings the answer back to full size. Pictures up to 2048 pixels come
  out exactly as before. On bigger ones a mask's edge can sit a pixel or two
  differently.

- **Mask by Touch no longer fills the queue.** With Image Crop + Rotate + Pad
  or Load Image + Pad wired in, every change to the loader (each step of its
  megapixels, for one) queued one more look at a picture that was already
  replaced. Now only the newest look waits. The button that pauses the
  looking also says **Pause** and **Look on**.

- **New node: FlashVSR Upscale 🆎.** Makes a video larger and sharper with
  the FlashVSR v1.1 model, from 1x to 4x. It needs one model file and no
  other pack: the help page has the download link. A long clip needs no more
  graphics memory than a short one, and a result too large for the free
  memory is made in tiles.
  The new example `FlashVSR Video Upscale (AusBoss)` shows it between Load
  Video and Save Video.

- **Two errors from outside a workflow now say what to do.** When a MiniMax H3
  run stops with `KeyError: 'latent'` because the Muse MiniMax Director pack is
  installed, a message names that pack and says to turn it off. When an older
  ComfyUI cannot read a `w6a8` model file, a message says to update ComfyUI.
  ComfyUI's own error report stays as it is.

- **ComfyUI starts when the pack is installed twice.** A Manager install
  (`custom_nodes/ausboss-nodes`) beside a git clone
  (`custom_nodes/ComfyUI-AusBoss`) stopped ComfyUI while it started. Now one
  copy loads and the other steps aside, and the console says which folder to
  delete. A copy from 2.23.0 or older is the one that loads when it sits
  beside a newer one, so delete the older folder.

- **A Workflow Note popup closes when you click outside it.** Opening an
  info tile (a Tips note, say) showed the full note, and only its Close
  button or Escape put it away. A click on the dark area around it now
  closes it too. Selecting text in the note, or a drag that starts on it,
  keeps it open, and the Edit form still asks before it drops a change.

## 2.23.0 - 2026-11-09

- **Mask by Touch keeps your picks when the picture changes.** Your clicks
  and paint move onto the new picture, in the same places, so an edit before
  the node no longer means picking everything again. On a picture of another
  size they are scaled to fit. A click finds whatever is at that spot now;
  paint stays exactly as painted. For the old way, set **New picture**, under
  More, to **start over**.

- **Workflow Switches: a switch that changes a setting no longer turns its
  node off.** The node it sets keeps running. LoRA choices keep every field
  that differs between them, and the add-choice button shows as soon as a
  node is selected.

- **Mask by Touch clears a stopped run's message once a run works.** When
  a run stopped at the node, its message stayed on the picture after the
  next run from the Run button had worked. It now goes as soon as the new
  result comes in.

- **Video Crop + Rotate + Pad → Clip: the fixed_frames input sits on its own
  row again.** In workflows saved by an earlier release, newer ComfyUI drew
  fixed_frames on top of force_rate, so a link could not be dropped on it.
  Every input the pack moves into the input column now gets its own row.

- **Node colours stay after a save and reload.** A colour picked from the
  right-click menu now survives saving, reloading and pasting. In Nodes 2.0,
  About this node is in the right-click menu, and dragging a node's corner
  snaps to nearby lines (hold Shift to skip the snap).

- **Image Folder shows the right pictures when you change folders.**
  Switching folders or reloading a workflow no longer shows old or mixed-up
  results, a very large folder keeps its newest files, and thumbnails refresh
  when a picture is saved over.

- **Crop for Inpaint keeps the whole soft edge inside the crop.** The blend
  at the seam is now complete. Crops and blend masks can come out slightly
  different from earlier releases for the same inputs.

- **Compare, the preview bar and Save Image no longer show a stale picture.**
  A late reply is ignored once the picture has changed, and Save Image
  forgets its old saved file when the folder changes. Save Image also takes
  bfloat16 and one-channel images, and a blank linked caption writes no
  caption file.

- **Color Match leaves a picture alone when matched to itself.** When the
  reference is the same picture, or the same colours at another size, the
  picture now comes back unchanged instead of shifting colour. Other matches
  can differ from earlier releases by less than one shade step.

- **Krea 2 Outpaint Model Patch no longer reuses an old reference.** On a
  fresh server's first run, its reference cache could hand back a stale
  reference, so the new area came out different from a run without the
  cache. Now both match exactly. Other model patches on the same model also
  apply alongside it.

- **Three example workflow notes now match their graphs.** Krea 2 Rotate +
  Outpaint says its tone match is on, Qwen Image 2.1 Inpaint says its seed is
  fixed, and Qwen Image 2.1 Upscale + Restore says the redraw is at least
  about 2 MP.

- **The pack's own checks are stricter.** They read pyproject.toml properly
  and catch more ways a node could be hidden from the Registry's scanners.
  Nothing changes in your workflows.

## 2.22.0 - 2026-11-07

- **Node cards have a calmer, easier-to-read look.** Number boxes, choices,
  switches, fields and buttons are now one solid gray with no outlines, on a
  dark card. Labels, units and section names are lighter and easier to read,
  and every control in a card row is the same height. The bar above a result
  picture (the picture arrows, the Preview steps and Preview switches, and
  buttons such as AUTO) and the picture's frame match the cards. The colors
  live in one shared file, so the rest of the pack can follow.

- **Mask by Touch 🆎 no longer fills holes unless you ask.** Fill small
  holes, under More, now starts off, so a hole you pick stays a hole. Saved
  workflows keep their setting.

- **H3 Prompt Writer: a swap no longer makes the new person talk to noise.** With
  **Keep the clip's sound** on and no words typed, the writer told H3 the new
  person speaks as in the video whenever the clip's sound was loud, so a train
  or a beat made their mouth move. It now does that only when it hears a real
  voice: half a second or more of clear speech.

- **Mask by Touch shows a changed picture without unplugging it.** When the
  picture coming in changes and the run stops because the picks were made on
  the old one, the new picture now shows on the node, ready to pick from. A
  new reload button beside Undo shows it any time, without running the
  workflow.
- **Save Image and Save Video: the Steps switch is now called Preview steps.** It
  shows the picture or the clip's first frame while it is being made, and "Steps"
  read like a sampler's step count. It works the same, and saved workflows keep
  their setting.

## 2.21.2 - 2026-11-07

- **H3 Prompt Writer reads a plain swap sentence.** "Replace the man in the red
  shirt with @1", "Swap the woman for @1" and similar phrasings now name only the
  person who goes, instead of putting the whole sentence into the prompt.
- **A swapped-in person is there from the first frame.** Swaps with a picture
  always ask for the replacement throughout, with no transition or morph.
- **A text model on H3 Prompt Writer's `clip` input writes the `@1 looks like`
  line in a swap.** It describes the person's hair and face from the picture
  when no line is typed. Without a model on `clip`, nothing changes.
- **Workflow Note tiles start compact in the classic canvas again.** A leftover
  image preview filed under the node's id made the classic canvas grow a new
  tile to hold the picture; notes now stand that preview down.
- **Colored link buttons and pop-out notes keep their tile layout when shared.**
  Callout Tile and Workflow Note Tile save as distinct node types, so an older
  install can report what is missing. Tiles have larger editors and visible
  resize grips, start compact when added, and pop-out notes wrap long code lines.
- **H3 Prompt Writer can change something in a video while keeping its person and sound.**
  The new `keeps_clip_sound` output helps route the source audio. Video edits
  show **From the clip** for their length, and swaps accept an optional
  `@1 looks like ...` line describing the connected replacement.
- **Workflow Switches' Off and On buttons now select the state they name.**
  Pressing the already selected state leaves it unchanged.


## 2.21.1 - 2026-11-06

- **The README release badge stays available when the badge service is down.**
  The badge is served from the repository, shows the current version, and opens
  the latest GitHub Release.

## 2.21.0 - 2026-11-05

- **Crop + Rotate + Pad has clearer controls and steadier previews.** Image
  and video pickers share Inputs and Outputs tabs and a Load button. Video
  previews have a play/pause button, and dragging a locked-length clip stops
  where the full selection still fits. Crop, pad and resize controls share
  the same compact buttons, and warnings no longer move the controls below.
- **Latent Size can show just the sizes recommended for your workflow.**
  Pick the allowed presets in its settings and save them with the workflow.
  Workflows without a custom list keep all their choices.
- **Workflow Notes and Callouts can be compact titles, links and guide tiles.**
  Guides support formatted text, tables, accent colors and model download
  links. YouTube and Discord tiles keep their red and purple choices.
- **Media lists open faster on network shares, and controls load behind
  a web address prefix.** File scans reuse directory information. Frontend
  imports also work when ComfyUI is served under a path such as `/comfy/`.
- **GitHub Releases now follow version updates automatically.** After the
  Registry upload, the publish workflow creates the release with its notes.
  The README release badge uses that release and opens its download page.

- **LoRA Loader supports stacks larger than 64 rows.** Folder adds, templates, and absorbed loaders keep the full stack when you save and reopen a workflow.
- **Workflow Note info tiles show a book for guides and a download arrow for models.** Click the dark tile to open the note. Its icon and left edge use the accent you picked.
- **H3 Prompt Writer swaps two people.** With Swap the person and two person
  pictures, Picture 1 takes the place of the person on the left and Picture 2
  the person on the right. Type who goes to change that, one line each, such
  as `@1 the man in the hat` and `@2 the woman in red`.
- **New node: Load Audio.** Load a sound file and keep only the part you
  want. The node shows the sound as a wave: drag the IN and OUT handles to
  trim it, and press play to hear just that part. Set Max length to the
  longest sound the next step takes, and anything longer shows in red as
  cut off, so you see exactly what comes out before you run.
- **Resizing one node of a selection now resizes them all.** With two or more
  nodes selected, pull the edge or corner of one: nodes stacked in a column
  get its width, nodes side by side in a row get its height, and a grid gets
  both. It works in the classic look and in Nodes 2.0, one Ctrl+Z undoes it,
  and Settings → 🆎 AusBoss → Canvas → Resize together turns it off.
- **Integer 🆎 and Float 🆎 have a big look.** The gear on the node picks it,
  as on Text 🆎: one large number in the middle of the node, for a setting
  you change on every run. The value and what the node sends are the same in
  both looks.
- **New node: H3 Prompt Writer.** Type one line for each thing that happens,
  give each picture and video a job, and it writes the prompt MiniMax H3
  expects, with the width and height to match. For a video with two people,
  type who goes and only that person is swapped. The words light up as you
  type, `@` lists your pictures, and a bar shows each moment on the clip's
  seconds: drag a block to move it, drag its edge to set its time, click an
  edge for a cut. Sound and Music boxes fill H3's own sound and music parts.
- **Crop For Inpaint 🆎 no longer makes an inpainted face come back slightly
  bigger.** Its default Multiple is now 32, so Qwen Image 2.1, Flux and other
  newer models get a size their VAE keeps whole; at 8, the VAE trimmed a few
  pixels and the stitch stretched what was left over the crop. When the crop
  is rescaled, it now takes in a few more pixels of context so the picture is
  scaled the same amount both ways, the way the original Inpaint Crop and
  Stitch nodes do it. Stitch Inpaint 🆎 notes it in the console when a
  trimmed picture comes back. Saved workflows keep their Multiple; set it to
  32 by hand. Thanks to @CognitiveDiffusion for the report (#262).
- **Stitch Inpaint 🆎 Tone match works on pictures with see-through parts.**
  It used to read the colour hidden under the clear parts and tint the new
  area, often yellow. It now reads only what shows (#232).

- **Nodes and groups snap into line while you drag them.** Drag a node, a
  group or a selection near another node or group and it lines up with it:
  left edges, right edges, tops, bottoms or middles. A teal line shows what it
  lines up with, dashed when the middles line up. Resizing a node or a group
  by a corner lines that edge up the same way. Hold Shift while you drag to
  place it without lining up; ComfyUI then snaps it to its grid as usual. Turn
  it off under Settings → 🆎 AusBoss → Canvas. In the Nodes 2.0 look, resizing
  a node does not snap yet. If another pack's snapping is on, AusBoss leaves
  the dragging to it.

- **Line up nodes and groups from the selection toolbar.** Select two or more
  nodes or groups and a Line up button pops out a small panel: line up edges or
  middles, give them one width or height, or space them evenly. Each tool is
  also a command, so it can get a key. Turn the button off under Settings →
  🆎 AusBoss → Canvas.

- **Stitch Inpaint 🆎 can put a hand crop back on your whole picture.** Crop
  in Image Crop + Rotate + Pad 🆎, edit the crop, and set **Paste onto** to
  original in Stitch Inpaint's gear menu. You get your full picture back with
  only the edit changed. It works with Resize and a turned crop too. The
  default stays crop, so saved workflows run as before. Thanks to
  @nickllnickll for the idea.
- **Workflow Switches 🆎 + Choice saves how a node is set under a name.** Set
  a node, press + Choice and name it. Set it another way and press it again.
  The card turns into one pill, and picking a choice puts the node back. Two
  named choices used to take about 20 clicks through a menu and Settings. Now
  they take 5. A choice can also switch off the nodes only it needs, so a
  model missing from the branch you didn't pick won't stop the run. Switches
  you already made work as before.
- **Node names and descriptions in Chinese.** Switch ComfyUI's language to
  中文 and every AusBoss node shows its name, description and input and
  output names in Chinese. The cards on the nodes and the help pages stay in
  English for now. Thanks to @ne7359 for asking.
- **Workflow Switches 🆎 has a guide for AI agents.** Point an agent at
  `js/docs/agents/workflow_switches.md` in the pack's folder and it can add
  switches to a workflow for you.

## 2.20.5 - 2026-10-31

- **LaMa Inpaint 🆎 only opens known copies of its model.** A LaMa model file
  can run code when it opens, so the node now checks the file first. The
  `big-lama.pt` linked on its help page and the one from fashn-ai/LaMa on
  Hugging Face both work, under any name. Any other file stops the run with a
  message and is never loaded.
- **Frame Interpolate 🆎 errors no longer show folders on the server.** The
  message names the file, and the folder goes to the server console.
- **Image Folder 🆎 "start over" now keeps going.** With one per run and next,
  the pictures repeat in order. Before, after the last picture every run
  loaded picture 1. Fixed by @MarxMitX.
- **Workflow Switches 🆎 One at a time now holds from the start.** A new
  switch came on beside the others, and turning the setting on left every
  row on. Now a new switch starts off while another row is on, and turning
  the setting on keeps the top row on.

## 2.20.4 - 2026-10-30

- **Workflow Switches 🆎 explain "empty".** Hover over the word and the card
  says what happened: none of that switch's nodes are in this workflow. A
  workflow pasted and saved on an older version stays that way after an
  update, so the card says to open the original file again, or to add nodes
  from the switch's menu.

## 2.20.3 - 2026-10-29

- **Workflow Switches 🆎 keep working after a copy and paste.** A whole
  workflow pasted into a new tab showed "empty" next to every switch, and
  the switches could not be turned on. A card copied together with its
  nodes and groups now switches the copies. The same goes for duplicating,
  Alt + drag, and dragging a saved workflow onto the canvas. A Callout 🆎
  copied with what its links point at links to the copies too.

## 2.20.2 - 2026-10-27

- **Save Image 🆎 shows a run more clearly.** While the models load, an
  empty picture area says the run is going, instead of asking you to run
  the workflow. With the steps switch on, the last step stays up until the
  saved picture has loaded, so the picture no longer blinks out at the
  end. During an upscale in tiles it keeps the whole picture and says
  "upscaling in tiles", instead of showing each tile as if it were the
  picture. Step Preview 🆎 and Save Video 🆎 do the same with tiles.

## 2.20.1 - 2026-10-26

- **Crop For Inpaint 🆎 and Stitch Inpaint 🆎 keep a picture's see-through
  parts.** A cut-out goes through an inpaint with its clear background
  still clear. Before, Stitch Inpaint stopped with a channel error when the
  model sent back colour only.

- **Image Compare A/B 🆎 shows and keeps see-through parts.** They show
  over a checkerboard. In Erase, rubbing the top picture away brings back
  the clear parts of the one underneath, and the saved PNG and PSD keep
  them.

- **Mask by Touch 🆎 says when the picks were made on another picture.**
  When the picture coming into the node changed after you picked, the run
  stopped with "nothing is picked yet" while the picks still showed on the
  node. It now says the picks were made on another picture, so you know to
  pick again on the new one.

## 2.20.0 - 2026-10-25

- **New: Step Preview 🆎 shows the picture while it is being made, with a
  Stop button.** Watch each sampling step and stop a run that is going
  wrong after the first few steps, instead of waiting for the end. The node
  needs no wires: it shows whichever sampler is working, swaps the blurry
  last step for the finished picture once it is saved, and has **STOP ALL**
  for a full queue. A workflow with it asks ComfyUI for step pictures for
  that run, unless you chose a preview method yourself.

- **Save Image 🆎 and Save Video 🆎 can show the steps too.** A new
  **steps** switch, off by default, shows the picture being made where the
  saved one goes, with a **STOP** button. Workflows saved before keep it
  off and look and run as they did.

## 2.19.2 - 2026-10-25

- **LoRA Loader 🆎 says why a Civitai lookup failed.** The button still
  reads **Civitai lookup failed**, and a message now gives the reason. When
  the browser cannot reach civitai.com at all, it names the usual causes: a
  firewall, a VPN, or ComfyUI started with `--disable-api-nodes`.

## 2.19.1 - 2026-10-24

- **LoRA Loader 🆎 saves the LoRA's picture from Civitai, no add-on
  needed.** **Fetch Civitai info** now also saves the LoRA's first picture
  next to the file, so hovering the LoRA shows it. Pictures Civitai rates R
  or above are skipped unless you pick **any** under the gear menu's
  **Civitai picture** option, and a picture you already have is never
  replaced. The separate LoRA Previews add-on from 2.19.0 is no longer
  needed.

## 2.19.0 - 2026-10-24

- **LoRA Loader 🆎 can add several LoRAs at once.** In the **+ LoRA** list,
  tick the box beside each file you want (or Ctrl-click its name; Shift-click
  ticks a whole run), then click **Add N LoRAs** or press Enter. Ticks stay while you search, and
  files already in the stack are marked "in stack". One click on a file
  still adds just that file, and a folder name still adds the whole folder.

- **LoRA Loader 🆎 has groups.** Right-click a row and choose **Group this
  LoRA**, or Ctrl-click several rows first and group them together. A group
  gets a header with its own switch, a fold arrow that hides its rows and
  shortens the node, and a name you can double-click to change. Turning a
  group off stops all its LoRAs, and each one keeps its own switch for when
  the group comes back on. Drag rows in and out by their grip, or drag the
  whole group by its header. The stack still runs top to bottom as shown.

- **LoRA Loader 🆎 can show a LoRA's Civitai picture with the new LoRA
  Previews add-on.** Install the add-on
  ([ComfyUI-AusBoss-LoRA-Previews](https://github.com/ausboss/ComfyUI-AusBoss-LoRA-Previews#install)) and **Fetch Civitai info**
  also saves the LoRA's preview picture next to the file, so hovering the LoRA
  shows it. The pack itself still downloads nothing; the info card links to
  the add-on when a LoRA has Civitai info but no picture.

- **Workflow Switches 🆎 can turn a LoRA Loader group on and off.** Save a
  switch once with the group on and once with it off. The group's header
  shows a lock, and the LoRAs inside stay yours to turn on and off one by
  one.

- **Workflow Note 🆎 shows the whole hint under each model file.** The short
  line under a file name ("optional: the full-size file...", "for 4 steps:
  ...") was cut off with "…" when it was longer than the card. It now wraps
  onto a second line, and the note grows to fit, so nothing scrolls.

- **Load Image + Pad 🆎 and the other loaders run alongside packs that
  change how ComfyUI checks nodes.** With some other custom node packs
  installed, a run stopped before it started with "unexpected keyword
  argument 'pad_left'". The nodes that check their inputs before a run
  (Load Image + Pad, Image Crop + Rotate + Pad, Load Video, the video crop
  nodes, LoRA Loader, Save Image, Image Folder, LaMa Inpaint and Stitch
  Inpaint) now ignore the extra values those packs pass along. Nothing
  changes on a ComfyUI without them.

## 2.18.1 - 2026-10-21

- **A picture from the Assets panel loads when dropped on a node's picture
  in the classic view.** Dragging a picture's card from ComfyUI's Assets
  panel onto a loader such as Image Crop + Rotate + Pad 🆎 worked only on the
  node's title bar; dropped on the picture or the controls, it did nothing.
  It now loads wherever it lands on the node, as it already did in Nodes 2.0.

## 2.18.0 - 2026-10-21

- **Image Crop + Rotate + Pad 🆎, Load Image + Pad 🆎 and Load Video 🆎 load
  files ComfyUI made, as core Load Image does.** A generated picture named
  the way ComfyUI names it, such as `photo.png [output]`, stopped the run with
  "A node rejected one or more input values" and "outside ComfyUI's input
  folder". These loaders now read a file from ComfyUI's input, output or temp
  folder by that name, and the picture on the node shows it too. A whole
  path, or a name that climbs out of those folders, is still refused, and the
  message says to pick the file from the node's list or upload it.
- **Mask by Touch 🆎: a text wire no longer plugs into it by mistake.**
  Dragging a text wire over the node, from a Text node for example, lit a
  hidden plug at the top edge of its settings. Letting go wired the text in
  place of what you picked on the picture, so the next run ignored your
  picks. The two values the picture keeps for itself no longer take a wire.
  Saved workflows open as before, with your picks.
- **Image Folder 🆎: a second text wire no longer plugs into the ticked
  pictures.** With Folder already wired, dragging another text wire over the
  node lit the same hidden plug and wired the text in place of the pictures
  you ticked. The ticked list no longer takes a wire; Folder still does.
- **Image Compare A/B 🆎 passes on image_b too.** The node has a second
  output, `image_b`: the B picture, untouched, often the edited one. Wire it
  on when B is the picture you want to keep, and the Compare can sit on that
  wire as well. `image_a` stays the first output, so saved workflows keep
  their wires.

## 2.17.0 - 2026-10-19

- **Layout Boxes 🆎 boxes can be turned, to replace words at a slant.**
  Choose a box and drag the round handle over its top edge, or type the
  angle in **Turn** under the canvas. Hold Shift to turn in steps of 5
  degrees; **0°**, or a double-click on the handle, makes the box level
  again. The box's tag shows the angle, such as "1 text 25°". The `mask`
  output follows the turned box, so only the slanted words are drawn again.
  A turned text box tells the model its slant in its description ("tilted
  about 25 degrees, running downhill to the right"), so you do not have to
  type it. `bboxes` and `elements` only know straight boxes, so they get the
  straight box around a turned one. Boxes that are not turned give exactly
  what they gave before.

## 2.16.1 - 2026-10-19

- **Layout Boxes 🆎 moves a box one pixel at a time.** The arrow keys now
  move the chosen box one pixel, or ten with Shift, whether the grid is on or
  off. Before, they moved it a whole grid cell of 32 pixels, so on a small
  picture a box had few places to go. Over a picture on `background` the grid
  now starts off, so a box you drag stays where you drop it; click **Grid** to
  turn it on, and the node keeps your choice. An empty canvas has the grid as
  before. To leave the grid for one drag, hold Ctrl (or Alt) while you drag.
- **Layout Boxes 🆎 keeps its handles and labels small when you zoom in.** The
  handles, the box numbers and the outlines keep one size on your screen at
  any zoom, so a zoomed-in box is no longer covered by them. A box's number
  now sits just outside its top-left corner, and a box too small for eight
  handles keeps its corners. Over a picture the boxes are see-through and
  show no words, so you can read the old words under a box.
- **Layout Boxes 🆎 shows what each box is.** Each box's tag says its number
  and its type, such as "1 text" or "2 object", and so do the new chips under
  the canvas: click a chip to choose that box. The type now reads "Box 1 is
  object | text", so it is clear it changes the chosen box. When a box with
  words becomes an object box, a line says the words are kept for when you
  switch back to text: an object box does not write them.
- **Layout Boxes 🆎 has a gear for the grid size.** Pick Auto (as before), 8,
  16, 32 or 64 pixels. The node keeps it; the Grid button still turns the
  grid on and off.
- **Layout Boxes 🆎 no longer stretches the picture when width and height are
  wired.** With width and height wired from Latent Size, the picture on
  `background` was drawn on the node in their shape, while the mask is made
  on the picture itself. Now the canvas is the picture at its own size and
  shape, and the size above it says where it comes from: picture, or wired.

## 2.16.0 - 2026-10-19

- **Layout Boxes 🆎 has a `mask` output, to change only what is inside the
  boxes.** The mask is white inside every box and black elsewhere, at the size
  of the picture on `background`. Load a picture, draw a box over the words on
  a sign, type the new words, and wire the mask into an inpaint chain: the
  words change and the rest of the picture stays as it was. The output comes
  after the other three, so saved workflows keep their wires.

## 2.15.0 - 2026-10-19

- **New: Layout Boxes 🆎** (Utility). Draw boxes on a canvas and say what goes
  in each one: a thing, or words to write in the picture. Wire its `elements`
  to MOSS-Image Layout Prompt and the picture puts each thing where its box is.
  It gives what ComfyUI's own Create Bounding Boxes gives, from the same boxes
  and in the same order, so it can take that node's place, and its canvas also
  works in the classic node look, where Create Bounding Boxes shows only "Node
  2.0 only". Drag to draw a box, drag it to move it, drag its handles to size
  it. Under the canvas each box gets object or text, its words and up to five
  colors. A picture on `background` shows under the boxes and sets the canvas
  size, `width` and `height` can come from Latent Size, and boxes on the
  `bboxes` wire fill the canvas when the workflow runs. Grid, ready-made
  Layouts, Delete, the arrow keys and Ctrl + D are there too.

## 2.14.1 - 2026-10-18

- **Workflow Switches 🆎 keeps the strength you give a LoRA row.** A switch
  that turns LoRA Loader rows on and off also put each row's strength back
  to the one it was saved with, usually 1. Turn a row down to 0.6 and the
  card read "changed" (in a pill, the choice went amber and read "only
  partly on"), and the next click set the row back to 1. Now a switch only
  turns the row on and off: your strength and trigger words stay, and the
  card reads on or off as it should. A switch still sets a strength when you
  saved that row with one strength for on and another for off.

## 2.14.0 - 2026-10-18

- **Image Compare A/B 🆎: Align lines B up with A in Erase.** Edit models
  often draw the picture a few pixels to the side or a little zoomed in, so
  the edges of your paint show a step. The new **ALIGN** button in Erase's
  tool row moves B back over A, and Save and Copy use the lined-up B. Click
  it again to go back to B as it came. It measures the way Realign to
  Source does.
- **Tiled Upscale Stitch 🆎 works with a list of pictures (#205).** Give
  Tiled Upscale a list of pictures, such as a folder of images, and Stitch
  now gives back one finished picture for each, in the same order. Before,
  it stopped with "got 12 tiles and the stitcher has 4". No loop is needed:
  the nodes after Stitch run once per picture.
- **Image Compare A/B 🆎 and Save Image 🆎: step through several pictures
  (#204).** When a run brings more than one picture, such as a folder of
  images, arrows (‹ 2 / 5 ›) appear on the node. Click them to see each one.
  Compare steps through the pairs, A and B together, and Erase saves the
  pair you are looking at. Mask Refine, Mask by Name, LaMa Inpaint and
  Select Frame get the same arrows. A single picture looks as it did.
- **Run Timer 🆎: Mask by Touch looking at a picture no longer counts as a
  run.** When the pointer rests on a new picture, Mask by Touch looks at it
  with a small run of its own, so things light up before you click. The
  timer used to start for that look and could show its time as if it were
  your run. Now it times only runs of the workflow. The node runtime badges
  (Settings → 🆎 AusBoss → Chrome) also keep your last run's times.
- **LoRA Loader 🆎: show the rows on the face of a subgraph box.** When the
  loader sits inside a subgraph, its gear has a new first item, **Rows on
  the box**. Press **Show** and the rows appear on the box itself, where you
  switch LoRAs on and off and change strengths without opening it. Each copy
  of the box keeps its own rows, and Workflow Switches can set them: select
  the box and save its on and off. Inside, the loader says where its rows are
  set and shows the rows of the box you came in through. **Take back** puts
  the rows inside the loader again.
- **LoRA Loader 🆎: a lock on rows a switch sets.** A row that a Workflow
  Switches switch turns on or off shows a lock in place of its drag handle,
  and hovering it names the switch. Click the lock to take the row over: the
  switch forgets that row and leaves it alone, and keeps everything else it
  does.

## 2.13.0 - 2026-10-14

- **Text 🆎: a big look for a word or two you want to see at a glance.**
  Click the small gear at the top right of the box and pick **big**: the
  text shows in large letters in the middle of the box, which is easy to
  spot when a small Text node next to each picture holds one or two words
  such as "jacket" or "white tank top". The box starts at about two lines
  and grows when you drag the node taller; longer text scrolls. Each node
  keeps its own look and saves it with the workflow. **normal**, the usual
  text box, stays the default, and workflows you have open as before, with
  the gear beside the box. The look is not an input, so what the node sends
  does not change.

## 2.12.3 - 2026-10-14

- **Image Compare A/B 🆎: Erase keeps the node's size.** Picking Erase no
  longer makes the node bigger, so it never covers the nodes beside it. On
  a narrow node the tool rows wrap onto a second line and the picture gets
  a little shorter instead. A node that 2.12.1 made bigger still gets its
  size back when you leave Erase.
- **Image Compare A/B 🆎: Copy puts the mix on the clipboard.** A new
  **Copy** button beside Save copies the mix at full size, to paste into an
  editor or a chat without saving a file. Browsers allow this when ComfyUI
  is opened as localhost or over https.

## 2.12.2 - 2026-10-14

- **A smaller download: this changelog stays on GitHub.** The installed
  pack no longer carries CHANGELOG.md. Each version's notes still show on
  the Registry, and the whole list is in the repository. The nodes are the
  same as in 2.12.1.

## 2.12.1 - 2026-10-14

- **Image Compare A/B 🆎: leaving Erase gives the node its size back.**
  Erase makes a small node bigger so its tools fit. Going back to Slide, A
  or B now returns the node to the size it had before, unless you resized
  it while erasing.
- **Qwen Image 2.1 Inpaint example: its note says Paint, the button's name
  since 2.12.0.** It still said Draw. The note and the YouTube box now link
  the video that walks through this workflow.

## 2.12.0 - 2026-10-14

- **Mask by Touch 🆎: fix the mask with a brush, without a pile of chips.**
  The switch above the picture now has three tools: **Pick** takes whole
  things as before, **Paint** adds to the mask and **Erase** rubs it out,
  exactly as you paint. Hold **Ctrl**, or use the right mouse button, for
  the opposite while you hold it. The brush has a **Size** and a **Soft**
  edge, set the same way as Image Compare A/B's: **[** and **]**, Shift with
  them, or hold Alt and the right mouse button and drag. Paint that touches
  a pick joins its chip, and loose paint shares one **paint** chip. Erasing
  makes no chip, and erasing or Ctrl-clicking where nothing is picked does
  nothing at all. Ctrl-click a thing you picked to un-pick it; a part taken
  out of a bigger pick keeps a chip whose cross brings it back. Click a chip
  to select it, and what you paint joins it; **+ new** starts a separate
  area. Chips wrap onto more rows instead of running off the node. **W**,
  **B** and **E** pick the tool, as in Photoshop, and the brush shows under
  the pointer as it will paint, soft edge and all. While the node looks at
  the picture, a small button under it shows how far along it is and pauses
  it, so you can go on with what is already lit; nothing covers the
  picture any more. The looking also starts when the pointer rests on the
  picture behind Reroute nodes and the pack's own loaders. Workflows you have keep working as they
  are.
- **Mask by Touch 🆎: no "Prompt has no outputs" message while the node
  is switched off.** A workflow that switches Mask by Touch off, for
  example to find a thing by its name instead, showed that red message
  when a new picture was loaded: the node still asked ComfyUI to look at
  the picture, and ComfyUI leaves a switched-off node out of every run.
  Now it asks for nothing while it is bypassed or muted, by hand, by a
  Workflow Switches card, or inside a box that is. When it is on again,
  the picture is looked at as soon as the pointer comes to it.
- **Image Compare A/B 🆎: Erase mixes the two pictures by hand.** The
  mode buttons are now one switch, **Slide | A | B | Erase**, whose marker
  slides to your choice. In **Erase** one picture is on top; paint on it
  and it rubs away, so the other shows through. **Restore**, Ctrl or the
  right mouse button paints it back. Set the brush's size and how soft its
  edge is, and pick which picture is on top. The brush shows around the
  pointer in teal, soft edge and all, and it takes Photoshop's keys: **E**
  erases and **B** paints back, **[** and **]** for the size, Shift with
  them for the edge, or hold Alt and the right mouse button and drag. **Save**, at the bottom right, writes
  the mix to the output folder as a PNG without running anything again.
  Type a **Name** for the files, or wire one into the new optional
  **filename** input. With **PSD** on, Save also writes one PSD that holds
  both pictures as layers, with your paint as a layer mask on the top one,
  for Photoshop, GIMP or another editor that reads PSD files, and the mask
  as its own PNG. Slide is still what the node opens on, and workflows you
  have keep working as they are; the node is one input socket taller.
- **Crop + Rotate + Pad (image and both video nodes): the amber note under
  the size keeps still while you drag.** With Resize on, the note that says
  how much the rounding stretches the picture (`1.3% wider: each side rounds
  to 32 px`) came and went every few pixels of a drag, and each time the
  picture area and the controls under it jumped. Now no note appears or
  changes while you drag a handle or a number. A note the drag makes untrue
  goes away, and the note for the new size comes once, a moment after you
  let go. Its row stays on the node whenever Resize is on, so nothing under
  it moves; a node at its smallest height is one line taller for it. The
  size line above it no longer wraps in and out mid-drag, and the full
  editor's size box and status panel wait the same way.
- **Workflow Switches 🆎: a card can show its switches as one pill, where
  one is always picked.** It is for choices, such as masking by words or by
  a click. In the card's Settings, set **One at a time** to on and the new
  **Show as** to **one pill**. Each switch is then a part of one pill, the
  one in use is filled, and a click on another one changes to it. A click on
  the filled one does nothing, so nobody switches them all off or two on.
  Up to four short names sit side by side. More choices, or long names,
  show as a list to pick from, and the card gets wider when the names need
  the room. A workflow saved with none or several on shows that as it is,
  with an amber edge, and one click settles it. The cards you have look and
  work as before: rows are still what a card opens with.

## 2.11.2 - 2026-10-13

- **Video Crop + Rotate + Pad (Frame and Clip): pick a rendered video from
  a list.** The second source tab was **Server file**, a box where you
  typed the whole path of a video on the server. It is now **Outputs**: a
  list of the videos in ComfyUI's output folder, newest first, with the
  same preview under the pointer as the Uploads list. Nothing is typed. A
  video you just rendered is in the list as soon as you open it. A workflow
  saved with a typed path asks you to pick the video once more. Why: anyone
  who can reach a ComfyUI server can fill that box, so it should not take
  a whole path at all, even with the check that kept it inside ComfyUI's
  folders.
- **LoRA Loader 🆎: a LoRA's preview picture is sent as a small copy.** The
  hover picture and the info card looked up the picture beside the LoRA and
  sent that file as it was. They now get a small JPEG made from it, so no
  route of the pack sends a picture, video or model file as it is on the
  disk. An animated preview shows its first frame.
- **Error messages from the pack's routes never show a folder on the
  server.** A video that could not be decoded could come back with the
  full path of ComfyUI's input folder in the message. Such a message is
  now replaced by a plain one.
- **LoRA Loader 🆎: a file that is not a LoRA is named in plain words.**
  A row that held a Draw Things copy of a LoRA, a web page saved by a
  failed download or an empty file stopped the run with a long PyTorch
  message that never said which file was wrong. The error now names the
  file, says what it is and what to pick instead, and it comes before any
  model loads.
- **Image Crop + Rotate + Pad, Load Image + Pad: no false "Missing Inputs"
  after the MaskEditor.** Paint on a picture in ComfyUI's MaskEditor, save,
  then take the node out of bypass or switch it back on with Workflow
  Switches: ComfyUI said a required media input had no file selected, with
  the picture right there on the node. The run still worked. The saved
  picture is now added to the node's list as soon as the node shows it, so
  the check finds it. Load Image + Pad also shows the saved picture now,
  where it used to keep the old one until you picked it again.

## 2.11.1 - 2026-10-12

- **New example: Qwen Image 2.1 Inpaint.** Click a thing in your picture
  on Mask by Touch, say what to change, and Qwen repaints only that part.
  Everything outside it stays your own picture. A Fast switch runs it in
  8 steps with the Viggle Turbo LoRA. It is the same workflow as on its
  page, for people who get their workflows from the pack.
- **Mask by Touch 🆎: a click on a lit thing always takes it.** While the
  node was still looking at a picture, a thing could light up under the
  pointer and a click on it only left a dot: the click was held back unless
  the node was already sure of the thing's name. Three clicks left three
  dots, which became three picks at once when the look was done. Now what
  is lit is taken by a click, at once, also while the node is still
  looking. The picture says **Looking at the picture…** in its corner, with
  how far along it is. A click where nothing is lit yet still waits for
  the look, one click at a time, and the picture says **Your click is in**.
- **LoRA Loader: a trigger with a comma in it switches on and off.** Some
  LoRAs list a whole sentence as their trigger. Clicking it in a row's info
  card added it to the row, but it did not light up, and a second click
  added it again instead of taking it out. It now lights up, and a second
  click removes it. A row that already holds the sentence twice is cleared
  with one click.
- **Image Compare A/B: no thin line of the other picture down the edge.**
  At some node widths and zoom levels a line of the picture that was not
  on show ran down the right edge of the one that was. It stood out when
  one side was a padded canvas: its grey showed beside the result. Only
  the node's view had it, never the saved picture. The picture that is
  not on show is no longer drawn.

## 2.11.0 - 2026-10-12

- **New: Mask by Touch 🆎** (Mask). Click a thing on the picture and get
  its mask. The picture is on the node: moving over it lights up what a
  click would take and names it, the jacket and not the whole person, and
  a click picks it. When a click could mean more than one thing, two
  arrows beside the name swap the pick for the next thing at that spot.
  Subject picks the picture's main subject in one click, and Background
  everything else. Pick | Draw switches to a plain brush for an area you
  paint yourself. + and - add or take away, and Undo takes a pick back.
  Every pick has a chip under the picture: its cross takes the pick away,
  a click on its name opens it so the arrows can swap it, "all" on a named
  pick takes every thing of that name, and a field takes a name you type.
  Fine edges is for hair and fur: the outline of the subject is followed
  strand by strand, background seen between the strands goes, and the
  cut-out loses the colour of the old background. Grow, Soften, Smooth and Fill small holes show on the picture
  as you change them, and the eye beside Undo and Clear hides everything
  else to show the result, as a cut-out or as the mask. Invert keeps
  everything but the picks. It returns the mask, the picked area cut out on
  a see-through background, and the names of what was picked. The search
  is ComfyUI's own SAM 3: wire `model` and `clip` from a Load Checkpoint
  that loads the SAM 3 file. Subject, Background and Fine edges use
  ComfyUI's own background-removal model (`birefnet.safetensors`, ComfyUI
  0.21 or newer); the help page says where to get it.
  With a Load Image, or the pack's own Image Crop + Rotate + Pad or Load
  Image + Pad, wired straight in, the picture shows on the node by itself
  once you choose a file; with anything else before it, one press on Show
  picture brings it up.
- **A Workflow Switches row can run one part and switch another off.** Until
  now a row only turned its own nodes off and on. Give it an off side, nodes
  that run only while the row is off, and one click does both. For example,
  an edit takes its size from the picture, so with "Edit a picture" on,
  "Your picture" runs and "Latent Size" is switched off; with it off, it is
  the other way round. Select the nodes, open the row's three dots and pick
  "The 1 selected runs only while this is off". "Take the 1 selected off that
  side" undoes it. One at a time and Switch everything on and off follow each
  row's off side. A small sign of two arrows beside the label shows which
  rows have one, and the frame button brings both sides into view. A workflow
  saved before this works as it did.
- **Callout 🆎: links.** Words in a note can be a link. Select them, press
  the new **Link** button and paste an address, or paste the address
  straight over them: a click later opens that page in a new tab. Click a
  node or a group on the canvas first and the words bring it into view
  instead, and an arrow can now point at a group as well as a node. A note
  that is nothing but one link is a big button for it. Only `http` and
  `https` addresses become links.
- **Callout 🆎: small print under a line.** Put the caret on a line and press
  the new **Small** button while you edit, and that line is drawn small
  under the line above it. A note can carry a first line big enough to read
  from far out and the details beside it. In the text it is a line that
  starts with six `#`. Notes written before look the same, and an older
  version of the pack shows a note with small print with every line at one
  size.
- **Float 🆎 and Integer 🆎 take the limits of what they are wired to.** A
  Float wired to a sampler's denoise now stops at 1, the way ComfyUI's own
  Primitive node does: type 1.5 and you get 1. The card shows the limits
  beside the value (0–1). It works through a Reroute and into a box, and an
  unwired box takes any number as before. A new box also takes the value
  of the first setting it is wired to, so wiring it up changes nothing
  until you move it.
- **Float 🆎 shows only the decimals it needs.** The box read 1.000 whatever
  it was used for. It now shows the decimals its steps reach (1.00 wired to
  denoise, 8.0 wired to CFG) and one more only for a value that uses it,
  such as a typed 0.855.
- **Integer 🆎 holds numbers as big as a seed.** It stopped at
  2,147,483,647, which most seeds are above.
- **Every number box takes a sum.** Click a number, type `1024*1.5` or
  `(1920-64)/2` and press Enter, as in ComfyUI's own number boxes. It takes
  + - * / %, brackets and a sign in front of a number.
- **Show Text 🆎 takes any wire.** It showed text only. Wire a whole number,
  a number with decimals, an on/off value or a list into it and it shows
  that too. Text still passes through unchanged; a number comes out as
  text, so the node also turns a number into text. A picture or a latent
  is shown by its size.
- **Save Image 🆎 takes name tokens.** `%date:yyyy-MM-dd%`, `%width%`,
  `%height%`, `%KSampler.seed%` and the time tokens (`%year%`, `%month%`,
  `%day%`, `%hour%`, `%minute%`, `%second%`) work in the file name, as in
  ComfyUI's own Save Image, and a token can name a folder. The path preview
  shows what they will be. Save Video 🆎 already took them.
- **Ctrl + Up and Ctrl + Down change a word's weight in the pack's prompt
  boxes.** In Text 🆎 and Krea 2 Encode 🆎 the keys did nothing. They now
  write `(red hair:1.1)` around the word the caret is in, or the words you
  selected, as in ComfyUI's own prompt boxes.
- **Image Size 🆎 shows what it measured.** After a run each output shows
  its number, such as `width: 1024`, so you can read a picture's size
  without wiring anything to it. The node stays the size it was.
- **LoRA Loader: add a whole folder from + LoRA.** Files are grouped by
  folder in the picker. Click a file to add one, or a folder name to add
  all its LoRAs, including nested folders. Separate arrows collapse and
  expand folders, and the picker remembers your folded view. Search reveals
  matching files without changing that view. Existing files are skipped and
  existing rows keep their settings. The selection is one undo step; if
  it would exceed 64 rows, nothing is added and a message explains why.
- **LoRA Loader: browse and edit rows with the keyboard.** Tab to a row,
  then use Up/Down to reach other rows or + LoRA, Enter to pick a file,
  Space to switch a row off/on, and Left/Right to adjust strength. Shift
  uses a smaller step. Typing and ComfyUI shortcuts keep their usual keys.
- **LoRA Loader: Remove this LoRA is red too.** The single-row action is
  easier to spot beside the separate, confirmed Delete all action.
- **Crop + Rotate + Pad nodes: Resize keeps the edge of your picture
  clean.** With Resize on, the padded canvas was resized as one picture,
  which mixed a little fill into the picture along every padded edge and
  left the mask there part on, part off. With stitch blend 0 that showed
  as a faint line along the seam, and a band only a pixel or two wide
  could come out as a line of its own. Now your picture is resized by
  itself and the fill is put around it afterwards. The edge is one clean
  step, each band is a whole number of pixels wide, and the output size
  is the same as before. The picture itself can sit up to half a pixel
  from where it did. Nothing changes with Resize off or with no padding.
- **Image Crop + Rotate + Pad and the two Video Crop + Rotate + Pad nodes: no
  more thin line on an edge you did not pad.** With **Divisible by** above 1,
  the few pixels needed to reach the number were always added as fill on the
  right and bottom, even where you had not padded. With Resize on, that strip
  blurred into the picture's last column or row and the stitched result kept
  it as a light or dark line. Now those pixels join a side you padded, and a
  side with no padding is trimmed by a few pixels instead, as Load Image +
  Pad does. With no padding at all the size now rounds down instead of up:
  1000×750 at 64 gives 960×704, not 1024×768. The picture on the node, the
  size line and the editor show the same. Saved workflows load as before.
- **Crop + Rotate + Pad editor: Show blend no longer tints an edge you did
  not pad.** With **Show blend** on, a teal band could run along the bottom
  or the right edge of the picture where there was no padding, as if the
  generation took over there. It never did: the run kept that edge as it
  was, and only the preview was wrong. The preview now shows a blend only
  where the run has one. The same for both Video Crop + Rotate + Pad nodes.

## 2.10.1 - 2026-10-09

- **The mouse wheel zooms the graph everywhere on a node again.** Over a
  preview picture, the text of a Callout or the edge of a card, the wheel
  did nothing: you had to move the pointer off the node to zoom. Dragging
  with the middle button to move the graph was blocked in the same spots.
  It happened in the classic node view only, on 33 of the pack's 41 nodes.
  Both now work over the whole node.

## 2.10.0 - 2026-10-09

- **Workflow Switches keeps hold of a LoRA row whose file is in a subfolder.**
  A switch that turns a LoRA Loader row on and off lost that row once
  Refresh, or the loader's re-check button, had given the row the folder its
  file is in. From then on the switch left the row as it was and its card
  read "changed". It now knows a row by its file name, whatever folder is in
  front of it.
- **Image Crop + Rotate + Pad: keep your picture under a painted mask.**
  A part you paint in the MaskEditor was always handed on as flat fill. A
  new **Painted area** switch, in the editor's Inpaint & Stitch section,
  can keep your picture there instead: the mask still marks the painted
  part, and the picture under it stays. Use it when a later step needs what
  was there, like an inpaint with denoise under 1. It starts on fill, so
  saved workflows run as before.
- **Krea 2 Inpaint Masked example: Denoise works.** Lowering denoise used
  to leave a flat gray patch where you painted. The example now starts from
  your picture, and a new **Denoise** box sits under your request: 1
  replaces the painted area, around 0.7 the new thing keeps the old shape,
  and at 0.5 and under it stays close to what was there. At 1 the result is
  the same as before.
- **Image Compare A/B shows the result when a run finishes.** With the
  slider on, the node stayed on whichever picture the pointer last left
  over, so a new result could finish behind the picture you started from.
  It now shows the result after every run and each time the pointer moves
  away. The result is B, the "after" picture, or A when your graph makes A
  out of B's picture, which is how the example workflows are wired. The A
  and B buttons still hold one picture. Settings → AusBoss → Image Compare
  → Rest on the result brings the earlier behaviour back.
- **Tiled Upscale: the report says when your picture is made smaller.**
  Asking for fewer megapixels than the picture has printed "close to the
  picture's own size, ask for more", which is wrong when the picture is
  being shrunk. It now says the picture is made smaller first. The help
  page says when that is the right thing to do: a big photo that is noisy
  or soft does better set to 2 megapixels first, then taken up from that
  result.

## 2.9.0 - 2026-10-06

- **New: Tiled Upscale 🆎 and Tiled Upscale Stitch 🆎** (Image). Take a
  picture past the size a model can redraw in one go. Tiled Upscale has one
  control to set, Megapixels, in half steps: the size of the finished
  picture. A picture that fits in one tile stays whole, a bigger one is cut
  into the fewest tiles that fit, and a small picture is not redrawn far
  past the detail it has. Send the tiles through your sampler and into
  Tiled Upscale Stitch, which blends the joins, keeps each tile's colors on
  your picture's and brings the result to the size you asked for. Grain and
  color noise in an old photo do not push the colors. Any model can sit
  between the two. Tile size, overlap, the grid multiple and the redraw
  limit are under More, an upscale model can be plugged in, and a report
  output says what was done with your picture.
- **Nodes 2.0: a Callout keeps the size you give it.** In the Nodes 2.0
  look, a Callout could not be made shorter than its own text. A note made
  in the classic look was drawn taller after a switch to Nodes 2.0 (one
  saved 888 x 122 came out 20 px taller), a note you dragged taller would
  not come back down, and one dragged narrow grew to about 690 px tall. The
  note now keeps its size and the text is fitted to it, as in the classic
  look. The classic look is unchanged. Good to know: Nodes 2.0 shows the
  AusBoss badge in its own row under the note, so a note of the same size
  has about 20 px less room for text there, and the text can come out
  smaller than in the classic look.

## 2.8.0 - 2026-10-06

- **New: Callout 🆎** (Utility). A note for the canvas. The text grows to fill
  the note, so it reads without zooming in, and each point gets a thin teal
  line beside it. Type an arrow emoji such as ⬆️ and it turns into a teal arrow
  in the line. Click a node while you edit, then press an arrow, and the arrow
  is linked to that node: click it later and the canvas brings the node into
  view. Double-click to edit. It never runs and has no wires.
- **New: Image Folder 🆎** (Image). Pick a folder, tick the pictures you
  want in a thumbnail gallery, and run the workflow on each one. All in one
  run does every picked picture with one press of Run. One per run loads one
  picture each run and steps to the next by itself, so a picture that fails
  only skips itself. It gives each picture's mask, its file name (wire it to
  Save Image's filename and the result keeps the name), its number and the
  count. Browse lists the folders inside ComfyUI's input or output folder.
  A folder from anywhere else is brought in: drop it on the node, or choose
  it in your file explorer, and its pictures are copied into the input
  folder. A really big folder asks first. The node reads nothing outside
  those two folders.
- **Nodes 2.0: Load Video and Save Video can be made small.** In the Nodes
  2.0 look, these two nodes could not be dragged shorter than their clip
  drawn at the node's full width. With an upright 9:16 clip, Load Video
  stopped at about 965 px tall where the classic look goes down to 584 px,
  and a workflow saved in the classic look opened with the node drawn over
  whatever sat under it. The node now keeps the size you give it and the
  clip is scaled to fit inside, as in the classic look. Drag the node
  taller to see the clip bigger. The classic look is unchanged.
- **Nodes 2.0: the picture takes the spare height, not the card.** In the
  Nodes 2.0 look, a node with a card on top and a picture below gave half of
  its spare height to the card. The card got empty space under its last row
  and the picture was drawn small. Mask Refine, Mask by Name, Save Image,
  Select Frame and LaMa Inpaint showed it even at their smallest size, and
  Load Video and Save Video once they were made taller. The card now keeps
  its own height and the picture takes the rest, as in the classic look. A
  card that is alone on its node, such as Image Resize, Seed or Workflow
  Switches, keeps its own height there as well. It used to stretch with a
  node made taller.
- **Nodes 2.0: Load Image + Pad shows its picture once.** In the Nodes 2.0
  look the node showed your picture twice: on its canvas, where you drag
  the edges, and again underneath as a plain copy. The copy took the room
  the canvas needs, so the canvas stayed small however tall you made the
  node. With a picture wired in, the copy showed the file the node was not
  using. The copy is gone and the canvas takes the spare height, as in the
  classic look.
- **Nodes 2.0: a node no longer shrinks until its picture is gone.** In the
  Nodes 2.0 look, dragging a node's corner up could squash its picture flat.
  Mask Refine ended with a thin line where the picture should be, Save Image
  lost its saved picture, and Latent Size lost the whole picture you drag to
  set a size. Mask by Name, Select Frame and LaMa Inpaint did the same. The
  drag now stops while the picture still has the room it needs, as in the
  classic look. Image Folder, Image Compare, Show Text and Workflow Note
  stop at their smallest size too; they could be made a little shorter than
  that. With a node's preview switched off, the node still shrinks to the
  small bar. The classic look is unchanged.
- **Save Video: a saved gif or webp shows on the node.** With **Format** set
  to `gif` or `webp`, the file was saved but the node stayed empty and said
  "Execution finished without video metadata". The node now shows the saved
  gif or webp, moving, in the place where it plays an mp4. These two have no
  **LOOP** button, because a gif or webp always loops. In the classic look,
  a saved webp was also drawn a second time as a small picture under the
  node, which made the node taller. That second picture is gone.
- **Load Video: leaving FRAME no longer leaves a clip that cannot run.**
  Picking a frame sets IN to it. If that frame was at or after OUT, the node
  was left with IN after OUT, and the next run stopped with "Load Video
  needs start_seconds smaller than end_seconds" until you moved a handle.
  OUT now moves to the end of the video when you switch FRAME off.
- **Image Resize: pad adds no thin bar when width or height is 0.** In
  Width × height mode with a `0` in W or H, the size follows your picture,
  so only rounding and **Multiple** change it. Pad answered that with a bar
  1 or 2 px wide: a 1000×700 picture with Multiple 16 came out 1008×704 with
  a 2 px bar. The picture now fills that size. The output size is the same
  as before, and with both W and H set, pad fills what is left as before.
- **Workflow Note: Detect from this workflow also reads subgraphs.** It read
  the main canvas only, so a pack used only inside a subgraph was not
  listed.
- **Help pages and tooltips are up to date.** The `?` pages of 32 nodes and
  a few tooltips were brought in line with what the nodes do today.

## 2.7.0 - 2026-10-06

- **New: Mask by Name 🆎** (Mask). Type what to find in a picture, like "the
  dog" or "the red jacket", and get its mask, with nothing to paint. The node
  shows what it found, tinted on the picture, and **FIND** runs only this
  node, so you can check the mask before the rest of the workflow runs. When
  it finds nothing it stops the run with a plain message, so nothing after it
  runs on an empty mask. A setting passes an empty mask on instead. It also
  returns the thing cut out on a see-through background. **More** holds how
  sure SAM 3 must be, **Fill holes**, and **Free VRAM**, which takes SAM 3
  out of the graphics card's memory right after the search. Turn it on in a
  workflow that loads a big model after this node. The search is
  ComfyUI's own SAM 3 (ComfyUI 0.20 or newer): wire model and clip from a
  Load Checkpoint that loads the SAM 3 file.
- **New: Workflow Switches 🆎** (Utility). One small card that turns parts
  of a workflow off and on. Select the nodes of one part, such as a box and
  its Save Image, press **+ Switch**, and they get one off | on switch with a
  name you choose. Every group can have a switch of its own too. Off
  bypasses the nodes, so a step in the middle of a chain can be skipped and
  the picture still reaches the steps after it. A setting mutes them
  instead. A switch can also change settings instead of turning nodes off:
  save what chosen nodes hold for on and for off, and one click sets Steps
  to 8 and turns a LoRA Loader row on. **Done** shrinks the card to the
  labels and their switches, which is the view to share a workflow with. A
  row whose nodes are only partly on reads mixed. The node never runs and has
  no wires.
- **New example: Mask by Name.** Finds a thing by its name and saves its
  cut-out and its mask, with a Workflow Switches card to skip either one.
  It needs only ComfyUI's own SAM 3 file.
- **A file dropped anywhere on a loader node loads into it.** In the classic
  node style, a picture dragged in from your desktop only loaded when you let
  go over the node's title or its sockets. Dropped on the picture or the
  controls, it missed the node and ComfyUI added a separate Load Image node
  for it. Now it loads wherever you drop it on the node. The same goes for
  videos, and for Load Image + Pad, Load Video and both Video Crop + Rotate +
  Pad nodes. Nodes 2.0 already worked.
- **Opening More no longer shrinks the picture.** A node you made taller
  keeps that height when a group such as **More** opens or closes on its
  card: the node grows or shrinks by what the card did, so the picture below
  keeps its size. Before, the node snapped back to its smallest size (Mask
  Refine, Load Image + Pad). A tall node saved with More open also reopens
  at its saved height.
- **Cards show their tooltips again.** Hovering a row on a node's card said
  nothing: the cards looked for the tooltip on the widget, and ComfyUI keeps
  it in the node's definition. Every row of every card now shows its
  tooltip on hover.

## 2.6.4 - 2026-10-05

- **Integer steps by 1.** The arrows and a drag on the Integer node moved
  its value by 8. A Steps box at 25 went to 17, 9 and 1, and could not land
  on 8 without typing it. Select Every Nth, Split Batch, Select Frame and
  Load Video's frame limit did the same. Whole numbers now move by 1. Pixel
  sizes such as width, height and padding still move by 8, with Shift for 1.
  The card had taken any whole number with a wide range for a pixel size.
- **Examples: a note above the boxes says what they hold.** Every example
  workflow tucks its inner steps into two boxes (subgraphs), and nothing on
  the canvas said what was in them. A note now sits right above the boxes,
  such as "These two boxes write the prompt from your image, then paint and
  put your image back. Double-click one to see inside." The Workflow Note
  card drops its own line about the boxes. The group around the boxes grew
  to make room, and the workflows run the same as before.

## 2.6.3 - 2026-10-05

- **Ctrl + Enter also runs the workflow from the boxes in our popups.**
  2.6.2 fixed the boxes on the node itself. Six more still kept the shortcut
  to themselves: the search box in the LoRA picker, the trigger word and
  template name boxes, the boxes in a gear menu, the filter in the picture
  and video picker, and the server file path box on the video nodes. They
  now pass app shortcuts on to ComfyUI too. In a search box, Ctrl + Enter
  only runs the workflow and plain Enter still picks. The Workflow Note
  editor keeps its own Ctrl + Enter, which saves the note.
- **Workflow Note: Use it now covers a LoRA too.** When a file from the
  note's list sits in a subfolder, the note shows where it is and offers Use
  it, which points the loader at it. A LoRA in LoRA Loader never got that
  button: its line only said "installed". The LoRA's line now shows the
  folder and offers Use it as well, and that writes the real path into the
  LoRA Loader row. Nothing was broken before: LoRA Loader finds a file by
  its name when it runs.
- **Workflow Note: Use it picks the file on Windows.** Use it wrote the path
  with forward slashes. Windows lists files in a subfolder with backslashes,
  and a loader only takes a file exactly as it is listed, so the loader
  stayed red. Use it now writes the path the way the folder lists it.
- **Stitch Inpaint takes a picture straight from Qwen Image 2.1's VAE
  Decode.** That VAE gives every picture a fourth, see-through channel
  (RGBA), and Stitch Inpaint stopped with "Inpainted channels (4) do not
  match the cropped image (3)" unless Split Image with Alpha sat in between.
  It now drops that channel when the source picture has none. Other channel
  mismatches still stop with that error.
- **Nodes stop at the width they were built for.** Dragging a node's corner
  to make it narrower used to stop in the wrong place, in one of two ways.
  Several nodes stopped up to 100 pixels too wide: Image Compare A/B would
  not go under 324 pixels although it is built for 220, and Show Text,
  Workflow Note, Crop + Rotate + Pad (image, video and clip), Load Image +
  Pad, Text and Krea 2 Encode did the same. The card nodes went the other
  way: Seed, Save Image, Image Resize and the rest could be squeezed to 210
  pixels, where their buttons and labels were cut off. Every node now stops
  at the width it was designed for (Seed 300, Save Image 340, Crop + Rotate
  + Pad 330, Compare 220, and so on), in the classic canvas and in Nodes
  2.0. Nodes 2.0 itself never goes under 225 pixels, so Compare, Show Text
  and Run Timer stop there. ComfyUI widens a node to its minimum when it
  opens a workflow, so a card you had squeezed below its minimum opens at
  the minimum; the example workflows keep every size they had. Technical
  details: the frontend adds 104 pixels to a growing panel's minimum width,
  and leaves the minimum of a fixed-height card out of its width sum, so the
  node fell to a 210 pixel default. Panels now pass `exactMinWidth` to
  `fillNodeHeight`, or call `holdNodeMinWidth` (both in
  `js/shared/panel_layout.mjs`), and `tests/panel_guards.test.mjs` fails a
  new panel that does neither.
- **Load Video: the IN and OUT times stay whole.** In a narrow Load Video
  the trim row squeezed the IN and OUT boxes until their numbers were cut
  off (even at the default width, OUT lost the edge of its last digit). The
  summary between them, such as "0:04.04 of 0:04.04 · 98 frames", now
  shortens with "…" instead, and the two boxes keep their room.

## 2.6.2 - 2026-10-04

- **Workflow Note keeps the grey line under each model.** Saving any edit
  in the note's editor erased the short note under every model's file
  name, such as "second slot of the text encoder loader". The editor's
  model table now has a Note column, so those lines stay and you can edit
  them. On those notes, Cancel also no longer asks to discard changes when
  you changed nothing.
- **A tab left open through an update now tells you to reload.** Updating the
  pack in Manager restarts ComfyUI but does not reload the page, so the page
  kept running the old AusBoss files and nothing said so. The page now checks
  when ComfyUI comes back and shows "AusBoss was updated" with the one thing
  to do: press F5. The message stays until you close it; it used to go away
  after 30 seconds.
- **Ctrl + Enter runs the workflow while you are typing in one of our boxes.**
  With the cursor in a Text node, a number box, the Seed box or a file name
  box, ComfyUI's shortcuts did nothing: Ctrl + Enter did not queue a run until
  you clicked outside the node. Our boxes now pass app shortcuts on to
  ComfyUI (Ctrl + Enter, Ctrl + Shift + Enter, Ctrl + S and the rest) and keep
  the keys you type and edit with to themselves, as ComfyUI's own text boxes
  do.

## 2.6.1 - 2026-10-03

- **LoRA Loader: Fetch Civitai info is back.** Open a LoRA's info card and
  click the button. Your browser asks civitai.com about that one file and the
  answer is saved next to the LoRA, so its title, base model, trigger words and
  Civitai link show up. Nothing is sent until you click, and the pack's server
  still never contacts anyone. A file Civitai doesn't know, such as an
  unpublished or hidden model, shows "Not found on Civitai". The gear menu has
  a switch to hide the button.
- **Ctrl + Shift drag-zoom works over our nodes with Nodes 2.0 turned on.**
  The mouse wheel already zoomed there, but dragging with Ctrl + Shift held
  did not start over Compare, the crop previews or a card's controls.

## 2.6.0 - 2026-10-03

- **The graph zooms and pans again while the pointer is over our nodes.**
  The mouse wheel did nothing over Compare, the Crop + Rotate + Pad previews,
  the video viewers, or any button or number box on a card, and the Ctrl +
  Shift drag-zoom and the middle-button pan did not start there either. They
  now work everywhere on a node, as they do on the empty canvas. A list or
  text box that can still scroll keeps the wheel until it reaches its end.
- **Round canvas to is now Divisible by, and says what it is for.** On Image
  Crop + Rotate + Pad and both Video Crop + Rotate + Pad nodes, it adds a few
  pixels of fill on the right and bottom so the width and height divide
  evenly by the number you pick. Some models need sizes divisible by 8, 16
  or 32; 1 = off. Saved workflows keep their value: the input is still
  `canvas_multiple`.
- **"Divisible by" boxes step to sizes you can use.** Divisible by, the
  resize Step on the same nodes, and Multiple on Load Image + Pad went 1, 9,
  17, 25 when you clicked the arrows or dragged from 1. They now go 1, 8, 16,
  24 and back down to 1. Shift still steps by 1, and a number you type stays
  as typed.
- **The rotate knob no longer gets stuck upside down.** On the Crop + Rotate +
  Pad nodes, a picture turned to 180° could not be turned back with the knob:
  one way it would not move, and the other way it snapped back as soon as the
  pointer passed straight left of the picture. Turning clockwise through 180°
  also made the picture jump. The knob now turns all the way round, either
  way, and past 180° carries on from -180°. (The pointer's angle flips sign
  left of the centre; it is now followed step by step, and the rotation wraps
  instead of stopping at the ends of the -180 to 180 range.)
- **Crop + Rotate + Pad nodes get corner handles and Centre buttons.** Drag
  one of the four new orange corners to make the canvas bigger or smaller and
  keep its shape, for example to zoom out before an outpaint. Before, that took
  four separate drags. Hold Alt (Option on a Mac) to grow or shrink all four
  sides at once. Two **Centre** buttons, next to Fill and Feather and in the
  editor's Padding section, put the picture in the middle side to side or top
  to bottom without changing the canvas size. Works on Image Crop + Rotate + Pad
  and both video nodes, on the node and in the editor. The rotate knob moves
  aside where a corner handle now sits. Saved workflows and the node inputs
  are unchanged.
- **Image Crop + Rotate + Pad shows the mask you draw.** After you paint a
  mask with Open in MaskEditor and press Save, the picture on the node now
  updates and shows the painted parts in teal. Before, it kept showing the
  old picture, so you could not tell a mask was there. The teal moves with
  the crop, the turn and the padding, and the full editor shows it too.
  See-through parts of a PNG show the same way. A new gear on the image
  source box turns the teal off. In the editor, Show blend now includes the
  painted parts.
- **Latent Size gives Qwen Image 2.1 the size you set.** With its latent
  wired straight into the sampler, a Qwen Image 2.1 picture came out twice as
  wide and twice as tall as the size on the node. It now comes out at the
  size shown, and other models are unchanged. (The latent now says how far it
  is downsampled, like ComfyUI's own empty-latent nodes, so ComfyUI can fit
  it to a model that packs pixels differently.)

## 2.5.2 - 2026-10-02

- **After an update, old files in your browser can no longer break AusBoss.**
  In Firefox, a page could keep running files from before an update even
  after Ctrl+Shift+R, so nodes lost their preview bar, card or editor until
  the browser's cache was cleared. Every update now gives the pack's files
  new addresses, so the browser always fetches the new ones. Restart ComfyUI
  and reload the page once; there is nothing to clear. (The server adds a
  version tag to the pack's own script imports as it serves them; the files
  on disk are unchanged.)
- **Stitch Inpaint's fill-color advice stays in the console.** A flat area
  can be intentional, so this check no longer opens a warning popup. If
  the image looks right, you can ignore the console message.

## 2.5.1 - 2026-10-01

- **Manager search finds AusBoss by its repo name.** Searching for
  `ComfyUI-AusBoss` or `AusBoss nodes` found nothing; only `ausboss` worked.
  The listing now uses those names too.
- **After an update, AusBoss no longer half-loads.** After updating the pack
  in Manager, some nodes could lose their card, editor or settings until the
  page was force-reloaded, because the browser kept using old copies of some
  files. The pack now asks the browser to check those files every time. A page
  that is already running old files shows "AusBoss was updated" with the
  one thing to do: press F5.

## 2.5.0 - 2026-09-30

- **See-through pictures now outpaint properly.** A product cutout with no
  background, a photo with see-through round corners, or a picture with a
  hole in it could come back on flat gray, or with a dark ring round the
  picture. Image Crop + Rotate + Pad now treats the see-through parts like
  the padding: they are filled, the mask marks them, the model paints them,
  and Stitch Inpaint never puts them back. A new last output,
  `prompt_image`, shows those parts as white. Wire it to whatever writes
  your prompt, so the prompt describes a real backdrop instead of the gray
  fill. The Krea 2 Outpaint and Krea 2 Rotate + Outpaint examples are wired
  this way. The `original` output also shows see-through parts as white
  instead of black, which fixes the Klein 9B Outpaint prompt as well. Load
  Image + Pad does the same for a picture it loads from a file, with every
  fill: the see-through parts take the fill color instead of black, the
  mask marks them, and the edge, edge pixel, mirror and pillarbox fills are
  no longer built from black. A part counts as see-through when it is less
  than 90% solid. Pictures without such parts come out exactly as before.
- **Save Image, Select Frame, Mask Refine and LaMa Inpaint keep their size in
  Nodes 2.0.** They grew to fit the picture they showed and covered the node
  below them, and after a run the picture showed twice. Now it fits inside
  the node, as in the classic view.
- **Nodes 2.0: undo no longer leaves a node showing its old settings.**
  After Ctrl+Z or Ctrl+Y, what you change on an AusBoss node reaches the run.
- **Workflow Note grows to fit its text.** A note saved a few pixels too
  short no longer hides its last row behind a scrollbar, and it can't be
  dragged shorter than its text. It never shrinks by itself.
- **Stitch Inpaint: Tone match now works with Seam set to blend in.** An
  outpaint can come back a little lighter, darker or warmer than your
  picture, and blend in used to keep that colour. With Tone match on, blend
  in now checks how the model repainted the strip of your picture next to
  the new area and takes that change back off the new area. It follows any
  edge, turned or straight, keeps blacks black, and leaves the colours alone
  when the change doesn't hold up along the edge. Blend in with Tone match
  at 0 stitches exactly as before, and the classic seam is unchanged.
- **Stitch Inpaint says when the new area comes back unpainted.** When an
  outpaint returns with plain bars or corners in the fill colour, a message
  and a console line say how much of the new area was left and what to
  try. It also catches a gray fill handed back a few shades darker, as
  Krea 2 can do. Painted pictures stay quiet, dark ones too.
- **Krea 2 outpaints now paint dark and colourful pictures too.** With the
  AnyPaint LoRA, a dark or very colourful picture could come back with its
  new area still gray: a gray frame around the picture, or a gray corner on
  a turned one. The model was copying the gray padding instead of painting
  it, whichever Krea 2 model file was loaded. Krea 2 Encode has a new
  `mask` input. Connect the pad node's mask to it, and the model sees the
  new area in your picture's own colour, the way AnyPaint was trained, and
  paints it. The Krea 2 Outpaint and Krea 2 Rotate + Outpaint examples are
  wired this way. They also feather the join 32 px instead of 12, which
  gives the model room to carry your picture over the edge: a thin strip of
  new area no longer comes back as a flat band with a hard line. Workflows
  without the link run exactly as before.
- **Pressing Run before loading a picture now says so.** When a picture or
  video loader has nothing picked (core Load Image and Load Video, Load
  Image + Pad, Image Crop + Rotate + Pad, Load Video and the Video Crop +
  Rotate + Pad nodes), the run stops before it starts, one message reads
  "Load a picture first:" with the node's name, and that node gets a red
  outline. Before, core Load Image started the run and failed with
  "[Errno 21] Is a directory". Loaders that are bypassed, muted, fed by a
  link or not needed by any output never stop a run, and runs sent
  straight to ComfyUI's API are not checked.
- **One problem, one error.** A missing picture on Image Crop + Rotate +
  Pad used to show "20 errors", the same message once per setting. Each
  AusBoss node now reports a problem once, on the setting it is about.
  The same fix lets ComfyUI check these nodes' values again: a number out
  of range or a choice that isn't offered is caught before the run instead
  of partway through it. A crop ratio from someone else's presets still
  runs, and uploads, subfolders and MaskEditor saves still load.
- **"No mask painted" instead of a size error.** Krea 2 Inpaint Masked,
  and any workflow that sends Load Image's mask to Crop For Inpaint, Mask
  Refine, Color Match or LaMa Inpaint, stopped with "Mask size (64, 64)
  does not match image size" when no mask was painted or a new picture was
  picked after painting one. It now says: "No mask painted: right-click
  your picture, choose Open in MaskEditor, paint the area, then click
  Save." LaMa used to hand the picture back unchanged in that case.
- **Save Video: the NVIDIA formats explain themselves.** Picking "mp4 h264
  nvenc" or "mp4 h265 nvenc" without an NVIDIA GPU now says those formats
  need one and to pick "mp4 h264" instead, rather than a bare encoder
  error.
- **Load Video and Video Crop + Rotate + Pad → Clip check the trim window
  when they run.** A start after the end, or Fixed frames longer than the
  video, is reported by the node as it loads the video, where a trim bound
  fed by another node has its real value.
- **Clip timeline: the bar always scrubs.** With Length on, as the LTX 2.3
  Video Outpaint example opens, dragging along the bar did nothing and IN
  would not move, with no word why. Now pressing or dragging anywhere on the
  bar moves the playhead, Length on or off. To move the whole clip, drag IN
  or the small grip in the middle of the kept part. When the Length already
  takes the whole clip, the Length row says "= the whole clip. Shorten it to
  move IN."
- **Preview switch: on again brings the picture back.** On Mask Refine,
  LaMa Inpaint, Select Frame and Save Image, turning the preview off and on
  again left an empty box and a shorter node until the next run. Now the
  node goes back to its height with the last result in it. If the node ran
  while the preview was off, the box says to run the workflow again instead
  of showing an older picture. Mask Refine's AUTO button now says what it
  does when you hover it.
- **Crop + Rotate + Pad: the padlock you can see and trust.** Reset and
  tapping the lit ratio turn it off. On the untouched picture it does
  nothing, so trimming there only trims. While it is on, the row says
  **Held**, new bands split evenly on both sides, and **Reset crop** also
  removes the bands it added. The lit ratio and the lock now look like every
  other "on" in the pack (solid teal), and hovering a button only outlines it.
- **Crop + Rotate + Pad: nothing added when there is nothing to add.** A
  picture or clip within about 1% of a ratio counts as that ratio, so a
  nearly 9:16 photo no longer gets a 1 px band. When the lit ratio is
  already the picture's shape, the size line under the picture says so
  ("already 9:16: pick another ratio or turn it"), instead of letting you pay
  for a render that paints nothing. A lit ratio saved in a workflow still
  applies to every new picture, and the size line names it where it acted
  ("pad to 16:9 1821×1024").
- **Crop + Rotate + Pad: the resize warning in plain words, with a fix.** It
  read "2.2% wider from steps". Now it says "2.2% wider: each side rounds to
  32 px", its tooltip names a Step that avoids it, and with Fit on pad an
  **Even out** button adds a few pixels of padding so the picture is not
  stretched at all.
- **Crop + Rotate + Pad: added space is easy to see.** Padding and the
  corners a turn opens are drawn in the real fill colour with a faint hatch,
  so black bands show on the black stage, and only the picture the crop cuts
  away is darkened. The round rotate knob keeps clear of the padding
  diamonds on wide canvases.
- **Crop + Rotate + Pad: controls that say what they need.** **Fit** is dimmed
  and says "pick a ratio first" until a ratio is lit. Over the picture, the
  cursor and small arrows show only the ways it can move.
- **Crop + Rotate + Pad: the full editor uses the node's controls.** Its
  sidebar has the node's ratio row, padlock and Fit switch instead of a list,
  a checkbox and two buttons. The rotation is a number box you can drag
  (Shift for 0.1°) instead of a slider that turned 57° for a 9 px nudge. The
  size box stays clear of the handles, and the number boxes look like the
  node's.
- **Crop + Rotate + Pad: big nodes stay tidy.** On a wide node the controls
  stop at 460 px, centred, and only the picture grows. A wide picture picked
  into a node sized for a tall one shrinks the picture area to fit it; the
  node never grows for a new picture, so it never covers the node below.
- **Clearer names on the Crop + Rotate + Pad nodes.** Align is **Round
  canvas to**, Snap is **Frames for** with LTX (8n+1), Wan (4n+1) and any,
  and Local path is **Server file**. Resize is an off | on switch like the
  pack's other switches, and **To start** and **Full clip** look like the
  buttons they are. Saved workflows are unchanged: only the words moved.
- **Compare: A and B follow the split line.** The A | B badge stayed in the
  middle while the line moved. Now A sits just left of the line and B just
  right of it.
- **Number boxes: Shift slows whole-number boxes.** On boxes like Feather,
  whose smallest step is already 1, Shift changed nothing. It now slows the
  drag, so Shift always means fine.
- **Workflow Note: models kept in a subfolder.** The note said "installed"
  while a loader asked for the bare file name, which ComfyUI could not find
  and marked red. Such a row now says where the file is ("in LTXV 2.3/")
  and a **Use it** button points those loaders at it.
- **A run from another workflow tab stays on its own tab.** ComfyUI files
  each node's result under the node's number, so when a run from one tab
  finished while you had another tab open, its video or picture turned up
  on the open tab's node with the same number. On a Video Crop + Rotate +
  Pad node it showed as a second video under the buttons and covered the
  node below. Now the Crop + Rotate + Pad nodes never show a second
  preview, AusBoss nodes ignore results from other tabs (Show Text and Seed
  no longer save another workflow's text or seed), and when you go back to
  the tab that ran, its Save Video, Show Text, Compare and other AusBoss
  panels show that run. Core nodes behave as ComfyUI has them.
- **Save Video and Compare keep their result when you switch tabs.** Go to
  another workflow tab and back, and the player said "Run to preview the
  saved video" (Compare: "Run to load the A/B previews") over a result it
  had just made. They show it again.
- **Nodes 2.0: Save Video shows the clip once.** It also drew ComfyUI's own
  copy of the clip under its player.
- **Crop + Rotate + Pad: the ratio buttons say what the canvas is.** A lit
  ratio is the shape the canvas has now. Drag a handle to another shape and
  it goes dark, the row says Custom, and the size line gives the real ratio
  (`1.49:1`); before, 16:9 stayed lit on a 1889×1280 canvas. Tap a ratio to
  pad to it, tap the lit one to go back to the whole picture. Keeping the
  shape while you drag is its own padlock button at the end of the row,
  instead of a second tap on the ratio. The button at the start turns the
  shape between portrait and landscape (16:9 to 9:16) and never throws away
  your crop; with nothing picked it only turns the ratio labels. Crop or
  pad is now a small **Fit** switch, so it no longer looks like a ratio.
  Rotating keeps a lit ratio, a ratio you tap before loading a picture is
  used when you load one, and dragging the picture itself moves it inside
  its padding.
- **Crop + Rotate + Pad: the editor uses the node's words.** Its Multiple
  and Steps are Round canvas to and Step, as on the node.
- **Crop + Rotate + Pad: the picture on the node stays big enough to see.**
  You can no longer drag the node so short that the preview becomes a
  thumbnail: the picture keeps at least three fifths of its width in
  height (200 to 340 px), and a new node opens that way. The "Choose an
  uploaded video" line under the picker goes away once you pick one, so the
  picture gets that room too. A workflow saved with a shorter node opens
  with it a little taller, and the LTX 2.3 Video Outpaint example is laid
  out for the new size. In Nodes 2.0 the node also stops at the width its
  buttons need instead of squeezing them.
- **Crop + Rotate + Pad: picking the first file in the list starts fresh.**
  In a workflow saved with no file picked, like the examples, picking the
  first file in the list kept the rotation, crop and padding the workflow
  was saved with, which were made for a different picture. Any other file
  already started over. Now the first file does too, and it is padded to
  the ratio that is lit on the node. This goes for the image node and both
  video nodes.
- **Mask Refine: Fill holes can leave the part you kept alone.** Paint
  everything except a person or a pet, turn on **Fill holes**, and it
  filled them in too, so the part you meant to keep was painted over. The
  new **Max hole size** sets the biggest hole Fill holes fills, as a percent
  of the picture. At 2, the small gaps a quick brush leaves still fill, and
  a person, pet or object you left unpainted stays. It starts at 0, which
  fills every hole as before, so saved workflows run the same.
- **The red "missing file" warning clears when you pick a file.** Open a
  workflow that was saved with a picture you don't have and ComfyUI marks
  Load Image + Pad red and lists it under Setup required. Picking your own
  picture in the node used it, but the red box and the warning stayed on,
  even though the workflow ran. They now clear as soon as you pick a file.
  Every control on the node cards now tells ComfyUI when you change it, so
  its own checks stay in step with what you set.
- **Crop For Inpaint: workflows saved before 2.4.0 now open with Stay in
  picture on.** In 2.4.0 most of them opened with the switch off and kept
  the old crop, the one that runs past the picture's edges, while the same
  workflow sent through the API ran with it on. Both now get the new crop,
  as the 2.4.0 notes said they would. Turn the switch off on the node for
  the old crop. A switch you set yourself keeps its setting.
- **Fewer example workflows.** The examples are down to the seven that
  show what these nodes do that core ComfyUI doesn't: outpainting and
  inpainting that put your original picture back, lining an edit back up
  with its source, and removing a watermark from a clip. They are Krea 2
  Outpaint, Krea 2 Inpaint Masked, Krea 2 Rotate + Outpaint, Klein 9B
  Outpaint, LTX 2.3 Video Outpaint, Qwen Image 2.1 Edit + Realign and Simple
  Video Watermark Remover. Krea 2 Inpaint Masked and Krea 2 Rotate + Outpaint
  are new.
- **The example workflows open with their loaders empty.** Every image and
  video loader in them is saved with no file picked, so you load your own
  picture or clip. The pier photo and the pier clip are still in
  `example_workflows/inputs/` if you want to try one first.
- **Krea 2 Outpaint example: the padding follows your picture.** The
  example now pads with Image Crop + Rotate + Pad instead of Load Image +
  Pad. Pick a ratio or drag the orange handles, and the padding fits
  whatever image you load; before, it was saved in pixels for the sample
  picture. The prompt is written from the padded picture.
- **Saved workflows keep only the nodes' own settings.** Each node card and
  panel used to save an empty value of its own, and a setting added to a
  node in a later version could open holding it. That is how Stitch
  Inpaint's Seam and Crop For Inpaint's Stay in picture went wrong in older
  workflows. Workflows you save now leave the cards and panels out, and
  workflows saved before still open exactly as they did.
- **Workflows from the 1.x versions open with the right switches.** In LaMa
  Inpaint, Mask Refine and Select Frame the preview switch showed on, but no
  preview was made. It now opens on and works. LoRA Loader's settings showed
  Stop on missing LoRA off, even though the node still stopped the run. It
  now shows on, matching what the node does.
- **The other examples got the same smaller layout.** Klein 9B Outpaint,
  LTX 2.3 Video Outpaint, Qwen Image 2.1 Edit + Realign and Simple Video
  Watermark Remover now have named groups for your input, the models and
  the result, with the plumbing in two boxes. Node titles use the real node
  names, so you can find them in the node search.
- **Simple Video Watermark Remover needs no other node pack.** It finds the
  mark with ComfyUI's own SAM 3.1 (ComfyUI 0.20 or newer) instead of
  ComfyUI-RMBG, so there is nothing extra to install and no 3.45 GB
  download on the first run. On the sample it also stopped painting out a
  tram's number plate next to the mark.
- **Klein 9B Outpaint example: no second face on tight portraits.** Its
  automatic description used to describe the person, and Klein then painted
  them a second time under the join. It now describes only the setting. The
  padding follows your picture, as in Krea 2 Outpaint.
- **Examples no longer carry the sample's turn and padding.** Krea 2
  Outpaint and Krea 2 Rotate + Outpaint open with an empty loader but still
  saved the sample's padding and turn, and the first file in your input
  folder could pick them up. They now save none. Krea 2 Outpaint opens with
  no ratio picked, so your picture isn't padded until you choose one.
- **Krea 2 Inpaint Masked example: Stay in picture is on.** The example had
  it saved off, so a big painted area was cropped past the picture's edge
  and painted smaller and softer.
- **Krea 2 Inpaint Masked example: the person you keep stays.** Paint
  everything around a person or a pet to give them a new background, and
  the example used to paint over them too. Its Mask Refine now has Max hole
  size at 2, so brush gaps still fill and what you left unpainted stays. The
  note also says to paint right up to what you keep, and to change one
  thing per run.
- **Klein 9B Outpaint example: the seam blends in.** With the classic seam,
  the new area's blacks could come back a hazy gray-green, and a turned
  picture could show a line along its edge. The example now uses blend in
  with Tone match. Its note says a big pad can grow a second hand or face,
  and that the result is about 1.6 MP.
- **Qwen Image 2.1 Edit + Realign example: the edit changes only what you
  ask for.** Its prompt writer could widen a request: "remove the photos
  from the wall" also took the fridge handle and the magnets. It now keeps
  everything the request doesn't name. A transparent PNG's see-through
  parts are filled with gray before the edit, instead of coming back black.

## 2.4.0 - 2026-09-29

- **Load Video accepts a wired start or end time.** Connecting another
  node (such as Math Expression) to Load Video's start or end time made the
  whole graph fail to queue with an error. It now queues and runs. A wired
  time that turns out to be bad still stops the run with a clear message.
- **Stitch Inpaint: a Seam choice for outpaints.** On a turned or padded
  outpaint, the join between your picture and the new area could show a
  lighter band and a smeared strip. Set the new **Seam** to **blend in** to
  fade the model's picture into yours instead: it hands over a little way
  inside your picture, where the two already line up, and leaves the new
  area exactly as the model painted it. On seven Krea 2 outpaints the colour
  step at the join shrank by 85 to 95%. It is the pick for turned pictures
  and for outpaints with Tone match off; with straight padding and Tone
  match on, classic usually looks as good. Seam sits in the gear menu in the
  card's corner, so the node keeps its size. With blend in on, Tone match and
  Fix edge halo dim, since blend in does not use them, and a **blend in**
  chip shows beside the gear. **classic** stays the default, so saved
  workflows render exactly as before, and Crop For Inpaint stitchers still
  paste the classic way.
- **Krea 2 Outpaint no longer promises inpainting.** Its Workflow Note and
  the Krea 2 Outpaint Model Patch help page said you could paint over part
  of the picture with the mask editor and pad at the same time. That does
  not work: Load Image + Pad does not take a painted mask. Both now say the
  workflow only extends the picture outward.
- **Krea 2 Outpaint Model Patch help: Crop For Inpaint wants `whole
  canvas`.** The page said a Crop For Inpaint stitcher spreads the reference
  over the full frame. On `source rectangle` the reference is pinned to
  where the crop sat in the full picture instead, so the page now says to
  pick `whole canvas` with one.
- **Crop For Inpaint keeps its crop inside the picture.** When the painted
  area was big, or the picture small, the crop could reach past the
  picture's edges, and the extra space was filled with stretched copies of
  the edge pixels. On a portrait with the coat painted over, only 42% of
  what the model saw was the picture, and the new jacket was drawn at about
  half size, then scaled back up. A new **Stay in picture** switch, on by
  default, stops the crop at the edges instead. In 8 test renders with wide
  masks the new area came out sharper every time (28-80% more fine detail),
  and a "tall window" request that the padded crop turned into more
  bookshelves came out as asked. Saved workflows whose crop ran past the
  picture now render a little differently; switch it off for the old crop.
- **Resolution Master is now called Latent Size.** That name already belongs
  to another node pack, so this node gives it back. Only the name changed:
  saved workflows and API graphs load and run as before, because the node's
  id (`AUSBOSS_NODES_Resolution`) is the same. A node you gave your own title
  keeps it; a title that starts with "Resolution Master 🆎" gets the new name
  in its place. The example is now `Latent Size (AusBoss).json`.
- **Latent Size can be resized.** Drag its corner to make it wider or
  taller, so it lines up with the nodes around it. The controls stretch with
  it, and the canvas preview takes any extra height. It still opens at its
  usual size, and it can be as narrow as 320 pixels.
- **LoRA Loader: a choice for long names.** Gear menu → **Long names**:
  `end` (the default, as before) cuts a name that does not fit at the end;
  `middle` cuts the middle instead, so the checkpoint number at the end
  (`…_000004000`, `…_epoch_10`) stays readable in a narrow node. The picker
  now opens wide enough for long names, and when one still does not fit it
  shortens the folder first and keeps the end of the file name.
- **LoRA Loader goes narrower.** Touching its corner used to make it jump to
  424 pixels wide, and it could not be made narrower than that. It now goes
  down to 320 pixels (392 with separate model and CLIP strengths). The
  frontend adds 104 pixels to a panel's minimum width when it works out how
  narrow a node may go; these two nodes now take that back off.

## 2.3.0 - 2026-09-27

- **Run Timer no longer slows the whole canvas (#77).** Once the readout held
  a time, its glow ran a blur filter on the graph canvas three times a frame,
  and Chrome pays for each as a pass over the entire canvas: a test graph
  dropped from 60 fps to about 17 while panning. The glow is now painted into
  a small layer only when the digits change and copied every frame, so the
  readout looks the same and the canvas stays at 60 fps.
- **LoRA Loader accepts a LoRA file that is a link.** A LoRA kept on another
  drive and linked into `models/loras` was refused as "escapes the loras
  folders" and then reported missing, which stops the run in a workflow
  set to stop on a missing LoRA. The check now reads the path as written, so
  a linked file loads as it does in ComfyUI's own loaders, and a name that
  climbs out of the folder with `..` is still refused.
- **Qwen Image 2.1 Edit example: the consistency LoRA.** Qwen Image 2.1
  restyles often come back about 4-5% taller and shifted off the source's
  frame. The example now loads the Qwen Image 2.1 Consistency LoRA
  (`ausboss/Qwen-Image-2.1-Consistency-LoRA` on Hugging Face) in a LoRA
  Loader between the diffusion model and the reference cache: step 1500 is
  on, and the tighter step 2000 file is one switch away. Over 36 held-out
  restyles the worst corner moved 24.3 px (median) without it and 1.6 px
  with it. The Loader stops the run when the file is missing instead of
  quietly rendering plain Qwen 2.1; switch its row off to run without it.
  The Workflow Note lists both files, and the picture beside the example is
  a new render with the LoRA.
- **New node (experimental): Realign to Source 🆎.** Lines an edited
  picture back up with the original. Qwen Image 2.1 often draws edits,
  especially style changes, slightly zoomed in or shifted, by a different
  amount every seed. The node measures how far the edit moved and moves it
  back. For the best result, pad the picture with Load Image + Pad's new
  `mirror` fill before editing and plug its `stitcher` into the node: the
  edit gets room to move, and you get your picture back with real picture
  all the way to the edges. `report` says how far the edit had moved, and
  `empty_mask` marks any strip that slid off the edge. Tested on 166 Qwen
  2.1 edits: style edits went from 35.5 px off at the worst corner to 4.6 px
  (median). With a 64 px mirror margin, 1 of 16 edits kept an empty strip,
  against 13 of 16 without one. New example: **Qwen Image 2.1 Edit +
  Realign**. Type a short edit like "make it a soft watercolor painting",
  and Qwen3-VL 8B, the text encoder the edit already loads, writes the full
  instruction before Qwen edits a padded copy and Realign lines it back up.
- **Load Image + Pad: a `mirror` fill.** Flips the picture outward at every
  edge, so the padding looks like more of the scene. It is the best margin
  before an edit you realign: Qwen Image 2.1 zoomed in to fill a mirror
  margin on 2 of 16 edits, against 7 with edge-pixel padding and 5 with
  flat gray. Saved workflows keep their fill.
- **Settings menus no longer overlap in short windows.** When a node's gear
  menu was taller than the window allowed, its rows were squeezed and the
  descriptions ran into each other. The menu now scrolls instead. This
  affects every node's gear menu.
- **LTX 2.3 Video Outpaint example: LoRA Loader 🆎.** The distilled LoRA
  and the outpaint IC-LoRA now load in one LoRA Loader 🆎 instead of two
  core loaders, with the same files and strengths.
- **Load Image + Pad takes a wired image.** A new optional `source_image`
  socket pads an image from another node instead of the chosen file, so a
  step before it (putting a transparent picture on white, say) no longer
  has to be saved and loaded back. The Source row dims while it is wired,
  and the on-node canvas shows the last image it padded. Saved workflows
  load unchanged: the socket is appended and has no widget.
- **Editors can be closed without saving.** The Crop + Rotate + Pad editor
  (image, video and clip) gains a **Cancel** button beside Save & close, and
  Escape now cancels instead of saving. When something changed, Cancel asks
  first, and Discard puts the node back exactly as it was when the editor
  opened. The Workflow Note editor asks the same before Cancel, Escape or a
  click outside throws edits away, and a JSON edit carried back to the form
  no longer survives a Cancel.
- **Save Image: a preview switch, and plainer wording.** The saved picture
  now sits in the pack's preview panel with the same small `PREVIEW` switch
  as Select Frame and Mask Refine; off, the picture goes away and the node is
  shorter (the file is saved and listed in the queue either way). The
  Workflow row now reads **Embed workflow: no | yes**.
- **The Qwen3-VL caption steps keep Text Generate's thinking on.** Krea 2's
  text encoder is Qwen3-VL-4B-Instruct, which has no thinking mode; with
  thinking off, ComfyUI appends an empty think block and the model often
  stops at once, so Krea 2 Prompt from Image could write nothing. Krea 2
  Prompt from Image, Krea 2 Outpaint, Klein 9B Outpaint and both MiniMax H3
  image workflows now keep it on, and the Krea notes say why.
- **Seed: switching to Random rolls a new seed right away.** The mode
  only rewrites the seed after a queue, so the first queue after
  switching from Fixed used to repeat the last run and ComfyUI returned
  the cached result. Switching from Fixed to Step takes the first step
  the same way; flipping Step's direction leaves the number alone.
- **Source lists preview the file under the pointer.** Load Image + Pad,
  Load Video and the crop / rotate / pad editors replace the browser's plain
  drop-down, where you picked by filename alone, with a list that shows the
  hovered picture or plays the hovered clip (muted, with its size and
  length) and filters as you type. Arrow keys, Enter and Escape work too.
  The saved value is still the node's own `image` / `video` widget.
- **Crop + Rotate + Pad: feather softens the mask only.** Image Crop +
  Rotate + Pad and both Video Crop nodes also faded the picture into the
  fill colour, unlike Load Image + Pad. Outpaint models read that ramp as
  content: the Qwen 2.1 outpaint LoRA painted a darker band along a tilted
  edge, and LTX's IC-LoRA left feathered black bars unpainted. The stitcher
  kept the faded pixels too, so Stitch's colour match measured its drift
  against them and pulled the fill toward grey (colour error 3 → 18 on a
  straight pad at feather 24). The picture now keeps a hard edge against
  the fill at any feather; the mask, and the stitch blend built from it, are
  unchanged. Saved workflows with feather above 0 get a hard-edged `image`.
- **Stitch Inpaint's tone match no longer pulls a rotated outpaint toward
  the fill colour.** On a Crop + Rotate + Pad canvas that was rotated and
  padded (a canvas multiple's few extra pixels count), `color_match` read
  the rotation's empty corners as picture and shifted the whole fill, by
  up to 33 dE on a flat test. It now reads only picture pixels at each
  seam. Load Image + Pad and Crop For Inpaint stitch exactly as before.
- **Load Image + Pad no longer adds a strip along an edge you did not
  pad.** Rounding the canvas to Multiple put the leftover on the right and
  bottom whatever you padded, so the published Krea 2 Outpaint workflow
  (top and bottom padded, Multiple 16) grew a 6 px grey strip down the
  photo's right edge. Krea painted it flat and lighter, the feather opened
  the photo beside it to the sampler, and Stitch Inpaint's color match read
  the strip as a seam and darkened that band. The leftover now joins a side
  you padded (the right or bottom one when both are). Where you padded
  neither left nor right, or neither top nor bottom, a Budget scales the
  photo onto the multiple instead, keeping its shape, and without a Budget
  the photo loses those few pixels evenly from both edges; the node's
  canvas shows them as −N px. Saved workflows can come out slightly
  different: with only the left or top padded, the photo sits up to one
  multiple minus a pixel further right or down (15 px at 16, 63 px at 64);
  with a pair of edges unpadded, that side can be one multiple smaller
  without a Budget, and with one the photo's scale shifts a little, which
  can move either side by a multiple or so. The shipped examples pad every side and
  are unchanged. Crop + Rotate + Pad keeps the old rule for now.
- **Image Crop + Rotate + Pad: `stitch_blend` and `stitch_grow`.** The
  stitcher's blend was fixed at 32 px; it now has the clip node's two
  optional inputs (defaults 32 and 0), and the editor shows the same
  Inpaint & Stitch section with Show blend.
- **Crop + Rotate + Pad: rotating keeps the crop.** The crop keeps its size
  and stays over the same part of the picture, from the knob, the editor's
  slider, its number box and Reset rotation alike. The slider used to throw
  the crop away (a centred 1:1 crop jumped to the top), and the knob slid it
  off the picture as the canvas grew.
- **Crop + Rotate + Pad: the size explains itself.** A line under the picture
  names every step that sets the output size (`crop → pad → align → resize`),
  warns when the resize Step stretches the picture by more than 1% and when
  Align pads a strip of fill ahead of a resize, and the editor's panel lists
  the same steps. Ticking Resize on the node now shows the resize **Step** next
  to the megapixel budget.
- **Crop + Rotate + Pad: exact aspect sizes.** A crop at a locked ratio no
  longer loses a pixel to rounding (21:9, 9:21, source), so the size shown on
  the node always equals the run. A few saved crops come out 1 px larger.
- **Image Crop + Rotate + Pad: API prompts saved before the resize inputs
  existed validate again**; the four resize inputs are optional.
- **Video Crop + Rotate + Pad → Clip: one way to set the length.** The Fixed
  frames and Limit boxes are gone from the node face. OUT ends the clip, and a
  **Length** switch (off by default) sets it by a frame count instead: OUT then
  follows IN at that distance and the count survives a video swap. OUT always
  sits on the last frame the run outputs (Every nth and Snap included), where
  Limit used to end the clip short of it. Connecting `fixed_frames` or
  `frame_load_cap` hands the length to that input: the OUT handle goes away and
  only IN is left to set. No inputs changed; saved Limit values read as a
  Length, and an old Fixed frames value becomes one on the first edit.

## 2.2.0 - 2026-09-24

- **Save Image and Save Video save to the output folder itself by
  default** (`image_...`, `video_...`) instead of an `AusBoss` subfolder,
  and the example workflows save without a folder too. Saved workflows keep
  whatever prefix they already have.
- **The pack makes no network requests.** LoRA Loader's Civitai lookup is
  removed: the info-card button, its gear-menu switch and the server route.
  A `.civitai.info` sidecar already beside a LoRA, from an earlier lookup or
  another tool, still fills in the title, base model, Civitai trigger words
  and model link. The lookup's hash cache,
  `ComfyUI/user/ausboss/lora_hashes.json`, is no longer used and can be
  deleted.
- Recreate node and Replace with AusBoss nodes create links through one
  shared helper that calls LiteGraph's `connectSlots` directly: the same
  checks and callbacks as before, without the index-based connect call that
  the Registry scan reads as a network socket. Release preflight fails when
  shipped code contains an HTTP or socket client, or that connect call.

### Video

- Load Video, both video transform nodes and their previews count time from
  the video stream's first frame. Transport streams (`.mts`, `.m2ts`,
  `.mpg`) and MP4s whose video starts late loaded the wrong window or no
  frames at all; seeks now start from a keyframe, and audio stays in step
  with the picture.
- Video Crop + Rotate + Pad → Frame gains the megapixel resize the image
  and clip nodes have, as optional inputs so older API prompts still run,
  and both it and Image Crop + Rotate + Pad append `width` and `height`
  outputs.
- The three Crop + Rotate + Pad faces share one set of controls: a canvas
  row with fill colour, feather in pixels and the resize budget where the
  node has one, and Open editor | Reset crop | Reset. The image node's
  feather was an on/off box and had no fill colour; only it had a full
  Reset. Reset clears rotation, crop and padding and keeps fill, feather
  and Align.
- The video transform panels no longer vanish when the graph is zoomed out.
- Dropping an AusBoss-saved video on Load Video restores its trim and
  sampling values again; current frontends' own upload handler had taken
  the drop.
- Select Every Nth takes an optional `fps` and appends an `fps` output
  divided by nth, so a thinned clip keeps its duration.
- Stitch Inpaint no longer fails when a video model returns fewer frames
  than the stitcher holds (LTX keeps 8n+1).
- Save Video honours ComfyUI's `--disable-metadata`, and shows its CRF and
  Metadata rows only for the formats that read them.

### Image, mask and LoRA

- Load Image + Pad has a Reset padding button on its stage.
- Save Image: with `on_existing` set to error, the whole batch is checked
  before any file is written. Editing a legacy exact name no longer
  overwrites the filename prefix, the Browse popup no longer closes itself
  and closes on Esc, and Embed workflow is an off | embed pill like every
  other boolean on a card.
- LoRA Loader: a row skipped because its file is missing adds no trigger
  words (rows parked at strength 0 still do). Every number is a scrub
  control, including the gear menu's default strength and step and the
  info card's suggested range, which can be left at "any". The gear menu's
  Reset no longer folds separate CLIP strengths into the model strengths,
  and row edits enter undo history.
- Krea 2 Encode's tooltips and help describe both outpaint setups: VLM
  reference on for AnyPaint, off for Registered Outpaint.

### Pack-wide

- Replace with AusBoss nodes keeps the saved settings of missing nodes;
  current frontends give their placeholders stand-in widgets that it read
  instead, so every replacement started from defaults.
- Clicking a node's **?** badge no longer starts a drag; Run Timer, which
  has no title bar, has **About this node** in its menu.
- Copy buttons report a blocked clipboard instead of a false success (plain
  http on a LAN address has no clipboard API), and Show Text gets one.
- Messages that used a blocking `alert()` or only the console are toasts.
- Errors name the node you are using: Save Video, the Clip node, Stitch
  Inpaint and the padding nodes no longer borrow another node's name.
- Gear menu resets keep the settings that belong to the node itself.
  Compare's mode and Mask Refine's AUTO enter undo history.
- The optional live status and runtime badges sit above the left end of
  the title bar, clear of the frontend's own node-source badge.

### Examples

- Three new examples. Video Reframe and Slow Motion and Dataset Frames from
  a Clip need no models; LaMa Object Removal needs only `big-lama.pt`.
- The node tour and the watermark remover take the other examples' naming:
  `Video Node Tour (AusBoss)` and `Simple Video Watermark Remover (AusBoss)`.
- Loaders select the official file names from their download links and
  carry matching download info, so a fresh install finds every model the
  Workflow Note lists. The caption encoders link the Qwen3-VL 8B file they
  load, SAM3 Segment names ComfyUI-RMBG, and six LoRA Loaders save their
  missing-file rule.
- Krea 2 Outpaint turns VLM reference back on, the AnyPaint recipe its note
  describes, and works on a 1.6 MP canvas budget like Klein 9B Outpaint. At
  full size a big photo's canvas (4 MP) painted its new sky darker, creased
  at the corners and cut invented limbs at the old edge. The node tour thins with Select Every Nth and carries the rate
  through it.
- Every example has a valid id, opens at a zoom that draws widget text,
  drops other tools' leftover metadata, stores its named widget values in
  agreement with the loaded ones, and stops promising audio from the silent
  sample clip.

### Repository

- README: install through ComfyUI-Manager or comfy-cli, a corrected upgrade
  note, working commands for the optional extras, the pack-wide tools, and
  links to the changelog, contributing guide and security policy. Help
  pages that had drifted from their nodes are corrected, and the 1.2.0
  changelog heading is back.
- The Registry archive leaves out the README media (14 MB to 7 MB), and the
  preflight lists the real archive and holds it to a size budget.
- Publishing happens only when main's version changes, after the offline
  checks pass. Pull requests also run the standard-library Python tests, a
  JavaScript syntax check and ruff.
- A node API snapshot test fails when a released input or output is
  renamed, reordered, removed or newly required.
- Add SECURITY.md, CONTRIBUTING.md, issue and pull request templates,
  `.editorconfig` and `.gitattributes`; remove a finished checklist that
  was committed with 2.1.0 and two dated review reports.

## 2.1.0 - 2026-09-22

- LoRA absorption preserves repeated applications and upstream → stack →
  downstream order. Shared MODEL/CLIP paths, used auxiliary outputs, a bypassed
  destination or linked stack values leave the original loaders untouched.
- Rename the editor’s Reset all action to Reset transform and explain which
  settings it keeps. Keep the selected video frame during a transform reset
  so the picture and timeline stay in agreement. Document the Clip node’s original-frame output in README.

- Video Clip: add Fixed frames for an exact-length selection. Drag either
  handle or the highlighted band to move both ends together. Duration follows
  output fps; frame/audio counts stay aligned. Existing frame caps retain their
  maximum-limit behavior. Too-short sources report the required duration.

- Refresh related examples: Krea/Klein Outpaint and both image-guided H3 graphs
  describe their sources with tested Qwen3-VL caption paths. Krea reuses its
  own text encoder; Klein and H3 list the extra caption model download.
  Setup cards explain manual prompts and Krea's caption sampling settings.
- LTX Outpaint captions the unpadded original frame. H3 First + Last Frame
  no longer hardcodes the ending timestamp. Krea Studio includes LoRA trigger
  words, the LoRA Stack example saves a prompt sidecar, and the transform
  example compares results against the new original outputs.

- LoRA Loader: refresh restored rows when widget values arrive after node
  configuration, including undo, without switching workflow tabs.
- Video transform uploads stream into the input folder instead of buffering
  through the image-upload endpoint, allowing files over 100 MB.
- All Crop + Rotate + Pad nodes: add Crop / Pad mode, crop-only ratio locking,
  Reset crop, and pixel alignment on the node face. Image and frame nodes
  append stitcher and original outputs; the clip node appends original frames.
- Image Resize: new nodes start in megapixels mode; saved modes are retained.

- Add Qwen Image 2.1 Text to Image and Edit examples with numbered stage
  groups, model download cards, AusBoss size and seed controls, and PNG
  saving. Text to Image includes an empty optional LoRA stack; Edit uses
  source-matched Qwen conditioning and a before/after comparison.

- Video Crop + Rotate + Pad → Clip: distinguish source and output fps in
  the trim footer, including a connected numeric rate and Every nth.

- LoRA Loader: separate single-row removal from a red, trash-marked
  Delete all LoRAs action with confirmation. LoRA files are never deleted.

- LoRA Loader: absorb rgthree Lora Loader Stack and JPS Lora Loader nodes
  on either side of the connected model chain. Preserve disabled JPS rows
  and rgthree's linked strengths; refuse linked settings or an overflowing
  stack before bypassing the source loaders.
- Video Crop + Rotate + Pad → Clip: add optional `force_rate`, `start_frame`,
  `end_frame`, and `frame_load_cap` sockets. Connected frame bounds lock the
  matching timeline handle; a connected cap locks Limit. Rate conversion
  drops or repeats frames while preserving playback timing.
- Image Resize: add compact W/H labels beside the paired size fields.

- LTX 2.3 Video Outpaint example: disable Stitch Inpaint color matching,
  which can spread moving seam content into flickering dark or light bands
  across the generated area. Source restoration and blending remain on.
- LoRA Loader: right-click a row to insert an empty LoRA slot above or
  below it, preserving the order and settings of the existing stack.

## 2.0.2 - 2026-09-10

- The LoRA loader validates the SHA-256 used in its fixed Civitai URL and
  refuses redirects, so the lookup cannot follow another host.
- The completion chime is a small WAV generated in memory and played
  through an audio element, preserving the sound without WebAudio graph
  connections or a bundled audio asset.
- **Save Image writes only inside ComfyUI's output folder.** `output_dir`
  used to take any absolute path, so any client that can reach the
  unauthenticated `/prompt` route could make the server write an image and a
  caption `.txt` of its choosing into any folder ComfyUI can write,
  overwriting by default - one step from code execution through a custom
  node's `requirements.txt`. `output_dir` now takes a subfolder name inside
  the output folder, like ComfyUI's own Save Image; absolute paths, drive
  letters, `~` and `..` are refused before the run, and the card's path
  preview says so as you type. Workflows that saved into an absolute folder
  need a subfolder name instead.
- **Local path mode reads only ComfyUI's input, output and temp folders.**
  The 2.0.1 `AUSBOSS_TRANSFORM_LOCAL_PREVIEW` switch that opened the rest of
  the disk is gone; a refused path says where the video has to be.
- Save Image checks the complete image and caption destinations, and Save
  Video checks both the prefix and final file, rejecting symlinks that lead
  outside the output folder. Windows drive and alternate-stream syntax is
  rejected before filesystem access.

## 2.0.1 - 2026-09-09

- **Local path mode is opt-in beyond ComfyUI's folders.** The video
  transform nodes' `local_path` used to be read by every queued run, which
  means any client that can reach the unauthenticated `/prompt` route could
  make the server open any video on the disk. By default the mode now reaches
  only ComfyUI's input, output and temp folders, for queued runs and editor
  previews alike; starting ComfyUI with `AUSBOSS_TRANSFORM_LOCAL_PREVIEW=1`
  restores full-disk access on that server. Nothing else in the pack reads a
  path or contacts a host taken from a widget.
- **Video timeline overhaul (Video Crop + Rotate + Pad → Clip / → Frame).**
  The rail under the node's preview is now a real timeline: press or drag it
  to scrub a **playhead** on the node face, no editor needed, and the frame
  picker's face got the same rail for its output frame. IN and OUT are
  frames on the source's grid (the boxes take frame numbers; the stored
  seconds are derived and resolve back to exactly those frames), the
  playhead rides on a dragged handle so the stage shows the first or last
  frame the run keeps and stays there on release, and the bright part of
  the selection is what reaches the output after the frame limit and Snap.
  The editor's slider is replaced by the same rail, plus **Set IN / Set
  OUT** buttons and **I** / **O** keys. The Snap select no longer clips at
  the node's minimum width.
- **Scrubbing no longer flickers.** The storyboard tile only stands in
  while it is nearer the target than the frame already on the stage (with
  one keyframe per clip it used to be frame 0 on every pointer move), and
  storyboard tiles are now decoded at their target times instead of the
  keyframe before them. Two backend fixes: asking the scrub session for the
  frame it already decoded returned the frame after it, so every drag
  release landed one frame late; and served preview frames are kept in a
  small cache so revisiting a region costs no decode.
- **Swapping the clip no longer breaks the canvas.** Choosing another video
  used to reset the fill to grey, the feather to 24 and clear the padding -
  silently, since none of those showed on the node - which is precisely what
  the LTX outpaint LoRA cannot work with. A new source now keeps fill,
  feather, the resize budget, Snap and Limit, and is padded to the lit
  format chip; only rotation, crop and the trim window start over. Both
  video nodes also gained a canvas row under the format chips (fill swatch,
  feather, resize budget), so those values are visible and editable on the
  node face. A fresh clip node now starts outpaint-ready - black fill,
  feather 0 - and the editor's **Reset all** returns to the node's own
  defaults instead of the grey, feathered canvas the image nodes keep.
- **Aspect lock.** Tapping a lit format chip locks the format (padlock on
  the chip); crop and padding drags then keep the canvas at that aspect
  with the other axis's padding following, and a padding handle stops
  where the other axis would have to go negative. A third tap clears the
  bands and the lock. **Lock aspect** in the editor's Crop section is the
  same switch.

## 2.0.0 - 2026-09-07

- **Breaking: LM Studio Chat is removed.** The Registry identified an
  unrestricted server-side request through its workflow-controlled endpoint.
  The node, HTTP helper, frontend, help page, and tests are removed. Existing
  workflows using `AUSBOSS_NODES_LmStudioChat` must replace that node; a Text
  node can supply a fixed prompt where live chat is unnecessary. Other public
  mapping keys remain unchanged.
- Added Resolution Master, Seed, Workflow Note, Run Timer, and Video Crop +
  Rotate + Pad → Clip, alongside 15 organized example workflows.
- The README now includes eight visuals using actual editor screenshots and
  tested renders, including an animated video outpaint comparison.
- Release PRs now run offline validation and frontend tests in Actions. A
  separate Registry approval check reports the exact version's status and
  review reason after publishing, with manual rechecks that do not republish.

- Klein 9B Outpaint now samples the encoded padded image through a noise mask and uses a 64 px feather. Controlled comparisons showed a cleaner seam than the previous empty latent and 24 px feather; Stitch Inpaint still preserves the protected source exactly.
- Completed the public-pack readiness review: grouped README sections cover every public node; all example graphs have setup notes, stage groups, and matching thumbnails. Added the model-free Image and Video Transform example for both editors and Align Image. Corrected installed model selections, literal line breaks in the LoRA example note, card-driven layout overlaps, and the tour's sample and timing instructions.
- Load Image + Pad now uses a widget card for source/upload, fill, feather, alignment, and budget, with individually linkable exact padding controls. Text uses a growing multiline card, and Krea 2 Outpaint Model Patch exposes both reference placement and KV caching in its card.
- The watermark example keeps SAM3 detection while removing rgthree presentation helpers and the Easy Use frame-count display. Its setup card names ComfyUI-RMBG, and SAM3 unloads between branches to leave GPU memory for LaMa.
- Release preflight now checks saved links in both directions, stage containment, title-bar overlaps, and setup-note formatting. Backend tests have a process-isolated runner so ComfyUI stubs cannot leak between test files.

- **LoRA Loader 🆎** now stops on a missing LoRA by default: an enabled row whose file cannot be found fails validation before sampling with an error that names the file and says where the switch is, instead of warning and rendering without it — what scripted and agent-driven runs need. Gear menu → **Stop on missing LoRA** (API input `on_missing`, `"error"` by default or `"skip"`) restores the old warn-and-skip behaviour per node; graphs saved before the input existed get the default.

- Added rendered MiniMax H3 Text to Video and First + Last Frame examples, plus a model-free Resolution Master example. Corrected H3 duration rounding to never undershoot the requested seconds. Tested and corrected the Klein PixaOutpaint prompt and conditioning; the protected source interior remains pixel-exact.

- **Resolution Master 🆎** joins the public pack: an explicit orientation toggle, ratio chips, canvas handles, sub-1 MP budgets and an empty latent output. Corrected zoomed drags, bounded extreme ratios, linked-axis controls and restore behavior; removed the external font request.

- **Five new showcase workflows.** `Klein 9B Inpaint` (a painted mask
  through Mask Refine 🆎 and Crop For Inpaint 🆎, Klein 9B edits only that
  crop, Stitch Inpaint 🆎 puts it back), `Klein 9B Edit` (Image Resize 🆎
  sets the 1 MP working size and Image Size 🆎 keeps the output the
  source's shape), `Klein 9B Outpaint` (Load Image + Pad 🆎 on any side at
  once, PixaOutpaint in the LoRA Loader 🆎, a padded reference and masked
  Flux 2 starting latent),
  `MiniMax H3 Image to Video` (Image Resize 🆎 to H3's 768 px canvas,
  Float 🆎 + Math Expression 🆎 for the model's 17k+5 frame grid, the turbo
  LoRA model-only, Save Video 🆎 with the model's own audio) and `Krea 2
  Prompt from Image` (core Text Generate on the Krea 2 text encoder, Show
  Text 🆎, the prompt wired into Krea 2 Encode 🆎). Each opens with a
  Workflow Note 🆎 and ships a thumbnail; a masked copy of the sample
  picture joins `example_workflows/inputs/`. Every node in the pack now
  appears in at least one example, including the node tour.

- **Krea 2 outpaints on every side at once.** The `Krea 2 Outpaint`
  example is rebuilt around yijunwang2's **AnyPaint** LoRA
  (`krea2_anypaint_rank32`). The old one-axis rule was never a Krea 2
  limit: the patch's registered placement is the contract of the same
  author's Registered Outpaint LoRA, which was trained on a source spanning
  one whole canvas axis - and the shipped example did not load that LoRA at
  all. AnyPaint is trained the other way round: the grey-padded canvas is
  the reference, spread over the whole frame, and the sampler's noise mask
  keeps the known pixels, so left, right, top and bottom can grow in one
  pass. Krea 2 Outpaint Model Patch 🆎 gained an optional `placement`
  input for it - `source rectangle` (the default, the old behaviour) or
  `whole canvas` - and its help page explains which LoRA wants which.
  Saved graphs load unchanged.

- **Outpaint seams: no more dark band, no more corner diagonals.** A
  four-side outpaint used to show a faded band along the source's edges
  and 45° lines running out of its corners. Measured on the pier sample:
  the model paints the new area a few percent off the source's tone on
  every side (fill colour makes no difference), the feathered sampler mask
  smears that step into the band inside the source, and the pad feather
  merged its per-side ramps with a maximum, whose iso-lines crease at the
  corners and print as diagonals. Stitch Inpaint 🆎's `color_match` now
  reads the drift ACROSS each seam - the generated pixels just outside
  against the original pixels just inside, line by line - instead of
  inside the mixed band, and blends the sides by distance instead of
  picking the nearest, so the correction turns the corner smoothly and the
  band gets exactly the share the sampler gave it. Load Image + Pad 🆎's
  feather (and every stitcher built from it) now unites its ramps instead
  of taking their maximum: identical along a side, bilinear in the corner.
  Both outpaint examples run with `color_match` 1 again; their seam steps
  drop from 2-6 % to under 1 % of luminance.


- **Video Crop + Rotate + Pad → Clip 🆎.** The transform nodes' third
  member: one rotate, crop and pad applied to every frame of a trimmed
  video, with Load Video's `start_seconds` / `end_seconds`, `every_nth`
  and `max_frames`, and the same outputs (frames, the window's audio,
  frame count, fps, size, duration) plus the generated-area `mask` — so a
  clip can lose a border or a tilt, or grow the black bands a video
  outpaint paints into. It shares the frame picker's editor (the timeline
  picks the preview frame; scrubbing never re-runs the clip) and gains the
  image node's megapixel resize, which the editor now shows for any node
  that carries those widgets. Frames go through the transform in chunks
  with the queue's progress bar and cancel serviced between them. It also
  emits a **stitcher** (a ninth output, after the existing eight) built from
  the final resized frames, so Stitch Inpaint pastes the source back over a
  generated clip without a Crop For Inpaint node; the editor's right sidebar
  gained an **Inpaint & Stitch** section - blend ramp, a stage overlay of
  where the paste lands, and grow behind a disclosure - kept separate from
  the padding feather. The feathered paste mask is now one shared helper
  for every stitcher producer. A **Snap** select on the trim strip
  (`frame_snap`: free / 8n+1 / 4n+1) drops trailing frames to a count the
  video model keeps, so `frame_count`, the audio window and the stitcher
  match the clip that comes back; the showcase workflow wires the clip's
  size and count into the empty latent and snaps at 8n+1.

- **Transform nodes: drop a video, pad to a format in one tap, a sharp
  preview at any zoom, trim without losing the playhead.** A video file
  dropped onto Video Crop + Rotate + Pad (frame or clip) uploads and
  becomes the source, as core's upload widgets do for their nodes. A row of
  format chips right under every transform preview (16:9, 9:16, 1:1, 4:3
  ...) pads the whole source to that aspect with centered fill bands - the
  editor's Pad to aspect without opening it; the lit chip clears it again.
  The node preview's backing store now follows the graph zoom (up to 4x),
  so zooming in on the node no longer shows a blurry, pixelated stage.
  Dragging an IN/OUT handle now peeks at the frame under the handle and
  returns to the playhead on release, instead of moving the scrub bar and
  the saved preview position along with the trim.

- **Stitch Inpaint takes a shorter generated batch.** A stitcher built
  from more frames than came back is trimmed to the leading ones with a
  console note instead of failing after the run - video models keep 8n+1
  or 4n+1 frames and drop the tail. More inpainted frames than source
  frames is still an error.

- **Save Image redesigned as one card.** Folder with a Browse into the
  output folder, Filename, a live path preview that turns into the first
  file written after a run, the name tags as chips - Counter (on, the next
  free number for that stem, never a collision), Date, Time, Size and
  Batch # - PNG / lossless WebP (new) / lossless JXL pills, and an Embed
  workflow switch. Two link-only inputs: `filename` takes the exact name
  from upstream (its image extension swapped for the chosen format's, a
  blank value stops the run rather than inventing a name) and
  `caption_text` writes the paired .txt. The old widgets stay underneath in
  their saved order, so existing workflows load as they were and a legacy
  `exact_name` shows in the field tagged *exact*. Local names lose core's
  trailing underscore (`shot_00001.png`, not `shot_00001_.png`); numbering
  restarts at 00001 beside the old files without touching them.

- **Align Image drops its offset outputs.** `offset_x` / `offset_y` were
  never wired in practice; the node stops at image, width, height. A saved
  workflow that linked them loses those two links.

- **Select Frame, Mask Refine and LaMa Inpaint previews can be switched
  off.** A thin bar sits between the settings and the picture - the node's
  tools (Mask Refine's AUTO) on the left, a small `preview` switch on the
  right. Off, the picture's box is gone and the node is that much shorter;
  the switch stays where it was, and the node writes no file to the temp
  folder (a new optional `preview` input carries the choice).

- **Units live inside the scrub box** (`px`, `MP`, `×`), ahead of the
  chevrons, and every single-field row in a card reserves the same slot
  for one whether it has a unit or not, so the numbers down a card share
  one centre line - a `px` no longer nudges its number left of the row
  above.

- **Widget cards: the classic canvas widgets are gone from every node
  face.** Image Resize, Color Match, Stitch Inpaint, Crop For Inpaint,
  Mask Refine, Save Image, Save Video, Load Video, Align Image, Frame
  Interpolate, Math Expression, Select Every Nth, Split Batch, Select
  Frame, Merge Batches, Integer, Float, LaMa Inpaint, Krea 2 Encode and
  the Krea 2 Outpaint Model Patch now carry one compact card in place of
  the full-width rows with an arrow at each end: numbers are the pack's
  scrub control, short choices a segmented pill, long ones a select,
  booleans an off | on pill as wide as the other controls, hex colors a
  swatch. Rows that only mean something in
  one mode (a resize target's size, a pad color) show in that mode; the
  rarely-touched settings fold behind one disclosure (Crop For Inpaint's
  targets and extend, Save Image's exact-name and folder, Mask Refine's
  More). The widgets underneath are untouched - saved workflows, the API
  format and widget-to-input links work as before, and a row driven by a
  link dims out. Shared in `js/shared/widget_card.mjs`.

- **Links still land on card rows.** The frontend only draws a widget's
  input socket while a link is being dragged or once it is connected, at
  the widget's own place - which a hidden widget no longer had. Each row
  now lends its position to the widget it stands for: drag a link over a
  card and a socket appears beside every row that can take it, drop it on
  the row (the socket, the label or the field itself) and that widget is
  driven by the link, exactly as with the classic widget. One socket per
  row, so no row holds two linkable fields: Image Resize's width and
  height, Frame Interpolate's two rates and Save Video's fps and crf keep
  their side-by-side layout but their sockets sit with the node's inputs
  (under `image` / `mask`), where a link greys the field out like the old
  converted input; Crop For Inpaint's target and extend values, Mask
  Refine's levels and Load Video's size and every-nth / limit are single
  rows now, one socket each.

- **Math Expression: `a`, `b`, `c` are sockets.** The three values arrive
  on the node's left edge and take a `FLOAT` or an `INT` (an image width
  wires straight in); the card is the expression alone. An unwired value
  reads as 0. A workflow that had typed a constant into `a`, `b` or `c`
  should carry it in the expression instead - those boxes are gone.

- **Krea 2 Encode is one card.** The prompt, the negative prompt and the
  VLM reference switch sit in a single panel; the prompt box takes the
  node's spare height when it is dragged taller. The node is unchanged
  underneath: a plain two-prompt encoder without a VAE and reference, and
  an edit/outpaint encoder with them (checked both ways on a Krea 2 turbo
  render).

- **A node that loaded shorter than its new card grows on load.** A
  workflow saved before a card or the preview bar existed kept the old
  node height, which squeezed the panel under its floor and clipped it
  flat (LaMa Inpaint's preview box); the node now takes at least the
  height its widgets ask for.

- **LoRA Loader: the bar scale follows the enabled rows.** Switching a
  row off hands the shared strength scale to the strongest row still in
  play; the dimmed row's own bar clamps at the edge meanwhile.

- **Workflow Note 🆎: the card for sharing a workflow.** A big title, a
  Markdown how-to, the models the workflow needs with Download buttons
  grouped under the `📂 ComfyUI/models/<folder>` they belong in, the node
  packs it depends on, and the author's links — the note every shared
  workflow carries, without a second pack. Every model file and node pack
  on the card is checked against the install that opened it (teal dot and
  an *installed* pill when found, subfolders included; red dot and the
  Download button when not), so the person who downloaded the workflow
  sees what is left to do before the first run. A pencil opens the
  editor (form or raw JSON; *Detect from this workflow* fills the pack
  list from the open graph); the Banner layout turns the same node into
  a title label. Stored as JSON in one STRING widget; rendered as text,
  never HTML; only http(s) URLs become links.

- **Seed 🆎: the seed that remembers what ran.** One INT wire, one
  card: the number (click to type, ⧉ copies), a Random / Fixed / Step
  segment that drives the sampler's own after-generate control, and the
  buttons a run needs — New seed rolls and pins one, Use last run puts
  back the seed the last run actually used (reported by the backend, so
  it is right even after Random has already advanced the box) and pins
  it, ▾ lists the last eight. The history saves with the workflow.

- **Run Timer 🆎: a stopwatch for the whole queue.** One black readout
  with no title bar, no pack badge, no wires and no padding — the node
  is the display, painted by the node itself on the classic canvas, so
  it drags from anywhere and resizes by the corner with the digits
  scaling along (a DOM panel stands in under the Nodes 2.0 renderer).
  Starts on `execution_start`, ticks, holds the total at the end (amber
  while running, teal done, red failed); the last time saves with the
  workflow and the right-click menu lists the few before it.

- **Stitch Inpaint: `color_match`.** An outpaint often comes back a step
  lighter or warmer than the picture it extends, and the seam shows even
  when the content continues perfectly. The new 0..1 control measures
  that drift in the feathered band — where the sampler's pixels and the
  true pixels overlap, so it reads the model's own shift rather than
  comparing unrelated content — per padded side and per line along the
  seam (sky and water drift differently), smoothed — and pulls the
  pasted region back onto the original's tone before the blend. Source
  pixels stay bit-identical. Off by default; the outpaint showcase ships
  with it at 1.

- **Panels hide their storage widgets under Nodes 2.0 too.** The Vue
  renderer ignores the classic canvas collapse and filters widgets on
  its own `options.hidden` flag, so the Seed card, the Workflow Note, the
  LoRA loader and Load Image + Pad all showed their raw storage widget
  above the panel there. The shared hide helper now throws both switches.
  Run Timer's Nodes 2.0 fallback also drops the renderer's 225px minimum
  width and its footer badge, so the readout stays the whole node.

- **The Registry archive stops shipping the workshop.** A documented
  `.comfyignore` keeps tests, offline scripts, CI and the developer docs
  out of the published zip (comfy-cli's packer honours it),
  which also removes the test fixtures the Registry scanner kept flagging.
  `release_preflight.py` now checks the file covers those paths and never
  swallows a runtime one, parses every example workflow, and pairs each
  thumbnail with its workflow; the stale thumbnail generator is gone.

- **Showcase workflows** in `example_workflows/`, four graphs on
  ComfyUI core plus this pack and nothing else. **Krea 2 Studio**: draft,
  then refine - the plain Krea 2 Turbo draft goes through a learned 4x
  upscaler, Image Resize lands it on a 2.3 MP budget, and a second
  KSampler repaints it at denoise 0.15 with the same prompt and seed
  (measured against plain resize, learned-only, pixel-pass and
  latent-upscale routes on a portrait, a tarot illustration and a street
  scene: 0.12-0.2 is clean, 0.3 speckles skin, latent upscale is worst);
  Color Match keeps the draft's tone, a gentle core sharpen finishes,
  Compare A/B shows final against draft, and every stage bypasses on its
  own (each combination verified to execute); about 15 s on a 5090. An
  **LTX 2.3 video outpaint** that turns a 9:16 clip into 16:9 - the clip
  node pads the black bars an outpaint IC-LoRA paints new scene into,
  core LTX nodes only (`LTXV Add Guide` + `Get IC-LoRA Parameters`, no
  Lightricks pack), then Stitch Inpaint puts the original frames back
  from the clip's own stitcher with `color_match` and Save Video keeps
  the clip's audio; about a minute for 97 frames at 1280×704 on an RTX
  5090, with a 9:16 sample clip in `example_workflows/inputs/`. Plus the
  Krea 2 one-axis outpaint and a Krea 2 text-to-image with the LoRA
  Loader, each with a matching preview JPG and `properties.models`
  download metadata on the loaders so ComfyUI's own missing-model check
  offers the files too.

## 1.3.0 - 2026-08-31

- **LoRA Loader: strength bars you can grab.** Every named row paints a
  center-zero bar behind its name — teal right of center for positive model
  strength, muted red left for negative, a brighter cap at the value's edge —
  on one shared scale (the stack's largest magnitude, floored at 1.0) so the
  everyday 0..1 range reads absolutely and one strong row rescales the whole
  stack instead of clipping. The name is also a scrub surface: drag it to
  change the strength, bar riding along; a plain click still opens the
  picker. Both have gear-menu off switches.

- **LoRA Loader: absorb the loader chain.** A gear-menu action walks the
  model chain on both sides of the node and lifts every recognized loader —
  core `LoraLoader` / `LoraLoaderModelOnly`, rgthree's Power Lora Loader,
  Pixaroma's loader, another AusBoss loader; Reroutes walked through — into
  the stack, appended below your existing rows in chain order, then
  bypasses the originals, so an old
  workflow's loader daisy-chain collapses into one node without changing
  what the graph computes. Names resolve against this install's list,
  duplicates are skipped not doubled, a fan-out stops the downstream walk,
  and a row imported with unequal model/CLIP strengths flips that node into
  separate-strengths mode so the difference stays visible.

- **LoRA Loader: moved and missing files just work.** A row whose file
  moved folders resolves by name at run time (exact → unique
  case-insensitive path → unique basename, one console note) and shows a
  dashed border naming the file the run will use; a genuinely missing LoRA
  warns once and skips its row instead of failing the whole run, and
  validation no longer blocks the queue over a missing file. The bar's new
  reconnect button — and ComfyUI's own R refresh, quietly — re-checks the
  list and rewrites repaired rows in place. Thumbnails, the info card, and
  range lookups all use the resolved name.

- **LoRA Loader: row awareness.** Rows show just the file name by default
  (full path in the tooltip, folders kept in the picker; gear switch to
  restore), and any LoRA loaded on two rows wears an amber duplicate ring —
  same basename under different folders is deliberately not flagged, since
  the stack would truly load both files.

- **LoRA Loader: the master pill remembers.** It now cycles mixed → all on
  → all off → back to the mixed setup it destroyed; every hand-made row
  toggle refreshes the memory, so an accidental master click is always one
  more click from home.

- **LoRA Loader: the control bar rides the slot band.** The
  templates/master/reconnect/gear cluster moved up into the empty middle of
  the output-slot band, cutting ~52px of dead space from every node; slot
  dots stay wirable beside it. The add button is now **+ LoRA** and lives
  inside the stack container, pinned to its bottom edge. Strengths are
  unified by default on every new node — the separate-strengths switch is
  per-node and no longer leaks into the stored default.

- **The README stops advertising a stale release.** The front-page badge
  said 1.0.0 through two releases; it is now a dynamic shields.io badge
  that reads the version out of `pyproject.toml` on main at view time, so
  it can never go stale, and `release_preflight.py` gained a third check
  that keeps it the dynamic kind (a hardcoded badge fails preflight). The
  README also names the real ComfyUI-floor key (`requires-comfyui`).

- **Image Crop + Rotate + Pad: resize the output to a megapixel budget.**
  A new resize block (off by default) scales the transformed result to a
  pixel budget with core Scale Image to Total Pixels semantics — megapixels
  × 1024², aspect preserved, each dimension rounded to `resolution_steps` —
  using the chosen filter (lanczos, area, bicubic, bilinear, nearest-exact);
  the mask always resizes bilinear so feathered edges cannot ring. The big
  editor gains a Resize output section and its status names the exact
  resized size; appended after the stable V1 widgets, so saved workflows
  keep loading.

- **Image Crop + Rotate + Pad: a quick row under the canvas.** Reset
  (rotation, crop, and padding in one click), a Feather on/off that
  remembers the amount it turns off, and the Resize toggle with its
  megapixel box — the everyday knobs without opening the editor.

- **Image Crop + Rotate + Pad: the size readout moved off the pixels.**
  The output dimensions now sit centered just below the image (flipping
  above when the bottom edge leaves the stage) instead of overlapping the
  corner of the picture being judged, and they show the resize target too:
  `576 x 1024 → 768 x 1344`.

- **Scrubbable numbers become a pack standard.** The LoRA loader's strength
  box grew into a shared control (`js/shared/scrub_input.mjs`): drag the
  value to scrub it, click to type an exact value, chevron arrows step,
  Shift is always the fine step. First adopters are the Image Crop + Rotate
  + Pad megapixel boxes (quick row and editor) and the editor's resolution
  steps; new numeric fields use it by convention.

- **LoRA Loader: drag-to-reorder actually drops now.** The row preview
  reparents the row mid-drag, and a reparent silently releases pointer
  capture — so the pointerup never landed, the drop never committed, and the
  row rode the cursor until a re-render snapped it back. The gesture now
  listens on the window for its whole lifetime instead of trusting capture.

- **LoRA Loader: step arrows on every strength box.** A third way to set a
  strength next to scrubbing and typing: small up/down chevrons step by the
  configured step (default 0.05); Shift steps by 0.01. Out-of-range tinting
  and the suggested-range tooltip carry over to the new box.

- **LoRA Loader: layout matches the hand.** The templates, stack toggle,
  on-count and settings now sit together in one bordered cluster directly on
  top of the row stack, and **+ Add LoRA** is pinned to the node's bottom
  edge, where it stays however tall the node is dragged — the row stack
  flexes in between. The third output was renamed `trigger_words` →
  `triggers` for a narrower slot label; output links ride slot indices, so
  saved workflows reconnect unchanged.

- **LoRA Loader: Civitai lookup actually completes.** The fetch read the
  response with a single `StreamReader.read(n)`, which returns whatever the
  buffer holds — the first ~1KB TCP chunk — not the full body. A real hit is
  ~150KB of JSON, so every successful lookup died mid-parse as "Civitai
  lookup failed" while only the 404 path worked. The body is now accumulated
  to EOF with the size cap enforced per chunk.

- **LoRA Loader: calmer picker hover.** Moving the mouse down the LoRA list
  used to rebuild the whole list on every row crossed — repositioning the
  popup, blinking the hover thumbnail, and risking the click landing on a
  detached row. The highlight now moves by class swap only.

- **Fixed the clipped flat edge under the LoRA stack — and the same latent
  bug pack-wide.** The frontend mounts every DOM widget's element inside a
  ~10px frame, so the element gets ~20 fewer CSS pixels of height than the
  layout allocates; the LoRA panel demanded its exact pixel sum with only
  10px of slack, so the stack's rounded bottom border was clipped flat on
  every render. The panel now follows the node's height (`fillNodeHeight`)
  with a floor that carries the frame allowance — now a shared
  `WIDGET_FRAME` constant — and the same allowance fixed Load Video's trim
  strip (clipped by 22px at minimum height) and Compare's caption row
  (shaved by 2px). The Video Crop + Rotate + Pad fallback panel also gained
  the width guards every other panel already had.

## 1.2.0 - 2026-08-27

- **New: Replace with AusBoss nodes 🆎 (prototype).** A canvas-menu and
  command-palette action that finds third-party nodes in the open workflow —
  missing-node placeholders and installed types alike — and offers to swap
  the ones this pack can stand in for: VHS Load Video/Video Combine, KJNodes
  ColorMatch and GrowMaskWithBlur, LayerStyle LaMa, and the easy/Derfuu
  image-size nodes. Nothing changes silently: a preview lists every
  candidate with a per-node opt-out, widget values translate across (VHS
  format ids to Save Video 🆎 formats, KJ color methods to lab/mkl/histogram,
  frame trims to seconds where the rate is known), and anything that cannot
  carry losslessly is flagged in the preview instead of guessed — a
  frame-index trim without a known fps stays at the default with a "check
  trim" note. Each swap remaps links by declared name/slot mapping, rolls
  back on failure, and the whole apply is one undo step. Nodes with no
  equivalent (model loaders, WanVideo pipeline nodes, controlnet
  preprocessors) are listed with the reason they are refused; multi-node
  swaps are declared but wait for phase 2. The map and its widget
  translators live in `js/shared/replace_map.mjs` under node:test coverage.

- **New node: Image Resize 🆎.** The single most common reason a shared
  workflow drags in a heavy pack, as one dependency-free node: target an
  exact width+height, a longest or shortest edge, a megapixel budget, or a
  scale factor, then stretch, fit, cover-crop, or pad when the aspect
  changes — pad fills with a color and marks the new bars as 1.0 in the
  mask output, the pack's usual generated-area contract. `divisible_by`
  snaps the result to a clean multiple (16 for WAN), 0 in a size widget
  keeps the source, an optional mask rides through the identical
  transform, and resampling is lanczos (PIL, in float), bicubic, bilinear,
  nearest, or area.

- **Added the Utility group** — nine small nodes for the gaps that used to
  mean installing a 200-node pack for a text box: **Text 🆎**, **Integer 🆎**
  and **Float 🆎** (typed constants on their own wires), **Show Text 🆎**
  (shows the string it receives on the node face — selectable for copying,
  saved with the workflow — and passes it through), **Math Expression 🆎**
  (arithmetic over a/b/c with FLOAT and INT outputs, parsed with `ast`
  against a whitelist and never `eval`'d, so a shared workflow cannot
  smuggle code through it), **Select Every Nth 🆎**, **Split Batch 🆎** and
  **Merge Batches 🆎** (IMAGE-batch thinning, splitting and joining, with an
  explicit resize policy instead of a silent one when sizes differ), and
  **Free Memory 🆎** (a wildcard passthrough that unloads comfy's models and
  empties the CUDA cache between heavy stages — every step fail-soft and
  imported at run time, so a core API move skips the step instead of
  deleting the node).

- **Video I/O polish: format-aware Save Video, drop-to-restore, an honest
  Load Video label.** Save Video's face now follows the chosen format —
  `crf` hides for `mov prores`, `mkv ffv1` and `gif`, which ignore it, and
  `save_metadata` hides for `gif` and `webp`, which cannot carry it; hidden
  widgets keep their position and value, so saved workflows are untouched
  and switching back restores the number. Dropping a video onto a Load
  Video node (as opposed to onto empty canvas, which still restores the
  whole embedded workflow) makes it that node's source — copied into the
  input folder, identical re-drops reusing the existing file — and an
  AusBoss save also restores the trim, `every_nth`, `max_frames`, sizing
  and FRAME values its embedded workflow stored. And since the preview
  cannot re-render frame drops, its label now reports what one Run will
  actually load — `0:04.0 of 0:10.0 · 48 frames @ 12 fps`, or
  `1 frame at 0:05.2` in FRAME mode — computed from the source's probed
  frame rate with `every_nth` and `max_frames` applied, and omitted rather
  than guessed when a deciding value arrives over a link.

- **LoRA Loader: rows drag to reorder.** Every row grew a dotted grip; drag it
  and the stack shuffles live under the pointer, committing to the serialized
  widget only on drop — an abandoned drag never dirties the workflow. LoRAs
  apply in row order, so order is part of the recipe; the right-click Move
  up/down items remain for one-step moves.

- **LoRA Loader: hover thumbnails on rows, not just in the picker.** Hovering
  a row's name floats the LoRA's sidecar preview image beside the cursor, the
  same way the picker list already did; both now share one floating element
  that follows the pointer and flips sides at the screen edge. It appears only
  once the image has actually loaded, so a LoRA with no preview file shows
  nothing instead of an empty bordered box, and nothing on the node ever
  shifts.

- **LoRA Loader: the info card states the file's size and modified date**,
  read from disk by the same route that serves its trigger words — quick
  ground truth for "which of these two 143 MB epochs is the newer one".

- **New node: Save Image 🆎.** PNG or lossless JPEG XL (optional
  `pillow-jxl-plugin`, listed as the pack's `jxl` extra), workflow
  embedding on or off — and an `exact_name` mode that saves under exactly
  that filename with no counter suffix, so a caption or edit pass keeps
  the source file's name: `photo123.jpg` in, `photo123.png` out, paired
  with the `photo123.txt` sidecar the optional `caption` input writes.
  `on_existing` decides overwrite/skip/error, `output_dir` accepts a
  subfolder of ComfyUI's output or an absolute dataset path, and the node
  returns the saved `file_path`. Classic prefix+counter saving that never
  overwrites remains the default.

- **The registry description now names the nodes.** Manager search matches
  against the description text, so "a curated collection of polished
  nodes" told searchers nothing — it now lists every node family, and the
  keywords grew to match.

- **Image Resize never invents pixels unless explicitly asked.** In every
  target mode except `width+height` the box is derived from the source's
  own aspect, so there is nothing to letterbox against — yet `pad` used to
  answer a `divisible_by` snap by inventing a sliver of bar (one bottom
  row on an 855×480 source at longest_edge 512, /16). All scale-derived
  modes now resolve the snap the way `fit` always has: an invisible
  sub-half-step resize, a black mask, nothing for the user to think
  about. Bars — and white in the mask — can only appear when a
  `width+height` box that disagrees with the source is combined with
  `pad`, which is the one place they are the explicit request.

- **Added `example_workflows/ausboss_node_tour.json`** — a model-free tour
  that wires 17 node types into one runnable graph: load and thin a clip,
  split and rejoin the batch, pad-resize with the bars masked, de-flicker
  against the first frame everywhere except those bars, retime back to
  double rate, free VRAM, and save — with the fps, frame budget, filename
  prefix, and CRF all arriving over wires from Math Expression, Image Size,
  Text, and Integer nodes, the saved path landing in Show Text, and first
  vs last frame in the A/B panel. Pick any video and Queue; nothing else
  is required.

- **The flagship node color deepened to slate-teal.** The pack-wide default
  scheme now pairs a deep slate-teal title (`#14424d`) with a softly lifted
  near-black body (`#161f21`) — quieter on a busy canvas than the original
  bright teal. Nodes in saved workflows still wearing the old pair upgrade
  automatically on load (`LEGACY_SCHEME_PAIRS`); colors a user picked by
  hand are untouched, as ever.

- **An optional completion chime.** A new off-by-default setting
  (🆎 AusBoss → Notifications → Completion sound) plays a soft two-note
  WebAudio chime when the prompt queue empties, so a long video render can
  run unwatched in another window. No audio asset ships; the tone is
  synthesized on the spot.

- **Stale text and metadata cleaned up across the pack.** Image Compare
  A/B's description and tooltip now describe the A/B toggle instead of the
  removed hold mode; Krea 2 Outpaint Model Patch gained the `RETURN_NAMES`
  its socket label was missing; `seek_mode`, `crop_x`/`crop_y`, and the four
  `pad_*` inputs gained the tooltips the pack's own rules require; Frame
  Interpolate no longer answers a "rife" search it cannot honor; and LaMa
  Inpaint moved into the Inpaint category beside its crop/stitch companions.

- **Four nodes gained the outputs real workflows kept asking for.** Stitch
  Inpaint now also returns `blend_mask` — the feathered paste band in
  original-image coordinates, so the docs' own stitch-then-Color-Match loop
  wires directly. Save Video, which had no outputs at all, returns the saved
  file's absolute path for chaining. Select Frame accepts negative frame
  numbers counting from the end (`-1` is the last frame — the
  feed-the-last-frame-to-I2V move). Image Size adds a `count` output for the
  batch size. All outputs are appended, so saved workflows load unchanged.

- **Six help pages caught up with their nodes.** Color Match's page (which
  still described a single-method node), Align Image, Crop For Inpaint (ten
  undocumented inputs), Load Image + Pad (the Krea 2 outputs), LM Studio
  Chat (the history output and gear-menu controls), and Load Video
  (every_nth / max_frames) now match what ships.

- Fixed `tests/test_inpaint_crop_helpers.py` ending its direct run at a
  mid-file `unittest.main()`: the two canvas-stitcher test classes defined
  below it never executed. The block moved to the end of the file; all 68
  tests (up from 57) run and pass.

- **Load Video can pick a single frame.** A FRAME button on the preview turns
  the trim strip into a frame picker: only the frame at the marker loads, as a
  one-image batch ready for image workflows. Click or drag the rail to scrub,
  or type an exact time into the AT field; playback runs the whole source
  freely while picking, and the trim window comes back untouched when the
  toggle turns off. Backed by a `single_frame` widget appended after the
  existing inputs, so saved workflows keep loading unchanged.

- **Image Compare A/B: nothing is drawn over the picture any more.** The
  status chip that sat in the top-left corner carried the resolution and a
  hint about how to use the panel; it covered part of the image to say
  something you only need once. The resolution moved to a caption centred
  under the panel, and when the two sides are different sizes both are named
  there - the panel scales them to fit, so nothing else on screen would show
  it. The empty and error states still use the middle of the stage.

- **Image Compare A/B's HOLD became an A/B toggle.** Press-and-hold meant the
  comparison only existed while a mouse button was down. Each click now swaps
  the whole panel and the button says which side you are looking at, so you
  can flick between them - which is how a small difference actually becomes
  visible. A workflow saved on `hold` opens on the toggle it became rather
  than dropping back to slide.

- Updated `example_workflows/simple_video_watermark_remover.json`: the
  overview still credited `SimpleWatermarkRemover` (the deprecated
  compatibility id) rather than LaMa Inpaint 🆎, still called the node Refine
  Mask, and its GitHub link pointed at `github.com/auboss`, which does not
  exist. It also gained model-setup and requirements sections, consistent
  node titles, and the mask settings its single-frame test was missing - that
  path shipped with every Mask Refine control at zero, so the frame it
  previewed was not the result the full run would produce.

- **Renamed Refine Mask 🆎 to Mask Refine 🆎.** The mapping key
  (`AUSBOSS_NODES_RefineMask`) is unchanged, so saved workflows are unaffected,
  and "refine mask" is now a search alias. ComfyUI's node search cuts at 64
  results and only ranks a name that STARTS with what you typed near the top -
  as "Refine Mask" this node came 121st for "mask" and was never on screen.
  It is 15th now. Search aliases cannot fix this on their own: the frontend
  indexes them but drops them from that ranking because they are a list rather
  than a string, so they decide whether a node is found at all, not where.

- **Mask Refine, LaMa Inpaint and Select Frame preview their own result**, in
  a panel that now follows the node's height like every other stage in the
  pack. It was pinned at 140px, correctly, while it showed a small thumbnail
  of the node's INPUT; showing the result makes it a viewport onto a picture,
  and the guard that classifies panels as growing or fixed has been updated to
  match - moving a panel between those two sets is now explicitly the call to
  review whenever what a panel displays changes, not only when one is added.
  The panel used to show whatever fed the node's input, which is nothing at
  all when a segmentation node is upstream - Mask Refine's panel was blank
  however the mask turned out. Each now returns its result as a preview and
  the panel shows that, falling back to the input thumbnail before the first
  run. ComfyUI's own preview for these nodes is stood down, so the picture
  appears once, in the panel, instead of also underneath the node.

- **Fixed: LaMa Inpaint finished a single image with an empty panel.** Frame
  previews were only attached when the batch had more than one frame, on the
  assumption that one image would preview through the output path - which
  does not exist for a node that is not an output node.

- **Mask Refine opens on `expand` and `blur`**, with `fill_holes`, `smooth`,
  `black_point`, `white_point` and `edge_refine` behind a **MORE** button.
  Hidden widgets keep their values and their saved order, so nothing changes
  for a workflow that set them. A new **AUTO** button sets `expand` and `blur`
  from the mask's size, scaled off the 8/4 that was hand-tuned for the video
  watermark workflow at 576px: a feather is a fraction of the picture, not a
  fixed pixel count.

- **Save Video gained formats, pingpong and a metadata switch.** Alongside
  mp4 h264/h265 and webm vp9 there are now `mp4 h264 nvenc` and
  `mp4 h265 nvenc` (GPU encoding), `webm av1`, `mov prores` (ProRes HQ),
  `mkv ffv1` (bit-exact lossless), `gif` and `webp`. `pingpong` bounces the
  clip for a seamless loop without repeating the turnaround frames, and
  `save_metadata` turns off embedding the prompt and workflow. Both are
  appended after `format`, where positional widget values cannot shift.
  `fps` steps in whole frames now but stays a FLOAT - an INT would refuse
  Load Video's `fps` link and would round 29.97 to 30, drifting picture away
  from audio. `mov` files now carry the embedded workflow too; they silently
  did not before.

- Removed Save Video's **↻** reload button. It only ever re-fetched the
  preview already on screen, and after a page reload there was no saved file
  in memory for it to fetch at all.

- **Frame Chooser 🆎 was removed from the public pack**
  (`AUSBOSS_NODES_FrameChooser` is gone). Pausing the graph for an
  interactive pick is a bigger surface than the rest of the pack - a server
  route, a resumable pause, a panel that has to survive a reload - and it has
  open issues that are not worth holding a release for. A saved workflow
  using its id will report it as missing.

- Renamed **Video Crop + Rotate + Pad 🆎** to **Video Crop + Rotate + Pad →
  Frame 🆎**. The old name reads like it transforms a clip; it takes one frame
  out of a video and returns a single image, and the editor's timeline is there
  to *find* that frame rather than to trim a range. "grab frame", "extract
  frame" and "frame from video" join the search aliases. The mapping key
  `AUSBOSS_NODES_VideoCropRotatePad` is untouched — it is the
  workflow-compatibility contract — so saved workflows are unaffected.

- Video Crop + Rotate + Pad 🆎: the preview no longer stretches when the node is
  resized. Its canvas is CSS-stretched to whatever box the panel is given, but
  the backing store is only re-sized when something draws — and the panel's
  resize observer sat inside an `image`-only branch next to the interactive drag
  handlers, so the image node redrew on resize and the video node, a passive
  preview with no other reason to redraw, kept painting its last frame into a
  box that had changed shape. Latent until panels started taking the node's
  leftover height, because before that the box could not change shape without a
  width change forcing a relayout. A test now fails if the observer is gated on
  node kind again, or if a canvas-painting panel ships without one.

- Added **Krea 2 Encode 🆎** and **Krea 2 Outpaint Model Patch 🆎**.
  Together they make Krea 2 outpaint the source instead of
  painting something next to it: the encode attaches reference latents to the
  positive conditioning (and emits the negative from the same node, so a turbo
  graph at CFG 1.0 stops carrying a second text encode that does nothing), and
  the patch registers those reference tokens into the target grid at the
  rectangle the stitcher records. Reference latents with no position are only
  a style hint — the model borrows the look and reinvents the content, which
  is the failure this pair fixes.

  The patch reaches into comfy's flux attention layers, so it imports them when
  you run it rather than at startup: a core release that moves one surfaces as
  an error on that node instead of deleting it from the menu and leaving saved
  workflows reporting it missing.

- Krea 2 Outpaint Model Patch 🆎 warns when the source is padded on **both**
  axes. The model places the source spanning one whole canvas axis; the
  reference pipeline splits anything else into two passes, and doing it in one
  is not a slightly worse result — the extended region breaks up. The warning
  reports the spare pixels on each axis, because the usual cause is not a
  deliberate second pad but `canvas_multiple` rounding the other axis up by a
  few pixels, which breaks the span just as completely.

- Load Image + Pad 🆎 gained a `reference` output — the unpadded source, fitted
  to a 384px long edge and a multiple of 16, ready for reference conditioning.
  It is **appended** after `stitcher`, not inserted, because a workflow stores
  links by output slot index and anything else would silently rewire every
  saved graph.

- The stitcher now records where the source sits on the canvas, as
  `source_bbox` in pixels and `bbox_normalized` in 0..1. Padding knows the
  rectangle exactly, so it rides along with the canvas rather than on a
  parallel wire that can be left unplugged. Stitching itself never reads
  either key, so an older stitcher still stitches identically.

- Removed **Drop Shadow 🆎** (`AUSBOSS_NODES_DropShadow`). The result never
  looked like a real cast shadow — a mask offset, grown and blurred has no
  contact darkening and no perspective, so it read as a sticker halo rather
  than something in the scene, and that is a limit of the approach rather than
  a tuning problem. A saved workflow containing the node will report it as
  missing on load; delete it, or composite the shadow in an image editor.

- Removed **Pad Image 🆎** (`AUSBOSS_NODES_PadImage`). Load Image + Pad 🆎 does
  the same job from the same stage and starts from the file, so keeping a
  second node whose only difference was taking an IMAGE wire earned its slot in
  the menu twice over from one idea. A saved workflow containing it will report
  it as missing on load. The padding helpers, the modes and the mask are
  unchanged — they were always shared, and Load Image + Pad keeps all of them
  plus feather, canvas rounding and the megapixel target.

- Load Image + Pad gained a `stitcher` output, so an outpaint can
  put the source back exactly. Feed it to the existing **Stitch Inpaint 🆎**
  with the sampled result and every pixel outside the padded band comes back
  bit-identical to the input — only the new padding is the model's work, which
  is what stops a full-canvas sample from quietly resoftening the whole photo.
  No new node: padding now builds the same stitcher shape Crop For Inpaint
  emits (the crop is simply the whole canvas), so one stitch node serves both.
  The output is appended last, so saved workflows keep their existing links.

- Compare: the A/B stage now grows when you drag the node **taller**, not only
  wider. Its panel declared a `computeSize`, and the widget layout gives any
  widget that defines one a fixed height and leaves it out of the leftover-space
  split — so the stage was sized purely from the node's width (capped at 520px)
  and extra height became dead space under the image. It now declares only a
  minimum, which puts it in the split and lets it take the height that is left.
  The node also opens at a 16:9-ish default instead of inheriting one from the
  removed calculation; saved workflows keep their own size.

- LoRA Loader: the "wrong base model" warning now *measures* the result instead
  of guessing from names. It compares comfy's applied-patch count across the
  model and CLIP before and after each row, and warns — naming the LoRA — when
  a row patched nothing, which is what a mismatched LoRA actually does. The old
  check keyed off comfy's model *class name* against a hardcoded table that
  covered 8 of the 81 classes comfy ships, so on anything newer than Flux
  (Krea 2, Qwen, WAN, LTXV, Z-Image, Chroma, HiDream, …) it read "unknown" and
  silently skipped the check; an SD 1.5 LoRA on Krea 2 did nothing to the image
  and said nothing about it. The new check needs no table, no LoRA metadata,
  and works on every model family.
- LoRA Loader: a LoRA's declared base model is read only from the declarative
  metadata keys. `ss_sd_model_name` is the trainer's source *filename*, and
  mining it for substrings labelled any `..._v1.safetensors` as SD1.5 and
  anything with `xl` in the name as SDXL — a wrong label on a working LoRA.
  Families newer than the known-name table now show what the file declares
  (`krea2`) instead of nothing.
- LM Studio Chat: reasoning that the server returns in its own
  `reasoning_content` field now reaches the `thinking` output. Reasoning models
  report two ways — inline `<think>` tags inside the content, or that sibling
  field (what LM Studio sends for gemma/qwen-style hybrids) — and only the
  first was read, so with those models the entire reply landed in a field the
  node never looked at and `text` came back silently blank.
- LM Studio Chat: an empty answer now says why instead of returning "". When
  the model produced reasoning but no answer, the node reports whether it ran
  out of tokens mid-thought (naming the max_tokens budget it hit) or simply
  answered nothing, and points at the fix. A reasoning model can spend an
  entire small token budget thinking, which read as "the node is broken".
  instead of magic numbers. Each of Top-p, Top-k, Min-p, Repeat penalty and
  Presence penalty has a checkbox, a reset button that appears once you change
  it, and — for the 0-1 ones — a slider beside the number. Ticking one on
  starts from LM Studio's own default (top-p 0.95, top-k 40, min-p 0.05,
  repeat 1.1) rather than the value that means "off", and ticking it back on
  returns the value you had before. Unticked still sends nothing, so the
  payload, the widgets, and existing workflows are byte-for-byte unchanged;
  what changed is that "off" now looks off instead of requiring you to know
  that top-p 1 happens to mean off.
- Settings menus: editing one row no longer reverts the others. The menu seeds
  from the open node's values, but each save handed back a value set rebuilt
  from stored defaults, so changing any one setting silently replaced every
  other row with whatever the stored default was — visible as a value quietly
  reverting on a node whose saved workflow differed from those defaults.
- LoRA Loader: fixed the templates popover — a blanket `.ausboss-lora-menu
  button` rule outranked the specialized buttons inside it, forcing them to
  `width: 100%`, which clipped **Save** off the panel edge and stretched each
  saved row's delete `×` across the whole row. The rule now targets only the
  menu's direct children, which are the plain list rows. Action buttons also
  read as buttons: matching 26px height with the name field, a border, and
  pressed/keyboard-focus states.

## 1.1.1

- Registry metadata only; no node behaviour changes. The ComfyUI version floor
  now actually reaches the registry: comfy-cli reads it from a `[tool.comfy]`
  key named `requires-comfyui`, and the pack had been declaring
  `supported_comfyui_version`, which is silently ignored - so 1.1.0 published
  with an empty floor and Manager would not have refused an install on an
  incompatible core.
- Declared `Operating System :: OS Independent` so the registry records the
  supported-OS list. Accelerator classifiers are deliberately omitted rather
  than asserting untested hardware.
- License publishes as a readable name instead of the literal string
  `{"file": "LICENSE"}`. The LICENSE file itself is unchanged, still MIT.


## 1.1.0

- Image Crop + Rotate + Pad: the node's compact preview is now the editor stage in miniature — grab the crop squares, pad diamonds, and rotate knob (with a live degree readout) right on the node, and the panel grows with the node. Fit-only there, so the wheel keeps zooming the graph; the full editor keeps zoom, pan, and the sidebars, and both surfaces run the same hit-test and drag code, so they cannot drift. The video node's panel stays a passive preview.
- Added `AUSBOSS_NODES_LoadImagePad`: a Load Image with an on-node outpaint canvas — drag any edge of the final rect to set that side's padding (the whole edge is the handle; the badge shows the true output size after rounding), with the four Pad Image fills, a mask feathered inward across the seam, canvas-multiple rounding, and a megapixel target that rescales the source *before* padding so the mask seam stays crisp. Outputs image, mask, and the final width/height as INTs.
- Pad Image: the same on-node handle canvas — drag the final rect's edges to set the padding over a live preview of the input image (fed by execution, so it fills in after the first run; a wireframe stands in before that). Widgets, outputs, and saved workflows are unchanged.
- Drop Shadow: a `blend` choice — normal (the old mix toward the color) or multiply, which darkens the backdrop by the color and keeps its texture — plus a `shadow_mask` output carrying the effective shadow alpha for compositing downstream.
- Align Image: `offset_x`/`offset_y` INT outputs locate the original's top-left inside the aligned output (positive after pad, negative after crop, 0 after resize), so an un-align crop after sampling needs no manual math.
- Color Match: `reference_mode: first_frame` matches every frame of a batch to the batch's own first frame — the one-node video flicker fix; the reference input is optional in that mode.
- Crop For Inpaint: `target_megapixels` rescales the crop to a sampler-friendly area (explicit target_width/height still wins), `rescale_algorithm` picks the resize filter for both directions of the round trip (recorded in the stitcher), and `extend_left/right/up/down` grow the frame itself for outpainting — the new bands are replicate-filled, masked for painting, and become part of the stitched output.
- Save Video: a `format` choice — mp4 h264 (default, unchanged), mp4 h265, or webm vp9 with Opus audio (resampled to 48 kHz when needed). CRF applies to all three; bt709 tagging and the embedded workflow ride along.
- Load Video: `every_nth` keeps one frame in N (the fps output divides to match, so real time survives downstream), and `max_frames` stops the decode after that many kept frames instead of loading and discarding — long clips no longer have to fit in memory.
- LoRA Loader: the bar's ▤ button saves and applies named templates of the whole stack (browser-persisted, case-insensitive replace, sorted menu). A LoRA whose metadata names a different base-model family than the connected checkpoint now logs one clear console warning at apply time.
- LM Studio Chat: a `history` input/output pair (`AUSBOSS_CHAT_HISTORY`) chains multi-turn conversations across chat nodes — reasoning blocks and image payloads are deliberately not replayed — and a `json_schema` widget forces structured JSON replies via LM Studio's response_format.
- Cleanup: the dead module-level `NODE_ID` variables left over from before the literal-mapping-key convention are gone from every node file.
- Removed: `AUSBOSS_NODES_SelectFrameRange` and the Video Bundle family (`AUSBOSS_NODES_VideoBundle`, `AUSBOSS_NODES_VideoUnbundle`, `AUSBOSS_NODES_VideoBundleEdit`). Core ComfyUI's `ImageFromBatch` covers contiguous-range selection, and the core `VIDEO` wire (`CreateVideo` / `GetVideoComponents`) is now the ecosystem-standard way to move a whole video on one connection, which is what `AUSBOSS_VIDEO` existed for. Workflows using the removed keys keep their other nodes; replace those four with the core equivalents. Select Frame and Image Size stay.
- Display names traded the " (AusBoss)" suffix for the pack's 🆎 signature — "LoRA Loader 🆎", "Color Match 🆎". Typing "ausboss" still surfaces everything through the 🆎 AusBoss category, the AUSBOSS_NODES_ id prefix, and each node's search aliases; mapping keys are untouched, so saved workflows load exactly as before.
- Fixed: the LM Studio Chat endpoint toolbar rendered as a sliver that clipped its buttons — the DOM-widget wrapper takes its height from the getMinHeight option, which the toolbar never declared.

- Every AusBoss node now wears the brand look out of the box: the teal-title scheme the video nodes shipped with became the "AusBoss" row in the appearance table and the pack-wide default, and Load/Save Video stopped hard-painting themselves so the appearance setting (and the per-node color menu) governs them like everyone else. "Theme default" remains available for anyone who wants uncolored nodes.
- Every AusBoss node grew a quiet "?" badge in the title bar; clicking it opens a card built from the node's own DESCRIPTION and input/output tooltips, so the docs on screen are exactly the docs in the source.
- New gear-settings menus, persisted in the browser: the LoRA Loader's gear holds default strength, strength step, separate model/CLIP strengths, the trigger-word separator, hide-extension, thumbnail, and Civitai-lookup preferences; LM Studio Chat's gear holds the advanced sampling knobs (top-p, top-k, min-p, repeat and presence penalty), thinking control with custom reasoning tags, LM Studio idle-unload TTL, and a free-ComfyUI-VRAM-first switch. The LM Studio values ride hidden standard widgets, so they save with the workflow and reach the API like any widget.
- LoRA Loader restyle: one control language — a full-width filled Add button, a master-toggle bar with the gear, and the rows inside an inset stack container with a dashed empty state; the serif "i" is gone.
- Align Image: crop mode gained `crop_position` (center/top/bottom/left/right) choosing which part of the frame survives; the widget only shows while mode is crop.
- Color Match: a `method` choice — `lab` (the old behavior), `rgb`, `mkl` (full covariance mapping), and `histogram` (exact per-channel distribution) — plus `invert_mask`, and tooltips that spell out the mask contract (it scopes the fix and passes through unchanged, which is why there is no mask output).
- Crop For Inpaint: the selection can now be inverted (`invert_mask`), grown or shrunk (`mask_grow`), and edge-softened (`mask_blur`) before cropping, and `context_pixels` adds flat margin on top of `context_factor`'s growth.
- Fixed: A/B Compare could get stuck in HOLD — in hold mode the stage captured the pointer on press, which retargeted the release and ate the mode button's click. The modes are now two dedicated SLIDE/HOLD buttons, and presses that start on the toolbar never reach the stage behaviors.

- Fixed the LoRA panel (and every DOM panel) overflowing after a node was resized narrower: the frontend sizes a panel's wrapper as `widget.width ?? node.width`, and LiteGraph's layout plants `widget.width` during draws - once planted, it outranks the node width forever, so the wrapper kept an old, wider width and parked the row's controls outside the border. All six panels now discard those writes (`keepDomWidgetWidthAuto`), so the wrapper tracks the node in both directions. Diagnosed from a live browser measurement and verified end-to-end against a planted stale width.

- Fixed: the LoRA Loader's strength box and info button could hang past the node's right edge. The panel now sizes its padding inside the widget's box, clips anything oversized, and declares its minimum width to the layout so the node cannot be resized out from under the row. A pack-wide test now requires every DOM panel to carry the same guards.
- The same containment sweep covered every DOM panel: Frame Chooser gained the resize floor older frontends read (`minNodeSize`), the input-preview thumbnail clips at its root, and the pack-wide test now requires the full guard set - border-box, an overflow clip, and a minimum width on both frontend layout paths - of every panel.
- Added `AUSBOSS_NODES_AlignImage`: snap an image's width and height to a clean multiple (16, 32, ...) by nearest-resize, center-crop, or replicate-pad, with the new size as INT outputs — for Qwen image models and anything else that wants cleanly divisible sizes.
- Added `AUSBOSS_NODES_ImageSize`: width, height, longest edge, and shortest edge as INT outputs.
- Added `AUSBOSS_NODES_LmStudioChat`: prompt + optional image to a local LM Studio (or any OpenAI-compatible) server. Empty model uses whatever is loaded, `<think>` blocks land on their own output, the seed re-rolls the cached reply, and every error names what to fix. Stdlib HTTP - no new dependencies.

- Performance: mask dilation and erosion run as one separable pass instead of one 3x3 pool per pixel of growth - bit-identical, measured 6-7x at 32 px, and it feeds Drop Shadow's grow, Refine Mask's expand, and the matting trimap. The trimap's morphology is also built once per batch instead of once per frame (27x on that stage: 11.0 s -> 0.4 s for 48 frames of 832x480). Pad Image's pillarbox backdrop blurs at quarter resolution when the blur is heavy (6-7x on the stage that was ~90% of the node; mean difference ~0.001 in a backdrop that is then dimmed - light blurs keep the exact full-resolution path). Frame Interpolate estimates optical flow exactly once per source pair however small batch_size is, where a batch_size of 1 used to re-solve each pair once per output frame (4x the RAFT work at 24 -> 120 fps); the guide-image batch is no longer duplicated up front, and the scene-cut scan drops a full-chunk temporary.

- Fixed: a Frame Chooser pause survived being cancelled by an ordinary workflow load. LiteGraph clears the graph by removing every node, so undo, switching workflow tabs, Clear Workflow and opening another file all fired the teardown that a deleted node uses to release its pause - silently interrupting a run that was still going, with no way to get it back.
- Fixed: answering "keep all" wrote the whole batch out as `1,2,...,N` into `pick_list`, pinning a batch-size-independent answer to one batch. The next run then dropped any frames past the end of that list, or failed outright on a shorter clip. It now writes the empty answer it was given.
- Fixed: `pick_list` is only written back under `keep last selection`. It pre-answers the node, so filling it in automatically meant a chooser left at the default `always pause` paused exactly once and never again.
- Fixed: Refine Mask's `smooth` no longer flattens a mask that is already soft; it applies only the change it made to the jaggy edge. Binary masks are bit-identical to before.
- Fixed: Refine Mask's `blur` now reaches the `matting` edge-refine solve instead of being thresholded back out of the trimap.
- Fixed: Frame Interpolate's copy path honours `batch_size`. It gathered every copied frame at once, which on a long clip at an integer multiple was a multi-gigabyte allocation on the frames device that no setting could bound.
- Fixed: live status and runtime badges appear for nodes inside a subgraph, and a subgraph pause renders on the node that actually paused. Colon-prefixed execution ids are resolved by walking the subgraph chain rather than by stripping the prefix, which could match an unrelated node with the same number.
- Fixed: choosing the Custom node colour scheme while the stored colour is unreadable no longer strips the colour off every AusBoss node.
- Fixed: an unreadable colour in Drop Shadow or Pad Image names its own node and widget in the console instead of blaming Transform, and one node's warning no longer silences another's.
- Fixed: a malformed Frame Chooser answer returns 400 rather than 500 - a non-ASCII token and a JSON body that is not an object both used to throw out of the route and strand the pause.
- Fixed: `pick_list` rejects Unicode digits. `²` raised a bare `ValueError` during validation and `٣` was silently read as frame 3.
- Fixed: `scripts/validate_nodes.py` parses `NODE_MODULES` instead of matching it anywhere in the text, and an unregistered node module is now an error rather than a warning - it used to exit 0 with no output at all. It also refuses mapping keys declared outside `nodes/`, which is how the registry test fixtures came to be advertised to ComfyUI-Manager as installable nodes; they are now `.py.txt`.

- Added `AUSBOSS_NODES_ColorMatch`: LAB mean/std transfer that harmonizes an inpainted or stitched region against its source, with optional mask and strength.
- Added `AUSBOSS_NODES_PadImage` with color, edge, edge-pixel, and pillarbox-blur fills, returning a mask over exactly the new padding for outpainting.
- Added `AUSBOSS_NODES_DropShadow` for padded and reframed compositions.
- Added `AUSBOSS_NODES_FrameInterpolate`: fps-based interpolation (24 to 30 works, not just whole multiples) with blend and optical-flow methods, bounded memory, and scene-cut detection that holds across hard cuts instead of morphing.
- Refine Mask gained a jaggy-melting `smooth` control, black/white point levels, and optional `guided filter` and `matting` edge-refine tiers.
- Stitch Inpaint gained an optional `fix_edge_halo` toggle that removes the rim left by compositing a feathered seam twice; pixels outside the blend stay bit-identical either way.
- Frame Chooser gained a countdown with timeout policies, reload recovery, a `pick_list` pre-answer for headless reruns with automatic writeback, stale-answer rejection, a keyboard map, and a notice when a pause begins out of sight. A pause now resolves exactly once: whichever of a keep, a cancel, an expiring countdown or a second tab gets there first decides it, and the ones that lose are refused instead of overwriting the decision or reporting a success they did not have.
- Load Video exposes a lazy core `VIDEO` output and Save Video accepts a core `VIDEO` input, so the pack interoperates with ComfyUI's own video nodes; a connected video's frame rate wins over the fps widget.
- Video decode and encode now run off the executor thread with per-frame progress, so long jobs no longer block the UI.
- Added a live per-node status badge (`frame i/N` during a LaMa video inpaint), About-page badges, a toast for the stale-frontend warning, and a Custom node color scheme.
- Fixed registry discovery: mapping keys are now string literals, so ComfyUI-Manager can see the pack's nodes and offer to install it for a shared workflow. `scripts/validate_nodes.py` now enforces the whole registry contract - each mapping assigned exactly once at module level to a non-empty dictionary literal with string-literal keys, its name never used again (no `update()`, no `del`, no aliasing it into a variable that mutates it later), matching keys across the two mappings, and no key claimed by two modules. Permanent public ids are checked against the keys parsed out of those literals rather than any mention of the id in the file.

- Added `AUSBOSS_NODES_FrameChooser`: pause the graph on a clickable filmstrip and keep only the frames you pick, with a no-pause "keep last selection" mode.
- Added `AUSBOSS_NODES_CropForInpaint` + `AUSBOSS_NODES_StitchInpaint`: native-resolution masked inpainting with a bit-exact paste-back contract and video batch broadcasting.
- Added the `AUSBOSS_VIDEO` bundle wire (`Video Bundle` / `Unbundle` / `Bundle Edit`) carrying frames, audio, fps, and derived info on one connection.
- Added `AUSBOSS_NODES_Compare`: slide or hold A/B image comparison that passes A through.
- LoRA Loader: master on/off pill with a mixed state, folder-grouped picker with hover preview thumbnails and shared-prefix stripping, and per-LoRA suggested strength ranges that tint out-of-range values.
- Load Video: trim IN/OUT are typed timecodes (`h:mm:ss.s`), decodes are memory-guarded with a clear oversized-trim error, seeks respect stream start time, and audio extraction is lazy.
- Save Video: output is tagged bt709 with a matching conversion matrix, and dropping a saved mp4 onto the canvas restores its embedded workflow.
- Widget values for the transform and video nodes now serialize by name with validated migration from older positional workflows.
- New Chrome settings: favicon/tab-title queue status and per-node runtime badges.

- Added `AUSBOSS_NODES_LoadVideo` with a single responsive player, draggable IN/OUT trim range, bounded playback, matched audio, and info outputs.
- Added `AUSBOSS_NODES_RefineMask` with expand/shrink, hole filling, feathering, and an inverted output.
- Added `AUSBOSS_NODES_SaveVideo` writing H.264 mp4 with muxed audio, embedded workflow metadata, and a responsive loopable result viewer.
- Added `AUSBOSS_NODES_SelectFrame` with one-based, range-checked batch selection.
- Added `AUSBOSS_NODES_LaMaInpaint` with bounded-VRAM video processing and explicit `models/lama` checkpoint discovery.
- Added a compatibility alias for the published `SimpleWatermarkRemover` workflow contract.
- Added the repaired Simple Video Watermark Remover example workflow.
- Added an `AusBoss node color` setting (Settings → 🆎 AusBoss) with curated schemes that recolor every AusBoss node live; hand-colored nodes keep their own colors.
- Added `AUSBOSS_NODES_LoraLoader`: a stacked multi-LoRA node with drag-to-scrub strengths, a keyboard-first searchable picker, per-row trigger words (file metadata, one-click Civitai fetch, and your own saved words), and a `trigger_words` output.
- Added `AUSBOSS_NODES_SelectFrameRange` returning a one-based sub-batch plus its actual frame count.
- Added a right-click `Recreate node (AusBoss)` utility that rebuilds a node from the current definition, preserving values and links, with full rollback.
- Added adaptive title ink, a per-node right-click `AusBoss color` override, and subgraph-aware color sweeps.
- Added live previews: LaMa video inpaints stream each finished frame to the node face, and Refine Mask / LaMa Inpaint show their upstream input before the graph runs.
- Added `%date:...%`-style filename tokens to Save Video, tolerant `fill_color` parsing (hex, CSV, floats, CSS names), an `Alt+E` open-editor command, and user-editable aspect presets via `ausboss_presets.json`.
- DOM panel edits now register with ComfyUI's undo/modified tracking, and a console warning fires when the browser runs stale cached pack JavaScript.
- Added `scripts/release_preflight.py` catching pyproject BOMs and JS/Python version drift.

## 1.0.0

- Added `AUSBOSS_NODES_ImageCropRotatePad`.
- Added `AUSBOSS_NODES_VideoCropRotatePad`.
- Added a shared full-screen rotate, crop, and pad editor with compact node previews.
- Added exact video-frame preview routes and input-folder/local-path modes.
- Added generated-area masks covering transparency, rotation voids, and padding.
- Added rich node help, example workflows, automated backend/frontend tests, and Registry metadata.
- Editor rotated-size math now matches Pillow's `expand=True` output exactly at every angle.
- Video frame preview uses keyframe seeking with a sequential fallback, so scrubbing long videos stays fast.
- Editor previews of local paths outside ComfyUI's folders are opt-in via `AUSBOSS_TRANSFORM_LOCAL_PREVIEW=1`; queued workflows are unaffected.
- Timeline scrubbing now renders immediately with a latest-wins request pump and reduced-size scrub frames, landing a full-resolution frame on release; playback and held arrow keys use the same light path. Server caches per-file video metadata so each scrub frame opens the container once.
- Video decodes run off the web server's event loop in persistent per-file decoder sessions (with an idle reaper that releases file locks), so a slow decode can never stall the ComfyUI UI and stepping forward decodes only the frames in between.
- A keyframe storyboard builds in the background after a video is selected; dragging the timeline shows the nearest storyboard tile with zero network latency, then the exact decoded frame replaces it.
- The rotation handle moved to the source's top-right corner, drawn with a crisp vector rotate glyph, clear of the top padding handle.
