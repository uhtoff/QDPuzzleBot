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
    cog.service.kept_target_for = MagicMock(return_value=None)
    app = make_web_app("actions", cog=cog)

    ctx = make_hunt_ctx()
    rdb = MagicMock(); rdb.get_by_attr.return_value = make_round(id=5, name="Old")
    hdb = MagicMock(); hdb.get_by_attr.return_value = make_hunt()
    pdb = MagicMock(); pdb.get_all_from_tag_group.return_value = []
    pdb.get_by_attr.return_value = None   # no puzzle row behind a mocked target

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

    async def fake_convert(_guild, _hunt, tg, _new_type, **_kw):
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

    async def slow_promote(_guild, _hunt, tg, new_type, **_kw):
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
    pdb.get_by_attr.return_value = None   # no puzzle row behind a mocked target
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

    async def convert(_guild, _hunt, tg, new_type, **_kw):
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
    pdb.get_by_attr.return_value = None   # no puzzle row behind a mocked target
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


# --------------------------------------------------- what happens to the old target

def _targeted(target_id=9):
    group = make_round(id=5, name="Orchard", target_puzzle_id=target_id)
    group.type = "Metapuzzle"
    return group


async def _change(web, **body):
    resp = await web.client.post("/api/tag_groups/5/change-type", json=body)
    return resp.status_code, await resp.get_json()


@pytest.mark.asyncio
@pytest.mark.parametrize("sent", [{}, {"on_target": "keep"}])
async def test_no_choice_or_keep_keeps_the_target(web, sent):
    web.rdb.get_by_attr.return_value = _targeted()
    status, body = await _change(web, type="Group", **sent)
    assert status == 200 and "deleted" not in body
    assert web.cog.service.convert_tag_group_type.await_args.kwargs == {"on_target": "keep"}


@pytest.mark.asyncio
async def test_delete_is_passed_on_and_the_reply_says_it_went(web):
    web.rdb.get_by_attr.return_value = _targeted(9)
    status, body = await _change(web, type="Group", on_target="delete", expected_target_id=9)
    assert (status, body["deleted"]) == (200, True)
    assert web.cog.service.convert_tag_group_type.await_args.kwargs == {"on_target": "delete"}


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["remove", "", None, 1, ["delete"]])
async def test_an_unknown_choice_is_refused(web, bad):
    status, body = await _change(web, type="Group", on_target=bad, expected_target_id=9)
    assert (status, body) == (400, {"error": "invalid_on_target"})
    web.cog.service.convert_tag_group_type.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("sent", [{}, {"expected_target_id": None}, {"expected_target_id": "9"},
                                  {"expected_target_id": True}])
async def test_delete_must_name_the_puzzle_it_is_for(web, sent):
    web.rdb.get_by_attr.return_value = _targeted(9)
    status, body = await _change(web, type="Group", on_target="delete", **sent)
    assert (status, body) == (400, {"error": "invalid_expected_target_id"})
    web.cog.service.convert_tag_group_type.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("now", ["swapped", "already plain"])
async def test_a_delete_chosen_for_another_target_is_refused(web, now):
    """The group is re-read under its lock: the puzzle the dialog named is not
    its target any more, so nothing is deleted."""
    if now == "swapped":
        fresh = _targeted(10)
    else:
        fresh = make_round(id=5, name="Orchard", target_puzzle_id=0)
        fresh.type = "Group"
    reads = iter([_targeted(9)])
    web.rdb.get_by_attr.side_effect = lambda **_kw: next(reads, fresh)
    status, body = await _change(web, type="Group", on_target="delete", expected_target_id=9)
    assert (status, body) == (409, {"error": "target_changed"})
    web.cog.service.convert_tag_group_type.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_without_a_category_is_a_400_slug(web):
    web.rdb.get_by_attr.return_value = _targeted(9)
    web.cog.service.convert_tag_group_type.side_effect = RuntimeError("no_category_keep_only")
    status, body = await _change(web, type="Group", on_target="delete", expected_target_id=9)
    assert (status, body) == (400, {"error": "no_category_keep_only"})


@pytest.mark.asyncio
@pytest.mark.parametrize("went", [True, False])
async def test_a_saved_change_with_a_warning_says_whether_the_puzzle_went(web, went):
    from bot.core.errors import OldTargetNotDeleted, SheetRefreshError
    from bot.core.puzzle_service import OldTargetDeletion

    if went:
        exc = SheetRefreshError(failed_group_ids=[20])
        exc.old_target_deletion = OldTargetDeletion(True, "Plum was deleted.")
    else:
        exc = OldTargetNotDeleted(OldTargetDeletion(False, "Plum was kept."))
    web.rdb.get_by_attr.return_value = _targeted(9)
    web.cog.service.convert_tag_group_type.side_effect = exc
    status, body = await _change(web, type="Group", on_target="delete", expected_target_id=9)
    assert status == 200 and body["ok"] is True
    assert (body["deleted"], body["sheet_warning"]) == (went, str(exc))


async def _preview(web):
    resp = await web.client.get("/api/tag_groups/5/change-type/preview")
    return resp.status_code, await resp.get_json()


@pytest.mark.asyncio
@pytest.mark.parametrize("can_delete, used, looked", [
    (True, True, 1), (True, False, 1), (False, False, 0)])
async def test_preview_names_the_target_and_what_may_be_done(web, can_delete, used, looked):
    web.rdb.get_by_attr.return_value = _targeted(9)
    target = SimpleNamespace(id=9, name="Plum", channel_id=555)
    web.pdb.get_by_attr.return_value = target
    web.cog.service.can_delete_target = MagicMock(return_value=can_delete)
    web.cog.service.target_chat_used = AsyncMock(return_value=used)
    assert await _preview(web) == (200, {
        "target": {"id": 9, "name": "Plum"}, "can_delete": can_delete,
        "target_chat_used": used, "kept": None})
    # A chat that can't be deleted is not read through for nothing.
    assert web.cog.service.target_chat_used.await_count == looked


@pytest.mark.asyncio
async def test_preview_of_a_group_with_no_target(web):
    web.rdb.get_by_attr.return_value = make_round(id=5, name="Orchard", target_puzzle_id=0)
    web.cog.service.can_delete_target = MagicMock(return_value=False)
    assert await _preview(web) == (200, {
        "target": None, "can_delete": False, "target_chat_used": False, "kept": None})


@pytest.mark.asyncio
async def test_preview_of_a_missing_group_is_404(web):
    web.rdb.get_by_attr.return_value = None
    assert await _preview(web) == (404, {"error": "round_not_found"})


# --------------------------------------------- going back: the puzzle that was kept

def _plain_group():
    group = make_round(id=5, name="Plum", target_puzzle_id=0)
    group.type = "Group"
    return group


@pytest.mark.asyncio
async def test_preview_of_a_plain_group_names_the_puzzle_it_would_reuse(web):
    web.rdb.get_by_attr.return_value = _plain_group()
    web.cog.service.kept_target_for = MagicMock(
        return_value=SimpleNamespace(id=9, name="Plum"))
    status, body = await _preview(web)
    assert (status, body["kept"], body["target"]) == (200, {"id": 9, "name": "Plum"}, None)


@pytest.mark.asyncio
async def test_preview_offers_no_kept_puzzle_to_a_group_with_a_target(web):
    web.rdb.get_by_attr.return_value = _targeted(9)
    web.pdb.get_by_attr.return_value = SimpleNamespace(id=9, name="Plum", channel_id=555)
    web.cog.service.can_delete_target = MagicMock(return_value=False)
    web.cog.service.kept_target_for = MagicMock(
        return_value=SimpleNamespace(id=8, name="Orchard"))
    status, body = await _preview(web)
    assert (status, body["kept"]) == (200, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("sent, passed", [
    ({}, {}),
    ({"new_target": False}, {}),
    ({"new_target": True}, {"new_target": True}),
    ({"kept_puzzle_id": 9}, {"kept_puzzle_id": 9}),
])
async def test_the_choice_reaches_the_service(web, sent, passed):
    web.rdb.get_by_attr.return_value = _plain_group()
    status, _body = await _change(web, type="Metapuzzle", **sent)
    assert status == 200
    assert web.cog.service.convert_tag_group_type.await_args.kwargs == {
        "on_target": "keep", **passed}


@pytest.mark.asyncio
@pytest.mark.parametrize("sent, slug", [
    ({"kept_puzzle_id": "9"}, "invalid_kept_puzzle_id"),
    ({"kept_puzzle_id": True}, "invalid_kept_puzzle_id"),
    ({"new_target": "yes"}, "invalid_new_target"),
    ({"new_target": True, "kept_puzzle_id": 9}, "invalid_new_target"),
])
async def test_a_malformed_choice_is_refused(web, sent, slug):
    web.rdb.get_by_attr.return_value = _plain_group()
    status, body = await _change(web, type="Metapuzzle", **sent)
    assert (status, body) == (400, {"error": slug})
    web.cog.service.convert_tag_group_type.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_choice_the_service_finds_stale_is_a_409(web):
    web.rdb.get_by_attr.return_value = _plain_group()
    web.cog.service.convert_tag_group_type.side_effect = RuntimeError("choice_changed")
    status, body = await _change(web, type="Metapuzzle", kept_puzzle_id=9)
    assert (status, body) == (409, {"error": "choice_changed"})


@pytest.mark.asyncio
@pytest.mark.parametrize("now, status", [(9, 200), (10, 409)])
async def test_a_group_already_changed_must_have_the_chosen_puzzle(web, now, status):
    """Someone else made it a Metapuzzle while the dialog was open: nothing to do
    if the chosen puzzle is the target, else the choice is stale."""
    fresh = _targeted(now)
    reads = iter([_plain_group()])
    web.rdb.get_by_attr.side_effect = lambda **_kw: next(reads, fresh)
    got, body = await _change(web, type="Metapuzzle", kept_puzzle_id=9)
    assert got == status
    web.cog.service.convert_tag_group_type.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_kept_puzzle_is_locked_while_it_is_made_the_target(web):
    """It is a member, so it is in the members' set. A chosen puzzle that is not a
    member is refused under the lock, before any write (test_kept_target.py)."""
    from bot.core.locks import _PUZZLE_LOCKS, puzzles_lock

    held = []

    async def convert(*_args, **_kw):
        held.extend(pid for pid in (6, 7) if _PUZZLE_LOCKS[pid].locked())
        return (_plain_group(), "")

    web.cog.service.convert_tag_group_type = convert
    web.rdb.get_by_attr.return_value = _plain_group()
    web.pdb.get_all_from_tag_group.return_value = [MagicMock(id=6), MagicMock(id=7)]
    with patch("bot.web.actions.puzzles_lock", puzzles_lock), \
            patch("bot.core.locks.puzzles_lock", puzzles_lock):
        status, _body = await _change(web, type="Metapuzzle", kept_puzzle_id=6)
    assert (status, held) == (200, [6, 7])


@pytest.mark.asyncio
async def test_a_new_one_asked_for_after_someone_else_changed_the_group_is_a_409(web):
    """No new puzzle was made for this request, so it must not be told it worked."""
    fresh = _targeted(9)
    reads = iter([_plain_group()])
    web.rdb.get_by_attr.side_effect = lambda **_kw: next(reads, fresh)
    assert await _change(web, type="Metapuzzle", new_target=True) == (
        409, {"error": "choice_changed"})
    web.cog.service.convert_tag_group_type.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_change_already_made_names_the_target_it_has(web):
    fresh = _targeted(9)
    reads = iter([_plain_group()])
    web.rdb.get_by_attr.side_effect = lambda **_kw: next(reads, fresh)
    web.pdb.get_by_attr.return_value = SimpleNamespace(id=9, name="Plum")
    _status, body = await _change(web, type="Metapuzzle")
    assert body["target"] == {"id": 9, "name": "Plum", "new": False}


@pytest.mark.asyncio
@pytest.mark.parametrize("made, new", [(9, False), (10, True)])
@pytest.mark.parametrize("warned", [False, True])
async def test_the_reply_names_the_puzzle_used_and_whether_it_is_new(web, made, new, warned):
    """Also with no choice sent, and when a sheet then failed (the change is saved)."""
    from bot.core.errors import SheetRefreshError

    group = _plain_group()
    web.rdb.get_by_attr.return_value = group
    web.pdb.get_all_from_tag_group.return_value = [SimpleNamespace(id=9)]
    web.pdb.get_by_attr.side_effect = lambda id: SimpleNamespace(id=id, name=f"Plum {id}")

    async def convert(_guild, _hunt, fresh, new_type, **_kw):
        fresh.type, fresh.target_puzzle_id = new_type, made
        if warned:
            raise SheetRefreshError(failed_group_ids=[5])
        return fresh, ""

    web.cog.service.convert_tag_group_type = convert
    status, body = await _change(web, type="Metapuzzle")
    assert status == 200 and ("sheet_warning" in body) is warned
    assert body["target"] == {"id": made, "name": f"Plum {made}", "new": new}


@pytest.mark.asyncio
async def test_a_retype_of_a_group_with_a_target_names_none(web):
    web.rdb.get_by_attr.return_value = _targeted(9)
    _status, body = await _change(web, type="Capstone")
    assert "target" not in body
