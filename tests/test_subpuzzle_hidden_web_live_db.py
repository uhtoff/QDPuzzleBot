"""The web payloads of a hunt with minis: minis nest under their parent, hidden groups
are not listed, and the page-key rows leave minis out.

LIVE MySQL (puzzlebot_test). Each test builds hunt-scoped rows and reads the real async
`bot.web.data` functions. These began as before/after comparisons around migration 078
(column-only, then column and tags, then tags only); migration 080 dropped the column,
so 078 can no longer run and the state it produced is built directly (_convert). The
literal shape each test asserts is unchanged. Rows are deleted in `finally`.
"""

import asyncio
import itertools
import time

from bot.store import mydb
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE, SUBPUZZLE_EDGE
from bot.web import data
from tests.conftest import live_hunt_id

# Unique channel ids: tag_group.category_id is UNIQUE.
_channels = itertools.count(9_400_000_000_000 + int(time.time()) % 1_000_000 * 1000)


def _insert_puzzle(name):
    cur = mydb.cursor()
    cur.execute("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                (live_hunt_id(), name, next(_channels)))
    pid = cur.lastrowid
    cur.close()
    mydb.commit()
    return pid


def _insert_group(target, type_):
    cur = mydb.cursor()
    cur.execute(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
        " VALUES (%s, %s, %s, %s, %s, 'active')",
        ("SubTestGroup", live_hunt_id(), target, type_, next(_channels)),
    )
    gid = cur.lastrowid
    cur.close()
    mydb.commit()
    return gid


def _cleanup(ids):
    id_list = ", ".join(str(int(i)) for i in ids)
    cur = mydb.cursor()
    cur.execute(
        f"DELETE FROM tags WHERE puzzle_id IN ({id_list})"
        f" OR tag_group_id IN (SELECT id FROM tag_group WHERE target_puzzle_id IN ({id_list}))"
    )
    cur.execute(f"DELETE FROM tag_group WHERE target_puzzle_id IN ({id_list})")
    cur.execute(f"DELETE FROM puzzles WHERE id IN ({id_list})")
    cur.close()
    mydb.commit()


def _tag(gid, pid, edge):
    cur = mydb.cursor()
    cur.execute("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)", (gid, pid, edge))
    cur.close()
    mydb.commit()


def _build(ids):
    """P (to be the parent of C1, C2); X a Metapuzzle target with feeder F (M to be its
    mini); Y an untyped (NULL type) group target with feeder Z. No mini is tagged yet:
    _convert does that."""
    s = {}
    s["p"] = _insert_puzzle("WebP"); ids.append(s["p"])
    s["c1"] = _insert_puzzle("WebC1"); ids.append(s["c1"])
    s["c2"] = _insert_puzzle("WebC2"); ids.append(s["c2"])
    s["x"] = _insert_puzzle("WebX"); ids.append(s["x"])
    s["f"] = _insert_puzzle("WebF"); ids.append(s["f"])
    s["m"] = _insert_puzzle("WebM"); ids.append(s["m"])
    s["y"] = _insert_puzzle("WebY"); ids.append(s["y"])
    s["z"] = _insert_puzzle("WebZ"); ids.append(s["z"])
    s["g"] = _insert_group(s["x"], "Metapuzzle")
    _tag(s["g"], s["x"], "target")
    _tag(s["g"], s["f"], "feeds")
    s["ug"] = _insert_group(s["y"], None)
    _tag(s["ug"], s["y"], "target")
    _tag(s["ug"], s["z"], "feeds")
    return s


def _hunt():
    return asyncio.run(data.fetch_one("SELECT * FROM hunts WHERE id = %s", (live_hunt_id(),)))


def _mine(rows, ids, key):
    return [r for r in rows if r[key] in ids]


def _convert(s):
    """What migration 078 made of this hunt: a hidden Minimeta group for P holding its
    `target` tag and C1's and C2's `subpuzzle` tags; M tagged `subpuzzle` into X's
    existing visible group (a parent that is already a target keeps its group)."""
    hidden = _insert_group(s["p"], MINIMETA_GROUP_TYPE)
    _tag(hidden, s["p"], "target")
    _tag(hidden, s["c1"], SUBPUZZLE_EDGE)
    _tag(hidden, s["c2"], SUBPUZZLE_EDGE)
    _tag(s["g"], s["m"], SUBPUZZLE_EDGE)


def test_board_payload_nests_minis_under_their_parent():
    ids = []
    try:
        s = _build(ids)
        hunt = _hunt()
        # The web reads a mini from its tag: the payload must have the literal shape below.
        _convert(s)
        before = asyncio.run(data.get_hunt_puzzles(hunt, None))
        by_id = {p["id"]: p for p in before}
        assert s["p"] in by_id and s["c1"] not in by_id and s["m"] not in by_id
        assert by_id[s["p"]]["rounds"] == [] and by_id[s["p"]]["is_meta"] is False
        assert by_id[s["x"]]["is_meta"] is True and by_id[s["y"]]["is_meta"] is True
        assert [r["id"] for r in by_id[s["f"]]["rounds"]] == [s["g"]]
        assert [r["id"] for r in by_id[s["z"]]["rounds"]] == [s["ug"]]
        assert [m["id"] for m in by_id[s["p"]]["mini_puzzles"]] == [s["c1"], s["c2"]]
        assert [m["id"] for m in by_id[s["x"]]["mini_puzzles"]] == [s["m"]]
        assert [m["mini_of"] for m in by_id[s["p"]]["mini_puzzles"]] == [s["p"], s["p"]]
        assert [m["mini_of"] for m in by_id[s["x"]]["mini_puzzles"]] == [s["x"]]
    finally:
        _cleanup(ids)


def test_groups_list_is_unchanged_by_a_hidden_group():
    ids = []
    try:
        s = _build(ids)
        hid = live_hunt_id()
        before = asyncio.run(data.get_all_tag_groups(hid))
        listed = {g["id"]: g for g in before}
        assert listed[s["g"]]["target_puzzle_id"] == s["x"]
        assert listed[s["ug"]]["type"] is None and listed[s["ug"]]["target_puzzle_id"] == s["y"]

        _convert(s)
        after = asyncio.run(data.get_all_tag_groups(hid))
        assert after == before
    finally:
        _cleanup(ids)


def test_page_key_rows_leave_minis_out():
    ids = []
    try:
        s = _build(ids)
        hunt = _hunt()
        _convert(s)
        before = asyncio.run(data.get_page_key_rows([hunt]))
        puzzles, tags = before
        listed = {p["id"] for p in puzzles}
        assert {s["p"], s["x"], s["f"]} <= listed
        assert not {s["c1"], s["c2"], s["m"]} & listed
        assert {(t["puzzle_id"], t["group_id"]) for t in _mine(tags, ids, "puzzle_id")} == {
            (s["x"], s["g"]), (s["f"], s["g"]), (s["y"], s["ug"]), (s["z"], s["ug"])}
    finally:
        _cleanup(ids)
