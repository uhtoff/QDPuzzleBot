"""PuzzleService.refresh_matching_tab: lazy tab creation, reconcile order, orphan scan."""
from unittest.mock import AsyncMock, MagicMock, patch

from tests.conftest import make_hunt, make_puzzle


def _svc(gsheet):
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = gsheet
    return PuzzleService(bot)


def _gsheet(snapshot=None):
    g = MagicMock()
    g.create_blank_tab = AsyncMock(return_value=42)
    g.ensure_matching_tab = AsyncMock(return_value=(7, 8))
    g.write_matching_header_rows = AsyncMock()
    g.reconcile_table = AsyncMock()
    g.get_spreadsheet_id = MagicMock(return_value="SS")
    g.sheet_list = AsyncMock(return_value={"sheets": snapshot if snapshot is not None
                                            else [{"properties": {"sheetId": 42}}]})
    return g


def _hunt(**kw):
    kw.setdefault("matching_sheet_page_id", None)
    kw.setdefault("matching_metas_table_id", None)
    kw.setdefault("matching_feeders_table_id", None)
    return make_hunt(**kw)


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_first_refresh_creates_and_stores_three_ids(PuzzleDb, GroupDb, HuntDb):
    hunt = _hunt()
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    HuntDb.get_by_attr.return_value = None  # no fresher row: use the caller's object
    g = _gsheet()
    await _svc(g).refresh_matching_tab(hunt)
    assert (hunt.matching_sheet_page_id, hunt.matching_metas_table_id,
            hunt.matching_feeders_table_id) == (42, 7, 8)
    g.ensure_matching_tab.assert_awaited_once_with(42)
    # Only the three ids, by their own UPDATE: a whole-row commit of this object
    # would blank ids another refresh saved meanwhile (M3).
    HuntDb.set_matching_ids.assert_called_once_with(hunt.id, 42, 7, 8)
    HuntDb.commit.assert_not_called()


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_feeders_reconciled_before_metas_with_whole_rows_and_one_snapshot(
        PuzzleDb, GroupDb, HuntDb):
    hunt = _hunt()
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    HuntDb.get_by_attr.return_value = None  # no fresher row: use the caller's object
    snap = [{"properties": {"sheetId": 42}}]
    g = _gsheet(snap)
    await _svc(g).refresh_matching_tab(hunt)
    calls = g.reconcile_table.await_args_list
    assert [c.kwargs["table_name"] for c in calls] == ["MatchingFeeders", "MatchingMetas"]
    assert all(c.kwargs["whole_rows"] is True for c in calls)
    assert calls[0].kwargs["sheet_snapshot"] is calls[1].kwargs["sheet_snapshot"] is snap
    assert (calls[0].kwargs["data_col_count"], calls[0].kwargs["numeric_cols"]) == (5, (3,))
    # The answers table widens to six bot columns on a tab that has "Target of"
    # (ruling 1c, 2026-12-11); the Metas table has one layout.
    assert calls[1].kwargs.get("rows_for_header") is None
    assert (calls[1].kwargs["data_col_count"], calls[1].kwargs["numeric_cols"]) == (7, (3, 4, 6))
    assert all(c.kwargs["page_id"] == 42 for c in calls)


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_answers_table_widens_only_on_a_tab_with_a_target_of_column(PuzzleDb, GroupDb, HuntDb):
    """Ruling 1c (2026-12-11): six bot columns on a tab made with "Target of", five
    on an older tab; the choice is made from the header row reconcile_table reads."""
    hunt = _hunt(matching_sheet_page_id=42, matching_metas_table_id=7, matching_feeders_table_id=8)
    target = make_puzzle(id=9, name="Big Meta", is_target=True)
    PuzzleDb.get_all_from_hunt.return_value = [target, make_puzzle(id=5, name="Five")]
    group = MagicMock(id=3, target_puzzle_id=9, type="Metapuzzle", expected_feeding_answers=None,
                      expected_feeding_answers_confirmed=True)
    group.name = "Big"
    GroupDb.get_all.return_value = [group]
    HuntDb.get_by_attr.return_value = None
    g = _gsheet([{"properties": {"sheetId": 42}}])
    await _svc(g).refresh_matching_tab(hunt)
    call = g.reconcile_table.await_args_list[0]
    layout = call.kwargs["rows_for_header"]
    assert layout(["key", "Puzzle", "Answer", "Length", "Assigned to", "Notes"]) is None
    rows, width = layout(["key", "Puzzle", "Answer", "Length", "Assigned to", "Target of", "Notes"])
    assert width == 6
    assert {r[0]: r[5] for r in rows} == {"p:9": "Big", "p:5": ""}
    assert [r[:5] for r in rows] == call.kwargs["desired_rows"]


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_refresh_on_empty_hunt_creates_tab_and_writes_no_rows(PuzzleDb, GroupDb, HuntDb):
    hunt = _hunt()
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    HuntDb.get_by_attr.return_value = None  # no fresher row: use the caller's object
    g = _gsheet()
    await _svc(g).refresh_matching_tab(hunt)
    g.ensure_matching_tab.assert_awaited_once()
    assert [c.kwargs["desired_rows"] for c in g.reconcile_table.await_args_list] == [[], []]


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_feeder_row_is_built_from_puzzles(PuzzleDb, GroupDb, HuntDb):
    hunt = _hunt()
    p = make_puzzle(id=5, name="Open Five", solved=False, solution=None)
    p.google_page_id = 55
    PuzzleDb.get_all_from_hunt.return_value = [p]
    GroupDb.get_all.return_value = []
    HuntDb.get_by_attr.return_value = None  # no fresher row: use the caller's object
    g = _gsheet()
    await _svc(g).refresh_matching_tab(hunt)
    feeders = g.reconcile_table.await_args_list[0].kwargs["desired_rows"]
    assert [r[0] for r in feeders] == ["p:5"]
    GroupDb.get_all.assert_called_with(hunt_id=hunt.id)
    PuzzleDb.get_all_from_hunt.assert_called_with(hunt.id)


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_second_refresh_does_not_recreate_the_tab(PuzzleDb, GroupDb, HuntDb):
    hunt = _hunt()
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    HuntDb.get_by_attr.return_value = None  # no fresher row: use the caller's object
    g = _gsheet()
    svc = _svc(g)
    await svc.refresh_matching_tab(hunt)
    await svc.refresh_matching_tab(hunt)
    g.ensure_matching_tab.assert_awaited_once()
    g.create_blank_tab.assert_awaited_once()
    assert g.reconcile_table.await_count == 4


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_ensure_failure_stores_nothing_and_next_refresh_retries(PuzzleDb, GroupDb, HuntDb):
    hunt = _hunt()
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    HuntDb.get_by_attr.return_value = None  # no fresher row: use the caller's object
    g = _gsheet()
    g.ensure_matching_tab = AsyncMock(side_effect=[RuntimeError("boom"), (7, 8)])
    svc = _svc(g)
    try:
        await svc.refresh_matching_tab(hunt)
        raise AssertionError("should have raised")
    except RuntimeError:
        pass
    assert hunt.matching_sheet_page_id is None and hunt.matching_metas_table_id is None
    HuntDb.commit.assert_not_called()
    HuntDb.set_matching_ids.assert_not_called()
    g.reconcile_table.assert_not_awaited()
    await svc.refresh_matching_tab(hunt)
    assert (hunt.matching_sheet_page_id, hunt.matching_metas_table_id) == (42, 7)


async def test_orphan_scan_skips_the_matching_tab_and_reserved_titles():
    from bot.core.puzzle_service import PuzzleService
    assert {"Meta Matching", "Unassigned Feeders (old)"} <= PuzzleService.RESERVED_TAB_TITLES
    hunt = _hunt(google_sheet_id="SS", matching_sheet_page_id=77,
                 unassigned_sheet_page_id=None, evidence_sheet_page_id=None)
    g = MagicMock()
    g.get_spreadsheet_id = MagicMock(return_value="SS")
    g.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": 77, "title": "Renamed by a solver"}},
        {"properties": {"sheetId": 78, "title": "Stray"}},
    ]})
    report = MagicMock()
    svc = _svc(g)
    with patch("bot.core.puzzle_service.SheetsJsonDb") as S, \
            patch("bot.core.puzzle_service.PuzzleJsonDb") as P:
        S.get_by_hunt.return_value = P.get_all_from_hunt.return_value = []
        await svc._collect_orphan_tabs(hunt, report, {"77", "78"})
    report.add_orphan_tab.assert_called_once_with(78, "Stray")


def _tab_with_tables(page_id=42, with_metas=True, with_feeders=True):
    tables = []
    if with_metas:
        tables.append({"tableId": 501, "name": "MatchingMetas"})
    if with_feeders:
        tables.append({"tableId": 502, "name": "MatchingFeeders"})
    return {"properties": {"sheetId": page_id, "title": "Meta Matching"}, "tables": tables}


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_refresh_rereads_the_three_ids_from_the_db_inside_the_lock(PuzzleDb, GroupDb, HuntDb):
    # The caller's object is stale (ids NULL) but the DB already has the tab.
    stale = _hunt()
    fresh = _hunt(matching_sheet_page_id=42, matching_metas_table_id=7,
                  matching_feeders_table_id=8)
    HuntDb.get_by_attr.return_value = fresh
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    g = _gsheet()
    await _svc(g).refresh_matching_tab(stale)
    HuntDb.get_by_attr.assert_called_with(id=stale.id)
    g.ensure_matching_tab.assert_not_awaited()
    g.create_blank_tab.assert_not_awaited()
    HuntDb.commit.assert_not_called()
    HuntDb.set_matching_ids.assert_not_called()
    assert [c.kwargs["page_id"] for c in g.reconcile_table.await_args_list] == [42, 42]


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_tab_that_already_has_both_tables_adopts_their_ids(PuzzleDb, GroupDb, HuntDb):
    hunt = _hunt(matching_sheet_page_id=42)  # page known, table ids lost
    HuntDb.get_by_attr.return_value = None
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    g = _gsheet([_tab_with_tables(42)])
    await _svc(g).refresh_matching_tab(hunt)
    g.ensure_matching_tab.assert_not_awaited()
    assert (hunt.matching_sheet_page_id, hunt.matching_metas_table_id,
            hunt.matching_feeders_table_id) == (42, 501, 502)
    HuntDb.set_matching_ids.assert_called_once_with(hunt.id, 42, 501, 502)
    HuntDb.commit.assert_not_called()


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_tab_with_only_one_table_still_goes_through_ensure(PuzzleDb, GroupDb, HuntDb):
    hunt = _hunt(matching_sheet_page_id=42)
    HuntDb.get_by_attr.return_value = None
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    g = _gsheet([_tab_with_tables(42, with_feeders=False)])
    await _svc(g).refresh_matching_tab(hunt)
    g.ensure_matching_tab.assert_awaited_once_with(42)


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_tab_deleted_by_hand_is_made_again(PuzzleDb, GroupDb, HuntDb):
    # Stored ids point at a tab that is no longer in the spreadsheet (an organiser
    # deleted a broken one): the refresh forgets them and builds a new tab.
    hunt = _hunt(matching_sheet_page_id=99, matching_metas_table_id=1,
                 matching_feeders_table_id=2)
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    HuntDb.get_by_attr.return_value = None
    g = _gsheet([{"properties": {"sheetId": 5, "title": "Other"}}])
    await _svc(g).refresh_matching_tab(hunt)
    g.ensure_matching_tab.assert_awaited_once_with(42)
    assert (hunt.matching_sheet_page_id, hunt.matching_metas_table_id,
            hunt.matching_feeders_table_id) == (42, 7, 8)


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_existing_tab_is_not_rebuilt_and_one_snapshot_is_read(PuzzleDb, GroupDb, HuntDb):
    hunt = _hunt(matching_sheet_page_id=42, matching_metas_table_id=7,
                 matching_feeders_table_id=8)
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    HuntDb.get_by_attr.return_value = None
    g = _gsheet([{"properties": {"sheetId": 42, "title": "Meta Matching"}}])
    await _svc(g).refresh_matching_tab(hunt)
    g.ensure_matching_tab.assert_not_awaited()
    assert g.sheet_list.await_count == 1


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_rebuild_rewrites_rows_1_2_of_an_existing_tab(PuzzleDb, GroupDb, HuntDb):
    hunt = _hunt(matching_sheet_page_id=42, matching_metas_table_id=7,
                 matching_feeders_table_id=8)
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    HuntDb.get_by_attr.return_value = None
    g = _gsheet()
    svc = _svc(g)
    await svc.refresh_matching_tab(hunt)
    g.write_matching_header_rows.assert_not_awaited()      # ordinary refresh: no extra write
    await svc.refresh_matching_tab(hunt, rewrite_header_rows=True)
    g.write_matching_header_rows.assert_awaited_once_with(42)
    g.ensure_matching_tab.assert_not_awaited()


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_adopting_both_tables_writes_rows_1_2_before_saving_the_ids(
        PuzzleDb, GroupDb, HuntDb):
    # A first creation whose header write failed left the Tables but no ids and
    # no rows 1-2; the adopt path is the only later refresh that runs, so it
    # must write them (M4). Ids last, so a failed write is retried next time.
    hunt = _hunt(matching_sheet_page_id=42)
    HuntDb.get_by_attr.return_value = None
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    g = _gsheet([_tab_with_tables(42)])
    order = []
    g.write_matching_header_rows = AsyncMock(side_effect=lambda *a: order.append(("rows", a)))
    HuntDb.set_matching_ids.side_effect = lambda *a: order.append(("ids", a))
    await _svc(g).refresh_matching_tab(hunt)
    assert order == [("rows", (42,)), ("ids", (hunt.id, 42, 501, 502))]
    g.ensure_matching_tab.assert_not_awaited()


@patch("bot.core.puzzle_service.HuntJsonDb")
@patch("bot.core.puzzle_service.TagGroupJsonDb")
@patch("bot.core.puzzle_service.PuzzleJsonDb")
async def test_a_failed_adopt_header_write_saves_no_ids(PuzzleDb, GroupDb, HuntDb):
    hunt = _hunt(matching_sheet_page_id=42)
    HuntDb.get_by_attr.return_value = None
    PuzzleDb.get_all_from_hunt.return_value = []
    GroupDb.get_all.return_value = []
    g = _gsheet([_tab_with_tables(42)])
    g.write_matching_header_rows = AsyncMock(side_effect=RuntimeError("quota"))
    try:
        await _svc(g).refresh_matching_tab(hunt)
        raise AssertionError("should have raised")
    except RuntimeError:
        pass
    HuntDb.set_matching_ids.assert_not_called()
