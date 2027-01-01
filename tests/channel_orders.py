"""What a test's mocked guild was asked to do with its channels.

Every placement goes through category_layout.apply_category_order, which sends
the order of one whole category to Discord; no channel is moved with
channel.edit(position=...) (tests/test_channel_moves_guard.py).
"""
from unittest.mock import AsyncMock


def listen(guild, *, fails=None):
    """Let *guild* take channel orders; *fails*: raise that instead."""
    guild._state.http.bulk_channel_update = AsyncMock(side_effect=fails)
    return guild


def sent(guild):
    """Each order sent: ([channel ids, top first], {id moved in: category id})."""
    orders = []
    for call in guild._state.http.bulk_channel_update.await_args_list:
        payload = call.args[1]
        positions = [e["position"] for e in payload]
        assert len(set(positions)) == len(positions), "two channels at one position"
        orders.append((
            [e["id"] for e in sorted(payload, key=lambda e: e["position"])],
            {e["id"]: e["parent_id"] for e in payload if "parent_id" in e}))
    return orders
