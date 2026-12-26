"""Injected Notifier — ctx-free Discord notifications (M3.5).

The service layer calls the notifier; the notifier owns all Discord send/post/
pin/presentation. Both bang-commands and the web dashboard should produce the
same notification regardless of caller. See Phase B contract below for how
board-push sinks register here later.

CompositeNotifier is the *seam* for Phase B: it fans each method out to a list
of child notifiers so later work can add e.g. `events.publish` as an extra sink
without reshaping the core interface.
"""
from __future__ import annotations

import abc
import logging
from typing import TYPE_CHECKING, List, Optional, cast

from bot.core import solve_lines
from bot.core.constants import BACKSOLVED_STATUS
from bot.utils import config

if TYPE_CHECKING:
    from discord.ext.commands import AutoShardedBot, Bot

    from bot.cogs.puzzles import Puzzles
    from bot.store import PuzzleData, TagGroupData

logger = logging.getLogger(__name__)


class Notifier(abc.ABC):
    """Abstract notifier — ctx-free presentation of puzzle events."""

    @abc.abstractmethod
    async def welcome(
        self,
        guild,
        hunt,
        tag_group: "Optional[TagGroupData]" = None,
        puzzle: "Optional[PuzzleData]" = None,
        channel=None,
    ) -> None:
        """Post and pin the welcome/pinned-info message."""

    @abc.abstractmethod
    async def refresh_info(
        self,
        guild,
        hunt,
        puzzle: "Optional[PuzzleData]" = None,
    ) -> None:
        """Refresh a puzzle's pinned info message after a metadata change."""

    @abc.abstractmethod
    async def refresh_group_info(self, guild, hunt, tag_group) -> None:
        """Refresh a group chat's pinned welcome (a bare Group's, or the chat a
        targeted group kept) after a type change."""

    @abc.abstractmethod
    async def board_changed(self, hunt, solved=None) -> None:
        """Notify that the board state has changed for this hunt (Phase B).
        `solved` is given only when the change is a puzzle entering solved:
        solved_note's dict, which rides the same board push so every open
        dashboard of the hunt can show the solve's line without asking."""

    async def sheet_moved(self, hunt, puzzle_ids) -> None:
        """Tell open browser tabs that these puzzles' sheets have a new address
        (sheet engine stage 3): the chat extension looks each one up again and
        is sent on. Not abstract: only the web sink has anyone to tell."""
        return None

    @abc.abstractmethod
    async def feeder_answer_changed(self, guild, puzzle, targets, kind, old, new, *,
                                    answer: "Optional[str]" = None) -> None:
        """Announce `puzzle`'s answer change in each of `targets` (the puzzles it
        feeds). `kind` is one of "solved", "added" (another answer on a solved
        puzzle), "partial" (an answer on an unsolved one), "changed", "removed",
        "removed_reopened" (a take-back that reopened it), "reopened" (the count
        rose above its answers), "unsolved", "cleared" (an unsolved puzzle's
        partial answers wiped) or "placed" (one answer placed on this meta by hand); `old` and `new` are the full solution strings
        before and after. `answer` is the one answer added or taken back (for
        "added", "partial", "removed", "removed_reopened"): a '/' can be part of
        an answer, so it is never worked out by splitting the strings."""

    @abc.abstractmethod
    async def answer_written(self, guild, hunt, puzzle, *, was_solved: bool, mode: str,
                             origin: str, prev_solution: str = "",
                             note: "Optional[str]" = None, send=None,
                             defer_archive: bool = False) -> None:
        """Present an answer write in `puzzle`'s own channel, the same from
        every edge: the embed for where the write left the puzzle (see
        answer_transition), the channel moved across the solved line when it
        crossed it, then the puzzle's pin and, for a mini, its minimeta's pin.
        A solved mini's thread is archived last (posting reopens a thread).

        `was_solved` is read before the write, `puzzle` after it. `mode` is the
        write: "full", "partial", "change", "add", "answers", "removed" or
        "unsolved". `origin` ("discord" or "dashboard") picks the embed's
        Follow-up text. `prev_solution` is the text an unsolve cleared; `note`
        is a line added to a solved embed. `send`, if given, posts the embed
        instead of the channel (the bang edge passes ctx.send, so a slash
        command's reply is the embed). `defer_archive` leaves the thread for
        archive_solved_mini, for an edge that posts more after."""

    @abc.abstractmethod
    async def archive_solved_mini(self, guild, puzzle) -> None:
        """Archive a solved mini-puzzle's thread (a no-op for anything else).
        For the edge that passed defer_archive to answer_written."""


def group_info_channel(guild, tag_group):
    """The channel holding a group chat's pinned welcome (a bare Group's, or the
    chat a targeted group kept), or None if it has none."""
    from bot.core import category_layout
    channel = category_layout.group_chat_channel(guild, tag_group)
    if channel is None and not tag_group.has_target:
        # A channel-home Group: category_id IS its channel. Never for a
        # targeted group, whose channel home is the target's own channel.
        channel = guild.get_channel_or_thread(getattr(tag_group, "category_id", 0))
        import discord
        if isinstance(channel, discord.CategoryChannel):
            # A chatless bare Group: category_id names its category, which
            # holds no pin to refresh.
            return None
    return channel


# ------------------------------------------------------------------ null
class NullNotifier(Notifier):
    """No-op notifier — every method awaits cleanly and returns None."""

    async def welcome(self, guild=None, hunt=None, tag_group=None, puzzle=None, channel=None) -> None:
        return None

    async def refresh_info(self, guild=None, hunt=None, puzzle=None) -> None:
        return None

    async def refresh_group_info(self, guild=None, hunt=None, tag_group=None) -> None:
        return None

    async def board_changed(self, hunt=None, solved=None) -> None:
        return None

    async def feeder_answer_changed(self, guild=None, puzzle=None, targets=None,
                                    kind=None, old=None, new=None, *, answer=None) -> None:
        return None

    async def answer_written(self, guild=None, hunt=None, puzzle=None, *, was_solved=False,
                             mode="", origin="", prev_solution="", note=None, send=None,
                             defer_archive=False) -> None:
        return None

    async def archive_solved_mini(self, guild=None, puzzle=None) -> None:
        return None


# ------------------------------------------------------------------ discord
class DiscordNotifier(Notifier):
    """Sends Discord messages via the cog's ctx-free render helpers."""

    def __init__(self, bot: "Bot | AutoShardedBot"):
        self.bot = bot

    def _cog(self) -> "Puzzles | None":
        return cast("Puzzles | None", self.bot.get_cog("Puzzles"))

    async def board_changed(self, hunt=None, solved=None) -> None:
        return None

    async def feeder_answer_changed(self, guild, puzzle, targets, kind, old, new, *,
                                    answer=None) -> None:
        """Post one plain line, with no pings, in each target's channel. Each send
        is best-effort: one missing channel or failed send skips only that target."""
        if guild is None:
            return
        import discord
        text = build_feeder_announcement(puzzle, kind, old, new, answer=answer)
        for target in targets:
            channel = guild.get_channel_or_thread(target.channel_id) if target.channel_id else None
            if channel is None:
                continue
            try:
                await channel.send(text, allowed_mentions=discord.AllowedMentions.none())
            except Exception:
                logger.exception("feeder_answer_changed: failed to post in target %s's channel",
                                 target.id)

    def _emoji(self, guild) -> str:
        """The guild's bot emoji, for the answer embeds ("" if it has no row)."""
        from bot.store import GuildSettingsDb
        guild_data = GuildSettingsDb.get(guild.id) if guild is not None else None
        return guild_data.discord_bot_emoji if guild_data else ""

    async def answer_written(self, guild, hunt, puzzle, *, was_solved, mode, origin,
                             prev_solution="", note=None, send=None,
                             defer_archive=False) -> None:
        """See Notifier.answer_written. Each step is best-effort on its own:
        the write is already committed, so a failed post must not skip the
        move or the pins."""
        import discord
        transition = answer_transition(puzzle, was_solved, mode)
        channel = (guild.get_channel_or_thread(puzzle.channel_id)
                   if guild is not None and puzzle.channel_id else None)
        post = send if send is not None else (channel.send if channel is not None else None)
        if post is not None:
            try:
                embed = build_answer_embed(self._emoji(guild), puzzle, transition, mode, origin,
                                           prev_solution=prev_solution, note=note,
                                           backsolved_emoji=backsolved_emoji(guild))
                await post(embed=embed)
            except Exception:
                logger.exception("answer_written: failed to post the %s embed for puzzle %s",
                                 transition, puzzle.id)

        cog = self._cog()
        if (cog is not None and channel is not None and transition != "updated"
                and not isinstance(channel, discord.Thread)
                and getattr(channel, "category", None) is not None):
            # A thread stays put: a mini is archived instead (below), and the
            # service unarchives one that leaves solved.
            move = cog._apply_solved_move if transition == "solved" else cog._apply_unsolved_move
            try:
                await move(guild, channel)
            except Exception:
                logger.exception("answer_written: failed to reposition channel %s", channel.id)

        await self.refresh_info(guild, hunt, puzzle)
        if getattr(puzzle, "mini_of", None):
            # A mini's line in its minimeta's pinned list shows its state.
            from bot.store import PuzzleJsonDb
            try:
                parent = PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)
            except Exception:
                logger.exception("answer_written: could not read minimeta %s",
                                 puzzle.mini_of)
                parent = None
            if parent is not None:
                await self.refresh_info(guild, hunt, parent)

        if not defer_archive:
            await self._archive_if_solved_thread(puzzle, channel)

    async def archive_solved_mini(self, guild, puzzle) -> None:
        """See Notifier.archive_solved_mini."""
        if guild is None or not puzzle.channel_id:
            return
        await self._archive_if_solved_thread(
            puzzle, guild.get_channel_or_thread(puzzle.channel_id))

    @staticmethod
    async def _archive_if_solved_thread(puzzle, channel) -> None:
        """Archive `channel` if it is a solved puzzle's thread (a mini's). The
        solve service archived it already; the embed posted since reopened it."""
        import discord
        if not puzzle.solved or not isinstance(channel, discord.Thread):
            return
        try:
            await channel.edit(archived=True)
        except Exception:
            logger.exception("archive_solved_mini: failed to archive thread %s", channel.id)

    async def welcome(
        self,
        guild,
        hunt,
        tag_group: "Optional[TagGroupData]" = None,
        puzzle: "Optional[PuzzleData]" = None,
        channel=None,
    ) -> None:
        """Post and pin the welcome message.

        ``tag_group`` and ``puzzle`` both None means the hunt's own channel
        (used by hunt creation, bang and web alike — see #81)."""
        if channel is None or guild is None:
            return
        cog = self._cog()
        if cog is None:
            return

        from bot.store import GuildSettingsDb
        # ctx is None on this path, so the welcome handlers can't fall back to
        # the environment for guild settings (needed by _overview_url). Supply
        # it explicitly.
        guild_data = GuildSettingsDb.get(guild.id)
        try:
            if tag_group is None and puzzle is None:
                handler = cog.send_initial_hunt_channel_messages
                kwargs = {"hunt": hunt, "guild_data": guild_data}
            else:
                handler = (
                    cog.send_initial_metapuzzle_channel_messages
                    if puzzle is not None and puzzle.is_target
                    else (cog.send_initial_puzzle_channel_messages
                         if puzzle is not None
                         else cog.send_initial_group_channel_messages)
                )
                kwargs = {"hunt": hunt, "tag_group": tag_group, "puzzle": puzzle, "guild_data": guild_data}
            message = await handler(None, channel, **kwargs)
            if message is not None:
                await message.pin()
        except Exception:
            logger.exception("welcome: failed to send/pin in channel %s", channel.id)

    async def refresh_info(
        self,
        guild,
        hunt,
        puzzle: "Optional[PuzzleData]" = None,
    ) -> None:
        """Refresh a puzzle's pinned info message after a metadata change.

        When ``puzzle`` is None, refreshes the hunt channel's own pinned info
        message instead (used for hunt-settings changes: !set_login, !set_start,
        !update_settings, and the web PATCH /hunts/<uid>/settings equivalent)."""
        if guild is None:
            return
        cog = self._cog()
        if cog is None:
            return

        if puzzle is None:
            if hunt is None or not hunt.channel_id:
                return
            channel = guild.get_channel_or_thread(hunt.channel_id)
            if channel is None:
                return
            try:
                from bot.store import GuildSettingsDb
                await cog.send_initial_hunt_channel_messages(
                    None, channel,
                    hunt=hunt,
                    update=True,
                    guild_data=GuildSettingsDb.get(guild.id),
                )
            except Exception:
                logger.exception("refresh_info: failed for hunt %s", hunt.id)
            return

        channel = guild.get_channel_or_thread(puzzle.channel_id) if puzzle.channel_id else None
        if channel is None:
            return

        # For metas, find the group this puzzle is the meta of.
        tag_group = None
        if puzzle.is_target:
            from bot.store import TagGroupJsonDb
            for tag in puzzle.tags:
                candidate = TagGroupJsonDb.get_by_attr(id=tag)
                if candidate and candidate.target_puzzle_id == puzzle.id:
                    tag_group = candidate
                    break

        try:
            handler = (
                cog.send_initial_metapuzzle_channel_messages
                if puzzle.is_target
                else cog.send_initial_puzzle_channel_messages
            )
            from bot.store import GuildSettingsDb
            kwargs = {
                "hunt": hunt,
                "tag_group": tag_group,
                "puzzle": puzzle,
                "update": True,
                # ctx is None on this path, so supply guild settings explicitly
                # (needed by _overview_url) — matching the welcome() handler above.
                "guild_data": GuildSettingsDb.get(guild.id),
            }
            await handler(None, channel, **kwargs)
        except Exception:
            logger.exception("refresh_info: failed for puzzle %s", puzzle.id)

    async def refresh_group_info(self, guild, hunt, tag_group) -> None:
        """Refresh a group chat's pinned welcome (a bare Group's, or the chat a
        targeted group kept) after a type change."""
        if guild is None or tag_group is None:
            return
        cog = self._cog()
        if cog is None:
            return

        channel = group_info_channel(guild, tag_group)
        if channel is None:
            return

        try:
            from bot.store import GuildSettingsDb
            await cog.send_initial_group_channel_messages(
                None, channel,
                hunt=hunt, tag_group=tag_group, update=True,
                guild_data=GuildSettingsDb.get(guild.id),
            )
        except Exception:
            logger.exception("refresh_group_info: failed for group %s", tag_group.id)


# ------------------------------------------------------------------ composite
class CompositeNotifier(Notifier):
    """Fans each method call out to a list of child notifiers in order.

    Phase B: add_sink() lets startup code register extra sinks (e.g. WebNotifier)
    after the composite is constructed, without reshaping the core interface.
    """

    def __init__(self, notifiers: List[Notifier]):
        self._notifiers = list(notifiers)

    def add_sink(self, notifier: Notifier) -> None:
        self._notifiers.append(notifier)

    async def welcome(
        self,
        guild,
        hunt,
        tag_group: "Optional[TagGroupData]" = None,
        puzzle: "Optional[PuzzleData]" = None,
        channel=None,
    ) -> None:
        for n in self._notifiers:
            await n.welcome(guild, hunt, tag_group, puzzle, channel)

    async def refresh_info(
        self,
        guild,
        hunt,
        puzzle: "Optional[PuzzleData]" = None,
    ) -> None:
        for n in self._notifiers:
            await n.refresh_info(guild, hunt, puzzle)

    async def refresh_group_info(self, guild, hunt, tag_group) -> None:
        for n in self._notifiers:
            await n.refresh_group_info(guild, hunt, tag_group)

    async def board_changed(self, hunt=None, solved=None) -> None:
        for n in self._notifiers:
            # Passed only when there is one, so a plain push stays board_changed(hunt).
            if solved is None:
                await n.board_changed(hunt)
            else:
                await n.board_changed(hunt, solved=solved)

    async def sheet_moved(self, hunt, puzzle_ids) -> None:
        for n in self._notifiers:
            await n.sheet_moved(hunt, puzzle_ids)

    async def feeder_answer_changed(self, guild, puzzle, targets, kind, old, new, *,
                                    answer=None) -> None:
        for n in self._notifiers:
            await n.feeder_answer_changed(guild, puzzle, targets, kind, old, new, answer=answer)

    async def answer_written(self, guild, hunt, puzzle, *, was_solved, mode, origin,
                             prev_solution="", note=None, send=None,
                             defer_archive=False) -> None:
        for n in self._notifiers:
            await n.answer_written(guild, hunt, puzzle, was_solved=was_solved, mode=mode,
                                   origin=origin, prev_solution=prev_solution, note=note,
                                   send=send, defer_archive=defer_archive)

    async def archive_solved_mini(self, guild, puzzle) -> None:
        for n in self._notifiers:
            await n.archive_solved_mini(guild, puzzle)


# ------------------------------------------------------------------ helpers
def build_feeder_announcement(puzzle, kind, old, new, *, answer=None) -> str:
    """The one-line feeder announcement posted in each meta it feeds. The feeder
    is a channel link (a mini's thread links too), or its bold name if it has no
    channel. `answer` names the answer added or taken back; the string
    arithmetic on `old`/`new` is only a fallback when it is not given."""
    return _clip(_feeder_announcement(puzzle, kind, old, new, answer=answer),
                 _MESSAGE_LIMIT)


# Discord refuses a message over 2,000 characters. An announcement quotes at
# most two solutions, so each is clipped to fit both beside the name.
_MESSAGE_LIMIT = 2000
_ANNOUNCED_VALUE_LIMIT = 850


def _clip(text, limit=_ANNOUNCED_VALUE_LIMIT) -> str:
    text = text or ""
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _feeder_announcement(puzzle, kind, old, new, *, answer=None) -> str:
    who = f"<#{puzzle.channel_id}>" if puzzle.channel_id else f"**{puzzle.name}**"
    c = _clip
    if kind == "solved":
        return f"✅ {who} solved: `{c(new)}`"
    if kind in ("added", "partial"):
        if answer is not None:
            added = answer
        else:
            added = new[len(old) + 1:] if old and new.startswith(old + "/") else new
        if kind == "added":
            return f"➕ {who} has another answer: `{c(added)}` (now `{c(new)}`)"
        from bot.core.answers import answer_progress
        progress = answer_progress(puzzle)
        return f"🧩 {who} is partially solved: `{c(added)}`" + (f" ({progress})" if progress else "")
    if kind == "changed":
        return f"✏️ {who} answer changed: `{c(old)}` → `{c(new)}`"
    if kind in ("removed", "removed_reopened"):
        if answer is not None:
            taken = answer
        else:
            kept = (new or "").split("/")
            taken = "/".join(f for f in (old or "").split("/") if f not in kept) or old
        text = f"➖ {who} answer taken back: `{c(taken)}`" + (f" (now `{c(new)}`)" if new else "")
        return text + " — reopened" if kind == "removed_reopened" else text
    if kind == "reopened":
        return f"↩️ {who} reopened, more answers to come" + (f" (has `{c(new)}`)" if new else "")
    if kind == "unsolved":
        return f"↩️ {who} unsolved (was `{c(old)}`)" if old else f"↩️ {who} unsolved"
    if kind == "cleared":
        return f"↩️ {who} partial answers cleared (was `{c(old)}`)"
    if kind == "placed":
        return f"📌 {who}'s answer `{c(answer)}` now feeds this meta."
    raise ValueError(f"unknown announcement kind {kind!r}")


_SOLUTION_UPDATE_WORDING = {
    "partial": (
        "Partially SOLVED!",
        "{emoji} :partying_face: Great work! Added the solution `{solution}`",
    ),
    "change": (
        "PUZZLE SOLUTION UPDATED!",
        "{emoji} :partying_face: Great work! I've updated the solution to `{solution}`",
    ),
    "add": (
        "EXTRA PUZZLE SOLUTION ADDED!",
        "{emoji} :partying_face: Great work! I've updated the solution to `{solution}`",
    ),
    # An "add" that leaves the puzzle open (below its count): the caller passes
    # the new answer as solution and the progress ("2 of 3", else "more to come").
    "added_open": (
        "ANSWER ADDED",
        "{emoji} Added `{solution}` — {progress}",
    ),
    # The caller passes the count set, e.g. "3 answers (2 in)" or "2 answers?".
    "answers": (
        "ANSWER COUNT UPDATED",
        "{emoji} This puzzle now expects {solution}.",
    ),
    # The caller passes the remaining answers, or "(none)".
    "removed": (
        "ANSWER REMOVED",
        "{emoji} The answers are now `{solution}`",
    ),
    # A solved puzzle dropped below its count; the caller passes e.g. "2 of 3".
    "reopened": (
        "PUZZLE REOPENED",
        "{emoji} More answers to come: {solution}.",
    ),
}


def build_solution_update_embed(mode, emoji, solution, follow_up, progress=""):
    """Shared partial/change/add embed formula, the same treatment #79 gave
    "solved" in build_solved_embed. The title and description were copied
    verbatim between the bang !partial/!change_solution/!add_solution commands
    and the dashboard's web_post_solution_update_embed, so a wording change had
    to be made in two places. Only Follow-up is caller-specific: the bang copy
    names the command to use next, the dashboard copy says where it came from.
    """
    title, description = _SOLUTION_UPDATE_WORDING[mode]
    embed = __import__("discord").Embed(
        title=title,
        description=description.format(emoji=emoji, solution=solution, progress=progress),
    )
    embed.add_field(name="Follow-up", value=follow_up)
    return embed


def build_unsolved_embed(emoji, prev_solution, follow_up):
    """Shared "PUZZLE UNSOLVED" embed formula, completing the set alongside
    build_solved_embed and build_solution_update_embed.

    These two copies had DRIFTED rather than been copied verbatim: the bang
    !unsolve embed had no title at all, interpolated the solution bare (so an
    empty one read "I've unmarked  as the solution"), and folded its sheets note
    into the description, while the dashboard's web_post_unsolved had the title,
    backticks and a Follow-up field. The merged wording keeps the bang's
    "Alright," and takes the rest from the web copy, which already matched the
    sibling embeds on all three counts.

    `prev_solution` is passed in because service.unsolve has already cleared it
    by the time either caller builds the message. It is omitted entirely when
    empty — a puzzle can be unsolved with only partial solutions recorded.
    """
    solution_txt = f" `{prev_solution}`" if prev_solution else ""
    embed = __import__("discord").Embed(
        title="PUZZLE UNSOLVED",
        description=(f"{emoji} Alright, I've unmarked{solution_txt} as the solution. "
                     "You'll get 'em next time!"),
    )
    embed.add_field(name="Follow-up", value=follow_up)
    return embed


def is_backsolve(puzzle) -> bool:
    """True for a solve recorded as a backsolve (the `backsolved` status)."""
    return str(getattr(puzzle, "status", "") or "").lower() == BACKSOLVED_STATUS


def choose_solve_line(puzzle, solver_id=None, picker=None, roll=None) -> str:
    """Choose the line this full solve (or backsolve) of `puzzle` is announced
    with, and keep it on the puzzle so the channel's embed and the dashboard's
    toast show the same one. The pool follows the puzzle's status. `solver_id`
    (a Discord user id) brings in that person's own lines for this kind of
    solve, if config.json lists any (`solve_lines_by_user`: separate lists for
    a solve and for a backsolve), chosen a fixed share of the time
    (solve_lines.PERSONAL_SHARE). `picker` and `roll` are for tests
    (solve_lines.choose_line)."""
    backsolved = is_backsolve(puzzle)
    extra = ()
    if solver_id is not None and str(solver_id).isdigit():
        own = (getattr(config, "solve_lines_by_user", None) or {}).get(int(solver_id)) or {}
        extra = own.get("backsolve" if backsolved else "solve") or ()
    puzzle.solve_line = solve_lines.choose_line(backsolved, extra=extra, picker=picker, roll=roll)
    return puzzle.solve_line


def solve_line(puzzle) -> str:
    """The line this solve is announced with: the one the solve chose
    (PuzzleService), or one chosen now when none was kept."""
    line = getattr(puzzle, "solve_line", None)
    return line if isinstance(line, str) and line else choose_solve_line(puzzle)


def solved_note(puzzle, solver_id=None) -> dict:
    """What a board push says about a puzzle that has just entered solved, for
    the dashboard's toast: the puzzle, the line (the same one the channel's
    embed shows), whether it was a backsolve, and who solved it. `solver_id` is
    the solver's Discord user id when known: their own dashboard skips the
    toast, since the solve they sent already ends with the line."""
    return {
        "puzzle_id": puzzle.id,
        "name": puzzle.name,
        "line": solve_line(puzzle),
        "backsolved": is_backsolve(puzzle),
        "by": getattr(puzzle, "solved_by", None),
        "solver_id": int(solver_id) if solver_id is not None and str(solver_id).isdigit() else None,
    }


# The server's own emoji for a backsolve is looked up by this name each time
# (custom emoji belong to one server, so its id is never stored or written
# here); a server without one gets the standard emoji below.
BACKSOLVED_EMOJI_NAME = BACKSOLVED_STATUS
BACKSOLVED_FALLBACK_EMOJI = "⏪"


def backsolved_emoji(guild) -> str:
    """The guild's custom emoji named "backsolved", as message text, or the
    standard fallback when the guild has none."""
    try:
        for emoji in getattr(guild, "emojis", None) or ():
            if emoji.name == BACKSOLVED_EMOJI_NAME:
                return str(emoji)
    except TypeError:
        pass
    return BACKSOLVED_FALLBACK_EMOJI


def build_solved_embed(emoji, puzzle, follow_up, backsolved_emoji=BACKSOLVED_FALLBACK_EMOJI):
    """Shared "PUZZLE SOLVED!" embed formula (#79: this title/description was
    independently copied in the bang !solve command, web_post_solved_embed, and
    this module's cog-unavailable fallback — a wording/emoji change had to be
    made in three places). Only the Follow-up text is caller-specific (bang vs.
    dashboard copy is deliberately different).

    The opening line varies (solve_line, from the pools in solve_lines.py); a
    backsolve has its own title, pool and emoji. This is the puzzle's own
    channel only: what a fed meta's channel is told stays plain
    (build_feeder_announcement)."""
    discord = __import__("discord")
    backsolved = is_backsolve(puzzle)
    icon = backsolved_emoji if backsolved else ":partying_face:"
    description = f"{emoji} {icon} {solve_line(puzzle)} Marked the solution as `{puzzle.solution}`"
    # "k of n" only for a multi-answer puzzle; a single answer reads as before.
    from bot.core.answers import answer_progress
    progress = answer_progress(puzzle)
    if progress is not None:
        description += f" ({progress})"
    # Who solved it (migration 063): a dashboard solve has no !s message above it.
    solver = getattr(puzzle, "solved_by", None)
    if solver:
        how = "backsolved" if backsolved else "solved"
        description += f"\nMarked {how} by **{discord.utils.escape_markdown(solver)}**"
    embed = discord.Embed(title="PUZZLE BACKSOLVED!" if backsolved else "PUZZLE SOLVED!",
                          description=description)
    embed.add_field(name="Follow-up", value=follow_up)
    return embed


def answer_transition(puzzle, was_solved, mode) -> str:
    """Where an answer write left `puzzle`: "unsolved" (an unsolve), "solved"
    (it entered solved), "reopened" (it left solved, e.g. a count raised above
    its answers) or "updated" (it stayed on the same side)."""
    if mode == "unsolved":
        return "unsolved"
    if puzzle.solved and not was_solved:
        return "solved"
    if was_solved and not puzzle.solved:
        return "reopened"
    return "updated"


def _added_open_parts(puzzle) -> "tuple[str, str]":
    """(new answer, progress) for an answer added to a puzzle still open: the
    answer is the last by position (an add appends), the progress "k of n",
    else "more to come"."""
    from bot.core.answers import answer_progress
    rows = sorted(puzzle.answers or [], key=lambda r: r.position)
    added = rows[-1].answer if rows else (puzzle.solution or "")
    return added, answer_progress(puzzle) or "more to come"


def _count_set_text(puzzle) -> str:
    """The `!answers` reply text: the count SET ("3 answers", a guess keeps its
    "?"), plus how many are in when any are ("3 answers (2 in)")."""
    count = puzzle.expected_answers
    mark = "" if puzzle.expected_answers_confirmed else "?"
    text = f"{count} answer{mark}" if count == 1 else f"{count} answers{mark}"
    have = len(puzzle.answers or [])
    return f"{text} ({have} in)" if have else text


# The embed's Follow-up text, by origin, then by transition or update mode.
# The Discord copy names the command to use next; the dashboard copy says
# where the change came from.
_ANSWER_FOLLOW_UP = {
    "discord": {
        "solved": ("If the solution was entered incorrectly, please use `!update_solution` to "
                   "update it, if the puzzle isn't actually solved at all then use `!unsolve`.  "
                   "\nGive me a sec to tidy up the sheets."),
        "reopened": ("Add the rest with `!partial`, or fix the count with `!answers N`. "
                     "Give me a sec to restore the sheets."),
        "unsolved": "Give me a sec to restore the sheets.",
        "partial": ("If you need to clear the partial solutions then use !unsolve and they "
                    "will all be wiped. "),
        "answers": "Record answers with `!partial`; take one back with `!remove_answer`. ",
        "removed": "Use `!partial` to add an answer back, or `!unsolve` to clear them all. ",
        "added_open": "Use `!remove_answer` to take it back. ",
        "update": ("If the solution was entered incorrectly, please use `!update_solution` to "
                   "update it, if the puzzle isn't actually solved at all then use `!unsolve`. "),
    },
    "dashboard": {
        "solved": "Solved from the dashboard. Tidying up the sheets…",
        "reopened": "Updated from the dashboard. Restoring the sheets…",
        "unsolved": "Unsolved from the dashboard. Restoring the sheets…",
        "update": "Updated from the dashboard.",
    },
}


def _answer_follow_up(origin, key) -> str:
    table = _ANSWER_FOLLOW_UP[origin]
    return table.get(key, table["update"])


def count_lowered_note(puzzle, expected_before, declared_before) -> "Optional[str]":
    """The solved embed's note when a solve lowered a guessed count to the
    answers actually recorded, else None."""
    n = len(puzzle.answers or [])
    if not declared_before and n and expected_before > n:
        return f"Answer count set to {n}."
    return None


def build_answer_embed(emoji, puzzle, transition, mode, origin, *, prev_solution="", note=None,
                       backsolved_emoji=BACKSOLVED_FALLBACK_EMOJI):
    """The one embed answer_written posts for `transition` (answer_transition)."""
    if transition == "solved":
        embed = build_solved_embed(emoji, puzzle, _answer_follow_up(origin, "solved"),
                                   backsolved_emoji=backsolved_emoji)
        if note:
            embed.description = f"{embed.description}\n{note}"
        return embed
    if transition == "unsolved":
        return build_unsolved_embed(emoji, prev_solution, _answer_follow_up(origin, "unsolved"))
    if transition == "reopened":
        from bot.core.answers import answer_progress
        n = len(puzzle.answers or [])
        progress = answer_progress(puzzle) or f"{n} of {puzzle.expected_answers}"
        return build_solution_update_embed("reopened", emoji, progress,
                                           _answer_follow_up(origin, "reopened"))
    progress = ""
    if mode == "add" and not puzzle.solved:
        # Still open below its count: not an extra SOLUTION, and nothing to !unsolve.
        mode = "added_open"
        text, progress = _added_open_parts(puzzle)
    elif mode == "partial":
        # The answer just added (the last), not the whole list.
        text = _added_open_parts(puzzle)[0]
    elif mode == "answers":
        text = _count_set_text(puzzle)
    elif mode == "removed":
        text = puzzle.solution or "(none)"
    else:
        if mode not in _SOLUTION_UPDATE_WORDING:
            mode = "change"   # a "full" that didn't cross the line (defensive)
        text = puzzle.solution
    return build_solution_update_embed(mode, emoji, text, _answer_follow_up(origin, mode),
                                       progress=progress)
