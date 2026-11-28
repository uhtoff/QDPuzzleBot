# Changed Files

## Git status
Clean. `image-tools` == local `staging` == `origin/staging` @ 3fcea8a (2026-11-27).

## Commits (on staging, after 7a09d77)
- Docs: specs + plans for mark-up margin, image links in Discord, image overlay.
- Mark-up margin: markup_shape MARGIN, canvasMath MARKUP_MARGIN/normPoint margin, MarkupCanvas padded margin box + dark-mode/transparent fix.
- Image links: bot/utils/urls.image_link; bot/core/pin_images.py + Images embed; pin refresh helper in bot/web/actions.py (+ canvas delete); channel_relay.send_as(file, thread); POST /api/media/<id>/post with shared `_member_channel_gate`; frontend deepLink.ts, stripItems.ts, markupSnapshot.ts, postToDiscord.ts, PostToDiscordModal.tsx, HuntBoard/PuzzleDrawer/PuzzleImages/EvidencePanel/MarkupModal/MarkupCanvas wiring.

## Tests run
pytest 3718 passed; basedpyright 0; ruff clean; vitest 303; npm run build OK.

## Tests not run
No DOM/browser tests exist — UI and real Discord posting are unverified until the user's manual check.

## Current risks
- Webhook post skips attach_files / locked-thread checks (see open-questions).
- `multiple-answers` branch will conflict in bot/cogs/puzzles.py and bot/web/actions.py when it merges.
