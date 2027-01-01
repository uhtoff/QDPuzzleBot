"""The pure half of POST /api/hunts/<uid>/unread (the chat extension's unread list).

Read state lives in the extension, as Discord message ids ("markers"; snowflakes
sort by time): one `baseline` for every channel plus per-channel `read` markers.
The server only answers "what is newer than these", folding in the user's own
latest message per channel (posting in a channel counts as having read it).
No DB or Quart here; the route in api.py does the I/O.
"""
import datetime

DISCORD_EPOCH_MS = 1420070400000
MAX_READ_ENTRIES = 500


def snowflake_time(marker):
    """The moment a snowflake encodes, as naive UTC (like messages.created_at)."""
    ms = (int(marker) >> 22) + DISCORD_EPOCH_MS
    return datetime.datetime(1970, 1, 1) + datetime.timedelta(milliseconds=ms)


def _digits(value):
    """A non-negative id sent as a string of digits, else None (ints are refused:
    JS loses precision past 2**53, so the extension must send strings)."""
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    return None


def parse_markers(body):
    """(baseline, {channel_id: marker}) from the request body, or None if malformed."""
    if not isinstance(body, dict):
        return None
    baseline = _digits(body.get("baseline"))
    if baseline is None:
        return None
    raw = body.get("read", {})
    if not isinstance(raw, dict) or len(raw) > MAX_READ_ENTRIES:
        return None
    read = {}
    for key, value in raw.items():
        cid, marker = _digits(key), _digits(value)
        if cid is None or marker is None:
            return None
        read[cid] = marker
    return baseline, read


def effective_markers(channel_ids, baseline, read, own_last):
    """Per channel, the latest of: the baseline, its read marker, the user's own last message."""
    return {c: max(baseline, read.get(c, 0), own_last.get(c, 0)) for c in channel_ids}


def _iso(value):
    """Same rendering as bot.web.data._iso (kept here so this module stays pure)."""
    if isinstance(value, datetime.datetime):
        return value.replace(tzinfo=datetime.timezone.utc).isoformat()
    return None if value is None else str(value)


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return parsed


def _last(counts, lasts, cid):
    row = lasts.get(counts.get(cid, {}).get("last_id"))
    if row is None:
        return None
    return {"id": str(row["id"]), "author_name": row.get("author_name") or "",
            "content": row.get("content") or "", "created_at": _iso(row.get("created_at"))}


def _entry(cid, counts, lasts, **fields):
    return {"channel_id": str(cid), **fields,
            "unread": counts.get(cid, {}).get("unread", 0), "last": _last(counts, lasts, cid)}


def _discord_url(guild_snowflake, cid):
    return (f"https://discord.com/channels/{guild_snowflake}/{cid}"
            if guild_snowflake else None)


def _chat_entry(cid, guild_snowflake, counts, lasts, *, kind, name, page_url=None, **fields):
    """A row for a chat that is no puzzle's: never solved, no sheet. *page_url*:
    a group's own page."""
    return _entry(
        cid, counts, lasts, kind=kind, **fields, puzzle_id=None, name=f"{name} (general)",
        rounds=[], solved=False, solution=None, newly_solved=False, solved_at=None,
        solved_by=None, sheet_url=None, page_url=page_url,
        discord_url=_discord_url(guild_snowflake, cid))


def build_channels(hunt, puzzles, guild_snowflake, markers, counts, lasts, *, solve_markers,
                   groups=()):
    """The response's channel list: the hunt's general channel, then each group's
    general chat, then each top-level puzzle with a channel, in the order given.
    Every channel is returned, read or not.

    *markers* (own messages folded in) drive the counts; *solve_markers* (baseline and
    read markers only) decide newly_solved, so a solve shows even when the user's own
    message (e.g. the `!s` that solved it) came after it."""
    out = []
    general = hunt.get("channel_id")
    if general:
        out.append(_chat_entry(int(general), guild_snowflake, counts, lasts,
                               kind="general", name=hunt["name"]))
    for g in groups:
        if g.get("chat_channel_id"):
            out.append(_chat_entry(int(g["chat_channel_id"]), guild_snowflake, counts, lasts,
                                   kind="group", name=g["name"], group_id=g["id"],
                                   page_url=g.get("url") or None))
    for p in puzzles:
        if not p.get("channel_id") or p.get("mini_of"):
            continue
        cid = int(p["channel_id"])
        solved = bool(p.get("solved"))
        solve_time = _parse_time(p.get("solve_time"))
        marker = solve_markers.get(cid)
        newly = (solved and solve_time is not None and marker is not None
                 and solve_time > snowflake_time(marker))
        out.append(_entry(
            cid, counts, lasts, kind="puzzle", puzzle_id=p["id"], name=p["name"],
            rounds=[r["name"] for r in p.get("rounds") or []], solved=solved,
            solution=p.get("solution"), newly_solved=newly,
            solved_at=p.get("solve_time") if solved else None,
            solved_by=(p.get("solved_by") or None) if solved else None,
            sheet_url=p.get("sheet_url"),
            discord_url=p.get("discord_url"),
            page_url=p.get("url") or None))
    return out
