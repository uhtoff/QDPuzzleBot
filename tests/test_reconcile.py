"""Unit tests for the !reconcile feature. Stubs the Discord + Sheets seams in the
ctx-free PuzzleService, in the style of the sibling gsheet/create suites."""
import asyncio
import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

import bot.core.puzzle_service as ps
from bot.core import group_chat
from bot.core.locks import GROUP_BUSY, hunt_create_lock, puzzles_lock
from bot.core.puzzle_service import PuzzleService
from bot.core.reconcile import ReconcileReport
from bot.cogs.puzzles import Puzzles
from bot.core.sheet_location import spreadsheet_for
from bot.store.puzzle_data import AdditionalSheetData, PuzzleData
from tests.channel_orders import listen, sent
from tests.conftest import make_cog, make_ctx, make_hunt


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _stub_matching_refresh():
    """reconcile apply also rebuilds the hunt-wide Meta Matching tab. Most
    tests here exercise other steps against a MagicMock sheets cog, where the
    real rebuild would fail or create a tab; stub it file-wide. The tests that
    cover the rebuild patch the instance on top of this."""
    with patch.object(PuzzleService, "refresh_matching_tab", new=AsyncMock(return_value=[])):
        yield


@pytest.fixture(autouse=True)
def category_settle(monkeypatch):
    """The category order step reads the database itself and is covered by
    tests/test_category_order.py; here it finds nothing to move."""
    settle = AsyncMock(return_value=False)
    monkeypatch.setattr("bot.core.category_order.settle", settle)
    monkeypatch.setattr("bot.core.category_order.settle_voice", AsyncMock(return_value=False))
    return settle


def _service(notifier=None):
    bot = MagicMock()
    bot.get_cog.return_value = None  # no GoogleSheets cog in channel tests
    return PuzzleService(bot, notifier=notifier or AsyncMock())


def _hunt(**kw):
    kw.setdefault("id", 1)
    return make_hunt(google_sheet_id="SS", solved_sheet_id="ARC", **kw)


def _puzzle(**kw):
    p = PuzzleData(name=kw.pop("name", "Tide"), hunt_id=1)
    p.tags = kw.pop("tags", [10])
    for k, v in kw.items():
        setattr(p, k, v)
    return p


def _guild_with(channels=(), categories=()):
    g = MagicMock()
    g.channels = list(channels)
    g.categories = list(categories)
    g.get_channel.side_effect = lambda cid: next(
        (c for c in g.channels if getattr(c, "id", None) == cid), None)
    for category in g.categories:
        category.guild = g
    return listen(g)


class _FakeCategory(SimpleNamespace):
    """A category stub whose text_channels follow channels, as discord.py's do."""
    @property
    def text_channels(self):
        return [c for c in self.channels
                if getattr(c, "type", None) == discord.ChannelType.text]


def _row(**kw):
    """A group row with the attributes a real TagGroupData always has."""
    kw.setdefault("name", "Round")
    kw.setdefault("chat_channel_id", 0)
    kw.setdefault("target_puzzle_id", None)
    kw.setdefault("has_target", bool(kw["target_puzzle_id"]))
    return SimpleNamespace(**kw)


def _with_chat(category, guild=None):
    """Give *category* the general chat its group has (id 333, the stored one
    in _row(chat_channel_id=333)), so the scene is not a group missing one."""
    chat = SimpleNamespace(id=333, name="round-general", category=category, category_id=category.id,
                           position=0, type=discord.ChannelType.text)
    category.channels.append(chat)
    if guild is not None:
        guild.channels.append(chat)
    return chat


def _category(cid=500):
    return _FakeCategory(id=cid, channels=[])


def _service_with_gsheet(gcog):
    bot = MagicMock()
    bot.get_cog.return_value = gcog
    return PuzzleService(bot, notifier=AsyncMock())


def _gcog(page_name=None):
    g = MagicMock()
    g.set_spreadsheet_id = MagicMock()
    g.set_solved_sheet_id = MagicMock()
    g.get_spreadsheet_id.return_value = "SS"
    g.get_solved_sheet_id.return_value = "ARC"
    # The real location rule over the stubbed hunt ids (a MagicMock's own
    # spreadsheet_of would answer a Mock, which names no spreadsheet).
    g.spreadsheet_of = lambda obj: spreadsheet_for(
        obj, g.get_spreadsheet_id(), g.get_solved_sheet_id())
    g.INITIAL_OFFSET = 999
    g.get_page_name_by_id = AsyncMock(return_value=page_name)
    g.add_new_puzzle_sheet = AsyncMock()
    g.update_puzzle_info = AsyncMock()
    g.compute_insert_index = AsyncMock(return_value=999)
    return g


# --------------------------------------------------------------------------
# Task 1: Report model
# --------------------------------------------------------------------------

def test_report_records_and_counts_actions():
    r = ReconcileReport()
    r.add("channel_create", "Tide", "no channel found")
    r.add("tab_create", "Tide", "tab missing")
    r.add("channel_create", "Time", "no channel found")
    assert len(r.actions) == 3
    counts = r.counts()
    assert counts["channel_create"] == 2
    assert counts["tab_create"] == 1


def test_report_orphans_and_failures_are_separate():
    r = ReconcileReport()
    r.add_orphan_channel(123, "stray-chan")
    r.add_orphan_tab(456, "Stray Tab")
    r.add_failure("Tide", "boom")
    assert r.orphan_channels == [(123, "stray-chan")]
    assert r.orphan_tabs == [(456, "Stray Tab")]
    assert r.failures == [("Tide", "boom")]
    assert r.has_orphans() is True


def test_report_empty_has_no_orphans():
    r = ReconcileReport()
    assert r.has_orphans() is False
    assert r.counts() == {}


# --------------------------------------------------------------------------
# Task 2: Channel reconciliation
# --------------------------------------------------------------------------

def test_channel_ok_when_id_resolves_and_in_right_category(monkeypatch):
    cat = _category(500)
    chan = SimpleNamespace(id=999, name="tide", category=cat, mention="<#999>")
    cat.channels = [chan]
    guild = _guild_with(channels=[chan], categories=[cat])
    svc = _service()
    p = _puzzle(channel_id=999, channel_name="tide", tags=[10])
    with patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=500)):
        report = asyncio.run(svc._reconcile_channel(guild, _hunt(), p, None, apply=True))
    assert report == []  # no actions: already correct


def _divided_category(*names_positions, cid=500):
    """A category holding channels at the given (name, position) pairs; one of
    them may be the solved divider."""
    cat = _category(cid)
    cat.channels = [SimpleNamespace(id=900 + i, name=n, position=pos, category=cat,
                                    category_id=cid, type=discord.ChannelType.text,
                                    mention=f"<#{900 + i}>", edit=AsyncMock())
                    for i, (n, pos) in enumerate(names_positions)]
    return cat


def _reconcile_one(cat, chan, *, solved, apply=True, home=None):
    guild = _guild_with(channels=list(cat.channels) + ([] if chan in cat.channels else [chan]),
                        categories=[cat] + ([home] if home else []))
    p = _puzzle(channel_id=chan.id, channel_name=chan.name, tags=[10], solved=solved)
    with patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=cat.id)):
        return asyncio.run(_service()._reconcile_channel(guild, _hunt(), p, None, apply=apply))


def test_unsolved_channel_below_the_solved_line_is_moved_above_it():
    cat = _divided_category(("open", 1), (ps.SOLVE_DIVIDER, 2), ("done", 3), ("tide", 4))
    tide = cat.channels[3]
    actions = _reconcile_one(cat, tide, solved=False)
    assert [a.kind for a in actions] == ["channel_reorder"]
    assert sent(cat.guild) == [([900, 903, 901, 902], {})]  # just above the line


def test_solved_channel_above_the_solved_line_is_moved_below_it():
    cat = _divided_category(("tide", 1), ("open", 2), (ps.SOLVE_DIVIDER, 3), ("done", 4))
    tide = cat.channels[0]
    actions = _reconcile_one(cat, tide, solved=True)
    assert [a.kind for a in actions] == ["channel_reorder"]
    assert sent(cat.guild) == [([901, 902, 903, 900], {})]  # past the last channel


def test_channels_on_the_right_side_of_the_line_are_left_alone():
    above = _divided_category(("tide", 1), (ps.SOLVE_DIVIDER, 2), ("done", 3))
    below = _divided_category(("open", 1), (ps.SOLVE_DIVIDER, 2), ("tide", 3))
    assert _reconcile_one(above, above.channels[0], solved=False) == []
    assert _reconcile_one(below, below.channels[2], solved=True) == []
    assert sent(above.guild) == [] and sent(below.guild) == []


def test_a_channel_moved_into_its_category_lands_above_the_solved_line():
    # Without a position Discord keeps the channel's old number, which can
    # land it anywhere in the new category, below the line included.
    cat = _divided_category(("open", 10), (ps.SOLVE_DIVIDER, 11), ("done", 12))
    elsewhere = _category(600)
    tide = SimpleNamespace(id=999, name="tide", position=40, category=elsewhere, category_id=600,
                           mention="<#999>", edit=AsyncMock())
    elsewhere.channels = [tide]
    actions = _reconcile_one(cat, tide, solved=False, home=elsewhere)
    assert [a.kind for a in actions] == ["channel_move"]
    assert sent(cat.guild) == [([900, 999, 901, 902], {999: 500})]


def test_a_relinked_channel_lands_above_the_solved_line():
    cat = _divided_category(("open", 10), (ps.SOLVE_DIVIDER, 11), ("done", 12))
    other = _category(600)
    tide = SimpleNamespace(id=999, name="tide", position=40, category=other, category_id=600,
                           mention="<#999>", edit=AsyncMock())
    other.channels = [tide]
    guild = _guild_with(channels=list(cat.channels) + [tide], categories=[cat, other])
    p = _puzzle(channel_id=None, channel_name="tide", tags=[10], solved=False)
    with patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=500)), \
         patch.object(ps.PuzzleJsonDb, "commit"):
        actions = asyncio.run(_service()._reconcile_channel(
            guild, _hunt(), p, None, apply=True, hunt_category_ids={500, 600}))
    assert [a.kind for a in actions] == ["channel_relink"]
    assert sent(cat.guild) == [([900, 999, 901, 902], {999: 500})]


def test_report_only_names_a_wrong_side_channel_without_moving_it():
    cat = _divided_category((ps.SOLVE_DIVIDER, 1), ("tide", 2))
    tide = cat.channels[1]
    actions = _reconcile_one(cat, tide, solved=False, apply=False)
    assert [a.kind for a in actions] == ["channel_reorder"]
    assert sent(cat.guild) == []


def test_a_channel_home_group_resolves_to_the_channels_parent_category():
    """M3. For an in-place-converted / channel-mode group, category_id names a
    CHANNEL, not a category. PuzzleService._home_category_for_puzzle looked only at
    guild.categories and returned None, so _reconcile_channel then recreated the
    puzzle's channel with category=None -- at guild ROOT, outside the hunt's
    role-gating overwrites, i.e. visible to @everyone on a gated hunt.

    category_layout._home_category has had the channel-parent fallback all along
    and the service already calls it in three other places.
    """
    cat = _category(500)
    home_channel = SimpleNamespace(id=700, name="home", category=cat)
    # category_id names the CHANNEL: no category in guild.categories matches it.
    guild = _guild_with(channels=[home_channel], categories=[cat])
    svc = _service()
    p = _puzzle(channel_id=None, channel_name="tide", tags=[10])

    with patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=700)):
        category, home_group = svc._home_category_for_puzzle(guild, p)

    assert category is cat, "a channel-home group must resolve to its parent category"
    assert home_group is not None


def test_a_category_home_group_still_resolves_directly():
    """The keeper. Two shapes, so "always use the fallback" and "use it only when
    the direct lookup misses" disagree."""
    cat = _category(500)
    guild = _guild_with(channels=[], categories=[cat])
    svc = _service()
    p = _puzzle(channel_id=None, channel_name="tide", tags=[10])

    with patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=500)):
        category, _ = svc._home_category_for_puzzle(guild, p)

    assert category is cat


def test_a_replacement_channel_for_a_channel_home_group_is_not_created_at_root():
    """The consequence the finding is actually about."""
    cat = _category(500)
    home_channel = SimpleNamespace(id=700, name="home", category=cat)
    guild = _guild_with(channels=[home_channel], categories=[cat])
    svc = _service(notifier=AsyncMock())
    p = _puzzle(channel_id=None, channel_name="tide", tags=[10])
    created = SimpleNamespace(id=777, name="tide", mention="<#777>", category=cat)
    goc = AsyncMock(return_value=(created, True))

    with patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=700)), \
         patch.object(ps, "get_or_create_channel", new=goc), \
         patch.object(ps, "solve_divider_position", return_value=False), \
         patch.object(ps.PuzzleJsonDb, "commit"):
        asyncio.run(svc._reconcile_channel(guild, _hunt(), p, None, apply=True))

    assert goc.await_args.kwargs.get("category") is cat, goc.await_args


def test_channel_missing_and_no_existing_creates_and_welcomes():
    guild = _guild_with(channels=[], categories=[_category(500)])
    notifier = AsyncMock()
    svc = _service(notifier=notifier)
    p = _puzzle(channel_id=None, channel_name="tide", tags=[10])
    created_chan = SimpleNamespace(id=777, name="tide", mention="<#777>", category=None)
    with patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=500)), \
         patch.object(ps, "get_or_create_channel",
                      new=AsyncMock(return_value=(created_chan, True))), \
         patch.object(ps, "solve_divider_position", return_value=False), \
         patch.object(ps.PuzzleJsonDb, "commit") as commit:
        actions = asyncio.run(svc._reconcile_channel(guild, _hunt(), p, None, apply=True))
    assert any(a.kind == "channel_create" for a in actions)
    assert p.channel_id == 777
    commit.assert_called()
    notifier.welcome.assert_awaited()  # welcome only on genuine creation


def test_channel_skipped_for_mini_puzzle():
    # A mini (mini_of set) lives as a thread under its minimeta; reconcile
    # must not promote it to a standalone text channel even when none is found.
    guild = _guild_with(channels=[], categories=[_category(500)])
    svc = _service(notifier=AsyncMock())
    p = _puzzle(channel_id=None, channel_name="mini", tags=[], mini_of=42)
    with patch.object(ps, "get_or_create_channel",
                      new=AsyncMock()) as create:
        actions = asyncio.run(svc._reconcile_channel(guild, _hunt(), p, None, apply=True))
    assert actions == []
    create.assert_not_awaited()
    assert p.channel_id is None  # untouched


def test_channel_relink_when_named_channel_exists_no_welcome():
    cat = _category(500)
    existing = SimpleNamespace(id=888, name="tide", mention="<#888>", category=cat)
    cat.channels = [existing]
    guild = _guild_with(channels=[existing], categories=[cat])
    notifier = AsyncMock()
    svc = _service(notifier=notifier)
    p = _puzzle(channel_id=123456, channel_name="tide", tags=[10])  # stale id
    with patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=500)), \
         patch.object(ps.PuzzleJsonDb, "commit") as commit:
        actions = asyncio.run(svc._reconcile_channel(
            guild, _hunt(), p, None, apply=True, hunt_category_ids={500}))
    assert any(a.kind == "channel_relink" for a in actions)
    assert p.channel_id == 888
    commit.assert_called()
    notifier.welcome.assert_not_awaited()  # existing channel kept — no repost


def test_channel_relink_scoped_to_hunt_categories():
    """A same-named channel that belongs to a DIFFERENT hunt's category must not
    be relinked/hijacked — only categories in hunt_category_ids are searched."""
    other_cat = _category(999)
    foreign = SimpleNamespace(id=888, name="tide", mention="<#888>", category=other_cat)
    other_cat.channels = [foreign]
    guild = _guild_with(channels=[foreign], categories=[_category(500), other_cat])
    svc = _service(notifier=AsyncMock())
    p = _puzzle(channel_id=None, channel_name="tide", tags=[10])
    with patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=500)), \
         patch.object(ps, "get_or_create_channel",
                      new=AsyncMock(return_value=(SimpleNamespace(id=777, name="tide", mention="<#777>"), True))), \
         patch.object(ps.PuzzleJsonDb, "commit"):
        actions = asyncio.run(svc._reconcile_channel(
            guild, _hunt(), p, None, apply=True, hunt_category_ids={500}))
    assert any(a.kind == "channel_create" for a in actions)
    assert not any(a.kind == "channel_relink" for a in actions)
    assert p.channel_id == 777


def test_channel_report_only_does_not_mutate():
    guild = _guild_with(channels=[], categories=[_category(500)])
    svc = _service()
    p = _puzzle(channel_id=None, channel_name="tide", tags=[10])
    with patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=500)), \
         patch.object(ps, "get_or_create_channel", new=AsyncMock()) as gocc, \
         patch.object(ps.PuzzleJsonDb, "commit") as commit:
        actions = asyncio.run(svc._reconcile_channel(guild, _hunt(), p, None, apply=False))
    assert any(a.kind == "channel_create" for a in actions)
    gocc.assert_not_awaited()
    commit.assert_not_called()


# --------------------------------------------------------------------------
# Task 3: Sheets-tab reconciliation
# --------------------------------------------------------------------------

def test_tab_ok_when_page_resolves():
    gcog = _gcog(page_name="Tide")  # tab exists
    svc = _service_with_gsheet(gcog)
    p = _puzzle(google_page_id="42", tags=[10])
    actions = asyncio.run(svc._reconcile_tabs(_hunt(), p, apply=True))
    assert actions == []
    gcog.add_new_puzzle_sheet.assert_not_awaited()


def test_tab_recreated_when_missing_and_written_back():
    gcog = _gcog(page_name=None)  # tab gone

    async def _add(puzzle, index):
        puzzle.google_page_id = "77"
        return "77"
    gcog.add_new_puzzle_sheet.side_effect = _add
    svc = _service_with_gsheet(gcog)
    p = _puzzle(google_page_id="42", tags=[10])
    with patch.object(ps.PuzzleJsonDb, "commit") as commit:
        actions = asyncio.run(svc._reconcile_tabs(_hunt(), p, apply=True))
    assert any(a.kind == "tab_create" for a in actions)
    assert p.google_page_id == "77"
    gcog.update_puzzle_info.assert_awaited()
    commit.assert_called()


def test_tab_report_only_does_not_mutate():
    gcog = _gcog(page_name=None)
    svc = _service_with_gsheet(gcog)
    p = _puzzle(google_page_id="42", tags=[10])
    actions = asyncio.run(svc._reconcile_tabs(_hunt(), p, apply=False))
    assert any(a.kind == "tab_create" for a in actions)
    gcog.add_new_puzzle_sheet.assert_not_awaited()


def test_tab_no_cog_is_noop():
    svc = _service()  # bot.get_cog -> None
    p = _puzzle(google_page_id="42", tags=[10])
    actions = asyncio.run(svc._reconcile_tabs(_hunt(), p, apply=True))
    assert actions == []


# --------------------------------------------------------------------------
# M12: reconcile() fetches each spreadsheet's tab snapshot ONCE per run,
# instead of _reconcile_tabs issuing one full spreadsheets().get per puzzle.
# --------------------------------------------------------------------------

def test_the_snapshot_is_fetched_once_per_spreadsheet_not_once_per_puzzle():
    """Three puzzles, not one: with a single puzzle, per-puzzle fetching and
    shared fetching both make exactly one call and the test would prove
    nothing about the fix. _collect_orphan_tabs does its own separate,
    already-single fetch of the main spreadsheet; it is mocked out here so
    its call isn't conflated with the snapshot fetch under test.

    get_page_name_by_id is wired to genuinely re-invoke sheet_list (the real
    production relationship — see puzzles_gsheet.get_page_name_by_id), not
    stubbed as a standalone no-op: if _tab_present ever fell back to it per
    puzzle, this call count would jump from 2 to 5, so the assertion below
    is sensitive to that regression, not just to whether the fetch happens
    at all."""
    gcog = _gcog(page_name="Tide")
    gcog.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": 42, "title": "Tide"}},
    ]})

    async def _get_page_name_by_id(page_id, spreadsheet_id=None):
        sheets = (await gcog.sheet_list(spreadsheet_id))["sheets"]
        for s in sheets:
            if s["properties"]["sheetId"] == int(page_id):
                return s["properties"].get("title")
        return None
    gcog.get_page_name_by_id = AsyncMock(side_effect=_get_page_name_by_id)
    svc = _service_with_gsheet(gcog)
    puzzles = [_puzzle(name=f"P{i}", google_page_id="42", tags=[]) for i in range(3)]
    guild = _guild_with(channels=[], categories=[])
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=puzzles), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         patch.object(svc, "_reconcile_channel", new=AsyncMock(return_value=[])), \
         patch.object(svc, "_collect_orphan_tabs", new=AsyncMock(return_value=None)):
        report = asyncio.run(svc.reconcile(guild, _hunt(), apply=True))
    # _hunt() carries both a main spreadsheet and a solved spreadsheet, so the
    # snapshot is fetched twice total -- not once per puzzle, which would be
    # 3+ calls against three puzzles.
    assert gcog.sheet_list.await_count == 2
    assert report.failures == []


def test_a_puzzle_on_the_solved_sheet_is_checked_against_the_solved_snapshot():
    """A single flat id set across both spreadsheets would pass this only by
    accident: the two page ids are each present in only their OWN
    spreadsheet's snapshot, so a correct implementation must key by
    spreadsheet id to judge both puzzles present."""
    gcog = _gcog(page_name="unused")  # per-puzzle fallback must not be reached

    async def _sheet_list(spreadsheet_id=None):
        if spreadsheet_id == "SS":
            return {"sheets": [{"properties": {"sheetId": 10}}]}
        if spreadsheet_id == "ARC":
            return {"sheets": [{"properties": {"sheetId": 20}}]}
        raise AssertionError(f"unexpected spreadsheet id {spreadsheet_id!r}")
    gcog.sheet_list = AsyncMock(side_effect=_sheet_list)
    svc = _service_with_gsheet(gcog)
    p_main = _puzzle(name="Main", google_page_id="10", on_solved_sheet=False, tags=[])
    p_solved = _puzzle(name="Archived", google_page_id="20", on_solved_sheet=True, tags=[])
    guild = _guild_with(channels=[], categories=[])
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt",
                      return_value=[p_main, p_solved]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         patch.object(svc, "_reconcile_channel", new=AsyncMock(return_value=[])), \
         patch.object(svc, "_collect_orphan_tabs", new=AsyncMock(return_value=None)):
        report = asyncio.run(svc.reconcile(guild, _hunt(), apply=True))
    assert not any(a.kind == "tab_create" for a in report.actions)
    gcog.get_page_name_by_id.assert_not_awaited()


def test_apply_recreates_a_solved_puzzles_missing_tab_on_the_solved_spreadsheet():
    """Ruling R4 (tab hunt): the real cog's location rule decides where the
    recreated tab goes. Two puzzles so the mapping is checked both ways: the
    solved one's blank tab is created on ARC, the live one's on SS."""
    from bot.cogs.puzzles_gsheet import GoogleSheets
    cog = GoogleSheets.__new__(GoogleSheets)
    cog._notify_retry = None
    cog.get_spreadsheet_id = lambda: "SS"
    cog.get_solved_sheet_id = lambda: "ARC"
    created = []

    async def _blank(spreadsheet_id, name, index=None):
        created.append((spreadsheet_id, name))
        return 77
    cog.create_blank_tab = _blank
    cog.get_unique_tab_name = AsyncMock(side_effect=lambda name, sid: name)
    cog.batch_update = AsyncMock()
    cog.compute_insert_index = AsyncMock(return_value=3)
    cog.update_puzzle_info = AsyncMock()
    cog.get_page_name_by_id = AsyncMock(return_value=None)   # both tabs are gone
    solved = _puzzle(name="Done", google_page_id="20", on_solved_sheet=True, tags=[])
    live = _puzzle(name="Live", google_page_id="10", on_solved_sheet=False, tags=[])
    svc = _service_with_gsheet(cog)
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[solved, live]), \
         patch.object(ps.PuzzleJsonDb, "commit"), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         patch.object(svc, "_reconcile_channel", new=AsyncMock(return_value=[])), \
         patch.object(svc, "_fetch_present_tab_ids", new=AsyncMock(return_value=None)), \
         patch.object(svc, "refresh_targets", new=AsyncMock(return_value=[])), \
         patch.object(svc, "refresh_header_links", new=AsyncMock(return_value=[])), \
         patch.object(svc, "_collect_orphan_tabs", new=AsyncMock(return_value=None)):
        asyncio.run(svc.reconcile(_guild_with(), _hunt(), apply=True))
    assert created == [("ARC", "Done"), ("SS", "Live")]


def test_a_failed_snapshot_fetch_falls_back_instead_of_aborting():
    gcog = _gcog(page_name=None)  # per-puzzle path reports the tab missing
    gcog.sheet_list = AsyncMock(side_effect=RuntimeError("quota exceeded"))
    svc = _service_with_gsheet(gcog)
    p = _puzzle(google_page_id="42", tags=[])
    guild = _guild_with(channels=[], categories=[])
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         patch.object(svc, "_reconcile_channel", new=AsyncMock(return_value=[])), \
         patch.object(svc, "_collect_orphan_tabs", new=AsyncMock(return_value=None)):
        report = asyncio.run(svc.reconcile(guild, _hunt(), apply=False))
    assert any(a.kind == "tab_create" for a in report.actions)
    assert report.failures == []
    gcog.get_page_name_by_id.assert_awaited()


# --------------------------------------------------------------------------
# Task 4: Top-level reconcile() — drive + orphan collection
# --------------------------------------------------------------------------

def test_reconcile_collects_orphan_channel():
    cat = _category(500)
    # Real channels carry the ChannelType enum, not the string "text" — and
    # ChannelType.text == "text" is False, so a string here would let a broken
    # type check pass while every real channel gets skipped in production.
    valid = SimpleNamespace(id=111, name="tide", category=cat,
                            type=discord.ChannelType.text)
    orphan = SimpleNamespace(id=222, name="stray", category=cat,
                             type=discord.ChannelType.text)
    cat.channels = [valid, orphan]
    guild = _guild_with(channels=[valid, orphan], categories=[cat])
    _with_chat(cat, guild)
    svc = _service()
    p = _puzzle(channel_id=111, channel_name="tide", google_page_id="1", tags=[10])
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
         patch.object(ps.TagGroupJsonDb, "get_all",
                      return_value=[_row(id=10, name="Round", category_id=500, target_puzzle_id=None,
                                         chat_channel_id=333)]), \
         patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=500)):
        report = asyncio.run(svc.reconcile(guild, _hunt(), apply=False))
    assert (222, "stray") in report.orphan_channels
    assert (111, "tide") not in [(c, n) for c, n in report.orphan_channels]


def test_a_group_promoted_in_place_is_not_a_broken_category():
    """!convert_to_meta keeping the category stores the target's CHANNEL id as
    the group's category_id (hand-test 2026-12-25, check B15). A group whose
    category really is missing is still flagged beside it."""
    guild = _guild_with(channels=[], categories=[])
    svc = _service()
    p = _puzzle(channel_id=111, channel_name="riser", google_page_id="1", tags=[])
    groups = [_row(id=10, category_id=111, target_puzzle_id=p.id, group_code="INPLACE"),
              _row(id=11, category_id=500, target_puzzle_id=None, group_code="GONE")]
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=groups):
        report = asyncio.run(svc.reconcile(guild, _hunt(), apply=False))
    assert [a.target for a in report.actions if a.kind == "round_category_broken"] == ["GONE"]


def test_reconcile_flags_broken_round_category():
    guild = _guild_with(channels=[], categories=[])  # category 500 not present
    svc = _service()
    p = _puzzle(channel_id=111, channel_name="tide", google_page_id="1", tags=[])
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
         patch.object(ps.TagGroupJsonDb, "get_all",
                      return_value=[_row(id=10, category_id=500, target_puzzle_id=7)]):
        report = asyncio.run(svc.reconcile(guild, _hunt(), apply=False))
    assert any(a.kind == "round_category_broken" for a in report.actions)


def test_reconcile_failure_isolated_per_puzzle():
    guild = _guild_with(channels=[], categories=[])
    svc = _service()
    p1 = _puzzle(name="Boom", channel_id=None, channel_name="boom", tags=[10])
    p2 = _puzzle(name="Fine", channel_id=None, channel_name="fine", tags=[10])
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p1, p2]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         patch.object(svc, "_reconcile_channel",
                      side_effect=[RuntimeError("boom"), []]), \
         patch.object(svc, "_reconcile_tabs", new=AsyncMock(return_value=[])):
        report = asyncio.run(svc.reconcile(guild, _hunt(), apply=True))
    assert ("Boom", "boom") in [(t, e) for t, e in report.failures] or \
           any(t == "Boom" for t, _ in report.failures)


async def test_collect_orphan_tabs_skips_structural_tabs():
    """Structural tabs (REFERENCE template tab, Unassigned Puzzles, Evidence)
    and puzzle additional-sheet tabs are never orphans — only a genuinely
    unmatched tab is flagged."""
    def _sheet(sheet_id, title):
        return {"properties": {"sheetId": sheet_id, "title": title}}

    gcog = MagicMock()
    gcog.get_spreadsheet_id.return_value = "SS"
    gcog.sheet_list = AsyncMock(return_value={"sheets": [
        _sheet(100, "Tide"),               # valid puzzle tab
        _sheet(101, "Tide — notes"),       # puzzle additional sheet
        _sheet(200, "Unassigned Puzzles"), # structural (page-id tracked)
        _sheet(201, "Evidence"),           # structural (page-id tracked)
        _sheet(300, "REFERENCE"),          # structural template tab (untracked)
        _sheet(999, "old-puzzle"),         # genuine orphan
    ]})
    svc = _service_with_gsheet(gcog)
    hunt = make_hunt(id=1, google_sheet_id="SS", solved_sheet_id="ARC",
                     unassigned_sheet_page_id=200, evidence_sheet_page_id=201)
    p = _puzzle(google_page_id="100")
    p.additional_sheets = [AdditionalSheetData(google_page_id="101")]
    report = ReconcileReport()
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
         patch.object(ps.SheetsJsonDb, "get_by_hunt", return_value=[]):
        await svc._collect_orphan_tabs(
            hunt, report, {"100", "101", "200", "201", "300", "999"})
    assert report.orphan_tabs == [(999, "old-puzzle")]


# --------------------------------------------------------------------------
# Task 5: Orphan deletion
# --------------------------------------------------------------------------

@pytest.fixture
def nothing_owns_a_tab():
    """The records the orphan delete asks before each tab: none names one."""
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[]), \
         patch.object(ps.SheetsJsonDb, "get_by_hunt", return_value=[]):
        yield


@patch("bot.core.category_layout.channels_in_use", MagicMock(return_value=set()))
def test_delete_orphans_deletes_channels_and_tabs(nothing_owns_a_tab):
    chan = AsyncMock()
    chan.delete = AsyncMock()
    guild = MagicMock()
    guild.get_channel.return_value = chan
    gcog = _gcog()
    gcog.delete_sheet_tab = AsyncMock()
    svc = _service_with_gsheet(gcog)
    report = ReconcileReport()
    report.add_orphan_channel(222, "stray")
    report.add_orphan_tab(333, "Stray Tab")
    deleted, failures = asyncio.run(svc.delete_orphans(guild, _hunt(), report))
    assert deleted == 2
    chan.delete.assert_awaited()
    gcog.delete_sheet_tab.assert_awaited()


def test_delete_orphans_tolerates_missing_channel():
    guild = MagicMock()
    guild.get_channel.return_value = None  # already gone
    svc = _service_with_gsheet(_gcog())
    report = ReconcileReport()
    report.add_orphan_channel(222, "stray")
    deleted, failures = asyncio.run(svc.delete_orphans(guild, _hunt(), report))
    assert deleted == 0


# --------------------------------------------------------------------------
# Task 6: Report formatter
# --------------------------------------------------------------------------

def test_format_report_summarises_counts_and_orphans():
    r = ReconcileReport()
    r.add("channel_create", "Tide")
    r.add("tab_create", "Tide")
    r.add("channel_relink", "Time")
    r.add_orphan_channel(1, "stray")
    r.add_failure("Boom", "kaboom")
    text = Puzzles._format_reconcile_report(r, applied=False)
    assert "channel_create: 1" in text
    assert "tab_create: 1" in text
    assert "1 orphan channel" in text
    assert "Boom" in text  # failures surfaced


def test_format_report_names_orphans():
    r = ReconcileReport()
    r.add_orphan_channel(1, "stray-chan")
    r.add_orphan_tab(2, "Stale Tab")
    text = Puzzles._format_reconcile_report(r, applied=False)
    # The warning that suggests running `apply orphans` should name the items.
    assert "#stray-chan" in text
    assert '"Stale Tab"' in text


def test_format_report_truncates_orphan_names():
    r = ReconcileReport()
    for i in range(25):
        r.add_orphan_channel(i, f"chan-{i}")
    text = Puzzles._format_reconcile_report(r, applied=False)
    assert "#chan-19" in text
    assert "#chan-20" not in text
    assert "…and 5 more" in text


def test_orphan_confirmation_names_items_to_delete():
    r = ReconcileReport()
    r.add_orphan_channel(1, "stray-chan")
    r.add_orphan_tab(2, "Stale Tab")
    text = Puzzles._format_orphan_confirmation(r)
    assert "Delete 1 channel(s) and 1 tab(s)" in text
    assert "#stray-chan" in text
    assert '"Stale Tab"' in text


def test_orphan_confirmation_truncates_long_lists():
    r = ReconcileReport()
    for i in range(25):
        r.add_orphan_channel(i, f"chan-{i}")
    text = Puzzles._format_orphan_confirmation(r, limit=20)
    assert "#chan-0" in text
    assert "#chan-19" in text
    assert "#chan-20" not in text
    assert "…and 5 more" in text


# --------------------------------------------------------------------------
# Task 7: Idempotency / convergence
# --------------------------------------------------------------------------

def test_apply_twice_is_convergent_for_healthy_hunt():
    """A hunt whose channels + tabs already match the DB yields no actions."""
    cat = _category(500)
    chan = SimpleNamespace(id=111, name="tide", category=cat, mention="<#111>",
                           type=discord.ChannelType.text)
    cat.channels = [chan]
    guild = _guild_with(channels=[chan], categories=[cat])
    _with_chat(cat, guild)
    gcog = _gcog(page_name="Tide")  # tab present
    gcog.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": 42, "title": "Tide"}}]})
    bot = MagicMock(); bot.get_cog.return_value = gcog
    svc = PuzzleService(bot, notifier=AsyncMock())
    p = _puzzle(channel_id=111, channel_name="tide", google_page_id="42", tags=[10])
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
         patch.object(ps.TagGroupJsonDb, "get_all",
                      return_value=[_row(id=10, name="Round", category_id=500, target_puzzle_id=None,
                                         chat_channel_id=333)]), \
         patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=500, chat_channel_id=333)):
        report = asyncio.run(svc.reconcile(guild, _hunt(), apply=True))
    assert report.counts() == {}
    assert report.has_orphans() is False
    assert report.failures == []


# --------------------------------------------------------------------------
# M6: reconcile's category scope covers the hunt general + split/overflow
# categories, not just each round's primary category_id
# --------------------------------------------------------------------------

def _cat_rows(*pairs):
    """Join-table rows as (owner_id, category_id) pairs, keyed by owner id for
    a DAO stub's get_for_group."""
    by_owner = {}
    for owner_id, category_id in pairs:
        by_owner.setdefault(owner_id, []).append(
            SimpleNamespace(group_id=owner_id, hunt_id=owner_id,
                            category_id=category_id, role="unsolved", seq=0))
    return by_owner


def _patch_category_daos(group_rows=None, hunt_rows=None):
    """Patch both category join-table DAOs at their puzzle_service lookup site."""
    group_rows = group_rows or {}
    hunt_rows = hunt_rows or {}
    return (
        patch.object(ps.TagGroupCategoryDb, "get_for_group",
                     side_effect=lambda gid: group_rows.get(gid, [])),
        patch.object(ps.HuntCategoryDb, "get_for_group",
                     side_effect=lambda hid: hunt_rows.get(hid, [])),
    )


def test_relink_finds_channel_in_a_round_overflow_category():
    """The round's channels can live in an overflow category recorded in
    tag_group_category, not in its primary category_id. Scoping the relink
    search to primary ids only makes step 2 miss the channel and step 3 create
    a DUPLICATE at guild root (M6)."""
    primary, overflow = _category(500), _category(501)
    existing = SimpleNamespace(id=111, name="tide", category=overflow,
                               mention="<#111>", type=discord.ChannelType.text)
    overflow.channels = [existing]
    guild = _guild_with(channels=[existing], categories=[primary, overflow])
    svc = _service()
    p = _puzzle(name="Tide", channel_id=None, channel_name=None, tags=[10])
    grp = _row(id=10, name="Round", category_id=500, target_puzzle_id=None)
    g_patch, h_patch = _patch_category_daos(group_rows=_cat_rows((10, 500), (10, 501)))
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
         patch.object(ps.PuzzleJsonDb, "commit"), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[grp]), \
         patch.object(ps.TagGroupJsonDb, "get_by_attr", return_value=grp), \
         g_patch, h_patch:
        report = asyncio.run(svc.reconcile(guild, _hunt(id=1), apply=False))
    kinds = [a.kind for a in report.actions]
    assert "channel_relink" in kinds
    assert "channel_create" not in kinds


def test_relink_finds_channel_in_the_hunt_general_category():
    """Channel-home groups park channels in the hunt's own general category
    (hunt.category_id) and its overflow rows — also outside every round's
    primary category_id (M6)."""
    general = _category(900)
    existing = SimpleNamespace(id=111, name="tide", category=general,
                               mention="<#111>", type=discord.ChannelType.text)
    general.channels = [existing]
    guild = _guild_with(channels=[existing], categories=[general])
    svc = _service()
    p = _puzzle(name="Tide", channel_id=None, channel_name=None, tags=[])
    g_patch, h_patch = _patch_category_daos()
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
         patch.object(ps.PuzzleJsonDb, "commit"), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         g_patch, h_patch:
        report = asyncio.run(
            svc.reconcile(guild, _hunt(id=1, category_id=900), apply=False))
    kinds = [a.kind for a in report.actions]
    assert "channel_relink" in kinds
    assert "channel_create" not in kinds


def test_orphan_scan_covers_overflow_categories():
    """A stray channel in an overflow category is as much an orphan as one in
    the primary category — the scan must use the same widened id set (M6)."""
    primary, overflow = _category(500), _category(501)
    valid = SimpleNamespace(id=111, name="tide", category=primary,
                            type=discord.ChannelType.text)
    orphan = SimpleNamespace(id=222, name="stray", category=overflow,
                             type=discord.ChannelType.text)
    primary.channels = [valid]
    overflow.channels = [orphan]
    guild = _guild_with(channels=[valid, orphan], categories=[primary, overflow])
    svc = _service()
    p = _puzzle(channel_id=111, channel_name="tide", tags=[10])
    grp = _row(id=10, name="Round", category_id=500, target_puzzle_id=None)
    g_patch, h_patch = _patch_category_daos(group_rows=_cat_rows((10, 500), (10, 501)))
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[grp]), \
         patch.object(ps.TagGroupJsonDb, "get_by_attr", return_value=grp), \
         g_patch, h_patch:
        report = asyncio.run(svc.reconcile(guild, _hunt(id=1), apply=False))
    assert (222, "stray") in report.orphan_channels
    assert (111, "tide") not in report.orphan_channels


def test_orphan_scan_spares_the_hunt_general_channel():
    """Widening the scan to the hunt's general category brings the hunt's OWN
    channel into range; it is not a puzzle channel and must never be offered
    for deletion by `!reconcile apply-orphans` (M6)."""
    general = _category(900)
    hunt_channel = SimpleNamespace(id=777, name="hunt-general", category=general,
                                   type=discord.ChannelType.text)
    orphan = SimpleNamespace(id=222, name="stray", category=general,
                             type=discord.ChannelType.text)
    general.channels = [hunt_channel, orphan]
    guild = _guild_with(channels=[hunt_channel, orphan], categories=[general])
    svc = _service()
    g_patch, h_patch = _patch_category_daos()
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         g_patch, h_patch:
        report = asyncio.run(svc.reconcile(
            guild, _hunt(id=1, category_id=900, channel_id=777), apply=False))
    assert (777, "hunt-general") not in report.orphan_channels
    assert (222, "stray") in report.orphan_channels


# --------------------------------------------------------------------------
# Existing hunts pick up sheet links on `reconcile apply`
# --------------------------------------------------------------------------

def _run_reconcile_with_links(apply, *, fail_groups=(), link_failures=None, part=None):
    """Run reconcile over two puzzles (one meta group among two groups) and
    return (report, call order, refresh_header_links mock, refresh_targets mock).
    *part* is passed on only when given, so the default run is today's call."""
    svc = _service()
    p1 = _puzzle(name="A", id=1, google_page_id="11")
    p2 = _puzzle(name="B", id=2, google_page_id="22")
    meta = _row(id=10, category_id=None, target_puzzle_id=2)
    plain = _row(id=11, category_id=None, target_puzzle_id=None)
    order = []

    async def tabs(*a, **k):
        order.append("tabs")
        return []

    async def targets(hunt, groups):
        order.append("targets")
        return list(fail_groups)

    async def links(hunt, puzzles, **k):
        order.append("links")
        return link_failures

    async def channel(*a, **k):
        order.append("channel")
        return []

    targets_m = AsyncMock(side_effect=targets)
    links_m = AsyncMock(side_effect=links)
    snapshot_m = AsyncMock(return_value={})
    kw = {} if part is None else {"part": part}
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p1, p2]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[meta, plain]), \
         patch.object(svc, "_fetch_present_tab_ids", new=snapshot_m), \
         patch.object(svc, "_reconcile_channel", new=AsyncMock(side_effect=channel)), \
         patch.object(svc, "_reconcile_tabs", side_effect=tabs), \
         patch.object(svc, "refresh_targets", new=targets_m), \
         patch.object(svc, "refresh_header_links", new=links_m):
        report = asyncio.run(svc.reconcile(_guild_with(), _hunt(), apply=apply, **kw))
    report.snapshot_m = snapshot_m
    # The channel step is the Discord half. The tests that predate the split
    # read the Sheets steps' order only, so `order` keeps just those.
    report.full_order = list(order)
    order[:] = [step for step in order if step != "channel"]
    return report, order, links_m, targets_m, (p1, p2), meta


def test_reconcile_apply_stamps_header_links_for_every_puzzle_after_healing():
    _r, order, links_m, targets_m, puzzles, meta = _run_reconcile_with_links(True)
    links_m.assert_awaited_once()
    assert list(links_m.await_args.args[1]) == list(puzzles)
    # Only the meta group is re-rendered, and links go last so a re-format
    # or recreated tab cannot lose them.
    assert list(targets_m.await_args.args[1]) == [meta]
    assert order == ["tabs", "tabs", "targets", "links"]


def test_reconcile_report_only_writes_no_links_or_rollups():
    _r, order, links_m, targets_m, *_ = _run_reconcile_with_links(False)
    links_m.assert_not_awaited()
    targets_m.assert_not_awaited()
    assert order == ["tabs", "tabs"]


def test_reconcile_apply_reports_a_failed_rollup_but_still_stamps_links():
    report, _o, links_m, *_ = _run_reconcile_with_links(True, fail_groups=[10])
    assert any("10" in t for t, _ in report.failures)
    links_m.assert_awaited_once()


def test_reconcile_apply_lists_each_tab_whose_feeds_line_failed():
    report, *_ = _run_reconcile_with_links(True, link_failures=["A", "B"])
    assert [t for t, _ in report.failures] == ["header links (A)", "header links (B)"]


def test_reconcile_apply_with_no_link_failures_reports_none():
    report, *_ = _run_reconcile_with_links(True, link_failures=[])
    assert report.failures == []


def test_reconcile_apply_refreshes_each_minimeta_table_before_the_links():
    # An unpromoted parent's table is on its hidden group, which the visible
    # groups' refresh misses; older hunts' minimeta tables need their links too.
    # A promoted parent (a visible group's target) is left to that refresh.
    svc = _service()
    mm = _puzzle(name="MM", id=1, google_page_id="11", is_minimeta=True)
    m1 = _puzzle(name="m1", id=2, google_page_id="22", mini_of=1, tags=[])
    m2 = _puzzle(name="m2", id=3, google_page_id="33", mini_of=1, tags=[])
    other = _puzzle(name="Other", id=4, google_page_id="44")
    promoted = _puzzle(name="PM", id=5, google_page_id="55", is_minimeta=True,
                       is_target=True)
    pm1 = _puzzle(name="pm1", id=6, google_page_id="66", mini_of=5, tags=[])
    order = []

    async def minimeta(hunt, puzzle):
        order.append(("minimeta", puzzle.name))

    async def links(hunt, puzzles, **k):
        order.append("links")
        return []

    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt",
                      return_value=[mm, m1, m2, other, promoted, pm1]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         patch.object(svc, "_fetch_present_tab_ids", new=AsyncMock(return_value={})), \
         patch.object(svc, "_reconcile_channel", new=AsyncMock(return_value=[])), \
         patch.object(svc, "_reconcile_tabs", new=AsyncMock(return_value=[])), \
         patch.object(svc, "refresh_targets", new=AsyncMock(return_value=[])), \
         patch.object(svc, "refresh_parent_rollup", new=AsyncMock(side_effect=minimeta)), \
         patch.object(svc, "refresh_header_links", new=AsyncMock(side_effect=links)):
        report = asyncio.run(svc.reconcile(_guild_with(), _hunt(), apply=True))
    assert order == [("minimeta", "MM"), "links"]
    assert report.failures == []


def test_reconcile_apply_reports_a_failed_minimeta_refresh_and_carries_on():
    svc = _service()
    mm = _puzzle(name="MM", id=1, google_page_id="11", is_minimeta=True)
    m1 = _puzzle(name="m1", id=2, google_page_id="22", mini_of=1, tags=[])
    links_m = AsyncMock(return_value=[])
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[mm, m1]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         patch.object(svc, "_fetch_present_tab_ids", new=AsyncMock(return_value={})), \
         patch.object(svc, "_reconcile_channel", new=AsyncMock(return_value=[])), \
         patch.object(svc, "_reconcile_tabs", new=AsyncMock(return_value=[])), \
         patch.object(svc, "refresh_targets", new=AsyncMock(return_value=[])), \
         patch.object(svc, "refresh_parent_rollup",
                      new=AsyncMock(side_effect=RuntimeError("boom"))), \
         patch.object(svc, "refresh_header_links", new=links_m):
        report = asyncio.run(svc.reconcile(_guild_with(), _hunt(), apply=True))
    assert [t for t, _ in report.failures] == ["minimeta roll-up (MM)"]
    links_m.assert_awaited_once()


def _run_reconcile_matching(apply, unassigned_side_effect=None, problems=(), part=None):
    """Run reconcile with every sheet step stubbed; return (report, order)."""
    svc = _service()
    p1 = _puzzle(name="A", id=1, google_page_id="11")
    order = []
    matching_kwargs = []

    async def targets(hunt, groups):
        order.append("targets")
        return []

    async def links(hunt, puzzles, **k):
        order.append("links")
        return []

    async def unassigned(hunt, **kw):
        order.append("unassigned")
        matching_kwargs.append(kw)
        if unassigned_side_effect is not None:
            raise unassigned_side_effect
        return list(problems)

    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p1]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         patch.object(svc, "_fetch_present_tab_ids", new=AsyncMock(return_value={})), \
         patch.object(svc, "_reconcile_channel", new=AsyncMock(return_value=[])), \
         patch.object(svc, "_reconcile_tabs", new=AsyncMock(return_value=[])), \
         patch.object(svc, "refresh_targets", new=AsyncMock(side_effect=targets)), \
         patch.object(svc, "refresh_header_links", new=AsyncMock(side_effect=links)), \
         patch.object(svc, "refresh_matching_tab", new=AsyncMock(side_effect=unassigned)):
        report = asyncio.run(svc.reconcile(
            _guild_with(), _hunt(), apply=apply,
            **({} if part is None else {"part": part})))
    report.matching_kwargs = matching_kwargs
    return report, order


def test_reconcile_apply_rebuilds_the_matching_tab():
    # Awaited, not fire-and-forget: reconcile must report a failure, and the
    # dashboard's Reconcile panel is the only web route to this rebuild.
    report, order = _run_reconcile_matching(True)
    assert order == ["targets", "unassigned", "links"]
    assert report.failures == []


def test_reconcile_apply_rebuilds_the_matching_tab_as_rebuild_matching_does():
    # Documented as "the Meta Matching tab (as !rebuild_matching)": that
    # includes repairing rows 1-2, which only rewrite_header_rows does, and
    # rebuilding a tab whose Table is really gone (repair_missing_tables).
    report, _order = _run_reconcile_matching(True)
    assert report.matching_kwargs == [{"rewrite_header_rows": True,
                                       "repair_missing_tables": True, "repairs": []}]


def test_reconcile_report_only_leaves_the_matching_tab_alone():
    _report, order = _run_reconcile_matching(False)
    assert "unassigned" not in order


def test_reconcile_apply_reports_a_failed_matching_rebuild_and_carries_on():
    report, order = _run_reconcile_matching(True, RuntimeError("quota"))
    assert [t for t, _ in report.failures] == ["Meta Matching tab"]
    assert order[-1] == "links"


def test_reconcile_apply_names_a_table_the_matching_refresh_could_not_update():
    # A missing Table is not an exception: refresh_matching_tab returns it, and
    # the report must carry it rather than read as a clean rebuild (M2).
    report, order = _run_reconcile_matching(
        True, problems=["the MatchingFeeders table is missing from the tab"])
    assert [t for t, _ in report.failures] == ["Meta Matching tab"]
    assert "MatchingFeeders table is missing" in str(report.failures[0][1])
    assert order[-1] == "links"


# --------------------------------------------------------------------------
# Files mode: each puzzle's own file in the hunt's Drive folders
# --------------------------------------------------------------------------

_SHEET_MIME = "application/vnd.google-apps.spreadsheet"
_FOLDER_MIME = "application/vnd.google-apps.folder"


def _files_hunt(**kw):
    return make_hunt(id=1, name="Hunt", google_sheet_id="REF", solved_sheet_id="",
                     sheet_mode="files", drive_folder_id="FOLDER",
                     solved_folder_id="SOLVED", **kw)


def _files_gcog(folders, tabs):
    """folders: {folder_id: [(file_id, name[, mimeType])]};
    tabs: {spreadsheet_id: [(sheetId, title)]} in tab order."""
    g = _gcog()
    g.get_spreadsheet_id.return_value = "REF"
    g.get_solved_sheet_id.return_value = ""

    async def _list_folder(folder_id):
        return [{"id": e[0], "name": e[1],
                 "mimeType": e[2] if len(e) > 2 else _SHEET_MIME}
                for e in folders.get(folder_id, [])]

    async def _sheet_list(spreadsheet_id=None):
        if spreadsheet_id not in tabs:
            raise AssertionError(f"unexpected read of {spreadsheet_id!r}")
        return {"sheets": [{"properties": {"sheetId": sid, "title": title, "index": i}}
                           for i, (sid, title) in enumerate(tabs[spreadsheet_id])]}
    g.list_folder = AsyncMock(side_effect=_list_folder)
    g.sheet_list = AsyncMock(side_effect=_sheet_list)
    g.get_page_name_by_id = AsyncMock(side_effect=AssertionError("per-tab lookup"))
    g.get_file = AsyncMock(return_value=None)   # default: the file is gone (404)
    g.move_file = AsyncMock()
    g.rename_file = AsyncMock()
    g.delete_file = AsyncMock()
    g.delete_sheet_tab = AsyncMock()
    g.mini_insert_index = AsyncMock(return_value=1)
    return g


def _run_files(gcog, puzzles, *, apply, loose=(), hunt=None, part=None):
    svc = _service_with_gsheet(gcog)
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=puzzles), \
         patch.object(ps.PuzzleJsonDb, "commit") as commit, \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         patch.object(ps.SheetsJsonDb, "get_by_hunt", return_value=list(loose)), \
         patch.object(svc, "_reconcile_channel", new=AsyncMock(return_value=[])), \
         patch.object(svc, "refresh_targets", new=AsyncMock(return_value=[])), \
         patch.object(svc, "refresh_parent_rollup", new=AsyncMock()), \
         patch.object(svc, "refresh_header_links", new=AsyncMock(return_value=[])):
        report = asyncio.run(svc.reconcile(_guild_with(), hunt or _files_hunt(),
                                           apply=apply,
                                           **({} if part is None else {"part": part})))
    return report, commit


def _own(name, pid, file_id, page="0", solved=False):
    return _puzzle(name=name, id=pid, google_sheet_id=file_id, google_page_id=page,
                   solved=solved, tags=[])


def _healthy_files_hunt():
    a = _own("A", 1, "FA")
    b = _own("B", 2, "FB", solved=True)
    mm = _own("MM", 3, "FMM", page="100")
    m1 = _puzzle(name="m1", id=4, google_sheet_id="FMM", google_page_id="101",
                 mini_of=3, tags=[])
    m2 = _puzzle(name="m2", id=5, google_sheet_id="FMM", google_page_id="102",
                 mini_of=3, tags=[])
    folders = {
        "FOLDER": [("FA", "A"), ("FMM", "MM"), ("REF", "Hunt Reference"),
                   ("SOLVED", "Solved", _FOLDER_MIME)],
        "SOLVED": [("FB", "B")],
    }
    tabs = {
        "FMM": [(100, "MM"), (101, "m1"), (102, "m2")],
        "REF": [(1, "REFERENCE"), (500, "Loose notes")],
    }
    return [a, b, mm, m1, m2], folders, tabs


def test_a_healthy_files_hunt_reports_nothing():
    """Spec acceptance 7, and the read budget: each folder listed once, one
    read of the minimeta's file (two minis, still one), the reference read twice
    for the orphan scan (at the start and at the end) -- no read of any other puzzle's file."""
    puzzles, folders, tabs = _healthy_files_hunt()
    gcog = _files_gcog(folders, tabs)
    report, _ = _run_files(gcog, puzzles, apply=False,
                           loose=[SimpleNamespace(google_page_id="500")])
    assert report.counts() == {}
    assert report.stray_files == []
    assert report.orphan_tabs == []
    assert report.has_orphans() is False
    assert report.failures == []
    assert sorted(c.args[0] for c in gcog.list_folder.await_args_list) == ["FOLDER", "SOLVED"]
    assert sorted(c.args[0] for c in gcog.sheet_list.await_args_list) == ["FMM", "REF", "REF"]


def test_apply_on_a_healthy_files_hunt_changes_nothing():
    puzzles, folders, tabs = _healthy_files_hunt()
    gcog = _files_gcog(folders, tabs)
    gcog.create_puzzle_file = AsyncMock()
    report, _ = _run_files(gcog, puzzles, apply=True,
                           loose=[SimpleNamespace(google_page_id="500")])
    assert report.counts() == {}
    gcog.create_puzzle_file.assert_not_awaited()
    gcog.move_file.assert_not_awaited()
    gcog.rename_file.assert_not_awaited()
    gcog.add_new_puzzle_sheet.assert_not_awaited()


def test_a_folder_with_no_id_is_never_listed():
    """An empty folder id must not reach list_folder (Drive would read it as
    the service account's root); with no Solved folder a solved puzzle
    belongs in the hunt folder."""
    b = _own("B", 2, "FB", solved=True)
    gcog = _files_gcog({"FOLDER": [("FB", "B")]}, {"REF": []})
    report, _ = _run_files(gcog, [b], apply=False,
                           hunt=make_hunt(id=1, google_sheet_id="REF", solved_sheet_id="",
                                          sheet_mode="files", drive_folder_id="FOLDER",
                                          solved_folder_id=""))
    assert [c.args[0] for c in gcog.list_folder.await_args_list] == ["FOLDER"]
    assert report.counts() == {}


def test_a_failed_folder_listing_is_a_failure_not_a_wave_of_file_creates():
    a = _own("A", 1, "FA")
    b = _own("B", 2, "FB")
    gcog = _files_gcog({}, {"REF": []})
    gcog.list_folder = AsyncMock(side_effect=RuntimeError("drive down"))
    gcog.create_puzzle_file = AsyncMock()
    report, _ = _run_files(gcog, [a, b], apply=True)
    assert report.counts() == {}
    assert len(report.failures) == 1
    gcog.create_puzzle_file.assert_not_awaited()


def test_a_missing_file_is_reported_file_create_without_touching_drive():
    # Stage 2 (2026-12-24): a puzzle is a missing FILE when it has no sheet at all (no
    # file id and no tab); with a tab it is a tab of the hunt's spreadsheet, in any mode.
    no_id = _own("NoId", 1, "", page="")
    gone = _own("Gone", 2, "GONE")
    gcog = _files_gcog({"FOLDER": [], "SOLVED": []}, {"REF": []})
    gcog.create_puzzle_file = AsyncMock()
    report, commit = _run_files(gcog, [no_id, gone], apply=False)
    assert [(a.kind, a.target) for a in report.actions] == [
        ("file_create", "NoId"), ("file_create", "Gone")]
    gcog.create_puzzle_file.assert_not_awaited()
    commit.assert_not_called()


def test_apply_creates_a_missing_file_in_the_folder_for_its_solved_state():
    """Two puzzles so the folder choice is a mapping: unsolved -> hunt folder,
    solved -> Solved (no follow-up move needed)."""
    # Stage 2 (2026-12-24): a puzzle is a missing FILE when it has no sheet at all (no
    # file id and no tab); with a tab it is a tab of the hunt's spreadsheet, in any mode.
    open_ = _own("Open", 1, "", page="")
    done = _own("Done", 2, "GONE", solved=True)
    gcog = _files_gcog({"FOLDER": [], "SOLVED": []}, {"REF": []})

    async def _create(puzzle, folder_id, header_links=None):
        puzzle.google_sheet_id = f"NEW-{puzzle.name}"
        puzzle.google_page_id = "0"
    gcog.create_puzzle_file = AsyncMock(side_effect=_create)
    report, commit = _run_files(gcog, [open_, done], apply=True)
    assert [(c.args[0].name, c.args[1]) for c in gcog.create_puzzle_file.await_args_list] == [
        ("Open", "FOLDER"), ("Done", "SOLVED")]
    assert open_.google_sheet_id == "NEW-Open"
    assert done.google_sheet_id == "NEW-Done"
    committed = [c.args[0] for c in commit.call_args_list]
    assert open_ in committed and done in committed
    assert report.counts() == {"file_create": 2}


def _http_error(status):
    from googleapiclient.errors import HttpError
    resp = MagicMock()
    resp.status = status
    resp.reason = "x"
    return HttpError(resp, b"{}")


def _live_elsewhere(name="Elsewhere", parents=("SUB",), trashed=False):
    return {"id": "x", "name": name, "parents": list(parents), "trashed": trashed}


def test_a_live_file_outside_both_folders_is_moved_not_recreated():
    """F1: in neither listing is not gone. Report and apply: move home with
    from_folder=None (all actual parents removed), no copy, id unchanged."""
    a = _own("A", 1, "FA")
    done = _own("Done", 2, "FD", solved=True)
    gcog = _files_gcog({"FOLDER": [], "SOLVED": []}, {"REF": []})
    gcog.get_file = AsyncMock(side_effect=lambda fid: _live_elsewhere(
        name="A" if fid == "FA" else "Done"))
    gcog.create_puzzle_file = AsyncMock()
    report, _ = _run_files(gcog, [a, done], apply=False)
    assert [(x.kind, x.target) for x in report.actions] == [
        ("file_move", "A"), ("file_move", "Done")]
    gcog.move_file.assert_not_awaited()
    gcog.create_puzzle_file.assert_not_awaited()
    report, commit = _run_files(gcog, [a, done], apply=True)
    assert [(c.args, c.kwargs) for c in gcog.move_file.await_args_list] == [
        (("FA", "FOLDER", None), {}), (("FD", "SOLVED", None), {})]
    gcog.create_puzzle_file.assert_not_awaited()
    assert (a.google_sheet_id, done.google_sheet_id) == ("FA", "FD")
    commit.assert_not_called()


def test_a_live_file_elsewhere_with_a_wrong_name_is_also_renamed():
    a = _own("A", 1, "FA")
    gcog = _files_gcog({"FOLDER": [], "SOLVED": []}, {"REF": []})
    gcog.get_file = AsyncMock(return_value=_live_elsewhere(name="Old name"))
    report, _ = _run_files(gcog, [a], apply=True)
    assert [x.kind for x in report.actions] == ["file_move", "file_rename"]
    gcog.rename_file.assert_awaited_once_with("FA", "A")


def test_a_trashed_file_is_recreated():
    a = _own("A", 1, "FA")
    gcog = _files_gcog({"FOLDER": [], "SOLVED": []}, {"REF": []})
    gcog.get_file = AsyncMock(return_value=_live_elsewhere(trashed=True))
    report, _ = _run_files(gcog, [a], apply=False)
    assert [(x.kind, x.target) for x in report.actions] == [("file_create", "A")]


def test_a_failed_file_lookup_is_a_failure_with_no_create_and_no_move():
    """Never create (or move) on uncertainty; the other puzzle is unaffected."""
    a = _own("A", 1, "FA")
    b = _own("B", 2, "FB")
    gcog = _files_gcog({"FOLDER": [("FB", "B")], "SOLVED": []}, {"REF": []})
    gcog.get_file = AsyncMock(side_effect=_http_error(500))
    gcog.create_puzzle_file = AsyncMock()
    report, _ = _run_files(gcog, [a, b], apply=True)
    assert report.counts() == {}
    assert len(report.failures) == 1 and "A" in report.failures[0][0]
    gcog.create_puzzle_file.assert_not_awaited()
    gcog.move_file.assert_not_awaited()
    gcog.get_file.assert_awaited_once_with("FA")


def test_each_puzzle_gets_its_own_file_decision():
    """One live-elsewhere, one 404 (and a healthy one that is never looked up)."""
    live = _own("Live", 1, "FL")
    gone = _own("Gone", 2, "FG")
    ok = _own("Ok", 3, "FO")
    gcog = _files_gcog({"FOLDER": [("FO", "Ok")], "SOLVED": []}, {"REF": []})

    async def _get(fid):
        return _live_elsewhere(name="Live") if fid == "FL" else None
    gcog.get_file = AsyncMock(side_effect=_get)
    gcog.create_puzzle_file = AsyncMock()
    report, _ = _run_files(gcog, [live, gone, ok], apply=False)
    assert [(x.kind, x.target) for x in report.actions] == [
        ("file_move", "Live"), ("file_create", "Gone")]
    assert sorted(c.args[0] for c in gcog.get_file.await_args_list) == ["FG", "FL"]


def test_a_file_in_the_wrong_folder_is_moved_both_ways():
    """Two instances, so a reversed from/to would fail one of them."""
    open_in_solved = _own("Open", 1, "FO")
    solved_in_live = _own("Done", 2, "FD", solved=True)
    folders = {"FOLDER": [("FD", "Done")], "SOLVED": [("FO", "Open")]}
    gcog = _files_gcog(folders, {"REF": []})
    report, _ = _run_files(gcog, [open_in_solved, solved_in_live], apply=False)
    assert report.counts() == {"file_move": 2}
    gcog.move_file.assert_not_awaited()

    gcog = _files_gcog(folders, {"REF": []})
    report, _ = _run_files(gcog, [open_in_solved, solved_in_live], apply=True)
    assert [c.args for c in gcog.move_file.await_args_list] == [
        ("FO", "FOLDER", "SOLVED"), ("FD", "SOLVED", "FOLDER")]


def test_a_misnamed_file_is_renamed_to_the_puzzle_name():
    a = _own("Tide", 1, "FA")
    gcog = _files_gcog({"FOLDER": [("FA", "Old name")]}, {"REF": []})
    report, _ = _run_files(gcog, [a], apply=False)
    assert [(x.kind, x.target) for x in report.actions] == [("file_rename", "Tide")]
    gcog.rename_file.assert_not_awaited()

    gcog = _files_gcog({"FOLDER": [("FA", "Old name")]}, {"REF": []})
    _run_files(gcog, [a], apply=True)
    gcog.rename_file.assert_awaited_once_with("FA", "Tide")


def test_the_solved_spreadsheet_in_the_folder_is_not_a_stray():
    """A tabs hunt switched to files keeps its solved spreadsheet, inside the
    hunt's folder (hand-test 2026-12-25, check B22)."""
    a = _own("A", 1, "FA")
    folders = {"FOLDER": [("FA", "A"), ("REF", "Hunt"), ("ARC", "Hunt Archive"),
                          ("SOLVED", "Solved", _FOLDER_MIME), ("STRAY1", "notes")]}
    gcog = _files_gcog(folders, {"REF": []})
    report, _ = _run_files(gcog, [a], apply=False, hunt=_files_hunt_with_archive())
    assert report.stray_files == [("STRAY1", "notes")]


def _files_hunt_with_archive():
    hunt = _files_hunt()
    hunt.solved_sheet_id = "ARC"
    return hunt


def test_a_stray_file_is_reported_and_never_deleted(nothing_owns_a_tab):
    """Neither the reference, the Solved subfolder nor a puzzle's file is a
    stray; `apply orphans` (delete_orphans) leaves the stray alone."""
    a = _own("A", 1, "FA")
    folders = {"FOLDER": [("FA", "A"), ("REF", "Hunt Reference"),
                          ("SOLVED", "Solved", _FOLDER_MIME), ("STRAY1", "notes")],
               "SOLVED": [("STRAY2", "old copy")]}
    gcog = _files_gcog(folders, {"REF": [(999, "old-tab")]})
    report, _ = _run_files(gcog, [a], apply=True)
    assert report.stray_files == [("STRAY1", "notes"), ("STRAY2", "old copy")]
    assert report.orphan_tabs == [(999, "old-tab")]
    guild = _guild_with()
    svc = _service_with_gsheet(gcog)
    deleted, failures = asyncio.run(svc.delete_orphans(guild, _files_hunt(), report))
    assert deleted == 1       # the orphan tab only
    gcog.delete_sheet_tab.assert_awaited_once_with(999, "REF")
    gcog.delete_file.assert_not_awaited()
    assert report.stray_files == [("STRAY1", "notes"), ("STRAY2", "old copy")]


def test_stray_files_alone_are_not_orphans_to_delete():
    gcog = _files_gcog({"FOLDER": [("STRAY", "notes")]}, {"REF": []})
    report, _ = _run_files(gcog, [], apply=False)
    assert report.stray_files == [("STRAY", "notes")]
    assert report.has_orphans() is False


def _minimeta_family(mm_file):
    mm = _own("MM", 3, mm_file, page="100")
    m1 = _puzzle(name="m1", id=4, google_sheet_id=mm_file, google_page_id="101",
                 mini_of=3, tags=[])
    m2 = _puzzle(name="m2", id=5, google_sheet_id=mm_file, google_page_id="102",
                 mini_of=3, tags=[])
    return mm, m1, m2


def test_a_missing_minimeta_file_is_one_file_create_not_a_tab_create_per_mini():
    mm, m1, m2 = _minimeta_family("GONE")
    gcog = _files_gcog({"FOLDER": [], "SOLVED": []}, {"REF": []})
    report, _ = _run_files(gcog, [m1, mm, m2], apply=False)
    assert [(a.kind, a.target) for a in report.actions] == [("file_create", "MM")]


def test_recreating_a_minimeta_file_recreates_its_minis_tabs_with_new_ids():
    """Two minis: each lands in the new file, by the mini index rule over the
    minis already recreated, in order, and is committed with the new id."""
    mm, m1, m2 = _minimeta_family("GONE")
    gcog = _files_gcog({"FOLDER": [], "SOLVED": []}, {"REF": []})

    async def _create(puzzle, folder_id, header_links=None):
        puzzle.google_sheet_id = "NEWFILE"
        puzzle.google_page_id = "900"
    gcog.create_puzzle_file = AsyncMock(side_effect=_create)
    seen = []

    async def _index(minimeta, minis):
        seen.append((minimeta.name, [m.name for m in minis]))
        return len(minis) + 1
    gcog.mini_insert_index = AsyncMock(side_effect=_index)
    pages = iter(["901", "902"])

    async def _add(puzzle, index, **kw):
        assert puzzle.google_sheet_id == "NEWFILE"   # addressed at the new file
        puzzle.google_page_id = next(pages)
    gcog.add_new_puzzle_sheet = AsyncMock(side_effect=_add)
    report, commit = _run_files(gcog, [m1, mm, m2], apply=True)
    assert [(c.args[0].name, c.args[1]) for c in gcog.add_new_puzzle_sheet.await_args_list] == [
        ("m1", 1), ("m2", 2)]
    assert seen == [("MM", []), ("MM", ["m1"])]
    assert (m1.google_sheet_id, m1.google_page_id) == ("NEWFILE", "901")
    assert (m2.google_sheet_id, m2.google_page_id) == ("NEWFILE", "902")
    committed = [c.args[0] for c in commit.call_args_list]
    assert mm in committed and m1 in committed and m2 in committed
    assert report.counts() == {"file_create": 1}


def test_a_missing_mini_tab_is_found_by_one_read_and_recreated():
    mm, m1, m2 = _minimeta_family("FMM")
    folders = {"FOLDER": [("FMM", "MM")], "SOLVED": []}
    tabs = {"FMM": [(100, "MM"), (101, "m1")], "REF": []}     # m2's tab gone
    gcog = _files_gcog(folders, tabs)
    report, _ = _run_files(gcog, [mm, m1, m2], apply=False)
    assert [(a.kind, a.target) for a in report.actions] == [("tab_create", "m2")]
    assert [c.args[0] for c in gcog.sheet_list.await_args_list].count("FMM") == 1

    gcog = _files_gcog(folders, tabs)
    gcog.mini_insert_index = AsyncMock(return_value=2)
    _run_files(gcog, [mm, m1, m2], apply=True)
    gcog.add_new_puzzle_sheet.assert_awaited_once_with(m2, 2)


def _loose_sheet_orphan_scan(hunt, spreadsheet_id):
    gcog = MagicMock()
    gcog.get_spreadsheet_id.return_value = spreadsheet_id
    gcog.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": 100, "title": "Tide"}},
        {"properties": {"sheetId": 500, "title": "Loose notes"}},
        {"properties": {"sheetId": 501, "title": "Loose answers"}},
        {"properties": {"sheetId": 999, "title": "old-puzzle"}},
    ]})
    svc = _service_with_gsheet(gcog)
    p = _puzzle(google_page_id="100")
    p.additional_sheets = []
    report = ReconcileReport()
    loose = [SimpleNamespace(google_page_id="500"), SimpleNamespace(google_page_id="501")]
    with patch.object(ps.SheetsJsonDb, "get_by_hunt", return_value=loose) as by_hunt, \
         patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]):
        asyncio.run(svc._collect_orphan_tabs(hunt, report, {"100", "500", "501", "999"}))
    by_hunt.assert_called_once_with(hunt.id)
    gcog.sheet_list.assert_awaited_once_with(spreadsheet_id)
    return report


def test_a_loose_hunt_sheet_is_not_an_orphan_tab_in_a_tab_hunt():
    """Data-loss fix: `apply orphans` deleted every loose hunt sheet."""
    report = _loose_sheet_orphan_scan(_hunt(), "SS")
    assert report.orphan_tabs == [(999, "old-puzzle")]


def test_a_loose_hunt_sheet_is_not_an_orphan_tab_in_a_files_hunt():
    report = _loose_sheet_orphan_scan(_files_hunt(), "REF")
    assert report.orphan_tabs == [(999, "old-puzzle")]


def test_format_report_names_stray_files_as_never_deleted():
    r = ReconcileReport()
    r.add("file_move", "Tide")
    r.add_stray_file("F1", "notes")
    r.add_stray_file("F2", "old copy")
    text = Puzzles._format_reconcile_report(r, applied=False)
    assert "file_move: 1" in text
    assert "2 stray files" in text
    assert '"notes"' in text and '"old copy"' in text
    assert "never deleted" in text


def test_orphan_scan_spares_a_metaless_groups_chat_channel():
    """A metaless group's chat channel is no puzzle's and not the hunt's, but it
    is in use: it must never be reported as an orphan, because apply-orphans
    deletes what is reported (it shares _reserved_channel_ids with relinking)."""
    cat = _category(500)
    chat = SimpleNamespace(id=333, name="odds-and-ends", category=cat,
                           type=discord.ChannelType.text)
    stray = SimpleNamespace(id=222, name="stray", category=cat,
                            type=discord.ChannelType.text)
    cat.channels = [chat, stray]
    guild = _guild_with(channels=[chat, stray], categories=[cat])
    svc = _service()
    group = _row(id=10, category_id=500, target_puzzle_id=None,
                            has_target=False, chat_channel_id=333)
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[group]):
        report = asyncio.run(svc.reconcile(guild, _hunt(), apply=False))
    assert (222, "stray") in report.orphan_channels
    assert 333 not in [cid for cid, _ in report.orphan_channels]


# --- a stub left by a move in the last hour (sheet engine stage 3) -------------

def test_reconcile_expects_a_pending_stub_file():
    """A puzzle moved out of its own file less than an hour ago: the old file
    still sits in the folder, holding the stub, until the worker deletes it.
    Without the stub row the same file is stray."""
    puzzles, folders, tabs = _healthy_files_hunt()
    folders["FOLDER"].append(("OLDOWN", "Hall"))
    loose = [SimpleNamespace(google_page_id="500")]
    with patch.object(ps, "SheetMovesDb") as moves:
        moves.pending_stubs_in_hunt.return_value = [
            {"from_sheet_id": "OLDOWN", "from_page_id": "900", "from_kind": "own"}]
        report, _ = _run_files(_files_gcog(folders, tabs), puzzles, apply=False, loose=loose)
    assert report.stray_files == []
    with patch.object(ps, "SheetMovesDb") as moves:
        moves.pending_stubs_in_hunt.return_value = []
        report, _ = _run_files(_files_gcog(folders, tabs), puzzles, apply=False, loose=loose)
    assert report.stray_files == [("OLDOWN", "Hall")]


def test_reconcile_does_not_offer_a_pending_stub_tab_for_deletion():
    puzzles, folders, tabs = _healthy_files_hunt()
    tabs["REF"].append((777, "Moved: Hall"))
    loose = [SimpleNamespace(google_page_id="500")]
    with patch.object(ps, "SheetMovesDb") as moves:
        moves.pending_stubs_in_hunt.return_value = [
            {"from_sheet_id": "REF", "from_page_id": "777", "from_kind": "hunt"}]
        report, _ = _run_files(_files_gcog(folders, tabs), puzzles, apply=False, loose=loose)
    assert report.orphan_tabs == []
    with patch.object(ps, "SheetMovesDb") as moves:
        moves.pending_stubs_in_hunt.return_value = []
        report, _ = _run_files(_files_gcog(folders, tabs), puzzles, apply=False, loose=loose)
    assert report.orphan_tabs == [(777, "Moved: Hall")]


def test_reconcile_scans_no_tabs_when_the_stubs_cannot_be_read():
    """An unread exclusion would offer a stub tab to `apply orphans`."""
    puzzles, folders, tabs = _healthy_files_hunt()
    tabs["REF"].append((777, "Moved: Hall"))
    with patch.object(ps, "SheetMovesDb") as moves:
        moves.pending_stubs_in_hunt.side_effect = RuntimeError("db down")
        report, _ = _run_files(_files_gcog(folders, tabs), puzzles, apply=False,
                               loose=[SimpleNamespace(google_page_id="500")])
    assert report.orphan_tabs == []


# --------------------------------------------------------------------------
# Several channels placed in one run (user, 2026-12-25): one request per category
# --------------------------------------------------------------------------

def _chan(cid, name, position, category):
    return SimpleNamespace(id=cid, name=name, position=position, category=category,
                           mention=f"<#{cid}>", edit=AsyncMock())


def _text_category(*names_positions, cid=500):
    """_divided_category whose channels are text channels, as the placement
    reads the category's text_channels."""
    cat = _divided_category(*names_positions, cid=cid)
    for ch in cat.channels:
        ch.type = discord.ChannelType.text
    return cat


def _run_placements(placements):
    report = ReconcileReport()
    guild = MagicMock()
    with patch.object(ps.category_layout, "apply_category_order", AsyncMock()) as order:
        asyncio.run(ps.PuzzleService._apply_channel_placements(guild, placements, report))
    return order, report, guild


def test_a_whole_hunt_reconcile_records_placements_and_moves_nothing_itself():
    """With several channels to place, a loop of single moves scattered them
    either side of the solved line: each move makes discord.py renumber every
    text channel in the server from a cache the last move has not reached."""
    cat = _divided_category(("open", 10), (ps.SOLVE_DIVIDER, 11), ("done", 12))
    elsewhere = _category(600)
    tide = _chan(999, "tide", 40, elsewhere)
    elsewhere.channels = [tide]
    guild = _guild_with(channels=list(cat.channels) + [tide], categories=[cat, elsewhere])
    p = _puzzle(channel_id=999, channel_name="tide", tags=[10], solved=True)
    placements: dict = {}
    with patch.object(ps.TagGroupJsonDb, "get_by_attr",
                      return_value=_row(id=10, category_id=500)):
        actions = asyncio.run(_service()._reconcile_channel(
            guild, _hunt(), p, None, apply=True, placements=placements))

    assert [a.kind for a in actions] == ["channel_move"]
    assert sent(guild) == []
    assert placements == {500: (cat, [(tide, True)])}


def test_placements_go_in_one_request_per_category_either_side_of_the_line():
    cat = _text_category(("general", 1), ("open", 2), (ps.SOLVE_DIVIDER, 3), ("done", 4))
    general, open_, line, done = cat.channels
    elsewhere = _category(600)
    a, b = _chan(801, "a", 40, elsewhere), _chan(802, "b", 41, elsewhere)
    c, d = _chan(803, "c", 42, elsewhere), _chan(804, "d", 43, elsewhere)

    order, report, guild = _run_placements(
        {500: (cat, [(a, False), (c, True), (b, False), (d, True)])})

    # Unsolved just above the line, solved at the end, each in the order found;
    # what was already there keeps its order.
    order.assert_awaited_once_with(
        guild, cat, [general, open_, a, b, line, done, c, d], reason="reconcile")
    for ch in (a, b, c, d):
        ch.edit.assert_not_awaited()
    assert report.failures == []


def test_a_channel_on_the_wrong_side_in_its_own_category_is_taken_out_and_put_back():
    cat = _text_category(("stuck", 1), ("open", 2), (ps.SOLVE_DIVIDER, 3), ("late", 4))
    stuck, open_, line, late = cat.channels      # stuck is solved, late is unsolved

    order, _, guild = _run_placements({500: (cat, [(stuck, True), (late, False)])})

    order.assert_awaited_once_with(guild, cat, [open_, late, line, stuck], reason="reconcile")


def test_a_category_with_no_line_takes_them_all_at_the_end():
    cat = _text_category(("general", 1), ("open", 2))
    a, b = _chan(801, "a", 40, None), _chan(802, "b", 41, None)

    order, _, guild = _run_placements({500: (cat, [(b, True), (a, False)])})

    order.assert_awaited_once_with(guild, cat, [*cat.channels, a, b], reason="reconcile")


def test_one_category_failing_is_recorded_and_the_next_is_still_placed():
    first = _text_category((ps.SOLVE_DIVIDER, 1), cid=500)
    second = _text_category((ps.SOLVE_DIVIDER, 1), cid=501)
    first.name, second.name = "Plum", "Big Top"
    a, b = _chan(801, "a", 40, None), _chan(802, "b", 41, None)
    report = ReconcileReport()
    guild = MagicMock()
    order = AsyncMock(side_effect=[RuntimeError("Discord 500"), None])
    with patch.object(ps.category_layout, "apply_category_order", order):
        asyncio.run(ps.PuzzleService._apply_channel_placements(
            guild, {500: (first, [(a, False)]), 501: (second, [(b, False)])}, report))

    assert order.await_count == 2
    assert [name for name, _ in report.failures] == ["channels of Plum"]


def test_a_report_only_reconcile_places_nothing():
    order, report, _ = _run_placements(None)
    order.assert_not_awaited()
    assert report.failures == []


# --------------------------------------------------------------------------
# Split reconcile: Discord only / Sheets only (default: both, as before)
# --------------------------------------------------------------------------

def test_the_default_run_does_both_halves_channel_before_tab_for_each_puzzle():
    report, *_ = _run_reconcile_with_links(True)
    assert report.full_order == ["channel", "tabs", "channel", "tabs", "targets", "links"]
    report.snapshot_m.assert_awaited_once()
    assert report.part == "all"


def test_part_all_is_the_default_run():
    report, *_ = _run_reconcile_with_links(True, part="all")
    assert report.full_order == ["channel", "tabs", "channel", "tabs", "targets", "links"]


def test_a_sheets_only_apply_runs_every_sheet_step_and_no_channel_step():
    report, *_ = _run_reconcile_with_links(True, part="sheets")
    assert report.full_order == ["tabs", "tabs", "targets", "links"]
    report.snapshot_m.assert_awaited_once()
    assert report.part == "sheets"


def test_a_discord_only_apply_runs_the_channel_step_and_no_sheet_step():
    report, _o, links_m, targets_m, *_ = _run_reconcile_with_links(True, part="discord")
    assert report.full_order == ["channel", "channel"]
    report.snapshot_m.assert_not_awaited()
    targets_m.assert_not_awaited()
    links_m.assert_not_awaited()
    assert report.part == "discord"


def test_a_discord_only_apply_leaves_the_matching_tab_and_roll_ups_alone():
    _report, order = _run_reconcile_matching(True, part="discord")
    assert order == []


def test_a_sheets_only_apply_still_rebuilds_the_matching_tab():
    _report, order = _run_reconcile_matching(True, part="sheets")
    assert order == ["targets", "unassigned", "links"]


def test_an_unknown_part_is_refused_before_anything_runs():
    svc = _service()
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt") as load:
        with pytest.raises(ValueError):
            asyncio.run(svc.reconcile(_guild_with(), _hunt(), apply=True, part="both"))
    load.assert_not_called()


class _UntouchableGuild:
    """A guild a Sheets-only run must never read: any attribute raises."""
    def __getattr__(self, name):
        raise AssertionError(f"Sheets-only reconcile touched guild.{name}")


def _run_split(part, *, apply, guild=None):
    """One hunt with something wrong on BOTH sides, so each half has findings
    the other half's run must not report: a puzzle whose channel is fine but
    whose tab is missing, an orphan channel, an orphan tab, and a group whose
    category is gone. Returns (report, sheets cog, bot)."""
    cat = _category(500)
    chan = SimpleNamespace(id=111, name="tide", category=cat, mention="<#111>",
                           position=0, type=discord.ChannelType.text)
    stray = SimpleNamespace(id=222, name="stray", category=cat, position=1,
                            type=discord.ChannelType.text)
    cat.channels = [chan, stray]
    scene_guild = _guild_with(channels=[chan, stray], categories=[cat])
    _with_chat(cat, scene_guild)
    gcog = _gcog()
    gcog.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": 999, "title": "old-puzzle"}}]})
    gcog.write_header_links = AsyncMock(return_value=[])
    bot = MagicMock()
    bot.get_cog.return_value = gcog
    p = _puzzle(id=1, channel_id=111, channel_name="tide", google_page_id="42", tags=[10])
    groups = [_row(id=10, name="Round", category_id=500, target_puzzle_id=None,
                   chat_channel_id=333),
              _row(id=11, name="Gone", category_id=777, target_puzzle_id=None,
                   group_code="GONE")]
    svc = PuzzleService(bot, notifier=AsyncMock())
    kw = {} if part is None else {"part": part}
    g_patch, h_patch = _patch_category_daos()
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
         patch.object(ps.PuzzleJsonDb, "commit"), \
         patch.object(ps.SheetsJsonDb, "get_by_hunt", return_value=[]), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=groups), \
         patch.object(ps.TagGroupJsonDb, "get_by_attr", return_value=groups[0]), \
         g_patch, h_patch:
        report = asyncio.run(svc.reconcile(
            guild if guild is not None else scene_guild, _hunt(), apply=apply, **kw))
    return report, gcog, bot


def _kinds(report):
    return sorted(a.kind for a in report.actions)


@pytest.mark.parametrize("apply", [False, True])
def test_the_split_scene_has_findings_on_both_sides_in_a_full_run(apply):
    """The control for the two tests below: with both halves on, the same
    scene reports the Discord findings AND the Sheets ones, and reaches the
    sheets cog."""
    report, gcog, bot = _run_split(None, apply=apply)
    assert _kinds(report) == ["round_category_broken", "tab_create"]
    assert report.orphan_channels == [(222, "stray")]
    assert report.orphan_tabs == [(999, "old-puzzle")]
    assert report.failures == []
    bot.get_cog.assert_called()
    gcog.sheet_list.assert_awaited()
    if apply:
        gcog.add_new_puzzle_sheet.assert_awaited_once()
        gcog.write_header_links.assert_awaited_once()


@pytest.mark.parametrize("apply", [False, True])
def test_a_discord_only_run_never_reaches_the_sheets_cog(apply):
    report, gcog, bot = _run_split("discord", apply=apply)
    # Not even looked up, so no method of it can have been called.
    bot.get_cog.assert_not_called()
    assert gcog.mock_calls == []
    PuzzleService.refresh_matching_tab.assert_not_awaited()
    assert _kinds(report) == ["round_category_broken"]
    assert report.orphan_channels == [(222, "stray")]
    assert report.orphan_tabs == []
    assert report.failures == []


@pytest.mark.parametrize("apply", [False, True])
def test_a_sheets_only_run_never_reads_the_guild(apply):
    report, gcog, _bot = _run_split("sheets", apply=apply, guild=_UntouchableGuild())
    assert _kinds(report) == ["tab_create"]
    assert report.orphan_tabs == [(999, "old-puzzle")]
    assert report.orphan_channels == []
    # A touched guild inside the per-puzzle loop is caught and lands here.
    assert report.failures == []
    if apply:
        gcog.add_new_puzzle_sheet.assert_awaited_once()


def test_a_sheets_only_run_does_not_create_a_missing_channel():
    """A puzzle with no channel: the full run creates one (and posts its
    welcome); Sheets-only leaves Discord alone and reports no channel action."""
    def run(part):
        notifier = AsyncMock()
        svc = _service(notifier=notifier)
        p = _puzzle(id=1, channel_id=None, channel_name="tide", google_page_id="1", tags=[])
        made = SimpleNamespace(id=5, name="tide", mention="<#5>", edit=AsyncMock())
        get_or_create = AsyncMock(return_value=(made, True))
        g_patch, h_patch = _patch_category_daos()
        with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
             patch.object(ps.PuzzleJsonDb, "commit") as commit, \
             patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
             patch.object(ps, "get_or_create_channel", new=get_or_create), \
             g_patch, h_patch:
            report = asyncio.run(svc.reconcile(_guild_with(), _hunt(), apply=True, part=part))
        return report, get_or_create, notifier, commit, p

    report, get_or_create, notifier, _commit, p = run("all")
    assert _kinds(report) == ["channel_create"]
    get_or_create.assert_awaited_once()
    notifier.welcome.assert_awaited_once()
    assert p.channel_id == 5

    report, get_or_create, notifier, commit, p = run("sheets")
    assert report.actions == []
    get_or_create.assert_not_awaited()
    notifier.welcome.assert_not_awaited()
    commit.assert_not_called()
    assert p.channel_id is None


def test_a_discord_only_run_on_a_files_hunt_lists_no_folder_and_reads_no_file():
    puzzles, folders, tabs = _healthy_files_hunt()
    gcog = _files_gcog(folders, tabs)
    report, _commit = _run_files(gcog, puzzles, apply=True, part="discord",
                                 loose=[SimpleNamespace(google_page_id="500")])
    gcog.list_folder.assert_not_awaited()
    gcog.sheet_list.assert_not_awaited()
    gcog.get_file.assert_not_awaited()
    assert report.actions == [] and report.failures == []


def test_a_sheets_only_run_on_a_files_hunt_makes_the_same_reads_as_a_full_run():
    puzzles, folders, tabs = _healthy_files_hunt()
    gcog = _files_gcog(folders, tabs)
    _run_files(gcog, puzzles, apply=False, part="sheets",
               loose=[SimpleNamespace(google_page_id="500")])
    assert sorted(c.args[0] for c in gcog.list_folder.await_args_list) == ["FOLDER", "SOLVED"]
    assert sorted(c.args[0] for c in gcog.sheet_list.await_args_list) == ["FMM", "REF", "REF"]


def _run_engine(part, *, apply):
    """A files hunt with a finding in every Sheets/Drive step the sheet engine
    added, so a Discord-only run has something to (wrongly) do in each: a
    stray file in the folder (_folder_snapshot), a puzzle with no file
    (_reconcile_own_file), a puzzle in a group's file whose tab is missing
    (_reconcile_group_file), that group's file in the wrong folder
    (_reconcile_group_file_folders), and an overdue sheet move
    (_report_overdue_sheet_moves). Returns (report, sheets cog, bot, channel
    step, placements step, SheetMovesDb, SheetFilesDb)."""
    nofile = _puzzle(name="NoFile", id=1, google_sheet_id="", google_page_id="", tags=[])
    hall = _puzzle(name="Hall", id=2, google_sheet_id="GRP", google_page_id="7",
                   shared_file=True, tags=[])
    folders = {"FOLDER": [("GRP", "Plum"), ("REF", "Hunt Reference"),
                          ("SOLVED", "Solved", _FOLDER_MIME), ("XTRA", "old copy")],
               "SOLVED": []}
    tabs = {"GRP": [(1, "Plum Meta")], "REF": [(1, "REFERENCE")]}
    gcog = _files_gcog(folders, tabs)
    gcog.create_puzzle_file = AsyncMock()
    bot = MagicMock()
    bot.get_cog.return_value = gcog
    svc = PuzzleService(bot, notifier=AsyncMock())
    channel_m = AsyncMock(return_value=[])
    place_m = AsyncMock()
    kw = {} if part is None else {"part": part}
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[nofile, hall]), \
         patch.object(ps.PuzzleJsonDb, "commit"), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[]), \
         patch.object(ps.TagGroupJsonDb, "groups_of_file", return_value=[]), \
         patch.object(ps.SheetsJsonDb, "get_by_hunt", return_value=[]), \
         patch.object(ps, "SheetMovesDb") as moves, \
         patch.object(ps, "SheetFilesDb") as files, \
         patch.object(svc, "_reconcile_channel", new=channel_m), \
         patch.object(svc, "_apply_channel_placements", new=place_m), \
         patch.object(svc, "refresh_targets", new=AsyncMock(return_value=[])), \
         patch.object(svc, "refresh_parent_rollup", new=AsyncMock()), \
         patch.object(svc, "refresh_header_links", new=AsyncMock(return_value=[])):
        moves.pending_stubs_in_hunt.return_value = []
        moves.overdue_in_hunt.return_value = [
            {"puzzle_id": 2, "kind": ps.sheet_moves.SOLVE, "attempts": 3}]
        files.group_files.return_value = [
            {"spreadsheet_id": "GRP", "in_solved_folder": True, "notes_page_id": None}]
        report = asyncio.run(svc.reconcile(_guild_with(), _files_hunt(), apply=apply, **kw))
    return report, gcog, bot, channel_m, place_m, moves, files


@pytest.mark.parametrize("part", [None, "sheets"])
@pytest.mark.parametrize("apply", [False, True])
def test_the_engine_scene_has_a_finding_in_every_sheet_step(part, apply):
    """The control for the test below, and the Sheets-only run does the same."""
    report, gcog, _bot, _channel, _place, moves, files = _run_engine(part, apply=apply)
    assert sorted((a.kind, a.target) for a in report.actions) == [
        ("file_create", "NoFile"), ("file_move", "Plum"), ("tab_create", "Hall")]
    assert report.stray_files == [("XTRA", "old copy")]
    assert [t for t, _ in report.failures] == ["sheet move (Hall)"]
    assert sorted(c.args[0] for c in gcog.list_folder.await_args_list) == ["FOLDER", "SOLVED"]
    assert "GRP" in [c.args[0] for c in gcog.sheet_list.await_args_list]
    moves.overdue_in_hunt.assert_called_once()
    if apply:
        gcog.create_puzzle_file.assert_awaited_once()
        gcog.move_file.assert_awaited_once_with("GRP", "SOLVED", "FOLDER")
        gcog.add_new_puzzle_sheet.assert_awaited_once()


@pytest.mark.parametrize("apply", [False, True])
def test_a_discord_only_run_does_none_of_the_sheet_engine_steps(apply):
    report, gcog, bot, channel_m, place_m, moves, files = _run_engine("discord", apply=apply)
    bot.get_cog.assert_not_called()          # the sheets cog is never looked up
    for call in (gcog.list_folder, gcog.sheet_list, gcog.get_file, gcog.move_file,
                 gcog.rename_file, gcog.create_puzzle_file, gcog.add_new_puzzle_sheet,
                 gcog.update_puzzle_info):
        call.assert_not_awaited()
    moves.overdue_in_hunt.assert_not_called()
    moves.pending_stubs_in_hunt.assert_not_called()
    files.group_files.assert_not_called()
    assert report.actions == []
    assert report.stray_files == []
    assert report.failures == []
    assert channel_m.await_count == 2
    place_m.assert_awaited_once()


@pytest.mark.parametrize("part,runs", [(None, True), ("discord", True), ("sheets", False)])
def test_channels_are_placed_only_by_a_run_that_does_the_discord_half(part, runs):
    _report, _gcog_, _bot, channel_m, place_m, _moves, _files = _run_engine(part, apply=True)
    assert channel_m.await_count == (2 if runs else 0)
    assert place_m.await_count == (1 if runs else 0)


@pytest.mark.parametrize("part", [None, "discord", "sheets"])
def test_sheet_files_is_brought_back_in_step_after_any_part(part):
    """@syncs_sheet_files reads and writes the database only, so it is left
    on for a Discord-only run too."""
    *_, files = _run_engine(part, apply=True)
    files.sync_hunt.assert_called_once_with(1)


def _run_misplaced(part):
    """A solved puzzle whose channel is in another category: the Discord half
    puts it in place with one bulk request (category_layout.apply_category_order)."""
    cat = _text_category(("open", 10), (ps.SOLVE_DIVIDER, 11), ("done", 12))
    elsewhere = _category(600)
    tide = _chan(999, "tide", 40, elsewhere)
    tide.type = discord.ChannelType.text
    elsewhere.channels = [tide]
    guild = _guild_with(channels=list(cat.channels) + [tide], categories=[cat, elsewhere])
    _with_chat(cat, guild)
    p = _puzzle(id=1, channel_id=999, channel_name="tide", google_page_id="1", tags=[10],
                solved=True)
    group = _row(id=10, name="Round", category_id=500, target_puzzle_id=None,
                 chat_channel_id=333)
    g_patch, h_patch = _patch_category_daos()
    with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
         patch.object(ps.PuzzleJsonDb, "commit"), \
         patch.object(ps.TagGroupJsonDb, "get_all", return_value=[group]), \
         patch.object(ps.TagGroupJsonDb, "get_by_attr", return_value=group), \
         patch.object(ps.category_layout, "apply_category_order", AsyncMock()) as order, \
         g_patch, h_patch:
        report = asyncio.run(_service().reconcile(
            guild, _hunt(), apply=True, **({} if part is None else {"part": part})))
    return report, order, tide


def test_a_sheets_only_apply_moves_no_misplaced_channel():
    report, order, tide = _run_misplaced(None)
    assert _kinds(report) == ["channel_move"]
    order.assert_awaited_once()

    report, order, tide = _run_misplaced("sheets")
    assert report.actions == []
    order.assert_not_awaited()
    tide.edit.assert_not_awaited()


def test_a_group_whose_category_id_is_a_puzzles_channel_is_still_not_broken_discord_only():
    """Promoted in place: the group holds its target's channel id. That
    exemption is part of the Discord half and survives the split."""
    def run(part, category_id):
        p = _puzzle(id=1, channel_id=111, channel_name="tide", google_page_id="1", tags=[])
        chan = SimpleNamespace(id=111, name="tide", category=None, mention="<#111>",
                               position=0, type=discord.ChannelType.text)
        group = _row(id=10, name="G", category_id=category_id,
                     target_puzzle_id=None, group_code="G")
        g_patch, h_patch = _patch_category_daos()
        with patch.object(ps.PuzzleJsonDb, "get_all_from_hunt", return_value=[p]), \
             patch.object(ps.TagGroupJsonDb, "get_all", return_value=[group]), \
             patch.object(ps.PuzzleJsonDb, "get_solved_by_channel_ids",
                          return_value={111: False}), \
             g_patch, h_patch:
            return asyncio.run(_service().reconcile(
                _guild_with(channels=[chan]), _hunt(), apply=False, part=part))

    assert _kinds(run("discord", 111)) == []
    assert _kinds(run("discord", 777)) == ["round_category_broken"]
    assert _kinds(run("sheets", 777)) == []


def _orphans_of_both_kinds():
    chan = MagicMock()
    chan.delete = AsyncMock()
    guild = MagicMock()
    guild.get_channel.return_value = chan
    gcog = _gcog()
    gcog.delete_sheet_tab = AsyncMock()
    report = ReconcileReport()
    report.add_orphan_channel(222, "stray")
    report.add_orphan_tab(333, "Stray Tab")
    return chan, guild, gcog, report


@patch("bot.core.category_layout.channels_in_use", MagicMock(return_value=set()))
def test_delete_orphans_discord_only_deletes_channels_and_no_tab():
    chan, guild, gcog, report = _orphans_of_both_kinds()
    svc = _service_with_gsheet(gcog)
    deleted, failures = asyncio.run(
        svc.delete_orphans(guild, _hunt(), report, part="discord"))
    assert (deleted, failures) == (1, 0)
    chan.delete.assert_awaited_once()
    gcog.delete_sheet_tab.assert_not_awaited()
    gcog.get_spreadsheet_id.assert_not_called()


def test_delete_orphans_sheets_only_deletes_tabs_and_no_channel(nothing_owns_a_tab):
    chan, _guild, gcog, report = _orphans_of_both_kinds()
    svc = _service_with_gsheet(gcog)
    deleted, failures = asyncio.run(
        svc.delete_orphans(_UntouchableGuild(), _hunt(), report, part="sheets"))
    assert (deleted, failures) == (1, 0)
    chan.delete.assert_not_awaited()
    gcog.delete_sheet_tab.assert_awaited_once_with(333, "SS")


def test_delete_orphans_refuses_an_unknown_part():
    chan, guild, gcog, report = _orphans_of_both_kinds()
    svc = _service_with_gsheet(gcog)
    with pytest.raises(ValueError):
        asyncio.run(svc.delete_orphans(guild, _hunt(), report, part="both"))
    chan.delete.assert_not_awaited()
    gcog.delete_sheet_tab.assert_not_awaited()


# -- the report says which half ran ----------------------------------------

def test_format_report_of_a_full_run_is_headed_as_before():
    text = Puzzles._format_reconcile_report(ReconcileReport(), applied=False)
    assert text.splitlines()[0] == "**Reconcile — would apply:**"
    assert "- no channel/tab changes needed" in text


def test_format_report_names_the_half_that_was_run():
    text = Puzzles._format_reconcile_report(ReconcileReport(part="discord"), applied=True)
    assert text.splitlines()[0] == "**Reconcile (Discord only) — applied:**"
    assert "- no channel changes needed" in text
    text = Puzzles._format_reconcile_report(ReconcileReport(part="sheets"), applied=False)
    assert text.splitlines()[0] == "**Reconcile (Sheets only) — would apply:**"
    assert "- no tab changes needed" in text


@pytest.mark.parametrize("part,command", [
    ("all", "`!reconcile apply orphans`"),
    ("discord", "`!reconcile apply orphans discord`"),
    ("sheets", "`!reconcile apply orphans sheets`"),
])
def test_format_report_orphan_hint_names_the_command_for_the_same_half(part, command):
    r = ReconcileReport(part=part)
    r.add_orphan_channel(1, "stray")
    r.add_orphan_tab(2, "Stale Tab")
    text = Puzzles._format_reconcile_report(r, applied=False)
    hints = [line for line in text.splitlines() if "not deleted unless" in line]
    assert len(hints) == 2
    assert all(line.endswith(f"(not deleted unless you run {command})") for line in hints)


# -- !reconcile: one more optional word, in any position -------------------

def _reconcile_cog(report=None, confirm=True):
    hunt = _hunt()
    cog = make_cog(hunt=hunt)
    cog.service.reconcile = AsyncMock(return_value=report or ReconcileReport())
    cog.service.delete_orphans = AsyncMock(return_value=(1, 0))
    cog._confirm_destructive = AsyncMock(return_value=confirm)
    return cog, make_ctx(), hunt


@pytest.mark.parametrize("words,apply,part", [
    ((), False, "all"),
    (("report",), False, "all"),
    (("apply",), True, "all"),
    (("apply", "orphans"), True, "all"),
    (("orphans",), False, "all"),          # as before: `apply` has to come first
    (("discord",), False, "discord"),
    (("sheets",), False, "sheets"),
    (("report", "sheets"), False, "sheets"),
    (("apply", "sheets"), True, "sheets"),
    (("sheets", "apply"), True, "sheets"),
    (("apply", "orphans", "discord"), True, "discord"),
    (("apply", "discord", "orphans"), True, "discord"),
    (("DISCORD", "Apply"), True, "discord"),
])
async def test_reconcile_command_reads_the_part_word_in_any_position(words, apply, part):
    cog, ctx, hunt = _reconcile_cog()
    await cog.reconcile.callback(cog, ctx, *words)
    cog.service.reconcile.assert_awaited_once_with(ctx.guild, hunt, apply=apply, part=part)
    cog.service.delete_orphans.assert_not_awaited()   # the report has no orphans


@pytest.mark.parametrize("words,part,deletes", [
    (("apply", "orphans"), "all", True),
    (("apply", "orphans", "discord"), "discord", True),
    (("apply", "discord", "orphans"), "discord", True),
    (("sheets", "apply", "orphans"), "sheets", True),
    (("apply", "sheets"), "sheets", False),
    (("orphans", "discord"), "discord", False),
])
async def test_reconcile_command_deletes_orphans_within_the_same_part(words, part, deletes):
    report = ReconcileReport(part=part)
    report.add_orphan_channel(1, "stray")
    cog, ctx, hunt = _reconcile_cog(report)
    await cog.reconcile.callback(cog, ctx, *words)
    if deletes:
        cog.service.delete_orphans.assert_awaited_once_with(
            ctx.guild, hunt, report, part=part)
    else:
        cog.service.delete_orphans.assert_not_awaited()


async def test_reconcile_command_heads_its_reply_with_the_half_that_ran():
    cog, ctx, _hunt_obj = _reconcile_cog(ReconcileReport(part="sheets"))
    await cog.reconcile.callback(cog, ctx, "sheets")
    assert ctx.send.await_args.args[0].startswith("**Reconcile (Sheets only) — would apply:**")


async def test_reconcile_command_refuses_both_part_words_together():
    cog, ctx, _hunt_obj = _reconcile_cog()
    await cog.reconcile.callback(cog, ctx, "discord", "sheets")
    cog.service.reconcile.assert_not_awaited()
    assert ctx.send.await_args.args[0].startswith(":x:")


def test_the_slash_reconcile_offers_the_part_as_an_optional_choice():
    params = {p.name: p for p in Puzzles.reconcile.app_command.parameters}
    assert [c.value for c in params["part"].choices] == ["discord", "sheets"]
    assert params["part"].required is False


@pytest.mark.parametrize("apply", [False, True])
def test_the_discord_half_reports_and_orders_finished_categories(apply, category_settle):
    category_settle.return_value = True
    report, _, _ = _run_split("discord", apply=apply)
    assert "category_order" in _kinds(report)
    assert category_settle.await_args.kwargs == {"apply": apply}


def test_the_sheets_half_leaves_the_category_order_alone(category_settle):
    category_settle.return_value = True
    report, _, _ = _run_split("sheets", apply=True)
    assert "category_order" not in _kinds(report)
    category_settle.assert_not_awaited()


@pytest.mark.parametrize("part,apply,looks", [("discord", False, 1), ("discord", True, 1), ("sheets", True, 0)])
def test_the_discord_half_reports_and_brings_back_a_strayed_voice_category(monkeypatch, part, apply, looks):
    voice = AsyncMock(return_value=True)
    monkeypatch.setattr("bot.core.category_order.settle_voice", voice)
    report = _run_engine(part, apply=apply)[0]
    assert [a.kind for a in report.actions].count("voice_category_order") == looks
    assert voice.await_count == looks
    if looks:
        assert voice.await_args.kwargs == {"apply": apply}


def test_a_refused_category_order_is_reported_and_the_run_goes_on(category_settle):
    category_settle.side_effect = RuntimeError("Missing Permissions")
    report, _, _ = _run_split("discord", apply=True)
    assert ("category order", "Missing Permissions") in report.failures
    assert report.orphan_channels == [(222, "stray")]


# --- group chats (every group with its own category has one) -------------------

def _world():
    """Imported late: fake_guild pulls in the whole service."""
    from tests.fake_guild import World
    w = World()
    w.svc.notifier = w.notifier
    return w


def _copies(w):
    """get_all as the database answers it: fresh rows, which a later write to
    the stored group does not change."""
    w.group_db.get_all.side_effect = lambda hunt_id: [copy.copy(g) for g in w.groups]


def _run_world(w, *, apply, part="discord"):
    async def run():
        report = await w.svc.reconcile(w.guild, w.hunt, apply=apply, part=part)
        await w.settle()
        return report
    return asyncio.run(run())


def _chat_actions(report):
    return [(a.kind, a.target, a.detail) for a in report.actions
            if a.kind.startswith("group_chat_")]


def _channels(w):
    return sorted((c.id, c.name, c.really_in, c.position) for c in w.guild.channels)


def _welcomed(w):
    """(group name, channel name) of each group welcome."""
    return [(c.kwargs["tag_group"].name, c.kwargs["channel"].name)
            for c in w.notifier.welcome.await_args_list if c.kwargs.get("puzzle") is None]


def _old_style(w, id=1, name="Plum"):
    """A group made before chats were stored: its chat is ``#<name>``."""
    group = w.group(id, name, chat=False)
    category = next(c for c in w.guild.categories if c.name == name)
    old = w.guild.channel(name.lower(), category, id=id * 100)
    old.position = -1
    return group, old


def _plain(w, id=3, name="Fern", spares=("banter", "notes")):
    """A plain group with a category of its own and no chat stored."""
    category = w.guild.category(name)
    channels = [w.guild.channel(s, category) for s in spares]
    w.guild.channel(ps.SOLVE_DIVIDER, category)
    return w.group_row(id, name, category=category, chat=None), category, channels


def test_group_chat_preview_lists_and_changes_nothing():
    w = _world()
    plum, old = _old_style(w)
    w.group(2, "Olive", chat=False)
    w.group(4, "Lime")
    away = w.guild.get_channel(400)
    away.category_id = away.really_in = w.general.id
    with w.patched():
        before = _channels(w)
        report = _run_world(w, apply=False)
    assert _chat_actions(report) == [
        ("group_chat_rename", "Plum", "plum -> plum-general"),
        ("group_chat_create", "Olive", "#olive-general"),
        ("group_chat_move", "Lime", "#lime-general -> Lime"),
    ]
    assert _channels(w) == before
    w.group_db.set_chat_channel.assert_not_called()
    w.group_db.commit.assert_not_called()
    w.puzzle_db.commit.assert_not_called()
    w.notifier.welcome.assert_not_awaited()
    assert plum.chat_channel_id == 0 and w.guild.moves == []
    assert report.orphan_channels == []


def test_group_chat_apply_makes_renames_and_then_finds_nothing():
    w = _world()
    plum, old = _old_style(w)
    olive = w.group(2, "Olive", chat=False)
    with w.patched():
        _copies(w)
        report = _run_world(w, apply=True)
        again = _run_world(w, apply=True)
    assert [k for k, _, _ in _chat_actions(report)] == ["group_chat_rename", "group_chat_create"]
    assert report.failures == [] and report.orphan_channels == []
    assert (old.name, plum.chat_channel_id) == ("plum-general", old.id)
    made = w.guild.get_channel(olive.chat_channel_id)
    assert made.name == "olive-general"
    assert w.names_in("Olive")[0] == "olive-general"
    assert len(w.names_in("Olive")) == 3
    assert _welcomed(w) == [("Olive", "olive-general")]
    assert again.actions == [] and again.failures == [] and again.orphan_channels == []


def test_group_chat_deleted_by_hand_is_made_again():
    w = _world()
    plum = w.group(1, "Plum")
    w.guild.channels.remove(w.guild.get_channel(100))
    with w.patched():
        report = _run_world(w, apply=True)
    assert _chat_actions(report) == [("group_chat_create", "Plum", "#plum-general")]
    assert plum.chat_channel_id != 100
    assert w.guild.get_channel(plum.chat_channel_id).name == "plum-general"
    assert w.names_in("Plum")[0] == "plum-general"


@pytest.mark.parametrize("apply", [False, True])
def test_group_chat_with_nothing_stored_is_adopted_not_duplicated_or_orphaned(apply):
    w = _world()
    plum, old = _old_style(w)
    with w.patched():
        _copies(w)
        report = _run_world(w, apply=apply)
    assert [k for k, _, _ in _chat_actions(report)] == ["group_chat_rename"]
    assert report.orphan_channels == []
    assert len(w.names_in("Plum")) == 3
    assert plum.chat_channel_id == (old.id if apply else 0)


def test_group_chat_is_not_made_for_a_meta_made_in_place():
    w = _world()
    plum = w.group(1, "Plum")
    category = next(c for c in w.guild.categories if c.name == "Plum")
    w.group(5, "Fern", home=category, chat=False)
    with w.patched():
        report = _run_world(w, apply=True)
    assert _chat_actions(report) == []
    assert [c for c in w.guild.channels if c.name == "fern-general"] == []
    assert plum.chat_channel_id == 100


@pytest.mark.parametrize("apply", [False, True])
def test_group_chat_unclear_for_a_plain_group_names_the_channels(apply):
    w = _world()
    fern, _, spares = _plain(w)
    with w.patched():
        report = _run_world(w, apply=apply)
    (kind, target, detail), = _chat_actions(report)
    assert (kind, target) == ("group_chat_unclear", "Fern")
    assert "#banter" in detail and "#notes" in detail
    assert report.orphan_channels == []
    assert fern.chat_channel_id == 0
    assert w.names_in("Fern") == ["banter", "notes", ps.SOLVE_DIVIDER]
    text = Puzzles._format_reconcile_report(report, applied=apply)
    assert "Fern" in text and "#banter" in text and "#notes" in text


def test_group_chat_unclear_is_for_plain_groups_only():
    """A targeted group with nothing to adopt gets a new chat; the channels that
    belong to nothing in its category are orphans, as they were."""
    w = _world()
    plum = w.group(1, "Plum", chat=False)
    category = next(c for c in w.guild.categories if c.name == "Plum")
    stray = w.guild.channel("banter", category)
    with w.patched():
        report = _run_world(w, apply=True)
    assert _chat_actions(report) == [("group_chat_create", "Plum", "#plum-general")]
    assert report.orphan_channels == [(stray.id, "banter")]
    assert w.guild.get_channel(plum.chat_channel_id).name == "plum-general"


@pytest.mark.parametrize("apply", [False, True])
def test_group_chat_is_made_when_the_spares_are_puzzles_reconcile_relinks(apply):
    w = _world()
    fern, category, _ = _plain(w, spares=())
    nut = w.puzzle(31, "Nut", category, {3: "none"})
    fig = w.puzzle(32, "Fig", category, {3: "none"})
    channels = [w.guild.get_channel(p.channel_id) for p in (nut, fig)]
    nut.channel_id = fig.channel_id = 0
    with w.patched():
        report = _run_world(w, apply=apply)
    assert [k for k, _, _ in _chat_actions(report)] == ["group_chat_create"]
    assert sorted(c.name for c in channels) == ["fig", "nut"]


def test_group_chat_keeps_its_number_while_the_plain_name_is_taken():
    w = _world()
    plum = w.group(1, "Plum")
    chat = w.guild.get_channel(100)
    chat.name = "plum-general-1"
    category = next(c for c in w.guild.categories if c.name == "Plum")
    other = w.puzzle(11, "Plum General", category, {1: "feeds"})
    w.guild.get_channel(other.channel_id).name = "plum-general"
    with w.patched():
        report = _run_world(w, apply=True)
        assert _chat_actions(report) == []
        assert chat.name == "plum-general-1"
        w.guild.get_channel(other.channel_id).name = "elsewhere"
        other.name, other.channel_name = "Elsewhere", "elsewhere"
        report = _run_world(w, apply=True)
    assert _chat_actions(report) == [
        ("group_chat_rename", "Plum", "plum-general-1 -> plum-general")]
    assert (chat.name, plum.chat_channel_id) == ("plum-general", 100)


@pytest.mark.parametrize("from_root", [False, True], ids=["another category", "no category"])
def test_group_chat_outside_its_groups_categories_is_moved_home(from_root):
    w = _world()
    w.group(1, "Plum")
    chat = w.guild.get_channel(100)
    chat.category_id = chat.really_in = None if from_root else w.general.id
    with w.patched():
        report = _run_world(w, apply=True)
        again = _run_world(w, apply=True)
    assert _chat_actions(report) == [("group_chat_move", "Plum", "#plum-general -> Plum")]
    assert report.failures == []
    assert w.names_in("Plum")[0] == "plum-general"
    assert again.actions == []


def test_group_chat_in_a_split_groups_solved_category_stays():
    w = _world()
    plum = w.group(1, "Plum")
    with w.patched():
        solved = w.split(plum)
        chat = w.guild.get_channel(100)
        chat.category_id = chat.really_in = solved.id
        report = _run_world(w, apply=True)
    assert _chat_actions(report) == []
    assert chat.really_in == solved.id


def test_group_chat_of_a_folded_group_is_renamed_but_not_moved_or_made():
    w = _world()
    w.group(1, "Plum")
    category = next(c for c in w.guild.categories if c.name == "Plum")
    fern = w.group(5, "Fern", home=category)
    w.guild.get_channel(500).name = "old-fern"
    kiwi = w.group(6, "Kiwi", home=category, chat=False)
    with w.patched():
        report = _run_world(w, apply=True)
    assert _chat_actions(report) == [
        ("group_chat_rename", "Fern", "old-fern -> fern-general")]
    assert w.category_of(fern.chat_channel_id) == "Plum"
    assert w.guild.moves == []
    assert kiwi.chat_channel_id == 0


def test_group_chat_move_refused_leaves_the_chat_and_the_run_goes_on():
    w = _world()
    plum = w.group(1, "Plum")
    olive = w.group(2, "Olive", chat=False)
    chat = w.guild.get_channel(100)
    chat.category_id = chat.really_in = w.general.id
    chat.name = "old-plum"
    w.guild.stuck.add(100)
    with w.patched():
        report = _run_world(w, apply=True)
    assert [t for t, _ in report.failures] == ["group chat (Plum)"]
    assert chat.really_in == w.general.id and plum.chat_channel_id == 100
    assert chat.name == "plum-general"
    assert w.guild.get_channel(olive.chat_channel_id).name == "olive-general"


def test_group_chat_create_refused_is_reported_and_the_run_goes_on():
    w = _world()
    plum = w.group(1, "Plum", chat=False)
    olive = w.group(2, "Olive", chat=False)
    create = w.guild.create_text_channel

    async def refuse_plum(name, **kw):
        if name == "plum-general":
            raise RuntimeError("Discord said no")
        return await create(name, **kw)
    w.guild.create_text_channel = refuse_plum
    with w.patched():
        report = _run_world(w, apply=True)
    assert [t for t, _ in report.failures] == ["group chat (Plum)"]
    assert plum.chat_channel_id == 0
    assert w.guild.get_channel(olive.chat_channel_id).name == "olive-general"
    assert _welcomed(w) == [("Olive", "olive-general")]


def test_group_chat_rename_refused_is_reported_and_the_run_goes_on():
    w = _world()
    w.group(1, "Plum")
    olive = w.group(2, "Olive", chat=False)
    chat = w.guild.get_channel(100)
    chat.name = "old-plum"
    chat.edit = AsyncMock(side_effect=RuntimeError("Discord said no"))
    with w.patched():
        report = _run_world(w, apply=True)
    assert [t for t, _ in report.failures] == ["group chat (Plum)"]
    assert chat.name == "old-plum"
    assert w.guild.get_channel(olive.chat_channel_id).name == "olive-general"


def _meanwhile(w, change):
    """Run *change* after the run has read the groups, before it gets to their
    chats."""
    chats = w.svc._reconcile_group_chats

    async def changed_first(*args, **kwargs):
        change()
        return await chats(*args, **kwargs)
    return patch.object(w.svc, "_reconcile_group_chats", new=changed_first)


@pytest.mark.parametrize("what", ["deleted", "folded", "renamed"])
def test_group_chat_step_acts_on_the_group_as_it_is_then(what):
    w = _world()
    olive = w.group(2, "Olive")
    plum = w.group(1, "Plum", chat=False)
    target = w.puzzle_db.get_by_attr(id=10)

    def change():
        if what == "deleted":
            w.group_db.delete(plum.id)
        elif what == "folded":
            plum.category_id = target.channel_id
        else:
            plum.name = "Damson"
    with w.patched():
        _copies(w)
        with _meanwhile(w, change):
            report = _run_world(w, apply=True)
    made = [c.name for c in w.guild.channels if c.name.endswith("-general")
            and c.id != olive.chat_channel_id]
    if what == "renamed":
        assert made == ["damson-general"]
        assert _chat_actions(report) == [("group_chat_create", "Damson", "#damson-general")]
    else:
        assert made == []
        assert _chat_actions(report) == []
    assert report.failures == []


def test_group_chat_step_waits_for_the_groups_locks():
    w = _world()
    plum = w.group(1, "Plum", chat=False)

    async def run():
        async with puzzles_lock([plum.target_puzzle_id]):
            task = asyncio.create_task(
                w.svc.reconcile(w.guild, w.hunt, apply=True, part="discord"))
            await asyncio.sleep(0.05)
            waiting = not task.done() and plum.chat_channel_id == 0
        await task
        return waiting
    with w.patched():
        assert asyncio.run(run())
    assert plum.chat_channel_id != 0


def test_group_chats_of_an_archived_hunt_are_left_alone():
    w = _world()
    plum, old = _old_style(w)
    w.group(2, "Olive", chat=False)
    w.hunt.archived = 1
    with w.patched():
        before = _channels(w)
        report = _run_world(w, apply=True)
    assert _chat_actions(report) == []
    assert [c for c in _channels(w) if c[1].endswith("-general")] == []
    assert old.name == "plum"
    assert old.id not in [cid for cid, _ in report.orphan_channels]
    assert len(_channels(w)) == len(before)


@pytest.mark.parametrize("apply", [False, True])
def test_group_chat_still_to_be_adopted_is_not_relinked_to_a_puzzle(apply):
    """The old chat ``#plum`` has the name a member puzzle Plum is looking for."""
    w = _world()
    category = w.guild.category("Plum")
    old = w.guild.channel("plum", category)
    w.guild.channel(ps.SOLVE_DIVIDER, category)
    plum = w.group_row(3, "Plum", category=category, chat=None)
    puzzle = w.puzzle(31, "Plum", category, {3: "none"})
    w.guild.channels.remove(w.guild.get_channel(puzzle.channel_id))
    puzzle.channel_id = 0
    with w.patched():
        report = _run_world(w, apply=apply)
    assert "channel_relink" not in [a.kind for a in report.actions]
    assert _chat_actions(report) == [("group_chat_rename", "Plum", "plum -> plum-general")]
    assert puzzle.channel_id != old.id
    assert plum.chat_channel_id == (old.id if apply else 0)


@pytest.mark.parametrize("apply", [False, True])
def test_group_chat_recorded_and_gone_is_made_again_for_a_plain_group_too(apply):
    """Unclear is only for a group that never had a chat recorded."""
    w = _world()
    fern, _, spares = _plain(w)
    fern.chat_channel_id = 4242
    with w.patched():
        report = _run_world(w, apply=apply)
    assert _chat_actions(report) == [("group_chat_create", "Fern", "#fern-general")]
    assert sorted(report.orphan_channels) == sorted((c.id, c.name) for c in spares)
    if apply:
        assert w.guild.get_channel(fern.chat_channel_id).name == "fern-general"
        assert w.names_in("Fern")[0] == "fern-general"
    else:
        assert fern.chat_channel_id == 4242
        assert w.names_in("Fern") == ["banter", "notes", ps.SOLVE_DIVIDER]


@pytest.mark.parametrize("answer", ["there", "cannot say"])
@pytest.mark.parametrize("apply", [False, True])
def test_group_chat_missing_from_the_cache_is_not_made_again(apply, answer):
    w = _world()
    plum = w.group(1, "Plum")
    w.guild.channels.remove(w.guild.get_channel(100))   # the cache only
    w.guild.fetch_channel = AsyncMock(
        side_effect=RuntimeError("Discord is down") if answer == "cannot say" else None)
    with w.patched():
        report = _run_world(w, apply=apply)
    w.guild.fetch_channel.assert_awaited_once_with(100)
    assert _chat_actions(report) == []
    assert plum.chat_channel_id == 100
    assert [c.name for c in w.guild.channels if c.name == "plum-general"] == []
    assert [t for t, _ in report.failures] == (
        ["group chat (Plum)"] if answer == "cannot say" else [])


def _strayed_puzzles(w, group, *names):
    """Member puzzles of *group* whose channels sit in General."""
    category = next(c for c in w.guild.categories if c.name == group.name)
    for i, name in enumerate(names):
        puzzle = w.puzzle(group.id * 10 + 1 + i, name, category, {group.id: "feeds"})
        channel = w.guild.get_channel(puzzle.channel_id)
        channel.category_id = channel.really_in = w.general.id


def _on_the_server(w, name):
    """The channel names of *name*, in the order Discord has them."""
    category = next(c for c in w.guild.categories if c.name == name)
    return [c.name for c in sorted((c for c in w.guild.channels if c.really_in == category.id),
                                   key=lambda c: (c.position, c.id))]


def _cache_late_on_create(w):
    """A channel just made is not in the cache until its event arrives."""
    create = w.guild.create_text_channel

    async def made_unseen(name, **kw):
        made = await create(name, **kw)
        made.category_id = None

        def show():
            made.category_id = made.really_in
        w.guild.event(show)
        return made
    w.guild.create_text_channel = made_unseen


def _assert_plum_in_order(w):
    names = _on_the_server(w, "Plum")
    assert names[0] == "plum-general"
    assert "plum" in names[1]                      # the meta, glyphs and all
    assert names[2:] == ["aa", "bb", "cc", ps.SOLVE_DIVIDER]


@pytest.mark.parametrize("lag", [0, 0.05])
@pytest.mark.parametrize("what", ["made", "moved"])
def test_group_chat_and_strayed_puzzles_land_in_order_on_a_slow_cache(what, lag):
    w = _world()
    plum = w.group(1, "Plum", chat=what == "moved")
    _strayed_puzzles(w, plum, "Aa", "Bb", "Cc")
    if what == "moved":
        chat = w.guild.get_channel(100)
        chat.category_id = chat.really_in = w.general.id
    w.guild.lag = lag
    if lag:
        _cache_late_on_create(w)
    with w.patched():
        report = _run_world(w, apply=True)
        again = _run_world(w, apply=True)
    assert report.failures == []
    _assert_plum_in_order(w)
    assert again.actions == [] and again.failures == []


def test_group_chat_leaving_a_category_being_placed_keeps_its_place_in_its_own():
    """The cache still shows the chat in Olive's category while Olive's strayed
    puzzle is placed there."""
    w = _world()
    plum = w.group(1, "Plum")
    olive = w.group(2, "Olive")
    _strayed_puzzles(w, plum, "Aa", "Bb", "Cc")
    _strayed_puzzles(w, olive, "Dd")
    chat = w.guild.get_channel(100)
    category = next(c for c in w.guild.categories if c.name == "Olive")
    chat.category_id = chat.really_in = category.id
    # Newer than Olive's own channels, so it sorts after them on a tie.
    chat.id = plum.chat_channel_id = 9999
    w.guild.lag = 0.05
    with w.patched():
        report = _run_world(w, apply=True)
        again = _run_world(w, apply=True)
    assert report.failures == []
    _assert_plum_in_order(w)
    assert again.actions == []


@pytest.mark.parametrize("apply", [False, True])
def test_group_chat_moved_home_is_named_for_the_category_it_goes_to(apply):
    w = _world()
    plum = w.group(1, "Plum")
    chat = w.guild.get_channel(100)
    chat.category_id = chat.really_in = w.general.id
    category = next(c for c in w.guild.categories if c.name == "Plum")
    other = w.puzzle(11, "Plum General", category, {plum.id: "feeds"})
    w.guild.get_channel(other.channel_id).name = "plum-general"
    with w.patched():
        report = _run_world(w, apply=apply)
    assert _chat_actions(report) == [
        ("group_chat_move", "Plum", "#plum-general -> Plum"),
        ("group_chat_rename", "Plum", "plum-general -> plum-general-1")]
    assert chat.name == ("plum-general-1" if apply else "plum-general")


@pytest.mark.parametrize("failure", ["busy", "error"])
def test_group_chat_step_that_fails_leaves_no_likely_chat_an_orphan(failure):
    w = _world()
    _, _, spares = _plain(w)
    stub = (AsyncMock(return_value=GROUP_BUSY) if failure == "busy"
            else AsyncMock(side_effect=RuntimeError("database gone")))
    with w.patched(), patch.object(ps, "run_group_locked", new=stub):
        report = _run_world(w, apply=True)
    assert [t for t, _ in report.failures] == ["group chat (Fern)"]
    assert report.orphan_channels == []


@pytest.mark.parametrize("apply", [False, True])
def test_group_chat_whose_channels_cannot_be_read_is_one_failure(apply):
    """The database fails for Fern's channels alone: Fern is a failure line, none
    of its channels is an orphan, and the groups after it are still mended."""
    w = _world()
    fern, _, spares = _plain(w)
    olive = w.group(4, "Olive", chat=False)
    stray = w.guild.channel("stray", next(c for c in w.guild.categories if c.name == "Olive"))
    real = group_chat.spare_channels

    def spare_channels(guild, group, taken=frozenset()):
        if group.id == fern.id:
            raise RuntimeError("database gone")
        return real(guild, group, taken)
    with w.patched():
        _copies(w)
        with patch.object(group_chat, "adoptable", return_value={}), \
                patch.object(group_chat, "spare_channels", spare_channels):
            report = _run_world(w, apply=apply)
    assert report.failures == [("group chat (Fern)", "database gone")]
    assert [c for c in report.orphan_channels if c[1] != "stray"] == []
    assert report.orphan_channels == [(stray.id, "stray")]
    assert ("group_chat_create", "Olive", "#olive-general") in _chat_actions(report)
    assert bool(olive.chat_channel_id) is apply
    assert all(w.guild.get_channel(c.id) for c in spares)


def test_group_chat_step_waits_for_a_group_still_being_made():
    """create_tag_group commits the row, then makes the chat, all under the
    hunt's create lock."""
    w = _world()
    plum = w.group(1, "Plum", chat=False)
    rows = w.group_db.get_by_attr.side_effect
    w.group_db.get_by_attr.side_effect = lambda **kw: copy.copy(rows(**kw))
    category = next(c for c in w.guild.categories if c.name == "Plum")

    async def run():
        async with hunt_create_lock(w.hunt.id):
            task = asyncio.create_task(
                w.svc.reconcile(w.guild, w.hunt, apply=True, part="discord"))
            await asyncio.sleep(0.05)
            made = w.guild.channel("plum-general", category, id=100)
            w.group_db.set_chat_channel(plum.id, made.id)
        return await task
    with w.patched():
        report = asyncio.run(run())
    assert [c.name for c in w.guild.channels if c.name.startswith("plum-general")] == [
        "plum-general"]
    assert "group_chat_create" not in [a.kind for a in report.actions]
    assert plum.chat_channel_id == 100


@pytest.mark.parametrize("apply", [False, True])
def test_group_chat_reply_says_what_needs_a_person_and_fits_discord(apply):
    w = _world()
    for i in range(12):
        _plain(w, id=20 + i, name=f"Group{i}",
               spares=[f"{i}-{n}-" + "x" * 80 for n in range(8)])
    with w.patched():
        report = _run_world(w, apply=apply)
    assert len(_chat_actions(report)) == 12
    assert all(d.endswith("and 3 more") for _, _, d in _chat_actions(report))
    text = Puzzles._format_reconcile_report(report, applied=apply)
    assert len(text) < 2000
    assert "group_chat_unclear: 12 (nothing done, needs a person)" in text
    assert "7 more groups" in text
