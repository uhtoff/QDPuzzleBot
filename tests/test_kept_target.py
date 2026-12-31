"""Changing a plain group back to Metapuzzle, Capstone or Runaround offers the
puzzle that was kept (user, 2026-12-31): a member with the group's name becomes
the target, instead of a second puzzle of that name being made.

The service tests run the real service over tests/fake_guild.py."""
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch

import pytest

from bot.core.puzzle_service import TYPE_DEFAULTS
from tests.fake_guild import World

pytestmark = pytest.mark.asyncio

TYPES = ["Metapuzzle", "Capstone", "Runaround"]


@contextmanager
def _world():
    """A world whose create_puzzle makes a real channel and puzzle, and records it."""
    w = World()
    with w.patched():
        async def create(guild, hunt, tag_group, name, **_kw):
            category = next((c for c in guild.categories if c.id == tag_group.category_id),
                            w.general)
            puzzle = w.puzzle(900 + len(w.puzzles), name, category, {tag_group.id: "target"})
            puzzle.is_target = True
            return puzzle
        with patch.object(w.svc, "create_puzzle", AsyncMock(side_effect=create)):
            yield w


def _plain(w, name="Plum", kept="Plum", *, edge="none"):
    """A plain group with a category, its chat, and (unless *kept* is None) a member."""
    category = w.guild.category(name)
    chat = w.guild.channel(f"{name.lower()}-general", category, id=100)
    group = w.group_row(1, name, category=category, chat=chat)
    puzzle = w.puzzle(10, kept, category, {1: edge}) if kept else None
    return group, puzzle


async def _to(w, group, new_type, **choice):
    return await w.svc.convert_tag_group_type(w.guild, w.hunt, group, new_type, **choice)


@pytest.mark.parametrize("new_type", TYPES)
async def test_a_round_trip_ends_with_the_one_puzzle_it_started_with(new_type):
    with _world() as w:
        group = w.group(1, "Plum")
        group.type = new_type
        target = w.puzzles[0]
        channel, chat = target.channel_id, group.chat_channel_id
        channels = {c.id for c in w.guild.channels}

        await w.svc.convert_to_type(w.guild, w.hunt, target, "Group")
        await _to(w, group, new_type)

        assert [p.id for p in w.puzzles] == [target.id]
        assert group.target_puzzle_id == target.id and group.type == new_type
        assert target.is_target and target.edges_for(group.id) == {"target"}
        assert target.channel_id == channel and group.chat_channel_id == chat
        assert {c.id for c in w.guild.channels} == channels
        w.svc.create_puzzle.assert_not_awaited()


@pytest.mark.parametrize("new_type", TYPES)
@pytest.mark.parametrize("new_target", [False, True])
async def test_the_other_members_are_retagged_as_a_normal_promote_does(new_type, new_target):
    with _world() as w:
        group, _kept = _plain(w)
        with patch.object(w.svc, "bulk_re_edge", AsyncMock(return_value="")) as re_edge, \
                patch.object(w.svc, "set_source_mode", AsyncMock()) as source_mode:
            await _to(w, group, new_type, new_target=new_target)
        re_edge.assert_awaited_once_with(
            group, TYPE_DEFAULTS[new_type]["default_edge"], w.hunt,
            refresh=False, gained_target=True)
        source_mode.assert_awaited_once_with(
            w.hunt, group, TYPE_DEFAULTS[new_type]["default_source_mode"])


async def test_choosing_a_new_one_makes_a_new_puzzle_and_leaves_the_kept_one():
    with _world() as w:
        group, kept = _plain(w)
        await _to(w, group, "Metapuzzle", new_target=True)
        assert group.target_puzzle_id != kept.id and len(w.puzzles) == 2
        assert kept.edges_for(group.id) == {"none"} and not kept.is_target


async def test_choosing_the_kept_one_makes_it_the_target():
    with _world() as w:
        group, kept = _plain(w)
        await _to(w, group, "Metapuzzle", kept_puzzle_id=kept.id)
        assert group.target_puzzle_id == kept.id
        w.svc.create_puzzle.assert_not_awaited()


async def test_with_no_member_of_that_name_a_new_one_is_made():
    with _world() as w:
        group, other = _plain(w, kept="Damson")
        assert w.svc.kept_target_for(group) is None
        await _to(w, group, "Metapuzzle")
        assert group.target_puzzle_id != other.id
        w.svc.create_puzzle.assert_awaited_once()


@pytest.mark.parametrize("name", ["plum", "PLÚM", "Plum - meta"])
async def test_case_accents_and_the_meta_suffix_match(name):
    with _world() as w:
        group, kept = _plain(w, kept=name)
        assert w.svc.kept_target_for(group) is kept


async def test_of_two_matches_the_exact_name_is_offered():
    with _world() as w:
        group, _first = _plain(w, kept="Plum - meta")
        exact = w.puzzle(20, "Plum", w.general, {group.id: "none"})
        assert w.svc.kept_target_for(group) is exact


async def test_a_mini_is_never_offered():
    with _world() as w:
        group, kept = _plain(w)
        kept.mini_of = 77
        assert w.svc.kept_target_for(group) is None


async def test_a_puzzle_that_is_another_groups_target_is_not_offered():
    with _world() as w:
        other = w.group(2, "Damson")
        damson = w.puzzles[0]
        damson.name = "Plum"
        group, _ = _plain(w, kept=None)
        damson.add_edge(group.id, "none")
        assert w.svc.kept_target_for(group) is None
        assert other.target_puzzle_id == damson.id


async def test_a_half_made_target_is_finished_with_first():
    """The recovery: a member already holds the target edge, so nothing is asked."""
    with _world() as w:
        group, kept = _plain(w)
        half = w.puzzle(20, "Damson", w.general, {group.id: "target"})
        assert w.svc.kept_target_for(group) is None
        await _to(w, group, "Metapuzzle")
        assert group.target_puzzle_id == half.id and kept.edges_for(group.id) == {"none"}
        w.svc.create_puzzle.assert_not_awaited()


@pytest.mark.parametrize("change", ["left", "renamed", "deleted"])
async def test_a_stale_choice_changes_nothing(change):
    with _world() as w:
        group, kept = _plain(w)
        group.type = "Group"
        if change == "left":
            kept.tags.remove(group.id)
        elif change == "renamed":
            kept.name = "Damson"
        else:
            w.puzzles.remove(kept)
        with pytest.raises(RuntimeError, match="choice_changed"):
            await _to(w, group, "Metapuzzle", kept_puzzle_id=10)
        assert not group.target_puzzle_id and group.type == "Group"
        w.svc.create_puzzle.assert_not_awaited()


@pytest.mark.parametrize("choice", [{"kept_puzzle_id": 10}, {"new_target": True}])
async def test_a_choice_made_before_the_group_got_a_target_is_refused(choice):
    with _world() as w:
        group, _kept = _plain(w)
        other = w.puzzle(20, "Damson", w.general, {group.id: "target"})
        group.target_puzzle_id, group.type = other.id, "Capstone"
        with pytest.raises(RuntimeError, match="choice_changed"):
            await _to(w, group, "Metapuzzle", **choice)
        assert group.type == "Capstone" and group.target_puzzle_id == other.id


async def test_a_solved_kept_puzzle_that_feeds_another_group_stays_both():
    with _world() as w:
        w.group(2, "Damson")
        group, kept = _plain(w)
        kept.solved = True
        kept.add_edge(2, "feeds")
        await _to(w, group, "Metapuzzle")
        assert group.target_puzzle_id == kept.id and kept.solved
        assert kept.edges_for(2) == {"feeds"}


async def test_in_a_group_with_no_category_nothing_moves():
    """Fern, made a meta in place: its channel is the group's only home."""
    with _world() as w:
        channel = w.guild.channel("fern", w.general)
        group = w.group_row(1, "Fern", category=None, chat=None)
        group.category_id = channel.id
        fern = w.puzzle(10, "Fern", w.general, {1: "none"})
        fern.channel_id = channel.id
        channels = {c.id for c in w.guild.channels}
        await _to(w, group, "Metapuzzle")
        assert group.target_puzzle_id == fern.id and group.category_id == channel.id
        assert channel.really_in == w.general.id and not w.guild.moves
        assert channels <= {c.id for c in w.guild.channels}


async def test_a_group_with_a_target_is_offered_none():
    """Even when the target lacks its self-edge and a member has the group's name."""
    with _world() as w:
        group, _kept = _plain(w)
        group.target_puzzle_id = 99
        assert w.svc.kept_target_for(group) is None


async def test_a_chosen_puzzle_that_is_not_a_member_is_refused():
    """Why the route locks no more than the members: nothing else can be written."""
    with _world() as w:
        group, _kept = _plain(w)
        outsider = w.puzzle(20, "Plum", w.general, {})
        with pytest.raises(RuntimeError, match="choice_changed"):
            await _to(w, group, "Metapuzzle", kept_puzzle_id=outsider.id)
        assert not group.target_puzzle_id and not outsider.tags and not outsider.is_target
        w.svc.create_puzzle.assert_not_awaited()
