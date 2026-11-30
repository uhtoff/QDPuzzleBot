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
        parse_mark({"kind": "pen", "points": [[0.1, 0.2], [1.4, 0.4]]})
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


def test_coordinates_beyond_the_margin_are_refused():
    for bad in ([-0.26, 0.5], [0.5, 1.26]):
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
