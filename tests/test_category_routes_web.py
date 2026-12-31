"""Dashboard twins of !extract_target_to_category and !consolidate_to: the
extract preview, extract, and fold (consolidate) routes in bot/web/actions.py."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import (make_hunt, make_hunt_ctx, make_round, make_web_app,
                            start_patches, stop_patches)


@asynccontextmanager
async def _noop_lock(_ids):
    yield


META = make_round(id=5, name="Spies", target_puzzle_id=50, category_id=5000)
DEST = make_round(id=6, name="Round One", target_puzzle_id=0, category_id=6000)
OTHER_HUNT = make_round(id=7, name="Elsewhere", hunt_id=99)
PLAIN = make_round(id=8, name="Grab bag", target_puzzle_id=0)


def _groups_by_id(**kw):
    return {5: META, 6: DEST, 7: OTHER_HUNT, 8: PLAIN}.get(kw.get("id", 0))


def _puzzle(id, name):
    p = MagicMock()
    p.id = id
    p.name = name
    return p


@pytest.fixture
def web():
    cog = MagicMock()
    new_category = MagicMock()
    new_category.name = "Spies"
    cog.service.extract_target_to_category = AsyncMock(return_value=new_category)
    cog.service.consolidate_to = AsyncMock(return_value=DEST)
    cog.service.extract_candidates = MagicMock(
        return_value=[_puzzle(50, "Spies (meta)"), _puzzle(51, "Mole")])
    cog.service.free_category_slots = MagicMock(return_value=3)
    cog.service.fold_sheet_candidates = MagicMock(return_value=[])
    app = make_web_app("actions", cog=cog)

    ctx = make_hunt_ctx()
    rdb = MagicMock()
    rdb.get_by_attr.side_effect = _groups_by_id
    hdb = MagicMock()
    hdb.get_by_attr.return_value = make_hunt()
    pdb = MagicMock()
    # Members of the group: the two that move plus a shared feeder that stays.
    pdb.get_all_from_tag_group.return_value = [
        _puzzle(50, "Spies (meta)"), _puzzle(51, "Mole"), _puzzle(52, "Double agent")]
    audit = AsyncMock()

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_tag_group", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", audit),
        patch("bot.store.TagGroupJsonDb", rdb),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.store.PuzzleJsonDb", pdb),
        patch("bot.web.actions.puzzles_lock", _noop_lock),
        patch("bot.core.category_layout.primary_category", MagicMock(return_value=None)),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), cog=cog, audit=audit)
    finally:
        stop_patches(patches)


# --- preview ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_preview_lists_moving_and_staying_puzzles_and_free_slots(web):
    resp = await web.client.get("/api/tag_groups/5/extract-category/preview")
    assert resp.status_code == 200
    body = await resp.get_json()
    assert body == {
        "own_category": False,
        "free_category_slots": 3,
        "moving": [{"id": 50, "name": "Spies (meta)"}, {"id": 51, "name": "Mole"}],
        "staying": [{"id": 52, "name": "Double agent"}],
    }


@pytest.mark.asyncio
async def test_preview_refuses_a_group_without_a_target(web):
    resp = await web.client.get("/api/tag_groups/8/extract-category/preview")
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == "not_a_meta"


# --- extract ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_extract_calls_the_shared_service_seam(web):
    resp = await web.client.post("/api/tag_groups/5/extract-category")
    assert resp.status_code == 200
    assert (await resp.get_json()) == {"ok": True, "category_name": "Spies"}
    web.cog.service.extract_target_to_category.assert_awaited_once()
    assert web.cog.service.extract_target_to_category.await_args.args[2] is META
    web.audit.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("slug", ["already_own_category", "no_category_space",
                                  "no_template_category"])
async def test_extract_refusals_come_back_as_slugs(web, slug):
    web.cog.service.extract_target_to_category.side_effect = RuntimeError(slug)
    resp = await web.client.post("/api/tag_groups/5/extract-category")
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == slug
    web.audit.assert_not_awaited()


@pytest.mark.asyncio
async def test_extract_needs_a_live_guild():
    cog = MagicMock()
    cog.service.extract_target_to_category = AsyncMock()
    app = make_web_app("actions", cog=cog)
    getattr(app, "bot").get_guild.return_value = None
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_tag_group",
              AsyncMock(return_value=(make_hunt_ctx(), None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.store.HuntJsonDb", MagicMock(get_by_attr=MagicMock(return_value=make_hunt()))),
    ]
    start_patches(patches)
    try:
        resp = await app.test_client().post("/api/tag_groups/5/extract-category")
    finally:
        stop_patches(patches)
    assert resp.status_code == 503
    cog.service.extract_target_to_category.assert_not_awaited()


# --- fold (consolidate) ----------------------------------------------------

@pytest.mark.asyncio
async def test_fold_passes_meta_destination_and_no_force(web):
    resp = await web.client.post("/api/tag_groups/5/consolidate",
                                 json={"destination_tag_group_id": 6})
    assert resp.status_code == 200
    # "sheets" (stage 4): how many sheets the fold carries into the
    # destination's file. None here: Round One has no file.
    assert (await resp.get_json()) == {"ok": True, "destination_name": "Round One",
                                       "sheets": 0}
    call = web.cog.service.consolidate_to.await_args
    assert call.args[2] is META and call.args[3] is DEST
    assert call.kwargs["force"] is False


@pytest.mark.asyncio
async def test_fold_would_overflow_is_409_so_the_modal_can_ask_again(web):
    web.cog.service.consolidate_to.side_effect = RuntimeError("would_overflow")
    resp = await web.client.post("/api/tag_groups/5/consolidate",
                                 json={"destination_tag_group_id": 6})
    assert resp.status_code == 409
    assert (await resp.get_json())["error"] == "would_overflow"
    web.audit.assert_not_awaited()


@pytest.mark.asyncio
async def test_fold_with_force_passes_force_through(web):
    resp = await web.client.post("/api/tag_groups/5/consolidate",
                                 json={"destination_tag_group_id": 6, "force": True})
    assert resp.status_code == 200
    assert web.cog.service.consolidate_to.await_args.kwargs["force"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("dest_id,slug", [(5, "same_group"), (7, "bad_destination"),
                                          (404, "bad_destination"), (None, "bad_destination")])
async def test_fold_rejects_bad_destinations(web, dest_id, slug):
    resp = await web.client.post("/api/tag_groups/5/consolidate",
                                 json={"destination_tag_group_id": dest_id})
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == slug
    web.cog.service.consolidate_to.assert_not_awaited()


async def test_fold_refused_for_its_destination_says_why(web):
    from bot.core.errors import FoldRefused
    web.cog.service.consolidate_to.side_effect = FoldRefused(
        "bad_destination", "Why, and what to do.")
    resp = await web.client.post("/api/tag_groups/5/consolidate",
                                 json={"destination_tag_group_id": 6})
    assert resp.status_code == 400
    assert await resp.get_json() == {"error": "bad_destination",
                                     "message": "Why, and what to do."}
    web.audit.assert_not_awaited()


# --- a fold carries sheets (sheet engine stage 4) ----------------------------

@pytest.mark.asyncio
async def test_fold_carries_sheets_in_the_background(web):
    import asyncio

    from bot.web import actions
    web.cog.service.fold_sheet_candidates.return_value = [_puzzle(51, "Mole")]
    carried = AsyncMock(return_value={
        "ok": True, "group": "Round One", "file_url": "FILEURL", "moved": ["Mole"],
        "failed": []})
    with patch("bot.core.sheet_ops.fold_sheets", carried):
        resp = await web.client.post(
            "/api/tag_groups/5/consolidate",
            json={"destination_tag_group_id": 6, "move_placed_sheets": True})
        assert resp.status_code == 200
        assert (await resp.get_json())["sheets"] == 1
        await asyncio.gather(*list(actions._SHEET_TASKS))

    assert web.cog.service.fold_sheet_candidates.call_args.kwargs == {"move_placed": True}
    assert carried.await_args.args[2:] == (5, 6)
    assert carried.await_args.kwargs == {"move_placed": True}


@pytest.mark.asyncio
async def test_a_fold_with_no_sheets_to_carry_starts_no_task(web):
    with patch("bot.core.sheet_ops.fold_sheets", AsyncMock()) as carried:
        await web.client.post("/api/tag_groups/5/consolidate",
                              json={"destination_tag_group_id": 6})
    carried.assert_not_awaited()
    assert web.cog.service.fold_sheet_candidates.call_args.kwargs == {"move_placed": False}


# --- extract: a file of its own too (13 December rule 1's offer) --------------

@pytest.mark.asyncio
async def test_extract_gives_the_group_its_own_file_only_when_asked_and_it_shares_one(web):
    moved = AsyncMock(return_value={"ok": True, "url": "NEWURL", "moved": [50]})
    with patch("bot.core.sheet_ops.group_own_file", moved):
        web.cog.service.groups_sharing_file = MagicMock(return_value=[DEST])
        # Not asked: nothing moves, and the reply is as it always was.
        resp = await web.client.post("/api/tag_groups/5/extract-category")
        assert (await resp.get_json()) == {"ok": True, "category_name": "Spies"}
        moved.assert_not_awaited()

        resp = await web.client.post("/api/tag_groups/5/extract-category",
                                     json={"own_file": True})
        assert (await resp.get_json()) == {
            "ok": True, "category_name": "Spies", "own_file": {"ok": True, "url": "NEWURL"}}
        assert moved.await_args.args[2] == 5

        # Asked, but its file is its alone: nothing to do.
        moved.reset_mock()
        web.cog.service.groups_sharing_file.return_value = []
        resp = await web.client.post("/api/tag_groups/5/extract-category",
                                     json={"own_file": True})
        assert (await resp.get_json()) == {"ok": True, "category_name": "Spies"}
        moved.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_refused_own_file_does_not_undo_the_category(web):
    web.cog.service.groups_sharing_file = MagicMock(return_value=[DEST])
    with patch("bot.core.sheet_ops.group_own_file",
               AsyncMock(return_value={"ok": False, "reason": "solved"})):
        resp = await web.client.post("/api/tag_groups/5/extract-category",
                                     json={"own_file": True})
    assert resp.status_code == 200
    body = await resp.get_json()
    assert body["category_name"] == "Spies"
    assert body["own_file"]["ok"] is False and body["own_file"]["error"] == "solved"


# --------------------------------------------- the convert-to-feeder preview

async def _convert_preview(web, *, used, group=META):
    from bot.store import PuzzleJsonDb, TagGroupJsonDb

    target = _puzzle(50, "Spies (meta)")
    target.is_target = True
    PuzzleJsonDb.get_by_attr.return_value = target
    TagGroupJsonDb.get_by_attr.side_effect = (
        lambda **kw: group if kw == {"target_puzzle_id": 50} else None)
    web.cog.service.feeders_orphaned_by_convert = MagicMock(return_value=[_puzzle(51, "Mole")])
    web.cog.service.group_chat_used = AsyncMock(return_value=used)
    with patch("bot.web.actions._visible_hunt_for_puzzle",
               AsyncMock(return_value=(make_hunt_ctx(), None))):
        resp = await web.client.get("/api/puzzles/50/convert-to-feeder/preview")
    assert resp.status_code == 200
    return await resp.get_json()


@pytest.mark.asyncio
@pytest.mark.parametrize("used", [True, False])
async def test_convert_preview_says_whether_the_general_chat_is_used(web, used):
    assert await _convert_preview(web, used=used) == {
        "orphan_count": 1, "orphan_feeders": [{"id": 51, "name": "Mole"}], "chat_used": used}
    assert web.cog.service.group_chat_used.await_args.args[1] is META


@pytest.mark.asyncio
async def test_convert_preview_of_a_target_with_no_group_has_no_chat(web):
    assert (await _convert_preview(web, used=True, group=None))["chat_used"] is False


# ------------------------------------- what a change that worked left undone

def _leaves_undone(text, result=None, error=None):
    async def call(*_args, warnings, **_kwargs):
        warnings.append(text)
        if error is not None:
            raise error
        return result
    return call


@pytest.mark.asyncio
async def test_extract_and_fold_pass_on_what_was_left_undone(web):
    category = MagicMock()
    category.name = "Spies"
    web.cog.service.extract_target_to_category = _leaves_undone("no chat yet", category)
    resp = await web.client.post("/api/tag_groups/5/extract-category")
    assert (await resp.get_json())["sheet_warning"] == "no chat yet"

    web.cog.service.consolidate_to = _leaves_undone("the category stays")
    resp = await web.client.post("/api/tag_groups/5/consolidate",
                                 json={"destination_tag_group_id": 6})
    assert (await resp.get_json())["sheet_warning"] == "the category stays"


@pytest.mark.asyncio
@pytest.mark.parametrize("sheet_failed", [False, True])
async def test_convert_passes_on_a_chat_that_would_not_delete(web, sheet_failed):
    from bot.core.errors import SheetRefreshError
    error = SheetRefreshError(failed_group_ids=[9]) if sheet_failed else None
    web.cog.service.convert_to_puzzle = _leaves_undone("the chat is still there", 0, error)
    import bot.store as store
    store.PuzzleJsonDb.get_by_attr.return_value = MagicMock(id=50, is_target=True)
    with patch("bot.web.actions._visible_hunt_for_puzzle",
               AsyncMock(return_value=(make_hunt_ctx(), None))), \
         patch("bot.web.actions.convert_lock_ids", return_value=[50]):
        resp = await web.client.post("/api/puzzles/50/convert-to-feeder")
    warning = (await resp.get_json())["sheet_warning"]
    assert warning.endswith("the chat is still there")
    assert ("failed to refresh" in warning) is sheet_failed
