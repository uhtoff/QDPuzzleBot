"""Google API and DB call counting (load monitoring, task 3)."""
from types import SimpleNamespace
from unittest.mock import patch

import mysql.connector
import pytest
from googleapiclient.errors import HttpError
from prometheus_client import REGISTRY

from bot.core import usage
from bot.store import MySQLReconnector
from bot.utils import gsheets


def sample(name, **labels):
    return REGISTRY.get_sample_value(name, labels) or 0.0


def _gauge():
    return sample("puzzbot_db_connections_open")


class FakeRequest:
    def __init__(self, uri, results):
        self.uri = uri
        self._results = list(results)

    def execute(self, http=None):
        r = self._results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _http_error(status, retry_after=None):
    headers = {"status": str(status)}
    if retry_after is not None:
        headers["retry-after"] = str(retry_after)
    resp = SimpleNamespace(status=status, reason="x")
    resp.get = headers.get
    return HttpError(resp, b"{}")


@pytest.fixture(autouse=True)
def _no_http():
    with patch.object(gsheets, "_thread_http", return_value=None):
        yield


SHEETS = "https://sheets.googleapis.com/v4/spreadsheets/abc"


def _g(outcome, api="sheets"):
    return sample("puzzbot_google_requests_total", guild="5", hunt="h1", api=api, outcome=outcome)


async def test_google_call_counted_with_labels():
    before = _g("ok")
    with usage.usage_context(guild=5, hunt="h1"):
        await gsheets.execute_with_retry(FakeRequest(SHEETS, [{}]))
    assert _g("ok") == before + 1


async def test_429_then_ok_counts_both_and_retry_seconds():
    b429, bok = _g("429"), _g("ok")
    bsec = sample("puzzbot_google_retry_seconds_total", guild="5", hunt="h1")
    req = FakeRequest(SHEETS, [_http_error(429, 0.01), {}])
    with usage.usage_context(guild=5, hunt="h1"):
        await gsheets.execute_with_retry(req)
    assert _g("429") == b429 + 1
    assert _g("ok") == bok + 1
    assert sample("puzzbot_google_retry_seconds_total", guild="5", hunt="h1") - bsec == pytest.approx(0.01)


def test_execute_sync_counts_and_retry_seconds():
    b5, bok = _g("5xx"), _g("ok")
    bsec = sample("puzzbot_google_retry_seconds_total", guild="5", hunt="h1")
    req = FakeRequest(SHEETS, [_http_error(503, 0.01), {}])
    with usage.usage_context(guild=5, hunt="h1"):
        gsheets.execute_sync(req)
    assert _g("5xx") == b5 + 1
    assert _g("ok") == bok + 1
    assert sample("puzzbot_google_retry_seconds_total", guild="5", hunt="h1") - bsec == pytest.approx(0.01)


async def test_non_http_error_counts_error_and_raises():
    before = _g("error")
    with usage.usage_context(guild=5, hunt="h1"):
        with pytest.raises(ValueError):
            await gsheets.execute_with_retry(FakeRequest(SHEETS, [ValueError("x")]))
    assert _g("error") == before + 1


def test_api_classification():
    api = gsheets._api_of
    assert api(SimpleNamespace(uri="https://www.googleapis.com/drive/v3/files")) == "drive"
    assert api(SimpleNamespace(uri="https://drive.googleapis.com/v3/files")) == "drive"
    assert api(SimpleNamespace(uri=SHEETS)) == "sheets"
    assert api(SimpleNamespace(uri="https://example.com/x")) == "other"
    assert api(SimpleNamespace()) == "other"


def test_outcome_classification():
    o = gsheets._outcome_of
    assert o(None) == "ok"
    assert o(_http_error(429)) == "429"
    assert o(_http_error(502)) == "5xx"
    assert o(_http_error(404)) == "error"
    assert o(ValueError()) == "error"


class FakeCursor:
    lastrowid = 42
    rowcount = 3
    marker = "forwarded"

    def __init__(self, raises=None):
        self.raises = raises
        self.closed = False
        self.executed = []

    def execute(self, op, params=()):
        self.executed.append((op, params))
        if self.raises:
            raise self.raises
        return "exec-result"

    def fetchall(self):
        return [{"a": 1}]

    def __iter__(self):
        return iter([{"a": 1}, {"a": 2}])

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True

    def close(self):
        self.closed = True


class FakeConn:
    def __init__(self, cursor):
        self.cursor_obj = cursor
        self.autocommit = False
        self.ping_fails = False
        self.closed = False

    def cursor(self, *a, **k):
        return self.cursor_obj

    def ping(self, **k):
        if self.ping_fails:
            raise mysql.connector.Error("gone")

    def close(self):
        self.closed = True


def _db(cursor=None):
    cur = cursor or FakeCursor()
    conns = []

    def connect(**cfg):
        c = FakeConn(cur)
        conns.append(c)
        return c

    return MySQLReconnector(host="x"), cur, conns, connect


def _q(guild, hunt):
    return sample("puzzbot_db_queries_total", guild=guild, hunt=hunt)


def test_db_execute_counted_and_cursor_transparent():
    db, cur, conns, connect = _db()
    before = _q("7", "h2")
    with patch("mysql.connector.connect", connect), usage.usage_context(guild=7, hunt="h2"):
        c = db.cursor()
        assert c.execute("INSERT x", (1,)) == "exec-result"
        assert c.lastrowid == 42
        assert c.rowcount == 3
        assert c.marker == "forwarded"
        assert c.fetchall() == [{"a": 1}]
        assert list(c) == [{"a": 1}, {"a": 2}]
        with c as inner:
            assert inner is c
        c.close()
    assert cur.executed == [("INSERT x", (1,))]
    assert cur.closed
    assert _q("7", "h2") == before + 1
    db.close()


def test_db_executemany_counted():
    db, cur, conns, connect = _db()
    cur.executemany = lambda op, seq: len(seq)
    before = _q("7", "h3")
    with patch("mysql.connector.connect", connect), usage.usage_context(guild=7, hunt="h3"):
        assert db.dict_cursor().executemany("INSERT", [(1,), (2,)]) == 2
    assert _q("7", "h3") == before + 1
    db.close()


def test_db_execute_error_still_raises_and_counts():
    err = mysql.connector.Error("boom")
    db, cur, conns, connect = _db(FakeCursor(raises=err))
    before = _q("7", "h4")
    with patch("mysql.connector.connect", connect), usage.usage_context(guild=7, hunt="h4"):
        with pytest.raises(mysql.connector.Error) as ei:
            db.dict_cursor().execute("SELECT 1")
    assert ei.value is err
    assert _q("7", "h4") == before + 1
    db.close()


def test_connection_gauge_tracks_open_close_and_reconnect():
    db, cur, conns, connect = _db()
    g0 = _gauge()
    with patch("mysql.connector.connect", connect):
        db._ensure()
        assert _gauge() == g0 + 1
        conns[0].ping_fails = True
        db._ensure()  # close old, open new: net zero
        assert _gauge() == g0 + 1
        assert conns[0].closed and len(conns) == 2
        db.close()
        assert _gauge() == g0
        db.close()  # already closed: no double decrement
        assert _gauge() == g0


def test_connection_gauge_net_correct_across_db_outage():
    """Ping fails, reconnect raises twice (DB down), then succeeds: gauge +1, not drifted."""
    db, cur, conns, connect = _db()
    failures = [mysql.connector.Error("down"), mysql.connector.Error("down")]

    def flaky_connect(**cfg):
        if conns and failures:
            raise failures.pop(0)
        return connect(**cfg)

    g0 = _gauge()
    with patch("mysql.connector.connect", flaky_connect):
        db._ensure()
        assert _gauge() == g0 + 1
        conns[0].ping_fails = True
        for _ in range(2):
            with pytest.raises(mysql.connector.Error):
                db._ensure()
            assert _gauge() == g0
        db._ensure()  # DB back: fresh connection
        assert _gauge() == g0 + 1
        assert len(conns) == 2
        db.close()
        assert _gauge() == g0
