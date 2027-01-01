from dataclasses import dataclass, field as dc_field, fields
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
# A child's membership of its parent's group. It is the only record of a mini's
# parent (`PuzzleData.mini_of`). Hidden from puzzle.tags and tag_edges.
SUBPUZZLE_EDGE = "subpuzzle"
# The tag_group.type of the hidden group a parent puzzle owns for its subpuzzles.
MINIMETA_GROUP_TYPE = "Minimeta"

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
    # The spreadsheet that is this group's file (migration 090); "" for none.
    # Several groups may name the same one. Written only by
    # TagGroupJsonDb.set_file, never by the generic commit, so a stale group
    # saved whole can't clear it.
    google_sheet_id: str = ""
    # The Discord text channel that is this group's general chat (migration
    # 095); 0 for none. Written only by TagGroupJsonDb.set_chat_channel, never
    # by the generic commit, so a stale group saved whole can't clear it.
    chat_channel_id: int = 0
    # The group's own page on the hunt site (migration 096), apart from its
    # target's link; "" for none. Written only by TagGroupJsonDb.set_url, never
    # by the generic commit. The rules are in bot/core/group_link.py.
    url: str = ""
    # A plain group's own priority (migration 098); None when nobody has set it. A
    # group with a target shows its target's (bot/core/priority.py). Written only
    # by TagGroupJsonDb.set_priority, never by the generic commit.
    priority: Optional[str] = None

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
            elif attr in ("google_sheet_id", "url"):
                values[attr] = tag_group_data.get(attr) or ""
            elif attr == "chat_channel_id":
                values[attr] = tag_group_data.get(attr) or 0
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



@dataclass
class GroupSplit:
    """Outcome of splitting `meta_code [answer]` words into a group and an answer.

    status:
      "match"     — one group; ``group`` and ``answer`` (possibly "") are set.
      "ambiguous" — split at different points, the words name several groups;
                    ``candidates`` lists them.
      "ambiguous_whole" — only the whole text matches, and it matches several
                    groups (``candidates``): a plain ambiguous reference.
      "quoted"    — the first word holds whitespace, so it was quoted: the caller
                    resolves it whole and keeps the answer as given.
      "none"      — no prefix of the words names a group; the caller falls back
                    to the first word as the group.
    """
    status: str
    group: Optional["TagGroupData"] = None
    answer: str = ""
    candidates: List["TagGroupData"] = dc_field(default_factory=list)


def split_group_and_answer(text_words, groups) -> GroupSplit:
    """Where the group reference ends and the answer begins in ``text_words``
    (``[meta_code, *answer words]``, as the command parsed them).

    Every prefix of the words is a candidate group text, the remaining words
    its answer. Exact tier first: a prefix equal to a group's code or name.
    Only if none hits, the substring tier: a prefix inside a group's NAME (a
    prefix inside several names offers each of them). Not resolve_group's
    loose "name code id" haystack, where "AB12CD 2" would find a group with id
    2x and swallow answer 2. A group hit by several prefixes keeps the longest,
    so `Ocarina Temp GREY` leaves the answer GREY. One group matches; more is
    ambiguous (``ambiguous_whole`` when every group matched only the whole text). Only metas (a 6-char ``group_code``) are eligible.
    """
    words = list(text_words)
    if not words:
        return GroupSplit("none")
    if any(c.isspace() for c in words[0]):
        return GroupSplit("quoted")
    words = " ".join(words).split()
    metas = [g for g in groups if isinstance(g.group_code, str) and len(g.group_code) == 6]

    def exact(text):
        return [g for g in metas
                if g.group_code.upper() == text.upper() or g.name.lower() == text.lower()]

    def within(text):
        return [g for g in metas if text.lower() in g.name.lower()]

    for hits_for in (exact, within):
        best = {}                                  # id(group) -> (group, longest k)
        for k in range(1, len(words) + 1):
            for g in hits_for(" ".join(words[:k])):
                best[id(g)] = (g, k)
        if len(best) == 1:
            group, k = next(iter(best.values()))
            return GroupSplit("match", group, " ".join(words[k:]))
        if best:
            hit = {id(g) for g, _k in best.values()}
            # Every candidate is the whole text: no split point is in doubt,
            # so quoting would not help.
            whole = all(k == len(words) for _g, k in best.values())
            return GroupSplit("ambiguous_whole" if whole else "ambiguous",
                              candidates=[g for g in metas if id(g) in hit])
    return GroupSplit("none")
