"""Per-puzzle async mutex shared across all surfaces (M4).

Discord bang-commands (via the with_puzzle_mutex decorator in bot/cogs/puzzles.py)
and the web dashboard (bot/web/actions.py) both serialize per-puzzle writes through
this single registry, so a dashboard solve/retag can no longer interleave with a
bang-command on the same puzzle and lose updates.

NOTE: asyncio.Lock is NOT reentrant, and never times out. Acquire a given puzzle's
lock at most once per task. Locking lives at the edges (the bang decorator and the
web handlers); the ctx-free PuzzleService deliberately does NOT lock, so an edge that
already holds the lock can call the service without deadlocking.

ONE SORTED ACQUISITION PER MUTATION (H5). A task must take every puzzle lock it
needs in a single `puzzles_lock` call, never one lock and then another: nesting
acquisitions is what creates a lock-ORDER cycle. bulk_re_edge used to take its
members' locks itself while the convert edges held the target's, giving order
`T, then sorted(members)`; delete_round/delete_hunt/archive_hunt take
`sorted(members u {T})` (the target is a member -- it carries a `target` self-edge
row). Any member id below the target id then wedged convert and delete against each
other forever. Group-wide mutations now all go through one `puzzles_lock` over
`convert_lock_ids(...)`, so every task acquires in the same global order.

There are DELIBERATE exceptions inside PuzzleService, each safe only because of
who calls it. Adding a caller that already holds the relevant lock deadlocks the bot
permanently -- no error, no timeout, just a wedged event loop until restart:

  - refresh_meta takes rollup_lock, on the disjoint round-id key space (see below).
  - share_url_with_teams takes puzzle_lock(sibling.id) one at a time; call only after
    the caller's puzzle lock is released (web route after the `async with`, in a
    background task; !link via after_puzzle_unlock).
  - link_informs_for_evidence / unlink_informs_for_evidence take
    puzzle_lock(source_puzzle_id) (M5), or the parent's lock for a mini's evidence
    (the parent takes the tag). Safe ONLY because every caller is a bare
    asyncio.create_task from a lock-free web handler (bot/web/actions.py). Note the
    adjacent trap: !clue/!clues already call refresh_informs_targets from INSIDE
    with_puzzle_mutex, so routing a bang command through the link path instead would
    hang on the source puzzle's own lock.
  - refresh_given_matching_tab takes puzzle_lock(parent.id) INSIDE
    rollup_lock(("given_matching", parent.id)), and only while it makes the
    puzzle's matching tab (_make_given_matching_tab): the reverse of the usual
    puzzle-lock-first order. It must only ever be awaited by something that holds
    neither that puzzle's lock nor a puzzles_lock containing it. Its awaiters are
    the background task schedule_given_matching starts (refresh_given_matching_safe)
    and !rebuild_matching (no with_puzzle_mutex, on purpose). A web route that
    wants it must call it after its `async with puzzle_lock(...)` block, or
    schedule it. The same holds, inside the same rollup lock, for each MINI of
    that puzzle it makes ready for given answers (_refresh_given_mini_tables
    takes puzzle_lock(mini.id) while it lays the mini's tab out): nothing that
    holds a mini's lock, or a puzzles_lock containing one, may await it.

The bang edge also re-reads under the lock (with_puzzle_mutex ->
Puzzles._refresh_environment), which takes no lock of its own.
"""
import asyncio
from collections import defaultdict
from contextlib import AsyncExitStack, asynccontextmanager

# One asyncio.Lock per puzzle id.
_PUZZLE_LOCKS = defaultdict(asyncio.Lock)

# One asyncio.Lock per ROUND id, guarding writes to that round's roll-up sheet (M5).
# Kept in a SEPARATE registry from _PUZZLE_LOCKS: a puzzle id and a round id are
# both plain ints from different tables, so a shared registry would make
# "puzzle 5" and "round 5" collide on one lock.
_ROLLUP_LOCKS = defaultdict(asyncio.Lock)

# One asyncio.Lock per HUNT id, serializing puzzle/group CREATION within a hunt so
# the duplicate-name check and the create it guards run as one critical section.
# Separate registry (hunt id is yet another int space) for the same reason as above.
_HUNT_CREATE_LOCKS = defaultdict(asyncio.Lock)

# One asyncio.Lock per TAG GROUP id, serializing a group's type change. The
# member puzzle locks alone leave an EMPTY group unguarded (nothing to lock),
# so two promotes could each make a meta. Separate registry: a group id is
# another int space.
_GROUP_LOCKS = defaultdict(asyncio.Lock)

# One asyncio.Lock per HUNT id, serializing writes to that hunt's OWN working
# sheets. Needed because with_puzzle_mutex no-ops when there is no puzzle in
# context, so a hunt-level !add_sheet would otherwise race another on the Sheets
# API. Separate registry again (hunt id is a different int space from puzzle id),
# and separate from _HUNT_CREATE_LOCKS: that one guards puzzle/group creation, and
# reusing it would make adding a scratch sheet block someone creating a puzzle.
_HUNT_SHEET_LOCKS = defaultdict(asyncio.Lock)

# One asyncio.Lock per HUNT id, so one hand-added tab cannot be registered to two
# puzzles at once: their puzzle locks are different, and each would see it free.
_REGISTER_LOCKS = defaultdict(asyncio.Lock)

# One asyncio.Lock per SPREADSHEET id, so only one tab at a time moves INTO a
# shared spreadsheet (a group's file, or the hunt's own). Each move works out
# where its block goes from the tabs as they are and then copies them in one
# by one; two at once land in each other's blocks. Keys are Google file ids
# (strings), a space of their own.
_SHEET_FILE_LOCKS = defaultdict(asyncio.Lock)


@asynccontextmanager
async def puzzle_lock(puzzle_id):
    """Hold the per-puzzle lock for the duration of the block, waiting if another
    holder (bang-command or web action) currently has it."""
    async with _PUZZLE_LOCKS[puzzle_id]:
        yield


@asynccontextmanager
async def puzzles_lock(puzzle_ids):
    """Hold EVERY listed puzzle's lock for the duration of the block (M10, #45):
    round/hunt teardown needs to serialize against a concurrent solve/retag on ANY
    of its member puzzles, not just one. Acquired in sorted order so two
    overlapping multi-puzzle holders (e.g. two round deletions sharing a puzzle)
    can't deadlock each other; a single-puzzle holder (puzzle_lock/
    with_puzzle_mutex) never blocks waiting on a second lock, so it can't join a
    cycle either. Waits if any lock is currently held; de-dupes ids so a puzzle
    listed twice is only locked once (asyncio.Lock is not reentrant).

    Sorted order only prevents cycles while it is the ONLY acquisition a task
    makes -- see the H5 note at the top of this module before nesting one lock
    acquisition inside another."""
    async with AsyncExitStack() as stack:
        for puzzle_id in sorted(set(puzzle_ids)):
            await stack.enter_async_context(_PUZZLE_LOCKS[puzzle_id])
        yield


def with_minis_lock_ids(puzzle_id):
    """*puzzle_id* plus every mini of it: what an edge holds, in ONE `puzzles_lock`
    call (H5), to delete a puzzle's minis, or the puzzle and its minis with it.

    The rule (user, 2026-12-13): whatever changes or deletes a mini holds that
    mini's lock; the parent's lock is only for adding a mini. Deleting ONE mini
    therefore holds just that mini's lock. Deleting them all holds each of theirs
    and the parent's too, so nobody adds one meanwhile. Before this a delete held
    only the parent's, so an answer-count change to a mini (the mini's lock) could
    run inside it and leave a hand-set Expect one out (review 2026-12-13, finding 3).

    Read before the lock is taken, like convert_lock_ids: a mini added in that
    window is deleted without its own lock held. It has existed for moments.
    """
    from bot.store import PuzzleJsonDb

    return {puzzle_id} | {m.id for m in PuzzleJsonDb.get_minis(puzzle_id)}


def convert_lock_ids(*, puzzle_id=None, tag_group=None, target_minis=False):
    """Every puzzle id a convert must hold to mutate a group: the group's members
    (which include its target -- the target carries a `target` self-edge row) plus
    the puzzle being converted, whether or not it is grouped yet.

    Group-wide mutations feed this set to ONE `puzzles_lock` call, so convert and
    delete/archive acquire the same puzzles in the same global order and cannot
    wedge each other (H5). Pass `puzzle_id` for the puzzle-keyed converts and
    `tag_group` for the group-keyed one; a bare puzzle with no group yet yields
    just itself.

    `target_minis=True`, for a convert that DELETES the group's target: its minis
    too, which are not among the members (with_minis_lock_ids has the rule).

    Imports the DAOs locally, matching the web edges (`from bot.store import ...`
    inside the handler): this module is imported by nearly everything and must not
    pull the DB layer in at import time.

    NOTE: the set is read before the lock is taken, so a puzzle tagged into the
    group in that window is not covered -- the same pre-existing window the delete
    edges have. `convert_tag_group_type` likewise creates its new target puzzle
    inside the critical section, after the ids are fixed; nothing else can reach
    that row until it is committed.
    """
    from bot.store import PuzzleJsonDb, TagGroupJsonDb

    ids = set()
    if puzzle_id:
        ids.add(puzzle_id)
        if tag_group is None:
            tag_group = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle_id)
    if tag_group is not None:
        if tag_group.target_puzzle_id:
            ids.add(tag_group.target_puzzle_id)
            if target_minis:
                ids |= with_minis_lock_ids(tag_group.target_puzzle_id)
        ids.update(p.id for p in PuzzleJsonDb.get_all_from_tag_group(tag_group.id))
    return ids


def group_type_done(tag_group, new_type):
    """True if *tag_group* is already *new_type* in full: the type matches AND
    its meta link agrees (a Group has none, every other type has one). A
    promote that committed the type but died before making the meta is not
    done, so it can be finished by asking again. Checked under the
    convert locks by both group-keyed type-change edges (web change-type
    and the bang promote of a plain Group)."""
    has_target = bool(tag_group.target_puzzle_id)
    return tag_group.type == new_type and has_target == (new_type != "Group")


# How many times a group-keyed type change re-takes its locks when the group's
# members changed while it waited, before giving up.
TYPE_CHANGE_LOCK_TRIES = 3


@asynccontextmanager
async def hunt_create_lock(hunt_id):
    """Serialize puzzle/group creation within a hunt so the duplicate-name check
    and the create it guards form one atomic critical section — a double-submit
    (or two concurrent creators) can't both pass the check and each create a row.

    Held at the edges around check+create -- the web handlers, and since M28 the
    bang !puzzle and round-create paths too; the lock-free PuzzleService it calls
    never re-acquires it. create_puzzle/create_tag_group take deeper locks
    (category_layout.layout_lock, rollup_lock) only AFTER this one and never the
    reverse, so there is no lock-ordering cycle.

    The bang edge can nest this under a puzzle lock, when !puzzle runs in a round
    channel and with_puzzle_mutex already holds the group's target. That order is
    strictly one-way -- puzzle lock -> hunt_create_lock -> layout_lock/rollup_lock
    -- because nothing acquires a puzzle lock while holding this one, so it adds
    no cycle. Keep it that way: acquiring a puzzle lock inside this would.

    !reconcile's group chat step holds it too (after the group's locks, before
    layout_lock), so it never sees a group whose chat is still being made. So does
    its orphan delete, for one channel at a time (before layout_lock) or one tab at a
    time (after register_lock)."""
    async with _HUNT_CREATE_LOCKS[hunt_id]:
        yield


@asynccontextmanager
async def group_lock(tag_group_id):
    """Serialize changes to one group's type (the dashboard's change-type).

    Taken INSIDE the group's puzzles_lock and never the other way round, and
    nothing else takes it, so it adds no lock-order cycle. Hold it around a
    re-read of the group so a request that waited acts on what the previous
    holder left, not on the copy it read before waiting."""
    async with _GROUP_LOCKS[tag_group_id]:
        yield


@asynccontextmanager
async def group_target_lock(tag_group_id):
    """Hold the lock of the group's target puzzle (none for a group with no
    target) and yield the group as it is under it, or None when it has gone.

    Which puzzle is the target can change while waiting for the lock: then it is
    let go and the new target's taken, one at a time, never one inside another."""
    from bot.store import TagGroupJsonDb

    group = TagGroupJsonDb.get_by_attr(id=tag_group_id)
    while group is not None and group.target_puzzle_id:
        async with puzzle_lock(group.target_puzzle_id):
            fresh = TagGroupJsonDb.get_by_attr(id=tag_group_id)
            if fresh is not None and fresh.target_puzzle_id == group.target_puzzle_id:
                yield fresh
                return
        group = fresh
    yield group


GROUP_MISSING = object()  # run_group_locked: the group no longer exists
GROUP_BUSY = object()  # run_group_locked: membership kept growing while waiting
GROUP_DONE = object()  # run_group_locked: done(fresh) was true, nothing was run


async def run_group_locked(tag_group_id, body, *, extra_ids=frozenset(), initial=None,
                           done=None, target_minis=False):
    """Take puzzles_lock(convert_lock_ids(tag_group=...) | extra_ids) + group_lock
    ONCE, re-read the group under them, re-take (up to TYPE_CHANGE_LOCK_TRIES) when
    the membership grew while waiting, then `return await body(fresh_group)`.

    The set is one sorted acquisition and never a second on top of it (H5): when
    the group gained a member or meta that isn't held, everything is released and
    the whole set is taken again. `body` always sees the group as the previous
    holder left it, so a done-check belongs inside it.

    `initial` is the group the caller has already read (it saves one read); when
    omitted the group is read here. `done(fresh)`, when given, is checked on the
    re-read group BEFORE the membership check (a finished group must not force a
    retake) and yields GROUP_DONE. Returns GROUP_MISSING if the group is gone,
    GROUP_BUSY when the tries run out. `target_minis=True` when `body` deletes the
    group's target: its minis are held, and looked for again under the lock, as the
    members are. Imports the DAO locally, like convert_lock_ids."""
    from bot.store import TagGroupJsonDb

    extra = set(extra_ids)
    tag_group = initial or TagGroupJsonDb.get_by_attr(id=tag_group_id)
    if tag_group is None:
        return GROUP_MISSING
    for _attempt in range(TYPE_CHANGE_LOCK_TRIES):
        held = convert_lock_ids(tag_group=tag_group, target_minis=target_minis) | extra
        async with puzzles_lock(held), group_lock(tag_group_id):
            fresh = TagGroupJsonDb.get_by_attr(id=tag_group_id)
            if fresh is None:
                return GROUP_MISSING
            if done is not None and done(fresh):
                return GROUP_DONE
            needed = convert_lock_ids(tag_group=fresh, target_minis=target_minis) | extra
            if needed <= held:
                return await body(fresh)
            tag_group = fresh
    return GROUP_BUSY


@asynccontextmanager
async def hunt_sheet_lock(hunt_id):
    """Serialize writes to a hunt's own working sheets (add/remove), so two
    people running !add_sheet in the hunt channel at once cannot race on the
    Sheets API.

    Held at the edge (the cog decorator), like the puzzle lock, so the lock-free
    PuzzleService it calls never re-acquires it. Never held at the same time as a
    puzzle lock: a sheet command has either a puzzle or a hunt in context, never
    both, so there is no lock-ordering cycle to reason about.
    """
    async with _HUNT_SHEET_LOCKS[hunt_id]:
        yield


@asynccontextmanager
async def register_lock(hunt_id):
    """Serialize registering hand-added tabs in one hunt (sheet_ops.register_tab)
    with each other and with !reconcile's orphan delete, which holds it for one tab
    at a time. ORDER: this lock FIRST, then the puzzle's, the hunt sheet lock or
    hunt_create_lock; nothing that holds one of those ever asks for this one, so
    there is no cycle."""
    async with _REGISTER_LOCKS[hunt_id]:
        yield


@asynccontextmanager
async def sheet_file_lock(spreadsheet_id):
    """Hold the lock of the spreadsheet a tab is being moved INTO, so the
    moves into one shared file run one at a time (review 2026-12-25: a groups
    hunt's automatic moves are separate background runs, and several feed
    tags made in a few seconds started several at once). A falsy id is a
    brand-new file nobody else can be moving into: no lock.

    ORDER: this lock FIRST, then the puzzle's (bot/core/sheet_ops.py
    _move_one). A run waiting its turn for the file therefore holds no puzzle
    lock, so the puzzle stays free for commands while it queues. Only
    sheet_ops takes this lock, and never while holding a puzzle lock, so the
    two registries cannot form a cycle. Retiring or taking back a group's file
    (the two places that delete one) hold it too, so a file is never deleted
    under a move into it."""
    if not spreadsheet_id:
        yield
        return
    async with _SHEET_FILE_LOCKS[spreadsheet_id]:
        yield


@asynccontextmanager
async def group_file_lock(group_id):
    """Hold while a plain group's spreadsheet is made, so two first moves into
    the group make one file. A LEAF: taken inside PuzzleService
    (_make_plain_group_file), by callers that may hold puzzle locks or none,
    and nothing under it takes another lock, so it cannot join a cycle. Its key
    can never be a spreadsheet id, so it shares that registry."""
    async with _SHEET_FILE_LOCKS[("group", group_id)]:
        yield


@asynccontextmanager
async def rollup_lock(round_id):
    """Hold the per-round roll-up lock so only one writer touches a given meta
    sheet at a time, waiting if another holder has it.

    Unlike the per-puzzle lock (held at the edges so the ctx-free PuzzleService can
    stay lock-free and non-reentrant), this lock is taken INSIDE
    PuzzleService.refresh_meta — the single choke point every meta-sheet write
    (solve, retag, !rebuild, create) routes through. That is deadlock-safe because
    the fan-out callers refresh metas one at a time, so at most one rollup lock is
    held per task, on a key space (round id) disjoint from the puzzle lock's. The
    lock wraps the DB read as well as the render, so each holder renders
    post-commit state (no lost update against a concurrent rebuild).

    One holder does not fit that argument: refresh_given_matching_tab keys it
    ("given_matching", puzzle id) -- still disjoint from round ids, a tuple never
    equals an int -- but takes a puzzle lock INSIDE it while making the tab. It is
    safe only because nothing holding that puzzle's lock awaits it, and because
    no puzzle-lock holder takes a ("given_matching", ...) rollup lock (see the
    exception list at the top of this module)."""
    async with _ROLLUP_LOCKS[round_id]:
        yield
