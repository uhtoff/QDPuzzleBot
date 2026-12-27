"""move_puzzle_sheet must never leave the DB pointing at a deleted tab (M19).

The sequence was copy -> DELETE the original -> rename the copy. The new page id
escapes only through the return value, so a failure in the rename window left the
original tab deleted, the copy sitting there as "Copy of X", and the caller's
`sheet.google_page_id = await move_puzzle_sheet(...)` never executed -- the DB
still pointing at a tab that no longer exists. Nothing heals that: _reconcile_tabs
repairs a puzzle's MAIN tab only and never its additional sheets.

That is not hypothetical. Migration 045's pre-flight turned up six additional_sheets
rows on puzzlebot_test whose page ids exist on neither the main nor the solved
spreadsheet -- dangling exactly this way.

The fix is ordering, not error handling: do the destructive step LAST, so every
failure window leaves the DB pointing at a tab that still exists. Copy, rename,
then delete.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def make_sheets_cog():
    from bot.cogs.puzzles_gsheet import GoogleSheets
    with patch("bot.cogs.puzzles_gsheet.get_sheet") as mock_get_sheet:
        mock_get_sheet.return_value = MagicMock()
        cog = GoogleSheets.__new__(GoogleSheets)
        cog.sheets_service = mock_get_sheet.return_value
    return cog


def _harness(cog, calls, fail_on=None, dest_sheets=(), source_sheets=("old-page",)):
    """Patch the cog so every API step records itself in `calls`.

    `fail_on` is "rename" or "delete" -- that step raises instead.
    `dest_sheets` is the destination spreadsheet's tab list as read after the
    copy (one read now gives both the free tab name and the copied tab's
    Tables, so the harness patches sheet_list where it patched
    get_unique_tab_name). `source_sheets` is the page ids then on the live
    spreadsheet the tab is moved from, or an exception its read raises.
    """
    async def fake_list(spreadsheet_id=None):
        if spreadsheet_id != "LIVE":
            return {"sheets": list(dest_sheets)}
        if isinstance(source_sheets, Exception):
            raise source_sheets
        return {"sheets": [{"properties": {"sheetId": page}} for page in source_sheets]}

    sheet_api = MagicMock()
    sheet_api.sheets.return_value.copyTo.return_value = {"kind": "copy"}
    sheet_api.batchUpdate.return_value = {"kind": "rename"}

    async def fake_execute(req, on_retry=None):
        kind = req["kind"]
        calls.append(kind)
        if kind == fail_on:
            raise RuntimeError(f"sheets 500 during {kind}")
        return {"sheetId": 777} if kind == "copy" else {}

    async def fake_delete(page, archive):
        calls.append("delete")
        if fail_on == "delete":
            raise RuntimeError("sheets 500 during delete")

    return (
        patch("bot.cogs.puzzles_gsheet.get_sheet", return_value=sheet_api),
        patch("bot.cogs.puzzles_gsheet.execute_with_retry", side_effect=fake_execute),
        patch.object(cog, "delete_sheet", side_effect=fake_delete),
        patch.object(cog, "sheet_list", new=AsyncMock(side_effect=fake_list)),
        patch.object(cog, "get_spreadsheet_id", return_value="LIVE"),
        patch.object(cog, "get_solved_sheet_id", return_value="ARCHIVE"),
        patch.object(cog, "set_sheet_name", side_effect=lambda title, page: {"title": title, "page": page}),
    )


@pytest.mark.asyncio
async def test_the_destructive_delete_happens_last():
    """Pins the ordering invariant itself. Under the old order the list came
    back ['copy', 'delete', 'rename']."""
    cog = make_sheets_cog()
    calls = []
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls)
    with p1, p2, p3, p4, p5, p6, p7:
        new_id = await cog.move_puzzle_sheet(True, "old-page", "Alpha")

    assert calls == ["copy", "rename", "delete"], calls
    assert new_id == 777
    assert calls.index("delete") > calls.index("rename")


@pytest.mark.asyncio
async def test_a_rename_failure_leaves_the_original_tab_alive():
    """The M19 window. The original must NOT have been deleted, so the page id
    the DB still holds keeps pointing at a real tab."""
    cog = make_sheets_cog()
    calls = []
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls, fail_on="rename")
    with p1, p2, p3, p4, p5, p6, p7:
        with pytest.raises(RuntimeError):
            await cog.move_puzzle_sheet(True, "old-page", "Alpha")

    assert "delete" not in calls, calls
    assert calls == ["copy", "rename"], calls


@pytest.mark.asyncio
async def test_a_delete_failure_also_leaves_a_tab_the_db_can_point_at():
    """The remaining window. The copy is made and named but the original
    survives; the caller does not reassign, so the DB keeps the original -- which
    still exists. A duplicate tab is recoverable by hand; a dangling id is not.
    """
    cog = make_sheets_cog()
    calls = []
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls, fail_on="delete")
    with p1, p2, p3, p4, p5, p6, p7:
        with pytest.raises(RuntimeError):
            await cog.move_puzzle_sheet(True, "old-page", "Alpha")

    assert calls == ["copy", "rename", "delete"], calls


def _tab(sheet_id, title, *tables):
    return {"properties": {"sheetId": sheet_id, "title": title},
            "tables": [{"tableId": tid, "name": name} for tid, name in tables]}


@pytest.mark.asyncio
@pytest.mark.parametrize("copied_name", ["Contributions 41", "Contributions 41_2"])
async def test_the_copied_tabs_contribution_table_is_renamed_for_its_new_page_id(copied_name):
    """copyTo keeps a native Table and its name (suffixed _2 on a clash) --
    probed live 2026-12-11. The bot finds its Table by "Contributions <page
    id>", so the copy's must be renamed for the new id, in the same batch as the
    tab rename (before the delete). A solver's Table on the tab, another tab's
    contribution Table, and a Table of a different page id sharing the prefix
    are all left alone. The tab name still avoids the destination's titles."""
    cog = make_sheets_cog()
    calls = []
    dest = [
        _tab(5, "Alpha", ("T5", "Contributions 5")),
        _tab(6, "Other", ("T6", "Contributions 41")),
        _tab(777, "Copy of Alpha", ("S1", "Solver notes"), ("T9", "Contributions 410"),
             ("T1", copied_name)),
    ]
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls, dest_sheets=dest)
    with p1 as get_sheet, p2, p3, p4, p5, p6, p7:
        new_id = await cog.move_puzzle_sheet(True, "41", "Alpha")
        body = get_sheet.return_value.batchUpdate.call_args.kwargs["body"]

    assert new_id == 777
    assert calls == ["copy", "rename", "delete"], calls
    assert body["requests"] == [
        {"title": "Alpha (2)", "page": 777},
        {"updateTable": {"table": {"tableId": "T1", "name": "Contributions 777"},
                         "fields": "name"}},
    ]


@pytest.mark.asyncio
async def test_a_tab_with_no_contribution_table_gets_only_the_tab_rename():
    cog = make_sheets_cog()
    calls = []
    dest = [{"properties": {"sheetId": 777, "title": "Copy of Alpha"}}]
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls, dest_sheets=dest)
    with p1 as get_sheet, p2, p3, p4, p5, p6, p7:
        await cog.move_puzzle_sheet(True, "41", "Alpha")
        body = get_sheet.return_value.batchUpdate.call_args.kwargs["body"]

    assert body["requests"] == [{"title": "Alpha", "page": 777}]


@pytest.mark.asyncio
async def test_a_moved_matching_tabs_tables_are_renamed_for_the_new_page():
    """A puzzle's matching tab carries two page-derived Tables ("GivenMinis
    <page>", "GivenAnswers <page>"); both follow the new page id, one with the
    "_2" copyTo adds on a clash. A solver's Table, the same names on another
    tab and a longer page id sharing the prefix are left alone."""
    cog = make_sheets_cog()
    calls = []
    dest = [
        _tab(6, "Other", ("T6", "GivenMinis 900")),
        _tab(777, "Copy of Matching", ("S1", "Solver notes"), ("T9", "GivenAnswers 9000"),
             ("T1", "GivenMinis 900"), ("T2", "GivenAnswers 900_2")),
    ]
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls, dest_sheets=dest)
    with p1 as get_sheet, p2, p3, p4, p5, p6, p7:
        new_id = await cog.move_puzzle_sheet(True, "900", "Matching")
        body = get_sheet.return_value.batchUpdate.call_args.kwargs["body"]

    assert new_id == 777
    assert calls == ["copy", "rename", "delete"], calls
    renames = {r["updateTable"]["table"]["tableId"]: r["updateTable"]["table"]["name"]
               for r in body["requests"] if "updateTable" in r}
    assert renames == {"T1": "GivenMinis 777", "T2": "GivenAnswers 777"}
    assert body["requests"][0] == {"title": "Matching", "page": 777}
    assert all(r["updateTable"]["fields"] == "name"
               for r in body["requests"] if "updateTable" in r)


@pytest.mark.asyncio
async def test_every_page_derived_table_on_the_tab_is_renamed_once():
    """A contribution Table and both matching Tables on one tab are each renamed
    once, in the tab's Table order."""
    cog = make_sheets_cog()
    calls = []
    dest = [_tab(777, "Copy", ("T2", "GivenAnswers 41"), ("T0", "Contributions 41_2"),
                 ("T1", "GivenMinis 41"))]
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls, dest_sheets=dest)
    with p1 as get_sheet, p2, p3, p4, p5, p6, p7:
        await cog.move_puzzle_sheet(True, "41", "Alpha")
        body = get_sheet.return_value.batchUpdate.call_args.kwargs["body"]

    assert [(r["updateTable"]["table"]["tableId"], r["updateTable"]["table"]["name"])
            for r in body["requests"][1:]] == [
        ("T2", "GivenAnswers 777"), ("T0", "Contributions 777"), ("T1", "GivenMinis 777")]


@pytest.mark.asyncio
async def test_a_solvers_table_sharing_the_prefix_with_a_non_numeric_suffix_is_left_alone():
    """Only the exact page-derived name, or that plus "_<digits>" (what copyTo
    appends on a clash), is the bot's. A solver's "GivenMinis 900_notes",
    listed BEFORE the bot's "GivenMinis 900", keeps its name, and the bot's
    Table is the one renamed."""
    cog = make_sheets_cog()
    calls = []
    dest = [_tab(777, "Copy of Matching", ("S1", "GivenMinis 900_notes"),
                 ("T1", "GivenMinis 900"), ("S2", "GivenAnswers 900_2b"),
                 ("T2", "GivenAnswers 900"))]
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls, dest_sheets=dest)
    with p1 as get_sheet, p2, p3, p4, p5, p6, p7:
        await cog.move_puzzle_sheet(True, "900", "Matching")
        body = get_sheet.return_value.batchUpdate.call_args.kwargs["body"]

    assert [(r["updateTable"]["table"]["tableId"], r["updateTable"]["table"]["name"])
            for r in body["requests"] if "updateTable" in r] == [
        ("T1", "GivenMinis 777"), ("T2", "GivenAnswers 777")]


# --- a move that will be tried again must leave nothing behind (2026-12-24) ----
#
# The delayed solve move (bot/cogs/sheet_moves.py) retries a failed move, up to
# 12 times. Without this, each failed try after the copy would leave one more
# stray copy on the solved spreadsheet. undo_copy_on_failure is opt-in: the
# solve/unsolve callers above try once and keep their behaviour.

@pytest.mark.asyncio
@pytest.mark.parametrize("fail_on", ["rename", "delete"])
async def test_a_repeatable_move_removes_its_copy_when_it_fails(fail_on):
    cog = make_sheets_cog()
    calls = []
    undone = []

    async def undo(sheet_id, spreadsheet_id=None):
        undone.append((sheet_id, spreadsheet_id))

    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls, fail_on=fail_on)
    with p1, p2, p3, p4, p5, p6, p7, patch.object(cog, "delete_sheet_tab", side_effect=undo):
        with pytest.raises(RuntimeError, match=f"during {fail_on}"):
            await cog.move_puzzle_sheet(True, "old-page", "Alpha", undo_copy_on_failure=True)

    assert undone == [(777, "ARCHIVE")]          # the copy, on the destination; never the original


@pytest.mark.asyncio
async def test_a_repeatable_move_that_succeeds_undoes_nothing():
    cog = make_sheets_cog()
    calls = []
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls)
    with p1, p2, p3, p4, p5, p6, p7, \
            patch.object(cog, "delete_sheet_tab", new=AsyncMock()) as undo:
        assert await cog.move_puzzle_sheet(True, "old-page", "Alpha",
                                           undo_copy_on_failure=True) == 777
    undo.assert_not_awaited()
    assert calls == ["copy", "rename", "delete"]


@pytest.mark.asyncio
async def test_a_failed_copy_has_nothing_to_undo():
    cog = make_sheets_cog()
    calls = []
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls, fail_on="copy")
    with p1, p2, p3, p4, p5, p6, p7, \
            patch.object(cog, "delete_sheet_tab", new=AsyncMock()) as undo:
        with pytest.raises(RuntimeError):
            await cog.move_puzzle_sheet(True, "old-page", "Alpha", undo_copy_on_failure=True)
    undo.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_original_failure_is_raised_even_when_the_undo_fails_too():
    cog = make_sheets_cog()
    calls = []
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls, fail_on="rename")
    with p1, p2, p3, p4, p5, p6, p7, \
            patch.object(cog, "delete_sheet_tab", new=AsyncMock(side_effect=ValueError("undo"))):
        with pytest.raises(RuntimeError, match="during rename"):
            await cog.move_puzzle_sheet(True, "old-page", "Alpha", undo_copy_on_failure=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("fail_on", ["rename", "delete"])
async def test_without_the_option_a_failed_move_undoes_nothing_as_before(fail_on):
    cog = make_sheets_cog()
    calls = []
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, calls, fail_on=fail_on)
    with p1, p2, p3, p4, p5, p6, p7, \
            patch.object(cog, "delete_sheet_tab", new=AsyncMock()) as undo:
        with pytest.raises(RuntimeError):
            await cog.move_puzzle_sheet(True, "old-page", "Alpha")
    undo.assert_not_awaited()


# A delete that raises may still have been applied: the reply was lost, and the
# retry was told the tab is not there. The copy is then the only one left
# (review 2026-12-27, finding 1).

@pytest.mark.asyncio
@pytest.mark.parametrize("option", [True, False])
async def test_a_delete_that_was_applied_but_raised_counts_as_moved(option):
    cog = make_sheets_cog()
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, [], fail_on="delete", source_sheets=("other",))
    with p1, p2, p3, p4, p5, p6, p7, \
            patch.object(cog, "delete_sheet_tab", new=AsyncMock()) as undo:
        assert await cog.move_puzzle_sheet(True, "old-page", "Alpha",
                                           undo_copy_on_failure=option) == 777
    undo.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_copy_is_kept_when_nobody_can_tell_whether_the_original_is_there():
    cog = make_sheets_cog()
    p1, p2, p3, p4, p5, p6, p7 = _harness(cog, [], fail_on="delete",
                                          source_sheets=RuntimeError("read timed out"))
    with p1, p2, p3, p4, p5, p6, p7, \
            patch.object(cog, "delete_sheet_tab", new=AsyncMock()) as undo:
        with pytest.raises(RuntimeError, match="during delete"):
            await cog.move_puzzle_sheet(True, "old-page", "Alpha", undo_copy_on_failure=True)
    undo.assert_not_awaited()
