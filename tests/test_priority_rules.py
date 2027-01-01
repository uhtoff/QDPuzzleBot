"""bot.core.priority: what priority each puzzle and group shows. The examples are
those of docs/superpowers/specs/2027-01-01-priority-follows-design.md."""
import pytest

from bot.core.priority import GroupFacts, PuzzleFacts, work_out

# Puzzle ids, and the groups they are the targets of.
PLUM, META2, CAP, FIG, DATE, BAD, MINI = 1, 2, 3, 11, 12, 13, 14
PLUM_G, META2_G, CAP_G, OLIVE = 101, 102, 103, 104   # Olive is a plain group


def P(pid, own=None, feeds=(), informs=(), member=(), solved=False, kept=False, parent=None,
      placed=True, name=None):
    return PuzzleFacts(
        id=pid, name=name or f"P{pid}", solved=solved, own=own, kept=kept,
        feeds=frozenset(feeds), informs=frozenset(informs),
        groups=frozenset((*feeds, *informs, *member)), parent=parent, all_placed=placed)


def world(*puzzles, plum=None, meta2=None, cap=None, plum_feeds=(), plum_solved=False,
          meta2_solved=False, cap_solved=False, olive=None, plum_group=None):
    ps = {
        PLUM: P(PLUM, plum, feeds=plum_feeds, member=[PLUM_G], solved=plum_solved, name="Plum Meta"),
        META2: P(META2, meta2, member=[META2_G], solved=meta2_solved, name="Big Meta"),
        CAP: P(CAP, cap, member=[CAP_G], solved=cap_solved, name="Cedar"),
    }
    ps.update({p.id: p for p in puzzles})
    return work_out(ps.values(), [
        GroupFacts(PLUM_G, "Plum", PLUM, plum_group), GroupFacts(META2_G, "Big", META2, None),
        GroupFacts(CAP_G, "Cedar", CAP, None), GroupFacts(OLIVE, "Olive", 0, olive)])


def shown(result, *ids):
    got = [result.puzzles[i].priority for i in ids]
    return got[0] if len(ids) == 1 else got


# ---------------------------------------------- 1. at least what it feeds
def test_feeders_go_up_with_their_meta_a_hand_set_low_too():
    r = world(P(FIG, feeds=[PLUM_G]), P(DATE, "low", feeds=[PLUM_G]), plum="high")
    assert shown(r, PLUM, FIG, DATE) == ["high", "high", "high"]


def test_a_puzzle_can_be_raised_above_its_meta_and_its_floor_is_named():
    r = world(P(FIG, "very high", feeds=[PLUM_G]), plum="high")
    fig = r.puzzles[FIG]
    assert (fig.priority, fig.own, fig.unset) == ("very high", "very high", "high")
    assert (fig.floor, fig.floor_from) == ("high", ("Plum Meta",))


def test_the_whole_chain_follows():
    r = world(P(FIG, feeds=[PLUM_G]), plum_feeds=[META2_G], meta2="very high")
    assert shown(r, META2, PLUM, FIG) == ["very high", "very high", "very high"]


def test_the_highest_of_several_open_metas_wins_and_only_it_is_named():
    r = world(P(FIG, feeds=[PLUM_G, META2_G]), plum="low", meta2="high")
    assert shown(r, FIG) == "high"
    assert r.puzzles[FIG].floor_from == ("Big Meta",)


def test_two_equal_metas_are_both_named():
    r = world(P(FIG, feeds=[META2_G, PLUM_G]), plum="high", meta2="high")
    assert r.puzzles[FIG].floor_from == ("Big Meta", "Plum Meta")


# ---------------------------------------------- 2. untouched: down as well as up
def test_an_untouched_puzzle_follows_its_meta_down_and_a_hand_set_one_stays():
    r = world(P(FIG, feeds=[PLUM_G]), P(DATE, "medium", feeds=[PLUM_G]), plum="low")
    assert shown(r, FIG, DATE) == ["low", "medium"]


def test_nobody_set_anything():
    r = world(P(FIG, feeds=[PLUM_G]), P(DATE))
    assert shown(r, PLUM, FIG, DATE) == ["medium"] * 3
    assert r.puzzles[DATE].floor is None


# ---------------------------------------------- 3. feeding only solved metas
@pytest.mark.parametrize("own", [None, "medium", "high", "very high", "low"])
def test_feeding_only_solved_metas_is_low_whatever_was_set(own):
    r = world(P(FIG, own, feeds=[PLUM_G]), plum_solved=True)
    assert shown(r, FIG) == "low" and r.puzzles[FIG].floor is None


def test_reopening_the_meta_brings_the_old_priority_back():
    assert shown(world(P(FIG, "high", feeds=[PLUM_G])), FIG) == "high"


def test_raised_after_the_meta_was_solved_it_stays_raised():
    r = world(P(FIG, "high", feeds=[PLUM_G], kept=True), plum_solved=True)
    assert shown(r, FIG) == "high" and r.puzzles[FIG].unset == "low"


def test_one_open_meta_is_enough_to_keep_it():
    r = world(P(FIG, "high", feeds=[PLUM_G, META2_G]), P(DATE, feeds=[PLUM_G, META2_G]),
              plum_solved=True)
    assert shown(r, FIG, DATE) == ["high", "medium"]


@pytest.mark.parametrize("own, expected", [("high", "high"), (None, "medium")])
def test_an_answer_with_no_meta_to_go_to_keeps_it_needed(own, expected):
    r = world(P(FIG, own, feeds=[PLUM_G], placed=False), plum_solved=True)
    assert shown(r, FIG) == expected


def test_a_solved_metas_own_chain_does_not_reach_its_feeders():
    r = world(P(FIG, feeds=[PLUM_G]), plum_feeds=[META2_G], plum_solved=True, meta2="very high")
    assert shown(r, FIG) == "low"


# ---------------------------------------------- 4. solved
def test_a_solved_puzzle_shows_solved_and_nothing_can_be_set():
    r = world(P(FIG, "high", feeds=[PLUM_G], solved=True), plum="very high")
    fig = r.puzzles[FIG]
    assert (fig.priority, fig.own, fig.floor) == ("solved", "high", None)


# ---------------------------------------------- 5. groups
def test_a_group_with_a_target_shows_the_targets():
    r = world(plum="high", meta2_solved=True)
    assert (r.groups[PLUM_G].priority, r.groups[META2_G].priority) == ("high", "solved")


def test_a_targets_floor_is_its_groups_floor():
    r = world(plum_feeds=[META2_G], meta2="high")
    assert r.groups[PLUM_G] == r.puzzles[PLUM]
    assert r.groups[PLUM_G].floor_from == ("Big Meta",)


@pytest.mark.parametrize("olive, fig, date", [
    (None, "medium", "very high"), ("low", "low", "very high"), ("high", "high", "very high")])
def test_a_plain_group_is_followed_by_its_untouched_puzzles(olive, fig, date):
    r = world(P(FIG, member=[OLIVE]), P(DATE, "very high", member=[OLIVE]), olive=olive)
    assert shown(r, FIG, DATE) == [fig, date]
    assert r.groups[OLIVE].priority == (olive or "medium")


def test_a_puzzle_may_be_set_below_a_plain_group_unless_it_was_raised():
    low = world(P(FIG, "low", member=[OLIVE]))
    assert shown(low, FIG) == "low" and low.puzzles[FIG].floor is None
    raised = world(P(FIG, "low", member=[OLIVE]), olive="high")
    assert shown(raised, FIG) == "high" and raised.puzzles[FIG].floor_from == ("Olive",)


def test_a_plain_groups_priority_carries_over_when_it_gets_a_target():
    assert shown(world(plum_group="high"), PLUM) == "high"
    assert shown(world(plum_group="high", plum="low"), PLUM) == "low"


# ---------------------------------------------- 6. a plain group beside a meta
@pytest.mark.parametrize("olive, expected", [
    (None, "low"), ("medium", "low"), ("low", "low"), ("high", "high"), ("very high", "very high")])
def test_a_plain_group_keeps_a_puzzle_needed_only_when_raised_above_medium(olive, expected):
    r = world(P(BAD, feeds=[PLUM_G], member=[OLIVE]), plum_solved=True, olive=olive)
    assert shown(r, BAD) == expected


@pytest.mark.parametrize("olive, expected", [(None, "low"), ("medium", "low"), ("high", "high")])
def test_the_same_beside_an_open_low_meta(olive, expected):
    r = world(P(BAD, feeds=[PLUM_G], member=[OLIVE]), plum="low", olive=olive)
    assert shown(r, BAD) == expected


# ---------------------------------------------- 7. informing
def test_informing_a_capstone_counts_only_when_it_is_the_only_tag():
    r = world(P(FIG, informs=[CAP_G]), P(DATE, informs=[CAP_G], member=[OLIVE]),
              P(BAD, informs=[CAP_G], feeds=[PLUM_G]), cap="high")
    assert shown(r, FIG, DATE, BAD) == ["high", "medium", "medium"]


def test_a_meta_informing_only_the_capstone_follows_it():
    """Its own group is not another tag."""
    ps = [P(PLUM, informs=[CAP_G], member=[PLUM_G]), P(CAP, "high", member=[CAP_G])]
    r = work_out(ps, [GroupFacts(PLUM_G, "Plum", PLUM, None), GroupFacts(CAP_G, "Cedar", CAP, None)])
    assert shown(r, PLUM) == "high"


def test_informing_a_solved_capstone_lowers_nothing():
    r = world(P(FIG, "high", informs=[CAP_G]), P(DATE, informs=[CAP_G]), cap_solved=True)
    assert shown(r, FIG, DATE) == ["high", "medium"]


# ---------------------------------------------- children, and odd shapes
def test_a_child_follows_its_parent():
    assert shown(world(P(MINI, parent=PLUM), plum="high"), MINI) == "high"
    assert shown(world(P(MINI, parent=PLUM), plum_solved=True), MINI) == "low"
    assert shown(world(P(MINI, "high", parent=PLUM, kept=True), plum_solved=True), MINI) == "high"


def test_metas_feeding_each_other_do_not_hold_each_other_up():
    """Each keeps its own, in any order; otherwise neither could ever be lowered."""
    a = P(PLUM, "high", feeds=[META2_G], member=[PLUM_G])
    b = P(META2, None, feeds=[PLUM_G], member=[META2_G])
    groups = [GroupFacts(PLUM_G, "Plum", PLUM, None), GroupFacts(META2_G, "Big", META2, None)]
    fig = P(FIG, feeds=[META2_G])
    for order in ([a, b, fig], [fig, b, a]):
        assert shown(work_out(order, groups), PLUM, META2, FIG) == ["high", "medium", "medium"]
        assert work_out(order, groups).puzzles[PLUM].floor is None


def test_a_loop_still_follows_what_is_above_it():
    ps = [P(PLUM, feeds=[META2_G], member=[PLUM_G]),
          P(META2, feeds=[PLUM_G, CAP_G], member=[META2_G]), P(CAP, "high", member=[CAP_G])]
    gs = [GroupFacts(PLUM_G, "Plum", PLUM, None), GroupFacts(META2_G, "Big", META2, None),
          GroupFacts(CAP_G, "Cedar", CAP, None)]
    assert shown(work_out(ps, gs), META2) == "high"


def test_a_meta_feeding_itself_is_not_its_own_floor():
    r = world(plum="high", plum_feeds=[PLUM_G])
    assert r.puzzles[PLUM].priority == "high" and r.puzzles[PLUM].floor is None


def test_a_tag_to_an_unknown_group_or_target_is_ignored():
    r = work_out([P(FIG, feeds=[7, 8])], [GroupFacts(8, "Gone", 999, None)])
    assert shown(r, FIG) == "medium"
    assert r.groups[8].priority == "medium"


@pytest.mark.parametrize("stored", ["Normal", "", "nonsense"])
def test_a_value_outside_the_list_counts_as_not_set(stored):
    r = world(P(FIG, stored, feeds=[PLUM_G]), plum="high")
    assert shown(r, FIG) == "high" and r.puzzles[FIG].own is None


def test_a_long_chain_does_not_recurse():
    n = 3000
    ps = [P(i, feeds=[i + 1], member=[i]) for i in range(1, n)] + [P(n, "high", member=[n])]
    gs = [GroupFacts(i, f"G{i}", i, None) for i in range(1, n + 1)]
    assert shown(work_out(ps, gs), 1) == "high"
