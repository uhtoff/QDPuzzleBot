from dataclasses import dataclass, fields
from dataclasses_json import dataclass_json
import datetime
import logging
from typing import List, Optional, TypeVar, Type

logger = logging.getLogger(__name__)

# Edge-type vocabulary constants — the allowed values.
EDGE_FEEDS = "feeds"
EDGE_INFORMS = "informs"
EDGE_NONE = "none"
# A target's self-edge: it is a member of its own group but neither feeds nor
# informs it. Distinct from 'none' (a grab-bag member) so the target is
# distinguishable from genuine 'none'-edge members without an id comparison.
EDGE_TARGET = "target"

@dataclass_json
@dataclass
class TagGroupData:
    name: str = ""
    id: int = 0
    hunt_id: int = 0
    # The group's "home container" id in Discord — but WHICH kind of object it
    # points at depends on how the group was created:
    #   * normal round / meta                  -> a Discord CATEGORY id
    #   * metaless Group                       -> its cloned Discord CATEGORY id
    #   * in-place-converted puzzle            -> the puzzle's own TEXT CHANNEL id
    # So this is a "group home", not always a category. To resolve it as a Discord
    # category (for channel placement/moves), use
    # category_layout.primary_category(guild, tag_group) — it returns None for the
    # non-category kinds. (Nullable in DB for channel-less groups; M7.)
    category_id: int = 0
    target_puzzle_id: int = 0
    # 6-char handle people type to address the group (DB column is CHAR(6),
    # UNIQUE since migration 042). None means "not minted yet": the creation
    # paths set it before the row's first commit, so a None reaching the DB is a
    # path that forgot. NULL is deliberately the column default rather than the
    # old '0' sentinel — many rows may be NULL under a UNIQUE index, where many
    # rows sharing '0' could not.
    group_code: Optional[str] = None
    type: str = ""
    status: str = "active"       # active / solved / archived (a tag_group is solved when its target is)
    start_time: Optional[datetime.datetime] = None
    solve_time: Optional[datetime.datetime] = None
    # How many feeding answers this meta expects (migration 071); None = unknown.
    # Written only by TagGroupJsonDb.set_expected_feeding_answers, never by the
    # generic commit (like hunts' canvas_enabled), so a stale group can't revert it.
    expected_feeding_answers: Optional[int] = None
    expected_feeding_answers_confirmed: bool = True

    @property
    def has_target(self) -> bool:
        """True if this group has a target puzzle (not a metaless/Group type)."""
        return bool(self.target_puzzle_id)

    T = TypeVar("T", bound="TagGroupData")

    @classmethod
    def import_dict(cls: Type[T], tag_group_data: dict):
        values = {}
        for field in fields(cls):
            attr = field.name
            if attr.endswith("_time"):
                db_date = tag_group_data.get(attr,None)
                if db_date is not None:
                    values[attr] = db_date.replace(tzinfo=datetime.timezone.utc)
                else:
                    values[attr] = None
            elif attr == "expected_feeding_answers_confirmed":
                values[attr] = bool(tag_group_data.get(attr, True))
            else:
                values[attr] = tag_group_data.get(attr, None)
        # The double asterisk passes the dict as a series of keyword arguments
        return cls(**values)


@dataclass
class GroupMatch:
    """Outcome of resolving a user-supplied group reference.

    status:
      "exact"     — matched a group_code; ``group`` is set.
      "name"      — matched a group name (exact or unique substring); ``group`` is set.
      "ambiguous" — several groups matched; ``candidates`` lists them, ``group`` is None.
      "none"      — nothing matched; ``group`` is None, ``candidates`` empty.
      "empty"     — no input given; ``candidates`` holds the available metas as suggestions.
    """
    group: Optional["TagGroupData"]
    candidates: List["TagGroupData"]
    status: str


def resolve_group(raw, groups) -> GroupMatch:
    """Resolve a user-supplied group reference to a single TagGroupData.

    ``groups`` is the candidate pool (caller scopes it, e.g. to one hunt). Only metas
    (a 6-char string ``group_code``) are eligible. Resolution order, all case-insensitive
    and whitespace-trimmed:

      1. exact ``group_code``
      2. exact ``name``
      3. unique substring over ``name``/``group_code``/``id``

    Multiple matches at any step short-circuit to an ``ambiguous`` result so the caller can
    ask the user to disambiguate rather than silently picking one.
    """
    metas = [g for g in groups if isinstance(g.group_code, str) and len(g.group_code) == 6]
    norm = (raw or "").strip()
    if not norm:
        return GroupMatch(None, metas, "empty")

    code = norm.upper()
    by_code = [g for g in metas if g.group_code.upper() == code]
    if len(by_code) == 1:
        return GroupMatch(by_code[0], [], "exact")
    if len(by_code) > 1:
        return GroupMatch(None, by_code, "ambiguous")

    low = norm.lower()
    by_name = [g for g in metas if g.name.lower() == low]
    if len(by_name) == 1:
        return GroupMatch(by_name[0], [], "name")
    if len(by_name) > 1:
        return GroupMatch(None, by_name, "ambiguous")

    by_sub = [g for g in metas if low in f"{g.name} {g.group_code} {g.id}".lower()]
    if len(by_sub) == 1:
        return GroupMatch(by_sub[0], [], "name")
    if len(by_sub) > 1:
        return GroupMatch(None, by_sub, "ambiguous")

    return GroupMatch(None, [], "none")

