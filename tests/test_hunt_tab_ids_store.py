"""The bot-tab id columns and their narrow setters (LIVE puzzlebot_test).

The Meta Matching and Evidence refreshes each save their tab ids after awaiting
Sheets calls; a whole-row commit of any stale HuntData (the other refresh's, or a
command's) must not blank them (review 2026-11-29, M3)."""
from bot.store import HuntJsonDb, mydb

GUILD_SNOW = 990000000000000073


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    return last


def _cleanup(guild):
    _exec("DELETE FROM hunts WHERE guild_id = %s", (guild,))
    _exec("DELETE FROM guilds WHERE id = %s", (guild,))


def _guild():
    return _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)",
                 (GUILD_SNOW, "tab ids store"))


def _hunt(guild, name):
    return _exec("INSERT INTO hunts (name, guild_id) VALUES (%s,%s)", (name, guild))


def _ids(hid):
    h = HuntJsonDb.get_by_attr(id=hid)
    return (h.matching_sheet_page_id, h.matching_metas_table_id, h.matching_feeders_table_id,
            h.evidence_sheet_page_id, h.evidence_table_id)


def test_set_matching_ids_round_trips_and_leaves_evidence_alone():
    guild = _guild()
    try:
        hid = _hunt(guild, "ti1")
        HuntJsonDb.set_evidence_ids(hid, 31, 32)
        HuntJsonDb.set_matching_ids(hid, 41, 42, 43)
        assert _ids(hid) == (41, 42, 43, 31, 32)
        HuntJsonDb.set_matching_ids(hid, 51, 52, 53)
        assert _ids(hid) == (51, 52, 53, 31, 32)
    finally:
        _cleanup(guild)


def test_a_stale_hunt_commit_never_blanks_the_tab_ids():
    guild = _guild()
    try:
        hid = _hunt(guild, "ti2")
        stale = HuntJsonDb.get_by_attr(id=hid)          # all five ids NULL
        # Written by plain SQL, as the store's setters are not under test here.
        _exec("UPDATE hunts SET matching_sheet_page_id = 41, matching_metas_table_id = 42, "
              "matching_feeders_table_id = 43, evidence_sheet_page_id = 31, "
              "evidence_table_id = 32 WHERE id = %s", (hid,))
        stale.name = "ti2 renamed"
        HuntJsonDb.commit(stale)
        assert HuntJsonDb.get_by_attr(id=hid).name == "ti2 renamed"  # the commit did land
        assert _ids(hid) == (41, 42, 43, 31, 32)
    finally:
        _cleanup(guild)


def test_a_stale_commit_carrying_other_ids_does_not_overwrite_them():
    guild = _guild()
    try:
        hid = _hunt(guild, "ti3")
        HuntJsonDb.set_matching_ids(hid, 41, 42, 43)
        HuntJsonDb.set_evidence_ids(hid, 31, 32)
        stale = HuntJsonDb.get_by_attr(id=hid)
        HuntJsonDb.set_matching_ids(hid, 61, 62, 63)
        HuntJsonDb.set_evidence_ids(hid, 71, 72)
        HuntJsonDb.commit(stale)
        assert _ids(hid) == (61, 62, 63, 71, 72)
    finally:
        _cleanup(guild)


def test_the_reference_tab_round_trips_and_survives_a_stale_commit():
    guild = _guild()
    try:
        hid, other = _hunt(guild, "ref1"), _hunt(guild, "ref2")
        stale = HuntJsonDb.get_by_attr(id=hid)
        assert stale.reference_sheet_page_id is None
        HuntJsonDb.set_reference_page(hid, 0)               # 0 is a real tab id
        HuntJsonDb.set_reference_page(other, 9)
        HuntJsonDb.commit(stale)
        assert HuntJsonDb.get_by_attr(id=hid).reference_sheet_page_id == 0
        HuntJsonDb.set_reference_page(other, None)
        assert HuntJsonDb.get_by_attr(id=other).reference_sheet_page_id is None
        assert HuntJsonDb.get_by_attr(id=hid).reference_sheet_page_id == 0
    finally:
        _cleanup(guild)
