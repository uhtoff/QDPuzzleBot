# Team Name on a Hunt — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give each hunt an optional, confirmed `team_name`. Show it on the dashboard and in the hunt pin, and use it when naming archived channels.

**Architecture:** A nullable `hunts.team_name` column (migration 077) and a `HuntData.team_name` field; the generic `commit()` writes it with no DAO change. One cleaner (`clean_team_name`) runs on every write, and one store query (`latest_team_name`) supplies the setup suggestion. Display falls back only where the spec says: the extension picker / Team Servers labels and the archive name. The hunt list, board and pin show nothing when the name is blank.

**Tech Stack:** Python 3.12, discord.py, Quart, MySQL/MariaDB; React + Mantine + TanStack Query, vitest.

**Spec:** `docs/superpowers/specs/2026-12-10-hunt-team-name-design.md`

## Global Constraints

- Migration **077**: `ALTER TABLE hunts ADD COLUMN team_name VARCHAR(150) NULL DEFAULT NULL AFTER roster_role_id`. Don't use `IF NOT EXISTS` (CI runs MySQL 8).
- Stored values: stripped. A blank or whitespace-only entry becomes NULL. Longer than 150 characters is **refused** (web `400 {"error":"bad_value","field":"team_name"}`; the bang command replies with `:x:`). Never truncate silently.
- Hunt list, board header and pin: **show nothing** when `team_name` is NULL.
- Extension picker (`_team_labeller`), Team Servers `team`, and board `multi_team.team`: `team_name` if set, else today's value.
- Archive `<team>`: `team_name` if set, else today's `resolve_team_name` (gating role name → invoker's display name).
- The setup suggestion is `HuntJsonDb.latest_team_name(guild_row_id)`. `hunts.guild_id` is the **guilds row id**, not a snowflake.
- An archived channel is never renamed when `team_name` changes.
- Test runs: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/tn.log 2>&1`. Frontend: `cd frontend && timeout 180 npx vitest run <files> > /tmp/tn-fe.log 2>&1`. Before pushing: `pipenv run ruff check`, `pipenv run basedpyright bot/` (0 errors), `cd frontend && npx tsc --noEmit`.

## Review Focus

1. **Archived team hunts re-homed onto the hub** (archive sets `hunt.guild_id = hub_row.id`) carry *their* team's name. If the main server is the hub, the suggestion must not pick up another team's name. `latest_team_name` excludes rows with a non-zero `roster_role_id`. This is pinned in Task 2.
2. **MagicMock hunts in existing tests** auto-create a truthy `team_name`, so `resolve_team_name` would return a Mock. `tests/test_hunt_archive.py::_hunt` must set `team_name = None`. This is pinned in Task 3.
3. **A team name over 150 characters** through any path (web create, web settings, setup, `!set_team`) is refused, not truncated, and a DB error must not be possible. This is pinned in Tasks 1, 4 and 6.
4. **`null` vs absent in the settings PATCH**: `{"team_name": null}` clears the name; leaving the key out leaves it unchanged. This is pinned in Task 4.
5. **Two hunts on one server, one with a team name and one without**: the picker labels the named hunt by its team name and the other by its role name, as it does today. This is pinned in Task 4.

---

### Task 1: Column, field, cleaner and suggestion query

**Files:**
- Create: `migrations/077_hunt_team_name.sql`, `bot/core/team_name.py`, `tests/test_team_name.py`
- Modify: `bot/store/hunt_data.py` (field after `roster_role_id`), `bot/store/mysqldb.py` (HuntJsonDb method)
- Test: `tests/test_team_name.py` (the store query test is live-DB, following AGENTS.md "Live-DB tests": insert rows, `finally` delete)

**Interfaces:**
- Produces: `HuntData.team_name: Optional[str] = None`
- Produces: `bot.core.team_name.TEAM_NAME_MAX = 150`, `class TeamNameTooLong(ValueError)`, `clean_team_name(raw: str | None) -> str | None` (strip, blank → None, over max → raise `TeamNameTooLong`)
- Produces: `HuntJsonDb.latest_team_name(guild_row_id: int) -> str | None`: the `team_name` of this guild's most recent hunt that has one, with `roster_role_id` NULL or 0, ordered by `start_time DESC, id DESC`

- [ ] **Step 1: Write the migration.** Use the header-comment style of `047_setup_server.sql`. Its PRE-FLIGHT note: additive and NULL-defaulted, NULL means "not set", which is correct for every existing row.
- [ ] **Step 2: Write the failing tests**
  - `test_clean_strips`: `clean_team_name("  Quarantined Decrypters ") == "Quarantined Decrypters"`
  - `test_clean_blank_is_none`: `None`, `""` and `"   "` all give `None`
  - `test_clean_150_ok_151_refused`: `"x"*150` is returned unchanged; `"x"*151` raises `TeamNameTooLong`
  - `test_huntdata_reads_team_name`: `HuntData.import_dict({"team_name": "QD"}).team_name == "QD"`; a missing key gives `None`
  - live-DB `test_latest_team_name_picks_newest_non_team_hunt`: in one guild row, insert A (start 2026-01, "Old"), B (start 2026-06, "New"), C (start 2026-09, NULL), D (start 2026-12, "Other team", roster_role_id=99). Expect `"New"`. Another guild row with no named hunts gives `None`.
- [ ] **Step 3: Run them and see them fail** (ImportError / AttributeError). Apply 077 to `puzzlebot_test` with `pipenv run python migrate.py` (check that `config.json` points at the test DB first).
- [ ] **Step 4: Implement** the field, `team_name.py` and `latest_team_name`, using the same cursor/query style as the HuntJsonDb methods around `mysqldb.py:329`.
- [ ] **Step 5: Run the tests and see them pass.**
- [ ] **Step 6: Commit** `feat(hunts): team_name column (077), cleaner and setup suggestion query`

### Task 2: Service writes it (create + settings)

**Files:**
- Modify: `bot/core/puzzle_service.py` (`create_hunt` ~6354, `update_hunt_settings` ~6868)
- Test: `tests/test_create_hunt_service.py`, `tests/test_hunt_settings_service.py`

**Interfaces:**
- Consumes: `clean_team_name`, `TeamNameTooLong`
- Produces: `PuzzleService.create_hunt(..., team_name: str | None = None)` stores `clean_team_name(team_name)`; `update_hunt_settings(hunt, *, ..., team_name=_UNSET)` sets `hunt.team_name = clean_team_name(team_name)`. Both let `TeamNameTooLong` propagate. `create_hunt` calls `clean_team_name` **before** it creates anything in Discord or Drive.

- [ ] **Step 1: Write the failing tests**
  - `test_update_team_name_commits_cleaned`: `team_name="  QD "` gives `hunt.team_name == "QD"` and `commit` is called once with hunt
  - `test_update_team_name_blank_clears`: start with "QD"; `team_name=""` gives `None`
  - `test_update_without_team_name_leaves_it`: start with "QD"; `update_hunt_settings(hunt, url=...)` leaves it as "QD"
  - `test_create_hunt_stores_team_name`: follow the existing create test pattern in `test_create_hunt_service.py`. The committed HuntData has `team_name == "QD"`
  - `test_create_hunt_too_long_team_name_creates_nothing`: `team_name="x"*151` raises `TeamNameTooLong`, and `guild.create_category` is never awaited
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run both files and see them pass.**
- [ ] **Step 5: Commit** `feat(hunts): create_hunt and update_hunt_settings take team_name`

### Task 3: Archive names prefer the team name

**Files:**
- Modify: `bot/core/hunt_archive.py:61` (`resolve_team_name`)
- Test: `tests/test_hunt_archive.py`

**Interfaces:**
- Produces: `resolve_team_name(guild, hunt, invoker) -> str`, which returns `hunt.team_name` when it's truthy and otherwise behaves as today. All 5 callers stay as they are.

- [ ] **Step 1:** Add `h.team_name = None` to `_hunt()`, and a `team_name=None` kwarg (Review Focus 2).
- [ ] **Step 2: Write the failing tests**
  - `test_resolve_team_name_prefers_team_name`: role resolves to "Team A", `team_name="QD"` gives `"QD"`
  - `test_resolve_team_name_blank_falls_back_to_role`: `team_name=None` gives `"Team A"` (the existing two tests still pass)
- [ ] **Step 3: Run it, implement, and run it again.**
- [ ] **Step 4: Commit** `feat(archive): archived channel uses the hunt's team name when set`

### Task 4: Web API: expose it, accept it, labels prefer it

**Files:**
- Modify: `bot/web/data.py:380` (`hunt_to_json`), `bot/web/api.py` (`list_guilds` ~83, `_team_labeller` ~141, `hunt_detail` ~341), `bot/web/actions.py` (`_CREATE_HUNT_OPTIONAL` 1322, `create_hunt` 1352, `_SETTINGS_KEYS` 1452 + PATCH route, `_team_hunt_out` ~3006)
- Test: `tests/test_create_hunt_input.py`, plus new `tests/test_team_name_web.py` (mirror the `web` fixture in `test_create_hunt_input.py` and `tests/test_page_keys_route.py` for the labeller)

**Interfaces:**
- Consumes: `clean_team_name`, `TeamNameTooLong`, `HuntJsonDb.latest_team_name`, the Task 2 service kwargs
- Produces (JSON):
  - `hunt_to_json` → `"team_name": str | null`
  - `/api/hunts/<uid>` `hunt.team_name: str | null`
  - `/api/guilds` each guild → `"team_name_suggestion": str | null` (from `latest_team_name(guild_id)`)
  - `/api/hunts` create body and `PATCH /hunts/<uid>/settings` accept `team_name` (string or null). A non-string, non-null value, or one over 150 characters, gives `400 {"error":"bad_value","field":"team_name"}`
- Label rules: `_team_labeller`'s `_team(h)` returns `h.get("team_name")` first. `_team_hunt_out["team"]` and `hunt_detail` `multi_team.team` become `hunt.team_name or roster.name`.

- [ ] **Step 1: Write the failing tests**
  - `test_settings_patch_sets_team_name` / `test_settings_patch_null_clears` / `test_settings_patch_absent_keeps` (Review Focus 4). The service is called with `team_name="QD"`, with `team_name=None`, and without the kwarg.
  - `test_settings_patch_rejects_long_and_non_string`: `"x"*151` and `5` both give 400 `bad_value`/`team_name`, and the service is not called
  - `test_create_hunt_passes_team_name`: the body's `team_name` reaches `service.create_hunt(team_name="QD")`
  - `test_hunt_to_json_carries_team_name`: a row with `team_name="QD"` gives `"QD"`; NULL gives `None`
  - `test_labeller_team_name_wins_on_shared_guild` (Review Focus 5): two rows in one guild. Row 1 has `team_name="QD"` and gives `"QD"`. Row 2 has NULL and a role "MIT Solvers", and gives `"MIT Solvers"`.
  - `test_guilds_carry_team_name_suggestion`: with `HuntJsonDb.latest_team_name` patched at its import site in `bot.web.api` to return `"QD"`, the guild entry has `"team_name_suggestion": "QD"`
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.** Validate in the routes before calling the service, so the 400 never depends on catching `TeamNameTooLong`.
- [ ] **Step 4: Run the test files and see them pass.**
- [ ] **Step 5: Commit** `feat(web): team_name on hunt payloads, create/settings, and team labels`

### Task 5: Team-server setup stores it

**Files:**
- Modify: `bot/core/server_setup.py` (`perform_setup` 271, `_perform_setup`, `run_setup` 176), `bot/web/actions.py` setup route (~2907, add `team_name` to its optional keys, with the same 400 validation as Task 4), the `!setup_server` caller (unchanged: it passes nothing)
- Test: `tests/test_server_setup_run.py`, `tests/test_server_setup_perform.py`

**Interfaces:**
- Produces: `perform_setup(..., team_name: str | None = None)` → `run_setup(..., team_name=None)`, which passes `team_name=clean_team_name(team_name) or targets.roster_role.name` to `service.create_hunt`. Blank means the hub role's name, so `!setup_server` always stores the role name.

- [ ] **Step 1: Write the failing tests**
  - `test_run_setup_defaults_team_name_to_roster_role`: roster role "Team Blue", no team_name: `create_hunt` is awaited with `team_name="Team Blue"`
  - `test_run_setup_uses_given_team_name`: `team_name="Blue Herons"` gives `team_name="Blue Herons"`
  - `test_setup_route_passes_team_name` (in the perform or route test, whichever already covers body→`perform_setup`)
- [ ] **Step 2: Run, implement, and run again.**
- [ ] **Step 3: Commit** `feat(setup): team-server setup records the team name (hub role name by default)`

### Task 6: Discord: `!create_hunt` suggestion and `!set_team`

**Files:**
- Modify: `bot/cogs/puzzles.py` (`create_hunt` wrapper ~943, a new command after `set_login` ~3940), `docs/commands.md` (lines 50 and 81 style rows)
- Test: `tests/test_create_hunt_input.py`, `tests/test_command_gating.py:118` (add `("set_team", "admin")`), new tests in `tests/test_team_name.py` or a cog test file following `_hunt_cog()` in `test_create_hunt_input.py`

**Interfaces:**
- Consumes: `HuntJsonDb.latest_team_name`, the service kwargs, `TeamNameTooLong`
- Produces:
  - `!create_hunt` / `!h` wrapper passes `team_name=HuntJsonDb.latest_team_name(settings.id)` when `settings` is not None (saved as it is, per the spec).
  - `!set_team [name]`: admin only (`@is_admin()`), run in a hunt channel like `set_login`. It calls `update_hunt_settings(hunt, team_name=arg)` and then `notifier.refresh_info(ctx.guild, hunt)`.
  - Replies: with a name, `:white_check_mark: Team name for hunt {hunt.name} is now **{name}**`; with none, `:white_check_mark: Cleared the team name for hunt {hunt.name}`; on `TeamNameTooLong`, `:x: Team names can be at most 150 characters.`

- [ ] **Step 1: Write the failing tests**
  - `test_hunt_command_saves_suggested_team_name`: `latest_team_name` patched in `bot.cogs.puzzles` to return "QD" gives `service.create_hunt` awaited with `team_name="QD"`
  - `test_set_team_sets_and_refreshes_pin`, `test_set_team_no_arg_clears`, `test_set_team_too_long_refuses` (service raises, so the `:x:` reply is sent and `refresh_info` is not awaited)
  - the gating table entry
- [ ] **Step 2: Run, implement, and run again.** Also add the `!set_team` row to `docs/commands.md`.
- [ ] **Step 3: Commit** `feat(discord): !set_team, and !create_hunt saves the server's last team name`

### Task 7: Dashboard UI

**Files:**
- Modify: `frontend/src/types.ts` (`Guild.team_name_suggestion`, `HuntSummary.team_name`, `HuntDetail.hunt.team_name`, `CreateHuntPayload.team_name?`, settings patch type), `frontend/src/pages/HuntList.tsx` (`HuntCard`, `NewHuntModal`), `frontend/src/pages/HuntBoard.tsx` (~442 header), `frontend/src/components/AdminSettingsPanel.tsx`, `frontend/src/lib/setupForm.ts`, `frontend/src/pages/ServerSetup.tsx`, `docs/user-guide.md` (~1643–1655: the new field and `!set_team`)
- Test: `frontend/src/lib/setupForm.test.ts` (exists), plus `frontend/src/components/AdminSettingsPanel.labels.test.ts` if it covers the settings patch builder

**Interfaces:**
- Consumes: the Task 4/5 JSON
- Produces (UI):
  - **HuntCard**: when `team_name` is set, a dimmed line showing the team name above the `guild_name` line; otherwise nothing extra.
  - **Board header**: when `team_name` is set, `<Text c="dimmed">{team_name}</Text>` after the title; otherwise nothing.
  - **NewHuntModal**: a "Team name" TextInput next to Role. `chooseGuild` sets it to `g.team_name_suggestion ?? ""`, the same way it already resets the voice default. A trimmed non-empty value is sent as `team_name`.
  - **AdminSettingsPanel**: a "Team name" TextInput beside "Shared username". When it changes, `patch.team_name = value.trim() || null`.
  - **ServerSetup**: `SetupForm.teamName: string`, a TextInput whose placeholder is the selected hub role's name ("Blank uses the hub role's name"). `buildPayload` sends `team_name` only when the trimmed value is non-empty.

- [ ] **Step 1: Write the failing tests**
  - `buildPayload` with `teamName: "  Blue Herons "` gives `team_name: "Blue Herons"`; with `teamName: "  "` the key is absent
  - if the settings-patch logic is in a pure function, test that `""` gives `null` and that an unchanged value is absent; if it's inline in the component, extract nothing and say so in the review
- [ ] **Step 2: Run it, implement, run it again, then `npx tsc --noEmit`.**
- [ ] **Step 3: Commit** `feat(dashboard): team name on hunt list, board header, new-hunt form, Manage tab and setup`

### Task 8: Team line in the hunt pin (LAST)

**Gate:** Do this only after the hunt-sheet threads work has landed on local `staging`. Check `git log staging` for its pin commits. Then rebase this branch onto staging before starting, because both touch the welcome/pin builder.

**Files:**
- Modify: `bot/cogs/puzzles.py` `send_initial_hunt_channel_messages` (~4294, the login lines ~4324)
- Test: `tests/test_welcome_embeds.py`

**Interfaces:**
- Produces: the "Hunt" field gets a line `Team: {hunt.team_name}` placed **just before** the Login/Password line, only when `team_name` is truthy. `!set_team` and the settings PATCH already refresh the pin (Tasks 4/6).

- [ ] **Step 1: Write the failing tests**
  - `test_hunt_team_line_shown_before_login`: `team_name="QD"`, username/password set: the field value contains `"Team: QD\nLogin: "`
  - `test_hunt_team_line_omitted_when_unset`: `team_name=None` means `"Team:"` doesn't appear. Also set `team_name` in the `_hunt()` helper, because `make_hunt` gives a real HuntData, so it defaults to None, but be explicit.
  - The existing `test_every_welcome_fits_discords_embed_limits` should pass with `team_name="x"*150` added to `_hunt`
- [ ] **Step 2: Run, implement, and run again.**
- [ ] **Step 3: Full gate:** `timeout 180 pipenv run python -m pytest tests/ -q > /tmp/tn-full.log 2>&1` (the AGENTS.md command), `ruff check`, `basedpyright bot/`, frontend `vitest run` + `tsc --noEmit`.
- [ ] **Step 4: Commit** `feat(pin): hunt pin shows the team name`
