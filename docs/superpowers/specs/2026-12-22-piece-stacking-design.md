# Jigsaw pieces: moving a piece forwards and backwards in the stack

Date: 2026-12-22. Status: approved by the user in conversation. Builds on
`2026-12-20-jigsaw-boards-design.md` (pieces draw under all ink, in stored order).

## How this works in real life

- Shaped pieces overlap while being fitted; the one on top hides part of the one below.
  The user wants to change which is on top (user, 2026-12-22).

## Rule

- Under a selected piece, beside Lock / Remove: **Forward**, **Backward** (one step) and
  **To front**, **To back** (all the way).
- One step moves the piece past the **next piece that overlaps it** in that direction
  (rotated rectangles intersect) — stepping past a piece elsewhere on the board would change
  nothing visible. With no overlapping piece in that direction, the step buttons are disabled.
- To front / To back move it above / below **every** piece on the board.
- A **locked** piece keeps its place: its stacking buttons are disabled (tooltip "Unlock to
  move it"); other pieces can still go above or below it.
- Pieces still draw under all ink (lines, text, stamps). Stacking only orders pieces among
  themselves.
- Live, shared and saved like every other piece change; undo does not cover it (as moves).

## How

- Piece shape gains optional `z` (finite number). Pieces draw and hit-test in ascending
  `z`, ties and missing `z` falling back to today's stored order. A new piece gets
  `z = max(z of the board's pieces) + 1` (or none if it is the first).
- PATCH `piece: { z }` sets it; the server validates it (finite, |z| ≤ 1e9) and refuses it on
  a locked piece (409, like other changes). No migration (JSON shape).
- Forward: new z = midpoint between the overlapping piece just above and the next piece above
  that one, or that piece's z + 1 when it is the top. Backward mirrors it. To front = max + 1,
  To back = min − 1. Pure functions, unit-tested.

## Tests

- Server: z accepted, validated, refused on a locked piece; existing pieces without z still
  valid.
- Unit: ordering with/without z; Forward/Backward skip non-overlapping pieces; disabled when
  nothing overlaps; To front/back; new pieces land on top.
- Browser: two overlapping pieces — Forward on the lower puts it on top (its image is drawn
  after the other) and the click target follows; the change reaches a second tab via the push.

When neighbours tie in z (for example on boards made before stacking), the unlocked pieces are
renumbered around the locked ones, so a step still moves a piece exactly one place.
