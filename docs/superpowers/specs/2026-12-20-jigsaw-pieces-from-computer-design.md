# Jigsaw pieces from your computer (files, a folder, a zip)

Date: 2026-12-20. Status: approved by the user in conversation (2026-12-20). Builds on
`2026-12-20-jigsaw-boards-design.md`.

## How this works in real life

- Sometimes a puzzle's jigsaw comes as a set of piece images, often a zip or a folder, rather
  than as pictures on the puzzle. Up to about **30 pieces**; they may be **PNGs with
  transparency, any shape** (user, 2026-12-20).
- The pieces should **not** become the puzzle's own images (clutter in the strip).
- **Relative scale matters** (user, 2026-12-20): pieces keep their natural sizes relative to
  each other.
- Shaped pieces that fit together have overlapping bounding rectangles, so a click on a
  transparent corner of one piece must not grab it instead of the piece visible beneath.

## Goals

1. New jigsaw and Add pieces both offer **From your computer**: several files picked at once,
   a folder (picked, or dragged in), or a zip (picked or dragged in).
2. Each picture is uploaded as its own media row, **not attached to the puzzle**; its piece
   mark protects it from the media sweep (migration 085, already live on test).
3. Pieces are placed in **natural filename order** (`piece2` before `piece10`) at their
   **natural relative sizes**.
4. A progress line while uploading ("Uploading 7 of 30…"); a file that fails (not an image,
   too large, refused) is skipped, and the skipped files are named once at the end.
5. Clicks ignore **fully transparent pixels** of a piece: press, Move-drag selection and
   hover pick the topmost piece whose pixel under the pointer is not transparent. The
   selection outline and handles stay rectangular.
6. **Add pieces keeps relative scale** for every batch (puzzle pictures or computer):
   today each piece is made 0.25 of the board wide; instead the batch keeps natural relative
   sizes, scaled together so the batch fits the current view.

Non-goals: server-side unzip; nested zips; non-image files (skipped); pieces from a zip
labelled with their filenames; alpha-aware Eraser (it never touches pieces anyway).

## Approaches

- **Chosen:** unzip/read in the browser (fflate for zips, ~8 KB runtime dependency; the
  File System Access-free `webkitdirectory` input and drag-drop `webkitGetAsEntry` for
  folders), upload each picture with the existing upload call, create piece marks.
- Rejected: attach pictures to the puzzle first (the clutter the user wants to avoid);
  server-side unzip (more server code, slower for US teammates).

## Decided details (agent's calls, stated to the user)

- Accepted image types: whatever the existing upload accepts; everything else in a folder or
  zip (e.g. `__MACOSX/`, `.DS_Store`, text files) is skipped silently, not reported.
- Uploads run with a small concurrency (3) to keep the order of piece creation deterministic
  (create marks in filename order after uploads finish).
- Alpha hit-test: decode the piece's source once at a small size (≤ 256 px wide) into an
  offscreen canvas and read alpha there; a pixel counts as solid when alpha > 16. Until the
  sample is ready, the rectangle hit-test applies.
- A New jigsaw built from the computer has no puzzle pictures ticked by default.

## Tests

- Unit: natural filename sort; zip entry filtering (images kept, junk skipped); batch sizing
  keeps relative scale (two pieces, one twice the width of the other, stay 2:1); alpha
  hit-test picks the lower piece through a transparent corner of the upper one.
- Browser: pick a zip of 3 PNGs (one transparent-cornered) → 3 pieces on a new board, none in
  the puzzle's strip; a folder drop of 2 files; a non-image in the zip is skipped silently;
  a click on the transparent corner selects the piece beneath.
- Server: none new (upload and piece marks exist).
