import datetime
import random
import string
import json
import logging
from mysql.connector.errors import IntegrityError
from typing import TYPE_CHECKING, Any, Callable, Iterable, List, NamedTuple, Optional, Sequence

if TYPE_CHECKING:
    from . import MySQLReconnector

from bot.core import metrics, usage
from bot.core.activity_slots import slot_start
from bot.core.constants import HEADER_STYLES
from .answer_data import AnswerData
from .puzzle_data import PuzzleData, MissingPuzzleError, AdditionalSheetData
from .tag_group_data import TagGroupData, MINIMETA_GROUP_TYPE
from .subpuzzle_sql import is_mini_sql, mini_parent_sql
from .tag_group_category_data import TagGroupCategoryData
from .hunt_category_data import HuntCategoryData
from .rollup_data import RollupData
from .hunt_data import HuntData
from .puzzle_settings import GuildSettings
from .evidence_data import EvidenceData
from .media_data import MediaData
from .canvas_data import CanvasRegionData, HuntCanvasData
from .markup_data import MediaMarkupData
from .puzzle_image_data import PuzzleImageData

logger = logging.getLogger(__name__)

#: MariaDB/MySQL ER_DUP_ENTRY -- a UNIQUE index rejected the write.
DUPLICATE_ENTRY_ERRNO = 1062



def _count_activity(kind: str, row: dict) -> None:
    """Count one activity event for the puzzle *row* (from _bump's SELECT): the
    guild from the usage context, the hunt from the puzzle's own hunt."""
    guild = usage.current_labels()[0]
    if row.get("hunt_id") is None:
        hunt = usage.NONE
    else:
        hunt = usage.hunt_row_label({"uid": row.get("hunt_uid"), "id": row["hunt_id"]})
    metrics.ACTIVITY_EVENTS.labels(guild=guild, hunt=hunt, kind=kind).inc()


class _MySQLBaseDb:
    TABLE_NAME: str
    SPECIAL_ATTR: List[str] = []

    #: Columns holding a code minted by generate_uid and protected by a UNIQUE
    #: index (migration 040). generate_uid SELECTs for a clash and then INSERTs,
    #: so two concurrent creates can both pass the check -- the index rejects the
    #: loser, and commit() re-mints and retries rather than surfacing a 500.
    GENERATED_UNIQUE_FIELDS: tuple = ()
    #: Total insert attempts before giving up. Each retry draws a fresh random
    #: code, so a genuine clash is resolved on the first or second try; a higher
    #: count would only mask an index that is wedged for some other reason.
    GENERATED_CODE_ATTEMPTS = 4

    def __init__(self, mydb: "MySQLReconnector"):
        self.mydb = mydb

    def _duplicate_generated_field(self, exc):
        """The generated column a duplicate-key error is complaining about, or
        None when the error is not one re-minting could fix."""
        if getattr(exc, "errno", None) != DUPLICATE_ENTRY_ERRNO:
            return None
        message = str(exc)
        for field in self.GENERATED_UNIQUE_FIELDS:
            # The index is named after its column (see migration 040), so either
            # spelling identifies it; require a name match so that a duplicate on
            # some *other* unique column is not silently retried.
            if f"uq_{self.TABLE_NAME}_{field}" in message or f"'{field}'" in message:
                return field
        return None

    def commit(self, object_to_commit, /):
        for attempt in range(1, self.GENERATED_CODE_ATTEMPTS + 1):
            try:
                return self._commit_once(object_to_commit)
            except IntegrityError as exc:
                field = self._duplicate_generated_field(exc)
                if field is None or attempt == self.GENERATED_CODE_ATTEMPTS:
                    raise
                reminted = self.generate_uid(field)
                logger.warning(
                    "`%s`.`%s` collided on %r (lost a create race); re-minted as %r",
                    self.TABLE_NAME, field, getattr(object_to_commit, field), reminted,
                )
                setattr(object_to_commit, field, reminted)

    def _commit_once(self, object_to_commit, /):
        cursor = self.mydb.cursor()
        data = ()
        field_list = []
        database_id = 0
        for attr, value in object_to_commit.__dict__.items():
            if attr in self.SPECIAL_ATTR:
                continue
            if attr == "id":
                database_id = value
            else:
                if type(value) is list:
                    data += (json.dumps(value),)
                else:
                    data += (value,)
                field_list.append(attr)
        if database_id > 0:
            update_stmt = f"UPDATE `{self.TABLE_NAME}` SET "
            for field in field_list:
                update_stmt += f"`{field}` = %s, "
            update_stmt = update_stmt[:-2]
            update_stmt += " WHERE `id` = %s"
            data = data + (database_id,)
            cursor.execute(update_stmt, data)
            if cursor.rowcount == 0 and not self._row_exists(database_id):
                # The row really is gone -- typically cascade-deleted underneath a
                # stale object (a snapshot held across a delete_round, or a web
                # delete landing mid bang-command). Deliberately a log, not a raise:
                # that path is legitimate, and raising would abort a command after
                # its Discord-side work is already done.
                logger.error(
                    "UPDATE on `%s` id=%s matched no row; the write was dropped",
                    self.TABLE_NAME, database_id,
                )
        else:
            insert_stmt = f"INSERT INTO `{self.TABLE_NAME}` ("
            for field in field_list:
                insert_stmt += f"`{field}`, "
            insert_stmt = insert_stmt[:-2]
            insert_stmt += ") VALUES ("
            insert_stmt += "%s," * len(field_list)
            insert_stmt = insert_stmt[:-1]
            insert_stmt += ")"
            cursor.execute(insert_stmt, data)
            object_to_commit.id = cursor.lastrowid
        cursor.close()

    def _row_exists(self, database_id) -> bool:
        """Does a row with this id still exist? Used to tell a genuinely missing row
        from a no-op UPDATE.

        `rowcount == 0` does NOT mean "no row matched": mysql-connector does not set
        CLIENT_FOUND_ROWS, so MariaDB reports 0 for an UPDATE that matched a row and
        changed no column. That is the COMMON case, not a rare one -- tags/tag_edges
        are in SPECIAL_ATTR, so any commit that changes only membership (every
        retag, every evidence link, tag_with_edge/untag_from) touches no scalar
        column and always reports 0. Logging on rowcount alone would fire an ERROR
        claiming data loss on every successful retag, and bury real errors in
        discord.log. One extra indexed SELECT, only on the already-zero path, buys
        an answer that is actually true.
        """
        return self._fetch_one(
            f"SELECT 1 FROM `{self.TABLE_NAME}` WHERE `id` = %s", (database_id,)
        ) is not None

    def _exec(self, sql, params=()):
        """Execute a statement whose result nobody reads (INSERT/UPDATE/DELETE)."""
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(sql, params)
        finally:
            cursor.close()

    def _fetch_one(self, sql, params=()):
        """Execute a SELECT and return its single row (a dict), or None."""
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(sql, params)
            return cursor.fetchone()
        finally:
            cursor.close()

    def _fetch_all(self, sql, params=()):
        """Execute a SELECT and return all its rows (a list of dicts)."""
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(sql, params)
            return cursor.fetchall() or []
        finally:
            cursor.close()

    def delete(self, delete_id, /):
        """Delete single puzzle from database by database id"""
        self._exec(f"DELETE FROM `{self.TABLE_NAME}` WHERE id = %s", (delete_id,))
        # if deleted_rows != 1:S
        #     raise MissingDataError(f"Unable to find puzzle {puzzle_id} for {round_id}")

    def check_duplicates(self, value, field = 'name'):
        """Ensures no duplicate name by default but can check any field if passed"""
        row = self._fetch_one(f"SELECT 1 FROM `{self.TABLE_NAME}` WHERE `{field}` = %s LIMIT 1", (value,))
        return row is not None

    # Capital letters + digits only — this is a bang-command shorthand users type
    # by hand, so no lowercase and nothing else ambiguous/punctuation-like.
    UID_CHARS = string.ascii_uppercase + string.digits

    def generate_uid(self, field = 'id', chars = 6, input = None):
        code = ""
        if input is not None:
            split_input = input.split()
            for word in split_input:
                alnum = "".join(ch for ch in word if ch.isascii() and ch.isalnum())
                if alnum:
                    code += alnum[:2].upper()
            code = code[:6]

        while len(code) < chars:
            code += random.choice(self.UID_CHARS)

        loop_count = 0

        while self.check_duplicates(code, field):
            loop_count += 1
            if loop_count < 26:
                code = code[:5] + random.choice(self.UID_CHARS)
            elif loop_count < 512:
                code = code[:4]
                while len(code) < 6:
                    code += random.choice(self.UID_CHARS)
            else:
                code = code[:3]
                while len(code) < 6:
                    code += random.choice(self.UID_CHARS)

        return code

    def check_duplicates_in_hunt(self, name, hunt_data: HuntData, exclude_group_id=None) -> bool:
        query = f"SELECT 1 FROM `{self.TABLE_NAME}` WHERE `name` = %s AND `hunt_id` = %s"
        params = [name, hunt_data.id]
        if exclude_group_id is not None:
            # A rename must not clash with the group being renamed (its own row):
            # adding punctuation/emoji to a name would otherwise look like a duplicate.
            query += " AND `id` != %s"
            params.append(exclude_group_id)
        query += " LIMIT 1"
        row = self._fetch_one(query, tuple(params))
        return row is not None

class MySQLHuntJsonDb(_MySQLBaseDb):
    TABLE_NAME = 'hunts'
    GENERATED_UNIQUE_FIELDS = ('uid',)
    # Written only by set_voice_channel / set_voice_per_puzzle / set_header_style /
    # set_canvas_enabled / set_matching_ids / set_evidence_ids, so a stale
    # HuntData saved whole can't revert them. The tab ids are saved after
    # awaited Sheets calls, when a stale commit from the other tab's refresh (or
    # any command) is most likely to land on top (review 2026-11-29, M3).
    SPECIAL_ATTR = ['voice_channel_id', 'voice_per_puzzle', 'header_style', 'canvas_enabled',
                    'shared_unassigned_sheet', 'leaving_role_ids',
                    'matching_sheet_page_id', 'matching_metas_table_id',
                    'matching_feeders_table_id', 'evidence_sheet_page_id', 'evidence_table_id',
                    'reference_sheet_page_id']
    def get_by_attr(self,**kwargs):
        """Retrieve Hunt by attribute.  Only first sent attribute processed"""
        keyword, value = kwargs.popitem()
        if keyword:
            row = self._fetch_one(
                f"SELECT * FROM `{self.TABLE_NAME}` WHERE `{keyword}` = %s ORDER BY `id` ASC LIMIT 1", (value,))
            if row:
                return HuntData.import_dict(row)
            logger.info(f"Unable to find hunt for {keyword} - {value}")
            return None

    def by_voice_channel(self, channel_id):
        """The hunt whose general voice channel is *channel_id*, or None. Silent
        (no "Unable to find" log): called for every voice join in the guild."""
        row = self._fetch_one(
            "SELECT * FROM `hunts` WHERE `voice_channel_id` = %s LIMIT 1", (channel_id,))
        return HuntData.import_dict(row) if row else None

    def recorded_channel_ids(self, channel_ids) -> set:
        """Those of *channel_ids* recorded for a hunt: its general channel, its voice
        channel, or a channel shared by the teams of a multi-team hunt."""
        ids = tuple(channel_ids)
        if not ids:
            return set()
        columns = (("hunts", "channel_id"), ("hunts", "voice_channel_id"),
                   ("multi_team_hunts", "no_spoiler_channel_id"),
                   ("multi_team_hunts", "finishers_channel_id"))
        marks = ",".join(["%s"] * len(ids))
        rows = self._fetch_all(
            " UNION ".join(f"SELECT `{column}` AS id FROM `{table}` WHERE `{column}` IN ({marks})"
                           for table, column in columns), ids * len(columns))
        return {int(row["id"]) for row in rows}

    def get_by_name_for_guild(self, name, guild_snowflake):
        """Retrieve a Hunt by name, scoped to the Discord guild that owns it (M6).

        `hunts.guild_id` FKs `guilds.id` (the guilds table's own row id), NOT the
        Discord snowflake -- see bot/web/notifier.py's board_changed for the same
        confusion causing a silent failure elsewhere. Scoping by the invoking
        guild's snowflake therefore needs the join below, not a bare
        `hunts.guild_id = %s`. A name is not unique even within one guild, so this
        takes the oldest match (see get_by_attr / tests/test_single_row_lookups.py).
        """
        row = self._fetch_one(
            "SELECT hunts.* FROM `hunts` JOIN `guilds` ON hunts.guild_id = guilds.id "
            "WHERE guilds.guild_id = %s AND hunts.name = %s "
            "ORDER BY hunts.id ASC LIMIT 1",
            (guild_snowflake, name),
        )
        if row:
            return HuntData.import_dict(row)
        logger.info(f"Unable to find hunt named {name} for guild {guild_snowflake}")
        return None

    def check_duplicates(self, value, field='name', guild_id=None):
        """Duplicate check for hunts, optionally scoped to a Discord guild (M6).

        The base implementation (`_MySQLBaseDb.check_duplicates`) is a bare
        `WHERE field = value` with no guild filter, making hunt names one
        namespace across every guild the bot serves. When `guild_id` (a Discord
        guild snowflake) is given, the check is scoped to that guild via the same
        guilds-join used by get_by_name_for_guild, so the same name is free to
        exist in more than one guild. Callers that omit guild_id keep the
        previous global behaviour.
        """
        if guild_id is None:
            return super().check_duplicates(value, field)
        row = self._fetch_one(
            f"SELECT 1 FROM `{self.TABLE_NAME}` JOIN `guilds` ON hunts.guild_id = guilds.id "
            f"WHERE guilds.guild_id = %s AND hunts.`{field}` = %s LIMIT 1",
            (guild_id, value),
        )
        return row is not None

    def count_for_guild(self, guild_row_id) -> int:
        """How many hunt rows, archived or not, point at `guilds.id` *guild_row_id*.

        archive_hunt_to_hub leaves a team server only when this is zero: an
        archived hunt still homed there would vanish from the dashboard once the
        bot left, because hunt_visible needs the user to share that guild with
        the bot."""
        row = self._fetch_one(
            "SELECT COUNT(*) AS n FROM `hunts` WHERE guild_id = %s", (guild_row_id,))
        return int(row["n"]) if row else 0

    def live_team_hunt_for_guild(self, guild_snowflake):
        """The live hunt on the guild whose Discord id is *guild_snowflake* that has
        a hub roster role -- a team server holds exactly one -- or None. Hub-hosted
        hunts have no roster role, so the hub itself never matches."""
        row = self._fetch_one(
            "SELECT hunts.* FROM `hunts` JOIN `guilds` ON hunts.guild_id = guilds.id "
            "WHERE guilds.guild_id = %s AND hunts.archived = 0 "
            "AND hunts.roster_role_id IS NOT NULL AND hunts.roster_role_id <> 0 "
            "ORDER BY hunts.id ASC LIMIT 1",
            (guild_snowflake,),
        )
        return HuntData.import_dict(row) if row else None

    def latest_team_name(self, guild_row_id):
        """The team name of the most recent named hunt on the guild whose ROW id is
        *guild_row_id* (newest start_time, then id), or None: the setup suggestion.
        Team-server hunts (a hub roster role) are left out -- archived ones are
        re-homed onto the hub carrying another team's name."""
        row = self._fetch_one(
            "SELECT team_name FROM `hunts` WHERE guild_id = %s "
            "AND team_name IS NOT NULL AND team_name <> '' "
            "AND (roster_role_id IS NULL OR roster_role_id = 0) "
            "ORDER BY start_time IS NULL, start_time DESC, id DESC LIMIT 1",
            (guild_row_id,),
        )
        return row["team_name"] if row else None

    def live_invited_hunts_for_roster(self, roster_role_id):
        """[(hunt, team guild snowflake)] for live hunts whose hub roster role is
        *roster_role_id* and whose invites have gone out (invites_sent_time set):
        the hunts a newly-given hub role should trigger an invite DM for."""
        rows = self._fetch_all(
            "SELECT hunts.*, guilds.guild_id AS guild_snowflake FROM `hunts` "
            "JOIN `guilds` ON hunts.guild_id = guilds.id "
            "WHERE hunts.roster_role_id = %s AND hunts.archived = 0 "
            "AND hunts.invites_sent_time IS NOT NULL ORDER BY hunts.id ASC",
            (roster_role_id,),
        )
        return [(HuntData.import_dict(r), int(r["guild_snowflake"])) for r in rows]

    def live_team_hunts(self):
        """[(hunt, team guild snowflake)] for every live hunt with a hub roster role,
        invites sent or not: the hunts someone losing a hub role may have to leave."""
        rows = self._fetch_all(
            "SELECT hunts.*, guilds.guild_id AS guild_snowflake FROM `hunts` "
            "JOIN `guilds` ON hunts.guild_id = guilds.id "
            "WHERE hunts.archived = 0 "
            "AND hunts.roster_role_id IS NOT NULL AND hunts.roster_role_id <> 0 "
            "ORDER BY hunts.id ASC",
        )
        return [(HuntData.import_dict(r), int(r["guild_snowflake"])) for r in rows]

    def team_hunts(self):
        """[(hunt, guild snowflake)] for every hunt with a hub roster role, archived
        or not (running first, newest first): the Team servers page's list. The
        snowflake is the guild now homing the row (an archived hunt's is the hub)."""
        rows = self._fetch_all(
            "SELECT hunts.*, guilds.guild_id AS guild_snowflake FROM `hunts` "
            "JOIN `guilds` ON hunts.guild_id = guilds.id "
            "WHERE hunts.roster_role_id IS NOT NULL AND hunts.roster_role_id <> 0 "
            "ORDER BY hunts.archived ASC, hunts.id DESC",
        )
        return [(HuntData.import_dict(r), int(r["guild_snowflake"])) for r in rows]

    def guild_snowflake_for_hunt(self, hunt_id):
        """The Discord snowflake of the guild now homing *hunt_id*, or None."""
        row = self._fetch_one(
            "SELECT guilds.guild_id AS guild_snowflake FROM `hunts` "
            "JOIN `guilds` ON hunts.guild_id = guilds.id WHERE hunts.id = %s",
            (hunt_id,),
        )
        return int(row["guild_snowflake"]) if row else None

    def get_active_for_guild(self, guild_snowflake: int) -> List[HuntData]:
        """Every non-archived hunt homed on *guild_snowflake*."""
        rows = self._fetch_all(
            "SELECT hunts.* FROM `hunts` JOIN `guilds` ON hunts.guild_id = guilds.id "
            "WHERE guilds.guild_id = %s AND hunts.archived = 0 ORDER BY hunts.id ASC",
            (int(guild_snowflake),),
        )
        return [HuntData.import_dict(r) for r in rows]

    def get_all_for_guild(self, guild_snowflake: int) -> List[HuntData]:
        """Every hunt homed on *guild_snowflake*, archived or not."""
        rows = self._fetch_all(
            "SELECT hunts.* FROM `hunts` JOIN `guilds` ON hunts.guild_id = guilds.id "
            "WHERE guilds.guild_id = %s ORDER BY hunts.id ASC",
            (int(guild_snowflake),),
        )
        return [HuntData.import_dict(r) for r in rows]

    def get_all_active_with_guild(self) -> list[tuple[HuntData, int]]:
        """[(hunt, guild_snowflake)] for every non-archived hunt across all guilds."""
        rows = self._fetch_all(
            "SELECT hunts.*, guilds.guild_id AS guild_snowflake FROM `hunts` "
            "JOIN `guilds` ON hunts.guild_id = guilds.id "
            "WHERE hunts.archived = 0 ORDER BY hunts.id ASC",
        )
        return [(HuntData.import_dict(r), int(r["guild_snowflake"])) for r in rows]

    def mark_invites_sent(self, hunt_id):
        """Stamp hunts.invites_sent_time with now (UTC) unless already set: the first
        completed !send_invites wins. Its own UPDATE -- HuntData has no such field,
        so the generic commit() can never clear it."""
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        self._exec(
            "UPDATE `hunts` SET `invites_sent_time` = COALESCE(`invites_sent_time`, %s) "
            "WHERE `id` = %s",
            (now, hunt_id),
        )

    def set_mod_invite_code(self, hunt_id, code):
        """Store (or clear, with None) hunts.mod_invite_code: the reusable moderator
        invite to the hunt's team server. Its own UPDATE -- HuntData has no such
        field, so the generic commit() can never clear it."""
        self._exec("UPDATE `hunts` SET `mod_invite_code` = %s WHERE `id` = %s",
                   (code, hunt_id))

    def set_voice_channel(self, hunt_id, channel_id):
        """Store (or clear, with None) the hunt's shared voice channel. Its own
        UPDATE so a stale HuntData commit() cannot overwrite it."""
        self._exec("UPDATE `hunts` SET `voice_channel_id` = %s WHERE `id` = %s",
                   (channel_id, hunt_id))

    def voice_channel_id(self, hunt_id):
        """The stored hunt voice channel id (None if unset or no such hunt). A
        narrow read so a caller holding a stale HuntData can check the truth."""
        row = self._fetch_one(
            "SELECT `voice_channel_id` FROM `hunts` WHERE `id` = %s", (hunt_id,))
        return row["voice_channel_id"] if row else None

    def set_voice_per_puzzle(self, hunt_id, on):
        """Set the per-puzzle voice channel toggle. Its own UPDATE (see above)."""
        self._exec("UPDATE `hunts` SET `voice_per_puzzle` = %s WHERE `id` = %s",
                   (1 if on else 0, hunt_id))

    def set_shared_unassigned_sheet(self, hunt_id, shared) -> None:
        """Set where a `groups` hunt keeps the sheets of puzzles with no group
        (migration 091): together in the hunt's spreadsheet, or a file each.
        Its own UPDATE (see above)."""
        self._exec("UPDATE `hunts` SET `shared_unassigned_sheet` = %s WHERE `id` = %s",
                   (1 if shared else 0, hunt_id))

    def set_leaving_role_ids(self, hunt_id, role_ids):
        """Remember the former team roles (comma-separated ids, None = none) still
        to be shut out of the hunt's channels. Its own UPDATE (see above)."""
        self._exec("UPDATE `hunts` SET `leaving_role_ids` = %s WHERE `id` = %s",
                   (role_ids, hunt_id))

    def clear_leaving_role_ids(self, hunt_id, role_id, role_ids):
        """Forget them once the change to *role_id* reached every channel, unless
        another change has been saved since."""
        self._exec("UPDATE `hunts` SET `leaving_role_ids` = NULL "
                   "WHERE `id` = %s AND `role_id` = %s AND `leaving_role_ids` = %s",
                   (hunt_id, role_id, role_ids))

    def set_header_style(self, hunt_id, style):
        """Set the hunt's puzzle-sheet header style. Its own UPDATE (see above)."""
        if style not in HEADER_STYLES:
            raise ValueError(f"unknown header style: {style!r}")
        self._exec("UPDATE `hunts` SET `header_style` = %s WHERE `id` = %s",
                   (style, hunt_id))

    def set_canvas_enabled(self, hunt_id, on):
        """Show or hide the hunt's Canvas view. Its own UPDATE (see above)."""
        self._exec("UPDATE `hunts` SET `canvas_enabled` = %s WHERE `id` = %s",
                   (1 if on else 0, hunt_id))

    def set_matching_ids(self, hunt_id, page_id, metas_table_id, feeders_table_id):
        """Store the Meta Matching tab's page id with its two Table ids. Its own
        UPDATE (see SPECIAL_ATTR)."""
        self._exec("UPDATE `hunts` SET `matching_sheet_page_id` = %s, "
                   "`matching_metas_table_id` = %s, `matching_feeders_table_id` = %s "
                   "WHERE `id` = %s",
                   (page_id, metas_table_id, feeders_table_id, hunt_id))

    def set_reference_page(self, hunt_id: int, page_id: Optional[int]) -> None:
        """Store (or forget, with None) the Reference tab's id; 0 is a real one.
        Its own UPDATE (see SPECIAL_ATTR)."""
        self._exec("UPDATE `hunts` SET `reference_sheet_page_id` = %s WHERE `id` = %s",
                   (page_id, hunt_id))

    def set_evidence_ids(self, hunt_id, page_id, table_id):
        """Store the Evidence tab's page id and Table id. Its own UPDATE (see
        SPECIAL_ATTR)."""
        self._exec("UPDATE `hunts` SET `evidence_sheet_page_id` = %s, "
                   "`evidence_table_id` = %s WHERE `id` = %s",
                   (page_id, table_id, hunt_id))

    def mod_invite_code(self, hunt_id):
        row = self._fetch_one(
            "SELECT `mod_invite_code` FROM `hunts` WHERE `id` = %s", (hunt_id,))
        return row["mod_invite_code"] if row else None


class MySQLHuntInviteDb(_MySQLBaseDb):
    """hunt_invites: one row per single-use team-server invite DM'd to a holder of
    a hunt's hub role (slice 4). A record, not a gate."""
    TABLE_NAME = 'hunt_invites'

    def record(self, hunt_id, user_id, code):
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        self._exec(
            "INSERT INTO `hunt_invites` (hunt_id, user_id, code, created_at) "
            "VALUES (%s, %s, %s, %s)",
            (hunt_id, user_id, code, now),
        )

    def invited_user_ids(self, hunt_id):
        """Everyone ever DM'd an invite for *hunt_id*."""
        rows = self._fetch_all(
            "SELECT DISTINCT user_id FROM `hunt_invites` WHERE hunt_id = %s", (hunt_id,))
        return {int(r["user_id"]) for r in rows}

    def pending_codes(self, hunt_id, user_id):
        """Codes of *user_id*'s invites for *hunt_id* that nobody has arrived on."""
        rows = self._fetch_all(
            "SELECT code FROM `hunt_invites` WHERE hunt_id = %s AND user_id = %s "
            "AND joined_at IS NULL ORDER BY id ASC",
            (hunt_id, user_id),
        )
        return [r["code"] for r in rows]

    def for_hunt(self, hunt_id):
        """Invite rows (user_id, created_at, joined_at) for *hunt_id*, oldest first.
        The code column is deliberately never selected: it must not reach the API."""
        return self._fetch_all(
            "SELECT user_id, created_at, joined_at FROM `hunt_invites` "
            "WHERE hunt_id = %s ORDER BY id ASC",
            (hunt_id,),
        )

    def for_hunts(self, hunt_ids):
        """{hunt_id: invite rows} for many hunts in one query (rows as for_hunt,
        still no code column). Hunts with no invites are absent."""
        hunt_ids = list(hunt_ids)
        if not hunt_ids:
            return {}
        marks = ", ".join(["%s"] * len(hunt_ids))
        rows = self._fetch_all(
            "SELECT hunt_id, user_id, created_at, joined_at FROM `hunt_invites` "
            f"WHERE hunt_id IN ({marks}) ORDER BY id ASC",
            tuple(hunt_ids),
        )
        out = {}
        for r in rows:
            out.setdefault(int(r["hunt_id"]), []).append(
                {k: r[k] for k in ("user_id", "created_at", "joined_at")})
        return out

    def forget(self, hunt_id, user_id):
        """Drop *user_id*'s invite rows for *hunt_id*, so being given the hub role
        again DMs them a fresh invite like anyone else."""
        self._exec("DELETE FROM `hunt_invites` WHERE hunt_id = %s AND user_id = %s",
                   (hunt_id, user_id))

    def mark_joined(self, hunt_id, user_id):
        """Note that *user_id* arrived on *hunt_id*'s team server (a no-op for
        someone who was never DM'd)."""
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        self._exec(
            "UPDATE `hunt_invites` SET joined_at = %s "
            "WHERE hunt_id = %s AND user_id = %s AND joined_at IS NULL",
            (now, hunt_id, user_id),
        )


class MySQLHuntAccessLogDb(_MySQLBaseDb):
    """hunt_access_log: durable record of access changes on a hunt's team server
    (slice 5). No foreign key to hunts: the record outlives a deleted hunt."""
    TABLE_NAME = 'hunt_access_log'

    def record(self, hunt_id, user_id, username, action, via, actor_id=None, detail=None):
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        self._exec(
            "INSERT INTO `hunt_access_log` "
            "(created_at, hunt_id, user_id, username, action, via, actor_id, detail) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (now, hunt_id, user_id, username, action, via, actor_id, detail),
        )

    def for_hunt(self, hunt_id):
        """Rows for *hunt_id*, oldest first."""
        return self._fetch_all(
            "SELECT * FROM `hunt_access_log` WHERE hunt_id = %s ORDER BY created_at ASC, id ASC",
            (hunt_id,),
        )


class MySQLMultiTeamDb(_MySQLBaseDb):
    """multi_team_hunts / multi_team_members: hunts of several teams on one hub
    guild that share hub channels and a combined archive. Datetimes are naive UTC."""
    TABLE_NAME = 'multi_team_hunts'

    def create(self, hub_guild_id, name, hub_category_id=None):
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "INSERT INTO `multi_team_hunts` (hub_guild_id, name, hub_category_id, created_at) "
                "VALUES (%s, %s, %s, %s)", (hub_guild_id, name, hub_category_id, now))
            return cursor.lastrowid
        finally:
            cursor.close()

    def get(self, mt_id):
        return self._fetch_one("SELECT * FROM `multi_team_hunts` WHERE id = %s", (mt_id,))

    def running_for_hub(self, hub_guild_id):
        """Un-archived multi-team hunts on the hub by name, each with team_count
        (the members whose hunt is not archived) and the first team's hunt url and
        start_timestamp (None with no team), which setup fills in for a joiner."""
        first = ("(SELECT h.{col} FROM `multi_team_members` x "
                 "JOIN `hunts` h ON h.id = x.hunt_id "
                 "WHERE x.multi_team_id = m.id ORDER BY h.id ASC LIMIT 1) AS {col}")
        return self._fetch_all(
            "SELECT m.*, (SELECT COUNT(*) FROM `multi_team_members` x "
            "JOIN `hunts` h ON h.id = x.hunt_id "
            "WHERE x.multi_team_id = m.id AND h.archived = 0) AS team_count, "
            + first.format(col="url") + ", " + first.format(col="start_timestamp") + " "
            "FROM `multi_team_hunts` m "
            "WHERE m.hub_guild_id = %s AND m.archived_time IS NULL "
            "ORDER BY m.name ASC, m.id ASC",
            (hub_guild_id,),
        )

    def running_by_name(self, hub_guild_id, name):
        """The un-archived multi-team hunt on the hub called *name*
        (case-insensitive), or None."""
        return self._fetch_one(
            "SELECT * FROM `multi_team_hunts` "
            "WHERE hub_guild_id = %s AND archived_time IS NULL AND LOWER(name) = LOWER(%s) "
            "ORDER BY id ASC LIMIT 1",
            (hub_guild_id, name),
        )

    def set_channels(self, mt_id, no_spoiler_channel_id, finishers_channel_id):
        self._exec(
            "UPDATE `multi_team_hunts` SET no_spoiler_channel_id = %s, "
            "finishers_channel_id = %s WHERE id = %s",
            (no_spoiler_channel_id, finishers_channel_id, mt_id),
        )

    def mark_archived(self, mt_id):
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        self._exec("UPDATE `multi_team_hunts` SET archived_time = %s WHERE id = %s",
                   (now, mt_id))

    def link(self, hunt_id, mt_id):
        """Put *hunt_id* in multi-team hunt *mt_id*. Same id again is a no-op;
        a different one raises ValueError (a hunt is in at most one)."""
        existing = self._fetch_one(
            "SELECT multi_team_id FROM `multi_team_members` WHERE hunt_id = %s", (hunt_id,))
        if existing:
            if int(existing["multi_team_id"]) != int(mt_id):
                raise ValueError(
                    f"hunt {hunt_id} is already in multi-team hunt {existing['multi_team_id']}")
            return
        self._exec("INSERT INTO `multi_team_members` (hunt_id, multi_team_id) VALUES (%s, %s)",
                   (hunt_id, mt_id))

    def for_hunt(self, hunt_id):
        """*hunt_id*'s member row joined with its multi-team hunt, or None."""
        return self._fetch_one(
            "SELECT x.multi_team_id, x.completed_time, m.name, m.hub_guild_id, "
            "m.no_spoiler_channel_id, m.finishers_channel_id, m.archived_time "
            "FROM `multi_team_members` x "
            "JOIN `multi_team_hunts` m ON m.id = x.multi_team_id "
            "WHERE x.hunt_id = %s",
            (hunt_id,),
        )

    def members(self, mt_id):
        """The member hunts of *mt_id*: hunt_id, completed_time, roster_role_id
        and archived (from hunts)."""
        return self._fetch_all(
            "SELECT x.hunt_id, x.completed_time, h.roster_role_id, h.archived "
            "FROM `multi_team_members` x JOIN `hunts` h ON h.id = x.hunt_id "
            "WHERE x.multi_team_id = %s ORDER BY x.hunt_id ASC",
            (mt_id,),
        )

    def set_completed(self, hunt_id, completed):
        """Mark *hunt_id*'s team finished (or not). True only when the state
        changed. Matched on completed_time's NULL-ness so rowcount is reliable."""
        if completed:
            sql = ("UPDATE `multi_team_members` SET completed_time = UTC_TIMESTAMP() "
                   "WHERE hunt_id = %s AND completed_time IS NULL")
        else:
            sql = ("UPDATE `multi_team_members` SET completed_time = NULL "
                   "WHERE hunt_id = %s AND completed_time IS NOT NULL")
        cursor = self.mydb.cursor()
        try:
            cursor.execute(sql, (hunt_id,))
            return cursor.rowcount > 0
        finally:
            cursor.close()


# The one place the hiding rule lives: existing reads of `tags` must not see a
# `subpuzzle` row or any row into a `Minimeta` group. Needs the table named `tags`.
_VISIBLE_TAG = ("tags.edge_type <> 'subpuzzle' AND tags.tag_group_id NOT IN "
                "(SELECT id FROM tag_group WHERE type = 'Minimeta')")


class MySQLTagGroupJsonDb(_MySQLBaseDb):
    TABLE_NAME = 'tag_group'
    GENERATED_UNIQUE_FIELDS = ('group_code',)
    # Each written only by its own setter, so a stale TagGroupData saved whole
    # can't revert them.
    SPECIAL_ATTR = ['expected_feeding_answers', 'expected_feeding_answers_confirmed',
                    'google_sheet_id', 'chat_channel_id', 'url', 'priority']
    #: Told each channel id recorded as a group's chat. Set by the message
    #: bridge, which may have judged that channel nobody's a moment before.
    on_chat_stored: Optional[Callable[[int], None]] = None

    def set_chat_channel(self, group_id: int, channel_id: Optional[int]) -> None:
        """Record (or clear, with None) the group's general chat channel
        (migration 095). Its own UPDATE (see SPECIAL_ATTR)."""
        self._exec("UPDATE `tag_group` SET `chat_channel_id` = %s WHERE `id` = %s",
                   (channel_id or None, group_id))
        if channel_id and self.on_chat_stored is not None:
            self.on_chat_stored(channel_id)

    def set_url(self, group_id: int, url: str) -> None:
        """Record (or clear, with '') the group's own page (migration 096). Its
        own UPDATE (see SPECIAL_ATTR). Callers go through bot.core.group_link."""
        self._exec("UPDATE `tag_group` SET `url` = %s WHERE `id` = %s",
                   (url or None, group_id))

    def move_url(self, group_id: int, url: str, from_ids: Sequence[int]) -> None:
        """Give *group_id* the page *url* and clear the link of each of *from_ids*.
        One statement, because each commits on its own: a move that fails leaves
        every link as it was. Callers go through bot.core.group_link."""
        ids = [group_id, *from_ids]
        self._exec("UPDATE `tag_group` SET `url` = CASE WHEN `id` = %s THEN %s ELSE NULL END "
                   f"WHERE `id` IN ({','.join(['%s'] * len(ids))})", (group_id, url, *ids))

    def set_priority(self, group_id: int, priority: Optional[str]) -> None:
        """Record (or clear, with None) what a person set for a plain group
        (migration 098). Its own UPDATE (see SPECIAL_ATTR)."""
        self._exec("UPDATE `tag_group` SET `priority` = %s WHERE `id` = %s",
                   (priority or None, group_id))

    def find_by_name(self, hunt_id: int, name: str) -> Optional[TagGroupData]:
        """The hunt's visible group called *name*, or None. The column collation
        does the case/accent folding."""
        row = self._fetch_one(
            f"SELECT * FROM `{self.TABLE_NAME}` WHERE hunt_id = %s AND name = %s "
            "AND COALESCE(`type`, '') <> 'Minimeta' ORDER BY id LIMIT 1", (hunt_id, name))
        return TagGroupData.import_dict(row) if row else None

    def get_by_chat_channel(self, channel_id: int) -> Optional[TagGroupData]:
        """The group whose general chat is *channel_id*, or None."""
        if not channel_id:
            return None
        return self.get_by_attr(chat_channel_id=channel_id)

    def get_chat_owners(self, channel_ids) -> dict:
        """{channel_id: group id} for those of *channel_ids* that are a group's
        general chat. One query, no hydration."""
        ids = list(channel_ids)
        if not ids:
            return {}
        placeholders = ",".join(["%s"] * len(ids))
        rows = self._fetch_all(
            f"SELECT chat_channel_id, id FROM `{self.TABLE_NAME}` "
            f"WHERE chat_channel_id IN ({placeholders})", tuple(ids))
        return {int(row["chat_channel_id"]): row["id"] for row in rows}

    def set_file(self, tag_group_id, spreadsheet_id) -> None:
        """Record (or clear, with '') the spreadsheet that is this group's file
        (migration 090). Its own UPDATE (see SPECIAL_ATTR)."""
        self._exec("UPDATE `tag_group` SET `google_sheet_id` = %s WHERE `id` = %s",
                   (spreadsheet_id or "", tag_group_id))

    def groups_of_file(self, hunt_id, spreadsheet_id) -> List[TagGroupData]:
        """The groups of *hunt_id* whose file is *spreadsheet_id*, oldest first.
        One file often holds several."""
        if not spreadsheet_id:
            return []
        rows = self._fetch_all(
            f"SELECT * FROM `{self.TABLE_NAME}` WHERE hunt_id = %s AND google_sheet_id = %s "
            "AND COALESCE(`type`, '') <> 'Minimeta' ORDER BY id", (hunt_id, spreadsheet_id))
        return [TagGroupData.import_dict(row) for row in rows]

    def set_expected_feeding_answers(self, tag_group_id, count, confirmed):
        """Set a meta's expected feeding-answer count (None = unknown) and whether
        it is confirmed. Its own UPDATE (see SPECIAL_ATTR)."""
        self._exec("UPDATE `tag_group` SET `expected_feeding_answers` = %s, "
                   "`expected_feeding_answers_confirmed` = %s WHERE `id` = %s",
                   (count, 1 if confirmed else 0, tag_group_id))

    def get_by_attr(self,**kwargs):
        """Retrieve TagGroup by attribute.  Only last sent attribute processed"""
        keyword, value = kwargs.popitem()
        if keyword:
            row = self._fetch_one(f"SELECT * FROM `{self.TABLE_NAME}` WHERE `{keyword}` = %s AND COALESCE(`type`, '') <> 'Minimeta' ORDER BY `id` ASC LIMIT 1", (value,))
            if row:
                return TagGroupData.import_dict(row)
            logger.info(f"Unable to find TagGroup for {keyword} - {value}")
            return None

    def get_minimeta_group(self, target_puzzle_id: int) -> Optional[TagGroupData]:
        """The hidden Minimeta-type group targeting this puzzle, or None. The only
        read that returns a Minimeta group."""
        row = self._fetch_one(
            f"SELECT * FROM `{self.TABLE_NAME}` WHERE `target_puzzle_id` = %s AND `type` = 'Minimeta' "
            "ORDER BY `id` ASC LIMIT 1", (target_puzzle_id,))
        return TagGroupData.import_dict(row) if row else None

    def get_given_groups(self, parent_id: int) -> dict:
        """{mini puzzle id: its hidden Minimeta group} for the minis of *parent_id*.
        A mini with no group of its own is absent; the parent's own group is never
        returned (its target is the parent, not a mini)."""
        rows = self._fetch_all(
            f"SELECT g.* FROM `{self.TABLE_NAME}` g JOIN puzzles m ON m.id = g.target_puzzle_id"
            f" WHERE g.`type` = 'Minimeta' AND {is_mini_sql('m')}"
            f" AND {mini_parent_sql('m')} = %s ORDER BY g.`id` ASC",
            (parent_id,))
        out: dict = {}
        for row in rows:
            out.setdefault(row['target_puzzle_id'], TagGroupData.import_dict(row))
        return out

    def check_duplicates_in_hunt(self, name, hunt_data: HuntData, exclude_group_id=None) -> bool:
        """The base check, blind to hidden Minimeta groups: a parent's hidden group
        carries the parent's name and must not block a visible group of that name."""
        query = (f"SELECT 1 FROM `{self.TABLE_NAME}` WHERE `name` = %s AND `hunt_id` = %s"
                 " AND COALESCE(`type`, '') <> 'Minimeta'")
        params = [name, hunt_data.id]
        if exclude_group_id is not None:
            query += " AND `id` != %s"
            params.append(exclude_group_id)
        query += " LIMIT 1"
        row = self._fetch_one(query, tuple(params))
        return row is not None

    def create_minimeta_group(self, name: str, hunt_id: int, target_puzzle_id: int) -> TagGroupData:
        """Insert *target_puzzle_id*'s hidden Minimeta group and return the stored row.
        It has no home: category_id is NULL (UNIQUE, and many NULLs are allowed), and
        no group_code (minted only if it is promoted)."""
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                f"INSERT INTO `{self.TABLE_NAME}` (`name`, `hunt_id`, `target_puzzle_id`, `type`, "
                "`category_id`, `status`) VALUES (%s, %s, %s, %s, NULL, 'active')",
                (name, hunt_id, target_puzzle_id, MINIMETA_GROUP_TYPE))
            group_id = cursor.lastrowid
        finally:
            cursor.close()
        row = self._fetch_one(f"SELECT * FROM `{self.TABLE_NAME}` WHERE `id` = %s", (group_id,))
        if row is None:
            raise RuntimeError(f"Minimeta group {group_id} not found after its insert")
        return TagGroupData.import_dict(row)

    def get_target_puzzle_ids(self, tag_group_ids) -> dict:
        """{tag_group_id: target_puzzle_id (0 when none)} for the given ids, in
        one query; unknown ids are absent."""
        ids = list(dict.fromkeys(tag_group_ids))
        if not ids:
            return {}
        placeholders = ",".join(["%s"] * len(ids))
        rows = self._fetch_all(
            f"SELECT id, target_puzzle_id FROM `{self.TABLE_NAME}` WHERE id IN ({placeholders})",
            tuple(ids))
        return {row["id"]: row["target_puzzle_id"] or 0 for row in rows}

    def get_all(self, hunt_id: int) -> List[TagGroupData]:
        """Retrieve all tag groups for hunt"""
        tag_group_datas = []
        rows = self._fetch_all("SELECT * FROM tag_group WHERE hunt_id = %s AND COALESCE(type, '') <> 'Minimeta'", (hunt_id,))
        for row in rows:
            tag_group_datas.append(TagGroupData.import_dict(row))
        return tag_group_datas

    def delete(self, tag_group_id, /):
        super(MySQLTagGroupJsonDb, self).delete(tag_group_id)
        self._exec("DELETE FROM tags WHERE tag_group_id = %s", (tag_group_id,))


class MySQLTagGroupCategoryDb(_MySQLBaseDb):
    TABLE_NAME = 'tag_group_category'

    def make_row(self, owner_id, category_id, role, seq):
        """Build an (uncommitted) row for a category owned by tag_group ``owner_id``.
        Lets category_layout's generic split/allocate code construct a row without
        depending on which owner (tag_group vs hunt) it's building for."""
        return TagGroupCategoryData(group_id=owner_id, category_id=category_id, role=role, seq=seq)

    def get_for_group(self, group_id):
        """All category rows for a group, ordered by role then seq."""
        # unsolved categories first, then solved; each by seq
        rows = self._fetch_all(
            "SELECT * FROM tag_group_category WHERE group_id = %s "
            "ORDER BY FIELD(`role`, 'unsolved', 'solved'), `seq` ASC",
            (group_id,),
        )
        return [TagGroupCategoryData(**row) for row in rows]

    def get_by_category(self, category_id):
        """The single row owning a category, or None."""
        row = self._fetch_one(
            "SELECT * FROM tag_group_category WHERE category_id = %s LIMIT 1",
            (category_id,),
        )
        return TagGroupCategoryData(**row) if row else None

    def delete_for_group(self, group_id):
        self._exec(
            "DELETE FROM tag_group_category WHERE group_id = %s", (group_id,)
        )


class MySQLHuntCategoryDb(_MySQLBaseDb):
    """The hunt-level counterpart to MySQLTagGroupCategoryDb: tracks the extra
    categories a hunt's general container owns once it splits/overflows past
    the soft limit. Same shape and method names (duck-typed) so category_layout's
    generic split/allocate/pick/delete functions work unchanged against either DAO.
    """
    TABLE_NAME = 'hunt_category'

    def make_row(self, owner_id, category_id, role, seq):
        return HuntCategoryData(hunt_id=owner_id, category_id=category_id, role=role, seq=seq)

    def get_for_group(self, hunt_id):
        """All category rows for a hunt, ordered by role then seq."""
        rows = self._fetch_all(
            "SELECT * FROM hunt_category WHERE hunt_id = %s "
            "ORDER BY FIELD(`role`, 'unsolved', 'solved'), `seq` ASC",
            (hunt_id,),
        )
        return [HuntCategoryData(**row) for row in rows]

    def get_by_category(self, category_id):
        """The single row owning a category, or None."""
        row = self._fetch_one(
            "SELECT * FROM hunt_category WHERE category_id = %s LIMIT 1",
            (category_id,),
        )
        return HuntCategoryData(**row) if row else None

    def delete_for_group(self, hunt_id):
        self._exec(
            "DELETE FROM hunt_category WHERE hunt_id = %s", (hunt_id,)
        )


class MySQLAdditionalSheetsDb(_MySQLBaseDb):
    TABLE_NAME = 'additional_sheets'

    def get_by_puzzle(self, puzzle_id):
        return self._fetch_all("SELECT * FROM additional_sheets WHERE puzzle_id = %s ", (puzzle_id,))

    def get_by_hunt(self, hunt_id):
        """Return the hunt's OWN working sheets -- those with no puzzle.

        A puzzle's sheets belong to the hunt transitively and are loaded through
        the puzzle (construct_puzzle -> get_additional_sheets); they are
        deliberately excluded here. Ordered by id so !list_sheets and the index
        !remove_sheet takes from it always agree.
        """
        rows = self._fetch_all(
            "SELECT * FROM additional_sheets"
            " WHERE hunt_id = %s AND puzzle_id IS NULL ORDER BY id ASC",
            (hunt_id,),
        )
        sheets = []
        for row in rows:
            sheets.append(self._sheet_from_row(row))
        return sheets

    _SHEET_FLAGS = ("on_solved_sheet", "solver_tab", "given_matching")

    @classmethod
    def _sheet_from_row(cls, row, *, every_attr=False) -> AdditionalSheetData:
        """An AdditionalSheetData from an additional_sheets row. Its flag columns
        are TINYINTs and arrive as ints: they are made bools here, the one place
        rows become sheets, so `sheet.given_matching is True` and a mock-safe
        `getattr(...) is True` both hold for a row read from the database.
        `every_attr` sets attributes the row lacks to None (the puzzle hydrator's
        old behaviour); otherwise they keep the dataclass default."""
        sheet = AdditionalSheetData()
        for attr in list(sheet.__dict__):
            if attr in row or every_attr:
                value = row.get(attr)
                setattr(sheet, attr, bool(value) if attr in cls._SHEET_FLAGS else value)
        return sheet

    def get_given_matching(self, puzzle_id):
        """Return the puzzle's given-answers matching tab (the extra sheet flagged
        given_matching, lowest id if several), or None (migration 082)."""
        row = self._fetch_one(
            "SELECT * FROM additional_sheets"
            " WHERE puzzle_id = %s AND given_matching = 1 ORDER BY id ASC LIMIT 1",
            (puzzle_id,),
        )
        if row is None:
            return None
        return self._sheet_from_row(row)

    def get_by_page_id(self, page_id):
        """Return the additional sheet occupying this tab, or None.

        Covers BOTH hunt-level working sheets and puzzle-owned extra sheets --
        unlike get_by_hunt, which deliberately excludes the latter. Used to prove
        a tab is not somebody's before the bot adopts it by name (D5).
        """
        return self._fetch_one(
            "SELECT * FROM additional_sheets WHERE google_page_id = %s LIMIT 1",
            (str(page_id),),
        )

    def get_names_by_ids(self, sheet_ids):
        """Return a {sheet_id: puzzle_name} map for the given ids, in one query.

        Mirrors MySQLPuzzleJsonDb.get_names_by_ids -- rendering a table calls this
        once for the whole batch rather than once per row.
        """
        ids = [int(i) for i in sheet_ids if i]
        if not ids:
            return {}
        placeholders = ", ".join(["%s"] * len(ids))
        rows = self._fetch_all(
            f"SELECT id, puzzle_name FROM additional_sheets WHERE id IN ({placeholders})",
            tuple(ids),
        )
        return {r["id"]: r["puzzle_name"] for r in rows}

    def ignore_file_tab(self, spreadsheet_id, page_id):
        """Remember a solver tab someone removed from the list, so the files-mode
        tab poller does not register it again (migration 074)."""
        self._exec(
            "INSERT IGNORE INTO ignored_file_tabs (google_sheet_id, google_page_id) VALUES (%s, %s)",
            (str(spreadsheet_id), str(page_id)),
        )

    def ignored_file_tabs(self, spreadsheet_id):
        """The page ids of *spreadsheet_id*'s solver tabs removed from the list."""
        rows = self._fetch_all(
            "SELECT google_page_id FROM ignored_file_tabs WHERE google_sheet_id = %s",
            (str(spreadsheet_id),),
        )
        return {str(r["google_page_id"]) for r in rows}

    def files_with_ignored_tabs(self, spreadsheet_ids) -> set:
        """Those of *spreadsheet_ids* a tab was once taken off the list in."""
        ids = [str(i) for i in spreadsheet_ids if i]
        if not ids:
            return set()
        rows = self._fetch_all(
            "SELECT DISTINCT google_sheet_id FROM ignored_file_tabs WHERE google_sheet_id IN ("
            + ", ".join(["%s"] * len(ids)) + ")", tuple(ids))
        return {r["google_sheet_id"] for r in rows}


class MySQLRollupJsonDb(_MySQLBaseDb):
    TABLE_NAME = 'rollups'

    def get_by_attr(self, **kwargs):
        """Retrieve a Rollup by attribute (e.g. round_id=). Last attr wins."""
        keyword, value = kwargs.popitem()
        if keyword:
            row = self._fetch_one(
                f"SELECT * FROM `{self.TABLE_NAME}` WHERE `{keyword}` = %s ORDER BY `id` ASC LIMIT 1",
                (value,),
            )
            if row:
                return RollupData.import_dict(row)
            return None

    def get_all_from_hunt(self, hunt_id) -> List[RollupData]:
        rows = self._fetch_all(f"SELECT * FROM `{self.TABLE_NAME}` WHERE `hunt_id` = %s", (hunt_id,))
        return [RollupData.import_dict(row) for row in rows]

class PriorityRows(NamedTuple):
    """PuzzleJsonDb.priority_rows: plain rows, one list a table."""
    puzzles: list[dict]
    groups: list[dict]
    tags: list[dict]
    answers: list[dict]
    placements: list[dict]


class MySQLPuzzleJsonDb(_MySQLBaseDb):
    TABLE_NAME = 'puzzles'
    # voice_channel_id: written only by set_voice_channel (a stale PuzzleData
    # saved whole must not clear it, or its voice channel is never cleaned up).
    SPECIAL_ATTR = ['tags', 'additional_sheets', 'tag_edges', 'is_target', 'is_minimeta',
                    'voice_channel_id', 'answers', 'answers_dirty', 'given_answers', 'mini_of',
                    'mini_group_id', 'given_ready', 'shared_file', 'sheet_moved_once',
                    'solve_line', 'priority', 'priority_kept']

    def construct_puzzle(self, row):
        return self.construct_puzzles([row])[0]

    def construct_puzzles(self, rows) -> List[PuzzleData]:
        """Hydrate many rows in a fixed 6 queries, not 6 *per row* (T5).

        The per-puzzle path ran get_tags/get_additional_sheets/get_is_target/
        get_is_minimeta for every row, so a 100-puzzle hunt cost ~400 sequential
        round-trips -- and these are synchronous calls on the gateway thread, so
        the event loop is blocked for all of them. The list paths below all come
        through here; the six hydrators (tags, additional sheets, is_target,
        is_minimeta, mini_of, answers) fan the whole batch into one IN (...) query each.
        """
        puzzles = [PuzzleData.import_dict(row) for row in rows]
        if not puzzles:
            return puzzles
        self._hydrate_tags(puzzles)
        self._hydrate_additional_sheets(puzzles)
        self._hydrate_is_target(puzzles)
        self._hydrate_is_minimeta(puzzles)
        self._hydrate_mini_of(puzzles)
        self._hydrate_shared_file(puzzles)
        self._hydrate_answers(puzzles)
        return puzzles

    def claim_ipn_alert(self, channel_id) -> bool:
        """True once, ever, for a puzzle's channel (a mini's thread included): records
        that 26 has had its alert there (migration 075). False for a channel no puzzle
        owns, or one already alerted. One statement, so two 26s at once fire once
        (INSERT IGNORE: rowcount is 1 for a new row, 0 when it was already there)."""
        cursor = self.mydb.cursor()
        try:
            cursor.execute(
                "INSERT IGNORE INTO ipn_alerts (channel_id) "
                "SELECT channel_id FROM puzzles WHERE channel_id = %s LIMIT 1",
                (int(channel_id),))
            return cursor.rowcount == 1
        finally:
            cursor.close()

    def get(self, guild_id, puzzle_id, round_id, hunt_id) -> PuzzleData:
        """Retrieve single puzzle from database"""
        row = self._fetch_one(
            "SELECT * FROM puzzles WHERE channel_id = %s ORDER BY `id` ASC LIMIT 1", (puzzle_id,))
        if row:
            return self.construct_puzzle(row)
        raise MissingPuzzleError(f"Unable to find puzzle {puzzle_id} for {round_id}")

    def get_by_attr(self,**kwargs):
        """Retrieve puzzle by attribute.  Only first sent attribute processed"""
        keyword, value = kwargs.popitem()
        if keyword:
            row = self._fetch_one(
                f"SELECT * FROM `{self.TABLE_NAME}` WHERE `{keyword}` = %s ORDER BY `id` ASC LIMIT 1", (value,))
            if row:
                return self.construct_puzzle(row)
            logger.info(f"Unable to find puzzle for {keyword} - {value}")
            return None

    def mark_given_ready(self, puzzle_id):
        """Record that a mini's own tab is laid out for given answers (migration
        083). The only writer of `given_ready`, and it only ever sets it: commit()
        skips the column (SPECIAL_ATTR), so a stale PuzzleData saved whole cannot
        put it back to 0 and send header writes to the wrong column."""
        self._exec("UPDATE `puzzles` SET `given_ready` = 1 WHERE `id` = %s", (puzzle_id,))

    def set_priority(self, puzzle_id: int, priority: Optional[str], kept: bool) -> None:
        """Record (or clear, with None) what a person set (migration 098). *kept*:
        set while all the puzzle feeds was solved, so it is shown all the same.
        Its own UPDATE: commit() skips both columns (SPECIAL_ATTR)."""
        self._exec("UPDATE `puzzles` SET `priority` = %s, `priority_kept` = %s WHERE `id` = %s",
                   (priority or None, int(kept), puzzle_id))

    def clear_priority_kept(self, puzzle_id: int) -> None:
        """The puzzle has been tagged to another meta: what was set earlier no
        longer says it is wanted although all it feeds is solved."""
        self._exec("UPDATE `puzzles` SET `priority_kept` = 0 WHERE `id` = %s", (puzzle_id,))

    def priority_rows(self, hunt_id: int) -> "PriorityRows":
        """The hunt's rows that bot/core/priority_facts.py reads, children included:
        five light queries, and no hydration."""
        return PriorityRows(
            puzzles=self._fetch_all(
                "SELECT p.id, p.name, p.solved, p.priority, p.priority_kept, p.expected_answers,"
                " (SELECT sg.target_puzzle_id FROM tags st JOIN tag_group sg ON sg.id = st.tag_group_id"
                "  WHERE st.puzzle_id = p.id AND st.edge_type = 'subpuzzle'"
                "  ORDER BY st.tag_group_id LIMIT 1) AS parent"
                " FROM puzzles p WHERE p.hunt_id = %s", (hunt_id,)),
            groups=self._fetch_all(
                "SELECT id, name, target_puzzle_id, priority FROM tag_group"
                " WHERE hunt_id = %s AND COALESCE(type, '') <> 'Minimeta'", (hunt_id,)),
            tags=self._fetch_all(
                "SELECT tags.puzzle_id, tags.tag_group_id, tags.edge_type FROM tags"
                " JOIN puzzles p ON p.id = tags.puzzle_id"
                f" WHERE p.hunt_id = %s AND {_VISIBLE_TAG}", (hunt_id,)),
            answers=self._fetch_all(
                "SELECT a.id, a.puzzle_id, a.feeds_nothing FROM puzzle_answers a"
                " JOIN puzzles p ON p.id = a.puzzle_id"
                " WHERE p.hunt_id = %s AND a.`given` = 0", (hunt_id,)),
            placements=self._fetch_all(
                "SELECT ap.answer_id, ap.tag_group_id FROM answer_placements ap"
                " JOIN puzzle_answers a ON a.id = ap.answer_id"
                " JOIN puzzles p ON p.id = a.puzzle_id"
                " WHERE p.hunt_id = %s AND a.`given` = 0", (hunt_id,)))

    def set_voice_channel(self, puzzle_id, channel_id):
        """Store (or clear, with None) a puzzle's voice channel. A single narrow
        UPDATE: a full commit() of a stale object could overwrite concurrent edits
        (see the docstring on commit)."""
        self._exec("UPDATE `puzzles` SET `voice_channel_id` = %s WHERE `id` = %s",
                   (channel_id, puzzle_id))

    def voice_channel_id(self, puzzle_id):
        """The stored voice channel id of the puzzle (None if unset or no such
        puzzle). A narrow read so a caller holding a stale PuzzleData can check."""
        row = self._fetch_one(
            "SELECT `voice_channel_id` FROM `puzzles` WHERE `id` = %s", (puzzle_id,))
        return row["voice_channel_id"] if row else None

    def is_solved(self, puzzle_id) -> bool:
        """The puzzle's current solved flag (False if no such puzzle). Narrow read."""
        row = self._fetch_one("SELECT `solved` FROM `puzzles` WHERE `id` = %s", (puzzle_id,))
        return bool(row and row["solved"])

    def stored_expected_answers(self, puzzle_id) -> Optional[int]:
        """The puzzle's committed expected_answers (None if no such puzzle).
        Narrow read: what is written, whatever an in-memory object says."""
        row = self._fetch_one(
            "SELECT `expected_answers` FROM `puzzles` WHERE `id` = %s", (puzzle_id,))
        return int(row["expected_answers"]) if row else None

    def channel_id_for_voice(self, voice_channel_id):
        """The text channel id of the puzzle whose voice channel is
        *voice_channel_id*, or None. One narrow, indexed query and no hydration:
        called for every voice join/leave in the guild. Silent (no log)."""
        row = self._fetch_one(
            "SELECT `channel_id` FROM `puzzles` WHERE `voice_channel_id` = %s LIMIT 1",
            (voice_channel_id,))
        return row["channel_id"] if row else None

    def voice_due(self, cutoff: datetime.datetime) -> List[PuzzleData]:
        """Solved puzzles in live hunts that still hold a voice channel and were
        solved at or before *cutoff* (naive UTC). solve_time is cleared on unsolve,
        so an unsolved puzzle never matches."""
        rows = self._fetch_all(
            "SELECT puzzles.* FROM puzzles JOIN hunts ON puzzles.hunt_id = hunts.id "
            "WHERE hunts.archived = 0 AND puzzles.voice_channel_id IS NOT NULL "
            "AND puzzles.voice_channel_id <> 0 AND puzzles.solved = 1 "
            "AND puzzles.solve_time IS NOT NULL AND puzzles.solve_time <= %s",
            (cutoff,))
        return self.construct_puzzles(rows)

    def with_voice(self, hunt_id) -> List[PuzzleData]:
        """Every puzzle of the hunt that has a voice channel id."""
        rows = self._fetch_all(
            "SELECT puzzles.* FROM puzzles WHERE hunt_id = %s "
            "AND voice_channel_id IS NOT NULL AND voice_channel_id <> 0", (hunt_id,))
        return self.construct_puzzles(rows)

    def get_solved_by_channel_ids(self, channel_ids) -> dict:
        """Return {channel_id: solved} for puzzles whose channel is one of
        *channel_ids*; channels with no puzzle row are absent. One query, no
        hydration — for callers that only need to sort channels (tidy)."""
        ids = list(channel_ids)
        if not ids:
            return {}
        placeholders = ",".join(["%s"] * len(ids))
        rows = self._fetch_all(
            f"SELECT channel_id, solved FROM `{self.TABLE_NAME}` "
            f"WHERE channel_id IN ({placeholders})", tuple(ids))
        return {int(row["channel_id"]): bool(row["solved"]) for row in rows}

    def get_names_by_ids(self, ids) -> dict:
        """Return {puzzle_id: name} for the given ids, skipping unknown ids.

        A single query with no construct_puzzle hydration — for callers that only
        need names (e.g. resolve_puzzle_names), not full PuzzleData objects.
        """
        ids = list(ids)
        if not ids:
            return {}
        placeholders = ",".join(["%s"] * len(ids))
        rows = self._fetch_all(f"SELECT id, name FROM `{self.TABLE_NAME}` WHERE id IN ({placeholders})", tuple(ids))
        return {row["id"]: row["name"] for row in rows}

    def get_all_from_hunt(self, hunt_id) -> List[PuzzleData]:
        """Retrieve all puzzles from database"""
        rows = self._fetch_all("SELECT puzzles.* FROM puzzles "
                       "WHERE hunt_id = %s", (hunt_id,))
        return self.construct_puzzles(rows)

    def get_all_from_tag_group(self, tag_group_id) -> List[PuzzleData]:
        """Retrieve all puzzles from database"""
        rows = self._fetch_all(
            "SELECT puzzles.* FROM puzzles WHERE puzzles.id IN "
            f"(SELECT puzzle_id FROM tags WHERE tag_group_id = %s AND {_VISIBLE_TAG})",
            (tag_group_id,),
        )
        return PuzzleData.sort_by_puzzle_start(self.construct_puzzles(rows))

    def count_subpuzzles(self, tag_group_id: int) -> int:
        """How many puzzles are `subpuzzle`-tagged into this group."""
        row = self._fetch_one(
            "SELECT COUNT(*) AS n FROM tags WHERE tag_group_id = %s AND edge_type = 'subpuzzle'",
            (tag_group_id,))
        return int(row["n"]) if row else 0

    def get_subpuzzle_group_id(self, puzzle_id: int) -> Optional[int]:
        """The group this puzzle is `subpuzzle`-tagged into, or None."""
        row = self._fetch_one(
            "SELECT tag_group_id FROM tags WHERE puzzle_id = %s AND edge_type = 'subpuzzle' "
            "ORDER BY tag_group_id ASC LIMIT 1", (puzzle_id,))
        return row["tag_group_id"] if row else None

    def get_file_owner(self, google_sheet_id: str):
        """The puzzle whose own spreadsheet (files mode) this is, or None. A
        minimeta's file also holds its minis' tabs, so the minis are skipped."""
        if not google_sheet_id:
            return None
        rows = self._fetch_all(
            "SELECT * FROM puzzles WHERE google_sheet_id = %s "
            f"AND NOT {is_mini_sql('puzzles')} "
            "ORDER BY id ASC LIMIT 1",
            (google_sheet_id,),
        )
        puzzles = self.construct_puzzles(rows)
        return puzzles[0] if puzzles else None

    def get_stranded_mini_parents(self) -> list:
        """[(hunt id, parent id)] of every puzzle that has a mini whose tab is in
        the other spreadsheet from its own: tabs hunts only (neither has a file
        of its own), hunts that have a solved spreadsheet and are not archived.
        What sync_stranded_minis puts right when the bot starts. Oldest first."""
        rows = self._fetch_all(
            "SELECT DISTINCT p.hunt_id AS hunt_id, p.id AS parent_id"
            f" FROM puzzles m JOIN puzzles p ON p.id = {mini_parent_sql('m')}"
            " JOIN hunts h ON h.id = p.hunt_id"
            " WHERE COALESCE(m.google_page_id, '') <> '' AND COALESCE(p.google_page_id, '') <> ''"
            " AND COALESCE(m.google_sheet_id, '') = '' AND COALESCE(p.google_sheet_id, '') = ''"
            " AND COALESCE(m.on_solved_sheet, 0) <> COALESCE(p.on_solved_sheet, 0)"
            " AND COALESCE(h.solved_sheet_id, '') <> '' AND COALESCE(h.archived, 0) = 0"
            " ORDER BY p.hunt_id ASC, p.id ASC")
        return [(row['hunt_id'], row['parent_id']) for row in rows]

    def get_minis(self, parent_id: int):
        """The minis of *parent_id*: puzzles `subpuzzle`-tagged into any group that
        targets it."""
        rows = self._fetch_all(
            "SELECT * FROM puzzles WHERE id IN (SELECT st.puzzle_id FROM tags st "
            "JOIN tag_group sg ON sg.id = st.tag_group_id "
            "WHERE st.edge_type = 'subpuzzle' AND sg.target_puzzle_id = %s) ORDER BY id ASC",
            (parent_id,),
        )
        return self.construct_puzzles(rows)

    def get_subpuzzle_members(self, tag_group_id: int) -> List[PuzzleData]:
        """The puzzles `subpuzzle`-tagged into that group, oldest first."""
        rows = self._fetch_all(
            "SELECT * FROM puzzles WHERE id IN (SELECT puzzle_id FROM tags "
            "WHERE tag_group_id = %s AND edge_type = 'subpuzzle') ORDER BY id ASC",
            (tag_group_id,),
        )
        return self.construct_puzzles(rows)

    # Table-specific signature; never called through a base-typed reference.
    def check_duplicates_in_hunt(self, name, hunt_id, exclude_puzzle_id=None) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        # Names only. Two names that clean to the same CHANNEL name ("General" /
        # "General!!") are not duplicates: create/rename ask about that clash and
        # take a -N channel name (on_channel_clash). This used to also refuse a
        # name whose clean form equalled another puzzle's stored channel_name,
        # which pre-empted that prompt -- and only sometimes, since a stored
        # channel name may carry a -N suffix or a glyph prefix.
        #
        # Minis are left out, both ways (user, 2026-12-13): the rule exists to
        # stop two people adding the SAME puzzle twice, and a mini called
        # "Crossword" inside one puzzle is not a second copy of a puzzle called
        # "Crossword". So a mini's name never blocks a puzzle's, and a mini being
        # renamed (exclude_puzzle_id names a mini) is never blocked. Minis have no
        # duplicate rule among themselves either.
        query = ("SELECT 1 FROM puzzles WHERE puzzles.name = %s AND puzzles.hunt_id = %s "
                 f"AND NOT {is_mini_sql('puzzles')}")
        params = [name, hunt_id]
        if exclude_puzzle_id is not None:
            # A rename must not clash with the puzzle being renamed (its own row):
            # adding punctuation/emoji to a name would otherwise look like a duplicate.
            query += (" AND puzzles.id != %s AND NOT EXISTS (SELECT 1 FROM tags xt "
                      "WHERE xt.puzzle_id = %s AND xt.edge_type = 'subpuzzle')")
            params += [exclude_puzzle_id, exclude_puzzle_id]
        query += " LIMIT 1"
        row = self._fetch_one(query, tuple(params))
        return row is not None

    def find_in_group_by_names(self, tag_group_id: int, names: list[str]) -> List[PuzzleData]:
        """The group's members (minis left out) called any of *names*, oldest
        first. The column collation does the case/accent folding, as for the
        duplicate-name rule (check_duplicates_in_hunt)."""
        marks = ",".join(["%s"] * len(names))
        rows = self._fetch_all(
            "SELECT puzzles.* FROM puzzles WHERE puzzles.id IN "
            f"(SELECT puzzle_id FROM tags WHERE tag_group_id = %s AND {_VISIBLE_TAG}) "
            f"AND puzzles.name IN ({marks}) AND NOT {is_mini_sql('puzzles')} ORDER BY puzzles.id",
            (tag_group_id, *names),
        )
        return self.construct_puzzles(rows)

    def find_top_level_by_name(self, hunt_id: int, name: str):
        """The hunt's top-level (non-mini) puzzle called *name*, or None.
        The column collation does the case/accent folding."""
        row = self._fetch_one(
            "SELECT * FROM puzzles WHERE hunt_id = %s AND name = %s "
            f"AND NOT {is_mini_sql('puzzles')} ORDER BY id LIMIT 1",
            (hunt_id, name),
        )
        return self.construct_puzzle(row) if row else None

    @staticmethod
    def _placeholders(count: int) -> str:
        return ", ".join(["%s"] * count)

    def _hydrate_tags(self, puzzles):
        by_id = {p.id: p for p in puzzles}
        rows = self._fetch_all(
            "SELECT tags.puzzle_id, tags.tag_group_id, tags.edge_type FROM tags"
            f" WHERE puzzle_id IN ({self._placeholders(len(by_id))}) AND {_VISIBLE_TAG}",
            tuple(by_id),
        )
        for row in rows:
            puzzle = by_id[row['puzzle_id']]
            gid = row['tag_group_id']
            if gid not in puzzle.tags:
                puzzle.tags.append(gid)
            puzzle.tag_edges.setdefault(gid, set()).add(row['edge_type'] or "feeds")

    def _hydrate_additional_sheets(self, puzzles):
        by_id = {p.id: p for p in puzzles}
        rows = self._fetch_all(
            "SELECT * FROM additional_sheets"
            f" WHERE puzzle_id IN ({self._placeholders(len(by_id))})"
            " ORDER BY id ASC",
            tuple(by_id),
        )
        for row in rows:
            by_id[row['puzzle_id']].additional_sheets.append(
                MySQLAdditionalSheetsDb._sheet_from_row(row, every_attr=True))

    def _hydrate_shared_file(self, puzzles):
        """Derive shared_file: True iff the spreadsheet the puzzle names is a
        group's file (a sheet_files row of kind 'group' in its hunt). No query
        at all when no puzzle in the batch names a spreadsheet (every tabs
        hunt)."""
        named = {(p.hunt_id, p.google_sheet_id) for p in puzzles if p.google_sheet_id}
        if not named:
            return
        ids = sorted({sheet_id for _, sheet_id in named})
        rows = self._fetch_all(
            "SELECT hunt_id, spreadsheet_id FROM sheet_files WHERE kind = 'group'"
            f" AND spreadsheet_id IN ({self._placeholders(len(ids))})", tuple(ids))
        shared = {(row['hunt_id'], row['spreadsheet_id']) for row in rows}
        for puzzle in puzzles:
            puzzle.shared_file = bool(puzzle.google_sheet_id) and (
                puzzle.hunt_id, puzzle.google_sheet_id) in shared

    def mark_sheet_moved_once(self, puzzle_id, moved: bool = True) -> None:
        """Record that a puzzle's sheet has been moved (migration 090), or
        clear it (its last feed tag was removed, so it may move again). The
        only writer: commit() skips the column (SPECIAL_ATTR)."""
        self._exec("UPDATE `puzzles` SET `sheet_moved_once` = %s WHERE `id` = %s",
                   (1 if moved else 0, puzzle_id))

    def _hydrate_is_target(self, puzzles):
        """Derive is-target: True iff some tag_group targets this puzzle.

        Eager-loaded here (the single read seam) so is-meta reads stay free
        attribute accesses. Lookup on tag_group.target_puzzle_id."""
        by_id = {p.id: p for p in puzzles}
        rows = self._fetch_all(
            "SELECT DISTINCT target_puzzle_id FROM tag_group"
            f" WHERE target_puzzle_id IN ({self._placeholders(len(by_id))})"
            " AND COALESCE(type, '') <> 'Minimeta'",
            tuple(by_id),
        )
        targeted = {row['target_puzzle_id'] for row in rows}
        for pid, puzzle in by_id.items():
            puzzle.is_target = pid in targeted

    def _hydrate_is_minimeta(self, puzzles):
        """Derive is-minimeta: True iff some group targeting this puzzle has a
        `subpuzzle` member (i.e. it has minis).

        Eager-loaded here, the single read seam, so is-minimeta reads stay free
        attribute accesses (e.g. _header_shift needs it to offset solution/progress
        writes)."""
        by_id = {p.id: p for p in puzzles}
        rows = self._fetch_all(
            "SELECT DISTINCT sg.target_puzzle_id FROM tag_group sg"
            " JOIN tags st ON st.tag_group_id = sg.id AND st.edge_type = 'subpuzzle'"
            f" WHERE sg.target_puzzle_id IN ({self._placeholders(len(by_id))})",
            tuple(by_id),
        )
        parents = {row['target_puzzle_id'] for row in rows}
        for pid, puzzle in by_id.items():
            puzzle.is_minimeta = pid in parents

    def _hydrate_mini_of(self, puzzles):
        """Set mini_of / mini_group_id from each puzzle's `subpuzzle` tag (the lowest
        group id if, against the rules, there are several)."""
        by_id = {p.id: p for p in puzzles}
        rows = self._fetch_all(
            "SELECT st.puzzle_id, st.tag_group_id, sg.target_puzzle_id FROM tags st"
            " JOIN tag_group sg ON sg.id = st.tag_group_id"
            f" WHERE st.edge_type = 'subpuzzle' AND st.puzzle_id IN ({self._placeholders(len(by_id))})"
            " ORDER BY st.tag_group_id DESC",
            tuple(by_id),
        )
        for row in rows:  # descending, so the lowest group id is written last and wins
            puzzle = by_id[row['puzzle_id']]
            puzzle.mini_of = row['target_puzzle_id']
            puzzle.mini_group_id = row['tag_group_id']

    def _hydrate_answers(self, puzzles):
        """Load puzzle_answers onto every puzzle in one IN (...) query, ordered by
        (position, id). A puzzle with no rows gets [] (never None: None means "not
        loaded"), and answers_dirty stays False. Rows marked `given` (migration 081)
        go to given_answers, never to answers."""
        by_id = {p.id: p for p in puzzles}
        for puzzle in puzzles:
            puzzle.answers = []
            puzzle.given_answers = []
        rows = self._fetch_all(
            "SELECT id, puzzle_id, answer, position, feeds_nothing, `given`, created_by,"
            " created_at"
            " FROM puzzle_answers"
            f" WHERE puzzle_id IN ({self._placeholders(len(by_id))})"
            " ORDER BY position, id",
            tuple(by_id),
        )
        for row in rows:
            created_at = row['created_at']
            if created_at is not None:
                created_at = created_at.replace(tzinfo=datetime.timezone.utc)
            owner = by_id[row['puzzle_id']]
            (owner.given_answers if row['given'] else owner.answers).append(AnswerData(
                id=row['id'], answer=row['answer'], position=row['position'],
                feeds_nothing=bool(row['feeds_nothing']), created_by=row['created_by'],
                created_at=created_at,
            ))
        by_answer = {a.id: a for p in puzzles for a in (*p.answers, *p.given_answers)}
        if not by_answer:
            return
        # Both kinds of answer are read here on purpose: by_answer holds own and given.
        for row in self._fetch_all(
            "SELECT ap.answer_id, ap.tag_group_id FROM answer_placements ap"
            " JOIN puzzle_answers a ON a.id = ap.answer_id"
            f" WHERE a.puzzle_id IN ({self._placeholders(len(by_id))})",
            tuple(by_id),
        ):
            # An answer inserted between the two SELECTs isn't in by_answer: skip it.
            answer = by_answer.get(row['answer_id'])
            if answer is not None:
                answer.placements.append(row['tag_group_id'])
        for ans in by_answer.values():
            ans.placements.sort()

    # --- given answers (migration 081): rows with `given` = 1, handed out by the
    # puzzle. Every statement below names `given`, so an own answer can never be read,
    # rewritten or deleted through these.

    @staticmethod
    def _answer_from_row(row) -> AnswerData:
        created_at = row['created_at']
        if created_at is not None:
            created_at = created_at.replace(tzinfo=datetime.timezone.utc)
        return AnswerData(
            id=row['id'], answer=row['answer'], position=row['position'],
            feeds_nothing=bool(row['feeds_nothing']), created_by=row['created_by'],
            created_at=created_at,
        )

    def get_given_answers(self, puzzle_id: int) -> List[AnswerData]:
        """The puzzle's given answers, in (position, id) order, each WITH its placements
        (hidden group ids, sorted, as _hydrate_answers fills them). One query more
        than the answers: the placements, scoped through the same given rows."""
        rows = self._fetch_all(
            "SELECT id, answer, position, feeds_nothing, created_by, created_at"
            " FROM puzzle_answers WHERE puzzle_id = %s AND `given` = 1"
            " ORDER BY position, id",
            (puzzle_id,),
        )
        answers = [self._answer_from_row(r) for r in rows]
        if answers:
            by_id = {a.id: a for a in answers}
            for row in self._fetch_all(
                "SELECT ap.answer_id, ap.tag_group_id FROM answer_placements ap"
                " JOIN puzzle_answers a ON a.id = ap.answer_id"
                " WHERE a.puzzle_id = %s AND a.`given` = 1",
                (puzzle_id,),
            ):
                answer = by_id.get(row['answer_id'])
                if answer is not None:
                    answer.placements.append(row['tag_group_id'])
            for a in answers:
                a.placements.sort()
        return answers

    def add_given_answers(self, puzzle_id: int, texts: List[str],
                          by: Optional[str]) -> List[AnswerData]:
        """Append given answers, numbered on from the puzzle's highest GIVEN position
        (own answers' positions are a separate sequence). Each row is one INSERT ...
        SELECT, so its position is computed in the same statement that writes it."""
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        ids = []
        for text in texts:
            cursor = self.mydb.dict_cursor()
            try:
                cursor.execute(
                    "INSERT INTO puzzle_answers"
                    " (puzzle_id, answer, position, feeds_nothing, `given`, created_by,"
                    " created_at)"
                    " SELECT %s, %s, COALESCE(MAX(position), 0) + 1, 0, 1, %s, %s"
                    " FROM puzzle_answers WHERE puzzle_id = %s AND `given` = 1",
                    (puzzle_id, text, by, now, puzzle_id),
                )
                ids.append(cursor.lastrowid)
            finally:
                cursor.close()
        if not ids:
            return []
        rows = self._fetch_all(
            "SELECT id, answer, position, feeds_nothing, created_by, created_at"
            " FROM puzzle_answers"
            f" WHERE puzzle_id = %s AND `given` = 1 AND id IN ({self._placeholders(len(ids))})"
            " ORDER BY position, id",
            (puzzle_id, *ids),
        )
        return [self._answer_from_row(r) for r in rows]

    def update_given_answer(self, puzzle_id: int, answer_id: int, text: str) -> bool:
        """Reword one given answer. False when the row is not a given answer of this
        puzzle (another puzzle's, an own answer's, or gone); a same-text edit is True."""
        if self._fetch_one(
            "SELECT 1 FROM puzzle_answers WHERE id = %s AND puzzle_id = %s AND `given` = 1",
            (answer_id, puzzle_id),
        ) is None:
            return False
        self._exec(
            "UPDATE puzzle_answers SET answer = %s"
            " WHERE id = %s AND puzzle_id = %s AND `given` = 1",
            (text, answer_id, puzzle_id),
        )
        return True

    def delete_given_answer(self, puzzle_id: int, answer_id: int) -> bool:
        """Delete one given answer; False when it is not a given answer of this puzzle."""
        cursor = self.mydb.cursor()
        try:
            cursor.execute(
                "DELETE FROM puzzle_answers WHERE id = %s AND puzzle_id = %s AND `given` = 1",
                (answer_id, puzzle_id),
            )
            return cursor.rowcount > 0
        finally:
            cursor.close()

    # --- placements of a given answer (on a mini's hidden group). Direct writers: the
    # puzzle commit() reconcile only handles the puzzle's own answers. Each statement is
    # scoped through puzzle_answers on the parent's puzzle_id and `given` = 1.

    def _given_row(self, puzzle_id: int, answer_id: int):
        """The given answer's feeds_nothing row, or None when it is not a given answer
        of this puzzle."""
        return self._fetch_one(
            "SELECT feeds_nothing FROM puzzle_answers"
            " WHERE id = %s AND puzzle_id = %s AND `given` = 1",
            (answer_id, puzzle_id),
        )

    def _delete_given_placements(self, puzzle_id: int, answer_id: int,
                                 only_group_id: Optional[int] = None,
                                 except_group_id: Optional[int] = None) -> int:
        """Delete placements of one given answer (all, one group, or all but one);
        returns the rows removed."""
        sql = ("DELETE FROM answer_placements WHERE answer_id IN"
               " (SELECT id FROM puzzle_answers WHERE id = %s AND puzzle_id = %s AND `given` = 1)")
        params: list = [answer_id, puzzle_id]
        if only_group_id is not None:
            sql += " AND tag_group_id = %s"
            params.append(only_group_id)
        if except_group_id is not None:
            sql += " AND tag_group_id <> %s"
            params.append(except_group_id)
        cursor = self.mydb.cursor()
        try:
            cursor.execute(sql, tuple(params))
            return cursor.rowcount
        finally:
            cursor.close()

    def place_given(self, puzzle_id: int, answer_id: int, group_id: int, *, only: bool) -> bool:
        """Place a given answer on *group_id* (a mini's hidden group); with *only*, drop
        its other placements. Clears feeds_nothing. True if anything changed; False
        (nothing written) when it is not a given answer of this puzzle."""
        row = self._given_row(puzzle_id, answer_id)
        if row is None:
            return False
        changed = False
        if only and self._delete_given_placements(
                puzzle_id, answer_id, except_group_id=group_id):
            changed = True
        if self._fetch_one(
            "SELECT 1 FROM answer_placements ap JOIN puzzle_answers a ON a.id = ap.answer_id"
            " WHERE ap.answer_id = %s AND ap.tag_group_id = %s"
            " AND a.puzzle_id = %s AND a.`given` = 1",
            (answer_id, group_id, puzzle_id),
        ) is None:
            self._exec(
                "INSERT INTO answer_placements (answer_id, tag_group_id)"
                " SELECT id, %s FROM puzzle_answers"
                " WHERE id = %s AND puzzle_id = %s AND `given` = 1",
                (group_id, answer_id, puzzle_id),
            )
            changed = True
        if row['feeds_nothing']:
            self._exec(
                "UPDATE puzzle_answers SET feeds_nothing = 0"
                " WHERE id = %s AND puzzle_id = %s AND `given` = 1",
                (answer_id, puzzle_id),
            )
            changed = True
        return changed

    def unplace_given(self, puzzle_id: int, answer_id: int, group_id: int) -> bool:
        """Remove one placement of a given answer; False if there was none (or the
        answer is not a given answer of this puzzle)."""
        return self._delete_given_placements(puzzle_id, answer_id, only_group_id=group_id) > 0

    def clear_given_placements(self, puzzle_id: int, answer_id: int) -> int:
        """Remove every placement of a given answer; returns the rows removed."""
        return self._delete_given_placements(puzzle_id, answer_id)

    def set_given_feeds_nothing(self, puzzle_id: int, answer_id: int, on: bool) -> bool:
        """Mark a given answer as feeding nothing (which also removes its placements),
        or unmark it (which restores nothing). False when it is not a given answer of
        this puzzle."""
        if self._given_row(puzzle_id, answer_id) is None:
            return False
        if on:
            self._delete_given_placements(puzzle_id, answer_id)
        self._exec(
            "UPDATE puzzle_answers SET feeds_nothing = %s"
            " WHERE id = %s AND puzzle_id = %s AND `given` = 1",
            (1 if on else 0, answer_id, puzzle_id),
        )
        return True

    def tag_puzzle_with_edge(self, puzzle_id, tag_group_id, edge_type):
        """Add one membership edge (idempotent). With migration 020's
        UNIQUE (tag_group_id, puzzle_id, edge_type), each edge is its own row, so a
        puzzle may hold several edges to one group."""
        self._exec(
            "INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s)"
            " ON DUPLICATE KEY UPDATE edge_type = VALUES(edge_type)",
            (tag_group_id, puzzle_id, edge_type),
        )

    def move_subpuzzle_tag(self, puzzle_id, tag_group_id) -> None:
        """Point the mini's one `subpuzzle` tag at *tag_group_id*, or give it one
        when it has none. The move is ONE statement on purpose: every statement
        autocommits on its own, so a delete followed by an insert left a moment
        (and, if the insert failed, a permanent state) with no tag, and a mini
        with no tag has no parent and is found by nothing."""
        cursor = self.mydb.cursor()
        try:
            cursor.execute(
                "UPDATE tags SET tag_group_id = %s WHERE puzzle_id = %s AND edge_type = 'subpuzzle'",
                (tag_group_id, puzzle_id))
            if cursor.rowcount:
                return
            # Not moved: either it is already there (an UPDATE to the same value
            # changes no row) or it has no tag. The insert is idempotent for both.
        finally:
            cursor.close()
        self.tag_puzzle_with_edge(puzzle_id, tag_group_id, "subpuzzle")

    def delete_tag(self, puzzle_id, tag_group_id):
        """Delete all membership edges for the pair (remove whole membership), except
        a hidden `subpuzzle` row: a mini keeps its parent link while it also holds a
        visible edge into the same group."""
        self._exec(
            "DELETE FROM tags WHERE puzzle_id = %s AND tag_group_id = %s AND edge_type <> 'subpuzzle'",
            (puzzle_id, tag_group_id),
        )

    def delete_tag_edge(self, puzzle_id, tag_group_id, edge_type):
        """Delete a single typed edge row (leaves the pair's other edges intact)."""
        self._exec(
            "DELETE FROM tags WHERE puzzle_id = %s AND tag_group_id = %s AND edge_type = %s",
            (puzzle_id, tag_group_id, edge_type),
        )

    def bulk_update_edge_type(self, tag_group_id, new_edge):
        """Convert members' feeds/informs/none edges to new_edge for a group, without
        creating duplicate (tag_group_id, puzzle_id, new_edge) rows. The target's
        'target' self-edge is left untouched here (bulk_re_edge re-pins it).

        INSERT first, DELETE second, deliberately. Every statement autocommits on its
        own (see MySQLReconnector), so with the old DELETE-then-INSERT order a failure
        between the two destroyed the group's entire membership. In this order the
        worst case is a member briefly holding both its old edge and the new one --
        visible, harmless, and fixed by re-running the conversion.

        Not expressible as a single UPDATE: migration 020's
        UNIQUE (tag_group_id, puzzle_id, edge_type) is violated when a member already
        holds new_edge alongside an old edge -- hence also the edge_type <> new_edge
        clause on the DELETE, which stops it removing what the INSERT just wrote.
        """
        cursor = self.mydb.dict_cursor()
        try:
            # Puzzles that currently contribute (feeds/informs/none) to this group.
            cursor.execute(
                "SELECT DISTINCT puzzle_id FROM tags "
                "WHERE tag_group_id = %s AND edge_type IN ('feeds','informs','none')",
                (tag_group_id,),
            )
            pids = [r["puzzle_id"] for r in cursor.fetchall() or []]
            if pids:
                placeholders = ",".join(["%s"] * len(pids))
                cursor.executemany(
                    "INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE edge_type = VALUES(edge_type)",
                    [(tag_group_id, pid, new_edge) for pid in pids],
                )
                cursor.execute(
                    f"DELETE FROM tags WHERE tag_group_id = %s "
                    f"AND edge_type IN ('feeds','informs','none') "
                    f"AND edge_type <> %s "
                    f"AND puzzle_id IN ({placeholders})",
                    (tag_group_id, new_edge, *pids),
                )
        finally:
            cursor.close()

    def commit(self, puzzle, /):
        """Write the puzzle row, then reconcile its membership edges to match
        puzzle.tag_edges.

        NOT atomic, and cannot be made so without a transaction: the base-row UPDATE
        and the tag INSERT/DELETEs are separate autocommitting statements (see
        MySQLReconnector -- autocommit is on, so commit() is a no-op). A failure
        between them leaves the row updated and the edges stale.

        That is tolerated deliberately. The failure mode is self-correcting -- the
        next commit of the same puzzle re-diffs the edges and converges -- unlike
        bulk_update_edge_type, whose old ordering could destroy membership outright
        and which was reordered rather than left to chance.

        Note tags/tag_edges are in SPECIAL_ATTR, so the generic UPDATE skips them:
        the diff below is the ONLY thing that persists membership. Mutating
        puzzle.tags without puzzle.tag_edges (via add_edge/remove_edge) writes
        nothing.

        puzzle.answers (puzzle_answers rows) is reconciled the same way -- delete the
        rows not in the list, UPDATE rows with id > 0, INSERT rows with id 0 -- and
        with the same caveat: non-atomic, self-correcting on the next dirty commit.
        It runs ONLY when `answers is not None and answers_dirty`. Gated so that an
        ordinary commit costs no extra queries, and so a stale or unloaded object
        (answers None, or a snapshot that never set the flag) cannot delete answers
        another writer added since it was read.
        """
        super(MySQLPuzzleJsonDb, self).commit(puzzle)
        cursor = self.mydb.dict_cursor()
        cursor.execute(
            f"SELECT tag_group_id, edge_type FROM tags WHERE puzzle_id = %s AND {_VISIBLE_TAG}",
            (puzzle.id,),
        )
        db_pairs = {(r['tag_group_id'], r['edge_type']) for r in cursor.fetchall() or []}
        mem_pairs = {
            (gid, edge)
            for gid, edges in puzzle.tag_edges.items()
            for edge in edges
        }
        for gid, edge in db_pairs - mem_pairs:
            cursor.execute(
                "DELETE FROM tags WHERE puzzle_id = %s AND tag_group_id = %s AND edge_type = %s",
                (puzzle.id, gid, edge),
            )
        for gid, edge in mem_pairs - db_pairs:
            cursor.execute(
                "INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s, %s, %s) "
                "ON DUPLICATE KEY UPDATE edge_type = VALUES(edge_type)",
                (gid, puzzle.id, edge),
            )
        # Answers reconcile: gated on the dirty flag (see docstring); non-atomic,
        # self-correcting on the next dirty commit, like the tags diff above.
        if puzzle.answers is not None and puzzle.answers_dirty:
            keep = [a.id for a in puzzle.answers if a.id > 0]
            if keep:
                cursor.execute(
                    "DELETE FROM puzzle_answers WHERE puzzle_id = %s AND `given` = 0"
                    f" AND id NOT IN ({self._placeholders(len(keep))})",
                    (puzzle.id, *keep),
                )
            else:
                cursor.execute(
                    "DELETE FROM puzzle_answers WHERE puzzle_id = %s AND `given` = 0",
                    (puzzle.id,))
            now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
            for ans in puzzle.answers:
                if ans.id > 0:
                    cursor.execute(
                        "UPDATE puzzle_answers SET answer = %s, position = %s, feeds_nothing = %s"
                        " WHERE id = %s AND puzzle_id = %s AND `given` = 0",
                        (ans.answer, ans.position, ans.feeds_nothing, ans.id, puzzle.id),
                    )
                else:
                    created = ans.created_at
                    if created is None:
                        created = now
                    elif created.tzinfo is not None:
                        created = created.astimezone(datetime.timezone.utc).replace(tzinfo=None)
                    cursor.execute(
                        "INSERT INTO puzzle_answers"
                        " (puzzle_id, answer, position, feeds_nothing, `given`, created_by, created_at)"
                        " VALUES (%s, %s, %s, %s, 0, %s, %s)",
                        (puzzle.id, ans.answer, ans.position, ans.feeds_nothing,
                         ans.created_by, created),
                    )
                    ans.id = cursor.lastrowid
            # Placements: after the loop so every ans.id > 0. Deleted answers lose
            # theirs by FK cascade.
            ids = [a.id for a in puzzle.answers]
            if ids:
                cursor.execute(
                    "SELECT answer_id, tag_group_id FROM answer_placements"
                    f" WHERE answer_id IN ({self._placeholders(len(ids))})",
                    tuple(ids),
                )
                current = {(r['answer_id'], r['tag_group_id']) for r in cursor.fetchall()}
                wanted = {(a.id, g) for a in puzzle.answers for g in a.placements}
                for aid, gid in current - wanted:
                    cursor.execute(
                        "DELETE FROM answer_placements WHERE answer_id = %s AND tag_group_id = %s",
                        (aid, gid),
                    )
                to_insert = wanted - current
                # A placement on a group deleted since this object was loaded
                # (its rows already cascaded away) is dropped, not an FK error.
                gids = sorted({g for _, g in to_insert})
                if gids:
                    cursor.execute(
                        "SELECT id FROM tag_group"
                        f" WHERE id IN ({self._placeholders(len(gids))})",
                        tuple(gids),
                    )
                    live = {r['id'] for r in cursor.fetchall()}
                    to_insert = {(aid, g) for aid, g in to_insert if g in live}
                for aid, gid in sorted(to_insert):
                    cursor.execute(
                        "INSERT INTO answer_placements (answer_id, tag_group_id) VALUES (%s, %s)",
                        (aid, gid),
                    )
            puzzle.answers_dirty = False
        cursor.close()

    def delete(self, puzzle_id, /):
        super(MySQLPuzzleJsonDb, self).delete(puzzle_id)
        self._exec("DELETE FROM tags WHERE puzzle_id = %s", (puzzle_id,))

class MySQLChannelActivityDb(_MySQLBaseDb):
    TABLE_NAME = 'channel_activity'

    def record(self, channel_id, guild_id, at, author_name):
        """Upsert the most recent human (non-bot) message seen in a channel."""
        self._exec(
            "INSERT INTO channel_activity "
            "(channel_id, guild_id, last_human_message_at, last_author_name) "
            "VALUES (%s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE "
            "guild_id=VALUES(guild_id), "
            "last_human_message_at=VALUES(last_human_message_at), "
            "last_author_name=VALUES(last_author_name)",
            (channel_id, guild_id, at, author_name),
        )

class MySQLPuzzleActivityDb(_MySQLBaseDb):
    """Per-puzzle activity in 5-minute slots (puzzle_activity_slots, migration 052).

    Each write looks the puzzle up with a plain SELECT, then INSERTs VALUES. Not
    INSERT ... SELECT: under InnoDB REPEATABLE READ that takes shared locks on
    every puzzles row it scans (channel_id / google_sheet_id are unindexed), once
    per human message, holding up concurrent solves and creates. A plain SELECT is
    a lock-free consistent read. A channel or file that belongs to no puzzle
    writes nothing.
    """
    TABLE_NAME = 'puzzle_activity_slots'

    def _bump(self, column, value, at, update, kind):
        slot = slot_start(at)
        # The hunt's uid rides along for the activity metric's hunt label (one
        # read, still a plain lock-free SELECT). Column qualified: hunts has a
        # google_sheet_id too.
        rows = self._fetch_all(
            "SELECT puzzles.id, puzzles.hunt_id, hunts.uid AS hunt_uid FROM puzzles "
            "LEFT JOIN hunts ON hunts.id = puzzles.hunt_id "
            f"WHERE puzzles.{column} = %s", (value,))
        for row in rows:
            self._exec(
                "INSERT INTO puzzle_activity_slots (puzzle_id, slot_start, chat_count, sheet_edited) "
                f"VALUES (%s, %s, %s, %s) ON DUPLICATE KEY UPDATE {update}",
                (row["id"], slot, 1 if column == "channel_id" else 0,
                 1 if column == "google_sheet_id" else 0),
            )
            # Only messages/edits that land on a puzzle count.
            _count_activity(kind, row)

    def add_chat(self, channel_id, at):
        """Count one human message in ``channel_id``'s puzzle, in ``at``'s slot."""
        self._bump("channel_id", channel_id, at, "chat_count = chat_count + 1", "chat")

    def mark_sheet_edited(self, google_sheet_id, at):
        """Mark ``at``'s slot edited for the puzzle whose own spreadsheet this is."""
        if not google_sheet_id:
            return
        self._bump("google_sheet_id", google_sheet_id, at, "sheet_edited = 1", "sheet_edit")

    def hunts_with_folders(self):
        """(hunt_id, drive_folder_id, guild_snowflake, hunt_uid) for every live
        hunt that has a Drive folder (whatever its mode: the folder is where
        puzzles' own files are). The last two ride along for metric attribution (one query)."""
        rows = self._fetch_all(
            "SELECT hunts.id, hunts.drive_folder_id, hunts.uid, "
            "guilds.guild_id AS guild_snowflake FROM hunts "
            "LEFT JOIN guilds ON hunts.guild_id = guilds.id "
            "WHERE hunts.archived = 0 AND hunts.drive_folder_id <> ''")
        return [(r["id"], r["drive_folder_id"], r["guild_snowflake"],
                 usage.hunt_row_label(r)) for r in rows]

class MySQLSheetMoveDb(_MySQLBaseDb):
    """Tab moves the bot makes later, or has made (sheet_moves, migrations 086,
    088 and 089), and the stubs left behind by a move.

    A stub row also carries the old place's unfinished work: old_pages (a JSON
    list of the original tab ids still to remove) and clear_at (when to try
    next). Both are NULL once the old tabs are known to be gone.

    A row is PENDING while done_at and cancelled_at are both NULL. Times are
    stored as naive UTC; an aware datetime is converted on the way in. Each
    method is one or two plain statements, safe to call from a worker thread.
    """
    TABLE_NAME = 'sheet_moves'
    _PENDING = "done_at IS NULL AND cancelled_at IS NULL"

    @staticmethod
    def _utc(at):
        if at.tzinfo is not None:
            return at.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return at

    def _run(self, sql, params=()):
        """Execute a write and return (lastrowid, rowcount). rowcount counts
        rows CHANGED, which is what every caller here wants: each UPDATE sets a
        column that was NULL, or always differs."""
        cursor = self.mydb.cursor()
        try:
            cursor.execute(sql, params)
            return int(cursor.lastrowid or 0), int(cursor.rowcount or 0)
        finally:
            cursor.close()

    def schedule(self, hunt_id, puzzle_id, kind, from_sheet_id, from_page_id, due_at, *,
                 from_kind: str = "", replace: bool = True, old_pages=None,
                 clear_at=None) -> int:
        """Ask for *puzzle_id*'s tab to be moved at *due_at* (or, for a stub,
        removed then). A pending row of the same kind for that puzzle is
        cancelled first, so a puzzle never has two; *replace* False keeps it (a
        puzzle moved twice inside the hour has two stubs). *from_kind* is the
        sheet_files kind of the spreadsheet named. A stub names the original
        tabs still to remove from its spreadsheet (*old_pages*: ids, or
        sheet_moves.page_entries with their fingerprints) and when to
        try (*clear_at*). Returns the new row's id."""
        due_at = self._utc(due_at)
        if replace:
            self.cancel_pending(puzzle_id, kind, due_at)
        pages = [p if isinstance(p, dict) else str(p) for p in old_pages or []]
        move_id, _ = self._run(
            "INSERT INTO sheet_moves (hunt_id, puzzle_id, kind, from_sheet_id, from_page_id, "
            "from_kind, old_pages, due_at, clear_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (hunt_id, puzzle_id, kind, from_sheet_id or "", str(from_page_id or ""),
             from_kind or "", json.dumps(pages) if pages else None, due_at,
             self._utc(clear_at) if pages and clear_at is not None else None))
        return int(move_id)

    def get(self, move_id):
        """One row as it is now, or None: the worker reads a stub again once it
        holds the puzzle's lock, since the row it was handed may be stale."""
        return self._fetch_one(
            "SELECT id, hunt_id, puzzle_id, kind, from_sheet_id, from_page_id, from_kind, "
            "old_pages, due_at, clear_at, attempts, done_at, cancelled_at "
            "FROM sheet_moves WHERE id = %s", (move_id,))

    def cleared(self, move_id, stub_page_id) -> None:
        """A stub's old tabs are known to be gone: nothing is left to remove but
        the stub itself (*stub_page_id*, '' when none was written). The count
        of failed tries starts again for that."""
        self._run("UPDATE sheet_moves SET from_page_id = %s, old_pages = NULL, clear_at = NULL, "
                  "attempts = 0 WHERE id = %s", (str(stub_page_id or ""), move_id))

    def retry_clear_at(self, move_id, clear_at) -> None:
        """Removing a stub's old tabs failed: try again at *clear_at*, and
        count the attempt."""
        self._run("UPDATE sheet_moves SET clear_at = %s, attempts = attempts + 1 WHERE id = %s",
                  (self._utc(clear_at), move_id))

    def bring_forward(self, move_id, due_at) -> None:
        """Make a pending row due at *due_at* (a stub in a place its puzzle
        has come back to is removed now, not when its hour is up)."""
        self._run("UPDATE sheet_moves SET due_at = %s WHERE id = %s",
                  (self._utc(due_at), move_id))

    def record_done(self, hunt_id, puzzle_id, kind, from_sheet_id, from_page_id, from_kind,
                    to_sheet_id, to_page_id, at) -> int:
        """Record a move that has already happened: where *puzzle_id*'s tab was
        and where it went. Never pending, so never due, and it cancels nothing.
        The by-sheet lookup reads these to answer an old address. Returns the
        new row's id."""
        at = self._utc(at)
        move_id, _ = self._run(
            "INSERT INTO sheet_moves (hunt_id, puzzle_id, kind, from_sheet_id, from_page_id, "
            "from_kind, to_sheet_id, to_page_id, due_at, done_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (hunt_id, puzzle_id, kind, from_sheet_id or "", str(from_page_id or ""),
             from_kind or "", to_sheet_id or "", str(to_page_id or ""), at, at))
        return int(move_id)

    def pending_stubs(self, puzzle_id) -> list:
        """*puzzle_id*'s stubs that are still in place, newest first."""
        return self._fetch_all(
            "SELECT id, hunt_id, puzzle_id, kind, from_sheet_id, from_page_id, from_kind, "
            f"old_pages, due_at, clear_at, attempts FROM sheet_moves WHERE puzzle_id = %s AND kind = 'stub' "
            f"AND {self._PENDING} ORDER BY id DESC", (puzzle_id,))

    def pending_stubs_in_hunt(self, hunt_id) -> list:
        """Every stub still in place in *hunt_id* (reconcile expects them)."""
        return self._fetch_all(
            "SELECT id, puzzle_id, from_sheet_id, from_page_id, from_kind, old_pages, due_at "
            "FROM sheet_moves "
            f"WHERE hunt_id = %s AND kind = 'stub' AND {self._PENDING} ORDER BY id", (hunt_id,))

    def overdue_in_hunt(self, hunt_id, before) -> list:
        """Pending rows of *hunt_id* whose time came before *before* and that
        are still not done: a delayed solve move, or a note or old tabs still
        to remove, that the worker has not managed. Oldest first. Reconcile
        reports these."""
        before = self._utc(before)
        return self._fetch_all(
            "SELECT id, puzzle_id, kind, from_sheet_id, due_at, clear_at, attempts "
            f"FROM sheet_moves WHERE hunt_id = %s AND {self._PENDING} "
            "AND LEAST(due_at, COALESCE(clear_at, due_at)) <= %s ORDER BY id",
            (hunt_id, before))

    def set_from_page(self, move_id, page_id) -> None:
        """Save a stub's tab id, known only once the tab has been written."""
        self._run("UPDATE sheet_moves SET from_page_id = %s WHERE id = %s",
                  (str(page_id or ""), move_id))

    def set_old_pages(self, move_id, entries) -> None:
        """Save the tabs a stub still has to remove again, with new
        fingerprints (sheet_moves.page_entries)."""
        self._run("UPDATE sheet_moves SET old_pages = %s WHERE id = %s",
                  (json.dumps(entries), move_id))

    def cancel_pending(self, puzzle_id, kind, at) -> int:
        """Cancel *puzzle_id*'s pending moves of *kind*. Returns how many."""
        _, count = self._run(
            f"UPDATE sheet_moves SET cancelled_at = %s WHERE puzzle_id = %s AND kind = %s AND {self._PENDING}",
            (self._utc(at), puzzle_id, kind))
        return int(count)

    def due(self, now, limit: int = 20) -> list:
        """Pending moves whose time has come, oldest first. A stub is also due
        while it has old tabs to remove and the time to try has come, and at
        once when its puzzle has been deleted (nobody is left to send on, so
        the note does not wait out its hour). Not a retired file's note, which
        waits with the others in that file; and after a failed try a deleted
        puzzle's note waits for its retry time like any other."""
        now = self._utc(now)
        return self._fetch_all(
            "SELECT id, hunt_id, puzzle_id, kind, from_sheet_id, from_page_id, from_kind, "
            f"old_pages, due_at, clear_at, attempts FROM sheet_moves WHERE {self._PENDING} "
            "AND (due_at <= %s OR clear_at <= %s OR (kind = 'stub' AND puzzle_id IS NULL "
            "AND from_kind <> 'retired' AND attempts = 0)) "
            "ORDER BY LEAST(due_at, COALESCE(clear_at, due_at)), id LIMIT %s",
            (now, now, int(limit)))

    def mark_done(self, move_id, to_sheet_id, to_page_id, at) -> None:
        self._run("UPDATE sheet_moves SET done_at = %s, to_sheet_id = %s, to_page_id = %s WHERE id = %s",
                  (self._utc(at), to_sheet_id or "", str(to_page_id or ""), move_id))

    def mark_cancelled(self, move_id, at) -> None:
        self._run("UPDATE sheet_moves SET cancelled_at = %s WHERE id = %s", (self._utc(at), move_id))

    def retry_at(self, move_id, due_at) -> None:
        """A try failed: do it again at *due_at*, and count the attempt."""
        self._run("UPDATE sheet_moves SET due_at = %s, attempts = attempts + 1 WHERE id = %s",
                  (self._utc(due_at), move_id))

    def rekind_from(self, hunt_id, spreadsheet_id, old_kind, new_kind) -> int:
        """Every row of *hunt_id* that left *spreadsheet_id* recorded as
        *old_kind* now says *new_kind*. A puzzle's own file that becomes a
        group's file: its old addresses are matched on spreadsheet AND tab from
        then on, and no stub row can take the whole file. Returns how many."""
        _, count = self._run(
            "UPDATE sheet_moves SET from_kind = %s "
            "WHERE hunt_id = %s AND from_sheet_id = %s AND from_kind = %s",
            (new_kind, hunt_id, spreadsheet_id, old_kind))
        return int(count)


class MySQLSheetFileDb(_MySQLBaseDb):
    """The spreadsheets the bot manages for a hunt (sheet_files, migration 087).

    Three kinds are DERIVED from columns that already exist, and sync_hunt makes
    the rows match them: 'hunt' (hunts.google_sheet_id), 'solved'
    (hunts.solved_sheet_id) and 'own' (a puzzle's own file,
    puzzles.google_sheet_id; minis share their parent's). A 'group' row (a
    group's file, a later stage) is not derived from anything: sync_hunt never
    adds, changes or removes one, and a spreadsheet that has one is never also
    recorded as a puzzle's own file.
    """
    TABLE_NAME = 'sheet_files'
    HUNT, SOLVED, OWN, GROUP = "hunt", "solved", "own", "group"

    def _desired(self, hunt_id) -> dict:
        """{spreadsheet_id: kind} as the hunt's and its puzzles' columns say."""
        hunt = self._fetch_one(
            "SELECT google_sheet_id, solved_sheet_id FROM hunts WHERE id = %s", (hunt_id,))
        if hunt is None:
            return {}
        desired = {}
        for row in self._fetch_all(
                "SELECT DISTINCT google_sheet_id FROM puzzles "
                "WHERE hunt_id = %s AND google_sheet_id <> ''", (hunt_id,)):
            desired[row["google_sheet_id"]] = self.OWN
        # The hunt's own two win over a puzzle recorded on them, main over solved.
        if hunt["solved_sheet_id"]:
            desired[hunt["solved_sheet_id"]] = self.SOLVED
        if hunt["google_sheet_id"]:
            desired[hunt["google_sheet_id"]] = self.HUNT
        return desired

    def sync_hunt(self, hunt_id) -> tuple:
        """Make *hunt_id*'s derived rows match its columns. Safe to repeat.
        Returns (rows added, rows removed)."""
        desired = self._desired(hunt_id)
        existing = {r["spreadsheet_id"]: r for r in self._fetch_all(
            "SELECT id, spreadsheet_id, kind FROM sheet_files WHERE hunt_id = %s", (hunt_id,))}
        added = removed = 0
        for spreadsheet_id, row in existing.items():
            if row["kind"] == self.GROUP:
                continue
            if desired.get(spreadsheet_id) != row["kind"]:
                self._exec("DELETE FROM sheet_files WHERE id = %s", (row["id"],))
                removed += 1
        for spreadsheet_id, kind in desired.items():
            row = existing.get(spreadsheet_id)
            if row is not None and (row["kind"] == self.GROUP or row["kind"] == kind):
                continue
            self._exec(
                "INSERT IGNORE INTO sheet_files (hunt_id, spreadsheet_id, kind) VALUES (%s, %s, %s)",
                (hunt_id, spreadsheet_id, kind))
            added += 1
        return added, removed

    def kind_of(self, hunt_id, spreadsheet_id):
        """The kind of *spreadsheet_id* in *hunt_id*, or None if it has no row."""
        if not spreadsheet_id:
            return None
        row = self._fetch_one(
            "SELECT kind FROM sheet_files WHERE hunt_id = %s AND spreadsheet_id = %s",
            (hunt_id, spreadsheet_id))
        return None if row is None else row["kind"]

    def for_hunt(self, hunt_id) -> list:
        return self._fetch_all(
            "SELECT spreadsheet_id, kind FROM sheet_files WHERE hunt_id = %s ORDER BY id",
            (hunt_id,))

    # -- A group's file (stage 4, migration 090) --------------------------------

    def row_of(self, hunt_id, spreadsheet_id):
        """The whole row for *spreadsheet_id* in *hunt_id*, or None."""
        if not spreadsheet_id:
            return None
        return self._fetch_one(
            "SELECT id, hunt_id, spreadsheet_id, kind, forming_group_id, in_solved_folder, "
            "last_edit_at, notes_page_id FROM sheet_files WHERE hunt_id = %s AND spreadsheet_id = %s",
            (hunt_id, spreadsheet_id))

    def group_files(self, hunt_id) -> list:
        """Every group's file of *hunt_id*, as row_of rows, oldest first."""
        return self._fetch_all(
            "SELECT id, hunt_id, spreadsheet_id, kind, forming_group_id, in_solved_folder, "
            "last_edit_at, notes_page_id FROM sheet_files WHERE hunt_id = %s AND kind = 'group' ORDER BY id",
            (hunt_id,))

    def make_group(self, hunt_id, spreadsheet_id, forming_group_id, in_solved_folder) -> None:
        """*spreadsheet_id* is a group's file from now on, formed by
        *forming_group_id*: its row (a puzzle's 'own' file until now, or none)
        becomes kind 'group'. A row that is already a group's file is left as
        it is, forming group included."""
        self._exec(
            "INSERT INTO sheet_files (hunt_id, spreadsheet_id, kind, forming_group_id, "
            "in_solved_folder) VALUES (%s, %s, 'group', %s, %s) "
            "ON DUPLICATE KEY UPDATE "
            "forming_group_id = IF(kind = 'group', forming_group_id, VALUES(forming_group_id)), "
            "in_solved_folder = IF(kind = 'group', in_solved_folder, VALUES(in_solved_folder)), "
            "kind = 'group'",
            (hunt_id, spreadsheet_id, forming_group_id, 1 if in_solved_folder else 0))

    def set_notes_page(self, hunt_id, spreadsheet_id, page_id) -> None:
        """Record a group file's notes tab (migration 092): the tab a plain
        group's file is made with, which stays first."""
        self._exec("UPDATE sheet_files SET notes_page_id = %s "
                   "WHERE hunt_id = %s AND spreadsheet_id = %s AND kind = 'group'",
                   (str(page_id or ""), hunt_id, spreadsheet_id))

    def set_forming_group(self, hunt_id, spreadsheet_id, group_id) -> None:
        self._exec("UPDATE sheet_files SET forming_group_id = %s "
                   "WHERE hunt_id = %s AND spreadsheet_id = %s AND kind = 'group'",
                   (group_id, hunt_id, spreadsheet_id))

    def set_in_solved_folder(self, hunt_id, spreadsheet_id, in_solved: bool) -> None:
        self._exec("UPDATE sheet_files SET in_solved_folder = %s "
                   "WHERE hunt_id = %s AND spreadsheet_id = %s AND kind = 'group'",
                   (1 if in_solved else 0, hunt_id, spreadsheet_id))

    def drop_group(self, hunt_id, spreadsheet_id) -> None:
        """Forget a group's file nobody names any more. The spreadsheet itself
        is not touched. sync_hunt then records it again as a puzzle's own file
        if a puzzle still names it."""
        self._exec("DELETE FROM sheet_files WHERE hunt_id = %s AND spreadsheet_id = %s "
                   "AND kind = 'group'", (hunt_id, spreadsheet_id))

    def mark_edited(self, spreadsheet_id, at) -> bool:
        """A person edited *spreadsheet_id* at *at*: if it is a group's file,
        record it and return True (the edit is the file's, not one puzzle's).
        False for anything else. Never moves the time backwards."""
        if not spreadsheet_id:
            return False
        if at.tzinfo is not None:
            at = at.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        row = self._fetch_one(
            "SELECT 1 FROM sheet_files WHERE spreadsheet_id = %s AND kind = 'group' LIMIT 1",
            (spreadsheet_id,))
        if row is None:
            return False
        self._exec("UPDATE sheet_files SET last_edit_at = %s WHERE spreadsheet_id = %s "
                   "AND kind = 'group' AND (last_edit_at IS NULL OR last_edit_at < %s)",
                   (at, spreadsheet_id, at))
        return True

    def live_hunt_ids(self) -> list:
        return [r["id"] for r in self._fetch_all(
            "SELECT id FROM hunts WHERE COALESCE(archived, 0) = 0 ORDER BY id")]


_UNSET: Any = object()  # sentinel: "argument not provided" (distinct from None)


class MySQLMessageDb(_MySQLBaseDb):
    TABLE_NAME = 'messages'

    def write(self, *, id, channel_id, guild_id, author_id, author_name,
              author_avatar, kind, content, reference_id, created_at, embeds=None):
        """Insert a captured message. Idempotent on the Discord message id.

        `embeds` is a JSON string (normalized embed payload) or None."""
        self._exec(
            "INSERT INTO messages "
            "(id, channel_id, guild_id, author_id, author_name, author_avatar, "
            " kind, content, embeds, reference_id, created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE content=VALUES(content), embeds=VALUES(embeds)",
            (id, channel_id, guild_id, author_id, author_name, author_avatar,
             kind, content, embeds, reference_id, created_at),
        )

    def mark_edited(self, id, content, edited_at, embeds: Optional[str] = _UNSET):
        """Update a message's content/timestamp. `embeds` is only rewritten when a
        value is passed (a content-only edit leaves any captured embeds intact)."""
        if embeds is _UNSET:
            self._exec(
                "UPDATE messages SET content=%s, edited_at=%s WHERE id=%s",
                (content, edited_at, id),
            )
        else:
            self._exec(
                "UPDATE messages SET content=%s, embeds=%s, edited_at=%s WHERE id=%s",
                (content, embeds, edited_at, id),
            )

    def channel_has_messages(self, channel_id) -> bool:
        """True if any message is already stored for the channel. Used by the
        bridge to identify (and skip) the first welcome/info embed."""
        row = self._fetch_one(
            "SELECT 1 FROM messages WHERE channel_id=%s LIMIT 1", (channel_id,)
        )
        return row is not None

    def delete_message(self, id) -> list:
        """Hard-delete a message. Returns the local_path values its attachments had
        (relative paths) so the caller can unlink the bytes.

        One statement: migration 037's FK (message_attachments.message_id ->
        messages.id ON DELETE CASCADE) removes the attachment rows, so there is no
        two-statement window in which a failure could destroy them and leave the
        message. The paths are read first because the rows are gone afterwards, and
        returned only if the DELETE succeeded -- if it raises, the exception
        propagates and the caller never gets paths for files whose rows still exist.
        """
        rows = self._fetch_all(
            "SELECT local_path FROM message_attachments WHERE message_id=%s", (id,)
        )
        self._exec("DELETE FROM messages WHERE id=%s", (id,))
        return [r["local_path"] for r in rows if r.get("local_path")]

    def add_attachment(self, *, id, message_id, filename, content_type, size, source_url):
        self._exec(
            "INSERT INTO message_attachments "
            "(id, message_id, filename, content_type, size, source_url, download_status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE source_url=VALUES(source_url)",
            (id, message_id, filename, content_type, size, source_url, 0),
        )

    def set_attachment_local(self, id, local_path, download_status):
        self._exec(
            "UPDATE message_attachments SET local_path=%s, download_status=%s WHERE id=%s",
            (local_path, download_status, id),
        )


class MySQLEvidenceDb(_MySQLBaseDb):
    TABLE_NAME = 'evidence_items'

    def log(self, hunt_id: int, source_puzzle_id, note: str,
            media_id=None, source_sheet_id=None,
            source_region_id=None) -> 'EvidenceData':
        """Insert one evidence item and return it.

        source_puzzle_id may be None: evidence can belong to the hunt rather
        than to any one puzzle. media_id may be None: evidence can be text only.
        source_sheet_id names a hunt-level working sheet as the provenance;
        source_region_id names a region drawn on a canvas.
        """
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "INSERT INTO evidence_items"
                " (hunt_id, source_puzzle_id, note, media_id, source_sheet_id,"
                "  source_region_id, created_at)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (hunt_id, source_puzzle_id, note, media_id, source_sheet_id,
                 source_region_id, now),
            )
            new_id = cursor.lastrowid
        finally:
            cursor.close()
        e = EvidenceData()
        e.id = new_id or 0
        e.hunt_id = hunt_id
        e.source_puzzle_id = source_puzzle_id
        e.note = note
        e.media_id = media_id
        e.source_sheet_id = source_sheet_id
        e.source_region_id = source_region_id
        # Match import_dict's tzinfo-reattachment so a freshly-logged item and one
        # read back from the DB serialize identically (#33).
        e.created_at = now.replace(tzinfo=datetime.timezone.utc)
        return e

    def delete_by_region(self, region_id: int) -> None:
        """Remove the evidence row(s) an informs-region spawned.

        Called by canvas.py when a link's role changes, its target changes, or it
        is cleared. The FK cascade covers deleting the region itself; this covers
        the cases where the region survives but its link does not.
        """
        self._exec(
            "DELETE FROM evidence_items WHERE source_region_id = %s", (region_id,))

    def get_all(self, hunt_id: int, source_puzzle_id=None, target_puzzle_id=None):
        """Return evidence items for a hunt, optionally filtered."""
        where = ["hunt_id = %s"]
        params = [hunt_id]
        if source_puzzle_id is not None:
            where.append("source_puzzle_id = %s")
            params.append(source_puzzle_id)
        if target_puzzle_id == "unassigned":
            where.append("target_puzzle_id IS NULL")
        elif target_puzzle_id is not None:
            where.append("target_puzzle_id = %s")
            params.append(target_puzzle_id)
        sql = "SELECT * FROM evidence_items WHERE " + " AND ".join(where) + " ORDER BY created_at ASC"
        rows = self._fetch_all(sql, params)
        return [EvidenceData.import_dict(r) for r in rows]

    def get_image_evidence_for_puzzle(self, source_puzzle_id: int):
        """Evidence items with an image whose source is this puzzle, oldest first."""
        rows = self._fetch_all(
            "SELECT * FROM evidence_items WHERE source_puzzle_id = %s"
            " AND media_id IS NOT NULL ORDER BY created_at ASC, id ASC",
            (source_puzzle_id,))
        return [EvidenceData.import_dict(r) for r in rows]

    def get_by_id(self, item_id: int):
        """Return one EvidenceData by id, or None if missing."""
        row = self._fetch_one("SELECT * FROM evidence_items WHERE id = %s", (item_id,))
        return EvidenceData.import_dict(row) if row else None

    def set_target(self, item_id: int, target_puzzle_id):
        """Set or clear target_puzzle_id on an item. Returns updated EvidenceData."""
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "UPDATE evidence_items SET target_puzzle_id = %s WHERE id = %s",
                (target_puzzle_id, item_id),
            )
            cursor.execute("SELECT * FROM evidence_items WHERE id = %s", (item_id,))
            row = cursor.fetchone()
        finally:
            cursor.close()
        return EvidenceData.import_dict(row) if row else None

    def delete(self, item_id: int, /) -> None:
        """Delete an evidence item by id. No-op if the id does not exist."""
        self._exec("DELETE FROM evidence_items WHERE id = %s", (item_id,))

    def update_note(self, item_id: int, note: str):
        """Update the note text for an evidence item. Returns updated EvidenceData or None."""
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "UPDATE evidence_items SET note = %s WHERE id = %s",
                (note, item_id),
            )
            cursor.execute("SELECT * FROM evidence_items WHERE id = %s", (item_id,))
            row = cursor.fetchone()
        finally:
            cursor.close()
        return EvidenceData.import_dict(row) if row else None

    def set_used(self, item_id: int, used: Optional[bool]):
        """Mark an evidence item used (True), not used (False) or undecided (None).
        Returns the updated EvidenceData, or None if the item does not exist."""
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "UPDATE evidence_items SET used = %s WHERE id = %s",
                (None if used is None else int(used), item_id),
            )
            cursor.execute("SELECT * FROM evidence_items WHERE id = %s", (item_id,))
            row = cursor.fetchone()
        finally:
            cursor.close()
        return EvidenceData.import_dict(row) if row else None

    def update_media(self, item_id: int, media_id):
        """Point an evidence item at a different image. Returns it, or None.

        The previous media row and its file are deliberately left alone. That
        matches what already happens when an evidence item is deleted — nothing
        on this path garbage-collects media — and it means a replacement can
        never destroy the only copy of an image someone still wanted. media_id
        may be None, which detaches the image and leaves a text-only item.
        """
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "UPDATE evidence_items SET media_id = %s WHERE id = %s",
                (media_id, item_id),
            )
            cursor.execute("SELECT * FROM evidence_items WHERE id = %s", (item_id,))
            row = cursor.fetchone()
        finally:
            cursor.close()
        return EvidenceData.import_dict(row) if row else None


class MySQLMediaDb(_MySQLBaseDb):
    TABLE_NAME = 'media'

    def create(self, hunt_id: int, path: str, filename: str,
               content_type: str, size: int, origin: str,
               width: int = 0, height: int = 0,
               tile_status: str = "none") -> 'MediaData':
        """Insert one media row and return it.

        Dimensions are recorded for every image, tiled or not: they cost one
        cheap header read, and the frontend needs them to lay out a viewport
        before any bytes arrive.
        """
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "INSERT INTO media"
                " (hunt_id, path, filename, content_type, size, origin, created_at,"
                "  width, height, tile_status, tile_levels)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0)",
                (hunt_id, path, filename, content_type, size, origin, now,
                 width, height, tile_status),
            )
            new_id = cursor.lastrowid
        finally:
            cursor.close()
        m = MediaData()
        m.id = new_id or 0
        m.hunt_id = hunt_id
        m.path = path
        m.filename = filename
        m.content_type = content_type
        m.size = size
        m.origin = origin
        m.width = width
        m.height = height
        m.tile_status = tile_status
        m.tile_levels = 0
        # Match import_dict's tzinfo-reattachment so a freshly-created row and one
        # read back from the DB serialize identically (same as EvidenceData).
        m.created_at = now.replace(tzinfo=datetime.timezone.utc)
        return m

    def update_tiles(self, media_id: int, tile_status: str,
                     tile_levels: int = 0) -> None:
        """Move one row's pyramid state on.

        media_tiling is the only writer, which is what keeps the pyramid on disk
        and the row from drifting apart.
        """
        self._exec(
            "UPDATE media SET tile_status = %s, tile_levels = %s WHERE id = %s",
            (tile_status, tile_levels, media_id),
        )

    def update_caption(self, media_id: int, caption) -> None:
        """Set (or, with None, clear) one picture's caption."""
        self._exec("UPDATE media SET caption = %s WHERE id = %s", (caption, media_id))

    def captions(self, media_ids) -> dict:
        """{media id: caption} for the given ids that have one."""
        ids = sorted({int(i) for i in media_ids})
        if not ids:
            return {}
        rows = self._fetch_all(
            f"SELECT id, caption FROM media WHERE id IN ({','.join(['%s'] * len(ids))}) "
            "AND caption IS NOT NULL AND caption <> ''", tuple(ids))
        return {r["id"]: r["caption"] for r in rows}

    def puzzle_ids_using(self, media_id: int) -> list:
        """Every puzzle that shows this picture: as one of its own images, or as
        image evidence logged from it. Their pinned info lists it."""
        rows = self._fetch_all(
            "SELECT puzzle_id AS pid FROM puzzle_images WHERE media_id = %s "
            "UNION SELECT source_puzzle_id AS pid FROM evidence_items "
            "WHERE media_id = %s AND source_puzzle_id IS NOT NULL",
            (media_id, media_id))
        return sorted(r["pid"] for r in rows)

    def get_by_id(self, media_id: int):
        """Return one MediaData by id, or None if missing."""
        row = self._fetch_one("SELECT * FROM media WHERE id = %s", (media_id,))
        return MediaData.import_dict(row) if row else None

    def get_orphaned(self, hunt_id: int, older_than) -> list:
        """The hunt's media rows nothing points at, created before `older_than`.

        The five LEFT JOINs are every foreign key into `media` there is
        (evidence items, canvases, puzzle images, region crops, a piece's
        source image); a row is orphaned exactly when all five miss. `older_than` is a naive UTC
        datetime, matching how created_at is stored — media_ingest creates the
        row before its caller attaches it to anything, so a sweep with no age
        floor would delete images mid-upload.
        """
        rows = self._fetch_all(
            "SELECT m.* FROM media m"
            " LEFT JOIN evidence_items ei ON ei.media_id = m.id"
            " LEFT JOIN hunt_canvases hc ON hc.media_id = m.id"
            " LEFT JOIN puzzle_images pi ON pi.media_id = m.id"
            " LEFT JOIN canvas_regions cr ON cr.crop_media_id = m.id"
            " LEFT JOIN media_markup pm ON pm.piece_media_id = m.id"
            " WHERE m.hunt_id = %s AND m.created_at < %s"
            " AND ei.id IS NULL AND hc.id IS NULL"
            " AND pi.id IS NULL AND cr.id IS NULL AND pm.id IS NULL"
            " ORDER BY m.id",
            (hunt_id, older_than),
        )
        return [MediaData.import_dict(r) for r in rows]

    def delete_if_still_orphaned(self, media_id: int) -> int:
        """Delete this media row only if nothing references it, returning rowcount.

        get_orphaned derives a list; this re-checks the single row at the moment
        of deletion, closing the window in which a sweep's own iteration lets a
        newly-attached image be deleted anyway (C3). A 0 return means the row
        was claimed while the sweep was running and must be left alone -- files
        included.
        """
        cursor = self.mydb.cursor()
        try:
            cursor.execute(
                "DELETE FROM media WHERE id = %s"
                " AND NOT EXISTS (SELECT 1 FROM evidence_items ei WHERE ei.media_id = %s)"
                " AND NOT EXISTS (SELECT 1 FROM hunt_canvases hc WHERE hc.media_id = %s)"
                " AND NOT EXISTS (SELECT 1 FROM puzzle_images pi WHERE pi.media_id = %s)"
                " AND NOT EXISTS (SELECT 1 FROM canvas_regions cr WHERE cr.crop_media_id = %s)"
                " AND NOT EXISTS (SELECT 1 FROM media_markup pm WHERE pm.piece_media_id = %s)",
                (media_id, media_id, media_id, media_id, media_id, media_id),
            )
            return cursor.rowcount
        finally:
            cursor.close()


class MySQLHuntCanvasDb(_MySQLBaseDb):
    TABLE_NAME = 'hunt_canvases'

    def create(self, hunt_id: int, media_id: int, name: str,
               note=None) -> 'HuntCanvasData':
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "INSERT INTO hunt_canvases (hunt_id, media_id, name, note, created_at)"
                " VALUES (%s, %s, %s, %s, %s)",
                (hunt_id, media_id, name, note, now),
            )
            new_id = cursor.lastrowid
        finally:
            cursor.close()
        c = HuntCanvasData()
        c.id = new_id or 0
        c.hunt_id, c.media_id, c.name, c.note = hunt_id, media_id, name, note
        c.created_at = now.replace(tzinfo=datetime.timezone.utc)
        return c

    def get_by_id(self, canvas_id: int):
        row = self._fetch_one("SELECT * FROM hunt_canvases WHERE id = %s", (canvas_id,))
        return HuntCanvasData.import_dict(row) if row else None

    def get_by_hunt(self, hunt_id: int) -> list:
        rows = self._fetch_all(
            "SELECT * FROM hunt_canvases WHERE hunt_id = %s"
            " ORDER BY created_at, id", (hunt_id,))
        return [HuntCanvasData.import_dict(r) for r in rows]

    def update(self, canvas_id: int, name: str, note) -> None:
        self._exec(
            "UPDATE hunt_canvases SET name = %s, note = %s WHERE id = %s",
            (name, note, canvas_id))


def _region_display_name(row) -> str:
    """The label-else-canvas-else-filename chain for one joined region row.

    Module-level and pure so the branch order is testable without a database.
    See MySQLCanvasRegionDb.get_names_by_ids for why the chain runs this far.
    """
    label = (row.get("label") or "").strip()
    if label:
        return label
    canvas_name = (row.get("canvas_name") or "").strip()
    if canvas_name:
        return canvas_name
    filename = (row.get("filename") or "").strip()
    if filename:
        return f"Canvas ({filename})"
    return f"Canvas {row.get('canvas_id')}"


class MySQLCanvasRegionDb(_MySQLBaseDb):
    TABLE_NAME = 'canvas_regions'

    def create(self, canvas_id: int, shape: str, label: str = "", note=None,
               puzzle_id=None, role=None, crop_media_id=None) -> 'CanvasRegionData':
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "INSERT INTO canvas_regions"
                " (canvas_id, shape, label, note, puzzle_id, role, crop_media_id, created_at)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (canvas_id, shape, label, note, puzzle_id, role, crop_media_id, now),
            )
            new_id = cursor.lastrowid
        finally:
            cursor.close()
        r = CanvasRegionData()
        r.id = new_id or 0
        r.canvas_id, r.shape, r.label, r.note = canvas_id, shape, label, note
        r.puzzle_id, r.role = puzzle_id, role
        r.crop_media_id = crop_media_id
        r.created_at = now.replace(tzinfo=datetime.timezone.utc)
        return r

    def get_by_id(self, region_id: int):
        row = self._fetch_one("SELECT * FROM canvas_regions WHERE id = %s", (region_id,))
        return CanvasRegionData.import_dict(row) if row else None

    def get_by_canvas(self, canvas_id: int) -> list:
        rows = self._fetch_all(
            "SELECT * FROM canvas_regions WHERE canvas_id = %s"
            " ORDER BY created_at, id", (canvas_id,))
        return [CanvasRegionData.import_dict(r) for r in rows]

    def update(self, region_id: int, shape: str, label: str, note,
               puzzle_id, role, crop_media_id=None) -> None:
        self._exec(
            "UPDATE canvas_regions SET shape = %s, label = %s, note = %s,"
            " puzzle_id = %s, role = %s, crop_media_id = %s WHERE id = %s",
            (shape, label, note, puzzle_id, role, crop_media_id, region_id))

    def get_names_by_ids(self, region_ids) -> dict:
        """{region_id: display name} for rendered Source columns, in one query.

        The fallback chain is the region's label, then its canvas's name, then
        "Canvas (the image's filename)", then "Canvas <id>". It has to run past
        the canvas name because hunt_canvases.name defaults to '' and nothing
        forces a canvas to be renamed, so an unlabelled region on an unnamed
        canvas used to render as a BLANK Source cell — which reads as "no
        source" rather than "a source nobody bothered to name". The filename is
        what the uploader actually recognises the picture by.

        This joins rather than reading canvas_regions alone so the chain lives in
        one place instead of being repeated by every caller. The chain itself is
        composed here in Python rather than as a SQL CASE: the branch a given row
        lands on is then something a test can actually exercise.
        """
        ids = [int(i) for i in region_ids if i]
        if not ids:
            return {}
        placeholders = ", ".join(["%s"] * len(ids))
        rows = self._fetch_all(
            "SELECT r.id AS id, r.label AS label, r.canvas_id AS canvas_id,"
            " c.name AS canvas_name, m.filename AS filename"
            " FROM canvas_regions r"
            " JOIN hunt_canvases c ON c.id = r.canvas_id"
            # LEFT, though hunt_canvases.media_id is NOT NULL with an FK:
            # a row read in the gap of a cascading media delete would
            # otherwise drop out of the result set entirely and render as
            # "Region <id>" rather than as a canvas.
            " LEFT JOIN media m ON m.id = c.media_id"
            f" WHERE r.id IN ({placeholders})", tuple(ids))
        return {r["id"]: _region_display_name(r) for r in rows}


class MySQLPuzzleImageDb(_MySQLBaseDb):
    TABLE_NAME = 'puzzle_images'

    def create(self, puzzle_id: int, media_id: int, source_region_id=None,
               position: int = 0) -> 'PuzzleImageData':
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "INSERT INTO puzzle_images"
                " (puzzle_id, media_id, source_region_id, position, created_at)"
                " VALUES (%s, %s, %s, %s, %s)",
                (puzzle_id, media_id, source_region_id, position, now),
            )
            new_id = cursor.lastrowid
        finally:
            cursor.close()
        p = PuzzleImageData()
        p.id = new_id or 0
        p.puzzle_id, p.media_id = puzzle_id, media_id
        p.source_region_id, p.position = source_region_id, position
        p.created_at = now.replace(tzinfo=datetime.timezone.utc)
        return p

    def get_by_puzzle(self, puzzle_id: int) -> list:
        """The puzzle's images in display order. `position` first, then id, so
        rows created before anyone reordered still have a stable order."""
        rows = self._fetch_all(
            "SELECT * FROM puzzle_images WHERE puzzle_id = %s"
            " ORDER BY position, id", (puzzle_id,))
        return [PuzzleImageData.import_dict(r) for r in rows]

    def get_by_id(self, image_id: int):
        row = self._fetch_one("SELECT * FROM puzzle_images WHERE id = %s", (image_id,))
        return PuzzleImageData.import_dict(row) if row else None

    def get_by_region(self, region_id: int):
        """At most one row per region — enforced by the unique index."""
        row = self._fetch_one(
            "SELECT * FROM puzzle_images WHERE source_region_id = %s", (region_id,))
        return PuzzleImageData.import_dict(row) if row else None

    def set_positions(self, ordered_ids) -> None:
        """Write a whole ordering at once. Whole-list rather than per-item so a
        half-applied reorder cannot leave the list in an order nobody chose.

        Genuinely one statement, which is what makes that guarantee true: every
        statement autocommits on its own (see MySQLReconnector), so the previous
        per-row UPDATE loop committed each row separately and could leave exactly the
        half-applied ordering this docstring disclaims.
        """
        ordered_ids = list(ordered_ids)
        if not ordered_ids:
            return
        cases = " ".join("WHEN %s THEN %s" for _ in ordered_ids)
        placeholders = ",".join(["%s"] * len(ordered_ids))
        params = []
        for index, image_id in enumerate(ordered_ids):
            params.extend((image_id, index))
        params.extend(ordered_ids)
        self._exec(
            f"UPDATE puzzle_images SET position = CASE id {cases} END "
            f"WHERE id IN ({placeholders})",
            tuple(params),
        )

    def puzzle_ids_for_canvas(self, canvas_id: int) -> list:
        """Ids of puzzles holding a region-sourced image from this canvas."""
        rows = self._fetch_all(
            "SELECT DISTINCT pi.puzzle_id FROM puzzle_images pi"
            " JOIN canvas_regions r ON r.id = pi.source_region_id"
            " WHERE r.canvas_id = %s", (canvas_id,))
        return [r["puzzle_id"] for r in rows]

    def delete_by_region(self, region_id: int) -> None:
        self._exec(
            "DELETE FROM puzzle_images WHERE source_region_id = %s", (region_id,))


class MySQLMediaMarkupDb(_MySQLBaseDb):
    TABLE_NAME = 'media_markup'

    def create(self, media_id: int, kind: str, shape: str, style: str,
               text=None, piece_media_id: Optional[int] = None) -> 'MediaMarkupData':
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "INSERT INTO media_markup"
                " (media_id, piece_media_id, kind, shape, style, text, created_at)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (media_id, piece_media_id, kind, shape, style, text, now),
            )
            new_id = cursor.lastrowid
        finally:
            cursor.close()
        m = MediaMarkupData()
        m.id = new_id or 0
        m.media_id, m.kind, m.shape, m.style, m.text = media_id, kind, shape, style, text
        m.piece_media_id = piece_media_id
        m.created_at = now.replace(tzinfo=datetime.timezone.utc)
        return m

    def get_by_id(self, mark_id: int):
        row = self._fetch_one("SELECT * FROM media_markup WHERE id = %s", (mark_id,))
        return MediaMarkupData.import_dict(row) if row else None

    def get_by_media(self, media_id: int) -> list:
        """Oldest first: paint order IS document order in SVG, so a later mark
        must draw on top of an earlier one."""
        rows = self._fetch_all(
            "SELECT * FROM media_markup WHERE media_id = %s"
            " ORDER BY created_at, id", (media_id,))
        return [MediaMarkupData.import_dict(r) for r in rows]

    def update(self, mark_id: int, style: str, text, shape=None) -> None:
        """Set a mark's style and text, and its geometry when `shape` is given
        (a move). The kind never changes; markup.update_mark re-validates the
        shape against it."""
        if shape is None:
            self._exec(
                "UPDATE media_markup SET style = %s, text = %s WHERE id = %s",
                (style, text, mark_id))
        else:
            self._exec(
                "UPDATE media_markup SET style = %s, text = %s, shape = %s WHERE id = %s",
                (style, text, shape, mark_id))


class MySQLGuildSettingsDb():
    def __init__(self, mydb: "MySQLReconnector"):
        self.cached_settings: dict[int, Optional[GuildSettings]] = {}
        self.mydb = mydb

    def get_channel_type(self, channel_id) -> Optional[str]:
        cursor = self.mydb.dict_cursor()
        stmt = ("SELECT channel_id, channel_type FROM ( "
                    "SELECT category_id as channel_id, 'Hunt' as channel_type FROM hunts "
                    "UNION SELECT channel_id as channel_id, 'Hunt' as channel_type FROM hunts "
                    "UNION SELECT category_id as channel_id, 'Group' as channel_type FROM tag_group WHERE COALESCE(type, '') <> 'Minimeta' "
                    "UNION SELECT chat_channel_id, 'Group' FROM tag_group WHERE chat_channel_id IS NOT NULL "
                    "UNION SELECT channel_id, 'Puzzle' as channel_type FROM puzzles "
                ") channel_types WHERE channel_id=%s")
        data = (channel_id,)
        try:
            cursor.execute(stmt, data)
            rows = cursor.fetchall() or []
        finally:
            cursor.close()
        # A channel id can legitimately match more than one role: promoting a
        # puzzle to a metapuzzle reuses its puzzle channel as the group's
        # category_id, so the union returns both 'Puzzle' and 'Group'. We must
        # consume the whole result set — leaving rows unread makes cursor.close()
        # raise mysql.connector "Unread result found", which aborts the command's
        # before-hook and looks like the bot hanging. Prefer the most specific
        # role so a command in the puzzle channel routes through the puzzle
        # branch (which then promotes to the group type via target_puzzle_id).
        types = {row['channel_type'] for row in rows}
        for channel_type in ('Puzzle', 'Hunt', 'Group'):
            if channel_type in types:
                return channel_type
        return None

    def get(self, guild_id: int) -> Optional[GuildSettings]:
        cursor = self.mydb.dict_cursor()
        try:
            cursor.execute(
                "SELECT * FROM guilds WHERE guild_id = %s ORDER BY `id` ASC LIMIT 1", (guild_id,))
            row = cursor.fetchone()
        finally:
            cursor.close()
        if row:
            return GuildSettings.import_dict(row)
        return None

    def get_cached(self, guild_id: int) -> Optional[GuildSettings]:
        if guild_id in self.cached_settings:
            return self.cached_settings[guild_id]
        settings = self.get(guild_id)
        self.cached_settings[guild_id] = settings
        return settings

    def commit(self, settings: GuildSettings):
        cursor = self.mydb.cursor()
        data = (settings.guild_id, settings.guild_name, settings.website_url,
                settings.discord_bot_channel, settings.discord_bot_emoji, settings.discord_use_voice_channels,
                settings.drive_parent_id,
                settings.admin_role_ids or None, settings.organiser_role_ids or None,
                settings.template_link or None, settings.multi_team_category or "",
                settings.archive_category or "",
                settings.setup_emoji, settings.setup_emoji_fill)
        if settings.id > 0:
            update_stmt = ("UPDATE `guilds` SET `guild_id`=%s,`guild_name`=%s, `website_url`=%s,"
                           "`discord_bot_channel`=%s,`discord_bot_emoji`=%s,`discord_use_voice_channels`=%s,"
                           "`drive_parent_id`=%s,"
                           "`admin_role_ids`=%s,`organiser_role_ids`=%s,`template_link`=%s,"
                           "`multi_team_category`=%s,`archive_category`=%s,"
                           "`setup_emoji`=%s,`setup_emoji_fill`=%s "
                           "WHERE id=%s")
            data = data + (settings.id,)
            cursor.execute(update_stmt, data)
        else:
            insert_stmt = ("INSERT INTO `guilds`(`guild_id`, `guild_name`, `website_url`,"
                           "`discord_bot_channel`, `discord_bot_emoji`, `discord_use_voice_channels`, "
                           "`drive_parent_id`, "
                           "`admin_role_ids`, `organiser_role_ids`, `template_link`, "
                           "`multi_team_category`, `archive_category`, "
                           "`setup_emoji`, `setup_emoji_fill`) "
                           "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)")
            cursor.execute(insert_stmt, data)
            settings.id = cursor.lastrowid or 0
        cursor.close()
        # Keep the read cache coherent: a prior get_cached() may have cached a
        # None (no row yet) or a stale copy, which would otherwise shadow this
        # freshly-written row until process restart.
        self.cached_settings[settings.guild_id] = settings

    def mark_setup_complete(self, settings: GuildSettings) -> None:
        """Stamp guilds.setup_complete_time with now (UTC): !setup_server's
        run-once lock. Its own UPDATE, never part of commit(), so no ordinary
        settings write can clear it."""
        now = datetime.datetime.now(datetime.timezone.utc)
        cursor = self.mydb.cursor()
        try:
            cursor.execute(
                "UPDATE `guilds` SET `setup_complete_time`=%s WHERE `id`=%s",
                (now.replace(tzinfo=None), settings.id))
        finally:
            cursor.close()
        settings.setup_complete_time = now
        self.cached_settings[settings.guild_id] = settings


class MySQLGoogleLinkDb(_MySQLBaseDb):
    """Per-user optional Google account link (user_google_links, migration 069).

    Maps a Discord user id to their verified Google OIDC subject and normalized
    email address. Deliberately stores no OAuth tokens.
    """
    TABLE_NAME = 'user_google_links'

    def get(self, discord_user_id: int) -> Optional[dict[str, Any]]:
        row = self._fetch_one(
            "SELECT discord_user_id, google_sub, google_email, linked_at "
            "FROM user_google_links WHERE discord_user_id = %s",
            (int(discord_user_id),),
        )
        if row is None:
            return None
        row["discord_user_id"] = int(row["discord_user_id"])
        return row

    def get_many(self, discord_user_ids: Iterable[int]) -> dict[int, str]:
        """{discord_user_id: google_email} for linked users in *discord_user_ids*."""
        ids = list({int(uid) for uid in discord_user_ids})
        if not ids:
            return {}
        placeholders = ",".join(["%s"] * len(ids))
        rows = self._fetch_all(
            f"SELECT discord_user_id, google_email FROM user_google_links "
            f"WHERE discord_user_id IN ({placeholders})",
            tuple(ids),
        )
        return {int(r["discord_user_id"]): str(r["google_email"]) for r in rows}

    def upsert(self, discord_user_id: int, google_sub: str, google_email: str) -> None:
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        self._exec(
            "INSERT INTO user_google_links "
            "(discord_user_id, google_sub, google_email, linked_at) "
            "VALUES (%s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE "
            "google_sub = VALUES(google_sub), "
            "google_email = VALUES(google_email), "
            "linked_at = VALUES(linked_at)",
            (int(discord_user_id), google_sub, google_email.strip().lower(), now),
        )

    def unlink(self, discord_user_id: int) -> Optional[dict[str, Any]]:
        """Remove *discord_user_id*'s Google link, returning the previous row (or None)."""
        prev = self.get(discord_user_id)
        if prev is not None:
            self._exec(
                "DELETE FROM user_google_links WHERE discord_user_id = %s",
                (int(discord_user_id),),
            )
        return prev


class MySQLDriveShareDb(_MySQLBaseDb):
    """Ledger of Drive user permissions granted by Puzzbot (drive_user_shares,
    migration 069). Tracks permission_id so repeat loads are zero-API-call cache
    hits and unlink/role-removal can best-effort revoke active-hunt permissions.
    """
    TABLE_NAME = 'drive_user_shares'

    def get(self, discord_user_id: int, drive_file_id: str) -> Optional[dict[str, Any]]:
        row = self._fetch_one(
            "SELECT id, hunt_id, discord_user_id, drive_file_id, google_email, "
            "permission_id, shared_at FROM drive_user_shares "
            "WHERE discord_user_id = %s AND drive_file_id = %s",
            (int(discord_user_id), drive_file_id),
        )
        if row is not None:
            row["discord_user_id"] = int(row["discord_user_id"])
        return row

    def upsert(
        self,
        hunt_id: int,
        discord_user_id: int,
        drive_file_id: str,
        google_email: str,
        permission_id: str,
    ) -> None:
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        self._exec(
            "INSERT INTO drive_user_shares "
            "(hunt_id, discord_user_id, drive_file_id, google_email, permission_id, shared_at) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE "
            "hunt_id = VALUES(hunt_id), "
            "google_email = VALUES(google_email), "
            "permission_id = VALUES(permission_id), "
            "shared_at = VALUES(shared_at)",
            (int(hunt_id), int(discord_user_id), drive_file_id,
             google_email.strip().lower(), permission_id, now),
        )

    def delete_for_user_file(
        self,
        discord_user_id: int,
        drive_file_id: str,
        *,
        email: Optional[str] = None,
    ) -> None:
        if email is not None:
            self._exec(
                "DELETE FROM drive_user_shares "
                "WHERE discord_user_id = %s AND drive_file_id = %s AND google_email = %s",
                (int(discord_user_id), drive_file_id, email.strip().lower()),
            )
        else:
            self._exec(
                "DELETE FROM drive_user_shares "
                "WHERE discord_user_id = %s AND drive_file_id = %s",
                (int(discord_user_id), drive_file_id),
            )

    def delete_for_file(self, drive_file_id: str) -> None:
        """Drop ledger rows for a deleted Drive file/folder (e.g. sheet-mode switch)."""
        if not drive_file_id:
            return
        self._exec(
            "DELETE FROM drive_user_shares WHERE drive_file_id = %s",
            (drive_file_id,),
        )

    def list_active_for_user(
        self,
        discord_user_id: int,
        *,
        hunt_id: Optional[int] = None,
        email: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Share rows for *discord_user_id* on non-archived hunts (optionally
        filtered to one *hunt_id* and/or one *email*)."""
        clauses = ["s.discord_user_id = %s", "h.archived = 0"]
        params: list[Any] = [int(discord_user_id)]
        if hunt_id is not None:
            clauses.append("s.hunt_id = %s")
            params.append(int(hunt_id))
        if email is not None:
            clauses.append("s.google_email = %s")
            params.append(email.strip().lower())
        rows = self._fetch_all(
            "SELECT s.id, s.hunt_id, s.discord_user_id, s.drive_file_id, "
            "s.google_email, s.permission_id, s.shared_at "
            "FROM drive_user_shares s JOIN hunts h ON h.id = s.hunt_id "
            f"WHERE {' AND '.join(clauses)} ORDER BY s.id ASC",
            tuple(params),
        )
        for r in rows:
            r["discord_user_id"] = int(r["discord_user_id"])
        return rows

    def list_for_hunt(self, hunt_id: int) -> list[dict[str, Any]]:
        """Every share row recorded on *hunt_id*, oldest first."""
        rows = self._fetch_all(
            "SELECT id, hunt_id, discord_user_id, drive_file_id, google_email, "
            "permission_id, shared_at FROM drive_user_shares "
            "WHERE hunt_id = %s ORDER BY id ASC",
            (int(hunt_id),),
        )
        for r in rows:
            r["discord_user_id"] = int(r["discord_user_id"])
        return rows

    def list_for_file(self, drive_file_id: str) -> list[dict[str, Any]]:
        """Every share row recorded on *drive_file_id*, oldest first."""
        rows = self._fetch_all(
            "SELECT id, hunt_id, discord_user_id, drive_file_id, google_email, "
            "permission_id, shared_at FROM drive_user_shares "
            "WHERE drive_file_id = %s ORDER BY id ASC",
            (drive_file_id,),
        )
        for r in rows:
            r["discord_user_id"] = int(r["discord_user_id"])
        return rows

    def has_other_user_share(
        self,
        drive_file_id: str,
        google_email: str,
        *,
        exclude_user_id: int,
    ) -> bool:
        """True if another Discord user still holds a recorded share on the same
        (drive_file_id, google_email) pair (e.g., an alt Discord account linked
        to the same Google account)."""
        row = self._fetch_one(
            "SELECT 1 AS hit FROM drive_user_shares "
            "WHERE drive_file_id = %s AND google_email = %s AND discord_user_id <> %s "
            "LIMIT 1",
            (drive_file_id, google_email.strip().lower(), int(exclude_user_id)),
        )
        return row is not None