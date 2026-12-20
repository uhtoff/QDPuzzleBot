"""Pure helpers for the unified contribution table (Milestone D).

One table per target group. Each row is [key, source_name, type, content, image]
(4 cells, no image, for a Table made before the Image column; see image_column).
The `content` shown below is the note for an evidence row; its image link is the 5th cell:
  feeds:<pid>            member name   Feeder       placeholder: blank if unsolved, the
                                                    completion mark for a complete no-answer
                                                    puzzle; blank for an unsolved puzzle with
                                                    no answer placed here, named "(? of n)" if
                                                    multi-answer; no row for a solved one
  feeds:<pid>:a<aid>     member name   Feeder       that answer's text ("name (k of n)"; one row per answer
                                                    placed on this table; subtree members
                                                    get one per answer, placement-agnostic)
  subpuzzle:<pid>        mini name     Subpuzzle    as feeds:<pid>, for a mini of this group's
                                                    target (subpuzzle tag into this group)
  subpuzzle:<pid>:a<aid> mini name     Subpuzzle    every answer of the mini, placement-agnostic
  none:<pid>             member name   Group        ""
  informs:<pid>          member name   Information  ""   (bare edge, nothing logged)
  informs:<pid>:<eid>    member name   Information  datum content (one per evidence row)
  informs:free:<eid>     label or —    Information  datum with no source puzzle

Keys are edge-anchored and stable, so the column-A diff survives re-tagging.
"""
from bot.core.sheet_location import Link


def _feeder_answer(puzzle):
    return puzzle.solution.upper() if (puzzle.solution) else ""


def _answers_in_order(puzzle):
    return sorted(puzzle.answers or [], key=lambda a: (a.position, a.id))


def _with_suffix(name, suffix):
    return Link(name.text + suffix, name.uri) if isinstance(name, Link) else name + suffix


def _answer_total(puzzle):
    """(n, unsure) for a puzzle's "k of n" names. Confirmed: the count. Unconfirmed and
    unsolved with answers: one more than its answers so far, or the guess if higher, marked
    "?" -- so its answer rows and its pending row on another meta agree (user, 2026-12-09).
    Unconfirmed and solved: the answers it has, "?" only while the guess is higher."""
    found = len(puzzle.answers or [])
    if puzzle.expected_answers_confirmed:
        return max(puzzle.expected_answers, found), False
    if not puzzle.solved:
        return max(puzzle.expected_answers, found + 1 if found else 0), True
    return max(puzzle.expected_answers, found), puzzle.expected_answers > found


def _pending_row(puzzle, name, prefix="feeds", label="Feeder"):
    """The blank row of an unsolved puzzle with no answer here. A multi-answer one is
    named "? of n" (user, 2026-12-09)."""
    total, unsure = _answer_total(puzzle)
    if total >= 2:
        name = _with_suffix(name, f" (? of {total}{'?' if unsure else ''})")
    return [f"{prefix}:{puzzle.id}", name, label, ""]


def _feeder_rows(puzzle, name, tag_group_id, subtree, prefix="feeds", label="Feeder"):
    """Feeder rows for one member: one per answer placed on this table (every answer
    for a subtree member, which has no edge to this group), else one placeholder.
    A mini's rows are built the same way, every answer shown, under its own key
    prefix and Type label."""
    answers = _answers_in_order(puzzle)
    if not answers:
        # No answers at all: the legacy placeholder (solution text or completion mark).
        if not puzzle.solved and not puzzle.solution:   # blank: still to come
            return [_pending_row(puzzle, name, prefix, label)]
        return [[f"{prefix}:{puzzle.id}", name, label, _feeder_answer(puzzle)]]
    if subtree:
        shown = answers
    else:
        shown = [a for a in answers if tag_group_id in a.placements]
        if not shown:
            # Tagged here with none of its answers placed: an unsolved puzzle has
            # answers still to come, so it shows a pending (blank) row, as an
            # unsolved feeder does; a solved one has nothing to show (user,
            # 2026-12-06, superseding 2026-11-29's "never a row").
            return [] if puzzle.solved else [_pending_row(puzzle, name, prefix, label)]
    total, unsure = _answer_total(puzzle)
    rows = []
    for a in shown:
        row_name = name
        if total >= 2:
            row_name = _with_suffix(name, f" ({answers.index(a) + 1} of {total}{'?' if unsure else ''})")
        rows.append([f"{prefix}:{puzzle.id}:a{a.id}", row_name, label, a.answer])
    return rows


def contribution_has_image(header):
    """True when a Table header has the "Image" column right after "Content"
    (the 5-column layout); older Tables stop at "Content"."""
    try:
        i = header.index("Content")
    except ValueError:
        return False
    return len(header) > i + 1 and header[i + 1] == "Image"


def contribution_rows(tag_group_id, members, evidence, link_for=None,
                      image_column=True):
    """Build the desired contribution rows for one target group.

    members  : PuzzleData list (everything tagged into tag_group_id), each with
               .tag_edges[tag_group_id] in {"feeds","informs","none"}, or a mini
               whose mini_group_id is tag_group_id (Subpuzzle rows; a mini of
               any other group yields no row). The target's
               own 'target' self-edge matches no branch below and yields no row (the
               target heads the table, it is not a contribution of itself).
    evidence : list of dicts {"id","source_puzzle_id","note","image_url","content"}
               ("content" is note + URL in one string, for the 4-cell layout) routed to this
               target (may be empty). Used only for informs members. An item
               with source_puzzle_id None belongs to the hunt rather than to
               any one puzzle (optionally carrying a "source_label") and is
               rendered after the member rows instead of being grouped under
               a member.
    link_for : optional callable PuzzleData -> url | None. When given, each member
               name cell becomes a Link(name, url); sourceless evidence labels stay
               plain. When None, name cells are plain strings.
    image_column : True (new Tables) gives every row 5 cells: evidence rows carry
               e["note"] in Content and Link("image", e["image_url"]) (or "") in
               Image; all other rows "" in Image. False is the older 4-cell layout,
               with e["content"] (note and image URL in one cell).
    Order: members in the given order; informs evidence in the given order;
           sourceless evidence last, in the given order.
    """
    ev_by_source = {}
    sourceless = []
    for e in evidence:
        if e.get("source_puzzle_id") is None:
            sourceless.append(e)
        else:
            ev_by_source.setdefault(e["source_puzzle_id"], []).append(e)

    def evidence_cells(e):
        if not image_column:
            return [e["content"]]
        return [e["note"], Link("image", e["image_url"]) if e["image_url"] else ""]

    # Column order: key (hidden), Source (member name), Type, Content[, Image].
    rows = []
    for p in members:
        name = Link(p.name, link_for(p)) if link_for is not None else p.name
        if p.mini_group_id is not None and p.mini_group_id == tag_group_id:
            # A mini of this group's target (its subpuzzle tag points here): every
            # answer, no placement test, and nothing from the edge branches below.
            rows.extend(_feeder_rows(p, name, tag_group_id, subtree=True,
                                     prefix="subpuzzle", label="Subpuzzle"))
            continue
        if p.mini_group_id is not None:
            # A mini of another group's target: its answers go only in its own
            # target's roll-up (user, 2026-12-12), so no row here at all.
            continue
        edges = p.edges_for(tag_group_id)
        if not edges:
            # Transitive subtree member (runaround 'subtree' mode): reached via a
            # 'feeds' chain through sub-metas, so it carries no edge to THIS group.
            # The walk only follows 'feeds', so every such member is a feeder answer
            # — render it as one (blank until it solves).
            rows.extend(_feeder_rows(p, name, tag_group_id, subtree=True))
            continue
        if "feeds" in edges:
            rows.extend(_feeder_rows(p, name, tag_group_id, subtree=False))
        if "none" in edges:
            rows.append([f"none:{p.id}", name, "Group", ""])
        if "informs" in edges:
            data = ev_by_source.get(p.id, [])
            if not data:
                rows.append([f"informs:{p.id}", name, "Information", ""])
            else:
                for e in data:
                    rows.append([f"informs:{p.id}:{e['id']}", name,
                                 "Information", *evidence_cells(e)])

    # Evidence with no source puzzle has no member row to hang from — a fact
    # that belongs to the hunt, or (Plan B) one carved out of a canvas image.
    # Its own key namespace keeps it clear of `informs:<pid>`, and the reconciler
    # diffs purely on column A, so these rows survive re-tagging like any other.
    # No `informs` edge exists for them: an edge joins two puzzles, and a picture
    # or a bare observation is not one.
    for e in sourceless:
        rows.append([f"informs:free:{e['id']}", e.get("source_label") or "—",
                     "Information", *evidence_cells(e)])
    if image_column:
        # Every other row gets the blank Image cell (evidence rows already have it).
        rows = [r if len(r) == 5 else r + [""] for r in rows]
    return rows
