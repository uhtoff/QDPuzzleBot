# Current Spec — image captions (2026-11-28)

## Goal
A caption (Discord markdown) on a PICTURE (`media` row), shown in the drawer, the markup
view and the Discord pinned info message.

## Decisions (user-approved)
1. Drawer: thumbnails stay 64px; a thumbnail whose picture has a caption shows a small
   caption icon, full caption on hover (tooltip).
2. Editing: in the markup view's header (MarkupModal `title`): caption rendered with
   DiscordMarkdown, pencil to edit (Textarea; Enter saves, Shift+Enter newline, Esc
   cancels, tick saves). Works from all three MarkupModal openers (PuzzleImages,
   EvidencePanel, HuntBoard board link). Anyone who can mark up can edit (same gate as
   markup: `_media_ctx`, not organiser-gated; archived hunt read-only).
3. Pinned message (`bot/core/pin_images.py`): a puzzle's OWN image line uses the caption
   (`Image: <caption>`, cleaned/escaped/trimmed by `_clean_note`); evidence keeps its note.
4. Post to Discord from the markup view pre-fills the message text with the caption.

## Backend
- Migration 068 `media.caption` TEXT NULL (066 is taken twice: multiple-answers AND pr-4 —
  tell the user; 067 is live).
- MediaData.caption; MediaDb.update_caption(id, caption) and captions(ids) -> {id: caption};
  a lookup of puzzle ids using a media id (puzzle_images.media_id + evidence
  source_puzzle_id) for pin refresh.
- `GET /api/media/<id>/info` -> {id, caption}; `PATCH /api/media/<id>` {caption} (str,
  <= 1000 chars, trimmed; "" clears to NULL) -> refresh pins of puzzles using it,
  _notify_board, _audit.
- `GET /api/puzzles/<id>/images` items gain `caption`.

## Frontend
- types: PuzzleImage.caption; hooks useMediaInfo / useUpdateCaption (invalidate
  ["media-info", id] and ["puzzle-images"]).
- MarkupModal title -> CaptionHeader; PuzzleImages SortableThumb caption icon + tooltip;
  MarkupCanvas post dialog default text = caption.

## Not in scope
Evidence thumbnails' tooltip stays the evidence note. Image-overlay worktree (unmerged)
touches PuzzleImages/PuzzleDrawer/MarkupCanvas lightly — resolve at its merge.
