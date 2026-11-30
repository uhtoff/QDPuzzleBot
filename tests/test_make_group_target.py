"""PuzzleService.make_group_target: make an existing member a group's target.

Promote (a bare Group gains a target) and swap (the target moves to another
member; the old target is fully demoted, kept as a member, removed, or, only
when the organiser explicitly chooses "delete", deleted through delete_puzzle).
Otherwise the feature rescues game state, so nothing is deleted: no puzzle row,
no sheet, no channel, and the group's general chat stays where it is.

Pattern follows tests/test_convert_service.py: a real Puzzles cog's service with
the DB modules and category_layout patched, and the Sheets/Discord edges stubbed.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from googleapiclient.errors import HttpError

from bot.core.errors import SheetRefreshError
from tests.conftest import make_hunt, make_puzzle, make_round
from tests.test_convert_service import _make_cog_convert

GROUP_ID = 42
OLD_ID = 7
NEW_ID = 5


def _service():
    svc = _make_cog_convert().service
    svc.set_source_mode = AsyncMock()
    svc.refresh_target = AsyncMock()
    svc.bulk_re_edge = AsyncMock(return_value="flipped 2 feeds → informs")
    svc.notifier = MagicMock()
    svc.notifier.board_changed = AsyncMock()
    svc.notifier.refresh_info = AsyncMock()
    svc.notifier.refresh_group_info = AsyncMock()
    svc._refresh_channel_glyph = AsyncMock()
    svc._refresh_host_target_glyphs = AsyncMock()
    svc._demote_tab_if_promoted = AsyncMock()
    svc.create_puzzle = AsyncMock()
    svc.safe_rename = AsyncMock(return_value=True)
    svc._safe_delete_channel = AsyncMock(return_value=True)
    svc.refresh_targets = AsyncMock(return_value=[])
    return svc


def _new_member(edge="informs", **kw):
    """The chosen puzzle: a member of the group (edge *edge*) that also feeds
    group 8."""
    p = make_puzzle(id=NEW_ID, name="Late Meta", channel_id=444, tags=[GROUP_ID, 8], **kw)
    p.add_edge(GROUP_ID, edge)
    p.add_edge(8, "feeds")
    return p


def _old_target():
    """The group's current target, which also feeds group 9."""
    p = make_puzzle(id=OLD_ID, name="Old Meta", is_target=True, channel_id=555,
                    tags=[GROUP_ID, 9])
    p.add_edge(GROUP_ID, "target")
    p.add_edge(9, "feeds")
    return p


def _group(type_="Capstone", target_puzzle_id=OLD_ID):
    g = make_round(id=GROUP_ID, name="Alpha", target_puzzle_id=target_puzzle_id)
    g.type = type_
    return g


async def _run(svc, group, puzzle, old=None, *, other_targets=None, raises=None,
               solved_by_channel=None, commit_log=None, channels=None, extra_groups=None,
               owned_rows=(), primary=True, **kwargs):
    """Drive make_group_target with the DBs patched. *other_targets* maps a
    puzzle id to the group it is the target of (for target_elsewhere). Returns
    a dict of the patched mocks plus recorded commits."""
    hunt = make_hunt()
    guild = MagicMock()
    category = MagicMock()
    category.text_channels = [MagicMock(id=444), MagicMock(id=555), MagicMock(id=321)]
    chat = MagicMock(); chat.id = 321
    group_commits = []  # (target_puzzle_id, type) at each group commit
    puzzles = {p.id: p for p in (puzzle, old) if p is not None}
    targets = {GROUP_ID: group, **(extra_groups or {})}
    if channels is not None:
        # {channel_id: channel}: what guild.get_channel finds.
        guild.get_channel.side_effect = lambda cid: channels.get(cid)
    owners = dict(other_targets or {})
    if group.target_puzzle_id:
        owners[group.target_puzzle_id] = group

    def tag_group_by_attr(**kw):
        if "target_puzzle_id" in kw:
            return owners.get(kw["target_puzzle_id"])
        return targets.get(kw.get("id"))

    with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.HuntJsonDb") as mhdb, \
         patch("bot.core.puzzle_service.category_layout") as mcl, \
         patch("bot.core.puzzle_service.TagGroupCategoryDb") as mtgc, \
         patch("bot.core.puzzle_service.HuntCategoryDb") as mhc:
        mtgc.get_for_group.return_value = [MagicMock(category_id=cid) for cid in owned_rows]
        mcl.move_channel_to_owner = AsyncMock(return_value=True)
        mpdb.commit.side_effect = lambda p: None
        mpdb.get_by_attr.side_effect = lambda **kw: puzzles.get(kw.get("id"))
        mpdb.get_children.return_value = []
        mpdb.get_all_from_tag_group.return_value = list(puzzles.values())
        mpdb.get_solved_by_channel_ids.side_effect = lambda ids: (
            solved_by_channel if solved_by_channel is not None
            else {cid: False for cid in ids if cid in (444, 555)})
        def _group_commit(r):
            group_commits.append((r.target_puzzle_id, r.type))
            if commit_log is not None:
                commit_log.append((r.target_puzzle_id, r.category_id))

        mrdb.commit.side_effect = _group_commit
        mrdb.get_by_attr.side_effect = tag_group_by_attr
        mhdb.get_by_attr.return_value = hunt
        mcl.primary_category.return_value = category if primary else None
        mcl.group_chat_channel.return_value = chat
        mcl.tidy_category = AsyncMock(return_value=1)
        result = None
        if raises is None:
            result = await svc.make_group_target(guild, hunt, group, puzzle, **kwargs)
        else:
            with pytest.raises(raises) as excinfo:
                await svc.make_group_target(guild, hunt, group, puzzle, **kwargs)
            result = excinfo
    return {"result": result, "hunt": hunt, "mpdb": mpdb, "mrdb": mrdb, "mcl": mcl, "guild": guild,
            "mtgc": mtgc, "mhc": mhc,
            "category": category, "chat": chat, "group_commits": group_commits}


def _assert_nothing_changed(svc, r):
    r["mpdb"].commit.assert_not_called()
    r["mpdb"].tag_puzzle_with_edge.assert_not_called()
    r["mpdb"].delete_tag_edge.assert_not_called()
    r["mrdb"].commit.assert_not_called()
    svc.notifier.board_changed.assert_not_awaited()


class TestRefusals:
    @pytest.mark.asyncio
    async def test_not_member(self):
        svc = _service()
        stranger = make_puzzle(id=NEW_ID, tags=[8])
        stranger.add_edge(8, "feeds")
        r = await _run(svc, _group(), stranger, _old_target(), raises=RuntimeError)
        assert str(r["result"].value) == "not_member"
        _assert_nothing_changed(svc, r)

    @pytest.mark.asyncio
    async def test_already_target(self):
        svc = _service()
        old = _old_target()
        r = await _run(svc, _group(), old, old, raises=RuntimeError)
        assert str(r["result"].value) == "already_target"

    @pytest.mark.asyncio
    async def test_target_elsewhere(self):
        svc = _service()
        new = _new_member()
        other = make_round(id=8, target_puzzle_id=NEW_ID)
        r = await _run(svc, _group(), new, _old_target(), other_targets={NEW_ID: other},
                       raises=RuntimeError)
        assert str(r["result"].value) == "target_elsewhere"
        _assert_nothing_changed(svc, r)

    @pytest.mark.asyncio
    async def test_is_mini(self):
        svc = _service()
        r = await _run(svc, _group(), _new_member(parent_puzzle_id=3), _old_target(),
                       raises=RuntimeError)
        assert str(r["result"].value) == "is_mini"
        _assert_nothing_changed(svc, r)

    @pytest.mark.asyncio
    async def test_is_minimeta(self):
        svc = _service()
        r = await _run(svc, _group(), _new_member(puzzle_type="Minimeta"), _old_target(),
                       raises=RuntimeError)
        assert str(r["result"].value) == "is_minimeta"
        _assert_nothing_changed(svc, r)

    @pytest.mark.asyncio
    async def test_is_minimeta_by_children(self):
        # No Minimeta type marker, but it owns minis: still a minimeta.
        svc = _service()
        svc.get_minis = MagicMock(return_value=[make_puzzle(id=99)])
        r = await _run(svc, _group(), _new_member(), _old_target(), raises=RuntimeError)
        assert str(r["result"].value) == "is_minimeta"
        _assert_nothing_changed(svc, r)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("new_type", [None, "Group"])
    async def test_type_needed_on_bare_group(self, new_type):
        svc = _service()
        r = await _run(svc, _group("Group", 0), _new_member("none"), None,
                       raises=RuntimeError, new_type=new_type)
        assert str(r["result"].value) == "type_needed"
        _assert_nothing_changed(svc, r)

    @pytest.mark.asyncio
    async def test_group_type_on_targeted_group_is_bad_type(self):
        # Dropping the target is !convert_to_group's job, not this action's.
        svc = _service()
        r = await _run(svc, _group(), _new_member(), _old_target(), raises=RuntimeError,
                       new_type="Group")
        assert str(r["result"].value) == "bad_type"
        _assert_nothing_changed(svc, r)

    @pytest.mark.asyncio
    async def test_bad_type(self):
        svc = _service()
        r = await _run(svc, _group(), _new_member(), _old_target(), raises=RuntimeError,
                       new_type="Round")
        assert str(r["result"].value) == "bad_type"
        _assert_nothing_changed(svc, r)


class TestPromote:
    @pytest.mark.asyncio
    async def test_promote_bare_group_sets_target_and_type(self):
        svc = _service()
        group = _group("Group", 0)
        new = _new_member("none")
        r = await _run(svc, group, new, None, new_type="Capstone")
        # Never creates a puzzle, never deletes or renames the chat.
        svc.create_puzzle.assert_not_awaited()
        svc._safe_delete_channel.assert_not_awaited()
        svc.safe_rename.assert_not_awaited()
        r["mpdb"].delete.assert_not_called()
        assert group.target_puzzle_id == NEW_ID
        assert group.type == "Capstone"
        assert r["group_commits"][-1] == (NEW_ID, "Capstone")
        assert new.is_target is True
        assert new.edges_for(GROUP_ID) == {"target"}
        r["mpdb"].delete_tag_edge.assert_any_call(NEW_ID, GROUP_ID, "none")
        r["mpdb"].tag_puzzle_with_edge.assert_any_call(NEW_ID, GROUP_ID, "target")
        # Members re-edged to the Capstone default; source mode set last.
        assert svc.bulk_re_edge.await_args.args[1] == "informs"
        # The group gained a target: existing feeders get placed (A4).
        assert svc.bulk_re_edge.await_args.kwargs.get("gained_target") is True
        svc.set_source_mode.assert_awaited_once()
        assert r["result"] == (group, "flipped 2 feeds → informs", None)
        # The chat's welcome now names the target; the new target's own pin too,
        # exactly once (the bang edge no longer refreshes it again, S3).
        svc.notifier.refresh_group_info.assert_awaited()
        assert sum(c.args[2] is new for c in svc.notifier.refresh_info.await_args_list) == 1
        svc.notifier.board_changed.assert_awaited_once()


class TestSwap:
    @pytest.mark.asyncio
    async def test_swap_keep_demotes_old_and_gives_default_edge(self):
        svc = _service()
        group = _group("Capstone")
        old, new = _old_target(), _new_member()
        r = await _run(svc, group, new, old, old_target="keep")
        assert old.is_target is False
        assert old.edges_for(GROUP_ID) == {"informs"}
        r["mpdb"].tag_puzzle_with_edge.assert_any_call(OLD_ID, GROUP_ID, "informs")
        r["mpdb"].delete_tag_edge.assert_any_call(OLD_ID, GROUP_ID, "target")
        svc._demote_tab_if_promoted.assert_awaited_once()
        assert svc._demote_tab_if_promoted.await_args.args[1] is old
        # The group's target was cleared and committed before the new one.
        assert (0, "Capstone") in r["group_commits"]
        assert r["group_commits"].index((0, "Capstone")) < r["group_commits"].index(
            (NEW_ID, "Capstone"))
        assert group.target_puzzle_id == NEW_ID
        assert new.is_target is True and new.edges_for(GROUP_ID) == {"target"}
        # Nothing deleted, no channel renamed by the service itself.
        r["mpdb"].delete.assert_not_called()
        svc._safe_delete_channel.assert_not_awaited()
        svc.safe_rename.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_swap_keep_with_retype_uses_final_type_edge(self):
        svc = _service()
        group = _group("Capstone")
        old, new = _old_target(), _new_member()
        r = await _run(svc, group, new, old, new_type="Metapuzzle")
        assert old.edges_for(GROUP_ID) == {"feeds"}
        assert group.type == "Metapuzzle"
        assert r["group_commits"][-1] == (NEW_ID, "Metapuzzle")
        # A type change in the same action does re-tag the members and reset
        # the source_mode to the new type's defaults.
        svc.bulk_re_edge.assert_awaited_once()
        assert svc.bulk_re_edge.await_args.args[1] == "feeds"
        # A swap: the group had a target, so its feeders' placements stand (A4).
        assert not svc.bulk_re_edge.await_args.kwargs.get("gained_target")
        svc.set_source_mode.assert_awaited_once_with(r["hunt"], group, "round")
        svc.refresh_target.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_swap_without_retype_keeps_members_tags(self):
        # Amendment 2026-11-29: a swap moves only the target. A member the
        # organiser hand-tagged 'informs' in a Metapuzzle group keeps that tag;
        # no bulk re-tag, no source_mode reset, but the roll-up is re-rendered
        # for the new target.
        svc = _service()
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        other = make_puzzle(id=11, name="Hand Tagged", tags=[GROUP_ID])
        other.add_edge(GROUP_ID, "informs")
        r = await _run(svc, group, new, old, old_target="keep")
        assert group.target_puzzle_id == NEW_ID and group.type == "Metapuzzle"
        assert other.edges_for(GROUP_ID) == {"informs"}
        for c in (r["mpdb"].tag_puzzle_with_edge.call_args_list
                  + r["mpdb"].delete_tag_edge.call_args_list):
            assert c.args[0] != 11, c
        svc.bulk_re_edge.assert_not_awaited()
        svc.set_source_mode.assert_not_awaited()
        svc.refresh_target.assert_awaited_once_with(r["hunt"], group)
        # The old target is newly a member: it still gets the default edge.
        assert old.edges_for(GROUP_ID) == {"feeds"}
        assert r["result"][1] == ""

    @pytest.mark.asyncio
    async def test_swap_render_http_error_surfaces_after_db(self):
        # The plain swap's one render fails with a raw Sheets error: every DB
        # step has run, then it surfaces as SheetRefreshError naming the group.
        svc = _service()
        resp = MagicMock(); resp.status = 500
        http_error = HttpError(resp, b"down")
        svc.refresh_target = AsyncMock(side_effect=http_error)
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        r = await _run(svc, group, new, old, raises=SheetRefreshError)
        assert r["result"].value.__cause__ is http_error
        assert r["result"].value.failed_group_ids == [GROUP_ID]
        assert group.target_puzzle_id == NEW_ID
        assert r["group_commits"][-1] == (NEW_ID, "Metapuzzle")
        r["mcl"].tidy_category.assert_awaited_once()
        svc.notifier.board_changed.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_swap_remove_untags_old(self):
        svc = _service()
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        r = await _run(svc, group, new, old, old_target="remove")
        r["mpdb"].delete_tag.assert_called_once_with(OLD_ID, GROUP_ID)
        assert GROUP_ID not in old.tags
        assert old.edges_for(GROUP_ID) == set()
        assert old.is_target is False
        # Its other membership is untouched.
        assert old.edges_for(9) == {"feeds"}
        r["mpdb"].delete.assert_not_called()
        assert group.target_puzzle_id == NEW_ID

    @pytest.mark.asyncio
    async def test_make_target_already_target_is_noop(self):
        svc = _service()
        group = _group("Metapuzzle")
        old = _old_target()
        r = await _run(svc, group, old, old, raises=RuntimeError)
        assert str(r["result"].value) == "already_target"
        _assert_nothing_changed(svc, r)
        assert old.is_target is True and old.edges_for(GROUP_ID) == {"target"}
        assert group.target_puzzle_id == OLD_ID
        svc._demote_tab_if_promoted.assert_not_awaited()
        r["mcl"].tidy_category.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_make_target_sheet_failure_leaves_swap_saved(self):
        # The old target's untag re-renders a host sheet and that fails: every
        # DB step after it still runs, then SheetRefreshError is raised.
        svc = _service()
        svc.refresh_targets = AsyncMock(return_value=[GROUP_ID])
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        r = await _run(svc, group, new, old, old_target="remove", raises=SheetRefreshError)
        assert group.target_puzzle_id == NEW_ID
        assert r["group_commits"][-1] == (NEW_ID, "Metapuzzle")
        assert new.is_target is True and new.edges_for(GROUP_ID) == {"target"}
        assert old.is_target is False and GROUP_ID not in old.tags
        # A plain swap (no retype) renders the roll-up without a source_mode reset.
        svc.refresh_target.assert_awaited_once_with(r["hunt"], group)
        svc.set_source_mode.assert_not_awaited()
        r["mcl"].tidy_category.assert_awaited_once()
        # SheetRefreshError still pushes the board (the change is saved).
        svc.notifier.board_changed.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_make_target_tab_demote_http_error_raised_after_db(self):
        # A raw Sheets error is deferred past every DB step, then surfaced as a
        # SheetRefreshError ("saved, stale sheet") chaining it, so the
        # committed change is still pushed to the board.
        svc = _service()
        resp = MagicMock(); resp.status = 500
        http_error = HttpError(resp, b"down")
        svc._demote_tab_if_promoted = AsyncMock(side_effect=http_error)
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        r = await _run(svc, group, new, old, raises=SheetRefreshError)
        assert r["result"].value.__cause__ is http_error
        # The OLD target's tab is the stale one, and !rebuild (which renders
        # only current targets) cannot fix it: it is named apart, and the
        # group, whose own sheet rendered, is not offered a rebuild.
        assert r["result"].value.stale_target_tab_ids == [OLD_ID]
        assert r["result"].value.failed_group_ids == []
        assert "rebuild to retry" not in str(r["result"].value)
        svc.notifier.board_changed.assert_awaited_once()
        assert group.target_puzzle_id == NEW_ID
        assert new.is_target is True
        assert old.edges_for(GROUP_ID) == {"feeds"}
        svc.refresh_target.assert_awaited_once()
        svc.notifier.refresh_group_info.assert_awaited()
        r["mcl"].tidy_category.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_make_target_tab_promote_http_error_names_the_group_for_rebuild(self):
        # The NEW target's tab promote failed: !rebuild's render re-promotes a
        # tableless target tab (_ensure_contribution_table), so the group is
        # named and "rebuild to retry" is the right advice.
        svc = _service()
        resp = MagicMock(); resp.status = 500
        http_error = HttpError(resp, b"down")
        gsheet = MagicMock()
        gsheet.promote_tab_to_group = AsyncMock(side_effect=http_error)
        svc.bot.get_cog.return_value = gsheet
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        r = await _run(svc, group, new, old, raises=SheetRefreshError)
        err = r["result"].value
        assert err.__cause__ is http_error
        assert err.failed_group_ids == [GROUP_ID]
        assert err.stale_target_tab_ids == []
        assert "rebuild to retry" in str(err)
        assert group.target_puzzle_id == NEW_ID and new.is_target is True

    @pytest.mark.asyncio
    async def test_make_target_keeps_other_group_edges_and_reglyphs_hosts(self):
        svc = _service()
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        r = await _run(svc, group, new, old)
        # Each puzzle's membership of its other host survives, in the DB too.
        assert new.edges_for(8) == {"feeds"}
        assert old.edges_for(9) == {"feeds"}
        for c in r["mpdb"].delete_tag_edge.call_args_list + r["mpdb"].delete_tag.call_args_list:
            assert c.args[1] not in (8, 9), c
        host_ids = {gid for c in svc._refresh_host_target_glyphs.await_args_list
                    for gid in c.args[2]}
        assert {8, 9} <= host_ids
        assert GROUP_ID not in host_ids
        glyphed = [c.args[2] for c in svc._refresh_channel_glyph.await_args_list]
        assert any(p is new for p in glyphed) and any(p is old for p in glyphed)
        pinned = [c.args[2] for c in svc.notifier.refresh_info.await_args_list]
        assert any(p is new for p in pinned) and any(p is old for p in pinned)

    @pytest.mark.asyncio
    async def test_swap_tidies_with_new_target_pinned(self):
        svc = _service()
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        solved = {444: False, 555: True}
        r = await _run(svc, group, new, old, solved_by_channel=solved)
        r["mcl"].primary_category.assert_called_with(r["guild"], group)
        r["mcl"].tidy_category.assert_awaited_once_with(
            r["guild"], r["category"], {444, 555}, {555}, 444)

    @pytest.mark.asyncio
    async def test_tidy_failure_is_best_effort(self):
        svc = _service()
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        with patch("bot.core.puzzle_service.logger") as mlog:
            hunt = make_hunt()
            guild = MagicMock()
            with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
                 patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
                 patch("bot.core.puzzle_service.HuntJsonDb") as mhdb, \
                 patch("bot.core.puzzle_service.category_layout") as mcl:
                mpdb.get_by_attr.side_effect = lambda **kw: {5: new, 7: old}.get(kw.get("id"))
                mpdb.get_children.return_value = []
                mrdb.get_by_attr.side_effect = lambda **kw: (
                    group if kw.get("target_puzzle_id") == OLD_ID or kw.get("id") == GROUP_ID
                    else None)
                mhdb.get_by_attr.return_value = hunt
                mcl.primary_category.side_effect = RuntimeError("discord down")
                g, _summary, _deletion = await svc.make_group_target(guild, hunt, group, new)
        assert g is group and group.target_puzzle_id == NEW_ID
        mlog.warning.assert_called()


class TestSwapDelete:
    """old_target="delete" (amendment 2026-11-29): the old target is demoted
    out of the group, then deleted through delete_puzzle, only after the new
    target is saved."""

    @pytest.mark.asyncio
    async def test_delete_calls_delete_puzzle_after_target_cleared(self):
        svc = _service()
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        seen = {}

        async def fake_delete(guild, hunt, puzzle):
            seen.update(puzzle=puzzle, is_target=puzzle.is_target,
                        group_target=group.target_puzzle_id, tags=list(puzzle.tags),
                        new_is_target=new.is_target)

        svc.delete_puzzle = AsyncMock(side_effect=fake_delete)
        r = await _run(svc, group, new, old, old_target="delete")
        svc.delete_puzzle.assert_awaited_once()
        assert svc.delete_puzzle.await_args.args[0] is r["guild"]
        assert svc.delete_puzzle.await_args.args[1] is r["hunt"]
        assert seen["puzzle"] is old
        # Not a target any more (delete_puzzle refuses one), out of this group,
        # and the new target already recorded and committed.
        assert seen["is_target"] is False
        assert seen["group_target"] == NEW_ID and seen["new_is_target"] is True
        assert (NEW_ID, "Metapuzzle") in r["group_commits"]
        assert GROUP_ID not in seen["tags"]
        # Its other groups are left for delete_puzzle (the seam) to refresh.
        assert 9 in seen["tags"]
        r["mpdb"].delete_tag.assert_any_call(OLD_ID, GROUP_ID)
        # No tab demote: the tab goes with the puzzle.
        svc._demote_tab_if_promoted.assert_not_awaited()
        # A plain swap still keeps the members' tags.
        svc.bulk_re_edge.assert_not_awaited()
        r["mcl"].tidy_category.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_new_target_saved_even_if_delete_fails(self):
        # A non-Sheets failure of the delete does not fail the committed swap:
        # the result comes back, the board is pushed, and the deletion is
        # reported as not done, with how to retry.
        svc = _service()
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        svc.delete_puzzle = AsyncMock(side_effect=RuntimeError("discord down"))
        r = await _run(svc, group, new, old, old_target="delete")
        g, _summary, deletion = r["result"]
        assert g is group
        assert deletion.deleted is False
        # Where it failed is unknown, so the note does not claim it is a
        # loose puzzle (its tab, glyph and pin were never demoted).
        assert deletion.note == (
            "Old Meta could not be fully deleted. If its channel is still there, "
            "run `!delete_puzzle` in it to retry; until then its sheet tab, channel "
            "name and pinned message may still show it as a target.")
        svc.notifier.board_changed.assert_awaited_once()
        assert group.target_puzzle_id == NEW_ID
        assert r["group_commits"][-1] == (NEW_ID, "Metapuzzle")
        assert new.is_target is True and new.edges_for(GROUP_ID) == {"target"}
        svc.refresh_target.assert_awaited_once_with(r["hunt"], group)
        # The later steps still ran before the error was raised.
        pinned = [c.args[2] for c in svc.notifier.refresh_info.await_args_list]
        assert any(p is new for p in pinned)
        r["mcl"].tidy_category.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_delete_sheet_refresh_error_is_folded_in(self):
        # delete_puzzle's parent-meta refresh failed: the deletion is committed,
        # so it is reported with the other deferred Sheets failures.
        svc = _service()
        svc.refresh_targets = AsyncMock(return_value=[GROUP_ID])  # the untag's render too
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        svc.delete_puzzle = AsyncMock(side_effect=SheetRefreshError(failed_group_ids=[9]))
        r = await _run(svc, group, new, old, old_target="delete", raises=SheetRefreshError)
        assert set(r["result"].value.failed_group_ids) == {GROUP_ID, 9}
        # The delete itself committed: the error says so for the edges.
        assert r["result"].value.old_target_deletion == (True, "Old Meta was deleted.")
        assert group.target_puzzle_id == NEW_ID
        svc.notifier.board_changed.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_delete_http_error_reports_not_deleted(self):
        # The old target's sheet delete failed before its record went: the
        # puzzle survives. That is reported as a failed delete (with how to
        # retry), not as a stale meta tab of a working puzzle.
        svc = _service()
        resp = MagicMock(); resp.status = 500
        svc.delete_puzzle = AsyncMock(side_effect=HttpError(resp, b"down"))
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        r = await _run(svc, group, new, old, old_target="delete")
        _g, _summary, deletion = r["result"]
        assert deletion.deleted is False
        # The survivor left the group, but its tab, glyph and pin were skipped
        # for the delete: the note says so rather than "a loose puzzle".
        assert deletion.note == (
            "Old Meta could not be deleted (its sheet delete failed). It has left the "
            "group, but its sheet tab, channel name and pinned message still show it "
            "as a target — run `!delete_puzzle` in its channel to retry.")
        svc.notifier.board_changed.assert_awaited_once()
        assert group.target_puzzle_id == NEW_ID

    @pytest.mark.asyncio
    async def test_delete_with_a_failed_channel_delete_says_the_channel_may_remain(self):
        # delete_puzzle committed but its channel delete was swallowed: the
        # record went, so it counts as deleted, but "was deleted" alone is untrue.
        svc = _service()
        svc.delete_puzzle = AsyncMock(return_value=False)
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        r = await _run(svc, group, new, old, old_target="delete")
        assert r["result"][2] == (
            True, "Old Meta was deleted, but its Discord channel could not be — "
                  "delete the channel by hand.")

    @pytest.mark.asyncio
    async def test_delete_sheet_refresh_error_with_a_failed_channel_delete(self):
        svc = _service()
        svc.refresh_targets = AsyncMock(return_value=[GROUP_ID])
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        exc = SheetRefreshError(failed_group_ids=[9])
        exc.channel_deleted = False
        svc.delete_puzzle = AsyncMock(side_effect=exc)
        r = await _run(svc, group, new, old, old_target="delete", raises=SheetRefreshError)
        assert r["result"].value.old_target_deletion == (
            True, "Old Meta was deleted, but its Discord channel could not be — "
                  "delete the channel by hand.")

    @pytest.mark.asyncio
    async def test_delete_success_reports_deleted_and_skips_old_glyph_and_pin(self):
        svc = _service()
        svc.delete_puzzle = AsyncMock()
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        r = await _run(svc, group, new, old, old_target="delete")
        assert r["result"][2] == (True, "Old Meta was deleted.")
        # The old target's channel is about to go: no glyph or pin refresh for it.
        assert not any(c.args[2] is old for c in svc._refresh_channel_glyph.await_args_list)
        assert not any(c.args[2] is old for c in svc.notifier.refresh_info.await_args_list)
        # Its hosts' target glyphs are still refreshed.
        host_ids = {gid for c in svc._refresh_host_target_glyphs.await_args_list
                    for gid in c.args[2]}
        assert 9 in host_ids

    @pytest.mark.asyncio
    @pytest.mark.parametrize("old_target", ["keep", "remove"])
    async def test_no_deletion_outcome_without_delete(self, old_target):
        svc = _service()
        group = _group("Metapuzzle")
        r = await _run(svc, group, _new_member("feeds"), _old_target(), old_target=old_target)
        assert r["result"][2] is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("old_target", ["delete", "keep", "remove"])
    async def test_channel_home_group_rehomes_to_new_target(self, old_target):
        # A !convert_to_meta group's home is its target's channel
        # (category_id == old.channel_id). The home moves to the new target's
        # channel, committed before the old one can be deleted.
        svc = _service()
        group = _group("Metapuzzle")
        group.category_id = 555            # the old target's channel_id
        old, new = _old_target(), _new_member("feeds")
        seen = {}
        r_commits = []   # (target_puzzle_id, category_id) at each group commit

        async def fake_delete(guild, hunt, puzzle):
            seen["commits"] = list(r_commits)

        svc.delete_puzzle = AsyncMock(side_effect=fake_delete)
        r = await _run(svc, group, new, old, old_target=old_target, commit_log=r_commits)
        assert group.category_id == 444    # the new target's channel_id
        assert (NEW_ID, 444) in r_commits
        if old_target == "delete":
            assert (NEW_ID, 444) in seen["commits"]
        else:
            svc.delete_puzzle.assert_not_awaited()
        assert r["result"][0] is group

    @pytest.mark.asyncio
    async def test_category_home_group_keeps_its_category(self):
        svc = _service()
        svc.delete_puzzle = AsyncMock()
        group = _group("Metapuzzle")
        home = group.category_id
        assert home not in (444, 555)
        await _run(svc, group, _new_member("feeds"), _old_target(), old_target="delete")
        assert group.category_id == home

    @pytest.mark.asyncio
    @pytest.mark.parametrize("old_target", ["keep", "remove"])
    async def test_keep_and_remove_never_delete(self, old_target):
        svc = _service()
        svc.delete_puzzle = AsyncMock()
        group = _group("Metapuzzle")
        old, new = _old_target(), _new_member("feeds")
        await _run(svc, group, new, old, old_target=old_target)
        svc.delete_puzzle.assert_not_awaited()
        svc._demote_tab_if_promoted.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_unknown_old_target_is_value_error(self):
        svc = _service()
        svc.delete_puzzle = AsyncMock()
        group = _group("Metapuzzle")
        r = await _run(svc, group, _new_member("feeds"), _old_target(),
                       old_target="destroy", raises=ValueError)
        _assert_nothing_changed(svc, r)
        svc.delete_puzzle.assert_not_awaited()


class TestRecoverability:
    @pytest.mark.asyncio
    async def test_retry_after_failed_promote_with_stale_is_target(self):
        # A promote that died after _make_target_in_place left the puzzle with
        # is_target set, its 'target' self-edge and its member edge, but the
        # group never recorded it. No group owns it, so the retry goes through.
        svc = _service()
        group = _group("Group", 0)
        new = _new_member("none", is_target=True)
        new.add_edge(GROUP_ID, "target")
        r = await _run(svc, group, new, None, new_type="Metapuzzle")
        assert group.target_puzzle_id == NEW_ID
        assert new.edges_for(GROUP_ID) == {"target"}
        r["mpdb"].delete_tag_edge.assert_any_call(NEW_ID, GROUP_ID, "none")
        # The self-edge is never deleted.
        assert (NEW_ID, GROUP_ID, "target") not in [
            c.args for c in r["mpdb"].delete_tag_edge.call_args_list]

    @pytest.mark.asyncio
    async def test_target_self_edge_added_before_member_edges_removed(self):
        svc = _service()
        group = _group("Group", 0)
        new = _new_member("none")
        r = await _run(svc, group, new, None, new_type="Metapuzzle")
        calls = [(name, args) for name, args, _kw in r["mpdb"].mock_calls
                 if name in ("tag_puzzle_with_edge", "delete_tag_edge")]
        add_at = calls.index(("tag_puzzle_with_edge", (NEW_ID, GROUP_ID, "target")))
        del_at = calls.index(("delete_tag_edge", (NEW_ID, GROUP_ID, "none")))
        assert add_at < del_at


class TestCheckGroupTarget:
    """The side-effect-free validation the edges run before prompting."""

    def _check(self, svc, group, puzzle, *, owners=None, **kw):
        owners = dict(owners or {})
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb:
            old = _old_target()
            mpdb.get_by_attr.side_effect = lambda **k: old if k.get("id") == OLD_ID else None
            mpdb.get_children.return_value = []
            mrdb.get_by_attr.side_effect = lambda **k: owners.get(k.get("target_puzzle_id"))
            try:
                return svc.check_group_target(group, puzzle, **kw), mpdb, mrdb
            finally:
                mpdb.commit.assert_not_called()
                mpdb.tag_puzzle_with_edge.assert_not_called()
                mpdb.delete_tag_edge.assert_not_called()
                mrdb.commit.assert_not_called()

    def test_minimeta_refused_without_writes(self):
        svc = _service()
        with pytest.raises(RuntimeError, match="is_minimeta"):
            self._check(svc, _group(), _new_member(puzzle_type="Minimeta"))

    def test_other_groups_target_refused(self):
        svc = _service()
        other = make_round(id=8, target_puzzle_id=NEW_ID)
        with pytest.raises(RuntimeError, match="target_elsewhere"):
            self._check(svc, _group(), _new_member(), owners={NEW_ID: other})

    def test_valid_swap_returns_final_type_and_old_target(self):
        svc = _service()
        (final_type, old), _, _ = self._check(svc, _group("Capstone"), _new_member())
        assert final_type == "Capstone" and old.id == OLD_ID

    @pytest.mark.asyncio
    async def test_make_group_target_runs_the_check(self):
        svc = _service()
        svc.check_group_target = MagicMock(side_effect=RuntimeError("is_mini"))
        r = await _run(svc, _group(), _new_member(), _old_target(), raises=RuntimeError)
        assert str(r["result"].value) == "is_mini"
        _assert_nothing_changed(svc, r)


def _channel(cid, category_id):
    ch = MagicMock()
    ch.id = cid
    ch.category_id = category_id
    return ch


HOME = 900      # the group's primary category (make_round's category_id is set below)
SOLVED = 901    # one of its join-table categories
ELSEWHERE = 950


class TestChannelPlacement:
    """2026-11-29 feedback: "remove" moves the old target's channel out of the
    group's categories (as delete_round relocates kept puzzles), and the new
    target's channel moves INTO the group (as !feeds_only moves a feeder)."""

    def _group(self, type_="Metapuzzle"):
        g = _group(type_)
        g.category_id = HOME
        return g

    @pytest.mark.asyncio
    async def test_remove_rehomes_old_targets_channel_to_its_other_group(self):
        svc = _service()
        group = self._group()
        other = make_round(id=9, name="Beta", target_puzzle_id=0)
        other.category_id = 960
        old, new = _old_target(), _new_member("feeds")
        old_ch, new_ch = _channel(555, SOLVED), _channel(444, HOME)
        r = await _run(svc, group, new, old, old_target="remove", owned_rows=(SOLVED,),
                       channels={555: old_ch, 444: new_ch}, extra_groups={9: other})
        calls = r["mcl"].move_channel_to_owner.await_args_list
        assert [c.args for c in calls] == [(r["guild"], other, r["mtgc"], old_ch, False)]

    @pytest.mark.asyncio
    async def test_remove_falls_back_to_the_hunt_general_category(self):
        svc = _service()
        group = self._group()
        old, new = _old_target(), _new_member("feeds")
        old.solved = True
        old_ch, new_ch = _channel(555, HOME), _channel(444, HOME)
        r = await _run(svc, group, new, old, old_target="remove",
                       channels={555: old_ch, 444: new_ch})
        calls = r["mcl"].move_channel_to_owner.await_args_list
        assert [c.args for c in calls] == [(r["guild"], r["hunt"], r["mhc"], old_ch, True)]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("old_target", ["keep", "remove"])
    async def test_old_channel_outside_the_group_or_kept_is_not_moved(self, old_target):
        svc = _service()
        group = self._group()
        old, new = _old_target(), _new_member("feeds")
        old_cat = ELSEWHERE if old_target == "remove" else HOME
        r = await _run(svc, group, new, old, old_target=old_target,
                       channels={555: _channel(555, old_cat), 444: _channel(444, HOME)})
        r["mcl"].move_channel_to_owner.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_relocation_failure_is_best_effort(self):
        svc = _service()
        group = self._group()
        old, new = _old_target(), _new_member("feeds")
        svc._relocate_kept_puzzle = AsyncMock(side_effect=RuntimeError("discord down"))
        r = await _run(svc, group, new, old, old_target="remove",
                       channels={555: _channel(555, HOME), 444: _channel(444, HOME)})
        assert r["result"][0] is group and group.target_puzzle_id == NEW_ID
        r["mcl"].tidy_category.assert_awaited_once()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("solved", [False, True])
    async def test_new_target_outside_the_group_moves_in(self, solved):
        svc = _service()
        group = self._group()
        old, new = _old_target(), _new_member("feeds")
        new.solved = solved
        new_ch = _channel(444, ELSEWHERE)
        r = await _run(svc, group, new, old, old_target="keep",
                       channels={555: _channel(555, HOME), 444: new_ch})
        calls = r["mcl"].move_channel_to_owner.await_args_list
        assert [c.args for c in calls] == [(r["guild"], group, r["mtgc"], new_ch, solved)]

    @pytest.mark.asyncio
    async def test_promote_moves_the_new_target_in_too(self):
        svc = _service()
        group = _group("Group", 0)
        group.category_id = HOME
        new = _new_member("none")
        new_ch = _channel(444, ELSEWHERE)
        r = await _run(svc, group, new, None, new_type="Metapuzzle", channels={444: new_ch})
        calls = r["mcl"].move_channel_to_owner.await_args_list
        assert [c.args for c in calls] == [(r["guild"], group, r["mtgc"], new_ch, False)]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("cat", [HOME, SOLVED])
    async def test_new_target_already_inside_is_not_moved(self, cat):
        svc = _service()
        group = self._group()
        r = await _run(svc, group, _new_member("feeds"), _old_target(), old_target="keep",
                       owned_rows=(SOLVED,),
                       channels={555: _channel(555, HOME), 444: _channel(444, cat)})
        r["mcl"].move_channel_to_owner.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_channel_home_group_does_not_move_the_new_target(self):
        svc = _service()
        group = self._group()
        r = await _run(svc, group, _new_member("feeds"), _old_target(), old_target="keep",
                       primary=False,
                       channels={555: _channel(555, HOME), 444: _channel(444, ELSEWHERE)})
        r["mcl"].move_channel_to_owner.assert_not_awaited()


def _discord_error():
    import discord
    return discord.HTTPException(MagicMock(status=500, reason="x"), "boom")


class TestNonSheetsFailuresAreDeferred:
    """Review 2026-11-29 G2: any failure in a Sheets or Discord step (a
    transport error after gsheets' retries, a discord.HTTPException from a
    rename) must not abort the swap half-way: every DB step still runs, and
    the failure surfaces at the end as a SheetRefreshError ("saved, stale")."""

    @pytest.mark.asyncio
    async def test_timeout_from_make_target_in_place_still_records_the_target(self):
        svc = _service()
        svc._make_target_in_place = AsyncMock(side_effect=TimeoutError())
        group = _group("Capstone")
        r = await _run(svc, group, _new_member(), _old_target(), old_target="keep",
                       raises=SheetRefreshError)
        assert group.target_puzzle_id == NEW_ID
        assert r["group_commits"][-1] == (NEW_ID, "Capstone")
        svc.refresh_target.assert_awaited()          # _attach_target ran (plain swap)
        assert GROUP_ID in r["result"].value.failed_group_ids
        assert isinstance(r["result"].value.__cause__, TimeoutError)
        svc.notifier.board_changed.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_connection_error_from_attach_render_still_runs_the_delete(self):
        svc = _service()
        svc.refresh_target = AsyncMock(side_effect=ConnectionError())
        svc.delete_puzzle = AsyncMock()
        group = _group("Capstone")
        old = _old_target()
        r = await _run(svc, group, _new_member(), old, old_target="delete",
                       raises=SheetRefreshError)
        assert group.target_puzzle_id == NEW_ID
        svc.delete_puzzle.assert_awaited_once()
        assert r["result"].value.old_target_deletion is not None

    @pytest.mark.asyncio
    async def test_discord_error_from_the_glyph_rename_still_runs_the_delete(self):
        svc = _service()
        svc._refresh_channel_glyph = AsyncMock(side_effect=_discord_error())
        svc.delete_puzzle = AsyncMock()
        group = _group("Capstone")
        r = await _run(svc, group, _new_member(), _old_target(), old_target="delete")
        assert group.target_puzzle_id == NEW_ID
        svc.delete_puzzle.assert_awaited_once()
        # The other pins are still refreshed after the failed rename.
        svc.notifier.refresh_group_info.assert_awaited()
        _tg, _summary, deletion = r["result"]
        assert deletion is not None
        r["mcl"].tidy_category.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_discord_error_in_the_old_targets_demote_still_records_the_new(self):
        # A keep swap: the old target's glyph rename (inside its demote) fails
        # before its tab is demoted. The new target is still made and
        # recorded, and the old tab is reported stale.
        svc = _service()
        svc._refresh_channel_glyph = AsyncMock(side_effect=_discord_error())
        group = _group("Capstone")
        old = _old_target()
        r = await _run(svc, group, _new_member(), old, old_target="keep",
                       raises=SheetRefreshError)
        assert old.is_target is False
        assert group.target_puzzle_id == NEW_ID
        assert r["result"].value.stale_target_tab_ids == [OLD_ID]
        r["mcl"].tidy_category.assert_awaited_once()


class TestTypedTargetlessRetry:
    """Review 2026-11-29 G2: after a swap aborted mid-way, the group is typed
    (say Capstone) but has no target. Retrying must keep the stored type and
    the members' tags, not re-tag everyone to a Metapuzzle's feeds."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("new_type", [None, "Capstone"])
    async def test_retry_keeps_type_and_tags(self, new_type):
        svc = _service()
        group = _group("Capstone", 0)
        r = await _run(svc, group, _new_member("informs"), None, new_type=new_type)
        assert group.type == "Capstone"
        assert group.target_puzzle_id == NEW_ID
        svc.bulk_re_edge.assert_not_awaited()
        svc.set_source_mode.assert_not_awaited()
        svc.refresh_target.assert_awaited()
        assert r["group_commits"][-1] == (NEW_ID, "Capstone")

    @pytest.mark.asyncio
    async def test_a_real_type_change_still_re_edges(self):
        svc = _service()
        group = _group("Capstone", 0)
        await _run(svc, group, _new_member("informs"), None, new_type="Metapuzzle")
        assert group.type == "Metapuzzle"
        assert svc.bulk_re_edge.await_args.args[1] == "feeds"
