# Hand test: feeders of a solved meta go to low priority

> **Run `2026-12-27-combined-run.md` instead:** it holds every check still open here.

Rule: an unsolved puzzle goes to Low when every answer it is expected to give feeds
another puzzle and all the puzzles it feeds are solved. Checked when a meta is solved and
when a puzzle is added to a solved meta. The automated tests mock Discord and the
database; this script has not been run.

**Setup**, in a scratch hunt on the test site, dashboard open on All puzzles:

1. Make two metapuzzle groups, Plum and Olive.
2. In Plum make One, Two and Three. Set all three to High.
3. Tag Two into Olive as well (`!feeds` with Olive's code, in Two's channel).
4. In Three's channel: `!answers 3`.

**Checks, in order**

1. Solve Plum's meta. Within a few seconds, without a reload, One shows Low; Two and Three
   still show High. One's pinned message in Discord says Low.
2. Solve Olive's meta. Two goes to Low.
3. Set One back to High, then change Plum's answer. One stays High.
4. Make a new puzzle, Four, in Plum. It starts at Low.
5. Make Five with no group, set it to High, and drag it into Plum. It goes to Low.
