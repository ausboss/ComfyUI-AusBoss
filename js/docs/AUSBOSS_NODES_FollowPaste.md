# Follow Paste

Puts the redrawn square from Follow Crop back into your video, only where
the mask was. Everything else is your clip's own pixels, untouched.

## How to wire it

1. **images**: the redrawn crop, as frames.
2. **follow**: the `follow` output of Follow Crop.
3. Optional **leave_alone**: a mask of anything that must stay yours, such
   as hair. Nothing marked there is pasted over. One mask, or one for
   every frame of the video.

## Controls

- **Tone match** (`tone_match`): on, the new area takes your clip's
  colours and brightness so it does not stand out. Turn it off to keep the
  redraw's own colours.
- **Motion smear** (`motion_smear`): on, where a fast move blurs your
  clip, the new area is blurred as much, so it does not look pasted on.

## Outputs

- **images**: your video's frames with the redrawn area in place.
- **paste_mask**: where the redraw went in each frame. White is new,
  black is your clip.
- **report**: how many frames were pasted, and notes like the one below.

## When the redraw is lighter or darker

Tone match keeps the colours of your clip. When the redraw came back much
lighter or darker than the clip, the report says so and by how much, so you
know the paste changed it. Turn Tone match off to keep the redraw's own
colours.

## Frames that stay as they were

- Frames where Follow Crop found nothing in the mask.
- Frames the redraw has no frame for. A model that returns 124 frames for a
  132-frame clip leaves the last 8 as your clip's own.

## Technical details

- The redrawn frames can be another size than the crop was. They are laid
  back by the square's position, not by pixel count.
- The pasted area is the mask grown a little (10% of its size, or the
  Outline of Follow Crop plus 4%) with a soft edge. The soft edge reaches a
  few pixels into a `leave_alone` area at under half strength.
- With little **Room** on Follow Crop the pasted area can reach the edge
  of the square; it fades out there instead of ending in a line.
- Pixels the paste does not reach are bit-identical to your clip.
- Tone match works on lightness and colour separately and is steadied over
  time, so the correction does not flicker.
- Motion smear only acts where the thing really moves fast between frames;
  closed eyes or a hand in front do not trigger it.
