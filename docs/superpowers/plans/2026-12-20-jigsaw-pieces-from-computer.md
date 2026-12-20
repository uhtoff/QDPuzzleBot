# Jigsaw pieces from your computer — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** New jigsaw and Add pieces can take pieces from files, a folder or a zip on the
user's computer; Add pieces keeps relative scale; clicks ignore transparent pixels of pieces.

**Architecture:** Pure helpers in `frontend/src/lib/pieceFiles.ts` (collect, filter, sort,
unzip) and `frontend/src/lib/pieceLayout.ts` (batch sizing); a "From your computer" source in
the shared `PiecePicker`; uploads via the existing upload request without attaching to the
puzzle; alpha sampling in `frontend/src/lib/pieceAlpha.ts` consulted by `topMarkAt`'s piece pass.

**Tech Stack:** React + Mantine + TanStack Query; vitest (node, no jsdom); Playwright 1.61.1; fflate.

**Spec:** `docs/superpowers/specs/2026-12-20-jigsaw-pieces-from-computer-design.md`
(and `2026-12-20-jigsaw-boards-design.md` for the existing pieces model).

## Global Constraints

- Branch `jigsaw-pieces` in worktree `/home/russ/projects/puzzbot/.claude/worktrees/bridge-cse_01AJEeokBV1AvkE2JmEKckcf`. Never push.
- Frontend checks (from `frontend/`): `npm test`, `npm run build`, `npx tsc -p e2e`, focused `timeout 600 npx playwright test e2e/<file>`. `e2e/wheel-zoom.e2e.ts` is a known flake (fails ~2–4/40 on old staging too).
- Up to ~30 pieces per batch. Relative scale is preserved always. Pieces from the computer are NOT attached to the puzzle.
- Piece `w` must stay within `PIECE_W_MIN`..`PIECE_W_MAX` (`frontend/src/lib/pieceEdit.ts`, server range 0.005–2).
- Upload concurrency 3; marks created in natural filename order after uploads finish.
- Alpha threshold: solid when alpha > 16; sample decoded ≤ 256 px wide.
- Copy: "From your computer", "Uploading N of M…", "Skipped: <names>". Says "piece", "jigsaw".

## Review Focus

1. A zip with `__MACOSX/` resource forks and `.DS_Store` → those skipped silently, real PNGs kept.
2. A batch where one upload is refused (too large) → the rest still become pieces; one message names the skipped file.
3. Two interlocking transparent pieces → a click through a transparent corner selects the piece beneath.
4. Add pieces with a 400 px and an 800 px picture → their widths stay 1:2 on the board.
5. Closing the dialog mid-upload is blocked (as New jigsaw already does), so no half batch is lost silently.

---

### Task 1: Add pieces keeps relative scale

**Files:** Create `frontend/src/lib/pieceLayout.ts` (+ `.test.ts`); Modify `frontend/src/hooks/usePieceEditor.ts` (the `create({ kind: "piece", … w: PIECE_W …})` loop, ~line 185), `frontend/src/lib/pieceEdit.ts` if `newPiecePoints` needs the widths.

**Interfaces:** Produces `batchPieceWidths(sizes: {w: number; h: number}[], viewW: number, boardW: number): number[]` — fraction-of-board widths, preserving ratios between pieces, the batch's widest piece at most 0.25 of the board (today's single-piece size) and the batch's laid-out row fitting within the visible width `viewW` (board px); clamped to PIECE_W_MIN..PIECE_W_MAX.

- [ ] Failing tests: [400, 800] wide → results 1:2; one piece → 0.25 when it fits; 30 pieces → all fit within viewW in total row width (or rows), none below PIECE_W_MIN; order kept.
- [ ] Implement; wire into Add pieces so every batch uses it.
- [ ] `npm test`, build, `e2e/jigsaw-pieces.e2e.ts` (update any assertion that pinned w = 0.25, stating why in the commit body).
- [ ] Commit `feat(markup): Add pieces keeps pieces' relative sizes`.

### Task 2: Pieces from files, a folder or a zip

**Files:** Create `frontend/src/lib/pieceFiles.ts` (+ `.test.ts`); Modify `frontend/src/components/PiecePicker.tsx`, `frontend/src/components/NewJigsawModal.tsx`, `frontend/src/hooks/usePieceEditor.ts` / `MarkupCanvas.tsx` (Add pieces path), `frontend/package.json` (+ `fflate`, exact version, runtime dependency), `frontend/e2e/fakeApi.ts`, `frontend/e2e/jigsaw-pieces.e2e.ts`.

**Interfaces:**
- `naturalCompare(a: string, b: string): number`.
- `isImageName(name: string): boolean` — png/jpg/jpeg/gif/webp, not under `__MACOSX/`, not dotfiles.
- `filesFromZip(data: Uint8Array): Promise<File[]>` (fflate `unzip`), images only, sorted naturally by full path.
- `filesFromDrop(items: DataTransferItemList): Promise<File[]>` (files and folders via `webkitGetAsEntry`, recursive; zips inside a drop are unzipped), and the picker's folder input uses `webkitdirectory`.
- `uploadPieceFiles(files: File[], upload: (f: File) => Promise<{id: number}>, onProgress: (done: number, total: number) => void): Promise<{ uploaded: {file: File; mediaId: number}[]; skipped: string[] }>` — concurrency 3, results in input order.
- PiecePicker gains a "From your computer" section: buttons "Choose files…", "Choose a folder…", "Choose a zip…" and a drop zone; chosen files are listed (name + small preview) and ticked by default; the existing action creates pieces from ticked puzzle pictures and computer files together, uploading the files first (progress line), then laying out with Task 1 (Add pieces) / `boardLayout` (New jigsaw), using natural sizes read after upload.
- Upload with the existing request behind `useUploadMedia(uid)` — do NOT attach to the puzzle. Respect `useUploadMaxBytes()` client-side (skip and name files over it).

- [ ] Failing unit tests: natural sort (`piece2` < `piece10`, folder paths); `isImageName` (keeps `a/b.PNG`, drops `__MACOSX/._a.png`, `.DS_Store`, `notes.txt`); `filesFromZip` on a zip built in the test with fflate `zipSync` (3 images + junk → 3 files in order); `uploadPieceFiles` with a fake upload that fails one file → others uploaded in input order, skipped names the failed one, progress called up to total.
- [ ] Implement helpers, picker section, both callers; closing blocked while uploading.
- [ ] Browser tests (fake API must accept uploads and serve the uploaded bytes, as the server does): New jigsaw from a zip of 3 PNGs → 3 pieces, none in the puzzle's strip; Add pieces from 2 chosen files; a zip holding a `.txt` → skipped silently; one oversized file → named once.
- [ ] `npm test`, build, `npx tsc -p e2e`, jigsaw e2e. Commit `feat(markup): jigsaw pieces from files, a folder or a zip`.

### Task 3: Clicks ignore transparent pixels

**Files:** Create `frontend/src/lib/pieceAlpha.ts` (+ `.test.ts`); Modify `frontend/src/lib/canvasMath.ts` (`topMarkAt` piece pass) or the piece pass in `usePieceEditor` — whichever owns the press decision — and the place that loads piece images (MarkupPieces) to feed samples.

**Interfaces:**
- `alphaAt(sample: {w: number; h: number; alpha: Uint8ClampedArray}, u: number, v: number): number` — u,v in 0..1 of the piece's own (unrotated) box.
- `isSolidAt(sample, u, v): boolean` — alpha > 16.
- A small cache `pieceAlphaSamples: Map<mediaId, Sample>` filled when a piece image loads (decode ≤ 256 px wide via createImageBitmap resize + OffscreenCanvas/canvas getImageData); missing sample → treat as solid (today's behaviour).
- Piece hit = inside rotated rect (existing `pieceHit`) AND (no sample OR solid at the piece-local u,v).

- [ ] Failing unit tests: `alphaAt` maps corners/centre correctly on a 4×4 sample; `topMarkAt` with two overlapping pieces where the upper's sample is transparent at the click → returns the lower; solid → upper; no sample → upper (fallback).
- [ ] Implement; browser test: two overlapping pieces, the upper a PNG with a transparent corner over the lower; click in the overlap's transparent corner selects the lower.
- [ ] Checks; commit `feat(markup): clicks go through a piece's see-through parts`.

## Verification

- `npm test`, `npm run build`, `npx tsc -p e2e`, full `npm run e2e` (wheel-zoom flake aside), `pipenv run python -m pytest tests/test_markup_web.py tests/test_media_web.py -q`.
- Update `docs/user-guide.md` "Jigsaw boards" and `docs/hand-tests/2026-12-20-jigsaw-boards.md` with a zip/folder check (Task 2's commit or a final docs commit).
