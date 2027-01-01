import functools
import logging
import random
from typing import Any, Optional

import discord
from discord import app_commands
from discord.ext import tasks, commands
from googleapiclient.errors import HttpError
import asyncio
import contextvars
from contextlib import asynccontextmanager
from functools import wraps

from bot.utils import urls
from bot.utils import config
from bot.store import MINIMETA_GROUP_TYPE, PuzzleData, PuzzleJsonDb, GuildSettings, GuildSettingsDb, \
    TagGroupJsonDb, TagGroupData, HuntData, HuntJsonDb, TagGroupCategoryDb, HuntCategoryDb, \
    resolve_group, split_group_and_answer, GroupSplit, MediaJsonDb, CanvasJsonDb, MultiTeamDb
from bot.store.puzzle_data import AdditionalSheetData
from bot.utils.chunking import (
    EMBED_TITLE_LIMIT,
    FIELD_NAME_LIMIT,
    MAX_FIELDS,
    build_note_embeds,
    cap_lines_for_field,
    split_lines_for_embed,
    truncate_field,
)
from bot.utils.components import (
    build_plain_messages, build_sectioned_views, send_plain, send_views,
)
from bot.core.pin_images import images_field_value, pin_images_for
from bot.core.team_name import TEAM_NAME_MAX, TeamNameTooLong
from bot.core.constants import (DEFAULT_HEADER_STYLE, HEADER_FULL, HEADER_STYLES,
                                HEADER_STYLE_LABELS, ADMIN_ROLES, ORGANISER_ROLES, ORGANISER_ROLE_NAMES, STATUSES, PRIORITIES, format_status, format_priority)
from bot.core import group_chat, hub_channel, role_gate, setup_emoji, template_link, usage
from bot.core.media_ingest import ingest_image_bytes
from bot.core.media_store import MediaRejected
from bot.core.media_tiling import schedule_tiling
from bot.core.sheet_location import (DEFAULT_SHEET_MODE, SHEET_MODES, additional_sheet_location,
                                      drive_folder_link,
                                      hunt_sheet_location, in_own_file, new_sheets_get_own_file,
                                      puzzle_location, spreadsheet_link)

# Alias for the ctx-free channel adapter (M3.5).
import bot.core.discord_channels as _channels
from bot.core.hub_archive_run import archive_summary as _archive_summary, run_archive_to_hub
from bot.core import matching
from bot.core.refusals import (REGISTER_REFUSALS, TEMPLATE_REFUSALS, MINI_REFUSALS, below_minis_message, fold_sheets_summary,
                                priority_refusal, sheet_move_refusal)
from bot.core import sheet_ops, sheet_templates
from bot.core import category_layout, hunt_archive, media_gc, mod_invite, multi_team, role_panel, server_setup, team_invites

logger = logging.getLogger(__name__)

# How a group's welcome names its target, by the group's type.
_GROUP_TARGET_KIND = {"Metapuzzle": "meta", "Capstone": "capstone", "Runaround": "runaround"}

# Per-puzzle async mutex — shared with the web edge via bot/core/locks so a
# dashboard write serializes against the matching bang-command (see M4).
from bot.core.locks import (_PUZZLE_LOCKS, puzzle_lock, puzzles_lock, convert_lock_ids,
                            with_minis_lock_ids,
                            group_target_lock, group_type_done, hunt_create_lock,
                            hunt_sheet_lock, run_group_locked,
                            GROUP_MISSING, GROUP_BUSY, GROUP_DONE)
from bot.core.errors import ChannelNameClash, FoldRefused, PriorityRefused, SheetRefreshError
from bot.core.refusals import ALREADY_SOLVED
from bot.core.name_list import MAX_NAMES, NameList, split_names
from bot.core.reconcile import NEEDS_A_PERSON, PART_ALL, PART_DISCORD, PART_SHEETS
from bot.core.puzzle_service import TYPE_DEFAULTS, GROUP_TYPES, TARGET_GROUP_TYPES, \
    full_delete_puzzles
from bot.cogs.ui import ChoiceView, ConfirmView
from bot.core.placements import effective_placements
from bot.core.priority_facts import hunt_priorities, shown_priority
from bot.core.given import (
    MAX_GIVEN_PER_PASTE, GivenOnMini, GivenTooLong, TooManyGiven, parse_given, duplicates,
    DuplicateGiven, without_duplicates, find_given, find_given_by_text, split_mini_and_given,
)
from bot.core.answers import (
    AnswerCountShort, AnswerTooLong, answer_count, answer_progress, find_answer, is_declared,
    normalize_answer, ordinal,
    parse_expected,
    would_reopen_on_remove,
)

# Settings columns !update_settings refuses to write, mapped to what to do
# instead (M4). This command is a raw escape hatch: it setattrs whatever string
# passes its type gate and commits, so it would otherwise be a third write path
# to these columns with none of the checks the two dedicated edges carry.
#   - The auth columns are validated against the guild's own roles, and guarded
#     against pinning ids the caller does not hold, by !set_admin_roles /
#     !set_organiser_roles and by the dashboard's guild-settings PATCH. Stored
#     ids are the ONLY grant for a tier (bot/core/role_gate.py — no fallback to
#     role names once configured), so junk written here gates every admin out of
#     both surfaces, including out of the commands that would undo it.
#   - The identity columns key the guild row the whole auth model resolves
#     through; rewriting them orphans the settings from the guild.
# Recovery from either is direct SQL, so this path refuses them outright.
PROTECTED_SETTING_KEYS = {
    "admin_role_ids":
        "Use `!set_admin_roles`, which checks the roles exist in this guild and "
        "refuses a change that would lock you out.",
    "organiser_role_ids":
        "Use `!set_organiser_roles`, which checks the roles exist in this guild.",
    "setup_complete_time":
        "This is !setup_server's run-once lock; it is set when setup completes.",
    "guild_id":
        "This is the key every setting for this guild is stored under; changing "
        "it would orphan them.",
    "guild_name":
        "This is filled in from Discord when the guild's settings row is created.",
    "template_link":
        "Use !set_template_link, which validates it.",
    "setup_emoji":
        "Use !set_setup_emoji, which checks the names against this server's emoji.",
    "setup_emoji_fill":
        "Use !set_setup_emoji_fill, which checks the number.",
}


def _holds(ctx, tier):
    """True if the command author holds *tier* in this guild, per role_gate:
    the guild's configured role ids where it has opted in, the ids of the
    name-matched roles where it has not (M8). Never a name comparison here — a
    member with Manage Roles can mint a role called `admin`."""
    return role_gate.member_holds_tier(
        {r.id for r in ctx.author.roles}, ctx.guild, tier)


def is_admin():
    """Like commands.has_any_role(*ADMIN_ROLES) but resolved through role_gate.
    The Admin tier is never bypassed. Mirrors has_any_role's NoPrivateMessage/
    MissingAnyRole behaviour for parity outside a guild / when denied."""
    def predicate(ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if _holds(ctx, ADMIN_ROLES):
            return True
        raise commands.MissingAnyRole(list(ADMIN_ROLES))
    return commands.check(predicate)


# Fields the generic commit never writes, or that only their own commands may write,
# keyed by the object !update_settings resolved. Each needs its own command; this says which.
# test_update_settings_voice checks every SPECIAL_ATTR entry is listed here.
_UNSTORED_SETTING_KEYS = {
    PuzzleData: {
        "is_target": "It's worked out from the puzzle's groups — use `!convert_to_meta` "
                     "(or the other `!convert_to_*` commands).",
        "is_minimeta": "It's worked out from the puzzle's minis.",
        "mini_of": "It's worked out from the puzzle's `subpuzzle` tag, not a setting.",
        "mini_group_id": "It's worked out from the puzzle's `subpuzzle` tag, not a setting.",
        "tags": "Use `!feeds` / `!informs` / `!groups_with` / `!remove_from`.",
        "tag_edges": "Use `!feeds` / `!informs` / `!groups_with` / `!remove_from`.",
        "additional_sheets": "Use `!add_sheet` / `!remove_sheet` / `!unlink_sheet`.",
        "answers": "Use `!solve` / `!partial` / `!add_answer` / `!change_solution` / `!remove_answer`.",
        "answers_dirty": "It's internal bookkeeping for answer writes, not a setting.",
        "given_answers": "A puzzle's given answers are managed by their own commands, not a setting.",
        "solution": "Use `!solve` / `!partial` / `!add_answer` / `!unsolve`.",
        "solved": "Use `!solve` / `!partial` / `!add_answer` / `!unsolve`.",
        "expected_answers": "Use `!answers N` (or `N?` for a guess).",
        "expected_answers_confirmed": "Use `!answers N` (or `N?` for a guess).",
        "voice_channel_id": "The bot manages voice channels: use `!voice` (`!vc`) and "
                            "`!voice_cleanup`.",
        "given_ready": "The bot sets it when it lays a mini's tab out for given answers; "
                       "it isn't a setting.",
        "header_layout": "It's fixed when the puzzle is created, from the hunt's "
                         "`header_style` (`!update_settings header_style full|compact`); "
                         "an existing tab isn't converted.",
        "shared_file": "It's worked out from where the puzzle's sheet is; use "
                       "`!move_sheet_to` / `!own_file`.",
        "sheet_moved_once": "The bot sets it when a puzzle's sheet is moved; it isn't a setting.",
        "priority": "Use `!priority`.",
        "priority_kept": "The bot sets it with `!priority`; it isn't a setting.",
        "solve_line": "The bot picks it when the puzzle is solved; it isn't stored or a setting.",
    },
    HuntData: {
        "voice_channel_id": "The bot manages voice channels: use `!voice` (`!vc`) and "
                            "`!voice_cleanup`.",
        "canvas_enabled": "Use `!canvas on` / `!canvas off` (organisers).",
        **{key: ("The bot keeps the Meta Matching tab's ids itself: run "
                 "`!rebuild_matching`, or delete the tab and the bot makes a new one.")
           for key in ("matching_sheet_page_id", "matching_metas_table_id",
                       "matching_feeders_table_id")},
        **{key: "The bot keeps the Evidence tab's ids itself."
           for key in ("evidence_sheet_page_id", "evidence_table_id")},
        "reference_sheet_page_id": "The bot finds the Reference tab itself, by its title.",
        "leaving_role_ids": ("The bot keeps this itself while a role change is unfinished: "
                             "run `!set_hunt_role` again to finish it."),
    },
    TagGroupData: {
        "expected_feeding_answers": "Use `!feeders N` (or `N?`, or `clear`).",
        "expected_feeding_answers_confirmed": "Use `!feeders N` (or `N?`, or `clear`).",
        "google_sheet_id": "A group's file is set by `!collect_sheets` / `!move_sheet_to`, "
                           "not by hand.",
        "chat_channel_id": "This is the group's general chat, kept by the bot: "
                           "`!reconcile` mends it.",
        "url": "This is the group's page on the hunt site: set it from that page with "
               "the Puzzle Chat extension.",
        "priority": "Use `!priority` in the group's general chat.",
    },
}


# Hunts with a !refresh_pins run in progress, and the running tasks (held so
# they aren't garbage-collected mid-run).
_PIN_REFRESH_RUNNING: set[int] = set()
_PIN_REFRESH_TASKS: set = set()


def _minis(count: int) -> str:
    """'mini' or 'minis' for *count*."""
    return "mini" if count == 1 else "minis"


def _voice_id(row) -> int:
    """The row's stored voice channel id, or 0 (NULL, unset, or a non-int)."""
    vid = getattr(row, "voice_channel_id", None)
    return vid if isinstance(vid, int) and not isinstance(vid, bool) else 0


def _is_organiser(ctx):
    """Does the author pass the Organiser tier here? True when the guild has
    nothing standing for that tier (role_gate.organiser_gate_active). For a
    command open to everyone with one organiser-only form; is_organiser() is
    the decorator for a whole command."""
    if ctx.guild is None:
        return False
    return not role_gate.organiser_gate_active(ctx.guild) or _holds(ctx, ORGANISER_ROLES)


def is_organiser():
    """Like is_admin() for the wider Organiser tier, except the check passes
    unconditionally when the guild has nothing standing for that tier — see
    role_gate.organiser_gate_active."""
    def predicate(ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if _is_organiser(ctx):
            return True
        raise commands.MissingAnyRole(list(ORGANISER_ROLES))
    return commands.check(predicate)


# Work a with_puzzle_mutex command hands to after_puzzle_unlock, run once the
# command has returned and its puzzle lock is released (L1). None outside one.
_AFTER_UNLOCK: contextvars.ContextVar[Optional[list]] = contextvars.ContextVar(
    "puzzbot_after_unlock", default=None)


async def after_puzzle_unlock(fn):
    """Run ``await fn()`` once the enclosing with_puzzle_mutex command has
    released its puzzle lock, or at once when there is no enclosing command.

    For a button prompt (L1): the web puzzle_lock never times out, so holding
    the lock across a 30-second prompt hangs every dashboard write to that
    puzzle. *fn* prompts, then takes the lock again (Puzzles._relock_puzzle)
    and re-checks that what the user confirmed still holds. The command should
    return straight after handing *fn* over: *fn* runs after it finishes."""
    pending = _AFTER_UNLOCK.get()
    if pending is None:
        await fn()
    else:
        pending.append(fn)


# !refresh_pins renders a puzzle's pin at most this many times when the row
# keeps changing under it (see _render_pin_job).
_PIN_RERENDER_LIMIT = 3


def with_puzzle_mutex(*, wait: bool = True):
    """
    Decorator that serializes commands per puzzle.
    If wait=False, it will error immediately if busy.
    Work handed to after_puzzle_unlock runs after the lock is released.
    """
    def decorator(func):
        @wraps(func)
        async def wrapper(self, ctx: commands.Context, *args, **kwargs):
            pending = []
            token = _AFTER_UNLOCK.set(pending)
            try:
                result = await locked(self, ctx, *args, **kwargs)
            finally:
                _AFTER_UNLOCK.reset(token)
            for fn in pending:
                await fn()
            return result

        async def locked(self, ctx, *args, **kwargs):
            env = getattr(ctx, "env", None) or self.environment.get(ctx.message.id)
            puzzle = (env or {}).get("puzzle")

            # If not in a puzzle context, just run
            if not puzzle:
                return await func(self, ctx, *args, **kwargs)

            lock = _PUZZLE_LOCKS[puzzle.id]

            if wait:
                if lock.locked():
                    await ctx.send("⏳ Hold your horses!  Another command is running for this puzzle, I'll get to you in a second.")
                async with lock:
                    self._refresh_environment(ctx, puzzle.id)
                    return await func(self, ctx, *args, **kwargs)

            try:
                await asyncio.wait_for(lock.acquire(), timeout=0.001)
            except asyncio.TimeoutError:
                await ctx.send("⏳ Woah there, I'm busy running another command on that puzzle. Patience is a virtue, try again later.")
                return

            try:
                self._refresh_environment(ctx, puzzle.id)
                return await func(self, ctx, *args, **kwargs)
            finally:
                lock.release()

        return wrapper
    return decorator


SHEET_MODE_REFUSALS = {
    "sheet_mode_locked": "The sheet mode can only be changed while the hunt has no puzzles or groups",
    "files_mode_no_solved_sheet": ("A solved puzzles sheet can only be turned on while the hunt's "
                                   "sheet mode is `tabs`"),
    "gsheet_unavailable": "Google Sheets is not available right now",
    "bad_sheet_mode": "Sheet mode must be `tabs`, `files` or `groups`",
}


# `!mp Name sheet=<group>`: the group whose spreadsheet the new target's sheet
# goes into, for the length of that one command (read by _create_one_group, so
# a single create and a list of names both get it). None: a sheet of its own.
_NEW_TARGET_SHEET_GROUP: "contextvars.ContextVar" = contextvars.ContextVar(
    "new_target_sheet_group", default=None)


def split_sheet_option(arg: str) -> "tuple[str, str | None]":
    """`Big Top sheet=Plum` -> ("Big Top", "Plum"); no option -> (arg, None).
    The option is the LAST ` sheet=` in the text and runs to its end (a group
    name may have spaces; quotes around it are dropped), so it goes after the
    name or the list of names. A bare `sheet=` gives ""."""
    lowered = arg.lower()
    at = max(lowered.rfind(" sheet="), 0 if lowered.startswith("sheet=") else -1)
    if at < 0:
        return arg, None
    start = at + (len(" sheet=") if lowered[at] == " " else len("sheet="))
    return arg[:at].rstrip(), arg[start:].strip().strip('"').strip()


def with_hunt_sheet_mutex():
    """Serialize a sheet command that has NO puzzle in context, on its hunt.

    with_puzzle_mutex no-ops without a puzzle ("If not in a puzzle context, just
    run"), so a hunt-level !add_sheet would otherwise run unserialised and two
    people running it at once would race on the Sheets API.

    Stacked BENEATH with_puzzle_mutex on the sheet commands, and deliberately
    inert when there IS a puzzle: exactly one lock is taken either way, so the
    two decorators never both hold and there is no lock-ordering cycle.
    """
    def decorator(func):
        @wraps(func)
        async def wrapper(self, ctx: commands.Context, *args, **kwargs):
            # get_puzzle/get_hunt rather than with_puzzle_mutex's
            # `getattr(ctx, "env", ...)`: nothing in the bot ever sets ctx.env, so
            # that branch is vestigial there, and the cog's own accessors read the
            # same environment cog_before_invoke populated.
            if self.get_puzzle(ctx) is not None:
                return await func(self, ctx, *args, **kwargs)
            hunt = self.get_hunt(ctx)
            if hunt is None:
                # No hunt resolved -- the command will refuse anyway; nothing to
                # serialise on.
                return await func(self, ctx, *args, **kwargs)
            async with hunt_sheet_lock(hunt.id):
                return await func(self, ctx, *args, **kwargs)
        return wrapper
    return decorator


async def _pick_button(ctx, lead, labels, by_name, cancelled, footnote="") -> "int | None":
    """Offer *labels* as buttons; the index of the one clicked, or None when
    cancelled or timed out. A message holds 25 buttons, so past twenty it says
    how to name one instead (*by_name*)."""
    shown = labels[:20]
    view = ChoiceView(ctx.author.id, [
        *((str(i), label[:80], discord.ButtonStyle.primary) for i, label in enumerate(shown)),
        ("cancel", "Cancel", discord.ButtonStyle.secondary)], timeout=60.0)
    more = f"\n…and {len(labels) - len(shown)} more: use {by_name}." if len(labels) > len(shown) else ""
    view.message = await ctx.send(f"{lead}{more}{footnote}"[:1900], view=view,
                                  allowed_mentions=discord.AllowedMentions.none())
    await view.wait()
    if view.value in (None, "cancel"):
        await ctx.send(f":x: Cancelled. {cancelled}")
        return None
    return int(view.value)


async def _send_warnings(ctx, warnings):
    """What a service call that worked could not finish, one line each."""
    if warnings:
        await ctx.send("\n".join(f":warning: {text}" for text in warnings))


class Puzzles(commands.Cog):
    MAX_CHANNELS_PER_CATEGORY = _channels.MAX_CHANNELS_PER_CATEGORY
    MAX_CHANNELS_PER_GUILD = 500
    MAX_CATEGORIES = 50
    GENERAL_CHANNEL_NAME = "general"
    ROLE_REASON = "bot-role"
    PUZZLE_REASON = "bot-puzzle"
    DELETE_REASON = "bot-delete"
    HUNT_REASON = "bot-hunt-general"
    ROUND_REASON = "bot-round"
    SOLVE_CATEGORY = False
    SOLVE_DIVIDER = "———solved———"
    SOLVED_PUZZLES_CATEGORY = "solved"
    # module-level constants (from bot.core.constants), re-exposed as class attributes
    STATUSES = STATUSES
    PRIORITIES = PRIORITIES
    REMINDERS = [
            "Don't forget that Mystery Hunt is a marathon, not a sprint.  Stand up, walk around, eat some fruit, grab a drink.  "
            "You could even consider having some sleep...",
            "PuzzleBot thinks you should have a drink and a break, you wouldn't want to disappoint PuzzleBot would you?",
            "Scarier than the Minnesotan Loon, PuzzleBot commands you to take a break.",
            "Much like Santa, PuzzleBot knows when you've been sleeping and frankly you haven't been doing enough, take a break!",
            "Hydration keeps your brain moist and a moist brain does better thinking, it's also delicious.",
            "Surely you should have eaten something other than snacks and pizza by now?  No?  "
            "What would your mother say?",
            "Look into their eyes, PuzzleBot has no soul, but they can see yours and it hasn't been well fed or rested enough.",
            "The answer to your hint request is that you would have already solved the puzzle by now if you had actually taken a break.",
            "PuzzleBot says to stay hydrated and sleep well. You wouldn't dare to disobey, would you?",
            "PuzzleBot is concerned you might develop deep vein thromboses, so stand up, stretch, walk around...jog?",
            "Don't worry there'll still be lots of puzzles left to solve even if you take a break before that meta is done.  Honestly."
        ]

    def __init__(self, bot):
        self.bot = bot
        from bot.core.puzzle_service import PuzzleService
        from bot.core.notifier import CompositeNotifier, DiscordNotifier
        from bot.core.priority_pins import PriorityPins
        self.priority_pins = PriorityPins(self.bot)
        self.service = PuzzleService(self.bot, notifier=CompositeNotifier(
            [DiscordNotifier(self.bot, priority_pins=self.priority_pins)]))
        self.reminder_index=0
        # The help message the reminder loop posts, built by !start_reminders
        # for its hunt (the loop itself has no ctx to build the links from).
        self.reminder_help = self._reminder_help_message("", "")
        self.environment = {}

    def _refresh_environment(self, ctx, puzzle_id):
        """Re-read the command's puzzle/group/hunt from the database, now that the
        per-puzzle lock is held.

        cog_before_invoke resolves which puzzle a channel maps to -- which is how we
        know which lock to take -- but its snapshot is read BEFORE the lock. Services
        commit the object they are given, field by field, so acting on that snapshot
        clobbers whatever a concurrent bang or web write changed while we were waiting
        (H4). Re-reading here gives the bang edge the same lock-then-read shape the web
        handlers already have (bot/web/actions.py).

        Deliberately scoped to the three DB-backed objects. guild_data is not
        refreshed, and neither are the sheet ids cog_before_invoke pushed into the
        sheets cog from the pre-lock hunt -- a concurrent !use_solved_sheet could
        leave those stale. That command is hunt-level and takes no puzzle lock, so
        this lock could not serialise it anyway.
        """
        env = self.environment.get(ctx.message.id)
        if env is None:
            return
        puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
        if puzzle is None:
            # Deleted while we waited for the lock. Leave the stale object in place;
            # the command's own not-found handling deals with it, and T2's rowcount
            # log will record any write that lands on the missing row.
            return
        env["puzzle"] = puzzle
        if env.get("tag_group") is not None:
            refreshed_group = TagGroupJsonDb.get_by_attr(id=env["tag_group"].id)
            if refreshed_group is not None:
                env["tag_group"] = refreshed_group
        if env.get("hunt") is not None:
            refreshed_hunt = HuntJsonDb.get_by_attr(id=env["hunt"].id)
            if refreshed_hunt is not None:
                env["hunt"] = refreshed_hunt

    @asynccontextmanager
    async def _relock_puzzle(self, ctx, puzzle_id, *, with_minis=False):
        """Take a puzzle's lock again after a prompt run outside it
        (after_puzzle_unlock, L1), re-read the command's environment, and yield
        the puzzle as it is now: None if it was deleted while the user chose.
        The caller re-checks that what the user confirmed still holds.

        ``with_minis``: also every mini's lock, in the one acquisition, for a
        command about to delete them (locks.with_minis_lock_ids)."""
        lock = (puzzles_lock(with_minis_lock_ids(puzzle_id)) if with_minis
                else puzzle_lock(puzzle_id))
        async with lock:
            self._refresh_environment(ctx, puzzle_id)
            yield PuzzleJsonDb.get_by_attr(id=puzzle_id)

    @staticmethod
    def _answers_state(puzzle):
        """What an answer prompt showed: re-checked under the lock afterwards."""
        return (puzzle.solved, puzzle.solution, puzzle.expected_answers)

    async def cog_load(self):
        # Awaited: extensions load before the dashboard opens and before Discord
        # connects, so no priority can change before it is noted.
        await self.priority_pins.seed()

    @commands.Cog.listener()
    async def on_ready(self):
        print(f"{type(self).__name__} Cog ready.")
        # Once per process (on_ready also fires on a reconnect). Scheduled, not
        # awaited: it calls Sheets, and must not hold this listener up.
        if not getattr(self, "_stranded_minis_checked", False):
            self._stranded_minis_checked = True
            self._stranded_minis_task = asyncio.get_running_loop().create_task(
                self.service.sync_stranded_minis())
            # sheet_files is derived from the hunts' and puzzles' columns: put
            # right anything a restart or a failed write left out of step.
            self._sheet_files_task = asyncio.get_running_loop().create_task(
                self.service.sync_all_sheet_files())
            self._reference_tabs_task = asyncio.get_running_loop().create_task(
                self.service.record_reference_pages())

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        """Out-of-band deletions (a user hand-deleting a puzzle channel or a
        whole bot-managed category) hit none of the service-side consolidation
        triggers — catch them here. A deleted CATEGORY leaves a dangling join
        row, so trigger on the category itself; a deleted channel shrinks its
        parent category. Bot-initiated deletions land here too, but duplicate
        triggers are cheap no-ops (idempotent, serialised on layout_lock).
        Threads don't fire this event."""
        try:
            if isinstance(channel, discord.CategoryChannel):
                category_layout.maybe_consolidate_category(channel.guild, channel)
            elif getattr(channel, "category", None) is not None:
                category_layout.maybe_consolidate_category(
                    channel.guild, channel.category)
        except Exception:
            logger.exception(
                "on_guild_channel_delete: consolidation trigger failed for %s",
                getattr(channel, "id", "?"))

    async def cog_before_invoke(self, ctx):
        """For separating commands use ctx.message.id"""
        """For logging ctx.author.name and ctx.message.content"""
        """Before command invoked setup puzzle objects and channel type"""
        # First, so the lookups below are attributed to this guild (set_current
        # later adds the hunt).
        usage.set_guild(ctx.guild)
        guild = None
        guild_data = None
        channel_type = None
        hunt = None
        tag_group = None
        puzzle = None
        gsheet_cog = None
        assert ctx.guild is not None  # hunt commands run inside guilds; DMs have no hunt context
        guild = ctx.guild
        guild_data = GuildSettingsDb.get(ctx.guild.id)

        if isinstance(ctx.channel, discord.Thread):
            # Mini-puzzle thread: resolve directly by thread snowflake, no category needed.
            puzzle = PuzzleJsonDb.get_by_attr(channel_id=ctx.channel.id)
            if puzzle:
                channel_type = 'Puzzle'
                hunt = HuntJsonDb.get_by_attr(id=puzzle.hunt_id)
                # Upgrade the type when the thread's puzzle is a group's target so !info
                # treats it as a meta, mirroring the category path below.
                target_group = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
                if target_group:
                    channel_type = target_group.type
                    tag_group = target_group
                else:
                    for tag_id in puzzle.tags:
                        r = TagGroupJsonDb.get_by_attr(id=tag_id)
                        if r:
                            tag_group = r
                            break
            else:
                channel_type = 'Guild'
        else:
            # Guild channels only past here (threads handled above); DM-ish channel
            # classes have no .category. Top-level channels have category None.
            channel_category: Optional[discord.CategoryChannel] = getattr(ctx.channel, "category", None)
            channel_type = GuildSettingsDb.get_channel_type(ctx.channel.id)
            if channel_type is None and channel_category is not None:
                channel_type = GuildSettingsDb.get_channel_type(channel_category.id)
            if channel_type is None:
                channel_type = "Guild"
            if channel_type == 'Hunt':
                hunt = HuntJsonDb.get_by_attr(channel_id=ctx.channel.id,)
            if channel_type == 'Group':
                # A group's chat answers for its own group, wherever it sits;
                # any other channel for the group owning its category.
                tag_group = self._tag_group_for_channel(ctx.channel)
                if tag_group:
                    channel_type = tag_group.type
                    hunt = HuntJsonDb.get_by_attr(id=tag_group.hunt_id)
                    # Only the target's OWN channel resolves as the target. A
                    # targeted group may keep its general chat (make_group_target),
                    # and that chat is the group's channel: resolving it as the
                    # target made !solve or !convert_to_metapuzzle typed there act
                    # on the meta. The chat gets puzzle None + the group's type.
                    if tag_group.target_puzzle_id:
                        target = PuzzleJsonDb.get_by_attr(id=tag_group.target_puzzle_id)
                        if target is not None and target.channel_id == ctx.channel.id:
                            puzzle = target
            if channel_type == 'Puzzle':
                puzzle = PuzzleJsonDb.get_by_attr(channel_id=ctx.channel.id,)
                # Check if we've actually got the metapuzzle for a group and set the right channel type if so
                # Otherwise grab the group from the category
                if puzzle:
                    tag_group = self._group_for_puzzle_channel(puzzle, ctx.channel)
                    if tag_group and tag_group.target_puzzle_id == puzzle.id:
                        channel_type = tag_group.type
                    hunt = HuntJsonDb.get_by_attr(id=puzzle.hunt_id)
        print (f"Channel type: {channel_type}")
        # Attribute the rest of this command's DB/Google/Discord work to its hunt.
        usage.set_current(guild=guild, hunt=hunt)
        gsheet_cog = self.bot.get_cog("GoogleSheets")
        if gsheet_cog is not None:
            gsheet_cog.set_notify_channel(ctx.channel)
            if hunt is not None:
                gsheet_cog.set_spreadsheet_id(hunt.google_sheet_id)
                gsheet_cog.set_solved_sheet_id(hunt.solved_sheet_id)
        self.environment[ctx.message.id] = {'channel_type': channel_type,
                                            'hunt': hunt,
                                            'tag_group': tag_group,
                                            'puzzle': puzzle,
                                            'guild': guild,
                                            'guild_data': guild_data,
                                            'gsheet_cog': gsheet_cog}

    async def cog_after_invoke(self, ctx):
        """Drop the command's cached environment.

        Deliberately does NOT commit. It used to write puzzle, tag_group, hunt and
        guild_data after every command, whether or not anything changed -- which
        re-wrote every field of a possibly stale snapshot (H4), and, because
        discord.py calls this from a `finally`, persisted the partial mutation of a
        command that raised partway through. Every mutating path commits its own
        write: the service does it for command flows, and the one in-cog mutation
        (hunt.solved_sheet_id) commits explicitly at its own call site.
        """
        self.environment.pop(ctx.message.id, None)

    async def group_code_autocomplete(
            self,
            interaction: discord.Interaction,
            current: str,
    ) -> list[app_commands.Choice[str]]:
        # Pull valid rounds/metas from DB. Resolve the owning group through the
        # shared fallback (_tag_group_for_channel handles overflow/solved categories
        # via the join table, threads, and null-category contexts); return []
        # when the context can't be resolved so the autocomplete never raises.
        channel = interaction.channel
        tag_group = self._tag_group_for_channel(channel)
        if tag_group is None:
            return []
        # hunt_id param's `str` type comes from its vestigial "*" default; real ids are ints.
        rounds = TagGroupJsonDb.get_all(tag_group.hunt_id)
        rounds_sorted = sorted(
            rounds,
            key=lambda r: (
                r.solve_time is not None,  # False (unsolved) first, True (solved) last
                -(r.start_time.timestamp() if r.start_time else 0.0),  # newest first
            )
        )
        current_lc = (current or "").lower()
        choices: list[app_commands.Choice[str]] = []
        for r in rounds_sorted:
            # filter to only rounds that are metas (meta_code is a 6-char string;
            # non-meta rounds keep the default int 0)
            if not isinstance(r.group_code, str) or len(r.group_code) != 6:
                continue
            # Build a human label. Keep it short-ish.
            label = f"{r.name} ({r.group_code})"
            # Allow searching by name OR meta_code OR id
            haystack = f"{r.name} {r.group_code} {r.id}".lower()
            if current_lc in haystack:
                choices.append(app_commands.Choice(name=label[:100], value=r.group_code))

            if len(choices) >= 25:  # Discord hard limit
                break

        return choices

    async def puzzle_type_autocomplete(
            self,
            interaction: discord.Interaction,
            current: str,
    ) -> list[app_commands.Choice[str]]:
        # puzzle_type is free-form (no fixed vocabulary), so this only *suggests* — the
        # user can still submit any text. Offer the types already used in this hunt first
        # (the team's real vocabulary), then common defaults not already present.
        defaults = ["Crossword", "Logic", "Cryptic", "Wordplay", "Meta",
                    "Word Search", "Cipher", "Image", "Audio", "Physical"]
        suggestions = defaults
        try:
            channel = interaction.channel
            # Non-text/category-less contexts fall through to the except → defaults.
            assert isinstance(channel, discord.TextChannel)
            category = channel.category
            assert category is not None
            tag_group = TagGroupJsonDb.get_by_attr(category_id=category.id)
            assert tag_group is not None
            hunt_id = tag_group.hunt_id
            used = sorted({p.puzzle_type for p in PuzzleJsonDb.get_all_from_hunt(hunt_id) if p.puzzle_type})
            seen = {t.lower() for t in used}
            suggestions = used + [d for d in defaults if d.lower() not in seen]
        except Exception:
            # Autocomplete must never raise (it just shows nothing useful); fall back to defaults.
            pass

        current_lc = (current or "").lower()
        return [
            app_commands.Choice(name=t[:100], value=t)
            for t in suggestions
            if current_lc in t.lower()
        ][:25]

    async def resolve_target_group(self, ctx, meta_code):
        """Resolve `meta_code` to a TagGroupData within the current hunt, or send help and
        return None.

        Forgiving counterpart to the slash autocomplete for the bang path: trims/normalises
        input, accepts a group *name* as well as its 6-char code, scopes to the current hunt,
        and replies with an actionable message (disambiguation list / available groups)
        instead of a bare ":x: invalid". Used by feeds / informs / groups_with / remove_from."""
        groups = self._hunt_groups(ctx)
        match = resolve_group(meta_code, groups)
        if match.group:
            return match.group

        def _listing(items):
            return "\n".join(f"• {g.name} (`{g.group_code}`)" for g in items[:10])

        if match.status == "ambiguous":
            await ctx.send(
                f":grey_question: `{meta_code}` matches several groups — be more specific:\n"
                f"{_listing(match.candidates)}")
        elif match.status == "empty":
            await ctx.send(":x: Please supply a group code or name, e.g. `!feeds AB12CD`.")
        else:  # none
            metas = [g for g in groups if isinstance(g.group_code, str) and len(g.group_code) == 6]
            if metas:
                await ctx.send(
                    f":x: No group matches `{meta_code}`. Available groups:\n{_listing(metas)}")
            else:
                await ctx.send(":x: This hunt has no groups to assign to yet.")
        return None

    def _hunt_groups(self, ctx):
        """Every group of the current hunt (none outside one)."""
        hunt = self.get_hunt(ctx)
        return TagGroupJsonDb.get_all(hunt.id) if hunt else []

    async def resolve_group_and_answer(self, ctx, meta_code, answer):
        """`(group, answer)` for a command taking `meta_code [answer]`, or
        `(None, "")` after replying why not.

        An unquoted group name may run into the answer, so
        split_group_and_answer tries each run of leading words as the group:
        `!feeds Ocarina Temple GREY WHALE`, or `!remove_from Act 2` with a
        group "Act 2" (not answer 2). When the words could name several
        groups at different split points, it asks for quotes; when only the
        whole text is ambiguous, resolve_target_group says to be more
        specific. A quoted `meta_code`, a slash invocation (its fields are
        already separate), or words naming no group go to
        resolve_target_group as the group, with the answer as given."""
        if ctx.interaction is not None:
            # A slash command's group and answer are separate fields already.
            split = GroupSplit("quoted")
        else:
            split = split_group_and_answer([meta_code, *answer.split()], self._hunt_groups(ctx))
        if split.status == "ambiguous_whole":
            # No split point in doubt: resolve_target_group's "be more specific".
            group = await self.resolve_target_group(ctx, " ".join([meta_code, *answer.split()]))
            return (group, "") if group else (None, "")
        if split.status == "match":
            return split.group, split.answer
        if split.status == "ambiguous":
            command = ctx.invoked_with or ctx.command.name
            listing = "\n".join(f"• {g.name} (`{g.group_code}`)" for g in split.candidates[:10])
            await ctx.send(
                f":grey_question: That could mean more than one group:\n{listing}\n"
                f'Put the group name in quotes, e.g. `!{command} "<name>" <answer>`.')
            return None, ""
        group = await self.resolve_target_group(ctx, meta_code)
        if not group:
            return None, ""
        return group, answer

    def get_channel_type(self, ctx):
        return self.environment[ctx.message.id]['channel_type'] or None

    def set_channel_type(self, ctx, channel_type):
        self.environment[ctx.message.id]['channel_type'] = channel_type

    def get_hunt(self, ctx):
        if ctx is None:
            return None
        return self.environment[ctx.message.id]['hunt'] or None

    def set_hunt(self, ctx, hunt):
        self.environment[ctx.message.id]['hunt'] = hunt

    def get_tag_group(self, ctx):
        if ctx is None:
            return None
        return self.environment[ctx.message.id]['tag_group'] or None

    def set_tag_group(self, ctx, tag_group):
        self.environment[ctx.message.id]['tag_group'] = tag_group

    def get_puzzle(self, ctx):
        if ctx is None:
            return None
        return self.environment[ctx.message.id]['puzzle'] or None

    def set_puzzle(self, ctx, puzzle):
        self.environment[ctx.message.id]['puzzle'] = puzzle

    def _resolve_group_for_rename(self, ctx):
        """Resolve the group to rename from the current channel, or None.

        Two valid contexts: a regular group's main text channel (channel_type
        'Group'), or a group's TARGET puzzle channel (the resolved tag_group's
        target_puzzle_id matches the current puzzle). Feeder/other channels -> None.
        """
        tag_group = self.get_tag_group(ctx)
        if tag_group is None:
            return None
        puzzle = self.get_puzzle(ctx)
        channel_type = self.get_channel_type(ctx)
        # A plain Group's chat, or a targeted group's kept general chat (no
        # puzzle in context, the channel typed as the group's type).
        if channel_type == "Group" or (puzzle is None and channel_type in GROUP_TYPES):
            return tag_group
        if puzzle is not None and tag_group.target_puzzle_id == puzzle.id:
            return tag_group
        return None

    def _is_displaced_chat(self, group, channel) -> bool:
        """Whether *channel* is *group*'s general chat and sits outside the
        group's categories (a folded group's, or one moved when its category
        went): the category there is not the group's."""
        if group is None or group.chat_channel_id != channel.id:
            return False
        owner = self._category_group(channel)
        return owner is None or owner.id != group.id

    async def _refuse_displaced_chat(self, ctx, command) -> bool:
        """For *command*, which works on every channel of a category: True,
        having said why and what to do instead, when it was typed in a chat
        outside its group's categories."""
        group = self.get_tag_group(ctx)
        if not self._is_displaced_chat(group, ctx.channel):
            return False
        await ctx.send(f":x: {self._displaced_chat_reason(ctx, group, command)} "
                       f"Nothing was changed. {self._displaced_chat_next(ctx, group, command)}")
        return True

    def _displaced_chat_reason(self, ctx, group, command) -> str:
        """Whose category the chat is in, and what *command* would do there."""
        name, category = group.name, ctx.channel.category
        owner = self._category_group(ctx.channel)
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # a group's chat always resolves its hunt
        if owner is not None:
            where = f"{owner.name}'s category"
        elif category is not None and (category.id == hunt.category_id
                                       or self._owner_for_channel(ctx.channel)[0] is not None):
            where = "the hunt's general category"
        else:
            return (f"This chat isn't in a category of {name}'s own, so `!{command}` can't "
                    "be run from it.")
        # !sync cannot say what there is the group's; the archive commands take the lot.
        then = (f"can't tell which puzzles there are {name}'s" if command == "sync"
                else "here would archive everything in it")
        return f"This chat is in {where}, not one of {name}'s own, so `!{command}` {then}."

    def _displaced_chat_next(self, ctx, group, command) -> str:
        """What does work instead of *command* from a displaced chat."""
        name = group.name
        if category_layout.primary_category(ctx.guild, group) is not None:
            return (f"Drag this chat back into {name}'s category, then run `!{command}` "
                    "again.")
        if command == "sync":
            target = (PuzzleJsonDb.get_by_attr(id=group.target_puzzle_id)
                      if group.target_puzzle_id else None)
            channel = ctx.guild.get_channel(target.channel_id) if target else None
            if channel is not None:
                return (f"`!extract_target_to_category` in {channel.mention} gives {name} "
                        "its own category, with this chat; then run `!sync` here.")
            # No meta to extract: one puzzle at a time, with the group's usual tag.
            tag = {"feeds": "feeds", "informs": "informs", "none": "groups_with"}[
                TYPE_DEFAULTS[group.type]["default_edge"]]
            return f"To add a puzzle to {name}, run `!{tag} {group.group_code}` in its channel."
        owner = self._category_group(ctx.channel)
        if owner is None:
            return "To archive just this chat, run `!archive_channel` here."
        chat = group_chat.channel(ctx.guild, owner)
        where = (chat.mention
                 if chat is not None and not self._is_displaced_chat(owner, chat)
                 else "a puzzle's channel here")
        return (f"To archive {owner.name}, run `!archive_group` in {where}; for this chat "
                "alone, run `!archive_channel`.")

    def get_guild(self, ctx):
        if ctx is None:
            return None
        return self.environment[ctx.message.id]['guild'] or None

    def get_guild_data(self, ctx):
        if ctx is None:
            return None
        return self.environment[ctx.message.id]['guild_data'] or None

    def get_gsheet_cog(self, ctx):
        if ctx is None:
            return None
        return self.environment[ctx.message.id]['gsheet_cog'] or None

    def get_puzzle_sheet(self, ctx=None, puzzle: Optional[PuzzleData] = None, hunt: Optional[HuntData] = None):
        """Return the active or solved-puzzles spreadsheet id for a puzzle.

        When *hunt* is not provided (bang path), falls back to environment lookup.
        """
        assert puzzle is not None  # callers always pass it; default is keyword-style only
        if hunt is None:
            hunt = self.get_hunt(ctx)
        assert hunt is not None  # puzzle contexts always resolve their hunt
        return puzzle_location(hunt, puzzle).spreadsheet_id

    def get_additional_sheet_spreadsheet(self, ctx=None, sheet: Optional[AdditionalSheetData] = None, hunt: Optional[HuntData] = None):
        """Return the spreadsheet id THIS additional sheet actually lives on.

        Takes the sheet, not the puzzle. Keyed on puzzle.solved it returned the
        archive whenever the puzzle was solved -- but extras only move there if
        the hunt HAS a solved sheet, and solved_sheet_id defaults to "", so a
        default hunt built 'spreadsheets/d//edit#gid=...' dead links (M15).
        That fallback rule now lives in bot.core.sheet_location. Since 045 the location is recorded per sheet, as get_puzzle_sheet has
        always done for the main tab.
        """
        assert sheet is not None  # callers always pass it; default is keyword-style only
        if hunt is None:
            hunt = self.get_hunt(ctx)
        assert hunt is not None  # puzzle contexts always resolve their hunt
        return additional_sheet_location(hunt, sheet).spreadsheet_id

    @commands.Cog.listener()
    async def on_command_error(self, ctx, error):
        # Unknown command: stay silent rather than dumping an error at the user
        # (people mistype, and other cogs may own the command).
        if isinstance(error, commands.CommandNotFound):
            return
        if isinstance(error, commands.CheckFailure) and str(error) == "PUZZLE_BUSY":
            await ctx.send("⏳ That puzzle is busy running another command. Try again in a moment.")
            return
        # Missing role / permission: 30+ commands are role-gated; show a friendly
        # line instead of a raw MissingAnyRole traceback.
        if isinstance(error, (commands.MissingAnyRole, commands.MissingRole,
                              commands.MissingPermissions, commands.NotOwner)):
            await ctx.send(":no_entry_sign: Sorry, you don't have the role needed to run that command.")
            return
        # Bad / missing arguments: tell the user how the command is meant to be called.
        if isinstance(error, commands.UserInputError):
            usage = f"{ctx.prefix}{ctx.command.qualified_name} {ctx.command.signature}".strip()
            await ctx.send(f":grey_question: Sorry, I couldn't understand that. Usage: `{usage}`")
            return
        # Any other check failure (e.g. wrong channel): keep it short, no traceback.
        if isinstance(error, commands.CheckFailure):
            await ctx.send(":no_entry_sign: You can't run that command here.")
            return
        # Unwrap nested framework wrappers (HybridCommandError -> app_commands
        # CommandInvokeError -> ...) down to the real exception.
        original = error
        while getattr(original, "original", None) is not None:
            original = original.original
        if isinstance(original, HttpError):
            status = getattr(original.resp, "status", None)
            if status == 429:
                await ctx.send("⚠️ Google Sheets is rate-limiting us right now, so your "
                               "change may not have been saved. Please try again in a moment.")
            else:
                await ctx.send("⚠️ Google Sheets returned an error, so your change may not "
                               "have been saved. Please try again shortly.")
            logger.warning("Google Sheets error in command %s: %s", ctx.command, original)
            return
        if isinstance(original, discord.RateLimited):
            await ctx.send("⏳ Discord is rate-limiting this action; please try again in a moment.")
            return
        # Genuinely unexpected: log the full traceback server-side, show the user a
        # short apology rather than a raw exception dump.
        logger.exception("Unhandled error in command %s", ctx.command, exc_info=original)
        await ctx.send(":exclamation: Something went wrong running that command. The error has been logged.")

    async def check_is_bot_channel(self, ctx) -> bool:
        """Check if command was sent to bot channel configured in settings"""
        settings = GuildSettingsDb.get_cached(ctx.guild.id)
        if settings is None or not settings.discord_bot_channel:
            # If no channel is designated, then all channels are fine
            # to listen to commands.
            return True

        if ctx.channel.name == settings.discord_bot_channel:
            # Channel name matches setting (note, channel name might not be unique)
            return True

        await ctx.send(f":exclamation: Most bot commands should be sent to #{settings.discord_bot_channel}")
        return False

    async def check_available_space(self, ctx, required_channels = 0, required_categories = 0):
        # Threads (mini-puzzles) don't count toward channel caps, always have space
        if isinstance(ctx.channel, discord.Thread):
            return True
        # No per-category check here: round and hunt-general categories now
        # auto-split/overflow (category_layout.pick_unsolved_category /
        # move_channel_to_owner) before a single category can actually run out
        # of room, so gating on "the current channel's category is full" would
        # incorrectly block a command auto-split would have handled fine.
        space_available = True
        guild = ctx.guild
        categories = len(guild.categories)
        total_channels = len(guild.channels)
        remaining_channels = self.MAX_CHANNELS_PER_GUILD - total_channels
        remaining_categories = self.MAX_CATEGORIES - categories
        if remaining_channels < required_channels or remaining_categories < required_categories:
            space_available = False
        guild_data = self.get_guild_data(ctx)
        bot_channel = discord.utils.get(ctx.guild.channels, name=guild_data.discord_bot_channel) if guild_data else None
        if bot_channel is None:
            return space_available
        if space_available is False:
            await bot_channel.send(f"@here A command has just failed due to lack of space on the server, there are currently {categories} categories on the server and {total_channels} total channels.")
        else:
            remaining_channels -= required_channels
            remaining_categories -= required_categories
            if remaining_channels <= 10:
                await bot_channel.send(
                    f"@here Server space is getting tight, remaining channel space is {remaining_channels}."
                )
            if remaining_categories <= 2 and required_categories > 0:
                await bot_channel.send(
                    f"@here Server space is getting tight, remaining category space is {remaining_categories}."
                )
        return space_available

    @commands.command(aliases=["h"])
    @is_admin()
    async def hunt(self, ctx, *, arg):
        """*Create a new hunt: its category, general channel and Google sheet.*

        Usage: `!hunt hunt-name:hunt-url[, role-name][, tabs][, voice][, full]`
        Example: `!hunt mystery-2026:https://hunt.example.com`
        Add `, Team A` to gate the hunt behind a role. New hunts get one Google
        spreadsheet per group in a Drive folder; append `, files` for one per
        puzzle, or `, tabs` for a single spreadsheet with a tab per puzzle. Append `, voice` to give
        every new puzzle its own voice channel. Append `, full` for the original
        labelled sheet header (new hunts get the compact one). Run in the bot channel.
        Admins/mods only. Alias: `!h`"""

        if not (await self.check_is_bot_channel(ctx)):
            return

        # Hunts default to one spreadsheet per group; an optional trailing ", files"
        # or ", tabs" token picks another mode. Strip these first so the name:url[, role]
        # parsing below is unaffected. Likewise a trailing ", voice" turns on a
        # voice channel for every puzzle; without it the server default applies.
        sheet_mode = DEFAULT_SHEET_MODE
        voice_per_puzzle = None
        header_style = DEFAULT_HEADER_STYLE
        arg = arg.rstrip()
        while True:
            if arg.lower().endswith(", files"):
                arg, sheet_mode = arg[: -len(", files")].rstrip(), "files"
            elif arg.lower().endswith(", groups"):
                # One spreadsheet per group (sheet engine stage 5).
                arg, sheet_mode = arg[: -len(", groups")].rstrip(), "groups"
            elif arg.lower().endswith(", tabs"):
                arg, sheet_mode = arg[: -len(", tabs")].rstrip(), "tabs"
            elif arg.lower().endswith(", voice"):
                arg, voice_per_puzzle = arg[: -len(", voice")].rstrip(), True
            elif arg.lower().endswith(", full"):
                arg, header_style = arg[: -len(", full")].rstrip(), HEADER_FULL
            else:
                break

        role = None
        if ", " in arg:
            arg, role = arg.split(", ", 1)
        if ":" in arg:
            hunt_name, hunt_url = arg.split(":", 1)
            if HuntJsonDb.check_duplicates(hunt_name, guild_id=ctx.guild.id):
                return await ctx.send(f":exclamation: **Hunt {hunt_name}** already exists, please use a different name")
            new_hunt = await self.create_hunt(ctx, hunt_name, hunt_url, role,
                                              sheet_mode=sheet_mode,
                                              voice_per_puzzle=voice_per_puzzle,
                                              header_style=header_style)
            if new_hunt is None:
                return  # wrapper already messaged (cancelled / no space)
            await ctx.send(
                f":white_check_mark: I've created a new hunt category and channel for {hunt_name}"
            )
            reminder = role_gate.organiser_reminder(ctx.guild)
            if reminder:
                await ctx.send(reminder)
            return

        await ctx.send(f"Unable to parse hunt name {arg}, try using `!h hunt-name:hunt-url`")

    async def create_hunt(self, ctx, hunt_name: str, hunt_url: str, role_name: Optional[str] = None,
                          sheet_mode: str = DEFAULT_SHEET_MODE, voice_per_puzzle: Optional[bool] = None,
                          header_style: str = DEFAULT_HEADER_STYLE):
        if await self.check_available_space(ctx, 5, 2) is False:
            await ctx.send(":x: There is not enough enough space on the server to create a new hunt, please inform the moderators.")
            return None

        settings = self.get_guild_data(ctx)
        # No dialog here, so the server's last team name is saved as it is; the
        # hunt pin shows it, and !set_team fixes a wrong one.
        team_name = HuntJsonDb.latest_team_name(settings.id) if settings else None
        confirm_existing = False
        while True:
            try:
                new_hunt = await self.service.create_hunt(
                    ctx.guild,
                    name=hunt_name,
                    url=hunt_url,
                    start_timestamp=0,
                    role_name=role_name,
                    sheet_mode=sheet_mode,
                    voice_per_puzzle=voice_per_puzzle,
                    header_style=header_style,
                    guild_id=settings.id if settings else 0,
                    creator=ctx.author,
                    confirm_existing_role=confirm_existing,
                    team_name=team_name,
                )
                break
            except RuntimeError as exc:
                if "existing_role_confirm" in str(exc) and not confirm_existing:
                    if not await self._confirm_reuse_role(ctx, role_name):
                        await ctx.send(":x: Cancelled — no hunt created.")
                        return None
                    confirm_existing = True
                    continue
                raise

        text_channel = self.bot.get_channel(new_hunt.channel_id)
        from bot.core.notifier import DiscordNotifier
        await DiscordNotifier(self.bot).welcome(ctx.guild, new_hunt, channel=text_channel)

        if role_name and not new_hunt.role_id:
            await ctx.send(
                f":warning: Created the hunt, but couldn't gate it to **{role_name}** "
                f"— it's open (ungated). Fix the role in Discord, then re-gate."
            )
        return new_hunt

    @commands.command()
    @is_admin()
    async def set_hunt_role(self, ctx, *, arg):
        """*Set or change a hunt's team role (web + Discord).*

        Usage: `!set_hunt_role hunt-name, role-name`. Admins/mods only; run in
        the bot channel. On an open hunt a new role is made if none has that
        name; a hunt that already has a role only moves to an existing one."""
        if not (await self.check_is_bot_channel(ctx)):
            return
        if ", " not in arg:
            return await ctx.send("Usage: `!set_hunt_role hunt-name, role-name`")
        hunt_name, role_name = (part.strip() for part in arg.split(", ", 1))
        if not hunt_name or not role_name:
            return await ctx.send("Usage: `!set_hunt_role hunt-name, role-name`")
        hunt = HuntJsonDb.get_by_name_for_guild(hunt_name, ctx.guild.id)
        if hunt is None:
            return await ctx.send(f":x: No hunt named **{hunt_name}** in this server.")

        if hunt.archived:
            return await ctx.send(f":x: **{hunt.name}** is archived. Unarchive it first.")

        if hunt.role_id:
            return await self._change_hunt_role(ctx, hunt, role_name)

        confirm_existing = False
        while True:
            try:
                failed = await self.service.set_hunt_role(
                    ctx.guild, hunt, role_name=role_name,
                    requester=ctx.author, confirm_existing_role=confirm_existing,
                )
                break
            except RuntimeError as exc:
                s = str(exc)
                if "already_gated" in s:
                    return await ctx.send(f":x: **{hunt.name}** already has a role.")
                if "existing_role_confirm" in s and not confirm_existing:
                    if not await self._confirm_reuse_role(ctx, role_name):
                        return await ctx.send(":x: Cancelled.")
                    confirm_existing = True
                    continue
                if s == "role_is_admin":
                    return await ctx.send(self._admin_role_refusal(role_name))
                if "role_not_applied" in s:
                    return await ctx.send(
                        f":x: Couldn't gate to **{role_name}** — the role couldn't "
                        f"be made visible (are you addable to it?)."
                    )
                raise

        msg = f":white_check_mark: Gated **{hunt.name}** behind **{role_name}**."
        if failed:
            msg += f"\n:warning: These weren't updated: {', '.join(failed)}"
        await ctx.send(msg)

    @staticmethod
    def _admin_role_refusal(role_name):
        return (f":x: **{role_name}** is an admin role: everyone who clicks Join in the "
                "lobby would become an admin.")

    async def _change_hunt_role(self, ctx, hunt, role_name):
        """!set_hunt_role on a hunt that has a role: an existing role only, so a
        typo can't create one. Naming the current role repairs its channels."""
        role = discord.utils.get(ctx.guild.roles, name=role_name)
        if role is None:
            return await ctx.send(
                f":x: No role called **{role_name}**. To change a hunt's role, make "
                f"the role first and give its exact name.")
        try:
            failed = await self.service.regate_hunt(
                ctx.guild, hunt, role_id=role.id, actor=ctx.author)
        except RuntimeError as exc:
            reasons = {
                "role_not_allowed": f"**{role_name}** can't be used as a team role.",
                "role_empty": f"Nobody is in **{role_name}** and you couldn't be added to it.",
            }
            if str(exc) == "role_is_admin":
                return await ctx.send(Puzzles._admin_role_refusal(role_name))
            if str(exc) not in reasons:
                raise
            return await ctx.send(f":x: {reasons[str(exc)]}")
        msg = f":white_check_mark: **{hunt.name}** is now gated to **{role_name}**."
        if failed:
            msg += (f"\n:warning: These weren't updated: {', '.join(failed)}. "
                    "Run the same command again to finish the change.")
        await ctx.send(msg)

    @commands.hybrid_command(
        aliases=["set_to_archive"],
        description="Use a separate 'solved puzzles sheet' for solved feeders (admin only)",
    )
    @is_admin()
    @with_hunt_sheet_mutex()
    async def use_solved_sheet(self, ctx):
        """*Use a separate 'solved puzzles sheet' to hold solved puzzles, metapuzzles included.*

        Usage: `!use_solved_sheet`
        Example: `!use_solved_sheet`
        Run in the main Hunt channel. Admins/mods only."""
        if self.get_channel_type(ctx) != "Hunt":
            await ctx.send(":x: This command must be done from the main Hunt channel")
            return

        hunt = self.get_hunt(ctx)
        assert hunt is not None  # Hunt channel checked above

        # One seam with the web route (C7). The decorator above holds
        # hunt_sheet_lock, which is what makes the exists-check and the create
        # atomic; the service stays lock-free per the bot/core convention.
        try:
            await self.service.create_hunt_solved_sheet(hunt)
        except RuntimeError as exc:
            if str(exc) == "solved_sheet_exists":
                await ctx.send(":x: This hunt is already using a solved puzzles sheet")
            elif str(exc) == "files_mode_no_solved_sheet":
                await ctx.send(f":x: {SHEET_MODE_REFUSALS['files_mode_no_solved_sheet']}")
            else:
                await ctx.send(":x: Could not create the solved puzzles sheet")
            return

        await ctx.send(":white_check_mark: The hunt has been set to use a solved puzzles sheet")
        await self.info(ctx, update=True)
        return


    @commands.command()
    @is_admin()
    @with_hunt_sheet_mutex()
    async def sheet_mode(self, ctx, mode: Optional[str] = None):
        """*Show or change how the hunt's new Google sheets are laid out (admin only).*

        Usage: `!sheet_mode [tabs|files|groups]`
        Example: `!sheet_mode groups`
        `tabs` keeps one spreadsheet with a tab per puzzle; `files` gives each puzzle its
        own spreadsheet in a Drive folder; `groups` gives each group one spreadsheet, with
        its puzzles as tabs. With no argument, shows the current mode.
        It can be changed at any time. The mode only decides what happens next: every
        sheet that already exists stays where it is, with the same link.
        Run in the main Hunt channel. Admins/mods only."""
        if self.get_channel_type(ctx) != "Hunt":
            await ctx.send(":x: This command must be done from the main Hunt channel")
            return
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # Hunt channel checked above
        if mode is None:
            await ctx.send(f"This hunt uses sheet mode **{hunt.sheet_mode}**.")
            return
        mode = mode.lower()
        if mode not in SHEET_MODES:
            await ctx.send(":x: Sheet mode must be `tabs`, `files` or `groups`")
            return
        settings = GuildSettingsDb.get(ctx.guild.id)
        parent_id = (getattr(settings, "drive_parent_id", "") or None)
        try:
            await self.service.set_sheet_mode(hunt, mode, guild_parent_id=parent_id)
        except RuntimeError as exc:
            await ctx.send(f":x: {SHEET_MODE_REFUSALS.get(str(exc), 'Could not change the sheet mode')}")
            return
        await ctx.send(f":white_check_mark: This hunt now uses sheet mode **{mode}**. "
                       f"Sheets that already exist stay where they are.")
        # Re-pin the welcome: files mode adds the Drive folder link, tabs drops it.
        await self.service.notifier.refresh_info(ctx.guild, hunt)

    async def _set_hunt_complete(self, ctx, complete: bool):
        if self.get_channel_type(ctx) != "Hunt":
            await ctx.send(":x: This command must be done from the main Hunt channel",
                           allowed_mentions=discord.AllowedMentions.none())
            return
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # Hunt channel checked above
        try:
            outcome = await multi_team.set_complete(self.bot, hunt, complete)
        except multi_team.MultiTeamRefused as exc:
            await ctx.send(f":x: {exc}", allowed_mentions=discord.AllowedMentions.none())
            return
        except Exception:
            logger.exception("set_complete(%s) failed for hunt %s", complete, hunt.id)
            await ctx.send(":x: Couldn't update the hub channels \u2014 the error has been logged.",
                           allowed_mentions=discord.AllowedMentions.none())
            return
        await ctx.send(outcome.message, allowed_mentions=discord.AllowedMentions.none())

    @commands.command()
    @is_admin()
    async def hunt_complete(self, ctx):
        """*Mark this team as finished in its multi-team hunt (admin only).*

        Usage: `!hunt_complete`
        Example: `!hunt_complete`
        Gives this team's hub role access to the finishers channel on the hub and
        announces the finish there. Does nothing if the team is already marked.
        Run in the main Hunt channel of a team server. Admins/mods only."""
        await self._set_hunt_complete(ctx, True)

    @commands.command()
    @is_admin()
    async def hunt_not_complete(self, ctx):
        """*Undo marking this team as finished in its multi-team hunt (admin only).*

        Usage: `!hunt_not_complete`
        Example: `!hunt_not_complete`
        Removes this team's hub role from the finishers channel on the hub.
        Does nothing if the team isn't marked finished.
        Run in the main Hunt channel of a team server. Admins/mods only."""
        await self._set_hunt_complete(ctx, False)

    @commands.command(aliases=["p"])
    @with_puzzle_mutex(wait=True)
    async def puzzle(self, ctx, *, arg):
        """*Create a new puzzle channel and Google sheet in the current group/hunt.*

        Usage: `!puzzle puzzle-name`
        Example: `!puzzle clueless-crossword`
        Run in the hunt or group you want the puzzle to belong to. Alias: `!p`
        In a mini's thread it asks whether you meant a new mini of that puzzle
        or a puzzle in the group.
        Several at once: `!p Alpha, Beta, Gamma` shows the list back and asks
        before creating them (or the whole line as one name).

        Delegates to PuzzleService.create_puzzle (Phase 5 strangle).
        Bang-edge duplicate check + ctx.send ack stay at this level.
        """
        puzzle_name = arg
        hunt = self.get_hunt(ctx)

        if hunt is None:
            return await ctx.send(":x: I can't tell which hunt this is — run this in a hunt channel.")

        env = self.environment.get(ctx.message.id)
        round_data = env.get("tag_group") if env else None
        # `!p A, B, C`: a list is shown back and confirmed before anything is made.
        parsed = split_names(arg)
        if not parsed.is_list:
            # One name: as typed, or a quoted name with a comma, without its quotes.
            puzzle_name = parsed.single

        # In a mini's thread the new puzzle could be a mini of the same parent or
        # an ordinary puzzle in the group: ask before anything is created.
        here = self.get_puzzle(ctx)
        parent = (PuzzleJsonDb.get_by_attr(id=here.mini_of)
                  if here is not None and here.mini_of is not None else None)
        if parent is not None:
            # "The group": the one `!p` typed in the PARENT's channel would use,
            # never a hidden Minimeta group (no ordinary puzzle goes in one).
            parent_channel = ctx.guild.get_channel(parent.channel_id) if parent.channel_id else None
            group = (self._group_for_puzzle_channel(parent, parent_channel)
                     if parent_channel is not None else None)
            if group is not None and group.type == MINIMETA_GROUP_TYPE:
                group = self._category_group(parent_channel)
            if group is not None and group.type == MINIMETA_GROUP_TYPE:
                group = None
            if parsed.is_list:
                return await self._puzzle_list_cmd(ctx, hunt, group, parsed, mini_parent=parent)
            return await self._ask_mini_or_puzzle(ctx, hunt, parent, group, puzzle_name)
        if parsed.is_list:
            return await self._puzzle_list_cmd(ctx, hunt, round_data, parsed)
        await self._create_puzzle_in_group(ctx, hunt, round_data, puzzle_name)

    async def _ask_mini_or_puzzle(self, ctx, hunt, parent, round_data, puzzle_name):
        """`!p name` in a mini's thread: a new mini of *parent*, or a puzzle in the
        group `!p` would create it in from here. The prompt runs after the command's
        lock on this thread is released; "New mini" takes *parent*'s lock."""
        group_text = f"a puzzle in **{round_data.name}**" if round_data is not None else "an ordinary puzzle"
        group_label = "Puzzle in the group" if round_data is not None else "Ordinary puzzle"

        async def prompt_then_create():
            view = ChoiceView(ctx.author.id, [
                ("mini", "New mini", discord.ButtonStyle.success),
                ("group", group_label, discord.ButtonStyle.primary),
                ("cancel", "Cancel", discord.ButtonStyle.secondary),
            ])
            view.message = await ctx.send(
                f"Did you mean a new mini of **{parent.name}**, or {group_text}?", view=view)
            await view.wait()
            if view.value == "mini":
                async with puzzle_lock(parent.id):
                    fresh = PuzzleJsonDb.get_by_attr(id=parent.id)
                    if fresh is None:
                        await ctx.send(":x: This puzzle no longer exists \u2014 nothing created.")
                        return
                    await self._add_mini_to(
                        ctx, fresh, puzzle_name,
                        refresh_pin=lambda: self.web_refresh_info(ctx.guild, hunt, fresh))
            elif view.value == "group":
                await self._create_puzzle_in_group(ctx, hunt, round_data, puzzle_name)
            else:
                await ctx.send(":x: Cancelled.")

        await after_puzzle_unlock(prompt_then_create)

    async def _create_puzzle_in_group(self, ctx, hunt, round_data, puzzle_name):
        """Create an ordinary puzzle in *round_data* (None: the hunt). The body of `!p`."""
        # Serialize check+create per hunt, exactly as POST /hunts/<uid>/puzzles
        # does: create_puzzle takes no lock of its own (bot/core is lock-free by
        # convention) and awaits Sheets and Discord for seconds between the check
        # and the INSERT, so two near-simultaneous !p's would otherwise both pass
        # the check and each create a same-named puzzle.
        #
        # Nested under with_puzzle_mutex when this runs in a round channel (the
        # group's target is in context). That is a strict one-way order —
        # puzzle lock -> hunt_create_lock -> layout_lock/rollup_lock — with no
        # path taking a puzzle lock while holding hunt_create_lock, so it adds
        # no cycle (see hunt_create_lock's docstring in bot/core/locks.py).
        #
        # A channel-name clash is asked about OUTSIDE the lock (a 30s prompt must
        # not block every other create in the hunt): the first pass asks, and
        # on Accept a second pass re-runs the checks and creates with -N.
        mode = "ask"
        while True:
            status, detail = await self._create_one_puzzle(
                ctx, hunt, round_data, puzzle_name, mode)
            if status != "clash":
                break
            if not await self._confirm_channel_suffix(ctx, detail, "created"):
                return
            mode = "suffix"
        if status != "created":
            await ctx.send(self._PUZZLE_NOT_CREATED[status].format(name=puzzle_name))

    # What `!p` replies when a puzzle was not created, by _create_one_puzzle status.
    _PUZZLE_NOT_CREATED = {
        "duplicate": (":exclamation: Puzzle **{name}** already exists in this "
                      "hunt, please use a different name"),
        "no_space": (":x: There is no free channel to create this puzzle, please inform "
                     "the moderators."),
        "failed": ":x: Failed to create puzzle (server full?).",
        "sheet_failed": (":x: Couldn't create the puzzle's Google sheet, so the puzzle was "
                         "not created. Please try again shortly."),
    }
    # The same reasons, as they read beside a name in a list's report.
    _PUZZLE_LIST_REASON = {
        "duplicate": "already exists",
        "no_space": "no free channel on the server",
        "failed": "could not be created (server full?)",
        "sheet_failed": "its Google sheet could not be created",
    }

    async def _create_one_puzzle(self, ctx, hunt, round_data, puzzle_name, mode):
        """One check-and-create under the hunt's create lock. Returns
        ("created", puzzle), ("clash", ChannelNameClash) (only with mode "ask";
        nothing was written), or ("duplicate" | "no_space" | "failed" |
        "sheet_failed", None). Says nothing itself: `!p` and a list report it
        differently."""
        from bot.core.notifier import DiscordNotifier

        async with hunt_create_lock(hunt.id):
            if PuzzleJsonDb.check_duplicates_in_hunt(puzzle_name, hunt.id):
                return "duplicate", None
            if await self.check_available_space(ctx, 1) is False:
                return "no_space", None
            try:
                puzzle = await self.service.create_puzzle(
                    ctx.guild, hunt, round_data, puzzle_name,
                    is_meta=False, notifier=DiscordNotifier(self.bot),
                    on_channel_clash=mode,
                )
            except ChannelNameClash as exc:
                return "clash", exc
            except RuntimeError:
                return "failed", None
            except HttpError:
                # The sheet is made before the channel, so nothing was created.
                logger.exception("!puzzle: sheet creation failed for %s", puzzle_name)
                return "sheet_failed", None
        return "created", puzzle

    # --- name lists (docs/superpowers/specs/2026-12-13-name-lists-design.md) ---

    @staticmethod
    def _shown(name, limit=60):
        """A name as shown in a list prompt or report: bold, cut if very long."""
        return f"**{name if len(name) <= limit else name[:limit - 1] + chr(0x2026)}**"

    async def _confirm_name_list(self, ctx, parsed: NameList, *, noun, notes=None,
                                 skip=(), choices=None, warning=None):
        """Show a typed list back and ask before anything is created (user,
        2026-12-13: "Confirm the list definitely"). Always offers the whole line
        as ONE name too, because a name may contain a comma. Returns the chosen
        key: "list", "one", one of *choices*' keys, or None (cancelled, timed out
        or refused here, after saying so).

        *notes*: {name: text} shown beside a name ("already exists, will be
        skipped"). A name in *skip* is listed but not counted. *choices*: the
        buttons for the list reading, as (key, label-with-{n}) pairs, when
        "Create {n}" is not the only one (`!p` in a mini's thread). *warning*:
        a line about the whole list (it will not all fit on the server)."""
        notes = notes or {}
        if parsed.too_many:
            await ctx.send(
                f":x: That is {len(parsed.names)} names, and I create at most {MAX_NAMES} "
                "from one line. Nothing was created.")
            return None
        count = len([n for n in parsed.names if n not in skip])
        plural = noun if count == 1 else f"{noun}s"
        lines = [f"Create {count} {plural}?"]
        for name in parsed.names:
            note = notes.get(name)
            lines.append(f"\u2022 {self._shown(name)}" + (f" \u2014 {note}" if note else ""))
        if parsed.repeats:
            lines.append("Listed twice, kept once: "
                         + ", ".join(self._shown(n) for n in parsed.repeats) + ".")
        if warning:
            lines.append(warning)
        lines.append(f"Or is the whole line one name? {self._shown(parsed.raw.strip(), 100)}")
        buttons = []
        if count:
            for key, label in (choices or [("list", "Create {n}")]):
                buttons.append((key, label.format(n=count), discord.ButtonStyle.success))
        buttons.append(("one", f"One {noun} with the whole name", discord.ButtonStyle.primary))
        buttons.append(("cancel", "Cancel", discord.ButtonStyle.secondary))
        view = ChoiceView(ctx.author.id, buttons)
        view.message = await ctx.send("\n".join(lines)[:1900], view=view)
        await view.wait()
        if view.value in (None, "cancel"):
            await ctx.send(":x: Cancelled. Nothing was created.")
            return None
        return view.value

    def _list_report(self, noun, made, missed):
        """The one reply after a list ran: what was made, and what was not and
        why (a failure part-way never stops the rest). *made*: display strings;
        *missed*: (name, reason) pairs."""
        lines = []
        if made:
            plural = noun if len(made) == 1 else f"{noun}s"
            lines.append(f":white_check_mark: Created {len(made)} {plural}: " + ", ".join(made) + ".")
        if missed:
            lines.append(":x: Not created: " + "; ".join(
                f"{self._shown(name)} ({reason})" for name, reason in missed) + ".")
        return "\n".join(lines)[:1900] if lines else ":x: Nothing was created."

    async def _create_puzzles_from_list(self, ctx, hunt, round_data, names):
        """Create each of *names* as an ordinary puzzle, one after another (each
        takes the hunt's create lock in turn, as a single `!p` does), then send
        one report. A channel name taken by then gets the next free -N."""
        made, missed = [], []
        for name in names:
            status, detail = await self._create_one_puzzle(ctx, hunt, round_data, name, "suffix")
            if status == "created":
                made.append(f"{self._shown(name)} <#{getattr(detail, 'channel_id', 0)}>")
            else:
                missed.append((name, self._PUZZLE_LIST_REASON.get(status, "could not be created")))
        await ctx.send(self._list_report("puzzle", made, missed))

    async def _create_minis_from_list(self, ctx, parent, names, *, refresh_pin):
        """Create each of *names* as a mini of *parent*, one after another, under
        the parent's lock the caller holds; refresh the pinned mini list once."""
        made, missed = [], []
        for name in names:
            mini, refusal = await self._create_one_mini(ctx, parent, name)
            if mini is not None:
                made.append(f"{self._shown(name)} <#{mini.channel_id}>")
            else:
                missed.append((name, refusal))
        if made:
            await refresh_pin()
        await ctx.send(self._list_report("mini", made, missed))

    async def _puzzle_list_cmd(self, ctx, hunt, round_data, parsed: NameList, *,
                               mini_parent=None):
        """`!p A, B, C`: confirm the list, then create each. In a mini's thread
        (*mini_parent* set) the one prompt also asks whether they are new minis of
        that puzzle or puzzles in the group, for all of them. The prompt runs
        after the command's puzzle lock is released (L1)."""
        guild = ctx.guild
        here = self.get_puzzle(ctx)
        here_id = here.id if here is not None else None
        notes, skip = {}, set()
        for name in parsed.names:
            if PuzzleJsonDb.check_duplicates_in_hunt(name, hunt.id):
                notes[name] = "already exists, will be skipped"
                skip.add(name)
                continue
            clash = self.service.channel_clash_for(guild, hunt, round_data, name)
            if clash is not None:
                notes[name] = f"its channel will be named `{clash.suggested}`"
        choices = None
        if mini_parent is not None:
            where = (f"in {round_data.name}" if round_data is not None else "(ordinary)")
            choices = [("minis", "{n} new minis of " + mini_parent.name[:40]),
                       ("list", "{n} puzzles " + where[:40])]

        async def prompt_then_create():
            choice = await self._confirm_name_list(
                ctx, parsed, noun="puzzle", notes=notes, skip=skip, choices=choices)
            if choice is None:
                return
            wanted = [n for n in parsed.names if n not in skip]
            if choice == "one":
                whole = parsed.raw.strip()
                if mini_parent is not None:
                    return await self._ask_mini_or_puzzle(ctx, hunt, mini_parent, round_data, whole)
                return await self._create_puzzle_in_group(ctx, hunt, round_data, whole)
            if choice == "minis":
                assert mini_parent is not None      # the button is only offered in a mini's thread
                async with puzzle_lock(mini_parent.id):
                    fresh = PuzzleJsonDb.get_by_attr(id=mini_parent.id)
                    if fresh is None:
                        await ctx.send(":x: This puzzle no longer exists \u2014 nothing created.")
                        return
                    # A name another mini of this puzzle has is refused by the
                    # create itself, and the report says so.
                    await self._create_minis_from_list(
                        ctx, fresh, parsed.names,
                        refresh_pin=lambda: self.web_refresh_info(guild, hunt, fresh))
                return
            if mini_parent is None and here_id is not None:
                # As a single `!p` in a group's channel: under that puzzle's lock.
                async with self._relock_puzzle(ctx, here_id):
                    await self._create_puzzles_from_list(ctx, hunt, round_data, wanted)
            else:
                await self._create_puzzles_from_list(ctx, hunt, round_data, wanted)

        await after_puzzle_unlock(prompt_then_create)

    # --- legacy create twins removed (Phase 5 strangle) ---

    @commands.hybrid_command(description="Rebuild meta roll-up sheets (organiser only)")
    @is_organiser()
    async def rebuild(self, ctx):
        """*Rebuild meta roll-up sheets from the current puzzle data.*

        In a group's channel rebuilds just that group's meta; run anywhere else
        in the hunt it rebuilds every meta, and the table of every puzzle with
        minis that is not a meta.
        Usage: `!rebuild`
        Example: `!rebuild`
        Organisers/admins only."""
        hunt = self.get_hunt(ctx)
        if hunt is None:
            await ctx.send(":x: I can't tell which hunt this is — run this in a hunt channel.")
            return
        # Targeted: if this channel's category is a meta round, rebuild only that one.
        target = None
        candidate = self._tag_group_for_channel(ctx.channel)
        if candidate is not None and candidate.target_puzzle_id:
            target = candidate
        rounds = [target] if target is not None else [
            r for r in TagGroupJsonDb.get_all(hunt.id) if r.target_puzzle_id
        ]

        ok = 0
        failed = []
        for target_group in rounds:
            try:
                await self.service.refresh_target(hunt, target_group)
                ok += 1
            except Exception:
                logger.exception("!rebuild: refresh failed for group %s", target_group.id)
                failed.append(target_group.group_code or target_group.name or str(target_group.id))
        parents = []
        if target is None:
            # Hunt-wide: a puzzle with minis that is no visible group's target
            # has its table on its hidden group, which get_all never lists.
            parents, parent_failures = await self.service.refresh_parent_rollups(
                hunt, what="!rebuild")
            ok += len(parents) - len(parent_failures)
            failed += [parent.name or str(parent.id) for parent, _ in parent_failures]
        if not rounds and not parents:
            await ctx.send(":information_source: No meta sheets to rebuild in this hunt.")
            return

        msg = f":white_check_mark: Rebuilt {ok} meta sheet{'s' if ok != 1 else ''}."
        if failed:
            msg += (f"\n:warning: {len(failed)} still failing (left stale): "
                    + ", ".join(str(f) for f in failed))
        await ctx.send(msg)

    @commands.hybrid_command(name="rebuild_matching", aliases=["rebuild_unassigned"], description="Rebuild the Meta Matching tab (organiser only)")
    @is_organiser()
    async def rebuild_matching(self, ctx):
        """*Reconcile the hunt's "Meta Matching" sheet tab with current data.*

        If one of the tab's tables was deleted, the tab is kept as
        "Meta Matching (old)" and a fresh one is built, with the notes carried over.

        Usage: `!rebuild_matching`
        Organisers/admins only."""
        hunt = self.get_hunt(ctx)
        if hunt is None:
            await ctx.send(":x: I can't tell which hunt this is — run this in a hunt channel.")
            return
        # No with_puzzle_mutex on this command, on purpose: the given-answers
        # refresh takes its own roll-up lock and then the puzzle's, so awaiting it
        # under the puzzle's lock would deadlock.
        puzzle = self.get_puzzle(ctx)
        if (puzzle is not None and not puzzle.mini_of
                and (puzzle.given_answers
                     or any(sh.given_matching for sh in puzzle.additional_sheets))):
            try:
                problems = await self.service.refresh_given_matching_tab(
                    hunt, puzzle, rewrite_header_rows=True)
            except Exception:
                logger.exception("rebuild_matching failed for puzzle %s", puzzle.id)
                await ctx.send(
                    f":warning: Failed to reconcile the matching tab for {puzzle.name}. "
                    "Run `!rebuild_matching` again to finish.")
                return
            if problems:
                # Each line is a whole sentence that says what to do.
                await ctx.send(f":warning: Matching tab for {puzzle.name} only partly "
                               "reconciled.\n" + "\n".join(problems))
            else:
                await ctx.send(f":white_check_mark: Matching tab for {puzzle.name} reconciled.")
            return
        repairs: list[str] = []
        try:
            problems = await self.service.refresh_matching_tab(
                hunt, rewrite_header_rows=True, repair_missing_tables=True, repairs=repairs)
        except Exception as exc:
            logger.exception("rebuild_matching failed for hunt %s", hunt.id if hunt else "?")
            await ctx.send(f":warning: Failed to reconcile the Meta Matching tab: `{type(exc).__name__}: {exc}`"
                           + ". Run `!rebuild_matching` again to finish.")
            return
        lines = [f":wrench: {line}" for line in repairs]
        if problems:
            # A Table that could not be put right is skipped, not raised: say which.
            lines.append(
                ":warning: Meta Matching tab only partly reconciled: "
                + "; ".join(problems) + ". Rename a table back by hand if it could not be, "
                "or run `!rebuild_matching` again.")
        elif not repairs:
            lines.append(":white_check_mark: Meta Matching tab reconciled.")
        await ctx.send("\n".join(lines))

    @staticmethod
    def _orphan_name_lines(report, *, limit=20):
        """Render named, truncated sections for the orphan channels/tabs in
        `report`. Each list is capped at `limit` entries (with an "…and N more"
        line) to stay within Discord's message limits. Shared by the reconcile
        report and the destructive-confirmation prompt."""
        lines = []

        def _section(label, items, render):
            if not items:
                return
            shown = items[:limit]
            names = ", ".join(render(item) for item in shown)
            lines.append(f"**{label}:** {names}")
            remaining = len(items) - len(shown)
            if remaining:
                lines.append(f"…and {remaining} more")

        _section("Channels", report.orphan_channels, lambda c: f"#{c[1]}")
        _section("Tabs", report.orphan_tabs, lambda t: f'"{t[1]}"')
        return lines

    @staticmethod
    def _format_reconcile_report(report, *, applied, limit=20):
        verb = "Applied" if applied else "Would apply"
        # A run of one half says so, and names only what it looked at.
        part = getattr(report, "part", PART_ALL)
        only, checked = {PART_DISCORD: (" (Discord only)", "channel"),
                         PART_SHEETS: (" (Sheets only)", "tab")}.get(part, ("", "channel/tab"))
        # The command that deletes what this run listed: the same half.
        delete_cmd = "!reconcile apply orphans" + ("" if part == PART_ALL else f" {part}")
        lines = [f"**Reconcile{only} — {verb.lower()}:**"]
        counts = report.counts()
        if counts:
            lines += [f"- {kind}: {n}"
                      + (" (nothing done, needs a person)" if kind in NEEDS_A_PERSON else "")
                      for kind, n in sorted(counts.items())]
        elif not report.failures:
            # With a failure something may not have been looked at: don't say
            # there is nothing to do.
            lines.append(f"- no {checked} changes needed")
        # The Meta Matching repair says what it did in full (old tab, notes).
        lines += [f":wrench: {a.detail}" for a in report.actions
                  if a.kind == "matching_tab_rebuilt"]
        # Nothing was done for these: someone has to look, so name them.
        # Cut short: a reply over Discord's 2000 characters is not sent at all.
        unclear = [f":grey_question: {a.target}: {a.detail}" for a in report.actions
                   if a.kind == "group_chat_unclear"]
        lines += [line if len(line) <= 200 else line[:199] + "…" for line in unclear[:5]]
        if len(unclear) > 5:
            lines.append(f"…and {len(unclear) - 5} more groups with no clear chat")
        if report.orphan_channels:
            lines.append(f":wastebasket: {len(report.orphan_channels)} orphan channel"
                         f"{'s' if len(report.orphan_channels) != 1 else ''} "
                         f"(not deleted unless you run `{delete_cmd}`)")
        if report.orphan_tabs:
            lines.append(f":wastebasket: {len(report.orphan_tabs)} orphan tab"
                         f"{'s' if len(report.orphan_tabs) != 1 else ''} "
                         f"(not deleted unless you run `{delete_cmd}`)")
        lines += Puzzles._orphan_name_lines(report, limit=limit)
        strays = report.stray_files
        if strays:
            # Not orphans: kept out of _orphan_name_lines so the delete
            # confirmation never lists them.
            lines.append(f":file_folder: {len(strays)} stray file"
                         f"{'s' if len(strays) != 1 else ''} in the hunt's Drive folders "
                         "(never deleted — tidy them by hand)")
            shown = strays[:limit]
            lines.append("**Stray files:** " + ", ".join(f'"{name}"' for _, name in shown))
            if len(strays) > len(shown):
                lines.append(f"…and {len(strays) - len(shown)} more")
        if report.failures:
            lines.append(":warning: failures: "
                         + ", ".join(f"{t} ({e})" for t, e in report.failures))
        return "\n".join(lines)

    @staticmethod
    def _format_orphan_confirmation(report, *, limit=20):
        """Build the destructive-confirmation prompt, naming the orphan channels
        and tabs that would be deleted. Truncates each list to `limit` entries
        (with an "…and N more" line) to stay within Discord's embed limits."""
        lines = [f"Delete {len(report.orphan_channels)} channel(s) and "
                 f"{len(report.orphan_tabs)} tab(s) with no matching puzzle?"]
        for line in Puzzles._orphan_name_lines(report, limit=limit):
            # Blank-line separator before each section header for readability.
            lines.append(f"\n{line}" if line.startswith("**") else line)
        return "\n".join(lines)

    @staticmethod
    def _format_orphans_deleted(report, deleted, failed):
        """What the orphan delete did, and what it left. The dashboard says the
        same (orphansDeletedMessage in ReconcilePanel.tsx)."""
        msg = f":white_check_mark: Deleted {deleted} orphan(s)."
        channels, tabs = len(report.in_use_channels), len(report.in_use_tabs)
        if channels or tabs:
            kept = " and ".join(f"{n} {noun}{'' if n == 1 else 's'}"
                                for n, noun in ((channels, "channel"), (tabs, "tab")) if n)
            msg += f" {kept} {'was' if channels + tabs == 1 else 'were'} kept: in use now."
        if failed:
            msg += f" :warning: {failed} could not be deleted."
        if report.in_use_unknown:
            msg += (" :warning: I couldn't check what is in use, so nothing more was "
                    "deleted. Run it again to finish.")
        return msg

    @commands.hybrid_command(description="Reconcile Discord + Sheets against the DB (organiser only)")
    @app_commands.describe(
        mode="apply to fix what is found; leave empty for a report only",
        scope="orphans (with apply) to also delete orphaned channels/tabs",
        part="Do only one half; leave empty for both")
    @app_commands.choices(part=[
        app_commands.Choice(name="Discord only", value=PART_DISCORD),
        app_commands.Choice(name="Sheets only", value=PART_SHEETS),
    ])
    @is_organiser()
    async def reconcile(self, ctx, mode: str = "", scope: str = "", part: str = ""):
        """*Heal Discord channels and Sheets tabs to match the database.*

        Usage: `!reconcile [apply [orphans]] [discord|sheets]`
        Example: `!reconcile` (report only)
        `!reconcile apply` fixes mismatches; `!reconcile apply orphans` also deletes
        orphaned channels/tabs (with confirmation). Add `discord` or `sheets`, anywhere,
        to do only that half: `!reconcile apply sheets` makes no Discord change, and
        `!reconcile apply discord` makes no Google Sheets call. The Discord half also
        makes, renames or moves home each group's general chat. In a files hunt it also
        checks each puzzle's file (missing, wrong folder, wrong name) and lists stray
        files, which are never deleted. Run in a hunt channel. Organisers/admins only."""
        hunt = self.get_hunt(ctx)
        if hunt is None:
            await ctx.send(":x: I can't tell which hunt this is — run this in a hunt channel.")
            return
        # `discord` / `sheets` may sit anywhere among the words; what is left
        # is read by position, as it always was: [apply [orphans]].
        words = [w.lower() for w in (mode, scope, part) if w]
        parts = [w for w in words if w in (PART_DISCORD, PART_SHEETS)]
        if len(set(parts)) > 1:
            await ctx.send(":x: Give `discord` or `sheets`, not both — leave the word "
                           "out to do both halves.")
            return
        rest = [w for w in words if w not in (PART_DISCORD, PART_SHEETS)]
        apply = rest[:1] == ["apply"]
        want_orphans = rest[1:2] == ["orphans"]
        run_part = parts[0] if parts else PART_ALL

        report = await self.service.reconcile(ctx.guild, hunt, apply=apply, part=run_part)
        await ctx.send(self._format_reconcile_report(report, applied=apply))

        if apply and want_orphans and report.has_orphans():
            desc = self._format_orphan_confirmation(report)
            if await self._confirm_destructive(ctx, desc):
                deleted, failed = await self.service.delete_orphans(
                    ctx.guild, hunt, report, part=run_part)
                await ctx.send(self._format_orphans_deleted(report, deleted, failed))

    @commands.hybrid_command(
        description="Add/refresh emoji glyphs on every target channel in this hunt")
    @is_organiser()
    async def backfill_glyphs(self, ctx):
        """*One-off: prefix every meta/capstone/runaround channel with its glyph.*

        Usage: `!backfill_glyphs`
        Example: `!backfill_glyphs`
        Run in any channel of the hunt. Organisers/admins only. Idempotent."""
        hunt = self.get_hunt(ctx)
        if hunt is None:
            return await ctx.send(":x: Run this in a hunt channel.")
        renamed = await self.service.backfill_glyphs(ctx.guild, hunt)
        await ctx.send(
            f":white_check_mark: Glyph backfill complete — {renamed} channel(s) renamed.")

    @commands.command()
    @is_organiser()
    async def refresh_pins(self, ctx):
        """*Re-post every pinned info message in this hunt with the current layout.*

        Usage: `!refresh_pins`
        Example: `!refresh_pins`
        Refreshes the hunt channel's pin, every group chat, every meta/capstone/
        runaround and every puzzle (solved ones too; not mini-puzzle threads),
        one channel at a time in the background, then posts a summary here.
        Run in the main Hunt channel. Organisers/admins only."""
        if self.get_channel_type(ctx) != "Hunt":
            await ctx.channel.send(":x: This command must be done from the main Hunt channel")
            return None
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # a Hunt channel always resolves its hunt
        if hunt.archived:
            await ctx.send(f":x: **{hunt.name}** is archived.")
            return None
        if hunt.id in _PIN_REFRESH_RUNNING:
            await ctx.send(f":x: Pins are already being refreshed in **{hunt.name}**.")
            return None
        jobs = self._pin_refresh_jobs(ctx.guild, hunt)
        _PIN_REFRESH_RUNNING.add(hunt.id)
        try:
            await ctx.send(f":arrows_counterclockwise: Refreshing {len(jobs)} pinned messages "
                           f"in {hunt.name}…")
            task = asyncio.create_task(self._run_pin_refresh(ctx.channel, hunt.id, jobs))
        except BaseException:
            # No task will ever release the flag: release it here.
            _PIN_REFRESH_RUNNING.discard(hunt.id)
            raise
        _PIN_REFRESH_TASKS.add(task)  # keep a reference until it finishes
        task.add_done_callback(_PIN_REFRESH_TASKS.discard)
        return task

    def _pin_refresh_jobs(self, guild, hunt):
        """(label, kind, row id, channel) for every pinned info message in the
        hunt whose channel still exists; kind is "hunt", "group", "target" or
        "puzzle". Ids, not rows: each row is re-read right before it is rendered
        (_render_pin_job), so a change made mid-run isn't overwritten by a stale
        snapshot. Mini-puzzle threads are left out."""
        from bot.core.notifier import group_info_channel
        jobs = []
        hunt_channel = guild.get_channel_or_thread(hunt.channel_id) if hunt.channel_id else None
        if hunt_channel is not None:
            jobs.append((hunt.name, "hunt", hunt.id, hunt_channel))
        for group in TagGroupJsonDb.get_all(hunt.id):
            channel = group_info_channel(guild, group)
            if channel is not None:
                jobs.append((f"{group.name} chat", "group", group.id, channel))
        puzzles = [p for p in PuzzleJsonDb.get_all_from_hunt(hunt.id) if p.mini_of is None]
        # Targets first, then the other puzzles (solved included).
        for puzzle in sorted(puzzles, key=lambda p: not p.is_target):
            channel = guild.get_channel_or_thread(puzzle.channel_id) if puzzle.channel_id else None
            if channel is not None:
                jobs.append((puzzle.name, "target" if puzzle.is_target else "puzzle",
                             puzzle.id, channel))
        return jobs

    async def _render_pin_job(self, guild_data, hunt_id, kind, row_id, channel):
        """Re-read the job's rows and render its pin through the existing
        send_initial_*(update=True) path. Returns "gone" when the row no longer
        exists (skipped, not a failure), else the handler's result (None = the
        pin couldn't be edited or re-sent)."""
        hunt = HuntJsonDb.get_by_attr(id=hunt_id)
        if hunt is None:
            return "gone"
        common = {"hunt": hunt, "guild_data": guild_data, "update": True}
        if kind == "hunt":
            return await self.send_initial_hunt_channel_messages(None, channel, **common)
        if kind == "group":
            group = TagGroupJsonDb.get_by_attr(id=row_id)
            if group is None:
                return "gone"
            return await self.send_initial_group_channel_messages(
                None, channel, tag_group=group, **common)
        # A puzzle pin: read the row under its mutex (as with_puzzle_mutex
        # does), but make the Discord calls outside it, so a wait=False command
        # such as !partial in that channel isn't refused as busy while the pin
        # is fetched and edited. A command that changed the row meanwhile may
        # have rendered its own pin before this stale render landed, so re-read
        # after rendering and render again until the row is unchanged (bounded).
        lock = _PUZZLE_LOCKS[row_id]
        async with lock:
            puzzle = PuzzleJsonDb.get_by_attr(id=row_id)
        result = None
        for _ in range(_PIN_RERENDER_LIMIT):
            if puzzle is None:
                return "gone"
            if puzzle.is_target:
                result = await self.send_initial_metapuzzle_channel_messages(
                    None, channel, puzzle=puzzle,
                    tag_group=TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id), **common)
            else:
                result = await self.send_initial_puzzle_channel_messages(
                    None, channel, puzzle=puzzle, **common)
            async with lock:
                fresh = PuzzleJsonDb.get_by_attr(id=row_id)
            if fresh == puzzle:
                break
            puzzle = fresh
        return result

    async def _run_pin_refresh(self, reply_channel, hunt_id, jobs):
        """Run the jobs one at a time (discord.py's limiter handles 429s); one
        failure is logged and named in the summary, and the rest carry on."""
        failed = []
        refreshed = 0
        try:
            guild_data = GuildSettingsDb.get(reply_channel.guild.id)
            for label, kind, row_id, channel in jobs:
                try:
                    result = await self._render_pin_job(guild_data, hunt_id, kind, row_id, channel)
                except Exception:
                    logger.exception("refresh_pins: failed for %s in hunt %s", label, hunt_id)
                    result = None
                if result is None:
                    failed.append(label)
                elif result != "gone":
                    refreshed += 1
            summary = f"✅ Refreshed {refreshed} pinned messages"
            if failed:
                names = ", ".join(failed)
                if len(names) > 1500:
                    names = names[:1500].rsplit(", ", 1)[0] + ", …"
                summary += f" · {len(failed)} couldn't be refreshed: {names}"
            await reply_channel.send(summary)
        finally:
            _PIN_REFRESH_RUNNING.discard(hunt_id)

    @staticmethod
    def _format_media_report(count, total_bytes):
        """The one-line orphan summary both media commands report.

        Static and string-in/string-out so the wording is testable without a
        Discord context, like _format_reconcile_report."""
        if not count:
            return ":sparkles: No orphaned images — nothing to sweep."
        plural = "s" if count != 1 else ""
        return (f":wastebasket: {count} orphaned image{plural}, "
                f"at least {media_gc.format_size(total_bytes)}.")

    @commands.hybrid_command(
        description="Report images nothing references any more (organiser only)")
    @is_organiser()
    async def media_stats(self, ctx):
        """*Count this hunt's orphaned images and the disk they hold.*

        Usage: `!media_stats`
        Example: `!media_stats`
        Report only — nothing is deleted; `!media_sweep` does that. Images newer
        than 24 hours are never counted. Run in a hunt channel. Organisers/admins only."""
        hunt = self.get_hunt(ctx)
        if hunt is None:
            return await ctx.send(":x: I can't tell which hunt this is — run this in a hunt channel.")
        orphans = media_gc.orphaned_media(hunt.id)
        await ctx.send(self._format_media_report(
            len(orphans), sum(m.size or 0 for m in orphans)))

    @commands.hybrid_command(
        description="Delete images nothing references any more (organiser only)")
    @is_organiser()
    async def media_sweep(self, ctx):
        """*Reclaim disk by deleting this hunt's orphaned images.*

        Usage: `!media_sweep`
        Example: `!media_sweep`
        Deletes only images nothing points at (no evidence item, canvas, puzzle
        image or region crop) and older than 24 hours — including pictures you
        detached from a puzzle or replaced on a clue. Confirms first. Run in a
        hunt channel. Organisers/admins only."""
        hunt = self.get_hunt(ctx)
        if hunt is None:
            return await ctx.send(":x: I can't tell which hunt this is — run this in a hunt channel.")
        orphans = media_gc.orphaned_media(hunt.id)
        await ctx.send(self._format_media_report(
            len(orphans), sum(m.size or 0 for m in orphans)))
        if not orphans:
            return
        confirmed = await self._confirm_destructive(
            ctx,
            f"Permanently delete {len(orphans)} image(s) and their files? "
            f"Nothing currently shown on a puzzle, canvas or evidence item is affected.",
            sheets_deleted=False,
            confirm_label="Confirm sweep",
            title="⚠️ Confirm image sweep",
            timeout_msg=":hourglass: Confirmation timed out — nothing was deleted.")
        if not confirmed:
            return await ctx.send(":x: Sweep cancelled.")
        # Re-derived inside sweep(), so anything attached since the report above
        # simply survives to the next run rather than being deleted from under it.
        # Off the loop: sweep() is an rmtree per row (a single pyramid is ~940
        # files), and blocking here stalls the whole gateway.
        stats = await asyncio.to_thread(media_gc.sweep, hunt.id)
        await ctx.send(
            f":white_check_mark: Swept {stats.count} image(s), freeing at least "
            f"{media_gc.format_size(stats.bytes_freed)}.")

    async def web_refresh_info(self, guild, hunt, puzzle):
        """Best-effort refresh of a puzzle's pinned info message after a metadata
        change (status/priority/type/solution/sheets), mirroring `!info update`.
        Never raises — a Discord hiccup must not fail the underlying DB write."""
        from bot.core.notifier import DiscordNotifier
        notifier = DiscordNotifier(self.bot)
        try:
            await notifier.refresh_info(guild, hunt, puzzle)
        except Exception:
            logger.exception("web_refresh_info: failed to refresh pinned info for puzzle %s", puzzle.id)

    def _group_for_puzzle_channel(self, puzzle, channel):
        """The group `!p` creates in when typed in a puzzle's own channel: the group
        whose target the puzzle is, else the group owning the channel's category
        (split-layout aware: a puzzle moved to a solved/overflow category still
        finds its group). None when neither exists."""
        target_group = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
        if target_group:
            return target_group
        return self._category_group(channel)    # a puzzle's channel is no chat

    def _tag_group_for_channel(self, channel):
        """The group a command typed in *channel* acts on: the group whose
        general chat it is, else the group owning its category. The two differ
        for a folded group's chat, and for a chat moved out of a category that
        went away."""
        if not isinstance(channel, discord.Thread):
            chat_of = TagGroupJsonDb.get_by_chat_channel(channel.id)
            if chat_of is not None:
                return chat_of
        return self._category_group(channel)

    def _category_group(self, channel):
        """Resolve the tag_group owning a channel's category — primary category
        first, then the join table for solved/overflow categories."""
        if isinstance(channel, discord.Thread):
            # A mini-puzzle's thread: its parent is a text channel, not a group's
            # category, so there is no owning group to resolve here.
            return None
        if channel.category is None:
            return None
        tg = TagGroupJsonDb.get_by_attr(category_id=channel.category.id)
        if tg is not None:
            return tg
        gid = category_layout.group_id_for_category(channel.category.id, TagGroupCategoryDb)
        return TagGroupJsonDb.get_by_attr(id=gid) if gid else None

    def _owner_for_channel(self, channel):
        """Resolve the split-layout owner of a channel's category as an
        ``(owner, dao)`` pair: a tag_group + TagGroupCategoryDb (primary
        category or join table), else the hunt itself + HuntCategoryDb for a
        channel in a hunt-owned split/overflow category (unassigned puzzles
        after the hunt's general category splits). ``(None, None)`` when
        nothing owns the category — legacy divider handling applies. By the
        category only, never by whose chat the channel is."""
        tag_group = self._category_group(channel)
        if tag_group is not None:
            return tag_group, TagGroupCategoryDb
        if isinstance(channel, discord.Thread) or channel.category is None:
            return None, None
        hunt_id = category_layout.group_id_for_category(
            channel.category.id, HuntCategoryDb)
        if hunt_id:
            hunt = HuntJsonDb.get_by_attr(id=hunt_id)
            if hunt is not None:
                return hunt, HuntCategoryDb
        return None, None

    async def _apply_solved_move(self, guild, channel):
        """Category-aware reposition of a just-solved channel: SPLIT (round- or
        hunt-owned) → move into a solved category (+ clean an emptied overflow
        source); SINGLE → below the divider. Caller guards thread/None. Never
        raises on its own."""
        owner, dao = self._owner_for_channel(channel)
        if owner is not None and category_layout.is_split(owner, dao):
            source = await category_layout.move_channel_to_solved(
                guild, owner, dao, channel,
            )
            if source is not None:
                # A count just dropped somewhere: reclaim/fold/un-split in the
                # background if the owner's layout can shrink.
                category_layout.maybe_consolidate(guild, owner.id, dao)
        else:
            # Same lock split_group holds while it moves channels and deletes
            # the divider — and the divider position read INSIDE it, or a
            # concurrent first split can strand the channel against a stale
            # divider. (A separate cog-level lock serialized nothing.)
            async with category_layout.layout_lock:
                divider = self.get_solve_divider_position(None, channel.category)
                if divider is not False:
                    await category_layout.place_channel(
                        guild, channel.category, channel, category_layout.BELOW_LINE,
                        reason="solved")

    async def _apply_unsolved_move(self, guild, channel):
        """Category-aware reposition of a just-unsolved channel: SPLIT (round- or
        hunt-owned) → move back to an unsolved category (+ clean an emptied
        overflow source); SINGLE → above the divider. Caller guards thread/None.
        Never raises on its own."""
        owner, dao = self._owner_for_channel(channel)
        if owner is not None and category_layout.is_split(owner, dao):
            source = await category_layout.move_channel_to_unsolved(
                guild, owner, dao, channel,
            )
            if source is not None:
                # See _apply_solved_move: background shrink check.
                category_layout.maybe_consolidate(guild, owner.id, dao)
        else:
            # See _apply_solved_move: layout_lock, divider read inside it.
            async with category_layout.layout_lock:
                divider = self.get_solve_divider_position(None, channel.category)
                if divider is not False:
                    await category_layout.place_channel(
                        guild, channel.category, channel, category_layout.ABOVE_LINE,
                        reason="unsolved")

    def get_solve_divider_position(self, ctx, category):
        return _channels.solve_divider_position(category)

    @commands.hybrid_command(description="Move the channel to the top of the unsolved section of the category (organisers only)",)
    @is_organiser()
    async def move_to_top(self, ctx):
        """*Move this channel to the top of the category's unsolved section.*

        Usage: `!move_to_top`
        Example: `!move_to_top`
        Run in the puzzle channel you want to move. Organisers/admins only."""
        channel = ctx.channel
        if isinstance(channel, discord.Thread):
            # Threads live inside a channel and can't be repositioned within a category.
            await ctx.send(":information_source: This is a thread, which can't be repositioned.")
            return
        async with category_layout.layout_lock:
            await category_layout.place_channel(
                self.get_guild(ctx), channel.category, channel, category_layout.TOP,
                reason="move_to_top")
        await ctx.send(":white_check_mark: Channel moved to top of category")

    @commands.hybrid_command(description="Move the channel to the bottom of the unsolved section of the category (organisers only)",)
    @is_organiser()
    async def move_to_bottom(self, ctx):
        """*Move this channel to the bottom of the category's unsolved section.*

        Usage: `!move_to_bottom`
        Example: `!move_to_bottom`
        Run in the puzzle channel you want to move. Organisers/admins only."""
        channel = ctx.channel
        if isinstance(channel, discord.Thread):
            await ctx.send(":information_source: This is a thread, which can't be repositioned.")
            return
        await self._apply_unsolved_move(self.get_guild(ctx), channel)
        await ctx.send(":white_check_mark: Channel moved to bottom of unsolved")

    @commands.hybrid_command(description="Move the channel to the solved section of the category (organisers only)",)
    @is_organiser()
    async def move_to_solved(self, ctx):
        """*Move this channel into the category's solved section (mini-puzzle threads are archived).*

        Usage: `!move_to_solved`
        Example: `!move_to_solved`
        Run in the puzzle channel you want to move. Organisers/admins only."""
        channel = ctx.channel
        if isinstance(channel, discord.Thread):
            # A mini-puzzle thread can't be repositioned into the solved section;
            # archiving is its "moved to solved" equivalent. (On the !s path the
            # solve service has already archived it; this also covers a standalone
            # !move_to_solved.) Confirm first, then archive, so the confirmation
            # message doesn't re-open the thread we just archived.
            await ctx.send(":white_check_mark: Mini-puzzle thread archived")
            await channel.edit(archived=True)
            return
        await self._apply_solved_move(self.get_guild(ctx), channel)
        await ctx.send(":white_check_mark: Channel moved to solved")

    @commands.hybrid_command(description="Re-sort this category: unsolved above the solved divider, solved below (organisers only)",)
    @is_organiser()
    async def tidy_category(self, ctx):
        """*Re-sort this category's channels around the solved divider.*

        Usage: `!tidy_category`
        Example: `!tidy_category`
        Run in any channel of the category. Puts the general chat first, then an
        unsolved meta target, then other non-puzzle channels, unsolved
        puzzles, the divider, and solved puzzles (a solved meta target heading
        them); each block keeps its order. Adds the divider first if a group's
        or hunt's category is missing one. Organisers/admins only."""
        channel = ctx.channel
        if isinstance(channel, discord.Thread):
            channel = channel.parent
        category = getattr(channel, "category", None)
        if category is None:
            await ctx.send(":information_source: This channel isn't in a category.")
            return
        guild = ctx.guild
        if guild is None:
            return
        # By the category's own channel ids — not get_all(guild.id), whose
        # hunts.guild_id is the guilds-table row id, not the Discord id, so it
        # matched nothing and tidied as if no channel were a puzzle.
        solved_by_channel = PuzzleJsonDb.get_solved_by_channel_ids(
            ch.id for ch in category.text_channels)
        puzzle_ids = set(solved_by_channel)
        solved_ids = {cid for cid, solved in solved_by_channel.items() if solved}
        # What heads the category: a group's chat then its target (a group with
        # a target), a metaless group's chat, or the hunt's general channel.
        pinned = chat_first = None
        tag_group = self._category_group(channel)
        if tag_group is not None and tag_group.has_target:
            target = PuzzleJsonDb.get_by_attr(id=tag_group.target_puzzle_id)
            pinned = target.channel_id if target is not None else None
            chat_first = group_chat.channel_id(guild, tag_group)
        elif tag_group is not None:
            pinned = group_chat.channel_id(guild, tag_group)
        else:
            hunt = HuntJsonDb.get_by_attr(category_id=category.id)
            pinned = hunt.channel_id if hunt is not None else None
        # A group or hunt home category without a divider (Groups were made
        # without one before 2026-11-27) gets one first; split categories don't.
        added = await category_layout.add_missing_divider(guild, category)
        if added is None:
            await ctx.send(":hourglass: I added the solved divider, but Discord hasn't "
                           "shown it to me yet. Run `!tidy_category` again in a moment.")
            return
        moved = await category_layout.tidy_category(
            guild, category, puzzle_ids, solved_ids, pinned, chat_first)
        lead = "Added the solved divider. " if added else ""
        if moved is None:
            await ctx.send(":information_source: This category has no solved "
                           "divider (solved puzzles live in their own category), "
                           "so there's nothing to tidy.")
        elif moved == 0:
            await ctx.send(f":white_check_mark: {lead}Already in order.")
        else:
            await ctx.send(f":white_check_mark: {lead}Tidied: {moved} channel(s) moved.")


    @commands.hybrid_command(description="Show all tags on the puzzle (organisers/admins)",)
    @is_organiser()
    async def list_tags(self, ctx):
        """*List the tag IDs on this puzzle plus all available group tags (troubleshooting).*

        Usage: `!list_tags`
        Example: `!list_tags`
        Run in a puzzle channel. Organisers/admins only."""
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            return await self.send_not_puzzle_channel(ctx)
        tag_info = ""
        tags = puzzle.tags.copy()
        for tag in tags:
            tag_group = TagGroupJsonDb.get_by_attr(id=tag)
            tag_name = tag_group.name if tag_group is not None else "*(deleted group)*"
            tag_info += f"{tag_name} - ID:{tag}\n"
        embed = discord.Embed(
            description=f"""Tag listing for {puzzle.name}"""
        )
        embed.add_field(
            name="Current tags",
            value=tag_info or "*(none)*",
            inline=False,
        )
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # puzzle channels always resolve their hunt
        groups = TagGroupJsonDb.get_all(hunt.id)
        group_info = ""
        for group in groups:
            group_info += f"{group.name} - ID:{group.id}\n"
        embed.add_field(
            name="Available tags",
            value=group_info or "*(none)*",
            inline=False,
        )
        await ctx.send(embed=embed)

    @commands.command()
    @with_puzzle_mutex(wait=True)
    @with_hunt_sheet_mutex()
    async def add_sheet(self, ctx, *args):
        """*Add an extra working sheet (tab) to this puzzle, or to the hunt.*

        Usage: `!add_sheet sheet-name`
        Example: `!add_sheet grid attempt 2`
        Run in a puzzle channel that isn't solved yet to add a sheet to that
        puzzle; run anywhere else in the hunt to add one that belongs to the hunt
        itself — somewhere to pick at something found in the hunt's alt text
        before you know which puzzle it belongs to. List them with `!list_sheets`."""
        puzzle = self.get_puzzle(ctx)
        hunt = self.get_hunt(ctx)
        name = " ".join(args)

        if puzzle is None:
            if hunt is None:
                return await ctx.send(
                    ":x: This channel isn't part of a hunt, so there's nothing to "
                    "add a sheet to.")
            sheet = await self.service.add_hunt_sheet(
                hunt, name, added_by=ctx.author.display_name)
            # The service announced it in the hunt channel; from anywhere else,
            # point there so the command is not silent.
            if hunt.channel_id and ctx.channel.id != hunt.channel_id:
                return await ctx.send(
                    f":white_check_mark: Added sheet {sheet.puzzle_name} — see <#{hunt.channel_id}>.")
            if not hunt.channel_id:
                return await ctx.send(
                    f":white_check_mark: Added sheet {sheet.puzzle_name} to the hunt.")
            return None

        if puzzle.solved:
            return await ctx.send(":x: You can't add additional sheets to solved puzzles!")

        # The service announces it in this channel, so no reply of our own.
        await self.service.add_sheet(hunt, puzzle, name, added_by=ctx.author.display_name)
        await self.info(ctx, update=True)
        return None

    # No mutex decorator: sheet_ops.register_tab takes the locks, the hunt's
    # register lock before the puzzle's, and the menu below waits for a person.
    @commands.command()
    async def register_sheet(self, ctx, *, name: str = ""):
        """*Make a tab someone added by hand one of this puzzle's sheets.*

        Usage: `!register_sheet` · `!register_sheet <tab name>`
        Example: `!register_sheet Grid copy`
        Run in a puzzle's channel: the tab becomes one of its sheets and is
        renamed "Grid copy (Puzzle)". Run anywhere else in the hunt to make it
        one of the hunt's working sheets. With no name it offers the tabs nobody
        has registered. A tab in another spreadsheet is moved beside its puzzle,
        so **its link changes**. A tab added to a puzzle's own spreadsheet is
        listed by itself within a few minutes."""
        puzzle = self.get_puzzle(ctx)
        hunt = self.get_hunt(ctx)
        if hunt is None:
            return await ctx.send(
                ":x: This channel isn't part of a hunt, so there are no tabs to register.")
        quiet = discord.AllowedMentions.none()
        try:
            tabs, unread = await self.service.find_unregistered_tabs(hunt, puzzle)
        except RuntimeError as exc:
            if str(exc) not in REGISTER_REFUSALS:
                raise
            return await ctx.send(f":x: {REGISTER_REFUSALS[str(exc)]}")
        missed = (f"\n:warning: I couldn't read {', '.join(unread)}." if unread else "")
        if not tabs:
            return await ctx.send(f":x: There are no unregistered tabs.{missed}", allowed_mentions=quiet)

        wanted = name.strip().strip('"').strip()
        matches = [t for t in tabs if t.title.strip().casefold() == wanted.casefold()]
        if len(matches) == 1:
            tab = matches[0]
        else:
            if matches:
                lead = f"More than one tab is called **{wanted}**. Which one?"
            elif wanted:
                lead = f"No unregistered tab is called **{wanted}**. Is it one of these?"
            else:
                lead = (f"Which tab belongs to **{puzzle.name}**?" if puzzle is not None
                        else f"Which tab is a working sheet of **{hunt.name}**?")
            tab = await self._pick_tab(ctx, lead, matches or tabs, missed)
            if tab is None:
                return None
        try:
            done = await sheet_ops.register_tab(
                self.service, ctx.guild, hunt, puzzle.id if puzzle is not None else None,
                tab.spreadsheet_id, tab.page_id, added_by=ctx.author.display_name)
        except RuntimeError as exc:
            if str(exc) not in REGISTER_REFUSALS:
                raise
            return await ctx.send(f":x: {REGISTER_REFUSALS[str(exc)]}")
        # The service announces it in the puzzle's channel (or the hunt's), so
        # reply only from elsewhere, or when something is left to do by hand.
        lines = []
        home = puzzle.channel_id if puzzle is not None else hunt.channel_id
        if ctx.channel.id != home:
            lines.append(f":white_check_mark: Registered **{done.sheet.puzzle_name}**: {done.url}")
        if done.original_left:
            lines.append(f":warning: I couldn't delete the old copy of **{tab.title}** in "
                         f"{tab.place}. Please delete it by hand.")
        if lines:
            await ctx.send("\n".join(lines), allowed_mentions=quiet)
        return None

    async def _pick_tab(self, ctx, lead, tabs, footnote=""):
        """Offer *tabs* (register_tabs.FoundTab) as buttons; the one clicked, or
        None when cancelled or timed out."""
        at = await _pick_button(ctx, lead, [f"{t.title} · {t.place}" for t in tabs],
                                "`!register_sheet <tab name>`", "Nothing was registered.", footnote)
        return None if at is None else tabs[at]

    # No mutex decorator: sheet_ops.add_template takes the puzzle's lock, and the
    # menu below waits for a person.
    @commands.command()
    async def add_template(self, ctx, *, name: str = ""):
        """*Add a ready-made sheet for a type of puzzle, such as a crossword.*

        Usage: `!add_template` · `!add_template <template name>`
        Example: `!add_template acrostic`
        Run in the channel of a puzzle that isn't solved. The template is copied
        beside the puzzle's own tab as "Acrostic (Puzzle)" and listed with its
        sheets. Part of a name is enough. With no name, or one that fits several,
        it offers them as buttons.
        Dashboard: **Add a template** in the puzzle's drawer, under Sheets."""
        puzzle = self.get_puzzle(ctx)
        hunt = self.get_hunt(ctx)
        if puzzle is None or hunt is None:
            return await ctx.send(":x: Run this in a puzzle's channel.")
        if puzzle.solved:
            return await ctx.send(f":x: {TEMPLATE_REFUSALS['solved_no_sheets']}")
        try:
            templates = await self.service.list_templates()
            if not templates:
                raise RuntimeError("no_templates")
            wanted = name.strip().strip('"').strip()
            matches = sheet_templates.matching(templates, wanted)
            if len(matches) == 1:
                template = matches[0]
            else:
                if matches:
                    lead = f"More than one template fits **{wanted}**. Which one?"
                elif wanted:
                    lead = f"No template is called **{wanted}**. Is it one of these?"
                else:
                    lead = f"Which template should **{puzzle.name}** have?"
                offered = matches or templates
                at = await _pick_button(ctx, lead, [t.title for t in offered],
                                        "`!add_template <template name>`", "Nothing was added.")
                if at is None:
                    return None
                template = offered[at]
            async with ctx.typing():
                await sheet_ops.add_template(self.service, ctx.guild, hunt, puzzle.id,
                                             template.page_id, added_by=ctx.author.display_name)
        except RuntimeError as exc:
            if str(exc) not in TEMPLATE_REFUSALS:
                raise
            return await ctx.send(f":x: {TEMPLATE_REFUSALS[str(exc)]}")
        return None  # the service announced it in this channel

    # -- The deliberate sheet moves (sheet engine stage 4) -----------------------
    #
    # No with_puzzle_mutex on these: bot/core/sheet_ops.py takes the locks (the
    # same ones the dashboard routes take, through the same functions).

    @commands.command()
    @is_organiser()
    async def move_sheet_to(self, ctx, *, group: str = ""):
        """*Move this puzzle's sheet into a group's file.*

        Usage: `!move_sheet_to <group code or name>`
        Example: `!move_sheet_to Plum`
        Run in a puzzle's channel. Its tab, its extra sheets and its
        subpuzzles' tabs become tabs in the group's spreadsheet, and **its link
        changes**. The old place keeps a "Moved" note with the new link for an
        hour, and anyone with Puzzle Chat has their open tab sent on. If the
        group has no file yet, its target puzzle's own file becomes the group's
        file (that link does not change). Organisers/admins only.
        Dashboard: **Move sheet into a group's file…** in the puzzle's drawer."""
        puzzle = self.get_puzzle(ctx)
        hunt = self.get_hunt(ctx)
        if puzzle is None or hunt is None:
            return await ctx.send(":x: Run this in a puzzle's channel.")
        dest = await self.resolve_target_group(ctx, group)
        if dest is None:
            return None  # resolve_target_group already replied
        async with ctx.typing():
            result = await sheet_ops.move_into_group(self.service, hunt, puzzle.id, dest.id)
        if not result["ok"]:
            made = (f" (**{dest.name}** had no file; its target puzzle's file is now the "
                    f"group's file, so new puzzles made in it are tabs there.)"
                    if result.get("file_made") else "")
            return await ctx.send(":x: " + sheet_move_refusal(result["reason"]) + made)
        made = (f" **{dest.name}** had no file, so its target puzzle's file is now the "
                f"group's file." if result.get("file_made") else "")
        return await ctx.send(
            f":white_check_mark: Moved into **{dest.name}**'s file.{made} "
            f"The sheet is now at {result['url']}")

    @commands.command()
    @is_organiser()
    async def own_file(self, ctx):
        """*Give this puzzle a spreadsheet of its own again.*

        Usage: `!own_file`
        Run in a puzzle's channel. Undoes a move into a group's file: its tab,
        its extra sheets and its subpuzzles' tabs go into a file of its own,
        and **its link changes**. Inside an hour of the move it goes back to
        the file it left, so the old link works again. It then stays in its own
        file whatever it is tagged onto. Organisers/admins only.
        Dashboard: **Give it its own file again…** in the puzzle's drawer."""
        puzzle = self.get_puzzle(ctx)
        hunt = self.get_hunt(ctx)
        if puzzle is None or hunt is None:
            return await ctx.send(":x: Run this in a puzzle's channel.")
        async with ctx.typing():
            result = await sheet_ops.own_file_again(self.service, hunt, puzzle.id)
        if not result["ok"]:
            return await ctx.send(":x: " + sheet_move_refusal(result["reason"]))
        return await ctx.send(
            f":white_check_mark: It has its own file again. The sheet is now at {result['url']}")

    @commands.command()
    @is_organiser()
    async def collect_sheets(self, ctx, *, group: str = ""):
        """*Put every puzzle of a group into the group's one spreadsheet.*

        Usage: `!collect_sheets [group code or name]`
        Example: `!collect_sheets Plum`
        With no group, run it in one of the group's channels. Every puzzle
        tagged into the group becomes a tab in the group's file, solved ones
        included (green, at the end), and **each of those links changes**; the
        bot says how many and asks first. If the group has no file, its target
        puzzle's own file becomes it (that link does not change). New puzzles
        made in the group are tabs there from then on. Organisers/admins only.
        Dashboard: **Collect this group's sheets…** in the group's menu."""
        hunt = self.get_hunt(ctx)
        if hunt is None:
            return await ctx.send(":x: Run this in a hunt's channel.")
        dest = (await self.resolve_target_group(ctx, group) if group.strip()
                else self.get_tag_group(ctx))
        if dest is None:
            if not group.strip():
                await ctx.send(":x: Say which group: `!collect_sheets <group code or name>`.")
            return None
        moving = self.service.collect_candidates(hunt, dest)
        if not moving:
            return await ctx.send(
                f":information_source: Every sheet of **{dest.name}** is already in its file.")
        names = ", ".join(p.name for p in moving[:15]) + ("…" if len(moving) > 15 else "")
        n = len(moving)
        if not await self._confirm_destructive(
                ctx,
                f"Collect **{dest.name}**'s sheets into one spreadsheet?\n\n"
                f"**{n} link{'s' if n != 1 else ''} will change**: {names}\n\n"
                f"Each old place keeps a \"Moved\" note with the new link for an hour, and "
                f"anyone with Puzzle Chat has their open tabs sent on.",
                sheets_deleted=False, confirm_label=f"Collect {n} sheet{'s' if n != 1 else ''}",
                title="⚠️ Confirm: links will change",
                timeout_msg=":hourglass: Confirmation timed out. Nothing was moved."):
            return await ctx.send(":x: Nothing was moved.")
        async with ctx.typing():
            result = await sheet_ops.collect_group(self.service, hunt, dest.id)
        if not result["ok"]:
            return await ctx.send(":x: " + sheet_move_refusal(result["reason"]))
        lines = [f":white_check_mark: Collected {len(result['moved'])} sheet"
                 f"{'s' if len(result['moved']) != 1 else ''} into **{dest.name}**'s file: "
                 f"{result['file_url']}"]
        lines.extend(f":warning: **{f['name']}** was not moved. {sheet_move_refusal(f['reason'])}"
                     for f in result["failed"])
        return await ctx.send("\n".join(lines))

    @commands.command(aliases=['delete_sheet'])
    @is_organiser()
    @with_puzzle_mutex(wait=True)
    @with_hunt_sheet_mutex()
    async def remove_sheet(self, ctx, number: int):
        """*Delete an additional sheet by its number, from this puzzle or the hunt.*

        Usage: `!remove_sheet number`
        Example: `!remove_sheet 2`
        Get the number from `!list_sheets`. Run in a puzzle channel to remove one
        of that puzzle's sheets, or anywhere else in the hunt to remove one of the
        hunt's own. Organisers/admins only: **it deletes the Google tab**,
        including one somebody added by hand. To take a sheet off the
        list and keep its tab, use `!unlink_sheet`. Alias: `!delete_sheet`."""
        await self._take_sheet(ctx, number, unlink=False)

    @commands.command()
    @is_organiser()
    @with_puzzle_mutex(wait=True)
    @with_hunt_sheet_mutex()
    async def unlink_sheet(self, ctx, number: int):
        """*Take an additional sheet off the list and keep its Google tab.*

        Usage: `!unlink_sheet number`
        Example: `!unlink_sheet 2`
        Get the number from `!list_sheets`. Run in a puzzle channel for one of
        that puzzle's sheets, or anywhere else in the hunt for one of the hunt's
        own. `!register_sheet` can list the tab again, for this puzzle or another.
        Organisers/admins only. To delete the tab too, use `!remove_sheet`."""
        await self._take_sheet(ctx, number, unlink=True)

    async def _take_sheet(self, ctx, number, *, unlink):
        """The body of !remove_sheet and !unlink_sheet, which hold the locks."""
        puzzle = self.get_puzzle(ctx)
        hunt = self.get_hunt(ctx)
        done = "Unlinked" if unlink else "Removed"
        kept = ". Its tab is still in the spreadsheet." if unlink else " and deleted its tab."

        if puzzle is None:
            if hunt is None:
                return await ctx.send(
                    ":x: This channel isn't part of a hunt, so there are no sheets "
                    "to remove.")
            sheets = self.service.get_hunt_sheets(hunt)
            if number < 1 or number > len(sheets):
                return await ctx.send(
                    f":x: No hunt sheet #{number}. Use !list_sheets to see them.")
            name = sheets[number - 1].puzzle_name
            take = (self.service.unlink_hunt_sheet_by_index if unlink
                    else self.service.remove_hunt_sheet_by_index)
            await take(hunt, number)
            return await ctx.send(f":white_check_mark: {done} sheet {name} from the hunt{kept}")

        if number < 1 or number > len(puzzle.additional_sheets):
            return await ctx.send(f":x: No additional sheet #{number}. Use !list_sheets to see them.")
        name = puzzle.additional_sheets[number - 1].puzzle_name
        take = self.service.unlink_sheet_by_index if unlink else self.service.remove_sheet_by_index
        try:
            await take(hunt, puzzle, number)
        except RuntimeError as exc:
            if str(exc) != "matching_sheet":
                raise
            return await ctx.send(
                ":x: The matching tab belongs to this puzzle's given answers "
                "and can't be removed.")
        await self.info(ctx, update=True)
        return await ctx.send(f":white_check_mark: {done} sheet {name} from puzzle{kept}")

    @commands.command(aliases=['canvases'])
    async def canvas(self, ctx, arg: Optional[str] = None):
        """*Link to this hunt's marked-up images, or turn the Canvas view on/off.*

        Usage: `!canvas` · `!canvas on` · `!canvas off`
        Example: `!canvas on`
        Posts a link to the hunt's Canvas view, where a big image can be marked
        up with a box round each puzzle. Drawing itself is web-only.
        `on` / `off` (organisers only) show or hide the dashboard's Canvas view
        for this hunt; turning it off keeps the canvases. New hunts start off.
        Alias: `!canvases`."""
        hunt = self.get_hunt(ctx)
        if hunt is None:
            return await ctx.send(
                ":x: This channel isn't part of a hunt, so there are no canvases.")
        if arg is not None:
            choice = arg.strip().lower()
            if choice not in ("on", "off"):
                return await ctx.send(
                    ":x: Use `!canvas on` or `!canvas off` (or plain `!canvas` for the link).")
            if not _is_organiser(ctx):
                return await ctx.send(":x: Only organisers can turn the Canvas view on or off.")
            on = choice == "on"
            await asyncio.to_thread(HuntJsonDb.set_canvas_enabled, hunt.id, on)
            hunt.canvas_enabled = on
            return await ctx.send(
                f":white_check_mark: The Canvas view is now **{choice}** for **{hunt.name}**."
                + ("" if on else " Its canvases are kept; `!canvas on` brings them back."))
        if not hunt.canvas_enabled:
            return await ctx.send(
                f":information_source: The Canvas view is off for **{hunt.name}**. "
                f"An organiser can turn it on with `!canvas on`.")
        base = (config.web_frontend_url or "").rstrip("/")
        if not base:
            return await ctx.send(
                ":x: The dashboard URL isn't configured, so I can't link to it "
                "(set web.frontend_url in config.json).")
        url = f"{base}/hunts/{hunt.uid}"
        canvases = CanvasJsonDb.get_by_hunt(hunt.id)
        if not canvases:
            return await ctx.send(
                f":x: No canvases yet for **{hunt.name}**. An organiser can "
                f"upload the hunt's big image on the Canvas tab: {url}")
        names = ", ".join(c.name or f"Canvas {c.id}" for c in canvases)
        return await ctx.send(
            f":frame_photo: **{hunt.name}** has {len(canvases)} "
            f"canvas{'es' if len(canvases) != 1 else ''} ({names}). "
            f"Mark them up on the Canvas tab: {url}")

    @commands.command(aliases=['list_sheets'])
    async def list_additional_sheets(self, ctx):
        """*List additional sheets with links and their numbers.*

        Usage: `!list_sheets`
        Example: `!list_sheets`
        Run in a puzzle channel for that puzzle's sheets, or anywhere else in the
        hunt for the hunt's own. Alias: `!list_additional_sheets`. Numbers feed
        `!remove_sheet` and `!unlink_sheet`."""
        puzzle = self.get_puzzle(ctx)
        hunt = self.get_hunt(ctx)

        if puzzle is None:
            if hunt is None:
                return await ctx.send(
                    ":x: This channel isn't part of a hunt, so there are no sheets "
                    "to list.")
            sheets = self.service.get_hunt_sheets(hunt)
            if not sheets:
                return await ctx.send(':x: No hunt sheets found!')
            return await ctx.send(embed=self._sheet_list_embed(
                "Hunt Sheet Links", self.create_hunt_sheet_list(hunt, sheets)))

        if len(puzzle.additional_sheets) == 0:
            return await ctx.send(':x: No additional sheets found!')

        return await ctx.send(embed=self._sheet_list_embed(
            "Additional Sheet Links", self.create_additional_sheet_list(ctx, puzzle)))

    @staticmethod
    def _sheet_list_embed(title, listing):
        """A numbered sheet listing as one embed. Each line is a long sheet URL,
        so ten already pass one field's 1,024 characters: the description
        (4,096) comes first, then "(cont.)" fields, whole lines only, and what
        does not fit the 6,000-character message is counted."""
        overflow_name = "More sheets"
        continuation_name = "(cont.)"
        fit = split_lines_for_embed(
            listing.rstrip("\n"),
            reserved=len(title) + len(overflow_name) + len("…and 999 more."),
            field_name_cost=len(continuation_name),
            max_fields=MAX_FIELDS - 1,  # leave one slot for the overflow note
        )
        embed = discord.Embed(title=title, description=fit.description)
        for value in fit.fields:
            embed.add_field(name=continuation_name, value=value, inline=False)
        if fit.dropped:
            embed.add_field(name=overflow_name, value=f"…and {fit.dropped} more.", inline=False)
        return embed

    @commands.command()
    @is_organiser()
    @with_puzzle_mutex(wait=False)
    async def delete_minis(self, ctx):
        """*Delete every mini of this puzzle.*

        Usage: `!delete_minis`
        Example: `!delete_minis`
        Run in the puzzle's channel. Deletes each mini (thread + sheet tab) and, if
        the puzzle has no group of its own, puts its tab back to an ordinary puzzle's.
        Organisers/admins only; asks to confirm. Not recoverable."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            return await self.send_not_puzzle_channel(ctx)
        # Same bar as !delete_mini, which asks before deleting ONE mini: this
        # deletes every one of them, and none of it comes back.
        count = len(self.service.get_minis(puzzle.id))
        if not count:
            return await ctx.send(f":x: {MINI_REFUSALS['no_minis']}")
        puzzle_id = puzzle.id
        name = puzzle.name

        async def confirm_then_delete():
            # Confirm outside the lock (L1), then take it again for the delete,
            # with every mini's lock (whatever deletes a mini holds its lock): the
            # same set the dashboard's DELETE /puzzles/<id>/minis holds.
            if not await self._confirm_destructive(
                    ctx, f"Delete all {count} {_minis(count)} of **{name}** "
                         f"(threads and sheet tabs)? This can't be undone."):
                return
            # Re-read under the lock. The service re-reads the minis itself, so a
            # puzzle emptied while the prompt was open reports no_minis.
            async with self._relock_puzzle(ctx, puzzle_id, with_minis=True) as fresh:
                if fresh is None:
                    await ctx.send(":x: This puzzle no longer exists \u2014 nothing was deleted.")
                    return
                await self._delete_minis_now(ctx, fresh)

        await after_puzzle_unlock(confirm_then_delete)

    async def _delete_minis_now(self, ctx, puzzle):
        """!delete_minis' delete, pin refresh and replies, under the puzzle lock.
        The service re-reads the minis itself, so the count reported is what went."""
        sheet_warning = None
        try:
            deleted = await self.service.delete_minis(ctx.guild, self.get_hunt(ctx), puzzle)
        except SheetRefreshError as exc:
            # The minis are gone; a meta sheet is stale. ``deleted`` is the true count.
            sheet_warning = exc
            deleted = exc.deleted or 0
        except RuntimeError as exc:
            if str(exc) in MINI_REFUSALS:
                return await ctx.send(f":x: {MINI_REFUSALS[str(exc)]}")
            raise
        await ctx.send(f":white_check_mark: Deleted {deleted} {_minis(deleted)} of **{puzzle.name}**.")
        await self.info(ctx, update=True)
        if sheet_warning:
            await self._warn_stale_sheets(ctx, sheet_warning)

    @commands.command()
    @with_puzzle_mutex(wait=True)
    async def add_mini(self, ctx, *, name: str = ""):
        """*Add a mini (its own thread + sheet) to this puzzle.*

        Usage: `!add_mini name`
        Example: `!add_mini hidden word search`
        Run in any puzzle's channel. Several at once: `!add_mini One, Two, Three`
        shows the list back and asks before creating them."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            return await self.send_not_puzzle_channel(ctx)
        # The rest of the line as typed, like `!p`: taken word by word, Discord
        # removed any quotes before a list could see them.
        name = name.strip()
        if not name:
            return await ctx.send(":x: Provide a name: `!add_mini Puzzle Name`")
        parsed = split_names(name)
        if parsed.is_list:
            return await self._mini_list_cmd(ctx, puzzle, parsed)
        name = parsed.single        # a quoted name with a comma loses its quotes
        # The mini list lives on this puzzle's pin: refresh the channel it was typed in.
        await self._add_mini_to(ctx, puzzle, name,
                                refresh_pin=lambda: self.info(ctx, update=True))

    async def _mini_list_cmd(self, ctx, parent, parsed: NameList):
        """`!add_mini A, B, C`: confirm the list (outside the lock, L1), then
        create each under the parent's lock, taken again."""
        parent_id = parent.id

        # A name another mini of this puzzle already has is shown and skipped.
        skip = {n for n in parsed.names if self.service.mini_name_taken(parent_id, n)}
        notes = {n: "already exists, will be skipped" for n in skip}

        async def prompt_then_create():
            choice = await self._confirm_name_list(
                ctx, parsed, noun="mini", notes=notes, skip=skip)
            if choice is None:
                return
            async with self._relock_puzzle(ctx, parent_id) as fresh:
                if fresh is None:
                    await ctx.send(":x: This puzzle no longer exists \u2014 nothing created.")
                    return
                async def refresh_pin():
                    await self.info(ctx, update=True)
                if choice == "one":
                    return await self._add_mini_to(
                        ctx, fresh, parsed.raw.strip(), refresh_pin=refresh_pin)
                await self._create_minis_from_list(
                    ctx, fresh, [n for n in parsed.names if n not in skip],
                    refresh_pin=refresh_pin)

        await after_puzzle_unlock(prompt_then_create)

    async def _add_mini_to(self, ctx, parent, name, *, refresh_pin):
        """Create a mini of *parent*, refresh its pinned mini list through
        *refresh_pin* (an awaitable factory) and reply. Shared by `!add_mini` and
        the "New mini" choice of `!p` in a mini's thread, so both give the same
        refusals and the same reply."""
        mini, refusal = await self._create_one_mini(ctx, parent, name)
        if mini is None:
            return await ctx.send(f":x: {refusal}")
        await refresh_pin()  # refresh the minimeta's pinned mini list
        await ctx.send(f":white_check_mark: Created mini **{mini.name}**. Thread: <#{mini.channel_id}>")

    async def _create_one_mini(self, ctx, parent, name):
        """Create one mini of *parent*. Returns (mini, None), or (None, why not)
        as a sentence. Says nothing itself: `!add_mini` and a list report it
        differently."""
        try:
            mini = await self.service.create_mini(
                ctx.guild, self.get_hunt(ctx), parent, name
            )
        except RuntimeError as exc:
            if str(exc) == "parent_sheet_missing":
                return None, (
                    "This puzzle has no spreadsheet of its own, so a mini's tab has "
                    "nowhere to go. Run `!reconcile apply` to recreate it, then try again.")
            if str(exc) in MINI_REFUSALS:
                return None, MINI_REFUSALS[str(exc)]
            return None, f"Could not create mini-puzzle: {exc}"
        except HttpError:
            logger.exception("!add_mini: sheet creation failed for %s", name)
            return None, (
                "Couldn't create the mini-puzzle's Google sheet tab, so the mini was "
                "not created. Please try again shortly.")
        except discord.HTTPException:
            # The thread failed; create_mini took the half-made mini back.
            logger.exception("!add_mini: thread creation failed for %s", name)
            return None, "Discord would not create its thread, so the mini was not created."
        return mini, None

    @commands.command()
    async def list_minis(self, ctx):
        """*List this puzzle's minis with their numbers and solve state.*

        Usage: `!list_minis`
        Example: `!list_minis`
        Run in the puzzle's channel. Numbers feed `!solve_mini` / `!unsolve_mini`."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            return await self.send_not_puzzle_channel(ctx)
        minis = self.service.get_minis(puzzle.id)
        if not minis:
            return await ctx.send(":x: This puzzle has no minis. Use `!add_mini name` to add one.")
        embed = self._build_mini_list_embed(
            puzzle, minis, self.get_hunt(ctx),
            title=f"Mini-puzzles for {puzzle.name}",
            overflow_hint="see the dashboard for the full list",
        )
        await ctx.send(embed=embed)

    def create_mini_list(self, puzzle: PuzzleData, minis=None, hunt: Optional[HuntData] = None):
        """Render the numbered mini-puzzle list (solved/unsolved). Shared by
        !list_minis and the pinned-info embed so both stay in sync. Each row
        links to the mini's thread (a channel mention jumps to it) and, when
        *hunt* is supplied, its Google sheet tab."""
        if minis is None:
            minis = self.service.get_minis(puzzle.id)
        lines = []
        for i, mini in enumerate(minis, 1):
            links = []
            if mini.channel_id:
                links.append(f"<#{mini.channel_id}>")
            if hunt is not None and hunt.google_sheet_id and mini.google_page_id:
                sheet_url = urls.spreadsheet_url(
                    self.get_puzzle_sheet(None, mini, hunt), mini.google_page_id
                )
                links.append(f"[sheet]({sheet_url})")
            suffix = f" ({' · '.join(links)})" if links else ""
            if mini.solved:
                lines.append(f"{i}. ✅ **{mini.name}**{suffix} — {mini.solution}")
            else:
                lines.append(f"{i}. ⬜ **{mini.name}**{suffix} — unsolved")
        return "\n".join(lines)

    async def _write_numbered_mini(self, ctx, parent, number, write):
        """Run ``await write(mini)`` for *parent*'s mini *number* under the MINI's
        lock, as every other writer of a mini does (the dashboard's solve and
        unsolve, `!solve` in its thread). The number is resolved here, under the
        parent's lock the command holds; the write runs once that is released
        (after_puzzle_unlock), on the mini re-read under its own lock. The two
        locks are never held together. Afterwards the command's environment is
        pointed back at the parent, whose pin carries the mini list.

        Returns False (after replying) when the number is bad; otherwise True,
        with the write still to run if a lock is held."""
        try:
            mini = self.service.mini_by_number(parent.id, number)
        except ValueError as exc:
            await ctx.send(f":x: {exc}")
            return False
        mini_id, parent_id = mini.id, parent.id

        async def locked_write():
            try:
                async with self._relock_puzzle(ctx, mini_id) as fresh:
                    if fresh is None:
                        await ctx.send(f":x: Mini #{number} no longer exists \u2014 nothing recorded.")
                        return
                    after = await write(fresh)
            finally:
                self._refresh_environment(ctx, parent_id)
            if after is not None:
                await after()

        await after_puzzle_unlock(locked_write)
        return True

    @commands.command()
    @with_puzzle_mutex(wait=True)
    async def solve_mini(self, ctx, number: int, *args):
        """*Record the answer for a numbered mini of this puzzle.*

        Usage: `!solve_mini number answer`
        Example: `!solve_mini 2 BLUE WHALE`
        Run in the puzzle's channel; get the number from `!list_minis`."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            return await self.send_not_puzzle_channel(ctx)
        solution = " ".join(args).strip()
        if not solution:
            return await ctx.send(":x: Provide a solution: `!solve_mini 2 ANSWER`")
        hunt = self.get_hunt(ctx)

        async def write(mini):
            # Under the mini's lock. Returns what to do once it is released.
            if mini.solved:
                await ctx.send(f":x: {ALREADY_SOLVED}")
                return None
            # A stale meta sheet is a warning, not a failure: the solve is already
            # committed and the board push has already fired, so reporting it as an
            # error tells the operator the opposite of what happened. Mirrors
            # !solve / !unsolve. ValueError stays an early return -- that one really
            # is a user error.
            sheet_warning = None
            try:
                await self.service.solve(ctx.guild, hunt, mini, solution,
                                         solved_by=ctx.author.display_name,
                                         solver_id=ctx.author.id)
            except ValueError as exc:
                await ctx.send(f":x: {exc}")
                return None
            except AnswerCountShort as short:
                # The mini expects more answers than this would leave: the same
                # Solve / Just add / Cancel prompt `!solve` gives, for that mini.
                # It takes the mini's lock itself, so it runs after this one goes.
                async def prompt(short=short):
                    await self._solve_cut_short(ctx, mini, hunt, self._normalize_solution(
                        solution.split()), short, parent=puzzle)
                return prompt
            except SheetRefreshError as exc:
                sheet_warning = exc

            async def report():
                await self.info(ctx, update=True)  # the parent's pinned mini list
                await ctx.send(f":white_check_mark: Solved mini #{number}: **{solution}**")
                if sheet_warning:
                    await self._warn_stale_sheets(ctx, sheet_warning)
            return report

        await self._write_numbered_mini(ctx, puzzle, number, write)

    @commands.command()
    @with_puzzle_mutex(wait=True)
    async def unsolve_mini(self, ctx, number: int):
        """*Clear the recorded answer for a numbered mini of this puzzle.*

        Usage: `!unsolve_mini number`
        Example: `!unsolve_mini 2`
        Run in the puzzle's channel; get the number from `!list_minis`."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            return await self.send_not_puzzle_channel(ctx)
        hunt = self.get_hunt(ctx)

        async def write(mini):
            # As !solve_mini: the unsolve is committed before the meta refresh runs,
            # so a stale sheet is a warning. service.unsolve only began reporting
            # these with M27 -- before that they were swallowed and this handler had
            # nothing to catch.
            sheet_warning = None
            try:
                await self.service.unsolve(ctx.guild, hunt, mini)
            except ValueError as exc:
                await ctx.send(f":x: {exc}")
                return None
            except SheetRefreshError as exc:
                sheet_warning = exc

            async def report():
                await self.info(ctx, update=True)  # the parent's pinned mini list
                await ctx.send(f":white_check_mark: Mini #{number} unmarked as solved.")
                if sheet_warning:
                    await self._warn_stale_sheets(ctx, sheet_warning)
            return report

        await self._write_numbered_mini(ctx, puzzle, number, write)

    def _resolve_mini_to_delete(self, ctx, number):
        """Resolve which mini `!delete_mini` targets, from either context.

        Returns (mini, error_message): in the mini's own thread the current puzzle
        IS the mini and no number is wanted; in the minimeta's channel the number
        indexes its children (1-based, as `!list_minis` prints them). Exactly one
        of the pair is None.
        """
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            return None, ":x: Run this in a mini-puzzle's thread or its minimeta's channel."
        if puzzle.mini_of:
            if number is not None:
                return None, (":x: You're in a mini's own thread — `!delete_mini` with no "
                              "number deletes this one. Use a number from the minimeta's channel.")
            return puzzle, None
        if number is None:
            return None, (":x: Provide a number: `!delete_mini 2` (see `!list_minis`), or run "
                          "`!delete_mini` in the mini's own thread.")
        minis = self.service.get_minis(puzzle.id)
        if number < 1 or number > len(minis):
            return None, f":x: No mini #{number} — {len(minis)} mini(s) exist"
        return minis[number - 1], None

    @commands.command()
    @is_organiser()
    @with_puzzle_mutex(wait=False)
    async def delete_mini(self, ctx, number: Optional[int] = None):
        """*Permanently delete one mini-puzzle: its thread and its sheet tab (asks to confirm).*

        Usage: `!delete_mini [number]`
        Example: `!delete_mini 2`
        Run in the minimeta's channel with a number from `!list_minis`, or in the
        mini's own thread with no number. Organisers/admins only. Not recoverable."""
        mini, error = self._resolve_mini_to_delete(ctx, number)
        if error:
            return await ctx.send(error)
        assert mini is not None  # _resolve_mini_to_delete returns exactly one of the pair
        mini_id, name = mini.id, mini.name
        here = self.get_puzzle(ctx)         # the puzzle this channel belongs to
        assert here is not None             # _resolve_mini_to_delete refused otherwise
        home_id = here.id

        # Running in the mini's own thread deletes the channel we're talking in, so
        # the report goes to its parent — a later ctx.send would hit a dead thread.
        if mini.channel_id == ctx.channel.id:
            parent_channel = getattr(ctx.channel, "parent", None)
            report = parent_channel.send if parent_channel is not None else ctx.send
        else:
            report = ctx.send

        async def confirm_then_delete():
            # Confirm outside the lock (L1), as !delete_minis does, then take the
            # MINI's lock for the delete, as the dashboard's delete of a mini
            # does: whatever changes or deletes a mini holds that mini's lock
            # (user, 2026-12-13; locks.with_minis_lock_ids).
            if not await self._confirm_destructive(
                    ctx, f"Delete mini-puzzle **{name}**, its thread and its sheet tab?"):
                return
            try:
                async with self._relock_puzzle(ctx, mini_id) as fresh:
                    if fresh is None or not fresh.mini_of:
                        await ctx.send(":x: This mini no longer exists \u2014 nothing was deleted.")
                        return
                    await self._delete_mini_now(ctx, fresh, report)
            finally:
                self._refresh_environment(ctx, home_id)

        await after_puzzle_unlock(confirm_then_delete)

    async def _delete_mini_now(self, ctx, mini, report):
        """!delete_mini's delete, pin refresh and replies, under the mini's lock."""
        hunt = self.get_hunt(ctx)
        parent_id = mini.mini_of
        sheet_warning = None
        try:
            minimeta = await self.service.delete_mini(ctx.guild, hunt, mini)
        except SheetRefreshError as exc:
            # The mini is gone; the parent's sheet is stale (the error says which).
            sheet_warning = exc
            minimeta = PuzzleJsonDb.get_by_attr(id=parent_id)
        except Exception:
            logger.exception("Mini-puzzle deletion failed")
            return await ctx.send(":x: Mini-puzzle deletion failed")
        # ctx-free pin refresh: !info would resolve the deleted mini in thread context.
        await self.web_refresh_info(ctx.guild, hunt, minimeta)
        await report(f":white_check_mark: Deleted mini-puzzle **{mini.name}**.")
        if sheet_warning:
            await report(f":warning: {sheet_warning}")

    async def _store_clue_attachment(self, ctx, hunt):
        """Store the first image attached to ctx.message, if any.

        Returns (media_id, error_message). media_id is None when there is no
        attachment; error_message is None unless the attachment was refused.
        """
        attachments = getattr(ctx.message, "attachments", None) or []
        if not attachments:
            return None, None
        att = attachments[0]
        raw = await att.read()
        try:
            media = ingest_image_bytes(
                hunt_id=hunt.id,
                filename=att.filename or "image",
                raw=raw,
                origin="discord",
                db=MediaJsonDb,
            )
        except MediaRejected as exc:
            return None, str(exc)
        if media.tile_status == "pending":
            schedule_tiling(media, MediaJsonDb,
                             after=functools.partial(self.service.notifier.board_changed, hunt))
        return media.id, None

    @commands.hybrid_command(name="clue", description="Log a freeform clue/observation, optionally with an image")
    async def clue(self, ctx, *, note: str = ""):
        """*Log a freeform clue/observation to the evidence sheet.*

        Usage: `!clue text` (attach an image to log a picture too)
        Example: `!clue every answer starts with a chemical element`
        Run in a puzzle channel to log the clue from that puzzle; run anywhere
        else in the hunt to log it with no source puzzle. The text is optional
        when you attach an image. For several at once use `!clues`."""
        puzzle = self.get_puzzle(ctx)
        hunt = self.get_hunt(ctx)
        if hunt is None:
            return await ctx.send(
                ":x: This channel isn't part of a hunt, so clues can't be logged here.")
        media_id, error = await self._store_clue_attachment(ctx, hunt)
        if error:
            return await ctx.send(f":warning: {error}")
        if not note.strip() and media_id is None:
            await ctx.send(":warning: No clue text or image provided.")
            return
        try:
            await self.service.log_clues(hunt, puzzle, [note.strip()], media_id=media_id)
        except RuntimeError as exc:
            if str(exc) not in MINI_REFUSALS:
                raise
            return await ctx.send(f":x: {MINI_REFUSALS[str(exc)]}")
        asyncio.create_task(self.service.refresh_evidence_safe(hunt))
        if puzzle is not None:
            asyncio.create_task(self.service.refresh_informs_targets(hunt, puzzle))
            if media_id is not None:
                # The pin lists the puzzle's source evidence images.
                await self.web_refresh_info(ctx.guild, hunt, puzzle)
        where = f" from **{puzzle.name}**" if puzzle is not None else ""
        what = "Clue" if media_id is None else "Clue with image"
        await ctx.send(f":pencil: {what} logged{where}.")

    @commands.hybrid_command(name="clues", description="Log several clues at once (quote any clue with spaces)")
    async def clues(self, ctx, *, items: str):
        """*Log several clues at once; quote any clue that contains spaces.*

        Usage: `!clues item1 item2 "multi word item" ...`
        Example: `!clues APPLE BANANA "CHERRY BOMB" DURIAN`
        Run in a puzzle channel. For a single freeform clue use `!clue`."""
        import shlex
        puzzle = self.get_puzzle(ctx)
        hunt = self.get_hunt(ctx)
        if puzzle is None:
            return await self.send_not_puzzle_channel(ctx)
        if not items.strip():
            await ctx.send(":warning: No items provided.")
            return
        try:
            notes = shlex.split(items)
        except ValueError:
            await ctx.send(
                ":warning: Couldn't parse that — check your quotes are balanced "
                "(a stray `'` or `\"` will confuse it)."
            )
            return
        if not notes:
            await ctx.send(":warning: No items provided.")
            return
        try:
            await self.service.log_clues(hunt, puzzle, notes)
        except RuntimeError as exc:
            if str(exc) not in MINI_REFUSALS:
                raise
            return await ctx.send(f":x: {MINI_REFUSALS[str(exc)]}")
        asyncio.create_task(self.service.refresh_evidence_safe(hunt))
        asyncio.create_task(self.service.refresh_informs_targets(hunt, puzzle))
        await ctx.send(f":pencil: {len(notes)} clue{'s' if len(notes) != 1 else ''} logged from **{puzzle.name}**.")

    def create_additional_sheet_list(self, ctx=None, puzzle: Optional[PuzzleData] = None, hunt: Optional[HuntData] = None):
        assert puzzle is not None  # callers always pass it; default is keyword-style only
        sheet_links = ""
        count = 1
        for sheet in puzzle.additional_sheets:
            # Resolved per sheet: two extras on one puzzle can be in different
            # places once a target has been solved (M15/H3).
            spreadsheet_url = urls.spreadsheet_url(
                self.get_additional_sheet_spreadsheet(ctx, sheet, hunt),
                sheet.google_page_id)
            sheet_links += f"{count}. [{sheet.puzzle_name}]({spreadsheet_url})\n"
            count+=1
        return sheet_links

    def create_hunt_sheet_list(self, hunt, sheets):
        """Numbered markdown links for a hunt's OWN working sheets.

        Sibling of create_additional_sheet_list rather than a widening of it: that
        one picks the spreadsheet from puzzle.solved, and a hunt sheet is never
        solved -- it always lives on the hunt's main spreadsheet.
        """
        sheet_links = ""
        for count, sheet in enumerate(sheets, start=1):
            spreadsheet_url = urls.spreadsheet_url(
                hunt_sheet_location(hunt, sheet.google_page_id).spreadsheet_id,
                sheet.google_page_id)
            thread = f" · <#{sheet.thread_id}>" if sheet.thread_id else ""
            sheet_links += f"{count}: [{sheet.puzzle_name}]({spreadsheet_url}){thread}\n"
        return sheet_links

    @commands.command(
        name="sync",
        description="Sync all puzzles in the category to the group (organiser only)",
        aliases=["sync_meta", "sync_feeders", "sync_round"],
    )
    @is_organiser()
    # Deliberately no with_puzzle_mutex: that locks only the puzzle in context
    # (the group's target), and !sync writes EVERY member's edges. Like the
    # convert commands, it takes the whole group in one sorted puzzles_lock
    # below instead — a second, nested acquisition is what creates a lock-order
    # cycle (H5, see bot/core/locks.py).
    async def sync(self, ctx):
        """*Tag every puzzle in this category to the category's group with its default edge.*

        Usage: `!sync`
        Example: `!sync`
        Run in a group's main channel. Organisers/admins only. It does nothing from
        a general chat that sits outside its own group's category (a folded group's).
        Aliases: `!sync_meta`, `!sync_feeders`."""
        if self.get_channel_type(ctx) not in GROUP_TYPES:
            await ctx.send(":x: This does not appear to be a main group channel")
            return
        if await self._refuse_displaced_chat(ctx, "sync"):
            return
        hunt = self.get_hunt(ctx)
        meta_category = ctx.channel.category
        target_group = TagGroupJsonDb.get_by_attr(category_id=meta_category.id)
        if not target_group:
            await ctx.send(":x: Could not find the group for this category.")
            return

        default_edge = TYPE_DEFAULTS.get(target_group.type, {}).get("default_edge", "feeds")

        # In a split round, puzzles moved into the solved/overflow categories are
        # tracked only via TagGroupCategoryDb (not TagGroupJsonDb.category_id), so
        # a plain meta_category.channels walk silently misses them (#15).
        sync_categories = [meta_category]
        seen_category_ids = {meta_category.id}
        for row in category_layout.group_categories(target_group, TagGroupCategoryDb):
            if row.category_id in seen_category_ids:
                continue
            extra_category = discord.utils.get(ctx.guild.categories, id=row.category_id)
            if extra_category is not None:
                sync_categories.append(extra_category)
                seen_category_ids.add(extra_category.id)

        # Which puzzles this sync will write. Resolved BEFORE the lock (the same
        # pre-existing window convert_lock_ids and the delete edges have: a puzzle
        # whose channel appears after this walk is not covered), because we need
        # the id set to take the lock.
        member_ids = []
        skipped_minis = []
        for category in sync_categories:
            for channel in category.channels:
                puz = PuzzleJsonDb.get_by_attr(channel_id=channel.id)
                if puz is None:
                    continue
                if puz.id == target_group.target_puzzle_id:
                    continue
                if puz.mini_of:
                    skipped_minis.append(puz.name)   # a mini takes no group tag
                    continue
                member_ids.append(puz.id)

        updated = 0
        errors = []
        touched = []
        # ONE sorted acquisition (H5) over every puzzle this writes — the puzzles
        # being tagged in, plus the target this used to hold via with_puzzle_mutex.
        # Without the members' own locks, a command already in flight on one of
        # them commits its pre-sync snapshot afterwards and its tag-edge diff
        # silently deletes the edge we just wrote (#27).
        #
        # Spelled out rather than reusing convert_lock_ids: sync's set is the
        # puzzles found in the CATEGORIES (which may not be members yet), not the
        # group's current membership. Sorted acquisition over a subset of the same
        # global key space is still cycle-free.
        lock_ids = set(member_ids)
        if target_group.target_puzzle_id:
            lock_ids.add(target_group.target_puzzle_id)
        async with puzzles_lock(lock_ids):
            for puzzle_id in member_ids:
                # Re-read under the lock rather than trusting the pre-lock scan:
                # commit() writes the object it is handed field by field, so a
                # stale snapshot would clobber a concurrent write (H4).
                puz = PuzzleJsonDb.get_by_attr(id=puzzle_id)
                if puz is None:
                    continue
                try:
                    # Feeds lines are written once for the whole sync, below,
                    # not once per puzzle.
                    await self.service.tag_edge_only(puz, target_group, default_edge,
                                                     guild=None, refresh_headers=False,
                                                     glyph_guild=ctx.guild)
                    updated += 1
                except Exception as exc:
                    errors.append((puz.name, str(exc)))
                touched.append(puz)

        hunt = self.get_hunt(ctx)
        if touched:
            # One write per spreadsheet; never raises.
            await self.service.refresh_header_links(hunt, touched, reload=True)

        msg = f":white_check_mark: Synced {updated} puzzle(s) to {target_group.name}"
        if errors:
            msg += f" ({len(errors)} failure(s))"
        if skipped_minis:
            msg += f"; skipped {len(skipped_minis)} mini(s), which take no group tag"
        await ctx.send(msg)

    async def _tag_or_refuse(self, ctx, call) -> bool:
        """Await a service tag call; on a mini's refusal say so and return False
        (nothing was changed). Any other error propagates as before."""
        try:
            await call
        except RuntimeError as exc:
            message = MINI_REFUSALS.get(str(exc))
            if message is None:
                raise
            await ctx.send(f":x: {message}")
            return False
        return True

    @commands.hybrid_command(
        name="feeds",
        description="Tag this puzzle as a feeder to a group",
        aliases=["add_to_meta", "add_to_round"],
    )
    @app_commands.autocomplete(meta_code=group_code_autocomplete)
    @app_commands.describe(answer="One answer (text or its number); leave empty for the whole puzzle")
    @with_puzzle_mutex(wait=True)
    async def feeds(self, ctx, meta_code, *, answer: str = ""):
        """*Tag this puzzle as a feeder of a group (adds a "feeds" edge).*

        Usage: `!feeds meta_code [answer]`
        Example: `!feeds AB12CD` or `!feeds AB12CD GREY WHALE`
        Run in the feeder puzzle's channel; `meta_code` is the target group's 6-char code.
        A group name works too, unquoted (quote it only if the bot asks).
        With an answer (its text or number), only that answer is placed on the group.
        If this is the puzzle's first meta, its channel moves into that meta's category;
        a later meta leaves the channel where it is (`!feeds_only` moves it there).
        Given answers: `!feeds mini answer` places one of this puzzle's given answers on a mini.
        Alias: `!add_to_meta`."""
        if self.get_channel_type(ctx) == "Hunt":
            await self.send_not_puzzle_channel(ctx)
            return
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            return await self.send_not_puzzle_channel(ctx)
        split = self._given_split(ctx, puzzle, meta_code, answer)
        if split is not None:
            return await self._place_given_cmd(ctx, puzzle, split, only=False)
        target_group, answer = await self.resolve_group_and_answer(ctx, meta_code, answer)
        if not target_group:
            return
        if answer.strip():
            return await self._place_answer_cmd(ctx, puzzle, target_group, answer, only=False)
        before = await self._feeding_counts_for(ctx, target_group)
        if not await self._tag_or_refuse(ctx, self.service.tag_with_edge(
                puzzle, target_group, "feeds", guild=self.get_guild(ctx), move_channel=True)):
            return
        await ctx.send(
            f":white_check_mark: This puzzle now feeds {target_group.name}. Meta sheets are being updated."
            + await self._overfill_line(ctx, target_group, before))

    @commands.hybrid_command(
        name="feeds_only",
        description="Assign this puzzle as a feeder, removing other feeder assignments",
        aliases=["move_to_meta", "move_to_round"],
    )
    @app_commands.autocomplete(meta_code=group_code_autocomplete)
    @app_commands.describe(answer="One answer (text or its number); leave empty for the whole puzzle")
    @with_puzzle_mutex(wait=True)
    async def feeds_only(self, ctx, meta_code, *, answer: str = ""):
        """*Assign this puzzle as a feeder of a group, removing other feeder tags and moving its channel.*

        Usage: `!feeds_only meta_code [answer]`
        Example: `!feeds_only AB12CD` or `!feeds_only AB12CD GREY WHALE`
        Run in the feeder puzzle's channel; `meta_code` is the target group's 6-char code.
        A group name works too, unquoted (quote it only if the bot asks).
        With an answer (its text or number), only that answer moves to the group; the channel stays.
        Use `!feeds` to add without moving. Alias: `!move_to_meta`.
        Given answers: `!feeds_only mini answer` places one on that mini alone."""
        if self.get_channel_type(ctx) == "Hunt":
            await self.send_not_puzzle_channel(ctx)
            return
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            return await self.send_not_puzzle_channel(ctx)
        split = self._given_split(ctx, puzzle, meta_code, answer)
        if split is not None:
            return await self._place_given_cmd(ctx, puzzle, split, only=True)
        target_group, answer = await self.resolve_group_and_answer(ctx, meta_code, answer)
        if not target_group:
            return
        if answer.strip():
            return await self._place_answer_cmd(ctx, puzzle, target_group, answer, only=True)
        before = await self._feeding_counts_for(ctx, target_group)
        if not await self._tag_or_refuse(ctx, self.service.tag_edge_only(
                puzzle, target_group, "feeds", self.get_guild(ctx))):
            return
        await ctx.send(
            f":white_check_mark: This puzzle is now assigned to {target_group.name}. Meta sheets are being updated."
            + await self._overfill_line(ctx, target_group, before))

    @commands.hybrid_command(
        name="remove_from",
        description="Remove the puzzle from a group",
        aliases=["remove_from_meta", "remove_from_round"],
    )
    @app_commands.autocomplete(meta_code=group_code_autocomplete)
    @app_commands.describe(answer="One answer (text or its number); leave empty for the whole puzzle")
    @with_puzzle_mutex(wait=True)
    async def remove_from(self, ctx, meta_code, *, answer: str = ""):
        """*Remove this puzzle from a group, deleting whatever edge tied it there.*

        Usage: `!remove_from meta_code [answer]`
        Example: `!remove_from AB12CD` or `!remove_from AB12CD GREY WHALE`
        Run in the puzzle's channel; `meta_code` is the group's 6-char code.
        A group name works too, unquoted (quote it only if the bot asks).
        With an answer (its text or number), only that answer leaves the group; the puzzle
        leaves it too once none of its answers is there.
        Given answers: `!remove_from mini answer` takes one off that mini.
        Alias: `!remove_from_meta`."""
        if self.get_channel_type(ctx) == "Hunt":
            await self.send_not_puzzle_channel(ctx)
            return
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            return await self.send_not_puzzle_channel(ctx)
        split = self._given_split(ctx, puzzle, meta_code, answer)
        if split is not None:
            return await self._unplace_given_cmd(ctx, puzzle, split)
        target_group, answer = await self.resolve_group_and_answer(ctx, meta_code, answer)
        if not target_group:
            return
        if puzzle.id == target_group.target_puzzle_id:
            await ctx.send(":x: You can't remove the target puzzle from its own group!")
            return
        if answer.strip():
            return await self._unplace_answer_cmd(ctx, puzzle, target_group, answer)
        if target_group.id not in (puzzle.tags or []):
            await ctx.send(f":x: This puzzle isn't in {target_group.name}.")
            return
        await self.service.untag_from(puzzle, target_group, guild=self.get_guild(ctx),
                                      rehome=True)
        await ctx.send(
            f":white_check_mark: This puzzle has been removed from {target_group.name}.")

    async def _resolve_answer(self, ctx, puzzle, ref):
        """The answer row `ref` names, or None after replying why not."""
        if not (puzzle.answers or []):
            await ctx.send(":x: This puzzle has no answers yet.")
            return None
        try:
            return find_answer(puzzle, ref)
        except ValueError:
            await ctx.send(f":x: `{ref.strip().upper()}` matches more than one answer — "
                           f"give its position instead.\n{self._list_answers(puzzle)}")
        except LookupError:
            await ctx.send(f":x: No answer matches `{ref.strip().upper()}`.\n"
                           f"{self._list_answers(puzzle)}")
        return None

    async def _feeding_counts_for(self, ctx, group):
        """Feeding counts for a group the board calls a meta (its derived kind,
        not its stored type), else None (nothing to warn about). Also None when
        the count is unconfirmed or unknown: that can never warn, and a tag
        doesn't change it, so the second whole-hunt read is skipped. Both
        reads run off the event loop."""
        if not matching.takes_feeding_answers(
                await asyncio.to_thread(self.service.group_meta_kind, group)):
            return None
        before = await asyncio.to_thread(self.service.feeding_counts,
                                         self.get_hunt(ctx), group)
        if not before.confirmed or before.need is None:
            return None
        return before

    async def _overfill_line(self, ctx, group, before):
        """A new-line warning when this change pushed a confirmed meta over its count."""
        if before is None:
            return ""
        after = await asyncio.to_thread(self.service.feeding_counts,
                                        self.get_hunt(ctx), group)
        if not matching.is_overfill(before, after):
            return ""
        return (f"\n⚠ {group.name} now has {after.assigned + after.pending} "
                f"of an expected {after.expected}.")

    async def _place_answer_cmd(self, ctx, puzzle, group, ref, *, only):
        row = await self._resolve_answer(ctx, puzzle, ref)
        if row is None:
            return
        warning = None
        before = await self._feeding_counts_for(ctx, group)
        try:
            await self.service.place_answer(puzzle, group, row.id, only=only,
                                            guild=self.get_guild(ctx))
        except SheetRefreshError as exc:
            warning = exc
        except ValueError as exc:
            if str(exc) == "mini":
                await ctx.send(":x: A mini-puzzle's answers feed its minimeta, "
                               "so they can't be assigned to a meta.")
            else:
                await ctx.send(f":x: {group.name} has no metapuzzle, "
                               "so an answer can't feed it.")
            return
        if warning is not None:
            await self._warn_stale_sheets(ctx, warning)
        word = "only " if only else ""
        await ctx.send(f":white_check_mark: `{row.answer}` now feeds {word}{group.name}. "
                       "Meta sheets are being updated."
                       + await self._overfill_line(ctx, group, before))

    async def _unplace_answer_cmd(self, ctx, puzzle, group, ref):
        row = await self._resolve_answer(ctx, puzzle, ref)
        if row is None:
            return
        warning = None
        try:
            await self.service.unplace_answer(puzzle, group, row.id,
                                              guild=self.get_guild(ctx))
        except SheetRefreshError as exc:
            warning = exc
        except ValueError:
            await ctx.send(f":x: `{row.answer}` isn't assigned to {group.name}.")
            return
        if warning is not None:
            await self._warn_stale_sheets(ctx, warning)
        await ctx.send(f":white_check_mark: `{row.answer}` no longer feeds {group.name}.")

    async def _feeds_nothing_cmd(self, ctx, answer, on):
        if self.get_channel_type(ctx) == "Hunt":
            await self.send_not_puzzle_channel(ctx)
            return
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            return await self.send_not_puzzle_channel(ctx)
        text = answer.strip()
        if text and not text.isdigit() and not puzzle.mini_of and puzzle.given_answers:
            try:
                given_row = find_given_by_text(puzzle, text)
            except LookupError:
                given_row = None
            except ValueError:
                await ctx.send(f":x: `{text.upper()}` matches more than one given "
                               "answer. Nothing changed.")
                return
            if given_row is not None:
                if not self._is_own_answer(puzzle, text):
                    return await self._given_feeds_nothing_cmd(ctx, puzzle, given_row, on)
                return await self._feeds_nothing_which(ctx, puzzle, given_row, answer, on)
        await self._feeds_nothing_own(ctx, puzzle, answer, on)

    @staticmethod
    def _is_own_answer(puzzle, text):
        """Whether *text* names one of the puzzle's own answers (by text; a
        text two of them share counts)."""
        if not (puzzle.answers or []):
            return False
        try:
            find_answer(puzzle, text)
        except LookupError:
            return False
        except ValueError:
            return True
        return True

    async def _feeds_nothing_which(self, ctx, puzzle, given_row, answer, on):
        """The text is both an own and a given answer: ask which (outside any
        lock), then act on the one chosen."""
        puzzle_id, answer_id = puzzle.id, given_row.id
        text = answer.strip().upper()

        async def ask_then_act():
            view = ChoiceView(ctx.author.id, [
                ("own", "Own answer", discord.ButtonStyle.primary),
                ("given", "Given answer", discord.ButtonStyle.primary),
                ("cancel", "Cancel", discord.ButtonStyle.secondary),
            ])
            view.message = await ctx.send(
                f"Is `{text}` this puzzle's own answer, or the given answer?", view=view)
            await view.wait()
            if view.value == "own":
                async with self._relock_puzzle(ctx, puzzle_id) as fresh:
                    if fresh is None:
                        await ctx.send(":x: This puzzle no longer exists \u2014 nothing changed.")
                        return
                    await self._feeds_nothing_own(ctx, fresh, answer, on)
            elif view.value == "given":
                await self._given_under_lock(
                    ctx, puzzle_id, answer_id, self._given_feeds_nothing_act(ctx, on))
            else:
                await ctx.send("Nothing changed.")

        await after_puzzle_unlock(ask_then_act)

    async def _given_feeds_nothing_cmd(self, ctx, puzzle, given_row, on):
        await after_puzzle_unlock(lambda: self._given_under_lock(
            ctx, puzzle.id, given_row.id, self._given_feeds_nothing_act(ctx, on)))

    def _given_feeds_nothing_act(self, ctx, on):
        async def act(fresh, mini, answer):
            try:
                await self.service.set_given_feeds_nothing(
                    self.get_hunt(ctx), fresh, answer.id, on)
            except GivenOnMini:
                await ctx.send(self._GIVEN_ON_MINI)
                return
            except LookupError:
                await ctx.send(self._GIVEN_GONE)
                return
            if on:
                await ctx.send(f":white_check_mark: Given answer `{answer.answer}` feeds nothing.")
            else:
                await ctx.send(f":white_check_mark: Given answer `{answer.answer}` "
                               "can be placed again.")
        return act

    async def _feeds_nothing_own(self, ctx, puzzle, answer, on):
        row = None
        if answer.strip():
            row = await self._resolve_answer(ctx, puzzle, answer)
            if row is None:
                return
        warning = None
        try:
            await self.service.set_feeds_nothing(puzzle, row.id if row else None, on,
                                                 guild=self.get_guild(ctx))
        except SheetRefreshError as exc:
            warning = exc
        if warning is not None:
            await self._warn_stale_sheets(ctx, warning)
        if on:
            msg = (f"`{row.answer}` feeds nothing, so it's out of the Meta Matching tab's unassigned list."
                   if row else "This puzzle feeds nothing, so it and its answers are out "
                               "of the Meta Matching tab's unassigned list.")
        else:
            msg = (f"`{row.answer}` is back in the Meta Matching tab's unassigned list."
                   if row else "This puzzle is back in the Meta Matching tab's unassigned list.")
        await ctx.send(f":white_check_mark: {msg}")

    @commands.hybrid_command(
        name="feeds_nothing",
        description="Mark this puzzle (or one answer) as feeding no meta",
        aliases=["no_meta"],
    )
    @app_commands.describe(answer="One answer (text or its number); leave empty for the whole puzzle")
    @with_puzzle_mutex(wait=True)
    async def feeds_nothing(self, ctx, *, answer: str = ""):
        """*Mark this puzzle, or one answer, as feeding nothing: out of the Meta Matching unassigned list.*

        Usage: `!feeds_nothing [answer]`
        Example: `!feeds_nothing` or `!feeds_nothing GREY WHALE`
        The whole-puzzle form drops its feeds tags. Undo with `!feeds_something`.
        A given answer works too: `!feeds_nothing ARIEL` (asks if it is also an own answer).
        Alias: `!no_meta`."""
        await self._feeds_nothing_cmd(ctx, answer, True)

    @commands.hybrid_command(
        name="feeds_something",
        description="Put this puzzle (or one answer) back in the Meta Matching unassigned list",
    )
    @app_commands.describe(answer="One answer (text or its number); leave empty for the whole puzzle")
    @with_puzzle_mutex(wait=True)
    async def feeds_something(self, ctx, *, answer: str = ""):
        """*Undo "feeds nothing": put this puzzle, or one answer, back in the Meta Matching unassigned list.*

        Usage: `!feeds_something [answer]`
        Example: `!feeds_something` or `!feeds_something GREY WHALE`
        It places nothing; assign with `!feeds`. A given answer works too:
        `!feeds_something ARIEL`; place it on a mini with `!feeds mini ARIEL`."""
        await self._feeds_nothing_cmd(ctx, answer, False)

    @commands.hybrid_command(
        name="informs",
        description="Tag this puzzle as informing a group (capstone)",
    )
    @app_commands.autocomplete(meta_code=group_code_autocomplete)
    @with_puzzle_mutex(wait=True)
    async def informs(self, ctx, meta_code):
        """*Tag this puzzle as informing a group (adds an "informs" edge), without moving it.*

        Usage: `!informs meta_code`
        Example: `!informs AB12CD`
        Run in the puzzle's channel; `meta_code` is the target group's 6-char code.
        An informer contributes to the meta without being a standard feeder.
        Use `!informs_only` to also clear other informer tags."""
        if self.get_channel_type(ctx) == "Hunt":
            await self.send_not_puzzle_channel(ctx)
            return
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            return await self.send_not_puzzle_channel(ctx)
        target_group = await self.resolve_target_group(ctx, meta_code)
        if not target_group:
            return
        if not await self._tag_or_refuse(ctx, self.service.tag_with_edge(
                puzzle, target_group, "informs", guild=self.get_guild(ctx))):
            return
        await ctx.send(
            f":white_check_mark: This puzzle now informs {target_group.name}. Meta sheets are being updated.")

    @commands.hybrid_command(
        name="informs_only",
        description="Assign this puzzle as an informer, removing other informer assignments",
    )
    @app_commands.autocomplete(meta_code=group_code_autocomplete)
    @with_puzzle_mutex(wait=True)
    async def informs_only(self, ctx, meta_code):
        """*Assign this puzzle as an informer of a group, removing its other informer tags.*

        Usage: `!informs_only meta_code`
        Example: `!informs_only AB12CD`
        Run in the puzzle's channel; `meta_code` is the target group's 6-char code.
        Use `!informs` to add without clearing others."""
        if self.get_channel_type(ctx) == "Hunt":
            await self.send_not_puzzle_channel(ctx)
            return
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            return await self.send_not_puzzle_channel(ctx)
        target_group = await self.resolve_target_group(ctx, meta_code)
        if not target_group:
            return
        if not await self._tag_or_refuse(ctx, self.service.tag_edge_only(
                puzzle, target_group, "informs", guild=None,
                glyph_guild=self.get_guild(ctx))):
            return
        await ctx.send(
            f":white_check_mark: This puzzle is now assigned to {target_group.name}. Meta sheets are being updated.")

    @commands.hybrid_command(
        name="groups_with",
        description="Tag this puzzle into a group with 'none' edge (non-contributing)",
    )
    @app_commands.autocomplete(meta_code=group_code_autocomplete)
    @with_puzzle_mutex(wait=True)
    async def groups_with(self, ctx, meta_code):
        """*Add this puzzle to a group without contributing to its meta (a "none" edge).*

        Usage: `!groups_with meta_code`
        Example: `!groups_with AB12CD`
        Run in the puzzle's channel; `meta_code` is the target group's 6-char code.
        Use `!groups_only_with` to also clear other "none" tags."""
        if self.get_channel_type(ctx) == "Hunt":
            await self.send_not_puzzle_channel(ctx)
            return
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            return await self.send_not_puzzle_channel(ctx)
        target_group = await self.resolve_target_group(ctx, meta_code)
        if not target_group:
            return
        if not await self._tag_or_refuse(ctx, self.service.tag_with_edge(
                puzzle, target_group, "none", guild=self.get_guild(ctx))):
            return
        await ctx.send(
            f":white_check_mark: This puzzle is now in {target_group.name}.")

    @commands.hybrid_command(
        name="groups_only_with",
        description="Assign this puzzle to a group with 'none' edge, removing other none assignments",
    )
    @app_commands.autocomplete(meta_code=group_code_autocomplete)
    @with_puzzle_mutex(wait=True)
    async def groups_only_with(self, ctx, meta_code):
        """*Assign this puzzle to a group with a non-contributing "none" edge, removing its other "none" tags.*

        Usage: `!groups_only_with meta_code`
        Example: `!groups_only_with AB12CD`
        Run in the puzzle's channel; `meta_code` is the target group's 6-char code.
        Use `!groups_with` to add without clearing others."""
        if self.get_channel_type(ctx) == "Hunt":
            await self.send_not_puzzle_channel(ctx)
            return
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            return await self.send_not_puzzle_channel(ctx)
        target_group = await self.resolve_target_group(ctx, meta_code)
        if not target_group:
            return
        if not await self._tag_or_refuse(ctx, self.service.tag_edge_only(
                puzzle, target_group, "none", guild=None,
                glyph_guild=self.get_guild(ctx))):
            return
        await ctx.send(
            f":white_check_mark: This puzzle is now assigned to {target_group.name}.")

    async def _round_impl(self, ctx, round_name, command):
        """Round creation handler — delegates to PuzzleService.create_round.

        The command string determines round type:
          !r / !round       → Metapuzzle (creates meta puzzle named "name - meta")
          !mp / !metapuzzle → Metapuzzle (creates meta puzzle named "name")
          !capstone / !cs   → Capstone (creates meta puzzle)
          !runaround / !ra  → Runaround (creates meta puzzle, source_mode=subtree)
          !new_group / !group / !g → Group (no meta puzzle)
        (!round is a hidden legacy alias of !new_group but keeps its old type.)
        """
        from bot.core.puzzle_service import GROUP_TYPE_INPUT_ALIASES

        command_key = command.casefold()

        # command_map: key → input label (the type as offered to the user; see
        # GROUP_TYPE_INPUT_ALIASES for how it maps to the stored type).
        command_map = {
            "r": "Round",
            "round": "Round",
            "mp": "Metapuzzle",
            "metapuzzle": "Metapuzzle",
            "capstone": "Capstone",
            "cs": "Capstone",
            "runaround": "Runaround",
            "ra": "Runaround",
            "group": "Group",
            "g": "Group",
            "new_group": "Group",
        }

        input_label = command_map[command_key]
        group_type = GROUP_TYPE_INPUT_ALIASES.get(input_label, input_label)
        hunt = self.get_hunt(ctx)
        # The sole caller (!round) refuses outside a Hunt channel, where
        # cog_before_invoke always resolves the hunt. Named because the create
        # lock below is keyed on hunt.id.
        assert hunt is not None
        parsed = split_names(round_name)
        if parsed.is_list:
            # `!mp A, B, C`: shown back and confirmed, then each is made (name lists).
            await self._group_list_cmd(ctx, hunt, parsed, input_label, group_type)
            return None, None       # the list said everything itself
        round_name = parsed.single  # a quoted name with a comma loses its quotes

        new_round, puzzle, code = await self._create_one_group(
            ctx, hunt, round_name, input_label, group_type)
        if code == "round_exists":
            await ctx.send(
                f":exclamation: **{group_type} {round_name}** already exists in this "
                "hunt or will lead to a duplicate channel name, please use a "
                "different name."
            )
        elif code == "puzzle_name_clash":
            await ctx.send(
                f":exclamation: **{group_type} {round_name}** will cause a puzzle "
                "name clash within this hunt, please use a different name."
            )
        elif code in ("no_category_space", "category_exists"):
            await ctx.send(
                ":exclamation: Category creation failed — server may be full or "
                "the category already exists."
            )
        elif code == "guild_full":
            await ctx.send(
                ":x: There is not enough space on the server to create a new group, "
                "please inform the moderators. Nothing was created.")
        elif code == "no_group_file":
            await ctx.send(
                ":x: The group named after `sheet=` has no spreadsheet to share, and "
                "can't have one. Nothing was created.")
        return new_round, puzzle    # (None, None) when it failed: the error was sent above

    # Why a group in a list was not created, by create_tag_group's refusal code.
    _GROUP_LIST_REASON = {
        "round_exists": "already exists, or would duplicate a channel name",
        "puzzle_name_clash": "a puzzle with its target's name already exists",
        "no_category_space": "its category could not be created (server full?)",
        "category_exists": "its category already exists",
        "no_space": "not enough room on the server",
        "guild_full": "not enough room on the server",
        "no_group_file": "the group named after `sheet=` has no spreadsheet to share",
    }

    async def _create_one_group(self, ctx, hunt, round_name, input_label, group_type):
        """One group, under the hunt's create lock. Returns (group, target puzzle or
        None, None), or (None, None, refusal code). Says nothing itself: a single
        create and a list report it differently."""
        from bot.core.notifier import DiscordNotifier
        from bot.core.puzzle_service import default_source_mode_for, meta_puzzle_name_for

        meta_puzzle_name = meta_puzzle_name_for(input_label, round_name)
        try:
            notifier = DiscordNotifier(self.bot)
            # Same per-hunt create lock as the web /metas route: create_tag_group
            # runs its OWN duplicate check internally and then awaits Discord for
            # seconds before committing the row, so the whole call has to be the
            # critical section or two concurrent !round's both pass the check.
            async with hunt_create_lock(hunt.id):
                new_round, puzzle = await self.service.create_tag_group(
                    ctx.guild, hunt, round_name,
                    notifier=notifier,
                    meta_puzzle_name=meta_puzzle_name,
                    round_type=group_type,
                    sheet_group=_NEW_TARGET_SHEET_GROUP.get(),
                )
            # Post-create: some types override the column's source_mode default.
            source_mode = default_source_mode_for(group_type)
            if source_mode:
                await self.service.set_source_mode(hunt, new_round, source_mode)
            return new_round, puzzle, None
        except RuntimeError as exc:
            return None, None, str(exc)

    def _groups_that_fit(self, guild) -> int:
        """How many more groups the server has room for, as `!new_group`'s own
        check counts it: five channels and one category each."""
        channels = self.MAX_CHANNELS_PER_GUILD - len(guild.channels)
        categories = self.MAX_CATEGORIES - len(guild.categories)
        return max(0, min(channels // 5, categories))

    async def _group_list_cmd(self, ctx, hunt, parsed: NameList, input_label, group_type):
        """`!mp A, B, C` (any of !new_group's aliases): confirm the list, then
        create each group, one after another. The command holds no puzzle lock
        (it runs in the hunt's channel), so the prompt needs no hand-off."""
        from bot.core.puzzle_service import meta_puzzle_name_for

        noun = input_label.lower()
        notes, skip = {}, set()
        for name in parsed.names:
            target_name = meta_puzzle_name_for(input_label, name)
            if TagGroupJsonDb.check_duplicates_in_hunt(name, hunt):
                notes[name] = "already exists, will be skipped"
            elif target_name and PuzzleJsonDb.check_duplicates_in_hunt(target_name, hunt.id):
                notes[name] = (f"a puzzle named {self._shown(target_name)} already exists, "
                               "will be skipped")
            else:
                continue
            skip.add(name)
        wanted = [n for n in parsed.names if n not in skip]
        fits = self._groups_that_fit(ctx.guild)
        warning = None
        if len(wanted) > fits:
            warning = (f":warning: The server has room for about {fits} more "
                       f"{'group' if fits == 1 else 'groups'} (five channels and a category "
                       "each). The rest will not be created.")
        choice = await self._confirm_name_list(
            ctx, parsed, noun=noun, notes=notes, skip=skip, warning=warning)
        if choice is None:
            return
        if choice == "one":
            whole = parsed.raw.strip()
            if await self.check_available_space(ctx, 5, 1) is False:
                return await ctx.send(":x: There is not enough enough space on the server to "
                                      "create a new group, please inform the moderators.")
            tag_group, puzzle, code = await self._create_one_group(
                ctx, hunt, whole, input_label, group_type)
            made = ([self._group_made(whole, puzzle)] if tag_group is not None else [])
            missed = ([] if tag_group is not None
                      else [(whole, self._GROUP_LIST_REASON.get(code or "", "could not be created"))])
            return await ctx.send(self._list_report(noun, made, missed))
        made, missed = [], []
        for name in wanted:
            if await self.check_available_space(ctx, 5, 1) is False:
                missed.append((name, self._GROUP_LIST_REASON["no_space"]))
                continue
            tag_group, puzzle, code = await self._create_one_group(
                ctx, hunt, name, input_label, group_type)
            if tag_group is not None:
                made.append(self._group_made(name, puzzle))
            else:
                missed.append((name, self._GROUP_LIST_REASON.get(code or "", "could not be created")))
        await ctx.send(self._list_report(noun, made, missed))

    def _group_made(self, name, puzzle):
        """A created group as a list's report shows it: its name, and a link to
        its target puzzle's channel when it has one."""
        channel_id = getattr(puzzle, "channel_id", 0) if puzzle is not None else 0
        return f"{self._shown(name)} <#{channel_id}>" if channel_id else self._shown(name)

    # "round" is a legacy alias (bot/help_command.py LEGACY_ALIASES): it still
    # works but !help hides it. The method keeps its name; name= sets the command's.
    @commands.command(name="new_group", aliases=["r","mp","metapuzzle",
                               "capstone", "cs", "runaround", "ra", "group", "g",
                               "round"])
    @is_organiser()
    async def round(self, ctx, *, arg):
        """*Create a new group category; the alias you use picks the type.*

        Usage: `!new_group name` (or one of the type aliases below)
        Example: `!new_group the-bog`
        Run in the main Hunt channel. The created type depends on the alias:
        • `!new_group name` / `!g` / `!group name` — a group (no meta puzzle)
        • `!r name` — a group with a meta puzzle named "name - meta"
        • `!mp` / `!metapuzzle name` — a metapuzzle (its meta is named "name")
        • `!cs` / `!capstone name` — a capstone
        • `!ra` / `!runaround name` — a runaround
        Organisers/admins only — creating a group is gated like renaming, deleting
        and converting one. Adding a puzzle (`!p`) stays open to everyone.
        Several at once: `!mp Alpha, Beta, Gamma` shows the list back and asks
        before creating them (or the whole line as one name).
        A new target gets a spreadsheet of its own. To make it a tab in another
        group's spreadsheet instead, end with `sheet=<group code or name>`:
        `!mp Big Top sheet=Plum` (with a list, every one of them goes there). It
        still gets its own Discord category. Not for a group with no target."""

        if self.get_channel_type(ctx) != "Hunt":
            await ctx.channel.send(":x: This command must be done from the main Hunt channel")
            return

        arg, sheet_ref = split_sheet_option(arg)
        sheet_group = None
        if sheet_ref is not None:
            if not arg:
                return await ctx.send(":x: Give the new group's name before `sheet=`.")
            if ctx.invoked_with.casefold() in ("new_group", "group", "g"):
                return await ctx.send(
                    ":x: `sheet=` is for a group with a target puzzle (`!mp`, `!cs`, `!ra`, "
                    "`!r`). A group with no target gets a spreadsheet of its own.")
            sheet_group = await self.resolve_target_group(ctx, sheet_ref)
            if sheet_group is None:
                return None     # resolve_target_group already replied
        _NEW_TARGET_SHEET_GROUP.set(sheet_group)

        # A list checks the room for each group as it goes, and says so up front.
        if not split_names(arg).is_list and await self.check_available_space(ctx,5,1) is False:
            return await ctx.send(":x: There is not enough enough space on the server to create a new group, please inform the moderators.")

        command = ctx.invoked_with

        tag_group, puzzle = await self._round_impl(ctx, arg, command)
        if tag_group is None:
            return  # creation failed; _round_impl already reported the error

        hunt = self.get_hunt(ctx)
        assert hunt is not None  # Hunt channel checked above
        if puzzle is None:
            await ctx.send(
                f":white_check_mark: I've created a new category for {hunt.name} - "
                f"{tag_group.name}"
            )
        else:
            await ctx.send(
                f":white_check_mark: I've created a new {puzzle.name} category and channel "
                f"for {hunt.name} - {tag_group.name}"
            )

    def _target_of_chat(self, ctx):
        """``(group, its target)`` when this channel is a targeted group's own
        general chat, where a convert is about that group; else (None, None)."""
        group = self.get_tag_group(ctx)
        if (group is None or not group.target_puzzle_id
                or group.chat_channel_id != ctx.channel.id):
            return None, None
        target = PuzzleJsonDb.get_by_attr(id=group.target_puzzle_id)
        return (group, target) if target is not None else (None, None)

    async def _run_convert_to_type(
        self, ctx, new_type, channel_type, *, error_if_not_meta, wrong_state_msg, success_msg,
    ):
        """Shared body for the convert_to_meta/capstone/runaround/metapuzzle bang
        commands (!convert_to_group asks a question first and has its own): they differ only in the target group type, the resulting
        channel type, which is_target state is valid to convert from
        (error_if_not_meta: True = metas only, False = non-metas only,
        None = any — convert_to_type promotes a bare puzzle in place), and the
        wrong-state/success message text. *success_msg* is given the group, what
        to call the puzzle, and the summary. Mirrors the web equivalent,
        _convert_to_type_handler (bot/web/actions.py).

        In a targeted group's own chat it acts on that group's target, except for
        the one that only promotes a non-target (!convert_to_meta)."""
        chat_group = None
        if (puzzle := self.get_puzzle(ctx)) is None and error_if_not_meta is not False:
            chat_group, puzzle = self._target_of_chat(ctx)
        if puzzle is None:
            # A plain Group's chat channel has no puzzle: the promote commands
            # promote the group itself, as the dashboard's change-type does.
            tag_group = self.get_tag_group(ctx)
            if tag_group is not None and not tag_group.target_puzzle_id:
                await self._promote_plain_group(ctx, tag_group, new_type)
                return
            await ctx.channel.send(":x: This doesn't appear to be a puzzle.")
            return

        # Target + every member, in ONE sorted acquisition (H5) — the same set the
        # web convert routes and the delete/archive edges take. These commands
        # deliberately carry no with_puzzle_mutex (the lock covers the whole group,
        # not just the puzzle in context), so this is their only acquisition; the
        # puzzle is re-read under it, and its state checked there (G4), rather
        # than trusting the pre-lock snapshot.
        try:
            if chat_group is None:
                tag_group, summary = await self._convert_to_type_locked(
                    ctx, puzzle, new_type, error_if_not_meta=error_if_not_meta,
                    wrong_state_msg=wrong_state_msg)
            else:   # the chat's group is what was meant, so its target must still be this
                tag_group, summary = await self._convert_to_type_locked(
                    ctx, puzzle, new_type, require_target=chat_group.id)
        except RuntimeError as e:
            if chat_group is not None and str(e) == "target_changed":
                await ctx.send(f":x: {chat_group.name}'s target has just changed, so nothing "
                               "was changed. Run the command again.")
                return
            # A mini's refusal code ("is_mini") is spoken as its one sentence.
            await ctx.send(f":x: {MINI_REFUSALS.get(str(e), e)}")
            return
        self.set_tag_group(ctx, tag_group)
        self.set_channel_type(ctx, channel_type)
        await self.info(ctx, update=True)
        what = "this puzzle" if chat_group is None else puzzle.name
        await ctx.send(success_msg(tag_group, what, summary))

    async def _convert_to_type_locked(self, ctx, puzzle, new_type, *, require_target=None,
                                      error_if_not_meta=None, wrong_state_msg="",
                                      on_target=None):
        """The locked core of the puzzle-keyed converts: the target + every
        member in ONE sorted acquisition (H5), the puzzle re-read under it, then
        service.convert_to_type. Returns ``(tag_group, summary)``.

        A puzzle whose row is gone once the lock is taken (a convert that ran
        first deleted it) is refused with RuntimeError, never converted from
        the stale copy (G4). ``error_if_not_meta`` (True = targets only, False =
        non-targets only, None = any) is checked on the RE-READ puzzle and
        refuses with RuntimeError(wrong_state_msg), as the web twin
        _convert_to_type_handler does.

        ``require_target=<tag_group id>`` (!make_target's retype, a convert typed
        in the group's chat, and !convert_to_group, whose question named that
        group) refuses with
        RuntimeError("target_changed") when, under the locks, the puzzle is no
        longer THAT group's target: convert_to_type would otherwise promote it
        into a NEW group of its own, or retype a different group.

        ``on_target`` ("keep" or "delete", !convert_to_group only) is what the
        user chose for the puzzle; the service refuses a delete that no longer
        applies ("no_category_keep_only"). A delete takes the puzzle's minis with
        it, so it holds their locks too (run_group_locked's target_minis)."""
        puzzle_id = puzzle.id

        async def _convert(_group=None):
            puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id)
            if puzzle is None:
                raise RuntimeError("This puzzle no longer exists.")
            if error_if_not_meta is not None and puzzle.is_target != error_if_not_meta:
                raise RuntimeError(wrong_state_msg)
            if require_target is not None:
                owner = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
                if owner is None or owner.id != require_target:
                    raise RuntimeError("target_changed")
            choice = {} if on_target is None else {"on_target": on_target}
            return await self.service.convert_to_type(
                ctx.guild, self.get_hunt(ctx), puzzle, new_type, **choice)

        if on_target == "delete" and require_target is not None:
            outcome = await run_group_locked(
                require_target, _convert, extra_ids=frozenset({puzzle_id}), target_minis=True)
            if outcome is GROUP_MISSING:
                raise RuntimeError("target_changed")
            if outcome is GROUP_BUSY:
                raise RuntimeError("The group kept changing while I waited — try again.")
            assert isinstance(outcome, tuple)
            return outcome
        async with puzzles_lock(convert_lock_ids(puzzle_id=puzzle_id)):
            return await _convert()

    async def _ask_on_target(self, ctx, puzzle, tag_group):
        """What !convert_to_group should do with *puzzle*, *tag_group*'s target:
        "keep", "delete" (confirmed a second time), or None for Cancel or no
        answer. Takes no lock, so a waiting question never holds up a dashboard
        write."""
        short = self._short_name(puzzle.name, self._LABEL_PUZZLE_NAME_MAX)
        group_short = self._short_name(tag_group.name, self._LABEL_GROUP_NAME_MAX)
        choices = [("keep", self._button_label(f"Keep {short} in {group_short}"),
                    discord.ButtonStyle.primary)]
        text = f"Make {tag_group.name} a plain group — and what happens to {puzzle.name}?"
        if self.service.can_delete_target(ctx.guild, tag_group):
            choices.append(("delete", self._button_label(f"Delete {short}"),
                            discord.ButtonStyle.danger))
        else:
            text += (f" {tag_group.name} has no Discord category of its own, so "
                     f"{puzzle.name} can only be kept.")
        choices.append(("cancel", "Cancel", discord.ButtonStyle.secondary))
        view = ChoiceView(ctx.author.id, choices)
        view.message = await ctx.send(text, view=view)
        await view.wait()
        if view.value != "delete":
            return "keep" if view.value == "keep" else None
        used = await self.service.target_chat_used(
            ctx.guild, puzzle, ignore_message_id=ctx.message.id)
        confirm = ConfirmView(ctx.author.id, confirm_label=self._button_label(f"Delete {short}"))
        confirm.message = await ctx.send(
            f"This deletes {puzzle.name}: its channel (and chat history), its sheet, "
            "and its record."
            + (" **People have posted in its chat.**" if used else "")
            + " This can't be undone.", view=confirm)
        await confirm.wait()
        return "delete" if confirm.value else None

    def _group_reply_channel(self, ctx, tag_group, deleted_channel_id):
        """Where to answer a command that may have deleted the channel it was typed
        in (or that channel's thread): *tag_group*'s general chat then, else the
        hunt's general channel. *deleted_channel_id* None: nothing was deleted."""
        here = (ctx.channel.id, getattr(ctx.channel, "parent_id", None))
        if not deleted_channel_id or deleted_channel_id not in here:
            return ctx
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # a puzzle's channel always resolves its hunt
        return (group_chat.channel(ctx.guild, tag_group)
                or self.bot.get_channel(hunt.channel_id) or ctx)

    async def _retype_group_target(self, ctx, tag_group, target, new_type):
        """!make_target with a different type word, for a group that already has
        *target*: retype the group the way !convert_to_<type> retypes a target
        (members re-tagged to the new type's default). Run in the target's own
        channel or the group's kept general chat; either way this channel's pin
        is refreshed (the target welcome there, the group welcome here)."""
        group_id = tag_group.id
        sheet_warning = None
        summary = ""
        try:
            tag_group, summary = await self._convert_to_type_locked(
                ctx, target, new_type, require_target=tag_group.id)
        except SheetRefreshError as exc:
            # Committed; only a sheet render is stale.
            sheet_warning = exc
            tag_group = TagGroupJsonDb.get_by_attr(id=group_id) or tag_group
        except RuntimeError as e:
            if str(e) == "target_changed":
                await ctx.send(f":x: {tag_group.name}'s target changed — run `!make_target` "
                               "again.")
            else:
                await ctx.send(f":x: {self._make_target_refusal(str(e), tag_group) or e}")
            return
        self.set_tag_group(ctx, tag_group)
        self.set_channel_type(ctx, tag_group.type)
        await self.info(ctx, update=True)
        kind = _GROUP_TARGET_KIND.get(tag_group.type, "target")
        text = f":white_check_mark: {target.name} is now the {kind} of {tag_group.name}."
        if summary:
            text += f" {summary}"
        await ctx.send(text)
        if sheet_warning is not None:
            await self._warn_stale_sheets(ctx, sheet_warning)

    async def _make_target_in_group_chat(self, ctx, tag_group, word_type, code):
        """!make_target in a group's chat channel (no puzzle in context). A plain
        Group becomes a *word_type* (default Metapuzzle) exactly as
        !convert_to_metapuzzle does there; a targeted group's kept chat retypes
        the group on a different type word, else explains where to run it."""
        if code is not None and code.lower() != (tag_group.group_code or "").lower():
            await ctx.send(f":x: This is {tag_group.name}'s channel. Run `!make_target` in a "
                           "puzzle's channel to make that puzzle another group's target.")
            return
        if not tag_group.target_puzzle_id:
            # A typed group left targetless by a failed swap keeps its type.
            await self._promote_plain_group(
                ctx, tag_group, word_type or self._promote_default_type(tag_group))
            return
        target = PuzzleJsonDb.get_by_attr(id=tag_group.target_puzzle_id)
        if target is None:
            await ctx.send(f":x: {self._make_target_refusal('target_missing', tag_group)}")
            return
        if word_type and word_type != tag_group.type:
            await self._retype_group_target(ctx, tag_group, target, word_type)
            return
        kind = _GROUP_TARGET_KIND.get(tag_group.type, "target")
        await ctx.send(
            f":information_source: This is {tag_group.name}'s general channel; its {kind} is "
            f"{target.channel_mention or target.name}. Run `!make_target` in a puzzle's "
            f"channel to make that puzzle the {kind} instead.")

    @staticmethod
    def _choice_changed_text(tag_group):
        """The answer to a choice of target that no longer applies, whatever changed."""
        return (f":x: The group {tag_group.name} has changed since you were asked, so nothing was "
                "changed. Run the command again.")

    async def _ask_kept_target(self, ctx, tag_group, kept, new_type):
        """Which puzzle becomes *tag_group*'s target: *kept*, a member with its
        name, or a new one. Returns convert_tag_group_type's choice arguments,
        or None for Cancel or no answer. Takes no lock."""
        # Hybrid-friendly sending: the question can outlast a slash command's window.
        if ctx.interaction and not ctx.interaction.response.is_done():
            await ctx.defer()
        word = _GROUP_TARGET_KIND.get(new_type, "target")
        short = self._short_name(kept.name, self._LABEL_PUZZLE_NAME_MAX)
        view = ChoiceView(ctx.author.id, [
            ("kept", self._button_label(f"Make {short} the {word}"),
             discord.ButtonStyle.primary),
            ("new", f"Make a new {word}", discord.ButtonStyle.secondary),
            ("cancel", "Cancel", discord.ButtonStyle.secondary),
        ])
        view.message = await ctx.send(
            f"{kept.name} is already in this group. Make it the {word}?", view=view)
        await view.wait()
        if view.value == "kept":
            return {"kept_puzzle_id": kept.id}
        return {"new_target": True} if view.value == "new" else None

    async def _promote_plain_group(self, ctx, tag_group, new_type):
        """Bang twin of the web change_group_type route for a plain Group:
        the same locks (members via convert_lock_ids + group_lock, one sorted
        acquisition, re-taken if the members changed while waiting), the same
        re-read and already-done check under them, then
        service.convert_tag_group_type. A member with the group's name is
        asked about first (_ask_kept_target), with no lock held."""
        choice: dict = {}
        kept = self.service.kept_target_for(tag_group)
        if kept is not None:
            answer = await self._ask_kept_target(ctx, tag_group, kept, new_type)
            if answer is None:
                await ctx.send(":x: Cancelled — nothing changed.")
                return
            choice = answer
        hunt = self.get_hunt(ctx)
        group_id = tag_group.id
        kind = new_type.lower()
        sheet_warning = None
        summary = None

        async def _promote(fresh):
            nonlocal summary
            members_before.update(
                p.id for p in PuzzleJsonDb.get_all_from_tag_group(fresh.id))
            fresh, summary = await self.service.convert_tag_group_type(
                ctx.guild, hunt, fresh, new_type, **choice)
            tag_group_out[0] = fresh

        tag_group_out = [tag_group]
        members_before: set[int] = set()
        already = tag_group   # the group as last read under the lock

        def _done(group):
            nonlocal already
            already = group
            return group_type_done(group, new_type)

        try:
            outcome = await run_group_locked(
                group_id, _promote, initial=tag_group, done=_done)
            if outcome is GROUP_MISSING:
                await ctx.send(":x: This group no longer exists.")
                return
            if outcome is GROUP_BUSY:
                await ctx.send(":x: The group kept changing while I waited — try again.")
                return
            if outcome is GROUP_DONE:
                # A choice made about a group that has since got its target:
                # nothing was done with it.
                if choice and already.target_puzzle_id != choice.get("kept_puzzle_id"):
                    await ctx.send(self._choice_changed_text(tag_group))
                else:
                    await ctx.send(f":x: This group is already a {kind}.")
                return
            tag_group = tag_group_out[0]
        # SheetRefreshError subclasses RuntimeError: the promote is committed,
        # only a sheet is stale, so report success and warn.
        except SheetRefreshError as exc:
            sheet_warning = exc
            tag_group = TagGroupJsonDb.get_by_attr(id=group_id) or tag_group
        except RuntimeError as e:
            if str(e) == "choice_changed":
                await ctx.send(self._choice_changed_text(tag_group))
            else:
                await ctx.send(f":x: {e}")
            return
        # Only reached after the under-lock re-read found the group.
        assert tag_group is not None
        self.set_tag_group(ctx, tag_group)
        self.set_channel_type(ctx, new_type)
        # This channel stays the group's general chat; the service made the target
        # a channel of its own and refreshed the welcome pinned here.
        target = (PuzzleJsonDb.get_by_attr(id=tag_group.target_puzzle_id)
                  if tag_group.target_puzzle_id else None)
        text = (f":white_check_mark: I've converted this group into a {kind}. Other puzzles "
                f"can now be tagged to it using its code {tag_group.group_code}.")
        if target is not None:
            word = _GROUP_TARGET_KIND.get(tag_group.type, "target")
            where = target.channel_mention or target.name
            if target.id in members_before:
                text += f" {target.name} is its {word}, in {where}."
            else:
                text += f" Its {word} is a new puzzle, {target.name}, in {where}."
        if summary:
            text += f" {summary}"
        await ctx.send(text)
        if sheet_warning is not None:
            await self._warn_stale_sheets(ctx, sheet_warning)

    # !make_target's type words (each stored type reads as _GROUP_TARGET_KIND).
    _MAKE_TARGET_TYPE_WORDS = {"meta": "Metapuzzle", "metapuzzle": "Metapuzzle",
                               "capstone": "Capstone", "runaround": "Runaround"}

    # Discord rejects a button label longer than this.
    _BUTTON_LABEL_MAX = 80

    # Names inside a button label are cut to these lengths (the prompt text
    # above the buttons keeps the full names).
    _LABEL_PUZZLE_NAME_MAX = 25
    _LABEL_GROUP_NAME_MAX = 20

    @staticmethod
    def _short_name(name, limit):
        """*name* cut to *limit* characters, ending in an ellipsis when cut."""
        if len(name) <= limit:
            return name
        return name[:limit - 1].rstrip() + "…"

    @classmethod
    def _button_label(cls, text):
        """*text* cut to Discord's button-label limit, ending in an ellipsis."""
        if len(text) <= cls._BUTTON_LABEL_MAX:
            return text
        return text[:cls._BUTTON_LABEL_MAX - 1].rstrip() + "…"

    @staticmethod
    def _promote_default_type(tag_group):
        """The type a targetless group is promoted to when no word gives one:
        its stored type when it has a target type (left targetless by a
        failed swap), else Metapuzzle for a bare Group."""
        return tag_group.type if tag_group.type in TARGET_GROUP_TYPES else "Metapuzzle"

    @staticmethod
    def _make_target_default_type(tag_group):
        """!make_target's type when no word gives one: None (keep the stored
        type) for a targeted group, or a typed one left targetless by a failed
        swap; "Metapuzzle" only for a bare Group. Defaulting a targetless
        Capstone to Metapuzzle would retype it and re-tag every member."""
        if tag_group.target_puzzle_id or tag_group.type in TARGET_GROUP_TYPES:
            return None
        return "Metapuzzle"

    def _make_target_refusal(self, code, tag_group):
        """One plain-English sentence for each make_group_target refusal code."""
        group = tag_group.name
        kind = _GROUP_TARGET_KIND.get(tag_group.type, "target")
        return {
            "already_target": f"This puzzle is already the {kind} of {group}.",
            "not_member": f"This puzzle isn't tagged to {group}.",
            "target_elsewhere": ("This puzzle is already another group's target, and a puzzle "
                                 "can only be the target of one group."),
            "is_mini": MINI_REFUSALS["is_mini"],
            "type_needed": (f"{group} has no target yet, so say which type: `meta`, "
                            "`capstone` or `runaround`."),
            "bad_type": "That isn't a target type — use `meta`, `capstone` or `runaround`.",
            "target_missing": f"{group}'s current target can't be found.",
        }.get(code)

    @commands.hybrid_command(description="Make this puzzle its group's meta, capstone or runaround")
    @is_organiser()
    @app_commands.rename(first="type", second="group_code")
    @app_commands.describe(first="meta, capstone or runaround (optional; either option takes either)",
                           second="The group's code, when the puzzle is in several groups")
    async def make_target(self, ctx, first: str = "", second: str = ""):
        """*Make this puzzle the target (meta/capstone/runaround) of a group it's tagged to.*

        Usage: `!make_target [meta|capstone|runaround] [group_code]`
        Example: `!make_target capstone FINALE`
        Run in the puzzle's channel. The group is the puzzle's only group; with
        several, give its code. A plain group becomes a meta unless a type is
        given; a group that already has a target swaps it out (you choose
        whether the old one stays in the group, leaves it, or is deleted, which
        asks again), keeping the type unless one is given. The type word and
        code can come in either order.
        In a plain group's chat channel it makes the group a meta (or the type
        given), like `!convert_to_metapuzzle` there. In the target's own channel,
        or a group's general channel, a different type word retypes the group
        (e.g. `!make_target capstone`). Organisers/admins only."""
        # Hybrid-friendly sending: as a slash command the swap (sheet work, a
        # confirm prompt) can outlast the interaction window, so defer first.
        if ctx.interaction:
            await ctx.defer()
        usage = "Usage: `!make_target [meta|capstone|runaround] [group_code]`"
        word_type = None
        code = None
        for token in (t.strip() for t in (first, second) if t and t.strip()):
            mapped = self._MAKE_TARGET_TYPE_WORDS.get(token.lower())
            if mapped is not None and word_type is None:
                word_type = mapped
            elif mapped is None and code is None:
                code = token
            else:
                await ctx.send(f":x: Give at most one type and one group code. {usage}")
                return
        if (puzzle := self.get_puzzle(ctx)) is None:
            # A group's chat channel: promote a plain Group, or (a targeted
            # group's kept chat) retype it or say where to run this.
            if (tag_group := self.get_tag_group(ctx)) is not None:
                await self._make_target_in_group_chat(ctx, tag_group, word_type, code)
                return
            await ctx.send(":x: This doesn't appear to be a puzzle.")
            return

        # The puzzle's host groups; a group it already targets is not a candidate.
        hosts = [g for gid in (puzzle.tags or [])
                 if (g := TagGroupJsonDb.get_by_attr(id=gid)) is not None]
        owned = [g for g in hosts if g.target_puzzle_id == puzzle.id]
        candidates = [g for g in hosts if g.target_puzzle_id != puzzle.id]
        # The target's own channel: the group it targets, unless a code names
        # another (that is then refused as target_elsewhere). A different type
        # word retypes the group; otherwise it already is the target.
        mine = [g for g in owned
                if code is None or (g.group_code or "").lower() == code.lower()]
        if mine:
            own = mine[0]
            if word_type and word_type != own.type:
                await self._retype_group_target(ctx, own, puzzle, word_type)
                return
            await ctx.send(f":x: {self._make_target_refusal('already_target', own)}")
            return
        if code is not None:
            want = code.lower()
            matched = [g for g in candidates if (g.group_code or "").lower() == want]
            if not matched:
                await ctx.send(f":x: This puzzle isn't tagged to a group with the code {code}.")
                return
            tag_group = matched[0]
        elif len(candidates) == 1:
            tag_group = candidates[0]
        elif not candidates:
            await ctx.send(":x: This puzzle isn't tagged to any group it could be the target of.")
            return
        else:
            listing = ", ".join(f"{g.name} ({g.group_code})" for g in candidates)
            await ctx.send(f":x: This puzzle is in several groups — give the code of one: "
                           f"{listing}. {usage}")
            return

        # Refuse BEFORE any prompt: a minimeta, a mini or another group's target
        # must not be offered the keep/remove/delete choice first. Reads only;
        # the service re-runs the same check under the locks.
        try:
            self.service.check_group_target(
                tag_group, puzzle, old_target="keep",
                new_type=word_type or self._make_target_default_type(tag_group))
        except RuntimeError as e:
            message = self._make_target_refusal(str(e), tag_group) or str(e)
            await ctx.send(f":x: {message}")
            return

        # Swap: ask about the old target BEFORE taking any lock.
        chosen_old_id = tag_group.target_puzzle_id or 0
        old_target = "keep"
        if chosen_old_id:
            old = PuzzleJsonDb.get_by_attr(id=chosen_old_id)
            if old is not None:
                final_type = word_type or tag_group.type
                old_short = self._short_name(old.name, self._LABEL_PUZZLE_NAME_MAX)
                group_short = self._short_name(tag_group.name, self._LABEL_GROUP_NAME_MAX)
                view = ChoiceView(ctx.author.id, [
                    ("keep", self._button_label(f"Keep {old_short} in {group_short}"),
                     discord.ButtonStyle.primary),
                    ("remove", self._button_label(f"Remove {old_short} from {group_short}"),
                     discord.ButtonStyle.danger),
                    ("delete", self._button_label(f"Delete {old_short}"),
                     discord.ButtonStyle.danger),
                    ("cancel", "Cancel", discord.ButtonStyle.secondary),
                ])
                # A swap keeps the other puzzles' tags; only a type change in
                # the same action resets them to the new type's default.
                if final_type != tag_group.type:
                    tag_note = (f"Changing it to a {_GROUP_TARGET_KIND.get(final_type, 'target')} "
                                f"also resets every puzzle in {tag_group.name} to the "
                                f"{TYPE_DEFAULTS[final_type]['default_edge']} tag (the default "
                                f"for a {_GROUP_TARGET_KIND.get(final_type, 'target')}).")
                else:
                    tag_note = f"The other puzzles in {tag_group.name} keep their tags."
                view.message = await ctx.send(
                    f"{old.name} is currently the {_GROUP_TARGET_KIND.get(tag_group.type, 'target')} "
                    f"of {tag_group.name}. Make {puzzle.name} the target instead — and what "
                    f"happens to {old.name}? {tag_note}",
                    view=view,
                )
                await view.wait()
                if view.value not in ("keep", "remove", "delete"):
                    await ctx.send(":x: Cancelled — nothing changed.")
                    return
                if view.value == "delete":
                    # The one irreversible choice: a second, explicit gate,
                    # still before any lock is taken.
                    confirm = ConfirmView(ctx.author.id, confirm_label=self._button_label(
                        f"Delete {old_short}"))
                    confirm.message = await ctx.send(
                        f"This deletes {old.name}: its channel (and chat history), its sheet, "
                        "and its record. This can't be undone.", view=confirm)
                    await confirm.wait()
                    if not confirm.value:
                        await ctx.send(":x: Cancelled — nothing changed.")
                        return
                old_target = view.value

        hunt = self.get_hunt(ctx)
        group_id = tag_group.id
        puzzle_id = puzzle.id

        async def _make(fresh):
            current = PuzzleJsonDb.get_by_attr(id=puzzle_id)
            if current is None:
                return "puzzle_missing"
            # The target moved on while the user was choosing: a stale choice
            # must not swap out a puzzle they were never asked about. (A target
            # that went away just makes this a promote, which needs no choice;
            # one that became this puzzle reaches the service's already_target.)
            if fresh.target_puzzle_id and fresh.target_puzzle_id not in (chosen_old_id,
                                                                         puzzle_id):
                return "target_changed"
            new_type = word_type or self._make_target_default_type(fresh)
            out, text, deletion = await self.service.make_group_target(
                ctx.guild, hunt, fresh, current, new_type=new_type, old_target=old_target)
            return out, current, text, deletion

        sheet_warning = None
        summary = ""
        deletion = None   # the old target's delete outcome ("delete" only)
        try:
            outcome = await run_group_locked(group_id, _make, extra_ids=frozenset({puzzle_id}),
                                             initial=tag_group,
                                             target_minis=old_target == "delete")
        # SheetRefreshError subclasses RuntimeError: the change is committed,
        # only a sheet is stale, so report success and warn.
        except SheetRefreshError as exc:
            sheet_warning = exc
            deletion = exc.old_target_deletion
            tag_group = TagGroupJsonDb.get_by_attr(id=group_id) or tag_group
            puzzle = PuzzleJsonDb.get_by_attr(id=puzzle_id) or puzzle
        except RuntimeError as e:
            message = self._make_target_refusal(str(e), tag_group) or str(e)
            await ctx.send(f":x: {message}")
            return
        else:
            if outcome is GROUP_MISSING:
                await ctx.send(":x: This group no longer exists.")
                return
            if outcome is GROUP_BUSY:
                await ctx.send(":x: The group kept changing while I waited — try again.")
                return
            if outcome == "puzzle_missing":
                await ctx.send(":x: This puzzle no longer exists.")
                return
            if outcome == "target_changed":
                await ctx.send(f":x: {tag_group.name}'s target changed while you were "
                               "choosing — run `!make_target` again.")
                return
            assert isinstance(outcome, tuple)
            tag_group, puzzle, summary, deletion = outcome

        self.set_tag_group(ctx, tag_group)
        self.set_puzzle(ctx, puzzle)
        self.set_channel_type(ctx, tag_group.type)
        # This channel is now the target's: make_group_target already re-rendered
        # its pin as the target welcome (the web route relies on the same), so
        # no second refresh here (S3).
        kind = _GROUP_TARGET_KIND.get(tag_group.type, "target")
        text = f":white_check_mark: {puzzle.name} is now the {kind} of {tag_group.name}."
        # The service reports the delete only when it ran (a target that went
        # away while the user was choosing makes this a promote).
        if deletion is not None and deletion.deleted:
            text += f" {deletion.note}"
        if summary:
            text += f" {summary}"
        await ctx.send(text)
        if deletion is not None and not deletion.deleted:
            await ctx.send(f":warning: {deletion.note}")
        if sheet_warning is not None:
            await self._warn_stale_sheets(ctx, sheet_warning)

    @commands.hybrid_command(description="Convert puzzle to metapuzzle", )
    @is_organiser()
    async def convert_to_meta(self, ctx):
        """*Turn this feeder puzzle into a metapuzzle that others can be tagged to.*

        Usage: `!convert_to_meta`
        Example: `!convert_to_meta`
        Run in the puzzle's channel. Organisers/admins only. In a plain group's chat
        it changes the group: a puzzle there with the group's name is offered as
        its meta, or a new one is made."""
        await self._run_convert_to_type(
            ctx, "Metapuzzle", "Metapuzzle",
            error_if_not_meta=False,
            wrong_state_msg="This puzzle is already a metapuzzle.",
            success_msg=lambda tag_group, what, summary: (
                f":white_check_mark: I've converted {what} into a metapuzzle within the "
                f"category, other puzzles can now be tagged to it using its meta code {tag_group.group_code}."
            ),
        )

    @commands.hybrid_command(description="Convert puzzle to capstone", )
    @is_organiser()
    async def convert_to_capstone(self, ctx):
        """*Convert this puzzle into a capstone (final meta).*

        Usage: `!convert_to_capstone`
        Example: `!convert_to_capstone`
        Run in the puzzle's channel, or a meta group's own general chat. A regular
        puzzle is promoted in place (like !convert_to_meta, but straight to
        capstone); a meta's feeders flip feeds → informs. Organisers/admins only.
        In a plain group's chat it changes the group: a puzzle there with the
        group's name is offered as its capstone, or a new one is made."""
        await self._run_convert_to_type(
            ctx, "Capstone", "Capstone",
            error_if_not_meta=None,
            wrong_state_msg="",
            success_msg=lambda tag_group, what, summary: (
                f":white_check_mark: I've converted {what} into a capstone. "
                f"Other puzzles can inform it using its code {tag_group.group_code}. {summary}"
            ),
        )

    @commands.hybrid_command(description="Convert puzzle to runaround", )
    @is_organiser()
    async def convert_to_runaround(self, ctx):
        """*Convert this puzzle into a runaround.*

        Usage: `!convert_to_runaround`
        Example: `!convert_to_runaround`
        Run in the puzzle's channel, or a meta group's own general chat. A regular
        puzzle is promoted in place;
        a meta keeps its membership edges. Organisers/admins only. In a plain group's
        chat it changes the group: a puzzle there with the group's name is offered
        as its runaround, or a new one is made."""
        await self._run_convert_to_type(
            ctx, "Runaround", "Runaround",
            error_if_not_meta=None,
            wrong_state_msg="",
            success_msg=lambda tag_group, what, summary: (
                f":white_check_mark: I've converted {what} into a runaround. {summary}"
            ),
        )

    @commands.hybrid_command(description="Convert meta puzzle to group", )
    @is_organiser()
    async def convert_to_group(self, ctx):
        """*Convert this meta puzzle into a group (a category with no meta puzzle).*

        Usage: `!convert_to_group`
        Example: `!convert_to_group`
        Run in a meta puzzle's channel, or its group's general chat. Asks what
        happens to the meta: **keep** it in the group as an ordinary puzzle, or
        **delete** it (its channel and chat history, its sheet and its record; asks
        you to confirm, and can't be undone). No answer changes nothing. The group's
        general chat stays either way. A group with no Discord category of its own
        can only keep it. Organisers/admins only."""
        # Hybrid-friendly sending: the questions can outlast a slash command's window.
        if ctx.interaction:
            await ctx.defer()
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            _chat_group, puzzle = self._target_of_chat(ctx)
        if puzzle is None:
            await ctx.channel.send(":x: This doesn't appear to be a puzzle.")
            return
        # None when it is not a target: nothing to ask, and the check under the
        # lock says so.
        tag_group = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
        on_target = "keep"
        if tag_group is not None:
            on_target = await self._ask_on_target(ctx, puzzle, tag_group)
            if on_target is None:
                await ctx.send(":x: Cancelled — nothing changed.")
                return

        warning = None
        summary = ""
        try:
            tag_group, summary = await self._convert_to_type_locked(
                ctx, puzzle, "Group", error_if_not_meta=True,
                wrong_state_msg="This puzzle is not a meta and cannot be converted to a group.",
                require_target=tag_group.id if tag_group is not None else None,
                on_target=on_target)
        # SheetRefreshError subclasses RuntimeError: the change is saved.
        except SheetRefreshError as exc:
            warning = exc
            if tag_group is not None:
                tag_group = TagGroupJsonDb.get_by_attr(id=tag_group.id) or tag_group
        except HttpError:
            # As the web route: the change is saved before any sheet is written.
            logger.exception("convert_to_group: sheet update failed for puzzle %s", puzzle.id)
            warning = SheetRefreshError()
        except RuntimeError as e:
            await ctx.send(":x: " + {
                "target_changed": (f"{puzzle.name} changed while you were deciding, so nothing "
                                   "was changed. Run `!convert_to_group` again."),
                "no_category_keep_only": (
                    "The group has no Discord category of its own any more, so "
                    f"{puzzle.name} can only be kept. Nothing was changed."),
            }.get(str(e), str(e)))
            return
        assert tag_group is not None   # a puzzle that targets no group is refused above

        text = f":white_check_mark: {tag_group.name} is now a plain group"
        channel_gone = False
        if on_target == "keep":
            text += f"; {puzzle.name} stays in it as an ordinary puzzle."
        elif warning is None:
            channel_gone = True
            text += f". {summary}"
        else:
            # A puzzle that was not fully deleted is told by the warning itself.
            channel_gone = warning.channel_deleted is True
            text += (f". {warning.old_target_deletion.note}"
                     if channel_gone and warning.old_target_deletion is not None else ".")
        reply = self._group_reply_channel(
            ctx, tag_group, puzzle.channel_id if channel_gone else None)
        await reply.send(text)
        if warning is not None:
            await reply.send(f":warning: {warning}")

    @commands.hybrid_command(description="Convert meta to a plain metapuzzle", )
    @is_organiser()
    async def convert_to_metapuzzle(self, ctx):
        """*Convert this meta (capstone/runaround/group) back to a plain metapuzzle.*

        Usage: `!convert_to_metapuzzle`
        Example: `!convert_to_metapuzzle`
        Run in a meta puzzle's channel, or its group's own general chat; feeders
        revert to the 'feeds' edge.
        Organisers/admins only. In a plain group's chat it changes the group, as
        `!convert_to_meta` does there."""
        await self._run_convert_to_type(
            ctx, "Metapuzzle", "Metapuzzle",
            error_if_not_meta=True,
            wrong_state_msg="This puzzle is not a meta. Use `!convert_to_meta` to promote a feeder.",
            success_msg=lambda tag_group, what, summary: (
                f":white_check_mark: I've converted {what} into a metapuzzle. {summary}"
            ),
        )

    @commands.hybrid_command(
        description="Give this meta its own category (moves its target + exclusive feeders)")
    @is_organiser()
    async def extract_target_to_category(self, ctx):
        """*Move this meta's target puzzle and its exclusive feeders into their own category.*

        Usage: `!extract_target_to_category`
        Run in the meta's own target-puzzle channel. Organisers/admins only.
        The group gets a general chat there, or keeps the one it has.
        Dashboard: "Extract to own category…" in the meta's menu in Arrange."""
        hunt = self.get_hunt(ctx)
        meta = self.get_tag_group(ctx)
        puzzle = self.get_puzzle(ctx)
        if (hunt is None or meta is None or not meta.has_target
                or puzzle is None or meta.target_puzzle_id != puzzle.id):
            return await ctx.send(
                ":x: Run this in a metapuzzle's own target-puzzle channel "
                "(not a feeder or group channel).")
        warnings: list = []
        try:
            new_category = await self.service.extract_target_to_category(
                ctx.guild, hunt, meta, warnings=warnings)
        except RuntimeError as exc:
            messages = {
                "already_own_category":
                    ":information_source: This meta already has its own category.",
                "no_category_space":
                    ":x: No free category slot on this server.",
                "no_template_category":
                    ":x: Couldn't find the hunt's template category.",
                "no_target_puzzle":
                    ":x: Couldn't find this meta's target puzzle.",
            }
            return await ctx.send(messages.get(str(exc), f":x: Couldn't extract ({exc})."))
        await ctx.send(
            f":white_check_mark: Extracted **{meta.name}** into its own category "
            f"**{new_category.name}**.")
        await _send_warnings(ctx, warnings)
        # 13 December rule 1: it is its own thing in Discord now. If its sheet
        # is still in a file it shares with another group, OFFER to give it a
        # file of its own too. Never automatic: its link would change.
        sharing = [g.name for g in self.service.groups_sharing_file(hunt, meta)]
        in_hunt_sheet = not sharing and self.service.target_is_a_hunt_tab(hunt, meta) is True
        if not sharing and not in_hunt_sheet:
            return None
        where = (f"is in a spreadsheet it shares with {', '.join(sharing)}" if sharing
                 else "is a tab in the hunt's own spreadsheet")
        if not await self._confirm_destructive(
                ctx,
                f"**{meta.name}**'s sheet {where}. "
                f"Give **{meta.name}** a spreadsheet of its own too?\n\n"
                f"Its target puzzle's tab moves into a new file and **its link changes**. "
                f"The group's other puzzles stay where they are (`!collect_sheets` brings "
                f"them over).",
                sheets_deleted=False, confirm_label="Give it its own spreadsheet",
                cancel_label="Leave its sheet where it is",
                title="A spreadsheet of its own?",
                timeout_msg=":hourglass: No answer: its sheet stays where it is."):
            return await ctx.send(":information_source: Its sheet stays where it is.")
        async with ctx.typing():
            result = await sheet_ops.group_own_file(self.service, hunt, meta.id)
        if not result["ok"]:
            return await ctx.send(":x: " + sheet_move_refusal(result["reason"]))
        return await ctx.send(
            f":white_check_mark: **{meta.name}** has a spreadsheet of its own: {result['url']}")

    @commands.hybrid_command(
        description="Fold this meta back into another category (frees a category slot)")
    @app_commands.autocomplete(destination=group_code_autocomplete)
    @is_organiser()
    async def consolidate_to(self, ctx, destination: str, sheets: str = ""):
        """*Fold this meta into <destination>'s category, freeing this meta's category.*

        Usage: `!consolidate_to <destination-code> [sheets]`
        Run in the meta's own target-puzzle channel. Organisers/admins only.
        Not done lightly: it deletes this meta's category and moves its puzzles.
        Its general chat moves too if anybody has posted in it; an unused one is
        deleted.
        If the destination group has a spreadsheet of its own, this meta's
        puzzles that are in files of their own become tabs in it, and their
        links change. Add `sheets` to move tabs that are already in another
        group's file too.
        Dashboard: "Fold into another category…" in the meta's menu in Arrange."""
        hunt = self.get_hunt(ctx)
        meta = self.get_tag_group(ctx)
        puzzle = self.get_puzzle(ctx)
        if (hunt is None or meta is None or not meta.has_target
                or puzzle is None or meta.target_puzzle_id != puzzle.id):
            return await ctx.send(
                ":x: Run this in a metapuzzle's own target-puzzle channel.")
        dest = await self.resolve_target_group(ctx, destination)
        if dest is None:
            return  # resolve_target_group already replied
        if dest.id == meta.id:
            return await ctx.send(":x: Can't consolidate a meta into itself.")
        # The target's lock, as the dashboard's fold holds it (bot/web/actions.py
        # consolidate_category): taken for each service call only, so it is
        # never held across the question below nor into fold_sheets, which
        # takes this puzzle's lock itself.
        warnings: list = []
        full = (f":x: Couldn't consolidate: the category **{dest.name}** is in is full, and it "
                f"belongs to another group. Give **{dest.name}** its own category first, or "
                f"choose another group.")

        def refusal(exc):
            if isinstance(exc, FoldRefused):
                return f":x: Couldn't consolidate: {exc.message}"
            return full if str(exc) == "destination_full" else f":x: Couldn't consolidate ({exc})."
        try:
            async with puzzles_lock([meta.target_puzzle_id]):
                await self.service.consolidate_to(
                    ctx.guild, hunt, meta, dest, force=False, warnings=warnings)
        except RuntimeError as exc:
            if str(exc) == "would_overflow":
                if not await self._confirm_destructive(
                        ctx,
                        f"Consolidating **{meta.name}** into **{dest.name}** will overflow "
                        f"it (it'll split into an extra category, reducing the saving). "
                        f"Proceed?",
                        sheets_deleted=False,
                        confirm_label="Confirm consolidate"):
                    return await ctx.send(":x: Consolidation cancelled.")
                try:
                    async with puzzles_lock([meta.target_puzzle_id]):
                        await self.service.consolidate_to(
                            ctx.guild, hunt, meta, dest, force=True, warnings=warnings)
                except RuntimeError as exc2:
                    return await ctx.send(refusal(exc2))
            else:
                return await ctx.send(refusal(exc))
        await ctx.send(
            f":white_check_mark: Consolidated **{meta.name}** into **{dest.name}**.")
        await _send_warnings(ctx, warnings)
        # The sheets follow, where the destination has a file (rule 5). After
        # the channels, and holding no lock: sheet_ops takes each puzzle's.
        carried = await sheet_ops.fold_sheets(
            self.service, hunt, meta.id, dest.id,
            move_placed=sheets.strip().lower() == "sheets")
        if carried.get("moved") or carried.get("failed"):
            await ctx.send(fold_sheets_summary(carried))

    @commands.hybrid_command(
        description="Convert metapuzzle back to feeder",
        aliases=["convert_to_feeder"],
    )
    @is_organiser()
    async def convert_to_puzzle(self, ctx):
        """*Convert this meta puzzle back into an ordinary feeder puzzle.*

        Usage: `!convert_to_puzzle`
        Example: `!convert_to_puzzle`
        Run in the meta puzzle's own channel, not its group's general chat; other
        puzzles can no longer be tagged to it.
        Its group ends, so the group's general chat is deleted: if it has one, you
        are asked first. Organisers/admins only. Alias: `!convert_to_feeder`."""
        # Hybrid-friendly sending: the question can outlast a slash command's window.
        if ctx.interaction:
            await ctx.defer()
        if (puzzle := self.get_puzzle(ctx)) is None:
            _group, target = self._target_of_chat(ctx)
            if target is None:
                await ctx.channel.send(":x: This doesn't appear to be a puzzle.")
                return
            # The chat is deleted with its group, so not from inside it.
            channel = ctx.guild.get_channel(target.channel_id)
            if channel is None:
                await ctx.send(f":x: Nothing was changed. {target.name}'s channel is gone: "
                               "`!reconcile apply` makes it again. Then run this there.")
                return
            await ctx.send(f":x: Nothing was changed. Run this in {channel.mention}: it makes "
                           f"{target.name} an ordinary puzzle and ends the group.")
            return
        elif puzzle.is_target is False:
            await ctx.channel.send(":x: This puzzle is already a feeder.")
            return

        # Asked with no lock held, so a waiting question never holds up a
        # dashboard write; what was asked about is checked again under it.
        asked = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
        if asked is not None and group_chat.channel(ctx.guild, asked) is None:
            asked = None        # no chat to lose: nothing to ask
        if asked is not None and not await self._confirm_group_chat_goes(ctx, puzzle, asked):
            await ctx.send(":x: Cancelled — nothing changed.")
            return

        # Target + every member, in ONE sorted acquisition (H5) — the same set the
        # convert siblings and the delete/archive edges take. Demoting deletes the
        # group, cascade-deleting every member's edge rows, so a member command
        # holding a pre-demote snapshot would otherwise commit afterwards and try
        # to re-INSERT its edge against the deleted group. Like the other convert
        # commands this carries no with_puzzle_mutex, so this is its only
        # acquisition; the puzzle is re-read under it rather than trusting the
        # pre-lock snapshot.
        warnings: list = []
        try:
            async with puzzles_lock(convert_lock_ids(puzzle_id=puzzle.id)):
                puzzle = PuzzleJsonDb.get_by_attr(id=puzzle.id) or puzzle
                if asked is not None:
                    owner = TagGroupJsonDb.get_by_attr(target_puzzle_id=puzzle.id)
                    if owner is None or owner.id != asked.id:
                        await ctx.send(f":x: {puzzle.name} is no longer {asked.name}'s "
                                       "target — nothing changed.")
                        return
                await self.service.convert_to_puzzle(
                    ctx.guild, self.get_hunt(ctx), puzzle, warnings=warnings)
        except RuntimeError as e:
            await ctx.send(f":x: {e}")
            await _send_warnings(ctx, warnings)
            return
        # Channel rename intentionally omitted (see convert_to_meta): the dashboard
        # label supersedes the name prefix and renames hit the strict rename bucket.
        self.set_channel_type(ctx, "Puzzle")
        await self.info(ctx, update=True)
        await ctx.send(
            ":white_check_mark: I've converted this puzzle into a feeder, other puzzles can no longer be tagged to it."
        )
        await _send_warnings(ctx, warnings)

    async def _confirm_group_chat_goes(self, ctx, puzzle, tag_group) -> bool:
        """Ask before !convert_to_puzzle ends *tag_group*, which has a general chat.
        True only on Convert."""
        used = await self.service.group_chat_used(ctx.guild, tag_group)
        confirm = ConfirmView(ctx.author.id, confirm_label="Convert to puzzle")
        confirm.message = await ctx.send(
            f"This makes {puzzle.name} an ordinary puzzle and ends the group "
            f"{tag_group.name}: its general chat (and chat history) is deleted."
            + (" **People have posted in its general chat.**" if used else "")
            + " This can't be undone.", view=confirm)
        await confirm.wait()
        return confirm.value is True

    def get_settings(self, ctx):
        data = None
        if self.get_channel_type(ctx) == "Puzzle":
            data = self.get_puzzle(ctx)
        elif self.get_channel_type(ctx) in GROUP_TYPES:
            data = self.get_tag_group(ctx)
        elif self.get_channel_type(ctx) == "Hunt":
            data = self.get_hunt(ctx)
        else:
            data = self.get_guild_data(ctx)
        return data

    def save_settings(self, ctx, settings):
        if self.get_channel_type(ctx) == "Puzzle":
            PuzzleJsonDb.commit(settings)
        elif self.get_channel_type(ctx) in GROUP_TYPES:
            TagGroupJsonDb.commit(settings)
        elif self.get_channel_type(ctx) == "Hunt":
            HuntJsonDb.commit(settings)
        else:
            GuildSettingsDb.commit(settings)

    # --- Authorisation role ids (M8) ---------------------------------------

    def _guild_settings(self, ctx):
        """This guild's settings row, created if the backfill has not run yet."""
        settings = GuildSettingsDb.get(ctx.guild.id)
        if settings is None:
            settings = GuildSettings()
            settings.guild_id = ctx.guild.id
            settings.guild_name = ctx.guild.name
        return settings

    async def _set_tier_roles(self, ctx, column, roles, label):
        settings = self._guild_settings(ctx)
        setattr(settings, column, ",".join(str(r.id) for r in roles))
        GuildSettingsDb.commit(settings)
        if not roles:
            await ctx.send(
                f":white_check_mark: Cleared the {label} role list. This guild is back to "
                f"matching {label} by role NAME — anyone who can create a role can grant "
                f"themselves the tier, so set it again when you can.")
            return
        named = ", ".join(r.mention for r in roles)
        await ctx.send(
            f":white_check_mark: {label.capitalize()} tier is now exactly: {named}. "
            f"A role merely *named* like one of the old defaults no longer grants it.")

    # Prefix-only: a variadic role list is not expressible as a slash-command
    # parameter (discord.py rejects VAR_POSITIONAL in a hybrid callback).
    @commands.command()
    @is_admin()
    async def set_admin_roles(self, ctx, *roles: discord.Role):
        """*Pin the admin tier to specific roles, by id.*

        Usage: `!set_admin_roles @Role [@Role ...]`
        Example: `!set_admin_roles @Hunt Runners`

        Without this, the tier matches role NAMES (Moderator/mod/admin), so anyone
        who can create a role can grant themselves dashboard admin. Run with no
        roles to clear the list and go back to name matching. Admins/mods only."""
        # Storing ids the caller does not hold would lock them out of this very
        # command — the only one that could undo it.
        if roles and not ({r.id for r in ctx.author.roles} & {r.id for r in roles}):
            await ctx.send(
                ":x: You don't hold any of those roles, and setting them would lock "
                "you out of `!set_admin_roles` itself. Include one of your own roles.")
            return
        await self._set_tier_roles(ctx, "admin_role_ids", roles, "admin")

    @commands.command()
    @is_admin()
    async def set_organiser_roles(self, ctx, *roles: discord.Role):
        """*Pin the organiser tier to specific roles, by id.*

        Usage: `!set_organiser_roles @Role [@Role ...]`
        Example: `!set_organiser_roles @Hunt Helpers`

        Run with no roles to clear the list and go back to name matching
        (Organiser/Organisers/Organizer/Organizers). Admins/mods only."""
        await self._set_tier_roles(ctx, "organiser_role_ids", roles, "organiser")

    @commands.hybrid_command(description="Show which roles grant each tier (admin only)",)
    @is_admin()
    async def show_auth_roles(self, ctx):
        """*Report which roles currently grant the admin and organiser tiers.*

        Usage: `!show_auth_roles`
        Says whether each tier is pinned to role ids or still matching by name.
        Admins/mods only."""
        lines = []
        for label, tier in (("Admin", ADMIN_ROLES),
                            ("Organiser", ORGANISER_ROLE_NAMES)):
            configured = role_gate.tier_is_pinned(ctx.guild, tier)
            ids = role_gate.tier_role_ids(ctx.guild, tier)
            named = ", ".join(
                sorted(r.name for r in ctx.guild.roles if r.id in ids)) or "(none)"
            how = "pinned by id" if configured else "matched by NAME (not pinned)"
            lines.append(f"**{label}** — {how}: {named}")
        lines.append("")
        lines.append("Pin a tier with `!set_admin_roles` / `!set_organiser_roles`. "
                     "While a tier is matched by name, anyone who can create a role "
                     "can grant themselves that tier.")
        await ctx.send("\n".join(lines))

    @commands.hybrid_command(description="Set or clear the hub's team-server template link (admin only)")
    @commands.guild_only()
    @is_admin()
    async def set_template_link(self, ctx, link: str = ""):
        """*Set (or, with no argument, clear) this hub's team-server template link.*

        Usage: `!set_template_link [link]`
        Example: `!set_template_link https://discord.new/abc123`
        Accepts `https://discord.new/<code>`, `discord.new/<code>` or
        `https://discord.com/template/<code>`; stored as the discord.new form.
        Run in the bot channel. Admins/mods only."""
        if not (await self.check_is_bot_channel(ctx)):
            return
        canonical = ""
        if link.strip():
            canonical = template_link.normalise(link)
            if canonical is None:
                await ctx.send(f":x: That isn't a template link. Accepted forms: {template_link.ACCEPTED_FORMS}")
                return
        settings = GuildSettingsDb.get(ctx.guild.id)
        if settings is None:
            await ctx.send(":x: This server has no guild settings yet.")
            return
        settings.template_link = canonical
        GuildSettingsDb.commit(settings)  # also refreshes cached_settings
        if canonical:
            await ctx.send(f":white_check_mark: Template link set: {canonical}")
        else:
            await ctx.send(":white_check_mark: Template link cleared.")

    @commands.hybrid_command(description="Post the hub's team-server template link to the admin channel (admin only)")
    @commands.guild_only()
    @is_admin()
    async def show_template_link(self, ctx):
        """*Post the team-server template link in the hub's admin channel.*

        Usage: `!show_template_link`
        The link is posted only in the admin channel (never in the channel you
        ran this in). Admins/mods only."""
        settings = GuildSettingsDb.get(ctx.guild.id)
        link = settings.template_link if settings else ""
        if not link:
            await ctx.send(":information_source: No template link is set. Set one with `!set_template_link <link>`.")
            return
        channel, reason = hub_channel.find(ctx.guild)
        if channel is None:
            await ctx.send(f":x: Not posted: {reason}.")
            return
        sent = await hub_channel.post(
            ctx.guild,
            f":hammer_and_wrench: Team-server template: {link}\n"
            f"If the Discord app ignores it, open {template_link.browser_url(link)} in a browser.")
        if sent:
            await ctx.send(f":white_check_mark: Posted in #{channel.name}.")
        else:
            await ctx.send(f":x: Could not post in #{channel.name}.")

    @commands.hybrid_command(description="Set or clear the emoji pinned for new team servers (admin only)")
    @commands.guild_only()
    @is_admin()
    async def set_setup_emoji(self, ctx, *, names: str = ""):
        """*Set (or, with no argument, clear) the emoji this hub pins for its team servers.*

        Usage: `!set_setup_emoji [name, name, ...]`
        Example: `!set_setup_emoji backsolved, solved, presolved, skipped, what, QD`
        Replaces the list. The pinned emoji are copied first, in this order, when a
        team server is set up (and by `!copy_emoji`), before the server is filled
        with the hub's newest (`!set_setup_emoji_fill`). Names are as Discord shows
        them, capitals included; a name this server has no emoji for is reported and
        nothing is saved. Run on the hub, in the bot channel. Admins/mods only."""
        if not (await self.check_is_bot_channel(ctx)):
            return
        wanted = setup_emoji.parse(names)
        unknown = setup_emoji.missing(ctx.guild, wanted)
        if unknown:
            await ctx.send(":x: This server has no emoji named "
                           + ", ".join(f"`{n}`" for n in unknown)
                           + " (names are case-sensitive). Nothing was saved.")
            return
        settings = GuildSettingsDb.get(ctx.guild.id)
        if settings is None:
            await ctx.send(":x: This server has no guild settings yet.")
            return
        settings.setup_emoji = setup_emoji.stored(wanted)
        GuildSettingsDb.commit(settings)  # also refreshes cached_settings
        if wanted:
            await ctx.send(":white_check_mark: Pinned for new team servers, in this order: "
                           + ", ".join(f"`{n}`" for n in wanted))
        else:
            await ctx.send(":white_check_mark: Pinned list cleared: no emoji is pinned "
                           "for new team servers.")

    @commands.hybrid_command(description="Set how many emoji a new team server is filled up to (admin only)")
    @commands.guild_only()
    @is_admin()
    async def set_setup_emoji_fill(self, ctx, number: str = ""):
        """*Set how many emoji a team server is filled up to from this hub.*

        Usage: `!set_setup_emoji_fill <0-50>`
        Example: `!set_setup_emoji_fill 40`
        After the pinned emoji (`!set_setup_emoji`), a team server gets this hub's
        newest still emoji until it has this many in all, counting any the team
        added. 0 means pinned only. A new server has 50 slots, so 40 leaves the
        team ten of its own. Run on the hub, in the bot channel. Admins/mods only."""
        if not (await self.check_is_bot_channel(ctx)):
            return
        fill = setup_emoji.parse_fill(number)
        if fill is None:
            await ctx.send(f":x: Give a whole number from 0 to {setup_emoji.MAX_FILL} "
                           "(0 means pinned emoji only).")
            return
        settings = GuildSettingsDb.get(ctx.guild.id)
        if settings is None:
            await ctx.send(":x: This server has no guild settings yet.")
            return
        settings.setup_emoji_fill = fill
        GuildSettingsDb.commit(settings)  # also refreshes cached_settings
        if fill:
            await ctx.send(f":white_check_mark: New team servers are filled up to {fill} emoji.")
        else:
            await ctx.send(":white_check_mark: New team servers get the pinned emoji only.")

    @commands.hybrid_command(description="Show the emoji this hub copies to new team servers (admin only)")
    @commands.guild_only()
    @is_admin()
    async def show_setup_emoji(self, ctx):
        """*Show the emoji this hub pins for its team servers, and the fill number.*

        Usage: `!show_setup_emoji`
        Marks any pinned name this server no longer has an emoji for (it is skipped
        and reported when a team server is set up). Admins/mods only."""
        settings = GuildSettingsDb.get(ctx.guild.id)
        if settings is None:
            await ctx.send(":x: This server has no guild settings yet.")
            return
        wanted = setup_emoji.names(settings)
        gone = set(setup_emoji.missing(ctx.guild, wanted))
        if wanted:
            lines = ["Pinned for new team servers, in this order: " + ", ".join(
                f"`{n}` (**not on this server any more**)" if n in gone else f"`{n}`"
                for n in wanted)]
        else:
            lines = ["No emoji is pinned for new team servers."]
        fill = setup_emoji.fill(settings)
        if fill:
            lines.append("After those, a team server is filled with this server's newest "
                         f"emoji up to {fill} in all.")
        else:
            lines.append("Nothing more is copied after those (the fill is 0).")
        lines.append("Change these with `!set_setup_emoji` and `!set_setup_emoji_fill`.")
        await ctx.send("\n".join(lines))

    @commands.hybrid_command(description="Show channel settings (admin only)",)
    @is_admin()
    async def show_settings(self, ctx):
        """*Dump the raw settings for this channel's object (puzzle/group/hunt/guild) as JSON.*

        Usage: `!show_settings`
        Example: `!show_settings`
        For debugging. Admins/mods only."""
        settings = self.get_settings(ctx)
        assert settings is not None  # every channel type resolves a settings object
        await ctx.send(f"```json\n{settings.to_json(indent=2)}```")

    @commands.hybrid_command(description="Show puzzle settings (admin only)",)
    @is_admin()
    async def show_puzzle_settings(self, ctx):
        """*Dump this puzzle's stored fields and values for debugging.*

        Usage: `!show_puzzle_settings`
        Example: `!show_puzzle_settings`
        Run in a puzzle channel. Admins/mods only."""
        if self.get_puzzle(ctx):
            settings = []
            for attr, value in self.get_puzzle(ctx).__dict__.items():
                settings.append(f"{attr} = {value}")

            embeds = build_note_embeds(
                message="",
                notes=settings,
                title="Puzzle Settings",
                note_embed=False,
            )

            # Hybrid-friendly sending:
            # If invoked as slash, defer to avoid "interaction failed" on slow builds.
            if ctx.interaction:
                await ctx.defer()

            for e in embeds:
                await ctx.send(embed=e)

        else:
            await self.send_not_puzzle_channel(ctx)

    @commands.command()
    @is_admin()
    async def set_login(self, ctx, *, arg):
        """*Store the hunt's login username and password (shown on hunt info).*

        Usage: `!set_login username:password`
        Example: `!set_login team42:hunter2`
        Run in any channel belonging to the hunt. Admins/mods only."""
        if self.get_channel_type(ctx) == "Guild":
            await ctx.send(":x: This must be sent in a channel related to a hunt")
            return

        if ":" in arg:
            username, password = arg.split(":", 1)
            hunt = self.get_hunt(ctx)
            assert hunt is not None  # non-Guild channels always resolve their hunt
            await self.service.update_hunt_settings(hunt, username=username, password=password)
            await self.service.notifier.refresh_info(ctx.guild, hunt)
            return await ctx.send(
                f":white_check_mark: I've updated the login details for hunt {hunt.name}"
            )

        await ctx.send(f"Unable to parse details {arg}, try using `!set_login username:password`")

    @commands.command()
    @is_admin()
    async def set_team(self, ctx, *, arg: str = ""):
        """*Set the name of the team playing this hunt (shown on the dashboard and hunt info).*

        Usage: `!set_team team name` -- or `!set_team` alone to clear it.
        Example: `!set_team Quarantined Decrypters`
        Run in any channel belonging to the hunt. Admins/mods only."""
        if self.get_channel_type(ctx) == "Guild":
            await ctx.send(":x: This must be sent in a channel related to a hunt")
            return
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # non-Guild channels always resolve their hunt
        name = arg.strip() or None
        try:
            await self.service.update_hunt_settings(hunt, team_name=name)
        except TeamNameTooLong:
            return await ctx.send(f":x: Team names can be at most {TEAM_NAME_MAX} characters.")
        await self.service.notifier.refresh_info(ctx.guild, hunt)
        if name:
            return await ctx.send(
                f":white_check_mark: Team name for hunt {hunt.name} is now **{name}**")
        await ctx.send(f":white_check_mark: Cleared the team name for hunt {hunt.name}")

    @commands.command()
    @is_admin()
    async def set_start(self,ctx,timestamp:int):
        """*Set the hunt's start time from a UNIX timestamp (seconds since epoch).*

        Usage: `!set_start timestamp`
        Example: `!set_start 1767225600`
        Run in any channel belonging to the hunt. Admins/mods only."""
        if self.get_channel_type(ctx) == "Guild":
            await ctx.send(":x: This must be sent in a channel related to a hunt")
            return

        hunt = self.get_hunt(ctx)
        assert hunt is not None  # non-Guild channels always resolve their hunt
        await self.service.update_hunt_settings(hunt, start_timestamp=timestamp)
        await self.service.notifier.refresh_info(ctx.guild, hunt)
        return await ctx.send(
            f":white_check_mark: I've updated the start time for hunt {hunt.name}"
        )

    @commands.command()
    @is_admin()
    async def set_end(self, ctx, timestamp: str):
        """*Set the hunt's end time from a UNIX timestamp, or `none` for no end date.*

        Usage: `!set_end timestamp` or `!set_end none`
        Example: `!set_end 1767398400`
        Run in any channel belonging to the hunt. Admins/mods only."""
        if self.get_channel_type(ctx) == "Guild":
            await ctx.send(":x: This must be sent in a channel related to a hunt")
            return

        hunt = self.get_hunt(ctx)
        assert hunt is not None  # non-Guild channels always resolve their hunt
        if timestamp.lower() == "none":
            end = None
        else:
            try:
                end = int(timestamp)
            except ValueError:
                return await ctx.send(
                    ":x: Give a UNIX timestamp, or `none` for no end date: `!set_end 1767398400`")
            if hunt.start_timestamp and end <= hunt.start_timestamp:
                return await ctx.send(":x: The end time must be after the hunt's start time.")
        await self.service.update_hunt_settings(hunt, end_timestamp=end)
        await self.service.notifier.refresh_info(ctx.guild, hunt)
        what = f"<t:{end}:f>" if end is not None else "no end date"
        return await ctx.send(
            f":white_check_mark: I've set the end time for hunt {hunt.name} to {what}"
        )

    @commands.command(aliases=["update_setting","update_puzzle_setting","update_puzzle_settings"])
    @is_admin()
    async def update_settings(self, ctx, setting_key: str, setting_value: str):
        """*Set a single setting field on this channel's object (puzzle/group/hunt/guild).*

        Usage: `!update_settings key value`
        Example: `!update_settings discord_bot_emoji ":dog:"`
        Quote a value containing spaces. Inspect available keys with `!show_settings`.
        Use the `!update_puzzle_settings` alias to target the puzzle in this channel.
        The authorisation and guild-identity keys (`admin_role_ids`,
        `organiser_role_ids`, `guild_id`, `guild_name`) are refused here — set the
        role ids with `!set_admin_roles` / `!set_organiser_roles`, which validate
        them and won't lock you out. Admins/mods only."""
        # Refused before anything is resolved or written, so a protected key can
        # never reach a commit (see PROTECTED_SETTING_KEYS).
        if setting_key in PROTECTED_SETTING_KEYS:
            await ctx.send(
                f":x: `{setting_key}` cannot be set from this command — it would "
                f"skip the checks that keep this guild's settings recoverable. "
                f"{PROTECTED_SETTING_KEYS[setting_key]}")
            return
        command = ctx.invoked_with
        if command not in ("update_puzzle_setting", "update_puzzle_settings"):
            settings = self.get_settings(ctx)
        elif self.get_puzzle(ctx):
            settings = self.get_puzzle(ctx)
        else:
            await self.send_not_puzzle_channel(ctx)
            return
        if isinstance(settings, HuntData) and setting_key == "voice_per_puzzle":
            # Stored only by its narrow setter (the generic commit skips it), so
            # the generic path below would report success and save nothing.
            choice = setting_value.strip().lower()
            if choice not in ("true", "1", "on", "false", "0", "off"):
                await ctx.send(f":x: Cannot set `{setting_key}={setting_value}`, needs "
                               f"on/off (or true/false, 1/0).")
                return
            new = choice in ("true", "1", "on")
            old_flag = bool(settings.voice_per_puzzle)
            await asyncio.to_thread(HuntJsonDb.set_voice_per_puzzle, settings.id, new)
            settings.voice_per_puzzle = new
            await self.service.notifier.board_changed(settings)
            await ctx.send(f":white_check_mark: Updated `{setting_key}={new}` from old value: "
                           f"`{old_flag}`")
            return
        if isinstance(settings, HuntData) and setting_key == "shared_unassigned_sheet":
            # Narrow-setter column like voice_per_puzzle: the generic commit skips it.
            choice = setting_value.strip().lower()
            if choice not in ("true", "1", "on", "false", "0", "off"):
                await ctx.send(f":x: Cannot set `{setting_key}={setting_value}`, needs "
                               f"on/off (or true/false, 1/0).")
                return
            new = choice in ("true", "1", "on")
            old_flag = bool(settings.shared_unassigned_sheet)
            await asyncio.to_thread(HuntJsonDb.set_shared_unassigned_sheet, settings.id, new)
            settings.shared_unassigned_sheet = new
            await self.service.notifier.board_changed(settings)
            where = ("are tabs in the hunt's Reference spreadsheet" if new
                     else "each get a spreadsheet of their own")
            note = ("" if settings.sheet_mode == "groups"
                    else " (It only applies while the sheet mode is `groups`.)")
            await ctx.send(f":white_check_mark: Updated `{setting_key}={new}` from old value: "
                           f"`{old_flag}`. New puzzles with no group {where}; sheets that "
                           f"already exist stay where they are.{note}")
            return
        if isinstance(settings, HuntData) and setting_key == "header_style":
            # Narrow-setter column like voice_per_puzzle: the generic commit skips it.
            choice = setting_value.strip().lower()
            if choice not in HEADER_STYLES:
                await ctx.send(f":x: Cannot set `{setting_key}={setting_value}`, "
                               f"needs `full` or `compact`.")
                return
            old_style = settings.header_style
            await asyncio.to_thread(HuntJsonDb.set_header_style, settings.id, choice)
            settings.header_style = choice
            await ctx.send(f":white_check_mark: Updated `{setting_key}={choice}` from old value: "
                           f"`{old_style}`. Puzzles created from now on get the "
                           f"{HEADER_STYLE_LABELS[choice].lower()}; existing puzzles keep theirs.")
            return
        unstored = _UNSTORED_SETTING_KEYS.get(type(settings), {})
        if setting_key in unstored:
            # The generic commit skips these, so the path below would reply
            # "Updated" and save nothing.
            await ctx.send(f":x: `{setting_key}` can't be set from this command. "
                           f"{unstored[setting_key]}")
            return
        if hasattr(settings, setting_key):
            old_value = getattr(settings, setting_key)
            value: Any
            if type(old_value) == str:
                value = setting_value
                setattr(settings, setting_key, setting_value)
            elif type(old_value) == int:
                try:
                    value = int(setting_value)
                except ValueError:
                    await ctx.send(f":x: Cannot set `{setting_key}={setting_value}`, needs integer input.")
                    return
            elif type(old_value) == bool:
                if setting_value.strip().lower() in ('false', '0'):
                    value = False
                elif setting_value.strip().lower() in ('true', '1'):
                    value = True
                else:
                    await ctx.send(f":x: Cannot set `{setting_key}={setting_value}`, needs boolean input (0, 1, true, false).")
                    return
            else:
                await ctx.send(f":x: `{setting_key}` is type `{type(old_value).__name__}` and cannot be set from this command.")
                return

            setattr(settings, setting_key, value)
            if command not in ("update_puzzle_setting", "update_puzzle_settings"):
                self.save_settings(ctx, settings)
            else:
                PuzzleJsonDb.commit(settings)

            if setting_key == "google_sheet_id" and isinstance(settings, HuntData):
                # Another spreadsheet: the old one's tab id means nothing in it.
                HuntJsonDb.set_reference_page(settings.id, None)
                settings.reference_sheet_page_id = None
                try:
                    await self.service.ensure_reference_page(settings)
                except Exception:
                    logger.exception("update_settings: could not look for the Reference tab "
                                     "of hunt %s", settings.id)

            # This escape-hatch command bypasses puzzle_service, so it must do its
            # own pin refresh + board push (the proper !status/!type/!priority
            # paths get both for free via service.update_puzzle_field).
            ch_type = self.get_channel_type(ctx)
            if ch_type in ("Hunt", "Metapuzzle", "Capstone", "Runaround", "Group", "Puzzle"):
                # Best-effort, mirroring the web-side web_refresh_info seam: a
                # hand-broken channel with no pinned info message would otherwise
                # raise IndexError here (channel_pins[-1]) after the settings
                # already committed above, leaving the user with an error and no ack.
                try:
                    await self.info(ctx, update=True)
                except Exception:
                    logger.exception(
                        "update_settings: failed to refresh pinned info after setting %s",
                        setting_key,
                    )
            hunt = self.get_hunt(ctx)
            if hunt is not None:
                await self.service.notifier.board_changed(hunt)

            await ctx.send(f":white_check_mark: Updated `{setting_key}={value}` from old value: `{old_value}`")
        else:
            await ctx.send(f":exclamation: Unrecognized setting key: `{setting_key}`. Use `!show_settings` for more info.")


    @commands.hybrid_command(description="List puzzles",aliases=["list"])
    async def list_puzzles(self, ctx):
        """*List the puzzles in the current group with their type, status and solution.*

        Usage: `!list_puzzles`
        Example: `!list_puzzles`
        Run in a puzzle or group channel. Alias: `!list`.
        For a whole-hunt overview, use the dashboard website."""
        all_puzzles = {}
        embed_title = ""
        tag_group = self.get_tag_group(ctx)
        hunt = self.get_hunt(ctx)
        if self.get_channel_type(ctx) in (*GROUP_TYPES, "Puzzle") and tag_group is not None:
            round_puzzles = PuzzleJsonDb.get_all_from_tag_group(tag_group.id)
            all_puzzles[tag_group.id] = {
                        'name': tag_group.name,
                        'puzzles': round_puzzles
                    }
            embed_title = f"Puzzles in Group {tag_group.name}"
        elif hunt is not None:
            # Outside a round but still inside a hunt (e.g. the hunt's own
            # channel): list every round. This used to point at the website
            # because an embed could not hold a whole hunt; Components V2
            # spills across messages instead, so the listing is viable here.
            for group in TagGroupJsonDb.get_all(hunt.id):
                all_puzzles[group.id] = {
                    'name': group.name,
                    'puzzles': PuzzleJsonDb.get_all_from_tag_group(group.id),
                }
            embed_title = f"Puzzles in {hunt.name}"
        else:
            # No hunt context at all - there is genuinely nothing to list.
            await ctx.send(":x: Please go to https://quarantinedecrypters.com for an overview of all puzzles")

        # Components V2: one section per round, rendered full width. The embed
        # version chopped each round at 15 puzzles into "part N" fields purely
        # to stay under the 1024-character embed field limit - a TextDisplay
        # has no per-field limit, so a round stays a single list.
        sections = []
        for round_id in all_puzzles:
            lines = []
            for puzzle in all_puzzles[round_id]['puzzles']:
                line = f"{puzzle.name} - {puzzle.channel_mention}"
                if puzzle.puzzle_type:
                    line += f" type:{puzzle.puzzle_type}"
                if puzzle.solution:
                    line += f" sol:**{puzzle.solution}**"
                elif puzzle.status:
                    line += f" status:{format_status(puzzle.status)}"
                lines.append(line)
            if lines:
                sections.append((all_puzzles[round_id]['name'], "\n".join(lines)))

        # Three renderings, one switch, so they can be compared in Discord:
        #   "plain"   message content - the only one that uses the FULL window
        #             width, but capped at 2000 chars so more messages
        #   "text"    Components V2, no Container
        #   "card"    Components V2 in a Container (accent bar)
        # Measured on a ~2000px window, "text" and "card" are both stuck in the
        # same narrow column as the embed this replaced - components do not
        # escape it. Only "plain" is actually wide.
        style = "plain"
        if style == "plain":
            await send_plain(ctx, build_plain_messages(
                title=embed_title, sections=sections,
            ))
        else:
            await send_views(ctx, build_sectioned_views(
                title=embed_title,
                sections=sections,
                boxed=(style == "card"),
                accent_colour=discord.Colour.blurple(),
            ))

    async def get_or_create_channel(
        self, guild, category: discord.CategoryChannel, channel_name: str, channel_type, **kwargs
    ):
        """Retrieve given channel by name/category or create one."""
        return await _channels.get_or_create_channel(guild, category, channel_name, channel_type, **kwargs)


    async def _refresh_pinned_info(self, channel: discord.TextChannel, *, embed=None, embeds=None):
        """Edit the bot's own pinned info message in ``channel``, recreating it if missing.

        #20: bang commands used to assume ``(await channel.pins())[-1]`` was always
        our info message and edited it unconditionally. If a mod unpinned/deleted it
        (or the pin isn't the bot's own — e.g. some other message got pinned after
        it, or the channel has >50 pins so [-1] isn't the oldest), that raised
        IndexError/Forbidden after the DB mutation had already committed. Find our
        pin by author instead, and re-send + re-pin rather than crash if it's gone.

        Any other Discord error (P1: a 400 for an over-long field, or a 5xx) is
        logged and None returned: the caller's change is already saved, so a
        stale pin must not kill the command. Nothing is re-sent then -- the
        same embed would be rejected again, and after a failed pins read our
        pin may well exist.
        """
        # The info pin is the bot's OLDEST pin. Every pin is read (limit=None):
        # the default newest 50 missed it past 50 pins, and each refresh then
        # posted another copy.
        bot_pin = None
        try:
            async for m in channel.pins(limit=None, oldest_first=True):
                if m.author.id == self.bot.user.id:
                    bot_pin = m
                    break
        except discord.Forbidden:
            logger.exception("_refresh_pinned_info: cannot fetch pins in channel %s", channel.id)
        except discord.HTTPException:
            logger.exception("_refresh_pinned_info: fetching pins failed in channel %s", channel.id)
            return None
        if bot_pin is not None:
            try:
                return await (bot_pin.edit(embeds=embeds) if embeds is not None else bot_pin.edit(embed=embed))
            except discord.Forbidden:
                logger.exception(
                    "_refresh_pinned_info: cannot edit pin %s in channel %s", bot_pin.id, channel.id
                )
            except discord.HTTPException:
                logger.exception(
                    "_refresh_pinned_info: Discord rejected the edit of pin %s in channel %s",
                    bot_pin.id, channel.id)
                return None
        try:
            if embeds is not None:
                message = await channel.send(embeds=embeds)
            else:
                assert embed is not None  # callers pass exactly one of embed/embeds
                message = await channel.send(embed=embed)
            await message.pin()
            return message
        except discord.HTTPException:  # Forbidden included
            logger.exception("_refresh_pinned_info: cannot send/pin replacement in channel %s", channel.id)
            return None

    # --- Pinned info ("welcome") embeds -------------------------------------
    # All four (hunt, group chat, meta, puzzle) share one shape: the title is
    # the thing's name and links to its dashboard page, a one-sentence
    # description says what the channel is for, then links, then commands
    # (everyday first, tagging next, organiser-only last). Lines are built
    # flat - no indented literals - so nothing needs flush_left.

    # Accent colour per channel kind, so a pin is recognisable at a glance.
    # Target kinds match the dashboard's badges (frontend MetaBadge.tsx KINDS, Mantine
    # shade 6): meta grape, capstone orange, runaround red. The others are Mantine
    # blue.6 / teal.6 and a neutral slate. Add-on embeds take their main embed's colour.
    WELCOME_COLOUR_HUNT = discord.Colour(0x5C6B7A)       # slate
    WELCOME_COLOUR_GROUP = discord.Colour(0x12B886)      # teal.6
    WELCOME_COLOUR_META = discord.Colour(0xBE4BDB)       # grape.6
    WELCOME_COLOUR_CAPSTONE = discord.Colour(0xFD7E14)   # orange.6
    WELCOME_COLOUR_RUNAROUND = discord.Colour(0xFA5252)  # red.6
    WELCOME_COLOUR_PUZZLE = discord.Colour(0x228BE6)     # blue.6

    @staticmethod
    def _welcome_embed(title, url, description, colour) -> discord.Embed:
        """Embed whose title is ``title`` linked to ``url``. Discord rejects a
        relative embed url (no dashboard address set), so only an absolute one is set."""
        embed = discord.Embed(title=(title or "")[:EMBED_TITLE_LIMIT], description=description,
                              colour=colour)
        if Puzzles._is_absolute(url):
            embed.url = url
        return embed

    def _board_puzzle_url(self, ctx, hunt, puzzle, guild_data=None) -> str:
        """The puzzle's dashboard deep link: the hunt board with its drawer open
        (?puzzle=<id>). A mini is not on the board, so it gets the bare board."""
        url = self._overview_url(ctx, hunt, guild_data)
        if puzzle.mini_of is not None:
            return url
        return f"{url}?puzzle={puzzle.id}"

    @staticmethod
    def _is_absolute(url) -> bool:
        return bool(url) and str(url).startswith(("http://", "https://"))

    @staticmethod
    def _timestamp(ts) -> str:
        return f"<t:{ts}:f> (<t:{ts}:R>)"

    async def send_initial_hunt_channel_messages(self, ctx, channel: discord.TextChannel, **kwargs):
        hunt = kwargs.get('hunt',self.get_hunt(ctx))
        assert hunt is not None  # hunt channel welcomes always have their hunt row
        dashboard = self._overview_url(ctx, hunt, kwargs.get('guild_data'))
        embed = self._welcome_embed(
            hunt.name, dashboard, None, self.WELCOME_COLOUR_HUNT)

        lines = []
        times = []
        if hunt.start_timestamp:
            times.append(f"Starts {self._timestamp(hunt.start_timestamp)}")
        if hunt.end_timestamp:
            times.append(f"Ends {self._timestamp(hunt.end_timestamp)}")
        if times:
            lines.append(" · ".join(times))

        files_mode = new_sheets_get_own_file(hunt)
        sheet_label = "Reference sheet" if files_mode else "Google Sheet"
        # With no dashboard address at all the link would be relative (unclickable).
        links = [f"[Dashboard]({dashboard})"] if self._is_absolute(dashboard) else []
        if hunt.url:
            links.append(f"[Hunt website]({urls.normalize_external_url(hunt.url)})")
        if hunt.google_sheet_id:
            links.append(f"[{sheet_label}]({spreadsheet_link(hunt.google_sheet_id)})")
        folder = drive_folder_link(hunt.drive_folder_id) if files_mode else None
        if folder:
            links.append(f"[Drive folder]({folder})")
        if hunt.solved_sheet_id and not files_mode:
            links.append(f"[Solved sheet]({spreadsheet_link(hunt.solved_sheet_id)})")
        if _voice_id(hunt):
            links.append(f"🔊 <#{hunt.voice_channel_id}>")
        lines.append(" · ".join(links))

        if hunt.team_name:
            lines.append(f"Team: {hunt.team_name}")
        if hunt.username and hunt.password:
            lines.append(f"Login: {hunt.username} / {hunt.password}")
        elif hunt.username:
            lines.append(f"Login: {hunt.username}")
        elif hunt.password:
            lines.append(f"Password: {hunt.password}")
        # Discord rejects an empty field (no times, links or login) and one
        # over 1024 characters; either fails the whole pin.
        lines = [line for line in lines if line]
        if lines:
            embed.add_field(name="Hunt", value=truncate_field("\n".join(lines)), inline=False)

        # The dashboard's group-type order; !r still works but isn't advertised.
        embed.add_field(
            name="Create (organisers)",
            value="\n".join((
                "`!mp name` Metapuzzle",
                "`!g name` Group (no meta)",
                "`!cs name` Capstone",
                "`!ra name` Runaround",
            )),
            inline=False,
        )
        embed.add_field(
            name="Other",
            value="`!p name` add a puzzle · `!info` re-post this · `!set_login user:password`",
            inline=False,
        )
        # The hunt's own working sheets, as a puzzle pin lists its extra sheets.
        sheets = list(self.service.get_hunt_sheets(hunt))
        if sheets:
            sheets_embed = discord.Embed(colour=embed.colour)
            sheets_embed.add_field(
                name="Working sheets",
                value=cap_lines_for_field(self.create_hunt_sheet_list(hunt, sheets),
                                          "use `!list_sheets`"),
                inline=False,
            )
            embeds = [embed, sheets_embed]
            if kwargs.get("update", False):
                return await self._refresh_pinned_info(channel, embeds=embeds)
            return await channel.send(embeds=embeds)
        if kwargs.get("update", False):
            return await self._refresh_pinned_info(channel, embed=embed)
        else:
            return await channel.send(embed=embed)

    def _add_puzzle_links_field(self, ctx, embed, puzzle, hunt, guild_data=None):
        """One " · "-separated line: Dashboard first, then the puzzle's page,
        its sheet, the hunt's reference sheet (files mode) and voice channel.
        Links with nothing to point at are left out rather than shown as "?"."""
        dashboard = self._overview_url(ctx, hunt, guild_data)
        links = [f"[Dashboard]({dashboard})"] if self._is_absolute(dashboard) else []
        if puzzle.url:
            links.append(f"[Puzzle]({urls.normalize_external_url(puzzle.url)})")
        if hunt.google_sheet_id:
            spreadsheet_url = urls.spreadsheet_url(self.get_puzzle_sheet(ctx, puzzle, hunt),
                                                   puzzle.google_page_id)
            links.append(f"[Google Sheet]({spreadsheet_url})")
        if in_own_file(hunt, puzzle):
            # The puzzle's link above is its own file; the hunt-wide one is here.
            links.append(f"[Reference sheet]({spreadsheet_link(hunt.google_sheet_id)})")
        if _voice_id(puzzle):
            # <#id> renders as a clickable link to the voice channel.
            links.append(f"🔊 <#{puzzle.voice_channel_id}>")
        # No links at all is an empty field, which Discord rejects (and with it
        # the whole pin), so the field is left out.
        if links:
            embed.add_field(name="Links", value=truncate_field(" · ".join(links)), inline=False)

    # Solve/answer lines shared verbatim by the meta and puzzle pins (the meta
    # pin adds !feeders). Single source so the two pins can't drift.
    _SOLVE_COMMAND_LINES = (
        "`!s ANSWER` solve it (moves this channel to Solved) · `!mark_as_complete` solved, no answer",
        "`!ps ANSWER` add one of several answers · `!answers N` how many (`N?` a guess; "
        "solves once all are in) · `!remove_answer ANSWER` take one back · `!unsolve` reopen",
    )

    @classmethod
    def _solve_commands_field_value(cls, *, extra=(), mini=False):
        lines: list[str] = list(cls._SOLVE_COMMAND_LINES)
        if mini:
            # A solved mini's thread is archived, not moved.
            lines[0] = lines[0].replace("(moves this channel to Solved)", "(archives this thread)")
        return "\n".join((*lines, *extra))

    # Per-puzzle detail lines shared by the meta and puzzle pins (#78: one source).
    _PUZZLE_COMMAND_LINES = (
        "`!status S` · `!type T` · `!priority P` · `!link url` set this puzzle's details",
        "`!note text` add a note · `!notes` list them · `!erase_note N` erase one",
        "`!clue text` log a clue to the evidence sheet (`!clues` for several) · "
        "`!add_sheet name` add a working sheet",
    )

    @classmethod
    def _puzzle_commands_field_value(cls):
        return "\n".join(cls._PUZZLE_COMMAND_LINES)

    @staticmethod
    def _code_footer(code, *, capstone=False) -> str:
        # #70: a capstone's members inform it; feeds is the wrong tag for them.
        commands_ = "!informs" if capstone else "!feeds / !informs"
        return f"Code {code} — use it with {commands_} in other puzzles' channels"

    @staticmethod
    def _tagging_field_value(code, noun, *, capstone=False):
        """One line of tagging commands for a group, run in a member's channel."""
        if capstone:
            # #70: capstone members inform; feeds would shift it toward a meta.
            return (f"`!informs {code}` inform this capstone (use this for its members) · "
                    f"`!remove_from {code}` leave it · "
                    f"`!feeds_only {code}` / `!feeds {code}` make a feeder instead — not for capstones")
        return (f"`!feeds_only {code}` join this {noun} and move here · "
                f"`!feeds {code}` join, channel stays put · "
                f"`!informs {code}` inform it · `!remove_from {code}` leave it")

    def _build_embed_list(self, ctx=None, embed: Optional[discord.Embed] = None, puzzle: Optional[PuzzleData] = None, hunt: Optional[HuntData] = None, guild_data: Optional[GuildSettings] = None):
        """Wrap the main embed plus optional sheets, images and minis embeds in a list.

        Each add-on takes the main embed's colour so Discord shows the pin as one
        stack (colour costs nothing in the 6000-char budget)."""
        assert embed is not None and puzzle is not None  # callers always pass both; defaults are keyword-style only
        embed_list = [embed]
        if len(puzzle.additional_sheets) > 0:
            sheets_embed = discord.Embed()
            # Each line is a long sheet URL: ten short names already pass the
            # 1024-character field limit, so the rest are counted.
            sheets_embed.add_field(
                name="Extra sheets",
                value=cap_lines_for_field(self.create_additional_sheet_list(ctx, puzzle, hunt),
                                          "use `!list_sheets`"),
                inline=False,
            )
            embed_list.append(sheets_embed)
        sheets_count = len(embed_list)
        minis = self.service.get_minis(puzzle.id)
        if minis:
            # The 6000-char budget is per MESSAGE: the minis embed may only use what
            # the main and extra-sheets embeds, and the images embed sized after it
            # (below), leave. A provisional images embed measures that room; the
            # margin covers the images builder's own allowance for its heading.
            provisional = self._build_images_embed(ctx, embed_list, puzzle, hunt, guild_data)
            used = sum(len(e) for e in embed_list)
            if provisional is not None:
                used += len(provisional) + len("Images") + 50
            embed_list.append(self._build_mini_list_embed(puzzle, minis, hunt, already_used=used))
        images_embed = self._build_images_embed(ctx, embed_list, puzzle, hunt, guild_data)
        if images_embed is not None:
            embed_list.insert(sheets_count, images_embed)
        for extra in embed_list[1:]:
            extra.colour = embed.colour
        return embed_list

    def _build_images_embed(self, ctx, embed_list, puzzle: PuzzleData, hunt: Optional[HuntData],
                            guild_data: Optional[GuildSettings]) -> Optional[discord.Embed]:
        """Embed listing links to the puzzle's images, sized to the room left in
        the message's 6000-char embed budget; None if there is nothing to show."""
        if hunt is None:
            return None
        if guild_data is None and ctx is not None:
            guild_data = self.get_guild_data(ctx)
        base = urls.dashboard_base(getattr(guild_data, "website_url", ""))
        if not base:
            return None
        other = sum(len(e) for e in embed_list)
        budget = min(1024, 6000 - other - len("Images") - 50)
        # A mini puzzle is not in the board's puzzle list, so its links use the
        # image-only form (?puzzle=<mini> would say the puzzle no longer exists).
        link_puzzle_id = None if puzzle.mini_of is not None else puzzle.id
        try:
            value = images_field_value(
                pin_images_for(puzzle.id), base, hunt.uid or str(hunt.id), link_puzzle_id, budget)
        except Exception:
            # Optional extra: never let it stop a welcome/pin message.
            logger.exception("images field failed for puzzle %s", puzzle.id)
            return None
        if not value:
            return None
        images_embed = discord.Embed()
        images_embed.add_field(name="Images", value=value, inline=False)
        return images_embed

    def _build_mini_list_embed(
        self,
        puzzle: PuzzleData,
        minis,
        hunt: Optional[HuntData] = None,
        *,
        title: str = "Mini-puzzles",
        overflow_hint: str = "use `!list_minis`",
        already_used: int = 0,
    ) -> discord.Embed:
        """Render the mini list into one embed that respects Discord's limits.

        A single 1024-char field used to hold the whole list, and a minimeta with
        ~8 minis overflowed it - Discord then rejected the *entire* pinned-info
        edit (50035), so `!add_mini`, `!info` and `!solve` all failed on that
        channel. The list goes in the description (4096) and spills into
        "(cont.)" fields, with anything past the per-embed budget counted rather
        than silently dropped.
        """
        continuation_name = f"{title} (cont.)"[:FIELD_NAME_LIMIT]
        overflow_name = "More"
        # The title, the field names and the overflow note all spend from the
        # same 6000-char embed budget as the values. Reserve the fixed costs
        # here; per-field names are charged as they are actually emitted.
        # already_used: what the other embeds of the same message spend, since
        # Discord's 6000 cap is on the whole message (a pin with extra sheets
        # and a full mini list otherwise went over and the edit was rejected).
        reserved = (
            already_used
            + len(title)
            + len(overflow_name)
            + len(f"…and 999 more — {overflow_hint}")
        )

        fit = split_lines_for_embed(
            self.create_mini_list(puzzle, minis, hunt),
            reserved=reserved,
            field_name_cost=len(continuation_name),
            max_fields=MAX_FIELDS - 1,  # leave one slot for the overflow note
        )

        embed = discord.Embed(title=title, description=fit.description)
        for value in fit.fields:
            embed.add_field(name=continuation_name, value=value, inline=False)
        if fit.dropped:
            embed.add_field(
                name=overflow_name,
                value=f"…and {fit.dropped} more — {overflow_hint}",
                inline=False,
            )
        return embed

    @staticmethod
    def _add_puzzle_status_fields(embed, puzzle):
        """Add Status/Solution/Answers/Type/Priority fields for a puzzle to an
        embed, inline so they share a row. A field with nothing set is left out."""
        try:
            progress = answer_progress(puzzle)
            for name, value in (
                ("Status", format_status(puzzle.status)),
                ("Solution", puzzle.solution),
                ("Answers", progress),
                ("Type", puzzle.puzzle_type),
                ("Priority", format_priority(shown_priority(puzzle))),
            ):
                if value:
                    # A many-answer Solution passes the 1024-character field limit.
                    embed.add_field(name=name, value=truncate_field(value), inline=True)
        except Exception:
            logger.exception("Failed to add puzzle status fields to embed")

    async def send_initial_metapuzzle_channel_messages(self, ctx, channel: discord.TextChannel, **kwargs) -> Optional[discord.Message]:
        """Send intro message on a meta channel"""
        tag_group = kwargs.get('tag_group', self.get_tag_group(ctx))
        hunt = kwargs.get('hunt', self.get_hunt(ctx))
        puzzle = kwargs.get('puzzle', self.get_puzzle(ctx))
        # Meta channel welcomes always resolve their group, hunt and target puzzle.
        assert tag_group is not None and hunt is not None and puzzle is not None
        guild_data = kwargs.get('guild_data')

        # Capstone/runaround share this welcome with plain metas, but their default
        # tagging edge differs (TYPE_DEFAULTS): a capstone's members should use
        # !informs, not !feeds_only/!feeds, or tagging one silently shifts the
        # group toward meta semantics (#70). Word the channel kind and the
        # recommended tagging command to match the group's actual type.
        kind = {"Capstone": "capstone", "Runaround": "runaround"}.get(tag_group.type, "meta")
        rename_target = "metapuzzle" if kind == "meta" else kind
        code = tag_group.group_code

        embed = self._welcome_embed(
            puzzle.name, self._board_puzzle_url(ctx, hunt, puzzle, guild_data),
            f"The {kind} channel for {tag_group.name}: discuss the group and solve the "
            f"{kind} here. The first columns of its sheet are the bot's (puzzle titles "
            "and answers) and get overwritten.",
            {"capstone": self.WELCOME_COLOUR_CAPSTONE,
             "runaround": self.WELCOME_COLOUR_RUNAROUND}.get(kind, self.WELCOME_COLOUR_META))
        embed.set_footer(text=self._code_footer(code, capstone=tag_group.type == "Capstone"))
        # Section order matches the puzzle pin: Links, status, Solving, Commands,
        # Tagging, Puzzle details, Organisers.
        self._add_puzzle_links_field(ctx, embed, puzzle, hunt, guild_data)
        self._add_puzzle_status_fields(embed, puzzle)
        # !feeders counts a meta's feeding answers; it refuses on other kinds.
        feeders = ("`!feeders N` how many answers feed this meta",) if kind == "meta" else ()
        embed.add_field(name="Solving", value=self._solve_commands_field_value(extra=feeders),
                        inline=False)
        embed.add_field(
            name="Commands",
            value=f"`!p name` add a puzzle to this {kind} · `!list` its puzzles · `!info` re-post this",
            inline=False,
        )
        embed.add_field(
            name="Tagging (run in the other puzzle's channel)",
            value=self._tagging_field_value(code, kind, capstone=tag_group.type == "Capstone"),
            inline=False,
        )
        embed.add_field(name="Puzzle details", value=self._puzzle_commands_field_value(),
                        inline=False)
        embed.add_field(
            name="Organisers",
            value=(f"`!sync` tag every puzzle in this category into the {kind} · "
                   f"`!rename_meta name` rename the {rename_target}"),
            inline=False,
        )
        embed_list = self._build_embed_list(ctx=ctx, embed=embed, puzzle=puzzle, hunt=hunt, guild_data=guild_data)

        if kwargs.get("update", False):
            return await self._refresh_pinned_info(channel, embeds=embed_list)
        else:
            return await channel.send(embeds=embed_list)

    async def send_initial_group_channel_messages(self, ctx, channel: discord.TextChannel, **kwargs) -> Optional[discord.Message]:
        """Send intro message on a group/round channel"""
        tag_group = kwargs.get('tag_group', self.get_tag_group(ctx))
        hunt = kwargs.get('hunt', self.get_hunt(ctx))
        assert tag_group is not None  # group channel welcomes always have their group row
        dashboard = self._overview_url(ctx, hunt, kwargs.get('guild_data'))
        description = f"General chat for {tag_group.name}."
        if tag_group.target_puzzle_id:
            # A targeted group that kept its chat: point at the target.
            target = PuzzleJsonDb.get_by_attr(id=tag_group.target_puzzle_id)
            kind = _GROUP_TARGET_KIND.get(tag_group.type)
            if target is not None and kind is not None and target.channel_mention:
                description += f" Its {kind} is {target.channel_mention}."
        # The title already links the dashboard. A group with a spreadsheet of
        # its own (a groups hunt, or a collected group) links that too: an
        # empty group is not on the board yet, so this is the only way to it.
        embed = self._welcome_embed(tag_group.name, dashboard, description,
                                    self.WELCOME_COLOUR_GROUP)
        code = tag_group.group_code
        capstone = tag_group.type == "Capstone"
        embed.set_footer(text=self._code_footer(code, capstone=capstone))
        links = []
        if getattr(tag_group, "url", None):
            links.append(f"[Group page]({urls.normalize_external_url(tag_group.url)})")
        if getattr(tag_group, "google_sheet_id", None):
            links.append(f"[Group spreadsheet]({spreadsheet_link(tag_group.google_sheet_id)})")
        if links:
            embed.add_field(name="Links", inline=False, value=" · ".join(links))
        embed.add_field(
            name="Commands",
            value=("`!p name` add a puzzle to this group · `!list` its puzzles · "
                   "`!link url` set its page on the hunt site · `!info` re-post this"),
            inline=False,
        )
        embed.add_field(
            name="Tagging (run in the other puzzle's channel)",
            value=self._tagging_field_value(code, "group", capstone=capstone),
            inline=False,
        )
        organisers = []
        if not self._is_displaced_chat(tag_group, channel):    # !sync refuses there
            organisers.append("`!sync` tag every puzzle in this category into the group")
        if not tag_group.target_puzzle_id:
            organisers.append("`!make_target` in a member's channel makes it this group's meta")
        if organisers:
            embed.add_field(name="Organisers", value=" · ".join(organisers), inline=False)
        if kwargs.get("update", False):
            return await self._refresh_pinned_info(channel, embed=embed)
        else:
            return await channel.send(embed=embed)

    async def send_initial_puzzle_channel_messages(self, ctx, channel: discord.TextChannel, **kwargs) -> Optional[discord.Message]:
        """Send intro message on a puzzle channel"""
        puzzle = kwargs.get("puzzle", self.get_puzzle(ctx))
        hunt = kwargs.get('hunt', self.get_hunt(ctx))
        assert puzzle is not None and hunt is not None  # puzzle channel welcomes always have both
        guild_data = kwargs.get('guild_data')
        embed = self._welcome_embed(
            puzzle.name, self._board_puzzle_url(ctx, hunt, puzzle, guild_data),
            None, self.WELCOME_COLOUR_PUZZLE)
        self._add_puzzle_links_field(ctx, embed, puzzle, hunt, guild_data)
        self._add_puzzle_status_fields(embed, puzzle)
        embed.add_field(name="Solving", inline=False, value=self._solve_commands_field_value(
            mini=puzzle.mini_of is not None))
        # !p here creates the new puzzle in the group whose category this channel
        # sits in (cog_before_invoke's tag_group), i.e. alongside this one. In a
        # mini's thread it asks whether a new mini or a puzzle was meant.
        p_line = ("`!p name` add a mini or a puzzle (it asks which)" if puzzle.mini_of is not None
                  else "`!p name` add another puzzle alongside this one")
        embed.add_field(name="Commands", value=f"`!info` re-post this · {p_line}", inline=False)
        # A mini cannot be tagged or made a target (both are refused), so its
        # info leaves the Tagging line and !make_target out.
        is_mini = puzzle.mini_of is not None
        if not is_mini:
            embed.add_field(
                name="Tagging (CODE is in the group's pinned message)",
                value=("`!feeds CODE` feed a meta · `!informs CODE` inform a meta or capstone · "
                       "`!remove_from CODE` leave it"),
                inline=False,
            )
        embed.add_field(name="Puzzle details", value=self._puzzle_commands_field_value(),
                        inline=False)
        organisers = "`!rename_puzzle name` rename this puzzle"
        if not is_mini:
            organisers += " · `!make_target` make it its group's meta, capstone or runaround"
        embed.add_field(name="Organisers", value=organisers, inline=False)

        embed_list = self._build_embed_list(ctx=ctx, embed=embed, puzzle=puzzle, hunt=hunt, guild_data=guild_data)

        if kwargs.get("update",False):
            return await self._refresh_pinned_info(channel, embeds=embed_list)
        else:
            return await channel.send(embeds=embed_list)
    async def send_not_puzzle_channel(self, ctx):
        category = ctx.channel.category if ctx.channel else None
        if category is not None and category.name.endswith(f"-{self.SOLVED_PUZZLES_CATEGORY}"):
            await ctx.send(":x: This puzzle appears to already be solved")
        else:
            await ctx.send(":x: This does not appear to be a puzzle channel")

    def get_solved_puzzle_category(self, hunt_name):
        return f"{hunt_name}-{self.SOLVED_PUZZLES_CATEGORY}"

    @commands.command()
    async def info(self, ctx, **kwargs):
        """*Re-post (or refresh) this channel's pinned info message with links and command tips.*

        Usage: `!info`
        Example: `!info`
        Works in hunt, group, meta and puzzle channels; content adapts to the channel type."""
        update = kwargs.get("update", False)
        ch_type = self.get_channel_type(ctx)
        if ch_type == "Hunt":
            await self.send_initial_hunt_channel_messages(ctx, ctx.channel, update=update)
        elif ch_type in ("Metapuzzle", "Capstone", "Runaround") and self.get_puzzle(ctx) is not None:
            await self.send_initial_metapuzzle_channel_messages(ctx, ctx.channel, update=update)
        elif ch_type in GROUP_TYPES:
            # A plain Group's chat, or a targeted group's kept general chat.
            await self.send_initial_group_channel_messages(ctx, ctx.channel, update=update)
        elif ch_type == "Puzzle":
            await self.send_initial_puzzle_channel_messages(ctx, ctx.channel, update=update)
        else:
            await ctx.send(":x: This does not appear to be a hunt channel")

    async def send_state(self, ctx, channel: discord.TextChannel, puzzle_data: PuzzleData, description=None):
        """Send simple embed showing relevant links"""
        embed = discord.Embed(description=description)
        embed.add_field(name="Hunt URL", value=puzzle_data.url or "?")
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # puzzle channels always resolve their hunt
        spreadsheet_url = puzzle_location(hunt, puzzle_data).url or "?"
        embed.add_field(name="Google Drive", value=spreadsheet_url)
        embed.add_field(name="Status", value=format_status(puzzle_data.status) or "?")
        embed.add_field(name="Type", value=puzzle_data.puzzle_type or "?")
        embed.add_field(name="Priority", value=format_priority(shown_priority(puzzle_data)))
        await ctx.send(embed=embed)
        await self.info(ctx, update=True)

    @commands.hybrid_command(aliases=["rename_meta"], description="Rename this puzzle, its channel and its sheet tab")
    @is_organiser()
    async def rename_puzzle(self, ctx, *, puzzle_name: str):
        """*Rename this puzzle, its channel and its sheet tab.*

        Usage: `!rename_puzzle new name`
        Example: `!rename_puzzle the actual clueless crossword`
        Run in the puzzle's channel (or a mini-puzzle's thread). Organisers/admins only.
        Alias: `!rename_meta`."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            return await self.send_not_puzzle_channel(ctx)
        # The puzzle lock is taken here rather than by @with_puzzle_mutex so a
        # channel-name clash can be asked about OUTSIDE it (as !puzzle does with
        # hunt_create_lock): a 30s prompt must not block every other change to
        # this puzzle. The first pass asks; on Accept a second pass re-reads the
        # puzzle, re-runs the duplicate check and renames with -N.
        puzzle_id = puzzle.id
        lock = _PUZZLE_LOCKS[puzzle_id]
        if lock.locked():
            await ctx.send("⏳ Hold your horses!  Another command is running for this puzzle, I'll get to you in a second.")
        mode = "ask"
        while True:
            clash = None
            async with lock:
                self._refresh_environment(ctx, puzzle_id)
                puzzle = self.get_puzzle(ctx)
                hunt = self.get_hunt(ctx)
                # Both were resolved before the lock; the refresh only re-reads them.
                assert puzzle is not None and hunt is not None
                if PuzzleJsonDb.check_duplicates_in_hunt(puzzle_name, hunt.id, exclude_puzzle_id=puzzle.id):
                    return await ctx.send(
                        f":exclamation: Puzzle **{puzzle_name}** already exists in this hunt, please use a different name")
                # A mini only has to differ from the other minis of its puzzle.
                if puzzle.mini_of and self.service.mini_name_taken(
                        puzzle.mini_of, puzzle_name, exclude_id=puzzle.id):
                    return await ctx.send(f":exclamation: {MINI_REFUSALS['mini_exists']}")
                try:
                    await self.service.rename_puzzle(
                        ctx.guild, hunt, puzzle, puzzle_name, on_channel_clash=mode)
                except ChannelNameClash as exc:
                    clash = exc
                except SheetRefreshError as exc:
                    await self._warn_stale_sheets(ctx, exc)
                    return
            if clash is None:
                break
            if not await self._confirm_channel_suffix(ctx, clash, "renamed"):
                return
            mode = "suffix"
        await ctx.channel.send(":white_check_mark: I've updated the puzzle and channel names")

    @commands.hybrid_command(aliases=["rename_round", "rename_metapuzzle"],
                             description="Rename this group, its category and channel")
    @is_organiser()
    async def rename_group(self, ctx, *, group_name: str):
        """*Rename this group, its Discord category/channel and its general chat.*

        Usage: `!rename_group new name`
        Example: `!rename_group the wonderland`
        Run from the group's target-puzzle channel, or from a regular group's
        channel. Its general chat (`<group>-general`) is renamed too.
        Organisers/admins only. Alias: `!rename_metapuzzle`.
        Does NOT rename the target puzzle."""
        tag_group = self._resolve_group_for_rename(ctx)
        if tag_group is None:
            await ctx.send(
                ":x: Run this from a group's target-puzzle channel, or from a "
                "regular group's channel.")
            return
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # group channels always resolve their hunt
        if TagGroupJsonDb.check_duplicates_in_hunt(
                group_name, hunt, exclude_group_id=tag_group.id):
            await ctx.send(
                f":exclamation: A group called **{group_name}** already exists in "
                f"this hunt, please use a different name")
            return
        await self.service.rename_group(
            ctx.guild, hunt, tag_group, group_name)
        await ctx.channel.send(":white_check_mark: I've renamed the group.")

    @commands.hybrid_command(description="Set or update the puzzle's (or group's) URL on the hunt site")
    @with_puzzle_mutex(wait=True)
    async def link(self, ctx, *, url: str):
        """*Set or update the puzzle's URL (the link to the puzzle on the hunt site).*

        Usage: `!link url`
        Example: `!link https://hunt.example.com/puzzles/crossword`
        Run in the puzzle's channel, or in a group's general chat for the group's own page."""
        puzzle = self.get_puzzle(ctx)
        group = TagGroupJsonDb.get_by_chat_channel(ctx.channel.id) if not puzzle else None
        if group is not None:
            await self._set_group_link(ctx, group, url)
        elif puzzle:
            hunt = self.get_hunt(ctx)
            await self.service.set_puzzle_url(ctx.guild, hunt, puzzle, url)
            await self.send_state(
                ctx, ctx.channel, puzzle, description=":white_check_mark: I've updated:" if url else None
            )
            await after_puzzle_unlock(lambda: self.service.share_url_with_teams(puzzle))
        else:
            await self.send_not_puzzle_channel(ctx)

    async def _set_group_link(self, ctx, group, url):
        """`!link` in a group's general chat. Two groups never share a page, so
        taking one from another group is asked about first."""
        hunt = self.get_hunt(ctx)
        none = discord.AllowedMentions.none()
        name = discord.utils.escape_markdown(group.name)
        url = url.strip().removeprefix("<").removesuffix(">")
        outcome = await self.service.set_group_url(hunt, group.id, url)
        if outcome.error == "page_taken":
            others = [TagGroupJsonDb.get_by_attr(id=i) for i in outcome.group_ids]
            whose = ", ".join(discord.utils.escape_markdown(g.name) for g in others if g is not None)
            view = ConfirmView(ctx.author.id, confirm_label="Move it here")
            view.confirm.style = discord.ButtonStyle.primary      # nothing is deleted
            view.message = await ctx.send(
                f"That page is already linked to {whose}. Move it to {name}?",
                view=view, allowed_mentions=none)
            await view.wait()
            if view.value is not True:
                await ctx.send(":x: Cancelled. No link was changed.")
                return
            outcome = await self.service.set_group_url(
                hunt, group.id, url, clear_ids=outcome.group_ids)
        if outcome.error == "bad_url":
            await ctx.send(":exclamation: That isn't a web address I can use. "
                           "It should start with `https://`.")
            return
        if outcome.error == "round_not_found":      # deleted while this waited
            await self.send_not_puzzle_channel(ctx)
            return
        if outcome.error:
            await ctx.send(":exclamation: The groups' links changed while I was asking. Please try again.")
            return
        await ctx.send(f":white_check_mark: {name}'s page is now <{url}>", allowed_mentions=none)
        await self.service.refresh_group_pins((group.id, *outcome.group_ids))

    @commands.hybrid_command(description="Update puzzle status")
    # Built from STATUSES so a status can never again be offered here but missing
    # from the canonical list, or vice versa ("needs submission" was missing).
    # Choice name is the Title Case label; value is the stored lowercase spelling.
    @app_commands.choices(status=[
        app_commands.Choice(name=format_status(_s), value=_s) for _s in STATUSES
    ])
    @with_puzzle_mutex(wait=True)
    async def status(self, ctx, *, status: str):
        """*Set this puzzle's working status.*

        Usage: `!status value`
        Example: `!status stuck`
        One of: Unstarted, In Progress, Stuck, Needs Extraction, Needs Submission,
        Solved, Backsolved.
        Run in the puzzle's channel."""
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            await self.send_not_puzzle_channel(ctx)
            return
        hunt = self.get_hunt(ctx)
        try:
            await self.service.update_puzzle_field(hunt, puzzle, "status", status)
        except ValueError as exc:
            await ctx.send(f":exclamation: {exc}")
            return
        await self.send_state(ctx, ctx.channel, puzzle, description=":white_check_mark: I've updated:" if status else None)

    @commands.hybrid_command(description="Set this puzzle's type label (e.g. crossword, logic, cryptic)")
    @app_commands.autocomplete(puzzle_type=puzzle_type_autocomplete)
    @with_puzzle_mutex(wait=True)
    async def type(self, ctx, *, puzzle_type: str):
        """*Set this puzzle's type label (freeform, e.g. crossword, logic, cryptic).*

        Usage: `!type puzzle_type`
        Example: `!type crossword`
        Run in the puzzle's channel."""
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            await self.send_not_puzzle_channel(ctx)
            return
        hunt = self.get_hunt(ctx)
        await self.service.update_puzzle_field(hunt, puzzle, "puzzle_type", puzzle_type)
        await self.send_state(ctx, ctx.channel, puzzle, description=":white_check_mark: I've updated:" if puzzle_type else None)

    @commands.hybrid_command(description="Set how much this puzzle's (or group's) answer is needed")
    @app_commands.choices(priority=[
        app_commands.Choice(name="Low", value="low"),
        app_commands.Choice(name="Medium", value="medium"),
        app_commands.Choice(name="High", value="high"),
        app_commands.Choice(name="Very High", value="very high"),
        app_commands.Choice(name="Follow what it feeds", value="follow"),
    ])
    @with_puzzle_mutex(wait=True)
    async def priority(self, ctx, *, priority: str):
        """*Set how much this puzzle's answer is needed.*

        Usage: `!priority value`
        Example: `!priority high`
        One of: low, medium, high, very high. A puzzle is always at least as high as
        what it feeds. `!priority follow` undoes yours, and it follows that again.
        Run in the puzzle's channel, or in a group's general chat for the group."""
        hunt = self.get_hunt(ctx)
        puzzle = self.get_puzzle(ctx)
        group = TagGroupJsonDb.get_by_chat_channel(ctx.channel.id) if puzzle is None else None
        try:
            if group is not None:
                await self._set_group_priority(ctx, hunt, group, priority)
                return
            if puzzle is None:
                await self.send_not_puzzle_channel(ctx)
                return
            await self.service.update_puzzle_field(hunt, puzzle, "priority", priority)
        except PriorityRefused as exc:
            await ctx.send(f":exclamation: {priority_refusal(exc)}",
                           allowed_mentions=discord.AllowedMentions.none())
            return
        await self.send_state(ctx, ctx.channel, puzzle, description=":white_check_mark: I've updated:")

    async def _set_group_priority(self, ctx, hunt, group, priority):
        """`!priority` in a group's general chat. Raises PriorityRefused."""
        async with group_target_lock(group.id) as fresh:
            if fresh is None:       # deleted while this waited
                await self.send_not_puzzle_channel(ctx)
                return
            await self.service.set_group_priority(hunt, fresh, priority)
        shown = hunt_priorities(group.hunt_id).groups.get(group.id)
        now = f" is now **{format_priority(shown.priority)}**" if shown is not None else " is updated"
        await ctx.send(f":white_check_mark: {discord.utils.escape_markdown(group.name)}'s priority{now}.",
                       allowed_mentions=discord.AllowedMentions.none())

    @commands.hybrid_command(aliases=["notes"], description="Show this puzzle's notes, or add a note if you pass text")
    @with_puzzle_mutex(wait=True)
    async def note(self, ctx, *, note: Optional[str]):
        """*Show this puzzle's notes, or add a note if you pass text.*

        Usage: `!note [text]`
        Example: `!note try anagramming the first letters`
        With no text, lists existing notes. Run in the puzzle's channel.
        Alias: `!notes`. Remove a note with `!erase_note`."""
        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            await self.send_not_puzzle_channel(ctx)
            return

        message = "Showing notes left by users!"
        if note:
            hunt = self.get_hunt(ctx)
            # Slash invocations have no ctx.message (so no jump_url); attribute to the
            # author's display name instead, matching the web surface's attribution style.
            attribution = ctx.message.jump_url if ctx.message else ctx.author.display_name
            await self.service.add_note(hunt, puzzle, note, attribution)
            message = (
                f"Added a new note! Use `!erase_note {len(puzzle.notes)}` to remove the note if needed. "
                f"Check `!notes` for the current list of notes."
            )

        if puzzle.notes:
            embeds = build_note_embeds(
                message=message,
                notes = puzzle.notes,
                title="Puzzle Notes",
            )

            # Hybrid-friendly sending:
            # If invoked as slash, defer to avoid "interaction failed" on slow builds.
            if ctx.interaction:
                await ctx.defer()

            for e in embeds:
                await ctx.send(embed=e)

        else:
            embed = discord.Embed(description="No notes left yet, use `!note my note here` to leave a note")
            await ctx.send(embed=embed)

    @commands.hybrid_command(aliases=["delete_note"], description="Remove one of this puzzle's notes by its number")
    @with_puzzle_mutex(wait=True)
    async def erase_note(self, ctx, note_index: int):
        """*Remove one of this puzzle's notes by its number.*

        Usage: `!erase_note note_index`
        Example: `!erase_note 1`
        Get the number from `!notes`. Run in the puzzle's channel. Alias: `!delete_note`."""

        puzzle = self.get_puzzle(ctx)
        if puzzle is None:
            await self.send_not_puzzle_channel(ctx)
            return

        hunt = self.get_hunt(ctx)
        erased = await self.service.erase_note(hunt, puzzle, note_index)
        description = f"Erased note {note_index}" if erased else f"Unable to find note {note_index}"

        embeds = build_note_embeds(
            message=description,
            notes=puzzle.notes,
            title="Puzzle Notes",
        )

        # Hybrid-friendly sending:
        # If invoked as slash, defer to avoid "interaction failed" on slow builds.
        if ctx.interaction:
            await ctx.defer()

        for e in embeds:
            await ctx.send(embed=e)

    @staticmethod
    def _normalize_solution(args):
        # Joins args and strips whitespace; the service normalizes case to uppercase.
        return " ".join(args).strip()

    async def _warn_stale_sheets(self, ctx, exc):
        """Uniform surfacing of a SheetRefreshError from a bang edge: the mutation is
        saved and the affected meta sheet(s) are badged on the dashboard."""
        await ctx.send(f":warning: {exc}")

    def _overview_url(self, ctx=None, hunt: Optional[HuntData] = None, guild_data: Optional[GuildSettings] = None):
        """Overview website URL for a hunt (falls back to the numeric id)."""
        assert hunt is not None  # callers always pass it; default is keyword-style only
        if guild_data is None:
            guild_data = self.get_guild_data(ctx)
        base = urls.dashboard_base(getattr(guild_data, "website_url", ""))
        return f"{base}/hunts/{hunt.uid or hunt.id}"

    async def _present_answer_write(self, ctx, puzzle, *, was_solved: bool, mode: str,
                                    sheet_warning=None, note=None, prev_solution=""):
        """Present an answer write from a bang command. The embed, the channel
        move and the pins are the Notifier's (answer_written, the same as the
        dashboard's); this edge adds only its reply to the invoker, the sheets
        note, before a solved mini's thread is archived.

        `was_solved` is captured before the service call; `puzzle.solved` is
        read after it. `mode` is the write (see Notifier.answer_written)."""
        from bot.core.notifier import answer_transition
        guild = self.get_guild(ctx)
        notifier = self.service.notifier
        await notifier.answer_written(
            guild, self.get_hunt(ctx), puzzle, was_solved=was_solved, mode=mode,
            origin="discord", prev_solution=prev_solution, note=note, send=ctx.send,
            defer_archive=True)
        transition = answer_transition(puzzle, was_solved, mode)
        if sheet_warning:
            await self._warn_stale_sheets(ctx, sheet_warning)
        elif transition == "solved":
            await ctx.send(":white_check_mark: Sheets all tidied away.")
        elif transition in ("reopened", "unsolved"):
            await ctx.send(":white_check_mark: Sheets all restored.")
        await notifier.archive_solved_mini(guild, puzzle)

    async def _partial_impl(self, ctx, *args):
        solution = self._normalize_solution(args)
        if solution == "":
            await ctx.send(":x: Give the partial answer, e.g. `!partial BLUE`")
            return
        puzzle = self.get_puzzle(ctx)
        assert puzzle is not None  # the commands calling this guard non-puzzle channels
        hunt = self.get_hunt(ctx)

        was_solved = puzzle.solved
        sheet_warning = None
        try:
            await self.service.add_partial(self.get_guild(ctx), hunt, puzzle, solution,
                                           by=ctx.author.display_name)
        except SheetRefreshError as exc:
            sheet_warning = exc
        except AnswerTooLong as exc:  # refused before any change
            await ctx.send(f":x: {exc}")
            return

        await self._present_answer_write(ctx, puzzle, was_solved=was_solved, mode="partial",
                                         sheet_warning=sheet_warning)

    @commands.hybrid_command(aliases=["ps"], description="Record one answer of several without marking the puzzle solved")
    @with_puzzle_mutex(wait=False)
    async def partial(self, ctx, *, answer: str = ""):
        """*Record one answer of several without marking the puzzle solved.*

        Usage: `!partial answer`
        Example: `!partial BLUE`
        Repeated use appends, joining answers with a slash. If `!answers N` set
        a count and this answer meets it, the puzzle solves. Run in an unsolved
        puzzle channel. Alias: `!ps`. Take one back with `!remove_answer`; clear
        them all with `!unsolve`."""

        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        elif puzzle.solved:
            await ctx.send(":x: This puzzle appears to already be solved")
            return

        await self._partial_impl(ctx, *answer.split())


    async def _solve_impl(self, ctx, *args, backsolved: bool = False):
        """The shared body of !solve and !backsolve: `backsolved` is passed to
        the one service solve and changes nothing else here."""
        solution = self._normalize_solution(args)
        puzzle = self.get_puzzle(ctx)
        assert puzzle is not None  # the commands calling this guard non-puzzle channels
        hunt = self.get_hunt(ctx)
        expected_before = puzzle.expected_answers
        declared_before = is_declared(puzzle)

        sheet_warning = None
        try:
            applied = await self.service.solve(self.get_guild(ctx), hunt, puzzle, solution,
                                               solved_by=ctx.author.display_name,
                                               backsolved=backsolved, solver_id=ctx.author.id)
        except SheetRefreshError as exc:
            # The solve is fully applied; one or more meta sheets are stale (and
            # badged on the dashboard). Tell the channel rather than tracebacking.
            applied = True
            sheet_warning = exc
        except AnswerCountShort as short:
            await self._solve_cut_short(ctx, puzzle, hunt, solution, short, backsolved=backsolved)
            return
        except AnswerTooLong as exc:  # refused before any change
            await ctx.send(f":x: {exc}")
            return
        if not applied:
            await ctx.send(":x: Nice try, but you need to give a solution!")
            return

        # A guessed count the solve lowered to the answers actually recorded.
        from bot.core.notifier import count_lowered_note
        await self._present_answer_write(
            ctx, puzzle, was_solved=False, mode="full", sheet_warning=sheet_warning,
            note=count_lowered_note(puzzle, expected_before, declared_before))

    async def _solve_cut_short(self, ctx, puzzle, hunt, solution, short, *, parent=None,
                               backsolved: bool = False):
        """!solve would leave fewer answers than the declared count: ask whether
        to solve anyway (the count drops to the answers in), just add the
        answer, or cancel. Nothing is written until a choice is made.

        The prompt runs after the command's puzzle lock is released (L1); the
        chosen write takes it again and goes ahead only if the puzzle's answers
        are still what the prompt described."""
        shown = self._answers_state(puzzle)
        puzzle_id = puzzle.id

        async def prompt_then_write():
            have_txt = f"{short.have} answer" if short.have == 1 else f"{short.have} answers"
            view = ChoiceView(ctx.author.id, [
                ("solve", f"Solve with {have_txt}", discord.ButtonStyle.success),
                ("add", "Just add the answer", discord.ButtonStyle.primary),
                ("cancel", "Cancel", discord.ButtonStyle.secondary),
            ])
            view.message = await ctx.send(
                f"This puzzle is expecting {short.expected} answers and this would only be "
                f"the {ordinal(short.have)}.",
                view=view,
            )
            await view.wait()
            if view.value not in ("solve", "add"):
                await ctx.send(":x: Cancelled — nothing recorded.")
                return
            async with self._relock_puzzle(ctx, puzzle_id) as fresh:
                if fresh is None:
                    await ctx.send(":x: This puzzle no longer exists — nothing recorded.")
                    return
                if self._answers_state(fresh) != shown:
                    await ctx.send(":x: This puzzle's answers changed while you were choosing "
                                   "— nothing recorded. Run `!solve` again.")
                    return
                await self._write_cut_short(ctx, hunt, fresh, solution, view.value,
                                            backsolved=backsolved)
                if parent is not None:
                    # A mini's solve: the mini list is on the PARENT's pin, and
                    # the relock pointed the command's environment at the mini.
                    self._refresh_environment(ctx, parent.id)
                    await self.info(ctx, update=True)

        await after_puzzle_unlock(prompt_then_write)

    async def _write_cut_short(self, ctx, hunt, puzzle, solution, choice, *, backsolved: bool = False):
        """The write the !solve cut-short prompt chose, under the puzzle lock.
        `backsolved` (the prompt came from !backsolve) applies to "solve" only:
        just adding the answer solves nothing."""
        if choice == "solve":
            sheet_warning = None
            try:
                await self.service.solve(self.get_guild(ctx), hunt, puzzle, solution,
                                         solved_by=ctx.author.display_name, allow_short=True,
                                         backsolved=backsolved, solver_id=ctx.author.id)
            except SheetRefreshError as exc:
                sheet_warning = exc
            await self._present_answer_write(ctx, puzzle, was_solved=False, mode="full",
                                             sheet_warning=sheet_warning)
        else:
            was_solved = puzzle.solved
            sheet_warning = None
            try:
                await self.service.add_solution(self.get_guild(ctx), hunt, puzzle, solution,
                                                by=ctx.author.display_name)
            except SheetRefreshError as exc:
                sheet_warning = exc
            await self._present_answer_write(ctx, puzzle, was_solved=was_solved, mode="add",
                                             sheet_warning=sheet_warning)

    @commands.hybrid_command(aliases=["s"], description="Mark this puzzle solved, record the answer and move it to solved")
    @with_puzzle_mutex(wait=False)
    async def solve(self, ctx, *, solution: str = ""):
        """*Mark this puzzle fully solved, record the answer and move it to the solved section.*

        Usage: `!solve answer`
        Example: `!solve BLUE WHALE`
        Run in an unsolved puzzle channel. Alias: `!s`. If `!answers N` set a
        count this would fall short of, you're asked to solve anyway, just add
        the answer, or cancel. Fix a typo with `!change_solution`; undo with
        `!unsolve`."""

        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        elif puzzle.solved:
            await ctx.send(":x: This puzzle appears to already be solved")
            return
        await self._solve_impl(ctx, *solution.split())

    @commands.hybrid_command(aliases=["bs"], description="Mark this puzzle solved by backsolving: the same as solve, recorded as backsolved")
    @with_puzzle_mutex(wait=False)
    async def backsolve(self, ctx, *, solution: str = ""):
        """*Mark this puzzle solved by backsolving: the same as `!solve`, recorded as backsolved.*

        Usage: `!backsolve answer`
        Example: `!backsolve BLUE WHALE`
        Run in an unsolved puzzle channel. Alias: `!bs`. Everything `!solve`
        does happens here too (the answer, the count prompt, the sheet, the
        channel move); only the status (Backsolved) and the message differ.
        Fix a typo with `!change_solution`; undo with `!unsolve`."""

        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        elif puzzle.solved:
            await ctx.send(":x: This puzzle appears to already be solved")
            return
        await self._solve_impl(ctx, *solution.split(), backsolved=True)


    async def _change_or_add_solution_impl(self, ctx, answer, *, mode):
        """Shared tail for !change_solution and !add_answer: not-a-puzzle guard,
        the change rule (no answers and unsolved: _solve_impl; one answer:
        replace it; several: refuse), normalize, empty-solution
        guard, service call, SheetRefreshError capture, then presentation by
        where the write left the puzzle (_present_answer_write). `mode` is
        "change" or "add" (#80: these had drifted into two ~30-line
        near-copies). !add_answer on an unsolved puzzle adds the answer, which
        solves it once the answers meet the count (a fresh puzzle's is 1)."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        elif mode == "change" and answer_count(puzzle) == 0 and not puzzle.solved:
            # Nothing to replace yet: a change on a fresh puzzle is a solve.
            await self._solve_impl(ctx, *answer.split())
            return
        elif mode == "change" and answer_count(puzzle) > 1:
            # A change only ever replaces, and only a one-answer puzzle's answer
            # (solved or not); with several it would add one instead.
            await ctx.send(f":x: This puzzle has {answer_count(puzzle)} answers — take one back "
                           "with `!remove_answer` and add the right one with `!add_answer`, "
                           "or edit it on the dashboard.")
            return

        solution = self._normalize_solution(answer.split())

        hunt = self.get_hunt(ctx)

        if solution == "":
            await ctx.send(":x: Nice try, but you need to give a solution!")
            return

        was_solved = puzzle.solved
        sheet_warning = None
        try:
            if mode == "change":
                await self.service.change_solution(self.get_guild(ctx), hunt, puzzle, solution,
                                                   by=ctx.author.display_name)
            else:
                await self.service.add_solution(self.get_guild(ctx), hunt, puzzle, solution,
                                                by=ctx.author.display_name)
        except SheetRefreshError as exc:
            sheet_warning = exc
        except AnswerTooLong as exc:  # refused before any change
            await ctx.send(f":x: {exc}")
            return

        await self._present_answer_write(ctx, puzzle, was_solved=was_solved, mode=mode,
                                         sheet_warning=sheet_warning)

    @commands.hybrid_command(aliases=["update_solution","update_answer"], description="Replace this puzzle's recorded solution (e.g. fix a typo)")
    @with_puzzle_mutex(wait=False)
    async def change_solution(self, ctx, *, answer: str = ""):
        """*Replace this puzzle's recorded solution (e.g. to fix a typo).*

        Usage: `!change_solution answer`
        Example: `!change_solution BLUE WHALE`
        Only ever replaces: for a puzzle with one answer, solved or not (a `/`
        is part of the answer). With several answers, take one back with
        `!remove_answer` and add the right one with `!add_answer`. On a puzzle
        with no answers yet it solves it. Run in the puzzle's channel.
        Aliases: `!update_solution`, `!update_answer`."""
        await self._change_or_add_solution_impl(ctx, answer, mode="change")

    @commands.hybrid_command(aliases=["add_solution", "add_to_solution"], description="Add another answer to this puzzle")
    @with_puzzle_mutex(wait=False)
    async def add_answer(self, ctx, *, answer: str = ""):
        """*Add another answer to this puzzle (e.g. a second valid answer).*

        Usage: `!add_answer answer`
        Example: `!add_answer GREY WHALE`
        On a solved puzzle the answer count grows with it. On an unsolved one it
        solves the puzzle once the answers meet the count (a fresh puzzle
        expects one). Run in the puzzle's channel.
        Aliases: `!add_solution`, `!add_to_solution`."""
        await self._change_or_add_solution_impl(ctx, answer, mode="add")

    @commands.hybrid_command(aliases=["expected_answers"], description="Say how many answers this puzzle has (N, or N? for a guess)")
    @with_puzzle_mutex(wait=False)
    async def answers(self, ctx, *, count: str = ""):
        """*Say how many answers this puzzle has.*

        Usage: `!answers N` (or `!answers N?` for a guess), N from 1 to 50
        Example: `!answers 3`
        Meeting the count solves the puzzle; raising it above the answers on a
        solved puzzle reopens it, answers kept. Run in the puzzle's channel.
        Alias: `!expected_answers`."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        try:
            n, confirmed = parse_expected(count)
        except ValueError:
            await ctx.send(":x: Usage: `!answers N` (or `!answers N?` for a guess), "
                           "where N is a whole number from 1 to 50.")
            return

        hunt = self.get_hunt(ctx)
        was_solved = puzzle.solved
        sheet_warning = None
        try:
            await self.service.set_expected_answers(self.get_guild(ctx), hunt, puzzle, n,
                                                    confirmed=confirmed,
                                                    by=ctx.author.display_name)
        except SheetRefreshError as exc:
            sheet_warning = exc
        except ValueError as exc:
            # Refused before any write (a mini puzzle has one answer).
            await ctx.send(f":x: {exc}.")
            return
        await self._present_answer_write(ctx, puzzle, was_solved=was_solved, mode="answers",
                                         sheet_warning=sheet_warning)

    @commands.hybrid_command(description="Say how many answers feed this metapuzzle (N, N? for a guess, or clear)")
    @with_puzzle_mutex(wait=False)
    async def feeders(self, ctx, *, count: str = ""):
        """*Report, set or clear how many answers feed this metapuzzle.*

        Usage: `!feeders` to report, `!feeders N` (or `N?` for a guess), `!feeders clear`; N from 1 to 50
        Example: `!feeders 6`
        Shows the answers placed, how many more are on the way and how many are still needed.
        Run in a metapuzzle's own channel. In a mini's thread, when its puzzle has given
        answers, it is that mini's given-answer count instead (N from 1 to 200)."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        hunt = self.get_hunt(ctx)
        if puzzle.mini_of:
            parent = PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)
            if parent is not None and parent.given_answers:
                await self._feeders_given(ctx, hunt, puzzle, parent, count.strip())
                return
        group, kind = self.service.target_group_kind(hunt, puzzle)
        if group is None or not matching.takes_feeding_answers(kind):
            await ctx.send(self._feeders_refusal(kind))
            return
        text = count.strip()
        if not text:
            c = self.service.feeding_counts(hunt, group)
            expected = matching.format_expected(c.expected, c.confirmed) or "an unknown number"
            if c.need is None:
                need = "set a count with !feeders N"
            elif c.need < 0:
                need = f"{-c.need} over"
            else:
                need = f"{c.need} still needed"
            answers = "answer" if c.assigned == 1 else "answers"
            await ctx.send(f"{group.name}: {c.assigned} {answers} placed, {c.pending} more "
                           f"on the way, expecting {expected} \u2014 {need}.")
            return
        if text.lower() == "clear":
            try:
                await self.service.set_expected_feeding_answers(
                    hunt, group, None, confirmed=True, by=ctx.author.display_name)
            except ValueError as exc:
                await ctx.send(self._feeders_refusal(str(exc), hunt, group))
                return
            # A group with minis does not go back to unknown: say what it reads now.
            c = self.service.feeding_counts(hunt, group)
            if c.expected is not None:
                await ctx.send(
                    f":white_check_mark: {group.name}'s expected count is cleared. "
                    f"It now follows its minis: "
                    f"{matching.format_expected(c.expected, c.confirmed)}.")
                return
            await ctx.send(f":white_check_mark: {group.name}'s expected count is cleared.")
            return
        try:
            n, confirmed = parse_expected(text)
        except ValueError:
            await ctx.send(":x: Usage: `!feeders N` (or `N?` for a guess, or `clear`), "
                           "N from 1 to 50.")
            return
        try:
            await self.service.set_expected_feeding_answers(
                hunt, group, n, confirmed=confirmed, by=ctx.author.display_name)
        except ValueError as exc:
            await ctx.send(self._feeders_refusal(str(exc), hunt, group))
            return
        await ctx.send(f":white_check_mark: {group.name} now expects "
                       f"{matching.format_expected(n, confirmed)} feeding answers.")

    async def _feeders_given(self, ctx, hunt, mini, parent, text):
        """`!feeders` in a mini's thread: the given answers placed on this mini and
        how many it expects. Runs under the mini's lock, already held."""
        usage = (":x: Give a number from 1 to 200, optionally with a ? for a guess, "
                 "or clear.")
        if not text:
            c = self._given_count_of(hunt, parent, mini.id)
            if c is None:
                await ctx.send(f":x: {mini.name} isn't a mini of its puzzle any more.")
                return
            noun = "given answer" if c.assigned == 1 else "given answers"
            head = f"{mini.name}: {c.assigned} {noun} placed"
            if c.expected is None:
                await ctx.send(f"{head}, no expected count set.")
                return
            expected = matching.format_expected(c.expected, c.confirmed)
            if c.need is None or c.need > 0:
                need = f"{c.need} still needed"
            elif c.need == 0:
                need = "all placed"
            else:
                need = f"{-c.need} over"
            await ctx.send(f"{head}, expecting {expected} \u2014 {need}.")
            return
        if text.lower() == "clear":
            count, confirmed = None, True
        else:
            raw = text[:-1].strip() if text.endswith("?") else text
            if not (raw.isascii() and raw.isdigit()) or not 1 <= int(raw) <= 200:
                await ctx.send(usage)
                return
            count, confirmed = int(raw), not text.endswith("?")
        try:
            await self.service.set_given_expected(hunt, mini, count, confirmed=confirmed)
        except ValueError as exc:
            if str(exc) == "bad count":
                await ctx.send(usage)
            elif str(exc) == "not a mini":
                await ctx.send(":x: That mini is no longer there. Nothing changed.")
            else:
                await ctx.send(f":x: {mini.name}'s puzzle has no given answers. Nothing changed.")
            return
        if count is None:
            await ctx.send(f":white_check_mark: {mini.name}'s expected count is cleared.")
        else:
            await ctx.send(f":white_check_mark: {mini.name} now expects "
                           f"{matching.format_expected(count, confirmed)} given answers.")

    def _feeders_refusal(self, kind, hunt=None, group=None):
        """The one-line refusal for `!feeders`: a target that takes no count, or
        (``below_minis``) a count under the answers the group's minis give."""
        if kind == "below_minis":
            return ":x: " + below_minis_message(self.service.group_mini_total(hunt, group))
        return {
            "capstone": ":x: Capstones don't accept feeder counts.",
            "runaround": ":x: Runarounds don't accept feeder counts.",
        }.get(kind or "", ":x: `!feeders` runs in a metapuzzle's own channel.")

    def _list_answers(self, puzzle):
        rows = sorted(puzzle.answers or [], key=lambda r: r.position)
        if not rows:
            return "This puzzle has no answers recorded."
        def line(i, r):
            groups = []
            for gid in effective_placements(r, self.service._eligible(puzzle)):
                g = TagGroupJsonDb.get_by_attr(id=gid)
                if g is not None:
                    groups.append(g.name)
            return f"{i}. `{r.answer}`" + (f" → {', '.join(groups)}" if groups else "")

        listed = "\n".join(line(i, r) for i, r in enumerate(rows, start=1))
        return f"The answers are:\n{listed}"

    @commands.hybrid_command(description="Take back one answer (a partial unsolve); the count stays")
    @with_puzzle_mutex(wait=False)
    async def remove_answer(self, ctx, *, ref: str = ""):
        """*Partial unsolve: take back one answer; the count stays, so a solved puzzle reopens.*

        Usage: `!remove_answer answer` or `!remove_answer position`
        Example: `!remove_answer GREY WHALE` or `!remove_answer 2`
        Removing the last answer is allowed. `!unsolve` stays the way to clear
        every answer and reset the count. Run in the puzzle's channel."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        if not ref.strip():
            await ctx.send(":x: Usage: `!remove_answer answer` or `!remove_answer position`")
            return
        try:
            target = find_answer(puzzle, ref)
        except ValueError:
            await ctx.send(f":x: `{ref.strip().upper()}` matches more than one answer — "
                           f"give its position instead.\n{self._list_answers(puzzle)}")
            return
        except LookupError:
            await ctx.send(f":x: No answer matches `{ref.strip().upper()}`.\n"
                           f"{self._list_answers(puzzle)}")
            return

        if would_reopen_on_remove(puzzle):
            # Ask after the lock is released (L1), then take it again and go
            # ahead only if the answers are still the ones the prompt named.
            shown = self._answers_state(puzzle)
            have = answer_count(puzzle) - 1
            puzzle_id = puzzle.id

            async def confirm_then_remove():
                view = ConfirmView(ctx.author.id, confirm_label="Take back and reopen")
                view.message = await ctx.send(
                    f"Taking back `{target.answer}` leaves {have} of {puzzle.expected_answers} "
                    "answers, so this puzzle reopens: its channel and sheet go back to unsolved.",
                    view=view)
                await view.wait()
                if view.value is not True:
                    await ctx.send(":x: Cancelled — nothing changed.")
                    return
                async with self._relock_puzzle(ctx, puzzle_id) as fresh:
                    if fresh is None:
                        await ctx.send(":x: This puzzle no longer exists — nothing changed.")
                        return
                    try:
                        fresh_target = find_answer(fresh, ref)
                    except (LookupError, ValueError):   # no match / now ambiguous
                        fresh_target = None
                    if self._answers_state(fresh) != shown or fresh_target is None:
                        await ctx.send(":x: This puzzle's answers changed while you were "
                                       "confirming — nothing changed. Run `!remove_answer` "
                                       "again.")
                        return
                    await self._remove_answer_now(ctx, fresh, fresh_target)

            await after_puzzle_unlock(confirm_then_remove)
            return

        await self._remove_answer_now(ctx, puzzle, target)

    async def _remove_answer_now(self, ctx, puzzle, target):
        """!remove_answer's write and presentation, under the puzzle lock."""
        hunt = self.get_hunt(ctx)
        was_solved = puzzle.solved
        sheet_warning = None
        try:
            await self.service.remove_answer(self.get_guild(ctx), hunt, puzzle, target.id)
        except SheetRefreshError as exc:
            sheet_warning = exc
        await self._present_answer_write(ctx, puzzle, was_solved=was_solved, mode="removed",
                                         sheet_warning=sheet_warning)

    # --- Given answers: a pasted list a puzzle hands out, never its own answers.

    _GIVEN_ON_MINI = (":x: Given answers go on the main puzzle, not a mini. "
                      "Run this in the puzzle's channel.")

    _GIVEN_GONE = ":x: That mini or given answer is no longer there. Nothing changed."

    def _given_split(self, ctx, puzzle, meta_code, answer):
        """`!feeds`-style words read as "a mini, then a given answer": a
        MiniAndGiven, or None (the command's ordinary path). Only a puzzle that
        is not a mini, holds given answers and has minis tries it. A slash
        invocation's fields are already separate, so only the one split is tried."""
        if puzzle.mini_of or not puzzle.given_answers:
            return None
        minis = self.service.get_minis(puzzle.id)
        if not minis:
            return None
        words = ([meta_code, answer] if ctx.interaction is not None
                 else [meta_code, *answer.split()])
        try:
            return split_mini_and_given(words, minis, puzzle)
        except DuplicateGiven as dup:
            # Handed on as the split: _place_given_cmd / _unplace_given_cmd say
            # so (_given_twice) and write nothing. Never the group path.
            return dup

    async def _given_twice(self, ctx, split) -> bool:
        """True, after saying so, when *split* is a DuplicateGiven: the answer is
        on the list more than once and Discord names a given answer by its text."""
        if not isinstance(split, DuplicateGiven):
            return False
        await ctx.send(
            f":x: **{discord.utils.escape_markdown(split.text)}** is on the given list more "
            "than once, so I can't tell which you mean. Nothing changed. Place it from the "
            "dashboard (**Sort onto minis**), or take the extra one off the list with "
            "`!remove_given` and its number from `!given`.")
        return True

    async def _given_under_lock(self, ctx, parent_id, answer_id, act, mini_id=None):
        """Run a given-answer write under the parent's lock and every mini's (one
        acquisition), on objects re-read under it: the parent, the mini by id,
        the given answer by id. If any has gone, say so and write nothing.
        *act(fresh_parent, mini_or_None, answer)* does the write."""
        async with self._relock_puzzle(ctx, parent_id, with_minis=True) as fresh:
            mini = None
            answer = None
            if fresh is not None:
                answer = next((a for a in fresh.given_answers or []
                               if a.id == answer_id), None)
                if mini_id is not None:
                    mini = next((m for m in self.service.get_minis(fresh.id)
                                 if m.id == mini_id), None)
            if fresh is None or answer is None or (mini_id is not None and mini is None):
                await ctx.send(self._GIVEN_GONE)
                return
            await act(fresh, mini, answer)

    def _given_count_of(self, hunt, parent, mini_id):
        for mini, count in self.service.given_counts(hunt, parent):
            if mini.id == mini_id:
                return count
        return None

    async def _place_given_cmd(self, ctx, puzzle, split, *, only):
        if await self._given_twice(ctx, split):
            return

        async def act(fresh, mini, answer):
            hunt = self.get_hunt(ctx)
            before = self._given_count_of(hunt, fresh, mini.id)
            try:
                changed = await self.service.place_given_answer(
                    hunt, fresh, mini, answer.id, only=only)
            except GivenOnMini:
                await ctx.send(self._GIVEN_ON_MINI)
                return
            except (LookupError, ValueError):
                await ctx.send(self._GIVEN_GONE)
                return
            tail = " only" if only else ""
            if not changed:
                await ctx.send(f":information_source: `{answer.answer}` is already on "
                               f"{mini.name}{tail}.")
                return
            line = f":white_check_mark: `{answer.answer}` is now on {mini.name}{tail}."
            after = self._given_count_of(hunt, fresh, mini.id)
            if before is not None and after is not None and matching.is_overfill(before, after):
                line += (f"\n\u26a0 {mini.name} now has {after.assigned} "
                         f"of an expected {after.expected}.")
            await ctx.send(line)

        await after_puzzle_unlock(lambda: self._given_under_lock(
            ctx, puzzle.id, split.answer.id, act, mini_id=split.mini.id))

    async def _unplace_given_cmd(self, ctx, puzzle, split):
        if await self._given_twice(ctx, split):
            return

        async def act(fresh, mini, answer):
            try:
                await self.service.unplace_given_answer(
                    self.get_hunt(ctx), fresh, mini, answer.id)
            except GivenOnMini:
                await ctx.send(self._GIVEN_ON_MINI)
                return
            except ValueError as exc:
                if str(exc) == "not placed":
                    await ctx.send(f":x: `{answer.answer}` isn't on {mini.name}.")
                else:
                    await ctx.send(self._GIVEN_GONE)
                return
            except LookupError:
                await ctx.send(self._GIVEN_GONE)
                return
            await ctx.send(f":white_check_mark: `{answer.answer}` is off {mini.name}.")

        await after_puzzle_unlock(lambda: self._given_under_lock(
            ctx, puzzle.id, split.answer.id, act, mini_id=split.mini.id))

    @staticmethod
    def _given_rows(puzzle):
        return sorted(puzzle.given_answers or [], key=lambda r: r.position)

    @classmethod
    def _given_list_messages(cls, puzzle, placed=None, mini_names=None):
        """!given's listing, split into messages under Discord's 2000 limit.
        *placed*: {answer id: mini ids, in mini-number order}; *mini_names*:
        {mini id: name}."""
        rows = cls._given_rows(puzzle)
        if not rows:
            return ["No given answers. Add them with `!add_given`."]
        lines = [f"Given answers ({len(rows)}):"]
        for i, r in enumerate(rows, start=1):
            line = f"{i}. `{r.answer}`"
            if r.feeds_nothing:
                line += " (feeds nothing)"
            else:
                known = mini_names or {}
                names = [known[m] for m in (placed or {}).get(r.id) or [] if m in known]
                if names:
                    line += " \u2192 " + ", ".join(names)
            lines.append(line)
        messages, current = [], ""
        for line in lines:
            if current and len(current) + 1 + len(line) > 1900:
                messages.append(current)
                current = line
            else:
                current = f"{current}\n{line}" if current else line
        messages.append(current)
        return messages

    async def _send_given_list(self, ctx, puzzle):
        placed = mini_names = None
        if not puzzle.mini_of and puzzle.given_answers:
            minis = list(self.service.get_minis(puzzle.id))
            if minis:
                placed = self.service.given_placed_on(puzzle)
                mini_names = {m.id: m.name for m in minis}
        for message in self._given_list_messages(puzzle, placed, mini_names):
            await ctx.send(message)

    async def _given_target(self, ctx, puzzle, ref):
        """The given answer *ref* names, or None after saying why not."""
        try:
            return find_given(puzzle, ref)
        except ValueError:
            await ctx.send(f":x: `{ref.strip().upper()}` matches more than one given "
                           "answer \u2014 give its position instead.")
        except LookupError:
            await ctx.send(f":x: No given answer matches `{ref.strip().upper()}`.")
        await self._send_given_list(ctx, puzzle)
        return None

    async def _add_given_now(self, ctx, puzzle, items):
        """!add_given's write, under the puzzle lock."""
        try:
            await self.service.add_given_answers(
                self.get_hunt(ctx), puzzle, items, by=ctx.author.display_name)
        except GivenOnMini:
            await ctx.send(self._GIVEN_ON_MINI)
            return
        noun = "answer" if len(items) == 1 else "answers"
        await ctx.send(f"Added {len(items)} given {noun}.")

    @commands.hybrid_command(description="Add given answers: a list the puzzle hands out")
    @with_puzzle_mutex(wait=False)
    async def add_given(self, ctx, *, text: str = ""):
        """*Add given answers: a list the puzzle hands out (not its own answers).*

        Usage: `!add_given` then the answers, one per line or separated by commas
        Example: `!add_given ARIEL, BAKER, CHARLIE`
        Asks first if any are already on the list or repeated. Run in the
        puzzle's channel, not a mini's."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        if puzzle.mini_of:
            await ctx.send(self._GIVEN_ON_MINI)
            return
        if not text.strip():
            await ctx.send(":x: Usage: `!add_given` then the answers, one per line "
                           "or separated by commas.")
            return
        try:
            parsed = parse_given(text)
        except GivenTooLong as exc:
            await ctx.send(f":x: `{exc.item[:20]}\u2026` is longer "
                           "than 250 characters. Nothing added.")
            return
        except TooManyGiven as exc:
            await ctx.send(f":x: That is {exc.count} answers; the most in one go is "
                           f"{MAX_GIVEN_PER_PASTE}. Nothing added.")
            return
        if not parsed:
            await ctx.send(":x: Usage: `!add_given` then the answers, one per line "
                           "or separated by commas.")
            return

        repeats = duplicates([a.answer for a in puzzle.given_answers or []], parsed)
        if not repeats:
            await self._add_given_now(ctx, puzzle, parsed)
            return

        puzzle_id = puzzle.id
        shown = ", ".join(f"`{r}`" for r in repeats)
        if len(shown) > 1500:
            shown = shown[:1500].rsplit(", ", 1)[0] + ", \u2026"

        async def ask_then_add():
            view = ChoiceView(ctx.author.id, [
                ("all", "Add all", discord.ButtonStyle.primary),
                ("skip", "Add without duplicates", discord.ButtonStyle.success),
                ("cancel", "Cancel", discord.ButtonStyle.secondary),
            ])
            view.message = await ctx.send(
                f"These are already on the list or repeated: {shown}. Are you sure?",
                view=view)
            await view.wait()
            if view.value not in ("all", "skip"):
                await ctx.send("Nothing added.")
                return
            async with self._relock_puzzle(ctx, puzzle_id) as fresh:
                if fresh is None:
                    await ctx.send(":x: This puzzle no longer exists \u2014 nothing added.")
                    return
                if fresh.mini_of:
                    await ctx.send(self._GIVEN_ON_MINI)
                    return
                items = parsed if view.value == "all" else without_duplicates(
                    [a.answer for a in fresh.given_answers or []], parsed)
                if not items:
                    await ctx.send("Nothing added: every one is already on the list.")
                    return
                await self._add_given_now(ctx, fresh, items)

        await after_puzzle_unlock(ask_then_add)

    @commands.hybrid_command(description="Change one given answer")
    @with_puzzle_mutex(wait=False)
    async def edit_given(self, ctx, *, text: str = ""):
        """*Change one given answer.*

        Usage: `!edit_given answer = new answer` (or a position in place of the answer)
        Example: `!edit_given ARIEL = ARIEL B` or `!edit_given 3 = ARIEL B`
        Asks first if the new text is already on the list. Run in the puzzle's
        channel, not a mini's."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        if puzzle.mini_of:
            await ctx.send(self._GIVEN_ON_MINI)
            return
        usage = (":x: Usage: `!edit_given answer = new answer` "
                 "(or a position in place of the answer).")
        ref, sep, new_text = text.partition("=")
        if not sep or not ref.strip() or not new_text.strip():
            await ctx.send(usage)
            return
        try:
            new = normalize_answer(new_text)
        except AnswerTooLong:
            await ctx.send(f":x: `{new_text.strip().upper()[:20]}\u2026` is longer than "
                           "250 characters. Nothing changed.")
            return
        target = await self._given_target(ctx, puzzle, ref)
        if target is None:
            return
        others = [a.answer for a in puzzle.given_answers or [] if a.id != target.id]
        if not duplicates(others, [new]):
            await self._edit_given_now(ctx, puzzle, target, new)
            return

        puzzle_id = puzzle.id

        async def ask_then_change():
            view = ChoiceView(ctx.author.id, [
                ("all", "Change", discord.ButtonStyle.primary),
                ("cancel", "Cancel", discord.ButtonStyle.secondary),
            ])
            view.message = await ctx.send(
                f"`{new}` is already on the list. Are you sure?", view=view)
            await view.wait()
            if view.value != "all":
                await ctx.send("Nothing changed.")
                return
            async with self._relock_puzzle(ctx, puzzle_id) as fresh:
                if fresh is None:
                    await ctx.send(":x: This puzzle no longer exists \u2014 nothing changed.")
                    return
                if fresh.mini_of:
                    await ctx.send(self._GIVEN_ON_MINI)
                    return
                still = next((a for a in fresh.given_answers or []
                              if a.id == target.id and a.answer == target.answer), None)
                if still is None:
                    await ctx.send(":x: The given answers changed while you were "
                                   "confirming \u2014 nothing changed. Run `!edit_given` again.")
                    return
                await self._edit_given_now(ctx, fresh, still, new)

        await after_puzzle_unlock(ask_then_change)

    async def _edit_given_now(self, ctx, puzzle, target, new):
        """!edit_given's write, under the puzzle lock."""
        try:
            await self.service.edit_given_answer(self.get_hunt(ctx), puzzle, target.id, new)
        except GivenOnMini:
            await ctx.send(self._GIVEN_ON_MINI)
            return
        await ctx.send(f"Changed given answer `{target.answer}` to `{new}`.")

    @commands.hybrid_command(description="Remove one given answer")
    @with_puzzle_mutex(wait=False)
    async def remove_given(self, ctx, *, ref: str = ""):
        """*Remove one given answer.*

        Usage: `!remove_given answer` or `!remove_given position`
        Example: `!remove_given ARIEL` or `!remove_given 2`
        Run in the puzzle's channel, not a mini's."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        if puzzle.mini_of:
            await ctx.send(self._GIVEN_ON_MINI)
            return
        if not ref.strip():
            await ctx.send(":x: Usage: `!remove_given answer` or `!remove_given position`")
            return
        target = await self._given_target(ctx, puzzle, ref)
        if target is None:
            return
        try:
            removed = await self.service.remove_given_answer(
                self.get_hunt(ctx), puzzle, target.id)
        except GivenOnMini:
            await ctx.send(self._GIVEN_ON_MINI)
            return
        await ctx.send(f"Removed given answer `{removed}`.")

    @commands.hybrid_command(aliases=["givens"], description="List this puzzle's given answers")
    @with_puzzle_mutex(wait=False)
    async def given(self, ctx):
        """*List this puzzle's given answers.*

        Usage: `!given`
        Example: `!given`
        Add them with `!add_given`; place one on a mini with `!feeds mini answer`.
        Run in the puzzle's channel, not a mini's.
        Alias: `!givens`."""
        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        if puzzle.mini_of:
            await ctx.send(self._GIVEN_ON_MINI)
            return
        await self._send_given_list(ctx, puzzle)

    @commands.hybrid_command(name="mark_as_complete", aliases=["mark_as_solved","complete"], description="Mark this puzzle solved with a tick when there's no text answer")
    @with_puzzle_mutex(wait=False)
    async def mark_as_complete(self, ctx):
        """*Mark this puzzle solved with a tick (✅) when there's no text answer to record.*

        Usage: `!mark_as_complete`
        Example: `!mark_as_complete`
        Run in an unsolved puzzle channel. Aliases: `!mark_as_solved`, `!complete`."""

        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        elif puzzle.solved:
            await ctx.send(":x: This puzzle appears to already be solved")
            return
        await self._solve_impl(ctx, "✅")

    @commands.hybrid_command(aliases=["u"], description="Undo a solve: clear the solution and move back to unsolved")
    @with_puzzle_mutex(wait=False)
    async def unsolve(self, ctx):
        """*Undo a solve: clear the solution and move the channel back to unsolved.*

        Usage: `!unsolve`
        Example: `!unsolve`
        Run in a solved puzzle's channel. Also clears partial solutions. Alias: `!u`."""

        puzzle = self.get_puzzle(ctx)
        if not puzzle:
            await self.send_not_puzzle_channel(ctx)
            return
        elif not puzzle.solved and not puzzle.solution:
            await ctx.send(":x: This puzzle appears to not be solved")
            return

        hunt = self.get_hunt(ctx)
        prev_solution = puzzle.solution or ""
        was_solved = puzzle.solved

        sheet_warning = None
        try:
            await self.service.unsolve(self.get_guild(ctx), hunt, puzzle)
        except SheetRefreshError as exc:
            sheet_warning = exc

        await self._present_answer_write(ctx, puzzle, was_solved=was_solved, mode="unsolved",
                                         sheet_warning=sheet_warning,
                                         prev_solution=prev_solution)

    @commands.command()
    @is_organiser()
    async def absorb_category(self, ctx):
        """*Move every puzzle channel in this hand-made category into the hunt's general layout (auto-overflow), then delete the emptied category.*

        Usage: `!absorb_category`
        Example: `!absorb_category`
        Run in a puzzle channel of the hand-made category to absorb. Cleanup
        for categories split by hand before the overflow engine existed —
        solved puzzles land on the general solved side, and general splits or
        allocates overflow categories as needed. Refuses categories the bot
        already manages. Channels that aren't this hunt's puzzles stay put
        (and keep the category alive). Organisers/admins only.
        Bang-only: no web-dashboard equivalent, by design."""
        hunt = self.get_hunt(ctx)
        if hunt is None:
            await ctx.send(":x: I can't tell which hunt this is — run this in a puzzle channel of the category.")
            return False
        category = ctx.channel.category
        if category is None:
            await ctx.send(":x: This channel isn't in a category.")
            return False
        try:
            report = await self.service.absorb_category(self.get_guild(ctx), hunt, category)
        except ValueError:
            await ctx.send(":x: That category is already managed by the bot — nothing to absorb.")
            return False
        lines = [f":white_check_mark: Absorbed {report['moved']} channel(s) into the hunt's general layout."]
        if report["skipped"]:
            lines.append(f":grey_question: Left in place (not this hunt's puzzles): {', '.join(report['skipped'])}")
        if report["failed"]:
            lines.append(f":x: Could not move: {', '.join(report['failed'])}")
        lines.append(":broom: Emptied category deleted." if report["deleted"]
                     else ":information_source: Category kept (channels remain in it).")
        await ctx.send("\n".join(lines))
        return not report["failed"]

    @commands.command(name="archive_group", aliases=["archive_round"])
    @is_admin()
    async def archive_round(self, ctx):
        """*Archive this group: copy every channel in the category into threads, then delete the category.*

        Usage: `!archive_group`
        Example: `!archive_group`
        Run in a channel of the group to archive. Admins/mods only. It does nothing
        from a general chat that sits outside its own group's category.
        Bang-only: no web-dashboard equivalent, by design."""
        if await self._refuse_displaced_chat(ctx, "archive_group"):
            return False
        hunt_general_channel = self.get_hunt_channel(ctx)
        category = ctx.channel.category
        ignore_channels = []
        if self.get_channel_type(ctx) == 'Hunt':
            ignore_channels = [ctx.channel.name]

        owner, dao = self._owner_for_channel(ctx.channel)
        if owner is not None and category_layout.is_split(owner, dao):
            # A split owner owns several categories (unsolved / '— solved' /
            # '(N)' overflow); archive them ALL — not just the one this
            # command ran in — then delete them and drop the join rows, which
            # nothing else would clean up (archive deletes no DB rows, so no
            # FK cascade fires).
            categories = [c for c in
                          (discord.utils.get(ctx.guild.categories, id=r.category_id)
                           for r in category_layout.group_categories(owner, dao))
                          if c is not None]
            for cat in categories:
                if not await self._archive_category_channels(
                        ctx, cat, hunt_general_channel, ignore_channels,
                        [self.SOLVE_DIVIDER]):
                    return False
            for cat in categories:
                await cat.delete(reason=self.DELETE_REASON)
            assert dao is not None  # _owner_for_channel returns owner and dao together
            dao.delete_for_group(owner.id)
            await hunt_general_channel.send(
                f":white_check_mark: Group {category.name} successfully archived.")
            return True

        success = await self.archive_category(ctx, hunt_general_channel, ignore_channels = ignore_channels, delete_channels=[self.SOLVE_DIVIDER])
        if success:
            await ctx.channel.category.delete(reason=self.DELETE_REASON)
            await hunt_general_channel.send(f":white_check_mark: Group {category.name} successfully archived.")
            return True
        else:
            return False

    @commands.command()
    @is_admin()
    async def archive_category(self, ctx, archive_to = None, ignore_channels = None, delete_channels = None):
        """*Archive every channel in this category into threads on the hunt's general channel.*

        Usage: `!archive_category`
        Example: `!archive_category`
        Run in a channel of the category to archive; defaults to archiving into the hunt
        general channel. Admins/mods only. Usually called via `!archive_group`.
        Bang-only: no web-dashboard equivalent, by design."""
        if await self._refuse_displaced_chat(ctx, "archive_category"):
            return False
        if ignore_channels is None:
            ignore_channels = []
        if delete_channels is None:
            delete_channels = []
        # If archive_to not set then archive to the main hunt channel
        if archive_to is None:
            archive_to = self.get_hunt_channel(ctx)
        return await self._archive_category_channels(
            ctx, ctx.channel.category, archive_to, ignore_channels, delete_channels)

    async def _archive_category_channels(self, ctx, category, archive_to,
                                         ignore_channels, delete_channels):
        """archive_category's body for an explicit *category* — archive_round
        needs it per owned category for split owners, not just ctx's own."""
        for channel in list(category.channels):
            if channel.name in ignore_channels:
                continue
            if channel.name not in delete_channels:
                success = await self.archive_channel(ctx, channel, archive_to)
                if success is False:
                    return False
            else:
                await channel.delete(reason=self.DELETE_REASON)
        return True

    @commands.command()
    @is_admin()
    async def archive_channel(self, ctx, channel = None, archive_to = None):
        """*Archive this channel's messages into a thread, then delete the channel.*

        Usage: `!archive_channel`
        Example: `!archive_channel`
        Run in the channel to archive (creates the destination webhook if missing). Admins/mods only.
        Usually called via `!archive_group` / `!archive_category`.
        Bang-only: no web-dashboard equivalent, by design."""
        if channel is None:
            channel = ctx.channel
        if archive_to is None:
            hunt = self.get_hunt(ctx)
            assert hunt is not None  # hunt channels always resolve their hunt row
            archive_to = self.bot.get_channel(hunt.channel_id)
        try:
            webhook = await hunt_archive.ensure_webhook(archive_to)
        except discord.HTTPException as e:
            await ctx.send(f":x: Couldn't create/find a webhook on {archive_to.mention}: {e}")
            return False
        thread_name = hunt_archive.thread_name_for_channel(channel)
        await hunt_archive.archive_and_delete_channel(
            ctx.bot, archive_to, webhook, channel, thread_name=thread_name)
        # Any group's general chat, not only this category's: the group has none now.
        chat_of = TagGroupJsonDb.get_by_chat_channel(channel.id)
        if chat_of is not None:
            TagGroupJsonDb.set_chat_channel(chat_of.id, None)
        return True

    @commands.command()
    @is_admin()
    async def archive_solved_manually(self, ctx):
        """*Tidy the hunt's "solved" category: move busy solved channels back (prefixed "solved-") and delete quiet ones.*

        Usage: `!archive_solved_manually`
        Example: `!archive_solved_manually`
        Run in a channel of the hunt. Admins/mods only.
        A group's general chat and an unsolved puzzle's channel are moved back,
        never deleted.
        Bang-only: no web-dashboard equivalent, by design."""
        guild = ctx.guild
        hunt = self.get_hunt(ctx)
        if hunt is None:
            await ctx.send(":x: I can't tell which hunt this is — run this in a hunt channel.")
            return
        hunt_category = discord.utils.get(guild.categories, id=hunt.category_id)
        solved_category_name = self.get_solved_puzzle_category(hunt.name)
        solved_category = discord.utils.get(guild.categories, name=solved_category_name)
        if hunt_category is None or solved_category is None:
            await ctx.send(":x: Couldn't find this hunt's category or its solved category.")
            return

        async def to_the_end(channel):
            async with category_layout.layout_lock:
                await category_layout.place_channel(
                    guild, hunt_category, channel, category_layout.END,
                    reason="archive_solved_manually")

        # Delete the channels without many messages and move the others to the end of the main category
        for channel in solved_category.channels:
            num_messages = len([m async for m in channel.history(limit=10)])
            try:
                really_in = (await guild.fetch_channel(channel.id)).category_id
            except discord.NotFound:
                continue
            if really_in != solved_category.id:
                continue        # it has just left: only the cache still shows it here
            puzzle = PuzzleJsonDb.get_by_attr(channel_id=channel.id)
            if (TagGroupJsonDb.get_by_chat_channel(channel.id) is not None
                    or (puzzle is not None and not puzzle.solved)):
                # A group's general chat, or a puzzle still being worked on, is
                # moved however quiet, under its own name.
                await to_the_end(channel)
            elif num_messages > 7:
                # Category/position aren't rename-limited; apply them immediately,
                # then defer the (strict-bucket) rename if necessary.
                await to_the_end(channel)
                await self.service.safe_rename(channel, "solved-" + channel.name)
            else:
                await channel.delete(reason=self.DELETE_REASON)
        hunt_general_channel = self.get_hunt_channel(ctx)
        left: list = []
        await category_layout.delete_single_category(guild, hunt, solved_category.id, left=left)
        if left:
            await hunt_general_channel.send(
                f":warning: Solved puzzles archived, but the category {left[0]} was not deleted: "
                "a channel in it is still in use, or that couldn't be checked.")
            return
        await hunt_general_channel.send(":white_check_mark: Solved puzzles successfully archived.")

    @commands.command()
    @is_admin()
    async def archive_hunt(self, ctx):
        """*Archive the whole hunt: condense every channel into threads here, delete all its categories/channels, rename this channel, mark it archived.*

        Usage: `!archive_hunt`
        Example: `!archive_hunt`
        Run in any channel of the hunt. Admins/mods only. Asks to confirm, then runs
        unattended. Google sheets are kept. On a team server made by !setup_server
        this is !archive_hunt_to_hub: the hunt is archived onto its hub.
        Bang-only: no web-dashboard equivalent, by design."""
        hunt = self.get_hunt(ctx)
        if hunt is None:
            await ctx.send(":x: I can't tell which hunt this is — run this in a hunt channel.")
            return
        if getattr(hunt, "roster_role_id", None):
            # Only !setup_server records a hub role, so this is a team server.
            await self._archive_to_hub(ctx, None)
            return
        team = hunt_archive.resolve_team_name(ctx.guild, hunt, ctx.author)
        final = hunt_archive.archived_channel_name(hunt, team)
        desc = (f"Archive hunt **{hunt.name}**? Condense every channel into threads on this "
                f"channel, delete all its categories and channels (including voice), rename "
                f"this channel to **{final}**, and mark the hunt archived. Google sheets are "
                f"kept. **Not reversible.**")
        # Confirm BEFORE locking: holding every puzzle's lock across the human
        # click blocks all solves/retags in the hunt for the confirm window, and
        # the id set is only meaningful once we know we're proceeding.
        if not await self._confirm_destructive(ctx, desc, sheets_deleted=False):
            return
        member_puzzle_ids = [p.id for p in PuzzleJsonDb.get_all_from_hunt(hunt.id)]
        async with puzzles_lock(member_puzzle_ids):
            status = await ctx.send("⏳ Archiving…")

            async def on_progress(done, total, name):
                try:
                    await status.edit(content=f"⏳ Archived {done}/{total} — {name}")
                except discord.HTTPException:
                    pass

            report = await self.service.archive_hunt(ctx.guild, hunt, ctx.author, on_progress=on_progress)
            summary = _archive_summary(report)
            await ctx.send(summary)

    @commands.command()
    @is_admin()
    async def archive_hunt_to_hub(self, ctx, hub_id: Optional[int] = None):
        """*Archive the whole hunt onto another server (the hub), then leave this one.*

        Usage: `!archive_hunt_to_hub [hub server id]`
        Example: `!archive_hunt_to_hub 123456789012345678`
        On a team server made by !setup_server, leave the id out: the hub is the
        server holding the hunt's hub role. Give it only for hunts without one.
        Run in any channel of the hunt. Admins/mods only, and you must be an admin
        on the hub too. Condenses every channel (the general one included) into
        threads on a new channel on the hub, deletes all its categories/channels,
        moves the hunt to the hub on the dashboard, and removes the bot from this
        server if no other hunt uses it. Asks to confirm. Google sheets are kept.
        The dashboard has the same action on the hunt's admin panel ("Archive to hub")."""
        await self._archive_to_hub(ctx, hub_id)

    async def _archive_to_hub(self, ctx, hub_id: Optional[int]):
        """!archive_hunt_to_hub's body; !archive_hunt runs it on a team server."""
        hunt = self.get_hunt(ctx)
        if hunt is None:
            await ctx.send(":x: I can't tell which hunt this is — run this in a hunt channel.")
            return
        if getattr(hunt, "archived", False):
            await ctx.send(":x: This hunt is already archived. Moving an in-place archive onto a hub isn't supported yet.")
            return
        roster = (role_panel.find_roster_role(self.bot, hunt.roster_role_id)
                  if hunt.roster_role_id else None)
        if hunt.roster_role_id and roster is None and hub_id is None:
            await ctx.send(f":x: I can't see this hunt's hub role (id {hunt.roster_role_id}) — "
                           "am I still on the hub? Give the hub's server id: "
                           "`!archive_hunt_to_hub <hub server id>`")
            return
        try:
            hub_id = hunt_archive.choose_hub_id(hub_id, roster.guild.id if roster else None)
            hub, hub_row = await hunt_archive.resolve_hub(self.bot, hub_id, ctx.guild, ctx.author)
        except hunt_archive.HubUnavailable as e:
            await ctx.send(f":x: {e}")
            return
        team = hunt_archive.resolve_team_name(ctx.guild, hunt, ctx.author)
        final = hunt_archive.archived_channel_name(hunt, team)
        desc = (f"Archive hunt **{hunt.name}** to **{hub.name}**? Condense every channel "
                f"(this one included) into threads on a new channel **{final}** there, "
                f"delete all its categories and channels (including voice), move the hunt "
                f"to {hub.name} on the dashboard, and remove the bot from this server if no "
                f"other hunt uses it. Google sheets are kept. **Not reversible.**")
        # Confirm BEFORE locking — same reasoning as archive_hunt.
        if not await self._confirm_destructive(ctx, desc, sheets_deleted=False):
            return
        await run_archive_to_hub(self.bot, self.service, ctx.guild, hunt, ctx.author,
                                 hub, hub_row, status_channel=ctx)

    @commands.command()
    @commands.guild_only()
    @is_admin()
    async def archive_multi_team(self, ctx, *, name: str):
        """*Condense a multi-team hunt's hub channels into one archive channel now.*

        Usage: `!archive_multi_team <hunt name>`
        Example: `!archive_multi_team Mystery Hunt 2027`
        Run on the hub, in the bot channel. Moves the no-spoiler and finishers
        channels into threads on one "all teams" archive channel and deletes them.
        This happens by itself when the last team archives; use this to do it
        sooner, or to retry after a failure. Admins/mods only. The dashboard has
        the same action on the Team servers page."""
        if not (await self.check_is_bot_channel(ctx)):
            return
        row = MultiTeamDb.running_by_name(ctx.guild.id, name)
        if row is None:
            await ctx.send(f":x: No running multi-team hunt called **{name}** on this server.",
                           allowed_mentions=discord.AllowedMentions.none())
            return
        try:
            multi_team.ensure_no_teams_playing(row["id"])
        except multi_team.MultiTeamRefused as exc:
            await ctx.send(f":x: {exc}", allowed_mentions=discord.AllowedMentions.none())
            return
        await ctx.send("⏳ Archiving…", allowed_mentions=discord.AllowedMentions.none())
        await ctx.send(await multi_team.archive_multi_team(self.bot, ctx.guild, row["id"]),
                       allowed_mentions=discord.AllowedMentions.none())

    @commands.command()
    @commands.guild_only()
    async def setup_server(self, ctx, hub_id: int, roster_role_id: int, hunt_url: str, *, hunt_name: str):
        """*Set up a server freshly made from the team-server template (runs once).*

        Usage: `!setup_server <hub server id> <hub role id> <hunt url> <hunt name>[, files|tabs][, multi-team]`
        Example: `!setup_server 123456789012345678 234567890123456789 https://hunt.example Big Hunt`
        The hunt gets one Google spreadsheet per group; add `, files` after the hunt
        name for one per puzzle, or `, tabs` for a single spreadsheet with a tab per puzzle.
        Add `, multi-team` if several teams are fielding this hunt: it joins (or starts)
        the multi-team hunt of that name on the hub, with its no-spoiler and finishers channels.
        You must be this server's owner (or an admin here) and an admin on the hub.
        Checks the server matches the template, copies the
        hub's settings, pins `mod` as the admin role, creates the hunt gated to a team
        role named after the hub role, and records that hub role as the hunt's roster.
        If it stops partway, re-run the same command to finish; once complete it is
        locked on this server. Bang-only: the bot must already be here."""
        hunt_name, sheet_mode, multi_team = server_setup.parse_setup_tail(hunt_name)

        async def announce(team_name):
            await ctx.send(f"⏳ Setting up **{hunt_name}** for **{team_name}**…")

        outcome = await server_setup.perform_setup(
            self.bot, self.service, ctx.guild, ctx.author, hub_id, roster_role_id,
            hunt_name, hunt_url, on_start=announce, sheet_mode=sheet_mode,
            multi_team=multi_team, emoji_channel=ctx.channel)
        await ctx.send("\n".join(outcome.lines))

    @commands.command()
    @commands.guild_only()
    async def copy_emoji(self, ctx):
        """*Copy the hub's emoji to this team server again.*

        Usage: `!copy_emoji`
        Does what !setup_server does for emoji: the hub's pinned emoji first, then
        the hub's newest until this server has the hub's fill number (set on the hub
        with `!set_setup_emoji` and `!set_setup_emoji_fill`). An emoji name this
        server already has is left alone, and nothing is ever removed, so re-running
        is safe. Only on a team server made by !setup_server with a running hunt.
        You must be this server's owner or an admin here."""
        if ctx.author.id != ctx.guild.owner_id and not _holds(ctx, ADMIN_ROLES):
            await ctx.send(":x: Only this server's owner (or an admin here) can run !copy_emoji.")
            return
        hunt = HuntJsonDb.live_team_hunt_for_guild(ctx.guild.id)
        if hunt is None:
            await ctx.send(":x: This server isn't linked to a hub (only a server set up by "
                           "!setup_server, with its hunt still running, is), so there is "
                           "nowhere to copy emoji from.")
            return
        roster = role_panel.find_roster_role(self.bot, hunt.roster_role_id)
        if roster is None:
            await ctx.send(f":x: I can't find the hub for **{hunt.name}**: its hub role has "
                           "been deleted, or I'm no longer on the hub.")
            return
        hub = roster.guild
        hub_row = GuildSettingsDb.get(hub.id)
        if hub_row is None:
            await ctx.send(f":x: {hub.name} has no settings row (re-invite the bot there).")
            return
        await ctx.send(f"⏳ Copying emoji from **{hub.name}**… this can take a minute or two.")
        lines = await setup_emoji.copy_from_hub(self.bot, hub, ctx.guild, hub_row)
        await ctx.send("\n".join(f"• {line}" for line in lines),
                       allowed_mentions=discord.AllowedMentions.none())

    @commands.command()
    @commands.guild_only()
    @is_admin()
    async def post_role_panel(self, ctx, *, hunt_name: str):
        """*Post the #lobby Join/Leave panel for a team server's hunt.*

        Usage: `!post_role_panel <hunt name>`
        Example: `!post_role_panel Big Hunt`
        !setup_server posts it for you; use this if it was deleted, or on a server
        set up before the panel existed. Join is for people with the hunt's hub
        role, and hub admins (who also get `mod`). Run in the bot channel.
        Admins/mods only."""
        if not (await self.check_is_bot_channel(ctx)):
            return
        hunt = HuntJsonDb.get_by_name_for_guild(hunt_name, ctx.guild.id)
        if hunt is None:
            await ctx.send(f":x: No hunt named **{hunt_name}** on this server.")
            return
        if hunt.archived:
            await ctx.send(f":x: **{hunt.name}** is archived.")
            return
        if not hunt.roster_role_id:
            await ctx.send(f":x: **{hunt.name}** isn't tied to a hub role (only hunts made by "
                           "!setup_server are), so Join would have nobody to check against.")
            return
        lobby = discord.utils.get(ctx.guild.text_channels, name=server_setup.LOBBY_CHANNEL)
        if lobby is None:
            await ctx.send(f":x: This server has no #{server_setup.LOBBY_CHANNEL} channel.")
            return
        team_role = ctx.guild.get_role(hunt.role_id)
        if team_role is None:
            await ctx.send(f":x: **{hunt.name}**'s team role is missing on this server.")
            return
        await lobby.send(server_setup.welcome_text(hunt, team_role.name),
                         view=role_panel.panel_view(hunt.id))
        await ctx.send(f":white_check_mark: Posted the Join/Leave panel in {lobby.mention}.")

    @commands.command()
    @commands.guild_only()
    @is_admin()
    async def mod_invite(self, ctx, *, hunt_name: str):
        """*Post a reusable mod invite to a team server in the hub's admin channel.*

        Usage: `!mod_invite <hunt name>`
        Example: `!mod_invite Big Hunt`
        Run on the hub. Finds the running team hunt of that name whose hub role is
        on this server, and posts a reusable invite to its #lobby in the hub's
        admin channel (never here). Re-running reuses the same invite. Run in the
        bot channel. Admins/mods only."""
        if not (await self.check_is_bot_channel(ctx)):
            return
        wanted = hunt_name.strip().casefold()
        matches = [(h, snowflake) for h, snowflake in HuntJsonDb.live_team_hunts()
                   if h.name.casefold() == wanted and ctx.guild.get_role(h.roster_role_id) is not None]
        if not matches:
            await ctx.send(f":x: No running team hunt named **{hunt_name}** on this hub.")
            return
        if len(matches) > 1:
            names = ", ".join(
                f"**{g.name}**" if (g := self.bot.get_guild(sf)) else f"server {sf}"
                for _, sf in matches)
            await ctx.send(f":x: More than one team server runs **{hunt_name}** ({names}); "
                           "I won't guess which one.")
            return
        hunt, snowflake = matches[0]
        guild = self.bot.get_guild(snowflake)
        if guild is None:
            await ctx.send(f":x: I'm not on **{hunt.name}**'s team server (id {snowflake}).")
            return
        reply, _ = await mod_invite.post(self.bot, guild, hunt)
        await ctx.send(reply)

    @commands.command()
    @commands.guild_only()
    @is_admin()
    async def send_invites(self, ctx, *, hunt_name: str):
        """*DM a private invite to everyone with the hunt's hub role.*

        Usage: `!send_invites <hunt name>`
        Example: `!send_invites Big Hunt`
        Each person gets a single-use invite to this server by DM, and the team
        role as soon as they arrive. Anyone already here or already invited is
        skipped, so re-running is safe; after the first run, anyone given the hub
        role is DM'd automatically. If Discord says the bot is sending DMs too
        fast, it waits and carries on. Lists anyone whose DMs are closed; use
        `!invite_player` for them. Run in the bot channel. Admins/mods only."""
        if not (await self.check_is_bot_channel(ctx)):
            return
        hunt = HuntJsonDb.get_by_name_for_guild(hunt_name, ctx.guild.id)
        if hunt is None:
            await ctx.send(f":x: No hunt named **{hunt_name}** on this server.")
            return
        if hunt.archived:
            await ctx.send(f":x: **{hunt.name}** is archived.")
            return
        if not hunt.roster_role_id:
            await ctx.send(f":x: **{hunt.name}** isn't tied to a hub role (only hunts made by "
                           "!setup_server are), so there's nobody to invite.")
            return
        await ctx.send(f"⏳ Sending invites for **{hunt.name}**, one every couple of seconds…")
        report = await team_invites.send_invites(self.bot, ctx.guild, hunt)
        for message in team_invites.report_messages(report):
            await ctx.send(message)

    @commands.command()
    @commands.guild_only()
    @is_admin()
    async def invite_player(self, ctx, user: discord.User):
        """*DM one person a fresh private invite to this team server.*

        Usage: `!invite_player <user id or name>`
        Example: `!invite_player 123456789012345678`
        For someone with the hunt's hub role whose invite DM failed or got lost.
        If their DMs are closed, the invite is DM'd to you to pass on privately.
        Run in the bot channel. Admins/mods only."""
        if not (await self.check_is_bot_channel(ctx)):
            return
        hunt = HuntJsonDb.live_team_hunt_for_guild(ctx.guild.id)
        if hunt is None:
            await ctx.send(":x: This server has no live hunt with a hub role (only !setup_server "
                           "makes those).")
            return
        await ctx.send(await team_invites.invite_one(self.bot, ctx.guild, hunt, user, ctx.author))

    @commands.command()
    @is_organiser()
    @with_puzzle_mutex(wait=False)
    async def delete_puzzle(self, ctx):
        """*Permanently delete this puzzle: its channel and its Google sheet (asks to confirm).*

        Usage: `!delete_puzzle`
        Example: `!delete_puzzle`
        Run in the puzzle's channel. Organisers/admins only. Not recoverable."""
        # Wrapper for delete command
        if self.get_channel_type(ctx) != "Puzzle":
            await self.send_not_puzzle_channel(ctx)
            return

        puzzle = self.get_puzzle(ctx)
        assert puzzle is not None  # Puzzle channel checked above
        # Confirm after the lock is released (L1), then take it again.
        puzzle_id = puzzle.id

        async def confirm_then_delete():
            if not await self._confirm_destructive(
                    ctx, f"Delete puzzle **{puzzle.name}**, its channel and its sheet?"):
                return
            async with self._relock_puzzle(ctx, puzzle_id, with_minis=True) as fresh:
                if fresh is None:
                    await ctx.send(":x: This puzzle no longer exists — nothing was deleted.")
                    return
                await self._delete_puzzle_now(ctx, fresh)

        await after_puzzle_unlock(confirm_then_delete)

    async def _delete_puzzle_now(self, ctx, puzzle):
        """!delete_puzzle's delete and replies, under the puzzle lock."""
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # puzzle channels always resolve their hunt
        hunt_general_channel = self.bot.get_channel(hunt.channel_id)
        try:
            await self.service.delete_puzzle(ctx.guild, hunt, puzzle)
            await hunt_general_channel.send(
                f":white_check_mark: Puzzle {puzzle.name} successfully deleted and sheet cleaned up.")
        except ValueError as exc:
            # Target puzzles can't be deleted directly (would orphan the tag group).
            await ctx.send(f":x: {exc}")
        except SheetRefreshError as exc:
            await hunt_general_channel.send(f":warning: Puzzle {puzzle.name} deleted. {exc}")
        except Exception:
            logger.exception("Puzzle deletion failed")
            await ctx.send(":x: Channel deletion failed")
        if puzzle.mini_of:
            # A mini's row is on its PARENT's pinned info: refresh that (ctx-free:
            # the thread this ran in is gone).
            parent = PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)
            if parent is not None:
                await self.web_refresh_info(ctx.guild, hunt, parent)
        self.set_puzzle(ctx, None)

    async def _warn_failed_channels(self, channel, failed):
        """Notify `channel` about puzzles whose channels could not be deleted."""
        if failed:
            await channel.send(
                ":warning: Could not delete channels for: " + ", ".join(failed)
                + ". They may already be gone or were rate-limited — re-run to finish."
            )

    @staticmethod
    def _delete_round_parts(tag_group, members):
        """(target or None, the other members, those a full delete also removes,
        those it keeps anyway) for the !delete_group copy."""
        target = next((p for p in members
                       if tag_group.target_puzzle_id and p.id == tag_group.target_puzzle_id), None)
        others = [p for p in members if target is None or p.id != target.id]
        gone = {p.id for p in full_delete_puzzles(tag_group, members)}
        return (target, others, [p for p in others if p.id in gone],
                [p for p in others if p.id not in gone])

    @staticmethod
    def _bold_list(ps):
        names = [f"**{p.name}**" for p in ps[:5]]
        if len(ps) > 5:
            names.append(f"{len(ps) - 5} more")
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]

    @staticmethod
    def _delete_round_kept_reasons(kept, kinds=None):
        """Why each member a full delete keeps is kept, as clauses ("**B** is
        also in another group; **Sub** is another group's meta"); user,
        2026-11-30: a metameta's "delete all" read as deleting its sub-meta.
        *kinds* maps a kept target's id to its own group's kind."""
        kinds = kinds or {}
        clauses = []
        shared = [p for p in kept if not p.is_target]
        if shared:
            clauses.append(f"{Puzzles._bold_list(shared)} "
                           + ("is also in another group" if len(shared) == 1
                              else "are also in other groups"))
        by_kind: dict[str, list] = {}
        for p in kept:
            if p.is_target:
                by_kind.setdefault(kinds.get(p.id, "target"), []).append(p)
        for kind, ps in by_kind.items():
            clauses.append(f"{Puzzles._bold_list(ps)} "
                           + (f"is another group's {kind}" if len(ps) == 1
                              else f"are other groups' {kind}s"))
        return "; ".join(clauses)

    @staticmethod
    def _delete_round_has_category(tag_group, target):
        """Whether the group's home is a Discord category (not a meta made in
        place, whose home is its target's channel); as web data.has_category."""
        home = tag_group.category_id or 0
        return bool(home) and (target is None or int(home) != int(target.channel_id or 0))

    @staticmethod
    def _delete_round_heading(tag_group, members, kinds=None):
        """The prompt's question, as the dashboard's deleteGroupHeading: what
        always goes, then what about the other puzzles; when a full delete
        would remove nothing more, says they're kept and why."""
        target, others, extra, kept = Puzzles._delete_round_parts(tag_group, members)
        if target is not None:
            kind = _GROUP_TARGET_KIND.get(tag_group.type, "target")
            first = f"Deleting the group always deletes its {kind} **{target.name}**."
        elif Puzzles._delete_round_has_category(tag_group, None):
            first = "Deleting the group always deletes its general chat channel."
        else:
            first = "This group has no channel or category of its own."
        n = len(others)
        if n == 0:
            return first
        if target is not None:
            which = "its other puzzle" if n == 1 else f"its other {n} puzzles"
        else:
            which = "its only puzzle" if n == 1 else f"its {n} puzzles"
        if extra:
            return f"{first} What about {which}?"
        return (f"{first} {which[0].upper()}{which[1:]} {'is' if n == 1 else 'are'} kept: "
                f"{Puzzles._delete_round_kept_reasons(kept, kinds)}.")

    @staticmethod
    def _delete_round_labels(tag_group, members, kinds=None):
        """(keep label, full-delete label, kept note) for the !delete_group
        buttons. Labels stay short (Discord's 80-character cap), so the kept
        note -- what a full delete keeps anyway, and why -- goes in the prompt
        text. The full-delete label is None when a full delete would remove
        nothing more than keeping the puzzles."""
        _, others, extra, kept = Puzzles._delete_round_parts(tag_group, members)
        n = len(others)
        keep = "Keep it" if n == 1 else "Keep both" if n == 2 else f"Keep all {n}"
        if not extra:
            return keep, None, ""
        if not kept:
            return keep, ("Delete it" if n == 1 else "Delete both" if n == 2
                          else f"Delete all {n}"), ""
        note = (f"{Puzzles._delete_round_kept_reasons(kept, kinds)}, so "
                + ("it's" if len(kept) == 1 else "they're") + " kept")
        return keep, f"Delete {len(extra)} of them", note

    @staticmethod
    def _kept_target_kinds(tag_group, members):
        """{puzzle id: kind} for members that are ANOTHER group's target, so the
        prompt can say "X is another group's meta"."""
        kinds = {}
        for p in members:
            if p.is_target and p.id != tag_group.target_puzzle_id:
                other = TagGroupJsonDb.get_by_attr(target_puzzle_id=p.id)
                kinds[p.id] = _GROUP_TARGET_KIND.get(other.type, "target") if other else "target"
        return kinds

    @staticmethod
    def _delete_round_text(tag_group, members, *, keep):
        """The warning: only what *tag_group*'s delete destroys and where kept
        channels go (counts and the kept note are in the question and the
        buttons). Mirrors service.delete_round: keeping the puzzles still
        deletes the group's own target and its general chat; a full delete
        keeps shared feeders and other groups' targets."""
        target, others, extra, kept = Puzzles._delete_round_parts(tag_group, members)
        category = (", and its Discord category"
                    if Puzzles._delete_round_has_category(tag_group, target) else "")
        chat = f"the group's general chat channel if it has one{category}"
        gone = ([target] if target is not None else []) + ([] if keep else extra)
        if not gone:
            text = f"This permanently deletes {chat}."
        elif len(gone) == 1:
            text = (f"This permanently deletes **{gone[0].name}** (its channel, chat history "
                    f"and sheet tab), {chat}.")
        else:
            text = (f"This permanently deletes {Puzzles._bold_list(gone)} (their channels, chat "
                    f"history and sheet tabs), {chat}.")
        if (others if keep else kept):
            text += (" Kept puzzles' channels move to another group they're in, or else the "
                     "hunt's general category.")
        return text + " This cannot be undone."

    @commands.command(name="delete_group", aliases=['delete_metapuzzle', 'delete_round'])
    @is_organiser()
    async def delete_round(self, ctx, mode: str = ""):
        """*Delete this group, keeping its puzzles or deleting them too (asks first).*

        Usage: `!delete_group [keep|all]`
        Example: `!delete_group keep`
        Run in the group's main channel. `keep` deletes only the group's
        own meta (channel, chat history and sheet) and its general chat, and
        moves its other puzzles to another group they're in or the hunt's
        general category. `all` deletes its puzzles too (shared feeders and
        other groups' targets are kept). With neither, it asks which.
        Organisers/admins only. Not recoverable.
        Alias: `!delete_metapuzzle`."""
        if self.get_channel_type(ctx) not in GROUP_TYPES:
            await ctx.send(":x: This command must be done from the main group channel")
            return

        tag_group = self.get_tag_group(ctx)
        assert tag_group is not None  # group channel checked above
        mode = (mode or "").strip().lower()
        if mode not in ("", "keep", "all"):
            await ctx.send(":x: Usage: `!delete_group [keep|all]` — `keep` keeps the puzzles, "
                           "`all` deletes them too.")
            return
        members = PuzzleJsonDb.get_all_from_tag_group(tag_group.id)
        kinds = self._kept_target_kinds(tag_group, members)
        keep_text = self._delete_round_text(tag_group, members, keep=True)
        all_text = self._delete_round_text(tag_group, members, keep=False)
        keep_label, all_label, kept_note = self._delete_round_labels(tag_group, members, kinds)
        asked = f"Delete group **{tag_group.name}**?"
        # Ask and confirm BEFORE locking: holding every member's lock across the
        # human click blocks all solves/retags in the round for the confirm
        # window. The id set is re-read after confirming so it reflects the
        # state we lock.
        chosen = False
        # Nothing but (at most) the group's own target: keeping and deleting the
        # puzzles do the same thing, so skip the choice and just confirm.
        if not mode and not any(p.id != tag_group.target_puzzle_id for p in members):
            mode = "all"
        if not mode:
            # The question names what always goes and asks about the other
            # puzzles; each button counts only what it really deletes, and what
            # a full delete keeps anyway is named beside it (buttons cap at 80
            # characters). When a full delete would remove nothing more, only
            # the keep button is offered and the question says why.
            choices = [("keep", keep_label, discord.ButtonStyle.primary)]
            lines = [f"{asked} {self._delete_round_heading(tag_group, members, kinds)}",
                     f"• **{keep_label}:** {keep_text}"]
            if all_label is not None:
                choices.append(("all", all_label, discord.ButtonStyle.danger))
                why = f" ({kept_note})" if kept_note else ""
                lines.append(f"• **{all_label}**{why}: {all_text}")
            choices.append(("cancel", "Cancel", discord.ButtonStyle.secondary))
            view = ChoiceView(ctx.author.id, choices)
            view.message = await ctx.send("\n".join(lines), view=view)
            await view.wait()
            if view.value not in ("keep", "all"):
                await ctx.send(":x: Cancelled — nothing was deleted.")
                return
            mode = view.value
            chosen = True
        keep_puzzles = mode == "keep"
        if keep_puzzles:
            # Choosing "Keep the puzzles" on the prompt above (which named what
            # goes) is the confirmation; typed `keep` still asks once.
            if not chosen and not await self._confirm_destructive(
                    ctx, f"{asked} {keep_text}", sheets_deleted=bool(tag_group.target_puzzle_id),
                    title="⚠️ Confirm deletion",
                    timeout_msg=":hourglass: Confirmation timed out — nothing was deleted."):
                return
        elif not await self._confirm_destructive(
                ctx, f"{asked} {all_text}" + (f" {kept_note}." if kept_note else "")):
            return
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # group channels always resolve their hunt
        confirmed_target = tag_group.target_puzzle_id or 0

        async def _delete(fresh):
            # Under the group's locks (members + target + group_lock), on the
            # re-read group (G3): a make-target swap or a promote that ran while
            # the user was confirming changed the target, and deleting with the
            # confirmed copy would delete the old target and orphan the new one.
            if (fresh.target_puzzle_id or 0) != confirmed_target:
                return "target_changed"
            return await self.service.delete_round(
                ctx.guild, hunt, fresh, keep_puzzles=keep_puzzles)

        failed = await run_group_locked(tag_group.id, _delete, initial=tag_group)
        if failed is GROUP_MISSING:
            await ctx.send(":x: This group no longer exists.")
            return
        if failed is GROUP_BUSY:
            await ctx.send(":x: The group kept changing while I waited — nothing was deleted. "
                           "Try again.")
            return
        if failed == "target_changed":
            await ctx.send(f":x: {tag_group.name} changed while you were confirming (its target "
                           "is different now) — nothing was deleted. Run `!delete_group` again.")
            return
        hunt_general_channel = self.bot.get_channel(hunt.channel_id)
        if keep_puzzles:
            await hunt_general_channel.send(
                f":white_check_mark: {tag_group.name} deleted. Its puzzles were kept and "
                f"moved to another group they're in, or this hunt's general category.")
        else:
            await hunt_general_channel.send(
                f":white_check_mark: Group {tag_group.name} successfully deleted, with its "
                f"puzzles' channels and sheets. Any shared feeders were kept.")
        await self._warn_failed_channels(hunt_general_channel, failed)
        self.set_puzzle(ctx, None)
        self.set_tag_group(ctx, None)

    async def _confirm_destructive(self, ctx, description, *, sheets_deleted=True,
                                   confirm_label=None, title=None,
                                   timeout_msg=None, cancel_label="Cancel"):
        """Send a Confirm/Cancel prompt and return True only if the invoker
        confirms. Returns False on cancel or timeout. ``sheets_deleted=False``
        switches the copy for archiving (which keeps the sheets). ``confirm_label``
        overrides the confirm button text for other reuses (e.g. consolidate); by
        default it says archive only on a prompt titled as one.
        ``title``/``timeout_msg`` override the copy outright, for a destructive
        action that touches neither sheets nor an archive (e.g. the media sweep)."""
        if confirm_label is None:
            confirm_label = "Confirm delete" if sheets_deleted or title else "Confirm archive"
        view = ConfirmView(ctx.author.id, confirm_label=confirm_label,
                           cancel_label=cancel_label)
        if sheets_deleted:
            title = title or "⚠️ Confirm deletion"
            body = description + "\n\n**Google sheets will be permanently deleted (not recoverable).**"
            timeout_msg = timeout_msg or ":hourglass: Confirmation timed out — nothing was deleted."
        else:
            title = title or "⚠️ Confirm archive"
            body = description
            timeout_msg = timeout_msg or ":hourglass: Confirmation timed out — nothing was archived."
        embed = discord.Embed(title=title, description=body, color=discord.Color.red())
        view.message = await ctx.send(embed=embed, view=view)
        await view.wait()
        if view.value is None:
            await ctx.send(timeout_msg)
        return view.value is True

    async def _confirm_channel_suffix(self, ctx, clash, verb):
        """Ask whether to go ahead with a -N channel name because the puzzle's
        channel name is already taken in its category. True only on Accept;
        on Cancel/timeout says nothing was *verb* ("created"/"renamed")."""
        view = ConfirmView(ctx.author.id, confirm_label="Accept")
        embed = discord.Embed(
            title="Channel name already in use",
            description=(
                f"This would lead to two channels named **#{clash.channel_name}** "
                f"here. The puzzle's channel will be named **#{clash.suggested}** "
                "to avoid confusion."),
            color=discord.Color.orange())
        view.message = await ctx.send(embed=embed, view=view)
        await view.wait()
        if view.value is not True:
            await ctx.send(f":x: Cancelled. Nothing was {verb}.")
        return view.value is True

    async def _confirm_reuse_role(self, ctx, role_name):
        """Confirm reusing an existing role for a hunt. Returns True only on an
        explicit confirm; False on cancel/timeout."""
        view = ConfirmView(ctx.author.id, confirm_label="Use this role")
        view.confirm.style = discord.ButtonStyle.primary      # nothing is deleted
        embed = discord.Embed(
            title="Role already exists",
            description=(
                f"A role named **{role_name}** already exists. Normally each team "
                f"gets its own role per hunt. Reuse it for this hunt (you'll be "
                f"added to it)?"
            ),
            color=discord.Color.orange(),
        )
        view.message = await ctx.send(embed=embed, view=view)
        await view.wait()
        if view.value is None:
            await ctx.send(":hourglass: Confirmation timed out — nothing changed.")
        return view.value is True

    async def _safe_delete_channel(self, guild, channel_id):
        """Delete a channel by id, tolerating an already-missing channel and a
        mid-loop rate-limit. Returns True on delete, False if it was missing or
        the delete could not complete (so callers can report what remains)."""
        channel = discord.utils.get(guild.channels, id=channel_id)
        if channel is None:
            return False
        try:
            await channel.delete(reason=self.DELETE_REASON)
            return True
        except discord.NotFound:
            return False  # already gone between lookup and delete — benign, no log
        except (discord.RateLimited, discord.HTTPException):
            logger.exception("delete: could not delete channel %s", channel_id)
            return False

    @commands.command()
    @is_admin()
    async def delete_hunt(self, ctx):
        """*Permanently delete the ENTIRE hunt: every group, puzzle, channel and sheet (asks to confirm).*

        Usage: `!delete_hunt`
        Example: `!delete_hunt`
        Run in the main Hunt channel. Admins/mods only. Not recoverable."""
        if self.get_channel_type(ctx) == "Hunt":
            hunt_channel = ctx.channel
        else:
            await ctx.send(":x: This command must be done from the main hunt channel")
            return
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # Hunt channel checked above
        n = len(PuzzleJsonDb.get_all_from_hunt(hunt.id))
        # Confirm BEFORE locking: holding every puzzle's lock across the human
        # click blocks all solves/retags in the hunt for the confirm window. The
        # id set is re-read after confirming so it reflects the state we lock.
        if not await self._confirm_destructive(ctx, f"Delete the ENTIRE hunt **{hunt.name}**: {n} puzzle(s), all groups, channels and sheets?"):
            return
        member_puzzle_ids = [p.id for p in PuzzleJsonDb.get_all_from_hunt(hunt.id)]
        async with puzzles_lock(member_puzzle_ids):
            failed = await self.service.delete_hunt(ctx.guild, hunt)
            await self._warn_failed_channels(hunt_channel, failed)
        self.set_puzzle(ctx, None)
        self.set_tag_group(ctx, None)
        self.set_hunt(ctx, None)
        return True

    @commands.command()
    @is_admin()
    async def debug_puzzle_channel(self, ctx):
        """*Dump this puzzle's full stored record as JSON (debugging).*

        Usage: `!debug_puzzle_channel`
        Example: `!debug_puzzle_channel`
        Run in a puzzle channel. Admins/mods only."""

        if self.get_channel_type(ctx) != "Puzzle":
            await self.send_not_puzzle_channel(ctx)
            return

        puzzle = self.get_puzzle(ctx)
        assert puzzle is not None  # Puzzle channel checked above
        await ctx.channel.send(f"```json\n{puzzle.to_json()}```")


    @tasks.loop(hours=2)
    async def reminder_loop(self, channel):
        reminders = self.REMINDERS
        # Per-iteration context: the loop task's labels must not leak between runs.
        usage.set_current(guild=getattr(channel, "guild", None))
        if self.reminder_index % 2 == 0:
            await channel.send(self.reminder_help)
        await channel.send("@here " + random.choice(reminders))
        self.reminder_index += 1

    @staticmethod
    def _reminder_help_message(website_url: str, overview_url: str) -> str:
        """The help message the reminder loop posts every second run. The
        guide and dashboard are links when the server has a dashboard address
        (`<...>` keeps Discord from adding a preview to each); plain words
        when it has none."""
        base = (website_url or "").rstrip("/")
        guide = f"[guide](<{base}/guide/>)" if base else "guide"
        dashboard = f"[dashboard](<{overview_url}>)" if base and overview_url else "dashboard"
        return (
            f"@everyone New to PuzzleBot? The **{guide}** covers everything. "
            f"Most of the hunt runs from the **{dashboard}**: make puzzles, enter answers "
            "and see the whole hunt at a glance. Install **Puzzle Chat** to keep a puzzle's "
            "chat beside its spreadsheet. In Discord: `!p <puzzle name>` makes a puzzle, "
            "`!s <ANSWER>` solves one, `!info` shows a puzzle's links, and `!help` lists the rest."
        )

    @commands.hybrid_command(description="Start the reminder loop (organisers only)",)
    @is_organiser()
    async def start_reminders(self, ctx):
        """*Start the periodic reminder loop that posts tips in the hunt channel.*

        Usage: `!start_reminders`
        Example: `!start_reminders`
        Run in a channel of the hunt. Organisers/admins only. Stop it with `!stop_reminders`."""
        hunt = self.get_hunt(ctx)
        channel = self.bot.get_channel(hunt.channel_id) if hunt is not None else None
        if channel is None:
            await ctx.send(
                ":x: This channel isn't part of a hunt, so there's nowhere to post "
                "reminders. Run `!start_reminders` in one of the hunt's channels.")
            return
        self.reminder_index = 0
        guild_data = self.get_guild_data(ctx)
        self.reminder_help = self._reminder_help_message(
            urls.dashboard_base(getattr(guild_data, "website_url", "")),
            self._overview_url(ctx, hunt=hunt, guild_data=guild_data))
        # NOTE: reminder_loop is a single tasks.Loop per cog instance, not
        # per-guild -- restarting it repoints every guild's reminders at
        # `channel`. Making it per-guild is a real design decision (a dict of
        # raw asyncio.Tasks would lose Loop's reconnect/backoff; runtime-built
        # Loop objects are a bigger change) and is deliberately deferred, not
        # built here (C1).
        if self.reminder_loop.is_running():
            # tasks.Loop.cancel() is asynchronous: the loop's task hasn't
            # actually finished by the time the next statement runs, so a
            # follow-up start() races it and discord.py raises
            # RuntimeError("Task is already launched..."). restart() is
            # discord.py's supported idiom for this -- it cancels the running
            # task and defers the restart to a done-callback once cancellation
            # completes, avoiding the race.
            self.reminder_loop.restart(channel)
        else:
            self.reminder_loop.start(channel)
        await ctx.send(":white_check_mark: Reminder loop started.")

    @commands.hybrid_command(description="Stop the reminder loop (organisers only)",)
    @is_organiser()
    async def stop_reminders(self, ctx):
        """*Stop the periodic reminder loop.*

        Usage: `!stop_reminders`
        Example: `!stop_reminders`
        Organisers/admins only. Start it with `!start_reminders`."""
        self.reminder_loop.cancel()
        await ctx.send("@here Okay, I'll leave you alone for a bit, but remember I'm always watching...")

    def get_hunt_channel(self, ctx):
        hunt = self.get_hunt(ctx)
        assert hunt is not None  # callers run in hunt-scoped channels
        return self.bot.get_channel(hunt.channel_id)

async def setup(bot):
    # Every #lobby role panel ever posted keeps working across restarts.
    bot.add_dynamic_items(role_panel.HuntRoleButton)
    await bot.add_cog(Puzzles(bot))
