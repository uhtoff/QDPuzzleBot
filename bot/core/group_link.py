"""A group's own page on the hunt site (``tag_group.url``): every rule about it.

A page that is exactly a group's link shows that group's general chat in the
Puzzle Chat extension, even when it is also a puzzle's link, so nothing here
looks at puzzles. Two groups of one hunt never share a page: that is a move, and
the caller names the groups it takes the page from.

"Exactly" is ``page_url_key``, the extension's own comparison.

Nothing here is ``async``. The writers read, check and write with no await in
between, so no other request can run part-way through and no lock is taken. Keep
it that way: an await between the check and the write would let two people give
one page to two groups.
"""
from collections.abc import Sequence
from dataclasses import dataclass

from bot.store import TagGroupJsonDb
from bot.store.tag_group_data import TagGroupData
from bot.utils.urls import page_url_key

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
    for clear_id in clear_ids:
        TagGroupJsonDb.set_url(clear_id, "")
    if not same:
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
