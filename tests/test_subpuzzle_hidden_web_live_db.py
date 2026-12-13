"""The web payloads are identical before and after a hunt is converted (migration 078).

LIVE MySQL (puzzlebot_test). Each test builds hunt-scoped rows, reads the real async
`bot.web.data` functions, runs the real 078 statements scoped to those rows, reads again,
and requires the two payloads to be equal. The "before" payload is asserted non-trivial
so the comparison cannot pass on empty data. Rows are deleted in `finally`.
"""

import asyncio

from bot.store import mydb
from bot.web import data
from tests.conftest import live_hunt_id
from tests.test_subpuzzle_tags_migration import (
    _cleanup,
    _insert_group,
    _insert_puzzle,
    _run_migration,
)


def _tag(gid, pid, edge):
    cur = mydb.cursor()
    cur.execute("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)", (gid, pid, edge))
    cur.close()
    mydb.commit()


def _build(ids):
    """P (parent of C1, C2); X a Metapuzzle target with feeder F and mini M; Y an untyped
    (NULL type) group target with feeder Z. None of the new rows exist yet."""
    s = {}
    s["p"] = _insert_puzzle("WebP"); ids.append(s["p"])
    s["c1"] = _insert_puzzle("WebC1", parent=s["p"]); ids.append(s["c1"])
    s["c2"] = _insert_puzzle("WebC2", parent=s["p"]); ids.append(s["c2"])
    s["x"] = _insert_puzzle("WebX"); ids.append(s["x"])
    s["f"] = _insert_puzzle("WebF"); ids.append(s["f"])
    s["m"] = _insert_puzzle("WebM", parent=s["x"]); ids.append(s["m"])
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


def _stable(payload):
    """Drop `activity.bar_minutes` only: it is measured from "now" at each call, so two
    reads differ by microseconds whatever the data. Every other field is compared."""
    return [
        {**p, "activity": p["activity"] and {k: v for k, v in p["activity"].items() if k != "bar_minutes"}}
        for p in payload
    ]


def _clear_column(s):
    """Tag only, as stage 3 will leave it: the minis' parent_puzzle_id column goes NULL."""
    cur = mydb.cursor()
    cur.execute("UPDATE puzzles SET parent_puzzle_id = NULL WHERE id IN (%s, %s, %s)",
                (s["c1"], s["c2"], s["m"]))
    cur.close()
    mydb.commit()


def _convert(s):
    _run_migration(s["p"], s["c1"], s["c2"], s["x"], s["m"], s["y"])


def test_board_payload_is_unchanged_by_conversion():
    ids = []
    try:
        s = _build(ids)
        hunt = _hunt()
        # The web reads a mini from its tag, so an unconverted hunt (column only) shows its
        # minis at top level. The payload must be the same on a hunt that has the column AND
        # the tags (the "before": migration applied, column still set) as after the column
        # is cleared (tag only); and it must have the literal shape below.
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
        assert [m["parent_puzzle_id"] for m in by_id[s["p"]]["mini_puzzles"]] == [s["p"], s["p"]]

        _clear_column(s)
        after = asyncio.run(data.get_hunt_puzzles(hunt, None))
        assert _stable(after) == _stable(before)
    finally:
        _cleanup(ids)


def test_groups_list_is_unchanged_by_conversion():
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


def test_page_key_rows_are_unchanged_by_conversion():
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

        _clear_column(s)
        assert asyncio.run(data.get_page_key_rows([hunt])) == before
    finally:
        _cleanup(ids)
