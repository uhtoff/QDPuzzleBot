from dataclasses import dataclass, field
from dataclasses_json import dataclass_json
import datetime
import logging
import json
from typing import Dict, List, Optional

from .answer_data import AnswerData

logger = logging.getLogger(__name__)


class MissingPuzzleError(RuntimeError):
    pass

@dataclass
class AdditionalSheetData:
    id: int = 0
    google_page_id: str = ""
    # None when the sheet belongs to the hunt rather than to a puzzle. NOT 0:
    # the AdditionalSheetPuzzleID FK (migration 022) would reject that.
    puzzle_id: Optional[int] = None
    # Set only for hunt-level sheets; a puzzle's own sheets reach their hunt
    # through the puzzle.
    hunt_id: Optional[int] = None
    puzzle: bool = False
    puzzle_name: str = ""
    solution: str = ""
    solved: bool = False
    # Where this sheet's tab actually lives (migration 045). Mirrors
    # puzzles.on_solved_sheet. Each tab moves by its own call, so the puzzle's
    # flag cannot answer this question for its extras (H3).
    on_solved_sheet: bool = False
    # Own spreadsheet (files mode, migration 051); "" = a tab on the hunt's.
    google_sheet_id: str = ""
    # The tab's title as last seen by the files-mode tab poller (migration 073);
    # None until first seen. A different title on the next look is a rename.
    tab_title: Optional[str] = None
    # A tab a solver made in the puzzle's own file, registered by the tab poller
    # (migration 074): the bot never writes its cells, only its colour and place.
    solver_tab: bool = False
    # The bot's matching tab for the puzzle's given answers (migration 082); a
    # hunt-level sheet never has it.
    given_matching: bool = False
    # A hunt-level sheet's discussion thread off the hunt's general channel
    # (migration 076); None for puzzle extras and hunt sheets made before it.
    thread_id: Optional[int] = None

@dataclass_json
@dataclass
class PuzzleData:
    name: str = ""
    id: int = 0
    hunt_id: int = 0
    channel_id: int = 0
    channel_mention: str = ""
    channel_name: str = ""
    voice_channel_id: int = 0
    url: str = ""
    google_page_id: str = ""
    # Own spreadsheet (files mode, migration 051); "" = a tab on the hunt's.
    google_sheet_id: str = ""
    # Header layout this puzzle's sheet was created with (migration 060).
    header_layout: str = "full"
    # A mini whose own tab has been made ready for its parent's given answers
    # (migration 083): the tab is in the target layout and holds the table of the
    # given answers placed on it. Read by the sheet code's header shift; set only
    # once the tab has been laid out, never cleared. Not written by commit():
    # only PuzzleJsonDb.mark_given_ready sets it, so a stale copy saved whole
    # cannot clear it.
    given_ready: bool = False
    additional_sheets: List[AdditionalSheetData] = field(default_factory=list)
    status: str = ""
    solved: bool = False
    on_solved_sheet: bool = False
    solution: Optional[str] = None
    # What a person set (bot/core/priority.py works out what is shown); None when
    # nobody has. Written only by PuzzleJsonDb.set_priority, never by commit().
    priority: Optional[str] = None
    # It was set while all the puzzle feeds was solved (migration 098). Written
    # only by PuzzleJsonDb.set_priority / clear_priority_kept.
    priority_kept: bool = False
    puzzle_type: str = ""
    notes: List[str] = field(default_factory=list)
    start_time: Optional[datetime.datetime] = None
    solve_time: Optional[datetime.datetime] = None
    # Solver's display name at the solve (migration 063); None when unsolved/unknown.
    solved_by: Optional[str] = None
    tags: List[int] = field(default_factory=list)
    tag_edges: Dict[int, set] = field(default_factory=dict)  # tag_group_id -> set of edge_type
    is_target: bool = False  # transient: derived at load from tag_group.target_puzzle_id (not a column)
    is_minimeta: bool = False  # transient: derived at load — True iff this puzzle has mini-children (not a column)
    # Transient: derived at load from the hidden `subpuzzle` tag (not columns).
    mini_of: Optional[int] = None  # the parent puzzle's id, None unless this is a mini
    mini_group_id: Optional[int] = None  # the group the subpuzzle tag points at
    # puzzle_answers rows (migration 064). None means "not loaded" -- commit never
    # touches the rows then. Hydrated by the store; not a puzzles column.
    answers: Optional[List[AnswerData]] = None
    # Transient: set only by the answer seam. commit() reconciles `answers` only
    # when True, so an ordinary commit costs no extra queries and a stale object
    # cannot delete answers.
    answers_dirty: bool = False
    # puzzle_answers rows with `given` = 1 (migration 081): answers the puzzle HANDS
    # OUT, never its own. They are not in `answers`, so nothing that counts, announces
    # or solves from `answers` can see them. None means "not loaded"; [] after a load
    # with none. Written only by the add/update/delete_given_answer store methods --
    # commit() never touches them.
    given_answers: Optional[List[AnswerData]] = None
    expected_answers: int = 1
    expected_answers_confirmed: bool = True
    # Puzzle-level "belongs to no meta" flag (migration 070).
    feeds_nothing: bool = False
    # Transient: derived at load (not a column). The spreadsheet this puzzle
    # names (google_sheet_id) is a GROUP's file (sheet_files kind 'group'), so
    # it holds other puzzles' tabs: the file is not this puzzle's to delete,
    # rename or move. Ask sheet_location.has_own_file, do not test the id.
    shared_file: bool = False
    # Its sheet has been moved on purpose, or by its first move-tag (migration
    # 090), so a later move-tag leaves it where it is. Written only by
    # PuzzleJsonDb.mark_sheet_moved_once, never by commit().
    sheet_moved_once: bool = False
    # Transient: the line this solve is announced with (bot/core/notifier.py
    # choose_solve_line), kept so the channel's embed and the dashboard's toast
    # show the same one. Not a column; never written.
    solve_line: Optional[str] = None

    @classmethod
    def import_dict(cls, puzzle_data: dict):
        puz = PuzzleData()
        for attr, value in puz.__dict__.items():
            if attr == "notes":
                # A NULL/empty notes column would make json.loads crash the whole
                # store read; fall back to the dataclass default ([]) instead.
                raw_notes = puzzle_data.get(attr)
                if raw_notes:
                    try:
                        setattr(puz, attr, json.loads(raw_notes))
                    except (TypeError, ValueError):
                        logger.warning(
                            "Could not parse notes for puzzle %s: %r",
                            puzzle_data.get("id"), raw_notes,
                        )
            elif attr.endswith("_time"):
                db_date = puzzle_data.get(attr,None)
                if db_date is not None:
                    utc_date = db_date.replace(tzinfo=datetime.timezone.utc)
                    setattr(puz,attr,utc_date)
            elif attr == "feeds_nothing":
                setattr(puz, attr, bool(puzzle_data.get(attr)))
            elif attr in ("sheet_moved_once", "priority_kept"):
                setattr(puz, attr, bool(puzzle_data.get(attr)))
            elif attr == "given_ready":
                # A TINYINT comes back as an int; the sheet code tests `is True`.
                setattr(puz, attr, bool(puzzle_data.get(attr)))
            elif attr in puzzle_data:
                setattr(puz, attr, puzzle_data.get(attr))

        return puz

    @classmethod
    def sort_by_puzzle_start(cls, puzzles: list) -> list:
        """Return list of PuzzleData objects sorted by puzzle start time

        Sorts puzzles by start_time. A NULL start_time (legacy/manual data)
        sorts first rather than raising, so one bad row doesn't crash the
        whole listing.
        """
        return sorted(
            puzzles,
            key=lambda p: p.start_time or datetime.datetime.min.replace(tzinfo=datetime.timezone.utc),
        )

    def add_tag(self, tag):
        if tag not in self.tags:
            self.tags.append(tag)

    def edges_for(self, tag_group_id) -> set:
        """The set of edge types this puzzle has to a group ({} if not a member)."""
        return self.tag_edges.get(tag_group_id, set())

    def has_edge(self, tag_group_id, edge) -> bool:
        return edge in self.tag_edges.get(tag_group_id, set())

    def add_edge(self, tag_group_id, edge):
        """Add one edge to a group (in-memory), keeping tags + tag_edges in sync."""
        self.tag_edges.setdefault(tag_group_id, set()).add(edge)
        self.add_tag(tag_group_id)

    def remove_edge(self, tag_group_id, edge):
        """Remove one edge; drop the whole membership if no edges remain."""
        edges = self.tag_edges.get(tag_group_id)
        if not edges:
            return
        edges.discard(edge)
        if not edges:
            self.tag_edges.pop(tag_group_id, None)
            if tag_group_id in self.tags:
                self.tags.remove(tag_group_id)
