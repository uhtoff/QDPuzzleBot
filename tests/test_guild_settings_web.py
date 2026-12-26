"""Dashboard parity for the guild-scoped settings.

`!set_admin_roles` / `!set_organiser_roles` / `!show_auth_roles` and
`!update_settings` had no web equivalent, and no guild-scoped surface existed to
hang one on. These cover the two routes behind the new settings page.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_web_app, start_patches, stop_patches

GUILD_ROW_ID = 1
SNOWFLAKE = 123
RUNNERS_ID = 700
HELPERS_ID = 800
IMPOSTOR_ID = 999
EVERYONE_ID = 1000
FOREIGN_ID = 555_555_555_555_555_555


def _roles():
    return [
        SimpleNamespace(id=EVERYONE_ID, name="everyone"),
        SimpleNamespace(id=RUNNERS_ID, name="Hunt Runners"),
        SimpleNamespace(id=HELPERS_ID, name="Hunt Helpers"),
        SimpleNamespace(id=IMPOSTOR_ID, name="admin"),
    ]


@pytest.fixture
def web():
    guild = SimpleNamespace(id=SNOWFLAKE, name="Team A", roles=_roles(), categories=[
        SimpleNamespace(name="Voice", position=4), SimpleNamespace(name="General", position=0)],
        emojis=[SimpleNamespace(name="solved"), SimpleNamespace(name="QD"),
                SimpleNamespace(name="what")])
    app = make_web_app("actions", cog=MagicMock(), get_guild=guild)

    settings = SimpleNamespace(
        id=3, guild_id=SNOWFLAKE, guild_name="Team A", website_url="",
        discord_bot_channel="bot-commands", discord_bot_emoji="",
        discord_use_voice_channels=False,
        drive_parent_id="DRIVE1",
        admin_role_ids=str(RUNNERS_ID), organiser_role_ids=str(HELPERS_ID),
        template_link="https://discord.new/old", multi_team_category="general",
        archive_category="", setup_emoji="what, solved", setup_emoji_fill=40,
    )
    db = MagicMock()
    db.get.return_value = settings
    db.get_cached.return_value = settings
    # Not a team server unless a test says so (and never the real database).
    hunts = MagicMock()
    hunts.live_team_hunt_for_guild.return_value = None
    audit = AsyncMock()

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions.HuntJsonDb", hunts),
        patch("bot.web.actions.require_admin", AsyncMock(return_value=None)),
        patch("bot.web.actions.web_data.get_guilds_map", AsyncMock(return_value={
            GUILD_ROW_ID: {"guild_snowflake": SNOWFLAKE, "guild_name": "Team A",
                           "website_url": ""},
        })),
        patch("bot.web.actions.resolve_member_role_ids",
              AsyncMock(return_value={EVERYONE_ID, RUNNERS_ID})),
        patch("bot.store.GuildSettingsDb", db),
        patch("bot.web.actions.GuildSettingsDb", db),
        patch("bot.web.actions._audit", audit),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), db=db, settings=settings,
                              guild=guild, hunts=hunts, audit=audit, bot=app.bot)
    finally:
        stop_patches(patches)


# ------------------------------------------------------------------ GET

async def test_get_returns_settings_and_roles(web):
    resp = await web.client.get(f"/api/guilds/{GUILD_ROW_ID}/settings")
    assert resp.status_code == 200
    body = await resp.get_json()
    assert body["settings"]["discord_bot_channel"] == "bot-commands"
    assert body["settings"]["drive_parent_id"] == "DRIVE1"
    assert {r["name"] for r in body["roles"]} == {
        "everyone", "Hunt Runners", "Hunt Helpers", "admin"}


async def test_every_discord_id_crosses_the_wire_as_a_string(web):
    """Role and guild snowflakes are 64-bit and exceed JS's safe integer range;
    a number here silently loses precision in the browser."""
    resp = await web.client.get(f"/api/guilds/{GUILD_ROW_ID}/settings")
    body = await resp.get_json()
    assert all(isinstance(r["id"], str) for r in body["roles"])
    assert isinstance(body["guild"]["guild_snowflake"], str)
    assert all(isinstance(i, str) for i in body["settings"]["admin_role_ids"])
    assert all(isinstance(i, str) for i in body["tiers"]["admin"]["role_ids"])
    assert all(isinstance(i, str) for i in body["your_role_ids"])


async def test_get_reports_each_tier_pinned_state_separately(web):
    web.settings.organiser_role_ids = ""      # pinned admin, unpinned organiser
    resp = await web.client.get(f"/api/guilds/{GUILD_ROW_ID}/settings")
    body = await resp.get_json()
    assert body["tiers"]["admin"]["pinned"] is True
    assert body["tiers"]["organiser"]["pinned"] is False
    # An unpinned tier resolves by NAME, so its effective ids come from the role
    # names — the organiser tier has no Organiser-named role here, so it is empty
    # (that emptiness is what the page warns about: the tier is open to everyone).
    assert body["tiers"]["organiser"]["role_ids"] == []
    assert body["tiers"]["admin"]["role_ids"] == [str(RUNNERS_ID)]


async def test_get_refuses_a_non_admin(web):
    with patch("bot.web.actions.require_admin",
               AsyncMock(return_value=({"error": "insufficient_role"}, 403))):
        resp = await web.client.get(f"/api/guilds/{GUILD_ROW_ID}/settings")
    assert resp.status_code == 403


async def test_get_404s_an_unknown_guild(web):
    resp = await web.client.get("/api/guilds/99/settings")
    assert resp.status_code == 404


# ------------------------------------------------------------------ PATCH

async def _patch(web, body):
    return await web.client.patch(f"/api/guilds/{GUILD_ROW_ID}/settings", json=body)


async def test_patch_stores_role_ids(web):
    resp = await _patch(web, {"admin_role_ids": [str(RUNNERS_ID), str(HELPERS_ID)]})
    assert resp.status_code == 200
    assert set(web.settings.admin_role_ids.split(",")) == {
        str(RUNNERS_ID), str(HELPERS_ID)}
    web.db.commit.assert_called_once_with(web.settings)


async def test_patch_stores_the_other_settings(web):
    resp = await _patch(web, {"discord_bot_channel": "puzzle-bot",
                              "discord_use_voice_channels": True})
    assert resp.status_code == 200
    assert web.settings.discord_bot_channel == "puzzle-bot"
    assert web.settings.discord_use_voice_channels is True


async def test_get_includes_template_link(web):
    resp = await web.client.get(f"/api/guilds/{GUILD_ROW_ID}/settings")
    assert (await resp.get_json())["settings"]["template_link"] == "https://discord.new/old"


async def test_patch_template_link_stores_canonical(web):
    resp = await _patch(web, {"template_link": "discord.new/abc"})
    assert resp.status_code == 200
    assert web.settings.template_link == "https://discord.new/abc"
    web.db.commit.assert_called_once_with(web.settings)


async def test_patch_template_link_rejects_bad(web):
    resp = await _patch(web, {"template_link": "https://evil.example/discord.new/abc"})
    assert resp.status_code == 400
    assert await resp.get_json() == {"error": "bad_value", "field": "template_link"}
    assert web.settings.template_link == "https://discord.new/old"
    web.db.commit.assert_not_called()


async def test_get_includes_the_pinned_emoji_the_fill_and_the_servers_emoji(web):
    body = await (await web.client.get(f"/api/guilds/{GUILD_ROW_ID}/settings")).get_json()
    assert body["settings"]["setup_emoji"] == ["what", "solved"]
    assert body["settings"]["setup_emoji_fill"] == 40
    assert body["emoji"] == ["QD", "solved", "what"]


async def test_get_gives_a_hub_that_never_set_a_list_the_default(web):
    web.settings.setup_emoji = None
    body = await (await web.client.get(f"/api/guilds/{GUILD_ROW_ID}/settings")).get_json()
    assert body["settings"]["setup_emoji"][:6] == [
        "backsolved", "solved", "presolved", "skipped", "what", "QD"]
    assert len(body["settings"]["setup_emoji"]) == 17


async def test_patch_setup_emoji_stores_the_names_in_order(web):
    resp = await _patch(web, {"setup_emoji": ["QD", "what"], "setup_emoji_fill": 35})
    assert resp.status_code == 200
    assert web.settings.setup_emoji == "QD, what"
    assert web.settings.setup_emoji_fill == 35
    web.db.commit.assert_called_once()


async def test_patch_setup_emoji_refuses_a_name_the_server_has_no_emoji_for(web):
    # `qd` differs from the server's `QD` only in case: a different emoji.
    resp = await _patch(web, {"setup_emoji": ["solved", "qd"]})
    assert resp.status_code == 400
    assert await resp.get_json() == {"error": "unknown_emoji", "field": "setup_emoji",
                                     "names": ["qd"]}
    assert web.settings.setup_emoji == "what, solved"
    web.db.commit.assert_not_called()


async def test_patch_setup_emoji_empty_list_clears(web):
    resp = await _patch(web, {"setup_emoji": []})
    assert resp.status_code == 200
    assert web.settings.setup_emoji == ""


@pytest.mark.parametrize("bad", [51, -1, 4.5, "40", True, None])
async def test_patch_setup_emoji_fill_rejects_anything_but_0_to_50(web, bad):
    resp = await _patch(web, {"setup_emoji_fill": bad})
    assert resp.status_code == 400
    assert await resp.get_json() == {"error": "bad_value", "field": "setup_emoji_fill"}
    assert web.settings.setup_emoji_fill == 40
    web.db.commit.assert_not_called()


async def test_patch_without_the_emoji_keys_leaves_them_alone(web):
    resp = await _patch(web, {"drive_parent_id": "X"})
    assert resp.status_code == 200
    assert web.settings.setup_emoji == "what, solved"
    assert web.settings.setup_emoji_fill == 40


async def test_patch_template_link_empty_clears(web):
    resp = await _patch(web, {"template_link": "  "})
    assert resp.status_code == 200
    assert web.settings.template_link == ""
    web.db.commit.assert_called_once_with(web.settings)


async def test_partial_patch_does_not_blank_untouched_columns(web):
    """GuildSettingsDb.commit writes EVERY column, so the route must
    load-modify-save; building a fresh row would wipe the rest of the guild's
    settings on any partial update."""
    await _patch(web, {"discord_bot_channel": "puzzle-bot"})
    assert web.settings.drive_parent_id == "DRIVE1"
    assert web.settings.admin_role_ids == str(RUNNERS_ID)


async def test_patch_rejects_unknown_keys(web):
    resp = await _patch(web, {"guild_name": "Renamed"})
    assert resp.status_code == 400
    web.db.commit.assert_not_called()


async def test_patch_rejects_a_role_not_in_this_guild(web):
    """A role id from another server must not be storable — it would gate the
    tier on something nobody here can hold."""
    resp = await _patch(web, {"admin_role_ids": [str(FOREIGN_ID)]})
    assert resp.status_code == 400
    web.db.commit.assert_not_called()


async def test_patch_refuses_to_lock_the_caller_out(web):
    """Mirrors !set_admin_roles: storing admin ids the caller does not hold leaves
    nobody able to undo it. The caller holds RUNNERS, not HELPERS."""
    resp = await _patch(web, {"admin_role_ids": [str(HELPERS_ID)]})
    assert resp.status_code == 400
    body = await resp.get_json()
    assert body["error"] == "would_lock_you_out"
    web.db.commit.assert_not_called()


async def test_patch_allows_clearing_back_to_name_matching(web):
    """The empty list is the documented escape hatch, not a lockout."""
    resp = await _patch(web, {"admin_role_ids": []})
    assert resp.status_code == 200
    assert web.settings.admin_role_ids == ""


async def test_patch_organiser_roles_skips_the_lockout_guard(web):
    """The organiser tier cannot lock an admin out — an admin is an organiser."""
    resp = await _patch(web, {"organiser_role_ids": [str(HELPERS_ID)]})
    assert resp.status_code == 200
    assert web.settings.organiser_role_ids == str(HELPERS_ID)


async def test_patch_refuses_a_non_admin(web):
    with patch("bot.web.actions.require_admin",
               AsyncMock(return_value=({"error": "insufficient_role"}, 403))):
        resp = await _patch(web, {"discord_bot_channel": "x"})
    assert resp.status_code == 403
    web.db.commit.assert_not_called()


# --- The admin-tier pinned flag on the guild list -----------------------------
# The dashboard banner needs to know, without fetching each guild's settings,
# whether a guild it administers still has an UNPINNED ADMIN tier. Only admin:
# an unpinned organiser tier is a legitimate steady state (the small-team
# convenience), and nagging about it would train people to ignore the banner.

@pytest.fixture
def guilds_list_web():
    guild = SimpleNamespace(id=SNOWFLAKE, name="Team A", roles=_roles())
    app = make_web_app("api", cog=MagicMock(), get_guild=guild)
    settings = SimpleNamespace(admin_role_ids="", organiser_role_ids="")
    db = MagicMock()
    db.get.return_value = settings
    db.get_cached.return_value = settings
    guild_row = {"guild_snowflake": SNOWFLAKE, "guild_name": "Team A",
                 "website_url": "", "use_voice_channels": False}
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.api.resolve_membership",
              AsyncMock(return_value=({SNOWFLAKE}, {SNOWFLAKE: {RUNNERS_ID}}))),
        patch("bot.web.api.user_can_manage", AsyncMock(return_value=True)),
        patch("bot.web.api.data.get_guilds_map", AsyncMock(return_value={
            GUILD_ROW_ID: guild_row,
        })),
        patch("bot.store.GuildSettingsDb", db),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), settings=settings,
                              guild_row=guild_row)
    finally:
        stop_patches(patches)


async def test_guild_list_flags_an_unpinned_admin_tier(guilds_list_web):
    resp = await guilds_list_web.client.get("/api/guilds?admin=1")
    body = await resp.get_json()
    assert body["guilds"][0]["admin_tier_pinned"] is False


async def test_guild_list_flags_a_pinned_admin_tier(guilds_list_web):
    guilds_list_web.settings.admin_role_ids = str(RUNNERS_ID)
    resp = await guilds_list_web.client.get("/api/guilds?admin=1")
    body = await resp.get_json()
    assert body["guilds"][0]["admin_tier_pinned"] is True


async def test_guild_list_does_not_flag_the_organiser_tier(guilds_list_web):
    """An unpinned organiser tier is a legitimate steady state, so it must not
    reach the banner."""
    guilds_list_web.settings.admin_role_ids = str(RUNNERS_ID)
    guilds_list_web.settings.organiser_role_ids = ""
    resp = await guilds_list_web.client.get("/api/guilds?admin=1")
    body = await resp.get_json()
    assert body["guilds"][0]["admin_tier_pinned"] is True
    assert "organiser_tier_pinned" not in body["guilds"][0]


# ------------------------------------------------- multi_team_category (hub)

async def test_get_includes_the_multi_team_category_and_the_category_names(web):
    body = await (await web.client.get(f"/api/guilds/{GUILD_ROW_ID}/settings")).get_json()
    assert body["settings"]["multi_team_category"] == "general"
    assert body["categories"] == ["General", "Voice"]   # channel-list order


async def test_patch_multi_team_category_is_trimmed_and_blank_means_top_level(web):
    assert (await _patch(web, {"multi_team_category": "  Hunts "})).status_code == 200
    assert web.settings.multi_team_category == "Hunts"
    assert (await _patch(web, {"multi_team_category": " "})).status_code == 200
    assert web.settings.multi_team_category == ""


@pytest.mark.parametrize("bad", [None, 3, True, "x" * 101])
async def test_patch_multi_team_category_rejects_bad(web, bad):
    resp = await _patch(web, {"multi_team_category": bad})
    assert resp.status_code == 400
    assert await resp.get_json() == {"error": "bad_value", "field": "multi_team_category"}
    assert web.settings.multi_team_category == "general"


async def test_archive_category_round_trips_and_is_validated(web):
    body = await (await web.client.get(f"/api/guilds/{GUILD_ROW_ID}/settings")).get_json()
    assert body["settings"]["archive_category"] == ""
    assert (await _patch(web, {"archive_category": " Old hunts "})).status_code == 200
    assert web.settings.archive_category == "Old hunts"
    resp = await _patch(web, {"archive_category": 5})
    assert resp.status_code == 400
    assert await resp.get_json() == {"error": "bad_value", "field": "archive_category"}
    assert web.settings.archive_category == "Old hunts"


@pytest.mark.parametrize("on", [True, False])
async def test_guild_list_carries_the_servers_voice_default(guilds_list_web, on):
    """The New hunt form starts its voice checkbox from this, as !hunt does."""
    guilds_list_web.guild_row["use_voice_channels"] = on
    body = await (await guilds_list_web.client.get("/api/guilds?admin=1")).get_json()
    assert body["guilds"][0]["voice_per_puzzle_default"] is on


# ------------------------------------------------- Copy emoji from the hub
# Web equivalent of !copy_emoji: only on a team server linked to a hub, started
# in the background (as setup does), the summary posted in #bot-commands.

HUB_SNOWFLAKE = 900


def _linked(web, *, channels=("general", "bot-commands"), hub_row=True):
    """Make the fixture's server a team server of a hub the bot can see.
    Returns (hub, hub_row, the #bot-commands channel or None)."""
    from bot.core import setup_emoji

    hunt = MagicMock(roster_role_id=70)
    hunt.name = "Big Hunt"
    web.hunts.live_team_hunt_for_guild.return_value = hunt
    hub = SimpleNamespace(id=HUB_SNOWFLAKE, name="The Hub")
    row = SimpleNamespace(setup_emoji="solved", setup_emoji_fill=40) if hub_row else None
    web.db.get.side_effect = lambda gid: row if gid == HUB_SNOWFLAKE else web.settings
    web.guild.text_channels = [SimpleNamespace(name=n) for n in channels]
    bot_channel = next((c for c in web.guild.text_channels if c.name == "bot-commands"), None)
    # The conftest guard's mock: reset so each test counts only its own calls.
    setup_emoji.schedule_copy.reset_mock()
    return hub, row, bot_channel


async def _copy(web, *, roster="hub"):
    """POST the route. *roster* is the server the hub role is found on (None =
    the role is not on any server the bot shares)."""
    role = SimpleNamespace(guild=roster) if roster is not None else None
    with patch("bot.core.role_panel.find_roster_role", return_value=role) as find:
        resp = await web.client.post(f"/api/guilds/{GUILD_ROW_ID}/copy-emoji")
    return resp, find


def _nothing_started(web):
    from bot.core import setup_emoji

    setup_emoji.schedule_copy.assert_not_called()
    web.audit.assert_not_awaited()


async def test_get_says_whether_emoji_can_be_copied_from_a_hub(web):
    body = await (await web.client.get(f"/api/guilds/{GUILD_ROW_ID}/settings")).get_json()
    assert body["can_copy_emoji"] is False

    web.hunts.live_team_hunt_for_guild.return_value = MagicMock()
    body = await (await web.client.get(f"/api/guilds/{GUILD_ROW_ID}/settings")).get_json()
    assert body["can_copy_emoji"] is True
    web.hunts.live_team_hunt_for_guild.assert_called_with(SNOWFLAKE)


async def test_copy_emoji_starts_one_background_copy_and_replies_at_once(web):
    from bot.core import setup_emoji

    hub, hub_row, bot_channel = _linked(web)
    copy = AsyncMock()
    with patch("bot.core.setup_emoji.copy_from_hub", copy), \
         patch("bot.core.setup_emoji.copy_and_post", copy):
        resp, find = await _copy(web, roster=hub)

    assert resp.status_code == 202
    assert await resp.get_json() == {"ok": True, "started": True, "hub": "The Hub",
                                     "channel": "bot-commands"}
    # Scheduled once, to this server from its hunt's hub, posting in #bot-commands...
    setup_emoji.schedule_copy.assert_called_once_with(
        web.bot, hub, web.guild, hub_row, bot_channel)
    find.assert_called_once_with(web.bot, 70)
    web.hunts.live_team_hunt_for_guild.assert_called_with(SNOWFLAKE)
    # ...and the copy itself is never awaited on the way to the reply.
    copy.assert_not_awaited()
    web.audit.assert_awaited_once()
    assert web.audit.await_args.args[0] == "copy_emoji"


async def test_copy_emoji_refuses_a_server_not_linked_to_a_hub(web):
    _linked(web)
    web.hunts.live_team_hunt_for_guild.return_value = None
    resp, _ = await _copy(web)
    assert resp.status_code == 409
    assert await resp.get_json() == {"error": "not_linked_to_hub"}
    _nothing_started(web)


async def test_copy_emoji_refuses_when_the_hub_cannot_be_found(web):
    _linked(web)
    resp, _ = await _copy(web, roster=None)
    assert resp.status_code == 503
    body = await resp.get_json()
    assert body["error"] == "hub_unavailable"
    assert "can't find the hub for Big Hunt" in body["message"]
    _nothing_started(web)


async def test_copy_emoji_refuses_when_the_hub_has_no_settings_row(web):
    hub, _, _ = _linked(web, hub_row=False)
    resp, _ = await _copy(web, roster=hub)
    assert resp.status_code == 503
    assert (await resp.get_json())["error"] == "hub_unavailable"
    _nothing_started(web)


async def test_copy_emoji_refuses_when_the_bot_is_not_on_the_server(web):
    hub, _, _ = _linked(web)
    web.bot.get_guild.return_value = None
    resp, _ = await _copy(web, roster=hub)
    assert resp.status_code == 503
    assert await resp.get_json() == {"error": "bot_unavailable"}
    _nothing_started(web)


async def test_copy_emoji_refuses_with_no_bot_commands_channel_to_post_in(web):
    hub, _, _ = _linked(web, channels=("general", "lobby"))
    resp, _ = await _copy(web, roster=hub)
    assert resp.status_code == 409
    assert await resp.get_json() == {"error": "no_bot_channel"}
    _nothing_started(web)


async def test_copy_emoji_refuses_while_a_copy_to_that_server_is_running(web, monkeypatch):
    from bot.core import setup_emoji

    hub, _, _ = _linked(web)
    monkeypatch.setattr(setup_emoji, "_COPYING", {SNOWFLAKE})
    resp, _ = await _copy(web, roster=hub)
    assert resp.status_code == 409
    assert await resp.get_json() == {"error": "already_copying",
                                     "message": setup_emoji.ALREADY_COPYING}
    _nothing_started(web)

    # A copy running to ANOTHER server does not block this one.
    monkeypatch.setattr(setup_emoji, "_COPYING", {SNOWFLAKE + 1})
    resp, _ = await _copy(web, roster=hub)
    assert resp.status_code == 202
    setup_emoji.schedule_copy.assert_called_once()


async def test_copy_emoji_refuses_someone_the_command_would_refuse(web):
    """!copy_emoji needs the Admin tier on the team server; so does the route."""
    hub, _, _ = _linked(web)
    with patch("bot.web.actions.require_admin",
               AsyncMock(return_value=({"error": "insufficient_role"}, 403))) as gate:
        resp, _ = await _copy(web, roster=hub)
    assert resp.status_code == 403
    gate.assert_awaited_once_with(SNOWFLAKE)   # checked on the team server itself
    _nothing_started(web)
