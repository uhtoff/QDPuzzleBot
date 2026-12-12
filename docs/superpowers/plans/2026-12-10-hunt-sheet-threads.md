# Hunt Sheet Threads Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each new hunt-level working sheet gets a discussion thread off the hunt's general channel and appears in the hunt pin; removing it archives the thread.

**Architecture:** One nullable column (`additional_sheets.thread_id`) carried on `AdditionalSheetData`. `PuzzleService.add_hunt_sheet` / `remove_hunt_sheet` do the best-effort Discord work and refresh the hunt pin (one seam for `!add_sheet`/`!remove_sheet` and the web routes). The hunt pin builder gains a "Working sheets" embed.

**Tech Stack:** Python 3.12, discord.py, pytest + unittest.mock, MySQL/MariaDB migrations.

**Spec:** `docs/superpowers/specs/2026-12-10-hunt-sheet-threads-design.md`

## Global Constraints

- Migration number `076`; plain `ADD COLUMN` (no `IF NOT EXISTS` — CI is MySQL 8).
- Discord failures never fail the sheet add/remove: log and carry on.
- Removal **archives** the thread (`archived=True`), does not lock or delete it.
- Puzzle extra sheets unchanged; no backfill of threads for existing hunt sheets.
- Tests: `timeout 300 pipenv run python -m pytest <files> -q > <log> 2>&1`; basedpyright `bot/` before push.

## Review Focus

- Hunt with no general channel (`channel_id` 0 / channel not found): sheet still added, `thread_id` stays None, no exception.
- `create_thread` raises `discord.HTTPException`: sheet row still committed, no thread id.
- Removing a sheet whose thread was deleted by hand (fetch raises `NotFound`): row still deleted.
- Removing a pre-feature sheet (`thread_id` None): no Discord call, row deleted.
- Pin with two sheets lists them in `!list_sheets` order, numbered 1 and 2, thread mention only where `thread_id` is set.

---

### Task 1: Column + dataclass field

**Files:**
- Create: `migrations/076_hunt_sheet_threads.sql`
- Modify: `bot/store/puzzle_data.py` (`AdditionalSheetData`)
- Test: `tests/test_hunt_sheets.py` (`TestAdditionalSheetData`)

**Produces:** `AdditionalSheetData.thread_id: Optional[int] = None`; column `additional_sheets.thread_id BIGINT UNSIGNED NULL DEFAULT NULL`.

- [ ] Test `test_thread_id_defaults_to_none` and `test_a_hunt_sheet_commits_its_thread_id` (same SQL-parsing style as `test_a_hunt_level_sheet_commits_a_null_puzzle_id`: commit `AdditionalSheetData(hunt_id=10, thread_id=999)` → params map `thread_id == 999`). Run → FAIL.
- [ ] Add the field (comment: discussion thread for a hunt sheet, migration 076) and the migration (header comment in the 074 style: purpose, no pre-flight needed — additive nullable column; must apply before the new code runs). Run → PASS.
- [ ] Commit.

### Task 2: Service — open thread on add, archive on remove, refresh pin

**Files:**
- Modify: `bot/core/puzzle_service.py` (`add_hunt_sheet`, `remove_hunt_sheet`; new private helpers)
- Test: `tests/test_hunt_sheets.py` (`TestAddHuntSheet`, `TestRemoveHuntSheet`; their `_svc` gains `svc.bot`)

**Consumes:** `thread_id` (Task 1). **Produces:** behaviour only.

Helpers (private, best-effort, never raise):
- `async def _open_hunt_sheet_thread(self, hunt, sheet) -> None` — `channel = self.bot.get_channel(hunt.channel_id)` if `hunt.channel_id`; none → return. `create_thread(name=clean_channel_name(sheet.puzzle_name), type=discord.ChannelType.public_thread)`; `thread.send(f"This thread is for the hunt working sheet **{name}**.\n{hunt_sheet_location(hunt, sheet.google_page_id).url}")`; set `sheet.thread_id = thread.id` and commit. Send failure after creation still keeps the id.
- `async def _archive_hunt_sheet_thread(self, sheet) -> None` — if `sheet.thread_id`: `get_channel(id)` or `await self.bot.fetch_channel(id)`; `await thread.edit(archived=True)`.
- `async def _refresh_hunt_pin(self, hunt) -> None` — channel from `hunt.channel_id`; `await self.notifier.refresh_info(channel.guild, hunt)`.

`add_hunt_sheet`: after the existing commit, call open-thread then refresh-pin. `remove_hunt_sheet`: archive-thread before `SheetsJsonDb.delete`, refresh-pin after.

- [ ] Update both `_svc` helpers: `svc.bot = MagicMock(get_channel=MagicMock(return_value=None))`, `svc.notifier.refresh_info = AsyncMock()` (setup only; no assertion changes).
- [ ] Tests (add): `test_opens_a_thread_in_the_hunt_channel_and_records_it` (channel mock with `create_thread` AsyncMock returning thread id 4242; assert `create_thread` name == "alt-text"-style clean name, `public_thread`, `thread.send` text contains the sheet url, `sheet.thread_id == 4242`, commit called twice); `test_no_hunt_channel_still_adds_the_sheet` (`channel_id=0` → `thread_id is None`, one commit); `test_thread_failure_still_adds_the_sheet` (`create_thread` raises `discord.HTTPException(MagicMock(status=500), "x")`); `test_add_refreshes_the_hunt_pin` (`refresh_info` awaited with `(channel.guild, hunt)`). Remove: `test_remove_archives_the_thread` (`thread.edit` awaited with `archived=True`, row deleted); `test_remove_with_a_gone_thread_still_deletes_the_row` (`get_channel` None, `fetch_channel` raises `discord.NotFound(MagicMock(status=404), "x")`); `test_remove_without_a_thread_makes_no_discord_call` (`fetch_channel` not awaited); `test_remove_refreshes_the_hunt_pin`.
- [ ] Run → FAIL; implement; run → PASS (whole `tests/test_hunt_sheets.py tests/test_hunt_sheet_commands.py tests/test_hunt_sheets_web.py tests/test_board_push_service.py`).
- [ ] Mutation check: drop `sheet.thread_id = thread.id` → the record test goes red; restore.
- [ ] Commit.

### Task 3: Hunt pin lists working sheets

**Files:**
- Modify: `bot/cogs/puzzles.py` (`send_initial_hunt_channel_messages`, `create_hunt_sheet_list`)
- Test: `tests/test_welcome_embeds.py`

`send_initial_hunt_channel_messages`: `sheets = list(self.service.get_hunt_sheets(hunt))`; if any, a second `discord.Embed` (colour = main embed's) with field `"Working sheets"`, value `cap_lines_for_field(self.create_hunt_sheet_list(hunt, sheets), "use `!list_sheets`")`; send/refresh with `embeds=[embed, sheets_embed]`, else unchanged `embed=embed`. `create_hunt_sheet_list` appends ` · <#thread_id>` to a line whose sheet has a `thread_id` (`!list_sheets` shares it and gains the mention too — fine).

- [ ] Tests: `test_hunt_pin_lists_working_sheets_with_threads` (cog.service.get_hunt_sheets → two sheets, ids 7 then 2, first with `thread_id=111`; assert second embed field name "Working sheets", line 1 starts `1:` and contains the first name and `<#111>`, line 2 the second name and no `<#`); `test_hunt_pin_without_sheets_is_one_embed`. Add a "hunt with sheets" case to `every_message()` so the size-limit tests cover it.
- [ ] Run → FAIL; implement; run `tests/test_welcome_embeds.py tests/test_welcome_message_indentation.py tests/test_refresh_pins.py tests/test_notifier.py tests/test_hunt_sheet_commands.py` → PASS.
- [ ] Commit.

### Verification

- `timeout 600 pipenv run python -m pytest tests/ -q -n auto > <log> 2>&1` green; skipped count unchanged.
- `pipenv run ruff check bot tests` and `pipenv run basedpyright bot/` clean.
- Manual (user, on test after push): `!add_sheet scratch` in hunt general → thread + pin entry; dashboard add → same; `!remove_sheet 1` → thread archived, pin updated.
