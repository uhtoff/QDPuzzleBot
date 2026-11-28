"""run_group_locked: one sorted acquisition, re-read under it, re-take on growth."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bot.core import locks
from bot.core.locks import GROUP_BUSY, GROUP_DONE, GROUP_MISSING, run_group_locked


def _group(gid=7):
    return SimpleNamespace(id=gid)


def _db(*reads):
    """Fake TagGroupJsonDb whose get_by_attr yields *reads* in order."""
    it = iter(reads)
    return SimpleNamespace(get_by_attr=lambda **kw: next(it))


@pytest.mark.asyncio
async def test_body_gets_the_reread_group():
    initial, fresh = _group(), _group()
    seen = []

    async def body(g):
        seen.append(g)
        return "done"

    with patch("bot.store.TagGroupJsonDb", _db(initial, fresh)), \
         patch.object(locks, "convert_lock_ids", lambda **kw: {1, 2}):
        assert await run_group_locked(7, body) == "done"
    assert seen == [fresh] and seen[0] is not initial


@pytest.mark.asyncio
async def test_initial_group_saves_the_first_read():
    initial, fresh = _group(), _group()
    seen = []

    async def body(g):
        seen.append(g)

    with patch("bot.store.TagGroupJsonDb", _db(fresh)), \
         patch.object(locks, "convert_lock_ids", lambda **kw: {1}):
        await run_group_locked(7, body, initial=initial)  # one read only
    assert seen == [fresh]


@pytest.mark.asyncio
async def test_extra_ids_are_held_with_the_group():
    held = []

    class Spy:
        def __init__(self, ids):
            held.append(set(ids))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    async def body(g):
        return 1

    with patch("bot.store.TagGroupJsonDb", _db(_group(), _group())), \
         patch.object(locks, "convert_lock_ids", lambda **kw: {1, 2}), \
         patch.object(locks, "puzzles_lock", Spy):
        await run_group_locked(7, body, extra_ids={9})
    assert held == [{1, 2, 9}]


@pytest.mark.asyncio
async def test_retakes_when_members_grow():
    sets = iter([{1}, {1, 2}, {1, 2}, {1, 2}])  # held, check (grew), held, check
    calls = []

    async def body(g):
        calls.append(g)
        return "ok"

    # reads: initial, fresh#1, fresh#2
    with patch("bot.store.TagGroupJsonDb", _db(_group(), _group(), _group())), \
         patch.object(locks, "convert_lock_ids", lambda **kw: next(sets)):
        # Sequence: held={1}; fresh ids={1,2} not subset -> retake;
        # held={1,2}; fresh ids={1,2} subset -> body.
        assert await run_group_locked(7, body) == "ok"
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_busy_after_tries():
    n = iter(range(100))

    async def body(g):
        raise AssertionError("must not run")

    # Every pass the fresh read is bigger than what was held.
    def ids(**kw):
        return {next(n)}

    reads = [_group()] * (locks.TYPE_CHANGE_LOCK_TRIES + 1)
    with patch("bot.store.TagGroupJsonDb", _db(*reads)), \
         patch.object(locks, "convert_lock_ids", ids):
        assert await run_group_locked(7, body) is GROUP_BUSY


@pytest.mark.asyncio
async def test_missing_group():
    async def body(g):
        raise AssertionError("must not run")

    with patch("bot.store.TagGroupJsonDb", _db(None)):
        assert await run_group_locked(7, body) is GROUP_MISSING


@pytest.mark.asyncio
async def test_missing_after_wait():
    async def body(g):
        raise AssertionError("must not run")

    with patch("bot.store.TagGroupJsonDb", _db(_group(), None)), \
         patch.object(locks, "convert_lock_ids", lambda **kw: {1}):
        assert await run_group_locked(7, body) is GROUP_MISSING


@pytest.mark.asyncio
async def test_done_short_circuits_before_the_membership_check():
    sets = iter([{1}, {1, 2}])  # a retake would need a third/fourth value
    reads = []

    async def body(g):
        raise AssertionError("must not run")

    with patch("bot.store.TagGroupJsonDb", _db(_group(), _group())), \
         patch.object(locks, "convert_lock_ids", lambda **kw: next(sets)):
        out = await run_group_locked(7, body, done=lambda g: reads.append(g) or True)
    assert out is GROUP_DONE and len(reads) == 1
