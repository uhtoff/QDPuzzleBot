"""The web reads find a mini and its parent from the hidden `subpuzzle` tag.

LIVE MySQL (puzzlebot_test). Fixture: P (parent) with hidden group GP, minis C1 and C2,
ordinary puzzle L. By default `parent_puzzle_id` is NULL on the minis (tag only); the
`with_column` fixture also sets it, as on live. Rows are deleted in `finally`.
"""

import asyncio
import itertools
import time

from bot.store import mydb
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE, SUBPUZZLE_EDGE
from bot.web import data, unread
from tests.conftest import live_hunt_id

_channels = itertools.count(9_300_000_000_000 + int(time.time()) % 1_000_000 * 1000)


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    mydb.commit()
    return last


def _puzzle(name, parent=None, sheet=""):
    return _exec(
        "INSERT INTO puzzles (hunt_id, name, channel_id, parent_puzzle_id, google_sheet_id)"
        " VALUES (%s, %s, %s, %s, %s)",
        (live_hunt_id(), name, next(_channels), parent, sheet))


def _cleanup(ids):
    if not ids:
        return
    id_list = ", ".join(str(int(i)) for i in ids)
    _exec(f"DELETE FROM tags WHERE puzzle_id IN ({id_list})"
          f" OR tag_group_id IN (SELECT id FROM tag_group WHERE target_puzzle_id IN ({id_list}))")
    _exec(f"DELETE FROM tag_group WHERE target_puzzle_id IN ({id_list})")
    _exec(f"UPDATE puzzles SET parent_puzzle_id = NULL WHERE id IN ({id_list})")
    _exec(f"DELETE FROM puzzles WHERE id IN ({id_list})")


def _build(ids, *, with_column=False, shared_sheet=""):
    """C1 is inserted BEFORE P, so a missing 'minis last' ordering picks C1 first."""
    s = {}
    s["c1"] = _puzzle("WmC1", sheet=shared_sheet); ids.append(s["c1"])
    s["p"] = _puzzle("WmP", sheet=shared_sheet); ids.append(s["p"])
    s["c2"] = _puzzle("WmC2"); ids.append(s["c2"])
    s["l"] = _puzzle("WmL"); ids.append(s["l"])
    s["gp"] = _exec(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
        " VALUES (%s, %s, %s, %s, NULL, 'active')",
        ("WmGroup", live_hunt_id(), s["p"], MINIMETA_GROUP_TYPE))
    for c in (s["c1"], s["c2"]):
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
              (s["gp"], c, SUBPUZZLE_EDGE))
        if with_column:
            _exec("UPDATE puzzles SET parent_puzzle_id = %s WHERE id = %s", (s["p"], c))
    return s


def _hunt():
    return asyncio.run(data.fetch_one("SELECT * FROM hunts WHERE id = %s", (live_hunt_id(),)))


def _board(s):
    board = asyncio.run(data.get_hunt_puzzles(_hunt(), None))
    return board, {p["id"]: p for p in board}


def test_board_lists_minis_under_their_parent_by_tag():
    ids = []
    try:
        s = _build(ids)
        board, by_id = _board(s)
        assert s["p"] in by_id and s["l"] in by_id
        assert s["c1"] not in by_id and s["c2"] not in by_id
        p = by_id[s["p"]]
        assert [m["id"] for m in p["mini_puzzles"]] == [s["c1"], s["c2"]]
        assert [m["parent_puzzle_id"] for m in p["mini_puzzles"]] == [s["p"], s["p"]]
        assert by_id[s["l"]]["mini_puzzles"] == []
        assert p["is_minimeta"] is True and by_id[s["l"]]["is_minimeta"] is False
    finally:
        _cleanup(ids)


def test_a_minis_chat_lookup_resolves_to_its_parent_by_tag():
    ids = []
    try:
        s = _build(ids, shared_sheet="wm-shared-sheet-%d" % int(time.time()))
        sheet = asyncio.run(data.fetch_one("SELECT google_sheet_id g FROM puzzles WHERE id = %s", (s["c1"],)))["g"]
        by_id = asyncio.run(data.find_puzzle_by_id(s["c1"]))
        assert by_id["puzzle"]["id"] == s["p"]
        # C1 (lower id) and P share a sheet; either match resolves to P (the ORDER BY is not separately falsifiable).
        by_sheet = asyncio.run(data.find_puzzle_by_sheet(sheet, None))
        assert by_sheet["puzzle"]["id"] == s["p"]
        # The ordinary puzzle resolves to itself.
        assert asyncio.run(data.find_puzzle_by_id(s["l"]))["puzzle"]["id"] == s["l"]
    finally:
        _cleanup(ids)


def test_unread_and_voice_lists_leave_minis_out_by_tag():
    # Reached through get_hunt_puzzles + unread.build_channels: the api.py list is an
    # inline comprehension over the same top-level puzzles, with no function to call.
    ids = []
    try:
        s = _build(ids)
        board, _ = _board(s)
        chan = {r["id"]: int(r["channel_id"]) for r in asyncio.run(data.fetch_all(
            "SELECT id, channel_id FROM puzzles WHERE id IN (%s, %s, %s, %s)",
            (s["p"], s["l"], s["c1"], s["c2"])))}
        api_ids = [int(p["channel_id"]) for p in board
                   if p.get("channel_id") and not p.get("parent_puzzle_id")]
        assert chan[s["p"]] in api_ids and chan[s["l"]] in api_ids
        assert chan[s["c1"]] not in api_ids and chan[s["c2"]] not in api_ids
        entries = unread.build_channels(
            {"name": "h", "channel_id": None}, board, None, {}, {}, {}, solve_markers={})
        got = {int(e["channel_id"]) for e in entries}
        assert chan[s["p"]] in got and chan[s["l"]] in got
        assert chan[s["c1"]] not in got and chan[s["c2"]] not in got
    finally:
        _cleanup(ids)


def test_converted_data_payloads_are_unchanged():
    """Column set as well as tags (as on live). Expected values captured before the SQL moved."""
    ids = []
    try:
        s = _build(ids, with_column=True)
        board, by_id = _board(s)
        assert s["c1"] not in by_id and s["c2"] not in by_id
        assert [m["id"] for m in by_id[s["p"]]["mini_puzzles"]] == [s["c1"], s["c2"]]
        assert [m["parent_puzzle_id"] for m in by_id[s["p"]]["mini_puzzles"]] == [s["p"], s["p"]]
        assert by_id[s["p"]]["parent_puzzle_id"] is None
        assert sorted(set(by_id[s["p"]]) ) == sorted(set(by_id[s["l"]]))
        hunt = _hunt()
        puzzles, tags = asyncio.run(data.get_page_key_rows([hunt]))
        mine = {p["id"] for p in puzzles} & set(ids)
        assert mine == {s["p"], s["l"]}
        assert [t for t in tags if t["puzzle_id"] in ids] == []
        urls = asyncio.run(data.get_puzzle_urls_for_hunts([live_hunt_id()]))
        assert isinstance(urls, list)
        groups = asyncio.run(data.get_all_tag_groups(live_hunt_id()))
        assert [g["id"] for g in groups if g["id"] == s["gp"]] == []
    finally:
        _cleanup(ids)
