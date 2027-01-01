-- tag_group.url -- the page on the hunt site that is a group's own (a round's
--   page), apart from its target puzzle's link. NULL means the group has none.
--
-- Written only by TagGroupJsonDb.set_url.
--
-- NULL is right for every existing row: no group has had a link of its own.
-- Additive: code that does not know the column still runs.
--
-- Not re-runnable: a second apply fails loudly on the existing column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SELECT column_name FROM information_schema.columns
--   WHERE table_schema = DATABASE() AND table_name = 'tag_group'
--     AND column_name = 'url';
-- POST-CHECK (after the deploy has finished): the query runs, and gives 0 until
-- somebody links a page to a group.
--   SELECT COUNT(*) FROM tag_group WHERE url IS NOT NULL;

ALTER TABLE `tag_group`
  ADD COLUMN `url` VARCHAR(512) NULL DEFAULT NULL;
