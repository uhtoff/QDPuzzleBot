"""`!reconcile apply orphans` never deletes a tab that is in use, nor offers one
made while it ran. The tabs' half of tests/test_reconcile_orphans_in_use.py."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import sheet_ops
from bot.core.locks import hunt_create_lock, register_lock
from bot.core.puzzle_service import PuzzleService
from bot.core.reconcile import ReconcileReport
from bot.core.sheet_location import spreadsheet_for
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_hunt_ctx, make_web_app
from tests.fake_guild import World, puzzles_cog, replies, typed_in

MAIN, SOLVED = "SHEET1", "ARCHIVE1"      # make_hunt's
PLUM = 1


class Books(MagicMock):
    """The GoogleSheets cog over spreadsheets in memory: {spreadsheet: {tab id: title}}."""

    def setup(self):
        self.books = {MAIN: {0: "REFERENCE", 10: "Plum", 90: "Old one", 91: "Old two"}, SOLVED: {}}
        self.unreadable = 0            # how many of the next listings fail
        self.get_spreadsheet_id.return_value = MAIN
        self.get_solved_sheet_id.return_value = SOLVED
        self.spreadsheet_of.side_effect = lambda tab: spreadsheet_for(tab, MAIN, SOLVED)
        self._extra_tab_title.side_effect = lambda name, puzzle: f"{name} ({puzzle})"
        self._unique_name.side_effect = lambda name, taken: name
        self.batch_update = AsyncMock()

        async def sheet_list(spreadsheet_id=None):
            await asyncio.sleep(0)
            if self.unreadable:
                self.unreadable -= 1
                raise RuntimeError("google gone")
            return {"sheets": [{"properties": {"sheetId": page, "title": title}}
                               for page, title in self.books[spreadsheet_id or MAIN].items()]}

        async def delete(page, spreadsheet_id=None):
            await asyncio.sleep(0)
            del self.books[spreadsheet_id or MAIN][int(page)]
        self.sheet_list = AsyncMock(side_effect=sheet_list)
        self.delete_sheet_tab = AsyncMock(side_effect=delete)
        return self

    @property
    def tabs(self):
        return set(self.books[MAIN].values())


@pytest.fixture
def w():
    """Plum has the tab 10; the tabs 90 and 91 are nobody's. ``w.during`` is
    called by an apply's last step before the orphans are listed."""
    w = World()
    w.plum = w.group(PLUM, "Plum")
    w.puzzles[0].google_page_id = "10"
    w.sheets = Books().setup()
    w.svc.bot.get_cog.return_value = w.sheets
    w.during = lambda: None

    async def last_step(*_a, **_kw):
        w.during()
        return []
    with patch.object(w.svc, "refresh_targets", AsyncMock(return_value=[])), \
            patch.object(w.svc, "refresh_parent_rollups", AsyncMock(return_value=(0, []))), \
            patch.object(w.svc, "refresh_matching_tab", last_step):
        yield w


def _made(w, id, name, page):
    """A puzzle made with the tab *page*."""
    w.sheets.books[MAIN][page] = name
    puzzle = w.puzzle(id, name, w.general, {PLUM: "feeds"})
    puzzle.google_page_id = str(page)
    return puzzle


async def _apply_orphans(w, while_asked=lambda: None, part="sheets"):
    async def confirm(ctx, text):
        done = while_asked()
        if done is not None:
            await done
        return True

    with puzzles_cog(w) as cog:
        cog._confirm_destructive = confirm
        ctx = await typed_in(w, cog, w.guild.get_channel(w.hunt.channel_id))
        await cog.reconcile.callback(cog, ctx, "apply", "orphans", part)
        return replies(ctx)


async def _delete(w, *tabs):
    """delete_orphans over a report that lists *tabs*."""
    report = ReconcileReport(orphan_tabs=list(tabs))
    return await w.svc.delete_orphans(w.guild, w.hunt, report, part="sheets"), report


async def test_a_puzzle_made_during_the_run_is_not_offered(w):
    w.during = lambda: _made(w, 50, "Date", 11)
    said = await _apply_orphans(w)
    assert "2 orphan tabs" in said[0] and "Date" not in said[0]
    assert w.sheets.tabs == {"REFERENCE", "Plum", "Date"}
    assert said[1:] == [":white_check_mark: Deleted 2 orphan(s)."]


async def test_a_tab_that_was_not_there_at_the_start_is_not_offered(w):
    """An extra sheet, a mini or a template being made: its tab is there, its
    record is not yet."""
    w.during = lambda: w.sheets.books[MAIN].update({12: "Scratch (Plum)"})
    said = await _apply_orphans(w)
    assert "2 orphan tabs" in said[0] and "Scratch" not in said[0]
    assert w.sheets.tabs == {"REFERENCE", "Plum", "Scratch (Plum)"}


async def test_a_tab_recorded_during_the_run_is_not_offered(w):
    """It was there at the start: a puzzle then being made got its record since."""
    w.sheets.books[MAIN][11] = "Date"
    w.during = lambda: _made(w, 50, "Date", 11)
    said = await _apply_orphans(w)
    assert "2 orphan tabs" in said[0] and "Date" not in said[0]
    assert "Date" in w.sheets.tabs


@pytest.mark.parametrize("failing", [1, 2])
async def test_tabs_are_not_offered_when_the_start_is_not_known(w, failing):
    """The first listing fails: the start is read once more. When that fails too,
    new tabs can't be told from old ones."""
    w.sheets.unreadable = failing
    w.sheets.get_page_name_by_id = AsyncMock(return_value="Plum")
    with w.patched():
        report = await w.svc.reconcile(w.guild, w.hunt, apply=False, part="sheets")
    assert [title for _, title in report.orphan_tabs] == (
        ["Old one", "Old two"] if failing == 1 else [])


@pytest.mark.parametrize("puzzle_id", [10, None])
async def test_a_tab_registered_before_the_confirm_is_kept(w, puzzle_id):
    """By the real `!register_sheet` service call: for a puzzle, and for the hunt."""
    hunt_sheets = []

    def committed(sheet):
        if not sheet.puzzle_id:
            hunt_sheets.append(sheet)

    def register():
        from bot.core import puzzle_service as ps
        ps.SheetsJsonDb.get_by_hunt.side_effect = lambda hunt_id: list(hunt_sheets)
        ps.SheetsJsonDb.commit.side_effect = committed
        return sheet_ops.register_tab(w.svc, w.guild, w.hunt, puzzle_id, MAIN, "90")

    with patch.object(sheet_ops, "PuzzleJsonDb", w.puzzle_db), \
            patch.object(w.svc, "_open_hunt_sheet_thread", AsyncMock()), \
            patch.object(w.svc, "_refresh_hunt_pin", AsyncMock()), \
            patch.object(w.svc, "_announce_sheet", AsyncMock()):
        said = await _apply_orphans(w, register)
    assert "2 orphan tabs" in said[0]
    assert "Old one" in w.sheets.tabs and "Old two" not in w.sheets.tabs
    assert said[1:] == [":white_check_mark: Deleted 1 orphan(s). 1 tab was kept: in use now."]


async def test_a_registration_under_way_is_waited_for(w):
    with w.patched():
        async with register_lock(w.hunt.id):
            deleting = asyncio.create_task(_delete(w, (90, "Old one"), (91, "Old two")))
            for _ in range(5):
                await asyncio.sleep(0)
            assert "Old one" in w.sheets.tabs
            w.puzzles[0].additional_sheets.append(
                AdditionalSheetData(puzzle_id=10, google_page_id="90"))
        done, report = await deleting
    assert done == (1, 0) and report.in_use_tabs == [(90, "Old one")]
    assert "Old one" in w.sheets.tabs


async def test_a_puzzle_still_being_made_is_waited_for(w):
    with w.patched():
        async with hunt_create_lock(w.hunt.id):
            deleting = asyncio.create_task(_delete(w, (90, "Old one"), (91, "Old two")))
            for _ in range(5):
                await asyncio.sleep(0)
            _made(w, 50, "Date", 90)
        done, report = await deleting
    assert done == (1, 0) and "Date" in w.sheets.tabs
    assert report.in_use_tabs == [(90, "Old one")] and report.orphan_tabs == []


async def test_the_locks_are_free_between_two_deletes(w):
    left = []
    with w.patched():
        deleting = asyncio.create_task(_delete(w, (90, "Old one"), (91, "Old two")))
        await asyncio.sleep(0)
        async with register_lock(w.hunt.id), hunt_create_lock(w.hunt.id):
            left.append(sum(title.startswith("Old") for title in w.sheets.tabs))
        assert (await deleting)[0] == (2, 0)
    assert left == [1]


def _mini(w):
    mini = _made(w, 51, "Mini", 12)
    mini.mini_of = 10
    return 12


def _extra(w):
    w.sheets.books[MAIN][13] = "Scratch"
    w.puzzles[0].additional_sheets.append(AdditionalSheetData(puzzle_id=10, google_page_id="13"))
    return 13


def _stub(w):
    from bot.core import puzzle_service as ps
    w.sheets.books[MAIN][14] = "Moved: Fig"
    ps.SheetMovesDb.pending_stubs_in_hunt.return_value = [
        {"from_kind": "hunt", "from_sheet_id": MAIN, "from_page_id": "14", "old_pages": None}]
    return 14


def _bots(attr):
    def claim(w):
        w.sheets.books[MAIN][15] = "Renamed by a solver"
        setattr(w.hunt, attr, 15)
        return 15
    return claim


def _reference_by_another_case(w):
    """Google gives a spreadsheet's first tab the id 0, which is a real one."""
    w.sheets.books[MAIN][0] = "Reference"
    w.hunt.reference_sheet_page_id = 0
    return 0


@pytest.mark.parametrize("claim", [
    _mini, _extra, _stub, _bots("matching_sheet_page_id"), _bots("evidence_sheet_page_id"),
    _bots("unassigned_sheet_page_id"), _bots("reference_sheet_page_id"), _reference_by_another_case])
async def test_whatever_names_a_tab_keeps_it(w, claim):
    page = claim(w)
    with w.patched():
        report = await w.svc.reconcile(w.guild, w.hunt, apply=False, part="sheets")
        assert [tab for tab, _ in report.orphan_tabs] == [90, 91]
        done, report = await _delete(w, (page, "listed before"), (90, "Old one"))
    assert done == (1, 0) and report.in_use_tabs == [(page, "listed before")]
    assert page in w.sheets.books[MAIN]


@pytest.mark.parametrize("read", ["puzzles", "sheets", "files"])
async def test_when_the_check_fails_no_tab_is_deleted(w, read):
    from bot.core import puzzle_service as ps
    before = set(w.sheets.tabs)

    def broken():
        dao = {"puzzles": w.puzzle_db.get_all_from_hunt, "sheets": ps.SheetsJsonDb.get_by_hunt,
               "files": ps.SheetFilesDb.group_files}[read]
        dao.side_effect = RuntimeError("database gone")
    said = await _apply_orphans(w, broken)
    assert w.sheets.tabs == before
    assert said[1:] == [
        ":white_check_mark: Deleted 0 orphan(s). :warning: I couldn't check what is in use, "
        "so nothing more was deleted. Run it again to finish."]


async def test_the_reply_counts_channels_and_tabs_together(w):
    stray = w.guild.channel("stray", w.general)

    def used():
        w.puzzle(50, "Date", w.general, {}).channel_id = stray.id
        for page in ("90", "91"):
            w.puzzles[0].additional_sheets.append(
                AdditionalSheetData(puzzle_id=10, google_page_id=page))
    with patch("bot.core.puzzle_service.category_order", SimpleNamespace(
            settle=AsyncMock(return_value=False), settle_voice=AsyncMock(return_value=False))):
        said = await _apply_orphans(w, used, part="")
    assert said[1:] == [":white_check_mark: Deleted 0 orphan(s). "
                        "1 channel and 2 tabs were kept: in use now."]


async def test_the_dashboard_says_what_was_kept(w):
    """The real route over the real service: the tab is registered just after the
    route's own run has listed it."""
    cog = MagicMock(service=w.svc)
    client = make_web_app("actions", cog=cog).test_client()
    route_ctx = AsyncMock(return_value=(make_hunt_ctx(), w.hunt, cog, w.guild, None))
    real = PuzzleService.delete_orphans

    async def delete_orphans(*args, **kw):
        w.puzzles[0].additional_sheets.append(
            AdditionalSheetData(puzzle_id=10, google_page_id="90"))
        return await real(w.svc, *args, **kw)
    with w.patched(), patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}), \
            patch("bot.web.actions._route_ctx", route_ctx), \
            patch("bot.web.actions._visible_hunt_by_uid", MagicMock()), \
            patch("bot.web.actions._audit", AsyncMock()), \
            patch.object(w.svc, "delete_orphans", delete_orphans):
        resp = await client.post("/api/hunts/U1/reconcile?mode=apply-orphans&part=sheets",
                                 json={"confirmed_orphans": ["Old one", "Old two"]})
        body = await resp.get_json()
    assert resp.status_code == 200
    assert (body["deleted"], body["kept_channels"], body["kept_tabs"],
            body["in_use_unknown"]) == (1, 0, 1, False)
    assert "Old one" in w.sheets.tabs and "Old one" not in [
        t["title"] for t in body["orphan_tabs"]]


async def test_only_a_refused_tab_stays_listed(w):
    real = w.sheets.delete_sheet_tab.side_effect

    async def delete(page, spreadsheet_id=None):
        if page == 90:
            raise RuntimeError("protected")
        await real(page, spreadsheet_id)
    w.sheets.delete_sheet_tab.side_effect = delete
    with w.patched():
        done, report = await _delete(w, (90, "Old one"), (91, "Old two"))
    assert done == (1, 1)
    assert report.orphan_tabs == [(90, "Old one")]


UNREAD = "the tabs couldn't be read, so stray tabs weren't looked for"


def _break_tabs(w, exit_):
    """A patch under which the orphan scan leaves by *exit_*: "start" (both
    listings as the run begins fail), "end" (the scan's own listing) or "records"."""
    from bot.core import puzzle_service as ps
    real = w.svc._collect_orphan_tabs

    async def collect(*args):
        if exit_ == "end":
            w.sheets.unreadable = 1
        if exit_ == "records":
            ps.SheetsJsonDb.get_by_hunt.side_effect = RuntimeError("database gone")
        return await real(*args)
    if exit_ == "start":
        w.sheets.unreadable = 2
        w.sheets.get_page_name_by_id = AsyncMock(return_value="Plum")
    return patch.object(w.svc, "_collect_orphan_tabs", collect)


@pytest.mark.parametrize("mode", [(), ("apply",)])
@pytest.mark.parametrize("exit_", ["start", "end", "records"])
async def test_discord_says_the_tabs_were_not_looked_at(w, exit_, mode):
    with _break_tabs(w, exit_), puzzles_cog(w) as cog:
        ctx = await typed_in(w, cog, w.guild.get_channel(w.hunt.channel_id))
        words = (*mode, "sheets")
        await cog.reconcile.callback(cog, ctx, *words)
        said = replies(ctx)
    assert len(said) == 1
    assert said[0].count(UNREAD) == 1 and ":warning: failures:" in said[0]
    assert "changes needed" not in said[0]


@pytest.mark.parametrize("mode", ["report", "apply"])
@pytest.mark.parametrize("exit_", ["start", "end", "records"])
async def test_the_dashboard_is_told_the_tabs_were_not_looked_at(w, exit_, mode):
    cog = MagicMock(service=w.svc)
    client = make_web_app("actions", cog=cog).test_client()
    route_ctx = AsyncMock(return_value=(make_hunt_ctx(), w.hunt, cog, w.guild, None))
    with w.patched(), _break_tabs(w, exit_), \
            patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}), \
            patch("bot.web.actions._route_ctx", route_ctx), \
            patch("bot.web.actions._visible_hunt_by_uid", MagicMock()), \
            patch("bot.web.actions._audit", AsyncMock()):
        resp = await client.post(f"/api/hunts/U1/reconcile?mode={mode}&part=sheets")
        body = await resp.get_json()
    assert resp.status_code == 200
    assert body["failures"] == [{"target": "sheet tabs", "error": UNREAD}]
    assert body["orphan_tabs"] == []
