"""Bulk feeds edges place answers (bare-tag semantics): bulk_re_edge to 'feeds'
and _demote_group_target keeping the old target as a feeder."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.notifier import NullNotifier
from bot.store.answer_data import AnswerData
from bot.store.tag_group_data import TagGroupData
from tests.conftest import make_hunt, make_puzzle

GID, OTHER = 50, 51
TARGET_ID = 900


def _service():
    from bot.core.puzzle_service import PuzzleService

    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot, notifier=NullNotifier())
    svc.refresh_header_links = AsyncMock()
    svc.refresh_target = AsyncMock()
    svc._refresh_channel_glyph = AsyncMock()
    svc._refresh_host_target_glyphs = AsyncMock()
    svc._demote_tab_if_promoted = AsyncMock()
    svc.notifier = MagicMock()
    svc.notifier.refresh_info = AsyncMock()
    svc.notifier.refresh_group_info = AsyncMock()
    svc.notifier.board_changed = AsyncMock()
    return svc


@pytest.fixture
def db():
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as p, \
            patch("bot.core.puzzle_service.TagGroupJsonDb") as t:
        yield p, t


def _ans(aid, text, placements=(), feeds_nothing=False):
    return AnswerData(id=aid, answer=text, position=aid, placements=list(placements),
                      feeds_nothing=feeds_nothing)


def _member(pid, edge, answers, feeds_nothing=False, parent=None):
    p = make_puzzle(id=pid, name=f"m{pid}", parent_puzzle_id=parent)
    p.add_edge(GID, edge)
    p.answers = answers
    p.feeds_nothing = feeds_nothing
    return p


def _reloaded(member, edge="feeds"):
    """What the DB reload hands back after the flip: same data, flipped edge."""
    p = make_puzzle(id=member.id, name=member.name, parent_puzzle_id=member.parent_puzzle_id)
    p.add_edge(GID, edge)
    p.answers = member.answers
    p.feeds_nothing = member.feeds_nothing
    return p


def _group(target=TARGET_ID):
    return TagGroupData(id=GID, name="g", target_puzzle_id=target)


def _wire(puzzle_db, members, *, new_edge="feeds"):
    puzzle_db.get_all_from_tag_group.side_effect = [
        list(members), [_reloaded(m, new_edge) for m in members]]


@pytest.mark.asyncio
async def test_bulk_re_edge_to_feeds_places_members_answers(db):
    pdb, _ = db
    a1, a2 = _ans(1, "ONE"), _ans(2, "TWO")
    a3 = _ans(3, "THREE", feeds_nothing=True)
    m1 = _member(1, "informs", [a1, a2])
    m2 = _member(2, "none", [a3], feeds_nothing=True)
    _wire(pdb, [m1, m2])
    await _service().bulk_re_edge(_group(), "feeds", make_hunt())
    assert a1.placements == [GID] and a2.placements == [GID] and a3.placements == [GID]
    assert pdb.get_all_from_tag_group.call_count == 2
    committed = [c.args[0] for c in pdb.commit.call_args_list]
    assert len(committed) == 2
    assert all(c.answers_dirty and c.has_edge(GID, "feeds") for c in committed)
    assert not a3.feeds_nothing and not any(c.feeds_nothing for c in committed)


@pytest.mark.asyncio
async def test_bulk_re_edge_leaves_existing_feeds_members_alone(db):
    pdb, _ = db
    a1 = _ans(1, "ONE", placements=[GID])
    a2 = _ans(2, "TWO", placements=[OTHER])
    m = _member(1, "feeds", [a1, a2])
    _wire(pdb, [m])
    await _service().bulk_re_edge(_group(), "feeds", make_hunt())
    assert a1.placements == [GID] and a2.placements == [OTHER]
    pdb.commit.assert_not_called()


@pytest.mark.asyncio
async def test_bulk_re_edge_to_informs_places_nothing(db):
    pdb, _ = db
    a = _ans(1, "ONE")
    _wire(pdb, [_member(1, "feeds", [a])], new_edge="informs")
    await _service().bulk_re_edge(_group(), "informs", make_hunt())
    assert a.placements == []
    pdb.commit.assert_not_called()


@pytest.mark.asyncio
async def test_bulk_re_edge_targetless_group_places_nothing(db):
    pdb, _ = db
    a = _ans(1, "ONE")
    _wire(pdb, [_member(1, "informs", [a])])
    await _service().bulk_re_edge(_group(target=0), "feeds", make_hunt())
    assert a.placements == []
    pdb.commit.assert_not_called()


@pytest.mark.asyncio
async def test_bulk_re_edge_skips_mini_members(db):
    pdb, _ = db
    a = _ans(1, "ONE")
    _wire(pdb, [_member(1, "informs", [a], parent=77)])
    await _service().bulk_re_edge(_group(), "feeds", make_hunt())
    assert a.placements == []
    pdb.commit.assert_not_called()


def _old_target(answers):
    p = make_puzzle(id=TARGET_ID, name="Old", is_target=True, tags=[GID])
    p.add_edge(GID, "target")
    p.answers = answers
    return p


@pytest.mark.asyncio
async def test_demote_group_target_keep_feeds_places_old_targets_answers(db):
    pdb, _ = db
    a1, a2 = _ans(1, "ONE"), _ans(2, "TWO")
    old = _old_target([a1, a2])
    seen = []
    pdb.commit.side_effect = lambda p: seen.append(
        (p is old, [list(a.placements) for a in old.answers], old.answers_dirty))
    await _service()._demote_group_target(None, make_hunt(), _group(), old, "feeds")
    assert a1.placements == [GID] and a2.placements == [GID]
    # The commit that persists the old target must already carry the placements.
    assert (True, [[GID], [GID]], True) in seen


@pytest.mark.asyncio
async def test_demote_group_target_keep_none_places_nothing(db):
    pdb, _ = db
    a = _ans(1, "ONE")
    old = _old_target([a])
    await _service()._demote_group_target(None, make_hunt(), _group(), old, "none")
    assert a.placements == []
    assert not old.answers_dirty


# ----------- A3 (review 2026-11-29): edges leaving feeds take the group's placements

@pytest.mark.asyncio
@pytest.mark.parametrize("new_edge", ["informs", "none"])
async def test_bulk_re_edge_away_from_feeds_deletes_the_groups_placements(db, new_edge):
    """X and Y placed on G; G turns Capstone (feeds -> informs). The rows on G go,
    so a later feeds tag (placing only X) cannot bring Y's back to life. Other
    groups' placements stay."""
    pdb, _ = db
    x = _ans(1, "X", placements=[GID, OTHER])
    y = _ans(2, "Y", placements=[GID])
    z = _ans(3, "Z", placements=[OTHER])
    m1 = _member(1, "feeds", [x, y])
    m2 = _member(2, "feeds", [z])
    _wire(pdb, [m1, m2], new_edge=new_edge)
    await _service().bulk_re_edge(_group(), new_edge, make_hunt())
    assert x.placements == [OTHER] and y.placements == [] and z.placements == [OTHER]
    committed = [c.args[0] for c in pdb.commit.call_args_list]
    # Only the member that changed is committed, and it is the RELOADED copy
    # (committing the pre-flip one would revert the flip, #27).
    assert [c.id for c in committed] == [1]
    assert committed[0] is not m1 and committed[0].has_edge(GID, new_edge)
    assert committed[0].answers_dirty


# ----------- A4 (review 2026-11-29): a group gaining a target places its feeders

@pytest.mark.asyncio
async def test_gaining_a_target_places_feeders_with_nothing_on_the_group(db):
    """!feeds GRP on a targetless group gave a feeds edge and no placements. When
    GRP gains a target, that member's answers land there, in addition to where
    they already sit; an answer marked feeds-nothing stays excluded."""
    pdb, _ = db
    a1 = _ans(1, "ONE")
    a2 = _ans(2, "TWO", placements=[OTHER])
    a3 = _ans(3, "THREE", feeds_nothing=True)
    m = _member(1, "feeds", [a1, a2, a3])
    _wire(pdb, [m])
    await _service().bulk_re_edge(_group(), "feeds", make_hunt(), gained_target=True)
    assert a1.placements == [GID] and a2.placements == [OTHER, GID]
    assert a3.placements == [] and a3.feeds_nothing
    committed = [c.args[0] for c in pdb.commit.call_args_list]
    assert [c.id for c in committed] == [1] and committed[0] is not m
    assert committed[0].answers_dirty


@pytest.mark.asyncio
async def test_gaining_a_target_leaves_a_feeder_already_placed_there_alone(db):
    pdb, _ = db
    a1 = _ans(1, "ONE", placements=[GID])
    a2 = _ans(2, "TWO")                      # taken off GID by hand: stays off
    _wire(pdb, [_member(1, "feeds", [a1, a2])])
    await _service().bulk_re_edge(_group(), "feeds", make_hunt(), gained_target=True)
    assert a1.placements == [GID] and a2.placements == []
    pdb.commit.assert_not_called()


@pytest.mark.asyncio
async def test_gaining_a_target_skips_minis(db):
    pdb, _ = db
    a = _ans(1, "ONE")
    _wire(pdb, [_member(1, "feeds", [a], parent=77)])
    await _service().bulk_re_edge(_group(), "feeds", make_hunt(), gained_target=True)
    assert a.placements == []
    pdb.commit.assert_not_called()
