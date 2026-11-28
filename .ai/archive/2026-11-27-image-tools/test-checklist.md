# Image tools — manual test checklist (test site, staging @ 3fcea8a)

Built from `open-questions.md`, with expected results taken from the specs
(`docs/superpowers/specs/2026-11-27-markup-margin-design.md`,
`2026-11-27-image-links-in-discord-design.md`). Run on puzzbot.com, desktop browser + Discord.

**Setup:** a test hunt with: a puzzle that has ≥2 own images (one a transparent PNG); a
puzzle with evidence sourced from it; a sourceless evidence item; a mini puzzle (thread)
with an image; a meta with a long minis list if you have one.

## 1. Mark-up margin

- [ ] Open an image that was marked up **before** this release → marks sit exactly where they did.
- [ ] A shaded margin (~25% of the image on each side) shows around the image.
- [ ] In **each** of the four margins, draw: pen, line, arrow, highlighter, text → all draw there, not clamped to the image edge.
- [ ] You can't draw beyond the outer edge of the margin (marks stop at its edge).
- [ ] Save, reload the page, reopen → the margin marks are still there, in the same place.
- [ ] Eraser removes a mark that sits in the margin.
- [ ] Zoom and pan still work, and the fit-to-window view includes the margin.
- [ ] Transparent PNG: you can see where the image ends and the margin begins.
- [ ] Dark mode: margin shading and marks are still readable.
- [ ] Stroke width and text size look the same as before (they're fractions of the image, not of the framed box).

## 2. Evidence in the strip

- [ ] A puzzle's strip shows its own images first, then evidence sourced from it, with an "Evidence" badge, oldest first.
- [ ] Evidence thumbnails can't be dragged; reordering own images doesn't move them.
- [ ] Hover over evidence shows its note.
- [ ] Marks made on an evidence image from the strip show in the Evidence view, and the other way round.
- [ ] Remove on an evidence thumbnail → confirm says it will also disappear from the target's roll-up → it's deleted in both places.

## 3. Post to Discord

For each source below: add marks (including one in the margin, and a long text mark that wraps), add a message, Post.

| Source | Modal says | Lands in |
|---|---|---|
| [ ] Own strip image | puzzle's channel | puzzle channel |
| [ ] Evidence thumbnail in strip | puzzle's channel | source puzzle's channel |
| [ ] Evidence view (sourced item) | puzzle's channel | source puzzle's channel |
| [ ] Evidence view, sourceless item | hunt channel | hunt's own channel |
| [ ] Mini puzzle's image | puzzle's channel (thread) | the mini's thread, not the parent channel |

For each post check:
- [ ] Posted under **your** name and avatar (not the bot's); mentions in the message don't ping.
- [ ] The message, a blank line, then an "Open in dashboard" link.
- [ ] The snapshot matches the screen: every mark type, margin marks included (the image grows to fit them, transparent outside the image), text wrapped at the same place as in the editor.
- [ ] The success toast shows; the modal closes and the editor stays open.
- [ ] Posting with no message works (just the link and the image).
- [ ] A message starting with `!` is refused with an error shown.
- [ ] A message over 1500 chars can't be sent.
- [ ] Archived hunt: no Post to Discord button.
- [ ] *(Known gap, not fixed yet)* A user with no attach-files permission, or a locked thread: the post currently **goes through**. Note what happens; this is the open `attach_files` / locked-thread fix.

## 4. Deep links

- [ ] On **another device** (phone/tablet), open a posted "Open in dashboard" link → logs in if needed, the board opens with the puzzle's drawer and the image open in the editor.
- [ ] A mini's link (image-only form) opens the editor over the board.
- [ ] Sourceless evidence link opens the editor over the board.
- [ ] After it opens, the `?puzzle=&image=` part has gone from the URL; closing the editor or reloading doesn't reopen it.
- [ ] Remove an image from a puzzle, then open its old link → the drawer opens with a "That image is no longer on this puzzle" notice.
- [ ] Delete a puzzle, then open a link to it → you get the board and a notice, not a broken page.
- [ ] Open a link while logged out / as someone who can't see the hunt → no access (the normal login or hunt visibility rule).

## 5. Pinned info message — Images list

Watch the puzzle channel's pinned info message after each step:

- [ ] The pin has an **Images** list: `Image 1, Image 2…` in strip order, then `Evidence: <note>` lines, and each link opens the right image.
- [ ] Attach an image in the strip → it appears in the list.
- [ ] Remove an image from the strip → it's gone from the list.
- [ ] Reorder images in the strip → the list order follows.
- [ ] Delete an image region on the canvas (a locates crop) → it's dropped from the list.
- [ ] Add or remove an informs region on the canvas → the source puzzle's evidence line appears or goes.
- [ ] `!clue` with an image attached in a puzzle channel → that puzzle's pin gains an Evidence line.
- [ ] Change an evidence item's source puzzle → it leaves the old puzzle's pin and joins the new one's.
- [ ] A long note is cut short to ~40 chars with "…"; a note with `[ ] ( )` in it doesn't break the link.
- [ ] A puzzle with no images has no Images section.
- [ ] A puzzle with many images ends with "+N more on the dashboard", and that link opens the puzzle.
- [ ] A meta with a long minis list: the pin still updates (minis not cut); Images shrinks or is left out.
- [ ] A mini's pin links use the image-only form and open correctly.

## Results / notes

- 2026-11-27 user: margin drawing works; posting works; evidence shows in the image strip. Discord unfurled the dashboard link into a preview card; fixed in b29d5e3 (not deployed yet).
- 2026-11-27 user: pin Images list OK (reorder, delete, `!clue`, long-note truncation, meta pin); deep links OK. Overflow ("+N more") not tested by hand (covered by the tests).
- "Change evidence source" item is N/A: an evidence item's source is fixed when it's created; PATCH /api/evidence only edits note, image and target.
- Minis have no image strip (not on the board, no drawer). Their only way to get pin images is `!clue` with an image in the mini's thread.
- 2026-11-27 user: section 1 (mark-up margin) all passed.
- 2026-11-27 user: mini pin Images (via `!clue` in the mini's thread) works.
- 2026-11-27 user: posting lands in the right place from every source incl. mini thread; empty post OK; marks shared between strip and Evidence view; no Images section with no images.
- BUG found: image-only link (mini evidence) to deleted evidence still opened the editor, no notice. Fixed 014f045 (not deployed). Strip-image link was correct.
- Idea from user: dashboard links from Discord open many puzzbot.com tabs — have the extension reuse an existing dashboard tab. Not started.
- 2026-11-27 user: canvas informs/locates pin updates OK. Pushed staging @ 014f045 (unfurl fix + image-only link check) to test site.
- 2026-11-27 user: logged-out link → asked to log in.
- 2026-11-27 user: after login the link lands on the image open in the mark-up editor.
- 2026-11-27 user: deleted-puzzle link → board + 'That puzzle no longer exists' AND 'That image is no longer on the dashboard' (two stacked notices; second is redundant).
- 2026-11-27 user: archived hunt — no mark-up, no Post to Discord. Manual checklist COMPLETE (open: duplicate notice on deleted-puzzle link; attach_files/locked-thread gate).
- 2026-11-27: fixed attach_files/locked-thread gate (8235989) + single notice on deleted-puzzle link (eb9d58e) on image-tools; pushed to staging @ eb9d58e. Next: extension tab reuse for 1.2.2.
