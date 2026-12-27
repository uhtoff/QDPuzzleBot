# Main review, 27 December 2026

The three most recent first-parent promotions on local `main`, from
`4ef2f106` (excluded) through `a11826ef` (included), span 137 commits and 273
files. Local `origin/main` matched. This was a static review of the shipped
snapshots, concentrating on the sheet engine, delayed solves, group ownership,
cleanup, old addresses and the subsequent reconcile and table changes.
Line numbers below refer to the tip of that range. The checkout is on staging.

I would prioritise the first two findings because they can lose solver work.
The scenarios below are code traces and proposed regression checks.

## 1. Critical — A delayed solve can delete both copies of a tab

The worker enables cleanup of a failed copy. After copying a tab to Solved,
the mover requests deletion of the original. If that raises, it deletes the
destination copy too. Consider a delete that Google applied before the response
timed out. A retry can report that the source page is missing. Cleanup now
removes the only surviving copy. The database still points at the source
because the new ID only reaches the caller on a successful return.

Preserve the destination when the outcome is uncertain. Verify that the source
still exists before removing the copy, and record the destination ID durably
before deleting the source so a restart can resume. Exercise a fake delete
that removes the tab and then raises, and a restart before the ID is saved.

- [Delayed worker](../../bot/core/puzzle_service.py#L3987)
- [Retry option](../../bot/cogs/puzzles_gsheet.py#L1234) and [cleanup after delete](../../bot/cogs/puzzles_gsheet.py#L803)
- [Ambiguous retry handling](../../bot/utils/gsheets.py#L199)

## 2. High — Edits made during a move can be deleted

Move a parent with several minis and extra tabs. The engine copies the main
tab first. While the remaining tabs copy, a solver types an answer into the
original main tab. The move subsequently deletes that tab by ID. A puzzle
lock serialises bot commands, but the solver can still edit the spreadsheet.
The destination lacks the answer. If cleanup fails, the worker can delete
edits made during the longer retry window too.

Agree how to handle active editing during moves. Preserve changed originals
for recovery and flag the conflict before cleanup. Exercise an edit between
the first and last copies and another before the cleanup worker retries.

- [Copy loop](../../bot/core/puzzle_service.py#L4223)
- [Original deletion](../../bot/core/puzzle_service.py#L4377) and [worker retry](../../bot/core/puzzle_service.py#L4461)

## 3. High — A failed move record still permits deletion of the originals

After the puzzle rows point at the destination, a failure writing either
the address history or the pending cleanup row is logged. Execution still
clears the source and returns success. With no pending row, a restart cannot
finish cleanup. If the address history failed, the extension also loses its
redirect. An old file containing a Moved note can remain indefinitely.

Persist the address changes, history and cleanup work together, or save a
recoverable move record before changing the addresses. Refuse destructive
cleanup until that record exists. Check failure at each insert and restart
after the first owner is saved in a multi-tab move.

- [Separate owner saves](../../bot/core/puzzle_service.py#L4251)
- [Recording failure and cleanup](../../bot/core/puzzle_service.py#L4296)
- [Success response](../../bot/core/puzzle_service.py#L4329)

## 4. Medium — Two first moves can split a plain group across files

In a files hunt, start two moves into the same plain group before it has a
file. Both calls see an empty file ID and await Drive creation. The first can
register file A and start copying a puzzle into it. The second can then
register B, replacing A on the group. The two destination locks are keyed by
different IDs. Both moves can succeed, leaving a puzzle in A while the group
links to B.

Serialise creation by group ID, reload the group after acquiring the lock,
and verify two concurrent first moves use one file and one notes tab.

- [Plain group branch](../../bot/core/sheet_ops.py#L46) and [destination lock](../../bot/core/sheet_ops.py#L72)
- [Drive creation and assignment](../../bot/core/puzzle_service.py#L4838)
- [Group file update](../../bot/store/mysqldb.py#L709)

## 5. Medium — Reconcile can miss or reverse the correct Solved folder move

Solve the last target sharing a file and let Drive reject the folder move.
The stored folder flag still says live. Reconcile compares Drive with that
flag, sees agreement and reports nothing. If Drive succeeded but saving the
flag failed, applying reconcile can instead move the correctly filed sheet
back to live.

Derive the desired folder from the current targets in both paths. Compare
that result with Drive and repair the recorded flag on apply. Check both
failure sequences with two groups sharing a file.

- [Target calculation and Drive write](../../bot/core/puzzle_service.py#L4998)
- [Reconcile folder choice](../../bot/core/puzzle_service.py#L1312)

## Verification and limits

Reviewed source, migrations, relevant test cases and the recorded
[combined hand run](../hand-tests/2026-12-25-combined-run.md) and
[follow-up checks](../hand-tests/2026-12-26-reconcile-tables-backsolve.md).
The recorded runs cover normal moves, browser following, shared folders,
reconcile and renamed tables. The move script identifies
[interruption during a move](../hand-tests/2026-12-24-move-a-tab.md) as a gap.
The personal solve-line check BS11 was still outstanding in the follow-up notes.

Used git log, diff and show against main. The range's diff check reports one
extra blank line at the end of the groups-mode hand-test document.
No tests or basedpyright were run. I did not access live Google, Discord,
the database or deployment hosts.

## Outcome so far (27 December 2026)

All five were confirmed by reading the code.

- **1, fixed.** The source is read before a copy is removed. Not covered: the bot being stopped in the
  moment between the delete and saving the new address. The work is then safe in the solved spreadsheet,
  but the puzzle's link is dead.
- **4, fixed.** A plain group's file is made under a lock per group, inside `_make_plain_group_file`, so
  every way of making one is covered.
- **5, fixed.** Reconcile decides the folder from the targets, and apply puts the record right.
- **2, fixed (user: keep both versions).** Each tab's contents are hashed before the copy and checked again
  just before the delete, by the move and by the worker's retries. A tab that changed is copied across too, as
  "<tab> (edited during move)". If the check or the copy fails, nothing is deleted and the worker tries again.
  Not covered: typing in the last second or so before the delete, changes to colours, notes or drawings only,
  and clean-ups already waiting when this was deployed (they have no hash).
- **3, fixed (user: refuse the move).** The clean-up row is saved before any address. If it can't be saved, the
  copies are removed and nothing has moved. If the bot stops between the two saves, the worker sees that the
  tabs are still in use and cancels the row; the new copies are then left over, to be removed by hand.
