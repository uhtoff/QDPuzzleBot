# Jigsaw boards in mark-up, one way to pan and zoom, Select all in the overlay

Date: 2026-12-20. Status: design, awaiting approval.

> **Partly superseded 2026-12-23:** "the board's size is fixed when it is made" no longer holds
> on screen. The picture file is still fixed, but the board is drawn bigger to hold pieces put
> past its edge and shrinks back when they return (user, 2026-12-23: grow by itself, shrink
> back). See `frontend/src/lib/boardExtent.ts` and AGENTS.md "Jigsaw boards grow".

Supersedes one non-goal of `2026-12-19-evidence-jigsaw-design.md` ("a blank-background mode
for the overlay"): a plain background is now wanted, but it lives in mark-up as a jigsaw
board, not in the overlay.

## How this works in real life

- A team has several screenshots (puzzle images, or evidence attached to the puzzle) that
  have to be fitted together like a jigsaw. Working it out takes a while, and more than one
  person may have a go, at different times.
- The **overlay** makes a picture to use somewhere else (Copy, Save to puzzle). It stays as
  it is (user, 2026-12-20).
- **Mark-up** is saved and shared: every mark is stored per image and everyone on the team
  sees it live. A jigsaw built in mark-up is therefore the team's, and anyone can come back
  to it and carry on.
- The costly mistakes: a piece knocked out of place after someone fitted it (hence Lock);
  losing a half-built jigsaw (hence building it where it is stored).
- Users move between the overlay and mark-up and expect the same hand movements to pan and
  zoom in both. Today they differ (see section 3).

## Goals

1. **New jigsaw**: make a plain coloured board as one of the puzzle's images.
2. In mark-up, **add pieces** to an image from the puzzle's image list, with **Add all**.
3. A piece can be **moved, resized, rotated, locked and removed**. Lock = pinned: it
   cannot be dragged until unlocked; anyone can unlock it (user, 2026-12-20: option 1, not
   flattening).
4. Pan and zoom work the same way in mark-up and the overlay.
5. The overlay picker gets **Select all** for layers.

Non-goals: cropping a piece (could follow); making an existing board bigger (follow-up);
flattening a piece into the board; saving overlay layouts to reopen (rejected, see
Approaches); a piece showing its source image's own mark-up; any Discord command.

Anti-goal: a fitted piece ending up somewhere other than where the last person left it.

## Approaches

- **A. The board is an ordinary uploaded image; pieces are a new kind of mark.** Chosen
  (user, 2026-12-20). Reuses mark-up's storage, live sync, undo, Copy/Post to Discord and the
  image strip. Cost: the board's size is fixed when it is made.
- B. A new "board" entity with its own editor. Resizable, but rebuilds live sync, undo and
  posting, and gives a second editor to drift from the first. Rejected.
- C. Save overlay layouts and reopen them. Rejected: contradicts the split above.

## 1. New jigsaw

- A **New jigsaw** button beside the puzzle's image strip (`PuzzleImages.tsx`, next to the
  add-image button).
- It opens a small dialog: a colour (white, light grey, dark grey — *builder's call on the
  exact swatches*), and the puzzle's images as tickable cards with **Add all**, the same
  list the overlay picker uses (`pickerImages` / `stripItems`, so attached evidence is in
  it, labelled "Evidence from …").
- **Create** draws a solid PNG in the browser, uploads it with the existing upload call and
  attaches it to the puzzle (the same two calls the overlay's Save uses), captioned
  "Jigsaw". It then creates one piece mark per ticked image and opens the board in mark-up.
- **Board size** (*my call*): from the ticked pieces at natural size laid out in a loose
  grid, with about as much free space again, longest side capped at **4096 px** (Copy /
  Post to Discord already shrink to 4096 px, and staying under 16 Mpx keeps the board off
  the slow tiled path, `MAX_DIRECT_PIXELS`), and a sensible minimum (e.g. 2000×1500) when
  nothing is ticked. Pieces are scaled down to fit that grid if needed, and start in it,
  not stacked.
- A blank solid PNG compresses to almost nothing. Copy / Post of a board full of photos
  can still meet the existing 9 MB snapshot limit; that is handled as it is today.

Example: Plum Meta has six screenshots. New jigsaw, dark grey, Add all, Create → a "Jigsaw"
image appears on Plum Meta's strip and opens in mark-up with the six pieces in a grid.

## 2. Pieces in mark-up

**Storage.** A new mark kind, `piece`, in the existing `media_markup` table. Shape:
`{"points": [[cx, cy]], "media": <source media id>, "w": <width as a fraction of the board
width>, "ar": <source height / source width>, "rot": <degrees>, "locked": false}`. The
height follows from `ar`. *Revised while planning:* one migration adds a nullable,
indexed `piece_media_id` column (FK to `media`, ON DELETE CASCADE) written for piece marks
only, so the media sweep can protect sources with an indexed join rather than a JSON scan. Validated in `bot/core/markup_shape.py` like the other kinds: the centre within
the margin, `w` and `rot` in range, `media` an integer. A piece has **no style**: the
`piece` kind skips `parse_style` and stores an empty style (`{}`), and the frontend type
allows that. *My call.*

- The server checks the source media is **in the same hunt** as the board (a piece must not
  show another team's image). *Builder: find the existing hunt-ownership check on media and
  reuse it.*
- `update_mark` (`bot/core/markup.py`) today changes points, style and text only. It must
  also accept a piece's `w`, `rot` and `locked`, re-validated the same way.
- **What Lock blocks** (*my call*): move, resize, rotate and Remove, refused by the server
  too (`update_mark`, `delete_mark`), not only the UI, so a second tab with stale state
  can't change it. Unlocking is an update like any other. An undo that would change a piece
  someone has since locked is refused with a toast, and that undo step is spent.
- **The Eraser never touches pieces**, locked or not (*my call*): it is for ink. Pieces
  are removed only with Remove. The eraser's hit-test skips `piece` marks.
- **A piece protects its source image** (user, 2026-12-20). The media sweep
  (`bot/core/media_gc.py`, via `get_orphaned` / `delete_if_still_orphaned` in
  `bot/store/mysqldb.py`) must count an image as used while any `piece` mark points at it,
  even after it is detached from the puzzle. Example: Screenshot 3 is a piece on Plum
  Meta's jigsaw and is then removed from Plum Meta's images → it stays stored and the piece
  keeps showing it. Both queries need the check (the second is the race guard); test both.
- A source image gone anyway (its hunt deleted, or a bug): the piece draws as a labelled
  empty box ("Image removed") and can still be removed. No foreign key (it lives in JSON).

**In the editor** (`MarkupCanvas.tsx`):

- An **Add pieces** button opens the same tickable list with Add all. New pieces land in
  the middle of the current view, offset so they don't stack exactly.
- **Add pieces is offered only when mark-up knows the puzzle** (opened from a puzzle's image
  strip). From the hunt board or the Evidence view it is not shown. *My call*, keeps the
  picture list well defined.
- Any image can take pieces, not only a board; a board is just the roomy option.
- With the **Move** tool, dragging a piece moves it; a selected piece shows corner handles
  (resize, aspect kept) and a rotate handle. *Builder: reuse `lib/overlay/geometry.ts`
  handle maths where it fits.* A lock toggle and Remove sit by the selection.
- A locked piece shows a small lock badge, ignores drags and handles, and can still be
  selected to unlock it.
- Pieces draw **under** every other mark (lines, text, stamps go on top), in creation
  order. *My call.* No bring-to-front for now.
- Undo removes pieces you added, as it removes other marks you added. Moving, resizing,
  rotating and locking are not undone, as moving other marks is not today. *(Corrected
  while planning: the first draft said undo covered moves, which mark-up does not do.)*
- Pieces are part of mark-up, so Copy / Post to Discord / snapshots (`markupSnapshot.ts`)
  must draw them, loading each source image the way the overlay loads images.
- Live sync and the optimistic "on screen at once, saved in the background" behaviour are
  as for existing marks (see memory: dashboard instant feedback).

## 3. One way to pan and zoom

Today:

| | Mark-up | Overlay |
|---|---|---|
| Zoom | Ctrl+wheel; + / − / Fit buttons; never below Fit | Ctrl+wheel; Fit button and F; freely out |
| Plain wheel | scrolls the modal | pans (Shift = sideways) |
| Drag to pan | Pan tool (no tool), or Ctrl+drag | Space+drag, or middle button |

After, **both**:

- Ctrl+wheel / trackpad pinch zooms about the cursor (already shared: `useWheelZoom`).
- **+ / − / Fit** buttons; **F** fits (when focus isn't in a text field).
- Plain wheel pans; Shift+wheel pans sideways.
- Drag to pan with **Space+drag, middle-button drag, or Ctrl+drag**. Mark-up keeps its Pan
  tool. Space must not pan while typing in a text mark.
- Zoom range the same in both: from half of Fit to 8× Fit. *My call*: mark-up gains a
  little zoom-out, useful on a large board.
- Keys that already mean something else stay: in the overlay, + / − with a layer selected
  still resize the layer.

Add the shared parts to the existing `hooks/useZoomPan.ts` (today it holds only
`useWheelZoom`, used by CanvasView, MarkupCanvas and OverlayEditor): wheel pan, drag pan,
key handling, so the two editors cannot drift apart again. CanvasView (the hunt canvas) is
**out of scope** for this change; *my call*, it can adopt the hook later. The two keep their own transforms (CSS transform
in mark-up, canvas view transform in the overlay).

## 4. Select all in the overlay picker

`OverlayPicker.tsx`: a **Select all** checkbox above the cards ticks every image except the
background as a layer; unticking it clears them. Indeterminate when some are ticked.

## Order of work

1. Pan and zoom (section 3). Small, independent, fixes a daily annoyance.
2. Select all (section 4).
3. Piece marks on the server and in mark-up (section 2).
4. New jigsaw (section 1).

Layout changes (the New jigsaw dialog, the Add pieces list, piece handles) get a mock-up
shown to the user before they are committed (user preference).

## Tests

- Server: the media sweep keeps an image a piece points at, in both orphan queries, and
  still sweeps it once the piece is removed.
- Server: `piece` shape validation (range, missing fields, other-hunt media refused), update
  of w/rot/locked, move of a locked piece refused, unlock then move allowed.
- Frontend unit: piece geometry (move/resize/rotate in normalised coords, two pieces so a
  swap is caught), snapshot draws pieces under other marks, picker Select all.
- Browser (Playwright, `frontend/e2e/`): the pan/zoom gestures in both editors; drag a
  piece, lock it, drag again and it stays.
- Hand test (tracked file under `docs/hand-tests/`): two people on the same board, one
  moves and locks a piece, the other sees it and cannot drag it.

## Left to the builder

Exact swatches and default sizes; where the lock toggle and Remove sit; the piece handle
look (match the overlay's); how the shared pan/zoom hook is cut.
