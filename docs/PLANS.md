# QDPuzzleBot — Plans & Roadmap

> Living planning doc. Produced 2026-06-21/22 from a two-pass multi-agent review of the
> codebase (subsystem map → meta-meta design → minimeta-cluster + capstone design), with
> every claim adversarially re-checked against the actual code. File:line refs are accurate
> as of branch `feature/dashboard-spa` and may drift as code changes — re-verify before acting.

---

## 0. Orientation (what this bot is, in model terms)

- Discord puzzle-hunt manager: Python / discord.py + MySQL + Google Sheets, plus a new
  React/Mantine SPA over an embedded Quart API (`bot/web/`, `frontend/`).
- **Core data model today:** `hunts → rounds → puzzles`, where the *feeder→meta* link is the
  many-to-many `tags(puzzle_id, round_id)` join table. A "meta" is **not** a puzzle attribute —
  it is a **round** (`rounds.meta_id` points at the puzzle that *is* that round's meta;
  `rounds.meta_code` is a 6-char handle). A puzzle is a meta when `puzzles.metapuzzle == 1`.
- **Key limitation:** hierarchy is hardcoded to **exactly two levels** (feeder → meta). There is
  **no parent edge anywhere** (no `parent_round_id`, no puzzle→puzzle link table). The
  `puzzles.metameta` column exists but is **read in 4 places and never written by any code** —
  true meta-meta only exists via manual DB edit. The meta-meta sheet renderer still hardcodes
  two round codes from a past hunt (`RETAWR`/`LAOFNO`, `bot/cogs/puzzles_gsheet.py:589`).

---

## PART 1 — Structural features (the four asks) → one engine

The maintainer wants four things. They are **not four features** — they are four shapes of one
engine: a typed relationship graph + one generic roll-up writer.

| Ask | Same engine, expressed as |
|---|---|
| **A. Flexible meta-meta + pull many titles/answers into one sheet** | a `feeds-meta` edge to a higher meta + a roll-up over the subtree |
| **B. Minipuzzle / minimeta cluster with linked sheets** | minipuzzles as `additional_sheets` tabs under one puzzle + a roll-up scoped to that cluster |
| **C. Capstone / progressive reveal** | a **different** edge type — `reveals` — feeding a "dossier" tab; solved only by manual `!solve` |
| **D. Flexible answer aggregation (selection / round / subtree)** | the same writer with a `source_mode` of `round` / `subtree` / `explicit` |

### ✅ RESOLVED — "round" vs "collections of tags" → typed groups on the existing tables (M6)

The multi-agent design proposed keeping the `round` concept and bolting on `rounds.parent_round_id`
(round→round containment) + a `puzzle_edges` table (typed puzzle/round edges).

**The maintainer's alternative (preferred direction, under investigation):** drop "round" from the
internal model entirely and treat **everything as collections of tags (groups)**. A group is just a
named tag with a **type/status** (round, meta, metameta, cluster, capstone, pool, ad-hoc-selection).
Membership is the existing many-to-many `tags` table — which *already* makes "round" a tag in
disguise. This subsumes the agent proposal:

- `parent_round_id` → "a group can be a **member of another group**" (group-in-group membership).
- `puzzle_edges` typed edges → membership rows carry an **`edge_type`** (`feeds-meta` / `part-of` /
  `reveals` / `aggregates-into`).
- `round_kind` / `metapuzzle` / `metameta` flags → a single **`kind`/`status`** on the group.

Why this is likely better: it is one uniform abstraction instead of three (round + parent edge +
typed-edge table); any puzzle can be in any number of groups; groups nest to arbitrary depth; and
behavior is driven by the group's *type*, not a rigid "round". All four features above become "a
group of a given kind, aggregated by `aggregate_to_tab`".

Caveats to resolve (this is what the feasibility pass checks):
1. A round is also a **physical Discord category** (a real channel-cost grouping). "Group" needs two
   facets: the logical tag-group **and** an *optional* Discord category. Not every group gets a
   category (clusters / pools / ad-hoc selections don't) — which is consistent with the channel-quota
   rule below.
2. Footprint of the rename: `round` / `hunt_round` is wired through commands (`!r`/`!round`/`!rnm`),
   `build_board`, `types.ts`, `meta_id`, the `tags` table, etc. Decide **rename-in-code vs
   keep-table-name-`rounds`-treat-as-groups** (additive, gradual) — likely the latter to de-risk.
3. `meta_code` is typed `int` but holds a 6-char `str` (`round_data.py:20`) — latent bug either way.

**→ RESOLVED (verified): keep the table named `rounds`, treat rows as typed groups; rename only at
the UX edges.** *(Superseded by migration `011_taggroup_rename.sql`: `rounds`→`tag_group`,
`meta_id`→`target_puzzle_id`, `round_id`→`tag_group_id` were renamed in-DB after all — see
AGENTS.md's domain vocabulary section for the current names.)* `round_id` is the load-bearing
membership key in raw SQL across
`mysqldb.py:204/279-288/317-360` — a full rename is ~360 edits across 19 files for *zero* feature
payoff. Instead add columns **additively**: `rounds.kind` (backfilled from `rounds.type` + the puzzle
flags), `rounds.status` (gives the solved-section a DB home it lacks today — currently only Discord
channel *position*), `rounds.parent_group_id` (nullable; the group-in-group / parent edge),
`rounds.category_id` made nullable (enables channel-less groups), and `tags.edge_type` (default
`feeds-meta`). This one additive shape **is simultaneously** the conservative
`parent_round_id`+`puzzle_edges` proposal **and** the bold tag-group model — bold reasoning (one
graph), conservative risk (no rename, no parallel structure), door left open to full tag-group
terminology later. (Fix the `meta_code` int-holds-str bug, `round_data.py:20`, while there.) → **M6.**

**Clarified intent (the real point):** the reason to relabel is *cognitive* — to **stop us reasoning
in "rounds"**, the framing that's been limiting the design — not to tidy the schema. The word in the
code you touch daily is what shapes the mental model, so the rename that matters is the **domain
vocabulary you code against, not the physical table name.** Plan: the new `bot/core/` layer (**M3**,
greenfield → cheap) introduces a `TagGroup` domain object (`kind` field) and speaks group / tag /
membership; the new commands (clusters, capstones, aggregation) and the dashboard use that language.
The `rounds` table + `round_id` SQL survive purely as a **storage detail behind the repository**
(invisible to day-to-day reasoning), and `RoundData` / `!round` / `hunt_round` get retired
**opportunistically** as the strangler-fig (M3) replaces each old path — so the "round" vocabulary
leaves the code you work in without a big-bang rename. The ~360-edit storage-identifier rename is the
part that *doesn't* shape thinking, so skipping it costs nothing cognitively; renaming the physical
table later becomes a pure mechanical migration, decoupled from the conceptual win.

**Name: `TagGroup`** — a named, *typed* group of **puzzles**, identified by a tag (NOT "a group of
tags"); membership is a row in the existing `tags` table carrying an `edge_type`, so a puzzle is
*tagged into* a TagGroup. Entity `TagGroup` (was `rounds`) + `tags` membership edges
(`tags.round_id` → conceptually `tags.group_id`). Reads naturally for every `kind` (meta / metameta /
cluster / capstone / pool / ad-hoc). "Group" is fine informally; the type is `TagGroup`. (`Group`
alone collides with Discord roles/categories; `TagGroup` + `tags`-as-membership is the cleaner split.)

### ✅ RESOLVED — model-first in *direction*, not scope (Discord stays the bang-command + auth surface)

Observation: the design has been **held back by what works on Discord**. Today **Discord *is* the
model** — a puzzle = a text channel, a round = a category, a meta = a channel; identity and some
state live in channel/category IDs and an in-memory `environment[ctx.message.id]` dict; business
logic is welded to a discord.py `ctx` (precisely why the dashboard needed 11 hand-synced `web_*`
twins). So the channel-create quota, rename buckets, the two-level limit, and "one channel per
puzzle" aren't only constraints — they have been *shaping the schema itself*.

Proposed direction (the tag-group reframe, one level up): **make the bot's own model (DB tag-graph +
Sheets + dashboard) the source of truth, and treat Discord as ONE projection of it.** Then:
- Rich structure (deep nesting, clusters, capstones, arbitrary tag groups) lives in the DB,
  unconstrained by Discord limits; **Discord surfaces are created selectively/lazily** only where a
  human discussion space is actually wanted (the channel-quota tiering becomes a natural consequence).
- The **dashboard becomes a first-class (potentially primary) surface**, not a read-mostly mirror.
- Sheets, Discord, and the SPA are interchangeable **adapters over one service layer** — the *same*
  refactor as "kill the `web_*` duplication" (Part 2), so these align rather than compete.

This **subsumes the tag-group decision**: "round" stops being a Discord category and becomes a logical
tag-group that *may* have a Discord projection. It also resolves capability D (ad-hoc selection = a
group) and the meta-meta round-vs-puzzle ambiguity (it's all membership in one graph).

**→ RESOLVED (verified): go model-first in *direction* but not *scope*.** The cheap half is already
free — `bot/web/data.py` imports no `discord` and `build_board` rebuilds the whole board (incl.
Discord URLs) from SQL alone, and the dashboard already addresses entities by **primary key**
(`actions.py:254`), so "channel-as-addressing" is only the *bang-command* scheme, not a real blocker.
**Do now:** extract a ctx-free service layer (`bot/core/`) and delete the 11 diverged `web_*` twins
one at a time (the win both stances share), thread the per-puzzle mutex through it, and let the
service own `spreadsheet_id` selection. **Defer** (buys little for a hunt run a few times a year by a
few admins): promoting the dashboard to *primary*, de-ctx-ing the `environment[ctx.message.id]` spine
+ the fake-ctx hack (`puzzles.py:653-681`), a DB↔guild reconciler, and a DB role mirror. Keep Discord
driving bang-command UX and **live** access control. → **M3 / M4.**

### ✅ Reversibility — stop early, and the Discord bits are config, not commitment

The guild may not want the full thread / decoupling story, and today's model works (imperfectly). The
roadmap is deliberately structured so that's fine — the escape hatch is the *default*:

- **The early milestones are pure bug-fixes/hardening to the model you already have**, no new concepts
  forced on anyone: M0 (schema+migrations), M1 (tests), **M2 (the meta-sheet ✅ bug fix + bulk
  writes)**, M4 (mutex), M5 (loud failures), M10 (destructive-command safety). **Stopping after
  M5/M10 leaves a strictly better version of today's bot** — same mental model, fewer bugs. Tag a
  release there.
- **The divisive parts are last and opt-in.** Feeder-as-thread (M11) lives behind a per-hunt/round
  **thread-vs-channel policy hook defaulting to *channel* (current behaviour)** — threads are a
  runtime toggle, never a fork, and the data model is identical either way (a feeder's `channel_id`
  holds a channel *or* a thread snowflake — same column). New `kind`s (cluster/capstone) are opt-in by
  simply not creating them; the existing feeder→meta flow is untouched.
- **This is exactly the "Discord is just the interface expression" intuition.** After the service
  extraction (M3), Discord is an *adapter*, so "go back to channels" or "use threads only for clusters"
  is a config/adapter tweak, not a re-architecture. M3 itself changes **no behaviour and no data** — it
  only deletes the `web_*` duplication — and M1's equivalence tests prove current behaviour is
  preserved through it. **M3 is the thing that *grants* the tweak-it-back property.**
- **Additive, backward-compatible schema:** the M6 columns are nullable with `kind` defaulting to
  current behaviour, so old code paths keep working and unused `kind`s sit harmless. You never
  maintain two versions — the new capability is dormant until invoked, so "revert a feature" = "stop
  using that `kind`", not a rollback.

### The channel-quota rule (drives the cluster + capstone designs)

Channel **creation** hits a real account/guild quota (measured ~81628s/82317s ≈ ~24h) that surfaces
as a hard error via `max_ratelimit_timeout=60` (see `memory/bot-channel-rate-limits`). Therefore
**fine-grained sub-puzzles must never get their own Discord channel.** Cheapest sufficient tier wins:

| Tier | Use for | Cost |
|---|---|---|
| **Discord channel** | rounds/zones (category), top-level puzzles, metas, capstones | rate-limited ⚠️ |
| **Google sheet tab** | every minipuzzle, every aggregate/dossier tab, ad-hoc aggregation targets | zero Discord (`create_additional_spreadsheet`) |
| **Tracker row** | pure relationships / placeholders / pool nodes | none |
| **Discord thread** | **feeder puzzles** under a round channel, per-reveal clue posts, per-mini chatter | not the create bucket (~10–55/min) |

Net: an **N-minipuzzle cluster = 1 channel + (N+1) tabs = one channel-create**; a reveal-zone
capstone = 1 channel + 1 dossier tab + N thread posts = one channel-create; and a **round of N
feeders-as-threads = 1 channel + N thread-creates = one channel-create** (vs N+1 today). Feeder-as-
thread is the biggest single win against the quota — see the capabilities section below.

**The `additional_sheets` primitive you already have IS the "linked sheets" substrate** — it even
has dead `solution`/`solved` columns (`bot/store/puzzle_data.py:21-22`) ready to activate per
minipuzzle.

### 🆕 New platform capabilities the original code never had (SPIKED — verified vs pinned deps)

**Bottom line: nothing is dependency-gated.** discord.py is pinned **2.7.1** (`Pipfile.lock`) — full
thread / forum / `discord.ui` API present on disk. google-api-python-client is pinned **2.197.0** —
its bundled static `sheets.v4.json` discovery doc already wires `addTable`/`updateTable` **and**
`createDeveloperMetadata` into `batchUpdate`, and `build()` uses static discovery (`gsheets.py:37`),
so it's offline-safe. **Zero dep bumps required; adoption cost is design/code effort only.** The bot
uses almost none of this today (0 `discord.ui` imports; threads in exactly one place at
`puzzles.py:2467`; Sheets writes only via ~750 per-cell `update_cell`).

**① Discord threads — the single biggest lever (adopt in structural work).** Threads are NOT in the
~24h channel-create bucket (real-world ~10–55/min). **Feeder-as-thread turns a round of N feeders
from N+1 channel-creates into 1 channel-create + N thread-creates** — the biggest possible relief of
the quota that's been shaping the schema, and it decouples puzzle==channel (a feeder's `channel_id`
just holds a thread snowflake — no schema change). Confirmed reuse:
- `safe_rename`/`_deferred_rename` (`puzzles.py:114-157`) work **unchanged** for `Thread.edit(name=)`
  (threads share the same ~2-renames/10-min bucket — don't build separate rename infra).
- Archive feeders on solve via `thread.edit(archived=True)` (cheaper than message-replay archive; also
  respects the **per-guild 1000 active-thread cap** — archived threads are unlimited, history kept).
- **Hard prerequisite (adopt now):** make `cog_before_invoke` (`puzzles.py:159-210`) and
  `activity.py:31` thread-aware. A feeder-thread's id in `puzzles.channel_id` already resolves via
  `get_channel_type`'s UNION (`mysqldb.py:408-425`); the gaps are non-feeder chatter/reveal threads
  (use `message.channel.parent_id`) and activity attribution.
- New: a `create_puzzle_thread` sibling to `create_puzzle_channel` (`puzzles.py:1128`);
  `get_or_create_channel` (`:1667`) raises on non-text/voice (`:1675`) so it needs a thread branch +
  a per-node thread-vs-channel policy hook (the channel-quota tiering decision point).

**② Bulk `values()` writes — the real Sheets win (adopt now), not Tables.** The load-bearing
aggregation primitive is `spreadsheets.values().update` + `values().clear`, reachable today via the
existing `batch_update` path. Collapses the ~750 per-cell `update_cell` calls
(`add_metapuzzle_data:548`, `add_metametapuzzle_data:574`) into 1–2 requests — the actual enabler for
"dozens of answers in one sheet". (The ✅ row-shift fix and removing the `RETAWR`/`LAOFNO` skip are
orthogonal — still required in the row-building step; Tables don't fix them.)

**③ Native Sheets Tables — optional polish, roll-up tabs only (adopt in structural work).** Use as
the *output container* for `aggregate_to_tab` roll-up/dossier tabs: `addTable` once (keyed by stored
`tableId`), `updateTable` to resize — retiring the fixed-50-row blanking and shrinking the rollups
record from `last_rows/last_cols` to a `table_id`. **Keep per-puzzle tabs and the B1/I1/B3 +
`=HYPERLINK` template table-free.** ⚠️ Tables' interaction with `copyTo`/`duplicateSheet` (archival,
`move_puzzle_spreadsheet:388`) is **undocumented** — probe before relying on `tableId` survival.

**④ `createDeveloperMetadata` — fixes the stale-pointer risk (adopt with rollups, Phase 2).** Attach
searchable metadata to aggregate/cluster tabs so the rollups record keys on a stable id that survives
the sheet-ID reassignment in `archive_puzzle_spreadsheet` (`:452-481`) — a cleaner fix for the
stale-`tab_page_id` risk than re-pointing on move.

**⑤ Buttons + Modals (`discord.ui`) — high value, net-new code (adopt in structural work).** Makes
two roadmap items trivial: **confirm/undo on destructive commands** (`delete_hunt:2629`,
`delete_round:2602`, `_delete_puzzles:2584`) and **in-Discord status/priority pickers** (replace the
free-text validation at `:2063`/`:2085`). Couple to the ctx-free service-layer extraction. Caveat:
adds interaction-token/timeout/persistence handling the bot has never done.

**Deferred / rejected:** Forum-channel-per-round (stronger than threads-as-feeders via `applied_tags`
status/meta tags, but high coupling — pair with the Discord-as-projection refactor, not standalone);
Components V2 panels (the SPA is the rich surface; also mutually exclusive with embeds on a message);
protected ranges / filter views (nice-to-have to lock bot-written nexus rows); application emoji +
scheduled events (out of scope). **Reject** cross-tab/structured Table *formulas* — reaffirms "always
snapshot" (archival → `#REF`).

### The shared engine

- One generic **`aggregate_to_tab(spreadsheet_id, tab_page_id, columns_spec, rows)`** replacing the
  two copy-pasted renderers (`add_metapuzzle_data` `:548`, `add_metametapuzzle_data` `:574` in
  `puzzles_gsheet.py`), writing via the bulk `values().update` + `values().clear` API (1–2 requests
  vs ~750 single-cell ops — the real blocker for "dozens of answers in one sheet"), routed through
  the existing `execute_with_retry` backoff. **Snapshot values, never `=Tab!I1` formulas** (archived
  puzzles move to a separate archive spreadsheet → cross-tab formulas go `#REF`).
- A **`rollups`** record per aggregation target (owner, hunt, `tab_page_id`, `source_mode`,
  `edge_type_filter`, `last_ok`, `updated_at`). Extent is the native Table's own range (store a
  `table_id`, not `last_rows/cols`); key the tab pointer on a `createDeveloperMetadata` id so it
  survives the sheet-ID reassignment on archive.
- **Debounced propagation on solve**, plus a manual `!rebuild`, plus **surfaced failures**
  (`web_refresh_meta` currently swallows sheet errors at `puzzles.py:605`, so the dashboard shows
  success while the sheet is stale).

### `edge_type` semantics + worked example: the runaround

Every membership is a `tags` row (**puzzle → TagGroup**); `edge_type` answers *"when this puzzle is
solved, what happens to the group it's tagged into?"*

| `edge_type` | On solve… | the group's "result" | counts toward meta progress? |
|---|---|---|---|
| `feeds-meta` | answer is an **ingredient** the group's meta consumes; shown on the meta's answer tab | a meta puzzle (old `meta_id`) | yes |
| `part-of` | internal piece of a **cluster**; answer rolls into the cluster's **minimeta** tab | the minimeta | yes (within the cluster) |
| `reveals` | **surfaces info** onto the group's **dossier / evidence board** — never solves anything | a capstone (stands alone) | no — "N of M revealed" |
| `aggregates-into` | answer is **collected** into a roll-up sheet as a pure view | none (pool / ad-hoc) | no |

Edges are always **puzzle → group** — *puzzles never attach to puzzles*. Meta-meta works because a
child group's **result puzzle** is itself tagged into the parent group, and/or the child group nests
via `parent_group_id`.

**Two dials, not one** — this is the bit that's easy to conflate: `parent_group_id` = *what's in the
branch*; the roll-up's `source_mode` = *how far down it reaches*. `source_mode=subtree` pulls the
meta's answer **+ all its feeders'**; `edges` (filtered to `feeds-meta`) pulls **direct members only**
(metas-only). They combine, and aren't exclusive — a meta can both be nested *and* carry a
`feeds-meta` edge.

**Worked example — the runaround / endgame** (the canonical "many answers in one sheet"):

- *Runaround consumes each round's **meta** answer* → tag every round-meta's result puzzle
  `feeds-meta` into the runaround group → one row per round-meta.
- *Runaround consumes **every** answer in the hunt* → nest the rounds under the runaround group
  (`parent_group_id`) and give its roll-up `source_mode=subtree` (or `hunt`) → it harvests every
  solved puzzle automatically; you don't tag each one.
- *Runaround consumes a **curated** pool* → tag just those puzzles `aggregates-into` the runaround
  group.

All three are the same `aggregate_to_tab` engine pointed at different membership — and case 2 *is* the
original "pull a large number of titles+answers into one sheet, fresh as they come in" ask.

**✅ Decision (pins the open `subtree`-vs-`edges` question):** make them mean *different* things, not
two spellings of one. **`feeds-meta` edges = "these specific answers go up"; `parent_group_id` +
`source_mode=subtree` = "this whole branch goes up."** A group's roll-up uses exactly **one**
`source_mode`; never support two ways to express "metas-only." Default a meta-meta group to `edges`
filtered to `feeds-meta`; switch it to `subtree` only when you want the full branch (e.g. an
all-answers runaround). → applies at **M7**.

### Worked example: capstone evidence board (PB10 "Detectives")

A capstone whose reveals are **structured, routable clues** (not free-text narrative) — the case that
decides opaque-payload vs a structured clue store.

Structure: a suspect **roster** (seeded thin, e.g. DOB); some feeders, on solve, yield a fact
`(suspect, attribute, value)` — e.g. `(Suspect X, favourite cookie, "11D")`, where the value is often a
pointer into another puzzle. You don't initially know which **detective puzzle** a fact belongs to, so
facts are held against the suspect and *routed* to a detective once known.

Model — an **evidence/clue store**, one row per fact:

| field | when filled | how |
|---|---|---|
| `source_puzzle` | **always, auto** | the `reveals` edge's source (the puzzle you logged it from) — provenance you can't lose |
| `suspect` | intake | subject of the fact |
| `attribute` / `value` | intake | "favourite cookie" / "11D" |
| `assigned_detective` | later | the routing; nullable until known |

The **suspects sheet** and the **per-detective boards** are two `aggregate_to_tab` roll-ups of the
*same* rows, grouped by `suspect` vs by `assigned_detective` — so you **tag/route, never copy**, and a
fact shows in both views with its source intact.

Fixes the two real pains: provenance is a required auto-stamped column (no more "where did this come
from?"), and completeness becomes three queries instead of a gut feeling — (1) solved clue-bearing
puzzles with **no clue logged**, (2) clues **not yet routed**, (3) empty suspect/detective slots.

**Two independent channels, same puzzles** (the easy orthogonal bit): whether the detective puzzles
feed a meta is the standard model (the round is a TagGroup, `kind=meta` or metaless `!rnm`). The
**answer channel** (`feeds-meta` → meta) and the **evidence channel** (`reveals`/clues → boards)
coexist via different `edge_type`s — one detective puzzle can feed the round meta with its *answer*,
be the routing target for *clues*, and on solve *reveal* a clue, all at once. Three edges, no conflict
— the payoff of typed edges.

**Structure is discovered, not declared.** Real intake is progressive, so the evidence store is just
the **tag-graph again, applied to _evidence_ instead of puzzles** — one mechanism at three stages of
knowledge:
1. **Freeform** — a "this is sus" board: each item is a note + auto `source_puzzle`, no subject/target.
2. **Emergent labels** — apply ad-hoc tags as hunches form (`red` / `blue` / "vigenère key?"); a label
   is a TagGroup of evidence, overlapping allowed (an item can carry several).
3. **Bind a label to a target** — bind `red → Traitor puzzle`; because `red` is a TagGroup, it routes
   every red item at once *and stays live* (tag a new item `red` later → it flows automatically).

Invariant at every stage: `source_puzzle` auto-stamped (provenance), tag/route never copy (re-labeling
must be cheap — early hypotheses are wrong a lot), and the gap views generalize ("unlabeled evidence",
"labels not yet bound", "solved puzzles with no evidence captured").

**✅ Decision (refined):** the **base** is a flexible **evidence tag-graph** — items + ad-hoc labels
(TagGroups) + later-bound targets, `reveals` edge carrying provenance throughout. The PB10 "typed clue
store" (`suspect` / `attribute` / `value` / `assigned_detective` columns) is **one specialization** —
an optional **template laid over the graph when the axes are known up front**, *not* a separate schema.
Known axes (Detectives) → pre-seed labels + a structured column; unknown (start-of-hunt "this is sus")
→ stay freeform and let labels emerge. Free-text narrative reveals (MonArch) are just the freeform end
with an opaque note. → applies at **M9**.

### Suggested build order (structural-feature view)

> **Canonical sequence is Part 2's M0–M11** (it folds these phases into the full plan, with the
> service-extraction + test seam interleaved). This is just the structural-feature slice for context:
> phase 0→**M0**, 1→**M2**, 2→**M5**, 3→**M7**, 4→**M8**, 5→**M9**.

0. **Migration framework + checked-in base schema.** ← do first. There is currently **no
   `CREATE TABLE` for core tables in the repo at all**, and the one migration file
   (`scripts/sql/001_dashboard.sql`) is gitignored. Everything below needs it.
1. **Generic `aggregate_to_tab()`** replacing both hand-rolled renderers. Fixes a **live bug** today:
   the `✅` checkmark causes a `continue`-before-`row+=1` row-shift that silently misaligns
   titles/answers (`puzzles_gsheet.py:557-558`, and the sibling in `add_metametapuzzle_data`), and
   kills the hardcoded `RETAWR`/`LAOFNO` skips.
2. **`rollups` + debounced on-solve propagation + surfaced failures.**
3. **Meta-meta + flexible aggregation (A + D)** — data + thin command/UI on top of 1–2.
4. **Minimeta clusters (B)** — cheapest standalone feature; rides on `additional_sheets`.
5. **Capstones (C)** — richest; needs the edge/group-membership table, so last.

### Verified risks (do not skip)

- **Solving a cluster archives its own sub-tabs.** `archive_puzzle_spreadsheet`
  (`puzzles_gsheet.py:452-481`) moves every `additional_sheet` to the *archive* spreadsheet on solve,
  reassigning sheet IDs → the cluster's roll-up `tab_page_id` pointer goes stale; a later
  `!rebuild_cluster` writes to a missing tab. **Currently in no phase's plan** — needs an explicit fix
  (skip archiving cluster sub-tabs, or re-point the roll-up on move).
- **Capability D is the thinnest-specified** — "explicit selection" needs a membership store; in the
  tag-group model this falls out naturally (an `ad-hoc` group), which is another point for that model.
- **Meta-meta round-vs-puzzle ambiguity** *(RESOLVED — see "edge_type semantics + the runaround"
  above)*: a sub-meta feeding a supermeta is a *puzzle→puzzle* relationship, expressed as the
  sub-meta's result puzzle carrying a `feeds-meta` edge into the parent group. Pinned rule:
  `feeds-meta` edges = "these specific answers up"; `parent_group_id`+`subtree` = "whole branch up";
  one `source_mode` per roll-up.
- **Deploy order is load-bearing:** the generic `commit()` writes every dataclass field, so adding
  new columns in code *before* the migration runs crashes existing `add_sheet`. Migration-before-code.
- **Solve hook location:** `_solve_impl` does **not** call `_update_all_metas`; it inlines its meta
  loop at `puzzles.py:2240-2245`. Any reveal/meta-meta hook goes there.
- **Out of scope by design:** MITMH-2026-style Research-Points unlock economy + milestone rewards are
  orthogonal unlock-gating, not relationship-graph concerns. (PB10 "Detectives" specifics are
  paywalled; the capstone design leans on the well-documented MITMH 2026 MonArch/capstone pattern.)

---

## PART 2 — Sequenced roadmap (M0–M11)

Integrates the structural features (A–D), the architecture verdict, and the broader fixes into one
dependency-ordered sequence. **Critical path:** ~~M0~~ → ~~M1~~ → ~~M2~~ → ~~M3~~ → ~~M4~~ → ~~M5~~ → ~~M6~~ → ~~M7~~ → ~~M8~~ → ~~M9 (evidence board only)~~ → **M9b (next — capstones/reveal)**.
~~M10~~ (✅ done, `9951408`) / ~~M3.5~~ (✅ done) / M11 (deferred — feeder-as-thread) hang off the M3 seam / M6 group-model and land opportunistically.
~~M7.5~~ (✅ aggregated-answers read view + copy-to-clipboard, done `5cc71b3`). Part 3 holds the file:line
detail behind each item. **Open follow-ups (small):** M9 EvidencePanel UI gaps (Note/Target filters, bulk-assign, batch-paste).

**M0 — Foundation: checked-in base schema + migration runner.** ✅ **DONE** (`7453661`) *(deps: none)* Tracked `CREATE TABLE`
DDL for all core tables (none in repo today; the lone `001_dashboard.sql` is gitignored), a
`schema_migrations` runner applying `NNN_*.sql` in order, README DB bring-up. **Rule: migration →
deploy → code**, because `commit()` writes every dataclass field by name (`mysqldb.py:39-49`) and
crashes on a missing column.

**M1 — Test seam before any extraction.** ✅ **DONE** (`917e173`) *(deps: M0)* `pytest.ini`/`conftest.py` + CI; pure tests for
`build_board` and `hunt_visible`; **bang-vs-core equivalence tests** so M3 can delete twins safely.
(Only one 22-line test exists today.)

**M2 — Generic `aggregate_to_tab()`.** ✅ **DONE** (`063132c`) *(deps: M0)* One ctx-free bulk writer (`values().update`+`clear`)
replacing both hand-rolled renderers (~750 per-cell ops → 1–2 requests); **fixes the live ✅ row-shift
bug** (`puzzles_gsheet.py:558/598`) and drops the `RETAWR`/`LAOFNO` skip (`:589`); retires the 50-row
blank. Native Tables optional, gated by a `tableId`-survival probe. Snapshot values, never formulas.

**M3 — `bot/core/` service extraction (kills the `web_*` duplication).** ✅ **DONE** (branch
`feature/m3-service-extraction`) *(deps: M1, M2)* Promote the ctx-free twins, strangle bang-commands
onto them, delete each twin; service owns `spreadsheet_id`; centralise the duplicated
`ADMIN_ROLES`/`STATUSES` constants. The seam everything hangs off. **Delivered:** `bot/core/`
(`constants.py` + `PuzzleService`); **solve, retag (move/add/remove + `refresh_meta`), and
add/remove-sheet** unified in the service (core raises, edges keep presentation + error-tolerance);
the divergent twins (`web_solve_puzzle`, `web_*_to_meta`, `web_*_sheet`) deleted; dead `web_update_field`
removed; regression test added that the meta-sheet rebuild actually fires. **Deferred → M3.5 (see
below):** `web_create_puzzle`/`web_create_round` and `web_refresh_info` are Discord-presentation-heavy
(channel/category creation, pinned-message render) and stay as ctx-free cog edge-helpers for now —
relocating them cleanly needs the Discord channel-management helpers (`get_or_create_channel`,
`clean_name`, divider/welcome logic) extracted first.

**M3.5 — Discord channel-adapter extraction.** ✅ **DONE** (branch `feature/m3.5-channel-adapter`)
*(off critical path; deps: M3)* Extract the Discord channel/category-management helpers into core, then
relocate `create_puzzle`/`create_round` and the pinned-info render onto `PuzzleService` (finishing the
"all operations live in `bot/core/`" goal). **Delivered:** ctx-free `bot/core/discord_channels.py`
(`clean_name`, `get_or_create_channel`, divider/position helpers, channel/category limits); injected
`bot/core/notifier.py` (`Notifier` ABC + `NullNotifier`/`DiscordNotifier`/`CompositeNotifier` fan-out
seam) so per-channel welcome/pinned-info/solve notifications fire regardless of caller;
`PuzzleService.create_puzzle`/`create_round` with relocated orphan-cleanup/rollback; both the bang
create paths (`!p`/`!r`/`!mp`/`!rnm`, via `_round_impl`) and the web dashboard strangled onto the
service with the divergent twins (`create_puzzle_channel`, cog-level `create_puzzle`/`create_metapuzzle`/
`_cleanup_orphan_puzzle`) deleted; bang≡web create equivalence test added. **Note:** `CompositeNotifier`
is the build-only seam for the deferred Phase B bang-command board-push (no `board_changed`/`WebNotifier`
emit here — `bot/core/*` stays free of `bot/web/*` imports).

**M4 — Per-puzzle mutex on the web/service path.** ✅ **DONE** (`4df63e8`) *(deps: M3)* Web actions took
no `_PUZZLE_LOCKS` → dashboard solve/retag could race bang-commands and lose updates. **Delivered:** a
shared per-puzzle async mutex in `bot/core/locks.py` (`puzzle_lock(puzzle_id)` + one `_PUZZLE_LOCKS`
registry used by **both** the `with_puzzle_mutex` bang decorator and the web edge); every
puzzle-mutating web handler (notes, status/priority PATCH, sheets, solve, retag) wraps its fetch+mutate
in the lock. Locking lives at the **edges** — `PuzzleService` stays lock-free because `asyncio.Lock` is
non-reentrant (an edge holding the lock calls the service without deadlock). Create endpoints are not
locked (no existing puzzle to race; single-channel create position-churn is already handled in Discord).

**M5 — `rollups` + on-solve propagation + surfaced failures.** ✅ **DONE** (`ca8c0c3`) *(deps: M3, M4)*
First-class `rollups` record per meta round (migration `002`, `round_id`-keyed) tracking
`last_ok`/`last_error`; refresh now **fails loudly** — a dashboard "sheet stale" badge + warning toast
and a Discord `:warning:` instead of the swallowed `web_refresh_meta` error. Propagation is **inline**
(the planned debounce was dropped as premature at this scale) and serialized by a per-`round_id` rollup
mutex (`bot/core/locks.py`, separate registry from M4). **Failure isolation** across *every* meta-refresh
path (solve, retag, the bang solution edits, `sync_meta`, rename/unsolve/delete) via `SheetRefreshError`
+ `service.refresh_metas`. `!rebuild` (targeted/hunt-wide) + `POST /api/rollups/<round_id>/rebuild` clear
stale sheets. `createDeveloperMetadata` tab pointers are recorded as **M7 substrate**, with the meta
puzzle's `google_page_id` as the trusted render pointer (never dev-metadata alone). `source_mode`/
`edge_type_filter` columns land inert (M6/M7). Spec:
`docs/superpowers/specs/2026-06-22-m5-rollups-design.md`.

**M6 — Additive typed-group columns on `rounds`+`tags`** (resolves the OPEN decision). ✅ **DONE** *(deps: M0, M5)*
`kind`, `status`, nullable `parent_group_id`, nullable `category_id`, `tags.edge_type`; fix `meta_code`
typing; delete the dead `RoundJsonDb.get` (queries `WHERE channel_id` though `RoundData` has none);
cycle-guard the membership writer. ⚠️ Land `category_id` nullable but **don't exercise channel-less
groups yet** — ~12 `get_by_attr(category_id)` lookups assume a category exists; wait for a resolution
path off `ctx.channel.category`. ("Solved section" today is *only* Discord channel position —
`get_solve_divider_position` `:972-978` + the `———solved———` divider channel — which is what `status`
replaces.)

**M7 — Meta-meta + flexible aggregation (Features A + D).** ✅ **DONE** (`28e8abd`; aggregated-answers
read view + copy-to-clipboard follow-on **M7.5** `5cc71b3`) *(deps: M6)* `parent_group_id` containment
+ `edge_type` edges; `source_mode` (round/subtree/explicit; explicit = an ad-hoc group) — apply the
pinned `feeds-meta`-vs-`subtree` rule + the runaround worked example in Part 1; thin command+UI;
**aggregated-answers view + copy-to-clipboard** in the SPA. Also add **`UNIQUE (round_id, puzzle_id)`
on `tags`** (migration after a defensive dedup, replacing the non-unique `tag_index`): membership is
one edge per puzzle/group pair — matches the `commit()` set-difference model and the per-pair
`edge_type` — so the `aggregates-into` writer is a clean `ON DUPLICATE KEY UPDATE` upsert. Doing it in
M7 is information-safe because every existing `tags` row is still the default `feeds-meta` (no
edge_type variation to lose in the dedup); land it before any non-default `edge_type` is written.

**M8 — Minimeta clusters (Feature B).** ✅ **DONE** (mini feature `8ff6549`/`601dd72`/`d08f727`; defect
fixes `feature/m8-minimeta-fixes`; mini-thread solve/move/list polish `8422d2e`) *(deps: M5, M6)*
Minipuzzles = threads under the minimeta + their own `additional_sheets`-style tab (dead
`solution`/`solved` columns activated); puzzle-keyed cluster roll-up onto the minimeta's own sheet.
**Cluster-archive stale-pointer risk is moot** — the roll-up render path resolves its target tab live
every refresh (`puzzles_gsheet.py:601-603`/`715-717`), `rollup.tab_page_id` is M7 substrate only, so a
solved minimeta's roll-up can't dangle (no skip-archive guard needed). 1 channel + (N+1) tabs.
**Open follow-up (small):** the web dashboard mini create/solve/unsolve now refresh the parent
minimeta's pinned list (fixed) — earlier they only updated the sheet, not the Discord pin.

**M9 — Evidence board (Feature C, base).** ✅ **DONE** (M9 series → `0ad872c`) *(deps: M5, M6)* Hunt-wide
evidence board: `!clue`/`!clues` log freeform clues against any puzzle (auto-stamped `source_puzzle`),
accumulating in `evidence_items` (migration `009`), a Google "Evidence" tab (rendered via
`aggregate_to_tab`), and a web `EvidencePanel`; **manual** target-puzzle routing via the web PATCH.
Web POST/PATCH now also re-render the sheet (fixed). **Spec:**
`docs/superpowers/specs/2026-06-23-m9-evidence-board-design.md`. **NOTE — the M9 spec deferred the
capstone half to M9b (below); it is NOT in `0ad872c`.**

**M9b — Capstones / progressive reveal (Feature C, full).** **NOT STARTED** *(deps: M9)* The capstone
scope the original M9 promised but didn't ship: `reveals` edge → dossier tab; "meta matching" — route clues to a
target *and* match against the hunt's metas/answers (today routing is a plain manual dropdown of all
puzzles, no matching); grouped-by-target/suspect roll-up **views** (only the flat evidence tab exists);
the PB10 "Detectives" typed clue store (`suspect`/`attribute`/`assigned_detective`) as an *optional
template*; the three completeness queries. Answer-channel (`feeds-meta`→meta) and evidence-channel
(`reveals`→boards) coexist. **Needs a design pass before build.**

**M10 — Destructive-command safety + bulk-delete pacing.** ✅ **DONE** (`9951408`) *(off critical path;
needs M3)*. Delivered: **confirm-before** (not undo — a deleted sheet/channel isn't recoverable) on
`delete_puzzle`/`delete_round`/`delete_hunt` via a reusable `discord.ui` `ConfirmView` (`bot/cogs/ui.py`)
+ `_confirm_destructive`; the shared `_delete_puzzles` loop is None-guarded + rate-limit/NotFound-tolerant
via `_safe_delete_channel` and surfaces the un-deleted remainder via `_warn_failed_channels` (a half-delete
is resumable, not a crash); orphan cleanup via a shared `_cleanup_orphan_puzzle(hunt, puzzle)` reused by
`web_create_puzzle`, the `web_create_round` rollback (now also drops the nested meta puzzle), and the bang
`!p` path (`_create_puzzle_with_cleanup`). Spec/plan:
`docs/superpowers/specs/2026-06-22-m10-destructive-safety-design.md`. The original scope below is kept for
reference.

**Original M10 scope** *(needs M3)*. Confirm/undo
on `delete_hunt`/`delete_round`/`_delete_puzzles` via `discord.ui` buttons; None-guard
`_delete_puzzles:2588`; pace bulk-delete loops against mid-loop `RateLimited`. **Also: orphan cleanup
on create failure.** Today create safety is ordering-only (sheet-create-then-DB-commit-then-channel),
so a puzzle **channel** create that fails *after* the sheet+DB row commit leaves an orphan (DB row +
Google tab, no channel) with no cleanup; `web_create_round`'s rollback deletes the round row + category
but can still strand the nested meta puzzle's DB row/sheet. No reconciler exists (the DB↔guild reconciler
was deferred at M3/M4). Add targeted orphan cleanup on the puzzle channel-create failure path and complete
the `web_create_round` rollback to also drop the meta puzzle row + sheet.

**M11 — Feeder-as-thread (the channel-quota lever)** *(off critical path; needs M6's nullable
category_id)*. Round of N feeders → 1 channel-create + N thread-creates. Make `cog_before_invoke` +
`activity.py` thread-aware; add `create_puzzle_thread` + a thread branch to `get_or_create_channel`;
reuse `safe_rename` unchanged; archive on solve via `thread.edit(archived=True)`.

### Parallelization / wavefront

The dependency DAG is **front-loaded (quick wins) and back-loaded (the M7/M8/M11 fan-out)** with a
mostly-serial middle. Deps: M1,M2←M0; M3←M1,M2; M4←M3; M5←M3,M4; M6←M0,M5; M7←M6; M8←M5,M6; M9←M5,M6,M8;
M10←M3; M11←M6.

**Serial backbone (can't be parallelized away):** `M0 → (M1 ∥ M2) → M3 → M4 → M5 → M6` — ~6 stages,
each genuinely consuming the prior, with one fork (M1 ∥ M2). Staffing *this* is what shortens the
timeline; parallelizing the leaves only helps once you're past M6.

**What can run concurrently, by wave:**

| When | In parallel |
|---|---|
| **Day one** (need nothing, not even M0) | ✅ **DELIVERED** (`feature/quick-wins` @ `6da1752`): `ErrorBoundary`, defensive notes parsing, prune-deps+README, per-message DB offload, multi-meta drag marker, friendly perm/arg errors, WebSocket auth refresh |
| After **M0** | ✅ **DELIVERED** — **M1 (tests, `917e173`) ∥ M2 (`aggregate_to_tab`, `063132c`)** |
| After **M3** | ✅ **DELIVERED** — **M4 (mutex, `4df63e8`) ∥ M10 (destructive safety, `9951408`)** + audit-log quick win (`f2d97e3`) |
| After **M6** | ✅ **M7 DELIVERED** (`28e8abd` + M7.5 `5cc71b3`) with optimistic-updates quick win (`7502454`); ✅ **M8 DELIVERED** (minimeta clusters); ✅ **M9 evidence board DELIVERED** (`0ad872c`). **Still open: M9b (capstones/reveal — needs design); M11 (feeder-as-thread, deferred)** |

**Practical caveat — DAG-independent ≠ conflict-free.** `bot/cogs/puzzles.py` (2,700 lines) is a
contention magnet (M3 rewrites it; M10 + M7/M8/M9/M11 all add to it). So: the *truly* safe concurrent
work is the frontend / store / Pipfile / `activity.py` quick wins (they barely touch the cog); and
**land M3 cleanly before the fan-out** — once logic lives in `bot/core/`, M7/M8/M9/M11 add there
instead of knife-fighting in the god-cog, turning the post-M6 fan-out from "parallel-but-merge-painful"
into "parallel-and-clean."

### Quick wins — shippable in parallel, no hard dependency

> **✅ 7 of these 9 are DELIVERED on branch `feature/quick-wins` (commit `6da1752`, off `main`)** —
> verified by `py_compile` + the existing `pytest` suite + `tsc --noEmit` (not yet exercised against a
> live DB/Discord). The 2 unmarked items stay deferred behind their noted milestones.

- ✅ **DONE — SPA `ErrorBoundary`** — render throws no longer blank the app; recoverable fallback.
  *(new `frontend/src/components/ErrorBoundary.tsx`, wraps `<App/>` in `main.tsx`.)*
- ✅ **DONE — Friendly permission/argument errors** — `on_command_error` handles `MissingAnyRole`/
  `MissingRole`/`UserInputError`/`CheckFailure` cleanly, ignores `CommandNotFound`, and logs
  unexpected errors server-side instead of dumping a raw traceback.
- ✅ **DONE — Defensive notes parsing** — `json.loads(None)` on a NULL/empty notes column no longer
  crashes the store read (`puzzle_data.import_dict`).
- ✅ **DONE — Prune dead deps / fix manifest / rewrite README** — dropped `gino`/`oauth2client`/
  `google-cloud-datastore`/`gitpython`, added the actually-imported `aiohttp`; fixed the misleading
  postgres `database` default in `config.py`; refreshed the stale README (MySQL + dashboard).
- ✅ **DONE — Move per-message DB writes off the loop** — activity cog enqueues records and a single
  background worker drains them via `asyncio.to_thread` on a **dedicated** DB connection, so a slow/
  reconnecting MySQL no longer stalls the event loop (`activity.py`, `store/__init__.py`).
- ✅ **DONE — Mark multi-meta puzzles on the drag board** — multi-meta feeders are badged and a
  confirm warns before a "move" drop detaches them from their other metas (`DragBoard.tsx`).
- ✅ **DONE — Refresh auth on the activity WebSocket** — membership re-resolved every 60s; a kicked/
  role-changed user is dropped (`api.py`).
- ✅ **DONE — Audit log for web actions** (`f2d97e3`) — `web_audit_log` table + `_audit` on every dashboard mutation.
- ✅ **DONE — Optimistic updates on retag/solve** (`7502454`) — optimistic solve + per-card retag pending (no board blanking).

---

## PART 3 — Improvement catalogue (file:line detail behind the milestones)

58 candidates were generated; these survived adversarial verification. Already-implemented items
(Sheets retry/backoff, deferred renames, cursor closing, narrowed excepts, slash-command prod sync,
read-path pool offload, FK cascades) were filtered out — **do not redo them.**

### Ship now — cheap, high-confidence

| Item | Why | Effort | Where |
|---|---|---|---|
| ✅ **DONE** Friendly permission/argument errors | 30+ role-gated cmds dump raw `MissingAnyRole`/`BadArgument` tracebacks to players | S | `on_command_error` `puzzles.py` *(delivered `feature/quick-wins`)* |
| ✅ **DONE** (review 2026-08) web routes take `puzzle_lock` Web write-actions take the per-puzzle mutex | `!` cmds hold `_PUZZLE_LOCKS`; web `web_*` twins take **no lock** → dashboard solve racing `!s` loses updates | S | `web_*` in `puzzles.py:584-963`, `bot/web/actions.py` |
| ✅ **DONE** Top-level `ErrorBoundary` in the SPA | any render throw blanks the whole app | S | `frontend/src/components/ErrorBoundary.tsx` + `main.tsx` *(delivered `feature/quick-wins`)* |
| ✅ **DONE** Real pytest suite + CI | one 22-line test exists; start with pure units: `build_board`, `hunt_visible`, SQL builder, `web_* vs !` equivalence | L | `tests/`, new `conftest.py`/`pytest.ini` *(delivered M1 `917e173`)* |

### Correctness & reliability

| Item | Why | Effort | Where |
|---|---|---|---|
| ✅ **DONE** (branch `table-rename-heal`, 2026-12-26; not yet on staging) Survive a renamed roll-up Table | **Built 2026-12-26:** when no Table carries the bot's name, a Table is adopted (one `updateTable` of the name, nothing else) only when it is anchored in column A at an expected header row AND its header row starts with the bot's column names for that kind; solver columns after the bot's still match; two Tables that both match are left alone (`AmbiguousTables`, logged). Covers a tab's own Table (the roll-up, a minimeta's, a mini's given-answers Table: `_find_own_table`, used by `_ensure_contribution_table`, `_own_table` and the demote licence `_has_contribution_table`) and the Evidence Table (`reconcile_table(adopt=EVIDENCE_ADOPT)`). Not covered: a puzzle's matching tab's two Tables (`_heal_given_table_names` still reports a hand rename), and a renamed Table that was also moved or had a bot column renamed (read as no Table, as before). Tested against a mocked Sheets only (`tests/test_table_rename_heal.py`); the user guide's "don't rename" passages are still to be updated. **Original entry — User, 2026-11-21.** *(2026-12-04: the Meta Matching Table already heals a rename — `ac968f4a`; the contribution, Evidence and minimeta Tables do not.)* The bot finds its Table purely by name (`select_table` + `contribution_table_name`, `Contributions <page_id>`), and Sheets' Table toolbar pill — more visible now that headers are not frozen — offers Rename. A renamed Table reads as "no Table": the renamed one stops updating, and `_ensure_contribution_table` then re-promotes a compact tab (`_promote_compact(known_tableless=True)`: four more columns inserted at A, header moved again, a second Table added) or tries to add a second Table over the first on a full tab. From code reading, not reproduced. **Direction:** when no Table carries the bot's name, look for one that is recognisably the bot's — anchored in column A at the expected header row(s) with the `CONTRIBUTION_HEADER` column names — and adopt it (rename it back via `updateTable`) before concluding the tab is tableless. Keep it strict: the lone-table fallback was removed on purpose so a solver's own table is never mistaken for the roll-up (see `bot/core/sheet_tables.py` docstring) — position AND header names must both match. Same question for the Unassigned Feeders, Evidence and minimeta Tables. Until built, the user guide says not to rename (added 2026-11-21) | S–M | `select_table` (`bot/core/sheet_tables.py`); `_ensure_contribution_table`, `_own_table_present`, `reconcile_table` (`bot/cogs/puzzles_gsheet.py`); `!reconcile` could report a mismatch |
| ✅ **DONE** (review 2026-08) `!delete_hunt` / `!delete_round` ask to confirm; no undo Confirm/undo on destructive commands | `delete_hunt`/`delete_round` wipe channels + Google sheets irreversibly behind only a role gate | M | `puzzles.py:2558/2602/2629` |
| ✅ **DONE** (review 2026-08) delete path rewritten as `full_delete_puzzles` / `service.delete_round` `_delete_puzzles` None-guard | crashes on an already-missing channel, aborting a hunt-delete halfway | S | `puzzles.py:2588` |
| ✅ **DONE** Move per-message DB writes off the loop | activity writer fires sync on **every** message on the single shared MySQL conn; slow/reconnecting DB stalls the whole bot | M (high impact) | `bot/cogs/activity.py`, `bot/store/__init__.py` *(queue + worker + dedicated conn; delivered `feature/quick-wins`)* |
| ✅ **DONE** (review 2026-08, M27) `SheetRefreshError` reports a stale sheet Surface sheet-refresh failures | dashboard shows success while sheet is stale | M | `web_refresh_meta` `puzzles.py:605` |
| ✅ **DONE** (dc4805e removed `max_ratelimit_timeout`; delete loop catches `RateLimited`) Pace/guard bulk channel delete loops | a `delete_hunt` mid-loop `RateLimited` (max_ratelimit_timeout=60) leaves a half-deleted hunt | S | `_delete_puzzles`/`_delete_round_category` |

### Foundation & maintainability

| Item | Why | Effort | Where |
|---|---|---|---|
| ✅ **DONE** Base schema + migration runner | **no `CREATE TABLE` for core tables in the repo**; lone migration is gitignored — a clone can't stand up a DB. (= Structural Phase 0.) | M (high impact) | `migrate.py`, `migrations/`, README *(delivered M0 `7453661`)* |
| ✅ **DONE** (M3) bang and web share `bot/core/puzzle_service.py` Kill the `web_*` duplication (= M3) | 11 hand-synced ctx-free twins with "keep in sync" comments — **already diverged** (`web_solve_puzzle` posts a different embed and *swallows* sheet errors where `_solve_impl` raises). Extract a ctx-free `bot/core/` service layer | L (high impact) | `puzzles.py:584-963` vs the `_impl` methods |
| ✅ **DONE** `bot/core/constants.py` Centralise shared constants | `ADMIN_ROLES`/`STATUSES` defined in both cog and `web/auth.py`/`web/actions.py` — a security gate that can drift | S | `puzzles.py:26-27,80-81` vs `web/*` |
| ✅ **DONE** Prune dead deps / fix manifest | `gino`,`oauth2client`,`google-cloud-datastore`,`gitpython` unused; `aiohttp` imported but absent from Pipfile; postgres default in `config.py` | S | `Pipfile`, `bot/utils/config.py` *(delivered `feature/quick-wins`)* |
| ✅ **DONE** Rewrite stale README | still describes JSON-file/Postgres storage; bot is all-MySQL | S | `README.md` *(delivered `feature/quick-wins`)* |
| ✅ **DONE** Defensive `import_dict`/notes parsing | `json.loads(None)` on a NULL notes column crashes store-layer reads (dashboard already guards) | S | `puzzle_data.py` *(delivered `feature/quick-wins`)* |
| ✅ **DONE** (branch `voice`, 2026-11-08) Voice channels: finish or delete | Finished — hunt voice channel, `!voice`/`!vc`, per-hunt auto voice, post-solve and admin clean-up with warn-and-move, dashboard presence; spec `docs/superpowers/specs/2026-11-08-puzzle-voice-design.md`. Known debt: voice categories are found by name (same-named hunts in one server would share them). Was: half-wired (recorded 2026-11-07). `discord_channels.get_or_create_channel` can create voice channels, but the `guilds.discord_use_voice_channels` toggle is never consulted and `puzzles.voice_channel_id` is never populated. Either wire it up or delete the creation code, the toggle and both columns. **Decision pending.** | S–M | `bot/core/discord_channels.py`, `bot/store/puzzle_data.py`, `bot/store/puzzle_settings.py` |
| ✅ **DONE** (branch `split-reconcile`, 2026-12-26: `!reconcile [apply [orphans]] [discord\|sheets]`, the word in any position; slash option `part`; dashboard Both / Discord only / Sheets only selector sending `part` beside `mode`; `PuzzleService.reconcile(..., part=)` and `delete_orphans(..., part=)`. Check before building: no Sheets step reads a channel or anything else the Discord step writes, and no Discord step reads a sheet, so the halves are independent) Split reconcile: Discord only / Sheets only | **User, 2026-11-14.** `!reconcile` and the dashboard Reconcile panel always do both halves, so a Discord-only repair spends Sheets quota (the tab snapshot, every roll-up, the Unassigned Feeders rebuild, Feeds lines; see the 60/min quota hit at hunt start) and a Sheets-only repair walks every channel and risks Discord rate limits. Add a scope: `discord`, `sheets` or `all` (the default, so today's behaviour is unchanged). The service seam already divides cleanly: `PuzzleService.reconcile` runs `_reconcile_channel` then `_reconcile_tabs`/`_reconcile_own_file` per puzzle; the `round_category_broken` check and `_collect_orphan_channels` are Discord; the tab/file snapshot pre-fetch, the apply-step refreshes (`refresh_targets`, `refresh_minimeta`, `refresh_unassigned`, `refresh_header_links`) and `_collect_orphan_tabs` are Sheets. `ReconcileReport` already keeps `orphan_channels` and `orphan_tabs` apart, so `delete_orphans` only needs to respect the same scope. **Check before building:** whether any Sheets step reads something the Discord step writes in the same run (e.g. a recreated channel id) — if so, a Sheets-only run must not depend on it. **Open question:** the bang syntax — `!reconcile` today is positional `[mode] [scope]` with `scope` meaning `orphans`, and it is a hybrid command, so a leading `discord`/`sheets` word changes the slash command's parameters too; a named `part:` option may read better. Dashboard parity: a Discord / Sheets / Both selector on the Reconcile panel, sent as a query param beside `mode`. Tests: the existing `tests/test_reconcile.py` call-order tests (`_run_reconcile_with_links`, `_run_reconcile_matching`) extend naturally to assert each scope skips the other half | S–M | `bot/core/puzzle_service.py` (`reconcile`, `delete_orphans`), `bot/cogs/puzzles.py` (`!reconcile`), `bot/web/actions.py` (`/hunts/<uid>/reconcile`), `frontend/src/components/ReconcilePanel.tsx`, `frontend/src/api.ts` (`useReconcile`) |
| ✅ **DONE** (2026-11-26, migration 058, test + live) Drop the dead columns (step 2) | Step 1 shipped 2026-11-07: the code no longer reads or writes `channel_activity.last_author_id`, `guilds.drive_resources_id` or `hunts.layout_mode`, and migration 057 gave `last_author_id` a default so inserts without it succeed. **Step 2:** once that code is live on BOTH instances, one migration drops all three columns (branch `drop-dead-columns` holds it, ready). Not before: in the migrate → restart window the old process still writes them. `guilds.drive_parent_id` is NOT dead — files mode creates hunt folders under it. | S | `migrations/` |

### Dashboard / UX

| Item | Why | Effort | Where |
|---|---|---|---|
| Priority following, "Solved" priority, and By group order | **On test since 2027-01-01 (migration 098; next free 099); hand test `docs/hand-tests/2027-01-01-priority.md` under way; not live. Spec `docs/superpowers/specs/2027-01-01-priority-follows-design.md`, which wins over this summary.** **Fact: priority means how much we need the answer, not how hard or appealing the puzzle is.** **(1)** A feeder has the higher of its own priority and that of the open metapuzzles it feeds, chains included (metameta, its metas, their feeders). It can be raised above its meta but not set below it: a hand-set Low goes up when its meta does. Feeding only solved metas makes it Low, as now, and unsolving the meta undoes that. **(2)** A solved or backsolved puzzle shows priority "Solved", always the lowest, never picked by hand; unsolving brings the old priority back. **(3)** A group with a target shows its target's priority (one thing, changed from either); a plain group has its own, Medium to start, which its unsolved puzzles follow. **(4)** By group: unsolved groups by priority, then kind (runaround, metameta, meta, capstone, plain), then creation; then Unassigned and Feeds Nothing; then solved groups. Arrange keeps Unassigned far left. Arranging groups by hand waits until after MIT. **(5)** A puzzle that *informs* a capstone follows its priority only if that capstone is the only group it is tagged to; tagged to any other group as well, the capstone does not affect it. **(6)** (user, 2027-01-01) A puzzle or plain group nobody has set follows what it feeds down as well as up: Plum Meta set to Low takes its untouched feeders to Low, and one set to Medium by hand stays Medium. **(7)** (user, 2027-01-01) A plain group nobody has set does not keep a puzzle needed: Bad Leads, in a plain group at Medium and feeding only a solved meta, is Low, unless someone raised that group above Medium. | M | `bot/core/puzzle_service.py` (`_no_longer_needed`, `_lower_feeders`), `bot/web/data.py` (`build_board`), `frontend/src/lib/puzzleSort.ts`, `HuntBoard.tsx` |
| A general chat for every group, and a link per group | **General chat: on test since 2026-12-31 (migration 095), hand test `docs/hand-tests/2026-12-31-general-chats.md` all passed 2027-01-01; not live. Link per group: the server part is on test since 2027-01-01 (migrations 096 and 097), hand test `docs/hand-tests/2027-01-01-group-links.md` all passed 2027-01-01; not live; nothing on screen uses it until extension 1.9.** **Design approved 2026-12-31, wanted before MIT; built first. Spec `docs/superpowers/specs/2026-12-31-general-chat-every-group-design.md`, which wins over this summary.** **Rule: every group with its own category has a general chat.** Making a Metapuzzle, Round, Capstone or Runaround makes the chat and the target's channel. Change type to a target type leaves the chat alone, and offers a kept puzzle with the group's name as the target, else makes a new one with its own channel; changing back leaves the chat too. Changing to a plain Group always asks: keep the puzzle (default) or delete it. Existing groups in active hunts get a chat through `!reconcile`; archived hunts are left alone. A meta made in place in another group's category gets none until it is extracted. The chat's channel id is stored (`tag_group.chat_channel_id`) and mirrored for the extension. **Link:** each group can have its own, apart from its target's; that page shows the general chat, even when it is also a puzzle's page. See `docs/superpowers/specs/2026-12-31-extension-1-9-design.md`. | M | `bot/core/puzzle_service.py`, `bot/core/group_chat.py`, `bot/cogs/bridge.py` |
| Extension 1.9: linking pages, group pages, Reference icon | **Built 2027-01-01, on `staging`; hand test `docs/hand-tests/2027-01-01-extension-1-9.md` not run; not in the stores.** Spec `docs/superpowers/specs/2026-12-31-extension-1-9-design.md`. | M | `extension/src/`, `bot/web/api.py` |
| Extension: a group's page that keeps showing an old chat (for the next release, 1.9.1 or 1.10) | **User, 2027-01-01: fix both when there is an extension release anyway; not worth one on their own.** From the review of the 2027-01-01 release. (1) A tab opened or linked as a group's page goes on showing that group's chat after a teammate removes or moves the link: `rememberedTarget` falls back to the tab's stored group when the key table has none for the page. Once a fresh table has come from the server, that fallback should give way to it; the AGENTS.md line that allows it ("Group links and the Reference tab") changes with it. (2) A group folded while its page is open: `lookupTarget` answers from its cache as long as the group id is the same, so the panel stays on the deleted chat and a post is refused ("You don't have access to this channel"). Ask the server again after a board change. | S | `extension/src/background.js`, `AGENTS.md` |
| Helper access + spoiler-free board | **FIRST SLICE BUILT 2026-12-26** (team role, archive, delete on the **Hunt admin** page (called Helping until 2026-12-27); root for every hunt and, since 2026-12-27, admins on the hunt's server or its hub; `docs/superpowers/specs/2026-12-26-root-helping-page-design.md`, `docs/superpowers/specs/2026-12-27-hunt-admin-access-design.md`); the rest is unbuilt. **User, 2026-11-30.** Let people with standing to fix a hunt — but not on its team — help from the dashboard without being spoiled. Today an active hunt is visible only to holders of its team role, mods included, so a non-playing mod can't see it at all. **Helpers:** root (bot operator, `web.root_user_ids`) on every server; hub mods on their hub's multi-team team servers; server mods without the team role on their own server. **Hunt settings:** always available to helpers; a non-team helper's change is posted to the hunt's admin channel. **Spoiler-free board:** only when the team switches on per-hunt sharing (off by default; the switch is team-only, read-only to helpers); shows structure, names, solved/unsolved and activity; withholds answers, sheet links, relayed chat and all extension features, enforced server-side by a separate redacted endpoint. **UI:** a separate Helping page; the main hunt list is unchanged. **Constraint (2026-12-02):** helper standing must never feed `hunt_visible` — helper screens are separate routes, and `/api/page-keys` + chat stay team-role only (cross-team page matching depends on it). Decisions so far and open questions: `docs/superpowers/specs/2026-11-30-helper-access-design-notes.md`; brainstorm the open points before planning. Builds on load monitoring's root identity | M–L | new helper routes beside `bot/web/load.py`; redacted board builder beside `bot/web/data.py`; per-hunt sharing flag (migration); settings routes in `bot/web/actions.py`; new SPA Helping page |
| Same puzzle name in different groups | **User, 2026-12-03.** Some hunts reuse a puzzle name across rounds (the OoT hunt has a "Dungeon Map" in several dungeons); today the hunt-wide name check refuses the second, so teams suffix by hand ("Dungeon Map (Forest)"). **Rule:** a name may repeat in a hunt when the puzzles are in different groups; a repeat in the same group, or two with no group, is still refused (keeping the case/accent-insensitive match). **Display:** where names appear out of their group (search, the extension's list, Unassigned), a shared name shows its group, e.g. "Dungeon Map · Fire Temple"; the board needs nothing. **Multi-team URL sharing** (`find_top_level_by_name`, the one code path that treats the name as identity) matches on name + group name and shares nothing if that is still ambiguous, never guessing. Nothing else depends on uniqueness: channel clashes already take the Accept/Cancel `-N` prompt and sheet tabs already uniquify. **Open before planning:** (1) a puzzle tagged into two groups — does it block the name in both? (2) a repeat created before it is placed in a group — refuse until the first is placed, or allow two unplaced twins for a while? | M | `check_duplicates_in_hunt` in `bot/store/mysqldb.py` and its callers (`bot/cogs/puzzles.py`, `bot/web/actions.py`, `bot/core/puzzle_service.py`); `find_top_level_by_name` / `_shared_url_for` in `bot/core/puzzle_service.py`; name labels in the SPA and extension |
| Collaborative logic-puzzle grids (penpa-edit) in the dashboard | **User, 2026-12-10: "Google Sheets are trash for grid logic."** Teammates solve a hunt's grid logic puzzle together in a shared [penpa-edit](https://github.com/swaroopg92/penpa-edit) grid (MIT; client-side vanilla JS/jQuery, ~50k lines), seeing each other's marks live. **Facts (user):** transcribing the clues from the image/PDF is a solo job; solving is everyone at once. **Decided:** approach **A** — vendor an *unmodified* pinned copy of penpa plus our own sync script, opened in an iframe from the dashboard (penpa keeps one global `pu`, so one grid per iframe); edits relayed over our Quart websocket, one channel per grid; latest state stored server-side (new table) for late joiners and next-day reopening. Several named grids per puzzle (multi-grid hunt puzzles are common); last change to a cell wins; undo is shared (an undo is just another edit). Proposed, not yet confirmed: the setter's clue edits stream live so others can watch/spot misreads; solvers can't change clues (problem layer `pu_q` vs solution layer `pu_a`). **Spike (2026-12-10, throwaway; code kept in `docs/superpowers/spikes/2026-12-10-penpa-sync/`):** a ~190-line bridge diffing the four state layers (`pu_q`, `pu_q_col`, `pu_a`, `pu_a_col`, skipping `command_*` undo stacks) every 100 ms and applying remote ops then `pu.redraw()`, plus a ~60-line Quart relay; a structural change (new grid / resize / grid type) sends a `pu.maketext()` base URL that peers `load()`. Verified in headless browsers: clues, shading, lines, undo, concurrent edits, late joiner, regrid to 30×30, 3,000 marks (diff 2.5 ms), hex grid; no page errors; user tested by hand and recorded it working. Not yet tested: pencil marks/candidates, thermos/arrows/killer cages (stored as whole arrays), puzz.link import, phone, US latency. **Considered, not chosen:** (B) a real fork wiring sync into `record()`/undo/redo in `class_p.js` — permanent fork of a 13.8k-line file for nothing the spike needed; (C1) hosted sync service (Firebase/Liveblocks) — edge servers would help US latency, but new account/keys/auth bridging and hunt data off-site; (C2) Yjs CRDT — offline merge and per-person undo, but hand-bundling into a build-less app, a Python port server-side and replacing penpa's Ctrl+Z. C stays the upgrade path if shared undo annoys people (C2) or US teammates find it sluggish (C1); A doesn't block it. **Next:** design doc (brainstorm → spec) then plan. | M | vendored `penpa/` static + sync script; `bot/web/api.py` (grid websocket, next to `/ws/activity`), new grids table + migration, `frontend/src/` (puzzle Grids list + iframe panel) |
| ✅ **DONE** (2026-11-30, live `cfadd6b3`) Load monitoring | **User, 2026-11-30.** Per-hunt and per-server counts of Google calls (429s, retry time), DB queries and connections, Discord REST requests, dashboard requests and activity, exposed to Prometheus on the Plesk box; root-only Load page with limit lines; storage panels (disk, DB size, file store) on test 2026-12-03. Spec `docs/superpowers/specs/2026-11-30-load-monitoring-design.md`; install `ops/monitoring/INSTALL.md`. **Pending:** time a 30-day view against the 5 s timeout once history exists; read the next big multi-team launch's Google peak (feeds the 2027-04-01 quota decision); draw the time axis across the selected range, not just the data received | — | `bot/core/metrics.py`, `bot/core/usage.py`, `bot/core/storage_usage.py`, `bot/web/load.py`, `bot/web/load_queries.py`, `frontend/src/pages/Load.tsx` |
| ✅ **DONE** (2026-11-29) User guide: list group types in the option order Metapuzzle, Group, Capstone, Runaround, Round | **User, 2026-11-29.** Every option list (dashboard New Group — default now Metapuzzle — the change-type menu, make-target, `!create_meta` types) was reordered to this order with Round demoted to last (multiple-answers stage 3 follow-ups). The user guide should present them in the same order. Prose elsewhere unchanged. Another worker owns `docs/user-guide.md` — pick this up there. | XS | `docs/user-guide.md` |
| Evidence in Discord: image links, pinned clues, evidence posted to its source puzzle | **User, 2026-11-26.** Three linked asks, so the Discord channels carry the evidence the dashboard holds: **(1) Image links:** an image added as evidence (`!clue` with an attachment, a pasted screenshot on the Evidence view, a canvas region) gets a link in Discord that opens it straight in the dashboard's image editor (`MarkupModal`), the way extra sheets show in the puzzle's pinned info. Needs a deep link the dashboard does not have yet: `/hunts/:uid` takes no URL parameters today, so something like `?evidence=<id>&markup=1` that opens the Evidence view on that item with the editor open. **(2) Pin `!clue`:** today it only replies "Clue logged" (`clue`, `bot/cogs/puzzles.py`). Pin a message carrying the clue's text (and image link) in the channel it was logged from. **(3) Evidence added on the dashboard:** write it to Discord too and pin it, in the SOURCE puzzle's channel; the target (the capstone) already gathers it in its wrap-up / roll-up (`log_clues` routes a clue to the source's sole informs target). **Decided (user, 2026-11-26):** ONE pinned "Evidence" message per channel, kept edited (Discord allows only 50 pins a channel): a second `!clue` (or dashboard item) is appended to it, not posted and pinned anew. Edits, re-targeting and (more often) deletion on the dashboard flow through to that message by the same route — re-render the channel's Evidence message from its evidence rows, so the message is derived, never patched; store the pinned message id per channel. Clues with no source puzzle go to the hunt's general channel, same one-pin model. Access is not a concern: anyone who can see the channel is on the team and can open the dashboard link. **Still open:** a channel's evidence can outgrow one message (2000 characters, or an embed's limits) — continue into a second pinned message, or truncate with a link to the Evidence view | M | `bot/cogs/puzzles.py` (`clue`, `clues`), `bot/core/puzzle_service.py` (`log_clues`), evidence web routes in `bot/web/actions.py`, `bot/core/notifier.py`, `frontend` (`HuntBoard` URL params, `EvidencePanel`, `MarkupModal`), a migration for the message id |
| ✅ **DONE** Aggregated answers view + copy-to-clipboard (`5cc71b3`, M7.5) | directly serves the meta-meta goal; mostly pure frontend (`build_board` already groups feeders) | S | new SPA tab; `bot/web/data.py:224` |
| ✅ **DONE** Mark multi-meta puzzles on the drag board | a plain drag calls `tags.clear()` and silently detaches the puzzle from its *other* metas, no warning | S | `DragBoard.tsx` (badge + confirm), `web_move_to_meta` `puzzles.py` *(delivered `feature/quick-wins`)* |
| ✅ **DONE** Optimistic updates on retag/solve (`7502454`) | retag blanks the whole board with a loading overlay for the full rate-limited Discord write | M | `frontend/src/api.ts`, `DragBoard.tsx:202` |
| ✅ **DONE** Live board push on web mutations (`897bcfb`; Phase B bang-command coverage deferred to post-M3.5) | the SPA only polls the board every 30s (`useHunt` `refetchInterval: 30_000`); a solve/retag/create done **on the bot** (or by another admin) isn't reflected until the next poll. Phase A: board-invalidation event emitted on every web mutation → SPA refetches immediately. Phase B (deferred): emit from `PuzzleService` for bang-command coverage — coordinate with M3.5 | M | `bot/web/events.py` + `actions.py` (emit), `frontend/src/hooks/useActivityFeed.ts` + `api.ts` (invalidate `["hunt", uid]`) |
| ✅ **DONE** Sheet-count badge on the sheets icon (`7e0ee59`) | the sheets icon doesn't show how many additional sheets a puzzle has; wrap it in a Mantine `<Indicator label={…} disabled={count===0}>` exactly like the notes icon already does (`PuzzleTable.tsx:217`, `p.notes.length`) for at-a-glance visibility without opening the puzzle. Pure frontend — `puzzle.additional_sheets` is already in the board payload | S | `frontend/src/components/PuzzleLinks.tsx` (sheets icon, mirror the notes `Indicator`); data already via `bot/web/data.py` |
| ✅ **DONE** Audit log for web actions (`f2d97e3`) | web solves/creates run as the single bot identity, no record of which human acted | S | `bot/web/actions.py` |
| ✅ **DONE** Refresh auth on the activity WebSocket | membership resolved once at connect; a kicked user keeps streaming until disconnect | S | `bot/web/api.py` *(re-resolves every 60s; delivered `feature/quick-wins`)* |
| `!p A, B, C` creates each | **User, 2026-12-13. IDEA ONLY, NOTHING BUILT.** **Ruled later the same day:** wanted for puzzles, groups and minis ("as they are just puzzles"); a list is ALWAYS shown back and confirmed before anything is created (user: "Confirm the list definitely"). Sized again at M: share the list handling, wire minis and puzzles first, groups last (up to five channels each, organiser-only); `!hunt`, `!add_sheet`, `!clue`, `!note` get no list. All of it then ruled and written down: `docs/superpowers/specs/2026-12-13-name-lists-design.md`. **Stage 1 built 2026-12-13 on branch `name-lists`** (`!p` and `!add_mini`, not pushed; hand-test under "Name lists, stage 1" below); stage 2 (groups) and stage 3 (dashboard multi-line box) not started. Original note: Today `!p` takes ONE name (the whole rest of the line, `puzzle(self, ctx, *, arg)`), so a hunt-start list is typed one puzzle at a time. **Cost: M, not a loop over `_create_puzzle_in_group`.** (1) Names can contain commas ("Hello, World"), so a plain split mis-cuts them; needs a rule (split only when asked, an escape, or a confirm that shows the parsed list). (2) Both prompts are per-name today: the duplicate-name refusal and the channel-name-clash Accept/Cancel (`_confirm_channel_suffix`) would become one per name, or one for the batch, and that is a decision. (3) The "new mini or puzzle in the group?" prompt in a mini's thread (`_ask_mini_or_puzzle`) would be asked once for all, and "all minis" vs "all puzzles" is the only answer it can give. (4) What happens when the third of five fails (sheet error, no free channel, a clash declined): stop, or carry on and report which were made? Needs a summary reply; creates are not undoable. (5) Each puzzle makes a sheet: five at once at hunt start meets the Sheets quota (300/min on the current Workspace tier, one service account for all teams), so run them one after another rather than in parallel. (6) Dashboard parity: the dashboard has NO bulk add (`POST /hunts/<uid>/puzzles` takes one `name`), so a bang-only list breaks the every-bang-has-a-dashboard-twin rule; the twin would be a multi-line add box. What is reusable: `hunt_create_lock` per puzzle already serialises check+create, and `check_available_space(ctx, n)` already takes a count. No existing command takes a name list. | M | `bot/cogs/puzzles.py` (`puzzle`, `_create_puzzle_in_group`, `_ask_mini_or_puzzle`), `bot/web/actions.py` (`create_puzzle`), `frontend` add-puzzle dialog |

### Ideas borrowed from Jolly Roger (2026-10-16)

[Jolly Roger](https://github.com/deathandmayhem/jolly-roger) (Death and Mayhem's hunt tool) overlaps
heavily with this bot; its main difference is self-hosted per-puzzle chat + WebRTC audio, which we
deliberately leave to Discord. Checked against its code (shallow clone, head `cd3446a`): it creates a
**Google Sheet per puzzle** in a **folder per hunt** by copying one template, but never writes cell
values — no meta roll-ups, contribution tables or evidence tabs, which stay ours. Candidates, in
rough order of value:

| Item | Why | Effort | Where |
|---|---|---|---|
| ✅ **DONE** (files mode, live 2026-11-01) Per-puzzle spreadsheets (per-hunt option) | Faster sheets for solvers, fewer "busy spreadsheet" 500s, and solve/unsolve becomes one Drive folder move that keeps the file id (kills the page-id-changes-on-move bug class: H3, M19, migrations 045/046). **Spiked 2026-10-16:** the service account has its own 15 GB quota (331 MB used); copying the hunt template into a folder works and keeps all 105 named functions (none reference a tab, so trimming tabs is safe); copy ≈ 2.4–3.0 s back-to-back regardless of template size (trimming to REFERENCE only saved ~0.05 s), occasional cold-start spikes to ~12 s; trim + header in ONE batchUpdate (0.8 s); move to a Solved subfolder is one Drive call (1.3 s). Folder is storage only — the summary sheet/dashboard is the index (Drive has no custom sort). **Placement of the hunt-wide tabs (user, 2026-10-26):** decide where Unassigned Feeders and Evidence live in file mode — probably one central **switchboard spreadsheet per hunt** holding both, plus an index of every puzzle linking to its file (the natural successor to today's hunt spreadsheet; `hunts.evidence_sheet_page_id` / `unassigned_sheet_page_id` keep pointing at tabs in it). Set `importFunctionsExternalUrlAccessAllowed` on each copy (Jolly Roger does) so `IMAGE()`-based functions like `COUNTRY_FLAG` don't prompt per file | L | **Phase 0 prerequisite:** replace the global `_execute_lock` (`bot/utils/gsheets.py:36`) with a per-thread `Http`, or one 2.5 s copy stalls every hunt's Sheets calls. **Phase 1:** a "where does this puzzle's sheet live" seam replacing the request-scoped single spreadsheet (`set_spreadsheet_id`, `puzzles_gsheet.py`; `google_page_id` 90 refs / 7 files, `solved_sheet_id` 45 refs / 7 files) — surface as a structure change before building. Then create/solve/unsolve, minis + extras as tabs inside their puzzle's file, sheet links (`bot/web/api.py:34`), `!reconcile`. Beware the per-hunt-mode rot the forum layout shows — plan for files to become the default |
| ✅ **DONE** (whole-life sparkline, migration 052, live 2026-11-02) Activity indicators on the dashboard | Viewer/message activity per puzzle ("hot"/"quiet") so people find where help is needed; Jolly Roger shows viewer counts + sparklines. Its sheet activity comes from the **Drive Activity API** polled server-side every ~5 s for everything under its Drive root (`gdriveActivityFetcher.ts`) — which reports edits per FILE, so it only works because each puzzle is its own file. With our tabs, start from Discord chat activity (already recorded); per-tab sheet edits would need an installable Apps Script `onEdit` trigger in the hunt template (authorised once per hunt; verify it fires for every editor). With per-puzzle files, mirror Jolly Roger — first verify Drive Activity works for our service account (they use a real user's credential) and whether anyone-with-link editors show up as known or anonymous actors | M | data already recorded by `MySQLChannelActivityDb` (`bot/store/mysqldb.py`) via `bot/cogs/activity.py`; mostly SPA work (`frontend/src/components/PuzzleTable.tsx`) plus a board-payload field in `bot/web/data.py` |
| ✅ **DONE** (`76edc58`, staging) Announce feeder solves in the meta's channel | When a puzzle is solved, post "<feeder> solved: ANSWER" in the Discord channel of every target it feeds/informs, so meta solvers see answers arrive without watching the board. Jolly Roger does this into its per-meta chat (`ChatHooks.onPuzzleSolved`). Mind the dual solve entrypoints (bang + web) — post from the shared service seam, not one cog path | S | `PuzzleService.solve` (`bot/core/puzzle_service.py`), which already walks the feeder's targets to refresh roll-ups; post via the notifier so web solves announce too |
| ✅ **DONE** (Puzzle Chat, on both stores; 1.5.0 current) Puzzle chat beside the sheet (browser extension) | The thing Jolly Roger's split puzzle page does well — you can't ignore the chat while on the sheet — without iframing Google Sheets (its `DocumentDisplay.tsx` is mostly focus-steal and iOS Safari workarounds). A desktop Chrome/Edge extension: on a puzzle sheet it reads spreadsheet id + gid from the URL, asks our API which puzzle/channel that is, and shows a collapsible overlay panel (Shadow DOM, independent of Sheets' own DOM) with the channel's messages and an unread badge; replies are posted to Discord via a webhook under the sender's name/avatar. Rides the dashboard login session. Desktop only — mobile stays Discord app + Sheets app. Rejected alternative: an Apps Script sidebar (per-file authorisation for a bound script, or a Marketplace add-on to maintain; polling only; must be reopened each time). Pairs with "who's working on this puzzle" (see Bookmarks). **Also: open a puzzle as a tab group** — a dashboard "Work on this" button messages the extension, which opens the puzzle page, its sheet and its Discord channel (`discord.com/channels/…`, already built in `bot/web/data.py:337`) and groups them named after the puzzle (`chrome.tabs.group` + `chrome.tabGroups.update`, extension-only — a plain page can't group tabs, and the pop-up blocker usually lets one click open only one tab). A second click focuses the existing group; on solve the group can collapse/close; a per-user option uses the `discord://` app link instead of a Discord tab. Chrome/Edge; Firefox tab-group API support unverified. Without the extension the button falls back to opening the sheet. **Layout:** put the sheet and the Discord tab in a native Chrome **Split View** (`tabs.createSplit([sheetTabId, discordTabId])`, Chrome 155+, no permission needed — [announced 2026-09-16](https://developer.chrome.com/blog/split-view-api-extensions)); the user drags the divider (no API for pane widths). Split View is two tabs only, and the two must be adjacent and share window + tab group — so the puzzle page stays a third tab in the group. **Also: switch to an already-open sheet instead of duplicating it** (user, 2026-11-01) — clicking a link to a puzzle's sheet (a roll-up table's name link, the dashboard, Discord) opens a new tab even when that sheet is already open. The extension watches new tabs (`chrome.tabs.onCreated`/`webNavigation.onBeforeNavigate`, needs the `tabs` permission), matches on the **spreadsheet id** not the whole URL (the `#gid=…`/`/edit` tail differs between links), and if another tab has that spreadsheet open it focuses that tab (and its window/tab group), switches it to the link's gid if one was given, and closes the new tab. Check during the build whether Sheets routes cell links through a `google.com/url?q=` redirect — if so, match on the final URL. Chrome has no built-in for this; generic "duplicate tab" extensions compare whole URLs, so the gid tail defeats them. Optional for big screens: tile a separate puzzle-page window beside the split window (`chrome.windows` positioning; screen-size dependent). With a split, the chat overlay panel matters mainly for older Chrome / other browsers and Discord-app users | M | most of the read side exists: messages captured in `messages` (`MySQLMessageDb`), `/api/channels/<id>/messages` (`bot/web/api.py`), `ChatViewer.tsx`. New: sheet→puzzle lookup route, a post-message route (webhook send, as `hunt_archive` already does), live feed via `/ws/activity` (confirm it carries messages) or polling; new `extension/` package |
| ✅ **DONE** (released by extension 1.5.0) Extension: reuse the hunt spreadsheet's tab (Reference, Meta Matching) | **BUILT 2026-11-29 on staging (extension, next release).** **User, 2026-11-29**, while testing multiple answers stage 4: clicking a link to the hunt's own spreadsheet — the **Reference** tab, the **Meta Matching** tab (switchboard) — opens a new tab every time, so solvers pile up copies. Tab reuse exists only for files-mode **puzzle** sheets: `maybeReuse` (`extension/src/background.js`) acts on registry entries with `sheet_mode === "files"`, and the hunt spreadsheet is never registered because the by-sheet lookup finds no puzzle for it. **Want:** a link to a hunt's spreadsheet focuses the tab already showing it (any gid), switches it to the link's gid (Reference vs Meta Matching), and closes the new tab, like files-mode puzzle reuse. **Needs:** the lookup (or a sibling route) to recognise a hunt's own spreadsheet id and return the hunt, and a registry entry kind for it (like `lookupHunt`'s board entries, which the sheet-only paths skip). **Care:** in tabs mode the hunt spreadsheet IS every puzzle's spreadsheet, so reuse there must not fold a puzzle tab into the Reference tab — match on spreadsheet id AND a hunt-tab gid (Reference / Meta Matching / Evidence page ids), or limit it to files mode first. Version-gate any new API field for older extension copies | S–M | `extension/src/background.js` (`maybeReuse`, `lookup`), `extension/src/lib/registry.js` (`reuseTarget`, `findFilesTab`), `/api/puzzles/by-sheet` (`bot/web/api.py`); hunt page ids: `hunts.matching_sheet_page_id`, the Reference/Evidence page ids |
| Extension: talk to several bot servers at once | **User, 2026-11-16.** The plan is to split hosting — QD only on quarantinedecrypters.com, a live bot on puzzbot.com (personal hunts) and test on test.puzzbot.com — and one extension must cover them all. Today it assumes ONE server: a single `dashboardOrigin` (sync storage) read by `getOrigin()` (`extension/src/api.js`) behind every request, the one websocket, and the dashboard content script. **Already fine:** `optional_host_permissions` is `https://*/*` (each server granted from the options page, so no new permission warnings for the store update); login rides each dashboard's own cookie; unread/notifications key on Discord channel ids, unique across servers. **Changes:** options become a list of servers (the existing setting migrates in as the first, so nothing changes for current users); each registry entry records its server and every request for that tab goes there; puzzle ids are only unique per server, so `registry.update(puzzleId)` (`extension/src/lib/registry.js`) keys on server + id; one websocket per server with an open puzzle tab; the dashboard script is registered on every listed server and `validateAction` accepts any of them; login notices name the server. **Which server owns a sheet, in order:** (1) **where it was opened from** — the dashboard button's sender (`handleDashboardAction` already checks it), or the new tab's `openerTabId` when that is a dashboard tab (its address) or a sheet tab already known (roll-up name links inherit it); (2) **a marker in bot-written links** — each server adds e.g. a `pb=` parameter naming itself to the sheet links it writes (Discord info message, sheet Feeds header line, roll-up name links); (3) **memory** — spreadsheet id → server, stored once learned, so the same sheet later opened from Discord or restored after a browser restart (`scanOpenTabs`, no opener) needs no lookup; (4) **ask every server** (`/api/puzzles/by-sheet`, first hit wins in list order) — only for hand-pasted links, bookmarks, history. Not logged in to one server must not block a hit on another; show the login notice only when nothing matched. **Check before building:** that Sheets loads a link with an extra parameter normally and the extension still sees it on the tab before Google rewrites the address; and whether test's database is ever a copy of live's — if so both answer for the same sheets, which (1)–(3) mostly settle and (4) settles by list order. **Timing (user, 2026-11-16):** not part of extension 1.1 — bigger than first thought; build it alongside the hosting split, since that split is what creates the extra servers | M | `extension/src/api.js`, `extension/src/background.js`, `extension/src/lib/registry.js`, `extension/src/lib/origin.js`, `extension/src/options.js`; server: the sheet-link builders for the marker — `bot/utils/urls.py` (the shared one; `_sheet_link_for` in `bot/core/puzzle_service.py` feeds the roll-up links from it), `bot/web/api.py:42`, and the hand-built links in `bot/cogs/puzzles.py` (~3269) |
| ✅ **DONE** (extension 1.5.0) Extension: Close solved closes hand-opened puzzle pages | **User, 2026-11-16.** 1.1 closes only hunt pages the extension opened itself (Open puzzle button; spec `docs/superpowers/specs/2026-11-16-close-solved-puzzle-pages-design.md`). Pages opened from Discord/the sheet/a link are invisible: without host access an extension cannot read a tab's URL (and `tabs.query({url})` then ignores the filter and returns EVERY tab). **Option 2, deferred — but the user expects to end up here (2026-11-16), superseding the remembered-pages record (which by then also covers the dashboard's Puzzle page link and shows chat on remembered pages):** optional host permission per hunt site (`optional_host_permissions` already `https://*/*`, so no Store warning), granted once per user per hunt from a panel/options button; the dashboard sends solved puzzles' page links with Close solved (a new, version-gated payload) and the extension closes tabs on those URLs. Bonus: Open puzzle could reuse an open page. **Costs:** a grant per user per hunt with Chrome's 'read and change your data' prompt; URL normalisation (slash, query, anchor, separate puzzle domains). Rejected outright: restoring the `tabs` permission (history warning, forced re-approval, re-review) | M | `extension/src/background.js` (`closeSolved`), `extension/src/lib/actions.js`, `extension/src/options.js` / panel, `frontend/src/lib/extension.ts` |
| ✅ **DONE** (extension 1.5.0 update notice) Extension: say when the installed copy is behind | **User, 2026-11-25.** A server can ship features ahead of a user's extension (1.2's unread list and Solves notifications need 1.2, and Firefox self-updates only about daily, Chrome after Store review), and today nothing tells the user why a feature is missing. Show a status when the installed version is older than the one the server wants: e.g. "Update available — 1.2 adds the unread puzzles list; you have 1.1", with how to update (Chrome: `chrome://extensions` → Update; Firefox: `about:addons` gear → Check for Updates). **Where it shows:** the panel (a dismissible line under the header) and the dashboard (beside the extension buttons). **How:** the server publishes the wanted version and a one-line "what you'd gain" per version (a small static JSON next to `firefox-updates.json`, or a field on an existing API response); the extension knows its own (`chrome.runtime.getManifest().version`) and compares; its dashboard content script also marks the page with it (`data-puzzbot-version`, beside `data-puzzbot-actions`) so the dashboard can show the same status. A copy that publishes no version is 1.2 or older (1.0 also lacks the action list). **Decide when building:** whether "wanted" is one version or per-feature minimums; nag level (once per version, dismissible). **Timing (user, 2026-11-26):** folded into extension 1.2.1, alongside the three review fixes (was 1.3) | S | `extension/src/panel.js`, `extension/src/dashboard.js`, `extension/src/background.js` or `api.js` (fetch the wanted version), `frontend/src/lib/extension.ts`, a new file in `frontend/public/extension/` |
| ✅ **DONE** (1.4.0 phase 1; phase 2, chat on every page, in 1.5.0) Extension: set a puzzle's URL from its page | **Phase 1 + cross-team sharing BUILT and on staging/test 2026-11-30** (extension 1.4.0; spec `docs/superpowers/specs/2026-11-30-set-puzzle-url-from-page-design.md`, plan `docs/superpowers/plans/2026-11-30-set-puzzle-url-from-page.md`). Still open: phase 1b ("Show chat for this page") and phase 2 (chat on every page of a puzzle). **DECIDED (user, 2026-12-01): skip phase 1b; build phase 2 WITH the per-site host grant, together with "Close solved closes hand-opened puzzle pages" Option 2 (one grant, one id-key match), as extension 1.5.0 — AFTER the 1.4.1 review fixes ship.** Grant offered from the panel ("Show chat on <site> pages? [Allow]") when on an ungranted hunt site; one grant per user per hunt site. No extra-pages table/migration for now: the id-key trick covers PB/Treks/CMU; OOT path tokens are for GROUP splitting, not multi-page puzzles. Correcting a wrong/missing match is split in two: "Show this puzzle's chat here" (default; remembers the tab, NO URL write) and "Make this the puzzle's page" (today's overwrite). Log every correction and every no-match-on-a-granted-site via the web audit log (`_audit`, bot/web/actions.py): page URL + title, matched puzzle + matching key (or none), chosen puzzle, stored URL before/after, hunt, user, time — to mine later for multi-page puzzles (a puzzle's chat repeatedly shown on a second URL) and new URL patterns the heuristic misses. **Phase 1b PARKED (user, 2026-11-30):** wanted = the chat on both a puzzle's answer page and its PDF (Puzzle Boat `showPuzzle&id=…` + `…_id.pdf`; Puzzle Treks `puzzlepeak.net/puzzle.uri?code=tvqhjt` + `/pdf/3/tvqhjt.pdf`), without storing two URLs per puzzle. REJECTED: a new tab inheriting its opener tab's puzzle (no permission needed, but a link back to the main puzzle list opened in a new tab would wrongly show the chat — user). Proposed, not approved: on a toolbar press/shortcut/right-click, page-match also returns a unique id-key match (tokens ≥4 chars unique to one puzzle's stored URL, whole-token match) → panel goes straight to that puzzle's chat and remembers the tab, no URL write; "Not this puzzle? Link this page instead" falls back to the picker; right-click on a matching link opens it beside with the chat. Fully automatic needs the per-site host grant (phase 2). **User leans to the permissions route (2026-11-30)** if this is done at all, unsure how solvers would take the per-site prompt — parked. **User, 2026-11-30.** On hunts that aren't gph-site the URL `create_puzzle` guesses (`hunt.url` + `/{puzzle_prefix}/` + `puzzle_url_slug(name, url_sep)`, `bot/core/puzzle_service.py` ~4612) is often wrong, and a wrong URL breaks everything that leans on it — Open puzzle, the remembered-pages chat beside the puzzle page, Close solved. Fixing them one by one on the dashboard is laborious. **The main value (user, 2026-11-30):** the dashboard's "Puzzle page" link already opens through the extension (`openPageViaExtension` → `openPage`), which remembers that tab and shows the chat beside it with NO extra permissions — but it opens the stored URL, so on non-gph hunts solvers land on the wrong page. A correct URL set once makes that work for everyone. (The tab is remembered by id, so in-tab navigation keeps the chat; a link opening a NEW tab, e.g. a PDF, doesn't — that's what the later items cover.) **Want:** on a hunt's puzzle page, one click in the extension ("This is the page for…") lists the hunt's puzzles; picking one sets that puzzle's URL to this page. **Ordering:** puzzles whose URL is still the guess come first — no stored flag needed, the server compares the stored URL with what the hunt's current settings would derive (one shared function with `create_puzzle`, not a second copy; a blank URL counts as unset too), then the rest. Cheap extra: rank by a fuzzy match of the tab's title against puzzle names, so the right puzzle is usually first. **Reading the page URL:** the extension has no host access to hunt sites. `activeTab` (no install warning) grants the current tab's URL and title on a user gesture — the toolbar action, a context-menu item or a keyboard shortcut, but NOT a click inside the side panel — so the button lives on the action/context menu, or the panel asks for a one-off grant. **UI (user, 2026-11-30):** a right-click (context-menu) item is fine — it also grants `activeTab`. **Which hunt** (no new setting needed): among unarchived hunts, (1) longest path-prefix match on the hunt URL's directory (`…/island10/index.php` scopes `…/island10/`; strip `www.` — PB12 mixes both), (2) else a unique active hunt on the same host (CMU: puzzles at `/puzzle/31007/view/`, outside the hunt URL's `/hunt/current/view/`), (3) else the tab group's / last-viewed puzzle's hunt, (4) else ask. **Several sites per hunt (MIT, user 2026-11-30):** every example above shares a host with its hunt URL; MIT can spread puzzles across domains/subdomains. So a hunt's sites = its URL's host PLUS every host its puzzles' stored URLs use — learned, not configured: the first puzzle set on a new domain falls through to (3)/(4), after which that host matches in (2). Never count shared hosts (Google Docs/Drive, Dropbox, YouTube…) as a hunt's site; a host used by two active hunts is not unique, so ask. In phase 2 the host grant is per site, so offer the grant when a new host is learned rather than leaving it to the options page. **PDFs:** a natively displayed PDF keeps its https URL as the tab URL, so `activeTab` can read it — but extension context-menu items probably don't appear INSIDE Chrome's PDF viewer (its own menu); verify in Chrome and Firefox when building. So offer three entry points: the right-click item on pages AND on links (`contexts: ["page", "link"]` — on a link the menu gets `linkUrl` directly, e.g. right-click the PDF link on PB's showPuzzle page), the toolbar action button, and a keyboard shortcut (`commands`); the last two grant `activeTab` on any tab, PDFs included. **Order (user, 2026-11-30):** (1) right-click set-URL; (2) only after that, a second menu item "Show chat for this page" — `activeTab` gives that tab's URL on the click, the key matching below finds the puzzle/group and the panel opens its chat; works on PDFs too, one click per page, no host grant; (3) optionally the automatic version with the per-site grant. `activeTab` + `contextMenus` (`menus` in Firefox) carry no install warning, so no re-approval on update. **Phase 2 — chat on every page of a puzzle (user wants this):** examples PB10 `index.php?f=showPuzzle&id=RMPLV` + `puzzles/pba_flight_risks_rmplv.pdf`; PB11 `id=Z8OW3T` + `…_z8ow3t.pdf`; PB12 `id=ao7dj6` + `…_ao7dj6.pdf`; CMU `/puzzle/31007/view/`. Each puzzle's URL carries an id its other pages repeat, so: tokenise every puzzle URL in the hunt, drop tokens shared with other puzzles (`index`, `php`, `showPuzzle`, `puzzle`, `view`), keep the rest (≥4 chars) as that puzzle's keys; a page on the hunt's site whose URL contains a key as a whole token (case-insensitive) belongs to it. No per-hunt settings. Fallback for sites that don't repeat an id: a right-click "Also a page for…" storing extra URLs per puzzle (new table, migration). Reading arbitrary tabs' URLs needs host access to the hunt site — the same per-site optional grant as "Close solved closes hand-opened puzzle pages" (Option 2), so build the two together. **Group pages too:** OOT fanfic (`rcveeder.net/oot/welcome.html`; puzzles `…/oot/younglink/sariassong.html`, `…/oot/younglink/zeldaslullaby.html`; group page `…/oot/insidethedekutree/`) puts the group in the path. A token shared by every member of exactly one group and nothing else (`younglink`, `insidethedekutree`) is that group's key rather than noise: a page matching only it shows the group's chat (its target's channel, or the group chat). Tokens shared across the whole hunt (`oot`, `html`) are dropped. Puzzle Boat (Foggy Brume) has used the same scheme across PB10–12, so it should hold for future boats; recheck on each new boat. **Server:** a list route returning each puzzle's `url_is_guess`, and the existing set-URL route (`set_puzzle_url`, `bot/web/actions.py` ~910) for the write (same tier as the dashboard edit; version-gate the new field). **Care:** a hunt whose prefix/separator settings changed after puzzles were made will show those puzzles as hand-set — acceptable; normalise trailing slash/query/anchor when comparing | S–M | `extension/manifest.json` (`activeTab`, maybe `contextMenus`), `extension/src/background.js`, `extension/src/panel.js`, `extension/src/api.js`; server: `bot/core/puzzle_service.py` (extract the URL guess), `bot/web/api.py` (puzzle list + `url_is_guess`), `bot/web/actions.py` (`set_puzzle_url`) |
| Dingwords | A user registers words; the bot DMs them when one appears in a puzzle channel of a hunt they can see | S–M | new listener on `on_message` (the activity cog already sees every message); per-user word list table + `!dingword add/remove/list` (+ dashboard equivalent per the command-parity principle) |
| Bookmarks | Per-user watch list of puzzles, pinned to the top of the dashboard, optionally notified on solve/status change | S–M | per-user table keyed by dashboard user id; SPA toggle + filter; notify via the existing board-push events |
| Hub admins grant `mod` on a team server (possible future, 2026-11-03) | A hunt with no hub mods playing needs someone on the team to be `mod`, but `mod` lacks Manage Roles, so today only the shared owner account can hand it out — and the bot then logs it as an unexplained hand change. A `!make_mod @player` / `!unmake_mod` (hub admins only, run on the team server; dashboard equivalent per command parity) would grant/revoke the team server's Admin-tier roles, accept only members on that team, and note the change via `access_notes` so the hub admin channel reads "made mod by <hub admin>" | S | `bot/core/role_panel.py` (`admin_roles`), `bot/core/access_notes.py`, `bot/cogs/team_servers.py`; Team servers page |

Further candidates from the same discussion:

| Item | Why | Effort | Where |
|---|---|---|---|
| ✅ **DONE** (sheet links, 3d550f3, live) Link puzzle names in every roll-up table to that puzzle's sheet | **User priority (2026-10-26):** in every roll-up table, a puzzle's name links to its own sheet, so the sheets link to each other — the contribution tables on metas, capstones and metametas (`render_contribution`), minimeta tables (`render_minimeta_contribution`), the Unassigned tab, and Evidence where a row names a puzzle. (`add_metapuzzle_data` / `add_metametapuzzle_data` in `puzzles_gsheet.py` are no longer called from anywhere — the old snapshot renderers; don't extend them, they're deletion candidates.) On a meta's contribution table, clicking a feeder/informer jumps to its sheet. Write the name as plain text **with a rich-text link** (`textFormatRuns` → `link.uri`, fields `userEnteredValue,textFormatRuns`), not a `=HYPERLINK()` formula — the reconciler keeps reading cells back as text and a name starting with `=` can't become a formula. Target: `#gid=<page_id>` for a tab on the hunt spreadsheet; the full solved-spreadsheet URL once the feeder has moved there (targets themselves never move); the file URL under per-puzzle sheets. **Catch (tabs only):** the reconciler only rewrites a row whose text changed — a feeds row changes on solve (answer appears) but an informs row doesn't, so its link would go stale when the feeder's tab moves to the archive; include the link in the change comparison. Per-puzzle files remove the catch (a file keeps its URL when moved). Same treatment suits the Unassigned tab's name column, possibly Evidence | S | `contribution_rows` (`bot/core/contribution.py`), `unassigned_row` (`bot/core/unassigned.py`), `reconcile_table._cell` / `diff_rows` (`bot/cogs/puzzles_gsheet.py`, `bot/core/unassigned.py`) |
| ✅ **DONE** (stages 1–4 live; pencilled placements remain — see below) Multiple answers, step 1: an expected-answer count | **Stage 1 done** in `071a9ef` (branch `multiple-answers`; not yet on staging): `puzzle_answers` rows and the stored `expected_answers` count, with every answer write through the seam. Command, dashboard and derived solved were stage 2; **done** in `d56c80b`. | S–M | `docs/superpowers/specs/2026-11-25-multiple-answers-design.md` (Build order); `docs/superpowers/plans/2026-11-25-multiple-answers-stage-1.md` |
| ✅ **SUPERSEDED** (by the Meta Matching tab, multiple answers stage 4, live) Redesign "Unassigned Feeders" into a feeders worktable (assigned rows kept, hidden by default) | **DONE by stage 4c (2026-11-29):** the Meta Matching tab replaced the Unassigned Feeders tab and its code; superseded by the Meta Matching tab (stage 4) — see spec; per-answer placement is stage 3. Original notes kept below for the filter-view ideas the spec doesn't yet cover: **User, 2026-10-26.** Feeders often go to more than one target, and today there's no easy way to keep notes on one once it's assigned: `UNASSIGNED_HEADER` is `id, Puzzle, Answer, Length, Notes` (Notes user-owned), and assigning a feeder **prunes** its row — the reconciler blanks the bot-owned columns but leaves Notes, so the note is orphaned beside an empty row with no key. New shape: a row for **every** feeder, never pruned on assignment (only on delete), with an **Assigned to** column naming its target(s) (names linked to their sheets, per the roll-up link item). **Hidden by default:** the bot sets a filter on the table hiding rows whose Assigned to is non-empty, once at creation (re-applying it every reconcile would fight people's own filter changes). **Filter by one target:** the column filter's "text contains" on Assigned to; consider a Sheets slicer for a one-click control. **Fiddling without affecting the team (user preference):** use Sheets **filter views** — per-person filters with their own link (`#fvid=…`), creatable via the API (`addFilterView`). The bot maintains "Unassigned only", "All feeders", and one "Feeders for ‹target›" view per meta/capstone (kept in step as targets come and go), linked from each target's tab and the switchboard; the shared basic filter is just the "hide assigned" default, set once. Spike first: filter views / basic filter / slicers on native Tables via the API; Sheets' "just for me" temporary filter behaviour with anyone-with-link sharing; mobile support for filter views is limited. Notes then stay with their feeder for its whole life. **Ties:** multiple answers (Answer shows every answer; with answers as rows, a row per answer with where it's routed) — the user flags this as especially important once multiple answers is a primary feature; lives on the per-hunt switchboard under per-puzzle sheets; dashboard parity (a "show assigned" toggle + target filter on the board). **Existing hunts:** pruned rows lost their key, so already-orphaned notes can't be re-attached automatically; assigned feeders reappear as new rows on the first reconcile **Note (2026-11-07):** reconcile_table now DELETES a departed row (deleteRange, rows below shift up, Notes included) — the worktable must keep assigned rows (hide them) instead, so it needs its own prune rule rather than the shared delete. | M | `bot/core/unassigned.py` (`unassigned_row`, `diff_rows`), `ensure_unassigned_table` / `reconcile_table` / `UNASSIGNED_HEADER` (`bot/cogs/puzzles_gsheet.py`), `PuzzleService` rebuild-unassigned path (`bot/core/puzzle_service.py`), `!rebuild_unassigned` |
| ✅ **DONE** (stages 1–4 live) Multiple answers, step 2: answers as rows | Answer rows **done in stage 1** (see step 1); **stage 2 done** in `d56c80b`. Per-answer routing to a meta is stage 3 (per-answer placement). | M–L | `docs/superpowers/specs/2026-11-25-multiple-answers-design.md` (Build order) |
| ✅ **DONE** (`!make_target` + "Make this the meta", live) Make an existing puzzle a group's target ("round-concluding" puzzle) | **BUILT 2026-11-29 on branch `make-target` (`!make_target` + dashboard "Make this the meta"; spec `docs/superpowers/specs/2026-11-28-make-member-the-target-design.md`).** **User + Lexi, 2026-11-21.** Lexi's idea: rounds need no default meta — a round is a category with a general channel (or none), any puzzle can have feeders, and when a round turns out to have one concluding puzzle you mark it as such. The model already allows this (a `tag_group` needn't have a target; edges are typed; `!group` makes the meta-less round). The gap: changing a bare Group to Metapuzzle/Capstone/Runaround (`_promote_group_to_target` in `bot/core/puzzle_service.py`) always CREATES a new meta puzzle named after the group (new sheet; the group's general channel is adopted as its channel), then re-edges every member to the type's default edge. There is no way to say "this existing member is the round's meta" — today's nearest is converting that puzzle in place (its own nested group in the round's category) and re-tagging the feeders to it, which leaves the round as a separate Group. **Shape:** a path that sets `tag_group.target_puzzle_id` to a chosen existing member, re-edges the other members (feeds for a meta, informs for a capstone, type default), re-renders that puzzle's sheet as a target (`promote_tab_to_target` / `_promote_compact`: key column + roll-up Table) and refreshes its channel glyph and welcome pin. **Decided (user, 2026-11-21):** keep the group's general chat channel as it is (chat history); refuse a puzzle that is already another group's target (other ways exist to restructure metas); `!r` keeps auto-creating a meta, since a round is for the traditional structure. Bang + dashboard per command parity (e.g. card menu "Make this the group's meta", `!make_round_meta`). **Also the swap case (user, 2026-11-25):** a round that already HAS a meta, where the real meta was added as an ordinary puzzle and noticed later. Today's workarounds are lossy: `!convert_to_puzzle` on the wrong meta deletes the round and orphans every feeder, and `!convert_to_meta` then makes a NEW round (new code); going via `!convert_to_group` tears the target down and promoting back makes a fresh meta. The same action should move the target and demote the old one to a member of the round (feeder, or out of the round, user's choice), swapping glyphs and pins. **Care:** `demote_tab_to_puzzle` deletes the old meta tab's four leftmost columns, where solvers may have notes (see `_has_contribution_table`'s licence check) — decide whether to demote that tab at all, or keep its grid and only move the roll-up; also split rounds and files-mode hunts. Spec before building | M | `convert_tag_group_type` / `_promote_group_to_target`, `bulk_re_edge`, `_refresh_channel_glyph` (`bot/core/puzzle_service.py`); `promote_tab_to_target` / `_promote_compact` (`bot/cogs/puzzles_gsheet.py`); `DragBoard.tsx` card menu; a new organiser route in `bot/web/actions.py` |
| Multiple answers stage 5: pencilled placements + round grid | **User, 2026-12-04 — still wanted.** The parent design's later phase (`docs/superpowers/specs/2026-11-25-multiple-answers-design.md`, Build order item 5; stage 4 design keeps it out of scope): an answer can be *pencilled* into a meta (a placement gains a `confirmed` flag) before anyone is sure, and situation 2 (a group with *n* metas, each puzzle giving one answer per meta) gets a round grid for working out which answer goes where. Needs a design pass before planning | M–L | `answer_placements` (migration), `bot/core/answers.py`, Matching panel / Meta Matching tab |
| One Drive folder per multi-team hunt | **User, 2026-11-26.** `!setup_server` copies the hub's `drive_parent_id` to each team server (`run_setup`, `bot/core/server_setup.py`), so every team's hunt folder (one spreadsheet per puzzle) lands side by side in that folder, or in the service account's Drive root when it is unset, all named after the same hunt. **Want:** the multi-team hunt (`multi_team_hunts`, migration 053) gets one Drive folder, made under the hub's `drive_parent_id`; each team's hunt folder is created inside it and named after the team, so the siblings can be told apart. **Needs:** a `drive_folder_id` column on `multi_team_hunts`; `create_hunt` (and `set_sheet_mode`) taking that folder as the parent. **Ordering:** `run_setup` creates the team's hunt BEFORE it finds or creates the multi-team hunt, so that step (and the folder) has to move first. **Care:** team hunt folders are shared view-only with anyone who has the link (`_create_hunt_folder`); the parent must NOT be link-shared, or one team's link would browse the other teams' sheets. Decide whether a tab-per-puzzle team hunt's single spreadsheet (which ignores `drive_parent_id` today) moves into the folder too, and whether `!archive_multi_team` links the folder. Also (user): look at what has built up in the service account's Drive root, where past hunts' folders land when `drive_parent_id` is unset | S–M | `bot/core/server_setup.py` (`run_setup`), `bot/core/puzzle_service.py` (`_create_hunt_folder`, `create_hunt`, `set_sheet_mode`), `bot/core/multi_team.py`, a migration |

Multi-team hunt channels (no-spoiler / finishers on the hub): spec `docs/superpowers/specs/2026-11-03-multi-team-hub-channels-design.md`.

**Agreed order (2026-10-16):** finish the multi-server slices 3–5 → per-puzzle sheets (with the
external-data setting) → the small batch: feeder-solve announcements, roll-up name links between sheets,
multiple answers step 1, the feeders-worktable redesign of Unassigned Feeders, activity indicators
(chat first). Multiple answers step 2 and the
browser extension follow when wanted.

Considered and not adopted: self-hosted chat/audio (Discord already provides chat, voice, mobile,
notifications; audio would need a hosted mediasoup SFU + TURN), and an operator guess queue (most
hunts take submissions on their own site).

### Discord category layout (2026-11-20)

| Item | Why | Effort | Where |
|---|---|---|---|
| ❌ **DROPPED** (user, 2026-12-03) Choose "own category" when converting a puzzle to a meta/capstone | Would have offered "keep it here / give it its own category" inside the convert confirm (dashboard) and as buttons or an `extract`/`stay` argument on `!convert_to_meta` / `!convert_to_capstone` / `!convert_to_metapuzzle`. Dropped: converting in place and then using **Extract to own category…** (Arrange group menu, or `!extract_target_to_category`) does the same in two steps, which is fine | — | — |
| ✅ **DONE** (staging, 2026-11-20) Extract to own category on the dashboard (Arrange) | **User, 2026-11-20 — reverses the earlier "bang-only, by design" call** for `!extract_target_to_category`, because users can't find a command that only exists in Discord. In the Arrange view's group menu (the ⋮ on a meta/capstone column, shown only for a group with a target and no category of its own, organisers only), an **Extract to own category…** item opens a confirm modal that says exactly what happens: a new Discord category named after the group; the target puzzle and the puzzles that feed **only** this group move into it; shared feeders and nested metas stay where they are; it uses one of the server's 50 category slots (show how many are free, disable when none). Confirm runs it; the same error cases as the bang command (already its own category, no slot, no template category) come back as messages. Also serves as the dashboard half of the convert-time choice above. **Also `!consolidate_to` (the undo; user agreed 2026-11-20):** a **Fold into another category…** item in the same menu, shown for a meta/capstone that HAS its own category. Its modal picks the destination group (any other group whose category it can join; not itself), says what happens — this group's category is deleted, its puzzles move into the destination's category, one category slot is freed — and, when the service raises `would_overflow`, a second confirm explains that the destination will split into an extra category, reducing the saving (mirrors the bang command's `force=True` retry). When built, drop "Bang-only, by design" from both commands' docstrings and `docs/commands.md` | S–M | two new organiser-tier routes in `bot/web/actions.py` calling `PuzzleService.extract_target_to_category` and `PuzzleService.consolidate_to` (shared seams with the bang commands); `Column` group menu + a confirm modal in `frontend/src/components/DragBoard.tsx`; board payload needs "has own category" per group if not already there (`bot/web/data.py`) |
| Solved feeders moved to an in-place meta land among the unsolved puzzles of a split category | **User, 2026-11-20.** A meta made in place (no category of its own) lives in its parent round's category. When that category has been split for size and has a separate solved category, moving an already-solved puzzle to the meta puts its channel in the unsolved category with everything else. **Cause:** the feeds move calls `category_layout.move_channel_to_owner(guild, meta_group, …, puzzle.solved)` (`bot/core/puzzle_service.py`, the tag-with-feeds path). The meta group has no categories of its own, so it isn't "split" and takes the legacy branch, which resolves `_home_category` — the meta channel's host category, i.e. the parent's *unsolved* category — and appends the channel there; the `solved` flag only chooses a position relative to a solve divider, which a split unsolved category doesn't have. **Direction:** when the owner's home is a channel, place the channel by the host category's owner (`group_id_for_category`) through its split-aware `move_channel_to_solved` / `_unsolved`, so a solved feeder goes to that round's solved category. **Decided (user, 2026-11-20):** a solved feeder of an in-place meta goes wherever its host category's solved puzzles go — the round's solved category when split, below the solve divider when not. **Still check:** the solve/unsolve path for the same in-place-meta case — a feeder solved *after* the move may already go to the right place via its current category's owner | S | `move_channel_to_owner` / `_home_category` (`bot/core/category_layout.py`); its feeds-move caller in `bot/core/puzzle_service.py`; same seam for both the bang `!move_to_meta` and the dashboard drag/move (dual entrypoints) |

### Puzzle kinds — one kind of puzzle, tags all the way down (user, 2026-12-10)

**The user's view (2026-12-10):** we have overcomplicated things by treating different
puzzles as fundamentally different, when the model started as *groups (tags) tagging
puzzles*. Feeders, metas, metametas, minimetas, minis, capstones, runarounds and self-feeding
metas have each grown their own special cases, and most fixes in the 2026-12-07..10 batch
were removing one: a meta's answers were invisible in Matching (Metas filter), a meta could
not "feed nothing", a self-feeding meta kept a self-feed with nothing on it, a meta's
unplaced answer showed as no chip. Minis are the same story (parked: a mini should be a full
puzzle, differing only in presentation — memory `minis-as-full-puzzles`).

**Direction, not yet designed:** an answer is an answer and a puzzle is a puzzle. Answers,
placements, counts, partials and "feeds nothing" should work the same for every puzzle; what a
puzzle *is* for a group (its meta, a feeder, information) is the edge, and presentation
(channel vs thread, own category, sheet tab) follows from it. Before adding another per-kind
rule, prefer removing one. Needs a design pass first ("facts before rules": list every
per-kind branch in `bot/core/` and `frontend/src/lib/`, and which of them are presentation
versus model), then a decision on scope with the user.

| Item | Why | Effort | Where |
|---|---|---|---|
| Count a meta's own answers in Assigned / Need | **User, 2026-12-10: "an answer is an answer."** A meta's answer placed on a metameta, or on its own group when it feeds itself, should count in that meta's Assigned and Need like any feeder's. Today both counts skip metas entirely | S | `groupCount` in `frontend/src/lib/matching.ts` (`if (!isFeeder(p)) continue`) and its Python mirror in `bot/core/matching.py` (board badge, Metas table, `!feeders`, Discord counts) — change both together and keep the mirrored tests in step |

#### Rulings (user, 2026-12-11) — inventory done, nothing built yet

An inventory of the per-kind branches (about 300 back-end and 150 front-end lines, tests
excluded) found that most are presentation and stay. Everything hangs off three things:
`parent_puzzle_id` (a child puzzle), `is_target` (some group's target puzzle) and the group
type / `meta_kind`. `bot/core/answers.py` has no per-kind branch. The rulings below are in
structural terms: puzzle, group, target puzzle, tag, answer, placement.

**Facts the rulings rest on**

- A sub-puzzle's answer is only ever used in its parent. Do not plan for anything else.
- An answer is an answer, whoever's it is. An unwanted one is dismissed with "feeds nothing".
- A list that exists to assign or move things shows only what can be assigned or moved.

**1. A target puzzle's answers are treated like any puzzle's**

Example: group G has target puzzle P; P is tagged (feeds) into group H; P is solved as PLUM.

| Rule | Ruling | Where |
|---|---|---|
| 1a. Assigned / Need | PLUM placed on H counts in H's Assigned and Need | `group_count` in `bot/core/matching.py`, `groupCount` in `frontend/src/lib/matching.ts` (change together) |
| 1b. Matching sheet tab | A target puzzle's answers are rows in the answers table, like the dashboard panel | `feeders_rows` in `bot/core/matching.py` |
| 1c. Unassigned | Fully the same as any puzzle: an unplaced answer is Unassigned, and so is an unsolved target puzzle with no feeds tag, until placed or marked feeds nothing. **Supersedes the 2026-12-10 "never under Unassigned" ruling.** Sheet and panel list them and they count in the Unassigned number | `is_unassigned_puzzle` in `bot/core/placements.py`, `_is_unassigned_payload` in `bot/web/data.py`, `rowsFor` in `frontend/src/lib/matching.ts` |
| 1c. Board card groups | No second card: a target puzzle is not added to the Unassigned or Feeds Nothing card groups (it has a card under its own group) | `bot/web/data.py` |
| 1c. "Target of" column | New column in the answers table, before Notes: the group's name, blank when the puzzle is no group's target, so the table filters on it. **New tabs only (user, 2026-12-11):** a matching tab created after this ships has the column; an existing tab keeps its five bot columns, because inserting a sheet column there would cut through the Metas table stacked above it. The bot tells the two apart by the table's own header row, which every refresh already reads, so nothing is stored | `MATCHING_FEEDERS_HEADER`, `reconcile_table` (`rows_for_header`) in `bot/cogs/puzzles_gsheet.py`; `feeders_rows`, `feeders_has_target_of`, `matching_tab_notes` in `bot/core/matching.py`; `_cutover_write_notes` in `bot/core/puzzle_service.py` |
| 1e. Which groups matching lists | Every group that has a target puzzle and takes feeds tags, whatever its members are: a group fed only by target puzzles ("metameta") gets Assigned / Need / Expected and is a destination like any other. Groups with informs-only members and runaround groups stay out (they differ by tag type and group type). Found while starting 1a: without it, 1a shows nothing for such a group and 1c leaves a target puzzle's answer Unassigned with nowhere to go. The "metameta" board badge stays as a label | `listed_metas` in `bot/core/matching.py`, `listedMetas` in `frontend/src/lib/matching.ts`, `set_expected_feeding_answers` and `!feeders` (both refuse other kinds today) |
| 1f. Matching panel layout | Approved from a mock-up (user, 2026-12-11). The "Metas" chip goes; a Show control (All puzzles / Target puzzles / Other puzzles; since 2026-12-27 Non-target puzzles / Target puzzles / All puzzles, starting on the first, and the Matching button's number follows it) filters the answers list, and a target puzzle's rows carry a small "target" tag. The right-hand heading stays "Meta" (capstones and runarounds assign differently and are not listed). Each row there has a side bar in the board's colour for its kind (`KINDS` in `MetaBadge.tsx`); a metameta and a minimeta also say so under the name, with nothing more. Solved metas stay tappable, so answers can still be added to and removed from them | `frontend/src/components/MatchingPanel.tsx`, `frontend/src/lib/matching.ts` |
| 1d. Auto-untag | Same rule for all: a complete puzzle with every answer resolved loses a feeds tag to a group holding none of its answers. P tagged into H and J with PLUM on H loses J. Never touches the target tag on its own group | `_untag_unused_feeds` in `bot/core/puzzle_service.py` |
| 1g. Solved spreadsheet (tabs hunts) | A solved target puzzle's tab moves to the solved spreadsheet like any other puzzle's; the exemption goes. A files hunt already moves every file, target puzzles included. **Check when building:** the move gives the tab a new page id, and that tab holds the group's roll-up Table and is linked from other roll-ups (the bug class behind H3, M19 and migrations 045/046) **Built 2026-12-11.** Probed live: `copyTo` keeps the native Table and its name (`Contributions <old page id>`, `_2` added on a clash), so `move_puzzle_sheet` renames it for the new page id in the tab-rename batch; this also fixes the same miss for a solved puzzle with children. Every roll-up, the solved puzzle's own included, renders after the move; the Feeds line of each puzzle that feeds a moved target puzzle is rewritten. Already-solved target puzzles stay on the live spreadsheet until unsolved and solved again | `move_puzzle_to_solved_sheet` in `bot/cogs/puzzles_gsheet.py` (`is_target is False`), the solve ordering comment in `PuzzleService._enter_solved` |
| 1d. Channel | A target puzzle marked feeds nothing stays in its own group's category (presentation) | unchanged |

**Point 1: checked on test 2026-12-12 — all 20 pass**

Run by the user on a new tabs hunt ("Point One"); the setup worked as written. Seen
directly: 2–14 and 16–20. Item 1 was seen on the panel (Hub Meta Assigned 1); its sheet
half was not looked at before Plum Meta was unsolved again. Item 15 was seen on the panel
(Lone Meta left Unassigned, "Feeds nothing 1"); the channel's category was not reported.
Came out of the run:
- A single-answer puzzle tagged into two groups landed on neither when solved. Changed
  (user, 2026-12-12): it lands on every group it feeds; a multi-answer puzzle still waits
  for a choice (`auto_place`, 02e5a665, on local staging, not yet on test).
- The "7 unassigned" at hunt start was confirmed as wanted.
- Cosmetic, not decided: on a new Meta Matching tab the "Assigned to" column is too narrow
  ("Assigned t", "Hub Meta, Jar M…").
- An `informs`-only puzzle (Informer) shows under its capstone and under Unassigned
  Feeders. Standing behaviour, not changed by point 1; the user was told and did not ask
  for a change.

Pushed to staging 2026-12-11 (644e96a6); nothing below has been tried. The setup was written
from `docs/commands.md` and has not been run: if a step does not behave as written, note it.
Do 16–20 first: they rest on live Sheets behaviour the suite only mocks.

*Setup (test site, puzzbot.com; one sitting, about 15 minutes).* Group codes are on each
group's pinned message.

1. Bot channel: `!hunt Point One:https://example.com, tabs`. In the new hunt's channel:
   `!use_solved_sheet`. Open the hunt's Meta Matching tab now for item 6.
2. Hunt channel: `!metapuzzle Plum Meta` (group G, target puzzle P), `!metapuzzle Hub Meta`
   (group H), `!metapuzzle Jar Meta` (group J), `!metapuzzle Lone Meta` (never tagged anywhere).
3. Hunt channel: `!puzzle Feeder One`, `!puzzle Feeder Two`; in each one's channel
   `!feeds <G code>`. In Feeder One's channel: `!solve ONE`. Leave Feeder Two unsolved.
4. In Plum Meta's channel: `!feeds <H code>` then `!feeds <J code>`. H is now a group fed only
   by a target puzzle (item 5).
5. Must-stay-out groups for item 5: `!capstone Cap Stone`, `!puzzle Informer` and in its
   channel `!informs <Cap Stone code>`; `!runaround Run Around`.
6. Parent with children for item 20: `!puzzle Parent`; in its channel `!make_minimeta`,
   `!add_mini Child One`, `!add_mini Child Two`.
7. Before solving anything else, do items 3, 4, 5, 6, 8, 9, 10 and 12 (Lone Meta is the
   unsolved target puzzle with no feeds tag; its placeholder row is the one for item 12).
8. In Plum Meta's channel: `!solve PLUM`. Do items 16, 1, 2, 11. Then in the Matching panel
   leave PLUM on Hub Meta only (remove it from Jar Meta if it was placed on both) and do
   items 13 and 14.
9. In Feeder Two's channel: `!solve TWO`; do item 17, then 18 from Feeder Two's tab. In Plum
   Meta's channel: `!unsolve`; do item 19 (then `!solve ONEMORE` in a new `!puzzle Feeder
   Three` tagged `!feeds <G code>` to see the roll-up update on the returned tab).
10. In Lone Meta's channel: `!feeds_nothing`; do item 15.
11. In Parent's channel: `!solve PARENT`, then `!solve_mini 1 KID`; do item 20.
12. Item 7: open any hunt on test created before 2026-12-11, change one placement in its
    Matching panel, and check its Meta Matching tab.

*Checks.*

- [x] 1. (1a) PLUM placed on H counts in H's Assigned and Need, on the panel and the sheet tab.
- [x] 2. (1b) The Meta Matching sheet tab has a row for P's answer in the answers table.
- [x] 3. (1c) An unsolved target puzzle with no feeds tag shows as Unassigned on panel and
  sheet and counts in the Unassigned number; it leaves when placed or marked feeds nothing.
- [x] 4. (1c) That target puzzle gets no second card under the board's Unassigned or Feeds
  Nothing card groups.
- [x] 5. (1e) A group fed only by target puzzles is listed with Assigned / Need / Expected and
  can be picked as a destination; `!feeders` and setting the expected count work on it.
  Groups with informs-only members and runaround groups stay out.
- [x] 6. A new hunt's Meta Matching tab has "Target of" before Notes: the group's name for a
  target puzzle, blank otherwise.
- [x] 7. An existing hunt's tab keeps its five columns and still refreshes without error.
- [x] 8. (1f) The "Metas" chip is gone; Show filters All puzzles / Target puzzles / Other puzzles.
- [x] 9. (1f) A target puzzle's rows carry the small "target" tag.
- [x] 10. (1f) Each row on the right has its kind's side bar colour; a metameta and a minimeta
  say so under the name.
- [x] 11. (1f) A solved meta is still tappable; answers can be added to and removed from it.
- [x] 12. Tap an unsolved target puzzle's placeholder row, then a meta (never hand-tested).
- [x] 13. (1d) P tagged into H and J, complete, with PLUM on H: P loses the J tag.
- [x] 14. (1d) P never loses the target tag on its own group G.
- [x] 15. (1d) A target puzzle marked feeds nothing stays in its own group's category.
- [x] 16. (1g) Solving P moves its tab to the solved spreadsheet.
- [x] 17. (1g) Solving one of P's feeders afterwards still updates the roll-up on the moved tab.
- [x] 18. (1g) A feeder's Feeds link opens the moved tab.
- [x] 19. (1g) Unsolving P brings the tab back, and the roll-up still updates.
- [x] 20. (1g) A solved puzzle with children: solve or unsolve a child afterwards and its
  roll-up still updates (the same Table rename covers it).

Also open: target puzzles solved before 1g stay on the live spreadsheet (no backfill built;
user has not said whether one is wanted). Point 1 is on test only, not live.

**2–4, 6. A child puzzle is a puzzle with a `subpuzzle` tag onto its parent's group**

**Designed 2026-12-11, approved:** `docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md`.
That document is later than this section and wins where they differ. Superseded here:
- a group with only `subpuzzle` members is a hidden group of stored type `Minimeta`; it
  gets its board section and Discord tag **when its target puzzle is promoted**, not when
  another puzzle is tagged onto it (nothing can be tagged onto it before then);
- "not labelled a meta" is decided by that stored type, not by the absence of `feeds` members;
- the migration makes groups and tags, **no placements**;
- the roll-up's Type column reads "Subpuzzle" / "Feeder";
- `!make_minimeta` goes (a puzzle becomes a parent with its first mini), `!remove_minimeta`
  becomes `!delete_minis`, and minis follow their parent through promote and target swaps.
The extension showing a mini's thread is a separate, later design.

**Stage 1 plan approved (user, 2026-12-12):** `docs/superpowers/plans/2026-12-11-subpuzzle-tag-stage-1.md`.
Its gate (points 1 and 5 tested on the test site) is met. Not started. How to run it was
recommended (a fresh implementer and reviewer per task, in a worktree off staging, nothing
pushed until the user has read the result) but the user has not said yes to that part.
For the stage 2 plan (user, 2026-12-12): correct the wording of a mini's pinned info there,
not before — `!p name` reads "add another puzzle alongside this one" (unchecked what `!p`
does in a mini's thread) and `!answers N` is advertised but refused for a mini until stage 2.
Not ruled on, raised 2026-12-12: widening the "Assigned to" column on new Meta Matching
tabs. (An erased note is not announced in the channel: user, 2026-12-12.)

Replaces the parked "minis as full puzzles" note. A new tag type, `subpuzzle`, beside
`feeds` / `informs` / `none` / `target` (the original design's unbuilt `part-of`). The parent
X is the target puzzle of a group; each child is created with a `subpuzzle` tag into that
group. **The tag is what makes a puzzle a child, and every child rule follows from it:**

- exactly one tag: created with it, cannot be removed or changed, no other can be added
- its answers count as placed on that group because of the tag; nothing to choose
- presentation: a thread, a tab in the target puzzle's file, the "mini" format on the sheet,
  the nested list under its parent on the board; no card in Arrange
- a puzzle with a `subpuzzle` tag cannot be a group's target puzzle (3a) or have children

Much follows with no new rule, because the existing code acts on `feeds` tags only: matching
and Unassigned never offer a subpuzzle answer; auto-untag never removes the tag; runaround
traversal does not descend into subpuzzles (the explicit skip in `_runaround_subtree` goes);
a target puzzle with only subpuzzle members is not labelled a meta.

The roll-up on X's tab is the main roll-up code and table. Another puzzle tagged `feeds` into
the group shows in the same table; the existing Type column tells the rows apart ("subpuzzle"
/ "feeds"), no new column. The puzzle-keyed second roll-up (`refresh_minimeta`,
`_find_or_create_rollup_for_puzzle`, `render_minimeta_contribution`), the `'Mini'` /
`'Minimeta'` values in `puzzle_type`, and the `parent_puzzle_id` checks go.

Same as any puzzle: several answers, partials, expected count, the solve seam, and counting in
the target puzzle's Assigned and Need.

Examples:

- **A.** X is an ordinary puzzle tagged into group R and gets children: a new group is created
  with X as its target puzzle, the children get `subpuzzle` tags into it, X stays tagged into R.
- **B.** X is already the target puzzle of group G and gets children: they tag into G; no second
  group. (So "a parent cannot be a target puzzle", 3b, is gone: a parent is a target puzzle.)
- **C.** X has five children, three solved, and an ordinary puzzle Y is tagged `feeds` into X's
  group with its answer placed: the matching table shows one row (Y's), X reads Assigned 4, and
  X's roll-up table shows four answers and two pending children. Y keeps its channel, Arrange
  card and matching row and can be moved; the children cannot.
- **Expect.** Counts answers, like Assigned and Need. For a target puzzle with subpuzzles it
  defaults to the total of the expected answers of its subpuzzles plus those of any other
  puzzle tagged `feeds` onto it, and follows as they are added. It can be set by hand above the
  subpuzzle total ("we know it has two more feeders") but never below it: it always expects its
  own subpuzzles. Five subpuzzles, one expecting two answers: floor 6; with Y tagged on,
  default 7; set to 8, accepted; set to 5, refused. A hand-set value keeps its margin: at 8,
  adding a sixth subpuzzle (one answer) makes it 9. So Expect is the subpuzzle total plus an
  extra that defaults to the other members' expected answers and can be set by hand, never
  below zero.
- **Badge.** Solved members over all members tagged onto the target puzzle, `subpuzzle` and
  `feeds` alike: 4/6 in example C, and 3/5 with children only, as today.

Subpuzzle edges (user, 2026-12-11, "fine for starters"): a subpuzzle's answer cannot be marked
feeds nothing; a subpuzzle cannot carry an informs tag; a parent cannot stop being a target
puzzle while it has subpuzzles.

Accepted as they are (user, 2026-12-11): the badge counts puzzles while Assigned / Need count
answers; the panel's Unassigned number includes target puzzles while the board's Unassigned
card group does not; each target puzzle that feeds nothing needs one "feeds nothing" to leave
Unassigned. Seen on the test site 2026-12-12 and confirmed: a new hunt with five
unsolved target puzzles (capstone and runaround included) and two untagged puzzles reads
"7 unassigned" in the panel header and on the sheet tab; that is the wanted number.

**5. A child gets the same drawer and solve dialog**

Clicking a child in the nested list opens the ordinary drawer, headed "X › c1": status,
priority, link, images, extra sheets, notes, and Solve opening the main dialog. The server
sends each child in the full puzzle shape (today a cut-down `MiniPuzzle`, `bot/web/data.py`).

Rulings from the mock-up (user, 2026-12-11; approved for building):

- **The row.** Number, name, the answer once solved, a Solve button and the Notes (drawer)
  button, the ordinary row's two icons. The one-line answer box, the rename pencil and the bin
  go: the Solve button opens the main dialog for an unsolved child (solve, partial, add
  answer) and for a solved one (change answer, mark unsolved); rename is the drawer heading's
  pencil; delete is the drawer's "Delete puzzle…". Numbers stay (`!solve_mini 2 ANSWER`
  relies on them). "Add Mini" stays at the foot of the list. **Supersedes "the inline list and
  its one-line answer box stay".**
- **The drawer leaves out, for a child:** the voice control (a child shares its parent's
  voice channel); the Type row, until the `subpuzzle` work removes the internal `'Mini'`
  value; and the extension's two buttons, "Work on this puzzle" and "Open puzzle as a tab
  group", because both act on the parent's spreadsheet and chat (the server resolves a child
  to its parent for the extension, `_with_parent_and_hunt` in `bot/web/data.py`).
- **Solve button on the row matches an ordinary row:** green tick while unsolved, red cross
  once solved; both open the main dialog (as `onUnsolve={onSolve}` does for any row). The
  child's name stays a link to the drawer as well as the Notes icon.
- Tagging and make-target are not in the ordinary drawer, so there was nothing to hide.

**Built 2026-12-11** (c88af68f server payload, 77eb0a40 dashboard and guide), pushed to
staging the same day and live since. `?puzzle=<child id>` now
opens the child's drawer. Delete in a child's drawer calls the child's own nested route.
Left as it was: an image posted to Discord from a child still links image-only
(`_post_target` in `bot/web/api.py` sends no `puzzle` id for a child; it could now).

Read from the code, not run: no ordinary route refuses a child's id, and notes, status,
priority, link, extra sheets and images have no child branch in the service. What the bot
then does in Discord and Sheets for a child (the pinned info refresh, an extra sheet's tab)
is unverified, hence checks 6–9 below.

*Point 5: checked on test 2026-12-12 — 12 of 12 pass, four fixes came out of it.* Run by
the user on a new files hunt ("Point Five"); the setup worked as written. Not seen directly:
the thread's name after the rename (check 9), the drawer filling a phone screen (check 12),
and the extension's two buttons on the parent's drawer (the extension was not shown to be
installed in that browser). Fixed on local staging, not yet on test:
- deleting a puzzle left its extra sheets' tabs behind when they were not in a file of its
  own, i.e. every mini and every tabs-hunt puzzle (d22bc0f6);
- a mini's pinned info offered tagging and `!make_target`, which a mini refuses (04d992c9);
- a note added on the dashboard is now posted in the puzzle's channel (user request, 04d992c9);
- renaming a puzzle left its extra tabs titled after the old name (13d5c426).
The original script follows. The setup has not been run. Any hunt will do; a
files hunt and a tabs hunt differ only in where a child's tab is, so one of each is best.

Setup: in a hunt on the test site, `!puzzle Parent`; in its channel `!make_minimeta`,
`!add_mini Child One`, `!add_mini Child Two`. Open the hunt on the dashboard as an organiser
and click Parent's row to show the list.

- [x] 1. Each row reads number, name, then a green tick and a Notes icon; no answer box,
  pencil or bin.
- [x] 2. Click Child One's green tick, enter ONE, Solve: the row shows ONE and a red cross at
  once, Parent's count reads 1/2, and Parent's roll-up table on its sheet shows ONE.
- [x] 3. Click the red cross: the dialog offers the pencil on ONE and Mark unsolved. Mark
  unsolved: the row goes back to a green tick and no answer.
- [x] 4. Click Child Two's name: the drawer is headed "Parent › Child Two", with no voice
  control, no Type row and no "Work on this puzzle" / "Open puzzle as a tab group" buttons.
  Click "Parent" in the heading: Parent's drawer opens, with those buttons and rows present.
- [x] 5. With Child Two's drawer open, copy the page address, open it in a new tab: the same
  drawer opens (no "That puzzle no longer exists").
- [x] 6. In Child Two's drawer set Status to In progress and Priority to High: both show in
  the drawer after a moment, and nothing odd is posted in Parent's channel or the child's thread.
- [x] 7. Set a Link, add a note, add an image: each appears in the drawer; the row's Notes
  icon shows a 1.
- [x] 8. Under Sheets, Add (name "scratch"): a link appears and opens a new tab in the
  spreadsheet that holds Child Two's own tab. Remove it again.
- [x] 9. Rename: click the child's name in the heading, type "Child Deux", Enter: the row,
  the thread and the sheet tab all take the new name.
- [x] 10. Delete: "Delete puzzle…" at the bottom, type the name, confirm: the row goes, the
  thread and tab are deleted, Parent's count reads 0/1 and its roll-up table loses the row.
- [x] 11. As a solver (not an organiser): the drawer heading has no rename pencil and there
  is no "Delete puzzle…".
- [x] 12. Phone width: each child is one line; the drawer fills the screen.

*Stage 1: LIVE 2026-12-12* (main a27e3f86, tree == staging 58edcf88). Pre-flight on live
before the push: all five empty, 9 parents, 72 minis. After: both CHECK queries empty; 9
hidden groups (921 to 929), 72 `subpuzzle` tags, 72 minis. The same push took hunt sheet
threads (076), the team name (077) and points 1 and 5 to live. Next: the stage 2 plan.

*Stage 1: checked on test 2026-12-12 — every check passes; no fixes came out of it.* Pushed
to staging the same day (a67e9350; CI green, including migration 078 on MySQL 8.0). Run by
the user, mostly from a phone, on existing hunts: check 3 on hunt SCECIJ ("Mini meta
Testing", three minis, one solved) and the rest on hunt 51 ("Test mini", "Rules Lawyering",
"Cherchez La Vache"), with a scratch hunt for check 11. The two CHECK queries were run after
each step and were empty every time, and the counts of hidden groups, `subpuzzle` tags and
minis were as expected at every point (4 groups / 9 tags / 9 minis straight after the push).
Not seen directly: the sheet tab of the hunt in check 3; check 6 was done from the mini's
drawer on the dashboard, not with `!delete_mini`. Corrections to the script as written:
- check 12: the dashboard does not offer "Convert to meta" for a puzzle with minis (the
  Arrange card menu hides it for a minimeta, as before this work); only `!convert_to_meta`
  in Discord reaches it.
- check 14: `!make_target` needs the group's code when the puzzle is in more than one group
  (`!make_target <code>`), and the button reads "Keep <old target> in <group>".
- a puzzle's badge is cut to "M…" at phone width, so a minimeta and a meta are told apart
  there by colour only (as before this work).

Seen on the way, both as before this work and both for the stage 2 plan: a puzzle with
minis loses its roll-up table when it stops being a target puzzle (convert back, or a target
swap) and gets it back only at the next mini solve or add; and while such a puzzle is a
meta, the group roll-up and the mini roll-up write the same table and remove each other's
rows.

**Ruled (user, 2026-12-12), stage 2a:**
- "Puzzles linked by a subpuzzle tag should only put their answers in their own target's
  rollup; they will never be assigned elsewhere." What happens: Parent is the target of group
  G with Mini One solved (ALPHA), Mini Two unsolved, and Feeder One feeding G (solved, FA). The
  dashboard's answers panel for G lists Mini One (ALPHA), Mini Two (no answer), Feeder One
  (FA), in that order, the same puzzles as Parent's sheet table. A mini never shows on any
  other group's table, even one its parent feeds.
- "Evidence assigned from a mini acts as if it's assigned by the main puzzle." What happens: a
  clue typed in Mini Two's thread and assigned to Lone: the Evidence panel still shows Mini
  Two as its source; Parent (not Mini Two) gets an `informs` tag onto Lone's group, and Lone's
  table shows the row named Parent, type Information. Unassigning it removes Parent's `informs`
  tag only when no clue from Parent or from any of its minis is still assigned to Lone. The one
  exception: a clue from Mini Two assigned to Parent itself gives no tag (a puzzle does not
  inform itself) and shows on Parent's table as a row named Mini Two. That exception is the
  agent's call; you may prefer to refuse assigning a mini's clue to its own parent. The rule
  behind it (reviewer, 2026-12-12): a mini's clue shows under its parent when the parent holds
  an `informs` tag onto the group being shown; otherwise it shows as a row named after the
  mini, never hidden. So a mini that still holds its own `informs` tag from before 2a keeps its
  clues on the table, as rows named after the mini, until its parent is tagged.

**Stage 2a: built 2026-12-12 on branch `subpuzzle-stage-2a` (26 commits after 66a08f41, not
pushed, not merged).** The code now finds a mini's parent from the mini's hidden `subpuzzle`
tag (`PuzzleData.mini_of`) and no longer reads the column `puzzles.parent_puzzle_id`, which
`create_mini` still writes until stage 3. A parent's roll-up table now comes from the same
group roll-up path as any other table, the old puzzle-keyed roll-up path is deleted, and
migration 079 moves the old rows and keeps each hidden group's name and status in step with
its puzzle. The only change meant to show on screen is the rows of a parent's roll-up table
(one per answer, "Subpuzzle" for a mini's answer), and that the table stays after a convert
back or a target swap.

Fixed after the whole-branch review: a parent's minis now stay with it through a convert back
and a target swap (before, they were left with no parent, or handed to the new target); a
hunt-wide `!rebuild` now also re-renders the table of a puzzle with minis that is not a meta;
and a hidden group's solve time is now its puzzle's, so the 079 check no longer flags a solved
parent. 079's check also lists a mini whose group has no target puzzle.

Gates, run on the branch before this entry was written: full suite 5543 passed, 0 skipped;
`ruff check bot tests` clean; `basedpyright bot/` 0 errors; frontend `vitest run` 852 passed
(72 files); `tsc --noEmit` clean. After the review fixes: full suite 5555 passed, 0 skipped;
ruff clean; basedpyright 0 errors (no frontend change, so the frontend gates were not re-run).
After the two rulings above: full suite 5565 passed, 0 skipped; ruff clean; basedpyright 0
errors (no frontend change: the panel's answers keep the same `{name, solution}` shape).
After the review's fix round (a mini's clue is never hidden): full suite 5568 passed, 0
skipped; ruff clean; basedpyright 0 errors.

What `grep -rn parent_puzzle_id bot/ --include=*.py` still finds, all allowed:
- the dataclass field: `bot/store/puzzle_data.py:78`;
- the one write, in `create_mini`: `bot/core/puzzle_service.py:4835`;
- the web payload key and its SQL alias (the key is read by the board, the unread list and
  the activity list; the value is worked out from the tag): `bot/web/data.py` lines 447,
  456, 459, 496, 550, 621, 642, 986, `bot/web/unread.py:103`,
  `bot/web/api.py:575`;
- comments that say the column is kept until stage 3: `bot/store/tag_group_data.py:18`,
  `bot/store/subpuzzle_sql.py:6`, `bot/core/puzzle_service.py:2728` and `:3414`;
- a comment about the payload key (not of the "kept until stage 3" kind): `bot/web/data.py:979`.

**Where the build differs from the plan** (each is a ruling made during the build, for the
user to check):
1. `create_mini` sets `mini_of` when the mini is first built, as well as after its tag is
   written, because the sheet code reads it before the tag exists.
2. Deleting the last mini of an unpromoted parent puts the parent's tab back to the
   ordinary layout (its hidden group and roll-up record are already gone by then), as the
   design says; it does not re-render the table.
3. On convert back and on a target swap, the parent's table is re-rendered after the tab is
   reset, so it is there straight afterwards.
4. The dashboard's group answers panel (`GET /api/rollups/<id>/answers`) lists the group's
   minis first, then the other members: the same puzzles as the sheet table (ruled above; at
   first it listed no minis). Both read `select_rollup_members`; the old `select_group_members`
   had no other caller and is now its private helper `_select_group_members`. A mini of another
   group gives no row on a table (before, a runaround's walk could have shown one as a
   Feeder; the walk already skips minis).
5. One frontend edit: `friendlyError` in `frontend/src/api.ts` has the two new refusal
   sentences, so the dashboard shows words and not raw codes. (The plan said the frontend
   would not be touched.)
6. Evidence routed from a mini's sheet to a target puzzle (ruled above; at first it showed as
   a row named after the mini): the mini still gets no `informs` tag; its parent does, and the
   row on the target's table is under the parent (key `informs:<parent id>:<evidence id>`).
   Unassigning removes the parent's tag only when no clue from the parent or any of its minis
   is still assigned to that target. Exception: a mini's clue assigned to its own parent gives
   no tag and shows on the parent's table as a row named after the mini (key
   `informs:free:<evidence id>`); you may prefer to refuse that case. The same row named after
   the mini is used whenever the parent holds no `informs` tag onto the group being shown (a
   mini with its own tag from before 2a, a parent untagged by hand), so a clue is never hidden.
   The answers panel also leaves out a mini of another group that holds an old tag here. A clue logged in a mini's
   thread is not auto-assigned from its parent's `informs` tag (`!clue` auto-assigns only from
   the source puzzle's own single `informs` tag, and a mini has none); it is assigned in the
   Evidence panel.
7. More refusals than the plan listed: the tag-only route (`!feeds_only` and its web twin)
   refuses a mini before it sweeps or moves anything; `!sync` skips minis and says how many
   it skipped (that skip is a guard that a mini in a thread never reaches: `!sync` walks a
   category's channels, and a category's channel list does not include threads).
8. Migration 079 deletes an empty hidden group's tags itself before deleting the group (it
   does not rely on the database's cascade), and decides a hidden group's status from the
   puzzle's `solved` column.
9. A parent that has minis but no sheet tab of its own (a tabs hunt where its tab creation
   failed) now shows a stale-sheet badge and a line in the rebuild report, where before the
   refresh quietly did nothing.
10. A promoted parent (the target of a visible group) no longer carries its own per-puzzle
    stale badge fields in the board payload; its group's badge carries it (one table, one
    record).
11. The plan counted eight `refresh_minimeta` call sites; there were seven.

**Known and not fixed, for the user:**
- Migration 079's two DELETE statements that read the table they delete from (through a
  derived table) have run only on MariaDB (the local database). Test and live are MariaDB.
  CI runs MySQL 8.0 and will be the first place they meet it; a red CI on 079 would need a
  syntax follow-up, and the deploy itself is not at risk.
- Evidence from an ordinary (non-mini) puzzle that has no `informs` tag to the target
  (untagged later, or its source deleted) is stored but shown on no table. True before this
  work.
- `test_a_tag_only_mini_is_treated_as_a_mini_by_solve` passes through more than one read;
  the roll-up test pins the parent lookup separately.
- Backing 2a out has two costs. The old code renders one row per mini, so a mini's second and
  later answer rows are deleted from the table, with anything typed beside them. And evidence
  routed from a mini under the new code tags the parent, not the mini, so the old code (which
  looks for the mini's own tag) drops its row from the table (the evidence stays stored).
- A mini that already holds an `informs` tag from before 2a (pre-flight (a) of check 1 lists
  them; nothing changes them): its own tag stays, and its member row no longer shows on that
  table, but its clues keep showing there, as rows named after the mini, until its parent is
  tagged. Reassigning a clue (unassign, assign again) gives the parent the tag, and the clue
  then shows under the parent. Unassigning does not remove the mini's old tag (the parent is
  the source counted); it shows nowhere, and removing it is for you to rule on.

**Renames: ruled (user, 2026-12-12).** Done as their own commits on staging: `get_children` is now `get_minis` on the puzzles store, and `make_puzzle` in `tests/conftest.py` takes `mini_of` only. The rest of this list stands as written: settled by the design for stage 2b or 3, or still true. The list as it was put to the user: Counts are lines found by
`grep -rn` in `bot/` (production), `tests/` and `frontend/src/` on this branch. The user
decides; each is evidence, not a verdict.
- `parent_puzzle_id` (the column, the `PuzzleData` field, the web payload key). Denotes: the
  parent of a mini; now written by one line and read from nowhere in `bot/` except as the web
  payload key. Suggested: leave the column and field until stage 3 drops them; the payload key
  could become `mini_of` then. Call sites (whole-word grep, lines): 16 in 7 files in `bot/` (list above), about 60
  in 19 files in `tests/`, none in `frontend/src/`. Reaches the database schema (the column)
  and a web payload key.
- `make_puzzle(parent_puzzle_id=...)` in `tests/conftest.py` (lines 135 and 150): the helper's
  parameter sets the column field. Denotes: a mini's parent. Suggested: `mini_of`, which the
  helper's callers already pass for the new reads. Callers passing it: 5 lines in 3 test files, besides the helper.
  Tests only; no schema, payload or command.
- `get_children` (`bot/store/mysqldb.py:1121`; its parameter is `parent_id`). Denotes: the
  minis of a puzzle, found by tag. Suggested: `get_minis` (the service already has
  `get_minis`; it would need one name for both). Call sites: 11 lines in `bot/` (the definition in `bot/store/mysqldb.py`, 10 calls in
  `bot/core/puzzle_service.py` and `bot/cogs/sheet_activity.py`), 65 lines in 23
  files in `tests/` (many are mocks that must be renamed too). No schema, payload or command.
- `_hydrate_is_minimeta` and the attribute `is_minimeta`. Denotes: "has minis". The name is
  still true (the design keeps `is_minimeta` as "has minis"); listed because the word
  "minimeta" is the user's word for a puzzle with minis and may be wanted replaced later. The
  docstring was already right. Call sites: `_hydrate_is_minimeta` 2 lines (1 file);
  `is_minimeta` 18 lines in 6 files in `bot/`, 34 in 13 files in `tests/`, 16 in 11 files in
  `frontend/src/`. It is a web payload
  key (`is_minimeta`), so renaming it reaches the frontend.
- Error codes `is_mini` and `is_minimeta` (from `make_target`, `bot/core/puzzle_service.py`
  2378 and 2380; worded in `bot/cogs/puzzles.py:3327-3328`; mapped in `frontend/src/api.ts`
  162-164). Denote: "this puzzle is a mini" / "this puzzle has minis", refusing it as a
  group's target. Still true. Call sites: 7 lines in 2 files in `bot/` for `is_mini`, 6 in
  `tests/`, 1 in `frontend/src/`. Reaches a web error code that the frontend matches.
- `make_minimeta` / `remove_minimeta` (service methods and the `!make_minimeta` /
  `!remove_minimeta` commands). Denote: make a puzzle a parent / delete all its minis. Already
  ruled for stage 2b (the design makes `!remove_minimeta` become `!delete_minis` and drops
  `!make_minimeta`); listed so the rename and the ruling are in one place. Call sites:
  `make_minimeta` 13 lines in 3 files in `bot/`, 17 in 7 files in `tests/`; `remove_minimeta` 14
  lines in 4 files in `bot/`, 33 in 11 files in `tests/`; 2 lines each in `docs/commands.md` and
  `README.md` between them, none in `frontend/src`.
  Reaches user-visible commands.
- `RollupData.target_puzzle_id` and the `rollups.target_puzzle_id` column
  (`bot/store/rollup_data.py:11, 30`). Denotes: the old puzzle-keyed identity of a roll-up;
  never written now (079 emptied it). Suggested: drop it with the column in a later migration.
  Call sites: 4 lines in `bot/` mention it in connection with rollups (the dataclass and its
  comments). Reaches the
  database schema.
- Comments that say "puzzle-keyed" (`bot/core/locks.py:109`, `bot/web/actions.py:2468, 2499,
  2521`, `bot/cogs/puzzles.py:3116`): they describe the convert commands, which are keyed by a
  puzzle where the group menu's are keyed by a group. Still true; no change suggested.
- `Mini` / `Minimeta` values of `puzzles.puzzle_type`: kept until stage 3 (the design).

**Comments corrected** (comments only): `bot/core/puzzle_service.py` (a reconcile comment said
minis are "deliberately untagged"; they carry the hidden `subpuzzle` tag), `bot/store/tag_group_data.py`
(said the tag is "hidden from every existing read"; it is now the only record anything reads),
`bot/web/data.py` (a comment said `get_hunt_puzzles` drops puzzles with a subpuzzle tag "i.e. a
parent"; it is minis that carry the tag, and `get_hunt_puzzles` drops them).

**Left for the final review** (small, deferred; not fixed in 2a):
- Task 1: test 4 in `tests/test_mini_of_hydration_live_db.py` adds an unneeded `target` tag
  row; the `subpuzzle_sql` helpers hard-code the inner aliases `st` / `sg` (noted in the
  docstring).
- Task 2: `bot/web/api.py:575`'s filter is tested through a copy of its comprehension; there is
  no tag-only behavioural test for the activity-slots filter or the `find_puzzle_by_sheet`
  `ORDER BY`; a `from bot.store import` sits mid-way through the `bot.core` imports in
  `bot/web/data.py`; `_norm` in `tests/test_web_mini_reads_live_db.py` maps any value equal to
  a fixture id; `_cleanup` there deletes media by a fixed path.
- Task 4: a mixed state (minis still in a hidden group while a visible group targets the
  parent) would drop those minis' rows: the known source is closed (Task 6) and 079 merges
  existing rows; evidence routed to an unpromoted parent now renders on its table; the roll-up
  cascade is proved in two halves, not end to end; a redundant `mini_group_id is not None` guard
  in `bot/core/contribution.py`; the `'Minimeta'` literal in the badge SQL;
  `TestAnswersPanel` patches the `bot.store` DAOs at the source module.
- Task 5: the `ORDER BY (... = 'Minimeta')` term in 079's roll-up statements is dead within one run (kept
  as a guard); one test name says "moves" where the row is dropped.
- Task 6: the `_MINI_REFUSALS` dict is in both `bot/cogs/puzzles.py` and `bot/web/actions.py`; a
  hidden group made for a solved parent with no solve time is `solved` with no time.

*Stage 2a: LIVE 2026-12-13* (main `0b093f11`, tree == staging `dd9d9060`). Pre-flight on live
before the push: (a), (b1), (b2), (d) empty; 9 puzzle-keyed roll-up records; 72 minis, 9
parents, 9 hidden groups. The first post-check, run within the minute, still showed the nine
records: the deploy had not finished (not a fault; the check now says so). A minute later all
three checks were empty, same counts, 191 roll-up records before and after (the nine were
moved, not added). Hunt 187 (check 7): after `!rebuild` the table on puzzle 5532's tab was as
expected (user: "looks good"). The same push took the sortable puzzle lists and the Evidence
panel clear-target fix to live. Clearing a clue's target from the Evidence panel was tried by
the user afterwards and works (the unassign half of check 13). Next: the stage 2b plan; next migration number 080.

**For the stage 2b plan** (gathered while building and testing 2a; 2b's scope is in the design,
"Stage 2 rulings"):
- Scope from the design: remove `!make_minimeta` and its dashboard action; `!remove_minimeta`
  becomes `!delete_minis`, with "Delete all minis…" in the drawer; "Add mini" in the drawer; a
  mini takes several answers (`!answers N` is advertised in a mini's pinned info and refused
  today; `!p name` there reads oddly); Expect, Assigned, Need and the badge count minis; the
  drawer's "Minis" row is settled from a before/after mock-up on the LAN; the user guide.
- Ruled in 2a and binding on 2b: a mini's answers show only in its own target puzzle's roll-up
  (sheet table and the dashboard answers box); a mini's clue counts as its parent's.
- Ruled (user, 2026-12-13): the server refuses a mini as an evidence target, and refuses a
  mini's clue assigned to its own parent (today that shows as a row named after the mini).
- **The 2b plan is written (2026-12-13), not started and not yet read by the user:**
  `docs/superpowers/plans/2026-12-13-subpuzzle-tag-stage-2b.md`. Ruled the same evening (items 1 to 4 of its
  "Calls made in this plan"): `!p name` in a mini's thread asks "a new mini here or a puzzle in
  the group?"; `!remove_minimeta` stays as a second name and `!make_minimeta` only replies, both
  until stage 3; a puzzle marked minimeta with no minis shows as an ordinary puzzle; clues
  already assigned in a now-refused way stay. Item 5 too: a mini's outstanding answers all
  count as on their way, so Need is 0 when every mini is known (two minis, one expecting 1
  with none in, one expecting 3 with 1 in: Expect 4, Assigned 1, Need 0). No migration; 080 stays free.
- Seen and left, each true before 2a or outside its plan (struck through: closed by the 2b build,
  checked in the code 2026-12-13):
  - ~~`!delete_puzzle` typed in a mini's thread goes round `delete_mini`, so the parent's table
    keeps the row until the next refresh~~ (`delete_puzzle` settles a mini's parent itself);
  - ~~`!remove_minimeta` on a promoted parent resets the tab of a puzzle that is still a visible
    group's target~~ (`delete_minis` only resets a tab when the puzzle has no group of its own);
  - ~~a parent whose last mini is gone keeps `puzzle_type = 'Minimeta'` and its board badge~~
    (`is_minimeta` now means has minis; the stored type is still written until stage 3, and the
    badge label is still `MINIMETA`);
  - ~~the dashboard does not offer "Convert to meta" for a puzzle with minis; `convert_to_type` has
    no service-level refusal for a mini~~ (the card offers it; the service raises `is_mini`);
  - a target swap that hits a database error half-way through moving minis carries on, and the
    unmoved minis go to the new target (the 078 CHECK reports it);
  - ~~the refusal sentences live in both `bot/cogs/puzzles.py` and `bot/web/actions.py`~~ (one
    `bot/core/refusals.py`);
  - a group keeps its name through a target swap (the group "Parent" whose target is Lone);
  - the frontend has no setup for interaction tests: a click fault like the Evidence clear
    cross is only checkable in a real browser against the mocked dashboard.
- Tools: `ops/subpuzzle/check-2a.sh pre|post|state` (read-only; the 078 and 079 checks must
  stay empty through 2b). A post-check run within a minute of a push shows the old state.
- Another session's worktree `bridge-cse_01AJEeohqQhLcSKvmuEZdbWK` was 67 commits ahead of
  staging on 2026-12-13 (presence counts): look before the next push or ship.

*Stage 2b: built 2026-12-13 on branch `subpuzzle-stage-2b`, not merged, not pushed.* Tasks 1 to 8
of `docs/superpowers/plans/2026-12-13-subpuzzle-tag-stage-2b.md`, no migration (080 stays free).
Where the build differs from the plan:
- `!p name` in a mini's thread: "a puzzle in the group" means the group `!p` typed in the PARENT's
  channel would use (never a hidden Minimeta group); "ordinary puzzle" only when the parent's
  channel has no group. Earlier I said today's behaviour was "an ungrouped puzzle, since a mini's
  tags are empty": that was wrong, and the user approved the "puzzle in the parent's group" wording.
- The below-the-minis refusal is `refusals.below_minis_message(n)`, a function, not a
  `MINI_REFUSALS` entry (a `{n}` placeholder in a dict printed raw elsewhere would leak).
- A mini is refused as a clue's target even when the clue has no source (canvas clues), not only
  when the source is also set: the ruling is that a mini is never a clue's target.
- `!solve_mini` uses `!solve`'s cut-short prompt for a mini expecting several answers; the solve
  dialog shows the expected-answers editor for a mini.
- The drawer's Minis row was built and committed (`d8f0843d`) without waiting for the mock-up's yes,
  because the user was away; the branch is unmerged. **Approved from the before/after page
  (user, 2026-12-13: "Looks good").**
- Pictures 05 and 10 of the guide were regenerated; the other guide pictures differ from the
  committed ones for reasons outside this branch and were left alone.

Left for later (deferred minors from the review rounds):
- Ruled (user, 2026-12-13: "Yes it should follow") and built: a hand-set Expect keeps its margin whenever a mini's count changes, by any answer write (one seam in the service: `PuzzleService._mini_count_follows`).
- **Fixed 2026-12-13 (`27110a23`, branch `subpuzzle-stage-3`).** `!solve_mini` and `!unsolve_mini` hold the PARENT's lock but write the mini, while every other writer of a mini holds the MINI's lock, so the two can overlap (true before 2b). Since 2b an overlap can also leave a hand-set Expect one out. Fix when wanted: resolve the mini under the parent's lock, release it, then take the mini's lock and re-read, as `_solve_cut_short` does; never hold both.
- **Fixed 2026-12-13 (`278f83aa`, branch `subpuzzle-stage-3`):** `!delete_mini` now asks with no lock held and deletes under the MINI's lock, the one the dashboard's delete holds. Was: `!delete_mini` holds its lock across its confirmation prompt; `!delete_minis` now releases it for the prompt.
- `!solve_mini` still differs from `!solve`: no `AnswerTooLong` catch (a traceback on an over-long
  answer), the raw solution is not `_normalize_solution`d, no `count_lowered_note`.
- Add mini is not toast-tracked; the drawer's modal and toast wiring is untested.
- `_shift_hand_set_expected` reads the whole hunt per call.
- A refused canvas region leaves an orphan crop media row (`actions.py` `create_region` and
  `update_region` crop before the refusal); a stale comment in `EvidencePanel.tsx` near 168; a legacy
  mini-clue-on-parent shows a blank Select while editing.
- `_solve_cut_short`'s `parent is not None` branch is untested; `!p` in a mini's thread whose parent
  channel object is missing says "ordinary puzzle".
- Stale names and comments still say `remove_minimeta` (e.g.
  `test_remove_minimeta_and_parent_delete_drop_the_group`); `import pytest` inside several tests in
  `test_minis_follow_parent_live_db.py`.
- The TS picks minis by the target's `mini_puzzles`, Python by `mini_group_id` (differ only if one
  puzzle is the target of two groups, which the model forbids); `miniBadges` does not require
  `tag_group_id > 0`; the payload nests minis by the legacy `parent_puzzle_id` (stage 3).
- The board badge label is still `MINIMETA` and the drawer's Type row still reads "Minimeta".

*Stage 2b: checked on test 2026-12-13* (pushed as `315be2f3`, CI passed; `check-2a.sh post` empty
before and after). Run by the user on the scratch hunt "Stage Two B": checks 1 to 9 pass as
written. 10: passes (user, 2026-12-13: `!make_minimeta` replied as written, `!remove_minimeta` removed the minis). 11: no row on Lone's tab until Lone was made a capstone — a script error, corrected below; the row
then read "A" (the mini), which is the rule for a target made after the assignment. 12: the mini
went but its clue's row stayed on Lone's table — a real fault, true before 2b: a delete refreshed
only the tables the puzzle was tagged onto. Fixed in `bd833623`, not yet on test. **Re-run by the user 2026-12-13 after the push of `b4fd163b` (CI passed): checks 11 and 12 pass.** All thirteen checks have now passed on test.

*Stage 2b: LIVE 2026-12-13* (main `98e19472`, parents `0b093f11` + staging `a7fee9b7`, tree == staging; no migration). Pre-flight on live before the push: the Expect-below-minis query returned no rows. After the push, `check-2a.sh post puzzbot_new`: all three checks empty, no hand-set Expect below its minis' total; 72 minis, 9 parents, 9 hidden groups, 191 roll-up records. Carried with it: "sort the puzzle lists by Activity" (`de2eed17`). Next: stage 3 (remove the old record); next migration number 080.

*Stage 3a: built 2026-12-13 on branch `subpuzzle-stage-3`, merged to staging and pushed (`428d703a`).* Code only, no migration (080 stays free for 3b).
- `parent_puzzle_id` is gone from `PuzzleData`: the column is still in the table but is neither
  loaded nor written. `create_mini` no longer writes `puzzle_type` `'Mini'` / `'Minimeta'`
  (`_mark_has_minis` deleted). `!make_minimeta` and the `!remove_minimeta` alias are removed.
  The drawer shows the Type row for a mini.
- Three fixes ride with it, each its own commit:
  `!solve_mini` / `!unsolve_mini` write under the mini's lock (`27110a23`);
  `!delete_mini` asks outside the lock and deletes under the mini's lock (`278f83aa`);
  a group delete, and a convert to a bare Group, redraw the tables their minis' clues were on
  once each (`77401def`). The last was reported as "once per mini on a group delete": the
  per-mini redraw was in the convert (`_teardown_group_target`); the group delete
  (`delete_round`) redrew none of those tables, so the clue rows stayed.
- Ruled (user, 2026-12-13): the board badge keeps reading `MINIMETA` ("Minimeta is fine");
  the web payload key `parent_puzzle_id` is renamed `mini_of`, done as its own commit.
- Until 3b: a parent made before 3a still shows "Minimeta" in its Type row and an old mini
  "Mini" (3b resets them). `ops/subpuzzle/check-2a.sh`'s 078 check compares the column with
  the tag, so after 3a it lists every mini made since: expected, not a fault. About 14 test
  files still pass `puzzle_type="Minimeta"` to `make_puzzle` as inert fixture text.
- Gates: pytest 5714 passed; ruff clean; basedpyright 0 errors; vitest 906 passed; `tsc`
  clean; guide build ok. The drawer has no test: the Type row for a mini is inspection-only.
- 3b (after 3a is live): migration 080 drops the foreign key and the column and resets
  `puzzle_type` on rows still holding `'Mini'` / `'Minimeta'`. Pre-flight in each environment
  first: count the rows the reset will touch, and list any whose type a solver may have
  set to those words by hand.

*Stage 3a: checked on test 2026-12-13* (pushed as `428d703a`, CI passed). Run by the user on a
scratch hunt: checks 1 to 7 all pass, and the setup worked as written. Seen on the way, standing
behaviour and left as it is (user, 2026-12-13: "Leave it"): a clue assigned into a metapuzzle
group that has no other member makes the board call its target a capstone (the kind is
derived from the tags), while the channel keeps the meta glyph, because the automatic
`informs` tag from a clue (`link_informs_for_evidence`) does not re-glyph the channel.

*Stage 3b: on test 2026-12-13* (pushed as `12126e88`; CI passed, so 080 also runs on MySQL 8.0).
Pre-flight on `puzzbot_new_test` (user): the key is `fk_puzzle_parent`; 13 `Mini` and 7 `Minimeta`
rows; one holder that is neither a mini nor a parent now, "Gen Nu Brain ROT" (2030), emptied
with the rest. After the push both check queries returned nothing, and the on-site checks
pass (user: "3b tests all pass").

*Stage 3: LIVE 2026-12-13, in two pushes.* 3a as main `1108847e` (parents `98e19472` + staging
`3d1a70d1`, tree == staging; no migration; carried sheet presence `997d237b` too). Then 3b as
main `7e83dc51` (parents `1108847e` + staging `12126e88`, tree == staging; migration 080).
Live pre-flight on `puzzbot_new` before the second push: the key is `fk_puzzle_parent`; 72
`Mini` and 9 `Minimeta` rows; no holder that is neither a mini nor a parent of minis. After
it: the column is gone and no row holds either word. The subpuzzle tag work (stages 1 to 3)
is finished; next migration number 081.

*Stage 3b: built 2026-12-13 on branch `subpuzzle-stage-3`.* Migration
`080_drop_parent_puzzle_id.sql` (next free number is 081): empties `puzzle_type` on rows
holding `'Mini'` / `'Minimeta'`, then drops the foreign key `fk_puzzle_parent` and the column
`parent_puzzle_id` in one ALTER. No change under `bot/`.
- **Order, each environment:** 3a must be the running code before 080 is pushed there. The
  code before 3a writes the column on every puzzle commit, and a push runs the migration a
  few seconds before the restart. Test already runs 3a. Live: ship 3a (staging `3d1a70d1`)
  first, then 3b as a second push.
- Tests: the live-database fixtures no longer write the column (the tag is the only record).
  `tests/test_subpuzzle_tags_migration.py` (7 tests of migration 078's own SQL) is deleted:
  078 reads the column and cannot run on the schema any more; it is applied everywhere.
  `test_subpuzzle_hidden_web_live_db.py` built its hunt by running 078 and now inserts the
  same tags directly; its two "same payload with the column set and cleared" comparisons
  went (there is no column to set), the literal-shape assertions stay.
  `test_converted_data_payloads_are_unchanged` (column and tags) went for the same reason;
  its tag-only twin stays. A tag-less puzzle replaces the "column only, no tag" cases.
- `ops/subpuzzle/check-2a.sh` is tag-only now (its 078 check: no puzzle with more than one
  `subpuzzle` tag). For a database that still has the column, use the script from the
  commit before 080.
- Gates: applied to the local `puzzlebot_test` (3 rows emptied; column and key gone);
  pytest 5706 passed on the migrated schema; ruff clean. Not yet run on MySQL 8.0 (CI does).

*Stage 3b pre-flight and check (run as root on the server; test is `puzzbot_new_test`, live
`puzzbot_new`).* Before the push, in each environment:

```
mysql -u admin -p"$(cat /etc/psa/.psa.shadow)" puzzbot_new_test -e "
SELECT CONSTRAINT_NAME FROM information_schema.KEY_COLUMN_USAGE
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'puzzles'
   AND COLUMN_NAME = 'parent_puzzle_id' AND REFERENCED_TABLE_NAME IS NOT NULL;
SELECT puzzle_type, COUNT(*) FROM puzzles WHERE puzzle_type IN ('Mini','Minimeta') GROUP BY puzzle_type;
SELECT p.id, p.name, p.puzzle_type FROM puzzles p
 WHERE p.puzzle_type IN ('Mini','Minimeta')
   AND NOT EXISTS (SELECT 1 FROM tags t WHERE t.puzzle_id = p.id AND t.edge_type = 'subpuzzle')
   AND NOT EXISTS (SELECT 1 FROM tag_group g JOIN tags t ON t.tag_group_id = g.id AND t.edge_type = 'subpuzzle' WHERE g.target_puzzle_id = p.id);"
```

Expect: first query exactly one row, `fk_puzzle_parent` (any other name: stop, the ALTER
names it). Second: the counts, to note. Third: puzzles holding one of the two words that are
neither a mini nor a parent of minis now: a parent whose minis were all deleted, or a type a
solver typed. They are emptied too; read the list and say if any should keep its type.

After the push: `SHOW COLUMNS FROM puzzles LIKE 'parent_puzzle_id';` returns nothing, and
`SELECT id FROM puzzles WHERE puzzle_type IN ('Mini','Minimeta');` returns nothing. Then on
the site: open a hunt with minis, the board and a mini's drawer load; `!add_mini`, `!solve`
in the mini's thread and `!delete_mini` work; a parent that read "Minimeta" in its Type row
now has an empty Type.

*Removing a tag by hand moves the channel out: checked on test 2026-12-13* (pushed as `2decf8e6`
inside staging `f842f359`). Run by the user: all five checks below pass ("Rule 9 works
perfectly"). Not on live.

*Built 2026-12-13.*
Rule 9 of the group-files design (`2026-12-13-group-files-sheet-mode-design.md`, on its
own branch), the Discord half only, shipped ahead of that mode (user, 2026-12-13).
`!remove_from CODE`, the dashboard's remove, and its "unassign from all" now take the
puzzle's channel out of the category of the group it left: to a group it is still tagged
into, else the hunt's general area. Before, the channel stayed where it was. The rule is the
one the automatic untags already used (`_move_out_of_dropped_groups`, user 2026-11-29), now
also reached through `untag_from(..., rehome=True)` and `leave_dropped_groups`:
- last tag removed: the channel goes to general (its solved or unsolved section);
- one of two removed, channel in that group's category: it goes to the other group's;
- channel not in that group's category (an `informs` tag, say): it does not move;
- a target puzzle's channel stays (its own group is homed where it sits);
- a move to another group is unchanged (one move, into the new group).
The sheet half of rule 9 belongs to the new mode and is not built.

Hand-test (test site; written from the code; run 2026-12-13, see above). In a scratch hunt: `!metapuzzle Aye`,
`!metapuzzle Bee`, `!puzzle Wanderer`.
1. In Wanderer's channel `!feeds <Aye code>`: the channel moves into Aye's category.
   `!remove_from <Aye code>`: it goes back to the hunt's general category.
2. `!feeds <Aye code>`, `!feeds <Bee code>` (channel is in Aye's, tagged into both).
   `!remove_from <Aye code>`: the channel moves to Bee's category.
3. From the dashboard: tag Wanderer into Aye again, then remove that tag: it moves as in 2
   (still in Bee). Then "unassign from all metas": it goes to general, in one move.
4. `!feeds <Aye code>`, `!solve X`, then `!remove_from <Aye code>`: the channel goes to
   the general area's solved section.
5. In Bee's own channel (a target puzzle) `!feeds <Aye code>` then `!remove_from <Aye
   code>`: Bee's channel stays in Bee's category.

*Review of the mini changes (pasted by the user, 2026-12-13): four findings, all true of the code.*
Built on branch `subpuzzle-stage-3`, not pushed:
- **1, lost ownership on a demote or swap: fixed.** A mini's tag now moves in one statement
  (`PuzzleJsonDb.move_subpuzzle_tag`), and a demote (`_demote_group_target`) and a convert
  back to a plain puzzle (`convert_to_puzzle`) move the minis into the parent's hidden group
  BEFORE they clear the target or delete the group (`_rehome_minis(..., hidden=True)`). A
  failure part-way leaves every mini with a parent, and a retry finds them all.
- **2, a Sheets failure while converting to a bare Group: fixed, as ruled** (user,
  2026-12-13: "2. First."). The parent is deleted whatever happens, so a mini whose delete
  failed loses its row and thread too (`_drop_mini_row`); a stray tab may be left.
- **4, a failed thread leaves a mini behind: fixed, as ruled** (user: "Match a regular
  puzzle"). A regular puzzle does not retry in the bot's own code (discord.py waits out a
  rate limit by itself): when its channel fails it takes the tab and the row back
  (`_cleanup_orphan_puzzle`) and reports the failure. `create_mini` now does the same, and
  puts back a hand-set Expect and the first mini's hidden group.
- **3, a hand-set Expect one out after a dashboard delete: fixed, by a rule** (user,
  2026-12-13: "Good rule"): **whatever changes or deletes a mini holds that mini's lock; the
  parent's lock is only for adding a mini.** Deleting one mini holds that mini's lock
  (`!delete_mini`, and now the dashboard's delete of a mini, which held the parent's).
  Deleting them all (`!delete_minis`, "Delete all minis"), or a puzzle together with its
  minis (`!delete_puzzle`, the dashboard's delete), holds the puzzle's lock and every
  mini's, in ONE acquisition (`locks.with_minis_lock_ids`), as the module's one-acquisition
  rule (H5) needs; not "each mini's in turn", which would nest locks. Example: Ann deletes
  mini 2 from the dashboard while Bob runs `!answers 2` in its thread: Bob's command waits,
  then is told the mini is gone, and the parent's Expect is right.
  Not covered: a group delete or a convert that deletes or re-homes minis still holds the
  group's members' locks only (`convert_lock_ids` does not list minis). A mini made between
  the read of the list and the lock is deleted without its own lock.
On test 2026-12-13 (pushed as staging `0495c3d1`, CI passed). The delete paths the lock rule
touches were run by the user and all complete as before: one mini (dashboard and
`!delete_mini`), all minis (dashboard and `!delete_minis`), a puzzle with minis. Not on live.
Otherwise not hand-tested: each of the other fixes is a failure path (a failed database write, Sheets call or thread
create) that cannot be produced on the test site by hand. Covered by tests that fail with
the fix removed; the tag move is tested against the real database.

*Name lists, stage 3 (dashboard): built 2026-12-14; layout approved from the before/after
pictures (user, 2026-12-14: "I like that"); merged and pushed.* The New puzzle and New group dialogs and the
Add mini box keep their one-line name box (Enter still creates); an "Add several at once" link,
or pasting text with line breaks, swaps in a multi-line box, one name per line (so a comma needs
no handling). The button then reads "Create 3 puzzles"; names that already exist and names
listed twice are noted under the box before anything is made; over 20 names the button is off.
On submit the dialog closes and ONE toast follows the lot, made one after another through the
existing single-create routes (no server change): green "Created 3 puzzles: …", or yellow with
"Not created: X (reason)" and a longer stay. A list takes the next free -N channel name without
asking, as a `!p` list does. `frontend/src/lib/nameList.ts`, `components/NameListField.tsx`.
Gates: vitest 921 passed (15 new, for the list logic), `tsc` clean. The field itself and the
three forms' wiring have no test: inspection and the pictures only. Guide text added; guide pictures 09 and 16
(the two dialogs, which now show the link) regenerated.

**Checked on test 2026-12-14** (staging `8ff9a545`, CI passed): all six checks below pass (user:
"All 6 passes"). Added afterwards at the user's request (2026-12-14): **Shift+Enter** in the
one-line box opens the several-names box with the typed name as its first line and the cursor on
the next; **Ctrl/Cmd+Enter** creates from either box; the link reads "Add several at once
(Shift+Enter)" (`nameKeyAction` in `lib/nameList.ts`, tested; driven once in a real browser
against the mocked dashboard: Alpha, Shift+Enter, Beta, Enter, Gamma gave three lines, "Create 3
puzzles" and the cursor in the box).

The checks: (1) New puzzle, one name, Enter: as before. (2) "Add several at
once", three names with one that exists: the note names it, the button says "Create 2 puzzles",
and one toast reports both. (3) Paste three lines into the one-line box: it becomes the
multi-line box. (4) New Group, several, type Metapuzzle: each gets its target. (5) Add mini
(under a puzzle's row and in its drawer), several: the minis appear, one toast. (6) A name that
fails on the server (a group whose name exists but is not on your board): yellow toast naming it,
the others made.

*The duplicate-name check leaves minis out: built 2026-12-14 on branch `name-lists`, not pushed.*
Found by the user testing lists: `!p Crossword` was refused because a MINI was called
Crossword. Ruled (user, 2026-12-13: "duplicate check ignores minis"): the rule stops the same
puzzle being added twice, so it stays between ordinary puzzles and no longer counts minis,
either way (`check_duplicates_in_hunt`): a mini's name never blocks a create or a rename, and
a mini being renamed is never blocked. Minis still have no rule among themselves. Dropping the
rule altogether was considered and not done: it is what refuses the second of two people
adding the same puzzle. To check on test: with a mini called "Crossword" under some puzzle,
`!p Crossword` creates a puzzle; a second `!p Crossword` is refused; in the mini's thread
`!rename_puzzle` to an ordinary puzzle's name is accepted.

*Name lists on test, as of 2026-12-14 (staging `743d1ade`).* Tried by the user: the group
commands with a list ("I've done group commands with a comma"), `!p` with a list (it is how the
mini name clash was found), all six dashboard checks, and Shift+Enter. NOT tried: `!add_mini`
with a list in Discord, and `!p` with a list in a mini's thread (stage 1 steps 7 and 8). The
dashboard's Add mini with several names was tried (check 5). Ship commit `92e3712c` built on
local main (parents live `7e83dc51` + staging `743d1ade`, tree == staging, no migration).

*LIVE 2026-12-14, in two pushes by the user, no migration.* Main `92e3712c` (parents `7e83dc51` +
staging `743d1ade`): the manual-untag channel move (rule 9), the four review fixes with the mini
lock rule, name lists in Discord and on the dashboard with Shift+Enter, the duplicate-name check
without minis. Then main `407566ba` (parents `92e3712c` + staging `b8981ec8`): quoted names in a
list, and distinct names for one puzzle's minis; the user tried both on test first ("Happy with
that on test and have pushed live"). Nothing from this batch is waiting. Open, unscheduled: the
cap of 20 names per line is still a guess; a group delete or convert does not hold minis' locks;
the dashboard's field and form wiring have no automated test.

*Minis of one puzzle have distinct names (user, 2026-12-14; built the same day).* The user made
One, Two, Three twice under one puzzle: six rows on its table and a tab called "One (2)"
("Probably shouldn't let this happen! Within one mini"). Minis had no name rule at all. Now a
mini's name must differ, ignoring case and spacing, from the other minis of the SAME puzzle
(`PuzzleService.mini_name_taken`): `create_mini` refuses with `mini_exists` before anything is
made (so `!add_mini`, the dashboard and lists all get it); `!rename_puzzle` and the dashboard's
rename refuse a sibling's name; a list marks such a name "already exists, will be skipped", in
Discord and in the dashboard's several-names box. Minis of different puzzles may share a name,
and a mini may still share one with an ordinary puzzle (ruled 2026-12-13). Existing duplicates
are left as they are. The dashboard rename's check has no test of its own (the command's has).
To check on test: under a puzzle with a mini "One", `!add_mini One` is refused;
`!add_mini One, Four` offers Create 1; renaming another mini of it to "one" is refused; a mini
"One" under a DIFFERENT puzzle is accepted.

Also tried by the user on test, 2026-12-14: `!add_mini` with a list, a list typed in a mini's
thread, and quoted names in a list all work.

*Name lists: quotes keep a name together (user, 2026-12-14; built the same day).* The user
tried `"…"` round a name with a comma and it was split. Now `!p "Hello, World", Alpha` is two
names and `!p "Hello, World"` one, made at once without the quotes, for `!p`, `!add_mini` and
the group commands (`split_names`, `NameList.single`). Quotes that protect no comma stay in the
name as before. `!add_mini` now takes the rest of the line as typed (`*, name`), as `!p` does:
taken word by word, Discord removed the quotes before a list could see them. Side effect for
one mini: `!add_mini "Foo" bar` used to make `Foo bar` and now makes `"Foo" bar`, and an
unclosed quote no longer makes Discord refuse the command. To check on test:
`!p "Hello, World", Alpha` offers Create 2 with "Hello, World" as one name;
`!add_mini "Salt, Pepper"` makes one mini, no prompt.

*Name lists, stage 2 (groups): built 2026-12-13, pushed in staging `b2645995`.*
`!new_group A, B, C` and every alias (`!g`, `!r`, `!mp`, `!cs`, `!ra`): the same confirm, with
the alias's type and target-puzzle name for each (`!r Alpha, Beta` makes targets "Alpha - meta"
and "Beta - meta"). A group whose name, or whose target puzzle's name, is taken is marked and
skipped. The prompt warns when the server has room for fewer groups than the list (five
channels and a category each, the command's own measure), and each group's room is checked
again as it is made. Gates: pytest 5766, ruff clean, basedpyright 0. Not tried against Discord.

Hand-test (test site, as an organiser; written from the code, not run). In a scratch hunt's
main channel:
1. `!mp Solo Meta`: created at once, no prompt (as before).
2. `!mp Alpha Meta, Beta Meta`: "Create 2 metapuzzles?" with **Create 2**, **One metapuzzle
   with the whole name**, **Cancel**. **Cancel**: nothing made.
3. The same, **Create 2**: two categories, each with its target channel; one reply.
4. `!r Gamma, Delta`, **Create 2**: targets named "Gamma - meta" and "Delta - meta".
5. `!g Loose Ends, Alpha Meta`: Alpha Meta is marked "already exists, will be skipped";
   **Create 1** makes only Loose Ends.
6. `!cs Salt, Pepper`, **One capstone with the whole name**: one capstone "Salt, Pepper".
7. As a non-organiser: `!mp A, B` is refused before any prompt.

*Name lists, stage 1: on test 2026-12-13 (pushed as staging `fc91ab15`), not yet checked.* `!p A, B, C` and
`!add_mini A, B, C` (design: `docs/superpowers/specs/2026-12-13-name-lists-design.md`). A line
with a comma is shown back and confirmed; the prompt always offers the whole line as one name.
A single name behaves exactly as before, except that `!add_mini` now says "Discord would not
create its thread" instead of raising when the thread fails. The cap of 20 names is a guess.
Gates: pytest 5756, ruff clean, basedpyright 0. Not tried against Discord.

Hand-test (test site; written from the code, not run). In a scratch hunt, in the hunt's channel:
1. `!p Solo`: created at once, no prompt (as before).
2. `!p Alpha, Beta, Gamma`: "Create 3 puzzles?" listing the three, with **Create 3**,
   **One puzzle with the whole name**, **Cancel**. Press **Cancel**: "Cancelled. Nothing was
   created.", and no channel appears.
3. The same line, **Create 3**: three channels and sheets, in the order typed, and one reply
   "Created 3 puzzles: …" with a link to each channel.
4. `!p Alpha, Delta`: the prompt says "Create 1 puzzle?" and marks Alpha "already exists,
   will be skipped". **Create 1** makes only Delta.
5. `!p Hello, World`, **One puzzle with the whole name**: one puzzle named "Hello, World".
6. `!metapuzzle Round One`; in its channel `!p Echo, Foxtrot`, **Create 2**: both land in Round
   One's category and are tagged into it.
7. In Echo's channel: `!add_mini One, Two, Three`, **Create 3**: three threads, the pinned mini
   list shows all three, one reply.
8. In mini One's thread: `!p Golf, Hotel`: one prompt with **2 new minis of Echo**,
   **2 puzzles in Round One**, **One puzzle with the whole name**, **Cancel**. Try the first
   (two more minis of Echo), then again with the second (two puzzles in Round One).
9. In Round One's channel `!p India, Juliet`, and leave the prompt open. On the dashboard,
   change the status of Round One's own puzzle: it saves at once (no lock is held while the
   bot waits). Then **Cancel**.
10. `!p` followed by 21 names separated by commas: refused, nothing created.

*Stage 3a hand-test (test site; written from the code; run 2026-12-13, see above).* Do 3 to 6 first: they
rest on locks and live Sheets the suite only mocks.

Setup, in a scratch tabs hunt: `!metapuzzle Cap` (group C); `!metapuzzle Round A` (group A,
target "Round A"); in Round A's channel `!add_mini One`, `!add_mini Two`. In One's thread and
in Two's thread: `!clue seen here` then, on the dashboard's evidence panel, assign each clue
to Cap. Cap's tab now has a row from each mini.

1. In any puzzle's channel `!puzzle Plain`, then in Plain's channel `!type Logic`, then
   `!add_mini Kid`. Plain's Type still reads Logic (drawer and `!info`); Kid's Type is empty.
2. Open Kid in the dashboard drawer: the Type row is there and can be set.
3. `!make_minimeta` and `!remove_minimeta`: the bot does not answer either (unknown command).
4. In Round A's channel `!solve_mini 1 ALPHA`: replies "Solved mini #1: **ALPHA**", the
   pinned mini list shows it solved. `!unsolve_mini 1` undoes it. `!solve_mini 9 X` replies
   "No mini #9".
5. In Round A's channel `!delete_mini 2` and leave the Yes/No prompt open. Meanwhile, on the
   dashboard, set Round A's status: it saves at once (before, it waited for the prompt).
   Answer No: nothing deleted.
6. `!delete_group` on Round A (or delete it from the dashboard). On Cap's tab both minis'
   clue rows are gone. (Before: they stayed until Cap's next refresh.)
7. Repeat the setup with a group made by `!r Round B`, minis and clues as above, then convert
   Round B to a bare Group. Cap's tab loses those rows.

**Given answers: what is left to check on test, in one run (2026-12-18).** This replaces the five per-stage
scripts below for the purpose of finishing the hand-test: it takes out what has passed, folds the rest
into one order with one main setup, and is written for the code as it is on staging f8da88b1. Like the scripts it
is built from, it was **written from the code and has not been run**: a step that misbehaves may be the script.
Where the code leaves a thing open (what Sheets itself does, timing) the check says so: write down what you see.

*Already passed (user, 2026-12-18), so not repeated:* all of stage 1; stage 2 checks 1 to 11; and, from stage 5,
that minis get their tables and that a rebuild lays out existing minis. *Left out because the browser tests now
cover it:* the dialog's own behaviour in stage 4 (taps, menus, Escape layering, Expect entry, the keyboard, the
over-fill question's wording). What stays is what needs the real server, Discord, a real spreadsheet, two real
tabs or a real phone.

*Reading the sheet.* The matching tab `Matching (<puzzle>)` has C1 "Answers still needed" and E1 "Unplaced", an
upper table of minis (Mini, Answer, Assigned, Expected, Need, Notes) and a lower table of given answers (Given
answer, Length, Assigned to, Notes). A mini's own tab has, under its header, a table Answer, Length, Notes, with
grey cells below it. Sheets are refreshed in the background a few seconds after each change: **wait about five
seconds before reading one.**

*Do first:* A2, B2, B3, E3 and G2. They rest on what Google Sheets itself does and nothing automated covers them.

**Part A. Setup, givens first.** In the bot channel `!hunt Given Final:https://example.com, tabs`. In the new
hunt's channel `!use_solved_sheet`, then `!p Soup Test`. Open the hunt's spreadsheet and keep it open. You need an
organiser or admin for the rebuilds, renames and deletes.

A1. **Before any given answer.** In Soup Test's channel `!list_sheets`: ":x: No additional sheets found!". No tab
    named `Matching (Soup Test)`.
A2. **The matching tab appears.** `!add_given` followed by eight lines (Shift+Enter between them): ARIEL, BAKER,
    CAROL, DELTA, EMBER, FLINT, GOLF, MOCK TURTLE SOUP. Reply "Added 8 given answers." Within a few seconds a tab
    `Matching (Soup Test)` appears directly after Soup Test's own tab: column A hidden; C1 0, E1 8; the lower
    table lists the eight in order with lengths 5, 5, 5, 5, 5, 5, 4, 14; nothing grey; the upper table has no mini
    rows yet. Soup Test's pinned message lists it under "Extra sheets" and its dashboard drawer under **Sheets**,
    with no reload (note it if either needs one). `!givens` gives the same reply as `!given` (the new alias).
A3. **Minis made after the givens are ready from the start.** `!add_mini Split Pea`, `!add_mini Oxtail`,
    `!add_mini Mock Turtle` (minis 1, 2, 3). Each mini's tab: header (title, link) starting in column B, column A
    hidden, and under the header an empty table Answer, Length, Notes with grey cells below it. The matching tab's
    upper table now lists the three in that order, Assigned 0, and their names are links to their tabs. The
    drawer, left open, gains the **Sort onto minis** button without a reload (note it if it needs one).

**Part B. Placing from Discord, watching the matching tab and the minis' own tabs.** All in Soup Test's channel
unless it says otherwise.

B1. **A first answer.** `!feeds Oxtail BAKER` (":white_check_mark: `BAKER` is now on Oxtail."). Matching tab:
    BAKER's Assigned to reads Oxtail and its row is grey and italic; Oxtail Assigned 1; E1 7. Oxtail's own tab:
    one row, BAKER, 5. Now type "anagram?" in BAKER's Notes cell on Oxtail's tab, and type "mine" in the grey cell
    directly under BAKER.
B2. **Do first. A later answer that sorts above it.** `!feeds Oxtail ARIEL`. Oxtail's tab reads ARIEL then BAKER
    (the list's order, not the order placed); "anagram?" is still beside BAKER; "mine" has moved down one row and
    was not overwritten. If the table does not change, look in `discord.log` for a 400 from Sheets.
B3. **Do first. Move, then two minis.** `!feeds_only "Split Pea" ARIEL` (":white_check_mark: `ARIEL` is now on
    Split Pea only."): Oxtail's tab reads BAKER only, its note still beside it; Split Pea's reads ARIEL. Then
    `!feeds 1 BAKER`: Split Pea's tab reads ARIEL, BAKER; Oxtail's still BAKER; the matching tab's BAKER row
    reads "Split Pea, Oxtail" (mini order). Delete your "mine" cell now.
B4. **Expected counts and over-fill.** In Oxtail's thread `!feeders 2` (":white_check_mark: Oxtail now expects 2
    given answers."): Oxtail Expected 2, Need 1; C1 1. `!feeders 3?`: Expected `3?`, Need 2; C1 2 (a guess
    counts). `!feeders 2` again. In Soup Test's channel `!feeds Oxtail DELTA`: Oxtail Assigned 2, Need 0; C1 0;
    Oxtail's tab reads BAKER, DELTA. `!feeds Oxtail EMBER`: two lines, the second "⚠ Oxtail now has 3 of an
    expected 2."; Need -1; C1 stays 0. `!remove_from Oxtail EMBER` (":white_check_mark: `EMBER` is off Oxtail."):
    Oxtail's tab is BAKER, DELTA again.
B5. **Feeds nothing.** `!feeds_nothing CAROL`: CAROL's Assigned to reads "Feeds nothing", grey; E1 4. CAROL is in
    no mini's own table.
B6. **`!given` and the sheet agree.** `!given` replies:
    ```
    Given answers (8):
    1. `ARIEL` → Split Pea
    2. `BAKER` → Split Pea, Oxtail
    3. `CAROL` (feeds nothing)
    4. `DELTA` → Oxtail
    5. `EMBER`
    6. `FLINT`
    7. `GOLF`
    8. `MOCK TURTLE SOUP`
    ```
    Matching tab: Split Pea Assigned 2; Oxtail 2, Expected 2, Need 0; Mock Turtle 0; C1 0, E1 4.
B7. **An answer on the list twice (new reply).** `!add_given BAKER`: the bot says BAKER is already on the list
    and offers **Add all**, **Add without duplicates**, **Cancel**. Click **Add all**. Then `!feeds 3 BAKER`:
    the reply names BAKER as being on the list more than once, says nothing changed and points to the dashboard
    or `!remove_given`; it must not complain about a group. `!given` shows the second BAKER as number 9. Remove
    it: `!remove_given 9` (if the bot asks which, it is the unplaced one). `!given` is as in B6 again.

**Part C. Notes, edits and the filter on the matching tab.**

C1. **Notes stay beside their row.** On the matching tab type "ask Bob" in the Notes cell of BAKER's row (lower
    table) and "needs stew" in Oxtail's Notes (upper). Add a column of your own to the right of Notes in the lower
    table, headed "Mine", with "x1" in BAKER's row and "x2" in CAROL's (watch that it does not shift the upper
    table's Notes column; if Sheets will not let you add it, say so). Then, waiting a few seconds after each, and
    checking each time that every note is still beside the same answer:
    a. `!edit_given BAKER = BAKER TWO` ("Changed given answer `BAKER` to `BAKER TWO`."): the row reads BAKER
       TWO, length 8. On Split Pea's and Oxtail's own tabs the row reads BAKER TWO, 8, in the same place, and
       "anagram?" is still beside it on Oxtail's.
    b. `!remove_given FLINT` ("Removed given answer `FLINT`."): its row goes and the rows below move up.
    c. `!add_given HOTEL` ("Added 1 given answer."): a new last row, HOTEL, 5, blank. E1 4.
C2. **The filter and its warning.** In the lower table filter "Assigned to" by condition, Is empty: EMBER, GOLF,
    MOCK TURTLE SOUP and HOTEL show. `!feeds 3 EMBER`: EMBER reads Mock Turtle and turns grey (whether Sheets
    hides it at once is Sheets' to decide: note which); G1 stays blank. `!remove_from 1 ARIEL`: ARIEL is now
    unplaced but hidden, so G1 should read "⚠ 1 unassigned hidden by a filter - reapply it" (if it stays blank,
    note it). Reapply the filter: ARIEL shows, G1 blank. Clear the filter. Then `!feeds 1 ARIEL`: on Split Pea's
    own tab ARIEL goes back in **above** BAKER TWO.

    State after Part C. List: ARIEL, BAKER TWO, CAROL, DELTA, EMBER, GOLF, MOCK TURTLE SOUP, HOTEL. ARIEL on
    Split Pea; BAKER TWO on Split Pea and Oxtail; CAROL feeds nothing; DELTA on Oxtail; EMBER on Mock Turtle;
    GOLF, MOCK TURTLE SOUP and HOTEL unplaced. Split Pea 2; Oxtail 2 (Expected 2, Need 0); Mock Turtle 1.
    C1 0, E1 3.

**Part D. The dashboard dialog on the real server.** As an ordinary member (the team role, not an organiser)
unless it says otherwise. Open Soup Test's drawer and click **Sort onto minis**. The dialog always opens on the
**Unplaced** filter: set it to **All** each time you open it.

D1. **It agrees with the sheet.** Badges `Still needed 0`, `Unplaced 3`. The On column matches the state above;
    minis: Split Pea 2, Oxtail 2 (Expect 2, Need 0), Mock Turtle 1; the Feeds nothing row says 1. There is an
    **Open matching tab** link and no **Rebuild tab** button.
D2. **Place and move, with the sheets following.** Tap GOLF, then Mock Turtle: it shows at once. Within a few
    seconds the matching tab agrees and Mock Turtle's own tab reads EMBER, GOLF. Tap GOLF, then Split Pea: GOLF
    moved (not added); Mock Turtle's tab reads EMBER; Split Pea's reads ARIEL, BAKER TWO, GOLF.
D3. **Over-fill.** Tap MOCK TURTLE SOUP, then Oxtail (2 of a confirmed 2): a question "Oxtail expects 2 given
    answers and already has 2. Place MOCK TURTLE SOUP there anyway?". Close it with the X: nothing placed. Tap
    them again and click **Place anyway**: Oxtail Assigned 3, Need `1 over`; Oxtail's tab reads BAKER TWO, DELTA,
    MOCK TURTLE SOUP (14).
D4. **Expect from the dashboard.** Click Mock Turtle's Expect cell, type `2?`, Enter: Expect `2?`, Need `1?`,
    `Still needed 1`. The matching tab shows `2?` and C1 1 after a few seconds.
D5. **Escape, as it feels.** Tap an answer and press Escape: the selection clears and the dialog stays. Press
    Escape again: the dialog closes and the drawer stays open. Note anything else.
D6. **Two browser tabs.** Open the dashboard in two tabs, A and B, each with the dialog open on **All**.
    a. In A tap HOTEL, then Mock Turtle. Within a moment B shows it, with Mock Turtle Assigned 2.
    b. In B tap HOTEL (selected). In A click HOTEL's **⋯**, **Remove**. In B the row disappears and the selection
       clears, with no error. In A close the dialog, and in the drawer **Add more**, `HOTEL`, **Add**. Reopen the
       dialog (All): HOTEL is back, last, unplaced, in both tabs. Close B.
D7. **Ten placements as fast as you can.** As an organiser in Soup Test's channel `!add_mini Spare` (mini 4; its
    tab has the empty table from the start). In the dialog tap the **Spare** row (fill mode), then tap as fast as
    you can: ARIEL, BAKER TWO, DELTA, EMBER, GOLF, MOCK TURTLE SOUP, HOTEL (seven adds), then ARIEL, BAKER TWO,
    DELTA again (three take-offs). There should be **no flicker** (a row appearing, vanishing and appearing
    again): note any. Spare ends with Assigned 4. Click **Done**. Wait ten seconds: Spare's own tab reads EMBER,
    GOLF, MOCK TURTLE SOUP, HOTEL in that order with no blank or doubled row, and the matching tab and `!given`
    agree. Then `!delete_mini 4`, **Confirm delete**: Spare's row and tab go and nothing else changes.
D8. **A phone.** On a real phone open the dialog: it fills the screen, with tabs `Answers` and `Minis`. Set
    **All**, tap HOTEL: a panel slides up titled "Place HOTEL" listing the minis and **Feeds nothing**. Tap
    Split Pea: placed, the panel closes. The ⋯ buttons are big enough to tap. Note what the back gesture does
    with the dialog open.
D9. **A failed request (optional; it stops the test bot).** Only on the test host, as the test site's user
    `puzzbot-test` and never the live user (check with `whoami`): `systemctl --user stop puzzbot`. In the dialog
    (All) tap GOLF, then Oxtail: it shows for a moment, goes back, and a red message appears. Write down what it
    says. Then straight away `systemctl --user start puzzbot`, wait for the bot and reload the dashboard.

    State after Part D (if D8 was done; without it HOTEL is unplaced and Split Pea has 3). ARIEL, BAKER TWO,
    GOLF and HOTEL on Split Pea (4); BAKER TWO, DELTA and MOCK TURTLE SOUP on Oxtail (3, Expect 2, `1 over`);
    EMBER on Mock Turtle (1, Expect `2?`); CAROL feeds nothing.

**Part E. Repairs.** As an organiser. Note the matching tab's id: the number after `gid=` with the tab open (N).

E1. **It cannot be removed.** `!list_sheets` lists "Matching" as sheet 1. `!remove_sheet 1`: ":x: The matching
    tab belongs to this puzzle's given answers and can't be removed." The drawer's **Sheets** entry for it has no
    remove control.
E2. **A table renamed by hand.** Rename the matching tab's lower table to "My answers". `!remove_from 2 DELTA`:
    the upper table updates (Oxtail Assigned 2) and the lower one does not; nothing is said in Discord. In the
    dialog click **Rebuild tab** (organiser): a yellow message, "The matching tab's answers table has been renamed
    or deleted, so it wasn't updated. Rename it back to GivenAnswers N, or delete the tab and it will be made again
    (notes typed on it are lost)." (reworded 2026-12-18 after the first wording was seen on test).
    `!rebuild_matching`: ":warning: Matching tab for Soup Test only partly reconciled." and the same sentence on
    the next line. Rename the table back to exactly
    `GivenAnswers N`, type "oops" over C1, and click **Rebuild tab**: green "Matching tab rebuilt."; DELTA's row
    is right and C1 is a formula again. A non-organiser must not see **Rebuild tab**.
E3. **Do first. The matching tab's tables lost, the minis still served (new behaviour).** Turn both tables on the
    matching tab back into plain cells (each table's menu, convert to range; if Sheets offers nothing that keeps
    the cells, skip to E4). `!feeds 2 DELTA`: nothing on the matching tab is overwritten, **but Oxtail's own tab
    still gains DELTA**, in order (BAKER TWO, DELTA, MOCK TURTLE SOUP). `!rebuild_matching`: ":warning: Matching
    tab for Soup Test only partly reconciled." and, on the next line, "The matching tab has lost its tables, so
    nothing on it was updated. To start it again, delete the tab and it will be made again (notes typed on it
    are lost)."
E4. **The tab deleted by hand.** Delete the matching tab (right-click, Delete). `!feeds 3 GOLF`: within a few
    seconds the tab is made again directly after Soup Test's tab, with every row and no notes; `!list_sheets`
    still lists exactly one sheet. Then `!remove_from 3 GOLF`.
E5. **A mini's own table repaired.** On Split Pea's tab delete one row of its table by hand, then
    `!rebuild_matching`: ":white_check_mark: Matching tab for Soup Test reconciled." and the row is back in its
    place.

**Part F. Renames, solving and moving.**

F1. **Rename a mini.** In Oxtail's thread `!rename_puzzle Oxtail Broth`: the matching tab's Oxtail row and the
    "Assigned to" cells read Oxtail Broth; on the mini's own tab the title in the header changes **in its own
    cell** (column B side, nothing written into column A) and its table is untouched. `!rename_puzzle Oxtail`.
F2. **Rename the puzzle.** In Soup Test's channel `!rename_puzzle Big Soup`: the matching tab's title becomes
    `Matching (Big Soup)`; its content is unchanged. `!rename_puzzle Soup Test`.
F3. **Solve and unsolve a ready mini.** `!solve_mini 2 STEW` (":white_check_mark: Solved mini #2: **STEW**"):
    the matching tab's Oxtail row shows STEW under Answer. On Oxtail's own tab the answer and the solved colour
    are in the header where they belong, one column right of a plain puzzle's, with nothing in column A; note
    whether the tab moved to the solved spreadsheet. Its table is still there with its three rows. Then
    `!remove_from 2 DELTA`: Oxtail's table loses DELTA wherever the tab now is. `!unsolve_mini 2`
    (":white_check_mark: Mini #2 unmarked as solved."): the header goes back, the table is intact.
F4. **Solve and unsolve the puzzle.** `!solve PLUM` (if the bot asks, choose Solve; if it refuses because of
    unsolved minis, say so). Soup Test's own tab and the matching tab move to the solved spreadsheet and turn
    green; the matching tab's rows 1 and 2 are untouched and its tables carry the new gid in their names. Note
    where the minis' tabs are. `!feeds 3 GOLF` from the channel: the matching tab in the solved spreadsheet and
    Mock Turtle's own tab both update. `!unsolve`: the tabs come back, the green goes, and `!remove_from 3 GOLF`
    still updates both.

**Part G. Minis first.** In the same hunt `!p Leek Test`, then in its channel `!add_mini Leek One` and
`!add_mini Leek Two`. In Leek One's tab type a few values in the grid below the header and a formula that refers
to one of them (for example `=B8&"!"` in C8).

G1. **Before any givens, nothing has changed.** Leek One's header is in column A and there is no table.
G2. **Do first. The givens arrive.** In Leek Test's channel `!add_given echo, foxtrot`. Within a few seconds
    both minis' tabs gain the columns at the left: Leek One's values and formula are four columns to the right
    and the formula gives the same result; the header is in column B with the title, the link and the line
    naming Leek Test all present; the empty table is under it. `!add_given golf` moves nothing further.
G3. **Full header style.** In the hunt's channel `!update_settings header_style full`, then `!p Chard Test`,
    two minis, type in one mini's tab as above, then `!add_given india, juliet` in Chard Test's channel. The
    same as G2, with the full header: check the title, the link and the line naming Chard Test are all still
    there after the shift, one column right. Then `!feeds 1 INDIA`: the mini's table gains INDIA. Put the style
    back: `!update_settings header_style compact`.
G4. **A puzzle with no given answers is untouched.** Any puzzle with minis and no given answers: its minis'
    tabs have no table and the header in column A.

**Part H. A files hunt (one spreadsheet per puzzle), the short core.** `!hunt Given Files:https://example.com`,
then in its channel `!p Soup Test`. In Soup Test's channel `!add_given ariel, baker, carol`, then
`!add_mini Split Pea` and `!add_mini Oxtail`. Open Soup Test's own file.

H1. **Where things are.** `Matching (Soup Test)` is in Soup Test's own file directly after its main tab; the two
    minis' tabs are in the same file, each with the empty table.
H2. **Place, note, move.** `!feeds Oxtail BAKER`, then `!feeds Oxtail ARIEL`: Oxtail's tab reads ARIEL, BAKER.
    Type "ask Bob" in BAKER's Notes on the matching tab, then `!feeds_only 1 BAKER`: the note is still beside
    BAKER on the matching tab; Oxtail's tab reads ARIEL; Split Pea's reads BAKER.
H3. **The tab deleted by hand.** Delete the matching tab, then `!feeds 1 CAROL`: it is made again in the same
    file. If you see two matching tabs, or two entries in `!list_sheets`, say so.
H4. **Solve.** `!solve PLUM`: the file moves to the hunt's Solved folder (same file, same link); the matching tab
    stays in it and turns green. `!feeds 2 CAROL` still updates it and Oxtail's tab. `!unsolve`: the file moves
    back.
H5. **The file poller.** Wait five minutes, then `!list_sheets`: still one "Matching", and the drawer's Sheets
    section shows it once with no remove control. The minis' tabs are not listed as solvers' tabs.

**Part J. A puzzle and its minis stay together (added 2026-12-20; do it before Part I).** Written from the code
and not run. In the tabs hunt, Given Final (it has a solved spreadsheet): `!p Stew Test`, then in its channel
`!add_given kilo, lima`, `!add_mini Stew One`, `!add_mini Stew Two`, `!add_mini Stew Three`.

J1. **Where new tabs go.** In the live spreadsheet the order is Stew Test, `Matching (Stew Test)`, Stew One, Stew
    Two, Stew Three: the matching tab directly after the main tab, the minis after it, all beside their parent
    and not at the far end of the spreadsheet.
J2. **Solve a mini first.** `!solve_mini 1 ONE`: Stew One's tab turns green and shows its answer in the header,
    and **stays in the live spreadsheet** with Stew Test, moving only to the end of the block: Stew Test,
    `Matching (Stew Test)`, Stew Two, Stew Three, Stew One. It is not in the solved spreadsheet. Then `!p Next
    Test` in the hunt's channel: its tab goes after Stew One, not in among Stew Test's tabs. `!unsolve_mini 1`
    puts Stew One back before any solved mini; `!solve_mini 1 ONE` again for the checks below.
J3. **Solve the puzzle.** `!solve PLUM` in Stew Test's channel. Stew Test's tab and the matching tab move to the
    solved spreadsheet at once; within a few seconds all three minis' tabs follow, after it, the unsolved ones
    first. Stew One is still green there; Stew Two and Stew Three keep their normal colour (they are not solved). None is left in the live
    spreadsheet. The links to the minis in the matching tab's upper table, on the dashboard and in each mini's
    pinned message open the tabs in the solved spreadsheet.
J4. **Work on a mini while it is over there.** `!feeds 2 KILO`: Stew Two's own table, now in the solved
    spreadsheet, gains KILO. In Stew Three's thread `!add_sheet Scratch`: the new tab is made in the solved
    spreadsheet beside Stew Three, and its link in `!list_sheets` opens. `!solve_mini 2 TWO`: its tab turns
    green there. Each mini's header still has the line naming Stew Test, and its link opens Stew Test's tab.
J5. **Unsolve the puzzle.** `!unsolve`: Stew Test's tab and the matching tab come back to the live spreadsheet,
    and within a few seconds all three minis' tabs come back beside it, with their colours and tables as they
    were (Stew One and Stew Two green, Stew Three plain).
J6. **A mini made while the puzzle is solved.** `!solve PLUM` again, wait for the minis to follow, then
    `!add_mini Stew Four`: its tab appears in the live spreadsheet for a moment and then joins the others in the
    solved one. `!unsolve` brings all four back.
J7. **Files hunt, unchanged.** In Given Files, a puzzle with minis: solve a mini (its tab goes to the end of the
    file, green), solve the puzzle (the whole file moves to the Solved folder). The same as before this change.
    New here: with given answers on the puzzle, a new mini's tab is made after `Matching (...)`, not before it.

**Part I. Deleting, and the server checks.** Back in the tabs hunt, Given Final.

I1. **Delete a mini.** Type "stays" in Oxtail's Notes on the matching tab. `!delete_mini 1`, **Confirm delete**
    (":white_check_mark: Deleted mini-puzzle **Split Pea**."): Split Pea's row and tab go; the answers that were
    only on it are blank and no longer grey; "stays" is still beside Oxtail.
I2. **Delete them all.** `!delete_minis`, **Confirm delete**: the upper table has no mini rows; the lower table
    keeps every answer, every Assigned to blank except CAROL's "Feeds nothing"; `!given` shows none with an
    arrow. The matching tab stays.
I3. **On the server (you, as root, never an agent).** `ops/subpuzzle/check-2a.sh post puzzbot_new_test`: every
    "must be empty" query is empty.
I4. **Delete the puzzles.** `!delete_puzzle` and confirm for Soup Test (both hunts), Leek Test and Chard Test.
    No `Matching (...)` tab is left in the tabs hunt's spreadsheet. Then on the server
    ``SELECT COUNT(*) FROM additional_sheets WHERE given_matching <> 0;`` reads 0 (unless another puzzle on the
    test site holds given answers), and no "background refresh_given_matching_tab" line follows in
    `discord.log`.

*Optional, the load.* Around D7, on the test host: `curl -s 127.0.0.1:9102/metrics | grep
puzzbot_web_requests_total` before and after, and the same for `puzzbot_google_requests_total`. The placement
route should move by ten; the hunt board's route by about ten for each OTHER dashboard tab open and by very
few for the tab doing the tapping; the Sheets count by a handful, not by tens.

**Given answers, stage 1: to check on test.** The setup below has not been run. It was written
from the code (command names, reply wording and button labels read from `bot/cogs/puzzles.py`
and `frontend/src/components/GivenAnswersSection.tsx`) and from the header of
`migrations/081_given_answers.sql`. If a step does not behave as written, note it and say so.
"Do first" marks checks 3, 4 and 5: they rest on behaviour the automated tests only reach
through a mocked Discord or a local database, so only a real run proves them.

*Where it stands.* Built on branch `given-answers-1` (not merged, not pushed). Stage 1 covers
the list only: a puzzle can hold given answers (a pasted list it hands out), which never count
as its own answers. Sorting them onto minis is stages 2 to 4, still to come. Design:
`docs/superpowers/specs/2026-12-17-given-answers-design.md`.
**Fix forward only:** code from before migration 081 reads a given answer as one of the puzzle's
own answers, so once a site holds any, never roll the code back.

*Order.* Before the push to test: the pre-flight half of check 1. After the push: the post-check
half of check 1 (before any given answer exists, so it reads 0), then build the setup, then do
checks 3, 4 and 5 first, then the rest in number order.

*Setup (a scratch hunt on the test site; build it after the push to test).* In the bot channel
`!hunt Given One:https://example.com, tabs`. In the new hunt's channel `!p Soup Test`. In Soup
Test's channel `!add_mini Oxtail`. Find the puzzle's id with
`SELECT id, name FROM puzzles WHERE name IN ('Soup Test','Oxtail')`. Open the dashboard on the
hunt, and keep a second dashboard tab on it for check 9.

State after the setup: Soup Test is an ordinary unsolved puzzle expecting one answer, with one
mini, Oxtail, and no given answers.

1. **Pre-flight and post-check queries (the header of `081_given_answers.sql`).** Before the
   push, on test and on live, run `SHOW COLUMNS FROM puzzle_answers LIKE 'given';`: expect 0
   rows. After the deploy to test has finished, run
   ``SELECT COUNT(*) FROM puzzle_answers WHERE `given` <> 0;``: expect 0 (run it before check 2,
   or the count will not be 0). After the push `SHOW COLUMNS ...` returns one row. This script is
   for the test site: live does not get this branch until it is merged and shipped later, and the
   same post-check is run on live after that live ship.
2. **Add six.** In Soup Test's channel type `!add_given` followed by six lines: ARIEL, BAKER,
   CAROL, DELTA, EMBER, FLINT (Shift+Enter between lines). The reply is "Added 6 given
   answers." `!given` replies "Given answers (6):" then lines like 1. `ARIEL` to 6. `FLINT` in that
   order.
3. **Do first. Still unsolved.** With the six given: Soup Test's pinned message, its board card
   on the dashboard and its sheet header all still read unsolved, 0 of 1 answers, and none shows
   a given answer.
4. **Do first. A solve does not touch them.** `!solve PLUM`: the puzzle solves as normal
   (channel moves to solved, sheet header shows PLUM only). `!given` still lists all six.
   `!unsolve`: the puzzle reopens. `!given` still lists all six.
5. **Do first. Own answers and given answers stay apart.** `!add_answer PLUM` (solves it), then
   `!remove_answer PLUM` and confirm **Take back and reopen**. After each, `!given` still lists
   the six, and `!answers` never shows a given one (only PLUM, or nothing).
6. **Duplicates.** Type `!add_given` with the lines ARIEL, BAKER, GOLF. The bot asks "These are
   already on the list or repeated: `ARIEL`, `BAKER`. Are you sure?" with **Add all**,
   **Add without duplicates**, **Cancel**. Click **Add without duplicates**: "Added 1 given
   answer." and `!given` lists seven, GOLF last, ARIEL and BAKER once each.
7. **Not on a mini.** Open Oxtail's thread and type `!add_given ZULU`. The reply is
   ":x: Given answers go on the main puzzle, not a mini. Run this in the puzzle's channel." and
   nothing is added (`!given` in Soup Test's channel still lists seven).
8. **Dashboard drawer.** Open Soup Test's drawer: a "Given answers (7)" section sits after Minis
   and before Images, with the seven chips in order (Oxtail's drawer has no such section). Click
   **Add more**, paste HOTEL, INDIA, JULIET on separate lines and click **Add**: the three chips
   appear at once (ten). Click the EMBER chip (it opens a small menu with **Edit** and
   **Remove**), click **Edit**, change it to EMBER TWO and **Change**.
   Click FLINT, **Remove**. Reload the page and reopen the drawer: the list is as you left it
   (nine chips: ARIEL, BAKER, CAROL, DELTA, EMBER TWO, GOLF, HOTEL, INDIA, JULIET).
9. **Second tab.** With the second dashboard tab open on the same hunt, in the first tab add
   KILO, edit CAROL to CAROL TWO and remove DELTA. The second tab's drawer shows each change
   without a reload. The list is now nine: ARIEL, BAKER, CAROL TWO, EMBER TWO, GOLF, HOTEL,
   INDIA, JULIET, KILO.
10. **Discord edits.** `!remove_given 2` replies "Removed given answer `BAKER`." (position 2 in
    the current list). `!edit_given ARIEL = ARIEL B` replies "Changed given answer `ARIEL` to
    `ARIEL B`." `!given` shows both changes, and the dashboard drawer shows them too. The list is
    now eight: ARIEL B, CAROL TWO, EMBER TWO, GOLF, HOTEL, INDIA, JULIET, KILO.
11. **Never in matching.** On the hunt's dashboard open **Matching** and the Meta Matching tab
    of the hunt's spreadsheet: no given answer (ARIEL B, CAROL TWO and so on) appears anywhere.
12. **Delete the puzzle.** Delete Soup Test (**Delete puzzle…** in its drawer): no error, and
    `SELECT COUNT(*) FROM puzzle_answers WHERE puzzle_id = <Soup Test id>;` is 0 (the post-check
    count for it).

**Given answers, stage 2: to check on test.** Written from the code (command names, reply wording
and button labels read from `bot/cogs/puzzles.py`; the replies are the ones
`tests/test_given_placement_commands.py` asserts) and **not run**. Stages 2 to 4 are being built
before any of them is hand-tested (user's choice, 2026-12-17), so this script runs after stage 1's.
If a step does not behave as written, note it and say so.

*Where it stands.* Branch `given-answers-2`, stacked on `given-answers-1` (not merged, not pushed).
No migration in this stage (stage 1's 081 already added the columns). Not in it: the sheet tab
(stage 3) and the dashboard panel for sorting (stage 4); the drawer's Given answers section is
unchanged, so every placing step here is a Discord command. Design:
`docs/superpowers/specs/2026-12-17-given-answers-design.md`, examples B to E, H and I.

*Order.* The state builds from one check to the next, so run them in number order. **Do first**
marks 5, 6, 8, 10 and 11, the ones that rest on real Discord threads, locks and buttons that the
automated tests only mock: do not skip those. 7 and 9 only look, and can be done any time before 11.

*Setup (a scratch hunt on the test site; after the push to test).* In the bot channel
`!hunt Given Two:https://example.com, tabs`. In the new hunt's channel `!p Soup Test`. In Soup
Test's channel `!add_mini Split Pea`, then `!add_mini Oxtail` (so Split Pea is mini 1 and Oxtail is
mini 2; `!list_minis` shows them). Then `!add_given` followed by six lines: ARIEL, BAKER, CAROL,
DELTA, EMBER, FLINT (Shift+Enter between lines); the reply is "Added 6 given answers." Do not solve
anything: Soup Test's own answers stay empty and it stays unsolved. Find the ids with
`SELECT id, name FROM puzzles WHERE name IN ('Soup Test','Split Pea','Oxtail')` (write down Split
Pea's and Oxtail's). You need two people in the channel for check 10, and an organiser or admin
for checks 11 and 12.

State after the setup. Soup Test: unsolved, no own answers, six given answers, none placed.
Split Pea: nothing. Oxtail: nothing, no expected count. (The first placement or expected count on
a mini makes that mini's hidden group; nothing shows it.)

Below, "Placed:" is the state after the check: which given answers are on which mini
(`!given` lists them in the order of the list, a mini's name after the arrow, minis in number order).

1. **Place by name and by number.** In Soup Test's channel `!feeds Oxtail ARIEL`: ":white_check_mark:
   `ARIEL` is now on Oxtail." Then `!feeds 1 BAKER`: ":white_check_mark: `BAKER` is now on Split
   Pea." Then `!feeds Oxtail ARIEL` again: ":information_source: `ARIEL` is already on Oxtail." and
   nothing changes. Placed: Split Pea: BAKER. Oxtail: ARIEL.
2. **Two minis, then move.** `!feeds Split Pea ARIEL` (no quotes needed): ":white_check_mark: `ARIEL` is now on
   Split Pea." Placed: Split Pea: ARIEL, BAKER. Oxtail: ARIEL. Then `!feeds_only Split Pea ARIEL`:
   ":white_check_mark: `ARIEL` is now on Split Pea only." Placed: Split Pea: ARIEL, BAKER. Oxtail:
   nothing. Then move it back with `!feeds_only Oxtail ARIEL`: ":white_check_mark: `ARIEL` is now on Oxtail
   only."
   Placed: Split Pea: BAKER. Oxtail: ARIEL.
3. **Take off.** `!remove_from 1 BAKER`: ":white_check_mark: `BAKER` is off Split Pea." Placed: Split Pea:
   nothing. Oxtail: ARIEL. Run it again: ":x: `BAKER` isn't on Split Pea." and nothing changes. Put
   it back with `!feeds Split Pea BAKER`. Placed: Split Pea: BAKER. Oxtail: ARIEL.
4. **`!given` shows placements.** `!feeds Oxtail BAKER` (":white_check_mark: `BAKER` is now on Oxtail."). Placed: Split
   Pea: BAKER. Oxtail: ARIEL, BAKER. Then `!given` replies, as one message:
   ```
   Given answers (6):
   1. `ARIEL` → Oxtail
   2. `BAKER` → Split Pea, Oxtail
   3. `CAROL`
   4. `DELTA`
   5. `EMBER`
   6. `FLINT`
   ```
5. **Do first. Expected count in a mini's thread, and the over-fill line.** Open Oxtail's thread
   and type, one after another (each reply is in the thread):
   a. `!feeders`: "Oxtail: 2 given answers placed, no expected count set."
   b. `!feeders 2`: ":white_check_mark: Oxtail now expects 2 given answers." Then `!feeders`:
      "Oxtail: 2 given answers placed, expecting 2 — all placed."
   c. `!feeders 2?`: ":white_check_mark: Oxtail now expects 2? given answers." (a guess); `!feeders`
      then reads "expecting 2? — all placed."
   d. `!feeders clear`: ":white_check_mark: Oxtail's expected count is cleared." `!feeders` reads
      "no expected count set." again.
   e. `!feeders 0`, `!feeders 201` and `!feeders many`: each ":x: Give a number from 1 to 200,
      optionally with a ? for a guess, or clear." and nothing changes.
   f. `!feeders 3`: ":white_check_mark: Oxtail now expects 3 given answers." `!feeders`: "Oxtail: 2 given answers
      placed, expecting 3 — 1 still needed." Then `!feeders 2` (a confirmed 2).
   g. Back in Soup Test's channel `!feeds Oxtail DELTA`: two lines in one message: ":white_check_mark:
      `DELTA` is now on Oxtail." and "⚠ Oxtail now has 3 of an expected 2." Placed: Split Pea:
      BAKER. Oxtail: ARIEL, BAKER, DELTA. `!feeders` in the thread: "Oxtail: 3 given answers placed,
      expecting 2 — 1 over."
   h. `!remove_from Oxtail DELTA`: ":white_check_mark: `DELTA` is off Oxtail." Placed: Split Pea: BAKER. Oxtail: ARIEL,
      BAKER (Oxtail expects 2, confirmed).
6. **Do first. Feeds nothing, and the both-kinds question.**
   a. `!feeds_nothing CAROL`: ":white_check_mark: Given answer `CAROL` feeds nothing." `!given` now
      reads "3. `CAROL` (feeds nothing)". Then `!feeds_something CAROL`: ":white_check_mark: Given
      answer `CAROL` can be placed again." `!given` reads "3. `CAROL`". Placed: unchanged.
   b. `!feeds_nothing ARIEL` (it is on Oxtail): the same reply for ARIEL, and ARIEL comes off
      Oxtail: `!given` reads "1. `ARIEL` (feeds nothing)". Placed: Split Pea: BAKER. Oxtail: BAKER.
      `!feeds_something ARIEL` puts nothing back: `!given` reads "1. `ARIEL`" with no arrow.
      Then `!feeds Oxtail ARIEL` (":white_check_mark: `ARIEL` is now on Oxtail."). Placed: Split Pea: BAKER.
      Oxtail: ARIEL, BAKER.
   c. The text is both kinds. `!add_given PLUM` ("Added 1 given answer."), then `!partial PLUM`: PLUM
      is now also one of the puzzle's own answers, and the puzzle stays unsolved (a fresh puzzle's
      count is not a declared one, so a partial only raises its expected count, to 2?). `!given`
      lists seven, "7. `PLUM`"; `!remove_answer NOSUCH` (it matches nothing, so removes nothing)
      replies ":x: No answer matches `NOSUCH`." and then "The answers are:" with one line,
      "1. `PLUM`". Placed: unchanged.
   d. `!feeds_nothing PLUM`: the bot asks "Is `PLUM` this puzzle's own answer, or the given answer?"
      with **Own answer**, **Given answer**, **Cancel**. Click **Cancel**: "Nothing changed." Run it
      again and click **Own answer**: ":white_check_mark: `PLUM` feeds nothing, so it's out of the
      Meta Matching tab's unassigned list." (the own answer; `!given` still reads "7. `PLUM`"). `!feeds_something PLUM`,
      **Own answer**: ":white_check_mark: `PLUM` is back in the Meta Matching tab's unassigned
      list." Now
      `!feeds_nothing PLUM`, **Given answer**: ":white_check_mark: Given answer `PLUM` feeds nothing."
      and `!given` reads "7. `PLUM` (feeds nothing)". `!feeds_something PLUM`, **Given answer**:
      ":white_check_mark: Given answer `PLUM` can be placed again." and `!given` reads "7. `PLUM`".
      Placed: Split Pea: BAKER. Oxtail: ARIEL, BAKER.
7. **The puzzle itself is untouched.** With the above done: Soup Test's pinned message, its board
   card on the dashboard and its sheet header read unsolved, with PLUM as its only answer (and no
   given answer anywhere); the roll-up table on its sheet tab has rows for Split Pea and Oxtail
   only, with no answer in either; `!remove_answer NOSUCH` lists only "1. `PLUM`" under "The
   answers are:", never a given answer. Placed: unchanged.
8. **Do first. Solve a mini.** In Soup Test's channel `!solve_mini 2 STEW`: "Solved mini #2:
   **STEW**". STEW appears in Soup Test's roll-up table against Oxtail, as for any mini; Oxtail's
   thread is archived. `!given` is as before (ARIEL, BAKER on Oxtail; BAKER on Split Pea). In Oxtail's
   thread `!feeders`: "Oxtail: 2 given answers placed, expecting 2 — all placed." (the code does not
   look at whether the mini is solved; if the archived thread cannot be used, or the bot does not
   answer there, say so and skip this line). `!feeds Oxtail DELTA` still places on a solved mini:
   the two lines of 5g; then `!remove_from Oxtail DELTA`. Placed: Split Pea: BAKER. Oxtail: ARIEL,
   BAKER.
9. **Never in matching.** On the hunt's dashboard open **Matching**, and open the Meta Matching tab
   of the hunt's spreadsheet: neither Split Pea nor Oxtail is offered as a destination, and no given
   answer (ARIEL, BAKER and so on) appears anywhere. Placed: unchanged.
10. **Do first. Two at once.** Two people, each in Soup Test's channel, type at the same moment
    `!feeds Split Pea DELTA` (person A) and `!feeds Split Pea EMBER` (person B). Each gets ":white_check_mark: `DELTA`
    is now on Split Pea." / ":white_check_mark: `EMBER` is now on Split Pea." (one may wait a moment for the other's lock),
    and neither is lost: `!given` reads
    ```
    Given answers (7):
    1. `ARIEL` → Oxtail
    2. `BAKER` → Split Pea, Oxtail
    3. `CAROL`
    4. `DELTA` → Split Pea
    5. `EMBER` → Split Pea
    6. `FLINT`
    7. `PLUM`
    ```
    Placed: Split Pea: BAKER, DELTA, EMBER. Oxtail: ARIEL, BAKER. Then run
    `ops/subpuzzle/check-2a.sh post <database>` once now (see check 13): two mini groups exist.
11. **Do first. Delete a mini.** As an organiser, in Soup Test's channel `!delete_mini 1`. The bot posts an
    embed titled "Confirm deletion" (warning sign), whose text is "Delete mini-puzzle **Split Pea**,
    its thread and its sheet tab?" followed by a line "**Google sheets will be permanently deleted
    (not recoverable).**", with **Confirm delete** and **Cancel** buttons; click **Confirm delete**: ":white_check_mark: Deleted mini-puzzle **Split Pea**." Oxtail is
    now **mini 1** (numbers close up; `!list_minis` shows it). `!given` reads the same seven, with
    BAKER now "→ Oxtail" only and DELTA and EMBER with no arrow. Placed: Oxtail: ARIEL, BAKER.
    Split Pea is gone, with its placements: `SELECT id FROM tag_group WHERE type = 'Minimeta' AND
    target_puzzle_id = <Split Pea's id>` returns no rows (a group's placements go with it: the
    foreign key cascades).
12. **Delete them all.** `!delete_minis`: the bot posts an embed titled "Confirm
    deletion" whose text is "Delete all 1 mini of **Soup Test** (threads and sheet tabs)? This
    can't be undone." followed by the same Google-sheets line, with **Confirm delete**; click it: ":white_check_mark: Deleted 1
    mini of **Soup Test**." `!given` reads the seven answers, none with an arrow (none placed).
    Placed: nothing. Oxtail's group is gone too (same query, with Oxtail's id).
13. **Post-check on the server (run by the user as root, `sudo -i`; never an agent).**
    `ops/subpuzzle/check-2a.sh post puzzbot_new_test`: every "must be empty" query is empty. It is
    run once at the end of check 10 (the point with two mini groups, which the old rule would have
    reported as having no `subpuzzle` tag) and once here, after the run. A mini's hidden group is
    allowed; any other `Minimeta` group with no `subpuzzle` tag is still reported. This script has
    not been run against this branch on test.

**Given answers, stage 3: to check on test.** Written from the code (`bot/core/matching.py`,
`bot/core/puzzle_service.py`, `bot/cogs/puzzles.py`, `bot/cogs/puzzles_gsheet.py`; the reply wording is
the code's) and the header of `migrations/082_given_matching_sheet.sql`, and **not run**. Nothing in
it can be checked by the automated suite, which fakes Google Sheets, so every check is first-hand,
on a real spreadsheet. Run it after the stage 1 and stage 2 scripts. If a step does not behave as
written, note it and say so; where the code leaves a thing open (timing, what Sheets itself does),
the step says so rather than guessing, and the cell-by-cell states below are what the code
should produce, worked out check by check. A bot restart in the few seconds while a tab is being
made can leave a blank "Matching (…)" tab with no record: if one is seen, delete it by hand.

*Where it stands.* Branch `given-answers-3`, stacked on `given-answers-2` (not merged, not pushed).
**Migration 082** adds `additional_sheets.given_matching` (see check 0). In it: a puzzle that holds
given answers gets its own sheet tab, the **matching tab**, beside its own, kept in step in the
background. Not in it: the dashboard panel for sorting (stage 4); every placing step is still a
Discord command. Design: `docs/superpowers/specs/2026-12-17-given-answers-design.md`, "The puzzle's
matching tab".

*How the tab is built (so the expected cells read sensibly).* Title `Matching (<puzzle name>)`, made
directly after the puzzle's own tab. Column A is hidden (it holds keys). Row 1: B1 "Answers still
needed:", C1 its total, D1 "Unplaced:", E1 its count, G1 the filter warning (blank unless needed).
Row 2: B2 is the tip line. Row 4 is the upper table's header (B to G: Mini, Answer, Assigned,
Expected, Need, Notes); the lower table (B to E: Given answer, Length, Assigned to, Notes) is
below it. The code lets the lower table slide down as the upper one grows, so **do not rely on a
fixed row number for the lower table**: two blank sheet rows always sit between the upper table's
last row and the lower table's header (see check 2). Placed rows are grey and italic. "Answers still needed" adds the
positive Need values only (a guess such as `4?` counts as its number). "Unplaced" counts lower
rows whose Assigned to is empty ("Feeds nothing" is not empty). The refresh runs in the
background a few seconds after each change, one run at a time with at most one trailing run, so
**wait about five seconds before reading the sheet**; a failed background refresh is logged and
not retried: the tab catches up on the next change, or `!rebuild_matching` in the puzzle's
channel repairs it.

*Order.* The state builds from one check to the next: run them in number order. **Do first**
marks the checks that rest on live Sheets behaviour nothing else exercises: 2, 6, 10, 11, 12
and 15.

*Setup (a scratch hunt on the test site; start fresh, do not reuse the stage 2 hunt: its
script ends with the minis deleted).* In the bot channel `!hunt Given Three:https://example.com, tabs`.
In the new hunt's channel `!use_solved_sheet` (a tabs hunt with a solved spreadsheet, for check 15),
then `!p Soup Test`. In Soup Test's channel `!add_mini Split Pea`, then `!add_mini Oxtail` (Split
Pea is mini 1, Oxtail mini 2; `!list_minis` shows them). Find ids with
`SELECT id, name FROM puzzles WHERE name IN ('Soup Test','Split Pea','Oxtail')` (write down Soup
Test's). You need an organiser or admin for `!rebuild_matching`, `!rename_puzzle`, `!remove_sheet`
and the deletes. Open the hunt's spreadsheet in a browser and keep it open. **Part B** (check 19)
repeats the short core in a FILES-mode hunt.

State after the setup. Soup Test: unsolved, no given answers; Split Pea and Oxtail: nothing. The
spreadsheet holds Soup Test's tab and the two minis' tabs, no matching tab.

0. **Pre-flight and post-check (the header of `082_given_matching_sheet.sql`).** Before the push,
   on test and on live, run `SHOW COLUMNS FROM additional_sheets LIKE 'given_matching';`: expect 0
   rows. After the deploy to test has finished (before check 2), run
   ``SELECT COUNT(*) FROM additional_sheets WHERE given_matching <> 0;``: expect 0 (it stays 0 until
   someone adds given answers; run it after check 2 and it reads 1). These counts hold only if no
   other puzzle on the test site holds given answers; if one may, use the per-hunt form beside it,
   with the hunt's id from ``SELECT id FROM hunts WHERE name = 'Given Three';``:
   ``SELECT COUNT(*) FROM additional_sheets s JOIN puzzles p ON p.id = s.puzzle_id WHERE
   s.given_matching <> 0 AND p.hunt_id = <hunt id>;`` (0 before check 2, 1 after). After the push the `SHOW
   COLUMNS` returns one row. Live gets this branch only when it is merged and shipped later; the
   same post-check is run there then. This branch also carries stage 1's migration 081: its
   pre-flight (in the stage 1 script) is run at the same time.
1. **Before any given answer: no tab.** In Soup Test's channel `!list_sheets`: ":x: No additional
   sheets found!". The spreadsheet has no tab named `Matching (Soup Test)`. Soup Test's drawer
   has no Sheets entry for it.
2. **Do first. The tab appears.** `!add_given` followed by six lines: ARIEL, BAKER, CAROL, DELTA,
   EMBER, FLINT (Shift+Enter between lines). The reply is "Added 6 given answers." Within a few
   seconds (making the tab is about a dozen Sheets calls, once; other commands on Soup Test may
   wait a few seconds meanwhile) a tab **`Matching (Soup Test)`** appears **directly after Soup
   Test's own tab**, before the minis' tabs. On it:
   - column A is hidden (the sheet's column letters jump from the row-number gutter to B);
   - B1 "Answers still needed:", C1 0, D1 "Unplaced:", E1 6, G1 blank; B2 reads "To hide placed
     rows: filter "Assigned to" by condition → Is empty (not by ticking Blanks). Add your own
     columns after Notes, never between the bot's columns.";
   - the upper table (header on row 4), Split Pea first, then Oxtail (mini order); the lower
     table lists the six in order. Nothing is grey. `!list_sheets` now lists one sheet, Matching.
   - two blank sheet rows sit between the tables. With N minis the upper table's data rows are 5
     to 4+N, rows 5+N and 6+N are blank, the lower table's header is row 7+N and its data starts
     at row 8+N: here (N = 2) upper data on rows 5-6, rows 7-8 blank, the lower header on row 9,
     data from row 10. Note anything different;
   - within a few seconds of the tab appearing, Soup Test's pinned message shows it under "Extra
     sheets", and the dashboard drawer lists it under **Sheets** (no reload needed; if either
     needs `!info` or a reload, note it).

   Upper table:

   | Mini | Answer | Assigned | Expected | Need | Notes |
   |---|---|---|---|---|---|
   | Split Pea | | 0 | | | |
   | Oxtail | | 0 | | | |

   Lower table:

   | Given answer | Length | Assigned to | Notes |
   |---|---|---|---|
   | ARIEL | 5 | | |
   | BAKER | 5 | | |
   | CAROL | 5 | | |
   | DELTA | 5 | | |
   | EMBER | 5 | | |
   | FLINT | 5 | | |

   Mini names in the upper table are links to the minis' tabs. Run the post-check of check 0
   now: 1.
3. **Placing.** In Soup Test's channel, waiting a few seconds after each:
   a. `!feeds Oxtail ARIEL` (":white_check_mark: `ARIEL` is now on Oxtail."): ARIEL's Assigned to
      reads Oxtail and its row turns grey and italic; Oxtail's Assigned 1; E1 5.
   b. `!feeds 1 BAKER` (":white_check_mark: `BAKER` is now on Split Pea."): BAKER reads Split Pea,
      grey; Split Pea's Assigned 1; E1 4.
   c. `!feeds Split Pea ARIEL` (the same answer on both minis; ":white_check_mark: `ARIEL` is now on
      Split Pea."): ARIEL reads "Split Pea, Oxtail" (mini order); Split Pea's Assigned 2; E1 stays 4.

   Upper (C1 0):

   | Mini | Answer | Assigned | Expected | Need | Notes |
   |---|---|---|---|---|---|
   | Split Pea | | 2 | | | |
   | Oxtail | | 1 | | | |

   Lower (E1 4; ARIEL and BAKER grey):

   | Given answer | Length | Assigned to |
   |---|---|---|
   | ARIEL | 5 | Split Pea, Oxtail |
   | BAKER | 5 | Split Pea |
   | CAROL | 5 | |
   | DELTA | 5 | |
   | EMBER | 5 | |
   | FLINT | 5 | |
4. **Expected counts, guesses and over-fill.** Open Oxtail's thread. Each step, wait a few seconds:
   a. `!feeders 2` (":white_check_mark: Oxtail now expects 2 given answers."): Oxtail Expected 2,
      Need 1; C1 1.
   b. `!feeders 3?` (":white_check_mark: Oxtail now expects 3? given answers."): Expected shows
      `3?`, Need 2; C1 2 (a guess counts).
   c. In Soup Test's channel `!feeds Oxtail BAKER`: BAKER reads "Split Pea, Oxtail"; Oxtail
      Assigned 2, Need 1; C1 1.
   d. In the thread `!feeders 2`: Expected 2, Need 0; C1 0.
   e. In Soup Test's channel `!feeds Oxtail DELTA`: two lines, ":white_check_mark: `DELTA` is now on
      Oxtail." and "⚠ Oxtail now has 3 of an expected 2."; Oxtail Assigned 3, **Need -1**; C1
      stays **0** (an over-filled mini is not subtracted); DELTA reads Oxtail, grey; E1 3.
   f. `!remove_from Oxtail DELTA` (":white_check_mark: `DELTA` is off Oxtail."): DELTA blank and
      no longer grey; Oxtail Assigned 2, Need 0; E1 4.

   Upper (C1 0):

   | Mini | Answer | Assigned | Expected | Need | Notes |
   |---|---|---|---|---|---|
   | Split Pea | | 2 | | | |
   | Oxtail | | 2 | 2 | 0 | |

   Lower (E1 4; ARIEL and BAKER grey):

   | Given answer | Length | Assigned to |
   |---|---|---|
   | ARIEL | 5 | Split Pea, Oxtail |
   | BAKER | 5 | Split Pea, Oxtail |
   | CAROL | 5 | |
   | DELTA | 5 | |
   | EMBER | 5 | |
   | FLINT | 5 | |
5. **Feeds nothing.** `!feeds_nothing CAROL` (":white_check_mark: Given answer `CAROL` feeds
   nothing."): CAROL's Assigned to reads "Feeds nothing", grey; E1 3 (it is not counted as
   unplaced). Upper table unchanged, C1 0.
6. **Do first. Notes stay beside their row.** Type "ask Bob" in the Notes cell of BAKER's row (lower
   table) and "needs stew" in the Notes cell of Oxtail's row (upper). Then add a column of your own
   to the **right of Notes** in the lower table, headed "Mine", and type "x1" in BAKER's row and
   "x2" in CAROL's row. (How to add the column is Sheets' to say: try right-clicking the Notes
   column header for an insert-to-the-right choice; if it is not offered, say so. Watch that it
   does not shift the upper table's Notes column.) Then, waiting a few seconds after each, and
   checking after each that every note and the "Mine" cells are still beside the same answers:
   a. `!feeds_only Oxtail BAKER` (":white_check_mark: `BAKER` is now on Oxtail only."): BAKER reads
      Oxtail; Split Pea's Assigned 1 (ARIEL), Oxtail 2.
   b. `!edit_given BAKER = BAKER TWO` ("Changed given answer `BAKER` to `BAKER TWO`."): the row now
      reads BAKER TWO, length 8, still Oxtail.
   c. `!add_given GOLF` ("Added 1 given answer."): a new last row, GOLF, length 4, blank; E1 4.
   d. `!remove_given DELTA` ("Removed given answer `DELTA`."): DELTA's row goes and the rows below
      move up; E1 3.

   Upper (C1 0):

   | Mini | Answer | Assigned | Expected | Need | Notes |
   |---|---|---|---|---|---|
   | Split Pea | | 1 | | | |
   | Oxtail | | 2 | 2 | 0 | needs stew |

   Lower (E1 3; ARIEL, BAKER TWO and CAROL grey), with your column:

   | Given answer | Length | Assigned to | Notes | Mine |
   |---|---|---|---|---|
   | ARIEL | 5 | Split Pea, Oxtail | | |
   | BAKER TWO | 8 | Oxtail | ask Bob | x1 |
   | CAROL | 5 | Feeds nothing | | x2 |
   | EMBER | 5 | | | |
   | FLINT | 5 | | | |
   | GOLF | 4 | | | |
7. **The filter and its warning.** In the lower table filter "Assigned to" by condition, Is
   empty: only EMBER, FLINT and GOLF show; G1 stays blank. Then:
   a. `!feeds Split Pea EMBER`: EMBER's cell now reads Split Pea and its row turns grey. Whether
      Sheets hides it at once or leaves it showing until the filter is reapplied is Sheets' to
      decide, not the code's: write down which. Either way G1 stays blank (the warning counts
      only **unplaced** rows that a filter hides).
   b. `!remove_from Split Pea ARIEL`, then `!remove_from Oxtail ARIEL` (ARIEL is on both; its row is
      hidden by the filter): ARIEL is now unplaced but still hidden, so G1 should read
      "⚠ 1 unassigned hidden by a filter - reapply it" (the formula's own wording, which says
      "unassigned" on this tab too). Whether Sheets recalculates it at once is not something the code
      decides; if G1 stays blank, note it.
   c. Turn the filter off and on again (or re-pick Is empty): ARIEL shows, G1 is blank again.
      Then clear the filter.

   Upper (C1 1):

   | Mini | Answer | Assigned | Expected | Need | Notes |
   |---|---|---|---|---|---|
   | Split Pea | | 1 | | | |
   | Oxtail | | 1 | 2 | 1 | needs stew |

   Lower (E1 3; BAKER TWO, CAROL, EMBER grey):

   | Given answer | Length | Assigned to | Notes | Mine |
   |---|---|---|---|---|
   | ARIEL | 5 | | | |
   | BAKER TWO | 8 | Oxtail | ask Bob | x1 |
   | CAROL | 5 | Feeds nothing | | x2 |
   | EMBER | 5 | Split Pea | | |
   | FLINT | 5 | | | |
   | GOLF | 4 | | | |
8. **`!given` and the sheet agree.** `!given` replies:
   ```
   Given answers (6):
   1. `ARIEL`
   2. `BAKER TWO` → Oxtail
   3. `CAROL` (feeds nothing)
   4. `EMBER` → Split Pea
   5. `FLINT`
   6. `GOLF`
   ```
   Every Assigned to cell matches its line; the Assigned counts (Split Pea 1, Oxtail 1) match.
9. **Renames.** In Oxtail's thread `!rename_puzzle Oxtail Broth` (":white_check_mark: I've updated the
   puzzle and channel names"): in a few seconds the upper table's Oxtail row and BAKER TWO's
   Assigned to read "Oxtail Broth". Rename it back, `!rename_puzzle Oxtail`. Then in Soup Test's
   channel `!rename_puzzle Big Soup`: the matching tab's title becomes **`Matching (Big Soup)`**
   (as its own tab becomes Big Soup) and its two tables keep their names; the sheet's content is
   unchanged. Rename it back, `!rename_puzzle Soup Test`: the title is `Matching (Soup Test)`
   again. (A tab whose title a solver changed by hand, or that took a uniqueness suffix, is left
   alone by a rename: not tested here.)
10. **Do first. A table renamed by hand.** Note the tab's id: the number after `gid=` in the
    address bar with the matching tab open (call it N). Rename the **lower** table to "My answers"
    (click its name at the table's top left). Then in Soup Test's channel
    `!feeds Oxtail ARIEL` (":white_check_mark: `ARIEL` is now on Oxtail."). The command works; in
    the sheet the **upper** table updates (Oxtail Assigned 2, Need 0, C1 0) but the lower
    one does **not** (ARIEL still blank). The bot's log (`discord.log` on the server) gets an
    error line: "background refresh_given_matching_tab for hunt <id>, puzzle <id>: the
    GivenAnswers N table is missing from the matching tab". Nothing is said in Discord.
    a. `!rebuild_matching` in Soup Test's channel: ":warning: Matching tab for Soup Test only
       partly reconciled: the GivenAnswers N table is missing from the matching tab", and on a
       second line "If a table was deleted, delete the tab and it will be made again (notes typed
       on it are lost)." The lower table is still not updated.
    b. Rename the lower table back to exactly `GivenAnswers N`, then type "oops" over C1, then
       `!rebuild_matching`: ":white_check_mark: Matching tab for Soup Test reconciled." ARIEL now
       reads Oxtail (grey), and C1 is the formula again (0) (this command rewrites rows 1-2; an
       ordinary refresh does not).
    c. Rename the lower table to `GivenAnswers 1` (the same pattern, another number) and run
       `!rebuild_matching`: the same ":white_check_mark: ... reconciled." reply and the table is
       named `GivenAnswers N` again (the bot renames it back).
    d. Delete the lower table outright (its table menu, delete; not a rename), then
       `!rebuild_matching`: still ":warning: Matching tab for Soup Test only partly reconciled:
       the GivenAnswers N table is missing from the matching tab", with the second line as in
       (a). Then delete the matching tab by hand and place an answer, `!feeds Split Pea GOLF`: the
       tab is made again (a new gid, every row, no notes and no "Mine" column). Then
       `!remove_from Split Pea GOLF` (":white_check_mark: `GOLF` is off Split Pea."), and type
       "needs stew" in Oxtail's Notes and "ask Bob" in BAKER TWO's Notes again, so check 11 can
       see them go. (N below is now the new gid.)

    The tables below are the state after (c); after (d) they are the same with the re-typed
    notes and without the "Mine" column.

    Upper (C1 0):

    | Mini | Answer | Assigned | Expected | Need | Notes |
    |---|---|---|---|---|---|
    | Split Pea | | 1 | | | |
    | Oxtail | | 2 | 2 | 0 | needs stew |

    Lower (E1 2; ARIEL, BAKER TWO, CAROL, EMBER grey):

    | Given answer | Length | Assigned to | Notes | Mine |
    |---|---|---|---|---|
    | ARIEL | 5 | Oxtail | | |
    | BAKER TWO | 8 | Oxtail | ask Bob | x1 |
    | CAROL | 5 | Feeds nothing | | x2 |
    | EMBER | 5 | Split Pea | | |
    | FLINT | 5 | | | |
    | GOLF | 4 | | | |
11. **Do first. The tab deleted by hand.** Delete the matching tab (right-click its tab, Delete).
    Then `!feeds Split Pea FLINT` (":white_check_mark: `FLINT` is now on Split Pea."). Within a few
    seconds (about a dozen calls, and other commands on Soup Test may wait meanwhile) the tab is
    **made again**, with the same title, directly after Soup Test's tab, column A hidden, row 1 and
    the tip as in check 2, with every row. **Your notes are gone** ("needs stew", "ask Bob"; the "Mine"
    column already went in check 10d): a new tab starts clean. `!list_sheets` still lists
    exactly one sheet. Its tables carry a new number (the new gid).

    Upper (C1 0, E1 1):

    | Mini | Answer | Assigned | Expected | Need | Notes |
    |---|---|---|---|---|---|
    | Split Pea | | 2 | | | |
    | Oxtail | | 2 | 2 | 0 | |

    Lower (ARIEL, BAKER TWO, CAROL, EMBER, FLINT grey):

    | Given answer | Length | Assigned to | Notes |
    |---|---|---|---|
    | ARIEL | 5 | Oxtail | |
    | BAKER TWO | 8 | Oxtail | |
    | CAROL | 5 | Feeds nothing | |
    | EMBER | 5 | Split Pea | |
    | FLINT | 5 | Split Pea | |
    | GOLF | 4 | | |
12. **Do first. Both tables lost, their cells left.** Turn both tables back into plain cells
    (each table's menu, convert to range; if Sheets offers only a delete that keeps the cells, use
    that; if neither keeps the cells, say so and skip this check). Then `!feeds Split Pea GOLF`
    (":white_check_mark: `GOLF` is now on Split Pea."). Nothing on the tab is overwritten: no
    header is rewritten, no table is added, GOLF's row is unchanged. The log has
    "background refresh_given_matching_tab for hunt <id>, puzzle <id>: the matching tab has lost
    its tables". `!rebuild_matching`: ":warning: Matching tab for Soup Test only partly
    reconciled: the matching tab has lost its tables", with the second line as in check 10a, and
    still nothing is written. Then delete the matching tab by hand and `!remove_from Split Pea
    GOLF` (":white_check_mark: `GOLF` is off Split Pea."): the tab is made again, as in check 11,
    GOLF blank. State as after check 11.
13. **It cannot be removed.** `!list_sheets` lists "Matching" as sheet 1 (it is the only one).
    `!remove_sheet 1`: ":x: The matching tab belongs to this puzzle's given answers and can't be
    removed." The tab is still there. On the dashboard open Soup Test's drawer: its **Sheets**
    section lists Matching (a link) with no remove control beside it.
14. **Solve a mini.** `!solve_mini 2 STEW` ("Solved mini #2: **STEW**"): the upper table's Oxtail
    row shows STEW in Answer; nothing else changes (placements, counts and grey rows as in
    checks 11 and 12).
15. **Do first. Solve and unsolve Soup Test (tabs hunt, solved spreadsheet).** In Soup Test's
    channel `!solve PLUM`. Soup Test expects one answer, so it solves (if the bot asks Solve / Just
    add / Cancel, choose Solve; if it refuses because of the unsolved mini, say so). Then:
    a. Soup Test's own tab **and** the matching tab move to the **solved spreadsheet**, each with
       a new gid, and both tabs turn green. The matching tab's rows 1-2 are untouched: B1 still
       reads "Answers still needed:", no "Solved" or answer text is written over row 1, and the
       formulas still work. Its tables carry the new gid in their names (check the lower table's
       name against the address bar's gid). On the solved spreadsheet the code copies the extras
       BEFORE the main tab, so the matching tab may sit just before Soup Test's own tab there:
       note which is seen.
    b. The puzzle's channel is now in the solved category but can be used. `!feeds Split Pea GOLF`
       (":white_check_mark: `GOLF` is now on Split Pea."): the tab **in the solved spreadsheet**
       updates (GOLF reads Split Pea, grey; Split Pea Assigned 3; E1 0). The code does not refuse
       a placement on a solved puzzle; if the channel cannot be used, say so and skip this line.
    c. `!unsolve`: both tabs come back to the hunt's live spreadsheet (new gids again), their
       green colour gone, row 1 still untouched, tables renamed for the new gid. The matching tab is
       expected directly after Soup Test's own tab (the code moves each extra to the restore
       index and the main tab last): note if not. Then `!remove_from Split Pea GOLF`
       (":white_check_mark: `GOLF` is off Split Pea."): the tab, now back in the live spreadsheet,
       updates (GOLF blank; E1 1).

    State after 15: as check 14 (Oxtail's Answer STEW), with Soup Test unsolved.
16. **Delete a mini.** First type "stays" in Oxtail's Notes cell. As an organiser, in Soup Test's
    channel `!delete_mini 1` (Split Pea): confirm with **Confirm delete** (":white_check_mark:
    Deleted mini-puzzle **Split Pea**."). In a few seconds Split Pea's row leaves the upper table
    and "Split Pea" leaves "Assigned to": EMBER and FLINT are blank again and no longer grey
    (they were on Split Pea only); Oxtail's note "stays" is still beside Oxtail; E1 3.

    Upper (C1 0):

    | Mini | Answer | Assigned | Expected | Need | Notes |
    |---|---|---|---|---|---|
    | Oxtail | STEW | 2 | 2 | 0 | stays |

    Lower (ARIEL, BAKER TWO, CAROL grey):

    | Given answer | Length | Assigned to | Notes |
    |---|---|---|---|
    | ARIEL | 5 | Oxtail | |
    | BAKER TWO | 8 | Oxtail | |
    | CAROL | 5 | Feeds nothing | |
    | EMBER | 5 | | |
    | FLINT | 5 | | |
    | GOLF | 4 | | |

    Then `!delete_minis`, confirm (":white_check_mark: Deleted 1 mini of **Soup Test**."): the
    upper table has no mini rows (whether a blank placeholder row or two stay under its header is
    Sheets'; write down what you see); the lower table keeps all six answers, every Assigned to
    blank except CAROL's "Feeds nothing" (that is a mark on the answer, not a placement); E1 5,
    C1 0. The tab itself stays.
17. **Ten placements as fast as possible.** First `!edit_given BAKER TWO = BAKER` ("Changed given
    answer `BAKER TWO` to `BAKER`."), then `!add_mini Split Pea` and `!add_mini Oxtail` again
    (`!list_minis` gives the numbers; the steps below assume Split Pea 1, Oxtail 2). Wait until the
    upper table shows both new minis (Assigned 0, nothing else) and the sheet is quiet. Note the
    count of Sheets calls now (see below). Then, as fast as you can type, ten separate messages in
    Soup Test's channel: `!feeds 1 ARIEL`, `!feeds 2 ARIEL`, `!feeds 1 BAKER`, `!feeds 2 BAKER`,
    `!feeds 1 EMBER`, `!feeds 2 EMBER`, `!feeds 1 FLINT`, `!feeds 2 FLINT`, `!feeds 1 GOLF`,
    `!feeds 2 GOLF`. Each replies ":white_check_mark: `X` is now on Split Pea/Oxtail." Wait ten
    seconds and check the sheet. It ends in the right state: no missing or doubled row, no
    leftover blank row inside either table:

    Upper (C1 0):

    | Mini | Answer | Assigned | Expected | Need | Notes |
    |---|---|---|---|---|---|
    | Split Pea | | 5 | | | |
    | Oxtail | | 5 | | | |

    Lower (E1 0; every row grey):

    | Given answer | Length | Assigned to |
    |---|---|---|
    | ARIEL | 5 | Split Pea, Oxtail |
    | BAKER | 5 | Split Pea, Oxtail |
    | CAROL | 5 | Feeds nothing |
    | EMBER | 5 | Split Pea, Oxtail |
    | FLINT | 5 | Split Pea, Oxtail |
    | GOLF | 4 | Split Pea, Oxtail |

    *Counting the Sheets calls.* The code logs **nothing for a call that succeeds**, so the log
    cannot give a count: `discord.log` shows only "Google API call failed (<status>); retry n/m in
    ..." for a retry, and "background refresh_given_matching_tab ..." for a refresh that failed.
    Count from the metric instead: on the server `curl -s 127.0.0.1:9102/metrics | grep
    puzzbot_google_requests_total` (9102 is the test bot's metrics port, per
    `ops/monitoring/INSTALL.md`; 9101 is live), before the ten and after, and subtract the lines
    labelled `api="sheets"` (the root-only Load page shows the same counts). I could not read from
    the code exactly how many to expect: design says a run is 3 reads and up to 2 writes and that the ten
    collapse into at most one running and one trailing at any moment (a trailing one about
    three seconds after the run before it), so expect single digits to the low tens of calls,
    **not about fifty**. A count near fifty would mean no
    collapsing. Also look: no "retrying your change" notice ("⏳ Google Sheets returned
    a temporary error; retrying your change"; whether a background refresh can send it is not something I could
    settle from the code) in the channel, and no "background refresh_given_matching_tab"
    line in the log.
18. **Delete the puzzle.** `!delete_puzzle` in Soup Test's channel and confirm (or **Delete
    puzzle…** in its drawer). The matching tab goes with it: no `Matching (Soup Test)` tab is left
    in the spreadsheet. ``SELECT COUNT(*) FROM additional_sheets WHERE puzzle_id = <Soup Test id>;``
    returns 0. No "background refresh_given_matching_tab failed" line is logged afterwards (a
    refresh still queued for a puzzle that has gone just stops).

**Part B: a FILES-mode hunt (short core).** Setup: `!hunt Given Four:https://example.com` (no
`, tabs`: new hunts are one spreadsheet per puzzle), then in the hunt's channel `!p Soup Test`,
`!add_mini Split Pea`, `!add_mini Oxtail`. Soup Test now has its own spreadsheet file; open it.

19. In that file, repeating the short form of:
    a. (2) `!add_given` the same six lines: the tab `Matching (Soup Test)` appears **in Soup
       Test's own file**, directly after its main tab and before any tab that came after the main
       tab (the code puts it at "the main tab's index + 1"); same cells as check 2.
    b. (3) `!feeds Oxtail ARIEL`, `!feeds 1 BAKER`: the same two tables as the first two lines of
       check 3 (ARIEL Oxtail, BAKER Split Pea; Assigned 1 and 1; E1 4).
    c. (6, one note) type "ask Bob" in BAKER's Notes, then `!feeds_only Oxtail BAKER`: the note
       is still beside BAKER, now Oxtail.
    d. (9) `!rename_puzzle Big Soup`: the tab's title becomes `Matching (Big Soup)`; rename it back.
    e. (11) delete the matching tab by hand, then `!feeds Split Pea ARIEL`: the tab is made again
       in the same file, with every row and no note. (The code also has the file poller drop the
       extra's row when its tab is gone; either way the next refresh makes a new tab and row:
       if you see two tabs, or two entries in `!list_sheets`, say so.)
    f. (15) `!solve PLUM`: in files mode the **file** moves to the hunt's Solved folder (same file,
       same link); the matching tab **stays in it** with the same gid and its tables unchanged,
       turns green, and its rows 1-2 are untouched. `!feeds Split Pea EMBER` from the puzzle's
       channel still updates it there. `!unsolve`: the file moves back to the hunt's folder; the
       tab loses its green and still updates.
    g. The poller (every five minutes, for files changed in the last ten): wait for it, then
       `!list_sheets` still shows **one** "Matching" and the drawer's Sheets section shows it once,
       with no remove control: the matching tab is not listed as a solver's tab. (A tab a solver
       adds to the file would be.)
    Delete the Part B hunt's Soup Test when done (the same as check 18).
20. **After the run, on the server (run by the user as root, `sudo -i`; never an agent).** The
    migration post-check, with the Part B puzzle gone:
    ``SELECT COUNT(*) FROM additional_sheets WHERE given_matching <> 0;`` reads 0 (it read 1 while a
    puzzle held a matching tab; this holds only if no other puzzle on the test site holds given
    answers, else use the per-hunt form, once for each of Given Three and Given Four:
    ``SELECT COUNT(*) FROM additional_sheets s JOIN puzzles p ON p.id = s.puzzle_id WHERE
    s.given_matching <> 0 AND p.hunt_id = <hunt id>;``, reading 0), and `ops/subpuzzle/check-2a.sh post puzzbot_new_test`: every
    "must be empty" query is empty. This script has not been run against this branch on test.

*Now covered by `npm run e2e`* (`frontend/e2e/given-*.e2e.ts`: desktop Chromium against a fake API that echoes the
server's board push after each write; 2026-12-18): checks 1b and 1d, 2, 3 (not 3d), 4, 5, 6, 7 (not 7a), 8, 9 (a to
f; e and f with the other tab played by the fake API and a board event), 10, 11, 12, 13 (with a faked 500, not a
stopped bot), 15, 17 (faked replies), the link in 18, and 20 (the views render and no given answer shows). Check 16
runs in the same desktop Chromium at 390 × 844 with **no touch emulation**: the phone layout and tapping by mouse
click at phone width are covered (16 a, b, c, and e's tab switch followed by Escape on a keyboard); touch itself,
thumb reach and tap size (16d) and the back gesture (16e) are not. **Still for a person:** a real server and Discord
(1c's minis arriving live, 14's two real tabs, 19's ten fast placements and the load they cause), the sheet's
matching tab (the "State after" comparisons, 17's real problem wording, 18's agreement), what a stopped bot's error
reads in 13, and a real phone for 16.

**Given answers, stage 5: to check on test.** Written from the code (`bot/core/puzzle_service.py`,
`bot/cogs/puzzles_gsheet.py`, `bot/core/matching.py`) and the header of `migrations/083_given_ready.sql`, and
**not run**. Nothing in it can be checked by the automated suite, which fakes Google Sheets: whether Sheets accepts
an `insertRange` across a Table's width (how a new row is put in at its place), and what a mini's tab looks like
after it is laid out, are first-hand only. If a step does not behave as written, note it; it may be the script. Run it on a tabs hunt first, then repeat
checks 1 to 4 on a files hunt and on a hunt whose header style is full (`compact` is the default).

*What it is.* Each mini of a puzzle that has given answers carries, on its own tab, a table of the given answers
placed on it, with columns **Answer**, **Length** and **Notes**, in the place a target puzzle's roll-up table sits. Design: the last section of
`docs/superpowers/specs/2026-12-17-given-answers-design.md`. **Migration 083** adds `puzzles.given_ready`.

*Setup A, givens first (the normal order).* In a hunt on the test site:
`!p Soup Five`, then in its channel `!add_given ariel, baker, carol, delta`, then `!add_mini Oxtail` and
`!add_mini Split Pea`.

1. **A mini made after the givens is ready from the start.** Open Oxtail's tab. Expect: its header (title, link,
   status) starts in column B, column A is hidden, and below the header there is a table with three visible columns,
   **Answer**, **Length** and **Notes**, and no rows; the cells under it in those columns are grey. Nothing was typed in the tab before, so nothing has moved. Split Pea's tab is the same.
   On the test host: `SELECT name, given_ready FROM puzzles WHERE name IN ('Oxtail','Split Pea') ORDER BY id DESC LIMIT 2;`
   gives 1 and 1.
2. **Place, one at a time.** In Soup Five's channel `!feeds Oxtail BAKER`. Wait until BAKER (Length 5) is in
   Oxtail's table, type a note in its Notes cell, and type something in the grey cell directly under BAKER. Then
   `!feeds Oxtail ARIEL`. Expect ARIEL above BAKER (the list's order, not the order placed), BAKER's note still
   beside BAKER, and what you typed under the table moved down one row, not overwritten. Split Pea's table is
   empty. **This is the check that rests on Sheets accepting an insert inside a table: if the table does not
   change, look in `discord.log` for a 400 from Sheets.**
3. **Move.** `!feeds_only "Split Pea" ARIEL`. Oxtail's table reads BAKER only, with its note still beside it; Split
   Pea's reads ARIEL.
4. **Two minis, then emptied.** `!feeds "Split Pea" BAKER`: BAKER is in both tables. `!remove_from Oxtail BAKER`:
   Oxtail's table is still there, with no rows (the note went with its row); Split Pea's reads ARIEL, BAKER.
5. **The header still lands in the right cells.** In Oxtail's thread `!solve STEW`. Expect the answer and the solved
   colour in Oxtail's header where a target puzzle's would be (one column right of a plain puzzle's), nothing
   written into column A, and the tab moved or coloured as any solved mini's is. Its table is still there after the
   move. `!unsolve` in the same place puts it back. Then rename Oxtail from the dashboard: the title cell changes in
   place.
6. **Rebuild.** Delete a row of Split Pea's table by hand, then `!rebuild_matching` in Soup Five's channel. The row
   is back. Then use the dashboard's **Rebuild tab** on Soup Five: no problems listed.
7. **All givens removed.** `!remove_given` each of the four. Both minis' tables stay, empty; nothing moves back.

*Setup B, minis first.* `!p Soup Six`, `!add_mini Leek`, `!add_mini Barley`. In Leek's tab type a few values in
the grid below the header and a formula that refers to one of them (for example `=B8&"!"` in C8).

8. **Before any givens, nothing has changed.** Leek's tab has its header in column A and no table.
9. **The givens arrive.** In Soup Six's channel `!add_given echo, foxtrot`. Within a few seconds both minis' tabs
   gain the columns at the left: Leek's typed values and its formula are four columns to the right of where they
   were and the formula still gives the same result; the header is in column B with the title, link and the line
   naming Soup Six all present; the empty table (Answer, Length, Notes) is below it. This happens once: `!add_given golf`
   moves nothing further.
10. **A puzzle with no given answers is untouched.** A puzzle with minis and no given answers anywhere in the hunt:
    its minis' tabs are exactly as before the deploy.

*Do first:* 1, 2 and 9 (they rest on what Sheets itself accepts), then 5 (a header written one column out would
show there).

**Given answers, stage 4: to check on test.** Written from the code (`frontend/src/components/GivenMatchingPanel.tsx`,
`GivenAnswersSection.tsx`, `PuzzleDrawer.tsx`, `frontend/src/lib/givenMatching.ts`, `frontend/src/api.ts`,
`bot/web/actions.py`; labels and messages are the code's) and **not run**. The vitest tests cover the panel's
decisions (pure functions in `givenMatching.ts`) and its rendered markup; the Playwright tests (note above) click
through the panel in a browser against a fake server. What only this script can check is everything that needs the
real server, Discord, the sheet, two real tabs or a real phone, and what Mantine's Escape, focus and timing feel like
to a person. Run it after the stage 1 to 3 scripts. Where the
code leaves a thing open (what Mantine does with Escape or focus, timing, the wording a dead server gives)
the check says so: write down what you see.

*Where it stands.* Branch `given-answers-4`, stacked on `given-answers-3` (not merged, not pushed). **No
migration in this stage.** In it: the **Sort onto minis** button in a puzzle's Given answers section, and the
**Matching: <puzzle>** window it opens (two tables worked by tap-then-tap, no dragging), with the organiser's
**Rebuild tab** (`POST /api/puzzles/<id>/given_matching/rebuild`). Not in it: screenshots of the panel in
the user guide (**owed**: `ops/guide-screenshots` does not yet have a shot of it, so the guide's pictures
do not show it). Design: `docs/superpowers/specs/2026-12-17-given-answers-design.md`, "Dashboard"; plan:
`docs/superpowers/plans/2026-12-18-given-answers-stage-4.md`.

*Setup.* A scratch hunt on the test site: in the bot channel `!hunt Given Four Panel:https://example.com, tabs`
(tabs mode is fine). In its channel `!p Soup Test` and `!p Plain Test`. In Soup Test's channel `!add_given`
followed by eight lines (Shift+Enter between them): ARIEL, BAKER, CAROL, DELTA, EMBER, FLINT, GOLF, MOCK
TURTLE SOUP (reply "Added 8 given answers."). **Do not add the minis yet**: check 1 needs the puzzle with no
minis. Do the checks in the dashboard as an ordinary member, signed in with a Discord account that holds the
team role, unless a check says organiser. Keep Discord (Soup Test's channel) and the sheet's matching tab open
to compare: after each of checks 3 to 9, wait about five seconds and make sure the two tables on the sheet and
`!given` agree with the "State after" line (the sheet is refreshed a few seconds after each change).

*The filter.* The window **always opens on the Unplaced filter** (it is mounted only while open, so every
reopen resets it). Unplaced hides a row the moment it is placed or flagged. Every time a check opens or
reopens the window, set the filter to **All** before looking at placed or flagged rows; the checks say so
where they reopen it.

*Order and what to do first.* The state builds from one check to the next, so run them in number order. **Do
first** (nothing automated covers them): 3, 4, 5, 6, 7, 9, 11, 13, 14 and 16. The others can wait.

*Reading the screen.* The window's two badges read `Still needed N` and `Unplaced N`; the hint line beside
them reads one of "Tap an answer, then a mini. Or tap a mini to fill it." (nothing selected), "Now tap a mini
for ARIEL." (an answer selected) or "Filling Oxtail: tap answers to add or take off." (a mini selected). The
answers table has columns Answer, Len, On, and a ⋯ button; the minis table has #, Mini, Assigned, Expect,
Need, then two extra rows: **Feeds nothing** (its Assigned cell is how many answers are marked so) and, only
while a selected answer is placed or marked, **Back to unplaced**. A selected answer's row is blue; while an
answer is selected the mini rows and the Feeds nothing row are green; while a mini is being filled its row is
blue, the answers not on it are green and those on it are red. Expect shows `–` when empty, `2` when confirmed
and `2?` for a guess; Need is blank with no Expect, a number, `N over` when too many (orange, bold), and gets
a `?` after it for a guess (`1 over?`). **Still needed** adds up the positive Need values of the minis (a guess
counts as its number; an over-filled mini subtracts nothing).

**State after the setup.** Soup Test: unsolved, no minis, eight given answers, none placed. Plain Test: none.

1. **The button.**
   a. Open Plain Test's drawer (no given answers): its Given answers section shows **Add given answers** and
      no **Sort onto minis**.
   b. Open Soup Test's drawer (eight given answers, no minis): the section shows the chips and **Add more**,
      and the small grey text **Add minis to sort these onto.** There is no button.
   c. In Soup Test's channel `!add_mini Split Pea`, then `!add_mini Oxtail`, then `!add_mini Mock Turtle`
      (minis 1, 2, 3). The drawer, still open, now shows the **Sort onto minis** button in place of the text
      (it may take a moment to arrive; note any need to reload).
   d. Open Split Pea's own drawer (from Soup Test's Minis row): it has no Given answers section and no button.

   State after 1: Soup Test has minis Split Pea, Oxtail, Mock Turtle; all eight answers unplaced.
2. **Opening.** In Soup Test's drawer click **Sort onto minis**. A window titled **Matching: Soup Test**
   opens (wide on a desktop). Badges `Still needed 0` and `Unplaced 8`; hint "Tap an answer, then a mini. Or
   tap a mini to fill it."; the link **Open matching tab** (once the sheet's tab exists; if absent, note it);
   no **Rebuild tab** button (you are not an organiser). The answers table shows three filter chips,
   **Unplaced** (selected), **All**, **Feeds nothing**, and the box *Find a given answer*. With Unplaced
   selected it lists all eight, in list order, with Len 5, 5, 5, 5, 5, 5, 4, 14 (spaces are not counted) and
   an empty On column. The minis table: 1 Split Pea, 2 Oxtail, 3 Mock Turtle, each Assigned 0, Expect `–`,
   Need blank; then **Feeds nothing** with 0. Then: click **All** (still eight rows); click **Feeds nothing**
   (the list shows the message "No given answers match."; it is not an answer row); click **All** again. Type `turtle` in the box: only MOCK TURTLE SOUP
   shows; clear the box. Leave **All** selected for the checks that follow (so a placed answer stays in view).

   State after 2: unchanged.
3. **Do first. Place, deselect, switch.** (Set the filter to **All** first if the window was reopened.)
   a. Tap ARIEL: its row turns blue, the mini rows and the Feeds nothing row go green, the hint reads "Now
      tap a mini for ARIEL." Tap ARIEL again: the blue goes, the hint returns to the default.
   b. Tap ARIEL, then BAKER: BAKER is blue and ARIEL is not; the hint reads "Now tap a mini for BAKER."
   c. Tap ARIEL (selecting it again), then Split Pea: ARIEL's On reads Split Pea, Split Pea's Assigned 1,
      Unplaced 7, nothing selected.
   d. Tap ARIEL, then Split Pea again (it is only on that mini): nothing changes and the selection clears.
   e. Tap BAKER, then Oxtail: BAKER's On reads Oxtail; Oxtail Assigned 1; Unplaced 6.

   The change shows at once, before the save finishes. Sheet and `!given` agree after a few seconds.

   State after 3: ARIEL on Split Pea; BAKER on Oxtail; the other six unplaced. Split Pea 1, Oxtail 1,
   Mock Turtle 0 (Assigned); no Expect anywhere; `Still needed 0`, `Unplaced 6`.
4. **Do first. Move.** Tap BAKER (on Oxtail), then Mock Turtle: BAKER's On reads Mock Turtle only (it moved,
   it was not added); Oxtail Assigned 0; Mock Turtle 1.

   State after 4: ARIEL on Split Pea; BAKER on Mock Turtle; six unplaced. Split Pea 1, Oxtail 0, Mock Turtle 1.
5. **Do first. "Also on…" and "Take off".**
   a. Click ARIEL's **⋯** (the row is not selected by this click): the menu lists **Also on…**, **Take off
      Split Pea**, a divider, **Edit**, **Remove**. Choose **Also on…**: a small window **Also put ARIEL on**
      lists Oxtail and Mock Turtle (not Split Pea), each with its Need text (blank, as there is no Expect).
      Choose Oxtail: the window closes and ARIEL's On reads "Split Pea, Oxtail" (mini order); Oxtail 1.
   b. ARIEL's **⋯** now offers **Take off Split Pea** and **Take off Oxtail**. Choose **Take off Split Pea**:
      ARIEL's On reads Oxtail; Split Pea 0.
   c. **⋯** then **Also on…**, choose Split Pea: ARIEL on "Split Pea, Oxtail". Tap ARIEL, then Mock Turtle:
      ARIEL moves to Mock Turtle only (it left both).

   State after 5: ARIEL on Mock Turtle; BAKER on Mock Turtle; six unplaced. Split Pea 0, Oxtail 0, Mock
   Turtle 2. `Unplaced 6`.
6. **Do first. Fill mode.**
   a. Tap the **Split Pea** row: it turns blue; a yellow bar reads "Filling Split Pea — tap each answer that
      belongs to it" with a **Done** button; the hint reads "Filling Split Pea: tap answers to add or take
      off."; every answer row is green (none is on Split Pea).
   b. Tap CAROL: On reads Split Pea and the row turns red. Tap DELTA: likewise. Tap CAROL again: it is taken
      off (On empties, green again). Split Pea ends at 1.
   c. Tap the **Oxtail** row while filling Split Pea: the bar now says Filling Oxtail (the fill moves; nothing
      is placed). Tap the **Oxtail** row again: fill mode ends (bar and hint back to default). Tap **Split
      Pea** again, then click **Done**: fill mode ends the same way.

   State after 6: ARIEL on Mock Turtle; BAKER on Mock Turtle; DELTA on Split Pea; CAROL, EMBER, FLINT, GOLF,
   MOCK TURTLE SOUP unplaced. Split Pea 1, Oxtail 0, Mock Turtle 2. `Unplaced 5`.
7. **Do first. Feeds nothing and Back to unplaced.**
   a. With nothing selected, tap the **Feeds nothing** row: nothing happens.
   b. Tap CAROL, then the **Feeds nothing** row: CAROL's On reads *Feeds nothing* (italic, grey); the minis
      table's Feeds nothing row says 1; `Unplaced 4`. Click the **Feeds nothing** chip: CAROL alone is listed.
      Click **All**.
   c. Tap CAROL: a **Back to unplaced** row appears under Feeds nothing. Tap it: CAROL's On empties,
      Feeds nothing row 0, `Unplaced 5`; nothing is selected.
   d. Tap EMBER (unplaced): **Back to unplaced** is absent. Tap EMBER again to deselect.
   e. Tap ARIEL (on Mock Turtle): **Back to unplaced** appears. Tap it: ARIEL's On empties (taken off every
      mini); Mock Turtle 1; `Unplaced 6`. Tap ARIEL, then Mock Turtle: ARIEL is back on Mock Turtle.
   f. Tap CAROL, then **Feeds nothing**: CAROL feeds nothing again.

   State after 7: ARIEL on Mock Turtle; BAKER on Mock Turtle; CAROL feeds nothing; DELTA on Split Pea; EMBER,
   FLINT, GOLF, MOCK TURTLE SOUP unplaced. Split Pea 1, Oxtail 0, Mock Turtle 2; Feeds nothing 1. `Unplaced 4`.
8. **Expect.**
   a. Click the `–` in Oxtail's Expect cell (its tooltip is "Edit"): a small box opens, empty and focused. Type
      `2`, press Enter: Oxtail Expect `2`, Need `2`; `Still needed 2`.
   b. On Split Pea type `2?`, Enter: Expect `2?`, Assigned 1, Need `1?`; `Still needed 3` (a guess counts).
      Click the Expect cell again: the box holds `2?`. Clear it, press Enter: Expect `–`, Need blank;
      `Still needed 2`.
   c. Bad entries, one at a time on Split Pea (open the cell, type, press Enter): `0`, `201`, `abc`. Each
      closes the box and shows a red message: "Enter a number from 1 to 200, a number followed by ? for a
      guess, or leave empty." Expect stays `–`; nothing is sent (open the browser's network tab if you want
      to be sure). Also try Escape in the box: it closes the box without saving. Whether clicking elsewhere
      saves the text (the code saves on blur unless Escape was pressed) is worth noting.
   d. Set Mock Turtle's Expect to `2` (Assigned 2, Need `0`, shown green).

   State after 8: placements as after 7. Oxtail Expect 2 (Need 2); Mock Turtle Expect 2 (Need 0); Split Pea
   no Expect. `Still needed 2`, `Unplaced 4`.
9. **Do first. Over-fill.**
   a. Tap EMBER, then Mock Turtle (full: 2 of a confirmed 2). Nothing is placed yet; a window titled **Over
      the expected count** says "Mock Turtle expects 2 given answers and already has 2. Place EMBER there
      anyway?" with one button, **Place anyway**. Close it with the X: EMBER is still unplaced and nothing is
      selected. Tap EMBER and Mock Turtle again to bring the question back and close it with Escape; tap them
      again and close it by clicking outside it. Note which of the three work. After each, EMBER is still
      unplaced and nothing is selected.
   b. Tap EMBER, then Mock Turtle again, and click **Place anyway**: EMBER is on Mock Turtle; Mock Turtle
      Assigned 3, Need `1 over` (orange, bold); `Still needed 2` (an over-filled mini subtracts nothing).
   c. No count: tap FLINT, then Split Pea (no Expect): placed with no question. Set Split Pea's Expect to
      `1?`: Assigned 2 (DELTA, FLINT), Need `1 over?`. A guess: tap GOLF, then Split Pea: placed, **no
      question**. Split Pea Assigned 3, Need `2 over?`.
   d. Fill mode asks too: not tested here (a confirmed-full mini is needed); skip, or do it by hand on Oxtail.
   e. **The question closes by itself when its answer is deleted.** Open the dashboard in a second browser tab
      (B) on Soup Test (the window need not be open there). In the first tab (A) tap MOCK TURTLE SOUP, then
      Mock Turtle (over its count): the question opens. In B open the drawer's Given answers chips, click
      MOCK TURTLE SOUP's chip, **Remove**. In A the question closes by itself, nothing is selected, nothing is
      placed and no message is shown. Then in Soup Test's channel `!add_given MOCK TURTLE SOUP`: it is back,
      last in the list, unplaced.
   f. **A confirmed placement never takes off** (two tabs). In A tap the **Mock Turtle** row (fill mode), then
      MOCK TURTLE SOUP: the question opens (Mock Turtle is over its count). In B (window open, filter All) tap
      MOCK TURTLE SOUP, then Mock Turtle, **Place anyway**: it is on Mock Turtle in both tabs. In A click
      **Place anyway**: MOCK TURTLE SOUP **stays** on Mock Turtle (before this fix it came off), and a
      neutral message reads "Nothing to place: that answer or mini has changed." Still in fill mode in A, tap
      MOCK TURTLE SOUP once: it comes off (no question); click **Done**. Close tab B.

   State after 9 (e and f leave it as c does; MOCK TURTLE SOUP is unplaced again): ARIEL, BAKER and EMBER on Mock Turtle (Assigned 3, Expect 2, Need `1 over`); DELTA, FLINT
   and GOLF on Split Pea (Assigned 3, Expect `1?`, Need `2 over?`); Oxtail 0, Expect 2, Need 2; CAROL feeds
   nothing; MOCK TURTLE SOUP unplaced. `Still needed 2`, `Unplaced 1`.
10. **Edit and Remove from the row menu.**
    a. MOCK TURTLE SOUP's **⋯**, **Edit**: a window **Edit given answer** with a box holding the answer.
       Change it to `TURTLE SOUP` and click **Change**: the row reads TURTLE SOUP, Len 10. Edit it back to
       `MOCK TURTLE SOUP`.
    b. GOLF's **⋯**, **Edit**, type `FLINT`, click **Change**: the window shows "Another given answer is
       already FLINT. Change it anyway?" and nothing is sent. Click **Cancel** (or edit the text: the question
       goes). GOLF is unchanged. (Whether Enter in the box also asks is the same code path; try it.)
    c. GOLF's **⋯**, **Remove**: GOLF vanishes at once (there is no question); Split Pea Assigned 2, Need
       `1 over?`. The window covers the drawer, so close the window, then in the drawer's Given
       answers section click **Add more**, paste `GOLF`, **Add**. Reopen the window (**Sort onto minis**) and
       set the filter to **All**: GOLF is back, unplaced, in the last row.

    State after 10: ARIEL, BAKER, EMBER on Mock Turtle; DELTA, FLINT on Split Pea (Assigned 2, Need `1 over?`);
    CAROL feeds nothing; MOCK TURTLE SOUP and GOLF unplaced (list order: ARIEL, BAKER, CAROL, DELTA, EMBER,
    FLINT, MOCK TURTLE SOUP, GOLF; if the order differs, note it). Oxtail 0 (Expect 2, Need 2); Mock Turtle
    3 (Need `1 over`). `Still needed 2`, `Unplaced 2`.
11. **Do first. Escape.** What the code intends (write down anything different; what Mantine does with
    nested modals and Escape cannot be settled from the code):
    a. Tap an answer (selected). Press Escape: the selection clears and the window **stays open**.
    b. With nothing selected, press Escape: the window closes and the puzzle's drawer **stays open**. (Whether
       the drawer also closes is Mantine's call; note it.) Reopen the window and set the filter to **All**.
    c. Open an answer's **⋯** menu, press Escape: only the menu closes; the window stays.
    d. Cause the over-fill question (tap GOLF, then Mock Turtle, which is over its count; the question
       reads "Mock Turtle expects 2 given answers and already has 3. Place GOLF there anyway?") and press
       Escape: only the question closes; GOLF stays unplaced; the window stays.
    e. Open an Expect box and press Escape: only the box closes, nothing saved; the window stays.
    f. Open **Edit** on an answer and press Escape: only that window closes; the panel stays.
    g. Open **Also on…** and press Escape: only that small window closes.

    State after 11: unchanged from 10.
12. **Keyboard.** Click in an empty part of the window, then press Tab until an answer row has focus.
    Enter selects it (blue); Enter again deselects it; Space selects it as well (the page must not scroll).
    Tab on to the row's **⋯** button: Enter or Space opens the menu and does **not** also select the row;
    Escape closes it. On a mini row, Enter starts fill mode and Enter again ends it. Keys typed in an Expect
    box (Enter) do not also activate the row.

    State after 12: unchanged from 10.
13. **Do first. A failed request.** Set the filter to **All** first (under Unplaced the tapped row would
    vanish at once and come back on rollback; the steps below assume All). This stops the **test** bot, so
    do it only on the test host. The README's deployment table gives the unit as "`--user puzzbot` (as
    `puzzbot`)" for live and "`--user puzzbot` (as `puzzbot-test`)" for test: **the unit has the same name
    for both sites and only the system user tells them apart.** Run `systemctl --user stop puzzbot` **as the
    test site's user, `puzzbot-test`, and never as the live user `puzzbot`** (run by the user, never an
    agent); check first with `whoami`. Just before tapping, with the window open: tap GOLF, then Oxtail. The
    row shows GOLF on Oxtail for a moment, then goes back to unplaced, and a **red** message appears. Its
    wording depends on how the dead server answers (a network error or a gateway error): write down what it
    says. Then **straight away** `systemctl --user start puzzbot` as that same user (`puzzbot-test`); wait
    for the bot, reload the dashboard, reopen the window and set the filter to **All**.

    State after 13: unchanged from 10 (GOLF unplaced).
14. **Do first. Two browser tabs.** Open the dashboard in two browser tabs (A, B) on Soup Test, each with the
    window open (set the filter to All in each).
    a. In A tap GOLF, then Oxtail. Within a moment B shows GOLF on Oxtail and its counts (Oxtail 1, Need 1).
    b. In B tap MOCK TURTLE SOUP (selected, blue). In A, in the window, click that row's **⋯**, **Remove**.
       In B the answer disappears, the selection clears (the hint returns to the default) and no request is
       sent for it (network tab: no placement POST). Then in B tap a mini: it starts fill mode (no error).
       Click **Done**.
    c. In A close the window (it covers the drawer), re-add it: drawer **Add more**, `MOCK TURTLE SOUP`,
       **Add**; reopen the window and set **All**: it is in the last row, unplaced, in both tabs (B follows
       by itself).

    State after 14: ARIEL, BAKER, EMBER on Mock Turtle; DELTA, FLINT on Split Pea; GOLF on Oxtail (Assigned
    1, Expect 2, Need 1); CAROL feeds nothing; MOCK TURTLE SOUP unplaced (list order ARIEL, BAKER, CAROL,
    DELTA, EMBER, FLINT, GOLF, MOCK TURTLE SOUP). `Still needed 1`, `Unplaced 1`.
15. **The mini being filled is deleted.** As an organiser in Soup Test's channel `!add_mini Spare` (mini 4;
    it has no answers). In tab A tap the **Spare** row (fill mode: "Filling Spare"). In tab B (or Discord)
    delete it: `!delete_mini 4`, **Confirm delete**. In A the fill bar and the Spare row go, the hint
    returns to the default, nothing is sent. Nothing else changes.

    State after 15: as after 14. Close tab B.
16. **Do first. A phone.** On a phone, or a browser window narrower than 768 px (the dialog switches
    at that width; reopen the window after resizing), open the window. It fills the screen. Badges and the
    hint line (below them); two tabs: `Answers · N` (N = the rows shown by the filter: with Unplaced 1) and
    `Minis · need 1`. The Answers tab has the box and chips; the Minis tab the minis table.
    a. Set the filter to **All**. Tap MOCK TURTLE SOUP: a panel slides up from the bottom, **not** full
       height, titled "Place MOCK TURTLE SOUP", listing Split Pea, Oxtail, Mock Turtle (each with its Need
       text), **Feeds nothing**, no **Back to unplaced**. Tap **Oxtail**: the answer is placed and the panel
       closes.
    b. Tap ARIEL: the panel lists "Mock Turtle  (on it)", **Feeds nothing** and **Back to unplaced**. Close
       the panel with its X (or by tapping outside it): the row is no longer blue (the selection clears).
    c. Open the Minis tab, tap **Split Pea**: fill mode starts and the view switches to the Answers tab.
       Tap **Done**.
    d. ⋯ buttons are large enough to tap.
    e. **A half-open Expect edit does not stick.** On the Minis tab click Oxtail's Expect cell (the box opens;
       type nothing). Switch to the Answers tab, then press Escape (a hardware keyboard; whether a phone's
       back gesture maps to Escape I cannot know from the code, so note what it does). The window closes: it
       is not stuck "busy" with an input that is no longer on screen. Reopen it and set the filter to **All**.

    State after 16: ARIEL, BAKER, EMBER on Mock Turtle (Assigned 3, Need `1 over`); DELTA, FLINT on Split Pea
    (2, `1 over?`); GOLF and MOCK TURTLE SOUP on Oxtail (Assigned 2, Expect 2, Need 0); CAROL feeds nothing.
    `Still needed 0`, `Unplaced 0`.
17. **Organiser: Rebuild tab.** Sign in as an organiser (an account with the organiser role). The window now
    shows **Rebuild tab** beside **Open matching tab**. A non-organiser must not see it (confirm with the
    other account).
    a. Click **Rebuild tab**: the button spins, then a green message "Matching tab rebuilt." (and the sheet's
       first two rows are rewritten).
    b. In the sheet, rename the lower table (the given answers one) to "My answers". Click **Rebuild tab**:
       a yellow message whose text is the problem line(s) the bot reports, joined with "; " (for the Discord
       command it is "the GivenAnswers N table is missing from the matching tab"; the dashboard's text is the
       same list, but I could not confirm its exact wording), and it stays about ten seconds.
    c. Rename the table back to exactly its old name `GivenAnswers N` (N is the tab's gid) and click
       **Rebuild tab** again: green.

    State after 17: unchanged from 16.
18. **Open matching tab; agreement.** Click **Open matching tab**: the sheet's `Matching (Soup Test)` tab
    opens in a new browser tab. Compare with the panel (the state after 16): upper table rows Split Pea (Assigned
    2, Expect `1?`, Need `-1`, or `-1?`), Oxtail (2, 2, 0), Mock Turtle (3, 2, `-1`); C1 0 and E1 0; the lower table's
    eight rows, every one grey, with Assigned to as above and CAROL "Feeds nothing". `!given` in Discord:
    ```
    Given answers (8):
    1. `ARIEL` → Mock Turtle
    2. `BAKER` → Mock Turtle
    3. `CAROL` (feeds nothing)
    4. `DELTA` → Split Pea
    5. `EMBER` → Mock Turtle
    6. `FLINT` → Split Pea
    7. `GOLF` → Oxtail
    8. `MOCK TURTLE SOUP` → Oxtail
    ```
    (How the sheet writes a guess's Need is the stage 3 code's; compare against its check 4b.)
19. **Ten placements as fast as possible.** As an organiser in Soup Test's channel `!add_mini Spare Two`
    (mini 4, no Expect, so no question can interrupt). Open the window (filter All), tap the **Spare Two** row
    (fill mode), then tap as fast as you can, in this order, ten times: ARIEL, BAKER, DELTA, EMBER, FLINT, GOLF,
    MOCK TURTLE SOUP (seven adds), then ARIEL, BAKER, DELTA (three take-offs). Expect the panel to end with
    Spare Two Assigned 4: EMBER, FLINT, GOLF, MOCK TURTLE SOUP on it, whatever else they were on kept;
    ARIEL, BAKER and DELTA not on it. There should be no flicker (a row appearing, vanishing and appearing
    again): the page does not refetch the board while its own placements are in flight. Note any you see. Wait ten
    seconds; the sheet's tables and `!given` must agree (the `!given` lines for EMBER, FLINT, GOLF and MOCK
    TURTLE SOUP now also name Spare Two, in mini order).

    *The load.* Each placement is one board event, and every open dashboard tab refetches the whole board
    for each one; nothing coalesces these yet. To see what the burst did: (1) before and after the ten, on
    the test host, `curl -s 127.0.0.1:9102/metrics | grep puzzbot_web_requests_total` (9102 is the test
    bot's metrics port, per `ops/monitoring/INSTALL.md`) and subtract. The metric has the labels `guild`,
    `hunt`, `route` and `status` (no method label). Watch two lines: the one whose `route` is the hunt
    board's, `/api/hunts/<uid>` (it moves by about ten for each OTHER dashboard tab open; the tab doing the tapping skips the board refetch while its own placements overlap, so it adds fewer, down to one for the whole burst), and the one whose
    `route` is the placement route, `/api/puzzles/<int:puzzle_id>/given/<int:answer_id>/placement` (it
    moves by ten); (2) the same for `grep puzzbot_google_requests_total` (the matching
    tab's refresh is debounced, so the Sheets count should rise by a handful, not by ten times three); (3) the
    dashboard's Load page (`/root/load`, range 1h, hunt view for this hunt; **visible to root users only**,
    its menu entry is shown only to them) shows the dashboard requests and Google calls over the burst. Open
    the window in three tabs to feel the multiplication.

    Then delete Spare Two (`!delete_mini 4`, confirm): its placements go. State after 19: as after 16.
20. **The hunt's own panels are untouched.** On the hunt's board open the **Matching** view and the
    **Arrange** view (organiser). For an ordinary puzzle (make `!p Plain Test` a feeder of a group if there is
    none: `!make_target` / `!feeds`, as in the earlier stage's script) place one answer in each (a tap pair in
    Matching, a drag in Arrange) and watch it work as it did before. Neither shows any of Soup Test's given
    answers or minis.

    State after 20: the given answers' state is as after 16.

When done: delete the scratch hunt's Soup Test and Plain Test (`!delete_puzzle`, confirm) and stop any
extra browser tabs. If a check misbehaves, say which check and what you saw: this script has not been run, so a
step that fails may be a script error as much as a bug.

**Stage 2b: to check on test.** The setup below has not been run. It was written from the code
(command names, button labels and reply wording read from the source). If a step does not
behave as written, note it and say so. "Do first" marks the checks that rest on live Sheets or
Discord behaviour the automated tests only mock.

*Before the push.* Run `ops/subpuzzle/check-2a.sh pre <database>` on test and on live (the 078 and
079 checks stay empty through 2b), then this read-only query on both databases, expecting no
rows (a visible group whose hand-set Expect is already below its minis' total, possible since 2a
put minis in visible groups). Such a group is not rewritten by the push: its stored value still
shows, its Need reads over, the Expect editor refuses anything below the minis' total, and the next
mini change raises the value to the minis' total:

```sql
SELECT g.id AS group_id, g.name, g.expected_feeding_answers AS hand_set,
       SUM(GREATEST(m.expected_answers, 1)) AS minis_total
FROM tag_group g
JOIN tags t ON t.tag_group_id = g.id AND t.edge_type = 'subpuzzle'
JOIN puzzles m ON m.id = t.puzzle_id
WHERE COALESCE(g.type, '') <> 'Minimeta' AND g.expected_feeding_answers IS NOT NULL
GROUP BY g.id, g.name, g.expected_feeding_answers
HAVING g.expected_feeding_answers < SUM(GREATEST(m.expected_answers, 1));
```

`check-2a.sh pre` and `post` run this query themselves from 2026-12-13 (as "(e)" and "stage 2b"),
once the server's copy of the script is the new one, i.e. after the push; before it, paste the
query. This query was parsed and run against the local database (`puzzlebot_test`, no rows), and
`check-2a.sh post` was run there too (all three checks empty). Neither has been run on test or
live. After the push: `check-2a.sh post <database>` on each, and the query again.

*Setup (a scratch hunt on the test site; build it after the push to test).* In the bot channel
`!hunt Stage Two B:https://example.com, tabs`. In the new hunt's channel `!puzzle Parent`,
`!puzzle Lone`, `!puzzle Feeder Y`. In Parent's channel `!add_mini M1`, `!add_mini M2`,
`!add_mini M3`, `!add_mini M4`, `!add_mini M5` (no `!make_minimeta`: the first `!add_mini` is what
makes Parent a puzzle with minis); `!list_minis` shows 1 to 5. In M2's own thread `!answers 2`.
Find ids with `SELECT id, name FROM puzzles WHERE name IN ('Parent','Lone','Feeder Y','M1','M2','M3','M4','M5')`.
Do NOT promote Parent yet: checks 1 to 5 are before the promotion; Parent is promoted in
check 6.

State after the setup: Parent has five minis, M2 expects two answers; Parent has no visible group;
Lone and Feeder Y are ordinary puzzles.

1. **`!add_mini` on a plain puzzle.** In Lone's channel `!add_mini Lone Mini`. It replies
   "Created mini **Lone Mini**. Thread: ..." with no `!make_minimeta` first. `!list_minis` lists it
   as 1. On the spreadsheet look at two things: Lone Mini has its own tab beside Lone's, and Lone's
   own tab now carries the roll-up Table with one row for Lone Mini (its name linking to the mini's
   tab, the answer cell blank). Then `!delete_mini` in the mini's own thread, confirm: Lone Mini's
   tab goes and Lone's tab has no roll-up Table any more (an ordinary puzzle again).
2. **Do first. A mini takes several answers, three ways.** (a) In M2's thread `!ps ONE`, then
   `!ps TWO`: after the second, M2 is solved (it expected two). (b) `!unsolve_mini 2`, then in
   M2's thread `!answers 2` (unsolving puts the count back to 1), then in
   Parent's channel `!solve_mini 2 ONE`: the reply is the cut-short prompt (the mini is expecting
   2 answers and this would only be the first) with the buttons; choose "Just add the answer",
   then `!solve_mini 2 TWO`: solved. (c) `!unsolve_mini 2`, then `!answers 2` in M2's thread again (same reason); on the dashboard click Parent's name,
   click the green tick beside M2: the solve window shows **Expected answers** (2); solve with
   ONE then partial/solve TWO. In each case Parent's table on its tab has two rows for M2, "M2 (1 of
   2)" and "M2 (2 of 2)".
3. **`!p name` in a mini's thread, all three buttons.** In M3's thread `!p Side Puzzle`. The reply
   reads "Did you mean a new mini of **Parent**, or a puzzle in ...?" (the group wording only when
   Parent's channel has a group, otherwise an ordinary puzzle) with **New mini**, **Puzzle in the
   group** (or the ordinary-puzzle button) and **Cancel**. Click **Cancel**: nothing is created.
   Type it again and click **New mini**: "Side Puzzle" is a sixth mini of Parent (check
   `!list_minis`); `!delete_mini 6` to remove it. Type it again and click the puzzle button: a
   puzzle "Side Puzzle" appears in the hunt's channel list (in Parent's group, if it has one), not
   a mini; `!delete_puzzle` in its channel to remove it.
4. **The drawer's Minis row.** On the dashboard open Parent's drawer (click the card's Notes
   icon): a **Minis** row reads "N of 5 solved" with **Add mini** and, as an organiser,
   **Delete all minis…**. Click **Add mini**, type "Drawer Mini", Enter: a sixth mini appears
   (`!list_minis`), and the row reads "... of 6 solved". Open Lone's drawer: "No minis" and **Add
   mini** only. Delete "Drawer Mini" from its own drawer (**Delete puzzle…**).
5. **The badge, before any promotion.** Solve three minis (`!solve_mini 1 A1`, `!solve_mini 3 A3`,
   `!solve_mini 4 A4`; M2 is solved by check 2). Parent's board row shows the violet badge
   **3/5** if M2 is unsolved (so `!unsolve_mini 2` first; that puts M2's count back to 1, which
   check 7 repairs) with the tooltip "3/5 minis solved".
6. **Do first. Promote Parent; the minis' rows stay on its sheet table.** Done in three steps, each
   from the state it names.
   - **6a.** From: Parent is a puzzle with five minis and no group. In Parent's channel
     `!convert_to_meta` (note the code of the new group, G). Parent's tab has ONE roll-up Table,
     the minis' rows still in it; `!list_minis` still lists the five.
   - **6b.** From: Parent is the meta of G. `!convert_to_puzzle`, then `!convert_to_meta` again:
     after each, the table and the five minis survive (after `!convert_to_puzzle` Parent has no
     group of its own and its table still holds the minis; note the new group's code if it
     changed, and use that as G below).
   - **6c.** From: the same, after a `!convert_to_puzzle` (Parent a plain puzzle with five minis).
     On the dashboard, **Arrange**, Parent's card `⋮` menu: **Convert to meta** is offered for a
     puzzle with minis; use it (or **Make this the meta** in a group's column), so Parent ends as
     the meta of a group G; `!list_minis` is unchanged. A mini's own card offers none of these.
   Feeder Y is tagged in check 7, not here.
7. **Expect counts the minis (the Matching view, Expect column for G).** State needed, in full:
   Parent is the meta of G with exactly five minis, G's Expect not hand-set (nothing typed);
   M1, M3 and M4 solved with one answer each (A1, A3, A4) and expecting 1; M2 unsolved, no
   answers; M5 unsolved, no answers, expecting 1; Feeder Y untagged, unsolved, expecting 1.
   Check 5's `!unsolve_mini 2` left M2 expecting 1, so first, in M2's thread, `!answers 2`: M2
   stays unsolved and now expects two. The minis then give 1+2+1+1+1 = 6 answers. In order:
   - Expect for G reads **6**.
   - In Feeder Y's channel `!feeds G`: Expect **7** (6 + Feeder Y's one).
   - In the Matching view type 8 into G's Expect: accepted, it stays 8. Type 5: refused with "It
     can't be set below the 6 answers its minis give."
   - Solve Feeder Y (`!solve YY`). Parent's board row badge reads **4/6** (three solved minis and
     Feeder Y, over five minis and Feeder Y), tooltip "(minis and feeders)".
   - Add a sixth mini (Parent's channel `!add_mini M6`): Expect **9** (the hand-set 8 rises by the
     new mini's one answer) and the badge **4/7**.
   - Clear the Expect: it returns to the worked-out number, **8** (six minis giving 7 answers,
     plus Feeder Y's one).
   Delete M6 (`!delete_mini 6`) before check 8; Expect, cleared, is then **7** (state: M1, M3, M4
   and Feeder Y solved; M2 expecting two, M5 expecting one, both unsolved).
8. **Need 0 with every mini known.** With G's Expect cleared (7), G's Need is 0 although M2 and
   M5 are unsolved: a mini's outstanding answers count as on their way (here 3 answers placed
   from M1, M3, M4 plus Feeder Y's one, and 3 on the way from M2 and M5: 7 - 4 - 3 = 0). Unsolve M1
   (`!unsolve_mini 1`): its answer leaves "placed" and joins "on the way", so Need stays 0 and
   Expect stays 7. Unsolving also puts that mini's count back to 1, so for a mini expecting more
   than one, Expect falls with it and Need still reads 0.
   - **8a. A hand-set Expect keeps its margin when a mini's count changes.** From check 8's state
     (the minis give 6: M2 unsolved expecting two, M1 and M5 unsolved expecting one, M3 and M4
     solved). Type 8 into G's Expect. In M2's thread `!ps ONE`, then `!ps TWO`: M2 is solved,
     Expect still **8**. In Parent's channel `!unsolve_mini 2`: M2's count goes back to 1, the
     minis give 5, Expect reads **7**. In M2's thread `!answers 2`: Expect **8** again. Clear the
     Expect before check 9 (it reads **7**: the minis' 6 plus Feeder Y's one).
9. **Do first. Delete all minis on a promoted parent keeps the table and the group.** In Parent's
   drawer click **Delete all minis…**, type "Parent" in the box: the button enables only with the
   exact name. Confirm. Every mini's thread and tab goes; Parent stays a meta of G; Parent's tab
   keeps its roll-up table, now holding only Feeder Y's row. In Parent's channel `!list_minis`
   replies ":x: This puzzle has no minis. Use `!add_mini name` to add one." and `!delete_minis`
   replies ":x: This puzzle has no minis." `check-2a.sh post <database>` is still empty.
10. **`!remove_minimeta` and `!make_minimeta`.** Add two minis again (`!add_mini A`, `!add_mini B`
    in Parent's channel). `!make_minimeta`: replies "You don't need this any more: `!add_mini
    name` works in any puzzle's channel." and changes nothing. `!remove_minimeta`: asks to
    confirm like `!delete_minis` and deletes both minis ("Deleted 2 minis of **Parent**.").
    Add one mini again for the next checks.
11. **Both evidence refusals.** In a mini's thread `!clue a clue`. On the dashboard, Evidence
    panel, find the clue (source: that mini) and open its "Assign target..." box: neither any
    mini nor Parent (the mini's own puzzle) is offered, so the two refusals ("A mini can't be a
    clue's target. Use the puzzle it belongs to." and "A mini's clue already counts as its
    puzzle's own, so it can't be assigned to that puzzle.") cannot be reached by clicking; they
    are the server's backstop, covered by the automated tests. First make a target to assign to:
    `!metapuzzle Clue Target` in the hunt channel (only a group's target puzzle has a roll-up
    table; a plain puzzle such as Lone has none). Choose Clue Target: accepted, and a row appears
    on Clue Target's tab, named **Parent**, type Information (Parent gets the `informs` tag at
    assign time). Assigned to a puzzle that only later becomes a target, the row is named after
    the mini instead. The dashboard's picker not offering them is the thing to see.
12. **`!delete_puzzle` in a mini's thread.** In the mini's thread `!delete_puzzle`, confirm: the
    mini's row leaves Parent's table straight away (no refresh needed) and `!list_minis` no
    longer lists it; the clue's row leaves Clue Target's table straight away as well.
13. Delete the scratch hunt when done: `!delete_hunt` in its main channel; it asks to confirm.

Rest on live Sheets/Discord (do first): checks 2, 6 and 9. The rest of the script (the numbers
in check 7, the badge text) is read from the code; the whole script has not been run.

*Stage 2a: checked on test 2026-12-13.* Pushed as `f9865505`; CI passed (the first MySQL 8.0
run of 079). Pre-flight on test before the push: (a), (b1), (b2), (d) empty; 7 puzzle-keyed
roll-up records; 13 minis, 6 parents, 5 hidden groups. After the push all three checks empty,
same counts, 44 roll-up records, all keyed by group. On a scratch hunt, by the user:
- checks 3, 4 (sheet rows as written, screenshot), 8, 9, 10, 11, 12, 13 (assign, then delete),
  15: pass, each confirmed from the database with `check-2a.sh state`; the three checks were
  empty after 8 and after 15, and the counts returned to 13 / 6 / 5.
- check 8 in particular: after the convert back and the target swap the four minis stayed with
  Parent in its own hidden group, and Lone had none.
- check 9: the hidden group took the new name, then `solved` with the puzzle's exact solve time.
- check 14 could not be run as written (corrected below); the reply the bot gave was right.
- check 13's unassign step was not exercised: the user could not clear the target from the
  Evidence panel and deleted the clue instead (the tag was removed correctly). The clear control
  is in `EvidencePanel.tsx`, which 2a did not touch. Reproduced in a real browser against the
  mocked API and fixed in `227c70d2` (the box unmounted when its list closed, which pressing the
  cross does first, so the click never landed). Not yet tried on the test site: clear a clue's
  target there and see the row leave the target's table and the parent's `informs` tag go.
- checks 5 and 6: pass (user: "worked perfectly").
- Not yet reported back: where the "Plain Mini" row landed after Plain's tab moved to the
  solved spreadsheet (check 11's optional solve).
- Check 7 (hunt 187) is for live. Not on live yet.

**Stage 2a: to check on test.** The setup below has not been run. It was written from the code
and from the header of `migrations/079_subpuzzle_rollups.sql`, so if a step does not behave as
written, note it and say so. Command names, button labels and reply wording were read from the
code. "Do first" marks the checks that rest on behaviour the automated tests only mock (they
use mocked database objects and a mocked sheet), so only a real run proves them.

*Where things are run.* Discord commands are typed in the channel named in the check, by an
organiser. Database queries are run as root on the server (`sudo -i`), logging in with
`MYSQL_PWD="$(cat /etc/psa/.psa.shadow)" mysql -u admin <database>`: the test database is
`puzzbot_new_test`, live is `puzzbot_new`. `ops/subpuzzle/check-2a.sh` runs checks 1 and 2 and
shows one puzzle's groups, tags, minis and roll-up records
(`check-2a.sh pre|post <database>`, `check-2a.sh state <database> <puzzle id>`); it uses that
login by itself on the server. It is read-only. (Since given answers stage 2, `pre`'s note-only query (d), "empty hidden groups the migration will remove", also lists the hidden groups of minis; they are not a fault.) Ids are
the numbers in the `id` column of `puzzles`, `tag_group` and `rollups`. A parent's hidden group
is found with
`SELECT id, name, status FROM tag_group WHERE type = 'Minimeta' AND target_puzzle_id = <parent id>`.
"The three checks" are the three queries in the block under check 2; each returns no rows every
time it is run.

*Order.*
- Before the push to test: check 1 on the test database.
- Before the push to live: check 1 on the live database, and the BEFORE steps of check 7.
- After the push to test: check 2, then build the setup below, then checks 3 to 16 in number
  order. Check 5 is marked "do first" because only a real run proves it; do not skip it. Check 7
  is for live only: skip it on test.
- After the push to live: check 2 on live, then the AFTER steps of check 7.

*Setup for checks 3 to 16 (a scratch hunt on the test site). Build it after the push to test.*
In the bot channel `!hunt Stage Two:https://example.com, tabs`. In the new hunt's channel
`!use_solved_sheet` (solved puzzles' tabs then move to the solved sheet, which is where Plain's
tab is in check 15), then `!puzzle Parent`, `!puzzle Lone`, `!puzzle Feeder One`,
`!puzzle Plain`. Find the ids with
`SELECT id, name FROM puzzles WHERE name IN ('Parent','Lone','Feeder One','Plain')`. Then in
Parent's channel `!add_mini Mini One` and `!add_mini Mini Two` (the first `!add_mini` makes
Parent a puzzle with minis; `!make_minimeta` is not needed), and `!list_minis` shows the mini
numbers 1 and 2. Then find the minis' ids with
`SELECT id, name FROM puzzles WHERE name IN ('Mini One','Mini Two')` (checks 13 and 14 need
Mini Two's).

State after the setup: Parent has minis 1 and 2, no visible group. Lone, Feeder One and Plain are
ordinary puzzles.

1. **Do first. Before the push, on test and on live: the pre-flight queries of 079.** Run these
   on the real test database before the test push, and on the real live database before the
   live push. They only read:

   ```sql
   -- (a) a mini holding any tag other than subpuzzle: expect no rows
   SELECT c.id, t.tag_group_id, t.edge_type FROM puzzles c JOIN tags t ON t.puzzle_id = c.id WHERE c.parent_puzzle_id IS NOT NULL AND t.edge_type <> 'subpuzzle';
   -- (c) puzzle-keyed rollups rows: note the number; each is moved, or dropped if its group already has a row
   SELECT COUNT(*) FROM rollups WHERE tag_group_id IS NULL AND target_puzzle_id IS NOT NULL;
   -- (d) the hidden groups the migration will remove: note them
   SELECT g.id, g.target_puzzle_id FROM tag_group g LEFT JOIN puzzles p ON p.id = g.target_puzzle_id WHERE g.type = 'Minimeta' AND (p.id IS NULL OR NOT EXISTS (SELECT 1 FROM tags t WHERE t.tag_group_id = g.id AND t.edge_type = 'subpuzzle'));
   ```

   (b) is the first two queries of the block under check 2 (the 078 CHECK and GROUP CHECK); run
   them now too.

   Expected: (a) no rows, but rows are allowed. Each is a mini that already holds a second tag
   (for example an `informs` tag from a clue assigned before 2a). The migration leaves it alone;
   the mini keeps its old tag, its clues still show on the target's table as rows named after
   the mini, and nothing needs doing before the push. Note the rows for the owner to know
   about; they are not a reason to stop (the header of `079_subpuzzle_rollups.sql`
   says the same). (b) no rows from either query. (c) a number: note it.
   (d) rows are allowed; each is an empty hidden group (for example left by a full round delete
   that kept the parent); note them. If (b) returns rows, stop and report them before pushing.
2. **Do first, after each push (test, then live). The three checks return no rows.** Run these
   on the database after the push:

   ```sql
   -- 078 CHECK (a mini with the wrong or no subpuzzle tag): expect no rows
   SELECT c.id FROM puzzles c
   LEFT JOIN tags t ON t.puzzle_id = c.id AND t.edge_type = 'subpuzzle'
   LEFT JOIN tag_group g ON g.id = t.tag_group_id
   GROUP BY c.id, c.parent_puzzle_id
   HAVING (c.parent_puzzle_id IS NOT NULL AND (COUNT(t.puzzle_id) <> 1 OR MAX(g.target_puzzle_id) <> c.parent_puzzle_id))
       OR (c.parent_puzzle_id IS NULL AND COUNT(t.puzzle_id) > 0);
   -- 078 GROUP CHECK (a hidden group in a bad state): expect no rows
   SELECT 'no subpuzzle tag' AS problem, g.id AS group_id, g.target_puzzle_id FROM tag_group g
   WHERE g.type = 'Minimeta' AND NOT EXISTS (SELECT 1 FROM tags t WHERE t.tag_group_id = g.id AND t.edge_type = 'subpuzzle')
   UNION ALL
   SELECT 'no target puzzle', g.id, g.target_puzzle_id FROM tag_group g LEFT JOIN puzzles p ON p.id = g.target_puzzle_id
   WHERE g.type = 'Minimeta' AND p.id IS NULL
   UNION ALL
   SELECT 'no target tag', g.id, g.target_puzzle_id FROM tag_group g
   WHERE g.type = 'Minimeta' AND NOT EXISTS (SELECT 1 FROM tags t WHERE t.tag_group_id = g.id AND t.puzzle_id = g.target_puzzle_id AND t.edge_type = 'target')
   UNION ALL
   SELECT 'more than one Minimeta group', MIN(g.id), g.target_puzzle_id FROM tag_group g
   WHERE g.type = 'Minimeta' GROUP BY g.target_puzzle_id HAVING COUNT(*) > 1;
   -- 079 CHECK (roll-up rows and hidden groups): expect no rows
   SELECT 'rollup without group' AS problem, r.id AS ref_id, r.target_puzzle_id AS puzzle_id FROM rollups r WHERE r.tag_group_id IS NULL
   UNION ALL
   SELECT 'hidden and visible group', MIN(g.id), g.target_puzzle_id FROM tag_group g
   WHERE g.target_puzzle_id > 0 GROUP BY g.target_puzzle_id
   HAVING SUM(g.type = 'Minimeta') > 0 AND SUM(COALESCE(g.type, '') <> 'Minimeta') > 0
   UNION ALL
   SELECT 'hidden group out of step', g.id, g.target_puzzle_id FROM tag_group g JOIN puzzles p ON p.id = g.target_puzzle_id
   WHERE g.type = 'Minimeta' AND (NOT (g.name <=> p.name) OR NOT (g.status <=> IF(p.solved, 'solved', 'active')) OR NOT (g.solve_time <=> IF(p.solved, p.solve_time, NULL)))
   UNION ALL
   SELECT 'subpuzzle tag without target', t.tag_group_id, t.puzzle_id FROM tags t JOIN tag_group g ON g.id = t.tag_group_id LEFT JOIN puzzles p ON p.id = g.target_puzzle_id
   WHERE t.edge_type = 'subpuzzle' AND (g.target_puzzle_id IS NULL OR g.target_puzzle_id = 0 OR p.id IS NULL);
   ```

   One exception first: a row reading `subpuzzle tag without target` is **not** repaired by
   running the migration again (a re-run would remove that mini's tag and hide the fault). If
   you see one, stop and report it.
   If the 079 check returns any other row, run the migration file again with the mysql client
   (`migrate.py` records 079 as applied and will not run it again), from that site's checkout on
   the server, logging in as Plesk's admin (root has no socket login there):
   `MYSQL_PWD="$(cat /etc/psa/.psa.shadow)" mysql -u admin puzzbot_new_test < migrations/079_subpuzzle_rollups.sql`
   on test, or the same with `puzzbot_new` on live. Every statement in the
   file is safe to run again (the old code can write a puzzle-keyed row in the few seconds of a
   push, which is why a re-run may be needed). Then run the three queries again. If rows
   remain, stop and report them. Run all three again after any later check that changes puzzles.
3. **A mini's answer becomes a "Subpuzzle" row, from Discord and from the dashboard.** In
   Parent's channel `!solve_mini 1 ALPHA`. Then on the dashboard board click Parent's name to
   open its mini list. Click the green tick beside Mini Two (tooltip "Mark solved"), type BETA
   in Answer, and click Solve. Open Parent's tab in its spreadsheet: its roll-up table has one
   row per mini, "Mini One" with ALPHA and "Mini Two" with BETA, each with type "Subpuzzle". On
   the board, Parent's row shows the minis badge (hover: "2/2 minis solved"). Mini One and Mini
   Two have no rows of their own on the board. Clicking Parent's name lists them underneath,
   both solved.

   State now: Parent has minis 1 and 2, both solved; no visible group.
4. **A mini with two answers.** In Parent's channel `!add_mini Mini Three`. In Mini Three's own
   thread `!solve GAMMA`, then `!add_answer DELTA` (`!solve` archives the thread; typing
   `!add_answer` in it reopens it, and it is archived again afterwards. If you prefer the
   dashboard: click the red cross beside Mini Three in Parent's mini list, type DELTA, and click
   Add answer). `!answers 2` is refused for a mini by design; do not use it. Parent's table
   shows two rows for Mini Three, named "Mini Three (1 of 2)" and "Mini Three (2 of 2)", with
   GAMMA and DELTA.

   State now: Parent has minis 1 to 3, all solved.
5. **Do first. A promoted parent keeps its minis' rows and its feeders' rows in one table.** In
   Parent's channel `!add_mini Mini Four` (it is mini number 4), then `!convert_to_meta` (it
   replies with a meta code; note it as code G). In Feeder One's channel `!solve EPSILON`, then
   `!feeds G EPSILON`. In Parent's spreadsheet tab there is ONE table, with "Subpuzzle" rows
   (Mini One to Mini Three, answers filled in; Mini Four with no answer yet) and a "Feeder" row
   named Feeder One with EPSILON. Now in Parent's channel `!solve_mini 4 ZETA`: Feeder One's
   row is still there, and Mini Four's row now has ZETA. (This is the fault noted in stage 1:
   before 2a the mini roll-up and the group roll-up removed each other's rows.)

   State now: Parent is the target of the visible group G, holds minis 1 to 4 (all solved), and
   Feeder One feeds G.
6. **The answers panel lists the minis, as the sheet table does.** On the board, in Parent's
   group header (group G), click "View aggregated answers". The panel lists Mini One to Mini
   Four, then Feeder One with EPSILON: the same puzzles as Parent's sheet table (ruled
   2026-12-12, item 4 above).
7. **Do first, on live only. Hunt 187: one row per answer, and solver columns stay put.** The
   parent of 26 minis in hunt 187 is puzzle 5532. The best place is a copy of the live
   database with a working bot; if there is none, do the AFTER steps on live straight after the
   live push, having done the BEFORE steps first. BEFORE the push: open the parent's
   spreadsheet tab, count its roll-up table rows (26 expected) and note which minis have
   solver-typed note columns inside the table and what is typed in each. AFTER the push, in
   hunt 187's main channel type `!rebuild` (organiser; run outside a group's channel it
   rebuilds every meta, and the table of every puzzle with minis that is not a meta, so the
   parent's table either way; the count in its reply includes that table). Then open the parent's tab again: one
   row per answer (about 78 in all, since 17 minis have 2 to 9 answers), no row appears twice,
   and each solver-typed note column is still beside the same mini as before. If a row is
   doubled, or a note has moved to another mini, stop and report it.
8. **Convert back, and swap a target away: the parent's table is there straight afterwards.** In
   Parent's channel `!convert_to_puzzle`. Without waiting, open Parent's tab: the table is
   there and lists Mini One to Mini Four, with no feeder rows. `!list_minis` in Parent's channel
   still lists Mini One to Mini Four, and on the board they are still listed under Parent (click
   its name), not as puzzles of their own. Then `!convert_to_meta` again
   (note the new code as G2), and in Lone's channel `!feeds G2`. In Lone's channel
   `!make_target`; it asks with buttons: click "Keep Parent in <group>". Parent's tab still has
   its table listing its minis straight away, and the group's own table is on Lone's tab, with
   no mini rows. `!list_minis` in Parent's channel still lists Mini One to Mini Four, and on the
   board they are under Parent, not under Lone (Lone has no minis badge). Run the three checks
   of check 2: still no rows.

   State now: Lone is the target of the visible group G2 (code G2); Parent is a member of G2,
   not its target, and holds minis 1 to 4 under its own hidden group (look up its id with the
   query at the top); Feeder One's membership is not relied on again.
9. **A parent's name and status follow it.** In Plain's channel `!add_mini Plain Mini`. Rename
   Plain: `!rename_puzzle Plain Renamed` in its channel. Then
   `SELECT name FROM tag_group WHERE type = 'Minimeta' AND target_puzzle_id = <Plain id>`
   returns "Plain Renamed". Then `!solve THETA` in Plain's channel (a puzzle with minis is
   solved like any puzzle) and
   `SELECT status FROM tag_group WHERE type = 'Minimeta' AND target_puzzle_id = <Plain id>`
   returns `solved`.

   State now: Plain (now named "Plain Renamed") is solved and has one mini, "Plain Mini".
10. **A mini cannot be tagged, and cannot have minis.** In Mini One's own thread type
    `!feeds G2`: the reply is "A mini can't be tagged into a group." and nothing is changed. In
    the same thread `!add_mini Nope`: the reply is "A mini can't have minis of its own." Also
    `!feeds_only G2`: the same refusal as `!feeds`.
11. **The stale-sheet badge on a parent.** If there is a way to make a sheet refresh fail (for
    example, removing the service account from the spreadsheet for a moment), do so and solve
    Plain Mini (`!solve_mini 1 IOTA` in Plain's channel); the dashboard shows the stale badge on
    Plain, and it clears when the refresh works again. That way is not confirmed from the code. Otherwise read the roll-up record for
    Parent's hidden group (id from the query at the top; after check 8 Parent has one):
    `SELECT id, tag_group_id, target_puzzle_id, last_ok FROM rollups WHERE tag_group_id = <hidden group id>`
    returns ONE row, with `tag_group_id` set, `target_puzzle_id` NULL and `last_ok` 1.
12. **A mini cannot be tagged from the dashboard.** Minis have no card on the board and the
    mini list offers only the solve and notes buttons, so no route is expected. Look for one; if
    none is offered, note that and move on. If one is offered and works, report it: the message
    should be "A mini can't be tagged into a group.", not a code.
13. **Evidence from a mini's sheet goes to a target puzzle.** In Mini Two's thread type
    `!clue mini clue text`. On the dashboard open the Evidence panel, find that clue (source
    Mini Two), and in its "Assign target..." box choose Lone. Lone's tab's table gains a row
    named Parent (a mini's clue counts as its parent's, ruled 2026-12-12), type "Information",
    content "mini clue text".
    `SELECT tag_group_id, edge_type FROM tags WHERE puzzle_id = <Mini Two id>` still shows only
    its `subpuzzle` row, and
    `SELECT edge_type FROM tags WHERE puzzle_id = <Parent id> AND tag_group_id = <Lone's group id>`
    (Lone's group is G2) now includes `informs`, beside Parent's tag from check 8. Then in the
    Evidence panel click the clue's target box (it reads "Lone") and clear it with the cross at
    the end of the box (unassign it): the row leaves Lone's table, and the
    same query no longer includes `informs`.

    State now: Parent holds its tag onto G2 from check 8 and no `informs` tag; the clue is
    stored, with Mini Two as its source and no target.
14. **`!sync` leaves minis alone.** *As first written this check could not be run (found on
    test 2026-12-13): `!sync` works on a group that owns its category, and G2 was made by
    converting Parent in place, so it owns Parent's channel, not a category. In Lone's channel
    `!sync` replies "Could not find the group for this category.", which is right.* To run it,
    use a group made with its own category (one created as a round), whose channel list holds a
    puzzle with minis: `!sync` in that group's main channel replies "Synced N puzzle(s) to
    <group>" with no "skipped" ending, because minis are threads, which `!sync` does not see.
    Afterwards a mini's tags (`check-2a.sh state <database> <mini id>`) still show only its
    `subpuzzle` row. The automated tests cover the skip itself.
15. **The last mini goes: the table goes, and nothing is left behind.** Use Plain (one mini, now solved).
    First note Plain's hidden group id (`SELECT id FROM tag_group WHERE type = 'Minimeta' AND target_puzzle_id = <Plain id>`,
    one row) and `SELECT COUNT(*) FROM rollups WHERE tag_group_id = <that id>` (1 if its table
    was ever rendered). In the mini's own thread `!delete_mini` and confirm. The roll-up table
    is gone from Plain's tab (it is in the solved spreadsheet). Then
    `SELECT COUNT(*) FROM tag_group WHERE target_puzzle_id = <Plain id>` returns 0 and
    `SELECT COUNT(*) FROM rollups WHERE tag_group_id = <that hidden group id>` returns 0.
    Then, on Parent (it is not a target, so this is allowed), note Parent's hidden group id the
    same way, and in Parent's channel `!remove_minimeta` and confirm: both counts are 0 for
    Parent's id too, and no `Minimeta` group and no `rollups` row is left for Parent. Both
    deletes also leave the three checks of check 2 empty: run them.

    State now: neither Plain nor Parent has minis or a hidden group.
16. Delete the scratch hunt when done: `!delete_hunt` in its main channel; it asks to confirm.

Not confirmed from the code: the way to make a sheet refresh fail (check 11). Everything else
(the dashboard controls, the Evidence picker, the `!make_target` buttons, the reply wording) was
read from the source, but the whole script has not been run.

**Stage 1: built 2026-12-12 on branch `subpuzzle-stage-1`, since merged and pushed.** The
checklist as it was run. Every mini now has a `subpuzzle` tag into its parent's group, and
every parent has a hidden group of type `Minimeta`. Nothing should look different on
screen; the checks are mostly in the database. Where this build differs from the design:
a hidden group has no home (`category_id` is NULL), and promote, convert back and target
swap of a puzzle with minis are handled in stage 1.

For the stage 2 plan:
- `_promote_group_to_target` can reuse an existing member as a group's new target. If that
  member has minis, it then has both a hidden group (holding its minis' tags) and the
  visible one. The CHECK query still passes.
- A puzzle whose channel id is still held as the home of an earlier in-place group, one
  that outlived it as target, cannot be promoted again (unique key on `category_id`). True
  before this work too.
- `!add_mini` already works on any puzzle today: `create_mini` makes the parent a minimeta
  itself (user, 2026-12-12; the spec's table says it is refused, which is wrong). What stage
  2 adds is "Add mini" in the puzzle drawer, removing `!make_minimeta`, and the refusals
  (a mini cannot have minis).
- A hidden group's status is not kept in step: the solve hook finds groups through visible
  tags, the migration wrote `solved` for a solved parent while a group made later starts
  `active`, and a convert to meta carries whatever it had. Decide whether promote sets the
  status from the puzzle.
- A hidden group's name is set when it is made and goes stale if the parent is renamed
  (promote resets it). The duplicate-name check ignores hidden groups.
- `!feeds <code>` typed in a mini's thread is not refused, so a mini can hold a visible tag
  beside its `subpuzzle` tag.
- Stage 2's migration should remove any `Minimeta` group with no `subpuzzle` tags or no
  target puzzle (the GROUP CHECK query lists them). One known way to make one: a full round
  delete that removes a mini but keeps its parent.
- The header comment of `078_subpuzzle_tags.sql` says re-running it repairs any row either
  check reports. It repairs only a mini with no tag and a missing `target` tag.
- `puzzle_service.reconcile`'s docstring still says minis are untagged.
- Not about minis, still open from 2026-12-12: widen the "Assigned to" column on new Meta
  Matching tabs? Ruled (user, 2026-12-12): an erased note is **not** announced in the channel.
- Ruled (user, 2026-12-12): stage 2 is two pushes, 2a (the switch underneath) and 2b
  (commands and screens). The split and the calls on the notes above are in the design,
  "Stage 2 rulings".

The setup below has not been run. It was written from the code and the migration header, so
if a step does not behave as written, note it. "Do first" marks the checks that rest on
behaviour the automated tests only mock (the service tests for e, f and g use mocked
database objects).

"The CHECK queries" are the two in the header of `migrations/078_subpuzzle_tags.sql`: CHECK
(the mini side) and GROUP CHECK (the group side). Both should return no rows every time they
are run. If either returns rows, run `078_subpuzzle_tags.sql` again (it is safe to re-run),
then both checks again; if rows remain, stop and report them.

*Database checks run as root on the server (`sudo -i`, then the `mysql` client on the test
database). Ids are the numbers in the `id` column of `puzzles` / `tag_group`.*

*Do first (in this order):* check 1, on copies of the databases, BEFORE the push. Then checks
12 to 14 (e, f, g), on the test site AFTER the push, in the scratch hunt made in "Setup for 4
to 15" below (do that setup and checks 4 to 11 first, or at least the setup and check 9, which
makes the new Parent). Then check 3.

1. **Do first. Repeat the trial run of the migration on a copy of each database.** Two
   statements of `078_subpuzzle_tags.sql` changed after the earlier trial run: the first now
   writes NULL for the hidden group's `category_id` where it wrote the parent's channel id,
   and the third now puts a mini in the parent's visible group when it has one, and skips a
   mini that already has a `subpuzzle` tag. On a copy of the live database and a copy of the
   test database, run the five PRE-FLIGHT queries, then the migration, then both CHECK
   queries, then the migration again. A clean result is:
   - pre-flight 1 (a mini that has minis) returns no rows;
   - pre-flight 2 (a mini that already has a tag) returns no rows;
   - pre-flight 3 (a parent that is already a target) returns rows only for parents you
     expect; note the count;
   - pre-flight 4 (a hidden group already exists) returns no rows;
   - pre-flight 5 (a `subpuzzle` tag already exists) returns no rows;
   - after the migration, both CHECK queries return no rows;
   - the second run of the migration changes nothing (same row counts in `tag_group` and
     `tags` before and after it).

   A row from pre-flight 4 or 5 is a row this release would hide from every screen: stop and
   report it.

   Copy these from the migration header and run them as written:

   ```sql
   -- pre-flight 1: expect no rows
   SELECT c.id FROM puzzles c JOIN puzzles gc ON gc.parent_puzzle_id = c.id WHERE c.parent_puzzle_id IS NOT NULL;
   -- pre-flight 2: expect no rows
   SELECT c.id, t.tag_group_id, t.edge_type FROM puzzles c JOIN tags t ON t.puzzle_id = c.id WHERE c.parent_puzzle_id IS NOT NULL;
   -- pre-flight 3: allowed, note the count
   SELECT DISTINCT p.id FROM puzzles p JOIN puzzles c ON c.parent_puzzle_id = p.id JOIN tag_group g ON g.target_puzzle_id = p.id;
   -- pre-flight 4: expect no rows before the first run
   SELECT id FROM tag_group WHERE type = 'Minimeta';
   -- pre-flight 5: expect no rows before the first run
   SELECT puzzle_id FROM tags WHERE edge_type = 'subpuzzle' LIMIT 1;
   -- CHECK: expect no rows after the migration, and at any later time
   SELECT c.id FROM puzzles c
   LEFT JOIN tags t ON t.puzzle_id = c.id AND t.edge_type = 'subpuzzle'
   LEFT JOIN tag_group g ON g.id = t.tag_group_id
   GROUP BY c.id, c.parent_puzzle_id
   HAVING (c.parent_puzzle_id IS NOT NULL AND (COUNT(t.puzzle_id) <> 1 OR MAX(g.target_puzzle_id) <> c.parent_puzzle_id))
       OR (c.parent_puzzle_id IS NULL AND COUNT(t.puzzle_id) > 0);
   -- GROUP CHECK: expect no rows after the migration, and at any later time
   SELECT 'no subpuzzle tag' AS problem, g.id AS group_id, g.target_puzzle_id FROM tag_group g
   WHERE g.type = 'Minimeta' AND NOT EXISTS (SELECT 1 FROM tags t WHERE t.tag_group_id = g.id AND t.edge_type = 'subpuzzle')
   UNION ALL
   SELECT 'no target puzzle', g.id, g.target_puzzle_id FROM tag_group g LEFT JOIN puzzles p ON p.id = g.target_puzzle_id
   WHERE g.type = 'Minimeta' AND p.id IS NULL
   UNION ALL
   SELECT 'no target tag', g.id, g.target_puzzle_id FROM tag_group g
   WHERE g.type = 'Minimeta' AND NOT EXISTS (SELECT 1 FROM tags t WHERE t.tag_group_id = g.id AND t.puzzle_id = g.target_puzzle_id AND t.edge_type = 'target')
   UNION ALL
   SELECT 'more than one Minimeta group', MIN(g.id), g.target_puzzle_id FROM tag_group g
   WHERE g.type = 'Minimeta' GROUP BY g.target_puzzle_id HAVING COUNT(*) > 1;
   ```

   The GROUP CHECK does not report a puzzle that has both a hidden and a visible group (the
   known mixed state, see "For the stage 2 plan" above).

   Also on the copy, `SELECT type, category_id FROM tag_group WHERE type = 'Minimeta'
   LIMIT 5`: every row should show `Minimeta` and NULL.

*Before the push to test:* take a screenshot of a hunt that has minis (on live, hunt 187's
parent with 26 minis is the one to use): the board, Arrange, the Matching panel and the
parent's sheet tab, for check 3. Run the five pre-flight queries on the real test database,
and the same five on the real live database before the live push. Pre-flight 4 and 5 must
return no rows.

*After the push to live:* run both CHECK queries on the live database. Both return no rows.

*After the push to test:*

   **Done 2026-12-12** on dumps of live and test taken that morning (three tables each,
   loaded as scratch tables, since dropped; the dumps are deleted). Live: 9 parents, 72
   minis; all five pre-flight queries empty; 9 groups (all with an empty home), 9 `target`
   and 72 `subpuzzle` tags made; both checks empty; a second run changed nothing. Test: 4
   parents, 9 minis; the same clean result (4 groups, 4 + 9 tags). Repeat it only if the
   migration file changes again or the push is days away.

2. Both CHECK queries on the test database return no rows. Run them again after every step
   below that changes puzzles; they should stay empty.
3. **Do first. A hunt that had minis before the push looks the same.** Open the same hunt
   as in the screenshots: the board, Arrange, the Matching panel and the parent's sheet tab
   look as they did. No mini appears as a member or feeder of its parent anywhere, and no
   mini has a card in Arrange.

*Setup for 4 to 15 (a scratch hunt on the test site):* in the bot channel
`!hunt Stage One:https://example.com, tabs`. In the new hunt's channel `!use_solved_sheet`,
then `!puzzle Parent`, `!puzzle Other`, `!puzzle Lone`. Find each id with
`SELECT id, name FROM puzzles WHERE name IN ('Parent','Other','Lone')`.

4. In Parent's channel: `!make_minimeta`, then `!add_mini Child One`. The nested list under
   Parent on the dashboard shows Child One. Run
   `SELECT type, category_id FROM tag_group WHERE target_puzzle_id = <Parent id>`: one row,
   `Minimeta` and NULL. Both CHECK queries return no rows.
5. Solve and unsolve Child One from the dashboard: Parent's roll-up on its sheet updates
   each time. Both CHECK queries return no rows.
6. In Parent's channel: `!delete_mini 1`.
   `SELECT COUNT(*) FROM tag_group WHERE target_puzzle_id = <Parent id>` returns 0.
7. In Parent's channel: `!add_mini Child One` and `!add_mini Child Two`, then
   `!remove_minimeta`; it asks to confirm: confirm. The same count returns 0. Both CHECK
   queries return no rows.
8. In Parent's channel: `!make_minimeta`, `!add_mini Child One`, `!add_mini Child Two`
   again. In Child Two's own thread type `!delete_puzzle` and confirm (not `!delete_mini`).
   Parent still has one mini and the count of rows targeting Parent is 1. Then do the same
   in Child One's thread (it is now the last mini): the count is 0. No `tag_group` row
   targets Parent.
9. Add a mini to Parent again (in Parent's channel `!make_minimeta`, `!add_mini Child One`),
   then delete Parent from the dashboard (Delete puzzle…). No `tag_group` row targets its id;
   both CHECK queries return no rows. Make Parent again: in the hunt's channel
   `!puzzle Parent`. Look up its id again; checks 12 to 14 use this new Parent id.
10. A puzzle that is already a target gets a mini. In Other's channel: `!convert_to_meta`.
    Then `!make_minimeta` and `!add_mini Other Child` in the same channel.
    `SELECT COUNT(*) FROM tag_group WHERE target_puzzle_id = <Other id> AND type = 'Minimeta'`
    returns 0. Both CHECK queries return no rows. "Other Child" shows nested under Other but
    does not appear as a member or feeder of Other's meta group on the board, or as a card
    in Arrange.
11. A scratch hunt with a parent that has minis, then delete the whole hunt. In the bot
    channel `!hunt Stage One Scratch:https://example.com, tabs`. In that new hunt's main
    channel `!puzzle Scratch Parent`. In Scratch Parent's channel `!make_minimeta`, then
    `!add_mini Scratch Child`. Note the hunt's id
    (`SELECT id FROM hunts WHERE name = 'Stage One Scratch'`). In that hunt's main channel
    `!delete_hunt`; it asks to confirm: confirm. `SELECT COUNT(*) FROM tag_group WHERE
    hunt_id = <that id>` returns 0. Both CHECK queries return no rows.

Checks 12 to 14 use the new Parent id (from check 9). The convert commands and
`!make_target` need an organiser.

12. **Do first. Convert a parent with minis to a meta.** In Parent's channel
    `!make_minimeta`, `!add_mini Child One`, `!add_mini Child Two`. Then convert it, in
    either way: the dashboard's "Convert to meta" on its card, or `!convert_to_meta` in
    Parent's channel. No error. Run
    `SELECT id, type, category_id FROM tag_group WHERE target_puzzle_id = <new Parent id>`:
    ONE row, type `Metapuzzle`, `category_id` equal to Parent's channel id (see
    `SELECT channel_id FROM puzzles WHERE id = <new Parent id>`). Both CHECK queries return
    no rows. Both minis still show under Parent as before.
13. **Do first. Convert it back.** In Parent's channel `!convert_to_puzzle` (the dashboard's
    "Convert to feeder (keep puzzle)…" does the same). Run the query from check 12 again,
    with the new Parent id: ONE row, type `Minimeta`, `category_id` NULL. Its id is a new
    one. Both CHECK queries return no rows. Both minis still show under Parent.

13a. A group can still take Parent's name (do this between 13 and 14, while Parent holds
    minis and has no visible group). In Other's channel `!rename_group Parent`. The bot
    replies "I've renamed the group.", not "A group called **Parent** already exists". Then,
    in the same channel, `!rename_group Other` to put the name back (check 14 needs it).

14. **Do first. Change a group's target and keep the old one.** Convert Parent to a meta
    again, this time with `!convert_to_meta` in Parent's channel, and read the group's code
    from its reply ("…using its meta code XXXXXX"), not from the pinned message. In Lone's
    channel, tag Lone into Parent's group (`!feeds <that code>`). Then in Lone's channel
    `!make_target`; Lone becomes the group's target, and when asked, choose that the old
    target (Parent) stays in the group. Run
    `SELECT id, type, category_id FROM tag_group WHERE target_puzzle_id = <new Parent id>`:
    ONE row of its own, type `Minimeta`, `category_id` NULL. Both CHECK queries return no
    rows. Both minis still show under Parent, not under Lone.
15. Delete the scratch hunts when done: `!delete_hunt` in each hunt's main channel; it asks
    to confirm: confirm.

Names to confirm: `!make_target`'s prompt wording for "keep the old target in the group"
was not read from the code (it is the choice offered when a group already has a target).
The dashboard buttons are quoted from the source: "Convert to meta" and "Convert to
feeder (keep puzzle)…". The `!rename_group` replies in 13a are quoted from the source.

**Open for the design pass**

- Example A makes an ordinary puzzle a target puzzle, which switches on what follows from
  `is_target`. Already fine: a group can have a target and no category of its own (a target
  converted in place; `has_own_category` in `bot/web/data.py`), the target tab layout is what a
  parent uses today, and 1g removes the solved-spreadsheet exemption. Ruled (user, 2026-12-11): a group
  with only `subpuzzle` members gets no board section and no Discord tag of its own (the
  puzzle-piece tag); it gets both once a puzzle is tagged onto it with any other tag type.
  Deleting a parent whose group has only `subpuzzle` members deletes the parent, its
  subpuzzles and the group together; once other puzzles are tagged onto it, deleting it is
  refused as for any target puzzle. In a tabs hunt a target puzzle
  whose group has only `subpuzzle` members is not moved to the front of the spreadsheet; it
  sorts with the ordinary puzzles.
- Ruled (user, 2026-12-11): `parent_puzzle_id` is dropped, not kept as a derived convenience. The
  `subpuzzle` tag is the only record of a child's parent; the column goes in the migration.
- Ruled (user, 2026-12-11): a target puzzle with both `subpuzzle` and `feeds` members is labelled
  just "meta", as any target puzzle with `feeds` members is. (With only `subpuzzle` members it is
  not labelled a meta, as above.)
- Migration for existing hunts (groups, tags and placements for every parent and child).
- A child's thread as a chat in the extension (user, 2026-12-11: look at it with this work).
  Today the extension treats a child as its parent: the chat lookup by sheet and by id returns
  the parent's channel, and a child's thread is in no unread list. The extension has its own
  store release cycle.
- Not traced: why hunt 187 has children solved with 2–7 answers while expected reads "1?".
- Order and timing (user, 2026-12-11): section 1, then point 5, then the `subpuzzle` tag
  (2–4, 6); all three locked in before Mystery Hunt (January 2027).

### Security hardening (lower priority — internal, role-gated site)

- ✅ **DONE** (`d45a74e`) Sanitize raw `str(exc)` in error responses (`actions.py`); reject the
  placeholder/short `session_secret` at startup.
- ✅ **DONE** (`897bcfb`) CSRF double-submit cookie — non-HttpOnly `csrf_token` cookie echoed as
  `X-CSRF-Token` header; `before_request` guard on all mutating `/api/` requests.

---

## Appendix — provenance

Four background multi-agent workflows (71 + 12 + 4 + 7 agents) produced and verified this:
- `puzzlebot-improvements` — subsystem map, meta-meta deep-dive, 3-way design panel + judge, 58
  candidate improvements each adversarially verified vs the code.
- `puzzlebot-clusters-capstones` — web research (MITMH 2026, Puzzle Boat 10, hunt-tracker patterns),
  unified typed-edge model, minimeta-cluster + capstone designs, integration plan, verification.
- `puzzlebot-capability-spike` — threads / GSheets Tables / other postdating features, verified
  against the pinned deps (discord.py 2.7.1, google-api-python-client 2.197.0). **Zero dep bumps.**
- `puzzlebot-architecture-roadmap` — Discord-coupling footprint, model-first vs conservative + judge,
  the M0–M11 sequence.

Resolved: round-vs-tag-group (→ typed groups on existing tables, M6); model-first scope (direction
not scope, M3/M4); capability gating (zero dep bumps); snapshot-vs-formula (always snapshot).
Still live: explicit-selection membership (folded into M6/M7 as an ad-hoc group); cycle-guard design
(M6); native-Table `copyTo`/`duplicateSheet` survival (probe in M2); cluster-archive stale-pointer
(folded into M8).
