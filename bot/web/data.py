"""Read-only database access for the dashboard.

Uses a dedicated connection pool (separate from the bot's single shared
connection) and runs every query in a worker thread via ``asyncio.to_thread`` so
dashboard traffic never stalls the bot's event loop or races on its connection.
All functions return plain JSON-friendly dicts.
"""
import asyncio
import datetime
import json
import logging
import time
from types import SimpleNamespace

from mysql.connector import pooling
from mysql.connector.errors import PoolError

from bot.core import placements as pl
from bot.core import sheet_location, sheet_moves, sheet_presence, voice_presence
from bot.core.constants import PRIORITIES
from bot.core.priority import UNSET, GroupFacts, work_out
from bot.core.priority_facts import puzzle_facts
from bot.core.voice import voice_url
from bot.core.activity_sparkline import hunt_full_chat, squash
from bot.core.matching import classify_meta
from bot.store import is_mini_sql, mini_parent_sql
from bot.core.sheet_location import (
    additional_sheet_location, hunt_sheet_location, puzzle_location, spreadsheet_for,
    spreadsheet_link)

from bot.utils import config

logger = logging.getLogger(__name__)

_pool = None

# mysql-connector's pool queue is non-blocking (a bare queue.get(block=False)):
# get_connection() raises PoolError the instant every connection is checked out,
# rather than waiting for one to free up. The canvas tile viewer requests dozens
# of tiles in a burst, and each one calls _load_visible_hunt (2 pooled queries),
# so a low pool size turned "briefly busy" into hard 500s on some tiles. 10 gives
# headroom for that burst; the retry below covers whatever size still isn't enough.
_POOL_SIZE = 10
_POOL_RETRY_ATTEMPTS = 5
_POOL_RETRY_DELAY_SECONDS = 0.05


def _get_pool():
    global _pool
    if _pool is None:
        _pool = pooling.MySQLConnectionPool(
            pool_name="dashboard",
            pool_size=_POOL_SIZE,
            host="localhost",
            user=config.mysql_username,
            password=config.mysql_password,
            database=config.database,
            charset="utf8mb4",
            autocommit=True,
        )
    return _pool


def _get_connection():
    """Acquire a pooled connection, retrying briefly if the pool is momentarily
    exhausted rather than failing the request outright (see _POOL_SIZE above).
    The final attempt is unguarded, so a PoolError still propagates."""
    for _ in range(_POOL_RETRY_ATTEMPTS - 1):
        try:
            return _get_pool().get_connection()
        except PoolError:
            # A BLOCKING sleep, deliberately: this function is only ever
            # reached from _run / _run_write, and those are only ever entered
            # through the asyncio.to_thread calls below — so it runs on a
            # worker thread, never the event loop. Calling _get_connection
            # from a coroutine directly would stall the Discord gateway
            # heartbeat here; use fetch_all / fetch_one / execute instead.
            time.sleep(_POOL_RETRY_DELAY_SECONDS)
    return _get_pool().get_connection()


def _run(sql, params=(), *, one=False):
    conn = _get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(sql, params)
            return cursor.fetchone() if one else cursor.fetchall()
        finally:
            cursor.close()
    finally:
        conn.close()  # returns the connection to the pool


def _run_write(sql, params=()):
    """Run a single writing statement on a pooled connection.

    No commit: the pool is created with autocommit=True (see _get_pool), so the
    statement commits itself and an explicit commit() would be a no-op.
    """
    conn = _get_connection()
    try:
        cursor = conn.cursor()
        try:
            cursor.execute(sql, params)
        finally:
            cursor.close()
    finally:
        conn.close()


async def fetch_all(sql, params=()):
    return await asyncio.to_thread(_run, sql, params, one=False)


async def fetch_one(sql, params=()):
    return await asyncio.to_thread(_run, sql, params, one=True)


async def execute(sql, params=()):
    """Run a writing statement on the dedicated web connection and commit."""
    return await asyncio.to_thread(_run_write, sql, params)


def _iso(value):
    """Render a DB datetime (stored naive UTC) as an ISO-8601 UTC string."""
    if isinstance(value, datetime.datetime):
        return value.replace(tzinfo=datetime.timezone.utc).isoformat()
    return None


# --- Hunts / guilds ---------------------------------------------------------

async def get_guilds_map():
    """{guilds.id -> {guild_snowflake, guild_name, website_url,
    use_voice_channels}} keyed by row id."""
    rows = await fetch_all("SELECT id, guild_id, guild_name, website_url, "
                           "discord_use_voice_channels FROM guilds")
    return {
        row["id"]: {
            "guild_snowflake": row["guild_id"],
            "guild_name": row["guild_name"],
            "website_url": row["website_url"],
            "use_voice_channels": bool(row.get("discord_use_voice_channels")),
        }
        for row in rows
    }


async def get_all_hunts():
    return await fetch_all(
        "SELECT id, uid, name, url, guild_id, role_id, archived, "
        "google_sheet_id, solved_sheet_id, start_time, solve_time, "
        "start_timestamp, end_timestamp, url_sep, puzzle_prefix, team_name "
        "FROM hunts"
    )


async def get_hunt_progress(hunt_ids: list[int]) -> dict[int, tuple[int, int]]:
    """``{hunt_id: (solved, total)}`` for the hunt list's cards.

    The board's own count (the detail payload's ``summary``): a hunt's puzzles other
    than minis, and those of them that are solved. A hunt with no puzzles is absent;
    ``{}`` for no hunts. One grouped query, however many hunts: the hunt list is
    re-fetched whenever any board changes."""
    if not hunt_ids:
        return {}
    marks = ", ".join(["%s"] * len(hunt_ids))
    rows = await fetch_all(
        "SELECT hunt_id, COUNT(*) AS total, "
        "SUM(CASE WHEN solved THEN 1 ELSE 0 END) AS solved FROM puzzles "
        f"WHERE hunt_id IN ({marks}) AND NOT {is_mini_sql('puzzles')} "
        "GROUP BY hunt_id",
        tuple(hunt_ids),
    )
    # SUM comes back as a Decimal: plain ints, so the JSON carries numbers.
    return {r["hunt_id"]: (int(r["solved"] or 0), int(r["total"])) for r in rows}


async def get_puzzle_urls_for_hunts(hunt_ids: list[int]) -> list[dict]:
    """``{hunt_id, name, url}`` for every top-level puzzle of *hunt_ids* that has
    a URL; ``[]`` for no hunts."""
    if not hunt_ids:
        return []
    marks = ", ".join(["%s"] * len(hunt_ids))
    return await fetch_all(
        "SELECT hunt_id, name, url FROM puzzles "
        f"WHERE hunt_id IN ({marks}) AND NOT {is_mini_sql('puzzles')} "
        "AND url IS NOT NULL AND url != ''",
        tuple(hunt_ids),
    )


async def get_page_key_rows(hunts: list[dict]) -> tuple[list[dict], list[dict]]:
    """``(puzzles, tags)`` for the page-key derivation over *hunts* (hunt rows).

    Puzzles: ``{id, hunt_id, name, url, solved, sheet_url}``, top-level only.
    Tags: ``{puzzle_id, group_id, hunt_id, name, target_puzzle_id, edge_type,
    group_type}``, one per puzzle-in-group edge. ``([], [])`` for no hunts."""
    if not hunts:
        return [], []
    by_id = {h["id"]: h for h in hunts}
    ids = tuple(by_id)
    marks = ", ".join(["%s"] * len(ids))
    pz_rows = await fetch_all(
        "SELECT id, hunt_id, name, url, solved, on_solved_sheet, google_sheet_id, "
        f"google_page_id FROM puzzles WHERE hunt_id IN ({marks}) "
        f"AND NOT {is_mini_sql('puzzles')} ORDER BY hunt_id, id", ids)
    tag_rows = await fetch_all(
        "SELECT tags.puzzle_id, tag_group.id AS group_id, tag_group.hunt_id, "
        "tag_group.name, tag_group.target_puzzle_id, tag_group.type, tags.edge_type "
        "FROM tags JOIN tag_group ON tag_group.id = tags.tag_group_id "
        f"WHERE tag_group.hunt_id IN ({marks}) "
        "AND tags.edge_type <> 'subpuzzle' AND COALESCE(tag_group.type, '') <> 'Minimeta' "
        "ORDER BY tag_group.id, tags.puzzle_id", ids)
    puzzles = [{
        "id": r["id"], "hunt_id": r["hunt_id"], "name": r["name"], "url": r["url"],
        "solved": bool(r["solved"]),
        "sheet_url": puzzle_location(_hunt_sheets_view(by_id[r["hunt_id"]]), SimpleNamespace(
            google_sheet_id=r["google_sheet_id"],
            on_solved_sheet=bool(r["on_solved_sheet"]),
            google_page_id=r["google_page_id"])).url,
    } for r in pz_rows]
    tags = [{"puzzle_id": r["puzzle_id"], "group_id": r["group_id"], "hunt_id": r["hunt_id"],
             "name": r["name"], "target_puzzle_id": r["target_puzzle_id"],
             "edge_type": r["edge_type"], "group_type": r["type"]} for r in tag_rows]
    return puzzles, tags


async def get_link_groups(hunt_ids: list[int]) -> list[dict]:
    """``{id, hunt_id, name, url, target_puzzle_id, solved}`` for every visible
    group of *hunt_ids*, one with no puzzles included, by id; ``[]`` for no hunts.
    ``url`` is the group's own page ("" for none); ``solved`` is its target's."""
    if not hunt_ids:
        return []
    marks = ", ".join(["%s"] * len(hunt_ids))
    rows = await fetch_all(
        "SELECT g.id, g.hunt_id, g.name, g.url, g.target_puzzle_id, t.solved "
        "FROM tag_group g LEFT JOIN puzzles t ON t.id = g.target_puzzle_id "
        f"WHERE g.hunt_id IN ({marks}) AND COALESCE(g.type, '') <> 'Minimeta' ORDER BY g.id",
        tuple(hunt_ids))
    return [{"id": r["id"], "hunt_id": r["hunt_id"], "name": r["name"] or "",
             "url": r["url"] or "", "target_puzzle_id": r["target_puzzle_id"],
             "solved": bool(r["solved"])} for r in rows]


async def get_hunt_by_uid(uid):
    return await fetch_one(
        "SELECT id, uid, name, url, guild_id, role_id, roster_role_id, archived, "
        "google_sheet_id, solved_sheet_id, sheet_mode, drive_folder_id, start_time, solve_time, "
        "start_timestamp, end_timestamp, username, password, url_sep, puzzle_prefix, "
        "voice_channel_id, voice_per_puzzle, header_style, canvas_enabled, channel_id, "
        "team_name, shared_unassigned_sheet, matching_sheet_page_id, "
        "reference_sheet_page_id "
        "FROM hunts WHERE uid = %s",
        (uid,),
    )


async def find_hunts_by_sheet(spreadsheet_id):
    """The hunts whose own spreadsheet (``google_sheet_id``: its Reference tab,
    Meta Matching, tabs-mode puzzle tabs) is *spreadsheet_id*, newest first;
    [] if none. Not the solved spreadsheet. Visibility is the caller's job (all
    rows, so a hidden newer hunt cannot mask a visible older one)."""
    if not spreadsheet_id:
        return []
    return await fetch_all(
        "SELECT id, uid, name, url, guild_id, role_id, roster_role_id, archived, "
        "google_sheet_id, solved_sheet_id, sheet_mode, drive_folder_id, channel_id, "
        "reference_sheet_page_id FROM hunts WHERE google_sheet_id = %s ORDER BY id DESC",
        (spreadsheet_id,),
    )


async def get_hunt_for_puzzle(puzzle_id):
    """The hunt row a puzzle belongs to, for write-action access checks."""
    return await fetch_one(
        "SELECT hunts.id, hunts.uid, hunts.name, hunts.url, hunts.guild_id, "
        "hunts.role_id, hunts.archived, hunts.google_sheet_id, "
        "hunts.solved_sheet_id "
        "FROM hunts JOIN puzzles ON puzzles.hunt_id = hunts.id "
        "WHERE puzzles.id = %s",
        (puzzle_id,),
    )


async def get_hunt_for_tag_group(tag_group_id):
    """The hunt row a tag_group belongs to, for the rollup-rebuild access check."""
    return await fetch_one(
        "SELECT hunts.id, hunts.uid, hunts.name, hunts.url, hunts.guild_id, "
        "hunts.role_id, hunts.archived, hunts.google_sheet_id, "
        "hunts.solved_sheet_id "
        "FROM hunts JOIN tag_group ON tag_group.hunt_id = hunts.id "
        "WHERE tag_group.id = %s",
        (tag_group_id,),
    )


async def get_hunt_for_evidence(item_id):
    """The hunt row an evidence item belongs to, for write-action access checks."""
    return await fetch_one(
        "SELECT hunts.id, hunts.uid, hunts.name, hunts.url, hunts.guild_id, "
        "hunts.role_id, hunts.archived, hunts.google_sheet_id, "
        "hunts.solved_sheet_id "
        "FROM hunts JOIN evidence_items ON evidence_items.hunt_id = hunts.id "
        "WHERE evidence_items.id = %s",
        (item_id,),
    )


def region_to_json(region):
    """One canvas region as the dashboard sees it.

    `shape` is parsed back to an object rather than passed through as a JSON
    string, so the viewer never has to double-decode. It was written by
    canvas_shape.parse_shape, which is the only thing that produces the column.
    """
    import json as _json
    return {
        "id": region.id,
        "shape": _json.loads(region.shape),
        "label": region.label,
        "note": region.note,
        "puzzle_id": region.puzzle_id,
        "role": region.role,
    }


def mark_to_json(mark):
    """One markup mark as the dashboard sees it.

    shape and style are parsed back to objects rather than passed through as
    JSON strings, so the viewer never has to double-decode. Both were written
    by markup_shape, which is the only thing that produces those columns.
    """
    import json as _json
    return {
        "id": mark.id,
        "media_id": mark.media_id,
        "kind": mark.kind,
        "shape": _json.loads(mark.shape),
        "style": _json.loads(mark.style),
        "text": mark.text,
    }


def puzzle_image_to_json(image, caption=None):
    """One puzzle image as the dashboard sees it.

    media_url is built the same way get_evidence builds it: string
    interpolation from the id, with no media row lookup on this path. The
    picture's *caption* is looked up by the caller, batched (MediaDb.captions).
    """
    return {
        "id": image.id,
        "media_id": image.media_id,
        "media_url": f"/api/media/{image.media_id}",
        "source_region_id": image.source_region_id,
        "position": image.position,
        "caption": caption,
    }


def canvas_to_json(canvas_row, regions, media=None):
    """One canvas with its regions inline.

    The media dimensions and tile state ride along so the viewer can size its
    viewport and choose a zoom level before fetching a single tile — and can show
    progress instead of a broken image while tiling is still pending.
    """
    out = {
        "id": canvas_row.id,
        "name": canvas_row.name,
        "note": canvas_row.note,
        "media_id": canvas_row.media_id,
        "regions": [region_to_json(r) for r in regions],
    }
    if media is not None:
        out.update({
            "width": media.width,
            "height": media.height,
            "tile_status": media.tile_status,
            "tile_levels": media.tile_levels,
        })
    return out


async def get_hunt_for_canvas(canvas_id):
    """The hunt row a canvas belongs to, for write-action access checks."""
    return await fetch_one(
        "SELECT hunts.id, hunts.uid, hunts.name, hunts.url, hunts.guild_id, "
        "hunts.role_id, hunts.archived, hunts.google_sheet_id, "
        "hunts.solved_sheet_id "
        "FROM hunts JOIN hunt_canvases ON hunt_canvases.hunt_id = hunts.id "
        "WHERE hunt_canvases.id = %s",
        (canvas_id,),
    )


async def get_hunt_by_channel_id(channel_id):
    """Resolve the hunt that owns a chat channel: a puzzle channel, the hunt's
    own general channel (hunts.channel_id — shown by the chat extension on the
    dashboard), or a group's general chat, by the stored channel and whatever
    category it sits in. Works for archived hunts too (the hunt row persists after the
    channel is deleted), so it authorizes frozen transcripts that a live
    channel-permission check could not."""
    hunt = await fetch_one(
        "SELECT h.* FROM hunts h JOIN puzzles p ON p.hunt_id = h.id "
        "WHERE p.channel_id = %s LIMIT 1",
        (channel_id,),
    )
    if hunt is not None:
        return hunt
    hunt = await fetch_one(
        "SELECT * FROM hunts WHERE channel_id = %s LIMIT 1", (channel_id,))
    if hunt is not None:
        return hunt
    return await fetch_one(
        "SELECT h.* FROM hunts h JOIN tag_group tg ON tg.hunt_id = h.id "
        "WHERE tg.chat_channel_id = %s LIMIT 1", (channel_id,))


async def get_group_chats(hunt_id):
    """[{id, name, chat_channel_id, url}] for the hunt's groups that have a general
    chat, oldest group first."""
    return await fetch_all(
        "SELECT id, name, chat_channel_id, url FROM tag_group "
        "WHERE hunt_id = %s AND chat_channel_id IS NOT NULL AND chat_channel_id <> 0 "
        "ORDER BY id",
        (hunt_id,),
    )


def voice_fields(guild_snowflake, voice_channel_id):
    """The voice_channel_id / voice_url / voice_count trio shared by hunt and puzzle."""
    if not voice_channel_id:
        return {"voice_channel_id": None, "voice_url": None, "voice_count": 0}
    return {
        "voice_channel_id": str(voice_channel_id),
        "voice_url": voice_url(guild_snowflake, voice_channel_id) if guild_snowflake else None,
        "voice_count": voice_presence.count(int(voice_channel_id)),
    }


def hunt_to_json(hunt, guilds_map, progress: tuple[int, int] = (0, 0)):
    """One hunt for the hunt list. *progress* is its ``(solved, total)`` from
    `get_hunt_progress`; a hunt with no puzzles yet has none, and reads 0 of 0."""
    guild = guilds_map.get(hunt["guild_id"], {})
    solved, total = progress
    return {
        "uid": hunt["uid"],
        "name": hunt["name"],
        "url": hunt["url"],
        "archived": bool(hunt["archived"]),
        "guild_snowflake": guild.get("guild_snowflake"),
        "guild_name": guild.get("guild_name"),
        "team_name": hunt.get("team_name"),
        "start_time": _iso(hunt.get("start_time")),
        "solve_time": _iso(hunt.get("solve_time")),
        "solved": solved,
        "total": total,
        # When the hunt starts and ends, as set on it (Unix seconds; None = not set).
        "start_timestamp": hunt.get("start_timestamp"),
        "end_timestamp": hunt.get("end_timestamp"),
    }


# --- Puzzles ----------------------------------------------------------------

def _hunt_sheets_view(hunt):
    """The hunt row as the location rule reads it (attribute access)."""
    return SimpleNamespace(
        google_sheet_id=hunt["google_sheet_id"], solved_sheet_id=hunt["solved_sheet_id"])


async def find_puzzle_by_sheet(spreadsheet_id, gid):
    """The puzzle a Google Sheets URL (spreadsheet id + optional tab gid) belongs to.

    Returns ``{"puzzle": <row>, "hunt": <hunt row>}`` or None; visibility is the
    caller's job. Files mode: a puzzle with its own ``google_sheet_id`` matches
    on that alone (gid ignored). Tabs mode (gid required): the puzzle's
    location (``spreadsheet_for``) must be the requested spreadsheet AND its
    ``google_page_id`` (varchar) must equal the gid. A mini resolves to its
    parent minimeta either way.
    """
    if not spreadsheet_id:
        return None
    cols = _CHAT_LOOKUP_COLS
    match = await fetch_one(
        f"SELECT {cols} FROM puzzles p WHERE p.google_sheet_id = %s "
        f"ORDER BY {is_mini_sql('p')}, p.id LIMIT 1",
        (spreadsheet_id,),
    )
    if match is None:
        recorded = None
    else:
        # Read once, here, and handed on: this runs for every tab looked up.
        recorded = await sheet_file_kind(match["hunt_id"], spreadsheet_id)
    if recorded == sheet_location.FILE_GROUP:
        assert match is not None
        # A group's file holds several puzzles: the spreadsheet names none of
        # them, the tab does (a tab that is nobody's, or no tab in the address,
        # matches nothing).
        match = None if gid is None else await fetch_one(
            f"SELECT {cols} FROM puzzles p WHERE p.google_sheet_id = %s "
            f"AND p.hunt_id = %s AND p.google_page_id = %s ORDER BY {is_mini_sql('p')}, p.id LIMIT 1",
            (spreadsheet_id, match["hunt_id"], str(gid)))
        return await _with_parent_and_hunt(match, recorded=recorded)
    if match is not None:
        return await _with_parent_and_hunt(match, recorded=recorded)
    if match is None and gid is not None:
        candidates = await fetch_all(
            f"SELECT {cols}, h.google_sheet_id AS h_sheet, h.solved_sheet_id AS h_solved "
            "FROM puzzles p JOIN hunts h ON h.id = p.hunt_id "
            "WHERE (p.google_sheet_id IS NULL OR p.google_sheet_id = '') "
            "AND p.google_page_id = %s AND (h.google_sheet_id = %s OR h.solved_sheet_id = %s) "
            f"ORDER BY {is_mini_sql('p')}, p.id",
            (str(gid), spreadsheet_id, spreadsheet_id),
        )
        for cand in candidates:
            where = spreadsheet_for(
                SimpleNamespace(google_sheet_id=cand["google_sheet_id"],
                                on_solved_sheet=bool(cand["on_solved_sheet"])),
                cand["h_sheet"] or "", cand["h_solved"] or "")
            if where == spreadsheet_id:
                match = cand
                break
    return await _with_parent_and_hunt(match)


# The puzzle columns the extension's chat lookups need (by sheet, by id).
_CHAT_LOOKUP_COLS = ("p.id, p.name, p.url, p.channel_id, p.solved, "
                     f"{mini_parent_sql('p')} AS mini_of, p.hunt_id, "
                     "p.google_sheet_id, p.google_page_id, p.on_solved_sheet")


async def sheet_file_kind(hunt_id, spreadsheet_id):
    """sheet_files.kind for a spreadsheet in a hunt, or None when it has no row."""
    if not spreadsheet_id:
        return None
    row = await fetch_one(
        "SELECT kind FROM sheet_files WHERE hunt_id = %s AND spreadsheet_id = %s",
        (hunt_id, spreadsheet_id))
    return None if row is None else row["kind"]


_NOT_READ = object()


async def _chat_hunt(hunt_id):
    """The hunt row the extension's chat replies need (access, sheets), or None."""
    return await fetch_one(
        "SELECT id, uid, name, guild_id, role_id, roster_role_id, archived, "
        "google_sheet_id, solved_sheet_id, sheet_mode, drive_folder_id, "
        "reference_sheet_page_id FROM hunts WHERE id = %s",
        (hunt_id,),
    )


async def _with_parent_and_hunt(match, recorded=_NOT_READ):
    """``{"puzzle", "hunt", "file_kind"}`` for a matched puzzle row, a mini
    resolved to its parent minimeta (its chat lives there); None if anything is
    missing. ``file_kind`` is the kind of spreadsheet the puzzle's tab is in
    (``sheet_location.file_kind``), which the extension's matching rule is
    picked from."""
    if match is None:
        return None
    if match["mini_of"] is not None:
        match = await fetch_one(
            f"SELECT {_CHAT_LOOKUP_COLS} FROM puzzles p WHERE p.id = %s",
            (match["mini_of"],))
        if match is None:
            return None
    hunt = await _chat_hunt(match["hunt_id"])
    if hunt is None:
        return None
    known: "str | None"
    if isinstance(recorded, str) or recorded is None:
        known = recorded
    elif match["google_sheet_id"]:
        # Not read by the caller. A mini was resolved to its parent above; they
        # share the one file.
        known = await sheet_file_kind(hunt["id"], match["google_sheet_id"])
    else:
        known = None        # a tab of the hunt's spreadsheet: nothing to read
    kind = sheet_location.file_kind(
        _hunt_sheets_view(hunt),
        SimpleNamespace(google_sheet_id=match["google_sheet_id"],
                        on_solved_sheet=bool(match["on_solved_sheet"])),
        known)
    return {"puzzle": match, "hunt": hunt, "file_kind": kind}


async def find_group_by_id(group_id):
    """``{"group", "hunt"}`` for a visible group, for its chat; None if unknown or
    hidden (Minimeta). Access to the hunt is the caller's job."""
    group = await fetch_one(
        "SELECT id, hunt_id, name, url, chat_channel_id, target_puzzle_id FROM tag_group "
        "WHERE id = %s AND COALESCE(type, '') <> 'Minimeta'", (group_id,))
    hunt = None if group is None else await _chat_hunt(group["hunt_id"])
    return None if hunt is None else {"group": group, "hunt": hunt}


async def find_puzzle_by_id(puzzle_id):
    """The puzzle open in a dashboard drawer, as ``find_puzzle_by_sheet`` returns
    it (a mini resolves to its minimeta); None if unknown. Visibility is the
    caller's job."""
    match = await fetch_one(
        f"SELECT {_CHAT_LOOKUP_COLS} FROM puzzles p WHERE p.id = %s", (puzzle_id,))
    return await _with_parent_and_hunt(match)


async def find_moved_sheet(spreadsheet_id, gid):
    """Where the tab at an OLD address went (sheet engine stage 3), for an
    address ``find_puzzle_by_sheet`` finds nothing at. That function's shape plus
    ``moved_to``, the link to the tab's current place; None when no tab ever
    left this address, or its puzzle is here again or has no sheet now.

    Read from the done sheet_moves rows that record a tab leaving (solve,
    unsolve, move): an old file of a puzzle's own is matched on the spreadsheet
    alone, a shared file on spreadsheet and tab. An exact tab match wins, then
    the newest move, then the first puzzle recorded in it (the parent, ahead of
    its subpuzzles). The puzzle is then read as it is NOW, so the answer is its
    current place however often it has moved since. ``moved_to`` names the tab
    of the puzzle that was asked about, a subpuzzle's own tab included, though
    its chat is its parent's. Visibility is the caller's job."""
    if not spreadsheet_id:
        return None
    page = "" if gid is None else str(gid)
    kinds = sheet_moves.ADDRESS_KINDS
    row = await fetch_one(
        "SELECT m.puzzle_id FROM sheet_moves m WHERE m.from_sheet_id = %s "
        "AND m.puzzle_id IS NOT NULL "      # a deleted puzzle's rows stay (migration 089)
        f"AND m.done_at IS NOT NULL AND m.kind IN ({', '.join(['%s'] * len(kinds))}) "
        "AND (m.from_page_id = %s OR m.from_kind = %s) "
        "ORDER BY (m.from_page_id = %s) DESC, m.done_at DESC, m.id ASC LIMIT 1",
        (spreadsheet_id, *kinds, page, sheet_location.FILE_OWN, page))
    if row is None:
        return None
    asked = await fetch_one(
        f"SELECT {_CHAT_LOOKUP_COLS} FROM puzzles p WHERE p.id = %s", (row["puzzle_id"],))
    found = await _with_parent_and_hunt(asked)
    if asked is None or found is None:
        return None
    now = puzzle_location(_hunt_sheets_view(found["hunt"]), SimpleNamespace(
        google_sheet_id=asked["google_sheet_id"],
        on_solved_sheet=bool(asked["on_solved_sheet"]),
        google_page_id=asked["google_page_id"]))
    if now.url is None:
        return None
    if now.spreadsheet_id == spreadsheet_id and (
            asked["google_sheet_id"] or str(now.page_id) == page):
        return None         # it is here again: not an old address
    return {**found, "moved_to": now.url}


def _memberships(puz, group_info=None):
    """The puzzle dict's groups as (id, edges, target puzzle id), the shape the
    `bot.core.placements` rules take. A group's target comes from the round
    entry, else `group_info` when given."""
    info = group_info or {}
    return [
        (r["id"], r["edges"],
         r.get("target_puzzle_id") or info.get(r["id"], {}).get("target_puzzle_id") or 0)
        for r in puz["rounds"]
    ]


def _eligible_group_ids(puz, group_info=None):
    """Group ids the puzzle dict can place an answer on
    (`bot.core.placements.eligible_group_ids`)."""
    return set(pl.eligible_group_ids(_memberships(puz, group_info)))


def _is_unassigned_payload(puz, group_info):
    """`bot.core.placements.is_unassigned` on the dashboard's puzzle dicts."""
    return pl.is_unassigned(
        excluded=bool(puz["is_meta"] or puz.get("mini_of")),
        answers=[(a.get("placements", []), a.get("feeds_nothing", False))
                 for a in puz.get("answers") or []],
        expected_answers=puz.get("expected_answers", 1),
        feeds_nothing=puz.get("feeds_nothing", False),
        eligible=_eligible_group_ids(puz, group_info),
        in_plain_group=bool(pl.plain_group_ids(_memberships(puz, group_info))),
    )


def _puzzle_payload(row, guild_snowflake, hunt_view):
    """The puzzle dict the SPA gets, from one row of puzzle columns: a top-level
    puzzle's and a child's alike (point 5). Tags, answers, sheets, activity and
    the derived kinds are filled in by get_hunt_puzzles."""
    channel_id = row.get("channel_id")
    return {
        "id": row["id"],
        "name": row["name"],
        "url": row.get("url"),
        "channel_id": str(channel_id) if channel_id else None,
        "discord_url": (
            f"https://discord.com/channels/{guild_snowflake}/{channel_id}"
            if guild_snowflake and channel_id else None
        ),
        "discord_deep_url": (
            f"discord://-/channels/{guild_snowflake}/{channel_id}"
            if guild_snowflake and channel_id else None
        ),
        "sheet_page": row.get("google_page_id"),
        "sheet_url": puzzle_location(hunt_view, SimpleNamespace(
            google_sheet_id=row.get("google_sheet_id"),
            on_solved_sheet=bool(row.get("on_solved_sheet")),
            google_page_id=row.get("google_page_id"))).url,
        "is_meta": bool(row.get("is_target")),
        "feeds_nothing": bool(row.get("feeds_nothing", 0)),
        "status": row.get("status"),
        "solved": bool(row["solved"]),
        "on_solved_sheet": bool(row.get("on_solved_sheet")),
        "solution": row.get("solution"),
        "answers": [],
        "expected_answers": row.get("expected_answers", 1),
        "expected_answers_confirmed": bool(row.get("expected_answers_confirmed", 1)),
        # As stored: attach_priorities turns it into what is shown.
        "priority": row.get("priority"),
        "priority_kept": bool(row.get("priority_kept")),
        "puzzle_type": row.get("puzzle_type"),
        "notes": _load_notes(row.get("notes")),
        "start_time": _iso(row.get("start_time")),
        "solve_time": _iso(row.get("solve_time")),
        "solved_by": row.get("solved_by"),
        "last_activity": (
            {
                "at": _iso(row["last_human_message_at"]),
                "author": row.get("last_author_name"),
            }
            if row.get("last_human_message_at") else None
        ),
        "mini_of": row.get("mini_of"),
        **voice_fields(guild_snowflake, row.get("voice_channel_id")),
        "presence_count": sheet_presence.count(int(channel_id)) if channel_id else 0,
        "mini_puzzles": [],
        "rounds": [],
        "sheets": [],
    }


def sheet_file_payload(row):
    """Which spreadsheet a puzzle's tab is in, for the drawer: ``{"kind":
    "own"}`` in a file it names (``"group"`` when that file is recorded as a
    group's), ``{"kind": "hunt"}`` for a tab of the hunt's spreadsheet, None
    when it has no sheet. ``file_id`` is the spreadsheet it
    names. attach_group_files turns "own" into "group" where that spreadsheet is
    a group's file, and fills ``groups``."""
    file_id = row.get("google_sheet_id") or ""
    if file_id:
        # A group's file even when no group names it any more (its group was
        # deleted in a hunt that leaves the tabs where they are): the puzzle
        # shares it, and can be given a file of its own.
        kind = "group" if row.get("in_group_file") else "own"
        return {"kind": kind, "file_id": file_id, "groups": []}
    if row.get("google_page_id"):
        return {"kind": "hunt", "file_id": "", "groups": []}
    return None


def attach_group_files(puzzles, all_groups):
    """Mark each puzzle whose spreadsheet is a group's file: ``sheet_file``
    becomes ``{"kind": "group", "groups": [{"id", "name"}, ...]}`` with EVERY
    group whose file it is, oldest first (one file often holds several).
    ``all_groups`` is get_all_tag_groups' list, which is in id order. Mutates
    and returns ``puzzles``. No query: both lists are already in hand."""
    by_file = {}
    for group in all_groups or []:
        if group.get("file_id"):
            by_file.setdefault(group["file_id"], []).append(
                {"id": group["id"], "name": group["name"]})
    for puzzle in puzzles:
        place = puzzle.get("sheet_file")
        if place and place.get("file_id") in by_file:
            place["kind"] = "group"
            place["groups"] = by_file[place["file_id"]]
    return puzzles


def payload_facts(puzzles, all_groups):
    """The board's puzzles (their minis included) and groups as bot/core/priority.py
    needs them. bot/core/priority_facts.py reads the same from the database."""
    groups = [GroupFacts(g["id"], g["name"] or "", g["target_puzzle_id"] or 0, g.get("priority") or None)
              for g in all_groups]
    return [puzzle_facts(
        id=p["id"], name=p["name"] or "", solved=p["solved"], own=p["priority"],
        kept=p["priority_kept"], parent=p["mini_of"],
        memberships=[(r["id"], r["edges"], r["target_puzzle_id"]) for r in p["rounds"]],
        answers=[(a["placements"], a["feeds_nothing"]) for a in p["answers"]],
        expected_answers=p["expected_answers"],
    ) for top in puzzles for p in (top, *top["mini_puzzles"])], groups


def _priority_fields(shown):
    return {
        "priority": shown.priority,
        # What the picker needs: what a person set, what it would be if nobody had,
        # and the lowest it may be set with what holds it there.
        "priority_info": {"own": shown.own, "unset": shown.unset,
                          "floor": shown.floor, "floor_from": list(shown.floor_from)},
    }


def attach_priorities(puzzles, all_groups):
    """Replace every stored priority, a group's too, with the one it shows, and add
    ``priority_info``. ``all_groups`` is get_all_tag_groups' list. Mutates both; no
    query: both lists are already in hand."""
    shown = work_out(*payload_facts(puzzles, all_groups))
    for top in puzzles:
        for puzzle in (top, *top["mini_puzzles"]):
            puzzle.pop("priority_kept")
            puzzle.update(_priority_fields(shown.puzzles[puzzle["id"]]))
    for group in all_groups:
        group.update(_priority_fields(shown.groups[group["id"]]))


async def get_hunt_puzzles(hunt, guild_snowflake):
    """Flat list of every puzzle in the hunt, each with its rounds and last activity.

    ``hunt`` is the hunt row (dict). A puzzle tagged into multiple rounds appears
    once with a ``rounds`` array. Every sheet carries its server-built ``url``.
    """
    hunt_id = hunt["id"]
    hunt_view = _hunt_sheets_view(hunt)
    rows = await fetch_all(
        "SELECT puzzles.id, puzzles.name, puzzles.url, puzzles.channel_id, "
        "puzzles.google_page_id, puzzles.google_sheet_id, "
        "EXISTS(SELECT 1 FROM tag_group mt WHERE mt.target_puzzle_id = puzzles.id "
        "AND COALESCE(mt.type, '') <> 'Minimeta') AS is_target, "
        "EXISTS(SELECT 1 FROM sheet_files sf WHERE sf.hunt_id = puzzles.hunt_id "
        "AND sf.spreadsheet_id = puzzles.google_sheet_id AND sf.kind = 'group' "
        "AND puzzles.google_sheet_id <> '') AS in_group_file, "
        "puzzles.status, puzzles.solved, puzzles.on_solved_sheet, puzzles.solution, "
        "puzzles.priority, puzzles.priority_kept, puzzles.puzzle_type, puzzles.notes, "
        "puzzles.expected_answers, puzzles.expected_answers_confirmed, puzzles.feeds_nothing, "
        "puzzles.start_time, puzzles.solve_time, puzzles.solved_by, puzzles.voice_channel_id, "
        "tag_group.id AS tag_group_id, tag_group.name AS tag_group_name, "
        "tag_group.target_puzzle_id AS tag_group_target_puzzle_id, tag_group.group_code AS tag_group_group_code, "
        "tag_group.type AS tag_group_type, tags.edge_type AS tag_edge_type, "
        "act.last_human_message_at, act.last_author_name "
        "FROM puzzles "
        "LEFT JOIN tags ON puzzles.id = tags.puzzle_id AND tags.edge_type <> 'subpuzzle' "
        "AND tags.tag_group_id NOT IN (SELECT id FROM tag_group WHERE type = 'Minimeta') "
        "LEFT JOIN tag_group ON tags.tag_group_id = tag_group.id "
        "LEFT JOIN channel_activity act ON act.channel_id = puzzles.channel_id "
        f"WHERE puzzles.hunt_id = %s AND NOT {is_mini_sql('puzzles')} "
        "ORDER BY is_target DESC, puzzles.solved ASC, puzzles.id ASC",
        (hunt_id,),
    )

    puzzles = {}
    start_times = {}  # pid -> naive-UTC start_time, for the activity sparkline
    for row in rows:
        pid = row["id"]
        puz = puzzles.get(pid)
        if puz is None:
            puz = _puzzle_payload(row, guild_snowflake, hunt_view)
            puz["sheet_file"] = sheet_file_payload(row)
            # Answers the puzzle hands out (migration 081); top-level puzzles only,
            # and never part of `answers`.
            puz["given_answers"] = []
            puzzles[pid] = puz
            start_times[pid] = row.get("start_time")
        if row["tag_group_id"] is not None:
            gid = row["tag_group_id"]
            existing = next((r for r in puz["rounds"] if r["id"] == gid), None)
            if existing is None:
                existing = {
                    "id": gid,
                    "name": row["tag_group_name"],
                    "group_code": row["tag_group_group_code"],
                    "is_target_of": row["tag_group_target_puzzle_id"] == pid,
                    "target_puzzle_id": row["tag_group_target_puzzle_id"] or 0,
                    "edges": [],
                    "group_type": row["tag_group_type"],
                }
                puz["rounds"].append(existing)
            if row["tag_edge_type"] and row["tag_edge_type"] not in existing["edges"]:
                existing["edges"].append(row["tag_edge_type"])

    # Children come in the same shape as any puzzle (point 5): the ordinary
    # drawer opens on one.
    mini_rows = await fetch_all(
        "SELECT p.id, p.name, p.url, p.channel_id, p.google_page_id, p.google_sheet_id, "
        "p.status, p.solved, p.on_solved_sheet, p.solution, p.priority, p.priority_kept, p.puzzle_type, "
        "p.notes, p.expected_answers, p.expected_answers_confirmed, "
        f"p.start_time, p.solve_time, p.solved_by, {mini_parent_sql('p')} AS mini_of, "
        "act.last_human_message_at, act.last_author_name "
        "FROM puzzles p "
        "LEFT JOIN channel_activity act ON act.channel_id = p.channel_id "
        f"WHERE p.hunt_id = %s AND {is_mini_sql('p')} "
        "ORDER BY p.id ASC",
        (hunt_id,),
    )
    # The minis' own image ids, as rows grouped here: GROUP_CONCAT truncates
    # at group_concat_max_len (1,024 bytes by default, about 170 ids).
    mini_image_ids: dict[int, list[int]] = {}
    for r in await fetch_all(
        "SELECT pi.puzzle_id, pi.media_id FROM puzzle_images pi "
        "JOIN puzzles p ON p.id = pi.puzzle_id "
        f"WHERE p.hunt_id = %s AND {is_mini_sql('p')} "
        "ORDER BY pi.puzzle_id, pi.media_id",
        (hunt_id,),
    ):
        mini_image_ids.setdefault(int(r["puzzle_id"]), []).append(int(r["media_id"]))
    minis_by_id = {}
    for m in mini_rows:
        parent = puzzles.get(m["mini_of"])
        if parent is not None:
            mini = _puzzle_payload(m, guild_snowflake, hunt_view)
            # What a child never is: derive_meta_kind / derive_is_minimeta and
            # the sparkline run over top-level puzzles only.
            mini.update({
                "is_meta": False, "meta_kind": None, "is_minimeta": False,
                "feeds_nothing": False, "voice_channel_id": None, "voice_url": None,
                "voice_count": 0, "activity": None,
                # A mini isn't on the board, so its own images reach it only
                # here: the board checks an image-only link against them.
                "image_media_ids": mini_image_ids.get(m["id"], []),
            })
            parent["mini_puzzles"].append(mini)
            minis_by_id[m["id"]] = mini

    sheet_rows = await fetch_all(
        "SELECT s.id, s.puzzle_id, s.puzzle_name, s.google_page_id, "
        "s.google_sheet_id, s.on_solved_sheet, s.given_matching "
        "FROM additional_sheets s JOIN puzzles ON puzzles.id = s.puzzle_id "
        "WHERE puzzles.hunt_id = %s",
        (hunt_id,),
    )
    for s in sheet_rows:
        puz = puzzles.get(s["puzzle_id"]) or minis_by_id.get(s["puzzle_id"])
        if puz is not None:
            puz["sheets"].append({
                "id": s["id"], "name": s["puzzle_name"], "page_id": s["google_page_id"],
                "url": additional_sheet_location(hunt_view, SimpleNamespace(
                    google_sheet_id=s["google_sheet_id"],
                    on_solved_sheet=bool(s["on_solved_sheet"]),
                    google_page_id=s["google_page_id"])).url,
                # The given answers' matching tab (migration 082): never unlinked or deleted.
                "matching": bool(s["given_matching"]),
            })

    # Every answer of the hunt, in position order, for top-level puzzles and minis.
    answer_rows = await fetch_all(
        "SELECT a.id, a.puzzle_id, a.answer, a.position, a.feeds_nothing "
        "FROM puzzle_answers a JOIN puzzles p ON p.id = a.puzzle_id "
        "WHERE p.hunt_id = %s AND a.`given` = 0 ORDER BY a.puzzle_id, a.position, a.id",
        (hunt_id,),
    )
    stored_placements: dict[int, list[int]] = {}
    for r in await fetch_all(
        "SELECT ap.answer_id, ap.tag_group_id "
        "FROM answer_placements ap JOIN puzzle_answers a ON a.id = ap.answer_id "
        "JOIN puzzles p ON p.id = a.puzzle_id WHERE p.hunt_id = %s AND a.`given` = 0 "
        "ORDER BY ap.answer_id, ap.tag_group_id",
        (hunt_id,),
    ):
        stored_placements.setdefault(r["answer_id"], []).append(r["tag_group_id"])
    for a in answer_rows:
        top = puzzles.get(a["puzzle_id"])
        owner = top or minis_by_id.get(a["puzzle_id"])
        if owner is not None:
            # Effective placements: only groups the puzzle feeds that still have a
            # target. Minis are never placed.
            eligible = _eligible_group_ids(top) if top is not None else set()
            owner["answers"].append({
                "id": a["id"], "answer": a["answer"], "position": a["position"],
                "feeds_nothing": bool(a.get("feeds_nothing")) if top is not None else False,
                "placements": [g for g in stored_placements.get(a["id"], [])
                               if g in eligible],
            })

    # Given answers (migration 081), apart from `answers`: a puzzle's own answers
    # drive its solved state; these are only what it hands out.
    given_rows = await fetch_all(
        "SELECT a.id, a.puzzle_id, a.answer, a.position, a.feeds_nothing "
        "FROM puzzle_answers a JOIN puzzles p ON p.id = a.puzzle_id "
        "WHERE p.hunt_id = %s AND a.`given` = 1 ORDER BY a.puzzle_id, a.position, a.id",
        (hunt_id,),
    )
    # Where each given answer is placed: on a mini, through the mini's hidden
    # Minimeta group. The dashboard is told mini puzzle ids, never the group ids,
    # and the hidden groups appear nowhere else in the payload.
    hidden_group_mini: dict[int, int] = {}  # hidden group id -> its mini's puzzle id
    for h in await fetch_all(
        "SELECT g.id, g.target_puzzle_id, g.expected_feeding_answers, "
        "g.expected_feeding_answers_confirmed "
        "FROM tag_group g WHERE g.hunt_id = %s AND g.type = 'Minimeta' ORDER BY g.id",
        (hunt_id,),
    ):
        mini = minis_by_id.get(h["target_puzzle_id"])
        # The first group of a mini is its own (as the store's get_given_groups reads it).
        if mini is not None and "given_expected" not in mini:
            hidden_group_mini[h["id"]] = h["target_puzzle_id"]
            mini["given_expected"] = h["expected_feeding_answers"]
            mini["given_expected_confirmed"] = bool(h["expected_feeding_answers_confirmed"])
    for mini in minis_by_id.values():
        mini.setdefault("given_expected", None)
        mini.setdefault("given_expected_confirmed", True)
    placed_minis: dict[int, set[int]] = {}  # given answer id -> mini ids
    for r in await fetch_all(
        "SELECT ap.answer_id, ap.tag_group_id "
        "FROM answer_placements ap JOIN puzzle_answers a ON a.id = ap.answer_id "
        "JOIN puzzles p ON p.id = a.puzzle_id WHERE p.hunt_id = %s AND a.`given` = 1 "
        "ORDER BY ap.answer_id, ap.tag_group_id",
        (hunt_id,),
    ):
        mid = hidden_group_mini.get(r["tag_group_id"])
        if mid is not None:
            placed_minis.setdefault(r["answer_id"], set()).add(mid)
    for g in given_rows:
        top = puzzles.get(g["puzzle_id"])
        if top is not None:
            on = placed_minis.get(g["id"], set())
            top["given_answers"].append({
                "id": g["id"], "answer": g["answer"], "position": g["position"],
                "feeds_nothing": bool(g.get("feeds_nothing")),
                # In the order the parent's mini_puzzles are listed.
                "placed_on": [m["id"] for m in top["mini_puzzles"] if m["id"] in on],
            })

    # A parent's roll-up on its hidden Minimeta group — excluded from
    # get_rollups_by_tag_group since it is not a group badge. Attach stale/error
    # directly to the parent puzzle (the group's target).
    rollup_rows = await fetch_all(
        "SELECT g.target_puzzle_id, r.last_ok, r.last_error FROM rollups r "
        "JOIN tag_group g ON g.id = r.tag_group_id "
        "WHERE r.hunt_id = %s AND g.type = 'Minimeta'",
        (hunt_id,),
    )
    for r in rollup_rows:
        puz = puzzles.get(r["target_puzzle_id"])
        if puz is not None:
            puz["rollup_stale"] = not r["last_ok"]
            puz["rollup_error"] = r["last_error"]

    # Activity sparkline: unsolved top-level puzzles only (solved ones have none;
    # minis are recorded but not drawn). Solved puzzles' slots are still read:
    # the whole hunt's chat sets the scale bars are drawn on (hunt_full_chat).
    # Decoration only: if this query fails the
    # list still loads, with no sparklines (not empty ones, which would read as
    # "nobody has touched it").
    try:
        slot_rows = await fetch_all(
            "SELECT s.puzzle_id, s.slot_start, s.chat_count, s.sheet_edited "
            "FROM puzzle_activity_slots s JOIN puzzles p ON p.id = s.puzzle_id "
            f"WHERE p.hunt_id = %s AND NOT {is_mini_sql('p')} "
            "ORDER BY s.slot_start",
            (hunt_id,),
        )
    except Exception:
        logger.exception("Activity slots query failed for hunt %s", hunt_id)
        slot_rows = None
    slots_by_puzzle: dict[int, list] = {}
    for r in slot_rows or []:
        slots_by_puzzle.setdefault(r["puzzle_id"], []).append(
            (r["slot_start"], int(r["chat_count"]), bool(r["sheet_edited"])))
    full_chat = hunt_full_chat([int(r["chat_count"]) for r in slot_rows or []])
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    for pid, puz in puzzles.items():
        puz["activity"] = None
        if puz["solved"] or slot_rows is None:
            continue
        slots = slots_by_puzzle.get(pid, [])
        start = start_times.get(pid) or (slots[0][0] if slots else None)
        if start is None:
            continue
        act = squash(slots, start, now)
        act["last_sheet_edit_at"] = _iso(act["last_sheet_edit_at"])
        act["full_chat"] = full_chat
        puz["activity"] = act

    puzzle_list = list(puzzles.values())
    derive_meta_kind(puzzle_list)
    derive_is_minimeta(puzzle_list)
    return puzzle_list


async def get_hunt_sheets(hunt):
    """The hunt's OWN working sheets -- those belonging to no puzzle.

    A separate query rather than a widening of the puzzle-sheet join in
    get_hunt_puzzles: that join's output is attached to a puzzle dict, and these
    rows have no puzzle. (Turning it into a LEFT JOIN would change nothing either
    -- its `WHERE puzzles.hunt_id = %s` discards the null side.)

    Ordered by id so the dashboard numbers them the same way !list_sheets does.
    """
    rows = await fetch_all(
        "SELECT id, puzzle_name, google_page_id FROM additional_sheets "
        "WHERE hunt_id = %s AND puzzle_id IS NULL ORDER BY id ASC",
        (hunt["id"],),
    )
    hunt_view = _hunt_sheets_view(hunt)
    return [
        {"id": r["id"], "name": r["puzzle_name"], "page_id": r["google_page_id"],
         "url": hunt_sheet_location(hunt_view, r["google_page_id"]).url}
        for r in rows
    ]


def derive_meta_kind(puzzles):
    """Annotate each puzzle dict in-place with ``meta_kind`` — the single label
    shown for a target puzzle, derived (not stored on the puzzle) from the feeder
    edges of the group(s) it is the target of, by ``bot.core.matching.classify_meta``
    (the one rule; see its docstring). The target's own edge on its group is
    not a feeder edge (``is_target_of`` rounds are skipped). Non-targets get ``None``.

    Mutates and returns ``puzzles`` (a list of the dicts built by get_hunt_puzzles).
    """
    is_meta_by_id = {p["id"]: p["is_meta"] for p in puzzles}
    group_feeders = {}  # tag_group_id -> list[(feeder_puzzle_id, edge_type)]
    for p in puzzles:
        for r in p["rounds"]:
            if not r["is_target_of"]:
                for e in r["edges"]:
                    group_feeders.setdefault(r["id"], []).append((p["id"], e))

    for p in puzzles:
        if not p["is_meta"]:
            p["meta_kind"] = None
            continue
        target_groups = [r for r in p["rounds"] if r["is_target_of"]]
        group_types = {r.get("group_type") for r in target_groups}
        feeders = [fe for r in target_groups for fe in group_feeders.get(r["id"], [])]
        feeds_are_targets = [bool(is_meta_by_id.get(pid)) for pid, edge in feeders if edge == "feeds"]
        has_informs = any(edge == "informs" for _, edge in feeders)
        # A puzzle that is the target of several groups: Runaround wins, and
        # Capstone is the stored-type fallback if any of them is one.
        gtype = ("Runaround" if "Runaround" in group_types
                 else "Capstone" if "Capstone" in group_types else None)
        p["meta_kind"] = classify_meta(gtype, feeds_are_targets, has_informs)
    return puzzles


def target_kinds(tags):
    """{target puzzle id: its ``meta_kind``} from get_page_key_rows' *tags*, by
    derive_meta_kind, without loading the hunts' boards."""
    targets = {t["target_puzzle_id"] for t in tags if t["target_puzzle_id"]}
    puzzles: dict[int, dict] = {pid: {"id": pid, "is_meta": True, "rounds": []} for pid in targets}
    for t in tags:
        pid = t["puzzle_id"]
        puzzles.setdefault(pid, {"id": pid, "is_meta": False, "rounds": []})["rounds"].append({
            "id": t["group_id"], "is_target_of": t["target_puzzle_id"] == pid,
            "edges": [t["edge_type"]], "group_type": t["group_type"]})
    return {p["id"]: p["meta_kind"] for p in derive_meta_kind(list(puzzles.values())) if p["is_meta"]}


def derive_is_minimeta(puzzles):
    """Annotate each puzzle dict in-place with ``is_minimeta`` -- derived, not stored:
    True iff the puzzle owns mini-puzzle children (the structural signal, as
    PuzzleData.is_minimeta is hydrated). ``puzzle_type`` plays no part: it is
    the solvers' own free-form label.
    """
    for p in puzzles:
        p["is_minimeta"] = bool(p.get("mini_puzzles"))
    return puzzles


def _load_notes(raw):
    if not raw:
        return []
    try:
        notes = json.loads(raw)
        return notes if isinstance(notes, list) else []
    except (ValueError, TypeError):
        return []


async def get_all_tag_groups(hunt_id):
    """Every tag_group in the hunt (id, name, group_code, type), so build_board
    can surface bare groups — ones with no tagged puzzles yet — as drop targets."""
    rows = await fetch_all(
        "SELECT tg.id, tg.name, tg.group_code, tg.type, tg.target_puzzle_id, "
        "tg.category_id, tg.priority, tg.expected_feeding_answers, "
        "tg.expected_feeding_answers_confirmed, tp.channel_id AS target_channel_id, "
        "tg.google_sheet_id, tg.url, sf.last_edit_at AS file_edit_at "
        "FROM tag_group tg LEFT JOIN puzzles tp ON tp.id = tg.target_puzzle_id "
        "LEFT JOIN sheet_files sf ON sf.hunt_id = tg.hunt_id "
        "AND sf.spreadsheet_id = tg.google_sheet_id AND sf.kind = 'group' "
        "AND tg.google_sheet_id <> '' "
        "WHERE tg.hunt_id = %s AND COALESCE(tg.type, '') <> 'Minimeta' ORDER BY tg.id ASC",
        (hunt_id,),
    )
    # Every group naming each file, oldest first: one file often holds several.
    sharing = {}
    for r in rows:
        if r.get("google_sheet_id"):
            sharing.setdefault(r["google_sheet_id"], []).append(r["name"])
    return [
        {
            # The group's file (sheet engine stage 4): its link, when a person
            # last edited it, and every group it is the file of.
            "file_id": r.get("google_sheet_id") or "",
            "file_url": spreadsheet_link(r.get("google_sheet_id")),
            "file_edit_at": _iso(r.get("file_edit_at")) if r.get("google_sheet_id") else None,
            "file_groups": sharing.get(r.get("google_sheet_id"), []),
            "page_url": r.get("url") or None,      # its own page on the hunt site
            "id": r["id"], "name": r["name"], "group_code": r["group_code"],
            "type": r["type"], "target_puzzle_id": r["target_puzzle_id"],
            "priority": r.get("priority"),      # as stored: see attach_priorities
            "own_category": has_own_category(
                r["target_puzzle_id"], r.get("category_id"), r.get("target_channel_id")),
            "has_category": has_category(r.get("category_id"), r.get("target_channel_id")),
            "expected_feeding_answers": r.get("expected_feeding_answers"),
            "expected_feeding_answers_confirmed": bool(
                r.get("expected_feeding_answers_confirmed", True)),
        }
        for r in rows
    ]


def has_category(category_id, target_channel_id):
    """Whether a group's home is a Discord category, with or without a target.

    The home (tag_group.category_id) is a category unless it is unset or is
    the target puzzle's channel (a meta made in place; see TagGroupData). The
    delete dialog uses this to say whether a category goes too. DB-only."""
    if not category_id:
        return False
    return int(category_id) != int(target_channel_id or 0)


def has_own_category(target_puzzle_id, category_id, target_channel_id):
    """Whether a group with a target has a Discord category of its own.

    A target group's home (tag_group.category_id) is either its own category, or
    — for a meta made in place — its target puzzle's channel (see TagGroupData).
    So it has its own category exactly when the home is set and is not the
    target's channel. Target-less groups report False: extract/fold only apply
    to metas. DB-only, so the board can say it without touching Discord; the
    extract/fold routes re-check against the live guild."""
    if not target_puzzle_id or not category_id:
        return False
    return int(category_id) != int(target_channel_id or 0)


async def get_rollups_by_tag_group(hunt_id):
    """Map each meta tag_group in the hunt to its roll-up sheet's freshness, for the
    dashboard "sheet stale" badge (M5). A group with no rollup row is treated as
    not-stale (never refreshed yet, or no sheet). Includes source_mode (M7)."""
    rows = await fetch_all(
        # A hidden Minimeta group's roll-up is a parent puzzle's table, not a group
        # badge: it is attached to the puzzle in get_hunt_puzzles instead. The
        # join also leaves out any row with no group (tag_group_id NULL).
        "SELECT r.tag_group_id, r.last_ok, r.last_error, r.source_mode FROM rollups r "
        "JOIN tag_group g ON g.id = r.tag_group_id "
        "WHERE r.hunt_id = %s AND COALESCE(g.type, '') <> 'Minimeta'",
        (hunt_id,),
    )
    return {
        row["tag_group_id"]: {
            "stale": not row["last_ok"],
            "error": row["last_error"],
            "source_mode": row.get("source_mode") or "round",
        }
        for row in rows
    }


def build_board(puzzles, rollups_by_tag_group=None, all_groups=None):
    """Group a flat puzzle list into tag groups (metas) for the dashboard board.

    Returns a list of groups plus an "Unassigned" bucket. Each group reports its
    target solution and feeder solve counts, plus whether its roll-up sheet is stale
    (from rollups_by_tag_group). Puzzles in several groups appear in each.

    all_groups (every tag_group in the hunt) surfaces bare groups — ones with no
    tagged puzzles yet — as empty drop targets on the arrange view. Without it
    build_board only sees groups some puzzle references, so a freshly-created
    empty group would be invisible and could never receive puzzles.
    """
    rollups_by_tag_group = rollups_by_tag_group or {}
    group_info = {g["id"]: g for g in (all_groups or [])}
    groups = {}
    order = []

    def ensure(tag_group_id, name, group_code, bucket=None):
        if tag_group_id not in groups:
            ru = rollups_by_tag_group.get(tag_group_id, {})
            groups[tag_group_id] = {
                "tag_group_id": tag_group_id,
                "name": name,
                "group_code": group_code,
                "bucket": bucket,
                "puzzles": [],
                "target_solution": None,
                "target_solved": False,
                "num_feeders": 0,
                "num_solved_feeders": 0,
                "rollup_stale": bool(ru.get("stale", False)),
                "rollup_error": ru.get("error"),
                "source_mode": ru.get("source_mode") or "round",
                "group_type": group_info.get(tag_group_id, {}).get("type"),
                "target_puzzle_id": group_info.get(tag_group_id, {}).get("target_puzzle_id") or 0,
                "priority": group_info.get(tag_group_id, {}).get("priority"),
                "priority_info": group_info.get(tag_group_id, {}).get("priority_info"),
                "own_category": bool(group_info.get(tag_group_id, {}).get("own_category")),
                "has_category": bool(group_info.get(tag_group_id, {}).get("has_category")),
                "page_url": group_info.get(tag_group_id, {}).get("page_url"),
                "file_url": group_info.get(tag_group_id, {}).get("file_url"),
                "file_edit_at": group_info.get(tag_group_id, {}).get("file_edit_at"),
                "file_groups": group_info.get(tag_group_id, {}).get("file_groups") or [],
                "expected_feeding_answers": group_info.get(
                    tag_group_id, {}).get("expected_feeding_answers"),
                "expected_feeding_answers_confirmed": bool(group_info.get(
                    tag_group_id, {}).get("expected_feeding_answers_confirmed", True)),
            }
            order.append(tag_group_id)
        return groups[tag_group_id]

    for puz in puzzles:
        for rnd in puz["rounds"]:
            grp = ensure(rnd["id"], rnd["name"], rnd["group_code"])
            grp["puzzles"].append(puz)
            if rnd["is_target_of"]:
                grp["target_solved"] = puz["solved"]
                grp["target_solution"] = puz["solution"]
            else:
                grp["num_feeders"] += 1
                if puz["solved"]:
                    grp["num_solved_feeders"] += 1
        # Unassigned Feeders bucket: a non-meta puzzle with an answer that is
        # neither placed on a feeds-target meta nor marked no-meta (see
        # _is_unassigned_payload). It still appears under any group it informs, or
        # with a target that it is a grab-bag ('none') member of, but also surfaces
        # here. A puzzle in a plain group (no target) does not (user, 2026-12-27).
        # Target puzzles are excluded from these two card groups only: one is
        # unassigned by the same rule as any puzzle (the Matching panel and sheet
        # list it), but it keeps the single card under its own group (user,
        # 2026-12-11). Minis are already absent: get_hunt_puzzles drops every
        # puzzle with a subpuzzle tag (a mini); the mini_of tests here are a backstop.
        # Feeds Nothing bucket: a non-meta puzzle with an excluded answer, or one
        # flagged feeds-nothing as a whole. Answer-level, like Unassigned: placing
        # one answer clears the puzzle flag, but its other excluded answers still
        # belong here. A puzzle with both an excluded and an unassigned answer
        # appears in both buckets.
        if not puz["is_meta"] and not puz.get("mini_of") and (
                puz.get("feeds_nothing")
                or any(a.get("feeds_nothing") for a in puz.get("answers") or [])):
            grp = ensure(-1, "Feeds Nothing", None, bucket="feeds_nothing")
            grp["puzzles"].append(puz)
            grp["num_feeders"] += 1
            if puz["solved"]:
                grp["num_solved_feeders"] += 1
        if _is_unassigned_payload(puz, group_info):
            grp = ensure(0, "Unassigned Feeders", None, bucket="unassigned")
            grp["puzzles"].append(puz)
            grp["num_feeders"] += 1
            if puz["solved"]:
                grp["num_solved_feeders"] += 1

    # Surface bare groups (no tagged puzzles) as empty drop targets, appended
    # after the puzzle-populated ones. Only groups with a group_code can be drop
    # targets on the arrange view, so skip the codeless ones.
    for g in (all_groups or []):
        if g.get("group_code"):
            ensure(g["id"], g["name"], g["group_code"])

    # Per-group signals for ranking: feeder edge types, which puzzle ids feed
    # each group (for metameta detection), and whether each target is solved.
    # meta-vs-capstone is edge-derived (any 'feeds' feeder = meta; informs-only
    # = capstone) so it stays correct even when the stored type is stale —
    # the stored type is only a fallback for a group with no feeders yet.
    feeder_edges = {}    # gid -> set of feeder edge types
    feeder_pids = {}     # gid -> list[int] of puzzle ids with a "feeds" edge
    target_solved = {}   # gid -> bool
    is_meta_by_id = {p["id"]: p["is_meta"] for p in puzzles}

    for puz in puzzles:
        for rnd in puz["rounds"]:
            gid = rnd["id"]
            if rnd["is_target_of"]:
                target_solved[gid] = puz["solved"]
            else:
                feeder_edges.setdefault(gid, set()).update(rnd["edges"])
                if "feeds" in rnd["edges"]:
                    feeder_pids.setdefault(gid, []).append(puz["id"])

    def _is_capstone(gid):
        edges = feeder_edges.get(gid, set())
        if "feeds" in edges:
            return False
        if "informs" in edges:
            return True
        return group_info.get(gid, {}).get("type") == "Capstone"

    def _meta_sub_rank(gid):
        # 0 = runaround (stored type), 1 = metameta (all feeds-feeders are metas),
        # 2 = regular meta.
        if group_info.get(gid, {}).get("type") == "Runaround":
            return 0
        pids = feeder_pids.get(gid, [])
        if pids and all(is_meta_by_id.get(pid) for pid in pids):
            return 1
        return 2

    def _kind_rank(gid):
        # Runaround, metameta, meta, capstone, then a plain group (no target).
        if not (group_info.get(gid, {}).get("target_puzzle_id") or gid in target_solved):
            return 4
        return 3 if _is_capstone(gid) else _meta_sub_rank(gid)

    def _sort_key(gid):
        # Unassigned Feeders, then Feeds Nothing (the dashboard places the buckets).
        # Then the unsolved groups: most wanted first, then by kind, then oldest
        # first (group ids are in creation order). Then the solved ones, by kind.
        if gid <= 0:
            return (0, 0, 0, -gid)
        if target_solved.get(gid):
            return (2, 0, _kind_rank(gid), gid)
        priority = group_info.get(gid, {}).get("priority")
        wanted = PRIORITIES.index(priority if priority in PRIORITIES else UNSET)
        return (1, -wanted, _kind_rank(gid), gid)

    return [groups[gid] for gid in sorted(order, key=_sort_key)]


# --- Activity ---------------------------------------------------------------

def get_evidence(hunt_id, source_puzzle_id=None, target_puzzle_id=None):
    """Return evidence items for a hunt with resolved source and target names.

    source_puzzle_id/source_puzzle_name are None for evidence that belongs to
    the hunt rather than to any one puzzle; source_sheet_id/source_sheet_name
    name a hunt-level working sheet instead, and source_region_id/
    source_region_name a region drawn on a canvas. media_url is relative so it
    works on whichever origin is serving the SPA.
    """
    from bot.store import EvidenceJsonDb
    from bot.core.puzzle_service import (
        resolve_puzzle_names, resolve_region_names, resolve_sheet_names)
    items = EvidenceJsonDb.get_all(hunt_id, source_puzzle_id=source_puzzle_id, target_puzzle_id=target_puzzle_id)
    puzzle_ids = ({i.source_puzzle_id for i in items if i.source_puzzle_id}
                  | {i.target_puzzle_id for i in items if i.target_puzzle_id})
    names = resolve_puzzle_names(puzzle_ids)
    sheet_names = resolve_sheet_names(
        getattr(i, "source_sheet_id", None) for i in items)
    # Batched like the other two: a canvas with many informs-regions would
    # otherwise be an N+1 down the length of the evidence board.
    region_names = resolve_region_names(
        getattr(i, "source_region_id", None) for i in items)
    return [
        {
            "id": i.id,
            "source_puzzle_id": i.source_puzzle_id,
            "source_puzzle_name": names.get(i.source_puzzle_id, "") if i.source_puzzle_id else None,
            "source_sheet_id": i.source_sheet_id,
            "source_sheet_name": (sheet_names.get(i.source_sheet_id) or f"Sheet {i.source_sheet_id}")
                                 if i.source_sheet_id else None,
            "source_region_id": getattr(i, "source_region_id", None),
            # Same shape and same last-ditch fallback as the sheet above: the
            # DAO already applies the label/canvas-name/filename chain, so a
            # miss here means the region row itself went away.
            "source_region_name": (region_names.get(getattr(i, "source_region_id", None))
                                   or f"Region {i.source_region_id}")
                                  if getattr(i, "source_region_id", None) else None,
            "target_puzzle_id": i.target_puzzle_id,
            "target_puzzle_name": names.get(i.target_puzzle_id, "") if i.target_puzzle_id else None,
            "note": i.note,
            "media_id": i.media_id,
            "media_url": f"/api/media/{i.media_id}" if i.media_id else None,
            "used": i.used,
            "created_at": i.created_at.isoformat() if i.created_at else None,
        }
        for i in items
    ]


# --- Messages -----------------------------------------------------------------

async def get_channel_messages(channel_id, before=None, limit=50):
    """Return up to `limit` messages for a channel, ascending by id (render order).
    `before` is an exclusive snowflake cursor for scrolling into history."""
    limit = max(1, min(int(limit), 200))
    if before:
        rows = await fetch_all(
            "SELECT id, author_id, author_name, author_avatar, kind, content, embeds, "
            "reference_id, created_at, edited_at FROM messages "
            "WHERE channel_id=%s AND id < %s ORDER BY id DESC LIMIT %s",
            (channel_id, before, limit),
        )
    else:
        rows = await fetch_all(
            "SELECT id, author_id, author_name, author_avatar, kind, content, embeds, "
            "reference_id, created_at, edited_at FROM messages "
            "WHERE channel_id=%s ORDER BY id DESC LIMIT %s",
            (channel_id, limit),
        )
    rows = list(reversed(rows))  # ascending for the viewer
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    placeholders = ",".join(["%s"] * len(ids))
    atts = await fetch_all(
        "SELECT id, message_id, filename, content_type, size, local_path, download_status "
        f"FROM message_attachments WHERE message_id IN ({placeholders})",
        tuple(ids),
    )
    by_msg = {}
    for a in atts:
        by_msg.setdefault(a["message_id"], []).append({
            "id": str(a["id"]),
            "filename": a["filename"],
            "content_type": a["content_type"],
            "size": a["size"],
            "url": (f"/api/attachments/{a['id']}" if a["download_status"] == 1 else None),
        })
    out = []
    for r in rows:
        out.append({
            "id": str(r["id"]),
            "author_id": str(r["author_id"]),
            "author_name": r["author_name"],
            "author_avatar": r["author_avatar"],
            "kind": r["kind"],
            "content": r["content"],
            "embeds": (json.loads(r["embeds"]) if r["embeds"] else []),
            "reference_id": (str(r["reference_id"]) if r["reference_id"] else None),
            "created_at": _iso(r["created_at"]) if isinstance(r["created_at"], datetime.datetime) else r["created_at"],
            "edited_at": (_iso(r["edited_at"]) if isinstance(r["edited_at"], datetime.datetime) else None),
            "attachments": by_msg.get(r["id"], []),
        })
    return out


async def get_own_last_message_ids(channel_ids, author_id, after_id):
    """{channel_id: id of author_id's latest message newer than after_id} for the
    given channels. *after_id* is the unread baseline: an own message at or below
    it cannot raise a marker, and the bound keeps this to the (channel_id, id)
    index's recent rows instead of every message the hunt has ever had (there is
    no index on author_id)."""
    if not channel_ids:
        return {}
    placeholders = ",".join(["%s"] * len(channel_ids))
    rows = await fetch_all(
        "SELECT channel_id, MAX(id) AS last_id FROM messages "
        f"WHERE author_id = %s AND id > %s AND channel_id IN ({placeholders}) "
        "GROUP BY channel_id",
        (author_id, after_id, *channel_ids),
    )
    return {r["channel_id"]: r["last_id"] for r in rows}


async def get_unread_counts(markers):
    """{channel_id: {"unread", "last_id"}} counting human messages (kind 0) newer
    than each channel's marker, in one query. Channels with none are absent."""
    if not markers:
        return {}
    pairs = " OR ".join(["(channel_id = %s AND id > %s)"] * len(markers))
    params = tuple(v for cid, marker in markers.items() for v in (cid, marker))
    rows = await fetch_all(
        "SELECT channel_id, COUNT(*) AS unread, MAX(id) AS last_id FROM messages "
        f"WHERE kind = 0 AND ({pairs}) GROUP BY channel_id",
        params,
    )
    return {r["channel_id"]: {"unread": r["unread"], "last_id": r["last_id"]} for r in rows}


async def get_messages_by_ids(ids):
    """{id: row} with the fields the unread list shows for a channel's last message."""
    if not ids:
        return {}
    placeholders = ",".join(["%s"] * len(ids))
    rows = await fetch_all(
        "SELECT id, author_name, content, created_at FROM messages "
        f"WHERE id IN ({placeholders})",
        tuple(ids),
    )
    return {r["id"]: r for r in rows}


async def get_attachment_with_channel(attachment_id):
    """Attachment row plus the channel it belongs to, for auth + file serving."""
    return await fetch_one(
        "SELECT a.id, a.filename, a.content_type, a.local_path, a.download_status, "
        "m.channel_id FROM message_attachments a JOIN messages m ON m.id = a.message_id "
        "WHERE a.id = %s LIMIT 1",
        (attachment_id,),
    )


# --- Google account links & Drive shares --------------------------------------

async def get_user_google_link(discord_user_id: int):
    """One user's linked Google account ({google_email, linked_at}), or None."""
    row = await fetch_one(
        "SELECT discord_user_id, google_sub, google_email, linked_at "
        "FROM user_google_links WHERE discord_user_id = %s LIMIT 1",
        (int(discord_user_id),),
    )
    if row is None:
        return None
    linked_at = row.get("linked_at")
    return {
        "discord_user_id": int(row["discord_user_id"]),
        "google_sub": row["google_sub"],
        "google_email": row["google_email"],
        "linked_at": _iso(linked_at) if isinstance(linked_at, datetime.datetime) else linked_at,
    }


async def get_user_shared_files(discord_user_id: int, file_ids) -> dict[str, str]:
    """{drive_file_id: google_email} for the subset of *file_ids* already
    recorded in drive_user_shares for *discord_user_id*."""
    ids = [str(f) for f in file_ids if f]
    if not ids:
        return {}
    placeholders = ",".join(["%s"] * len(ids))
    rows = await fetch_all(
        "SELECT drive_file_id, google_email FROM drive_user_shares "
        f"WHERE discord_user_id = %s AND drive_file_id IN ({placeholders})",
        (int(discord_user_id), *ids),
    )
    return {str(r["drive_file_id"]): str(r["google_email"]) for r in rows}


async def upsert_user_google_link(discord_user_id: int, google_sub: str, google_email: str) -> None:
    """Link (or re-link) *discord_user_id* to a verified Google account. Same
    statement as the bot store's GoogleLinkDb.upsert, on the web pool."""
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    await execute(
        "INSERT INTO user_google_links "
        "(discord_user_id, google_sub, google_email, linked_at) "
        "VALUES (%s, %s, %s, %s) "
        "ON DUPLICATE KEY UPDATE "
        "google_sub = VALUES(google_sub), "
        "google_email = VALUES(google_email), "
        "linked_at = VALUES(linked_at)",
        (int(discord_user_id), google_sub, google_email.strip().lower(), now),
    )


async def has_active_drive_shares(discord_user_id: int) -> bool:
    """Whether a Drive share record remains for *discord_user_id* on an active
    hunt. With no link left, that is a revoke that failed at unlink; unlinking
    again retries it (google_auth.unlink_google)."""
    row = await fetch_one(
        "SELECT 1 AS pending FROM drive_user_shares s JOIN hunts h ON h.id = s.hunt_id "
        "WHERE s.discord_user_id = %s AND h.archived = 0 LIMIT 1",
        (int(discord_user_id),),
    )
    return row is not None


async def unlink_user_google_link(discord_user_id: int):
    """Remove *discord_user_id*'s Google link; the previous link, or None."""
    prev = await get_user_google_link(discord_user_id)
    if prev is not None:
        await execute(
            "DELETE FROM user_google_links WHERE discord_user_id = %s",
            (int(discord_user_id),),
        )
    return prev
