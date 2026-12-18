"""What schedules a puzzle's given-answers matching tab, and the per-puzzle
debounce (refresh_given_matching_safe / schedule_given_matching).

Mocked DAOs. Pure Meta Soup (id 1) holds given ARIEL, BAKER, CAROL; its minis are
Split Pea (#1, id 11, hidden group 101 holding ARIEL and BAKER) and Oxtail (#2,
id 12, no group yet).
"""
import asyncio
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.puzzle_service import PuzzleService
from bot.store.answer_data import AnswerData
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_hunt, make_puzzle, make_round

SPLIT_GROUP, NEW_GROUP = 101, 103


def _given():
    return [AnswerData(id=i, answer=t, position=n, placements=list(p))
            for n, (i, t, p) in enumerate(zip((5, 6, 7), ("ARIEL", "BAKER", "CAROL"),
                                              ([SPLIT_GROUP], [SPLIT_GROUP], [])))]


def _group(gid, target):
    g = make_round(id=gid, target_puzzle_id=target, category_id=None)
    g.type = "Minimeta"
    g.expected_feeding_answers = 2
    g.expected_feeding_answers_confirmed = True
    return g


class Soup:
    def __init__(self):
        self.hunt = make_hunt()
        self.parent = make_puzzle(id=1, name="Pure Meta Soup")
        self.parent.given_answers = _given()
        self.split_pea = make_puzzle(id=11, name="Split Pea", mini_of=1)
        self.oxtail = make_puzzle(id=12, name="Oxtail", mini_of=1)
        self.hidden = {11: _group(SPLIT_GROUP, 11)}


@pytest.fixture
def soup():
    return Soup()


@pytest.fixture
def db(soup):
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as m:
        m.place_given.return_value = True
        m.unplace_given.return_value = True
        m.clear_given_placements.return_value = 1
        m.set_given_feeds_nothing.return_value = True
        m.update_given_answer.return_value = True
        m.delete_given_answer.return_value = True
        m.add_given_answers.side_effect = lambda pid, texts, by: [
            AnswerData(id=9, answer=t, position=3) for t in texts]
        m.get_minis.side_effect = lambda pid: [soup.split_pea, soup.oxtail] if pid == 1 else []
        m.get_by_attr.side_effect = lambda id: {1: soup.parent, 11: soup.split_pea,
                                                 12: soup.oxtail}.get(id)
        m.get_given_answers.side_effect = lambda pid: list(soup.parent.given_answers)
        yield m


@pytest.fixture
def groups(soup):
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as m:
        m.get_minimeta_group.side_effect = lambda pid: soup.hidden.get(pid)

        def create(name, hunt_id, target):
            soup.hidden[target] = _group(NEW_GROUP, target)
            return soup.hidden[target]
        m.create_minimeta_group.side_effect = create
        m.get_by_attr.return_value = None
        yield m


@pytest.fixture
def service(db, groups):
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot)
    svc.schedule_given_matching = MagicMock()
    return svc


SEAMS = {
    "add_given_answers": lambda s, x: s.add_given_answers(x.hunt, x.parent, ["DELTA"]),
    "edit_given_answer": lambda s, x: s.edit_given_answer(x.hunt, x.parent, 5, "ARIELLE"),
    "remove_given_answer": lambda s, x: s.remove_given_answer(x.hunt, x.parent, 7),
    "place_given_answer": lambda s, x: s.place_given_answer(x.hunt, x.parent, x.oxtail, 5,
                                                            only=False),
    "unplace_given_answer": lambda s, x: s.unplace_given_answer(x.hunt, x.parent, x.split_pea, 5),
    "clear_given_placements": lambda s, x: s.clear_given_placements(x.hunt, x.parent, 5),
    "set_given_feeds_nothing": lambda s, x: s.set_given_feeds_nothing(x.hunt, x.parent, 7, True),
    "set_given_expected": lambda s, x: s.set_given_expected(x.hunt, x.oxtail, 3, confirmed=True),
}


@pytest.mark.parametrize("seam", sorted(SEAMS))
async def test_each_given_seam_schedules_one_refresh_for_the_parent(seam, service, soup):
    await SEAMS[seam](service, soup)
    service.schedule_given_matching.assert_called_once_with(soup.hunt, 1)


async def test_a_placement_that_changed_nothing_schedules_none(service, soup, db):
    db.place_given.return_value = False
    assert await service.place_given_answer(soup.hunt, soup.parent, soup.split_pea, 5,
                                            only=False) is False
    service.schedule_given_matching.assert_not_called()


async def test_adding_no_given_answers_schedules_none(service, soup):
    assert await service.add_given_answers(soup.hunt, soup.parent, []) == []
    service.schedule_given_matching.assert_not_called()


async def test_a_refused_given_write_schedules_none(service, soup, db):
    db.update_given_answer.return_value = False
    with pytest.raises(LookupError):
        await service.edit_given_answer(soup.hunt, soup.parent, 4242, "X")
    service.schedule_given_matching.assert_not_called()


async def test_refresh_parent_rollup_schedules_it_when_the_parent_has_given_answers_and_not_otherwise(
        service, soup, groups):
    groups.get_minimeta_group.side_effect = lambda pid: None   # nothing to render
    await service.refresh_parent_rollup(soup.hunt, soup.parent)
    service.schedule_given_matching.assert_called_once_with(soup.hunt, 1)

    service.schedule_given_matching.reset_mock()
    plain = make_puzzle(id=2, name="Plain Parent")
    plain.given_answers = []
    await service.refresh_parent_rollup(soup.hunt, plain)
    service.schedule_given_matching.assert_not_called()

    # The given answers gone, the tab kept: still scheduled (its lower Table empties).
    plain.additional_sheets = [AdditionalSheetData(id=77, puzzle_id=2, given_matching=True)]
    await service.refresh_parent_rollup(soup.hunt, plain)
    service.schedule_given_matching.assert_called_once_with(soup.hunt, 2)


async def test_renaming_a_mini_schedules_its_parents_tab(service, soup, db):
    with patch.object(service, "safe_rename", new_callable=AsyncMock):
        await service.rename_puzzle(None, soup.hunt, soup.oxtail, "Bouillabaisse")
    service.schedule_given_matching.assert_called_once_with(soup.hunt, 1)


async def test_renaming_the_parent_with_a_matching_tab_schedules_it(service, soup):
    soup.parent.additional_sheets = [AdditionalSheetData(id=77, puzzle_id=1, given_matching=True)]
    await service.rename_puzzle(None, soup.hunt, soup.parent, "Impure Meta Soup")
    service.schedule_given_matching.assert_called_once_with(soup.hunt, 1)


async def test_renaming_a_puzzle_without_a_matching_tab_schedules_none(service, soup):
    await service.rename_puzzle(None, soup.hunt, soup.parent, "Impure Meta Soup")
    service.schedule_given_matching.assert_not_called()


async def test_deleting_the_last_minis_schedules_the_parents_tab(service, soup, db):
    """delete_minis (and the last mini's delete_puzzle) reach _after_minis_removed,
    which demotes the parent's tab instead of redrawing a table."""
    db.get_minis.side_effect = lambda pid: []
    with patch.object(service, "_demote_tab_if_promoted", new_callable=AsyncMock):
        assert await service._after_minis_removed(soup.hunt, soup.parent) is None
    service.schedule_given_matching.assert_called_once_with(soup.hunt, 1)


async def test_delete_minis_schedules_the_parents_tab_once(service, soup, db):
    remaining = [soup.split_pea, soup.oxtail]
    db.get_minis.side_effect = lambda pid: list(remaining) if pid == 1 else []

    async def gone(guild, hunt, mini, **kw):
        remaining.remove(mini)
    with patch.object(service, "delete_puzzle", side_effect=gone), \
            patch.object(service, "_settle_clue_targets", new_callable=AsyncMock,
                         return_value=[]), \
            patch.object(service, "_demote_tab_if_promoted", new_callable=AsyncMock):
        assert await service.delete_minis(None, soup.hunt, soup.parent) == 2
    service.schedule_given_matching.assert_called_once_with(soup.hunt, 1)


# --- the debounce -----------------------------------------------------------

def _real_service():
    bot = MagicMock()
    bot.get_cog.return_value = None
    return PuzzleService(bot)


async def _drain(svc):
    while svc._given_matching_tasks:
        await asyncio.gather(*list(svc._given_matching_tasks))


async def test_a_burst_of_45_runs_at_most_two_refreshes():
    svc = _real_service()
    svc.MATCHING_RERUN_DELAY = 0.01
    hunt = make_hunt()
    gate = asyncio.Event()
    runs = []

    async def slow(h, parent, **kw):
        runs.append(parent.id)
        await gate.wait()
        return []
    svc.refresh_given_matching_tab = slow
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_by_attr.return_value = None
        pdb.get_by_attr.side_effect = lambda id: make_puzzle(id=id)
        svc.schedule_given_matching(hunt, 1)
        await asyncio.sleep(0)               # the first run starts and waits on the gate
        for _ in range(44):
            svc.schedule_given_matching(hunt, 1)
        await asyncio.sleep(0)
        gate.set()
        await _drain(svc)
    assert runs == [1, 1]
    assert svc._given_matching_refresh == {}   # dropped once idle


async def test_two_puzzles_are_refreshed_independently():
    svc = _real_service()
    hunt = make_hunt()
    runs = []

    async def fake(h, parent, **kw):
        runs.append(parent.id)
        return []
    svc.refresh_given_matching_tab = fake
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_by_attr.return_value = None
        pdb.get_by_attr.side_effect = lambda id: make_puzzle(id=id)
        svc.schedule_given_matching(hunt, 1)
        svc.schedule_given_matching(hunt, 2)
        await _drain(svc)
    assert sorted(runs) == [1, 2]
    assert svc._matching_refresh == {}       # the hunt tab's own state is untouched


async def test_a_failing_refresh_is_logged_and_the_next_trigger_runs(caplog):
    svc = _real_service()
    hunt = make_hunt()
    calls = []

    async def flaky(h, parent, **kw):
        calls.append(parent.id)
        if len(calls) == 1:
            raise RuntimeError("Sheets 503")
        return ["the GivenMinis 42 table was not found, so it was not updated"]
    svc.refresh_given_matching_tab = flaky
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
            caplog.at_level(logging.ERROR, logger="bot.core.puzzle_service"):
        hdb.get_by_attr.return_value = None
        pdb.get_by_attr.side_effect = lambda id: make_puzzle(id=id)
        svc.schedule_given_matching(hunt, 1)
        await _drain(svc)
        svc.schedule_given_matching(hunt, 1)
        await _drain(svc)
    assert calls == [1, 1]
    messages = [r.getMessage() for r in caplog.records]
    assert any("failed for hunt 10, puzzle 1" in m for m in messages)
    assert any("puzzle 1: the GivenMinis 42 table was not found" in m for m in messages)


async def test_a_puzzle_gone_before_its_run_is_not_refreshed():
    svc = _real_service()
    svc.refresh_given_matching_tab = AsyncMock(return_value=[])
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_by_attr.return_value = None
        pdb.get_by_attr.return_value = None
        svc.schedule_given_matching(make_hunt(), 1)
        await _drain(svc)
    svc.refresh_given_matching_tab.assert_not_awaited()


async def test_a_sheet_failure_does_not_fail_the_given_write(soup, db, groups, caplog):
    """The real scheduler: the refresh runs in the background and its failure is
    only logged; the given answer is stored all the same."""
    bot = MagicMock()
    g = MagicMock()
    g.spreadsheet_of = MagicMock(return_value="SS")
    g.sheet_list = AsyncMock(side_effect=RuntimeError("Sheets 503"))
    bot.get_cog.return_value = g
    svc = PuzzleService(bot)
    with patch("bot.core.puzzle_service.SheetsJsonDb") as sdb, \
            patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
            caplog.at_level(logging.ERROR, logger="bot.core.puzzle_service"):
        hdb.get_by_attr.return_value = None
        sdb.get_given_matching.return_value = None
        added = await svc.add_given_answers(soup.hunt, soup.parent, ["DELTA"])
        assert [a.answer for a in added] == ["DELTA"]
        g.sheet_list.assert_not_awaited()        # not awaited by the write itself
        await _drain(svc)
    g.sheet_list.assert_awaited_once_with("SS")
    assert any("refresh_given_matching_tab failed for hunt 10, puzzle 1" in r.getMessage()
               for r in caplog.records)


def test_a_seam_called_without_a_running_loop_schedules_nothing():
    svc = _real_service()
    svc.schedule_given_matching(make_hunt(), 1)
    svc.schedule_given_matching(make_hunt(), None)
    assert svc._given_matching_tasks == set()


async def test_none_schedules_nothing():
    svc = _real_service()
    svc.schedule_given_matching(make_hunt(), None)
    assert svc._given_matching_tasks == set()


async def test_each_run_uses_the_hunt_as_stored_now():
    svc = _real_service()
    stale, fresh = make_hunt(), make_hunt(solved_sheet_id="NEW_SOLVED")
    seen = []

    async def fake(h, parent, **kw):
        seen.append(h)
        return []
    svc.refresh_given_matching_tab = fake
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_by_attr.side_effect = lambda id: fresh if id == stale.id else None
        pdb.get_by_attr.side_effect = lambda id: make_puzzle(id=id)
        svc.schedule_given_matching(stale, 1)
        await _drain(svc)
    assert seen == [fresh]


# -- The puzzle's OWN solve / unsolve moves its matching tab: one refresh after --


def _solve_log(service):
    """Patch SheetsJsonDb so each extra's commit, and each schedule, is logged
    in one list; returns (patcher, log)."""
    log = []
    service.schedule_given_matching.side_effect = lambda hunt, pid: log.append(("schedule", pid))
    sdb = MagicMock()
    sdb.commit.side_effect = lambda sheet: log.append(("commit", sheet.id))
    return patch("bot.core.puzzle_service.SheetsJsonDb", sdb), log


def _with_matching_extra(puzzle):
    puzzle.additional_sheets = [
        AdditionalSheetData(id=77, puzzle_id=puzzle.id, puzzle_name="Matching",
                            google_page_id="42", given_matching=True),
        AdditionalSheetData(id=78, puzzle_id=puzzle.id, puzzle_name="Scratch",
                            google_page_id="43")]


@pytest.mark.parametrize("leave", [False, True], ids=["solve", "unsolve"])
async def test_the_parents_own_solve_or_unsolve_schedules_one_refresh_after_the_extras_commits(
        leave, service, soup):
    soup.parent.given_answers = []      # the matching extra alone is enough
    _with_matching_extra(soup.parent)
    patcher, log = _solve_log(service)
    with patcher:
        if leave:
            await service._leave_solved(None, soup.hunt, soup.parent)
        else:
            await service._enter_solved(None, soup.hunt, soup.parent)
    assert log == [("commit", 77), ("commit", 78), ("schedule", 1)]
    service.schedule_given_matching.assert_called_once_with(soup.hunt, 1)


@pytest.mark.parametrize("leave", [False, True], ids=["solve", "unsolve"])
async def test_a_parent_with_given_answers_and_no_tab_yet_schedules_one(leave, service, soup):
    soup.parent.additional_sheets = []
    patcher, _log = _solve_log(service)
    with patcher:
        if leave:
            await service._leave_solved(None, soup.hunt, soup.parent)
        else:
            await service._enter_solved(None, soup.hunt, soup.parent)
    service.schedule_given_matching.assert_called_once_with(soup.hunt, 1)


@pytest.mark.parametrize("leave", [False, True], ids=["solve", "unsolve"])
async def test_a_puzzle_with_neither_given_answers_nor_a_matching_tab_schedules_none(
        leave, service, soup):
    plain = make_puzzle(id=2, name="Plain")
    plain.given_answers = []
    plain.additional_sheets = [AdditionalSheetData(id=78, puzzle_id=2, puzzle_name="Scratch",
                                                   google_page_id="43")]
    patcher, log = _solve_log(service)
    with patcher:
        if leave:
            await service._leave_solved(None, soup.hunt, plain)
        else:
            await service._enter_solved(None, soup.hunt, plain)
    assert log == [("commit", 78)]
    service.schedule_given_matching.assert_not_called()


@pytest.mark.parametrize("leave", [False, True], ids=["solve", "unsolve"])
async def test_a_minis_solve_or_unsolve_does_not_schedule_for_the_mini(leave, service, soup):
    _with_matching_extra(soup.split_pea)
    patcher, _log = _solve_log(service)
    with patcher:
        if leave:
            await service._leave_solved(None, soup.hunt, soup.split_pea)
        else:
            await service._enter_solved(None, soup.hunt, soup.split_pea)
    assert all(c.args[1] != 11 for c in service.schedule_given_matching.call_args_list)
