"""Evidence `used` marking against the real schema (LIVE puzzlebot_test, migration 084)."""
import datetime

from bot.store import EvidenceJsonDb, mydb

GUILD_SNOW = 990000000000000084


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def test_used_round_trips_as_three_distinct_values():
    now = datetime.datetime(2026, 12, 19)
    guild = _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)", (GUILD_SNOW, "t used"))
    try:
        hunt = _exec("INSERT INTO hunts (name, guild_id, archived) VALUES (%s,%s,0)", ("t used", guild))
        item = _exec("INSERT INTO evidence_items (hunt_id, note, created_at) VALUES (%s,'c',%s)",
                     (hunt, now))

        assert EvidenceJsonDb.get_by_id(item).used is None  # the default: nobody has said

        assert EvidenceJsonDb.set_used(item, True).used is True
        assert EvidenceJsonDb.get_by_id(item).used is True

        assert EvidenceJsonDb.set_used(item, False).used is False
        assert EvidenceJsonDb.get_by_id(item).used is False

        assert EvidenceJsonDb.set_used(item, None).used is None
        assert EvidenceJsonDb.get_by_id(item).used is None

        assert EvidenceJsonDb.set_used(item + 100000, True) is None
    finally:
        _exec("DELETE FROM evidence_items WHERE hunt_id IN (SELECT id FROM hunts WHERE guild_id = %s)", (guild,))
        _exec("DELETE FROM hunts WHERE guild_id = %s", (guild,))
        _exec("DELETE FROM guilds WHERE id = %s", (guild,))
