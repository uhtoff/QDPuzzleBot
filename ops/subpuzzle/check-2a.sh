#!/usr/bin/env bash
# Stage 2a (subpuzzle tag) checks. Read-only: every statement here is a SELECT.
#
#   check-2a.sh pre   <database>              before a push  (hand-test check 1)
#   check-2a.sh post  <database>              after a push   (hand-test check 2)
#   check-2a.sh state <database> <puzzle id>  one puzzle: its groups, tags, minis, roll-up records
#
# Databases: puzzbot_new_test (test site), puzzbot_new (live). Run as root on the server
# (sudo -i). On the Plesk server root has no socket login to MariaDB, so when
# /etc/psa/.psa.shadow is readable the script logs in as Plesk's `admin` with it. Anywhere
# else, or to override, put the mysql client options in MYSQL_ARGS (and the password in
# MYSQL_PWD), e.g.  MYSQL_ARGS="-u someone" MYSQL_PWD=... ./check-2a.sh post puzzlebot_test
# The queries are the ones in docs/PLANS.md ("Stage 2a: to check on test") and in the headers of
# migrations/078_subpuzzle_tags.sql and migrations/079_subpuzzle_rollups.sql.
# Since migration 080 (stage 3b) the puzzles.parent_puzzle_id column is gone, so the checks
# that compared it with the tag are tag-only: a mini is a puzzle with a `subpuzzle` tag, and
# the 078 CHECK is "no puzzle holds more than one". To check a database that still has the
# column (before 080), use this script from the commit before 080.
# Given answers stage 2: a mini may be the target of a hidden group with no members (it
# holds its parent's given answers), so "no subpuzzle tag" skips a group whose target is
# itself a mini; the group's other checks (and 079's name/status/solve-time) still apply.
set -u
mode="${1:-}"; db="${2:-}"
if [ -z "$mode" ] || [ -z "$db" ]; then sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'; exit 2; fi
if [ -z "${MYSQL_ARGS:-}" ] && [ -r /etc/psa/.psa.shadow ]; then
  MYSQL_PWD="$(cat /etc/psa/.psa.shadow)"; export MYSQL_PWD; MYSQL_ARGS="-u admin"
fi
# shellcheck disable=SC2086
run() { mysql ${MYSQL_ARGS:-} --table "$db" -e "$1"; }
bad=0

# show <label> <must-be-empty: yes|no> <sql>
show() {
  local label="$1" must="$2" sql="$3" out err
  err=$(mktemp)
  # Only what mysql prints as a result counts as rows; its warnings go to stderr.
  if ! out=$(run "$sql" 2>"$err"); then
    echo "== $label"; echo "   QUERY FAILED: $(cat "$err")"; rm -f "$err"; bad=1; return
  fi
  rm -f "$err"
  if [ -z "$out" ]; then echo "== $label: no rows"; return; fi
  if [ "$must" = yes ]; then echo "== $label: ROWS FOUND (expected none)"; bad=1
  else echo "== $label: rows (allowed, note them)"; fi
  echo "$out"
}

CHECK_078="SELECT t.puzzle_id AS id, COUNT(*) AS subpuzzle_tags FROM tags t
WHERE t.edge_type = 'subpuzzle' GROUP BY t.puzzle_id HAVING COUNT(*) > 1;"

GROUP_CHECK_078="SELECT 'no subpuzzle tag' AS problem, g.id AS group_id, g.target_puzzle_id FROM tag_group g
WHERE g.type = 'Minimeta' AND NOT EXISTS (SELECT 1 FROM tags t WHERE t.tag_group_id = g.id AND t.edge_type = 'subpuzzle')
AND NOT EXISTS (SELECT 1 FROM tags mt WHERE mt.puzzle_id = g.target_puzzle_id AND mt.edge_type = 'subpuzzle')
UNION ALL
SELECT 'no target puzzle', g.id, g.target_puzzle_id FROM tag_group g LEFT JOIN puzzles p ON p.id = g.target_puzzle_id
WHERE g.type = 'Minimeta' AND p.id IS NULL
UNION ALL
SELECT 'no target tag', g.id, g.target_puzzle_id FROM tag_group g
WHERE g.type = 'Minimeta' AND NOT EXISTS (SELECT 1 FROM tags t WHERE t.tag_group_id = g.id AND t.puzzle_id = g.target_puzzle_id AND t.edge_type = 'target')
UNION ALL
SELECT 'more than one Minimeta group', MIN(g.id), g.target_puzzle_id FROM tag_group g
WHERE g.type = 'Minimeta' GROUP BY g.target_puzzle_id HAVING COUNT(*) > 1;"

CHECK_079="SELECT 'rollup without group' AS problem, r.id AS ref_id, r.target_puzzle_id AS puzzle_id FROM rollups r WHERE r.tag_group_id IS NULL
UNION ALL
SELECT 'hidden and visible group', MIN(g.id), g.target_puzzle_id FROM tag_group g
WHERE g.target_puzzle_id > 0 GROUP BY g.target_puzzle_id
HAVING SUM(g.type = 'Minimeta') > 0 AND SUM(COALESCE(g.type, '') <> 'Minimeta') > 0
UNION ALL
SELECT 'hidden group out of step', g.id, g.target_puzzle_id FROM tag_group g JOIN puzzles p ON p.id = g.target_puzzle_id
WHERE g.type = 'Minimeta' AND (NOT (g.name <=> p.name) OR NOT (g.status <=> IF(p.solved, 'solved', 'active')) OR NOT (g.solve_time <=> IF(p.solved, p.solve_time, NULL)))
UNION ALL
SELECT 'subpuzzle tag without target', t.tag_group_id, t.puzzle_id FROM tags t JOIN tag_group g ON g.id = t.tag_group_id LEFT JOIN puzzles p ON p.id = g.target_puzzle_id
WHERE t.edge_type = 'subpuzzle' AND (g.target_puzzle_id IS NULL OR g.target_puzzle_id = 0 OR p.id IS NULL);"

EXPECT_BELOW_MINIS="SELECT g.id AS group_id, g.name, g.expected_feeding_answers AS hand_set, SUM(GREATEST(m.expected_answers, 1)) AS minis_total
FROM tag_group g JOIN tags t ON t.tag_group_id = g.id AND t.edge_type = 'subpuzzle' JOIN puzzles m ON m.id = t.puzzle_id
WHERE COALESCE(g.type, '') <> 'Minimeta' AND g.expected_feeding_answers IS NOT NULL
GROUP BY g.id, g.name, g.expected_feeding_answers
HAVING g.expected_feeding_answers < SUM(GREATEST(m.expected_answers, 1));"

case "$mode" in
pre)
  echo "Stage 2a pre-flight on $db (before the push)"
  show "(a) minis holding a second tag" no \
    "SELECT c.id, c.name, t.tag_group_id, t.edge_type FROM puzzles c JOIN tags t ON t.puzzle_id = c.id WHERE t.edge_type <> 'subpuzzle' AND EXISTS (SELECT 1 FROM tags st WHERE st.puzzle_id = c.id AND st.edge_type = 'subpuzzle');"
  show "(b1) 078 CHECK: a puzzle with more than one subpuzzle tag" yes "$CHECK_078"
  show "(b2) 078 GROUP CHECK: a hidden group in a bad state" yes "$GROUP_CHECK_078"
  show "(c) old puzzle-keyed roll-up records (a count: note it)" no \
    "SELECT COUNT(*) AS puzzle_keyed_rollups FROM rollups WHERE tag_group_id IS NULL AND target_puzzle_id IS NOT NULL;"
  show "(d) empty hidden groups the migration will remove" no \
    "SELECT g.id, g.name, g.target_puzzle_id FROM tag_group g LEFT JOIN puzzles p ON p.id = g.target_puzzle_id WHERE g.type = 'Minimeta' AND (p.id IS NULL OR NOT EXISTS (SELECT 1 FROM tags t WHERE t.tag_group_id = g.id AND t.edge_type = 'subpuzzle'));"
  show "(e) stage 2b: a hand-set Expect already below its minis' total (note it; not rewritten by a push)" no "$EXPECT_BELOW_MINIS"
  show "for the record: minis, parents, hidden groups" no \
    "SELECT (SELECT COUNT(*) FROM tags WHERE edge_type = 'subpuzzle') AS minis, (SELECT COUNT(DISTINCT g.target_puzzle_id) FROM tags t JOIN tag_group g ON g.id = t.tag_group_id WHERE t.edge_type = 'subpuzzle') AS parents, (SELECT COUNT(*) FROM tag_group WHERE type = 'Minimeta') AS hidden_groups;"
  echo
  if [ $bad -eq 0 ]; then echo "RESULT: clear to push. Rows under (a), (d) and (e) are for noting, not a reason to stop."
  else echo "RESULT: STOP. (b1) or (b2) returned rows, or a query failed. Do not push; report the rows."; fi
  ;;
post)
  echo "Stage 2a checks on $db (after the push)"
  show "078 CHECK: a puzzle with more than one subpuzzle tag" yes "$CHECK_078"
  show "078 GROUP CHECK: a hidden group in a bad state" yes "$GROUP_CHECK_078"
  show "079 CHECK: roll-up records and hidden groups" yes "$CHECK_079"
  show "stage 2b: a hand-set Expect below its minis' total (note it)" no "$EXPECT_BELOW_MINIS"
  show "for the record: minis, parents, hidden groups, roll-up records" no \
    "SELECT (SELECT COUNT(*) FROM tags WHERE edge_type = 'subpuzzle') AS minis, (SELECT COUNT(DISTINCT g.target_puzzle_id) FROM tags t JOIN tag_group g ON g.id = t.tag_group_id WHERE t.edge_type = 'subpuzzle') AS parents, (SELECT COUNT(*) FROM tag_group WHERE type = 'Minimeta') AS hidden_groups, (SELECT COUNT(*) FROM rollups) AS rollups;"
  echo
  if [ $bad -eq 0 ]; then echo "RESULT: all three checks are empty."
  else
    echo "RESULT: ROWS FOUND."
    echo " - EVERY parent listed as 'rollup without group', straight after a push: the migration has"
    echo "   probably not run yet (the deploy takes a minute). Wait, run this check again, and only"
    echo "   go on if rows remain."
    echo " - A row reading 'subpuzzle tag without target': STOP and report it. Do NOT re-run the migration."
    echo " - Any other 079 CHECK row: from the site's checkout run"
    echo "     MYSQL_PWD=\"\$(cat /etc/psa/.psa.shadow)\" mysql -u admin $db < migrations/079_subpuzzle_rollups.sql"
    echo "   (safe to run again), then run this check again. If rows remain, stop and report."
    echo " - A 078 CHECK row: stop and report it."
  fi
  ;;
state)
  pid="${3:-}"
  case "$pid" in ''|*[!0-9]*) echo "state needs a numeric puzzle id"; exit 2;; esac
  echo "Puzzle $pid on $db"
  show "the puzzle" no "SELECT id, name, solved, solve_time, puzzle_type FROM puzzles WHERE id = $pid;"
  show "its parent, if it is a mini (from its subpuzzle tag)" no \
    "SELECT p.id, p.name, g.id AS via_group, COALESCE(g.type, '(none)') AS group_type FROM tags t JOIN tag_group g ON g.id = t.tag_group_id JOIN puzzles p ON p.id = g.target_puzzle_id WHERE t.puzzle_id = $pid AND t.edge_type = 'subpuzzle';"
  show "groups it is the target of (type Minimeta = hidden)" no \
    "SELECT id, name, COALESCE(type, '(none)') AS type, status, solve_time, group_code FROM tag_group WHERE target_puzzle_id = $pid;"
  show "its own tags" no \
    "SELECT t.tag_group_id, g.name AS group_name, COALESCE(g.type, '(none)') AS group_type, t.edge_type FROM tags t JOIN tag_group g ON g.id = t.tag_group_id WHERE t.puzzle_id = $pid ORDER BY t.tag_group_id;"
  show "its minis" no \
    "SELECT c.id, c.name, c.solved, t.tag_group_id AS in_group FROM tags t JOIN tag_group g ON g.id = t.tag_group_id JOIN puzzles c ON c.id = t.puzzle_id WHERE t.edge_type = 'subpuzzle' AND g.target_puzzle_id = $pid ORDER BY c.id;"
  show "roll-up records of the groups it is the target of" no \
    "SELECT r.id, r.tag_group_id, r.target_puzzle_id, r.last_ok, r.last_error, r.updated_at FROM rollups r JOIN tag_group g ON g.id = r.tag_group_id WHERE g.target_puzzle_id = $pid;"
  ;;
*) echo "unknown mode '$mode' (use pre, post or state)"; exit 2;;
esac
exit $bad
