// The pack's own node faces follow ComfyUI's language (Settings > Language)
// when the pack has it. js/shared/i18n.mjs holds the rules,
// js/shared/i18n_languages.mjs the list of languages.
// The language is read when the page loads, so a change in Settings shows
// after a reload.
import { app } from "../../../scripts/app.js";
import { followFaces, useLocaleSource } from "../shared/i18n.mjs";

app.registerExtension({
  name: "ausboss.i18n",
  async setup() {
    useLocaleSource(() => app.ui?.settings?.getSettingValue?.("Comfy.Locale"));
    followFaces(document.body);
  },
});
