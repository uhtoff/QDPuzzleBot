"""A group's own page on the hunt site (``tag_group.url``): every rule about it.

A page that is exactly a group's link shows that group's general chat in the
Puzzle Chat extension, even when it is also a puzzle's link, so nothing here
looks at puzzles. Two groups of one hunt never share a page: that is a move, and
the caller names the groups it takes the page from.

Between the teams of a shared hunt a link is copied to the group of the same
name that has none, when it is set and when a group is made. It never replaces
one, and removing a link is not shared.

"Exactly" is ``page_url_key``, the extension's own comparison.

Nothing here is ``async``. The writers read, check and write with no await in
between, so no other request can run part-way through and no lock is taken. Keep
it that way: an await between the check and the write would let two people give
one page to two groups.
"""
import logging
from collections.abc import Sequence
from dataclasses import dataclass

from bot.store import HuntJsonDb, MultiTeamDb, TagGroupJsonDb
from bot.store.hunt_data import HuntData
from bot.store.tag_group_data import TagGroupData
from bot.utils.urls import page_url_key

logger = logging.getLogger(__name__)

MAX_URL = 512   # the column's size (migration 096), the same as puzzles.url


@dataclass(frozen=True)
class Outcome:
    """What a write did, or why it was refused (``error``; then nothing was written).

    ``group_ids``: the groups the page was taken from; on ``move_changed`` or
    ``page_taken``, the ones it was refused over. ``current_url``: the link
    stored now, on ``url_changed``. ``changed``: this group's own link is not
    what it was."""
    error: str | None = None
    current_url: str = ""
    group_ids: tuple[int, ...] = ()
    changed: bool = False


def holders(hunt_id: int, url: str, *, but: int) -> list[TagGroupData]:
    """The hunt's groups, other than *but*, whose link is the page *url*."""
    key = page_url_key(url)
    if not key:
        return []
    return [g for g in TagGroupJsonDb.get_all(hunt_id)
            if g.id != but and page_url_key(g.url) == key]


def set_link(group_id: int, url: str, *, expected: str | None = None,
             clear_ids: Sequence[int] = ()) -> Outcome:
    """Make *url* the group's page. *expected*: the link the caller was showing,
    refused if it has changed since. *clear_ids*: the groups the page is being
    moved from; each must still have it, and no other group may."""
    group = TagGroupJsonDb.get_by_attr(id=group_id)
    if group is None:
        return Outcome("round_not_found")
    key = page_url_key(url)
    if not key or len(url) > MAX_URL:
        return Outcome("bad_url")
    same = group.url == url
    if expected is not None and not same and group.url != expected:
        return Outcome("url_changed", current_url=group.url)
    holding = {g.id for g in holders(group.hunt_id, url, but=group_id)}
    for clear_id in clear_ids:
        if clear_id not in holding:
            return Outcome("move_changed", group_ids=(clear_id,))
    left = holding.difference(clear_ids)
    if left:
        return Outcome("page_taken", group_ids=tuple(sorted(left)))
    if clear_ids:
        TagGroupJsonDb.move_url(group_id, url, clear_ids)
    elif not same:
        TagGroupJsonDb.set_url(group_id, url)
    return Outcome(group_ids=tuple(clear_ids), changed=not same)


def unlink(group_id: int, expected: str) -> Outcome:
    """Remove the group's link, if it is still the page *expected*."""
    group = TagGroupJsonDb.get_by_attr(id=group_id)
    if group is None:
        return Outcome("round_not_found")
    if not group.url:
        return Outcome()
    if page_url_key(group.url) != page_url_key(expected):
        return Outcome("url_changed", current_url=group.url)
    TagGroupJsonDb.set_url(group_id, "")
    return Outcome(changed=True)


def _other_team_hunts(hunt_id: int) -> list[int]:
    """The other unarchived hunts of *hunt_id*'s multi-team row, lowest id first."""
    row = MultiTeamDb.for_hunt(hunt_id)
    if not row:
        return []
    return sorted(m["hunt_id"] for m in MultiTeamDb.members(row["multi_team_id"])
                  if m["hunt_id"] != hunt_id and not m.get("archived"))


def share(group_id: int) -> list[tuple[HuntData, TagGroupData]]:
    """Copy the group's link to the other teams' group of the same name where
    theirs has none and no other group of theirs has the page. Returns the
    copies made. Never raises."""
    shared: list[tuple[HuntData, TagGroupData]] = []
    try:
        group = TagGroupJsonDb.get_by_attr(id=group_id)
        if group is None or not group.url:
            return shared
        for hunt_id in _other_team_hunts(group.hunt_id):
            try:
                hunt = HuntJsonDb.get_by_attr(id=hunt_id)
                theirs = TagGroupJsonDb.find_by_name(hunt_id, group.name)
                if (hunt is None or theirs is None or theirs.url
                        or holders(hunt_id, group.url, but=theirs.id)):
                    continue
                TagGroupJsonDb.set_url(theirs.id, group.url)
                theirs.url = group.url
                shared.append((hunt, theirs))
            except Exception:
                logger.exception("could not share group %s's link with hunt %s", group_id, hunt_id)
    except Exception:
        logger.exception("could not share group %s's link", group_id)
    return shared


def fill_from_teams(hunt: HuntData, group: TagGroupData) -> bool:
    """Give a group just made the link another team already has for its name, as
    a new puzzle takes one. True when it took one. Never raises."""
    try:
        if group.url:
            return False
        for hunt_id in _other_team_hunts(hunt.id):
            theirs = TagGroupJsonDb.find_by_name(hunt_id, group.name)
            if theirs is None or not theirs.url:
                continue
            if holders(hunt.id, theirs.url, but=group.id):
                continue
            TagGroupJsonDb.set_url(group.id, theirs.url)
            group.url = theirs.url
            return True
    except Exception:
        logger.exception("could not look for another team's link for group %s", group.id)
    return False
