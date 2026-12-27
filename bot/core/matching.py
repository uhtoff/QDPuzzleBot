"""Pure counting rule for matching feeder answers to metas (multiple answers, stage 4).

How many feeding answers each meta still needs, and what is still unassigned.
No I/O, no store singletons: callers pass in group/puzzle objects and a
`target_of` map (group id -> target_puzzle_id, 0 when none). Mirrored in
TypeScript for the panel's instant counts; both are checked against the same
worked examples (see the stage 4 design, "The counting rule").
"""
import re
from dataclasses import dataclass
from typing import Literal, Mapping, Sequence

from bot.core import placements as pl
from bot.core.sheet_location import Link
from bot.store.answer_data import AnswerData
from bot.store.puzzle_data import PuzzleData
from bot.store.tag_group_data import TagGroupData


@dataclass(frozen=True)
class MetaCount:
    group_id: int
    assigned: int
    pending: int
    expected: int | None
    confirmed: bool
    need: int | None  # None when expected is None; negative = over


MetaKind = Literal["meta", "metameta", "capstone", "runaround"]


def classify_meta(
    group_type: str | None, feeds_are_targets: Sequence[bool], has_informs: bool
) -> MetaKind:
    """THE rule for what kind of meta a group's target is; every Python caller
    (the board payload, the Metas table, `!feeders`, the `!feeds`
    over-fill warning, the Discord channel glyphs) goes
    through it, and frontend/src/lib/matching.ts `metaKind` mirrors it.

    *feeds_are_targets* has one entry per `feeds` member of the group OTHER than
    the group's own target (a self-feeding target is not a member here): whether
    that member is itself some group's target. *has_informs* is whether any such
    member has an `informs` edge. Precedence: Runaround by stored type; every
    `feeds` member a target -> metameta; any `feeds` member -> meta; only
    `informs` members -> capstone; no members -> the stored type (Capstone ->
    capstone, else meta)."""
    if group_type == "Runaround":
        return "runaround"
    if feeds_are_targets and all(feeds_are_targets):
        return "metameta"
    if feeds_are_targets:
        return "meta"
    if has_informs:
        return "capstone"
    return "capstone" if group_type == "Capstone" else "meta"


def group_kind(group: TagGroupData, puzzles: Sequence[PuzzleData]) -> MetaKind:
    """`classify_meta` for *group*, read from *puzzles* (any superset of its
    members), whether or not the group's target is committed yet."""
    members = [p for p in puzzles if p.id != group.target_puzzle_id]
    feeds = [p.is_target for p in members if p.has_edge(group.id, "feeds")]
    informs = any(p.has_edge(group.id, "informs") for p in members)
    return classify_meta(group.type, feeds, informs)


def meta_kind(group: TagGroupData, puzzles: Sequence[PuzzleData]) -> MetaKind | None:
    """What the board calls this group's target (`classify_meta`), or None for
    a group with no target."""
    if (group.target_puzzle_id or 0) <= 0:
        return None
    return group_kind(group, puzzles)


def takes_feeding_answers(kind: "str | None") -> bool:
    """THE rule for which targets take an expected feeding count and get matched
    (the Metas table, `!feeders`, the over-fill warning, the panel's list): any
    group whose target is fed through `feeds` tags, whoever feeds it, so "meta"
    and "metameta" alike (user, 2026-12-11). A capstone's members are tagged
    `informs` and a runaround collects from below, so neither takes a count.
    frontend/src/lib/matching.ts `listedMetas` mirrors it."""
    return kind in ("meta", "metameta")


def listed_metas(
    groups: Sequence[TagGroupData], puzzles: Sequence[PuzzleData]
) -> list[TagGroupData]:
    """The groups that take an expected feeding count and get matched
    (`takes_feeding_answers`)."""
    return [g for g in groups if takes_feeding_answers(meta_kind(g, puzzles))]


def _eligible(puzzle: PuzzleData, target_of: Mapping[int, int]) -> list[int]:
    return pl.eligible_targets(puzzle, lambda g: target_of.get(g, 0))


def _own_count(puzzle: PuzzleData) -> int:
    return puzzle.expected_answers or 1


def mini_total(group: TagGroupData, puzzles: Sequence[PuzzleData]) -> int:
    """The answers the minis tagged into *group* are expected to give: the sum of
    each one's own expected count (a zero count reads as 1)."""
    return sum(_own_count(p) for p in puzzles if p.mini_group_id == group.id)


def effective_expected(
    group: TagGroupData, puzzles: Sequence[PuzzleData]
) -> tuple[int | None, bool]:
    """The group's Expect as (count, confirmed). A hand-set value wins. Unset: a
    group with no minis stays unknown (None, True); with minis it is the minis'
    total plus the expected count of every puzzle tagged `feeds` onto it, a guess
    ("?") when any counted puzzle's own count is."""
    stored = group.expected_feeding_answers
    if stored is not None:
        return stored, group.expected_feeding_answers_confirmed
    minis = [p for p in puzzles if p.mini_group_id == group.id]
    if not minis:
        return None, True
    counted = minis + [
        p for p in puzzles if not p.mini_of and p.has_edge(group.id, "feeds")
    ]
    return (sum(_own_count(p) for p in counted),
            all(p.expected_answers_confirmed for p in counted))


def group_count(
    group: TagGroupData, puzzles: Sequence[PuzzleData], target_of: Mapping[int, int]
) -> MetaCount:
    assigned = 0
    pending = 0
    for p in puzzles:
        # Every puzzle counts, a target puzzle included (an answer is an answer;
        # user, 2026-12-10).
        if p.mini_of:
            # A mini has no placements: every answer it has belongs to its group,
            # and what it still owes is on its way (user, 2026-12-13).
            if p.mini_group_id == group.id:
                have = len(p.answers or [])
                assigned += have
                if not p.solved:
                    pending += max(_own_count(p) - have, 0)
            continue
        eligible = _eligible(p, target_of)
        placed_here = sum(
            1 for a in p.answers or []
            if group.id in pl.effective_placements(a, eligible)
        )
        assigned += placed_here
        if p.has_edge(group.id, "feeds") and not p.solved and placed_here == 0:
            pending += 1
    expected, confirmed = effective_expected(group, puzzles)
    need = None if expected is None else expected - assigned - pending
    return MetaCount(group.id, assigned, pending, expected, confirmed, need)


def given_count(group: TagGroupData | None, given_answers: Sequence[AnswerData]) -> MetaCount:
    """The count for one mini's hidden group: the given answers placed on it.
    No group yet is an empty, unconstrained count."""
    if group is None:
        return MetaCount(0, 0, 0, None, True, None)
    assigned = sum(1 for a in given_answers if group.id in a.placements)
    expected = group.expected_feeding_answers
    need = None if expected is None else expected - assigned
    return MetaCount(group.id, assigned, 0, expected, group.expected_feeding_answers_confirmed, need)


# "Assigned to" for a target puzzle's answer (or unsolved row) that is assigned
# nowhere, so that filtering for "Is empty" leaves ordinary puzzles only.
META_ANSWER = "Meta answer"
META_BOX_LABEL = "Count meta answers:"
META_BOX_CELL = "E3"


@dataclass(frozen=True)
class MatchingLayout:
    """One matching tab's shape: two stacked Tables under two header rows. Rows 1-2
    are written at B1:G2; the formulas are generated from the columns so the hunt
    tab and a puzzle's given-answers tab cannot drift apart. Ranges are open-ended
    from row 3 and every count goes by the hidden key in column A."""
    upper_header: tuple[str, ...]
    lower_header: tuple[str, ...]
    upper_row: int            # 0-based sheet row of the upper header
    lower_row: int
    need_col: str             # column letter of Need in the upper Table
    name_col: str             # column letter of the name cell in the lower Table
    assigned_col: str         # column letter of "Assigned to" in the lower Table
    lower_key_prefixes: tuple[str, ...]  # lower-Table key prefixes, e.g. ("a", "p")
    labels: tuple[str, str]   # ("Answers still needed:", "Unassigned:")
    tip: str
    pin_first: bool           # move the tab to index 0
    # The "Count meta answers" tick box on row 3 (label D3, box E3), and with it
    # the META_ANSWER text in "Assigned to" (user, 2026-12-27). Hunt tab only.
    meta_box: bool = False

    @property
    def lower_key_pattern(self) -> str:
        """Regex for the lower Table's keys, e.g. "^[ap]:"."""
        if len(self.lower_key_prefixes) == 1:
            return f"^{self.lower_key_prefixes[0]}:"
        return f"^[{''.join(self.lower_key_prefixes)}]:"

    def needed_formula(self) -> str:
        c = self.need_col
        return f'=SUMIFS({c}3:{c},A3:A,"m:*",{c}3:{c},">0")'

    def _count(self, text: str) -> str:
        """The lower Table's rows whose "Assigned to" is *text*."""
        c = self.assigned_col
        return "+".join(f'COUNTIFS(A3:A,"{p}:*",{c}3:{c},"{text}")'
                        for p in self.lower_key_prefixes)

    def unassigned_formula(self) -> str:
        if not self.meta_box:
            return "=" + self._count("")
        return f'={self._count("")}+IF({META_BOX_CELL}=TRUE,{self._count(META_ANSWER)},0)'

    def warning_formula(self) -> str:
        """Blank rows a filter hides. With the meta box, E1 can include metas, and
        hiding those is the point of the text, so only blank rows are compared."""
        n, a = self.name_col, self.assigned_col
        total = f'({self._count("")})' if self.meta_box else "E1"
        return (f'=IFERROR(LET(h,{total}-SUM(MAP(A3:A,{n}3:{n},{a}3:{a},LAMBDA(k,p,a,'
                f'IF(REGEXMATCH(k&"","{self.lower_key_pattern}"),SUBTOTAL(103,p)*(a=""),0)))),'
                'IF(h>0,"\u26a0 "&h&" unassigned hidden by a filter - reapply it","")),"")')

    def grey_rule_formula(self, row: int | None = None) -> str:
        """The rule that greys an assigned lower-Table row. *row*: the Table's first
        data row (1-based) when rows added above have moved it."""
        cell = f"${self.assigned_col}{row or self.lower_row + 2}"
        if not self.meta_box:
            return f'={cell}<>""'
        return f'=AND({cell}<>"",OR({cell}<>"{META_ANSWER}",$E$3<>TRUE))'

    def grey_rule_row(self, formula: str) -> int | None:
        """The row a bot-made grey rule reads, whichever version of the bot wrote
        it; None for anyone else's rule."""
        cell = rf'\${self.assigned_col}(\d+)<>""'
        found = re.fullmatch(rf'={cell}|=AND\({cell},OR\(.*\)\)', formula)
        return int(found.group(1) or found.group(2)) if found else None

    def header_rows(self) -> list[list[str]]:
        return [[self.labels[0], self.needed_formula(), self.labels[1],
                 self.unassigned_formula(), "", self.warning_formula()],
                [self.tip, "", "", "", "", ""]]


# Written out here, not read from the cog's MATCHING_* constants, because the cog
# imports this module; tests/test_matching_layout.py compares the two.
_HUNT_TIP = ('To hide assigned rows: filter "Assigned to" by condition '
             '\u2192 Is empty (not by ticking Blanks). Add your own columns '
             'after Notes, never between the bot\'s columns.')

HUNT_LAYOUT = MatchingLayout(
    upper_header=("key", "Meta", "Answer", "Assigned", "Unsolved", "Expected", "Need", "Notes"),
    lower_header=("key", "Puzzle", "Answer", "Length", "Assigned to", "Target of", "Notes"),
    upper_row=3, lower_row=6, need_col="G", name_col="B", assigned_col="E",
    lower_key_prefixes=("a", "p"), labels=("Answers still needed:", "Unassigned:"),
    tip=_HUNT_TIP, pin_first=True, meta_box=True)

GIVEN_LAYOUT = MatchingLayout(
    upper_header=("key", "Mini", "Answer", "Assigned", "Expected", "Need", "Notes"),
    lower_header=("key", "Given answer", "Length", "Assigned to", "Notes"),
    upper_row=3, lower_row=6, need_col="F", name_col="B", assigned_col="D",
    lower_key_prefixes=("a",), labels=("Answers still needed:", "Unplaced:"),
    tip=('To hide placed rows: filter "Assigned to" by condition \u2192 Is empty '
         '(not by ticking Blanks). Add your own columns after Notes, never between '
         'the bot\'s columns.'),
    pin_first=False)


def _mini_answer(mini: PuzzleData) -> str:
    """A mini's own answer cell: its answers once solved, else blank."""
    if not mini.solved:
        return ""
    if mini.answers:
        return ", ".join(a.answer.upper() for a in sorted(mini.answers, key=lambda a: a.position))
    return mini.solution.upper() if mini.solution else ""


def given_minis_rows(minis: Sequence[PuzzleData], groups_by_mini: Mapping[int, TagGroupData],
                     given_answers: Sequence[AnswerData], link_for) -> list[list]:
    """Rows for a puzzle's given-answers tab, upper Table: one per mini, in order."""
    rows = []
    for m in minis:
        c = given_count(groups_by_mini.get(m.id), given_answers)
        rows.append([
            f"m:{m.id}", Link(m.name, link_for(m) if link_for is not None else None),
            _mini_answer(m), c.assigned, format_expected(c.expected, c.confirmed),
            "" if c.need is None else c.need,
        ])
    return rows


def given_answers_rows(given_answers: Sequence[AnswerData], minis: Sequence[PuzzleData],
                       groups_by_mini: Mapping[int, TagGroupData]) -> list[list]:
    """Rows for the lower Table: one per given answer by position; "Assigned to"
    names the minis it is placed on (in mini order), or "Feeds nothing"."""
    rows = []
    for a in sorted(given_answers, key=lambda a: a.position):
        text = a.answer.upper()
        on = [m.name for m in minis
              if (g := groups_by_mini.get(m.id)) is not None and g.id in a.placements]
        rows.append([f"a:{a.id}", text, len(text.replace(" ", "")),
                     ", ".join(on) if on else ("Feeds nothing" if a.feeds_nothing else "")])
    return rows


GIVEN_TAB_REMAKE = ("delete the tab and it will be made again "
                    "(notes typed on it are lost)")


def given_table_problem(name: str) -> str:
    """What a person is told when one of a matching tab's two Tables (*name*,
    "GivenAnswers <page>" or "GivenMinis <page>") is not on the tab: which table
    in their words, and what to do. Shown as it is in Discord and on the
    dashboard, so it is a whole sentence."""
    which = "answers" if name.startswith("GivenAnswers") else "minis"
    return (f"The matching tab's {which} table has been renamed or deleted, so it wasn't "
            f"updated. Rename it back to {name}, or {GIVEN_TAB_REMAKE}.")


GIVEN_TAB_LOST_TABLES = ("The matching tab has lost its tables, so nothing on it was updated. "
                         f"To start it again, {GIVEN_TAB_REMAKE}.")


def given_mini_rows(given_answers: Sequence[AnswerData],
                    group: "TagGroupData | None") -> list[list]:
    """Rows for the Table on a mini's own tab: one [key, ANSWER, length] per given answer
    placed on the mini's hidden group, in the given list's order. [] for a mini
    with no group yet (nothing has been placed on it). The key is the row's on
    the parent's matching tab ("a:<id>"), so an answer keeps its row, and a
    solver's note beside it, for as long as it stays placed here."""
    if group is None:
        return []
    return [[f"a:{a.id}", a.answer.upper(), len(a.answer.replace(" ", ""))]
            for a in sorted(given_answers, key=lambda a: a.position)
            if group.id in a.placements]


def is_overfill(before: MetaCount, after: MetaCount) -> bool:
    """Confirmed count, now over, and worse than before."""
    if not after.confirmed or before.need is None or after.need is None:
        return False
    return after.need < 0 and after.need < before.need


def format_expected(count: int | None, confirmed: bool) -> str:
    if count is None:
        return ""
    return str(count) if confirmed else f"{count}?"


def metas_rows(groups, puzzles, link_for) -> list[list]:
    """Rows for the Meta Matching tab's Metas table, one per listed meta, by group id."""
    target_of = {g.id: g.target_puzzle_id or 0 for g in groups}
    by_id = {p.id: p for p in puzzles}
    rows = []
    for g in sorted(listed_metas(groups, puzzles), key=lambda g: g.id):
        target = by_id.get(g.target_puzzle_id or 0)
        url = link_for(target) if (link_for is not None and target is not None) else None
        answer = target.solution.upper() if target is not None and target.solved and target.solution else ""
        c = group_count(g, puzzles, target_of)
        rows.append([
            f"m:{g.id}", Link(g.name, url), answer, c.assigned, c.pending or "",
            format_expected(c.expected, c.confirmed),
            "" if c.need is None else c.need,
        ])
    return rows


def _plain_groups(puzzle: PuzzleData, target_of: Mapping[int, int]) -> list[int]:
    return pl.plain_group_ids(
        (g, puzzle.edges_for(g), target_of[g]) for g in puzzle.tags if g in target_of)


def assigned_to_text(puzzle, answer, name_of: Mapping[int, str], target_of) -> str:
    """The "Assigned to" cell; blank means unassigned (see the stage 4 design). What
    feeds no meta names the plain groups it is in, else, for a target puzzle, reads
    META_ANSWER (user, 2026-12-27)."""
    text = _fed_text(puzzle, answer, name_of, target_of)
    if text:
        return text
    plain = _plain_groups(puzzle, target_of)
    if plain:
        return ", ".join(name_of.get(g, "") for g in plain)
    return META_ANSWER if puzzle.is_target else ""


def _fed_text(puzzle, answer, name_of: Mapping[int, str], target_of) -> str:
    eligible = _eligible(puzzle, target_of)
    if answer is not None:
        placed = pl.effective_placements(answer, eligible)
        if placed:
            return ", ".join(name_of.get(g, "") for g in placed)
        return "Feeds nothing" if pl.answer_state(answer, eligible) == "excluded" else ""
    if puzzle.expected_answers == 0:
        return "No answer"
    if puzzle.feeds_nothing:
        return "Feeds nothing"
    return ", ".join(name_of.get(g, "") for g in eligible)


# The Feeders table's "Target of" column sits before Notes on a tab made with it
# (user, 2026-12-11). A tab made earlier has no such column and never gains one:
# inserting a sheet column there would cut through the Metas table stacked above.
TARGET_OF_HEADER = "Target of"
NOTES_HEADER = "Notes"
FEEDERS_TARGET_OF_COL = 5


def feeders_has_target_of(header: Sequence) -> bool:
    """Does this Feeders table have the "Target of" column? Read from the table's
    own header row, which every reconcile already fetches, so nothing is stored
    and a set-aside or adopted tab answers for itself."""
    return (len(header) > FEEDERS_TARGET_OF_COL
            and str(header[FEEDERS_TARGET_OF_COL]).strip() == TARGET_OF_HEADER)


def notes_index(header: Sequence, default: int) -> int:
    """The bot's Notes column in a Meta Matching table whose Notes sat at
    *default* before "Target of" existed: there, or one to the right. Found by
    the heading; *default* when the header row gives no answer."""
    for i in (default, default + 1):
        if len(header) > i and str(header[i]).strip() == NOTES_HEADER:
            return i
    return default


def feeders_rows(groups, puzzles, link_for, target_of: bool = False) -> list[list]:
    """Rows for the Feeders table: one per answer, or a placeholder for an answerless
    puzzle. Every puzzle is listed, a target puzzle included (user, 2026-12-11); a
    child puzzle is not, as its answers belong to its parent. With *target_of*, each
    row ends with the name of the group the puzzle is the target of ("" for none),
    for a table that has that column (`feeders_has_target_of`)."""
    rows = _feeders_rows(groups, puzzles, link_for)
    if not target_of:
        return rows
    names: dict[int, list[str]] = {}
    for g in groups:
        if (g.target_puzzle_id or 0) > 0:
            names.setdefault(g.target_puzzle_id, []).append(g.name)
    return [row + [", ".join(names.get(_key_id(row[0], ("a", "p")) or 0, []))] for row in rows]


def _feeders_rows(groups, puzzles, link_for) -> list[list]:
    target_of = {g.id: g.target_puzzle_id or 0 for g in groups}
    name_of = {g.id: g.name for g in groups}
    rows = []
    for p in sorted(puzzles, key=lambda p: p.id):
        if p.mini_of:
            continue
        link = Link(p.name, link_for(p) if link_for is not None else None)
        answers = sorted(p.answers or [], key=lambda a: a.position)
        for a in answers:
            text = a.answer.upper()
            rows.append([
                f"a:{p.id}:{a.id}", link, text, len(text.replace(" ", "")),
                assigned_to_text(p, a, name_of, target_of),
            ])
        if not answers:
            rows.append([
                f"p:{p.id}", link, "✅" if p.expected_answers == 0 else "", "",
                assigned_to_text(p, None, name_of, target_of),
            ])
    return rows


def old_tab_notes(values) -> dict[int, str]:
    """{puzzle_id: note} from the old Unassigned Feeders tab's A:E values.

    Column A is the puzzle id, E the solvers' Notes. The header row (first row),
    non-numeric ids and blank notes are skipped.
    """
    notes: dict[int, str] = {}
    for row in list(values or [])[1:]:
        if len(row) < 5 or not str(row[4]).strip():
            continue
        pid = str(row[0]).strip()
        if pid.isdigit():
            notes[int(pid)] = str(row[4])
    return notes


def _key_id(key, prefixes) -> int | None:
    """The id in a hidden key (`a:<pid>:<aid>`, `p:<pid>`, `m:<group id>`) whose
    prefix is one of `prefixes`, else None (the header, blanks, junk)."""
    parts = str(key).split(":")
    if parts[0] in prefixes and len(parts) > 1 and parts[1].isdigit():
        return int(parts[1])
    return None


def first_row_by_puzzle(keys) -> dict[int, int]:
    """{puzzle_id: index of its first row} from a Feeders key column.

    Keys are `a:<pid>:<answer id>` or `p:<pid>`; anything else (the header,
    blanks) is ignored.
    """
    first: dict[int, int] = {}
    for i, key in enumerate(keys):
        pid = _key_id(key, ("a", "p"))
        if pid is not None:
            first.setdefault(pid, i)
    return first


def first_row_by_meta(keys) -> dict[int, int]:
    """{group_id: index of its row} from a Metas key column (`m:<group id>`)."""
    first: dict[int, int] = {}
    for i, key in enumerate(keys):
        gid = _key_id(key, ("m",))
        if gid is not None:
            first.setdefault(gid, i)
    return first


def matching_tab_notes(values) -> dict[str, dict[int, str]]:
    """The solvers' notes on a Meta Matching tab, from its A:H values.

    {"feeders": {puzzle_id: note}, "metas": {group_id: note}}. Rows are found
    by their hidden key in column A, not by Table, so a tab whose Table was
    deleted or turned back into a plain range still gives up its notes.
    Feeders notes are column F, or G on a tab with the "Target of" column (the
    Feeders header row above them says which, `notes_index`); Metas notes
    column H. A puzzle with several answer rows gets its distinct notes joined,
    one per line, since the new tab takes them on the puzzle's first row.
    """
    feeders: dict[int, list[str]] = {}
    metas: dict[int, str] = {}
    feeders_notes = 5
    for row in values or []:
        if not row:
            continue
        if str(row[0]) == "key" and len(row) > 1 and str(row[1]) == "Puzzle":
            feeders_notes = notes_index(row, 5)
            continue
        pid = _key_id(row[0], ("a", "p"))
        if pid is not None:
            note = str(row[feeders_notes]).strip() if len(row) > feeders_notes else ""
            if note and note not in feeders.setdefault(pid, []):
                feeders[pid].append(note)
            continue
        gid = _key_id(row[0], ("m",))
        if gid is not None and len(row) > 7 and str(row[7]).strip():
            metas.setdefault(gid, str(row[7]).strip())
    return {"feeders": {pid: "\n".join(n) for pid, n in feeders.items() if n},
            "metas": metas}
