from dataclasses import dataclass
from dataclasses_json import dataclass_json
import datetime
import logging
import json
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass_json
@dataclass
class HuntData:
    name: str = ""
    id: int = 0
    uid: str = ""
    category_id: int = 0
    channel_id: int = 0
    guild_id: int = 0
    google_sheet_id: str = ""
    solved_sheet_id: str = ""
    # "files" (migration 051; the default for new hunts, column default since
    # 067): one spreadsheet per puzzle. "tabs": one spreadsheet, a tab per puzzle.
    sheet_mode: str = "files"
    drive_folder_id: str = ""
    solved_folder_id: str = ""
    # In a `groups` hunt only (migration 091): a puzzle with no group is a tab in
    # the hunt's own (Reference) spreadsheet, with the other ungrouped puzzles
    # (True, the default), or gets a spreadsheet of its own (False). Ask
    # sheet_location.ungrouped_share_hunt_sheet, which also checks the mode.
    # Written only by HuntJsonDb.set_shared_unassigned_sheet.
    shared_unassigned_sheet: bool = True
    url: str = ""
    url_sep: str = "-"
    puzzle_prefix: str = "puzzle"
    archived: bool = False
    role_id: int = 0
    # The HUB role (made by hand on the hub) listing this team-server hunt's
    # players: slice 3's invite DM list. 0/None on hub-hosted hunts.
    roster_role_id: int = 0
    # Former team roles some channel may still let in, after a role change Discord
    # refused partway (migration 094): comma-separated ids, None = none. Written
    # only by HuntJsonDb.set_leaving_role_ids / clear_leaving_role_ids.
    leaving_role_ids: Optional[str] = None
    # The confirmed team name (migration 077): shown on the dashboard and in the
    # hunt pin, used for the archived channel's name. None = not set.
    team_name: Optional[str] = None
    # The hunt's shared voice channel (migration 059) and the admin toggle for
    # per-puzzle voice channels. NULL column reads back as None, like role_id.
    voice_channel_id: int = 0
    voice_per_puzzle: bool = False
    # Puzzle-sheet header style for new puzzles (migration 060): full or compact.
    # Compact for new hunts, as is the column default.
    header_style: str = "compact"
    # Whether the dashboard shows the Canvas view (migration 061); organisers
    # toggle it. Off for new hunts.
    canvas_enabled: bool = False
    start_timestamp: int = 0
    # When the hunt ends (migration 062); None = no end date (an ongoing hunt).
    end_timestamp: Optional[int] = None
    username: str = ""
    password: str = ""
    start_time: Optional[datetime.datetime] = None
    solve_time: Optional[datetime.datetime] = None
    evidence_sheet_page_id: Optional[int] = None
    evidence_table_id: Optional[int] = None
    unassigned_sheet_page_id: Optional[int] = None
    unassigned_table_id: Optional[int] = None
    matching_sheet_page_id: Optional[int] = None
    matching_metas_table_id: Optional[int] = None
    matching_feeders_table_id: Optional[int] = None
    # The REFERENCE tab of the hunt's spreadsheet (migration 097); None = not
    # found yet, and 0 is a real tab id. Written only by set_reference_page.
    reference_sheet_page_id: Optional[int] = None

    def __hash__(self):
        return self.id
    @classmethod
    def import_dict(cls, hunt_data: dict):
        r = HuntData()
        for attr, value in r.__dict__.items():
            if attr == "notes":
                setattr(r, attr, json.loads(hunt_data.get(attr) or "null"))
            elif attr.endswith("_time"):
                db_date = hunt_data.get(attr,None)
                if db_date is not None:
                    utc_date = db_date.replace(tzinfo=datetime.timezone.utc)
                    setattr(r,attr,utc_date)
            elif attr == "shared_unassigned_sheet":
                # A TINYINT reads back as an int, and a row read before the
                # column existed has no value: the default (shared) stands.
                stored = hunt_data.get(attr)
                setattr(r, attr, True if stored is None else bool(stored))
            else:
                setattr(r, attr, hunt_data.get(attr, value))

        return r
