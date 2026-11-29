"""Milestone C — Phase 1 failing tests for the edge-aware service primitives.

These exercise the new ctx-free PuzzleService methods that replace the old
tag-based ``add_to_meta`` / ``move_to_meta`` / ``remove_from_meta`` / ``clear_metas``:

    tag_with_edge(puzzle, group, edge)
    tag_edge_only(puzzle, group, edge, guild=None)
    untag_from(puzzle, group, edge=None)
    bulk_re_edge(tag_group, new_edge, hunt) -> str

Pattern mirrors the mock-based service tests in ``tests/test_solve_equivalence.py``:
the three JsonDb classes are patched, sheet/board side-effects are stubbed on the
service, and we assert the in-memory PuzzleData mutations (``tags`` list +
``tag_edges`` dict) the rest of the codebase reads.

Phase 1 expectation: every test errors with ``AttributeError`` because the methods
do not exist yet. Phase 2 implements them and turns these green. Helpers are local
to this file (the parallel runner shards by file).
"""
import asyncio
import contextlib
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_hunt, make_puzzle, make_round


# ---------------------------------------------------------------------------
# Helpers (local — do not import from sibling test files)
# ---------------------------------------------------------------------------

def _make_cog_c():
    from bot.cogs.puzzles import Puzzles

    bot = MagicMock()
    bot.get_cog.return_value = None  # no GoogleSheets cog
    return Puzzles(bot)


@contextlib.contextmanager
def _service_mocks(cog, groups_by_id=None):
    """Patch the JsonDb seams and stub the service's sheet/board side-effects.

    ``groups_by_id`` feeds ``TagGroupJsonDb.get_by_attr(id=...)`` so the methods can
    resolve the "other" groups they touch. Yields the (PuzzleJsonDb, TagGroupJsonDb,
    HuntJsonDb) mocks so a test can configure/inspect DB calls.
    """
    groups_by_id = groups_by_id or {}

    cog.service.refresh_target = AsyncMock()
    cog.service.refresh_targets = AsyncMock(return_value=[])
    cog.service.refresh_matching_tab_safe = AsyncMock()
    cog.service.notifier = MagicMock()
    cog.service.notifier.board_changed = AsyncMock()

    def round_get(**kwargs):
        if "id" in kwargs:
            return groups_by_id.get(kwargs["id"])
        return None

    with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
        mpdb.commit.side_effect = lambda p: None
        mpdb.tag_puzzle_with_edge.return_value = None
        mpdb.delete_tag.return_value = None
        mpdb.delete_tag_edge.return_value = None
        mpdb.bulk_update_edge_type.return_value = None
        mrdb.get_by_attr.side_effect = round_get
        mhdb.get_by_attr.return_value = make_hunt()
        yield mpdb, mrdb, mhdb


# ---------------------------------------------------------------------------
# tag_with_edge — upsert an edge, keep tags + tag_edges in sync
# ---------------------------------------------------------------------------

class TestTagWithEdge:
    @pytest.fixture
    def cog(self):
        return _make_cog_c()

    @pytest.mark.asyncio
    async def test_adds_group_to_tags(self, cog):
        puz = make_puzzle(tags=[])
        puz.tag_edges = {}
        grp = make_round(id=5)
        with _service_mocks(cog):
            await cog.service.tag_with_edge(puz, grp, "feeds")
        assert 5 in puz.tags

    @pytest.mark.asyncio
    async def test_sets_tag_edges_dict(self, cog):
        puz = make_puzzle(tags=[])
        puz.tag_edges = {}
        grp = make_round(id=5)
        with _service_mocks(cog):
            await cog.service.tag_with_edge(puz, grp, "feeds")
        assert puz.tag_edges[5] == {"feeds"}

    @pytest.mark.asyncio
    async def test_adds_second_edge(self, cog):
        puz = make_puzzle(tags=[])
        puz.tag_edges = {}
        grp = make_round(id=5)
        with _service_mocks(cog):
            await cog.service.tag_with_edge(puz, grp, "feeds")
            await cog.service.tag_with_edge(puz, grp, "informs")
        # Second call ADDS the edge; the group appears once in tags.
        assert puz.tag_edges[5] == {"feeds", "informs"}
        assert puz.tags.count(5) == 1

    @pytest.mark.asyncio
    async def test_informs_edge(self, cog):
        puz = make_puzzle(tags=[])
        puz.tag_edges = {}
        grp = make_round(id=5)
        with _service_mocks(cog):
            await cog.service.tag_with_edge(puz, grp, "informs")
        assert puz.tag_edges[5] == {"informs"}
        assert 5 in puz.tags

    @pytest.mark.asyncio
    async def test_adding_feeds_clears_none(self, cog):
        puz = make_puzzle(tags=[5]); puz.tag_edges = {5: {"none"}}
        grp = make_round(id=5)
        with _service_mocks(cog):
            await cog.service.tag_with_edge(puz, grp, "feeds")
        assert puz.tag_edges[5] == {"feeds"}        # none dropped

    @pytest.mark.asyncio
    async def test_setting_none_clears_contributing(self, cog):
        puz = make_puzzle(tags=[5]); puz.tag_edges = {5: {"feeds", "informs"}}
        grp = make_round(id=5)
        with _service_mocks(cog):
            await cog.service.tag_with_edge(puz, grp, "none")
        assert puz.tag_edges[5] == {"none"}         # feeds + informs dropped

    @pytest.mark.asyncio
    async def test_self_feed_on_own_target_drops_target_self_edge(self, cog):
        """#40: enabling a deliberate self-feed on a group's own target must drop
        the 'target' self-edge, or the puzzle ends up with both {target, feeds}
        and the dashboard's 'No self-feed' off-switch reads as already engaged."""
        puz = make_puzzle(id=7, tags=[5]); puz.tag_edges = {5: {"target"}}
        grp = make_round(id=5, target_puzzle_id=7)
        with _service_mocks(cog):
            await cog.service.tag_with_edge(puz, grp, "feeds")
        assert puz.tag_edges[5] == {"feeds"}        # target dropped, not accumulated

    @pytest.mark.asyncio
    async def test_no_self_feed_on_own_target_drops_feeds_and_informs(self, cog):
        """#40: turning a self-feed back off (edge='target') must drop feeds/informs,
        or the retag is a no-op and the meta keeps feeding itself in rollups."""
        puz = make_puzzle(id=7, tags=[5]); puz.tag_edges = {5: {"feeds"}}
        grp = make_round(id=5, target_puzzle_id=7)
        with _service_mocks(cog):
            await cog.service.tag_with_edge(puz, grp, "target")
        assert puz.tag_edges[5] == {"target"}       # feeds dropped, not left in place

    @pytest.mark.asyncio
    async def test_self_feed_exclusivity_does_not_affect_non_target_puzzles(self, cog):
        """Ordinary feeder membership (puzzle is not the group's own target) must
        be unaffected by the target/self-feed exclusivity — only feeds/informs vs
        none applies there."""
        puz = make_puzzle(id=8, tags=[5]); puz.tag_edges = {5: {"target"}}
        grp = make_round(id=5, target_puzzle_id=7)  # puzzle 8 is not the target (7)
        with _service_mocks(cog):
            await cog.service.tag_with_edge(puz, grp, "feeds")
        assert puz.tag_edges[5] == {"target", "feeds"}  # both kept — not a self-edge case


# ---------------------------------------------------------------------------
# tag_edge_only — set the edge and clear other edges OF THE SAME TYPE
# ---------------------------------------------------------------------------

class TestTagEdgeOnly:
    @pytest.fixture
    def cog(self):
        return _make_cog_c()

    @pytest.mark.asyncio
    async def test_sets_target_edge(self, cog):
        puz = make_puzzle(tags=[])
        puz.tag_edges = {}
        grp = make_round(id=5)
        with _service_mocks(cog):
            await cog.service.tag_edge_only(puz, grp, "feeds", guild=None)
        assert puz.tag_edges[5] == {"feeds"}
        assert 5 in puz.tags

    @pytest.mark.asyncio
    async def test_removes_other_same_type_edges(self, cog):
        puz = make_puzzle(tags=[3, 5])
        puz.tag_edges = {3: {"feeds"}, 5: {"feeds"}}
        grp = make_round(id=5)
        groups = {3: make_round(id=3), 5: grp}
        with _service_mocks(cog, groups_by_id=groups):
            await cog.service.tag_edge_only(puz, grp, "feeds", guild=None)
        assert 3 not in puz.tags      # the other feeds edge was swept
        assert 5 in puz.tags          # the target stays

    @pytest.mark.asyncio
    async def test_leaves_different_type_edges(self, cog):
        puz = make_puzzle(tags=[3, 4])
        puz.tag_edges = {3: {"feeds"}, 4: {"informs"}}
        grp = make_round(id=5)
        groups = {3: make_round(id=3), 4: make_round(id=4), 5: grp}
        with _service_mocks(cog, groups_by_id=groups):
            await cog.service.tag_edge_only(puz, grp, "feeds", guild=None)
        assert 4 in puz.tags          # the informs edge is untouched

    @pytest.mark.asyncio
    async def test_no_channel_move_without_guild(self, cog):
        puz = make_puzzle(tags=[], channel_id=222)
        puz.tag_edges = {}
        grp = make_round(id=5)
        with _service_mocks(cog):
            # guild=None must not attempt any Discord channel relocation.
            await cog.service.tag_edge_only(puz, grp, "feeds", guild=None)
        assert puz.tag_edges[5] == {"feeds"}

    @pytest.mark.asyncio
    async def test_feeds_edge_relocates_channel_via_move_channel_to_owner(self, cog):
        """!feeds_only must route the channel move through
        category_layout.move_channel_to_owner (auto-split-aware), not a raw
        channel.edit — otherwise a full target category errors instead of
        overflowing."""
        puz = make_puzzle(tags=[], channel_id=222, solved=False)
        puz.tag_edges = {}
        grp = make_round(id=5)
        guild = MagicMock()
        channel = MagicMock(id=222)
        guild.get_channel = MagicMock(return_value=channel)
        with _service_mocks(cog), \
             patch("bot.core.puzzle_service.category_layout.move_channel_to_owner",
                   AsyncMock(return_value=True)) as mover, \
             patch("bot.core.puzzle_service.TagGroupCategoryDb") as tgcdb:
            await cog.service.tag_edge_only(puz, grp, "feeds", guild=guild)
        mover.assert_awaited_once_with(guild, grp, tgcdb, channel, puz.solved)

    @pytest.mark.asyncio
    async def test_non_feeds_edge_does_not_move_channel(self, cog):
        puz = make_puzzle(tags=[], channel_id=222)
        puz.tag_edges = {}
        grp = make_round(id=5)
        guild = MagicMock()
        channel = MagicMock(id=222)
        guild.get_channel = MagicMock(return_value=channel)
        with _service_mocks(cog), \
             patch("bot.core.puzzle_service.category_layout.move_channel_to_owner",
                   AsyncMock()) as mover:
            await cog.service.tag_edge_only(puz, grp, "informs", guild=guild)
        mover.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_strips_only_named_edge_leaving_coexisting(self, cog):
        puz = make_puzzle(tags=[3]); puz.tag_edges = {3: {"feeds", "informs"}}
        grp = make_round(id=5)
        groups = {3: make_round(id=3), 5: grp}
        with _service_mocks(cog, groups_by_id=groups):
            await cog.service.tag_edge_only(puz, grp, "feeds", guild=None)
        assert puz.edges_for(3) == {"informs"}      # feeds stripped, informs kept
        assert 3 in puz.tags                         # still a member of group 3
        assert puz.has_edge(5, "feeds")             # target got feeds


# ---------------------------------------------------------------------------
# untag_from — delete the (puzzle, group) edge; optional type guard
# ---------------------------------------------------------------------------

class TestUntagFrom:
    @pytest.fixture
    def cog(self):
        return _make_cog_c()

    @pytest.mark.asyncio
    async def test_unconditional_remove(self, cog):
        puz = make_puzzle(tags=[5])
        puz.tag_edges = {5: {"feeds"}}
        grp = make_round(id=5)
        with _service_mocks(cog):
            await cog.service.untag_from(puz, grp)
        assert 5 not in puz.tags

    @pytest.mark.asyncio
    async def test_type_guarded_removes_matching(self, cog):
        puz = make_puzzle(tags=[5])
        puz.tag_edges = {5: {"feeds"}}
        grp = make_round(id=5)
        with _service_mocks(cog):
            await cog.service.untag_from(puz, grp, edge="feeds")
        assert 5 not in puz.tags

    @pytest.mark.asyncio
    async def test_type_guarded_noop_on_mismatch(self, cog):
        puz = make_puzzle(tags=[5])
        puz.tag_edges = {5: {"informs"}}
        grp = make_round(id=5)
        with _service_mocks(cog):
            await cog.service.untag_from(puz, grp, edge="feeds")
        assert 5 in puz.tags          # edge mismatch -> no-op

    @pytest.mark.asyncio
    async def test_leaves_other_tags(self, cog):
        puz = make_puzzle(tags=[3, 5])
        puz.tag_edges = {3: {"feeds"}, 5: {"feeds"}}
        grp = make_round(id=5)
        with _service_mocks(cog):
            await cog.service.untag_from(puz, grp)
        assert 3 in puz.tags
        assert 5 not in puz.tags


# ---------------------------------------------------------------------------
# bulk_re_edge — flip every member's edge_type, return a sweep summary
# ---------------------------------------------------------------------------

class TestBulkReEdge:
    @pytest.fixture
    def cog(self):
        return _make_cog_c()

    def _members(self, group_id, feeds=0, none=0):
        """Members ordered feeds-then-none so the summary key order is stable."""
        members = []
        for _ in range(feeds):
            p = make_puzzle(tags=[group_id])
            p.tag_edges = {group_id: {"feeds"}}
            members.append(p)
        for _ in range(none):
            p = make_puzzle(tags=[group_id])
            p.tag_edges = {group_id: {"none"}}
            members.append(p)
        return members

    @pytest.mark.asyncio
    async def test_returns_summary_string_mixed(self, cog):
        grp = make_round(id=5)
        hunt = make_hunt()
        with _service_mocks(cog) as (mpdb, _mrdb, _mhdb):
            mpdb.get_all_from_tag_group.return_value = self._members(5, feeds=3, none=2)
            summary = await cog.service.bulk_re_edge(grp, "informs", hunt)
        assert summary == "flipped 3 feeds + 2 none → informs"

    @pytest.mark.asyncio
    async def test_returns_summary_single_type(self, cog):
        grp = make_round(id=5)
        hunt = make_hunt()
        with _service_mocks(cog) as (mpdb, _mrdb, _mhdb):
            mpdb.get_all_from_tag_group.return_value = self._members(5, feeds=7)
            summary = await cog.service.bulk_re_edge(grp, "informs", hunt)
        assert summary == "flipped 7 feeds → informs"

    @pytest.mark.asyncio
    async def test_empty_group(self, cog):
        grp = make_round(id=5)
        hunt = make_hunt()
        with _service_mocks(cog) as (mpdb, _mrdb, _mhdb):
            mpdb.get_all_from_tag_group.return_value = []
            summary = await cog.service.bulk_re_edge(grp, "informs", hunt)
        assert summary == "0 members"

    @pytest.mark.asyncio
    async def test_calls_bulk_update(self, cog):
        grp = make_round(id=5)
        hunt = make_hunt()
        with _service_mocks(cog) as (mpdb, _mrdb, _mhdb):
            mpdb.get_all_from_tag_group.return_value = self._members(5, feeds=2)
            await cog.service.bulk_re_edge(grp, "informs", hunt)
            mpdb.bulk_update_edge_type.assert_called_once_with(5, "informs")

    @pytest.mark.asyncio
    async def test_target_self_edge_kept_as_target(self, cog):
        # The target isn't a feeder: it's excluded from the flip count and re-pinned
        # to 'target' afterwards, so a type conversion never makes it feed/inform itself.
        grp = make_round(id=5, target_puzzle_id=7)
        hunt = make_hunt()
        target = make_puzzle(id=7, tags=[5])
        target.tag_edges = {5: {"target"}}
        feeder = make_puzzle(id=8, tags=[5])
        feeder.tag_edges = {5: {"feeds"}}
        with _service_mocks(cog) as (mpdb, _mrdb, _mhdb):
            mpdb.get_all_from_tag_group.return_value = [target, feeder]
            summary = await cog.service.bulk_re_edge(grp, "informs", hunt)
        assert summary == "flipped 1 feeds → informs"          # target not counted
        mpdb.tag_puzzle_with_edge.assert_called_once_with(7, 5, "target")  # re-pinned

    @pytest.mark.asyncio
    async def test_target_own_self_feed_edge_is_removed_not_shadowed(self, cog):
        """#52: if the target itself carries a feeds/informs/none self-edge to its
        own group (e.g. via the self-feed loop, legacy 'none' data, or !feeds run
        in the meta's own channel), bulk_update_edge_type flips that row to
        new_edge too. The re-pin must remove the flipped new_edge row, not just
        insert 'target' alongside it — otherwise the target ends up feeding/
        informing itself after a type conversion."""
        grp = make_round(id=5, target_puzzle_id=7)
        hunt = make_hunt()
        target = make_puzzle(id=7, tags=[5])
        target.tag_edges = {5: {"target"}}
        feeder = make_puzzle(id=8, tags=[5])
        feeder.tag_edges = {5: {"feeds"}}
        with _service_mocks(cog) as (mpdb, _mrdb, _mhdb):
            mpdb.get_all_from_tag_group.return_value = [target, feeder]
            await cog.service.bulk_re_edge(grp, "informs", hunt)
        mpdb.delete_tag_edge.assert_called_once_with(7, 5, "informs")
        mpdb.tag_puzzle_with_edge.assert_called_once_with(7, 5, "target")

    @pytest.mark.asyncio
    async def test_flip_takes_no_lock_of_its_own(self, cog):
        """H5 inverted #27's arrangement: bulk_re_edge no longer locks its members,
        because its convert callers now hold the target AND every member in one
        sorted puzzles_lock. Locking here as well (under an edge already holding the
        target) is what let convert and delete acquire overlapping puzzles in
        opposite orders and deadlock.

        The #27 guarantee itself is unchanged — the members' locks are still held
        across the flip, just by the caller. That relocation is covered end-to-end in
        tests/test_lock_ordering.py; this asserts the service half: called with a
        member's lock already held (as every caller now does), the flip must proceed
        rather than block forever on a non-reentrant lock."""
        from bot.core.locks import puzzle_lock

        grp = make_round(id=5)
        hunt = make_hunt()
        member = make_puzzle(id=42, tags=[5])
        member.tag_edges = {5: {"feeds"}}

        with _service_mocks(cog) as (mpdb, _mrdb, _mhdb):
            mpdb.get_all_from_tag_group.return_value = [member]
            async with puzzle_lock(42):
                summary = await asyncio.wait_for(
                    cog.service.bulk_re_edge(grp, "informs", hunt), timeout=2)

        assert summary == "flipped 1 feeds → informs"
