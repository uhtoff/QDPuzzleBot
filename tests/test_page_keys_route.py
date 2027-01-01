"""GET /api/page-keys: each visible hunt's sites and page keys."""
from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import make_web_app, start_patches, stop_patches


def _hunt(uid, name, url, hid, archived=0, prefix=None, sep="-"):
    return {"id": hid, "uid": uid, "name": name, "url": url, "guild_id": 5,
            "role_id": 1, "archived": archived, "google_sheet_id": "S",
            "solved_sheet_id": "SS", "start_time": None, "solve_time": None,
            "url_sep": sep, "puzzle_prefix": prefix}


def _pz(pid, hunt_id, name, url, solved=False):
    return {"id": pid, "hunt_id": hunt_id, "name": name, "url": url,
            "solved": solved, "sheet_url": f"sh{pid}"}


def _tag(pid, gid, hunt_id, target, name="G", edge="feeds", type_="Meta"):
    return {"puzzle_id": pid, "group_id": gid, "hunt_id": hunt_id, "name": name,
            "target_puzzle_id": target, "edge_type": edge, "group_type": type_}


def _grp(gid, hunt_id, name="G", url="", target=None, solved=False):
    return {"id": gid, "hunt_id": hunt_id, "name": name, "url": url,
            "target_puzzle_id": target, "solved": solved}


@pytest.fixture
def make_env():
    patches = []

    def build(hunts, puzzles=(), tags=(), invisible=(), guilds=None, groups=None):
        if groups is None:      # the groups the tags speak of, none with a link
            groups = {t["group_id"]: _grp(t["group_id"], t["hunt_id"], t["name"],
                                          target=t["target_puzzle_id"]) for t in tags}.values()
        patches.extend([
            patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
            patch("bot.web.api.resolve_membership", AsyncMock(return_value=({}, {}))),
            patch("bot.web.api.hunt_visible",
                  lambda h, m, r, g: h["uid"] not in set(invisible)),
            patch("bot.web.api.data.get_guilds_map",
                  AsyncMock(return_value=guilds or {5: {"guild_snowflake": "123"}})),
            patch("bot.web.api.data.get_all_hunts", AsyncMock(return_value=hunts)),
            patch("bot.web.api.data.get_page_key_rows",
                  AsyncMock(return_value=(list(puzzles), list(tags)))),
            patch("bot.web.api.data.get_link_groups", AsyncMock(return_value=list(groups))),
        ])
        start_patches(patches)
        return make_web_app("api").test_client()

    yield build
    stop_patches(patches)


async def _get(client):
    resp = await client.get("/api/page-keys")
    return resp.status_code, await resp.get_json()


@pytest.mark.asyncio
async def test_page_keys_shape(make_env):
    h = _hunt("A", "Alpha", "https://a.ex/", 1)
    pzs = [_pz(i, 1, f"P{i}", f"https://a.ex/custom/zz{i}") for i in (1, 2, 3)]
    c = make_env([h], pzs, [_tag(1, 10, 1, 3)])
    code, body = await _get(c)
    assert code == 200
    hunt = body["hunts"][0]
    assert set(hunt) == {"uid", "name", "team", "sites", "puzzles", "groups"}
    assert all(set(p) == {"id", "name", "sheet_url", "url", "url_is_guess", "solved", "keys"} for p in hunt["puzzles"])
    assert hunt["groups"] and all(
        set(g) == {"id", "name", "url", "target_puzzle_id", "kind", "keys"} for g in hunt["groups"])


@pytest.mark.asyncio
async def test_page_keys_lists_only_unarchived_visible_hunts(make_env):
    hs = [_hunt("A", "Alpha", "https://a.ex/", 1, archived=1),
          _hunt("B", "Beta", "https://b.ex/", 2),
          _hunt("D", "Delta", "https://d.ex/", 3)]
    c = make_env(hs, invisible=["D"])
    _, body = await _get(c)
    assert [h["uid"] for h in body["hunts"]] == ["B"]


@pytest.mark.asyncio
async def test_page_keys_guessed_urls_never_key(make_env):
    # Contract changed (R-A): guessed URLs used to count towards keys and the
    # threshold; now they are listed (flagged url_is_guess) but get no keys.
    h = _hunt("G", "Gph", "https://gph.ex/", 1, prefix=None)
    pzs = [_pz(1, 1, "Apple Tart", "https://gph.ex/puzzle/apple-tart"),
           _pz(2, 1, "Banana Split", "https://gph.ex/puzzle/banana-split"),
           _pz(3, 1, "Cherry Pie", "https://gph.ex/puzzle/cherry-pie")]
    c = make_env([h], pzs)
    _, body = await _get(c)
    hunt = body["hunts"][0]
    assert hunt["sites"] == ["gph.ex"]
    assert [p["keys"] for p in hunt["puzzles"]] == [[], [], []]
    assert [p["url_is_guess"] for p in hunt["puzzles"]] == [True, True, True]


@pytest.mark.asyncio
async def test_page_keys_hand_set_pdfs_key_and_guess_does_not(make_env):
    h = _hunt("G", "Gph", "https://gph.ex/", 1)
    pzs = [_pz(i, 1, f"Pdf {i}", f"https://gph.ex/files/doc{i}x.pdf") for i in range(1, 6)]
    pzs.append(_pz(9, 1, "Puzzles", "https://gph.ex/puzzle/puzzles"))
    c = make_env([h], pzs)
    _, body = await _get(c)
    by_id = {p["id"]: p for p in body["hunts"][0]["puzzles"]}
    assert by_id[9]["keys"] == [] and by_id[9]["url_is_guess"] is True
    assert all(by_id[i]["keys"] == [f"doc{i}x"] and by_id[i]["url_is_guess"] is False
               for i in range(1, 6))


@pytest.mark.asyncio
async def test_page_keys_below_threshold_has_sites_no_keys(make_env):
    h = _hunt("P", "Pb", "https://puzzleboat.com/", 1)
    pzs = [_pz(1, 1, "One", "https://puzzleboat.com/custom/alphaone"),
           _pz(2, 1, "Two", "https://puzzleboat.com/custom/betatwo")]
    c = make_env([h], pzs, [_tag(1, 10, 1, 2), _tag(2, 10, 1, 2)])
    _, body = await _get(c)
    hunt = body["hunts"][0]
    assert hunt["sites"] == ["puzzleboat.com"]
    assert [p["keys"] for p in hunt["puzzles"]] == [[], []]
    assert [g["keys"] for g in hunt["groups"]] == [[]]


@pytest.mark.asyncio
async def test_page_keys_sites_include_hand_set_hosts(make_env):
    h = _hunt("A", "Alpha", "https://a.ex/", 1)
    c = make_env([h], [_pz(1, 1, "X", "https://files.ex/x.pdf")])
    _, body = await _get(c)
    assert body["hunts"][0]["sites"] == ["a.ex", "files.ex"]


@pytest.mark.asyncio
async def test_page_keys_group_with_target_listed(make_env):
    h = _hunt("O", "Oot", "https://oot.ex/", 1)
    urls = {1: "younglink/forest", 2: "younglink/water", 3: "younglink/meta",
            4: "adultlink/fire", 5: "adultlink/shadow", 6: "adultlink/meta"}
    pzs = [_pz(i, 1, f"P{i}", f"https://oot.ex/oot/{u}") for i, u in urls.items()]
    tags = [_tag(i, 10, 1, 3, "Young") for i in (1, 2, 3)]
    tags += [_tag(i, 11, 1, 6, "Adult") for i in (4, 5, 6)]
    tags += [_tag(7, 12, 1, None, "NoTarget")]
    c = make_env([h], pzs, tags)
    _, body = await _get(c)
    assert body["hunts"][0]["groups"] == [
        {"id": 10, "name": "Young", "url": "", "target_puzzle_id": 3, "kind": "meta", "keys": ["younglink"]},
        {"id": 11, "name": "Adult", "url": "", "target_puzzle_id": 6, "kind": "meta", "keys": ["adultlink"]},
        {"id": 12, "name": "NoTarget", "url": "", "target_puzzle_id": None, "kind": None, "keys": []}]


@pytest.mark.asyncio
async def test_page_keys_team_label(make_env):
    h = _hunt("A", "Alpha", "https://a.ex/", 1)
    c = make_env([h], guilds={5: {"guild_name": "Alpha", "guild_snowflake": "123"}})
    _, body = await _get(c)
    assert body["hunts"][0]["team"] == "Alpha"


@pytest.mark.asyncio
async def test_page_keys_puzzle_carries_stored_url_as_is(make_env):
    h = _hunt("A", "Alpha", "https://a.ex/", 1)
    pzs = [_pz(1, 1, "P1", "https://a.ex/custom/zz1"), _pz(2, 1, "P2", ""),
           _pz(3, 1, "P3", None)]
    c = make_env([h], pzs)
    _, body = await _get(c)
    assert {p["id"]: p["url"] for p in body["hunts"][0]["puzzles"]} == {
        1: "https://a.ex/custom/zz1", 2: "", 3: ""}


@pytest.mark.asyncio
async def test_page_keys_generic_word_keys_only_the_puzzle_named_with_it(make_env):
    # Finding 23: "view" and "page" are a site's furniture. The route hands each puzzle's name to
    # derive_keys, so the puzzle called "View Finder" keeps "view" while "page" keys nothing.
    h = _hunt("P", "Pm", "https://pm.ex/island10/", 1)
    pzs = [
        _pz(1, 1, "Flight Risks", "https://pm.ex/island10/files/pba_flight_risks_rmplv.pdf"),
        _pz(2, 1, "View Finder", "https://pm.ex/island10/files/pba_view_finder_abcde.pdf"),
        _pz(3, 1, "Two Face", "https://pm.ex/island10/files/pba_two_face_page_wkgnk.pdf"),
    ]
    _, body = await _get(make_env([h], pzs))
    keys = {p["id"]: p["keys"] for p in body["hunts"][0]["puzzles"]}
    assert keys == {1: ["flight", "risks", "rmplv"], 2: ["abcde", "finder", "view"],
                    3: ["face", "wkgnk"]}


@pytest.mark.asyncio
async def test_page_keys_lists_a_group_with_no_puzzles_and_its_link(make_env):
    hunts = [_hunt("A", "Alpha", "https://a.ex/", 1), _hunt("B", "Beta", "https://b.ex/", 2)]
    groups = [_grp(20, 1, "Plum", "https://a.ex/round/plum"), _grp(21, 2, "Fig")]
    _, body = await _get(make_env(hunts, groups=groups))
    assert [h["groups"] for h in body["hunts"]] == [
        [{"id": 20, "name": "Plum", "url": "https://a.ex/round/plum",
          "target_puzzle_id": None, "kind": None, "keys": []}],
        [{"id": 21, "name": "Fig", "url": "", "target_puzzle_id": None, "kind": None, "keys": []}]]


@pytest.mark.asyncio
async def test_page_keys_a_groups_link_adds_its_site_but_never_a_shared_host(make_env):
    h = _hunt("A", "Alpha", "https://a.ex/", 1)
    groups = [_grp(20, 1, "Plum", "https://rounds.ex/plum"),
              _grp(21, 1, "Olive", "https://docs.google.com/document/d/x")]
    _, body = await _get(make_env([h], groups=groups))
    assert body["hunts"][0]["sites"] == ["a.ex", "rounds.ex"]


@pytest.mark.asyncio
async def test_page_keys_a_groups_link_changes_nothing_for_puzzles(make_env):
    # The same hunt twice; in the second the group is linked, to a puzzle's own page at that.
    hunts = [_hunt("O1", "Oot", "https://oot.ex/", 1), _hunt("O2", "Oot", "https://oot.ex/", 2)]
    pzs = [_pz(i, h, f"P{i}", f"https://oot.ex/oot/young/zz{i}xx") for h in (1, 2) for i in (1, 2, 3)]
    tags = [_tag(i, 10 * h, h, 3, "Young") for h in (1, 2) for i in (1, 2, 3)]
    groups = [_grp(10, 1, "Young", "", 3), _grp(20, 2, "Young", "https://oot.ex/oot/young/zz1xx", 3)]
    _, body = await _get(make_env(hunts, pzs, tags, groups=groups))
    bare, linked = [(h["puzzles"], h["sites"], h["groups"][0]["keys"]) for h in body["hunts"]]
    assert bare == linked
    assert bare[0][0]["keys"] == ["zz1xx"] and bare[2] == ["young"]


@pytest.mark.asyncio
async def test_each_group_says_what_kind_its_target_is(make_env):
    """The extension colours a group's badge by it, as the board does its target."""
    pzs = [_pz(i, 1, f"P{i}", "") for i in range(1, 7)]
    tags = [_tag(3, 10, 1, 3, edge="target"), _tag(1, 10, 1, 3),
            _tag(4, 11, 1, 4, edge="target"), _tag(3, 11, 1, 4),
            _tag(5, 12, 1, 5, edge="target", type_="Capstone"), _tag(1, 12, 1, 5, edge="informs", type_="Capstone"),
            _tag(6, 13, 1, 6, edge="target", type_="Runaround"),
            _tag(2, 14, 1, None, type_="Group")]
    c = make_env([_hunt("A", "Alpha", "https://a.ex/", 1)], pzs, tags)
    _code, body = await _get(c)
    assert {g["id"]: g["kind"] for g in body["hunts"][0]["groups"]} == {
        10: "meta", 11: "metameta", 12: "capstone", 13: "runaround", 14: None}
