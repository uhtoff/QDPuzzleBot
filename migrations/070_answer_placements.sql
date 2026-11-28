CREATE TABLE IF NOT EXISTS `answer_placements` (
  `answer_id` INT NOT NULL,
  `tag_group_id` INT NOT NULL,
  `confirmed` TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`answer_id`, `tag_group_id`),
  KEY `answer_placements_group` (`tag_group_id`),
  CONSTRAINT `answer_placements_answer_fk` FOREIGN KEY (`answer_id`) REFERENCES `puzzle_answers` (`id`) ON DELETE CASCADE,
  CONSTRAINT `answer_placements_group_fk` FOREIGN KEY (`tag_group_id`) REFERENCES `tag_group` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

ALTER TABLE `puzzles` ADD COLUMN `no_meta` TINYINT(1) NOT NULL DEFAULT 0;

-- Today's behaviour preserved: every answer is placed on every eligible feeds target.
INSERT IGNORE INTO `answer_placements` (`answer_id`, `tag_group_id`)
SELECT a.id, t.tag_group_id
FROM puzzle_answers a
JOIN tags t ON t.puzzle_id = a.puzzle_id AND t.edge_type = 'feeds'
JOIN tag_group g ON g.id = t.tag_group_id AND g.target_puzzle_id > 0;
