"""Unit tests for bot/core/drive_sharing.py (mocked Drive cog and DAOs)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from googleapiclient.errors import HttpError

from bot.core import drive_sharing
from bot.core.puzzle_service import PuzzleService
from tests.conftest import make_hunt


def _http_error(status: int, content: bytes = b"{}") -> HttpError:
    resp = MagicMock()
    resp.status = status
    resp.reason = "err"
    return HttpError(resp, content)


def _make_bot(gsheet_cog=None, guilds=None):
    bot = MagicMock()
    bot.get_cog.side_effect = lambda name: gsheet_cog if name == "GoogleSheets" else None
    guild_map = {g.id: g for g in (guilds or [])}
    bot.get_guild.side_effect = lambda gid: guild_map.get(gid)
    return bot


def _make_member(user_id: int, *, role_ids=(), is_bot=False, guild=None):
    m = MagicMock()
    m.id = user_id
    m.bot = is_bot
    m.roles = [SimpleNamespace(id=rid) for rid in role_ids]
    m.guild = guild
    return m


class _AnyBot:
    def __eq__(self, other):
        return True


_ANY_BOT = _AnyBot()

# The real access re-check, kept before the autouse stub below replaces it.
_REAL_USER_MAY_SHARE = drive_sharing._user_may_share


@pytest.fixture(autouse=True)
def _access_still_holds():
    """Sharing tests build bots without guilds; the post-share access re-check
    would revoke every share they make. Stub it to "still allowed"; tests of
    the re-check patch it again or call _REAL_USER_MAY_SHARE."""
    with patch("bot.core.drive_sharing._user_may_share", return_value=True):
        yield


def _set_linking(monkeypatch, on: bool):
    """Google linking is on when the three google_oauth_* web settings are
    set (config.web_google_oauth_enabled, the routes' flag)."""
    from bot.utils import config
    monkeypatch.setattr(config, "web_google_oauth_client_id", "gid" if on else "")
    monkeypatch.setattr(config, "web_google_oauth_client_secret", "gsecret" if on else "")
    monkeypatch.setattr(config, "web_google_oauth_redirect_uri",
                        "https://dash.test/api/auth/google/callback" if on else "")


@pytest.fixture(autouse=True)
def _linking_on(monkeypatch):
    """Sharing runs only while Google linking is configured; on by default
    here, since CI's config has none of it."""
    _set_linking(monkeypatch, True)


@pytest.fixture(autouse=True)
def _reset_cooldowns():
    drive_sharing._failed_cooldowns.clear()
    yield
    drive_sharing._failed_cooldowns.clear()


# --- hunt_share_targets ------------------------------------------------------

def test_hunt_share_targets_files_mode_prefers_folder():
    h = make_hunt(google_sheet_id="REF1", solved_sheet_id="")
    h.sheet_mode = "files"
    h.drive_folder_id = "FOLD1"
    assert drive_sharing.hunt_share_targets(h) == ["FOLD1"]


def test_hunt_share_targets_files_mode_fallback_without_folder():
    # A files hunt has no solved spreadsheet (make_hunt's default has one).
    h = make_hunt(google_sheet_id="REF1", solved_sheet_id="")
    h.sheet_mode = "files"
    h.drive_folder_id = ""
    assert drive_sharing.hunt_share_targets(h) == ["REF1"]


def test_hunt_share_targets_go_by_what_the_hunt_has_not_its_mode():
    """Stage 2 (2026-12-24). A hunt with a folder shares the folder; one without
    shares its spreadsheets, the solved one included, whatever its mode says
    (a hunt switched from tabs keeps its solved spreadsheet)."""
    kept = make_hunt(google_sheet_id="LIVE1", solved_sheet_id="SOLVED1")
    kept.sheet_mode, kept.drive_folder_id = "files", ""
    assert drive_sharing.hunt_share_targets(kept) == ["LIVE1", "SOLVED1"]
    foldered = make_hunt(google_sheet_id="LIVE1", solved_sheet_id="")
    foldered.sheet_mode, foldered.drive_folder_id = "tabs", "F1"
    assert drive_sharing.hunt_share_targets(foldered) == ["F1"]
    # A solved spreadsheet kept from the hunt's tabs days is not in the folder:
    # sharing the folder does not share it, so it is shared too.
    both = make_hunt(google_sheet_id="LIVE1", solved_sheet_id="SOLVED1")
    both.sheet_mode, both.drive_folder_id = "files", "F1"
    assert drive_sharing.hunt_share_targets(both) == ["F1", "SOLVED1"]


def test_hunt_share_targets_tabs_mode_includes_solved_when_present():
    h = make_hunt(google_sheet_id="LIVE1", solved_sheet_id="SOLVED1")
    h.sheet_mode = "tabs"
    assert drive_sharing.hunt_share_targets(h) == ["LIVE1", "SOLVED1"]

    h2 = make_hunt(google_sheet_id="LIVE1", solved_sheet_id="")
    h2.sheet_mode = "tabs"
    assert drive_sharing.hunt_share_targets(h2) == ["LIVE1"]


def test_hunt_share_targets_archived_hunt_returns_empty():
    h = make_hunt(google_sheet_id="LIVE1", solved_sheet_id="SOLVED1", archived=True)
    assert drive_sharing.hunt_share_targets(h) == []
    assert drive_sharing.hunt_share_targets({
        "archived": 1, "sheet_mode": "files", "drive_folder_id": "F1",
    }) == []


def test_hunt_share_targets_accepts_web_dict():
    assert drive_sharing.hunt_share_targets({
        "id": 5, "archived": 0, "sheet_mode": "files",
        "drive_folder_id": "F5", "google_sheet_id": "S5",
    }) == ["F5"]


# --- ensure_user_hunt_shared -------------------------------------------------

async def test_ensure_user_hunt_shared_noops_for_unlinked_user():
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock()
    bot = _make_bot(gsheet)
    hunt = make_hunt(id=10, google_sheet_id="S10")

    with patch("bot.core.drive_sharing.GoogleLinkDb") as gldb, \
            patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        gldb.get.return_value = None
        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 111)

    gsheet.share_user_writer.assert_not_awaited()
    dsdb.upsert.assert_not_called()


async def test_ensure_user_hunt_shared_shares_once_then_cache_hits():
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock(return_value="PERM1")
    bot = _make_bot(gsheet)
    # solved_sheet_id="": a files hunt has no solved spreadsheet (make_hunt's
    # default has one, and since stage 2 a hunt that has both shares both).
    hunt = make_hunt(id=10, google_sheet_id="S10", solved_sheet_id="")
    hunt.sheet_mode = "files"
    hunt.drive_folder_id = "FOLD10"

    stored = {}

    def fake_get(uid, fid):
        return stored.get((uid, fid))

    def fake_upsert(hid, uid, fid, email, perm_id):
        stored[(uid, fid)] = {
            "hunt_id": hid, "discord_user_id": uid, "drive_file_id": fid,
            "google_email": email, "permission_id": perm_id,
        }

    with patch("bot.core.drive_sharing.GoogleLinkDb") as gldb, \
            patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        gldb.get.return_value = {"discord_user_id": 111, "google_email": "alice@example.com"}
        dsdb.get.side_effect = fake_get
        dsdb.upsert.side_effect = fake_upsert

        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 111)
        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 111)

    gsheet.share_user_writer.assert_awaited_once_with("FOLD10", "alice@example.com")
    assert stored[(111, "FOLD10")]["permission_id"] == "PERM1"


async def test_ensure_user_hunt_shared_replaces_stale_email():
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock(return_value="PERM_NEW")
    gsheet.unshare_permission = AsyncMock()
    bot = _make_bot(gsheet)
    hunt = make_hunt(id=10, google_sheet_id="S10", solved_sheet_id="")

    with patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        dsdb.get.return_value = {
            "hunt_id": 10, "discord_user_id": 111, "drive_file_id": "S10",
            "google_email": "old@example.com", "permission_id": "PERM_OLD",
        }
        dsdb.has_other_user_share.return_value = False

        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 111, email="new@example.com")

    dsdb.delete_for_user_file.assert_called_once_with(111, "S10", email="old@example.com")
    gsheet.unshare_permission.assert_awaited_once_with("S10", "PERM_OLD")
    gsheet.share_user_writer.assert_awaited_once_with("S10", "new@example.com")
    dsdb.upsert.assert_called_once_with(10, 111, "S10", "new@example.com", "PERM_NEW")


@pytest.mark.parametrize("error, ttl", [
    (_http_error(403, b'{"error": {"errors": [{"reason": "insufficientFilePermissions"}]}}'),
     drive_sharing._PERMANENT_COOLDOWN_SECONDS),
    (_http_error(403, b'{"error": {"errors": [{"reason": "sharingRateLimitExceeded"}]}}'),
     drive_sharing._TRANSIENT_COOLDOWN_SECONDS),
    (_http_error(403, b'{"error": {"errors": [{"reason": "userRateLimitExceeded"}]}}'),
     drive_sharing._TRANSIENT_COOLDOWN_SECONDS),
])
async def test_a_403_rate_limit_backs_off_briefly_a_refusal_for_longer(error, ttl):
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock(side_effect=error)
    hunt = make_hunt(id=10, google_sheet_id="S10", solved_sheet_id="")

    with patch("bot.core.drive_sharing.DriveShareDb") as dsdb, \
            patch("bot.core.drive_sharing._remember_failure") as remember:
        dsdb.get.return_value = None
        await drive_sharing.ensure_user_hunt_shared(_make_bot(gsheet), hunt, 111, email="a@example.com")

    remember.assert_called_once_with("S10", 111, "a@example.com", ttl)


async def test_ensure_user_hunt_shared_cools_down_after_http_error():
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock(side_effect=_http_error(400))
    bot = _make_bot(gsheet)
    hunt = make_hunt(id=10, google_sheet_id="S10", solved_sheet_id="")

    with patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        dsdb.get.return_value = None
        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 111, email="bad@example.com")
        # Second call inside cooldown window skips Drive completely.
        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 111, email="bad@example.com")
        assert gsheet.share_user_writer.await_count == 1

        # Clearing user cooldowns (as re-link does) allows retrying.
        drive_sharing.clear_user_cooldowns(111)
        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 111, email="bad@example.com")
        assert gsheet.share_user_writer.await_count == 2


# --- preshare_hunt -----------------------------------------------------------

async def test_preshare_hunt_respects_role_and_skips_bots():
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock(side_effect=["P1", "P2"])
    guild = MagicMock()
    guild.id = 999
    guild.chunked = True
    m_linked = _make_member(1, role_ids=(50,), guild=guild)
    m_bot = _make_member(2, role_ids=(50,), is_bot=True, guild=guild)
    m_unlinked = _make_member(3, role_ids=(50,), guild=guild)
    role = MagicMock()
    role.id = 50
    role.members = [m_linked, m_bot, m_unlinked]
    guild.get_role.return_value = role
    bot = _make_bot(gsheet, guilds=[guild])

    hunt = make_hunt(id=7, google_sheet_id="S7", solved_sheet_id="", role_id=50)
    hunt.sheet_mode = "files"
    hunt.drive_folder_id = "F7"

    with patch("bot.core.drive_sharing.GoogleLinkDb") as gldb, \
            patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        gldb.get_many.return_value = {1: "alice@example.com"}
        dsdb.get.return_value = None
        await drive_sharing.preshare_hunt(bot, hunt, guild=guild)

    # Bot member 2 must never be queried; only 1 and 3 are eligible.
    gldb.get_many.assert_called_once_with([1, 3])
    gsheet.share_user_writer.assert_awaited_once_with("F7", "alice@example.com")


async def test_preshare_hunt_open_hunt_uses_all_non_bot_members():
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock(return_value="P1")
    guild = MagicMock()
    guild.id = 999
    guild.chunked = True
    guild.members = [_make_member(10, guild=guild), _make_member(11, is_bot=True, guild=guild)]
    bot = _make_bot(gsheet, guilds=[guild])
    hunt = make_hunt(id=8, google_sheet_id="S8", solved_sheet_id="", role_id=0)

    with patch("bot.core.drive_sharing.GoogleLinkDb") as gldb, \
            patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        gldb.get_many.return_value = {10: "bob@example.com"}
        dsdb.get.return_value = None
        await drive_sharing.preshare_hunt(bot, hunt, guild=guild)

    gldb.get_many.assert_called_once_with([10])
    gsheet.share_user_writer.assert_awaited_once_with("S8", "bob@example.com")


# --- revoke_user_active_shares ----------------------------------------------

async def test_revoke_user_active_shares_respects_other_discord_account():
    gsheet = MagicMock()
    gsheet.unshare_permission = AsyncMock()
    bot = _make_bot(gsheet)

    rows = [
        {"hunt_id": 1, "discord_user_id": 100, "drive_file_id": "F1",
         "google_email": "shared@example.com", "permission_id": "PERM1"},
        {"hunt_id": 2, "discord_user_id": 100, "drive_file_id": "F2",
         "google_email": "shared@example.com", "permission_id": "PERM2"},
    ]

    with patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        dsdb.list_active_for_user.return_value = rows
        dsdb.get.side_effect = rows
        # F1 still shared by an alt Discord account; F2 is not.
        dsdb.has_other_user_share.side_effect = [True, False]

        await drive_sharing.revoke_user_active_shares(bot, 100)

    assert dsdb.delete_for_user_file.call_count == 2
    gsheet.unshare_permission.assert_awaited_once_with("F2", "PERM2")


# --- Member event hooks -----------------------------------------------------

async def test_on_member_roles_changed_grants_and_revokes():
    guild = MagicMock()
    guild.id = 777
    before = _make_member(42, role_ids=(20,), guild=guild)
    after = _make_member(42, role_ids=(10,), guild=guild)
    guild.get_member.return_value = after  # the live member matches the event
    bot = _make_bot()

    h_added = make_hunt(id=1, role_id=10, google_sheet_id="S1", solved_sheet_id="")
    h_removed = make_hunt(id=2, role_id=20, google_sheet_id="S2", solved_sheet_id="")

    with patch("bot.core.drive_sharing.HuntJsonDb") as hdb, \
            patch("bot.core.drive_sharing.GoogleLinkDb") as gldb, \
            patch("bot.core.drive_sharing.ensure_user_hunt_shared", new=AsyncMock()) as ensure_mock, \
            patch("bot.core.drive_sharing.revoke_user_active_shares", new=AsyncMock()) as revoke_mock:
        hdb.get_active_for_guild.return_value = [h_added, h_removed]
        gldb.get.return_value = {"discord_user_id": 42, "google_email": "a@example.com"}

        await drive_sharing.on_member_roles_changed(bot, before, after, {10}, {20})

    ensure_mock.assert_awaited_once_with(bot, h_added, 42, email="a@example.com")
    revoke_mock.assert_awaited_once_with(bot, 42, hunt_id=2)


async def test_a_late_role_removal_does_not_revoke_once_the_role_is_back():
    """Role-change events can be handled out of order; the removal's own
    snapshot says the role is gone, the live member says it was given back."""
    guild = MagicMock()
    guild.id = 777
    before = _make_member(42, role_ids=(20, 30), guild=guild)
    after = _make_member(42, role_ids=(), guild=guild)
    guild.get_member.return_value = _make_member(42, role_ids=(20,), guild=guild)
    restored = make_hunt(id=2, role_id=20, google_sheet_id="S2", solved_sheet_id="")
    still_gone = make_hunt(id=3, role_id=30, google_sheet_id="S3", solved_sheet_id="")

    with patch("bot.core.drive_sharing.HuntJsonDb") as hdb, \
            patch("bot.core.drive_sharing.revoke_user_active_shares", new=AsyncMock()) as revoke_mock:
        hdb.get_active_for_guild.return_value = [restored, still_gone]
        await drive_sharing.on_member_roles_changed(_make_bot(), before, after, set(), {20, 30})

    revoke_mock.assert_awaited_once_with(_ANY_BOT, 42, hunt_id=3)


async def test_a_role_removal_for_a_member_who_then_left_still_revokes():
    guild = MagicMock()
    guild.id = 777
    guild.get_member.return_value = None
    before = _make_member(42, role_ids=(20,), guild=guild)
    after = _make_member(42, role_ids=(), guild=guild)
    hunt = make_hunt(id=2, role_id=20, google_sheet_id="S2", solved_sheet_id="")

    with patch("bot.core.drive_sharing.HuntJsonDb") as hdb, \
            patch("bot.core.drive_sharing.revoke_user_active_shares", new=AsyncMock()) as revoke_mock:
        hdb.get_active_for_guild.return_value = [hunt]
        await drive_sharing.on_member_roles_changed(_make_bot(), before, after, set(), {20})

    revoke_mock.assert_awaited_once_with(_ANY_BOT, 42, hunt_id=2)


# --- Revoking everything on a file that outlived its hunt ----------------------

async def test_revoke_file_shares_revokes_each_permission_once_and_drops_its_rows():
    gsheet = MagicMock()
    gsheet.unshare_permission = AsyncMock(side_effect=[None, _http_error(500)])
    bot = _make_bot(gsheet)
    rows = [
        # Two Discord users on one Google account share one permission.
        {"discord_user_id": 1, "drive_file_id": "F", "google_email": "a@example.com", "permission_id": "PA"},
        {"discord_user_id": 2, "drive_file_id": "F", "google_email": "a@example.com", "permission_id": "PA"},
        {"discord_user_id": 3, "drive_file_id": "F", "google_email": "b@example.com", "permission_id": "PB"},
    ]
    with patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        dsdb.list_for_file.return_value = rows
        left = await drive_sharing.revoke_file_shares(bot, "F")

    assert [c.args for c in gsheet.unshare_permission.await_args_list] == [("F", "PA"), ("F", "PB")]
    assert [c.args[:2] for c in dsdb.delete_for_user_file.call_args_list] == [(1, "F"), (2, "F")]
    assert left == ["PB"]


# --- PuzzleService hook sanity ----------------------------------------------

async def test_create_hunt_solved_sheet_schedules_preshare():
    gsheet = MagicMock()
    gsheet.create_solved_sheet = AsyncMock(return_value="SOLVED_NEW")
    bot = _make_bot(gsheet)
    service = PuzzleService(bot)
    hunt = make_hunt(id=5, google_sheet_id="LIVE5", solved_sheet_id="")

    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
            patch("bot.core.puzzle_service.drive_sharing.schedule_preshare_hunt") as sched:
        sid = await service.create_hunt_solved_sheet(hunt)

    assert sid == "SOLVED_NEW"
    hdb.commit.assert_called_once_with(hunt)
    sched.assert_called_once_with(bot, hunt)


# --- Revoke order: Drive first, ledger second ---------------------------------

async def test_revoke_keeps_record_when_drive_revoke_fails():
    gsheet = MagicMock()
    gsheet.unshare_permission = AsyncMock(side_effect=[_http_error(500), None])
    bot = _make_bot(gsheet)
    rows = [
        {"hunt_id": 1, "discord_user_id": 100, "drive_file_id": "F1",
         "google_email": "a@example.com", "permission_id": "PERM1"},
        {"hunt_id": 1, "discord_user_id": 100, "drive_file_id": "F2",
         "google_email": "a@example.com", "permission_id": "PERM2"},
    ]

    with patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        dsdb.list_active_for_user.return_value = rows
        dsdb.get.side_effect = rows
        dsdb.has_other_user_share.return_value = False

        await drive_sharing.revoke_user_active_shares(bot, 100)

    # F1's revoke failed, so its row (the only record of PERM1) survives;
    # F2's succeeded, so only F2's row goes.
    dsdb.delete_for_user_file.assert_called_once_with(100, "F2", email="a@example.com")


async def test_revoke_keeps_record_without_sheets_cog():
    bot = _make_bot(None)
    row = {"hunt_id": 1, "discord_user_id": 100, "drive_file_id": "F1",
           "google_email": "a@example.com", "permission_id": "PERM1"}

    with patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        dsdb.list_active_for_user.return_value = [row]
        dsdb.get.return_value = row
        dsdb.has_other_user_share.return_value = False

        await drive_sharing.revoke_user_active_shares(bot, 100)

    dsdb.delete_for_user_file.assert_not_called()


async def test_email_switch_keeps_old_record_when_old_revoke_fails():
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock(return_value="PERM_NEW")
    gsheet.unshare_permission = AsyncMock(side_effect=_http_error(500))
    bot = _make_bot(gsheet)
    hunt = make_hunt(id=10, google_sheet_id="S10", solved_sheet_id="")

    with patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        dsdb.get.return_value = {
            "hunt_id": 10, "discord_user_id": 111, "drive_file_id": "S10",
            "google_email": "old@example.com", "permission_id": "PERM_OLD",
        }
        dsdb.has_other_user_share.return_value = False

        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 111, email="new@example.com")
        # Inside the backoff window a second attempt does not touch Drive again.
        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 111, email="new@example.com")

    dsdb.delete_for_user_file.assert_not_called()
    gsheet.share_user_writer.assert_not_awaited()
    dsdb.upsert.assert_not_called()
    assert gsheet.unshare_permission.await_count == 1


# --- Background tasks do not inherit the caller's context ----------------------

async def test_spawned_task_does_not_see_callers_notify_channel():
    from bot.cogs import puzzles_gsheet

    seen = {}

    async def probe():
        seen["channel"] = puzzles_gsheet._current_notify_channel.get()
        seen["flag"] = puzzles_gsheet._notified_flag.get()

    channel_token = puzzles_gsheet._current_notify_channel.set(MagicMock(name="cmd-channel"))
    flag_token = puzzles_gsheet._notified_flag.set([False])
    try:
        task = drive_sharing._spawn(probe(), "probe")
        assert task is not None
        await task
    finally:
        puzzles_gsheet._current_notify_channel.reset(channel_token)
        puzzles_gsheet._notified_flag.reset(flag_token)

    assert seen == {"channel": None, "flag": None}


# --- Access re-check after a share is recorded ---------------------------------

async def test_share_is_revoked_when_access_was_lost_mid_share():
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock(return_value="PERM1")
    gsheet.unshare_permission = AsyncMock()
    bot = _make_bot(gsheet)
    hunt = make_hunt(id=10, google_sheet_id="S10", solved_sheet_id="")

    with patch("bot.core.drive_sharing.DriveShareDb") as dsdb, \
            patch("bot.core.drive_sharing._user_may_share", return_value=False) as may:
        dsdb.get.return_value = None
        dsdb.has_other_user_share.return_value = False
        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 111, email="a@example.com")

    may.assert_called_once_with(bot, 10, 111, "a@example.com")
    dsdb.upsert.assert_called_once_with(10, 111, "S10", "a@example.com", "PERM1")
    gsheet.unshare_permission.assert_awaited_once_with("S10", "PERM1")
    dsdb.delete_for_user_file.assert_called_once_with(111, "S10", email="a@example.com")


async def test_share_is_kept_when_access_still_holds():
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock(return_value="PERM1")
    gsheet.unshare_permission = AsyncMock()
    bot = _make_bot(gsheet)
    hunt = make_hunt(id=10, google_sheet_id="S10", solved_sheet_id="")

    with patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        dsdb.get.return_value = None
        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 111, email="a@example.com")

    gsheet.unshare_permission.assert_not_awaited()
    dsdb.delete_for_user_file.assert_not_called()


def _access_world(*, link_email="a@example.com", role_id=0, member_roles=(), in_guild=True,
                  archived=False, chunked=True):
    guild = MagicMock()
    guild.id = 555
    guild.chunked = chunked
    member = _make_member(111, role_ids=member_roles, guild=guild)
    guild.get_member.side_effect = lambda uid: member if in_guild and uid == 111 else None
    bot = _make_bot(guilds=[guild])
    hunt = make_hunt(id=10, role_id=role_id, archived=archived)
    link = {"discord_user_id": 111, "google_email": link_email} if link_email else None
    return bot, hunt, link


@pytest.mark.parametrize("world, expected", [
    ({}, True),                                               # open hunt, member, linked
    ({"role_id": 50, "member_roles": (50,)}, True),           # gated, holds the role
    ({"role_id": 50, "member_roles": (60,)}, False),          # gated, lacks the role
    ({"in_guild": False}, False),                             # left the guild
    # Member list not loaded: a miss can't say they left (the dashboard, which
    # fetches, already let them in), so the share isn't revoked on the spot.
    ({"in_guild": False, "chunked": False}, True),
    ({"in_guild": False, "chunked": False, "role_id": 50}, True),
    ({"link_email": None}, False),                            # unlinked
    ({"link_email": "other@example.com"}, False),             # re-linked elsewhere
    ({"archived": True}, False),                              # hunt archived
])
def test_user_may_share_reads_current_link_membership_and_role(world, expected):
    bot, hunt, link = _access_world(**world)
    with patch("bot.core.drive_sharing.GoogleLinkDb") as gldb, \
            patch("bot.core.drive_sharing.HuntJsonDb") as hdb:
        gldb.get.return_value = link
        hdb.get_by_attr.return_value = hunt
        hdb.guild_snowflake_for_hunt.return_value = 555
        assert _REAL_USER_MAY_SHARE(bot, 10, 111, "a@example.com") is expected


# --- Gating an open hunt revokes from users without the role -------------------

async def test_sync_hunt_shares_revokes_only_users_who_lost_access_then_preshares():
    bot = _make_bot(MagicMock())
    hunt = make_hunt(id=7, role_id=50, google_sheet_id="S7", solved_sheet_id="")
    rows = [
        {"hunt_id": 7, "discord_user_id": 1, "drive_file_id": "S7",
         "google_email": "keeps@example.com", "permission_id": "P1"},
        {"hunt_id": 7, "discord_user_id": 2, "drive_file_id": "S7",
         "google_email": "loses@example.com", "permission_id": "P2"},
    ]
    allowed = {(1, "keeps@example.com"): True, (2, "loses@example.com"): False}

    with patch("bot.core.drive_sharing.DriveShareDb") as dsdb, \
            patch("bot.core.drive_sharing._user_may_share",
                  side_effect=lambda _b, _h, uid, em: allowed[(uid, em)]), \
            patch("bot.core.drive_sharing.revoke_user_active_shares", new=AsyncMock()) as revoke, \
            patch("bot.core.drive_sharing.preshare_hunt", new=AsyncMock()) as preshare:
        dsdb.list_for_hunt.return_value = rows
        await drive_sharing.sync_hunt_shares(bot, hunt, guild="G")

    revoke.assert_awaited_once_with(bot, 2, hunt_id=7, email="loses@example.com")
    preshare.assert_awaited_once_with(bot, hunt, guild="G")


# --- Startup reconcile: catch changes missed while the bot was down ------------

def _guild(gid: int, *, chunked: bool):
    g = MagicMock()
    g.id = gid
    g.chunked = chunked
    return g


async def test_reconcile_syncs_only_hunts_whose_guild_has_its_members_loaded():
    ready, loading = _guild(100, chunked=True), _guild(200, chunked=False)
    bot = _make_bot(MagicMock(), guilds=[ready, loading])
    h_ready, h_loading, h_gone = make_hunt(id=1), make_hunt(id=2), make_hunt(id=3)

    with patch("bot.core.drive_sharing.HuntJsonDb") as hdb, \
            patch("bot.core.drive_sharing.sync_hunt_shares", new=AsyncMock()) as sync:
        hdb.get_all_active_with_guild.return_value = [
            (h_loading, 200), (h_gone, 300), (h_ready, 100),
        ]
        await drive_sharing.reconcile_active_hunts(bot)

    # An unloaded member list reads as "nobody is a member": syncing against it
    # would revoke every share. Same for a guild the bot cannot see right now.
    sync.assert_awaited_once_with(bot, h_ready, guild=ready)


async def test_reconcile_carries_on_after_one_hunt_fails():
    guild = _guild(100, chunked=True)
    bot = _make_bot(MagicMock(), guilds=[guild])
    first, second = make_hunt(id=1), make_hunt(id=2)

    with patch("bot.core.drive_sharing.HuntJsonDb") as hdb, \
            patch("bot.core.drive_sharing.sync_hunt_shares",
                  new=AsyncMock(side_effect=[RuntimeError("boom"), None])) as sync:
        hdb.get_all_active_with_guild.return_value = [(first, 100), (second, 100)]
        await drive_sharing.reconcile_active_hunts(bot)

    assert [c.args[1] for c in sync.await_args_list] == [first, second]


async def test_set_hunt_role_schedules_a_full_sync_not_just_a_preshare():
    service = PuzzleService(_make_bot())
    hunt = make_hunt(id=5, role_id=0)
    guild = MagicMock()
    team_role = MagicMock()
    team_role.id = 50

    with patch("bot.core.puzzle_service.HuntJsonDb"), \
            patch.object(service, "_resolve_gating_role", new=AsyncMock(return_value=team_role)), \
            patch.object(service, "_gating_overwrites", return_value={}), \
            patch.object(service, "_apply_gating_overwrites", new=AsyncMock(return_value=None)), \
            patch("bot.core.puzzle_service.drive_sharing.schedule_sync_hunt_shares") as sync, \
            patch("bot.core.puzzle_service.drive_sharing.schedule_preshare_hunt") as preshare:
        await service.set_hunt_role(guild, hunt, role_name="Team", requester=MagicMock())

    sync.assert_called_once_with(service.bot, hunt, guild=guild)
    preshare.assert_not_called()


# --- Linking switched off: nothing new is shared, revokes still run ----------

async def test_with_linking_off_no_path_shares_anything(monkeypatch):
    """Blanking the google_oauth_* settings hides the link/unlink routes; the
    background sharing must stop too, or existing links keep being shared
    onto new hunts with no menu to unlink."""
    _set_linking(monkeypatch, False)
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock(return_value="P1")
    guild = MagicMock()
    guild.id = 999
    guild.chunked = True
    member = _make_member(1, role_ids=(50,), guild=guild)
    role = MagicMock(); role.id = 50; role.members = [member]
    guild.get_role.return_value = role
    guild.get_member.return_value = member
    guild.members = [member]
    bot = _make_bot(gsheet, guilds=[guild])
    hunt = make_hunt(id=7, google_sheet_id="S7", solved_sheet_id="", role_id=50)

    with patch("bot.core.drive_sharing.GoogleLinkDb") as gldb, \
            patch("bot.core.drive_sharing.HuntJsonDb") as hdb, \
            patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        gldb.get.return_value = {"discord_user_id": 1, "google_email": "a@example.com"}
        gldb.get_many.return_value = {1: "a@example.com"}
        hdb.get_active_for_guild.return_value = [hunt]
        hdb.get_all_active_with_guild.return_value = [(hunt, 999)]
        dsdb.get.return_value = None
        dsdb.list_for_hunt.return_value = []
        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 1)
        await drive_sharing.ensure_user_hunt_shared(bot, hunt, 1, email="a@example.com")
        await drive_sharing.preshare_hunt(bot, hunt, guild=guild)
        await drive_sharing.preshare_user_active_hunts(bot, 1)
        await drive_sharing.on_member_join(bot, member)
        await drive_sharing.on_member_roles_changed(
            bot, _make_member(1, guild=guild), member, {50}, set())
        await drive_sharing.sync_hunt_shares(bot, hunt, guild=guild)
        await drive_sharing.reconcile_active_hunts(bot)

    gsheet.share_user_writer.assert_not_awaited()
    dsdb.upsert.assert_not_called()


async def test_with_linking_on_the_same_paths_do_share():
    """The control for the test above: the same world shares when linking is on."""
    gsheet = MagicMock()
    gsheet.share_user_writer = AsyncMock(return_value="P1")
    guild = MagicMock()
    guild.id = 999
    guild.chunked = True
    member = _make_member(1, role_ids=(50,), guild=guild)
    role = MagicMock(); role.id = 50; role.members = [member]
    guild.get_role.return_value = role
    bot = _make_bot(gsheet, guilds=[guild])
    hunt = make_hunt(id=7, google_sheet_id="S7", solved_sheet_id="", role_id=50)

    with patch("bot.core.drive_sharing.GoogleLinkDb") as gldb, \
            patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        gldb.get_many.return_value = {1: "a@example.com"}
        dsdb.get.return_value = None
        await drive_sharing.preshare_hunt(bot, hunt, guild=guild)

    gsheet.share_user_writer.assert_awaited_once_with("S7", "a@example.com")


async def test_with_linking_off_a_lost_role_still_revokes(monkeypatch):
    """Off stops new shares only: a member who loses the team role still loses
    the Drive access an earlier share gave them."""
    _set_linking(monkeypatch, False)
    gsheet = MagicMock()
    gsheet.unshare_permission = AsyncMock()
    guild = MagicMock()
    guild.id = 777
    before = _make_member(42, role_ids=(20,), guild=guild)
    after = _make_member(42, role_ids=(), guild=guild)
    guild.get_member.return_value = after
    bot = _make_bot(gsheet)
    hunt = make_hunt(id=2, role_id=20, google_sheet_id="S2", solved_sheet_id="")
    row = {"hunt_id": 2, "discord_user_id": 42, "drive_file_id": "S2",
           "google_email": "a@example.com", "permission_id": "PERM2"}

    with patch("bot.core.drive_sharing.HuntJsonDb") as hdb, \
            patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
        hdb.get_active_for_guild.return_value = [hunt]
        dsdb.list_active_for_user.return_value = [row]
        dsdb.get.return_value = row
        dsdb.has_other_user_share.return_value = False
        await drive_sharing.on_member_roles_changed(bot, before, after, set(), {20})

    gsheet.unshare_permission.assert_awaited_once_with("S2", "PERM2")


def test_hunt_usage_label_never_raises():
    assert drive_sharing._hunt_usage_label(SimpleNamespace(uid="")) == "none"
    assert drive_sharing._hunt_usage_label({"uid": ""}) == "none"
    assert drive_sharing._hunt_usage_label(SimpleNamespace(uid="u1", id=3)) == "u1"
    assert drive_sharing._hunt_usage_label({"uid": "", "id": 7}) == "id:7"
