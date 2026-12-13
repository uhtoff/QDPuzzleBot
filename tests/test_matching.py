import pytest

from bot.core import matching as m
from bot.core import placements as pl
from bot.store.answer_data import AnswerData
from bot.store.tag_group_data import TagGroupData
from tests.conftest import make_puzzle

FIRE, WATER, SKY, EARTH, SUN = 1, 2, 3, 4, 5
M1_ID = 101


def _group(gid, name, target, expected, confirmed=True):
    g = TagGroupData()
    g.id = gid
    g.name = name
    g.type = "Metapuzzle"
    g.target_puzzle_id = target
    g.expected_feeding_answers = expected
    g.expected_feeding_answers_confirmed = confirmed
    return g


def _pz(pid, name, *, solved=False, answers=None, feeds=(), expected=1,
        feeds_nothing=False, parent=None, is_target=False, mini_group=None,
        confirmed=True):
    p = make_puzzle(id=pid, name=name, solved=solved, is_target=is_target,
                    mini_of=parent, mini_group_id=mini_group)
    p.expected_answers_confirmed = confirmed
    p.expected_answers = expected
    p.feeds_nothing = feeds_nothing
    p.answers = answers if answers is not None else []
    for g in feeds:
        p.add_edge(g, "feeds")
    return p


def _a(text, placements=(), feeds_nothing=False):
    return AnswerData(answer=text, placements=list(placements), feeds_nothing=feeds_nothing)


def _fixture():
    groups = [
        _group(FIRE, "Fire", M1_ID, 5),
        _group(WATER, "Water", 102, 6, confirmed=False),
        _group(SKY, "Sky", 103, None),
        _group(EARTH, "Earth", 104, 2),
        _group(SUN, "Sun", 105, 3),
    ]
    puzzles = [
        _pz(1, "P1", solved=True, answers=[_a("KIWI", [FIRE])], feeds=[FIRE]),
        _pz(2, "P2", feeds=[FIRE]),
        _pz(3, "P3", expected=2, answers=[_a("FIG", [FIRE])], feeds=[FIRE]),
        _pz(4, "P4", solved=True,
            answers=[_a("LEMON", [FIRE]), _a("LIME")], feeds=[FIRE, WATER]),
        _pz(5, "P5", expected=2, answers=[_a("PEAR", [WATER])], feeds=[WATER, SKY]),
        _pz(6, "P6"),
        _pz(7, "P7", solved=True, answers=[_a("PLUM")]),
        _pz(8, "P8", solved=True, answers=[_a("DATE", feeds_nothing=True)]),
        _pz(9, "P9", feeds_nothing=True),
        _pz(10, "P10", solved=True, expected=0, answers=[], feeds=[EARTH]),
        _pz(11, "P11", solved=True, answers=[_a("GRAPE", [EARTH])], feeds=[EARTH]),
        _pz(12, "P12", solved=True, answers=[_a("OLIVE", [EARTH])], feeds=[EARTH]),
        _pz(13, "P13", solved=True, answers=[_a("MELON", [EARTH])], feeds=[EARTH]),
        _pz(14, "P14", solved=True, answers=[_a("PEACH", [FIRE])]),
        _pz(15, "P15", parent=3, feeds=[FIRE]),
        _pz(M1_ID, "M1", solved=True, is_target=True,
            answers=[_a("EMBER", [SUN])], feeds=[SUN]),
    ]
    return groups, puzzles


def _by_id(groups, gid):
    return next(g for g in groups if g.id == gid)


def _pid(puzzles, name):
    return next(p for p in puzzles if p.name == name)


def _count(groups, puzzles, gid):
    target_of = {g.id: g.target_puzzle_id for g in groups}
    return m.group_count(_by_id(groups, gid), puzzles, target_of)


@pytest.mark.parametrize("gid,assigned,pending,expected,confirmed,need", [
    (FIRE, 3, 1, 5, True, 1),
    (WATER, 1, 0, 6, False, 5),
    (SKY, 0, 1, None, True, None),
    (EARTH, 3, 0, 2, True, -1),
    # A target puzzle's answer counts like any puzzle's (user, 2026-12-10/11): M1 is
    # Fire's target, and its EMBER is placed on Sun.
    (SUN, 1, 0, 3, True, 2),
])
def test_group_counts_match_worked_examples(gid, assigned, pending, expected, confirmed, need):
    groups, puzzles = _fixture()
    c = _count(groups, puzzles, gid)
    assert c == m.MetaCount(gid, assigned, pending, expected, confirmed, need)


def test_group_count_counts_an_unsolved_target_puzzle_as_pending():
    """A target puzzle tagged feeds into another group, with nothing placed there
    yet, is one more answer to come -- exactly as for any other puzzle."""
    groups, puzzles = _fixture()
    puzzles.append(_pz(102, "M2", is_target=True, feeds=[SUN]))
    c = _count(groups, puzzles, SUN)
    assert (c.assigned, c.pending, c.need) == (1, 1, 1)


def test_group_count_counts_a_target_puzzle_feeding_its_own_group():
    """Fire's target also feeds Fire: its answer placed there is one of Fire's."""
    groups, puzzles = _fixture()
    m1 = _pid(puzzles, "M1")
    m1.add_edge(FIRE, "feeds")
    m1.answers.append(_a("ASH", [FIRE]))
    c = _count(groups, puzzles, FIRE)
    assert (c.assigned, c.pending, c.need) == (4, 1, 0)


def test_group_count_still_skips_a_child_puzzle():
    """P15 is a child of P3 carrying a feeds tag to Fire; until children are tagged
    onto their parent (the subpuzzle tag) they are in no group's count."""
    groups, puzzles = _fixture()
    _pid(puzzles, "P15").answers = [_a("SEED", [FIRE])]
    c = _count(groups, puzzles, FIRE)
    assert (c.assigned, c.pending) == (3, 1)


def test_listed_metas_includes_a_group_fed_only_by_target_puzzles():
    """Ruling 1e (user, 2026-12-11): Sun, fed only by a target puzzle, is listed
    like any group that takes feeds tags. "metameta" is still its label."""
    groups, puzzles = _fixture()
    assert [g.name for g in m.listed_metas(groups, puzzles)] == ["Fire", "Water", "Sky", "Earth", "Sun"]
    assert m.meta_kind(_by_id(groups, SUN), puzzles) == "metameta"
    assert m.meta_kind(_by_id(groups, FIRE), puzzles) == "meta"


def _place(puzzles, pname, text, gid):
    p = _pid(puzzles, pname)
    a = next(a for a in p.answers if a.answer == text)
    pl.place(p, a, gid, only=False)
    if not p.has_edge(gid, "feeds"):
        p.add_edge(gid, "feeds")


def _first_answer_p2(groups, puzzles):
    p = _pid(puzzles, "P2")
    p.answers = [_a("NEW", [FIRE])]
    p.solved = True


def _p6_to_earth(groups, puzzles):
    _pid(puzzles, "P6").add_edge(EARTH, "feeds")


@pytest.mark.parametrize("steps,gid,ask", [
    ([("P7", "PLUM", EARTH)], EARTH, True),
    ([("P7", "PLUM", FIRE)], FIRE, False),
    ([("P7", "PLUM", FIRE), ("P4", "LIME", FIRE)], FIRE, True),
    ([("P4", "LIME", WATER)], WATER, False),
    ([("P7", "PLUM", SKY)], SKY, False),
    ([("P11", "GRAPE", EARTH)], EARTH, False),
    (_first_answer_p2, FIRE, False),
    (_p6_to_earth, EARTH, True),
])
def test_overfill_checks(steps, gid, ask):
    if callable(steps):
        before_g, before_p = _fixture()
        before = _count(before_g, before_p, gid)
        groups, puzzles = _fixture()
        steps(groups, puzzles)
    else:
        groups, puzzles = _fixture()
        for pname, text, g in steps[:-1]:
            _place(puzzles, pname, text, g)
        before = _count(groups, puzzles, gid)
        _place(puzzles, *steps[-1][:2], steps[-1][2])
    after = _count(groups, puzzles, gid)
    assert m.is_overfill(before, after) is ask


def test_format_helpers():
    assert m.format_expected(5, True) == "5"
    assert m.format_expected(6, False) == "6?"
    assert m.format_expected(None, True) == ""


# --- meta kind: self-feed and mixed feeders (S2/M6) -------------------------
# Mirrored in frontend/src/lib/matchingFixture.ts metaKindFixture(); keep the
# two in step. A group is a metameta only when EVERY feeds member other than
# its own target is some group's target.
K_FIRE, K_WATER, K_SKY, K_SUN, K_EARTH, K_HOLD = 1, 2, 3, 5, 4, 6


def _kind_fixture():
    def grp(gid, target, gtype="Metapuzzle"):
        g = _group(gid, f"g{gid}", target, None)
        g.type = gtype
        return g

    groups = [
        grp(K_FIRE, 100),               # target self-feeds, no other member
        grp(K_WATER, 102),              # an ordinary feeder plus one sub-meta
        grp(K_SKY, 101),                # a plain meta
        grp(K_SUN, 103),                # only sub-metas feed it
        grp(K_EARTH, 104),              # self-feeds plus one sub-meta
        grp(K_HOLD, 105, "Capstone"),   # Capstone-typed, target self-feeds
    ]

    def pz(pid, edges, *, target=False):
        p = make_puzzle(id=pid, name=f"P{pid}", is_target=target)
        for gid, edge in edges:
            p.add_edge(gid, edge)
        return p

    puzzles = [
        pz(100, [(K_FIRE, "feeds"), (K_EARTH, "feeds")], target=True),
        pz(101, [(K_SKY, "target"), (K_WATER, "feeds"), (K_SUN, "feeds")], target=True),
        pz(102, [(K_WATER, "target"), (K_SUN, "feeds")], target=True),
        pz(103, [(K_SUN, "target")], target=True),
        pz(104, [(K_EARTH, "feeds")], target=True),
        pz(105, [(K_HOLD, "feeds")], target=True),
        pz(1, [(K_WATER, "feeds")]),
        pz(2, [(K_SKY, "feeds")]),
    ]
    return groups, puzzles


@pytest.mark.parametrize("gid,kind", [
    (K_FIRE, "meta"),        # M6: the self-feed is not a member, so not a metameta
    (K_WATER, "meta"),       # S2: mixed feeders are a meta (the old "any" rule said metameta)
    (K_SKY, "meta"),
    (K_SUN, "metameta"),
    (K_EARTH, "metameta"),   # the self-feed does not stop a metameta either
    (K_HOLD, "capstone"),    # no member besides the target: the stored type
])
def test_meta_kind_self_feed_and_mixed(gid, kind):
    groups, puzzles = _kind_fixture()
    assert m.meta_kind(_by_id(groups, gid), puzzles) == kind


def test_listed_metas_with_self_feed_and_mixed():
    groups, puzzles = _kind_fixture()
    # Every kind that takes feeds tags; the Capstone-typed K_HOLD stays out.
    assert [g.id for g in m.listed_metas(groups, puzzles)] == [K_FIRE, K_WATER, K_SKY, K_SUN, K_EARTH]


@pytest.mark.parametrize("kind,takes", [
    ("meta", True), ("metameta", True), ("capstone", False), ("runaround", False), (None, False),
])
def test_takes_feeding_answers(kind, takes):
    assert m.takes_feeding_answers(kind) is takes


# --- Expect, Assigned and Need count a puzzle's minis (stage 2b, spec "Counts") ---

XG, XT = 7, 700   # X's group and X's puzzle id
OG, OT = 8, 800   # another group with its own minis


def _minis(group, parent, n, *, start=1000, solved=0, **kw):
    """*n* minis of *parent* tagged into *group*; the first *solved* are solved
    with one answer each."""
    out = []
    for i in range(n):
        done = i < solved
        out.append(_pz(start + i, f"mini{start + i}", parent=parent, mini_group=group,
                       solved=done, answers=[_a(f"A{start + i}")] if done else [], **kw))
    return out


def _x_count(puzzles, groups=None, gid=XG):
    groups = groups or [_group(XG, "X", XT, None)]
    return _count(groups, puzzles, gid)


def test_group_without_minis_and_nothing_stored_stays_unknown():
    puzzles = [_pz(1, "Y", solved=True, answers=[_a("YA", [XG])], feeds=[XG])]
    c = _x_count(puzzles)
    assert (c.assigned, c.pending, c.expected, c.need) == (1, 0, None, None)
    assert c.confirmed is True


def test_example_c_five_minis_three_solved_and_a_placed_feeder():
    puzzles = _minis(XG, XT, 5, solved=3) + [
        _pz(1, "Y", solved=True, answers=[_a("YA", [XG])], feeds=[XG])]
    c = _x_count(puzzles)
    assert (c.assigned, c.pending, c.expected, c.need) == (4, 2, 6, 0)


def test_default_expect_is_the_mini_total_with_one_mini_expecting_two():
    puzzles = _minis(XG, XT, 5)
    puzzles[0].expected_answers = 2
    c = _x_count(puzzles)
    assert c.expected == 6
    assert m.mini_total(_group(XG, "X", XT, None), puzzles) == 6


def test_default_expect_adds_a_feeder_and_its_own_count():
    puzzles = _minis(XG, XT, 5)
    puzzles[0].expected_answers = 2
    puzzles.append(_pz(1, "Y", feeds=[XG]))
    assert _x_count(puzzles).expected == 7


def test_default_expect_is_a_guess_when_one_mini_is_a_guess():
    puzzles = _minis(XG, XT, 3)
    puzzles[1].expected_answers_confirmed = False
    assert _x_count(puzzles).confirmed is False
    puzzles[1].expected_answers_confirmed = True
    assert _x_count(puzzles).confirmed is True


def test_default_expect_is_a_guess_when_the_feeder_is_a_guess():
    puzzles = _minis(XG, XT, 2) + [_pz(1, "Y", feeds=[XG], confirmed=False)]
    assert _x_count(puzzles).confirmed is False


def test_stored_expect_wins_whatever_the_minis_are():
    puzzles = _minis(XG, XT, 5)
    c = _x_count(puzzles, [_group(XG, "X", XT, 8)])
    assert (c.expected, c.confirmed, c.need) == (8, True, 8 - 0 - 5)
    c = _x_count(puzzles, [_group(XG, "X", XT, 8, confirmed=False)])
    assert (c.expected, c.confirmed) == (8, False)


def test_a_mini_expecting_three_with_one_answer_is_assigned_one_pending_two():
    mini = _pz(1000, "m", parent=XT, mini_group=XG, expected=3, answers=[_a("ONE")])
    c = _x_count([mini])
    assert (c.assigned, c.pending, c.expected, c.need) == (1, 2, 3, 0)


def test_all_of_a_minis_outstanding_answers_are_pending():
    """User, 2026-12-13: two minis, one expecting 1 with none in, one expecting 3
    with 1 in: Expect 4, Assigned 1, pending 3, Need 0."""
    puzzles = [
        _pz(1000, "a", parent=XT, mini_group=XG, expected=1),
        _pz(1001, "b", parent=XT, mini_group=XG, expected=3, answers=[_a("ONE")]),
    ]
    c = _x_count(puzzles)
    assert (c.assigned, c.pending, c.expected, c.need) == (1, 3, 4, 0)


def test_a_solved_mini_adds_no_pending_even_short_of_its_count():
    mini = _pz(1000, "m", parent=XT, mini_group=XG, expected=3, solved=True,
               answers=[_a("ONE")])
    c = _x_count([mini])
    assert (c.assigned, c.pending) == (1, 0)


def test_a_mini_of_another_group_is_not_counted_here():
    groups = [_group(XG, "X", XT, None), _group(OG, "O", OT, None)]
    puzzles = (_minis(XG, XT, 2, start=1000, solved=1)
               + _minis(OG, OT, 3, start=2000, solved=3))
    x = _x_count(puzzles, groups, XG)
    o = _x_count(puzzles, groups, OG)
    assert (x.assigned, x.pending, x.expected) == (1, 1, 2)
    assert (o.assigned, o.pending, o.expected) == (3, 0, 3)
    assert m.mini_total(groups[0], puzzles) == 2
