import os
import threading
import time
from typing import Any, Optional, Protocol, Sequence, cast

import mysql.connector
from mysql.connector.abstracts import MySQLConnectionAbstract


class DictCursor(Protocol):
    """The dict-row cursor surface the DAOs use (``cursor(dictionary=True)``).

    mysql-connector types the generic ``cursor()`` as returning the abstract
    cursor, whose fetches yield ``RowType | Dict[...]`` unions; the concrete
    dict cursors (pure-Python and C-extension) share no dict-typed base class.
    This protocol pins the actual runtime shape: rows are always dicts.
    """

    def execute(self, operation: str, params: Sequence[Any] = ...) -> Any: ...
    def executemany(self, operation: str, seq_params: Sequence[Sequence[Any]]) -> Any: ...
    def fetchone(self) -> Optional[dict[str, Any]]: ...
    def fetchall(self) -> list[dict[str, Any]]: ...
    def close(self) -> Any: ...
    @property
    def lastrowid(self) -> Optional[int]: ...

from .puzzle_settings import GuildSettings
from .puzzle_data import PuzzleData, MissingPuzzleError, AdditionalSheetData
from .tag_group_data import TagGroupData, resolve_group, GroupMatch, split_group_and_answer, GroupSplit, SUBPUZZLE_EDGE, MINIMETA_GROUP_TYPE  # noqa: F401  (re-exports)
from .subpuzzle_sql import is_mini_sql, mini_parent_sql  # noqa: F401  (re-exports)
from .rollup_data import RollupData
from .hunt_data import HuntData
from .evidence_data import EvidenceData
from .media_data import MediaData
from .canvas_data import CanvasRegionData, HuntCanvasData
from .markup_data import MediaMarkupData
from .puzzle_image_data import PuzzleImageData
from .mysqldb import MySQLPuzzleJsonDb, MySQLGuildSettingsDb, MySQLTagGroupJsonDb, MySQLHuntJsonDb, MySQLAdditionalSheetsDb, MySQLChannelActivityDb, MySQLRollupJsonDb, MySQLEvidenceDb, MySQLTagGroupCategoryDb, MySQLHuntCategoryDb, MySQLMessageDb, MySQLMediaDb, MySQLHuntCanvasDb, MySQLCanvasRegionDb, MySQLMediaMarkupDb, MySQLPuzzleImageDb, MySQLHuntInviteDb, MySQLHuntAccessLogDb, MySQLMultiTeamDb, MySQLPuzzleActivityDb, MySQLSheetMoveDb, MySQLSheetFileDb, MySQLGoogleLinkDb, MySQLDriveShareDb

from bot.utils import config
from bot.core import metrics


class _CountingCursor:
    """Transparent proxy over a mysql cursor that counts and times statements.

    Everything but execute/executemany is forwarded untouched (attributes,
    iteration, context-manager use); errors propagate unchanged and the attempt
    is still counted.
    """

    def __init__(self, cursor):
        object.__setattr__(self, "_cursor", cursor)

    def _timed(self, fn, *args, **kwargs):
        metrics.DB_QUERIES.labels(**metrics.labels()).inc()
        start = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            metrics.DB_QUERY_SECONDS.observe(time.perf_counter() - start)

    def execute(self, *args, **kwargs):
        return self._timed(self._cursor.execute, *args, **kwargs)

    def executemany(self, *args, **kwargs):
        return self._timed(self._cursor.executemany, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._cursor, name)

    def __setattr__(self, name, value):
        setattr(self._cursor, name, value)

    def __iter__(self):
        return iter(self._cursor)

    def __next__(self):
        return next(self._cursor)

    def __enter__(self):
        self._cursor.__enter__()
        return self

    def __exit__(self, *exc):
        return self._cursor.__exit__(*exc)


class MySQLReconnector:
    # Every cursor()/commit()/rollback() call runs _ensure() synchronously on
    # whatever thread calls it -- for the bang/web write paths, that's the bot's
    # event loop. Without an explicit connect_timeout, mysql-connector-python
    # falls back to the OS socket default, which can block for tens of seconds
    # to minutes against an unreachable host -- stalling every command bot-wide
    # for the whole outage window (#89). Bound it so a down/unreachable MySQL
    # fails fast instead; this doesn't move the query off the event loop, but it
    # caps the worst-case per-call stall from "unbounded" to a few seconds.
    _CONNECT_TIMEOUT_SECONDS = 5

    def __init__(self, **cfg):
        cfg.setdefault("connect_timeout", self._CONNECT_TIMEOUT_SECONDS)
        self._cfg = cfg
        # Deliberately NOT connected here. These objects are constructed at module
        # import (bot/store/__init__.py, below), so connecting eagerly meant MySQL
        # being down at boot raised straight out of the import: the supervisor then
        # restart-looped a database that was still recovering, hammering it. Only
        # *established* connections self-heal (_ensure), so there was no retry to
        # save it either. Connecting on first use instead means the bot boots, and
        # the first query after MySQL returns simply succeeds.
        #
        # It also stops every ancillary script and test that merely imports the
        # package from requiring a live database.
        #
        # One connection PER THREAD (2026-11-28). A mysql.connector connection is
        # not safe to use from two threads at once, and this object is used from
        # the event loop AND from asyncio.to_thread workers (e.g. the voice
        # sweep). On test a worker query and the startup Drive-share reconcile
        # collided on one shared connection: "2013 Lost connection during query",
        # then the loop thread wedged inside ping() and the bot stopped. Each
        # thread now lazily opens and keeps its own; to_thread's pool reuses its
        # threads, so the count stays bounded by the pool size.
        self._local = threading.local()

    @property
    def _conn(self) -> Optional[MySQLConnectionAbstract]:
        return getattr(self._local, "conn", None)

    @_conn.setter
    def _conn(self, value: Optional[MySQLConnectionAbstract]) -> None:
        self._local.conn = value

    def _connect(self) -> MySQLConnectionAbstract:
        conn = cast(MySQLConnectionAbstract, mysql.connector.connect(**self._cfg))
        # Count it the moment it exists and is held, so any later close/dec
        # (even if setting autocommit raises) has a matching inc.
        self._conn = conn
        metrics.DB_CONNECTIONS.inc()
        # keep your existing behaviour
        conn.autocommit = True
        return conn

    def _ensure(self) -> MySQLConnectionAbstract:
        """Return a live connection, opening or reviving one as needed."""
        if self._conn is None:
            return self._connect()
        try:
            # Will reconnect automatically if dropped
            self._conn.ping(reconnect=True, attempts=2, delay=1)
        except Exception:
            try:
                self._conn.close()
            except Exception:
                pass
            # The old connection is gone whether or not close() raised.
            metrics.DB_CONNECTIONS.dec()
            # Forget it before reconnecting: if _connect() raises (DB down), a
            # retained closed handle would be pinged, closed and decremented
            # again on every later call, then revived in place by ping() with
            # no matching inc once the DB returns.
            self._conn = None
            return self._connect()
        return self._conn

    def cursor(self, *args, **kwargs):
        return _CountingCursor(self._ensure().cursor(*args, **kwargs))

    def dict_cursor(self) -> DictCursor:
        """A ``dictionary=True`` cursor, typed as such (see DictCursor)."""
        return cast(DictCursor, _CountingCursor(self._ensure().cursor(dictionary=True)))

    def commit(self):
        # No-op while autocommit is on (set in _connect and _ensure): every statement
        # commits itself, so there is no open transaction for this to close. Kept
        # because it is part of the connection surface a real transaction would need.
        #
        # Atomicity in this codebase comes from STATEMENT SHAPE, not from this call --
        # multi-statement operations are ordered so a mid-op failure is recoverable
        # (bulk_update_edge_type), collapsed into one statement (set_positions), or
        # backed by an FK cascade (delete_message). If a future operation genuinely
        # needs a transaction, run it on a DEDICATED autocommit=False connection: this
        # one is shared by several DAOs on the event loop, so an open transaction here
        # would span their interleaved statements.
        return self._ensure().commit()

    def rollback(self):
        return self._ensure().rollback()

    def close(self):
        if self._conn is None:
            return None
        try:
            return self._conn.close()
        except Exception:
            return None
        finally:
            metrics.DB_CONNECTIONS.dec()
            # Drop the dead handle so a later call reconnects rather than pinging
            # a closed connection.
            self._conn = None

    def __getattr__(self, name):
        """
        Forward everything else (e.g., .cmd_query, .database, etc.)
        to the underlying mysql.connector connection.

        Goes through _ensure() so a forwarded attribute works on a
        not-yet-connected reconnector, as it did when __init__ connected eagerly.
        """
        # Only reached when normal lookup fails, so _cfg/_conn (set in __init__)
        # never route here -- no recursion.
        return getattr(self._ensure(), name)

if config.storage == 'mysql':
    mydb = MySQLReconnector(
        host="localhost",
        user=config.mysql_username,
        password=config.mysql_password,
        database=config.database,
        charset="utf8mb4",
    )
    PuzzleJsonDb = MySQLPuzzleJsonDb(mydb=mydb)
    GuildSettingsDb = MySQLGuildSettingsDb(mydb=mydb)
    TagGroupJsonDb = MySQLTagGroupJsonDb(mydb=mydb)
    TagGroupCategoryDb = MySQLTagGroupCategoryDb(mydb=mydb)
    HuntCategoryDb = MySQLHuntCategoryDb(mydb=mydb)
    HuntJsonDb = MySQLHuntJsonDb(mydb=mydb)
    HuntInviteDb = MySQLHuntInviteDb(mydb=mydb)
    HuntAccessLogDb = MySQLHuntAccessLogDb(mydb=mydb)
    MultiTeamDb = MySQLMultiTeamDb(mydb=mydb)
    SheetsJsonDb = MySQLAdditionalSheetsDb(mydb=mydb)
    RollupsJsonDb = MySQLRollupJsonDb(mydb=mydb)
    # ONE MySQLReconnector for every DAO (2026-11-30). The names below
    # (activity_db, sheet_activity_conn, message_db_conn, bridge_channels_conn)
    # used to be separate MySQLReconnector instances, each giving a background
    # writer its own connection because a mysql.connector connection is not
    # thread-safe to share. Since the reconnector went per-thread (8d6a9b5a) that
    # isolation comes from threading.local, so the extra instances only multiplied
    # connections: five instances x (event loop + up to 16 to_thread workers) was a
    # worst case of ~85 per process against a shared MariaDB with
    # max_connections=151. They are now aliases of `mydb` (worst case ~17), kept so
    # call sites and test patch targets (patch("bot.store.bridge_channels_conn"))
    # still work. Do not give any of them its own instance again --
    # tests/test_store_single_connection_pool.py guards this.
    activity_db = mydb
    ChannelActivityDb = MySQLChannelActivityDb(mydb=activity_db)
    # Chat slot counts are written by the same ChannelActivity drain worker.
    PuzzleActivityDb = MySQLPuzzleActivityDb(mydb=activity_db)
    # The sheet-activity poller (bot/cogs/sheet_activity.py) writes from its own
    # asyncio.to_thread calls; per-thread connections keep it apart from the drain.
    sheet_activity_conn = mydb
    SheetActivityDb = MySQLPuzzleActivityDb(mydb=sheet_activity_conn)
    # Delayed tab moves (bot/cogs/sheet_moves.py's worker, and solve/unsolve).
    SheetMovesDb = MySQLSheetMoveDb(mydb=mydb)
    # The spreadsheets a hunt has, by kind (sheet engine stage 1).
    SheetFilesDb = MySQLSheetFileDb(mydb=mydb)
    # The bridge worker writes on a background thread (asyncio.to_thread).
    message_db_conn = mydb
    MessageDb = MySQLMessageDb(mydb=message_db_conn)
    EvidenceJsonDb = MySQLEvidenceDb(mydb=mydb)
    MediaJsonDb = MySQLMediaDb(mydb=mydb)
    CanvasJsonDb = MySQLHuntCanvasDb(mydb=mydb)
    CanvasRegionJsonDb = MySQLCanvasRegionDb(mydb=mydb)
    MediaMarkupJsonDb = MySQLMediaMarkupDb(mydb=mydb)
    PuzzleImageJsonDb = MySQLPuzzleImageDb(mydb=mydb)
    GoogleLinkDb = MySQLGoogleLinkDb(mydb=mydb)
    DriveShareDb = MySQLDriveShareDb(mydb=mydb)
    # The bridge cog's puzzle-channel gate queries run on a background thread via
    # asyncio.to_thread (bot/cogs/bridge.py). A shared connection used from two
    # threads once caused a SIGABRT heap-corruption crash; per-thread connections
    # (MySQLReconnector._local) now prevent that, so this is an alias like the rest.
    bridge_channels_conn = mydb
