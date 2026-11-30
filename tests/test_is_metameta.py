"""Metameta keys off real feeds-edge members that are themselves targets of
other groups. With the 'none' target-self-edge model, a target no longer counts
as a feeds-member of its own group, so a plain meta is not misclassified as a
metameta (the bug the 'none' model fixes).

Was puzzle_service.is_metameta (the "any feeds member is a target" rule, removed
in S2); re-pointed at the one derivation, matching.meta_kind, which asks that
EVERY feeds member other than the group's own target is a target.
"""
from bot.core.matching import meta_kind
from tests.conftest import make_puzzle, make_round


def test_target_with_none_self_edge_alone_is_not_metameta():
    # Regression: with the OLD 'feeds' default the target sat in target_puzzle_ids
    # AND carried a 'feeds' edge, so is_metameta returned True for every meta.
    grp = make_round(id=5, target_puzzle_id=7)
    target = make_puzzle(id=7, is_target=True)
    target.tag_edges = {5: {"none"}}
    assert meta_kind(grp, [target]) != "metameta"


def test_plain_feeder_is_not_metameta():
    # A meta fed by an ordinary (non-target) puzzle is a plain meta.
    grp = make_round(id=5, target_puzzle_id=7)
    target = make_puzzle(id=7, is_target=True)
    target.tag_edges = {5: {"none"}}
    feeder = make_puzzle(id=8)
    feeder.tag_edges = {5: {"feeds"}}
    assert meta_kind(grp, [target, feeder]) == "meta"


def test_feeds_member_that_is_a_target_is_metameta():
    # A feeds-edge member that is itself the target of another group makes this a
    # metameta (it aggregates meta answers, not feeder answers).
    grp = make_round(id=5, target_puzzle_id=7)
    target = make_puzzle(id=7, is_target=True)
    target.tag_edges = {5: {"none"}}
    submeta = make_puzzle(id=8, is_target=True)   # the target of another group
    submeta.tag_edges = {5: {"feeds"}}
    assert meta_kind(grp, [target, submeta]) == "metameta"


def test_one_ordinary_feeder_beside_a_submeta_is_a_meta():
    # Decided 2026-11-29 (S2): ALL, not ANY. The old rule called this a metameta.
    grp = make_round(id=5, target_puzzle_id=7)
    target = make_puzzle(id=7, is_target=True)
    target.tag_edges = {5: {"none"}}
    submeta = make_puzzle(id=8, is_target=True)
    submeta.tag_edges = {5: {"feeds"}}
    feeder = make_puzzle(id=9)
    feeder.tag_edges = {5: {"feeds"}}
    assert meta_kind(grp, [target, submeta, feeder]) == "meta"


def test_self_feeding_target_alone_is_a_meta():
    # M6: the group's own target is not one of its feeds members.
    grp = make_round(id=5, target_puzzle_id=7)
    target = make_puzzle(id=7, is_target=True)
    target.tag_edges = {5: {"feeds"}}
    assert meta_kind(grp, [target]) == "meta"
