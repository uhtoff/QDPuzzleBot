"""The hub's emoji for its team servers: the pinned list, the fill, and the copy.

Discord server templates carry no emoji, and a new server has 50 slots where
the hub may have more. So the hub keeps a PINNED list of emoji names
(guilds.setup_emoji) and a number (guilds.setup_emoji_fill, migration 093).
The rule (user, 2026-12-26):

1. Pinned first: the hub's list, in its order. A name the team server already
   has is left alone. Pinned emoji are copied whatever the number says, and an
   animated emoji is copied only when it is pinned.
2. Then the fill: the hub's other STILL emoji, newest first, until the team
   server has that many still emoji in all, counting the team's own. Animated
   emoji are never part of it and do not count (Discord keeps them in their own
   slots). A server already at the number gets nothing more.
3. Nothing is ever deleted or replaced.

!setup_server and the dashboard's setup start the copy once setup has replied
(schedule_copy); !copy_emoji runs it again on a server that already exists, so
a later run picks up newer hub emoji only while the server is under the number.

The copy never raises: whatever goes wrong for one emoji is recorded with a
plain reason and the rest carry on.
"""
import asyncio
import logging
import re
from dataclasses import dataclass, field

import discord

logger = logging.getLogger(__name__)

# What a hub that has never set a list pins (user, 2026-12-26), spelled exactly
# as Discord shows them on the hub. Names are matched exactly, capitals included:
# Discord allows two emoji whose names differ only in case (`MateShocked` is not
# a slip beside the MATE ones).
DEFAULT_NAMES = (
    "backsolved", "solved", "presolved", "skipped", "what", "QD", "adat",
    "MATE", "MATELove", "MATEConfuzzled", "MateShocked", "MATEEmbarrassed",
    "MATEConfused", "happybean", "captainpi", "rock_lobster", "spring",
)
DEFAULT_FILL = 40
MAX_FILL = 50    # a server's still-emoji slots without boosts

# Discord rate-limits emoji creation per server, and discord.py waits a limit
# out however long it says (it can be most of an hour). Give one emoji this
# long, then stop: a later !copy_emoji carries on from where this got to.
CREATE_TIMEOUT = 60

# Discord's "maximum number of emojis reached" codes (still, animated).
_FULL_CODES = (30008, 30018)

RATE_LIMITED = "Discord is limiting how fast emoji can be made here; run `!copy_emoji` later to carry on"
NOT_ALLOWED = ("the bot isn't allowed to create emoji on this server: give its role "
               "**Create Expressions** (or Administrator)")
SLOTS_FULL = "this server's emoji slots are full"


def parse(text) -> list:
    """Names from `a, b, c` (commas or spaces; a name typed between colons, as Discord shows it, is accepted), in order,
    each once. Names are case-sensitive, as Discord shows them."""
    names = []
    for part in re.split(r"[,\s]+", text or ""):
        name = part.strip(":")
        if name and name not in names:
            names.append(name)
    return names


def stored(names) -> str:
    """The column value for *names* ('' for an empty list)."""
    return ", ".join(names)


def names(settings) -> list:
    """The hub's pinned list. A hub that has never set one gets DEFAULT_NAMES."""
    raw = getattr(settings, "setup_emoji", None)
    if not isinstance(raw, str):
        return list(DEFAULT_NAMES)
    return parse(raw)


def parse_fill(value):
    """*value* (a number, or text from a command) as a fill number, or None
    when it is not a whole number from 0 to MAX_FILL."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value.isdecimal():
            return None
        value = int(value)
    if not isinstance(value, int) or not 0 <= value <= MAX_FILL:
        return None
    return value


def fill(settings) -> int:
    """How many still emoji the hub fills a team server up to (0 = pinned only)."""
    number = parse_fill(getattr(settings, "setup_emoji_fill", None))
    return DEFAULT_FILL if number is None else number


def missing(guild, wanted) -> list:
    """Those of *wanted* that *guild* has no emoji named, in order."""
    have = {e.name for e in guild.emojis}
    return [name for name in wanted if name not in have]


@dataclass
class CopyReport:
    copied: list = field(default_factory=list)    # pinned names made here, in order
    present: list = field(default_factory=list)   # pinned names this server already had
    failed: list = field(default_factory=list)    # (name, plain reason), pinned or fill
    filled: int = 0                               # how many the fill made
    fill_wanted: int = 0                          # the hub's number
    fill_full_at: int = -1                        # still emoji here when the fill found nothing to do
    fill_stopped: str = ""                        # why the fill gave up early
    still: int = 0                                # still emoji here at the end
    animated: int = 0                             # animated emoji here at the end


async def _image(bot, emoji) -> bytes:
    """The emoji's picture. discord.py's own URL for an animated emoji is an
    animated WebP; the GIF is the form an upload is known to keep animated."""
    if emoji.animated:
        return await bot.http.get_from_cdn(f"{discord.Asset.BASE}/emojis/{emoji.id}.gif")
    return await emoji.read()


def _refusal(exc) -> str:
    if isinstance(exc, asyncio.TimeoutError):
        return RATE_LIMITED
    if isinstance(exc, discord.Forbidden):
        return NOT_ALLOWED
    if isinstance(exc, discord.HTTPException):
        if exc.code in _FULL_CODES:
            return SLOTS_FULL
        return f"Discord refused it ({exc.text or exc.status})"
    return f"it failed ({str(exc) or type(exc).__name__})"


async def _create(bot, hub, guild, emoji) -> str:
    """Make *emoji* on *guild*. '' when made, else the plain reason it was not."""
    try:
        image = await _image(bot, emoji)
        await asyncio.wait_for(
            guild.create_custom_emoji(name=emoji.name, image=image,
                                      reason=f"Copied from {hub.name}"),
            CREATE_TIMEOUT)
    except Exception as exc:
        logger.warning("copying emoji %s to guild %s failed: %r", emoji.name, guild.id, exc)
        return _refusal(exc)
    return ""


def fill_candidates(hub_emojis, pinned, taken) -> list:
    """The hub's emoji the fill may copy, in the order it copies them: still
    ones only, not pinned, not a name in *taken*, newest first."""
    out, seen = [], set(pinned) | set(taken)
    for emoji in sorted(hub_emojis, key=lambda e: (e.created_at, e.id), reverse=True):
        if emoji.animated or emoji.name in seen:
            continue
        seen.add(emoji.name)
        out.append(emoji)
    return out


async def copy(bot, hub, guild, pinned, fill_to) -> CopyReport:
    """Copy the *pinned* names from *hub* to *guild*, then fill *guild* with the
    hub's newest still emoji up to *fill_to* still emoji in all. One at a time,
    never in parallel (Discord rate-limits emoji creation). Never raises."""
    report = CopyReport(fill_wanted=fill_to)
    try:
        hub_emojis = list(hub.emojis)
        have = {e.name: bool(e.animated) for e in guild.emojis}
        counts = {False: 0, True: 0}
        for e in guild.emojis:
            counts[bool(e.animated)] += 1
        limit = guild.emoji_limit
    except Exception as exc:
        logger.exception("copying emoji to guild %s: could not read the emoji lists", guild.id)
        report.failed = [(name, _refusal(exc)) for name in pinned]
        report.fill_stopped = _refusal(exc)
        return report

    source = {}
    for emoji in hub_emojis:
        source.setdefault(emoji.name, emoji)

    stopped = ""   # a reason that will meet every later emoji too
    for name in pinned:
        if name in have:
            report.present.append(name)
            continue
        emoji = source.get(name)
        if emoji is None:
            report.failed.append((name, f"{hub.name} has no emoji with that name"))
            continue
        animated = bool(emoji.animated)
        # Still and animated emoji have their own slots, the same number of each.
        reason = stopped or (SLOTS_FULL if counts[animated] >= limit else "")
        reason = reason or await _create(bot, hub, guild, emoji)
        if reason:
            report.failed.append((name, reason))
            if reason == RATE_LIMITED:
                stopped = reason
            continue
        have[name] = animated
        counts[animated] += 1
        report.copied.append(name)

    if fill_to > 0:
        if stopped:
            report.fill_stopped = stopped
        elif counts[False] >= fill_to:
            report.fill_full_at = counts[False]
        else:
            for emoji in fill_candidates(hub_emojis, pinned, have):
                if counts[False] >= fill_to:
                    break
                reason = SLOTS_FULL if counts[False] >= limit else await _create(bot, hub, guild, emoji)
                if reason in (RATE_LIMITED, NOT_ALLOWED, SLOTS_FULL):
                    report.fill_stopped = reason   # the same for every one after it
                    break
                if reason:
                    report.failed.append((emoji.name, reason))
                    continue
                have[emoji.name] = False
                counts[False] += 1
                report.filled += 1
    report.still, report.animated = counts[False], counts[True]
    return report


def _listed(items) -> str:
    return ", ".join(f"`{name}`" for name in items)


def summary_lines(report, hub_name) -> list:
    """What the copy did: how many pinned were copied, how many more were
    filled in, how many the server has now, and each failure with its reason.
    Names are listed only for the pinned ones and for failures."""
    lines = []
    if report.copied:
        lines.append(f"Copied {len(report.copied)} pinned emoji from {hub_name}: "
                     f"{_listed(report.copied)}.")
    else:
        lines.append(f"Copied 0 pinned emoji from {hub_name}.")
    if report.present:
        lines.append(f"Pinned and already here, left alone: {_listed(report.present)}.")
    if report.fill_full_at >= 0:
        lines.append(f"The server already has {report.fill_full_at} emoji; "
                     "none added beyond the pinned ones.")
    elif report.fill_wanted > 0:
        lines.append(f"Filled in {report.filled} more of {hub_name}'s newest emoji.")
    by_reason = {}
    for name, reason in report.failed:
        by_reason.setdefault(reason, []).append(name)
    for reason, failed in by_reason.items():
        lines.append(f"Not copied: {_listed(failed)} ({reason}).")
    if report.fill_stopped:
        lines.append(f"The fill stopped early: {report.fill_stopped}.")
    now = f"This server now has {report.still} emoji"
    if report.animated:
        now += f" and {report.animated} animated"
    lines.append(now + ".")
    return lines


_COPYING: set = set()   # guild ids with a copy in flight
_TASKS: set = set()     # background copies, kept so they aren't garbage-collected

ALREADY_COPYING = "Emoji are already being copied to this server; wait for that to finish."


def copying(guild_id) -> bool:
    """Whether a copy to the server with this Discord id is running now."""
    return guild_id in _COPYING


async def copy_from_hub(bot, hub, guild, hub_row) -> list:
    """Copy the hub's emoji to *guild* by the hub's settings and return the
    summary lines. Never raises; a second copy to the same server while one
    runs is refused."""
    if guild.id in _COPYING:
        return [ALREADY_COPYING]
    _COPYING.add(guild.id)   # no await between check and add
    try:
        report = await copy(bot, hub, guild, names(hub_row), fill(hub_row))
        return summary_lines(report, hub.name)
    except Exception as exc:
        logger.exception("copying emoji to guild %s", guild.id)
        return [f"Emoji were not copied from the hub ({str(exc) or type(exc).__name__})."]
    finally:
        _COPYING.discard(guild.id)


async def copy_and_post(bot, hub, guild, hub_row, channel) -> None:
    """Run the copy and post its summary in *channel*. Never raises."""
    lines = await copy_from_hub(bot, hub, guild, hub_row)
    try:
        await channel.send("\n".join(f"• {line}" for line in lines),
                           allowed_mentions=discord.AllowedMentions.none())
    except Exception:
        logger.exception("copying emoji to guild %s: could not post the summary", guild.id)


def schedule_copy(bot, hub, guild, hub_row, channel) -> None:
    """Start the copy in the background; its summary is posted in *channel*.
    Setup uses this so its own reply is never held up by Discord's emoji rate
    limit. A bot restart mid-copy just stops it: !copy_emoji carries on."""
    task = asyncio.create_task(copy_and_post(bot, hub, guild, hub_row, channel))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
