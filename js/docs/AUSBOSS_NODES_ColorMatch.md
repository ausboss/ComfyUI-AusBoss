# Color Match

Makes one picture's colors match another's.

- **You edited a picture and its colors shifted:** wire the edit into
  **image** and the picture from before the edit into **reference**. That is
  all. New things keep their own colors.
- **You want another picture's look:** wire that picture into **reference**.

Leave **Method** on **auto**. It tells the two cases apart, and after a run
the line under it says which method it used. If the result still looks off,
paint the changed part white and wire it into **exclude_mask**: it is then
left out of the measurement but still gets the correction.

## Controls

- **image**: The image to correct.
- **Strength** (`strength`, starts at `1`): `0` returns the input untouched,
  `1` applies the full match; values between blend linearly.
- **reference** (optional): The image whose look to copy. For a stitched
  inpaint, feed the original image here. A single reference broadcasts
  across a batch; a matched batch pairs frame to frame. Required unless
  **Reference** (`reference_mode`) is **first frame**.
- **Method** (`method`, starts at **auto**): How the colors move. A line
  under it says what the picked one does.
  - **auto** — uses **local** when the reference is your picture from before
    the edit, and **lab** for any other picture or with **first frame**. A
    clip gets one answer for all its frames.
  - **local** — for an edit, with the picture from before the edit as
    **reference**, at the same size. Undoes the shift in brightness,
    contrast and color, also when it is stronger on one side of the picture
    than the other. New things keep their own colors.
  - **kept** — the older method for an edit. One correction for the whole
    picture, learned from the parts the model kept.
  - **lab** — copies another picture's average color and contrast. The
    gentle one for a look.
  - **rgb** — the same in plain red, green and blue.
  - **mkl** — for hues that are turned, not just shifted.
  - **histogram** — matches each color channel exactly. The strongest and
    least subtle.
- **mask** (optional): Only the white area gets the correction. Black pixels
  come back exactly as they were. Without a mask the whole image is matched.
  A mask of another size than the image stops the run.
- **Invert mask** (`invert_mask`): Treats the mask's black area as the region
  to correct instead of the white area.
- **Reference** (`reference_mode`): Where the target statistics come from.
  **reference** uses the connected reference image. **first frame**
  (`first_frame`) uses the batch's own first frame as the target for every frame, no reference
  needed; the `reference` input is ignored. That can reduce color drift
  between frames; it does not stabilize motion.
- **exclude_mask** (optional): White = the part your edit changed. It is left
  out of the measurement in both pictures and still gets the correction. An
  inpaint mask plugs straight in. The reference must be the picture from
  before the edit, at the same size. With **first frame**, give each frame its
  own mask of the moving subject.

## Outputs

- **image**: The color-matched image; pixels outside the mask are untouched.

## Notes

- **mask** and **exclude_mask** do different jobs. **mask** says where the
  correction lands. **exclude_mask** says what not to measure. You can wire
  the same mask into both: the new part is corrected, and the shift is
  learned from around it.
- For an edit in a box, put Color Match between the model and **Stitch Inpaint
  🆎**: the model's crop into **image**, Crop For Inpaint's crop into
  **reference**, its mask into **exclude_mask**.
- The node takes a mask but outputs none on purpose: the mask only scopes
  the fix and passes through your graph unchanged — wire your original
  mask onward.
- Pair it with **Stitch Inpaint 🆎**: stitch first, then wire Stitch
  Inpaint's `blend_mask` into **mask** and the original picture into
  **reference**. That matches exactly the pasted area back to the original.
- For video whose color drifts between frames, **Reference** set to
  **first frame** matches every frame to the clip's opening color. It cannot
  stabilize motion, and frames whose content changes, such as a pan onto a
  darker scene, are pulled toward the first frame's colors as well.

## Technical details

- On ten photos with a known color shift and a red object pasted in, the
  average error (CIE Lab distance) on the new object was 41 with **lab**, 16
  with **kept** and 4 with **local**, without any mask. With
  **exclude_mask**, **lab** came down to 4 as well.
- With a tint that differs across the picture, **kept** left an error of 5 on
  the untouched parts and **local** left 2, which is the grain in the test.
- **local** measures contrast and color strength on medium-sized detail, then
  the tint on a grid of 16 cells along the long side. Cells with new content
  are filled in from around them.
- **local** finds the unchanged parts by color and by detail. Two cases are
  still hard without an **exclude_mask**: a large area recolored where it
  stands (a field of pink flowers turned yellow) can lose some brightness and
  color, and when about
  two thirds of the picture or more is new, too little may be left to learn
  from. **kept** goes by color alone and is fooled sooner.
- **lab**, **rgb** and **mkl** need a careful **exclude_mask**: new content
  left outside it still counts. **local** is fine with a rough one.
- What is measured with a **mask**: **lab**, **rgb**, **mkl** and
  **histogram** measure the image inside the white area and the reference
  whole. **local** and **kept** compare both pictures everywhere, because an
  edit's mask often covers nothing but new content. When the picture around
  the mask is untouched, as after **Stitch Inpaint 🆎**, they compare inside
  the mask. With **exclude_mask** every method measures inside the mask, or
  around it when less than 5% of it is left.
- With **exclude_mask**, a frame with fewer than 64 pixels left to measure
  comes back unchanged.
