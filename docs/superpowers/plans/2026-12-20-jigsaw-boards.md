# Jigsaw boards, one way to pan and zoom, Select all — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mark-up and the overlay pan and zoom the same way; the overlay picker gets Select
all; mark-up gains image **pieces** (add, move, resize, rotate, lock, remove), and a
**New jigsaw** button makes a plain board to build them on.

**Architecture:** A piece is a new mark kind (`piece`) in `media_markup`, so it rides
mark-up's existing storage, live sync, optimistic cache and snapshot. One migration adds
`piece_media_id` so the media sweep protects a piece's source with an indexed join. Piece
geometry reuses the overlay's handle maths through an adapter. Shared pan/zoom input goes in
`frontend/src/hooks/useZoomPan.ts`.

**Tech Stack:** Python 3.12 / Quart / MySQL-MariaDB (pytest, ruff, basedpyright); React +
TypeScript + Mantine + TanStack Query (vitest, Playwright 1.61.1).

**Spec:** `docs/superpowers/specs/2026-12-20-jigsaw-boards-design.md`

## Global Constraints

- Branch `jigsaw-pieces` (from local `staging`). Never push `main`. Pushing `staging` deploys to test.
- Python tests: `timeout 180 pipenv run python -m pytest tests/<file> -q > /tmp/t.log 2>&1`.
  Before any push: `pipenv run ruff check` and `pipenv run basedpyright bot/` (0 errors).
- Frontend: `cd frontend && timeout 300 npm test > /tmp/v.log 2>&1`; `npm run build`
  (tsc + vite); e2e `timeout 600 npm run e2e > /tmp/e2e.log 2>&1`, `npx tsc -p e2e`.
- Migration number **085**. CI runs MySQL 8.0, prod is MariaDB 10.11: no MariaDB-only syntax.
- Lock = pinned. Locked blocks move, resize, rotate, Remove — server-enforced. Anyone may unlock.
- The Eraser never touches pieces. Pieces draw under every other mark, in stored order.
- Add pieces is offered only when mark-up is opened from a puzzle's image strip.
- Board colours: white `#ffffff`, light grey `#d9d9d9`, dark grey `#3a3a3a`. Caption "Jigsaw".
- Board size: longest side ≤ **4096 px**; minimum **2000×1500**.
- Zoom range in both editors: **0.5× to 8× of Fit**.
- User-facing copy says "piece", "jigsaw", "lock"; never "mark kind".
- Layout changes (Tasks 7, 9) are shown to the user as screenshots before the branch lands on staging.
- Each task ends with its own commit; message ends with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **A second tab with stale state** moves/removes a piece someone just locked → server
   refuses with 409, the tab's optimistic change rolls back. (Task 4 web test; Task 5 cache test.)
2. **A piece whose source image fails to load** (deleted with its hunt, 404, decode error)
   → drawn as a labelled empty box "Image removed", still selectable and removable; Copy
   still works and leaves that piece out. (Task 7 render, Task 8 snapshot test.)
3. **Space typed inside a text mark** → inserts a space, does not start panning. (Task 1 test.)
4. **Undo of a piece someone has since locked** → delete refused, a toast, the undo step
   spent (no retry loop). (Task 7.)
5. **New jigsaw with nothing ticked** → a 2000×1500 board, no pieces, opens in mark-up.
   With pieces larger than the cap → pieces scaled down into the grid, board ≤ 4096 px.
   (Task 9 test.)

---

### Task 1: One way to pan and zoom

**Files:**
- Modify: `frontend/src/hooks/useZoomPan.ts`, `frontend/src/lib/canvasMath.ts`,
  `frontend/src/components/MarkupCanvas.tsx`, `frontend/src/components/overlay/OverlayEditor.tsx`
- Test: `frontend/src/lib/canvasMath.test.ts`, `frontend/e2e/pan-zoom.e2e.ts` (new)

**Interfaces:**
- Produces (in `canvasMath.ts`):
  - `wheelPanDelta(e: {deltaX: number; deltaY: number; deltaMode: number; shiftKey: boolean}, pageHeight: number): {dx: number; dy: number}`
    — the overlay's current arithmetic (`OverlayEditor.tsx` wheel effect), moved here unchanged.
  - `isPanPress(e: {button: number; ctrlKey: boolean}, spaceHeld: boolean): boolean`
    — true for middle button, or left button with Space held or Ctrl down.
  - `clampFitZoom(scale: number, fitScale: number): number` — clamps to `[0.5*fitScale, 8*fitScale]`.
  - `isTypingTarget(t: EventTarget | null): boolean` — input, textarea, contenteditable.
- Produces (in `useZoomPan.ts`): `useSpaceHeld(): { spaceHeld: boolean; spaceRef: React.MutableRefObject<boolean> }`
  (window keydown/keyup on `Space`, ignored when `isTypingTarget`, cleared on blur) and
  `useWheelPan(onPan: (dx: number, dy: number) => void): (el: HTMLElement | null) => void`
  (callback ref, non-passive listener, ignores ctrl+wheel; same callback-ref reasoning as `useWheelZoom`).

- [ ] **Step 1: Failing unit tests** in `canvasMath.test.ts`:
  - `wheelPanDelta` — line mode (deltaMode 1) multiplies by 16; Shift turns deltaY into dx and zeroes dy; Shift with deltaX already set uses it.
  - `isPanPress` — `{button:1}` true; `{button:0}` false; `{button:0}`+space true; `{button:0, ctrlKey:true}` true; `{button:2, ctrlKey:true}` false.
  - `clampFitZoom(0.1, 1) === 0.5`, `clampFitZoom(20, 2) === 16`, `clampFitZoom(3, 1) === 3`.
  - `isTypingTarget` — a fake `{tagName:"TEXTAREA"}` true, `{isContentEditable:true}` true, `{tagName:"DIV"}` false, null false.
- [ ] **Step 2:** Run vitest on that file; expect FAIL (not exported).
- [ ] **Step 3:** Implement the four helpers and two hooks.
- [ ] **Step 4: Wire mark-up** (`MarkupCanvas.tsx`): plain wheel pans via `useWheelPan` (setPan);
  pan on `isPanPress(e, spaceRef.current)` or no tool (keep the Pan tool); zoom min becomes 0.5
  (`Math.min(8, Math.max(0.5, …))` in `zoomAt` — mark-up's zoom is already relative to Fit);
  **F** key fits (skip when `isTypingTarget`); cursor shows grab when Space or Ctrl held.
- [ ] **Step 5: Wire the overlay** (`OverlayEditor.tsx`): replace its local Space handling and
  wheel effect with `useSpaceHeld` / `useWheelPan`; pan press uses `isPanPress` (adds Ctrl+drag);
  remember `fitScaleRef` at every `fit()`, clamp every zoom with `clampFitZoom`; add **+ / −**
  buttons beside Fit (zoom by 1.4 / 1/1.4 about the view centre). +/− keys with a layer
  selected still resize the layer.
- [ ] **Step 6:** vitest passes; `npm run build` passes.
- [ ] **Step 7: Browser test** `frontend/e2e/pan-zoom.e2e.ts` (reuse `wheel-zoom.e2e.ts`'s PNG
  fixture and openers), for each editor: plain wheel moves the red square on screen by the
  wheel delta; Space+drag, middle-drag and Ctrl+drag each move it by the drag; zoom-out
  stops at half of Fit (− pressed 5 times: square-to-centre distance stops shrinking);
  in mark-up with a text mark open, typing "a b" puts "a b" in the box and the square has not moved.
- [ ] **Step 8:** `timeout 600 npm run e2e > /tmp/e2e.log 2>&1` green; existing `wheel-zoom.e2e.ts` still green.
- [ ] **Step 9: Commit** `feat(markup, overlay): pan and zoom the same way in both editors`.

### Task 2: Select all in the overlay picker

**Files:** Modify `frontend/src/components/overlay/OverlayPicker.tsx`; Create
`frontend/src/lib/overlay/selectAll.ts`; Test `frontend/src/lib/overlay/selectAll.test.ts`

**Interfaces:** Produces `selectAllState(keys: string[], bgId: string | null, layerIds: Set<string>): "all" | "some" | "none"`
and `allLayerIds(keys: string[], bgId: string | null): Set<string>` (every key but the background).
Reused by Task 7 and Task 9's piece lists (without a background: pass `null`).

- [ ] **Step 1: Failing tests:** three keys a,b,c with bg a — `allLayerIds` = {b,c};
  `selectAllState` with {} → none, {b} → some, {b,c} → all; with bg null and {a,b,c} → all.
  Only-background list (`["a"]`, bg a) → `"none"` and the checkbox is disabled.
- [ ] **Step 2:** Run; FAIL.
- [ ] **Step 3:** Implement; in `OverlayPicker` add a Mantine `Checkbox` "Select all" above the
  cards (`indeterminate` on "some"; ticking sets `allLayerIds`, unticking clears). Changing the
  background removes it from the layers as today.
- [ ] **Step 4:** Tests pass; build passes.
- [ ] **Step 5: Commit** `feat(overlay): Select all in the picker`.

### Task 3: Migration 085, and the sweep protects a piece's source

**Files:**
- Create: `migrations/085_markup_piece_media.sql`
- Modify: `bot/store/mysqldb.py` (`MySQLMediaMarkupDb.create`, `get_orphaned`, `delete_if_still_orphaned`), `bot/store/markup_data.py`
- Test: `tests/test_media_gc.py`, `tests/test_media_store.py` (or the existing markup store test if one exists — check `grep -ln MediaMarkupJsonDb tests/`)

**Interfaces:** Produces `MediaMarkupJsonDb.create(media_id, kind, shape, style, text=None, piece_media_id: int | None = None)`.

- [ ] **Step 1:** Write the migration:
  ```sql
  ALTER TABLE `media_markup`
    ADD COLUMN `piece_media_id` INT(11) NULL DEFAULT NULL AFTER `media_id`,
    ADD KEY `idx_media_markup_piece_media` (`piece_media_id`),
    ADD CONSTRAINT `MediaMarkupPieceMediaID` FOREIGN KEY (`piece_media_id`)
        REFERENCES `media` (`id`) ON DELETE CASCADE ON UPDATE CASCADE;
  ```
  Header comment: set only for `kind = 'piece'`; CASCADE because a piece without its image is
  meaningless; the sweep never deletes a referenced source, so cascade fires only when the hunt goes.
- [ ] **Step 2:** Apply locally: `pipenv run python migrate.py` (dev DB). Confirm with
  `SHOW CREATE TABLE media_markup`.
- [ ] **Step 3: Failing live-DB tests** in `test_media_gc.py`, same pattern as
  `test_canvas_reference_protects_media`:
  - `test_a_piece_protects_its_source_media` — board media B, source media S; insert a
    `media_markup` row on B with `piece_media_id = S` → S not in `_orphan_ids()`; B also
    referenced by nothing else is in it (shows the join keys on `piece_media_id`, not `media_id`).
  - `test_a_piece_blocks_the_race_guard_delete` — `delete_if_still_orphaned(S)` returns 0 while the piece exists.
  - `test_removing_the_piece_frees_its_source` — delete the row → S back in `_orphan_ids()`.
- [ ] **Step 4:** Run; FAIL.
- [ ] **Step 5:** Add `LEFT JOIN media_markup pm ON pm.piece_media_id = m.id` … `AND pm.id IS NULL`
  to `get_orphaned` (update its docstring: five references), and
  `AND NOT EXISTS (SELECT 1 FROM media_markup pm WHERE pm.piece_media_id = %s)` to
  `delete_if_still_orphaned`. `create` writes `piece_media_id`.
- [ ] **Step 6:** `tests/test_media_gc.py` and markup store tests pass.
- [ ] **Step 7: Commit** `feat(markup): migration 085 — a piece's source image is kept by the sweep`.

### Task 4: The `piece` kind on the server

**Files:** Modify `bot/core/markup_shape.py`, `bot/core/markup.py`, `bot/web/actions.py`
(`create_mark`, `update_mark`, `delete_mark` routes), `bot/web/data.py` (`mark_to_json` unchanged
unless style `{}` needs care). Tests: `tests/test_markup_shape.py`, `tests/test_markup_service.py`, `tests/test_markup_web.py`.

**Interfaces:**
- `markup_shape.PIECE = "piece"`, added to `KINDS`. `parse_mark` for a piece reads
  `points` (1 point, within margin), `media` (int ≥ 1, not bool), `w` (0.005–2.0),
  `ar` (0.01–100), `rot` (any finite number, stored normalised to (-180, 180]), `locked`
  (bool, default False) and returns shape JSON with exactly those keys.
- `markup.create_mark(media_id, mark, style, hunt_id: int)` — for a piece: skip
  `parse_style`, store style `"{}"`, check `MediaJsonDb.get_by_id(media).hunt_id == hunt_id`
  else `MarkupRejected("That image is not in this hunt.")`, refuse `media == media_id`
  (`"A picture can't be a piece of itself."`), pass `piece_media_id`.
- `markup.update_mark(mark_id, media_id, style=None, text=None, points=None, piece: dict | None = None)`
  — `piece` may hold `w`, `rot`, `locked`. New `class MarkLocked(Exception)`; raised (message
  `"That piece is locked."`) when the stored piece is locked and the request does not set
  `locked: False`. An unlock may carry other changes in the same request. `style`/`text`
  ignored for pieces.
- `markup.delete_mark` raises `MarkLocked` for a locked piece.
- Routes: create passes `hunt_id=ctx["hunt"]["id"]`; PATCH reads `body.get("piece")`;
  both PATCH and DELETE map `MarkLocked` → **409** `{"error": "That piece is locked."}`.

- [ ] **Step 1: Failing shape tests:** a valid piece round-trips (two pieces with different
  `w` and `rot` so a swapped key fails); each of `media` missing / `"3"` / `True`, `w` 0 / 3,
  `ar` 0, two points, NaN rot → `MarkupRejected`; `rot` 270 stored as -90; `locked` defaults False.
- [ ] **Step 2: Failing service tests** (mocked DB, as the file does): style skipped for piece;
  other-hunt media refused; self-reference refused; locked piece: move refused, resize refused,
  delete refused; `{"locked": False, "w": 0.3}` on a locked piece unlocks and resizes; a text
  mark still keeps its text when none is given (regression).
- [ ] **Step 3: Failing web tests:** POST piece → 200 with `style == {}`; PATCH/DELETE of a locked
  piece → 409 and **no** markup push event and no audit; PATCH unlock → 200 with a push.
- [ ] **Step 4:** Run the three files; FAIL.
- [ ] **Step 5:** Implement.
- [ ] **Step 6:** Three files pass; `pipenv run ruff check`; `pipenv run basedpyright bot/` 0 errors.
- [ ] **Step 7: Commit** `feat(markup): piece marks — validated, hunt-scoped, lockable`.

### Task 5: Frontend data layer for pieces

**Files:** Modify `frontend/src/types.ts`, `frontend/src/lib/markupCache.ts`, `frontend/src/api.ts`
(`createMarkOptions`/`updateMarkOptions` bodies). Test `frontend/src/lib/markupCache.test.ts`, `frontend/src/api.markup.test.ts`.

**Interfaces:**
- `MarkKind` gains `"piece"`. `MediaMark.shape` gains optional `media?: number; w?: number; ar?: number; rot?: number; locked?: boolean`.
  `MediaMark.style` may be `{}` for a piece: type it `MarkStyle | Record<string, never>` and fix
  the few readers (`tsc` lists them).
- `MarkPayload` gains `media?, w?, ar?, rot?, locked?`. `MarkPatch` gains `piece?: { w?: number; rot?: number; locked?: boolean }`.
- `patchMark` merges `piece` fields into `shape`. PATCH body sends `piece` as given.
- A 409 on PATCH/DELETE rolls back like any other error and is shown via `notifyError`.

- [ ] **Step 1: Failing tests:** `patchMark` with `{piece:{locked:true}}` sets `shape.locked`
  and leaves `w`; with `{piece:{w:0.3}, points}` updates both; on two pieces only the targeted
  one changes. `api.markup.test.ts`: PATCH body for a piece carries `piece`; a 409 restores the previous shape.
- [ ] **Step 2–4:** FAIL → implement → pass; `npm run build`.
- [ ] **Step 5: Commit** `feat(markup): piece fields in the mark cache and API`.

### Task 6: Piece geometry and hit-testing

**Files:** Create `frontend/src/lib/pieces.ts`, test `frontend/src/lib/pieces.test.ts`; Modify
`frontend/src/lib/canvasMath.ts` (`markHit`, `topMarkAt`).

**Interfaces** (`pieces.ts`; `boardW/boardH` = the board's rendered size in px, as `imgBox` in MarkupCanvas):
- `pieceToLayer(m: MediaMark, boardW: number, boardH: number): Layer` — an overlay `Layer`
  in board px: `cx = x*boardW`, `cy = y*boardH`, `srcW = 1000`, `srcH = 1000*ar`, crop full,
  `sx = sy = w*boardW/1000`, `rot`, opacity 1, blend normal, visible true.
- `layerToPiece(l: Layer, boardW: number, boardH: number): { points: [[number, number]]; w: number; rot: number }`
  — inverse; `w = l.sx*1000/boardW` (aspect kept: `sy` ignored).
- `pieceHit(m: MediaMark, boardW: number, boardH: number, x: number, y: number): boolean` — point in the rotated rect.
- `piecesUnder(marks: MediaMark[]): MediaMark[]` / `marksOver(marks)` — split, stored order kept.
- `markHit` returns false for pieces (so the **Eraser** skips them). `topMarkAt` tries
  non-piece marks first, then pieces topmost-first (locked ones included — the editor
  selects a locked piece but refuses to drag it).
- The editor uses `handleAt` / `dragLayer` from `lib/overlay/geometry.ts` on `pieceToLayer(…)`
  with a `ViewTransform` built from the board image's client rect
  (`{scale: rect.width / boardW, offset: {x: rect.left, y: rect.top}}`, client px), then
  `layerToPiece`. Corner handles only (`nw ne se sw`) plus `rotate`; edge handles are not offered.

- [ ] **Step 1: Failing tests:** `layerToPiece(pieceToLayer(m))` round-trips for two pieces
  with different centre/w/rot; `pieceHit` true inside a 45°-rotated piece's centre and false
  at its unrotated corner; `markHit` on a piece is false (eraser); `topMarkAt` with a stroke
  over a piece returns the stroke, on bare piece returns the piece, on a locked piece returns that piece;
  `dragLayer` on corner `se` after `pieceToLayer` keeps aspect via `layerToPiece` (w changes, ar unchanged).
- [ ] **Step 2–4:** FAIL → implement → pass.
- [ ] **Step 5: Commit** `feat(markup): piece geometry and hit-testing`.

### Task 7: Pieces in the mark-up editor

**Files:** Modify `frontend/src/components/MarkupCanvas.tsx`, `MarkupModal.tsx`, `PuzzleImages.tsx`;
Create `frontend/src/components/PiecePicker.tsx`, `frontend/src/components/MarkupPieces.tsx`.

**Interfaces:**
- `MarkupModal` / `MarkupCanvas` gain an optional prop `pieceSources?: PickerImage[]`.
  `PuzzleImages` passes `pickerImages(images, evidenceItems, puzzleId)` minus the image being
  marked up. No other caller passes it, so Add pieces is hidden there.
- `PiecePicker({ images, onAdd(chosen: PickerImage[]), onCancel })` — tickable cards with
  Select all (Task 2 helpers, bg `null`). Also used by Task 9.
- `MarkupPieces({ marks, boardW, boardH, selectedId, onSelect })` renders pieces as
  absolutely-positioned `<img src="/api/media/{media}">` (CSS `translate/rotate`, width `w*boardW`,
  height `w*boardW*ar`) **between the base image and the SVG layer**; a failed load shows a
  bordered box with "Image removed". Locked pieces show a small lock icon badge.

- [ ] **Step 1: Screenshots for the user.** Capture the toolbar button, the PiecePicker and a
  selected piece (handles, Lock toggle, Remove) from the e2e fake dashboard as PNGs in the
  task report. (Controller shows them to the user before the branch lands on staging.)
- [ ] **Step 2: Behaviour:**
  - **Add pieces** (toolbar, only with `pieceSources`): each chosen image → one `create` with
    `{kind:"piece", points:[[centre of view]], media, w: 0.25, ar: naturalH/naturalW (load the
    image first), rot: 0, locked: false}`, successive pieces offset by 0.03 so none stack exactly.
    Each goes on the undo stack like any created mark.
  - Move tool: press on a piece selects it; drag body moves (`points`); corner handles resize
    (`piece.w`); rotate handle rotates (`piece.rot`, Shift snaps 15° as in the overlay). One
    PATCH on release, optimistic, as moves are today.
  - Lock toggle / Remove beside the selection. Locked: handles hidden, drags ignored, Remove
    disabled with tooltip "Unlock to remove"; still selectable. Escape deselects.
  - Eraser untouched (Task 6 made it skip pieces).
  - Undo of a piece someone has since locked: delete gets 409 → `notifyError` once; the step is spent.
- [ ] **Step 3:** vitest + build pass. A rendered-markup vitest for `MarkupPieces`: two pieces
  render in stored order before the SVG; a locked one has the lock badge; `onError` state shows "Image removed".
- [ ] **Step 4: Browser test** `frontend/e2e/jigsaw-pieces.e2e.ts` (fake API must echo the
  server's `markup` push after every write, as `given-live.e2e.ts` does): open a puzzle image,
  Add pieces → Select all → two pieces appear; drag one, its position persists after reopening;
  Lock it, drag again → unmoved; Eraser sweep across it → still there; Unlock → Remove → gone.
  Fake returns 409 on a PATCH → piece snaps back and a toast shows.
- [ ] **Step 5:** e2e green.
- [ ] **Step 6: Commit** `feat(markup): add, move, resize, rotate, lock and remove pieces`.

### Task 8: Copy and Post to Discord draw pieces

**Files:** Modify `frontend/src/lib/markupSnapshot.ts`, `frontend/src/components/MarkupCanvas.tsx`
(the `flattenMarkup(` call, ~line 573). Test `frontend/src/lib/markupSnapshot.test.ts`.

**Interfaces:** `FlattenOpts` gains `pieces?: Map<number, CanvasImageSource>` (keyed by source
media id). `drawMarkup` draws each piece after the base image and before strokes
(`ctx.translate(cx,cy); rotate; drawImage(src, -w/2, -h/2, w, h)` in board px), skipping a
piece whose source is missing. MarkupCanvas loads sources with
`loadSource(await fetchBlob(url), undefined)` (`lib/overlay/load.ts`; no source mark-up) before flattening.

- [ ] **Step 1: Failing tests** with the file's fake context: call order is base image →
  piece A → piece B → stroke; a piece with no entry in the map is skipped and the stroke still drawn;
  `rotate` receives `rot` in radians.
- [ ] **Step 2–4:** FAIL → implement → pass.
- [ ] **Step 5: Commit** `feat(markup): pieces appear in Copy and Post to Discord`.

### Task 9: New jigsaw

**Files:** Create `frontend/src/lib/jigsawBoard.ts` (+ test), `frontend/src/components/NewJigsawModal.tsx`;
Modify `frontend/src/components/PuzzleImages.tsx`.

**Interfaces:**
- `boardLayout(pieces: {w: number; h: number}[]): { boardW: number; boardH: number; placed: {cx: number; cy: number; w: number}[] }`
  — natural sizes in px; loose grid (columns = ceil(sqrt(n))), 10% gap, then free space equal
  to the grid's area again (×√2 each side); if the longest side > 4096, scale everything down
  to fit; at least 2000×1500; `placed` is normalised to the board (`w` as a fraction of boardW).
- `NewJigsawModal({ opened, onClose, puzzleId, uid, images: PickerImage[], onCreated(mediaId) })`
  — colour swatches (Global Constraints), PiecePicker list, **Create**. Create: draw the board
  on a canvas, `toBlob` PNG → `useUploadMedia(uid)` as `jigsaw.png` → `useAttachPuzzleImage(puzzleId)`
  → set the caption to "Jigsaw" (the request `useUpdateCaption` makes, `frontend/src/api.ts:2082`, called directly — that hook binds its media id at render, before the board exists) → one `create` per placed
  piece → `onCreated(mediaId)`, which opens it in mark-up. A failure part-way shows `notifyError`
  and still opens whatever was made.
- `PuzzleImages`: a **New jigsaw** button beside the add-image button.

- [ ] **Step 1: Failing tests** (`jigsawBoard.test.ts`): no pieces → 2000×1500, `[]`; two
  800×600 pieces → both inside the board, not overlapping, distinct centres; one 6000×4000
  piece → board longest side ≤ 4096 and the piece fits inside it; order kept (piece 0 left of piece 1).
- [ ] **Step 2–4:** FAIL → implement → pass.
- [ ] **Step 5: Screenshots** of the button and dialog as PNGs in the task report (as Task 7).
- [ ] **Step 6: Browser test** in `jigsaw-pieces.e2e.ts`: New jigsaw → dark grey → Select all →
  Create → a "Jigsaw" image appears on the strip and mark-up opens with the pieces.
- [ ] **Step 7: Commit** `feat(markup): New jigsaw — a plain board to build on`.

### Task 10: Guide and hand test

**Files:** Modify `docs/user-guide.md` (dashboard section: mark-up pieces, New jigsaw, pan/zoom
table for both editors, Select all); Create `docs/hand-tests/2026-12-20-jigsaw-boards.md`.

- [ ] **Step 1:** Guide text; screenshots regenerated with `ops/guide-screenshots` only if that
  script already covers mark-up/overlay (do not hand-make images). Build-check per `docs/agents`/AGENTS.md guide notes.
- [ ] **Step 2:** Hand-test script (numbered, with setup) — first the checks the suite can only fake:
  two people, two browsers, same board on **test**: A moves and locks Piece 1 → B sees it move
  and lock live, B's drag does nothing; B unlocks → A sees it; A removes Screenshot 3 from the
  puzzle's images → its piece still shows a day later (sweep); Copy and Post to Discord of the
  board shows the pieces; trackpad pinch and Space+drag on stetson in both editors.
  Mark it "not yet run".
- [ ] **Step 3: Commit** `docs: jigsaw boards in the guide, and their hand test`.

## Verification (end of branch)

- `timeout 900 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1` — green.
- `pipenv run ruff check`; `pipenv run basedpyright bot/` — 0 errors.
- `cd frontend && npm test && npm run build && npx tsc -p e2e && timeout 600 npm run e2e > /tmp/e2e.log 2>&1` — green, skipped count unchanged.
- Migration 085 pre-flighted on test and live DBs before push (FK needs every existing row's
  `piece_media_id` NULL — true for a new column; check the `media` engine is InnoDB).
