"""Task 5 (stage 4c): coalesced Meta Matching refresh and its service-level triggers."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.puzzle_service import PuzzleService
from tests.conftest import make_hunt, make_puzzle, make_round
from tests.test_convert_service import _make_cog_convert, _run_convert
from tests.test_create_service import _service_with_sheets, _svc_hunt


def _svc():
    bot = MagicMock()
    bot.get_cog.return_value = None
    return PuzzleService(bot)


# ---- coalescing ----

async def test_ten_calls_during_a_running_refresh_coalesce_to_two():
    svc = _svc()
    svc.MATCHING_RERUN_DELAY = 0  # the trailing delay has its own test
    hunt = make_hunt()
    gate = asyncio.Event()
    started = asyncio.Event()
    calls = []

    async def refresh(h):
        calls.append(h)
        started.set()
        if len(calls) == 1:
            await gate.wait()

    svc.refresh_matching_tab = AsyncMock(side_effect=refresh)
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_by_attr.return_value = hunt
        tasks = [asyncio.create_task(svc.refresh_matching_tab_safe(hunt))]
        await started.wait()
        tasks += [asyncio.create_task(svc.refresh_matching_tab_safe(hunt)) for _ in range(9)]
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        gate.set()
        await asyncio.gather(*tasks)
    assert svc.refresh_matching_tab.await_count == 2


async def test_failed_first_refresh_still_runs_the_queued_one_and_state_resets():
    svc = _svc()
    svc.MATCHING_RERUN_DELAY = 0  # the trailing delay has its own test
    hunt = make_hunt()
    gate = asyncio.Event()
    started = asyncio.Event()
    n = 0

    async def refresh(h):
        nonlocal n
        n += 1
        if n == 1:
            started.set()
            await gate.wait()
            raise RuntimeError("boom")

    svc.refresh_matching_tab = AsyncMock(side_effect=refresh)
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_by_attr.return_value = hunt
        first = asyncio.create_task(svc.refresh_matching_tab_safe(hunt))
        await started.wait()
        second = asyncio.create_task(svc.refresh_matching_tab_safe(hunt))
        await asyncio.sleep(0)
        gate.set()
        await asyncio.gather(first, second)
        assert svc.refresh_matching_tab.await_count == 2
        await svc.refresh_matching_tab_safe(hunt)  # state reset: runs again
    assert svc.refresh_matching_tab.await_count == 3


async def test_refresh_reloads_the_hunt():
    svc = _svc()
    stale, fresh = make_hunt(), make_hunt()
    svc.refresh_matching_tab = AsyncMock()
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_by_attr.return_value = fresh
        await svc.refresh_matching_tab_safe(stale)
    svc.refresh_matching_tab.assert_awaited_once_with(fresh)


# ---- triggers ----

def _patched(svc):
    svc.refresh_matching_tab_safe = AsyncMock()
    return svc.refresh_matching_tab_safe


async def test_set_expected_feeding_answers_triggers():
    svc = _svc()
    safe = _patched(svc)
    g = make_round(id=7, target_puzzle_id=100)
    g.type = "Metapuzzle"
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        pdb.get_all_from_hunt.return_value = []
        await svc.set_expected_feeding_answers(make_hunt(), g, 6, confirmed=False)
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_create_group_triggers():
    svc, _ = _service_with_sheets()
    safe = _patched(svc)
    guild = MagicMock()
    guild.channels = []
    ref_cat = MagicMock(id=1, position=0)
    guild.categories = [ref_cat]
    new_cat = MagicMock(id=2, channels=[])
    ref_cat.clone = AsyncMock(return_value=new_cat)
    new_cat.edit = AsyncMock()
    guild.create_text_channel = AsyncMock(return_value=MagicMock(id=333, position=1))
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.group_chat.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=333), True))):
        rdb.check_duplicates_in_hunt.return_value = False
        pdb.check_duplicates_in_hunt.return_value = False
        rdb.commit.side_effect = lambda r: setattr(r, "id", 5)
        rdb.generate_uid.return_value = "GRP001"
        await svc.create_tag_group(guild, _svc_hunt(), "New Group", notifier=notifier,
                                   meta_puzzle_name=False, round_type="Group")
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_delete_round_triggers():
    svc, _ = _service_with_sheets()
    safe = _patched(svc)
    guild = MagicMock()
    guild.categories = []
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.category_layout.delete_group_categories",
               AsyncMock(return_value=True)):
        pdb.get_all_from_tag_group.return_value = []
        await svc.delete_round(guild, _svc_hunt(), make_round(id=5, category_id=999))
    await asyncio.sleep(0)
    safe.assert_awaited()


async def test_rename_group_triggers():
    svc = _svc()
    safe = _patched(svc)
    grp = make_round(id=1, name="Old", target_puzzle_id=7)
    with patch("bot.core.puzzle_service.TagGroupJsonDb"):
        await svc.rename_group(None, make_hunt(), grp, "New")
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_change_group_type_triggers():
    cog = _make_cog_convert()
    safe = _patched(cog.service)
    await _run_convert(cog, make_puzzle(id=7), "Metapuzzle")
    await asyncio.sleep(0)
    safe.assert_awaited_once()


def _notifier():
    n = MagicMock()
    n.board_changed = AsyncMock()
    n.welcome = AsyncMock()
    n.refresh_info = AsyncMock()
    n.refresh_group_info = AsyncMock()
    return n


@pytest.mark.parametrize("is_target,expected", [(True, 1), (False, 1)])
async def test_solve_triggers_for_targets_and_feeders(is_target, expected):
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot, notifier=_notifier())
    safe = _patched(svc)
    puzzle = make_puzzle(id=1, hunt_id=10, is_target=is_target)
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb:
        rdb.get_by_attr.return_value = None
        await svc.solve(guild=MagicMock(), hunt=make_hunt(), puzzle=puzzle, solution="ANSWER")
    await asyncio.sleep(0)
    assert safe.await_count == expected


@pytest.mark.parametrize("is_target,expected", [(True, 1), (False, 1)])
async def test_unsolve_triggers_for_targets_and_feeders(is_target, expected):
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot, notifier=_notifier())
    safe = _patched(svc)
    puzzle = make_puzzle(id=1, hunt_id=10, solved=True, is_target=is_target)
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb:
        rdb.get_by_attr.return_value = None
        await svc.unsolve(guild=MagicMock(), hunt=make_hunt(), puzzle=puzzle)
    await asyncio.sleep(0)
    assert safe.await_count == expected


async def test_convert_to_puzzle_triggers():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot)
    svc.safe_rename = AsyncMock()
    svc._refresh_channel_glyph = AsyncMock()
    svc._refresh_host_target_glyphs = AsyncMock()
    svc.notifier = _notifier()
    svc.feeders_orphaned_by_convert = MagicMock(return_value=[])
    safe = _patched(svc)
    meta = make_puzzle(id=1, is_target=True, channel_id=901, tags=[])
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as tgdb:
        pdb.commit.side_effect = lambda p: None
        tgdb.get_by_attr.return_value = None
        await svc.convert_to_puzzle(None, make_hunt(), meta)
    await asyncio.sleep(0)
    safe.assert_awaited_once()


# ---- the seam is the one trigger (S1, review 2026-11-29) ----

import inspect  # noqa: E402

from bot.core.errors import SheetRefreshError  # noqa: E402
from bot.core.puzzle_service import refreshes_matching  # noqa: E402

# Every PuzzleService mutation that can change what the Meta Matching tab
# shows (feeder rows: names, answers, placements, solved state, edges; metas
# rows: group names, targets, kinds, expected counts) carries the refresh,
# via @pushes_board(matching=...) or @refreshes_matching. Edges fire nothing.
EXPECTED_MATCHING_METHODS = {
    "add_partial", "add_solution", "bulk_re_edge", "change_solution",
    "convert_tag_group_type", "convert_to_puzzle", "convert_to_type",
    "create_puzzle", "create_tag_group", "delete_puzzle", "delete_round",
    "edit_answer", "make_group_target", "place_answer", "remove_answer",
    "rename_group", "rename_puzzle", "set_expected_answers",
    "set_expected_feeding_answers", "set_feeds_nothing", "solve",
    "tag_edge_only", "tag_with_edge", "unplace_answer", "unsolve", "untag_from",
}


def test_every_tab_changing_seam_carries_the_matching_refresh():
    flagged = {
        name
        for name, member in inspect.getmembers(PuzzleService, inspect.isfunction)
        if getattr(member, "_refreshes_matching", False)
    }
    assert flagged == EXPECTED_MATCHING_METHODS


class _Toy:
    """Two decorated seams, one calling the other, on a stub service."""

    def __init__(self, inner_raises=None, outer_raises=None):
        self.refresh_matching_tab_safe = AsyncMock()
        self.inner_raises = inner_raises
        self.outer_raises = outer_raises

    @refreshes_matching()
    async def inner(self, hunt):
        if self.inner_raises is not None:
            raise self.inner_raises

    @refreshes_matching()
    async def outer(self, hunt):
        await self.inner(hunt)
        await self.inner(hunt)
        if self.outer_raises is not None:
            raise self.outer_raises

    @refreshes_matching(when=lambda a: a["go"])
    async def maybe(self, hunt, go):
        pass


async def test_nested_seams_schedule_one_refresh_from_the_outermost():
    toy, hunt = _Toy(), make_hunt()
    await toy.outer(hunt)
    await asyncio.sleep(0)
    toy.refresh_matching_tab_safe.assert_awaited_once_with(hunt)


async def test_a_sheet_refresh_error_still_schedules_the_refresh():
    toy, hunt = _Toy(inner_raises=SheetRefreshError(failed_group_ids=[1])), make_hunt()
    with pytest.raises(SheetRefreshError):
        await toy.inner(hunt)
    await asyncio.sleep(0)
    toy.refresh_matching_tab_safe.assert_awaited_once_with(hunt)


async def test_a_raw_http_error_still_schedules_the_refresh():
    from googleapiclient.errors import HttpError
    resp = MagicMock(); resp.status = 500
    toy, hunt = _Toy(inner_raises=HttpError(resp, b"down")), make_hunt()
    with pytest.raises(HttpError):
        await toy.inner(hunt)
    await asyncio.sleep(0)
    toy.refresh_matching_tab_safe.assert_awaited_once_with(hunt)


async def test_a_refusal_schedules_nothing():
    toy, hunt = _Toy(inner_raises=ValueError("nope")), make_hunt()
    with pytest.raises(ValueError):
        await toy.inner(hunt)
    await asyncio.sleep(0)
    toy.refresh_matching_tab_safe.assert_not_awaited()


async def test_an_outer_failure_after_inner_writes_still_refreshes_once():
    # What the inner seams committed stays committed.
    toy, hunt = _Toy(outer_raises=RuntimeError("late")), make_hunt()
    with pytest.raises(RuntimeError):
        await toy.outer(hunt)
    await asyncio.sleep(0)
    toy.refresh_matching_tab_safe.assert_awaited_once_with(hunt)


@pytest.mark.parametrize("go,expected", [(True, 1), (False, 0)])
async def test_the_predicate_gates_the_request(go, expected):
    toy, hunt = _Toy(), make_hunt()
    await toy.maybe(hunt, go)
    await asyncio.sleep(0)
    assert toy.refresh_matching_tab_safe.await_count == expected


async def test_separate_operations_each_schedule_their_own():
    toy, hunt = _Toy(), make_hunt()
    await toy.inner(hunt)
    await toy.inner(hunt)
    await asyncio.sleep(0)
    assert toy.refresh_matching_tab_safe.await_count == 2


# ---- seams that did not trigger the refresh before S1 ----

from tests.test_service_placements import (  # noqa: E402
    GROUPS, G1, G2, TARGETS, _ans, _feeding, _service as _placement_service,
)


@pytest.fixture
def patched():
    """The DB patches of tests/test_service_placements.py's fixture of the same name."""
    names = ("PuzzleJsonDb", "TagGroupJsonDb", "HuntJsonDb", "GuildSettingsDb")
    patchers = [patch(f"bot.core.puzzle_service.{name}") for name in names]
    mocks = dict(zip(names, (p.start() for p in patchers)))
    mocks["TagGroupJsonDb"].get_by_attr.side_effect = lambda id=None, **_: GROUPS.get(id)
    mocks["TagGroupJsonDb"].get_target_puzzle_ids.side_effect = lambda ids: {
        g: GROUPS[g].target_puzzle_id or 0 for g in ids if g in GROUPS}
    mocks["PuzzleJsonDb"].get_by_attr.side_effect = lambda id=None, **_: TARGETS.get(id)
    mocks["PuzzleJsonDb"].get_all_from_hunt.return_value = []
    mocks["PuzzleJsonDb"].get_minis.return_value = []
    mocks["HuntJsonDb"].get_by_attr.return_value = make_hunt()
    mocks["GuildSettingsDb"].get.return_value = None
    yield mocks
    for p in patchers:
        p.stop()


def _placement_svc():
    svc, _ = _placement_service()
    return svc, _patched(svc)


async def test_tag_with_edge_triggers(patched):
    svc, safe = _placement_svc()
    await svc.tag_with_edge(_feeding(), GROUPS[G1], "feeds")
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_tag_edge_only_with_a_sweep_triggers_once(patched):
    # The sweep's untag_from and the tag_with_edge are both seams: one refresh.
    svc, safe = _placement_svc()
    p = _feeding(G1)
    await svc.tag_edge_only(p, GROUPS[G2], "feeds")
    await asyncio.sleep(0)
    assert p.has_edge(G2, "feeds") and not p.has_edge(G1, "feeds")
    safe.assert_awaited_once()


async def test_untag_from_triggers(patched):
    svc, safe = _placement_svc()
    await svc.untag_from(_feeding(G1), GROUPS[G1])
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_place_answer_triggers(patched):
    # Already tagged and unfinished, so no nested tag_with_edge or untag_from:
    # the seam's own flag is what fires.
    svc, safe = _placement_svc()
    p = _feeding(G1, G2, answers=[_ans(1, "A")], solved=False)
    await svc.place_answer(p, GROUPS[G1], 1, only=False)
    assert p.answers[0].placements == [G1]
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_refused_place_answer_does_not_trigger(patched):
    svc, safe = _placement_svc()
    p = _feeding(answers=[_ans(1, "A")], solved=True)
    p.mini_of = 999
    with pytest.raises(ValueError):
        await svc.place_answer(p, GROUPS[G1], 1, only=False)
    await asyncio.sleep(0)
    safe.assert_not_awaited()


async def test_unplace_answer_triggers(patched):
    svc, safe = _placement_svc()
    p = _feeding(G1, answers=[_ans(1, "A", [G1, G2])], solved=False)
    await svc.unplace_answer(p, GROUPS[G1], 1)
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_unplace_answer_not_placed_does_not_trigger(patched):
    svc, safe = _placement_svc()
    p = _feeding(G1, answers=[_ans(1, "A", [G2])], solved=True)
    with pytest.raises(ValueError):
        await svc.unplace_answer(p, GROUPS[G1], 1)
    await asyncio.sleep(0)
    safe.assert_not_awaited()


@pytest.mark.parametrize("on", [True, False])
async def test_set_feeds_nothing_triggers(patched, on):
    svc, safe = _placement_svc()
    await svc.set_feeds_nothing(_feeding(answers=[_ans(1, "A")], solved=True), None, on)
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_answer_write_without_a_transition_triggers(patched):
    # _finish_answer_write's non-transition branch: a partial that stays open.
    svc, safe = _placement_svc()
    p = _feeding(G1, answers=[_ans(1, "A", [G1])])
    await svc.add_partial(None, make_hunt(), p, "b")
    await asyncio.sleep(0)
    assert not p.solved
    safe.assert_awaited_once()


async def test_answer_write_that_solves_triggers_exactly_once(patched):
    # add_partial -> _enter_solved used to schedule one in the seam and one at
    # each edge; nested now, it is one.
    svc, safe = _placement_svc()
    p = _feeding(G1, answers=[_ans(1, "A", [G1])])
    p.expected_answers, p.expected_answers_confirmed = 2, True
    await svc.add_partial(None, make_hunt(), p, "b")
    await asyncio.sleep(0)
    assert p.solved
    safe.assert_awaited_once()


async def test_answer_write_that_reopens_triggers_exactly_once(patched):
    svc, safe = _placement_svc()
    p = _feeding(G1, answers=[_ans(1, "A", [G1]), _ans(2, "B", [G1])], solved=True)
    await svc.set_expected_answers(None, make_hunt(), p, 3, confirmed=True)
    await asyncio.sleep(0)
    assert not p.solved
    safe.assert_awaited_once()


async def test_create_puzzle_triggers():
    bot = MagicMock()
    gsheet = MagicMock()
    gsheet.create_puzzle_spreadsheet = AsyncMock()
    gsheet.compute_insert_index = AsyncMock(return_value=0)
    bot.get_cog.return_value = gsheet
    svc = PuzzleService(bot, notifier=_notifier())
    safe = _patched(svc)
    guild = MagicMock()
    guild.channels = []
    guild.categories = [MagicMock(id=999)]
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=222, mention="<#222>", name="newpuz"), True))):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 1)
        await svc.create_puzzle(guild, make_hunt(), make_round(id=5, category_id=999), "Newpuz")
    await asyncio.sleep(0)
    safe.assert_awaited_once()


async def test_make_group_target_without_a_type_change_triggers():
    from tests.test_make_group_target import (
        _group, _new_member, _old_target, _run as _run_make_target,
        _service as _make_target_service,
    )
    svc = _make_target_service()
    safe = _patched(svc)
    group = _group("Metapuzzle")
    await _run_make_target(svc, group, _new_member("feeds"), _old_target(), old_target="keep")
    await asyncio.sleep(0)
    assert group.type == "Metapuzzle"
    safe.assert_awaited_once()


# ---- seams behind edge triggers removed in S1 (the edges now fire nothing) ----

async def test_make_group_target_promote_triggers():
    # Was asserted at the !make_target edge (test_make_target_command).
    from tests.test_make_group_target import (
        _group, _new_member, _run as _run_make_target,
        _service as _make_target_service,
    )
    svc = _make_target_service()
    safe = _patched(svc)
    group = _group("Group", 0)
    await _run_make_target(svc, group, _new_member("none"), None, new_type="Capstone")
    await asyncio.sleep(0)
    assert group.type == "Capstone"
    safe.assert_awaited_once()


async def test_convert_tag_group_type_promote_triggers():
    # Was asserted at the group-chat !convert_to_<type> edge
    # (test_convert_group_from_chat) and the change_group_type route.
    cog = _make_cog_convert()
    svc = cog.service
    safe = _patched(svc)
    group = make_round(id=42, name="Bag", target_puzzle_id=0, category_id=999)
    group.type = "Group"
    svc.create_puzzle = AsyncMock(return_value=make_puzzle(id=99, is_target=True, channel_id=0))
    svc.set_source_mode = AsyncMock()
    svc.bulk_re_edge = AsyncMock(return_value="flipped 3 none → feeds")
    svc._safe_delete_channel = AsyncMock(return_value=True)
    svc.safe_rename = AsyncMock(return_value=True)
    svc.notifier = _notifier()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.category_layout"), \
         patch("bot.core.puzzle_service.group_chat") as mgc:
        mpdb.commit.side_effect = lambda p: None
        mrdb.commit.side_effect = lambda r: None
        chat = MagicMock(); chat.id = 321; chat.name = "bag"; chat.mention = "<#321>"
        mgc.channel.return_value = chat
        await svc.convert_tag_group_type(MagicMock(), make_hunt(), group, "Metapuzzle")
    await asyncio.sleep(0)
    assert group.target_puzzle_id == 99
    safe.assert_awaited_once()


async def test_set_feeds_nothing_answer_form_triggers(patched):
    # Was asserted at the !feeds_nothing / !feeds_something edges, which use
    # both forms; the puzzle form is test_set_feeds_nothing_triggers.
    svc, safe = _placement_svc()
    p = _feeding(G1, answers=[_ans(1, "A", [G1]), _ans(2, "B")], solved=False)
    await svc.set_feeds_nothing(p, 1, True)
    await svc.set_feeds_nothing(p, 1, False)
    await asyncio.sleep(0)
    assert safe.await_count == 2
