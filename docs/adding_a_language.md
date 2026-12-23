# Adding a language

The nodes can speak any language ComfyUI offers. It takes two files of words
and one line of code. Text you leave out stays English, so a half-finished
language already works.

## 1. Node names, inputs and descriptions

Copy `locales/zh/nodeDefs.json` to `locales/<code>/nodeDefs.json` and
translate the values. `<code>` is the language code ComfyUI uses, such as
`ja`, `ko` or `pt-BR`. ComfyUI loads this file by itself.

- Keep the keys as they are (`AUSBOSS_NODES_...`, input names, output
  numbers).
- Keep ` 🆎` at the end of every `display_name`.

## 2. The words on the node faces

Buttons, card labels, choices and tooltips are drawn by the pack, so they
have their own file. Copy `js/shared/i18n_zh.mjs` to
`js/shared/i18n_<code>.mjs`, with the code in lower case (`i18n_pt-br.mjs`),
and translate the right-hand side:

| Export | What it is |
|---|---|
| `TABLE` | The English text and its translation. Required. |
| `PATTERNS` | Text with a number or a name in it, such as "3 wires". |
| `SCRUB_HINT` | The hint at the end of every number box's tooltip. |

Leave out `STAYS_ENGLISH`; the Chinese file holds it for everyone.

Then add the language to `js/shared/i18n_languages.mjs`:

```js
import * as ja from "./i18n_ja.mjs";
import * as zh from "./i18n_zh.mjs";

export const LANGUAGES = { ja, zh };
```

A code with a dash needs quotes: `"pt-br": ptBr`. A region without a file of
its own uses the plain language, so `zh-TW` shows the `zh` words.

## 3. Check it

```bash
node --test tests/i18n.test.mjs
python tests/test_locales.py
```

They catch empty entries, and keys that match nothing in the pack. Then pick
the language in ComfyUI under Settings > Language, reload the page, and look
at a few nodes: long words are the usual problem, as a label has little room.

## Good to know

- Use the same words as ComfyUI's own translation of your language.
- Leave model names, file formats and codec names in English.
- Only Chinese has to be complete. New text in the pack may be English in
  the other languages until someone adds it.
