"""A hand-set puzzle URL reaches the same-named puzzle of the other teams in the
same multi-team hunt -- only where theirs is blank or still the bot's guess."""
import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

from bot.core.puzzle_service import PuzzleService
from bot.web import actions
from bot.utils.urls import guess_puzzle_url
from tests.conftest import make_hunt, make_puzzle, make_web_app, start_patches, stop_patches

REAL = "https://real.example/puzzles/tide-7"
OLD = "https://old.example/puzzles/tide-7"


def _hunt(hid, archived=False):
    return make_hunt(id=hid, url=f"https://h{hid}.example/", puzzle_prefix="p",
                     url_sep="-", archived=archived)


def _guess(hunt, name="Tide"):
    return guess_puzzle_url(hunt.url, hunt.puzzle_prefix, hunt.url_sep, name)


@asynccontextmanager
async def _noop_lock(_id):
    yield


class Env:
    """Hunts 1 (source), 2, 3 in one multi-team row; hunt 4 outside it."""

    def __init__(self, members=((1, 0), (2, 0), (3, 0)), sibling_urls=None):
        self.hunts = {h: _hunt(h) for h in (1, 2, 3, 4)}
        self.source = make_puzzle(id=10, name="Tide", hunt_id=1)
        self.source.url = REAL
        urls = sibling_urls or {}
        self.sib = {}
        for i, h in ((20, 2), (30, 3), (40, 4)):
            p = make_puzzle(id=i, name="Tide", hunt_id=h)
            p.url = urls.get(h, "")
            self.sib[h] = p
        self.mt = MagicMock()
        self.mt.for_hunt.return_value = {"multi_team_id": 5}
        self.mt.members.return_value = [{"hunt_id": h, "archived": a} for h, a in members]
        self.pdb = MagicMock()
        self.pdb.find_top_level_by_name.side_effect = lambda hid, name: self.sib.get(hid)
        self.pdb.get_by_attr.side_effect = lambda **kw: next(
            (p for p in [self.source, *self.sib.values()] if p.id == kw["id"]), None)
        self.hdb = MagicMock()
        self.hdb.get_by_attr.side_effect = lambda **kw: self.hunts.get(kw["id"])
        self.gsheet = MagicMock()
        self.gsheet.update_puzzle = AsyncMock()
        self.notifier = MagicMock()
        self.notifier.refresh_info = AsyncMock()
        self.notifier.board_changed = AsyncMock()
        bot = MagicMock()
        bot.get_cog.return_value = self.gsheet
        self.svc = PuzzleService(bot, notifier=self.notifier)
        self.guild = MagicMock()

    def run(self, **kw):
        patches = [
            patch("bot.core.puzzle_service.MultiTeamDb", self.mt),
            patch("bot.core.puzzle_service.PuzzleJsonDb", self.pdb),
            patch("bot.core.puzzle_service.HuntJsonDb", self.hdb),
            patch("bot.core.puzzle_service.puzzle_lock", _noop_lock),
            patch("bot.core.puzzle_service.voice._guild_for_hunt",
                  lambda bot, hunt: self.guild),
        ]
        start_patches(patches)
        self._patches = patches
        return self.svc.share_url_with_teams(self.source, **kw)

    def stop(self):
        stop_patches(self._patches)


async def _share(env, **kw):
    try:
        return await env.run(**kw)
    finally:
        env.stop()


async def test_share_fills_guess_sibling():
    env = Env(sibling_urls={2: "", 3: _guess(_hunt(3))})
    got = await _share(env)
    assert [(h.id, p.id) for h, p in got] == [(2, 20), (3, 30)]
    assert env.sib[2].url == REAL and env.sib[3].url == REAL
    assert env.pdb.commit.call_count == 2
    assert env.gsheet.update_puzzle.await_count == 2
    assert env.notifier.refresh_info.await_count == 2
    env.notifier.refresh_info.assert_any_await(env.guild, env.hunts[2], env.sib[2])
    assert [c.args[0].id for c in env.notifier.board_changed.await_args_list] == [2, 3]


async def test_share_uses_the_source_url_as_it_is_now():
    env = Env()
    stored = make_puzzle(id=10, name="Tide", hunt_id=1)
    stored.url = "https://newer.example/p"       # set again after the caller's copy
    env.pdb.get_by_attr.side_effect = lambda **kw: (
        stored if kw["id"] == 10 else env.sib[2] if kw["id"] == 20 else env.sib[3])
    await _share(env)
    assert env.sib[2].url == "https://newer.example/p"


async def test_share_never_overwrites_hand_set():
    env = Env(sibling_urls={2: "https://other.example/x", 3: ""})
    got = await _share(env)
    assert [p.id for _h, p in got] == [30]
    assert env.sib[2].url == "https://other.example/x"
    assert env.sib[3].url == REAL


async def test_share_never_replaces_a_set_link_even_a_copy():
    """Only blank or guessed links take a share. A link another team holds --
    even one copied from this team earlier -- is left alone, so one team's
    mistake can't overwrite another team's working link."""
    env = Env(sibling_urls={2: OLD, 3: ""})
    got = await _share(env)
    assert [p.id for _h, p in got] == [30]
    assert env.sib[2].url == OLD
    assert env.sib[3].url == REAL


async def test_share_guess_with_empty_url_sep_is_still_a_guess():
    env = Env(members=((1, 0), (2, 0)))
    env.hunts[2] = make_hunt(id=2, url="https://h2.example/", puzzle_prefix="p", url_sep="")
    env.sib[2].url = guess_puzzle_url("https://h2.example/", "p", "", "Tide Pool")
    env.sib[2].name = "Tide Pool"
    env.source.name = "Tide Pool"
    got = await _share(env)
    assert [p.id for _h, p in got] == [20]
    assert env.sib[2].url == REAL


async def test_share_source_deleted_is_a_quiet_noop():
    env = Env()
    env.pdb.get_by_attr.side_effect = lambda **kw: None     # the re-read finds nothing
    assert await _share(env) == []
    env.pdb.commit.assert_not_called()
    env.gsheet.update_puzzle.assert_not_awaited()


async def test_share_noop_when_source_is_guess():
    env = Env()
    env.source.url = _guess(env.hunts[1])
    assert await _share(env) == []
    env.pdb.commit.assert_not_called()
    env.pdb.find_top_level_by_name.assert_not_called()


async def test_share_noop_when_source_blank_or_not_multi_team():
    env = Env()
    env.source.url = ""
    assert await _share(env) == []
    env = Env()
    env.mt.for_hunt.return_value = None
    assert await _share(env) == []
    env.pdb.commit.assert_not_called()


async def test_share_skips_archived_and_non_members():
    env = Env(members=((1, 0), (2, 1), (3, 0)))
    got = await _share(env)
    assert [p.id for _h, p in got] == [30]
    asked = [c.args[0] for c in env.pdb.find_top_level_by_name.call_args_list]
    assert asked == [3]          # not 1 (own), 2 (archived), 4 (outside the row)
    assert env.sib[2].url == "" and env.sib[4].url == ""


async def test_share_one_sibling_failure_does_not_stop_others():
    env = Env()

    def lookup(hid, name):
        if hid == 2:
            raise RuntimeError("lookup failed before the commit")
        return env.sib.get(hid)

    env.pdb.find_top_level_by_name.side_effect = lookup
    got = await _share(env)
    assert [p.id for _h, p in got] == [30]
    assert env.sib[3].url == REAL
    assert env.sib[2].url == ""


async def test_share_noop_when_source_is_a_mini():
    env = Env()
    env.source.parent_puzzle_id = 99
    got = await _share(env)
    assert got == []
    assert env.sib[2].url == "" and env.sib[3].url == ""
    env.pdb.find_top_level_by_name.assert_not_called()


async def test_share_sheets_failure_still_refreshes_and_reports():
    env = Env()
    env.gsheet.update_puzzle.side_effect = [RuntimeError("sheets down"), None]
    got = await _share(env)
    assert [p.id for _h, p in got] == [20, 30]
    assert env.sib[2].url == REAL and env.sib[3].url == REAL
    assert env.notifier.refresh_info.await_count == 2
    assert env.notifier.board_changed.await_count == 2


async def test_share_skips_refresh_without_guild_but_still_writes():
    env = Env(members=((1, 0), (2, 0)))
    env.guild = None
    got = await _share(env)
    assert [p.id for _h, p in got] == [20]
    env.notifier.refresh_info.assert_not_awaited()
    env.gsheet.update_puzzle.assert_awaited_once()


async def test_share_rechecks_guess_inside_the_lock():
    env = Env(members=((1, 0), (2, 0)))
    # Someone hand-sets sibling 2's URL between the first look and the lock.
    fresh = make_puzzle(id=20, name="Tide", hunt_id=2)
    fresh.url = "https://hand.example/"
    env.pdb.get_by_attr.side_effect = lambda **kw: fresh
    got = await _share(env)
    assert got == []
    env.pdb.commit.assert_not_called()


async def test_web_route_shares_after_lock_released():
    order = []

    @asynccontextmanager
    async def lock(_id):
        order.append("enter")
        try:
            yield
        finally:
            order.append("exit")

    cog = MagicMock()
    cog.service.set_puzzle_url = AsyncMock()
    cog.web_refresh_info = AsyncMock()
    sib_hunt, sib = _hunt(2), make_puzzle(id=20, name="Tide", hunt_id=2)
    gate = asyncio.Event()

    async def share(_p):
        await gate.wait()           # the response must not wait for this
        order.append("share")
        return [(sib_hunt, sib)]
    cog.service.share_url_with_teams = AsyncMock(side_effect=share)
    app = make_web_app("actions", cog=cog)
    ctx = {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}
    audit = AsyncMock()
    pdb = MagicMock()
    before = make_puzzle(id=7)
    before.url = OLD
    pdb.get_by_attr.return_value = before
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._route_ctx",
              AsyncMock(return_value=(ctx, make_hunt(), cog, MagicMock(), None))),
        patch("bot.web.actions._visible_hunt_for_puzzle", MagicMock()),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.web.actions._audit_as", audit),
        patch("bot.web.actions.current_user", lambda: {"id": 1, "username": "t"}),
        patch("bot.web.actions.puzzle_lock", lock),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        resp = await app.test_client().post("/api/puzzles/7/link", json={"url": REAL})
        assert resp.status_code == 200
        assert order == ["enter", "exit"]       # replied before sharing finished
        gate.set()
        await asyncio.gather(*actions._SHARE_TASKS)
    finally:
        stop_patches(patches)
    assert order == ["enter", "exit", "share"]
    audit.assert_any_await({"id": 1, "username": "t"}, "link_shared", puzzle_id=20,
                           hunt_uid=sib_hunt.uid, detail="from puzzle 7")


async def _post_link(stored, body, sheet_ok=True, audit_mock=None):
    """POST the link route with the web_route patch set; returns (resp, json, cog)."""
    cog = MagicMock()
    cog.service.set_puzzle_url = AsyncMock(return_value=sheet_ok)
    cog.service.share_url_with_teams = AsyncMock(return_value=[])
    cog.service.push_puzzle_url_to_sheet = AsyncMock(return_value=True)
    cog.web_refresh_info = AsyncMock()
    app = make_web_app("actions", cog=cog)
    ctx = {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}
    pdb = MagicMock()
    puzzle = make_puzzle(id=7)
    puzzle.url = stored
    pdb.get_by_attr.return_value = puzzle
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._route_ctx",
              AsyncMock(return_value=(ctx, make_hunt(), cog, MagicMock(), None))),
        patch("bot.web.actions._visible_hunt_for_puzzle", MagicMock()),
        patch("bot.web.actions._audit", audit_mock or AsyncMock()),
        patch("bot.web.actions._audit_as", AsyncMock()),
        patch("bot.web.actions.current_user", lambda: {"id": 1, "username": "t"}),
        patch("bot.web.actions.puzzle_lock", _noop_lock),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        resp = await app.test_client().post("/api/puzzles/7/link", json=body)
        data = await resp.get_json()
        await asyncio.gather(*actions._SHARE_TASKS)
    finally:
        stop_patches(patches)
    return resp, data, cog


async def test_link_expected_url_mismatch_is_409():
    resp, data, cog = await _post_link(OLD, {"url": REAL, "expected_url": ""})
    assert resp.status_code == 409
    assert data == {"error": "url_changed", "current_url": OLD}
    cog.service.set_puzzle_url.assert_not_awaited()
    cog.service.share_url_with_teams.assert_not_awaited()


async def test_link_expected_url_mismatch_but_same_new_url_succeeds():
    resp, data, cog = await _post_link(REAL, {"url": REAL, "expected_url": ""})
    assert resp.status_code == 200
    assert data == {"ok": True}
    cog.service.set_puzzle_url.assert_not_awaited()
    cog.service.share_url_with_teams.assert_not_awaited()
    cog.service.push_puzzle_url_to_sheet.assert_awaited_once()   # repairs a stale cell


async def test_link_expected_url_match_writes():
    resp, _data, cog = await _post_link(OLD, {"url": REAL, "expected_url": OLD})
    assert resp.status_code == 200
    cog.service.set_puzzle_url.assert_awaited_once()
    assert cog.service.set_puzzle_url.await_args.args[-1] == REAL


async def test_link_sheet_failure_still_audits_refreshes_and_shares():
    audit = AsyncMock()
    resp, data, cog = await _post_link(OLD, {"url": REAL, "expected_url": OLD},
                                       sheet_ok=False, audit_mock=audit)
    assert resp.status_code == 200
    assert data == {"ok": True, "sheet_updated": False}
    audit.assert_awaited_once()
    cog.web_refresh_info.assert_awaited_once()
    cog.service.share_url_with_teams.assert_awaited_once()


async def test_bang_link_shares_after_unlock():
    from bot.cogs.puzzles import Puzzles
    cog = Puzzles(MagicMock())
    cog.service.set_puzzle_url = AsyncMock()
    cog.service.share_url_with_teams = AsyncMock()
    cog.send_state = AsyncMock()
    puzzle = make_puzzle(id=7)
    puzzle.url = OLD
    cog.get_puzzle = MagicMock(return_value=puzzle)
    cog.get_hunt = MagicMock(return_value=make_hunt(id=1))
    handed = []

    async def fake_after(fn):
        handed.append(fn)

    ctx = MagicMock()
    ctx.env = None
    ctx.message.id = 4242
    cog.environment[4242] = {"puzzle": puzzle}
    cog._refresh_environment = MagicMock()
    with patch("bot.cogs.puzzles.after_puzzle_unlock", fake_after):
        await Puzzles.link.callback(cog, ctx, url=REAL)
    cog.service.share_url_with_teams.assert_not_awaited()   # only handed over
    assert len(handed) == 1
    await handed[0]()
    cog.service.share_url_with_teams.assert_awaited_once_with(puzzle)


# --- pull: a new puzzle takes another team's hand-set URL ---------------------

async def _create(env, name="Tide", hunt_url="https://h1.example/"):
    from tests.test_create_service import _service_with_sheets, _svc_hunt
    from tests.conftest import make_round
    svc, _gsheet = _service_with_sheets()
    hunt = _svc_hunt()
    hunt.id = 1
    hunt.url = hunt_url
    hunt.puzzle_prefix = "p"
    hunt.url_sep = "-"
    guild = MagicMock()
    guild.channels = []
    guild.categories = [MagicMock(id=999)]
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    patches = [
        patch("bot.core.puzzle_service.MultiTeamDb", env.mt),
        patch("bot.core.puzzle_service.HuntJsonDb", env.hdb),
        patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
              AsyncMock(return_value=MagicMock(id=999, channels=[]))),
        patch("bot.core.puzzle_service.get_or_create_channel",
              AsyncMock(return_value=(MagicMock(id=222, mention="<#222>", name="newpuz"), True))),
    ]
    start_patches(patches)
    try:
        with patch("bot.core.puzzle_service.PuzzleJsonDb", env.pdb):
            env.pdb.commit.side_effect = lambda p: setattr(p, "id", 99)
            await svc.create_puzzle(guild, hunt, make_round(id=5, category_id=999),
                                    name, is_meta=False, notifier=notifier)
    finally:
        stop_patches(patches)
    return env.pdb.commit.call_args_list[0].args[0]


async def test_create_uses_other_teams_hand_set_url():
    env = Env(sibling_urls={2: REAL})
    assert (await _create(env)).url == REAL


async def test_create_uses_shared_url_even_when_hunt_url_blank():
    env = Env(sibling_urls={2: REAL})
    assert (await _create(env, hunt_url="")).url == REAL


async def test_create_ignores_other_teams_guess():
    env = Env(sibling_urls={2: _guess(_hunt(2)), 3: ""})
    created = await _create(env)
    assert created.url == _guess(_hunt(1))


async def test_create_picks_lowest_hunt_id_hand_set():
    env = Env(members=((3, 0), (2, 0), (1, 0)),
              sibling_urls={2: REAL, 3: "https://other.example/x"})
    assert (await _create(env)).url == REAL


async def test_create_skips_archived_member():
    env = Env(members=((1, 0), (2, 1), (3, 0)),
              sibling_urls={2: REAL, 3: "https://other.example/x"})
    assert (await _create(env)).url == "https://other.example/x"


async def test_create_without_multi_team_uses_guess():
    env = Env(sibling_urls={2: REAL})
    env.mt.for_hunt.return_value = None
    created = await _create(env)
    assert created.url == _guess(_hunt(1))
    env.pdb.find_top_level_by_name.assert_not_called()


async def test_create_survives_shared_lookup_failure():
    env = Env(sibling_urls={2: REAL})
    env.mt.for_hunt.side_effect = RuntimeError("db down")
    assert (await _create(env)).url == _guess(_hunt(1))


async def test_link_already_set_repushes_sheet_only():
    audit = AsyncMock()
    resp, data, cog = await _post_link(REAL, {"url": REAL, "expected_url": OLD}, audit_mock=audit)
    assert resp.status_code == 200 and data == {"ok": True}
    cog.service.push_puzzle_url_to_sheet.assert_awaited_once()
    audit.assert_not_awaited()
    cog.service.share_url_with_teams.assert_not_awaited()
    cog.web_refresh_info.assert_not_awaited()


# --- move: "Make this its page" on an address another puzzle holds ------------

async def _post_move(stored, other_url, body, other_hunt=10, other_id=8, audit_mock=None,
                     extra=None, set_url=None):
    """POST the link route for puzzle 7 with puzzle *other_id* holding *other_url*;
    *extra* maps more puzzle ids to (url, hunt_id)."""
    cog = MagicMock()
    cog.service.set_puzzle_url = set_url or AsyncMock(return_value=True)
    cog.service.share_url_with_teams = AsyncMock(return_value=[])
    cog.service.push_puzzle_url_to_sheet = AsyncMock(return_value=True)
    cog.web_refresh_info = AsyncMock()
    app = make_web_app("actions", cog=cog)
    ctx = {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}
    chosen = make_puzzle(id=7, hunt_id=10)
    chosen.url = stored
    other = make_puzzle(id=other_id, name="Flight Risk", hunt_id=other_hunt)
    other.url = other_url
    pdb = MagicMock()
    rows = {7: chosen, other_id: other}
    for pid, (purl, phunt) in (extra or {}).items():
        rows[pid] = make_puzzle(id=pid, name=f"P{pid}", hunt_id=phunt)
        rows[pid].url = purl
    pdb.get_by_attr.side_effect = lambda **kw: rows.get(kw["id"])
    locked = []

    @asynccontextmanager
    async def _many(ids):
        locked.append(sorted(ids))
        yield

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._route_ctx",
              AsyncMock(return_value=(ctx, make_hunt(), cog, MagicMock(), None))),
        patch("bot.web.actions._visible_hunt_for_puzzle", MagicMock()),
        patch("bot.web.actions._audit", audit_mock or AsyncMock()),
        patch("bot.web.actions._audit_as", AsyncMock()),
        patch("bot.web.actions.current_user", lambda: {"id": 1, "username": "t"}),
        patch("bot.web.actions.puzzle_lock", _noop_lock),
        patch("bot.web.actions.puzzles_lock", _many),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        resp = await app.test_client().post("/api/puzzles/7/link", json=body)
        data = await resp.get_json()
        await asyncio.gather(*actions._SHARE_TASKS)
    finally:
        stop_patches(patches)
    return resp, data, cog, chosen, other, locked


def _move_body(**kw):
    return {"url": REAL, "expected_url": OLD, "clear_puzzle_ids": [8], "confirm_move": True, **kw}


def _set_calls(cog):
    return [(c.args[2].id, c.args[3]) for c in cog.service.set_puzzle_url.await_args_list]


async def test_move_sets_chosen_and_clears_other():
    audit = AsyncMock()
    resp, data, cog, chosen, other, locked = await _post_move(
        OLD, REAL, _move_body(), audit_mock=audit)
    assert resp.status_code == 200 and data == {"ok": True}
    assert _set_calls(cog) == [(7, REAL), (8, "")]
    assert locked == [[7, 8]]
    audit.assert_any_await("link", puzzle_id=7, hunt_uid="U1")
    audit.assert_any_await("link_cleared", puzzle_id=8, hunt_uid="U1",
                           detail="moved to puzzle 7")
    refreshed = [c.args[2].id for c in cog.web_refresh_info.await_args_list]
    assert sorted(refreshed) == [7, 8]
    # Only the moved link shares; the clear never reaches other teams.
    cog.service.share_url_with_teams.assert_awaited_once_with(chosen)


async def test_move_tolerates_surrounding_whitespace_on_stored_url():
    resp, _data, cog, *_ = await _post_move(OLD, f"  {REAL} ", _move_body())
    assert resp.status_code == 200
    assert _set_calls(cog) == [(7, REAL), (8, "")]


async def test_move_without_confirmation_is_409_and_changes_nothing():
    for flag in (None, False, "yes"):
        body = _move_body()
        if flag is None:
            del body["confirm_move"]
        else:
            body["confirm_move"] = flag
        resp, data, cog, *_ = await _post_move(OLD, REAL, body)
        assert resp.status_code == 409, flag
        assert data["error"] == "move_not_confirmed"
        cog.service.set_puzzle_url.assert_not_awaited()
        cog.service.share_url_with_teams.assert_not_awaited()


async def test_move_other_in_another_hunt_is_409_and_reveals_nothing_of_it():
    # Puzzle ids are global: the reply must not hand back a link from a hunt the caller may not see.
    resp, data, cog, *_ = await _post_move(OLD, REAL, _move_body(), other_hunt=11)
    assert resp.status_code == 409
    assert data == {"error": "move_changed", "puzzle_id": 8}
    cog.service.set_puzzle_url.assert_not_awaited()
    cog.service.share_url_with_teams.assert_not_awaited()


# 2026-12-02: was "..._with_its_current_url" (the reply carried the other puzzle's link). No client
# reads it, and the same reply is given for a puzzle in another hunt, so it carries the id only.
async def test_move_other_link_changed_is_409_without_its_url():
    resp, data, cog, *_ = await _post_move(OLD, "https://else.example/x", _move_body())
    assert resp.status_code == 409
    assert data == {"error": "move_changed", "puzzle_id": 8}
    cog.service.set_puzzle_url.assert_not_awaited()
    cog.web_refresh_info.assert_not_awaited()


async def test_move_other_missing_is_409():
    resp, data, cog, *_ = await _post_move(OLD, REAL, _move_body(clear_puzzle_ids=[9]))
    assert resp.status_code == 409 and data["error"] == "move_changed"
    cog.service.set_puzzle_url.assert_not_awaited()


async def test_move_onto_itself_is_409():
    # The chosen puzzle holds the page already: "moving" from itself would blank it.
    resp, data, cog, *_ = await _post_move(REAL, REAL, _move_body(clear_puzzle_ids=[7]))
    assert resp.status_code == 409 and data["error"] == "move_changed"
    cog.service.set_puzzle_url.assert_not_awaited()


async def test_move_blank_url_is_409():
    resp, data, cog, *_ = await _post_move("", "", _move_body(url="", expected_url=""))
    assert resp.status_code == 409 and data["error"] == "move_changed"
    cog.service.set_puzzle_url.assert_not_awaited()


async def test_move_bad_clear_id_is_400():
    for bad in (8, "8", [], ["8"], [True], [8.0]):
        resp, data, cog, *_ = await _post_move(OLD, REAL, _move_body(clear_puzzle_ids=bad))
        assert resp.status_code == 400 and data == {"error": "bad_request"}, bad
        cog.service.set_puzzle_url.assert_not_awaited()


async def test_move_chosen_link_changed_is_409_and_other_kept():
    resp, data, cog, *_ = await _post_move("https://third.example/", REAL, _move_body())
    assert resp.status_code == 409 and data["error"] == "url_changed"
    cog.service.set_puzzle_url.assert_not_awaited()


async def test_move_when_chosen_already_holds_it_still_clears_other():
    audit = AsyncMock()
    resp, data, cog, *_ = await _post_move(REAL, REAL, _move_body(), audit_mock=audit)
    assert resp.status_code == 200 and data == {"ok": True}
    assert _set_calls(cog) == [(8, "")]
    cog.service.push_puzzle_url_to_sheet.assert_awaited_once()
    audit.assert_awaited_once_with("link_cleared", puzzle_id=8, hunt_uid="U1",
                                   detail="moved to puzzle 7")
    cog.service.share_url_with_teams.assert_not_awaited()


async def test_move_matches_like_the_extension_trailing_slash_and_fragment():
    resp, data, cog, *_ = await _post_move(OLD, REAL + "/", _move_body(url=REAL + "#frag"))
    assert resp.status_code == 200 and data == {"ok": True}
    assert _set_calls(cog) == [(7, REAL + "#frag"), (8, "")]


async def test_move_different_query_is_409():
    resp, data, cog, *_ = await _post_move(OLD, REAL + "?part=2", _move_body(url=REAL + "?part=1"))
    assert resp.status_code == 409 and data["error"] == "move_changed"
    cog.service.set_puzzle_url.assert_not_awaited()


async def test_move_clears_every_other_holder():
    audit = AsyncMock()
    resp, _data, cog, _c, _o, locked = await _post_move(
        OLD, REAL, _move_body(clear_puzzle_ids=[8, 9]), extra={9: (REAL + "/", 10)},
        audit_mock=audit)
    assert resp.status_code == 200
    assert _set_calls(cog) == [(7, REAL), (8, ""), (9, "")]
    assert locked == [[7, 8, 9]]
    audit.assert_any_await("link_cleared", puzzle_id=9, hunt_uid="U1",
                           detail="moved to puzzle 7")
    assert sorted(c.args[2].id for c in cog.web_refresh_info.await_args_list) == [7, 8, 9]


async def test_move_one_bad_holder_refuses_the_whole_move():
    resp, data, cog, *_ = await _post_move(
        OLD, REAL, _move_body(clear_puzzle_ids=[8, 9]), extra={9: (REAL, 11)})
    assert resp.status_code == 409 and data["error"] == "move_changed"
    cog.service.set_puzzle_url.assert_not_awaited()
    cog.web_refresh_info.assert_not_awaited()


def test_page_url_key_matches_normalise_page_url():
    from bot.utils.urls import page_url_key
    k = page_url_key
    assert k("https://X.org/a/b/#frag") == "https://x.org/a/b"
    assert k("HTTPS://x.org:443/a?q=1#f") == "https://x.org/a?q=1"
    assert k("http://x.org:8080/") == "http://x.org:8080"
    assert k("https://x.org") == k("https://x.org/") == "https://x.org"
    assert k("https://x.org/a?") == "https://x.org/a"
    assert k("https://x.org/a?b=1") != k("https://x.org/a?b=2")
    assert k("  https://x.org/a//  ") == "https://x.org/a"
    assert k("") == "" and k("not a url") == "" and k(None) == ""
    assert k("ftp://x.org/a") == ""   # only http(s) pages are linked


def test_page_url_key_agrees_with_the_extension_on_shared_vectors():
    # A link stored as typed (a space, an accent) must compare equal to the encoded
    # address the browser reports, or a move off that puzzle is refused for ever.
    import json
    from pathlib import Path
    from bot.utils.urls import page_url_key
    vectors = json.loads((Path(__file__).resolve().parents[1]
                          / "extension/test/fixtures/page-url-vectors.json").read_text())
    assert len(vectors) >= 10
    assert [page_url_key(v["url"]) for v in vectors] == [v["key"] for v in vectors]
    assert page_url_key("https://h.ex/puzzle/caf\u00e9 society") == page_url_key(
        "https://h.ex/puzzle/caf%C3%A9%20society")


async def test_move_off_a_link_stored_with_a_space_and_an_accent():
    # The other puzzle's link is stored as typed; the extension sends the page as the browser has it.
    page = "https://real.example/puzzles/caf%C3%A9%20society"
    resp, data, cog, *_ = await _post_move(
        OLD, "https://real.example/puzzles/caf\u00e9 society", _move_body(url=page))
    assert resp.status_code == 200 and data == {"ok": True}
    assert _set_calls(cog) == [(7, page), (8, "")]


async def test_move_reports_a_failed_sheet_write_on_the_former_holder():
    # The destination's sheet write succeeds; clearing the former holder's ("" url) does not.
    set_url = AsyncMock(side_effect=lambda guild, hunt, puzzle, url: url != "")
    resp, data, cog, *_ = await _post_move(OLD, REAL, _move_body(), set_url=set_url)
    assert resp.status_code == 200
    assert data == {"ok": True, "sheet_updated": False}
    assert _set_calls(cog) == [(7, REAL), (8, "")]   # both links are stored all the same


# --- Unlink: remove a puzzle's link from the picker ("This isn't its page") ---------

async def test_unlink_blanks_the_link_audits_refreshes_and_never_shares():
    audit = AsyncMock()
    resp, data, cog = await _post_link(OLD, {"unlink": True, "expected_url": OLD},
                                       audit_mock=audit)
    assert resp.status_code == 200 and data == {"ok": True}
    cog.service.set_puzzle_url.assert_awaited_once()
    assert cog.service.set_puzzle_url.await_args.args[-1] == ""
    audit.assert_awaited_once()
    assert audit.await_args.args[0] == "link_cleared"
    assert audit.await_args.kwargs["detail"] == "unlinked"
    cog.web_refresh_info.assert_awaited_once()
    cog.service.share_url_with_teams.assert_not_awaited()   # a removal is never shared


async def test_unlink_matches_the_stored_link_as_the_extension_does():
    # The picker sends the link it listed; a trailing slash or fragment is the same page.
    resp, data, cog = await _post_link(OLD + "/", {"unlink": True, "expected_url": OLD + "#top"})
    assert resp.status_code == 200 and data == {"ok": True}
    assert cog.service.set_puzzle_url.await_args.args[-1] == ""


async def test_unlink_refuses_when_the_link_changed_and_removes_nothing():
    resp, data, cog = await _post_link(REAL, {"unlink": True, "expected_url": OLD})
    assert resp.status_code == 409
    assert data == {"error": "url_changed", "current_url": REAL}
    cog.service.set_puzzle_url.assert_not_awaited()
    cog.web_refresh_info.assert_not_awaited()


async def test_unlink_needs_the_link_it_is_removing():
    for body in ({"unlink": True}, {"unlink": True, "expected_url": ""},
                 {"unlink": True, "expected_url": 5}, {"unlink": "yes", "expected_url": OLD}):
        resp, data, cog = await _post_link(OLD, body)
        assert (resp.status_code, data) == (400, {"error": "bad_request"}), body
        cog.service.set_puzzle_url.assert_not_awaited()


async def test_unlink_reports_a_failed_sheet_write():
    resp, data, cog = await _post_link(OLD, {"unlink": True, "expected_url": OLD}, sheet_ok=False)
    assert resp.status_code == 200 and data == {"ok": True, "sheet_updated": False}


async def test_unlink_already_blank_is_a_quiet_success():
    resp, data, cog = await _post_link("", {"unlink": True, "expected_url": OLD})
    assert resp.status_code == 200 and data == {"ok": True}
    cog.service.set_puzzle_url.assert_not_awaited()
