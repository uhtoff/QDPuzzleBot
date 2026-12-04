"""Tiny in-process pub/sub for live dashboard updates.

The activity cog publishes events here; WebSocket handlers subscribe. Import-safe
without Quart so the bot can publish whether or not the web server is running.
"""
import asyncio
import logging
import time

logger = logging.getLogger(__name__)

_subscribers = set()
#: Subscribers that have had an event dropped since they were last told.
_overflowed = set()

#: Where every image's mark-change counter starts: this process's start, in ms.
#: Counters live in memory, so a restart begins them again — from a later
#: number, which keeps "a higher seq is newer" true across the restart.
_MARKUP_SEQ_BASE = int(time.time() * 1000)
_markup_seq = {}


def subscribe():
    queue = asyncio.Queue(maxsize=200)
    _subscribers.add(queue)
    return queue


def unsubscribe(queue):
    _subscribers.discard(queue)
    _overflowed.discard(queue)


def take_overflow(queue):
    """True, once, if `queue` has had an event dropped since the last call.
    Its reader then tells the client to refetch what it holds."""
    if queue in _overflowed:
        _overflowed.discard(queue)
        return True
    return False


def markup_seq(media_id):
    """The number of the latest change to this image's marks. Read it in the
    same breath as the marks (no await between), so the two agree."""
    return _markup_seq.get(media_id, _MARKUP_SEQ_BASE)


def next_markup_seq(media_id):
    """Number a change to this image's marks: one more than the last. A client
    that sees a number skipped knows it missed a change and refetches."""
    seq = markup_seq(media_id) + 1
    _markup_seq[media_id] = seq
    return seq


def publish(event):
    """Fan an event dict out to all subscribers. Drops events for slow clients."""
    for queue in list(_subscribers):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            _overflowed.add(queue)
