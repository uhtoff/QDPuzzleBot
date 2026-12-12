"""Stage 2a, task 6: a parent's hidden Minimeta group follows its puzzle (solved,
unsolved, renamed, made for an already-solved parent), a mini takes no second tag
and has no minis of its own, and promoting a member that has minis leaves it with
one group. Surfaces: the bang tag commands and the web retag / add-mini routes."""
import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import (make_cog, make_ctx, make_hunt, make_hunt_ctx, make_puzzle,
                            make_round, make_web_app, start_patches, stop_patches)

TAG_MSG = "A mini can't be tagged into a group."
MINI_MSG = "A mini can't have minis of its own."


def _service():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot)
    svc.notifier = MagicMock()
    svc.notifier.refresh_info = AsyncMock()
    svc.notifier.board_changed = AsyncMock()
    return svc


def _hidden(id_=70, target=5, name="Old", status="active"):
    g = make_round(id=id_, name=name, target_puzzle_id=target, group_code=None)
    g.type = "Minimeta"
    g.status = status
    g.solve_time = None
    return g


# ------------------------------------------------------------ service guards

@pytest.mark.asyncio
async def test_tagging_a_mini_is_refused_and_writes_nothing():
    svc = _service()
    mini = make_puzzle(id=9, mini_of=5)
    group = make_round(id=7, target_puzzle_id=3)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        with pytest.raises(RuntimeError, match="mini_no_tags"):
            await svc.tag_with_edge(mini, group, "feeds")
        pdb.tag_puzzle_with_edge.assert_not_called()


@pytest.mark.asyncio
async def test_tag_edge_only_refuses_a_mini_before_sweeping_other_groups():
    svc = _service()
    mini = make_puzzle(id=9, mini_of=5, tags=[8])
    mini.tag_edges = {8: {"feeds"}}
    group = make_round(id=7, target_puzzle_id=3)
    svc.untag_from = AsyncMock()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        with pytest.raises(RuntimeError, match="mini_no_tags"):
            await svc.tag_edge_only(mini, group, "feeds", guild=None)
        svc.untag_from.assert_not_awaited()
        pdb.tag_puzzle_with_edge.assert_not_called()
        gdb.get_by_attr.assert_not_called()


@pytest.mark.asyncio
async def test_an_ordinary_puzzle_is_tagged_as_before():
    svc = _service()
    puzzle = make_puzzle(id=9)
    group = make_round(id=7, target_puzzle_id=0)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.HuntJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        await svc.tag_with_edge(puzzle, group, "feeds")
        pdb.tag_puzzle_with_edge.assert_called_once_with(9, 7, "feeds")


@pytest.mark.asyncio
async def test_a_mini_cannot_have_minis():
    svc = _service()
    svc.make_minimeta = AsyncMock()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        with pytest.raises(RuntimeError, match="mini_of_a_mini"):
            await svc.create_mini(None, make_hunt(), make_puzzle(id=9, mini_of=5), "X")
        pdb.commit.assert_not_called()
    svc.make_minimeta.assert_not_awaited()


# ----------------------------------------------- hidden group follows parent

@pytest.mark.asyncio
async def test_solve_and_unsolve_carry_the_hidden_group():
    svc = _service()
    svc._refresh_links_to_moved = AsyncMock()
    hunt = make_hunt()
    parent = make_puzzle(id=5, name="Parent")
    parent.additional_sheets = []
    # As every caller does: the puzzle's solve_time is set before _enter_solved.
    parent.solve_time = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.timezone.utc)
    hidden = _hidden()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.SheetsJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_minimeta_group.return_value = hidden
        await svc._enter_solved(None, hunt, parent)
        gdb.get_minimeta_group.assert_called_with(5)
        assert hidden.status == "solved"
        assert isinstance(hidden.solve_time, datetime.datetime)
        assert hidden.solve_time == parent.solve_time
        gdb.commit.assert_called_with(hidden)
        gdb.commit.reset_mock()

        await svc._leave_solved(None, hunt, parent)
        assert hidden.status == "active"
        assert hidden.solve_time is None
        gdb.commit.assert_called_with(hidden)


@pytest.mark.asyncio
async def test_a_parent_solve_stamps_its_hidden_group_with_the_puzzles_solve_time():
    """F2: 079's CHECK compares a hidden group's solve_time with its puzzle's
    exactly, so the group takes the puzzle's, not a later now()."""
    svc = _service()
    svc._refresh_links_to_moved = AsyncMock()
    svc._untag_unused_feeds = AsyncMock(return_value=([], []))
    parent = make_puzzle(id=5, name="Parent")
    parent.additional_sheets = []
    hidden = _hidden()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.SheetsJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_minimeta_group.return_value = hidden
        committed = []
        gdb.commit.side_effect = lambda g: committed.append((g, g.status, g.solve_time))
        await svc.solve(None, make_hunt(), parent, "ANSWER")

    assert isinstance(parent.solve_time, datetime.datetime)
    assert (hidden, "solved", parent.solve_time) in committed


@pytest.mark.asyncio
async def test_an_answer_that_restamps_a_solved_parent_restamps_its_hidden_group():
    """F2: a later answer on a solved parent restamps the puzzle's solve_time;
    the hidden group's follows, committed."""
    svc = _service()
    svc._untag_unused_feeds = AsyncMock(return_value=([], []))
    svc.refresh_targets = AsyncMock(return_value=[])
    t0 = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    hidden = _hidden(status="solved")
    for write in ("add_solution", "change_solution"):
        parent = make_puzzle(id=5, name="Parent", solved=True, status="solved")
        parent.solution = "FIRST"
        parent.solve_time = hidden.solve_time = t0
        with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
            gdb.get_minimeta_group.return_value = hidden
            committed = []
            gdb.commit.side_effect = lambda g: committed.append((g, g.solve_time))
            await getattr(svc, write)(None, make_hunt(), parent, write.upper())

        assert parent.solve_time != t0, write
        assert committed == [(hidden, parent.solve_time)], write


@pytest.mark.asyncio
async def test_a_puzzle_with_no_hidden_group_commits_no_group_on_solve_or_unsolve():
    svc = _service()
    svc._refresh_links_to_moved = AsyncMock()
    parent = make_puzzle(id=5)
    parent.additional_sheets = []
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.SheetsJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_minimeta_group.return_value = None
        await svc._enter_solved(None, make_hunt(), parent)
        await svc._leave_solved(None, make_hunt(), parent)
        gdb.commit.assert_not_called()


def test_a_hidden_group_made_for_a_solved_parent_starts_solved():
    svc = _service()
    when = datetime.datetime(2026, 1, 2, tzinfo=datetime.timezone.utc)
    parent = make_puzzle(id=5, name="Parent", solved=True)
    parent.solve_time = when
    hidden = _hidden()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_by_attr.return_value = None
        gdb.get_minimeta_group.return_value = None
        gdb.create_minimeta_group.return_value = hidden
        group = svc._subpuzzle_group_for(make_hunt(), parent)
        assert group is hidden
        assert (hidden.status, hidden.solve_time) == ("solved", when)
        gdb.commit.assert_called_once_with(hidden)


def test_a_hidden_group_made_for_an_unsolved_parent_is_not_committed():
    svc = _service()
    parent = make_puzzle(id=5, name="Parent", solved=False)
    hidden = _hidden()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_by_attr.return_value = None
        gdb.get_minimeta_group.return_value = None
        gdb.create_minimeta_group.return_value = hidden
        svc._subpuzzle_group_for(make_hunt(), parent)
        gdb.commit.assert_not_called()
        assert hidden.status == "active"


@pytest.mark.asyncio
async def test_rename_carries_the_hidden_groups_name():
    svc = _service()
    parent = make_puzzle(id=5, name="Old", channel_id=0)
    parent.channel_name = None
    hidden = _hidden(name="Old")
    order = []
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_minimeta_group.return_value = hidden
        pdb.commit.side_effect = lambda p: order.append("puzzle")
        gdb.commit.side_effect = lambda g: order.append("group")
        await svc.rename_puzzle(None, make_hunt(), parent, "New")
    assert hidden.name == "New"
    gdb.commit.assert_called_once_with(hidden)
    assert order.index("puzzle") < order.index("group")


@pytest.mark.asyncio
async def test_renaming_a_puzzle_without_a_hidden_group_commits_no_group():
    svc = _service()
    parent = make_puzzle(id=5, name="Old", channel_id=0)
    parent.channel_name = None
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_minimeta_group.return_value = None
        await svc.rename_puzzle(None, make_hunt(), parent, "New")
    gdb.commit.assert_not_called()


@pytest.mark.asyncio
async def test_promote_reusing_a_member_with_minis_leaves_one_group():
    svc = _service()
    group = make_round(id=7, name="G", target_puzzle_id=0)
    group.type = "Group"
    member = make_puzzle(id=5, name="M")
    member.add_edge(7, "target")
    calls = []
    svc._rehome_minis = MagicMock(side_effect=lambda h, p: calls.append(("rehome", p.id)))
    svc._drop_empty_minimeta_group = MagicMock(
        side_effect=lambda pid: calls.append(("drop", pid)))
    svc._attach_target = AsyncMock(return_value="summary")
    hunt = make_hunt()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_all_from_tag_group.return_value = [member]
        gdb.commit.side_effect = lambda g: calls.append(("commit", g.target_puzzle_id))
        member.is_minimeta = True
        await svc._promote_group_to_target(None, hunt, group, "Metapuzzle")
    svc._rehome_minis.assert_called_once_with(hunt, member)
    svc._drop_empty_minimeta_group.assert_called_once_with(5)
    assert calls.index(("commit", 5)) < calls.index(("rehome", 5)) < calls.index(("drop", 5))


@pytest.mark.asyncio
async def test_promote_reusing_a_member_without_minis_does_not_rehome():
    svc = _service()
    group = make_round(id=7, name="G", target_puzzle_id=0)
    group.type = "Group"
    member = make_puzzle(id=5, name="M")
    member.add_edge(7, "target")
    svc._rehome_minis = MagicMock()
    svc._drop_empty_minimeta_group = MagicMock()
    svc._attach_target = AsyncMock(return_value="summary")
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        pdb.get_all_from_tag_group.return_value = [member]
        member.is_minimeta = False
        await svc._promote_group_to_target(None, make_hunt(), group, "Metapuzzle")
    svc._rehome_minis.assert_not_called()
    svc._drop_empty_minimeta_group.assert_not_called()


# ------------------------------------------------------------- bang surface

def _bang(puzzle):
    cog = make_cog(puzzle=puzzle)
    group = MagicMock()
    group.name = "Animals"
    cog.get_channel_type = lambda ctx: "Puzzle"
    cog.get_guild = lambda ctx: "GUILD"
    cog.resolve_target_group = AsyncMock(return_value=group)
    cog.resolve_group_and_answer = AsyncMock(return_value=(group, ""))
    cog._feeding_counts_for = AsyncMock(return_value={})
    cog._overfill_line = AsyncMock(return_value="")
    return cog, make_ctx()


@pytest.mark.asyncio
@pytest.mark.parametrize("name,svc_method,args", [
    ("feeds", "tag_with_edge", ("CODE",)),
    ("feeds_only", "tag_edge_only", ("CODE",)),
    ("informs", "tag_with_edge", ("CODE",)),
    ("informs_only", "tag_edge_only", ("CODE",)),
    ("groups_with", "tag_with_edge", ("CODE",)),
    ("groups_only_with", "tag_edge_only", ("CODE",)),
])
async def test_bang_tag_commands_report_a_mini_refusal(name, svc_method, args):
    cog, ctx = _bang(make_puzzle(id=9, mini_of=5))
    setattr(cog.service, svc_method, AsyncMock(side_effect=RuntimeError("mini_no_tags")))
    await getattr(cog, name).callback(cog, ctx, *args)
    sent = [str(c.args[0]) for c in ctx.send.call_args_list]
    assert sent == [f":x: {TAG_MSG}"]


@pytest.mark.asyncio
async def test_bang_add_mini_in_a_mini_reports_the_refusal():
    from bot.cogs.puzzles import Puzzles
    cog = Puzzles(MagicMock())
    cog.get_puzzle = MagicMock(return_value=make_puzzle(id=9, mini_of=5))
    cog.get_hunt = MagicMock(return_value=make_hunt())
    cog.service.create_mini = AsyncMock(side_effect=RuntimeError("mini_of_a_mini"))
    ctx = make_ctx()
    await Puzzles.add_mini.callback(cog, ctx, "Tiny")
    assert str(ctx.send.await_args.args[0]) == f":x: {MINI_MSG}"


# -------------------------------------------------------------- web surface

@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.tag_with_edge = AsyncMock()
    cog.service.tag_edge_only = AsyncMock()
    cog.service.create_mini = AsyncMock()
    app = make_web_app("actions", cog=cog)
    ctx = make_hunt_ctx()
    group = make_round(id=7, group_code="X", category_id=999, target_puzzle_id=3)
    group.hunt_id = 10
    group.type = "Metapuzzle"
    puzzle = make_puzzle(id=5, channel_id=222, mini_of=3)
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.store.HuntJsonDb"),
        patch("bot.store.PuzzleJsonDb"),
        patch("bot.store.TagGroupJsonDb"),
    ]
    started = start_patches(patches)
    started[5].get_by_attr.return_value = puzzle
    started[6].get_by_attr.return_value = group
    try:
        yield SimpleNamespace(client=app.test_client(), svc=cog.service)
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
@pytest.mark.parametrize("body,method", [
    ({"group_code": "X", "mode": "add"}, "tag_with_edge"),
    ({"group_code": "X", "mode": "add", "only": True}, "tag_edge_only"),
    ({"group_code": "X", "mode": "move"}, "tag_edge_only"),
])
async def test_web_retag_of_a_mini_is_a_409_with_the_message(web, body, method):
    getattr(web.svc, method).side_effect = RuntimeError("mini_no_tags")
    resp = await web.client.post("/api/puzzles/5/meta", json=body)
    assert resp.status_code == 409
    data = await resp.get_json()
    assert data["error"] == "mini_no_tags"
    assert data["message"] == TAG_MSG


@pytest.mark.asyncio
async def test_web_add_mini_to_a_mini_is_a_409_with_the_message(web):
    web.svc.create_mini.side_effect = RuntimeError("mini_of_a_mini")
    resp = await web.client.post("/api/puzzles/5/minis", json={"name": "m"})
    assert resp.status_code == 409
    data = await resp.get_json()
    assert data["error"] == "mini_of_a_mini"
    assert data["message"] == MINI_MSG


@pytest.mark.asyncio
async def test_a_failing_hidden_group_commit_does_not_stop_the_rename():
    svc = _service()
    parent = make_puzzle(id=5, name="Old", channel_id=0)
    parent.channel_name = None
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_minimeta_group.return_value = _hidden(name="Old")
        gdb.commit.side_effect = RuntimeError("db gone")
        await svc.rename_puzzle(None, make_hunt(), parent, "New")
    # the pin refresh below the hidden-group update still ran
    svc.notifier.refresh_info.assert_awaited()
    assert parent.name == "New"


# ------------------------------------- evidence from a mini on the target table

def _evidence(id_, source):
    return SimpleNamespace(id=id_, source_puzzle_id=source, note=f"n{id_}", media_id=None)


async def _render(items, members, sources):
    from bot.core.puzzle_service import PuzzleService
    target = make_puzzle(id=4, name="T", hunt_id=10)
    group = make_round(id=1, target_puzzle_id=4)
    rollup = SimpleNamespace(hunt_id=10, source_mode="round", edge_type_filter=None)
    gsheet = MagicMock()
    gsheet.render_contribution = AsyncMock()
    svc = PuzzleService.__new__(PuzzleService)
    svc.select_rollup_members = AsyncMock(return_value=members)
    with patch("bot.core.puzzle_service.EvidenceJsonDb") as edb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        edb.get_all.return_value = items
        pdb.get_by_attr.side_effect = lambda **kw: sources.get(kw["id"])
        await svc._render_rollup(gsheet, group, rollup, target)
    return {e["id"]: e for e in gsheet.render_contribution.await_args.kwargs["evidence"]}


@pytest.mark.asyncio
async def test_evidence_from_a_mini_is_rendered_as_hunt_level_with_the_minis_name():
    mini = make_puzzle(id=20, name="M", mini_of=3)
    feeder = make_puzzle(id=21, name="F")
    feeder.add_edge(1, "informs")
    plain = make_puzzle(id=22, name="P")
    got = await _render([_evidence(7, 20), _evidence(8, 21), _evidence(9, 22)],
                        [feeder], {20: mini, 21: feeder, 22: plain})
    assert (got[7]["source_puzzle_id"], got[7]["source_label"]) == (None, "M")
    assert got[8]["source_puzzle_id"] == 21
    assert got[9]["source_puzzle_id"] == 22


def test_a_mini_evidence_entry_yields_the_free_row_named_for_the_mini():
    from bot.core.contribution import contribution_rows
    entry = {"id": 7, "source_puzzle_id": None, "source_label": "M", "content": "n7"}
    assert contribution_rows(1, [], [entry]) == [["informs:free:7", "M", "Information", "n7"]]
