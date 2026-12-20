"""PuzzleService seams that place a puzzle's given answers on its minis' hidden groups.

Mocked DAOs. Pure Meta Soup (P, id 1) holds given ARIEL, BAKER, CAROL; its minis
are Split Pea (#1, id 11) and Oxtail (#2, id 12). Split Pea has a hidden group
(id 101, expects 2) holding ARIEL and BAKER; BAKER is also on Oxtail's group
(id 102) in the tests that give Oxtail one.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.given import GivenOnMini
from bot.core.puzzle_service import PuzzleService
from bot.store.answer_data import AnswerData
from tests.conftest import make_hunt, make_puzzle, make_round

SPLIT_GROUP, OXTAIL_GROUP, NEW_GROUP = 101, 102, 103


def _given(*placed):
    """ARIEL (5), BAKER (6), CAROL (7), each with the placements given."""
    return [AnswerData(id=i, answer=t, position=n, placements=list(p))
            for n, (i, t, p) in enumerate(zip((5, 6, 7), ("ARIEL", "BAKER", "CAROL"), placed))]


def _group(gid, target, expected=None, confirmed=True):
    g = make_round(id=gid, target_puzzle_id=target, category_id=None)
    g.type = "Minimeta"
    g.expected_feeding_answers = expected
    g.expected_feeding_answers_confirmed = confirmed
    return g


class Soup:
    def __init__(self):
        self.hunt = make_hunt()
        self.parent = make_puzzle(id=1, name="Pure Meta Soup")
        self.split_pea = make_puzzle(id=11, name="Split Pea", mini_of=1)
        self.oxtail = make_puzzle(id=12, name="Oxtail", mini_of=1)
        self.parent.given_answers = _given([SPLIT_GROUP], [SPLIT_GROUP], [])
        self.ariel, self.baker, self.carol = self.parent.given_answers
        self.split_group = _group(SPLIT_GROUP, 11, expected=2)
        self.new_group = _group(NEW_GROUP, 12)
        # Hidden groups by target puzzle id; Oxtail has none until one is made.
        self.hidden = {11: self.split_group}


@pytest.fixture
def soup():
    return Soup()


@pytest.fixture
def db(soup):
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as m:
        m.place_given.return_value = True
        m.unplace_given.return_value = True
        m.clear_given_placements.return_value = 1
        m.set_given_feeds_nothing.return_value = True
        m.get_minis.side_effect = lambda pid: [soup.split_pea, soup.oxtail] if pid == 1 else []
        m.get_by_attr.side_effect = lambda id: {1: soup.parent, 11: soup.split_pea,
                                                 12: soup.oxtail}.get(id)
        m.get_given_answers.side_effect = lambda pid: list(soup.parent.given_answers)
        yield m


@pytest.fixture
def groups(soup):
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as m:
        m.get_minimeta_group.side_effect = lambda pid: soup.hidden.get(pid)

        def create(name, hunt_id, target):
            soup.hidden[target] = soup.new_group
            return soup.new_group
        m.create_minimeta_group.side_effect = create
        m.get_given_groups.side_effect = lambda pid: (
            {k: v for k, v in soup.hidden.items() if k in (11, 12)} if pid == 1 else {})
        yield m


@pytest.fixture
def notifier():
    n = MagicMock()
    n.board_changed = AsyncMock()
    n.announce = AsyncMock()
    return n


@pytest.fixture
def service(db, groups, notifier):
    bot = MagicMock()
    bot.get_cog.return_value = None
    return PuzzleService(bot, notifier=notifier)


# --- place ------------------------------------------------------------------

async def test_place_makes_the_minis_group_then_places(service, soup, db, groups):
    assert await service.place_given_answer(
        soup.hunt, soup.parent, soup.oxtail, soup.ariel.id, only=False) is True
    groups.create_minimeta_group.assert_called_once_with("Oxtail", soup.hunt.id, 12)
    db.place_given.assert_called_once_with(1, 5, NEW_GROUP, only=False)


async def test_place_on_a_mini_that_has_a_group_makes_none(service, soup, db, groups):
    await service.place_given_answer(soup.hunt, soup.parent, soup.split_pea, soup.carol.id,
                                     only=True)
    groups.create_minimeta_group.assert_not_called()
    db.place_given.assert_called_once_with(1, 7, SPLIT_GROUP, only=True)


async def test_place_returns_what_the_store_says(service, soup, db):
    db.place_given.return_value = False
    assert await service.place_given_answer(
        soup.hunt, soup.parent, soup.split_pea, soup.ariel.id, only=False) is False


async def test_place_adds_no_tag_announces_nothing_refreshes_nothing(service, soup, db, notifier):
    with patch.object(service, "_gsheet_cog") as gsheet:
        await service.place_given_answer(soup.hunt, soup.parent, soup.oxtail, soup.ariel.id,
                                         only=False)
    # The new group's own target tag (from _hidden_group_for), and nothing else.
    db.tag_puzzle_with_edge.assert_called_once_with(12, NEW_GROUP, "target")
    db.commit.assert_not_called()
    db.move_subpuzzle_tag.assert_not_called()
    notifier.announce.assert_not_called()
    gsheet.assert_not_called()


async def test_place_refuses_a_mini_of_another_puzzle_and_an_unknown_answer(service, soup, db,
                                                                            groups):
    stranger = make_puzzle(id=77, mini_of=999)
    with pytest.raises(ValueError, match="not a mini"):
        await service.place_given_answer(soup.hunt, soup.parent, stranger, soup.ariel.id,
                                         only=False)
    with pytest.raises(ValueError, match="not a mini"):
        # The parent itself, and an ordinary puzzle, are not minis of it either.
        await service.place_given_answer(soup.hunt, soup.parent, soup.parent, soup.ariel.id,
                                         only=False)
    with pytest.raises(LookupError):
        await service.place_given_answer(soup.hunt, soup.parent, soup.oxtail, 4242, only=False)
    db.place_given.assert_not_called()
    groups.create_minimeta_group.assert_not_called()


async def test_place_refuses_a_parent_that_is_itself_a_mini(service, soup, db, groups):
    soup.parent.mini_of = 50
    with pytest.raises(GivenOnMini):
        await service.place_given_answer(soup.hunt, soup.parent, soup.oxtail, soup.ariel.id,
                                         only=False)
    db.place_given.assert_not_called()
    groups.create_minimeta_group.assert_not_called()


async def test_place_reloads_the_given_answers_with_their_placements(service, soup, db):
    fresh = _given([SPLIT_GROUP], [SPLIT_GROUP], [NEW_GROUP])
    db.get_given_answers.side_effect = lambda pid: fresh if pid == 1 else []
    await service.place_given_answer(soup.hunt, soup.parent, soup.oxtail, soup.carol.id,
                                     only=False)
    assert soup.parent.given_answers is fresh
    # Only the mini is re-read (the stale-mini guard); the parent never is.
    assert [c.kwargs for c in db.get_by_attr.call_args_list] == [{"id": 12}]


# --- unplace ----------------------------------------------------------------

async def test_unplace_takes_the_one_placement(service, soup, db, groups):
    await service.unplace_given_answer(soup.hunt, soup.parent, soup.split_pea, soup.ariel.id)
    db.unplace_given.assert_called_once_with(1, 5, SPLIT_GROUP)
    groups.create_minimeta_group.assert_not_called()


async def test_unplace_refuses_when_not_placed(service, soup, db, groups):
    # ARIEL is on Split Pea only; Oxtail has no group at all.
    with pytest.raises(ValueError, match="not placed"):
        await service.unplace_given_answer(soup.hunt, soup.parent, soup.oxtail, soup.ariel.id)
    # CAROL is on nothing; Split Pea has a group.
    with pytest.raises(ValueError, match="not placed"):
        await service.unplace_given_answer(soup.hunt, soup.parent, soup.split_pea, soup.carol.id)
    db.unplace_given.assert_not_called()
    groups.create_minimeta_group.assert_not_called()


async def test_unplace_refuses_a_stranger_and_an_unknown_answer(service, soup, db):
    with pytest.raises(ValueError, match="not a mini"):
        await service.unplace_given_answer(soup.hunt, soup.parent,
                                           make_puzzle(id=77, mini_of=999), soup.ariel.id)
    with pytest.raises(LookupError):
        await service.unplace_given_answer(soup.hunt, soup.parent, soup.split_pea, 4242)
    db.unplace_given.assert_not_called()


# --- clear / feeds nothing --------------------------------------------------

async def test_clear_removes_every_placement(service, soup, db):
    await service.clear_given_placements(soup.hunt, soup.parent, soup.baker.id)
    db.clear_given_placements.assert_called_once_with(1, 6)


async def test_clear_refuses_an_unknown_answer_and_a_mini_parent(service, soup, db):
    with pytest.raises(LookupError):
        await service.clear_given_placements(soup.hunt, soup.parent, 4242)
    soup.parent.mini_of = 50
    with pytest.raises(GivenOnMini):
        await service.clear_given_placements(soup.hunt, soup.parent, soup.baker.id)
    db.clear_given_placements.assert_not_called()


async def test_feeds_nothing_writes_through_the_store(service, soup, db):
    await service.set_given_feeds_nothing(soup.hunt, soup.parent, soup.carol.id, True)
    await service.set_given_feeds_nothing(soup.hunt, soup.parent, soup.carol.id, False)
    assert [c.args for c in db.set_given_feeds_nothing.call_args_list] == [(1, 7, True),
                                                                          (1, 7, False)]


async def test_feeds_nothing_refuses_an_unknown_answer(service, soup, db):
    with pytest.raises(LookupError):
        await service.set_given_feeds_nothing(soup.hunt, soup.parent, 4242, True)
    db.set_given_feeds_nothing.assert_not_called()


# --- expected ---------------------------------------------------------------

async def test_set_expected_on_a_mini_makes_its_group_and_stores_the_count(service, soup,
                                                                          groups):
    await service.set_given_expected(soup.hunt, soup.oxtail, 9, confirmed=False)
    groups.create_minimeta_group.assert_called_once_with("Oxtail", soup.hunt.id, 12)
    groups.set_expected_feeding_answers.assert_called_once_with(NEW_GROUP, 9, False)


async def test_set_expected_none_clears_and_confirms(service, soup, groups):
    await service.set_given_expected(soup.hunt, soup.split_pea, None, confirmed=False)
    groups.set_expected_feeding_answers.assert_called_once_with(SPLIT_GROUP, None, True)


async def test_set_expected_none_on_a_mini_with_no_group_makes_none(service, soup, groups):
    await service.set_given_expected(soup.hunt, soup.oxtail, None, confirmed=True)
    groups.create_minimeta_group.assert_not_called()
    groups.set_expected_feeding_answers.assert_not_called()


@pytest.mark.parametrize("count", [0, 201, -3])
async def test_set_expected_refuses_a_bad_count(service, soup, groups, count):
    with pytest.raises(ValueError, match="bad count"):
        await service.set_given_expected(soup.hunt, soup.oxtail, count, confirmed=True)
    groups.create_minimeta_group.assert_not_called()
    groups.set_expected_feeding_answers.assert_not_called()


async def test_set_expected_accepts_the_bounds(service, soup, groups):
    await service.set_given_expected(soup.hunt, soup.split_pea, 1, confirmed=True)
    await service.set_given_expected(soup.hunt, soup.split_pea, 200, confirmed=True)
    assert [c.args for c in groups.set_expected_feeding_answers.call_args_list] == [
        (SPLIT_GROUP, 1, True), (SPLIT_GROUP, 200, True)]


async def test_set_expected_refuses_a_mini_whose_parent_has_no_given_answers(service, soup,
                                                                            groups):
    soup.parent.given_answers = []
    with pytest.raises(ValueError, match="no given answers"):
        await service.set_given_expected(soup.hunt, soup.oxtail, 9, confirmed=True)
    groups.create_minimeta_group.assert_not_called()
    groups.set_expected_feeding_answers.assert_not_called()


async def test_set_expected_refuses_a_puzzle_that_is_not_a_mini(service, soup, groups):
    with pytest.raises(ValueError, match="not a mini"):
        await service.set_given_expected(soup.hunt, soup.parent, 9, confirmed=True)
    groups.set_expected_feeding_answers.assert_not_called()


# --- reads ------------------------------------------------------------------

def test_given_counts_is_per_mini_in_number_order(service, soup):
    # Split Pea (#1): expects 2, ARIEL + BAKER placed; Oxtail (#2): no group.
    assert [(m.name, c.assigned, c.expected, c.need)
            for m, c in service.given_counts(soup.hunt, soup.parent)] == [
        ("Split Pea", 2, 2, 0), ("Oxtail", 0, None, None)]


def test_given_counts_follows_mini_order_not_group_order(service, soup, db):
    # Oxtail listed first by get_minis: it comes first, though its group is newer.
    soup.hidden[12] = _group(OXTAIL_GROUP, 12, expected=3)
    soup.baker.placements = [SPLIT_GROUP, OXTAIL_GROUP]
    db.get_minis.side_effect = lambda pid: [soup.oxtail, soup.split_pea]
    assert [(m.name, c.assigned, c.expected, c.need)
            for m, c in service.given_counts(soup.hunt, soup.parent)] == [
        ("Oxtail", 1, 3, 2), ("Split Pea", 2, 2, 0)]


def test_given_placed_on_maps_answers_to_minis(service, soup, db):
    soup.hidden[12] = _group(OXTAIL_GROUP, 12)
    soup.ariel.placements = [SPLIT_GROUP]
    soup.baker.placements = [SPLIT_GROUP, OXTAIL_GROUP]
    assert service.given_placed_on(soup.parent) == {
        soup.ariel.id: [11], soup.baker.id: [11, 12], soup.carol.id: []}
    # Mini-number order, not placement (group id) order.
    db.get_minis.side_effect = lambda pid: [soup.oxtail, soup.split_pea]
    assert service.given_placed_on(soup.parent)[soup.baker.id] == [12, 11]


def test_given_placed_on_ignores_a_placement_on_no_mini_of_this_parent(service, soup):
    soup.ariel.placements = [SPLIT_GROUP, 999]
    assert service.given_placed_on(soup.parent)[soup.ariel.id] == [11]


# --- board push -------------------------------------------------------------

@pytest.mark.parametrize("call", [
    lambda s, p: s.place_given_answer(p.hunt, p.parent, p.oxtail, 5, only=False),
    lambda s, p: s.unplace_given_answer(p.hunt, p.parent, p.split_pea, 5),
    lambda s, p: s.clear_given_placements(p.hunt, p.parent, 6),
    lambda s, p: s.set_given_feeds_nothing(p.hunt, p.parent, 7, True),
    lambda s, p: s.set_given_expected(p.hunt, p.oxtail, 4, confirmed=True),
], ids=["place", "unplace", "clear", "feeds_nothing", "expected"])
async def test_each_seam_pushes_the_board_once(service, soup, notifier, call):
    await call(service, soup)
    notifier.board_changed.assert_awaited_once_with(soup.hunt)


async def test_a_refused_seam_pushes_nothing(service, soup, notifier):
    with pytest.raises(LookupError):
        await service.place_given_answer(soup.hunt, soup.parent, soup.oxtail, 4242, only=False)
    notifier.board_changed.assert_not_awaited()


# --- a stale mini: its row went while the caller held it --------------------

@pytest.mark.parametrize("gone", ["deleted", "no longer a mini of the parent"])
async def test_place_refuses_a_stale_mini_and_makes_no_group(service, soup, db, groups, gone):
    if gone == "deleted":
        db.get_by_attr.side_effect = lambda id: {1: soup.parent}.get(id)
    else:
        soup.oxtail.mini_of = 99
    with pytest.raises(ValueError, match="not a mini"):
        await service.place_given_answer(soup.hunt, soup.parent, MagicMock(id=12, mini_of=1),
                                         soup.ariel.id, only=False)
    groups.create_minimeta_group.assert_not_called()
    db.place_given.assert_not_called()


@pytest.mark.parametrize("gone", ["deleted", "no longer a mini"])
async def test_set_expected_refuses_a_stale_mini_and_makes_no_group(service, soup, db, groups,
                                                                   gone):
    if gone == "deleted":
        db.get_by_attr.side_effect = lambda id: {1: soup.parent}.get(id)
    else:
        soup.oxtail.mini_of = None
    with pytest.raises(ValueError, match="not a mini"):
        await service.set_given_expected(soup.hunt, MagicMock(id=12, mini_of=1), 3,
                                         confirmed=True)
    groups.create_minimeta_group.assert_not_called()
    groups.set_expected_feeding_answers.assert_not_called()
