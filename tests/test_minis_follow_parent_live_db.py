"""A parent's minis stay with it when it stops being a visible group's target.

Convert back (convert_to_puzzle), a target swap that keeps or deletes the old
target (make_group_target), and a convert to a targetless Group that demotes the
target (convert_to_type -> _demote_group_target). Each
of these breaks the link from the minis' group to the parent, so the minis must
be read BEFORE it is broken: get_minis reads that link, and a mocked
get_minis cannot show the order fault.

LIVE MySQL (puzzlebot_test), the REAL store. Discord is absent (guild None) and
so are Sheets (the bot has no GoogleSheets cog, so _gsheet_cog returns None);
only the notifier, a Discord seam, is a mock. Each test deletes its rows in
`finally`.
"""

import itertools
import time
from unittest.mock import AsyncMock, MagicMock

from bot.store import PuzzleJsonDb, TagGroupJsonDb, mydb
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE, SUBPUZZLE_EDGE
from tests.conftest import live_hunt_id, make_hunt

# Unique channel ids: tag_group.category_id is UNIQUE.
_channels = itertools.count(9_400_000_000_000 + int(time.time()) % 1_000_000 * 1000)


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    mydb.commit()
    return last


def _rows(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    mydb.commit()
    return rows


def _puzzle(name):
    return _exec(
        "INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
        (live_hunt_id(), name, next(_channels)),
    )


def _tag(gid, pid, edge):
    _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)",
          (gid, pid, edge))


def _service():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None          # no Sheets: _gsheet_cog -> None
    svc = PuzzleService(bot)
    svc.notifier = MagicMock()               # Discord pins and the board push
    svc.notifier.board_changed = AsyncMock()
    svc.notifier.refresh_info = AsyncMock()
    svc.notifier.refresh_group_info = AsyncMock()
    return svc


def _build(ids, groups, *, group_type="Metapuzzle", member=True):
    """P targets visible group G; minis C1, C2 are `subpuzzle`-tagged into G;
    Z (when *member*) is a feeds member of G."""
    p = _puzzle("FollowP"); ids.append(p)
    c1 = _puzzle("FollowC1"); ids.append(c1)
    c2 = _puzzle("FollowC2"); ids.append(c2)
    g = _exec(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
        " VALUES (%s, %s, %s, %s, %s, 'active')",
        ("FollowG", live_hunt_id(), p, group_type, next(_channels)))
    groups.append(g)
    _tag(g, p, "target")
    _tag(g, c1, SUBPUZZLE_EDGE)
    _tag(g, c2, SUBPUZZLE_EDGE)
    z = None
    if member:
        z = _puzzle("FollowZ"); ids.append(z)
        _tag(g, z, "feeds")
    return dict(p=p, c1=c1, c2=c2, g=g, z=z)


def _cleanup(ids, groups):
    if not ids and not groups:
        return
    id_list = ", ".join(str(int(i)) for i in ids) or "0"
    group_list = ", ".join(str(int(i)) for i in groups) or "0"
    where_groups = (f"id IN ({group_list}) OR target_puzzle_id IN ({id_list})")
    _exec(f"DELETE FROM tags WHERE puzzle_id IN ({id_list})"
          f" OR tag_group_id IN (SELECT id FROM (SELECT id FROM tag_group WHERE {where_groups}) x)")
    _exec(f"DELETE FROM rollups WHERE tag_group_id IN"
          f" (SELECT id FROM (SELECT id FROM tag_group WHERE {where_groups}) x)")
    _exec(f"DELETE FROM tag_group WHERE {where_groups}")
    _exec(f"DELETE FROM puzzles WHERE id IN ({id_list})")


def _hidden_groups_of(pid):
    return [r[0] for r in _rows(
        "SELECT id FROM tag_group WHERE type = %s AND target_puzzle_id = %s",
        (MINIMETA_GROUP_TYPE, pid))]


def _tag_rows(pid):
    return sorted(_rows("SELECT tag_group_id, edge_type FROM tags WHERE puzzle_id = %s", (pid,)))


def _subpuzzles_into(gid):
    return [r[0] for r in _rows(
        "SELECT puzzle_id FROM tags WHERE tag_group_id = %s AND edge_type = %s",
        (gid, SUBPUZZLE_EDGE))]


def _exists(pid):
    return bool(_rows("SELECT id FROM puzzles WHERE id = %s", (pid,)))


def _assert_minis_in_one_hidden_group_of(s):
    hidden = _hidden_groups_of(s["p"])
    assert len(hidden) == 1, hidden
    for key in ("c1", "c2"):
        assert _tag_rows(s[key]) == [(hidden[0], SUBPUZZLE_EDGE)]
        assert PuzzleJsonDb.get_by_attr(id=s[key]).mini_of == s["p"]
    assert [c.id for c in PuzzleJsonDb.get_minis(s["p"])] == [s["c1"], s["c2"]]
    assert _subpuzzles_into(s["g"]) == []


async def test_convert_back_keeps_the_minis_with_their_parent():
    ids, groups = [], []
    try:
        s = _build(ids, groups, member=False)
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        await _service().convert_to_puzzle(None, make_hunt(id=live_hunt_id()), parent)

        assert not _rows("SELECT id FROM tag_group WHERE id = %s", (s["g"],))
        _assert_minis_in_one_hidden_group_of(s)
    finally:
        _cleanup(ids, groups)


async def test_a_swap_that_keeps_the_old_target_keeps_its_minis():
    ids, groups = [], []
    try:
        s = _build(ids, groups)
        svc = _service()
        group = TagGroupJsonDb.get_by_attr(id=s["g"])
        z = PuzzleJsonDb.get_by_attr(id=s["z"])
        await svc.make_group_target(None, make_hunt(id=live_hunt_id()), group, z,
                                    old_target="keep")

        assert TagGroupJsonDb.get_by_attr(id=s["g"]).target_puzzle_id == s["z"]
        assert PuzzleJsonDb.get_by_attr(id=s["c1"]).mini_of == s["p"]
        assert PuzzleJsonDb.get_minis(s["z"]) == []
        _assert_minis_in_one_hidden_group_of(s)
    finally:
        _cleanup(ids, groups)


async def test_a_swap_that_deletes_the_old_target_deletes_its_minis():
    ids, groups = [], []
    try:
        s = _build(ids, groups)
        svc = _service()
        group = TagGroupJsonDb.get_by_attr(id=s["g"])
        z = PuzzleJsonDb.get_by_attr(id=s["z"])
        _, _, deletion = await svc.make_group_target(
            None, make_hunt(id=live_hunt_id()), group, z, old_target="delete")

        assert deletion is not None
        for key in ("p", "c1", "c2"):
            assert not _exists(s[key]), key
        assert not _rows("SELECT id FROM tag_group WHERE target_puzzle_id = %s", (s["p"],))
        assert not _rows("SELECT id FROM tag_group WHERE hunt_id = %s AND type = %s"
                         " AND name = 'FollowP'", (live_hunt_id(), MINIMETA_GROUP_TYPE))
        assert PuzzleJsonDb.get_minis(s["z"]) == []
        assert _subpuzzles_into(s["g"]) == []
        assert TagGroupJsonDb.get_by_attr(id=s["g"]).target_puzzle_id == s["z"]
    finally:
        _cleanup(ids, groups)


async def test_a_convert_to_group_that_demotes_the_target_keeps_its_minis():
    ids, groups = [], []
    try:
        s = _build(ids, groups)
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        # No choice given: the target is kept (_demote_group_target, no new target).
        await _service().convert_to_type(None, make_hunt(id=live_hunt_id()), parent, "Group")

        group = TagGroupJsonDb.get_by_attr(id=s["g"])
        assert group.type == "Group" and not group.target_puzzle_id
        assert _exists(s["p"])
        _assert_minis_in_one_hidden_group_of(s)
    finally:
        _cleanup(ids, groups)


async def test_a_convert_to_group_that_deletes_the_target_takes_its_minis():
    ids, groups = [], []
    try:
        s = _build(ids, groups)
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        group = TagGroupJsonDb.get_by_attr(id=s["g"])
        guild = MagicMock(categories=[MagicMock(id=group.category_id)])
        guild.get_channel.return_value = None
        svc = _service()
        svc._safe_delete_channel = AsyncMock(return_value=True)
        svc.refresh_targets = AsyncMock(return_value=[])
        await svc.convert_to_type(guild, make_hunt(id=live_hunt_id()), parent, "Group",
                                  on_target="delete")

        for key in ("p", "c1", "c2"):
            assert not _exists(s[key]), key
        assert not _rows("SELECT id FROM tag_group WHERE target_puzzle_id = %s", (s["p"],))
        group = TagGroupJsonDb.get_by_attr(id=s["g"])
        assert group.type == "Group" and not group.target_puzzle_id
        assert _tag_rows(s["z"]) == [(s["g"], "none")]      # the other member stays
        assert _subpuzzles_into(s["g"]) == []
    finally:
        _cleanup(ids, groups)


# --- A puzzle with minis is made a visible group's target; its minis follow ----

def _build_unpromoted(ids, groups, *, round_target=None):
    """Round R (a bare Group, or targeted by *round_target* when given) with
    Parent (a member, owning a hidden group H with minis M1..M3) and, for the
    swap case, a round target X. Returns the ids."""
    r = _exec(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
        " VALUES (%s, %s, %s, %s, %s, 'active')",
        ("PromoteR", live_hunt_id(), round_target or 0,
         "Metapuzzle" if round_target else "Group", next(_channels)))
    groups.append(r)
    parent = _puzzle("PromoteParent"); ids.append(parent)
    _tag(r, parent, "none")
    hidden = TagGroupJsonDb.create_minimeta_group("PromoteParent", live_hunt_id(), parent)
    groups.append(hidden.id)
    _tag(hidden.id, parent, "target")
    minis = []
    for n in range(3):
        m = _puzzle(f"PromoteM{n}"); ids.append(m); minis.append(m)
        _tag(hidden.id, m, SUBPUZZLE_EDGE)
    return dict(r=r, p=parent, h=hidden.id, minis=minis)


async def test_a_puzzle_with_minis_made_a_target_takes_its_minis_into_the_group():
    ids, groups = [], []
    try:
        s = _build_unpromoted(ids, groups)
        svc = _service()
        seen = []
        svc.set_source_mode = AsyncMock(
            side_effect=lambda *a, **k: seen.append(sorted(_subpuzzles_into(s["r"]))))
        group = TagGroupJsonDb.get_by_attr(id=s["r"])
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        await svc.make_group_target(None, make_hunt(id=live_hunt_id()), group, parent,
                                    new_type="Metapuzzle")

        assert TagGroupJsonDb.get_by_attr(id=s["r"]).target_puzzle_id == s["p"]
        for m in s["minis"]:
            assert _tag_rows(m) == [(s["r"], SUBPUZZLE_EDGE)]
            assert PuzzleJsonDb.get_by_attr(id=m).mini_of == s["p"]
        assert _hidden_groups_of(s["p"]) == []
        assert not _rows("SELECT id FROM tag_group WHERE id = %s", (s["h"],))
        # The roll-up was rendered once, after the minis were already in R.
        assert seen == [sorted(s["minis"])]
        assert (s["r"], "target") in _tag_rows(s["p"])
    finally:
        _cleanup(ids, groups)


async def test_a_swap_to_a_puzzle_with_minis_moves_both_sets_of_minis():
    ids, groups = [], []
    try:
        # R already targeted by X, which has two minis of its own in R.
        x = _puzzle("PromoteX"); ids.append(x)
        s = _build_unpromoted(ids, groups, round_target=x)
        _tag(s["r"], x, "target")
        xminis = []
        for n in range(2):
            m = _puzzle(f"PromoteXM{n}"); ids.append(m); xminis.append(m)
            _tag(s["r"], m, SUBPUZZLE_EDGE)
        svc = _service()
        group = TagGroupJsonDb.get_by_attr(id=s["r"])
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        await svc.make_group_target(None, make_hunt(id=live_hunt_id()), group, parent,
                                    old_target="keep")

        assert TagGroupJsonDb.get_by_attr(id=s["r"]).target_puzzle_id == s["p"]
        assert sorted(_subpuzzles_into(s["r"])) == sorted(s["minis"])
        # X is kept: its minis left R for a hidden group of X's.
        hx = _hidden_groups_of(x)
        assert len(hx) == 1
        assert sorted(_subpuzzles_into(hx[0])) == sorted(xminis)
        assert _hidden_groups_of(s["p"]) == []
        assert [c.id for c in PuzzleJsonDb.get_minis(x)] == xminis
        assert [c.id for c in PuzzleJsonDb.get_minis(s["p"])] == s["minis"]
    finally:
        _cleanup(ids, groups)


async def test_converting_a_mini_is_refused_before_any_write():
    import pytest
    ids, groups = [], []
    try:
        s = _build_unpromoted(ids, groups)
        mini = PuzzleJsonDb.get_by_attr(id=s["minis"][0])
        groups_before = _rows("SELECT id FROM tag_group WHERE hunt_id = %s", (live_hunt_id(),))
        with pytest.raises(RuntimeError, match="is_mini"):
            await _service().convert_to_type(None, make_hunt(id=live_hunt_id()), mini,
                                             "Metapuzzle")
        assert _rows("SELECT id FROM tag_group WHERE hunt_id = %s", (live_hunt_id(),)) \
            == groups_before
        assert _tag_rows(s["minis"][0]) == [(s["h"], SUBPUZZLE_EDGE)]
    finally:
        _cleanup(ids, groups)


async def test_making_a_mini_a_group_target_is_still_refused():
    import pytest
    ids, groups = [], []
    try:
        s = _build_unpromoted(ids, groups)
        mini = s["minis"][0]
        _tag(s["r"], mini, "feeds")
        group = TagGroupJsonDb.get_by_attr(id=s["r"])
        with pytest.raises(RuntimeError, match="is_mini"):
            await _service().make_group_target(
                None, make_hunt(id=live_hunt_id()), group,
                PuzzleJsonDb.get_by_attr(id=mini), new_type="Metapuzzle")
        assert TagGroupJsonDb.get_by_attr(id=s["r"]).target_puzzle_id in (0, None)
    finally:
        _cleanup(ids, groups)


async def test_convert_to_type_promotes_a_puzzle_with_minis_in_place():
    ids, groups = [], []
    try:
        s = _build_unpromoted(ids, groups)
        svc = _service()
        svc.refresh_target = AsyncMock()
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        await svc.convert_to_type(None, make_hunt(id=live_hunt_id()), parent, "Metapuzzle")

        targeting = _rows("SELECT id, type FROM tag_group WHERE target_puzzle_id = %s", (s["p"],))
        assert len(targeting) == 1, targeting
        group_id, group_type = targeting[0]
        assert group_type == "Metapuzzle"               # visible, not Minimeta
        assert _hidden_groups_of(s["p"]) == []
        for m in s["minis"]:
            assert _tag_rows(m) == [(group_id, SUBPUZZLE_EDGE)]
            assert PuzzleJsonDb.get_by_attr(id=m).mini_of == s["p"]
        assert sorted(_subpuzzles_into(group_id)) == sorted(s["minis"])
        assert PuzzleJsonDb.get_by_attr(id=s["p"]).is_target
        svc.refresh_target.assert_awaited()
        assert svc.refresh_target.await_args.args[1].id == group_id
    finally:
        _cleanup(ids, groups)


async def test_a_swap_that_removes_the_old_target_leaves_its_minis_a_hidden_group():
    ids, groups = [], []
    try:
        # R is targeted by X (two minis of its own in R); Z is a plain member.
        x = _puzzle("RemoveX"); ids.append(x)
        s = _build_unpromoted(ids, groups, round_target=x)
        _tag(s["r"], x, "target")
        xminis = []
        for n in range(2):
            m = _puzzle(f"RemoveXM{n}"); ids.append(m); xminis.append(m)
            _tag(s["r"], m, SUBPUZZLE_EDGE)
        z = _puzzle("RemoveZ"); ids.append(z)
        _tag(s["r"], z, "feeds")
        svc = _service()
        group = TagGroupJsonDb.get_by_attr(id=s["r"])
        await svc.make_group_target(None, make_hunt(id=live_hunt_id()), group,
                                    PuzzleJsonDb.get_by_attr(id=z), old_target="remove")

        assert TagGroupJsonDb.get_by_attr(id=s["r"]).target_puzzle_id == z
        # X left R but still has its minis: they sit in a hidden group targeting X.
        hx = _hidden_groups_of(x)
        assert len(hx) == 1
        assert sorted(_subpuzzles_into(hx[0])) == sorted(xminis)
        assert _subpuzzles_into(s["r"]) == []
        assert [c.id for c in PuzzleJsonDb.get_minis(x)] == xminis
        # No empty Minimeta group is left behind: Z has no minis, so none for Z;
        # Parent (still a member of R) keeps its own, which still holds its three.
        assert _hidden_groups_of(z) == []
        assert _hidden_groups_of(s["p"]) == [s["h"]]
        assert sorted(_subpuzzles_into(s["h"])) == sorted(s["minis"])
    finally:
        _cleanup(ids, groups)
