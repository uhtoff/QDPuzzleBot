"""Feeder-solve announcements: an answer change on a puzzle is announced in the
channel of every puzzle it FEEDS (a mini's minimeta included; informs-only links
stay quiet -- feeds_targets already excludes them, see test_header_links).

The service decides WHETHER and WHAT kind of change to announce (solved / added /
changed / partial / removed / reopened / unsolved / cleared: every answer change,
solved or not); DiscordNotifier decides how it reads and
where it lands.
"""
import datetime
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.notifier import (
    CompositeNotifier,
    DiscordNotifier,
    NullNotifier,
    build_feeder_announcement,
)
from bot.store.answer_data import AnswerData
from bot.store.tag_group_data import TagGroupData
from tests.conftest import make_hunt, make_puzzle


# ------------------------------------------------------------------ service

def _service():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None          # no GoogleSheets cog
    notifier = NullNotifier()
    notifier.feeder_answer_changed = AsyncMock()
    return PuzzleService(bot, notifier=notifier), notifier.feeder_answer_changed


@contextmanager
def _db(targets, feeding=None):
    """`feeding`: give that puzzle a real feeds edge from each of its tags to the
    matching target, so a new answer auto-places (stage 3): solved/added/partial
    announce only to the metas the new answer is placed on."""
    groups = {}
    if feeding is not None:
        for gid, target in zip(feeding.tags, targets):
            feeding.add_edge(gid, "feeds")
            groups[gid] = TagGroupData(id=gid, target_puzzle_id=target.id)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as tdb, \
         patch("bot.core.puzzle_service.feeds_targets", return_value=targets):
        tdb.get_by_attr.side_effect = lambda id=None, **_: groups.get(id)
        tdb.get_target_puzzle_ids.side_effect = lambda ids: {
            g: groups[g].target_puzzle_id or 0 for g in ids if g in groups}
        pdb.get_by_attr.return_value = None
        pdb.get_all_from_hunt.return_value = []
        pdb.get_children.return_value = []
        yield


META_A = make_puzzle(id=50, name="Meta A", channel_id=500, is_target=True)
META_B = make_puzzle(id=60, name="Meta B", channel_id=600, is_target=True)


@pytest.mark.asyncio
async def test_first_solve_announces_solved_to_the_fed_target():
    svc, announce = _service()
    p = make_puzzle(id=1, tags=[1])
    with _db([META_A], p):
        assert await svc.solve(None, make_hunt(), p, "apple") is True
    announce.assert_awaited_once_with(None, p, [META_A], "solved", "", "APPLE")


@pytest.mark.asyncio
async def test_first_solve_with_two_fed_targets_lands_on_both_and_announces_to_both():
    # Was "lands unplaced and announces nowhere"; user, 2026-12-12: a single
    # answer goes to every group its puzzle feeds, so both metas hear of it.
    svc, announce = _service()
    p = make_puzzle(id=1, tags=[1, 2])
    with _db([META_A, META_B], p):
        assert await svc.solve(None, make_hunt(), p, "apple") is True
    announce.assert_awaited_once_with(None, p, [META_A, META_B], "solved", "", "APPLE")


@pytest.mark.asyncio
async def test_solve_after_partial_announces_the_full_answer_as_solved():
    svc, announce = _service()
    p = make_puzzle(id=1, tags=[1], status="partial", solution="APP")
    with _db([META_A], p):
        await svc.solve(None, make_hunt(), p, "le")
    announce.assert_awaited_once_with(None, p, [META_A], "solved", "APP", "APP/LE")


@pytest.mark.asyncio
async def test_solving_an_already_solved_puzzle_announces_an_added_answer():
    svc, announce = _service()
    p = make_puzzle(id=1, tags=[1], solved=True, status="solved", solution="APPLE")
    with _db([META_A], p):
        await svc.solve(None, make_hunt(), p, "pear")
    announce.assert_awaited_once_with(None, p, [META_A], "added", "APPLE", "APPLE/PEAR", answer="PEAR")


@pytest.mark.asyncio
async def test_a_puzzle_that_feeds_nothing_announces_nothing():
    svc, announce = _service()
    with _db([]):
        await svc.solve(None, make_hunt(), make_puzzle(id=1), "apple")
    announce.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_solution_and_change_solution_announce():
    svc, announce = _service()
    p = make_puzzle(id=1, tags=[1], solved=True, status="solved", solution="APPLE")
    # One entry, one answer: a change replaces a one-answer puzzle's answer,
    # so it runs before the add (a change on two answers is refused).
    with _db([META_A], p):
        await svc.change_solution(None, make_hunt(), p, "plum")
        await svc.add_solution(None, make_hunt(), p, "pear")
    assert [c.args[3:] for c in announce.await_args_list] == [
        ("changed", "APPLE", "PLUM"),
        ("added", "PLUM", "PLUM/PEAR"),
    ]


@pytest.mark.asyncio
async def test_unsolve_of_a_solved_puzzle_announces_the_retracted_answer():
    svc, announce = _service()
    p = make_puzzle(id=1, tags=[1], solved=True, status="solved", solution="APPLE")
    with _db([META_A]):
        await svc.unsolve(None, make_hunt(), p)
    announce.assert_awaited_once_with(None, p, [META_A], "unsolved", "APPLE", "")


def _answered(texts, *, solved, expected, confirmed=True):
    p = make_puzzle(id=1, tags=[1], solved=solved, solution="/".join(texts) or None,
                    status="solved" if solved else ("partially solved" if texts else ""))
    p.answers = [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]
    p.expected_answers = expected
    p.expected_answers_confirmed = confirmed
    if solved:
        p.solve_time = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    return p


# A meta may use only one of a feeder's answers, so every answer change is
# announced, solved or not (user, 2026-11-26).
@pytest.mark.asyncio
async def test_a_partial_answer_is_announced():
    svc, announce = _service()
    p = make_puzzle(id=1, tags=[1])
    with _db([META_A], p):
        await svc.add_partial(None, make_hunt(), p, "app")
    announce.assert_awaited_once_with(None, p, [META_A], "partial", "", "APP", answer="APP")


@pytest.mark.asyncio
async def test_a_second_partial_is_announced_with_the_full_list():
    svc, announce = _service()
    p = _answered(["APP"], solved=False, expected=3)
    with _db([META_A], p):
        await svc.add_partial(None, make_hunt(), p, "le")
    announce.assert_awaited_once_with(None, p, [META_A], "partial", "APP", "APP/LE", answer="LE")


@pytest.mark.asyncio
async def test_remove_on_an_unsolved_puzzle_announces_removed():
    svc, announce = _service()
    p = _answered(["A", "B"], solved=False, expected=3)
    with _db([META_A]):
        await svc.remove_answer(None, make_hunt(), p, 2)
    announce.assert_awaited_once_with(None, p, [META_A], "removed", "A/B", "A", answer="B")


@pytest.mark.asyncio
async def test_remove_that_stays_solved_announces_removed_and_keeps_solve_time():
    svc, announce = _service()
    p = _answered(["A", "B", "C"], solved=True, expected=2)
    stamp = p.solve_time
    with _db([META_A]):
        await svc.remove_answer(None, make_hunt(), p, 2)
    announce.assert_awaited_once_with(None, p, [META_A], "removed", "A/B/C", "A/C", answer="B")
    assert p.solved is True
    assert p.solve_time == stamp


@pytest.mark.asyncio
async def test_remove_that_reopens_announces_removed_reopened_with_the_kept_answers():
    svc, announce = _service()
    p = _answered(["A", "B"], solved=True, expected=2)
    with _db([META_A]):
        await svc.remove_answer(None, make_hunt(), p, 2)
    assert p.solved is False
    announce.assert_awaited_once_with(None, p, [META_A], "removed_reopened", "A/B", "A", answer="B")


@pytest.mark.asyncio
async def test_raising_a_solved_count_announces_reopened_with_the_kept_answers():
    svc, announce = _service()
    p = _answered(["A", "B"], solved=True, expected=2)
    with _db([META_A]):
        await svc.set_expected_answers(None, make_hunt(), p, 3, confirmed=True)
    assert p.solved is False
    announce.assert_awaited_once_with(None, p, [META_A], "reopened", "A/B", "A/B")


@pytest.mark.asyncio
async def test_a_count_change_that_changes_no_answer_stays_quiet():
    svc, announce = _service()
    p = _answered(["A"], solved=False, expected=3)
    with _db([META_A]):
        await svc.set_expected_answers(None, make_hunt(), p, 4, confirmed=True)
    announce.assert_not_awaited()


@pytest.mark.asyncio
async def test_unsolve_of_a_partial_announces_cleared():
    svc, announce = _service()
    p = _answered(["A", "B"], solved=False, expected=3)
    with _db([META_A]):
        await svc.unsolve(None, make_hunt(), p)
    announce.assert_awaited_once_with(None, p, [META_A], "cleared", "A/B", "")


@pytest.mark.asyncio
async def test_unsolve_with_no_answers_stays_quiet():
    svc, announce = _service()
    p = make_puzzle(id=1, tags=[1])
    with _db([META_A]):
        await svc.unsolve(None, make_hunt(), p)
    announce.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failing_announcement_never_fails_the_solve():
    svc, announce = _service()
    announce.side_effect = RuntimeError("discord down")
    p = make_puzzle(id=1, tags=[1])
    with _db([META_A]):
        assert await svc.solve(None, make_hunt(), p, "apple") is True
    assert p.solved is True


# ------------------------------------------------------------------ wording

def test_announcement_wording_per_kind():
    p = make_puzzle(id=1, name="Feeder", channel_id=111)
    assert build_feeder_announcement(p, "solved", "", "APPLE") == \
        "✅ <#111> solved: `APPLE`"
    assert build_feeder_announcement(p, "added", "APPLE", "APPLE/PEAR") == \
        "➕ <#111> has another answer: `PEAR` (now `APPLE/PEAR`)"
    assert build_feeder_announcement(p, "changed", "APPLE", "PLUM") == \
        "✏️ <#111> answer changed: `APPLE` → `PLUM`"
    assert build_feeder_announcement(p, "unsolved", "APPLE", "") == \
        "↩️ <#111> unsolved (was `APPLE`)"


def test_announcement_wording_partial():
    p = make_puzzle(id=1, name="Feeder", channel_id=111)
    p.answers = [AnswerData(id=1, answer="APP", position=1), AnswerData(id=2, answer="LE", position=2)]
    p.expected_answers, p.expected_answers_confirmed = 3, True
    assert build_feeder_announcement(p, "partial", "APP", "APP/LE") == \
        "🧩 <#111> is partially solved: `LE` (2 of 3)"
    q = make_puzzle(id=2, name="Feeder", channel_id=111)     # no progress to show
    assert build_feeder_announcement(q, "partial", "", "APP") == \
        "🧩 <#111> is partially solved: `APP`"


def test_announcement_wording_removed():
    p = make_puzzle(id=1, name="Feeder", channel_id=111)
    assert build_feeder_announcement(p, "removed", "A/B/C", "A/C") == \
        "➖ <#111> answer taken back: `B` (now `A/C`)"
    assert build_feeder_announcement(p, "removed", "A/B", "A") == \
        "➖ <#111> answer taken back: `B` (now `A`)"
    assert build_feeder_announcement(p, "removed", "A", "") == \
        "➖ <#111> answer taken back: `A`"
    assert build_feeder_announcement(p, "removed_reopened", "A/B", "A") == \
        "➖ <#111> answer taken back: `B` (now `A`) — reopened"
    assert build_feeder_announcement(p, "removed_reopened", "A", "") == \
        "➖ <#111> answer taken back: `A` — reopened"


def test_announcement_wording_reopened_and_cleared():
    p = make_puzzle(id=1, name="Feeder", channel_id=111)
    assert build_feeder_announcement(p, "reopened", "A/B", "A/B") == \
        "↩️ <#111> reopened, more answers to come (has `A/B`)"
    assert build_feeder_announcement(p, "reopened", "", "") == \
        "↩️ <#111> reopened, more answers to come"
    assert build_feeder_announcement(p, "cleared", "A/B", "") == \
        "↩️ <#111> partial answers cleared (was `A/B`)"


def test_announcement_names_a_puzzle_with_no_channel():
    p = make_puzzle(id=1, name="Feeder", channel_id=None)
    assert build_feeder_announcement(p, "solved", "", "APPLE") == "✅ **Feeder** solved: `APPLE`"


@pytest.mark.parametrize("kind", ["solved", "added", "partial", "changed", "removed",
                                  "removed_reopened", "reopened", "unsolved", "cleared",
                                  "placed"])
def test_announcement_stays_under_discords_message_limit(kind):
    """Full old and new solutions are interpolated; each is clipped, so a long
    multi-answer puzzle's announcement still fits one 2,000-character message."""
    p = make_puzzle(id=1, name="F" * 100, channel_id=None)
    old = "/".join(f"OLD{i:04}" for i in range(400))          # ~3,200 chars
    new = "/".join(f"NEW{i:04}" for i in range(400))
    answer = "A" * 3000
    text = build_feeder_announcement(p, kind, old, new, answer=answer)
    assert len(text) <= 2000
    assert "…" in text


def test_a_short_announcement_is_not_clipped():
    p = make_puzzle(id=1, name="Feeder", channel_id=111)
    value = "A" * 800
    assert build_feeder_announcement(p, "changed", value, value) == \
        f"✏️ <#111> answer changed: `{value}` → `{value}`"


# ------------------------------------------------------------------ discord

@pytest.mark.asyncio
async def test_discord_notifier_posts_in_each_target_channel_without_pings():
    channels = {500: MagicMock(), 600: MagicMock()}
    for ch in channels.values():
        ch.send = AsyncMock()
    channels[500].send.side_effect = RuntimeError("missing perms")   # one failure
    guild = MagicMock()
    guild.get_channel_or_thread.side_effect = channels.get
    no_channel = make_puzzle(id=70, channel_id=None)
    p = make_puzzle(id=1, channel_id=111)

    await DiscordNotifier(MagicMock()).feeder_answer_changed(
        guild, p, [META_A, no_channel, META_B], "solved", "", "APPLE")

    for ch in channels.values():
        ch.send.assert_awaited_once()
        assert ch.send.await_args.args == ("✅ <#111> solved: `APPLE`",)
        mentions = ch.send.await_args.kwargs["allowed_mentions"]
        assert (mentions.everyone, mentions.users, mentions.roles) == (False, False, False)


@pytest.mark.asyncio
async def test_discord_notifier_without_a_guild_does_nothing():
    await DiscordNotifier(MagicMock()).feeder_answer_changed(
        None, make_puzzle(id=1), [META_A], "solved", "", "APPLE")


@pytest.mark.asyncio
async def test_composite_fans_the_announcement_out():
    a, b = MagicMock(), MagicMock()
    a.feeder_answer_changed = AsyncMock()
    b.feeder_answer_changed = AsyncMock()
    p = make_puzzle(id=1)
    await CompositeNotifier([a, b]).feeder_answer_changed(None, p, [META_A], "solved", "", "X")
    await CompositeNotifier([a, b]).feeder_answer_changed(None, p, [META_A], "added", "X", "X/Y",
                                                          answer="Y")
    for s in (a, b):
        assert [c for c in s.feeder_answer_changed.await_args_list] == [
            ((None, p, [META_A], "solved", "", "X"), {"answer": None}),
            ((None, p, [META_A], "added", "X", "X/Y"), {"answer": "Y"}),
        ]


# ------------------------------------------------------------------ one entry, one answer
# A '/' can be part of an answer, so the announcement is told which answer was
# added or taken back instead of working it out by splitting strings.

@pytest.mark.asyncio
async def test_adding_a_slash_answer_announces_it_whole():
    svc, announce = _service()
    p = _answered(["X"], solved=True, expected=1)
    with _db([META_A], p):
        await svc.add_solution(None, make_hunt(), p, "ac/dc")
    announce.assert_awaited_once_with(None, p, [META_A], "added", "X", "X / AC/DC", answer="AC/DC")


@pytest.mark.asyncio
async def test_a_slash_partial_is_announced_whole():
    svc, announce = _service()
    p = _answered(["X"], solved=False, expected=3)
    with _db([META_A], p):
        await svc.add_partial(None, make_hunt(), p, "1/2")
    announce.assert_awaited_once_with(None, p, [META_A], "partial", "X", "X / 1/2", answer="1/2")


@pytest.mark.asyncio
async def test_taking_back_a_slash_answer_announces_it_whole():
    svc, announce = _service()
    p = _answered(["AC", "AC/DC"], solved=False, expected=3)
    with _db([META_A]):
        await svc.remove_answer(None, make_hunt(), p, 2)
    announce.assert_awaited_once_with(None, p, [META_A], "removed", "AC/AC/DC", "AC", answer="AC/DC")


def test_announcement_wording_uses_the_answer_given():
    p = make_puzzle(id=1, name="Feeder", channel_id=111)
    assert build_feeder_announcement(p, "added", "X", "X/AC/DC", answer="AC/DC") == \
        "➕ <#111> has another answer: `AC/DC` (now `X/AC/DC`)"
    # String arithmetic would say `DC` here: the taken answer is the one given.
    assert build_feeder_announcement(p, "removed", "AC/AC/DC", "AC", answer="AC/DC") == \
        "➖ <#111> answer taken back: `AC/DC` (now `AC`)"
    assert build_feeder_announcement(p, "removed_reopened", "AC/AC/DC", "AC", answer="AC/DC") == \
        "➖ <#111> answer taken back: `AC/DC` (now `AC`) — reopened"
    q = make_puzzle(id=2, name="Feeder", channel_id=111)
    assert build_feeder_announcement(q, "partial", "N", "N/N/A", answer="N/A") == \
        "🧩 <#111> is partially solved: `N/A`"


@pytest.mark.asyncio
async def test_discord_notifier_passes_the_answer_to_the_wording():
    ch = MagicMock()
    ch.send = AsyncMock()
    guild = MagicMock()
    guild.get_channel_or_thread.return_value = ch
    p = make_puzzle(id=1, channel_id=111)
    await DiscordNotifier(MagicMock()).feeder_answer_changed(
        guild, p, [META_A], "removed", "AC/AC/DC", "AC", answer="AC/DC")
    assert ch.send.await_args.args == ("➖ <#111> answer taken back: `AC/DC` (now `AC`)",)
