# Name lists: creating several puzzles, minis or groups from one line

**Date:** 2026-12-13
**Status:** Approved in conversation (user, 2026-12-13). Stage 1 in build.

## How this works in real life

- At the start of a hunt, or when a round opens, someone has a list of ten puzzle names and
  types `!p` ten times. That is the cost this removes.
- Names can contain commas ("Hello, World"). Today each create command takes the whole rest
  of the line as one name, so such a name is legal and must stay possible.
- A create cannot be undone cheaply: each one makes a sheet and a channel (a group makes a
  category and several channels). A wrong split that creates five puzzles is five deletes.
  That is the mistake the confirm guards against.
- One person runs the command and reads the reply. Other people may be creating puzzles in
  the same hunt at the same moment.
- Every puzzle makes a Google sheet; all teams share one service account and its quota.

## Rulings (user, 2026-12-13)

1. **Which commands.** Puzzles (`!p`), minis (`!add_mini`) and groups (`!new_group` and its
   aliases): "as they are just puzzles". `!hunt` (its commas are options), `!add_sheet`,
   `!clue` and `!note` take no list.
2. **A list is always confirmed.** "Confirm the list definitely." Nothing is created from a
   line with a comma in it until the person has seen the parsed list and pressed a button.
3. **The prompt offers both readings**, so a name with a comma needs no quotes or escape:
   - `!p Alpha, Beta, Gamma` replies "Create 3 puzzles?" listing them, with **Create 3**,
     **One puzzle with the whole name** and **Cancel**.
   - `!p Hello, World` gets the same three buttons; the middle one makes the single puzzle
     "Hello, World".
   - `!p Alpha` (no comma) creates it at once, exactly as today, with no prompt.
   - **Quotes keep a name together too** (user, 2026-12-14, after trying it: "Quotation marks
     don't work to keep a puzzle together"). `!p "Hello, World", Alpha` is two names;
     `!p "Hello, World"` is one, created at once without its quotes. Quotes only count when
     they protect a comma and span a whole item: `!p "Heroes"` and `!p "Weird Al" Tribute`
     keep their quotes in the name, as they always have. Curly quotes from a phone count.
4. **Duplicates and channel clashes are shown in the confirm message**, before anything is
   made: "already exists, will be skipped"; "its channel will be named `gamma-2`".
5. **A failure part-way does not stop the rest.** The reply lists what was made and what was
   not, each with its reason.
6. **`!p` with a list in a mini's thread** asks "new minis, or puzzles in the group?" once,
   for all of them.
7. **The dashboard** gets a multi-line box in each add dialog, one name per line, so commas
   need no handling there.

## Rules that follow

- **Splitting** (`bot/core/name_list.py`): split on commas, trim each part, drop empty parts.
  Fewer than two names left: not a list, the line is one name exactly as typed (so
  `!p Alpha,` still makes "Alpha," as today). Traces to ruling 3.
- **A name repeated within the list** (compared without regard to case) is kept once; the
  repeat is shown in the confirm message as "listed twice". Traces to ruling 4.
- **One after another**, never in parallel: each create takes the hunt's create lock in
  turn, as a single `!p` does, so the duplicate check stays right against other people's
  creates and the Sheets quota is not hit in a burst. Traces to the last two facts.
- **Re-checked at create time.** The confirm message is a preview; a name that became a
  duplicate while the prompt was open is skipped and reported (ruling 5). A channel name
  that is taken by then gets the next free `-N`, and the reply says so.
- **The prompt runs with no puzzle lock held** (the standing rule for a button prompt), and
  the creates then run under the locks a single create holds.
- **A cap of 20 names per line.** A guess, not a ruling: it stops a pasted paragraph being
  read as fifty puzzles. Over the cap, nothing is created and the reply says why.

## Stages

1. The shared splitting and the confirm prompt; `!add_mini` and `!p` (including `!p` in a
   mini's thread).
2. Groups (`!new_group` and aliases). A group can take up to five channels, so the confirm
   message also says when the list would not fit the server's free channels.
3. The dashboard: a multi-line box in the add-puzzle, add-mini and new-group dialogs, with
   the same preview and the same per-name report.

Each stage ships on its own.
