"""The web reads find a mini and its parent from the hidden `subpuzzle` tag.

LIVE MySQL (puzzlebot_test). Fixture: P (parent) with hidden group GP, minis C1 and C2,
ordinary puzzle L. The tag is the only record of a mini's parent (migration 080 dropped
the `parent_puzzle_id` column). Rows are deleted in `finally`.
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


def _puzzle(name, sheet=""):
    return _exec(
        "INSERT INTO puzzles (hunt_id, name, channel_id, google_sheet_id)"
        " VALUES (%s, %s, %s, %s)",
        (live_hunt_id(), name, next(_channels), sheet))


def _cleanup(ids):
    if not ids:
        return
    id_list = ", ".join(str(int(i)) for i in ids)
    _exec(f"DELETE FROM puzzle_images WHERE puzzle_id IN ({id_list})")
    _exec("DELETE FROM media WHERE path = 'wm-fixture.png'")
    _exec(f"DELETE FROM tags WHERE puzzle_id IN ({id_list})"
          f" OR tag_group_id IN (SELECT id FROM tag_group WHERE target_puzzle_id IN ({id_list}))")
    _exec(f"DELETE FROM tag_group WHERE target_puzzle_id IN ({id_list})")
    _exec(f"DELETE FROM puzzles WHERE id IN ({id_list})")


def _build(ids, *, shared_sheet="", rich=False):
    """P (parent, hidden group GP), minis C1 and C2 (tag into GP), ordinary puzzle L.

    C1 is inserted before P so the minis' ids are lower than their parent's. `rich` adds
    urls on C1, P and L, a visible round R (target L, P feeding it) and one image on C1,
    so the url, group, page-key and mini-image reads all have something to return."""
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
    if rich:
        for key in ("c1", "p", "l"):
            _exec("UPDATE puzzles SET url = %s WHERE id = %s",
                  (f"https://wm.example/{key}", s[key]))
        s["r"] = _exec(
            "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
            " VALUES ('WmRound', %s, %s, NULL, %s, 'active')",
            (live_hunt_id(), s["l"], next(_channels)))
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, 'target')",
              (s["r"], s["l"]))
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, 'feeds')",
              (s["r"], s["p"]))
        s["media"] = _exec("INSERT INTO media (hunt_id, path, created_at) VALUES (%s, 'wm-fixture.png', NOW())",
                           (live_hunt_id(),))
        _exec("INSERT INTO puzzle_images (puzzle_id, media_id, position, created_at)"
              " VALUES (%s, %s, 0, NOW())", (s["c1"], s["media"]))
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
        assert [m["mini_of"] for m in p["mini_puzzles"]] == [s["p"], s["p"]]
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
                   if p.get("channel_id") and not p.get("mini_of")]
        assert chan[s["p"]] in api_ids and chan[s["l"]] in api_ids
        assert chan[s["c1"]] not in api_ids and chan[s["c2"]] not in api_ids
        entries = unread.build_channels(
            {"name": "h", "channel_id": None}, board, None, {}, {}, {}, solve_markers={})
        got = {int(e["channel_id"]) for e in entries}
        assert chan[s["p"]] in got and chan[s["l"]] in got
        assert chan[s["c1"]] not in got and chan[s["c2"]] not in got
    finally:
        _cleanup(ids)


def _norm(value, names):
    """The payload with every fixture id (puzzle, group, media, channel) replaced by its key,
    so literals are stable across runs. Drops nothing: the fixture has no activity,
    timestamps or last messages, so no field is volatile."""
    if isinstance(value, dict):
        return {k: _norm(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [_norm(v, names) for v in value]
    if isinstance(value, (int, str)) and not isinstance(value, bool) and value in names:
        return names[value]
    return value


def _mine(rows, key, ids):
    return [r for r in rows if r[key] in ids]


def _names(s):
    names = {s[k]: k.upper() for k in ("c1", "p", "c2", "l", "gp", "r", "media")}
    names[live_hunt_id()] = "HUNT"
    for row in asyncio.run(data.fetch_all(
            "SELECT id, channel_id FROM puzzles WHERE id IN (%s, %s, %s, %s)",
            (s["c1"], s["p"], s["c2"], s["l"]))):
        names[str(row["channel_id"])] = "CH_" + names[row["id"]]
    return names


# Captured by running the pre-task bot/web/data.py (git show 7f3f0e19:bot/web/data.py) over
# the rich fixture with the column AND the tags set, normalised with _norm. The board holds
# the fixture's top-level puzzles only (minis nest under P); groups, page-key rows and urls
# are restricted to the fixture's rows.
_EXPECTED = {'board': [{'activity': None,
            'answers': [],
            'given_answers': [],
            'channel_id': 'CH_L',
            'discord_deep_url': None,
            'discord_url': None,
            'expected_answers': 1,
            'expected_answers_confirmed': True,
            'feeds_nothing': False,
            'id': 'L',
            'is_meta': True,
            'is_minimeta': False,
            'last_activity': None,
            'meta_kind': 'meta',
            'mini_puzzles': [],
            'name': 'WmL',
            'notes': [],
            'on_solved_sheet': False,
            'mini_of': None,
            'presence_count': 0,
            'priority': None,
            'priority_kept': False,
            'puzzle_type': None,
            'rounds': [{'edges': ['target'],
                        'group_code': None,
                        'group_type': None,
                        'id': 'R',
                        'is_target_of': True,
                        'name': 'WmRound',
                        'target_puzzle_id': 'L'}],
            'sheet_file': None,
            'sheet_page': None,
            'sheet_url': None,
            'sheets': [],
            'solution': None,
            'solve_time': None,
            'solved': False,
            'solved_by': None,
            'start_time': None,
            'status': None,
            'url': 'https://wm.example/l',
            'voice_channel_id': None,
            'voice_count': 0,
            'voice_url': None},
           {'activity': None,
            'answers': [],
            'given_answers': [],
            'channel_id': 'CH_P',
            'discord_deep_url': None,
            'discord_url': None,
            'expected_answers': 1,
            'expected_answers_confirmed': True,
            'feeds_nothing': False,
            'id': 'P',
            'is_meta': False,
            'is_minimeta': True,
            'last_activity': None,
            'meta_kind': None,
            'mini_puzzles': [{'activity': None,
                              'answers': [],
                              'channel_id': 'CH_C1',
                              'discord_deep_url': None,
                              'discord_url': None,
                              'expected_answers': 1,
                              'expected_answers_confirmed': True,
                              'feeds_nothing': False,
                              'given_expected': None,
                              'given_expected_confirmed': True,
                              'id': 'C1',
                              'image_media_ids': ['MEDIA'],
                              'is_meta': False,
                              'is_minimeta': False,
                              'last_activity': None,
                              'meta_kind': None,
                              'mini_puzzles': [],
                              'name': 'WmC1',
                              'notes': [],
                              'on_solved_sheet': False,
                              'mini_of': 'P',
                              'presence_count': 0,
                              'priority': None,
                              'priority_kept': False,
                              'puzzle_type': None,
                              'rounds': [],
                              'sheet_page': None,
                              'sheet_url': None,
                              'sheets': [],
                              'solution': None,
                              'solve_time': None,
                              'solved': False,
                              'solved_by': None,
                              'start_time': None,
                              'status': None,
                              'url': 'https://wm.example/c1',
                              'voice_channel_id': None,
                              'voice_count': 0,
                              'voice_url': None},
                             {'activity': None,
                              'answers': [],
                              'channel_id': 'CH_C2',
                              'discord_deep_url': None,
                              'discord_url': None,
                              'expected_answers': 1,
                              'expected_answers_confirmed': True,
                              'feeds_nothing': False,
                              'given_expected': None,
                              'given_expected_confirmed': True,
                              'id': 'C2',
                              'image_media_ids': [],
                              'is_meta': False,
                              'is_minimeta': False,
                              'last_activity': None,
                              'meta_kind': None,
                              'mini_puzzles': [],
                              'name': 'WmC2',
                              'notes': [],
                              'on_solved_sheet': False,
                              'mini_of': 'P',
                              'presence_count': 0,
                              'priority': None,
                              'priority_kept': False,
                              'puzzle_type': None,
                              'rounds': [],
                              'sheet_page': None,
                              'sheet_url': None,
                              'sheets': [],
                              'solution': None,
                              'solve_time': None,
                              'solved': False,
                              'solved_by': None,
                              'start_time': None,
                              'status': None,
                              'url': None,
                              'voice_channel_id': None,
                              'voice_count': 0,
                              'voice_url': None}],
            'name': 'WmP',
            'notes': [],
            'on_solved_sheet': False,
            'mini_of': None,
            'presence_count': 0,
            'priority': None,
            'priority_kept': False,
            'puzzle_type': None,
            'rounds': [{'edges': ['feeds'],
                        'group_code': None,
                        'group_type': None,
                        'id': 'R',
                        'is_target_of': False,
                        'name': 'WmRound',
                        'target_puzzle_id': 'L'}],
            'sheet_file': None,
            'sheet_page': None,
            'sheet_url': None,
            'sheets': [],
            'solution': None,
            'solve_time': None,
            'solved': False,
            'solved_by': None,
            'start_time': None,
            'status': None,
            'url': 'https://wm.example/p',
            'voice_channel_id': None,
            'voice_count': 0,
            'voice_url': None}],
 'groups': [{'expected_feeding_answers': None,
             'expected_feeding_answers_confirmed': True,
             'file_edit_at': None,
             'file_groups': [],
             'page_url': None,
             'file_id': '',
             'file_url': None,
             'group_code': None,
             'has_category': True,
             'id': 'R',
             'name': 'WmRound',
             'own_category': True,
             'priority': None,
             'target_puzzle_id': 'L',
             'type': None}],
 'page_key': [[{'hunt_id': 'HUNT',
                'id': 'P',
                'name': 'WmP',
                'sheet_url': None,
                'solved': False,
                'url': 'https://wm.example/p'},
               {'hunt_id': 'HUNT',
                'id': 'L',
                'name': 'WmL',
                'sheet_url': None,
                'solved': False,
                'url': 'https://wm.example/l'}],
              [{'group_id': 'R',
                'hunt_id': 'HUNT',
                'name': 'WmRound',
                'puzzle_id': 'P',
                'target_puzzle_id': 'L',
                'edge_type': 'feeds',
                'group_type': None},
               {'group_id': 'R',
                'hunt_id': 'HUNT',
                'name': 'WmRound',
                'puzzle_id': 'L',
                'target_puzzle_id': 'L',
                'edge_type': 'target',
                'group_type': None}]],
 'urls': [{'hunt_id': 'HUNT', 'name': 'WmP', 'url': 'https://wm.example/p'},
          {'hunt_id': 'HUNT', 'name': 'WmL', 'url': 'https://wm.example/l'}]}


def _everything(s, hunt):
    names = _names(s)
    ids = [s[k] for k in ("c1", "p", "c2", "l")]
    board = [p for p in asyncio.run(data.get_hunt_puzzles(hunt, None)) if p["id"] in ids]
    groups = [g for g in asyncio.run(data.get_all_tag_groups(live_hunt_id()))
              if g["target_puzzle_id"] in ids]
    pk = asyncio.run(data.get_page_key_rows([hunt]))
    urls = [u for u in asyncio.run(data.get_puzzle_urls_for_hunts([live_hunt_id()]))
            if u["name"].startswith("Wm")]
    return _norm({"board": board, "groups": groups,
                  "page_key": [_mine(pk[0], "id", ids), _mine(pk[1], "puzzle_id", ids)],
                  "urls": urls}, names)


def test_the_payloads_are_what_the_column_reading_code_returned():
    """The board, groups list, page-key rows and url list equal, as whole structures,
    what the pre-2a code returned for the same hunt (pasted above), from the tags alone.

    Sheet engine stage 4 ADDED keys to the snapshot and changed none: `sheet_file`
    on each top-level puzzle (None: these have no sheet) and the four `file_*`
    keys on a group (empty: it has no file). Priority following added `priority_kept`
    to each puzzle and `priority` to a group (both as stored). A group's own page
    added `page_url` (None: it has none)."""
    ids = []
    try:
        s = _build(ids, rich=True)
        assert _everything(s, _hunt()) == _EXPECTED
    finally:
        _cleanup(ids)


def test_urls_and_mini_images_leave_minis_out_by_tag():
    """Tag only (column NULL). C1 and P both have a url; C1 has an image. A read that goes
    back to the column lists C1's url and drops C1's image."""
    ids = []
    try:
        s = _build(ids, rich=True)
        urls = {u["url"] for u in asyncio.run(data.get_puzzle_urls_for_hunts([live_hunt_id()]))}
        assert "https://wm.example/p" in urls and "https://wm.example/l" in urls
        assert "https://wm.example/c1" not in urls
        by_id = _board(s)[1]
        c1 = next(m for m in by_id[s["p"]]["mini_puzzles"] if m["id"] == s["c1"])
        assert c1["image_media_ids"] == [s["media"]]
    finally:
        _cleanup(ids)
