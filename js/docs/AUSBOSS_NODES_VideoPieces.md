# Video Pieces

Plans a long clip as pieces, for a video model that makes only a few
seconds at a time. A loop makes one piece each time round, and this node
tells it where that piece starts and how many frames it has.

Each piece repeats the last frames of the piece before, so the two join
without a jump. When your clip cuts from one shot to another, a new piece
starts right at the cut, so no piece mixes two shots. A piece that crossed a
cut was where MiniMax H3 brought back the person you replaced: after the
cut it copied your clip instead of making the swap.

## How to wire it

Give it your clip one of two ways:

- **clip_settings** from the Video Crop + Rotate + Pad → Clip that loads
  your clip. The node reads the clip itself, small, so a long clip never has
  to sit in memory. This is the way to wire a long clip.
- **images**: your whole clip, every frame, already loaded.

Then use two of these, set the same way:

1. One outside the loop: its **pieces** goes to Start Loop's
   **max_iteration** (mode **For**, start 0, step 1).
2. One inside the loop, with the loop's **iteration_index** wired to
   **piece**. Its **start** and **frames** cut the piece from your clip,
   **continues** goes to Follow Video Latent's **hold**, and **shared** says
   how many frames at the start of the made piece are repeats to leave out
   when the pieces are joined.

The clip is read once. The second node and every later piece use the
cuts found the first time.

## Controls

- **Piece** (`piece_frames`): frames in each piece, as many as your model
  makes at once. 192 is 8 s at 24 fps.
- **Shared** (`shared_frames`): frames each piece repeats from the end of
  the piece before. Nothing is shared across a cut. Keep it below Piece.
- **At a cut** (`split_at_cuts`): **new piece** starts a piece at every cut
  between shots. **carry on** ignores cuts and starts a piece every
  Piece - Shared frames.
- **Scene cut** (`scene_cut_threshold`): how big a change between two
  frames counts as a cut. Shown while At a cut is new piece.
- **piece** (input): which piece, counting from 0. Not wired: the first.

## Outputs

- **pieces**: how many pieces the clip makes.
- **start**: the first frame of this piece, counting from 0.
- **frames**: frames in this piece.
- **shared**: frames this piece repeats from the piece before; 0 for the
  first piece and right after a cut.
- **continues**: true when this piece carries on from the piece before.
- **longest_start** and **longest_frames**: where the clip's longest shot
  starts, and its frames (at most one piece). They are the same for every
  piece. Look for the person the clip is about there: a clip that opens on
  someone else mostly does so briefly. With one shot, they are the first
  piece.

## What counts as a cut

A cut is a change to a new shot. Some big changes are not one, and the node
leaves them out:

- a flash, or the picture going dark for a moment;
- someone or something passing close to the lens;
- a fast move of the camera inside one shot.

In the first two, the picture from before comes back a few frames later.
In the last, every frame changes about as much as that one does.

## Technical details

- Cuts are first found the way Frame Interpolate finds them: a change
  between two frames that jumps out from the frames around it once movement
  is allowed for, or any plain change above Scene cut.
- Found cuts a few frames apart (4 or fewer) count as one, kept at the
  first. Each is then checked on small copies of the frames with
  brightness and contrast evened out. It stays a cut when no frame in the 4
  before it matches a frame in the 4 after it (the best match is still at
  least 0.7 of the cut's own change), and the cut's change is at least
  twice the usual change between frames in the 8 frames on each side.
- With clip_settings, the node decodes the loader's trim window with its
  Every nth and forced rate at 160 pixels on the long side, so its frames
  line up with the loader's. A changed file, window or Scene cut is read
  again.
- Inside a shot, pieces are Piece frames long and each starts Shared
  frames before the end of the one before. The last piece of a shot ends
  where the shot ends, so it can be shorter. A shot shorter than a piece is
  one piece.
- The new frames of all pieces (frames - shared) add up to your clip, each
  frame once, so the joined result is as long as your clip.
- With At a cut set to carry on, the plan is the fixed one: a piece every
  Piece - Shared frames while the start is more than Shared frames from the
  end.
