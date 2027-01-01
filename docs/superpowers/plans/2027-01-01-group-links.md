# Group Links (server part) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A group can store its own page link, and the server gives extension 1.9 everything it needs to set that link, show the group's chat and open the Reference tab.

**Architecture:** `tag_group.url` is written only by its own setter. A new module, `bot/core/group_link.py`, holds every rule about a group's link (set, move, unlink, share between teams); the web routes only check access and turn its outcome into JSON. `hunts.reference_sheet_page_id` records the Reference tab, found once per hunt by its title.

**Tech Stack:** Python, Quart, MariaDB (CI runs MySQL 8.0), pytest, vitest (one compatibility test in `extension/`).

**Spec:** `docs/superpowers/specs/2026-12-31-extension-1-9-design.md`: "Group pages", "Reference icon", "What the extension asks the server for". This plan is step 2 of its order of work; the extension itself is step 3 and has its own plan.

## Global Constraints

- A page that is exactly a group's link shows the group's chat, **even when it is also a puzzle's link**. Linking a group never clears a puzzle's link, nor the other way round.
- Two groups in one hunt may not share a page: that is a move, confirmed as for puzzles.
- Any member of the hunt can set a group's link. A group with no puzzles can have one.
- Between teams: copied to the group of the same name when theirs has none. Never replaces one; clearing is not shared.
- With no group link stored, every reply matches pages as it does today.
- **1.8.0 must not break.** Replies only gain keys and rows. No existing key changes its meaning.
- "Exactly" means equal by `page_url_key` (`bot/utils/urls.py`), never by string.
- Migrations 096 and 097: additive, no MariaDB-only syntax, with a pre-flight and post-check in the header as 095 has. The next free number after this is 098.
- Work in a worktree based on local `staging`; copy the gitignored `config.json` and `google_secrets.json` into it first. Do not push: a push deploys.
- Tests: `timeout 180 pipenv run python -m pytest <files> -q > <log> 2>&1`. Before the last commit also `pipenv run ruff check` and `pipenv run basedpyright bot/` (0 errors).
- A changed existing test says in its commit what the rule was and is now, and asserts no less than before.

## Review Focus

1. **Two people link two groups to the same page at the same moment,** or from an out-of-date list. The second is refused and told which group has it; the page never belongs to both. (Task 2)
2. **The Reference tab's id is 0,** as a spreadsheet's first tab often is. It still gets a link. (Task 5)
3. **Another team makes its group after the link was shared.** The new group gets the link when it is made. (Task 3)
4. **A group's link is on a site no puzzle's link is on.** That site counts as one of the hunt's, so the page is recognised. A shared host such as docs.google.com still does not. (Task 4)
5. **A group's stored chat is missing and its target has no channel either.** The reply is a normal one with `channel_id: null`, not an error. (Task 4)

---

### Task 1: Store a group's link

**Files:**
- Create: `migrations/096_tag_group_url.sql`
- Modify: `bot/store/tag_group_data.py`, `bot/store/mysqldb.py` (`MySQLTagGroupJsonDb`), `bot/cogs/puzzles.py` (`_UNSTORED_SETTING_KEYS[TagGroupData]`)
- Test: `tests/test_group_link_store_live_db.py` (add it to the live-DB list in `AGENTS.md`)

**Interfaces:**
- Produces: `TagGroupData.url: str = ""` (NULL reads as `""`); `TagGroupJsonDb.set_url(group_id: int, url: str) -> None` (`""` stores NULL); `TagGroupJsonDb.find_by_name(hunt_id: int, name: str) -> TagGroupData | None` (the column's collation folds case and accents; hidden `Minimeta` groups never match)

- [ ] **Step 1: Write failing tests,** in the style of `test_group_chat_store_live_db.py`:
  - `test_set_url_round_trips`: set `https://a.ex/one` on A and `https://a.ex/two` on B; each reads back its own. `set_url(A, "")` makes A `""` and leaves B.
  - `test_a_stale_commit_does_not_clear_the_url`: load A, set its url, commit the stale object; the url is still there.
  - `test_find_by_name_folds_case_and_skips_hidden`: groups "Plum" and "Olive" and a `Minimeta` group "Cherry"; `find_by_name(hunt, "PLUM").id == plum`, and "Cherry" gives None.
- [ ] **Step 2: Run; expect FAIL** (unknown column `url`).
- [ ] **Step 3: Implement.** Column `url VARCHAR(512) NULL DEFAULT NULL`, the same size as `puzzles.url`. Put `url` in `SPECIAL_ATTR`. Its `!update_settings` message: "This is the group's page on the hunt site: set it from that page with the Puzzle Chat extension."
- [ ] **Step 4: Migrate `puzzlebot_test`** (`pipenv run python migrate.py migrate`), run these and `tests/test_update_settings_voice.py`; expect PASS.
- [ ] **Step 5: Commit** "Groups: store a link of their own".

---

### Task 2: Set, move and unlink

**Files:**
- Create: `bot/core/group_link.py`
- Modify: `bot/web/actions.py` (new route beside `set_puzzle_link`)
- Test: `tests/test_group_link.py`, `tests/test_group_link_route.py`, `tests/test_web_route_gating.py` (add `("POST", "/groups/<int:group_id>/link")` to the ungated list)

**Interfaces:**
- Consumes: Task 1.
- Produces, in `group_link.py`:
  - `MAX_URL = 512`
  - `@dataclass(frozen=True) class Outcome: error: str | None = None; current_url: str = ""; group_ids: tuple[int, ...] = (); changed: bool = False`. `group_ids` holds the groups that were cleared, or on `move_changed` / `page_taken` the ones refused over.
  - `set_link(group_id: int, url: str, *, expected: str | None = None, clear_ids: Sequence[int] = ()) -> Outcome`
  - `unlink(group_id: int, expected: str) -> Outcome`
  - `holders(hunt_id: int, url: str, *, but: int) -> list[TagGroupData]`: the hunt's other groups whose link is that page

Both writers are plain `def`, not `async`: nothing is awaited between reading and writing, so no other request can run in between and no lock is taken. Say so in the module docstring.

- [ ] **Step 1: Write failing tests for the module** (patch `bot.core.group_link.TagGroupJsonDb` with an in-memory fake holding Plum 1, Olive 2, Cherry 3 in hunt 1 and Fig 4 in hunt 2). `PAGE = "https://a.ex/round/plum"`:

| Test | Given | Call | Expect |
|---|---|---|---|
| `sets_a_blank_link` | all blank | `set_link(1, PAGE, expected="")` | changed; Plum has PAGE, others untouched |
| `refuses_a_link_changed_since` | Plum has `…/old` | `set_link(1, PAGE, expected="")` | `url_changed`, `current_url` is the old one, nothing written |
| `same_link_again_is_ok` | Plum has PAGE | `set_link(1, PAGE, expected="")` | no error, `changed` False |
| `refuses_a_page_another_group_has` | Olive has `PAGE + "/"` | `set_link(1, PAGE)` | `page_taken`, `group_ids == (2,)`, nothing written |
| `move_clears_the_others` | Olive and Cherry have PAGE | `set_link(1, PAGE, clear_ids=[2, 3])` | Plum has PAGE, Olive and Cherry blank, `group_ids == (2, 3)` |
| `move_naming_only_one_holder_is_refused` | Olive and Cherry have PAGE | `clear_ids=[2]` | `page_taken`, `(3,)`, nothing written |
| `move_off_a_group_that_changed` | Olive blank | `clear_ids=[2]` | `move_changed`, `(2,)`, nothing written |
| `move_off_another_hunts_group` | Fig has PAGE | `clear_ids=[4]` | `move_changed`, `(4,)`, Fig keeps it |
| `another_hunt_may_hold_the_page` | Fig has PAGE | `set_link(1, PAGE)` | changed, both hold it |
| `bad_address` | | `""`, `"javascript:x"`, `"https://a.ex/" + "x" * 512` | `bad_url` each |
| `unlink_clears_it` | Plum has PAGE | `unlink(1, PAGE + "/")` | changed, blank |
| `unlink_of_a_changed_link` | Plum has `…/old` | `unlink(1, PAGE)` | `url_changed`, kept |
| `missing_group` | | `set_link(99, PAGE)` | `round_not_found` |

- [ ] **Step 2: Run; expect FAIL** (no module).
- [ ] **Step 3: Implement the module.** Check in this order: group exists, address, `expected`, each of `clear_ids`, other holders; then write, clearing the others first.
- [ ] **Step 4: Write failing route tests** for `POST /api/groups/<id>/link`, with the patch set of `_post_link` in `test_share_url_with_teams.py`. The body is the puzzle route's (`url`, `expected_url`, `unlink`, `confirm_move`), with `clear_group_ids` in place of `clear_puzzle_ids`:
  - success is `{"ok": true}`, one `_audit("group_link", hunt_uid="U1", detail="group 1")` and one `_notify_board("U1", "123")`.
  - a move also audits `group_link_cleared`, `detail="group 2: moved to group 1"`, once for each group cleared.
  - unlinking audits `group_link_cleared`, `detail="group 1: unlinked"`.
  - `changed` False with nothing cleared: `{"ok": true}`, no audit, no notice.
  - `clear_group_ids` without `confirm_move: true` is 409 `move_not_confirmed`; `[]`, `[true]` or `["2"]` is 400 `bad_request`; `unlink` without `expected_url` is 400 `bad_request`.
  - `url_changed` is 409 with `current_url`; `move_changed` is 409 with `group_id` (the id sent, nothing else about that group); `page_taken` is 409 with `group_ids`; `bad_url` is 400; `round_not_found` is 404.
  - a hidden `Minimeta` group's id is 404 (`get_hunt_for_tag_group` finds its hunt; `TagGroupJsonDb.get_by_attr` does not find it).
- [ ] **Step 5: Implement the route** on `_route_ctx(_visible_hunt_for_tag_group(group_id))`, so an archived hunt is refused as for puzzles. Run all; expect PASS.
- [ ] **Step 6: Commit** "Group links: set, move and unlink".

The extension needs the board notice: it reloads its page table when a board changes.

---

### Task 3: Share a group's link between teams

**Files:**
- Modify: `bot/core/group_link.py`, `bot/web/actions.py` (the Task 2 route), `bot/core/puzzle_service.py` (`create_tag_group`; the in-place promotion that handles both a hidden group and a new `TagGroupData`)
- Test: `tests/test_group_link_teams.py`

**Interfaces:**
- Consumes: Task 2's `holders`.
- Produces: `share(group_id: int) -> list[tuple[HuntData, TagGroupData]]` (the copies made); `fill_from_teams(hunt: HuntData, group: TagGroupData) -> bool`. Neither raises: a failure is logged. Both use `MultiTeamDb.for_hunt` / `.members`, as `share_url_with_teams` and `_shared_url_for` do.

- [ ] **Step 1: Write failing tests,** with hunts 1 (source), 2, 3 in one multi-team row and 4 outside it, each with a group "Plum":
  - `test_share_fills_only_blank_links`: hunt 2 blank, hunt 3 has another link; only hunt 2's is written, and the result is `[(hunt2, plum2)]`.
  - `test_share_skips_archived_teams_and_hunts_outside_the_row`.
  - `test_share_skips_a_team_whose_other_group_has_the_page`: hunt 2's "Olive" holds it; hunt 2's "Plum" stays blank.
  - `test_share_one_team_failing_does_not_stop_the_next`: the lookup for hunt 2 raises; hunt 3 is still filled.
  - `test_a_new_group_takes_the_link_another_team_has`: `fill_from_teams` takes it from the lowest hunt id that has one, skips archived teams, and never replaces a link the group already has.
  - `test_create_tag_group_fills_the_link` and `test_in_place_promotion_fills_the_link`, the second for both a hidden group and a new one.
  - Route: after a set, each copy is audited `group_link_shared`, `hunt_uid` the other team's, `detail="group 21: from group 1"`, and that team's board is told (`_notify_board_for_hunt_id`). Unlinking shares nothing.
- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Implement.** Database work only, so the route does it before replying; no background task. Call `fill_from_teams` right after the group's first commit, outside anything that would undo the create if it failed.
- [ ] **Step 4: Run with `tests/test_share_url_with_teams.py`; expect PASS.**
- [ ] **Step 5: Commit** "Group links: shared between teams".

---

### Task 4: Groups in page-keys, page-match and a group's chat

**Files:**
- Modify: `bot/web/data.py`, `bot/web/api.py` (`page_keys_route`, `page_match_route`, new `group_chat_route`), `bot/core/page_match.py`
- Test: `tests/test_page_keys_route.py`, `tests/test_page_match.py`, `tests/test_page_match_route.py`, `tests/test_page_key_rows_live_db.py`, `tests/test_group_chat_route.py`, `extension/test/pageKeys.test.js`

**Interfaces:**
- Consumes: `TagGroupData.url`.
- Produces:
  - `data.get_link_groups(hunt_ids: list[int]) -> list[dict]`: `{id, hunt_id, name, url, target_puzzle_id, solved}` for every visible group, including one with no puzzles, by id; `url` is `""` for none; `solved` is a real bool, the target's (False with no target). `[]` for no hunts.
  - `page_match.page_score(name: str, title: str, page_url: str) -> float`, taken out of `rank_puzzles` unchanged
  - `page_match.rank_groups(groups: list[dict], title: str, page_url: str) -> list[dict]`: `{id, name, url, solved, score}`, sorted by has-a-link, then score (highest first), solved, name
  - `GET /api/groups/<id>/chat`

- [ ] **Step 1: Write failing tests.**
  - *page-keys:* each group gains `url`; a plain group and a group with no puzzles are listed, with `target_puzzle_id` null and `keys: []`; a target-bearing group's `keys` are what they were. A group linked at `https://rounds.ex/plum` adds `rounds.ex` to `sites`; one linked at docs.google.com adds nothing. `hunts[].puzzles` is identical with and without a group link on the hunt's own site.
  - *page-match:* the reply gains `groups`, and each `puzzles` row gains `score`; the order of `puzzles` is unchanged. With Plum linked, and Olive and "Bad Leads" not, title "Bad Leads" gives groups in the order Bad Leads, Olive, Plum. A page on a site only a group's link is on finds that hunt. No hunt chosen gives `groups: []`.
  - *group chat, with a chat:* `puzzle` is `{id: null, name: "Plum (general)", solved: false, channel_id: "555", discord_url, sheet_url: null, page_url: <the group's link or null>, hunt_uid, hunt_archived, sheet_mode: null, group_id: 1, group_chat: true}`, beside `bridge_enabled`.
  - *group chat, none stored:* exactly the target's puzzle-chat reply plus `group_id: 1`, with no `group_chat` key. It names the target's own id and channel, so a post goes to the chat on screen.
  - *neither* (a plain group with no chat): the first shape with `channel_id: null` and `discord_url: null`. A target with no channel: the second shape, `channel_id: null`.
  - a hidden hunt, an unknown id and a `Minimeta` group all give the same 404 `not_found_or_forbidden`.
  - *1.8.0* (`extension/test/pageKeys.test.js`, against today's `matchPage`, which is what 1.8.0 runs): adding a plain group and a group with a `url` to the table leaves the match unchanged for a page that is a puzzle's link, a page matched by a group's word, and the group's own page (`kind: "none"`).
- [ ] **Step 2: Run both suites; expect FAIL,** except the 1.8.0 test, which must already pass. Prove that one can fail by giving the plain group a `target_puzzle_id` and a matching key, then put it back.
- [ ] **Step 3: Implement.** `page_keys_route` takes its group rows from `get_link_groups` and keeps using the tag rows for membership. The site lists in both routes add the groups' links to the puzzles' hand-set ones. `group_chat_route` calls `_maybe_schedule_hunt_share`, as `_puzzle_chat_reply` does.
- [ ] **Step 4: Run; expect PASS** (`cd extension && npm test` for the last).
- [ ] **Step 5: Commit** "Extension routes: groups, their links and their chats".

---

### Task 5: Link to the Reference tab

**Files:**
- Create: `migrations/097_hunt_reference_tab.sql`
- Modify: `bot/store/hunt_data.py`, `bot/store/mysqldb.py` (`MySQLHuntJsonDb`), `bot/core/puzzle_service.py`, `bot/cogs/puzzles.py` (`on_ready`, `update_settings`, `_UNSTORED_SETTING_KEYS[HuntData]`), `bot/web/data.py` (`get_hunt_by_uid`, `find_hunts_by_sheet`, `_with_parent_and_hunt`), `bot/web/api.py`
- Test: `tests/test_reference_tab.py`, `tests/test_hunt_tab_ids_store.py`, `tests/test_unread_route.py`, and the chat route tests

**Interfaces:**
- Consumes: Task 4's `group_chat_route`.
- Produces: `HuntData.reference_sheet_page_id: Optional[int] = None`; `HuntJsonDb.set_reference_page(hunt_id: int, page_id: int | None) -> None`; `PuzzleService.ensure_reference_page(hunt) -> int | None`; `PuzzleService.record_reference_pages() -> int` (how many it found); `hunt_sheet_url` in the replies

- [ ] **Step 1: Write failing tests.**
  - `ensure_reference_page` with tabs "Bad Leads" (id 5) and "REFERENCE" (id 0) stores and returns 0. A hunt that has an id stored makes no Sheets call. No tab of that name: returns None, stores nothing. A title of " Reference " matches.
  - `record_reference_pages` visits only unarchived hunts that have a spreadsheet and no stored id, one at a time; the first hunt's read failing does not stop the second.
  - `create_hunt` records it; a failed read there does not fail the create.
  - `!update_settings google_sheet_id <new>` clears the stored id and looks again in the new spreadsheet.
  - a stale `HuntData` commit does not clear it (live DB).
  - replies: puzzle chat, hunt chat, by-sheet and group chat (both shapes) each have `puzzle.hunt_sheet_url` ending `#gid=0` for id 0; with no stored id it is null. `POST /api/hunts/<uid>/unread` has one top-level `hunt_sheet_url`.
- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Implement.** Column `reference_sheet_page_id INT NULL DEFAULT NULL`, in `SPECIAL_ATTR`. Build every link with `SheetLocation(hunt["google_sheet_id"], hunt.get("reference_sheet_page_id")).url`, which already accepts 0. Start `record_reference_pages` from `on_ready`, beside `sync_all_sheet_files` and inside the same once-per-process check.
- [ ] **Step 4: Migrate `puzzlebot_test`,** run; expect PASS.
- [ ] **Step 5: Commit** "Chats: a link to the hunt's Reference tab".

---

### Task 6: Documents and the final check

**Files:** `AGENTS.md`, `docs/PLANS.md`, `docs/dashboard.md`, `docs/superpowers/specs/2026-12-31-extension-1-9-design.md`, `docs/hand-tests/2027-01-01-group-links.md`

- [ ] **Step 1: `AGENTS.md`,** after "Group general chats": who writes `tag_group.url`; that `group_link.py` holds the rules and why it takes no lock; that a group and a puzzle may share a page and two groups may not; `reference_sheet_page_id` and how it is found.
- [ ] **Step 2: `docs/PLANS.md`:** general chats are on test and hand-tested, not live; group links are built up to the server; next migration 098. In the spec, correct "the next free migration is 095" and add `page_taken` to the link route's row.
- [ ] **Step 3: Write the hand test,** marked NOT RUN. Nothing on screen uses these routes until 1.9, so it is short: the 096 and 097 pre-flights and post-checks as whole `mysql -t puzzbot_new_test` commands, a query that every active hunt with a spreadsheet has its Reference tab recorded, and opening `/api/page-keys` in a signed-in browser to see the groups. Then, with 1.8.0 still installed: a puzzle's page and a round's page show the chats they did before.
- [ ] **Step 4: Full run:** the Python suite in file shards side by side, `ruff check`, `basedpyright bot/`, and the extension suite. Expect 0 failures and 0 errors.
- [ ] **Step 5: Commit** "Group links: documents and hand test".

## Calls made here, for the user to check

- **Only the extension sets a group's link.** There is no dashboard box and no `!link` in a group's chat: the spec does not ask for either. Both could be added to the same module later.
- **The server refuses a page another group already has** (`page_taken`), even if the extension did not ask for a move. The puzzle route has no such check; the rule for groups is firmer.
- **A group made later takes the link another team already has,** as a new puzzle does.
- **Archived hunts are not searched for their Reference tab,** and a hunt whose tab is missing has no Reference icon, since a link without the tab could open a puzzle.
- **The unread list does not carry a group's link.** 1.8.0 would show it as a "Puzzle page" icon. The group's chat reply has it, for 1.9.
