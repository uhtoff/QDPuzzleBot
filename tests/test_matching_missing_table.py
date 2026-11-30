"""A renamed or deleted Table on the Meta Matching tab is healed or named, never
reported as success (review 2026-11-29, M2).

reconcile_table logs and returns when the named Table is missing; before this,
refresh_matching_tab ignored that and !rebuild_matching said "reconciled"."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from bot.cogs.puzzles import Puzzles
from tests.conftest import make_cog, make_ctx, make_hunt
from tests.test_reconcile_whole_rows import _setup
from tests.test_contribution_table_requests import _cog


# -- reconcile_table says whether it did its job ----------------------------

def test_reconcile_table_returns_true_when_it_reconciles():
    cog = _cog()
    sent, _ = _setup(cog, [[], [], [], ["key", "A"]],
                     {"startRowIndex": 3, "endRowIndex": 4,
                      "startColumnIndex": 0, "endColumnIndex": 2})
    ok = asyncio.run(cog.reconcile_table(page_id=900, data_col_count=2,
                                         desired_rows=[["m:1", "P1"]],
                                         table_name="Meta Matching 900", whole_rows=True))
    assert ok is True and sent


def test_reconcile_table_returns_false_when_its_table_is_not_on_the_tab():
    cog = _cog()
    sent, _ = _setup(cog, [], {"startRowIndex": 3, "endRowIndex": 4,
                               "startColumnIndex": 0, "endColumnIndex": 2},
                     name="Renamed by a solver")
    ok = asyncio.run(cog.reconcile_table(page_id=900, data_col_count=2,
                                         desired_rows=[["m:1", "P1"]],
                                         table_name="Meta Matching 900", whole_rows=True))
    assert ok is False and sent == []


def test_reconcile_table_returns_false_when_whole_rows_finds_no_table():
    cog = _cog()
    sent, _ = _setup(cog, [], {"startRowIndex": 3, "endRowIndex": 4,
                               "startColumnIndex": 0, "endColumnIndex": 2})

    async def _sl(spreadsheet_id=None):
        return {"sheets": [{"properties": {"sheetId": 900, "title": "Meta"}}]}
    cog.sheet_list = _sl
    ok = asyncio.run(cog.reconcile_table(page_id=900, data_col_count=2,
                                         desired_rows=[["m:1", "P1"]],
                                         table_name="Meta Matching 900", whole_rows=True))
    assert ok is False and sent == []


def test_reconcile_table_returns_false_when_the_page_is_gone():
    cog = _cog()
    sent, _ = _setup(cog, [], {"startRowIndex": 3, "endRowIndex": 4,
                               "startColumnIndex": 0, "endColumnIndex": 2})
    ok = asyncio.run(cog.reconcile_table(page_id=901, data_col_count=2,
                                         desired_rows=[["m:1", "P1"]],
                                         table_name="Meta Matching 900", whole_rows=True))
    assert ok is False and sent == []


# -- refresh_matching_tab heals a rename and names a loss -------------------

def _svc(g):
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = g
    return PuzzleService(bot)


def _tab(tables):
    return {"properties": {"sheetId": 42, "title": "Meta Matching"}, "tables": tables}


def _gsheet(snapshot, reconcile_result=True):
    g = MagicMock()
    g.get_spreadsheet_id = MagicMock(return_value="SS")
    g.sheet_list = AsyncMock(return_value={"sheets": snapshot})
    g.ensure_matching_tab = AsyncMock()
    g.write_matching_header_rows = AsyncMock()
    g.batch_update = AsyncMock()
    seen = []

    async def _reconcile(**kw):
        # Record the name the snapshot gives each Table at call time.
        tab = next(sh for sh in kw["sheet_snapshot"]
                   if sh["properties"]["sheetId"] == kw["page_id"])
        seen.append((kw["table_name"], sorted(t["name"] for t in tab.get("tables", []))))
        return reconcile_result
    g.reconcile_table = AsyncMock(side_effect=_reconcile)
    return g, seen


async def _refresh(g, **kw):
    hunt = make_hunt(matching_sheet_page_id=42, matching_metas_table_id=501,
                     matching_feeders_table_id=502)
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
            patch("bot.core.puzzle_service.TagGroupJsonDb") as groups, \
            patch("bot.core.puzzle_service.PuzzleJsonDb") as puzzles:
        hdb.get_by_attr.return_value = None  # no fresher row: use the caller's object
        puzzles.get_all_from_hunt.return_value = []
        groups.get_all.return_value = []
        return await _svc(g).refresh_matching_tab(hunt, **kw)


async def test_both_tables_present_reports_no_problem():
    g, _ = _gsheet([_tab([{"tableId": "501", "name": "MatchingMetas"},
                          {"tableId": "502", "name": "MatchingFeeders"}])])
    assert await _refresh(g) == []
    g.batch_update.assert_not_awaited()


async def test_a_renamed_table_is_found_by_its_stored_id_and_renamed_back():
    g, seen = _gsheet([_tab([{"tableId": "501", "name": "MatchingMetas"},
                             {"tableId": "502", "name": "Our feeders"}])])
    assert await _refresh(g) == []
    g.batch_update.assert_awaited_once_with({"requests": [{"updateTable": {
        "table": {"tableId": "502", "name": "MatchingFeeders"}, "fields": "name"}}]})
    # Both reconciles see the Table under its own name again.
    assert seen == [("MatchingFeeders", ["MatchingFeeders", "MatchingMetas"]),
                    ("MatchingMetas", ["MatchingFeeders", "MatchingMetas"])]


async def test_a_deleted_table_is_named_and_the_other_still_refreshes():
    g, seen = _gsheet([_tab([{"tableId": "501", "name": "MatchingMetas"}])])
    seen.clear()

    async def _reconcile(**kw):
        seen.append(kw["table_name"])
        return kw["table_name"] == "MatchingMetas"
    g.reconcile_table.side_effect = _reconcile
    problems = await _refresh(g)
    assert len(problems) == 1 and "MatchingFeeders" in problems[0]
    assert seen == ["MatchingFeeders", "MatchingMetas"]
    g.batch_update.assert_not_awaited()


async def test_a_reconcile_that_writes_nothing_is_named():
    g, _ = _gsheet([_tab([{"tableId": "501", "name": "MatchingMetas"},
                          {"tableId": "502", "name": "MatchingFeeders"}])],
                   reconcile_result=False)
    problems = await _refresh(g)
    assert len(problems) == 2
    assert "MatchingFeeders" in problems[0] and "MatchingMetas" in problems[1]


async def test_a_rename_back_that_fails_is_named():
    g, _ = _gsheet([_tab([{"tableId": "501", "name": "MatchingMetas"},
                          {"tableId": "502", "name": "Our feeders"}])])
    g.batch_update = AsyncMock(side_effect=RuntimeError("quota"))

    async def _reconcile(**kw):     # the real one finds no "MatchingFeeders"
        return kw["table_name"] == "MatchingMetas"
    g.reconcile_table.side_effect = _reconcile
    problems = await _refresh(g)
    assert len(problems) == 1
    assert "MatchingFeeders" in problems[0] and "Our feeders" in problems[0]


# -- !rebuild_matching names what failed -------------------------------------

async def test_rebuild_matching_names_a_missing_table():
    cog = make_cog(hunt=make_hunt())
    cog.service.refresh_matching_tab = AsyncMock(
        return_value=["the MatchingFeeders table is missing from the tab"])
    ctx = make_ctx()
    await Puzzles.rebuild_matching.callback(cog, ctx)
    msg = ctx.send.await_args.args[0]
    assert msg.startswith(":warning:")
    assert "MatchingFeeders table is missing" in msg
    assert "reconciled." not in msg


async def test_rebuild_matching_reports_success_when_nothing_failed():
    cog = make_cog(hunt=make_hunt())
    cog.service.refresh_matching_tab = AsyncMock(return_value=[])
    ctx = make_ctx()
    await Puzzles.rebuild_matching.callback(cog, ctx)
    cog.service.refresh_matching_tab.assert_awaited_once()
    assert ctx.send.await_args.args[0] == ":white_check_mark: Meta Matching tab reconciled."
