"""copy_tab: the Sheets step every tab move is built on (sheet engine stage 3).

Copy a tab into another spreadsheet, give it a free name there, rename its
page-derived Tables, optionally place it. It never touches the original: the
caller deletes that, last, once everything that names the tab has been
re-pointed. move_puzzle_sheet is this plus the delete
(tests/test_move_puzzle_sheet_ordering.py pins that, unchanged)."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.test_move_puzzle_sheet_ordering import make_sheets_cog


def _run(cog, calls, *, fail_on=None, dest_sheets=()):
    """Patches for one copy_tab call. `calls` collects (kind, payload)."""
    sheet_api = MagicMock()
    sheet_api.sheets.return_value.copyTo.side_effect = (
        lambda **kw: {"kind": "copy", "args": kw})
    sheet_api.batchUpdate.side_effect = lambda **kw: {"kind": "rename", "args": kw}

    async def fake_execute(req, on_retry=None):
        calls.append((req["kind"], req["args"]))
        if req["kind"] == fail_on:
            raise RuntimeError(f"sheets 500 during {req['kind']}")
        return {"sheetId": 777} if req["kind"] == "copy" else {}

    async def fake_delete_tab(page, spreadsheet_id=None):
        calls.append(("delete_copy", {"page": page, "spreadsheet": spreadsheet_id}))

    async def fake_delete(page, spreadsheet_id=None):
        calls.append(("delete_original", {"page": page, "spreadsheet": spreadsheet_id}))

    return (
        patch("bot.cogs.puzzles_gsheet.get_sheet", return_value=sheet_api),
        patch("bot.cogs.puzzles_gsheet.execute_with_retry", side_effect=fake_execute),
        patch.object(cog, "delete_sheet", side_effect=fake_delete),
        patch.object(cog, "delete_sheet_tab", side_effect=fake_delete_tab),
        patch.object(cog, "sheet_list", new=AsyncMock(return_value={"sheets": list(dest_sheets)})),
    )


async def _copy(cog, calls, **kw):
    opts = {k: kw.pop(k) for k in ("fail_on", "dest_sheets") if k in kw}
    patches = _run(cog, calls, **opts)
    for p in patches:
        p.start()
    try:
        return await cog.copy_tab(111, "Kid", "FROM", "TO", **kw)
    finally:
        for p in patches:
            p.stop()


def _tab(sheet_id, title, tables=()):
    return {"properties": {"sheetId": sheet_id, "title": title},
            "tables": [{"tableId": f"t{i}", "name": n} for i, n in enumerate(tables)]}


def _requests(calls):
    return next(args for kind, args in calls if kind == "rename")["body"]["requests"]


@pytest.mark.asyncio
async def test_copy_tab_copies_between_the_two_named_spreadsheets():
    cog, calls = make_sheets_cog(), []
    assert await _copy(cog, calls) == 777
    kind, args = calls[0]
    assert kind == "copy"
    assert args == {"spreadsheetId": "FROM", "sheetId": 111,
                    "body": {"destinationSpreadsheetId": "TO"}}
    assert next(args for k, args in calls if k == "rename")["spreadsheetId"] == "TO"


@pytest.mark.asyncio
async def test_copy_tab_leaves_the_original():
    cog, calls = make_sheets_cog(), []
    await _copy(cog, calls)
    assert [k for k, _ in calls] == ["copy", "rename"]


@pytest.mark.asyncio
async def test_copy_tab_picks_a_free_name():
    cog, calls = make_sheets_cog(), []
    taken = [_tab(1, "Kid"), _tab(777, "Copy of Kid")]
    await _copy(cog, calls, dest_sheets=taken)
    wanted = cog._unique_name("Kid", ["Kid", "Copy of Kid"])
    assert wanted != "Kid"
    assert cog.set_sheet_name(wanted, 777) in _requests(calls)


@pytest.mark.asyncio
async def test_copy_tab_renames_page_tables():
    from bot.cogs.puzzles_gsheet import page_table_renames
    old_name, new_name = next(iter(page_table_renames(111, 777).items()))
    cog, calls = make_sheets_cog(), []
    await _copy(cog, calls, dest_sheets=[_tab(777, "Copy of Kid", tables=[old_name])])
    renames = [r for r in _requests(calls) if "updateTable" in r]
    assert len(renames) == 1
    assert renames[0]["updateTable"]["table"]["name"] == new_name


@pytest.mark.asyncio
async def test_copy_tab_removes_its_copy_when_the_rename_fails():
    cog, calls = make_sheets_cog(), []
    with pytest.raises(RuntimeError, match="during rename"):
        await _copy(cog, calls, fail_on="rename")
    assert calls[-1] == ("delete_copy", {"page": 777, "spreadsheet": "TO"})
    assert "delete_original" not in [k for k, _ in calls]


@pytest.mark.asyncio
async def test_copy_tab_keeps_its_copy_when_asked():
    cog, calls = make_sheets_cog(), []
    with pytest.raises(RuntimeError, match="during rename"):
        await _copy(cog, calls, fail_on="rename", keep_copy_on_failure=True)
    assert [k for k, _ in calls] == ["copy", "rename"]


@pytest.mark.asyncio
async def test_copy_tab_places_at_index():
    cog, calls = make_sheets_cog(), []
    await _copy(cog, calls, index=3)
    assert cog.move_sheet_to_index(777, 3) in _requests(calls)


@pytest.mark.asyncio
async def test_copy_tab_does_not_place_without_an_index():
    cog, calls = make_sheets_cog(), []
    await _copy(cog, calls)
    assert len(_requests(calls)) == 1          # the rename alone


@pytest.mark.asyncio
async def test_a_failed_removal_of_the_copy_still_reports_the_first_error():
    cog, calls = make_sheets_cog(), []
    patches = _run(cog, calls, fail_on="rename")
    for p in patches:
        p.start()
    try:
        with patch.object(cog, "delete_sheet_tab", side_effect=RuntimeError("gone")):
            with pytest.raises(RuntimeError, match="during rename"):
                await cog.copy_tab(111, "Kid", "FROM", "TO")
    finally:
        for p in patches:
            p.stop()
