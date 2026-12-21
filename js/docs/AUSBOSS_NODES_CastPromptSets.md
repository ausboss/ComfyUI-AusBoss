# Cast Prompt Sets

Write many pictures in one text for Cast Canvas. Each picture has a scene and a
caption for each of up to three boxes. One run makes every picture.

## How to use it

1. Type the pictures in the text box. A line of `---` moves on to the next part
   of the same picture: first the scene, then box 1, box 2 and box 3. A line of
   `===` starts the next picture.
2. Wire `scene` to the Cast Canvas `scene` input, and `box_1`, `box_2` and
   `box_3` to its `caption_1`, `caption_2` and `caption_3`.
3. Queue once. The canvas, sampler and save run once for each picture.

```text
Photo of two friends at a cafe table on a sunny terrace.
---
A man with short dark hair in a grey linen shirt, holding a coffee cup.
---
A woman with long auburn hair in a yellow dress, laughing.
===
Photo of two friends walking down a rainy street at night.
---
A man in a long black coat, carrying an umbrella.
---
A woman in a red raincoat, smiling at him.
```

A part you leave out, or leave empty, keeps what is typed in that box on the
canvas. So a picture can change only the scene and keep the people as they are.

To keep the pictures in a file, save it as a `.txt` file in ComfyUI's `input`
folder and pick it in **file**. The file replaces the text box.

## Each file keeps its own prompt

Wire `number` to the `prompt_number` input of Save Image 🆎. Each saved picture
then holds only the prompt that made it, not the whole list, so dragging it back
into ComfyUI brings back that one picture's text.

## Outputs

- `scene`, `box_1`, `box_2`, `box_3`: one text per picture.
- `number`: which picture this is, from 1.
- `count`: how many pictures the text makes.

## Technical details

- Lines of three or more `-` or `=` count, with spaces around them.
- A picture can have at most four parts (the scene and three boxes); more is an
  error that shows the picture.
- The outputs are lists, so every node after them runs once per picture.
- Text Lines 🆎 has a matching **--- line** split for a plain prompt list.
