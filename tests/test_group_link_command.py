"""`!link` in a group's general chat, and what PuzzleService does around group_link."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.group_link import Outcome
from tests.conftest import make_hunt, make_puzzle, make_round

PAGE = "https://a.ex/round/plum"
PLUM, OLIVE = 1, 2


async def _link(url, *outcomes, answer=None, puzzle=None, chat=True):
    """Run `!link url` in channel 77, with set_group_url giving *outcomes* in turn."""
    from bot.cogs.puzzles import Puzzles
    groups = {PLUM: make_round(id=PLUM, name="Plum"), OLIVE: make_round(id=OLIVE, name="Olive")}
    cog = Puzzles(MagicMock())
    cog.service = MagicMock(set_group_url=AsyncMock(side_effect=outcomes), refresh_group_pins=AsyncMock(),
                            set_puzzle_url=AsyncMock())
    cog.get_puzzle, cog.get_hunt = MagicMock(return_value=puzzle), MagicMock(return_value=make_hunt())
    cog.send_state, cog.send_not_puzzle_channel = AsyncMock(), AsyncMock()
    ctx = MagicMock(send=AsyncMock())
    ctx.channel.id = 77
    view = MagicMock(value=answer, wait=AsyncMock())
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as tdb, \
         patch("bot.cogs.puzzles.ConfirmView", return_value=view), \
         patch("bot.cogs.puzzles.after_puzzle_unlock", AsyncMock()):
        tdb.get_by_chat_channel.side_effect = lambda cid: groups[PLUM] if chat and cid == 77 else None
        tdb.get_by_attr.side_effect = lambda id: groups.get(id)
        await cog.link.callback.__wrapped__(cog, ctx, url=url)
    return SimpleNamespace(cog=cog, service=cog.service, said=[c.args[0] for c in ctx.send.await_args_list])


async def test_in_a_groups_chat_it_sets_the_groups_page():
    r = await _link(f"<{PAGE}>", Outcome(changed=True))
    assert r.service.set_group_url.await_args.args[1:] == (PLUM, PAGE)
    r.service.refresh_group_pins.assert_awaited_once_with((PLUM,))
    assert r.said == [f":white_check_mark: Plum's page is now <{PAGE}>"]


async def test_another_groups_page_moves_only_once_confirmed():
    taken = Outcome("page_taken", group_ids=(OLIVE,))
    r = await _link(PAGE, taken, Outcome(changed=True, group_ids=(OLIVE,)), answer=True)
    assert r.said[0] == "That page is already linked to Olive. Move it to Plum?"
    assert [c.kwargs for c in r.service.set_group_url.await_args_list] == [{}, {"clear_ids": (OLIVE,)}]
    r.service.refresh_group_pins.assert_awaited_once_with((PLUM, OLIVE))


@pytest.mark.parametrize("answer", [False, None])
async def test_cancel_or_no_answer_changes_nothing(answer):
    r = await _link(PAGE, Outcome("page_taken", group_ids=(OLIVE,)), answer=answer)
    assert r.service.set_group_url.await_count == 1
    assert r.said[-1] == ":x: Cancelled. No link was changed."


@pytest.mark.parametrize("error, words", [("bad_url", "isn't a web address"), ("move_changed", "try again")])
async def test_a_refusal_is_explained(error, words):
    r = await _link("nonsense", Outcome(error))
    assert words in r.said[0]
    r.service.refresh_group_pins.assert_not_awaited()


async def test_in_a_puzzles_channel_it_is_still_the_puzzles():
    fig = make_puzzle(id=5)
    r = await _link(PAGE, puzzle=fig, chat=False)
    assert r.service.set_puzzle_url.await_args.args[2:] == (fig, PAGE)
    r.service.set_group_url.assert_not_awaited()


async def test_anywhere_else():
    r = await _link(PAGE, chat=False)
    r.cog.send_not_puzzle_channel.assert_awaited_once()
    r.service.set_group_url.assert_not_awaited()


# ------------------------------------------------------------------- service
def _service():
    from bot.core.puzzle_service import PuzzleService
    return PuzzleService(MagicMock(), AsyncMock())


@pytest.mark.parametrize("outcome, pushed", [
    (Outcome(changed=True), True), (Outcome(group_ids=(OLIVE,)), True),
    (Outcome(), False), (Outcome("page_taken", group_ids=(OLIVE,)), False)])
async def test_the_board_hears_of_a_change_and_not_of_a_refusal(outcome, pushed):
    svc, hunt = _service(), make_hunt()
    with patch("bot.core.puzzle_service.group_link.set_link", return_value=outcome), \
         patch("bot.core.puzzle_service.group_link.share", return_value=[]):
        assert await svc.set_group_url(hunt, PLUM, PAGE) is outcome
    assert svc.notifier.board_changed.await_count == int(pushed)


async def test_a_change_reaches_the_other_teams_board_and_pin():
    svc, hunt, other = _service(), make_hunt(id=1), make_hunt(id=2)
    svc.refresh_group_pins = AsyncMock()
    theirs = make_round(id=21, name="Plum")
    with patch("bot.core.puzzle_service.group_link.set_link", return_value=Outcome(changed=True)), \
         patch("bot.core.puzzle_service.group_link.share", return_value=[(other, theirs)]):
        await svc.set_group_url(hunt, PLUM, PAGE)
    assert [c.args[0].id for c in svc.notifier.board_changed.await_args_list] == [2, 1]
    svc.refresh_group_pins.assert_awaited_once_with([21])


async def test_one_pin_that_fails_does_not_stop_the_next():
    svc, guild = _service(), MagicMock()
    svc.notifier.refresh_group_info.side_effect = [RuntimeError("discord"), None]
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as tdb, \
         patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
         patch("bot.core.puzzle_service.voice._guild_for_hunt", return_value=guild):
        tdb.get_by_attr.side_effect = lambda id: make_round(id=id)
        hdb.get_by_attr.return_value = make_hunt()
        await svc.refresh_group_pins([PLUM, OLIVE])
    assert [c.args[2].id for c in svc.notifier.refresh_group_info.await_args_list] == [PLUM, OLIVE]
