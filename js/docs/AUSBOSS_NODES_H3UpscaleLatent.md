# H3 Upscale Latent

Makes a MiniMax H3 clip bigger for a second pass. It enlarges the clip in the
latent with the H3 latent upscaler, locks the clip's own sound, and hands the
new size to the H3 conditioning node. A KSampler pass at a low denoise then
redraws the picture with more detail, and the sound, and the mouths that
follow it, stay as they were.

## A second pass, wired

1. The finished clip's frames go into **VAE Encode** with the H3 video VAE.
2. That latent goes into **H3 Upscale Latent**, with the clip's `audio` and
   the H3 `audio_vae`.
3. `width`, `height` and `frames` go into the H3 conditioning node (MiniMax
   H3 Image to Video), with a prompt that describes the clip.
4. KSampler takes the `latent` at a low denoise, such as 0.3, and VAE Decode
   turns it back into frames. The clip's sound goes to Save Video as it is.

## Controls

- **Upscaler** (`upscale_model`): the MiniMax H3 latent upscaler, a file in
  `models/latent_upscale_models`, such as
  `minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors`.
- **Short edge** (`short_edge`): the short edge of the bigger clip in pixels.
  The long edge follows the clip's shape, and both end on a multiple of 32, as
  H3 needs. At or under the clip's own short edge, the size stays as it is and
  the node only locks the sound.

## Inputs

- **latent**: the clip's frames through VAE Encode with the H3 video VAE, or
  the latent of an H3 node (its picture half is used).
- **audio** (optional): the clip's sound. It is cut or padded with silence to
  the clip's length, encoded and locked. It needs `audio_vae`.
- **audio_vae** (optional): the H3 audio VAE. With no `audio` plugged in, the
  clip gets locked silence; an H3 latent that already carries sound keeps that
  sound instead.

With neither, the sound half is left empty and free to change, which only
makes sense at a high denoise.

## Outputs

- **latent**: the bigger picture-and-sound latent. Its noise mask lets the
  sampler change the picture and keeps the sound exactly.
- **width**, **height**: the new size in pixels.
- **frames**: the clip's frame count, for the conditioning node's length.

## Behavior

- The sound lock is ComfyUI's own: a noise mask with a part for the picture
  and a part for the sound. ComfyUI tells H3 the locked sound is clean, so
  nothing is patched.
- The upscaler file is read once and kept in memory between runs. It moves to
  the graphics card for the run only, in half precision, and other models are
  moved out first if it needs the room.
- It enlarges up to any size. The upscaler was trained for about 2x; past
  that, details can soften.
- The upscaler network is by LBH-123-AI (MIT code, Apache-2.0 weights). This
  node reads its weights directly and has its own code.
