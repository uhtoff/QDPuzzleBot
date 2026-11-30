"""Usage labels inside background per-hunt work (load monitoring, spec section 1):
Drive-share startup reconcile, Drive-share listeners and spawned tasks, and the
archive-to-hub run. Each test uses two hunts so a label stuck on the first, or
one left unset, disagrees with the expected pair."""
from unittest.mock import AsyncMock, MagicMock, patch

from bot.core import drive_sharing, hub_archive_run, hunt_archive, usage
from tests.conftest import make_hunt


def _guild(gid):
    g = MagicMock()
    g.id = gid
    g.chunked = True
    return g


def _bot(*guilds):
    bot = MagicMock()
    by_id = {g.id: g for g in guilds}
    bot.get_guild.side_effect = lambda gid: by_id.get(gid)
    return bot


def _recorder():
    seen = []

    async def record(*args, **kwargs):
        seen.append(usage.current_labels())

    return seen, record


async def test_startup_reconcile_labels_each_hunt_with_its_guild():
    a, b = _guild(100), _guild(200)
    h1, h2 = make_hunt(id=1, uid="huntA"), make_hunt(id=2, uid="")
    seen, record = _recorder()
    with patch("bot.core.drive_sharing.HuntJsonDb") as hdb, \
            patch("bot.core.drive_sharing.sync_hunt_shares", new=AsyncMock(side_effect=record)):
        hdb.get_all_active_with_guild.return_value = [(h1, 100), (h2, 200)]
        await drive_sharing.reconcile_active_hunts(_bot(a, b))
    assert seen == [("100", "huntA"), ("200", "id:2")]
    assert usage.current_labels() == ("none", "none")


async def test_member_join_labels_each_hunt(monkeypatch):
    monkeypatch.setattr(drive_sharing, "linking_enabled", lambda: True)
    guild = _guild(300)
    member = MagicMock()
    member.id = 5
    member.bot = False
    member.roles = []
    member.guild = guild
    seen, record = _recorder()
    with patch("bot.core.drive_sharing.GoogleLinkDb") as ldb, \
            patch("bot.core.drive_sharing.HuntJsonDb") as hdb, \
            patch("bot.core.drive_sharing.ensure_user_hunt_shared", new=AsyncMock(side_effect=record)):
        ldb.get.return_value = {"google_email": "a@example.com"}
        hdb.get_active_for_guild.return_value = [make_hunt(id=1, uid="j1", role_id=0),
                                                 make_hunt(id=2, uid="j2", role_id=0)]
        await drive_sharing.on_member_join(MagicMock(), member)
    assert seen == [("300", "j1"), ("300", "j2")]


async def test_spawned_task_keeps_callers_usage_labels_only():
    seen = {}

    async def probe():
        seen["labels"] = usage.current_labels()

    with usage.usage_context(guild=7, hunt="h7"):
        task = drive_sharing._spawn(probe(), "probe")
    assert task is not None
    await task
    assert seen["labels"] == ("7", "h7")


async def test_scheduled_hunt_work_is_labelled_with_that_hunt():
    seen, record = _recorder()
    with patch("bot.core.drive_sharing.sync_hunt_shares", new=AsyncMock(side_effect=record)):
        t1 = drive_sharing.schedule_sync_hunt_shares(MagicMock(), make_hunt(id=1, uid="s1"),
                                                     guild=_guild(11))
        t2 = drive_sharing.schedule_sync_hunt_shares(MagicMock(), {"id": 2, "uid": ""},
                                                     guild=_guild(22))
        assert t1 is not None and t2 is not None
        await t1
        await t2
    assert seen == [("11", "s1"), ("22", "id:2")]


async def test_archive_to_hub_run_is_labelled_with_team_guild_and_hunt():
    seen = []

    async def archive(*args, **kwargs):
        seen.append(usage.current_labels())
        return hunt_archive.HuntArchiveReport(final_name="H", hub_channel_id=1)

    service = MagicMock()
    service.archive_hunt_to_hub = AsyncMock(side_effect=archive)
    hub = MagicMock()
    hub.get_channel.return_value = None
    with patch.object(hub_archive_run, "PuzzleJsonDb") as pdb, \
            patch.object(hub_archive_run.multi_team, "on_team_archived", new=AsyncMock()):
        pdb.get_all_from_hunt.return_value = []
        for gid, hunt in ((41, make_hunt(id=1, uid="a1")), (42, make_hunt(id=2, uid="a2"))):
            await hub_archive_run.run_archive_to_hub(
                MagicMock(), service, _guild(gid), hunt, MagicMock(), hub, MagicMock(),
                status_channel=None)
    assert seen == [("41", "a1"), ("42", "a2")]
    assert usage.current_labels() == ("none", "none")
