"""Web request metrics: route label, status, and guild/hunt attribution."""
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from prometheus_client import generate_latest

from bot.core import metrics, usage

# A directory with no index.html, so the app serves the API only.
_NO_SPA_BUILD = Path(__file__).resolve().parent / "no-spa-build-for-metrics-tests"


def _app():
    from bot.web import create_app
    bot = MagicMock()
    bot.get_cog.return_value = None
    with patch("bot.web.config") as cfg:
        cfg.web_session_secret = "x" * 40
        cfg.web_oauth_redirect_uri = "https://example.test/cb"
        cfg.web_attachment_max_bytes = 1024
        # Never the real frontend/dist: when a build exists, its SPA catch-all
        # route would claim unmatched paths and these tests would see its label.
        cfg.web_frontend_dist = str(_NO_SPA_BUILD)
        return create_app(bot)


def _sample(**labels):
    return metrics.WEB_REQUESTS.labels(**labels)._value.get()


def _api_patches(hunt):
    return [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.api.current_user", return_value={"id": 1}),
        patch("bot.web.api.data.get_hunt_by_uid", AsyncMock(return_value=hunt)),
        patch("bot.web.api.resolve_membership", AsyncMock(return_value=({}, {}))),
        patch("bot.web.api.data.get_guilds_map",
              AsyncMock(return_value={1: {"guild_snowflake": 555}})),
        patch("bot.web.api.hunt_visible", return_value=True),
        patch("bot.web.api.data.get_hunt_puzzles", AsyncMock(return_value=[])),
        patch("bot.web.api.data.get_rollups_by_tag_group", AsyncMock(return_value={})),
        patch("bot.web.api.data.get_all_tag_groups", AsyncMock(return_value=[])),
        patch("bot.web.api.data.get_hunt_sheets", AsyncMock(return_value=[])),
        patch("bot.web.api.data.build_board", return_value=[]),
        patch("bot.web.api.user_can_manage", AsyncMock(return_value=False)),
        patch("bot.web.api._maybe_schedule_hunt_share", AsyncMock()),
        patch("bot.web.api.bot_app", return_value=MagicMock()),
        patch("bot.web.api.MultiTeamDb.for_hunt", return_value=None),
        patch("bot.web.api.organiser_gate_active", return_value=True),
    ]


async def _get(path, hunt, visible=True):
    app = _app()
    ps = _api_patches(hunt) + [patch("bot.web.api.hunt_visible", return_value=visible)]
    for p in ps:
        p.start()
    try:
        return await app.test_client().get(path)
    finally:
        for p in reversed(ps):
            p.stop()


async def test_visible_hunt_route_counted_with_guild_and_hunt():
    resp = await _get("/api/hunts/mtr5a", {
        "id": 3, "uid": "mtr5a", "name": "Hunt", "url": "http://x", "archived": False,
        "guild_id": 1, "role_id": 0, "google_sheet_id": None, "solved_sheet_id": None})
    assert resp.status_code == 200
    assert ('guild="555",hunt="mtr5a",route="/api/hunts/<uid>",status="200"'
            in generate_latest().decode())


async def test_unknown_hunt_uid_mints_no_series():
    resp = await _get("/api/hunts/zzzzzz", None)
    assert resp.status_code == 404
    text = generate_latest().decode()
    assert 'hunt="zzzzzz"' not in text
    assert 'route="/api/hunts/<uid>"' in text


async def test_invisible_hunt_leaves_hunt_label_none():
    await _get("/api/hunts/hidden1", {"id": 4, "uid": "hidden1", "guild_id": 1}, visible=False)
    assert 'hunt="hidden1"' not in generate_latest().decode()


async def test_unmatched_path_uses_fixed_route_label():
    await _app().test_client().get("/api/does-not-exist-123")
    text = generate_latest().decode()
    assert "does-not-exist-123" not in text
    assert 'route="unmatched"' in text


async def test_unhandled_exception_counted_as_500():
    app = _app()

    @app.route("/boom-metrics")
    async def boom():
        raise RuntimeError("x")

    resp = await app.test_client().get("/boom-metrics")
    assert resp.status_code == 500
    assert 'route="/boom-metrics",status="500"' in generate_latest().decode()


async def test_labels_do_not_leak_between_requests():
    await _get("/api/hunts/leak1", {"id": 5, "uid": "leak1", "guild_id": 1})
    resp = await _app().test_client().get("/api/does-not-exist-123")
    assert resp.status_code == 404
    assert 'guild="none",hunt="none",route="unmatched"' in generate_latest().decode()


async def test_require_organiser_sets_guild_only_on_success():
    from bot.web import actions
    app = _app()
    with patch("bot.web.actions.current_user", return_value={"id": 1}), \
         patch("bot.web.actions.resolve_member_role_ids", AsyncMock(return_value={1})), \
         patch("bot.web.actions.organiser_tier_bypassed", return_value=True):
        async with app.test_request_context("/x"):
            assert await actions.require_organiser(777) is None
            assert usage.current_labels() == ("777", "none")
    with patch("bot.web.actions.current_user", return_value={"id": 1}), \
         patch("bot.web.actions.resolve_member_role_ids", AsyncMock(return_value=None)):
        async with app.test_request_context("/x"):
            usage.set_current()
            res = await actions.require_organiser(888)
            assert res is not None
            assert usage.current_labels() == ("none", "none")


async def test_require_organiser_and_admin_keep_the_hunt_label():
    from bot.web import actions
    app = _app()
    with patch("bot.web.actions.current_user", return_value={"id": 1}), \
         patch("bot.web.actions.resolve_member_role_ids", AsyncMock(return_value={1})), \
         patch("bot.web.actions.organiser_tier_bypassed", return_value=True):
        async with app.test_request_context("/x"):
            usage.set_current(guild="777", hunt="huntA")
            assert await actions.require_organiser(777) is None
            assert usage.current_labels() == ("777", "huntA")
            usage.set_current(guild="777", hunt="huntA")
            assert await actions.require_admin(777) is None
            assert usage.current_labels() == ("777", "huntA")


def test_hunt_row_label():
    assert usage.hunt_row_label({"id": 4, "uid": "abc"}) == "abc"
    assert usage.hunt_row_label({"id": 4, "uid": ""}) == "id:4"
    assert usage.hunt_row_label({"id": 9, "uid": None}) == "id:9"
