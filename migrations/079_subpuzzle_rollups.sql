-- 079_subpuzzle_rollups.sql
-- Stage 2a of the subpuzzle tag (docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md):
-- a roll-up table belongs to a group, never to a puzzle. The code reads and writes
-- `rollups` by tag_group_id only; this moves the old puzzle-keyed rows, tidies the hidden
-- groups 078 made, and brings each hidden group's name and status in step with its target.
--   1. a puzzle that is the target of both a hidden (Minimeta) group and a visible one: its
--      minis' `subpuzzle` tags move from the hidden group to the lowest-id visible group
--      (as get_by_attr picks). A mini has one `subpuzzle` tag (078 CHECK), so no key clash.
--      A hidden group with no target (target_puzzle_id 0 or NULL) is never matched: bare
--      visible groups have target 0 too.
--   2. every Minimeta group with no `subpuzzle` tag, or whose target puzzle does not exist,
--      is deleted: first its tags rows (explicitly, not trusting a foreign key that may be
--      missing on an old table), then the group. Any group-keyed rollups row goes with the
--      group (ON DELETE CASCADE on rollups.tag_group_id).
--   3. rollups: a puzzle-keyed row (tag_group_id NULL, target_puzzle_id set) is deleted when
--      its puzzle is the target of no group, or when the group it would move to already has
--      a row (that row is left untouched); every other puzzle-keyed row gets tag_group_id of
--      its puzzle's group (visible first, else hidden, lowest id) and target_puzzle_id NULL.
--   4. every Minimeta group takes its target puzzle's name, and 'solved' + the puzzle's
--      solve_time (which may be NULL) when the puzzle's `solved` column is set, else
--      'active' and NULL.
--
-- Safe to re-run, and it must be: on a push this runs while the previous code still serves
-- for a few seconds, and that code can create a fresh puzzle-keyed rollups row in that
-- window. Every statement is conditional on the state it changes, so a re-run moves such a
-- row. Re-running it is the repair when the CHECK below returns rows, with one exception:
-- a 'subpuzzle tag without target' row is NOT repaired by a re-run (statement 2 would remove
-- that mini's tag and hide the fault). Stop and report such a row.
--
-- PRE-FLIGHT (information only; run on test and live before the push, read every row):
--   a mini holding any tag other than `subpuzzle` (the migration does not touch these rows.
--   Rows here are not a reason to stop: such a mini keeps its old tag, and its clues keep
--   showing on the target's table under the mini's name) -- note any rows:
--     SELECT c.id, t.tag_group_id, t.edge_type FROM puzzles c JOIN tags t ON t.puzzle_id = c.id WHERE c.parent_puzzle_id IS NOT NULL AND t.edge_type <> 'subpuzzle';
--   both 078 CHECK queries (see 078_subpuzzle_tags.sql) -- expect no rows.
--   puzzle-keyed rollups rows (note the count; each moves, or is dropped if its group has a row):
--     SELECT COUNT(*) FROM rollups WHERE tag_group_id IS NULL AND target_puzzle_id IS NOT NULL;
--   the hidden groups statement 2 will remove (note them; run before the push, so a mixed-state
--   group, which statement 1 empties first, is not in this list):
--     SELECT g.id, g.target_puzzle_id FROM tag_group g LEFT JOIN puzzles p ON p.id = g.target_puzzle_id WHERE g.type = 'Minimeta' AND (p.id IS NULL OR NOT EXISTS (SELECT 1 FROM tags t WHERE t.tag_group_id = g.id AND t.edge_type = 'subpuzzle'));
--
-- CHECK (expect no rows after applying, and at any later time until the column is dropped):
--     SELECT 'rollup without group' AS problem, r.id AS ref_id, r.target_puzzle_id AS puzzle_id FROM rollups r WHERE r.tag_group_id IS NULL
--     UNION ALL
--     SELECT 'hidden and visible group', MIN(g.id), g.target_puzzle_id FROM tag_group g
--     WHERE g.target_puzzle_id > 0 GROUP BY g.target_puzzle_id
--     HAVING SUM(g.type = 'Minimeta') > 0 AND SUM(COALESCE(g.type, '') <> 'Minimeta') > 0
--     UNION ALL
--     SELECT 'hidden group out of step', g.id, g.target_puzzle_id FROM tag_group g JOIN puzzles p ON p.id = g.target_puzzle_id
--     WHERE g.type = 'Minimeta' AND (NOT (g.name <=> p.name) OR NOT (g.status <=> IF(p.solved, 'solved', 'active')) OR NOT (g.solve_time <=> IF(p.solved, p.solve_time, NULL)))
--     UNION ALL
--     SELECT 'subpuzzle tag without target', t.tag_group_id, t.puzzle_id FROM tags t JOIN tag_group g ON g.id = t.tag_group_id LEFT JOIN puzzles p ON p.id = g.target_puzzle_id
--     WHERE t.edge_type = 'subpuzzle' AND (g.target_puzzle_id IS NULL OR g.target_puzzle_id = 0 OR p.id IS NULL);
-- END CHECK
UPDATE `tags` t
JOIN `tag_group` h ON h.`id` = t.`tag_group_id` AND h.`type` = 'Minimeta' AND h.`target_puzzle_id` > 0
JOIN `tag_group` v ON v.`id` = (SELECT MIN(v2.`id`) FROM `tag_group` v2
                                WHERE v2.`target_puzzle_id` = h.`target_puzzle_id` AND COALESCE(v2.`type`, '') <> 'Minimeta')
SET t.`tag_group_id` = v.`id`
WHERE t.`edge_type` = 'subpuzzle';

DELETE t FROM `tags` t
JOIN `tag_group` g ON g.`id` = t.`tag_group_id`
LEFT JOIN `puzzles` p ON p.`id` = g.`target_puzzle_id`
WHERE g.`type` = 'Minimeta'
  AND (p.`id` IS NULL OR NOT EXISTS (SELECT 1 FROM (SELECT `tag_group_id`, `edge_type` FROM `tags`) x
                                     WHERE x.`tag_group_id` = g.`id` AND x.`edge_type` = 'subpuzzle'));

DELETE g FROM `tag_group` g
LEFT JOIN `puzzles` p ON p.`id` = g.`target_puzzle_id`
WHERE g.`type` = 'Minimeta'
  AND (p.`id` IS NULL OR NOT EXISTS (SELECT 1 FROM `tags` t WHERE t.`tag_group_id` = g.`id` AND t.`edge_type` = 'subpuzzle'));

DELETE r FROM `rollups` r
WHERE r.`tag_group_id` IS NULL AND r.`target_puzzle_id` IS NOT NULL
  AND (NOT EXISTS (SELECT 1 FROM `tag_group` g WHERE g.`target_puzzle_id` = r.`target_puzzle_id`)
       OR EXISTS (SELECT 1 FROM (SELECT `tag_group_id` FROM `rollups`) x
                  WHERE x.`tag_group_id` = (SELECT g.`id` FROM `tag_group` g WHERE g.`target_puzzle_id` = r.`target_puzzle_id`
                                            ORDER BY (COALESCE(g.`type`, '') = 'Minimeta'), g.`id` LIMIT 1)));

UPDATE `rollups` r
SET r.`tag_group_id` = (SELECT g.`id` FROM `tag_group` g WHERE g.`target_puzzle_id` = r.`target_puzzle_id`
                        ORDER BY (COALESCE(g.`type`, '') = 'Minimeta'), g.`id` LIMIT 1),
    r.`target_puzzle_id` = NULL
WHERE r.`tag_group_id` IS NULL AND r.`target_puzzle_id` IS NOT NULL;

UPDATE `tag_group` g
JOIN `puzzles` p ON p.`id` = g.`target_puzzle_id`
SET g.`name` = p.`name`,
    g.`status` = IF(p.`solved`, 'solved', 'active'),
    g.`solve_time` = IF(p.`solved`, p.`solve_time`, NULL)
WHERE g.`type` = 'Minimeta';
