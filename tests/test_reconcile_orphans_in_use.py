"""`!reconcile apply orphans` never deletes a channel that is in use.

The orphan list is as old as the run plus the wait for a confirm. A puzzle or a
group made meanwhile owns a channel that is on it.
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import category_layout
from bot.core.locks import hunt_create_lock
from bot.core.reconcile import ReconcileReport
from tests.conftest import make_hunt_ctx, make_web_app
from tests.fake_guild import World, puzzles_cog, replies, typed_in

SOMEONE = 7
PLUM, FERN, ELM = 1, 2, 3


@pytest.fixture
def settle():
    """category_order's steps, the last of a run before the orphans are listed.
    Set its side_effect to do something while the run is going."""
    with patch("bot.core.puzzle_service.category_order.settle",
               AsyncMock(return_value=False)) as settle, \
            patch("bot.core.puzzle_service.category_order.settle_voice",
                  AsyncMock(return_value=False)):
        yield settle


def _world():
    w = World()
    w.plum = w.group(PLUM, "Plum")
    w.home = next(c for c in w.guild.categories if c.id == w.plum.category_id)
    w.strays = [w.guild.channel(f"stray-{i}", w.home) for i in range(3)]
    return w


def _names(w):
    return {c.name for c in w.guild.channels}


async def _apply_orphans(w, while_asked=lambda: None):
    """The command, with *while_asked* run while its question stands."""
    async def confirm(ctx, text):
        while_asked()
        return True

    with puzzles_cog(w) as cog:
        cog._confirm_destructive = confirm
        ctx = await typed_in(w, cog, w.guild.get_channel(w.hunt.channel_id))
        await cog.reconcile.callback(cog, ctx, "apply", "orphans", "discord")
        return replies(ctx)


async def test_a_puzzle_and_a_group_recorded_before_the_confirm_keep_their_channels(settle):
    w = _world()
    taken, chat, stray = w.strays

    def made():
        w.puzzle(50, "Date", w.home, {PLUM: "feeds"}).channel_id = taken.id
        w.group_row(FERN, "Fern", category=None, chat=chat)

    said = await _apply_orphans(w, made)

    assert "3 orphan channels" in said[0]           # all three were listed
    assert {taken.name, chat.name} <= _names(w)
    assert stray.name not in _names(w)
    assert said[1:] == [
        ":white_check_mark: Deleted 1 orphan(s). 2 channels were kept: in use now."]


async def test_what_is_made_during_the_run_keeps_its_channels(settle):
    w = _world()

    async def made(*_args, **_kw):
        w.puzzle(50, "Date", w.home, {PLUM: "feeds"})
        w.group(FERN, "Fern", home=w.home, posts=[SOMEONE])
        return False
    settle.side_effect = made

    said = await _apply_orphans(w)

    assert "6 orphan channels" in said[0]
    assert {"date", "fern", "fern-general"} <= _names(w)
    assert not any(name.startswith("stray") for name in _names(w))
    assert said[1:] == [
        ":white_check_mark: Deleted 3 orphan(s). 3 channels were kept: in use now."]


async def test_a_channel_that_became_the_hunts_general_is_kept(settle):
    w = _world()

    def moved():
        w.hunt.channel_id = w.strays[0].id
    said = await _apply_orphans(w, moved)
    assert {n for n in _names(w) if n.startswith("stray")} == {"stray-0"}
    assert said[1:] == [
        ":white_check_mark: Deleted 2 orphan(s). 1 channel was kept: in use now."]


async def test_true_orphans_all_go(settle):
    w = _world()
    said = await _apply_orphans(w)
    assert not any(name.startswith("stray") for name in _names(w))
    assert all(w.guild.get_channel(p.channel_id) for p in w.puzzles)
    assert "plum-general" in _names(w)
    assert said[1:] == [":white_check_mark: Deleted 3 orphan(s)."]


@pytest.mark.parametrize("dao, method", [
    ("puzzle_db", "get_solved_by_channel_ids"), ("group_db", "get_chat_owners"),
    ("hunt_db", "recorded_channel_ids")])
async def test_when_the_check_fails_nothing_is_deleted(settle, dao, method):
    w = _world()
    before = {c.id for c in w.guild.channels}

    def broken():
        getattr(getattr(w, dao), method).side_effect = RuntimeError("database gone")
    said = await _apply_orphans(w, broken)
    assert {c.id for c in w.guild.channels} == before
    assert said[1:] == [
        ":white_check_mark: Deleted 0 orphan(s). :warning: I couldn't check what is in use, "
        "so nothing more was deleted. Run it again to finish."]


async def test_a_failed_check_leaves_the_tabs_too():
    w = _world()
    sheets = MagicMock(delete_sheet_tab=AsyncMock())
    w.group_db.get_chat_owners.side_effect = RuntimeError("database gone")
    with w.patched(), patch.object(w.svc, "_gsheet_cog", return_value=sheets):
        report = MagicMock(orphan_channels=[(w.strays[0].id, "stray-0")],
                           orphan_tabs=[(5, "Old")], in_use_channels=[])
        assert await w.svc.delete_orphans(w.guild, w.hunt, report) == (0, 0)
    sheets.delete_sheet_tab.assert_not_awaited()


async def test_a_puzzle_still_being_made_is_waited_for():
    """Its channel is in Discord and its row does not have it yet: whoever makes
    it holds the hunt's create lock until it does."""
    w = _world()
    report = MagicMock(orphan_channels=[(ch.id, ch.name) for ch in w.strays],
                       orphan_tabs=[], in_use_channels=[])
    with w.patched():
        async with hunt_create_lock(w.hunt.id):
            deleting = asyncio.create_task(w.svc.delete_orphans(w.guild, w.hunt, report))
            for _ in range(5):
                await asyncio.sleep(0)
            w.puzzle(50, "Date", w.home, {PLUM: "feeds"}).channel_id = w.strays[0].id
        assert await deleting == (2, 0)
    assert w.guild.get_channel(w.strays[0].id) is not None


async def test_the_locks_are_free_between_two_deletes():
    w = _world()
    report = MagicMock(orphan_channels=[(ch.id, ch.name) for ch in w.strays],
                       orphan_tabs=[], in_use_channels=[])
    left_when_in = []
    with w.patched():
        deleting = asyncio.create_task(w.svc.delete_orphans(w.guild, w.hunt, report))
        await asyncio.sleep(0)
        async with hunt_create_lock(w.hunt.id), category_layout.layout_lock:
            left_when_in.append(sum(n.startswith("stray") for n in _names(w)))
        assert await deleting == (3, 0)
    assert left_when_in == [2]


async def test_the_dashboard_keeps_them_and_says_how_many(settle):
    """The real route over the real service."""
    w = _world()

    async def made(*_args, **_kw):
        w.puzzle(50, "Date", w.home, {PLUM: "feeds"})
        return False
    settle.side_effect = made
    cog = MagicMock(service=w.svc)
    client = make_web_app("actions", cog=cog).test_client()
    route_ctx = AsyncMock(return_value=(make_hunt_ctx(), w.hunt, cog, w.guild, None))
    with w.patched(), patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}), \
            patch("bot.web.actions._route_ctx", route_ctx), \
            patch("bot.web.actions._visible_hunt_by_uid", MagicMock()), \
            patch("bot.web.actions._audit", AsyncMock()):
        async def post():
            resp = await client.post(
                "/api/hunts/U1/reconcile?mode=apply-orphans&part=discord",
                json={"confirmed_orphans": ["date", *(ch.name for ch in w.strays)]})
            assert resp.status_code == 200, await resp.get_data()
            return await resp.get_json()
        first = await post()
        w.strays.append(w.guild.channel("stray-3", w.home))
        w.group_db.get_chat_owners.side_effect = RuntimeError("database gone")
        second = await post()

    assert (first["deleted"], first["kept_channels"], first["in_use_unknown"]) == (3, 1, False)
    assert first["orphan_channels"] == []     # none left, and none offered again
    assert first["failed"] == 0
    assert "date" in _names(w)
    assert (second["deleted"], second["kept_channels"], second["in_use_unknown"]) == (0, 0, True)
    assert "stray-3" in _names(w)


def _refuse(w, channel):
    """Discord refuses to delete *channel*."""
    w.guild.get_channel(channel.id).delete = AsyncMock(side_effect=RuntimeError("Missing Access"))


async def test_only_a_refused_channel_stays_listed():
    w = _world()
    _refuse(w, w.strays[1])
    report = ReconcileReport(orphan_channels=[(ch.id, ch.name) for ch in w.strays])
    with w.patched():
        assert await w.svc.delete_orphans(w.guild, w.hunt, report, part="discord") == (2, 1)
    assert report.orphan_channels == [(w.strays[1].id, "stray-1")]


async def test_a_channel_already_gone_is_not_left_listed():
    w = _world()
    report = ReconcileReport(orphan_channels=[(987654, "long-gone")])
    with w.patched():
        assert await w.svc.delete_orphans(w.guild, w.hunt, report, part="discord") == (0, 0)
    assert report.orphan_channels == []


async def test_the_dashboard_says_what_could_not_be_deleted(settle):
    """The real route over the real service."""
    w = _world()
    _refuse(w, w.strays[1])
    cog = MagicMock(service=w.svc)
    client = make_web_app("actions", cog=cog).test_client()
    route_ctx = AsyncMock(return_value=(make_hunt_ctx(), w.hunt, cog, w.guild, None))
    with w.patched(), patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}), \
            patch("bot.web.actions._route_ctx", route_ctx), \
            patch("bot.web.actions._visible_hunt_by_uid", MagicMock()), \
            patch("bot.web.actions._audit", AsyncMock()):
        resp = await client.post("/api/hunts/U1/reconcile?mode=apply-orphans&part=discord",
                                 json={"confirmed_orphans": [ch.name for ch in w.strays]})
        body = await resp.get_json()
    assert resp.status_code == 200
    assert (body["deleted"], body["failed"]) == (2, 1)
    assert [c["name"] for c in body["orphan_channels"]] == ["stray-1"]
