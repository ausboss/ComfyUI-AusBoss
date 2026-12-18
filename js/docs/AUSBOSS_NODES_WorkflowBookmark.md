# Workflow Bookmark

Mark spots in a big workflow and jump straight to them with a shortcut key.

Use it when you keep panning back and forth between distant parts of a graph—like your model loaders, prompt, sampler, and upscale section. Drop a bookmark card beside each part, pick a key, and press that key anytime to glide right there.

## Quick start

1. Add a **Workflow Bookmark 🆎** node next to a section or inside a Group.
2. Each new bookmark automatically picks the next free number key (`1`, `2`, `3`…). Click the **Key** badge to record any other key, number-pad key, or combo such as `Shift + 1` or `Alt + 2`. Press **Backspace** while recording to clear it.
3. Choose **Frame**:
   - **Here** places the bookmark cleanly in the open top-left of your screen (clear of ComfyUI's top bar and left sidebar) at your chosen **Zoom**.
   - **Group** automatically frames the entire Group the bookmark sits inside, so it fits cleanly on any screen size.
4. For **Here**, drag **Zoom** to scrub (`0.15×`–`4.00×`), click to type a value, or press the viewfinder button beside it to grab the canvas zoom you have right now.
5. Rename the node's title to name the spot in your jump menus. If you leave the default title alone and place the bookmark inside a Group, menus automatically show that Group's name.

## Jumping around

- **Keyboard:** Press the bookmark's key anywhere on the canvas (outside text boxes and dialogs). Top-row `1` and number-pad `1` both work by default.
- **Bounce back:** Press the same bookmark key a second time while you are already there to glide right back to where you were working before the jump.
- **Top bar menu:** Whenever the open workflow has bookmarks, a compact bookmark button appears in the top bar listing every bookmark in shortcut order (`1`, `2`, `3`…) plus **Previous view**.
- **Right-click menu:** Right-click empty canvas space → **Bookmarks 🆎** to jump by mouse.
- **Command Palette & keybindings:** Search **Workflow Bookmarks** for *Return to previous view*, *Jump to next bookmark*, *Jump to previous bookmark*, and *Add bookmark at current view*.
- **Collapsed bookmarks still work:** Collapse the node if you want an even smaller footprint on the canvas—its shortcut key keeps working.

## Settings (`Settings → 🆎 AusBoss → Bookmarks`)

- **Smooth glide:** Glide to bookmarks over a short ease instead of snapping instantly.
- **Press again to return:** Pressing the active bookmark's key a second time returns to your previous view.
- **Separate number pad:** Off (default) treats top-row numbers and number-pad numbers as the same shortcut. On lets you bind `Num 1` separately from `1`.
- **Top bar menu:** Show or hide the compact jump button in ComfyUI's top bar.
- **Right-click menu:** Show or hide **Bookmarks 🆎** on the empty-canvas context menu.
- **Jump pill:** Show or hide the brief confirmation pill at the bottom of the screen after a jump.

## Technical details

- **Scoped to the active tab:** One global keyboard listener reads only the currently displayed workflow root (`app.canvas.graph.rootGraph`) and its own subgraphs. Bookmarks in other open workflow tabs never trigger or switch tabs.
- **Subgraph support:** Bookmarks placed inside a subgraph can be reached from the root graph and vice versa within the same workflow.
- **Duplicate keys:** Pasting or duplicating a bookmark into a workflow that already uses its key automatically advances the copy to the next free key. If two bookmarks are manually given the same key, both key badges turn amber and pressing the key cycles between them.
- **Virtual execution:** The node has no inputs or outputs, is marked virtual on the frontend, and never enters a prompt. Its settings are saved in `properties.ausboss_bookmark`.
