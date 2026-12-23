"""The markup service: validate, then read/write through the DAO.

The DAO is patched at the service's own import site per docs/agents/python.md —
markup.py does `from bot.store import ...` at module load, binding its own name.
"""
import json
from unittest.mock import MagicMock, patch

import pytest

from bot.core import markup
from bot.core.markup_shape import MarkupRejected
from bot.store.markup_data import MediaMarkupData

PEN = {"kind": "pen", "points": [[0.1, 0.2], [0.3, 0.4]]}
STYLE = {"colour": "#e03131", "width": 0.004}


def _mark(mark_id=9, media_id=7, kind="pen"):
    m = MediaMarkupData()
    m.id, m.media_id, m.kind = mark_id, media_id, kind
    m.shape = json.dumps({"points": [[0.1, 0.2], [0.3, 0.4]]})
    m.style = json.dumps({"colour": "#e03131", "width": 0.004, "opacity": 1, "arrow": False})
    return m


@pytest.fixture
def db():
    marks = MagicMock()
    marks.create.return_value = _mark()
    marks.get_by_id.return_value = _mark()
    with patch.object(markup, "MediaMarkupJsonDb", marks):
        yield marks


def test_creating_a_mark_stores_validated_geometry_and_style(db):
    markup.create_mark(media_id=7, mark=PEN, style=STYLE, hunt_id=10)
    kwargs = db.create.call_args.kwargs
    assert kwargs["media_id"] == 7
    assert kwargs["kind"] == "pen"
    assert json.loads(kwargs["shape"])["points"] == [[0.1, 0.2], [0.3, 0.4]]
    # Defaults are filled in by the validator, not left to the DB.
    assert json.loads(kwargs["style"])["opacity"] == 1.0
    assert kwargs["text"] is None


def test_a_malformed_mark_never_reaches_the_db(db):
    with pytest.raises(MarkupRejected):
        markup.create_mark(media_id=7, mark={"kind": "pen", "points": [[9, 9]]},
                           style=STYLE, hunt_id=10)
    db.create.assert_not_called()


def test_a_text_mark_stores_its_text_separately(db):
    markup.create_mark(
        media_id=7,
        mark={"kind": "text", "points": [[0.2, 0.3]], "text": "ROT13", "size": 0.05},
        style=STYLE, hunt_id=10)
    kwargs = db.create.call_args.kwargs
    assert kwargs["kind"] == "text"
    assert kwargs["text"] == "ROT13"


def test_updating_a_mark_from_another_image_is_refused(db):
    """The route checks the parent too, but the service must not depend on it:
    a mark id is client-supplied and this is the only place both ids meet."""
    db.get_by_id.return_value = _mark(media_id=99)
    with pytest.raises(markup.MarkNotFound):
        markup.update_mark(mark_id=9, media_id=7, style=STYLE, text=None)
    db.update.assert_not_called()


def test_updating_a_text_mark_keeps_its_text_when_none_is_given(db):
    """An absent text means 'style only'. Reading it as None would silently
    empty a text box on a colour change."""
    existing = _mark(kind="text")
    existing.text = "ROT13"
    db.get_by_id.return_value = existing
    markup.update_mark(mark_id=9, media_id=7, style=STYLE, text=None)
    assert db.update.call_args.kwargs["text"] == "ROT13"


def test_deleting_a_mark_from_another_image_is_refused(db):
    db.get_by_id.return_value = _mark(media_id=99)
    with pytest.raises(markup.MarkNotFound):
        markup.delete_mark(mark_id=9, media_id=7)
    db.delete.assert_not_called()


# --- moving a mark, and editing its text ---

def test_moving_a_mark_stores_its_new_points_and_keeps_its_style(db):
    markup.update_mark(mark_id=9, media_id=7, points=[[0.2, 0.3], [0.4, 0.5]])
    kwargs = db.update.call_args.kwargs
    assert json.loads(kwargs["shape"])["points"] == [[0.2, 0.3], [0.4, 0.5]]
    assert kwargs["style"] == db.get_by_id.return_value.style       # unchanged, not re-sent


def test_moving_a_text_mark_keeps_its_size_and_text(db):
    existing = _mark(kind="text")
    existing.shape = json.dumps({"points": [[0.1, 0.1]], "size": 0.05})
    existing.text = "ROT13"
    db.get_by_id.return_value = existing
    markup.update_mark(mark_id=9, media_id=7, points=[[0.6, 0.7]])
    kwargs = db.update.call_args.kwargs
    assert json.loads(kwargs["shape"]) == {"points": [[0.6, 0.7]], "size": 0.05}
    assert kwargs["text"] == "ROT13"


def test_a_move_off_the_margin_is_refused(db):
    with pytest.raises(MarkupRejected):
        markup.update_mark(mark_id=9, media_id=7, points=[[0.2, 0.3], [9, 9]])
    db.update.assert_not_called()


def test_a_move_cannot_change_a_marks_kind_of_shape(db):
    """A pen mark keeps two-or-more points; a text mark exactly one."""
    existing = _mark(kind="text")
    existing.shape = json.dumps({"points": [[0.1, 0.1]], "size": 0.05})
    existing.text = "x"
    db.get_by_id.return_value = existing
    with pytest.raises(MarkupRejected):
        markup.update_mark(mark_id=9, media_id=7, points=[[0.1, 0.1], [0.2, 0.2]])


def test_no_style_and_no_points_changes_only_the_text(db):
    existing = _mark(kind="text")
    existing.shape = json.dumps({"points": [[0.1, 0.1]], "size": 0.05})
    existing.text = "old"
    db.get_by_id.return_value = existing
    markup.update_mark(mark_id=9, media_id=7, text=" new ")
    kwargs = db.update.call_args.kwargs
    assert (kwargs["text"], kwargs["style"], kwargs["shape"]) == ("new", existing.style, None)


def test_a_text_mark_cannot_be_emptied(db):
    existing = _mark(kind="text")
    existing.shape = json.dumps({"points": [[0.1, 0.1]], "size": 0.05})
    existing.text = "old"
    db.get_by_id.return_value = existing
    with pytest.raises(MarkupRejected):
        markup.update_mark(mark_id=9, media_id=7, text="   ")
    db.update.assert_not_called()


def test_moving_a_stamp_keeps_its_size_and_symbol(db):
    existing = _mark(kind="stamp")
    existing.shape = json.dumps({"points": [[0.1, 0.1]], "size": 0.05, "symbol": "star"})
    db.get_by_id.return_value = existing
    markup.update_mark(mark_id=9, media_id=7, points=[[0.6, 0.7]])
    assert json.loads(db.update.call_args.kwargs["shape"]) == {
        "points": [[0.6, 0.7]], "size": 0.05, "symbol": "star"}


def test_retexting_with_something_that_is_not_a_string_is_rejected(db):
    db.get_by_id.return_value = _mark(media_id=7)
    with pytest.raises(markup.MarkupRejected):
        markup.update_mark(mark_id=9, media_id=7, text=5)
    db.update.assert_not_called()


# --- piece marks ---

PIECE = {"kind": "piece", "points": [[0.5, 0.5]], "media": 3, "w": 0.2, "ar": 1.5, "rot": 0}


def _piece_row(locked=False, mark_id=9, media_id=7):
    m = _mark(mark_id=mark_id, media_id=media_id, kind="piece")
    m.shape = json.dumps({"points": [[0.5, 0.5]], "media": 3, "w": 0.2, "ar": 1.5,
                          "rot": 0, "locked": locked})
    m.style = "{}"
    m.piece_media_id = 3
    return m


@pytest.fixture
def media_db():
    media = MagicMock()
    media.get_by_id.return_value = MagicMock(hunt_id=10)
    with patch.object(markup, "MediaJsonDb", media):
        yield media


def test_a_piece_skips_style_and_stores_it_empty_with_its_source(db, media_db):
    markup.create_mark(media_id=7, mark=PIECE, style=None, hunt_id=10)
    kwargs = db.create.call_args.kwargs
    assert kwargs["style"] == "{}"
    assert kwargs["kind"] == "piece"
    assert kwargs["piece_media_id"] == 3
    assert json.loads(kwargs["shape"])["media"] == 3


def test_a_piece_from_another_hunt_is_refused(db, media_db):
    media_db.get_by_id.return_value = MagicMock(hunt_id=99)
    with pytest.raises(MarkupRejected, match="not in this hunt"):
        markup.create_mark(media_id=7, mark=PIECE, style=None, hunt_id=10)
    db.create.assert_not_called()


def test_a_piece_of_a_missing_picture_is_refused(db, media_db):
    media_db.get_by_id.return_value = None
    with pytest.raises(MarkupRejected, match="not in this hunt"):
        markup.create_mark(media_id=7, mark=PIECE, style=None, hunt_id=10)
    db.create.assert_not_called()


def test_a_picture_cannot_be_a_piece_of_itself(db, media_db):
    with pytest.raises(MarkupRejected, match="piece of itself"):
        markup.create_mark(media_id=3, mark=PIECE, style=None, hunt_id=10)
    db.create.assert_not_called()


def test_an_ordinary_mark_does_not_look_up_media(db, media_db):
    markup.create_mark(media_id=7, mark=PEN, style=STYLE, hunt_id=10)
    media_db.get_by_id.assert_not_called()
    assert db.create.call_args.kwargs.get("piece_media_id") is None


def test_moving_an_unlocked_piece_keeps_its_other_fields(db):
    db.get_by_id.return_value = _piece_row()
    markup.update_mark(mark_id=9, media_id=7, points=[[0.1, 0.2]])
    assert json.loads(db.update.call_args.kwargs["shape"]) == {
        "points": [[0.1, 0.2]], "media": 3, "w": 0.2, "ar": 1.5, "rot": 0, "locked": False}


def test_a_piece_is_resized_rotated_and_locked_through_piece(db):
    db.get_by_id.return_value = _piece_row()
    markup.update_mark(mark_id=9, media_id=7, piece={"w": 0.3, "rot": 270, "locked": True})
    shape = json.loads(db.update.call_args.kwargs["shape"])
    assert (shape["w"], shape["rot"], shape["locked"]) == (0.3, -90, True)
    assert shape["points"] == [[0.5, 0.5]] and shape["media"] == 3


def test_a_piece_z_is_set_through_piece_and_keeps_the_rest(db):
    db.get_by_id.return_value = _piece_row()
    markup.update_mark(mark_id=9, media_id=7, piece={"z": 4.5})
    shape = json.loads(db.update.call_args.kwargs["shape"])
    assert shape["z"] == 4.5 and shape["w"] == 0.2 and shape["points"] == [[0.5, 0.5]]


def test_a_piece_z_survives_a_later_move(db):
    row = _piece_row()
    row.shape = json.dumps({**json.loads(row.shape), "z": 3})
    db.get_by_id.return_value = row
    markup.update_mark(mark_id=9, media_id=7, points=[[0.1, 0.2]])
    assert json.loads(db.update.call_args.kwargs["shape"])["z"] == 3


def test_a_bad_piece_z_is_rejected(db):
    db.get_by_id.return_value = _piece_row()
    with pytest.raises(MarkupRejected):
        markup.update_mark(mark_id=9, media_id=7, piece={"z": 1e12})
    db.update.assert_not_called()


def test_a_locked_piece_cannot_change_its_z(db):
    db.get_by_id.return_value = _piece_row(locked=True)
    with pytest.raises(markup.MarkLocked):
        markup.update_mark(mark_id=9, media_id=7, piece={"z": 5})
    db.update.assert_not_called()


def test_unlocking_a_piece_may_carry_a_z(db):
    db.get_by_id.return_value = _piece_row(locked=True)
    markup.update_mark(mark_id=9, media_id=7, piece={"locked": False, "z": 5})
    shape = json.loads(db.update.call_args.kwargs["shape"])
    assert (shape["locked"], shape["z"]) == (False, 5)


def test_a_bad_piece_change_is_rejected(db):
    db.get_by_id.return_value = _piece_row()
    with pytest.raises(MarkupRejected):
        markup.update_mark(mark_id=9, media_id=7, piece={"w": 9})
    db.update.assert_not_called()


def test_a_piece_ignores_style_and_text(db):
    db.get_by_id.return_value = _piece_row()
    markup.update_mark(mark_id=9, media_id=7, style=STYLE, text="hi", piece={"w": 0.3})
    kwargs = db.update.call_args.kwargs
    assert kwargs["style"] == "{}"
    assert kwargs["text"] is None


def test_a_locked_piece_cannot_be_moved(db):
    db.get_by_id.return_value = _piece_row(locked=True)
    with pytest.raises(markup.MarkLocked, match="That piece is locked."):
        markup.update_mark(mark_id=9, media_id=7, points=[[0.1, 0.2]])
    db.update.assert_not_called()


def test_a_locked_piece_cannot_be_resized(db):
    db.get_by_id.return_value = _piece_row(locked=True)
    with pytest.raises(markup.MarkLocked):
        markup.update_mark(mark_id=9, media_id=7, piece={"w": 0.3})
    with pytest.raises(markup.MarkLocked):
        markup.update_mark(mark_id=9, media_id=7, piece={"locked": True})
    db.update.assert_not_called()


def test_a_locked_piece_cannot_be_deleted(db):
    db.get_by_id.return_value = _piece_row(locked=True)
    with pytest.raises(markup.MarkLocked):
        markup.delete_mark(mark_id=9, media_id=7)
    db.delete.assert_not_called()


def test_an_unlocked_piece_can_be_deleted(db):
    db.get_by_id.return_value = _piece_row()
    markup.delete_mark(mark_id=9, media_id=7)
    db.delete.assert_called_once_with(9)


def test_unlocking_a_locked_piece_may_carry_other_changes(db):
    db.get_by_id.return_value = _piece_row(locked=True)
    markup.update_mark(mark_id=9, media_id=7, piece={"locked": False, "w": 0.3})
    shape = json.loads(db.update.call_args.kwargs["shape"])
    assert (shape["locked"], shape["w"]) == (False, 0.3)


def test_a_locked_piece_that_is_not_found_on_this_image_still_says_not_found(db):
    db.get_by_id.return_value = _piece_row(locked=True, media_id=99)
    with pytest.raises(markup.MarkNotFound):
        markup.delete_mark(mark_id=9, media_id=7)


def test_a_piece_change_cannot_alter_its_picture_or_shape(db):
    db.get_by_id.return_value = _piece_row()
    markup.update_mark(mark_id=9, media_id=7, piece={"media": 5, "ar": 9, "w": 0.3})
    shape = json.loads(db.update.call_args.kwargs["shape"])
    assert (shape["media"], shape["ar"], shape["w"]) == (3, 1.5, 0.3)


@pytest.mark.parametrize("kind, shape", [
    ("pen", None),
    ("stamp", {"points": [[0.1, 0.1]], "size": 0.05, "symbol": "star"}),
])
def test_a_piece_change_on_another_kind_changes_nothing(db, kind, shape):
    existing = _mark(kind=kind)
    if shape:
        existing.shape = json.dumps(shape)
    db.get_by_id.return_value = existing
    markup.update_mark(mark_id=9, media_id=7, piece={"w": 0.3, "locked": True})
    assert db.update.call_args.kwargs["shape"] is None


@pytest.mark.parametrize("bad", ["x", [], 5])
@pytest.mark.parametrize("kind", ["piece", "pen"])
def test_a_piece_change_that_is_not_an_object_is_rejected(db, bad, kind):
    db.get_by_id.return_value = _piece_row() if kind == "piece" else _mark()
    with pytest.raises(MarkupRejected, match="A piece change must be an object."):
        markup.update_mark(mark_id=9, media_id=7, piece=bad)
    db.update.assert_not_called()


def test_a_piece_may_be_moved_well_outside_the_picture(db):
    """The board grows to hold it: a move past the quarter-picture margin that ink keeps."""
    db.get_by_id.return_value = _piece_row()
    markup.update_mark(mark_id=9, media_id=7, points=[[3.5, -2.25]])
    assert json.loads(db.update.call_args.kwargs["shape"])["points"] == [[3.5, -2.25]]


def test_a_piece_moved_past_four_board_sizes_is_refused(db):
    db.get_by_id.return_value = _piece_row()
    with pytest.raises(MarkupRejected):
        markup.update_mark(mark_id=9, media_id=7, points=[[0.5, 5.2]])
    db.update.assert_not_called()
