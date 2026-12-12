-- 078_subpuzzle_tags.sql
-- Stage 1 of the subpuzzle tag (docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md):
-- every mini puzzle gets a `subpuzzle` tag into its parent's group, and every parent
-- puzzle gets a hidden `Minimeta` group, unless it is already some group's target (then
-- its existing group is used). parent_puzzle_id is left in place and still written.
--   1. a tag_group of type Minimeta per parent that is not already a target, named after
--      the parent, in its hunt, status/solve_time following the parent's. category_id is
--      NULL: a hidden group has no home (the column is UNIQUE, and many NULLs are allowed;
--      the parent's own channel id is not safe, since a visible group promoted in place
--      holds that value). It gets one only when it is promoted.
--   2. a `target` tag for each Minimeta group's target.
--   3. a `subpuzzle` tag per mini into its parent's group.
-- group_code stays NULL (many NULLs are allowed); a code is minted at promotion, stage 2.
-- The puzzle-keyed rollups rows are re-pointed in stage 2's migration, not here.
--
-- Safe to re-run: statement 1 skips a parent that already has a group, statements 2 and 3
-- are INSERT IGNORE on the tags key. A re-run also picks up a mini added since.
--
-- PRE-FLIGHT (information only; run on test and live before the push, read every row):
--   a mini that itself has minis (the model forbids it; stop and ask) -- expect no rows:
--     SELECT c.id FROM puzzles c JOIN puzzles gc ON gc.parent_puzzle_id = c.id WHERE c.parent_puzzle_id IS NOT NULL;
--   a mini that already has a tag (it will end with two; stop and ask) -- expect no rows:
--     SELECT c.id, t.tag_group_id, t.edge_type FROM puzzles c JOIN tags t ON t.puzzle_id = c.id WHERE c.parent_puzzle_id IS NOT NULL;
--   a parent that is already a target (allowed: it keeps its group; note the count):
--     SELECT DISTINCT p.id FROM puzzles p JOIN puzzles c ON c.parent_puzzle_id = p.id JOIN tag_group g ON g.target_puzzle_id = p.id;
--
-- CHECK (expect no rows after applying, and at any later time until the column is dropped):
--     SELECT c.id FROM puzzles c
--     LEFT JOIN tags t ON t.puzzle_id = c.id AND t.edge_type = 'subpuzzle'
--     LEFT JOIN tag_group g ON g.id = t.tag_group_id
--     GROUP BY c.id, c.parent_puzzle_id
--     HAVING (c.parent_puzzle_id IS NOT NULL AND (COUNT(t.puzzle_id) <> 1 OR MAX(g.target_puzzle_id) <> c.parent_puzzle_id))
--         OR (c.parent_puzzle_id IS NULL AND COUNT(t.puzzle_id) > 0);
-- END CHECK
INSERT INTO `tag_group` (`name`, `hunt_id`, `target_puzzle_id`, `type`, `category_id`, `status`, `solve_time`)
SELECT p.`name`, p.`hunt_id`, p.`id`, 'Minimeta', NULL,
       CASE WHEN p.`solve_time` IS NULL THEN 'active' ELSE 'solved' END, p.`solve_time`
FROM `puzzles` p
WHERE EXISTS (SELECT 1 FROM `puzzles` c WHERE c.`parent_puzzle_id` = p.`id`)
  AND NOT EXISTS (SELECT 1 FROM (SELECT `target_puzzle_id` FROM `tag_group`) g WHERE g.`target_puzzle_id` = p.`id`);

INSERT IGNORE INTO `tags` (`tag_group_id`, `puzzle_id`, `edge_type`)
SELECT g.`id`, g.`target_puzzle_id`, 'target' FROM `tag_group` g WHERE g.`type` = 'Minimeta';

INSERT IGNORE INTO `tags` (`tag_group_id`, `puzzle_id`, `edge_type`)
SELECT (SELECT MIN(g.`id`) FROM `tag_group` g WHERE g.`target_puzzle_id` = c.`parent_puzzle_id`),
       c.`id`, 'subpuzzle'
FROM `puzzles` c WHERE c.`parent_puzzle_id` IS NOT NULL;
