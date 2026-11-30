-- 071_matching.sql
-- Multiple answers, stage 4a: expected feeding-answer count per meta, and the
-- per-hunt Matching sheet tab (page + the two table ids).
--
-- Header completed after it was applied (review 2026-11-29); the SQL is unchanged.
--
-- NOT safe to re-run: each ALTER fails loudly on its existing columns. Each ALTER
-- adds its columns together, so a failure part-way leaves either tag_group done and
-- hunts not, or neither; run the hunts ALTER by hand and record the migration as
-- applied. The new columns are all defaulted (NULL, or confirmed = 1), so applying
-- them changes no behaviour until the code that reads them ships.
ALTER TABLE `tag_group`
  ADD COLUMN `expected_feeding_answers` INT NULL DEFAULT NULL,
  ADD COLUMN `expected_feeding_answers_confirmed` TINYINT(1) NOT NULL DEFAULT 1;

ALTER TABLE `hunts`
  ADD COLUMN `matching_sheet_page_id` INT(11) DEFAULT NULL,
  ADD COLUMN `matching_metas_table_id` INT(11) DEFAULT NULL,
  ADD COLUMN `matching_feeders_table_id` INT(11) DEFAULT NULL;
