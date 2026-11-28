# Puzzbot staging review — 28 November 2026

**Release recommendation.** Hold the Google account linking rollout until failed Drive permission cleanup can be retried and hunt deletion preserves the records needed for cleanup.

Reviewed staging at `48b0f0b` against the Nov 25 review tip `620c71a`. The delta spans 145 staging commits across the extension, multiple answers, team setup, dashboard and Discord image tools, and Google linking. Local `main` and the recorded `origin/main` were both at `5c29020`, with 14 staging commits ahead. See also the [Nov 27 review](2026-11-27-48-hour-commit-review.md).

## Release blockers

1. **High — A failed Drive revoke survives repeated unlink attempts.** Unlink deletes the Google account mapping and schedules permission cleanup. If Drive still fails after API retries, the permission record is retained, but another unlink skips cleanup because the account mapping is gone. A mocked run confirmed that repeated unlink schedules cleanup only once. An account can show as unlinked while its explicit writer permission remains. Give failed revocations a durable retry path and allow unlink to retry outstanding cleanup. [Unlink handler](../../bot/web/google_auth.py#L178) · [Revocation logic](../../bot/core/drive_sharing.py#L442)
2. **High — Deleting a hunt can erase the only record of its surviving Drive grants.** Hunt deletion logs a failed Drive folder deletion and proceeds. Deleting the hunt row then cascades to `drive_user_shares`. If the folder survives, its writer permissions can survive too, and cleanup loses the permission IDs. Retain those records until the file is confirmed gone or the permissions have been revoked. [Drive teardown](../../bot/core/puzzle_service.py#L4622) · [Hunt row deletion](../../bot/core/puzzle_service.py#L4690) · [Migration 069](../../migrations/069_google_account_links.sql#L40)

## Other findings

3. **Medium — A delayed Discord role removal can revoke access after the role has been restored.** The grant path accepts an existing share record. A delayed removal can then revoke that grant using the older event’s role snapshot. Running these handlers in that order with mocks confirmed the outcome. A subsequent dashboard load can repair the grant, but the member can lose named-cursor access in the meantime. Recheck current eligibility before revoking. [Role event handler](../../bot/core/drive_sharing.py#L498) · [Existing-share shortcut](../../bot/core/drive_sharing.py#L281)
4. **Medium — Some posted mini-puzzle image links show a false “image no longer on the dashboard” notice.** The API accepts an image attached directly to a mini and emits an image-only link. The dashboard validates image-only links against hunt evidence, so it rejects an image attached only to the mini. The backend test verifies the URL emitted to Discord. [Link generation](../../bot/web/api.py#L504) · [Backend test](../../tests/test_media_post_web.py#L294) · [Dashboard validation](../../frontend/src/lib/stripItems.ts#L29)
5. **Low — A rapid double-click can save the same overlay twice.** Save enters its loading state after asynchronous PNG encoding. Two clicks during encoding can each start an upload and attach a copy to the puzzle. Guard the save before encoding starts. [Overlay save handler](../../frontend/src/components/overlay/OverlayModal.tsx#L41)

## Earlier findings

The five Nov 25 findings have corresponding fixes in staging. The slash-answer issue remains in stage 1 under the previously recorded deferral. The tab-reuse fix is in staging source and landed after the signed Firefox 1.2.2 package. [Nov 27 findings and verdicts](2026-11-27-48-hour-commit-review.md)

## Verification at the reviewed commit

| Check | Result |
| --- | --- |
| Backend pytest | 3,834 passed, 2 warnings |
| Dashboard and extension Vitest | 484 and 325 passed |
| Ruff and dashboard TypeScript/production build | Passed |
| BasedPyright | Same 11 `pytz.UTC` diagnostics on the baseline and staging |
| Firefox packages | 1.2.1 and 1.2.2 passed archive integrity checks. Packaged sources matched the release commits and hashes matched the update manifest. 1.2.2 lint reported 0 errors and 2 warnings. |
| Migration status | 069 applied locally. The test ledger also contains the separate answers branch’s 066 and two older migrations absent from staging. |
| Git whitespace check | Four trailing blank lines in the Google linking changes |

Browser interaction, live Discord and Drive operations, and a clean staging-only migration rehearsal remain unverified.

## Verdicts (28 November 2026, checked against the code)

- **1 (failed revoke survives a second unlink): real, Medium.** `unlink_google` schedules the revoke only when a link row existed, so a second unlink does nothing. Rated Medium because hunt files stay anyone-with-link writable: the leftover named permission grants no extra access, but it breaks the privacy page's promise that unlinking revokes.
- **2 (hunt delete erases the share records): real, Medium.** A failed folder delete is logged and `HuntJsonDb.delete` then cascades `drive_user_shares`. Same rating reasoning as 1; the surviving folder is itself orphaned at that point.
- **3 (delayed role removal revokes a restored grant): real, Low–Medium.** Reachable: `on_member_update` awaits the access log (an audit-log read on team servers) before scheduling Drive work, so two events can schedule out of order, and the revoke trusts the older event's role snapshot. The next board poll re-shares.
- **4 (mini image links show a false notice): real in logic, latent.** No UI path gives a mini its own image; only a direct `POST /api/puzzles/<mini>/images` does. The mini's pinned Images field has the same flaw.
- **5 (double-click saves the overlay twice): real, Medium.** `setSaving(true)` runs after the PNG encode, and the 4× export makes that encode slow enough to invite a second click.
- **Release recommendation.** Google linking is inert until the three `google_oauth_*` web settings are filled in, so the hold means leaving those blank on live; it does not block promoting the code.
- **Verification.** Reproduced at `48b0f0b`: 3,834 backend, 484 dashboard and 325 extension tests pass; ruff clean. `pipenv run basedpyright bot/` (the CI form) reports 0 errors, not 11.

## Further findings from the second pass

Read-only unless marked; nothing was run in a browser, live Discord or live Drive.

1. **Medium — nothing reconciles Drive shares after the bot was offline.** Revocation is driven only by live member events, and every push restarts the bot. A role removal or departure in that window is never seen. A startup `sync_hunt_shares` over active hunts would close this and give findings 1 and 3 a retry path. [Sync](../../bot/core/drive_sharing.py#L403)
2. **Medium — choosing an overlay blend mode stops the editor shortcuts.** The blend control renders real radio inputs and `keyScope` treated every `<input>` as a text field, so undo, Delete and the layer keys did nothing and Esc asked to discard, until the canvas was clicked. [Key scope](../../frontend/src/lib/overlay/load.ts#L103)
3. **Medium/Low — the 4× overlay export can make Save fail.** One layer shrunk to 25% upscales the whole canvas 16× in pixels, which can pass the 25 MiB upload cap with no 1× fallback. Follows the spec as written. [Export scale](../../frontend/src/lib/overlay/output.ts#L27)
4. **Low — the post-share re-check reads only the member cache.** `_user_may_share` uses `guild.get_member`; the dashboard falls back to a REST fetch on an unchunked guild. A member visible to the dashboard but not cached would be shared then revoked on every poll. Not observed. [Re-check](../../bot/core/drive_sharing.py#L249)
5. **Low — a Drive 403 rate limit is cooled down as permanent.** Any 403 on share sets a 30-minute cooldown and is not retried; Drive reports some rate limits as 403. [Share failure handling](../../bot/core/drive_sharing.py#L302)
6. **Low — a second, different group type change runs without the new meta's puzzle lock.** The double-promote is fixed. [Type change](../../bot/web/actions.py#L1961)
7. **Low — a promote that fails after creating the meta can create a second on retry.** [Promote](../../bot/core/puzzle_service.py#L1642)
8. **Low — a non-string `text` in a mark payload returns a 500.** Reproduced by calling `parse_mark`; predates this range. [Mark shape](../../bot/core/markup_shape.py#L102)
9. **Low — a failed hub rebuild loses the congratulation; mark, unmark, mark repeats it.** [Completion](../../bot/core/multi_team.py#L262)
10. **Low — `!tidy_category` can report no divider just after creating one** if the channel event is slow. [Divider](../../bot/core/category_layout.py#L623)
11. **Low — overlay:** paste lands at the background's corner after undo-to-empty then redo; undo mid-drag floods the history; image bitmaps are never closed.
12. **Note — the privacy text does not say a linked email is visible to other editors in Drive's share dialog.** Who Drive shows that list to was not checked.

The overlay components (`OverlayEditor`, `OverlayModal`, the panels and picker) have no tests; only the pure helpers in `lib/overlay` do.

## Fixes (28 November 2026, on staging after `48b0f0b`)

Original findings: 1 fixed (unlinking again retries the revoke; `457912b`), 2 fixed without a schema change (hunt delete revokes the recorded permissions on any file it could not delete before the records cascade, and logs any it could not revoke; `9b1eb09`), 3 fixed (a role removal reads the member's current roles; `9b1eb09`), 5 fixed (`663b40b`). 4 is open: it needs the board to know a mini's own images, and no UI path reaches it.

Second pass: 1 fixed (startup reconcile, gated on the guild's member list being loaded; `051e2a9`), 2 fixed (`3a24d6e`), 4 and 5 fixed (`9b1eb09`), 8 fixed (`fd4aba7`), 9 fixed for the lost congratulation (a failed hub update takes the finish back so the retry is a fresh finish; `3583f4e`), 10 fixed (a "run it again" reply; `2cebbee`), 11 fixed for the paste position and undo mid-drag (`3b85d65`).

Left open: 3 (4× export size; follows the spec), 6 (the lock window is the one `convert_lock_ids` already documents), 7 (a half-done promote needs a recovery design), 11's unclosed bitmaps (closing them on unmount is unsafe under React's development double-mount), 12 (privacy wording), and mark/unmark/mark repeating the congratulation.

The two overlay component fixes and the Save guard are checked by type-check and reading only.

## Remaining five (28 November 2026, after the first push to test)

- **Original 4 (mini image links): fixed.** Each mini in the board payload carries its own image ids, and the image-only link check accepts them.
- **Second pass 3 (4× export too large to save): fixed as a fallback.** Save tries the sharp export, and if the upload is refused retries once at 1× and says so. The retry is on any upload failure, since the dashboard does not know the server's size limit. Copy and Download are unchanged.
- **Second pass 6 (type change without the new meta's lock): fixed.** After waiting, the route re-reads the group and, if it gained a meta or member, releases and takes the whole lock set again (three tries, then 409 `group_busy`).
- **Second pass 7 (half-done promote makes a second meta): fixed.** A promote first looks for a member already carrying the group's `target` edge and finishes with it.
- **Second pass 12 (privacy wording): fixed.** The policy now says a linked email is added to the sharing list of the hunt's folders or spreadsheets, where others who can open them may see it. Who Drive shows that list to was still not checked, so the wording is deliberately broad.

The last two: the overlay now frees its session's images when the editor closes, and an image that finishes loading after that is freed on arrival (`fe8f6ff`). Mark, unmark, mark repeating the congratulation is left as it is by decision (28 November 2026): posting once per team would leave a team that was marked by mistake with no congratulation when it really finishes.
