"""get_page_key_rows against the real schema (LIVE puzzlebot_test)."""
import asyncio

from bot.store import mydb
from bot.web import data

GUILD_SNOW = 990000000000000062


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _puzzle(hunt, name, url):
    return _exec("INSERT INTO puzzles (name, hunt_id, url, google_sheet_id, google_page_id) "
                 "VALUES (%s,%s,%s,%s,%s)",
                 (name, hunt, url, "", "500"))


def test_get_page_key_rows_against_the_real_schema():
    assert asyncio.run(data.get_page_key_rows([])) == ([], [])
    guild = _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)",
                  (GUILD_SNOW, "t2 page keys"))
    try:
        hunt = _exec("INSERT INTO hunts (name, guild_id, archived, google_sheet_id, solved_sheet_id) "
                     "VALUES (%s,%s,0,%s,%s)", ("t2 keys", guild, "T2KEYS", "T2KEYSSOLVED"))
        p1 = _puzzle(hunt, "one", "https://k.ex/one")
        p2 = _puzzle(hunt, "two", "https://k.ex/two")
        mini = _puzzle(hunt, "mini", "https://k.ex/mini")
        g = _exec("INSERT INTO tag_group (hunt_id, target_puzzle_id) VALUES (%s, %s)", (hunt, p1))
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s,%s,%s)", (g, p1, "target"))
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s,%s,%s)", (g, p2, "feeds"))
        hidden = _exec("INSERT INTO tag_group (hunt_id, target_puzzle_id, type) VALUES (%s, %s, 'Minimeta')",
                       (hunt, p1))
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s,%s,%s)", (hidden, mini, "subpuzzle"))
        mydb.commit()

        puzzles, tags = asyncio.run(data.get_page_key_rows([{
            "id": hunt, "google_sheet_id": "T2KEYS", "solved_sheet_id": "T2KEYSSOLVED"}]))
        assert {r["id"] for r in puzzles} == {p1, p2}
        assert mini not in {r["id"] for r in puzzles}
        assert all(set(r) == {"id", "hunt_id", "name", "url", "solved", "sheet_url"}
                   for r in puzzles)
        assert all(r["solved"] is False and r["hunt_id"] == hunt for r in puzzles)
        assert all(r["sheet_url"] for r in puzzles)
        assert {(r["puzzle_id"], r["group_id"]) for r in tags} == {(p1, g), (p2, g)}
        assert all(r["target_puzzle_id"] == p1 and r["hunt_id"] == hunt for r in tags)
        assert {(r["puzzle_id"], r["edge_type"]) for r in tags} == {(p1, "target"), (p2, "feeds")}
        assert data.target_kinds(tags) == {p1: "meta"}
        empty = _exec("INSERT INTO tag_group (hunt_id, name, url) VALUES (%s, 'Empty', 'https://k.ex/r')",
                      (hunt,))
        _exec("UPDATE puzzles SET solved = 1 WHERE id = %s", (p1,))
        mydb.commit()
        assert asyncio.run(data.get_link_groups([])) == []
        groups = asyncio.run(data.get_link_groups([hunt]))
        assert groups == [
            {"id": g, "hunt_id": hunt, "name": "", "url": "", "target_puzzle_id": p1, "solved": True},
            {"id": empty, "hunt_id": hunt, "name": "Empty", "url": "https://k.ex/r",
             "target_puzzle_id": None, "solved": False}]
        assert [x["solved"] for x in groups] == [True, False] and groups[0]["solved"] is True
        found = asyncio.run(data.find_group_by_id(empty))
        assert (found["group"]["name"], found["hunt"]["id"]) == ("Empty", hunt)
        assert asyncio.run(data.find_group_by_id(hidden)) is None
        assert all(set(r) == {"puzzle_id", "group_id", "hunt_id", "name", "target_puzzle_id",
                               "edge_type", "group_type"}
                   for r in tags)
    finally:
        _exec("DELETE FROM tags WHERE tag_group_id IN (SELECT id FROM tag_group WHERE hunt_id IN "
              "(SELECT id FROM hunts WHERE guild_id = %s))", (guild,))
        _exec("DELETE FROM tag_group WHERE hunt_id IN (SELECT id FROM hunts WHERE guild_id = %s)", (guild,))
        _exec("DELETE FROM puzzles WHERE hunt_id IN (SELECT id FROM hunts WHERE guild_id = %s)", (guild,))
        _exec("DELETE FROM hunts WHERE guild_id = %s", (guild,))
        _exec("DELETE FROM guilds WHERE id = %s", (guild,))
        mydb.commit()
