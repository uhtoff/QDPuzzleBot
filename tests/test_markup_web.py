"""Markup serialisation and routes."""
import json
from types import SimpleNamespace

from bot.web import data as web_data


def _mark(**kw):
    row = dict(id=9, media_id=7, kind="pen",
               shape=json.dumps({"points": [[0.1, 0.2], [0.3, 0.4]]}),
               style=json.dumps({"colour": "#e03131", "width": 0.004,
                                 "opacity": 1, "arrow": False}),
               text=None, created_at=None)
    row.update(kw)
    return SimpleNamespace(**row)


def test_a_mark_serialises_its_shape_and_style_as_objects():
    """Both columns are parsed back rather than passed through as strings, so
    the viewer never double-decodes — same contract as region_to_json."""
    out = web_data.mark_to_json(_mark())
    assert out["shape"]["points"] == [[0.1, 0.2], [0.3, 0.4]]
    assert out["style"]["colour"] == "#e03131"
    assert out["kind"] == "pen"
    assert out["text"] is None


def test_a_text_mark_serialises_its_text():
    out = web_data.mark_to_json(_mark(kind="text", text="ROT13"))
    assert out["text"] == "ROT13"


from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_hunt, make_hunt_ctx, make_web_app, start_patches, stop_patches


def _media(id=7, hunt_id=10):
    return SimpleNamespace(id=id, hunt_id=hunt_id, width=1200, height=900,
                           tile_status="none", tile_levels=0)


@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.notifier.board_changed = AsyncMock()
    app = make_web_app("actions", cog=cog)

    ctx = make_hunt_ctx()
    mdb, hdb = MagicMock(), MagicMock()
    mdb.get_by_id.return_value = _media()
    hdb.get_by_attr.return_value = make_hunt(id=10)

    service = MagicMock()
    service.create_mark.return_value = _mark()
    service.update_mark.return_value = _mark()

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_by_uid", AsyncMock(return_value=(ctx, None))),
        patch("bot.store.MediaJsonDb", mdb),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.core.markup.create_mark", service.create_mark),
        patch("bot.core.markup.update_mark", service.update_mark),
        patch("bot.core.markup.delete_mark", service.delete_mark),
        # Phase 4: _push_board was replaced by _notify_board, which publishes
        # straight to events.publish rather than through cog.service.notifier
        # -- the board-push assertions below patch this instead of the cog.
        patch("bot.web.actions.events.publish"),
        # Change numbers start from the process's start time; pin them, and
        # start every test from none issued.
        patch("bot.web.events._MARKUP_SEQ_BASE", 1000),
        patch.dict("bot.web.events._markup_seq", clear=True),
    ]
    mocks = start_patches(patches)
    pub = mocks[-3]
    try:
        yield app, service, ctx, mdb, cog, pub
    finally:
        stop_patches(patches)


#: The one event a mark change publishes. Not a "board" event: the board,
#: evidence and image lists carry nothing about ink, and a board event makes
#: every dashboard in the hunt refetch all of them on every stroke. It carries
#: the change itself, so watching dashboards apply it without any refetch —
#: refetching the whole list per stroke starved viewers when several people
#: drew at once.
#: Each change is numbered per image (`seq`, one more each time, also set on
#: the saved mark): a dashboard that sees a number skipped refetches, and one
#: holding a later copy of a mark keeps it. 1001 is the first after the base.
MARKUP_EVENT = {"type": "markup", "uid": "U1", "guild_id": 123, "media_id": 7, "seq": 1001}
SAVED_MARK = {**web_data.mark_to_json(_mark()), "seq": 1001}


async def test_creating_a_mark_returns_it_and_announces_that_images_markup(web):
    app, service, _ctx, _mdb, _cog, pub = web
    client = app.test_client()
    resp = await client.post("/api/media/7/markup", json={
        "mark": {"kind": "pen", "points": [[0.1, 0.2], [0.3, 0.4]]},
        "style": {"colour": "#e03131", "width": 0.004},
    })
    assert resp.status_code == 201
    assert (await resp.get_json())["kind"] == "pen"
    assert service.create_mark.call_args.kwargs["media_id"] == 7
    pub.assert_called_once_with({**MARKUP_EVENT, "op": "upsert", "mark": SAVED_MARK})


async def test_a_new_mark_echoes_the_creating_tabs_token(web):
    """The tab that drew the mark is showing it under a pending id; the token
    lets it swap that for the saved mark instead of drawing it twice."""
    app, _service, _ctx, _mdb, _cog, pub = web
    resp = await app.test_client().post("/api/media/7/markup", json={
        "mark": {"kind": "pen", "points": [[0.1, 0.2], [0.3, 0.4]]},
        "style": {"colour": "#e03131"}, "client_token": "tab9:-3",
    })
    assert resp.status_code == 201
    pub.assert_called_once_with(
        {**MARKUP_EVENT, "op": "upsert", "mark": SAVED_MARK, "client_token": "tab9:-3"})


@pytest.mark.parametrize("token", [123, "x" * 65, ["a"], ""])
async def test_a_token_that_is_not_a_short_string_is_dropped(web, token):
    """It is echoed to every member watching the hunt, so only a short string
    passes; anything else is left out rather than refusing the mark."""
    app, _service, _ctx, _mdb, _cog, pub = web
    resp = await app.test_client().post("/api/media/7/markup", json={
        "mark": {"kind": "pen", "points": [[0.1, 0.2], [0.3, 0.4]]},
        "style": {"colour": "#e03131"}, "client_token": token,
    })
    assert resp.status_code == 201
    assert "client_token" not in pub.call_args.args[0]


async def test_a_malformed_mark_is_a_400_not_a_500(web):
    app, service, *_ = web
    from bot.core.markup_shape import MarkupRejected
    service.create_mark.side_effect = MarkupRejected("That mark has no length.")
    client = app.test_client()
    resp = await client.post("/api/media/7/markup", json={
        "mark": {"kind": "pen", "points": [[0.5, 0.5], [0.5, 0.5]]},
        "style": {"colour": "#e03131"},
    })
    assert resp.status_code == 400
    assert "no length" in (await resp.get_json())["error"]


async def test_markup_on_another_hunts_image_is_refused(web):
    """The media row carries the hunt, so this is the one way past media
    visibility — it must 404, not fall through to the current user's hunt."""
    app, service, _ctx, mdb, *_ = web
    mdb.get_by_id.return_value = None
    client = app.test_client()
    resp = await client.post("/api/media/7/markup", json={
        "mark": {"kind": "pen", "points": [[0.1, 0.2], [0.3, 0.4]]},
        "style": {"colour": "#e03131"},
    })
    assert resp.status_code == 404
    service.create_mark.assert_not_called()


async def test_markup_on_an_archived_hunts_image_is_refused(web):
    app, service, ctx, *_ = web
    ctx["hunt"]["archived"] = True
    client = app.test_client()
    resp = await client.post("/api/media/7/markup", json={
        "mark": {"kind": "pen", "points": [[0.1, 0.2], [0.3, 0.4]]},
        "style": {"colour": "#e03131"},
    })
    assert resp.status_code == 403
    service.create_mark.assert_not_called()


async def test_erasing_a_mark_deletes_it_and_announces_that_images_markup(web):
    app, service, _ctx, _mdb, _cog, pub = web
    client = app.test_client()
    resp = await client.delete("/api/media/7/markup/9")
    assert resp.status_code == 200
    service.delete_mark.assert_called_once_with(mark_id=9, media_id=7)
    pub.assert_called_once_with({**MARKUP_EVENT, "op": "delete", "mark_id": 9})


async def test_erasing_a_missing_mark_is_a_404(web):
    app, service, *_ = web
    from bot.core.markup import MarkNotFound
    service.delete_mark.side_effect = MarkNotFound("That mark no longer exists.")
    client = app.test_client()
    resp = await client.delete("/api/media/7/markup/9")
    assert resp.status_code == 404


async def test_restyling_a_mark_returns_the_updated_row(web):
    app, service, *_ = web
    client = app.test_client()
    resp = await client.patch("/api/media/7/markup/9",
                              json={"style": {"colour": "#2f9e44"}})
    assert resp.status_code == 200
    assert service.update_mark.call_args.kwargs["mark_id"] == 9


# --------------------------------------------------------------------------
# Auditing (2026-08-07 review). Marking up an image is open to any member who
# can see the hunt, and update/delete act on *another member's* ink. create_mark
# audited; the other two did not, so ink could be edited or erased with nothing
# recorded. delete_region next door already audits — this closes the gap.
# --------------------------------------------------------------------------

async def test_updating_a_mark_is_audited(web):
    app, service, ctx, *_ = web
    client = app.test_client()
    with patch("bot.web.actions._audit", AsyncMock()) as audit:
        resp = await client.patch("/api/media/7/markup/9",
                                  json={"style": {"colour": "#1971c2"}})
    assert resp.status_code == 200
    audit.assert_awaited_once()
    assert audit.await_args.args[0] == "update_mark"
    assert audit.await_args.kwargs["hunt_uid"] == ctx["hunt"]["uid"]


async def test_deleting_a_mark_is_audited(web):
    app, service, ctx, *_ = web
    client = app.test_client()
    with patch("bot.web.actions._audit", AsyncMock()) as audit:
        resp = await client.delete("/api/media/7/markup/9")
    assert resp.status_code == 200
    audit.assert_awaited_once()
    assert audit.await_args.args[0] == "delete_mark"
    assert audit.await_args.kwargs["hunt_uid"] == ctx["hunt"]["uid"]


async def test_a_refused_update_is_not_audited(web):
    """The audit log records what happened, not what was attempted: a mark that
    does not exist must leave no trail. Without this, auditing unconditionally
    at the top of the route would pass the two tests above."""
    from bot.core import markup as markup_service
    app, service, *_ = web
    service.update_mark.side_effect = markup_service.MarkNotFound("no such mark")
    client = app.test_client()
    with patch("bot.web.actions._audit", AsyncMock()) as audit:
        resp = await client.patch("/api/media/7/markup/9", json={"text": "x"})
    assert resp.status_code == 404
    audit.assert_not_awaited()


async def test_moving_a_mark_passes_its_new_points_through(web):
    app, service, *_rest, pub = web
    resp = await app.test_client().patch("/api/media/7/markup/9",
                                         json={"points": [[0.2, 0.3], [0.4, 0.5]]})
    assert resp.status_code == 200
    kw = service.update_mark.call_args.kwargs
    assert (kw["points"], kw["style"], kw["text"]) == ([[0.2, 0.3], [0.4, 0.5]], None, None)
    pub.assert_called_once_with({**MARKUP_EVENT, "op": "upsert", "mark": SAVED_MARK})


async def test_changes_to_one_image_are_numbered_in_order_and_the_answer_says_which(web):
    """The answer carries the same number as the event, so the tab that made
    the change can tell its answer from a later change by someone else."""
    app, _service, _ctx, _mdb, _cog, pub = web
    client = app.test_client()
    body = {"mark": {"kind": "pen", "points": [[0.1, 0.2], [0.3, 0.4]]},
            "style": {"colour": "#e03131"}}
    first = await (await client.post("/api/media/7/markup", json=body)).get_json()
    moved = await (await client.patch(
        "/api/media/7/markup/9", json={"points": [[0.5, 0.5], [0.6, 0.6]]})).get_json()
    await client.delete("/api/media/7/markup/9")
    assert [first["seq"], moved["seq"]] == [1001, 1002]
    assert [c.args[0]["seq"] for c in pub.call_args_list] == [1001, 1002, 1003]
    assert pub.call_args_list[1].args[0]["mark"]["seq"] == 1002


async def test_each_image_is_numbered_separately(web):
    """A gap must mean a missed change to THIS image, so another image's
    changes cannot use up numbers."""
    from bot.web import events
    assert events.next_markup_seq(7) == 1001
    assert events.next_markup_seq(8) == 1001
    assert events.next_markup_seq(7) == 1002
    assert events.markup_seq(7) == 1002
    assert events.markup_seq(99) == 1000


async def test_a_refused_change_uses_no_number(web):
    app, service, _ctx, _mdb, _cog, _pub = web
    from bot.core.markup_shape import MarkupRejected
    from bot.web import events
    service.create_mark.side_effect = MarkupRejected("no")
    resp = await app.test_client().post("/api/media/7/markup", json={"mark": {}, "style": {}})
    assert resp.status_code == 400
    assert events.markup_seq(7) == 1000


async def test_the_mark_list_says_which_change_it_is_current_to():
    """The dashboard skips live changes numbered at or below this, and
    refetches if a later one goes missing. A header, so the body stays a list
    for tabs still running older code."""
    from bot.web import events
    app = make_web_app("api")
    with patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}), \
         patch("bot.web.api._visible_media", AsyncMock(return_value=(_media(), None))), \
         patch("bot.core.markup.list_marks", return_value=[_mark()]), \
         patch("bot.web.events._MARKUP_SEQ_BASE", 1000), \
         patch.dict("bot.web.events._markup_seq", clear=True):
        client = app.test_client()
        before = await client.get("/api/media/7/markup")
        events.next_markup_seq(7)
        events.next_markup_seq(7)
        after = await client.get("/api/media/7/markup")
    assert before.headers["X-Markup-Seq"] == "1000"
    assert after.headers["X-Markup-Seq"] == "1002"
    assert await after.get_json() == [web_data.mark_to_json(_mark())]


# --- piece marks ---

async def test_creating_a_piece_passes_the_hunt_and_returns_empty_style(web):
    app, service, ctx, _mdb, _cog, pub = web
    service.create_mark.return_value = _mark(
        kind="piece", style="{}", shape=json.dumps(
            {"points": [[0.5, 0.5]], "media": 3, "w": 0.2, "ar": 1.5, "rot": 0, "locked": False}))
    resp = await app.test_client().post("/api/media/7/markup", json={
        "mark": {"kind": "piece", "points": [[0.5, 0.5]], "media": 3, "w": 0.2, "ar": 1.5,
                 "rot": 0}})
    assert resp.status_code == 201
    body = await resp.get_json()
    assert body["style"] == {} and body["kind"] == "piece"
    assert service.create_mark.call_args.kwargs["hunt_id"] == ctx["hunt"]["id"]
    pub.assert_called_once()


async def test_a_piece_request_reads_the_piece_body_and_passes_it_on(web):
    app, service, *_ = web
    resp = await app.test_client().patch("/api/media/7/markup/9", json={
        "points": [[0.4, 0.4]], "piece": {"w": 0.3, "rot": 15, "locked": True}})
    assert resp.status_code == 200
    kw = service.update_mark.call_args.kwargs
    assert kw["piece"] == {"w": 0.3, "rot": 15, "locked": True}
    assert kw["points"] == [[0.4, 0.4]]


async def test_a_piece_z_is_passed_on_to_the_service(web):
    app, service, *_ = web
    resp = await app.test_client().patch("/api/media/7/markup/9", json={"piece": {"z": 3.5}})
    assert resp.status_code == 200
    assert service.update_mark.call_args.kwargs["piece"] == {"z": 3.5}


async def test_patching_a_locked_piece_is_a_409_with_no_push_and_no_audit(web):
    from bot.core import markup as markup_service
    app, service, _ctx, _mdb, _cog, pub = web
    service.update_mark.side_effect = markup_service.MarkLocked("That piece is locked.")
    with patch("bot.web.actions._audit", AsyncMock()) as audit:
        resp = await app.test_client().patch("/api/media/7/markup/9",
                                             json={"points": [[0.4, 0.4]]})
    assert resp.status_code == 409
    assert await resp.get_json() == {"error": "That piece is locked."}
    pub.assert_not_called()
    audit.assert_not_awaited()


async def test_deleting_a_locked_piece_is_a_409_with_no_push_and_no_audit(web):
    from bot.core import markup as markup_service
    app, service, _ctx, _mdb, _cog, pub = web
    service.delete_mark.side_effect = markup_service.MarkLocked("That piece is locked.")
    with patch("bot.web.actions._audit", AsyncMock()) as audit:
        resp = await app.test_client().delete("/api/media/7/markup/9")
    assert resp.status_code == 409
    assert await resp.get_json() == {"error": "That piece is locked."}
    pub.assert_not_called()
    audit.assert_not_awaited()


async def test_unlocking_a_piece_is_a_200_and_is_pushed(web):
    app, service, _ctx, _mdb, _cog, pub = web
    resp = await app.test_client().patch("/api/media/7/markup/9",
                                         json={"piece": {"locked": False}})
    assert resp.status_code == 200
    assert service.update_mark.call_args.kwargs["piece"] == {"locked": False}
    pub.assert_called_once()


async def test_a_piece_change_that_is_not_an_object_is_a_400(web):
    from bot.core.markup_shape import MarkupRejected
    app, service, *_ = web
    service.update_mark.side_effect = MarkupRejected("A piece change must be an object.")
    resp = await app.test_client().patch("/api/media/7/markup/9", json={"piece": "x"})
    assert resp.status_code == 400
    assert service.update_mark.call_args.kwargs["piece"] == "x"
    assert await resp.get_json() == {"error": "A piece change must be an object."}
