"""RollupData — one tracked aggregation target (M5).

A rollup is the bookkeeping record for a meta round's roll-up sheet: where it
writes (tab_page_id / metadata_id), how it aggregates (source_mode /
edge_type_filter — inert at their defaults until M6/M7), and the success/failure
of the last refresh (last_ok / last_error / updated_at) which the dashboard
surfaces as a "sheet stale" badge.

Identity is per tag_group_id: one rollup per group with a target, visible or a
parent's hidden Minimeta group (whose minis render onto the parent's own sheet).
target_puzzle_id is the M8 puzzle-keyed identity, no longer written; migration 079
moves the old rows onto their group, and the column goes in a later stage.
See docs/superpowers/specs/2026-06-22-m5-rollups-design.md.
"""
from dataclasses import dataclass, fields
from dataclasses_json import dataclass_json
import datetime
import logging
from typing import Optional, TypeVar, Type

logger = logging.getLogger(__name__)


@dataclass_json
@dataclass
class RollupData:
    id: int = 0
    hunt_id: int = 0
    tag_group_id: Optional[int] = None        # NULL only on an old puzzle-keyed row (pre-079)
    target_puzzle_id: Optional[int] = None  # M8 puzzle-keyed identity; no longer written
    tab_page_id: Optional[int] = None
    metadata_id: Optional[int] = None
    source_mode: str = "round"            # inert until M7 (round/subtree/explicit)
    edge_type_filter: Optional[str] = "feeds"
    last_ok: int = 1
    last_error: Optional[str] = None
    updated_at: Optional[datetime.datetime] = None

    T = TypeVar("T", bound="RollupData")

    @classmethod
    def import_dict(cls: Type[T], rollup_data: dict):
        values = {}
        for field in fields(cls):
            attr = field.name
            if attr in ("updated_at",) or attr.endswith("_time"):
                db_date = rollup_data.get(attr, None)
                values[attr] = (
                    db_date.replace(tzinfo=datetime.timezone.utc)
                    if db_date is not None else None
                )
            else:
                values[attr] = rollup_data.get(attr, None)
        return cls(**values)

