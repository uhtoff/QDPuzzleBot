"""`!register_sheet` and Manage -> Unregistered tabs: the two edges of
sheet_ops.register_tab (its rules: tests/test_register_tab.py)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.puzzles import Puzzles
from bot.core.register_tabs import FoundTab, Registered
from tests.conftest import (
    make_cog, make_ctx, make_hunt, make_hunt_ctx, make_puzzle, make_web_app, start_patches, stop_patches,
)

GRID = FoundTab("S1", "11", "Grid copy", "the hunt's spreadsheet", 5)
GRID2 = FoundTab("S2", "12", "grid copy", "Plum's file")
NOTES = FoundTab("S1", "13", "Notes", "the hunt's spreadsheet")


def _done(**kw):
    return Registered(SimpleNamespace(id=8, puzzle_name="Grid copy"), "https://s/8", **kw)


# ------------------------------------------------------------------ Discord

async def _run(name="", *, tabs=(GRID, GRID2, NOTES), unread=(), puzzle=True, click=None,
               result=None, channel=111):
    pz = make_puzzle(id=5, name="Stew", channel_id=111) if puzzle else None
    hunt = make_hunt(id=10, name="Carnival", channel_id=222)
    cog = make_cog(puzzle=pz, hunt=hunt)
    cog._pick_tab = lambda *a, **k: Puzzles._pick_tab(cog, *a, **k)
    cog.service.find_unregistered_tabs = AsyncMock(return_value=(list(tabs), list(unread)))
    ctx = make_ctx(channel_id=channel)
    ctx.author.display_name = "Russ"
    ctx.send = AsyncMock()
    views = []

    class View:
        def __init__(self, author_id, choices, *, timeout):
            self.choices, self.value = choices, click
            views.append(self)

        async def wait(self):
            return None
    register = AsyncMock(side_effect=result if isinstance(result, Exception) else None,
                         return_value=result or _done())
    with patch("bot.cogs.puzzles.sheet_ops.register_tab", register), \
            patch("bot.cogs.puzzles.ChoiceView", View):
        await Puzzles.register_sheet.callback(cog, ctx, name=name)
    picked = [c.args[3:6] for c in register.await_args_list]
    return SimpleNamespace(said=[c.args[0] for c in ctx.send.await_args_list], picked=picked,
                           labels=[label for v in views for _, label, _ in v.choices])


async def test_a_name_that_fits_one_tab_registers_it_without_asking():
    r = await _run('"NOTES"')
    assert r.picked == [(5, "S1", "13")]
    assert r.said == [] and r.labels == []        # the service announces it here


async def test_a_name_two_tabs_share_asks_between_those_two():
    r = await _run("Grid Copy", click="1")
    assert r.labels == ["Grid copy · the hunt's spreadsheet", "grid copy · Plum's file", "Cancel"]
    assert r.picked == [(5, "S2", "12")]


async def test_no_name_or_an_unknown_one_offers_them_all():
    for name in ("", "nothing like it"):
        r = await _run(name, click="2")
        assert len(r.labels) == 4 and r.picked == [(5, "S1", "13")]
        assert name in r.said[0]


@pytest.mark.parametrize("click", [None, "cancel"])
async def test_cancel_or_silence_registers_nothing(click):
    r = await _run(click=click)
    assert r.picked == [] and "Cancelled" in r.said[-1]


async def test_a_long_list_fits_the_message_and_says_what_is_left():
    many = [FoundTab("S1", str(i), f"{i} " + "x" * 90, "the hunt's spreadsheet") for i in range(30)]
    r = await _run(tabs=many, click="19")
    assert len(r.labels) == 21 and max(map(len, r.labels)) <= 80
    assert "10 more" in r.said[0] and r.picked == [(5, "S1", "19")]


async def test_outside_a_puzzle_it_is_the_hunts_and_says_so_when_run_elsewhere():
    r = await _run("Notes", puzzle=False, channel=333)
    assert r.picked == [(None, "S1", "13")]
    assert "https://s/8" in r.said[0]


async def test_nothing_found_names_what_could_not_be_read():
    r = await _run(tabs=(), unread=("Plum's file",))
    assert "no unregistered tabs" in r.said[0] and "Plum's file" in r.said[0]


async def test_a_refusal_is_a_sentence_and_a_left_over_copy_is_mentioned():
    r = await _run("Notes", result=RuntimeError("tab_being_edited"))
    assert "Someone is typing" in r.said[0]
    r = await _run("Notes", result=_done(moved=True, original_left=True))
    assert "delete it by hand" in r.said[0]


# ---------------------------------------------------------------------- web

@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.find_unregistered_tabs = AsyncMock(return_value=([GRID, NOTES], ["Plum's file"]))
    register, audit, gate = AsyncMock(return_value=_done(moved=True)), AsyncMock(), AsyncMock(return_value=None)
    hdb = MagicMock()
    hdb.get_by_attr.return_value = make_hunt(id=10)
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_by_uid", AsyncMock(return_value=(make_hunt_ctx(), None))),
        patch("bot.web.actions.require_organiser", gate),
        patch("bot.web.actions._audit", audit),
        patch("bot.web.actions.sheet_ops.register_tab", register),
        patch("bot.store.HuntJsonDb", hdb),
    ]
    app = make_web_app("actions", cog=cog)
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), register=register, audit=audit, gate=gate, cog=cog)
    finally:
        stop_patches(patches)


URL = "/api/hunts/U1/unregistered-tabs"


async def test_web_lists_the_tabs_with_the_puzzle_each_names(web):
    body = await (await web.client.get(URL)).get_json()
    assert [(t["title"], t["puzzle_id"], t["place"]) for t in body["tabs"]] == [
        ("Grid copy", 5, "the hunt's spreadsheet"), ("Notes", None, "the hunt's spreadsheet")]
    assert body["tabs"][0]["url"].endswith("/S1/edit#gid=11")
    assert body["unread"] == ["Plum's file"]


@pytest.mark.parametrize("puzzle_id", [5, None])
async def test_web_registers_one_tab_for_a_puzzle_or_the_hunt(web, puzzle_id):
    res = await web.client.post(URL, json={"spreadsheet_id": "S1", "page_id": "11", "puzzle_id": puzzle_id})
    assert res.status_code == 200
    assert web.register.await_args.args[3:] == (puzzle_id, "S1", "11")
    assert (await res.get_json())["moved"] is True
    web.audit.assert_awaited_once()


@pytest.mark.parametrize("body", [
    {"spreadsheet_id": "S1", "page_id": "11"},                          # nobody said "the hunt"
    {"spreadsheet_id": "S1", "page_id": "x", "puzzle_id": 5},
    {"spreadsheet_id": "S1", "page_id": "11", "puzzle_id": "5"},
    {"page_id": "11", "puzzle_id": 5},
])
async def test_web_refuses_a_malformed_request(web, body):
    assert (await web.client.post(URL, json=body)).status_code == 400
    web.register.assert_not_awaited()


async def test_web_passes_a_refusal_on_and_writes_no_audit(web):
    web.register.side_effect = RuntimeError("tab_not_found")
    res = await web.client.post(URL, json={"spreadsheet_id": "S1", "page_id": "11", "puzzle_id": 5})
    assert res.status_code == 409 and (await res.get_json())["error"] == "tab_not_found"
    web.audit.assert_not_awaited()


async def test_web_is_for_organisers(web):
    from quart import jsonify

    async def refuse(*a, **k):
        return jsonify({"error": "forbidden"}), 403
    web.gate.side_effect = refuse
    assert (await web.client.get(URL)).status_code == 403
    assert (await web.client.post(URL, json={})).status_code == 403
    web.cog.service.find_unregistered_tabs.assert_not_awaited()
