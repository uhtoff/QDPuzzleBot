"""Web routes that place a puzzle's given answers on its minis, and the board payload
that says where each is placed (given answers, stage 2).

Routes: mocked service, store and lock. Payload: the fake query dispatcher, plus one
LIVE (puzzlebot_test) test whose rows are deleted in `finally`.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.given import GivenOnMini
from bot.store.answer_data import AnswerData
from bot.store.tag_group_data import TagGroupData
from bot.web import data
from tests.conftest import make_puzzle, make_web_app, start_patches, stop_patches
from tests.test_hunt_puzzles_payload import _Dispatcher, _row
from tests.test_web_mini_reads_live_db import _board, _build, _cleanup, _exec


def _ctx():
    return {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}


def _parent():
    p = make_puzzle(id=9, name="Split")
    p.given_answers = [AnswerData(id=1, answer="ARIEL", position=1),
                       AnswerData(id=2, answer="BAKER", position=2)]
    return p


def _mini(pid, name):
    return make_puzzle(id=pid, name=name, mini_of=9)


SPLIT_PEA, OXTAIL = _mini(31, "Split Pea"), _mini(32, "Oxtail")


@pytest.fixture
def web():
    cog = MagicMock()
    svc = cog.service
    for name in ("place_given_answer", "unplace_given_answer", "clear_given_placements",
                 "set_given_feeds_nothing", "set_given_expected"):
        setattr(svc, name, AsyncMock())
    svc.place_given_answer.return_value = True
    svc.get_minis.side_effect = lambda pid: [SPLIT_PEA, OXTAIL]
    svc.given_placed_on.return_value = {1: [31], 2: [31, 32]}
    app = make_web_app("actions", cog=cog)
    pdb = MagicMock()
    pdb.get_by_attr.return_value = _parent()
    tdb = MagicMock()
    tdb.get_given_groups.return_value = {
        31: TagGroupData(id=5, name="h", expected_feeding_answers=2,
                         expected_feeding_answers_confirmed=True)}
    tdb.get_minimeta_group.return_value = TagGroupData(
        id=5, name="h", expected_feeding_answers=2, expected_feeding_answers_confirmed=False)
    audit = AsyncMock()
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(_ctx(), None))),
        patch("bot.web.actions._audit", audit),
        patch("bot.store.HuntJsonDb", MagicMock(get_by_attr=MagicMock(
            return_value=SimpleNamespace(id=10, uid="U1")))),
        patch("bot.store.PuzzleJsonDb", pdb),
        patch("bot.store.TagGroupJsonDb", tdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), cog=cog, svc=svc, pdb=pdb,
                              tdb=tdb, audit=audit)
    finally:
        stop_patches(patches)


async def _place(web, body, aid=1):
    resp = await web.client.post(f"/api/puzzles/9/given/{aid}/placement", json=body)
    return resp.status_code, await resp.get_json()


async def _feeds(web, body, aid=1):
    resp = await web.client.post(f"/api/puzzles/9/given/{aid}/feeds_nothing", json=body)
    return resp.status_code, await resp.get_json()


async def _expected(web, body, pid=32):
    resp = await web.client.post(f"/api/puzzles/{pid}/given_expected", json=body)
    return resp.status_code, await resp.get_json()


# --- placement -------------------------------------------------------------

async def test_add_places_and_answers_with_the_state(web):
    status, body = await _place(web, {"mini_id": 32, "mode": "add"})
    assert status == 200
    web.svc.place_given_answer.assert_awaited_once()
    args = web.svc.place_given_answer.await_args
    assert args.args[1].id == 9 and args.args[2] is OXTAIL and args.args[3] == 1
    assert args.kwargs == {"only": False}
    assert [(g["answer"], g["placed_on"]) for g in body["given_answers"]] == [
        ("ARIEL", [31]), ("BAKER", [31, 32])]
    assert set(body["given_answers"][0]) == {
        "id", "answer", "position", "feeds_nothing", "placed_on"}
    assert body["minis"] == [
        {"id": 31, "given_expected": 2, "given_expected_confirmed": True},
        {"id": 32, "given_expected": None, "given_expected_confirmed": True}]
    assert web.audit.await_args.args[0] == "given_placement"
    assert web.audit.await_args.kwargs["detail"] == "add ARIEL -> Oxtail"


async def test_only_moves_between_minis(web):
    status, _ = await _place(web, {"mini_id": 32, "mode": "only"})
    assert status == 200
    args = web.svc.place_given_answer.await_args
    assert args.args[1].id == 9 and args.args[2] is OXTAIL and args.args[3] == 1
    assert args.kwargs == {"only": True}
    assert web.audit.await_args.kwargs["detail"] == "only ARIEL -> Oxtail"


async def test_remove_and_clear(web):
    status, _ = await _place(web, {"mini_id": 31, "mode": "remove"})
    assert status == 200
    args = web.svc.unplace_given_answer.await_args
    assert args.args[2] is SPLIT_PEA and args.args[3] == 1
    assert web.audit.await_args.kwargs["detail"] == "remove ARIEL -> Split Pea"
    status, _ = await _place(web, {"mode": "clear"})
    assert status == 200
    args = web.svc.clear_given_placements.await_args
    assert args.args[1].id == 9 and args.args[2] == 1
    assert web.audit.await_args.kwargs["detail"] == "clear ARIEL"


async def test_a_placement_that_changed_nothing_is_not_audited(web):
    web.svc.place_given_answer.return_value = False
    status, _ = await _place(web, {"mini_id": 32, "mode": "add"})
    assert status == 200
    web.audit.assert_not_awaited()


@pytest.mark.parametrize("body", [
    {"mode": "sideways", "mini_id": 31}, {"mini_id": 31}, {}])
async def test_bad_mode(web, body):
    assert await _place(web, body) == (400, {"error": "bad_mode"})
    web.svc.place_given_answer.assert_not_awaited()


@pytest.mark.parametrize("body", [
    {"mode": "add"}, {"mode": "only", "mini_id": "31"}, {"mode": "remove", "mini_id": True},
    {"mode": "add", "mini_id": 999}])
async def test_bad_mini(web, body):
    assert await _place(web, body) == (400, {"error": "bad_mini"})
    web.svc.place_given_answer.assert_not_awaited()
    web.svc.unplace_given_answer.assert_not_awaited()


async def test_not_placed_and_given_on_mini_and_not_found(web):
    web.svc.unplace_given_answer.side_effect = ValueError("not placed")
    assert await _place(web, {"mini_id": 31, "mode": "remove"}) == (
        400, {"error": "not_placed"})
    web.svc.place_given_answer.side_effect = GivenOnMini()
    assert await _place(web, {"mini_id": 31, "mode": "add"}) == (
        400, {"error": "given_on_mini"})
    web.svc.place_given_answer.side_effect = LookupError(7)
    assert await _place(web, {"mini_id": 31, "mode": "add"}, aid=7) == (
        404, {"error": "given_not_found"})
    web.pdb.get_by_attr.return_value = None
    assert await _place(web, {"mini_id": 31, "mode": "add"}) == (
        404, {"error": "puzzle_not_found"})
    web.audit.assert_not_awaited()


async def test_placement_holds_the_parent_and_minis_locks_and_loads_inside(web):
    events = []

    class _Lock:
        async def __aenter__(self):
            events.append("enter")

        async def __aexit__(self, *a):
            events.append("exit")

    web.pdb.get_by_attr.side_effect = lambda **kw: (events.append("load"), _parent())[1]

    def minis(pid):
        events.append("minis")
        return [SPLIT_PEA, OXTAIL]
    web.svc.get_minis.side_effect = minis

    async def write(*a, **kw):
        events.append("write")
        return True
    web.svc.place_given_answer.side_effect = write
    ids = []
    with patch("bot.web.actions.puzzles_lock", lambda i: (ids.append(i), _Lock())[1]), \
            patch("bot.web.actions.with_minis_lock_ids", lambda pid: ("ids", pid)):
        status, _ = await _place(web, {"mini_id": 32, "mode": "add"})
    assert status == 200
    assert ids == [("ids", 9)]
    # the last "minis" is the response being built, still inside the lock
    assert events == ["enter", "load", "minis", "write", "minis", "exit"]


async def test_the_mini_handed_to_the_service_is_read_inside_the_lock(web):
    """A mini that stops being a mini of this parent between the request and the
    lock is not passed on: it is looked up in the minis read under the lock."""
    reads = []

    def minis(pid):
        reads.append(pid)
        return [SPLIT_PEA] if len(reads) == 1 else [SPLIT_PEA, OXTAIL]
    web.svc.get_minis.side_effect = minis
    assert await _place(web, {"mini_id": 32, "mode": "add"}) == (400, {"error": "bad_mini"})
    web.svc.place_given_answer.assert_not_awaited()


# --- feeds nothing ----------------------------------------------------------

async def test_feeds_nothing_on_and_off(web):
    status, body = await _feeds(web, {"on": True})
    assert status == 200 and "minis" in body
    args = web.svc.set_given_feeds_nothing.await_args
    assert args.args[1].id == 9 and args.args[2:] == (1, True)
    assert web.audit.await_args.args[0] == "given_feeds_nothing"
    assert web.audit.await_args.kwargs["detail"] == "on ARIEL"
    await _feeds(web, {"on": False})
    assert web.audit.await_args.kwargs["detail"] == "off ARIEL"


async def test_feeds_nothing_errors(web):
    assert await _feeds(web, {"on": "yes"}) == (400, {"error": "bad_request"})
    assert await _feeds(web, {}) == (400, {"error": "bad_request"})
    web.svc.set_given_feeds_nothing.side_effect = LookupError(1)
    assert await _feeds(web, {"on": True}) == (404, {"error": "given_not_found"})
    web.svc.set_given_feeds_nothing.side_effect = GivenOnMini()
    assert await _feeds(web, {"on": True}) == (400, {"error": "given_on_mini"})
    web.pdb.get_by_attr.return_value = None
    assert await _feeds(web, {"on": True}) == (404, {"error": "puzzle_not_found"})


# --- expected count ---------------------------------------------------------

async def test_expected_sets_a_count_and_audits(web):
    web.pdb.get_by_attr.return_value = OXTAIL
    status, body = await _expected(web, {"count": 9, "guess": True})
    assert status == 200
    assert body == {"given_expected": 2, "given_expected_confirmed": False}
    args = web.svc.set_given_expected.await_args
    assert args.args[1] is OXTAIL and args.args[2] == 9 and args.kwargs == {"confirmed": False}
    assert web.audit.await_args.args[0] == "given_expected"
    assert web.audit.await_args.kwargs["detail"] == "Oxtail: 9?"


async def test_expected_null_clears_and_confirmed_is_the_default(web):
    web.pdb.get_by_attr.return_value = OXTAIL
    web.tdb.get_minimeta_group.return_value = None
    status, body = await _expected(web, {"count": None})
    assert (status, body) == (200, {"given_expected": None, "given_expected_confirmed": True})
    args = web.svc.set_given_expected.await_args
    assert args.args[2] is None and args.kwargs == {"confirmed": True}
    await _expected(web, {"count": 4})
    assert web.audit.await_args.kwargs["detail"] == "Oxtail: 4"


@pytest.mark.parametrize("body", [{}, {"count": 0}, {"count": 201}, {"count": True},
                                  {"count": "3"}, {"count": 2.5}])
async def test_expected_bad_count(web, body):
    web.pdb.get_by_attr.return_value = OXTAIL
    assert await _expected(web, body) == (400, {"error": "bad_count", "max": 200})
    web.svc.set_given_expected.assert_not_awaited()


async def test_expected_errors(web):
    web.pdb.get_by_attr.return_value = _parent()  # not a mini
    assert await _expected(web, {"count": 3}, pid=9) == (400, {"error": "not_a_mini"})
    web.pdb.get_by_attr.return_value = OXTAIL
    web.svc.set_given_expected.side_effect = ValueError("no given answers")
    assert await _expected(web, {"count": 3}) == (400, {"error": "no_given_answers"})
    web.svc.set_given_expected.side_effect = ValueError("not a mini")
    assert await _expected(web, {"count": 3}) == (400, {"error": "not_a_mini"})
    web.pdb.get_by_attr.return_value = None
    assert await _expected(web, {"count": 3}) == (404, {"error": "puzzle_not_found"})
    web.audit.assert_not_awaited()


async def test_expected_holds_the_minis_lock_and_loads_inside(web):
    events = []

    class _Lock:
        async def __aenter__(self):
            events.append("enter")

        async def __aexit__(self, *a):
            events.append("exit")

    web.pdb.get_by_attr.side_effect = lambda **kw: (events.append("load"), OXTAIL)[1]
    locked = []
    with patch("bot.web.actions.puzzle_lock", lambda i: (locked.append(i), _Lock())[1]):
        status, _ = await _expected(web, {"count": 3})
    assert status == 200 and locked == [32]
    assert events == ["enter", "load", "exit"]


# --- the board payload ------------------------------------------------------

def _board_rows():
    main = [_row(id=1, name="Split Pea Soup"),
            _row(id=2, name="Meta", tag_group_id=5, tag_group_name="Round",
                 tag_group_group_code="R", tag_edge_type="feeds")]
    minis = [{"id": 11, "name": "Split Pea", "solved": 0, "solution": None,
              "channel_id": 5, "mini_of": 1},
             {"id": 12, "name": "Oxtail", "solved": 0, "solution": None,
              "channel_id": 6, "mini_of": 1}]
    given = [{"id": 21, "puzzle_id": 1, "answer": "ARIEL", "position": 1},
             {"id": 22, "puzzle_id": 1, "answer": "BAKER", "position": 2},
             {"id": 23, "puzzle_id": 1, "answer": "CAROL", "position": 3}]
    own = [{"id": 31, "puzzle_id": 2, "answer": "PLUM", "position": 1}]
    return dict(main=main, minis=minis, given=given, answers=own)


HIDDEN = [{"id": 101, "target_puzzle_id": 11, "expected_feeding_answers": 2,
           "expected_feeding_answers_confirmed": 1},
          {"id": 102, "target_puzzle_id": 12, "expected_feeding_answers": None,
           "expected_feeding_answers_confirmed": 1}]
PLACED = [{"answer_id": 21, "tag_group_id": 101}, {"answer_id": 22, "tag_group_id": 101},
          {"answer_id": 22, "tag_group_id": 102}]


async def _payload(**kw):
    fake = _Dispatcher(**kw)
    with patch.object(data, "fetch_all", fake):
        return await data.get_hunt_puzzles(
            {"id": 10, "google_sheet_id": "LIVE", "solved_sheet_id": "SOLVED"}, "123")


async def test_payload_placed_on_and_given_expected():
    out = await _payload(**_board_rows(), hidden_groups=HIDDEN, given_placements=PLACED)
    parent = next(p for p in out if p["id"] == 1)
    assert [(a["answer"], a["placed_on"]) for a in parent["given_answers"]] == [
        ("ARIEL", [11]), ("BAKER", [11, 12]), ("CAROL", [])]
    assert [(m["name"], m["given_expected"], m["given_expected_confirmed"])
            for m in parent["mini_puzzles"]] == [("Split Pea", 2, True), ("Oxtail", None, True)]


async def test_payload_a_mini_with_no_hidden_group_reads_null_and_true():
    out = await _payload(**_board_rows())
    parent = next(p for p in out if p["id"] == 1)
    assert [(m["given_expected"], m["given_expected_confirmed"])
            for m in parent["mini_puzzles"]] == [(None, True), (None, True)]
    assert [a["placed_on"] for a in parent["given_answers"]] == [[], [], []]


async def test_payload_groups_are_unchanged_by_given_placements():
    plain = await _payload(**_board_rows())
    placed = await _payload(**_board_rows(), hidden_groups=HIDDEN, given_placements=PLACED)

    def groups(out):
        return [(p["id"], p["rounds"], p["answers"]) for p in out]
    assert groups(placed) == groups(plain)
    assert all(g["id"] not in (101, 102) and g["group_type"] != "Minimeta"
               for p in placed for g in p["rounds"])


def test_live_payload_places_given_answers_on_minis_and_hides_the_groups():
    ids = []
    try:
        s = _build(ids)
        a1 = _exec("INSERT INTO puzzle_answers (puzzle_id, answer, position, `given`)"
                   " VALUES (%s, 'ARIEL', 1, 1)", (s["p"],))
        a2 = _exec("INSERT INTO puzzle_answers (puzzle_id, answer, position, `given`)"
                   " VALUES (%s, 'BAKER', 2, 1)", (s["p"],))
        from bot.store.tag_group_data import MINIMETA_GROUP_TYPE
        from tests.conftest import live_hunt_id
        g = {}
        for key in ("c1", "c2"):
            g[key] = _exec(
                "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id,"
                " status, expected_feeding_answers, expected_feeding_answers_confirmed)"
                " VALUES ('WmHidden', %s, %s, %s, NULL, 'active', %s, %s)",
                (live_hunt_id(), s[key], MINIMETA_GROUP_TYPE,
                 2 if key == "c1" else None, 0 if key == "c1" else 1))
        for aid, key in ((a1, "c1"), (a2, "c1"), (a2, "c2")):
            _exec("INSERT INTO answer_placements (answer_id, tag_group_id) VALUES (%s, %s)",
                  (aid, g[key]))
        _, by_id = _board(s)
        parent = by_id[s["p"]]
        assert [(a["answer"], a["placed_on"]) for a in parent["given_answers"]] == [
            ("ARIEL", [s["c1"]]), ("BAKER", [s["c1"], s["c2"]])]
        assert [(m["id"], m["given_expected"], m["given_expected_confirmed"])
                for m in parent["mini_puzzles"]] == [
            (s["c1"], 2, False), (s["c2"], None, True)]
        hidden = {g["c1"], g["c2"], s["gp"]}
        for p in by_id.values():
            assert all(r["id"] not in hidden and r["group_type"] != "Minimeta"
                       for r in p["rounds"])
    finally:
        if ids:
            id_list = ", ".join(str(int(i)) for i in ids)
            _exec(f"DELETE FROM puzzle_answers WHERE puzzle_id IN ({id_list})")
        _cleanup(ids)
