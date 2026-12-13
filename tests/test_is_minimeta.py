"""Unit tests for derive_is_minimeta — the derived flag that says a puzzle has
minis: structure only (it owns mini children). The legacy puzzle_type marker is
still written but never read, so the UI never gates on it.
"""
from bot.web.data import derive_is_minimeta


def test_has_children_is_minimeta():
    p = {"id": 1, "mini_puzzles": [{"id": 2}], "puzzle_type": ""}
    derive_is_minimeta([p])
    assert p["is_minimeta"] is True


def test_type_flag_only_is_not_minimeta():
    # The marker alone no longer counts: a puzzle whose minis were all deleted keeps
    # puzzle_type 'Minimeta' (as it does after deleting its last mini one at a time)
    # and has none. A marker with a mini is, as before, a puzzle with minis.
    p = {"id": 1, "mini_puzzles": [], "puzzle_type": "Minimeta"}
    derive_is_minimeta([p])
    assert p["is_minimeta"] is False
    p = {"id": 1, "mini_puzzles": [{"id": 2}], "puzzle_type": "Minimeta"}
    derive_is_minimeta([p])
    assert p["is_minimeta"] is True


def test_no_children_no_flag_is_not_minimeta():
    p = {"id": 1, "mini_puzzles": [], "puzzle_type": "Cryptic"}
    derive_is_minimeta([p])
    assert p["is_minimeta"] is False


def test_children_override_editable_type():
    # Type edited away from Minimeta but minis still exist — still a minimeta.
    p = {"id": 1, "mini_puzzles": [{"id": 2}], "puzzle_type": "Cryptic"}
    derive_is_minimeta([p])
    assert p["is_minimeta"] is True
