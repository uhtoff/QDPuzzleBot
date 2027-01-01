"""What is stored of a priority, and the facts read back for the rule
(LIVE puzzlebot_test, migration 098)."""
import itertools
import time

import pytest

from bot.core.priority import GroupFacts, PuzzleFacts
from bot.core.priority_facts import hunt_facts
from bot.store import PuzzleJsonDb, TagGroupJsonDb, mydb

_channels = itertools.count(9_600_000_000_000 + int(time.time()) % 1_000_000 * 1000)


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


@pytest.fixture
def hunt():
    """A hunt of its own, so the facts of the whole hunt can be compared."""
    hid = _exec("INSERT INTO hunts (name) VALUES ('zz priority facts')")
    yield hid
    _exec("DELETE a FROM puzzle_answers a JOIN puzzles p ON p.id = a.puzzle_id WHERE p.hunt_id = %s", (hid,))
    _exec("DELETE t FROM tags t JOIN puzzles p ON p.id = t.puzzle_id WHERE p.hunt_id = %s", (hid,))
    _exec("DELETE FROM tag_group WHERE hunt_id = %s", (hid,))
    _exec("DELETE FROM puzzles WHERE hunt_id = %s", (hid,))
    _exec("DELETE FROM hunts WHERE id = %s", (hid,))


def _puzzle(hid, name, **cols):
    cols = {"hunt_id": hid, "name": name, "channel_id": next(_channels), **cols}
    return _exec(f"INSERT INTO puzzles ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
                 tuple(cols.values()))


def _group(hid, name, target=0, kind="Metapuzzle"):
    return _exec("INSERT INTO tag_group (hunt_id, name, target_puzzle_id, type) VALUES (%s, %s, %s, %s)",
                 (hid, name, target, kind))


def _tag(gid, pid, edge):
    _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)", (gid, pid, edge))


def _answer(pid, text, *gids, given=0):
    aid = _exec("INSERT INTO puzzle_answers (puzzle_id, answer, position, `given`) VALUES (%s, %s, 1, %s)",
                (pid, text, given))
    for gid in gids:
        _exec("INSERT INTO answer_placements (answer_id, tag_group_id) VALUES (%s, %s)", (aid, gid))


def _stored(pid):
    p = PuzzleJsonDb.get_by_attr(id=pid)
    return p.priority, p.priority_kept


def test_the_setters_write_one_row_each(hunt):
    a, b = _puzzle(hunt, "Fig"), _puzzle(hunt, "Date")
    PuzzleJsonDb.set_priority(a, "high", kept=True)
    PuzzleJsonDb.set_priority(b, "low", kept=False)
    assert (_stored(a), _stored(b)) == (("high", True), ("low", False))
    PuzzleJsonDb.clear_priority_kept(a)
    assert (_stored(a), _stored(b)) == (("high", False), ("low", False))
    PuzzleJsonDb.set_priority(a, None, kept=False)
    assert (_stored(a), _stored(b)) == ((None, False), ("low", False))


def test_a_groups_priority_round_trips(hunt):
    a, b = _group(hunt, "Olive"), _group(hunt, "Walnut")
    TagGroupJsonDb.set_priority(a, "high")
    assert [TagGroupJsonDb.get_by_attr(id=g).priority for g in (a, b)] == ["high", None]
    TagGroupJsonDb.set_priority(a, None)
    assert TagGroupJsonDb.get_by_attr(id=a).priority is None


def test_a_whole_row_save_leaves_what_was_stored(hunt):
    pid, gid = _puzzle(hunt, "Fig"), _group(hunt, "Olive")
    stale, stale_group = PuzzleJsonDb.get_by_attr(id=pid), TagGroupJsonDb.get_by_attr(id=gid)
    PuzzleJsonDb.set_priority(pid, "high", kept=True)
    TagGroupJsonDb.set_priority(gid, "high")
    PuzzleJsonDb.commit(stale)
    TagGroupJsonDb.commit(stale_group)
    assert _stored(pid) == ("high", True)
    assert TagGroupJsonDb.get_by_attr(id=gid).priority == "high"


def test_the_facts_of_a_hunt(hunt):
    plum = _puzzle(hunt, "Plum", solved=1)
    fig = _puzzle(hunt, "Fig", expected_answers=2)
    date = _puzzle(hunt, "Date")
    seed = _puzzle(hunt, "Seed")
    plum_g, olive = _group(hunt, "Plum", plum), _group(hunt, "Olive")
    hidden = _group(hunt, "Fig minis", fig, "Minimeta")
    PuzzleJsonDb.set_priority(date, "high", kept=True)
    TagGroupJsonDb.set_priority(olive, "very high")
    _tag(plum_g, plum, "target")
    _tag(plum_g, fig, "feeds")
    _tag(plum_g, fig, "informs")
    _tag(plum_g, date, "feeds")
    _tag(olive, date, "none")
    _tag(hidden, seed, "subpuzzle")
    _answer(fig, "ONE", plum_g)
    _answer(fig, "HANDED OUT", given=1)        # not an answer of its own
    _answer(date, "TWO", plum_g)

    puzzles, groups = hunt_facts(hunt)

    def facts(pid, name, **kw):
        return PuzzleFacts(**{"id": pid, "name": name, "solved": False, "own": None, "kept": False,
                              "feeds": set(), "informs": set(), "groups": set(), "parent": None,
                              "all_placed": True, **kw})
    assert sorted(puzzles, key=lambda p: p.id) == [
        facts(plum, "Plum", solved=True, groups={plum_g}, all_placed=False),
        facts(fig, "Fig", feeds={plum_g}, informs={plum_g}, groups={plum_g}, all_placed=False),
        facts(date, "Date", own="high", kept=True, feeds={plum_g}, groups={plum_g, olive}),
        facts(seed, "Seed", parent=fig),
    ]
    assert sorted(groups, key=lambda g: g.id) == [
        GroupFacts(plum_g, "Plum", plum, None), GroupFacts(olive, "Olive", 0, "very high")]


async def test_the_board_works_out_the_same(hunt):
    """The board reads its facts from its own payload; Discord reads the database."""
    from bot.web import data
    meta = _puzzle(hunt, "Metameta", priority="very high")
    plum = _puzzle(hunt, "Plum")
    solved = _puzzle(hunt, "Cherry", solved=1)
    cap = _puzzle(hunt, "Capstone", priority="high")
    fig = _puzzle(hunt, "Fig")
    multi = _puzzle(hunt, "Multi", expected_answers=2, priority="high")
    spare = _puzzle(hunt, "Spare", priority="high")
    only_informs = _puzzle(hunt, "Informer")
    shelf = _puzzle(hunt, "Shelf")
    child = _puzzle(hunt, "Seed")
    lonely = _puzzle(hunt, "Lonely", priority="low", priority_kept=1)
    meta_g, plum_g = _group(hunt, "Metameta", meta), _group(hunt, "Plum", plum)
    solved_g, cap_g = _group(hunt, "Cherry", solved), _group(hunt, "Capstone", cap, "Capstone")
    olive = _group(hunt, "Olive", 0, "Group")
    hidden = _group(hunt, "Fig minis", fig, "Minimeta")
    TagGroupJsonDb.set_priority(olive, "high")
    for gid, pid in ((meta_g, meta), (plum_g, plum), (solved_g, solved), (cap_g, cap)):
        _tag(gid, pid, "target")
    for gid, pid, edge in ((meta_g, plum, "feeds"), (plum_g, fig, "feeds"), (solved_g, multi, "feeds"),
                           (solved_g, spare, "feeds"), (cap_g, only_informs, "informs"),
                           (olive, shelf, "none"), (hidden, child, "subpuzzle")):
        _tag(gid, pid, edge)
    _answer(multi, "ONE", solved_g)
    _answer(spare, "TWO", solved_g)

    row = {"id": hunt, "google_sheet_id": "", "solved_sheet_id": ""}
    puzzles, groups = await data.get_hunt_puzzles(row, None), await data.get_all_tag_groups(hunt)
    from_db = hunt_facts(hunt)

    def by_id(facts):
        # Which of several empty collections a fact holds is not the point.
        return {f.id: f for f in facts}
    for ours, theirs in zip(data.payload_facts(puzzles, groups), from_db):
        assert by_id(ours) == by_id(theirs)

    data.attach_priorities(puzzles, groups)
    shows = {p["id"]: p["priority"] for top in puzzles for p in (top, *top["mini_puzzles"])}
    assert shows == {
        meta: "very high", plum: "very high", fig: "very high", child: "very high",
        solved: "solved", cap: "high", only_informs: "high",
        multi: "high", spare: "low",                # one answer of Multi's has nowhere to go
        shelf: "high", lonely: "low"}
    assert {g["id"]: g["priority"] for g in groups} == {
        meta_g: "very high", plum_g: "very high", solved_g: "solved", cap_g: "high", olive: "high"}
    top = {p["id"]: p for p in puzzles}
    assert top[fig]["priority_info"] == {
        "own": None, "unset": "very high", "floor": "very high", "floor_from": ["Plum"]}
    assert top[spare]["priority_info"] == {"own": "high", "unset": "low", "floor": None, "floor_from": []}
    assert not any("priority_kept" in p for p in puzzles + top[fig]["mini_puzzles"])


def test_a_hunt_with_nothing_in_it(hunt):
    assert hunt_facts(hunt) == ([], [])
