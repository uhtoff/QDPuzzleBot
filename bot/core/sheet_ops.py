"""The deliberate sheet moves, as both edges run them (sheet engine stage 4).

An EDGE module: these functions TAKE locks, so call them holding none. The bang
commands (bot/cogs/puzzles.py) and the dashboard routes (bot/web/actions.py) both
come through here, so a command and its control hold the same locks in the same
order. PuzzleService itself takes none.

The order, for every move:
  1. the group's file is made or joined under its TARGET puzzle's lock
     (PuzzleService.ensure_group_file), which is then released;
  2. each puzzle moves under its own lock and its subpuzzles'
     (locks.with_minis_lock_ids), one puzzle at a time;
  3. PuzzleService.after_block_move runs after that puzzle's locks are released.
Never one puzzle acquisition inside another (see the H5 note in bot/core/locks.py).

A move INTO a shared spreadsheet (a group's file, the hunt's own) also holds
that spreadsheet's lock (locks.sheet_file_lock), taken BEFORE the puzzle's, so
the moves into one file run one at a time however they were started: these
runs are separate tasks, and a few feed tags made in quick succession start a
few at once. A move into a group's file reads the group again once it holds
both (_into_group): a Collect or a fold takes minutes, and its group may have
been deleted, or have another file, by the time a puzzle's turn comes.
"""
import logging

from googleapiclient.errors import HttpError

from bot.core import sheet_location
from bot.core.locks import (
    hunt_sheet_lock, puzzle_lock, puzzles_lock, register_lock, sheet_file_lock, with_minis_lock_ids,
)
from bot.store import PuzzleJsonDb, TagGroupJsonDb

logger = logging.getLogger(__name__)


def _refuse(reason: str) -> dict:
    return {"ok": False, "reason": reason}


async def _group_with_file(service, hunt, group_id) -> tuple:
    """(group, result): the group as it is now with its file made or joined.
    result is ensure_group_file's, or a refusal ("no_group": it has gone)."""
    group = TagGroupJsonDb.get_by_attr(id=group_id)
    if group is None or group.hunt_id != hunt.id:
        return None, _refuse("no_group")
    if group.google_sheet_id:
        return group, {"ok": True, "file_id": group.google_sheet_id, "made": False,
                       "joined": False}
    if not group.target_puzzle_id:
        # A plain group: its file is a new one of its own, with no target
        # whose lock could guard making it.
        return group, await service.ensure_group_file(hunt, group)
    async with puzzle_lock(group.target_puzzle_id):
        # Read again under the lock: another run may have just made the file.
        group = TagGroupJsonDb.get_by_attr(id=group_id)
        if group is None:
            return None, _refuse("no_group")
        result = await service.ensure_group_file(hunt, group)
    return group, result


async def _board(service, hunt) -> None:
    try:
        await service.notifier.board_changed(hunt)
    except Exception:
        logger.exception("sheet move: board push failed for hunt %s", hunt.id)


async def _move_one(service, hunt, puzzle_id, move, *, into=None) -> tuple:
    """Run *move(puzzle)* under the puzzle's lock and its subpuzzles', then the
    follow-ups once they are released. *into*: the shared spreadsheet the tab
    is going into (a group's file, the hunt's own); its lock is taken first
    and held around the move, so one tab at a time arrives there. Leave it out
    for a move into a brand-new file. Returns (puzzle or None, result)."""
    async with sheet_file_lock(into):
        async with puzzles_lock(with_minis_lock_ids(puzzle_id)):
            puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
            if puzzle is None or puzzle.hunt_id != hunt.id:
                return None, _refuse("no_puzzle")
            result = await move(puzzle)
    if result["ok"]:
        await service.after_block_move(hunt, puzzle)
    return puzzle, result


def _into_group(hunt, group_id, file_id, move):
    """A move for _move_one that goes into a group's file: *move(puzzle,
    group)* with the group as it is NOW, read once the locks are held. Refused
    ("no_group") when the group has gone, or no longer names *file_id*, the
    file whose lock is held: nothing is moved into a file on the word of a
    group read minutes ago."""
    async def run(puzzle):
        group = TagGroupJsonDb.get_by_attr(id=group_id)
        if group is None or group.hunt_id != hunt.id or group.google_sheet_id != file_id:
            return _refuse("no_group")
        return await move(puzzle, group)
    return run


async def move_into_group(service, hunt, puzzle_id, group_id) -> dict:
    """"Move sheet into <group>": one puzzle's sheet into the group's file. If
    the group has no file, its target puzzle's own file becomes it first.
    Returns move_block's result, with "group" (its name) and "file_made"."""
    # What can be told from the puzzle alone is refused BEFORE the group's
    # file is made: making it is permanent (new puzzles in the group then go
    # there), and a move that was never going to happen must not cause it.
    early = PuzzleJsonDb.get_by_attr(id=puzzle_id)
    if early is None or early.hunt_id != hunt.id:
        return _refuse("no_puzzle")
    reason = service.sheet_move_precheck(hunt, early)
    if reason is not None:
        return _refuse(reason)
    group, ensured = await _group_with_file(service, hunt, group_id)
    if not ensured["ok"]:
        return ensured
    file_id = group.google_sheet_id
    _, result = await _move_one(
        service, hunt, puzzle_id,
        _into_group(hunt, group_id, file_id,
                    lambda puzzle, now: service.move_sheet_into_group(hunt, puzzle, now)),
        into=file_id)
    if ensured.get("made") and not result["ok"]:
        # The file was made only for this move, and the move did not happen:
        # take it back, so the refusal's "nothing has changed" is true and new
        # puzzles in the group do not start going into it. Under the file's
        # lock: taking a plain group's file back deletes it.
        async with sheet_file_lock(file_id):
            if group.target_puzzle_id:
                async with puzzle_lock(group.target_puzzle_id):
                    undone = await service.undo_group_file(hunt, group)
            else:
                undone = await service.undo_group_file(hunt, group)
        if not undone:
            result["file_made"] = True
            await _board(service, hunt)       # the group has a file now, even so
    elif ensured.get("made") or ensured.get("joined"):
        result["file_made"] = True
    result["group"] = group.name
    return result


async def own_file_again(service, hunt, puzzle_id) -> dict:
    """"Give this puzzle its own file again". Returns move_block's result."""
    _, result = await _move_one(
        service, hunt, puzzle_id, lambda puzzle: service.give_own_file(hunt, puzzle))
    return result


async def collect_group(service, hunt, group_id) -> dict:
    """"Collect this group's sheets": every member's sheet into the group's
    file, one puzzle at a time. One that fails does not stop the rest. Returns
    {"ok": True, "group", "file_url", "file_made", "moved": [names],
    "failed": [{"name", "reason"}]}, or a refusal when the group can have no
    file."""
    group, ensured = await _group_with_file(service, hunt, group_id)
    if not ensured["ok"]:
        return ensured
    moved, failed = [], []
    file_id = group.google_sheet_id
    into = _into_group(hunt, group_id, file_id,
                       lambda puzzle, now: service.move_sheet_into_group(hunt, puzzle, now))
    for candidate in service.collect_candidates(hunt, group):
        try:
            _, result = await _move_one(service, hunt, candidate.id, into, into=file_id)
        except Exception:
            logger.exception("collect: puzzle %s of group %s failed", candidate.id, group.id)
            result = _refuse("error")
        if result["ok"]:
            moved.append(candidate.name)
        elif result["reason"] != "already_there":
            failed.append({"name": candidate.name, "reason": result["reason"]})
    await _board(service, hunt)
    return {"ok": True, "group": group.name,
            "file_url": sheet_location.spreadsheet_link(group.google_sheet_id),
            "file_made": bool(ensured.get("made") or ensured.get("joined")),
            "moved": moved, "failed": failed}


async def fold_sheets(service, hunt, meta_id, destination_id, *, move_placed=False) -> dict:
    """The sheet half of "Fold into another category" / !consolidate_to, run
    AFTER the channels have moved (holding no lock): where the destination
    group has a file, the folded group's puzzles that are in files of their own
    become tabs in it (13 December rule 5). *move_placed* also moves tabs
    already placed elsewhere. A destination with no file moves nothing: a fold
    never makes one. Returns {"ok": True, "group", "file_url", "moved": [names],
    "failed": [{"name", "reason"}]}; "moved" is empty when nothing applied."""
    meta = TagGroupJsonDb.get_by_attr(id=meta_id)
    dest = TagGroupJsonDb.get_by_attr(id=destination_id)
    if meta is None or dest is None or meta.hunt_id != hunt.id or dest.hunt_id != hunt.id:
        return _refuse("no_group")
    out = {"ok": True, "group": dest.name,
           "file_url": sheet_location.spreadsheet_link(dest.google_sheet_id),
           "moved": [], "failed": []}
    if not dest.google_sheet_id:
        return out
    folded_target = meta.target_puzzle_id
    file_id = dest.google_sheet_id
    into = _into_group(hunt, destination_id, file_id,
                       lambda puzzle, now: service.move_sheet_into_group(
                           hunt, puzzle, now, anchor_ok=puzzle.id == folded_target))
    for candidate in service.fold_sheet_candidates(hunt, meta, dest, move_placed=move_placed):
        try:
            _, result = await _move_one(service, hunt, candidate.id, into, into=file_id)
        except Exception:
            logger.exception("fold: puzzle %s of group %s failed", candidate.id, meta.id)
            result = _refuse("error")
        if result["ok"]:
            out["moved"].append(candidate.name)
        elif result["reason"] != "already_there":
            out["failed"].append({"name": candidate.name, "reason": result["reason"]})
    if meta.target_puzzle_id:
        async with puzzle_lock(meta.target_puzzle_id):
            meta = TagGroupJsonDb.get_by_attr(id=meta_id)
            if meta is not None:
                await service.settle_folded_group_file(hunt, meta, dest)
    if out["moved"]:
        await _board(service, hunt)
    return out


# --- The `groups` defaults (sheet engine stage 5) --------------------------------
#
# The moves a `groups` hunt makes by itself. PuzzleService schedules these as
# background tasks (never under a puzzle lock); each decides again from the
# puzzle as it is once the locks are held, so a late or repeated run is harmless.
# None of them raises.

async def follow_channel(service, hunt, puzzle_id, group_id) -> dict:
    """13 December rule 3: a puzzle's channel has followed a feeds tag into a
    group's category, so its sheet follows into the group's file, once."""
    try:
        group, ensured = await _group_with_file(service, hunt, group_id)
        if not ensured["ok"]:
            return ensured
        file_id = group.google_sheet_id
        _, result = await _move_one(
            service, hunt, puzzle_id,
            _into_group(hunt, group_id, file_id,
                        lambda puzzle, now: service.follow_first_feed(hunt, puzzle, now)),
            into=file_id)
        return result
    except Exception:
        logger.exception("sheet of puzzle %s did not follow its channel into group %s",
                         puzzle_id, group_id)
        return _refuse("error")


async def return_to_ungrouped(service, hunt, puzzle_id) -> dict:
    """13 December rule 9: a puzzle's last feed tag has gone, so its sheet
    goes back to a file of its own."""
    try:
        # Back into the hunt's own spreadsheet, where ungrouped puzzles share
        # it: one at a time there too. A file of its own is new: no lock.
        shared = (hunt.google_sheet_id
                  if sheet_location.ungrouped_kind(hunt) == sheet_location.FILE_HUNT else None)
        _, result = await _move_one(
            service, hunt, puzzle_id,
            lambda puzzle: service.return_sheet_to_ungrouped(hunt, puzzle), into=shared)
        return result
    except Exception:
        logger.exception("sheet of puzzle %s did not return to a file of its own", puzzle_id)
        return _refuse("error")


async def after_group_deleted(service, hunt, file_id, puzzle_ids) -> dict:
    """13 December rule 8: a group has been deleted and its puzzles kept. Each
    of them that now feeds nothing leaves the group's file for a file of its
    own, one at a time; then the file itself is retired
    (PuzzleService.retire_group_file). Returns {"moved": [ids], "file": what
    became of the file}."""
    moved = []
    for puzzle_id in puzzle_ids:
        result = await return_to_ungrouped(service, hunt, puzzle_id)
        if result["ok"]:
            moved.append(puzzle_id)
    # Under the file's lock: this may delete it, and a move into it that was
    # already queued must either land first (the file then stays, in use) or
    # find its group gone and move nothing.
    async with sheet_file_lock(file_id):
        outcome = await service.retire_group_file(hunt, file_id)
    await _board(service, hunt)
    return {"moved": moved, "file": outcome}


async def group_own_file(service, hunt, group_id) -> dict:
    """13 December rule 1's offer, accepted: give a group a file of its own,
    by moving its target puzzle's tab into a new one. For a group that shares
    another group's file, and for one with no file because its target is a tab
    of the hunt's spreadsheet. Returns move_block's result."""
    group = TagGroupJsonDb.get_by_attr(id=group_id)
    if group is None or group.hunt_id != hunt.id:
        return _refuse("no_group")
    if not group.target_puzzle_id:
        return _refuse("group_no_target")
    if not group.google_sheet_id:
        # No file at all: its target is a tab of the hunt's spreadsheet. The
        # tab moves into a file of its own, which becomes the group's.
        return await form_group_file(service, hunt, group_id)

    async def move(target):
        fresh = TagGroupJsonDb.get_by_attr(id=group_id)
        if fresh is None:
            return _refuse("no_group")
        # The puzzle loaded under the lock is the one that is moved, so the
        # follow-ups (_move_one) see its new address.
        return await service.give_group_own_file(hunt, fresh, target=target)
    _, result = await _move_one(service, hunt, group.target_puzzle_id, move)
    return result


async def form_group_file(service, hunt, group_id) -> dict:
    """A file for a group whose target puzzle is a TAB of the hunt's
    spreadsheet (promoted where it was; it stays there unless someone asks
    for this): the target's tab, with its block, moves into a file of its own,
    and that file becomes the group's. Its link changes this once. Never
    automatic: reached through group_own_file, an offer someone accepted. Decided again under
    the locks; a group that has a file by then, or a target that is in a file,
    needs nothing moved. Never raises."""
    try:
        group = TagGroupJsonDb.get_by_attr(id=group_id)
        if group is None or group.hunt_id != hunt.id:
            return _refuse("no_group")
        if group.google_sheet_id:
            return _refuse("not_needed")
        if not group.target_puzzle_id:
            return _refuse("group_no_target")

        async def move(target):
            fresh = TagGroupJsonDb.get_by_attr(id=group_id)
            if fresh is None:
                return _refuse("no_group")
            if fresh.google_sheet_id:
                return _refuse("not_needed")
            if target.google_sheet_id:
                # In a file after all: that file is the group's, nothing moves.
                ensured = await service.ensure_group_file(hunt, fresh)
                return _refuse("not_needed") if ensured["ok"] else ensured
            result = await service.move_block(hunt, target, sheet_location.FILE_OWN)
            if result["ok"]:
                ensured = await service.ensure_group_file(hunt, fresh)
                if not ensured["ok"]:
                    logger.error("group %s: its target moved to a file of its own but the "
                                 "file could not be made the group's (%s)",
                                 group_id, ensured["reason"])
            return result
        _, result = await _move_one(service, hunt, group.target_puzzle_id, move)
        if result["ok"]:
            await _board(service, hunt)
        return result
    except Exception:
        logger.exception("group %s did not get its file", group_id)
        return _refuse("error")


async def add_template(service, guild, hunt, puzzle_id, template_id, *, added_by=""):
    """Add template *template_id* to puzzle *puzzle_id* under its lock. Returns
    the new AdditionalSheetData; raises RuntimeError(slug) for a refusal
    (refusals.TEMPLATE_REFUSALS)."""
    try:
        async with puzzle_lock(puzzle_id):
            puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
            if puzzle is None or puzzle.hunt_id != hunt.id:
                raise RuntimeError("puzzle_not_found")
            return await service.add_template(guild, hunt, puzzle, template_id, added_by=added_by)
    except HttpError as exc:
        logger.exception("add_template: Google refused template %s for puzzle %s",
                         template_id, puzzle_id)
        raise RuntimeError("template_failed") from exc


async def register_tab(service, guild, hunt, puzzle_id, spreadsheet_id, page_id, *, added_by=""):
    """Register a hand-added tab as one of puzzle *puzzle_id*'s sheets, or as a
    hunt working sheet when that is None. The hunt's register lock comes first,
    then the puzzle's (or the hunt's sheet lock). Returns PuzzleService's
    register_tabs.Registered; raises RuntimeError(slug) for a refusal
    (refusals.REGISTER_REFUSALS)."""
    try:
        async with register_lock(hunt.id):
            if puzzle_id is None:
                async with hunt_sheet_lock(hunt.id):
                    return await service.register_tab(
                        guild, hunt, None, spreadsheet_id, page_id, added_by=added_by)
            async with puzzle_lock(puzzle_id):
                puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
                if puzzle is None or puzzle.hunt_id != hunt.id:
                    raise RuntimeError("puzzle_not_found")
                return await service.register_tab(
                    guild, hunt, puzzle, spreadsheet_id, page_id, added_by=added_by)
    except HttpError as exc:
        logger.exception("register_tab: Google refused tab %s of %s", page_id, spreadsheet_id)
        raise RuntimeError("register_failed") from exc
