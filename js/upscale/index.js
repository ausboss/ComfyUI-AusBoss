// Upscale 🆎. The card (js/widget_cards) shows the settings; this file keeps
// the VAE in step with the picked upscaler.
import { app } from "../../../scripts/app.js";
import { chainCallback, notifyAusbossChange } from "../shared/index.mjs";
import { commitWidgetValue } from "../shared/widget_card_math.mjs";
import { defaultVae, vaeFits } from "../shared/upscale_choices.mjs";

const NODE_CLASS = "AUSBOSS_NODES_Upscale";

const findWidget = (node, name) => node.widgets?.find((widget) => widget.name === name);

function vaeList(widget) {
  const values = widget?.options?.values;
  const list = typeof values === "function" ? values(widget) : values;
  return Array.isArray(list) ? list : [];
}

// A switch to an upscaler that the current VAE does not suit takes that
// upscaler's own VAE. Loading a workflow runs no callback, so a saved VAE
// is never changed.
function followUpscaler(node) {
  const upscaler = findWidget(node, "upscaler");
  if (!upscaler || upscaler.__ausbossFollowsVae) return;
  upscaler.__ausbossFollowsVae = true;
  chainCallback(upscaler, "callback", function (value) {
    if (!suitVae(node, value)) return;
    // One undo step with the switch itself (the record waits a moment).
    notifyAusbossChange();
  });
}

// Give the VAE row the upscaler's own VAE when the one it holds does not
// suit it. True when the VAE changed.
function suitVae(node, choice) {
  const vae = findWidget(node, "vae");
  if (!vae) return false;
  const all = vaeList(vae);
  if (vaeFits(choice, vae.value, all)) return false;
  const next = defaultVae(choice, all);
  if (!next || next === vae.value) return false;
  commitWidgetValue(node, vae, next, app.canvas);
  return true;
}

app.registerExtension({
  name: "ausboss.upscale",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData?.name !== NODE_CLASS) return;
    chainCallback(nodeType.prototype, "onNodeCreated", function () {
      followUpscaler(this);
      // A new node opens with the VAE its first upscaler needs. A loaded
      // one gets its saved values back after this.
      suitVae(this, findWidget(this, "upscaler")?.value);
    });
  },
});
