"""Web routes for a puzzle's given answers: add (with the duplicate modes), edit, remove."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.answers import AnswerTooLong
from bot.core.given import GivenOnMini
from bot.store.answer_data import AnswerData
from tests.conftest import make_puzzle, make_web_app, start_patches, stop_patches


def _ctx():
    return {"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}


def _given(*texts):
    return [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]


@pytest.fixture
def web():
    cog = MagicMock()
    for name in ("add_given_answers", "edit_given_answer", "remove_given_answer"):
        setattr(cog.service, name, AsyncMock())
    cog.service.given_placed_on.return_value = {}
    app = make_web_app("actions", cog=cog)
    hdb = MagicMock()
    hdb.get_by_attr.return_value = SimpleNamespace(id=10, uid="U1")
    pdb = MagicMock()
    audit = AsyncMock()
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(_ctx(), None))),
        patch("bot.web.actions._audit", audit),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(app=app, client=app.test_client(), cog=cog, pdb=pdb, audit=audit)
    finally:
        stop_patches(patches)


def _puzzle(*given, **kw):
    p = make_puzzle(id=9, **kw)
    p.given_answers = _given(*given)
    return p


async def _post(web, body):
    resp = await web.client.post("/api/puzzles/9/given", json=body)
    return resp.status_code, await resp.get_json()


async def test_post_adds_and_returns_the_list(web):
    p = _puzzle("ARIEL")
    web.pdb.get_by_attr.return_value = p

    async def add(hunt, puzzle, texts, by=None):
        puzzle.given_answers = _given("ARIEL", *texts)
        return _given(*texts)
    web.cog.service.add_given_answers.side_effect = add

    status, body = await _post(web, {"text": "baker, charlie"})
    assert status == 200 and body["added"] == 2
    assert [g["answer"] for g in body["given_answers"]] == ["ARIEL", "BAKER", "CHARLIE"]
    assert set(body["given_answers"][0]) == {
        "id", "answer", "position", "feeds_nothing", "placed_on"}
    args = web.cog.service.add_given_answers.await_args
    assert args.args[2] == ["BAKER", "CHARLIE"] and args.kwargs["by"] == "t"
    assert web.audit.await_args.args[0] == "given_add"


async def test_post_ask_with_duplicates_is_409_and_writes_nothing(web):
    web.pdb.get_by_attr.return_value = _puzzle("ARIEL")
    status, body = await _post(web, {"text": "ariel, BAKER, baker"})
    assert status == 409
    assert body == {"error": "given_duplicates", "duplicates": ["ARIEL", "BAKER"]}
    web.cog.service.add_given_answers.assert_not_awaited()
    web.audit.assert_not_awaited()


async def test_post_all_adds_every_item_typed(web):
    web.pdb.get_by_attr.return_value = _puzzle("ARIEL")
    status, body = await _post(web, {"text": "ARIEL, ARIEL", "duplicates": "all"})
    assert status == 200
    assert web.cog.service.add_given_answers.await_args.args[2] == ["ARIEL", "ARIEL"]


async def test_post_skip_adds_only_the_new(web):
    web.pdb.get_by_attr.return_value = _puzzle("ARIEL")
    status, _ = await _post(web, {"text": "ARIEL, BAKER, baker", "duplicates": "skip"})
    assert status == 200
    assert web.cog.service.add_given_answers.await_args.args[2] == ["BAKER"]


async def test_post_skip_when_all_are_duplicates_returns_added_zero(web):
    web.pdb.get_by_attr.return_value = _puzzle("ARIEL")
    status, body = await _post(web, {"text": "ARIEL", "duplicates": "skip"})
    assert (status, body["added"]) == (200, 0)
    assert [g["answer"] for g in body["given_answers"]] == ["ARIEL"]
    web.cog.service.add_given_answers.assert_not_awaited()


async def test_post_unknown_mode_is_bad_given(web):
    web.pdb.get_by_attr.return_value = _puzzle()
    status, body = await _post(web, {"text": "A", "duplicates": "maybe"})
    assert (status, body["error"]) == (400, "bad_given")
    web.cog.service.add_given_answers.assert_not_awaited()


async def test_post_nothing_parsed_is_bad_given(web):
    web.pdb.get_by_attr.return_value = _puzzle()
    for body in ({"text": " , \n "}, {"text": ""}, {}, {"text": 5}):
        status, out = await _post(web, body)
        assert (status, out["error"]) == (400, "bad_given"), body
    web.cog.service.add_given_answers.assert_not_awaited()


async def test_post_too_long_answer(web):
    web.pdb.get_by_attr.return_value = _puzzle()
    status, body = await _post(web, {"text": "X" * 300})
    assert (status, body["error"]) == (400, "answer_too_long")
    assert body["max"] == 250 and body["item"] == "X" * 20 + "\u2026"
    web.cog.service.add_given_answers.assert_not_awaited()


async def test_post_short_add_audit_detail_is_exact(web):
    web.pdb.get_by_attr.return_value = _puzzle()
    web.cog.service.add_given_answers.return_value = _given("ARIEL", "BAKER")
    await _post(web, {"text": "ariel, baker"})
    assert web.audit.await_args.kwargs["detail"] == "2: ARIEL, BAKER"


async def test_post_big_paste_audit_detail_fits_the_column(web):
    web.pdb.get_by_attr.return_value = _puzzle()
    items = [f"ANSWER NUMBER {i:02d}" for i in range(45)]
    web.cog.service.add_given_answers.return_value = _given(*items)
    status, _ = await _post(web, {"text": "\n".join(items)})
    detail = web.audit.await_args.kwargs["detail"]
    assert status == 200
    assert detail.startswith("45: ANSWER NUMBER 00, ") and len(detail) <= 255
    assert detail.endswith("\u2026")


async def test_post_too_many_carries_max(web):
    web.pdb.get_by_attr.return_value = _puzzle()
    status, body = await _post(web, {"text": ",".join(f"A{i}" for i in range(201))})
    assert (status, body) == (400, {"error": "too_many_given", "max": 200})
    web.cog.service.add_given_answers.assert_not_awaited()


async def test_post_on_mini_is_400(web):
    web.pdb.get_by_attr.return_value = _puzzle(mini_of=3)
    status, body = await _post(web, {"text": "A"})
    assert (status, body["error"]) == (400, "given_on_mini")
    web.cog.service.add_given_answers.assert_not_awaited()


async def test_post_service_given_on_mini_is_400(web):
    web.pdb.get_by_attr.return_value = _puzzle()
    web.cog.service.add_given_answers.side_effect = GivenOnMini()
    status, body = await _post(web, {"text": "A"})
    assert (status, body["error"]) == (400, "given_on_mini")


async def test_post_unknown_puzzle_is_404(web):
    web.pdb.get_by_attr.return_value = None
    status, body = await _post(web, {"text": "A"})
    assert (status, body["error"]) == (404, "puzzle_not_found")


async def test_post_checks_duplicates_inside_the_lock(web):
    events = []

    class _Lock:
        async def __aenter__(self):
            events.append("enter")

        async def __aexit__(self, *a):
            events.append("exit")

    def load(**kw):
        events.append("load")
        return _puzzle("ARIEL")
    web.pdb.get_by_attr.side_effect = load
    with patch("bot.web.actions.puzzle_lock", lambda pid: _Lock()):
        status, body = await _post(web, {"text": "ariel"})
    assert status == 409
    assert events == ["enter", "load", "exit"]


async def test_patch_edits(web):
    p = _puzzle("ARIEL", "BAKER")
    web.pdb.get_by_attr.return_value = p
    resp = await web.client.patch("/api/puzzles/9/given/2", json={"answer": " charlie "})
    assert resp.status_code == 200
    body = await resp.get_json()
    assert [g["answer"] for g in body["given_answers"]] == ["ARIEL", "BAKER"]
    args = web.cog.service.edit_given_answer.await_args
    assert args.args[2] == 2 and args.args[3] == "CHARLIE"
    assert web.audit.await_args.args[0] == "given_edit"


async def test_patch_long_edit_audit_detail_fits_the_column(web):
    web.pdb.get_by_attr.return_value = _puzzle("A" * 250, "BAKER")
    resp = await web.client.patch("/api/puzzles/9/given/2", json={"answer": "c" * 250})
    assert resp.status_code == 200
    assert len(web.audit.await_args.kwargs["detail"]) <= 255


async def test_patch_duplicate_of_another_is_409_unless_confirmed(web):
    web.pdb.get_by_attr.return_value = _puzzle("ARIEL", "BAKER")
    resp = await web.client.patch("/api/puzzles/9/given/2", json={"answer": "ariel"})
    assert resp.status_code == 409
    assert (await resp.get_json())["error"] == "given_duplicate"
    web.cog.service.edit_given_answer.assert_not_awaited()

    resp = await web.client.patch(
        "/api/puzzles/9/given/2", json={"answer": "ariel", "confirm_duplicate": True})
    assert resp.status_code == 200
    web.cog.service.edit_given_answer.assert_awaited_once()


async def test_patch_same_as_itself_is_not_a_duplicate(web):
    web.pdb.get_by_attr.return_value = _puzzle("ARIEL", "BAKER")
    resp = await web.client.patch("/api/puzzles/9/given/2", json={"answer": "baker"})
    assert resp.status_code == 200


async def test_patch_bad_answer_and_too_long(web):
    web.pdb.get_by_attr.return_value = _puzzle("ARIEL")
    for body in ({"answer": "  "}, {}, {"answer": 3}):
        resp = await web.client.patch("/api/puzzles/9/given/1", json=body)
        assert resp.status_code == 400 and (await resp.get_json())["error"] == "bad_answer"
    resp = await web.client.patch("/api/puzzles/9/given/1", json={"answer": "X" * 300})
    assert resp.status_code == 400 and (await resp.get_json())["error"] == "answer_too_long"
    web.cog.service.edit_given_answer.side_effect = AnswerTooLong(300)
    resp = await web.client.patch("/api/puzzles/9/given/1", json={"answer": "ok"})
    assert resp.status_code == 400 and (await resp.get_json())["error"] == "answer_too_long"


async def test_patch_unknown_id_is_404(web):
    web.pdb.get_by_attr.return_value = _puzzle("ARIEL")
    web.cog.service.edit_given_answer.side_effect = LookupError(7)
    resp = await web.client.patch("/api/puzzles/9/given/7", json={"answer": "Z"})
    assert resp.status_code == 404 and (await resp.get_json())["error"] == "given_not_found"


async def test_patch_on_mini_is_400(web):
    web.pdb.get_by_attr.return_value = _puzzle("A", mini_of=3)
    resp = await web.client.patch("/api/puzzles/9/given/1", json={"answer": "Z"})
    assert resp.status_code == 400 and (await resp.get_json())["error"] == "given_on_mini"


async def test_delete_removes(web):
    p = _puzzle("ARIEL", "BAKER")
    web.pdb.get_by_attr.return_value = p

    async def remove(hunt, puzzle, answer_id):
        puzzle.given_answers = _given("BAKER")
        return "ARIEL"
    web.cog.service.remove_given_answer.side_effect = remove
    resp = await web.client.delete("/api/puzzles/9/given/1")
    assert resp.status_code == 200
    body = await resp.get_json()
    assert [g["answer"] for g in body["given_answers"]] == ["BAKER"]
    assert web.cog.service.remove_given_answer.await_args.args[2] == 1
    assert web.audit.await_args.args[0] == "given_remove"


async def test_delete_unknown_id_is_404_and_mini_is_400(web):
    web.pdb.get_by_attr.return_value = _puzzle("ARIEL")
    web.cog.service.remove_given_answer.side_effect = LookupError(7)
    resp = await web.client.delete("/api/puzzles/9/given/7")
    assert resp.status_code == 404 and (await resp.get_json())["error"] == "given_not_found"
    web.pdb.get_by_attr.return_value = _puzzle("ARIEL", mini_of=3)
    resp = await web.client.delete("/api/puzzles/9/given/1")
    assert resp.status_code == 400 and (await resp.get_json())["error"] == "given_on_mini"
