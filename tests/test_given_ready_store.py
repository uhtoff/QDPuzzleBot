"""puzzles.given_ready (migration 083): written only by mark_given_ready, read back
as a bool, and never cleared by a stale object saved whole (LIVE puzzlebot_test)."""
from bot.store import PuzzleJsonDb, mydb

GUILD_SNOW = 990000000000000083


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _cleanup(guild):
    _exec("DELETE FROM puzzles WHERE hunt_id IN (SELECT id FROM hunts WHERE guild_id = %s)", (guild,))
    _exec("DELETE FROM hunts WHERE guild_id = %s", (guild,))
    _exec("DELETE FROM guilds WHERE id = %s", (guild,))


def test_the_flag_defaults_off_is_set_by_its_own_writer_and_survives_a_stale_commit():
    guild = _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)", (GUILD_SNOW, "given ready"))
    try:
        hunt = _exec("INSERT INTO hunts (name, guild_id) VALUES (%s,%s)", ("gr1", guild))
        pid = _exec("INSERT INTO puzzles (name, hunt_id) VALUES (%s,%s)", ("Oxtail", hunt))
        other = _exec("INSERT INTO puzzles (name, hunt_id) VALUES (%s,%s)", ("Leek", hunt))
        stale = PuzzleJsonDb.get_by_attr(id=pid)
        assert stale.given_ready is False

        PuzzleJsonDb.mark_given_ready(pid)
        assert PuzzleJsonDb.get_by_attr(id=pid).given_ready is True
        assert PuzzleJsonDb.get_by_attr(id=other).given_ready is False   # that row only

        # A copy loaded before the flag was set, saved whole: the flag stays.
        stale.status = "in progress"
        PuzzleJsonDb.commit(stale)
        after = PuzzleJsonDb.get_by_attr(id=pid)
        assert (after.status, after.given_ready) == ("in progress", True)

        # And a commit cannot set it either: only the writer does.
        fresh = PuzzleJsonDb.get_by_attr(id=other)
        fresh.given_ready = True
        PuzzleJsonDb.commit(fresh)
        assert PuzzleJsonDb.get_by_attr(id=other).given_ready is False
    finally:
        _cleanup(guild)
