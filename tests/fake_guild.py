"""A Discord server and the tables that point at it, in memory.

For tests that drive the REAL bot.core.category_layout and bot.core.group_chat
through a service call: channels sit in categories, move, fail to move and are
deleted, and a deleted category leaves its channels behind with no category (as
Discord does). Every request yields to the loop once, as a real one would.

`FakeGuild.lag` delays what the bot's cache shows: a request that moves a
channel returns at once, and `channel.category_id`, `channel.position` and
`category.channels` go on showing the old place until the gateway event arrives,
`lag` seconds later. `FakeChannel.really_in` is where the channel is on the
server. `edit(position=...)` renumbers every channel of the server from that
cache, as discord.py does (abc.GuildChannel._move).
"""
import asyncio
from contextlib import ExitStack, contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from bot.core import category_layout
from bot.core.discord_channels import SOLVE_DIVIDER
from bot.core.given import given_key
from bot.core.puzzle_service import PuzzleService
from bot.store.tag_group_category_data import (ROLE_SOLVED, ROLE_UNSOLVED,
                                               TagGroupCategoryData)
from tests.conftest import make_hunt, make_puzzle, make_round

BOT_ID = 999


class Refused(Exception):
    """Discord said no."""


class FakeMessage:
    def __init__(self, author_id, id=1):
        self.id = id
        self.author = MagicMock(id=author_id)


class FakeChannel:
    def __init__(self, guild, id, name, category, position):
        self.guild, self.id, self.name = guild, id, name
        self.category_id = category.id if category is not None else None     # the cache
        self.really_in = self.category_id
        self.position = position
        self.type = discord.ChannelType.text
        self.mention = f"<#{id}>"
        self.messages = []           # author ids, oldest first
        self.unreadable = False
        self.on_history = None       # called each time the history has been read

    @property
    def category(self):
        return next((c for c in self.guild.categories if c.id == self.category_id), None)

    def put_in(self, category_id):
        """Move it on the server; the cache follows after the guild's lag."""
        self.really_in = category_id

        def show():
            self.category_id = category_id
        self.guild.event(show)

    def put_at(self, position):
        """The same for its position."""
        def show():
            self.position = position
        self.guild.event(show)

    def history(self, limit=None):
        async def read():
            if self.unreadable:
                raise Refused("history")
            for author_id in reversed(list(self.messages)):
                yield FakeMessage(author_id)
            if self.on_history is not None:
                self.on_history()
        return read()

    async def edit(self, **changes):
        await self.guild.request()
        if "category" in changes:
            if self.id in self.guild.stuck:
                raise Refused(f"move of {self.name}")
            self.guild.moves.append((self.id, changes["category"].id))
            self.put_in(changes["category"].id)
        if "position" in changes:
            everyone = sorted((c for c in self.guild.channels if c is not self),
                              key=lambda c: c.position)
            at = next((i for i, c in enumerate(everyone)
                       if c.position >= changes["position"]), len(everyone))
            everyone.insert(at, self)
            for i, c in enumerate(everyone):
                c.put_at(i)
        if "name" in changes:
            self.name = changes["name"]

    async def delete(self, *, reason=None):
        await self.guild.request()
        if self.id in self.guild.undeletable:
            raise Refused(f"delete of {self.name}")
        self.guild.channels.remove(self)


class FakeCategory:
    def __init__(self, guild, id, name):
        self.guild, self.id, self.name, self.position = guild, id, name, 0

    @property
    def channels(self):
        return sorted((c for c in self.guild.channels if c.category_id == self.id),
                      key=lambda c: (c.position, c.id))

    text_channels = channels

    async def edit(self, **changes):
        await self.guild.request()

    async def clone(self, *, name):
        await self.guild.request()
        return self.guild.category(name)

    async def delete(self, *, reason=None):
        await self.guild.request()
        for ch in self.guild.channels:
            if ch.really_in == self.id:
                ch.put_in(None)
        self.guild.categories.remove(self)


class FakeGuild:
    id = 1

    def __init__(self):
        self.categories, self.channels = [], []
        self.stuck = set()           # channel ids whose moves fail
        self.undeletable = set()     # channel ids whose delete fails
        self.moves = []              # (channel id, category id), in order
        self.lag = 0                 # seconds the cache is behind a move
        self.unlistable = False      # fetch_channels fails
        self._events = 0             # moves the cache does not show yet
        self._next = 5000
        self._state = MagicMock()
        self._state.http.bulk_channel_update = self._bulk_channel_update

    async def request(self):
        await asyncio.sleep(0)

    def event(self, show):
        """Run *show*, which updates the cache, once the event has come in."""
        if not self.lag:
            show()
            return
        self._events += 1

        def arrive():
            self._events -= 1
            show()
        asyncio.get_running_loop().call_later(self.lag, arrive)

    def _id(self):
        self._next += 1
        return self._next

    def category(self, name, id=None):
        made = FakeCategory(self, id or self._id(), name)
        self.categories.append(made)
        return made

    def channel(self, name, category, id=None):
        position = max((c.position for c in category.channels), default=-1) + 1
        made = FakeChannel(self, id or self._id(), name, category, position)
        self.channels.append(made)
        return made

    async def create_text_channel(self, name, *, category=None, position=None, **_kw):
        await self.request()
        made = self.channel(name, category)
        if position is not None:
            made.position = position
        return made

    def get_channel(self, id):
        return next((c for c in self.channels if c.id == id), None)

    get_channel_or_thread = get_channel

    async def fetch_channel(self, id):
        await self.request()
        channel = self.get_channel(id)
        if channel is not None:
            return MagicMock(id=id, category_id=channel.really_in)
        raise discord.NotFound(MagicMock(status=404, reason="gone"), "gone")

    async def fetch_channels(self):
        """The server's own list, never behind."""
        await self.request()
        if self.unlistable:
            raise Refused("list channels")
        return [MagicMock(id=c.id, category_id=c.really_in) for c in self.channels]

    async def _bulk_channel_update(self, guild_id, payload, *, reason=None):
        await self.request()
        arriving = [e for e in payload if "parent_id" in e]
        assert len(arriving) <= 1, "Discord moves one channel per request"
        if any(e["id"] in self.stuck for e in arriving):
            raise Refused("bulk move")
        for e in payload:
            ch = self.get_channel(e["id"])
            assert ch is not None, f"channel {e['id']} is gone"
            ch.put_at(e["position"])
            if "parent_id" in e:
                self.moves.append((ch.id, e["parent_id"]))
                ch.put_in(e["parent_id"])


class RowDao:
    """tag_group_category / hunt_category."""

    def __init__(self):
        self.rows = []

    def get_for_group(self, group_id):
        return [r for r in self.rows if r.group_id == group_id]

    def get_by_category(self, category_id):
        return next((r for r in self.rows if r.category_id == category_id), None)

    def delete(self, row_id):
        self.rows = [r for r in self.rows if r.id != row_id]

    def delete_for_group(self, group_id):
        self.rows = [r for r in self.rows if r.group_id != group_id]

    def make_row(self, owner_id, category_id, role, seq):
        return TagGroupCategoryData(group_id=owner_id, category_id=category_id,
                                    role=role, seq=seq)

    def commit(self, row):
        row.id = max((r.id for r in self.rows), default=0) + 1
        self.rows.append(row)


class GroupDao(MagicMock):
    """tag_group: only what a test's stored groups can answer."""

    def fill(self, groups, puzzles, rows):
        self.groups = groups

        def find(**kw):
            (attr, value), = kw.items()
            return next((g for g in groups if getattr(g, attr) == value), None)

        def delete(group_id):
            groups[:] = [g for g in groups if g.id != group_id]
            rows.delete_for_group(group_id)
            for p in puzzles:
                p.tag_edges.pop(group_id, None)
                p.tags = [t for t in p.tags if t != group_id]

        def set_chat(group_id, channel_id):
            find(id=group_id).chat_channel_id = channel_id or 0
        self.get_by_attr.side_effect = find
        self.get_all.side_effect = lambda hunt_id: list(groups)
        self.delete.side_effect = delete
        self.set_chat_channel.side_effect = set_chat
        self.get_by_chat_channel.side_effect = lambda cid: find(chat_channel_id=cid)
        self.get_chat_owners.side_effect = lambda ids: {
            g.chat_channel_id: g.id for g in groups if g.chat_channel_id in set(ids)}
        self.get_minimeta_group.return_value = None
        self.groups_of_file.return_value = []
        return self


class PuzzleDao(MagicMock):
    def fill(self, puzzles):
        def find(**kw):
            (attr, value), = kw.items()
            return next((p for p in puzzles if getattr(p, attr) == value), None)

        def delete(puzzle_id):
            puzzles[:] = [p for p in puzzles if p.id != puzzle_id]
        self.get_by_attr.side_effect = find
        self.get_all_from_tag_group.side_effect = lambda gid: [p for p in puzzles if gid in p.tags]
        # The column collation ignores case and accents; given_key does the same here.
        self.find_in_group_by_names.side_effect = lambda gid, names: [
            p for p in puzzles if gid in p.tags
            and given_key(p.name) in {given_key(n) for n in names}]
        self.get_all_from_hunt.side_effect = lambda hunt_id: list(puzzles)
        self.get_minis.return_value = []
        def solved_by_channel(ids):
            wanted = set(ids)     # read once: the caller may pass a generator
            return {p.channel_id: p.solved for p in puzzles if p.channel_id in wanted}
        self.get_solved_by_channel_ids.side_effect = solved_by_channel
        self.delete.side_effect = delete
        return self


class World:
    """One server, its tables, and a service over both."""

    def __init__(self):
        self.guild = FakeGuild()
        self.groups, self.puzzles = [], []
        self.group_rows, self.hunt_rows = RowDao(), RowDao()
        self.group_db = GroupDao().fill(self.groups, self.puzzles, self.group_rows)
        self.puzzle_db = PuzzleDao().fill(self.puzzles)
        self.hunt_db = MagicMock()
        self.hunt_db.get_by_attr.return_value = None
        self.hunt_db.recorded_channel_ids.side_effect = lambda ids: {
            cid for cid in ids if cid in (self.hunt.channel_id, self.hunt.voice_channel_id)}
        self.notifier = AsyncMock()
        bot = MagicMock()
        bot.get_cog.return_value = None
        bot.user.id = BOT_ID
        self.svc = PuzzleService(bot, notifier=self.notifier)
        self.general = self.guild.category("General")
        lobby = self.guild.channel("general", self.general)
        self.guild.channel(SOLVE_DIVIDER, self.general)
        self.hunt = make_hunt(category_id=self.general.id, channel_id=lobby.id)

    def group(self, id, name, *, home=None, posts=(), chat=True):
        """A group with a target. *home* None: a category of its own, with its
        chat, its target's channel and a solved line. A category: the group is
        folded into it, its chat too. *posts*: who has written in the chat."""
        own = home is None
        category = self.guild.category(name) if own else home
        group = make_round(id=id, name=name, target_puzzle_id=id * 10)
        group.type = "Metapuzzle"
        chat_channel = None
        if chat:
            chat_channel = self.guild.channel(f"{name.lower()}-general", category, id=id * 100)
            chat_channel.messages = [BOT_ID, *posts]
            group.chat_channel_id = chat_channel.id
        target = self.puzzle(id * 10, name, category, {id: "target"})
        target.is_target = True
        group.category_id = category.id if own else target.channel_id
        if own:
            self.guild.channel(SOLVE_DIVIDER, category)
        self.groups.append(group)
        return group

    def group_row(self, id, name, *, category, chat):
        """A plain group: no target. *category* None: it has none of its own."""
        group = make_round(id=id, name=name, target_puzzle_id=0)
        group.type = "Group"
        group.category_id = category.id if category is not None else 0
        group.chat_channel_id = chat.id if chat is not None else 0
        self.groups.append(group)
        return group

    def puzzle(self, id, name, category, edges):
        """A puzzle whose channel sits in *category*, last above the solved line."""
        channel = self.guild.channel(name.lower(), category)
        line = next((c for c in category.channels if c.name == SOLVE_DIVIDER), None)
        if line is not None:
            line.position, channel.position = channel.position, line.position
        puzzle = make_puzzle(id=id, name=name, channel_id=channel.id)
        for group_id, edge in edges.items():
            puzzle.add_edge(group_id, edge)
        self.puzzles.append(puzzle)
        return puzzle

    def category_of(self, channel_id):
        """The name of the category it is really in, or None."""
        channel = self.guild.get_channel(channel_id)
        return next((c.name for c in self.guild.categories if c.id == channel.really_in), None)

    def names_in(self, name):
        """The channel names of the category called *name*, in order."""
        category = next(c for c in self.guild.categories if c.name == name)
        return [c.name for c in category.channels]

    def split(self, group):
        """Record *group* as split, with an empty solved category; returns it."""
        self.group_rows.commit(self.group_rows.make_row(
            group.id, group.category_id, ROLE_UNSOLVED, 0))
        solved = self.guild.category(f"{group.name} — solved")
        self.group_rows.commit(self.group_rows.make_row(
            group.id, solved.id, ROLE_SOLVED, 0))
        primary = next(c for c in self.guild.categories if c.id == group.category_id)
        for ch in primary.channels:
            if ch.name == SOLVE_DIVIDER:
                self.guild.channels.remove(ch)
        return solved

    async def settle(self):
        """Let every background consolidation finish, and the cache catch up."""
        while category_layout._pending_consolidations or self.guild._events:
            await asyncio.gather(*category_layout._pending_consolidations)
            await asyncio.sleep(self.guild.lag)

    @contextmanager
    def patched(self):
        """The service, group_chat and category_layout over this world's tables."""
        with ExitStack() as stack:
            def put(target, new=None):
                stack.enter_context(patch(target, new if new is not None else MagicMock()))
            for module in ("bot.core.puzzle_service", "bot.core.group_chat", "bot.store"):
                put(f"{module}.TagGroupJsonDb", self.group_db)
                put(f"{module}.PuzzleJsonDb", self.puzzle_db)
                put(f"{module}.HuntJsonDb", self.hunt_db)
            for module in ("bot.core.puzzle_service", "bot.store"):
                put(f"{module}.TagGroupCategoryDb", self.group_rows)
                put(f"{module}.HuntCategoryDb", self.hunt_rows)
            for name in ("EvidenceJsonDb", "RollupsJsonDb", "SheetsJsonDb"):
                put(f"bot.core.puzzle_service.{name}")
            put("bot.core.puzzle_service.voice.delete_puzzle_voice_now", AsyncMock())
            put("bot.core.category_layout.layout_lock", asyncio.Lock())
            put("bot.core.category_layout._DIVIDER_WAIT_DELAY", 0.001)
            stack.enter_context(patch.object(PuzzleService, "_MOVE_WAIT_DELAY", 0.001))
            for name in ("_refresh_channel_glyph", "refresh_header_links",
                         "_demote_tab_if_promoted", "_refresh_parent_rollup_safe"):
                stack.enter_context(patch.object(self.svc, name, AsyncMock()))
            yield self


# --- the Puzzles cog over a World --------------------------------------------


def _channel_type(w, channel_id):
    """GuildSettingsDb.get_channel_type over the world's tables, same precedence."""
    if any(p.channel_id == channel_id for p in w.puzzles):
        return "Puzzle"
    if channel_id in (w.hunt.channel_id, w.hunt.category_id):
        return "Hunt"
    if any(channel_id in (g.category_id, g.chat_channel_id) for g in w.groups):
        return "Group"
    return None


@contextmanager
def puzzles_cog(w, *, hunts=()):
    """The real Puzzles cog over *w*'s tables, its service the World's.
    *hunts*: further hunts besides the World's own."""
    from bot.cogs.puzzles import Puzzles

    every = [w.hunt, *hunts]
    w.hunt_db.get_by_attr.side_effect = lambda **kw: next(
        (h for h in every if all(getattr(h, a) == v for a, v in kw.items())), None)
    w.group_db.check_duplicates_in_hunt.return_value = False
    w.puzzle_db.check_duplicates_in_hunt.return_value = False
    settings = MagicMock()
    settings.get_channel_type.side_effect = lambda cid: _channel_type(w, cid)
    bot = MagicMock()
    bot.get_cog.return_value = None
    bot.user.id = BOT_ID
    bot.get_channel.side_effect = w.guild.get_channel
    with w.patched(), ExitStack() as stack:
        for name, new in (("TagGroupJsonDb", w.group_db), ("PuzzleJsonDb", w.puzzle_db),
                          ("HuntJsonDb", w.hunt_db), ("TagGroupCategoryDb", w.group_rows),
                          ("HuntCategoryDb", w.hunt_rows), ("GuildSettingsDb", settings)):
            stack.enter_context(patch(f"bot.cogs.puzzles.{name}", new))
        cog = Puzzles(bot)
        cog.service = w.svc
        yield cog


async def typed_in(w, cog, channel):
    """A command context for *channel*, after the cog's real before-invoke."""
    ctx = MagicMock()
    ctx.guild, ctx.channel, ctx.interaction = w.guild, channel, None
    ctx.message.id = w.guild._id()
    ctx.send = AsyncMock()
    channel.send = AsyncMock()
    await cog.cog_before_invoke(ctx)
    return ctx


def replies(ctx):
    calls = [*ctx.send.await_args_list, *ctx.channel.send.await_args_list]
    return [c.args[0] for c in calls if c.args]
