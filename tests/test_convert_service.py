"""Milestone C — Phase 1 failing tests for the convert service methods.

Covers the unified ``convert_to_type(guild, hunt, puzzle, new_type) -> (group, str)``
and the rename of ``convert_to_feeder`` -> ``convert_to_puzzle``.

``convert_to_type`` derives source_mode + default edge from ``TYPE_DEFAULTS`` and
(except for Runaround) calls ``bulk_re_edge`` to flip the group's members. We stub
``set_source_mode`` and ``bulk_re_edge`` on the service and assert the dispatch.

Phase 1 expectation: these error with ``AttributeError`` (the methods do not exist
yet, and ``convert_to_puzzle`` is not yet the name). Helpers are local to this file.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from googleapiclient.errors import HttpError

from bot.core.discord_channels import SOLVE_DIVIDER
from bot.core.errors import SheetRefreshError
from bot.core.puzzle_service import default_edge_for_group
from tests.conftest import make_hunt, make_puzzle, make_round
from tests.test_create_service import _FakeGuild, _service_with_sheets, _svc_hunt


class TestDefaultEdgeForGroup:
    def test_bare_group_pools_none(self):
        assert default_edge_for_group(make_round(id=1, target_puzzle_id=0)) == "none"

    def test_meta_feeds(self):
        g = make_round(id=1, target_puzzle_id=9)
        g.type = "Metapuzzle"
        assert default_edge_for_group(g) == "feeds"

    def test_capstone_informs(self):
        g = make_round(id=1, target_puzzle_id=9)
        g.type = "Capstone"
        assert default_edge_for_group(g) == "informs"

    def test_targeted_unknown_type_feeds(self):
        g = make_round(id=1, target_puzzle_id=9)
        g.type = ""
        assert default_edge_for_group(g) == "feeds"


def _make_cog_convert():
    from bot.cogs.puzzles import Puzzles

    bot = MagicMock()
    bot.get_cog.return_value = None  # no GoogleSheets cog
    return Puzzles(bot)


def _mode_passed(mock):
    """The source_mode argument from a set_source_mode(hunt, group, mode) call."""
    call = mock.call_args
    if "mode" in call.kwargs:
        return call.kwargs["mode"]
    return call.args[2]


def _new_edge_passed(mock):
    """The new_edge argument from a bulk_re_edge(group, new_edge, hunt) call."""
    call = mock.call_args
    if "new_edge" in call.kwargs:
        return call.kwargs["new_edge"]
    return call.args[1]


def _guild_with_category(category_id=999):
    """A guild where the group has a category of its own (so its target may be
    deleted) and any channel id resolves."""
    guild = MagicMock()
    guild.categories = [MagicMock(id=category_id, text_channels=[], channels=[])]
    guild.get_channel.return_value.category = None     # nothing to consolidate
    return guild


async def _run_convert(cog, puzzle, new_type, existing_group=None, summary="flipped 0 → x"):
    """Drive convert_to_type with the DBs patched and the edge/source-mode
    side-effects stubbed. ``existing_group=None`` exercises the promote-in-place
    (bare puzzle) path; pass a TagGroupData to exercise the already-grouped path."""
    cog.service.set_source_mode = AsyncMock()
    cog.service.bulk_re_edge = AsyncMock(return_value=summary)
    cog.service.notifier = MagicMock()
    cog.service.notifier.board_changed = AsyncMock()
    cog.service.notifier.refresh_info = AsyncMock()
    cog.service.notifier.refresh_group_info = AsyncMock()
    hunt = make_hunt()

    with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
        mpdb.commit.side_effect = lambda p: None
        mrdb.commit.side_effect = lambda r: None
        mrdb.get_by_attr.return_value = existing_group  # None -> bare puzzle path
        mrdb.generate_uid.return_value = "GCODE1"
        mhdb.get_by_attr.return_value = hunt
        return await cog.service.convert_to_type(None, hunt, puzzle, new_type)


class TestConvertToType:
    @pytest.fixture
    def cog(self):
        return _make_cog_convert()

    @pytest.mark.asyncio
    async def test_promote_in_place_creates_group(self, cog):
        puz = make_puzzle(id=7)
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
            cog.service.set_source_mode = AsyncMock()
            cog.service.bulk_re_edge = AsyncMock(return_value="flipped 0 → feeds")
            cog.service.notifier = MagicMock()
            cog.service.notifier.board_changed = AsyncMock()
            cog.service.notifier.refresh_info = AsyncMock()
            mpdb.commit.side_effect = lambda p: None
            mrdb.commit.side_effect = lambda r: None
            mrdb.get_by_attr.return_value = None  # bare puzzle: no existing group
            mrdb.generate_uid.return_value = "GCODE1"
            mhdb.get_by_attr.return_value = make_hunt()
            tag_group, _summary = await cog.service.convert_to_type(
                None, make_hunt(), puz, "Metapuzzle"
            )
            assert mrdb.commit.called
        assert tag_group.type == "Metapuzzle"

    @pytest.mark.asyncio
    async def test_promote_in_place_restructures_sheet(self, cog):
        # A bare puzzle promoted in place must restructure its tab
        # (promote_tab_to_group: header -> B1, contribution Table -> A4), else the
        # lazily-created Table hides column A and the header's first column with it.
        puz = make_puzzle(id=7)
        gsheet = MagicMock()
        gsheet.promote_tab_to_group = AsyncMock()
        cog.bot.get_cog.return_value = gsheet
        await _run_convert(cog, puz, "Metapuzzle")
        gsheet.promote_tab_to_group.assert_awaited_once_with(puz)

    @pytest.mark.asyncio
    async def test_already_grouped_does_not_restructure(self, cog):
        # Converting the TYPE of an existing group must NOT re-promote the sheet —
        # the tab is already structured.
        puz = make_puzzle(id=7)
        gsheet = MagicMock()
        gsheet.promote_tab_to_group = AsyncMock()
        cog.bot.get_cog.return_value = gsheet
        await _run_convert(cog, puz, "Capstone", existing_group=MagicMock())
        gsheet.promote_tab_to_group.assert_not_called()

    @pytest.mark.asyncio
    async def test_sets_source_mode_round_for_metapuzzle(self, cog):
        puz = make_puzzle(id=7)
        await _run_convert(cog, puz, "Metapuzzle")
        assert _mode_passed(cog.service.set_source_mode) == "round"

    @pytest.mark.asyncio
    async def test_capstone_sets_source_mode_round(self, cog):
        puz = make_puzzle(id=7)
        await _run_convert(cog, puz, "Capstone")
        assert _mode_passed(cog.service.set_source_mode) == "round"

    @pytest.mark.asyncio
    async def test_runaround_sets_source_mode_subtree(self, cog):
        puz = make_puzzle(id=7)
        await _run_convert(cog, puz, "Runaround")
        assert _mode_passed(cog.service.set_source_mode) == "subtree"

    @pytest.mark.asyncio
    async def test_capstone_calls_bulk_re_edge_informs(self, cog):
        puz = make_puzzle(id=7)
        await _run_convert(cog, puz, "Capstone")
        cog.service.bulk_re_edge.assert_called_once()
        assert _new_edge_passed(cog.service.bulk_re_edge) == "informs"

    @pytest.mark.asyncio
    async def test_metapuzzle_calls_bulk_re_edge_feeds(self, cog):
        puz = make_puzzle(id=7)
        await _run_convert(cog, puz, "Metapuzzle")
        cog.service.bulk_re_edge.assert_called_once()
        assert _new_edge_passed(cog.service.bulk_re_edge) == "feeds"

    @pytest.mark.asyncio
    async def test_runaround_does_not_call_bulk_re_edge(self, cog):
        puz = make_puzzle(id=7)
        await _run_convert(cog, puz, "Runaround")
        cog.service.bulk_re_edge.assert_not_called()

    @pytest.mark.asyncio
    async def test_returns_summary_string(self, cog):
        puz = make_puzzle(id=7)
        _group, summary = await _run_convert(
            cog, puz, "Metapuzzle", summary="flipped 3 feeds → informs"
        )
        assert summary == "flipped 3 feeds → informs"

    @pytest.mark.asyncio
    async def test_group_type_bulk_re_edge_none(self, cog):
        # A target's group retyped to Group (G4: an UNGROUPED puzzle can no
        # longer be promoted into a Group, so this drives the grouped path).
        puz = make_puzzle(id=7, is_target=True)
        await _run_convert(cog, puz, "Group",
                           existing_group=make_round(id=3, target_puzzle_id=7))
        cog.service.bulk_re_edge.assert_called_once()
        assert _new_edge_passed(cog.service.bulk_re_edge) == "none"

    @pytest.mark.asyncio
    async def test_promote_in_place_tags_target_self_edge(self, cog):
        # A promoted target is a member of its own group but neither feeds nor
        # informs it — it carries a 'none' self-edge (not the 'feeds' default).
        puz = make_puzzle(id=7)
        cog.service.set_source_mode = AsyncMock()
        cog.service.bulk_re_edge = AsyncMock(return_value="flipped 0 → feeds")
        cog.service.notifier = MagicMock()
        cog.service.notifier.board_changed = AsyncMock()
        cog.service.notifier.refresh_info = AsyncMock()
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
            mpdb.commit.side_effect = lambda p: None
            mrdb.commit.side_effect = lambda r: setattr(r, "id", 42)
            mrdb.get_by_attr.return_value = None  # bare puzzle: promote in place
            mrdb.generate_uid.return_value = "GCODE1"
            mhdb.get_by_attr.return_value = make_hunt()
            await cog.service.convert_to_type(None, make_hunt(), puz, "Metapuzzle")
        mpdb.tag_puzzle_with_edge.assert_called_once_with(7, 42, "target")
        assert puz.has_edge(42, "target")


class TestConvertToPuzzle:
    """convert_to_feeder is renamed to convert_to_puzzle (body unchanged)."""

    def test_renamed_exists(self):
        cog = _make_cog_convert()
        assert hasattr(cog.service, "convert_to_puzzle")

    def test_old_name_removed(self):
        cog = _make_cog_convert()
        assert not hasattr(cog.service, "convert_to_feeder")


class TestConvertToGroupTeardown:
    @pytest.fixture
    def cog(self):
        return _make_cog_convert()

    async def _run(self, cog, gsheet=None):
        # The user chose to delete the meta along with the type change.
        puz = make_puzzle(id=7, name="Alpha", is_target=True, channel_id=555)
        group = make_round(id=42, name="Alpha", target_puzzle_id=7, category_id=999)
        group.type = "Metapuzzle"
        cog.service.set_source_mode = AsyncMock()
        cog.service.bulk_re_edge = AsyncMock(return_value="flipped 2 feeds → none")
        cog.service.notifier = MagicMock()
        cog.service.notifier.board_changed = AsyncMock()
        cog.service.notifier.refresh_info = AsyncMock()
        cog.service.notifier.refresh_group_info = AsyncMock()
        cog.service.safe_rename = AsyncMock(return_value=True)
        if gsheet is not None:
            cog.bot.get_cog.return_value = gsheet
        hunt = make_hunt()
        guild = _guild_with_category()
        cog.service._safe_delete_channel = AsyncMock(return_value=True)
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
            mpdb.commit.side_effect = lambda p: None
            mrdb.commit.side_effect = lambda r: None
            mrdb.get_by_attr.return_value = group
            mhdb.get_by_attr.return_value = hunt
            mpdb.get_minis.return_value = []
            await cog.service.convert_to_type(guild, hunt, puz, "Group", on_target="delete")
        return puz, group, mpdb, guild

    @pytest.mark.asyncio
    async def test_deletes_target_sheet(self, cog):
        gsheet = MagicMock(); gsheet.delete_puzzle_spreadsheet = AsyncMock()
        gsheet.promote_tab_to_group = AsyncMock()
        await self._run(cog, gsheet=gsheet)
        gsheet.delete_puzzle_spreadsheet.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_deletes_target_record_and_clears_target(self, cog):
        _puz, group, mpdb, _guild = await self._run(cog)
        mpdb.delete.assert_called_once_with(7)
        assert group.target_puzzle_id == 0

    @pytest.mark.asyncio
    async def test_deletes_its_channel_and_refreshes_group_pin(self, cog):
        _puz, group, _mpdb, guild = await self._run(cog)
        cog.service._safe_delete_channel.assert_awaited_once_with(guild, 555)
        cog.service.safe_rename.assert_not_awaited()     # no channel turns into the chat
        assert group.chat_channel_id == 0
        cog.service.notifier.refresh_group_info.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_non_group_conversion_does_not_delete_target(self, cog):
        puz = make_puzzle(id=7, is_target=True, channel_id=555)
        group = make_round(id=42, target_puzzle_id=7)
        group.type = "Metapuzzle"
        cog.service.set_source_mode = AsyncMock()
        cog.service.bulk_re_edge = AsyncMock(return_value="x")
        cog.service.notifier = MagicMock(); cog.service.notifier.board_changed = AsyncMock()
        cog.service.notifier.refresh_info = AsyncMock()
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
            mpdb.commit.side_effect = lambda p: None
            mrdb.commit.side_effect = lambda r: None
            mrdb.get_by_attr.return_value = group
            mhdb.get_by_attr.return_value = make_hunt()
            await cog.service.convert_to_type(None, make_hunt(), puz, "Capstone")
        mpdb.delete.assert_not_called()
        assert group.target_puzzle_id == 7


class TestTeardownWithKeptChat:
    """A Group convert with no choice given keeps the old target: demoted to a
    plain 'none' member, never deleted, and its channel is never renamed."""

    @pytest.fixture
    def cog(self):
        return _make_cog_convert()

    async def _run(self, cog, gsheet=None, real_tab_demote=False, raises=None):
        puz = make_puzzle(id=7, is_target=True, channel_id=555, tags=[42, 8])
        puz.google_page_id = 1234
        puz.add_edge(42, "target")
        puz.add_edge(8, "feeds")
        group = make_round(id=42, name="Alpha", target_puzzle_id=7, category_id=999)
        group.type = "Metapuzzle"
        cog.service.set_source_mode = AsyncMock()
        cog.service.bulk_re_edge = AsyncMock(return_value="flipped 2 feeds → none")
        cog.service.notifier = MagicMock()
        cog.service.notifier.board_changed = AsyncMock()
        cog.service.notifier.refresh_info = AsyncMock()
        cog.service.notifier.refresh_group_info = AsyncMock()
        cog.service.safe_rename = AsyncMock(return_value=True)
        cog.service._safe_delete_channel = AsyncMock(return_value=True)
        cog.service._refresh_host_target_glyphs = AsyncMock()
        cog.service._refresh_channel_glyph = AsyncMock()
        seen = {}
        committed_targets = []  # group.target_puzzle_id at each group commit
        seen["committed_targets"] = committed_targets

        async def _demote(hunt, p):
            # DB-first: the group's target is cleared and committed before any
            # Sheets step runs.
            seen["committed_targets_at_demote"] = list(committed_targets)
        if not real_tab_demote:
            cog.service._demote_tab_if_promoted = AsyncMock(side_effect=_demote)
        if gsheet is not None:
            cog.bot.get_cog.return_value = gsheet
        hunt = make_hunt()
        guild = MagicMock()
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
            mpdb.commit.side_effect = lambda p: None
            mrdb.commit.side_effect = lambda r: committed_targets.append(r.target_puzzle_id)
            mrdb.get_by_attr.return_value = group
            mhdb.get_by_attr.return_value = hunt
            if raises is None:
                await cog.service.convert_to_type(guild, hunt, puz, "Group")
            else:
                with pytest.raises(raises):
                    await cog.service.convert_to_type(guild, hunt, puz, "Group")
        return puz, group, mpdb, mrdb, guild, seen

    @pytest.mark.asyncio
    async def test_tab_demote_failure_still_refreshes_group_pin_and_saves(self, cog):
        """The tab demote is the only Sheets step. If it raises, the kept chat's
        group welcome has already been refreshed and the DB state is saved."""
        gsheet = MagicMock()
        gsheet.delete_puzzle_spreadsheet = AsyncMock()
        gsheet.demote_tab_to_puzzle = AsyncMock(side_effect=RuntimeError("sheets down"))
        cog.service._has_contribution_table = AsyncMock(return_value=True)
        puz, group, mpdb, _mcl, _guild, seen = await self._run(
            cog, gsheet=gsheet, real_tab_demote=True, raises=RuntimeError)
        gsheet.demote_tab_to_puzzle.assert_awaited_once()
        cog.service.notifier.refresh_group_info.assert_awaited_once()
        assert seen["committed_targets"][-1] == 0  # the cleared target was saved
        assert puz.is_target is False
        mpdb.commit.assert_any_call(puz)
        gsheet.delete_puzzle_spreadsheet.assert_not_awaited()
        mpdb.delete.assert_not_called()

    @pytest.mark.asyncio
    async def test_a_sheets_failure_in_the_tab_demote_is_a_saved_change(self, cog):
        """Google refusing the tab demote is reported like any other stale sheet:
        the board is pushed and the steps after it still run."""
        gsheet = MagicMock()
        gsheet.demote_tab_to_puzzle = AsyncMock(
            side_effect=HttpError(MagicMock(status=503), b"down"))
        cog.service._has_contribution_table = AsyncMock(return_value=True)
        with pytest.raises(SheetRefreshError) as caught:
            await self._run(cog, gsheet=gsheet, real_tab_demote=True)
        assert caught.value.stale_target_tab_ids == [7]
        assert caught.value.old_target_deletion is None
        cog.service.notifier.board_changed.assert_awaited_once()
        cog.service.set_source_mode.assert_awaited_once()
        assert cog.service._refresh_channel_glyph.await_count == 2

    @pytest.mark.asyncio
    async def test_teardown_with_kept_chat_demotes_not_deletes(self, cog):
        gsheet = MagicMock(); gsheet.delete_puzzle_spreadsheet = AsyncMock()
        puz, group, mpdb, mrdb, _guild, _seen = await self._run(cog, gsheet=gsheet)
        gsheet.delete_puzzle_spreadsheet.assert_not_awaited()
        mpdb.delete.assert_not_called()
        cog.service.safe_rename.assert_not_awaited()
        assert puz.is_target is False
        mpdb.tag_puzzle_with_edge.assert_any_call(7, 42, "none")
        mpdb.delete_tag_edge.assert_called_once_with(7, 42, "target")
        assert puz.edges_for(42) == {"none"}
        assert group.target_puzzle_id == 0
        # Nothing about the chat decides it, and nothing touches the chat.
        cog.service._safe_delete_channel.assert_not_awaited()
        mrdb.set_chat_channel.assert_not_called()

    @pytest.mark.asyncio
    async def test_kept_chat_demote_is_db_first_and_refreshes_welcomes(self, cog):
        puz, group, _mpdb, _mcl, guild, seen = await self._run(cog)
        # The cleared target (0) was committed before the Sheets demote ran.
        assert seen["committed_targets_at_demote"][-1] == 0
        cog.service._demote_tab_if_promoted.assert_awaited_once()
        cog.service.notifier.refresh_group_info.assert_awaited_once()
        # The old target still exists, so its own pin is re-rendered.
        assert any(c.args[2] is puz for c in cog.service.notifier.refresh_info.await_args_list)
        # Its other host (group 8) lost a sub-target: re-glyphed, this group not.
        host_ids = [gid for c in cog.service._refresh_host_target_glyphs.await_args_list
                    for gid in c.args[2]]
        assert 8 in host_ids and 42 not in host_ids


class TestConvertTagGroupType:
    @pytest.fixture
    def cog(self):
        return _make_cog_convert()

    @pytest.mark.asyncio
    async def test_targeted_group_delegates_to_convert_to_type(self, cog):
        target = make_puzzle(id=7, is_target=True)
        group = make_round(id=42, target_puzzle_id=7)
        cog.service.convert_to_type = AsyncMock(return_value=(group, "ok"))
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb:
            mpdb.get_by_attr.return_value = target
            g, summary = await cog.service.convert_tag_group_type(None, make_hunt(), group, "Group")
        cog.service.convert_to_type.assert_awaited_once()
        assert cog.service.convert_to_type.await_args.args[3] == "Group"
        assert cog.service.convert_to_type.await_args.kwargs == {"on_target": "keep"}
        assert summary == "ok"

    @pytest.mark.asyncio
    async def test_bare_group_to_metapuzzle_creates_meta(self, cog):
        group = make_round(id=42, name="Bag", target_puzzle_id=0, category_id=999)
        group.type, group.chat_channel_id = "Group", 321
        new_meta = make_puzzle(id=99, is_target=True)
        cog.service.create_puzzle = AsyncMock(return_value=new_meta)
        cog.service.set_source_mode = AsyncMock()
        cog.service.bulk_re_edge = AsyncMock(return_value="flipped 3 none → feeds")
        cog.service._safe_delete_channel = AsyncMock(return_value=True)
        cog.service.safe_rename = AsyncMock(return_value=True)
        cog.service.notifier = MagicMock()
        cog.service.notifier.board_changed = AsyncMock()
        cog.service.notifier.refresh_group_info = AsyncMock()
        guild = MagicMock()
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.category_layout"):
            mpdb.commit.side_effect = lambda p: None
            mrdb.commit.side_effect = lambda r: None
            g, summary = await cog.service.convert_tag_group_type(guild, make_hunt(), group, "Metapuzzle")
        cog.service.create_puzzle.assert_awaited_once()
        # The chat is neither renamed, deleted nor handed to the meta.
        cog.service.safe_rename.assert_not_awaited()
        cog.service._safe_delete_channel.assert_not_awaited()
        mrdb.set_chat_channel.assert_not_called()
        assert group.chat_channel_id == 321 != new_meta.channel_id
        assert group.target_puzzle_id == 99
        assert group.type == "Metapuzzle"

    @pytest.mark.asyncio
    async def test_bare_group_promote_never_retires_a_channel_homes_chat(self, cog):
        # A group with no category lives in its chat: a fresh meta channel
        # elsewhere must not delete it, and it stays recorded as the chat.
        group = make_round(id=42, name="Bag", target_puzzle_id=0, category_id=321)
        group.type, group.chat_channel_id = "Group", 321
        cog.service.create_puzzle = AsyncMock(
            return_value=make_puzzle(id=99, is_target=True, channel_id=111))
        cog.service.set_source_mode = AsyncMock()
        cog.service.bulk_re_edge = AsyncMock(return_value="")
        cog.service._safe_delete_channel = AsyncMock(return_value=True)
        cog.service.safe_rename = AsyncMock(return_value=True)
        cog.service.notifier = MagicMock()
        cog.service.notifier.board_changed = AsyncMock()
        cog.service.notifier.refresh_group_info = AsyncMock()
        with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.category_layout") as mcl, \
             patch("bot.core.puzzle_service.group_chat") as mgc:
            mcl.primary_category.return_value = None
            mgc.channel.return_value = MagicMock(id=321)
            await cog.service.convert_tag_group_type(
                MagicMock(), make_hunt(), group, "Metapuzzle")
        cog.service._safe_delete_channel.assert_not_awaited()
        mrdb.set_chat_channel.assert_not_called()
        assert group.chat_channel_id == 321

    @pytest.mark.asyncio
    async def test_bare_group_to_group_is_noop(self, cog):
        group = make_round(id=42, target_puzzle_id=0)
        group.type = "Group"
        _g, summary = await cog.service.convert_tag_group_type(None, make_hunt(), group, "Group")
        assert "already" in summary.lower()


class TestConvertToPuzzleSplitRound:
    """Demoting the meta of a SPLIT round deletes the tag_group row, and the
    join rows mapping its '— solved'/'(N)' categories FK-cascade off it — the
    Discord footprint must be handled BEFORE the row delete (same ordering fix
    as delete_round/delete_hunt), relocating member channels out and tearing
    the categories down instead of leaving N untracked orphan categories."""

    @pytest.mark.asyncio
    async def test_split_round_relocates_members_and_tears_down_before_row_delete(self):
        from bot.core.puzzle_service import PuzzleService

        bot = MagicMock(); bot.get_cog.return_value = None
        svc = PuzzleService(bot)
        svc.safe_rename = AsyncMock()
        guild = MagicMock(categories=[])
        hunt = make_hunt(id=10, category_id=500)
        meta = make_puzzle(id=1, is_target=True, channel_id=901, tags=[5])
        feeder = make_puzzle(id=2, channel_id=902, tags=[5])
        group = make_round(id=5, category_id=100, target_puzzle_id=1)

        meta_ch = MagicMock(id=901); meta_ch.category_id = 100
        feeder_ch = MagicMock(id=902); feeder_ch.category_id = 101
        guild.get_channel = MagicMock(
            side_effect=lambda cid: {901: meta_ch, 902: feeder_ch}.get(cid))

        order = []
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as tgdb, \
             patch("bot.core.puzzle_service.TagGroupCategoryDb"), \
             patch("bot.core.puzzle_service.category_layout.is_split",
                   return_value=True), \
             patch("bot.core.puzzle_service.category_layout.group_categories",
                   return_value=[MagicMock(category_id=100),
                                 MagicMock(category_id=101)]), \
             patch("bot.core.puzzle_service.category_layout.delete_group_categories",
                   AsyncMock(side_effect=lambda *a, **k: order.append("teardown") or True)
                   ) as teardown, \
             patch.object(svc, "_relocate_kept_puzzle",
                          AsyncMock(return_value=True)) as reloc:
            tgdb.get_by_attr.return_value = group
            tgdb.delete = MagicMock(side_effect=lambda gid: order.append("row_delete"))
            pdb.get_all_from_tag_group.return_value = [meta, feeder]

            await svc.convert_to_puzzle(guild, hunt, meta)

        assert reloc.await_count == 2                 # the meta's channel + the feeder's
        teardown.assert_awaited_once()
        assert order == ["teardown", "row_delete"]    # categories before the FK cascade

    @pytest.mark.asyncio
    async def test_single_round_demote_leaves_category_alone(self):
        """Legacy (unsplit) rounds keep today's behaviour: the category and all
        channels stay physically in place; only the row is deleted."""
        from bot.core.puzzle_service import PuzzleService

        bot = MagicMock(); bot.get_cog.return_value = None
        svc = PuzzleService(bot)
        svc.safe_rename = AsyncMock()
        hunt = make_hunt(id=10, category_id=500)
        meta = make_puzzle(id=1, is_target=True, channel_id=901, tags=[5])
        group = make_round(id=5, category_id=100, target_puzzle_id=1)

        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as tgdb, \
             patch("bot.core.puzzle_service.TagGroupCategoryDb"), \
             patch("bot.core.puzzle_service.category_layout.is_split",
                   return_value=False), \
             patch("bot.core.puzzle_service.category_layout.delete_group_categories",
                   AsyncMock()) as teardown, \
             patch.object(svc, "_relocate_kept_puzzle", AsyncMock()) as reloc:
            tgdb.get_by_attr.return_value = group
            pdb.get_all_from_tag_group.return_value = [meta]

            await svc.convert_to_puzzle(MagicMock(), hunt, meta)

        reloc.assert_not_awaited()
        teardown.assert_not_awaited()
        tgdb.delete.assert_called_once_with(5)


class TestConvertBangGuards:
    """!convert_to_capstone / !convert_to_runaround accept a REGULAR puzzle
    (promoted in place by convert_to_type, like !convert_to_meta) and solved
    puzzles; the meta -> capstone path is unchanged."""

    def _cog_with(self, puzzle):
        cog = _make_cog_convert()
        cog.get_puzzle = MagicMock(return_value=puzzle)
        cog.get_hunt = MagicMock(return_value=make_hunt())
        cog.set_tag_group = MagicMock()
        cog.set_channel_type = MagicMock()
        cog.info = AsyncMock()
        cog.service = MagicMock()
        cog.service.convert_to_type = AsyncMock(
            return_value=(make_round(id=42, group_code="CAP123"), "ok"))
        cog.service.refresh_matching_tab_safe = AsyncMock()
        ctx = MagicMock()
        ctx.send = AsyncMock()
        ctx.channel.send = AsyncMock()
        return cog, ctx

    @staticmethod
    def _db(puzzle):
        """The convert re-reads the puzzle under its lock; serve this one rather
        than whatever row the real test DB happens to hold (CI's is empty)."""
        pdb = MagicMock()
        pdb.get_by_attr.return_value = puzzle
        return patch("bot.cogs.puzzles.PuzzleJsonDb", pdb)

    @pytest.mark.asyncio
    async def test_capstone_allows_regular_puzzle(self):
        puz = make_puzzle(id=7, channel_id=555, is_target=False)
        cog, ctx = self._cog_with(puz)
        with self._db(puz):
            await cog.convert_to_capstone.callback(cog, ctx)
        cog.service.convert_to_type.assert_awaited_once()
        assert cog.service.convert_to_type.call_args.args[-1] == "Capstone"

    @pytest.mark.asyncio
    async def test_runaround_allows_regular_puzzle(self):
        puz = make_puzzle(id=7, channel_id=555, is_target=False)
        cog, ctx = self._cog_with(puz)
        with self._db(puz):
            await cog.convert_to_runaround.callback(cog, ctx)
        cog.service.convert_to_type.assert_awaited_once()
        assert cog.service.convert_to_type.call_args.args[-1] == "Runaround"

    @pytest.mark.asyncio
    async def test_capstone_allows_solved_puzzle(self):
        puz = make_puzzle(id=7, channel_id=555, is_target=False, solved=True)
        cog, ctx = self._cog_with(puz)
        with self._db(puz):
            await cog.convert_to_capstone.callback(cog, ctx)
        cog.service.convert_to_type.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_capstone_still_works_on_a_meta(self):
        puz = make_puzzle(id=7, channel_id=555, is_target=True)
        cog, ctx = self._cog_with(puz)
        with self._db(puz):
            await cog.convert_to_capstone.callback(cog, ctx)
        cog.service.convert_to_type.assert_awaited_once()


class TestTeardownGroupTargetRefreshesOtherGroups:
    """Converting a targeted group to a bare Group deletes the target puzzle,
    which cascades its tags rows — including any feeds/informs edges to OTHER
    groups (the metameta case). Those groups' contribution tables then carry a
    row for a puzzle that no longer exists until some unrelated refresh clears
    it. delete_round and delete_puzzle both refresh the other groups; this path
    did not."""

    @pytest.mark.asyncio
    async def test_other_fed_groups_are_refreshed(self):
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(MagicMock())
        hunt = make_hunt()
        group = make_round(id=10, name="Inner")
        group.target_puzzle_id = 1
        target = make_puzzle(id=1, name="Inner", is_target=True)
        # The target feeds its own group (10) AND an outer metameta (20).
        target.tags = [10, 20]

        outer = make_round(id=20, name="Outer")
        svc.refresh_targets = AsyncMock(return_value=[])
        svc.safe_rename = AsyncMock()
        svc.notifier = MagicMock()
        svc.notifier.refresh_group_info = AsyncMock()
        svc.notifier.board_changed = AsyncMock()
        svc.set_source_mode = AsyncMock()
        svc._refresh_host_target_glyphs = AsyncMock()
        svc._safe_delete_channel = AsyncMock(return_value=True)

        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
             patch.object(svc, "_gsheet_cog", return_value=None):
            rdb.get_by_attr.side_effect = lambda **kw: (
                outer if kw.get("id") == 20
                else group if kw.get("id") == 10 or kw.get("target_puzzle_id") == 1
                else None)
            pdb.get_minis.return_value = []
            await svc.convert_to_type(
                _guild_with_category(group.category_id), hunt, target, "Group",
                on_target="delete")
            pdb.delete.assert_called_once_with(1)

        # The last refresh is the delete's own.
        refreshed = svc.refresh_targets.await_args.args[1]
        ids = [g.id for g in refreshed if g is not None]
        assert 20 in ids, "the outer metameta was never told its feeder vanished"
        assert 10 not in ids, "the group being torn down must not be refreshed"


# --------------------------------------------------------------------------
# M7: a Sheets failure during the edge flip must not abort the conversion
# --------------------------------------------------------------------------

class TestConvertSurvivesEdgeFlipSheetFailure:
    """`bulk_re_edge` used to end in its own `refresh_target`, whose raw Sheets
    error propagated out of `convert_to_type` BEFORE the Group teardown and
    `set_source_mode` ran — leaving a half-converted group that "Rebuild" could
    not finish (M7). The conversion's single render now happens at the end, once
    every durable mutation is committed."""

    @pytest.fixture
    def cog(self):
        return _make_cog_convert()

    async def _run_group_teardown(self, cog):
        from googleapiclient.errors import HttpError

        puz = make_puzzle(id=7, name="Alpha", is_target=True, channel_id=555)
        group = make_round(id=42, name="Alpha", target_puzzle_id=7, category_id=999)
        group.type = "Metapuzzle"
        # The real bulk_re_edge runs; only the sheet render fails. (A group with
        # no target has nothing to render, so its refresh can't.)
        def render(_hunt, tag_group):
            if tag_group.target_puzzle_id:
                raise HttpError(MagicMock(status=500), b"boom")
        cog.service.refresh_target = AsyncMock(side_effect=render)
        cog.service.set_source_mode = AsyncMock()
        cog.service.notifier = MagicMock()
        cog.service.notifier.board_changed = AsyncMock()
        cog.service.notifier.refresh_info = AsyncMock()
        cog.service.notifier.refresh_group_info = AsyncMock()
        cog.service.safe_rename = AsyncMock(return_value=True)
        hunt = make_hunt()
        guild = _guild_with_category()
        cog.service._safe_delete_channel = AsyncMock(return_value=True)
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
            mpdb.commit.side_effect = lambda p: None
            # A member is required: bulk_re_edge short-circuits on an empty
            # group and never reaches the sheet render at all.
            member = make_puzzle(id=8)
            member.tag_edges = {42: {"feeds"}}
            mpdb.get_all_from_tag_group.return_value = [member]
            mrdb.commit.side_effect = lambda r: None
            mrdb.get_by_attr.return_value = group
            mhdb.get_by_attr.return_value = hunt
            mpdb.get_minis.return_value = []
            await cog.service.convert_to_type(guild, hunt, puz, "Group", on_target="delete")
        return puz, group, mpdb

    @pytest.mark.asyncio
    async def test_teardown_still_runs(self, cog):
        _puz, group, mpdb = await self._run_group_teardown(cog)
        mpdb.delete.assert_called_once_with(7)
        assert group.target_puzzle_id == 0

    @pytest.mark.asyncio
    async def test_source_mode_still_set(self, cog):
        await self._run_group_teardown(cog)
        cog.service.set_source_mode.assert_awaited_once()
        assert _mode_passed(cog.service.set_source_mode) == \
            __import__("bot.core.puzzle_service", fromlist=["TYPE_DEFAULTS"]) \
            .TYPE_DEFAULTS["Group"]["default_source_mode"]


class TestConvertRefreshesPinAndHostGlyphs:
    """A conversion changes what the channel IS, so its pinned welcome must be
    re-rendered for the new kind — and it changes whether the puzzle's HOST groups
    are metametas, so their target channels' glyphs go stale too.

    The bang edge re-renders its own pin via `self.info(ctx, update=True)`, but the
    web convert routes have no equivalent; putting it in the service covers both.
    Nothing at all refreshed a host's glyph before this."""

    @pytest.fixture
    def cog(self):
        return _make_cog_convert()

    def _prepare(self, cog):
        cog.service.set_source_mode = AsyncMock()
        cog.service.bulk_re_edge = AsyncMock(return_value="flipped 0 → feeds")
        cog.service.notifier = MagicMock()
        cog.service.notifier.board_changed = AsyncMock()
        cog.service.notifier.refresh_info = AsyncMock()
        cog.service.notifier.refresh_group_info = AsyncMock()
        cog.service.notifier.refresh_info = AsyncMock()
        # Spy on the glyph refresh: the wiring under test is WHICH puzzles get
        # re-glyphed, not the rename itself (covered by tests/test_glyph_service.py).
        cog.service._refresh_channel_glyph = AsyncMock()

    @staticmethod
    def _dbs(host_group, host_target, own_group=None):
        """TagGroupJsonDb/PuzzleJsonDb stubs discriminating by lookup keyword:
        target_puzzle_id -> the puzzle's own group (None = bare, promote in place),
        id -> the host group / the host's target puzzle."""
        def tag_group_by_attr(**kw):
            if "target_puzzle_id" in kw:
                return own_group
            if kw.get("id") == host_group.id:
                return host_group
            return None

        def puzzle_by_attr(**kw):
            if kw.get("id") == host_target.id:
                return host_target
            return None

        return tag_group_by_attr, puzzle_by_attr

    async def _promote(self, cog, *, host_type="Metapuzzle"):
        """Promote a bare puzzle that is a member of one host group."""
        puz = make_puzzle(id=7, channel_id=555, tags=[10])
        host = make_round(id=10, name="Round One", target_puzzle_id=99, category_id=888)
        host.type = host_type
        host_target = make_puzzle(id=99, name="Round One - meta", channel_id=777,
                                  is_target=True, tags=[10])
        self._prepare(cog)
        hunt = make_hunt()
        guild = MagicMock()
        tg_by_attr, pz_by_attr = self._dbs(host, host_target)
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
            mpdb.commit.side_effect = lambda p: None
            mpdb.get_by_attr.side_effect = pz_by_attr
            mrdb.commit.side_effect = lambda r: None
            mrdb.get_by_attr.side_effect = tg_by_attr
            mrdb.generate_uid.return_value = "GCODE1"
            mhdb.get_by_attr.return_value = hunt
            tag_group, _summary = await cog.service.convert_to_type(
                guild, hunt, puz, "Metapuzzle")
        return puz, host_target, tag_group, guild, hunt

    @pytest.mark.asyncio
    async def test_promote_in_place_refreshes_pinned_info(self, cog):
        puz, _host_target, _tg, guild, hunt = await self._promote(cog)
        cog.service.notifier.refresh_info.assert_awaited_once_with(guild, hunt, puz)

    @pytest.mark.asyncio
    async def test_promote_in_place_reglyphs_the_host_target(self, cog):
        """The host now has a member that is another group's target, so it reads as
        a metameta and its own target channel must be re-glyphed. Two puzzles get
        re-glyphed and it matters WHICH: the converted puzzle and the host's target."""
        puz, host_target, _tg, _guild, _hunt = await self._promote(cog)
        reglyphed = [call.args[2] for call in cog.service._refresh_channel_glyph.await_args_list]
        assert reglyphed == [puz, host_target]

    @pytest.mark.asyncio
    async def test_host_with_no_target_is_skipped(self, cog):
        """A bare-Group host has no target puzzle to re-glyph — only the converted
        puzzle is touched, and no lookup crashes on target_puzzle_id 0."""
        puz = make_puzzle(id=7, channel_id=555, tags=[10])
        host = make_round(id=10, target_puzzle_id=0)
        host.type = "Group"
        self._prepare(cog)
        hunt = make_hunt()
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
            mpdb.commit.side_effect = lambda p: None
            mpdb.get_by_attr.return_value = None
            mrdb.commit.side_effect = lambda r: None
            mrdb.get_by_attr.side_effect = lambda **kw: (
                None if "target_puzzle_id" in kw else host)
            mrdb.generate_uid.return_value = "GCODE1"
            mhdb.get_by_attr.return_value = hunt
            await cog.service.convert_to_type(MagicMock(), hunt, puz, "Metapuzzle")
        reglyphed = [c.args[2] for c in cog.service._refresh_channel_glyph.await_args_list]
        assert reglyphed == [puz]

    @pytest.mark.asyncio
    async def test_teardown_refreshes_host_glyph_but_not_the_deleted_pin(self, cog):
        """Converting a meta to a bare Group deletes its target puzzle: the host
        stops being a metameta (re-glyph it), but there is no puzzle left to
        re-render a pinned welcome for."""
        puz = make_puzzle(id=7, name="Alpha", is_target=True, channel_id=555, tags=[10, 42])
        own = make_round(id=42, name="Alpha", target_puzzle_id=7, category_id=999)
        own.type = "Metapuzzle"
        host = make_round(id=10, name="Round One", target_puzzle_id=99, category_id=888)
        host.type = "Metapuzzle"
        host_target = make_puzzle(id=99, channel_id=777, is_target=True, tags=[10])
        self._prepare(cog)
        cog.service.safe_rename = AsyncMock(return_value=True)
        hunt = make_hunt()
        guild = _guild_with_category()
        cog.service._safe_delete_channel = AsyncMock(return_value=True)
        tg_by_attr, pz_by_attr = self._dbs(host, host_target, own_group=own)
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
            mpdb.commit.side_effect = lambda p: None
            mpdb.get_by_attr.side_effect = pz_by_attr
            mrdb.commit.side_effect = lambda r: None
            mrdb.get_by_attr.side_effect = tg_by_attr
            mhdb.get_by_attr.return_value = hunt
            mpdb.get_minis.return_value = []
            await cog.service.convert_to_type(guild, hunt, puz, "Group", on_target="delete")
        cog.service.notifier.refresh_info.assert_not_awaited()
        reglyphed = [c.args[2] for c in cog.service._refresh_channel_glyph.await_args_list]
        assert reglyphed and all(p is host_target for p in reglyphed)

    @pytest.mark.asyncio
    async def test_demote_refreshes_pin_and_host_glyph(self, cog):
        """convert_to_puzzle (the !convert_to_puzzle / web demote) is the inverse:
        the channel becomes a plain puzzle again and the host stops being a
        metameta."""
        puz = make_puzzle(id=7, is_target=True, channel_id=555, tags=[10, 42])
        own = make_round(id=42, target_puzzle_id=7, category_id=999)
        own.type = "Metapuzzle"
        host = make_round(id=10, target_puzzle_id=99, category_id=888)
        host.type = "Metapuzzle"
        host_target = make_puzzle(id=99, channel_id=777, is_target=True, tags=[10])
        self._prepare(cog)
        cog.service.feeders_orphaned_by_convert = MagicMock(return_value=[])
        hunt = make_hunt()
        guild = MagicMock()
        tg_by_attr, pz_by_attr = self._dbs(host, host_target, own_group=own)
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.category_layout") as mcl:
            mpdb.commit.side_effect = lambda p: None
            mpdb.get_by_attr.side_effect = pz_by_attr
            mrdb.get_by_attr.side_effect = tg_by_attr
            mcl.is_split.return_value = False
            await cog.service.convert_to_puzzle(guild, hunt, puz)
        cog.service.notifier.refresh_info.assert_awaited_once_with(guild, hunt, puz)
        reglyphed = [c.args[2] for c in cog.service._refresh_channel_glyph.await_args_list]
        assert reglyphed == [puz, host_target]

    @pytest.mark.asyncio
    async def test_retype_reglyphs_own_target_once_not_twice(self, cog):
        """An already-grouped retype: the puzzle is a member of its OWN group as
        well as its host, so the host sweep must skip its own group — otherwise the
        converted puzzle is renamed twice, burning the strict rename bucket."""
        puz = make_puzzle(id=7, name="Alpha", is_target=True, channel_id=555, tags=[10, 42])
        own = make_round(id=42, name="Alpha", target_puzzle_id=7, category_id=999)
        own.type = "Metapuzzle"
        host = make_round(id=10, name="Round One", target_puzzle_id=99, category_id=888)
        host.type = "Metapuzzle"
        host_target = make_puzzle(id=99, channel_id=777, is_target=True, tags=[10])
        self._prepare(cog)
        hunt = make_hunt()

        def tag_group_by_attr(**kw):
            if "target_puzzle_id" in kw:
                return own
            return {10: host, 42: own}.get(kw.get("id"))

        def puzzle_by_attr(**kw):
            return {99: host_target, 7: puz}.get(kw.get("id"))

        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
             patch("bot.core.puzzle_service.HuntJsonDb") as mhdb:
            mpdb.commit.side_effect = lambda p: None
            mpdb.get_by_attr.side_effect = puzzle_by_attr
            mrdb.commit.side_effect = lambda r: None
            mrdb.get_by_attr.side_effect = tag_group_by_attr
            mhdb.get_by_attr.return_value = hunt
            await cog.service.convert_to_type(MagicMock(), hunt, puz, "Capstone")
        reglyphed = [c.args[2] for c in cog.service._refresh_channel_glyph.await_args_list]
        assert reglyphed == [puz, host_target]


class TestConvertToPuzzleDemoteGuard:
    """M16 (sibling of remove_minimeta's guard): convert_to_puzzle demoted the
    tab unconditionally.

    convert_to_type commits ``is_target=True`` BEFORE promote_tab_to_group, so a
    Sheets failure there leaves a targeted puzzle whose tab was never promoted —
    no contribution columns, no Table of ours. Demoting that tab deletes columns
    A-D of an ordinary puzzle tab (the solver grid), with no undo. Demote only
    when the bot's own contribution Table is actually on the tab.
    """

    @staticmethod
    def _svc_with_tables(tables):
        from bot.core.puzzle_service import PuzzleService
        bot = MagicMock()
        bot.get_cog.return_value = None
        svc = PuzzleService(bot)
        svc.safe_rename = AsyncMock()
        svc._refresh_channel_glyph = AsyncMock()
        svc._refresh_host_target_glyphs = AsyncMock()
        svc.notifier = MagicMock()
        svc.notifier.refresh_info = AsyncMock()
        svc.notifier.board_changed = AsyncMock()
        svc.feeders_orphaned_by_convert = MagicMock(return_value=[])
        gsheet = MagicMock()
        gsheet.get_spreadsheet_id.return_value = "SS"
        sheet = {"properties": {"sheetId": 77}}
        if tables is not None:
            sheet["tables"] = tables
        gsheet.sheet_list = AsyncMock(return_value={"sheets": [sheet]})
        gsheet.demote_tab_to_puzzle = AsyncMock()
        # A Table under another name is judged by the cog's real rule (is it
        # the bot's, renamed?), over a tab whose cells read back empty.
        from bot.cogs.puzzles_gsheet import GoogleSheets
        real = GoogleSheets.__new__(GoogleSheets)
        real._values_get = AsyncMock(return_value={})
        real.batch_update = AsyncMock()
        gsheet._find_own_table = real._find_own_table
        svc._gsheet_cog = MagicMock(return_value=gsheet)
        return svc, gsheet

    async def _run(self, svc, meta):
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as tgdb:
            pdb.commit.side_effect = lambda p: None
            tgdb.get_by_attr.return_value = None   # group already gone
            await svc.convert_to_puzzle(None, make_hunt(), meta)

    @pytest.mark.asyncio
    async def test_demotes_when_our_contribution_table_is_present(self):
        meta = make_puzzle(id=1, is_target=True, channel_id=901, tags=[])
        meta.google_page_id = 77
        svc, gsheet = self._svc_with_tables(
            [{"tableId": "t", "name": "Contributions 77"}])
        await self._run(svc, meta)
        gsheet.demote_tab_to_puzzle.assert_awaited_once_with(meta)
        assert not meta.is_target

    @pytest.mark.asyncio
    async def test_refuses_to_demote_a_tab_holding_only_a_solver_table(self):
        meta = make_puzzle(id=1, is_target=True, channel_id=901, tags=[])
        meta.google_page_id = 77
        svc, gsheet = self._svc_with_tables([{"tableId": "x", "name": "Table5"}])
        await self._run(svc, meta)
        gsheet.demote_tab_to_puzzle.assert_not_awaited()
        # The DB demotion still stands — only the destructive sheet edit is skipped.
        assert not meta.is_target

    @pytest.mark.asyncio
    async def test_refuses_to_demote_a_tab_that_was_never_promoted(self):
        # convert_to_type's promote_tab_to_group failed: is_target committed,
        # tab untouched, no Table at all.
        meta = make_puzzle(id=1, is_target=True, channel_id=901, tags=[])
        meta.google_page_id = 77
        svc, gsheet = self._svc_with_tables(None)
        await self._run(svc, meta)
        gsheet.demote_tab_to_puzzle.assert_not_awaited()
        assert not meta.is_target


class TestPromoteRecoversAHalfDonePromote:
    """Group -> Metapuzzle makes the meta, then records it as the group's
    target. A failure between the two leaves a meta the group doesn't point
    at; asking again must finish with THAT meta, not make a second."""

    def _run(self, members):
        from bot.core.puzzle_service import PuzzleService
        from tests.conftest import make_puzzle, make_round
        service = PuzzleService(MagicMock())
        service.create_puzzle = AsyncMock(return_value=make_puzzle(id=500, name="G"))
        service.set_source_mode = AsyncMock()
        service.bulk_re_edge = AsyncMock(return_value="ok")
        group = make_round(id=5, name="G")
        puzzles = []
        for pid, edge in members:
            p = make_puzzle(id=pid, name=f"P{pid}")
            p.tag_edges = {5: {edge}}
            puzzles.append(p)
        return service, group, puzzles

    @pytest.mark.asyncio
    async def test_the_meta_left_by_a_failed_promote_is_reused(self):
        service, group, puzzles = self._run([(41, "none"), (42, "target"), (43, "none")])
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
                patch("bot.core.puzzle_service.TagGroupJsonDb"):
            pdb.get_all_from_tag_group.return_value = puzzles
            await service._promote_group_to_target(None, MagicMock(), group, "Metapuzzle")
        service.create_puzzle.assert_not_awaited()
        assert group.target_puzzle_id == 42

    @pytest.mark.asyncio
    async def test_a_group_with_no_leftover_meta_gets_a_new_one(self):
        service, group, puzzles = self._run([(41, "none"), (43, "feeds")])
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
                patch("bot.core.puzzle_service.TagGroupJsonDb"):
            pdb.get_all_from_tag_group.return_value = puzzles
            await service._promote_group_to_target(None, MagicMock(), group, "Metapuzzle")
        service.create_puzzle.assert_awaited_once()
        assert group.target_puzzle_id == 500
        # A bare Group gained a target: existing feeders get placed (A4).
        assert service.bulk_re_edge.await_args.kwargs.get("gained_target") is True

    @pytest.mark.asyncio
    async def test_reusing_a_member_with_its_own_channel_keeps_the_chat(self):
        # G1: make_group_target can die after writing the chosen member's
        # `target` edge but before recording it (step 5). That member is an
        # ordinary puzzle with its OWN channel; the retry reuses it, and must
        # neither rename the group's general chat to the target's name nor
        # delete it (and its history) as a "leftover".
        service, group, puzzles = self._run([(41, "none"), (42, "target")])
        puzzles[1].channel_id = 444
        service.safe_rename = AsyncMock(return_value=True)
        service._safe_delete_channel = AsyncMock(return_value=True)
        service.notifier = MagicMock()
        service.notifier.refresh_info = AsyncMock()
        service.notifier.refresh_group_info = AsyncMock()
        guild = MagicMock(categories=[])
        chat = MagicMock(); chat.id = 321; chat.name = "g"; chat.mention = "<#321>"
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
                patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
                patch("bot.core.puzzle_service.HuntJsonDb"), \
                patch("bot.core.puzzle_service.group_chat") as mgc:
            pdb.get_all_from_tag_group.return_value = puzzles
            mgc.channel.return_value = chat
            await service._promote_group_to_target(guild, MagicMock(), group, "Metapuzzle")
        service.create_puzzle.assert_not_awaited()
        service._safe_delete_channel.assert_not_awaited()
        service.safe_rename.assert_not_awaited()
        assert puzzles[1].channel_id == 444
        assert group.target_puzzle_id == 42
        rdb.set_chat_channel.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("leftover", [True, False])
    async def test_typed_targetless_group_keeps_its_members_tags(self, leftover):
        # G2 (group-chat path): a Capstone left targetless by a failed swap,
        # promoted again as a Capstone (!convert_to_capstone / !make_target in
        # its chat, or the dashboard's change-type), keeps every member's tag
        # and its source_mode: only the target is recorded and rendered.
        members = [(41, "informs"), (42, "target")] if leftover else [(41, "informs")]
        service, group, puzzles = self._run(members)
        group.type = "Capstone"
        service.refresh_target = AsyncMock()
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
                patch("bot.core.puzzle_service.TagGroupJsonDb"), \
                patch("bot.core.puzzle_service.HuntJsonDb"):
            pdb.get_all_from_tag_group.return_value = puzzles
            await service._promote_group_to_target(None, MagicMock(), group, "Capstone")
        assert group.type == "Capstone"
        service.bulk_re_edge.assert_not_awaited()
        service.set_source_mode.assert_not_awaited()
        service.refresh_target.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_typed_targetless_group_given_a_new_type_re_edges(self):
        service, group, puzzles = self._run([(41, "informs"), (42, "target")])
        group.type = "Capstone"
        service.refresh_target = AsyncMock()
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
                patch("bot.core.puzzle_service.TagGroupJsonDb"), \
                patch("bot.core.puzzle_service.HuntJsonDb"):
            pdb.get_all_from_tag_group.return_value = puzzles
            await service._promote_group_to_target(None, MagicMock(), group, "Metapuzzle")
        assert group.type == "Metapuzzle"
        assert _new_edge_passed(service.bulk_re_edge) == "feeds"
        service.set_source_mode.assert_awaited_once()


# --------------------------------------------------------------------------
# Plain Group -> targeted, for real: the target gets a channel of its own and
# the group's chat is left alone (user, 2026-12-31).
# --------------------------------------------------------------------------

class _PlumGuild(_FakeGuild):
    """Plum, a plain group with its own category: a chat, two puzzles and the
    divider."""

    def __init__(self):
        super().__init__()
        category = self._clone("Plum")
        for name in ("plum-general", "ash", "birch", SOLVE_DIVIDER):
            self._create(name, category=category)
        self.chat = self.named("plum-general")
        self.chat.reset_mock()
        self.create_text_channel.reset_mock()
        self._state = MagicMock()
        self._state.http.bulk_channel_update = AsyncMock(side_effect=self._bulk)

    async def _bulk(self, _guild_id, payload, *, reason=None):
        for entry in payload:
            next(c for c in self.made if c.id == entry["id"]).position = entry["position"]

    id = 1

    def get_channel(self, channel_id):
        return next((c for c in self.made if c.id == channel_id), None)

    get_channel_or_thread = get_channel


async def _promote_plum(guild, new_type="Metapuzzle", *, stored_chat=True, welcome=None):
    """convert_tag_group_type on Plum over *guild*, through the real create_puzzle.
    Returns (group, service, DAOs, error)."""
    svc, gsheet = _service_with_sheets()
    group = make_round(id=5, name="Plum", target_puzzle_id=0, category_id=guild.category.id)
    group.type = "Group"
    group.chat_channel_id = guild.chat.id if stored_chat else 0
    svc.notifier = MagicMock(welcome=welcome or AsyncMock(), board_changed=AsyncMock(),
                             refresh_group_info=AsyncMock(), refresh_info=AsyncMock())
    svc.bulk_re_edge = AsyncMock(return_value="2 members")
    svc.set_source_mode = AsyncMock()
    svc._group_gained_target = AsyncMock()
    saved = []
    ids = {guild.named(n).id: False for n in ("ash", "birch")}
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.group_chat.TagGroupJsonDb") as chat_db, \
         patch("bot.core.puzzle_service.TagGroupCategoryDb") as cdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        cdb.get_for_group.return_value = []
        rdb.get_by_attr.return_value = None
        rdb.commit.side_effect = lambda g: saved.append((g.type, g.target_puzzle_id))
        pdb.commit.side_effect = lambda p: setattr(p, "id", 77)
        pdb.get_all_from_hunt.return_value = []
        pdb.get_all_from_tag_group.return_value = []
        pdb.get_solved_by_channel_ids.side_effect = lambda wanted: {
            cid: False for cid in wanted
            if cid in ids or (guild.get_channel(cid).name.endswith("🧩-plum"))}
        error = None
        try:
            await svc.convert_tag_group_type(guild, _svc_hunt(), group, new_type)
        except Exception as exc:  # noqa: BLE001 -- the test asserts on it
            error = exc
    return SimpleNamespace(group=group, svc=svc, gsheet=gsheet, saved=saved, error=error,
                           pdb=pdb, stored=(rdb.set_chat_channel, chat_db.set_chat_channel))


def _assert_plums_chat_untouched(guild, run, chat_id):
    guild.chat.edit.assert_not_awaited()
    guild.chat.delete.assert_not_awaited()
    assert guild.chat.name == "plum-general"
    assert run.group.chat_channel_id == chat_id
    for write in run.stored:
        write.assert_not_called()


@pytest.mark.parametrize("new_type", ["Metapuzzle", "Capstone", "Runaround"])
async def test_a_plain_groups_new_target_gets_its_own_channel_under_the_chat(new_type):
    guild = _PlumGuild()
    run = await _promote_plum(guild, new_type)
    assert run.error is None
    guild.create_text_channel.assert_awaited_once()
    names = guild.names()
    assert names[0] == "plum-general" and names[2:] == ["ash", "birch", SOLVE_DIVIDER]
    made = guild.named(names[1])
    welcome = run.svc.notifier.welcome.await_args.kwargs
    assert welcome["channel"] is made and welcome["puzzle"].channel_id == made.id
    assert run.saved[-1] == (new_type, 77)
    _assert_plums_chat_untouched(guild, run, guild.chat.id)
    # The welcome pinned in the chat now names the target.
    run.svc.notifier.refresh_group_info.assert_awaited()


async def test_a_plain_group_with_no_stored_chat_still_changes_type():
    """Deleted by hand, or not adopted yet: !reconcile makes the chat, not this."""
    guild = _PlumGuild()
    run = await _promote_plum(guild, stored_chat=False)
    assert run.error is None and run.saved[-1] == ("Metapuzzle", 77)
    guild.create_text_channel.assert_awaited_once()      # the target's, no chat
    _assert_plums_chat_untouched(guild, run, 0)


@pytest.mark.parametrize("fails", ["create", "welcome"])
async def test_a_failed_target_channel_leaves_the_plain_group_as_it_was(fails):
    guild = _PlumGuild()
    boom = discord.HTTPException(MagicMock(), "boom")
    if fails == "create":
        guild.create_text_channel.side_effect = boom
    run = await _promote_plum(
        guild, welcome=AsyncMock(side_effect=boom) if fails == "welcome" else None)
    assert run.error is boom
    assert (run.group.type, run.group.target_puzzle_id) == ("Group", 0)
    assert run.saved == []                                  # never written as a Metapuzzle
    assert guild.names() == ["plum-general", "ash", "birch", SOLVE_DIVIDER]
    run.gsheet.delete_puzzle_spreadsheet.assert_awaited_once()
    run.pdb.delete.assert_called_once_with(77)
    run.svc.bulk_re_edge.assert_not_awaited()
    _assert_plums_chat_untouched(guild, run, guild.chat.id)


@pytest.mark.asyncio
@pytest.mark.parametrize("row_left", [True, False])
async def test_the_old_target_is_deleted_only_when_its_own_row_is_gone(row_left):
    """delete_puzzle takes the minis first: a refresh that fails there is raised
    with the parent still in place, and is no word of the parent's deletion."""
    svc = _make_cog_convert().service
    old = make_puzzle(id=7, name="Plum")
    error = SheetRefreshError(failed_group_ids=[9])
    error.channel_deleted = True             # the mini's channel
    svc.delete_puzzle = AsyncMock(side_effect=error)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        pdb.get_by_attr.return_value = old if row_left else None
        deletion, all_gone, sheet_error = await svc._delete_old_target(
            MagicMock(), make_hunt(), old)
    assert deletion.deleted is all_gone is not row_left
    assert sheet_error is error              # the stale sheet is told either way


@pytest.mark.asyncio
@pytest.mark.parametrize("posts, used", [
    ([42], True), ([99], False), (discord.Forbidden(MagicMock(status=403), "no access"), True),
    (None, False)], ids=["used", "unused", "unreadable", "channel gone"])
async def test_target_chat_used(posts, used):
    """*posts*: who posted (99 is the bot), the error reading gives, or None when
    the channel is gone: with nothing there, nothing is lost."""
    svc = _make_cog_convert().service
    svc.bot.user.id = 99

    async def history(limit=None):
        if isinstance(posts, Exception):
            raise posts
        for n, author in enumerate(posts):
            yield MagicMock(id=n, author=MagicMock(id=author))
    channel = None if posts is None else MagicMock(id=555, history=history)
    guild = MagicMock()
    guild.get_channel.side_effect = {555: channel}.get
    assert await svc.target_chat_used(guild, make_puzzle(id=7, channel_id=555)) is used
    if used and posts == [42]:       # the command that asks is not a post
        assert await svc.target_chat_used(
            guild, make_puzzle(id=7, channel_id=555), ignore_message_id=0) is False


@pytest.mark.asyncio
async def test_target_chat_used_with_no_channel_recorded():
    guild = MagicMock()
    assert await _make_cog_convert().service.target_chat_used(
        guild, make_puzzle(id=7, channel_id=0)) is False
    guild.get_channel.assert_not_called()
