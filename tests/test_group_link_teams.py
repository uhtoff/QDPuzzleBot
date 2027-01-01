"""A group's link reaches the same-named group of the other teams in a shared hunt,
only where theirs has none."""
import copy
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import group_link
from bot.core.group_link import Outcome
from bot.store import TagGroupData
from tests.conftest import make_hunt, make_puzzle, make_web_app, start_patches, stop_patches

PAGE = "https://a.ex/round/plum"
OTHER = "https://a.ex/round/other"


class Teams:
    """Hunts 1, 2, 3 in one multi-team row, 4 outside it. Hunt h has Plum (id h)
    and Olive (id 10 + h)."""

    def __init__(self, plum=None, olive=None, archived=(), broken=()):
        self.hunts = {h: make_hunt(id=h, uid=f"U{h}") for h in (1, 2, 3, 4)}
        self.groups = {}
        for h in self.hunts:
            self.groups[h] = TagGroupData(id=h, hunt_id=h, name="Plum", url=(plum or {}).get(h, ""))
            self.groups[10 + h] = TagGroupData(id=10 + h, hunt_id=h, name="Olive",
                                               url=(olive or {}).get(h, ""))
        self.gdb = MagicMock()
        self.gdb.get_by_attr.side_effect = lambda **kw: copy.copy(self.groups.get(kw["id"]))
        self.gdb.get_all.side_effect = lambda hunt_id: [
            copy.copy(g) for g in self.groups.values() if g.hunt_id == hunt_id]
        self.gdb.set_url.side_effect = lambda gid, url: setattr(self.groups[gid], "url", url)

        def find(hunt_id, name):
            if hunt_id in broken:
                raise RuntimeError("lookup failed")
            return next((copy.copy(g) for g in self.groups.values()
                         if g.hunt_id == hunt_id and g.name.lower() == name.lower()), None)
        self.gdb.find_by_name.side_effect = find
        self.mt = MagicMock()
        self.mt.for_hunt.side_effect = lambda h: {"multi_team_id": 5} if h != 4 else None
        self.mt.members.return_value = [
            {"hunt_id": h, "archived": int(h in archived)} for h in (1, 2, 3)]
        self.hdb = MagicMock()
        self.hdb.get_by_attr.side_effect = lambda **kw: self.hunts.get(kw["id"])

    def plums(self):
        return {h: self.groups[h].url for h in self.hunts if self.groups[h].url}


@pytest.fixture
def teams():
    patches = []

    def build(**kw):
        t = Teams(**kw)
        patches.extend([patch("bot.core.group_link.TagGroupJsonDb", t.gdb),
                        patch("bot.core.group_link.MultiTeamDb", t.mt),
                        patch("bot.core.group_link.HuntJsonDb", t.hdb)])
        start_patches(patches)
        return t

    yield build
    stop_patches(patches)


def _ids(shared):
    return [(h.id, g.id) for h, g in shared]


def test_share_fills_only_blank_links(teams):
    t = teams(plum={1: PAGE, 3: OTHER})
    assert _ids(group_link.share(1)) == [(2, 2)]
    assert t.plums() == {1: PAGE, 2: PAGE, 3: OTHER}


def test_share_skips_archived_teams_and_hunts_outside_the_row(teams):
    t = teams(plum={1: PAGE}, archived=(2,))
    assert _ids(group_link.share(1)) == [(3, 3)]
    assert t.plums() == {1: PAGE, 3: PAGE}


def test_share_skips_a_team_whose_other_group_has_the_page(teams):
    t = teams(plum={1: PAGE}, olive={2: PAGE + "/"})
    assert _ids(group_link.share(1)) == [(3, 3)]
    assert t.plums() == {1: PAGE, 3: PAGE}


def test_share_one_team_failing_does_not_stop_the_next(teams):
    t = teams(plum={1: PAGE}, broken=(2,))
    assert _ids(group_link.share(1)) == [(3, 3)]
    assert t.plums() == {1: PAGE, 3: PAGE}


def test_share_of_nothing_or_outside_a_shared_hunt(teams):
    t = teams(plum={4: PAGE})
    assert group_link.share(1) == []      # no link of its own
    assert group_link.share(4) == []      # no other team
    assert group_link.share(99) == []     # gone
    assert t.plums() == {4: PAGE}


def test_a_new_group_takes_the_link_another_team_has(teams):
    t = teams(plum={2: OTHER, 3: PAGE})
    group = copy.copy(t.groups[1])
    assert group_link.fill_from_teams(t.hunts[1], group) is True
    assert group.url == OTHER                       # the lowest hunt id that has one
    assert t.plums() == {1: OTHER, 2: OTHER, 3: PAGE}


def test_a_new_group_skips_an_archived_team(teams):
    t = teams(plum={2: OTHER, 3: PAGE}, archived=(2,))
    assert group_link.fill_from_teams(t.hunts[1], copy.copy(t.groups[1])) is True
    assert t.groups[1].url == PAGE


def test_a_new_group_never_loses_or_steals_a_link(teams):
    t = teams(plum={1: OTHER, 2: PAGE})
    assert group_link.fill_from_teams(t.hunts[1], copy.copy(t.groups[1])) is False
    assert t.groups[1].url == OTHER


def test_a_new_group_does_not_take_a_page_this_hunt_has_on_another_group(teams):
    t = teams(plum={2: PAGE}, olive={1: PAGE})
    assert group_link.fill_from_teams(t.hunts[1], copy.copy(t.groups[1])) is False
    assert t.groups[1].url == ""


def test_fill_never_raises(teams):
    t = teams(plum={2: PAGE})
    t.mt.for_hunt.side_effect = RuntimeError("db gone")
    assert group_link.fill_from_teams(t.hunts[1], copy.copy(t.groups[1])) is False


# --- where groups are made -----------------------------------------------------

async def test_create_tag_group_fills_the_link():
    from tests.test_create_service import _service_with_sheets, _svc_hunt
    svc, _gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    ref_cat = MagicMock(id=1, position=0)
    guild.categories = [ref_cat]
    new_cat = MagicMock(id=2, channels=[])
    ref_cat.clone = AsyncMock(return_value=new_cat)
    new_cat.edit = AsyncMock()
    guild.create_text_channel = AsyncMock(return_value=MagicMock(id=333, position=3))
    seen = []
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.group_chat.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=444), True))), \
         patch("bot.core.puzzle_service.group_link.fill_from_teams",
               side_effect=lambda hunt, group: seen.append((hunt.id, group.id, group.name))):
        rdb.check_duplicates_in_hunt.return_value = False
        rdb.commit.side_effect = lambda r: setattr(r, "id", 5)
        rdb.generate_uid.return_value = "GRP001"
        await svc.create_tag_group(guild, _svc_hunt(), "Plum", meta_puzzle_name=False,
                                   round_type="Group")
    assert seen == [(10, 5, "Plum")]        # after the commit: the row has its id


@pytest.mark.parametrize("hidden", [True, False])
async def test_in_place_promotion_fills_the_link(hidden):
    from tests.test_subpuzzle_promotion import _hidden_group, _service
    seen = []
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb, \
         patch("bot.core.puzzle_service.group_link.fill_from_teams",
               side_effect=lambda hunt, group: seen.append((hunt.id, group.id, group.name))):
        gdb.get_by_attr.return_value = None
        gdb.get_minimeta_group.return_value = _hidden_group(70) if hidden else None
        gdb.generate_uid.return_value = "GCODE1"
        gdb.commit.side_effect = lambda g: setattr(g, "id", g.id or 71)
        await _service().convert_to_type(
            None, make_hunt(id=10), make_puzzle(id=3, name="Plum", channel_id=555), "Metapuzzle")
    assert seen == [(10, 70 if hidden else 71, "Plum")]


# --- the route -----------------------------------------------------------------

async def _post(body, outcome):
    ctx = {"hunt": {"id": 1, "uid": "U1", "archived": False}, "guild_snowflake": "123"}
    link = MagicMock()
    link.set_link.return_value = link.unlink.return_value = outcome
    link.share.return_value = [(make_hunt(id=2, uid="U2"), TagGroupData(id=21, hunt_id=2))]
    audit, notify_other = AsyncMock(), AsyncMock()
    cog = MagicMock()
    cog.service.refresh_group_pins = AsyncMock()
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._route_ctx",
              AsyncMock(return_value=(ctx, make_hunt(), cog, MagicMock(), None))),
        patch("bot.web.actions._visible_hunt_for_tag_group", MagicMock()),
        patch("bot.web.actions._audit", audit),
        patch("bot.web.actions._notify_board", MagicMock()),
        patch("bot.web.actions._notify_board_for_hunt_id", notify_other),
        patch("bot.web.actions.group_link", link),
    ]
    start_patches(patches)
    try:
        resp = await make_web_app("actions").test_client().post("/api/groups/1/link", json=body)
        assert resp.status_code == 200
    finally:
        stop_patches(patches)
    return link, audit, notify_other


async def test_route_shares_audits_and_tells_the_other_team():
    link, audit, notify_other = await _post({"url": PAGE}, Outcome(changed=True))
    link.share.assert_called_once_with(1)
    audit.assert_any_await("group_link_shared", hunt_uid="U2", detail="group 21: from group 1")
    notify_other.assert_awaited_once_with(2)


async def test_route_shares_nothing_on_an_unlink_or_when_nothing_changed():
    link, _audit, _n = await _post({"unlink": True, "expected_url": PAGE}, Outcome(changed=True))
    link.share.assert_not_called()
    link, _audit, _n = await _post({"url": PAGE}, Outcome())
    link.share.assert_not_called()
