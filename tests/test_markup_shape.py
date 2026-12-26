"""Pure validation of a mark's geometry, text and style.

Mirrors tests/test_canvas_shape.py: no DB, no Quart, no image.
"""
import json

import pytest

from bot.core.markup_shape import MarkupRejected, parse_mark, parse_style


def test_a_pen_stroke_round_trips_its_points():
    kind, shape, text = parse_mark({"kind": "pen", "points": [[0.1, 0.2], [0.3, 0.4]]})
    assert kind == "pen"
    assert json.loads(shape)["points"] == [[0.1, 0.2], [0.3, 0.4]]
    assert text is None


def test_a_line_needs_exactly_two_points():
    with pytest.raises(MarkupRejected):
        parse_mark({"kind": "line", "points": [[0.1, 0.2]]})
    with pytest.raises(MarkupRejected):
        parse_mark({"kind": "line", "points": [[0.1, 0.2], [0.3, 0.4], [0.5, 0.6]]})


def test_a_zero_length_stroke_is_rejected():
    """A stray click must not persist as an invisible mark."""
    with pytest.raises(MarkupRejected):
        parse_mark({"kind": "pen", "points": [[0.5, 0.5], [0.5, 0.5]]})


def test_too_many_points_are_rejected_not_truncated():
    """A silently shortened stroke is a WRONG stroke, and an uncapped TEXT blob
    is the actual hazard. Two assertions, so the cap is pinned at its edge:
    exactly MAX_POINTS is fine, one more is refused."""
    from bot.core.markup_shape import MAX_POINTS
    ok = [[i / (MAX_POINTS * 2), 0.5] for i in range(MAX_POINTS)]
    assert json.loads(parse_mark({"kind": "pen", "points": ok})[1])["points"]
    with pytest.raises(MarkupRejected):
        parse_mark({"kind": "pen", "points": ok + [[0.9, 0.9]]})


def test_coordinates_must_be_in_range_and_not_bools():
    with pytest.raises(MarkupRejected):
        parse_mark({"kind": "pen", "points": [[0.1, 0.2], [5.4, 0.4]]})
    with pytest.raises(MarkupRejected):
        parse_mark({"kind": "pen", "points": [[True, 0.2], [0.3, 0.4]]})


def test_a_text_mark_carries_its_string_and_size():
    kind, shape, text = parse_mark(
        {"kind": "text", "points": [[0.2, 0.3]], "text": "  answer  ", "size": 0.05})
    assert kind == "text"
    assert json.loads(shape) == {"points": [[0.2, 0.3]], "size": 0.05}
    assert text == "answer"


def test_empty_text_is_rejected():
    with pytest.raises(MarkupRejected):
        parse_mark({"kind": "text", "points": [[0.2, 0.3]], "text": "   ", "size": 0.05})


def test_an_unknown_kind_is_rejected():
    with pytest.raises(MarkupRejected):
        parse_mark({"kind": "polygon", "points": [[0.1, 0.2], [0.3, 0.4]]})


def test_a_style_round_trips():
    assert json.loads(parse_style(
        {"colour": "#E03131", "width": 0.004, "opacity": 0.4, "arrow": True})) == {
        "colour": "#e03131", "width": 0.004, "opacity": 0.4, "arrow": True}


def test_a_bad_colour_is_rejected():
    """The colour is echoed into an SVG attribute, so it is validated rather
    than trusted."""
    with pytest.raises(MarkupRejected):
        parse_style({"colour": "red; onload=alert(1)", "width": 0.004})


def test_coordinates_may_sit_in_the_margin_around_the_image():
    _, shape, _ = parse_mark({"kind": "pen", "points": [[-0.25, 1.25], [1.25, -0.25]]})
    assert json.loads(shape)["points"] == [[-0.25, 1.25], [1.25, -0.25]]


def test_coordinates_beyond_the_reach_are_refused():
    """Was the quarter-picture margin until 2026-12-23: ink may now go wherever a board
    can grow to, so the refusal is at MARK_REACH (4) on each side."""
    for bad in ([-4.01, 0.5], [0.5, 5.01]):
        with pytest.raises(MarkupRejected):
            parse_mark({"kind": "pen", "points": [[0.5, 0.5], bad]})


def test_a_text_mark_may_sit_in_the_margin():
    _, shape, _ = parse_mark(
        {"kind": "text", "points": [[-0.2, 1.1]], "text": "x", "size": 0.05})
    assert json.loads(shape)["points"] == [[-0.2, 1.1]]


# --- stamps: logic-puzzle symbols ---

def test_a_stamp_stores_one_point_its_size_and_symbol():
    kind, shape, text = parse_mark(
        {"kind": "stamp", "points": [[0.4, 0.5]], "size": 0.05, "symbol": "circle-white"})
    assert kind == "stamp" and text is None
    assert json.loads(shape) == {"points": [[0.4, 0.5]], "size": 0.05, "symbol": "circle-white"}


@pytest.mark.parametrize("symbol", ["circle-white", "circle-black", "square", "cross",
                                    "dot", "star", "tick"])
def test_every_stamp_symbol_is_accepted(symbol):
    parse_mark({"kind": "stamp", "points": [[0.4, 0.5]], "size": 0.05, "symbol": symbol})


@pytest.mark.parametrize("payload", [
    {"kind": "stamp", "points": [[0.4, 0.5]], "size": 0.05, "symbol": "skull"},
    {"kind": "stamp", "points": [[0.4, 0.5]], "size": 0.05},
    {"kind": "stamp", "points": [[0.4, 0.5], [0.5, 0.5]], "size": 0.05, "symbol": "dot"},
    {"kind": "stamp", "points": [[0.4, 0.5]], "size": 0, "symbol": "dot"},
    {"kind": "stamp", "points": [[9, 0.5]], "size": 0.05, "symbol": "dot"},
])
def test_a_bad_stamp_is_rejected(payload):
    with pytest.raises(MarkupRejected):
        parse_mark(payload)


@pytest.mark.parametrize("text", [5, ["a"], {"a": 1}, True])
def test_text_that_is_not_a_string_is_rejected_not_a_crash(text):
    with pytest.raises(MarkupRejected):
        parse_mark({"kind": "text", "points": [[0.2, 0.3]], "text": text, "size": 0.05})


def test_a_huge_integer_is_rejected_not_an_overflow():
    """A JSON integer of several hundred digits makes float() raise
    OverflowError, which the routes do not catch (a 500)."""
    huge = 10 ** 400
    with pytest.raises(MarkupRejected):
        parse_mark({"kind": "pen", "points": [[huge, 0.2], [0.3, 0.4]]})
    with pytest.raises(MarkupRejected):
        parse_mark({"kind": "stamp", "points": [[0.2, 0.3]], "size": huge, "symbol": "dot"})
    with pytest.raises(MarkupRejected):
        parse_style({"colour": "#e03131", "width": huge})


def test_a_colour_with_a_trailing_newline_is_rejected():
    with pytest.raises(MarkupRejected):
        parse_style({"colour": "#e03131\n", "width": 0.004})


# --- piece: another picture placed on this one (jigsaw boards) ---

def _piece(**kw):
    p = {"kind": "piece", "points": [[0.5, 0.5]], "media": 3, "w": 0.2, "ar": 1.5, "rot": 10}
    p.update(kw)
    return p


def test_a_piece_round_trips_every_field_under_its_own_key():
    """Two pieces with different values everywhere, so a swapped key (w/ar,
    media/rot) comes back wrong."""
    _, a, text = parse_mark(_piece())
    _, b, _ = parse_mark(_piece(points=[[0.1, 0.9]], media=8, w=0.4, ar=0.5, rot=-45, locked=True))
    assert text is None
    assert json.loads(a) == {"points": [[0.5, 0.5]], "media": 3, "w": 0.2, "ar": 1.5,
                             "rot": 10, "locked": False}
    assert json.loads(b) == {"points": [[0.1, 0.9]], "media": 8, "w": 0.4, "ar": 0.5,
                             "rot": -45, "locked": True}


@pytest.mark.parametrize("bad", [
    {"media": None}, {"media": "3"}, {"media": True}, {"media": 0},
    {"w": 0}, {"w": 3}, {"w": True}, {"ar": 0}, {"ar": 101}, {"ar": True},
    {"points": [[0.1, 0.1], [0.2, 0.2]]}, {"points": [[9, 9]]},
    {"rot": float("nan")}, {"rot": float("inf")}, {"rot": True}, {"rot": "5"},
    {"locked": "yes"}, {"locked": 1},
])
def test_a_malformed_piece_is_rejected(bad):
    with pytest.raises(MarkupRejected):
        parse_mark(_piece(**bad))


def test_a_piece_z_round_trips_and_is_absent_when_not_given():
    _, a, _ = parse_mark(_piece(z=2.5))
    _, b, _ = parse_mark(_piece(z=-7))
    _, c, _ = parse_mark(_piece())
    assert (json.loads(a)["z"], json.loads(b)["z"]) == (2.5, -7)
    assert "z" not in json.loads(c)


@pytest.mark.parametrize("bad", [
    float("nan"), float("inf"), 1e9 + 1, -1e9 - 1, True, "3",
])
def test_a_malformed_piece_z_is_rejected(bad):
    with pytest.raises(MarkupRejected):
        parse_mark(_piece(z=bad))


def test_a_piece_z_at_the_limit_is_accepted():
    assert json.loads(parse_mark(_piece(z=1e9))[1])["z"] == 1e9
    assert json.loads(parse_mark(_piece(z=-1e9))[1])["z"] == -1e9


def test_a_piece_without_media_is_rejected():
    p = _piece()
    del p["media"]
    with pytest.raises(MarkupRejected):
        parse_mark(p)


@pytest.mark.parametrize("given, stored", [
    (270, -90), (180, 180), (-180, 180), (190, -170), (-190, 170), (360, 0), (0, 0),
    (725, 5), (-90, -90),
])
def test_a_pieces_rotation_is_stored_within_minus_180_to_180(given, stored):
    _, shape, _ = parse_mark(_piece(rot=given))
    assert json.loads(shape)["rot"] == stored


# --- a piece may sit well outside the picture (the board grows to hold it) ---

def test_a_piece_centre_may_sit_up_to_four_board_sizes_outside_the_picture():
    _, shape, _ = parse_mark(_piece(points=[[-4, 5]]))
    assert json.loads(shape)["points"] == [[-4, 5]]
    _, shape, _ = parse_mark(_piece(points=[[5, -4]]))
    assert json.loads(shape)["points"] == [[5, -4]]


@pytest.mark.parametrize("point", [[-4.01, 0.5], [0.5, -4.01], [5.01, 0.5], [0.5, 5.01]])
def test_a_piece_centre_further_out_than_that_is_refused(point):
    with pytest.raises(MarkupRejected):
        parse_mark(_piece(points=[point]))


@pytest.mark.parametrize("kind_payload", [
    {"kind": "pen", "points": [[0.5, 0.5], [0.5, 4.9]]},
    {"kind": "line", "points": [[-3.9, 0.5], [4.9, -3.9]]},
    {"kind": "text", "points": [[4.9, -3.9]], "size": 0.05, "text": "x"},
    {"kind": "stamp", "points": [[0.5, -3.9]], "size": 0.05, "symbol": "tick"},
])
def test_ink_text_and_stamps_may_sit_as_far_out_as_pieces(kind_payload):
    kind, shape, _ = parse_mark(kind_payload)
    assert json.loads(shape)["points"] == kind_payload["points"]


@pytest.mark.parametrize("kind_payload", [
    {"kind": "pen", "points": [[0.5, 0.5], [0.5, 5.1]]},
    {"kind": "text", "points": [[-4.1, 0.5]], "size": 0.05, "text": "x"},
    {"kind": "stamp", "points": [[5.1, 0.5]], "size": 0.05, "symbol": "tick"},
])
def test_and_no_further(kind_payload):
    with pytest.raises(MarkupRejected):
        parse_mark(kind_payload)
