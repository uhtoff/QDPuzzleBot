"""The dashboard's per-poll Drive share check (api._maybe_schedule_hunt_share)
and its in-process memo in drive_sharing."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import drive_sharing
from bot.utils import config
from bot.web import api

HUNT_A = {"id": 1, "archived": 0, "sheet_mode": "files", "drive_folder_id": "FOLD_A"}
HUNT_B = {"id": 2, "archived": 0, "sheet_mode": "files", "drive_folder_id": "FOLD_B"}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(config, "web_google_oauth_client_id", "gid")
    monkeypatch.setattr(config, "web_google_oauth_client_secret", "gsecret")
    monkeypatch.setattr(config, "web_google_oauth_redirect_uri", "https://dash.test/cb")
    drive_sharing._share_check_memo.clear()
    drive_sharing._failed_cooldowns.clear()
    yield
    drive_sharing._share_check_memo.clear()
    drive_sharing._failed_cooldowns.clear()


class _World:
    """Patched DB reads and scheduler; links/shared are mutable per test."""

    def __init__(self):
        self.links = {}    # user_id -> email
        self.shared = {}   # (user_id, file_id) -> email

    async def link(self, uid):
        email = self.links.get(uid)
        return None if email is None else {"discord_user_id": uid, "google_email": email}

    async def shared_files(self, uid, targets):
        return {f: self.shared[(uid, f)] for f in targets if (uid, f) in self.shared}

    def __enter__(self):
        self.get_link = AsyncMock(side_effect=self.link)
        self.get_shared = AsyncMock(side_effect=self.shared_files)
        self._patches = [
            patch("bot.web.api.data.get_user_google_link", new=self.get_link),
            patch("bot.web.api.data.get_user_shared_files", new=self.get_shared),
            patch("bot.web.api.bot_app", return_value=MagicMock(bot="BOT")),
            patch("bot.web.api.drive_sharing.schedule_ensure_user_hunt_shared"),
        ]
        started = [p.start() for p in self._patches]
        self.schedule = started[-1]
        return self

    def __exit__(self, *exc):
        for p in self._patches:
            p.stop()

    @property
    def db_reads(self):
        return self.get_link.await_count + self.get_shared.await_count


async def test_settled_check_is_memoised_per_user_and_hunt():
    with _World() as w:
        w.links = {10: "a@example.com", 20: "b@example.com"}
        w.shared = {(10, "FOLD_A"): "a@example.com"}

        await api._maybe_schedule_hunt_share(10, HUNT_A)     # shared -> memoised
        reads = w.db_reads
        await api._maybe_schedule_hunt_share(10, HUNT_A)     # memo hit
        assert w.db_reads == reads

        # A different user on the same hunt, and the same user on another hunt,
        # are separate keys: both still hit the DB.
        await api._maybe_schedule_hunt_share(20, HUNT_A)
        await api._maybe_schedule_hunt_share(10, HUNT_B)
        assert w.db_reads > reads
        assert [c.args[2] for c in w.schedule.call_args_list] == [20, 10]


async def test_unlinked_user_is_memoised_after_one_lookup():
    with _World() as w:
        await api._maybe_schedule_hunt_share(10, HUNT_A)
        await api._maybe_schedule_hunt_share(10, HUNT_A)
        await api._maybe_schedule_hunt_share(10, HUNT_A)
    assert w.get_link.await_count == 1
    w.get_shared.assert_not_awaited()
    w.schedule.assert_not_called()


async def test_unsettled_check_is_not_memoised():
    # Not yet shared: every poll re-checks (and schedules) until it is.
    with _World() as w:
        w.links = {10: "a@example.com"}
        await api._maybe_schedule_hunt_share(10, HUNT_A)
        await api._maybe_schedule_hunt_share(10, HUNT_A)
    assert w.schedule.call_count == 2


async def test_cooled_down_share_is_not_rescheduled():
    with _World() as w:
        w.links = {10: "a@example.com"}
        drive_sharing._remember_failure("FOLD_A", 10, "a@example.com", 300)
        await api._maybe_schedule_hunt_share(10, HUNT_A)
        w.schedule.assert_not_called()

        drive_sharing.clear_user_cooldowns(10)
        await api._maybe_schedule_hunt_share(10, HUNT_A)
        w.schedule.assert_called_once()


async def test_changed_targets_miss_the_memo():
    with _World() as w:
        w.links = {10: "a@example.com"}
        w.shared = {(10, "FOLD_A"): "a@example.com"}
        await api._maybe_schedule_hunt_share(10, HUNT_A)
        moved = dict(HUNT_A, drive_folder_id="FOLD_NEW")
        await api._maybe_schedule_hunt_share(10, moved)
    w.schedule.assert_called_once_with("BOT", moved, 10)


async def test_link_change_and_revoke_forget_the_users_memo():
    with _World() as w:
        await api._maybe_schedule_hunt_share(10, HUNT_A)     # memo: unlinked
        w.links = {10: "a@example.com"}
        drive_sharing.forget_user_share_checks(10)           # as link does
        await api._maybe_schedule_hunt_share(10, HUNT_A)
        w.schedule.assert_called_once()

        w.shared = {(10, "FOLD_A"): "a@example.com"}
        await api._maybe_schedule_hunt_share(10, HUNT_A)     # memo: shared
        with patch("bot.core.drive_sharing.DriveShareDb") as dsdb:
            dsdb.list_active_for_user.return_value = []
            await drive_sharing.revoke_user_active_shares(MagicMock(), 10)
        assert not drive_sharing.share_check_settled(10, 1, ["FOLD_A"])


async def test_forget_file_drops_memos_that_include_it():
    drive_sharing.remember_share_check(10, 1, "a@example.com", ["FOLD_A"])
    drive_sharing.remember_share_check(20, 2, "b@example.com", ["FOLD_B"])
    with patch("bot.core.drive_sharing.DriveShareDb"):
        drive_sharing.forget_file("FOLD_A")
    assert not drive_sharing.share_check_settled(10, 1, ["FOLD_A"])
    assert drive_sharing.share_check_settled(20, 2, ["FOLD_B"])


async def test_memo_expires_after_its_ttl():
    with patch("bot.core.drive_sharing.time.monotonic", return_value=1000.0):
        drive_sharing.remember_share_check(10, 1, "a@example.com", ["FOLD_A"])
    ttl = drive_sharing._SHARE_CHECK_TTL_SECONDS
    with patch("bot.core.drive_sharing.time.monotonic", return_value=1000.0 + ttl - 1):
        assert drive_sharing.share_check_settled(10, 1, ["FOLD_A"])
    with patch("bot.core.drive_sharing.time.monotonic", return_value=1000.0 + ttl):
        assert not drive_sharing.share_check_settled(10, 1, ["FOLD_A"])


async def test_one_user_on_two_hunts_keeps_both_memoised():
    # Two board tabs open: alternating polls must not evict each other.
    with _World() as w:
        w.links = {10: "a@example.com"}
        w.shared = {(10, "FOLD_A"): "a@example.com", (10, "FOLD_B"): "a@example.com"}
        await api._maybe_schedule_hunt_share(10, HUNT_A)
        await api._maybe_schedule_hunt_share(10, HUNT_B)
        reads = w.db_reads
        await api._maybe_schedule_hunt_share(10, HUNT_A)
        await api._maybe_schedule_hunt_share(10, HUNT_B)
        assert w.db_reads == reads
