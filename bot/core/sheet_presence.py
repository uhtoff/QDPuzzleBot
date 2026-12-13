"""In-memory count of distinct users with each puzzle's sheet open, as reported
by the Puzzle Chat browser extension. A user counts once per puzzle however many
connections (tabs, windows) they hold. Mirrors ``voice_presence``: rebuilt from
live connections, nothing here is persisted."""

# connection -> (user id, puzzle text channel ids it currently claims)
_conns: dict[object, tuple[int, set[int]]] = {}
# Discord guild snowflake per puzzle channel. Kept after a count drops to 0 so
# event_for can still report the zero.
_guilds: dict[int, int] = {}


def users(channel_id: int) -> set[int]:
    return {uid for uid, chans in _conns.values() if channel_id in chans}


def count(channel_id: int) -> int:
    return len(users(channel_id))


def claimed(conn: object) -> set[int]:
    entry = _conns.get(conn)
    return set(entry[1]) if entry else set()


def set_channels(conn: object, user_id: int, channels: dict[int, int]) -> list[int]:
    """Replace this connection's claims with ``channels`` (channel id -> guild id).

    Return the channel ids whose distinct-user count changed."""
    affected = claimed(conn) | set(channels)
    before = {cid: count(cid) for cid in affected}
    if channels:
        _conns[conn] = (user_id, set(channels))
        _guilds.update(channels)
    else:
        _conns.pop(conn, None)
    return sorted(cid for cid in affected if count(cid) != before[cid])


def drop(conn: object) -> list[int]:
    """Remove a connection; return the channel ids whose count changed."""
    return set_channels(conn, 0, {})


def event_for(channel_id: int) -> dict | None:
    guild_id = _guilds.get(channel_id)
    if guild_id is None:
        return None
    return {"type": "presence", "guild_id": guild_id,
            "channel_id": str(channel_id), "presence_count": count(channel_id)}


def reset() -> None:
    _conns.clear()
    _guilds.clear()
