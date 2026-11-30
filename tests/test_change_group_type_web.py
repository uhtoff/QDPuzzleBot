from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import (make_hunt, make_hunt_ctx, make_round, make_web_app,
                            start_patches, stop_patches)


@asynccontextmanager
async def _noop_lock(_ids):
    yield


@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.convert_tag_group_type = AsyncMock(return_value=(make_round(id=5), "flipped 2 → none"))
    cog.service.refresh_matching_tab_safe = AsyncMock()
    app = make_web_app("actions", cog=cog)

    ctx = make_hunt_ctx()
    rdb = MagicMock(); rdb.get_by_attr.return_value = make_round(id=5, name="Old")
    hdb = MagicMock(); hdb.get_by_attr.return_value = make_hunt()
    pdb = MagicMock(); pdb.get_all_from_tag_group.return_value = []

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_tag_group", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.store.TagGroupJsonDb", rdb),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.store.PuzzleJsonDb", pdb),
        patch("bot.web.actions.puzzles_lock", _noop_lock),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(app=app, client=app.test_client(), cog=cog, ctx=ctx, rdb=rdb, pdb=pdb)
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_change_type_calls_service(web):
    resp = await web.client.post("/api/tag_groups/5/change-type", json={"type": "Group"})
    assert resp.status_code == 200
    web.cog.service.convert_tag_group_type.assert_awaited_once()
    assert web.cog.service.convert_tag_group_type.await_args.args[3] == "Group"


@pytest.mark.asyncio
async def test_change_type_maps_round_alias(web):
    resp = await web.client.post("/api/tag_groups/5/change-type", json={"type": "Round"})
    assert resp.status_code == 200
    assert web.cog.service.convert_tag_group_type.await_args.args[3] == "Metapuzzle"


@pytest.mark.asyncio
async def test_change_type_rejects_unknown_type(web):
    resp = await web.client.post("/api/tag_groups/5/change-type", json={"type": "Bogus"})
    assert resp.status_code == 400
    web.cog.service.convert_tag_group_type.assert_not_awaited()


@pytest.mark.asyncio
async def test_change_type_locks_target_and_members_in_one_acquisition():
    """Reversed by H5. The route used to lock only the *target*, leaving the members
    to bulk_re_edge's own nested acquisition — order `T, then members`, the inverse
    of the `sorted(members u {T})` the delete/archive edges take, which deadlocked
    the two against each other. The route now takes target + members in ONE sorted
    puzzles_lock and the service takes none.

    Uses REAL locks (no _noop_lock patch): a route that re-introduced a nested
    acquisition would hang and blow the wait_for timeout."""
    import asyncio

    tag_group = make_round(id=5, name="Old", target_puzzle_id=5)

    async def fake_convert(_guild, _hunt, tg, _new_type):
        # The service locks nothing; the route must already hold every member.
        from bot.core.locks import _PUZZLE_LOCKS
        assert _PUZZLE_LOCKS[5].locked() and _PUZZLE_LOCKS[6].locked()
        return (tg, "ok")

    cog = MagicMock()
    cog.service.convert_tag_group_type = fake_convert
    cog.service.refresh_matching_tab_safe = AsyncMock()
    app = make_web_app("actions", cog=cog)

    ctx = make_hunt_ctx()
    rdb = MagicMock(); rdb.get_by_attr.return_value = tag_group
    hdb = MagicMock(); hdb.get_by_attr.return_value = make_hunt()
    pdb = MagicMock()
    pdb.get_all_from_tag_group.return_value = [MagicMock(id=5), MagicMock(id=6)]

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_tag_group", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.store.TagGroupJsonDb", rdb),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        resp = await asyncio.wait_for(
            app.test_client().post("/api/tag_groups/5/change-type", json={"type": "Metapuzzle"}),
            timeout=5,
        )
        assert resp.status_code == 200
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_change_type_reports_a_sheet_failure_as_a_warning_not_a_500(web):
    """M7: `refresh_target` re-raises the RAW HttpError, and the group-keyed route
    (unlike its puzzle-keyed twin) did not catch it — so a Sheets hiccup AFTER the
    retype was committed surfaced as a 500 on a mutation that had already saved,
    and skipped the @pushes_board push with it."""
    from googleapiclient.errors import HttpError

    web.cog.service.convert_tag_group_type = AsyncMock(
        side_effect=HttpError(MagicMock(status=503), b"sheets down"))
    resp = await web.client.post("/api/tag_groups/5/change-type", json={"type": "Group"})
    assert resp.status_code == 200
    body = await resp.get_json()
    assert body["ok"] is True
    assert "sheet_warning" in body


@pytest.mark.asyncio
async def test_change_type_rereads_the_group_under_the_lock_and_skips_a_done_change(web):
    """A second click waits for the first, then must see the group the first left
    behind -- not the copy it read before waiting -- and change nothing."""
    stale = make_round(id=5, name="G"); stale.type = "Group"
    fresh = make_round(id=5, name="G", target_puzzle_id=9); fresh.type = "Metapuzzle"
    web.rdb.get_by_attr.side_effect = [stale, fresh]
    resp = await web.client.post("/api/tag_groups/5/change-type", json={"type": "Metapuzzle"})
    assert resp.status_code == 200
    body = await resp.get_json()
    assert body["ok"] is True and "already" in body["summary"]
    web.cog.service.convert_tag_group_type.assert_not_awaited()


@pytest.mark.asyncio
async def test_change_type_retries_a_half_done_promote(web):
    """A promote that committed the type but died before making the meta is NOT
    done: the type matches, but a Metapuzzle with no target must be finished."""
    half = make_round(id=5, name="G"); half.type = "Metapuzzle"
    web.rdb.get_by_attr.return_value = half
    resp = await web.client.post("/api/tag_groups/5/change-type", json={"type": "Metapuzzle"})
    assert resp.status_code == 200
    web.cog.service.convert_tag_group_type.assert_awaited_once()
    assert web.cog.service.convert_tag_group_type.await_args.args[2] is half


@pytest.mark.asyncio
async def test_two_promotes_of_an_empty_group_make_one_meta():
    """An empty group has no members to lock, so the member lock alone let two
    promotes run side by side and each make a meta. REAL locks here."""
    import asyncio

    state = make_round(id=7, name="G"); state.type = "Group"
    calls = []

    def read(**_kw):
        r = make_round(id=7, name="G", target_puzzle_id=state.target_puzzle_id)
        r.type = state.type
        return r

    async def slow_promote(_guild, _hunt, tg, new_type):
        calls.append(new_type)
        await asyncio.sleep(0.05)          # the slow part: sheets, channels
        state.type, state.target_puzzle_id = new_type, 99
        return (tg, "promoted")

    cog = MagicMock()
    cog.service.convert_tag_group_type = slow_promote
    cog.service.refresh_matching_tab_safe = AsyncMock()
    app = make_web_app("actions", cog=cog)
    rdb = MagicMock(); rdb.get_by_attr.side_effect = read
    pdb = MagicMock(); pdb.get_all_from_tag_group.return_value = []
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_tag_group",
              AsyncMock(return_value=(make_hunt_ctx(), None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.store.TagGroupJsonDb", rdb),
        patch("bot.store.HuntJsonDb", MagicMock()),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        client = app.test_client()
        a, b = await asyncio.wait_for(asyncio.gather(
            client.post("/api/tag_groups/7/change-type", json={"type": "Metapuzzle"}),
            client.post("/api/tag_groups/7/change-type", json={"type": "Metapuzzle"}),
        ), timeout=5)
    finally:
        stop_patches(patches)
    assert (a.status_code, b.status_code) == (200, 200)
    assert calls == ["Metapuzzle"]


@pytest.mark.asyncio
async def test_a_type_change_that_waited_holds_the_meta_made_while_it_waited():
    """An empty Group gets "Metapuzzle" and "Capstone" at once. The second
    worked out its puzzle locks before the first made the meta (none), so
    after waiting it must take the new meta's lock before converting: a solve
    or retag of that meta is serialised on it. REAL locks here."""
    import asyncio
    from bot.core import locks

    state = make_round(id=8, name="G"); state.type = "Group"
    meta_locked = {}

    def read(**_kw):
        r = make_round(id=8, name="G", target_puzzle_id=state.target_puzzle_id)
        r.type = state.type
        return r

    async def convert(_guild, _hunt, tg, new_type):
        if tg.target_puzzle_id:
            meta_locked[new_type] = locks._PUZZLE_LOCKS[tg.target_puzzle_id].locked()
        await asyncio.sleep(0.05)
        state.type, state.target_puzzle_id = new_type, 4321
        return (tg, "done")

    cog = MagicMock()
    cog.service.convert_tag_group_type = convert
    cog.service.refresh_matching_tab_safe = AsyncMock()
    app = make_web_app("actions", cog=cog)
    rdb = MagicMock(); rdb.get_by_attr.side_effect = read
    pdb = MagicMock(); pdb.get_all_from_tag_group.return_value = []
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_tag_group",
              AsyncMock(return_value=(make_hunt_ctx(), None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.store.TagGroupJsonDb", rdb),
        patch("bot.store.HuntJsonDb", MagicMock()),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        client = app.test_client()
        a, b = await asyncio.wait_for(asyncio.gather(
            client.post("/api/tag_groups/8/change-type", json={"type": "Metapuzzle"}),
            client.post("/api/tag_groups/8/change-type", json={"type": "Capstone"}),
        ), timeout=5)
    finally:
        stop_patches(patches)
    assert (a.status_code, b.status_code) == (200, 200)
    assert meta_locked == {"Capstone": True}
    assert not locks._PUZZLE_LOCKS[4321].locked()


@pytest.mark.asyncio
async def test_change_type_gives_up_with_409_when_the_group_keeps_growing(web):
    """Each re-read under the lock finds a member that is not held, so the route
    re-takes the set; after TYPE_CHANGE_LOCK_TRIES passes it answers group_busy
    and changes nothing."""
    from bot.core import locks

    fresh_ids = iter(range(1000, 2000))
    with patch.object(locks, "convert_lock_ids", lambda **kw: {next(fresh_ids)}):
        resp = await web.client.post("/api/tag_groups/5/change-type", json={"type": "Group"})

    assert resp.status_code == 409
    assert (await resp.get_json()) == {"error": "group_busy"}
    web.cog.service.convert_tag_group_type.assert_not_awaited()
    # One read before the lock, then one re-read per try: three tries.
    assert locks.TYPE_CHANGE_LOCK_TRIES == 3
    assert web.rdb.get_by_attr.call_count == 1 + 3
