"""Setup's multi-team choice: parse_setup_tail, and run_setup's create/join/reuse step."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import server_setup
from bot.core.server_setup import parse_setup_tail
from tests.test_server_setup_run import _guild, _history, _hub_row, _hunt, _settings, _targets


@pytest.fixture(autouse=True)
def _no_organiser_reminder():
    """Mock guilds would send organiser_reminder to the real settings DB."""
    with patch("bot.core.role_gate.organiser_reminder", return_value=None):
        yield


@pytest.mark.parametrize("text,expected", [
    # Files is the default; `, tabs` opts out (`, files` is still accepted).
    ("Big Hunt", ("Big Hunt", "files", False)),
    ("Big Hunt, files", ("Big Hunt", "files", False)),
    ("Big Hunt, tabs", ("Big Hunt", "tabs", False)),
    ("Big Hunt, multi-team", ("Big Hunt", "files", True)),
    ("Big Hunt, tabs, multi-team", ("Big Hunt", "tabs", True)),
    ("Big Hunt, multi-team, tabs", ("Big Hunt", "tabs", True)),
    ("Big Hunt, files, multi-team", ("Big Hunt", "files", True)),
    ("Big Hunt ,  MULTI-Team ", ("Big Hunt", "files", True)),
    ("Big Hunt ,  TABS ", ("Big Hunt", "tabs", False)),
    ("Foo, Bar", ("Foo, Bar", "files", False)),
    ("Foo, Bar, multi-team", ("Foo, Bar", "files", True)),
    ("Foo, tabs, Bar", ("Foo, tabs, Bar", "files", False)),
    ("Foo, multi-team, Bar", ("Foo, multi-team, Bar", "files", False)),
    ("Big Hunt, multi-teams", ("Big Hunt, multi-teams", "files", False)),
    # One spreadsheet per group (sheet engine stage 5).
    ("Big Hunt, groups", ("Big Hunt", "groups", False)),
    ("Big Hunt, multi-team, GROUPS", ("Big Hunt", "groups", True)),
    ("Foo, groups, Bar", ("Foo, groups, Bar", "files", False)),
])
def test_parse_setup_tail(text, expected):
    assert parse_setup_tail(text) == expected


class MT:
    """Patches the multi-team seam run_setup looks up."""
    def __init__(self, linked=None, created=True, members=2, archived=0, fail=None):
        self.db = MagicMock()
        self.db.for_hunt.return_value = linked
        self.db.get.return_value = {"id": 3, "name": "GPH 2026"}
        self.db.members.return_value = (
            [{"archived": 0}] * members + [{"archived": 1}] * archived)
        self.ns = MagicMock(); self.ns.name = "no-spoilers"
        self.fin = MagicMock(); self.fin.name = "finishers"
        self.ensure = AsyncMock(side_effect=fail, return_value=(self.ns, self.fin))
        self.find = AsyncMock(return_value=(3, created))

    async def run(self, multi_team=True, hunt=None, hub_category=None):
        hunt = hunt or _hunt(roster_role_id=70)
        service = MagicMock(); service.create_hunt = AsyncMock(return_value=hunt)
        targets = _targets()
        targets.lobby.history = _history()
        hub = MagicMock()
        hub_row = _hub_row()
        if hub_category is not None:
            hub_row.multi_team_category = hub_category
        with patch("bot.core.server_setup.GuildSettingsDb") as gdb, \
             patch("bot.core.server_setup.HuntJsonDb"), \
             patch("bot.core.server_setup.MultiTeamDb", self.db), \
             patch("bot.core.server_setup.multi_team_core.find_or_create", self.find), \
             patch("bot.core.server_setup.multi_team_core.ensure_channels", self.ensure):
            report = await server_setup.run_setup(
                service, _guild(), MagicMock(), targets, _settings(), hub_row,
                "gph 2026", "https://h.example", hub=hub, multi_team=multi_team)
        self.hub, self.gdb = hub, gdb
        return report


async def test_no_multi_team_makes_no_multi_team_calls():
    mt = MT()
    report = await mt.run(multi_team=False)
    assert report.error == ""
    mt.find.assert_not_awaited(); mt.db.link.assert_not_called(); mt.ensure.assert_not_awaited()


async def test_multi_team_with_none_running_creates_one():
    mt = MT(created=True)
    report = await mt.run()
    assert report.error == ""
    # the hub's multi_team_category setting, "general" by default
    mt.find.assert_awaited_once_with(mt.hub, "Big Hunt", "general")
    mt.db.link.assert_called_once_with(42, 3)
    mt.ensure.assert_awaited_once_with(mt.hub, 3)
    assert ("Started multi-team hunt **GPH 2026** on the hub (#no-spoilers and #finishers)."
            in report.steps)
    mt.gdb.mark_setup_complete.assert_called_once()


async def test_multi_team_joins_a_running_one_and_reports_the_count_with_stored_casing():
    mt = MT(created=False, members=3, archived=1)
    report = await mt.run()
    assert "Joined multi-team hunt **GPH 2026** — now 3 teams." in report.steps
    assert not any("Started" in s for s in report.steps)
    mt.db.members.assert_called_once_with(3)


async def test_link_precedes_ensure_channels():
    mt = MT()
    order = []
    mt.db.link.side_effect = lambda *a: order.append("link")
    mt.ensure.side_effect = lambda *a: order.append("ensure") or (mt.ns, mt.fin)
    await mt.run()
    assert order == ["link", "ensure"]


async def test_a_failure_leaves_error_and_no_lock_then_rerun_reuses_the_link():
    mt = MT(fail=RuntimeError("discord said no"))
    report = await mt.run()
    assert report.error == "discord said no"
    mt.gdb.mark_setup_complete.assert_not_called()
    mt.db.link.assert_called_once_with(42, 3)

    # Re-run: the link is now stored, so the step reuses it and re-ensures channels.
    again = MT(linked={"multi_team_id": 3, "name": "GPH 2026"})
    report = await again.run(multi_team=False)
    assert report.error == ""
    assert "Already part of multi-team hunt **GPH 2026**." in report.steps
    again.find.assert_not_awaited(); again.db.link.assert_not_called()
    again.ensure.assert_awaited_once_with(again.hub, 3)
    again.gdb.mark_setup_complete.assert_called_once()


async def test_an_existing_link_wins_over_the_multi_team_answer():
    mt = MT(linked={"multi_team_id": 8, "name": "Old One"})
    report = await mt.run(multi_team=True)
    assert "Already part of multi-team hunt **Old One**." in report.steps
    mt.find.assert_not_awaited(); mt.db.link.assert_not_called()
    mt.ensure.assert_awaited_once_with(mt.hub, 8)


async def test_the_hubs_category_setting_reaches_find_or_create():
    mt = MT(created=True)
    await mt.run(hub_category="Hunts")
    mt.find.assert_awaited_once_with(mt.hub, "Big Hunt", "Hunts")
