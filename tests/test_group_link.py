"""bot/core/group_link.py: what may become a group's own page, and what is refused."""
import copy
from unittest.mock import patch

import pytest

from bot.core import group_link
from bot.store import TagGroupData

PAGE = "https://a.ex/round/plum"
OLD = "https://a.ex/round/old"
PLUM, OLIVE, CHERRY, FIG = 1, 2, 3, 4


class FakeGroups:
    """Plum, Olive and Cherry in hunt 1, Fig in hunt 2. Reads give copies, as the store does."""

    def __init__(self, **urls):
        self.rows = {
            gid: TagGroupData(id=gid, hunt_id=hunt, name=name, url=urls.get(name.lower(), ""))
            for gid, hunt, name in ((1, 1, "Plum"), (2, 1, "Olive"), (3, 1, "Cherry"), (4, 2, "Fig"))}
        self.writes = []
        self.broken = False

    def get_by_attr(self, **kw):
        row = self.rows.get(kw["id"])
        return copy.copy(row) if row else None

    def get_all(self, hunt_id):
        return [copy.copy(g) for g in self.rows.values() if g.hunt_id == hunt_id]

    def set_url(self, gid, url):
        self.writes.append(gid)
        self.rows[gid].url = url

    def move_url(self, gid, url, from_ids):
        """One statement in the store: all of it or none."""
        if self.broken:
            raise RuntimeError("database gone")
        for from_id in from_ids:
            self.set_url(from_id, "")
        self.set_url(gid, url)

    @property
    def urls(self):
        return {g.name: g.url for g in self.rows.values() if g.url}


@pytest.fixture
def groups():
    patches = []

    def build(**urls):
        fake = FakeGroups(**urls)
        p = patch("bot.core.group_link.TagGroupJsonDb", fake)
        p.start()
        patches.append(p)
        return fake

    yield build
    for p in patches:
        p.stop()


def test_sets_a_blank_link(groups):
    g = groups()
    out = group_link.set_link(PLUM, PAGE, expected="")
    assert out.error is None and out.changed
    assert g.urls == {"Plum": PAGE}


def test_refuses_a_link_changed_since(groups):
    g = groups(plum=OLD)
    out = group_link.set_link(PLUM, PAGE, expected="")
    assert (out.error, out.current_url) == ("url_changed", OLD)
    assert g.writes == []


def test_replaces_the_link_it_was_shown(groups):
    g = groups(plum=OLD)
    assert group_link.set_link(PLUM, PAGE, expected=OLD).changed
    assert g.urls == {"Plum": PAGE}


def test_same_link_again_is_ok(groups):
    g = groups(plum=PAGE)
    out = group_link.set_link(PLUM, PAGE, expected="")
    assert out.error is None and not out.changed
    assert g.writes == []


def test_refuses_a_page_another_group_has(groups):
    g = groups(olive=PAGE + "/")
    out = group_link.set_link(PLUM, PAGE)
    assert (out.error, out.group_ids) == ("page_taken", (OLIVE,))
    assert g.writes == []


def test_move_clears_the_others(groups):
    g = groups(olive=PAGE, cherry=PAGE + "/")
    out = group_link.set_link(PLUM, PAGE, clear_ids=[OLIVE, CHERRY])
    assert out.error is None and out.changed and out.group_ids == (OLIVE, CHERRY)
    assert g.urls == {"Plum": PAGE}


def test_a_move_that_fails_takes_the_page_from_nobody(groups):
    """And the same move can then be tried again."""
    g = groups(olive=PAGE, cherry=PAGE)
    g.broken = True
    with pytest.raises(RuntimeError):
        group_link.set_link(PLUM, PAGE, clear_ids=[OLIVE, CHERRY])
    assert g.urls == {"Olive": PAGE, "Cherry": PAGE} and g.writes == []
    g.broken = False
    assert group_link.set_link(PLUM, PAGE, clear_ids=[OLIVE, CHERRY]).error is None
    assert g.urls == {"Plum": PAGE}


def test_move_when_it_already_has_the_page_still_clears_the_other(groups):
    g = groups(plum=PAGE, olive=PAGE)
    out = group_link.set_link(PLUM, PAGE, clear_ids=[OLIVE])
    assert out.error is None and not out.changed and out.group_ids == (OLIVE,)
    assert g.urls == {"Plum": PAGE}


def test_move_naming_only_one_holder_is_refused(groups):
    g = groups(olive=PAGE, cherry=PAGE)
    out = group_link.set_link(PLUM, PAGE, clear_ids=[OLIVE])
    assert (out.error, out.group_ids) == ("page_taken", (CHERRY,))
    assert g.writes == []


@pytest.mark.parametrize("urls, clear", [
    ({}, OLIVE),                 # its link has changed since
    ({"fig": PAGE}, FIG),        # another hunt's group
    ({"plum": PAGE}, PLUM),      # itself
    ({}, 99),                    # gone
])
def test_move_off_a_group_that_does_not_hold_the_page(groups, urls, clear):
    g = groups(**urls)
    out = group_link.set_link(PLUM, PAGE, clear_ids=[clear])
    assert (out.error, out.group_ids) == ("move_changed", (clear,))
    assert g.writes == []


def test_another_hunt_may_hold_the_page(groups):
    g = groups(fig=PAGE)
    assert group_link.set_link(PLUM, PAGE).changed
    assert g.urls == {"Plum": PAGE, "Fig": PAGE}


@pytest.mark.parametrize("url", ["", "javascript:x", "a.ex/plum", "https://a.ex/" + "x" * 512])
def test_bad_address(groups, url):
    g = groups()
    assert group_link.set_link(PLUM, url).error == "bad_url"
    assert g.writes == []


def test_unlink_clears_it(groups):
    g = groups(plum=PAGE)
    out = group_link.unlink(PLUM, PAGE + "/")
    assert out.error is None and out.changed
    assert g.urls == {}


def test_unlink_of_a_changed_link(groups):
    g = groups(plum=OLD)
    out = group_link.unlink(PLUM, PAGE)
    assert (out.error, out.current_url) == ("url_changed", OLD)
    assert g.urls == {"Plum": OLD}


def test_unlink_when_there_is_none_is_ok(groups):
    g = groups()
    out = group_link.unlink(PLUM, PAGE)
    assert out.error is None and not out.changed
    assert g.writes == []


def test_missing_group(groups):
    groups()
    assert group_link.set_link(99, PAGE).error == "round_not_found"
    assert group_link.unlink(99, PAGE).error == "round_not_found"
