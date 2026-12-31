"""!convert_to_meta / capstone / runaround typed in a plain group's chat ask which
puzzle becomes the target when a member has the group's name (user, 2026-12-31)."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.locks import _PUZZLE_LOCKS
from tests.conftest import make_ctx, make_hunt, make_puzzle, make_round

pytestmark = pytest.mark.asyncio

PID, GID, NEW_PID = 9601, 9602, 9603
CHANGED = (":x: The group Plum has changed since you were asked, so nothing was changed. "
           "Run the command again.")


async def _run(command="convert_to_meta", *, choice, kept=True, fail=None, meanwhile=None):
    """*meanwhile*: the target someone else gave the group while the question was open."""
    from bot.cogs.puzzles import Puzzles

    plum = make_puzzle(id=PID, name="Plum", channel_id=555)
    plain = make_round(id=GID, name="Plum", target_puzzle_id=0)
    plain.type = "Group"
    offered, held, texts = [], [], []

    class _View:
        def __init__(self, author_id, choices, *, timeout=30.0):
            self.value = self.message = None
            offered.append([(key, label) for key, label, _style in choices])

        async def wait(self):
            held.append(_PUZZLE_LOCKS[PID].locked())
            self.value = choice
            if meanwhile:
                plain.type, plain.target_puzzle_id = "Metapuzzle", meanwhile

    bot = MagicMock()
    bot.get_cog.return_value = None
    cog = Puzzles(bot)
    cog.get_puzzle = lambda ctx: None
    cog.get_tag_group = lambda ctx: plain
    cog.get_hunt = lambda ctx: make_hunt()
    cog.set_tag_group = cog.set_channel_type = lambda *_a: None
    cog.info = AsyncMock()
    cog.service = MagicMock()
    cog.service.kept_target_for = MagicMock(return_value=plum if kept else None)

    async def convert(*_args, **_kw):
        if fail:
            raise fail
        plain.type, plain.target_puzzle_id = new_type, NEW_PID if _kw.get("new_target") else PID
        return plain, ""

    cog.service.convert_tag_group_type = AsyncMock(side_effect=convert)
    new_type = {"convert_to_meta": "Metapuzzle", "convert_to_capstone": "Capstone",
                "convert_to_runaround": "Runaround"}[command]
    ctx = make_ctx()
    ctx.interaction = None
    ctx.channel.send = ctx.send
    pdb = MagicMock()
    pdb.get_by_attr.side_effect = lambda id: (
        plum if id == PID else make_puzzle(id=id, name="Plum", channel_id=556))
    pdb.get_all_from_tag_group.return_value = [plum]
    rdb = MagicMock()
    rdb.get_by_attr.return_value = plain
    with patch("bot.cogs.puzzles.PuzzleJsonDb", pdb), patch("bot.store.PuzzleJsonDb", pdb), \
         patch("bot.cogs.puzzles.TagGroupJsonDb", rdb), \
         patch("bot.store.TagGroupJsonDb", rdb), \
         patch("bot.cogs.puzzles.ChoiceView", _View):
        await asyncio.wait_for(getattr(Puzzles, command).callback(cog, ctx), timeout=5)
    texts = [c.args[0] for c in ctx.send.await_args_list if c.args]
    call = cog.service.convert_tag_group_type.await_args
    return offered, held, texts, call


@pytest.mark.parametrize("command, kind", [
    ("convert_to_meta", "meta"),
    ("convert_to_capstone", "capstone"),
    ("convert_to_runaround", "runaround"),
])
async def test_it_asks_with_no_lock_held(command, kind):
    offered, held, texts, call = await _run(command, choice="kept")
    assert offered == [[("kept", f"Make Plum the {kind}"), ("new", f"Make a new {kind}"),
                        ("cancel", "Cancel")]]
    assert held == [False]
    assert texts[0] == f"Plum is already in this group. Make it the {kind}?"
    assert call.kwargs == {"kept_puzzle_id": PID}
    assert f" Plum is its {kind}, in " in texts[-1]


async def test_a_new_one_can_be_chosen():
    _offered, _held, texts, call = await _run(choice="new")
    assert call.kwargs == {"new_target": True}
    assert " Its meta is a new puzzle, Plum, in " in texts[-1]


@pytest.mark.parametrize("choice", [None, "cancel"])
async def test_no_answer_or_cancel_changes_nothing(choice):
    _offered, _held, texts, call = await _run(choice=choice)
    assert call is None
    assert texts[-1] == ":x: Cancelled — nothing changed."


async def test_with_no_match_nothing_is_asked():
    offered, _held, _texts, call = await _run(choice=None, kept=False)
    assert offered == [] and call.kwargs == {}


async def test_a_stale_choice_is_said():
    _offered, _held, texts, _call = await _run(
        choice="kept", fail=RuntimeError("choice_changed"))
    assert texts[-1] == CHANGED


@pytest.mark.parametrize("choice, meanwhile", [("new", PID), ("new", NEW_PID), ("kept", NEW_PID)])
async def test_a_choice_overtaken_by_the_same_change_is_said(choice, meanwhile):
    """Someone else made it a meta while the question was open: no new puzzle was
    made, or the chosen one was not used, so say the group changed."""
    _offered, _held, texts, call = await _run(choice=choice, meanwhile=meanwhile)
    assert call is None
    assert texts[-1] == CHANGED


async def test_the_chosen_puzzle_already_being_the_target_is_already_done():
    _offered, _held, texts, call = await _run(choice="kept", meanwhile=PID)
    assert call is None
    assert texts[-1] == ":x: This group is already a metapuzzle."
