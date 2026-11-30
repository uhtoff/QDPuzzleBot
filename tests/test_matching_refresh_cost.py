"""A Matching refresh that changes nothing writes nothing, and a burst of
triggers is coalesced across a short trailing delay (review 2026-11-29, M5)."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from bot.core.sheet_location import Link
from tests.test_contribution_table_requests import _cog
from tests.test_reconcile_whole_rows import _flat, _setup
from tests.conftest import make_hunt

RANGE = {"startRowIndex": 3, "endRowIndex": 6, "startColumnIndex": 0, "endColumnIndex": 4}
HEADER = [[], [], [], ["key", "Meta", "Answer", "Need"]]


def _desired(uri_two="https://x/2", need_two=2):
    return [["m:1", Link("One", "https://x/1"), "CAT", 0],
            ["m:2", Link("Two", uri_two), "", need_two]]


def _as_read(desired):
    """What values().get returns for rows the bot wrote: display text only,
    numbers as text, a blank number cell (0 is written as 0) as text too."""
    out = []
    for row in desired:
        cells = [c.text if isinstance(c, Link) else str(c) for c in row]
        out.append(cells)
    return out


def _run(cog, desired, skip=True):
    return asyncio.run(cog.reconcile_table(
        page_id=900, data_col_count=4, numeric_cols=(3,), desired_rows=desired,
        table_name="Meta Matching 900", whole_rows=True, skip_unchanged=skip))


def test_an_unchanged_table_sends_no_write_at_all():
    cog = _cog()
    sent, _ = _setup(cog, HEADER + _as_read(_desired()), RANGE)
    assert _run(cog, _desired()) is True      # cold: nothing known, so it writes
    assert sent
    sent.clear()
    assert _run(cog, _desired()) is True      # same rows, same cells: nothing to send
    assert sent == []


def test_only_the_changed_row_is_rewritten_and_the_table_is_not_resized():
    cog = _cog()
    sent, _ = _setup(cog, HEADER + _as_read(_desired()), RANGE)
    _run(cog, _desired())
    sent.clear()
    _run(cog, _desired(need_two=1))           # the sheet still shows need 2
    flat = _flat(sent)
    assert [next(iter(r)) for r in flat] == ["updateCells"]
    assert flat[0]["updateCells"]["range"]["startRowIndex"] == 5


def test_a_link_target_change_with_the_same_text_is_still_written():
    # values().get cannot see a link, so the last-written row decides.
    cog = _cog()
    sent, _ = _setup(cog, HEADER + _as_read(_desired()), RANGE)
    _run(cog, _desired())
    sent.clear()
    _run(cog, _desired(uri_two="https://x/new"))
    flat = _flat(sent)
    assert [next(iter(r)) for r in flat] == ["updateCells"]
    cell = flat[0]["updateCells"]["rows"][0]["values"][1]
    assert cell["textFormatRuns"][0]["format"]["link"]["uri"] == "https://x/new"


def test_a_cell_edited_by_hand_is_put_back():
    cog = _cog()
    sent, _ = _setup(cog, HEADER + _as_read(_desired()), RANGE)
    _run(cog, _desired())
    sent.clear()
    edited = _as_read(_desired())
    edited[0][2] = "typed over"
    sent2, _ = _setup(cog, HEADER + edited, RANGE)
    _run(cog, _desired())
    flat = _flat(sent2)
    assert [r["updateCells"]["range"]["startRowIndex"] for r in flat] == [4]


def test_without_skip_unchanged_every_row_is_rewritten():
    cog = _cog()
    sent, _ = _setup(cog, HEADER + _as_read(_desired()), RANGE)
    _run(cog, _desired())
    sent.clear()
    _run(cog, _desired(), skip=False)
    kinds = [next(iter(r)) for r in _flat(sent)]
    assert kinds == ["updateCells", "updateCells", "updateTable"]


# -- the service asks for the skip, except on !rebuild_matching -------------

def _svc(g):
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = g
    return PuzzleService(bot)


async def _refresh(**kw):
    hunt = make_hunt(matching_sheet_page_id=42, matching_metas_table_id=501,
                     matching_feeders_table_id=502)
    g = MagicMock()
    g.get_spreadsheet_id = MagicMock(return_value="SS")
    g.sheet_list = AsyncMock(return_value={"sheets": [{
        "properties": {"sheetId": 42, "title": "Meta Matching"},
        "tables": [{"tableId": "501", "name": "MatchingMetas"},
                   {"tableId": "502", "name": "MatchingFeeders"}]}]})
    g.write_matching_header_rows = AsyncMock()
    g.reconcile_table = AsyncMock(return_value=True)
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
            patch("bot.core.puzzle_service.TagGroupJsonDb") as groups, \
            patch("bot.core.puzzle_service.PuzzleJsonDb") as puzzles:
        hdb.get_by_attr.return_value = None
        puzzles.get_all_from_hunt.return_value = []
        groups.get_all.return_value = []
        await _svc(g).refresh_matching_tab(hunt, **kw)
    return [c.kwargs["skip_unchanged"] for c in g.reconcile_table.await_args_list]


async def test_an_ordinary_refresh_skips_unchanged_rows():
    assert await _refresh() == [True, True]


async def test_rebuild_matching_rewrites_every_row():
    assert await _refresh(rewrite_header_rows=True) == [False, False]


# -- coalescing: a trailing delay before the queued re-run ------------------

async def test_triggers_inside_the_trailing_delay_join_one_rerun():
    from bot.core.puzzle_service import PuzzleService
    svc = PuzzleService(MagicMock())
    svc.MATCHING_RERUN_DELAY = 0.2
    hunt = make_hunt()
    gate = asyncio.Event()
    calls = []

    async def fake(h, **kw):
        calls.append(h)
        if len(calls) == 1:
            await gate.wait()
        return []
    svc.refresh_matching_tab = fake
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        hdb.get_by_attr.return_value = None
        first = asyncio.create_task(svc.refresh_matching_tab_safe(hunt))
        await asyncio.sleep(0)                      # first run is waiting on the gate
        await svc.refresh_matching_tab_safe(hunt)   # queued behind it
        gate.set()
        await asyncio.sleep(0.05)                   # first run done, inside the delay
        await svc.refresh_matching_tab_safe(hunt)   # joins the queued re-run
        await first
    assert len(calls) == 2
