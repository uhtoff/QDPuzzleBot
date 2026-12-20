-- 085_markup_piece_media.sql
-- Jigsaw pieces (docs/superpowers/specs/2026-12-20-jigsaw-boards-design.md).
--
-- media_markup.piece_media_id -- the source image a piece mark points at.
--   Set only for kind = 'piece'; NULL for every other mark (and every existing row).
--   ON DELETE CASCADE: a piece without its image is meaningless. The media sweep
--   never deletes a referenced source (get_orphaned / delete_if_still_orphaned
--   both count this column), so the cascade only fires when the hunt goes.
--
-- Re-runnable only in the sense that a second apply fails loudly on the duplicate
-- column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SHOW COLUMNS FROM media_markup LIKE 'piece_media_id';
-- POST-CHECK (after the deploy has finished): expect 0 until a piece is made.
--   SELECT COUNT(*) FROM media_markup WHERE piece_media_id IS NOT NULL;

ALTER TABLE `media_markup`
  ADD COLUMN `piece_media_id` INT(11) NULL DEFAULT NULL AFTER `media_id`,
  ADD KEY `idx_media_markup_piece_media` (`piece_media_id`),
  ADD CONSTRAINT `MediaMarkupPieceMediaID` FOREIGN KEY (`piece_media_id`)
      REFERENCES `media` (`id`) ON DELETE CASCADE ON UPDATE CASCADE;
