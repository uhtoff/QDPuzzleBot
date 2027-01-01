"""tag_group.url, its setter and the lookup by name (LIVE puzzlebot_test, migration 096)."""
from bot.store import TagGroupJsonDb, mydb
from tests.conftest import live_hunt_id


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _group(name, kind=None):
    return _exec("INSERT INTO tag_group (hunt_id, name, type) VALUES (%s, %s, %s)",
                 (live_hunt_id(), name, kind))


def _drop(*gids):
    for gid in gids:
        _exec("DELETE FROM tag_group WHERE id = %s", (gid,))


def _stored(gid):
    return TagGroupJsonDb.get_by_attr(id=gid).url


def test_set_url_round_trips():
    a, b = _group("link-a"), _group("link-b")
    try:
        assert _stored(a) == ""
        TagGroupJsonDb.set_url(a, "https://a.ex/one")
        TagGroupJsonDb.set_url(b, "https://a.ex/two")
        assert (_stored(a), _stored(b)) == ("https://a.ex/one", "https://a.ex/two")
        TagGroupJsonDb.set_url(a, "")
        assert (_stored(a), _stored(b)) == ("", "https://a.ex/two")
    finally:
        _drop(a, b)


def test_move_url_gives_it_to_one_and_takes_it_from_the_others_only():
    plum, olive, cherry, other = (_group(f"move-{n}") for n in "abcd")
    try:
        for gid in (olive, cherry, other):
            TagGroupJsonDb.set_url(gid, f"https://a.ex/{gid}")
        TagGroupJsonDb.move_url(plum, "https://a.ex/new", [olive, cherry])
        assert [_stored(g) for g in (plum, olive, cherry, other)] == [
            "https://a.ex/new", "", "", f"https://a.ex/{other}"]
    finally:
        _drop(plum, olive, cherry, other)


def test_a_stale_commit_does_not_clear_the_url():
    gid = _group("link-stale")
    try:
        stale = TagGroupJsonDb.get_by_attr(id=gid)
        TagGroupJsonDb.set_url(gid, "https://a.ex/one")
        TagGroupJsonDb.commit(stale)
        assert _stored(gid) == "https://a.ex/one"
    finally:
        _drop(gid)


def test_find_by_name_folds_case_and_skips_hidden():
    plum = _group("zz Plum")
    olive = _group("zz Olive")
    hidden = _group("zz Cherry", "Minimeta")
    try:
        found = TagGroupJsonDb.find_by_name(live_hunt_id(), "ZZ PLUM")
        assert found is not None and found.id == plum
        assert TagGroupJsonDb.find_by_name(live_hunt_id(), "zz Cherry") is None
        assert TagGroupJsonDb.find_by_name(live_hunt_id() + 999999, "zz Plum") is None
    finally:
        _drop(plum, olive, hidden)
