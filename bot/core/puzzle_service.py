"""Ctx-free service layer for puzzle operations (M3).

The canonical implementation of each puzzle operation lives here. The Discord
bang-commands and the web dashboard are thin edges that call into this service;
the service does DB + Google Sheets + intrinsic Discord mutations and RAISES on
failure. Presentation (embeds, confirmations) and error-tolerance policy stay at
the edges.
"""
import asyncio
import contextlib
import contextvars
import datetime
import functools
import inspect
import logging
import re
import time
from typing import AbstractSet, Any, Callable, Literal, NamedTuple

import discord
import pytz
from googleapiclient.errors import HttpError

from bot.store import SUBPUZZLE_EDGE, PuzzleJsonDb, TagGroupJsonDb, HuntJsonDb, GuildSettingsDb, SheetsJsonDb, RollupsJsonDb, EvidenceJsonDb, TagGroupCategoryDb, HuntCategoryDb, CanvasRegionJsonDb, MultiTeamDb, SheetMovesDb, SheetFilesDb  # noqa: F401  # GuildSettingsDb kept as a tests' patch target
from bot.core.answers import (
    AnswerCountShort, normalize_answer, record_add, record_change, record_edit, record_partial, record_remove,
    record_set_expected, record_solve, record_unsolve, solve_shortfall,
)
from bot.core.given import GivenOnMini
from bot.store.answer_data import AnswerData
from bot.core import category_layout, category_order, drive_sharing, file_tabs, group_chat, group_link, hunt_archive, media_gc, mod_invite, priority_facts, register_tabs, role_gate, sheet_location, sheet_moves, sheet_ops, sheet_templates, voice
from bot.core.placements import (
    answer_state, auto_place, effective_placements, eligible_targets,
    is_multi_answer, place, place_all, place_on_join, set_answer_feeds_nothing, set_puzzle_feeds_nothing, unplace, unplace_all,
)
from bot.core.constants import ADMIN_ROLES, STATUSES, PRIORITIES, UNSOLVED_STATUS, BACKSOLVED_STATUS, DEFAULT_HEADER_STYLE, HEADER_COMPACT, HEADER_FULL, HEADER_STYLES
from bot.store.puzzle_data import PuzzleData, AdditionalSheetData
from bot.store.rollup_data import RollupData
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE, TagGroupData
from bot.store.hunt_data import HuntData
from bot.core.locks import (GROUP_BUSY, group_file_lock, hunt_create_lock, rollup_lock,
                            puzzle_lock, register_lock, run_group_locked)
from bot.core.team_name import clean_team_name
from bot.core.errors import (
    ChannelNameClash, FoldRefused, OldTargetNotDeleted, PriorityRefused,
    SheetRefreshError,
)
from bot.core.sheet_tables import (
    EVIDENCE_TABLE_NAME, MATCHING_FEEDERS_TABLE_NAME, MATCHING_METAS_TABLE_NAME,
    AmbiguousTables, contribution_table_name, given_answers_table_name, given_minis_table_name, select_table,
)
from bot.utils import config, urls
from bot.core.discord_channels import (
    bottom_position, clean_channel_name, clean_category_name, free_suffixed_name,
    get_or_create_channel,
    solve_divider_position, text_channel_named, MAX_CHANNELS_PER_GUILD, MAX_CATEGORIES,
    SOLVE_CATEGORY, SOLVE_DIVIDER,
)
from bot.core.reconcile import ReconcileReport, ReconcileAction  # noqa: F401
from bot.core.reconcile import PART_ALL, PART_DISCORD, PART_SHEETS, RECONCILE_PARTS
from bot.core.sheet_location import Link, additional_sheet_location, hunt_sheet_location, puzzle_location
from bot.core.target_glyph import GLYPHS, PRIMARY_MARKER, marked_name
from bot.core.target_extract import select_extract_puzzles
from bot.core import matching
from bot.core.priority import rank
from bot.core.refusals import evidence_target_refusal

logger = logging.getLogger(__name__)

# How long a channel rename may hold its caller before it is handed to the
# background (see PuzzleService.safe_rename).
RENAME_WAIT_SECONDS = 5


# Re-entrancy depth for board-push dedupe. A contextvar (not an instance attr) so
# concurrent operations in separate asyncio tasks each get an independent count.
_board_push_depth = contextvars.ContextVar("_board_push_depth", default=0)
# What the outermost operation's board push says about a puzzle that entered
# solved inside it (notifier.solved_note), or None. A contextvar for the same
# reason.
_board_push_solved: "contextvars.ContextVar[dict | None]" = contextvars.ContextVar(
    "_board_push_solved", default=None)


# Channel slots below the guild limit that automatic per-puzzle voice leaves free.
AUTO_VOICE_HEADROOM = 25


# Re-entrancy depth for the Meta Matching refresh, and the hunts the current
# outermost operation has asked to refresh. Contextvars for the same reason as
# _board_push_depth.
_matching_depth = contextvars.ContextVar("_matching_depth", default=0)
_matching_pending: "contextvars.ContextVar[list | None]" = contextvars.ContextVar(
    "_matching_pending", default=None)


def refreshes_matching(hunt: "str | Callable[[dict[str, Any]], Any]" = "hunt", when=None):
    """Decorator: schedule one coalesced ``refresh_matching_tab_safe`` after a
    PuzzleService mutation that can change the Meta Matching tab. This is the
    one place the refresh is triggered; edges (cog, web routes) fire nothing.

    A call counts as applied when it returns, or raises ``SheetRefreshError`` or
    a raw ``HttpError`` (the write is committed, only a sheet is stale). Any other
    exception (a refusal, a rollback) requests nothing.

    Nested decorated calls collapse: each applied call records its hunt, and
    the outermost one schedules one refresh per hunt when it exits, even if it
    then raises (what its inner calls committed stays committed). So e.g.
    ``add_partial`` -> ``_enter_solved`` or ``tag_edge_only`` -> ``untag_from`` +
    ``tag_with_edge`` schedules one refresh, not two.

    ``hunt`` is as for :func:`pushes_board`. ``when`` is an optional predicate
    on the bound arguments (not the result): the call only requests a refresh
    when it is truthy (e.g. a mini's rename or delete: minis are never on the tab).
    """
    def decorator(fn):
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        async def wrapper(*args, **kwargs):
            outermost = _matching_depth.get() == 0
            depth_token = _matching_depth.set(_matching_depth.get() + 1)
            pending_token = _matching_pending.set([]) if outermost else None
            pending = _matching_pending.get()
            applied = False
            try:
                result = await fn(*args, **kwargs)
                applied = True
                return result
            except (SheetRefreshError, HttpError):
                applied = True
                raise
            finally:
                _matching_depth.reset(depth_token)
                if applied and pending is not None:
                    bound = sig.bind(*args, **kwargs)
                    bound.apply_defaults()
                    if when is None or when(bound.arguments):
                        pending.append((bound.arguments["self"], hunt, bound.arguments))
                if pending_token is not None:
                    _matching_pending.reset(pending_token)
                    _schedule_matching_refreshes(pending or [])

        setattr(wrapper, "_refreshes_matching", True)  # read by the trigger tests
        return wrapper

    return decorator


def _schedule_matching_refreshes(pending: list) -> None:
    """Schedule one refresh per hunt among the recorded requests. A request whose
    seam has the hunt as a parameter is used as is; the callable resolvers (a
    puzzle's hunt_id lookup) are only consulted when no request had one, which
    spares a nested seam its own hunt query."""
    direct = [(svc, args.get(spec)) for svc, spec, args in pending if not callable(spec)]
    found = [(svc, h) for svc, h in direct if h is not None]
    if not found:
        for svc, spec, args in pending:
            if not callable(spec):
                continue
            try:
                h = spec(args)
            except Exception:  # noqa: BLE001 -- must not mask the seam's own outcome
                logger.exception("Meta Matching refresh: could not resolve the hunt")
                continue
            if h is not None:
                found.append((svc, h))
    seen = set()
    for svc, h in found:
        if h.id in seen:
            continue
        seen.add(h.id)
        asyncio.create_task(svc.refresh_matching_tab_safe(h))


def _not_a_mini(args) -> bool:
    """Minis are never on the Meta Matching tab (matching.feeders_rows)."""
    return args["puzzle"].mini_of is None


def pushes_board(hunt: "str | Callable[[dict[str, Any]], Any]" = "hunt", when=None,
                 matching: "bool | Callable[[dict[str, Any]], Any]" = False):
    """Decorator: emit a single ``notifier.board_changed`` after a PuzzleService
    mutation, instead of every method calling the notifier by hand.

    The board push fires when the wrapped coroutine returns normally OR raises
    ``SheetRefreshError`` — that error means the mutation *was* applied and only a
    downstream meta sheet went stale, so the dashboard must still refresh. Any
    other exception (validation error, rollback) propagates without a push.

    ``hunt`` names the parameter holding the HuntData (default ``"hunt"``), or is a
    callable ``(bound_args: dict) -> HuntData`` for methods that derive the hunt
    from a puzzle/group's ``hunt_id``. ``when`` is an optional predicate on the
    return value — when supplied, the push only fires if it is truthy (e.g.
    ``erase_note`` skips the push on a no-op index).

    A re-entrancy guard collapses nested decorated calls to one push (the
    outermost), so e.g. ``create_tag_group`` → ``create_puzzle`` emits one event.

    ``matching`` marks a mutation that can change the Meta Matching tab: it
    also wraps the method in :func:`refreshes_matching` (same ``hunt``). True,
    or a predicate on the bound arguments for a seam that only sometimes
    changes the tab.
    """
    def decorator(fn):
        if matching:
            fn = refreshes_matching(hunt, when=matching if callable(matching) else None)(fn)
        sig = inspect.signature(fn)

        @functools.wraps(fn)
        async def wrapper(*args, **kwargs):
            outermost = _board_push_depth.get() == 0
            token = _board_push_depth.set(_board_push_depth.get() + 1)
            # A puzzle entering solved inside this call leaves a note here
            # (_choose_solve_line); the outermost call's push carries it.
            note_token = _board_push_solved.set(None) if outermost else None
            sheet_error = None
            try:
                result = await fn(*args, **kwargs)
            except SheetRefreshError as exc:
                # Mutation applied; sheet(s) stale — push, then re-raise below.
                result, sheet_error = None, exc
            finally:
                depth = _board_push_depth.get()
                _board_push_depth.reset(token)
                solved = _board_push_solved.get()
                if note_token is not None:
                    _board_push_solved.reset(note_token)
            if depth == 1 and (when is None or when(result)):
                bound = sig.bind(*args, **kwargs)
                bound.apply_defaults()
                self = bound.arguments["self"]
                target = hunt(bound.arguments) if callable(hunt) else bound.arguments.get(hunt)
                if solved is None:
                    await self.notifier.board_changed(target)
                else:
                    await self.notifier.board_changed(target, solved=solved)
            if sheet_error is not None:
                raise sheet_error
            return result

        setattr(wrapper, "_pushes_board", True)  # read via getattr by the board-push tests
        return wrapper

    return decorator


def _sync_sheet_files(hunt) -> None:
    """Make sheet_files match *hunt*'s spreadsheets (SheetFilesDb.sync_hunt): the
    hunt's own, its solved one and each puzzle's own file. Called after anything
    that makes or removes one. Never raises: the table is derived, the action
    that triggered this is already applied, and the start-up pass
    (sync_all_sheet_files) puts a missed sync right."""
    hunt_id = getattr(hunt, "id", None)
    if not hunt_id:
        return
    try:
        SheetFilesDb.sync_hunt(hunt_id)
    except Exception:
        logger.exception("sheet_files: could not sync hunt %s", hunt_id)


def syncs_sheet_files(hunt: str = "hunt"):
    """Decorator for a PuzzleService coroutine that can make or remove one of a
    hunt's spreadsheets: afterwards, bring sheet_files back in step
    (_sync_sheet_files) for the HuntData in the parameter named *hunt*.

    As @pushes_board: it runs when the method returns normally OR raises
    SheetRefreshError (the change was applied, only a sheet refresh failed), and
    not after any other exception."""
    def decorator(fn):
        sig = inspect.signature(fn)
        if hunt not in sig.parameters:
            # It would never sync, silently, with the marker still set.
            raise TypeError(f"@syncs_sheet_files: {fn.__name__} has no {hunt!r} parameter")

        @functools.wraps(fn)
        async def wrapper(*args, **kwargs):
            try:
                result = await fn(*args, **kwargs)
            except SheetRefreshError:
                _sync_sheet_files(sig.bind(*args, **kwargs).arguments.get(hunt))
                raise
            _sync_sheet_files(sig.bind(*args, **kwargs).arguments.get(hunt))
            return result
        wrapper.__syncs_sheet_files__ = True  # type: ignore[attr-defined]
        return wrapper
    return decorator


def evidence_image_url(item) -> str:
    """The dashboard media URL of an evidence item's image, or "" when it has no
    image or no web_frontend_url is configured."""
    media_id = getattr(item, "media_id", None)
    base = (config.web_frontend_url or "").rstrip("/")
    if not media_id or not base:
        return ""
    return f"{base}/api/media/{media_id}"


def evidence_cell_content(item) -> str:
    """Text for one evidence datum in a rendered sheet cell.

    Where the item has an image, the dashboard media URL is appended as PLAIN
    TEXT, not =HYPERLINK(...): the roll-up writer uses valueInputOption="RAW"
    on purpose (puzzles_gsheet._values_update) so a solved answer like "=A1" is
    stored literally instead of becoming a live formula that resolves to #REF
    once the puzzle moves to the solved sheet. A formula written under RAW is
    shown verbatim, so it would be noise rather than a link.
    """
    note = item.note or ""
    media_id = getattr(item, "media_id", None)
    if not media_id:
        return note
    url = evidence_image_url(item)
    if not url:
        return note or "[image]"
    return f"{note}\n{url}" if note else url


def evidence_source_label(item, sheet_names, region_names=None) -> str:
    """Display name for an evidence item's source in a rendered table.

    Empty for puzzle-sourced items — contribution_rows uses the member puzzle's
    own name for those — and empty for items with no source at all, which fall
    back to an em dash there. A hunt-level working sheet renders as its name, and
    a canvas region as its label (falling back to its canvas's name).

    `sheet_names` and `region_names` are {id: name} maps resolved once for the
    whole batch; looking each one up here would be an N+1 across a rendered table.
    """
    region_id = getattr(item, "source_region_id", None)
    if region_id:
        # The DAO's join already applies the label-else-canvas-name fallback, so
        # that rule lives in one place rather than being repeated here.
        return (region_names or {}).get(region_id) or f"Region {region_id}"
    sheet_id = getattr(item, "source_sheet_id", None)
    if not sheet_id:
        return ""
    # ON DELETE SET NULL means a missing sheet should be impossible, but a row
    # read in the gap would otherwise render a blank Source cell.
    return sheet_names.get(sheet_id) or f"Sheet {sheet_id}"


def resolve_sheet_names(sheet_ids):
    """Return a {sheet_id: name} map for hunt-level working sheets, in one query."""
    ids = {i for i in sheet_ids if i}
    if not ids:
        return {}
    return SheetsJsonDb.get_names_by_ids(ids)


def resolve_region_names(region_ids):
    """Return a {region_id: label-or-canvas-name} map for canvas regions, in one
    query. Mirrors resolve_sheet_names; the label fallback lives in the DAO."""
    ids = {i for i in region_ids if i}
    if not ids:
        return {}
    return CanvasRegionJsonDb.get_names_by_ids(ids)


def resolve_puzzle_names(puzzle_ids):
    """Return a {puzzle_id: name} map with a 'Puzzle {id}' fallback for unknown ids.

    Does a single batched query for all ids (get_by_attr per id was N+1).
    """
    found = PuzzleJsonDb.get_names_by_ids(puzzle_ids)
    return {pid: found.get(pid, f"Puzzle {pid}") for pid in puzzle_ids}


# Dict order is the order types are offered as options (Metapuzzle, Group,
# Capstone, Runaround; the "Round" alias comes last -- see CREATE_META_TYPES).
TYPE_DEFAULTS = {
    "Metapuzzle": {"default_edge": "feeds",   "default_source_mode": "round"},
    "Group":      {"default_edge": "none",    "default_source_mode": "round"},
    "Capstone":   {"default_edge": "informs", "default_source_mode": "round"},
    "Runaround":  {"default_edge": "feeds",   "default_source_mode": "subtree"},
}

# Stored tag_group.type values.
GROUP_TYPES = tuple(TYPE_DEFAULTS)

# The stored types whose group has a target puzzle (everything but "Group").
TARGET_GROUP_TYPES = tuple(t for t in GROUP_TYPES if t != "Group")


class OldTargetDeletion(NamedTuple):
    """What deleting a group's old target, as the user chose, did to it
    (make_group_target's old_target="delete", convert_to_type's on_target="delete").
    *note* is the user-facing sentence both edges show."""
    deleted: bool
    note: str


def _old_target_deletion(name, outcome):
    """The OldTargetDeletion for *outcome*: "deleted", "channel_failed" (the
    record went but its Discord channel delete failed), "sheet_failed" (its
    sheet delete failed, so the record was kept) or "failed" (anything else,
    at an unknown step). A delete skips the old target's tab demote, glyph and
    pin refresh, so a survivor still looks like a target: the notes say so."""
    if outcome == "deleted":
        return OldTargetDeletion(True, f"{name} was deleted.")
    if outcome == "channel_failed":
        return OldTargetDeletion(True, (
            f"{name} was deleted, but its Discord channel could not be — "
            "delete the channel by hand."))
    if outcome == "sheet_failed":
        return OldTargetDeletion(False, (
            f"{name} could not be deleted (its sheet delete failed). It has left the "
            "group, but its sheet tab, channel name and pinned message still show it "
            "as a target — run `!delete_puzzle` in its channel to retry."))
    return OldTargetDeletion(False, (
        f"{name} could not be fully deleted. If its channel is still there, "
        "run `!delete_puzzle` in it to retry; until then its sheet tab, channel "
        "name and pinned message may still show it as a target."))

# Create-time input labels mapped to stored types.
GROUP_TYPE_INPUT_ALIASES = {"Round": "Metapuzzle"}

# Ordered create-time type labels offered by the create-meta UI — the single
# source of truth for the dashboard dropdown (exposed via the hunt-detail API).
# Derived, not hand-listed: the stored GROUP_TYPES, then input aliases (e.g.
# "Round") last, so a new type or alias surfaces in the dropdown automatically.
CREATE_META_TYPES = GROUP_TYPES + tuple(GROUP_TYPE_INPUT_ALIASES)

# The source_mode a freshly created group has before anything overrides it --
# the column default. Only a type whose TYPE_DEFAULTS entry differs from this
# needs a post-create set_source_mode call.
GROUP_DEFAULT_SOURCE_MODE = "round"

# Create-time target-puzzle naming, keyed on the INPUT LABEL rather than the
# stored type. "Round" and "Metapuzzle" both store as "Metapuzzle" but name
# their target differently, so TYPE_DEFAULTS -- keyed by stored type -- cannot
# express this. That is why the review's "key it off TYPE_DEFAULTS" does not
# work as stated (M30).
CREATE_META_NAME_SUFFIX = {"Round": " - meta"}


def meta_puzzle_name_for(input_label, name):
    """Name for the target puzzle of a group created as `input_label`.

    Returns False for a type that has no target puzzle, matching
    create_tag_group's `meta_puzzle_name` contract.
    """
    stored = GROUP_TYPE_INPUT_ALIASES.get(input_label, input_label)
    if stored == "Group":
        return False
    return name + CREATE_META_NAME_SUFFIX.get(input_label, "")


def default_source_mode_for(round_type):
    """The source_mode this stored type wants, or None if it wants the default."""
    mode = TYPE_DEFAULTS.get(round_type, {}).get("default_source_mode")
    return mode if mode and mode != GROUP_DEFAULT_SOURCE_MODE else None


def full_delete_puzzles(tag_group, members):
    """The members of *tag_group* that a full delete (``delete_round`` with
    keep_puzzles=False) removes: the group's own target, plus members tagged
    EXCLUSIVELY to this group that are not some group's target. A member also
    tagged to another group (a shared feeder) is kept, and so is another
    group's target (deleting it would orphan that group's target_puzzle_id).
    Minis are not members and are not counted here. The one rule both
    ``delete_round`` and the !delete_group prompt use."""
    return [
        p for p in members
        if p.id == tag_group.target_puzzle_id
        or (not p.is_target and set(p.tags) <= {tag_group.id})
    ]


def default_edge_for_group(group) -> str:
    """The edge a newly-added puzzle should get to maintain the group's status quo:
    a bare group with no target puzzle pools with 'none'; a group whose target is a
    capstone informs; any other fed meta (meta / metameta / runaround) feeds."""
    if not group.target_puzzle_id:
        return "none"
    return TYPE_DEFAULTS.get(group.type, {}).get("default_edge", "feeds")


def _feeds_targets_from(fed_group_ids, mini_of=None, self_id=None) -> list[PuzzleData]:
    """The target puzzles of `fed_group_ids` (groups fed over a feeds edge), plus
    the minimeta parent of a mini; ordered by name, de-duplicated, never the
    puzzle itself (`self_id`) and never a group with no target."""
    targets: dict[int, PuzzleData] = {}
    for gid in fed_group_ids:
        group = TagGroupJsonDb.get_by_attr(id=gid)
        if group is None or not group.target_puzzle_id or group.target_puzzle_id <= 0:
            continue
        if self_id is not None and group.target_puzzle_id == self_id:
            continue
        target = PuzzleJsonDb.get_by_attr(id=group.target_puzzle_id)
        if target is not None:
            targets[target.id] = target
    if mini_of:
        parent = PuzzleJsonDb.get_by_attr(id=mini_of)
        if parent is not None and parent.id != self_id:
            targets[parent.id] = parent
    return sorted(targets.values(), key=lambda t: ((t.name or "").casefold(), t.id))


def feeds_targets(puzzle) -> list[PuzzleData]:
    """The puzzles `puzzle` feeds -- the metas its header's Feeds line links to:
    each group it has a feeds edge to with a target (> 0, not itself), plus a
    mini's parent minimeta. Ordered by target name, de-duplicated."""
    fed = [gid for gid in puzzle.tags if puzzle.has_edge(gid, "feeds")]
    return _feeds_targets_from(fed, puzzle.mini_of, puzzle.id)


#: What is sent in place of a priority to go back to following.
FOLLOW = "follow"


def _known_priority(value: str) -> str:
    """*value* as it is stored, or FOLLOW; raises PriorityRefused on any other."""
    value = value.strip().lower()
    if value != FOLLOW and value not in PRIORITIES:
        raise PriorityRefused("bad_priority")
    return value


_GLYPH_CHARS = frozenset("".join(GLYPHS.values()) + PRIMARY_MARKER)
_CLASH_SUFFIX = re.compile(r"-(\d+)$")


def _kept_clash_suffix(stored, clean):
    """The ``-N`` clash suffix on *stored* (a puzzle's current channel name) when
    it is exactly [glyph prefix] + *clean* + ``-N``; else "". Clean names that
    end in digits ("level-1") are not mistaken for a suffix: the part before
    the ``-N`` must still be the clean name."""
    if not stored or not clean:
        return ""
    m = _CLASH_SUFFIX.search(stored)
    if m is None:
        return ""
    head = stored[:m.start()]
    if head == clean:
        return m.group(0)
    if head.endswith("-" + clean):
        prefix = head[:-len(clean) - 1]
        if prefix and all(ch in _GLYPH_CHARS for ch in prefix):
            return m.group(0)
    return ""


def _with_suffix(name, suffix):
    return name[:100 - len(suffix)] + suffix if suffix else name


class PuzzleService:
    def __init__(self, bot, notifier=None):
        self.bot = bot
        if notifier is None:
            from bot.core.notifier import NullNotifier
            notifier = NullNotifier()
        self.notifier = notifier

        # Deferred rename state (moved from Puzzles cog; see Phase 6).
        self._pending_renames: dict[int, str] = {}
        self._rename_tasks: set = set()
        # Per-hunt coalescing state for refresh_matching_tab_safe.
        self._matching_refresh: dict = {}
        # {file id: the name a group's spreadsheet has in Drive, as last seen or given}.
        self._group_file_names: dict = {}
        # Per-puzzle coalescing state for refresh_given_matching_safe, and the
        # scheduled tasks (held so they are not garbage-collected mid-run).
        self._given_matching_refresh: dict = {}
        self._given_matching_tasks: set = set()
        # The templates last read, and when to read them again (monotonic).
        self._templates: tuple[float, list] = (0.0, [])

    async def safe_rename(self, channel, name, ctx=None):
        """Rename a Discord channel without waiting out its rename limit.

        Discord allows two renames per channel per ten minutes. discord.py does
        not raise when that bucket is spent: it sleeps until it resets, which
        held a dashboard rename (and the puzzle's lock) for nearly ten minutes.
        So the edit gets RENAME_WAIT_SECONDS; past that it is cancelled (safe:
        it is waiting, not sending) and finished in the background with the
        latest requested name, coalescing any renames asked for meanwhile.
        Returns True when the name is applied now, False when it will follow.

        Moved from Puzzles cog (Phase 6). `ctx` may be None (web callers); no user-
        facing message is sent in that case."""
        delay = 0
        if channel.id not in self._pending_renames:
            try:
                await asyncio.wait_for(channel.edit(name=name), timeout=RENAME_WAIT_SECONDS)
                return True
            except asyncio.TimeoutError:
                pass
            except discord.RateLimited as exc:   # only with max_ratelimit_timeout set
                delay = exc.retry_after
        already_pending = channel.id in self._pending_renames
        self._pending_renames[channel.id] = name
        if ctx is not None:
            await ctx.send(
                "⏳ Discord is rate-limiting renames on this channel; I'll apply the "
                "new name as soon as it allows (this can take up to ten minutes)."
            )
        if not already_pending:
            task = asyncio.create_task(self._deferred_rename(channel, delay))
            self._rename_tasks.add(task)
            task.add_done_callback(self._rename_tasks.discard)
        return False

    def needs_rename(self, channel, name):
        """Whether renaming `channel` to `name` would change anything: compared
        with the name a queued rename is about to apply, else Discord's. A
        rename back to the name Discord still shows must replace the queued
        one, or the queued name lands later and disagrees with the database."""
        pending = self._pending_renames.get(channel.id)
        return (pending if pending is not None else getattr(channel, "name", None)) != name

    async def _deferred_rename(self, channel, delay):
        """Wait out the rename bucket, then apply the latest requested name,
        coalescing any further renames queued while we were waiting."""
        attempts = 0
        while attempts < 6:
            if delay:
                await asyncio.sleep(delay + 1)
            name = self._pending_renames.get(channel.id)
            if name is None:
                return
            attempts += 1
            try:
                await channel.edit(name=name)
            except discord.RateLimited as exc:
                delay = exc.retry_after
                continue
            except discord.HTTPException:
                logger.exception("Deferred rename of channel %s failed", channel.id)
                self._pending_renames.pop(channel.id, None)
                return
            # Applied. If a newer name was queued meanwhile, loop to apply it too.
            if self._pending_renames.get(channel.id) == name:
                self._pending_renames.pop(channel.id, None)
                return
            delay = 0
        logger.warning("Gave up deferred rename of channel %s after repeated rate limits", channel.id)
        self._pending_renames.pop(channel.id, None)

    async def _has_contribution_table(self, gsheet_cog, puzzle):
        """True when the bot's OWN contribution Table is on `puzzle`'s main tab,
        read from the spreadsheet that tab lives in (the location rule).

        The licence for demote_tab_to_puzzle, which deletes the tab's four
        leftmost columns. "Any native Table is present" is NOT that licence: a
        solver may add a table of their own to a tab the bot never promoted (a
        minimeta made but never rendered; a promote-in-place convert whose
        promote_tab_to_group failed after is_target was committed), and demoting
        then destroys columns A-D of their grid with no undo. Matching is by the
        name the bot gives its own Table — see bot/core/sheet_tables.py — and a
        Table a solver renamed is recognised by place and header and renamed
        back (GoogleSheets._find_own_table), so a rename does not leave the
        bot's columns on a tab that is no longer a target. Two Tables that both
        look like it are no licence.
        """
        page_id = puzzle.google_page_id
        spreadsheet = gsheet_cog.spreadsheet_of(puzzle)
        sheets = (await gsheet_cog.sheet_list(spreadsheet))["sheets"]
        for s in sheets:
            if s["properties"]["sheetId"] != int(page_id):
                continue
            if select_table(s.get("tables"), contribution_table_name(page_id)) is not None:
                return True
            if not s.get("tables"):
                continue
            try:
                if await gsheet_cog._find_own_table(s, page_id, spreadsheet, puzzle):
                    return True
            except AmbiguousTables:
                pass        # logged by the cog
        return False

    def _gsheet_cog(self, hunt):
        """Resolve the GoogleSheets cog and point it at this hunt's spreadsheets.
        Returns None if the cog isn't loaded (e.g. in tests)."""
        cog = self.bot.get_cog("GoogleSheets")
        if cog is not None and hunt is not None:
            cog.set_spreadsheet_id(hunt.google_sheet_id)
            cog.set_solved_sheet_id(hunt.solved_sheet_id)
        return cog

    @staticmethod
    def _own_file_kw(hunt, puzzle) -> dict:
        """{"hunt": hunt} when *puzzle*'s sheet is in a file of its own (or its
        parent's), else {}: the solve/unsolve placement dispatch passes the hunt
        (its Drive folders) to the cog only then, so the cog calls for a tab of
        the hunt's spreadsheet keep their exact shape. Decided by the puzzle's
        file, never the hunt's mode (sheet_location.in_own_file)."""
        if hunt is not None and sheet_location.in_own_file(hunt, puzzle):
            return {"hunt": hunt}
        return {}

    def group_meta_kind(self, group) -> "matching.MetaKind | None":
        """matching.meta_kind for *group*, read from its members: what the board
        calls its target, or None when it has no target."""
        return matching.meta_kind(group, PuzzleJsonDb.get_all_from_tag_group(group.id))

    def _target_kind(self, hunt, puzzle, group=None):
        """Glyph kind for *puzzle* as a target ('runaround'/'metameta'/'meta'/
        'capstone'), or None if not a target: the board's derived kind
        (matching.group_kind), never the stored type alone. *group* may be
        supplied by the create path where target_puzzle_id isn't committed yet."""
        if group is None:
            if not getattr(puzzle, "is_target", False):
                return None
            group = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
            if group is None:
                return None
        return matching.group_kind(group, PuzzleJsonDb.get_all_from_tag_group(group.id))

    def desired_channel_name(self, guild, hunt, puzzle, group=None):
        """Canonical Discord channel name: ⭐ (if this is a category's OWN target) +
        kind glyph + clean name; bare clean name for a feeder. A ``-N`` clash
        suffix already on the puzzle's stored channel_name is kept (see
        _kept_clash_suffix), so glyph refreshes and reconcile never strip it."""
        kind = self._target_kind(hunt, puzzle, group=group)
        clean = clean_channel_name(puzzle.name)
        suffix = _kept_clash_suffix(getattr(puzzle, "channel_name", None), clean)
        if kind is None:
            return _with_suffix(clean, suffix)
        owning = group if group is not None else TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
        is_primary = owning is not None and category_layout.primary_category(guild, owning) is not None
        return _with_suffix(marked_name(kind, clean, is_primary), suffix)

    async def _refresh_channel_glyph(self, guild, hunt, puzzle):
        """Rename *puzzle*'s channel to its desired glyphed name if it differs."""
        if guild is None or not getattr(puzzle, "channel_id", 0):
            return
        channel = guild.get_channel_or_thread(puzzle.channel_id)
        if channel is None:
            return
        want = self.desired_channel_name(guild, hunt, puzzle)
        if self.needs_rename(channel, want):
            await self.safe_rename(channel, want)

    async def backfill_glyphs(self, guild, hunt):
        """Rename every target channel in *hunt* to its desired glyphed name.
        Idempotent; returns the count of channels actually renamed."""
        renamed = 0
        for group in TagGroupJsonDb.get_all(hunt_id=hunt.id):
            if not group.target_puzzle_id:
                continue
            puzzle = PuzzleJsonDb.get_by_attr(id=group.target_puzzle_id)
            if puzzle is None or not getattr(puzzle, "channel_id", 0):
                continue
            channel = guild.get_channel_or_thread(puzzle.channel_id)
            if channel is None:
                continue
            want = self.desired_channel_name(guild, hunt, puzzle, group=group)
            if self.needs_rename(channel, want):
                try:
                    await self.safe_rename(channel, want)
                    renamed += 1
                except Exception:
                    logger.warning(
                        "backfill_glyphs: failed to rename channel %s for puzzle %s",
                        puzzle.channel_id, puzzle.id, exc_info=True)
        return renamed

    # --- !reconcile ---

    def _home_category_for_puzzle(self, guild, puzzle):
        """Discord category the puzzle's single channel belongs in = tags[0]'s group.
        Returns (category_or_None, home_group_or_None).

        Named for its argument because category_layout._home_category answers a
        different question (a GROUP's category, returned bare rather than as a
        tuple) and this file calls both, four lines apart.
        """
        if not puzzle.tags:
            return None, None
        home_group = TagGroupJsonDb.get_by_attr(id=puzzle.tags[0])
        if home_group is None or not home_group.category_id:
            return None, home_group
        # Delegate rather than re-derive: for an in-place-converted / channel-mode
        # group, category_id names a CHANNEL, and a bare guild.categories lookup
        # returns None -- after which _reconcile_channel recreates the puzzle's
        # channel at guild ROOT, outside the hunt's role-gating overwrites (M3).
        # category_layout._home_category has carried that fallback all along, and
        # this service already calls it in three other places.
        return category_layout._home_category(guild, home_group), home_group

    async def _reconcile_channel(self, guild, hunt, puzzle, report, *, apply, hunt_category_ids=(),
                                 reserved_channel_ids=frozenset(), placements=None,
                                 relinked=None):
        """Make the puzzle's Discord channel match the DB. Returns the list of
        actions taken/needed. Resolution order: keep+fix existing > relink named >
        create. Welcome is reposted ONLY when a brand-new channel is created.

        ``hunt_category_ids`` scopes step 2's relink search to this hunt's own
        round/group categories, so a same-named channel belonging to a different
        hunt (or a different puzzle) in the same guild can't be hijacked.
        ``reserved_channel_ids`` (channels already in use: other puzzles', the
        hunt's general channel, group chat channels) are never relinked, and a
        recreate never lands on one of them by name — it takes a ``-N`` name.

        ``placements`` (a dict, from a whole-hunt reconcile): a channel that
        has to be put in its category, or on the other side of the solved
        line, is NOT moved here. It is recorded as {category id: (category,
        [(channel, solved)])} and the caller places each category's channels
        in one request (_apply_channel_placements). A loop of single moves
        scatters them: see category_layout.apply_category_order.

        ``relinked`` (a set) collects the channels step 2 gives to a puzzle,
        report-only runs included: they are spoken for, so the group chat step
        does not count them as belonging to nothing."""
        async def place(channel) -> bool:
            if category is None:
                return False
            if placements is not None:
                placements.setdefault(category.id, (category, []))[1].append(
                    (channel, bool(puzzle.solved)))
                return True
            return await self._place_channel_in_category(category, channel, bool(puzzle.solved))

        # Mini-puzzles live as threads inside their minimeta's channel (see
        # create_mini) and carry no tag but the hidden `subpuzzle` one. Reconcile has no
        # thread-creation path, so a mini here would be wrongly promoted to a
        # standalone text channel — skip channel reconciliation for them.
        if puzzle.mini_of is not None:
            return []
        actions = []
        category, home_group = self._home_category_for_puzzle(guild, puzzle)
        want_name = self.desired_channel_name(guild, hunt, puzzle)

        # 1. Stored id resolves to a live channel: fix category, solved-line and
        # name drift. Placing always passes a position: with category= alone
        # Discord keeps the channel's old position number, which can land it on
        # either side of the solved line.
        live = guild.get_channel(puzzle.channel_id) if puzzle.channel_id else None
        if live is not None:
            if category is not None:
                kind, detail = None, ""
                if getattr(live, "category", None) is not category:
                    kind, detail = "channel_move", f"-> category {category.id}"
                elif self._wrong_side_of_solve_divider(category, live, puzzle.solved):
                    kind = "channel_reorder"
                    detail = "-> below the solved line" if puzzle.solved else "-> above the solved line"
                if kind is not None:
                    actions.append(ReconcileAction(kind, puzzle.name, detail))
                    if apply and not await place(live):
                        raise RuntimeError(f"could not place channel {live.id}")
            if live.name != want_name:
                actions.append(ReconcileAction("channel_rename", puzzle.name,
                                               f"{live.name} -> {want_name}"))
                if apply:
                    await live.edit(name=want_name)
            return actions

        # 2. A channel with the right name already exists in one of this hunt's
        # own categories: relink + move. Scoped to hunt_category_ids so a
        # same-named channel in another hunt/round can't be adopted.
        existing = discord.utils.get(
            (c for c in guild.channels
             if getattr(c.category, "id", None) in hunt_category_ids
             and c.id not in reserved_channel_ids),
            name=want_name,
        )
        if existing is not None:
            actions.append(ReconcileAction("channel_relink", puzzle.name,
                                           f"-> #{existing.id}"))
            if relinked is not None:
                relinked.add(existing.id)
            if apply:
                if category is not None and (
                        getattr(existing, "category", None) is not category
                        or self._wrong_side_of_solve_divider(category, existing, puzzle.solved)):
                    if not await place(existing):
                        raise RuntimeError(f"could not place channel {existing.id}")
                puzzle.channel_id = existing.id
                puzzle.channel_name = existing.name
                puzzle.channel_mention = existing.mention
                PuzzleJsonDb.commit(puzzle)
            return actions

        # 3. Nothing found: create + welcome.
        if text_channel_named(category, want_name) is not None:
            # The name is taken by a channel in use (step 2 skipped it): a fresh
            # channel must not be resolved to it by name — take a -N name.
            want_name = free_suffixed_name(category, want_name)
        actions.append(ReconcileAction("channel_create", puzzle.name, "no channel found"))
        if apply:
            text_channel, created = await get_or_create_channel(
                guild=guild, category=category, channel_name=want_name, channel_type="text",
            )
            if created and category is not None:
                if placements is not None:
                    await place(text_channel)
                else:
                    async with category_layout.layout_lock:
                        # With no solved line it is at the end already.
                        if solve_divider_position(category) is not False:
                            await category_layout.place_channel(
                                guild, category, text_channel, category_layout.ABOVE_LINE,
                                reason="reconcile")
            puzzle.channel_id = text_channel.id
            puzzle.channel_name = text_channel.name
            puzzle.channel_mention = text_channel.mention
            PuzzleJsonDb.commit(puzzle)
            if created and self.notifier is not None:
                await self.notifier.welcome(
                    guild, hunt, tag_group=home_group, puzzle=puzzle, channel=text_channel,
                )
        return actions

    @staticmethod
    async def _apply_channel_placements(guild, placements, report, tops=None) -> None:
        """Put the channels a reconcile found out of place into their
        categories: ONE bulk update per category, computed once from the
        channels as they are before anything moves. Unsolved ones go just
        above the solved line, solved ones to the end; a category with no line
        takes them all at the end. Everything else in the category keeps its
        order.

        Not a loop of channel.edit(position=...): each of those makes
        discord.py renumber every text channel in the server from its cache,
        which has not caught up with the move before, so with several channels
        to place they landed on either side of the line at random (user,
        2026-12-25; the same fault tidy_category had on 2026-11-23). One
        category failing is recorded and the rest are still placed.

        *tops* ({category id: [channel]}): the chats the run has just put on
        top of their categories. The cache may not show that yet, so each is
        named as the top of its own category and left out of every other."""
        tops = tops or {}
        placed_tops = {ch.id for chats in tops.values() for ch in chats}
        for category, items in (placements or {}).values():
            try:
                await PuzzleService._place_channels_together(
                    guild, category, items, reason="reconcile",
                    top=tops.get(category.id, []), away=placed_tops)
            except Exception as error:  # noqa: BLE001
                logger.exception("reconcile: could not place the channels of category %s",
                                 getattr(category, "id", "?"))
                report.add_failure(
                    f"channels of {getattr(category, 'name', None) or 'a category'}", error)

    @staticmethod
    async def _place_channels_together(guild, category, items, *, reason, top=(),
                                       away: "set | frozenset" = frozenset()) -> None:
        """Put *items* ([(channel, solved)]) into *category* in ONE bulk update
        (category_layout.apply_category_order): unsolved ones just above the
        solved line, solved ones at the end, all at the end when there is no
        line; every other channel of the category keeps its order. Computed
        once, from the channels as they are before anything moves. Raises when
        a request fails; the channels of the requests before it have moved.
        *top* goes above everything, wherever the cache shows it; *away* are
        channels the cache may still show here that have gone to another."""
        if not items:
            return
        async with category_layout.layout_lock:
            placed = {ch.id for ch, _ in items} | {ch.id for ch in top} | set(away)
            staying = sorted((ch for ch in category.text_channels if ch.id not in placed),
                             key=category_layout._sibling_order)
            unsolved = [ch for ch, solved in items if not solved]
            solved = [ch for ch, solved in items if solved]
            line = next((i for i, ch in enumerate(staying) if ch.name == SOLVE_DIVIDER), None)
            if line is None:
                ordered = staying + unsolved + solved
            else:
                ordered = staying[:line] + unsolved + staying[line:] + solved
            await category_layout.apply_category_order(
                guild, category, list(top) + ordered, reason=reason)

    # How long to wait for channels just moved by a bulk update to show in the
    # guild cache under their new category (the CHANNEL_UPDATE events normally
    # arrive within milliseconds).
    _MOVE_WAIT_TRIES = 30
    _MOVE_WAIT_DELAY = 0.1

    @classmethod
    async def _wait_until_in_category(cls, category, channels) -> None:
        """Wait, briefly, until the cache shows every one of *channels* in
        *category*. Returns either way: the caller then reads the cache, and
        treats a channel it still shows elsewhere as not moved."""
        for _ in range(cls._MOVE_WAIT_TRIES):
            if all(getattr(ch, "category_id", None) == category.id for ch in channels):
                return
            await asyncio.sleep(cls._MOVE_WAIT_DELAY)

    @classmethod
    async def _wait_until_left(cls, channel, category_id) -> None:
        """Wait, briefly, until the cache shows *channel* out of the category
        it was in (*category_id*). Returns either way."""
        if category_id is None:
            return
        for _ in range(cls._MOVE_WAIT_TRIES):
            if getattr(channel, "category_id", None) != category_id:
                return
            await asyncio.sleep(cls._MOVE_WAIT_DELAY)

    @staticmethod
    def _wrong_side_of_solve_divider(category, channel, solved):
        """True when *channel* sits on the wrong side of *category*'s solved line:
        an unsolved channel below it or a solved one above. False with no line."""
        divider = solve_divider_position(category)
        if divider is False or getattr(channel, "name", None) == SOLVE_DIVIDER:
            return False
        return channel.position < divider if solved else channel.position > divider

    async def _fetch_present_tab_ids(self, hunt):
        """Fetch each of the hunt's spreadsheets' tab ids ONCE, for _reconcile_tabs
        to use as an O(1) membership test across an entire reconcile() run instead
        of one full spreadsheets().get per puzzle (M12). Keyed by spreadsheet id,
        because a puzzle's tab lives on either the main spreadsheet or the
        archive/solved spreadsheet (puzzle.on_solved_sheet). Returns None when
        there is no GoogleSheets cog.

        Staleness within the run is fine: recreating puzzle A's missing tab does
        not change whether puzzle B's distinct page id was present in the
        snapshot -- each puzzle is judged only against its own id. Do NOT refresh
        the snapshot mid-loop. Raises on a fetch failure; the caller decides how
        to degrade.
        """
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            return None
        present_ids = {}
        main_id = gsheet_cog.get_spreadsheet_id()
        sheets = (await gsheet_cog.sheet_list(main_id))["sheets"]
        present_ids[main_id] = frozenset(
            str(s["properties"]["sheetId"]) for s in sheets)
        solved_id = gsheet_cog.get_solved_sheet_id()
        if solved_id:
            sheets = (await gsheet_cog.sheet_list(solved_id))["sheets"]
            present_ids[solved_id] = frozenset(
                str(s["properties"]["sheetId"]) for s in sheets)
        return present_ids

    async def _reconcile_tabs(self, hunt, puzzle, *, apply, present_ids=None):
        """Ensure the puzzle's Sheets tab(s) exist. Recreate a missing tab and write
        the fresh sheetId back to the DB. No-op without a GoogleSheets cog.

        present_ids, when given, is the {spreadsheet_id: frozenset(str(page_id))}
        snapshot from _fetch_present_tab_ids -- a set-membership test replacing
        the per-call get_page_name_by_id scan (M12). Leave it None (the default)
        to keep the original per-puzzle lookup, e.g. for a caller reconciling a
        single puzzle outside of a full reconcile() run.
        """
        actions = []
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            return actions
        spreadsheet = gsheet_cog.spreadsheet_of(puzzle)

        async def _tab_present(page_id):
            if not page_id:
                return False
            if present_ids is not None:
                return str(page_id) in present_ids.get(spreadsheet, frozenset())
            return await gsheet_cog.get_page_name_by_id(page_id, spreadsheet) is not None

        if not await _tab_present(puzzle.google_page_id):
            actions.append(ReconcileAction("tab_create", puzzle.name, "main tab missing"))
            if apply:
                existing = PuzzleJsonDb.get_all_from_hunt(hunt.id)
                minimeta = next((p for p in existing if puzzle.mini_of
                                 and p.id == puzzle.mini_of), None)
                if minimeta is not None and sheet_location.in_own_file(hunt, minimeta):
                    # A mini's tab in its minimeta's file: the creation rule.
                    insert_idx = await gsheet_cog.mini_insert_index(
                        minimeta, [p for p in existing if p.id != puzzle.id
                                   and p.mini_of == minimeta.id])
                elif sheet_location.in_group_file(puzzle):
                    # A group's file: before the solved puzzles' tabs (None: the end).
                    insert_idx = await self._group_file_open_index(
                        gsheet_cog, hunt, puzzle.google_sheet_id)
                elif puzzle.google_sheet_id:
                    insert_idx = 0   # its own file: the puzzle's tab comes first
                else:
                    insert_idx = await gsheet_cog.compute_insert_index(
                        getattr(puzzle, 'is_target', False), existing,
                        spreadsheet_id=spreadsheet)
                await gsheet_cog.add_new_puzzle_sheet(puzzle, insert_idx)
                await gsheet_cog.update_puzzle_info(puzzle)
                PuzzleJsonDb.commit(puzzle)
        return actions

    @staticmethod
    def _expected_folder(hunt, puzzle):
        """Files mode: the folder a puzzle's own file belongs in -- Solved when
        the puzzle is solved and the hunt has a Solved folder, else the hunt
        folder (where a solve leaves it when there is no Solved folder)."""
        if puzzle.solved and hunt.solved_folder_id:
            return hunt.solved_folder_id
        return hunt.drive_folder_id

    async def _folder_snapshot(self, hunt, puzzles, report):
        """Files mode's one pass of reads for reconcile(): each of the hunt's two
        folders listed once (an empty folder id is never listed -- Drive would
        read it as the service account's root), then one read of each
        minimeta's file that holds minis, for the mini tabs (and the minimeta's
        own tab). No other puzzle's file is read: its file being in the right
        folder under the right name is the check.

        Returns {"found": {file_id: (name, folder_id)}, "present":
        {spreadsheet_id: frozenset(str(page_id))}, "missing": {puzzle ids whose
        file is absent}}, or None (with a failure recorded) when the folders
        cannot be listed -- a failed listing must not read as every file
        missing. Also records the stray files: anything in the folders that is
        neither a puzzle's file, the reference spreadsheet nor the Solved
        folder."""
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            return None
        if not hunt.drive_folder_id:
            report.add_failure("Drive folders", RuntimeError(
                "files hunt has no Drive folder; file checks skipped"))
            return None
        found = {}
        try:
            for folder in (hunt.drive_folder_id, hunt.solved_folder_id):
                if not folder:
                    continue
                for item in await gsheet_cog.list_folder(folder):
                    found.setdefault(item["id"], (item.get("name", ""), folder))
        except Exception as error:  # noqa: BLE001
            logger.exception("reconcile: could not list the hunt's Drive folders")
            report.add_failure("Drive folders", error)
            return None

        known = {p.google_sheet_id for p in puzzles if p.google_sheet_id}
        # The solved spreadsheet too: a tabs hunt switched to files keeps it,
        # inside the hunt's folder.
        known.update({hunt.google_sheet_id, hunt.solved_folder_id,
                      getattr(hunt, "solved_sheet_id", None)})
        # A group's file is the hunt's even while no puzzle's row names it.
        try:
            known.update(r["spreadsheet_id"] for r in SheetFilesDb.group_files(hunt.id) or [])
        except Exception:  # noqa: BLE001
            logger.exception("reconcile: could not read the hunt's group files")
        # A file a puzzle moved out of inside the last hour holds its stub until
        # the worker deletes it (sheet engine stage 3): expected, not stray.
        try:
            known.update(self._pending_stub_places(hunt)[0])
        except Exception:  # noqa: BLE001
            logger.exception("reconcile: could not read the hunt's pending stubs")
        for file_id, (name, _folder) in found.items():
            if file_id not in known:
                report.add_stray_file(file_id, name)

        missing = set()
        elsewhere = {}   # {puzzle id: Drive metadata} -- alive, in neither folder
        unknown = set()  # lookup failed: no action on these, never a create
        for p in puzzles:
            # A puzzle in a group's file has no file of its own to look up:
            # _reconcile_group_file checks the file once, for all of them.
            if p.mini_of or p.google_sheet_id in found or sheet_location.in_group_file(p):
                continue
            if not p.google_sheet_id:
                missing.add(p.id)
                continue
            # In neither listing is not the same as gone: it may sit in a hand-made
            # subfolder, or have moved between the two listings (reconcile takes no
            # lock). Only a 404 or a trashed file is gone; a blank copy of a live
            # file would orphan its content.
            try:
                meta = await gsheet_cog.get_file(p.google_sheet_id)
            except Exception as error:  # noqa: BLE001
                logger.exception("reconcile: could not look up %s's file", p.name)
                report.add_failure(f"file lookup ({p.name})", error)
                unknown.add(p.id)
                continue
            if meta is None or meta.get("trashed"):
                missing.add(p.id)
            else:
                elsewhere[p.id] = meta
        present = {}
        parents = {p.mini_of for p in puzzles if p.mini_of}
        for minimeta in puzzles:
            if minimeta.id not in parents or minimeta.id in missing \
                    or minimeta.id in unknown:
                continue
            try:
                sheets = (await gsheet_cog.sheet_list(minimeta.google_sheet_id))["sheets"]
            except Exception as error:  # noqa: BLE001
                logger.exception("reconcile: could not read %s's file", minimeta.name)
                report.add_failure(f"mini tabs ({minimeta.name})", error)
                continue
            present[minimeta.google_sheet_id] = frozenset(
                str(s["properties"]["sheetId"]) for s in sheets)
        return {"found": found, "present": present, "missing": missing,
                "elsewhere": elsewhere, "unknown": unknown}

    async def _reconcile_own_file(self, hunt, puzzle, puzzles, check, *, apply):
        """Files mode, one puzzle (the dispatch point for reconcile's file
        checks). A puzzle with its own file: no file id or one in neither
        folder -> file_create (apply: a new file in the folder for its solved
        state, then its minis' tabs in it, by the mini index rule, each mini's
        google_sheet_id updated); wrong folder -> file_move; name differs ->
        file_rename. A minimeta's own tab and its minis' tabs are checked
        against the one read of its file; a mini whose minimeta's file is
        missing is covered by that file_create."""
        actions = []
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            return actions
        present = check["present"]
        if puzzle.mini_of:
            minimeta = next((p for p in puzzles if p.id == puzzle.mini_of), None)
            if minimeta is None or minimeta.id in check["missing"] \
                    or minimeta.id in check["unknown"] \
                    or minimeta.google_sheet_id not in present:
                return actions
            if puzzle.google_sheet_id != minimeta.google_sheet_id:
                # Not in its minimeta's file (a recreate that stopped partway).
                if not apply:
                    return [ReconcileAction("tab_create", puzzle.name,
                                            "not in its minimeta's file")]
                puzzle.google_sheet_id = minimeta.google_sheet_id
                puzzle.google_page_id = ""
            return await self._reconcile_tabs(hunt, puzzle, apply=apply,
                                              present_ids=present)

        minis = [p for p in puzzles if p.mini_of == puzzle.id]
        if puzzle.id in check["unknown"]:
            return actions   # lookup failed and was recorded; never act on uncertainty
        want = self._expected_folder(hunt, puzzle)
        away = check["elsewhere"].get(puzzle.id)
        if away is not None:
            # Alive but outside both folders: move it home (all its actual parents
            # are removed), keep its id and content.
            actions.append(ReconcileAction("file_move", puzzle.name,
                                           "file is outside the hunt's folders"))
            if apply:
                await gsheet_cog.move_file(puzzle.google_sheet_id, want, None)
            entry = (away.get("name", ""), want)
        else:
            entry = check["found"].get(puzzle.google_sheet_id) if puzzle.google_sheet_id else None
        if entry is None:
            detail = "no file" if not puzzle.google_sheet_id else "file is gone from Drive"
            if minis:
                detail += f"; its {len(minis)} mini tab(s) are recreated with it"
            actions.append(ReconcileAction("file_create", puzzle.name, detail))
            if apply:
                await gsheet_cog.create_puzzle_file(puzzle, want)
                PuzzleJsonDb.commit(puzzle)
                done = []
                for mini in minis:
                    mini.google_sheet_id = puzzle.google_sheet_id
                    mini.google_page_id = ""
                    index = await gsheet_cog.mini_insert_index(puzzle, list(done))
                    await gsheet_cog.add_new_puzzle_sheet(mini, index)
                    await gsheet_cog.update_puzzle_info(mini)
                    PuzzleJsonDb.commit(mini)
                    done.append(mini)
            return actions

        name, folder = entry
        if folder != want:
            actions.append(ReconcileAction(
                "file_move", puzzle.name,
                "solved, but not in the Solved folder" if puzzle.solved
                else "unsolved, but in the Solved folder"))
            if apply:
                await gsheet_cog.move_file(puzzle.google_sheet_id, want, folder)
        if name != puzzle.name:
            actions.append(ReconcileAction("file_rename", puzzle.name,
                                           f'file is named "{name}"'))
            if apply:
                await gsheet_cog.rename_file(puzzle.google_sheet_id, puzzle.name)
        if puzzle.google_sheet_id in present:
            # A minimeta: its file was read for the minis; check its own tab too.
            actions.extend(await self._reconcile_tabs(hunt, puzzle, apply=apply,
                                                      present_ids=present))
        return actions

    async def _reconcile_group_file(self, hunt, puzzle, group_tabs, report, *, apply):
        """One puzzle whose tab is in a group's file. The file is not the
        puzzle's: it is never renamed after it, moved for it or made again for
        it. Only the puzzle's tab is checked, against ONE read of the file kept
        in *group_tabs* for every puzzle in it. A file that cannot be read is
        reported once, and nothing is done for its puzzles."""
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            return []
        file_id = puzzle.google_sheet_id
        if file_id not in group_tabs:
            try:
                sheets = (await gsheet_cog.sheet_list(file_id))["sheets"]
                group_tabs[file_id] = frozenset(str(s["properties"]["sheetId"]) for s in sheets)
            except Exception as error:  # noqa: BLE001
                logger.exception("reconcile: could not read group file %s", file_id)
                report.add_failure(f"group file ({file_id})", error)
                group_tabs[file_id] = None
        if group_tabs[file_id] is None:
            return []
        return await self._reconcile_tabs(hunt, puzzle, apply=apply,
                                          present_ids={file_id: group_tabs[file_id]})

    # A move the worker should have made this long ago is worth a line in the
    # report (it ticks once a minute, and a failed try waits at least five).
    _OVERDUE_AFTER = datetime.timedelta(minutes=10)

    @classmethod
    def _report_overdue_sheet_moves(cls, hunt, puzzles, report, now=None) -> None:
        """Anything in sheet_moves that should have happened and has not: a
        solved tab still waiting to cross to the solved spreadsheet, a "Moved"
        note or old tabs still to be removed. Reported, never acted on: the
        worker keeps trying by itself, and a row it has given up on is no
        longer pending. Never raises."""
        try:
            now = now or datetime.datetime.now(tz=pytz.UTC)
            rows = SheetMovesDb.overdue_in_hunt(hunt.id, now - cls._OVERDUE_AFTER) or []
            names = {p.id: p.name for p in puzzles}
            what = {sheet_moves.SOLVE: "its solved tab has not moved to the solved spreadsheet",
                    sheet_moves.STUB: "its old place has not been cleared"}
            for row in rows:
                tries = int(row.get("attempts") or 0)
                report.add_failure(
                    f"sheet move ({names.get(row.get('puzzle_id'), 'a deleted puzzle')})",
                    f"{what.get(row.get('kind'), 'a sheet move is overdue')}"
                    f" ({tries} failed {'try' if tries == 1 else 'tries'}); "
                    f"the bot keeps trying")
        except Exception:  # noqa: BLE001
            logger.exception("reconcile: could not read overdue sheet moves")

    async def _reconcile_group_file_folders(self, hunt, files_check, report, *, apply) -> None:
        """Each group's file is named after its groups, and is in the Solved
        folder once every group in it has a solved target, else in the hunt's. Decided from the targets as they
        are, not from sheet_files' record, which is wrong when a solve's own
        move (_settle_group_file_folder) half failed; apply puts the record
        right too. A file no group names is judged by the record. Only a file
        seen in the OTHER of the hunt's two folders is moved; one in neither
        listing is left alone."""
        if not files_check:
            return
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None or not (hunt.drive_folder_id and hunt.solved_folder_id):
            return
        try:
            rows = SheetFilesDb.group_files(hunt.id) or []
        except Exception:  # noqa: BLE001
            logger.exception("reconcile: could not read the hunt's group files")
            return
        for row in rows:
            entry = files_check["found"].get(row["spreadsheet_id"])
            if entry is None:
                continue
            name, folder = entry
            try:
                recorded = bool(row["in_solved_folder"])
                solved = self._group_file_is_solved(hunt, row["spreadsheet_id"])
                if solved is None:
                    solved = recorded
                want = hunt.solved_folder_id if solved else hunt.drive_folder_id
                title = self._group_file_title(hunt, row["spreadsheet_id"])
                if title and name != title:
                    report.actions.append(ReconcileAction(
                        "file_rename", title, f'file is named "{name}"'))
                    if apply:
                        await gsheet_cog.rename_file(row["spreadsheet_id"], title)
                        self._group_file_names[row["spreadsheet_id"]] = title
                if folder != want:
                    report.actions.append(ReconcileAction(
                        "file_move", name or row["spreadsheet_id"],
                        "a group's file, in the wrong folder"))
                    if apply:
                        await gsheet_cog.move_file(row["spreadsheet_id"], want, folder)
                if apply and solved != recorded:
                    SheetFilesDb.set_in_solved_folder(hunt.id, row["spreadsheet_id"], solved)
            except Exception as error:  # noqa: BLE001
                logger.exception("reconcile: could not mend group file %s",
                                 row["spreadsheet_id"])
                report.add_failure(f"group file ({name})", error)

    async def _reconcile_group_chats(self, guild, hunt, rounds, report, *, apply,
                                     found, relinked, tops) -> set:
        """Mend each group's general chat: adopt, move home, rename, make.
        Returns the ids of the channels that are, or may be, a chat: none of
        them is an orphan.

        *found* is group_chat.adoptable's answer from before the puzzle step.
        An apply takes each group under the locks a delete or a change of type
        holds, and reads it again there, so one that has gone, been folded or
        been renamed since is treated as it is now. It takes the hunt's create
        lock too, which a group being made holds until its chat is recorded. A
        report takes no lock. An archived hunt's chats are adopted and
        otherwise left alone.

        Runs before the channel placements, while the cache still shows every
        category as it is; *tops* collects the chats put on top for them."""
        kept = {chat.id for chat in found.values()}
        for tag_group in rounds:
            taken = {chat.id for gid, chat in found.items() if gid != tag_group.id}

            async def step(group, taken=taken):
                await self._reconcile_group_chat(
                    guild, hunt, group, report, apply=apply,
                    taken=taken | relinked, kept=kept, tops=tops)

            async def locked_step(group, step=step):
                async with hunt_create_lock(hunt.id):
                    # Again: whoever held it may have just recorded the chat.
                    fresh = TagGroupJsonDb.get_by_attr(id=group.id)
                    if fresh is not None:
                        await step(fresh)

            try:
                # Before the step, so that one which fails cannot leave what may be
                # a plain group's chat on the orphan list, which gets deleted.
                if (not tag_group.chat_channel_id and not tag_group.has_target
                        and tag_group.id not in found):
                    try:
                        spares = group_chat.spare_channels(guild, tag_group, taken | relinked)
                    except Exception:
                        # Which of them may be the chat is not known: keep them all.
                        home = category_layout.primary_category(guild, tag_group)
                        kept.update(ch.id for ch in (home.text_channels if home else ()))
                        raise
                    kept.update(ch.id for ch in spares)
                if not apply:
                    await step(tag_group)
                elif await run_group_locked(
                        tag_group.id, locked_step, initial=tag_group) is GROUP_BUSY:
                    raise RuntimeError("the group kept changing; run reconcile again")
            except Exception as error:  # noqa: BLE001
                logger.exception("reconcile: failed for the chat of group %s", tag_group.id)
                report.add_failure(f"group chat ({tag_group.name})", error)
        return kept

    async def _reconcile_group_chat(self, guild, hunt, group, report, *, apply,
                                    taken, kept, tops) -> None:
        """One group's chat, for a report and an apply alike: see
        _reconcile_group_chats. Every group with its own category has one; a
        folded group or a meta made in place keeps what it has and is given
        none. *taken*: channels spoken for elsewhere. A failure to move or
        place is recorded here and the rest is still done; others raise."""
        label = f"group chat ({group.name})"
        mend = not hunt.archived
        made = False
        async with category_layout.layout_lock:
            home = category_layout.primary_category(guild, group)
            chat = group_chat.channel(guild, group)
            stored = group.chat_channel_id
            if chat is None and stored and await self._channel_exists(guild, stored):
                kept.add(stored)    # only the cache is behind: leave it alone
                return
            if chat is None and not stored:
                chat = group_chat.find_existing(guild, group, taken)
                if chat is not None and apply:
                    TagGroupJsonDb.set_chat_channel(group.id, chat.id)
                    group.chat_channel_id = chat.id
            if chat is None:
                if home is None:
                    return
                if not group.has_target and not stored:
                    # Never recorded. One of these is probably the chat: making another would
                    # leave it an orphan, and orphans get deleted.
                    spares = group_chat.spare_channels(guild, group, taken)
                    if spares:
                        kept.update(ch.id for ch in spares)
                        if mend:
                            report.add("group_chat_unclear", group.name,
                                       "no chat made, as one of these may be it: "
                                       + ", ".join(f"#{ch.name}" for ch in spares[:5])
                                       + (f" and {len(spares) - 5} more"
                                          if len(spares) > 5 else ""))
                        return
                if not mend:
                    return
                report.add("group_chat_create", group.name,
                           f"#{group_chat.new_name(home, group.name)}")
                if not apply:
                    return
                chat = await group_chat.make(guild, group, home, position=0)
                made = True
            kept.add(chat.id)
            if not mend:
                return
            move = False
            if not made and home is not None and chat.category_id not in (
                    {group.category_id} | {row.category_id for row
                                           in TagGroupCategoryDb.get_for_group(group.id)}):
                move = True
                report.add("group_chat_move", group.name, f"#{chat.name} -> {home.name}")
            # Where the chat is, or is going to be: its name is judged there.
            category = home if made or move else chat.category
            if apply and home is not None and (made or move):
                # On top, and in one request: see category_layout.apply_category_order.
                others = sorted((ch for ch in home.text_channels if ch.id != chat.id),
                                key=category_layout._sibling_order)
                try:
                    await category_layout.apply_category_order(
                        guild, home, [chat] + others, reason="reconcile")
                except Exception as error:  # noqa: BLE001
                    logger.exception("reconcile: could not place the chat of group %s",
                                     group.id)
                    report.add_failure(label, error)
                    if move:
                        category = chat.category   # it stayed where it was
                if made or category is home:
                    tops.setdefault(home.id, []).append(chat)
        if made:
            if self.notifier is not None:
                await self.notifier.welcome(
                    guild, hunt, tag_group=group, puzzle=None, channel=chat)
            return
        want = group_chat.name_for(chat, group.name, category)
        if self.needs_rename(chat, want):
            report.add("group_chat_rename", group.name, f"{chat.name} -> {want}")
            if apply:
                await self.safe_rename(chat, want)

    @staticmethod
    async def _channel_exists(guild, channel_id) -> bool:
        """Ask Discord, not the cache, which lags a channel just made. Only
        "not found" is a no; any other failure raises."""
        try:
            await guild.fetch_channel(channel_id)
        except discord.NotFound:
            return False
        return True

    @syncs_sheet_files()
    async def reconcile(self, guild, hunt, *, apply, part=PART_ALL):
        """Make Discord + Sheets match the DB for an entire hunt. Returns a
        ReconcileReport. Never deletes — orphans are only collected. Each puzzle is
        isolated: one failure is recorded and the run continues. Tags are left
        alone; a mini holds one hidden ``subpuzzle`` tag into its parent's group,
        and its parent's table is re-rendered from that group.

        *part* (RECONCILE_PARTS) limits the run to one half. ``discord``: the
        channels (found, then placed together per category), the
        broken-category check and the orphan channels, with no Google call at
        all (the sheets cog is not even looked up). ``sheets``: the tabs, the
        puzzles' own files and the groups' files, the Drive folders, the
        overdue sheet moves, the apply-step refreshes and the orphan tabs, with
        no Discord write and no read of *guild*. The halves share nothing
        within a run: no Sheets step reads a channel, so a Sheets-only run
        needs nothing the Discord half would have healed. @syncs_sheet_files
        runs for every part: it reads and writes the database only."""
        if part not in RECONCILE_PARTS:
            raise ValueError(f"unknown reconcile part {part!r}")
        do_discord = part != PART_SHEETS
        do_sheets = part != PART_DISCORD
        report = ReconcileReport(part=part)
        puzzles = PuzzleJsonDb.get_all_from_hunt(hunt.id)
        rounds = TagGroupJsonDb.get_all(hunt.id)
        hunt_category_ids: frozenset = frozenset()
        reserved_channel_ids: frozenset = frozenset()
        found_chats: dict = {}     # {group id: the chat adoption finds for it}
        relinked: set = set()
        if do_discord:
            hunt_category_ids = self._hunt_category_ids(hunt, rounds)
            # Found before any puzzle looks for a channel, so none takes a chat.
            found_chats = group_chat.adoptable(guild, rounds)
            reserved_channel_ids = self._reserved_channel_ids(
                guild, hunt, puzzles, rounds) | {ch.id for ch in found_chats.values()}

        # Each puzzle is checked by where its sheet is, not by the hunt's mode:
        # a file of its own against the hunt's Drive folders, a tab of the
        # hunt's spreadsheet against that spreadsheet's tabs. A hunt can hold
        # both. The folders are listed whenever anything could be in them (the
        # mode gives new puzzles files, or some puzzle has one), the tabs
        # whenever some puzzle is a tab.
        filed = {p.id for p in puzzles if sheet_location.in_own_file(hunt, p)}
        files_check = None
        present_ids = None
        if do_sheets and (filed or sheet_location.new_sheets_get_own_file(hunt)):
            files_check = await self._folder_snapshot(hunt, puzzles, report)
        if do_sheets and (len(filed) < len(puzzles)
                          or not sheet_location.new_sheets_get_own_file(hunt)):
            try:
                present_ids = await self._fetch_present_tab_ids(hunt)
            except Exception:  # noqa: BLE001
                # A slow reconcile beats one that refuses to run: fall back to the
                # per-puzzle get_page_name_by_id lookup inside _reconcile_tabs.
                logger.exception(
                    "reconcile: could not pre-fetch tab snapshot; falling back to "
                    "per-puzzle tab lookups")
                present_ids = None
        tabs_before = await self._main_tab_ids(hunt, present_ids) if do_sheets else None

        group_tabs: dict = {}    # {group file id: its tab ids, or None when unreadable}
        # Channels to put in place, by category: placed together after the
        # loop, one request per category (_apply_channel_placements).
        placements: "dict | None" = {} if apply else None
        for puzzle in puzzles:
            try:
                if do_discord:
                    for action in await self._reconcile_channel(
                            guild, hunt, puzzle, report, apply=apply,
                            hunt_category_ids=hunt_category_ids,
                            reserved_channel_ids=reserved_channel_ids,
                            placements=placements, relinked=relinked):
                        report.actions.append(action)
                if not do_sheets:
                    pass
                elif sheet_location.in_group_file(puzzle):
                    report.actions.extend(await self._reconcile_group_file(
                        hunt, puzzle, group_tabs, report, apply=apply))
                elif puzzle.id in filed:
                    if files_check is not None:
                        report.actions.extend(await self._reconcile_own_file(
                            hunt, puzzle, puzzles, files_check, apply=apply))
                else:
                    for action in await self._reconcile_tabs(
                            hunt, puzzle, apply=apply, present_ids=present_ids):
                        report.actions.append(action)
            except Exception as error:  # noqa: BLE001
                logger.exception("reconcile: failed for puzzle %s", puzzle.name)
                report.add_failure(puzzle.name, error)

        chat_ids: set = set()
        if do_discord:
            tops: dict = {}
            chat_ids = await self._reconcile_group_chats(
                guild, hunt, rounds, report, apply=apply,
                found=found_chats, relinked=relinked, tops=tops)
            await self._apply_channel_placements(guild, placements, report, tops)
            try:
                if await category_order.settle(guild, hunt, apply=apply):
                    report.add("category_order", hunt.name, "finished categories go last")
                if await category_order.settle_voice(guild, hunt, apply=apply):
                    report.add("voice_category_order", hunt.name,
                               "voice goes at the end of its own hunt")
            except Exception as error:  # noqa: BLE001
                logger.exception("reconcile: could not order the categories")
                report.add_failure("category order", error)
        if do_sheets:
            await self._reconcile_group_file_folders(hunt, files_check, report, apply=apply)
            self._report_overdue_sheet_moves(hunt, puzzles, report)

        channel_ids = {p.channel_id for p in puzzles if p.channel_id}
        for tag_group in rounds if do_discord else ():
            # A group promoted in place (!convert_to_meta keeping its category)
            # holds its target's CHANNEL id here, by design: not a category,
            # and not broken.
            if tag_group.category_id in channel_ids:
                continue
            if tag_group.category_id and discord.utils.get(
                    guild.categories, id=tag_group.category_id) is None:
                report.add("round_category_broken",
                           getattr(tag_group, "group_code", None) or str(tag_group.id),
                           f"category {tag_group.category_id} missing")

        if apply and do_sheets:
            # After the tabs are healed: re-render the roll-ups (the metas as
            # !rebuild does, plus minimeta tables, which !rebuild skips; this can
            # re-format an imported meta's tab), then stamp the Feeds
            # line last so neither a recreated tab nor a re-format loses it.
            # Hunts started before the links existed pick them up here.
            metas = [r for r in rounds if r.target_puzzle_id]
            for group_id in await self.refresh_targets(hunt, metas):
                report.add_failure(f"roll-up (group {group_id})",
                                   RuntimeError("roll-up refresh failed"))
            # A parent that is no visible group's target has its table on its
            # hidden group, which `rounds` (visible groups) never lists.
            _, parent_failures = await self.refresh_parent_rollups(
                hunt, puzzles, what="reconcile")
            for minimeta, error in parent_failures:
                report.add_failure(f"minimeta roll-up ({minimeta.name})", error)
            # The hunt-wide Meta Matching tab. Awaited (not the _safe
            # fire-and-forget) so a failure lands in the report; this is also
            # the dashboard's only route to the !rebuild_matching rebuild, so
            # it repairs rows 1-2 the same way.
            # It also repairs a tab whose Table is really gone (cut-over route).
            repairs: list[str] = []
            try:
                problems = await self.refresh_matching_tab(
                    hunt, rewrite_header_rows=True, repair_missing_tables=True,
                    repairs=repairs)
            except Exception as error:  # noqa: BLE001
                logger.exception("reconcile: Meta Matching refresh failed")
                report.add_failure("Meta Matching tab", error)
            else:
                for line in repairs:
                    report.add("matching_tab_rebuilt", self.MATCHING_TITLE, line)
                if problems:
                    report.add_failure("Meta Matching tab", RuntimeError("; ".join(problems)))
            for name in await self.refresh_header_links(hunt, puzzles) or []:
                report.add_failure(f"header links ({name})",
                                   RuntimeError("Feeds line write failed"))

        if do_discord:
            self._collect_orphan_channels(
                guild, hunt, puzzles, report, hunt_category_ids, rounds, chat_ids)
        if do_sheets:
            await self._collect_orphan_tabs(hunt, report, tabs_before)
        return report

    @staticmethod
    def _reserved_channel_ids(guild, hunt, puzzles, rounds):
        """Channels reconcile must never hand to a puzzle: every puzzle's own
        channel, the hunt's general channel, each group's stored chat, and a
        channel-home group's channel."""
        ids = {p.channel_id for p in puzzles if p.channel_id}
        if getattr(hunt, "channel_id", None):
            ids.add(hunt.channel_id)
        for group in rounds:
            if guild is not None:
                chat = group_chat.channel(guild, group)
                if chat is not None:
                    ids.add(chat.id)
            if getattr(group, "category_id", None):
                ids.add(group.category_id)   # a channel-home group's id IS its channel
        return frozenset(ids)

    @staticmethod
    def _hunt_category_ids(hunt, rounds):
        """Every Discord category id this hunt owns, not just each round's primary
        `category_id`: a split/overflowed round parks channels in the extra
        categories recorded in `tag_group_category`, and channel-home groups park
        theirs in the hunt's own general category and its `hunt_category` overflow
        rows. Scoping reconcile to the primary ids alone left relink unable to see
        a channel that had merely overflowed, so step 3 created a DUPLICATE at
        guild root — outside the hunt's gating overwrites (M6)."""
        ids = {r.category_id for r in rounds if r.category_id}
        for tag_group in rounds:
            ids.update(row.category_id
                       for row in TagGroupCategoryDb.get_for_group(tag_group.id))
        ids.add(getattr(hunt, "category_id", None))
        ids.update(row.category_id for row in HuntCategoryDb.get_for_group(hunt.id))
        return frozenset(cid for cid in ids if cid)

    def _collect_orphan_channels(self, guild, hunt, puzzles, report, category_ids, rounds,
                                 chat_ids: "set | frozenset" = frozenset()):
        # Orphans are what `!reconcile apply-orphans` deletes, so anything in
        # use is exempt: the SAME set relinking refuses to take (puzzles', the
        # hunt's general channel, group chat channels). Recomputed here, not
        # reused from the start of the run: an apply has just linked or created
        # channels onto `puzzles`. *chat_ids* (_reconcile_group_chats): chats
        # `rounds` does not record -- just adopted or made, or, in a report,
        # still to be adopted -- and channels that may be one.
        valid_ids = self._reserved_channel_ids(guild, hunt, puzzles, rounds) | chat_ids
        for category in guild.categories:
            if category.id not in category_ids:
                continue
            for channel in getattr(category, "channels", []):
                # discord.ChannelType is an enum: ChannelType.text == "text" is
                # False, so this must compare against the enum member itself.
                if getattr(channel, "type", discord.ChannelType.text) is not \
                        discord.ChannelType.text:
                    continue
                if channel.id in valid_ids:
                    continue
                if "———" in getattr(channel, "name", ""):
                    continue
                report.add_orphan_channel(channel.id, channel.name)

    # Structural tabs that live in the spreadsheet template (or are otherwise
    # not tracked by a page id) and must never be treated as orphan puzzle tabs.
    RESERVED_TAB_TITLES = frozenset({
        "REFERENCE", "Unassigned Feeders", "Unassigned Puzzles", "Evidence",
        "Tab template", "Meta Tab template", "Overview",
        "Meta Matching", "Unassigned Feeders (old)",
    })

    def _is_structural_title(self, title) -> bool:
        """A template or bot tab not tracked by a page id (e.g. REFERENCE)."""
        return title in self.RESERVED_TAB_TITLES or bool(self.OLD_MATCHING_TITLE.match(title))

    def _hunt_level_pages(self, hunt) -> tuple:
        """The tabs of *hunt* that are accounted for but are no puzzle's: (tab ids
        in its main spreadsheet: its loose sheets, !add_sheet outside a puzzle, and
        the bot's own tabs; tab ids of "Moved" notes and old tabs the worker has
        still to remove, in any spreadsheet). Raises if either cannot be read."""
        pages = {str(s.google_page_id) for s in SheetsJsonDb.get_by_hunt(hunt.id)
                 if s.google_page_id}
        pages |= {str(page) for page in (
            getattr(hunt, "unassigned_sheet_page_id", None),
            getattr(hunt, "matching_sheet_page_id", None),
            getattr(hunt, "evidence_sheet_page_id", None),
            getattr(hunt, "reference_sheet_page_id", None)) if page is not None}
        return pages, set(self._pending_stub_places(hunt)[1])

    async def _main_tab_ids(self, hunt, present_ids) -> "frozenset | None":
        """The tab ids (str) of the hunt's live spreadsheet as a reconcile starts:
        from *present_ids* (_fetch_present_tab_ids) when it has them, else read.
        None when they cannot be read, or without a sheets cog."""
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            return None
        spreadsheet = gsheet_cog.get_spreadsheet_id()
        if present_ids and spreadsheet in present_ids:
            return present_ids[spreadsheet]
        try:
            sheets = (await gsheet_cog.sheet_list(spreadsheet))["sheets"]
        except Exception:  # noqa: BLE001
            logger.exception("reconcile: could not list the tabs at the start")
            return None
        return frozenset(str(s["properties"].get("sheetId", 0)) for s in sheets)

    def _unused_tabs(self, hunt, spreadsheet_id, sheets) -> list:
        """The (tab id, title) of each of *sheets*, tabs of *spreadsheet_id*, that
        belongs to nothing by the records as they are now. What the orphan list
        offers and what the orphan delete may delete are both this. Raises if
        any record cannot be read."""
        in_use = self._pages_in_use(hunt, PuzzleJsonDb.get_all_from_hunt(hunt.id))
        return self._free_tabs(hunt, spreadsheet_id, sheets, in_use)

    async def _collect_orphan_tabs(self, hunt, report, before):
        """List the tabs of the hunt's live spreadsheet that belong to nothing.
        *before*: the ids of those there when the run started (_main_tab_ids). A
        newer one is left out: an extra sheet, a mini, a template or an unsolved
        puzzle gets its tab first and its record after, under locks this run does
        not hold. The next run judges it. With None nothing is offered.
        Whenever the scan can't be made, the report gets a failure saying so: an
        empty list of orphans would read as "there are none"."""
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            return
        unread = ("sheet tabs", "the tabs couldn't be read, so stray tabs weren't looked for")
        if before is None:
            logger.warning("reconcile: no orphan scan of hunt %s's tabs: those there at the "
                           "start are not known", hunt.id)
            report.add_failure(*unread)
            return
        # The hunt's live spreadsheet -- in a files hunt, the reference one.
        spreadsheet = gsheet_cog.get_spreadsheet_id()
        try:
            sheets = (await gsheet_cog.sheet_list(spreadsheet))["sheets"]
        except Exception:  # noqa: BLE001
            logger.exception("reconcile: could not list tabs for orphan scan")
            report.add_failure(*unread)
            return
        # The records are read AFTER the tabs, so a tab listed here that has been
        # recorded since the run started counts. If they cannot be read, offer
        # nothing: a missing one would offer a tab in use for deletion.
        try:
            unused = self._unused_tabs(hunt, spreadsheet, sheets)
        except Exception:  # noqa: BLE001
            logger.exception("reconcile: could not read which tabs are in use for orphan scan")
            report.add_failure(*unread)
            return
        for page, title in unused:
            if page in before:
                report.add_orphan_tab(int(page), title or page)

    async def delete_orphans(self, guild, hunt, report, *, part=PART_ALL):
        """Delete the orphan channels/tabs recorded in `report`. Tolerant of
        already-missing items. Returns (deleted_count, failure_count).
        report.stray_files are never touched: a file in a hunt's Drive folder
        that reconcile did not create is reported, never deleted.
        *part* is reconcile()'s: ``discord`` deletes channels only (no Google
        call), ``sheets`` tabs only (*guild* is not read).

        The list is as old as the run plus the wait for a confirm, so each channel
        and tab is looked up again just before it goes. One that belongs to
        something now is kept and moved to report.in_use_channels or in_use_tabs.
        One that is deleted (or a channel already gone) is taken off its list, so
        what stays on report.orphan_channels and orphan_tabs is what is still there.
        If that can't be read, nothing more is deleted, of either kind, and
        report.in_use_unknown is set.

        The caller holds no lock. Each check and its delete run under the hunt's
        create lock, which `!puzzle` and the dashboard's creates hold until the
        channel and tab are recorded. Minis, and a target made by changing a
        group's type, are made without it: for their tabs there is only the check
        itself, and the scan's leaving out tabs made since the run started
        (_collect_orphan_tabs). With the create lock, for a channel: layout_lock,
        under which an extract makes a chat; for a tab: register_lock, held while
        a tab is registered. All are released between two deletes."""
        if part not in RECONCILE_PARTS:
            raise ValueError(f"unknown reconcile part {part!r}")
        deleted = 0
        failures = 0
        for channel_id, name in list(report.orphan_channels) if part != PART_SHEETS else ():
            async with hunt_create_lock(hunt.id), category_layout.layout_lock:
                channel = guild.get_channel(channel_id)
                if channel is None:
                    report.orphan_channels.remove((channel_id, name))
                    continue
                try:
                    in_use = category_layout.channels_in_use([channel_id])
                except Exception:  # noqa: BLE001
                    logger.exception("reconcile: could not read whether channel %s is in "
                                     "use; deleting nothing more", channel_id)
                    report.in_use_unknown = True
                    return deleted, failures
                if in_use:
                    logger.warning("reconcile: channel %s (%s) is in use now; kept",
                                   channel_id, name)
                    report.orphan_channels.remove((channel_id, name))
                    report.in_use_channels.append((channel_id, name))
                    continue
                try:
                    await channel.delete(reason="reconcile: orphan channel (no DB puzzle)")
                    deleted += 1
                    report.orphan_channels.remove((channel_id, name))
                except Exception:  # noqa: BLE001
                    logger.exception("reconcile: failed to delete orphan channel %s", channel_id)
                    failures += 1

        gsheet_cog = self._gsheet_cog(hunt) if part != PART_DISCORD else None
        if gsheet_cog is not None:
            spreadsheet = gsheet_cog.get_spreadsheet_id()
            for sheet_id, title in list(report.orphan_tabs):
                async with register_lock(hunt.id), hunt_create_lock(hunt.id):
                    tab = {"properties": {"sheetId": sheet_id, "title": title}}
                    try:
                        unused = self._unused_tabs(hunt, spreadsheet, [tab])
                    except Exception:  # noqa: BLE001
                        logger.exception("reconcile: could not read whether tab %s is in "
                                         "use; deleting nothing more", sheet_id)
                        report.in_use_unknown = True
                        return deleted, failures
                    if not unused:
                        logger.warning("reconcile: tab %s (%s) is in use now; kept",
                                       sheet_id, title)
                        report.orphan_tabs.remove((sheet_id, title))
                        report.in_use_tabs.append((sheet_id, title))
                        continue
                    try:
                        await gsheet_cog.delete_sheet_tab(sheet_id, spreadsheet)
                        deleted += 1
                        report.orphan_tabs.remove((sheet_id, title))
                    except Exception:  # noqa: BLE001
                        logger.exception("reconcile: failed to delete orphan tab %s", sheet_id)
                        failures += 1
        return deleted, failures

    async def refresh_target(self, hunt, tag_group):
        """Rebuild a meta (or meta-meta) roll-up sheet, tracking the outcome on the
        group's `rollups` record (find-or-create). On success: last_ok=1, error
        cleared. On a Sheets error: last_ok=0 + last_error persisted, then RE-RAISES
        so the caller can surface a toast — the durable badge is recorded either way.

        Serialized per group via rollup_lock so only one writer touches a given meta
        sheet at a time; the DB read happens INSIDE the lock so each holder renders
        post-commit state (no lost update against a concurrent !rebuild)."""
        if hunt is None or tag_group is None or not tag_group.target_puzzle_id:
            return
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            # No sheets in play (tests / cog unloaded): nothing to render or badge.
            return

        async with rollup_lock(tag_group.id):
            metapuzzle = PuzzleJsonDb.get_by_attr(id=tag_group.target_puzzle_id)
            if metapuzzle is None:
                return
            rollup = self._find_or_create_rollup(tag_group)
            try:
                await self._render_rollup(gsheet_cog, tag_group, rollup, metapuzzle, hunt)
                await self._record_rollup_tab(gsheet_cog, rollup, metapuzzle)
                self._mark_rollup(rollup, ok=True)
            except Exception as exc:
                self._mark_rollup(rollup, ok=False, error=str(exc))
                raise

    def _find_or_create_rollup(self, tag_group):
        """Return the rollup row for this tag group, creating an unsaved one (with
        the current-meta defaults) if none exists yet. Not committed until
        _mark_rollup writes the refresh outcome."""
        rollup = RollupsJsonDb.get_by_attr(tag_group_id=tag_group.id)
        if rollup is None:
            rollup = RollupData(hunt_id=tag_group.hunt_id, tag_group_id=tag_group.id)
        return rollup

    async def set_source_mode(self, hunt, target_group, mode):
        """Set the aggregation source_mode for a tag group, then refresh its sheet.

        Validates *mode* against SOURCE_MODES, creates the rollup row if needed,
        commits the change, then calls refresh_target.  Raises ValueError for an
        unrecognised mode.  Any refresh failure propagates to the caller.
        """
        from bot.core.constants import SOURCE_MODES
        if mode not in SOURCE_MODES:
            raise ValueError(
                f"source_mode must be one of: {', '.join(SOURCE_MODES)}"
            )
        rollup = self._find_or_create_rollup(target_group)
        rollup.source_mode = mode
        RollupsJsonDb.commit(rollup)
        await self.refresh_target(hunt, target_group)

    async def refresh_parent_rollup(self, hunt, parent) -> None:
        """Re-render *parent*'s roll-up table: the table of the group its minis are
        tagged into -- the visible group targeting it, else its hidden Minimeta
        group -- through refresh_target, which lists the minis first. No such
        group: nothing to render. Raises what refresh_target raises; each caller
        keeps its own best-effort catch. Schedules *parent*'s given-answers
        matching tab too, when it may have one: every change to a mini that
        redraws this table changes that tab."""
        if self._wants_given_matching(parent):
            self.schedule_given_matching(hunt, parent.id)
        group = (TagGroupJsonDb.get_by_attr(target_puzzle_id=parent.id)
                 or TagGroupJsonDb.get_minimeta_group(parent.id))
        if group is None:
            return
        await self.refresh_target(hunt, group)

    async def refresh_parent_rollups(self, hunt, puzzles=None, *, what: str
                                     ) -> "tuple[list, list[tuple[Any, Exception]]]":
        """refresh_parent_rollup for every puzzle in *puzzles* (default: the
        hunt's) that has minis and is no visible group's target: its table is on
        its hidden group, which no list of visible groups reaches. Each on its
        own: a failure is logged (with *what*, the caller) and collected, and the
        rest still run. Returns ``(parents, failures)``: the parents tried, and
        each failed one with its error. Shared by !rebuild and !reconcile apply."""
        if puzzles is None:
            puzzles = PuzzleJsonDb.get_all_from_hunt(hunt.id)
        parents = [p for p in puzzles if p.is_minimeta and not p.is_target]
        failures = []
        for parent in parents:
            try:
                await self.refresh_parent_rollup(hunt, parent)
            except Exception as error:  # noqa: BLE001
                logger.exception("%s: minimeta roll-up failed for %s", what, parent.name)
                failures.append((parent, error))
        return parents, failures

    async def select_rollup_members(self, tag_group, rollup) -> list:
        """The members of the group's roll-up: the minis tagged `subpuzzle` into
        the group first (in id order, their mini numbers), then the members by
        source_mode (_select_group_members), no puzzle twice. No Google-Sheet
        side-effects. Both the sheet table (_render_rollup) and the dashboard's
        group answers panel (GET /api/rollups/<id>/answers) read this: a mini's
        answers go in its own target's roll-up, and only there (user, 2026-12-12)."""
        minis = list(PuzzleJsonDb.get_subpuzzle_members(tag_group.id))
        rest = await self._select_group_members(tag_group, rollup)
        seen = {p.id for p in minis}
        # A mini of this group is in the first half; a mini of another group
        # holding a legacy visible tag here does not belong at all.
        return minis + [p for p in rest if p.id not in seen and not p.mini_of]

    async def _select_group_members(self, tag_group, rollup) -> list:
        """select_rollup_members' non-mini half: feeder membership by
        rollup.source_mode, the ordered list[PuzzleData], no minis.

        Falsy/missing source_mode defaults to 'round'."""
        mode = rollup.source_mode or "round"
        feeders = PuzzleJsonDb.get_all_from_tag_group(tag_group.id)

        if mode == "subtree":
            return await self.collect_subtree_puzzles(tag_group)
        elif mode == "explicit":
            return [
                p for p in feeders
                if p.has_edge(tag_group.id, "none")
            ]
        else:
            # 'round' (default): the group's contributing feeders. 'feeds' is the
            # universal column default (migration 012) and means "this round's
            # feeders" — which, since a Capstone re-edges its feeders
            # feeds -> informs, is the feeds + informs set. A deliberately
            # different edge_type_filter narrows to that single edge. 'none'
            # (pooled) members are excluded — they belong to 'explicit' rollups.
            filt = rollup.edge_type_filter
            contributing = ("feeds", "informs") if filt in (None, "", "feeds") else (filt,)
            return [
                p for p in feeders
                if (p.edges_for(tag_group.id) or {"feeds"}) & set(contributing)
            ]

    @staticmethod
    def _sheet_link_for(hunt):
        """puzzle -> URL of that puzzle's own sheet (None if unknown), for roll-up name links."""
        if hunt is None:
            return None
        return lambda p: puzzle_location(hunt, p).url

    # hunt=None renders names without links; the default exists only for older tests that call this with four args.
    async def _render_rollup(self, gsheet_cog, tag_group, rollup, metapuzzle, hunt=None):
        """Render the unified contribution table for tag_group's target.

        Selects feeder membership via select_rollup_members and delegates to the
        cog's render_contribution (contribution_rows -> reconcile_table). Evidence
        routed to this target (informs content) is fetched and passed through so
        informs members render one content row per datum."""
        members = await self.select_rollup_members(tag_group, rollup)
        raw_evidence = list(
            EvidenceJsonDb.get_all(rollup.hunt_id, target_puzzle_id=metapuzzle.id))
        sheet_names = resolve_sheet_names(
            getattr(e, "source_sheet_id", None) for e in raw_evidence)
        region_names = resolve_region_names(
            getattr(e, "source_region_id", None) for e in raw_evidence)
        # Evidence from a mini acts as its parent's (user, 2026-12-12): it renders
        # under the parent's informs row WHEN the parent is a member holding an
        # informs edge to this group; otherwise (a clue on the mini's own parent,
        # a legacy mini holding its own informs tag, a parent untagged or gone) it
        # renders as a free row named after the mini, never hidden. Non-mini
        # sources are passed through as they always were. One lookup per distinct
        # source id, none for a non-mini member.
        known = {m.id: m for m in members if not m.mini_of}
        informers = {m.id for m in known.values()
                     if "informs" in m.edges_for(tag_group.id)}
        as_parent = {}      # mini id -> parent id, the parent an informs member
        mini_names = {}     # mini id -> its name, for a free row
        for sid in {e.source_puzzle_id for e in raw_evidence
                    if e.source_puzzle_id and e.source_puzzle_id not in known}:
            src = PuzzleJsonDb.get_by_attr(id=sid)
            if src is None or not src.mini_of:
                continue
            if src.mini_of in informers:
                as_parent[sid] = src.mini_of
            else:
                mini_names[sid] = src.name
        evidence = [
            {
                "id": e.id,
                "source_puzzle_id": (None if e.source_puzzle_id in mini_names
                                     else as_parent.get(e.source_puzzle_id,
                                                        e.source_puzzle_id)),
                "source_label": (mini_names[e.source_puzzle_id]
                                 if e.source_puzzle_id in mini_names
                                 else evidence_source_label(e, sheet_names, region_names)),
                "content": evidence_cell_content(e),
                "note": e.note or "",
                "image_url": evidence_image_url(e),
            }
            for e in raw_evidence
        ]
        await gsheet_cog.render_contribution(
            metapuzzle, tag_group.id, members, evidence=evidence,
            link_for=self._sheet_link_for(hunt))

    def _mark_rollup(self, rollup, ok, error=None):
        """Persist the refresh outcome (badge state) on the rollup row."""
        rollup.last_ok = 1 if ok else 0
        rollup.last_error = None if ok else (error or "")[:1000]
        rollup.updated_at = datetime.datetime.now(tz=pytz.UTC)
        RollupsJsonDb.commit(rollup)

    async def _record_rollup_tab(self, gsheet_cog, rollup, metapuzzle):
        """Record the trusted tab pointer (the meta puzzle's google_page_id) and,
        best-effort, a stable developer-metadata id as substrate for M7. A metadata
        API failure NEVER fails the refresh — M5 renders via google_page_id."""
        page_id = metapuzzle.google_page_id
        rollup.tab_page_id = int(page_id) if page_id not in (None, "") else None
        ident = rollup.tag_group_id
        if rollup.metadata_id is None and rollup.tab_page_id is not None:
            try:
                _, rollup.metadata_id = await gsheet_cog.stamp_rollup_metadata(
                    metapuzzle, f"rollup:{ident}")
            except Exception:
                logger.exception(
                    "refresh_meta: developer-metadata stamp failed for %s "
                    "(non-fatal; google_page_id remains the pointer)", ident)

    async def refresh_targets(self, hunt, tag_groups):
        """Refresh several tag groups with FAILURE ISOLATION: every group is
        attempted (a failure on one must not skip the others), each failure is
        already badged by refresh_target, and the failed group ids are returned for the
        caller to surface. None groups are skipped. This is the shared isolation path
        for solve / retag / the bang solution-edits / !rebuild."""
        failed = []
        for tag_group in tag_groups:
            if tag_group is None:
                continue
            try:
                await self.refresh_target(hunt, tag_group)
            except Exception:
                failed.append(tag_group.id)
        return failed

    @pushes_board(hunt=lambda a: HuntJsonDb.get_by_attr(id=a["puzzle"].hunt_id), matching=True)
    async def tag_with_edge(self, puzzle, group, edge, *, refresh_headers=True,
                            place_answers: bool = True, every_answer: bool = False, guild=None,
                            move_channel: bool = False):
        """Upsert an edge for (puzzle, group) in the DB, then keep in-memory
        ``puzzle.tags`` + ``puzzle.tag_edges`` in sync.

        Mirrors add_to_meta's path but with typed edges. ``refresh_headers=False``
        skips the Feeds-line write, for a caller looping over many puzzles that
        writes them all once afterwards (refresh_header_links).

        A bare ``feeds`` tag to a group with a target places answers there
        (placements.place_on_join: a multi-answer puzzle's answers already on
        another meta stay put). A mini is refused before this point (RuntimeError
        ``mini_no_tags``): it takes no tag, so it gets no placements.
        ``place_answers=False`` (place_answer adding the tag for one answer)
        places nothing.

        Given a *guild*, the group's target channel is re-glyphed: the edge
        can change its derived kind (best-effort; renamed only if it differs).

        ``move_channel`` (with a *guild*): a ``feeds`` tag that gives the puzzle
        its FIRST meta moves its channel into that meta's category, as an
        Arrange drag from Unassigned does (user, 2026-12-15); a later meta never
        moves it, nor does the first one of a meta whose own group has a category:
        that is its home, with the puzzles that feed it (user, 2027-01-01). Off by default: tag_edge_only moves the channel itself and
        passes a glyph-only guild.
        """
        if puzzle.mini_of:
            # A mini's one tag is the hidden subpuzzle tag into its parent's
            # group (written by create_mini / _rehome_minis, never here).
            raise RuntimeError("mini_no_tags")
        fed_before = self._feeds_target_ids(puzzle)
        newly_feeds = (edge == "feeds" and (group.target_puzzle_id or 0) > 0
                       and not puzzle.has_edge(group.id, "feeds"))
        # A feeds tag that gives the puzzle its FIRST target, from a caller for
        # whom that moves the channel. The sheet follows it (groups hunt),
        # whether or not Discord can be reached for the channel itself.
        first_feed = (move_channel and edge == "feeds"
                      and (group.target_puzzle_id or 0) > 0 and not self._eligible(puzzle))
        first_meta = (first_feed and guild is not None
                      and not self._has_own_category(guild, puzzle))
        PuzzleJsonDb.tag_puzzle_with_edge(puzzle.id, group.id, edge)
        # Pooled exclusivity: 'none' and contributing edges can't coexist.
        if edge in ("feeds", "informs"):
            self._drop_local_edge(puzzle, group, "none")
        elif edge == "none":
            for e in ("feeds", "informs"):
                self._drop_local_edge(puzzle, group, e)
        # A group's own target self-edge is mutually exclusive with a deliberate
        # self-feed/self-inform (#40): enabling a self-feed must drop 'target', and
        # turning the self-feed back off ('target') must drop feeds/informs — else
        # the puzzle ends up with both edges and the dashboard's "No self-feed"
        # off-switch can never re-engage (it reads as already on) or is a no-op.
        if puzzle.id == group.target_puzzle_id:
            if edge in ("feeds", "informs"):
                self._drop_local_edge(puzzle, group, "target")
            elif edge == "target":
                for e in ("feeds", "informs"):
                    self._drop_local_edge(puzzle, group, e)
        puzzle.add_edge(group.id, edge)
        if edge == "feeds" and place_answers and (group.target_puzzle_id or 0) > 0:
            if every_answer:
                # A whole-puzzle move: every answer goes, feeds nothing or not
                # (!feeds_only's contract; review 2026-12-08).
                set_puzzle_feeds_nothing(puzzle, False)
                place_all(puzzle, group.id, only=False)
            else:
                # Only a multi-answer puzzle needs to know where its answers are.
                place_on_join(puzzle, group.id,
                              self._eligible(puzzle) if is_multi_answer(puzzle) else ())
        PuzzleJsonDb.commit(puzzle)
        if newly_feeds and puzzle.priority_kept:
            # What was set while nothing needed the puzzle says nothing about
            # its new meta (bot/core/priority.py).
            PuzzleJsonDb.clear_priority_kept(puzzle.id)
            puzzle.priority_kept = False
        if first_meta:
            await self._move_channel_to_first_meta(guild, puzzle, group)
        if first_feed:
            self._schedule_sheet_follow(puzzle, group)
        hunt = HuntJsonDb.get_by_attr(id=puzzle.hunt_id)
        failed = await self.refresh_targets(hunt, [group])
        if refresh_headers:
            await self._refresh_header_if_fed_changed(hunt, puzzle, fed_before)
        if guild is not None:
            await self._refresh_host_target_glyphs(guild, hunt, [group.id])
        if failed:
            raise SheetRefreshError(failed_group_ids=failed)

    @staticmethod
    def _has_own_category(guild, puzzle) -> bool:
        """Is *puzzle* the target of a group with a Discord category of its own?"""
        if not puzzle.is_target:
            return False
        own = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
        return own is not None and category_layout.primary_category(guild, own) is not None

    async def _move_channel_to_first_meta(self, guild, puzzle, group) -> None:
        """Best-effort: the tag is already written, so a failed move is logged,
        not raised (reconcile puts a stray channel right later)."""
        try:
            channel = guild.get_channel(puzzle.channel_id) if puzzle.channel_id else None
            if channel is None:
                return
            await category_layout.move_channel_to_owner(
                guild, group, TagGroupCategoryDb, channel, puzzle.solved)
        except Exception:
            logger.exception("Could not move puzzle %s's channel to its first meta %s",
                             puzzle.id, group.id)

    def _eligible(self, puzzle) -> list[int]:
        """The groups an answer of `puzzle` can be placed on: its feeds-edge
        groups that have a target (placements.eligible_targets). One query for
        all of them, none when the puzzle feeds nothing."""
        feeds = [gid for gid in puzzle.tags if puzzle.has_edge(gid, "feeds")]
        if not feeds:
            return []
        targets = TagGroupJsonDb.get_target_puzzle_ids(feeds)
        return eligible_targets(puzzle, lambda gid: targets.get(gid, 0))

    @staticmethod
    def _find_answer_row(puzzle, answer_id):
        row = next((a for a in puzzle.answers or [] if a.id == answer_id), None)
        if row is None:
            raise LookupError(f"no answer with id {answer_id}")
        return row

    def _auto_place_new(self, puzzle) -> list:
        """Auto-place every answer not yet committed (id 0), before the write's
        first commit. Returns those rows. A mini's answers are never placed."""
        new_rows = [a for a in puzzle.answers or [] if a.id == 0]
        if new_rows and not puzzle.mini_of:
            eligible = self._eligible(puzzle)
            for row in new_rows:
                auto_place(puzzle, row, eligible)
        return new_rows

    def _placed_targets(self, puzzle, rows):
        """The fed metas `rows` are effectively placed on, for a solved/added/
        partial announcement (Decision 7). None (announce to every fed meta, as
        before) for a mini, or when the write added no answer."""
        if not rows or puzzle.mini_of:
            return None
        eligible = self._eligible(puzzle)
        gids = {g for r in rows for g in effective_placements(r, eligible)}
        target_ids = set()
        for gid in gids:
            group = TagGroupJsonDb.get_by_attr(id=gid)
            if group is not None:
                target_ids.add(group.target_puzzle_id)
        return [t for t in feeds_targets(puzzle) if t.id in target_ids]

    async def _refresh_header_if_fed_changed(self, hunt, puzzle, fed_before):
        """Rewrite `puzzle`'s Feeds line unless its targets are unchanged -- an
        informs/none edge change (e.g. evidence auto-linking) costs no write."""
        if fed_before is None or self._feeds_target_ids(puzzle) != fed_before:
            await self.refresh_header_links(hunt, [puzzle])

    def _drop_local_edge(self, puzzle, group, edge):
        """Remove one edge in DB + memory (pooled-exclusivity helper)."""
        if puzzle.has_edge(group.id, edge):
            PuzzleJsonDb.delete_tag_edge(puzzle.id, group.id, edge)
            puzzle.remove_edge(group.id, edge)
            if edge == "feeds":
                unplace_all(puzzle, group.id)

    @refreshes_matching(hunt=lambda a: HuntJsonDb.get_by_attr(id=a["puzzle"].hunt_id))
    async def tag_edge_only(self, puzzle, group, edge, guild=None, *, refresh_headers=True,
                            glyph_guild=None):
        """Tag *puzzle* into *group* with *edge*, removing any other edges
        of the **same type** (other groups carrying *edge* are swept).

        If ``edge == "feeds"`` and guild is provided, also move the channel
        to the group's category.  Delegates the actual tagging to
        :meth:`tag_with_edge`. The sweep and the tag write the Feeds line once
        between them, at the end; ``refresh_headers=False`` skips even that (see
        tag_with_edge).

        Every touched group's target channel is re-glyphed (see tag_with_edge)
        with *glyph_guild*, else *guild*: a caller that must not move the
        channel passes ``guild=None`` and still gets the glyphs.
        """
        if puzzle.mini_of:
            # Before the sweep and the channel move: a refused mini changes nothing.
            raise RuntimeError("mini_no_tags")
        fed_before = self._feeds_target_ids(puzzle)
        try:
            await self._tag_edge_only(puzzle, group, edge, guild,
                                      glyph_guild if glyph_guild is not None else guild)
        finally:
            if refresh_headers:
                try:
                    hunt = HuntJsonDb.get_by_attr(id=puzzle.hunt_id)
                except Exception:  # noqa: BLE001 -- must not mask the tag's own error
                    logger.exception("tag_edge_only: no hunt for header refresh")
                else:
                    await self._refresh_header_if_fed_changed(hunt, puzzle, fed_before)

    async def _tag_edge_only(self, puzzle, group, edge, guild, glyph_guild):
        # Sweep other groups that carry the same edge type
        other_groups = [] 
        for gid in list(puzzle.tags):
            if gid != group.id and edge in puzzle.edges_for(gid):
                other_group = TagGroupJsonDb.get_by_attr(id=gid)
                if other_group is not None:
                    await self.untag_from(puzzle, other_group, edge=edge,
                                          refresh_headers=False, guild=glyph_guild)
                    other_groups.append(other_group)

        # Move channel for feeds edges (backward compat with move_to_meta). Routed
        # through move_channel_to_owner so a full target category auto-splits
        # instead of the channel silently staying put (or erroring) — same
        # machinery delete_round's relocation already uses.
        if edge == "feeds" and guild is not None and puzzle.channel_id:
            channel = guild.get_channel(puzzle.channel_id)
            if channel is not None:
                await category_layout.move_channel_to_owner(
                    guild, group, TagGroupCategoryDb, channel, puzzle.solved,
                )

        await self.tag_with_edge(puzzle, group, edge, refresh_headers=False, guild=glyph_guild,
                                 every_answer=edge == "feeds")
        if edge == "feeds":
            # The "move" kind of tag: the sheet follows the channel (groups hunt).
            self._schedule_sheet_follow(puzzle, group)

    @pushes_board(hunt=lambda a: HuntJsonDb.get_by_attr(id=a["puzzle"].hunt_id), matching=True)
    async def untag_from(self, puzzle, group, edge=None, *, refresh_headers=True, guild=None,
                         rehome=False):
        """Remove *puzzle* from *group*, optionally guarded by edge type.

        When *edge* is provided and the membership edge doesn't match, this is
        a no-op.  Mirrors remove_from_meta's guard against removing the last
        tag of a metapuzzle. ``refresh_headers=False`` and *guild* (re-glyph
        the group's target): see tag_with_edge.

        ``rehome`` (with a *guild*): a removal a person asked for (`!remove_from`,
        the dashboard's remove) also takes the channel out of the group's
        category, as the automatic untags do (_move_out_of_dropped_groups): to
        a group it is still in, else the hunt's general area (user, 2026-12-13:
        removing the last tag sends the channel back to general). Off by
        default: a caller that is about to move the channel itself (a move to
        another group) or removes several tags (see leave_dropped_groups) would
        otherwise move it twice, and Discord limits channel edits.
        """
        if edge is not None and not puzzle.has_edge(group.id, edge):
            return
        if puzzle.is_target and len(puzzle.tags) <= 1 and (
            edge is None or puzzle.edges_for(group.id) == {edge}
        ):
            raise ValueError("cannot remove the last tag from a metapuzzle")
        fed_before = self._feeds_target_ids(puzzle)
        # Does this untag take a FEED tag away? Only that can send a sheet back.
        # Or take it out of the group altogether (a plain group's members
        # have no feed tag to lose)? Either way the rule itself is decided
        # from what is left (_schedule_sheet_return): it stays while it still
        # feeds something or still has a tag into a group of its file.
        lost_feed = edge is None or (edge == "feeds" and puzzle.has_edge(group.id, "feeds"))
        if edge == "feeds" or (edge is None and puzzle.has_edge(group.id, "feeds")):
            unplace_all(puzzle, group.id)
        if edge is None:
            PuzzleJsonDb.delete_tag(puzzle.id, group.id)
            puzzle.tag_edges.pop(group.id, None)
            if group.id in puzzle.tags:
                puzzle.tags.remove(group.id)
        else:
            PuzzleJsonDb.delete_tag_edge(puzzle.id, group.id, edge)
            puzzle.remove_edge(group.id, edge)
        PuzzleJsonDb.commit(puzzle)
        hunt = HuntJsonDb.get_by_attr(id=puzzle.hunt_id)
        failed = await self.refresh_targets(hunt, [group])
        if refresh_headers:
            await self._refresh_header_if_fed_changed(hunt, puzzle, fed_before)
        if guild is not None:
            await self._refresh_host_target_glyphs(guild, hunt, [group.id])
            if rehome:
                await self._move_out_of_dropped_groups(guild, hunt, puzzle, [group])
        # Its last feed tag gone: the sheet goes back to a file of its own
        # (groups hunt, rule 9). Decided again under the locks. Never for an
        # untag that removed no feed tag: a puzzle that only informs a group
        # must not lose its place because some other tag was tidied away.
        if lost_feed:
            self._schedule_sheet_return(hunt, puzzle)
        if failed:
            raise SheetRefreshError(failed_group_ids=failed)

    # -- The `groups` defaults (sheet engine stage 5) ---------------------------
    #
    # Three things happen by themselves in a `groups` hunt and in no other
    # (sheet_location.groups_get_files): a group gets a file when it gains its
    # target; a puzzle's sheet follows its channel into its target's file,
    # once; and it goes back to a file of its own when its last feed tag goes
    # or its group is deleted. The moves need the puzzle's lock AND its
    # subpuzzles', which no tagging edge holds, so they are SCHEDULED
    # (bot/core/sheet_ops.py takes the locks) and decide again from the puzzle
    # as it is then. Never await one under a puzzle lock.

    async def _group_gained_target(self, hunt, tag_group) -> None:
        """13 December rule 1, for a groups hunt: a group's file is chosen when
        the group is formed. The target's own file becomes it ("its own
        thing"), or the group joins the file its target's tab is already in
        (promoted in place). Nobody is asked: the file follows where the
        target is. The caller holds the target's lock. Never raises."""
        try:
            if sheet_location.groups_get_files(hunt):
                # A target that is a tab of the hunt's spreadsheet (an
                # ungrouped puzzle promoted, in a hunt that keeps those
                # together) STAYS there (user, 2026-12-25): its group then has
                # no file, and its new puzzles go where ungrouped ones do,
                # beside it. A file of its own is an offer someone accepts
                # (sheet_ops.group_own_file).
                await self.ensure_group_file(hunt, tag_group)
        except Exception:
            logger.exception("could not give group %s its file", getattr(tag_group, "id", "?"))
        # In every mode: wherever the new target's tab is, it goes to sit with
        # the other targets at the far left of its spreadsheet.
        await self._targets_to_the_left(hunt, tag_group)

    async def _hunt_tab_target_to_the_left(self, gsheet_cog, hunt, target) -> None:
        """The same for a target whose tab is in the HUNT's spreadsheet (a tabs
        hunt, or the Reference spreadsheet where ungrouped puzzles share it):
        a NEW target's tab is made after the last unsolved target's
        (compute_insert_index), and a puzzle promoted where it was now goes
        there too. Only leftwards, and not a tab on the solved spreadsheet."""
        if target.on_solved_sheet:
            return
        spreadsheet = gsheet_cog.spreadsheet_of(target)
        others = [p for p in PuzzleJsonDb.get_all_from_hunt(hunt.id) if p.id != target.id]
        index = await gsheet_cog.compute_insert_index(True, others, spreadsheet_id=spreadsheet)
        # By the tab's id, not its title (a title can be shared or changed).
        here = next((sheet["properties"]["index"]
                     for sheet in (await gsheet_cog.sheet_list(spreadsheet))["sheets"]
                     if str(sheet["properties"]["sheetId"]) == str(target.google_page_id)), None)
        if here is None or here <= index:
            return
        block = [str(target.google_page_id),
                 *[str(s.google_page_id) for s in target.additional_sheets or []
                   if s.google_page_id and not s.on_solved_sheet],
                 *self._block_followers(target)]
        await gsheet_cog.move_tabs_to_index(spreadsheet, block, index)

    async def _group_formed_without_target(self, hunt, tag_group) -> None:
        """A plain group has been made: in a groups hunt it gets a spreadsheet
        of its own at once (_make_plain_group_file), so its puzzles are tabs
        there from the first. Never raises."""
        if not sheet_location.groups_get_files(hunt):
            return
        try:
            result = await self.ensure_group_file(hunt, tag_group)
            if not result["ok"]:
                logger.warning("group %s was made without a file (%s)",
                               getattr(tag_group, "id", "?"), result["reason"])
        except Exception:
            logger.exception("could not give group %s its file", getattr(tag_group, "id", "?"))

    async def _targets_to_the_left(self, hunt, tag_group) -> None:
        """In a file that holds several groups, the target puzzles' tabs stay
        together at the far left (user, 2026-12-25), as targets do in a tabs
        hunt. *tag_group* has just gained its target: if that tab is among the
        other puzzles of the group's file, it moves, with its block, to just
        after the last target's. A target already on the left (the one whose
        own file this was) is not touched. Its link does not change. Never
        raises."""
        try:
            target = (PuzzleJsonDb.get_by_attr(id=tag_group.target_puzzle_id)
                      if tag_group.target_puzzle_id else None)
            gsheet_cog = self._gsheet_cog(hunt)
            if (target is None or gsheet_cog is None or target.solved
                    or target.mini_of is not None or not target.google_page_id):
                return
            if not target.google_sheet_id:
                await self._hunt_tab_target_to_the_left(gsheet_cog, hunt, target)
                return
            if not sheet_location.in_group_file(target):
                return                      # a file of its own: nothing to sit beside
            positions: dict = {}
            index = await self._group_file_target_index(
                gsheet_cog, hunt, target.google_sheet_id, exclude_id=target.id,
                positions=positions)
            here = positions.get(str(target.google_page_id))
            if here is None or here <= index:
                return                      # already at (or left of) its place
            block = [str(target.google_page_id),
                     *[str(s.google_page_id) for s in target.additional_sheets or []
                       if s.google_page_id],
                     *self._block_followers(target)]
            await gsheet_cog.move_tabs_to_index(target.google_sheet_id, block, index)
        except Exception:
            logger.exception("could not move the target of group %s to the left of its file",
                             getattr(tag_group, "id", "?"))

    def _spawn_sheet_task(self, coro, what) -> None:
        """Run a sheet_ops coroutine in the background; never raises. Without a
        running event loop (a plain unit test) nothing is started."""
        try:
            task = asyncio.get_running_loop().create_task(coro)
        except RuntimeError:
            coro.close()
            return
        except Exception:
            coro.close()
            logger.exception("could not schedule %s", what)
            return
        self._given_matching_tasks.add(task)
        task.add_done_callback(self._given_matching_tasks.discard)

    def _schedule_sheet_follow(self, puzzle, group) -> None:
        """13 December rule 3: *puzzle*'s channel has just followed a feeds tag
        into *group*'s category, so in a groups hunt its sheet follows it into
        the group's file, automatically and ONCE. Not a target puzzle (rule
        4), a subpuzzle, a puzzle already in a group's file, or one that has
        moved before. Never awaits, never raises."""
        try:
            if (puzzle.is_target or puzzle.mini_of is not None
                    or getattr(puzzle, "sheet_moved_once", False) is True
                    or sheet_location.in_group_file(puzzle)
                    or not (group.target_puzzle_id or 0)):
                return
            hunt = HuntJsonDb.get_by_attr(id=puzzle.hunt_id)
            if not sheet_location.groups_get_files(hunt):
                return
            self._spawn_sheet_task(
                sheet_ops.follow_channel(self, hunt, puzzle.id, group.id),
                f"the sheet of puzzle {puzzle.id} following its channel")
        except Exception:
            logger.exception("could not schedule the sheet of puzzle %s to follow its "
                             "channel", getattr(puzzle, "id", "?"))

    def _schedule_sheet_return(self, hunt, puzzle) -> None:
        """13 December rule 9: *puzzle* has lost a tag. In a groups hunt, if it
        now feeds nothing and its tab is in a group's file, its sheet goes back
        to a file of its own. Never awaits, never raises."""
        try:
            if (not sheet_location.groups_get_files(hunt)
                    or not sheet_location.in_group_file(puzzle)
                    or puzzle.is_target or puzzle.mini_of is not None
                    or self._has_feed_tag(puzzle)
                    or self._still_in_a_group_of_its_file(hunt, puzzle)):
                return
            self._spawn_sheet_task(
                sheet_ops.return_to_ungrouped(self, hunt, puzzle.id),
                f"the sheet of puzzle {puzzle.id} returning to its own file")
        except Exception:
            logger.exception("could not schedule the sheet of puzzle %s to return to a "
                             "file of its own", getattr(puzzle, "id", "?"))

    @staticmethod
    def _has_feed_tag(puzzle) -> bool:
        return any(puzzle.has_edge(gid, "feeds") for gid in list(puzzle.tags or []))

    @staticmethod
    def _still_in_a_group_of_its_file(hunt, puzzle) -> bool:
        """Is *puzzle* still tagged, with ANY tag, into a group whose file is
        the one its tab is in? Then its sheet stays there (user, 2026-12-25):
        a puzzle that informs Plum, in Plum's file, keeps its place when the
        feed tag it had onto another group is removed. As its channel does."""
        tags = set(puzzle.tags or [])
        return any(g.id in tags
                   for g in TagGroupJsonDb.groups_of_file(hunt.id, puzzle.google_sheet_id))

    async def follow_first_feed(self, hunt, puzzle, group, *, now=None) -> dict:
        """The automatic move of rule 3, decided from *puzzle* as it is now
        (the caller holds its lock and its subpuzzles'): into *group*'s file,
        unless it has moved before, is already in a group's file, is a target,
        or no longer feeds *group* ("not_needed"). Returns move_block's result."""
        if (not sheet_location.groups_get_files(hunt) or puzzle.is_target
                or puzzle.sheet_moved_once or sheet_location.in_group_file(puzzle)
                or not puzzle.has_edge(group.id, "feeds")):
            return {"ok": False, "reason": "not_needed"}
        return await self.move_sheet_into_group(hunt, puzzle, group, now=now)

    async def return_sheet_to_ungrouped(self, hunt, puzzle, *, now=None) -> dict:
        """The automatic move of rules 8 and 9, decided from *puzzle* as it is
        now (same locks): out of a group's file into a file of its own, when
        it feeds nothing any more AND is no longer tagged into any group of
        that file. It may then move again on its next first feed, so the
        "moved once" flag is cleared. A puzzle that still feeds something, is
        still tagged (with any tag) into a group whose file it is in, is a
        target, or is not in a group's file stays ("not_needed"); a solved one
        stays too (move_block refuses it)."""
        if (not sheet_location.groups_get_files(hunt) or puzzle.is_target
                or not sheet_location.in_group_file(puzzle) or self._has_feed_tag(puzzle)
                or self._still_in_a_group_of_its_file(hunt, puzzle)):
            return {"ok": False, "reason": "not_needed"}
        # Back to where an ungrouped puzzle lives in this hunt: a file of its
        # own, or a tab in the hunt's spreadsheet with the other ungrouped ones.
        result = await self.move_block(hunt, puzzle, sheet_location.ungrouped_kind(hunt), now=now)
        if result["ok"]:
            try:
                PuzzleJsonDb.mark_sheet_moved_once(puzzle.id, False)
                puzzle.sheet_moved_once = False
            except Exception:
                logger.exception("could not clear the moved flag of puzzle %s", puzzle.id)
        return result

    async def retire_group_file(self, hunt, file_id) -> str:
        """A group that named *file_id* has been deleted (rule 8). If another
        group still names it, the file stays and the oldest of them is the one
        that formed it ("kept"). If puzzles' tabs are still in it, it stays
        ("in_use"), and with ONE puzzle left it is that puzzle's own file again
        ("own_again"). Otherwise the file goes TO THE BIN (trash_file, never a
        permanent delete: the group's notes tab and tabs added by hand are in
        it, and it can be put back for 30 days): at once when no note is
        standing in it ("deleted"), else when the last note's hour is up, by
        re-kinding its rows FILE_RETIRED so the worker takes the whole file
        ("with_notes"). The caller holds the file's lock (sheet_ops). Never
        raises."""
        try:
            if not file_id or file_id in (hunt.google_sheet_id, hunt.solved_sheet_id):
                return "kept"
            still = TagGroupJsonDb.groups_of_file(hunt.id, file_id)
            if still:
                row = SheetFilesDb.row_of(hunt.id, file_id)
                if row and row.get("forming_group_id") not in {g.id for g in still}:
                    SheetFilesDb.set_forming_group(hunt.id, file_id, still[0].id)
                await self._settle_group_file_folder(hunt, file_id)
                await self._name_group_file(hunt, file_id)
                return "kept"
            if PuzzleJsonDb.get_by_attr(google_sheet_id=file_id) is not None:
                owners = {p.id for p in PuzzleJsonDb.get_all_from_hunt(hunt.id)
                          if p.google_sheet_id == file_id and p.mini_of is None}
                if len(owners) == 1:
                    # One puzzle is left in it (a target converted back to a
                    # puzzle, say): the file is that puzzle's own again.
                    SheetFilesDb.drop_group(hunt.id, file_id)
                    _sync_sheet_files(hunt)
                    owner = PuzzleJsonDb.get_by_attr(id=owners.pop())
                    if owner is not None:
                        await self._rename_file_quietly(hunt, file_id, owner.name)
                    return "own_again"
                return "in_use"
            notes = [r for r in SheetMovesDb.pending_stubs_in_hunt(hunt.id) or []
                     if r["from_sheet_id"] == file_id]
            SheetFilesDb.drop_group(hunt.id, file_id)
            if notes:
                # Every note waits for the LAST one's hour: the first of these
                # rows to come due takes the whole file, notes and all.
                last = max(r["due_at"] for r in notes)
                for r in notes:
                    SheetMovesDb.bring_forward(r["id"], last)
            SheetMovesDb.rekind_from(hunt.id, file_id, sheet_location.FILE_GROUP,
                                     sheet_location.FILE_RETIRED)
            if notes:
                return "with_notes"
            gsheet_cog = self._gsheet_cog(hunt)
            if gsheet_cog is not None:
                await gsheet_cog.trash_file(file_id)
                drive_sharing.forget_file(file_id)
            return "deleted"
        except Exception:
            logger.exception("could not retire group file %s of hunt %s", file_id, hunt.id)
            return "kept"

    @staticmethod
    def groups_sharing_file(hunt, group) -> list:
        """The OTHER groups whose file is *group*'s file too, oldest first; []
        when the group has no file or has it to itself. Rule 1's offer (a file
        of its own) is made only when this is not empty."""
        file_id = getattr(group, "google_sheet_id", "") or ""
        if not isinstance(file_id, str) or not file_id:
            return []
        return [g for g in TagGroupJsonDb.groups_of_file(hunt.id, file_id) if g.id != group.id]

    @staticmethod
    def target_is_a_hunt_tab(hunt, group) -> bool:
        """Is *group* without a file because its target puzzle's tab is in the
        hunt's own spreadsheet (a puzzle promoted where it was, which stays
        there by default)? Then the group can be OFFERED a file of its own:
        the target's tab moves into a new file, which becomes the group's
        (sheet_ops.group_own_file). Not without a Drive folder, nor for a
        solved target (a solved puzzle's sheet does not move)."""
        if getattr(group, "google_sheet_id", "") or not getattr(hunt, "drive_folder_id", ""):
            return False
        target = (PuzzleJsonDb.get_by_attr(id=group.target_puzzle_id)
                  if getattr(group, "target_puzzle_id", 0) else None)
        return (target is not None and target.mini_of is None and not target.solved
                and bool(target.google_page_id) and not target.google_sheet_id
                and not target.on_solved_sheet)

    async def give_group_own_file(self, hunt, group, *, target=None, now=None) -> dict:
        """Rule 1's offer, accepted: *group*'s target puzzle was promoted as
        its own thing while its tab was in another group's file. Move the
        target's tab (and its block) into a new file, which becomes *group*'s
        file. Its link changes; the group's other puzzles stay where they are
        (Collect moves them). {"ok": False, "reason": "already_own"} when the
        group's file is its alone, or it has none. The caller holds the
        target's lock and its subpuzzles'; run after_block_move after, with
        the SAME puzzle object (*target*, when the caller has loaded it: the
        move sets its new address on that object)."""
        if target is None or target.id != group.target_puzzle_id:
            target = (PuzzleJsonDb.get_by_attr(id=group.target_puzzle_id)
                      if group.target_puzzle_id else None)
        old = group.google_sheet_id
        if target is None:
            return {"ok": False, "reason": "group_no_target"}
        if not old or len(TagGroupJsonDb.groups_of_file(hunt.id, old)) < 2:
            return {"ok": False, "reason": "already_own"}
        result = await self.move_block(hunt, target, sheet_location.FILE_OWN, now=now)
        if not result["ok"]:
            return result
        new_file = target.google_sheet_id
        SheetFilesDb.make_group(hunt.id, new_file, group.id, bool(target.solved))
        SheetMovesDb.rekind_from(hunt.id, new_file, sheet_location.FILE_OWN,
                                 sheet_location.FILE_GROUP)
        TagGroupJsonDb.set_file(group.id, new_file)
        group.google_sheet_id = new_file
        target.shared_file = True
        self._mark_sheet_moved(target)
        await self._name_group_file(hunt, new_file)
        await self.retire_group_file(hunt, old)
        return result

    async def leave_dropped_groups(self, guild, puzzle, groups) -> None:
        """After *puzzle* was untagged from every one of *groups* in one go (the
        dashboard's "unassign from all"): move its channel out of their
        categories once, by the same rule as untag_from's ``rehome``.
        Best-effort; never raises."""
        if guild is None or not groups:
            return
        await self._move_out_of_dropped_groups(
            guild, HuntJsonDb.get_by_attr(id=puzzle.hunt_id), puzzle, list(groups))

    async def _untag_emptied(self, puzzle, group_ids, already, guild=None
                             ) -> tuple[list[int], list[int]]:
        """Moving an answer to another meta, or removing it from one, takes the
        puzzle off the metas it left once none of its answers is there (user,
        2026-12-06/07: a move or a remove leaves no trace). A tag with no answer
        on it is a promise of answers to come, which the roll-up shows as a
        pending row, and a solver who took the answer away made none.
        Supersedes 2026-11-29's "an unfinished puzzle keeps every tag" for a move
        and a remove: back-to-unassigned still keeps every tag (the answer may go
        to any of them). *group_ids*: the metas the answer just left;
        *already*: ones untagged by _untag_unused_feeds. Returns (untagged
        group ids, group ids whose sheet refresh failed); never raises a sheet
        error. A metapuzzle's last tag stays (untag_from refuses it). A meta never
        leaves the group it is the meta of: once none of its answers is there its
        self-feed ends (back to a plain 'target' edge; user, 2026-12-10, superseding
        2026-12-08's "keeps its self-feed"). Given a `guild`, the channel leaves a
        dropped meta's category, as in _untag_unused_feeds."""
        eligible = self._eligible(puzzle)
        held = {g for a in puzzle.answers or [] for g in effective_placements(a, eligible)}
        untagged, failed = [], []
        for gid in dict.fromkeys(group_ids):
            if gid in already or gid in held or not puzzle.has_edge(gid, "feeds"):
                continue
            group = TagGroupJsonDb.get_by_attr(id=gid)
            if group is None:
                continue
            if group.target_puzzle_id == puzzle.id:
                failed.extend(await self._end_self_feed(puzzle, group, guild))
                continue
            try:
                await self.untag_from(puzzle, group, edge="feeds", guild=guild)
            except SheetRefreshError as exc:
                failed.extend(exc.failed_group_ids)
            except ValueError:
                continue  # a metapuzzle's last tag
            untagged.append(gid)
        if untagged and guild is not None:
            await self._move_out_of_dropped_groups(
                guild, HuntJsonDb.get_by_attr(id=puzzle.hunt_id), puzzle,
                [TagGroupJsonDb.get_by_attr(id=g) for g in untagged])
        return untagged, failed

    async def _end_self_feed(self, puzzle, group, guild=None) -> list[int]:
        """A meta stops feeding its own *group* and stays its meta: the 'target'
        edge replaces 'feeds' (tag_with_edge's #40 exclusivity). Its channel stays
        where it is. Returns the group ids whose sheet refresh failed."""
        try:
            await self.tag_with_edge(puzzle, group, "target", guild=guild)
        except SheetRefreshError as exc:
            return list(exc.failed_group_ids)
        return []

    async def _untag_unused_feeds(self, puzzle, guild=None, hunt=None
                                  ) -> tuple[list[int], list[int]]:
        """Keep the invariant (user, 2026-11-29): a COMPLETE puzzle whose answers
        are all resolved (placed or feeds-nothing) has no feeds tag to a meta
        holding none of its answers. An unfinished puzzle, or one with an answer
        still unplaced, keeps every tag -- that answer may yet go there. Only
        feeds tags to groups with a target are touched (informs and grab-bag
        tags, targetless groups and minis never). The same rule for every
        puzzle, a target puzzle included (user, 2026-12-11): it never leaves the
        group it is the target of, so an unused self-feed there ends instead
        (_end_self_feed) and is not counted as untagged. Given a `guild`, a
        channel left in a dropped group's category is moved out
        (_move_out_of_dropped_groups). Returns (untagged group ids, group ids
        whose sheet refresh failed); never raises a sheet error."""
        if not puzzle.solved or puzzle.mini_of:
            return [], []
        answers = puzzle.answers or []
        if not answers:
            return [], []
        eligible = self._eligible(puzzle)
        if any(answer_state(a, eligible) == "unassigned" for a in answers):
            return [], []
        used = {g for a in answers for g in effective_placements(a, eligible)}
        untagged, failed = [], []
        for gid in eligible:
            if gid in used:
                continue
            group = TagGroupJsonDb.get_by_attr(id=gid)
            if group is None:
                continue
            if group.target_puzzle_id == puzzle.id:
                failed.extend(await self._end_self_feed(puzzle, group, guild))
                continue
            try:
                await self.untag_from(puzzle, group, edge="feeds", guild=guild)
            except SheetRefreshError as exc:
                failed.extend(exc.failed_group_ids)
            except ValueError:
                logger.warning("could not untag puzzle %s from unused group %s",
                               puzzle.id, gid, exc_info=True)
                continue
            untagged.append(gid)
        if untagged and guild is not None:
            await self._move_out_of_dropped_groups(
                guild, hunt or HuntJsonDb.get_by_attr(id=puzzle.hunt_id), puzzle,
                [TagGroupJsonDb.get_by_attr(id=g) for g in untagged])
        return untagged, failed

    @staticmethod
    def _owned_category_ids(tag_group) -> set[int]:
        """Every Discord category *tag_group* owns: its primary plus any split /
        overflow categories recorded for it."""
        owned = {tag_group.category_id} if tag_group.category_id else set()
        owned |= {row.category_id for row in TagGroupCategoryDb.get_for_group(tag_group.id)}
        return owned

    async def _move_out_of_dropped_groups(self, guild, hunt, puzzle, dropped) -> None:
        """After *puzzle* lost its tags to *dropped* groups (user, 2026-11-29): if
        its channel sits in one of their categories, move it to the first group
        it is still tagged to, else the hunt's general area -- unless a group it
        is still in is homed in that same category (two metas sharing a
        category), when it stays put. Best-effort: logged, never raised."""
        if not puzzle.channel_id:
            return
        try:
            channel = guild.get_channel(puzzle.channel_id)
            if channel is None:
                return
            here = channel.category_id
            for group in dropped:
                if group is None or here not in self._owned_category_ids(group):
                    continue
                for gid in puzzle.tags:
                    other = TagGroupJsonDb.get_by_attr(id=gid)
                    home = category_layout._home_category(guild, other) if other else None
                    if home is not None and home.id == here:
                        return          # still in a group homed here: stay put
                if not await self._relocate_kept_puzzle(guild, hunt, group, puzzle, channel):
                    logger.warning("could not move puzzle %s's channel out of dropped "
                                   "group %s", puzzle.id, group.id)
                return
        except Exception:  # noqa: BLE001
            logger.warning("could not move puzzle %s's channel after dropping tags",
                           puzzle.id, exc_info=True)

    @pushes_board(hunt=lambda a: HuntJsonDb.get_by_attr(id=a["puzzle"].hunt_id), matching=True)
    async def place_answer(self, puzzle, group, answer_id: int, *, only: bool,
                           guild=None) -> None:
        """Place one answer on `group` (`only`: and take it off every other
        group). A puzzle not yet feeding `group` gets the feeds tag, without
        placing its other answers; no tag is ever removed. Refreshes `group` and
        every group the answer left, then announces "placed" in the newly
        placed meta's channel (`guild` is needed for that). Before any write:
        ValueError("mini") for a mini (minis get no placements),
        ValueError("no target") for a group with no target, LookupError for an
        unknown answer id. Raises SheetRefreshError last."""
        if puzzle.mini_of:
            raise ValueError("mini")
        if (group.target_puzzle_id or 0) <= 0:
            raise ValueError("no target")
        row = self._find_answer_row(puzzle, answer_id)
        was_effective = effective_placements(row, self._eligible(puzzle))
        left = [g for g in row.placements if g != group.id] if only else []
        hunt = HuntJsonDb.get_by_attr(id=puzzle.hunt_id)
        failed = []
        place(puzzle, row, group.id, only=only)
        if puzzle.has_edge(group.id, "feeds"):
            PuzzleJsonDb.commit(puzzle)
            affected = [group]
        else:
            # Placed first so the tag's own commit and refresh carry it.
            try:
                await self.tag_with_edge(puzzle, group, "feeds", place_answers=False,
                                         guild=guild, move_channel=True)
            except SheetRefreshError as exc:
                failed.extend(exc.failed_group_ids)
            affected = []
        # untag_from re-renders each group it drops, so those leave `affected`.
        untagged, untag_failed = await self._untag_unused_feeds(puzzle, guild, hunt)
        failed.extend(untag_failed)
        emptied, emptied_failed = await self._untag_emptied(puzzle, left, untagged, guild)
        untagged += emptied
        failed.extend(emptied_failed)
        affected += [TagGroupJsonDb.get_by_attr(id=g) for g in left if g not in untagged]
        failed.extend(await self.refresh_targets(hunt, affected))
        if group.id not in was_effective and group.id in self._eligible(puzzle):
            targets = [t for t in feeds_targets(puzzle) if t.id == group.target_puzzle_id]
            await self._announce_to_fed(guild, puzzle, "placed", puzzle.solution or "",
                                        puzzle.solution or "", answer=row.answer,
                                        targets=targets)
        if failed:
            raise SheetRefreshError(failed_group_ids=failed)

    @pushes_board(hunt=lambda a: HuntJsonDb.get_by_attr(id=a["puzzle"].hunt_id), matching=True)
    async def unplace_answer(self, puzzle, group, answer_id: int, *, guild=None,
                             untag_unused: bool = True) -> None:
        """Take one answer off `group`; the puzzle leaves `group` once none of
        its answers is there (_untag_emptied), or, complete with every answer
        resolved, any group holding none (_untag_unused_feeds); either takes the
        channel out of a dropped group's category given a `guild`. `untag_unused=False` skips that, for
        a caller taking the answer off several groups in turn ("back to
        unassigned"), where only the end state counts. LookupError for an
        unknown answer id, ValueError("not placed") if `group` is not one of its
        effective placements, both before any write."""
        row = self._find_answer_row(puzzle, answer_id)
        if group.id not in effective_placements(row, self._eligible(puzzle)):
            raise ValueError("not placed")
        unplace(puzzle, row, group.id)
        PuzzleJsonDb.commit(puzzle)
        hunt = HuntJsonDb.get_by_attr(id=puzzle.hunt_id)
        failed = []
        untagged = []
        if untag_unused:
            # untag_from re-renders each group it drops.
            untagged, failed = await self._untag_unused_feeds(puzzle, guild, hunt)
            # Remove leaves no trace, like a move (user, 2026-12-07).
            emptied, emptied_failed = await self._untag_emptied(puzzle, [group.id], untagged, guild)
            untagged += emptied
            failed += emptied_failed
        if group.id not in untagged:
            failed.extend(await self.refresh_targets(hunt, [group]))
        if failed:
            raise SheetRefreshError(failed_group_ids=failed)

    @pushes_board(hunt=lambda a: HuntJsonDb.get_by_attr(id=a["puzzle"].hunt_id), matching=True)
    async def set_feeds_nothing(self, puzzle, answer_id: int | None, on: bool,
                                guild=None) -> None:
        """"Feeds nothing" on (`on`) or off, for one answer or (`answer_id`
        None) the whole puzzle. The puzzle form, on, drops every feeds tag and
        sets the puzzle flag, so later answers arrive excluded too, and (given a
        `guild`, best-effort) moves its channel to the hunt's general area; the answer
        form, on, takes that answer off every meta. Off clears the flag(s) and
        places nothing. A metapuzzle may feed nothing too (user, 2026-12-10): it
        stays its own group's meta (a self-feed there ends) and its channel never
        moves. LookupError for an unknown answer id, before any write. Raises
        SheetRefreshError last."""
        hunt = HuntJsonDb.get_by_attr(id=puzzle.hunt_id)
        failed = []
        if answer_id is None:
            untagged = False
            if on:
                fed = [TagGroupJsonDb.get_by_attr(id=g) for g in list(puzzle.tags)
                       if puzzle.has_edge(g, "feeds")]
                for g in fed:
                    if g is None:
                        continue
                    if g.target_puzzle_id == puzzle.id:
                        failed.extend(await self._end_self_feed(puzzle, g, guild))
                        continue
                    try:
                        await self.untag_from(puzzle, g, edge="feeds", refresh_headers=False,
                                              guild=guild)
                    except SheetRefreshError as exc:
                        failed.extend(exc.failed_group_ids)
                    untagged = True
            if set_puzzle_feeds_nothing(puzzle, on):
                PuzzleJsonDb.commit(puzzle)
            if (on and guild is not None and puzzle.channel_id
                    and puzzle.mini_of is None and not puzzle.is_target):
                await self._move_to_hunt_general(guild, hunt, puzzle)
            if untagged:
                await self.refresh_header_links(hunt, [puzzle])
        else:
            row = self._find_answer_row(puzzle, answer_id)
            was_effective = effective_placements(row, self._eligible(puzzle)) if on else []
            if set_answer_feeds_nothing(puzzle, row, on):
                PuzzleJsonDb.commit(puzzle)
                if puzzle.is_target:
                    # A meta's answer leaves no trace, as a move does (_untag_emptied:
                    # emptied metas drop it, its own group's self-feed ends).
                    untagged, untag_failed = await self._untag_emptied(
                        puzzle, was_effective, [], guild)
                else:
                    untagged, untag_failed = await self._untag_unused_feeds(puzzle, guild, hunt)
                failed.extend(untag_failed)
                failed.extend(await self.refresh_targets(
                    hunt, [TagGroupJsonDb.get_by_attr(id=g) for g in was_effective
                           if g not in untagged]))
        if failed:
            raise SheetRefreshError(failed_group_ids=failed)

    async def _move_to_hunt_general(self, guild, hunt, puzzle) -> None:
        """Best-effort: put the puzzle's channel in the hunt's general area (where a
        puzzle created with no meta lives), keeping its solved/unsolved section."""
        try:
            channel = guild.get_channel(puzzle.channel_id)
            if channel is not None:
                await category_layout.move_channel_to_owner(
                    guild, hunt, HuntCategoryDb, channel, puzzle.solved)
        except Exception:
            logger.exception("set_feeds_nothing: could not move channel of puzzle %s "
                             "to the hunt general area", puzzle.id)

    @pushes_board(matching=True)
    async def bulk_re_edge(self, tag_group, new_edge, hunt, *, refresh=True,
                           gained_target: bool = False):
        """Flip every member of *tag_group* to *new_edge*.

        ``gained_target`` (the group has just gained a target, from none): a
        member that already fed it while targetless holds a feeds edge and no
        placements, so a flip to ``feeds`` also places its answers there (not
        an answer marked feeds-nothing), unless one is already stored on the
        group (then it was placed by hand, and the rest stay as they are).

        Returns a human-readable summary string, e.g.
        ``'flipped 3 feeds + 2 none → informs'`` or ``'0 members'``.

        ``refresh=False`` skips the roll-up render, for a caller that renders once
        itself after all its own durable mutations are committed. A render here
        raises the raw Sheets error, and `convert_to_type` has teardown and
        source_mode still to do (M7) — so it opts out rather than being aborted
        halfway by a stale sheet.
        """
        members = PuzzleJsonDb.get_all_from_tag_group(tag_group.id)
        # The target isn't a feeder — its self-edge stays 'none' and is never
        # flipped or counted in the sweep.
        members = [m for m in members if m.id != tag_group.target_puzzle_id]
        if not members:
            return "0 members"

        # Count existing edge types before the flip
        counter = {}
        for p in members:
            for current in (p.edges_for(tag_group.id) or {"feeds"}):
                if current in ("feeds", "informs", "none"):
                    counter[current] = counter.get(current, 0) + 1

        # Every member's puzzle mutex must be held across the flip: a command
        # already in flight on a member (e.g. !solve, loaded pre-flip) can commit
        # after bulk_update_edge_type runs, and its bidirectional tag-sync then
        # diffs against its stale in-memory edge and silently reverts the flip for
        # that member (#27). The CALLER holds them -- this method takes no lock of
        # its own. Locking here (under an edge already holding the target's lock)
        # is what made convert and delete/archive acquire overlapping puzzles in
        # opposite orders and deadlock (H5); every convert edge now takes the
        # target + members in one sorted puzzles_lock(convert_lock_ids(...)).
        PuzzleJsonDb.bulk_update_edge_type(tag_group.id, new_edge)
        # bulk_update_edge_type also flips any feeds/informs/none self-edge the
        # target itself carries (a legacy row, or one added via the web/bang
        # self-feed path) to new_edge — that row must be removed, not just
        # shadowed, or the target ends up with both new_edge and 'target' to
        # its own group and shows up as its own contributing feeder.
        if tag_group.target_puzzle_id:
            PuzzleJsonDb.delete_tag_edge(
                tag_group.target_puzzle_id, tag_group.id, new_edge)
            PuzzleJsonDb.tag_puzzle_with_edge(
                tag_group.target_puzzle_id, tag_group.id, "target")

        # Bare-tag semantics (stage 3): a member newly feeding a meta places ALL its
        # answers there, as tag_with_edge does. Members already feeding keep their
        # placements (a type change must not re-place a hand-moved answer).
        if new_edge == "feeds" and (tag_group.target_puzzle_id or 0) > 0:
            newly_feeding = {m.id for m in members if not m.has_edge(tag_group.id, "feeds")}
            # Fed while targetless: nothing placed here yet (A4).
            unplaced_feeders = {
                m.id for m in members
                if gained_target and m.id not in newly_feeding
                and not any(tag_group.id in a.placements for a in m.answers or [])}
            # Reload: the pre-flip objects hold stale tag_edges, and committing them
            # would revert the flip through commit's bidirectional tag sync (#27).
            for m in PuzzleJsonDb.get_all_from_tag_group(tag_group.id):
                if m.id == tag_group.target_puzzle_id or m.mini_of:
                    continue
                if m.id in newly_feeding:
                    changed = place_all(m, tag_group.id, only=False)
                    changed = set_puzzle_feeds_nothing(m, False) or changed
                elif m.id in unplaced_feeders:
                    changed = False
                    for a in m.answers or []:
                        if not a.feeds_nothing:
                            changed = place(m, a, tag_group.id, only=False) or changed
                else:
                    continue
                if changed:
                    PuzzleJsonDb.commit(m)
        elif new_edge != "feeds":
            # Leaving feeds: the group's placements go, as untag_from drops them.
            # Kept, they would come back to life when a later feeds tag (e.g.
            # placing one answer) makes the group eligible again (A3). Reloaded
            # for the same reason as above (#27).
            for m in PuzzleJsonDb.get_all_from_tag_group(tag_group.id):
                if m.id != tag_group.target_puzzle_id and unplace_all(m, tag_group.id):
                    PuzzleJsonDb.commit(m)

        # Build summary string listing only non-zero edge types
        parts = [f"{v} {k}" for k, v in counter.items() if v]
        summary = "flipped " + " + ".join(parts) + f" → {new_edge}"

        # Every member's Feeds line may have gained or lost this target. Not
        # gated on `refresh` (that is the roll-up render): this never raises, so
        # convert_to_type's refresh=False flip -- the only one it does -- is
        # covered here, including a later Group teardown (edges are 'none' by then).
        await self.refresh_header_links(hunt, members, reload=True)

        if refresh:
            await self.refresh_target(hunt, tag_group)
        return summary

    async def _demote_tab_if_promoted(self, hunt, puzzle):
        """Demote *puzzle*'s sheet tab back to a plain puzzle tab, but only when
        the bot's own contribution Table is on it (see _has_contribution_table).
        Raises whatever demote_tab_to_puzzle raises."""
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None and puzzle.google_page_id:
            if await self._has_contribution_table(gsheet_cog, puzzle):
                await gsheet_cog.demote_tab_to_puzzle(
                    puzzle, **self._header_links_kw(self._header_links(hunt, puzzle)))

    async def _clear_target_status(self, guild, hunt, puzzle, host_group_ids, *,
                                   refresh_own: bool = True):
        """Clear *puzzle*'s is_target flag, commit, then refresh its glyph, its
        pinned welcome and the hosts' target glyphs. The caller filters
        *host_group_ids*. ``refresh_own=False`` skips the puzzle's own glyph and
        pin (its channel is about to be deleted)."""
        puzzle.is_target = False
        PuzzleJsonDb.commit(puzzle)
        category_order.schedule(guild, hunt)
        if refresh_own:
            await self._refresh_channel_glyph(guild, hunt, puzzle)
            await self.notifier.refresh_info(guild, hunt, puzzle)
        await self._refresh_host_target_glyphs(guild, hunt, host_group_ids)

    async def _make_target_in_place(self, hunt, puzzle, tag_group):
        """Mark *puzzle* the target of *tag_group* in place: is_target + commit,
        the 'target' self-edge, then restructure its sheet tab. Does not touch
        tag_group.target_puzzle_id, the glyph or the pin."""
        puzzle.is_target = True
        PuzzleJsonDb.commit(puzzle)
        # The target's self-edge is 'target' — it is the thing fed, not a feeder.
        PuzzleJsonDb.tag_puzzle_with_edge(puzzle.id, tag_group.id, "target")
        puzzle.add_edge(tag_group.id, "target")

        # Restructure the sheet tab in place (header -> B1, contribution Table
        # -> A4) BEFORE source_mode/edges render into it. Without this the tab
        # keeps its offset-0 header and the lazily-created Table hides column A
        # (and the header's first column with it).
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None:
            await gsheet_cog.promote_tab_to_group(
                puzzle, **self._header_links_kw(self._header_links(hunt, puzzle)))

    @pushes_board(matching=True)
    @syncs_sheet_files()      # converting a target away can delete its own file
    async def convert_to_type(self, guild, hunt, puzzle, new_type, *,
                              on_target: Literal["keep", "delete"] = "keep"):
        """Convert *puzzle* into a group of *new_type*.

        If the puzzle is already backed by a group, updates type + source_mode
        and (unless Runaround) flips members to the default edge.  If not yet
        grouped, promotes in-place: creates a TagGroupData row, tags the puzzle,
        sets ``is_target=True``, and commits.

        *on_target* says what happens to *puzzle* when its group becomes a plain
        "Group" (ignored for any other type; the user's choice, never guessed):
        "keep" leaves it in the group as an ordinary puzzle; "delete" deletes it
        through delete_puzzle, with its record, sheet, channel and minis. The
        group's general chat stays either way. Raises
        RuntimeError("no_category_keep_only") before any change for "delete" on a
        group with no category of its own (can_delete_target).

        Returns ``(tag_group, summary_string)``. "delete" adds to the summary that
        the puzzle was deleted. An error raised after it was tried is a
        SheetRefreshError (the change is saved) carrying ``old_target_deletion``
        and ``channel_deleted``; an OldTargetNotDeleted when the puzzle or its
        channel is still there.
        """
        if on_target not in ("keep", "delete"):
            raise ValueError(f"on_target must be 'keep' or 'delete', not {on_target!r}")
        if getattr(puzzle, "mini_of", None):
            raise RuntimeError("is_mini")
        # Captured BEFORE the promote branch tags the puzzle into its own new
        # group, so this is purely the groups hosting it — see
        # _refresh_host_target_glyphs.
        host_group_ids = list(getattr(puzzle, "tags", None) or [])
        tag_group = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
        already_grouped = tag_group is not None

        if tag_group is None and new_type == "Group":
            # Promoting an ungrouped puzzle "into a Group" would make a Group
            # with a target, which the model forbids (G4: a second
            # !convert_to_group after the first demoted the target).
            raise RuntimeError("not_a_metapuzzle")
        to_plain = already_grouped and new_type == "Group"
        deleting = to_plain and on_target == "delete"
        if deleting and not self.can_delete_target(guild, tag_group):
            raise RuntimeError("no_category_keep_only")
        if tag_group is None:
            # Bare puzzle — promote in-place (no Discord channel creation).
            # A puzzle with minis already owns a hidden Minimeta group holding
            # their subpuzzle tags: that group is promoted (retyped, given a
            # home and a code), not a second one made beside it.
            hidden = TagGroupJsonDb.get_minimeta_group(puzzle.id)
            if hidden is not None:
                tag_group = hidden
                tag_group.type = new_type
                tag_group.name = puzzle.name
                tag_group.category_id = puzzle.channel_id
                tag_group.group_code = TagGroupJsonDb.generate_uid(
                    "group_code", 6, puzzle.name)
            else:
                tag_group = TagGroupData(
                    name=puzzle.name,
                    hunt_id=hunt.id,
                    category_id=puzzle.channel_id,
                    type=new_type,
                    # Minted BEFORE the first commit: group_code is UNIQUE since
                    # migration 042, and the row used to be inserted holding the
                    # column default first. generate_uid only SELECTs, so it does
                    # not need the row to exist.
                    group_code=TagGroupJsonDb.generate_uid("group_code", 6, puzzle.name),
                )
            TagGroupJsonDb.commit(tag_group)
            group_link.fill_from_teams(hunt, tag_group)
            tag_group.target_puzzle_id = puzzle.id
            TagGroupJsonDb.commit(tag_group)
            puzzle.add_tag(tag_group.id)
            await self._make_target_in_place(hunt, puzzle, tag_group)
            await self._group_gained_target(hunt, tag_group)
            category_order.schedule(guild, hunt)
        else:
            # Already grouped — just update type (the tab is already structured).
            tag_group.type = new_type
            TagGroupJsonDb.commit(tag_group)

        # Flip edges (unless Runaround or edge is "none")
        if new_type != "Runaround":
            default_edge = TYPE_DEFAULTS[new_type]["default_edge"]
            # No render here: set_source_mode below ends in one, after teardown.
            summary = await self.bulk_re_edge(
                tag_group, default_edge, hunt, refresh=False)
        else:
            summary = "no edge change (runaround)"

        # A Group has no target: demote it now that the edge flip (which excludes
        # the target's self-edge) has run. Only for a PRE-EXISTING group, never
        # the promote-in-place branch above, which just made the group.
        sheet_error = None
        if to_plain:
            try:
                await self._demote_group_target(
                    guild, hunt, tag_group, puzzle, None if deleting else "none",
                    deleting=deleting)
            except SheetRefreshError as exc:
                if not deleting:
                    raise
                sheet_error = exc
            except HttpError as exc:
                # Only turning a kept target's tab back into a puzzle's, the
                # demote's last step, talks to Google: the rest is saved. Told
                # once the steps below have run.
                logger.warning("could not demote the tab of old target %s", puzzle.id,
                               exc_info=True)
                sheet_error = SheetRefreshError(stale_target_tab_ids=[puzzle.id])
                sheet_error.__cause__ = exc

        # Set source_mode from defaults. Done late (after edges/demote are
        # committed) because it ends in a sheet refresh that can raise
        # (SheetRefreshError): if that happens the type/edge/demote state is
        # already durable and only the sheet render is stale, matching the
        # web caller's "saved, sheet warning" handling. Doing this earlier used
        # to let a refresh failure skip the edge flip and demote entirely,
        # and rendered the sheet against the pre-flip membership regardless.
        default_sm = TYPE_DEFAULTS[new_type]["default_source_mode"]
        await self.set_source_mode(hunt, tag_group, default_sm)

        # Not for a target about to be deleted. A kept one is refreshed (the
        # demote already did once; a duplicate refresh is harmless).
        if not deleting:
            await self._refresh_channel_glyph(guild, hunt, puzzle)
            # The channel is a different KIND now, so its pinned welcome is stale:
            # wrong wording, and missing the group code + meta/capstone tagging
            # commands. The bang edge re-renders its own pin (_run_convert_to_type
            # -> info(update=True)), but the web convert routes have no equivalent;
            # doing it here covers both edges from the one service seam.
            await self.notifier.refresh_info(guild, hunt, puzzle)

        # Either direction changes whether this puzzle's HOSTS are metametas.
        await self._refresh_host_target_glyphs(
            guild, hunt, [gid for gid in host_group_ids if gid != tag_group.id])

        # Last, with everything else saved: the one step that can't be undone.
        if deleting:
            deletion, all_gone, delete_error = await self._delete_old_target(
                guild, hunt, puzzle)
            sheet_error = self._merge_sheet_errors(sheet_error, delete_error)
            if not all_gone:
                raise OldTargetNotDeleted(deletion, sheet_error)
            if sheet_error is not None:
                sheet_error.old_target_deletion = deletion
                sheet_error.channel_deleted = True
                raise sheet_error
            summary = f"{summary}. {deletion.note}"
        elif sheet_error is not None:
            raise sheet_error

        return tag_group, summary

    @staticmethod
    def can_delete_target(guild, tag_group) -> bool:
        """Whether a change to a plain Group may delete *tag_group*'s target: only
        when the group has a Discord category of its own. Otherwise the target's
        channel is the group's only home, so the puzzle is kept."""
        return (guild is not None and bool(tag_group.target_puzzle_id)
                and category_layout.primary_category(guild, tag_group) is not None)

    async def target_chat_used(self, guild, puzzle, *, ignore_message_id=None) -> bool:
        """Whether people have posted in *puzzle*'s channel, for the warning before
        it is deleted (group_chat.has_posts)."""
        channel = guild.get_channel(puzzle.channel_id) if puzzle.channel_id else None
        return channel is not None and await group_chat.has_posts(
            channel, self.bot.user.id, ignore_message_id=ignore_message_id)

    async def group_chat_used(self, guild, tag_group) -> bool:
        """Whether people have posted in *tag_group*'s general chat, for the warning
        before it is deleted. False when it has none."""
        chat = group_chat.channel(guild, tag_group) if guild is not None else None
        return chat is not None and await group_chat.has_posts(chat, self.bot.user.id)

    async def _delete_old_target(self, guild, hunt, old):
        """Delete *old*, already demoted from its group's target, through
        delete_puzzle. Returns ``(OldTargetDeletion, all_gone, sheet_error)``:
        *all_gone* is whether its record, sheet and channel all went;
        *sheet_error* (a SheetRefreshError or None) says another group's sheet is
        stale. Never raises: the caller's change is committed by now, so any other
        failure is logged and told by the OldTargetDeletion."""
        outcome, sheet_error = "deleted", None
        try:
            if await self.delete_puzzle(guild, hunt, old) is False:
                outcome = "channel_failed"
        except SheetRefreshError as exc:
            sheet_error = exc
            if PuzzleJsonDb.get_by_attr(id=old.id) is not None:
                outcome = "failed"      # raised by one of its minis' deletes
            elif exc.channel_deleted is False:
                outcome = "channel_failed"
        except HttpError:
            # Its sheet delete failed before the record went.
            logger.warning("could not delete old target %s's sheet", old.id, exc_info=True)
            outcome = "sheet_failed"
        except Exception:  # noqa: BLE001
            logger.warning("could not delete old target %s", old.id, exc_info=True)
            outcome = "failed"
        return _old_target_deletion(old.name, outcome), outcome == "deleted", sheet_error

    async def _refresh_host_target_glyphs(self, guild, hunt, group_ids):
        """Re-glyph the target puzzle of each group in *group_ids*.

        A member gained or lost, or an edge changed, can flip a host's derived
        kind (``matching.classify_meta``: meta / metameta / capstone), so the
        host's OWN target channel is re-glyphed. Called by the conversions and
        by the tag seams (tag_with_edge, tag_edge_only, untag_from) when given
        a guild; only a name that differs is renamed (needs_rename).

        Best-effort per host: the change is already committed, and a stale
        glyph must not fail it."""
        for group_id in group_ids:
            try:
                group = TagGroupJsonDb.get_by_attr(id=group_id)
                if group is None or not group.target_puzzle_id:
                    continue
                host_target = PuzzleJsonDb.get_by_attr(id=group.target_puzzle_id)
                if host_target is None:
                    continue
                await self._refresh_channel_glyph(guild, hunt, host_target)
            except Exception:  # noqa: BLE001
                logger.warning(
                    "could not refresh host glyph for group %s", group_id, exc_info=True)

    def kept_target_for(self, tag_group) -> "PuzzleData | None":
        """The member of a group with no target that changing its type would
        offer to make the target, or None. The one place that decides it:
        the change-type preview, its route and the bang commands all ask here.

        A member called as the group, or as `!r` names a round's meta ("Plum -
        meta"), by the duplicate-name rule's comparison; the exact name first.
        Never a mini, nor another group's target (make_group_target refuses
        both). None too when a member already holds the `target` edge: the
        promote finishes with that one (_promote_group_to_target)."""
        if tag_group.target_puzzle_id:
            return None
        if any(p.has_edge(tag_group.id, "target")
               for p in PuzzleJsonDb.get_all_from_tag_group(tag_group.id)):
            return None
        name = tag_group.name
        matches = PuzzleJsonDb.find_in_group_by_names(
            tag_group.id, [name, name + CREATE_META_NAME_SUFFIX["Round"]])
        offered = [p for p in matches
                   if not p.mini_of
                   and TagGroupJsonDb.get_by_attr(target_puzzle_id=p.id) is None]
        return min(offered, key=lambda p: (p.name != name, p.id), default=None)

    @pushes_board(matching=True)
    async def convert_tag_group_type(self, guild, hunt, tag_group, new_type, *,
                                     on_target: Literal["keep", "delete"] = "keep",
                                     kept_puzzle_id: "int | None" = None,
                                     new_target: bool = False):
        """Change a TagGroup's type, keyed on the group (not its target puzzle).

        - Targeted group → any type: resolve the target and delegate to
          convert_to_type (which handles retype/re-edge and, for Group, keeping or
          deleting the target per *on_target*).
        - Bare Group → targeted type: the member kept_target_for offers becomes
          the target (make_group_target), else a new one is made.
          *new_target* asks for a new one regardless; *kept_puzzle_id* is the
          puzzle the user was shown and chose. With neither, the offered one.

        A choice (either of the two) that no longer applies — that puzzle is no
        longer the one offered, or the group has gained another target — raises
        RuntimeError("choice_changed") before any change.

        Returns (tag_group, summary). Raises RuntimeError("<code>") on recoverable
        problems."""
        target_id = tag_group.target_puzzle_id
        if target_id:
            if new_target or kept_puzzle_id not in (None, target_id):
                raise RuntimeError("choice_changed")
            target = PuzzleJsonDb.get_by_attr(id=target_id)
            if target is None:
                raise RuntimeError("target_missing")
            return await self.convert_to_type(guild, hunt, target, new_type,
                                              on_target=on_target)
        if new_type == "Group":
            return tag_group, "no change (already a group)"
        kept = None if new_target else self.kept_target_for(tag_group)
        if kept_puzzle_id is not None and (kept is None or kept.id != kept_puzzle_id):
            raise RuntimeError("choice_changed")
        if kept is None:
            return await self._promote_group_to_target(guild, hunt, tag_group, new_type)
        _group, summary, _deletion = await self.make_group_target(
            guild, hunt, tag_group, kept, new_type=new_type)
        return tag_group, summary

    async def _promote_group_to_target(self, guild, hunt, tag_group, new_type):
        """Bare Group → targeted type: create a target puzzle for the group, with a
        channel of its own below the group's general chat, which is left alone. A
        group with no chat stored gets none here (!reconcile makes it).

        If making the target fails, the group is still what it was. Nothing is
        written for the group until there is a target to record with its type.

        Members are re-tagged to the type's default edge (and the source_mode
        reset) only when the type really changes: a group already typed
        *new_type* but left targetless by a failed swap keeps its members'
        tags, as make_group_target does.
        """
        old_type = tag_group.type
        re_edge = old_type != new_type
        # Not committed yet: the new channel's name shows the type.
        tag_group.type = new_type

        # A promote (or a make_group_target) that failed after giving a member
        # the `target` edge but before recording it as the target left that
        # member behind: finish with that one, or asking again would make a
        # second meta (and a second sheet).
        puzzle: Any = next(
            (p for p in PuzzleJsonDb.get_all_from_tag_group(tag_group.id)
             if p.has_edge(tag_group.id, "target")), None)
        created = puzzle is None
        if puzzle is None:
            try:
                puzzle = await self.create_puzzle(
                    guild, hunt, tag_group, tag_group.name, is_meta=True,
                    notifier=self.notifier)
            except Exception:
                tag_group.type = old_type
                raise

        tag_group.target_puzzle_id = puzzle.id
        TagGroupJsonDb.commit(tag_group)
        await self._group_gained_target(hunt, tag_group)

        if not created and getattr(puzzle, "is_minimeta", False):
            # A reused member that has minis held a hidden group: its minis go
            # into this group now, and the hidden one (now empty) goes, so the
            # puzzle is the target of one group only.
            self._rehome_minis(hunt, puzzle)
            self._drop_empty_minimeta_group(puzzle.id)

        if guild is not None:
            await self._tidy_group_category(guild, tag_group, puzzle)
            # The welcome pinned in the chat names the target. (Logs, never raises.)
            await self.notifier.refresh_group_info(guild, hunt, tag_group)

        summary = await self._attach_target(hunt, tag_group, puzzle, new_type,
                                            re_edge=re_edge, gained_target=True)
        category_order.schedule(guild, hunt)
        return tag_group, summary

    def check_group_target(self, tag_group, puzzle, *, new_type=None, old_target="keep"):
        """make_group_target's validation, side-effect free (reads only, no
        writes): the edges call it BEFORE prompting, so a refused puzzle never
        shows the keep/remove/delete choice, and make_group_target re-runs it
        under the locks. Returns ``(final_type, old_target_puzzle_or_None)``.
        Raises ValueError for an unknown *old_target*, else RuntimeError("<code>"):
        not_member, already_target, target_elsewhere, is_mini,
        type_needed, bad_type, target_missing."""
        if old_target not in ("keep", "remove", "delete"):
            raise ValueError(
                f"old_target must be 'keep', 'remove' or 'delete', not {old_target!r}")
        if tag_group.target_puzzle_id and tag_group.target_puzzle_id == puzzle.id:
            raise RuntimeError("already_target")
        if tag_group.id not in (getattr(puzzle, "tags", None) or []):
            raise RuntimeError("not_member")
        # By the owning group, not puzzle.is_target: a failed promote can leave
        # a stale is_target with no owner, and the retry must be allowed.
        owner = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
        if owner is not None and owner.id != tag_group.id:
            raise RuntimeError("target_elsewhere")
        if getattr(puzzle, "mini_of", None):
            raise RuntimeError("is_mini")
        # A bare Group needs a target type ("Group" itself is not one); a
        # typed group with no target (a swap that failed half-way) keeps its
        # stored type when none is given. "Group" on a targeted group is
        # !convert_to_group's job, so it is a bad type here.
        if not tag_group.target_puzzle_id and new_type == "Group":
            raise RuntimeError("type_needed")
        if new_type is not None and new_type not in TARGET_GROUP_TYPES:
            raise RuntimeError("bad_type")
        final_type = new_type or tag_group.type
        if final_type not in TARGET_GROUP_TYPES:
            raise RuntimeError("type_needed")
        old = None
        if tag_group.target_puzzle_id:
            old = PuzzleJsonDb.get_by_attr(id=tag_group.target_puzzle_id)
            if old is None:
                raise RuntimeError("target_missing")
        return final_type, old

    @pushes_board(matching=True)
    async def make_group_target(self, guild, hunt, tag_group, puzzle, *, new_type=None,
                                old_target="keep",
                                ) -> tuple[TagGroupData, str, "OldTargetDeletion | None"]:
        """Make *puzzle*, already a member of *tag_group*, the group's target.

        Promote (a bare Group: *new_type* required) or swap (the group already
        has a target, which is fully demoted to an ordinary puzzle and, per
        *old_target*, kept as a member with the type's default edge ("keep"),
        dropped from the group ("remove"), or dropped and then DELETED through
        delete_puzzle: its channel, sheet and record ("delete"; the one
        destructive choice, which the edges confirm first). The group's type is kept on a swap
        unless *new_type* is given. A swap keeps the other members' tags and the
        group's source_mode (only the target moves, and the roll-up is
        re-rendered for it); they are reset to the type's defaults only when the
        type changes in the same action, and on a bare-Group promote. Unless
        *old_target* is "delete", nothing is deleted or renamed: no puzzle, no
        sheet, no channel; the general chat stays with its history either way.
        Channels may MOVE (best-effort, after the DB steps): the new target's
        into the group's categories when it sits outside them, and on "remove"
        the old target's out of them (to another group of its, else the hunt's
        general category).

        Takes no locks: the caller holds run_group_locked (as for
        convert_tag_group_type). "delete" runs delete_puzzle, which, like the
        standalone delete route, deletes the old target's minis (the caller
        holds their locks: target_minis) and re-renders the other groups it
        feeds, outside the held locks. Returns ``(tag_group, summary,
        deletion)``: *deletion* is None unless "delete" ran against an old
        target, else an OldTargetDeletion saying whether it was deleted (a
        failed delete never fails the committed swap; it is reported there, and
        on a raised SheetRefreshError as its ``old_target_deletion``). Raises
        RuntimeError("<code>") before any change: not_member, already_target,
        target_elsewhere, is_mini, type_needed, bad_type,
        target_missing. After a committed change, raises SheetRefreshError (a
        re-render failed, or any other error from a Sheets or Discord step of
        the demote/promote/attach, e.g. an HttpError or a transport error after
        the retries, chained as its __cause__), but only once every DB step has
        run. The glyph and pin refreshes, the channel moves and the tidy are
        best-effort: logged, never raised."""
        # 1. Validate (no writes; the edges ran the same check before prompting).
        final_type, old = self.check_group_target(tag_group, puzzle, new_type=new_type,
                                                  old_target=old_target)

        # 2. The groups hosting each puzzle besides this one: their target
        # glyphs (meta vs metameta) may change.
        # A puzzle with minis owns a hidden group: read the minis now, before
        # the target is set, and keep the hidden group out of the hosts (it has
        # no Discord object and is about to go).
        minis = PuzzleJsonDb.get_minis(puzzle.id)
        hidden = TagGroupJsonDb.get_minimeta_group(puzzle.id) if minis else None
        host_group_ids = [gid for gid in puzzle.tags
                          if gid != tag_group.id and (hidden is None or gid != hidden.id)]
        if old is not None:
            host_group_ids += [gid for gid in old.tags
                               if gid != tag_group.id and gid not in host_group_ids]

        # Sheets (and Discord) failures are deferred until every DB step has
        # run: anything raised past a committed write would otherwise leave the
        # group targetless, and a retry would see a bare-looking group.
        sheet_error = None
        step_error = None
        # The old target's tab, when its demote failed: !rebuild renders only
        # current targets, so the warning must not promise that it fixes this.
        stale_tab_ids = []

        # 3. Swap: demote the old target (clears target_puzzle_id first). Its
        # DB steps come first; after them its glyph/pin refreshes (Discord) and
        # the tab demote (Sheets, last; skipped for "delete", the tab is about
        # to go with the puzzle, step 8) can raise.
        if old is not None:
            edge = TYPE_DEFAULTS[final_type]["default_edge"] if old_target == "keep" else None
            try:
                await self._demote_group_target(guild, hunt, tag_group, old, edge,
                                                deleting=old_target == "delete")
            except SheetRefreshError as exc:
                sheet_error = exc
            except Exception as exc:  # noqa: BLE001 — deferred to step 11
                # The tab demote is the demote's last step, so it did not run.
                step_error = exc
                if old_target != "delete":
                    stale_tab_ids.append(old.id)

        # 4. The type. Members are re-tagged to the type default (and the
        # source_mode reset) only when the type changes here, which includes
        # every bare-Group promote ("Group" is never a final type); a plain
        # swap, or a retry on a typed group left targetless, keeps every
        # member's tags as they are.
        re_edge = tag_group.type != final_type
        if tag_group.type != final_type:
            tag_group.type = final_type
            TagGroupJsonDb.commit(tag_group)

        # 5. The chosen puzzle's member edges give way to the 'target' self-edge.
        # The self-edge goes in BEFORE the member edges come out, so the puzzle
        # is never a non-member in between (_make_target_in_place's own insert
        # of it is then an idempotent repeat).
        PuzzleJsonDb.tag_puzzle_with_edge(puzzle.id, tag_group.id, "target")
        puzzle.add_edge(tag_group.id, "target")
        for member_edge in list(puzzle.edges_for(tag_group.id) - {"target"}):
            PuzzleJsonDb.delete_tag_edge(puzzle.id, tag_group.id, member_edge)
            puzzle.remove_edge(tag_group.id, member_edge)
        # Whether a Sheets step of THIS group's (new target's) tab failed, as
        # opposed to only the old target's demote.
        group_sheet_failed = False
        try:
            await self._make_target_in_place(hunt, puzzle, tag_group)
        except Exception as exc:  # noqa: BLE001 — deferred to step 11
            step_error = step_error or exc
            group_sheet_failed = True

        # 6. A group whose home is its target's own channel (made by
        # !convert_to_meta: category_id == the target's channel_id) moves home
        # to the new target's channel, committed by _attach_target with the
        # target (so before step 8's delete). Left pointing at the old channel,
        # "delete" would leave it dangling and the group's next puzzle would be
        # created outside the hunt's categories.
        if old is not None and old.channel_id and tag_group.category_id == old.channel_id:
            tag_group.category_id = puzzle.channel_id

        # Record the target, re-edge the members (unless a plain swap), render once.
        summary = ""
        try:
            summary = await self._attach_target(hunt, tag_group, puzzle, final_type,
                                                re_edge=re_edge, gained_target=old is None,
                                                minis=minis)
        except SheetRefreshError as exc:
            sheet_error = sheet_error or exc
        except Exception as exc:  # noqa: BLE001 — deferred to step 11
            step_error = step_error or exc
            group_sheet_failed = True
        if hidden is not None and TagGroupJsonDb.get_minimeta_group(puzzle.id) is None:
            # The hidden group is gone: drop its tag from the copy in hand, or
            # the next commit would write a row against a deleted group.
            puzzle.tag_edges.pop(hidden.id, None)
            if hidden.id in puzzle.tags:
                puzzle.tags.remove(hidden.id)

        # 7. Glyphs and pins: the new target's own, its and the old target's
        # hosts (the old one's own were refreshed by its demote), and the
        # group chat's welcome, which now names the target. Best-effort, each
        # on its own: a failed rename must not skip the delete (step 8).
        for refresh in (
                lambda: self._refresh_channel_glyph(guild, hunt, puzzle),
                lambda: self.notifier.refresh_info(guild, hunt, puzzle),
                lambda: self._refresh_host_target_glyphs(guild, hunt, host_group_ids),
                lambda: self.notifier.refresh_group_info(guild, hunt, tag_group)):
            try:
                await refresh()
            except Exception:  # noqa: BLE001
                logger.warning("make_group_target: a glyph/pin refresh failed for group %s",
                               tag_group.id, exc_info=True)

        # 8. "delete": delete the old target, now an ordinary puzzle outside the
        # group (delete_puzzle refuses a target; step 3 cleared is_target and
        # committed). It runs only here, AFTER the new target is made and
        # attached (steps 5-6, committed), because it is the one irreversible
        # step: done first, a failure later would leave the group targetless
        # with its old target already gone, while done last, a failed delete
        # leaves the new target saved and the old one merely surviving as a
        # loose puzzle. delete_puzzle re-renders the groups the old target still
        # fed (its SheetRefreshError means the delete itself committed, and is
        # folded in with the other deferred Sheets failures). Any other failure
        # does not fail the committed swap: it is logged and reported in the
        # returned OldTargetDeletion.
        deletion = None
        if old is not None and old_target == "delete":
            deletion, _all_gone, delete_error = await self._delete_old_target(
                guild, hunt, old)
            sheet_error = self._merge_sheet_errors(sheet_error, delete_error)

        # 9. Channel placement, best-effort (every DB step has run). "remove":
        # the old target left the group, so its channel leaves the group's
        # categories the way delete_round relocates a kept puzzle (to another
        # group it is tagged to, else the hunt's general category). The new
        # target's channel moves INTO the group if it sits outside it, through
        # the same move_channel_to_owner seam !feeds_only uses (split- and
        # solved-aware). A channel-home group has no category of its own (step 6
        # already re-homed it), so nothing moves in.
        if guild is not None:
            await self._place_make_target_channels(
                guild, hunt, tag_group, puzzle, old if old_target == "remove" else None)
        category_order.schedule(guild, hunt)

        # 10. Tidy the primary category so the new target is pinned on top (under
        # the group's chat) and the old one drops among the puzzles. Best-effort; a split round's
        # categories have no divider and are left alone by tidy_category.
        if guild is not None:
            await self._tidy_group_category(guild, tag_group, puzzle)

        # 11. Everything durable is saved; now surface the Sheets failure. A raw
        # Sheets error becomes a SheetRefreshError ("saved, stale sheet"), so
        # @pushes_board still pushes the committed change and the edges need
        # only the one handler. A failed promote of the new target's tab is
        # retried by !rebuild (its render re-promotes a tableless target tab,
        # compact or plain: _ensure_contribution_table), so the group is named
        # for rebuild; a failed demote of the old one is not, and is named apart.
        if step_error is not None:
            logger.warning("make_group_target: a sheet step failed for group %s",
                           tag_group.id, exc_info=step_error)
            group_ids = list(sheet_error.failed_group_ids) if sheet_error else []
            if group_sheet_failed and tag_group.id not in group_ids:
                group_ids.append(tag_group.id)
            error = SheetRefreshError(
                failed_group_ids=group_ids,
                failed_puzzle_ids=sheet_error.failed_puzzle_ids if sheet_error else (),
                stale_target_tab_ids=stale_tab_ids,
            )
            error.old_target_deletion = deletion
            raise error from step_error
        if sheet_error is not None:
            sheet_error.old_target_deletion = deletion
            raise sheet_error
        return tag_group, summary, deletion

    async def _tidy_group_category(self, guild, tag_group, target):
        """Put *tag_group*'s primary category in order: its chat, its new *target*,
        the rest. Best-effort (logged, never raised); a split group's categories
        have no divider and are left alone by tidy_category."""
        try:
            category = category_layout.primary_category(guild, tag_group)
            if category is None:
                return
            solved_by_channel = PuzzleJsonDb.get_solved_by_channel_ids(
                ch.id for ch in category.text_channels)
            await category_layout.tidy_category(
                guild, category, set(solved_by_channel),
                {cid for cid, solved in solved_by_channel.items() if solved},
                target.channel_id, group_chat.channel_id(guild, tag_group))
        except Exception:  # noqa: BLE001
            logger.warning("could not tidy group %s's category", tag_group.id, exc_info=True)

    async def _place_make_target_channels(self, guild, hunt, tag_group, puzzle, removed):
        """make_group_target's channel moves (step 9): *removed* (the old
        target dropped from the group, or None) out of the group's categories,
        then *puzzle* (the new target) into the group's. Best-effort: a failure
        is logged and never fails the committed change."""
        try:
            owned = {tag_group.category_id} if tag_group.category_id else set()
            owned |= {row.category_id for row in TagGroupCategoryDb.get_for_group(tag_group.id)}
        except Exception:  # noqa: BLE001
            logger.warning("make_group_target: could not read group %s's categories",
                           tag_group.id, exc_info=True)
            return
        if removed is not None and removed.channel_id:
            try:
                channel = guild.get_channel(removed.channel_id)
                if channel is not None and channel.category_id in owned:
                    if not await self._relocate_kept_puzzle(
                            guild, hunt, tag_group, removed, channel, owned):
                        logger.warning("make_group_target: could not move removed old "
                                       "target %s out of group %s", removed.id, tag_group.id)
            except Exception:  # noqa: BLE001
                logger.warning("make_group_target: could not move removed old target %s",
                               removed.id, exc_info=True)
        if not puzzle.channel_id:
            return
        try:
            if category_layout.primary_category(guild, tag_group) is None:
                return   # a channel-home group: no category of its own
            channel = guild.get_channel(puzzle.channel_id)
            if channel is not None and channel.category_id not in owned:
                if not await category_layout.move_channel_to_owner(
                        guild, tag_group, TagGroupCategoryDb, channel, puzzle.solved):
                    logger.warning("make_group_target: could not move new target %s into "
                                   "group %s", puzzle.id, tag_group.id)
        except Exception:  # noqa: BLE001
            logger.warning("make_group_target: could not move new target %s", puzzle.id,
                           exc_info=True)

    async def _attach_target(self, hunt, tag_group, puzzle, new_type, *,
                             re_edge: bool = True, gained_target: bool = False,
                             minis=None) -> str:
        """Record *puzzle* as the group's target, re-edge the members to the type's
        default edge, then set the default source_mode LAST (its render is the only
        one, so the sheet reflects the final membership). Returns the re-edge summary.

        Ordering: the durable re-edge runs before the render that can raise a
        Sheets error; the old promote path rendered (set_source_mode) first.

        ``re_edge=False`` (a target swap with no type change) records the target
        and only re-renders the roll-up for it: the members' tags and the
        group's source_mode are kept as they are. Returns "" then.

        ``gained_target``: the group had no target before (a promote, not a
        swap), so the re-edge also places members that already fed it
        (bulk_re_edge).

        ``minis``: the puzzle's minis, read by the caller before the target was
        set. They are tagged into this group, and the hidden group they held
        is dropped, before the render, so the roll-up lists them."""
        tag_group.target_puzzle_id = puzzle.id
        TagGroupJsonDb.commit(tag_group)
        await self._group_gained_target(hunt, tag_group)
        if minis:
            self._rehome_minis(hunt, puzzle, minis)
            self._drop_empty_minimeta_group(puzzle.id)
        if not re_edge:
            await self.refresh_target(hunt, tag_group)
            return ""
        defaults = TYPE_DEFAULTS[new_type]
        summary = await self.bulk_re_edge(
            tag_group, defaults["default_edge"], hunt, refresh=False,
            gained_target=gained_target)
        await self.set_source_mode(hunt, tag_group, defaults["default_source_mode"])
        return summary

    @staticmethod
    def _merge_sheet_errors(first, second):
        """One SheetRefreshError carrying both errors' failed ids (either may
        be None)."""
        if first is None or second is None:
            return first or second
        return SheetRefreshError(
            failed_group_ids=list(dict.fromkeys(
                [*first.failed_group_ids, *second.failed_group_ids])),
            failed_puzzle_ids=list(dict.fromkeys(
                [*first.failed_puzzle_ids, *second.failed_puzzle_ids])),
            stale_target_tab_ids=list(dict.fromkeys(
                [*first.stale_target_tab_ids, *second.stale_target_tab_ids])),
        )

    async def _demote_group_target(self, guild, hunt, tag_group, target,
                                   edge: "str | None" = "none", *, deleting: bool = False):
        """Demote *target* from *tag_group*'s target to an ordinary puzzle: it
        becomes a member with *edge* (default 'none', a Group's default edge), or,
        with ``edge=None``, leaves the group altogether (make_group_target's
        'remove', and any target about to be deleted). Never
        deletes or renames anything — this path rescues game state, so a real
        puzzle must survive it. DB first, then Sheets/Discord.

        Raises SheetRefreshError (from the untag's host re-render) only after
        every step has run; the tab demote raises whatever it raises.
        ``deleting=True``, for a caller about to delete *target*
        ("delete" in make_group_target and convert_to_type), skips the target's own channel glyph,
        pin and tab demote (all about to go); its is_target is still cleared
        and committed, and its minis are still moved to its hidden group (so
        delete_puzzle finds and deletes them)."""
        host_group_ids = [gid for gid in getattr(target, "tags", []) if gid != tag_group.id]
        # Read before the target is cleared: get_minis finds the minis through
        # this group's target_puzzle_id, and after a swap that is the NEW target.
        minis = PuzzleJsonDb.get_minis(target.id)
        # Its minis leave the surviving group for a hidden group of their own,
        # also when *target* is about to be deleted: delete_puzzle then finds
        # them through that hidden group, deletes them and drops the group.
        # BEFORE the target is cleared: a mini left in a group with no target
        # has no parent, and nothing could find it to finish the move.
        self._rehome_minis(hunt, target, minis, hidden=True)
        tag_group.target_puzzle_id = 0
        TagGroupJsonDb.commit(tag_group)
        sheet_error = None
        if edge is None:
            # untag_from refuses to drop a target's last tag; it is no longer one.
            target.is_target = False
            try:
                await self.untag_from(target, tag_group)
            except SheetRefreshError as exc:
                sheet_error = exc
        else:
            # Add the member edge before dropping the self-edge, so the membership
            # row is never absent in between.
            PuzzleJsonDb.tag_puzzle_with_edge(target.id, tag_group.id, edge)
            target.add_edge(tag_group.id, edge)
            if edge == "feeds" and not target.mini_of:
                # Now a feeder: bare-tag semantics place its answers here. Persisted
                # by the commit in _clear_target_status below.
                place_all(target, tag_group.id, only=False)
                set_puzzle_feeds_nothing(target, False)
            PuzzleJsonDb.delete_tag_edge(target.id, tag_group.id, "target")
            target.remove_edge(tag_group.id, "target")
        await self._clear_target_status(guild, hunt, target, host_group_ids,
                                        refresh_own=not deleting)
        # The group pin before the tab demote, the only Sheets step: a Sheets
        # failure there must not leave the group chat's welcome stale.
        await self.notifier.refresh_group_info(guild, hunt, tag_group)
        if not deleting:
            await self._demote_tab_if_promoted(hunt, target)
            # Its minis' table, now on their hidden group, back straight after
            # the demote stripped it.
            await self._refresh_parent_rollup_safe(hunt, target, "demote target")
        if sheet_error is not None:
            raise sheet_error

    async def collect_subtree_puzzles(self, root_group):
        """The puzzles a runaround (source_mode='subtree') rolls up: every puzzle
        reachable by an unbroken chain of 'feeds' edges up to `root_group`. Solved
        and unsolved feeders both surface — the sheet shows the full structure and
        answers fill in as they solve (matching 'round' mode and minimeta render).

        Starting at the runaround group, take its direct 'feeds' feeders; whenever a
        feeder is itself a group's target puzzle (a meta / meta-meta), descend into
        that group's feeders too — that's "the ones below". Only 'feeds' is ever
        followed: 'informs' (capstone evidence), 'none' (pooled grab-bag) and
        minimeta sub-answers (puzzles with mini_of set) are never surfaced, and the
        group's own target — carrying a 'target' self-edge — is excluded for free.

        A 'feeds' edge graph may legitimately contain cycles (mutual meta-to-meta
        feeding), so a visited-groups set is the cycle guard: each group is walked at
        most once, which guarantees termination without an arbitrary depth cap.
        Edgeless membership counts as 'feeds' (migration-012 default), matching the
        'round'-mode convention in select_rollup_members."""
        all_groups = TagGroupJsonDb.get_all(hunt_id=root_group.hunt_id)
        group_by_target = {g.target_puzzle_id: g for g in all_groups if g.target_puzzle_id}
        seen_ids = set()                       # collected puzzle ids (dedupe output)
        visited_groups = {root_group.id}       # groups already walked (cycle guard)
        puzzles = []
        stack = [root_group]
        while stack:
            group = stack.pop()
            for p in PuzzleJsonDb.get_all_from_tag_group(group.id):
                if p.mini_of is not None:
                    continue                   # minimeta sub-answers belong to their own sheet only
                if not (p.has_edge(group.id, "feeds") or not p.edges_for(group.id)):
                    continue                   # follow 'feeds' only — skip informs / none / target
                if p.id not in seen_ids:
                    seen_ids.add(p.id)         # collect every feeder; answers fill in as they solve
                    puzzles.append(p)
                child = group_by_target.get(p.id)
                if child is not None and child.id not in visited_groups:
                    visited_groups.add(child.id)
                    stack.append(child)        # this feeder is a meta — descend into its feeders
        return puzzles

    async def _announce_to_fed(self, guild, puzzle, kind, old, new, *, answer=None,
                               targets=None):
        """Announce an answer change in the channel of every puzzle `puzzle` feeds
        (a mini's minimeta included; informs-only links stay quiet). Best-effort:
        the answer change is already committed, so a failure here is only logged.
        `answer` is the one answer added or taken back, passed on only when
        known (a '/' can be part of an answer, so the strings can't say).
        `targets`, when given, replaces feeds_targets(puzzle): the metas a new
        answer is placed on (empty: announce nowhere)."""
        try:
            if targets is None:
                targets = feeds_targets(puzzle)
            if targets:
                extra = {"answer": answer} if answer is not None else {}
                await self.notifier.feeder_answer_changed(guild, puzzle, targets, kind, old, new,
                                                          **extra)
        except Exception:
            logger.exception("Failed to announce %s answer change for puzzle %s", kind, puzzle.id)

    async def _enter_solved(self, guild, hunt, puzzle):
        """Side effects of entering the solved state, after the status/solution are
        committed and announced: archive a mini thread, refresh the metas, move the
        sheet to the solved spreadsheet, commit. Returns (failed_group_ids,
        failed_puzzle_ids) for the caller to raise as SheetRefreshError."""
        # M8: archive the mini-puzzle thread on solve.
        if puzzle.mini_of is not None and guild is not None:
            thread = guild.get_channel_or_thread(puzzle.channel_id)
            if thread is not None:
                try:
                    await thread.edit(archived=True)
                except Exception:
                    logger.exception("Failed to archive mini-puzzle thread %s on solve", puzzle.channel_id)

        # Order matters because roll-ups link each name to its sheet, and the
        # archive below moves the puzzle's tab to the solved spreadsheet under a
        # new id -- any puzzle's, a target puzzle's included (1g). So every
        # roll-up is rendered after the move is committed: the ones this puzzle
        # feeds need its new link, and its OWN (the group it is the target of)
        # lives on the moved tab and records that tab. Only the group's solved
        # stamp happens here, whatever the render does later.
        failed_group_ids = []
        failed_puzzle_ids = []
        deferred_targets = []
        for tag in puzzle.tags:
            target_group = TagGroupJsonDb.get_by_attr(id=tag)
            deferred_targets.append((tag, target_group))
            if target_group and target_group.target_puzzle_id == puzzle.id:
                target_group.solve_time = datetime.datetime.now(tz=pytz.UTC)
                target_group.status = "solved"   # M6: a group is solved when its meta is
                TagGroupJsonDb.commit(target_group)
        # The parent's hidden group (never in puzzle.tags) is solved with it, at
        # the puzzle's own solve_time (set by the caller before this runs): the
        # two are compared exactly by migration 079's CHECK.
        hidden = TagGroupJsonDb.get_minimeta_group(puzzle.id)
        if hidden is not None:
            hidden.solve_time = puzzle.solve_time
            hidden.status = "solved"
            TagGroupJsonDb.commit(hidden)

        moved_from = (puzzle.google_page_id, puzzle.on_solved_sheet)
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None:
            # Failure isolation (matches the meta-refresh loop above): a Sheets
            # failure here must not skip the second commit or
            # board push below — the solve is already committed as applied, so an
            # uncaught raise here would incorrectly present it as failed while
            # leaving the DB out of sync with what did/didn't move to the archive.
            try:
                if sheet_location.in_group_file(puzzle):
                    await self._solve_in_group_file(gsheet_cog, hunt, puzzle)
                elif self._mini_marks_in_place(hunt, puzzle):
                    # A mini's tab stays beside its parent's (see sync_minis_side),
                    # after the minis still unsolved.
                    await gsheet_cog.mark_solved_in_place(
                        puzzle, **await self._mini_block_index(gsheet_cog, puzzle, solved=True))
                elif self._defers_solve_move(hunt, puzzle):
                    # The solve delay: everything is written on the tab where
                    # it is, and it crosses to the solved spreadsheet later
                    # (bot/cogs/sheet_moves.py), so its link works meanwhile.
                    await gsheet_cog.move_puzzle_to_solved_sheet(puzzle, defer_move=True)
                    self._schedule_solve_move(hunt, puzzle)
                    # Its subpuzzles' tabs go to the end with it, so the block
                    # stays together while it waits (as in a group's file).
                    followers = self._block_followers(puzzle)
                    if followers:
                        await gsheet_cog.move_tabs_to_index(
                            gsheet_cog.spreadsheet_of(puzzle), followers)
                else:
                    # Files hunt: the cog needs the hunt's folders. Passed only
                    # then, so a tab hunt's call keeps its old shape.
                    await gsheet_cog.move_puzzle_to_solved_sheet(
                        puzzle, **self._own_file_kw(hunt, puzzle))
            except Exception:
                logger.exception("solve: failed to archive spreadsheet for puzzle %s", puzzle.id)
                failed_puzzle_ids.append(puzzle.id)

        PuzzleJsonDb.commit(puzzle)
        for sheet in puzzle.additional_sheets:
            SheetsJsonDb.commit(sheet)
        self._schedule_own_matching_after_move(hunt, puzzle)
        self._schedule_minis_side_after(hunt, puzzle)

        # Every roll-up, now that the tab's post-move location is committed (a
        # failed move leaves the live tab in place, still linkable). Failure
        # isolation: attempt each, badge any that fail, and keep going.
        for tag, target_group in deferred_targets:
            try:
                await self.refresh_target(hunt, target_group)
            except Exception:
                failed_group_ids.append(tag)

        # M8: a solved mini rolls up onto its parent's table (the group its
        # subpuzzle tag points into), after the move for the same link reason.
        # Best-effort: the badge records staleness; a failure here must not block
        # or fail the solve (minis don't gate the round-meta SheetRefreshError toast).
        if puzzle.mini_of is not None:
            parent = PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)
            if parent is not None:
                try:
                    await self.refresh_parent_rollup(hunt, parent)
                except Exception:
                    logger.exception("solve: minimeta rollup refresh failed for parent %s",
                                     puzzle.mini_of)

        await self._refresh_links_to_moved(hunt, puzzle, moved_from)
        if sheet_location.in_group_file(puzzle):
            await self._settle_group_file_folder(hunt, puzzle.google_sheet_id)
        if puzzle.is_target:
            category_order.schedule(guild, hunt)
        return failed_group_ids, failed_puzzle_ids

    # -- The solve delay (sheet engine stage 0) ---------------------------------
    #
    # A solved tab that would cross to the solved spreadsheet changes its link,
    # and people are often still in it. So the solve writes on the tab where it
    # is and records a move in sheet_moves, due solve_move_delay() later; the
    # worker (bot/cogs/sheet_moves.py) carries it across, and an unsolve before
    # then cancels it. A file moving to the Solved folder keeps its link and is
    # not delayed.

    def _defers_solve_move(self, hunt, puzzle) -> bool:
        """Does solving *puzzle* change its sheet's link? Its tab is in the
        hunt's spreadsheet and the hunt has a solved spreadsheet to send it to.
        Not a files hunt (the file moves folder, same link), not a mini (it
        stays beside its parent), not a tab that is already across."""
        return (not sheet_location.in_own_file(hunt, puzzle)
                and bool(getattr(hunt, "solved_sheet_id", ""))
                and puzzle.mini_of is None
                and not puzzle.on_solved_sheet)

    def _schedule_solve_move(self, hunt, puzzle) -> None:
        """Record *puzzle*'s delayed move to the solved spreadsheet. Never
        raises: the solve is already applied, and a move that was not recorded
        leaves the tab, green, on the live spreadsheet (logged)."""
        try:
            solved_at = puzzle.solve_time or datetime.datetime.now(tz=pytz.UTC)
            SheetMovesDb.schedule(
                hunt.id, puzzle.id, sheet_moves.SOLVE, hunt.google_sheet_id or "",
                str(puzzle.google_page_id or ""), solved_at + sheet_moves.solve_move_delay())
        except Exception:
            logger.exception("solve: could not schedule the move of puzzle %s to the "
                             "solved spreadsheet; its tab stays on the live one", puzzle.id)

    def _cancel_solve_move(self, puzzle) -> None:
        """An unsolve: the tab must not cross later. Never raises (the worker
        also refuses to move a puzzle that is no longer solved)."""
        try:
            SheetMovesDb.cancel_pending(puzzle.id, sheet_moves.SOLVE,
                                        datetime.datetime.now(tz=pytz.UTC))
        except Exception:
            logger.exception("unsolve: could not cancel the pending move of puzzle %s",
                             puzzle.id)

    async def apply_due_solve_move(self, row, now):
        """Carry a solved puzzle's tabs to the solved spreadsheet: *row* is its
        due sheet_moves row (SheetMovesDb.due), *now* the time to record.

        The caller holds puzzle_lock(row["puzzle_id"]) (the worker,
        bot/cogs/sheet_moves.py); this takes no lock. Everything is decided
        again here from the puzzle as it is now, so a row that no longer applies
        (puzzle or hunt gone, hunt archived, unsolved since, no solved
        spreadsheet, not a tab of the hunt's spreadsheet) is cancelled and a
        puzzle already across is closed as done, both without a Sheets call.

        Whatever landed is committed even when a later tab failed. A failure
        leaves the row pending, due again after sheet_moves.retry_gap; after
        MAX_ATTEMPTS it is cancelled. Returns the puzzle when any of its tabs
        moved (the caller then runs after_solve_move, outside the lock), else
        None. Never raises."""
        move_id = row["id"]
        try:
            puzzle = PuzzleJsonDb.get_by_attr(id=row["puzzle_id"])
            hunt = HuntJsonDb.get_by_attr(id=row["hunt_id"])
            if (puzzle is None or hunt is None or getattr(hunt, "archived", False)
                    or not puzzle.solved or not hunt.solved_sheet_id
                    or puzzle.google_sheet_id or puzzle.mini_of is not None
                    or not puzzle.google_page_id):
                SheetMovesDb.mark_cancelled(move_id, now)
                return None
            tabs = [puzzle, *[s for s in puzzle.additional_sheets
                              if len(str(s.google_page_id or "")) > 0]]

            def across():
                return all(bool(t.on_solved_sheet) for t in tabs)
            if across():
                SheetMovesDb.mark_done(move_id, hunt.solved_sheet_id,
                                       str(puzzle.google_page_id), now)
                return None
            gsheet_cog = self._gsheet_cog(hunt)
            before = [(t.google_page_id, bool(t.on_solved_sheet)) for t in tabs]
            failed = gsheet_cog is None

            def save(tab):
                # A tab has landed under a new page id and its original is
                # deleted: save it now, not after the last tab, so a restart in
                # between cannot leave the database naming a tab that is gone.
                if tab is puzzle:
                    PuzzleJsonDb.commit(puzzle)
                else:
                    SheetsJsonDb.commit(tab)
            if gsheet_cog is not None:
                try:
                    # repeatable: this move is tried again after a failure, so a
                    # failed try removes its own copy from the solved spreadsheet.
                    await gsheet_cog.move_tabs_to_side(puzzle, True, repeatable=True,
                                                       on_landed=save)
                except Exception:
                    logger.exception("solve move %s: puzzle %s did not finish moving to "
                                     "the solved spreadsheet", move_id, puzzle.id)
                    failed = True
                finally:
                    # Belt and braces: every tab again, whatever happened above
                    # (as sync_minis_side).
                    PuzzleJsonDb.commit(puzzle)
                    for sheet in puzzle.additional_sheets:
                        SheetsJsonDb.commit(sheet)
            moved = before != [(t.google_page_id, bool(t.on_solved_sheet)) for t in tabs]
            try:
                if not failed and across():
                    SheetMovesDb.mark_done(move_id, hunt.solved_sheet_id,
                                           str(puzzle.google_page_id), now)
                elif int(row.get("attempts") or 0) + 1 >= sheet_moves.MAX_ATTEMPTS:
                    logger.error("solve move %s: giving up on puzzle %s after %s tries; "
                                 "tabs still on the live spreadsheet stay there",
                                 move_id, puzzle.id, sheet_moves.MAX_ATTEMPTS)
                    SheetMovesDb.mark_cancelled(move_id, now)
                else:
                    SheetMovesDb.retry_at(
                        move_id, now + sheet_moves.retry_gap(int(row.get("attempts") or 0)))
            except Exception:
                logger.exception("solve move %s: could not record the outcome", move_id)
            return puzzle if moved else None
        except Exception:
            logger.exception("solve move %s: failed", move_id)
            return None

    async def after_solve_move(self, puzzle) -> None:
        """A delayed solve move has given *puzzle*'s tabs new page ids on the
        solved spreadsheet: bring everything that links to them up to date. The
        same follow-ups a solve ran when it moved the tab itself (_enter_solved),
        plus the board and the pin, which carry the sheet link. Call it AFTER
        releasing the puzzle's lock: it schedules sync_minis_side, which takes
        the minis' locks. Best effort, each step on its own; never raises."""
        try:
            hunt = HuntJsonDb.get_by_attr(id=puzzle.hunt_id)
        except Exception:
            logger.exception("after solve move: no hunt for puzzle %s", puzzle.id)
            return
        if hunt is None:
            return

        async def step(what, run):
            try:
                result = run()
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                logger.exception("after solve move of puzzle %s: %s failed", puzzle.id, what)

        # First, before the slow link and roll-up work: tabs still open on the
        # old address are sent on (stage 3). Google Sheets hops an open browser
        # tab to a neighbour the moment its tab is deleted, and the extension
        # only follows a tab that left the old address in the last few seconds.
        await step("open tabs", lambda: self.notifier.sheet_moved(hunt, [puzzle.id]))
        await step("matching tab", lambda: self._schedule_own_matching_after_move(hunt, puzzle))
        await step("minis", lambda: self._schedule_minis_side_after(hunt, puzzle))
        for tag in list(puzzle.tags or []):
            async def refresh(tag=tag):
                group = TagGroupJsonDb.get_by_attr(id=tag)
                if group is not None:
                    await self.refresh_target(hunt, group)
            await step(f"roll-up of group {tag}", refresh)
        if puzzle.mini_of is not None:
            async def parent_rollup():
                parent = PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)
                if parent is not None:
                    await self.refresh_parent_rollup(hunt, parent)
            await step("parent roll-up", parent_rollup)

        async def links():
            feeders = self._feeders_of(puzzle)
            if feeders:
                await self.refresh_header_links(hunt, feeders)
        await step("feeders' links", links)
        await step("board", lambda: self.notifier.board_changed(hunt))

        async def pin():
            guild = voice._guild_for_hunt(self.bot, hunt)
            if guild is not None:
                await self.notifier.refresh_info(guild, hunt, puzzle)
        await step("pin", pin)

    # -- Moving a tab between spreadsheets (sheet engine stage 3) ----------------
    #
    # One primitive for every move that is not a solve move: a puzzle's tab, with
    # its block, from the spreadsheet it is in to another. Google Sheets cannot
    # move a tab between spreadsheets, so it is copy, re-point, then delete, and
    # every tab gets a new id. The old place keeps a stub for an hour (a pending
    # sheet_moves row the worker removes), and a done row per puzzle says where
    # its old address went (the by-sheet lookup reads those).

    async def move_block(self, hunt, puzzle, to_kind: str, to_sheet_id: "str | None" = None,
                         *, now=None) -> dict:
        """Move *puzzle*'s tab and its block to another spreadsheet.

        *to_kind* is a sheet_location FILE_ kind: FILE_HUNT (the hunt's own
        spreadsheet), FILE_OWN (a file of the puzzle's own: the one it left
        inside the last hour if its stub is still there, else a new one), or
        FILE_GROUP with *to_sheet_id* (a group's file; stage 4 is its caller).

        The block is the puzzle's main tab, its extra sheets, and each
        subpuzzle's main tab and extras. Leaving a file of its own, every other
        tab in the file goes too (a solver's, not yet recorded).

        Returns {"ok": True, "moved": [puzzle ids], "url": the new link}, or
        {"ok": False, "reason": ...} having changed nothing: "mini" (it moves
        with its parent), "solved" and "on_solved_sheet" (stage 4's rules),
        "no_sheet", "no_folder", "already_there", "sheets_error" (a copy failed;
        the copies made were removed), "not_saved" (the new ids could not be
        saved; the old ones were put back and the copies removed).

        The caller holds the locks of with_minis_lock_ids(puzzle.id), and runs
        after_block_move once it has released them. This takes no lock.

        ORDER MATTERS, for a restart between any two steps:
          1. copy every tab; nothing is saved until all have landed
          2. save the stub row, which lists the original tabs: the worker then
             knows what is left to clear, whatever happens. If it can't be
             saved nothing has moved ("not_saved"). A restart before step 3
             leaves a row for a move that never landed; the worker sees that
             the originals are still in use and cancels it (_work_stub)
          3. save the new ids (the database must never name a tab that is
             gone), then record where the old addresses went
          4. clear the old place, last: write the stub, delete the originals.
             One that was typed in since step 1 is copied across again first
             (_keep_late_edits)
        Step 4 is _clear_old_place, the same job the worker does. If it does
        not finish here (a failure, a restart) the worker finishes it on its
        next tick, and no file is deleted until it has (rule agreed with the
        user, 2026-12-24). The move has happened either way."""
        now = now or datetime.datetime.now(tz=pytz.UTC)

        def refuse(reason):
            return {"ok": False, "reason": reason}
        if puzzle.mini_of is not None:
            return refuse("mini")
        from_id = puzzle.google_sheet_id or hunt.google_sheet_id or ""
        from_kind = sheet_location.file_kind(
            hunt, puzzle, SheetFilesDb.kind_of(hunt.id, puzzle.google_sheet_id))
        own = sheet_location.FILE_OWN
        # A solved puzzle moves only when its group is collected: out of a file
        # of its own, into the group's, where its tabs go to the end (stage 4).
        if puzzle.solved and not (to_kind == sheet_location.FILE_GROUP and from_kind == own):
            return refuse("solved")
        if puzzle.on_solved_sheet:
            return refuse("on_solved_sheet")
        if not puzzle.google_page_id:
            return refuse("no_sheet")
        to_id = ""
        if to_kind == sheet_location.FILE_HUNT:
            to_id = hunt.google_sheet_id or ""
        elif to_kind == own:
            if from_kind == own:
                return refuse("already_there")
            if not hunt.drive_folder_id:
                return refuse("no_folder")
        elif to_kind == sheet_location.FILE_GROUP:
            to_id = to_sheet_id or ""
        else:
            raise ValueError(f"move_block: unknown destination kind {to_kind!r}")
        if to_kind != own and (not to_id or to_id == from_id):
            return refuse("already_there" if to_id else "no_sheet")
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None or not from_id:
            return refuse("no_sheet")

        # A stub of this puzzle's still standing in the destination: the move is
        # an undo. Its own old file is reused (the original link works again);
        # in a shared file the stub tab simply goes. An old file that is not
        # clear yet still holds the old tabs, so it is not reused.
        stubs = SheetMovesDb.pending_stubs(puzzle.id)
        if to_kind == own:
            undone = next((s for s in stubs if s["from_kind"] == own and s["from_page_id"]
                           and not sheet_moves.old_pages(s)), None)
            if undone is not None:
                to_id = undone["from_sheet_id"]
        else:
            undone = next((s for s in stubs if s["from_kind"] != own
                           and s["from_sheet_id"] == to_id), None)

        minis = list(PuzzleJsonDb.get_minis(puzzle.id) or [])
        owners = [puzzle, *minis]
        try:
            source = (await gsheet_cog.sheet_list(from_id))["sheets"]
        except Exception:
            logger.exception("move_block: could not read %s for puzzle %s", from_id, puzzle.id)
            return refuse("sheets_error")
        titles = {str(s["properties"]["sheetId"]): s["properties"]["title"] for s in source}
        main_page = str(puzzle.google_page_id)
        if main_page not in titles:
            return refuse("no_sheet")
        # Main tab first, so tab names are taken in a stable order.
        block: list = []
        for owner in owners:
            block.append((owner, str(owner.google_page_id or "")))
            block.extend((extra, str(extra.google_page_id or ""))
                         for extra in owner.additional_sheets)
        recorded = {page for _, page in block}
        if from_kind == own:
            block.extend((None, page) for page in titles if page not in recorded)
        for obj, page in block:
            if page and page not in titles:
                logger.warning("move_block: tab %s of puzzle %s is not in %s; left behind",
                               page, puzzle.id, from_id)
        block = [(obj, page) for obj, page in block if page in titles]

        # 1. Copy.
        template = None
        copies: list = []            # (object or None, old page, new page)

        async def remove_copies():
            """Back to "the originals only". Each copy on its own: one that
            will not go must not keep the rest."""
            if template is not None:
                try:
                    await gsheet_cog.delete_file(to_id)
                except Exception:
                    logger.exception("move_block: could not delete the new file %s of "
                                     "puzzle %s", to_id, puzzle.id)
                return
            for _, _, new_page in copies:
                try:
                    await gsheet_cog.delete_sheet_tab(new_page, to_id)
                except Exception:
                    logger.exception("move_block: could not remove the copy %s of puzzle %s "
                                     "from %s", new_page, puzzle.id, to_id)
        try:
            # Before the first copy: an edit that lands during the copying must
            # show as a difference.
            prints = await gsheet_cog.tab_fingerprints(from_id, [page for _, page in block])
            if to_kind == own and undone is None:
                to_id, template = await gsheet_cog.new_empty_file(
                    puzzle.name, hunt.drive_folder_id)
            # Where the block goes. A file of its own: from the front. A group's
            # file: before the first solved puzzle's tabs (a solved block, and
            # a file with none solved: the end). The hunt's spreadsheet: the end.
            first = 0 if to_kind == own else None
            if to_kind == sheet_location.FILE_GROUP and not puzzle.solved:
                first = await self._group_file_index_for(gsheet_cog, hunt, to_id, puzzle)
            for position, (obj, page) in enumerate(block):
                new_page = await gsheet_cog.copy_tab(
                    page, titles[page], from_id, to_id,
                    index=None if first is None else first + position)
                copies.append((obj, page, new_page))
        except Exception:
            logger.exception("move_block: puzzle %s did not finish copying to %s; undoing",
                             puzzle.id, to_id)
            await remove_copies()
            return refuse("sheets_error")

        # 2. The stub row: the original tabs, due to go now.
        gone_at = now + sheet_moves.stub_life()
        originals = sheet_moves.page_entries(prints)
        stub = {"id": None, "hunt_id": hunt.id, "puzzle_id": puzzle.id,
                "kind": sheet_moves.STUB, "from_sheet_id": from_id, "from_page_id": "",
                "from_kind": from_kind, "old_pages": originals, "due_at": gone_at,
                "attempts": 0}
        try:
            stub["id"] = SheetMovesDb.schedule(
                hunt.id, puzzle.id, sheet_moves.STUB, from_id, "", gone_at,
                from_kind=from_kind, replace=False, old_pages=originals, clear_at=now)
        except Exception:
            logger.exception("move_block: could not save the clean-up of puzzle %s; not moving "
                             "it", puzzle.id)
            await remove_copies()
            return refuse("not_saved")

        # 3. Re-point and save: only what landed. A tab that was not in the
        # source keeps the address it had.
        stored = "" if to_kind == sheet_location.FILE_HUNT else to_id
        old_main = {owner.id: str(owner.google_page_id or "") for owner in owners}
        landed = {id(obj) for obj, _, _ in copies if obj is not None}
        before = [(obj, obj.google_page_id, obj.google_sheet_id)
                  for obj, _, _ in copies if obj is not None]
        for obj, _, new_page in copies:
            if obj is not None:
                obj.google_page_id = str(new_page)
                obj.google_sheet_id = stored
        saved: list = []                 # (commit, object), in the order saved

        def save(commit, obj):
            if id(obj) in landed:
                commit(obj)
                saved.append((commit, obj))
        try:
            for owner in owners:
                save(PuzzleJsonDb.commit, owner)
                for extra in owner.additional_sheets:
                    save(SheetsJsonDb.commit, extra)
        except Exception:
            logger.exception("move_block: could not save the new tabs of puzzle %s; "
                             "putting the old ones back", puzzle.id)
            for obj, page, sheet in before:
                obj.google_page_id, obj.google_sheet_id = page, sheet
            put_back = True
            for commit, obj in saved:
                try:
                    commit(obj)
                except Exception:
                    put_back = False
                    logger.exception("move_block: %s still names its copy in %s",
                                     getattr(obj, "id", obj), to_id)
            try:
                SheetMovesDb.mark_cancelled(stub["id"], now)
            except Exception:
                logger.exception("move_block: could not cancel stub %s; the worker will, as "
                                 "its tabs are still in use", stub["id"])
            # The database must never name a tab that is gone: the copies only
            # go once nothing saved points at them.
            if put_back:
                await remove_copies()
            else:
                logger.error("move_block: the copies of puzzle %s in %s are left in place",
                             puzzle.id, to_id)
            return refuse("not_saved")
        for owner in owners:
            if id(owner) in landed:
                owner.shared_file = to_kind == sheet_location.FILE_GROUP
        _sync_sheet_files(hunt)
        new_url = sheet_location.puzzle_location(hunt, puzzle).url
        try:
            for owner in owners:
                if id(owner) in landed:
                    SheetMovesDb.record_done(
                        hunt.id, owner.id, sheet_moves.MOVE, from_id, old_main[owner.id],
                        from_kind, to_id, str(owner.google_page_id), now)
        except Exception:
            logger.exception("move_block: could not record the old address of puzzle %s",
                             puzzle.id)

        # 4. The old place: a stub, then the originals go. The worker finishes
        # this if it does not finish here.
        try:
            stub_page = await self._clear_old_place(hunt, gsheet_cog, stub, puzzle,
                                                    listing=source)
            SheetMovesDb.cleared(stub["id"], stub_page)
        except Exception:
            logger.exception("move_block: old tabs of puzzle %s are still in %s; "
                             "the worker will remove them", puzzle.id, from_id)

        # The new place: drop what was only holding it open.
        if template is not None:
            try:
                await gsheet_cog.finish_empty_file(to_id, template)
            except Exception:
                logger.exception("move_block: could not trim %s after moving puzzle %s in",
                                 to_id, puzzle.id)
        if undone is not None:
            # The stub left here when the puzzle moved out goes now. It is made
            # due first, so the worker removes it if this try fails.
            try:
                SheetMovesDb.bring_forward(undone["id"], now)
                await self._work_stub(hunt, {**undone, "due_at": now}, now)
            except Exception:
                logger.exception("move_block: the stub of puzzle %s is still in %s",
                                 puzzle.id, to_id)
        return {"ok": True, "moved": [owner.id for owner in owners], "url": new_url}

    async def _clear_old_place(self, hunt, gsheet_cog, row, puzzle, *, listing=None):
        """Clear the old place of a move: *row* is its stub row, whose
        old_pages are the original tabs still there. Leave the stub if it is
        not there yet, then delete the originals. Returns the stub's page id
        ('' when there is none). Raises when it could not finish; nothing it
        did needs undoing, and running it again carries on.

        The one job move_block and the worker (_work_stub) both run. It looks
        at the spreadsheet as it is (*listing* saves the read when the caller
        has one), so tabs already gone, a stub already written and a file
        already deleted are all fine. The stub goes in BEFORE the originals
        come out: a spreadsheet cannot be emptied, and nobody should find the
        tab gone with nothing in its place. *puzzle* None (it was deleted)
        leaves no stub: there is nowhere to send anyone. In a file of its own
        the old tabs then stay for the caller to delete with the file."""
        sheet_id = row["from_sheet_id"]
        own_file = row.get("from_kind") == sheet_location.FILE_OWN
        if listing is None:
            try:
                listing = (await gsheet_cog.sheet_list(sheet_id))["sheets"]
            except HttpError as error:
                if getattr(error.resp, "status", None) == 404:
                    return ""                  # the file is gone, and its tabs with it
                raise
        present = {str(s["properties"]["sheetId"]): s["properties"] for s in listing}
        stub_page = str(row.get("from_page_id") or "")
        if stub_page not in present:
            stub_page = ""
        old = [page for page in sheet_moves.old_pages(row) if page in present]
        if not old:
            return stub_page
        if not stub_page and puzzle is not None:
            new_url = sheet_location.puzzle_location(hunt, puzzle).url
            if own_file:
                written = await gsheet_cog.write_stub_tab(
                    sheet_id, "Moved", puzzle.name, new_url, row["due_at"], index=0)
            else:
                written = await gsheet_cog.write_stub_tab(
                    sheet_id, f"Moved: {puzzle.name}", puzzle.name, new_url, row["due_at"],
                    index=present[old[0]].get("index"))
            # Saved at once: a failure below must not write a second stub.
            if row.get("id") is not None:
                SheetMovesDb.set_from_page(row["id"], written)
            stub_page = str(written)
        if own_file and not stub_page:
            return ""
        if puzzle is not None:
            await self._keep_late_edits(hunt, gsheet_cog, row, puzzle, present, old)
        await gsheet_cog.delete_tabs(sheet_id, old)
        return stub_page

    async def _keep_late_edits(self, hunt, gsheet_cog, row, puzzle, present, old) -> None:
        """Work typed into an old tab after the move began is not in its copy
        (review 2026-12-27; user: keep both versions). Each such tab is copied
        again, as "<tab> (edited during move)", right after the puzzle's own
        tab, for someone to merge. Raises when it can't tell or can't copy:
        the old tabs then stay for the worker's next try. What is typed between
        this check and the delete, about a second, is still lost."""
        prints = sheet_moves.old_prints(row)
        checked = [page for page in old if prints.get(page)]
        if not checked:
            return                    # a row from before fingerprints were kept
        now = await gsheet_cog.tab_fingerprints(row["from_sheet_id"], checked)
        edited = [page for page in checked if now[page] != prints[page]]
        if not edited:
            return
        home = sheet_location.puzzle_location(hunt, puzzle)
        here = next((s["properties"]["index"]
                     for s in (await gsheet_cog.sheet_list(home.spreadsheet_id))["sheets"]
                     if str(s["properties"]["sheetId"]) == str(home.page_id)), None)
        for page in edited:
            logger.warning("tab %s of puzzle %s was edited while it moved; keeping that version "
                           "in %s", page, puzzle.id, home.spreadsheet_id)
            await gsheet_cog.copy_tab(
                page, f"{present[page]['title']} (edited during move)", row["from_sheet_id"],
                home.spreadsheet_id, index=None if here is None else here + 1)
            # Saved at once: a failure below must not copy it a second time.
            prints[page] = now[page]
            row["old_pages"] = sheet_moves.page_entries(prints)
            SheetMovesDb.set_old_pages(row["id"], row["old_pages"])

    @staticmethod
    def _still_in_use(hunt, sheet_id, pages) -> list:
        """Those of *pages*, tabs of *sheet_id*, that a puzzle or an extra
        sheet of *hunt* names as its own now."""
        named = set()
        for puzzle in PuzzleJsonDb.get_all_from_hunt(hunt.id):
            places = [sheet_location.puzzle_location(hunt, puzzle)]
            places.extend(sheet_location.additional_sheet_location(hunt, extra)
                          for extra in puzzle.additional_sheets or [])
            named.update(str(p.page_id) for p in places if p.spreadsheet_id == sheet_id)
        return [page for page in pages if page in named]

    @staticmethod
    def _pending_stub_places(hunt) -> tuple:
        """(files, tabs) holding a stub of *hunt*'s that has not been removed
        yet: the ids of old own files, and in shared files the page ids of stub
        tabs and of old tabs the worker has still to remove. Reconcile expects
        them all (an old tab is not an orphan to adopt: its puzzle has moved).
        Raises if the store cannot be read."""
        files, tabs = set(), set()
        for row in SheetMovesDb.pending_stubs_in_hunt(hunt.id) or []:
            if row["from_kind"] in (sheet_location.FILE_OWN, sheet_location.FILE_RETIRED):
                files.add(row["from_sheet_id"])
                continue
            if row["from_page_id"]:
                tabs.add(str(row["from_page_id"]))
            tabs.update(sheet_moves.old_pages(row))
        return files, tabs

    async def apply_due_stub(self, row, now) -> None:
        """Work a due stub row: *row* as it is NOW (the worker reads it again
        under the lock). The caller holds puzzle_lock(row["puzzle_id"]); this
        takes no lock. See _work_stub. Never raises."""
        try:
            hunt = HuntJsonDb.get_by_attr(id=row["hunt_id"])
            if hunt is None:
                SheetMovesDb.mark_cancelled(row["id"], now)
                return
            await self._work_stub(hunt, row, now)
        except Exception:
            logger.exception("stub %s: failed", row.get("id"))

    async def _work_stub(self, hunt, row, now) -> None:
        """What a stub row has left to do, in two steps.

        1. While it lists old tabs (old_pages): clear the old place
           (_clear_old_place). This is the step move_block did not finish, and
           it does not wait for the hour.
        2. When the hour is up, or the puzzle is gone, or it has moved back
           in: remove the stub. A stub in a file of the puzzle's own (from_kind
           "own") takes the whole file with it, deleted; so does one in a
           retired group's file (from_kind "retired"), which goes to the bin
           instead, because more than notes may be in it; anywhere else only
           the stub tab goes.

        A file is deleted only after step 1 has finished. Everything is decided
        again from the database as it is now: the hunt's own and solved
        spreadsheets are never deleted (the row is cancelled), and in a file a
        puzzle names again only the stub tab goes. A tab or file already gone
        counts as done. A failure in either step leaves the row pending, tried
        again after sheet_moves.retry_gap and cancelled after MAX_ATTEMPTS; a
        row cancelled in step 1 leaves the file where it is."""
        move_id = row["id"]
        sheet_id = row.get("from_sheet_id") or ""
        retired = row.get("from_kind") == sheet_location.FILE_RETIRED
        # Does this row take the whole file with it, once nothing names it?
        takes_file = retired or row.get("from_kind") == sheet_location.FILE_OWN
        if not sheet_id:
            SheetMovesDb.mark_cancelled(move_id, now)
            return
        if takes_file and sheet_id in (hunt.google_sheet_id, hunt.solved_sheet_id):
            logger.warning("stub %s: %s is the hunt's own; not deleted", move_id, sheet_id)
            SheetMovesDb.mark_cancelled(move_id, now)
            return
        puzzle = (PuzzleJsonDb.get_by_attr(id=row["puzzle_id"])
                  if row.get("puzzle_id") is not None else None)
        gsheet_cog = self._gsheet_cog(hunt)
        attempts = int(row.get("attempts") or 0)

        def failed(what, retry):
            if attempts + 1 >= sheet_moves.MAX_ATTEMPTS:
                logger.error("stub %s: giving up on %s after %s tries; %s is left as it is",
                             move_id, what, sheet_moves.MAX_ATTEMPTS, sheet_id)
                SheetMovesDb.mark_cancelled(move_id, now)
            else:
                logger.exception("stub %s: %s failed; will try again", move_id, what)
                retry(move_id, now + sheet_moves.retry_gap(attempts))

        page_id = str(row.get("from_page_id") or "")
        if sheet_moves.old_pages(row):
            in_place = self._still_in_use(hunt, sheet_id, sheet_moves.old_pages(row))
            if in_place:
                # The bot stopped between saving this row and saving the new
                # addresses: the move did not land, and these are no old tabs.
                logger.error("stub %s: tabs %s of %s are still in use, so the move of puzzle %s "
                             "did not finish; nothing is cleared", move_id, in_place, sheet_id,
                             row.get("puzzle_id"))
                SheetMovesDb.mark_cancelled(move_id, now)
                return
            try:
                if gsheet_cog is None:
                    raise RuntimeError("no Sheets cog")
                page_id = await self._clear_old_place(hunt, gsheet_cog, row, puzzle)
            except Exception:
                failed("clearing the old tabs", SheetMovesDb.retry_clear_at)
                return
            SheetMovesDb.cleared(move_id, page_id)
            attempts = 0

        # A puzzle names it again, or it has become a group's file since (its
        # rows are re-kinded then; this is the belt to those braces).
        in_use = takes_file and (
            PuzzleJsonDb.get_by_attr(google_sheet_id=sheet_id) is not None
            or SheetFilesDb.kind_of(hunt.id, sheet_id) == sheet_location.FILE_GROUP)
        # A retired file holds several puzzles' notes: one of those puzzles
        # being deleted does not take the others' notes early.
        gone = puzzle is None and not retired
        if not (sheet_moves.hour_is_up(row, now) or gone or in_use):
            return
        whole_file = takes_file and not in_use
        try:
            if gsheet_cog is None:
                raise RuntimeError("no Sheets cog")
            if whole_file and retired:
                await gsheet_cog.trash_file(sheet_id)           # a 404 is fine there
                drive_sharing.forget_file(sheet_id)
            elif whole_file:
                await gsheet_cog.delete_file(sheet_id)          # a 404 is fine there
            elif page_id:
                await self._remove_stub_tab(gsheet_cog, sheet_id, page_id)
        except Exception:
            failed("removing the stub", SheetMovesDb.retry_at)
            return
        SheetMovesDb.mark_done(move_id, "", "", now)
        if whole_file:
            _sync_sheet_files(hunt)

    @staticmethod
    async def _remove_stub_tab(gsheet_cog, sheet_id, page_id) -> None:
        """Delete one stub tab. The spreadsheet is read first, so "already
        gone" is seen and not guessed from an error: a 400 from the delete also
        means "the only tab left", which is not gone."""
        try:
            listing = (await gsheet_cog.sheet_list(sheet_id))["sheets"]
        except HttpError as error:
            if getattr(error.resp, "status", None) == 404:
                return
            raise
        if str(page_id) not in {str(s["properties"]["sheetId"]) for s in listing}:
            return
        if len(listing) <= 1:
            # The note is the last tab of a file every puzzle has left (a
            # group's file nobody names any more). A spreadsheet cannot be
            # emptied, and the file is not deleted: a solver's own tabs may
            # have been in it. The note stays.
            return
        await gsheet_cog.delete_sheet_tab(page_id, sheet_id)

    async def after_block_move(self, hunt, puzzle) -> None:
        """move_block has given *puzzle*'s tabs, and its subpuzzles', new
        addresses: bring everything that links to them up to date, then tell
        the chat extension which puzzles' open tabs to send on. Call it AFTER
        releasing the locks. Best effort, each step on its own; never raises."""
        async def step(what, run):
            try:
                result = run()
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                logger.exception("after move of puzzle %s: %s failed", puzzle.id, what)

        minis: list = []

        async def read_minis():
            minis.extend(PuzzleJsonDb.get_minis(puzzle.id) or [])
        await step("minis", read_minis)
        block = [puzzle, *minis]
        # First, before the slow work (see after_solve_move): send on the tabs
        # still open on the old addresses.
        await step("open tabs", lambda: self.notifier.sheet_moved(
            hunt, [owner.id for owner in block]))
        # Its matching tab moved with it: a refresh in flight may have written
        # to the old page (as after a solve move).
        await step("matching tab", lambda: self._schedule_own_matching_after_move(hunt, puzzle))
        seen: set = set()
        for owner in block:
            for tag in list(owner.tags or []):
                if tag in seen:
                    continue
                seen.add(tag)

                async def refresh(tag=tag):
                    group = TagGroupJsonDb.get_by_attr(id=tag)
                    if group is not None:
                        await self.refresh_target(hunt, group)
                await step(f"roll-up of group {tag}", refresh)
        if minis:
            await step("parent roll-up", lambda: self.refresh_parent_rollup(hunt, puzzle))

        async def links():
            feeders = self._feeders_of(puzzle)
            if feeders:
                await self.refresh_header_links(hunt, feeders)
        await step("feeders' links", links)
        await step("board", lambda: self.notifier.board_changed(hunt))

        async def pins():
            guild = voice._guild_for_hunt(self.bot, hunt)
            if guild is not None:
                for owner in block:
                    await self.notifier.refresh_info(guild, hunt, owner)
        await step("pins", pins)

    # -- A mini's tabs stay with its parent's (tabs hunts) ----------------------

    def _mini_marks_in_place(self, hunt, puzzle) -> bool:
        """Is *puzzle* a mini of a tabs hunt? Its solve or unsolve is then
        written on its tab where it is: the tab does not cross to the solved
        spreadsheet on its own, it goes with its parent's (sync_minis_side). A
        files hunt already keeps a mini in its parent's file."""
        return puzzle.mini_of is not None and not sheet_location.in_own_file(hunt, puzzle)

    # -- A group's file (sheet engine stage 4) ----------------------------------
    #
    # A group's file is the spreadsheet its target puzzle's tab is in, once
    # someone has collected the group (or moved a sheet into it). It holds many
    # puzzles' tabs, and often several groups'. Solving there moves a tab, not
    # the file; the file goes to the Solved folder when every group whose file
    # it is has a solved target.

    async def ensure_group_file(self, hunt, group) -> dict:
        """*group*'s file, making it if the group has none: the file its target
        puzzle's tab is in. A file of the target's own BECOMES the group's file
        (nothing moves, its link is unchanged); a file that is already a
        group's (the target was promoted inside another group's file) is
        JOINED. Returns {"ok": True, "file_id", "made", "joined"}, or
        {"ok": False, "reason"}: "group_no_target" (the group has no target puzzle),
        "target_not_in_a_file" (its tab is in the hunt's spreadsheet, or it is
        a subpuzzle in its parent's file).

        The caller holds the target puzzle's lock. Becoming a group's file
        re-kinds the old addresses recorded for it (SheetMovesDb.rekind_from):
        they are matched on spreadsheet and tab from then on, and no stub row
        can delete the file."""
        def refuse(reason):
            return {"ok": False, "reason": reason}
        if group.google_sheet_id:
            return {"ok": True, "file_id": group.google_sheet_id, "made": False,
                    "joined": False}
        target = (PuzzleJsonDb.get_by_attr(id=group.target_puzzle_id)
                  if group.target_puzzle_id else None)
        if target is None:
            if not group.target_puzzle_id:
                # A plain group has no target whose file could be its own: it
                # gets a new one, with a notes tab (user, 2026-12-25).
                return await self._make_plain_group_file(hunt, group)
            return refuse("group_no_target")
        file_id = target.google_sheet_id or ""
        if (not file_id or target.mini_of is not None
                or file_id in (hunt.google_sheet_id, hunt.solved_sheet_id)):
            return refuse("target_not_in_a_file")
        joined = SheetFilesDb.kind_of(hunt.id, file_id) == sheet_location.FILE_GROUP
        if not joined:
            # A solved puzzle's own file is already in the Solved folder.
            SheetFilesDb.make_group(hunt.id, file_id, group.id, bool(target.solved))
            SheetMovesDb.rekind_from(hunt.id, file_id, sheet_location.FILE_OWN,
                                     sheet_location.FILE_GROUP)
        TagGroupJsonDb.set_file(group.id, file_id)
        group.google_sheet_id = file_id
        if joined:
            # One more target now decides which folder the file belongs in.
            await self._settle_group_file_folder(hunt, file_id)
        await self._name_group_file(hunt, file_id)
        return {"ok": True, "file_id": file_id, "made": not joined, "joined": joined}

    def _group_file_title(self, hunt, file_id) -> "str | None":
        """The name a group's file should have now, or None when no group names it."""
        groups = TagGroupJsonDb.groups_of_file(hunt.id, file_id)
        kind = None
        if len(groups) == 1 and groups[0].target_puzzle_id:
            target = PuzzleJsonDb.get_by_attr(id=groups[0].target_puzzle_id)
            if target is not None and (" ".join(target.name.split()).casefold()
                                       == " ".join(groups[0].name.split()).casefold()):
                kind = self.group_meta_kind(groups[0])
        return sheet_location.group_file_title([g.name for g in groups], kind)

    async def _name_group_file(self, hunt, file_id) -> None:
        """Name a group's file by the rule (group_file_title). Called wherever the
        groups whose file it is change; _settle_group_file_names follows the rest.
        Never raises: the id and link are unchanged, and reconcile puts a stale
        name right."""
        try:
            title = self._group_file_title(hunt, file_id)
        except Exception:
            logger.exception("could not work out the name of group file %s", file_id)
            return
        if title and self._group_file_names.get(file_id) != title:
            await self._rename_file_quietly(hunt, file_id, title)

    async def _rename_file_quietly(self, hunt, file_id, name) -> None:
        """Rename a spreadsheet in Drive; a failure is logged and left stale."""
        self._group_file_names.pop(file_id, None)
        try:
            gsheet_cog = self._gsheet_cog(hunt)
            if gsheet_cog is not None:
                await gsheet_cog.rename_file(file_id, name)
                self._group_file_names[file_id] = name
        except Exception:
            logger.exception("could not rename spreadsheet %s", file_id)

    async def _settle_group_file_names(self, hunt) -> None:
        """Rename each group's file of *hunt* whose name is no longer right. It
        depends on the group's and the target's names, which puzzle is the target
        and the group's kind, which a tag alone can change (a meta fed only by
        metas is a metameta), so it runs with the Meta Matching refresh, after
        every change that could matter (refreshes_matching). Names are remembered
        (_group_file_names): Drive is listed only for a file not seen since the
        start, and written only for a changed name. Never raises."""
        try:
            files = [row["spreadsheet_id"] for row in SheetFilesDb.group_files(hunt.id) or []]
            if any(f not in self._group_file_names for f in files):
                gsheet_cog = self._gsheet_cog(hunt)
                if gsheet_cog is None:
                    return
                for folder in (hunt.drive_folder_id, hunt.solved_folder_id):
                    for item in await gsheet_cog.list_folder(folder) if folder else ():
                        if item["id"] in files:
                            self._group_file_names.setdefault(item["id"], item.get("name", ""))
            for file_id in files:
                await self._name_group_file(hunt, file_id)
        except Exception:
            logger.exception("could not settle the group file names of hunt %s", hunt.id)

    # The three deliberate moves. Each is move_block plus the "moved once"
    # flag; the locked runs both edges share are in bot/core/sheet_ops.py.

    @staticmethod
    def _mark_sheet_moved(puzzle) -> None:
        """A puzzle's sheet has been moved on purpose: a later move-tag leaves
        it where it is (the design's "moves once"). Never raises."""
        try:
            PuzzleJsonDb.mark_sheet_moved_once(puzzle.id)
            puzzle.sheet_moved_once = True
        except Exception:
            logger.exception("could not record that puzzle %s's sheet has moved", puzzle.id)

    @staticmethod
    def _anchors_its_file(hunt, puzzle) -> bool:
        """Is *puzzle* the target of a group whose file is the one its tab is
        in? That file is the group's BECAUSE its target is in it (and a target
        that feeds another target stays put, 13 December rule 4), so the tab
        does not leave it by an ordinary move."""
        return sheet_location.in_group_file(puzzle) and any(
            g.target_puzzle_id == puzzle.id
            for g in TagGroupJsonDb.groups_of_file(hunt.id, puzzle.google_sheet_id))

    def sheet_move_precheck(self, hunt, puzzle) -> "str | None":
        """The refusals that can be told from the puzzle alone, before a
        group's file is made for it: None when the move may be tried."""
        if puzzle.mini_of is not None:
            return "mini"
        if puzzle.on_solved_sheet:
            return "on_solved_sheet"
        if not puzzle.google_page_id:
            return "no_sheet"
        if puzzle.solved and not sheet_location.has_own_file(puzzle):
            return "solved"
        if self._anchors_its_file(hunt, puzzle):
            return "group_target"
        return None

    async def move_sheet_into_group(self, hunt, puzzle, group, *, anchor_ok=False,
                                    now=None) -> dict:
        """Move *puzzle*'s tab and its block into *group*'s file ("Move sheet
        into <group>"). The group must have a file already (ensure_group_file,
        run first under the target's lock): "no_group_file" otherwise. Returns
        move_block's result. The caller holds the locks of
        with_minis_lock_ids(puzzle.id) and runs after_block_move after."""
        if not group.google_sheet_id:
            return {"ok": False, "reason": "no_group_file"}
        # Another group's target stays in that group's file ("group_target").
        # *anchor_ok*: a fold moving the FOLDED group's own target, which then
        # takes the destination's file (settle_folded_group_file).
        if not anchor_ok and self._anchors_its_file(hunt, puzzle):
            return {"ok": False, "reason": "group_target"}
        result = await self.move_block(hunt, puzzle, sheet_location.FILE_GROUP,
                                       group.google_sheet_id, now=now)
        if result["ok"]:
            self._mark_sheet_moved(puzzle)
        return result

    async def give_own_file(self, hunt, puzzle, *, now=None) -> dict:
        """Move *puzzle*'s tab and its block into a file of its own again ("Give
        this puzzle its own file again"). It stays there from then on, whatever
        it is tagged onto. A group's target stays in its group's file
        ("group_target"): the file is the group's because the target is in it.
        Returns move_block's result. Same locks as move_sheet_into_group."""
        if self._anchors_its_file(hunt, puzzle):
            return {"ok": False, "reason": "group_target"}
        result = await self.move_block(hunt, puzzle, sheet_location.FILE_OWN, now=now)
        if result["ok"]:
            self._mark_sheet_moved(puzzle)
        return result

    def collect_candidates(self, hunt, group) -> list:
        """The puzzles whose sheets "Collect this group's sheets" would move:
        every puzzle tagged into *group* whose tab is not in the group's file
        already. Not the target (the file is where its tab is), not a
        subpuzzle (it moves with its parent), and not a puzzle with no tab or
        one on the solved spreadsheet. Before the group has a file, "the
        group's file" is its target's. A solved puzzle is included when it is
        in a file of its own (the only place a solved one moves from); a
        puzzle that is another group's target, in that group's file, is not."""
        target = (PuzzleJsonDb.get_by_attr(id=group.target_puzzle_id)
                  if group.target_puzzle_id else None)
        file_id = group.google_sheet_id or (target.google_sheet_id if target else "")
        return [p for p in PuzzleJsonDb.get_all_from_tag_group(group.id)
                if p.id != group.target_puzzle_id and p.mini_of is None
                and p.google_page_id and not p.on_solved_sheet
                and not (file_id and p.google_sheet_id == file_id)
                # A solved puzzle moves only out of a file of its own, and
                # another group's target stays in that group's file.
                and (not p.solved or sheet_location.has_own_file(p))
                and not self._anchors_its_file(hunt, p)]

    def fold_sheet_candidates(self, hunt, meta, destination, *, move_placed=False) -> list:
        """The puzzles whose sheets folding *meta* into *destination* carries
        into the destination's file (13 December rule 5). None unless the
        destination HAS a file: a fold never makes one. By default only the
        puzzles of *meta* (its target and everything tagged into it) that are
        in files of their own; *move_placed* also takes the ones already
        placed somewhere else (another group's file, or a tab of the hunt's
        spreadsheet), whose links then change too. Never a subpuzzle (it moves
        with its parent), a tab on the solved spreadsheet, or a puzzle already
        in the destination's file. A solved puzzle only from a file of its own."""
        file_id = destination.google_sheet_id
        if not file_id:
            return []
        members = {p.id: p for p in PuzzleJsonDb.get_all_from_tag_group(meta.id)}
        target = (PuzzleJsonDb.get_by_attr(id=meta.target_puzzle_id)
                  if meta.target_puzzle_id else None)
        if target is not None:
            members.setdefault(target.id, target)
        out = []
        for puzzle in members.values():
            if (puzzle.mini_of is not None or not puzzle.google_page_id
                    or puzzle.on_solved_sheet or puzzle.google_sheet_id == file_id):
                continue
            own = sheet_location.has_own_file(puzzle)
            if not own and puzzle.id != meta.target_puzzle_id \
                    and self._anchors_its_file(hunt, puzzle):
                continue        # a nested group's target stays in that group's file
            if own or (move_placed and not puzzle.solved):
                out.append(puzzle)
        return out

    async def settle_folded_group_file(self, hunt, meta, destination) -> None:
        """After a fold has carried sheets: if *meta*'s target is now in the
        destination's file, that file is *meta*'s file too (a new puzzle made
        in *meta* goes where its target is). A file *meta* had before, that no
        group and no puzzle names any more, is forgotten (its spreadsheet stays
        in Drive; reconcile lists it as a stray file), and one it merely formed
        passes to the next group naming it. The caller holds the target's
        lock. Never raises."""
        try:
            file_id = destination.google_sheet_id
            target = (PuzzleJsonDb.get_by_attr(id=meta.target_puzzle_id)
                      if meta.target_puzzle_id else None)
            if not file_id or target is None or target.google_sheet_id != file_id:
                return
            old = meta.google_sheet_id
            if old == file_id:
                return
            TagGroupJsonDb.set_file(meta.id, file_id)
            meta.google_sheet_id = file_id
            if old:
                still = TagGroupJsonDb.groups_of_file(hunt.id, old)
                if still:
                    row = SheetFilesDb.row_of(hunt.id, old)
                    if row and row.get("forming_group_id") == meta.id:
                        SheetFilesDb.set_forming_group(hunt.id, old, still[0].id)
                    await self._name_group_file(hunt, old)
                elif PuzzleJsonDb.get_by_attr(google_sheet_id=old) is None:
                    logger.warning("group file %s of hunt %s is named by nobody after a "
                                   "fold; left in Drive", old, hunt.id)
                    SheetFilesDb.drop_group(hunt.id, old)
            await self._settle_group_file_folder(hunt, file_id)
            await self._name_group_file(hunt, file_id)
        except Exception:
            logger.exception("fold: could not settle the file of group %s", meta.id)

    async def undo_group_file(self, hunt, group) -> bool:
        """Take back a group's file that was MADE (not joined) a moment ago for
        a move that then failed: the group has no file again, and the
        spreadsheet is what it was (its target puzzle's own file again; a
        plain group's brand-new file is deleted). Only while nothing else has
        arrived in it: with another puzzle's tab in the file, or another group
        naming it, it stays and False is returned. The caller holds the
        target's lock when the group has one. Never raises."""
        try:
            file_id = group.google_sheet_id
            if not file_id or len(TagGroupJsonDb.groups_of_file(hunt.id, file_id)) != 1:
                return False
            inside = [p for p in PuzzleJsonDb.get_all_from_hunt(hunt.id)
                      if p.google_sheet_id == file_id and p.mini_of is None]
            if any(p.id != group.target_puzzle_id for p in inside):
                return False
            TagGroupJsonDb.set_file(group.id, "")
            group.google_sheet_id = ""
            SheetFilesDb.drop_group(hunt.id, file_id)
            if group.target_puzzle_id:
                SheetMovesDb.rekind_from(hunt.id, file_id, sheet_location.FILE_GROUP,
                                         sheet_location.FILE_OWN)
                _sync_sheet_files(hunt)
                target = PuzzleJsonDb.get_by_attr(id=group.target_puzzle_id)
                if target is not None and target.google_sheet_id == file_id:
                    await self._rename_file_quietly(hunt, file_id, target.name)
            else:
                gsheet_cog = self._gsheet_cog(hunt)
                if gsheet_cog is not None:
                    await gsheet_cog.delete_file(file_id)
            return True
        except Exception:
            logger.exception("could not take back the file made for group %s",
                             getattr(group, "id", "?"))
            return False

    async def _make_plain_group_file(self, hunt, group) -> dict:
        """A new spreadsheet for a group that has no target puzzle, named after
        the group, in the hunt's folder. A spreadsheet cannot be empty, so it
        is made with ONE tab: a notes tab named after the group, which is the
        group's own and stays first (sheet_files.notes_page_id). The group's
        puzzles then become tabs after it. Returns ensure_group_file's shape:
        {"ok": True, "file_id", "made": True, "joined": False}, or a refusal
        ("no_folder": the hunt has no Drive folder; "sheets_error": the file
        could not be made, and nothing is left behind; "no_group": it has been
        deleted). One at a time per group: whoever waited gets the file the
        other made ("made": False)."""
        if not hunt.drive_folder_id:
            return {"ok": False, "reason": "no_folder"}
        async with group_file_lock(group.id):
            fresh = TagGroupJsonDb.get_by_attr(id=group.id)
            if fresh is None:
                return {"ok": False, "reason": "no_group"}
            if fresh.google_sheet_id:
                group.google_sheet_id = fresh.google_sheet_id
                return {"ok": True, "file_id": fresh.google_sheet_id, "made": False,
                        "joined": False}
            return await self._make_plain_group_file_locked(hunt, group)

    async def _make_plain_group_file_locked(self, hunt, group) -> dict:
        """_make_plain_group_file's work, under the group's file lock."""
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            return {"ok": False, "reason": "sheets_error"}
        file_id = ""
        try:
            file_id, template = await gsheet_cog.new_empty_file(
                sheet_location.group_file_title([group.name]), hunt.drive_folder_id)
            notes_page = await gsheet_cog.create_blank_tab(file_id, group.name, 0)
            await gsheet_cog.finish_empty_file(file_id, template)
        except Exception:
            logger.exception("could not make a file for group %s", group.id)
            if file_id:
                try:
                    await gsheet_cog.delete_file(file_id)
                except Exception:
                    logger.exception("could not delete the half-made file %s", file_id)
            return {"ok": False, "reason": "sheets_error"}
        SheetFilesDb.make_group(hunt.id, file_id, group.id, False)
        SheetFilesDb.set_notes_page(hunt.id, file_id, notes_page)
        TagGroupJsonDb.set_file(group.id, file_id)
        group.google_sheet_id = file_id
        return {"ok": True, "file_id": file_id, "made": True, "joined": False}

    @staticmethod
    def _block_followers(puzzle) -> list:
        """The page ids that follow *puzzle*'s own tab and extras in its block:
        each subpuzzle's tab and that subpuzzle's extras, unsolved subpuzzles
        first. Only tabs in the same spreadsheet as the puzzle's."""
        pages = []
        home = puzzle.google_sheet_id
        for mini in sorted(PuzzleJsonDb.get_minis(puzzle.id) or [],
                           key=lambda m: (bool(m.solved), m.id)):
            if mini.google_sheet_id != home:
                continue
            if mini.google_page_id:
                pages.append(str(mini.google_page_id))
            pages.extend(str(s.google_page_id) for s in mini.additional_sheets or []
                         if s.google_page_id and (s.google_sheet_id or home) == home)
        return pages

    async def _group_file_open_index(self, gsheet_cog, hunt, file_id, *, exclude_id=None,
                                     positions=None):
        """Where an UNSOLVED puzzle's block goes in a group's file: the index
        of the first tab that belongs to a solved top-level puzzle (its own
        tab, its extras, its subpuzzles' tabs), so the block lands before the
        solved ones. None when the file has no such tab: the end. *exclude_id*
        leaves one puzzle's tabs out (the one being unsolved, still at the
        solved end). One read of the file; *positions*, a dict, is filled with
        {tab id: index} from that read."""
        solved_pages: set = set()
        for puzzle in PuzzleJsonDb.get_all_from_hunt(hunt.id):
            if (puzzle.google_sheet_id != file_id or puzzle.mini_of is not None
                    or not puzzle.solved or puzzle.id == exclude_id):
                continue
            if puzzle.google_page_id:
                solved_pages.add(str(puzzle.google_page_id))
            solved_pages.update(str(s.google_page_id) for s in puzzle.additional_sheets or []
                                if s.google_page_id)
            solved_pages.update(self._block_followers(puzzle))
        if not solved_pages:
            return None
        first = None
        for sheet in (await gsheet_cog.sheet_list(file_id))["sheets"]:
            props = sheet["properties"]
            if positions is not None:
                positions[str(props["sheetId"])] = props["index"]
            if str(props["sheetId"]) in solved_pages and (first is None or props["index"] < first):
                first = props["index"]
        return first

    async def _group_file_target_index(self, gsheet_cog, hunt, file_id, *, exclude_id=None,
                                       positions=None) -> int:
        """Where a TARGET puzzle's block goes in a group's file: just after the
        last tab of the unsolved target puzzles already there (their own tabs,
        extras and subpuzzles' tabs), so the targets sit together at the far
        left; 0 when the file has none. *exclude_id* leaves one puzzle out
        (the one being placed). One read of the file; *positions*, a dict, is
        filled with {tab id: index} from it."""
        target_pages: set = set()
        for puzzle in PuzzleJsonDb.get_all_from_hunt(hunt.id):
            if (puzzle.google_sheet_id != file_id or puzzle.mini_of is not None
                    or not puzzle.is_target or puzzle.solved or puzzle.id == exclude_id):
                continue
            if puzzle.google_page_id:
                target_pages.add(str(puzzle.google_page_id))
            target_pages.update(str(s.google_page_id) for s in puzzle.additional_sheets or []
                                if s.google_page_id)
            target_pages.update(self._block_followers(puzzle))
        # A plain group's file begins with its notes tab, which stays first.
        try:
            row = SheetFilesDb.row_of(hunt.id, file_id)
            notes_page = str(row.get("notes_page_id") or "") if isinstance(row, dict) else ""
        except Exception:
            notes_page = ""
        if notes_page:
            target_pages.add(notes_page)
        last = -1
        for sheet in (await gsheet_cog.sheet_list(file_id))["sheets"]:
            props = sheet["properties"]
            if positions is not None:
                positions[str(props["sheetId"])] = props["index"]
            if str(props["sheetId"]) in target_pages and props["index"] > last:
                last = props["index"]
        return last + 1

    async def _group_file_index_for(self, gsheet_cog, hunt, file_id, puzzle, *, positions=None):
        """Where *puzzle*'s unsolved block goes in a group's file: a target's
        with the targets at the far left (_group_file_target_index), any other
        puzzle's before the first solved puzzle's tabs (None: the end)."""
        if getattr(puzzle, "is_target", False):
            return await self._group_file_target_index(
                gsheet_cog, hunt, file_id, exclude_id=puzzle.id, positions=positions)
        return await self._group_file_open_index(
            gsheet_cog, hunt, file_id, exclude_id=puzzle.id, positions=positions)

    async def _solve_in_group_file(self, gsheet_cog, hunt, puzzle) -> None:
        """Solve placement in a group's file (13 December rules 6 and 6a). A
        subpuzzle's tab goes green and stays in its parent's block. Any other
        puzzle's tab and extras go green and to the end of the file, and its
        subpuzzles' tabs follow, so the block stays together. The file itself
        is settled by the caller (_settle_group_file_folder)."""
        if puzzle.mini_of is not None:
            await gsheet_cog.mark_solved_in_place(puzzle)
            return
        await gsheet_cog.move_puzzle_to_solved_sheet(puzzle, hunt=hunt)
        followers = self._block_followers(puzzle)
        if followers:
            await gsheet_cog.move_tabs_to_index(puzzle.google_sheet_id, followers)

    async def _unsolve_in_group_file(self, gsheet_cog, hunt, puzzle) -> None:
        """The reverse of _solve_in_group_file: a subpuzzle's tab loses its
        green where it is; any other puzzle's block comes back before the
        first solved puzzle's tabs (it is already in place when there are
        none)."""
        if puzzle.mini_of is not None:
            await gsheet_cog.mark_unsolved_in_place(puzzle)
            return
        positions: dict = {}
        index = await self._group_file_index_for(
            gsheet_cog, hunt, puzzle.google_sheet_id, puzzle, positions=positions)
        here = positions.get(str(puzzle.google_page_id))
        if index is not None and here is not None and here < index:
            # It was solved before every other solved puzzle, so its block
            # already sits just before theirs: nothing moves. (Moving a tab to
            # an index on its RIGHT lands one short, and would split the block.)
            index = None
        await gsheet_cog.restore_puzzle_from_solved_sheet(
            puzzle, restore_index=index, hunt=hunt)
        followers = self._block_followers(puzzle)
        if followers and index is not None:
            own = 1 + sum(1 for s in puzzle.additional_sheets or [] if s.google_page_id)
            await gsheet_cog.move_tabs_to_index(puzzle.google_sheet_id, followers,
                                                index + own)

    @staticmethod
    def _group_file_is_solved(hunt, file_id) -> "bool | None":
        """Does a group's file belong in the Solved folder: does EVERY group
        whose file it is have a solved target? None when no group names it."""
        groups = TagGroupJsonDb.groups_of_file(hunt.id, file_id)
        targets = [PuzzleJsonDb.get_by_attr(id=g.target_puzzle_id) if g.target_puzzle_id
                   else None for g in groups]
        return all(t is not None and t.solved for t in targets) if targets else None

    async def _settle_group_file_folder(self, hunt, file_id) -> None:
        """Put a group's file in the folder its state calls for: the Solved
        folder once EVERY group whose file it is has a solved target, the
        hunt's folder otherwise (13 December rule 6). One file often holds
        several groups. Moves it only when sheet_files says it is in the other
        one, and records where it went. A move keeps the file's link. Never
        raises: the solve or unsolve that led here is already applied, and
        reconcile puts a file in the wrong folder right."""
        try:
            row = SheetFilesDb.row_of(hunt.id, file_id)
            if not row or row["kind"] != sheet_location.FILE_GROUP:
                return
            want = bool(self._group_file_is_solved(hunt, file_id))
            if bool(row["in_solved_folder"]) == want:
                return
            gsheet_cog = self._gsheet_cog(hunt)
            if gsheet_cog is None or not (hunt.drive_folder_id and hunt.solved_folder_id):
                logger.warning("group file %s of hunt %s: no Drive folders; not moved",
                               file_id, hunt.id)
                return
            if want:
                await gsheet_cog.move_file(file_id, hunt.solved_folder_id, hunt.drive_folder_id)
            else:
                await gsheet_cog.move_file(file_id, hunt.drive_folder_id, hunt.solved_folder_id)
            SheetFilesDb.set_in_solved_folder(hunt.id, file_id, want)
        except Exception:
            logger.exception("group file %s of hunt %s: could not settle its folder "
                             "(!reconcile apply repairs it)", file_id, hunt.id)

    async def _mini_block_index(self, gsheet_cog, mini, *, solved: bool) -> dict:
        """`index=` for a mini's tab within its parent's block, as a keyword dict:
        the end of the block for a solved mini, before the first solved mini
        for an unsolved one (the files-hunt order). {} when the mini is not
        beside its parent yet (no parent, or on the other side: sync_minis_side
        places it when it carries it over), so the call keeps its plain shape."""
        parent = PuzzleJsonDb.get_by_attr(id=mini.mini_of)
        if (parent is None or not parent.google_page_id
                or bool(parent.on_solved_sheet) != bool(mini.on_solved_sheet)):
            return {}
        beside = [m for m in self.get_minis(parent.id)
                  if m.id != mini.id and bool(m.on_solved_sheet) == bool(parent.on_solved_sheet)]
        if solved:
            index = await gsheet_cog.mini_block_end_index(parent, [*beside, mini])
        else:
            index = await gsheet_cog.mini_insert_index(parent, beside)
        return {} if index is None else {"index": index}

    def _schedule_minis_side_after(self, hunt, puzzle) -> None:
        """A solve or unsolve of *puzzle* is committed: put its minis' tabs (or,
        for a mini, its own and its siblings') on the parent's side."""
        if sheet_location.in_own_file(hunt, puzzle):
            return      # a file of its own: its minis' tabs are in it, always
        if puzzle.mini_of is not None:
            self.schedule_minis_side(hunt, puzzle.mini_of)
        elif puzzle.is_minimeta or TagGroupJsonDb.get_minimeta_group(puzzle.id) is not None:
            self.schedule_minis_side(hunt, puzzle.id)

    def schedule_minis_side(self, hunt, parent_id: "int | None") -> None:
        """Start sync_minis_side for *parent_id* in the background. Nothing for
        None, nor without a running event loop; never raises, never awaits."""
        if parent_id is None or hunt is None:
            return
        try:
            task = asyncio.get_running_loop().create_task(
                self.sync_minis_side(hunt, parent_id))
        except RuntimeError:
            return
        except Exception:
            logger.exception("could not schedule the minis of puzzle %s", parent_id)
            return
        self._given_matching_tasks.add(task)
        task.add_done_callback(self._given_matching_tasks.discard)

    async def sync_minis_side(self, hunt, parent_id: int) -> list:
        """Tabs hunt: put every mini's tab (and its extras) in the spreadsheet its
        parent's tab is in, so a puzzle and its minis are always together, as
        they are in a files hunt's one file (user, 2026-12-20).

        The rule is the state, not the event: a mini is moved when its side
        differs from its parent's, whatever caused that (the parent solved or
        unsolved; a mini made under a solved parent; a mini whose tab crossed on
        its own before this rule). Nothing on a moved tab is rewritten.

        Runs after the solve or unsolve has committed and released its lock,
        taking one mini's lock at a time and deciding again under it, so it
        never holds two puzzle locks: schedule it (schedule_minis_side), do not
        await it while holding a puzzle's lock. A mini that fails is logged and
        the rest are still done; whatever did move is committed either way.
        Then the parent's roll-up (its links to the minis' tabs), the board and
        the moved minis' pins are refreshed, best effort. Never raises. Returns
        the minis that moved."""
        moved: list = []
        try:
            gsheet_cog = self._gsheet_cog(hunt)
            if gsheet_cog is None:
                return moved
            # Unsolved minis first, so the solved ones end after them on the
            # side they arrive at (the order within a block).
            for mini in sorted(self.get_minis(parent_id), key=lambda m: (bool(m.solved), m.id)):
                try:
                    async with puzzle_lock(mini.id):
                        parent = PuzzleJsonDb.get_by_attr(id=parent_id)
                        fresh = PuzzleJsonDb.get_by_attr(id=mini.id)
                        if (parent is None or fresh is None or fresh.mini_of != parent_id
                                or not fresh.google_page_id
                                # In its parent's file: nothing ever crosses.
                                or sheet_location.in_own_file(hunt, fresh)):
                            continue
                        to_solved = bool(parent.on_solved_sheet)
                        tabs = [fresh, *[s for s in fresh.additional_sheets
                                         if len(s.google_page_id) > 0]]
                        if all(bool(t.on_solved_sheet) == to_solved for t in tabs):
                            continue
                        index = None
                        if not to_solved:
                            # Back beside the parent: after the minis already
                            # there, a solved one at the end of the block.
                            back = [m for m in self.get_minis(parent_id)
                                    if m.id != fresh.id and not m.on_solved_sheet]
                            index = (await gsheet_cog.mini_block_end_index(parent, back)
                                     if fresh.solved
                                     else await gsheet_cog.mini_insert_index(parent, back))
                        before = [(t.google_page_id, bool(t.on_solved_sheet)) for t in tabs]
                        try:
                            await gsheet_cog.move_tabs_to_side(fresh, to_solved, index)
                        finally:
                            # Each move sets its tab's new id as it lands: save
                            # what landed even when a later one failed, and
                            # refresh for it too (its links have changed).
                            PuzzleJsonDb.commit(fresh)
                            for sheet in fresh.additional_sheets:
                                SheetsJsonDb.commit(sheet)
                            if before != [(t.google_page_id, bool(t.on_solved_sheet))
                                          for t in tabs]:
                                moved.append(fresh)
                except Exception:
                    logger.exception("minis of puzzle %s: could not move mini %s to its "
                                     "parent's spreadsheet", parent_id, mini.id)
            if moved:
                await self._after_minis_moved(hunt, parent_id, moved)
        except Exception:
            logger.exception("minis of puzzle %s: sync_minis_side failed", parent_id)
        return moved

    async def sync_all_sheet_files(self) -> int:
        """When the bot starts: bring sheet_files in step for every live hunt
        (SheetFilesDb.sync_hunt), so a sync missed by a restart or a failed
        write does not last. One hunt at a time, off the event loop; one hunt
        failing does not stop the rest. Never raises. Returns hunts synced."""
        done = added = removed = 0
        try:
            for hunt_id in await asyncio.to_thread(SheetFilesDb.live_hunt_ids):
                try:
                    plus, minus = await asyncio.to_thread(SheetFilesDb.sync_hunt, hunt_id)
                    added, removed = added + plus, removed + minus
                    done += 1
                except Exception:
                    logger.exception("start-up: sheet_files sync failed for hunt %s", hunt_id)
        except Exception:
            logger.exception("start-up: the sheet_files sync failed")
        if added or removed:
            # Nothing to put right is the normal case; anything else means a
            # path changed a spreadsheet without syncing (find it and decorate it).
            logger.info("start-up: sheet_files was out of step: added %d, removed %d "
                        "row(s) across %d hunt(s)", added, removed, done)
        return done

    async def ensure_reference_page(self, hunt) -> "int | None":
        """The id of the REFERENCE tab in the hunt's own spreadsheet: the stored
        one, else found by its title (one Sheets read) and stored. None when there
        is no spreadsheet or no such tab. Raises what the read raises."""
        if hunt.reference_sheet_page_id is not None or not hunt.google_sheet_id:
            return hunt.reference_sheet_page_id
        gsheet_cog = self._gsheet_cog(None)
        if gsheet_cog is None:
            return None
        for sheet in (await gsheet_cog.sheet_list(hunt.google_sheet_id))["sheets"]:
            tab = sheet["properties"]
            if tab["title"].strip().casefold() == "reference":
                HuntJsonDb.set_reference_page(hunt.id, tab["sheetId"])
                hunt.reference_sheet_page_id = tab["sheetId"]
                return hunt.reference_sheet_page_id
        logger.info("hunt %s has no Reference tab in its spreadsheet", hunt.id)
        return None

    async def record_reference_pages(self) -> int:
        """When the bot starts: find the Reference tab of every unarchived hunt
        that has none stored, one at a time (a Sheets read each, once per hunt).
        One hunt failing does not stop the rest. Never raises. Returns how many
        were found."""
        found = 0
        try:
            for hunt, _guild in await asyncio.to_thread(HuntJsonDb.get_all_active_with_guild):
                if hunt.reference_sheet_page_id is not None or not hunt.google_sheet_id:
                    continue
                try:
                    if await self.ensure_reference_page(hunt) is not None:
                        found += 1
                except Exception:
                    logger.exception("start-up: no Reference tab read for hunt %s", hunt.id)
        except Exception:
            logger.exception("start-up: the search for Reference tabs failed")
        return found

    async def sync_stranded_minis(self) -> int:
        """When the bot starts: carry home every mini whose tab is in the other
        spreadsheet from its parent's. sync_minis_side runs as a background task
        after a solve or unsolve, so a restart in the middle of one (every push
        restarts the bot) leaves the rest of the minis behind with nothing to
        pick them up; this is that pick-up. It also brings back minis that
        crossed alone before the keep-together rule. One parent at a time; never
        raises. Returns how many minis moved."""
        moved = 0
        try:
            for hunt_id, parent_id in PuzzleJsonDb.get_stranded_mini_parents():
                hunt = HuntJsonDb.get_by_attr(id=hunt_id)
                if hunt is None:
                    continue
                carried = await self.sync_minis_side(hunt, parent_id)
                if carried:
                    logger.info("start-up: carried %d mini tab(s) of puzzle %s back to "
                                "their parent's spreadsheet", len(carried), parent_id)
                moved += len(carried)
        except Exception:
            logger.exception("start-up: the check for minis away from their parent failed")
        return moved

    async def _after_minis_moved(self, hunt, parent_id, moved) -> None:
        """Minis' tabs have new page ids: the parent's roll-up links to them
        (and that refresh schedules its matching tab), the board carries their
        sheet links, and each mini's pin has one. Best effort, each on its own."""
        parent = PuzzleJsonDb.get_by_attr(id=parent_id)
        # Each moved mini's Feeds line names its parent's tab. The parent's own
        # move rewrote those lines while the minis were still being carried, so
        # the write may have landed on a tab that has since been replaced by
        # its copy: write them again, on the tabs as they are now. Never raises.
        await self.refresh_header_links(hunt, moved, reload=True)
        if parent is not None:
            try:
                await self.refresh_parent_rollup(hunt, parent)
            except Exception:
                logger.exception("minis of puzzle %s: roll-up refresh failed", parent_id)
        try:
            await self.notifier.board_changed(hunt)
        except Exception:
            logger.exception("minis of puzzle %s: board push failed", parent_id)
        try:
            guild = voice._guild_for_hunt(self.bot, hunt)
            if guild is not None:
                for mini in moved:
                    await self.notifier.refresh_info(guild, hunt, mini)
        except Exception:
            logger.exception("minis of puzzle %s: pin refresh failed", parent_id)

    def _schedule_own_matching_after_move(self, hunt, puzzle):
        """A solve or unsolve has moved *puzzle*'s tabs (its matching tab among
        them) and committed their new page ids: a refresh in flight may have
        written to the old page, and a solved puzzle seldom gets another
        trigger, so schedule one now. Never for a mini."""
        if puzzle.mini_of is None and self._wants_given_matching(puzzle):
            self.schedule_given_matching(hunt, puzzle.id)

    async def _record_brought_back(self, hunt, puzzle, moved_from) -> None:
        """An unsolve has brought *puzzle*'s tab back from the solved
        spreadsheet (*moved_from* is its (page id, on_solved_sheet) before):
        record where it was, so the old address is answered with the new one
        (data.find_moved_sheet), and tell open browsers. Nothing when the tab
        did not cross (an unsolve inside the solve delay, or a failed restore).
        Never raises: the unsolve is already saved."""
        old_page, was_across = moved_from
        if (not was_across or puzzle.on_solved_sheet or not old_page
                or str(puzzle.google_page_id or "") in ("", str(old_page))):
            return
        try:
            SheetMovesDb.record_done(
                hunt.id, puzzle.id, sheet_moves.UNSOLVE, hunt.solved_sheet_id or "",
                str(old_page), "", hunt.google_sheet_id or "", str(puzzle.google_page_id),
                datetime.datetime.now(tz=pytz.UTC))
            await self.notifier.sheet_moved(hunt, [puzzle.id])
        except Exception:
            logger.exception("unsolve: could not record where puzzle %s's tab was", puzzle.id)

    async def _leave_solved(self, guild, hunt, puzzle, after_commit=None):
        """Side effects of leaving the solved state: restore the sheet, commit,
        refresh the metas, unarchive a mini thread, undo a round solve.
        `after_commit` (awaitable callback) runs right after the restore commit,
        where unsolve announces. Returns (failed_group_ids, failed_puzzle_ids).
        """
        failed_puzzle_ids = []
        self._cancel_solve_move(puzzle)
        moved_from = (puzzle.google_page_id, puzzle.on_solved_sheet)
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None and sheet_location.in_group_file(puzzle):
            try:
                await self._unsolve_in_group_file(gsheet_cog, hunt, puzzle)
            except Exception:
                logger.exception("unsolve: sheet restore failed for puzzle %s", puzzle.id)
                failed_puzzle_ids.append(puzzle.id)
        elif gsheet_cog is not None and self._own_file_kw(hunt, puzzle):
            # A file of its own: it keeps its tabs in place (the file moves
            # back), so no index; a mini goes back before the first solved mini
            # in its minimeta's file, by the creation rule (this mini excluded:
            # its tab is still at the solved end).
            restore_idx = None
            if puzzle.mini_of is not None:
                minimeta = PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)
                if minimeta is not None:
                    restore_idx = await gsheet_cog.mini_insert_index(
                        minimeta, [m for m in self.get_minis(minimeta.id) if m.id != puzzle.id])
            try:
                await gsheet_cog.restore_puzzle_from_solved_sheet(
                    puzzle, restore_index=restore_idx, hunt=hunt)
            except Exception:
                # As solve does: a puzzle with no file (its copy failed) or a
                # failed sheet write is badged, not fatal -- the unsolve itself
                # completes, and the DB state below is still committed.
                logger.exception("unsolve: sheet restore failed for puzzle %s", puzzle.id)
                failed_puzzle_ids.append(puzzle.id)
        elif gsheet_cog is not None:
            # Exclude this puzzle from the zone computation: its sheet is still at
            # the solved end (not yet moved), so including it would anchor the zone
            # at the wrong position.
            existing = [p for p in PuzzleJsonDb.get_all_from_hunt(hunt.id) if p.id != puzzle.id]
            try:
                if self._mini_marks_in_place(hunt, puzzle):
                    # A mini's tab stays beside its parent's (see sync_minis_side),
                    # back before the solved minis.
                    await gsheet_cog.mark_unsolved_in_place(
                        puzzle, **await self._mini_block_index(gsheet_cog, puzzle, solved=False))
                else:
                    # Where the tab lands, not where it is: the live spreadsheet (None).
                    restore_idx = await gsheet_cog.compute_insert_index(
                        puzzle.is_target, existing)
                    await gsheet_cog.restore_puzzle_from_solved_sheet(
                        puzzle, restore_index=restore_idx)
                    # Unsolved inside the solve delay: its subpuzzles' tabs
                    # went to the end with it and come back with it. (After
                    # the crossing they are carried by sync_minis_side.)
                    followers = [] if moved_from[1] else self._block_followers(puzzle)
                    if followers:
                        own = 1 + sum(1 for s in puzzle.additional_sheets or []
                                      if s.google_page_id)
                        await gsheet_cog.move_tabs_to_index(
                            gsheet_cog.spreadsheet_of(puzzle), followers, restore_idx + own)
            except Exception:
                # As the files branch: a failed restore (e.g. a Sheets quota
                # 429) is badged, not fatal -- the DB state below is still
                # committed, so the caller's "saved" message is true.
                logger.exception("unsolve: sheet restore failed for puzzle %s", puzzle.id)
                failed_puzzle_ids.append(puzzle.id)

        # Commit AFTER the sheet restore (mirrors solve()'s ordering): restore
        # mutates puzzle.on_solved_sheet/google_page_id and each additional sheet's
        # google_page_id, so committing first would persist stale/dangling ids.
        PuzzleJsonDb.commit(puzzle)
        for sheet in puzzle.additional_sheets:
            SheetsJsonDb.commit(sheet)
        self._schedule_own_matching_after_move(hunt, puzzle)
        self._schedule_minis_side_after(hunt, puzzle)
        if after_commit is not None:
            await after_commit()

        # Recorded and pushed first: the extension follows a browser tab only
        # in the few seconds after its tab left (see after_solve_move).
        await self._record_brought_back(hunt, puzzle, moved_from)
        await self._refresh_links_to_moved(hunt, puzzle, moved_from)

        # Refresh metas so the unsolved answer disappears from the meta sheet.
        # Collected and reported at the end, exactly as solve does (M27): these
        # used to be logged and swallowed, which left the bang's
        # `except SheetRefreshError` unreachable and made it claim
        # ":white_check_mark: Sheets all restored." over a meta sheet still
        # showing the retracted answer.
        failed_group_ids = []
        for tag in puzzle.tags:
            try:
                target_group = TagGroupJsonDb.get_by_attr(id=tag)
                if target_group is not None:
                    await self.refresh_target(hunt, target_group)
            except Exception:
                logger.exception("unsolve: meta refresh failed for group %s", tag)
                failed_group_ids.append(tag)

        # M8: re-render the parent's table so the unsolved mini's answer clears.
        if puzzle.mini_of is not None:
            parent = PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)
            if parent is not None:
                try:
                    await self.refresh_parent_rollup(hunt, parent)
                except Exception:
                    logger.exception("unsolve: minimeta rollup refresh failed for parent %s",
                                     puzzle.mini_of)

        # M8: unarchive the mini-puzzle thread.
        if puzzle.mini_of is not None and guild is not None:
            thread = guild.get_channel_or_thread(puzzle.channel_id)
            if thread is not None:
                try:
                    await thread.edit(archived=False)
                except Exception:
                    logger.exception("Failed to unarchive mini-puzzle thread %s", puzzle.channel_id)

        # Mirror round-solve undo if this puzzle was a round meta.
        for tag in puzzle.tags:
            round_ = TagGroupJsonDb.get_by_attr(id=tag)
            if round_ and round_.target_puzzle_id == puzzle.id:
                round_.solve_time = None
                round_.status = "active"
                TagGroupJsonDb.commit(round_)
        hidden = TagGroupJsonDb.get_minimeta_group(puzzle.id)
        if hidden is not None:
            hidden.solve_time = None
            hidden.status = "active"
            TagGroupJsonDb.commit(hidden)
        if sheet_location.in_group_file(puzzle):
            await self._settle_group_file_folder(hunt, puzzle.google_sheet_id)
        if puzzle.is_target:
            category_order.schedule(guild, hunt)
        return failed_group_ids, failed_puzzle_ids

    @pushes_board(matching=True)
    async def solve(self, guild, hunt, puzzle, solution, *, solved_by=None, allow_short: bool = False,
                    backsolved: bool = False, solver_id=None):
        """Mark a puzzle solved: set status/solution/solve_time, refresh metas,
        stamp the round solve_time if this is the round's meta, archive the sheet,
        and persist. RAISES on Sheets failure; edges decide tolerance and
        presentation (channel reposition + embed live at the edges).

        `backsolved` records the solve with the `backsolved` status instead of
        `solved`; nothing else differs. `solver_id` is the solver's Discord user
        id, for the line the solve is announced with (notifier.choose_solve_line).

        Returns True if the solve was applied, False if rejected (empty solution
        with no existing solution — matches _solve_impl's guard). Raises
        SheetRefreshError at the very end (after archive + commit) if one or more
        meta sheets failed to refresh — the solve itself is fully applied; each
        failed meta is badged for the dashboard.

        Raises AnswerCountShort before any write when the solve would leave
        fewer answers than a declared count, unless allow_short (the caller
        confirmed: the count then becomes the answers recorded)."""
        solution = solution.strip().upper()
        if solution == "" and puzzle.solution in [None, ""]:
            return False
        shortfall = solve_shortfall(puzzle, solution)
        if shortfall is not None and not allow_short:
            raise AnswerCountShort(*shortfall)

        was_solved, old_solution = puzzle.solved, puzzle.solution or ""
        with self._mini_count_follows(puzzle):
            puzzle.status = "solved"
            added = record_solve(puzzle, solution, by=solved_by)
            if backsolved:
                # After record_solve, which labels a puzzle entering solved "solved".
                puzzle.status = BACKSOLVED_STATUS
            targets = self._placed_targets(puzzle, self._auto_place_new(puzzle))
            puzzle.solve_time = datetime.datetime.now(tz=pytz.UTC)
            puzzle.solved_by = solved_by
            self._choose_solve_line(puzzle, solver_id)
            PuzzleJsonDb.commit(puzzle)
            if not was_solved:
                await self._announce_to_fed(guild, puzzle, "solved", old_solution, puzzle.solution,
                                            targets=targets)
            elif puzzle.solution != old_solution:
                await self._announce_to_fed(guild, puzzle, "added", old_solution, puzzle.solution,
                                            answer=added, targets=targets)

            failed_group_ids, failed_puzzle_ids = await self._enter_solved(guild, hunt, puzzle)
            # Complete now: drop feeds tags to metas holding none of its answers.
            failed_group_ids.extend((await self._untag_unused_feeds(puzzle, guild, hunt))[1])

        if failed_group_ids or failed_puzzle_ids:
            raise SheetRefreshError(failed_group_ids=failed_group_ids, failed_puzzle_ids=failed_puzzle_ids)
        return True

    @pushes_board(matching=True)
    async def unsolve(self, guild, hunt, puzzle):
        """Clear a puzzle's solve state and restore its sheet.

        For mini-puzzles (mini_of set), also unarchives the thread.
        """
        was_solved, old_solution = puzzle.solved, puzzle.solution or ""

        async def _announce():
            # Every answer change is announced, partials too (user, 2026-11-26).
            if was_solved:
                await self._announce_to_fed(guild, puzzle, "unsolved", old_solution, "")
            elif old_solution:
                await self._announce_to_fed(guild, puzzle, "cleared", old_solution, "")

        with self._mini_count_follows(puzzle):
            puzzle.status = UNSOLVED_STATUS
            record_unsolve(puzzle)
            puzzle.solve_time = None
            puzzle.solved_by = None
            # _leave_solved commits (after the sheet restore).
            failed_group_ids, failed_puzzle_ids = await self._leave_solved(
                guild, hunt, puzzle, after_commit=_announce)

        # Last, so everything above still runs. The DB mutation is committed and
        # pushes_board fires on this error by design -- only a meta sheet is
        # stale, and !rebuild is the right remedy, which is what the message says.
        if failed_group_ids or failed_puzzle_ids:
            raise SheetRefreshError(failed_group_ids=failed_group_ids,
                                    failed_puzzle_ids=failed_puzzle_ids)

    @pushes_board(matching=True)
    async def convert_to_puzzle(self, guild, hunt, puzzle, *, warnings=None):
        """Demote a metapuzzle back to an ordinary puzzle (ctx-free seam for the
        !convert_to_puzzle bang and the web endpoint).

        Deletes the round whose meta this puzzle is — which ORPHANS every feeder
        tagged to that round — drops the round id from the puzzle's
        tags, clears the is_target flag, commits, and reverts the puzzle's sheet
        restructure. Mirrors solve's durability ordering: the DB mutation is
        committed before the sheet revert, so a Sheets failure (which
        demote_tab_to_puzzle raises) leaves the demotion saved; the edge presents
        it as a non-fatal warning.

        Returns the number of feeders orphaned by the round deletion (every puzzle
        that was tagged to the deleted round, excluding the meta itself).
        *warnings*: a list that what to tell people is added to, whether or not
        this raises: a chat Discord would not delete, a category left standing."""
        orphaned = len(self.feeders_orphaned_by_convert(puzzle))
        # Their Feeds lines link here; collected before the group delete.
        feeders = self._feeders_of(puzzle) if self._gsheet_cog(hunt) is not None else []
        # Captured before the group delete drops its id from puzzle.tags — see
        # _refresh_host_target_glyphs.
        host_group_ids = list(getattr(puzzle, "tags", None) or [])
        target_group = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
        if target_group is not None:
            # A SPLIT round owns several Discord categories mapped only by its
            # join rows, which FK-cascade off the tag_group row — handle the
            # Discord footprint BEFORE the row delete (same ordering as
            # delete_round/delete_hunt), or the categories are orphaned with
            # no map left to find them by. Legacy single-category rounds keep
            # today's behaviour: everything stays physically in place.
            chat = group_chat.channel(guild, target_group) if guild is not None else None
            if guild is not None and category_layout.is_split(
                    target_group, TagGroupCategoryDb):
                left = await self._teardown_converted_group_categories(
                    guild, hunt, target_group)
                if warnings is not None:
                    warnings.extend(self._left_standing_warnings(left))
            # Read before the delete: the minis are found through this
            # group's target, and the delete takes their subpuzzle tags with it.
            minis = PuzzleJsonDb.get_minis(puzzle.id)
            # Into a hidden group of their own FIRST: the group delete takes
            # every tag into it, and a mini whose tag went with no new one
            # written has no parent and is found by nothing.
            self._rehome_minis(hunt, puzzle, minis, hidden=True)
            # Read before the delete takes the tags: its members, for rule 8.
            group_file = getattr(target_group, "google_sheet_id", "") or ""
            members = ([p.id for p in PuzzleJsonDb.get_all_from_tag_group(target_group.id)
                        if p.id != puzzle.id]
                       if isinstance(group_file, str) and group_file
                       and sheet_location.groups_get_files(hunt) else [])
            TagGroupJsonDb.delete(target_group.id)
            if chat is not None:
                # The group has ended, so its chat goes, wherever it sits (user,
                # 2026-12-31). After the row: what was said can't be got back.
                told = await self._delete_ended_groups_chat(guild, hunt, chat)
                if told is not None and warnings is not None:
                    warnings.append(told)
            if members or (isinstance(group_file, str) and group_file
                           and sheet_location.groups_get_files(hunt)):
                # The group is gone, as if deleted keeping its puzzles (user,
                # 2026-12-25): each member left feeding nothing goes back to a
                # file of its own, and the file is this puzzle's own again once
                # only its tabs are left. Scheduled: the edge holds their locks.
                self._spawn_sheet_task(
                    sheet_ops.after_group_deleted(self, hunt, group_file, members),
                    f"the sheets of group {target_group.id}, converted to a puzzle")
            # Drop every edge to the deleted group (normally just the 'target'
            # self-edge), not just puzzle.tags — leaving one in tag_edges makes the
            # next commit's tag-sync try to INSERT a row against the tag_group we
            # just deleted, failing with an IntegrityError.
            puzzle.tag_edges.pop(target_group.id, None)
            if target_group.id in puzzle.tags:
                puzzle.tags.remove(target_group.id)
        # Back to a plain puzzle: re-render the pinned welcome for the new kind,
        # and re-glyph the hosts that just stopped having a sub-target.
        await self._clear_target_status(
            guild, hunt, puzzle,
            [gid for gid in host_group_ids
             if target_group is None or gid != target_group.id])

        await self.refresh_header_links(hunt, feeders, reload=True)

        # Same guard as delete_minis: demote only a tab the bot actually
        # promoted. convert_to_type commits is_target BEFORE promote_tab_to_group,
        # so a Sheets failure there leaves a targeted puzzle on an untouched tab —
        # demoting that deletes columns A-D of an ordinary solver grid.
        await self._demote_tab_if_promoted(hunt, puzzle)
        if target_group is not None:
            # Its minis (rehomed above) have their table back straight after the
            # demote stripped it.
            await self._refresh_parent_rollup_safe(hunt, puzzle, "convert_to_puzzle")
        return orphaned

    async def absorb_category(self, guild, hunt, category):
        """Adopt a HAND-MADE category into the hunt's layout: relocate every
        puzzle channel in *category* through the general split/overflow
        machinery (solved puzzles land on the solved side; general splits or
        allocates overflow as needed), delete any hand-made solve-divider
        channel, and delete the category itself once fully emptied. The
        cleanup path for categories split by hand before the overflow engine
        existed.

        Refuses (ValueError) a category the engine already manages — a
        group's/hunt's home or a split/overflow member — absorbing one of
        those would fight the layout the bot itself maintains.

        Channels that aren't this hunt's puzzles are left in place and
        reported; any of those (or a failed move) keeps the category alive.
        Returns {"moved", "skipped", "failed", "deleted"}."""
        if category_layout.is_managed_category(category.id):
            raise ValueError("cannot absorb a bot-managed category")
        moved, skipped, failed = 0, [], []
        blockers = 0
        for ch in list(category.channels):
            if getattr(ch, "name", "") == self._SOLVE_DIVIDER_NAME:
                try:
                    await ch.delete(reason=self._DISCORD_DELETE_REASON)
                except Exception:
                    logger.exception("absorb_category: could not delete divider %s", ch.id)
                    blockers += 1
                continue
            puzzle = PuzzleJsonDb.get_by_attr(channel_id=ch.id)
            if puzzle is None or puzzle.hunt_id != hunt.id:
                skipped.append(getattr(ch, "name", str(getattr(ch, "id", "?"))))
                blockers += 1
                continue
            if await category_layout.move_channel_to_owner(
                    guild, hunt, HuntCategoryDb, ch, puzzle.solved):
                moved += 1
            else:
                failed.append(puzzle.name)
                blockers += 1
        deleted = False
        if blockers == 0:
            try:
                await category.delete(reason=self._DISCORD_DELETE_REASON)
                deleted = True
            except Exception:
                logger.exception("absorb_category: could not delete category %s",
                                 category.id)
        return {"moved": moved, "skipped": skipped, "failed": failed,
                "deleted": deleted}

    async def _teardown_converted_group_categories(self, guild, hunt, tag_group) -> list:
        """convert_to_puzzle's category handling for a SPLIT round: every member
        puzzle (including the demoted meta itself) keeps its channel, so
        relocate them all out of the doomed categories — into a sibling group
        they're also tagged to, else the hunt's general container — with the
        chats and puzzles of other groups folded in here, then tear the
        categories and join rows down. Best-effort per channel: one that cannot
        be moved is left in place, and its category with it. Returns the names
        of the categories left standing."""
        owned = {r.category_id
                 for r in category_layout.group_categories(tag_group, TagGroupCategoryDb)}
        members = PuzzleJsonDb.get_all_from_tag_group(tag_group.id)
        for member in members:
            if not member.channel_id:
                continue
            channel = guild.get_channel(member.channel_id)
            if channel is None or channel.category_id not in owned:
                continue
            # *owned*: a nested meta's home is one of these categories, and "it is
            # home already" must not pass for moved out.
            await self._relocate_kept_puzzle(guild, hunt, tag_group, member, channel, owned)
        await self._move_out_foreign_puzzles(
            guild, hunt, owned, {p.channel_id for p in members if p.channel_id})
        await self._move_out_other_chats(guild, hunt, tag_group)
        left: list = []
        # The group's own chat is the caller's to delete, once the group has gone.
        if not await category_layout.delete_group_categories(
                guild, tag_group, TagGroupCategoryDb, left=left,
                keep_channel_ids=frozenset({group_chat.channel_id(guild, tag_group)})):
            # The moves above shrank the group enough for the background
            # clean-up to undo its split: one category is left.
            await category_layout.delete_single_category(
                guild, tag_group, tag_group.category_id, left=left)
        return left

    async def _delete_ended_groups_chat(self, guild, hunt, chat) -> "str | None":
        """Delete the general chat of a group that no longer exists. When Discord
        refuses, move it to the hunt's general category, where !reconcile looks
        for channels that belong to nothing. Returns what to tell people, or None
        when it has gone."""
        if await group_chat.delete(chat):
            return None
        told = f"Discord refused to delete the group's general chat ({chat.mention})."
        if await category_layout.move_channel_to_owner(guild, hunt, HuntCategoryDb, chat, False):
            return told + " It belongs to no group now; `!reconcile` lists it."
        return told + " It belongs to no group now: delete it by hand."

    @staticmethod
    def _left_standing_warnings(names) -> list:
        return [f"The Discord category {name} was not deleted: a channel in it is still in use, "
                "or that couldn't be checked." for name in names]

    async def _move_out_other_chats(self, guild, hunt, tag_group) -> list:
        """Move every other group's chat in *tag_group*'s categories to the hunt's
        general category, as those groups' own puzzle channels are. Called last
        before the categories are torn down, so a group folded in while the rest
        was going on is seen too. Returns the chats that would not move; the
        teardown leaves those, and their category."""
        chats = []
        for category_id in {tag_group.category_id} | {
                row.category_id for row in TagGroupCategoryDb.get_for_group(tag_group.id)}:
            category = category_layout._category_by_id(guild, category_id)
            if category is not None:
                chats += group_chat.other_groups_chats(category, tag_group)
        stuck = []
        for chat in chats:
            was_in = chat.category_id
            if not await category_layout.move_channel_to_owner(
                    guild, hunt, HuntCategoryDb, chat, False):
                logger.warning("chat %s could not be moved out of category %s", chat.id, was_in)
                stuck.append(chat)
                continue
            await self._wait_until_left(chat, was_in)
            await self._name_moved_chat(chat, TagGroupJsonDb.get_by_chat_channel(chat.id))
        return stuck

    async def _name_moved_chat(self, chat, tag_group):
        """Give *chat*, just moved, the name it should have where it is now: the
        plain one may be taken there, or free again. Logs, never raises."""
        try:
            want = group_chat.name_for(chat, tag_group.name)
            if self.needs_rename(chat, want):
                await self.safe_rename(chat, want)
        except Exception:  # noqa: BLE001
            logger.warning("could not rename the moved chat %s", chat.id, exc_info=True)

    async def _move_out_foreign_puzzles(self, guild, hunt, category_ids,
                                        member_channel_ids) -> list:
        """Move the puzzle channels in *category_ids* that are not in
        *member_channel_ids* (a folded group's own puzzles) to the hunt's general
        category. Returns the puzzles whose channels would not move."""
        not_moved = []
        for category_id in category_ids:
            category = category_layout._category_by_id(guild, category_id)
            if category is None:
                continue
            for channel in list(category.channels):
                if getattr(channel, "name", "") == self._SOLVE_DIVIDER_NAME:
                    continue
                if channel.id in member_channel_ids:
                    continue
                foreign_puzzle = PuzzleJsonDb.get_by_attr(channel_id=channel.id)
                if foreign_puzzle is None:
                    continue
                if not await category_layout.move_channel_to_owner(
                        guild, hunt, HuntCategoryDb, channel, foreign_puzzle.solved):
                    not_moved.append(foreign_puzzle)
        return not_moved

    def feeders_orphaned_by_convert(self, puzzle):
        """Read-only: the feeders that converting *puzzle* back to a feeder would
        orphan — every puzzle tagged to its tag group except the meta itself.
        Powers the web convert confirm, which must name the orphan count up front.
        Returns [] if the puzzle backs no group."""
        target_group = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
        if target_group is None:
            return []
        return [
            p for p in PuzzleJsonDb.get_all_from_tag_group(target_group.id)
            if p.id != puzzle.id
        ]

    # --- delete_puzzle / delete_round --- ctx-free delete seams ----------------

    _DISCORD_DELETE_REASON = "bot-delete"
    _SOLVE_DIVIDER_NAME = "———solved———"

    async def _safe_delete_channel(self, guild, channel_id):
        """Delete a Discord channel OR thread by id, tolerating already-missing or
        rate-limited. Returns True if deleted, False otherwise. Guild=None is a no-op.

        get_channel_or_thread, not get_channel: a mini-puzzle's channel_id is a thread
        snowflake and threads live in a separate cache, so get_channel alone reports
        "already gone" and silently leaves the thread behind. The fetch fallback covers
        the archived case — minis archive on solve, and archived threads are dropped
        from that cache, so a solved mini's thread is only reachable over the API.
        """
        if guild is None or not channel_id:
            return False
        channel = guild.get_channel_or_thread(channel_id)
        if channel is None:
            try:
                channel = await guild.fetch_channel(channel_id)
            except discord.NotFound:
                return False
            except (discord.RateLimited, discord.HTTPException):
                logger.exception("delete: could not fetch channel %s", channel_id)
                return False
        try:
            await channel.delete(reason=self._DISCORD_DELETE_REASON)
            return True
        except discord.NotFound:
            return False
        except (discord.RateLimited, discord.HTTPException):
            logger.exception("delete: could not delete channel %s", channel_id)
            return False

    @pushes_board(matching=_not_a_mini)
    @syncs_sheet_files()
    async def delete_puzzle(self, guild, hunt, puzzle, *, refresh_parent=True,
                            clue_targets=None):
        """Delete a puzzle: sheet tab, DB record, Discord channel, then refresh any
        parent metas. Ctx-free seam for !delete_puzzle and the web endpoint.
        The group's file stays, also when its tab is the last one there
        (_leave_a_notes_tab).
        Guild may be None (skips channel deletion).
        A mini's parent is refreshed here too (_after_minis_removed: its roll-up
        re-rendered, or its tab put back once no mini is left), so !delete_puzzle
        in a mini's thread and delete_mini reach the same place. A caller deleting
        several minis, or the parent itself, passes ``refresh_parent=False`` and
        does that once itself.
        The tables its clues were on are redrawn too (_settle_clue_targets): the
        clues go with the row (FK cascade), and a puzzle holds a tag onto such a
        group only by chance (never a mini). A caller deleting several minis
        passes a ``clue_targets`` set: this call adds its clues' target puzzle ids
        to it and settles nothing, so the caller settles the batch once.
        Raises SheetRefreshError if a parent meta refresh fails (deletion already committed
        and channel already deleted). The bang edge should send warnings to the hunt
        general channel rather than ctx.send after calling this.
        Raises ValueError if the puzzle is a target (meta/capstone/runaround): deleting
        it as an ordinary puzzle would orphan its tag_group.target_puzzle_id.
        Returns whether its Discord channel is gone (True when it had none, or
        guild is None); False means _safe_delete_channel could not delete it.
        A raised SheetRefreshError carries the same as ``channel_deleted``."""
        if puzzle.is_target:
            raise ValueError(
                "cannot delete a target puzzle; delete its tag group or "
                "demote the target first"
            )
        # A mini is found by its subpuzzle tag (mini_of), and nothing deletes a
        # mini's row when its parent's goes -- so deleting their parent left the
        # rows behind with no parent, and a mini with no parent is no longer
        # excluded by the unassigned rule (placements.is_unassigned_puzzle reads
        # mini_of). They surfaced as unassigned feeders on the sheet and the
        # board, each holding a thread id whose parent channel had just been
        # deleted (M1).
        #
        # Deleted directly rather than through delete_mini: that seam re-renders
        # the parent's rollup after every removal, and the parent is about to be
        # deleted -- its own docstring warns against exactly that. Recursion is
        # bounded because a mini has no children of its own.
        batch = clue_targets if clue_targets is not None else set()
        for mini in PuzzleJsonDb.get_minis(puzzle.id):
            await self.delete_puzzle(guild, hunt, mini, refresh_parent=False,
                                     clue_targets=batch)
        # Its minis are gone: a Minimeta group it owned has no subpuzzles left.
        if not puzzle.mini_of:
            self._drop_empty_minimeta_group(puzzle.id)
        # Extra sheets first. A puzzle with its own file (files mode, not a mini)
        # loses the whole file below, tabs and all; any extra that is not in that
        # file -- every extra of a mini (its tabs are in its parent's file) and of
        # a tabs-hunt puzzle -- must have its tab removed here or it is left
        # behind (seen on the test site, 2026-12-12).
        own_file = puzzle.google_sheet_id if sheet_location.has_own_file(puzzle) else None
        for sheet in list(puzzle.additional_sheets or []):
            if own_file and sheet.google_sheet_id == own_file:
                continue
            await self._delete_additional_sheet(hunt, puzzle, sheet)
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None:
            await self._leave_a_notes_tab(hunt, gsheet_cog, puzzle)
            await gsheet_cog.delete_puzzle_spreadsheet(puzzle)
        target_groups = [TagGroupJsonDb.get_by_attr(id=tag) for tag in puzzle.tags]
        parent = (PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)
                  if puzzle.mini_of and refresh_parent else None)
        mini_group = (TagGroupJsonDb.get_by_attr(id=puzzle.mini_group_id)
                      if puzzle.mini_of and puzzle.mini_group_id else None)
        batch.update(self._clue_target_ids(hunt, puzzle))
        PuzzleJsonDb.delete(puzzle.id)
        # A mini's row is gone: take its answers off its group's hand-set Expect,
        # and drop its parent's hidden group if it was the last, before any
        # refresh below can raise. Every mini delete passes through here
        # (delete_mini, delete_minis, !delete_puzzle in its thread).
        if puzzle.mini_of:
            self._drop_given_group(puzzle.id)
            self._shift_hand_set_expected(mini_group, -(puzzle.expected_answers or 1))
            self._drop_empty_minimeta_group(puzzle.mini_of)
        failed = await self.refresh_targets(hunt, target_groups)
        if clue_targets is None:
            failed += await self._settle_clue_targets(
                hunt, batch, {g.id for g in target_groups if g is not None},
                unlink_parent_id=puzzle.mini_of)
        channel = guild.get_channel(puzzle.channel_id) \
            if guild is not None and puzzle.channel_id else None
        category = getattr(channel, "category", None)
        channel_deleted = (guild is None or not puzzle.channel_id
                           or await self._safe_delete_channel(guild, puzzle.channel_id))
        if guild is not None:
            try:
                await voice.delete_puzzle_voice_now(guild, puzzle)
            except Exception:
                logger.exception("delete_puzzle: voice channel delete failed for %s", puzzle.id)
        # A puzzle deletion is the most common shrink event — trigger the
        # vacated owner's consolidation (reclaim/fold/un-split), resolved
        # across both join tables, in the background. Best-effort: the guild
        # cache may not yet reflect the channel deletion (it updates on the
        # gateway event), in which case the next drop catches it instead.
        if category is not None:
            category_layout.maybe_consolidate_category(guild, category)
        settle_error = (await self._after_minis_removed(hunt, parent)
                        if parent is not None else None)
        error = self._merge_sheet_errors(
            SheetRefreshError(failed_group_ids=failed) if failed else None, settle_error)
        if error is not None:
            error.channel_deleted = channel_deleted
            raise error
        return channel_deleted

    async def _leave_a_notes_tab(self, hunt, gsheet_cog, puzzle) -> None:
        """Before *puzzle*'s tab is deleted: when it is the ONLY one in a group's
        file, give the file a notes tab, as a plain group's is made with. The
        group lives on and keeps its spreadsheet, and Google refuses to delete a
        spreadsheet's last tab. Raises when that fails, so nothing is deleted;
        a second try finds two tabs and adds none."""
        file_id = puzzle.google_sheet_id
        if (not sheet_location.in_group_file(puzzle)
                or file_id in (hunt.google_sheet_id, hunt.solved_sheet_id)):
            return
        tabs = [s["properties"] for s in (await gsheet_cog.sheet_list(file_id))["sheets"]]
        if [str(tab["sheetId"]) for tab in tabs] != [str(puzzle.google_page_id)]:
            return
        groups = TagGroupJsonDb.groups_of_file(hunt.id, file_id)
        # A target made with its group has the group's name, and so has its tab.
        title = gsheet_cog._unique_name(groups[0].name if groups else "Notes",
                                        [tab["title"] for tab in tabs])
        page = await gsheet_cog.create_blank_tab(file_id, title, 0)
        SheetFilesDb.set_notes_page(hunt.id, file_id, page)

    @staticmethod
    def _clue_target_ids(hunt, puzzle) -> set:
        """The target puzzle ids its clues are assigned to, read BEFORE the row
        (and, by FK cascade, the clues) goes. Best-effort: a failed read is logged
        and costs only the redraw, never the delete."""
        try:
            return {e.target_puzzle_id
                    for e in EvidenceJsonDb.get_all(hunt.id, source_puzzle_id=puzzle.id)
                    if e.target_puzzle_id}
        except Exception:
            logger.exception("delete_puzzle: could not read clues of %s", puzzle.id)
            return set()

    async def _settle_clue_targets(self, hunt, target_ids, refreshed_group_ids,
                                   unlink_parent_id=None) -> list:
        """After a puzzle's clues were deleted with it, redraw the roll-up of each
        group targeted by a puzzle in *target_ids* (skipping a puzzle that targets
        no group, and groups in *refreshed_group_ids*, already redrawn). With
        *unlink_parent_id* (the deleted mini's parent), the parent's 'informs'
        tag onto that group goes first when no clue of the parent or its
        remaining minis is still on it (_unlink_informs_unlocked: the same rule as
        unlink_informs_for_evidence, without its lock -- the caller may hold the
        parent's lock). A clue on the parent itself needs neither: the parent's own
        settling redraws it. Returns the failed group ids; never raises."""
        failed: list = []
        done = set(refreshed_group_ids)
        for target_id in sorted(target_ids):
            if target_id == unlink_parent_id:
                continue
            group = None
            try:
                group = TagGroupJsonDb.get_by_attr(target_puzzle_id=target_id)
                if group is None or group.id in done:
                    continue
                done.add(group.id)
                if unlink_parent_id is not None:
                    parent = PuzzleJsonDb.get_by_attr(id=unlink_parent_id)
                    if parent is not None and await self._unlink_informs_unlocked(
                            hunt, parent, group, target_id):
                        continue        # untag_from redrew the group
            except SheetRefreshError as exc:
                failed.extend(exc.failed_group_ids or [])
                continue
            except Exception:
                logger.exception("delete_puzzle: could not settle clue target %s", target_id)
                continue
            failed += await self.refresh_targets(hunt, [group])
        return failed

    async def _after_minis_removed(self, hunt, parent) -> "SheetRefreshError | None":
        """Settle *parent*'s sheet once minis of it are deleted. The last mini of a
        parent that is no visible group's target: its hidden group (and that group's
        rollups row) went with it, so there is no table left to render and the tab
        goes back to the ordinary layout. Otherwise the table (on the visible
        group, or the hidden group of the minis still there) is re-rendered once.
        The deletion is committed by now, so a Sheets failure is RETURNED, not
        raised, for the caller to raise last (after the rest of its work): a
        SheetRefreshError carrying the group's id (a failed render) or the parent's
        id as a stale target tab (a failed demote -- the group and its roll-up row
        are gone, so only this error records it). Any other exception (the DB
        reads) is logged and swallowed."""
        try:
            no_minis_left = (not PuzzleJsonDb.get_minis(parent.id)
                             and TagGroupJsonDb.get_by_attr(target_puzzle_id=parent.id) is None)
            group = (TagGroupJsonDb.get_by_attr(target_puzzle_id=parent.id)
                     or TagGroupJsonDb.get_minimeta_group(parent.id))
        except Exception:
            logger.exception("minis removed: could not settle parent %s", parent.id)
            return None
        if no_minis_left and self._wants_given_matching(parent):
            # The table below is not redrawn (refresh_parent_rollup schedules it).
            self.schedule_given_matching(hunt, parent.id)
        try:
            if no_minis_left:
                await self._demote_tab_if_promoted(hunt, parent)
            else:
                await self.refresh_parent_rollup(hunt, parent)
        except Exception:
            logger.exception("minis removed: sheet refresh failed for parent %s", parent.id)
            if no_minis_left:
                return SheetRefreshError(stale_target_tab_ids=[parent.id])
            return SheetRefreshError(failed_group_ids=[group.id] if group is not None else [])
        return None

    @pushes_board(matching=True)
    @syncs_sheet_files()      # deletes its puzzles' files itself, not through delete_puzzle
    async def delete_round(self, guild, hunt, tag_group, keep_puzzles=True):
        """Delete a group's Discord category (including its solved-divider channel)
        and the group DB record. Per-puzzle/channel failures are isolated: one
        failure is logged and the run continues. Guild may be None (skips all
        Discord operations). Returns the list of puzzle names whose Discord
        channel could not be deleted or relocated.

        keep_puzzles (default True): only tear down the round's own footprint —
        its target puzzle (sheet + DB + channel) if it has one, or its dedicated
        chat channel if it doesn't (a target-less Group round) — and relocate
        every other member puzzle's Discord channel into the hunt's general
        category instead of deleting it (their DB rows/sheets are untouched
        either way). Pass keep_puzzles=False for the old all-or-nothing
        behavior that deletes every member puzzle.

        Full delete (keep_puzzles=False) still protects any member puzzle that is a DIFFERENT tag
        group's target — deleting it would orphan the nested group's
        target_puzzle_id, the same case delete_puzzle forbids outright — and
        refreshes every other tag group fed by a deleted puzzle, so neither
        path can orphan a nested meta's target_puzzle_id or leave a stale
        contribution row on an unrelated meta's sheet. The protected puzzle's
        channel is relocated out of the round category (below).
        """
        narrow = keep_puzzles
        all_puzzles = PuzzleJsonDb.get_all_from_tag_group(tag_group.id)

        if narrow:
            target_puzzle = next(
                (p for p in all_puzzles
                 if tag_group.target_puzzle_id and p.id == tag_group.target_puzzle_id),
                None,
            )
            to_delete = [target_puzzle] if target_puzzle else []
            to_keep = [p for p in all_puzzles if p is not target_puzzle]
        else:
            # Delete only this round's own target and members tagged
            # EXCLUSIVELY to this group. A member also tagged to another group
            # (a shared feeder, or a nested meta whose target puzzle also
            # happens to feed this round) is kept and relocated instead —
            # deleting it would remove it from the other group too, or (for a
            # nested meta's target) orphan that group's target_puzzle_id, the
            # same case delete_puzzle forbids outright. Kept members are
            # auto-untagged from this group when its row is deleted below.
            to_delete = full_delete_puzzles(tag_group, all_puzzles)
            to_keep = [p for p in all_puzzles if p not in to_delete]

        # A mini has no visible tag, only its hidden `subpuzzle` tag (see
        # create_mini), so get_all_from_tag_group never returns it and neither
        # branch could ever have swept them -- they were orphaned instead (M1).
        # Extend AFTER to_keep is computed, and only over what is actually being deleted:
        # the narrow branch RELOCATES its members, and a relocated puzzle's
        # minis must move with it, not die with the round.
        for parent in list(to_delete):
            to_delete.extend(PuzzleJsonDb.get_minis(parent.id))

        # Kept puzzles feeding this round's target lose it from their Feeds line.
        deleted_ids = {p.id for p in to_delete}
        orphaned_feeders = [
            p for p in to_keep
            if tag_group.target_puzzle_id and p.id not in deleted_ids
            and p.has_edge(tag_group.id, "feeds")
        ]

        failed_channels = []
        other_fed_group_ids = set()
        clue_targets: set = set()
        deleted_files = set()
        # The group's file. When every puzzle with a tab in it is being
        # deleted and no other group names it, the whole file goes in one
        # call: the last tab of a spreadsheet cannot be deleted on its own.
        group_file = getattr(tag_group, "google_sheet_id", "") or ""
        if not isinstance(group_file, str):
            group_file = ""
        if group_file and await self._delete_whole_group_file(
                hunt, tag_group, group_file, deleted_ids):
            deleted_files.add(group_file)
        for puzzle in to_delete:
            # Its clues go with its row (FK cascade): note the tables they were on.
            clue_targets |= self._clue_target_ids(hunt, puzzle)
            gsheet_cog = self._gsheet_cog(hunt)
            if puzzle.google_sheet_id and puzzle.google_sheet_id in deleted_files:
                # Its tab was in a file deleted above: its parent's (a mini,
                # parents come first) or the group's -- nothing left to delete.
                gsheet_cog = None
            elif sheet_location.has_own_file(puzzle):
                deleted_files.add(puzzle.google_sheet_id)
            if gsheet_cog is not None:
                try:
                    await gsheet_cog.delete_puzzle_spreadsheet(puzzle)
                except Exception:
                    logger.exception("delete_round: sheet delete failed for puzzle %s", puzzle.id)
            other_fed_group_ids.update(tag for tag in puzzle.tags if tag != tag_group.id)
            PuzzleJsonDb.delete(puzzle.id)
            if guild is not None and puzzle.channel_id:
                if not await self._safe_delete_channel(guild, puzzle.channel_id):
                    failed_channels.append(puzzle.name)
            if guild is not None:
                try:
                    await voice.delete_puzzle_voice_now(guild, puzzle)
                except Exception:
                    logger.exception("delete_round: voice channel delete failed for %s", puzzle.id)
        # Puzzles were deleted directly, not through delete_puzzle: a deleted
        # parent's hidden Minimeta group has no subpuzzles left, so drop it here.
        for puzzle in to_delete:
            if not puzzle.mini_of:
                self._drop_empty_minimeta_group(puzzle.id)
            else:
                self._drop_given_group(puzzle.id)

        # A deleted puzzle may also feed an UNRELATED tag group's target (this
        # round's own tag_group is excluded above); refresh those so their
        # contribution tables don't keep a stale row for the deleted puzzle.
        if other_fed_group_ids:
            other_target_groups = [
                TagGroupJsonDb.get_by_attr(id=gid) for gid in other_fed_group_ids
            ]
            failed_refresh = await self.refresh_targets(hunt, other_target_groups)
            if failed_refresh:
                logger.error(
                    "delete_round: failed to refresh target groups %s after deleting "
                    "member puzzles of group %s", failed_refresh, tag_group.id)
        # The tables the deleted puzzles' clues were on (a mini holds no tag onto
        # such a group, so the refresh above misses it): once each for the whole
        # delete, skipping this group and the ones just refreshed.
        clue_failed = await self._settle_clue_targets(
            hunt, clue_targets - deleted_ids, other_fed_group_ids | {tag_group.id})
        if clue_failed:
            logger.error(
                "delete_round: failed to redraw clue targets %s after deleting "
                "member puzzles of group %s", clue_failed, tag_group.id)

        if to_keep and guild is not None:
            owned_category_ids = {tag_group.category_id} if tag_group.category_id else set()
            owned_category_ids |= {
                row.category_id for row in TagGroupCategoryDb.get_for_group(tag_group.id)
            }
            for puzzle in to_keep:
                if not puzzle.channel_id:
                    continue
                channel = guild.get_channel(puzzle.channel_id)
                if channel is None or channel.category_id not in owned_category_ids:
                    continue
                if not await self._relocate_kept_puzzle(
                        guild, hunt, tag_group, puzzle, channel, owned_category_ids):
                    failed_channels.append(puzzle.name)

        # Both modes: the group's chat is part of its own footprint. A full
        # delete used to skip it, and the legacy single-category teardown below
        # only deletes the divider and the category (Discord does not cascade),
        # so the chat was orphaned at guild root.
        if guild is not None:
            group_chat_ch = group_chat.channel(guild, tag_group)
            if group_chat_ch is not None:
                if not await self._safe_delete_channel(guild, group_chat_ch.id):
                    failed_channels.append(tag_group.name)

        # Relocate FOREIGN channels — ones physically inside this group's owned
        # categories whose puzzle is NOT a member of this group at all (e.g. a
        # channel-home meta consolidated/promoted into this category, plus its
        # feeders). all_puzzles/to_delete/to_keep only cover this group's own
        # members, so these would otherwise be missed here and then be
        # left where they are, and the category with them. Move them to the
        # hunt's general category BEFORE that teardown; their DB rows/edges
        # belong to another group and are left untouched. Then those groups'
        # chats: here, last, so one folded in while the puzzles above were being
        # deleted is moved too.
        if guild is not None:
            foreign_owned_category_ids = {tag_group.category_id} if tag_group.category_id else set()
            foreign_owned_category_ids |= {
                row.category_id for row in TagGroupCategoryDb.get_for_group(tag_group.id)
            }
            for foreign_puzzle in await self._move_out_foreign_puzzles(
                    guild, hunt, foreign_owned_category_ids,
                    {p.channel_id for p in all_puzzles if p.channel_id}):
                failed_channels.append(foreign_puzzle.name)
            failed_channels += [chat.name for chat in
                                await self._move_out_other_chats(guild, hunt, tag_group)]

        if guild is not None:
            # Split rounds own several categories (unsolved/solved/overflow); delete
            # them all + drop the join rows. delete_group_categories returns False for
            # single-category rounds, which keep the legacy divider+category teardown.
            # Neither deletes a channel that is still a puzzle's or another group's
            # chat: the rows of what is going went above. Must run BEFORE
            # TagGroupJsonDb.delete below: tag_group_category rows FK-cascade off the
            # tag_group row, so deleting that first would wipe the rows this reads.
            left: list = []
            if not await category_layout.delete_group_categories(
                    guild, tag_group, TagGroupCategoryDb, left=left):
                await category_layout.delete_single_category(
                    guild, tag_group, tag_group.category_id, left=left)
            failed_channels += [f"the category {name}" for name in left]

        TagGroupJsonDb.delete(tag_group.id)
        category_order.schedule(guild, hunt)
        await self.refresh_header_links(hunt, orphaned_feeders, reload=True)
        if group_file and group_file not in deleted_files \
                and sheet_location.groups_get_files(hunt):
            # Rule 8: the kept puzzles go back to files of their own, and the
            # group's file goes once nothing is left in it. In the background:
            # each move takes its puzzle's lock (this edge holds them now).
            self._spawn_sheet_task(
                sheet_ops.after_group_deleted(
                    self, hunt, group_file, [p.id for p in to_keep if p.id not in deleted_ids]),
                f"the sheets of deleted group {tag_group.id}")
        return failed_channels

    async def _delete_whole_group_file(self, hunt, tag_group, file_id, deleted_ids) -> bool:
        """Remove *tag_group*'s file whole when its deletion leaves nothing
        in it: no other group names it, and every puzzle whose tab is in it is
        in *deleted_ids*. To the bin, not a permanent delete: the group's notes
        tab and tabs added by hand go with it. True when the file has gone. A
        failure is logged and False (the tabs are then removed one by one, as
        far as they can be)."""
        try:
            if file_id in (hunt.google_sheet_id, hunt.solved_sheet_id):
                return False
            if any(g.id != tag_group.id for g in TagGroupJsonDb.groups_of_file(hunt.id, file_id)):
                return False
            if any(p.google_sheet_id == file_id and p.id not in deleted_ids
                   for p in PuzzleJsonDb.get_all_from_hunt(hunt.id)):
                return False
            gsheet_cog = self._gsheet_cog(hunt)
            if gsheet_cog is None:
                return False
            await gsheet_cog.trash_file(file_id)
            SheetFilesDb.drop_group(hunt.id, file_id)
            drive_sharing.forget_file(file_id)
            return True
        except Exception:
            logger.exception("delete_round: could not delete group file %s", file_id)
            return False

    async def _relocate_kept_puzzle(self, guild, hunt, tag_group, puzzle, channel,
                                    doomed_category_ids: AbstractSet[int] = frozenset()):
        """Relocate a kept puzzle's channel out of the category owned by the
        group being deleted (``tag_group``). Prefers moving it into a category
        belonging to another group ``puzzle`` is also tagged to — so a shared
        puzzle lands with its other round rather than in the catch-all general
        category — and only falls back to the hunt's own general category
        if none of its other groups have a usable category. Both cases go
        through ``category_layout.move_channel_to_owner``, which auto-splits
        the target the same way round categories already do, rather than a
        separate general-category-only mechanism. Returns True if moved,
        False if every option failed (caller should treat the channel as
        needing manual attention)."""
        for other_gid in puzzle.tags:
            if other_gid == tag_group.id:
                continue
            other_group = TagGroupJsonDb.get_by_attr(id=other_gid)
            if other_group is None:
                continue
            # Skip a group whose own home category is being deleted here: for a
            # channel-home target consolidated INTO the doomed category,
            # move_channel_to_owner would resolve the destination back to that
            # same category and return a false 'already placed' success —
            # leaving the channel to be swept up and orphaned. Fall through to
            # the general fallback (or the next tagged group) instead.
            home = category_layout._home_category(guild, other_group)
            if home is not None and home.id in doomed_category_ids:
                continue
            if await category_layout.move_channel_to_owner(
                guild, other_group, TagGroupCategoryDb, channel, puzzle.solved
            ):
                return True
        return await category_layout.move_channel_to_owner(
            guild, hunt, HuntCategoryDb, channel, puzzle.solved
        )

    @staticmethod
    def _choose_solve_line(puzzle, solver_id=None) -> None:
        """Choose the line this solve is announced with, once, as the puzzle
        enters solved: the channel's embed (Notifier.answer_written) reads the
        same one from the puzzle, and the board push of the call under way
        carries it to the dashboards (pushes_board)."""
        from bot.core.notifier import choose_solve_line, solved_note
        choose_solve_line(puzzle, solver_id)
        _board_push_solved.set(solved_note(puzzle, solver_id))

    async def _finish_answer_write(self, guild, hunt, puzzle, *, was_solved: bool,
                                   old_solution: str, kind: str, by: str | None,
                                   answer: str | None = None) -> None:
        """The shared tail of every answer write, after its record_* call (which
        set solved/status). Entering solved runs the full solve side effects,
        leaving solved the full unsolve ones (answers kept); otherwise the metas
        and the puzzle's own sheet are refreshed. `kind` ("added"/"changed"/
        "removed") is the announcement for a text change without a transition,
        solved or not (user, 2026-11-26; "added" reads "partial" on an unsolved
        puzzle); only "added"/"changed" restamp solve_time on a solved one. "count"
        announces nothing without a transition. Leaving solved announces
        "removed_reopened" for a take-back, else "reopened", answers kept. Raises
        SheetRefreshError last, once every side effect has run. `answer` is the
        answer added or taken back, for the announcement.

        A new answer (id 0: not yet committed) is auto-placed before the first
        commit, and solved/added/partial announce only to the metas it landed
        on; the other kinds announce to every fed meta."""
        new_targets = self._placed_targets(puzzle, self._auto_place_new(puzzle))
        if puzzle.solved and not was_solved:
            puzzle.solve_time = datetime.datetime.now(tz=pytz.UTC)
            puzzle.solved_by = by
            self._choose_solve_line(puzzle)
            PuzzleJsonDb.commit(puzzle)
            await self._announce_to_fed(guild, puzzle, "solved", old_solution, puzzle.solution,
                                        targets=new_targets)
            # _enter_solved ends with its own commit (after the sheet move).
            failed_group_ids, failed_puzzle_ids = await self._enter_solved(guild, hunt, puzzle)
            # Now complete: drop feeds tags to metas holding none of its answers.
            failed_group_ids.extend((await self._untag_unused_feeds(puzzle, guild, hunt))[1])
        elif was_solved and not puzzle.solved:
            puzzle.solve_time = None
            puzzle.solved_by = None

            async def _announce():
                reopen_kind = "removed_reopened" if kind == "removed" else "reopened"
                await self._announce_to_fed(guild, puzzle, reopen_kind, old_solution,
                                            puzzle.solution or "", answer=answer)

            # No commit first: _leave_solved commits after the sheet restore,
            # which rewrites the page ids.
            failed_group_ids, failed_puzzle_ids = await self._leave_solved(
                guild, hunt, puzzle, after_commit=_announce)
            # The restore blanked the header; put the kept answers back (value
            # only, so it stays un-green). With none left the restore's
            # empty/"Unsolved" header is already right.
            gsheet_cog = self._gsheet_cog(hunt)
            if gsheet_cog is not None and puzzle.solution and puzzle.id not in failed_puzzle_ids:
                try:
                    await gsheet_cog.update_solution(puzzle)
                except Exception:
                    logger.exception("answer write: failed to rewrite answers for reopened puzzle %s",
                                     puzzle.id)
                    failed_puzzle_ids.append(puzzle.id)
        else:
            restamped = puzzle.solved and kind in ("added", "changed")
            if restamped:
                puzzle.solve_time = datetime.datetime.now(tz=pytz.UTC)
            PuzzleJsonDb.commit(puzzle)
            if restamped:
                # The parent's hidden group keeps its puzzle's solve_time (079's CHECK).
                hidden = TagGroupJsonDb.get_minimeta_group(puzzle.id)
                if hidden is not None:
                    hidden.solve_time = puzzle.solve_time
                    TagGroupJsonDb.commit(hidden)
            if puzzle.solution == old_solution:
                # Nothing a sheet shows changed (e.g. a count change on the
                # same side of the line): spare the Sheets quota.
                return
            if kind in ("added", "changed", "removed"):
                announce_kind = "partial" if kind == "added" and not puzzle.solved else kind
                await self._announce_to_fed(
                    guild, puzzle, announce_kind, old_solution, puzzle.solution or "",
                    answer=answer, targets=new_targets if kind == "added" else None)
            # A solved puzzle losing an answer may have emptied a meta.
            # Before the refresh, which then skips the groups it dropped (each
            # re-rendered by its untag).
            failed_group_ids = (await self._untag_unused_feeds(puzzle, guild, hunt))[1]
            tag_groups = [TagGroupJsonDb.get_by_attr(id=tag) for tag in puzzle.tags]
            failed_group_ids.extend(await self.refresh_targets(hunt, tag_groups))
            # A mini's answer is on its parent's roll-up table, which a mini's
            # (visible) tags never reach. Best-effort, as on solve/unsolve.
            if puzzle.mini_of is not None:
                parent = PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)
                if parent is not None:
                    try:
                        await self.refresh_parent_rollup(hunt, parent)
                    except Exception:
                        logger.exception("answer write: minimeta rollup refresh failed for parent %s",
                                         puzzle.mini_of)
            failed_puzzle_ids = []
            gsheet_cog = self._gsheet_cog(hunt)
            # Partials show in the header too (user, 2026-11-26). update_solution
            # writes the value only, so an unsolved puzzle's cell stays un-green;
            # in compact layout no answers reads "Unsolved".
            if gsheet_cog is not None:
                # Failure isolation (same reasoning as solve()'s archive call):
                # the answer write is already committed, so a Sheets failure
                # here must not swallow the metas already collected above, nor
                # skip the board push that tells the dashboard it applied.
                try:
                    await gsheet_cog.update_solution(puzzle)
                except Exception:
                    logger.exception("answer write: failed to update sheet for puzzle %s", puzzle.id)
                    failed_puzzle_ids.append(puzzle.id)

        if failed_group_ids or failed_puzzle_ids:
            raise SheetRefreshError(failed_group_ids=failed_group_ids, failed_puzzle_ids=failed_puzzle_ids)

    @pushes_board(matching=True)
    async def add_partial(self, guild, hunt, puzzle, solution, *, by=None):
        """Record a partial answer. Stays unsolved unless it meets a declared
        count, which solves the puzzle through the full solve tail."""
        solution = solution.strip().upper()
        was_solved, old_solution = puzzle.solved, puzzle.solution or ""
        with self._mini_count_follows(puzzle):
            added = record_partial(puzzle, solution, by=by)
            await self._finish_answer_write(guild, hunt, puzzle, was_solved=was_solved,
                                            old_solution=old_solution, kind="added", by=by,
                                            answer=added)

    @pushes_board(matching=True)
    async def change_solution(self, guild, hunt, puzzle, solution, *, by=None):
        """Replace a one-answer puzzle's answer (one entry, one answer; a '/' is
        part of it), keeping its id. ValueError before any write when the
        puzzle has several answers. On a solved puzzle the count follows; on an
        unsolved one the count is kept and the puzzle solves if it is met."""
        solution = solution.strip().upper()
        was_solved, old_solution = puzzle.solved, puzzle.solution or ""
        with self._mini_count_follows(puzzle):
            record_change(puzzle, solution, by=by)
            await self._finish_answer_write(guild, hunt, puzzle, was_solved=was_solved,
                                            old_solution=old_solution, kind="changed", by=by)

    @pushes_board(matching=True)
    async def add_solution(self, guild, hunt, puzzle, solution, *, by=None):
        """Add an answer. On a solved puzzle the count grows with it; on an
        unsolved one it solves the puzzle when the answers meet the count
        (a fresh puzzle's count is 1)."""
        solution = solution.strip().upper()
        was_solved, old_solution = puzzle.solved, puzzle.solution or ""
        with self._mini_count_follows(puzzle):
            added = record_add(puzzle, solution, by=by)
            await self._finish_answer_write(guild, hunt, puzzle, was_solved=was_solved,
                                            old_solution=old_solution, kind="added", by=by,
                                            answer=added)

    @pushes_board(matching=True)
    async def set_expected_answers(self, guild, hunt, puzzle, count: int, *, confirmed: bool, by=None):
        """Set the expected answer count. Meeting it solves the puzzle; raising
        it above the answers on a solved puzzle reopens it, answers kept."""
        was_solved, old_solution = puzzle.solved, puzzle.solution or ""
        with self._mini_count_follows(puzzle):
            record_set_expected(puzzle, count, confirmed=confirmed)
            # "count": no text changed, so staying solved neither announces nor
            # restamps solve_time.
            await self._finish_answer_write(guild, hunt, puzzle, was_solved=was_solved,
                                            old_solution=old_solution, kind="count", by=by)

    @contextlib.contextmanager
    def _mini_count_follows(self, puzzle):
        """Wrap an answer write (its record_* call through its last commit): a
        mini's count is part of its group's total, so a hand-set Expect moves by
        the change in the mini's COMMITTED count, read from the store before the
        block and once more on leaving it, however it is left (user, 2026-12-13).

        Reading what is stored, not the object, makes "after the commit, exactly
        once" hold by construction: a write refused or failing before its commit
        leaves the stored count as it was (no move, whatever record_* did to the
        object); one that commits and then raises (SheetRefreshError, raised
        last) moves all the same and the error still propagates; the commits
        inside _enter_solved / _leave_solved need no hook of their own. No-op
        for a puzzle that is not a mini (no reads) and when the count is
        unchanged (a count of 0, the completion mark, reads as 1; the group is
        then not read). Seams must not nest on the same mini: both would read
        the store and the value would move twice.

        A failure of the read or the shift itself is logged and swallowed, so
        the write's own result (or its own error) is what the caller sees."""
        group_id = puzzle.mini_group_id
        if not group_id:
            yield
            return
        before = PuzzleJsonDb.stored_expected_answers(puzzle.id)
        try:
            yield
        finally:
            try:
                after = PuzzleJsonDb.stored_expected_answers(puzzle.id)
                if before is not None and after is not None:
                    delta = (after or 1) - (before or 1)
                    if delta:
                        self._shift_hand_set_expected(
                            TagGroupJsonDb.get_by_attr(id=group_id), delta)
            except Exception:
                logger.exception("hand-set Expect not shifted for mini %s", puzzle.id)

    def feeding_counts(self, hunt, group) -> "matching.MetaCount":
        """The meta's feeding-answer counts (assigned / pending / expected / need)."""
        puzzles = PuzzleJsonDb.get_all_from_hunt(hunt.id)
        groups = TagGroupJsonDb.get_all(hunt.id)
        target_of = {g.id: g.target_puzzle_id or 0 for g in groups}
        return matching.group_count(group, puzzles, target_of)

    def target_group_kind(self, hunt, puzzle) -> "tuple[TagGroupData | None, str | None]":
        """(group whose target is *puzzle*, its matching.meta_kind), or (None, None)
        when *puzzle* is no group's target. `!feeders` works only for a kind
        matching.takes_feeding_answers and names the kind when it refuses."""
        puzzles = PuzzleJsonDb.get_all_from_hunt(hunt.id)
        for g in TagGroupJsonDb.get_all(hunt.id):
            if (g.target_puzzle_id or 0) > 0 and g.target_puzzle_id == puzzle.id:
                return g, matching.meta_kind(g, puzzles)
        return None, None

    def _shift_hand_set_expected(self, group, delta: int) -> None:
        """Move a hand-set Expect by *delta* answers when minis come, go, change
        their own count or move, so its margin over the minis' total holds
        (spec "Counts"). *group* is read from the store by the caller, after its
        tag or count write has committed. No-op when nothing is stored (Expect
        then follows the minis by itself), for a hidden Minimeta group (it never
        stores a value) and for a missing group. Never stores below the group's
        mini_total."""
        if (group is None or not delta or group.type == MINIMETA_GROUP_TYPE
                or group.expected_feeding_answers is None):
            return
        floor = matching.mini_total(group, PuzzleJsonDb.get_all_from_hunt(group.hunt_id))
        value = max(group.expected_feeding_answers + delta, floor)
        TagGroupJsonDb.set_expected_feeding_answers(
            group.id, value, group.expected_feeding_answers_confirmed)
        group.expected_feeding_answers = value

    def group_mini_total(self, hunt, group) -> int:
        """The answers *group*'s minis are expected to give: the least its Expect
        can be set to (matching.mini_total)."""
        return matching.mini_total(group, PuzzleJsonDb.get_all_from_hunt(hunt.id))

    @pushes_board(matching=True)
    async def set_expected_feeding_answers(self, hunt, group, count: "int | None",
                                           *, confirmed: bool, by=None) -> None:
        """Set a meta's expected feeding-answer count (None = unknown, stored
        confirmed). Only for a kind matching.takes_feeding_answers; otherwise
        ValueError naming the kind ("capstone", "runaround", or "no target"),
        before any write; ValueError("below_minis") for a count under the total
        of the group's minis (matching.mini_total)."""
        kind = matching.meta_kind(group, PuzzleJsonDb.get_all_from_hunt(hunt.id))
        if not matching.takes_feeding_answers(kind):
            raise ValueError(kind or "no target")
        if count is not None:
            if count < self.group_mini_total(hunt, group):
                raise ValueError("below_minis")
        if count is None:
            confirmed = True
        TagGroupJsonDb.set_expected_feeding_answers(group.id, count, confirmed)
        group.expected_feeding_answers = count
        group.expected_feeding_answers_confirmed = confirmed
        logger.info("expected feeding answers for group %s set to %s (confirmed=%s) by %s",
                    group.id, count, confirmed, by)

    @pushes_board(matching=True)
    async def remove_answer(self, guild, hunt, puzzle, answer_id: int):
        """Remove one answer by id; the count never changes, so a solved puzzle
        drops below it and reopens. LookupError (unknown id) before any commit."""
        was_solved, old_solution = puzzle.solved, puzzle.solution or ""
        with self._mini_count_follows(puzzle):
            taken = record_remove(puzzle, answer_id)
            await self._finish_answer_write(guild, hunt, puzzle, was_solved=was_solved,
                                            old_solution=old_solution, kind="removed", by=None,
                                            answer=taken)

    @pushes_board(matching=True)
    async def edit_answer(self, guild, hunt, puzzle, answer_id: int, text: str):
        """Replace one answer's text by id. LookupError (unknown id) or
        ValueError (empty text) before any commit. A '/' is part of the answer."""
        was_solved, old_solution = puzzle.solved, puzzle.solution or ""
        with self._mini_count_follows(puzzle):
            record_edit(puzzle, answer_id, text)
            await self._finish_answer_write(guild, hunt, puzzle, was_solved=was_solved,
                                            old_solution=old_solution, kind="changed", by=None)

    @pushes_board()
    async def add_given_answers(self, hunt, puzzle, texts: list[str], *,
                                by: "str | None" = None) -> list[AnswerData]:
        """Store *texts* (already normalised, duplicates already settled by the
        caller) as the puzzle's given answers; returns the new rows. GivenOnMini
        for a mini. Never touches the puzzle's own answers, solved state or sheet."""
        if puzzle.mini_of is not None:
            raise GivenOnMini()
        if not texts:
            return []
        added = PuzzleJsonDb.add_given_answers(puzzle.id, texts, by)
        puzzle.given_answers = PuzzleJsonDb.get_given_answers(puzzle.id)
        if added:
            self.schedule_given_matching(hunt, puzzle.id)
        return added

    @pushes_board()
    async def edit_given_answer(self, hunt, puzzle, answer_id: int, text: str) -> None:
        """Replace one given answer's text by id. GivenOnMini for a mini;
        ValueError (empty text) or AnswerTooLong before any write; LookupError
        for an unknown id."""
        if puzzle.mini_of is not None:
            raise GivenOnMini()
        answer = normalize_answer(text)
        if not answer:
            raise ValueError("A given answer cannot be empty.")
        if not PuzzleJsonDb.update_given_answer(puzzle.id, answer_id, answer):
            raise LookupError(answer_id)
        puzzle.given_answers = PuzzleJsonDb.get_given_answers(puzzle.id)
        self.schedule_given_matching(hunt, puzzle.id)

    @pushes_board()
    async def remove_given_answer(self, hunt, puzzle, answer_id: int) -> str:
        """Remove one given answer by id; returns its text. GivenOnMini for a
        mini; LookupError for an id not among the store's current rows."""
        if puzzle.mini_of is not None:
            raise GivenOnMini()
        current = PuzzleJsonDb.get_given_answers(puzzle.id)
        text = next((a.answer for a in current if a.id == answer_id), None)
        if text is None or not PuzzleJsonDb.delete_given_answer(puzzle.id, answer_id):
            raise LookupError(answer_id)
        puzzle.given_answers = PuzzleJsonDb.get_given_answers(puzzle.id)
        self.schedule_given_matching(hunt, puzzle.id)
        return text

    # --- placing given answers on a mini's hidden group (stage 2). A given answer is
    # only ever placed on the hidden Minimeta group of a mini of the puzzle that holds
    # it (target = the mini, no members). Placing adds no tag to anything and
    # announces nothing; it schedules the puzzle's matching tab (stage 3). Every
    # refusal is raised before any write.

    @staticmethod
    def _given_of(parent, answer_id: int) -> AnswerData:
        """*parent*'s given answer *answer_id* (as in hand). GivenOnMini when
        *parent* is itself a mini; LookupError when it holds no such answer."""
        if parent.mini_of is not None:
            raise GivenOnMini()
        answer = next((a for a in (parent.given_answers or []) if a.id == answer_id), None)
        if answer is None:
            raise LookupError(answer_id)
        return answer

    @staticmethod
    def _check_mini_of(parent, mini) -> None:
        if mini.mini_of is None or mini.mini_of != parent.id:
            raise ValueError("not a mini")

    @staticmethod
    def _reload_given(parent) -> None:
        """Re-read *parent*'s given answers, placements included, through the one
        reader (get_given_answers)."""
        parent.given_answers = PuzzleJsonDb.get_given_answers(parent.id)

    @pushes_board()
    async def place_given_answer(self, hunt, parent, mini, answer_id: int, *,
                                 only: bool) -> bool:
        """Place *parent*'s given answer on *mini*'s hidden group, made on first use;
        with *only*, drop its other placements. True if anything changed.
        GivenOnMini, ValueError("not a mini") (not a mini of *parent*), LookupError."""
        self._check_mini_of(parent, mini)
        # *mini* may be stale (deleted by a path that does not hold its lock): re-read
        # it, so a group is never made for a mini that is gone.
        mini = PuzzleJsonDb.get_by_attr(id=mini.id)
        if mini is None or mini.mini_of != parent.id:
            raise ValueError("not a mini")
        self._given_of(parent, answer_id)
        group = self._hidden_group_for(hunt, mini)
        changed = PuzzleJsonDb.place_given(parent.id, answer_id, group.id, only=only)
        self._reload_given(parent)
        if changed:
            self.schedule_given_matching(hunt, parent.id)
        return changed

    @pushes_board()
    async def unplace_given_answer(self, hunt, parent, mini, answer_id: int) -> None:
        """Take *parent*'s given answer off *mini*'s hidden group (never made here).
        GivenOnMini, ValueError("not a mini"), LookupError, ValueError("not placed")."""
        self._check_mini_of(parent, mini)
        answer = self._given_of(parent, answer_id)
        group = TagGroupJsonDb.get_minimeta_group(mini.id)
        if group is None or group.id not in answer.placements:
            raise ValueError("not placed")
        if not PuzzleJsonDb.unplace_given(parent.id, answer_id, group.id):
            raise ValueError("not placed")
        self._reload_given(parent)
        self.schedule_given_matching(hunt, parent.id)

    @pushes_board()
    async def clear_given_placements(self, hunt, parent, answer_id: int) -> None:
        """Take *parent*'s given answer off every mini. GivenOnMini, LookupError."""
        self._given_of(parent, answer_id)
        PuzzleJsonDb.clear_given_placements(parent.id, answer_id)
        self._reload_given(parent)
        self.schedule_given_matching(hunt, parent.id)

    @pushes_board()
    async def set_given_feeds_nothing(self, hunt, parent, answer_id: int, on: bool) -> None:
        """Mark *parent*'s given answer as feeding nothing (its placements go), or
        unmark it. GivenOnMini, LookupError."""
        self._given_of(parent, answer_id)
        if not PuzzleJsonDb.set_given_feeds_nothing(parent.id, answer_id, on):
            raise LookupError(answer_id)
        self._reload_given(parent)
        self.schedule_given_matching(hunt, parent.id)

    @pushes_board()
    async def set_given_expected(self, hunt, mini, count: "int | None", *,
                                 confirmed: bool) -> None:
        """How many of its parent's given answers *mini* expects (1..200), on its
        hidden group, made on first use; None clears it (confirmed), and makes no
        group. ValueError: "not a mini", "no given answers" (its parent holds none),
        "bad count"."""
        # *mini* may be stale (deleted by a path that does not hold its lock): re-read it.
        mini = PuzzleJsonDb.get_by_attr(id=mini.id) if mini.mini_of is not None else None
        if mini is None or mini.mini_of is None:
            raise ValueError("not a mini")
        parent = PuzzleJsonDb.get_by_attr(id=mini.mini_of)
        if parent is None or not parent.given_answers:
            raise ValueError("no given answers")
        if count is not None and not 1 <= count <= 200:
            raise ValueError("bad count")
        if count is None:
            group = TagGroupJsonDb.get_minimeta_group(mini.id)
            if group is None:
                return
            confirmed = True
        else:
            group = self._hidden_group_for(hunt, mini)
        TagGroupJsonDb.set_expected_feeding_answers(group.id, count, confirmed)
        self.schedule_given_matching(hunt, mini.mini_of)

    def given_counts(self, hunt, parent) -> "list[tuple[PuzzleData, matching.MetaCount]]":
        """One (mini, count of the given answers placed on it) per mini of *parent*,
        in mini-number order."""
        groups = TagGroupJsonDb.get_given_groups(parent.id)
        given = parent.given_answers or []
        return [(mini, matching.given_count(groups.get(mini.id), given))
                for mini in self.get_minis(parent.id)]

    def given_placed_on(self, parent) -> dict[int, list[int]]:
        """{given answer id: ids of the minis of *parent* it is placed on, in
        mini-number order}. A placement on any other group is not listed."""
        groups = TagGroupJsonDb.get_given_groups(parent.id)
        minis = [(m.id, groups[m.id].id) for m in self.get_minis(parent.id) if m.id in groups]
        return {a.id: [mid for mid, gid in minis if gid in a.placements]
                for a in (parent.given_answers or [])}

    @pushes_board()
    async def update_puzzle_field(self, hunt, puzzle, field, value):
        """Set status, priority, or puzzle_type on *puzzle* and commit. A priority
        that may not be set raises PriorityRefused (see _set_priority).

        Validates *field* against the allowed set and validates *value* against
        the known constants for status and priority.  Raises ValueError on bad
        field or bad value.  puzzle_type is free-form (no value validation).

        status is special-cased: "solved"/"backsolved" are labels the solve
        machinery (solve()/unsolve()) owns, not freeform status values, so this
        method only allows toggling between them on an already-solved puzzle
        (solved/backsolved reflect the same solved state, just how it was
        reached) and refuses to set or clear them any other way — use solve()/
        unsolve() for that.
        """
        _VALID_FIELDS = {"status", "priority", "puzzle_type"}
        if field not in _VALID_FIELDS:
            raise ValueError(f"Unknown puzzle field {field!r}; must be one of {sorted(_VALID_FIELDS)}")

        if field == "status":
            if value.lower() not in {s.lower() for s in STATUSES}:
                raise ValueError(f"Invalid status {value!r}; must be one of {STATUSES}")
            _SOLVED_LABELS = {"solved", "backsolved"}
            if value.lower() in _SOLVED_LABELS:
                if not puzzle.solved:
                    raise ValueError(
                        f"Status {value!r} can only be set by solving the puzzle, not by !status")
            elif puzzle.solved:
                raise ValueError(
                    "This puzzle is solved; use the unsolve command to change its status")
            # Store the canonical lowercase spelling whatever case came in. Callers
            # legitimately send Title Case (the slash choices and the dashboard
            # picker are both user-facing labels), and accepting it while storing it
            # verbatim is what left the column holding both "Stuck" and "stuck".
            value = value.lower()
        elif field == "priority":
            self._set_priority(puzzle, value)
            return

        setattr(puzzle, field, value)
        PuzzleJsonDb.commit(puzzle)

    @staticmethod
    def _set_priority(puzzle, value: str) -> None:
        """Store what a person set for *puzzle*: one of PRIORITIES, or FOLLOW for
        nobody's choice. Nothing else is written: what it and every other puzzle
        shows is worked out (bot/core/priority.py)."""
        value = _known_priority(value)
        if puzzle.solved:
            raise PriorityRefused("puzzle_solved")
        if value == FOLLOW:
            PuzzleJsonDb.set_priority(puzzle.id, None, kept=False)
            puzzle.priority, puzzle.priority_kept = None, False
            # A group given this target lends it what the group had been set to.
            group = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
            if group is not None and group.priority:
                TagGroupJsonDb.set_priority(group.id, None)
            return
        shown = priority_facts.hunt_priorities(puzzle.hunt_id).puzzles.get(puzzle.id)
        if shown is not None and shown.floor is not None and rank(value) < rank(shown.floor):
            raise PriorityRefused("priority_too_low", shown.floor, shown.floor_from)
        kept = shown is not None and shown.unneeded
        PuzzleJsonDb.set_priority(puzzle.id, value, kept=kept)
        puzzle.priority, puzzle.priority_kept = value, kept

    @pushes_board()
    async def set_group_priority(self, hunt, group, value: str) -> None:
        """Set a group's priority: its target's when it has one (the caller holds
        that puzzle's lock), else its own. Raises PriorityRefused."""
        target = (PuzzleJsonDb.get_by_attr(id=group.target_puzzle_id)
                  if group.target_puzzle_id else None)
        if target is not None:
            self._set_priority(target, value)
            return
        value = _known_priority(value)
        TagGroupJsonDb.set_priority(group.id, None if value == FOLLOW else value)

    @pushes_board()
    async def add_note(self, hunt, puzzle, text, attribution):
        """Append a note to the puzzle.  Each surface passes its own attribution
        string (e.g. a Discord jump URL or "Alice (web)").  Commits immediately."""
        puzzle.notes.append(f"{text} - {attribution}")
        PuzzleJsonDb.commit(puzzle)
    async def announce_note(self, puzzle, text, added_by) -> None:
        """Best-effort: post a note added on the dashboard in the puzzle's channel
        (a mini's thread), as a solve or an added sheet is (user, 2026-12-12).
        The bang path does not call this: `!note` already answers in the channel."""
        channel = self.bot.get_channel(puzzle.channel_id) if puzzle.channel_id else None
        if channel is None:
            return
        message = f"📝 **{added_by}** added a note: {text}"
        if len(message) > 2000:
            message = message[:1999] + "…"
        try:
            await channel.send(message, allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            logger.exception("Could not announce a note in channel %s", puzzle.channel_id)

    @pushes_board(when=bool)
    async def erase_note(self, hunt, puzzle, index):
        """Remove the note at 1-based *index*.  Returns True on success, False if
        the index is out of range.  Does NOT commit on failure."""
        if not (1 <= index <= len(puzzle.notes)):
            return False
        del puzzle.notes[index - 1]
        PuzzleJsonDb.commit(puzzle)
        return True

    @pushes_board(when=lambda changed: changed)
    async def sync_file_tabs(self, guild, hunt, owner, file_id, tabs, *, hidden=frozenset()):
        """Files mode: bring the extra sheets of *owner* (and its minis) in step
        with the tabs in its own file *file_id* (bot.core.file_tabs). *tabs*: the
        file's (sheetId, title) pairs. Caller holds owner's puzzle lock. Returns
        the puzzles whose pinned Extra sheets list changed, after refreshing
        those pins (best-effort). Never lists a tab in *hidden* (page ids), a
        template tab (RESERVED_TAB_TITLES: older files kept the hidden "Tab
        template") or one someone removed from the list."""
        minis = PuzzleJsonDb.get_minis(owner.id) if owner.is_minimeta else []
        never_add = {str(s) for s in hidden} | SheetsJsonDb.ignored_file_tabs(file_id) | {
            sid for sid, title in tabs
            if title in self.RESERVED_TAB_TITLES or self.OLD_MATCHING_TITLE.match(title)}
        plan = file_tabs.plan_tab_sync(file_id, tabs, owner, minis, never_add=never_add)
        changed = {}
        for page_id, title in plan.add:
            sheet = AdditionalSheetData(puzzle_id=owner.id, puzzle_name=title,
                                        google_page_id=page_id, google_sheet_id=file_id,
                                        tab_title=title, solver_tab=True)
            SheetsJsonDb.commit(sheet)
            owner.additional_sheets.append(sheet)
            changed[owner.id] = owner
        for puzzle, sheet in plan.drop:
            SheetsJsonDb.delete(sheet.id)
            puzzle.additional_sheets = [s for s in puzzle.additional_sheets if s.id != sheet.id]
            changed[puzzle.id] = puzzle
        for puzzle, sheet, title, renamed in plan.retitle:
            sheet.tab_title = title
            if renamed:
                sheet.puzzle_name = title
                changed[puzzle.id] = puzzle
            SheetsJsonDb.commit(sheet)
        for puzzle in changed.values():
            try:
                await self.notifier.refresh_info(guild, hunt, puzzle)
            except Exception:
                logger.exception("sync_file_tabs: pin refresh failed for puzzle %s", puzzle.id)
        return list(changed.values())

    async def _delete_additional_sheet(self, hunt, puzzle, sheet, *, keep_tab=None):
        """Delete an additional sheet's DB row and drop it from the in-memory
        puzzle. Its Google tab is deleted too (best-effort), or with *keep_tab*
        only unlisted, and remembered so the tab poller does not list it again.
        Left as None (the puzzle itself is going), a tab the bot made goes and
        one a person made stays."""
        gsheet_cog = self._gsheet_cog(hunt)
        if sheet.solver_tab if keep_tab is None else keep_tab:
            # ("" is the hunt's own spreadsheet: the poller never reads that.)
            SheetsJsonDb.ignore_file_tab(sheet.google_sheet_id, sheet.google_page_id)
        elif gsheet_cog is not None:
            try:
                # The extra's OWN location, not its puzzle's solved state.
                await gsheet_cog.delete_sheet(sheet.google_page_id,
                                              gsheet_cog.spreadsheet_of(sheet))
            except HttpError as exc:
                # Idempotent: "No sheet with id" means the tab is already gone
                # (e.g. moved to the archive spreadsheet on solve) — not an error.
                if "No sheet with id" in str(exc):
                    logger.info("Additional sheet %s tab already absent; treating delete as done.", sheet.id)
                else:
                    logger.exception("Failed to delete Google tab for additional sheet %s", sheet.id)
            except Exception:
                logger.exception("Failed to delete Google tab for additional sheet %s", sheet.id)
        SheetsJsonDb.delete(sheet.id)
        puzzle.additional_sheets = [s for s in puzzle.additional_sheets if s.id != sheet.id]

    @pushes_board()
    async def set_puzzle_url(self, guild, hunt, puzzle, url):
        """Set the puzzle URL, commit and push to Google Sheets. Mirrors !link.

        The row is committed before the Sheets write, so a Sheets failure is
        logged and reported (False) instead of raised -- the URL IS set, and
        raising would skip the caller's audit/refresh/share while a retry
        early-returned on the already-stored URL. True when the sheet is current."""
        puzzle.url = url
        PuzzleJsonDb.commit(puzzle)

        return await self.push_puzzle_url_to_sheet(hunt, puzzle)

    @pushes_board(when=lambda outcome: not outcome.error and (outcome.changed or outcome.group_ids))
    async def set_group_url(self, hunt, group_id, url, *, clear_ids=()) -> group_link.Outcome:
        """Make *url* the group's own page, as `!link` in its general chat does.
        A change is copied to the other teams that have none. The caller then
        refreshes the pins of ``group_id`` and ``group_ids``."""
        outcome = group_link.set_link(group_id, url, clear_ids=clear_ids)
        if outcome.changed:
            for other_hunt, theirs in group_link.share(group_id):
                await self.notifier.board_changed(other_hunt)
                await self.refresh_group_pins([theirs.id])
        return outcome

    async def refresh_group_pins(self, group_ids) -> None:
        """Refresh the pinned welcome of each group's general chat, which links
        the group's page. Re-reads each group. Never raises."""
        for group_id in group_ids:
            try:
                group = TagGroupJsonDb.get_by_attr(id=group_id)
                hunt = HuntJsonDb.get_by_attr(id=group.hunt_id) if group is not None else None
                guild = voice._guild_for_hunt(self.bot, hunt) if hunt is not None else None
                if guild is not None:
                    await self.notifier.refresh_group_info(guild, hunt, group)
            except Exception:
                logger.exception("could not refresh the pin of group %s's chat", group_id)

    async def push_puzzle_url_to_sheet(self, hunt, puzzle) -> bool:
        """Write the puzzle's stored URL to its sheet; log and return False on
        failure, True otherwise. Lets a retry repair a cell a failed write left stale."""
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None:
            try:
                await gsheet_cog.update_puzzle(puzzle)
            except Exception:
                logger.exception("Could not update the sheet for URL on puzzle %s", puzzle.id)
                return False
        return True

    async def share_url_with_teams(self, puzzle) -> list[tuple[HuntData, PuzzleData]]:
        """Copy a hand-set URL to the same-named puzzle of every other team in
        the hunt's multi-team row, where theirs is blank or still the bot's
        guess. A link another team already holds -- even one copied from here
        earlier -- is never replaced, so one team's mistake can't overwrite
        another team's working link (user, 2026-11-30). Returns the
        (hunt, sibling) pairs updated. Never raises.

        Call WITHOUT holding *puzzle*'s lock: each sibling is locked on its own,
        one at a time, and re-read and re-checked inside its lock."""
        try:
            return await self._share_url_with_teams(puzzle)
        except Exception:
            logger.exception("share_url_with_teams failed for puzzle %s", puzzle.id)
            return []

    async def _share_url_with_teams(self, puzzle):
        # Re-read: a second set between the caller's unlock and now must win.
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle.id)
        own = HuntJsonDb.get_by_attr(id=puzzle.hunt_id) if puzzle is not None else None
        if puzzle is None or puzzle.mini_of is not None or own is None \
                or not puzzle.url or urls.url_is_guess(
                puzzle.url, own.url, own.puzzle_prefix, urls.sep_or_default(own.url_sep), puzzle.name):
            return []
        mt = MultiTeamDb.for_hunt(puzzle.hunt_id)
        if not mt:
            return []
        def takes_link(hunt, sibling):
            return not sibling.url or self._url_is_guess_in(hunt, sibling)

        shared = []
        for member in MultiTeamDb.members(mt["multi_team_id"]):
            if member["hunt_id"] == puzzle.hunt_id or member.get("archived"):
                continue
            try:
                hunt = HuntJsonDb.get_by_attr(id=member["hunt_id"])
                if hunt is None:
                    continue
                sibling = PuzzleJsonDb.find_top_level_by_name(hunt.id, puzzle.name)
                if sibling is None or not takes_link(hunt, sibling):
                    continue
                async with puzzle_lock(sibling.id):
                    sibling = PuzzleJsonDb.get_by_attr(id=sibling.id)
                    if sibling is None or not takes_link(hunt, sibling):
                        continue
                    sibling.url = puzzle.url
                    PuzzleJsonDb.commit(sibling)
                    gsheet_cog = self._gsheet_cog(hunt)
                    if gsheet_cog is not None:
                        try:
                            await gsheet_cog.update_puzzle(sibling)
                        except Exception:
                            logger.exception(
                                "Could not update the sheet for shared URL on puzzle %s", sibling.id)
                    guild = voice._guild_for_hunt(self.bot, hunt)
                    if guild is not None and self.notifier is not None:
                        await self.notifier.refresh_info(guild, hunt, sibling)
                if self.notifier is not None:
                    await self.notifier.board_changed(hunt)
                logger.info("shared URL from puzzle %s to puzzle %s", puzzle.id, sibling.id)
                shared.append((hunt, sibling))
            except Exception:
                logger.exception("Could not share URL from puzzle %s to hunt %s",
                                 puzzle.id, member["hunt_id"])
        return shared

    def _shared_url_for(self, hunt, name) -> str | None:
        """The hand-set URL another team already has for a same-named puzzle:
        the lowest-id other non-archived member hunt whose top-level puzzle of
        that name has a non-blank URL that is not a guess for ITS hunt. None
        if not multi-team or nothing found. Never raises."""
        try:
            mt = MultiTeamDb.for_hunt(hunt.id)
            if not mt:
                return None
            member_ids = sorted(
                m["hunt_id"] for m in MultiTeamDb.members(mt["multi_team_id"])
                if m["hunt_id"] != hunt.id and not m.get("archived"))
            for hunt_id in member_ids:
                other = HuntJsonDb.get_by_attr(id=hunt_id)
                if other is None:
                    continue
                sibling = PuzzleJsonDb.find_top_level_by_name(hunt_id, name)
                if sibling is not None and sibling.url and not self._url_is_guess_in(other, sibling):
                    return sibling.url
        except Exception:
            logger.exception("Could not look up a shared URL for %r in hunt %s", name, hunt.id)
        return None

    @staticmethod
    def _url_is_guess_in(hunt, puzzle) -> bool:
        return urls.url_is_guess(puzzle.url, hunt.url, hunt.puzzle_prefix,
                                 urls.sep_or_default(hunt.url_sep), puzzle.name)

    @pushes_board()
    async def delete_minis(self, guild, hunt, puzzle) -> int:
        """Delete every mini of *puzzle* (thread + sheet tab + DB row each) and
        return how many went. RuntimeError("no_minis") when it has none.

        Leaves the puzzle exactly as deleting its last mini one at a time would:
        its hidden group goes with the last mini; the tab is demoted only when no
        visible group targets the puzzle, else that group's roll-up is re-rendered;
        either way once, after the loop (_after_minis_removed). Guild may be None (skips Discord thread deletion).
        Per-mini failures are isolated (logged, run continues) like delete_round.
        A mini whose delete raised SheetRefreshError still counts (it is gone); after
        the loop and the parent's settling, one SheetRefreshError carrying the union
        of the failed ids is raised, with the true count on ``.deleted``.
        """
        minis = self.get_minis(puzzle.id)
        if not minis:
            raise RuntimeError("no_minis")

        deleted = 0
        sheet_error = None
        clue_targets: set = set()
        for mini in minis:
            try:
                await self.delete_puzzle(guild, hunt, mini, refresh_parent=False,
                                         clue_targets=clue_targets)
                deleted += 1
            except SheetRefreshError as exc:
                # Raised at the end of delete_puzzle: the mini is already gone.
                deleted += 1
                sheet_error = self._merge_sheet_errors(sheet_error, exc)
            except Exception:
                logger.exception("delete_minis: failed to delete mini %s", mini.id)

        # The tables the minis' clues were on: once for the batch, not per mini.
        clue_failed = await self._settle_clue_targets(
            hunt, clue_targets, set(), unlink_parent_id=puzzle.id)
        if clue_failed:
            sheet_error = self._merge_sheet_errors(
                sheet_error, SheetRefreshError(failed_group_ids=clue_failed))
        sheet_error = self._merge_sheet_errors(
            sheet_error, await self._after_minis_removed(hunt, puzzle))
        if sheet_error is not None:
            # One error, after the parent is settled; ``deleted`` is the true count.
            sheet_error.deleted = deleted
            raise sheet_error
        return deleted

    def _highest_value_nested_meta(self, guild, hunt, cat):
        """The nested channel-home meta inside *cat* whose extraction frees the most
        channels, as (meta, value), or None. value = 1 (target channel) + exclusive
        plain feeders currently in *cat*."""
        all_groups = TagGroupJsonDb.get_all(hunt.id)
        target_ids = {g.target_puzzle_id for g in all_groups if g.target_puzzle_id}
        best = None
        for g in all_groups:
            if category_layout.primary_category(guild, g) is not None or not g.category_id:
                continue
            home = guild.get_channel(g.category_id)
            if home is None or getattr(home, "category", None) is not cat:
                continue
            target_puzzle = PuzzleJsonDb.get_by_attr(id=g.target_puzzle_id)
            if target_puzzle is None:
                continue
            members = PuzzleJsonDb.get_all_from_tag_group(g.id)
            feeders = select_extract_puzzles(g, target_puzzle, members, target_ids)[1:]
            value = 1 + sum(
                1 for p in feeders
                if getattr(guild.get_channel(p.channel_id), "category", None) is cat)
            if best is None or value > best[1]:
                best = (g, value)
        return best

    async def _maybe_relieve_overflow(self, guild, hunt, round_data):
        """Best-effort: before a create would overflow, auto-extract a channel-home
        meta to relieve pressure (Plan 4). Any failure falls through to the normal
        split / hard-fail path. At most one extraction; non-recursive.

        Applies to round puzzles (owner = the round) and to unassigned puzzles,
        whose owner is the hunt's general category (owner = the hunt) — otherwise
        the general category would only ever split and never auto-extract a nested
        meta the way rounds do (Case B below)."""
        if not category_layout.AUTO_EXTRACT_ON_OVERFLOW:
            return
        # Unassigned puzzles have no round; the hunt itself owns the general
        # category (via HuntCategoryDb), so treat it as the overflow owner.
        if round_data is not None:
            owner, owner_dao = round_data, TagGroupCategoryDb
        else:
            owner, owner_dao = hunt, HuntCategoryDb
        primary = category_layout.primary_category(guild, owner)
        if primary is None:
            # Case A (a channel-home meta with no real category) is round-only:
            # the hunt's general category is always a real category.
            if round_data is None:
                return
            host = category_layout._home_category(guild, round_data)
            if (host is None
                    or category_layout.puzzle_count(host) + 1
                        <= category_layout.CATEGORY_SOFT_LIMIT):
                return
            try:
                await self.extract_target_to_category(guild, hunt, round_data)
            except RuntimeError:
                logger.info("auto-extract (Case A) skipped for meta %s",
                            getattr(round_data, "id", "?"))
            return
        if category_layout.is_split(owner, owner_dao):
            return
        if (category_layout.puzzle_count(primary) + 1
                <= category_layout.CATEGORY_SOFT_LIMIT):
            return
        best = self._highest_value_nested_meta(guild, hunt, primary)
        if best is None or best[1] < category_layout.EXTRACT_MIN_VALUE:
            return
        try:
            await self.extract_target_to_category(guild, hunt, best[0])
        except RuntimeError:
            logger.info("auto-extract (Case B) skipped for meta %s",
                        getattr(best[0], "id", "?"))

    def extract_candidates(self, hunt, meta):
        """The puzzles extracting *meta* would move: its target first, then every
        exclusive plain feeder (see select_extract_puzzles). Shared feeders and
        sub-metas are left out. Raises RuntimeError("no_target_puzzle")."""
        target_puzzle = PuzzleJsonDb.get_by_attr(id=meta.target_puzzle_id)
        if target_puzzle is None:
            raise RuntimeError("no_target_puzzle")
        members = PuzzleJsonDb.get_all_from_tag_group(meta.id)
        all_groups = TagGroupJsonDb.get_all(hunt.id)
        target_puzzle_ids = {g.target_puzzle_id for g in all_groups if g.target_puzzle_id}
        return select_extract_puzzles(meta, target_puzzle, members, target_puzzle_ids)

    @staticmethod
    def free_category_slots(guild):
        """Categories still creatable on *guild* before Discord's per-server cap."""
        return max(0, MAX_CATEGORIES - len(guild.categories))

    @pushes_board()
    async def extract_target_to_category(self, guild, hunt, meta, *, warnings=None):
        """Give a channel-home *meta* its own Discord category.

        Moves meta's target channel + exclusive plain feeders into a freshly cloned
        category, flips ``meta.category_id`` from the target channel id to the new
        category id (so the group becomes an ordinary single-category owner), and
        triggers consolidation on any source categories it emptied. The group's
        general chat heads the category: the one it kept from an earlier fold,
        else a new one.

        Raises RuntimeError("already_own_category") if meta already owns a real
        category, "no_category_space" at the guild category cap, or
        "no_template_category" if the hunt template category is missing.
        Returns the new discord category. A chat that could not be made or moved
        does not stop it: what to tell people is added to the list *warnings*.
        """
        if category_layout._category_by_id(guild, meta.category_id) is not None:
            raise RuntimeError("already_own_category")
        if len(guild.categories) >= MAX_CATEGORIES:
            raise RuntimeError("no_category_space")
        ref_category = discord.utils.get(guild.categories, id=hunt.category_id)
        if ref_category is None:
            raise RuntimeError("no_template_category")

        # Which puzzles move (pure edge logic; data from the DAOs).
        puzzles = self.extract_candidates(hunt, meta)
        target_puzzle = puzzles[0]

        sources = set()
        async with category_layout.layout_lock:
            new_name = clean_category_name(meta.name)
            if discord.utils.get(guild.categories, name=new_name) is not None:
                new_name = new_name + " — " + clean_category_name(hunt.name)
            new_category = await ref_category.clone(name=new_name)
            await new_category.edit(position=ref_category.position + 1)
            # The chat first: a later channel can't then share its place at the top.
            chat, chat_made, chat_source = await self._chat_into_new_category(
                guild, meta, new_category)
            if chat_source is not None:
                sources.add(chat_source)
            if chat is None and warnings is not None:
                warnings.append("The group's general chat could not be put in the new "
                                "category. `!reconcile apply` will finish it.")
            divider = None
            if SOLVE_CATEGORY is False:
                divider, _ = await get_or_create_channel(
                    guild=guild, category=new_category, channel_name=SOLVE_DIVIDER,
                    channel_type="text",
                )

            # Ordering: target + unsolved feeders, then the divider, then solved
            # feeders. Sub-metas never appear here (excluded by select_extract_puzzles).
            # One order, worked out once: see category_layout.apply_category_order.
            unsolved, solved = [], []
            for p in puzzles:
                channel = guild.get_channel(p.channel_id)
                if channel is None:
                    logger.warning(
                        "extract_target_to_category: channel %s for puzzle %s not "
                        "found; skipping", p.channel_id, p.id)
                    continue
                src = getattr(channel, "category", None)
                if src is not None and src.id != new_category.id:
                    sources.add(src.id)
                (solved if p.solved else unsolved).append(channel)
            await category_layout.apply_category_order(
                guild, new_category,
                ([chat] if chat is not None else []) + unsolved
                + ([divider] if divider is not None else []) + solved,
                reason="extract_target_to_category")

            meta.category_id = new_category.id
            TagGroupJsonDb.commit(meta)
            await self._refresh_channel_glyph(guild, hunt, target_puzzle)

        if chat is not None:
            await self._name_moved_chat(chat, meta)
        if chat_made:
            try:
                await self.notifier.welcome(
                    guild, hunt, tag_group=meta, puzzle=None, channel=chat)
            except Exception:  # noqa: BLE001
                logger.warning("extract_target_to_category: no welcome in the chat of group %s",
                               meta.id, exc_info=True)

        # Consolidate each vacated source so the previous owner folds/un-splits.
        for cid in sources:
            src = category_layout._category_by_id(guild, cid)
            if src is not None:
                category_layout.maybe_consolidate_category(guild, src)
        category_order.schedule(guild, hunt)
        return new_category

    async def _chat_into_new_category(self, guild, meta, category):
        """Put *meta*'s general chat at the top of *category*, just made for it by
        an extract: the chat it has, else a new one. Returns ``(chat, made,
        source_category_id)``, or ``(None, False, None)`` when that failed: the
        extract goes on, a chat that would not move stays the group's where it is,
        and !reconcile makes a missing one. Caller holds layout_lock."""
        chat = group_chat.channel(guild, meta)
        try:
            if chat is None:
                return await group_chat.make(guild, meta, category, position=0), True, None
            source = chat.category_id
            await category_layout.place_channel(
                guild, category, chat, category_layout.TOP,
                reason="extract_target_to_category")
        except Exception:  # noqa: BLE001
            logger.exception("extract_target_to_category: no chat in group %s's new category",
                             meta.id)
            return None, False, None
        return chat, False, source

    def _channels_to_consolidate(self, guild, hunt, meta, chat=None):
        """(channels_with_puzzle, owned_categories) to move when consolidating *meta*.
        *chat*: the group's own chat, first, when it moves too; one that is not
        given is left out. Other groups' chats in its categories always ride along.

        Category-owning meta: every non-divider channel across its owned categories
        (primary + split rows); nested channel-home metas ride along. Channel-home
        meta: its extract-set (target + exclusive plain feeders), no owned categories."""
        primary = category_layout.primary_category(guild, meta)
        if primary is None:
            target_puzzle = PuzzleJsonDb.get_by_attr(id=meta.target_puzzle_id)
            if target_puzzle is None:
                raise RuntimeError("no_target_puzzle")
            members = PuzzleJsonDb.get_all_from_tag_group(meta.id)
            all_groups = TagGroupJsonDb.get_all(hunt.id)
            target_ids = {g.target_puzzle_id for g in all_groups if g.target_puzzle_id}
            puzzles = select_extract_puzzles(meta, target_puzzle, members, target_ids)
            moves: list[tuple[Any, Any]] = [(chat, None)] if chat is not None else []
            for p in puzzles:
                ch = guild.get_channel(p.channel_id)
                if ch is not None:
                    moves.append((ch, p))
            return moves, []
        owned = [primary]
        if category_layout.is_split(meta, TagGroupCategoryDb):
            for row in category_layout.group_categories(meta, TagGroupCategoryDb):
                cat = category_layout._category_by_id(guild, row.category_id)
                if cat is not None and cat.id not in {c.id for c in owned}:
                    owned.append(cat)
        own_chat_id = group_chat.channel_id(guild, meta)
        moves = [(chat, None)] if chat is not None else []
        for cat in owned:
            for ch in list(cat.channels):
                if ch.name == SOLVE_DIVIDER or ch.id == own_chat_id:
                    continue
                moves.append((ch, PuzzleJsonDb.get_by_attr(channel_id=ch.id)))
        return moves, owned

    async def _place_channel_in_category(self, category, channel, solved):
        """Reparent *channel* into *category*, honouring its solve divider (above
        if unsolved, below if solved). Returns True if placed, False if the edit
        failed (e.g. the category hit Discord's hard channel cap) — mirrors
        move_channel_to_owner's fail-soft contract so a failed target placement is
        left in place (and protected by keep_ids) rather than aborting the drain."""
        try:
            async with category_layout.layout_lock:
                await category_layout.place_channel(
                    category.guild, category, channel,
                    category_layout.END if solved else category_layout.ABOVE_LINE,
                    reason="place channel")
        except Exception:
            logger.exception(
                "_place_channel_in_category: could not place channel %s",
                getattr(channel, "id", "?"))
            return False
        return True

    @pushes_board()
    async def consolidate_to(self, guild, hunt, meta, destination, force=False, *,
                             warnings=None):
        """Fold *meta* into *destination*'s category, reverting meta to channel-home.

        Its general chat is deleted if nobody has posted in it. A used one moves
        with the group's channels and stays its chat, as do the used chats of
        groups folded in here before (user, 2026-12-31).

        Raises RuntimeError("no_target_puzzle") if meta's target is missing,
        "discord_error" if the one request that moves the channels failed, or a
        chat would not move (channels already moved stay moved; try again),
        "bad_destination" (a FoldRefused, whose message says why) if the destination
        has no category or lives in one this fold deletes, "destination_full" if
        it lives in another group's category that has no room for every channel that moves,
        or "would_overflow" if placing the channels would push the destination past
        the soft cap and not *force*. Returns *destination*. *warnings*: a list that
        what to tell people about a category left standing is added to."""
        target_puzzle = PuzzleJsonDb.get_by_attr(id=meta.target_puzzle_id)
        if target_puzzle is None:
            raise RuntimeError("no_target_puzzle")
        dest_primary = category_layout.primary_category(guild, destination)
        if dest_primary is None:
            dest_primary = category_layout._home_category(guild, destination)
        if dest_primary is None:
            raise FoldRefused(
                "bad_destination",
                f"{destination.name} has no Discord category to fold into. "
                "Choose another group.")

        chat = group_chat.channel(guild, meta)
        used_chat = (chat if chat is not None
                     and await group_chat.has_posts(chat, self.bot.user.id) else None)
        moves, owned = self._channels_to_consolidate(guild, hunt, meta, used_chat)
        if dest_primary.id in {category.id for category in owned}:
            raise FoldRefused(
                "bad_destination",
                f"{destination.name} is in {meta.name}'s own Discord category, and a fold "
                f"deletes that category. Give {destination.name} its own category first, or "
                "choose another group.")
        moving_chats: list[tuple[Any, Any]] = (
            [(used_chat, meta)] if used_chat is not None else [])
        for category in owned:
            moving_chats += [(other, TagGroupJsonDb.get_by_chat_channel(other.id))
                             for other in group_chat.other_groups_chats(category, meta)]

        def no_room_for(channels):
            """The destination's own category can be split to make room; one it
            only shares can't."""
            arriving = [c for c in channels if c.category_id != dest_primary.id]
            return bool(arriving) and (
                category_layout._category_by_id(guild, destination.category_id) is None
                and category_layout.puzzle_count(dest_primary) + len(arriving)
                > category_layout.CATEGORY_SOFT_LIMIT)
        if no_room_for([channel for channel, _puzzle in moves]):
            raise RuntimeError("destination_full")
        incoming = sum(1 for _c, p in moves if not getattr(p, "solved", False))
        if (not force and not category_layout.is_split(destination, TagGroupCategoryDb)
                and category_layout.puzzle_count(dest_primary) + incoming
                    > category_layout.CATEGORY_SOFT_LIMIT):
            raise RuntimeError("would_overflow")

        keep_ids = set()
        owned_ids = {c.id for c in owned}
        # When everything fits in the destination's one category, the channels
        # go in together, in ONE request. A loop of single moves scatters them
        # either side of the solved line (each makes discord.py renumber every
        # text channel in the server from a stale cache; user, 2026-12-25).
        together = (not category_layout.is_split(destination, TagGroupCategoryDb)
                    and category_layout.puzzle_count(dest_primary) + len(moves)
                    <= category_layout.CATEGORY_SOFT_LIMIT)
        if together:
            items = [(channel, bool(getattr(puzzle, "solved", False)))
                     for channel, puzzle in moves
                     if getattr(channel, "category_id", None) != dest_primary.id]
            try:
                await self._place_channels_together(
                    guild, dest_primary, items, reason="consolidate_to")
            except Exception as error:
                # Stop here. Discord takes one channel per request, so the
                # channels of the requests before the failed one HAVE moved;
                # the group keeps its category, and a second try moves the
                # rest (those already in the destination are left out above).
                logger.exception("consolidate_to: could not place the channels of group %s "
                                 "in category %s", meta.id, dest_primary.id)
                raise RuntimeError("discord_error") from error
            await self._wait_until_in_category(dest_primary, [ch for ch, _ in items])
            for channel, _puzzle in moves:
                # A channel the cache still shows in a category that is about
                # to be deleted is kept, whatever the request said.
                if getattr(channel, "category_id", None) in owned_ids:
                    keep_ids.add(channel.id)
                    logger.warning(
                        "consolidate_to: channel %s not relocated out of the source; "
                        "leaving it in place", getattr(channel, "id", "?"))
        # Otherwise the destination is split, or will have to split to take
        # them: each channel is placed by the layout's own rules, one at a time.
        for channel, puzzle in ([] if together else moves):
            if not await self._fold_one_channel(
                    guild, destination, dest_primary, channel, puzzle, owned_ids):
                keep_ids.add(channel.id)

        # A chat still in a doomed category stops the fold: the group keeps its
        # category, nothing is deleted, and a second try moves the rest.
        if any(moving.id in keep_ids for moving, _owner in moving_chats):
            raise RuntimeError("discord_error")
        if chat is not None and used_chat is None:
            # Nobody had posted when the fold began: read again, now that it is
            # about to go.
            if not await group_chat.delete_if_unused(chat, meta, self.bot.user.id):
                if not await self._fold_one_channel(
                        guild, destination, dest_primary, chat, None, owned_ids):
                    raise RuntimeError(
                        "destination_full" if no_room_for([chat]) else "discord_error")
                moving_chats.append((chat, meta))
            # Gone, or moved: the cache may not show it yet.
            keep_ids.add(chat.id)

        if owned:
            left: list = []
            if not await category_layout.delete_group_categories(
                    guild, meta, TagGroupCategoryDb,
                    keep_channel_ids=frozenset(keep_ids), left=left):
                # non-split fallback: only delete a category with no real leftover.
                for cat in owned:
                    remaining = [ch for ch in list(cat.channels)
                                 if ch.name != SOLVE_DIVIDER and ch.id not in keep_ids]
                    if remaining:
                        logger.warning(
                            "consolidate_to: category %s still holds %d channel(s); "
                            "not deleting", getattr(cat, "id", "?"), len(remaining))
                        continue
                    await category_layout.delete_single_category(guild, meta, cat.id, left=left)
            if warnings is not None:
                warnings.extend(self._left_standing_warnings(left))

        meta.category_id = target_puzzle.channel_id
        TagGroupJsonDb.commit(meta)
        await self._refresh_channel_glyph(guild, hunt, target_puzzle)
        for moved_chat, owner in moving_chats:
            await self._name_moved_chat(moved_chat, owner)
        return destination

    async def _fold_one_channel(self, guild, destination, dest_primary, channel, puzzle,
                                owned_ids) -> bool:
        """Move one channel of a fold by the layout's own rules. False (logged)
        when it is still in one of *owned_ids*, the categories about to go, or
        would not move."""
        solved = getattr(puzzle, "solved", False)
        was_in = getattr(channel, "category_id", None)
        if getattr(puzzle, "is_target", False):
            moved = await self._place_channel_in_category(dest_primary, channel, solved)
        else:
            moved = await category_layout.move_channel_to_owner(
                guild, destination, TagGroupCategoryDb, channel, solved)
        if moved:
            # The caller goes on to ask what is left in the old category:
            # wait until the cache shows that this channel is not.
            await self._wait_until_left(channel, was_in)
        if not moved or getattr(channel, "category_id", None) in owned_ids:
            logger.warning(
                "consolidate_to: channel %s not relocated out of the source; "
                "leaving it in place", getattr(channel, "id", "?"))
            return False
        return True

    @pushes_board(matching=_not_a_mini)
    async def rename_puzzle(self, guild, hunt, puzzle, name, on_channel_clash="suffix"):
        """Rename a puzzle: set name/channel_name, commit, refresh metas.

        Caller must check for duplicate names before calling. The Discord
        channel rename is guarded on `guild is not None` so that web calls
        (and tests with _no_guild) skip it.

        *on_channel_clash*: if another channel in this puzzle's category already
        has the new channel name, "ask" raises ChannelNameClash before anything
        changes; "suffix" takes the next free ``-N`` name (see create_puzzle).
        """
        old_name, old_channel_name = puzzle.name, puzzle.channel_name
        puzzle.name = name
        if clean_channel_name(old_name) != clean_channel_name(name):
            # A -N on the stored channel name belongs to the OLD name (a clash
            # suffix, or just "Level 1"); it says nothing about the new one.
            # Without this, "Level 1" -> "Level" would read #level-1 as
            # "level" + a kept clash suffix and never rename the channel.
            puzzle.channel_name = None
        want = self.desired_channel_name(guild, hunt, puzzle)
        # get_channel_or_thread: a mini's channel_id is a thread in its minimeta's
        # channel, which get_channel never returns. An archived thread (a solved
        # mini) is not cached either; it keeps its old name.
        channel = (guild.get_channel_or_thread(puzzle.channel_id)
                   if guild is not None and puzzle.channel_id else None)
        # A thread reports its parent's category, but thread names don't clash
        # with the category's channels, so a mini skips the clash check.
        category = (None if puzzle.mini_of is not None
                    else getattr(channel, "category", None))
        if category is not None and text_channel_named(
                category, want, exclude_id=getattr(channel, "id", None)) is not None:
            if on_channel_clash == "ask":
                # nothing changed yet: leave it as it was
                puzzle.name, puzzle.channel_name = old_name, old_channel_name
                raise ChannelNameClash(want, free_suffixed_name(category, want))
            want = free_suffixed_name(category, want)
        puzzle.channel_name = want

        # Rename the Discord channel (skip when guild is None — web + test path).
        # Only edit when the normalised name actually changes: adding punctuation
        # Discord strips (e.g. "Monster Mash" -> "Monster Mash!") leaves
        # channel_name unchanged, and a no-op edit would waste a rename-bucket token.
        if channel is not None and self.needs_rename(channel, puzzle.channel_name):
            await self.safe_rename(channel, puzzle.channel_name)
        if guild is not None:
            # The voice channel follows the puzzle's name (best-effort).
            try:
                await voice.rename_puzzle_voice(guild, puzzle, name)
            except Exception:
                logger.exception("rename_puzzle: voice channel rename failed for %s", puzzle.id)

        PuzzleJsonDb.commit(puzzle)
        # A parent's hidden group is named for it: keep the name in step.
        # Best-effort: the rename itself is committed, so a failure here must
        # not skip the pin and sheet work below.
        try:
            hidden = TagGroupJsonDb.get_minimeta_group(puzzle.id)
            if hidden is not None and hidden.name != name:
                hidden.name = name
                TagGroupJsonDb.commit(hidden)
        except Exception:
            logger.exception("rename_puzzle: hidden group rename failed for puzzle %s", puzzle.id)

        # The pins carry the name: the puzzle's own title, and a mini's line in
        # its minimeta's mini list. Done before the slower sheet work so the
        # channel catches up at once. Best-effort: the rename is committed.
        parent = (PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)
                  if puzzle.mini_of is not None else None)
        for pinned in (puzzle, parent):
            if pinned is None:
                continue
            try:
                await self.notifier.refresh_info(guild, hunt, pinned)
            except Exception:
                logger.exception("rename_puzzle: pin refresh failed for puzzle %s", pinned.id)

        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None:
            await gsheet_cog.update_puzzle(puzzle, True)
            if sheet_location.has_own_file(puzzle):
                # A puzzle's own file is named after it (a mini's tab is in
                # its minimeta's file, and a group's file is not one puzzle's:
                # the tab rename above is all).
                # Best-effort: the id and link are unchanged, so a stale file
                # name is cosmetic and must not skip the refreshes below.
                try:
                    await gsheet_cog.rename_file(puzzle.google_sheet_id, name)
                except Exception:
                    logger.exception("rename_puzzle: could not rename file %s for puzzle %s",
                                     puzzle.google_sheet_id, puzzle.id)
            if puzzle.additional_sheets:
                # Extra sheets' tabs carry the puzzle's name ("Scratch (Old)").
                # Best-effort, like the file name: a stale title is cosmetic.
                try:
                    for sheet, title in await gsheet_cog.rename_extra_tabs(puzzle, old_name):
                        if sheet.tab_title is not None:
                            # The files-mode tab poller compares against this; left
                            # stale it would read our rename as a solver's.
                            sheet.tab_title = title
                            SheetsJsonDb.commit(sheet)
                except Exception:
                    logger.exception("rename_puzzle: could not rename extra tabs of puzzle %s",
                                     puzzle.id)
        # Its matching tab, retitled above (a mini's parent's is scheduled by
        # refresh_parent_rollup below).
        if puzzle.mini_of is None and self._has_matching_extra(puzzle):
            self.schedule_given_matching(hunt, puzzle.id)

        # Refresh metas this puzzle feeds to (same failure-isolation as solve).
        failed = []
        for tag in puzzle.tags:
            target_group = TagGroupJsonDb.get_by_attr(id=tag)
            if target_group is not None:
                try:
                    await self.refresh_target(hunt, target_group)
                except Exception:
                    failed.append(tag)

        # A mini's row is on its parent's roll-up table, which no refresh of the
        # mini's (visible) tags above reaches. Best-effort, as on solve: the badge
        # records staleness.
        if parent is not None:
            try:
                await self.refresh_parent_rollup(hunt, parent)
            except Exception:
                logger.exception("rename: minimeta rollup refresh failed for parent %s",
                                     puzzle.mini_of)

        # Puzzles feeding this one show its name in their Feeds line.
        if gsheet_cog is not None:
            await self.refresh_header_links(hunt, self._feeders_of(puzzle))

        if failed:
            raise SheetRefreshError(failed_group_ids=failed)

    @pushes_board(matching=True)
    async def rename_group(self, guild, hunt, tag_group, name):
        """Rename a group: rename its Discord container(s), set tag_group.name and
        rename its spreadsheet, which is named after it.

        GROUP ONLY — never renames the target puzzle, its channel, or its sheet
        tab. Caller must check for duplicate names before calling. Discord renames
        are skipped when guild is None (web/test path). Plan is computed from the
        group's CURRENT name, so it must run before the name is mutated.
        """
        if guild is not None:
            for obj, new_name in category_layout.group_rename_plan(
                guild, tag_group, name, TagGroupCategoryDb
            ):
                await self.safe_rename(obj, new_name)

        tag_group.name = name
        TagGroupJsonDb.commit(tag_group)

        # The pins carry the group's name: the group chat's title, and the
        # target's ("The meta channel for <group>"). Best-effort: it's committed.
        refreshes = [lambda: self.notifier.refresh_group_info(guild, hunt, tag_group)]
        target = (PuzzleJsonDb.get_by_attr(id=tag_group.target_puzzle_id)
                  if tag_group.target_puzzle_id else None)
        if target is not None:
            refreshes.append(lambda: self.notifier.refresh_info(guild, hunt, target))
        for refresh in refreshes:
            try:
                await refresh()
            except Exception:
                logger.exception("rename_group: pin refresh failed for group %s", tag_group.id)

        if tag_group.google_sheet_id:
            await self._name_group_file(hunt, tag_group.google_sheet_id)

    def get_minis(self, minimeta_id):
        """Return ordered list of mini-puzzle PuzzleData for a minimeta."""
        return PuzzleJsonDb.get_minis(minimeta_id)

    def mini_name_taken(self, parent_id, name, exclude_id=None) -> bool:
        """Whether a mini of *parent_id* (other than *exclude_id*) is already
        called *name*, ignoring case and spacing. Minis of ONE puzzle may not
        share a name (user, 2026-12-14: two "One"s under one puzzle gave two rows
        and a tab called "One (2)" nobody could tell apart). Minis of different
        puzzles may, and a mini may share a name with an ordinary puzzle."""
        key = " ".join((name or "").split()).casefold()
        return any(m.id != exclude_id and " ".join((m.name or "").split()).casefold() == key
                   for m in self.get_minis(parent_id))

    def mini_by_number(self, parent_id, number):
        """The Nth mini (1-indexed, as `!list_minis` prints them) of the puzzle
        *parent_id*. ValueError when there is no such number. `!solve_mini` and
        `!unsolve_mini` resolve the number with this, then write the mini under
        its own lock through solve / unsolve, like any puzzle."""
        minis = self.get_minis(parent_id)
        if number < 1 or number > len(minis):
            raise ValueError(f"No mini #{number} \u2014 {len(minis)} mini(s) exist")
        return minis[number - 1]

    async def delete_mini(self, guild, hunt, mini):
        """Delete a single mini-puzzle (thread + sheet tab + DB row). delete_puzzle
        then re-renders its parent's roll-up (or puts the tab back, for the last
        mini of a parent no visible group targets), so the removed row disappears
        from the parent's own sheet. Returns the parent PuzzleData so the caller can
        refresh its pinned mini-list. Guild may be None (skips thread deletion).

        Raises ValueError if *mini* is not a mini-puzzle. No @pushes_board: the
        nested delete_puzzle already pushes, and the board carries the mini list,
        not the sheet render.
        """
        if not mini.mini_of:
            raise ValueError("not a mini-puzzle")
        parent = PuzzleJsonDb.get_by_attr(id=mini.mini_of)
        await self.delete_puzzle(guild, hunt, mini)
        return parent

    def _subpuzzle_group_for(self, hunt, parent) -> TagGroupData:
        """The group a new mini of *parent* is tagged into: the visible group
        targeting *parent* if there is one, else its hidden Minimeta group, created
        on first use (named for the parent, with no home: category_id NULL, as a
        visible group promoted in place may hold the parent's channel id) and given
        the parent's ``target`` tag."""
        group = TagGroupJsonDb.get_by_attr(target_puzzle_id=parent.id)
        if group is not None:
            return group
        return self._hidden_group_for(hunt, parent)

    def _hidden_group_for(self, hunt, parent) -> TagGroupData:
        """*parent*'s hidden Minimeta group, found or made (see
        _subpuzzle_group_for), whether or not a visible group targets it too."""
        group = TagGroupJsonDb.get_minimeta_group(parent.id)
        if group is not None:
            return group
        group = TagGroupJsonDb.create_minimeta_group(parent.name, hunt.id, parent.id)
        PuzzleJsonDb.tag_puzzle_with_edge(parent.id, group.id, "target")
        if parent.solved:
            # Made for an already-solved parent: starts in step with it.
            group.status = "solved"
            group.solve_time = parent.solve_time
            TagGroupJsonDb.commit(group)
        return group

    def _rehome_minis(self, hunt, parent, minis=None, *, hidden: bool = False) -> None:
        """Tag each of *parent*'s minis (if any) into the group
        _subpuzzle_group_for now gives it (the visible group targeting it, else
        its hidden Minimeta group, found or made), moving the subpuzzle tag from
        any other group; a mini with no subpuzzle tag left (its group was
        deleted) just gets the new one. No minis: does nothing.

        *minis*: the list to rehome, read by the caller with get_minis BEFORE
        it deleted the minis' group or changed its target_puzzle_id. get_minis
        finds minis through that group's target, so once the link is broken it
        finds none (or, after a swap, the NEW target's). Omitted: read here, for
        a caller that has only just made the link (a promote).

        ``hidden=True``: into the parent's hidden group even though a visible
        group still targets it. For a caller about to break that link (a demote,
        a convert to a plain puzzle): the minis move FIRST, while they can
        still be found, so a failure part-way leaves each mini with a parent
        either way and a retry finds them all.

        Each mini's tag moves in one statement (move_subpuzzle_tag): a mini is
        never without a tag."""
        if minis is None:
            minis = PuzzleJsonDb.get_minis(parent.id)
        if not minis:
            return
        group = (self._hidden_group_for(hunt, parent) if hidden
                 else self._subpuzzle_group_for(hunt, parent))
        moved: dict[int, int] = {}   # group id -> answers gained (+) or lost (-)
        for mini in minis:
            old = PuzzleJsonDb.get_subpuzzle_group_id(mini.id)
            if old == group.id:
                continue
            n = mini.expected_answers or 1
            PuzzleJsonDb.move_subpuzzle_tag(mini.id, group.id)
            if old is not None:
                moved[old] = moved.get(old, 0) - n
            moved[group.id] = moved.get(group.id, 0) + n
        # A hand-set Expect follows its minis out of and into a group (a hidden
        # group stores nothing; a group already deleted is skipped).
        for gid, delta in moved.items():
            self._shift_hand_set_expected(TagGroupJsonDb.get_by_attr(id=gid), delta)

    async def _refresh_parent_rollup_safe(self, hunt, parent, what) -> None:
        """refresh_parent_rollup when *parent* has minis, best-effort: a failure
        is logged (the badge records it) and never fails *what*."""
        if not PuzzleJsonDb.get_minis(parent.id):
            return
        try:
            await self.refresh_parent_rollup(hunt, parent)
        except Exception:
            logger.exception("%s: parent roll-up refresh failed for %s", what, parent.id)

    def _drop_empty_minimeta_group(self, parent_id: int) -> None:
        """Delete *parent_id*'s hidden Minimeta group once no subpuzzle is tagged
        into it. A visible group is never touched (only get_minimeta_group is read)."""
        group = TagGroupJsonDb.get_minimeta_group(parent_id)
        if group is not None and PuzzleJsonDb.count_subpuzzles(group.id) == 0:
            TagGroupJsonDb.delete(group.id)

    @staticmethod
    def _drop_given_group(mini_id: int) -> None:
        """Delete the hidden Minimeta group targeting the mini *mini_id* (the one
        holding its parent's given answers), if any; its placements go by cascade.
        Called wherever a mini's row is deleted: tag_group.target_puzzle_id has no
        foreign key, so nothing else would."""
        group = TagGroupJsonDb.get_minimeta_group(mini_id)
        if group is not None:
            TagGroupJsonDb.delete(group.id)


    @staticmethod
    def _header_layout_for(hunt) -> str:
        """The header layout a new puzzle takes from its hunt (unknown -> full)."""
        style = getattr(hunt, "header_style", None)
        return style if style in HEADER_STYLES else HEADER_FULL

    @pushes_board()
    async def create_mini(self, guild, hunt, minimeta, name, notifier=None):
        """Create a mini-puzzle: thread in minimeta's channel + Google tab + PuzzleData row.

        The mini is a child (subpuzzle tag) of the minimeta — NOT a round feeder, so
        it has no visible tag, only its hidden `subpuzzle` tag: it rolls up onto the
        minimeta's own table (the group the tag points into, via
        refresh_parent_rollup on solve/unsolve/create), never onto the minimeta's
        round meta. Neither puzzle's puzzle_type is touched: that field is the
        solvers' own free-form label.

        Files hunt: the mini's tab goes in the minimeta's file (the mini carries
        that file id). A minimeta with no file (its copy failed) is refused with
        RuntimeError("parent_sheet_missing") before anything changes.
        """
        if minimeta.mini_of:
            raise RuntimeError("mini_of_a_mini")
        if self.mini_name_taken(minimeta.id, name):
            raise RuntimeError("mini_exists")
        # The mini's tab goes where its parent's is: in the parent's file when
        # it has one (or should have: a files hunt whose copy failed).
        files_mode = sheet_location.in_own_file(hunt, minimeta)
        if files_mode and not minimeta.google_sheet_id:
            raise RuntimeError("parent_sheet_missing")

        mini = PuzzleData(
            name=name,
            hunt_id=hunt.id,
            start_time=datetime.datetime.now(tz=pytz.UTC),
            status='unstarted',
            # In hand before the tag exists: the sheet code reads it to place
            # the mini's tab in its parent's file.
            mini_of=minimeta.id,
        )

        if files_mode:
            mini.google_sheet_id = minimeta.google_sheet_id
        mini.header_layout = self._header_layout_for(hunt)
        # A puzzle that already has given answers makes its minis ready for them
        # from the start: the tab is made in the target layout with its (empty)
        # Table, so nothing on it ever moves (given answers stage 5). Set only
        # when a tab is about to be made in that layout.
        mini.given_ready = bool(self._gsheet_cog(hunt) is not None
                                and (minimeta.given_answers or []))

        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None:
            if files_mode or (minimeta.google_page_id and not minimeta.on_solved_sheet):
                # Beside its parent, in either kind of hunt: after the parent's
                # tab, its matching tab and its other minis there.
                insert_idx = await gsheet_cog.mini_insert_index(
                    minimeta, [m for m in self.get_minis(minimeta.id) if not m.on_solved_sheet])
            else:
                # A tabs hunt whose parent's tab is on the solved spreadsheet (or
                # has none): made on the live one as any puzzle is, then carried
                # to its parent's side (sync_minis_side, scheduled below).
                existing = PuzzleJsonDb.get_all_from_hunt(hunt.id)
                insert_idx = await gsheet_cog.compute_insert_index(  # minis are regular
                    False, existing, spreadsheet_id=gsheet_cog.spreadsheet_of(mini))
            # The sheet code makes a mini's tab where its file id says, but it
            # reads a files-mode hunt as "this mini must have a file". A mini of
            # a parent that is a tab of the hunt's spreadsheet has none, rightly,
            # so in that one case (a hunt holding both kinds) the hunt is
            # withheld and the tab is made as in a tabs hunt.
            tab_in_files_mode = (not files_mode
                                 and sheet_location.new_sheets_get_own_file(hunt))
            await gsheet_cog.create_puzzle_spreadsheet(
                mini, index=insert_idx, hunt=None if tab_in_files_mode else hunt,
                **self._header_links_kw(self._links_to_safe(hunt, [minimeta])))

        PuzzleJsonDb.commit(mini)
        if mini.given_ready:
            PuzzleJsonDb.mark_given_ready(mini.id)    # commit() does not write it
        group = self._subpuzzle_group_for(hunt, minimeta)
        PuzzleJsonDb.tag_puzzle_with_edge(mini.id, group.id, SUBPUZZLE_EDGE)
        mini.mini_of = minimeta.id
        mini.mini_group_id = group.id
        self._shift_hand_set_expected(group, mini.expected_answers or 1)

        try:
            channel = guild.get_channel(minimeta.channel_id)
            thread = await channel.create_thread(
                name=clean_channel_name(name),
                type=discord.ChannelType.public_thread,
            )
        except Exception:
            # The thread failed after the tab, the row and the tag were saved:
            # take them back, as create_puzzle does when its channel fails, so
            # the failure leaves nothing behind and a retry makes one mini.
            await self._cleanup_orphan_puzzle(hunt, mini)      # tab + row (the tag goes with the row)
            try:
                self._shift_hand_set_expected(
                    TagGroupJsonDb.get_by_attr(id=group.id), -(mini.expected_answers or 1))
                self._drop_empty_minimeta_group(minimeta.id)
            except Exception:
                logger.exception("create_mini: could not undo the group upkeep for %s", minimeta.id)
            raise
        mini.channel_id = thread.id
        mini.channel_name = thread.name
        PuzzleJsonDb.commit(mini)

        # Best-effort welcome message in the new thread: name the parent minimeta and
        # link to the mini's Google sheet tab. A Discord hiccup must not fail the create.
        try:
            sheet_url = puzzle_location(hunt, mini).url or "?"
            await thread.send(
                f"This thread is for mini puzzle **{mini.name}** from mini meta "
                f"**{minimeta.name}**.\n{sheet_url}"
            )
        except Exception:
            logger.exception("create_mini: failed to post welcome message for mini %s", mini.id)

        # Render the (now larger) mini list onto the minimeta's own sheet. Best-effort:
        # a Sheets hiccup must not fail the create — the badge records the staleness.
        try:
            await self.refresh_parent_rollup(hunt, minimeta)
        except Exception:
            logger.exception("create_mini: minimeta rollup refresh failed for %s", minimeta.id)
        # The first mini's render promotes the minimeta's tab, re-stamping its
        # header and so clearing its own Feeds line; write it back.
        # Reloaded: the copy in hand predates the mini, so its is_minimeta (a
        # load-time flag) is False and its header shift would be 0, not the 1 the
        # promote just laid out.
        if gsheet_cog is not None and len(self.get_minis(minimeta.id)) == 1:
            await self.refresh_header_links(hunt, [minimeta], reload=True)
        if not files_mode and minimeta.on_solved_sheet:
            self.schedule_minis_side(hunt, minimeta.id)
        return mini

    @pushes_board()
    async def add_sheet(self, hunt, puzzle, name, *, added_by=""):
        """Create an extra working sheet (name optional). Raises
        RuntimeError("solved_no_sheets") if the puzzle is solved. Returns the
        AdditionalSheetData. Announces it in the puzzle's channel (*added_by*
        names who). Does NOT refresh the pinned info — the edge does."""
        if puzzle.solved:
            raise RuntimeError("solved_no_sheets")
        sheet = AdditionalSheetData(
            puzzle_id=puzzle.id,
            puzzle_name=name or f"Extra sheet for {puzzle.name}",
            # Beside its puzzle's tab: in a files hunt that is the puzzle's own
            # file (or a mini's minimeta file); "" for a tab puzzle.
            google_sheet_id=puzzle.google_sheet_id or "",
            # On its puzzle's side: an unsolved mini's tab can be on the solved
            # spreadsheet (carried there with its solved parent), and the new
            # tab is made beside it.
            on_solved_sheet=bool(puzzle.on_solved_sheet),
        )
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None:
            sheet.google_page_id = await gsheet_cog.create_additional_spreadsheet(
                puzzle, name, sheet=sheet)
        puzzle.additional_sheets.append(sheet)
        SheetsJsonDb.commit(sheet)
        await self._announce_sheet(puzzle.channel_id, sheet.puzzle_name,
                                   additional_sheet_location(hunt, sheet).url, added_by)
        return sheet

    async def list_templates(self) -> list:
        """The puzzle templates on offer (sheet_templates.Template), [] when the
        site has no template workbook. Remembered for CACHE_SECONDS."""
        if not config.template_spreadsheet:
            return []
        until, templates = self._templates
        if time.monotonic() < until:
            return templates
        gsheet_cog = self.bot.get_cog("GoogleSheets")
        if gsheet_cog is None:
            raise RuntimeError("gsheet_unavailable")
        sheets = (await gsheet_cog.sheet_list(config.template_spreadsheet))["sheets"]
        templates = sheet_templates.offered(sheets)
        self._templates = (time.monotonic() + sheet_templates.CACHE_SECONDS, templates)
        return templates

    @pushes_board()
    async def add_template(self, guild, hunt, puzzle, template_id, *, added_by=""):
        """Copy a template into *puzzle*'s spreadsheet, right after its own tab, as
        an extra sheet titled "Template (Puzzle)". It is a solver tab, recorded as
        a registered one is (register_tabs.is_registered): the bot never writes
        its cells, and it follows the puzzle's renames and moves.

        The caller holds the puzzle's lock (sheet_ops.add_template). Announces it
        and refreshes the pin. Raises RuntimeError(slug), refusals.TEMPLATE_REFUSALS."""
        if puzzle.solved:
            raise RuntimeError("solved_no_sheets")
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            raise RuntimeError("gsheet_unavailable")
        if not puzzle.google_page_id:
            raise RuntimeError("puzzle_has_no_sheet")
        templates = await self.list_templates()
        if not templates and not config.template_spreadsheet:
            raise RuntimeError("no_templates")
        template = next((t for t in templates if t.page_id == str(template_id)), None)
        if template is None:
            raise RuntimeError("template_not_found")

        home, page = gsheet_cog.spreadsheet_of(puzzle), int(template.page_id)
        title = gsheet_cog._extra_tab_title(template.title, puzzle.name)
        index = await gsheet_cog.get_puzzle_sheet_index(puzzle, home) + 1
        new_page = await gsheet_cog.copy_tab(page, title, config.template_spreadsheet, home,
                                             index=index)
        sheet = AdditionalSheetData(
            puzzle_id=puzzle.id, puzzle_name=template.title, solver_tab=True,
            google_page_id=str(new_page), google_sheet_id=puzzle.google_sheet_id or "",
            on_solved_sheet=bool(puzzle.on_solved_sheet))
        try:
            sheet.tab_title = await gsheet_cog.get_page_name_by_id(new_page, home) or title
            SheetsJsonDb.commit(sheet)
        except Exception:
            await gsheet_cog._remove_copy(new_page, home, page)
            raise
        puzzle.additional_sheets.append(sheet)
        await self._announce_sheet(puzzle.channel_id, sheet.puzzle_name,
                                   additional_sheet_location(hunt, sheet).url, added_by)
        try:
            await self.notifier.refresh_info(guild, hunt, puzzle)
        except Exception:
            logger.exception("add_template: pin refresh failed for puzzle %s", puzzle.id)
        return sheet

    @pushes_board()
    async def remove_sheet(self, hunt, puzzle, sheet_id):
        """Remove an additional sheet by id and delete its Google tab, whoever
        made it (unlink_sheet keeps the tab). Raises RuntimeError:
        "sheet_not_found" if absent, or "matching_sheet". Does NOT refresh the
        pinned info — the edge does."""
        sheet = self._removable_sheet(puzzle, sheet_id)
        await self._delete_additional_sheet(hunt, puzzle, sheet, keep_tab=False)

    @pushes_board()
    async def unlink_sheet(self, hunt, puzzle, sheet_id):
        """Take an additional sheet off the puzzle's list and keep its Google
        tab, which Find tabs and !register_sheet then offer. Raises as
        remove_sheet does. Does NOT refresh the pinned info — the edge does."""
        sheet = self._removable_sheet(puzzle, sheet_id)
        await self._delete_additional_sheet(hunt, puzzle, sheet, keep_tab=True)

    @staticmethod
    def _removable_sheet(puzzle, sheet_id):
        """The puzzle's additional sheet with that id, or RuntimeError."""
        sheet = next((s for s in puzzle.additional_sheets if s.id == sheet_id), None)
        if sheet is None:
            raise RuntimeError("sheet_not_found")
        if sheet.given_matching:
            # The given answers' matching tab goes only with its puzzle.
            raise RuntimeError("matching_sheet")
        return sheet

    async def remove_sheet_by_index(self, hunt, puzzle, index):
        """Remove an additional sheet by 1-based index. Raises IndexError if out of bounds.
        Converts the index to a sheet id and delegates to remove_sheet."""
        await self.remove_sheet(hunt, puzzle, self._sheet_at(puzzle.additional_sheets, index).id)

    async def unlink_sheet_by_index(self, hunt, puzzle, index):
        """unlink_sheet by 1-based index. Raises IndexError if out of bounds."""
        await self.unlink_sheet(hunt, puzzle, self._sheet_at(puzzle.additional_sheets, index).id)

    @staticmethod
    def _sheet_at(sheets, index):
        """The sheet at a 1-based !list_sheets number, or IndexError."""
        if index < 1 or index > len(sheets):
            raise IndexError(f"Sheet index {index} out of range (1–{len(sheets)})")
        return sheets[index - 1]

    @syncs_sheet_files()
    async def create_hunt_solved_sheet(self, hunt) -> str:
        """Create the hunt's solved-puzzles spreadsheet and record it (C7).

        Returns the new spreadsheet id. Raises RuntimeError("solved_sheet_exists")
        when the hunt already has one, and RuntimeError("gsheet_unavailable")
        when the Sheets cog is not loaded.

        Lock-free by the bot/core convention -- hunt_sheet_lock is held at the
        EDGE (see its docstring), so both callers wrap this call and the service
        never re-acquires it. That wrapping is what makes the exists-check and
        the create one critical section: unlocked, two invocations (a
        double-click, or bang and web together) both passed the check and
        created two Drive spreadsheets, orphaning one.

        The web route and !use_solved_sheet each hand-rolled this and had
        already drifted: the bang tested `len(hunt.solved_sheet_id) > 0`, which
        raises TypeError on a NULL column, and committed the hunt row even with
        no Sheets cog. Truthiness covers both spellings of "not set", and the
        commit happens only after a sheet really exists.
        """
        # A solved spreadsheet is a tabs-hunt setting: it can be turned on
        # only while the mode is tabs.
        if sheet_location.new_sheets_get_own_file(hunt):
            raise RuntimeError("files_mode_no_solved_sheet")
        if hunt.solved_sheet_id:
            raise RuntimeError("solved_sheet_exists")
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            raise RuntimeError("gsheet_unavailable")
        hunt.solved_sheet_id = await gsheet_cog.create_solved_sheet(hunt.name)
        HuntJsonDb.commit(hunt)
        if hunt.drive_folder_id:
            # A hunt that has a folder (its mode was changed mid-hunt) keeps
            # everything in it: delete_hunt and sharing go by the folder.
            try:
                await gsheet_cog.move_file(hunt.solved_sheet_id, hunt.drive_folder_id)
            except Exception:
                logger.exception("could not move the new solved spreadsheet %s into the "
                                 "hunt's folder %s", hunt.solved_sheet_id, hunt.drive_folder_id)
        drive_sharing.schedule_preshare_hunt(self.bot, hunt)
        return hunt.solved_sheet_id

    @pushes_board()
    async def add_hunt_sheet(self, hunt, name, *, added_by=""):
        """Create a working sheet that belongs to the HUNT, not to a puzzle.

        Somewhere to pick at something found in a page's alt text, or loose on the
        hunt site, before anyone knows which puzzle it belongs to. Returns the
        AdditionalSheetData.

        A plain blank tab, not a puzzle's extra: create_additional_spreadsheet
        derives its insert index from the puzzle's own tab and writes a header
        hyperlink from the puzzle's url/name, none of which means
        anything here. Always on the hunt's MAIN spreadsheet -- a hunt sheet is
        never solved, so the solved spreadsheet is never the target.
        """
        gsheet_cog = self._gsheet_cog(hunt)
        sheet = AdditionalSheetData(
            hunt_id=hunt.id,
            puzzle_name=name or f"Sheet for {hunt.name}",
        )
        if gsheet_cog is not None:
            # create_blank_tab does NOT dedupe the tab name, and the
            # Sheets API rejects a duplicate tab title, so uniquify first and keep
            # the name we actually used.
            unique = await gsheet_cog.get_unique_tab_name(
                sheet.puzzle_name, hunt.google_sheet_id)
            sheet.puzzle_name = unique
            sheet.google_page_id = await gsheet_cog.create_blank_tab(
                hunt.google_sheet_id, unique)
        SheetsJsonDb.commit(sheet)
        await self._open_hunt_sheet_thread(hunt, sheet)
        await self._announce_sheet(hunt.channel_id, sheet.puzzle_name,
                                   hunt_sheet_location(hunt, sheet.google_page_id).url,
                                   added_by, thread_id=sheet.thread_id)
        await self._refresh_hunt_pin(hunt)
        return sheet

    async def _announce_sheet(self, channel_id, name, url, added_by, *, thread_id=None,
                              note="") -> None:
        """Best-effort: tell *channel_id* a bot-made sheet exists, with its link
        and who added it. Shared by the bang and web paths of both puzzle extras
        and hunt sheets (solver tabs the poller registers are not announced)."""
        channel = self.bot.get_channel(channel_id) if channel_id else None
        if channel is None:
            return
        who = f"**{added_by}** added" if added_by else "Added"
        text = f"📄 {who} sheet **{name}**"
        if url:
            text += f": {url}"
        if thread_id:
            text += f" · discuss in <#{thread_id}>"
        if note:
            text += f"\n{note}"
        try:
            await channel.send(text, allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            logger.exception("Could not announce sheet %r in channel %s", name, channel_id)

    async def _open_hunt_sheet_thread(self, hunt, sheet) -> None:
        """Best-effort: a public thread off the hunt's general channel to discuss
        *sheet* in, opened with the sheet's link; its id is saved on the row. A
        Discord failure leaves the sheet without a thread, never fails the add."""
        channel = self.bot.get_channel(hunt.channel_id) if hunt.channel_id else None
        if channel is None:
            return
        try:
            thread = await channel.create_thread(
                name=clean_channel_name(sheet.puzzle_name),
                type=discord.ChannelType.public_thread,
            )
        except Exception:
            logger.exception("add_hunt_sheet: could not open a thread for sheet %s", sheet.id)
            return
        sheet.thread_id = thread.id
        SheetsJsonDb.commit(sheet)
        try:
            url = hunt_sheet_location(hunt, sheet.google_page_id).url or "?"
            await thread.send(
                f"This thread is for the hunt working sheet **{sheet.puzzle_name}**.\n{url}")
        except Exception:
            logger.exception("add_hunt_sheet: could not post in the thread for sheet %s", sheet.id)

    async def _archive_hunt_sheet_thread(self, sheet) -> None:
        """Best-effort: archive a removed hunt sheet's thread (kept, not deleted:
        a later post reopens it). Nothing to do for a sheet that has none."""
        if not sheet.thread_id:
            return
        try:
            thread = self.bot.get_channel(sheet.thread_id)
            if thread is None:
                thread = await self.bot.fetch_channel(sheet.thread_id)
            await thread.edit(archived=True)
        except Exception:
            logger.exception("remove_hunt_sheet: could not archive thread %s", sheet.thread_id)

    async def _refresh_hunt_pin(self, hunt) -> None:
        """Best-effort refresh of the hunt channel's pin, which lists its sheets."""
        channel = self.bot.get_channel(hunt.channel_id) if hunt.channel_id else None
        if channel is None:
            return
        try:
            await self.notifier.refresh_info(channel.guild, hunt)
        except Exception:
            logger.exception("Could not refresh the pin of hunt %s", hunt.id)

    # -- Tabs people added by hand to a shared spreadsheet (register_tabs) --------

    def _tab_places(self, hunt, puzzles, puzzle=None) -> dict:
        """{spreadsheet id: its name in words} of the spreadsheets that can hold a
        tab nobody has registered: *puzzle*'s own (when given, first), the
        hunt's, the solved one, the groups' files, and a puzzle's own file once
        a tab was taken off its list. The poller lists the other own files."""
        groups: dict = {}
        for group in TagGroupJsonDb.get_all(hunt.id):
            if group.google_sheet_id:
                groups.setdefault(group.google_sheet_id, []).append(group.name)
        own = {p.google_sheet_id: f"{p.name}'s file" for p in puzzles
               if sheet_location.has_own_file(p)}
        unlisted = SheetsJsonDb.files_with_ignored_tabs(own)
        places = {hunt.google_sheet_id: "the hunt's spreadsheet",
                  hunt.solved_sheet_id: "the solved spreadsheet"}
        for row in SheetFilesDb.group_files(hunt.id):
            names = groups.get(row["spreadsheet_id"])
            places[row["spreadsheet_id"]] = f"{' / '.join(names)}'s file" if names else "a group's file"
        places.update({sid: name for sid, name in own.items() if sid in unlisted})
        if puzzle is not None:
            home = sheet_location.puzzle_location(hunt, puzzle).spreadsheet_id
            places = {home: places.get(home) or own.get(home) or "this puzzle's file", **places}
        return {sid: name for sid, name in places.items() if sid}

    def _pages_in_use(self, hunt, puzzles) -> tuple:
        """({spreadsheet id: tab ids in use}, tab ids in use in any spreadsheet).
        Raises if any record cannot be read: a tab in use must never be offered."""
        known = register_tabs.known_pages(hunt, puzzles)
        hunt_pages, stubs = self._hunt_level_pages(hunt)
        known[hunt.google_sheet_id] |= hunt_pages
        for row in SheetFilesDb.group_files(hunt.id):
            if row["notes_page_id"]:
                known[row["spreadsheet_id"]].add(str(row["notes_page_id"]))
        return known, stubs

    def _free_tabs(self, hunt, spreadsheet_id, sheets, in_use) -> list:
        """The (tab id, title) of each tab in *sheets* that is nobody's."""
        known, stubs = in_use
        free = []
        for sheet in sheets:
            props = sheet["properties"]
            page, title = str(props.get("sheetId", 0)), props.get("title", "")
            if props.get("hidden") or self._is_structural_title(title):
                continue
            if page in known[spreadsheet_id] or page in stubs:
                continue
            if spreadsheet_id == hunt.solved_sheet_id and (page, title) == ("0", "Sheet1"):
                continue        # the blank tab Google made the solved spreadsheet with
            free.append((page, title))
        return free

    async def find_unregistered_tabs(self, hunt, puzzle=None) -> tuple:
        """The tabs of *hunt*'s shared spreadsheets that belong to nothing: (a list
        of register_tabs.FoundTab, the names of spreadsheets that could not be
        read). One Google read per spreadsheet, so only ever when asked. With
        *puzzle*, its own spreadsheet is included and comes first."""
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            raise RuntimeError("gsheet_unavailable")
        puzzles = PuzzleJsonDb.get_all_from_hunt(hunt.id)
        names = [(p.id, p.name) for p in puzzles]
        in_use = self._pages_in_use(hunt, puzzles)
        places = self._tab_places(hunt, puzzles, puzzle)
        few = asyncio.Semaphore(5)      # a groups hunt can have twenty files

        async def read(spreadsheet_id):
            async with few:
                try:
                    return (await gsheet_cog.sheet_list(spreadsheet_id))["sheets"]
                except Exception:  # noqa: BLE001
                    logger.exception("could not list the tabs of %s (%s)",
                                     spreadsheet_id, places[spreadsheet_id])
                    return None

        listings = await asyncio.gather(*(read(sid) for sid in places))
        unread = [place for place, sheets in zip(places.values(), listings) if sheets is None]
        tabs = [register_tabs.FoundTab(spreadsheet_id, page, title, place,
                                       register_tabs.suggest_puzzle(title, names))
                for (spreadsheet_id, place), sheets in zip(places.items(), listings)
                for page, title in self._free_tabs(hunt, spreadsheet_id, sheets or [], in_use)]
        return tabs, unread

    @pushes_board()
    async def register_tab(self, guild, hunt, puzzle, spreadsheet_id, page_id, *, added_by=""):
        """Make a tab nobody has registered one of *puzzle*'s sheets, titled
        "name (Puzzle)", or a hunt working sheet when *puzzle* is None. It is a
        solver tab: the bot never writes its cells. It must be in the same
        spreadsheet as its puzzle (a solve writes to them in one request), so
        one from elsewhere is copied there and the original deleted last.

        The caller holds the locks (sheet_ops.register_tab). Checks again that
        the tab is free. Raises RuntimeError(slug), refusals.REGISTER_REFUSALS."""
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            raise RuntimeError("gsheet_unavailable")
        if puzzle is not None and not puzzle.google_page_id:
            raise RuntimeError("puzzle_has_no_sheet")
        puzzles = PuzzleJsonDb.get_all_from_hunt(hunt.id)
        place = self._tab_places(hunt, puzzles, puzzle).get(spreadsheet_id)
        if place is None:
            raise RuntimeError("tab_not_found")
        in_use = self._pages_in_use(hunt, puzzles)
        sheets = (await gsheet_cog.sheet_list(spreadsheet_id))["sheets"]
        title = dict(self._free_tabs(hunt, spreadsheet_id, sheets, in_use)).get(str(page_id))
        if title is None:
            raise RuntimeError("tab_not_found")

        if puzzle is None:
            home, wanted, colour = hunt.google_sheet_id, title, False
            sheet = AdditionalSheetData(hunt_id=hunt.id, puzzle_name=title, solver_tab=True)
        else:
            home = gsheet_cog.spreadsheet_of(puzzle)
            base = register_tabs.base_title(title, [p.name for p in puzzles])
            wanted, colour = gsheet_cog._extra_tab_title(base, puzzle.name), bool(puzzle.solved)
            sheet = AdditionalSheetData(
                puzzle_id=puzzle.id, puzzle_name=base, solver_tab=True,
                google_sheet_id=puzzle.google_sheet_id or "",
                on_solved_sheet=bool(puzzle.on_solved_sheet))

        page, moved, original_left = int(page_id), home != spreadsheet_id, False
        if moved:
            original_left = await self._bring_tab_home(
                gsheet_cog, puzzle, sheet, page, spreadsheet_id, home, wanted, colour)
        else:
            requests = []
            if wanted != title:
                wanted = gsheet_cog._unique_name(wanted, [
                    s["properties"]["title"] for s in sheets
                    if str(s["properties"].get("sheetId", 0)) != str(page)])
                requests.append(gsheet_cog._sheet_props_request(page, "title", wanted))
            if colour:
                requests.append(gsheet_cog.change_tab_colour("green", page))
            if requests:
                await gsheet_cog.batch_update({"requests": requests}, spreadsheet_id=home)
            sheet.google_page_id, sheet.tab_title = str(page), wanted
            SheetsJsonDb.commit(sheet)

        note = f"It was moved here from {place}, so its link is new." if moved else ""
        if puzzle is None:
            url = hunt_sheet_location(hunt, sheet.google_page_id).url
            await self._open_hunt_sheet_thread(hunt, sheet)
            await self._announce_sheet(hunt.channel_id, sheet.puzzle_name, url, added_by,
                                       thread_id=sheet.thread_id, note=note)
            await self._refresh_hunt_pin(hunt)
        else:
            puzzle.additional_sheets.append(sheet)
            url = additional_sheet_location(hunt, sheet).url
            await self._announce_sheet(puzzle.channel_id, sheet.puzzle_name, url, added_by, note=note)
            try:
                await self.notifier.refresh_info(guild, hunt, puzzle)
            except Exception:
                logger.exception("register_tab: pin refresh failed for puzzle %s", puzzle.id)
        return register_tabs.Registered(sheet, url, moved, original_left)

    async def _bring_tab_home(self, gsheet_cog, puzzle, sheet, page, from_id, home, title,
                              colour) -> bool:
        """Move tab *page* of *from_id* into spreadsheet *home* as *title*, beside
        *puzzle*'s tab, and save *sheet* pointing at it. Order: copy, check that
        nobody typed in the original meanwhile, save the row, delete the
        original. Any failure before the row is saved removes the copy, so the
        original is what is left. Returns True if the original stayed behind."""
        before = await gsheet_cog.tab_fingerprints(from_id, [page])
        index = (None if puzzle is None
                 else await gsheet_cog.get_puzzle_sheet_index(puzzle, home) + 1)
        new_page = await gsheet_cog.copy_tab(page, title, from_id, home, index=index)
        try:
            if colour:
                await gsheet_cog.batch_update(
                    {"requests": [gsheet_cog.change_tab_colour("green", new_page)]},
                    spreadsheet_id=home)
            sheet.google_page_id = str(new_page)
            sheet.tab_title = await gsheet_cog.get_page_name_by_id(new_page, home) or title
            if puzzle is None:
                sheet.puzzle_name = sheet.tab_title
            # Last before the save, so the gap a keystroke could fall in is short.
            if await gsheet_cog.tab_fingerprints(from_id, [page]) != before:
                raise RuntimeError("tab_being_edited")
            SheetsJsonDb.commit(sheet)
        except Exception:
            await gsheet_cog._remove_copy(new_page, home, page)
            raise
        try:
            await gsheet_cog.delete_sheet_tab(page, from_id)
        except Exception:
            logger.exception("register_tab: could not delete the original tab %s of %s",
                             page, from_id)
            return True
        return False

    def get_hunt_sheets(self, hunt):
        """The hunt's own working sheets, ordered as !list_sheets numbers them."""
        return SheetsJsonDb.get_by_hunt(hunt.id)

    @pushes_board()
    async def remove_hunt_sheet(self, hunt, sheet_id):
        """Remove one of the hunt's own working sheets by id and delete its
        Google tab, whoever made it. Raises RuntimeError("sheet_not_found") if
        absent."""
        await self._drop_hunt_sheet(hunt, sheet_id, keep_tab=False)

    @pushes_board()
    async def unlink_hunt_sheet(self, hunt, sheet_id):
        """Take one of the hunt's own working sheets off the list and keep its
        Google tab. Raises RuntimeError("sheet_not_found") if absent."""
        await self._drop_hunt_sheet(hunt, sheet_id, keep_tab=True)

    async def _drop_hunt_sheet(self, hunt, sheet_id, *, keep_tab):
        """Not _delete_additional_sheet: that reads puzzle.solved to pick the
        spreadsheet and mutates puzzle.additional_sheets, and a hunt sheet has
        neither a puzzle nor a solved state.
        """
        sheet = next((s for s in SheetsJsonDb.get_by_hunt(hunt.id)
                      if s.id == sheet_id), None)
        if sheet is None:
            raise RuntimeError("sheet_not_found")
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None and not keep_tab:
            try:
                # None -> live: a hunt sheet is never on the solved spreadsheet.
                await gsheet_cog.delete_sheet(sheet.google_page_id, spreadsheet_id=None)
            except Exception:
                # Idempotent, as _delete_additional_sheet is: a tab someone
                # already removed by hand must not leave an undeletable row.
                logger.exception(
                    "Failed to delete Google tab for hunt sheet %s", sheet.id)
        await self._archive_hunt_sheet_thread(sheet)
        SheetsJsonDb.delete(sheet.id)
        await self._refresh_hunt_pin(hunt)

    async def remove_hunt_sheet_by_index(self, hunt, index):
        """Remove one of the hunt's own sheets by its 1-based !list_sheets number.
        Raises IndexError if out of bounds."""
        sheets = SheetsJsonDb.get_by_hunt(hunt.id)
        await self.remove_hunt_sheet(hunt, self._sheet_at(sheets, index).id)

    async def unlink_hunt_sheet_by_index(self, hunt, index):
        """unlink_hunt_sheet by its 1-based !list_sheets number. Raises
        IndexError if out of bounds."""
        sheets = SheetsJsonDb.get_by_hunt(hunt.id)
        await self.unlink_hunt_sheet(hunt, self._sheet_at(sheets, index).id)

    # -------------------------------------------------------------------------
    # Create helpers (M3.5) — canonical paths used by bang + web edges
    # -------------------------------------------------------------------------

    async def _cleanup_orphan_puzzle(self, hunt, puzzle):
        """Best-effort removal of a puzzle's Google sheet + DB row after a failed
        create. Never raises (we are already handling a create failure)."""
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None:
            try:
                await gsheet_cog.delete_puzzle_spreadsheet(puzzle)
            except Exception:
                logger.exception("orphan cleanup: failed to delete sheet for %s", puzzle)
        try:
            if getattr(puzzle, "id", 0):
                PuzzleJsonDb.delete(puzzle.id)
        except Exception:
            logger.exception("orphan cleanup: failed to delete DB row for %s", puzzle)

    def _raise_on_channel_clash(self, guild, hunt, round_data, name, is_meta, category):
        """Raise ChannelNameClash if a new puzzle called *name* would share its
        channel name with a text channel already in *category* (None: no check)."""
        if category is None:
            return
        probe = PuzzleData(name=name, hunt_id=hunt.id)
        probe.is_target = bool(is_meta)
        if round_data is not None:
            probe.tags.append(round_data.id)
        want = self.desired_channel_name(
            guild, hunt, probe, group=round_data if is_meta else None)
        if text_channel_named(category, want) is not None:
            raise ChannelNameClash(want, free_suffixed_name(category, want))

    def channel_clash_for(self, guild, hunt, round_data, name) -> "ChannelNameClash | None":
        """The clash an ordinary puzzle called *name*, created in *round_data*
        (None: the hunt), would have with a channel already in its category, or
        None. A preview only (for a list's confirm message): it changes nothing,
        and says None when the category cannot be known without changing the
        layout. The create itself still decides."""
        owner, dao = ((round_data, TagGroupCategoryDb) if round_data is not None
                      else (hunt, HuntCategoryDb))
        try:
            self._raise_on_channel_clash(
                guild, hunt, round_data, name, False,
                category_layout.peek_unsolved_category(guild, owner, dao))
        except ChannelNameClash as clash:
            return clash
        return None

    @pushes_board(matching=True)
    @syncs_sheet_files()
    async def create_puzzle(self, guild, hunt, round_data, name, is_meta=False, notifier=None,
                            on_channel_clash="suffix", sheet_file=""):
        """Create a new puzzle: DB row + Google sheet + Discord channel.

        Mirrors the old cog path but calls *discord_channels* module functions
        directly (no cog delegation) and fires notification via the injected
        notifier.  Raises the underlying exception on failure so edges can
        decide tolerance.

        *on_channel_clash* — when the target category already has a text channel
        with this puzzle's channel name (Discord allows duplicates; we don't,
        because a puzzle must own its channel):
          "ask"    raise ChannelNameClash before any sheet/DB work (interactive
                   callers prompt, then retry with "suffix"). When the puzzle
                   fits an existing category this is also before any layout
                   change; only a create that must split/allocate first is
                   checked after that (the new layout is needed to know
                   which category it lands in);
          "suffix" use the next free ``-N`` name.
        A clash that only appears after the "ask" check (a race) is suffixed.
        """
        if on_channel_clash == "ask":
            # Ask BEFORE the overflow relief and category pick below, which can
            # extract a meta or allocate a category: a Cancel must not leave the
            # layout changed for a puzzle that was never made.
            self._raise_on_channel_clash(
                guild, hunt, round_data, name, is_meta,
                category_layout.peek_unsolved_category(
                    guild, *((round_data, TagGroupCategoryDb) if round_data is not None
                             else (hunt, HuntCategoryDb))))

        # Auto-extract a channel-home meta if this create would otherwise
        # overflow (Plan 4). Best-effort; a Case-A extraction flips
        # round_data.category_id so the picks below see a real category.
        await self._maybe_relieve_overflow(guild, hunt, round_data)

        # No round (an unassigned puzzle) → drop the channel in the hunt's own category
        # rather than at the guild root.
        if round_data is not None:
            # Round puzzles flow through the multi-category layout: this splits the
            # round and/or allocates an overflow category as needed, so a single
            # category never hits the 50 cap.
            category = await category_layout.pick_unsolved_category(
                guild, round_data, TagGroupCategoryDb,
            )
        else:
            # Unassigned puzzles flow through the same multi-category layout as
            # rounds, keyed to the hunt itself rather than a tag_group — so the
            # hunt's general category splits/allocates an overflow category as
            # needed instead of hard-blocking creation at the 50 cap.
            category = await category_layout.pick_unsolved_category(
                guild, hunt, HuntCategoryDb,
            )

        # Guild-wide ceiling still applies (overflow can't conjure channel slots).
        if len(guild.channels) >= MAX_CHANNELS_PER_GUILD:
            raise RuntimeError("guild_full")

        new_puzzle = PuzzleData(
            name=name,
            hunt_id=hunt.id,
            start_time=datetime.datetime.now(tz=pytz.UTC),
            status='unstarted',
        )
        if is_meta:
            new_puzzle.is_target = True
        new_puzzle.header_layout = self._header_layout_for(hunt)
        # Another team's hand-set URL beats the bot's guess (and applies even
        # when this hunt has no base URL of its own).
        shared_url = self._shared_url_for(hunt, name)
        if shared_url:
            new_puzzle.url = shared_url
        elif hunt.url:
            new_puzzle.url = urls.guess_puzzle_url(
                hunt.url, hunt.puzzle_prefix, hunt.url_sep, name)
        if round_data is not None:
            new_puzzle.tags.append(round_data.id)

        if on_channel_clash == "ask":
            want = self.desired_channel_name(
                guild, hunt, new_puzzle, group=round_data if is_meta else None)
            if text_channel_named(category, want) is not None:
                raise ChannelNameClash(want, free_suffixed_name(category, want))

        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None:
            # A files hunt's puzzle gets its own file (created inline, before the
            # channel, so a failure fails the create): no tab order to fit into.
            insert_idx = None
            shares_hunt_sheet = False
            group_file = getattr(round_data, "google_sheet_id", "") if round_data is not None else ""
            if sheet_file:
                # A new target asked into another group's spreadsheet
                # (create_tag_group's sheet_group): a tab there, with the
                # targets at the far left.
                new_puzzle.google_sheet_id = sheet_file
                new_puzzle.shared_file = True
                insert_idx = await self._group_file_target_index(gsheet_cog, hunt, sheet_file)
            elif isinstance(group_file, str) and group_file and not is_meta:
                # A puzzle made in a group that has a file is a tab there, in
                # every mode: before the solved puzzles' tabs.
                new_puzzle.google_sheet_id = group_file
                new_puzzle.shared_file = True
                insert_idx = await self._group_file_open_index(gsheet_cog, hunt, group_file)
            elif (not sheet_location.new_sheets_get_own_file(hunt)
                  or (shares_hunt_sheet := not is_meta
                      and sheet_location.ungrouped_share_hunt_sheet(hunt))):
                # A tab in the hunt's spreadsheet: every puzzle of a tabs hunt,
                # and in a groups hunt a puzzle with no group's file to go to,
                # when the hunt keeps those together.
                existing = PuzzleJsonDb.get_all_from_hunt(hunt.id)
                insert_idx = await gsheet_cog.compute_insert_index(
                    new_puzzle.is_target, existing,
                    spreadsheet_id=gsheet_cog.spreadsheet_of(new_puzzle))
            # The membership edge is written after the tab (below), but it is
            # already decided, so the Feeds line rides in tab generation.
            header_links = []
            if round_data is not None and not is_meta \
                    and default_edge_for_group(round_data) == "feeds":
                header_links = self._links_to_safe(
                    hunt, None, fed_group_ids=[round_data.id])
            # With no hunt the cog makes a tab (its tabs path), not a file.
            await gsheet_cog.create_puzzle_spreadsheet(
                new_puzzle, index=insert_idx, hunt=None if shares_hunt_sheet else hunt,
                **self._header_links_kw(header_links))

        PuzzleJsonDb.commit(new_puzzle)
        if sheet_location.in_group_file(new_puzzle):
            # Made in its group's file: it "doesn't move on its own" (rule 2).
            self._mark_sheet_moved(new_puzzle)

        # Persist the membership edge for the assigned group. A bare commit inserts
        # the tags row with the DB default ('feeds'), so without this every new puzzle
        # would feed its group regardless of type. A group's own target (is_meta) is a
        # member of its group but neither feeds nor informs it, so it carries a 'target'
        # self-edge. A feeder gets the type-matched edge: feeds a meta/runaround,
        # informs a capstone, 'none' for a bare group (no target to feed or inform).
        if round_data is not None:
            edge = "target" if is_meta else default_edge_for_group(round_data)
            PuzzleJsonDb.tag_puzzle_with_edge(new_puzzle.id, round_data.id, edge)
            new_puzzle.add_edge(round_data.id, edge)

        made_channel = None
        try:
            channel_name = self.desired_channel_name(
                guild, hunt, new_puzzle, group=round_data if is_meta else None)
            # Re-pick the target category NOW: the pick at the top of this
            # method ran before seconds-long sheet awaits, during which
            # concurrent creates can fill that category past the cap, or a
            # background consolidation can delete an overflow category
            # outright. The early pick stays as the fail-fast capacity
            # probe (no_category_space raises before any sheet/DB work);
            # this one is the authoritative placement.
            owner, owner_dao = (
                (round_data, TagGroupCategoryDb) if round_data is not None
                else (hunt, HuntCategoryDb))
            category = await category_layout.pick_unsolved_category(
                guild, owner, owner_dao)
            if text_channel_named(category, channel_name) is not None:
                channel_name = free_suffixed_name(category, channel_name)
            text_channel, created = await get_or_create_channel(
                guild=guild, category=category, channel_name=channel_name,
                channel_type="text",
            )
            if created:
                made_channel = text_channel
                if category is not None:
                    async with category_layout.layout_lock:
                        # With no solved line it is at the end already.
                        if solve_divider_position(category) is not False:
                            await category_layout.place_channel(
                                guild, category, text_channel, category_layout.ABOVE_LINE,
                                reason="create_puzzle")
                new_puzzle.channel_mention = text_channel.mention
                new_puzzle.channel_id = text_channel.id
                new_puzzle.channel_name = text_channel.name
                PuzzleJsonDb.commit(new_puzzle)
                # Notify (welcome) after channel + DB are committed.
                if notifier is not None:
                    await notifier.welcome(
                        guild, hunt,
                        tag_group=round_data,
                        puzzle=new_puzzle,
                        channel=text_channel,
                    )
        except Exception:
            # Channel create (or post-create work) failed after the sheet + DB row
            # were committed — clean up all three so we don't strand an orphan.
            await self._cleanup_orphan_puzzle(hunt, new_puzzle)
            if made_channel is not None:
                await self._safe_delete_channel(guild, made_channel.id)
            raise

        # Per-puzzle voice channel (best-effort; metas included). The flag reads
        # back from the DB as int 0/1, so test truthiness. Automatic voice never
        # takes the guild's last AUTO_VOICE_HEADROOM channel slots: those stay
        # for puzzle/round channels (an explicit !voice is not limited).
        if hunt.voice_per_puzzle and not new_puzzle.solved \
                and len(guild.channels) >= MAX_CHANNELS_PER_GUILD - AUTO_VOICE_HEADROOM:
            logger.warning("create_puzzle: guild %s is near its channel limit (%s); "
                           "no automatic voice channel for puzzle %s",
                           getattr(guild, "id", "?"), len(guild.channels), new_puzzle.id)
        elif hunt.voice_per_puzzle and not new_puzzle.solved:
            try:
                _, created = await voice.create_puzzle_voice(guild, hunt, new_puzzle)
                if created:
                    # The welcome was pinned before the voice channel existed.
                    await self.notifier.refresh_info(guild, hunt, new_puzzle)
            except Exception:
                logger.exception("create_puzzle: voice channel failed for %s", new_puzzle.id)

        # Refresh metas for every tag that was assigned.
        for tag in new_puzzle.tags:
            try:
                target_group = TagGroupJsonDb.get_by_attr(id=tag)
                if target_group is not None:
                    await self.refresh_target(hunt, target_group)
            except Exception:
                logger.exception("create_puzzle: sheet update failed for group %s", tag)
        return new_puzzle

    @pushes_board(matching=True)
    async def create_tag_group(self, guild, hunt, name, notifier=None,
                               meta_puzzle_name=None, round_type="Metapuzzle",
                               sheet_group=None):
        """Create a new metapuzzle/round: category clone + group row + general chat +
        optional meta puzzle. Every group made here has a chat
        (``new_round.chat_channel_id``). Raises RuntimeError("guild_full") before
        anything is created when the server cannot take all its channels.

        Returns (TagGroupData, PuzzleData) when ``meta_puzzle_name`` is not False,
        else (TagGroupData, None).  Raises RuntimeError("<code>") on recoverable
        problems; raises the underlying exception otherwise.
        ``meta_puzzle_name``: name for the meta puzzle. Defaults to group ``name``.
        Pass a string to override it.  Pass ``False`` to skip (no meta / Group).
        ``round_type`` lets callers specify group classification.
        ``sheet_group`` (a TagGroupData; user, 2026-12-25): the new target
        puzzle's sheet is a TAB in that group's spreadsheet, with the targets
        at its far left, and the new group shares that file. Default (None):
        the target gets a sheet of its own. Either way the new group keeps a
        Discord category of its own: sharing a sheet says nothing about
        categories. Raises RuntimeError("no_group_file") when that group has
        no spreadsheet and cannot have one, before anything is created.
        """
        mp_name = meta_puzzle_name if isinstance(meta_puzzle_name, str) else name
        create_meta = meta_puzzle_name is not False
        sheet_file = ""
        if sheet_group is not None and create_meta:
            shared = await self.ensure_group_file(hunt, sheet_group)
            if not shared["ok"]:
                raise RuntimeError("no_group_file")
            sheet_file = shared["file_id"]
        if TagGroupJsonDb.check_duplicates_in_hunt(name, hunt):
            raise RuntimeError("round_exists")
        if create_meta and PuzzleJsonDb.check_duplicates_in_hunt(mp_name, hunt.id):
            raise RuntimeError("puzzle_name_clash")
        if len(guild.categories) >= MAX_CATEGORIES:
            raise RuntimeError("no_category_space")
        # The category (Discord counts it as a channel, and so does
        # guild.channels), the chat, the target's channel and the solved divider.
        channels_needed = 2 + int(create_meta) + int(SOLVE_CATEGORY is False)
        if len(guild.channels) + channels_needed > MAX_CHANNELS_PER_GUILD:
            raise RuntimeError("guild_full")

        new_category_name = clean_category_name(name)
        existing_category = discord.utils.get(guild.categories, name=new_category_name)
        if existing_category:
            new_category_name = new_category_name + " — " + clean_category_name(hunt.name)
            existing_category = discord.utils.get(guild.categories, name=new_category_name)
        if existing_category:
            raise RuntimeError("category_exists")

        ref_category = discord.utils.get(guild.categories, id=hunt.category_id)
        if ref_category is None:
            raise RuntimeError("no_template_category")

        new_category = None
        group_text_channel = None
        divider = None
        new_round = None
        puzzle = None
        is_group = round_type == "Group"
        try:
            # Every group clones the hunt's template category and gets a general
            # chat and the solved divider, the chat made first so it sits on top.
            new_category = await ref_category.clone(name=new_category_name)
            await new_category.edit(position=ref_category.position + 1)

            # Store the cloned category so puzzles assigned to the group land under
            # it (category_layout resolves category_id against guild.categories;
            # the cog resolves groups via the channel's parent category — see
            # Puzzles.cog_before_invoke).
            parent_id = new_category.id
            new_round = TagGroupData(
                name=name, hunt_id=hunt.id,
                category_id=parent_id,
                type=round_type,
                # Minted before the first commit — see the note at the sibling
                # site. Both branches below needed a code anyway; hoisting it
                # into the constructor means the row is never inserted without
                # one, which is what the UNIQUE index of 042 requires.
                group_code=TagGroupJsonDb.generate_uid('group_code', 6, name),
            )
            # Initial commit so the row has an id (rollback safety).
            TagGroupJsonDb.commit(new_round)
            group_link.fill_from_teams(hunt, new_round)

            group_text_channel = await group_chat.make(guild, new_round, new_category)
            if SOLVE_CATEGORY is False:
                # Below everything: the just-made chat may not be in the
                # category cache yet, so go at least one past its own position.
                divider_position = max(group_text_channel.position + 1,
                                       bottom_position(new_category))
                divider, _ = await get_or_create_channel(
                    guild=guild, category=new_category, channel_name=SOLVE_DIVIDER,
                    channel_type="text", position=divider_position,
                )

            if is_group:
                # Its own spreadsheet, in a groups hunt (user, 2026-12-25).
                # Best-effort: a group with no file is still a group, and
                # `!collect_sheets` makes the file later.
                await self._group_formed_without_target(hunt, new_round)
                # Group: no meta puzzle — but post a welcome.
                if notifier is not None:
                    await notifier.welcome(
                        guild, hunt, tag_group=new_round,
                        puzzle=None, channel=group_text_channel,
                    )
                return new_round, None

            # Create the meta puzzle for this round (skip for Metaless variants).
            # group_code is already set (minted at construction), so the welcome
            # still fires with a real code.
            if create_meta:
                puzzle = await self.create_puzzle(
                    guild, hunt, new_round, mp_name, is_meta=True, notifier=notifier,
                    sheet_file=sheet_file,
                )
                new_round.target_puzzle_id = puzzle.id

            TagGroupJsonDb.commit(new_round)
            if new_round.target_puzzle_id and sheet_file:
                # Asked for by name, so in any mode: the new group shares the
                # file its target was made in.
                await self.ensure_group_file(hunt, new_round)
            elif new_round.target_puzzle_id:
                await self._group_gained_target(hunt, new_round)
            # Last, so it can name the target and link the group's file.
            if notifier is not None:
                await notifier.welcome(
                    guild, hunt, tag_group=new_round,
                    puzzle=None, channel=group_text_channel,
                )

            return new_round, puzzle
        except Exception:
            # Roll back so partial create leaves neither a meta-less round row
            # nor an orphan category.
            if new_round is not None and getattr(new_round, "id", 0):
                try:
                    TagGroupJsonDb.delete(new_round.id)
                except Exception:
                    logger.exception("create_round: rollback of round row failed")
            if puzzle is not None:
                await self._cleanup_orphan_puzzle(hunt, puzzle)
            if new_category is not None:
                # The chat and divider by hand too: Discord may not have shown
                # them in the category yet.
                channels = list(new_category.channels)
                listed = {ch.id for ch in channels}
                channels += [ch for ch in (group_text_channel, divider)
                             if ch is not None and ch.id not in listed]
                for ch in channels:
                    try:
                        await ch.delete(reason="create_round rollback")
                    except Exception:
                        logger.exception("create_round: rollback of channel %s failed", ch.id)
                try:
                    await new_category.delete(reason="create_round rollback")
                except Exception:
                    logger.exception("create_round: rollback of orphan category failed")
            raise

    def _sole_informs_target(self, puzzle):
        """The puzzle id this puzzle solely informs (an 'informs' edge to a group
        with a target), or None if it informs zero or several targets."""
        targets = []
        for gid in list(puzzle.tags):
            if not puzzle.has_edge(gid, "informs"):
                continue
            group = TagGroupJsonDb.get_by_attr(id=gid)
            if group is not None and group.target_puzzle_id:
                targets.append(group.target_puzzle_id)
        return targets[0] if len(targets) == 1 else None

    @pushes_board()
    async def log_clues(self, hunt, puzzle, notes: list, media_id=None,
                        source_sheet_id=None) -> list:
        """Insert one evidence_item per note. Returns list of EvidenceData.

        `puzzle` may be None: evidence can belong to the hunt rather than to any
        one puzzle (e.g. something found in the hunt's alt text). With no source
        there is no informs edge to follow, so such items are created untargeted
        for manual routing via the Evidence panel.

        `source_sheet_id` names a hunt-level working sheet as the provenance. Like
        a sourceless item it creates no informs edge -- an edge joins two puzzles,
        and a working sheet is not one.

        If the source puzzle informs exactly one target, each clue is auto-routed
        to that informed target (target_puzzle_id) so it surfaces in the target's
        roll-up contribution table. Zero or several informs targets -> left
        untargeted for manual routing via the Evidence panel.
        """
        target_id = self._sole_informs_target(puzzle) if puzzle is not None else None
        if target_id is not None:
            # Before any write: a refused auto-route must not leave clues behind.
            code = evidence_target_refusal(
                puzzle, PuzzleJsonDb.get_by_attr(id=target_id))
            if code is not None:
                raise RuntimeError(code)
        items = []
        for note in notes:
            item = EvidenceJsonDb.log(hunt.id, puzzle.id if puzzle else None, note,
                                      media_id=media_id,
                                      source_sheet_id=source_sheet_id)
            if target_id is not None:
                item = EvidenceJsonDb.set_target(item.id, target_id) or item
            items.append(item)
        return items

    def _tab_claimed_by_puzzle(self, page_id) -> bool:
        """True when a puzzle's own tab, or any additional sheet, occupies this page.

        Two indexed lookups rather than a scan -- this runs only on the
        duplicate-name branch, so it is off the hot path entirely.
        """
        if PuzzleJsonDb.get_by_attr(google_page_id=str(page_id)):
            return True
        return bool(SheetsJsonDb.get_by_page_id(page_id))

    async def _ensure_bot_tab(self, hunt, gsheet_cog, tab_name) -> int:
        """Create `tab_name` on the hunt spreadsheet, tolerating one that exists.

        Returns the page id to treat as ours. A tab that no puzzle and no
        additional sheet claims is a leftover from an earlier run and is adopted;
        anything else keeps its contents and we take a uniquified name instead
        (D5).

        Adopting by name alone is never safe. ensure_evidence_table opens with a
        full-tab _values_clear and runs exactly on this path, so a stolen tab is
        a wiped tab; ensure_matching_tab is milder but still writes the bot
        header over A1 and reconciles rows into a live solving grid.
        """
        try:
            return await gsheet_cog.create_blank_tab(hunt.google_sheet_id, tab_name)
        except Exception:
            page_id = await gsheet_cog.get_page_id_by_name(tab_name)
            if page_id is None:
                # Nothing carries the name, so this was not a duplicate-name
                # rejection -- a quota trip or a dead token. Let it surface.
                raise

        if not self._tab_claimed_by_puzzle(page_id):
            return page_id

        unique = await gsheet_cog.get_unique_tab_name(tab_name, hunt.google_sheet_id)
        return await gsheet_cog.create_blank_tab(hunt.google_sheet_id, unique)

    async def refresh_evidence(self, hunt):
        """Render the Evidence sheet tab as a native Table (mirrors the Meta
        Matching tab). Lazily creates the tab + Table, pins the tab just after Meta
        Matching, and reconciles rows keyed on the hidden evidence id.
        """
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            return

        # Serialize per hunt PER TAB, exactly as refresh_matching_tab does and for
        # the same reason (M22) -- reconcile_table's read-then-write means two
        # concurrent evidence refreshes lose one another's appended rows. The
        # ("evidence", hunt.id) key is deliberately distinct from the matching
        # one: different tabs, no shared rows, no reason to queue behind it.
        async with rollup_lock(("evidence", hunt.id)):
            # The caller's object may predate a refresh that made the tab (this
            # one may have queued behind it on the lock): trust the DB for the
            # two ids, as refresh_matching_tab does. Stale NULLs would send this
            # run through ensure_evidence_table, which clears the whole tab.
            fresh = HuntJsonDb.get_by_attr(id=hunt.id)
            if fresh is not None:
                hunt.evidence_sheet_page_id = fresh.evidence_sheet_page_id
                hunt.evidence_table_id = fresh.evidence_table_id

            # Lazy-create the tab + native Table. ensure_evidence_table pins the tab to
            # index 1 (after Meta Matching), writes the header and wraps it in a
            # Table, and returns the table id to persist on the hunt.
            dirty = False
            if hunt.evidence_sheet_page_id is None:
                hunt.evidence_sheet_page_id = await self._ensure_bot_tab(
                    hunt, gsheet_cog, "Evidence")
                dirty = True

            if hunt.evidence_table_id is None:
                table_id = await gsheet_cog.ensure_evidence_table(hunt.evidence_sheet_page_id)
                hunt.evidence_table_id = table_id
                dirty = True

            if dirty:
                # The two ids only: a whole-row commit of this (possibly stale)
                # object would blank the Matching tab's ids (M3).
                HuntJsonDb.set_evidence_ids(
                    hunt.id, hunt.evidence_sheet_page_id, hunt.evidence_table_id)

            # Reconcile the native Table against the full desired set. The hidden id
            # column (col A) is the reconcile key — evidence item ids are unique, unlike
            # the Source Puzzle name. Columns: id, Source Puzzle, Note, Target Puzzle,
            # Logged At.
            items = EvidenceJsonDb.get_all(hunt.id)
            puzzle_ids = ({i.source_puzzle_id for i in items if i.source_puzzle_id}
                          | {i.target_puzzle_id for i in items if i.target_puzzle_id})
            names = resolve_puzzle_names(puzzle_ids)
            sheet_names = resolve_sheet_names(
                getattr(i, "source_sheet_id", None) for i in items)
            region_names = resolve_region_names(
                getattr(i, "source_region_id", None) for i in items)
            rows = [
                [
                    i.id,
                    # A null source is evidence belonging to the hunt rather than to
                    # a puzzle; the old fallback rendered it as "Puzzle None". A
                    # hunt-level working sheet names itself.
                    (names.get(i.source_puzzle_id, f"Puzzle {i.source_puzzle_id}")
                     if i.source_puzzle_id
                     else (evidence_source_label(i, sheet_names, region_names) or "—")),
                    evidence_cell_content(i),
                    names.get(i.target_puzzle_id, "") if i.target_puzzle_id else "",
                    str(i.created_at)[:16] if i.created_at else "",
                ]
                for i in items
            ]
            await gsheet_cog.reconcile_table(
                page_id=hunt.evidence_sheet_page_id,
                desired_rows=rows,
                data_col_count=5,
                table_name=EVIDENCE_TABLE_NAME,
                # A Table a solver renamed is renamed back, not skipped for good.
                adopt=gsheet_cog.EVIDENCE_ADOPT,
            )

    async def refresh_evidence_safe(self, hunt):
        """Fire-and-forget wrapper for refresh_evidence. Never raises and logs
        any failure (with hunt id) to discord.log. Use this for every
        asyncio.create_task(...) trigger of refresh_evidence."""
        try:
            await self.refresh_evidence(hunt)
        except Exception:
            logger.exception(
                "background refresh_evidence failed for hunt %s",
                getattr(hunt, "id", "?"),
            )

    async def refresh_informs_targets(self, hunt, puzzle):
        """Re-render the roll-up for each target this puzzle informs, so a newly
        logged clue's information surfaces in the target's contribution table.
        Best-effort: a sheet error on one target is logged, not raised."""
        for gid in list(puzzle.tags):
            if not puzzle.has_edge(gid, "informs"):
                continue
            group = TagGroupJsonDb.get_by_attr(id=gid)
            if group is None or not group.target_puzzle_id:
                continue
            try:
                await self.refresh_target(hunt, group)
            except Exception:
                logger.exception("refresh_informs_targets: failed for group %s", gid)

    # --- header up-links (the Feeds line in row 3 of a puzzle's own tab) -------
    # Every helper here is best-effort: the user's action is already committed,
    # and a stale Feeds line must never fail it. A failure is logged.

    @staticmethod
    def _links_to(hunt, targets) -> list[Link]:
        return [Link(t.name, puzzle_location(hunt, t).url) for t in targets]

    def _header_links(self, hunt, puzzle) -> list[Link]:
        """The Feeds line links for `puzzle`; [] if they can't be worked out."""
        try:
            return self._links_to(hunt, feeds_targets(puzzle))
        except Exception:  # noqa: BLE001
            logger.exception("header links: could not compute targets for puzzle %s",
                             getattr(puzzle, "id", "?"))
            return []

    def _links_to_safe(self, hunt, targets, fed_group_ids=None) -> list[Link]:
        """Links to `targets`, or to the targets of `fed_group_ids` (for a puzzle
        whose edges aren't written yet); [] on any failure."""
        try:
            if targets is None:
                targets = _feeds_targets_from(fed_group_ids or [])
            return self._links_to(hunt, targets)
        except Exception:  # noqa: BLE001
            logger.exception("header links: could not compute links")
            return []

    @staticmethod
    def _header_links_kw(links) -> dict:
        """Pass header_links to a tab (re)stamp only when there are some: a
        freshly stamped header's links cell is already empty."""
        return {"header_links": links} if links else {}

    @staticmethod
    def _feeds_target_ids(puzzle):
        """Target ids of `puzzle`'s Feeds line, or None if unknown (refresh then)."""
        try:
            return [t.id for t in feeds_targets(puzzle)]
        except Exception:  # noqa: BLE001
            return None

    def _feeders_of(self, target) -> list[PuzzleData]:
        """Puzzles whose Feeds line links to `target`: its group's feeds members
        (not itself) and, for a minimeta, its minis. [] on any lookup failure."""
        try:
            feeders = []
            group = TagGroupJsonDb.get_by_attr(target_puzzle_id=target.id)
            if group is not None:
                feeders = [p for p in PuzzleJsonDb.get_all_from_tag_group(group.id)
                           if p.id != target.id and p.has_edge(group.id, "feeds")]
            feeders += list(PuzzleJsonDb.get_minis(target.id))
            return feeders
        except Exception:  # noqa: BLE001
            logger.exception("header links: could not collect feeders of puzzle %s",
                             getattr(target, "id", "?"))
            return []

    async def _refresh_links_to_moved(self, hunt, puzzle, moved_from):
        """Solve/unsolve moves a puzzle's tab to the other spreadsheet under a
        new page id; the Feeds line of every puzzle that links to it (its
        group's feeds members, its minis) must follow. `moved_from` is the
        puzzle's (google_page_id, on_solved_sheet) from before the move: nothing
        is written when the tab did not move (a files hunt's own file, a failed
        move)."""
        if (puzzle.google_page_id, puzzle.on_solved_sheet) == moved_from:
            return
        if self._gsheet_cog(hunt) is None:
            return
        feeders = self._feeders_of(puzzle)
        if feeders:
            await self.refresh_header_links(hunt, feeders)

    @staticmethod
    def _reloaded(puzzles) -> list[PuzzleData]:
        """Fresh copies of `puzzles` (their edges may have changed since load);
        deleted ones drop out."""
        fresh = []
        for p in puzzles:
            again = PuzzleJsonDb.get_by_attr(id=p.id)
            if again is not None:
                fresh.append(again)
        return fresh

    async def refresh_header_links(self, hunt, puzzles, *, reload=False):
        """Rewrite the Feeds line on each puzzle's own tab, one write per
        spreadsheet (live + solved at most). `reload` re-reads the puzzles first,
        for callers holding copies from before an edge change. Never raises.
        Returns the names of puzzles whose Feeds line the cog reported as not
        written (reconcile lists them); a failure before the write returns []."""
        try:
            gsheet_cog = self._gsheet_cog(hunt)
            if gsheet_cog is None or hunt is None:
                return []
            if reload:
                puzzles = self._reloaded(puzzles)
            tabs = []
            names: dict[str, str] = {}
            layouts: dict[tuple[str, str], str] = {}
            seen = set()
            for p in puzzles:
                if p is None or not p.google_page_id or p.id in seen:
                    continue
                seen.add(p.id)
                names[str(p.google_page_id)] = p.name
                loc = puzzle_location(hunt, p)
                tabs.append((loc,
                             gsheet_cog._header_shift(p, p.google_page_id),
                             self._header_links(hunt, p)))
                if p.header_layout == HEADER_COMPACT:
                    layouts[(loc.spreadsheet_id, str(loc.page_id))] = HEADER_COMPACT
            if not tabs:
                return []
            failed = await gsheet_cog.write_header_links(
                tabs, **({"layouts": layouts} if layouts else {}))
            return [names.get(str(page), str(page)) for page in failed or []]
        except Exception:  # noqa: BLE001
            logger.exception("refresh_header_links: failed for hunt %s",
                             getattr(hunt, "id", "?"))
            return []

    @staticmethod
    def _effective_evidence_source_id(source_puzzle_id):
        """The puzzle that evidence from source_puzzle_id tags and renders under:
        the source itself, or, for a mini, its parent (user, 2026-12-12). None
        when the source is a mini whose parent cannot be loaded. A source that
        cannot be loaded is returned as it is, so the caller behaves as it
        always has for a missing source. Read before the lock is taken: which
        puzzle to lock depends on it, and a mini's parent does not change."""
        source = PuzzleJsonDb.get_by_attr(id=source_puzzle_id)
        if source is None or not source.mini_of:
            return source_puzzle_id
        parent = PuzzleJsonDb.get_by_attr(id=source.mini_of)
        return parent.id if parent is not None else None

    async def link_informs_for_evidence(self, hunt, source_puzzle_id, target_puzzle_id):
        """Auto-add an 'informs' edge from the source puzzle to the group whose target
        is target_puzzle_id, so routed evidence renders. Never evicts feeds. Best-effort.

        An informs edge joins two puzzles, so a sourceless (hunt-level) evidence
        item -- source_puzzle_id is None -- has no edge to create; the falsy
        check below already covers that case, along with a missing target.

        Holds the source puzzle's lock for the whole body (M5). This method is the
        documented exception to PuzzleService being lock-free: it is only ever
        launched as a bare create_task from the web layer, so no caller already holds
        that lock. asyncio.Lock is not reentrant -- if a future caller acquires the
        lock before calling this, it deadlocks permanently.

        Evidence from a mini acts as its parent's (user, 2026-12-12): the parent
        takes the tag (and its lock is the one held), never the mini. A mini's
        clue assigned to its own parent takes no tag: a puzzle does not inform
        itself (that clue renders as a row named after the mini instead).
        """
        if not (source_puzzle_id and target_puzzle_id):
            return
        source_id = self._effective_evidence_source_id(source_puzzle_id)
        if source_id is None or (source_id != source_puzzle_id
                                 and source_id == target_puzzle_id):
            return      # a mini whose parent is gone, or a mini's clue on its parent
        async with puzzle_lock(source_id):
            group = TagGroupJsonDb.get_by_attr(target_puzzle_id=target_puzzle_id)
            source = PuzzleJsonDb.get_by_attr(id=source_id)
            if group is None or source is None or source.mini_of:
                return
            if not source.has_edge(group.id, "informs"):
                await self.tag_with_edge(source, group, "informs")

    async def unlink_informs_for_evidence(self, hunt, source_puzzle_id, target_puzzle_id):
        """Remove the 'informs' edge once the source has no remaining evidence
        routed to that target. Edges aren't tagged with who created them, so
        this also removes an edge a human added manually to the same pair.

        Same reasoning as link_informs_for_evidence: a sourceless evidence item
        (source_puzzle_id is None) never had an edge to begin with, and the
        falsy check below already returns early for it.

        Holds the source puzzle's lock for the whole body (M5). This method is the
        documented exception to PuzzleService being lock-free: it is only ever
        launched as a bare create_task from the web layer, so no caller already holds
        that lock. asyncio.Lock is not reentrant -- if a future caller acquires the
        lock before calling this, it deadlocks permanently.

        As in link_informs_for_evidence, a mini's evidence acts as its parent's:
        the parent's tag goes only once no evidence assigned to that target
        remains from the parent itself or from any of its minis.
        """
        if not (source_puzzle_id and target_puzzle_id):
            return
        source_id = self._effective_evidence_source_id(source_puzzle_id)
        if source_id is None or (source_id != source_puzzle_id
                                 and source_id == target_puzzle_id):
            return      # a mini whose parent is gone, or a mini's clue on its parent
        async with puzzle_lock(source_id):
            group = TagGroupJsonDb.get_by_attr(target_puzzle_id=target_puzzle_id)
            source = PuzzleJsonDb.get_by_attr(id=source_id)
            if group is None or source is None:
                return
            await self._unlink_informs_unlocked(hunt, source, group, target_puzzle_id)

    async def _unlink_informs_unlocked(self, hunt, source, group, target_puzzle_id) -> bool:
        """The lock-free body of unlink_informs_for_evidence: *source* (a
        non-mini) loses its 'informs' tag onto *group* unless a clue from it or
        any of its minis is still assigned to *target_puzzle_id*. Takes no lock:
        delete_puzzle runs under the parent's lock when called for a mini.
        Returns whether the tag was removed (untag_from redrew the group; it may
        raise SheetRefreshError after the removal)."""
        counted = [source.id] + [c.id for c in PuzzleJsonDb.get_minis(source.id)]
        if any(EvidenceJsonDb.get_all(hunt.id, source_puzzle_id=sid,
                                      target_puzzle_id=target_puzzle_id)
               for sid in counted):
            return False
        if not source.has_edge(group.id, "informs"):
            return False
        await self.untag_from(source, group, edge="informs")
        return True

    async def link_informs_for_evidence_safe(self, hunt, source_puzzle_id, target_puzzle_id):
        """Fire-and-forget wrapper for link_informs_for_evidence. Never raises
        and logs any failure (with hunt id) to discord.log. Use this for every
        asyncio.create_task(...) trigger of link_informs_for_evidence."""
        try:
            await self.link_informs_for_evidence(hunt, source_puzzle_id, target_puzzle_id)
        except Exception:
            logger.exception(
                "background link_informs_for_evidence failed for hunt %s",
                getattr(hunt, "id", "?"),
            )

    async def unlink_informs_for_evidence_safe(self, hunt, source_puzzle_id, target_puzzle_id):
        """Fire-and-forget wrapper for unlink_informs_for_evidence. Never raises
        and logs any failure (with hunt id) to discord.log. Use this for every
        asyncio.create_task(...) trigger of unlink_informs_for_evidence."""
        try:
            await self.unlink_informs_for_evidence(hunt, source_puzzle_id, target_puzzle_id)
        except Exception:
            logger.exception(
                "background unlink_informs_for_evidence failed for hunt %s",
                getattr(hunt, "id", "?"),
            )

    async def refresh_target_for_puzzle(self, hunt, target_puzzle_id):
        """Re-render the roll-up whose target is the given puzzle (best-effort).
        Used after evidence is manually routed to a target."""
        if not target_puzzle_id:
            return
        group = TagGroupJsonDb.get_by_attr(target_puzzle_id=target_puzzle_id)
        if group is None:
            return
        try:
            await self.refresh_target(hunt, group)
        except Exception:
            logger.exception("refresh_target_for_puzzle: failed for puzzle %s", target_puzzle_id)

    OLD_UNASSIGNED_TITLE = "Unassigned Feeders (old)"
    UNASSIGNED_TITLE = "Unassigned Feeders"
    MATCHING_TITLE = "Meta Matching"
    # A tab set aside by the Meta Matching repair: "<title> (old)", "(old 2)", ...
    OLD_TAB_SUFFIX = re.compile(r" \(old(?: (\d+))?\)$")
    OLD_MATCHING_TITLE = re.compile(r"^Meta Matching \(old(?: (\d+))?\)$")

    async def _cutover_read_old_notes(self, gsheet_cog, old_page_id, *,
                                      cols="A:E", parse=matching.old_tab_notes):
        """Step 1: the notes on the old tab, or None if the read failed (the
        cut-over then stays pending and retries on the next refresh).

        By default the old Unassigned Feeders layout: {puzzle_id: note} from
        A:E. The Meta Matching repair passes cols="A:H" and
        parse=matching.matching_tab_notes to read a set-aside Meta Matching tab.
        """
        try:
            ss = gsheet_cog.get_spreadsheet_id()
            title = await gsheet_cog.get_page_name_by_id(old_page_id, ss)
            if title is None:
                return parse(None)
            safe = title.replace("'", "''")
            resp = await gsheet_cog._values_get(ss, f"'{safe}'!{cols}")
            return parse(resp.get("values"))
        except Exception:
            logger.exception("matching cut-over: could not read the old tab's notes")
            return None

    async def _cutover_rename_old_tab(self, gsheet_cog, old_page_id):
        """Final step: retitle the old tab so nobody mistakes it for the live one.
        It is also the marker that the cut-over is done, so it goes LAST."""
        try:
            await gsheet_cog.batch_update({"requests": [
                gsheet_cog._sheet_props_request(old_page_id, "title", self.OLD_UNASSIGNED_TITLE)]})
        except Exception:
            logger.exception("matching cut-over: could not rename the old tab")

    async def _cutover_write_notes(self, gsheet_cog, hunt, notes, *,
                                   table_name=MATCHING_FEEDERS_TABLE_NAME, notes_col=5,
                                   first_rows=matching.first_row_by_puzzle) -> bool:
        """Copy each note to the Notes cell of its puzzle's first Feeders row,
        where that cell is still empty. Notes is column F (*notes_col*), or one
        to the right on a tab with the "Target of" column: the Table's own
        header row says which (matching.notes_index). The cut-over retries until the old tab's
        rename lands, so the copy may already be there, or a solver may have
        typed over it since; neither is overwritten (M7).
        The Meta Matching repair also passes the Metas Table, its Notes column
        (H, notes_col=7) and matching.first_row_by_meta, keyed by group id.
        Returns False on failure (the cut-over then retries on the next refresh)."""
        if not notes:
            return True
        try:
            ss = gsheet_cog.get_spreadsheet_id()
            sheets = (await gsheet_cog.sheet_list(ss))["sheets"]
            sheet = next(sh for sh in sheets
                         if sh["properties"]["sheetId"] == hunt.matching_sheet_page_id)
            table = select_table(sheet.get("tables"), table_name)
            if table is None:
                return False
            rng = table["range"]
            start, end = rng.get("startRowIndex", 0), rng["endRowIndex"]
            safe = sheet["properties"]["title"].replace("'", "''")
            last_col = chr(ord("A") + notes_col + 1)
            resp = await gsheet_cog._values_get(ss, f"'{safe}'!A{start + 1}:{last_col}{end}")
            values = resp.get("values", [])
            notes_col = matching.notes_index(values[0] if values else [], notes_col)
            keys = [row[0] if row else "" for row in values]
            first = first_rows(keys)

            def notes_cell_empty(i):
                return len(values[i]) <= notes_col or not str(values[i][notes_col]).strip()
            requests = [{"updateCells": {
                "range": {"sheetId": hunt.matching_sheet_page_id,
                          "startRowIndex": start + first[pid], "endRowIndex": start + first[pid] + 1,
                          "startColumnIndex": notes_col, "endColumnIndex": notes_col + 1},
                "rows": [{"values": [{"userEnteredValue": {"stringValue": note}}]}],
                "fields": "userEnteredValue",
            }} for pid, note in sorted(notes.items())
                if pid in first and notes_cell_empty(first[pid])]
            if requests:
                await gsheet_cog.batch_update({"requests": requests})
            return True
        except Exception:
            logger.exception("matching cut-over: could not copy the old notes")
            return False

    async def _heal_matching_table_names(self, gsheet_cog, hunt, snapshot) -> dict[str, str]:
        """Find the tab's two Tables by name, else by their stored ids.

        Tables are looked up by name everywhere else, so a Table a solver
        renamed would be skipped for good. Found by id instead, it is renamed
        back, and `snapshot` is updated in place so both reconciles see it.
        Returns {table name: what is wrong} for each Table it could not put
        right: one deleted from the tab (no Table carries its name or id), or a
        rename back that failed.
        """
        tab = next((sh for sh in snapshot
                    if sh.get("properties", {}).get("sheetId") == hunt.matching_sheet_page_id),
                   None)
        tables = (tab or {}).get("tables") or []
        problems: dict[str, str] = {}
        for name, stored_id in ((MATCHING_FEEDERS_TABLE_NAME, hunt.matching_feeders_table_id),
                                (MATCHING_METAS_TABLE_NAME, hunt.matching_metas_table_id)):
            if select_table(tables, name) is not None:
                continue
            # Sheets gives table ids as strings; the hunt row stores them as ints.
            found = next((t for t in tables if str(t.get("tableId")) == str(stored_id)), None)
            if found is None:
                problems[name] = f"the {name} table is missing from the tab"
                continue
            try:
                await gsheet_cog.batch_update({"requests": [{"updateTable": {
                    "table": {"tableId": found["tableId"], "name": name},
                    "fields": "name"}}]})
            except Exception:
                logger.exception("refresh_matching_tab: could not rename table %r back to %r",
                                 found.get("name"), name)
                problems[name] = (f"the {name} table was renamed to "
                                  f"\"{found.get('name')}\" and could not be renamed back")
                continue
            found["name"] = name
        return problems

    @staticmethod
    def _matching_tables_gone(hunt, snapshot) -> list[str]:
        """Names of the tab's Tables that no Table carries by name or by stored id."""
        tab = next((sh for sh in snapshot
                    if sh.get("properties", {}).get("sheetId") == hunt.matching_sheet_page_id),
                   None)
        tables = (tab or {}).get("tables") or []
        return [name for name, stored_id in (
                    (MATCHING_FEEDERS_TABLE_NAME, hunt.matching_feeders_table_id),
                    (MATCHING_METAS_TABLE_NAME, hunt.matching_metas_table_id))
                if select_table(tables, name) is None
                and not any(str(t.get("tableId")) == str(stored_id) for t in tables)]

    def _free_old_title(self, title, snapshot) -> str:
        """"<title> (old)", or "(old 2)", "(old 3)"... when that is taken."""
        taken = {sh.get("properties", {}).get("title") for sh in snapshot}
        candidate, n = f"{title} (old)", 1
        while candidate in taken:
            n += 1
            candidate = f"{title} (old {n})"
        return candidate

    async def _set_aside_matching_tab(self, gsheet_cog, hunt, snapshot):
        """Repair steps 1-2 for a tab with a Table really gone: read its notes,
        retitle it "<title> (old)", then clear the stored ids so the refresh
        builds a fresh tab. The cut-over route, with the rename FIRST, since the
        fresh tab needs the title. Its Tables give up the bot's names in the same
        batch, since the fresh tab needs those too.

        Returns ((old title, notes), None) once the ids are cleared, or
        (None, problem) when nothing was changed. A tab already titled "(old)"
        is one a previous run renamed before failing to clear the ids: it is
        not renamed again. A failure to clear the ids raises.
        """
        page_id = hunt.matching_sheet_page_id
        tab = next(sh for sh in snapshot
                   if sh.get("properties", {}).get("sheetId") == page_id)
        title = tab["properties"].get("title", self.MATCHING_TITLE)
        notes = await self._cutover_read_old_notes(
            gsheet_cog, page_id, cols="A:H", parse=matching.matching_tab_notes)
        if notes is None:
            return None, ("its notes could not be read, so the tab was left as it is; "
                          "run `!rebuild_matching` again")
        old_title = title
        # The set-aside tab's Tables give up the bot's names in the same batch
        # as the tab rename: Table names are unique across the whole
        # spreadsheet, so the fresh tab's addTable would clash with them.
        renames = self._free_matching_table_names(snapshot, {page_id})
        requests = [req for req, _t, _name in renames]
        if not self.OLD_TAB_SUFFIX.search(title):
            old_title = self._free_old_title(title, snapshot)
            requests.append(gsheet_cog._sheet_props_request(page_id, "title", old_title))
        if requests:
            try:
                await gsheet_cog.batch_update({"requests": requests})
            except Exception:
                logger.exception("matching repair: could not set %r aside as %r",
                                 title, old_title)
                what = (f"the tab could not be renamed to \"{old_title}\"" if old_title != title
                        else "its tables could not be renamed")
                return None, (f"{what}, so it was left as it is; "
                              "run `!rebuild_matching` again")
            self._apply_table_renames(renames)
        HuntJsonDb.set_matching_ids(hunt.id, None, None, None)
        hunt.matching_sheet_page_id = None
        hunt.matching_metas_table_id = None
        hunt.matching_feeders_table_id = None
        return (old_title, notes), None

    @staticmethod
    def _free_matching_table_names(snapshot, page_ids):
        """[(updateTable request, table, new name)] that rename every Table on
        `page_ids` carrying a bot Matching Table name to a free one:
        "MatchingMetasOld", then "MatchingMetasOld2", ... Free means no Table
        anywhere in the spreadsheet (`snapshot`) has it, since Sheets requires
        Table names to be unique across the whole spreadsheet and answers a
        clashing addTable with a 500. The snapshot is left alone; pass the
        result to _apply_table_renames once the batch has gone through."""
        taken = {t.get("name") for sh in snapshot for t in (sh.get("tables") or [])}
        out = []
        for sh in snapshot:
            if sh.get("properties", {}).get("sheetId") not in page_ids:
                continue
            for t in sh.get("tables") or []:
                if t.get("name") not in (MATCHING_METAS_TABLE_NAME, MATCHING_FEEDERS_TABLE_NAME):
                    continue
                base = f"{t['name']}Old"
                candidate, n = base, 1
                while candidate in taken:
                    n += 1
                    candidate = f"{base}{n}"
                taken.add(candidate)
                out.append(({"updateTable": {
                    "table": {"tableId": t["tableId"], "name": candidate},
                    "fields": "name"}}, t, candidate))
        return out

    @staticmethod
    def _apply_table_renames(renames):
        """Record renames that Sheets accepted in the snapshot they came from."""
        for _req, table, name in renames:
            table["name"] = name

    def _newest_old_matching_tab(self, snapshot):
        """(page id, title) of the most recent "Meta Matching (old N)" tab, or None."""
        best = None
        for sh in snapshot:
            props = sh.get("properties", {})
            m = self.OLD_MATCHING_TITLE.match(props.get("title", ""))
            if m:
                n = int(m.group(1) or 1)
                if best is None or n > best[0]:
                    best = (n, props.get("sheetId"), props["title"])
        return None if best is None else (best[1], best[2])

    async def refresh_matching_tab(self, hunt, *, rewrite_header_rows: bool = False,
                                   repair_missing_tables: bool = False,
                                   repairs: list[str] | None = None) -> list[str]:
        """Reconcile the Meta Matching tab: Feeders table, then Metas table.

        Returns one line per Table that could not be updated (deleted from the
        tab, or renamed and not renamed back); empty when both were. Sheets
        errors still raise.

        Creates the tab and both Tables lazily; the page id is stored
        only together with the table ids. If the tab already holds Tables named
        MatchingMetas/MatchingFeeders (a creation batch whose ids were lost), their
        ids are adopted instead of re-adding them.

        Cut-over from the old tab is pending while the hunt has an old
        Unassigned Feeders page that is still titled "Unassigned Feeders". Order:
        read old notes, create/adopt the new tab, reconcile Feeders, copy notes,
        rename the old tab LAST. A failure before the rename leaves the old title in
        place, so the next refresh retries the whole cut-over.

        repair_missing_tables (the explicit rebuilds only: !rebuild_matching and
        the reconcile apply): a Table that is really gone (neither its name nor
        its stored id is on the tab) is repaired through the same route. The tab
        is renamed "<title> (old)" and kept, the ids are cleared, a fresh tab is
        built, and the notes are carried across with the cut-over's writer. A
        run that fails after the rename leaves no live tab and an "(old)" one;
        the next explicit rebuild carries the notes from the newest "(old)"
        tab into the tab it builds. A sentence per repair is appended to
        `repairs`. The background refresh never passes it: it only reports.
        Table names are unique across the whole spreadsheet, so the set-aside
        tab's Tables are renamed ("MatchingMetasOld", ...) with the tab; an
        explicit rebuild also renames any an older run left on an "(old)" tab
        before it adds the fresh Tables (else Sheets answers the addTable with
        a 500), and adopts an empty "Meta Matching" tab such a run left behind.
        """
        from bot.core import matching

        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            return []

        # Serialize per hunt for this tab (reconcile_table is read-then-write).
        # Keyed ("matching", hunt.id), distinct from the evidence tab's lock.
        # Deadlock-safe: every caller is lock-free and nothing inside takes
        # another lock.
        async with rollup_lock(("matching", hunt.id)):
            # The caller's object may be stale (an awaited command, or a background
            # run that created the tab meanwhile): trust the DB for the three ids.
            fresh = HuntJsonDb.get_by_attr(id=hunt.id)
            if fresh is not None:
                hunt.matching_sheet_page_id = fresh.matching_sheet_page_id
                hunt.matching_metas_table_id = fresh.matching_metas_table_id
                hunt.matching_feeders_table_id = fresh.matching_feeders_table_id

            ss = gsheet_cog.get_spreadsheet_id()
            old_page_id = getattr(hunt, "unassigned_sheet_page_id", None)
            snapshot = (await gsheet_cog.sheet_list(ss))["sheets"]
            # A tab deleted by hand (e.g. to rebuild a broken one) is made again.
            if hunt.matching_sheet_page_id is not None and not any(
                    sh.get("properties", {}).get("sheetId") == hunt.matching_sheet_page_id
                    for sh in snapshot):
                hunt.matching_sheet_page_id = None
                hunt.matching_metas_table_id = None
                hunt.matching_feeders_table_id = None
            needs_create = (hunt.matching_metas_table_id is None
                            or hunt.matching_feeders_table_id is None)
            problems: dict[str, str] = {}
            if not needs_create:
                problems = await self._heal_matching_table_names(gsheet_cog, hunt, snapshot)

            # (old title, notes, names of the Tables that were gone) to carry
            # into the tab this run builds.
            carry = None
            if repair_missing_tables and not needs_create:
                gone = self._matching_tables_gone(hunt, snapshot)
                if gone:
                    aside, problem = await self._set_aside_matching_tab(
                        gsheet_cog, hunt, snapshot)
                    if aside is None:
                        missing = problems.get(
                            gone[0], f"the {gone[0]} table is missing from the tab")
                        problems[gone[0]] = f"{missing}, and {problem}"
                    else:
                        carry = (*aside, gone)
                        needs_create = True
                        problems = {}
            elif repair_missing_tables and needs_create and not any(
                    sh.get("properties", {}).get("title") == self.MATCHING_TITLE
                    and (select_table(sh.get("tables"), MATCHING_METAS_TABLE_NAME)
                         or select_table(sh.get("tables"), MATCHING_FEEDERS_TABLE_NAME))
                    for sh in snapshot):
                # An earlier repair renamed the tab and failed before the new
                # one had its Tables (no "Meta Matching" tab, or one with
                # neither Table, which is adopted below): carry the notes from
                # the newest "(old)" tab.
                old = self._newest_old_matching_tab(snapshot)
                if old is not None:
                    read = await self._cutover_read_old_notes(
                        gsheet_cog, old[0], cols="A:H", parse=matching.matching_tab_notes)
                    if read is not None:
                        carry = (old[1], read, None)

            cutover = False
            notes: dict[int, str] = {}
            if old_page_id:
                old_sheet = next((sh for sh in snapshot
                                  if sh.get("properties", {}).get("sheetId") == old_page_id), None)
                cutover = (old_sheet is not None
                           and old_sheet["properties"].get("title") == self.UNASSIGNED_TITLE)
            if cutover:
                read = await self._cutover_read_old_notes(gsheet_cog, old_page_id)
                if read is None:
                    cutover = False  # still pending: retried on the next refresh
                else:
                    notes = read

            if needs_create:
                page_id = hunt.matching_sheet_page_id
                if page_id is None:
                    page_id = await self._ensure_bot_tab(hunt, gsheet_cog, self.MATCHING_TITLE)
                adopted = None
                tab = next((sh for sh in snapshot
                            if sh.get("properties", {}).get("sheetId") == page_id), None)
                if tab is not None:
                    metas_t = select_table(tab.get("tables"), MATCHING_METAS_TABLE_NAME)
                    feeders_t = select_table(tab.get("tables"), MATCHING_FEEDERS_TABLE_NAME)
                    if metas_t is not None and feeders_t is not None:
                        adopted = (metas_t["tableId"], feeders_t["tableId"])
                if adopted is not None:
                    # Tables already there means a creation whose ids were lost,
                    # maybe because its rows 1-2 write failed after the Tables
                    # were made. No later refresh comes this way once the ids
                    # are saved, so write the rows now (idempotent), before them.
                    await gsheet_cog.write_matching_header_rows(page_id)
                    metas_id, feeders_id = adopted
                else:
                    if repair_missing_tables:
                        # A set-aside tab whose Tables still carry the bot's
                        # names (a repair from before they were renamed with
                        # the tab) would make the addTables below clash.
                        renames = self._free_matching_table_names(snapshot, {
                            sh.get("properties", {}).get("sheetId") for sh in snapshot
                            if self.OLD_MATCHING_TITLE.match(
                                sh.get("properties", {}).get("title", ""))})
                        if renames:
                            await gsheet_cog.batch_update(
                                {"requests": [req for req, _t, _name in renames]})
                            self._apply_table_renames(renames)
                    metas_id, feeders_id = await gsheet_cog.ensure_matching_tab(page_id)
                hunt.matching_sheet_page_id = page_id
                hunt.matching_metas_table_id = metas_id
                hunt.matching_feeders_table_id = feeders_id
                # The three ids only: a whole-row commit of this object, loaded
                # before the Sheets calls above, would blank the Evidence tab's
                # ids or revert a rename saved meanwhile (M3).
                HuntJsonDb.set_matching_ids(hunt.id, page_id, metas_id, feeders_id)
            elif rewrite_header_rows:
                # !rebuild_matching: repair rows 1-2 of an existing tab (a row 1
                # broken by an older build, or edited by hand).
                await gsheet_cog.write_matching_header_rows(hunt.matching_sheet_page_id)

            groups = TagGroupJsonDb.get_all(hunt_id=hunt.id)
            puzzles = PuzzleJsonDb.get_all_from_hunt(hunt.id)
            link_for = self._sheet_link_for(hunt)

            # Ordinary refreshes leave unchanged rows alone (M5); !rebuild_matching
            # rewrites every row, the way back from anything the skip cannot see
            # (a link edited by hand, a cell restyled).
            # One snapshot, taken after the tab exists: changing the lower
            # table never moves the upper one, so it stays valid for both.
            if needs_create:
                snapshot = (await gsheet_cog.sheet_list(ss))["sheets"]

            def feeders_layout(header):
                # A tab made with the "Target of" column gets it filled; an
                # older tab keeps its five bot columns (user, 2026-12-11).
                if not matching.feeders_has_target_of(header):
                    return None
                return matching.feeders_rows(groups, puzzles, link_for, target_of=True), 6

            if not await gsheet_cog.reconcile_table(
                    page_id=hunt.matching_sheet_page_id,
                    desired_rows=matching.feeders_rows(groups, puzzles, link_for),
                    data_col_count=5, numeric_cols=(3,),
                    table_name=MATCHING_FEEDERS_TABLE_NAME,
                    whole_rows=True, sheet_snapshot=snapshot,
                    skip_unchanged=not rewrite_header_rows,
                    rows_for_header=feeders_layout):
                problems.setdefault(MATCHING_FEEDERS_TABLE_NAME,
                                    f"the {MATCHING_FEEDERS_TABLE_NAME} table was not found, "
                                    "so it was not updated")
            if cutover and await self._cutover_write_notes(gsheet_cog, hunt, notes):
                await self._cutover_rename_old_tab(gsheet_cog, old_page_id)
            carried = carry is None or await self._cutover_write_notes(
                gsheet_cog, hunt, carry[1]["feeders"])
            if not await gsheet_cog.reconcile_table(
                    page_id=hunt.matching_sheet_page_id,
                    desired_rows=matching.metas_rows(groups, puzzles, link_for),
                    data_col_count=7, numeric_cols=(3, 4, 6),
                    table_name=MATCHING_METAS_TABLE_NAME,
                    whole_rows=True, sheet_snapshot=snapshot,
                    skip_unchanged=not rewrite_header_rows):
                problems.setdefault(MATCHING_METAS_TABLE_NAME,
                                    f"the {MATCHING_METAS_TABLE_NAME} table was not found, "
                                    "so it was not updated")
            if carry is not None:
                carried = await self._cutover_write_notes(
                    gsheet_cog, hunt, carry[1]["metas"], table_name=MATCHING_METAS_TABLE_NAME,
                    notes_col=7, first_rows=matching.first_row_by_meta) and carried
                self._report_matching_repair(carry, carried, problems, repairs)
            return [problems[name] for name in
                    (MATCHING_FEEDERS_TABLE_NAME, MATCHING_METAS_TABLE_NAME, "notes")
                    if name in problems]

    @staticmethod
    def _report_matching_repair(carry, carried, problems, repairs):
        """Say what the repair did (into `repairs`) and whether the notes made it."""
        old_title, _notes, gone = carry
        if gone:
            what = " and ".join(gone)
            tables = "table was" if len(gone) == 1 else "tables were"
            line = (f"The {what} {tables} missing, so I rebuilt the Meta Matching tab "
                    f"and kept the old one as `{old_title}`")
        else:
            line = f"Rebuilt the Meta Matching tab from the set-aside `{old_title}`"
        if carried:
            line += "; notes were carried over."
        else:
            line += "."
            problems.setdefault("notes", f"the notes could not be carried over; they are "
                                         f"still on `{old_title}`")
        if repairs is not None:
            repairs.append(line)

    # Seconds to wait before a queued re-run, so triggers arriving one by one
    # (the panel's queue sends one op at a time) join it instead of starting
    # back-to-back refreshes on the shared Sheets quota (M5).
    MATCHING_RERUN_DELAY = 3.0

    async def refresh_matching_tab_safe(self, hunt):
        """Fire-and-forget, coalesced wrapper for the background reconcile.

        Never raises; failures are logged (with hunt id) to discord.log. While a
        refresh runs for a hunt, further requests only set a "queued" flag, so a
        burst collapses into at most one trailing re-run (which reloads the hunt,
        as the caller's object may be stale). The re-run waits
        MATCHING_RERUN_DELAY first, and requests in that wait join it too.
        Scheduled by @refreshes_matching (directly or via
        @pushes_board(matching=...)) on the seams that change the tab; the
        awaited !rebuild path calls refresh_matching_tab directly so it can
        report to the channel.
        """
        st = self._matching_refresh.setdefault(hunt.id, {"running": False, "queued": False})
        if st["running"]:
            st["queued"] = True
            return
        st["running"] = True
        try:
            while True:
                st["queued"] = False
                try:
                    fresh = HuntJsonDb.get_by_attr(id=hunt.id) or hunt
                except Exception:
                    logger.exception("could not reload hunt %s", hunt.id)
                    fresh = hunt
                await self._settle_group_file_names(fresh)
                try:
                    problems = await self.refresh_matching_tab(fresh)
                    if problems:
                        logger.error("background refresh_matching_tab for hunt %s: %s",
                                     hunt.id, "; ".join(problems))
                except Exception:
                    logger.exception("background refresh_matching_tab failed for hunt %s", hunt.id)
                if not st["queued"]:
                    break
                await asyncio.sleep(self.MATCHING_RERUN_DELAY)
        finally:
            st["running"] = False

    # -- A puzzle's given-answers matching tab (stage 3) -----------------------

    GIVEN_MATCHING_NAME = "Matching"
    # A Table named for the given tab's pattern; group 1 is its page id.
    # A "_<digits>" suffix (what Sheets appends on a name clash) is accepted.
    _GIVEN_TABLE_NAME = re.compile(r"^(GivenMinis|GivenAnswers) (\d+)(?:_\d+)?$")
    # Where a matching tab's old rows would be (below rows 1-2's formulas), read
    # only when its Tables are gone: a tab with values there is not re-prepared.
    _GIVEN_LEFTOVER_RANGE = "A4:H60"

    @staticmethod
    def _wants_given_matching(puzzle) -> bool:
        """Whether *puzzle* may need its matching tab refreshed: it holds given
        answers, or has the matching extra. In memory only (a loaded puzzle has
        both hydrated), so a trigger costs no query."""
        given = getattr(puzzle, "given_answers", None)
        return (isinstance(given, list) and bool(given)) or PuzzleService._has_matching_extra(puzzle)

    @staticmethod
    def _has_matching_extra(puzzle) -> bool:
        """Whether *puzzle*'s loaded extras include its matching tab."""
        sheets = getattr(puzzle, "additional_sheets", None)
        return isinstance(sheets, list) and any(
            isinstance(s, AdditionalSheetData) and s.given_matching for s in sheets)

    async def refresh_given_matching_tab(self, hunt, parent, *,
                                         rewrite_header_rows: bool = False) -> list[str]:
        """Reconcile *parent*'s own matching tab (its given answers against its
        minis): the GivenAnswers Table, then the GivenMinis one.

        Returns one line per Table that could not be updated; Sheets errors
        raise. Nothing for a mini, nor for a puzzle with no given answers and no
        matching extra (no Sheets call). Made lazily beside the puzzle's own tab
        and recorded as an extra sheet flagged given_matching; a tab deleted by
        hand is made again and its row updated. The given answers going does
        not remove the tab: its lower Table empties.

        Holds rollup_lock(("given_matching", id)) throughout and, while making
        the tab, the puzzle's lock (so the files-mode tab poller, which holds it,
        never sees the tab before its row): callers must not hold the puzzle's
        lock (bot/core/locks.py). When it made a tab (its extra row new or
        changed), it then pushes the board and refreshes the puzzle's pin, after
        both locks are released, best effort.
        """
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            return []
        announce: list = []
        try:
            return await self._refresh_given_matching_locked(
                hunt, parent, gsheet_cog, rewrite_header_rows, announce)
        finally:
            # A tab made and recorded is shown even when a later step raised.
            if announce:
                await self._announce_given_matching_tab(hunt, announce[0])

    async def _announce_given_matching_tab(self, hunt, parent_id):
        """A matching tab was made: its extra shows in the pin's "Extra sheets"
        and the drawer's Sheets list, so push the board and refresh the pin.
        Takes no lock; a failure of either is logged, never raised."""
        try:
            await self.notifier.board_changed(hunt)
        except Exception:
            logger.exception("matching tab of puzzle %s: board push failed", parent_id)
        try:
            puzzle = PuzzleJsonDb.get_by_attr(id=parent_id)
            guild = voice._guild_for_hunt(self.bot, hunt) if puzzle is not None else None
            if guild is not None:
                await self.notifier.refresh_info(guild, hunt, puzzle)
        except Exception:
            logger.exception("matching tab of puzzle %s: pin refresh failed", parent_id)

    async def _refresh_given_matching_locked(self, hunt, parent, gsheet_cog,
                                             rewrite_header_rows, announce) -> list[str]:
        """refresh_given_matching_tab's body, under its rollup lock; appends the
        puzzle's id to *announce* when it made the tab."""
        async with rollup_lock(("given_matching", parent.id)):
            fresh = PuzzleJsonDb.get_by_attr(id=parent.id)
            if fresh is None or fresh.mini_of is not None:
                return []
            parent = fresh
            given = parent.given_answers or []
            minis = self.get_minis(parent.id)
            groups_by_mini = TagGroupJsonDb.get_given_groups(parent.id)
            # The minis' own Tables are done whatever became of the matching tab
            # (lost Tables, a failed make, a Sheets error): one must not stop the
            # other. The tab's error, if any, is raised once the minis are done.
            error = None
            try:
                out = await self._refresh_given_tab(
                    hunt, parent, gsheet_cog, given, minis, groups_by_mini,
                    rewrite_header_rows, announce)
            except Exception as e:  # noqa: BLE001 - re-raised below
                error, out = e, []
            out += await self._refresh_given_mini_tables(
                hunt, gsheet_cog, minis, groups_by_mini, given,
                skip_unchanged=not rewrite_header_rows)
            if error is not None:
                raise error
            return out

    async def _refresh_given_tab(self, hunt, parent, gsheet_cog, given, minis, groups_by_mini,
                                 rewrite_header_rows, announce) -> list[str]:
        """The matching tab itself (its two Tables), under the rollup lock. No
        Sheets call for a puzzle with no given answers and no matching extra."""
        extra = SheetsJsonDb.get_given_matching(parent.id)
        if not given and extra is None:
            return []
        spreadsheet = gsheet_cog.spreadsheet_of(extra if extra is not None else parent)
        sheets = (await gsheet_cog.sheet_list(spreadsheet))["sheets"]
        page = (int(extra.google_page_id)
                if extra is not None and extra.google_page_id else None)
        tab = self._tab_by_page(sheets, page)
        prepared = False
        if tab is None:
            made = await self._make_given_matching_tab(gsheet_cog, parent)
            if made is None:
                return []
            page, spreadsheet, prepared = made
            if prepared:
                announce.append(parent.id)
            sheets = (await gsheet_cog.sheet_list(spreadsheet))["sheets"]
            tab = self._tab_by_page(sheets, page)
        assert page is not None
        upper, lower = given_minis_table_name(page), given_answers_table_name(page)
        problems: dict[str, str] = {}
        if tab is not None and not prepared:
            tables = tab.get("tables") or []
            if not tables:
                # Neither Table, and no Table of anyone's. Prepared again only
                # when nothing is left where the rows were: a solver who
                # deleted the Tables or made them ranges keeps their cells.
                if not await self._given_tab_is_empty(gsheet_cog, tab, spreadsheet):
                    return [matching.GIVEN_TAB_LOST_TABLES]
                await self._prepare_given_matching_tab(gsheet_cog, page, spreadsheet)
                prepared = True
                sheets = (await gsheet_cog.sheet_list(spreadsheet))["sheets"]
            else:
                problems = await self._heal_given_table_names(
                    gsheet_cog, page, tables, spreadsheet)
        if rewrite_header_rows and not prepared:
            await gsheet_cog.write_matching_header_rows(
                page, spreadsheet, layout=matching.GIVEN_LAYOUT)

        for name, rows, width, numeric in (
                (lower, matching.given_answers_rows(given, minis, groups_by_mini), 4, (2,)),
                (upper, matching.given_minis_rows(minis, groups_by_mini, given,
                                                  self._sheet_link_for(hunt)), 6, (3, 5))):
            if name in problems:
                continue
            if not await gsheet_cog.reconcile_table(
                    page_id=page, desired_rows=rows, data_col_count=width,
                    numeric_cols=numeric, table_name=name, whole_rows=True,
                    sheet_snapshot=sheets, spreadsheet_id=spreadsheet,
                    skip_unchanged=not rewrite_header_rows):
                problems[name] = matching.given_table_problem(name)
        return [problems[name] for name in (lower, upper) if name in problems]

    async def _refresh_given_mini_tables(self, hunt, gsheet_cog, minis, groups_by_mini, given,
                                         *, skip_unchanged=True) -> list[str]:
        """Each mini's own Table of the given answers placed on it (stage 5),
        under refresh_given_matching_tab's rollup lock.

        A mini is made ready the first time its parent has given answers: its
        tab is laid out as a target's with the Table added (ensure_given_table),
        then given_ready is saved at once, before any row is written, so a tab
        whose header has moved is never left with the flag unset by a later
        failure; then the Feeds line the layout cleared is written back. A ready
        mini is reconciled whether or not any given answers are left, so its
        Table empties and stays.

        Making a mini ready moves its tab's header, so it is done under the
        MINI's lock, and decided again under it: the mini's own header writers
        (solve, unsolve, rename) hold that lock and read the flag
        (GoogleSheets._header_shift). Callers therefore hold no mini's lock
        (bot/core/locks.py). A Feeds rewrite started from another puzzle takes
        no lock and may, in that moment, land at the old column; the write-back
        here is last, so the line itself ends right. One mini's failure is
        logged and reported as a line; the others are still done."""
        problems = []
        for mini in minis:
            if not mini.google_page_id or not (mini.given_ready or given):
                continue
            rows = matching.given_mini_rows(given, groups_by_mini.get(mini.id))
            try:
                if not mini.given_ready:
                    async with puzzle_lock(mini.id):
                        fresh = PuzzleJsonDb.get_by_attr(id=mini.id)
                        if fresh is None or not fresh.google_page_id:
                            continue
                        mini = fresh
                        if not mini.given_ready:
                            await gsheet_cog.ensure_given_table(mini)
                            mini.given_ready = True
                            PuzzleJsonDb.mark_given_ready(mini.id)
                            await self.refresh_header_links(hunt, [mini])   # never raises
                if not await gsheet_cog.render_given_table(
                        mini, rows, skip_unchanged=skip_unchanged):
                    problems.append(f"The table on {mini.name}'s own tab was not found, "
                                    "so it wasn't updated.")
            except Exception:
                logger.exception("given answers: the table on mini %s's tab failed", mini.id)
                problems.append(f"The table on {mini.name}'s own tab could not be updated. "
                                "Try the rebuild again.")
        return problems

    @staticmethod
    def _tab_by_page(sheets, page):
        if page is None:
            return None
        return next((sh for sh in sheets
                     if sh.get("properties", {}).get("sheetId") == page), None)

    async def _given_tab_is_empty(self, gsheet_cog, tab, spreadsheet) -> bool:
        """Whether *tab* holds no value below its rows 1-2 (one values read)."""
        safe = tab["properties"]["title"].replace("'", "''")
        resp = await gsheet_cog._values_get(spreadsheet,
                                            f"'{safe}'!{self._GIVEN_LEFTOVER_RANGE}")
        return not any(str(v).strip() for row in (resp or {}).get("values") or [] for v in row)

    async def _prepare_given_matching_tab(self, gsheet_cog, page, spreadsheet):
        await gsheet_cog.ensure_matching_tab(
            page, spreadsheet, layout=matching.GIVEN_LAYOUT,
            upper_name=given_minis_table_name(page), lower_name=given_answers_table_name(page))

    async def _make_given_matching_tab(self, gsheet_cog, parent):
        """Make the matching tab beside *parent*'s own and record it: the
        existing extra's row updated (its tab was deleted by hand), a solver-tab
        row the poller made for the new page taken over, else a new row. The row
        is committed only once the tab is prepared; a failed preparation deletes
        the blank tab (best effort) and raises.

        Under the puzzle's lock, and decided again under it: a solve or unsolve
        (which holds it) may have moved the tab and not yet saved its new page
        when the caller looked. Returns (page id, spreadsheet, True) for a tab
        made, (page id, spreadsheet, False) when the extra's tab is there after
        all, or None when the puzzle went meanwhile.

        One sheet-list read under the lock serves the re-check and the new tab's
        index and title (a second only when the extra's spreadsheet is not the
        puzzle's), so other commands on the puzzle wait as little as may be."""
        async with puzzle_lock(parent.id):
            current = PuzzleJsonDb.get_by_attr(id=parent.id)
            if current is None:
                return None
            spreadsheet = gsheet_cog.spreadsheet_of(current)
            sheets = None
            extra = SheetsJsonDb.get_given_matching(current.id)
            if extra is not None and extra.google_page_id:
                where = gsheet_cog.spreadsheet_of(extra)
                found = (await gsheet_cog.sheet_list(where))["sheets"]
                if self._tab_by_page(found, int(extra.google_page_id)) is not None:
                    return int(extra.google_page_id), where, False
                if where == spreadsheet:
                    sheets = found
            if sheets is None:
                sheets = (await gsheet_cog.sheet_list(spreadsheet))["sheets"]
            index = gsheet_cog._sheet_index_of(current.name, sheets)
            title = gsheet_cog._unique_name(
                gsheet_cog._extra_tab_title(self.GIVEN_MATCHING_NAME, current.name),
                [s["properties"]["title"] for s in sheets])
            page = await gsheet_cog.create_blank_tab(spreadsheet, title, index + 1)
            try:
                await self._prepare_given_matching_tab(gsheet_cog, page, spreadsheet)
            except Exception:
                try:
                    await gsheet_cog.delete_sheet(page, spreadsheet)
                except Exception:
                    logger.exception("matching tab of puzzle %s: could not delete the "
                                     "unprepared tab %s", current.id, page)
                raise
            # Defensive: the poller holds this lock too, so it should never have
            # registered the new tab as a solver's; if it did, that row becomes ours.
            after = PuzzleJsonDb.get_by_attr(id=current.id) or current
            taken = next((s for s in after.additional_sheets or []
                          if s.solver_tab and str(s.google_page_id) == str(page)), None)
            if taken is not None and extra is not None and extra.id != taken.id:
                SheetsJsonDb.delete(extra.id)
            sheet = taken or extra or AdditionalSheetData(puzzle_id=current.id)
            sheet.puzzle_name = self.GIVEN_MATCHING_NAME
            sheet.google_page_id = str(page)
            sheet.google_sheet_id = current.google_sheet_id or ""
            sheet.on_solved_sheet = current.on_solved_sheet
            sheet.tab_title = title
            sheet.solver_tab = False
            sheet.given_matching = True
            try:
                SheetsJsonDb.commit(sheet)
            except Exception:
                # As a failed preparation: no tab without its row.
                try:
                    await gsheet_cog.delete_sheet(page, spreadsheet)
                except Exception:
                    logger.exception("matching tab of puzzle %s: could not delete the "
                                     "unrecorded tab %s", current.id, page)
                raise
            return page, spreadsheet, True

    async def _heal_given_table_names(self, gsheet_cog, page, tables, spreadsheet) -> dict:
        """For each of the tab's two Tables not found by its page's name: a Table
        of the same kind named for another page (a move whose rename was missed)
        is renamed, in place in *tables* too; otherwise {name: problem line}."""
        problems: dict[str, str] = {}
        requests, fixes = [], []
        for name in (given_answers_table_name(page), given_minis_table_name(page)):
            if select_table(tables, name) is not None:
                continue
            kind = name.split(" ")[0]
            stray = next((t for t in tables
                          if (m := self._GIVEN_TABLE_NAME.match(t.get("name") or ""))
                          and m.group(1) == kind and m.group(2) != str(page)), None)
            if stray is None:
                problems[name] = matching.given_table_problem(name)
                continue
            requests.append({"updateTable": {"table": {"tableId": stray["tableId"], "name": name},
                                             "fields": "name"}})
            fixes.append((stray, name))
        if requests:
            await gsheet_cog.batch_update({"requests": requests}, spreadsheet)
            for stray, name in fixes:
                stray["name"] = name
        return problems

    async def refresh_given_matching_safe(self, hunt, parent_id: int) -> None:
        """Fire-and-forget, coalesced wrapper for refresh_given_matching_tab, per
        puzzle, shaped like refresh_matching_tab_safe: never raises (failures
        are logged with hunt and puzzle ids); while a run is going, requests only
        set "queued", so a burst is one run plus at most one trailing re-run
        after MATCHING_RERUN_DELAY. Each run reloads the puzzle (gone: stop)."""
        st = self._given_matching_refresh.setdefault(
            parent_id, {"running": False, "queued": False})
        if st["running"]:
            st["queued"] = True
            return
        st["running"] = True
        try:
            while True:
                st["queued"] = False
                parent = PuzzleJsonDb.get_by_attr(id=parent_id)
                if parent is None:
                    break
                # The caller's hunt may be stale (a solved spreadsheet made since).
                hunt = HuntJsonDb.get_by_attr(id=hunt.id) or hunt
                try:
                    problems = await self.refresh_given_matching_tab(hunt, parent)
                    if problems:
                        logger.error("background refresh_given_matching_tab for hunt %s, "
                                     "puzzle %s: %s", hunt.id, parent_id, "; ".join(problems))
                except Exception:
                    logger.exception("background refresh_given_matching_tab failed for hunt %s, "
                                     "puzzle %s", hunt.id, parent_id)
                if not st["queued"]:
                    break
                await asyncio.sleep(self.MATCHING_RERUN_DELAY)
        except Exception:
            logger.exception("background refresh_given_matching_tab failed for hunt %s, "
                             "puzzle %s", getattr(hunt, "id", None), parent_id)
        finally:
            st["running"] = False
            if not st["queued"] and self._given_matching_refresh.get(parent_id) is st:
                del self._given_matching_refresh[parent_id]

    def schedule_given_matching(self, hunt, parent_id: "int | None") -> None:
        """Start refresh_given_matching_safe for *parent_id* in the background.
        Nothing for None, nor without a running event loop; never raises, never
        awaits."""
        if parent_id is None or hunt is None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        try:
            task = loop.create_task(self.refresh_given_matching_safe(hunt, parent_id))
        except Exception:
            logger.exception("could not schedule the matching tab of puzzle %s", parent_id)
            return
        self._given_matching_tasks.add(task)
        task.add_done_callback(self._given_matching_tasks.discard)

    # -- Hunt create / delete ------------------------------------------

    def _gating_overwrites(self, guild, team_role):
        """Overwrite dict that gates a category to ``team_role``: @everyone hidden,
        the team role visible, and the bot always visible (so denying @everyone can
        never lock the bot out of channels it manages)."""
        return {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            team_role: discord.PermissionOverwrite(view_channel=True),
            guild.me: discord.PermissionOverwrite(view_channel=True),
        }

    async def _resolve_gating_role(self, guild, role_name, actor, confirm_existing_role):
        """Resolve the role to gate a hunt with, enforcing two invariants:
        never gate a zero-member role, and confirm reuse of an existing role.

        Returns the ``discord.Role`` to gate with, or ``None`` when no role was
        requested. Raises ``RuntimeError("existing_role_confirm")`` when the name
        matches an existing role and it hasn't been confirmed, or
        ``RuntimeError("role_not_applied")`` when a requested role can't be made
        visible (no actor, or the actor couldn't be added and the role is empty).
        """
        if not role_name:
            return None
        if actor is None:
            raise RuntimeError("role_not_applied")

        role = discord.utils.get(guild.roles, name=role_name)
        if role is not None and not confirm_existing_role:
            raise RuntimeError("existing_role_confirm")

        created = False
        if role is None:
            role = await guild.create_role(
                name=role_name, colour=discord.Colour.random(),
                mentionable=True, reason="bot-role",
            )
            created = True

        seeded = actor in role.members
        if not seeded:
            try:
                await actor.add_roles(role, reason="hunt-gating")
                seeded = True
            except discord.HTTPException:
                logger.warning("could not add %s to gating role %r", actor, role_name)
                seeded = False

        if not seeded and not role.members:
            # The role would have zero members -> an invisible hunt. Don't gate.
            if created:
                try:
                    await role.delete(reason="rollback: gating role left empty")
                except discord.HTTPException:
                    logger.warning("could not delete empty rollback role %r", role_name)
            raise RuntimeError("role_not_applied")

        return role

    @staticmethod
    def _join_would_grant_admin(guild, hunt, role) -> bool:
        """Whether gating ``hunt`` to ``role`` would make solvers admins: on a
        team-server hunt the lobby's Join gives the team role to the whole roster."""
        if not hunt.roster_role_id:
            return False
        return (role.permissions.administrator
                or role.id in role_gate.tier_role_ids(guild, ADMIN_ROLES))

    def gating_role_choices(self, guild, hunt):
        """The roles ``hunt`` can be moved to, highest first: everything but
        @everyone, roles an integration manages, and an admin role the lobby's
        Join would hand out."""
        return sorted((r for r in guild.roles if not r.is_default() and not r.managed
                       and not self._join_would_grant_admin(guild, hunt, r)),
                      key=lambda r: r.position, reverse=True)

    @pushes_board()
    async def regate_hunt(self, guild, hunt, *, role_id: int, actor=None):
        """Move a hunt, gated or not, to the EXISTING role ``role_id``; never
        creates one. Its current role may be named again, to repair channels
        that were left behind. ``actor`` (an admin on the team's side) is added to it;
        with None (root helping from outside the team) nobody is. Nobody is
        copied from the old role. Returns the names of the categories and channels
        that could not be updated; the roles moved away from are remembered until
        a change reaches every channel, so picking the role again finishes the job.
        Raises RuntimeError("hunt_archived" / "role_not_found" /
        "role_not_allowed" / "role_is_admin" / "role_empty")."""
        if hunt.archived:
            raise RuntimeError("hunt_archived")
        role = guild.get_role(role_id)
        if role is None:
            raise RuntimeError("role_not_found")
        if role.is_default() or role.managed:
            raise RuntimeError("role_not_allowed")
        if self._join_would_grant_admin(guild, hunt, role):
            raise RuntimeError("role_is_admin")

        added = False
        if actor is not None and actor not in role.members:
            try:
                await actor.add_roles(role, reason="hunt-gating")
                added = True
            except discord.HTTPException:
                logger.warning("could not add %s to gating role %r", actor, role.name)
        # A role nobody (or only bots) holds would make the hunt invisible.
        if not added and not any(not m.bot for m in role.members):
            raise RuntimeError("role_empty")

        leaving = {int(i) for i in (hunt.leaving_role_ids or "").split(",") if i}
        leaving = (leaving | {hunt.role_id or 0}) - {role.id, 0}
        old_roles = [r for r in map(guild.get_role, sorted(leaving)) if r is not None]
        remembered = ",".join(str(r.id) for r in old_roles) or None
        # Saved before Discord is touched: a restart partway must not lose them.
        if remembered != hunt.leaving_role_ids:
            HuntJsonDb.set_leaving_role_ids(hunt.id, remembered)
            hunt.leaving_role_ids = remembered
        hunt.role_id = role.id
        HuntJsonDb.commit(hunt)
        drive_sharing.schedule_sync_hunt_shares(self.bot, hunt, guild=guild)
        failed = await self._apply_gating_overwrites(guild, hunt, role, old_roles)
        if remembered and not failed:
            HuntJsonDb.clear_leaving_role_ids(hunt.id, role.id, remembered)
            hunt.leaving_role_ids = None
        return failed

    async def _apply_gating_overwrites(self, guild, hunt, role, old_roles=()):
        """Gate every category the hunt owns (overflow and voice ones included)
        to ``role``, and every channel in them. Discord does not reliably carry a
        category edit down to its channels, so each is written itself:

        - one that matched its category takes the category's new permissions;
        - any other keeps what it has, loses ``old_roles``, and is shut to
          @everyone and open to ``role`` and the bot.

        Returns the names of the categories and channels that could not be
        updated."""
        overwrites = self._gating_overwrites(guild, role)
        failed = []

        async def write(target, wanted):
            try:
                await target.edit(overwrites=wanted)
            except discord.HTTPException:
                logger.warning("gating overwrite failed for %s", target.name)
                failed.append(target.name)

        for category in self._hunt_categories(guild, hunt):
            before = dict(category.overwrites)
            # Read before the category is edited, while "matches" means synced.
            channels = [(c, dict(c.overwrites)) for c in category.channels]
            await write(category, overwrites)
            for channel, held in channels:
                if held == before:
                    await write(channel, overwrites)
                    continue
                wanted = {target: ow for target, ow in held.items() if target not in old_roles}
                for target, gate in overwrites.items():
                    merged = discord.PermissionOverwrite.from_pair(
                        *wanted.get(target, discord.PermissionOverwrite()).pair())
                    merged.update(view_channel=gate.view_channel)
                    wanted[target] = merged
                await write(channel, wanted)
        return failed

    @pushes_board()
    async def set_hunt_role(self, guild, hunt, *, role_name, requester,
                            confirm_existing_role=False):
        """Gate an OPEN hunt (role_id 0) to ``role_name``: set role_id and apply the
        Discord overwrite to every existing category and channel. Raises RuntimeError with
        "already_gated" / "role_is_admin" / "existing_role_confirm" /
        "role_not_applied". Returns the
        list of category and channel names that failed to update (empty on success).
        """
        if hunt.role_id != 0:
            raise RuntimeError("already_gated")
        # Before the role is resolved, which adds the requester to it.
        named = discord.utils.get(guild.roles, name=role_name)
        if named is not None and self._join_would_grant_admin(guild, hunt, named):
            raise RuntimeError("role_is_admin")

        team_role = await self._resolve_gating_role(
            guild, role_name, requester, confirm_existing_role
        )
        if team_role is None:
            # _resolve_gating_role returns None only for an empty role_name —
            # there is nothing to gate with (callers validate, so this is a guard).
            raise RuntimeError("role_not_applied")
        hunt.role_id = team_role.id
        HuntJsonDb.commit(hunt)
        # Sync, not just pre-share: if the hunt was open, linked members without
        # the team role were shared in and must lose that access now.
        drive_sharing.schedule_sync_hunt_shares(self.bot, hunt, guild=guild)

        return await self._apply_gating_overwrites(guild, hunt, team_role)

    @syncs_sheet_files()
    async def set_sheet_mode(self, hunt, mode: str, *, guild_parent_id: str | None) -> None:
        """Change a hunt's sheet mode: "tabs", "files" or "groups".

        Allowed at any time (user, 2026-12-24). A mode is only the default for
        what happens NEXT, so with puzzles or groups in the hunt nothing that
        exists changes: no sheet moves, is renamed or is deleted, and every
        link stays as it is (_set_mode_in_place). Raises
        RuntimeError("bad_sheet_mode") or ("gsheet_unavailable"). The same mode
        is a no-op. Lock-free: callers hold hunt_sheet_lock at the edge, like
        create_hunt_solved_sheet.

        An EMPTY hunt (no puzzle, no group) is also tidied, as it always was.
        tabs -> files or groups: make the hunt folder (under
        ``guild_parent_id``) and its Solved subfolder, MOVE the existing hunt
        spreadsheet in and rename it "<hunt> Reference", drop an (empty) solved
        spreadsheet. files or groups -> tabs: move the reference spreadsheet
        back out to ``guild_parent_id`` (the Drive root when None), rename it to
        the hunt name, delete both folders. Spreadsheets created without a
        parent sit in the service account's root, addressed by Drive's "root"
        alias.
        """
        if mode not in sheet_location.SHEET_MODES:
            raise RuntimeError("bad_sheet_mode")
        if mode == hunt.sheet_mode:
            return
        wants_folder = sheet_location.mode_uses_folder(mode)
        occupied = bool(PuzzleJsonDb.get_all_from_hunt(hunt.id)
                        or TagGroupJsonDb.get_all(hunt.id))
        if occupied or wants_folder == bool(hunt.drive_folder_id):
            # Mid-hunt, or between two modes that keep the same things (files
            # and groups): only the defaults change.
            await self._set_mode_in_place(hunt, mode, guild_parent_id)
            return
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is None:
            raise RuntimeError("gsheet_unavailable")
        sid = hunt.google_sheet_id
        undo: list = []   # async callables, run in reverse if a step before the commit fails
        old_solved = ""
        snapshot = (hunt.sheet_mode, hunt.drive_folder_id, hunt.solved_folder_id,
                    hunt.solved_sheet_id)
        old_folder = hunt.drive_folder_id
        old_folders = [hunt.solved_folder_id, hunt.drive_folder_id]
        # True from the moment the spreadsheet may sit in a folder this call made
        # until a move-back succeeds. Deleting a Drive folder deletes its contents,
        # so created folders are only deleted while this is False.
        in_created = {"v": False}

        async def delete_created(file_id):
            if in_created["v"]:
                logger.error("set_sheet_mode: not deleting folder %s -- the "
                             "spreadsheet may still be inside it", file_id)
                return
            await gsheet_cog.delete_file(file_id)

        async def move_back(prev, folder):
            if not prev:
                logger.error("set_sheet_mode: spreadsheet had no original parent; "
                             "cannot move it back out of %s", folder)
                return
            await gsheet_cog.move_file(sid, ",".join(prev), folder)
            in_created["v"] = False

        old_name = hunt.name if wants_folder else f"{hunt.name} Reference"
        try:
            if wants_folder:
                folder = await self._create_hunt_folder(
                    gsheet_cog, hunt.name, guild_parent_id or None)
                undo.append(lambda: delete_created(folder))
                solved_folder = await gsheet_cog.create_folder("Solved", folder)
                undo.append(lambda: delete_created(solved_folder))
                in_created["v"] = True   # set before the call: a failed move is ambiguous
                prev = await gsheet_cog.move_file(sid, folder)
                undo.append(lambda: move_back(prev, folder))
                await gsheet_cog.rename_file(sid, f"{hunt.name} Reference")
                undo.append(lambda: gsheet_cog.rename_file(sid, old_name))
                old_solved = hunt.solved_sheet_id
                hunt.solved_sheet_id = ""
                hunt.drive_folder_id = folder
                hunt.solved_folder_id = solved_folder
            else:
                target = guild_parent_id or "root"
                await gsheet_cog.move_file(sid, target, hunt.drive_folder_id)
                back_from = target
                undo.append(lambda: gsheet_cog.move_file(sid, old_folder, back_from))
                await gsheet_cog.rename_file(sid, hunt.name)
                undo.append(lambda: gsheet_cog.rename_file(sid, old_name))
                if hunt.solved_sheet_id:
                    # A solved spreadsheet moved into the folder by an earlier
                    # mid-hunt switch comes out too: the folder is deleted below,
                    # and the hunt still names it.
                    solved_sid = hunt.solved_sheet_id
                    await gsheet_cog.move_file(solved_sid, target, hunt.drive_folder_id)
                    undo.append(lambda: gsheet_cog.move_file(solved_sid, old_folder, back_from))
                hunt.drive_folder_id = ""
                hunt.solved_folder_id = ""
            hunt.sheet_mode = mode
            HuntJsonDb.commit(hunt)
        except BaseException:
            (hunt.sheet_mode, hunt.drive_folder_id, hunt.solved_folder_id,
             hunt.solved_sheet_id) = snapshot
            await self._run_undo(undo)
            raise
        # Committed: what remains is best-effort cleanup, logged, never raised.
        leftovers = [old_solved] if wants_folder else old_folders
        for file_id in leftovers:
            if file_id:
                try:
                    await gsheet_cog.delete_file(file_id)
                except Exception:
                    # Keep its share records: the file survives, and they are
                    # what unlink / role removal revoke from.
                    logger.exception("set_sheet_mode: could not delete %s", file_id)
                else:
                    drive_sharing.forget_file(file_id)
        drive_sharing.schedule_preshare_hunt(self.bot, hunt)

    async def _set_mode_in_place(self, hunt, mode, guild_parent_id) -> None:
        """The mid-hunt switch: change the defaults and nothing else. Every
        sheet stays where it is and keeps its link; a solved spreadsheet the
        hunt has keeps taking the tabs of the hunt's spreadsheet when they are
        solved; nothing is renamed or deleted.

        A hunt that has never had a Drive folder gets one, with its Solved
        folder, the first time a mode needs it (the switch away from tabs).
        The hunt's own spreadsheet, and its solved one, are then moved INTO
        that folder: a file moved between folders keeps its link, and it keeps
        true what sharing and delete_hunt rely on, that a hunt with a folder
        has everything in it. Switching back to tabs leaves the folder and its
        files alone. A failure before the commit undoes what was made."""
        snapshot = (hunt.sheet_mode, hunt.drive_folder_id, hunt.solved_folder_id)
        undo: list = []
        try:
            if sheet_location.mode_uses_folder(mode) and not hunt.drive_folder_id:
                gsheet_cog = self._gsheet_cog(hunt)
                if gsheet_cog is None:
                    raise RuntimeError("gsheet_unavailable")
                folder = await self._create_hunt_folder(
                    gsheet_cog, hunt.name, guild_parent_id or None)
                moved_in: list = []     # spreadsheets now inside the new folder

                async def remove_folder():
                    # Deleting a Drive folder deletes what is in it.
                    if moved_in:
                        logger.error("set_sheet_mode: not deleting folder %s -- a "
                                     "spreadsheet may still be inside it", folder)
                        return
                    await gsheet_cog.delete_file(folder)
                undo.append(remove_folder)
                solved_folder = await gsheet_cog.create_folder("Solved", folder)
                for sheet_id in (hunt.google_sheet_id, hunt.solved_sheet_id):
                    if not sheet_id:
                        continue
                    moved_in.append(sheet_id)       # before the call: a failed move is ambiguous
                    prev = await gsheet_cog.move_file(sheet_id, folder)

                    async def move_back(sheet_id=sheet_id, prev=prev):
                        if prev:
                            await gsheet_cog.move_file(sheet_id, ",".join(prev), folder)
                            moved_in.remove(sheet_id)
                    undo.append(move_back)      # undone newest first: before remove_folder
                hunt.drive_folder_id, hunt.solved_folder_id = folder, solved_folder
            hunt.sheet_mode = mode
            HuntJsonDb.commit(hunt)
        except BaseException:
            hunt.sheet_mode, hunt.drive_folder_id, hunt.solved_folder_id = snapshot
            await self._run_undo(undo)
            raise
        drive_sharing.schedule_preshare_hunt(self.bot, hunt)

    @staticmethod
    async def _create_hunt_folder(gsheet_cog, name, parent_id):
        """Create a files-mode hunt folder under the guild's drive_parent_id. That
        setting predates files mode and nothing used it, so a stale or
        inaccessible value (403/404) must not make every files create/switch
        fail: warn and retry once at the service account's root. Any other error
        propagates.

        The folder is then shared view-only with anyone who has the link (the
        dashboard links to it; Solved inherits). Best-effort: a failed share is
        logged, never fails the create -- the link just asks for access."""
        try:
            folder = await gsheet_cog.create_folder(name, parent_id)
        except HttpError as exc:
            status = getattr(exc.resp, "status", None)
            if not parent_id or status not in (403, 404):
                raise
            logger.warning("drive_parent_id %s is not usable (HTTP %s); creating "
                           "hunt folder %r at the Drive root instead",
                           parent_id, status, name)
            folder = await gsheet_cog.create_folder(name, None)
        try:
            await gsheet_cog.share_anyone_reader(folder)
        except Exception:
            logger.warning("Could not share hunt folder %s view-only", folder, exc_info=True)
        return folder

    @staticmethod
    async def _run_undo(undo) -> None:
        """Best-effort compensation, newest step first; failures are logged and
        never mask the exception being handled."""
        for step in reversed(undo):
            try:
                await step()
            except Exception:
                logger.exception("set_sheet_mode/create_hunt: compensation step failed")

    async def create_hunt(self, guild, *, name, url, start_timestamp,
                          end_timestamp=None,
                          role_name=None, username=None, password=None,
                          create_solved_sheet=False,
                          guild_id=0, creator=None, confirm_existing_role=False,
                          sheet_mode=sheet_location.DEFAULT_SHEET_MODE, voice_per_puzzle=None,
                          header_style=DEFAULT_HEADER_STYLE, team_name=None,
                          shared_unassigned_sheet=None):
        """Create a hunt: Discord category/channels + Google Sheet + DB row.

        ``team_name`` is stored cleaned (bot.core.team_name); one too long raises
        TeamNameTooLong before anything is made.

        ``voice_per_puzzle`` True/False sets the hunt's "voice channel for every
        new puzzle" setting; None (default) takes the server's default
        (guilds.discord_use_voice_channels).

        ``sheet_mode`` "groups" (default) or "files" makes a Drive folder (+ Solved subfolder)
        holding a reference spreadsheet, one spreadsheet per puzzle going in the
        folder; "tabs" keeps one spreadsheet with a tab per puzzle.

        ``header_style`` "compact" (default) or "full" is the puzzle-sheet header
        that puzzles created in this hunt get (see _header_layout_for).

        Raises RuntimeError("hunt_exists") if the name is already taken,
        RuntimeError("bad_sheet_mode") for an unrecognised ``sheet_mode``,
        RuntimeError("bad_header_style") for an unrecognised ``header_style``, or
        RuntimeError("files_mode_no_solved_sheet") for a files hunt asked to
        have a solved spreadsheet. Returns the committed HuntData.
        """
        if sheet_mode not in sheet_location.SHEET_MODES:
            raise RuntimeError("bad_sheet_mode")
        if header_style not in HEADER_STYLES:
            raise RuntimeError("bad_header_style")
        if sheet_location.mode_uses_folder(sheet_mode) and create_solved_sheet:
            raise RuntimeError("files_mode_no_solved_sheet")
        team_name = clean_team_name(team_name)
        # Scoped to the INVOKING guild (M6). guild.id is the Discord snowflake --
        # deliberately not this method's own guild_id kwarg, which carries the
        # guilds table's row id. Unscoped, this refused a name already used in a
        # DIFFERENT guild, so !hunt's own guild-scoped pre-check would accept a
        # cross-guild duplicate and then this would reject it.
        # guild is dereferenced unguarded a few lines below (create_category),
        # so it is required here too -- no None branch to invent.
        if HuntJsonDb.check_duplicates(name, guild_id=guild.id):
            raise RuntimeError("hunt_exists")

        # existing_role_confirm must propagate (entry point prompts + retries);
        # role_not_applied is non-fatal here -> fall back to an OPEN hunt.
        try:
            team_role = await self._resolve_gating_role(
                guild, role_name, creator, confirm_existing_role
            )
        except RuntimeError as exc:
            if "existing_role_confirm" in str(exc):
                raise
            team_role = None
        overwrites = self._gating_overwrites(guild, team_role) if team_role else {}

        # Category is brand-new, so channels are created directly (no get_or_create lookup).
        category_name = clean_category_name(name)
        category = await guild.create_category(
            category_name, position=max(len(guild.categories) - 2, 0),
            overwrites=overwrites,
        )
        text_channel = await guild.create_text_channel(
            "general", category=category, reason="bot-hunt-general", position=0
        )
        made = [category]
        if SOLVE_CATEGORY:
            made.append(await guild.create_category(
                category_layout.solved_category_name(name),
                position=max(len(guild.categories) - 2, 0),
                overwrites=overwrites,
            ))
        else:
            # One past "general", which was just created and so may not be in
            # the brand-new category's cache yet (positions are guild-wide).
            await guild.create_text_channel(
                SOLVE_DIVIDER, category=category, reason="bot-round",
                position=text_channel.position + 1,
            )
        await category_order.place_new_hunt(guild, made)

        gsheet_cog = self._gsheet_cog(None)
        google_sheet_id = ""
        solved_sheet_id = ""
        drive_folder_id = ""
        solved_folder_id = ""
        if gsheet_cog is not None and sheet_location.mode_uses_folder(sheet_mode):
            settings = GuildSettingsDb.get(guild.id)
            parent_id = (getattr(settings, "drive_parent_id", "") or None)
            made: list = []   # folders this call created, deleted if a later step fails
            try:
                drive_folder_id = await self._create_hunt_folder(
                    gsheet_cog, name, parent_id)
                made.append(lambda f=drive_folder_id: gsheet_cog.delete_file(f))
                solved_folder_id = await gsheet_cog.create_folder("Solved", drive_folder_id)
                made.append(lambda f=solved_folder_id: gsheet_cog.delete_file(f))
                google_sheet_id = await gsheet_cog.create_reference_spreadsheet(
                    name, drive_folder_id)
            except BaseException:
                await self._run_undo(made)
                raise
        elif gsheet_cog is not None:
            google_sheet_id = await gsheet_cog.create_hunt_spreadsheet(name)
            if create_solved_sheet:
                solved_sheet_id = await gsheet_cog.create_solved_sheet(name)

        new_hunt = HuntData(
            name=name,
            category_id=category.id,
            channel_id=text_channel.id,
            guild_id=guild_id,
            url=urls.normalize_external_url(url),
            uid=HuntJsonDb.generate_uid('uid'),
        )
        new_hunt.sheet_mode = sheet_mode
        new_hunt.drive_folder_id = drive_folder_id
        new_hunt.solved_folder_id = solved_folder_id
        new_hunt.start_timestamp = start_timestamp
        new_hunt.start_time = datetime.datetime.fromtimestamp(start_timestamp, tz=pytz.UTC)
        new_hunt.end_timestamp = end_timestamp
        if username:
            new_hunt.username = username
        if password:
            new_hunt.password = password
        new_hunt.team_name = team_name
        if team_role is not None:
            new_hunt.role_id = team_role.id
        if google_sheet_id:
            new_hunt.google_sheet_id = google_sheet_id
        if solved_sheet_id:
            new_hunt.solved_sheet_id = solved_sheet_id

        HuntJsonDb.commit(new_hunt)
        _sync_sheet_files(new_hunt)
        # Voice (best-effort): an explicit choice wins; else the guild toggle is
        # the default for new hunts.
        try:
            if voice_per_puzzle is None:
                guild_settings = GuildSettingsDb.get(guild.id)
                voice_per_puzzle = bool(guild_settings is not None
                                        and guild_settings.discord_use_voice_channels)
            if voice_per_puzzle:
                HuntJsonDb.set_voice_per_puzzle(new_hunt.id, True)
                new_hunt.voice_per_puzzle = True
        except Exception:
            logger.exception("create_hunt: could not default voice_per_puzzle for %s", name)
        # Where a groups hunt keeps puzzles with no group: together in its
        # Reference spreadsheet (the column's default) unless asked otherwise.
        # A narrow-setter column, so set after the row exists.
        if shared_unassigned_sheet is False:
            try:
                HuntJsonDb.set_shared_unassigned_sheet(new_hunt.id, False)
                new_hunt.shared_unassigned_sheet = False
            except Exception:
                logger.exception("create_hunt: could not turn off shared_unassigned_sheet "
                                 "for %s", name)
        try:
            HuntJsonDb.set_header_style(new_hunt.id, header_style)
            new_hunt.header_style = header_style
        except Exception:
            logger.exception("create_hunt: could not store header_style for %s", name)
        try:
            await self.ensure_reference_page(new_hunt)
        except Exception:
            logger.exception("create_hunt: could not find the Reference tab for %s", name)
        try:
            await voice.ensure_hunt_voice(guild, new_hunt)
        except Exception:
            logger.exception("create_hunt: hunt voice channel failed for %s", name)
        drive_sharing.schedule_preshare_hunt(self.bot, new_hunt, guild=guild)
        if self.notifier is not None:
            # Not @pushes_board: there is no pre-existing hunt to bind the
            # decorator's `hunt` parameter to (this call creates it) — push
            # manually now that new_hunt exists, so connected dashboards can
            # invalidate their hunt list instead of waiting on a reload
            # (review #54).
            await self.notifier.board_changed(new_hunt)
        return new_hunt

    @pushes_board()
    async def delete_hunt(self, guild, hunt) -> list:
        """Tear down a hunt: puzzles, rounds, spreadsheet files, Discord channels, DB row.

        Per-puzzle channel failures are isolated and returned as a list of puzzle names.
        """
        failed_channels = []

        # Delete each puzzle's DB row + Discord channel. Deliberately NO per-puzzle
        # tab delete here (unlike delete_round/delete_puzzle, where the spreadsheet
        # survives): both Drive files are deleted wholesale below, taking every tab
        # with them, so a per-puzzle deleteSheet would be N serialised Sheets calls
        # (N Sheets round trips on the worker pool) for tabs
        # about to vanish. A puzzle's tab is in the working file, or in the archive
        # file when on_solved_sheet — and on_solved_sheet is only ever set when the
        # hunt has a solved sheet, which is deleted here too (review M20).
        puzzles = PuzzleJsonDb.get_all_from_hunt(hunt.id)
        for puzzle in puzzles:
            PuzzleJsonDb.delete(puzzle.id)
            if guild is not None and puzzle.channel_id:
                if not await self._safe_delete_channel(guild, puzzle.channel_id):
                    failed_channels.append(puzzle.name)
            if guild is not None:
                try:
                    await voice.delete_puzzle_voice_now(guild, puzzle)
                except Exception:
                    logger.exception("delete_hunt: voice channel delete failed for %s", puzzle.id)

        # A parent's hidden Minimeta group owns no Discord object (its category_id is
        # NULL) and get_all never returns it, so drop it by parent here.
        for parent_id in {p.mini_of for p in puzzles if p.mini_of}:
            minimeta_group = TagGroupJsonDb.get_minimeta_group(parent_id)
            if minimeta_group is not None:
                TagGroupJsonDb.delete(minimeta_group.id)
        # And a mini's own (its parent's given answers). The hunt row's delete below
        # would cascade it too (tag_group.hunt_id); dropped here like the parents'.
        for mini in puzzles:
            if mini.mini_of:
                self._drop_given_group(mini.id)

        # Delete each group's category + DB row
        tag_groups = TagGroupJsonDb.get_all(hunt.id)
        # All of them are going, so a chat folded into another's category is not
        # one the teardown should keep (their puzzles' rows went above).
        going = frozenset(g.chat_channel_id for g in tag_groups if g.chat_channel_id)
        standing_categories: list = []
        for tag_group in tag_groups:
            # TagGroupJsonDb.delete happens at the end of this iteration: tag_group_category
            # rows FK-cascade off the tag_group row, so deleting it first would wipe the
            # rows delete_group_categories below needs to read.
            if guild is not None and tag_group.category_id:
                group_chat_ch = group_chat.channel(guild, tag_group)
                if group_chat_ch is not None:
                    await self._safe_delete_channel(guild, group_chat_ch.id)
                # Split rounds own several categories (unsolved/solved/overflow);
                # delete_group_categories tears down all of them + the DB join
                # rows (also FK-cascaded now, but Discord objects still need an
                # explicit API call). Returns False for single-category groups,
                # which keep the legacy divider+category teardown below.
                if not await category_layout.delete_group_categories(
                    guild, tag_group, TagGroupCategoryDb, going=going,
                    left=standing_categories,
                ):
                    category = discord.utils.get(guild.categories, id=tag_group.category_id)
                    if category is not None:
                        for ch in list(category.channels):
                            if getattr(ch, "name", "") == self._SOLVE_DIVIDER_NAME:
                                try:
                                    await ch.delete(reason=self._DISCORD_DELETE_REASON)
                                except Exception:
                                    logger.exception("delete_hunt: could not delete divider channel")
                        try:
                            await category.delete(reason=self._DISCORD_DELETE_REASON)
                        except Exception:
                            logger.exception("delete_hunt: could not delete group category %s",
                                             tag_group.category_id)
            TagGroupJsonDb.delete(tag_group.id)

        # Delete spreadsheet files (whole Drive file, not just tabs)
        survivors: list[str] = []
        gsheet_cog = self._gsheet_cog(hunt)
        if gsheet_cog is not None:
            # By what the hunt HAS, not its mode (it may have changed mid-hunt):
            # a hunt with a Drive folder keeps every spreadsheet in it.
            if hunt.drive_folder_id:
                # Deleting an owned folder takes its descendants (reference, puzzle
                # files, Solved/) with it. Tolerant like delete_hunt_spreadsheet:
                # a Drive failure is logged and the teardown carries on.
                try:
                    await gsheet_cog.delete_file(hunt.drive_folder_id)
                except Exception:
                    logger.exception("delete_hunt: could not delete folder %s",
                                     hunt.drive_folder_id)
                    survivors.append(hunt.drive_folder_id)
            elif hunt.google_sheet_id:
                if not await gsheet_cog.delete_hunt_spreadsheet(hunt.google_sheet_id):
                    survivors.append(hunt.google_sheet_id)
            if not hunt.drive_folder_id and hunt.solved_sheet_id:
                if not await gsheet_cog.delete_hunt_spreadsheet(hunt.solved_sheet_id):
                    survivors.append(hunt.solved_sheet_id)
        # A file that outlives the hunt keeps its named Drive permissions, and
        # their records cascade with the hunt row below: revoke them now.
        for file_id in survivors:
            try:
                left = await drive_sharing.revoke_file_shares(self.bot, file_id)
            except Exception:
                logger.exception("delete_hunt: could not revoke shares on %s", file_id)
            else:
                if left:
                    logger.error(
                        "delete_hunt: %s survives with Drive permissions %s still on it; "
                        "their records go with the hunt, remove them by hand",
                        file_id, left)

        # Delete hunt channel + category (best-effort; failures logged, not raised)
        if guild is not None:
            if hunt.channel_id:
                try:
                    await self._safe_delete_channel(guild, hunt.channel_id)
                except Exception:
                    logger.exception("delete_hunt: could not delete hunt channel %s", hunt.channel_id)
            # Voice: the hunt's own voice channel, then its "<hunt> Voice[ N]"
            # categories with whatever is left in them (puzzle channels went above).
            if hunt.voice_channel_id:
                try:
                    await self._safe_delete_channel(guild, hunt.voice_channel_id)
                except Exception:
                    logger.exception("delete_hunt: could not delete hunt voice channel %s",
                                     hunt.voice_channel_id)
            for voice_category in voice.hunt_voice_categories(guild, hunt):
                for ch in list(voice_category.channels):
                    try:
                        await self._safe_delete_channel(guild, ch.id)
                    except Exception:
                        logger.exception("delete_hunt: could not delete voice channel %s", ch.id)
                try:
                    await voice_category.delete(reason=self._DISCORD_DELETE_REASON)
                except Exception:
                    logger.exception("delete_hunt: could not delete voice category %s",
                                     voice_category.id)
            if hunt.category_id:
                # The hunt's general category can split/overflow the same way a
                # round's can (see create_puzzle/delete_round); delete_group_categories
                # tears down all of unsolved/solved/overflow + the DB join rows.
                # Returns False for a still-single-category hunt, which keeps the
                # legacy divider+category teardown below.
                if not await category_layout.delete_group_categories(
                    guild, hunt, HuntCategoryDb, left=standing_categories,
                ):
                    category = discord.utils.get(guild.categories, id=hunt.category_id)
                    if category is not None:
                        for ch in list(category.channels):
                            if getattr(ch, "name", "") == self._SOLVE_DIVIDER_NAME:
                                try:
                                    await ch.delete(reason=self._DISCORD_DELETE_REASON)
                                except Exception:
                                    logger.exception("delete_hunt: could not delete divider channel")
                        try:
                            await category.delete(reason=self._DISCORD_DELETE_REASON)
                        except Exception:
                            logger.exception("delete_hunt: could not delete hunt category %s", hunt.category_id)

        # Before the row goes: `media` cascades from `hunts`, and media_gc
        # reclaims from rows, so files not removed here become unreachable.
        media_gc.remove_hunt_media(hunt.id)
        HuntJsonDb.delete(hunt.id)
        return failed_channels + [f"the category {name}" for name in standing_categories]

    def _hunt_categories(self, guild, hunt):
        """Every live category the hunt owns: main + solved-by-name + any
        split/overflow categories the hunt's own general container owns + each
        group's categories + its voice categories."""
        category_ids = set()
        if hunt.category_id:
            category_ids.add(hunt.category_id)
        solved = discord.utils.get(
            guild.categories, name=category_layout.solved_category_name(hunt.name))
        if solved is not None:
            category_ids.add(solved.id)
        for row in category_layout.group_categories(hunt, HuntCategoryDb):
            if row.category_id:
                category_ids.add(row.category_id)
        for tg in TagGroupJsonDb.get_all(hunt.id):
            if tg.category_id:
                category_ids.add(tg.category_id)
            for row in category_layout.group_categories(tg, TagGroupCategoryDb):
                if row.category_id:
                    category_ids.add(row.category_id)
        # Puzzle voice channels live in "<hunt> Voice[ N]" categories, which no
        # DB row records (see bot/core/voice.py).
        category_ids.update(c.id for c in voice.hunt_voice_categories(guild, hunt))
        return [c for c in
                (discord.utils.get(guild.categories, id=cid) for cid in category_ids)
                if c is not None]

    async def _archive_channel_into(self, guild, dest, webhook, ch, report):
        """Archive one hunt channel onto *dest*: a text channel becomes a thread
        (then is deleted), the solve divider and voice/other channels are just
        deleted. Failures are isolated onto *report*."""
        try:
            if ch.name == self._SOLVE_DIVIDER_NAME:
                if not await self._safe_delete_channel(guild, ch.id):
                    report.failures.append(
                        getattr(ch, "name", str(getattr(ch, "id", "?"))))
            elif isinstance(ch, discord.TextChannel):
                thread_name = hunt_archive.thread_name_for_channel(ch)
                thread, complete = await hunt_archive.archive_thread_state(dest, thread_name)
                if complete:
                    # A prior run archived this but failed to delete it — finish that.
                    if await self._safe_delete_channel(guild, ch.id):
                        report.channels_skipped += 1
                    else:
                        report.failures.append(
                            getattr(ch, "name", str(getattr(ch, "id", "?"))))
                else:
                    if thread is not None:
                        # A prior run died mid-copy: its thread is partial. Start over.
                        await hunt_archive.discard_partial_thread(dest, thread)
                    r = await hunt_archive.archive_and_delete_channel(
                        self.bot, dest, webhook, ch, thread_name=thread_name)
                    report.channels_archived += 1
                    report.messages_moved += r.messages_moved
            else:  # voice / stage / other
                if await self._safe_delete_channel(guild, ch.id):
                    report.voice_deleted += 1
                else:
                    report.failures.append(
                        getattr(ch, "name", str(getattr(ch, "id", "?"))))
        except Exception:
            logger.exception("archive_hunt: failed on channel %s",
                             getattr(ch, "name", getattr(ch, "id", "?")))
            report.failures.append(getattr(ch, "name", str(getattr(ch, "id", "?"))))

    async def _sweep_hunt_categories(self, guild, dest, webhook, categories, report, *,
                                     keep_channel_id, keep_category_id, on_progress,
                                     keep_failed_categories=False):
        """Condense every channel in *categories* into threads on *dest* (deleting
        each), then delete every category except *keep_category_id*.
        *keep_channel_id* is skipped: the surviving archive channel when *dest*
        lives in the hunt's own guild, None when *dest* is on a hub.
        With *keep_failed_categories*, a category is also kept if any of its
        channels failed, so the survivor isn't orphaned out of it."""
        total = sum(1 for c in categories for ch in c.channels if ch.id != keep_channel_id)
        done = 0
        for category in categories:
            failures_before = len(report.failures)
            for ch in list(category.channels):
                if ch.id == keep_channel_id:
                    continue
                done += 1
                await self._archive_channel_into(guild, dest, webhook, ch, report)
                if on_progress is not None:
                    await on_progress(done, total, getattr(ch, "name", ""))
            if keep_failed_categories and len(report.failures) > failures_before:
                continue
            if category.id != keep_category_id:
                try:
                    await category.delete(reason=self._DISCORD_DELETE_REASON)
                    report.categories_deleted += 1
                except Exception:
                    logger.exception("archive_hunt: could not delete category %s", category.id)
                    report.failures.append(getattr(category, "name", str(category.id)))

    def _drop_split_layout_rows(self, hunt):
        """Archive keeps every hunt/tag_group DB row (only the flag below
        changes), so no FK cascade ever fires — drop the split-layout join
        rows explicitly, or they point at the deleted categories forever and
        is_split() stays true for the archived hunt and every archived round."""
        HuntCategoryDb.delete_for_group(hunt.id)
        for tg in TagGroupJsonDb.get_all(hunt.id):
            TagGroupCategoryDb.delete_for_group(tg.id)

    async def archive_hunt(self, guild, hunt, invoker, *, on_progress=None):
        """Condense a whole hunt into threads on its general channel, delete its
        categories/channels (voice included), rename the surviving channel, and
        mark the hunt archived. Google Sheets and DB rows are kept.

        Per-channel failures are isolated and collected on the report; one bad
        channel never aborts the run.
        """
        report = hunt_archive.HuntArchiveReport()
        dest = guild.get_channel(hunt.channel_id)
        if dest is None:
            report.failures.append("general-channel-missing")
            return report
        webhook = await hunt_archive.ensure_webhook(dest)

        categories = self._hunt_categories(guild, hunt)
        dest_category_id = dest.category.id if dest.category is not None else None
        # Process dest's own category last so we never strand the surviving channel.
        ordered = ([c for c in categories if c.id != dest_category_id] +
                   [c for c in categories if c.id == dest_category_id])
        await self._sweep_hunt_categories(
            guild, dest, webhook, ordered, report,
            keep_channel_id=dest.id, keep_category_id=dest_category_id,
            on_progress=on_progress)

        # dest survives alone: detach it and delete its now-empty category.
        if dest_category_id is not None:
            main_cat = None
            try:
                await dest.edit(category=None)
                main_cat = discord.utils.get(guild.categories, id=dest_category_id)
                if main_cat is not None:
                    await main_cat.delete(reason=self._DISCORD_DELETE_REASON)
                    report.categories_deleted += 1
            except Exception:
                logger.exception("archive_hunt: could not detach/delete main category")
                report.failures.append(getattr(main_cat, "name", str(dest_category_id)))

        team = hunt_archive.resolve_team_name(guild, hunt, invoker)
        report.final_name = hunt_archive.archived_channel_name(hunt, team)
        await self.safe_rename(dest, report.final_name)
        await hunt_archive.place_in_archive_category(guild, dest)

        self._drop_split_layout_rows(hunt)

        hunt.archived = True
        HuntJsonDb.commit(hunt)
        return report

    async def archive_hunt_to_hub(self, guild, hunt, invoker, hub, hub_row, *, on_progress=None):
        """Archive a hunt living on a team server into *hub* (already validated
        by hunt_archive.resolve_hub): condense EVERY channel, the general one
        included since the whole server is about to be abandoned, into threads on
        a per-hunt hub channel. Then re-home the hunt row to the hub so the
        dashboard still shows it once the team server is gone, and leave the team
        server if nothing else is homed there.

        History and the hunt row move only on a clean run. The general channel
        is archived last, and only once everything else succeeded, so a failed
        run always leaves it (and its category) in place to re-run from. After
        any failure the hunt row is left untouched (still resolvable on the team
        server) and a category holding a failed channel is kept. A re-run
        finishes a partial one: the hub channel is found again by its topic, and
        threads already completely written are skipped (see
        _archive_channel_into). Puzzle channels and group chats outside the swept categories
        (e.g. orphaned by a partial run) are archived too."""
        report = hunt_archive.HuntArchiveReport()
        team = hunt_archive.resolve_team_name(guild, hunt, invoker)
        report.final_name = hunt_archive.archived_channel_name(hunt, team)
        dest = await hunt_archive.ensure_hub_archive_channel(hub, hunt, report.final_name)
        report.hub_channel_id = dest.id
        webhook = await hunt_archive.ensure_webhook(dest)

        categories = self._hunt_categories(guild, hunt)
        general = guild.get_channel(hunt.channel_id)
        general_category_id = (general.category.id
                               if general is not None and general.category is not None else None)
        # The general channel is where admins usually run this: take it last.
        ordered = ([c for c in categories if c.id != general_category_id] +
                   [c for c in categories if c.id == general_category_id])
        swept_ids = {c.id for c in categories}
        stragglers = {}
        candidate_ids = [
            p.channel_id for p in PuzzleJsonDb.get_all_from_hunt(hunt.id) if p.channel_id]
        # A group's chat left in a category nothing owns any more: the bot is
        # about to leave this server.
        candidate_ids += [
            g.chat_channel_id for g in TagGroupJsonDb.get_all(hunt.id) if g.chat_channel_id]
        for cid in candidate_ids:
            ch = guild.get_channel(cid)
            if ch is None or ch.id in stragglers:
                continue
            if ch.category is None or ch.category.id not in swept_ids:
                stragglers[ch.id] = ch
        # Everything but the general channel and its category: a failure below
        # must leave general standing so the run can be re-run from it.
        await self._sweep_hunt_categories(
            guild, dest, webhook, ordered, report,
            keep_channel_id=hunt.channel_id, keep_category_id=general_category_id,
            on_progress=on_progress, keep_failed_categories=True)
        for done, ch in enumerate(stragglers.values(), start=1):
            await self._archive_channel_into(guild, dest, webhook, ch, report)
            if on_progress is not None:
                await on_progress(done, len(stragglers), getattr(ch, "name", ""))

        if report.failures:
            return report

        # Everything else is clean: now the general channel (wherever it sits).
        if general is not None:
            await self._archive_channel_into(guild, dest, webhook, general, report)
            if report.failures:
                return report

        # General is gone, so a failure here must not strand the hunt: best-effort.
        # Only a hunt category: a foreign one may hold other channels or hunts.
        if general_category_id is not None and general_category_id in swept_ids:
            cat = discord.utils.get(guild.categories, id=general_category_id)
            if cat is not None:
                try:
                    await cat.delete(reason=self._DISCORD_DELETE_REASON)
                    report.categories_deleted += 1
                except Exception:
                    logger.exception("archive_hunt_to_hub: could not delete general category %s",
                                     general_category_id)

        self._drop_split_layout_rows(hunt)

        # Re-home. hunts.guild_id is the guilds ROW id, not a snowflake. role_id
        # stays as a historical record: archived hunts never reach the role check,
        # and 0 would mean "legacy hunt".
        team_guild_row_id = hunt.guild_id
        hunt.guild_id = hub_row.id
        hunt.channel_id = dest.id
        hunt.archived = True
        HuntJsonDb.commit(hunt)

        # Leave only an unreferenced server (failures already returned above).
        if HuntJsonDb.count_for_guild(team_guild_row_id) == 0:
            await mod_invite.delete(guild, hunt)
            try:
                await guild.leave()
                report.left_guild = True
            except discord.HTTPException:
                logger.exception("archive_hunt_to_hub: could not leave team guild %s", guild.id)
        return report

    # -- Hunt settings -------------------------------------------------

    _UNSET = object()

    @pushes_board()
    async def update_hunt_settings(self, hunt, *, url: Any = _UNSET, start_timestamp: Any = _UNSET,
                             end_timestamp: Any = _UNSET, username: Any = _UNSET,
                             password: Any = _UNSET, url_sep: Any = _UNSET,
                             puzzle_prefix: Any = _UNSET, team_name: Any = _UNSET):
        """Apply whitelisted per-hunt settings and commit. Only provided keys change."""
        if url is not self._UNSET:
            hunt.url = urls.normalize_external_url(url)
        if start_timestamp is not self._UNSET:
            hunt.start_timestamp = start_timestamp
            hunt.start_time = datetime.datetime.fromtimestamp(start_timestamp, tz=pytz.UTC)
        if end_timestamp is not self._UNSET:
            hunt.end_timestamp = end_timestamp  # None = no end date
        if username is not self._UNSET:
            hunt.username = username
        if password is not self._UNSET:
            hunt.password = password
        if team_name is not self._UNSET:
            hunt.team_name = clean_team_name(team_name)
        if url_sep is not self._UNSET:
            hunt.url_sep = url_sep
        if puzzle_prefix is not self._UNSET:
            hunt.puzzle_prefix = puzzle_prefix
        HuntJsonDb.commit(hunt)
        return hunt

