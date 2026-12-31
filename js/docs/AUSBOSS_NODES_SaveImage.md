# Save Image

Saves an `IMAGE` batch as **PNG**, **WebP**, **JPEG XL** or **AVIF**,
with the workflow embedded or deliberately left out. The name is either
composed on the node from a prefix plus the tags you switch on, or supplied
exactly by the `filename` input, so a caption or edit pass keeps the source
file's name. A caption on the `caption_text` input writes the paired `.txt`.

## The card

- **Folder** (`output_dir`): empty saves to ComfyUI's output folder; a name
  such as `sets/portraits` saves to that subfolder, created if missing. Save
  Image never writes outside the output folder: absolute paths, drive
  letters, `~` and `..` are refused before the run, and the path preview says
  so once you press Enter or click away. **Browse** walks the subfolders of the output folder.
- **Filename** (`filename_prefix`): the local name, subfolders allowed
  (`sets/shot`). While the `filename` input is linked the field reads
  `{{filename}}` with a small *linked* tag, and the tags below go gray and
  cannot be clicked - an exact name is never decorated.
  A workflow saved with the old `exact_name` shows that name tagged *exact*;
  clear it to compose locally.
  **Name tokens** work here as in ComfyUI's own Save Image:
  `%date:yyyy-MM-dd%` is today's date, `%KSampler.seed%` is a setting of
  another node (its title or type, a dot, the setting's name), and
  `%width%` and `%height%` are the picture's size. A token can name a
  folder too: `%date:yyyy-MM-dd%/shot`. To keep your picture's own name, use
  the title of the node that loads it: `%Load Image.image%-upscaled` saves
  `cat.png` as `cat-upscaled`. The list is under "Name tokens"
  below.
- **Path preview**: the name this save will produce, in the order the tags
  are appended: `prefix[_YYYY-MM-DD][_HH-mm-ss][_WIDTHxHEIGHT][_#####][_b###]`.
  After a run it shows the first file actually written.
- **Tags**: **Counter** (`name_counter`, on by default) appends the next
  free five-digit number for that stem in that folder, so a save never
  collides. **Date** and **Time** (`name_date`, `name_time`) stamp the local
  clock. **Size** (`name_size`) appends `1024x1536`. **Batch #**
  (`name_batch`) appends `b001, b002...` across an image batch, which then
  shares one counter; without it each frame takes the next number. With the
  counter off a single image reuses the same path and replaces the file - the
  dataset replacement case - and a batch still numbers its frames.
- **Format**: the first three are lossless, so the picture comes back exactly. The last
  two usually make much smaller files that look the same at a high quality.
  **PNG** saves everywhere and keeps alpha. **WebP**
  (`webp lossless`) is usually smaller than PNG, keeps alpha, and carries the
  workflow in EXIF. **JXL** (`jxl lossless`, lossless JPEG XL) is the most
  compact; it needs the optional `pillow-jxl-plugin` in ComfyUI's python
  (also the pack's `jxl` extra) and few browsers preview it. The smaller
  **WebP** (`webp lossy`) opens almost everywhere. **AVIF** (`avif lossy`) is
  usually the smallest for photos and opens in current browsers; a flat
  drawing can be smaller as PNG or lossless WebP. Both keep alpha and the
  workflow. AVIF needs Pillow 11.3 or newer in ComfyUI's python.
- **Quality** (`quality`): shows beside the two smaller formats. Higher looks
  better and makes a bigger file; `90` is hard to tell from the original.
- **Embed** (`save_metadata`, `civitai_info`): **On** stores the prompt and
  workflow in the file (PNG text chunks, EXIF in the others) so it drags
  back into ComfyUI; **Off** writes a clean file for sharing or datasets.
  `--disable-metadata` on the server wins.
- **Civitai** (the Embed switch's third choice, `civitai_info` on): stores
  the workflow and also the prompt, the sampler settings and the
  fingerprints of the model and LoRAs in the form civitai.com reads, so an
  upload shows its prompt and lists its resources. Not the default: Civitai
  then shows these settings instead of the ComfyUI workflow, though the
  workflow stays in the file and still drags back into ComfyUI. The first save with a new model
  takes a moment while its file is fingerprinted; after that it is
  remembered. See "Uploading to Civitai" below.
- **Preview** (`preview`): the small switch under the card shows the saved
  image on the node. Off, the picture's box goes away and the node is
  shorter; on again, the node returns to its height with the last saved
  image. It is display only: the file is saved either way and the queue
  still lists it. When a run saves more than one image (a batch, or a list
  such as a folder of images), they all show side by side. The arrows
  beside the switch (‹ all 5 ›) go on to each one by itself (‹ 2 / 5 ›) and
  back round to all of them. A run of more than 48 shows one at a time.
  The node shows a small copy of each picture (up to 2048 pixels on the
  long side), so a big file shows at once on a slow connection too. The
  saved file is always full size. The copies are in ComfyUI's temp folder.
- **Auto save** (`autosave`, on by default): on, every run saves its
  pictures. Off, a run only shows them here and saves nothing. A row over
  the picture then says **Not saved yet**, with a **Save picture** button.
  With several pictures it reads **Save all 4**, and with the arrows on one
  picture, **Save this one**. After a save the row says what is saved.
  Use it to make a batch, look, and keep only the good ones. The pictures
  are saved under the name and folder set above, in the format picked,
  with the workflow inside if **Embed workflow** is on. They wait in
  ComfyUI's temp folder, which is emptied when ComfyUI restarts, so save
  what you want before that. The Save button works for the last 256 runs.
- **Preview steps** (`step_preview`, off by default): the switch left of
  **preview** shows the picture while it is being made, one step at a time,
  where the saved image goes, with a **STOP** button on the bar. Stop a run
  that is going wrong after the first steps instead of waiting for the end;
  a stopped run saves nothing and says so on the picture. Once the image is
  saved it replaces the steps. With several samplers, the node shows the one
  that feeds it. During an upscale in tiles it keeps the whole picture and
  says "upscaling in tiles" instead of showing each tile. Display only: the
  saved file is the same with it on or off.
  The [Step Preview](AUSBOSS_NODES_StepPreview.md) page has the details.

## Inputs

- **filename** (STRING, link only): the exact name from upstream - a Load
  Image name, a caption tool's id. Its image extension is swapped for the
  chosen format's (`photo123.jpg` -> `photo123.png`); a batch appends
  `_001`, `_002`... A linked but empty value stops the run instead of saving
  under a made-up name.
- **caption_text** (STRING, link only): saved as a UTF-8 `.txt` beside every
  image with the same name (`portrait.png` -> `portrait.txt`). Empty writes
  no sidecar. The old `caption` box still works underneath; a linked caption
  wins.
- **prompt_number** (INT, link only): wire the `number` output of Text Lines
  or Cast Prompt Sets here. Each file then keeps only the prompt that made it
  in its embedded workflow, not the whole list, so dragging a picture back into
  ComfyUI brings back that picture's own prompt. If the number passes through
  other nodes first, the list it came from is still found; a number with no
  list behind it trims every list in the run. A list fed by a wire, rather
  than typed on its node, is kept whole.

Rooted paths and `..` in names typed on the node are rejected before the
run. A bad name arriving through the `filename` link stops the run at this
node, before any file is written. `on_existing`
from older workflows is still honored wherever a save can land on an
existing file (counter off, exact or linked names).

## Name tokens

Type these in the **Filename** field. The path preview shows what they will
be, apart from the size, which only a run knows.

| Token | Becomes |
|---|---|
| `%date:yyyy-MM-dd%` | The date and time in the form you give: `yyyy` year, `MM` month, `dd` day, `hh` hour, `mm` minute, `ss` second. |
| `%KSampler.seed%` | A setting of another node: the node's title or type, a dot, then the setting's name. A picture or clip gives its name without the `.png` or `.mp4`. |
| `%width%`, `%height%` | The picture's size in pixels. |
| `%year%`, `%month%`, `%day%` | The date of the save. |
| `%hour%`, `%minute%`, `%second%` | The time of the save. |

- The date and the other node's setting are filled in by the browser when
  you press Run. A run sent straight through the API gets only the size and
  time tokens, as with ComfyUI's own Save Image.
- A name that arrives on the `filename` input is another node's exact name
  and is not read for tokens.
- Other text between percent signs stays as typed.

## Uploading to Civitai

civitai.com reads a ComfyUI picture's prompt from the embedded graph, but
only from nodes it knows. A prompt typed into Krea 2 Encode 🆎, core's Qwen
Image 2.1 encoder or a node inside a subgraph reads as no prompt, and the
upload is flagged "Unable to Verify AI Generation". Civitai also finds a
picture's models only by their file fingerprints, which a ComfyUI graph does
not hold, so a plain ComfyUI picture always says no resources were found.
Pick **Civitai** in the Embed switch before saving pictures you mean to
upload.

Picture viewers that show a prompt often read the same line, so **Civitai**
also helps when a viewer finds no prompt in your pictures.

### Technical details

- The line is the one A1111 writes (`parameters` text in PNG, EXIF
  UserComment in the other formats): prompt, `Negative prompt:`, then
  `Steps`, `Sampler`, `Schedule type`, `CFG scale`, `Seed`, `Size`,
  `Model hash`, `Model`, `Lora hashes` and a `Hashes` JSON block. Civitai
  reads it before the ComfyUI graph.
- It ends with `engine: ComfyUI`, which tags the post with the ComfyUI tool,
  and `process: txt2img` or `img2img`, which picks its technique. A sampler
  that starts from an encoded picture, an inpaint node, or a denoise under 1
  counts as img2img.
- Civitai does not keep the ComfyUI graph from a picture that carries this
  line, so its page shows no workflow to copy. The workflow is still in the
  file for anyone who downloads it.
- It is built from the run's own graph, walking up from this node to the
  nearest sampler with a prompt (KSampler, KSamplerAdvanced, SamplerCustom and
  SamplerCustomAdvanced), its prompt encoder, and the checkpoint or
  diffusion model and LoRAs on its model input. LoRA Loader 🆎 rows that are
  off or at strength 0 are left out. A graph with no sampler gets no line.
- Fingerprints are AutoV2 hashes (the first ten hex digits of the file's
  SHA256), cached in `user/ausboss/` by file size and date. Text encoders and
  VAEs are not listed; Civitai does not credit a picture to them.
- A prompt made while the graph runs (Prompt Variations 🆎) is written as
  the text typed into its node.
- A prompt behind core's If/Else Switch is read from the side that ran. When
  a text model rewrote the prompt, the one you typed is written.
- After an upscale with its own sampler, the line describes the sampler that
  has a prompt.
- Videos cannot carry it: Civitai reads only the `prompt` and `workflow`
  tags of an mp4 or webm.

## Outputs

- **file_path**: absolute path of the first file saved this run (empty when
  every file was skipped), for downstream nodes that want the file itself.
- **images**: the input batch, unchanged — save first, keep wiring.

The node always re-runs on Queue (a saver's job is the side effect, so
deleting a file and queueing again saves it again), and a server launched
with `--disable-metadata` overrides the metadata toggle — the owner's call
beats the widget.
