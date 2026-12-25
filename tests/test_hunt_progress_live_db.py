"""The hunt list's per-hunt solved count and dates against the real schema (LIVE puzzlebot_test)."""
import asyncio

from bot.store import mydb
from bot.web import data

GUILD_SNOW = 990000000000000087


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _hunt(guild, name, start=None, end=None):
    return _exec("INSERT INTO hunts (name, guild_id, archived, google_sheet_id, solved_sheet_id, "
                 "start_timestamp, end_timestamp) VALUES (%s,%s,0,%s,%s,%s,%s)",
                 (name, guild, f"{name}-S", f"{name}-SS", start, end))


def _puzzle(hunt, name, solved):
    return _exec("INSERT INTO puzzles (name, hunt_id, url, google_sheet_id, google_page_id, solved) "
                 "VALUES (%s,%s,%s,%s,%s,%s)", (name, hunt, "", "", "500", solved))


def test_hunt_progress_counts_each_hunts_own_top_level_puzzles():
    assert asyncio.run(data.get_hunt_progress([])) == {}
    guild = _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)",
                  (GUILD_SNOW, "t progress"))
    try:
        # Two hunts with different numbers, so a count landing on the wrong hunt shows.
        big = _hunt(guild, "t progress big", start=1_800_000_000, end=1_800_172_800)
        small = _hunt(guild, "t progress small")
        empty = _hunt(guild, "t progress empty")
        parent = _puzzle(big, "parent", 0)
        for i in range(3):
            _puzzle(big, f"solved {i}", 1)
        _puzzle(big, "open", 0)
        # Two minis of the parent, one solved: neither counts, as on the board.
        minis = _exec("INSERT INTO tag_group (hunt_id, target_puzzle_id, type) VALUES (%s, %s, 'Minimeta')",
                      (big, parent))
        for name, solved in (("mini a", 1), ("mini b", 0)):
            mini = _puzzle(big, name, solved)
            _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s,%s,%s)",
                  (minis, mini, "subpuzzle"))
        _puzzle(small, "only", 1)
        mydb.commit()

        progress = asyncio.run(data.get_hunt_progress([big, small, empty]))
        assert progress == {big: (3, 5), small: (1, 1)}
        assert all(type(n) is int for pair in progress.values() for n in pair)
        # Asked about one hunt, it answers for that hunt alone.
        assert asyncio.run(data.get_hunt_progress([small])) == {small: (1, 1)}

        rows = {r["id"]: r for r in asyncio.run(data.get_all_hunts())}
        assert (rows[big]["start_timestamp"], rows[big]["end_timestamp"]) == (1_800_000_000, 1_800_172_800)
        assert (rows[small]["start_timestamp"], rows[small]["end_timestamp"]) == (None, None)
    finally:
        _exec("DELETE FROM tags WHERE tag_group_id IN (SELECT id FROM tag_group WHERE hunt_id IN "
              "(SELECT id FROM hunts WHERE guild_id = %s))", (guild,))
        _exec("DELETE FROM tag_group WHERE hunt_id IN (SELECT id FROM hunts WHERE guild_id = %s)", (guild,))
        _exec("DELETE FROM puzzles WHERE hunt_id IN (SELECT id FROM hunts WHERE guild_id = %s)", (guild,))
        _exec("DELETE FROM hunts WHERE guild_id = %s", (guild,))
        _exec("DELETE FROM guilds WHERE id = %s", (guild,))
        mydb.commit()
