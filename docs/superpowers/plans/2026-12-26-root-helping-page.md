# Root Helping page and Change role: implementation plan

**Goal:** change a hunt's team role from the dashboard or Discord; let root archive/delete any hunt.

**Spec:** `docs/superpowers/specs/2026-12-26-root-helping-page-design.md`. Executed inline, TDD.

## Global constraints

- `hunt_visible` does not change. Helping routes are separate, `root_required` (404 to others).
- Root responses carry no puzzle, group or category names: counts only.
- Root is never added to a role. An admin changing it is.
- A role with no human member is refused. `@everyone` and managed roles are refused.
- Changing an already-gated hunt never creates a role.
- Snowflakes cross the API as strings.

## Review focus

1. Old role keeps access to overflow or voice categories → all of `_hunt_categories` are re-gated.
2. Role deleted between listing and choosing → `role_not_found`.
3. Role holding only bots → `role_empty`.
4. A category edit fails → reported (count for root), role still saved.
5. Same role chosen again → `same_role`, nothing edited.

## Tasks

### 1. Service (`bot/core/puzzle_service.py`, `tests/test_regate_hunt.py`)

`gating_role_choices(guild) -> list[discord.Role]` (not default, not managed, highest first).
`regate_hunt(guild, hunt, *, role_id: int, actor=None) -> list[str]` (failed category names);
raises `RuntimeError` `role_not_found` / `role_not_allowed` / `same_role` / `role_empty`.
Saves `role_id`, schedules Drive share sync, writes `_gating_overwrites` on `_hunt_categories`.
Works on gated and ungated hunts.

### 2. `!set_hunt_role` (`bot/cogs/puzzles.py`, same test file)

A gated hunt: the named role must exist (`discord.utils.get`), then `regate_hunt(actor=ctx.author)`.
An ungated hunt: unchanged.

### 3. Routes (`bot/web/actions.py`, new `bot/web/helping.py`, `tests/test_helping_routes.py`)

Admin: `GET /api/hunts/<uid>/roles` → `{roles:[{id,name,members}]}`;
`POST /api/hunts/<uid>/role` also takes `{role_id}` → `regate_hunt` with the requester.

Extract from `actions.py`, used by both route sets, behaviour unchanged: `set_archived(hunt_obj,
guild_snowflake, archived, uid)`, `start_hub_archive(hunt_obj, guild, cog, confirm_name, uid)`,
`run_delete_hunt(hunt_obj, guild, cog) -> list`.

Root (`/api/root`): `GET hunts` → `{hunts:[{uid,name,server,role_name,puzzle_count,archived,
is_team_hunt}]}`; `GET hunts/<uid>/roles`; `POST hunts/<uid>/role {role_id}` →
`{ok,failed_count}`; `POST hunts/<uid>/archive {archived}`; `POST hunts/<uid>/archive-to-hub
{confirm_name}`; `DELETE hunts/<uid>` → `{ok,failed_count}`. Each change is posted with
`hub_channel.send(guild, …)` and audit-logged.

### 4. SPA (`frontend/src`)

`components/ChangeRoleModal.tsx` (role select with member counts), used by `GateHuntPanel`
("Change role" when gated) and `pages/Helping.tsx` (route `/root/hunts`, root menu item
**Helping**, table with Change role / Archive / Delete using `TypedConfirmModal`). Hooks in `api.ts`.
Browser test `e2e/helping.e2e.ts` against the mocked API.

### 5. Docs

`docs/user-guide.md` (Manage: Change role), `docs/commands.md` (`!set_hunt_role`),
`docs/PLANS.md` (note the slice built). Full checks, commit, push `staging`.
