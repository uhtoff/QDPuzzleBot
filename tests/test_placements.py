from bot.core import placements as pl
from bot.store.answer_data import AnswerData
from tests.conftest import make_puzzle


def ans(placements=(), feeds_nothing=False, id=0):
    return AnswerData(id=id, answer="X", placements=list(placements), feeds_nothing=feeds_nothing)


def pz(answers=None, edges=None, expected_answers=None, **kw):
    p = make_puzzle(**kw)
    if expected_answers is not None:
        p.expected_answers = expected_answers
    edges = edges or {}
    p.tag_edges = {g: set(e) for g, e in edges.items()}
    p.tags = list(edges)
    p.answers = answers
    return p


def test_eligible_targets_order_and_filter():
    p = pz(edges={3: {"feeds"}, 1: {"informs"}, 2: {"feeds"}, 4: {"feeds"}})
    assert pl.eligible_targets(p, lambda g: {3: 30, 2: 20, 1: 10}.get(g, 0)) == [3, 2]


def test_auto_place_single_target():
    a1, a2 = ans(), ans()
    p = pz([a1, a2])
    assert pl.auto_place(p, a1, [7]) is True
    assert a1.placements == [7] and a2.placements == []
    assert p.answers_dirty


def test_auto_place_single_answer_two_targets_places_on_both():
    # user, 2026-12-12: one answer, tagged into two groups, lands on both, as
    # tagging a solved puzzle into a second group already does (place_on_join).
    a = ans()
    p = pz([a])
    assert pl.auto_place(p, a, [7, 8]) is True
    assert a.placements == [7, 8]
    assert p.answers_dirty


def test_auto_place_multi_answer_two_targets_unplaced():
    a1, a2 = ans(), ans()
    assert pl.auto_place(pz([a1, a2]), a2, [7, 8]) is False
    assert a2.placements == []


def test_auto_place_expecting_two_answers_two_targets_unplaced():
    a = ans()
    assert pl.auto_place(pz([a], expected_answers=2), a, [7, 8]) is False
    assert a.placements == []


def test_auto_place_zero_targets_unplaced():
    a = ans()
    assert pl.auto_place(pz([a]), a, []) is False
    assert a.placements == []


def test_auto_place_puzzle_feeds_nothing_excludes():
    a1, a2 = ans(), ans()
    p = pz([a1, a2])
    p.feeds_nothing = True
    assert pl.auto_place(p, a1, [7]) is True
    assert a1.feeds_nothing and a1.placements == []
    assert not a2.feeds_nothing


def test_effective_placements_ignore_lost_feeds_edge():
    a = ans([1, 2])
    p = pz([a], edges={1: {"feeds"}, 2: {"informs"}})
    elig = pl.eligible_targets(p, lambda g: 100)
    assert elig == [1]
    assert pl.effective_placements(a, elig) == [1]
    assert pl.answer_state(a, elig) == "assigned"
    assert pl.answer_state(a, []) == "unassigned"


def test_answer_state_assigned_beats_excluded():
    assert pl.answer_state(ans([1], feeds_nothing=True), [1]) == "assigned"
    assert pl.answer_state(ans([], feeds_nothing=True), [1]) == "excluded"


def test_place_only_replaces_and_clears_feeds_nothing():
    a1, a2 = ans([1]), ans([5])
    p = pz([a1, a2])
    p.feeds_nothing = True
    assert pl.place(p, a1, 2, only=True) is True
    assert a1.placements == [2]
    assert p.feeds_nothing is False
    assert a2.placements == [5]
    assert p.answers_dirty


def test_place_additive_no_duplicates():
    a = ans([1])
    p = pz([a])
    assert pl.place(p, a, 1, only=False) is False
    assert pl.place(p, a, 2, only=False) is True
    assert a.placements == [1, 2]


def test_place_all_adds_to_existing():
    a1, a2 = ans([1]), ans()
    p = pz([a1, a2])
    assert pl.place_all(p, 2, only=False) is True
    assert a1.placements == [1, 2] and a2.placements == [2]


def test_unplace_all_only_that_group():
    a1, a2 = ans([1, 2]), ans([2, 3])
    p = pz([a1, a2])
    assert pl.unplace_all(p, 2) is True
    assert a1.placements == [1] and a2.placements == [3]
    assert pl.unplace_all(p, 2) is False
    assert pl.unplace(p, a1, 9) is False


def test_set_answer_feeds_nothing_clears_placements():
    a1, a2 = ans([1]), ans([1])
    p = pz([a1, a2])
    assert pl.set_answer_feeds_nothing(p, a1, True) is True
    assert a1.feeds_nothing and a1.placements == []
    assert a2.placements == [1] and not a2.feeds_nothing
    assert pl.set_answer_feeds_nothing(p, a1, True) is False


def test_set_puzzle_feeds_nothing_on_then_off():
    a1, a2 = ans([1]), ans([2])
    p = pz([a1, a2])
    assert pl.set_puzzle_feeds_nothing(p, True) is True
    assert p.feeds_nothing and a1.feeds_nothing and a2.feeds_nothing
    assert a1.placements == [] and a2.placements == []
    assert pl.set_puzzle_feeds_nothing(p, False) is True
    assert not p.feeds_nothing and not a1.feeds_nothing and not a2.feeds_nothing


def test_none_answers_do_not_crash():
    p = pz(None)
    assert pl.place_all(p, 1, only=False) is False
    assert pl.unplace_all(p, 1) is False
    assert pl.set_puzzle_feeds_nothing(p, True) is True


def test_is_unassigned_puzzle():
    assert pl.is_unassigned_puzzle(pz([ans()]), []) is True
    assert pl.is_unassigned_puzzle(pz([]), []) is True  # unsolved untagged, no answers yet
    assert pl.is_unassigned_puzzle(pz([ans()], edges={1: {"feeds"}}), [1]) is True  # answer unplaced
    assert pl.is_unassigned_puzzle(pz([]), [1]) is False  # tagged
    flagged = pz([])
    flagged.feeds_nothing = True
    assert pl.is_unassigned_puzzle(flagged, []) is False
    assert pl.is_unassigned_puzzle(pz([ans([1]), ans()]), [1]) is True
    assert pl.is_unassigned_puzzle(pz([ans(feeds_nothing=True), ans(feeds_nothing=True)]), []) is False
    done = pz([])
    done.expected_answers = 0
    assert pl.is_unassigned_puzzle(done, []) is False
    # A target puzzle is unassigned by the same rule as any puzzle (ruling 1c, 2026-12-11).
    assert pl.is_unassigned_puzzle(pz([ans()], is_target=True), []) is True
    assert pl.is_unassigned_puzzle(pz([ans([1])], edges={1: {"feeds"}}, is_target=True), [1]) is False
    assert pl.is_unassigned_puzzle(pz([ans()], mini_of=5), []) is False
    # In a plain group nothing is unassigned (user, 2026-12-27).
    assert pl.is_unassigned_puzzle(pz([ans([1]), ans()]), [1], in_plain_group=True) is False
    assert pl.is_unassigned_puzzle(pz([]), [], in_plain_group=True) is False


def test_plain_group_ids_are_the_groups_without_a_target():
    assert pl.plain_group_ids([(1, {"feeds"}, 90), (2, {"none"}, 0), (3, {"feeds"}, 0),
                               (4, {"none"}, 91)]) == [2, 3]


# --- place_on_join: which answers join a group the puzzle is tagged into ---------

def test_join_single_answer_feeds_both_metas():
    a = ans([1], id=1)
    p = pz([a], expected_answers=1)
    assert pl.place_on_join(p, 2, ()) is True
    assert a.placements == [1, 2]


def test_join_multi_answer_brings_only_unplaced_answers():
    on_m1, on_m2, loose = ans([1], id=1), ans([2], id=2), ans(id=3)
    p = pz([on_m1, on_m2, loose], expected_answers=3)
    pl.place_on_join(p, 9, [1, 2, 9])
    assert (on_m1.placements, on_m2.placements, loose.placements) == ([1], [2], [9])


def test_join_multi_answer_ignores_stale_placements():
    # A placement on a group the puzzle no longer feeds is not "on another meta".
    a, b = ans([5], id=1), ans(id=2)
    pl.place_on_join(pz([a, b]), 9, [9])
    assert a.placements == [5, 9] and b.placements == [9]


def test_join_multi_answer_keeps_feeds_nothing_answers_out():
    out, loose = ans(feeds_nothing=True, id=1), ans(id=2)
    p = pz([out, loose])
    pl.place_on_join(p, 9, [9])
    assert out.placements == [] and out.feeds_nothing
    assert loose.placements == [9]


def test_join_multi_answer_clears_a_puzzle_level_feeds_nothing():
    a, b = ans(feeds_nothing=True, id=1), ans(feeds_nothing=True, id=2)
    p = pz([a, b])
    p.feeds_nothing = True
    pl.place_on_join(p, 9, [9])
    assert not p.feeds_nothing
    assert a.placements == [9] and b.placements == [9]


def test_join_counts_expected_answers_as_multi():
    # One answer in so far, three expected: already a multi-answer puzzle.
    a = ans([1], id=1)
    p = pz([a], expected_answers=3)
    assert pl.place_on_join(p, 2, [1, 2]) is False
    assert a.placements == [1]
