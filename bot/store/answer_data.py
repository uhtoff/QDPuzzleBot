import datetime
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class AnswerData:
    """One row of puzzle_answers (migration 064). created_at is UTC-aware on read,
    like the *_time fields in PuzzleData.import_dict."""
    id: int = 0
    answer: str = ""
    position: int = 0
    feeds_nothing: bool = False
    created_by: Optional[str] = None
    created_at: Optional[datetime.datetime] = None
    # tag_group ids this answer is placed on (answer_placements, migration 070),
    # sorted on hydrate. Persisted only by a commit with answers_dirty = True.
    placements: List[int] = field(default_factory=list)
