"""GET /api/page-match: which hunt a page is for, and its puzzles ranked."""
from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import make_web_app, start_patches, stop_patches


def _hunt(uid, name, url, hid, archived=0, prefix="", sep="-"):
    return {"id": hid, "uid": uid, "name": name, "url": url, "guild_id": 5,
            "role_id": 1, "archived": archived, "google_sheet_id": "S",
            "solved_sheet_id": "SS", "start_time": None, "solve_time": None,
            "url_sep": sep, "puzzle_prefix": prefix}


def _pz(pid, name, url, solved=0):
    return {"id": pid, "name": name, "url": url, "solved": solved, "sheet_url": f"sh{pid}"}


class Env:
    def __init__(self, hunts, puzzles_by_hunt, urls=(), invisible=()):
        self.hunts, self.urls = hunts, list(urls)
        self.pz = puzzles_by_hunt
        self.invisible = set(invisible)
        self.get_hunt_puzzles = AsyncMock(
            side_effect=lambda h, g: self.pz[h["uid"]])


@pytest.fixture
def make_env():
    patches = []

    def build(hunts, puzzles_by_hunt, urls=(), invisible=(), guilds=None, groups=()):
        env = Env(hunts, puzzles_by_hunt, urls, invisible)
        patches.extend([
            patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
            patch("bot.web.api.resolve_membership", AsyncMock(return_value=({}, {}))),
            patch("bot.web.api.hunt_visible",
                  lambda h, m, r, g: h["uid"] not in env.invisible),
            patch("bot.web.api.data.get_guilds_map",
                  AsyncMock(return_value=guilds or {5: {"guild_snowflake": "123"}})),
            patch("bot.web.api.data.get_all_hunts", AsyncMock(return_value=hunts)),
            patch("bot.web.api.data.get_puzzle_urls_for_hunts",
                  AsyncMock(return_value=env.urls)),
            patch("bot.web.api.data.get_hunt_puzzles", env.get_hunt_puzzles),
            patch("bot.web.api.data.get_link_groups", AsyncMock(return_value=list(groups))),
        ])
        start_patches(patches)
        return env, make_web_app("api").test_client()

    yield build
    stop_patches(patches)


async def _get(client, **q):
    resp = await client.get("/api/page-match", query_string=q)
    return resp.status_code, await resp.get_json()


@pytest.mark.asyncio
async def test_route_picks_hunt_and_ranks(make_env):
    a = _hunt("A", "Alpha", "https://alpha.ex/hunt/", 1, prefix="p")
    b = _hunt("B", "Beta", "https://beta.ex/hunt/", 2)
    pzs = {"A": [_pz(1, "Zebra", ""),
                 _pz(2, "Apple", "https://alpha.ex/hunt/apple-custom"),
                 _pz(3, "Mango", "https://alpha.ex/hunt/mango-custom")],
           "B": []}
    env, c = make_env([a, b], pzs)
    code, body = await _get(c, url="https://alpha.ex/hunt/mango-custom", title="Mango")
    assert code == 200
    assert body["hunt"] == {"uid": "A", "name": "Alpha", "team": None}
    assert [c["uid"] for c in body["candidates"]] == ["A", "B"]
    assert [p["id"] for p in body["puzzles"]] == [1, 3, 2]
    assert [p["url_is_guess"] for p in body["puzzles"]] == [True, False, False]
    assert set(body["puzzles"][0]) == {"id", "name", "url", "url_is_guess",
                                       "solved", "sheet_url", "score", "kind"}
    assert [p["score"] for p in body["puzzles"]] == [0.0, 0.5, 0.0]
    assert body["groups"] == []


@pytest.mark.asyncio
async def test_route_tie_lists_tied_first(make_env):
    a = _hunt("A", "Alpha", "https://same.ex/h/", 1)
    b = _hunt("B", "Beta", "https://same.ex/h/", 2)
    c3 = _hunt("C", "Aardvark", "https://other.ex/", 3)
    env, c = make_env([c3, a, b], {"A": [], "B": [], "C": []})
    code, body = await _get(c, url="https://same.ex/h/x", title="t")
    assert code == 200
    assert body["hunt"] is None
    assert body["puzzles"] == []
    uids = [x["uid"] for x in body["candidates"]]
    assert sorted(uids[:2]) == ["A", "B"] and uids[2] == "C"


@pytest.mark.asyncio
async def test_route_explicit_hunt_uid_skips_detection(make_env):
    a = _hunt("A", "Alpha", "https://alpha.ex/", 1)
    b = _hunt("B", "Beta", "https://beta.ex/", 2)
    pzs = {"A": [], "B": [_pz(9, "Nine", "")]}
    env, c = make_env([a, b], pzs)
    code, body = await _get(c, url="https://alpha.ex/x", title="t", hunt_uid="B")
    assert code == 200 and body["hunt"]["uid"] == "B"
    assert [p["id"] for p in body["puzzles"]] == [9]
    code, body = await _get(c, url="https://alpha.ex/x", title="t", hunt_uid="ZZ")
    assert code == 404 and body["error"] == "not_found"


@pytest.mark.asyncio
async def test_route_ignores_archived_and_invisible(make_env):
    a = _hunt("A", "Alpha", "https://alpha.ex/", 1, archived=1)
    b = _hunt("B", "Beta", "https://alpha.ex/", 2)
    d = _hunt("D", "Delta", "https://alpha.ex/", 3)
    env, c = make_env([a, b, d], {"A": [], "B": [], "D": []}, invisible={"D"})
    code, body = await _get(c, url="https://alpha.ex/x", title="t")
    assert body["hunt"]["uid"] == "B"
    code, _ = await _get(c, url="https://alpha.ex/x", title="t", hunt_uid="A")
    assert code == 404
    code, _ = await _get(c, url="https://alpha.ex/x", title="t", hunt_uid="D")
    assert code == 404
    # hint naming a hidden hunt is ignored, not an error
    code, body = await _get(c, url="https://zzz.ex/", title="t", hint_uid="D")
    assert code == 200 and body["hunt"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["chrome://extensions", "", "ftp://x.ex/"])
async def test_route_rejects_non_http(make_env, url):
    env, c = make_env([], {})
    code, body = await _get(c, url=url, title="t")
    assert code == 400 and body["error"] == "bad_url"


@pytest.mark.asyncio
async def test_route_sites_ignore_guessed_urls(make_env):
    a = _hunt("A", "Alpha", "https://alpha.ex/hunt/", 1, prefix="p")
    # the only stored URL is a guess on the hunt's own host: no other site registers
    urls = [{"hunt_id": 1, "name": "Zed", "url": "https://alpha.ex/hunt/p-zed"}]
    env, c = make_env([a], {"A": []}, urls=urls)
    code, body = await _get(c, url="https://other.ex/page", title="t")
    assert body["hunt"] is None
    # whereas a hand-set off-host URL does register the site
    urls[0]["url"] = "https://other.ex/custom"
    code, body = await _get(c, url="https://other.ex/page", title="t")
    assert body["hunt"]["uid"] == "A"


@pytest.mark.asyncio
async def test_route_guess_uses_hunt_prefix_and_sep(make_env):
    # A non-blank URL that is the bot's guess under this hunt's own prefix and
    # separator (sep "" included) still ranks as a guess, ahead of a hand-set one.
    a = _hunt("A", "Alpha", "https://alpha.ex/hunt/", 1, prefix="pz", sep="")
    guessed = "https://alpha.ex/hunt/pz/bigcrossword"
    pzs = {"A": [_pz(1, "Aardvark", "https://alpha.ex/hunt/hand-set"),
                 _pz(2, "Big Crossword", guessed)]}
    env, c = make_env([a], pzs, urls=[{"hunt_id": 1, "name": "Big Crossword", "url": guessed}])
    code, body = await _get(c, url="https://alpha.ex/hunt/hand-set", title="Aardvark")
    assert code == 200
    assert [p["id"] for p in body["puzzles"]] == [2, 1]
    assert [p["url_is_guess"] for p in body["puzzles"]] == [True, False]


_PARAMS = {"url": "https://alpha.ex/hunt/mango-custom", "title": "Mango", "hint_uid": "B"}


@pytest.mark.asyncio
async def test_route_post_body_matches_get(make_env):
    a = _hunt("A", "Alpha", "https://alpha.ex/hunt/", 1)
    b = _hunt("B", "Beta", "https://beta.ex/hunt/", 2)
    pzs = {"A": [_pz(1, "Mango", "https://alpha.ex/hunt/mango-custom")], "B": []}
    env, c = make_env([a, b], pzs)
    code, got = await _get(c, **_PARAMS)
    resp = await c.post("/api/page-match", json=_PARAMS)
    assert resp.status_code == code == 200
    assert await resp.get_json() == got
    assert got["hunt"]["uid"] == "A"
    resp = await c.post("/api/page-match", json={"url": "ftp://x", "title": "t"})
    assert resp.status_code == 400
    resp = await c.post("/api/page-match", json={**_PARAMS, "hunt_uid": "ZZ"})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_route_post_non_string_fields_are_absent(make_env):
    a = _hunt("A", "Alpha", "https://alpha.ex/hunt/", 1)
    env, c = make_env([a], {"A": []})
    resp = await c.post("/api/page-match", json={
        "url": "https://alpha.ex/hunt/x", "hint_uid": ["x"], "hunt_uid": 7, "title": 5})
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_route_labels_team_by_guild_name(make_env):
    a = _hunt("A", "Hunt", "https://a.ex/", 1)
    b = _hunt("B", "Hunt", "https://b.ex/", 2)
    b["guild_id"] = 6
    guilds = {5: {"guild_snowflake": "123", "guild_name": "Alpha"},
              6: {"guild_snowflake": "456", "guild_name": "Beta"}}
    env, c = make_env([a, b], {"A": [], "B": []}, guilds=guilds)
    code, body = await _get(c, url="https://a.ex/x", title="t")
    assert {x["uid"]: x["team"] for x in body["candidates"]} == {"A": "Alpha", "B": "Beta"}
    assert body["hunt"] == {"uid": "A", "name": "Hunt", "team": "Alpha"}


@pytest.mark.asyncio
async def test_route_labels_team_by_role_on_shared_guild(make_env):
    a = _hunt("A", "Hunt", "https://a.ex/", 1)
    b = _hunt("B", "Hunt", "https://b.ex/", 2)
    a["role_id"], b["role_id"] = 7, 8
    guilds = {5: {"guild_snowflake": "123", "guild_name": "Server"}}
    env, c = make_env([a, b], {"A": [], "B": []}, guilds=guilds)
    role_names = {7: "Red", 8: "Blue"}
    guild = type("G", (), {"get_role": lambda self, rid: type("R", (), {"name": role_names[rid]})()})()
    app = type("App", (), {"bot": type("B", (), {"get_guild": lambda self, sid: guild})()})()
    with patch("bot.web.api.bot_app", lambda: app):
        code, body = await _get(c, url="https://a.ex/x", title="t")
    assert {x["uid"]: x["team"] for x in body["candidates"]} == {"A": "Red", "B": "Blue"}
    assert body["hunt"]["team"] == "Red"

def _grp(gid, hunt_id, name, url="", solved=False):
    return {"id": gid, "hunt_id": hunt_id, "name": name, "url": url, "target_puzzle_id": None,
            "solved": solved}


@pytest.mark.asyncio
async def test_route_lists_the_chosen_hunts_groups_ranked(make_env):
    a = _hunt("A", "Alpha", "https://a.ex/", 1)
    b = _hunt("B", "Beta", "https://b.ex/", 2)
    groups = [_grp(1, 1, "Plum", "https://a.ex/round/plum"), _grp(2, 1, "Olive"),
              _grp(3, 1, "Bad Leads"), _grp(4, 2, "Fig")]
    env, c = make_env([a, b], {"A": [], "B": []}, groups=groups)
    _, body = await _get(c, url="https://a.ex/xyz", title="Bad Leads")
    assert [g["name"] for g in body["groups"]] == ["Bad Leads", "Olive", "Plum"]
    assert body["groups"][2] == {"id": 1, "name": "Plum", "url": "https://a.ex/round/plum",
                                 "solved": False, "score": 0.0, "kind": None}
    assert body["groups"][0]["score"] > 0
    _, body = await _get(c, url="https://zzz.ex/", title="Bad Leads")
    assert body["hunt"] is None and body["groups"] == []


@pytest.mark.asyncio
async def test_route_finds_the_hunt_by_a_site_only_a_groups_link_is_on(make_env):
    a = _hunt("A", "Alpha", "https://a.ex/", 1)
    b = _hunt("B", "Beta", "https://b.ex/", 2)
    env, c = make_env([a, b], {"A": [], "B": []},
                      groups=[_grp(4, 2, "Fig", "https://rounds.ex/fig")])
    _, body = await _get(c, url="https://rounds.ex/other", title="t")
    assert body["hunt"]["uid"] == "B"


@pytest.mark.asyncio
async def test_each_puzzle_says_what_kind_it_is_as_the_board_badges_it(make_env):
    """The same label the dashboard's MetaBadge picks (getKind)."""
    a = _hunt("A", "Alpha", "https://alpha.ex/hunt/", 1)
    rows = [{**_pz(1, "Apple", ""), "is_meta": False, "meta_kind": None, "is_minimeta": False},
            {**_pz(2, "Plum", ""), "is_meta": True, "meta_kind": "meta", "is_minimeta": False},
            {**_pz(3, "Cedar", ""), "is_meta": True, "meta_kind": "capstone", "is_minimeta": True},
            {**_pz(4, "Minis", ""), "is_meta": False, "meta_kind": None, "is_minimeta": True},
            {**_pz(5, "Run", ""), "is_meta": True, "meta_kind": "runaround", "is_minimeta": False},
            {**_pz(6, "Top", ""), "is_meta": True, "meta_kind": "metameta", "is_minimeta": False},
            {**_pz(7, "New", ""), "is_meta": True, "meta_kind": None, "is_minimeta": False}]
    _, c = make_env([a], {"A": rows})
    _, body = await _get(c, url="https://alpha.ex/hunt/x")
    assert {p["name"]: p["kind"] for p in body["puzzles"]} == {
        "Apple": None, "Plum": "meta", "Cedar": "capstone", "Minis": "minimeta",
        "Run": "runaround", "Top": "metameta", "New": "meta"}


@pytest.mark.asyncio
async def test_each_group_has_its_targets_kind(make_env):
    rows = [{**_pz(2, "Plum", ""), "is_meta": True, "meta_kind": "meta", "is_minimeta": False},
            {**_pz(3, "Cedar", ""), "is_meta": True, "meta_kind": "capstone", "is_minimeta": False}]
    groups = [{"id": 10 + i, "hunt_id": 1, "name": n, "url": "", "target_puzzle_id": t, "solved": False}
              for i, (n, t) in enumerate([("Plum", 2), ("Cedar", 3), ("Olive", None)])]
    _env, c = make_env([_hunt("A", "Alpha", "https://a.ex/", 1)], {"A": rows}, groups=groups)
    _code, body = await _get(c, url="https://a.ex/x", title="t", hunt_uid="A")
    assert {g["name"]: g["kind"] for g in body["groups"]} == {"Plum": "meta", "Cedar": "capstone", "Olive": None}
