# Group files: a sheet mode between files and tabs

**Date:** 2026-12-13
**Continued in:** `2026-12-24-sheet-engine-design.md`, which says how these rules are built
(one engine, modes as defaults) and wins where the two disagree. Rules 1 to 9 here stand.
**Status:** Brainstorm in progress, not approved. The rules below are the user's rulings so
far; the scenarios under "Still to work through" haven't been discussed yet.

Say **group**, not "round", throughout. A group is a target puzzle plus whatever is tagged
onto it.

## Why

There are two sheet modes today:

- **Tabs mode:** one spreadsheet for the hunt, a tab per puzzle. It has a tab bar, and
  formulas between puzzles are ordinary references. But it gets slow, it's hard to use on a
  phone, and moving solved tabs to a solved spreadsheet changes their links.
- **Files mode:** a spreadsheet per puzzle. Files are fast and their links never change. But
  there's no tab bar, and formulas between puzzles need `IMPORTRANGE`.

The idea is a middle mode: **one spreadsheet per group**, with each puzzle a tab in its
group's file. That brings back a short tab bar holding just that group's puzzles, and
same-file formulas between a target and its feeders, while keeping each file a bounded
size. It extends something that already works: a minimeta's file already holds its minis as
tabs.

## The mode

A **third sheet mode**, chosen per hunt alongside tabs and files; tabs and files stay. The
intent is for it to become the **default** for new hunts (user, 2026-12-13). Ungrouped puzzles
behave exactly as in files mode (rule 3), so the two modes share most of their code. The
original files-mode design's warning applies: a less-used mode rots, so plan for this one to
become the default.

## How this works in real life

- Puzzles created before anyone knows their group are **moderately common**.
- Structures can be tangled. In **Shell Game** (MIT Mystery Hunt 2025, recreated on the test
  site as the Ditto Hunt), eight Shell Corporations are all targets. They feed each other in
  a web and all feed The Shell Game, which feeds the Shell Run runaround. The team found it
  "a bloody mess". What they would want is **one file for the whole cluster**: The Shell
  Game, the eight Shell Corporations and their ordinary feeders, with Shell Run separate.
- Discord categories don't mark such a cluster: in the Ditto Hunt each Shell Corporation has
  its own category.
- A link changing costs the person who has that tab open, or bookmarked, a dead sheet. So a
  tab should move as rarely as possible, and never without someone choosing it, except once
  (rule 3).

## Rules so far

### 1. Each group's file is chosen when the group is formed, together with its category

A new meta feeds nothing when it's made, and it can't be created inside a group, only
promoted within one (user, 2026-12-13). So "the file of the group it feeds" never applies
at that moment. Instead, forming a group offers **one choice for both sheet and Discord**:

- **join an existing group's file and category** (promote in place), or
- **be its own thing**: a new file and its own category.

The bot's automatic extract to a new category is Discord-only (rule 5), so it doesn't
change the sheet.

- The Shell Corporations are formed after The Shell Game. For each, someone picks "join The
  Shell Game's file and category", and the cluster is one file.
- Puzzle Boat 12's ten metas, and Puzzle Boat 13's thirteen Investigators, each pick "own
  thing": a file each.
- If the Shell Corporations were set up as their own things and later turn out to be one
  cluster, folding them together is the override in rule 5.

A puzzle **promoted** to a meta already has a sheet: a tab in its group's file, or a file of
its own if it had no group (rule 3).
Promoting it as its own thing **offers the extract**: move its tab into the new file too (its
link changes once), or leave it where it is. It's an offer someone accepts, never automatic.

- "Hall of Mirrors" has its tab in Plum's file and is promoted as its own thing. The bot
  offers to move its tab into the new file. If someone accepts, the tab moves and its link
  changes. If not, the tab stays in Plum's file, and the new file starts with its feeders.
- A puzzle with no group already has a file of its own, so promoting it as its own thing
  makes **that file the group's file**. Nothing moves, its link doesn't change, and its
  feeders arrive as tabs (user, 2026-12-13).

(Superseded 2026-12-13: an earlier default of "the file of the group the new target feeds".
The live replay showed it collapses Puzzle Boat 12 into one file, and the user pointed out a
new meta feeds nothing when it's made.)

### 2. A puzzle created in a group goes in that group's file

Its tab is created there and doesn't move on its own.

### 3. A puzzle with no group has a file of its own, and moves once on its first feed

> **Changed 2026-12-25 (user):** where an ungrouped puzzle lives is now a hunt setting,
> and the default is the other way round: its sheet is a tab in the hunt's Reference
> spreadsheet, with the other ungrouped puzzles. "A file of its own" below is the setting
> turned off. The rest of the rule stands: it moves once, on its first move onto a target.

A puzzle with no group is **its own file**, the way every puzzle is in files mode today
(user, 2026-12-13). There is no shared Unassigned file. Its **first feed** (a feeds tag onto a
target puzzle) moves its sheet, automatically and once, into that target's file as a tab.
After that the tab is fixed.

**The sheet follows the Discord channel** (user, 2026-12-13). Tagging already comes in two
kinds: **move** ("Move to meta" / `!move_to_meta`, a feeds tag that also moves the channel
into the meta's category) and **add** (tags it, and the channel stays put). Only a move
moves the sheet. An add leaves it where it is. There is no tagging onto two targets in one
action (each tag names one group), so a first move always has exactly one destination.

- "Hall of Mirrors" is made before anyone knows its meta, and gets a file of its own. On its
  first feed into Plum Meta, its sheet becomes a tab in Plum's file, and its link changes
  this one time.
- Being put into a group doesn't move it. Only a feed does.
- An **informs** tag doesn't move it. A puzzle that only informs stays a file of its own
  until someone moves it on purpose (rule 5), perhaps for the whole hunt.
- Later re-tagging "Hall of Mirrors" into another group moves nothing. It stays in Plum's
  file, and its links (dashboard, Discord pin, Feeds: line) still point at the right tab.

(Superseded 2026-12-13: an earlier shared Unassigned file holding every ungrouped puzzle as a
tab.)

To soften the one link change: leave a stub tab behind for a while saying where the puzzle
went, with a link, and/or have the extension send open tabs on to the new address.

### 4. A target that later feeds another target stays put

- "Plum Meta" is formed at the start and gets a new file. Hours later "Final Metameta"
  appears and Plum Meta is tagged as feeding it. Nothing moves. Final Metameta gets its own
  file, perhaps with only its own tab in it, and that's fine.

A target ends up beside the one it feeds only if that's known when its group is formed
(it was formed joining that file, rule 1).

### 5. Every other move is one someone chooses, and the bot's automatic extract moves no sheets

- **Move sheet into <group>:** a per-puzzle action in the drawer, used for example for a
  puzzle that only informs.
- **Fold into another category… / `!consolidate_to`:** carries sheets along. By default it
  moves only the ungrouped puzzles involved (their own files become tabs). Moving tabs that are already placed is an
  explicit override, with a warning that their links change. It's rarely wanted, but it
  must be possible.
- When a category fills up, the bot **automatically** extracts a promoted meta into a new
  category. That's Discord's 50-channel limit, so the sheets don't follow it. Files follow
  only moves people make on purpose.

### 6. Solving

- A solved puzzle's tab turns green and moves to the end of its file, as a solved mini's
  does today. It doesn't leave the file. Minis are the exception (rule 6a).
- When the group's meta is solved, the **whole file moves to the Solved folder** (user,
  2026-12-13). A move keeps the file's link. The user doubts anyone looks at the folder, so
  this is tidiness, not something solvers depend on.
- A file shared by several groups moves to Solved only once **every** meta in it is solved
  (user, 2026-12-13). The Shell Game's file stays put while any Shell Corporation, or The
  Shell Game itself, is unsolved. Unsolving any of them moves the file back.

### 6a. A puzzle and its subpuzzles (or minis) are tabs in the group's file, kept together

A minimeta doesn't get a file of its own. It and its minis are tabs in its group's file,
kept together as a block (user, 2026-12-13):

- "Plots" is a minimeta in the Plum group with five minis. Plots and its five minis are six
  tabs next to each other in Plum's file.
- Solving a mini turns its tab green but **doesn't move it** to the end, unlike other solved
  tabs (rule 6). Today's files mode does move it; this mode doesn't.
- When Plots is solved, the **whole block** (Plots and all five minis, solved or not) moves to
  the end of the file.
- The same block rule applies to **any puzzle with subpuzzles** (the `subpuzzle` tag, which
  minis are becoming; ruled 2026-12-11). "Hall of Mirrors" in Plum's file with two subpuzzles
  keeps them right after it, and they move to the end with it when it's solved (user,
  2026-12-13).
- A puzzle's **extra sheets** go in the same block, right after it (user, 2026-12-13).

### 7. Tabs added by hand belong to the group

A tab a solver adds to a group file is listed as **the group's tab**, not any one puzzle's.
"We'll never know for sure" whose it is (user, 2026-12-13).

- Someone adds "grid scratch" to Plum's file, which holds Plum Meta and its six feeders. It
  becomes one of the Plum group's tabs, not Plum Meta's extra sheet.
- In a file shared by several groups, the tab belongs to the **file's first group**: the one
  formed as its own thing, which the others joined. That's the main target of the category,
  where people would look for extra stuff (user, 2026-12-13). A tab added to The Shell Game's
  file belongs to The Shell Game.

### 8. Deleting a group sends its puzzles back to being ungrouped

Deleting a group keeps its puzzles, as it does today: their channels move to the hunt's
general category. In this mode **each puzzle's tab also leaves the group's file and becomes a
file of its own again** (rule 3), so their links change (user, 2026-12-13).

- Plum is deleted, and Plum Meta goes with it. Its six feeders each become a file of their
  own, and their channels move to general.
- Deleting a shared file's **first group** leaves the other groups' tabs in the file, and the
  next group to have joined becomes its first group. The Shell Game's group is deleted: its
  own feeders become files of their own, the Shell Corporations stay, and SC1 becomes the
  file's first group. The user expects this very rarely, so it needs to work, not to be
  polished (user, 2026-12-13).

### 9. Removing a puzzle's last feed tag sends it back to ungrouped

Removing a puzzle's **last feed tag** sends its channel back to the hunt's general category
and its sheet back to a file of its own (user, 2026-12-13). That's how a mistaken move is
undone: "Hall of Mirrors" is moved into the wrong meta, which moves its channel and its
sheet, and removing the tag a minute later sends both back.

**This changes Discord behaviour in every sheet mode, not only this one.** Today removing a
tag (or "unassign from all metas") leaves the channel in the meta's category. Only deleting
the group moves channels back to general. It ships on its own, ahead of the new mode: the
Discord half is being built for staging separately (2026-12-13), and the sheet half comes
with the mode.

## Rejected

- **A file every N puzzles.** It bounds the size and nothing ever needs to move, but the
  files mean nothing to solvers, and a target and its feeders end up in different files.
- **Working out clusters from the tags.** With the first-feed rule applied to targets, the
  first tag someone happens to add decides a Shell Corporation's file, so they scatter at
  random. Following feeds all the way chains everything into one file, which is tabs mode
  again. Clusters come from the choice made when a group is formed (rule 1).
- **Files following Discord categories exactly.** The bot's automatic extract would move
  tabs and change links nobody chose to change (rule 5).

## Known costs

- **Sparkline:** Drive reports edits per file, not per tab, so the dashboard's sheet-edit
  activity becomes per group, not per puzzle.
- **Size:** the largest group files in the live replay would be 43 and 57 tabs. 40–60 tabs is
  acceptable, and the bot does nothing special about large files (user, 2026-12-13).
- **Formulas:** a target whose feeders are in another file (rule 4) still needs
  `IMPORTRANGE` to reach them, though the roll-up table collects their answers either way.

## Replay against live hunts (2026-12-13)

A rough replay of the live database (68 hunts over 15 puzzles) under rules 1–3. It is rough
for three reasons: tags have no timestamps, so "the first feed" is approximated by when the
fed group appeared; most groups have no recorded start time, so their target puzzle's
creation time stands in; and older hunts predate the current group/tag model.

- **Shell Game works in the real hunt.** In MITMH 2025, "paper trail" (The Shell Game's
  group) existed five days before the eight Shell Corporations, which were all formed within
  72 seconds. By rule 1's default all eight land in its file: the cluster builds itself.
- **Puzzle Boat 12 collapses.** The metameta "Intruder Alerts" was formed first. Then ten
  metas of about ten feeders each were formed feeding it, so by the same default **133 of 135
  puzzles end up in one file**, which is tabs mode again. The mechanism that makes Shell
  Game work is the one that breaks this.
- **Discord doesn't help choose.** In every large hunt checked (MITMH 2025 and 2026, Puzzle
  Boat 12, both Brown hunts), every group had its own category. Teams never kept a meta in
  another's category, so "files follow categories" would give one file per group, and Shell
  Game would not cluster.
- **Moving on the first feed is common, not occasional.** In many hunts most puzzles existed
  before their target: ECPH 3 (32 of 41), VT 2026 Tryhard (19 of 24), Princeton 2026 (13 of
  18), Puzzle Boat 13 (101 of 165), GPH Cappuccino (37 of 49). Each of those would change
  link once. Teams on the same hunt differ a lot: GPH Espresso has none, Cappuccino 37.
- **Size:** most hunts' biggest file is 8–20 tabs. The outliers are MITMH 2025 (43:
  "stakeout", with 42 feeders on its own), MITMH 2026 (57) and Puzzle Boat 12 (133).

## Still to work through

1. **Everything around the sheets** (mostly for the agent to propose): the extension's tab
   matching, Reconcile, Drive sharing, multi-team hunts (each team's hunt is separate, so
   the rules apply per team), and where Reference and Evidence live (presumably a Reference
   file, as in files mode).

   **Extension tab matching (noted 2026-12-17).** Folding and Close solved choose their rule
   by the hunt's mode *name*. Files mode (`sheet_mode === "files"`) matches on the
   spreadsheet id alone. Tabs mode (`sheet_mode === "tabs"`, added 2026-12-14) matches on
   the spreadsheet id and gid (`registry.findFilesTab` / `findTabsTab` in
   `extension/src/lib/registry.js`, the `tabsMode` / `tabsSheet` checks in
   `extension/src/background.js`). A new mode value gets neither rule, so a group hunt would
   get no folding and no Close solved: safe, but no help. Neither rule fits the whole mode,
   because one group hunt holds both kinds of file. A group's file holds several puzzles and
   needs the gid rule; an ungrouped puzzle's own file needs the id-only rule. Proposed fix:
   decide per puzzle, not per mode. The server's by-sheet lookup would say whether the
   puzzle shares its spreadsheet with other puzzles (a flag), and the extension would pick
   the gid rule when it does. Version-gate the flag for older extension copies, which would
   keep reading `sheet_mode`. A puzzle whose sheet moves into a group's file on its first
   feed changes kind while a tab is open on it, so an open tab's cached entry must be
   refreshed when it moves.

Settled and so dropped from this list: converting a puzzle into a target (promoting, rule 1),
solving (rule 6), gaining a subpuzzle tag later (it can't happen: a subpuzzle is created
with its tag, which can't be added, removed or changed; subpuzzle design 2026-12-11), deleting a single puzzle (its tab goes, nothing else moves), size, the mode
choice.
