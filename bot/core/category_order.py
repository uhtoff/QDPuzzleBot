"""Where a hunt's categories sit in the server's channel list: a finished one goes
to the end of its own hunt's block (spec 2026-12-27-finished-categories-last-design).

Finished: the category holds at least one target puzzle and every one is solved.
The hunt's main category (split-off parts included) never counts as finished, nor
does a group with no target. A split group's categories count, and move, together.

Only the places the hunt already occupies are used, so other hunts, hand-made
categories and the voice categories stay exactly where they are. A new group's
category is made just below the main one, so it is above the finished ones already.

Hunts sharing a server each keep their own block, voice categories at its end: a new
hunt goes below every hunt there (`place_new_hunt`), a new voice category at the end of
its hunt (`place_new_voice`), and !reconcile brings home a voice category that another
hunt has come between (`settle_voice`).
"""
import asyncio
import datetime
import logging

import discord

from bot.core import category_layout

logger = logging.getLogger(__name__)

# How long after the trigger to look: the solve's own channel moves finish first,
# and several changes in a row cost one look.
SETTLE_DELAY = 3.0

_pending: dict[int, asyncio.Task] = {}


def _in_order(categories):
    return sorted(categories, key=lambda c: (c.position, c.id))


def _read_groups(hunt_id):
    """(groups, {group id: its split category ids}, the hunt's own split category
    ids), from the database."""
    from bot.store import HuntCategoryDb, TagGroupCategoryDb, TagGroupJsonDb
    groups = TagGroupJsonDb.get_all(hunt_id)
    split = {g.id: [r.category_id for r in TagGroupCategoryDb.get_for_group(g.id)] for g in groups}
    return groups, split, [r.category_id for r in HuntCategoryDb.get_for_group(hunt_id)]


def _read(hunt_id):
    """(groups, {group id: its split category ids}, target puzzles, the hunt's own
    split category ids), from the database."""
    from bot.store import PuzzleJsonDb
    groups, split, main_split = _read_groups(hunt_id)
    targets = [p for p in PuzzleJsonDb.get_all_from_hunt(hunt_id) if p.is_target]
    return groups, split, targets, main_split


def _read_hunts(guild_id, live):
    """[(hunt, *_read_groups)] for every hunt on the server whose main category is in
    *live*. Archived ones count: the dashboard's Archive leaves the categories there."""
    from bot.store import HuntJsonDb
    return [(hunt, *_read_groups(hunt.id)) for hunt in HuntJsonDb.get_all_for_guild(guild_id)
            if hunt.category_id in live]


def _main_ids(guild, hunt, main_split):
    solved_name = category_layout.solved_category_name(hunt.name)
    return {hunt.category_id, *main_split,
            *(c.id for c in guild.categories if c.name == solved_name)}


def _owned_ids(guild, hunt, groups, split, main_split):
    """The hunt's live categories, voice left out."""
    ids = _main_ids(guild, hunt, main_split)
    for group in groups:
        ids |= {group.category_id, *split.get(group.id, ())}
    return ids & {c.id for c in guild.categories}


def _voice_ids(guild, hunt):
    from bot.core import voice      # it imports this module
    return {c.id for c in voice.hunt_voice_categories(guild, hunt)}


def _finished_at(targets):
    """When the last of *targets* was solved, or None if there are none or one is
    unsolved. A solve with no recorded time counts as the earliest."""
    if not targets or not all(p.solved for p in targets):
        return None
    return max((p.solve_time.replace(tzinfo=None) if p.solve_time else datetime.datetime.min)
               for p in targets)


def plan(guild, hunt, groups, split, targets, main_split):
    """(the hunt's categories as they are, as they should be), both in channel-list
    order: everything unfinished first, keeping its order, then the finished ones
    in the order they were finished."""
    live = {c.id: c for c in guild.categories}
    main = _main_ids(guild, hunt, main_split)

    lives_in = {}
    for puzzle in targets:
        channel = guild.get_channel(puzzle.channel_id) if puzzle.channel_id else None
        lives_in[puzzle.id] = getattr(channel, "category_id", None)

    owned = _owned_ids(guild, hunt, groups, split, main_split)
    finished = {}       # category id -> (when, group id), one key for a whole split group
    for group in groups:
        # A group made in place has a channel as its home, not a category.
        block = {cid for cid in (group.category_id, *split.get(group.id, ()))
                 if cid in live and cid not in main}
        if not block:
            continue
        # Its own target counts wherever its channel is (a split moves it about).
        when = _finished_at([p for p in targets
                             if lives_in[p.id] in block or p.id == group.target_puzzle_id])
        if when is not None:
            finished.update(dict.fromkeys(block, (when, group.id)))

    current = _in_order(live[cid] for cid in owned)
    wanted = ([c for c in current if c.id not in finished]
              + sorted((c for c in current if c.id in finished), key=lambda c: finished[c.id]))
    return current, wanted


async def _reorder(guild, ordered, reason):
    """Put every category of the server in the order *ordered*: one bulk request,
    never a loop of category.edit(position=...) (see
    category_layout.apply_category_order), and none if nothing moves."""
    positions = [c.position for c in _in_order(guild.categories)]
    if len(set(positions)) != len(positions):
        positions = list(range(len(positions)))     # ties: number the whole list afresh
    payload = [{"id": c.id, "position": position}
               for c, position in zip(ordered, positions) if c.position != position]
    if payload:
        await guild._state.http.bulk_channel_update(guild.id, payload, reason=reason)


async def _move_below(guild, moving, anchor_ids, reason):
    """Put *moving*, in that order, just below the lowest of *anchor_ids*. Nothing
    without one. Caller holds layout_lock."""
    ids = {c.id for c in moving}
    rest = [c for c in _in_order(guild.categories) if c.id not in ids]
    at = max((i for i, c in enumerate(rest) if c.id in anchor_ids), default=None)
    if at is not None:
        await _reorder(guild, rest[:at + 1] + list(moving) + rest[at + 1:], reason)


async def place_new_hunt(guild, categories) -> None:
    """Put a new hunt's *categories* below every hunt on the server, their voice
    categories included, and above any hand-made ones under those. The first hunt
    stays where it was made. Never raises: the hunt exists, its place is a nicety."""
    try:
        hunts = await asyncio.to_thread(_read_hunts, guild.id, {c.id for c in guild.categories})
        async with category_layout.layout_lock:
            taken = set()
            for hunt, *read in hunts:
                taken |= _owned_ids(guild, hunt, *read) | _voice_ids(guild, hunt)
            await _move_below(guild, categories, taken - {c.id for c in categories},
                              "a new hunt goes below the others")
    except Exception:
        logger.exception("could not place a new hunt's categories")


async def place_new_voice(guild, hunt, category) -> None:
    """Put *hunt*'s new voice *category* at the end of the hunt's block. Never raises."""
    try:
        read = await asyncio.to_thread(_read_groups, hunt.id)
        async with category_layout.layout_lock:
            block = _owned_ids(guild, hunt, *read) | _voice_ids(guild, hunt)
            await _move_below(guild, [category], block - {category.id}, "voice goes last in its hunt")
    except Exception:
        logger.exception("could not place the voice category of hunt %s", hunt.id)


async def settle_voice(guild, hunt, *, apply=True) -> bool:
    """Bring *hunt*'s voice categories back to the end of its block when another
    hunt's category sits between. One with only hand-made categories between is left
    where people put it. Returns whether anything was (or, with ``apply=False``,
    would be) moved. Raises when Discord refuses."""
    if guild is None or hunt.archived:
        return False
    hunts = await asyncio.to_thread(_read_hunts, guild.id, {c.id for c in guild.categories})
    async with category_layout.layout_lock:
        own, others = set(), set()
        for other, *read in hunts:
            if other.id == hunt.id:
                own = _owned_ids(guild, hunt, *read)
            else:
                others |= _owned_ids(guild, other, *read) | _voice_ids(guild, other)
        order = _in_order(guild.categories)
        end = max((i for i, c in enumerate(order) if c.id in own), default=None)
        if end is None:
            return False
        voices = _voice_ids(guild, hunt) - own
        strayed = [c for i, c in enumerate(order) if c.id in voices
                   and any(x.id in others for x in order[min(i, end):max(i, end)])]
        if strayed and apply:
            await _move_below(guild, strayed, (own | voices) - {c.id for c in strayed},
                              "voice goes last in its hunt")
        return bool(strayed)


async def settle(guild, hunt, *, apply=True) -> bool:
    """Put *hunt*'s finished categories last in its block. Returns whether anything
    was (or, with ``apply=False``, would be) moved. Raises when Discord refuses."""
    if guild is None or hunt.archived:
        return False
    read = await asyncio.to_thread(_read, hunt.id)
    async with category_layout.layout_lock:
        current, wanted = plan(guild, hunt, *read)
        if current == wanted:
            return False
        if apply:
            ours, replacement = {c.id for c in current}, iter(wanted)
            await _reorder(guild, [next(replacement) if c.id in ours else c
                                   for c in _in_order(guild.categories)], "finished categories last")
        return True


async def _settle_soon(guild, hunt_id):
    from bot.store import HuntJsonDb
    try:
        await asyncio.sleep(SETTLE_DELAY)
        # From here a new trigger starts its own look: this one may have read already.
        _pending.pop(hunt_id, None)
        hunt = await asyncio.to_thread(HuntJsonDb.get_by_attr, id=hunt_id)
        if hunt is not None:
            await settle(guild, hunt)
    except discord.HTTPException as exc:
        logger.warning("could not reorder the categories of hunt %s: %s", hunt_id, exc)
    except Exception:
        logger.exception("could not reorder the categories of hunt %s", hunt_id)


# Strong references: the loop keeps only a weak one to a bare create_task().
_running: set = set()


def schedule(guild, hunt) -> None:
    """Look at *hunt*'s category order shortly, in the background, so whoever
    solved the puzzle never waits for it or sees it fail. Never raises."""
    if guild is None or hunt.id in _pending:
        return
    task = asyncio.create_task(_settle_soon(guild, hunt.id))
    _pending[hunt.id] = task
    _running.add(task)
    task.add_done_callback(_running.discard)
