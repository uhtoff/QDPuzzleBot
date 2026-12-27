"""Where a hunt's categories sit in the server's channel list: a finished one goes
to the end of its own hunt's block (spec 2026-12-27-finished-categories-last-design).

Finished: the category holds at least one target puzzle and every one is solved.
The hunt's main category (split-off parts included) never counts as finished, nor
does a group with no target. A split group's categories count, and move, together.

Only the places the hunt already occupies are used, so other hunts, hand-made
categories and the voice categories stay exactly where they are. A new group's
category is made just below the main one, so it is above the finished ones already.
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


def _read(hunt_id):
    """(groups, {group id: its split category ids}, target puzzles, the hunt's own
    split category ids), from the database."""
    from bot.store import HuntCategoryDb, PuzzleJsonDb, TagGroupCategoryDb, TagGroupJsonDb
    groups = TagGroupJsonDb.get_all(hunt_id)
    split = {g.id: [r.category_id for r in TagGroupCategoryDb.get_for_group(g.id)] for g in groups}
    targets = [p for p in PuzzleJsonDb.get_all_from_hunt(hunt_id) if p.is_target]
    return groups, split, targets, [r.category_id for r in HuntCategoryDb.get_for_group(hunt_id)]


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
    main = {hunt.category_id, *main_split}
    solved_name = category_layout.solved_category_name(hunt.name)
    main |= {c.id for c in live.values() if c.name == solved_name}

    lives_in = {}
    for puzzle in targets:
        channel = guild.get_channel(puzzle.channel_id) if puzzle.channel_id else None
        lives_in[puzzle.id] = getattr(channel, "category_id", None)

    owned = {cid for cid in main if cid in live}
    finished = {}       # category id -> (when, group id), one key for a whole split group
    for group in groups:
        # A group made in place has a channel as its home, not a category.
        block = {cid for cid in (group.category_id, *split.get(group.id, ()))
                 if cid in live and cid not in main}
        if not block:
            continue
        owned |= block
        # Its own target counts wherever its channel is (a split moves it about).
        when = _finished_at([p for p in targets
                             if lives_in[p.id] in block or p.id == group.target_puzzle_id])
        if when is not None:
            finished.update(dict.fromkeys(block, (when, group.id)))

    current = _in_order(live[cid] for cid in owned)
    wanted = ([c for c in current if c.id not in finished]
              + sorted((c for c in current if c.id in finished), key=lambda c: finished[c.id]))
    return current, wanted


def _payload(guild, current, wanted):
    """The position changes that put *wanted* into the places *current* holds now."""
    everything = _in_order(guild.categories)
    positions = [c.position for c in everything]
    if len(set(positions)) != len(positions):
        positions = list(range(len(everything)))     # ties: number the whole list afresh
    ours, replacement = {c.id for c in current}, iter(wanted)
    ordered = [next(replacement) if c.id in ours else c for c in everything]
    return [{"id": c.id, "position": position}
            for c, position in zip(ordered, positions) if c.position != position]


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
            # One bulk request, never a loop of category.edit(position=...): see
            # category_layout.apply_category_order.
            await guild._state.http.bulk_channel_update(
                guild.id, _payload(guild, current, wanted), reason="finished categories last")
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
