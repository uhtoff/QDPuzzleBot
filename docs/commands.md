# Bot command reference

The canonical list of the Discord bot's chat commands — what each one does, its
arguments, where to run it, and who may use it. It mirrors the per-command help text
(the docstrings in `bot/cogs/*.py`, shown by `!help <command>` in Discord); when they
disagree, **the code is the source of truth** — fix both.

- **Prefix:** `!` (configurable via `config.json` → `prefix`). `!help` lists everything;
  `!help <command>` shows usage and examples for one command.
- **Definitions:** commands live in three cogs —
  - `bot/cogs/puzzles.py` — hunts, groups, puzzles, solving, grouping, archiving.
  - `bot/cogs/voice.py` — voice channels.
  - `bot/cogs/utility.py` — bot info/utility.
- **Hybrid commands** (marked *slash* below) also work as Discord slash commands.
- **Permissions** — a guild either *pins* each tier to specific role **ids**
  (`!set_admin_roles` / `!set_organiser_roles`, resolved by `bot/core/role_gate.py`) or,
  until it does, falls back to matching role **names** from `bot/core/constants.py`:
  - *Admins/mods* = roles named `Moderator`, `mod`, `admin`.
  - *Organisers/admins* = the above plus `Organiser`, `Organisers`, `Organizer`, `Organizers`.
  - While a tier is matched by name, anyone who can create a Discord role can grant
    themselves that tier — `!show_auth_roles` says which state you are in.
  - Commands with no role note are open to everyone.
- **`meta_code`** is a TagGroup's 6-character group code (shown on the group's pinned
  info; slash commands autocomplete it). On the bang path you may also pass the group's
  **name** (or a unique part of it) — the resolver matches the code, then the name, scoped
  to the current hunt, and lists candidates when ambiguous. See [AGENTS.md](../AGENTS.md)
  for the TagGroup / feeds / informs data model.

## Permissions at a glance

Every command, grouped by the tier that gates it. The per-command tables below repeat this
in their *Who* column; this one is for answering "what can a solver actually do?" without
reading all of them. Tiers nest — `ORGANISER_ROLES` includes the admin role names
(`bot/core/constants.py`), so an admin passes every organiser check.

| Tier | Area | Commands |
|---|---|---|
| **Anyone** | Create | `!puzzle` (`!p`) · `!add_mini` · `!add_sheet` · `!add_template` · `!register_sheet` |
| | Solve | `!solve` (`!s`) · `!backsolve` (`!bs`) · `!unsolve` (`!u`) · `!mark_as_complete` · `!add_answer` · `!change_solution` · `!partial` (`!ps`) · `!answers` · `!feeders` · `!remove_answer` · `!solve_mini` · `!unsolve_mini` · `!add_given` · `!edit_given` · `!remove_given` · `!given` |
| | Tag | `!feeds` · `!feeds_only` · `!informs` · `!informs_only` · `!groups_with` · `!groups_only_with` · `!remove_from` · `!feeds_nothing` · `!feeds_something` |
| | Annotate | `!note` · `!erase_note` · `!clue` · `!clues` · `!link` · `!status` · `!priority` · `!type` |
| | Voice | `!voice` (`!vc`) |
| | Read | `!info` · `!list_puzzles` (`!list`) · `!list_minis` · `!list_additional_sheets` · `!canvas` · `!info_bot` · `!invite` · `!starttime` · `!uptime` · `!ipn` |
| **Organisers/admins** | Create groups | `!new_group` (`!r`, `!mp`, `!metapuzzle`, `!capstone`, `!cs`, `!runaround`, `!ra`, `!group`, `!g`) |
| | Rename & delete | `!rename_puzzle` · `!rename_group` · `!delete_puzzle` · `!delete_group` · `!delete_mini` · `!delete_minis` · `!remove_sheet` · `!unlink_sheet` |
| | Restructure | `!convert_to_meta` · `!convert_to_capstone` · `!convert_to_runaround` · `!convert_to_metapuzzle` · `!convert_to_group` · `!convert_to_puzzle` · `!make_target` · `!sync` |
| | Category layout | `!extract_target_to_category` · `!consolidate_to` · `!backfill_glyphs` · `!absorb_category` · `!move_to_top` · `!move_to_bottom` · `!move_to_solved` · `!tidy_category` |
| | Sheets | `!move_sheet_to` · `!own_file` · `!collect_sheets` |
| | Maintenance | `!reconcile` · `!rebuild` · `!rebuild_matching` · `!list_tags` · `!media_stats` · `!media_sweep` · `!refresh_pins` · `!start_reminders` · `!stop_reminders` |
| **Admins/mods** | Hunt lifecycle | `!hunt` (`!h`) · `!delete_hunt` · `!use_solved_sheet` · `!sheet_mode` · `!set_hunt_role` · `!hunt_complete` · `!hunt_not_complete` · `!setup_server` · `!post_role_panel` · `!send_invites` · `!invite_player` · `!mod_invite` · `!set_template_link` · `!show_template_link` · `!set_setup_emoji` · `!set_setup_emoji_fill` · `!show_setup_emoji` · `!copy_emoji` |
| | Settings | `!set_login` · `!set_team` · `!set_start` · `!set_end` · `!update_settings` · `!show_settings` · `!show_puzzle_settings` |
| | Voice | `!voice_cleanup` · `!voice_per_puzzle` |
| | Roles | `!set_admin_roles` · `!set_organiser_roles` · `!show_auth_roles` |
| | Archive | `!archive_hunt` · `!archive_hunt_to_hub` · `!archive_multi_team` · `!archive_group` · `!archive_category` · `!archive_channel` · `!archive_solved_manually` |
| | Other | `!debug_puzzle_channel` |

Two things the table can't show:

- **The Organiser tier switches itself off.** On a guild with nothing configured or named for
  the Organiser tier, `organiser_gate_active()` is false and every organiser check passes for
  every member — a deliberate convenience for small single-team guilds. The Admin tier is
  never bypassed.
- **The dashboard agrees with this table.** Every operation available on both surfaces
  carries the same tier on each; where only one surface has it, its row says so.

## Hunt management

| Command | Aliases | Arguments | Where | Who | Does |
|---|---|---|---|---|---|
| `!hunt` | `!h` | `name:url[, role][, files\|tabs][, voice][, full]` | bot channel | admins/mods | Create a hunt: category, general channel, sheets. Optional role gates visibility. New hunts get one spreadsheet per group in a Drive folder (see [Groups mode](user-guide.md#groups-mode-one-spreadsheet-per-group)); append `, files` for one spreadsheet per puzzle (see [Files mode](user-guide.md#files-mode-one-spreadsheet-per-puzzle)), or `, tabs` for a single spreadsheet with a tab per puzzle. New hunts get the compact sheet header; append `, full` for the original labelled sheet header. |
| `!setup_server` | | `hub-id hub-role-id hunt-url hunt name[, files\|tabs][, multi-team]` | a fresh team server | server owner + hub admin | Set up a server just made from the team-server template (the hunt gets one spreadsheet per group unless a trailing `, files` on the hunt name asks for one spreadsheet per puzzle, or `, tabs` for a single tabbed spreadsheet; a trailing `, multi-team` — the setup page's "Are we fielding more than one team?" — joins or starts the hub's multi-team hunt of that name, with its no-spoiler and finishers channels; the clauses go in either order): checks it matches the template, copies the hub's settings, pins `mod` as the admin role, creates the hunt gated to a team role named after the hub role, records the hub role as the hunt's roster, and posts the `#lobby` welcome with its Join/Leave panel. Re-run to finish a run that stopped partway; once complete it refuses for good on that server. The dashboard setup page (linked from the bot's greeting) does the same, with optional Send invites. See the [new server playbook](new-server-playbook.md#team-servers-one-per-team-per-hunt). Once setup has replied, the hub's emoji are copied in the background (templates carry none) and that summary is posted in the same channel: see `!copy_emoji`. |
| `!hunt_complete` | | | hunt channel on a team server | admins/mods | Mark this team finished in its multi-team hunt: its hub role gains the hub's finishers channel and `🏁 **{team}** has finished!` is posted there. Archives nothing. No-op if already marked. Also the **Finished the hunt** switch in the hunt's **Manage** view and a button on the Team servers page. |
| `!hunt_not_complete` | | | hunt channel on a team server | admins/mods | Undo `!hunt_complete`: the team's hub role loses the finishers channel. No-op if not marked. |
| `!post_role_panel` | | `hunt name` | bot channel | admins/mods | Post the `#lobby` Join/Leave panel for a hunt made by `!setup_server` — `!setup_server` already posts one; use this if it was deleted or the server predates the panel. Join is for people holding the hunt's hub role (hub admins also get `mod`); Leave removes both. Old panels keep working. |
| `!send_invites` | | `hunt name` | bot channel | admins/mods | DM a private, single-use invite to this team server to everyone holding the hunt's hub role; they get the team role on arrival. Skips anyone already here or already invited, so re-running is safe. After the first run, anyone given the hub role is DM'd automatically. Names (never links) anyone whose DMs are closed. |
| `!invite_player` | | `user id or name` | bot channel | admins/mods | DM one hub-role holder a fresh invite to this team server; if their DMs are closed, it's DM'd to you to pass on privately. (`!invite` is the bot's own invite link.) |
| `!mod_invite` | | `hunt name` | hub bot channel | admins | Post a reusable, non-expiring invite to that hunt's team server in the hub's admin channel (the hub's `discord_bot_channel`) — for mods who aren't on the team server yet. Refuses if `@everyone` can see that channel (the bot posts nothing there while it is visible). The reply never contains the link; re-running re-posts the same one (or a fresh one if it was deleted). `!setup_server` posts it on a clean finish; `!archive_hunt_to_hub` deletes it when it leaves the team server. |
| `!set_template_link` *(slash)* | | `[link]` | bot channel | admins | Store the hub's team-server template link (accepted forms: `https://discord.new/<code>`, `discord.new/<code>`, `https://discord.com/template/<code>`; stored as the canonical `https://discord.new/<code>`). With no argument it clears the link. Also editable on the dashboard's Server settings. Guild-only. |
| `!show_template_link` *(slash)* | | — | any channel | admins | Post the stored template link, plus a browser fallback (`https://discord.com/template/<code>`) for when the desktop app ignores `discord.new` links, in the hub's admin channel (the hub's `discord_bot_channel`) and nowhere else. Refuses if `@everyone` can see that channel. The reply never contains the link. Guild-only. |
| `!set_setup_emoji` *(slash)* | | `[name, name, ...]` | hub bot channel | admins | Replace the hub's **pinned** emoji list: the custom emoji copied first, in this order, to each team server (by `!setup_server`, the setup page and `!copy_emoji`). Names are exact and case-sensitive, as Discord shows them; a name this server has no emoji for is reported and nothing is saved. With no argument it clears the list. A hub that has never set one pins `backsolved, solved, presolved, skipped, what, QD, adat, MATE, MATELove, MATEConfuzzled, MateShocked, MATEEmbarrassed, MATEConfused, happybean, captainpi, rock_lobster, spring`. Also on the dashboard's Server settings. Guild-only. |
| `!set_setup_emoji_fill` *(slash)* | | `0-50` | hub bot channel | admins | Set how many still emoji a team server is filled up to (default 40; 0 = pinned only). After the pinned ones, the hub's other still emoji are copied newest first until the team server has this many in all, counting the team's own. Animated emoji are copied only when pinned and do not count. Also on the dashboard's Server settings. Guild-only. |
| `!show_setup_emoji` *(slash)* | | — | any channel | admins | Show the pinned list (marking any name this server no longer has an emoji for) and the fill number. Guild-only. |
| `!copy_emoji` | | — | a team server | server owner, or admins/mods there | Copy the hub's emoji to this team server again, by the same rule as setup: pinned first, then the hub's newest still emoji up to the hub's fill number. A name already here is left alone and nothing is ever removed or replaced, so re-running is safe; once the server has the fill number it adds only missing pinned ones. Reports how many pinned were copied, how many were filled in, how many the server has now, and each one not copied with the reason. Only on a server set up by `!setup_server` whose hunt is still running; elsewhere it says why not. If Discord starts rate-limiting it stops and says so: run it again later. Also on the dashboard: **Copy emoji from the hub** on the team server's Server settings (admins/mods there), which starts the copy and posts the same summary in that server's `#bot-commands`. |
| `!use_solved_sheet` *(slash)* | `!set_to_archive` | — | Hunt channel | admins/mods | Use a separate "solved puzzles sheet": every solved puzzle's tab moves there 15 minutes after it is solved, metapuzzles included (an unsolve before then cancels the move). Refused on a files-mode hunt, which has no solved spreadsheet. |
| `!sheet_mode` | | `[tabs\|files\|groups]` | Hunt channel | admins/mods | Show the hunt's sheet mode, or change it. It can be changed at any time: the mode only decides where NEW sheets go, and every sheet that already exists stays where it is with the same link. A tabs hunt gets its Drive folder the first time it leaves tabs. The dashboard's **Manage** view (Sheets, **New sheets**) has the same choice. |
| `!set_login` | | `username:password` | hunt channel | admins/mods | Store the hunt login shown on hunt info. |
| `!set_team` | | `[team name]` | hunt channel | admins/mods | Set the team playing this hunt (shown on the dashboard and hunt info); no name clears it. |
| `!set_start` | | `timestamp` (UNIX seconds) | hunt channel | admins/mods | Set the hunt start time. |
| `!set_end` | | `timestamp` (UNIX seconds) or `none` | hunt channel | admins/mods | Set the hunt end time; `none` = no end date (the default). |
| `!set_hunt_role` | | `hunt-name, role-name` | bot channel | admins/mods | Gate an existing OPEN hunt behind a team role (applies to web + Discord); confirms if the role already exists. On a hunt that already has a role, moves it to another EXISTING role (never creates one) and adds you to it. Dashboard: Manage → **Team role** → **Change role**. |
| `!delete_hunt` | | — | Hunt channel | admins/mods | Permanently delete the whole hunt (confirms). Not recoverable. |

## Groups

Every group made with its own Discord category has a general chat, `#<group>-general`. A
command typed there acts on that group, even when the chat sits in another group's category
after a fold; `!sync`, `!archive_group` and `!archive_category` do nothing from such a chat
and say what to do instead. Messages are captured for the dashboard and Puzzle Chat from when
the bot started capturing that chat; earlier talk stays in Discord only.

| Command | Aliases | Arguments | Where | Who | Does |
|---|---|---|---|---|---|
| `!new_group` | `!group`, `!g` | `name` | Hunt channel | organisers/admins | Create a group (no meta puzzle). Every group-creating alias takes a list: `!mp Alpha, Beta` shows it back and asks before creating them, as `!p` does. A group with a target (`!mp`, `!cs`, `!ra`, `!r`) can end with `sheet=<group code or name>` to make the new target's sheet a tab in that group's spreadsheet instead of a spreadsheet of its own (`!mp Big Top sheet=Plum`; with a list, all of them); it still gets its own Discord category. In a `groups` hunt a group with no target gets a spreadsheet of its own, with a notes tab named after it. |
| `!r` | | `name` | Hunt channel | organisers/admins | Create a group with a meta puzzle named `name - meta`. |
| `!metapuzzle` | `!mp` | `name` | Hunt channel | organisers/admins | Create a metapuzzle. |
| `!capstone` | `!cs` | `name` | Hunt channel | organisers/admins | Create a capstone. |
| `!runaround` | `!ra` | `name` | Hunt channel | organisers/admins | Create a runaround. |
| `!rename_group` *(slash)* | `!rename_metapuzzle` | `new name` | group's general chat, or its target-puzzle channel | organisers/admins | Rename the group, its Discord category and its general chat. Does not rename the target puzzle. |
| `!delete_group` | `!delete_metapuzzle` | `[keep\|all]` | group's general chat or its meta's channel (in a folded group's chat it deletes that group, not the one whose category the chat is in) | organisers/admins | Delete a group. `keep`: deletes only its own meta (channel, chat history, sheet) and general chat; its other puzzles are kept and moved to another group they're in, else the hunt's general category. `all`: deletes its puzzles, channels and sheets too (shared feeders and other groups' metas are kept and moved). A chat another group left in this category is moved to the hunt's general category, not deleted. With neither, asks with buttons that count what each deletes (keep / delete the puzzles too / Cancel); the second is left out when it would delete nothing more. `all` confirms again; typed `keep` confirms once. |
| `!extract_target_to_category` *(slash)* | | — | meta's target-puzzle channel | organisers/admins | Give this meta its own Discord category, moving its target puzzle and the puzzles that feed **only** it into a fresh category. The group gets a general chat there, or keeps the one it has. Shared feeders and nested metas stay put. Useful when a meta promoted in place has outgrown the category it was sharing. Dashboard: **Extract to own category…** in the meta's `⋮` menu in Arrange. |
| `!consolidate_to` *(slash)* | | `destination-code [sheets]` | meta's target-puzzle channel | organisers/admins | Fold this meta back into `<destination>`'s category and delete this meta's own category (frees a category slot). Its general chat moves too if anybody has posted in it; an unused one is deleted. Confirms first if the destination would overflow. Refused if the destination is itself in this meta's own category, which a fold deletes. Inverse of `!extract_target_to_category`. If the destination group has a spreadsheet of its own, this meta's puzzles that are in files of their own become tabs in it (their links change); add `sheets` to move tabs already in another group's file too. Dashboard: **Fold into another category…** in the meta's `⋮` menu in Arrange. |
| `!move_sheet_to` | | `group code or name` | puzzle channel | organisers/admins | Move this puzzle's sheet (its tab, its extra sheets and its subpuzzles' tabs) into the group's spreadsheet. **Its link changes.** The old place keeps a "Moved" note with the new link for an hour; open tabs are sent on by Puzzle Chat. If the group has no file, its target puzzle's own file becomes the group's file (that link stays). Not for a solved puzzle or a subpuzzle. Dashboard: **Move sheet into a group's file…** in the puzzle's drawer. |
| `!own_file` | | | puzzle channel | organisers/admins | Give this puzzle a spreadsheet of its own again (undoes `!move_sheet_to`). **Its link changes**; inside an hour of the move it goes back to the file it left, so the old link works again. It then stays in its own file whatever it is tagged onto. Not for a group's target. Dashboard: **Give it its own file again…** in the puzzle's drawer. |
| `!collect_sheets` | | `[group code or name]` | hunt channel (a group's channel if no group is named) | organisers/admins | Put every puzzle tagged into the group into the group's one spreadsheet, solved ones included (green, at the end). **Each of those links changes**: the bot says how many and asks first. New puzzles made in the group are tabs there from then on; the file moves to the Solved folder when every group in it has a solved target. Dashboard: **Collect this group's sheets…** in the group's `⋮` menu. |

> **Automatic category relief:** when adding a puzzle would fill a category past its limit,
> the bot automatically gives a promoted-in-place meta its own category (rather than failing
> or splitting) — the automatic counterpart to `!extract_target_to_category`. It extracts at
> most one meta per puzzle, and only when doing so frees more than one channel. Toggle/tune
> via `AUTO_EXTRACT_ON_OVERFLOW` and `EXTRACT_MIN_VALUE` in `bot/core/category_layout.py`.

> `!new_group`, `!r`, `!mp`, `!cs`, `!ra`, `!group`/`!g` are all aliases of one command;
> the alias you type selects the type created.

## Converting a puzzle's role

All convert commands are *slash* hybrids, run in the puzzle's channel (some also in a
group's general chat, as each row says), organisers/admins only.
(They were admins/mods + Manage Channels until 2026-08-08, levelled to match the dashboard's convert routes — the two surfaces do the same thing
through the same service.)

| Command | Aliases | Does |
|---|---|---|
| `!convert_to_meta` | | Turn a feeder into a metapuzzle others can be tagged to. In a plain group's chat it changes the group instead (below). |
| `!convert_to_capstone` | | Convert a meta into a capstone. Run in the meta's channel or its group's general chat. In a plain group's chat it changes the group instead (below). |
| `!convert_to_runaround` | | Convert a meta into a runaround. Run in the meta's channel or its group's general chat. In a plain group's chat it changes the group instead (below). |
| `!convert_to_group` | | Convert a meta into a group (category without a meta puzzle), asking what happens to the meta: **keep** it in the group as an ordinary puzzle, with its channel and sheet, or **delete** it (its channel and chat history, its sheet and its record; asks you to confirm, and can't be undone). No answer changes nothing. The group's general chat stays either way. A group with no Discord category of its own can only keep it. If you delete the channel you typed this in, the reply is in the group's general chat. Run in the meta's channel or the group's general chat. |
| `!convert_to_metapuzzle` | | Convert a capstone/runaround/group back into a plain metapuzzle (feeders revert to the `feeds` edge). Run in the meta's channel or its group's general chat. In a plain group's chat it changes the group instead (below). |
| `!convert_to_puzzle` | `!convert_to_feeder` | Convert a meta back into an ordinary feeder. Its group ends, so the group's general chat is deleted: if it has one, you are asked first, and told if people have posted there. Run in the meta's channel: in the group's general chat it changes nothing and links you there. |
| `!make_target [meta\|capstone\|runaround] [group_code]` | | Make this puzzle the target of a group it's tagged to: a plain group becomes a meta (or the type given); a group with a target swaps it out, asking what happens to the old target: **keep** it in the group as an ordinary puzzle, **remove** it from the group, or **delete** it (its channel and chat history, its sheet and its record; asks you to confirm, and can't be undone). The other puzzles keep their tags on a swap; they are reset to the type's default (feeds for a meta or runaround, informs for a capstone) only when you also change the type, or when a plain group gets its first target. Give the group's code if the puzzle is in several. The new target's channel moves into the group's category if it was elsewhere; a removed old target's channel moves out (to another group it's tagged to, else the hunt's general category). Also runs in a group's chat channel: a plain group becomes a meta (or the type given), as `!convert_to_metapuzzle` does there. In the target's own channel or the group's general channel, a different type word retypes the group (`!make_target capstone`). Dashboard: **Make this the meta** in a card's `⋮` menu. |

Run in a plain group's chat channel (a group with no meta puzzle), `!convert_to_meta`,
`!convert_to_metapuzzle`, `!convert_to_capstone` and `!convert_to_runaround` promote the
group itself, and the chat stays the group's, as with the dashboard's group type change. A
new meta gets a channel of its own. When a puzzle with the group's name is already in the
group (one kept when the group was made plain), you are asked whether to make it the meta,
keeping its channel, sheet, answers and notes, or a new one is made; no answer changes
nothing. `!make_target` in that chat asks the same.

## Puzzles

| Command | Aliases | Arguments | Where | Who | Does |
|---|---|---|---|---|---|
| `!puzzle` | `!p` | `name` | hunt/group | anyone | Create a puzzle channel and sheet. If a channel with that name already exists in the category, asks Accept/Cancel and on Accept names the channel `name-1` (next free number). **Several at once:** `!p Alpha, Beta, Gamma` shows the list back with **Create 3**, **One puzzle with the whole name** (for a name that has a comma in it) and **Cancel**; quotes also keep a name together (`!p "Hello, World", Alpha` is two puzzles, `!p "Hello, World"` one, with no prompt); names that already exist are marked and skipped, and one reply says what was made and what was not. At most 20 names. |
| `!rename_puzzle` *(slash)* | `!rename_meta` | `new name` | puzzle channel | organisers/admins | Rename the puzzle, its channel and sheet tab. Same Accept/Cancel and `-1` channel name as `!puzzle` if the new channel name is taken. |
| `!link` *(slash)* | | `url` | puzzle channel, or a group's general chat | anyone | Set/update the puzzle's hunt URL. In a group's general chat it sets the group's own page, and asks before taking a page another group has. |
| `!status` *(slash)* | | `value` | puzzle channel | anyone | Set status: Unstarted, In Progress, Stuck, Needs Extraction, Needs Submission, Solved, Backsolved. Stored lowercase; the case you type does not matter. |
| `!type` *(slash)* | | `puzzle_type` | puzzle channel | anyone | Set a freeform type label (e.g. crossword); the slash form autocompletes from types already used in the hunt. |
| `!priority` *(slash)* | | `value` | puzzle channel, or a group's general chat | anyone | Set priority: low, medium, high, very high. A puzzle is always at least as high as what it feeds; `follow` undoes yours so it follows that again. In a group's general chat it sets the group's. A solved puzzle's priority cannot be set. |
| `!info` | | — | any hunt channel | anyone | Post an up-to-date copy of the channel's pinned info message. The pin itself is left alone: `!refresh_pins` rewrites pins. |
| `!list_puzzles` *(slash)* | `!list` | — | puzzle/group channel | anyone | List puzzles in the current group with status/solution. |
| `!delete_puzzle` | | — | puzzle channel | organisers/admins | Delete the puzzle, its channel and sheet (confirms). |

## Voice

Every hunt has a voice channel in its main category (made at creation; for older hunts, the
first time voice is needed). Puzzle voice channels live in a "<hunt> Voice" category (then
"<hunt> Voice 2", …) cloned from the hunt's category, so they carry the hunt's permissions.
A solved puzzle's voice channel is removed 15 minutes after the solve (an unsolve in that
time keeps it). Whenever a channel with people in it is removed, the people in it are mentioned in the
puzzle's text channel (or the hunt's, for a channel with no puzzle) 15 seconds before and are moved into the hunt's voice channel — the bot needs the **Move
Members** permission for that (`!voice` and the drawer say so if it's missing; without it
people are disconnected instead). An unsolve during that warning keeps the channel. The
dashboard shows how many people are in each voice channel, and the puzzle drawer has the same
create/join controls.

A voice category copies the hunt category's permissions at the moment it is created, so gate the
hunt to its team role before turning on voice. Automatic per-puzzle voice
channels stop when the server is within 25 channels of Discord's 500-channel limit (`!voice`
still works). Archiving or deleting a hunt removes its voice channels and voice categories;
deleting a puzzle or a group removes the deleted puzzles' voice channels at once.

| Command | Aliases | Arguments | Where | Who | Does |
|---|---|---|---|---|---|
| `!voice` | `!vc` | — | puzzle channel | anyone | Make (or link to) this puzzle's voice channel. Refused for a solved puzzle, an archived hunt, or a mini (minis share their puzzle's). Renaming the puzzle renames its voice channel. |
| `!voice_per_puzzle` | | `[on\|off]` | any hunt channel | admins/mods | Show or set whether every NEW puzzle gets a voice channel automatically. Turning it on doesn't add channels to existing puzzles; turning it off doesn't remove any. Set it at creation with `!hunt …, voice` or the dashboard's "Voice channel for every puzzle" box; otherwise the server setting "New hunts get a voice channel for every puzzle by default" decides. Also in the dashboard's **Manage** view (Advanced). |
| `!voice_cleanup` | | — | any hunt channel | admins/mods | Remove every puzzle voice channel in the hunt (occupied ones after the 15-second warning and move). Also turns `!voice_per_puzzle` off, so new puzzles stop getting one. Never removes the hunt's own voice channel. Also in the dashboard's **Manage** view (Maintenance). |

## Solving

Each entry is one answer: a `/` you type is part of it (`!solve AC/DC` records the one
answer `AC/DC`). For several answers enter each separately, e.g. `!partial AC` then
`!solve DC`; they are shown joined with `/`, or with ` / ` when one of them holds a `/`
(`FIG/APPLE / PEAR` is two answers, `FIG/APPLE/PEAR` three).

| Command | Aliases | Arguments | Where | Who | Does |
|---|---|---|---|---|---|
| `!solve` *(slash)* | `!s` | `answer` | unsolved puzzle | anyone | Mark fully solved, record the answer, move to solved section. If `!answers N` set a count this answer would fall short of, it warns first and offers *Solve with k answers* (the count drops to the answers in), *Just add the answer*, or *Cancel*. The message opens with a line picked at random. |
| `!backsolve` *(slash)* | `!bs` | `answer` | unsolved puzzle | anyone | The same as `!solve` in every way (answer forms, the count prompt, the sheet, the channel move), but the puzzle's status is recorded as Backsolved and the message uses its own lines and the server's custom emoji named `backsolved` (a standard emoji if the server has none). On the dashboard: the **Backsolved** tick in the solve window. |
| `!partial` *(slash)* | `!ps` | `partial answer` | unsolved puzzle | anyone | Record one answer of several; each `!partial` adds one more (shown joined with `/`). Solves the puzzle if it meets a count set with `!answers N`. |
| `!change_solution` *(slash)* | `!update_solution`, `!update_answer` | `answer` | puzzle channel | anyone | Only ever replaces, never adds: replaces the answer of a puzzle that has exactly one, solved or not (an unsolved puzzle keeps its answer count and solves only if that count is met). With several answers, solved or not, it refuses and writes nothing. On an unsolved puzzle with no answers yet it solves with the answer, as `!solve` does. To fix one of several, take the wrong one back with `!remove_answer` and add the right one with `!add_answer`, or edit it on the dashboard. |
| `!add_answer` *(slash)* | `!add_solution`, `!add_to_solution` | `answer` | puzzle channel | anyone | Add another answer. On a solved puzzle the count grows with it; on an unsolved one it adds the answer and solves when the expected count is reached (a fresh puzzle expects one). |
| `!answers` *(slash)* | `!expected_answers` | `N` or `N?` | puzzle channel | anyone | Say how many answers the puzzle has (1–50; `N?` records a guess). Meeting the count solves it; raising it above the answers on a solved puzzle reopens it, answers kept. A mini takes several answers like any puzzle. |
| `!feeders` *(slash)* | | `N`, `N?` or `clear` | metapuzzle's channel | anyone | Say how many answers feed this metapuzzle (1–50; `N?` records a guess; `clear` forgets it). With no argument, reports the answers placed, how many more are on the way and how many are still needed. `!feeds` / `!feeds_only` warn when a confirmed count is overfilled. Refused outside a metapuzzle's own channel. **In a mini's thread** (when its puzzle holds given answers) it is that mini's count of given answers instead (1–200): `!feeders` reports how many are placed on it and what it expects, `!feeders 2` or `!feeders 2?` sets the count, `!feeders clear` forgets it. Example: `!feeders 2`. Dashboard: a mini's **Expect** cell in **Sort onto minis**. |
| `!remove_answer` *(slash)* | | `answer` or `position` | puzzle channel | anyone | The partial unsolve: take back one answer. The count stays, so a solved puzzle reopens (sheet restored, channel moved back); when it would, you're asked to confirm first (**Take back and reopen** / Cancel). Removing the last answer is allowed; `!unsolve` clears them all and resets the count. Every metapuzzle the puzzle feeds is told, solved or not. |
| `!add_given` *(slash)* | | `answers` | puzzle channel | anyone | Add given answers: a list the puzzle hands out (to be sorted onto its minis with `!feeds MINI ANSWER`). They are never the puzzle's own answers, so they do not solve it. One per line or separated by commas, up to 200 in one go. Asks first (**Add all** / **Add without duplicates** / **Cancel**) if any are already on the list or repeated. Refused in a mini's thread. Example: `!add_given ARIEL, BAKER, CAROL`. |
| `!edit_given` *(slash)* | | `answer = new answer` (or `position = new answer`) | puzzle channel | anyone | Change one given answer. Asks first (**Change** / **Cancel**) if the new text is already on the list. Example: `!edit_given ARIEL = ARIEL B` or `!edit_given 3 = ARIEL B`. |
| `!remove_given` *(slash)* | | `answer` or `position` | puzzle channel | anyone | Remove one given answer. Example: `!remove_given ARIEL` or `!remove_given 2`. |
| `!given` *(slash)* | `!givens` | — | puzzle channel | anyone | List the puzzle's given answers, numbered in order, each followed by the minis it is placed on (`→ Oxtail, Split Pea`) or `(feeds nothing)`. Example: `!given`. |
| `!mark_as_complete` *(slash)* | `!mark_as_solved`, `!complete` | — | unsolved puzzle | anyone | Solve with a ✅ when there's no text answer. |
| `!unsolve` *(slash)* | `!u` | — | solved puzzle | anyone | Undo a solve; clear solution and partials, move back to unsolved. |

## Grouping (edges: feeds / informs / none)

Run in the member puzzle's channel; `meta_code` is the **target** group's code. The
`*_only` variants clear the puzzle's other tags of the same edge type first;
`feeds_only` also moves the channel into the target's category.

For `!feeds`, `!feeds_only` and `!remove_from`, a group name works in place of the code,
unquoted even when an answer follows: `!feeds Ocarina Temple GREY WHALE` places GREY WHALE
on "Ocarina Temple". The bot tries the leading words as the group (an exact code or name
first, then part of a name). Quotes are only needed when the bot asks, because the words
could mean more than one group (`!remove_from Act 2` with groups "Act" and "Act 2"): then
write `!remove_from "Act 2"`. The slash forms take their group and answer fields as given.

| Command | Aliases | Arguments | Edge | Does |
|---|---|---|---|---|
| `!feeds` *(slash)* | `!add_to_meta` | `meta_code [answer]` | feeds | Tag as a feeder (don't move); all the puzzle's answers are placed on the group. With an answer (its text or number), place only that answer there, adding the tag if missing. **Given answers:** in a puzzle that holds given answers and has minis, `!feeds MINI ANSWER` places one given answer on a mini (name the mini by its name or its number from `!list_minis`; the answer by its exact text); it adds no tag, announces nothing and warns if a confirmed expected count is overfilled. Example: `!feeds Oxtail ARIEL` or `!feeds 2 ARIEL`. An answer that is on the given list twice is refused by name (here and in `!feeds_only` and `!remove_from`), since Discord names a given answer by its text: place it from the dashboard, or remove the extra with `!remove_given` and its number. Dashboard: in **Sort onto minis** (the puzzle's Given answers section), tapping an unplaced answer and then a mini places it; **Also on…** in the answer's row menu adds a further mini. Tapping an answer that is already placed and then another mini *moves* it, which is `!feeds_only`'s equivalent. |
| `!feeds_only` *(slash)* | `!move_to_meta` | `meta_code [answer]` | feeds | Assign as feeder, clear other feeders, move channel; all answers end up on this group only. With an answer, only that answer moves to the group: the channel stays and no tags are removed. **Given answers:** `!feeds_only MINI ANSWER` places the given answer on that mini and takes it off every other. Example: `!feeds_only 1 ARIEL`. Dashboard: tapping an answer then a mini in **Sort onto minis** moves it the same way. |
| `!informs` *(slash)* | | `meta_code` | informs | Tag as informing the group (capstone). |
| `!informs_only` *(slash)* | | `meta_code` | informs | Assign as informer, clear other informer tags. |
| `!groups_with` *(slash)* | | `meta_code` | none | Add to a group without contributing to its meta. |
| `!groups_only_with` *(slash)* | | `meta_code` | none | Assign with a `none` edge, clear other `none` tags. |
| `!remove_from` *(slash)* | `!remove_from_meta` | `meta_code [answer]` | — | Remove the puzzle from a group (its answers' placements there go too). Its channel leaves that group's category: to another group it is in, else back to the hunt's general area. With an answer, only that answer leaves the group; the puzzle leaves it too once none of its answers is there. **Given answers:** `!remove_from MINI ANSWER` takes a given answer off that mini. Example: `!remove_from Oxtail ARIEL`. Dashboard: **Take off Mini** in the answer's **⋯** menu in **Sort onto minis**. |
| `!feeds_nothing` *(slash)* | `!no_meta` | `[answer]` | — | Mark the puzzle, or one answer, as feeding no meta: it stops counting as unassigned and is not deleted. The whole-puzzle form drops its feeds tags, moves the channel to the hunt's general area and covers later answers. Refused on a target puzzle. **A given answer** works too: `!feeds_nothing ANSWER` marks it as feeding nothing (any placements on minis are taken off); if the text is both one of the puzzle's own answers and a given answer, the bot asks which (**Own answer** / **Given answer** / **Cancel**). Example: `!feeds_nothing CAROL`. Dashboard: the **Feeds nothing** row in **Sort onto minis**. |
| `!feeds_something` *(slash)* | | `[answer]` | — | Undo `!feeds_nothing`: unassigned again, placing nothing (assign with `!feeds`). Works on a given answer too (the same question when the text is both kinds): it can then be placed again, and nothing is put back. Example: `!feeds_something CAROL`. Dashboard: **Back to unplaced** in **Sort onto minis**. |
| `!sync` | `!sync_meta`, `!sync_feeders` | — | — | Tag every puzzle in this category to the group (organisers/admins; run in the group's main channel). Does nothing from a general chat that sits outside its own group's category (a folded group's). Bang-only, by design. |

A mini can't be tagged into a group: `!feeds`, `!feeds_only`, `!informs`, `!informs_only`, `!groups_with` and `!groups_only_with` refuse it with "A mini can't be tagged into a group." (`!sync` skips minis and says how many; that skip is a guard a mini in a thread never reaches, since `!sync` walks a category's channels and threads are not in that list.)

## Puzzles with minis

A puzzle with minis holds small puzzles, each in its own thread + sheet. A puzzle becomes one
when it gets its first mini: `!add_mini` works in any puzzle's channel. Run mini commands in
that puzzle's channel; numbers come from `!list_minis`.

| Command | Arguments | Does |
|---|---|---|
| `!add_mini` | `name` | Add a mini to this puzzle (a thread + its own sheet). Refused in a mini (a mini can't have minis of its own), and for a name another mini of the same puzzle already has. `!add_mini One, Two, Three` adds several: the list is shown back and confirmed first, as for `!p`. |
| `!list_minis` | — | List minis with numbers and solve state. |
| `!solve_mini` | `number answer` | Record a mini's answer, as `!solve` does (a mini expecting several answers asks about a short count). |
| `!unsolve_mini` | `number` | Clear a mini's answer. |
| `!delete_mini` | `number` (optional) | Permanently delete one mini (thread + sheet tab), asking to confirm. Organisers/admins. Give the number in the puzzle's channel, or run it with no number inside the mini's own thread. |
| `!delete_minis` | — | Delete every mini of this puzzle (threads + sheet tabs), asking to confirm (organisers/admins). The puzzle stays a group's meta/capstone/runaround, with its table, if it is one. |

In a mini's thread, `!answers N` and `!partial` (`!ps`) work as for any puzzle, and `!p name`
asks "Did you mean a new mini of **Parent**, or a puzzle in **Group**?" with **New mini**,
**Puzzle in the group** and **Cancel**.

## Sheets

Run in a puzzle channel for that puzzle's sheets, or anywhere else in the hunt for the
hunt's own — somewhere to work on something found in the hunt's alt text before you know
which puzzle it belongs to.

| Command | Aliases | Arguments | Does |
|---|---|---|---|
| `!add_sheet` | | `sheet-name` | Add an extra working sheet. In a puzzle channel it belongs to that puzzle (which must be unsolved); anywhere else in the hunt it belongs to the hunt. |
| `!add_template` | | `[template name]` | Add a ready-made sheet for a type of puzzle (a crossword, an acrostic, …) to this puzzle, as "Acrostic (Puzzle)" right after its own tab. Part of a name is enough; with no name, or one that fits none or several, it offers the templates as buttons. Unsolved puzzles only. Dashboard: **Add a template** in the puzzle's drawer. The list is the visible tabs of the workbook named by `template_spreadsheet` in `config.json`, re-read every five minutes. |
| `!register_sheet` | | `[tab name]` | Make a tab someone added by hand one of this puzzle's sheets, renamed "name (Puzzle)"; anywhere else in the hunt, one of the hunt's working sheets. For the spreadsheets several puzzles share: a tab added to a puzzle's own spreadsheet is listed by itself within a few minutes. With no name, or one that fits no tab or several, it offers the tabs as buttons. A tab in a different spreadsheet from its puzzle is moved beside it, so **its link changes**; refused while someone is typing in it. Works on solved puzzles. Dashboard: **Manage → Maintenance → Unregistered tabs** (organisers). |
| `!list_sheets` | `!list_additional_sheets` | — | List the puzzle's sheets, or the hunt's own, with links and numbers. A puzzle with given answers lists its **Matching** tab here too. |
| `!remove_sheet` | `!delete_sheet` | `number` | Remove a sheet by its number, from this puzzle or from the hunt. **Organisers/admins only** — it deletes the Google tab, including one somebody added by hand; `!unlink_sheet` keeps it. It refuses a puzzle's **matching tab** (the sheet a puzzle with given answers keeps for sorting them): ":x: The matching tab belongs to this puzzle's given answers and can't be removed." That tab goes only with its puzzle. |
| `!unlink_sheet` | — | `number` | Take a sheet off the list by its number, for this puzzle or the hunt, and keep its Google tab. `!register_sheet` can list it again, for this puzzle or another. **Organisers/admins only**. It refuses the matching tab, as `!remove_sheet` does. |

## Canvas

A canvas is one of the hunt's own images with boxes drawn round the puzzles on
it. **Drawing is web-only** — a deliberate parity exception, in the same class as
the archiving family: marking up a picture needs a picture in front of you.

| Command | Aliases | Arguments | Does |
|---|---|---|---|
| `!canvas` | `!canvases` | `[on\|off]` | Link to the hunt's Canvas view, and name the canvases it has. `on` / `off` (**organisers only**) show or hide the dashboard's Canvas view for this hunt; it starts off, and off keeps the canvases. Dashboard: Manage → **Canvas view**. |

## Notes, clues & metadata

Run in a puzzle channel — except `!clue`, which also works elsewhere (see its row).

| Command | Aliases | Arguments | Does |
|---|---|---|---|
| `!note` *(slash)* | `!notes` | `[text]` | Show notes, or add one if text is given. |
| `!erase_note` *(slash)* | `!delete_note` | `note_index` | Remove a note by number (from `!notes`). |
| `!clue` *(slash)* | | `text` *(optional if an image is attached)* | Log a freeform clue to the evidence sheet. Attach an image to log a picture. Outside a puzzle channel the clue is logged with no source puzzle. |
| `!clues` *(slash)* | | `item ... "multi word" ...` | Log several clues at once (quote those with spaces). |

## Channel ordering

*Slash* hybrids, organisers/admins, run in the channel to move.

| Command | Does |
|---|---|
| `!move_to_top` | Move to the top of the category's unsolved section. |
| `!move_to_bottom` | Move to the bottom of the unsolved section. |
| `!move_to_solved` | Move into the solved section (a mini's thread is archived). |
| `!tidy_category` | Re-sort the whole category: the general chat, then an unsolved meta target, other non-puzzle channels, unsolved puzzles, divider, then solved puzzles (a solved meta target first). Adds the divider first if a group's or hunt's category is missing one (groups made before 27 Nov 2026 have none). Run in any channel of the category; no-op for split categories. |

## Archiving

Admins/mods. **Channel archiving is bang-only** — copying a Discord channel's history into a
thread and deleting the channel has **no web-dashboard equivalent, by design** — with one
exception: a team hunt's **Archive hunt** button on the dashboard runs `!archive_hunt_to_hub`
(see below). Don't confuse it
with two unrelated features that also say "archive": the **solved puzzles sheet** (see
`!use_solved_sheet` — a second spreadsheet solved puzzles move to) and the **hunt archived flag**
(the dashboard "Archive hunt" action that makes a hunt read-only). Neither of those touches Discord
channels.

Channel archiving auto-creates the destination webhook, does not copy reactions, and
times out stuck attachment downloads (so a busy channel can't hang the run). `!archive_hunt`
holds locks on every puzzle in the hunt for the whole run, so solving is blocked hunt-wide
until it finishes.

| Command | Where | Does |
|---|---|---|
| `!archive_hunt` | any hunt channel | Archive the **whole hunt**: condense every channel into threads here, delete all categories/channels (voice included), rename this channel to `{YYYY-MM} {hunt name} - {team}`, mark the hunt archived. Confirms first, then runs unattended. Sheets kept. On a team server made by `!setup_server` it does `!archive_hunt_to_hub` instead. |
| `!archive_hunt_to_hub [hub server id]` | any hunt channel | Archive the **whole hunt onto another server** (the hub): condense every channel, this one included, into threads on a new hub channel `{YYYY-MM} {hunt name} - {team}`, delete all categories/channels, move the hunt to the hub on the dashboard, and remove the bot from this server if no other hunt is on it. You must be an admin on the hub as well. Refuses before confirming if the bot isn't in the hub or you aren't a hub admin. If any channel fails, the bot stays in the server; re-run from the hunt's general channel. Sheets kept. On a team server made by `!setup_server` leave the id out — the hub is found from the hunt's hub role; an id that disagrees with it is refused. The dashboard's **Archive hunt** button on such a hunt does the same (type the hunt's name to confirm); progress goes to the hub's admin channel. |
| `!archive_multi_team <hunt name>` | hub bot channel | Condense a multi-team hunt's no-spoiler and finishers channels into threads (`No spoilers`, `Finishers`) on one `{YYYY-MM} {hunt name} - all teams` channel and delete them. Happens by itself when the last team archives; use this to do it sooner (refused while any team is still playing) or to retry after a failure; it is also the way to archive when the last team's hunt was deleted, as the dashboard group disappears once no team hunts remain. Admins/mods. Dashboard: **Archive now** on the Team servers page. |
| `!archive_group` | group channel | Copy the group's channels into threads, then delete the category. Does nothing from a general chat that sits outside its own group's category. |
| `!archive_category` | category channel | Archive every channel in the category into threads. Usually via `!archive_group`. Does nothing from a general chat that sits outside its own group's category. |
| `!archive_channel` | channel | Archive one channel's messages into a thread, then delete it (auto-creates the destination webhook if missing). |
| `!archive_solved_manually` | hunt channel | Tidy the hunt's `solved` category: keep busy channels (prefixed `solved-`), any group's general chat and any unsolved puzzle's channel, delete quiet ones. |

## Maintenance & troubleshooting

| Command | Aliases | Arguments | Where | Who | Does |
|---|---|---|---|---|---|
| `!rebuild` *(slash)* | | — | group or hunt | organisers/admins | Rebuild meta roll-up sheets (targeted in a group, else hunt-wide, where it also rebuilds the table of every puzzle with minis that is not a group's target); puzzle names in the tables link to each puzzle's sheet. |
| `!rebuild_matching` *(slash)* | `!rebuild_unassigned` | — | hunt channel, or a puzzle's channel | organisers/admins | Reconcile the Meta Matching sheet tab. **In the channel of a puzzle that holds given answers** (or already has its matching tab) it reconciles that puzzle's own matching tab instead: both tables, and rows 1-2 (the totals, the filter warning and the tip) rewritten; it replies ":white_check_mark: Matching tab for *Puzzle* reconciled.", or ":warning: Matching tab for *Puzzle* only partly reconciled." followed by one line per problem, each a sentence saying which table and what to do (a table renamed or deleted: rename it back to the name given, or delete the tab and it will be made again, notes typed on it lost; one carrying another tab's number is renamed back by the bot). The same run rebuilds each mini's own table of the given answers placed on it. In a mini's thread, or in a puzzle with no given answers, it does the hunt's Meta Matching tab as below. A table renamed by a solver is renamed back. If a table was deleted, it renames the tab `Meta Matching (old)` (or `(old 2)`…), builds a fresh one, carries the Notes across and says so; delete the old tab yourself once checked. Safe to re-run after a failure. `!reconcile apply` does the same. For a puzzle's own matching tab an organiser can do the same from the dashboard: **Rebuild tab** in the puzzle's Matching window (**Sort onto minis** in its Given answers section). |
| `!refresh_pins` | | — | Hunt channel | organisers/admins | Re-post every pinned info message in the hunt with the current layout: the hunt channel's, every group chat's, every meta/capstone/runaround's and every puzzle's, solved ones included (not a mini's thread). Runs one channel at a time in the background and posts a summary naming any that couldn't be refreshed. Refused on an archived hunt or while a run is already going. |
| `!backfill_glyphs` *(slash)* | | — | any hunt channel | organisers/admins | Prefix every target channel with its emoji glyph (🧩 meta, 🧩🧩 metameta, 👑 capstone, 🏃 runaround). Idempotent one-off; newly created or converted targets get their glyph automatically. |
| `!absorb_category` | | — | a puzzle channel of the category to absorb | organisers/admins | Move every puzzle channel in this hand-made category into the hunt's general layout (auto-overflow), then delete the emptied category. Cleanup for categories split by hand before the overflow engine existed. |
| `!reconcile` *(slash)* | | `[apply [orphans]] [discord\|sheets]` | hunt channel | organisers/admins | Heal Discord + Sheets to match the DB; `apply` fixes, `apply orphans` deletes orphans (confirms), but keeps and counts a channel or tab that belongs to something by the time its turn comes. A tab made while it runs is not listed as an orphan until the next run. Add `discord` or `sheets`, in any position, to do only that half (the slash form's `part` option): `discord` checks channels and categories and makes no Google Sheets or Drive call; `sheets` checks tabs and files and does the `apply` refreshes below, and changes nothing in Discord. `apply orphans` then deletes only that half's orphans, and the reply is headed "Reconcile (Discord only)" or "Reconcile (Sheets only)". Giving both words is refused. The Discord half also mends each group's general chat (`<group>-general`), on a hunt that is not archived: `group_chat_create` (a group with its own category has no chat, or it was deleted by hand; `apply` makes it, with its welcome, at the top of the category), `group_chat_rename` (the chat is not named after its group), `group_chat_move` (it sits outside its group's categories; `apply` moves it back) and `group_chat_unclear` (a plain group that has never had a chat recorded, whose category holds channels that belong to nothing: they are named, no chat is made and none of them is an orphan; remove or move all but the chat and run it again). A chat made before chats were recorded is adopted first. A folded group or a meta made in place is given no chat. A refused move, rename or create is listed under failures and the rest of the run carries on. `apply` also refreshes meta and puzzle-with-minis roll-ups, the Meta Matching tab (as `!rebuild_matching`) and the "Feeds:" links in puzzle sheet headers — run it once on a hunt started before those links existed. In a files hunt it lists the hunt's Drive folder and Solved subfolder once each and reports `file_create` (a puzzle with no file — `apply` makes one, in Solved if the puzzle is solved, and recreates its minis' tabs in it), `file_move` (file in the wrong folder for its solved state) and `file_rename` (file name ≠ puzzle name), plus missing mini tabs; files in those folders that match no puzzle are listed as **stray files** and never deleted, not even by `apply orphans`. Loose hunt sheets (`!add_sheet` outside a puzzle) are never orphan tabs. |
| `!media_stats` *(slash)* | | — | hunt channel | organisers/admins | Report images nothing references any more (detached, replaced, or left by a deleted canvas) and the disk they hold. Nothing is deleted. |
| `!media_sweep` *(slash)* | | — | hunt channel | organisers/admins | Delete those orphaned images and their files (confirms first). Only images older than 24 hours and referenced by nothing are touched. |
| `!start_reminders` *(slash)* | | — | hunt channel | organisers/admins | Start the periodic reminder/tips loop. |
| `!stop_reminders` *(slash)* | | — | any | organisers/admins | Stop the reminder loop. |
| `!list_tags` *(slash)* | | — | puzzle channel | organisers/admins | List a puzzle's tag IDs and all available group tags. |
| `!show_settings` *(slash)* | | — | any | admins/mods | Dump this channel's object settings as JSON. Guild-level values are also editable on the web: **Server settings**. |
| `!show_auth_roles` *(slash)* | | — | any | admins/mods | Report which roles grant the admin and organiser tiers, and whether each is pinned by role id or still matched by name. Web: **Server settings**. |
| `!set_admin_roles` | | `[@Role ...]` | any | admins/mods | Pin the admin tier to specific roles, by id. No roles clears the list and reverts to name matching. Refuses if you hold none of the roles given (it would lock you out of this command). Web: **Server settings**. |
| `!set_organiser_roles` | | `[@Role ...]` | any | admins/mods | Pin the organiser tier to specific roles, by id. No roles clears the list and reverts to name matching. Web: **Server settings**. |
| `!show_puzzle_settings` *(slash)* | | — | puzzle channel | admins/mods | Dump the puzzle's fields/values. |
| `!update_settings` | `!update_setting`, `!update_puzzle_setting(s)` | `key value` | any | admins/mods | Set one setting field (quote values with spaces). Refuses the authorisation and guild-identity keys (`admin_role_ids`, `organiser_role_ids`, `guild_id`, `guild_name`) — use `!set_admin_roles` / `!set_organiser_roles`, which validate the roles and guard against locking you out. `header_style full|compact` sets the header new puzzles get (existing puzzles keep theirs); a puzzle's own `header_layout` can't be changed. In a hunt's channel, `shared_unassigned_sheet on\|off` chooses where a `groups` hunt keeps puzzles with no group: tabs in the Reference spreadsheet (on, the default) or a spreadsheet each; sheets that already exist stay where they are. |
| `!debug_puzzle_channel` | | — | puzzle channel | admins/mods | Dump the puzzle's full record as JSON. |

## Utility (bot)

Defined in `bot/cogs/utility.py`. Open to everyone.

| Command | Aliases | Does |
|---|---|---|
| `!uptime` | | Show how long the bot has been running. |
| `!starttime` | | Show when the bot last started. |
| `!info_bot` | | Show bot stats, prefix and software versions. |
| `!invite` | `!socials`, `!links`, `!support` | Show the invite and social/support links. |
| `!ipn` | | Sound the alarm: the Important Puzzle Number (26) has been spotted. Saying 26 in a puzzle's channel (a number on its own, not 2026 or 26th) does it too, once per channel. |

---

## Keeping this current

When you add, remove, rename, or change the arguments/permissions of a command:

1. Update the command's **docstring** in `bot/cogs/*.py` — keep the
   *summary → `Usage:` → `Example:` → aliases/permissions* shape so `!help` stays useful.
2. Update the matching row in **this file**.
3. If the command has a `description=` (hybrid/slash) keep it consistent with the summary
   (≤100 chars for the slash UI).
