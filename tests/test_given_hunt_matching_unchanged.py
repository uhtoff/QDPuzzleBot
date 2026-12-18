"""A puzzle with given answers placed on its minis changes nothing else in its hunt.

LIVE MySQL (puzzlebot_test), the REAL store and the REAL board builder, in a throwaway
hunt of its own. One hunt is built with ordinary content only (a visible group, its
meta, two feeders -- one solved with its answer placed, one not -- and an ungrouped
puzzle) and snapshotted; then a parent with two minis, given answers placed on the
minis' hidden groups, an expected count and a feeds-nothing given answer is added to
the SAME hunt, and the snapshot is taken again. Everything that existed before must
read exactly as it did: the Matching counts and lists, the Unassigned bucket's
contents, and each pre-existing puzzle's payload. Rows are deleted in `finally`.
"""
from bot.core import matching
from bot.core import placements as pl
from bot.store import PuzzleJsonDb, TagGroupJsonDb
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE
from bot.web import data
from tests.test_given_mini_group_lifecycle import (
    _build, _channels, _cleanup, _exec, _hunt, _new_hunt, _puzzle, _service, _tag)


def _ordinary_content(h):
    """Group G (visible), its target T, feeders F1 (solved, answer placed on G) and
    F2 (unsolved), and U, ungrouped."""
    t = _puzzle(h, "Meta")
    f1 = _puzzle(h, "Feeder One")
    f2 = _puzzle(h, "Feeder Two")
    u = _puzzle(h, "Loose")
    g = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
              " VALUES ('Round One', %s, %s, NULL, %s, 'active')", (h, t, next(_channels)))
    _tag(g, t, "target")
    _tag(g, f1, "feeds")
    _tag(g, f2, "feeds")
    _exec("UPDATE puzzles SET solved = 1, solution = 'SOL' WHERE id = %s", (f1,))
    a = _exec("INSERT INTO puzzle_answers (puzzle_id, answer, position, `given`)"
              " VALUES (%s, 'SOL', 0, 0)", (f1,))
    _exec("INSERT INTO answer_placements (answer_id, tag_group_id) VALUES (%s, %s)", (a, g))
    return dict(t=t, f1=f1, f2=f2, u=u, g=g)


async def _snapshot(h, before_ids):
    """Everything the hunt's ordinary views say, read by the real code paths."""
    puzzles = PuzzleJsonDb.get_all_from_hunt(h)
    groups = TagGroupJsonDb.get_all(h)
    target_of = {g.id: g.target_puzzle_id or 0 for g in groups}
    listed = matching.listed_metas(groups, puzzles)
    by_id = {p.id: p for p in puzzles}
    old = [by_id[i] for i in sorted(before_ids)]

    hunt_row = await data.fetch_one("SELECT * FROM hunts WHERE id = %s", (h,))
    payloads = await data.get_hunt_puzzles(hunt_row, None)
    all_groups = await data.get_all_tag_groups(h)
    rollups = await data.get_rollups_by_tag_group(h)
    board = data.build_board(payloads, rollups, all_groups)
    return dict(
        groups=[(g.id, g.name) for g in groups],
        listed=[g.id for g in listed],
        counts={g.id: matching.group_count(g, puzzles, target_of) for g in listed},
        puzzles={p.id: dict(
            unassigned=pl.is_unassigned_puzzle(
                p, pl.eligible_targets(p, lambda gid: target_of.get(gid, 0))),
            is_target=p.is_target, is_minimeta=p.is_minimeta,
            tags={gid: sorted(e) for gid, e in p.tag_edges.items()},
        ) for p in old},
        payloads={p["id"]: p for p in payloads if p["id"] in before_ids},
        board=board,
        all_groups=all_groups,
        raw_payloads=payloads,
    )


def _bucket(board, bucket):
    return next((g for g in board if g["bucket"] == bucket), None)


def _board_without(board, new_id):
    """The board with one puzzle (the new parent) taken out of whichever bucket lists
    it, and the bucket's counts adjusted to match, so what is left is comparable."""
    out = []
    for g in board:
        listed = [p["id"] for p in g["puzzles"]]
        keep = {k: v for k, v in g.items() if k != "puzzles"}
        if new_id in listed:
            keep["num_feeders"] -= 1
        out.append((keep, [i for i in listed if i != new_id]))
    return [x for x in out if x[0]["tag_group_id"] != 0 or x[1]]


async def test_hunt_matching_is_identical_with_and_without_given_placements():
    h = _new_hunt()
    try:
        svc = _service()
        s = _ordinary_content(h)
        before_ids = {s["t"], s["f1"], s["f2"], s["u"]}
        before = await _snapshot(h, before_ids)
        # Sanity: the fixture really has something to compare.
        assert before["listed"] == [s["g"]]
        assert before["counts"][s["g"]].assigned == 1 and before["counts"][s["g"]].pending == 1
        assert before["puzzles"][s["u"]]["unassigned"] is True
        assert [p["id"] for p in _bucket(before["board"], "unassigned")["puzzles"]] == [s["u"]]

        # The addition: a parent with two minis and three given answers.
        b = await _build(svc, h, parent="Soup", minis=("Split Pea", "Oxtail"),
                         given=("ARIEL", "BAKER", "CAROL"), place=False)
        hunt = _hunt(h)
        parent = PuzzleJsonDb.get_by_attr(id=b["p"])
        m1, m2 = (PuzzleJsonDb.get_by_attr(id=i) for i in b["minis"])
        ariel, baker, carol = (b["answers"][k] for k in ("ARIEL", "BAKER", "CAROL"))
        await svc.place_given_answer(hunt, parent, m1, ariel, only=False)
        await svc.place_given_answer(hunt, parent, m2, ariel, only=False)
        await svc.place_given_answer(hunt, parent, m2, baker, only=False)
        await svc.set_given_expected(hunt, m1, 2, confirmed=True)
        await svc.set_given_feeds_nothing(hunt, parent, carol, True)
        after = await _snapshot(h, before_ids)

        # Everything that existed before reads as it did.
        for key in ("groups", "listed", "counts", "puzzles", "payloads", "all_groups"):
            assert after[key] == before[key], key
        assert _board_without(after["board"], b["p"]) == _board_without(before["board"], b["p"])

        # The new parent is an ordinary unsolved ungrouped puzzle: Unassigned, nowhere else.
        unassigned = [p["id"] for p in _bucket(after["board"], "unassigned")["puzzles"]]
        assert unassigned == [s["u"], b["p"]]
        homes = [g["tag_group_id"] for g in after["board"]
                 if any(p["id"] == b["p"] for p in g["puzzles"])]
        assert homes == [0]

        # What the parent reports: given answers placed on minis; none of its own.
        pp = next(p for p in after["raw_payloads"] if p["id"] == b["p"])
        assert pp["answers"] == []
        placed = {g["answer"]: g["placed_on"] for g in pp["given_answers"]}
        assert placed == {"ARIEL": b["minis"], "BAKER": [b["minis"][1]], "CAROL": []}
        assert next(g for g in pp["given_answers"] if g["answer"] == "CAROL")["feeds_nothing"]

        # No hidden group id, and no Minimeta, in what the board says about groups.
        mini_groups = [TagGroupJsonDb.get_minimeta_group(i) for i in b["minis"]]
        assert all(mini_groups)
        hidden = {b["hidden"], *(g.id for g in mini_groups)}
        assert len(hidden) == 3
        rounds = [r for p in after["raw_payloads"] for r in p["rounds"]]
        group_view = [(g["tag_group_id"], g["group_type"]) for g in after["board"]]
        group_view += [(g["id"], g["type"]) for g in after["all_groups"]]
        group_view += [(r["id"], r["group_type"]) for r in rounds]
        assert not [1 for gid, typ in group_view if gid in hidden or typ == MINIMETA_GROUP_TYPE]
    finally:
        _cleanup(h)
