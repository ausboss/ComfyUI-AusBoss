# Follow Video Latent

Makes a MiniMax H3 video follow the moves and timing of a clip you already
have. Use it for a person swap on a dance or any clip where the new person
has to hit the same beats: without it, H3 often makes the right moves a
little late.

Put it between the empty video latent and the sampler. Wire the clip's
frames to **frames** and the H3 video VAE to **vae**. At every step of the
run a little of your clip is mixed back in, so the new video keeps the
clip's layout and timing while the new person takes over.

## Controls

- **Follow** (`follow`): how closely the video follows the clip.
  - **normal**: the clip's moves and timing. Right for most clips.
  - **light**: keeps the timing more loosely, for when normal holds on to
    too much of the original clip.
  - **close**: follows tighter, but the original person can start to come
    back.
  - **custom**: shows **Strength**, so you set it yourself.
  - **off**: changes nothing. The latent passes through as it came and the
    clip is not used. Use it for edits that should not copy the clip's
    moves, such as swapping the place around a person.
- **Strength** (`strength`, shown with **custom**): how much of each step
  is new video. `1` is off, `0.98` is normal. Lower follows tighter. Below
  about `0.96` the original person comes back.

## Sockets

- **hold_frames** (optional): frames kept as they are at the start of the
  video, such as the last frames of the piece before in a long video, so
  the pieces join without a jump. Leave it empty to keep none. With
  **Follow** on **off** they are not used either.
- **hold** (optional): wire a switch here to turn **hold_frames** on and
  off from elsewhere in the graph. With nothing wired it is on.
- **keep** (optional): a mask. White areas stay exactly as in the clip for
  the whole video, such as the original half of a side-by-side frame. The
  rest follows **Follow**; **custom** at `1` makes the rest all new. With
  **Follow** on **off** it is not used.

## Technical details

- The clip is cut or padded to the frame count the latent needs and resized
  to the latent's size (16 pixels per latent cell), cropping from the
  centre. An H3 latent holds frames in a repeating 1, 4, 4, 4, 4 pattern,
  so a video is 17 x k + 5 frames long.
- The frames are encoded with the VAE, and the latent gets a noise mask set
  to the strength. The first step is still pure noise: the clip leads
  through a small pull at every step, not as a starting picture.
- At each step, ComfyUI's sampler puts the clip, almost clean, back into
  the video before the model sees it, and blends it into the model's result
  after. At `0.98`, 98 % of each step is new video and 2 % is the clip. The
  H3 model is also told those frames are a little less noisy than the rest.
- Held frames get a mask of 0, so they come through as they are (after one
  trip through the VAE). Only whole latent steps are held.
- A **keep** mask is merged over all its frames, cropped from the centre
  and averaged down to the latent's cells like the clip, and multiplied
  into the noise mask, so white cells get 0 at every step.
- The sound half of the latent is left free, so the audio is made as normal.
- Levels: light `0.99`, normal `0.98`, close `0.97`. The name says
  latent because that is where the node works: it changes the latent the
  sampler starts from, not the frames.
- It works on a MiniMax H3 audio and video latent with a batch size of 1,
  and the VAE has to be the H3 video VAE; anything else stops with a
  message saying so.
