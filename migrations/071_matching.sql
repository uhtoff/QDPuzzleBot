-- Multiple answers, stage 4a: expected feeding-answer count per meta, and the
-- per-hunt Matching sheet tab (page + the two table ids).
ALTER TABLE `tag_group`
  ADD COLUMN `expected_feeding_answers` INT NULL DEFAULT NULL,
  ADD COLUMN `expected_feeding_answers_confirmed` TINYINT(1) NOT NULL DEFAULT 1;

ALTER TABLE `hunts`
  ADD COLUMN `matching_sheet_page_id` INT(11) DEFAULT NULL,
  ADD COLUMN `matching_metas_table_id` INT(11) DEFAULT NULL,
  ADD COLUMN `matching_feeders_table_id` INT(11) DEFAULT NULL;
