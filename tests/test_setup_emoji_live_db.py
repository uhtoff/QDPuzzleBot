"""setup_emoji / setup_emoji_fill persistence against the real schema (LIVE
puzzlebot_test; needs migration 093)."""
from bot.core import setup_emoji
from bot.store import GuildSettings, GuildSettingsDb, mydb

GUILD_SNOWFLAKE = 990000000000000093


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    cur.close()


def test_setup_emoji_settings_round_trip_through_commit():
    try:
        settings = GuildSettings(guild_id=GUILD_SNOWFLAKE, guild_name="emoji live test")
        GuildSettingsDb.commit(settings)  # INSERT path: never set
        got = GuildSettingsDb.get(GUILD_SNOWFLAKE)
        assert got.setup_emoji is None
        assert got.setup_emoji_fill == 40
        assert setup_emoji.names(got) == list(setup_emoji.DEFAULT_NAMES)

        settings.setup_emoji = "QD, what"
        settings.setup_emoji_fill = 12
        GuildSettingsDb.commit(settings)  # UPDATE path
        got = GuildSettingsDb.get(GUILD_SNOWFLAKE)
        assert (got.setup_emoji, got.setup_emoji_fill) == ("QD, what", 12)

        settings.setup_emoji = ""          # a cleared list stays cleared, not the default
        settings.setup_emoji_fill = 0
        GuildSettingsDb.commit(settings)
        got = GuildSettingsDb.get(GUILD_SNOWFLAKE)
        assert (got.setup_emoji, got.setup_emoji_fill) == ("", 0)
        assert setup_emoji.names(got) == []
        assert setup_emoji.fill(got) == 0
    finally:
        _exec("DELETE FROM guilds WHERE guild_id = %s", (GUILD_SNOWFLAKE,))


def test_a_row_written_without_the_columns_gets_the_defaults():
    """Code that does not know the columns (another branch) leaves them out."""
    try:
        _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)",
              (GUILD_SNOWFLAKE, "emoji live test"))
        got = GuildSettingsDb.get(GUILD_SNOWFLAKE)
        assert got.setup_emoji is None
        assert got.setup_emoji_fill == 40
    finally:
        _exec("DELETE FROM guilds WHERE guild_id = %s", (GUILD_SNOWFLAKE,))
