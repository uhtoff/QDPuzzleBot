# Image overlay — manual browser checklist (desktop, test site or local)

Open from a puzzle's drawer → image strip → **Overlay** button (64 px, layers icon).

## Driving examples
- [ ] Westeros-style: map background, 3+ transparent stickers; scale one, Copy size → Paste size to others; rotate with the handle and with Shift (15° snaps); the crosshair stays put while rotating; clicking a sticker's transparent corner selects the one below.
- [ ] Logo-style: paste a logo, paste a white-shape screenshot, crop it, Multiply, stretch with a side handle, rotate.
- [ ] Park a layer off the edge: dashed outline grows; hide it: outline shrinks. Save → image appears in the strip, sized to the outline; open it in the mark-up editor.

## Mark-up snapshot (new this session)
- [ ] An image with arrows and a note in the margin, picked as a **layer** with "Include mark-up" ticked: arrows and note show, note not cut off. Unticked: clean image.
- [ ] Same image picked as the **background**, ticked: the frame and export include the margin note, transparent around the image. Stored mark-up unchanged afterwards.
- [ ] Post to Discord from the mark-up editor with a margin note still posts the same picture (Task 0 refactor).
- [ ] Picker: Start is briefly disabled while mark-up loads; ticking an image as Background unticks its Layer box; Skip opens the empty editor ("Paste, drop or choose an image for the background").

## Paste / Esc / drawer
- [ ] Paste a layer in the editor → the puzzle's image strip does NOT gain it.
- [ ] Paste an image while the picker shows → not in the strip; it opens the editor as background.
- [ ] Esc on the canvas with a layer selected → deselects; overlay AND drawer stay open.
- [ ] With changes, Esc with nothing selected → "Discard this overlay?"; Esc on that confirm dismisses it and the editor stays; Discard closes.
- [ ] Mark-up modal opened from the drawer: Esc closes only the mark-up modal (drawer stays).
- [ ] Open → Start with defaults → close straight away: no prompt.

## Keyboard / undo
- [ ] Typing digits/arrows in a NumberInput edits only that field.
- [ ] Type a value in X, then drag the layer → one Ctrl+Z reverts the whole drag.
- [ ] Click a layer row, then press an arrow → the layer moves.
- [ ] Select a layer, click Flip, Ctrl+Z → flip undone; Ctrl+Shift+Z / Ctrl+Y redo, with Flip still focused.
- [ ] Click a panel button, press Esc → deselects, no discard prompt.
- [ ] Hold Shift+arrow 1–2 s, release, one Ctrl+Z → whole hold undone; a single press is one step.
- [ ] Esc while a NumberInput is focused in crop mode → note what happens.

## Output
- [ ] Copy → paste into Discord. Download saves overlay.png. (Safari, if available: Copy copies.)
- [ ] Crop a layer small, scale it, Reset transform → comes back at a sensible size, not tiny.
- [ ] Save failure (overlay over the upload cap) → red notice ending "— use Download instead."
- [ ] Archived hunt: no Overlay button.
