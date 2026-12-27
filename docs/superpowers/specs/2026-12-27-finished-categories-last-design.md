# Finished categories go to the end of their hunt's block

Date: 2026-12-27 · Status: built 2026-12-27 (`bot/core/category_order.py`), at the user's request.

## How this works in real life

- A hunt's Discord categories sit together in the server: the main one, one per group, then voice. A new
  group's category is made just below the main one.
- Two hunts can share a server. Each stays in its own block (user, 2026-12-27).
- A misplaced category costs a scroll. A failed solve costs far more, so ordering never holds up a solve.

## The rule (user, 2026-12-27)

A category whose target puzzles are all solved moves to the end of its own hunt's block, above the voice
category.

## Examples

- The Midway's meta is solved while feeders are still open: the category moves. Only targets count.
- A category holds two metas and one is solved: it stays until the second is.
- A group with no target never moves. Nor does the hunt's main category, whatever is solved in it.
- A group split over several categories moves as one, with its "— solved" category.
- Several finished ones sit in the order they were finished, newest lowest.
- A target is reopened, or a finished category gets a new unsolved target: it returns to just above the
  finished ones.
- Hunts A and B share a server: A's finished categories stay above everything of B's.

## Design

- `plan` works out the order from the database and the channel cache. It only permutes the places the hunt
  already holds, so other hunts, hand-made categories and voice never move, and unfinished categories keep
  the order people gave them.
- `settle` sends one bulk request, under `layout_lock`, and none when nothing is out of place.
- `schedule` runs it in the background three seconds after a solve, a reopen, or a group gaining, losing or
  being deleted with its target. Several triggers cost one look. A failure is logged only.
- `!reconcile` (both or Discord only) reports `category_order`, and with apply does it. That is how a hunt
  already under way catches up.
- Archived hunts are left alone. No setting, no migration.

## Approaches

1. **Permute the hunt's own places (chosen).**
2. Move to the bottom of the server: mixes hunts that share one; the user ruled it out.
3. `category.edit(position=...)` per category: renumbers from a stale cache; the cause of two past faults.

## Added after the hand test (user, 2026-12-27)

FC11 showed Hunt B made between Hunt A's groups and A's voice category: `create_hunt` used a fixed place, "number of
categories minus 2", and a voice category was always made at the bottom of the server. The blocks above were assumed,
not kept. Now:

- A new hunt goes below the last category of any hunt on the server, voice included; hand-made categories under
  those stay at the bottom. The first hunt on a server stays where it was made.
- A new voice category goes at the end of its own hunt's block.
- `!reconcile` reports `voice_category_order` when another hunt's category sits between a hunt and its voice
  category, and with apply moves it back. With only hand-made categories between, it is left alone.
- Not covered: a hunt whose GROUPS were already split by another hunt before this. Nothing moves those back.
