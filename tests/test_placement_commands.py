"""Discord side of per-answer placement (stage 3): answer forms of !feeds /
!feeds_only / !remove_from, and !feeds_nothing / !feeds_something."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.errors import SheetRefreshError
from bot.store.answer_data import AnswerData
from tests.conftest import make_cog, make_ctx, make_puzzle


def _setup(*answers, is_target=False):
    p = make_puzzle(id=1, is_target=is_target)
    p.answers = [AnswerData(id=i + 10, answer=t, position=i + 1)
                 for i, t in enumerate(answers)]
    cog = make_cog(puzzle=p)
    group = MagicMock()
    group.name = "Animals"
    group.target_puzzle_id = 99
    cog.get_channel_type = lambda ctx: "Puzzle"
    cog.get_guild = lambda ctx: "GUILD"
    cog.resolve_target_group = AsyncMock(return_value=group)
    cog._hunt_groups = lambda ctx: []     # no group answers to "CODE answer"
    cog.service.place_answer = AsyncMock()
    cog.service.unplace_answer = AsyncMock()
    cog.service.set_feeds_nothing = AsyncMock()
    cog.service.tag_with_edge = AsyncMock()
    cog.service.tag_edge_only = AsyncMock()
    cog.service.untag_from = AsyncMock()
    cog.service.refresh_matching_tab_safe = AsyncMock()
    cog.service._eligible = lambda puzzle: []
    cog._warn_stale_sheets = AsyncMock()
    ctx = make_ctx()
    ctx.interaction = None      # a bang invocation unless a test says otherwise
    return cog, p, group, ctx


def _last(ctx):
    return str(ctx.send.call_args_list[-1].args[0])


async def _run(coro):
    await coro
    import asyncio
    await asyncio.sleep(0)  # let the scheduled refresh task run


@pytest.mark.asyncio
async def test_bare_feeds_unchanged():
    cog, p, g, ctx = _setup("GREY WHALE")
    await _run(cog.feeds.callback(cog, ctx, "CODE"))
    cog.service.tag_with_edge.assert_awaited_once_with(p, g, "feeds", guild="GUILD", move_channel=True)
    cog.service.place_answer.assert_not_awaited()
    assert _last(ctx) == ":white_check_mark: This puzzle now feeds Animals. Meta sheets are being updated."


@pytest.mark.asyncio
async def test_feeds_answer():
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="grey whale"))
    cog.service.place_answer.assert_awaited_once_with(p, g, 11, only=False, guild="GUILD")
    cog.service.tag_with_edge.assert_not_awaited()
    cog.service.refresh_matching_tab_safe.assert_not_awaited()   # the seam's job (S1)
    assert _last(ctx) == (":white_check_mark: `GREY WHALE` now feeds Animals. "
                          "Meta sheets are being updated.")


@pytest.mark.asyncio
async def test_feeds_answer_text_beats_position():
    cog, p, g, ctx = _setup("2", "KIWI")
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="2"))
    assert cog.service.place_answer.await_args.args[2] == 10


@pytest.mark.asyncio
async def test_feeds_answer_by_position():
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="2"))
    assert cog.service.place_answer.await_args.args[2] == 11


@pytest.mark.asyncio
async def test_feeds_only_answer_never_moves_channel():
    cog, p, g, ctx = _setup("GREY WHALE")
    await _run(cog.feeds_only.callback(cog, ctx, "CODE", answer="GREY WHALE"))
    cog.service.place_answer.assert_awaited_once_with(p, g, 10, only=True, guild="GUILD")
    cog.service.tag_edge_only.assert_not_awaited()
    cog.service.refresh_matching_tab_safe.assert_not_awaited()   # the seam's job (S1)
    assert _last(ctx) == (":white_check_mark: `GREY WHALE` now feeds only Animals. "
                          "Meta sheets are being updated.")


@pytest.mark.asyncio
async def test_remove_from_answer():
    cog, p, g, ctx = _setup("GREY WHALE")
    await _run(cog.remove_from.callback(cog, ctx, "CODE", answer="GREY WHALE"))
    cog.service.unplace_answer.assert_awaited_once_with(p, g, 10, guild="GUILD")
    cog.service.untag_from.assert_not_awaited()
    cog.service.refresh_matching_tab_safe.assert_not_awaited()   # the seam's job (S1)
    assert _last(ctx) == ":white_check_mark: `GREY WHALE` no longer feeds Animals."


@pytest.mark.asyncio
async def test_bare_remove_from_untags_a_tagged_puzzle():
    cog, p, g, ctx = _setup("GREY WHALE")
    g.id = 5
    p.tags = [7, 5]
    await _run(cog.remove_from.callback(cog, ctx, "CODE"))
    # rehome: the channel leaves the group's category (to general if it was the last).
    cog.service.untag_from.assert_awaited_once_with(p, g, guild="GUILD", rehome=True)
    assert _last(ctx) == ":white_check_mark: This puzzle has been removed from Animals."


@pytest.mark.asyncio
async def test_bare_remove_from_says_when_the_puzzle_is_not_in_the_group():
    cog, p, g, ctx = _setup("GREY WHALE")
    g.id = 5
    p.tags = [7]
    await _run(cog.remove_from.callback(cog, ctx, "CODE"))
    cog.service.untag_from.assert_not_awaited()
    assert _last(ctx) == ":x: This puzzle isn't in Animals."


@pytest.mark.asyncio
async def test_remove_from_answer_not_placed():
    cog, p, g, ctx = _setup("GREY WHALE")
    cog.service.unplace_answer.side_effect = ValueError("not placed")
    await _run(cog.remove_from.callback(cog, ctx, "CODE", answer="GREY WHALE"))
    assert _last(ctx) == ":x: `GREY WHALE` isn't assigned to Animals."
    cog.service.refresh_matching_tab_safe.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("err,text", [
    ("no target", ":x: Animals has no metapuzzle, so an answer can't feed it."),
    ("mini", ":x: A mini-puzzle's answers feed its minimeta, so they can't be assigned to a meta."),
])
async def test_place_refusals(err, text):
    cog, p, g, ctx = _setup("GREY WHALE")
    cog.service.place_answer.side_effect = ValueError(err)
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="GREY WHALE"))
    assert _last(ctx) == text
    cog.service.refresh_matching_tab_safe.assert_not_awaited()


@pytest.mark.asyncio
async def test_place_sheet_error_warns_and_still_confirms():
    cog, p, g, ctx = _setup("GREY WHALE")
    cog.service.place_answer.side_effect = SheetRefreshError(failed_group_ids=[1])
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="GREY WHALE"))
    cog._warn_stale_sheets.assert_awaited_once()
    assert "now feeds Animals" in _last(ctx)


@pytest.mark.asyncio
@pytest.mark.parametrize("cmd,kw", [
    ("feeds", {"meta_code": "CODE"}), ("feeds_only", {"meta_code": "CODE"}),
    ("remove_from", {"meta_code": "CODE"}), ("feeds_nothing", {}), ("feeds_something", {}),
])
async def test_no_answers_yet(cmd, kw):
    cog, p, g, ctx = _setup()
    args = [kw["meta_code"]] if kw else []
    await getattr(cog, cmd).callback(cog, ctx, *args, answer="X")
    assert _last(ctx) == ":x: This puzzle has no answers yet."


@pytest.mark.asyncio
async def test_unknown_answer_lists_answers_with_placements():
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    p.answers[0].placements = [5]
    cog.service._eligible = lambda puzzle: [5]
    placed = MagicMock()
    placed.name = "Fruit"
    with patch("bot.cogs.puzzles.TagGroupJsonDb.get_by_attr", return_value=placed):
        await _run(cog.feeds.callback(cog, ctx, "CODE", answer="NOPE"))
    msg = _last(ctx)
    assert msg.startswith(":x: No answer matches `NOPE`.")
    assert "1. `KIWI` → Fruit" in msg
    assert "2. `GREY WHALE`" in msg and "GREY WHALE` →" not in msg
    cog.service.place_answer.assert_not_awaited()


@pytest.mark.asyncio
async def test_feeds_nothing_forms():
    cog, p, g, ctx = _setup("GREY WHALE")
    await _run(cog.feeds_nothing.callback(cog, ctx, answer="GREY WHALE"))
    cog.service.set_feeds_nothing.assert_awaited_with(p, 10, True, guild="GUILD")
    assert _last(ctx) == (":white_check_mark: `GREY WHALE` feeds nothing, "
                          "so it's out of the Meta Matching tab's unassigned list.")
    await _run(cog.feeds_nothing.callback(cog, ctx))
    cog.service.set_feeds_nothing.assert_awaited_with(p, None, True, guild="GUILD")
    assert _last(ctx) == (":white_check_mark: This puzzle feeds nothing, so it and its "
                          "answers are out of the Meta Matching tab's unassigned list.")
    cog.service.refresh_matching_tab_safe.assert_not_awaited()   # the seam's job (S1)


@pytest.mark.asyncio
async def test_feeds_something_forms():
    cog, p, g, ctx = _setup("GREY WHALE")
    await _run(cog.feeds_something.callback(cog, ctx, answer="GREY WHALE"))
    cog.service.set_feeds_nothing.assert_awaited_with(p, 10, False, guild="GUILD")
    assert _last(ctx) == ":white_check_mark: `GREY WHALE` is back in the Meta Matching tab's unassigned list."
    await _run(cog.feeds_something.callback(cog, ctx))
    cog.service.set_feeds_nothing.assert_awaited_with(p, None, False, guild="GUILD")
    assert _last(ctx) == ":white_check_mark: This puzzle is back in the Meta Matching tab's unassigned list."
    cog.service.refresh_matching_tab_safe.assert_not_awaited()   # the seam's job (S1)


@pytest.mark.asyncio
async def test_metapuzzle_feeds_nothing_reaches_the_service():
    # User, 2026-12-10: any puzzle may feed nothing, a meta included (was refused).
    cog, p, g, ctx = _setup("GREY WHALE", is_target=True)
    await _run(cog.feeds_nothing.callback(cog, ctx, answer=""))
    cog.service.set_feeds_nothing.assert_awaited_with(p, None, True, guild="GUILD")
    assert "Metapuzzles never appear" not in _last(ctx)


# --- over-fill warning line (stage 4a) -------------------------------------

from bot.core.matching import MetaCount  # noqa: E402


def _mc(need, confirmed=True, assigned=3, pending=0, expected=3):
    return MetaCount(1, assigned, pending, expected, confirmed, need)


def _meta(cog, group, counts):
    # The warning follows the derived kind (S2), not group.type.
    cog.service.group_meta_kind = MagicMock(return_value="meta")
    cog.service.feeding_counts = MagicMock(side_effect=counts)


@pytest.mark.asyncio
async def test_feeds_answer_overfill_line():
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    _meta(cog, g, [_mc(0), _mc(-1, assigned=4)])
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="grey whale"))
    lines = _last(ctx).split("\n")
    assert len(lines) == 2 and lines[0].startswith(":white_check_mark:")
    assert lines[-1] == "⚠ Animals now has 4 of an expected 3."


@pytest.mark.asyncio
async def test_feeds_only_answer_overfill_line():
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    _meta(cog, g, [_mc(0), _mc(-1, assigned=4)])
    await _run(cog.feeds_only.callback(cog, ctx, "CODE", answer="grey whale"))
    assert _last(ctx).split("\n")[-1] == "⚠ Animals now has 4 of an expected 3."


@pytest.mark.asyncio
async def test_bare_feeds_overfill_line():
    cog, p, g, ctx = _setup("KIWI")
    _meta(cog, g, [_mc(0), _mc(-1, assigned=3, pending=1)])
    await _run(cog.feeds.callback(cog, ctx, "CODE"))
    assert _last(ctx).split("\n")[-1] == "⚠ Animals now has 4 of an expected 3."


@pytest.mark.asyncio
async def test_bare_feeds_only_overfill_line():
    cog, p, g, ctx = _setup("KIWI")
    _meta(cog, g, [_mc(0), _mc(-1, assigned=3, pending=1)])
    await _run(cog.feeds_only.callback(cog, ctx, "CODE"))
    assert _last(ctx).split("\n")[-1] == "⚠ Animals now has 4 of an expected 3."


@pytest.mark.asyncio
async def test_guess_has_no_overfill_line():
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    _meta(cog, g, [_mc(0, confirmed=False), _mc(-1, confirmed=False, assigned=4)])
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="grey whale"))
    assert "⚠" not in _last(ctx)


@pytest.mark.asyncio
async def test_non_metapuzzle_group_skips_counts():
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    g.type = "Round"
    cog.service.group_meta_kind = MagicMock(return_value="capstone")
    cog.service.feeding_counts = MagicMock()
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="grey whale"))
    cog.service.feeding_counts.assert_not_called()
    assert "⚠" not in _last(ctx)


@pytest.mark.asyncio
async def test_overfill_before_is_taken_before_the_mutation():
    """The 'before' count must be read ahead of the write, or nothing would ever warn."""
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    _meta(cog, g, [_mc(0), _mc(-1, assigned=4)])

    async def mutate(*args, **kwargs):
        assert cog.service.feeding_counts.call_count == 1

    cog.service.place_answer.side_effect = mutate
    cog.service.tag_with_edge.side_effect = mutate
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="grey whale"))
    cog.service.place_answer.assert_awaited_once()
    cog.service.feeding_counts.reset_mock()
    cog.service.feeding_counts.side_effect = [_mc(0), _mc(-1, assigned=3, pending=1)]
    await _run(cog.feeds.callback(cog, ctx, "CODE"))
    cog.service.tag_with_edge.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_meta_that_cannot_overfill_reads_its_counts_once():
    """An unconfirmed (or unknown) count can never warn, and a tag doesn't
    change it, so !feeds on such a meta reads the whole hunt only once."""
    for before in (_mc(0, confirmed=False), _mc(None, confirmed=False, expected=None)):
        cog, p, g, ctx = _setup("KIWI")
        _meta(cog, g, [before, _mc(-1, assigned=4)])
        await _run(cog.feeds.callback(cog, ctx, "CODE"))
        assert cog.service.feeding_counts.call_count == 1
        assert "⚠" not in _last(ctx)


@pytest.mark.asyncio
async def test_feeding_counts_are_read_off_the_event_loop():
    import threading
    cog, p, g, ctx = _setup("KIWI")
    threads = []
    counts = iter([_mc(0), _mc(-1, assigned=3, pending=1)])

    def read(*_a):
        threads.append(threading.current_thread())
        return next(counts)
    cog.service.group_meta_kind = MagicMock(return_value="meta")
    cog.service.feeding_counts = MagicMock(side_effect=read)
    await _run(cog.feeds.callback(cog, ctx, "CODE"))
    assert len(threads) == 2
    assert all(t is not threading.main_thread() for t in threads)
    assert _last(ctx).split("\n")[-1] == "⚠ Animals now has 4 of an expected 3."


# ------ A5 (review 2026-11-29): the whole argument is tried as a group reference first

def _named_groups(*names):
    from bot.store.tag_group_data import TagGroupData
    return [TagGroupData(id=50 + i, name=n, group_code=f"GRP{i:03d}", target_puzzle_id=90 + i)
            for i, n in enumerate(names)]


def _setup_real_resolver(groups, *answers):
    cog, p, _g, ctx = _setup(*answers)
    del cog.resolve_target_group          # use the real resolver
    del cog._hunt_groups
    patcher = patch("bot.cogs.puzzles.TagGroupJsonDb")
    db = patcher.start()
    db.get_all.return_value = groups
    return cog, p, ctx, patcher


@pytest.mark.asyncio
async def test_remove_from_a_group_named_like_code_plus_answer_removes_the_puzzle():
    """`!remove_from Act 2` with a group named "Act 2" and a two-answer puzzle
    removes the puzzle from "Act 2" (it used to unplace answer 2)."""
    groups = _named_groups("Prologue", "Act 2")    # "Act" alone resolves to it too
    cog, p, ctx, patcher = _setup_real_resolver(groups, "KIWI", "GREY WHALE")
    p.tags = [groups[1].id]     # in the group, so there is a tag to remove
    try:
        await _run(cog.remove_from.callback(cog, ctx, "Act", answer="2"))
    finally:
        patcher.stop()
    cog.service.untag_from.assert_awaited_once_with(p, groups[1], guild="GUILD", rehome=True)
    cog.service.unplace_answer.assert_not_awaited()
    assert _last(ctx) == ":white_check_mark: This puzzle has been removed from Act 2."


@pytest.mark.asyncio
@pytest.mark.parametrize("cmd,service", [("feeds", "tag_with_edge"),
                                         ("feeds_only", "tag_edge_only")])
async def test_feeds_an_unquoted_two_word_group_name(cmd, service):
    """`!feeds Ocarina Temple` (unquoted) tags the puzzle to "Ocarina Temple",
    even though "Ocarina" alone also resolves to it."""
    groups = _named_groups("Forest Temple", "Ocarina Temple")
    cog, p, ctx, patcher = _setup_real_resolver(groups, "KIWI")
    try:
        await _run(getattr(cog, cmd).callback(cog, ctx, "Ocarina", answer="Temple"))
    finally:
        patcher.stop()
    getattr(cog.service, service).assert_awaited_once()
    assert getattr(cog.service, service).await_args.args[:3] == (p, groups[1], "feeds")
    cog.service.place_answer.assert_not_awaited()


@pytest.mark.asyncio
async def test_code_then_answer_still_splits_off_the_answer():
    """No group answers to the whole string: the first word is the group and
    the rest the answer, as before -- here "GRP001 2", which the loose
    substring match would find in "Act 2 GRP001 51" were ids counted."""
    groups = _named_groups("Act 1", "Act 2")
    groups[1].id = 251                    # haystack "act 2 grp001 251" contains "grp001 2"
    cog, p, ctx, patcher = _setup_real_resolver(groups, "KIWI", "GREY WHALE")
    try:
        await _run(cog.remove_from.callback(cog, ctx, "GRP001", answer="2"))
    finally:
        patcher.stop()
    cog.service.unplace_answer.assert_awaited_once_with(p, groups[1], 11, guild="GUILD")
    cog.service.untag_from.assert_not_awaited()


@pytest.mark.asyncio
async def test_feeds_an_unquoted_two_word_group_name_then_an_answer():
    """`!feeds Ocarina Temple GREY WHALE` (unquoted) places GREY WHALE on
    "Ocarina Temple"; it used to look for a group "Ocarina"."""
    groups = _named_groups("Forest Temple", "Ocarina Temple")
    cog, p, ctx, patcher = _setup_real_resolver(groups, "KIWI", "GREY WHALE")
    try:
        await _run(cog.feeds.callback(cog, ctx, "Ocarina", answer="Temple GREY WHALE"))
    finally:
        patcher.stop()
    cog.service.place_answer.assert_awaited_once_with(p, groups[1], 11, only=False,
                                                      guild="GUILD")


@pytest.mark.asyncio
async def test_ambiguous_split_names_both_groups_and_says_to_quote():
    """`!add_to_meta Act 2` with groups "Act" and "Act 2" could be either:
    nothing is tagged, and the reply lists both and shows the quoted form
    under the command name the user typed."""
    groups = _named_groups("Act", "Act 2")
    cog, p, ctx, patcher = _setup_real_resolver(groups, "KIWI", "GREY WHALE")
    ctx.invoked_with = "add_to_meta"
    try:
        await _run(cog.feeds.callback(cog, ctx, "Act", answer="2"))
    finally:
        patcher.stop()
    cog.service.tag_with_edge.assert_not_awaited()
    cog.service.place_answer.assert_not_awaited()
    assert _last(ctx) == (
        ":grey_question: That could mean more than one group:\n"
        "• Act (`GRP000`)\n"
        "• Act 2 (`GRP001`)\n"
        'Put the group name in quotes, e.g. `!add_to_meta "<name>" <answer>`.')


@pytest.mark.asyncio
async def test_one_word_inside_two_names_gets_the_be_more_specific_reply():
    """`!feeds Red` with "Red Meta" and "Red Herring": no split point is in
    doubt, so quoting would not help -- resolve_target_group's reply."""
    groups = _named_groups("Red Meta", "Red Herring")
    cog, p, ctx, patcher = _setup_real_resolver(groups, "KIWI")
    ctx.invoked_with = "feeds"
    try:
        await _run(cog.feeds.callback(cog, ctx, "Red"))
    finally:
        patcher.stop()
    cog.service.tag_with_edge.assert_not_awaited()
    assert _last(ctx) == (
        ":grey_question: `Red` matches several groups — be more specific:\n"
        "• Red Meta (`GRP000`)\n"
        "• Red Herring (`GRP001`)")


@pytest.mark.asyncio
async def test_slash_fields_are_taken_as_given():
    """/feeds meta_code:Ocarina answer:Temple -- the fields are already
    separate, so "Ocarina" is the group and "Temple" the answer to place."""
    groups = _named_groups("Forest Temple", "Ocarina Temple")
    cog, p, ctx, patcher = _setup_real_resolver(groups, "KIWI", "TEMPLE")
    ctx.interaction = MagicMock()
    try:
        await _run(cog.feeds.callback(cog, ctx, "Ocarina", answer="Temple"))
    finally:
        patcher.stop()
    cog.service.place_answer.assert_awaited_once_with(p, groups[1], 11, only=False,
                                                      guild="GUILD")
    cog.service.tag_with_edge.assert_not_awaited()


@pytest.mark.asyncio
async def test_quoted_group_then_answer_splits():
    groups = _named_groups("Forest Temple", "Ocarina Temple")
    cog, p, ctx, patcher = _setup_real_resolver(groups, "KIWI", "GREY WHALE")
    try:
        await _run(cog.feeds.callback(cog, ctx, "Ocarina Temple", answer="grey whale"))
    finally:
        patcher.stop()
    cog.service.place_answer.assert_awaited_once_with(p, groups[1], 11, only=False,
                                                      guild="GUILD")


@pytest.mark.asyncio
async def test_overfill_follows_derived_kind_not_stored_type():
    """S2: a Capstone-typed group the board calls a meta still warns."""
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    g.type = "Capstone"
    cog.service.group_meta_kind = MagicMock(return_value="meta")
    cog.service.feeding_counts = MagicMock(side_effect=[_mc(0), _mc(-1, assigned=4)])
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="grey whale"))
    cog.service.group_meta_kind.assert_called_with(g)
    assert _last(ctx).split("\n")[-1] == "⚠ Animals now has 4 of an expected 3."


@pytest.mark.asyncio
async def test_metapuzzle_typed_metameta_warns_like_a_meta():
    """Ruling 1e (user, 2026-12-11): a group fed only by target puzzles takes a count."""
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    g.type = "Metapuzzle"
    cog.service.group_meta_kind = MagicMock(return_value="metameta")
    cog.service.feeding_counts = MagicMock(side_effect=[_mc(0), _mc(-1, assigned=4)])
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="grey whale"))
    assert _last(ctx).split("\n")[-1] == "⚠ Animals now has 4 of an expected 3."


@pytest.mark.asyncio
async def test_metapuzzle_typed_capstone_skips_counts():
    """S2: a Metapuzzle-typed group the board calls a capstone takes no count."""
    cog, p, g, ctx = _setup("KIWI", "GREY WHALE")
    g.type = "Metapuzzle"
    cog.service.group_meta_kind = MagicMock(return_value="capstone")
    cog.service.feeding_counts = MagicMock()
    await _run(cog.feeds.callback(cog, ctx, "CODE", answer="grey whale"))
    cog.service.feeding_counts.assert_not_called()
    assert "⚠" not in _last(ctx)
