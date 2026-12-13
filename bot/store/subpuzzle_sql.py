"""The only SQL spellings of "is a mini" and "a mini's parent".

A mini is a puzzle carrying a `subpuzzle` row in `tags`; its parent is the target
puzzle of the group that row points at. Every query that needs either fact builds
it from these two functions, so the rule lives in one place and not in the
`puzzles.parent_puzzle_id` column (kept only until stage 3).
"""


def is_mini_sql(alias: str) -> str:
    """A boolean SQL expression: the puzzle `alias` is a mini."""
    return (f"EXISTS (SELECT 1 FROM tags st WHERE st.puzzle_id = {alias}.id "
            "AND st.edge_type = 'subpuzzle')")


def mini_parent_sql(alias: str) -> str:
    """A scalar SQL subquery: the id of puzzle `alias`'s parent, NULL if not a mini."""
    return ("(SELECT sg.target_puzzle_id FROM tags st JOIN tag_group sg ON sg.id = st.tag_group_id "
            f"WHERE st.puzzle_id = {alias}.id AND st.edge_type = 'subpuzzle' "
            "ORDER BY st.tag_group_id LIMIT 1)")
