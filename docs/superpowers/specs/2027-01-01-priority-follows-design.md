# Priority follows what a puzzle feeds

Status: the rules were settled with the user on 2026-12-31 and 2027-01-01 (`docs/PLANS.md`, rules 1 to 7). The user asked
for the rest of the plan to be built without check-ins; what was decided here rather than by the user is under "Calls
made here". Wanted live before MIT 2027, an agreed exception to the feature freeze.

## How this works in real life

- **Priority means how much we need the answer**, not how hard or how appealing the puzzle is. (user)
- So it comes from what the answer is for: a puzzle feeding a metapuzzle we badly want is wanted as badly. (user)
- Anyone on the team sets a priority, from the dashboard or with `!priority`. Most puzzles are never set by hand.
- Dozens of puzzles feed one meta, and metas feed metametas. Nobody will set each feeder when the meta changes.
- A hunt has one team on it, reading the board all the time. A wrong priority costs someone an hour on a puzzle nobody
  needs; nothing is lost.
- A plain group (no metapuzzle) is a shelf: being on it does not make a puzzle needed. (user)

## Rules, with examples

Plum Meta is fed by Fig and Date. Olive is a plain group. "Untouched" means nobody has set that puzzle.

1. **A puzzle has at least the priority of every open metapuzzle it feeds**, up the whole chain.
   - Plum Meta goes High: Fig and Date go High. Date was Low by hand: it goes High too.
   - Fig can be raised to Very High. It cannot be set to Medium: "Plum Meta is High".
   - Plum feeds a metameta that goes Very High: Plum Meta, Fig and Date all do.
2. **Nobody has set it: it follows, down as well as up.** Plum Meta goes Low: untouched Fig goes Low, and Date, set to
   Medium by hand, stays Medium.
3. **Feeding only solved metapuzzles makes it Low**, whatever was set before. Reopening the meta brings the old priority
   back. Raised by hand *after* the meta was solved, it stays raised. This needs every answer it is expected to give to
   have a metapuzzle, as today.
4. **A solved or backsolved puzzle's priority is "Solved"**, the lowest. It is never picked by hand. Unsolving brings
   the old one back.
5. **A group with a target shows its target's priority**, and changing either changes both. **A plain group has its
   own**, Medium to start, and its untouched puzzles follow it.
6. **A plain group beside a metapuzzle counts only when somebody raised it above Medium.**
   - Bad Leads is in Olive and feeds only solved Plum Meta: Low. Olive is raised to High: Bad Leads is High.
   - Bad Leads is in Olive, untouched, and feeds Plum Meta at Low: Low.
7. **A puzzle that informs a capstone follows it only if that is the only group it is tagged to.**
8. **By group:** unsolved groups by priority, then kind (runaround, metameta, meta, capstone, plain), then oldest first;
   then Unassigned and Feeds Nothing; then solved groups. Arrange keeps Unassigned far left.

A child puzzle follows its parent as a feeder follows a metapuzzle.

## Approach

**Only what a person chose is stored; what is shown is worked out.** One pure function,
`bot/core/priority.py`, takes a hunt's puzzles and groups and gives every shown priority. The board and Discord both use it.

- Chosen because every rule above then holds after any change (a tag, a solve, a reopened meta, a deleted group) with no
  code at those places. Today's lowering writes to the row at four places, and cannot be undone.
- Not chosen: keep writing the result to each row. Each change would have to find and rewrite every follower under its own
  lock, and remember what was there before.

**Stored (migration 098):**

| Column | Meaning |
|---|---|
| `puzzles.priority` | What a person set; NULL when nobody has. Existing `medium` rows become NULL: until now it was what every new puzzle was given. |
| `puzzles.priority_kept` | Set while everything the puzzle feeds was solved, so rule 3 leaves it alone. Cleared when it is tagged to another metapuzzle, as today. |
| `tag_group.priority` | A plain group's own; NULL when nobody has set it. |

All three are written only by their own setters, never by a whole-row save.

**Pinned messages.** A puzzle's pin shows its priority, and one change can alter dozens. After any board change the bot
works the hunt's priorities out again a few seconds later, and refreshes the pins of the puzzles whose priority differs.

## On screen

- The priority picker greys what is too low and says why ("Plum Meta is High"). When a puzzle has been set by hand it
  also offers to go back to following. A solved puzzle's priority is plain text.
- A group's heading on **By group** shows its priority, with the same picker. Medium is quiet, as on a puzzle.
- "Solved" sorts last and can be filtered for.
- Discord: `!priority low|medium|high|very high|follow`, in a puzzle's channel, or in a group's general chat for the group.

## Calls made here, for the user to check

- A puzzle may be set **below** a plain group's priority, unless that group was raised above Medium.
- A plain group never counts as solved, as today.
- Informing a *solved* capstone does not make a puzzle Low, as today (rule 3 is about feeding).
- "Medium" set by hand before this goes live counts as untouched: it cannot be told apart.
- A plain group's priority carries over when it is given a target.
- Arrange's columns follow the same new order, after Unassigned and Feeds Nothing.

## Testing

The pure function against every example above, and against the cases of `tests/test_solved_meta_low_priority.py`, moved
one for one. The same hunt through the board's builder and Discord's, on the real test database, gives the same answers.
Dashboard: unit tests, and the picker in a real browser. Discord and a real board by hand.
