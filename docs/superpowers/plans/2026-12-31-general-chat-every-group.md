# General Chat for Every Group Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every group with its own Discord category has a general chat, stored by channel id, that survives folds and shows in the extension.

**Architecture:** `tag_group.chat_channel_id` becomes the only record of a group's chat. A new module, `bot/core/group_chat.py`, owns finding, making, adopting and rescuing chats. The service, cogs, bridge and web routes call it and stop looking chats up by name.

**Tech Stack:** Python, discord.py, MariaDB (CI runs MySQL 8.0), Quart, React + Mantine, pytest, vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-31-general-chat-every-group-design.md`

## Global Constraints

- Rule: **every group with its own Discord category has a general chat.** A meta made in place has none until it is extracted.
- Chat name: `<group>-general` (`#plum-general`). A clash takes `free_suffixed_name`.
- Only `TagGroupJsonDb.set_chat_channel` writes `chat_channel_id`; the generic commit never does.
- A channel is never both a puzzle's and a group's chat.
- A chat with posts is deleted only by Delete group, Convert to feeder, hunt deletion, or an archive (which copies it first). A fold never deletes one.
- "Posted" = any message whose author is not this bot. Unreadable history counts as posted.
- Changing to plain Group asks: keep the puzzle (default) or delete it. No choice sent means keep.
- Migration number 095; no MariaDB-only syntax; pre-flight and post-check in its header, like 094.
- Work in a worktree based on local `staging`; copy the gitignored `config.json` and `google_secrets.json` into it first. Do not push: a push deploys.
- Tests: `timeout 180 pipenv run python -m pytest <files> -q > <log> 2>&1`. Before the last commit also `pipenv run ruff check` and `pipenv run basedpyright bot/` (0 errors).
- A changed existing test says in its commit what the rule was and is now, and asserts no less than before.

## Review Focus

1. **A chat deleted by hand in Discord.** Its stored id points nowhere: every action carries on as if there were no chat, and `!reconcile` makes one. (Tasks 2, 6)
2. **Two groups whose chats would share a name in one category,** after a fold. The second takes a `-1` suffix, and each still answers for its own group. (Task 5)
3. **Discord refuses part-way** through making or moving a chat. A failed create leaves nothing behind; a failed move leaves the chat where it is and does not delete its category. (Tasks 3, 5)
4. **A command typed before start-up adoption finishes.** Nothing makes a second chat, because `!reconcile` adopts before it creates. (Task 6)
5. **A puzzle named like the chat** ("Plum General" in Plum). The puzzle's channel is never adopted as the chat. (Task 2)

---

### Task 1: Store the chat channel

**Files:**
- Create: `migrations/095_tag_group_chat_channel.sql`
- Modify: `bot/store/tag_group_data.py`, `bot/store/mysqldb.py` (`MySQLTagGroupJsonDb`, `get_channel_type`)
- Test: `tests/test_group_chat_store_live_db.py`

**Interfaces:**
- Produces: `TagGroupData.chat_channel_id: int = 0` (NULL reads as 0); `TagGroupJsonDb.set_chat_channel(group_id: int, channel_id: int | None) -> None`; `TagGroupJsonDb.get_by_chat_channel(channel_id: int) -> TagGroupData | None`

- [ ] **Step 1: Write failing tests** (use the fixtures of `test_leaving_roles_live_db.py`):
  - `test_set_chat_channel_round_trips`: set 111 on group A and 222 on B; each reads back its own, and `get_by_chat_channel(222).id == B.id`.
  - `test_a_stale_commit_does_not_clear_the_chat`: load A, `set_chat_channel(A.id, 111)`, commit the stale object; the re-read value is 111.
  - `test_channel_type_of_a_chat_is_group`: `GuildSettingsDb.get_channel_type(111) == "Group"`.
  - `test_get_by_chat_channel_ignores_zero_and_null`: with an unset group present, `get_by_chat_channel(0) is None`.
- [ ] **Step 2: Run; expect FAIL** (unknown column).
- [ ] **Step 3: Implement.** Column `chat_channel_id BIGINT UNSIGNED NULL DEFAULT NULL` with index `idx_tag_group_chat_channel`. Add the field to `SPECIAL_ATTR` as `google_sheet_id` is. Add `UNION SELECT chat_channel_id, 'Group' FROM tag_group WHERE chat_channel_id IS NOT NULL` to `get_channel_type`.
- [ ] **Step 4: Migrate `puzzlebot_test`** (`pipenv run python migrate.py migrate`), run; expect PASS.
- [ ] **Step 5: Commit** "Groups: store the chat's channel id".

---

### Task 2: One module for group chats, and plain groups on it

**Files:**
- Create: `bot/core/group_chat.py`; Test: `tests/test_group_chat.py`
- Modify: `bot/core/category_layout.py` (delete `group_chat_channel`; `group_rename_plan`), `bot/core/notifier.py` (`group_info_channel`), `bot/core/puzzle_service.py` (`_reserved_channel_ids`, `create_tag_group`'s Group branch, `delete_round`, hunt delete), `bot/cogs/puzzles.py` (`!tidy_category`, ~2245), `bot/cogs/settings.py` (`on_ready`)
- Test: update `tests/test_group_chat_targeted.py`, `tests/test_category_layout.py`

**Interfaces:**
- Consumes: Task 1.
- Produces, in `bot/core/group_chat.py`:
  - `chat_name(group_name: str) -> str`
  - `channel(guild, group) -> TextChannel | None` (stored id only; None if unset or gone)
  - `async make(guild, group, category, *, position: int | None = None) -> TextChannel` (creates a new channel, never reuses one by name; stores the id on row and object)
  - `find_existing(guild, group) -> TextChannel | None` (the old name rules, for adoption only)
  - `adopt(guild, hunt) -> list[TagGroupData]` (stores what `find_existing` finds for groups with nothing stored; returns the plain groups with a category for which none was found)
  - `async has_posts(channel, bot_user_id: int) -> bool`

- [ ] **Step 1: Write failing tests** in `tests/test_group_chat.py`:
  - `chat_name("Plum") == "plum-general"`; for a 100-character name the result is at most 100 characters and ends `-general`.
  - `channel` returns the channel with the stored id even when its name is `anything`; returns None when the id is gone, without raising.
  - `find_existing`, one test each: `#plum` in the group's category; `#plum` in the category a folded group's target sits in; a plain group's single-channel home; a plain group's only unowned text channel, whatever its name; **two** unowned channels gives None; the divider is never returned; a channel belonging to a puzzle is never returned, `#plum-general` included.
  - `adopt` leaves a group with a stored id alone, and makes, renames and deletes nothing (assert no awaits on the guild).
  - `has_posts`: only this bot's messages is False; one human is True; one relay webhook message is True; `history` raising `discord.Forbidden` is True.
- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Implement the module,** then replace every `category_layout.group_chat_channel` caller with `group_chat.channel`. The Group branch of `create_tag_group` uses `make`. `group_rename_plan` renames to `chat_name(new_name)`. `group_info_channel` becomes `group_chat.channel`. `on_ready` calls `adopt` for every hunt of every guild, archived ones included, in the background, one hunt failing not stopping the rest.
- [ ] **Step 4: Run** the changed files plus `tests/test_welcome_embeds.py tests/test_notifier.py tests/test_create_service.py tests/test_delete_hunt_service.py tests/test_tidy_category_command.py`; expect PASS. `grep -rn "group_chat_channel" bot` finds nothing.
- [ ] **Step 5: Commit** "Groups: find a chat by its stored channel, not its name".

---

### Task 3: Every new group gets a chat

**Files:**
- Modify: `bot/core/puzzle_service.py` (`create_tag_group`), `bot/core/notifier.py` / `bot/cogs/puzzles.py` (welcome wording for a group with a target)
- Test: `tests/test_create_service.py`, `tests/test_create_orphan_cleanup.py`, `tests/test_category_layout.py`

**Interfaces:**
- Consumes: `group_chat.make`.
- Produces: `create_tag_group` always leaves `new_round.chat_channel_id` set.

- [ ] **Step 1: Write failing tests:**
  - For each of Metapuzzle, Capstone, Runaround and Group: one chat is made, its id is stored, and the channel order is chat, target (if any), divider.
  - The chat gets the group welcome and the target's channel the target welcome: two calls, two different channels.
  - The meta's `channel_id` is not the chat's.
  - Creating the meta fails: group row, category, chat and divider are all gone.
  - With 498 channels in the server, a Metapuzzle (3 needed) raises `RuntimeError("guild_full")` and nothing is created; a Group (2 needed) succeeds.
  - Splitting a full category leaves the chat in the first category.
- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Implement.** Move the chat step out of `if is_group`; check the channel count beside the `MAX_CATEGORIES` check.
- [ ] **Step 4: Run; expect PASS. Step 5: Commit** "Groups: every new group gets a general chat".

---

### Task 4: Change type, both ways

**Files:**
- Modify: `bot/core/puzzle_service.py` (`_promote_group_to_target`, `convert_to_type`, `convert_tag_group_type`, `_teardown_group_target`; delete `_target_is_bot_made`, `group_convert_deletes_target`, `bot_made_meta_names`), `bot/web/actions.py` (`change_group_type`, `convert_to_group`), `bot/cogs/puzzles.py` (`!convert_to_group`)
- Modify: `frontend/src/api.ts`, `frontend/src/components/DragBoard.tsx`; Create: `frontend/src/lib/changeType.ts`
- Test: `tests/test_convert_service.py`, `tests/test_make_target_teardown_e2e.py`, `tests/test_convert_group_from_chat.py`, `tests/test_edge_web.py`, `frontend/src/lib/changeType.test.ts`, `frontend/e2e/change-type.e2e.ts`

**Interfaces:**
- Produces:
  - `convert_to_type(guild, hunt, puzzle, new_type, *, on_target: Literal["keep", "delete"] = "keep")`, and the same keyword on `convert_tag_group_type`
  - `RuntimeError("no_category_keep_only")` for "delete" on a group with no category
  - `GET /api/tag_groups/<id>/change-type/preview` → `{"target": {"id", "name"} | null, "can_delete": bool, "target_chat_used": bool}`
  - `POST .../change-type` body gains optional `"on_target"`; any other value is 400 `invalid_on_target`

- [ ] **Step 1: Write failing service tests:**
  - Plain Group to Metapuzzle: the meta gets a new channel, `chat_channel_id` is unchanged, and the chat is neither renamed nor deleted.
  - To plain Group, "keep": the target is a `none` member with its channel and sheet; the chat is unchanged. Repeat for a meta named exactly like its group, which today would be deleted.
  - "delete": record, sheet, channel and minis go; the chat is unchanged; a metameta it fed is refreshed.
  - "delete" with no category: raises `no_category_keep_only`, nothing changed.
- [ ] **Step 2: Run; expect FAIL. Step 3: Implement.** For "delete", follow what `make_group_target` does for `old_target="delete"`.
- [ ] **Step 4: Write failing route and command tests:** no `on_target` keeps; bad value is 400; the preview's three fields. In Discord, `!convert_to_group` offers Keep, Delete and Cancel through `ChoiceView`, with a second confirm for Delete as `!make_target` has; a timeout changes nothing; after deleting the channel it was typed in, the reply goes to the chat.
- [ ] **Step 5: Implement routes and command; run; expect PASS.**
- [ ] **Step 6: Dashboard.** The confirm for changing to Group shows two radio options, "Keep *Plum* in the group" (selected) and "Delete *Plum*: its chat, sheet and record". The second is absent when `can_delete` is false, and adds "People have posted in its chat." when `target_chat_used`. Wording functions live in `changeType.ts` with vitest tests. The browser test picks Delete and checks the request body says `"on_target": "delete"`, and that confirming untouched sends `"keep"`.
- [ ] **Step 7: Run** `cd frontend && npm test` and `npm run e2e -- change-type --trace off`; expect PASS.
- [ ] **Step 8: Commit** "Change type: the chat stays, and deleting the meta is a choice".

---

### Task 5: Extract, fold, and other groups' chats

**Files:**
- Modify: `bot/core/group_chat.py`, `bot/core/puzzle_service.py` (`extract_target_to_category`, `_channels_to_consolidate`, `consolidate_to`, `delete_round`, `convert_to_puzzle`, `_teardown_converted_group_categories`), `bot/web/actions.py` (`convert_to_feeder_preview`), `bot/cogs/puzzles.py` (`!convert_to_puzzle`), `frontend/src/api.ts`, `frontend/src/components/DragBoard.tsx`
- Test: `tests/test_consolidate_service.py`, `tests/test_category_routes_web.py`, `tests/test_group_chat_rescue.py` (new)

**Interfaces:**
- Consumes: `has_posts`, `make`, `channel`.
- Produces: `group_chat.other_groups_chats(category, group) -> list[TextChannel]` (stored chats in *category* of any group but *group*); convert preview gains `"chat_used": bool`.

- [ ] **Step 1: Write failing tests, extract and fold:**
  - Extract with no chat makes one; extract with a kept chat moves that one and makes none.
  - Fold, unused: chat deleted, id cleared. Used: chat moved, id kept. History unreadable: moved.
  - Folding into a category that already has `#fern-general` renames the arriving one `fern-general-1`.
  - The move fails: the chat is not deleted, its category is not deleted, and the id is kept.
- [ ] **Step 2: Write failing tests, rescue** (`test_group_chat_rescue.py`): Fern's used chat is in Plum's category. Parametrise over {delete Plum keeping puzzles, delete Plum fully, fold Plum into Olive, convert Plum to a puzzle} × {split, not split}. In all eight, Fern's chat still exists and Fern's stored id is unchanged. After the fold it is in Olive's category; after both deletes it is in the hunt's general category. After converting, it is in the hunt's general category if Plum was split; if not, it stays put, because that category stays.
- [ ] **Step 3: Write failing tests, convert to puzzle:** Plum's own chat is deleted, split or not; the preview says `chat_used`; the Discord confirm mentions posts only when there are some.
- [ ] **Step 4: Run; expect FAIL. Step 5: Implement.** In each teardown, move `other_groups_chats` out before anything is deleted, with `category_layout.move_channel_to_owner` as foreign puzzle channels are; add any that would not move to `keep_channel_ids` and leave their category standing.
- [ ] **Step 6: Run; expect PASS.** Then prove the rescue test by mutation: disable the rescue in `delete_round`, see it fail, restore by hand.
- [ ] **Step 7: Commit** "Fold and extract: chats move with their group and are never lost".

---

### Task 6: `!reconcile` adds and renames chats

**Files:**
- Modify: `bot/core/puzzle_service.py` (the reconcile run, new `_reconcile_group_chat`, `_collect_orphan_channels`)
- Test: `tests/test_reconcile.py`

**Interfaces:**
- Consumes: `group_chat.adopt`, `make`, `chat_name`.
- Produces: actions `group_chat_create`, `group_chat_rename`; report line `group_chat_unclear`.

- [ ] **Step 1: Write failing tests:**
  - Preview lists a missing chat and `plum -> plum-general`, and changes nothing.
  - Apply makes the chat with its welcome, above the target's channel, and renames; a second run lists nothing.
  - A chat deleted by hand is made again.
  - A chat with nothing stored is adopted first, in the same run, and not duplicated.
  - A meta made in place is given no chat.
  - A plain group with two unowned channels: `group_chat_unclear` names both, no chat is made, and neither is listed as an orphan.
  - A `plum-general-1` chat is not renamed while `plum-general` is taken in that category.
- [ ] **Step 2: Run; expect FAIL. Step 3: Implement. Step 4: Run; expect PASS.**
- [ ] **Step 5: Commit** "Reconcile: make and rename group chats".

---

### Task 7: Commands in a chat act on its group

**Files:**
- Modify: `bot/cogs/puzzles.py` (`cog_before_invoke`, `_tag_group_for_channel`), `bot/cogs/voice.py` (~42)
- Test: `tests/test_convert_group_from_chat.py`, `tests/test_group_command_names.py`

**Interfaces:** Consumes `TagGroupJsonDb.get_by_chat_channel`.

- [ ] **Step 1: Write failing tests:** `#fern-general` in Plum's category resolves to Fern, with `puzzle` None; `!rename_group` there renames Fern; `!p New` there puts the puzzle in Fern. `#plum-general` still resolves to Plum, and Plum's meta channel to the meta.
- [ ] **Step 2: Run; expect FAIL. Step 3: Implement:** look up by stored chat before category. `_owner_for_channel` must keep using the category, since it answers "whose category is this".
- [ ] **Step 4: Run; expect PASS. Step 5: Commit** "Commands: a chat answers for its own group".

---

### Task 8: Mirror chats to the dashboard and extension

**Files:**
- Modify: `bot/cogs/bridge.py`, `bot/web/data.py` (`get_hunt_by_channel_id`), `bot/web/unread.py` (`build_channels`), `bot/web/api.py` (`hunt_unread`)
- Test: the existing bridge and unread test files, `extension/test/unreadList.test.js`

**Interfaces:**
- Produces: unread rows `{"kind": "group", "group_id": int, "puzzle_id": null, "name": "Plum (general)", ...}`; `build_channels(..., groups=())`.

- [ ] **Step 1: Write failing tests:**
  - The first message in a chat made a moment ago is mirrored; an unrelated channel's is not, and costs at most one group lookup per refresh.
  - `get_hunt_by_channel_id` finds the hunt from a chat; a member without the team role gets 404 on read and on reply.
  - Unread rows: hunt general, then groups, then puzzles; a group with no chat has no row.
  - Extension 1.8.0's list code given a `kind: "group"` row shows its name and does not throw.
- [ ] **Step 2: Run; expect FAIL. Step 3: Implement. Step 4: Run** both suites; expect PASS.
- [ ] **Step 5: Commit** "Bridge: mirror group chats".

---

### Task 9: Guide, rules, hand test and the full gates

**Files:**
- Modify: `docs/user-guide.md`, `docs/commands.md`, `AGENTS.md`, `docs/PLANS.md`
- Create: `docs/hand-tests/2026-12-31-general-chats.md`

- [ ] **Step 1: Docs.** The guide's group types, Change type, Convert to feeder, Discord category, Delete group and extension table. `AGENTS.md`: the rule, that `group_chat.channel` is the only way to find a chat, and that every category teardown must rescue other groups' chats.
- [ ] **Step 2: Hand-test script,** numbered, each with what to see: make each type; change both ways with both choices; fold unused and used; commands in a folded chat; extract; delete the host group; `!reconcile` twice on a hunt made before this; read and reply to a group chat in extension 1.8.0.
- [ ] **Step 3: Full gates:** the whole pytest suite, `ruff check`, `basedpyright bot/`, `npm test`, `npm run e2e -- --trace off`, and the extension's tests. Compare skipped counts with `staging`'s.
- [ ] **Step 4: Commit** "Docs: a general chat for every group".

**Before the push to test:** run migration 095's pre-flight on test. After the deploy, check the log for groups adopted, then run `!reconcile` in preview on one hunt before applying.
