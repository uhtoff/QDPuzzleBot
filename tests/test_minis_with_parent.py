"""A puzzle and its minis stay together (user, 2026-12-20), in a tabs hunt as in a
files hunt's one file.

- Solving or unsolving a MINI writes on its tab where it is: it does not cross to
  the solved spreadsheet on its own.
- The PARENT's solve or unsolve carries every mini's tab to the parent's side
  (PuzzleService.sync_minis_side): the rule is the state, not the event.
- A mini's tab is made beside its parent, after the parent's own extras (its
  matching tab sits directly after the main tab).

Parent Soup Test (id 1); minis Split Pea (11, page 511) and Oxtail (12, page 512).
Spreadsheets "LIVE" and "SOLVED".
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from bot.cogs.puzzles_gsheet import GoogleSheets
from bot.core import locks
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_hunt, make_puzzle


# --- the sheet layer ---------------------------------------------------------

def _cog(solved="SOLVED"):
    cog = GoogleSheets.__new__(GoogleSheets)
    cog.get_spreadsheet_id = lambda: "LIVE"
    cog.get_solved_sheet_id = lambda: solved
    cog.spreadsheet_of = lambda o: "SOLVED" if (o.on_solved_sheet and solved) else "LIVE"
    return cog


def _batches(cog):
    sent = []

    async def batch(body, spreadsheet_id=None, **kw):
        sent.append((spreadsheet_id, body["requests"]))
    cog.batch_update = batch
    return sent


def _mini(id=11, page="511", on_solved=False, extras=()):
    m = make_puzzle(id=id, name="Split Pea" if id == 11 else "Oxtail", mini_of=1)
    m.google_page_id = page
    m.on_solved_sheet = on_solved
    m.solution = "STEW"
    m.additional_sheets = list(extras)
    return m


def _extra(page, on_solved=False):
    return AdditionalSheetData(id=int(page), puzzle_id=11, puzzle_name="Notes",
                               google_page_id=page, on_solved_sheet=on_solved)


def _kinds(reqs):
    return [next(iter(r)) for r in reqs]


def test_a_solve_is_written_on_each_tab_in_the_spreadsheet_it_is_in_and_nothing_moves():
    cog = _cog()
    sent = _batches(cog)
    cog.sheet_list = AsyncMock(side_effect=AssertionError("no tab count is needed: nothing moves"))
    cog.move_puzzle_sheet = AsyncMock(side_effect=AssertionError("must not cross spreadsheets"))
    # The mini's tab is on the solved side (its parent is solved); one extra is still live.
    mini = _mini(on_solved=True, extras=[_extra("601", on_solved=False), _extra("602", on_solved=True)])
    asyncio.run(cog.mark_solved_in_place(mini))
    by_sheet = dict(sent)
    assert set(by_sheet) == {"SOLVED", "LIVE"}
    green = [r["updateSheetProperties"]["properties"] for reqs in by_sheet.values() for r in reqs
             if "updateSheetProperties" in r]
    assert all(p.get("tabColor") == {"green": 1} and "index" not in p for p in green)
    assert sorted(p["sheetId"] for p in green) == ["511", "601", "602"]
    live_pages = {r["updateSheetProperties"]["properties"]["sheetId"]
                  for r in by_sheet["LIVE"] if "updateSheetProperties" in r}
    assert live_pages == {"601"}
    # The answer is written on the mini's own tab.
    text = str(by_sheet["SOLVED"])
    assert "STEW" in text


def test_an_unsolve_clears_the_colour_in_place_and_nothing_moves():
    cog = _cog()
    sent = _batches(cog)
    cog.move_puzzle_sheet = AsyncMock(side_effect=AssertionError("must not cross spreadsheets"))
    asyncio.run(cog.mark_unsolved_in_place(_mini(on_solved=False)))
    assert [s for s, _ in sent] == ["LIVE"]
    props = [r["updateSheetProperties"] for r in sent[0][1] if "updateSheetProperties" in r]
    assert [(p["properties"]["sheetId"], p["fields"]) for p in props] == [("511", "tabColor")]
    assert "tabColor" not in props[0]["properties"] or props[0]["properties"]["tabColor"] is None


def test_moving_to_the_solved_side_takes_only_the_tabs_still_live_extras_first():
    cog = _cog()
    _batches(cog)
    moves = []

    async def move(to_solved, page, name):
        moves.append((to_solved, page, name))
        return int(page) + 1000
    cog.move_puzzle_sheet = move

    async def title(page, spreadsheet_id=None):
        assert spreadsheet_id == "LIVE"       # the title is read where the tab still is
        return {"511": "Split Pea (2)", "601": "Notes A"}[str(page)]
    cog.get_page_name_by_id = title
    here, there = _extra("601", on_solved=False), _extra("602", on_solved=True)
    mini = _mini(extras=[here, there])
    assert asyncio.run(cog.move_tabs_to_side(mini, True)) is True
    # The tab's own title is kept (it may carry a suffix); the extra already there stays.
    assert moves == [(True, "601", "Notes A"), (True, "511", "Split Pea (2)")]
    assert (mini.google_page_id, mini.on_solved_sheet) == (1511, True)
    assert (here.google_page_id, here.on_solved_sheet) == (1601, True)
    assert (there.google_page_id, there.on_solved_sheet) == ("602", True)


def test_moving_back_puts_the_tab_at_the_index_given_and_changes_nothing_else_on_it():
    cog = _cog()
    sent = _batches(cog)
    cog.move_puzzle_sheet = AsyncMock(side_effect=[701, 777])
    cog.get_page_name_by_id = AsyncMock(return_value="Split Pea")
    extra = _extra("912", on_solved=True)
    mini = _mini(page="911", on_solved=True, extras=[extra])
    assert asyncio.run(cog.move_tabs_to_side(mini, False, index=4)) is True
    assert [c.args[:2] for c in cog.move_puzzle_sheet.await_args_list] == [(False, "912"), (False, "911")]
    assert [c.args[1] for c in cog.get_page_name_by_id.await_args_list] == ["SOLVED", "SOLVED"]
    assert (mini.google_page_id, mini.on_solved_sheet) == (777, False)
    assert (extra.google_page_id, extra.on_solved_sheet) == (701, False)
    # The extra, then the main tab, each to the index: the main tab ends there
    # with its extra after it. Nothing else is written.
    moves = [{"updateSheetProperties": {"properties": {"sheetId": page, "index": 4},
                                        "fields": "index"}} for page in (701, 777)]
    assert sent == [("LIVE", moves)]


def test_an_extra_whose_tab_has_gone_does_not_keep_the_main_tab_from_following():
    cog = _cog()
    _batches(cog)

    async def move(to_solved, page, name):
        if page == "601":
            raise RuntimeError("404: no such sheet")
        return 1511
    cog.move_puzzle_sheet = move
    cog.get_page_name_by_id = AsyncMock(return_value="x")
    dead = _extra("601", on_solved=False)
    mini = _mini(extras=[dead])
    assert asyncio.run(cog.move_tabs_to_side(mini, True)) is True
    assert (mini.google_page_id, mini.on_solved_sheet) == (1511, True)
    assert (dead.google_page_id, dead.on_solved_sheet) == ("601", False)     # left as it was


def test_a_ready_minis_solve_is_written_one_column_right_and_its_tab_goes_to_the_index():
    cog = _cog()
    sent = _batches(cog)
    mini = _mini()
    mini.given_ready = True          # its header is shifted (given answers stage 5)
    mini.header_layout = "compact"
    asyncio.run(cog.mark_solved_in_place(mini, index=6))
    reqs = dict(sent)["LIVE"]
    cell = next(r for r in reqs if "updateCells" in r or "repeatCell" in r)
    rng = (cell.get("updateCells") or cell.get("repeatCell"))
    col = (rng.get("start") or rng.get("range"))
    assert (col.get("columnIndex", col.get("startColumnIndex"))) == 1
    assert {"updateSheetProperties": {"properties": {"sheetId": "511", "index": 6},
                                      "fields": "index"}} in reqs
    # Without an index nothing moves.
    sent.clear()
    asyncio.run(cog.mark_solved_in_place(mini))
    assert not any("index" in r.get("updateSheetProperties", {}).get("properties", {})
                   for r in dict(sent)["LIVE"])


def test_an_unsolve_clears_the_answer_from_the_header():
    cog = _cog()
    sent = _batches(cog)
    mini = _mini()
    mini.header_layout = "compact"
    mini.solution = None
    asyncio.run(cog.mark_unsolved_in_place(mini))
    text = str(dict(sent)["LIVE"])
    assert "Unsolved" in text and "STEW" not in text


def test_a_solved_mini_goes_to_the_end_of_its_parents_block():
    cog = _cog()
    parent = make_puzzle(id=1, name="Soup Test")
    parent.google_page_id = "500"
    parent.additional_sheets = [AdditionalSheetData(
        id=7, puzzle_id=1, puzzle_name="Matching", google_page_id="42", given_matching=True)]
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        _sheet(500, "Soup Test", 3), _sheet(42, "Matching (Soup Test)", 4),
        _sheet(511, "Split Pea", 5), _sheet(512, "Oxtail", 6), _sheet(900, "Next puzzle", 7)]})
    away = _mini(12, "512", on_solved=True)       # same id as a live tab, but on the other side
    assert asyncio.run(cog.mini_block_end_index(parent, [_mini(), away])) == 6
    assert asyncio.run(cog.mini_block_end_index(parent, [_mini(), _mini(12, "512")])) == 7
    cog.sheet_list = AsyncMock(return_value={"sheets": [_sheet(900, "Next puzzle", 0)]})
    assert asyncio.run(cog.mini_block_end_index(parent, [])) is None


def test_a_solvers_own_tab_in_the_file_does_not_push_minis_after_it():
    # Files hunt: main, m1, scratch (a solver's tab, recorded as the parent's extra).
    cog = _cog()
    cog.spreadsheet_of = lambda o: "FILE"
    parent = make_puzzle(id=1, name="Soup Test")
    parent.google_page_id = "500"
    parent.additional_sheets = [AdditionalSheetData(
        id=9, puzzle_id=1, puzzle_name="scratch", google_page_id="77", solver_tab=True)]
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        _sheet(500, "Soup Test", 0), _sheet(511, "Split Pea", 1), _sheet(77, "scratch", 2)]})
    assert asyncio.run(cog.mini_insert_index(parent, [_mini()])) == 2


# --- a new puzzle's tab never splits a block ----------------------------------

def _puzzle(id, page, *, target=False, solved=False, mini_of=None, on_solved=False, matching=None):
    p = make_puzzle(id=id, name=f"P{id}", mini_of=mini_of)
    p.google_page_id = page
    p.is_target = target
    p.solved = solved
    p.on_solved_sheet = on_solved
    p.additional_sheets = [] if matching is None else [AdditionalSheetData(
        id=id * 10, puzzle_id=id, puzzle_name="Matching", google_page_id=matching,
        given_matching=True)]
    return p


def test_a_new_puzzle_goes_after_the_last_puzzles_matching_tab_and_solved_minis():
    cog = _cog()
    cog.INITIAL_OFFSET = 1
    soup = _puzzle(1, "500", matching="42")
    solved_mini = _puzzle(11, "511", mini_of=1, solved=True)       # stays in the block
    carried = _puzzle(13, "513", mini_of=2, on_solved=True)        # another parent's, on the solved side
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        _sheet(500, "Soup Test", 3), _sheet(42, "Matching", 4), _sheet(511, "Split Pea", 5),
        _sheet(513, "some live tab with that id", 6)]})
    assert asyncio.run(cog.compute_insert_index(False, [soup, solved_mini, carried])) == 6


def test_a_new_target_goes_after_a_target_parents_minis_which_are_in_its_zone():
    cog = _cog()
    cog.INITIAL_OFFSET = 1
    meta = _puzzle(1, "500", target=True, matching="42")
    mini = _puzzle(11, "511", mini_of=1)
    feeder = _puzzle(5, "600")
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        _sheet(500, "Meta", 1), _sheet(42, "Matching", 2), _sheet(511, "Mini", 3),
        _sheet(600, "Feeder", 4)]})
    puzzles = [meta, mini, feeder]
    assert asyncio.run(cog.compute_insert_index(True, puzzles)) == 4     # not 2, between them
    assert asyncio.run(cog.compute_insert_index(False, puzzles)) == 5
    # A solved puzzle that is not a mini anchors nothing, as before.
    feeder.solved = True
    assert asyncio.run(cog.compute_insert_index(False, puzzles)) == 4


def test_nothing_moves_when_already_on_that_side_or_with_no_solved_spreadsheet():
    cog = _cog()
    cog.move_puzzle_sheet = AsyncMock(side_effect=AssertionError("nothing to move"))
    assert asyncio.run(cog.move_tabs_to_side(_mini(on_solved=True), True)) is False
    cog = _cog(solved="")
    cog.move_puzzle_sheet = AsyncMock(side_effect=AssertionError("no solved spreadsheet"))
    mini = _mini()
    assert asyncio.run(cog.move_tabs_to_side(mini, True)) is False
    assert mini.on_solved_sheet is False


def _sheet(page, title, index):
    return {"properties": {"sheetId": page, "title": title, "index": index}}


def test_a_mini_goes_after_the_parents_matching_tab_not_between_it_and_the_parent():
    cog = _cog()
    parent = make_puzzle(id=1, name="Soup Test")
    parent.google_page_id = "500"
    matching = AdditionalSheetData(id=7, puzzle_id=1, puzzle_name="Matching",
                                   google_page_id="42", given_matching=True)
    elsewhere = AdditionalSheetData(id=8, puzzle_id=1, puzzle_name="Old", google_page_id="43",
                                    on_solved_sheet=True)
    parent.additional_sheets = [matching, elsewhere]
    # Another puzzle's tab follows; page 43 here is some other tab of the LIVE
    # spreadsheet that merely shares an id with the parent's extra on the solved one.
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        _sheet(500, "Soup Test", 3), _sheet(42, "Matching (Soup Test)", 4),
        _sheet(900, "Next puzzle", 5), _sheet(43, "Unrelated", 6)]})
    assert asyncio.run(cog.mini_insert_index(parent, [])) == 5
    # With one unsolved mini already there, the next goes after it.
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        _sheet(500, "Soup Test", 3), _sheet(42, "Matching (Soup Test)", 4),
        _sheet(511, "Split Pea", 5), _sheet(900, "Next puzzle", 6)]})
    assert asyncio.run(cog.mini_insert_index(parent, [_mini()])) == 6


# --- the service -------------------------------------------------------------

class World:
    def __init__(self, *, parent_on_solved, minis_on_solved=(False, False), files=False):
        self.hunt = make_hunt()
        if files:
            self.hunt.sheet_mode = "files"
        self.parent = make_puzzle(id=1, name="Soup Test")
        self.parent.google_page_id = "500"
        self.parent.on_solved_sheet = parent_on_solved
        self.minis = [_mini(11, "511", minis_on_solved[0]), _mini(12, "512", minis_on_solved[1])]
        if files:
            # As a real files hunt is: the parent has a file and its minis are
            # tabs in it. (Stage 2, 2026-12-24: what is left alone is decided
            # from where each mini's tab is, not from the hunt's mode.)
            for p in (self.parent, *self.minis):
                p.google_sheet_id = "SOUPFILE"
        self.commits = []

    def db(self):
        import copy
        by_id = {1: self.parent, 11: self.minis[0], 12: self.minis[1]}
        pdb = MagicMock()
        pdb.get_by_attr.side_effect = lambda id: by_id.get(id)
        # The loop's copies are not the ones re-read under the lock: a move made
        # on a loop copy would never reach `commits`.
        pdb.get_minis.side_effect = lambda pid: (
            [copy.deepcopy(m) for m in self.minis] if pid == 1 else [])
        pdb.commit.side_effect = lambda p: self.commits.append(
            (p.id, p.google_page_id, p.on_solved_sheet))
        return pdb


def _gsheet():
    g = MagicMock()
    g.events = []

    async def move(mini, to_solved, index=None):
        g.events.append((mini.id, to_solved, index, locks._PUZZLE_LOCKS[mini.id].locked()))
        mini.google_page_id = f"moved-{mini.id}"
        mini.on_solved_sheet = to_solved
        return True
    g.move_tabs_to_side = AsyncMock(side_effect=move)
    g.mini_insert_index = AsyncMock(return_value=4)
    g.mini_block_end_index = AsyncMock(return_value=9)
    return g


async def _sync(world, g):
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = g
    svc = PuzzleService(bot)
    svc.notifier = MagicMock(board_changed=AsyncMock(), refresh_info=AsyncMock())
    svc.refresh_parent_rollup = AsyncMock()
    svc.refresh_header_links = AsyncMock(return_value=[])
    with patch("bot.core.puzzle_service.PuzzleJsonDb", world.db()), \
            patch("bot.core.puzzle_service.SheetsJsonDb"), \
            patch("bot.core.puzzle_service.voice._guild_for_hunt", return_value="GUILD"):
        moved = await svc.sync_minis_side(world.hunt, 1)
    return moved, svc


async def test_the_parent_solved_carries_every_mini_across_under_each_minis_own_lock():
    w = World(parent_on_solved=True)
    g = _gsheet()
    moved, svc = await _sync(w, g)
    assert g.events == [(11, True, None, True), (12, True, None, True)]
    assert w.commits == [(11, "moved-11", True), (12, "moved-12", True)]
    assert [m.id for m in moved] == [11, 12]
    assert not locks._PUZZLE_LOCKS[11].locked() and not locks._PUZZLE_LOCKS[12].locked()
    # The parent's roll-up links to the minis' tabs; the board and pins carry them.
    svc.refresh_parent_rollup.assert_awaited_once()
    svc.notifier.board_changed.assert_awaited_once()
    assert [c.args[2].id for c in svc.notifier.refresh_info.await_args_list] == [11, 12]
    # Their Feeds lines (the link to the parent's tab) are written again, on the
    # tabs as they are now.
    links = svc.refresh_header_links.await_args
    assert [m.id for m in links.args[1]] == [11, 12] and links.kwargs == {"reload": True}


async def test_the_parent_unsolved_brings_them_back_beside_it():
    w = World(parent_on_solved=False, minis_on_solved=(True, True))
    g = _gsheet()
    await _sync(w, g)
    assert [(e[0], e[1], e[2]) for e in g.events] == [(11, False, 4), (12, False, 4)]
    # The index is worked out beside the parent, from the minis already back.
    first = g.mini_insert_index.await_args_list[0].args
    assert first[0] is w.parent and first[1] == []
    assert [m.id for m in g.mini_insert_index.await_args_list[1].args[1]] == [11]


async def test_solved_minis_are_carried_last_and_land_at_the_end_of_the_block():
    w = World(parent_on_solved=False, minis_on_solved=(True, True))
    w.minis[0].solved = True            # Split Pea (11) solved, Oxtail (12) not
    g = _gsheet()
    await _sync(w, g)
    assert [(e[0], e[2]) for e in g.events] == [(12, 4), (11, 9)]
    assert [m.id for m in g.mini_block_end_index.await_args.args[1]] == [12]


async def test_a_mini_that_left_its_parent_or_lost_it_is_not_moved():
    w = World(parent_on_solved=True)
    w.minis[0].mini_of = 99             # re-read under the lock: no longer this parent's
    g = _gsheet()
    pdb = w.db()
    import copy
    stale = copy.deepcopy(w.minis[0])
    stale.mini_of = 1
    pdb.get_minis.side_effect = lambda pid: [stale, copy.deepcopy(w.minis[1])] if pid == 1 else []
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = g
    svc = PuzzleService(bot)
    svc.notifier = MagicMock(board_changed=AsyncMock(), refresh_info=AsyncMock())
    svc.refresh_parent_rollup = AsyncMock()
    svc.refresh_header_links = AsyncMock(return_value=[])
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb"), \
            patch("bot.core.puzzle_service.voice._guild_for_hunt", return_value="GUILD"):
        await svc.sync_minis_side(w.hunt, 1)
    assert [e[0] for e in g.events] == [12]


async def test_only_a_mini_on_the_wrong_side_moves_and_nothing_is_refreshed_when_none_does():
    # A mini that crossed on its own under the old rule, with the parent still live.
    w = World(parent_on_solved=False, minis_on_solved=(True, False))
    g = _gsheet()
    moved, svc = await _sync(w, g)
    assert [e[0] for e in g.events] == [11]
    assert w.commits == [(11, "moved-11", False)]
    w2 = World(parent_on_solved=True, minis_on_solved=(True, True))
    g2 = _gsheet()
    moved2, svc2 = await _sync(w2, g2)
    assert moved2 == [] and g2.events == [] and w2.commits == []
    svc2.refresh_parent_rollup.assert_not_awaited()
    svc2.notifier.board_changed.assert_not_awaited()


async def test_a_minis_extra_left_on_the_other_side_is_enough_to_move():
    w = World(parent_on_solved=True, minis_on_solved=(True, True))
    w.minis[0].additional_sheets = [_extra("601", on_solved=False)]
    g = _gsheet()
    await _sync(w, g)
    assert [e[0] for e in g.events] == [11]


async def test_a_mini_that_fails_is_still_saved_and_the_next_is_still_done():
    w = World(parent_on_solved=True)
    g = _gsheet()

    async def move(mini, to_solved, index=None):
        if mini.id == 11:
            mini.google_page_id = "half-moved"      # one tab landed before the error
            raise RuntimeError("Sheets 500")
        mini.on_solved_sheet = to_solved
        return True
    g.move_tabs_to_side = AsyncMock(side_effect=move)
    moved, _ = await _sync(w, g)
    assert w.commits == [(11, "half-moved", False), (12, "512", True)]
    # Was [12]: a mini whose tab changed id before the failure has new links too,
    # so it is refreshed with the rest (review, 2026-12-20).
    assert [m.id for m in moved] == [11, 12]


async def test_a_files_hunt_and_a_mini_with_no_tab_are_left_alone():
    w = World(parent_on_solved=True, files=True)
    g = _gsheet()
    assert (await _sync(w, g))[0] == []
    assert g.events == []
    w = World(parent_on_solved=True)
    w.minis[0].google_page_id = ""
    g = _gsheet()
    await _sync(w, g)
    assert [e[0] for e in g.events] == [12]


# --- solve and unsolve call the right placement -------------------------------

def _solve_service(g):
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = g
    svc = PuzzleService(bot)
    svc.notifier = MagicMock(board_changed=AsyncMock())
    svc.refresh_target = AsyncMock()
    svc.refresh_parent_rollup = AsyncMock()
    svc.schedule_minis_side = MagicMock()
    return svc


def _placement_cog():
    g = MagicMock()
    for name in ("move_puzzle_to_solved_sheet", "restore_puzzle_from_solved_sheet",
                 "mark_solved_in_place", "mark_unsolved_in_place", "update_solution"):
        setattr(g, name, AsyncMock())
    g.compute_insert_index = AsyncMock(return_value=0)
    g.mini_insert_index = AsyncMock(return_value=2)
    g.mini_block_end_index = AsyncMock(return_value=7)
    return g


async def test_a_minis_solve_puts_its_tab_at_the_end_of_the_block_and_its_unsolve_before_the_solved():
    hunt = make_hunt()
    parent = make_puzzle(id=1, name="Soup Test")
    parent.google_page_id = "500"
    sibling = _mini(12, "512")
    for solved, mark, index in ((True, "mark_solved_in_place", 7), (False, "mark_unsolved_in_place", 2)):
        g = _placement_cog()
        svc = _solve_service(g)
        mini = _mini()
        mini.solution = None
        mini.solved = not solved
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
                patch("bot.core.puzzle_service.TagGroupJsonDb"), \
                patch("bot.core.puzzle_service.SheetsJsonDb"):
            pdb.get_by_attr.return_value = parent
            pdb.get_minis.return_value = [mini, sibling]
            pdb.get_all_from_hunt.return_value = []
            if solved:
                await svc.solve(None, hunt, mini, "STEW")
            else:
                await svc._leave_solved(None, hunt, mini)
        getattr(g, mark).assert_awaited_once_with(mini, index=index)
    # A mini not yet beside its parent (the parent is on the other side) is
    # marked where it is, with no index: sync_minis_side places it.
    parent.on_solved_sheet = True
    g = _placement_cog()
    svc = _solve_service(g)
    mini = _mini()
    mini.solution = None
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.TagGroupJsonDb"), \
            patch("bot.core.puzzle_service.SheetsJsonDb"):
        pdb.get_by_attr.return_value = parent
        await svc.solve(None, hunt, mini, "STEW")
    g.mark_solved_in_place.assert_awaited_once_with(mini)


async def test_unsolving_the_parent_schedules_its_minis_found_by_its_hidden_group():
    g = _placement_cog()
    svc = _solve_service(g)
    parent = make_puzzle(id=1, name="Soup Test")
    parent.solved = True
    parent.is_minimeta = False          # a copy loaded before its first mini
    hunt = make_hunt()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb, \
            patch("bot.core.puzzle_service.SheetsJsonDb"):
        pdb.get_all_from_hunt.return_value = []
        gdb.get_minimeta_group.return_value = MagicMock(id=50)
        await svc._leave_solved(None, hunt, parent)
    g.restore_puzzle_from_solved_sheet.assert_awaited_once()
    svc.schedule_minis_side.assert_called_once_with(hunt, 1)


async def test_an_extra_sheet_added_to_a_mini_on_the_solved_side_is_recorded_there():
    g = MagicMock()
    g.create_additional_spreadsheet = AsyncMock(return_value="700")
    svc = _solve_service(g)
    for side in (True, False):
        mini = _mini(on_solved=side)
        mini.additional_sheets = []
        with patch("bot.core.puzzle_service.SheetsJsonDb"), \
                patch("bot.core.puzzle_service.PuzzleJsonDb"):
            sheet = await svc.add_sheet.__wrapped__(svc, make_hunt(), mini, "Notes") \
                if hasattr(svc.add_sheet, "__wrapped__") else await svc.add_sheet(make_hunt(), mini, "Notes")
        assert sheet.on_solved_sheet is side


async def test_solving_a_mini_in_a_tabs_hunt_marks_it_in_place_and_then_checks_its_side():
    g = _placement_cog()
    svc = _solve_service(g)
    mini = _mini()
    mini.solution = None
    hunt = make_hunt()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.TagGroupJsonDb"), \
            patch("bot.core.puzzle_service.SheetsJsonDb"):
        pdb.get_by_attr.return_value = make_puzzle(id=1, name="Soup Test")
        await svc.solve(None, hunt, mini, "STEW")
    g.mark_solved_in_place.assert_awaited_once_with(mini)
    g.move_puzzle_to_solved_sheet.assert_not_awaited()
    svc.schedule_minis_side.assert_called_once_with(hunt, 1)


async def test_solving_the_parent_writes_its_own_tabs_and_schedules_its_minis():
    # Since the solve delay (2026-12-24) the parent's tabs are written where they
    # are (defer_move=True) and cross 15 minutes later; the minis are scheduled
    # now (nothing to carry yet) and again after the crossing
    # (tests/test_solve_move_worker.py::test_after_a_move_the_minis_and_links_follow).
    g = _placement_cog()
    svc = _solve_service(g)
    parent = make_puzzle(id=1, name="Soup Test")
    parent.is_minimeta = True
    hunt = make_hunt()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
            patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb, \
            patch("bot.core.puzzle_service.SheetsJsonDb"):
        gdb.get_minimeta_group.return_value = None
        await svc.solve(None, hunt, parent, "PLUM")
    g.move_puzzle_to_solved_sheet.assert_awaited_once_with(parent, defer_move=True)
    g.mark_solved_in_place.assert_not_awaited()
    svc.schedule_minis_side.assert_called_once_with(hunt, 1)


async def test_a_puzzle_with_no_minis_schedules_nothing_and_a_files_hunt_mini_moves_as_before():
    g = _placement_cog()
    svc = _solve_service(g)
    plain = make_puzzle(id=5, name="Plain")
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
            patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb, \
            patch("bot.core.puzzle_service.SheetsJsonDb"):
        gdb.get_minimeta_group.return_value = None
        await svc.solve(None, make_hunt(), plain, "X")
    svc.schedule_minis_side.assert_not_called()

    g = _placement_cog()
    svc = _solve_service(g)
    files_hunt = make_hunt()
    files_hunt.sheet_mode = "files"
    mini = _mini()
    mini.solution = None
    mini.google_sheet_id = "PARENTFILE"
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.TagGroupJsonDb"), \
            patch("bot.core.puzzle_service.SheetsJsonDb"):
        pdb.get_by_attr.return_value = make_puzzle(id=1, name="Soup Test")
        await svc.solve(None, files_hunt, mini, "STEW")
    g.mark_solved_in_place.assert_not_awaited()
    g.move_puzzle_to_solved_sheet.assert_awaited_once()
    svc.schedule_minis_side.assert_not_called()


async def test_unsolving_a_mini_in_a_tabs_hunt_clears_it_in_place():
    g = _placement_cog()
    svc = _solve_service(g)
    mini = _mini()
    mini.solved = True
    hunt = make_hunt()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.TagGroupJsonDb"), \
            patch("bot.core.puzzle_service.SheetsJsonDb"):
        pdb.get_all_from_hunt.return_value = []
        pdb.get_by_attr.return_value = make_puzzle(id=1, name="Soup Test")
        await svc._leave_solved(None, hunt, mini)
    g.mark_unsolved_in_place.assert_awaited_once_with(mini)
    g.restore_puzzle_from_solved_sheet.assert_not_awaited()
    svc.schedule_minis_side.assert_called_once_with(hunt, 1)


# --- move_tabs_to_side for a move that is retried (the solve delay) ------------

async def test_each_tab_is_handed_to_on_landed_as_it_lands_and_the_move_is_repeatable():
    cog = _cog()
    _batches(cog)
    cog.get_page_name_by_id = AsyncMock(return_value="Notes")
    seen = []

    async def move(to_solved, page, name, **kw):
        seen.append(("move", page, kw))
        return {"912": "922", "511": "911"}[page]
    cog.move_puzzle_sheet = move
    extra = _extra("912")
    mini = _mini(extras=[extra])

    def landed(tab):
        seen.append(("landed", tab.google_page_id, bool(tab.on_solved_sheet)))

    assert await cog.move_tabs_to_side(mini, True, repeatable=True, on_landed=landed) is True

    assert seen == [
        ("move", "912", {"undo_copy_on_failure": True}), ("landed", "922", True),
        ("move", "511", {"undo_copy_on_failure": True}), ("landed", "911", True),
    ]


async def test_a_tab_that_landed_is_reported_before_a_later_one_fails():
    cog = _cog()
    _batches(cog)
    cog.get_page_name_by_id = AsyncMock(return_value="Notes")

    async def move(to_solved, page, name, **kw):
        if page == "511":
            raise RuntimeError("quota")
        return "922"
    cog.move_puzzle_sheet = move
    mini = _mini(extras=[_extra("912")])
    landed = []

    try:
        await cog.move_tabs_to_side(mini, True, repeatable=True, on_landed=landed.append)
    except RuntimeError:
        pass

    assert [t.google_page_id for t in landed] == ["922"]
