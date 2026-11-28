"""MySQLReconnector gives each thread its own connection.

A mysql.connector connection is not safe to use from two threads at once. The
shared `mydb` is used from the event loop AND from asyncio.to_thread workers
(e.g. the voice sweep's PuzzleJsonDb.voice_due), and on 2026-11-28 a worker
query and the startup Drive-share reconcile on the loop collided on it: "2013
Lost connection during query", then the loop thread wedged in ping() and the
bot stopped. One connection per thread removes the sharing.

Locally-named helpers -- the parallel runner shards by file.
"""
import threading
from unittest.mock import MagicMock, patch

from bot.store import MySQLReconnector


def _thread_cfg():
    return dict(host="localhost", user="u", password="p", database="d", charset="utf8mb4")


def _conn_from_thread(db):
    got = {}

    def run():
        db.cursor()
        got["conn"] = db._conn

    t = threading.Thread(target=run)
    t.start()
    t.join()
    return got["conn"]


def test_each_thread_gets_its_own_connection():
    conns = [MagicMock(name="main"), MagicMock(name="worker")]
    with patch("mysql.connector.connect", side_effect=conns) as connect:
        db = MySQLReconnector(**_thread_cfg())
        db.cursor()                       # main thread
        worker_conn = _conn_from_thread(db)
        main_conn = db._conn
    assert connect.call_count == 2
    assert main_conn is conns[0]
    assert worker_conn is conns[1]
    assert worker_conn is not main_conn
    conns[0].cursor.assert_called_once()
    conns[1].cursor.assert_called_once()


def test_a_thread_reuses_its_own_connection():
    conn = MagicMock()
    with patch("mysql.connector.connect", return_value=conn) as connect:
        db = MySQLReconnector(**_thread_cfg())
        db.cursor()
        db.dict_cursor()
    assert connect.call_count == 1
    assert conn.ping.call_count == 1


def test_close_drops_only_the_calling_threads_connection():
    conns = [MagicMock(name="main"), MagicMock(name="worker"), MagicMock(name="main-again")]
    with patch("mysql.connector.connect", side_effect=conns) as connect:
        db = MySQLReconnector(**_thread_cfg())
        db.cursor()
        _conn_from_thread(db)
        db.close()                        # main thread's only
        conns[1].close.assert_not_called()
        conns[0].close.assert_called_once()
        db.cursor()                       # main reconnects
    assert connect.call_count == 3
