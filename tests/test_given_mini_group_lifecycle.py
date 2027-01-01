"""A mini's hidden group (the one holding its parent's given answers) lives and dies
with the mini, whichever route deletes it.

LIVE MySQL (puzzlebot_test), the REAL store, in a throwaway hunt of its own (the
delete_hunt test deletes every puzzle of its hunt). Discord is absent (guild None)
and so are Sheets (the bot has no GoogleSheets cog, so _gsheet_cog returns None),
except in the solve comparison, where both are mocks and their calls are compared.
Each test deletes its rows in `finally`: groups, then puzzles, then the hunt.

Fixture: parent P holds given ARIEL, BAKER; minis M1, M2 are `subpuzzle`-tagged into
P's hidden group; ARIEL is placed on M1 (so M1 has a hidden group G1), BAKER on M2 (G2).
"""
import asyncio
import datetime
import itertools
import re
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from bot.core.notifier import build_feeder_announcement
from bot.store import PuzzleJsonDb, TagGroupJsonDb, mydb
from bot.store.puzzle_data import PuzzleData
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE, SUBPUZZLE_EDGE, TagGroupData
from tests.conftest import make_hunt

CHECK_SCRIPT = Path(__file__).resolve().parent.parent / "ops" / "subpuzzle" / "check-2a.sh"

# Unique channel ids: tag_group.category_id is UNIQUE, and a channel id names a puzzle.
_channels = itertools.count(9_500_000_000_000 + int(time.time()) % 1_000_000 * 1000)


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


def _new_hunt():
    return _exec("INSERT INTO hunts (name) VALUES (%s)", ("given-mini-group-lifecycle",))


def _cleanup(hunt_id):
    _exec("DELETE FROM tag_group WHERE hunt_id = %s", (hunt_id,))
    _exec("DELETE FROM puzzles WHERE hunt_id = %s", (hunt_id,))
    _exec("DELETE FROM hunts WHERE id = %s", (hunt_id,))


def _puzzle(hunt_id, name):
    return _exec("INSERT INTO puzzles (hunt_id, name, channel_id) VALUES (%s, %s, %s)",
                 (hunt_id, name, next(_channels)))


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


def _hunt(hunt_id):
    return make_hunt(id=hunt_id, google_sheet_id=None, solved_sheet_id=None)


async def _build(svc, hunt_id, *, parent="Soup", minis=("Split Pea", "Oxtail"),
                 given=("ARIEL", "BAKER"), place=True):
    """P with its hidden group and minis; given answers; answer i placed on mini i."""
    p = _puzzle(hunt_id, parent)
    mini_ids = [_puzzle(hunt_id, name) for name in minis]
    hidden = TagGroupJsonDb.create_minimeta_group(parent, hunt_id, p)
    _tag(hidden.id, p, "target")
    for mid in mini_ids:
        _tag(hidden.id, mid, SUBPUZZLE_EDGE)
    if given:
        PuzzleJsonDb.add_given_answers(p, list(given), None)
    parent_obj = PuzzleJsonDb.get_by_attr(id=p)
    answers = {a.answer: a.id for a in parent_obj.given_answers}
    if place:
        for text, mid in zip(given, mini_ids):
            await svc.place_given_answer(_hunt(hunt_id), parent_obj,
                                         PuzzleJsonDb.get_by_attr(id=mid), answers[text],
                                         only=False)
    return dict(p=p, minis=mini_ids, hidden=hidden.id, answers=answers,
                groups=[_group_id(mid) for mid in mini_ids])


def _group_id(pid):
    g = TagGroupJsonDb.get_minimeta_group(pid)
    return g.id if g is not None else None


def _placements(answer_id):
    return sorted(r[0] for r in _rows(
        "SELECT tag_group_id FROM answer_placements WHERE answer_id = %s", (answer_id,)))


def _given_texts(pid):
    return [r[0] for r in _rows(
        "SELECT answer FROM puzzle_answers WHERE puzzle_id = %s AND `given` = 1"
        " ORDER BY position, id", (pid,))]


def _minimeta_targets(pids):
    ids = ", ".join(str(int(i)) for i in pids)
    return [r[0] for r in _rows(
        f"SELECT target_puzzle_id FROM tag_group WHERE type = %s"
        f" AND target_puzzle_id IN ({ids})", (MINIMETA_GROUP_TYPE,))]


def _exists(pid):
    return bool(_rows("SELECT id FROM puzzles WHERE id = %s", (pid,)))


# --- the fixture itself -----------------------------------------------------

async def test_the_fixture_gives_each_placed_mini_a_group():
    h = _new_hunt()
    try:
        s = await _build(_service(), h)
        g1, g2 = s["groups"]
        assert g1 and g2 and g1 != g2 and s["hidden"] not in (g1, g2)
        assert _placements(s["answers"]["ARIEL"]) == [g1]
        assert _placements(s["answers"]["BAKER"]) == [g2]
        # The mini is the group's target, by a `target` tag; nothing is tagged into it.
        for mid, gid in zip(s["minis"], s["groups"]):
            assert sorted(_rows("SELECT puzzle_id, edge_type FROM tags WHERE tag_group_id = %s",
                                (gid,))) == [(mid, "target")]
    finally:
        _cleanup(h)


# --- deletes ----------------------------------------------------------------

async def test_deleting_one_mini_drops_its_group_and_keeps_the_given_answers():
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h)
        m1, m2 = s["minis"]
        await svc.delete_mini(None, _hunt(h), PuzzleJsonDb.get_by_attr(id=m1))
        assert not _exists(m1)
        assert TagGroupJsonDb.get_minimeta_group(m1) is None
        assert _placements(s["answers"]["ARIEL"]) == []
        assert _placements(s["answers"]["BAKER"]) == [s["groups"][1]]
        assert _given_texts(s["p"]) == ["ARIEL", "BAKER"]
        # The parent still has M2: its own hidden group stays, as does M2's.
        assert TagGroupJsonDb.get_minimeta_group(s["p"]).id == s["hidden"]
        assert _group_id(m2) == s["groups"][1]
    finally:
        _cleanup(h)


async def test_deleting_all_minis_drops_every_group():
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h)
        assert await svc.delete_minis(None, _hunt(h), PuzzleJsonDb.get_by_attr(id=s["p"])) == 2
        assert _minimeta_targets(s["minis"]) == []
        assert _placements(s["answers"]["ARIEL"]) == []
        assert _placements(s["answers"]["BAKER"]) == []
        assert _given_texts(s["p"]) == ["ARIEL", "BAKER"]
    finally:
        _cleanup(h)


async def test_deleting_the_parent_leaves_no_hidden_group():
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h)
        await svc.delete_puzzle(None, _hunt(h), PuzzleJsonDb.get_by_attr(id=s["p"]))
        assert not any(_exists(pid) for pid in [s["p"], *s["minis"]])
        assert _minimeta_targets([s["p"], *s["minis"]]) == []
    finally:
        _cleanup(h)


async def test_deleting_a_group_that_takes_the_parent():
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h)
        # A plain group V holding P (only there), deleted with its puzzles.
        v = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id,"
                  " status) VALUES (%s, %s, 0, 'Group', %s, 'active')",
                  ("SoupRound", h, next(_channels)))
        _tag(v, s["p"], "none")
        await svc.delete_round(None, _hunt(h), TagGroupJsonDb.get_by_attr(id=v),
                               keep_puzzles=False)
        assert not any(_exists(pid) for pid in [s["p"], *s["minis"]])
        assert _minimeta_targets([s["p"], *s["minis"]]) == []
    finally:
        _cleanup(h)


async def test_a_narrow_group_delete_keeps_the_parent_and_its_minis_groups():
    """The keeper for the test above: keep_puzzles=True relocates P, so its minis and
    their groups stay."""
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h)
        v = _exec("INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id,"
                  " status) VALUES (%s, %s, 0, 'Group', %s, 'active')",
                  ("SoupRound", h, next(_channels)))
        _tag(v, s["p"], "none")
        await svc.delete_round(None, _hunt(h), TagGroupJsonDb.get_by_attr(id=v))
        assert all(_exists(pid) for pid in [s["p"], *s["minis"]])
        assert [_group_id(m) for m in s["minis"]] == s["groups"]
    finally:
        _cleanup(h)


async def test_a_parents_delete_that_fails_on_a_mini_leaves_no_mini_without_its_parent():
    """The delete stops there: the parent, that mini and its group are all still
    in place, and asking again finishes."""
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h)
        m1 = s["minis"][0]
        real, broken = svc.delete_puzzle, [True]

        async def delete(guild, hunt, puzzle, **kw):
            if puzzle.id == m1 and broken[0]:
                raise RuntimeError("sheets down")
            return await real(guild, hunt, puzzle, **kw)
        svc.delete_puzzle = delete
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        _deletion, all_gone, _error = await svc._delete_old_target(None, _hunt(h), parent)
        assert all_gone is False
        assert _exists(s["p"]) and _exists(m1)
        assert PuzzleJsonDb.get_by_attr(id=m1).mini_of == s["p"]
        assert _group_id(m1) == s["groups"][0]

        broken[0] = False
        _deletion, all_gone, _error = await svc._delete_old_target(None, _hunt(h), parent)
        assert all_gone is True
        assert not any(_exists(pid) for pid in [s["p"], *s["minis"]])
        assert _minimeta_targets([s["p"], *s["minis"]]) == []
    finally:
        _cleanup(h)


async def test_deleting_the_hunt_leaves_no_hidden_group():
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h)
        await svc.delete_hunt(None, _hunt(h))
        assert _minimeta_targets([s["p"], *s["minis"]]) == []
        assert not _rows("SELECT id FROM tag_group WHERE hunt_id = %s", (h,))
    finally:
        _cleanup(h)


# --- solve and rename -------------------------------------------------------

async def test_solving_a_mini_with_a_group_sets_the_groups_status_and_is_target_stays_false():
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h)
        m1 = s["minis"][0]
        await svc.solve(None, _hunt(h), PuzzleJsonDb.get_by_attr(id=m1), "STEW")
        mini = PuzzleJsonDb.get_by_attr(id=m1)
        group = TagGroupJsonDb.get_minimeta_group(m1)
        assert group.status == "solved"
        assert group.solve_time == mini.solve_time
        assert mini.is_target is False
        assert mini.is_minimeta is False
        assert mini.mini_of == s["p"]
        # Placements are untouched by the solve.
        assert _placements(s["answers"]["ARIEL"]) == [s["groups"][0]]
        await svc.unsolve(None, _hunt(h), PuzzleJsonDb.get_by_attr(id=m1))
        group = TagGroupJsonDb.get_minimeta_group(m1)
        assert (group.status, group.solve_time) == ("active", None)
    finally:
        _cleanup(h)


def _recorder():
    """A guild, a Sheets cog and a notifier, all mocks, whose calls are compared."""
    thread = MagicMock(spec=discord.Thread)
    thread.edit = AsyncMock()
    thread.send = AsyncMock()
    guild = MagicMock()
    guild.get_channel_or_thread.return_value = thread
    guild.get_channel.return_value = thread
    gsheet = AsyncMock()
    notifier = AsyncMock()   # every notifier method is awaited
    return guild, thread, gsheet, notifier


def _normalised(calls, ids):
    """The calls with the two setups' ids and objects replaced by their roles."""
    def norm(v):
        if isinstance(v, bool) or v is None:
            return v
        if isinstance(v, int):
            return ids.get(v, v)
        if isinstance(v, str):
            # Whole numbers only, longest first: a small row id's digits can turn
            # up inside a clock-seeded channel id, and a plain replace then
            # mangled "<#9500717035>" into "<#9500717M>" in one setup only.
            for raw, role in sorted(ids.items(), key=lambda kv: -len(str(kv[0]))):
                v = re.sub(rf"(?<!\d){re.escape(str(raw))}(?!\d)", str(role), v)
            return v
        if isinstance(v, PuzzleData):
            return ("puzzle", ids.get(v.id, v.id))
        if isinstance(v, TagGroupData):
            return ("group", ids.get(v.target_puzzle_id, v.target_puzzle_id))
        if isinstance(v, datetime.datetime):
            return "datetime"
        if isinstance(v, (list, tuple, set)):
            return [norm(x) for x in v]
        if isinstance(v, dict):
            return {k: norm(x) for k, x in v.items()}
        return type(v).__name__
    return [(name, [norm(a) for a in args], {k: norm(x) for k, x in kwargs.items()})
            for name, args, kwargs in calls]


async def test_a_mini_with_a_given_group_solves_exactly_as_one_without():
    """Same solve, two identical setups but for the given group: the Discord, Sheets
    and notifier calls and the announcement text are the same."""
    h = _new_hunt()
    # A solve's board push carries a line picked at random (bot/core/solve_lines.py):
    # pinned, so the two runs' notifier calls can be compared exactly.
    pick = patch("bot.core.solve_lines.random.choice", lambda lines: lines[0])
    pick.start()
    try:
        svc = _service()
        # The parent's own matching tab (stage 3) is refreshed in the background,
        # and only for the setup holding given answers: recorded as a schedule
        # (never run, so it cannot land in the mocks below) and compared apart.
        given_schedule = MagicMock()
        svc.schedule_given_matching = given_schedule   # type: ignore[method-assign]
        with_group = await _build(svc, h, given=("ARIEL",), minis=("Oxtail",))
        without = await _build(svc, h, given=(), minis=("Oxtail",), place=False)
        assert with_group["groups"][0] is not None and without["groups"][0] is None
        recorded = []
        given_runs = []
        for s in (with_group, without):
            guild, thread, gsheet, notifier = _recorder()
            svc.notifier = notifier
            svc._gsheet_cog = lambda hunt, gsheet=gsheet: gsheet   # type: ignore[method-assign]
            # The Meta Matching refresh runs as a background task (and reads the cog
            # in hand when it runs): recorded as a call, not run, so it cannot land
            # in the other setup's mocks.
            matching_refresh = AsyncMock()
            svc.refresh_matching_tab_safe = matching_refresh   # type: ignore[method-assign]
            given_schedule.reset_mock()
            mini = PuzzleJsonDb.get_by_attr(id=s["minis"][0])
            assert await svc.solve(guild, _hunt(h), mini, "STEW") is True
            await asyncio.sleep(0)
            channel_ids = {PuzzleJsonDb.get_by_attr(id=pid).channel_id: role
                           for pid, role in ((s["p"], "P_CHANNEL"),
                                             (s["minis"][0], "M_CHANNEL"))}
            ids = {s["p"]: "P", s["minis"][0]: "M", s["hidden"]: "P_GROUP", **channel_ids}
            if s["groups"][0] is not None:
                ids[s["groups"][0]] = "M_GROUP"
            # The text the Discord notifier would post for each announcement.
            said = [build_feeder_announcement(c.args[1], *c.args[3:6], **c.kwargs)
                    for c in notifier.feeder_answer_changed.call_args_list]
            recorded.append(dict(
                guild=_normalised(guild.mock_calls, ids),
                gsheet=_normalised(gsheet.mock_calls, ids),
                notifier=_normalised(notifier.mock_calls, ids),
                matching=matching_refresh.await_count,
                said=[_normalised([("text", (t,), {})], ids) for t in said]))
            given_runs.append([c.args[1] for c in given_schedule.call_args_list])
        a, b = recorded
        assert a["guild"] and a["gsheet"] and a["said"], \
            "the solve made Discord and Sheets calls and announced"
        assert a["said"] == [[("text", ["✅ <#M_CHANNEL> solved: `STEW`"], {})]]
        assert a == b
        assert given_runs == [[with_group["p"]], []]
    finally:
        pick.stop()
        _cleanup(h)


async def test_renaming_a_mini_renames_its_group():
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h)
        m1 = s["minis"][0]
        await svc.rename_puzzle(None, _hunt(h), PuzzleJsonDb.get_by_attr(id=m1), "Pea Soup")
        assert TagGroupJsonDb.get_minimeta_group(m1).name == "Pea Soup"
        assert TagGroupJsonDb.get_minimeta_group(s["p"]).name == "Soup"
    finally:
        _cleanup(h)


# --- the group checks -------------------------------------------------------

def _script_query(name):
    """The SQL assigned to *name* in ops/subpuzzle/check-2a.sh (NAME="...";")."""
    text = CHECK_SCRIPT.read_text()
    m = re.search(rf'^{name}="(.*?;)"$', text, re.S | re.M)
    assert m, f"{name} not found in {CHECK_SCRIPT}"
    return m.group(1)


MUST_BE_EMPTY = ("CHECK_078", "GROUP_CHECK_078", "CHECK_079")


def _check_rows(ids, group_ids):
    """Each must-be-empty query's rows touching this fixture (the shared database
    may hold other hunts' rows; they are not this test's to judge)."""
    found = {}
    for name in MUST_BE_EMPTY:
        rows = [r for r in _rows(_script_query(name))
                if any(v in ids or v in group_ids for v in r[1:] if isinstance(v, int))
                or (name == "CHECK_078" and r[0] in ids)]
        found[name] = rows
    return found


async def test_group_checks_pass():
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h)
        ids = {s["p"], *s["minis"]}
        groups = {s["hidden"], *s["groups"]}
        assert _check_rows(ids, groups) == {name: [] for name in MUST_BE_EMPTY}
        # Still empty once a mini (and so its group) is solved.
        await svc.solve(None, _hunt(h), PuzzleJsonDb.get_by_attr(id=s["minis"][0]), "STEW")
        assert _check_rows(ids, groups) == {name: [] for name in MUST_BE_EMPTY}
    finally:
        _cleanup(h)


async def test_group_checks_still_report_a_bad_mini_group():
    """The checks are not blind to a mini's group: a second one, and one out of step
    with its mini's name, are still reported."""
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h)
        m1 = s["minis"][0]
        extra = TagGroupJsonDb.create_minimeta_group("Wrong Name", h, m1)
        _tag(extra.id, m1, "target")
        found = _check_rows({s["p"], *s["minis"]}, {s["hidden"], *s["groups"], extra.id})
        problems = sorted({r[0] for r in found["GROUP_CHECK_078"] + found["CHECK_079"]})
        assert problems == ["hidden group out of step", "more than one Minimeta group"]
    finally:
        _cleanup(h)


async def test_group_checks_still_report_a_parents_group_with_no_subpuzzle_tag():
    """The "no subpuzzle tag" exclusion is for a group whose target is itself a mini; a
    hidden group of an ordinary puzzle with no subpuzzle member is still reported."""
    h = _new_hunt()
    try:
        ordinary = _puzzle(h, "Plain")
        g = TagGroupJsonDb.create_minimeta_group("Plain", h, ordinary)
        _tag(g.id, ordinary, "target")
        found = _check_rows({ordinary}, {g.id})
        assert [r[0] for r in found["GROUP_CHECK_078"]] == ["no subpuzzle tag"]
    finally:
        _cleanup(h)


# --- a given-answer write keeps what is placed -------------------------------

async def test_given_writes_keep_the_placements_the_response_reports():
    """edit / add / remove of a given answer reload the parent's given answers; the
    reload must carry the placements, or given_placed_on reads everything as unplaced."""
    h = _new_hunt()
    try:
        svc = _service()
        s = await _build(svc, h, minis=("Oxtail",), given=("ARIEL", "BAKER"),
                         place=False)
        oxtail = PuzzleJsonDb.get_by_attr(id=s["minis"][0])
        parent = PuzzleJsonDb.get_by_attr(id=s["p"])
        ariel, baker = s["answers"]["ARIEL"], s["answers"]["BAKER"]
        await svc.place_given_answer(_hunt(h), parent, oxtail, ariel, only=False)
        want = {ariel: [oxtail.id], baker: []}
        assert svc.given_placed_on(parent) == want

        await svc.edit_given_answer(_hunt(h), parent, baker, "BAKERY")
        assert svc.given_placed_on(parent) == want
        added = await svc.add_given_answers(_hunt(h), parent, ["CAROL"])
        assert svc.given_placed_on(parent) == {**want, added[0].id: []}
        await svc.remove_given_answer(_hunt(h), parent, baker)
        assert svc.given_placed_on(parent) == {ariel: [oxtail.id], added[0].id: []}
    finally:
        _cleanup(h)
