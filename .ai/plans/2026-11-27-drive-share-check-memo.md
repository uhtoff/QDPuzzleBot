# Plan: in-process memo for the dashboard Drive-share check

Status: pencilled in, 2026-11-27. **Blocked on PR #4** (Lexi, `feat/google-account-linking`,
head 999be59 at time of writing) landing on `staging`. Re-read `bot/core/drive_sharing.py`
and `bot/web/api.py` from the merged version before starting — names below are from PR #4
and may move in review.

## Problem

`_maybe_schedule_hunt_share` (`bot/web/api.py`) runs on every `hunt_detail` and
`puzzle_by_sheet` request. `useHunt` refetches `hunt_detail` every 30s
(`frontend/src/api.ts`, `refetchInterval: 30_000`) plus on every mutation / board push.
Each call costs two DB queries (`data.get_user_google_link`, `data.get_user_shared_files`),
and while a share is failing it also spawns a fresh background task per poll that only
then hits the cooldown check (review finding 9).

## Approach

Server-side, in-process memo owned by `drive_sharing` (it already owns every path that
changes sharing state, and already keeps in-process state: `_failed_cooldowns`).

1. **Memo** in `drive_sharing`: `_share_check_memo: dict[(user_id, hunt_id), (email | None,
   frozenset[file_id], expires_at)]`, TTL ~10 min.
   - `email=None` records "user not linked" so unlinked users cost zero DB after first load.
   - Expose `is_known_shared(user_id, hunt_id, targets) -> bool | None` and
     `remember_shared(...)` / `remember_unlinked(...)`.
2. **`_maybe_schedule_hunt_share`** consults the memo first; on a hit returns with no DB.
   On a miss, does the existing two queries, then records the outcome. If everything is
   shared, memo it; if not, **check `_is_cooled_down` for the missing targets before
   scheduling**, and do not spawn when all are cooled down.
3. **Invalidation** — clear the relevant entries in every state-changing path:
   - Google link / re-link / unlink (`google_auth.callback_google`, `unlink_google`) →
     clear all entries for the user.
   - `revoke_user_active_shares`, `on_member_remove`, `on_member_roles_changed` → user.
   - `preshare_hunt`, `set_sheet_mode` / `forget_file`, hunt target changes → hunt (or
     file → every entry containing it).
   - Successful `_ensure_file_shared` may populate rather than clear.
4. TTL bounds staleness for anything missed (e.g. a share removed in the Drive UI — finding 7).

## Constraints / notes

- Per-process only; correct while the web app runs as one process alongside the bot.
  Revisit if it ever runs multi-worker.
- No frontend change; the extension's `puzzle_by_sheet` path benefits automatically.
- Not in scope: lengthening the 30s board poll (separate question — board push exists).

## Tests

- Memo hit → no DB calls (patch `bot.web.api.data.get_user_google_link` /
  `get_user_shared_files`, assert not awaited) — use two hunts/users so a wrong key fails.
- Unlinked user memoised → second call makes no DB call.
- Each invalidation path clears the entry (link, unlink, role removal, `forget_file`).
- TTL expiry → DB consulted again.
- All missing targets cooled down → `schedule_ensure_user_hunt_shared` not called.
- Mutation-check the key and the invalidation hooks.
