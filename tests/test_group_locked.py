"""run_group_locked: one sorted acquisition, re-read under it, re-take on growth.

Also the delete_round edges that go through it (G3)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import locks
from bot.core.locks import GROUP_BUSY, GROUP_DONE, GROUP_MISSING, run_group_locked
from tests.conftest import (make_cog, make_ctx, make_hunt, make_hunt_ctx, make_puzzle,
                            make_round, make_web_app, start_patches, stop_patches)


def _group(gid=7):
    return SimpleNamespace(id=gid)


def _db(*reads):
    """Fake TagGroupJsonDb whose get_by_attr yields *reads* in order."""
    it = iter(reads)
    return SimpleNamespace(get_by_attr=lambda **kw: next(it))


@pytest.mark.asyncio
async def test_body_gets_the_reread_group():
    initial, fresh = _group(), _group()
    seen = []

    async def body(g):
        seen.append(g)
        return "done"

    with patch("bot.store.TagGroupJsonDb", _db(initial, fresh)), \
         patch.object(locks, "convert_lock_ids", lambda **kw: {1, 2}):
        assert await run_group_locked(7, body) == "done"
    assert seen == [fresh] and seen[0] is not initial


@pytest.mark.asyncio
async def test_initial_group_saves_the_first_read():
    initial, fresh = _group(), _group()
    seen = []

    async def body(g):
        seen.append(g)

    with patch("bot.store.TagGroupJsonDb", _db(fresh)), \
         patch.object(locks, "convert_lock_ids", lambda **kw: {1}):
        await run_group_locked(7, body, initial=initial)  # one read only
    assert seen == [fresh]


@pytest.mark.asyncio
async def test_extra_ids_are_held_with_the_group():
    held = []

    class Spy:
        def __init__(self, ids):
            held.append(set(ids))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    async def body(g):
        return 1

    with patch("bot.store.TagGroupJsonDb", _db(_group(), _group())), \
         patch.object(locks, "convert_lock_ids", lambda **kw: {1, 2}), \
         patch.object(locks, "puzzles_lock", Spy):
        await run_group_locked(7, body, extra_ids={9})
    assert held == [{1, 2, 9}]


@pytest.mark.asyncio
async def test_retakes_when_members_grow():
    sets = iter([{1}, {1, 2}, {1, 2}, {1, 2}])  # held, check (grew), held, check
    calls = []

    async def body(g):
        calls.append(g)
        return "ok"

    # reads: initial, fresh#1, fresh#2
    with patch("bot.store.TagGroupJsonDb", _db(_group(), _group(), _group())), \
         patch.object(locks, "convert_lock_ids", lambda **kw: next(sets)):
        # Sequence: held={1}; fresh ids={1,2} not subset -> retake;
        # held={1,2}; fresh ids={1,2} subset -> body.
        assert await run_group_locked(7, body) == "ok"
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_busy_after_tries():
    n = iter(range(100))

    async def body(g):
        raise AssertionError("must not run")

    # Every pass the fresh read is bigger than what was held.
    def ids(**kw):
        return {next(n)}

    reads = [_group()] * (locks.TYPE_CHANGE_LOCK_TRIES + 1)
    with patch("bot.store.TagGroupJsonDb", _db(*reads)), \
         patch.object(locks, "convert_lock_ids", ids):
        assert await run_group_locked(7, body) is GROUP_BUSY


@pytest.mark.asyncio
async def test_missing_group():
    async def body(g):
        raise AssertionError("must not run")

    with patch("bot.store.TagGroupJsonDb", _db(None)):
        assert await run_group_locked(7, body) is GROUP_MISSING


@pytest.mark.asyncio
async def test_missing_after_wait():
    async def body(g):
        raise AssertionError("must not run")

    with patch("bot.store.TagGroupJsonDb", _db(_group(), None)), \
         patch.object(locks, "convert_lock_ids", lambda **kw: {1}):
        assert await run_group_locked(7, body) is GROUP_MISSING


@pytest.mark.asyncio
async def test_done_short_circuits_before_the_membership_check():
    sets = iter([{1}, {1, 2}])  # a retake would need a third/fourth value
    reads = []

    async def body(g):
        raise AssertionError("must not run")

    with patch("bot.store.TagGroupJsonDb", _db(_group(), _group())), \
         patch.object(locks, "convert_lock_ids", lambda **kw: next(sets)):
        out = await run_group_locked(7, body, done=lambda g: reads.append(g) or True)
    assert out is GROUP_DONE and len(reads) == 1


@pytest.mark.asyncio
async def test_group_lock_itself_is_held_while_the_body_runs():
    """The other tests spy puzzles_lock only; the group lock is what guards an
    EMPTY group (no member locks to take), so pin that it is held."""
    seen = []

    async def body(g):
        seen.append(locks._GROUP_LOCKS[7].locked())

    with patch("bot.store.TagGroupJsonDb", _db(_group(), _group())), \
         patch.object(locks, "convert_lock_ids", lambda **kw: set()):
        await run_group_locked(7, body)
    assert seen == [True]


# --- G3: both delete_round edges go through run_group_locked ----------------
#
# The group handed to service.delete_round used to be the copy read before the
# prompt (bang) or the lock wait (web). A make-target swap or a Group->Meta
# promote that ran in between changed the target, and the delete then deleted
# the old target and orphaned the new one. Both edges now take the group's
# locks (members + target + group_lock), re-read the group under them, and
# refuse when its target is not the one the user confirmed.


def _held_ids(*ids):
    return {i for i in ids if locks._PUZZLE_LOCKS[i].locked()}


def _bang_delete_setup(tag_group, fresh, members):
    cog = make_cog(hunt=make_hunt(channel_id=999))
    cog.bot = MagicMock()
    general = MagicMock(send=AsyncMock())
    cog.bot.get_channel.return_value = general
    cog.get_channel_type = lambda ctx: "Metapuzzle" if tag_group.target_puzzle_id else "Group"
    cog.get_tag_group = lambda ctx: tag_group
    cog._confirm_destructive = AsyncMock(return_value=True)
    seen = {}

    async def fake_delete(_guild, _hunt, group, keep_puzzles=True):
        seen["group"] = group
        seen["held"] = _held_ids(*(p.id for p in members), 9101)
        seen["group_locked"] = locks._GROUP_LOCKS[tag_group.id].locked()
        return []

    cog.service.delete_round = AsyncMock(side_effect=fake_delete)
    ctx = make_ctx()
    cog.environment = {ctx.message.id: {"puzzle": None, "tag_group": tag_group}}
    rdb = MagicMock()
    rdb.get_by_attr.return_value = fresh
    pdb = MagicMock()
    pdb.get_all_from_tag_group.return_value = members
    return cog, ctx, general, rdb, pdb, seen


async def _bang_delete(cog, ctx, rdb, pdb, mode="all"):
    import asyncio

    from bot.cogs.puzzles import Puzzles
    with patch("bot.cogs.puzzles.PuzzleJsonDb", pdb), \
         patch("bot.store.PuzzleJsonDb", pdb), patch("bot.store.TagGroupJsonDb", rdb):
        await asyncio.wait_for(Puzzles.delete_round.callback(cog, ctx, mode), timeout=5)


@pytest.mark.asyncio
async def test_bang_delete_round_holds_group_lock_and_members_and_uses_the_reread_group():
    confirmed = make_round(id=9100, name="Alpha", target_puzzle_id=9101)
    fresh = make_round(id=9100, name="Alpha", target_puzzle_id=9101)
    members = [make_puzzle(id=9101, tags=[9100], is_target=True),
               make_puzzle(id=9102, tags=[9100])]
    cog, ctx, _general, rdb, pdb, seen = _bang_delete_setup(confirmed, fresh, members)
    await _bang_delete(cog, ctx, rdb, pdb)
    cog.service.delete_round.assert_awaited_once()
    assert seen["group"] is fresh
    assert seen["held"] == {9101, 9102}
    assert seen["group_locked"] is True


@pytest.mark.asyncio
async def test_bang_delete_round_of_an_empty_group_still_takes_the_group_lock():
    confirmed = make_round(id=9110, name="Loose", target_puzzle_id=0)
    fresh = make_round(id=9110, name="Loose", target_puzzle_id=0)
    cog, ctx, _general, rdb, pdb, seen = _bang_delete_setup(confirmed, fresh, [])
    await _bang_delete(cog, ctx, rdb, pdb)
    assert seen["group_locked"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("new_target", [9105, 0], ids=["swapped", "dropped"])
async def test_bang_delete_round_refuses_when_the_target_changed(new_target):
    confirmed = make_round(id=9100, name="Alpha", target_puzzle_id=9101)
    fresh = make_round(id=9100, name="Alpha", target_puzzle_id=new_target)
    members = [make_puzzle(id=9101, tags=[9100]), make_puzzle(id=9105, tags=[9100])]
    cog, ctx, general, rdb, pdb, _seen = _bang_delete_setup(confirmed, fresh, members)
    await _bang_delete(cog, ctx, rdb, pdb)
    cog.service.delete_round.assert_not_awaited()
    general.send.assert_not_awaited()
    sent = [c.args[0] for c in ctx.send.await_args_list]
    assert any("changed while you were confirming" in s and "nothing was deleted" in s
               for s in sent), sent


@pytest.mark.asyncio
async def test_bang_delete_round_promoted_group_is_refused():
    """Scenario B: the bare Group the user confirmed was promoted to a meta."""
    confirmed = make_round(id=9120, name="Loose", target_puzzle_id=0)
    fresh = make_round(id=9120, name="Loose", target_puzzle_id=9121)
    members = [make_puzzle(id=9121, tags=[9120]), make_puzzle(id=9122, tags=[9120])]
    cog, ctx, _general, rdb, pdb, _seen = _bang_delete_setup(confirmed, fresh, members)
    await _bang_delete(cog, ctx, rdb, pdb)
    cog.service.delete_round.assert_not_awaited()


@pytest.mark.asyncio
async def test_bang_delete_round_group_gone_after_the_wait():
    confirmed = make_round(id=9130, name="Alpha", target_puzzle_id=0)
    cog, ctx, _general, rdb, pdb, _seen = _bang_delete_setup(confirmed, None, [])
    await _bang_delete(cog, ctx, rdb, pdb)
    cog.service.delete_round.assert_not_awaited()
    assert "no longer exists" in ctx.send.await_args.args[0]


def _web_delete_patches(rdb, pdb):
    return [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_tag_group",
              AsyncMock(return_value=(make_hunt_ctx(), None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.store.TagGroupJsonDb", rdb),
        patch("bot.store.HuntJsonDb", MagicMock(get_by_attr=MagicMock(return_value=make_hunt()))),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]


async def _web_delete(reads, members, gid, body=None):
    """DELETE /api/tag_groups/<gid>: *reads* are the successive group reads
    (the route's own, then run_group_locked's re-read under the lock)."""
    import asyncio
    seen = {}
    cog = MagicMock()

    async def fake_delete(_guild, _hunt, group, keep_puzzles=True):
        seen["group"] = group
        seen["held"] = _held_ids(*(p.id for p in members))
        seen["group_locked"] = locks._GROUP_LOCKS[gid].locked()
        return []

    cog.service.delete_round = AsyncMock(side_effect=fake_delete)
    app = make_web_app("actions", cog=cog)
    rdb = MagicMock()
    rdb.get_by_attr.side_effect = list(reads)
    pdb = MagicMock()
    pdb.get_all_from_tag_group.return_value = members
    patches = _web_delete_patches(rdb, pdb)
    start_patches(patches)
    try:
        resp = await asyncio.wait_for(
            app.test_client().delete(
                f"/api/tag_groups/{gid}",
                json=body if body is not None else {
                    "expected_target_id": (reads[0].target_puzzle_id or None) if reads[0] else None,
                }), timeout=5)
    finally:
        stop_patches(patches)
    return resp, cog, seen


@pytest.mark.asyncio
async def test_web_delete_round_holds_group_lock_and_members_and_uses_the_reread_group():
    first = make_round(id=9200, target_puzzle_id=9201)
    fresh = make_round(id=9200, target_puzzle_id=9201)
    members = [make_puzzle(id=9201, tags=[9200]), make_puzzle(id=9202, tags=[9200])]
    resp, cog, seen = await _web_delete([first, fresh], members, 9200)
    assert resp.status_code == 200
    assert seen["group"] is fresh
    assert seen["held"] == {9201, 9202}
    assert seen["group_locked"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("old, new", [(9201, 9203), (9201, 0), (0, 9203)],
                         ids=["swapped", "dropped", "promoted"])
async def test_web_delete_round_refuses_when_the_target_changed_while_waiting(old, new):
    first = make_round(id=9200, target_puzzle_id=old)
    fresh = make_round(id=9200, target_puzzle_id=new)
    members = [make_puzzle(id=9201, tags=[9200]), make_puzzle(id=9203, tags=[9200])]
    resp, cog, _seen = await _web_delete([first, fresh], members, 9200)
    assert resp.status_code == 409
    assert (await resp.get_json())["error"] == "target_changed"
    cog.service.delete_round.assert_not_awaited()


@pytest.mark.asyncio
async def test_web_delete_round_group_gone_after_the_wait_is_404():
    first = make_round(id=9200, target_puzzle_id=0)
    resp, cog, _seen = await _web_delete([first, None], [], 9200)
    assert resp.status_code == 404
    assert (await resp.get_json())["error"] == "round_not_found"
    cog.service.delete_round.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("shown, current", [(9201, 9203), (9201, 0), (None, 9203)],
                         ids=["swapped", "dropped", "promoted"])
async def test_web_delete_round_refuses_when_the_target_differs_from_the_modal(shown, current):
    """G3 web gap: the target changed between the modal opening and the request,
    so the route's own read already sees the new target. Comparing against that
    read would pass; the modal's expected_target_id is what was confirmed."""
    now = make_round(id=9200, target_puzzle_id=current)
    members = [make_puzzle(id=9201, tags=[9200]), make_puzzle(id=9203, tags=[9200])]
    resp, cog, _seen = await _web_delete(
        [now, now], members, 9200, body={"expected_target_id": shown})
    assert resp.status_code == 409
    assert (await resp.get_json())["error"] == "target_changed"
    cog.service.delete_round.assert_not_awaited()


@pytest.mark.asyncio
async def test_web_delete_round_matching_expected_target_deletes():
    now = make_round(id=9200, target_puzzle_id=9201)
    members = [make_puzzle(id=9201, tags=[9200])]
    resp, cog, _seen = await _web_delete(
        [now, now], members, 9200, body={"expected_target_id": 9201})
    assert resp.status_code == 200
    cog.service.delete_round.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [{}, {"keep_puzzles": True}, {"expected_target_id": "9201"},
                                  {"expected_target_id": True}, {"expected_target_id": 1.5}],
                         ids=["empty", "missing", "string", "bool", "float"])
async def test_web_delete_round_requires_an_integer_expected_target_id(body):
    now = make_round(id=9200, target_puzzle_id=9201)
    resp, cog, _seen = await _web_delete([now, now], [], 9200, body=body)
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == "invalid_expected_target_id"
    cog.service.delete_round.assert_not_awaited()
