"""Team name on a hunt: the cleaner every write goes through, the HuntData field,
and the setup suggestion query (live MySQL, puzzlebot_test)."""
import pytest

from bot.core.team_name import TEAM_NAME_MAX, TeamNameTooLong, clean_team_name
from bot.store import HuntJsonDb, mydb
from bot.store.hunt_data import HuntData


def test_clean_strips():
    assert clean_team_name("  Quarantined Decrypters ") == "Quarantined Decrypters"


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_clean_blank_is_none(raw):
    assert clean_team_name(raw) is None


def test_clean_150_ok_151_refused():
    assert TEAM_NAME_MAX == 150
    assert clean_team_name("x" * 150) == "x" * 150
    with pytest.raises(TeamNameTooLong):
        clean_team_name("x" * 151)


def test_huntdata_reads_team_name():
    assert HuntData.import_dict({"team_name": "QD"}).team_name == "QD"
    assert HuntData.import_dict({}).team_name is None


def _insert_guild(snowflake):
    cur = mydb.cursor()
    cur.execute("INSERT INTO guilds (guild_id) VALUES (%s)", (snowflake,))
    row_id = cur.lastrowid
    cur.close()
    return row_id


def _insert_hunt(guild_row_id, name, start, team_name, roster_role_id=None):
    cur = mydb.cursor()
    cur.execute(
        "INSERT INTO hunts (name, guild_id, start_time, team_name, roster_role_id) "
        "VALUES (%s, %s, %s, %s, %s)",
        (name, guild_row_id, start, team_name, roster_role_id))
    hunt_id = cur.lastrowid
    cur.close()
    return hunt_id


def _delete(table, row_id):
    cur = mydb.cursor()
    cur.execute(f"DELETE FROM {table} WHERE id = %s", (row_id,))
    cur.close()


def test_latest_team_name_picks_newest_non_team_hunt():
    """LOAD-BEARING: four hunts on one server. The newest named non-team hunt is B;
    C is newer but unnamed, D is newest but an archived team hunt re-homed here
    (roster role set) and carries ANOTHER team's name. Inserted out of date order
    so an id-ordered query would pick A or D instead."""
    g = _insert_guild(920001)
    empty = _insert_guild(920002)
    hunts = []
    try:
        hunts.append(_insert_hunt(g, "B", "2026-06-01", "New"))
        hunts.append(_insert_hunt(g, "A", "2026-01-01", "Old"))
        hunts.append(_insert_hunt(g, "C", "2026-09-01", None))
        hunts.append(_insert_hunt(g, "D", "2026-12-01", "Other team", roster_role_id=99))
        assert HuntJsonDb.latest_team_name(g) == "New"
        assert HuntJsonDb.latest_team_name(empty) is None
    finally:
        for h in hunts:
            _delete("hunts", h)
        _delete("guilds", g)
        _delete("guilds", empty)


def test_dashboard_hunt_queries_return_team_name():
    """LOAD-BEARING (final review, Critical 1): the dashboard reads hunts through
    bot.web.data's own column lists, not HuntData. A query that leaves team_name
    out makes the hunt list, board header, Manage field and picker all blank."""
    import asyncio

    from bot.web import data
    g = _insert_guild(920003)
    cur = mydb.cursor()
    cur.execute("INSERT INTO hunts (name, uid, guild_id, team_name) VALUES (%s, %s, %s, %s)",
                ("TN", "tnq077", g, "QD"))
    hunt_id = cur.lastrowid
    cur.close()
    mydb.commit()
    try:
        rows = asyncio.run(data.get_all_hunts())
        assert next(r for r in rows if r["id"] == hunt_id)["team_name"] == "QD"
        assert asyncio.run(data.get_hunt_by_uid("tnq077"))["team_name"] == "QD"
    finally:
        _delete("hunts", hunt_id)
        _delete("guilds", g)
        mydb.commit()
