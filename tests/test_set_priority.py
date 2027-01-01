"""Setting a priority: what is stored, what is refused, and who it is asked of."""
import contextlib
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.errors import PriorityRefused
from bot.core.priority import GroupFacts, PuzzleFacts, work_out
from bot.core.puzzle_service import PuzzleService
from bot.core.refusals import priority_refusal
from tests.conftest import make_hunt, make_puzzle, make_round

PLUM, FIG = 5, 6
PLUM_G, OLIVE = 1, 2


@contextlib.contextmanager
def _world(*, plum="high", plum_solved=False, fig=None, plum_group=None, plum_tags=(PLUM_G,)):
    """Fig feeds Plum Meta; Olive is a plain group."""
    target = make_puzzle(id=PLUM, name="Plum Meta", is_target=True, solved=plum_solved, tags=list(plum_tags))
    feeder = make_puzzle(id=FIG, name="Fig", tags=[PLUM_G])
    target.priority, feeder.priority = plum, fig
    groups = {PLUM_G: make_round(id=PLUM_G, name="Plum", target_puzzle_id=PLUM),
              OLIVE: make_round(id=OLIVE, name="Olive", target_puzzle_id=0)}
    groups[PLUM_G].priority, groups[OLIVE].priority = plum_group, None

    def facts(hunt_id):
        return work_out(
            [PuzzleFacts(p.id, p.name, p.solved, p.priority, p.priority_kept,
                         {PLUM_G} if p is feeder else (), (), {PLUM_G}, None, True)
             for p in (target, feeder)],
            [GroupFacts(g.id, g.name, g.target_puzzle_id, g.priority) for g in groups.values()])
    svc = PuzzleService(None)
    svc.notifier = MagicMock(board_changed=AsyncMock())
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as tdb, \
         patch("bot.core.priority_facts.hunt_priorities", facts):
        pdb.get_by_attr.side_effect = lambda id: {PLUM: target, FIG: feeder}.get(id)
        tdb.get_by_attr.side_effect = lambda id=None, target_puzzle_id=None: (
            groups.get(id) if id else next((g for g in groups.values() if g.target_puzzle_id == target_puzzle_id), None))
        yield svc, target, feeder, groups, pdb, tdb


async def _set(svc, puzzle, value):
    await svc.update_puzzle_field(make_hunt(), puzzle, "priority", value)


async def test_only_the_puzzle_it_was_set_on_is_written():
    with _world() as (svc, _, fig, _g, pdb, _t):
        await _set(svc, fig, "Very High")
        pdb.set_priority.assert_called_once_with(FIG, "very high", kept=False)
        pdb.commit.assert_not_called()
    assert (fig.priority, fig.priority_kept) == ("very high", False)
    svc.notifier.board_changed.assert_awaited_once()


async def test_too_low_is_refused_and_says_what_holds_it_up():
    with _world() as (svc, _, fig, _g, pdb, _t):
        with pytest.raises(PriorityRefused) as refused:
            await _set(svc, fig, "medium")
        pdb.set_priority.assert_not_called()
    assert (refused.value.code, refused.value.floor, refused.value.floor_from) == (
        "priority_too_low", "high", ("Plum Meta",))
    assert priority_refusal(refused.value) == "It can't be lower than High: Plum Meta is High."
    svc.notifier.board_changed.assert_not_awaited()


async def test_its_own_floor_may_be_set():
    with _world() as (svc, _, fig, _g, pdb, _t):
        await _set(svc, fig, "high")
        pdb.set_priority.assert_called_once_with(FIG, "high", kept=False)


async def test_set_while_all_it_feeds_is_solved_it_is_kept():
    with _world(plum_solved=True) as (svc, _, fig, _g, pdb, _t):
        await _set(svc, fig, "medium")
        pdb.set_priority.assert_called_once_with(FIG, "medium", kept=True)
    assert fig.priority_kept is True


@pytest.mark.parametrize("value", ["high", "follow"])
async def test_a_solved_puzzle_is_refused(value):
    with _world(plum_solved=True) as (svc, plum, _f, _g, pdb, _t):
        with pytest.raises(PriorityRefused) as refused:
            await _set(svc, plum, value)
        pdb.set_priority.assert_not_called()
    assert refused.value.code == "puzzle_solved"


@pytest.mark.parametrize("value", ["urgent", "", "solved"])
async def test_anything_else_is_refused(value):
    with _world() as (svc, _, fig, _g, pdb, _t):
        with pytest.raises(PriorityRefused) as refused:
            await _set(svc, fig, value)
        pdb.set_priority.assert_not_called()
    assert refused.value.code == "bad_priority"
    assert priority_refusal(refused.value) == (
        "Priority should be one of low, medium, high, very high, or follow.")


async def test_follow_forgets_what_was_set():
    with _world(fig="very high") as (svc, _, fig, _g, pdb, tdb):
        await _set(svc, fig, " Follow ")
        pdb.set_priority.assert_called_once_with(FIG, None, kept=False)
        tdb.set_priority.assert_not_called()       # Plum's group is not Fig's to change
    assert fig.priority is None


@pytest.mark.parametrize("tags", [(PLUM_G,), ()], ids=["tagged to it", "not tagged to it"])
async def test_follow_on_a_target_forgets_what_its_group_had_lent_it(tags):
    with _world(plum=None, plum_group="high", plum_tags=tags) as (svc, plum, _f, _g, pdb, tdb):
        await _set(svc, plum, "follow")
        pdb.set_priority.assert_called_once_with(PLUM, None, kept=False)
        tdb.set_priority.assert_called_once_with(PLUM_G, None)


# --------------------------------------------------------------------- groups
async def test_a_group_with_a_target_sets_the_targets():
    with _world() as (svc, _p, _f, groups, pdb, tdb):
        await svc.set_group_priority(make_hunt(), groups[PLUM_G], "low")
        pdb.set_priority.assert_called_once_with(PLUM, "low", kept=False)
        tdb.set_priority.assert_not_called()
    svc.notifier.board_changed.assert_awaited_once()


@pytest.mark.parametrize("value, stored", [("High", "high"), ("follow", None)])
async def test_a_plain_group_sets_its_own(value, stored):
    with _world() as (svc, _p, _f, groups, pdb, tdb):
        await svc.set_group_priority(make_hunt(), groups[OLIVE], value)
        tdb.set_priority.assert_called_once_with(OLIVE, stored)
        pdb.set_priority.assert_not_called()


async def test_a_plain_group_refuses_a_bad_value():
    with _world() as (svc, _p, _f, groups, _pdb, tdb):
        with pytest.raises(PriorityRefused):
            await svc.set_group_priority(make_hunt(), groups[OLIVE], "urgent")
        tdb.set_priority.assert_not_called()


async def test_a_group_whose_target_is_solved_is_refused():
    with _world(plum_solved=True) as (svc, _p, _f, groups, pdb, _t):
        with pytest.raises(PriorityRefused) as refused:
            await svc.set_group_priority(make_hunt(), groups[PLUM_G], "high")
        pdb.set_priority.assert_not_called()
    assert refused.value.code == "puzzle_solved"


# ----------------------------------------------------------------- !priority
def _ctx():
    ctx = MagicMock(send=AsyncMock())
    ctx.channel.id = 77
    return ctx


@contextlib.contextmanager
def _cog(puzzle, chat_of=None):
    from bot.cogs.puzzles import Puzzles
    cog = Puzzles(MagicMock())
    cog.service = MagicMock(update_puzzle_field=AsyncMock(), set_group_priority=AsyncMock())
    cog.get_puzzle, cog.get_hunt = MagicMock(return_value=puzzle), MagicMock(return_value=make_hunt())
    cog.send_state, cog.send_not_puzzle_channel = AsyncMock(), AsyncMock()
    shown = MagicMock()
    shown.groups.get.return_value.priority = "very high"
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as tdb, \
         patch("bot.store.TagGroupJsonDb", tdb), \
         patch("bot.cogs.puzzles.hunt_priorities", return_value=shown):
        tdb.get_by_chat_channel.side_effect = lambda cid: chat_of if cid == 77 else None
        tdb.get_by_attr.side_effect = lambda id: chat_of if chat_of and chat_of.id == id else None
        cog.groups_db = tdb
        yield cog


async def _run(cog, ctx, value):
    await cog.priority.callback.__wrapped__(cog, ctx, priority=value)


async def test_the_command_in_a_puzzles_channel():
    fig, ctx = make_puzzle(id=FIG), _ctx()
    with _cog(fig) as cog:
        await _run(cog, ctx, "high")
        assert cog.service.update_puzzle_field.await_args.args[1:] == (fig, "priority", "high")
        cog.send_state.assert_awaited_once()


async def test_the_command_says_why_it_was_refused():
    ctx = _ctx()
    with _cog(make_puzzle(id=FIG)) as cog:
        cog.service.update_puzzle_field.side_effect = PriorityRefused(
            "priority_too_low", "high", ("Olive Meta", "Plum Meta"))
        await _run(cog, ctx, "low")
        cog.send_state.assert_not_awaited()
    assert ctx.send.await_args.args[0] == (
        ":exclamation: It can't be lower than High: Olive Meta, Plum Meta are High.")


@pytest.mark.parametrize("target", [0, PLUM])
async def test_the_command_in_a_groups_general_chat(target):
    group, ctx = make_round(id=OLIVE, name="Olive", target_puzzle_id=target), _ctx()
    with _cog(None, chat_of=group) as cog:
        await _run(cog, ctx, "very high")
        assert cog.service.set_group_priority.await_args.args[1:] == (group, "very high")
    assert ctx.send.await_args.args[0] == ":white_check_mark: Olive's priority is now **Very High**."


async def test_the_command_uses_the_group_as_it_is_under_the_lock():
    """Its target was swapped after the command read it."""
    before = make_round(id=OLIVE, name="Olive", target_puzzle_id=PLUM)
    now = make_round(id=OLIVE, name="Olive", target_puzzle_id=FIG)
    with _cog(None, chat_of=before) as cog:
        cog.groups_db.get_by_attr.side_effect = lambda id: now
        await _run(cog, _ctx(), "high")
        assert cog.service.set_group_priority.await_args.args[1:] == (now, "high")


async def test_the_command_anywhere_else():
    ctx = _ctx()
    with _cog(None) as cog:
        await _run(cog, ctx, "high")
        cog.send_not_puzzle_channel.assert_awaited_once()
        cog.service.set_group_priority.assert_not_awaited()
