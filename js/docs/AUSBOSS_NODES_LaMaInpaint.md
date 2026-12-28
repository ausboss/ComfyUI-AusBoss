# LaMa Inpaint

**This node is retired.** The node search no longer lists it. Workflows that
already use it keep running.

Removes whatever you paint over, such as a watermark or an object, and fills
the gap to match what is around it. It works on pictures and on video, and
everything outside the mask stays exactly as it was.

It uses the LaMa model, which you download once (see below). Video frames are
done one at a time, so a long clip does not need more graphics memory.

## Model setup

Download [`big-lama.pt`](https://github.com/Sanster/models/releases/download/add_big_lama/big-lama.pt)
and place it in:

```text
ComfyUI/models/lama/big-lama.pt
```

The node never downloads a model. After adding or replacing a checkpoint,
refresh the browser or restart ComfyUI so the model list is updated. Until
the file is there, the list still shows `big-lama.pt`, and a run stops with a
message that says where to put it.

The node only opens known copies of this file, whatever you name them: the
download above, or the one from
[fashn-ai/LaMa](https://huggingface.co/fashn-ai/LaMa). Any other file stops
the run with a message and is never loaded. The node reads only the numbers in
the file, so nothing in it can run.

## Controls

- **image**: BHWC images or video frames.
- **mask**: BHW mask where white identifies content to replace. One mask is
  broadcast across the batch; otherwise supply one mask per image. A mask of
  another size is stretched to fit the picture. A picture with no mask
  painted on it stops the run with "No mask painted" instead of coming back
  unchanged.
- **Model** (`model`): A known copy of `big-lama.pt` from `models/lama`.

## Output

- **image**: A finite BHWC image batch with the original batch size, dimensions,
  data type, extra channels, and unmasked pixels preserved.

## Preview

The panel shows the inpainted result, and before a run it falls back to a
thumbnail of whatever feeds the **image** input. A video inpaint streams each
finished frame to the panel as it goes, so a long run shows its progress
rather than sitting blank. A small badge above the node counts the frames
("frame 3/120"); **Settings → AusBoss → Chrome → Live status** turns the
badges off. When the run ends, the panel keeps the first frame.

There is one preview surface: ComfyUI's own result preview for this node is
stood down so the picture does not appear twice, once in the panel and again
underneath the node.

The node performs no network requests. It writes one preview PNG per run into
ComfyUI's temp folder, alongside what `PreviewImage` writes.

The small **preview** switch at the right of the bar above the picture turns
it off: the picture's box disappears, the node is that much shorter, and no
preview file is written. Turn it back on and the node returns to its height
with the last result in it; if the node ran while the switch was off, it asks
you to run the workflow again. The switch is the node's optional `preview` input.
