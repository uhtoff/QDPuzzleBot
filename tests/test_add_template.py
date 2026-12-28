"""Adding a puzzle template to a puzzle (user, 2026-12-28; spec
2026-12-28-puzzle-templates-design.md): the rules, the service, `!add_template`
and the dashboard's routes."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httplib2
import pytest
from googleapiclient.errors import HttpError

from bot.cogs.puzzles import Puzzles
from bot.core import register_tabs, sheet_ops, sheet_templates
from bot.core.sheet_templates import Template, matching, offered
from tests.conftest import (
    make_cog, make_ctx, make_hunt, make_hunt_ctx, make_puzzle, make_web_app, start_patches, stop_patches,
)
from tests.test_register_tab import MAIN, OWN, PLUM, SOLVED, World, _tab

BOOK = "TEMPLATES"
CROSS, NUMBERED, BAND7, BAND9 = (
    Template("0", "Basic Crossword"), Template("5", "1-2-3 Crossword"),
    Template("7", "Marching Band 7x7"), Template("9", "Marching Band 9x9"))
ALL = [CROSS, NUMBERED, BAND7, BAND9]


def _google_says_no():
    return HttpError(httplib2.Response({"status": 500}), b"{}")


# -------------------------------------------------------------------- rules

def test_the_visible_tabs_are_offered_in_tab_order():
    sheets = [{"properties": {"sheetId": 7, "title": "Wordle", "index": 2}},
              {"properties": {"sheetId": 3, "title": "Example", "index": 1, "hidden": True}},
              {"properties": {"title": "Basic Crossword ", "index": 0}}]     # Google leaves out a 0 id
    assert offered(sheets) == [Template("0", "Basic Crossword"), Template("7", "Wordle")]


@pytest.mark.parametrize("wanted, expected", [
    ("basic  CROSSWORD", [CROSS]),
    ("crossword", [CROSS, NUMBERED]),
    ("9x9", [BAND9]),
    ("sudoku", []),
    ("", []),
])
def test_matching_names(wanted, expected):
    assert matching(ALL, wanted) == expected


def test_an_exact_name_wins_over_names_that_contain_it():
    grid = Template("1", "Grid")
    assert matching([Template("2", "Hex Grid"), grid], "grid") == [grid]


# ------------------------------------------------------------------ service

@pytest.fixture
def world():
    with World() as w:
        w.books[BOOK] = [_tab(0, "Basic Crossword", hidden=True), _tab(50, "Acrostic")]
        with patch("bot.core.puzzle_service.config", SimpleNamespace(template_spreadsheet=BOOK)) as cfg:
            w.config = cfg
            yield w


async def _add(world, puzzle, template="50"):
    return await sheet_ops.add_template(
        world.svc, "GUILD", world.hunt, puzzle.id, template, added_by="Ada")


@pytest.mark.parametrize("who, home", [("stew", MAIN), ("plum", PLUM), ("lone", OWN)])
async def test_the_copy_goes_beside_the_puzzles_own_tab(world, who, home):
    puzzle = getattr(world, who)
    sheet = await _add(world, puzzle)
    assert world.calls[0] == ("copy", 50, BOOK, home, 5)       # its tab is at index 4
    assert world.kinds() == ["copy", "commit"]                 # nothing written to its cells
    world.gsheet.get_puzzle_sheet_index.assert_awaited_once_with(puzzle, home)
    assert (sheet.puzzle_name, sheet.tab_title, sheet.google_page_id) == (
        "Acrostic", f"Acrostic ({puzzle.name})", "777")
    assert (sheet.puzzle_id, sheet.google_sheet_id) == (puzzle.id, puzzle.google_sheet_id or "")
    # So it follows a rename, and the tab poller leaves its name alone.
    assert register_tabs.is_registered(sheet.solver_tab, sheet.tab_title, sheet.puzzle_name)
    assert puzzle.additional_sheets == [sheet]
    channel, name, url, by = world.svc._announce_sheet.await_args.args
    assert (channel, name, by) == (puzzle.channel_id, "Acrostic", "Ada")
    assert home in url and url.endswith("gid=777")
    world.svc.notifier.refresh_info.assert_awaited_once_with("GUILD", world.hunt, puzzle)


async def test_an_unsolved_puzzle_on_the_solved_spreadsheet_gets_it_there(world):
    world.done.solved = False           # a mini carried there with its solved parent
    sheet = await _add(world, world.done)
    assert world.calls[0][3] == SOLVED and sheet.on_solved_sheet is True


async def test_a_second_copy_keeps_the_title_google_was_given(world):
    world.gsheet.get_page_name_by_id = AsyncMock(return_value="Acrostic (Stew) 2")
    assert (await _add(world, world.stew)).tab_title == "Acrostic (Stew) 2"


@pytest.mark.parametrize("break_it, slug", [
    (lambda w: setattr(w.stew, "solved", True), "solved_no_sheets"),
    (lambda w: setattr(w.stew, "google_page_id", None), "puzzle_has_no_sheet"),
    (lambda w: setattr(w.config, "template_spreadsheet", None), "no_templates"),
    (lambda w: w.books.update({BOOK: [_tab(50, "Acrostic", hidden=True)]}), "template_not_found"),
    (lambda w: setattr(w.svc.bot.get_cog, "return_value", None), "gsheet_unavailable"),
    (lambda w: w.puzzles.remove(w.stew), "puzzle_not_found"),
    (lambda w: setattr(w.stew, "hunt_id", 999), "puzzle_not_found"),
])
async def test_refusals_copy_nothing_and_have_a_sentence(world, break_it, slug):
    from bot.core.refusals import TEMPLATE_REFUSALS
    break_it(world)
    with pytest.raises(RuntimeError, match=f"^{slug}$"):
        await _add(world, world.stew)
    assert world.calls == [] and slug in TEMPLATE_REFUSALS


async def test_google_refusing_the_copy_is_a_refusal(world):
    world.gsheet.copy_tab = AsyncMock(side_effect=_google_says_no())
    with pytest.raises(RuntimeError, match="^template_failed$"):
        await _add(world, world.stew)
    assert world.calls == [] and world.stew.additional_sheets == []


async def test_a_copy_that_cannot_be_recorded_is_removed(world):
    world.sheets_db.commit.side_effect = ValueError("database gone")
    with pytest.raises(ValueError):
        await _add(world, world.stew)
    assert ("remove_copy", 777, MAIN, 50) in world.calls
    assert world.stew.additional_sheets == []
    world.svc._announce_sheet.assert_not_awaited()


async def test_a_pin_that_cannot_be_refreshed_does_not_undo_it(world):
    world.svc.notifier.refresh_info.side_effect = ValueError("discord")
    assert (await _add(world, world.stew)).puzzle_name == "Acrostic"


async def test_the_list_is_read_once_until_it_is_old(world):
    clock = MagicMock(return_value=1000.0)
    with patch("bot.core.puzzle_service.time.monotonic", clock):
        assert await world.svc.list_templates() == [Template("50", "Acrostic")]
        world.books[BOOK].append(_tab(51, "Wordle"))
        assert len(await world.svc.list_templates()) == 1
        clock.return_value += sheet_templates.CACHE_SECONDS + 1
        assert len(await world.svc.list_templates()) == 2


async def test_a_failed_read_is_not_remembered(world):
    book = world.books.pop(BOOK)
    with pytest.raises(RuntimeError):
        await world.svc.list_templates()
    world.books[BOOK] = book
    assert await world.svc.list_templates() == [Template("50", "Acrostic")]


# ------------------------------------------------------------------ Discord

async def _run(name="", *, templates=ALL, puzzle=True, solved=False, click=None, result=None):
    pz = make_puzzle(id=5, name="Stew", channel_id=111, solved=solved) if puzzle else None
    cog = make_cog(puzzle=pz, hunt=make_hunt(id=10))
    cog.service.list_templates = AsyncMock(
        side_effect=templates if isinstance(templates, Exception) else None, return_value=templates)
    ctx = make_ctx(channel_id=111)
    ctx.author.display_name = "Ada"
    ctx.send = AsyncMock()
    views = []

    class View:
        def __init__(self, author_id, choices, *, timeout):
            self.choices, self.value = choices, click
            views.append(self)

        async def wait(self):
            return None
    add = AsyncMock(side_effect=result)
    with patch("bot.cogs.puzzles.sheet_ops.add_template", add), \
            patch("bot.cogs.puzzles.ChoiceView", View):
        await Puzzles.add_template.callback(cog, ctx, name=name)
    return SimpleNamespace(said=[c.args[0] for c in ctx.send.await_args_list],
                           added=[c.args[3:5] for c in add.await_args_list],
                           labels=[label for v in views for _, label, _ in v.choices])


async def test_a_name_that_fits_one_template_adds_it_without_asking():
    r = await _run('"9x9"')
    assert r.added == [(5, "9")] and r.said == [] and r.labels == []    # the service announces it


async def test_a_name_that_fits_several_asks_between_those():
    r = await _run("crossword", click="1")
    assert r.labels == ["Basic Crossword", "1-2-3 Crossword", "Cancel"]
    assert r.added == [(5, "5")]


@pytest.mark.parametrize("name", ["", "sudoku"])
async def test_no_name_or_an_unknown_one_offers_them_all(name):
    r = await _run(name, click="2")
    assert len(r.labels) == 5 and name in r.said[0]
    assert r.added == [(5, "7")]


@pytest.mark.parametrize("click", [None, "cancel"])
async def test_cancel_or_silence_adds_nothing(click):
    r = await _run(click=click)
    assert r.added == [] and "Cancelled" in r.said[-1]


async def test_a_long_list_fits_the_message_and_says_what_is_left():
    r = await _run(templates=[Template(str(i), f"{i} " + "x" * 95) for i in range(30)], click="19")
    assert len(r.labels) == 21 and max(map(len, r.labels)) <= 80
    assert "10 more" in r.said[0] and r.added == [(5, "19")]


async def test_what_the_command_refuses():
    r = await _run(puzzle=False)
    assert "puzzle's channel" in r.said[0]
    r = await _run(solved=True)
    assert "solved puzzle" in r.said[0] and r.labels == []
    r = await _run(templates=[])
    assert "no templates" in r.said[0]
    r = await _run(templates=RuntimeError("gsheet_unavailable"))
    assert "isn't available" in r.said[0]
    r = await _run("9x9", result=RuntimeError("template_failed"))
    assert "Google Sheets refused" in r.said[0]


# ---------------------------------------------------------------------- web

@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.list_templates = AsyncMock(return_value=ALL)
    cog.service.add_sheet = AsyncMock()
    cog.web_refresh_info = AsyncMock()
    sheet = SimpleNamespace(id=8, puzzle_name="Acrostic", google_page_id="777",
                            google_sheet_id="", on_solved_sheet=False)
    add, audit, hdb = AsyncMock(return_value=sheet), AsyncMock(), MagicMock()
    hdb.get_by_attr.return_value = make_hunt(id=10)
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(make_hunt_ctx(), None))),
        patch("bot.web.actions._audit", audit),
        patch("bot.web.actions.sheet_ops.add_template", add),
        patch("bot.store.HuntJsonDb", hdb),
    ]
    app = make_web_app("actions", cog=cog)
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), add=add, audit=audit, cog=cog)
    finally:
        stop_patches(patches)


async def test_web_lists_the_templates_in_order(web):
    body = await (await web.client.get("/api/sheet-templates")).get_json()
    assert body == {"templates": [{"id": t.page_id, "name": t.title} for t in ALL]}


async def test_web_says_when_the_list_cannot_be_read(web):
    for failure in (RuntimeError("gsheet_unavailable"), _google_says_no()):
        web.cog.service.list_templates.side_effect = failure
        res = await web.client.get("/api/sheet-templates")
        assert res.status_code == 503 and (await res.get_json())["error"] == "gsheet_unavailable"


async def test_web_adds_a_template_and_not_a_blank_sheet(web):
    res = await web.client.post("/api/puzzles/5/sheets", json={"template": "50"})
    assert res.status_code == 200
    assert web.add.await_args.args[3:] == (5, "50")
    body = await res.get_json()
    assert (body["sheet"]["name"], body["sheet"]["page_id"]) == ("Acrostic", "777")
    web.cog.service.add_sheet.assert_not_awaited()
    web.audit.assert_awaited_once()


async def test_web_passes_a_refusal_on_and_writes_no_audit(web):
    web.add.side_effect = RuntimeError("template_not_found")
    res = await web.client.post("/api/puzzles/5/sheets", json={"template": "50"})
    assert res.status_code == 409 and (await res.get_json())["error"] == "template_not_found"
    web.audit.assert_not_awaited()


@pytest.mark.parametrize("template", [50, "", "x", None, ["50"]])
async def test_web_refuses_a_malformed_template(web, template):
    res = await web.client.post("/api/puzzles/5/sheets", json={"template": template})
    assert res.status_code == 400
    web.add.assert_not_awaited()
    web.cog.service.add_sheet.assert_not_awaited()
