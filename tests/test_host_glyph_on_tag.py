"""A tag change re-glyphs the host group's target channel (S2 follow-up).

Glyphs follow the derived kind, so a feeds/informs edge added or removed can
flip a host between meta and metameta (or meta and capstone). The tag seams
refresh the host target's channel name when given a guild, best-effort, and
rename only when the wanted name differs (needs_rename)."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_hunt, make_puzzle
from tests.test_service_placements import GROUPS, G1, T1, TARGETS, _feeding, _service


@pytest.fixture
def patched():
    names = ("PuzzleJsonDb", "TagGroupJsonDb", "HuntJsonDb", "GuildSettingsDb", "category_layout")
    patchers = [patch(f"bot.core.puzzle_service.{name}") for name in names]
    mocks = dict(zip(names, (p.start() for p in patchers)))
    mocks["TagGroupJsonDb"].get_by_attr.side_effect = lambda id=None, target_puzzle_id=None: (
        GROUPS.get(id) if id is not None
        else next((g for g in GROUPS.values() if g.target_puzzle_id == target_puzzle_id), None))
    mocks["TagGroupJsonDb"].get_target_puzzle_ids.side_effect = lambda ids: {
        g: GROUPS[g].target_puzzle_id or 0 for g in ids if g in GROUPS}
    mocks["PuzzleJsonDb"].get_by_attr.side_effect = lambda id=None, **_: TARGETS.get(id)
    mocks["PuzzleJsonDb"].get_all_from_hunt.return_value = []
    mocks["PuzzleJsonDb"].get_children.return_value = []
    mocks["HuntJsonDb"].get_by_attr.return_value = make_hunt()
    mocks["GuildSettingsDb"].get.return_value = None
    mocks["category_layout"].primary_category.return_value = None   # no ⭐
    yield mocks
    for p in patchers:
        p.stop()


def _svc_and_channel(name):
    svc, _ = _service()
    svc.safe_rename = AsyncMock(return_value=True)
    svc.refresh_matching_tab_safe = AsyncMock()
    channel = MagicMock()
    channel.id = T1.channel_id
    channel.name = name
    guild = MagicMock()
    guild.get_channel_or_thread.side_effect = lambda cid: channel if cid == T1.channel_id else None
    return svc, channel, guild


def _host_target():
    t = make_puzzle(id=T1.id, name=T1.name, channel_id=T1.channel_id, is_target=True)
    t.add_edge(G1, "target")
    return t


def _submeta():
    s = make_puzzle(id=301, name="Sub", is_target=True)   # some other group's target
    s.add_edge(G1, "feeds")
    return s


async def test_an_ordinary_feeder_joining_a_metameta_flips_the_host_glyph(patched):
    svc, channel, guild = _svc_and_channel("🧩🧩-meta-one")
    feeder = _feeding()
    # get_all_from_tag_group is read after the tag: the feeder is a member now.
    patched["PuzzleJsonDb"].get_all_from_tag_group.side_effect = \
        lambda gid: [_host_target(), _submeta(), feeder]
    await svc.tag_with_edge(feeder, GROUPS[G1], "feeds", guild=guild)
    await asyncio.sleep(0)
    svc.safe_rename.assert_awaited_once_with(channel, "🧩-meta-one")


async def test_the_last_ordinary_feeder_leaving_makes_it_a_metameta(patched):
    svc, channel, guild = _svc_and_channel("🧩-meta-one")
    feeder = _feeding(G1)
    patched["PuzzleJsonDb"].get_all_from_tag_group.side_effect = \
        lambda gid: [_host_target(), _submeta()]
    await svc.untag_from(feeder, GROUPS[G1], guild=guild)
    await asyncio.sleep(0)
    svc.safe_rename.assert_awaited_once_with(channel, "🧩🧩-meta-one")


async def test_tag_edge_only_refreshes_the_host_with_its_glyph_guild(patched):
    svc, channel, guild = _svc_and_channel("🧩🧩-meta-one")
    feeder = _feeding()
    patched["PuzzleJsonDb"].get_all_from_tag_group.side_effect = \
        lambda gid: [_host_target(), _submeta(), feeder]
    await svc.tag_edge_only(feeder, GROUPS[G1], "informs", None, glyph_guild=guild)
    await asyncio.sleep(0)
    # The feeder only informs, so every feeds member is still a target: the
    # host stays a metameta. It was checked (the guild reached the seam), and
    # its unchanged name is not rewritten.
    svc.safe_rename.assert_not_awaited()
    guild.get_channel_or_thread.assert_called_with(T1.channel_id)


async def test_a_no_op_tag_does_not_rename(patched):
    svc, channel, guild = _svc_and_channel("🧩-meta-one")
    feeder = _feeding()
    other = make_puzzle(id=2)
    other.add_edge(G1, "feeds")
    patched["PuzzleJsonDb"].get_all_from_tag_group.side_effect = \
        lambda gid: [_host_target(), other, feeder]
    await svc.tag_with_edge(feeder, GROUPS[G1], "feeds", guild=guild)
    await asyncio.sleep(0)
    guild.get_channel_or_thread.assert_called_with(T1.channel_id)   # it did look
    svc.safe_rename.assert_not_awaited()


async def test_a_glyph_failure_never_fails_the_tag(patched):
    svc, channel, guild = _svc_and_channel("🧩🧩-meta-one")
    svc.safe_rename = AsyncMock(side_effect=RuntimeError("discord down"))
    feeder = _feeding()
    patched["PuzzleJsonDb"].get_all_from_tag_group.side_effect = \
        lambda gid: [_host_target(), _submeta(), feeder]
    await svc.tag_with_edge(feeder, GROUPS[G1], "feeds", guild=guild)   # must not raise
    assert feeder.has_edge(G1, "feeds")


async def test_no_guild_no_glyph_lookup(patched):
    svc, channel, guild = _svc_and_channel("🧩🧩-meta-one")
    patched["PuzzleJsonDb"].get_all_from_tag_group.side_effect = lambda gid: []
    await svc.tag_with_edge(_feeding(), GROUPS[G1], "feeds")
    svc.safe_rename.assert_not_awaited()
