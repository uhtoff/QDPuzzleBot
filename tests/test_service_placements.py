"""PuzzleService placement seams (multiple answers, stage 3): every answer write
and every feeds-tag change keeps answer placements right."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.notifier import NullNotifier, build_feeder_announcement
from bot.core.placements import is_unassigned_puzzle
from bot.store.answer_data import AnswerData
from bot.store.tag_group_data import TagGroupData
from tests.conftest import make_hunt, make_puzzle

G1, G2, G3, BARE = 101, 102, 103, 104
T1 = make_puzzle(id=201, name="Meta One", channel_id=901, is_target=True)
T2 = make_puzzle(id=202, name="Meta Two", channel_id=902, is_target=True)
T3 = make_puzzle(id=203, name="Meta Three", channel_id=903, is_target=True)
GROUPS = {
    G1: TagGroupData(id=G1, name="g1", target_puzzle_id=T1.id),
    G2: TagGroupData(id=G2, name="g2", target_puzzle_id=T2.id),
    G3: TagGroupData(id=G3, name="g3", target_puzzle_id=T3.id),
    BARE: TagGroupData(id=BARE, name="bare", target_puzzle_id=0),
}
TARGETS = {t.id: t for t in (T1, T2, T3)}


def _service():
    from bot.core.puzzle_service import PuzzleService

    bot = MagicMock()
    bot.get_cog.return_value = None          # no GoogleSheets cog
    notifier = NullNotifier()
    notifier.feeder_answer_changed = AsyncMock()
    return PuzzleService(bot, notifier=notifier), notifier.feeder_answer_changed


@pytest.fixture
def patched():
    stack = []
    mocks = {}
    for name in ("PuzzleJsonDb", "TagGroupJsonDb", "HuntJsonDb", "GuildSettingsDb"):
        p = patch(f"bot.core.puzzle_service.{name}")
        mocks[name] = p.start()
        stack.append(p)
    mocks["TagGroupJsonDb"].get_by_attr.side_effect = lambda id=None, **_: GROUPS.get(id)
    mocks["TagGroupJsonDb"].get_target_puzzle_ids.side_effect = lambda ids: {
        g: GROUPS[g].target_puzzle_id or 0 for g in ids if g in GROUPS}
    mocks["PuzzleJsonDb"].get_by_attr.side_effect = lambda id=None, **_: TARGETS.get(id)
    mocks["PuzzleJsonDb"].get_all_from_hunt.return_value = []
    mocks["PuzzleJsonDb"].get_minis.return_value = []
    mocks["HuntJsonDb"].get_by_attr.return_value = make_hunt()
    mocks["GuildSettingsDb"].get.return_value = None
    yield mocks
    for p in stack:
        p.stop()


def _feeding(*gids, answers=None, solved=False):
    p = make_puzzle(id=1, solved=solved, status="solved" if solved else "")
    for gid in gids:
        p.add_edge(gid, "feeds")
    if answers is not None:
        p.answers = answers
        p.solution = "/".join(a.answer for a in answers)
        p.expected_answers = len(answers) if solved else len(answers) + 1
        p.expected_answers_confirmed = solved
    return p


def _ans(aid, text, placements=(), feeds_nothing=False):
    return AnswerData(id=aid, answer=text, position=aid, placements=list(placements),
                      feeds_nothing=feeds_nothing)


# ------------------------------------------------------------------ auto-placement

@pytest.mark.asyncio
async def test_solve_one_target_auto_places(patched):
    svc, announce = _service()
    p = _feeding(G1)
    await svc.solve(None, make_hunt(), p, "x")
    assert p.answers is not None and p.answers[0].placements == [G1]
    announce.assert_awaited_once()
    assert announce.await_args.args[2] == [T1]
    assert announce.await_args.args[3] == "solved"


@pytest.mark.asyncio
async def test_solve_auto_places_before_the_first_commit(patched):
    seen = []
    patched["PuzzleJsonDb"].commit.side_effect = lambda pz: seen.append(
        ([list(a.placements) for a in pz.answers or []], pz.answers_dirty))
    svc, _ = _service()
    await svc.solve(None, make_hunt(), _feeding(G1), "x")
    assert seen[0] == ([[G1]], True)


@pytest.mark.asyncio
async def test_solve_single_answer_two_targets_lands_on_both_and_announces_to_both(patched):
    # Was "lands unplaced and announces nowhere"; user, 2026-12-12: a single
    # answer goes to every group its puzzle feeds.
    svc, announce = _service()
    p = _feeding(G1, G2)
    await svc.solve(None, make_hunt(), p, "x")
    assert p.answers is not None and p.answers[0].placements == [G1, G2]
    announce.assert_awaited_once()
    assert announce.await_args.args[2] == [T1, T2]


@pytest.mark.asyncio
async def test_partial_announces_only_to_the_new_answers_target(patched):
    # a1 sits on G2 by hand; the new answer auto-places nowhere (two targets) ...
    svc, announce = _service()
    p = _feeding(G1, G2, answers=[_ans(1, "A", [G2])])
    await svc.add_partial(None, make_hunt(), p, "b")
    assert [a.placements for a in p.answers or []] == [[G2], []]
    announce.assert_not_awaited()


@pytest.mark.asyncio
async def test_partial_with_one_target_announces_there(patched):
    svc, announce = _service()
    p = _feeding(G1, answers=[_ans(1, "A", [G1])])
    await svc.add_partial(None, make_hunt(), p, "b")
    assert [a.placements for a in p.answers or []] == [[G1], [G1]]
    announce.assert_awaited_once()
    assert announce.await_args.args[2:4] == ([T1], "partial")


@pytest.mark.asyncio
async def test_add_solution_on_a_solved_puzzle_auto_places(patched):
    svc, announce = _service()
    p = _feeding(G1, answers=[_ans(1, "A", [G1])], solved=True)
    await svc.add_solution(None, make_hunt(), p, "b")
    assert [a.placements for a in p.answers or []] == [[G1], [G1]]
    assert announce.await_args.args[2:4] == ([T1], "added")


@pytest.mark.asyncio
async def test_a_mini_gets_no_placements_and_keeps_its_minimeta(patched):
    svc, announce = _service()
    p = _feeding(G1)
    p.mini_of = T3.id
    await svc.solve(None, make_hunt(), p, "x")
    assert p.answers is not None and p.answers[0].placements == []
    # Unchanged path: feeds_targets (fed group's meta + the minimeta).
    assert announce.await_args.args[2] == [T1, T3]


# ------------------------------------------------------------------ bare tag forms

@pytest.mark.asyncio
async def test_bare_feeds_places_all_answers_and_clears_flags(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A"), _ans(2, "B", feeds_nothing=True)
    p = _feeding(answers=[a1, a2], solved=True)
    p.feeds_nothing = True
    seen = []
    patched["PuzzleJsonDb"].commit.side_effect = lambda pz: seen.append(pz.answers_dirty)
    await svc.tag_with_edge(p, GROUPS[G2], "feeds")
    assert a1.placements == [G2] and a2.placements == [G2]
    assert (a1.feeds_nothing, a2.feeds_nothing, p.feeds_nothing) == (False, False, False)
    assert seen == [True]


@pytest.mark.asyncio
async def test_adding_a_multi_answer_puzzle_leaves_answers_already_on_a_meta(patched):
    # Dashboard "Add to group" / !feeds (user, 2026-12-06): only the answers not
    # already on another meta join the new one.
    svc, _ = _service()
    on_g1, loose = _ans(1, "A", placements=[G1]), _ans(2, "B")
    p = _feeding(G1, answers=[on_g1, loose], solved=True)
    await svc.tag_with_edge(p, GROUPS[G2], "feeds")
    assert on_g1.placements == [G1] and loose.placements == [G2]


@pytest.mark.asyncio
async def test_moving_a_multi_answer_puzzle_still_moves_every_answer(patched):
    # "Move to" is unchanged: the puzzle and all its answers go.
    svc, _ = _service()
    on_g1, loose = _ans(1, "A", placements=[G1]), _ans(2, "B")
    p = _feeding(G1, answers=[on_g1, loose], solved=True)
    await svc.tag_edge_only(p, GROUPS[G2], "feeds")
    assert on_g1.placements == [G2] and loose.placements == [G2]


@pytest.mark.asyncio
async def test_moving_a_multi_answer_puzzle_brings_a_feeds_nothing_answer_too(patched):
    # Review 2026-12-08: the move shared Add's rule, so an answer flagged feeds
    # nothing stayed behind. A whole-puzzle move puts every answer on the meta.
    svc, _ = _service()
    on_g1, nothing = _ans(1, "A", placements=[G1]), _ans(2, "B", feeds_nothing=True)
    p = _feeding(G1, answers=[on_g1, nothing], solved=True)
    await svc.tag_edge_only(p, GROUPS[G2], "feeds")
    assert on_g1.placements == [G2] and nothing.placements == [G2]
    assert nothing.feeds_nothing is False


@pytest.mark.asyncio
async def test_adding_a_multi_answer_puzzle_still_leaves_a_feeds_nothing_answer_out(patched):
    svc, _ = _service()
    on_g1, nothing = _ans(1, "A", placements=[G1]), _ans(2, "B", feeds_nothing=True)
    p = _feeding(G1, answers=[on_g1, nothing], solved=True)
    await svc.tag_with_edge(p, GROUPS[G2], "feeds")
    assert nothing.placements == [] and nothing.feeds_nothing is True


@pytest.mark.asyncio
async def test_bare_feeds_with_no_answers_clears_the_puzzle_flag(patched):
    svc, _ = _service()
    p = _feeding()
    p.answers = []
    p.feeds_nothing = True
    await svc.tag_with_edge(p, GROUPS[G2], "feeds")
    assert p.feeds_nothing is False


@pytest.mark.asyncio
async def test_bare_feeds_to_a_targetless_group_places_nothing(patched):
    svc, _ = _service()
    a1 = _ans(1, "A")
    p = _feeding(answers=[a1], solved=True)
    p.feeds_nothing = True
    await svc.tag_with_edge(p, GROUPS[BARE], "feeds")
    assert a1.placements == []
    assert p.feeds_nothing is True


@pytest.mark.asyncio
async def test_informs_tag_places_nothing(patched):
    svc, _ = _service()
    a1 = _ans(1, "A")
    p = _feeding(answers=[a1], solved=True)
    await svc.tag_with_edge(p, GROUPS[G2], "informs")
    assert a1.placements == []


@pytest.mark.asyncio
async def test_feeds_only_bare_moves_all_answers(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1]), _ans(2, "B", [G1, G3])
    p = _feeding(G1, G3, answers=[a1, a2], solved=True)
    await svc.tag_edge_only(p, GROUPS[G2], "feeds")
    assert a1.placements == [G2] and a2.placements == [G2]
    assert [g for g in p.tags if p.has_edge(g, "feeds")] == [G2]


@pytest.mark.asyncio
async def test_untag_from_drops_placements_on_that_group_only(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1, G2]), _ans(2, "B", [G2])
    p = _feeding(G1, G2, answers=[a1, a2], solved=True)
    seen = []
    patched["PuzzleJsonDb"].commit.side_effect = lambda pz: seen.append(pz.answers_dirty)
    await svc.untag_from(p, GROUPS[G1], edge="feeds")
    assert a1.placements == [G2] and a2.placements == [G2]
    assert seen == [True]


@pytest.mark.asyncio
async def test_untag_from_whole_membership_drops_placements(patched):
    svc, _ = _service()
    a1 = _ans(1, "A", [G1, G2])
    p = _feeding(G1, G2, answers=[a1], solved=True)
    await svc.untag_from(p, GROUPS[G1])
    assert a1.placements == [G2]


@pytest.mark.asyncio
async def test_untag_informs_keeps_placements(patched):
    svc, _ = _service()
    a1 = _ans(1, "A", [G1])
    p = _feeding(G1, answers=[a1], solved=True)
    p.add_edge(G1, "informs")
    await svc.untag_from(p, GROUPS[G1], edge="informs")
    assert a1.placements == [G1]


@pytest.mark.asyncio
async def test_retag_to_none_drops_the_groups_placements(patched):
    svc, _ = _service()
    a1 = _ans(1, "A", [G1, G2])
    p = _feeding(G1, G2, answers=[a1], solved=True)
    await svc.tag_with_edge(p, GROUPS[G1], "none")
    assert a1.placements == [G2]


# ------------------------------------------------------------------ place / unplace one answer

@pytest.mark.asyncio
async def test_place_answer_adds_tag_without_placing_others(patched):
    svc, announce = _service()
    a1, a2 = _ans(1, "A"), _ans(2, "B")
    p = _feeding(answers=[a1, a2], solved=True)
    await svc.place_answer(p, GROUPS[G1], 1, only=False, guild="guild")
    assert p.has_edge(G1, "feeds")
    assert a1.placements == [G1] and a2.placements == []
    announce.assert_awaited_once_with("guild", p, [T1], "placed", p.solution, p.solution,
                                      answer="A")


@pytest.mark.asyncio
async def test_place_answer_only_removes_other_placements_and_the_emptied_tag(patched):
    # A move leaves no trace (user, 2026-12-06; until then an unfinished puzzle
    # kept the emptied tag): G3 held only the moved answer, so the puzzle leaves
    # it; G1 still holds B, so it stays. Every touched group is re-rendered.
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1, G3]), _ans(2, "B", [G1])
    p = _feeding(G1, G2, G3, answers=[a1, a2], solved=False)
    refreshed = []

    async def _refresh(hunt, groups):
        refreshed.extend(g.id for g in groups if g is not None)
        return []

    svc.refresh_targets = _refresh
    await svc.place_answer(p, GROUPS[G2], 1, only=True)
    assert a1.placements == [G2] and a2.placements == [G1]
    assert p.has_edge(G1, "feeds") and p.has_edge(G2, "feeds")
    assert not p.has_edge(G3, "feeds")
    assert sorted(refreshed) == [G1, G2, G3]


@pytest.mark.asyncio
async def test_place_answer_already_placed_announces_nothing(patched):
    svc, announce = _service()
    a1 = _ans(1, "A", [G1])
    p = _feeding(G1, answers=[a1], solved=True)
    await svc.place_answer(p, GROUPS[G1], 1, only=False)
    announce.assert_not_awaited()


@pytest.mark.asyncio
async def test_place_answer_unknown_id_raises_before_writing(patched):
    svc, _ = _service()
    p = _feeding(answers=[_ans(1, "A")], solved=True)
    with pytest.raises(LookupError):
        await svc.place_answer(p, GROUPS[G1], 99, only=False)
    patched["PuzzleJsonDb"].commit.assert_not_called()
    assert not p.has_edge(G1, "feeds")


@pytest.mark.asyncio
async def test_place_answer_targetless_group_refused(patched):
    svc, _ = _service()
    a1 = _ans(1, "A")
    p = _feeding(answers=[a1], solved=True)
    with pytest.raises(ValueError, match="no target"):
        await svc.place_answer(p, GROUPS[BARE], 1, only=False)
    patched["PuzzleJsonDb"].commit.assert_not_called()
    patched["PuzzleJsonDb"].tag_puzzle_with_edge.assert_not_called()
    assert a1.placements == [] and not p.has_edge(BARE, "feeds")


@pytest.mark.asyncio
async def test_place_answer_on_mini_refused(patched):
    svc, _ = _service()
    a1 = _ans(1, "A")
    p = _feeding(answers=[a1], solved=True)
    p.mini_of = T3.id
    with pytest.raises(ValueError, match="mini"):
        await svc.place_answer(p, GROUPS[G1], 1, only=False)
    patched["PuzzleJsonDb"].commit.assert_not_called()
    patched["PuzzleJsonDb"].tag_puzzle_with_edge.assert_not_called()
    assert a1.placements == [] and not p.has_edge(G1, "feeds")


@pytest.mark.asyncio
async def test_tag_with_edge_feeds_on_mini_is_refused_and_places_nothing(patched):
    svc, _ = _service()
    a1 = _ans(1, "A", feeds_nothing=True)
    p = _feeding(answers=[a1], solved=True)
    p.mini_of = T3.id
    p.feeds_nothing = True
    with pytest.raises(RuntimeError, match="mini_no_tags"):
        await svc.tag_with_edge(p, GROUPS[G1], "feeds")
    assert not p.has_edge(G1, "feeds")
    assert a1.placements == []
    assert (a1.feeds_nothing, p.feeds_nothing) == (True, True)


@pytest.mark.asyncio
async def test_unplace_answer_not_placed_raises(patched):
    svc, _ = _service()
    # A stale placement (no feeds edge to G2 any more) is not an effective one.
    p = _feeding(G1, answers=[_ans(1, "A", [G2])], solved=True)
    with pytest.raises(ValueError, match="not placed"):
        await svc.unplace_answer(p, GROUPS[G1], 1)
    with pytest.raises(ValueError, match="not placed"):
        await svc.unplace_answer(p, GROUPS[G2], 1)
    patched["PuzzleJsonDb"].commit.assert_not_called()


@pytest.mark.asyncio
async def test_unplace_answer_takes_the_puzzle_off_the_emptied_meta(patched):
    # Was "keeps the tag" for an unfinished puzzle (2026-11-29). Remove leaves no
    # trace, like a move (user, 2026-12-07): G1 now holds none of its answers.
    svc, _ = _service()
    a1 = _ans(1, "A", [G1, G2])
    p = _feeding(G1, G2, answers=[a1], solved=False)
    await svc.unplace_answer(p, GROUPS[G1], 1)
    assert a1.placements == [G2]
    assert not p.has_edge(G1, "feeds") and p.has_edge(G2, "feeds")
    assert p.answers_dirty is True


@pytest.mark.asyncio
async def test_unplace_answer_keeps_a_meta_still_holding_another_answer(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1]), _ans(2, "B", [G1])
    p = _feeding(G1, answers=[a1, a2], solved=False)
    await svc.unplace_answer(p, GROUPS[G1], 1)
    assert a1.placements == [] and p.has_edge(G1, "feeds")


@pytest.mark.asyncio
async def test_unplace_answer_unknown_id_raises(patched):
    svc, _ = _service()
    p = _feeding(G1, answers=[_ans(1, "A", [G1])], solved=True)
    with pytest.raises(LookupError):
        await svc.unplace_answer(p, GROUPS[G1], 99)


# ------------------------------------------------------------------ feeds nothing

@pytest.mark.asyncio
async def test_puzzle_feeds_nothing_applies_to_later_answers(patched):
    svc, _ = _service()
    p = _feeding(G1)
    p.answers = []
    await svc.set_feeds_nothing(p, None, True)
    assert not p.has_edge(G1, "feeds")
    assert p.feeds_nothing is True

    await svc.add_partial(None, make_hunt(), p, "x")
    x = (p.answers or [])[0]
    assert x.feeds_nothing is True and x.placements == []
    assert is_unassigned_puzzle(p, svc._eligible(p)) is False

    await svc.tag_with_edge(p, GROUPS[G1], "feeds")
    assert p.feeds_nothing is False
    assert x.feeds_nothing is False and x.placements == [G1]


@pytest.mark.asyncio
async def test_feeds_nothing_puzzle_on_drops_every_feeds_tag_and_placement(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1]), _ans(2, "B", [G2])
    p = _feeding(G1, G2, answers=[a1, a2], solved=True)
    svc.refresh_header_links = AsyncMock()
    await svc.set_feeds_nothing(p, None, True)
    assert [g for g in p.tags if p.has_edge(g, "feeds")] == []
    assert (a1.placements, a2.placements) == ([], [])
    assert (a1.feeds_nothing, a2.feeds_nothing, p.feeds_nothing) == (True, True, True)
    svc.refresh_header_links.assert_awaited_once()


@pytest.mark.asyncio
async def test_feeds_nothing_puzzle_off_clears_flags_places_nothing(patched):
    svc, _ = _service()
    a1 = _ans(1, "A", feeds_nothing=True)
    p = _feeding(G1, answers=[a1], solved=True)
    p.feeds_nothing = True
    await svc.set_feeds_nothing(p, None, False)
    assert (a1.feeds_nothing, p.feeds_nothing) == (False, False)
    assert a1.placements == []


@pytest.mark.asyncio
async def test_feeds_nothing_answer_on_and_off(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1]), _ans(2, "B", [G1])
    p = _feeding(G1, answers=[a1, a2], solved=True)
    await svc.set_feeds_nothing(p, 1, True)
    assert (a1.feeds_nothing, a1.placements) == (True, [])
    assert (a2.feeds_nothing, a2.placements) == (False, [G1])
    assert p.has_edge(G1, "feeds") and p.feeds_nothing is False
    await svc.set_feeds_nothing(p, 1, False)
    assert (a1.feeds_nothing, a1.placements) == (False, [])


@pytest.mark.asyncio
async def test_feeds_nothing_unknown_answer_raises(patched):
    svc, _ = _service()
    p = _feeding(G1, answers=[_ans(1, "A", [G1])], solved=True)
    with pytest.raises(LookupError):
        await svc.set_feeds_nothing(p, 99, True)


# (test_feeds_nothing_puzzle_on_target_refused removed 2026-12-10: a meta may feed
# nothing now; see the "feeds nothing on a metapuzzle" tests below.)


# ------------------------------------------------------------------ wording

def test_build_feeder_announcement_placed():
    p = make_puzzle(channel_id=111)
    assert build_feeder_announcement(p, "placed", "A/B", "A/B", answer="B") == (
        "📌 <#111>'s answer `B` now feeds this meta.")


# ------------------------------------------------- feeds nothing: channel to general

def _guild_with_channel(p):
    guild, channel = MagicMock(), MagicMock()
    guild.get_channel.side_effect = lambda cid: channel if cid == p.channel_id else None
    return guild, channel


@pytest.mark.asyncio
async def test_feeds_nothing_puzzle_on_moves_channel_to_hunt_general(patched):
    svc, _ = _service()
    p = _feeding(G1, answers=[_ans(1, "A", [G1])], solved=True)
    p.channel_id = 555
    svc.refresh_header_links = AsyncMock()
    guild, channel = _guild_with_channel(p)
    hunt = make_hunt()
    patched["HuntJsonDb"].get_by_attr.return_value = hunt
    with patch("bot.core.puzzle_service.category_layout.move_channel_to_owner",
               new=AsyncMock(return_value=True)) as mv:
        await svc.set_feeds_nothing(p, None, True, guild=guild)
    mv.assert_awaited_once()
    args = mv.await_args.args
    assert args[0] is guild and args[1] is hunt and args[3] is channel and args[4] is True
    from bot.core.puzzle_service import HuntCategoryDb
    assert args[2] is HuntCategoryDb


@pytest.mark.asyncio
async def test_feeds_nothing_move_failure_does_not_fail_the_write(patched):
    svc, _ = _service()
    p = _feeding(G1, answers=[_ans(1, "A", [G1])], solved=True)
    p.channel_id = 555
    svc.refresh_header_links = AsyncMock()
    guild, _ch = _guild_with_channel(p)
    with patch("bot.core.puzzle_service.category_layout.move_channel_to_owner",
               new=AsyncMock(side_effect=RuntimeError("boom"))):
        await svc.set_feeds_nothing(p, None, True, guild=guild)
    assert p.feeds_nothing is True


@pytest.mark.asyncio
@pytest.mark.parametrize("answer_id,on", [(1, True), (1, False), (None, False)])
async def test_feeds_nothing_other_forms_do_not_move_channel(patched, answer_id, on):
    svc, _ = _service()
    p = _feeding(G1, answers=[_ans(1, "A", [G1])], solved=True)
    p.channel_id = 555
    guild, _ch = _guild_with_channel(p)
    with patch("bot.core.puzzle_service.category_layout.move_channel_to_owner",
               new=AsyncMock(return_value=True)) as mv:
        await svc.set_feeds_nothing(p, answer_id, on, guild=guild)
    mv.assert_not_awaited()


# ------------------------------------------- complete puzzle: unused feeds tags go (2026-11-29)
# User decision: a COMPLETE puzzle (solved) whose answers are all resolved
# (placed or feeds-nothing) keeps no feeds tag to a meta holding none of its
# answers. Checked after placing an answer, after feeds-nothing on an answer,
# and when the puzzle becomes complete. An unfinished puzzle, or one with an
# unplaced answer, keeps every tag (its answer may still go there).

def _spy_refresh(svc):
    refreshed = []

    async def _refresh(hunt, groups):
        refreshed.extend(g.id for g in groups if g is not None)
        return []

    svc.refresh_targets = _refresh
    return refreshed


@pytest.mark.asyncio
async def test_place_answer_only_on_a_complete_puzzle_untags_the_emptied_group(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1, G3]), _ans(2, "B", [G1])
    p = _feeding(G1, G2, G3, answers=[a1, a2], solved=True)
    refreshed = _spy_refresh(svc)
    await svc.place_answer(p, GROUPS[G2], 1, only=True)
    assert a1.placements == [G2] and a2.placements == [G1]
    assert not p.has_edge(G3, "feeds")                  # emptied: untagged
    assert p.has_edge(G1, "feeds") and p.has_edge(G2, "feeds")
    assert G3 in refreshed and G1 in refreshed and G2 in refreshed


@pytest.mark.asyncio
async def test_place_answer_add_keeps_groups_still_holding_an_answer(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1]), _ans(2, "B", [G2])
    p = _feeding(G1, G2, answers=[a1, a2], solved=True)
    _spy_refresh(svc)
    await svc.place_answer(p, GROUPS[G2], 1, only=False)
    assert p.has_edge(G1, "feeds") and p.has_edge(G2, "feeds")


@pytest.mark.asyncio
async def test_unplace_of_a_metas_last_answer_drops_the_tag_at_once(patched):
    # Was "keeps the tag until the answer lands elsewhere" (2026-11-29): Remove now
    # leaves no trace (user, 2026-12-07), so G1 goes on the remove itself.
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1]), _ans(2, "B", [G2])
    p = _feeding(G1, G2, answers=[a1, a2], solved=True)
    _spy_refresh(svc)
    await svc.unplace_answer(p, GROUPS[G1], 1)
    assert not p.has_edge(G1, "feeds") and p.has_edge(G2, "feeds")


@pytest.mark.asyncio
async def test_an_unfinished_puzzle_leaves_the_meta_its_answer_moved_off(patched):
    # Was "keeps its emptied tags" (2026-11-29). A move leaves no trace (user,
    # 2026-12-06): G1 loses the puzzle. G3, which never held one of its answers,
    # keeps it -- a tag made for answers still to come (its pending roll-up row).
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1]), _ans(2, "B", [G2])
    p = _feeding(G1, G2, G3, answers=[a1, a2], solved=False)
    _spy_refresh(svc)
    await svc.place_answer(p, GROUPS[G2], 1, only=True)
    assert not p.has_edge(G1, "feeds")
    assert p.has_edge(G2, "feeds") and p.has_edge(G3, "feeds")


@pytest.mark.asyncio
async def test_removing_an_unfinished_puzzles_last_answer_drops_the_tag(patched):
    # Remove leaves no trace, like a move (user, 2026-12-07): no pending row is left.
    svc, _ = _service()
    a1 = _ans(1, "A", [G1])
    p = _feeding(G1, answers=[a1], solved=False)
    _spy_refresh(svc)
    await svc.unplace_answer(p, GROUPS[G1], 1)
    assert a1.placements == [] and not p.has_edge(G1, "feeds")


@pytest.mark.asyncio
async def test_back_to_unassigned_keeps_every_tag(patched):
    # untag_unused=False: the answer may still go to any of them.
    svc, _ = _service()
    a1 = _ans(1, "A", [G1])
    p = _feeding(G1, answers=[a1], solved=False)
    _spy_refresh(svc)
    await svc.unplace_answer(p, GROUPS[G1], 1, untag_unused=False)
    assert a1.placements == [] and p.has_edge(G1, "feeds")


@pytest.mark.asyncio
async def test_answer_feeds_nothing_on_a_complete_puzzle_untags_emptied_groups(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1]), _ans(2, "B", [G2])
    p = _feeding(G1, G2, answers=[a1, a2], solved=True)
    _spy_refresh(svc)
    await svc.set_feeds_nothing(p, 1, True)
    assert a1.feeds_nothing and a1.placements == []
    assert not p.has_edge(G1, "feeds") and p.has_edge(G2, "feeds")


@pytest.mark.asyncio
async def test_untag_unused_feeds_ignores_informs_and_targetless_groups(patched):
    svc, _ = _service()
    a1 = _ans(1, "A", [G1])
    p = _feeding(G1, answers=[a1], solved=True)
    p.add_edge(G2, "informs")
    p.add_edge(BARE, "feeds")
    _spy_refresh(svc)
    await svc._untag_unused_feeds(p)
    assert p.has_edge(G1, "feeds") and p.has_edge(G2, "informs") and p.has_edge(BARE, "feeds")


@pytest.mark.asyncio
async def test_becoming_complete_with_all_answers_placed_untags_the_unused_meta(patched):
    """The user's example: Last One For Now has four answers placed on two metas
    and also feeds a third; lowering its expected count to 4 completes it, so
    the third meta's tag goes."""
    svc, _ = _service()
    answers = [_ans(1, "ONE", [G1]), _ans(2, "TWO", [G2]),
               _ans(3, "THREE", [G2]), _ans(4, "FOUR", [G2])]
    p = _feeding(G1, G2, G3, answers=answers, solved=False)
    p.expected_answers = 5
    _spy_refresh(svc)
    svc._enter_solved = AsyncMock(return_value=([], []))
    svc._announce_to_fed = AsyncMock()
    await svc.set_expected_answers(None, make_hunt(), p, 4, confirmed=True)
    assert p.solved
    assert not p.has_edge(G3, "feeds")
    assert p.has_edge(G1, "feeds") and p.has_edge(G2, "feeds")


@pytest.mark.asyncio
async def test_becoming_complete_with_an_unplaced_answer_keeps_every_tag(patched):
    svc, _ = _service()
    answers = [_ans(1, "ONE", [G1]), _ans(2, "TWO")]       # TWO not placed yet
    p = _feeding(G1, G2, G3, answers=answers, solved=False)
    p.expected_answers = 3
    _spy_refresh(svc)
    svc._enter_solved = AsyncMock(return_value=([], []))
    svc._announce_to_fed = AsyncMock()
    await svc.set_expected_answers(None, make_hunt(), p, 2, confirmed=True)
    assert p.solved
    assert all(p.has_edge(g, "feeds") for g in (G1, G2, G3))


# --------------------------- dropped tag moves the channel out (2026-11-29)
# User: when a dropped tag leaves the puzzle's channel in that group's category,
# move it to the first group it is still tagged to (else the hunt's general
# area) -- unless a group it is still in is homed in that same category.

CAT = {G1: 9001, G2: 9002, G3: 9003}


def _guild_with_channel(category_id):
    channel = MagicMock()
    channel.id = 555
    channel.category_id = category_id
    guild = MagicMock()
    guild.get_channel.side_effect = lambda cid: channel if cid == 555 else None
    return guild, channel


def _patch_homes(svc, homes):
    """homes: group id -> home category id."""
    svc._owned_category_ids = lambda group: {CAT[group.id]}

    def _home(guild, group):
        cid = homes.get(group.id)
        if cid is None:
            return None
        cat = MagicMock()
        cat.id = cid
        return cat

    return patch("bot.core.puzzle_service.category_layout._home_category", side_effect=_home)


@pytest.mark.asyncio
async def test_dropped_tag_moves_the_channel_to_a_group_it_is_still_in(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1, G3]), _ans(2, "B", [G1])
    p = _feeding(G1, G2, G3, answers=[a1, a2], solved=True)
    p.channel_id = 555
    _spy_refresh(svc)
    guild, channel = _guild_with_channel(CAT[G3])
    svc._relocate_kept_puzzle = AsyncMock(return_value=True)
    with _patch_homes(svc, {G1: CAT[G1], G2: CAT[G2], G3: CAT[G3]}):
        await svc.place_answer(p, GROUPS[G2], 1, only=True, guild=guild)
    assert not p.has_edge(G3, "feeds")
    svc._relocate_kept_puzzle.assert_awaited_once()
    args = svc._relocate_kept_puzzle.await_args.args
    assert args[2] is GROUPS[G3] and args[3] is p and args[4] is channel


@pytest.mark.asyncio
async def test_dropped_tag_leaves_a_channel_outside_that_groups_category(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1, G3]), _ans(2, "B", [G1])
    p = _feeding(G1, G2, G3, answers=[a1, a2], solved=True)
    p.channel_id = 555
    _spy_refresh(svc)
    guild, _channel = _guild_with_channel(CAT[G1])          # lives with G1
    svc._relocate_kept_puzzle = AsyncMock(return_value=True)
    with _patch_homes(svc, {G1: CAT[G1], G2: CAT[G2], G3: CAT[G3]}):
        await svc.place_answer(p, GROUPS[G2], 1, only=True, guild=guild)
    assert not p.has_edge(G3, "feeds")
    svc._relocate_kept_puzzle.assert_not_awaited()


# --- a removal a person asked for (!remove_from, the dashboard's remove): rehome ----

@pytest.mark.asyncio
async def test_removing_the_last_tag_by_hand_sends_the_channel_to_hunt_general(patched):
    """User, 2026-12-13: removing a puzzle's last tag sends its channel back to
    the hunt's general area (it used to stay in the meta's category)."""
    from bot.store import HuntCategoryDb
    svc, _ = _service()
    p = _feeding(G1)
    p.channel_id = 555
    _spy_refresh(svc)
    guild, channel = _guild_with_channel(CAT[G1])
    with _patch_homes(svc, {G1: CAT[G1]}), \
            patch("bot.core.puzzle_service.category_layout.move_channel_to_owner",
                  new=AsyncMock(return_value=True)) as move:
        await svc.untag_from(p, GROUPS[G1], guild=guild, rehome=True)
    assert p.tags == []
    move.assert_awaited_once()
    args = move.await_args.args
    assert args[1] is patched["HuntJsonDb"].get_by_attr.return_value   # the hunt, not a group
    assert args[2] is HuntCategoryDb and args[3] is channel


@pytest.mark.asyncio
async def test_removing_one_of_two_tags_by_hand_moves_the_channel_to_the_other_group(patched):
    svc, _ = _service()
    p = _feeding(G1, G2)
    p.channel_id = 555
    _spy_refresh(svc)
    guild, channel = _guild_with_channel(CAT[G1])
    svc._relocate_kept_puzzle = AsyncMock(return_value=True)
    with _patch_homes(svc, {G1: CAT[G1], G2: CAT[G2]}):
        await svc.untag_from(p, GROUPS[G1], guild=guild, rehome=True)
    assert p.tags == [G2]
    svc._relocate_kept_puzzle.assert_awaited_once()
    args = svc._relocate_kept_puzzle.await_args.args
    assert args[2] is GROUPS[G1] and args[3] is p and args[4] is channel


@pytest.mark.asyncio
async def test_removing_a_tag_by_hand_leaves_a_channel_that_lives_elsewhere(patched):
    svc, _ = _service()
    p = _feeding(G1, G2)
    p.channel_id = 555
    _spy_refresh(svc)
    guild, _channel = _guild_with_channel(CAT[G2])          # lives with G2
    svc._relocate_kept_puzzle = AsyncMock(return_value=True)
    with _patch_homes(svc, {G1: CAT[G1], G2: CAT[G2]}):
        await svc.untag_from(p, GROUPS[G1], guild=guild, rehome=True)
    svc._relocate_kept_puzzle.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [{}, {"rehome": False}])
async def test_untag_without_rehome_never_moves_the_channel(patched, kwargs):
    """The default: a move to another group untags through here and then moves
    the channel itself; a second move would cost a Discord channel edit."""
    svc, _ = _service()
    p = _feeding(G1)
    p.channel_id = 555
    _spy_refresh(svc)
    guild, _channel = _guild_with_channel(CAT[G1])
    svc._move_out_of_dropped_groups = AsyncMock()
    with _patch_homes(svc, {G1: CAT[G1]}):
        await svc.untag_from(p, GROUPS[G1], guild=guild, **kwargs)
    assert p.tags == []
    svc._move_out_of_dropped_groups.assert_not_awaited()


@pytest.mark.asyncio
async def test_rehome_runs_after_the_tag_is_gone_and_before_a_sheet_error_is_raised(patched):
    from bot.core.errors import SheetRefreshError
    svc, _ = _service()
    p = _feeding(G1, G2)
    _spy_refresh(svc)
    svc.refresh_targets = AsyncMock(return_value=[G1])       # the group's sheet is stale
    seen = []

    async def moved(guild, hunt, puzzle, dropped):
        seen.append((list(puzzle.tags), [g.id for g in dropped]))
    svc._move_out_of_dropped_groups = AsyncMock(side_effect=moved)
    with pytest.raises(SheetRefreshError):
        await svc.untag_from(p, GROUPS[G1], guild=MagicMock(), rehome=True)
    assert seen == [([G2], [G1])]


@pytest.mark.asyncio
async def test_leave_dropped_groups_moves_once_for_every_group_left(patched):
    svc, _ = _service()
    p = _feeding()
    svc._move_out_of_dropped_groups = AsyncMock()
    guild = MagicMock()
    await svc.leave_dropped_groups(guild, p, [GROUPS[G1], GROUPS[G2]])
    svc._move_out_of_dropped_groups.assert_awaited_once_with(
        guild, patched["HuntJsonDb"].get_by_attr.return_value, p, [GROUPS[G1], GROUPS[G2]])
    svc._move_out_of_dropped_groups.reset_mock()
    await svc.leave_dropped_groups(None, p, [GROUPS[G1]])     # no guild: nothing to move
    await svc.leave_dropped_groups(guild, p, [])
    svc._move_out_of_dropped_groups.assert_not_awaited()


@pytest.mark.asyncio
async def test_dropped_tag_keeps_the_channel_when_another_meta_shares_the_category(patched):
    """Two metas in one category: the puzzle still feeds G1, whose home is the
    same category as the dropped G3, so the channel stays put."""
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1, G3]), _ans(2, "B", [G1])
    p = _feeding(G1, G2, G3, answers=[a1, a2], solved=True)
    p.channel_id = 555
    _spy_refresh(svc)
    guild, _channel = _guild_with_channel(CAT[G3])
    svc._relocate_kept_puzzle = AsyncMock(return_value=True)
    with _patch_homes(svc, {G1: CAT[G3], G2: CAT[G2], G3: CAT[G3]}):
        await svc.place_answer(p, GROUPS[G2], 1, only=True, guild=guild)
    assert not p.has_edge(G3, "feeds")
    svc._relocate_kept_puzzle.assert_not_awaited()


@pytest.mark.asyncio
async def test_dropped_tag_without_a_guild_moves_nothing(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1, G3]), _ans(2, "B", [G1])
    p = _feeding(G1, G2, G3, answers=[a1, a2], solved=True)
    p.channel_id = 555
    _spy_refresh(svc)
    svc._relocate_kept_puzzle = AsyncMock(return_value=True)
    await svc.place_answer(p, GROUPS[G2], 1, only=True)
    svc._relocate_kept_puzzle.assert_not_awaited()


@pytest.mark.asyncio
async def test_answer_feeds_nothing_dropping_a_tag_moves_the_channel_too(patched):
    svc, _ = _service()
    a1, a2 = _ans(1, "A", [G1]), _ans(2, "B", [G2])
    p = _feeding(G1, G2, answers=[a1, a2], solved=True)
    p.channel_id = 555
    _spy_refresh(svc)
    guild, channel = _guild_with_channel(CAT[G1])
    svc._relocate_kept_puzzle = AsyncMock(return_value=True)
    with _patch_homes(svc, {G1: CAT[G1], G2: CAT[G2]}):
        await svc.set_feeds_nothing(p, 1, True, guild=guild)
    assert not p.has_edge(G1, "feeds")
    assert svc._relocate_kept_puzzle.await_args.args[2] is GROUPS[G1]


# ---------------- A2 (review 2026-11-29): solve() and unplace_answer keep the rule too

@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["", "✅"])
async def test_completing_by_solve_untags_the_unused_meta(patched, text):
    """A partial placed by hand on G1, also feeding G2: a blank !solve or
    !mark_as_complete completes it, so G2's tag goes (as !answers 1 does)."""
    svc, _ = _service()
    p = _feeding(G1, G2, answers=[_ans(1, "A", [G1])], solved=False)
    _spy_refresh(svc)
    svc._enter_solved = AsyncMock(return_value=([], []))
    svc._announce_to_fed = AsyncMock()
    assert await svc.solve(None, make_hunt(), p, text)
    assert p.solved
    assert p.has_edge(G1, "feeds") and not p.has_edge(G2, "feeds")


@pytest.mark.asyncio
async def test_solve_with_an_unplaced_answer_keeps_every_tag(patched):
    svc, _ = _service()
    p = _feeding(G1, G2, answers=[_ans(1, "A", [G1])], solved=False)
    _spy_refresh(svc)
    svc._enter_solved = AsyncMock(return_value=([], []))
    svc._announce_to_fed = AsyncMock()
    await svc.solve(None, make_hunt(), p, "b")          # B lands unplaced: two targets
    assert p.has_edge(G1, "feeds") and p.has_edge(G2, "feeds")


@pytest.mark.asyncio
async def test_unplace_from_one_of_two_metas_untags_it_on_a_complete_puzzle(patched):
    """X on G1 and G2 of a complete puzzle: !remove_from G2 X drops the G2 tag."""
    svc, _ = _service()
    x = _ans(1, "X", [G1, G2])
    p = _feeding(G1, G2, answers=[x], solved=True)
    refreshed = _spy_refresh(svc)
    await svc.unplace_answer(p, GROUPS[G2], 1)
    assert x.placements == [G1]
    assert p.has_edge(G1, "feeds") and not p.has_edge(G2, "feeds")
    assert G2 in refreshed


@pytest.mark.asyncio
async def test_removing_an_answer_from_a_still_solved_puzzle_untags_the_emptied_meta(patched):
    """No-transition answer write: a solved puzzle (count 1) with A on G1 and B
    on G2 loses B and stays solved; G2 now holds none of its answers, so it goes."""
    svc, _ = _service()
    a, b = _ans(1, "A", [G1]), _ans(2, "B", [G2])
    p = _feeding(G1, G2, answers=[a, b], solved=True)
    p.expected_answers = 1
    _spy_refresh(svc)
    svc._announce_to_fed = AsyncMock()
    await svc.remove_answer(None, make_hunt(), p, 2)
    assert p.solved and [r.answer for r in p.answers or []] == ["A"]
    assert p.has_edge(G1, "feeds") and not p.has_edge(G2, "feeds")


@pytest.mark.asyncio
async def test_unplace_answer_untag_unused_false_keeps_every_tag(patched):
    """"Back to unassigned" takes X off G1 then G2: the first step must not drop
    G1 while X still sits on G2 (it ends unassigned, so every tag stays)."""
    svc, _ = _service()
    x = _ans(1, "X", [G1, G2])
    p = _feeding(G1, G2, answers=[x], solved=True)
    _spy_refresh(svc)
    await svc.unplace_answer(p, GROUPS[G1], 1, untag_unused=False)
    await svc.unplace_answer(p, GROUPS[G2], 1, untag_unused=False)
    assert x.placements == []
    assert p.has_edge(G1, "feeds") and p.has_edge(G2, "feeds")


def _self_feeding_meta(answers):
    """Meta One (the target of G1) with its self-feed on G1, also feeding G2."""
    m = make_puzzle(id=T1.id, name="Meta One", solved=True, status="solved", is_target=True)
    m.add_edge(G1, "feeds")
    m.add_edge(G2, "feeds")
    m.answers = answers
    m.solution = "/".join(a.answer for a in answers)
    m.expected_answers, m.expected_answers_confirmed = len(answers), True
    return m


def _plain_meta_of_g1(m):
    """Still G1's meta, no longer feeding it: the 'target' edge alone (user, 2026-12-10)."""
    return m.edges_for(G1) == {"target"}


# Ruling 1d (user, 2026-12-11): the auto-untag rule is the same for every puzzle,
# a target puzzle included (it used to be skipped).

@pytest.mark.asyncio
async def test_untag_unused_feeds_takes_a_complete_target_puzzle_off_an_unused_group(patched):
    svc, _ = _service()
    m = _self_feeding_meta([_ans(1, "WHALE", [G2])])
    m.remove_edge(G1, "feeds")
    m.add_edge(G1, "target")
    m.add_edge(G3, "feeds")
    _spy_refresh(svc)
    untagged, failed = await svc._untag_unused_feeds(m)
    assert (untagged, failed) == ([G3], [])
    assert m.has_edge(G2, "feeds") and not m.has_edge(G3, "feeds")
    assert _plain_meta_of_g1(m)          # the target tag on its own group is untouched


@pytest.mark.asyncio
async def test_untag_unused_feeds_ends_an_unused_self_feed_but_keeps_the_target_tag(patched):
    svc, _ = _service()
    m = _self_feeding_meta([_ans(1, "WHALE", [G2])])
    _spy_refresh(svc)
    untagged, failed = await svc._untag_unused_feeds(m)
    # Not "untagged": it is still G1's target puzzle, only no longer feeding it.
    assert (untagged, failed) == ([], [])
    assert _plain_meta_of_g1(m) and m.has_edge(G2, "feeds")


@pytest.mark.asyncio
async def test_untag_unused_feeds_leaves_a_target_puzzle_with_an_unplaced_answer(patched):
    svc, _ = _service()
    m = _self_feeding_meta([_ans(1, "WHALE", [G2]), _ans(2, "KRILL")])
    m.add_edge(G3, "feeds")
    _spy_refresh(svc)
    assert await svc._untag_unused_feeds(m) == ([], [])
    assert m.has_edge(G1, "feeds") and m.has_edge(G3, "feeds")


@pytest.mark.asyncio
async def test_moving_a_self_feeding_metas_last_answer_off_ends_its_self_feed(patched):
    # User, 2026-12-10 (superseding review 2026-12-08's "keeps its self-feed"): a meta
    # feeds itself only while an answer of its is on its own group. It never leaves
    # the group it is the meta of: the self-feed becomes the plain target edge.
    svc, _ = _service()
    a = _ans(1, "WHALE", [G1])
    m = _self_feeding_meta([a])
    await svc.place_answer(m, GROUPS[G2], 1, only=True)
    assert a.placements == [G2]
    assert _plain_meta_of_g1(m) and m.has_edge(G2, "feeds")
    patched["PuzzleJsonDb"].tag_puzzle_with_edge.assert_any_call(m.id, G1, "target")


@pytest.mark.asyncio
async def test_removing_a_self_feeding_metas_last_answer_from_its_group_ends_its_self_feed(patched):
    svc, _ = _service()
    a = _ans(1, "WHALE", [G1, G2])
    m = _self_feeding_meta([a])
    await svc.unplace_answer(m, GROUPS[G1], 1)
    assert a.placements == [G2]
    assert _plain_meta_of_g1(m) and m.has_edge(G2, "feeds")


@pytest.mark.asyncio
async def test_a_self_feeding_meta_with_another_answer_still_there_keeps_feeding_itself(patched):
    svc, _ = _service()
    a, b = _ans(1, "WHALE", [G1]), _ans(2, "SHARK", [G1])
    m = _self_feeding_meta([a, b])
    await svc.unplace_answer(m, GROUPS[G1], 1)
    assert a.placements == [] and b.placements == [G1]
    assert m.has_edge(G1, "feeds") and not m.has_edge(G1, "target")


# ---- feeds nothing on a metapuzzle (user, 2026-12-10: any puzzle may feed nothing) ----

@pytest.mark.asyncio
async def test_a_metas_answer_feeds_nothing_ends_its_self_feed_and_leaves_no_trace(patched):
    svc, _ = _service()
    a = _ans(1, "WHALE", [G1, G2])
    m = _self_feeding_meta([a])
    await svc.set_feeds_nothing(m, 1, True)
    assert a.feeds_nothing is True and a.placements == []
    assert _plain_meta_of_g1(m)
    assert not m.has_edge(G2, "feeds")      # emptied, as a move leaves it


@pytest.mark.asyncio
async def test_one_of_a_metas_answers_feeds_nothing_leaves_the_other_alone(patched):
    svc, _ = _service()
    a, b = _ans(1, "WHALE", [G2]), _ans(2, "SHARK", [G2])
    m = _self_feeding_meta([a, b])
    a.placements, b.placements = [G2], [G2]
    await svc.set_feeds_nothing(m, 1, True)
    assert (a.feeds_nothing, a.placements) == (True, [])
    assert (b.feeds_nothing, b.placements) == (False, [G2])
    assert m.has_edge(G2, "feeds")


@pytest.mark.asyncio
async def test_a_whole_meta_feeds_nothing_stays_its_groups_meta_and_its_channel_stays(patched):
    svc, _ = _service()
    a = _ans(1, "WHALE", [G1, G2])
    m = _self_feeding_meta([a])
    svc._move_to_hunt_general = AsyncMock()
    svc._move_out_of_dropped_groups = AsyncMock()
    await svc.set_feeds_nothing(m, None, True, guild=MagicMock())
    assert m.feeds_nothing is True and a.feeds_nothing is True and a.placements == []
    assert _plain_meta_of_g1(m) and not m.has_edge(G2, "feeds")
    svc._move_to_hunt_general.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_meta_feeds_something_again_clears_the_flag_and_places_nothing(patched):
    svc, _ = _service()
    a = _ans(1, "WHALE", [], feeds_nothing=True)
    m = _self_feeding_meta([a])
    m.feeds_nothing = True
    await svc.set_feeds_nothing(m, None, False)
    assert (m.feeds_nothing, a.feeds_nothing, a.placements) == (False, False, [])


# ------------------------------------- first meta: the channel moves in (2026-12-15)
# User decision: when a puzzle feeding no meta yet gets its first one, by any
# path (matching panel, Add to group, placing an answer, !feeds), its channel
# moves into that meta's category, as an Arrange drag from Unassigned does. A
# second or later meta never moves it.

def _guild_holding(p):
    guild, channel = MagicMock(), MagicMock()
    guild.get_channel.side_effect = lambda cid: channel if cid == p.channel_id else None
    return guild, channel


def _move_patch():
    return patch("bot.core.puzzle_service.category_layout.move_channel_to_owner",
                 new=AsyncMock(return_value=True))


@pytest.mark.asyncio
async def test_first_meta_moves_the_channel_into_its_category(patched):
    from bot.core.puzzle_service import TagGroupCategoryDb
    svc, _ = _service()
    p = _feeding()
    p.channel_id = 555
    guild, channel = _guild_holding(p)
    with _move_patch() as mv:
        await svc.tag_with_edge(p, GROUPS[G1], "feeds", guild=guild, move_channel=True)
    mv.assert_awaited_once_with(guild, GROUPS[G1], TagGroupCategoryDb, channel, p.solved)


@pytest.mark.asyncio
async def test_a_second_meta_leaves_the_channel_where_it_is(patched):
    svc, _ = _service()
    p = _feeding(G2)
    p.channel_id = 555
    guild, _ch = _guild_holding(p)
    with _move_patch() as mv:
        await svc.tag_with_edge(p, GROUPS[G1], "feeds", guild=guild, move_channel=True)
    mv.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_group_without_a_meta_does_not_move_the_channel(patched):
    svc, _ = _service()
    p = _feeding()
    p.channel_id = 555
    guild, _ch = _guild_holding(p)
    with _move_patch() as mv:
        await svc.tag_with_edge(p, GROUPS[BARE], "feeds", guild=guild, move_channel=True)
    mv.assert_not_awaited()


@pytest.mark.asyncio
async def test_tagging_moves_nothing_unless_asked(patched):
    # tag_edge_only moves the channel itself, then tags with a glyph-only guild.
    svc, _ = _service()
    p = _feeding()
    p.channel_id = 555
    guild, _ch = _guild_holding(p)
    with _move_patch() as mv:
        await svc.tag_with_edge(p, GROUPS[G1], "feeds", guild=guild)
    mv.assert_not_awaited()


@pytest.mark.asyncio
async def test_placing_a_first_answer_moves_the_channel(patched):
    from bot.core.puzzle_service import TagGroupCategoryDb
    svc, _ = _service()
    p = _feeding(answers=[_ans(1, "A")], solved=True)
    p.channel_id = 555
    guild, channel = _guild_holding(p)
    with _move_patch() as mv:
        await svc.place_answer(p, GROUPS[G1], 1, only=False, guild=guild)
    mv.assert_awaited_once_with(guild, GROUPS[G1], TagGroupCategoryDb, channel, True)


@pytest.mark.asyncio
async def test_placing_an_answer_on_a_second_meta_leaves_the_channel(patched):
    svc, _ = _service()
    p = _feeding(G2, answers=[_ans(1, "A", [G2]), _ans(2, "B")], solved=True)
    p.channel_id = 555
    guild, _ch = _guild_holding(p)
    with _move_patch() as mv:
        await svc.place_answer(p, GROUPS[G1], 2, only=False, guild=guild)
    mv.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failed_first_meta_move_does_not_fail_the_tag(patched):
    svc, _ = _service()
    p = _feeding()
    p.channel_id = 555
    guild, _ch = _guild_holding(p)
    with patch("bot.core.puzzle_service.category_layout.move_channel_to_owner",
               new=AsyncMock(side_effect=RuntimeError("boom"))):
        await svc.tag_with_edge(p, GROUPS[G1], "feeds", guild=guild, move_channel=True)
    assert p.has_edge(G1, "feeds")


@pytest.mark.asyncio
@pytest.mark.parametrize("by_answer", [False, True])
@pytest.mark.parametrize("own_category", [True, False])
async def test_a_meta_that_feeds_another_keeps_its_channel_in_its_own_category(
        patched, own_category, by_answer):
    """User, 2027-01-01: `!feeds Grove` on Plum took its channel away from the
    puzzles that feed it. A meta with no category of its own has nothing to stay
    in, and still moves."""
    svc, _ = _service()
    m = make_puzzle(id=201, name="Meta One", channel_id=555, is_target=True, solved=by_answer)
    m.answers = [_ans(1, "A")] if by_answer else []
    m.add_edge(G1, "target")
    guild, _ch = _guild_holding(m)
    patched["TagGroupJsonDb"].get_by_attr.side_effect = (
        lambda id=None, target_puzzle_id=None: GROUPS[G1] if target_puzzle_id == m.id else GROUPS.get(id))
    with _move_patch() as mv, patch(
            "bot.core.puzzle_service.category_layout.primary_category",
            side_effect=lambda _guild, g: "CATEGORY" if own_category and g is GROUPS[G1] else None):
        if by_answer:
            await svc.place_answer(m, GROUPS[G2], 1, only=False, guild=guild)
        else:
            await svc.tag_with_edge(m, GROUPS[G2], "feeds", guild=guild, move_channel=True)
    assert m.has_edge(G2, "feeds")
    assert mv.await_count == (0 if own_category else 1)
