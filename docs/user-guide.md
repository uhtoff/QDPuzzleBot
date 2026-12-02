# Puzzbot User Guide

Puzzbot is Quarantine Decrypter's puzzle-hunt organisational aide. It keeps three
things in sync for you during a hunt:

- **The web dashboard** — a live website showing the whole hunt: every puzzle's status and
  answer, with buttons for nearly everything you need to do.
- **Google Sheets** — a sheet for every puzzle, created automatically (a tab in the hunt's
  spreadsheet, or its own spreadsheet), plus roll-up tables that gather feeder answers
  under their meta.
- **Discord** — a category and channel for every group and puzzle, so discussion stays
  organised and findable.

You can do almost everything from the dashboard in your browser, or with `!` chat commands
in Discord (most also work as `/` slash commands). Both do the same thing underneath, so
use whichever is closer to hand; this guide shows the dashboard way first.

> **Getting help:** this guide is a click away on the dashboard (**User guide**, at the top
> of every page). In Discord, `!help` lists every command, and `!help solve` (or any
> command name) shows its usage and examples.

---

## 1. The web dashboard

The dashboard shows the whole hunt at a glance and can do nearly everything the chat
commands can — create puzzles and groups, solve, retag, take notes, log clues — with the
same effects in Discord and Sheets (channels get created, pins get updated, the works).

### Logging in

Open the dashboard site and click **Log in with Discord**. It uses your Discord account
to check you're on the team; there's no separate password.

![Login page](img/userguide/01-login.png)

### Linking your Google account (optional)

If your server has Google linking enabled, click your avatar in the top-right menu and choose
**Link Google account**. Linking is completely optional — a Google account is never required to
view or edit puzzle sheets. When linked, Puzzbot silently shares your active hunts' Google Drive
folders or spreadsheets with your Google email (without sending Drive notification emails) so
other solvers see your name on Google Sheets cursors instead of "Anonymous Animal". You can
switch accounts or unlink at any time from the same menu.

The first time you link, Google emails you "You shared some Google Account data with" this
site. That is Google's standard notice for signing in with Google, and Puzzbot only receives
your email address. Drive's activity panel may also show "Due to a change in a parent folder,
an item was shared" when a hunt is shared with you. Neither needs any action.

### Your hunts

The front page lists active hunts by server. Old hunts move to an archived list when
they're wrapped up. Click a hunt to open its board. Admins also get a **New hunt**
button here — no more copy-pasting the `!hunt` incantation.

![Hunt list](img/userguide/02-hunt-list.png)

### The hunt board — "By group"

The bar at the top switches between the board's views (By group, All puzzles, Evidence,
and for organisers Arrange and Manage); on a phone it's a dropdown instead. The default
view groups puzzles under their meta, mirroring the Discord categories. For
each group you can see the code, feeders solved, and each puzzle's status, answer and
recent activity (with the activity bar chart described under
["All puzzles"](#all-puzzles--search-and-filter), on wider screens). Solved rows go
green and sink; solved groups collapse. For a hunt where each puzzle has its own
spreadsheet, the hunt info panel links to the hunt's **Drive folder**, which holds
them all.

The icons on each row open the puzzle's **sheet**, its **chat** (a Discord-style
window — see [Reading a puzzle's chat](#reading-a-puzzles-chat)), and the **puzzle page**
on the hunt site. The buttons on the right mark a puzzle solved or unsolved and open its
notes.

![Board by group](img/userguide/03-board-by-group.png)

### "All puzzles" — search and filter

One flat table of every puzzle with search, and filters by status, priority and type
(plus a "hide solved" toggle). This is the quickest way to find "that puzzle with FUR
COAT in the answer" or everything currently *Stuck* or *Needs Extraction*. Search looks
at the name, the answer and the group names, and compares letters and digits only:
punctuation, spaces, capitals and accents are ignored, so `worlds best` finds
"World’s Best Crossword" and `cafe` finds "Café". The same search and filters appear on **By group**,
and stay set when you switch between the two views. There a puzzle matches on its own
name or answer, and a group whose name matches shows all of its puzzles.
The status, priority, type and hide-solved settings are remembered for each hunt in your
browser, so they survive a reload; the search box starts empty each time. **Reset filters**
clears them all.

The **Activity** column shows each unsolved puzzle's whole life since it was added as a
small bar chart, beside the time since anyone last chatted or edited its sheet. Bar
height is how busy the puzzle's Discord channel was; an **orange** bar means someone
(not the bot) edited the puzzle's spreadsheet then. So you can tell a puzzle nobody
has started (flat) from one people gave up on (busy, then flat) or are stuck on (a
steady trickle) without anyone having to mark it. Sheet edits only show for hunts
whose puzzles each have their own spreadsheet (files mode); history starts from when
this feature was installed.

![All puzzles](img/userguide/04-all-puzzles.png)

### Reading a puzzle's chat

Every puzzle row has a **Discord icon** — click it to open the puzzle's **chat viewer**,
a read-only window showing that channel's discussion right inside the dashboard, rendered
Discord-style (avatars, replies, images, embeds and `:shortcode:` emoji). For a live hunt
it shows the recent history and keeps updating as people talk, with an **Open in Discord**
button to jump to the real channel. For an **archived** hunt — whose Discord channels have
been condensed into threads or deleted — it shows the **captured transcript**, so the
discussion stays readable on the dashboard long after the hunt is over.

You still talk in Discord; the dashboard only mirrors it. Capturing messages is an opt-in
feature an admin turns on when deploying; until it is enabled the viewer has no history to
show, but the **Open in Discord** button always works.

### Creating from the web

**New puzzle** and **New Group** buttons live top-right of every hunt board. Pick the
meta it belongs to (or *Unassigned*) and the bot creates the Discord channel and sheet
exactly as `!p` would. The dialog closes at once, so you can carry on (or start another)
while a notice in the corner follows each one: "Making puzzle…", then "Created puzzle…" or
the reason it failed.

![New puzzle modal](img/userguide/09-new-puzzle-modal.png)

Minimetas show up with their mini-count; click a minimeta's row to manage its minis (see
[Minimetas](#5-minimetas)):

![Minimeta board](img/userguide/10-minimeta-board.png)

---

## 2. The basics — a puzzle's life

Everything here can be done on the dashboard or in Discord; each step shows the dashboard
way first, then the Discord command. Section 1 tours the dashboard in detail.

### Where things live

- **The dashboard** shows the whole hunt at a glance: every puzzle, its group, status and
  answer, with buttons to create, edit and solve puzzles.
- **Google Sheets:** every puzzle gets a sheet: its own tab in the hunt's spreadsheet, or
  in [files mode](#files-mode-one-spreadsheet-per-puzzle) its own spreadsheet.
- **Discord:** each hunt is a set of categories, one per group, plus a
  `solved` area. Every puzzle gets **its own text channel**, whose pinned info message
  links to the puzzle page and its sheet, shows its status and lists the commands you are
  most likely to need there. The pin's title opens the puzzle on the dashboard (`!info`
  refreshes a stale pin). The hunt channel, each group's chat and each meta have a pin of
  the same shape, coloured by kind as on the dashboard.

### Creating a puzzle

**On the dashboard:** click **New puzzle** at the top right of the hunt board, name it, and
pick the group or meta it belongs to (or *Unassigned*).

**In Discord:** in the hunt's main channel or a group's channel:

```
!p Puzzle Name
```

Either way the bot creates the channel and the sheet and posts a welcome message with all
the links. A puzzle created in a group's channel lands in that group.

Every puzzle gets a channel of its own. If its channel name is already taken in that
category (a puzzle called "General" next to the hunt's `#general`, or "Foo Bar" next to an
existing "Foo-Bar"), the bot asks first: **Accept** names the new channel `#general-1`
(the next free number), **Cancel** creates nothing. The puzzle's own name is unchanged,
and the `-1` stays on the channel through later tidying. Renaming works the same way.

### Telling the bot where the puzzle is

The bot guesses the puzzle's page from the hunt URL and the puzzle name. If the guess is
wrong:

**On the dashboard:** open the puzzle's drawer (its notes icon), click the link next to
**Link** (or *set link*), paste the right address and save.

**In Discord:** from the puzzle's channel:

```
!link https://hunt.example/puzzles/actual-page
```

### Solving

**On the dashboard,** click the green **✓** (*Mark solved*) on the puzzle's row, or
**Mark solved** in its drawer, to open the solve window. **In Discord,** use the commands
from the puzzle's own channel.

The solve window shows each recorded answer as a chip, one **Answer** box with **Solve**,
**Partial** and **Add answer** buttons (hover one to see what it does), and, under
**Advanced**, an **Expected answers** box with a **guess** toggle (not shown for a mini,
which always has one answer).

When you record an answer the window closes at once and the board shows it straight away,
while a notice in the corner follows it: "Solving…", then "Marked … solved". If the answer
is refused, the window reopens with what you typed still in the box.

| You want to… | On the dashboard (solve window) | In Discord |
|---|---|---|
| Record the answer | type it under **Answer**, then **Solve** | `!s ANSWER` (alias of `!solve`) |
| Record one answer of several | type it under **Answer**, then **Partial** | `!partial ANSWER` |
| Say how many answers there are | **Advanced** → **Expected answers**, tick **guess** if unsure, **Save** | `!answers 3` (or `!answers 3?` for a guess) |
| Add another valid answer | type it under **Answer**, then **Add answer** | `!add_answer ANSWER` |
| Fix one recorded answer | the pencil on its chip | `!change_solution FIXED` on a puzzle with one answer; with several, `!remove_answer` the wrong one and `!add_answer` the right one |
| Take back one answer | the ✕ on its chip (if that reopens a solved puzzle, confirm with **Take back and reopen**) | `!remove_answer ANSWER` or `!remove_answer 2` (asks the same) |
| Mark solved when there's no text answer | **Advanced** → **Mark complete (no answer)** | `!mark_as_complete` |
| Undo a solve | on a solved puzzle, **Mark unsolved** | `!unsolve` |

Each entry is one answer, and a `/` you type is part of it: `!solve AC/DC` records the one
answer `AC/DC` (likewise `1/2` or `N/A`, and the same in the solve window). For several
answers, enter each separately: `!partial AC`, then `!solve DC`. The sheet and the
dashboard show them joined with `/` (`AC/DC`); when one of a puzzle's answers itself holds a
`/`, they are joined with ` / ` instead, so `FIG/APPLE` and `PEAR` read `FIG/APPLE / PEAR`.

Once the puzzle's answers reach the expected count it is solved; it starts at one, so an
ordinary puzzle works exactly as before. If you **Solve** a puzzle that would still be short
of a declared count, you're told "this puzzle is expecting N answers and this would only be
the k-th" and
asked to choose: solve it anyway (the count drops to the answers in), just add the answer,
or cancel. Discord's `!solve` asks the same.

When a puzzle is solved (either way), the bot records the answer, updates the sheet,
celebrates in channel, and moves the channel to the solved section (and, if the hunt uses a separate solved-puzzles
spreadsheet, moves the tab there). Solved feeder answers appear automatically on their
meta's roll-up.

Once a puzzle is complete (all its expected answers in) and every answer is placed on a
meta or marked as feeding nothing, the bot drops its tag to any meta that holds none of
its answers, so the puzzle stops showing under that meta. If its channel was in that
meta's category, it moves to the first meta it still feeds (or the hunt's general area),
unless another meta it feeds shares that category. While a puzzle is unfinished, or one
of its answers isn't placed yet, its tags stay, since an answer may still go there.

The bot also posts one line in the channel of every meta the answer is **placed on** (a
mini's minimeta included), e.g. `✅ #feeder solved: APPLE`, so meta solvers see answers arrive
without watching the sheet. A puzzle that feeds one meta has its answers placed there
automatically; for a puzzle that feeds several, see
[Which answer feeds which meta](#which-answer-feeds-which-meta). A meta may use only one of a puzzle's answers, so every answer
change is posted the same way, solved or not: partial answers, added and corrected answers,
answers taken back, reopenings and unsolves, from Discord or the dashboard alike.
Informs-only tags stay quiet, and nobody is pinged.

---

## 3. Keeping the team informed

Whichever way you set them, these show up on the dashboard, the puzzle's pinned info and
the sheet.

**On the dashboard:** open the puzzle's drawer (its notes icon) and set **Status**,
**Priority** and **Type** there; in the **All puzzles** view you can also change them
straight from the table. Notes are at the bottom of the drawer: type in *Add a note…* and
click **Add note**. Notes take Discord's formatting — `**bold**`, `*italic*`, `__underline__`,
`~~strike~~`, `` `code` ``, code blocks, `>` quotes, `-` lists, `#` headings and links
(`[text](https://…)` or a plain address) — and look the same on the dashboard as in Discord.
Canvas region notes and clue notes take it too. Clues go in the **Evidence** view. The board itself is the list of
puzzles, with their status and answers.

**In Discord,** from the puzzle's channel:

- `!status VALUE` — one of *Unstarted, In Progress, Stuck, Needs Extraction, Needs
  Submission, Solved, Backsolved*. The case you type does not matter.
  (*Unsolved* and *Partially Solved* also appear on puzzles, but they are set by
  solving, unsolving and partial answers rather than by `!status`.)
- `!priority VALUE` — *low, medium, high, very high*.
- `!type VALUE` — freeform label like `crossword` or `image quiz` (the slash version
  autocompletes types already used this hunt).
- `!note some text` — add a note; `!notes` lists them; `!erase_note 2` removes one.
- `!clue some fact` — log a clue/observation to the hunt's shared **Evidence** sheet
  tab; attach an image to log a picture instead of or alongside the text
  (`!clues "multi word one" second third` logs several text clues at once, still
  from a puzzle channel). Unlike the rest of this list, `!clue` also works outside a
  puzzle channel — use that for a hunt-wide fact that doesn't belong to any one
  puzzle's notes; it's logged with no source puzzle.
- `!list_puzzles` — list the puzzles in the current group with status and answers.

---

## 4. Groups, Metas, Capstones and Runarounds

### Creating them

**On the dashboard:** click **New Group** at the top right of the hunt board, name it and
pick its **Type**: metapuzzle (the default), plain group, capstone, runaround, or
**Metapuzzle (meta named "X - meta")**, whose meta puzzle is named `Name - meta`, as `!r`
makes.

**In Discord,** in the hunt's main channel:

| Command | Creates |
|---|---|
| `!mp Meta Name` | A **metapuzzle** |
| `!new_group Name` (or `!group Name`, `!g Name`) | A plain **group** — a category with no meta puzzle |
| `!cs Name` | A **capstone** (fed by *information* rather than answers) |
| `!ra Name` | A **runaround** (an end-of-hunt group) |
| `!r Name` | A **group with a meta** — new category plus a meta puzzle named `Name - meta` |

Every group gets a **6-character group code** (shown on the board and on its pinned info,
e.g. `SULXHX`). Commands that point at a group take this code — or just the group's name
(or a unique part of it); the bot will list candidates if it's ambiguous. Slash commands
autocomplete the codes for you.

### Tagging puzzles into groups

**On the dashboard** (organisers), in the **Arrange** view: drag a puzzle's card onto a
group to make it feed that group's meta (its Discord channel moves too), onto
**Unassigned Feeders** to untag it, or onto **Feeds Nothing** to say it feeds no meta at
all. A card's `⋮` menu has **Add to group…** (feed an
*additional* meta), **Move to group…** and **Remove from** its current group.

![Arrange](img/userguide/07-arrange.png)

**In Discord,** run these in the **puzzle's** channel, naming the target group:

- `!feeds CODE` — this puzzle **feeds** the group's meta: its *answer* contributes.
  `!feeds_only CODE` additionally clears any other feeds-tags and moves the channel into
  that group's category. (Aliases: `!add_to_meta`, `!move_to_meta`.)
- `!informs CODE` — this puzzle **informs** the target: it contributes *information*
  rather than its answer (this is what makes a target a capstone). Can be used before
  the puzzle is even solved.
- `!groups_with CODE` — group the puzzle for tidiness without contributing to any meta.
- `!remove_from CODE` — take the puzzle out of a group.

`!informs` and `!groups_with` are Discord-only; on the dashboard, converting a meta to a
capstone turns its feeders' tags into *informs* for you.

A puzzle can feed more than one meta — tag it once per meta. The meta's roll-up sheet
gathers whatever feeds it: answers from `feeds` tags, facts from `informs` tags.

> **Tagged to several metas before it was solved?** Its answer then waits as unassigned
> when it comes in, and reaches no roll-up until you say where it goes. This is deliberate:
> the bot can't know which meta an answer is for. Place it in the
> [Matching panel](#the-matching-panel) (tap the answer, then the meta), or run
> `!feeds CODE` in the puzzle's channel once for each meta that uses it.

**Working notes on a roll-up:** add your own columns *inside* the roll-up table, to the
right of **Content** (right-click the Content column → *Insert 1 column right*), rather
than typing in loose cells beside it. A column inside the table belongs to its row, so
your note stays with that puzzle as the bot updates the table. When a puzzle leaves the
table, its row (your columns included) is removed and the rows below move up. Don't put columns between Source, Type and Content: the bot rewrites those
columns, and anything inserted among them will be overwritten.

**Don't rename a roll-up table.** Google Sheets shows a small toolbar at a table's top-left
corner, with a menu that can rename the table. The bot finds its table by that name
(`Contributions …` on a meta), so a renamed table stops updating — and the next refresh
can add a second table and push the sheet's columns across. Sorting, filtering and
resizing columns from that menu are fine; it's only the name that must stay.

### Which answer feeds which meta

Each of a puzzle's answers is **placed** on the metas it feeds, so a puzzle with two answers
can send one to each of two metas. A meta's roll-up has one row for each answer placed on it.
Most of the time you never think about it:

- A puzzle that feeds **one** meta: every answer is placed there as it comes in.
- Tagging a puzzle that already has answers (`!feeds CODE`, or dragging its card in
  **Arrange**) places **all** its answers on that meta.
- A puzzle that feeds **several** metas (or none): a new answer is left unassigned until
  someone places it. This goes for a puzzle with a single answer too.

The [Matching panel](#the-matching-panel) is the quickest way to place answers. The
**Arrange** board and Discord do the same job.

**On the Arrange board** (organisers): a card with two or more answers (or expecting two or
more) shows a green chip for each answer that belongs in that column, so a puzzle feeding
two metas shows each answer under its own meta. A chip that also feeds another meta says
*also* and its name. Answers not yet placed are under **Unassigned Feeders**, and answers
marked as feeding nothing are under **Feeds Nothing**.

- Click a chip for **Move to…**, **Also feeds…**, **Remove from** each meta it is on, and
  **Feeds nothing** / **Feeds something**.
- Drag a chip onto a group to make that answer feed only that group's meta, or onto
  **Unassigned Feeders** to unplace it.
- Dragging the card still moves the whole puzzle, and a card with one answer has no chips for
  that reason. Drag a card onto **Feeds Nothing** (or use **Feeds nothing** in its `⋮` menu)
  to mark the whole puzzle; drag it back to **Unassigned Feeders** to undo that.

On the **By group** board, a puzzle listed under a meta shows the answers placed elsewhere
greyed out.

**In Discord,** add the answer after the group's code, in the puzzle's channel. Give the
answer's text, or its number as `!remove_answer` takes it:

| You want to… | In Discord |
|---|---|
| Place one answer on a meta, as well as wherever it already is | `!feeds CODE ANSWER` (tags the puzzle to the meta if it wasn't) |
| Make one answer feed this meta only | `!feeds_only CODE ANSWER` (the channel doesn't move and no tags are removed) |
| Take one answer off a meta | `!remove_from CODE ANSWER` (the puzzle stays tagged) |
| Say an answer feeds no meta at all | `!feeds_nothing ANSWER` |
| Say the whole puzzle feeds no meta | `!feeds_nothing` (alias `!no_meta`) |
| Undo either of those | `!feeds_something ANSWER` or `!feeds_something` |

Without an answer, `!feeds`, `!feeds_only` and `!remove_from` act on the whole puzzle as
before, and on all of its answers, overriding any one-by-one placements on that meta.

**Feeds nothing** is for answers that no meta uses. The answer (or the puzzle) stops
counting as unassigned but is not deleted. On a whole puzzle it also drops the puzzle's
feeds tags, moves its channel to the hunt's general area, and covers answers that arrive
later. `!feeds_something` makes it unassigned again without placing it anywhere; placing it
on a meta undoes it too. A meta can't be marked this way.

When an answer is placed on a meta by hand, the meta's channel gets a line saying so
(`📌 #feeder's answer APPLE now feeds this meta.`).

### The Meta Matching tab

Each hunt has a **Meta Matching** tab, pinned far left, for deciding which feeder goes to
which meta. It holds two tables: **Metas** on top (one row per meta, with how many answers
it has, needs and is still missing) and **Feeders** below it (one row per answer, or one row
for a puzzle with no answer yet). A feeder's **Assigned to** cell names the meta or metas
it feeds; rows that are already assigned are greyed rather than removed.

Row 1 shows the counts, and a warning if a filter is hiding rows (so you know the counts
are not the whole picture). To see only the feeders still to place, filter the Feeders
table's **Assigned to** column by condition **Is empty**.

Add your own notes in the **Notes** column of either table. A note stays with its row for
the life of the row; assigning the feeder never removes it. You can add more columns of your
own **after Notes** (they stay part of the table, and a row's cells go with it if the row is
removed). Don't insert a column between the bot's columns: the bot (and the row 1 counts)
use its columns by position, so it would write into yours. If row 1 ever shows an error,
`!rebuild_matching` rewrites it.

If someone renames one of the two tables, the next refresh renames it back. If one is
deleted, `!rebuild_matching` (or **Reconcile** on the dashboard) renames the damaged tab
**Meta Matching (old)** (or **(old 2)**, and so on, if that name is taken), builds a fresh
Meta Matching tab, and copies the Notes from both tables across into empty Notes cells. It
says when it has done this. The old tab stays for you to check and delete; don't delete the
Meta Matching tab yourself to rebuild it, since that loses its notes.

On a hunt that already had the old **Unassigned Feeders** tab, the first refresh renames it
**Unassigned Feeders (old)** (nothing writes to it any more) and copies each of its Notes
across once, to that puzzle's first row on the new tab.

### The Matching panel

The **Matching panel** is the dashboard's way of deciding which answer feeds which meta
without typing commands. Organisers open it from the **Matching** button above the **Arrange**
board; it slides out beside the board and remembers whether you left it open. Everyone else
sees it as the hunt's **Matching** view. On a phone it is a **Matching | Board** switch
at the top instead of a side panel.

The panel lists one row per answer (and one for each unsolved puzzle with no answer yet), and
one tile per meta with its **Expected**, **assigned** and **needed** counts.

- **Two taps.** Tap a row, then tap the meta it belongs to. The tag is applied at once, and a
  small **Undo** appears for a few seconds.
- **Fill mode.** Tap a meta first, then tap rows one after another to put each of them there.
  Press Escape to leave fill mode.
- **Expected counts.** Each meta has an expected number of feeding answers. Type it in the meta's
  **Expect** cell (a trailing `?` marks it as a guess), or use `!feeders N`,
  `!feeders N?` for a guess, or `!feeders clear` to forget it.
- **The over-fill question.** If a meta's count is definite and a placement would take it over,
  you are asked "Place anyway?" first. Guesses and unknown counts never ask, and "Place anyway"
  leaves the expected count alone. Dropping a card or an answer chip on a meta's column on the
  **Arrange** board asks the same question.
- **Moving a solved puzzle.** Moving an answer of a finished puzzle to another meta can move the
  puzzle's Discord channel too. Undo puts the answer back but leaves the channel where it now is.

The same numbers appear on the hunt's [Meta Matching tab](#the-meta-matching-tab) in the
spreadsheet, which is the place to leave your own notes.

### Changing your mind about what a puzzle is

Target channels carry a leading emoji so you can spot them in the channel list: 🧩 a
metapuzzle, 🧩🧩 a meta whose feeders are themselves metas, 👑 a capstone, 🏃 a runaround.
Plain feeders have none. New and converted targets get their glyph automatically; for a
hunt created before this feature, an organiser can run `!backfill_glyphs` once to add them.

**On the dashboard** (organisers), in the **Arrange** view: a puzzle card's `⋮` menu has
**Convert to meta**, **Convert to capstone**, **Convert to runaround**, **Make
minimeta** and, in a group's column, **Make this the meta** (see below); a group's `⋮` menu has **Change type**, **Convert to feeder (keep puzzle)…**,
**Extract to own category…** or **Fold into another category…** (see below) and
**Delete group…**.

**In Discord,** from the puzzle's channel (organisers/mods): `!convert_to_meta`, `!convert_to_capstone`,
`!convert_to_runaround`, `!convert_to_group`, `!convert_to_metapuzzle`,
`!convert_to_puzzle` — promote a feeder to a meta, turn a meta back into a plain
puzzle, and so on. Feeders and their tags survive the conversion. `!convert_to_group` deletes
the meta only when it is the one the bot made with the group (named like the group, or
`Name - meta` as `!r` names it, in the group's own category, with no separate chat channel), and asks you to confirm before it deletes
the meta's sheet. Any other meta, including a puzzle turned into a meta with `!convert_to_meta`,
stays in the group as an ordinary puzzle, with its channel and sheet. The dashboard's **Change
type** to Group follows the same rule.

**Making a different puzzle the meta.** If the wrong puzzle became a group's meta, or a plain
group's real meta turns up as one of its puzzles, run `!make_target` in that puzzle's channel
(organisers). A plain group becomes a meta group with that puzzle as its meta; add `capstone` or
`runaround` for those types instead (`!make_target capstone`). If the group already has a meta,
the bot asks what happens to the old one: keep it in the group as an ordinary puzzle, remove it
from the group, or delete it. Delete suits the placeholder meta `!r` made before its real
meta turned up: it deletes the old meta's channel (with its chat history), its sheet and its
record, asks you to confirm first, and can't be undone. The other
puzzles keep their tags: only the meta moves. Tags are reset to the type's default (feeds for a
meta or a runaround, informs for a capstone) only if you also change the type, for example
`!make_target capstone` on a meta group. Unless you choose delete, nothing is deleted or
renamed: both channels and sheets stay, and the group's chat keeps its history either way. The
new meta's channel moves into the group's category if it was elsewhere; an old meta you remove
moves out, to another group it's tagged to or the hunt's general category. If the
puzzle is tagged to several groups, add the group's code: `!make_target BOG001`.
`!make_target` is also the one command for "this is the group's meta": in a plain group's chat
channel it turns the group into a meta group (like `!convert_to_metapuzzle` there; add a type for
a capstone or runaround), and in the meta's own channel or the group's chat a different type
word retypes the group (`!make_target capstone`). On the dashboard,
the same is **Make this the meta** (or capstone/runaround) in a puzzle card's `⋮` menu in
**Arrange**.

**Moving metas between Discord categories.** Giving a meta its own category: on the dashboard,
**Extract to own category…** in the meta's `⋮` menu in **Arrange** (the dialog lists exactly
which channels move and how many category slots are free), or `!extract_target_to_category`
in Discord (run in the meta's own puzzle channel). Either moves that meta and the puzzles that feed *only* it into a fresh Discord
category — useful when a meta you promoted in place has outgrown the category it was
sharing. Shared feeders and nested metas stay where they are.

The reverse is **Fold into another category…** in the same menu (shown once the meta has its
own category), or `!consolidate_to <destination>` run in the meta's own puzzle channel. It
moves the meta and its puzzles into the destination group's category and deletes this
meta's category — handy when you're short on categories but have channel room to spare. If
the destination would overflow, the bot asks you to confirm first.

You usually won't need to run `!extract_target_to_category` by hand: when a category fills
up, the bot automatically extracts a promoted-in-place meta into its own category (the one
you're adding to, or the fullest nested meta in the group) so puzzle creation keeps working
instead of erroring. It only does this when it actually frees up space.

**Renames:** on the dashboard, click a puzzle's name at the top of its drawer, or a group's
name in **Arrange**, then Enter or **✓** to save (Escape or **✕** cancels). In Discord, `!rename_puzzle New Name` (puzzle channel) and
`!rename_group New Name` (group's channel).

**Deleting:** on the dashboard, a puzzle from its drawer or its `⋮` menu in **Arrange**, a
group from its `⋮` menu in **Arrange**, and a hunt from **Manage** → **Danger zone**. In
Discord, `!delete_puzzle`, `!delete_group` and `!delete_hunt`. Either way it asks for
confirmation — and really does delete channels and sheets.

Deleting a group offers two choices (`!delete_group keep` / `!delete_group all`, or
with neither it asks with buttons; on the dashboard, a choice in the dialog). Keeping the
puzzles still deletes the group's own meta (its channel, chat history and sheet) and its
general chat channel; every other puzzle is kept and moves to another group it's in, or else
the hunt's general category. Deleting the puzzles too deletes them as well, except puzzles shared
with another group and other groups' metas, which are kept and moved the same way. Each choice
counts only what it really deletes, and the prompt names the puzzles it keeps and why. When
deleting the puzzles too would delete nothing more (say, a metameta whose only other members
are its sub-metas), only the keep choice is offered.

---

## 5. Minimetas

For puzzles that contain a cluster of mini-puzzles, each wanting its own sheet but not
its own channel.

**On the dashboard:** an organiser makes a puzzle a minimeta from its card's `⋮` menu in
**Arrange** (**Make minimeta**; **Remove minimeta status…** reverts it). Minimeta puzzles
show a `MINIMETA` badge and a solved-count (e.g. `1/2`) on the board: click the puzzle's
row to show its minis. There you add one (type in *New mini-puzzle name…* and press
Enter), type a mini's answer and mark it solved, unsolve it, or delete it.

**In Discord:**

```
!make_minimeta          (in the puzzle's channel)
!add_mini Mini Name     (adds a mini: a thread + its own sheet)
!list_minis             (numbered list with solve state)
!solve_mini 2 ANSWER
!unsolve_mini 2
!delete_mini 2          (deletes one mini — or run it with no number in the mini's thread)
!remove_minimeta        (revert to an ordinary puzzle — deletes the minis)
```

---

## 6. Extra sheets

Need a scratch sheet, a grid copy, a second workspace?

**On the dashboard:** in the puzzle's drawer, under **Sheets**, type a name (optional) and
click **Add**; each extra sheet is listed there with a link, and a remove button.

**In Discord,** from the puzzle's channel:

```
!add_sheet grid-copy
!list_sheets
!remove_sheet 1
```

---

### Files mode: one spreadsheet per puzzle

New hunts give every puzzle its own Google spreadsheet -- this is the default. For the older
single spreadsheet with a tab per puzzle, turn off the **One spreadsheet per puzzle** switch
(under Advanced on the dashboard's create form, and on the server setup page) or append
`, tabs` (`!hunt name:url, tabs`). What goes where in files mode:

- The hunt gets a Drive folder named after it, with a **Solved** subfolder, and a
  `<hunt> Reference` spreadsheet in the folder. The Reference spreadsheet holds REFERENCE,
  Meta Matching, Evidence and any loose hunt sheets -- not the roll-ups: a meta's or
  minimeta's roll-up table lives in that puzzle's own file.
- Each puzzle is its own file in the folder, named after the puzzle. Minis are tabs in their
  minimeta's file, and extra sheets are tabs in their puzzle's file.
- Solving a puzzle moves its file into the **Solved** folder; unsolving moves it back. The file
  keeps its link either way. If a file ends up in the wrong folder, is misnamed, or goes
  missing, `!reconcile apply` repairs it (it moves or renames a live file and only recreates
  one that is really gone; stray files in the folders are listed, never deleted).
- There is no solved spreadsheet: the solved-sheet options (`!use_solved_sheet`, the create
  checkbox, the dashboard button) don't apply, and a solved puzzle keeps its file and link.
- The mode can only be switched (`!sheet_mode files` / `tabs`, or Admin settings) while the
  hunt has no puzzles or groups.

---

## 7. The puzzle drawer

Click a puzzle's notes icon to open its drawer: set status, priority and type, follow
its links, mark it solved, add working sheets, and read or add notes — the same notes as
`!note` in Discord. Click the puzzle's name at the top to rename it: press Enter or the
green **✓** to save, Escape or **✕** to cancel (clicking elsewhere does not save).

![Puzzle drawer](img/userguide/05-puzzle-drawer.jpg)

The drawer also holds the puzzle's **images** — the puzzle as a picture, rather than
clues about it. Two things put an image here:

- drawing a box round the puzzle on a **canvas** and linking it as *this section is the
  puzzle* (see [Canvas](#canvas)), which crops that part of the sheet automatically;
- adding one yourself: use **Add image**, or just **paste a screenshot** anywhere in the
  open drawer.

Click any of them to open it full-screen and **mark it up** (see [Marking up an
image](#marking-up-an-image)). Drag the thumbnails to reorder them — useful when a
puzzle is spread across several bits of a sheet and you want them in reading order.
Removing an image that came from a canvas only takes it off the puzzle; the region stays
on the sheet, and the image comes back if that region is still linked. A picture nothing
points at any more isn't deleted straight away — it is reclaimed later by the maintenance
sweep (organisers: `!media_sweep`, or the hunt's Maintenance panel), so there is a day's
grace to put it back.

---

## 8. Evidence

The hunt-wide clue log — everything recorded with `!clue`/`!clues`, filterable by source
puzzle, and you can log new clues from here too. It mirrors the Evidence tab on the hunt
spreadsheet.

![Evidence](img/userguide/06-evidence.jpg)

**Clues can be pictures.** When logging one, attach a file or simply **paste a
screenshot** into the clue box — the usual way you'll capture a chunk of a puzzle. A
clue can be an image with no text at all.

- **Extract text** runs the image through text recognition and offers the result for the
  note, so you don't retype a wall of letters. It asks before replacing anything you have
  already typed. It is a machine reading a picture: expect to correct it.
- Notes can run to **several lines** — Enter starts a new line, **Ctrl/⌘+Enter** logs the
  clue. That matters because extracted text usually arrives as lines that mean something.
- **Click a clue's thumbnail** to open it full-screen and mark it up (see below).
- **Replace** swaps the picture while keeping the note, the target and the row's place in
  the table — for when someone produces a clearer scan of the same thing. You can also
  click the image cell and paste. The old picture is kept, not deleted — it stays on the
  server until an organiser runs the maintenance sweep (`!media_sweep`, or the hunt's
  Maintenance panel), which reclaims pictures nothing points at any more.

The **Source** column says where a clue came from: a puzzle, a sheet, or a **canvas**
region, so a clue carved off a hunt sheet still says which part of which sheet it was.

---

## 9. Images

The dashboard holds pictures as well as text: a puzzle's own images in its drawer, clue
pictures in Evidence, and, for hunts that hand out one huge sheet, a shared canvas to cut
it up on.

### Marking up an image

Any image the dashboard holds — a clue's picture, or a puzzle's own picture in the drawer
— can be drawn on. Click its thumbnail to open it full-screen.

![Marking up an image](img/userguide/12-markup.jpg)

The tools are what you would expect: **pen**, **line**, **arrow**, **highlighter**,
**text** and an **eraser**, plus a colour and a size. Some details worth knowing:

- Hold **Shift** while drawing with the pen or highlighter to snap the stroke straight.
- The **size** slider sets line thickness, text size, and how wide the eraser bites.
- **Text**: click where you want it, type, then **Ctrl/⌘+Enter**.
- **Ctrl+scroll** zooms about the pointer, and **holding Ctrl** turns any tool into a drag
  to pan — the **Pan** button does the same without the key. **Fit** returns to the whole
  picture.
- The **eraser** is a circle, shown around the pointer: it takes every mark it touches, and
  you can drag it across several. Make it bigger or smaller with the size slider.
- **Undo** (**Ctrl/⌘+Z**) removes what you just drew, most recent first.
- **Save** closes the image. Marks are saved as you draw them, so nothing is lost if you
  close it another way.

**Move** (key **7**) drags any mark to a new place; with Move selected, **double-click** a
text mark to change its wording (clear it to delete it). **Stamp** (key **8**) places
logic-puzzle symbols centred where you click: white and black circles (Masyu, Hashi), a
shaded cell, a cross for ruling a cell out, a dot, a star (Star Battle) and a tick. Pick
the symbol from the row that appears beside the toolbar; the size slider sets its size
and the colour applies (the circles keep their white or black fill).

Keyboard shortcuts pick a tool by its position in the toolbar: **1** pen, **2** line,
**3** arrow, **4** highlight, **5** text, **6** erase, **7** move, **8** stamp. **Tab** steps through the colours
(**Shift+Tab** goes back), and the one you are drawing in is ringed in the toolbar — so
you can change colour without letting go of the mouse. All of these are ignored while you
are typing a text mark, so a "1" mid-word will not swap the tool under you, and Tab
indents as usual. Press **Escape** to close the image.

**Captions.** A picture can carry a caption, written in the same Discord markdown as
puzzle notes. Add or edit it with the pencil next to **Mark up** at the top of the
full-screen view (Enter for a new line, **Ctrl/⌘+Enter** to save, **Escape** to cancel).
The caption belongs to the picture, so it shows wherever that picture does: a thumbnail
with a caption has a small speech-bubble badge (hover for the caption), the puzzle's
pinned info message in Discord uses it to label the picture, and **Post to Discord**
starts its message with it.

Markup is **shared and live**: two people can annotate the same image at once and each
sees the other's marks appear. It is also purely visual — a circle round an answer is not
a clue, and never turns into one. Marks belong to the image you drew them on, so ink on a
clue's picture does not appear on the puzzle's picture, even when the two came from the
same sheet.

### Overlaying images

The **Overlay** button in a puzzle's image strip (beside the add-image button) lays
pictures over one another: stickers onto a map, a grid onto its solution, two versions of
a picture to spot the difference. It is a mouse-and-keyboard tool for a desktop browser.

If the puzzle already has pictures, it opens on a chooser showing the puzzle's own images
and then the images on its evidence. Pick one as the **background** and tick any others as
**layers**; a picture with mark-up offers **Include mark-up** (ticked by default), which
brings it in with its mark-up drawn on. **Skip** starts empty. Either way you can add more
at any time: **paste** (Ctrl/⌘+V), drop files onto the window, or use **Add images**. The
first picture in is the background; every later one is a layer.

The background stays put. Each layer can be moved, resized, stretched, rotated, faded and
cropped:

- **Click** a layer to select it; click the same spot again to reach the layer underneath.
  **Tab** steps through the layers.
- **Drag** inside the box to move it. **Corner** handles resize it evenly, **side** handles
  stretch one way only, and the handle above the box **rotates** it (hold **Shift** for 15°
  steps).
- The panel on the right sets **opacity** and the **blend**: **Normal**, **Multiply**
  (white disappears, dark lines stay — for line art on a white page), **Screen** (black
  disappears) and **Difference** (where two pictures match, it goes black). It also has
  exact X, Y, width, height and rotation, **Flip horizontal**, **Crop**, **Reset
  transform**, **Use as background**, and **Copy size** / **Paste size** to make several
  layers the same width.
- The **layer list** shows the stack, top first: drag to reorder, click the eye to hide a
  layer, **Shift+click** an eye to see that layer alone (and again to bring the rest back).

Keys, when you are not typing in a field: **arrows** nudge (with **Shift**, further),
**+ / −** resize, **[ / ]** rotate, **0–9** set opacity (1 = 10% … 9 = 90%, 0 = 100%),
**H** hides or shows, **Delete** removes the layer, **F** fits the view, **Ctrl/⌘+Z**
undoes and **Ctrl/⌘+Shift+Z** redoes. **Ctrl+scroll** zooms and **Space+drag** pans.
**Escape** leaves crop mode, then deselects.

When it looks right, **Copy** puts the result on the clipboard, **Save to puzzle** adds it
to the puzzle's images, and **Download** saves a file. The result grows to take in layers
that hang over the background's edge, hidden layers are left out, and small layers are
kept sharp. If the sharp version is too large to save, it is saved at normal size and the
notice says so. The arrangement itself is not kept: closing the tool asks first if you
have unsaved changes.

### Canvas

Some hunts hand you one enormous image — an extravaganza sheet with forty puzzles printed
on it — rather than a puzzle per page. The **Canvas** view is for those.

The view is **off for new hunts**, since most hunts never need it. An organiser turns it
on from the hunt's **Manage** tab (**Canvas view** switch, under **Advanced**) or with `!canvas on` in a hunt
channel, and off again with `!canvas off`. Turning it off hides the tab; any canvases are
kept and come back when it is turned on.

An organiser uploads the image, and then anyone on the team can draw boxes round the
puzzles on it. Pan by dragging, zoom with **Ctrl+scroll** or the zoom buttons; large
sheets are served in tiles, so a 14,000-pixel-wide sheet stays usable.

![Canvas](img/userguide/11-canvas.jpg)

Click **Draw a region** and drag a box round something. You are then asked what it is:

- **this section is the puzzle** — the box *is* a puzzle. Its picture appears on that
  puzzle in the drawer, ready to work on.
- **this is a clue for a puzzle** — the box is evidence about some puzzle elsewhere. It
  becomes a row in the Evidence log, carrying the cropped picture with it.
- **no puzzle** — just a box for now. Perfectly reasonable while you are still working
  out what is on the sheet.

You can also **create a new puzzle straight from a box**, naming it and choosing its group
in one go; the bot makes the channel and the sheet as usual. **Extract text** works here
too, reading whatever is inside the box.

Boxes are tinted by their puzzle's status, so a glance at the sheet shows what is solved,
in progress, stuck, or not started. Hovering a box lights up every other box belonging to
the same puzzle, and the toolbar's puzzle picker pins that highlight while you hunt around
a busy sheet for the rest of it. Boxes are shared: everyone sees them as they are drawn.

In Discord, `!canvas` links to this view and lists the hunt's canvases (or says the view is off).

---

## 10. Browser extension

The Puzzle Chat extension puts a puzzle's Discord channel beside its Google Sheet (or its hunt
page), so you can read and answer chat without switching windows. It works in **Chrome**, as a
side panel, and in **Firefox** 140 or later on the desktop, as a sidebar.

### Installing

- **Chrome:** install it from the
  [Chrome Web Store](https://chromewebstore.google.com/detail/jadkkcgfeaadaobdmcgcafikblnkiand).
  It is unlisted, so use this link: it won't turn up in a Store search. An admin must also
  have listed the Chrome extension on the server (`web.extension_origins`), or the live chat
  connection is refused.
- **Firefox:** open
  [puzzle-chat-firefox-1.3.0.xpi](https://quarantinedecrypters.com/extension/puzzle-chat-firefox-1.3.0.xpi)
  in Firefox and click **Add**. It updates itself after that, and nothing needs adding on the
  server. Firefox for Android isn't supported (it has no sidebar).

Then, in either browser:

1. Stay logged in to the dashboard in the same browser profile; the extension uses that login.
2. Optionally open the extension's **Options** to change the dashboard address (default
   `https://quarantinedecrypters.com`; the test instance is `https://puzzbot.com`) or to turn
   on desktop notifications (both off by default). We recommend turning on **Solves** and
   leaving **Chat messages** off: new messages already show in the panel's unread list.
3. Reload any dashboard tabs that were already open, so the extension's buttons appear. Do
   the same after each extension update.

To recognise puzzle sheets, the extension sends the id of each Google Sheet you open to the
dashboard. If every tab says "not a puzzle" (most likely in Firefox), open the extension's
Options and click **Allow access to Google Sheets**.

### Using it

- **Open the panel:** click the extension's toolbar button. Once open (and pinned, in
  Chrome) it follows your active tab: a puzzle sheet shows its chat, a hunt board on the
  dashboard shows that hunt's general channel (or, while a puzzle's drawer is open there, that
  puzzle's chat), and any other tab shows "not a puzzle". The hunt's own spreadsheet on a
  tab that is no puzzle's (Reference, Meta Matching) shows the general channel too. The
  general channel's history in the panel starts from when this feature went live. A puzzle's hunt page also shows its chat if you opened it from
  the dashboard (the **Puzzle page** link, or **Open puzzle as a tab group**); pages opened
  from Discord or the sheet, or with ctrl/cmd/middle-click, show "not a puzzle".
  **Firefox:** the toolbar button is the only way to open the sidebar; Firefox never lets
  an extension open it for you. It opens on the left; to move it, use the sidebar's own menu
  (**Move Sidebar to Right**) or Firefox's sidebar settings.
- **Replying:** type in the panel and send. The bot posts it into the puzzle's channel under
  your server name and avatar, with Discord's APP tag. Messages starting with `!` are refused
  (run commands in Discord), as are messages over 2000 characters and replies from timed-out
  members. Mentions are disabled, you must be able to see and post in that channel in
  Discord, and archived hunts refuse replies. The first reply you send may show the
  default Discord avatar in the panel and dashboard transcript; later ones are fine.
- **Attachments** show as links (the file name) that open in a new tab; ones the bot has not
  downloaded yet show as plain names.
- **Unread puzzles list:** the top of the panel lists the hunt's chats with new messages
  (every puzzle and the general channel, not only ones you have open), newest first, five to
  a page, with a count, the latest message and how long ago. A puzzle that has just been
  solved shows a tick and "Solved: ANSWER (who solved it)", and stays listed for ten minutes
  after the solve; messages arriving after the solve show on a third line. Click the heading
  to fold the list away.
  - **Click a row** to read that chat in the panel without leaving your tab. A bar says
    you're looking at a different chat: **← Back to** returns to your tab's puzzle, **Go to
    puzzle ↗** goes to the one you're reading. **Ctrl/cmd-click, middle-click or ↗** on a row goes straight to
    the puzzle's tab, opening its sheet if needed.
  - **Mark all read** clears the list (with **Undo** for a few seconds).
  - On a tab outside the hunt (any other website), the list stays, with the hunt's name above
    it.
- **Unread badge:** counts new messages in puzzles you have open in tabs, except the one
  showing in an open panel.
- **Desktop notifications** (Options; both off by default): **Solves** notifies once for
  every puzzle solved in the hunt you're working on, not only the ones you have open;
  **Chat messages** notifies for people's messages in puzzles you have open in a tab. Neither
  fires for a chat the panel is showing. Clicking one switches to the puzzle's tab, or opens
  its sheet. **Firefox:** open the sidebar yourself if it is closed.
- **Work on this puzzle** (an icon on the puzzle row, a labelled button in the puzzle drawer;
  only for puzzles that have a sheet): switches to the puzzle's sheet, opening it if needed,
  and opens the side panel. **Firefox:** it switches to the sheet, but you open the sidebar
  yourself.
- **Puzzle page link:** a plain click on a puzzle's ↗ **Puzzle page** icon opens the hunt
  page through the extension, beside the dashboard tab, so the panel shows that puzzle's chat
  there and **Close solved tabs** can close it later. Ctrl/cmd/shift-click or middle-click
  opens it as an ordinary link instead.
- **Open puzzle as a tab group** (an icon on the puzzle row, a labelled button in the
  drawer): opens the puzzle's sheet and its hunt page in a tab group named after the puzzle,
  or focuses that group if it is already open. If the sheet is already open in a puzzle
  group's tab group, it moves into the puzzle's tab group.
- **Open group as a tab group** (an icon in each group's header; files-mode hunts only):
  opens the group's puzzle sheets in a named tab group, reusing tabs that are already open
  and moving them into the group. **Chrome:** Chrome hides saved, closed tab groups from
  extensions, so reopen a closed group's tabs from Chrome's saved-groups bar rather than the
  dashboard, or you'll get a second saved group.
- **Close solved tabs** (in the hunt board header; files-mode hunts only): closes the sheets
  of solved puzzles, and the hunt pages of solved puzzles that you opened from the dashboard
  (with **Open puzzle as a tab group** or the **Puzzle page** link), even if you moved them
  out of the group or to another window. Puzzle pages you opened from Discord or the sheet
  stay open.
- **Duplicate sheets:** in files mode, opening a puzzle sheet that is already open switches to
  the existing tab and closes the duplicate (unless it is the only tab in its window). A link
  to the hunt's own spreadsheet (Reference, Meta Matching) does the same: the tab already
  showing that spreadsheet switches to the linked sheet tab and is focused. A tab showing a
  tabs-mode puzzle is never taken over this way.
- **Tabs-mode hunts:** only the chat panel applies; it follows the sheet tab you are on.

### Link a page to its puzzle

If the bot guessed a puzzle's address wrongly, you can fix it from the page itself. Open the
puzzle's page on the hunt site, then do any one of these:

- press the extension's toolbar button,
- right-click the page and choose **This is the page for…**, or
- press **Alt+Shift+L**.

The side panel shows a list of the hunt's puzzles. Puzzles with no address yet or still on
the bot's guessed address come first, best title match first, and solved puzzles last; pick
the puzzle this page belongs to. If that puzzle already has a hand-set link, the panel asks
whether to replace it. If the address is already another puzzle's link (or several puzzles'),
the panel asks whether to move it: the puzzle you picked gets the link and the others' links are
cleared.
Cancel leaves both as they were. Clearing it does not reach the other teams.

**Right-click a link** (a PDF, say) and choose the same item to link the address the link
points to. The link opens beside the page with the chat on both.

On a hunt that several teams share, the link also reaches the other teams' puzzle of the same
name when theirs has no address or is still the bot's guess. A puzzle another team creates
later picks up the link. Once a team's puzzle has a link, another team's change never replaces
it, so if you correct a link you shared, the other teams keep the earlier one until they fix it.

### Hunt sites

In the extension's Options, **Hunt sites** lists the sites your active hunts use. Allow a site
and the panel follows the puzzle page you are on.

- A page exactly at a puzzle's link always shows that puzzle. Once three or more puzzles in the
  hunt have links set by hand on the same site, other pages that share a puzzle's distinctive
  words or id with its own link (for example its PDF and its HTML page) match too. A puzzle
  whose link is only guessed matches only at exactly that address.
- A site such as Puzzle Boat, whose addresses don't name the puzzle, needs each puzzle's page
  or PDF linked once with **This is the page for…**. After that, other teams get the link too.
- If the panel shows the wrong puzzle, press **Not this puzzle?** and pick the right one. On a
  list or index page, pick **General (hunt chat)** to show the hunt's chat there.
- If a page was linked to the wrong puzzle, press **Not this puzzle?** on it and choose
  **Remove its link** at the top of the list. That puzzle is left with no link, and the page
  goes back to matching by its words or id.

---

## 11. For organisers and admins

### Arrange (organisers)

The **Arrange** view is the organisers' drag board for re-organising a hunt. What you can
do in it (tagging puzzles into groups, converting them, renaming and deleting groups) is
covered with the matching Discord commands in
[4. Groups, Metas, Capstones and Runarounds](#4-groups-metas-capstones-and-runarounds).

### Manage (organisers/admins)

One column of sections, top to bottom:

- **Hunt details**: website URL, start time, shared login. Press **Save settings**.
- **Advanced** (folded away): header style and voice channels for new puzzles, URL
  separator and prefix (also saved with **Save settings**), then switches that act at once:
  one spreadsheet per puzzle or tabs, and the **Canvas view**.
- **Maintenance**: **Reconcile**, a self-repair pass that scans for missing channels or
  sheet tabs and fixes them ("Report" shows a dry run first); reclaiming unused image
  storage; removing puzzle voice channels.
- **Hunt status**: archive the hunt when it's over, mark a multi-team hunt finished, and
  gate the hunt behind a Discord team role.
- **Danger zone**: delete the hunt.

Organisers who aren't admins see only the Canvas switch and Maintenance.

![Manage](img/userguide/08-manage.png)

### Setting up a team server, step by step

Some hunts are played on a server of their own: one fresh Discord server per team, per hunt,
tied to your main server (the **hub**), where the team's role decides who is on the team. This
is how several teams field the same hunt without seeing each other's work. A hub admin does
the steps below once for each team. They assume the hub is already prepared (a stored
template link, pinned admin roles, a bot command channel hidden from `@everyone`); the
[new server playbook](new-server-playbook.md#team-servers-one-per-team-per-hunt) covers that
one-off preparation.

1. **Register the team** (or teams) on the hunt's website.
2. **Make a role for the team on the hub**, one per team. You don't need to hand it out or
   decide who is on which team yet. Don't name it after a permission tier (`admin`, `mod`,
   `Moderator`, `Organiser`): setup refuses those.
3. **Create the server from the template.** `!show_template_link` on the hub posts the link
   in the hub's bot command channel (pin it there so it is easy to find next time). Open the
   link while signed in to the generic team account, so the new server isn't owned by one
   person's own account. If the Discord app ignores the link, use the browser link posted
   beside it.
4. **Name the server `Hunt - Team`** (for example `Big Hunt - Team Rocket`) and give it an
   icon. The dashboard lists hunts by server, so a clear name helps there too.
5. **Invite the bot.** `!invite` on the hub posts the bot's invite link: follow it, choose
   the new server and leave Administrator ticked. The bot greets you in the new server's
   `#bot-commands` with the remaining steps and a link to the setup page.
6. **Move the bot's role above `mod`** (the new server's Server Settings → Roles).
7. **Follow the greeting's link to the dashboard setup page**, as the server's owner or as a
   hub admin, and fill it in:
   - **Hub** and **Hub role**: your main server, and the team's role from step 2.
   - **Are we fielding more than one team?** Answer **Yes** for a multi-team hunt and use the
     same hunt name on every team's server. The first team starts the multi-team hunt; for
     the rest, click its button under **Running on this hub** to join it. See *Multi-team
     hunts* below for what that adds on the hub.
   - **Hunt name** and **Hunt website**.
   - Under **Advanced**: the start time, the hunt site's shared username and password, and
     whether each puzzle gets its own spreadsheet (the default) or a tab in one spreadsheet.
   - **Send invites when setup finishes**: leave it off if you want to look the server over
     first.

   Press **Set up**. The page lists each step as it happens; if it stops, fix what it names
   and press **Set up** again. Other hunt settings (sheet header style, voice channels, the
   canvas view) are on the hunt board's **Manage** tab afterwards.
8. **Click Join in `#lobby`.** That gives your account the team role and, because you are a
   hub admin, `mod`, which you need to run commands on the team server.
9. **Give the team's hub role to everyone on the team.**
10. **Invite the team:** `!send_invites <hunt name>` in the team server's `#bot-commands`
    (skip this if you switched on **Send invites** in step 7). Everyone holding the hub role
    gets a private, single-use invite by DM and the team role when they arrive. The reply
    names anyone whose DMs are closed: run `!invite_player <user>` for each.

From then on the hub role is the membership list. Give it to someone and they are DM'd an
invite; take it away and the bot removes them from the team server. Someone already on the
server who gets the role later clicks **Join** in `#lobby`. You can optionally hand server
ownership to a member of the team once it is running. When the hunt is over, `!archive_hunt`
in any hunt channel (or **Archive hunt** on the dashboard) moves the history to the hub and
removes the bot from the team server.

### Setting up and running hunts

The full [command reference](commands.md) lists every command; highlights:

- **Server settings (dashboard):** the avatar menu → **Server settings**, for admins.
  Pins which Discord roles grant the admin and organiser tiers, and sets the bot command
  channel and Google Drive folders, and holds the team-server template link. If a tier
  still says *matched by name*, anyone who can create a role can grant themselves that
  tier — pin it.
- **Team servers (one per team per hunt):** follow
  [Setting up a team server, step by step](#setting-up-a-team-server-step-by-step) above
  (`!setup_server` is the command alternative to the setup page). On the
  hub, Server settings → **Team servers** shows each team hunt's members, outstanding
  invites and access history (admins only). The
  [new server playbook](new-server-playbook.md#team-servers-one-per-team-per-hunt) has
  the one-off hub preparation and the template's exact contents.
- **Multi-team hunts:** when several teams field the same hunt, answer **Yes** to "Are we
  fielding more than one team?" on the setup page (or end the `!setup_server` hunt name with
  `, multi-team`). Teams that use the same hunt name join one multi-team hunt, and the hub
  gets two private channels: a **no-spoiler** channel that every team's hub role and the
  hub Admin roles can see, and a **finishers** channel that only teams marked complete can see
  (roles with Discord's Administrator permission see every channel regardless). The two
  channels go at the bottom of the hub's **general** category (made if the hub has none);
  change it per hub under Server settings → **Multi-team hunt channels category** (or
  `!update_settings multi_team_category "<name>"`; empty for top level). Mark a team complete with `!hunt_complete` in its hunt channel, the
  **Finished the hunt** switch in the hunt's Admin settings, or the button on Server
  settings → **Team servers**; `!hunt_not_complete` undoes it. Marking complete archives
  nothing. It congratulates the team in its own general channel (with its finishing place
  and who finished before it), and its hunt board shows **Complete · 3rd of 5**. When the last team archives, both channels are condensed into threads on
  `{YYYY-MM} {name} - all teams` and deleted; `!archive_multi_team <hunt name>` or
  **Archive now** on the Team servers page does it sooner, but only once every team has
  archived to the hub. If the last team's hunt was deleted rather than archived, the
  dashboard group disappears, so use `!archive_multi_team` for that case.
- **Standing up a new Discord server for a hunt:** follow the
  [new server playbook](new-server-playbook.md) — it covers the two steps nothing in the
  code performs, pinning the admin/organiser roles (`!set_admin_roles`) and setting the
  team role's overwrite on the hunt's initial category.
- **Starting a hunt:** `!hunt Hunt Name:https://hunt.example` in the bot channel.
  New hunts get [one spreadsheet per puzzle](#files-mode-one-spreadsheet-per-puzzle).
  Append `, RoleName` to gate the hunt to a team role, `, tabs` for a single spreadsheet
  with a tab per puzzle, and `, full` for the
  original labelled sheet header (see "Sheet header style" below). Then `!set_start TIMESTAMP` (and `!set_end TIMESTAMP`
  if the hunt has an end — hunts default to no end date) and
  `!set_login user:pass` if the hunt has a shared login, and `!use_solved_sheet` (tabs hunts only) if
  you want solved puzzles moved to a second spreadsheet to keep the main one fast.
- **Keeping things tidy mid-hunt:** `!sync` (in a group's channel) tags every channel in
  the category into the group; `!rebuild` regenerates meta roll-up sheets;
  `!reconcile apply` heals any drift between Discord, Sheets and the database.
  `!refresh_pins` (in the hunt's main channel) re-posts every pinned info message in the
  hunt with the current layout: run it once on a hunt started before the pins were
  redesigned. It works through the channels in the background, then posts a summary naming
  any it couldn't refresh; mini-puzzle threads are skipped.
  If a category's channels end up out of order (solved puzzles above the `———solved———`
  divider, say), run `!tidy_category` in any of its channels: general (or the meta, while
  unsolved) goes back on top, then unsolved puzzles, the divider, and solved puzzles below it.
  A group's category without a divider (groups made before 27 November 2026) gets one first.
- **Links between sheets:** in each puzzle's sheet header a **Feeds:** line links to the
  metas it feeds: under **Solution** on the full header, in cell A3 (B3 on a meta) on the
  compact header. Puzzle names in meta and minimeta tables and
  on the Meta Matching tab link to each puzzle's own sheet. On a hunt started before this
  update, run `!reconcile apply` once to add them.
- **Sheet header style:** the compact header is three cells: A1 the puzzle's linked title,
  A2 its status or answer, A3 the **Feeds:** line. A compact meta tab has its header in
  column B, and additional sheets carry A1 (title) and A2 (status) only. New hunts use the
  compact header by default; append `, full` to `!hunt` for the original labelled header,
  or change it later with `!update_settings header_style full|compact` or in the
  dashboard's Admin settings. A change applies only to puzzles created afterwards;
  existing puzzles keep the header they were made with. Hunts created through server
  setup (`!setup_server` or the dashboard setup) also get the compact header, and can be
  switched with `!update_settings header_style full`.
- **After the hunt:** `!archive_hunt` condenses every channel into threads under one
  channel, deletes the categories, and marks the hunt archived (sheets are kept). For a
  hunt played on its own team server, `!archive_hunt` (or `!archive_hunt_to_hub`) does the
  same but lands the threads on the hub and then removes the bot from the team server; on the
  dashboard, a team hunt's **Archive hunt** button does the same (type the hunt's name to
  confirm). If the server (the hub, for a hub archive) has an **Archive category** set
  under Server settings (or `!update_settings archive_category "<name>"`), the archive
  channel goes at the top of it, made if missing; empty leaves it at the top level.
  `!archive_group` / `!archive_channel` do the same for smaller scopes. Apart
  from archiving a team hunt to its hub, these are Discord-only clean-ups and
  deliberately have no web equivalent.
- **Reminders:** `!start_reminders` / `!stop_reminders` toggles the periodic tips loop.

---

*This guide covers the bot after the 2026 upgrades (groups/tags model, capstones,
minimetas, and the web dashboard). The old pre-upgrade guide remains available as a
Google Doc for historical reference.*
