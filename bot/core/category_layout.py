"""Multi-category layout for an *owner* — a tag_group (round) or a hunt's own
general container — that outgrows one Discord category (50-channel cap). Owns
placement, allocation, the single→split transition, empty-overflow cleanup,
and teardown.

Generic over the owner: every function here only needs ``owner.id``,
``owner.category_id``, and ``owner.name`` (a ``TagGroupData`` or ``HuntData``
both qualify), plus a ``dao`` — ``TagGroupCategoryDb`` or ``HuntCategoryDb`` —
exposing the same duck-typed interface (``get_for_group``, ``get_by_category``,
``delete_for_group``, ``make_row``) so the same split/allocate/teardown code
serves both without caring which owner it's called for.

An owner with no category rows (in its `dao`) is in the legacy single-category
layout (one category + the ———solved——— divider); callers keep today's
divider behaviour for it. Once an owner splits, every category it owns has a
row recording its role ('unsolved'/'solved') and seq.
"""
import asyncio
import logging

import discord

from bot.core.discord_channels import DELETE_REASON, MAX_CATEGORIES, MAX_CHANNELS_PER_CATEGORY, SOLVE_DIVIDER, bottom_position, clean_category_name, get_or_create_channel, solve_divider_position
from bot.store.tag_group_category_data import ROLE_SOLVED, ROLE_UNSOLVED

logger = logging.getLogger(__name__)

# Allocate/split when a category WOULD cross this, leaving a small headroom
# below the hard cap so a create never fails mid-flight — just enough room to
# delete the solve divider and land the new channel (2 slots), not a large
# fixed buffer. A hunt server already tends to have a lot of categories, so
# splitting/overflowing earlier than necessary means more categories than
# needed; keep the buffer minimal rather than proportional to the cap.
CATEGORY_SOFT_LIMIT = max(1, MAX_CHANNELS_PER_CATEGORY - 2)

# Serialises all category-structure mutations (create category, move channel
# between categories, delete category) this module performs.
layout_lock = asyncio.Lock()

# Consolidation hysteresis: a fold/un-split only happens if the result leaves
# at least this many free slots below CATEGORY_SOFT_LIMIT — otherwise a merge
# right at the split threshold would oscillate (each split↔merge cycle costs a
# category create + N channel moves + a delete). Kept at 1 (minimal): the cap
# is config-shrinkable for tests/small servers, and any larger fixed buffer
# swallows the usable range at a small cap — e.g. a margin of 4 at soft-limit 8
# means a 5–8-channel split can NEVER fold back (it only folds at ≤4), which
# stalled folding on a small-cap server. One free slot is enough to avoid an
# immediate split↔merge on the very next create.
CONSOLIDATE_MARGIN = 1

# Auto-extract on overflow (Plan 4): when a create would overflow a category,
# extract a channel-home meta into its own category rather than hard-failing
# (Case A) or eagerly splitting a mixed category (Case B). EXTRACT_MIN_VALUE is
# the smallest channel-saving that justifies spending a category on extraction
# (value == 1 means the meta has no solely-attached feeders — not worth it).
AUTO_EXTRACT_ON_OVERFLOW = True
EXTRACT_MIN_VALUE = 2


# ----------------------------------------------------------------- naming
def solved_category_name(base_name):
    return f"{base_name} — solved"


def overflow_category_name(base_name, role, seq):
    name = solved_category_name(base_name) if role == ROLE_SOLVED else base_name
    if seq >= 1:
        name = f"{name} ({seq + 1})"
    return name


# ----------------------------------------------------------------- helpers
def puzzle_count(category):
    """Channels in a category, excluding the solved divider."""
    return sum(1 for ch in category.channels if ch.name != SOLVE_DIVIDER)


def _category_by_id(guild, category_id):
    return discord.utils.get(guild.categories, id=category_id) if category_id else None


def _home_category(guild, tag_group):
    """The category a group's new puzzles belong in. Normally ``category_id`` IS a
    category; for an in-place-converted / channel-mode group whose home is a
    channel (not a category), fall back to that channel's parent category."""
    primary = _category_by_id(guild, tag_group.category_id)
    if primary is not None:
        return primary
    home = guild.get_channel(tag_group.category_id) if tag_group.category_id else None
    return getattr(home, "category", None)


def primary_category(guild, tag_group):
    """Resolve *tag_group*'s primary Discord **category**, or ``None``.

    ``tag_group.category_id`` is the group's *home container* id, but the kind of
    Discord object it points at varies by how the group was created (see
    :class:`~bot.store.tag_group_data.TagGroupData.category_id`): a real category
    for a normal round/meta, but an in-place-converted puzzle's channel (or the
    group chat channel it becomes after teardown) otherwise.

    This resolves the *primary category* sense: only groups whose home actually
    *is* a category resolve to one; the other kinds (whose home is some other
    channel) return ``None``. Use this when you need a category to place/move
    channels into; read ``tag_group.category_id`` directly for the raw home id.
    """
    return _category_by_id(guild, tag_group.category_id)


def base_name(guild, tag_group):
    """The group's primary (unsolved seq=0) category name; fall back to the
    cleaned group name if the category has gone missing."""
    primary = _category_by_id(guild, tag_group.category_id)
    return primary.name if primary is not None else clean_category_name(tag_group.name)


# ----------------------------------------------------------------- state
def _category_claimed(category_id):
    """True if *category_id* is already claimed by ANY owner: a row in either
    join table, or some tag_group's/hunt's own home category. Used to gate
    reuse-by-name adoption: an unclaimed same-name category is our own clone
    from a run that died before committing its row (safe to adopt); a claimed
    one merely shares the name — adopting it would commit a second owner and
    delete_group_categories would later destroy the other owner's channels.
    Imported lazily to keep this module import-decoupled from the DB layer.
    """
    from bot.store import TagGroupCategoryDb, HuntCategoryDb, TagGroupJsonDb, HuntJsonDb
    return (
        TagGroupCategoryDb.get_by_category(category_id) is not None
        or HuntCategoryDb.get_by_category(category_id) is not None
        or TagGroupJsonDb.get_by_attr(category_id=category_id) is not None
        or HuntJsonDb.get_by_attr(category_id=category_id) is not None
    )


def is_managed_category(category_id):
    """Public face of _category_claimed for callers outside the engine: True
    if the bot's layout machinery owns *category_id* (a group's/hunt's home
    or a split/overflow member). Hand-made categories return False."""
    return _category_claimed(category_id)


def group_categories(tag_group, dao):
    return dao.get_for_group(tag_group.id)


def is_split(tag_group, dao):
    return len(group_categories(tag_group, dao)) > 0


# ----------------------------------------------------------------- split
async def split_group(guild, tag_group, dao):
    """Single → split: create the solved category, move solved channels into it,
    delete the divider, and record both seq=0 rows. Idempotent and resumable:
    re-runs when already split are a no-op; a reused-by-name solved category is
    not re-cloned.
    """
    if dao.get_for_group(tag_group.id):
        return  # already split (fast path, no lock)
    primary = _category_by_id(guild, tag_group.category_id)
    if primary is None:
        return
    async with layout_lock:
        if dao.get_for_group(tag_group.id):   # re-check under lock — closes TOCTOU
            return
        base = primary.name
        divider_pos = solve_divider_position(primary)
        solved_cat = discord.utils.get(
            guild.categories, name=solved_category_name(base)
        )
        if solved_cat is not None and _category_claimed(solved_cat.id):
            solved_cat = None   # merely shares the name — clone fresh instead
        if solved_cat is None:
            solved_cat = await primary.clone(name=solved_category_name(base))
            await solved_cat.edit(position=primary.position + 1)
        if divider_pos is not False:
            # Text channels only: .channels also lists voice channels, whose
            # positions Discord numbers in a SEPARATE sorting bucket — comparing
            # one against the divider's text position is meaningless and could
            # drag a lobby channel into the solved category.
            movers = [
                ch for ch in list(primary.text_channels)
                if ch.name != SOLVE_DIVIDER and ch.position > divider_pos
            ]
            # After anything already in the target (the reused-by-name resume path).
            if movers:
                await apply_category_order(
                    guild, solved_cat,
                    sorted(solved_cat.text_channels, key=_sibling_order)
                    + sorted(movers, key=_sibling_order),
                    reason="split: move solved out")
            divider = discord.utils.get(primary.channels, name=SOLVE_DIVIDER)
            if divider is not None:
                await divider.delete(reason=DELETE_REASON)
        dao.commit(dao.make_row(tag_group.id, primary.id, ROLE_UNSOLVED, 0))
        dao.commit(dao.make_row(tag_group.id, solved_cat.id, ROLE_SOLVED, 0))


# ----------------------------------------------------------------- placement
async def _allocate(guild, tag_group, dao, role_rows, role):
    """Create the next numbered category for *role* and record its row."""
    async with layout_lock:
        # Everything is checked under the lock — including the guild category
        # ceiling: two concurrent allocations at 49 categories would otherwise
        # both pass the gate, and the loser's clone would surface a raw
        # HTTPException instead of the structured error callers map to a
        # friendly message.
        if len(guild.categories) >= MAX_CATEGORIES:
            raise RuntimeError("no_category_space")
        template = _category_by_id(guild, tag_group.category_id)
        if template is None:
            raise RuntimeError("primary_category_missing")
        # Re-read under the lock — closes the TOCTOU where two concurrent
        # allocations for the same group/role both compute the caller's
        # pre-lock role_rows and pick the same next_seq.
        role_rows = [r for r in dao.get_for_group(tag_group.id) if r.role == role]
        next_seq = max((r.seq for r in role_rows), default=-1) + 1
        name = overflow_category_name(base_name(guild, tag_group), role, next_seq)
        existing = discord.utils.get(guild.categories, name=name)
        if existing is not None and _category_claimed(existing.id):
            existing = None     # merely shares the name — clone fresh instead
        new_cat = existing or await template.clone(name=name)
        if existing is None:
            await new_cat.edit(position=template.position + 1)
        dao.commit(dao.make_row(tag_group.id, new_cat.id, role, next_seq))
    return new_cat


async def _pick_or_allocate(guild, tag_group, dao, rows, role):
    role_rows = sorted((r for r in rows if r.role == role), key=lambda r: r.seq)
    for r in role_rows:
        cat = _category_by_id(guild, r.category_id)
        if cat is not None and puzzle_count(cat) < CATEGORY_SOFT_LIMIT:
            return cat
    return await _allocate(guild, tag_group, dao, role_rows, role)


def peek_unsolved_category(guild, tag_group, dao):
    """The category pick_unsolved_category would return WITHOUT changing the
    layout, or None when a pick would have to split the group or allocate an
    overflow category (or the group has no category at all). Read-only: for
    checks that must run before a create commits to anything."""
    rows = dao.get_for_group(tag_group.id)
    if not rows:
        primary = _home_category(guild, tag_group)
        if primary is not None and puzzle_count(primary) + 1 <= CATEGORY_SOFT_LIMIT:
            return primary
        return None
    for r in sorted((r for r in rows if r.role == ROLE_UNSOLVED), key=lambda r: r.seq):
        cat = _category_by_id(guild, r.category_id)
        if cat is not None and puzzle_count(cat) < CATEGORY_SOFT_LIMIT:
            return cat
    return None


async def pick_unsolved_category(guild, tag_group, dao):
    """Category a new puzzle should be created in. Splits the group first if a
    single category would cross the soft limit."""
    rows = dao.get_for_group(tag_group.id)
    if not rows:
        primary = _home_category(guild, tag_group)
        if primary is None:
            return None
        if puzzle_count(primary) + 1 <= CATEGORY_SOFT_LIMIT:
            return primary
        await split_group(guild, tag_group, dao)
        rows = dao.get_for_group(tag_group.id)
    return await _pick_or_allocate(guild, tag_group, dao, rows, ROLE_UNSOLVED)


async def pick_solved_category(guild, tag_group, dao):
    """Category a just-solved puzzle's channel should move into (split state only)."""
    rows = dao.get_for_group(tag_group.id)
    return await _pick_or_allocate(guild, tag_group, dao, rows, ROLE_SOLVED)


# ----------------------------------------------------------------- solve/unsolve moves
def group_id_for_category(category_id, dao):
    """The tag_group id owning *category_id* via the join table, or None."""
    row = dao.get_by_category(category_id)
    return row.group_id if row is not None else None


async def move_channel_to_solved(guild, tag_group, dao, channel):
    """Split state: move a just-solved channel into a solved category with room.
    Returns the source category it left (for empty-overflow cleanup), or None."""
    source = channel.category
    target = await pick_solved_category(guild, tag_group, dao)
    if target is None or (source is not None and target.id == source.id):
        return None
    async with layout_lock:
        await place_channel(guild, target, channel, END, reason="move to solved")
    return source


async def move_channel_to_unsolved(guild, tag_group, dao, channel):
    """Split state: move a just-unsolved channel back to an unsolved category."""
    source = channel.category
    target = await pick_unsolved_category(guild, tag_group, dao)
    if target is None or (source is not None and target.id == source.id):
        return None
    async with layout_lock:
        await place_channel(guild, target, channel, END, reason="move to unsolved")
    return source


async def move_channel_to_owner(guild, owner, dao, channel, solved):
    """Relocate *channel* into whichever of *owner*'s categories is correct for
    *solved* — used when a puzzle's channel needs to move to a DIFFERENT
    owner entirely (e.g. delete_round's keep_puzzles relocation), as opposed
    to move_channel_to_solved/_unsolved's same-owner solve/unsolve reposition.

    Split state: delegates to move_channel_to_solved/_unsolved and cleans up
    any overflow category the move emptied. Legacy (not yet split) state:
    positions the channel relative to the existing solve divider if there's
    room, or proactively splits (mirroring pick_unsolved_category's own
    proactive split) and retries if the primary category is already at the
    soft limit — so an owner with room never gets force-split just because a
    channel arrived, matching the round soft-limit behaviour instead of
    special-casing "general" categories.

    Returns True if moved (or already correctly placed), False if there's no
    usable category for *owner* or the move failed.
    """
    if is_split(owner, dao):
        mover = move_channel_to_solved if solved else move_channel_to_unsolved
        try:
            source = await mover(guild, owner, dao, channel)
        except Exception:
            logger.exception("move_channel_to_owner: could not move channel %s",
                             getattr(channel, "id", "?"))
            return False
        if source is not None:
            # Table-agnostic: on a cross-owner relocation the vacated source
            # belongs to the OTHER join table (e.g. hunt overflow → round),
            # which the destination's dao would silently never match.
            maybe_consolidate_category(guild, source)
        return True

    primary = _home_category(guild, owner)
    if primary is None:
        return False
    if channel.category_id == primary.id:
        return True
    if puzzle_count(primary) + 1 > CATEGORY_SOFT_LIMIT:
        if _category_by_id(guild, owner.category_id) is None:
            # The owner's home is a channel (an in-place-converted meta),
            # so `primary` is that channel's HOST category — not ours
            # to split. split_group would silently no-op on it (it resolves
            # via _category_by_id) and retrying recurses on identical state
            # forever. Skip the move instead, as the pre-overflow code did.
            return False
        try:
            await split_group(guild, owner, dao)
        except Exception:
            logger.exception("move_channel_to_owner: could not split %s to make room",
                             getattr(owner, "id", "?"))
            return False
        if not is_split(owner, dao):
            # No progress — split_group hit one of its silent no-op paths, and
            # retrying would re-enter with byte-identical state forever.
            return False
        return await move_channel_to_owner(guild, owner, dao, channel, solved)

    source = getattr(channel, "category", None)
    try:
        async with layout_lock:
            await place_channel(guild, primary, channel, END if solved else ABOVE_LINE,
                                reason="move to owner")
    except Exception:
        logger.exception("move_channel_to_owner: could not move channel %s",
                         getattr(channel, "id", "?"))
        return False
    # The legacy-destination branch vacates a source too — trigger the vacated
    # owner's consolidation if it was a tracked category (of either table).
    if source is not None:
        maybe_consolidate_category(guild, source)
    return True


# ----------------------------------------------------------------- cleanup


# ----------------------------------------------------------------- consolidation
async def consolidate(guild, owner_id, dao):
    """The inverse of split/overflow, run after a count drops: per role
    (unsolved first — the side normal play keeps changing), reap dangling
    rows, reclaim empty overflow categories, and fold the highest-seq
    overflow back into lower-seq categories when everything fits with
    CONSOLIDATE_MARGIN to spare. Never renames anything (loose seq: Discord's
    name bucket is 2 edits / 10 min per channel, so renumbering surviving
    categories in lockstep would wedge the whole pass), and only ever deletes
    seq>=1 rows — seq=0 is structural. Idempotent; safe to re-trigger.
    """
    async with layout_lock:
        # The guild cache only reflects our own moves after the gateway
        # round-trips, so track what this run adds per target category and
        # count what the cache does not show there yet — otherwise two
        # successive folds could overfill.
        added = {}          # category id -> the channel ids put in it

        def _count(cat):
            shown = {ch.id for ch in cat.channels}
            return puzzle_count(cat) + len(added.get(cat.id, set()) - shown)

        for role in (ROLE_UNSOLVED, ROLE_SOLVED):
            await _consolidate_role(guild, owner_id, dao, role, _count, added)
        await _maybe_unsplit(guild, owner_id, dao, _count)


async def _consolidate_role(guild, owner_id, dao, role, _count, added):
    """One role's reap/reclaim/fold loop. Caller holds layout_lock."""
    while True:
        rows = sorted((r for r in dao.get_for_group(owner_id) if r.role == role),
                      key=lambda r: r.seq)
        # Pass 1: reap dangling rows and reclaim EMPTY overflow categories —
        # unconditionally, no margin gate. seq=0 rows are never touched.
        acted = False
        for row in rows:
            if row.seq < 1:
                continue
            cat = _category_by_id(guild, row.category_id)
            if cat is None:
                dao.delete(row.id)
                acted = True
            elif _count(cat) == 0:
                try:
                    await cat.delete(reason=DELETE_REASON)
                except Exception:
                    logger.exception("consolidate: could not delete empty category %s",
                                     row.category_id)
                    continue
                dao.delete(row.id)
                acted = True
        if acted:
            continue    # re-read rows and re-evaluate

        # Pass 2: fold the highest-seq overflow into the lower categories if
        # its occupants fit with CONSOLIDATE_MARGIN slots left over.
        if len(rows) < 2:
            return
        top = rows[-1]
        top_cat = _category_by_id(guild, top.category_id)
        lowers = [c for c in
                  (_category_by_id(guild, r.category_id) for r in rows[:-1])
                  if c is not None]
        if top_cat is None or not lowers:
            return
        movers = sorted(
            (ch for ch in top_cat.text_channels if ch.name != SOLVE_DIVIDER),
            key=_sibling_order)
        free = sum(max(0, CATEGORY_SOFT_LIMIT - _count(c)) for c in lowers)
        if len(movers) > free - CONSOLIDATE_MARGIN:
            return
        try:
            waiting = movers
            for target in lowers:
                room = max(0, CATEGORY_SOFT_LIMIT - _count(target))
                batch, waiting = waiting[:room], waiting[room:]
                if not batch:
                    continue
                arrived = added.setdefault(target.id, set())
                arrived.update(ch.id for ch in batch)
                await apply_category_order(
                    guild, target,
                    sorted(target.text_channels, key=_sibling_order) + batch,
                    reason="consolidate: fold an overflow category")
            await top_cat.delete(reason=DELETE_REASON)
        except Exception:
            logger.exception("consolidate: fold of category %s failed midway "
                             "(safe: row survives, next run resumes)", top.category_id)
            return
        dao.delete(top.id)
        # Loop: a further fold may now be possible.


def _sibling_order(ch):
    """Discord's own order for siblings: position, ties broken by id."""
    return (ch.position, ch.id)


async def apply_category_order(guild, category, ordered, *, reason):
    """Put *ordered* text channels into *category* in exactly that order, in
    ONE bulk position update. Channels currently elsewhere are moved in.

    Never use a loop of channel.edit(position=...) for this: each such call
    makes discord.py renumber every text channel in the guild from the cache,
    which is stale between calls (the CHANNEL_UPDATEs for the previous
    renumber haven't all arrived), so later channels land in the wrong place
    (live bug 2026-11-23: solved channels above the divider and general).
    Positions only order siblings within a parent, so numbering just this
    category 0..n-1 leaves every other category's order untouched.

    Discord changes ONE channel's parent per request (400, code 40009 "Only
    one channel can have a parent_id modified at a time"; test server,
    2026-12-25: a fold of several channels was refused whole). So with more
    than one channel coming in there is one request per incoming channel,
    each carrying the FINAL positions of every channel that is in the
    category by then. The positions come from *ordered*, worked out once
    before anything moves, never from the cache between requests, so the
    stale-cache scatter above cannot happen. A request that fails raises,
    leaving the channels of the requests before it moved in.

    Returns once the cache shows the new order (or after a short wait), so
    that whoever takes layout_lock next works from the channels as they are.
    Caller holds layout_lock.
    """
    members = {ch.id for ch in category.text_channels}
    incoming = [ch for ch in ordered if ch.id not in members]
    present = set(members)
    # No channel coming in: still one request, to set the order.
    for arriving in (incoming or [None]):
        if arriving is not None:
            present.add(arriving.id)
        payload = []
        for i, ch in enumerate(ordered):
            if ch.id not in present:
                continue
            entry = {"id": ch.id, "position": i}
            if arriving is not None and ch.id == arriving.id:
                entry["parent_id"] = category.id
            payload.append(entry)
        await guild._state.http.bulk_channel_update(guild.id, payload, reason=reason)
    for _ in range(_CACHE_WAIT_TRIES):
        if _shows_order(category, ordered):
            return
        await asyncio.sleep(_CACHE_WAIT_DELAY)
    logger.warning("the new channel order of category %s never reached the cache", category.id)


# How long to wait for the CHANNEL_UPDATE events of a move (normally within ms).
_CACHE_WAIT_TRIES = 30
_CACHE_WAIT_DELAY = 0.1


def _shows_order(category, ordered) -> bool:
    """True when the cache shows every channel of *ordered* in *category*, its
    text channels in that order."""
    if any(ch.category_id != category.id for ch in ordered):
        return False
    wanted = {ch.id for ch in ordered}
    shown = [ch.id for ch in sorted(category.text_channels, key=_sibling_order)
             if ch.id in wanted]
    # A voice channel can ride along in a fold: Discord orders those apart.
    return shown == [ch.id for ch in ordered if ch.id in set(shown)]


# Where place_channel puts a channel among its siblings.
TOP = "top"                  # above everything
ABOVE_LINE = "above_line"    # last of the unsolved; at the end with no solved line
BELOW_LINE = "below_line"    # first of the solved; at the end with no solved line
END = "end"                  # below everything


async def place_channel(guild, category, channel, where, *, reason):
    """Put one text channel at *where* in *category*, from wherever it is.

    The one way to position a single channel. channel.edit(position=...) is not:
    it renumbers every text channel in the server from the cache, so a channel
    moved a moment ago, here or in another category, goes back to its old number
    (see apply_category_order). Caller holds layout_lock. Raises when Discord
    refuses."""
    others = sorted((ch for ch in category.text_channels if ch.id != channel.id),
                    key=_sibling_order)
    line = next((i for i, ch in enumerate(others) if ch.name == SOLVE_DIVIDER), len(others))
    at = {TOP: 0, ABOVE_LINE: line, BELOW_LINE: line + 1, END: len(others)}[where]
    await apply_category_order(guild, category, others[:at] + [channel] + others[at:],
                               reason=reason)


def tidy_order(category, puzzle_channel_ids, solved_channel_ids, pinned_channel_id=None,
               chat_channel_id=None):
    """The correct order of a divider category's text channels, or None if
    the category has no divider (split categories need no tidying):

        pinned (a round's meta target, else the group's / hunt's general
        channel) → other non-puzzle channels → unsolved puzzles → divider →
        solved puzzles

    Each group keeps its current relative order. A pinned meta target stays
    on top only while unsolved; once solved it heads the solved block,
    directly under the divider — where a live solve puts it
    (_apply_solved_move moves a solved channel to divider + 1, with no target
    exemption).

    *chat_channel_id* is the general chat of a group with a target: it stays
    above everything, the target included, solved or not (the order
    create_tag_group makes). Ignored when that channel is not in *category*."""
    channels = sorted(category.text_channels, key=_sibling_order)
    divider = next((ch for ch in channels if ch.name == SOLVE_DIVIDER), None)
    if divider is None:
        return None
    chat = [ch for ch in channels if ch.id == chat_channel_id]
    target = [ch for ch in channels if ch.id == pinned_channel_id]
    target_solved = pinned_channel_id in solved_channel_ids
    pinned = [] if target_solved else target
    rest = [ch for ch in channels if ch is not divider
            and ch.id not in (pinned_channel_id, chat_channel_id)]
    other = [ch for ch in rest if ch.id not in puzzle_channel_ids]
    unsolved = [ch for ch in rest
                if ch.id in puzzle_channel_ids and ch.id not in solved_channel_ids]
    solved = [ch for ch in rest
              if ch.id in puzzle_channel_ids and ch.id in solved_channel_ids]
    if target_solved:
        solved = target + solved
    return chat + pinned + other + unsolved + [divider] + solved


async def tidy_category(guild, category, puzzle_channel_ids, solved_channel_ids,
                        pinned_channel_id=None, chat_channel_id=None):
    """Re-sort a divider category into tidy_order with one bulk update.
    Returns how many channels changed place (0 = already tidy, no API call),
    or None when the category has no divider. Takes layout_lock."""
    async with layout_lock:
        ordered = tidy_order(category, puzzle_channel_ids, solved_channel_ids,
                             pinned_channel_id, chat_channel_id)
        if ordered is None:
            return None
        current = sorted(category.text_channels, key=_sibling_order)
        moved = sum(1 for a, b in zip(current, ordered) if a is not b)
        if moved:
            await apply_category_order(guild, category, ordered,
                                       reason="tidy_category")
        return moved


# How long to wait for a freshly-created divider to appear in the guild cache
# (it arrives on the gateway CHANNEL_CREATE event, normally within ms).
_DIVIDER_WAIT_TRIES = 30
_DIVIDER_WAIT_DELAY = 0.1


def _wants_divider(category):
    """True if *category* is a group's or hunt's own home category that isn't
    split: those hold unsolved and solved puzzles together, so they belong
    around a divider. A split member (any row in either join table, the
    owner's first category included) and a hand-made category never do."""
    from bot.store import HuntCategoryDb, HuntJsonDb, TagGroupCategoryDb, TagGroupJsonDb
    if (TagGroupCategoryDb.get_by_category(category.id) is not None
            or HuntCategoryDb.get_by_category(category.id) is not None):
        return False
    return (TagGroupJsonDb.get_by_attr(category_id=category.id) is not None
            or HuntJsonDb.get_by_attr(category_id=category.id) is not None)


async def add_missing_divider(guild, category):
    """Give an unsplit group or hunt home category its solved divider if it has
    none (Groups were made without one before 2026-11-27). Created at the
    bottom; returns True once it is in the guild cache, so a re-sort can place
    solved puzzles below it, False when nothing was needed, and None when it
    was created but never arrived in the cache. Takes layout_lock."""
    if any(ch.name == SOLVE_DIVIDER for ch in category.text_channels):
        return False
    if not _wants_divider(category):
        return False
    async with layout_lock:
        await get_or_create_channel(
            guild=guild, category=category, channel_name=SOLVE_DIVIDER,
            channel_type="text", position=bottom_position(category))
        for _ in range(_DIVIDER_WAIT_TRIES):
            if any(ch.name == SOLVE_DIVIDER for ch in category.text_channels):
                return True
            await asyncio.sleep(_DIVIDER_WAIT_DELAY)
    logger.warning("add_missing_divider: divider for category %s never reached the cache",
                   category.id)
    return None


async def _maybe_unsplit(guild, owner_id, dao, _count):
    """Reverse split_group once the owner is fully folded: exactly one row per
    role (seq=0 each) and small enough that unsolved + solved + the divider
    fit under CATEGORY_SOFT_LIMIT with CONSOLIDATE_MARGIN to spare.

    Resumable order, rows deleted LAST: create the divider at the bottom of
    the unsolved category → wait for it to reach the guild cache (moves
    compute positions from the cache; without it a bulk renumber could land
    solved channels ABOVE the divider) → move the solved channels below it
    with explicit positions → delete the solved category → drop the rows.
    Every earlier crash point leaves the owner validly split. A solved row
    whose category was deleted out-of-band still completes (nothing to move).
    Caller holds layout_lock.
    """
    rows = dao.get_for_group(owner_id)
    unsolved = [r for r in rows if r.role == ROLE_UNSOLVED]
    solved = [r for r in rows if r.role == ROLE_SOLVED]
    if len(unsolved) != 1 or unsolved[0].seq != 0:
        return
    if len(solved) != 1 or solved[0].seq != 0:
        return
    u_cat = _category_by_id(guild, unsolved[0].category_id)
    if u_cat is None:
        return
    s_cat = _category_by_id(guild, solved[0].category_id)
    total = _count(u_cat) + (_count(s_cat) if s_cat is not None else 0) + 1
    if total > CATEGORY_SOFT_LIMIT - CONSOLIDATE_MARGIN:
        return
    try:
        await get_or_create_channel(
            guild=guild, category=u_cat, channel_name=SOLVE_DIVIDER,
            channel_type="text", position=bottom_position(u_cat))
        for _ in range(_DIVIDER_WAIT_TRIES):
            if any(ch.name == SOLVE_DIVIDER for ch in u_cat.channels):
                break
            await asyncio.sleep(_DIVIDER_WAIT_DELAY)
        else:
            logger.warning(
                "unsplit: divider for category %s never reached the cache; "
                "aborting (split state kept, next trigger retries)", u_cat.id)
            return
        if s_cat is not None:
            movers = sorted(
                (ch for ch in s_cat.text_channels if ch.name != SOLVE_DIVIDER),
                key=_sibling_order)
            if movers:
                await apply_category_order(
                    guild, u_cat,
                    sorted(u_cat.text_channels, key=_sibling_order) + movers,
                    reason="un-split: merge solved back")
            await s_cat.delete(reason=DELETE_REASON)
    except Exception:
        logger.exception("unsplit: failed midway for owner %s (safe: rows "
                         "survive, next run resumes)", owner_id)
        return
    dao.delete_for_group(owner_id)


def _consolidation_candidate(guild, owner_id, dao):
    """Cheap unlocked pre-check: is there anything consolidate() could
    plausibly do? Any seq>=1 row (fold / reclaim / reap), or a fully-folded
    owner small enough that un-split could fire. consolidate() re-reads all
    state under layout_lock, so a stale positive costs one no-op task."""
    rows = dao.get_for_group(owner_id)
    if not rows:
        return False
    if any(r.seq >= 1 for r in rows):
        return True
    unsolved = [r for r in rows if r.role == ROLE_UNSOLVED]
    solved = [r for r in rows if r.role == ROLE_SOLVED]
    if len(unsolved) != 1 or len(solved) != 1:
        return False
    u_cat = _category_by_id(guild, unsolved[0].category_id)
    if u_cat is None:
        return False
    s_cat = _category_by_id(guild, solved[0].category_id)
    total = puzzle_count(u_cat) + (puzzle_count(s_cat) if s_cat is not None else 0) + 1
    return total <= CATEGORY_SOFT_LIMIT - CONSOLIDATE_MARGIN


async def _consolidate_safely(guild, owner_id, dao):
    try:
        await consolidate(guild, owner_id, dao)
    except Exception:
        logger.exception("consolidate: background run failed for owner %s", owner_id)


# Strong references to in-flight background consolidation tasks. asyncio's event
# loop keeps only a WEAK reference to a bare create_task(), so a task no caller
# holds can be garbage-collected before it ever runs — which silently dropped
# every fold/un-split (all trigger sites discard the task). Hold the task here
# until it finishes so it is guaranteed to run.
_pending_consolidations: set = set()


def maybe_consolidate(guild, owner_id, dao):
    """Eager detection, deferred execution: run the cheap candidate check now
    and, if worthwhile, spawn consolidate() as a background task so callers
    (a solve command, a web request, delete_round's relocation loop) never
    block on channel moves. Duplicate triggers are harmless — consolidate is
    idempotent and serialised on layout_lock. Returns the task, or None."""
    try:
        if not _consolidation_candidate(guild, owner_id, dao):
            return None
    except Exception:
        logger.exception("maybe_consolidate: candidate check failed for owner %s",
                         owner_id)
        return None
    task = asyncio.create_task(_consolidate_safely(guild, owner_id, dao))
    # Keep a strong ref (see _pending_consolidations) so the loop can't GC the
    # task mid-flight; drop it when done.
    _pending_consolidations.add(task)
    task.add_done_callback(_pending_consolidations.discard)
    return task


def maybe_consolidate_category(guild, category):
    """maybe_consolidate for a category whose owning join table the caller
    doesn't know: a vacated source can belong to EITHER table — an unassigned
    puzzle leaving hunt overflow for a round's category, a member leaving a
    round for the hunt's general container, a puzzle deletion. Resolves the
    owner across both tables (lazily imported, same reason as
    _category_claimed); untracked categories are left alone."""
    if category is None:
        return None
    from bot.store import TagGroupCategoryDb, HuntCategoryDb
    for dao in (TagGroupCategoryDb, HuntCategoryDb):
        row = dao.get_by_category(category.id)
        if row is not None:
            return maybe_consolidate(guild, row.group_id, dao)
    return None


# ----------------------------------------------------------------- teardown
def _live_channel_ids(owner, channel_ids, going) -> set:
    """Those of *channel_ids* the database gives to something that stays when
    *owner*'s categories go: a puzzle's channel, or another group's general chat.
    *going*: channels to leave out, whose rows still exist though they are going
    too. Two queries."""
    from bot.store import PuzzleJsonDb, TagGroupJsonDb
    ids = [cid for cid in channel_ids if cid not in going]
    if not ids:
        return set()
    # By the group's id: *owner* may have been read before its chat was made. A
    # hunt has no chat of this kind, and its id can equal some group's.
    own_group = owner.id if hasattr(owner, "chat_channel_id") else None
    return (set(PuzzleJsonDb.get_solved_by_channel_ids(ids))
            | {cid for cid, group_id in TagGroupJsonDb.get_chat_owners(ids).items()
               if group_id != own_group})


def channels_in_use(channel_ids) -> set:
    """Those of *channel_ids* the database gives to anything at all: a puzzle, a
    group's general chat, or a hunt. For a delete that has no owner whose
    channels are meant to go (`!reconcile apply orphans`). Read afresh each
    call; raises when the database can't be read, and then nothing may go."""
    from bot.store import HuntJsonDb
    ids = list(channel_ids)
    return _live_channel_ids(None, ids, ()) | HuntJsonDb.recorded_channel_ids(ids)


async def _channel_ids_in(guild, categories) -> dict:
    """{category id: ids of the channels in it}, asked of Discord: for a moment
    after a move the cache still shows the old place. The cache if Discord
    can't say."""
    try:
        channels = await guild.fetch_channels()
    except Exception:  # noqa: BLE001
        logger.warning("teardown: could not list the server's channels; going by the cache",
                       exc_info=True)
        return {cat.id: {ch.id for ch in cat.channels} for cat in categories}
    return {cat.id: {ch.id for ch in channels if ch.category_id == cat.id}
            for cat in categories}


async def _tear_down(guild, owner, category_ids, *, sweep, going, keep, left):
    """Delete *owner*'s categories. *sweep*: and every channel in them (else only
    the solved line; Discord leaves the rest with no category).

    A channel the database still gives to something that is staying is never
    deleted, wherever the cache shows it (_live_channel_ids, read here, just
    before the deletes), and a category that really holds one is left standing.
    If the database can't be read nothing is deleted. The names of categories
    left standing are added to *left*. Takes layout_lock."""
    async with layout_lock:
        categories = [cat for cat in (_category_by_id(guild, cid) for cid in category_ids)
                      if cat is not None]
        shown = [ch for cat in categories for ch in list(cat.channels)]
        shown_ids = {ch.id for ch in shown}
        try:
            live = _live_channel_ids(owner, shown_ids, going)
        except Exception:
            logger.exception("teardown: could not read which channels are in use; "
                             "categories %s are left as they are", [c.id for c in categories])
            left.extend(cat.name for cat in categories)
            return
        for ch in shown:
            if ch.id in live or ch.id in keep:
                continue
            if not sweep and ch.name != SOLVE_DIVIDER:
                continue
            try:
                await ch.delete(reason=DELETE_REASON)
            except Exception:
                logger.exception("teardown: could not delete channel %s", ch.id)
        held = await _channel_ids_in(guild, categories)
        # Channels that came in too late for the cache to show them.
        late = set().union(*held.values()) - shown_ids
        try:
            live |= _live_channel_ids(owner, late, going)
        except Exception:
            logger.exception("teardown: could not read whether channels %s are in use", late)
            live |= late
        for cat in categories:
            if held[cat.id] & live:
                logger.warning("teardown: category %s still holds channels in use %s; "
                               "left standing", cat.id, held[cat.id] & live)
                left.append(cat.name)
                continue
            try:
                await cat.delete(reason=DELETE_REASON)
            except Exception:
                logger.exception("teardown: could not delete category %s", cat.id)


async def delete_group_categories(guild, tag_group, dao, *, going=frozenset(),
                                  keep_channel_ids=frozenset(), left=None):
    """Split state: delete every category the group owns, channels and all, and
    drop the join rows. Channels in use by something that is staying are never
    deleted and keep their category (see _tear_down). *going*: channels whose
    puzzle or group is being deleted too, though its row still exists.
    *keep_channel_ids*: channels nothing in the database protects that must not be
    deleted here; they do not keep a category. *left*: a list the names of
    categories left standing are added to. Returns True if it handled deletion,
    False if the group is in single-category state (see delete_single_category).
    """
    rows = dao.get_for_group(tag_group.id)
    if not rows:
        return False
    await _tear_down(guild, tag_group, [row.category_id for row in rows], sweep=True,
                     going=going, keep=keep_channel_ids, left=[] if left is None else left)
    dao.delete_for_group(tag_group.id)
    return True


async def delete_single_category(guild, tag_group, category_id, *, left=None):
    """Delete the one category of a group that is not split, and its solved line.
    No other channel is deleted, and one in use by something that is staying keeps
    the category (see _tear_down). *left* as for delete_group_categories."""
    await _tear_down(guild, tag_group, [category_id], sweep=False, going=frozenset(),
                     keep=frozenset(), left=[] if left is None else left)


# ----------------------------------------------------------------- rename
def group_rename_plan(guild, tag_group, new_name, dao):
    """Return the ordered list of ``(discord_object, new_name)`` renames for a
    group rename — GROUP ONLY.

    Renames every category the group owns (the single primary category, or every
    split unsolved/solved/overflow category) and the group's chat, wherever it
    sits (another group's category, after a fold). NEVER includes the target
    puzzle's channel. Objects Discord can no longer resolve are skipped.
    """
    from bot.core import group_chat
    new_cat_base = clean_category_name(new_name)
    plan = []

    rows = group_categories(tag_group, dao)
    if rows:
        for row in rows:
            cat = _category_by_id(guild, row.category_id)
            if cat is not None:
                plan.append((cat, overflow_category_name(new_cat_base, row.role, row.seq)))
    else:
        primary = primary_category(guild, tag_group)
        if primary is not None:
            plan.append((primary, new_cat_base))

    ch = group_chat.channel(guild, tag_group)
    if ch is not None:
        want = group_chat.name_for(ch, new_name)
        # Left out when already right: an edit would spend a rename token.
        if want != ch.name:
            plan.append((ch, want))

    return plan
