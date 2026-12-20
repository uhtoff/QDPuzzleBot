-- 084_evidence_used.sql
-- Evidence for jigsaws (docs/superpowers/specs/2026-12-19-evidence-jigsaw-design.md).
--
-- evidence_items.used -- whether this piece of evidence has been marked as used.
--   NULL (the default, every existing row) = follow the default: nobody has said.
--   1 = marked used.
--   0 = marked not used.
-- NULL and 0 are different on purpose: 0 is an explicit "not used" that a default
-- must not override, NULL is "no one has decided".
--
-- Re-runnable only in the sense that a second apply fails loudly on the duplicate
-- column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SHOW COLUMNS FROM evidence_items LIKE 'used';
-- POST-CHECK (after the deploy has finished): expect 0 until someone marks one.
--   SELECT COUNT(*) FROM evidence_items WHERE used IS NOT NULL;

ALTER TABLE `evidence_items`
  ADD COLUMN `used` TINYINT(1) NULL DEFAULT NULL AFTER `media_id`;
