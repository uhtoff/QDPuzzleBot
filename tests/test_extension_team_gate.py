"""Nothing the chat extension can ask for crosses a hunt's team role.

The extension decides *which* chat to ask for from the addresses of the pages you
open, and that guess can be wrong. This file pins the thing that makes a wrong
guess harmless: every route the extension calls answers only for a hunt whose
team role the logged-in user holds. Each route is asked twice, by an OUTSIDER (in
the server, without the hunt's role) and by a MEMBER (with it), against the same
data. The outsider must get nothing of the hunt; the member must get it, which is
what proves the outsider's empty answer came from the gate and not from the test.

Visibility is the real ``hunt_visible``: only the user's Discord roles are faked.
If you add a route to the extension, add it here.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_web_app, start_patches, stop_patches

GUILD = 123                 # the server's snowflake
TEAM_ROLE = 77              # the hunt's team role
OUTSIDER = ({GUILD}, {GUILD: {1, 2}})            # in the server, not on the team
MEMBER = ({GUILD}, {GUILD: {1, TEAM_ROLE}})
STRANGER = (set(), {})                          # not even in the server

HUNT = {"id": 10, "uid": "SECRETUID", "name": "SECRET-HUNT", "url": "https://secret.example/hunt",
        "guild_id": 5, "role_id": TEAM_ROLE, "archived": 0, "channel_id": 900,
        "google_sheet_id": "SECRETSHEET", "solved_sheet_id": "SS", "sheet_mode": "files",
        "start_time": None, "solve_time": None, "url_sep": "-", "puzzle_prefix": None}
PUZZLE = {"id": 9, "hunt_id": 10, "name": "SECRET-PUZZLE", "solved": 0, "channel_id": 901,
          "url": "https://secret.example/hunt/puzzle/secret-puzzle", "sheet_url": "https://sheet/SECRET",
          "google_sheet_id": "PSHEET", "on_solved_sheet": 0, "google_page_id": 3,
          "mini_of": None}
GROUP = {"id": 3, "hunt_id": 10, "name": "SECRET-GROUP", "url": "https://secret.example/round",
         "target_puzzle_id": None, "solved": False, "chat_channel_id": 902}
MESSAGES = [{"id": 1, "content": "SECRET-MESSAGE", "author": "a"}]


@pytest.fixture
def ask():
    """ask(who, blueprint, method, path, json=None, **data_overrides) -> (status, body text, data mocks)."""
    patches = []

    async def run(who, blueprint, method, path, json=None, **data_overrides):
        # One set of fakes at a time: a test may ask more than once, and stacking a second
        # set over the first would leave the first one's fakes in place after the test.
        stop_patches(patches)
        patches.clear()
        d = SimpleNamespace(
            get_guilds_map=AsyncMock(return_value={5: {"guild_snowflake": GUILD}}),
            get_all_hunts=AsyncMock(return_value=[HUNT]),
            get_page_key_rows=AsyncMock(return_value=([PUZZLE], [])),
            # As the real query: only the hunts it is asked about.
            get_puzzle_urls_for_hunts=AsyncMock(side_effect=lambda ids: [PUZZLE] if 10 in ids else []),
            find_puzzle_by_sheet=AsyncMock(return_value={"puzzle": PUZZLE, "hunt": HUNT}),
            find_hunts_by_sheet=AsyncMock(return_value=[HUNT]),
            get_link_groups=AsyncMock(side_effect=lambda ids: [GROUP] if 10 in ids else []),
            find_group_by_id=AsyncMock(return_value={"group": GROUP, "hunt": HUNT}),
            find_puzzle_by_id=AsyncMock(return_value={"puzzle": PUZZLE, "hunt": HUNT}),
            get_hunt_by_uid=AsyncMock(return_value=HUNT),
            get_hunt_puzzles=AsyncMock(return_value=[PUZZLE]),
            get_all_tag_groups=AsyncMock(return_value=[]),
            attach_priorities=MagicMock(),      # PUZZLE is a row, not a board puzzle
            get_hunt_by_channel_id=AsyncMock(return_value=HUNT),
            get_hunt_for_puzzle=AsyncMock(return_value=HUNT),
            get_channel_messages=AsyncMock(return_value=MESSAGES),
            get_attachment_with_channel=AsyncMock(return_value={
                "channel_id": 901, "download_status": 1, "local_path": "x/SECRET.png",
                "content_type": "image/png", "filename": "SECRET.png"}),
            get_own_last_message_ids=AsyncMock(return_value={}),
            get_unread_counts=AsyncMock(return_value={}),
            get_messages_by_ids=AsyncMock(return_value={}),
            get_group_chats=AsyncMock(return_value=[
                {"id": 3, "name": "SECRET-GROUP", "chat_channel_id": 902}]),
        )
        vars(d).update(data_overrides)
        new = [patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
               patch("bot.web.api.resolve_membership", AsyncMock(return_value=who)),
               patch("bot.web.actions.resolve_membership", AsyncMock(return_value=who)),
               patch("bot.web.api._maybe_schedule_hunt_share", AsyncMock()),
               patch("bot.web.api.puzzle_location",
                     MagicMock(return_value=SimpleNamespace(url="https://sheet/SECRET"))),
               patch("bot.web.data._hunt_sheets_view", MagicMock())]
        new += [patch(f"bot.web.data.{name}", fn) for name, fn in vars(d).items()]
        start_patches(new)
        patches.extend(new)
        client = make_web_app(blueprint, cog=MagicMock()).test_client()
        resp = await (client.get(path) if method == "GET" else client.post(path, json=json or {}))
        return resp.status_code, (await resp.get_data(as_text=True)), d

    yield run
    stop_patches(patches)


# (label, method, path, json) -- the reads whose answer carries the hunt's data.
READS = [
    ("page keys", "GET", "/api/page-keys", None),
    ("puzzle by its sheet", "GET", "/api/puzzles/by-sheet?spreadsheet=PSHEET&gid=3", None),
    ("puzzle chat by id", "GET", "/api/puzzles/9/chat", None),
    ("hunt general chat", "GET", "/api/hunts/SECRETUID/chat", None),
    ("group chat", "GET", "/api/groups/3/chat", None),
    ("hunt puzzle list", "GET", "/api/hunts/SECRETUID/puzzles", None),
    ("channel messages", "GET", "/api/channels/901/messages?limit=50", None),
    ("picker: which hunt and puzzles", "POST", "/api/page-match",
     {"url": "https://secret.example/hunt/puzzle/secret-puzzle", "title": "x"}),
    ("picker: a named hunt", "POST", "/api/page-match",
     {"url": "https://secret.example/hunt/puzzle/secret-puzzle", "hunt_uid": "SECRETUID"}),
    ("unread list", "POST", "/api/hunts/SECRETUID/unread", {"baseline": "0", "read": {}}),
]


@pytest.mark.parametrize("label,method,path,body", READS, ids=[r[0] for r in READS])
@pytest.mark.parametrize("who", [OUTSIDER, STRANGER], ids=["outsider", "stranger"])
async def test_no_read_reveals_a_hunt_without_its_team_role(ask, who, label, method, path, body):
    status, text, d = await ask(who, "api", method, path, body)
    assert "SECRET" not in text, f"{label}: {text[:200]}"
    assert status in (200, 403, 404), (label, status)
    d.get_channel_messages.assert_not_awaited()
    d.get_hunt_puzzles.assert_not_awaited()


@pytest.mark.parametrize("label,method,path,body", READS, ids=[r[0] for r in READS])
async def test_the_same_read_answers_a_team_member(ask, label, method, path, body):
    status, text, _d = await ask(MEMBER, "api", method, path, body)
    assert status == 200, (label, status, text[:200])
    assert "SECRET" in text, f"{label}: the member got nothing, so the gate test proves nothing"


async def test_hunt_spreadsheet_lookup_needs_the_team_role(ask):
    # A tab of the hunt's own spreadsheet that is no puzzle's answers with the hunt's general chat.
    path = "/api/puzzles/by-sheet?spreadsheet=SECRETSHEET&hunt_sheets=1"
    for who, expect_secret in ((OUTSIDER, False), (STRANGER, False), (MEMBER, True)):
        status, text, d = await ask(who, "api", "GET", path,
                                    find_puzzle_by_sheet=AsyncMock(return_value=None))
        d.find_hunts_by_sheet.assert_awaited_once()      # the hunt-sheet branch, not a puzzle's
        assert ("SECRET" in text) is expect_secret, (who, status, text[:200])
        assert status == (200 if expect_secret else 404)
        if expect_secret:
            assert '"hunt_sheet":true' in text.replace(" ", "")


async def test_posting_a_message_needs_the_team_role(ask):
    gate = AsyncMock(return_value=("stopped after the hunt gate", 418))
    with patch("bot.web.api._member_channel_gate", gate):
        status, text, _ = await ask(OUTSIDER, "api", "POST", "/api/channels/901/messages", {"content": "hi"})
        assert (status, "SECRET" in text) == (404, False)
        gate.assert_not_awaited()                     # refused by the hunt's team role, before anything else
        status, _text, _ = await ask(MEMBER, "api", "POST", "/api/channels/901/messages", {"content": "hi"})
        assert status == 418                          # a member gets past it, to the channel check
        gate.assert_awaited_once()


async def test_linking_and_unlinking_a_puzzle_need_the_team_role(ask):
    # Both go through the route's first line, before the body is read.
    for body in ({"url": "https://x.example/p", "expected_url": ""},
                 {"unlink": True, "expected_url": PUZZLE["url"]}):
        for who in (OUTSIDER, STRANGER):
            status, text, _ = await ask(who, "actions", "POST", "/api/puzzles/9/link", body)
            assert (status, text.strip()) == (403, '{"error":"forbidden"}'), body


@pytest.mark.parametrize("who,allowed", [(OUTSIDER, False), (STRANGER, False), (MEMBER, True)],
                         ids=["outsider", "stranger", "member"])
async def test_the_link_routes_gate_answers_by_team_role(who, allowed):
    # The same gate, asked directly, so the member's "yes" is seen without the live bot the
    # rest of the route needs.
    from bot.web import actions
    app = make_web_app("actions", cog=MagicMock())
    with patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}), \
            patch("bot.web.actions.resolve_membership", AsyncMock(return_value=who)), \
            patch("bot.web.data.get_hunt_for_puzzle", AsyncMock(return_value=HUNT)), \
            patch("bot.web.data.get_guilds_map", AsyncMock(return_value={5: {"guild_snowflake": GUILD}})):
        async with app.test_request_context("/api/puzzles/9/link", method="POST"):
            ctx, err = await actions._visible_hunt_for_puzzle(9)
    assert (ctx is not None) is allowed
    assert (err is None) is allowed
    if allowed:
        assert ctx["hunt"]["uid"] == "SECRETUID"


async def test_linking_and_unlinking_a_group_need_the_team_role(ask):
    for body in ({"url": "https://x.example/p", "expected_url": ""},
                 {"unlink": True, "expected_url": GROUP["url"]}):
        for who in (OUTSIDER, STRANGER):
            status, text, _ = await ask(who, "actions", "POST", "/api/groups/3/link", body,
                                        get_hunt_for_tag_group=AsyncMock(return_value=HUNT))
            assert (status, text.strip()) == (403, '{"error":"forbidden"}'), body


async def test_an_attachment_needs_the_team_role(ask):
    status, text, _ = await ask(OUTSIDER, "api", "GET", "/api/attachments/4")
    assert (status, "SECRET" in text) == (403, False)
    with patch("bot.core.message_media.media_root", MagicMock(side_effect=RuntimeError("past the gate"))):
        status, _text, _ = await ask(MEMBER, "api", "GET", "/api/attachments/4")
    assert status == 500                              # a member gets past it, to the file itself


@pytest.mark.parametrize("who,visible", [(OUTSIDER, False), (STRANGER, False), (MEMBER, True)],
                         ids=["outsider", "stranger", "member"])
async def test_live_events_follow_the_team_role(who, visible):
    # The socket sends a message or board event only when these say so.
    from bot.web import api
    membership, roles = who
    with patch("bot.web.data.get_hunt_by_channel_id", AsyncMock(return_value=HUNT)), \
            patch("bot.web.data.get_hunt_by_uid", AsyncMock(return_value=HUNT)), \
            patch("bot.web.data.get_guilds_map", AsyncMock(return_value={5: {"guild_snowflake": GUILD}})):
        assert await api._channel_messages_visible(901, membership, roles) is visible
        assert await api._board_event_visible({"uid": "SECRETUID"}, membership, roles) is visible


async def _only_a_groups_chat(sql, params=()):
    """As the database answers for channel 902: no puzzle's, not a hunt's
    general channel, a group's chat."""
    return HUNT if "tg.chat_channel_id" in sql and params == (902,) else None


@pytest.mark.parametrize("who,allowed", [(OUTSIDER, False), (STRANGER, False), (MEMBER, True)],
                         ids=["outsider", "stranger", "member"])
async def test_a_groups_general_chat_follows_the_team_role(ask, who, allowed):
    """Read, reply, attachment and unread, with the real channel-to-hunt lookup, so it
    is the chat's own path that is gated. Live events have their own gate (below)."""
    from bot.web import api, data
    real_lookup = data.get_hunt_by_channel_id
    chat = dict(get_hunt_by_channel_id=real_lookup, fetch_one=_only_a_groups_chat)

    status, text, d = await ask(who, "api", "GET", "/api/channels/902/messages", **chat)
    assert (status, "SECRET" in text) == ((200, True) if allowed else (404, False))
    assert d.get_channel_messages.await_count == int(allowed)

    gate = AsyncMock(return_value=("stopped after the hunt gate", 418))
    with patch("bot.web.api._member_channel_gate", gate):
        status, _text, _ = await ask(who, "api", "POST", "/api/channels/902/messages",
                                     {"content": "hi"}, **chat)
    assert status == (418 if allowed else 404)
    assert gate.await_count == int(allowed)

    attachment = AsyncMock(return_value={
        "channel_id": 902, "download_status": 1, "local_path": "x/SECRET.png",
        "content_type": "image/png", "filename": "SECRET.png"})
    with patch("bot.core.message_media.media_root",
               MagicMock(side_effect=RuntimeError("past the gate"))):
        status, text, _ = await ask(who, "api", "GET", "/api/attachments/4",
                                    get_attachment_with_channel=attachment, **chat)
    # A member gets past the gate, to the file itself.
    assert status == (500 if allowed else 403)
    assert allowed or "SECRET" not in text

    status, text, d = await ask(who, "api", "POST", "/api/hunts/SECRETUID/unread",
                                {"baseline": "0", "read": {}}, **chat)
    assert ("SECRET-GROUP (general)" in text) is allowed
    assert d.get_group_chats.await_count == int(allowed)

    membership, roles = who
    with patch("bot.web.data.fetch_one", _only_a_groups_chat), \
            patch("bot.web.data.get_guilds_map",
                  AsyncMock(return_value={5: {"guild_snowflake": GUILD}})):
        assert await api._channel_messages_visible(902, membership, roles) is allowed


@pytest.mark.parametrize("can_view", [True, False], ids=["can-view", "cannot-view"])
async def test_a_groups_chats_live_events_follow_the_channel_permission(can_view):
    # The websocket's gate for a message, an edit or a delete: Discord's own view of the chat.
    from bot.web import api
    member = MagicMock()
    chat = MagicMock()
    chat.permissions_for.return_value = SimpleNamespace(view_channel=can_view)
    guild = MagicMock()
    guild.get_channel.side_effect = lambda cid: chat if cid == 902 else None
    app = make_web_app("api", cog=MagicMock(), get_guild=guild)
    with patch("bot.web.api.get_or_fetch_member", AsyncMock(return_value=member)):
        async with app.app_context():
            event = {"type": "message", "channel_id": "902", "guild_id": GUILD}
            assert await api._activity_event_visible(event, 1, GUILD) is can_view
    chat.permissions_for.assert_called_once_with(member)


async def test_a_groups_chat_in_an_archived_hunt_is_read_only(ask):
    from bot.web import data
    archived = {**HUNT, "archived": 1}

    async def chat_of_an_archived_hunt(sql, params=()):
        return archived if "tg.chat_channel_id" in sql else None

    with patch("bot.web.api._member_channel_gate", AsyncMock()) as gate:
        status, text, _ = await ask(
            MEMBER, "api", "POST", "/api/channels/902/messages", {"content": "hi"},
            get_hunt_by_channel_id=data.get_hunt_by_channel_id,
            fetch_one=chat_of_an_archived_hunt)
    assert (status, "archived" in text) == (403, True)
    gate.assert_not_awaited()
