import asyncio
import datetime
import json
import logging

import aiohttp
import discord
from discord.ext import commands

from bot.store import MessageDb, TagGroupJsonDb
from bot.core.channel_relay import is_relay_webhook
from bot.core.mentions import resolve_mentions
from bot.core.message_media import media_root, attachment_relpath, download_attachment
from bot.utils import config
from bot.web import events

logger = logging.getLogger(__name__)

KIND_HUMAN = 0
KIND_THIS_BOT = 1
KIND_OTHER_BOT = 2
KIND_COMMAND = 3

_QUEUE_MAXSIZE = 10000
_REFRESH_SECONDS = 60


class MessageBridge(commands.Cog):
    """Forward-only mirror of hunt channel messages into the web DB: puzzle
    channels, hunts' general channels and groups' general chats.

    Capture is inbound-only (gateway push events), so it makes no REST calls and
    consumes no rate-limit buckets. All DB writes and attachment downloads run on
    a background worker, off the gateway path (mirrors bot/cogs/activity.py).
    """

    def __init__(self, bot):
        self.bot = bot
        self._queue: "asyncio.Queue[dict]" = asyncio.Queue(maxsize=_QUEUE_MAXSIZE)
        self._worker: asyncio.Task | None = None
        self._refresher: asyncio.Task | None = None
        self._session: aiohttp.ClientSession | None = None
        self._puzzle_channels: set[int] = set()
        self._non_puzzle_channels: set[int] = set()  # negative cache for the lazy gate
        # Hunt general channels (hunts.channel_id), mirrored for the chat
        # extension's dashboard view. Kept apart from _puzzle_channels: they are
        # not puzzles, and the first-welcome skip must never apply to them.
        self._hunt_channels: set[int] = set()
        # Groups' general chats (tag_group.chat_channel_id). Like hunt channels:
        # not puzzles, and mirrored from their first message.
        self._group_channels: set[int] = set()
        # channel id -> the lookup in flight for it (see _is_bridged_channel)
        self._lookups: "dict[int, asyncio.Task[None]]" = {}
        self._seen_channels: set[int] = set()  # channels whose first message we've already judged

    async def cog_load(self):
        if not config.web_bridge_enabled:
            logger.info("Message bridge disabled (web.bridge_enabled=false)")
            return
        self._puzzle_channels = await asyncio.to_thread(self._load_puzzle_channels)
        self._hunt_channels = await asyncio.to_thread(self._load_hunt_channels)
        TagGroupJsonDb.on_chat_stored = self._group_channels_add
        self._group_channels |= await asyncio.to_thread(self._load_group_channels)
        self._session = aiohttp.ClientSession()
        self._worker = asyncio.create_task(self._drain(), name="message-bridge-writer")
        self._refresher = asyncio.create_task(self._refresh_loop(), name="message-bridge-refresh")

    async def cog_unload(self):
        if TagGroupJsonDb.on_chat_stored == self._group_channels_add:
            TagGroupJsonDb.on_chat_stored = None
        for task in (self._worker, self._refresher):
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        self._worker = self._refresher = None
        if self._session is not None:
            await self._session.close()
            self._session = None

    # ---- gating -----------------------------------------------------------
    @staticmethod
    def _load_puzzle_channels() -> set[int]:
        # Runs on a background thread (asyncio.to_thread). `bridge_channels_conn` is
        # an alias of `mydb`, whose connections are per-thread, so this never shares
        # a connection with the event loop or with a concurrent lookup on another
        # worker (sharing one across threads once caused a SIGABRT heap corruption).
        from bot.store import bridge_channels_conn
        cur = bridge_channels_conn.dict_cursor()
        try:
            cur.execute("SELECT channel_id FROM puzzles WHERE channel_id IS NOT NULL")
            rows = cur.fetchall() or []
        finally:
            cur.close()
        return {int(r["channel_id"]) for r in rows}

    @staticmethod
    def _load_hunt_channels() -> set[int]:
        # Same connection handling as _load_puzzle_channels (see there).
        from bot.store import bridge_channels_conn
        cur = bridge_channels_conn.dict_cursor()
        try:
            cur.execute("SELECT channel_id FROM hunts WHERE channel_id IS NOT NULL "
                        "AND channel_id <> 0")
            rows = cur.fetchall() or []
        finally:
            cur.close()
        return {int(r["channel_id"]) for r in rows}

    @staticmethod
    def _load_group_channels() -> set[int]:
        # Same connection handling as _load_puzzle_channels (see there).
        from bot.store import bridge_channels_conn
        cur = bridge_channels_conn.dict_cursor()
        try:
            cur.execute("SELECT chat_channel_id FROM tag_group "
                        "WHERE chat_channel_id IS NOT NULL AND chat_channel_id <> 0")
            rows = cur.fetchall() or []
        finally:
            cur.close()
        return {int(r["chat_channel_id"]) for r in rows}

    def _group_channels_add(self, channel_id: int) -> None:
        self._group_channels.add(int(channel_id))

    async def _refresh_loop(self):
        while True:
            await asyncio.sleep(_REFRESH_SECONDS)
            try:
                self._puzzle_channels = await asyncio.to_thread(self._load_puzzle_channels)
                self._hunt_channels = await asyncio.to_thread(self._load_hunt_channels)
                self._group_channels = await asyncio.to_thread(self._load_group_channels)
                self._non_puzzle_channels.clear()  # drop stale negatives so conversions re-check
            except Exception:
                logger.exception("Failed to refresh bridge puzzle-channel set")

    @staticmethod
    def _lookup_puzzle_channel(channel_id: int) -> bool:
        # See _load_puzzle_channels above: per-thread connection.
        from bot.store import bridge_channels_conn
        cur = bridge_channels_conn.dict_cursor()
        try:
            cur.execute("SELECT 1 FROM puzzles WHERE channel_id=%s LIMIT 1", (channel_id,))
            return cur.fetchone() is not None
        finally:
            cur.close()

    @staticmethod
    def _lookup_hunt_channel(channel_id: int) -> bool:
        # See _load_puzzle_channels above: per-thread connection.
        from bot.store import bridge_channels_conn
        cur = bridge_channels_conn.dict_cursor()
        try:
            cur.execute("SELECT 1 FROM hunts WHERE channel_id=%s LIMIT 1", (channel_id,))
            return cur.fetchone() is not None
        finally:
            cur.close()

    @staticmethod
    def _lookup_group_channel(channel_id: int) -> bool:
        # See _load_puzzle_channels above: per-thread connection.
        from bot.store import bridge_channels_conn
        cur = bridge_channels_conn.dict_cursor()
        try:
            cur.execute("SELECT 1 FROM tag_group WHERE chat_channel_id=%s LIMIT 1",
                        (channel_id,))
            return cur.fetchone() is not None
        finally:
            cur.close()

    def _is_listed(self, channel_id: int) -> bool:
        return (channel_id in self._puzzle_channels
                or channel_id in self._hunt_channels
                or channel_id in self._group_channels)

    async def _is_bridged_channel(self, channel_id: int) -> bool:
        """A puzzle channel, a hunt's general channel or a group's general chat.
        All are captured on their first message: one made a moment ago is not in
        its set until the next refresh, so it is looked up here. The negative
        cache (cleared on refresh) keeps an unrelated channel to one lookup of
        each kind per refresh, and the sets are checked first, so what the
        refresh or a newly recorded chat adds wins over a stale negative.
        Messages arriving during a lookup wait for it rather than take its
        unfinished answer; if it fails, each looks once for itself, so a
        database error costs only the message that hit it."""
        if self._is_listed(channel_id):
            return True
        if channel_id in self._non_puzzle_channels:
            return False
        lookup = self._lookups.get(channel_id)
        if lookup is None:
            lookup = asyncio.create_task(self._look_up_channel(channel_id))
            self._lookups[channel_id] = lookup
            lookup.add_done_callback(lambda _: self._lookups.pop(channel_id, None))
            await asyncio.shield(lookup)
        else:
            try:
                await asyncio.shield(lookup)
            except Exception:   # reported by the message that started it
                await self._look_up_channel(channel_id)
        return self._is_listed(channel_id)

    async def _look_up_channel(self, channel_id: int) -> None:
        """Add *channel_id* to the set it belongs in, else to the negative cache."""
        if await asyncio.to_thread(self._lookup_puzzle_channel, channel_id):
            self._puzzle_channels.add(channel_id)
        elif await asyncio.to_thread(self._lookup_hunt_channel, channel_id):
            self._hunt_channels.add(channel_id)
        elif await asyncio.to_thread(self._lookup_group_channel, channel_id):
            self._group_channels.add(channel_id)
        else:
            self._non_puzzle_channels.add(channel_id)

    def _kind_for(self, message: discord.Message) -> int:
        if message.author.id == self.bot.application_id:
            return KIND_THIS_BOT
        # Dashboard replies posted through our relay webhook are people, not bots.
        if is_relay_webhook(message.webhook_id):
            return KIND_HUMAN
        if message.author.bot:
            return KIND_OTHER_BOT
        if message.content.startswith("!"):
            return KIND_COMMAND
        return KIND_HUMAN

    # ---- listeners --------------------------------------------------------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if self._worker is None:
            return  # bridge disabled / not started — stay inert
        if message.guild is None:
            return
        if not await self._is_bridged_channel(message.channel.id):
            return
        author_name = (getattr(message.author, "display_name", None) or message.author.name)[:255]
        avatar = getattr(getattr(message.author, "display_avatar", None), "url", None)
        resolve = _mention_resolver(
            message.guild,
            {u.id: getattr(u, "display_name", None) or u.name for u in message.mentions},
            {r.id: r.name for r in message.role_mentions})
        rec = {
            "op": "insert",
            "id": message.id,
            "channel_id": message.channel.id,
            "guild_id": message.guild.id,
            "author_id": message.author.id,
            "author_name": author_name,
            "author_avatar": avatar,
            "kind": self._kind_for(message),
            "content": resolve(message.content or ""),
            "embeds": _embeds_json([e.to_dict() for e in message.embeds], resolve),
            "reference_id": (message.reference.message_id if message.reference else None),
            "created_at": message.created_at.replace(tzinfo=None),
            "attachments": [
                {"id": a.id, "filename": a.filename, "content_type": a.content_type,
                 "size": a.size, "url": a.url}
                for a in message.attachments
            ],
        }
        self._enqueue(rec)

    @commands.Cog.listener()
    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent):
        if self._worker is None:
            return  # bridge disabled / not started — stay inert
        content = (payload.data or {}).get("content")
        if content is None:
            return  # embed-only / non-content edit
        edited = (payload.data or {}).get("edited_timestamp")
        data = payload.data or {}
        guild = self.bot.get_guild(payload.guild_id) if payload.guild_id else None
        resolve = _mention_resolver(guild, _payload_user_names(data.get("mentions")), {})
        rec = {"op": "edit", "id": payload.message_id,
               "channel_id": payload.channel_id, "guild_id": payload.guild_id,
               "content": resolve(content), "edited_at": _parse_iso(edited)}
        if "embeds" in data:  # only rewrite embeds when the payload actually carries them
            rec["embeds"] = _embeds_json(data["embeds"], resolve)
        self._enqueue(rec)

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        if self._worker is None:
            return  # bridge disabled / not started — stay inert
        # No channel gate: if the id isn't ours the delete is a harmless no-op; if
        # it is, privacy requires purging it regardless of channel state.
        self._enqueue({"op": "delete", "id": payload.message_id,
                       "channel_id": payload.channel_id, "guild_id": payload.guild_id})

    def _enqueue(self, rec: dict):
        try:
            self._queue.put_nowait(rec)
        except asyncio.QueueFull:
            logger.warning("Message bridge queue full; dropping a record")

    # ---- worker -----------------------------------------------------------
    async def _drain(self):
        while True:
            rec = await self._queue.get()
            try:
                await self._handle(rec)
            except Exception:
                logger.exception("Bridge worker failed on %r", rec.get("op"))
            finally:
                self._queue.task_done()

    @staticmethod
    def _message_payload(rec: dict) -> dict:
        return {
            "id": str(rec["id"]),
            "author_id": str(rec["author_id"]),
            "author_name": rec["author_name"],
            "author_avatar": rec["author_avatar"],
            "kind": rec["kind"],
            "content": rec["content"],
            "reference_id": (str(rec["reference_id"]) if rec.get("reference_id") else None),
            "created_at": rec["created_at"].isoformat() if hasattr(rec["created_at"], "isoformat") else str(rec["created_at"]),
            "edited_at": None,
            "embeds": json.loads(rec["embeds"]) if rec.get("embeds") else [],
            "attachments": [],  # attachments arrive via a board refresh / reopen; live text is the priority
        }

    def _publish(self, event: dict):
        try:
            events.publish(event)
        except Exception:
            logger.exception("Bridge failed to publish %s", event.get("type"))

    async def _is_first_welcome(self, rec: dict) -> bool:
        """True when this insert is the channel's initial welcome/info embed, which
        we deliberately exclude. It is always the first post to a brand-new puzzle
        channel: a bot, embed-only, empty-text message in a channel with nothing
        stored yet. The in-memory guard means skipping it (which leaves the DB
        empty) doesn't re-trigger on the next bot embed; the DB check keeps it from
        swallowing a real message after a restart."""
        cid = rec["channel_id"]
        if cid in self._hunt_channels or cid in self._group_channels:
            return False  # these can have history: their first bot embed is real
        if cid in self._seen_channels:
            return False
        self._seen_channels.add(cid)
        is_bot = rec["kind"] in (KIND_THIS_BOT, KIND_OTHER_BOT)
        if not is_bot or rec.get("content") or not rec.get("embeds"):
            return False
        return not await asyncio.to_thread(MessageDb.channel_has_messages, cid)

    async def _handle(self, rec: dict):
        op = rec["op"]
        if op == "insert":
            if await self._is_first_welcome(rec):
                return  # swallow the initial welcome/info embed
            await asyncio.to_thread(
                MessageDb.write,
                id=rec["id"], channel_id=rec["channel_id"], guild_id=rec["guild_id"],
                author_id=rec["author_id"], author_name=rec["author_name"],
                author_avatar=rec["author_avatar"], kind=rec["kind"],
                content=rec["content"], reference_id=rec["reference_id"],
                created_at=rec["created_at"], embeds=rec.get("embeds"),
            )
            for att in rec["attachments"]:
                await self._store_attachment(rec, att)
            self._publish({"type": "message", "channel_id": str(rec["channel_id"]),
                           "guild_id": rec["guild_id"], "message": self._message_payload(rec)})
        elif op == "edit":
            if "embeds" in rec:
                await asyncio.to_thread(MessageDb.mark_edited, rec["id"], rec["content"],
                                        rec["edited_at"], rec["embeds"])
            else:
                await asyncio.to_thread(MessageDb.mark_edited, rec["id"], rec["content"], rec["edited_at"])
            msg = {"id": str(rec["id"]), "content": rec["content"]}
            if "embeds" in rec:
                msg["embeds"] = json.loads(rec["embeds"]) if rec["embeds"] else []
            self._publish({"type": "message_edit",
                           "channel_id": str(rec["channel_id"]) if rec.get("channel_id") else None,
                           "guild_id": rec.get("guild_id"),
                           "message": msg})
        elif op == "delete":
            paths = await asyncio.to_thread(MessageDb.delete_message, rec["id"])
            for rel in paths:
                try:
                    (media_root() / rel).unlink(missing_ok=True)
                except Exception:
                    logger.exception("Failed to unlink attachment bytes %s", rel)
            self._publish({"type": "message_delete",
                           "channel_id": str(rec.get("channel_id")) if rec.get("channel_id") else None,
                           "guild_id": rec.get("guild_id"), "message_id": str(rec["id"])})

    async def _store_attachment(self, rec: dict, att: dict):
        await asyncio.to_thread(
            MessageDb.add_attachment,
            id=att["id"], message_id=rec["id"], filename=att["filename"],
            content_type=att["content_type"], size=att["size"], source_url=att["url"],
        )
        rel = attachment_relpath(rec["guild_id"], rec["channel_id"], att["id"], att["filename"])
        dest = media_root() / rel
        assert self._session is not None
        ok = await download_attachment(self._session, att["url"], dest, config.web_attachment_max_bytes)
        await asyncio.to_thread(MessageDb.set_attachment_local, att["id"], rel if ok else None, 1 if ok else 2)


def _mention_resolver(guild, users: dict, roles: dict):
    """A text -> text function naming the user/role mentions in a message.

    *users* / *roles* are the names the message itself carries (its mention
    objects, or a raw edit payload's); anything else (an embed's mentions, which
    Discord does not list) falls back to the guild cache."""
    def user_name(uid):
        if users.get(uid):
            return users[uid]
        member = guild.get_member(uid) if guild is not None else None
        return getattr(member, "display_name", None)

    def role_name(rid):
        if roles.get(rid):
            return roles[rid]
        role = guild.get_role(rid) if guild is not None else None
        return getattr(role, "name", None)

    return lambda text: resolve_mentions(text, user_name, role_name)


def _payload_user_names(mentions) -> dict:
    """{user id: display name} from a gateway payload's ``mentions`` list: the
    server nickname, else the global display name, else the username."""
    out = {}
    for u in mentions or []:
        if not isinstance(u, dict) or not u.get("id"):
            continue
        name = (u.get("member") or {}).get("nick") or u.get("global_name") or u.get("username")
        if name:
            out[int(u["id"])] = name
    return out


def _normalize_embeds(raw_embeds, resolve=lambda text: text) -> list[dict]:
    """Reduce Discord embed dicts to the stable subset the viewer renders.

    Accepts the output of ``discord.Embed.to_dict()`` (live send path) or the raw
    embed dicts from a gateway MESSAGE_UPDATE payload — both share the Discord
    embed schema. Returns a list of ``{title, description, url, color, fields,
    footer}`` dicts (missing keys omitted). *resolve* names the user/role
    mentions in the text parts (see ``_mention_resolver``)."""
    out: list[dict] = []
    for e in raw_embeds or []:
        if not isinstance(e, dict):
            continue
        norm: dict = {}
        for key in ("title", "description", "url", "color"):
            if e.get(key) is not None:
                norm[key] = resolve(e[key]) if key in ("title", "description") else e[key]
        fields = [
            {"name": resolve(f.get("name", "")), "value": resolve(f.get("value", "")),
             "inline": bool(f.get("inline", False))}
            for f in (e.get("fields") or []) if isinstance(f, dict)
        ]
        if fields:
            norm["fields"] = fields
        footer = e.get("footer")
        if isinstance(footer, dict) and footer.get("text"):
            norm["footer"] = resolve(footer["text"])
        if norm:
            out.append(norm)
    return out


def _embeds_json(raw_embeds, resolve=lambda text: text) -> str | None:
    """Normalized embeds as a JSON string for storage, or None when empty."""
    norm = _normalize_embeds(raw_embeds, resolve)
    return json.dumps(norm) if norm else None


def _parse_iso(value):
    if not value:
        return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).replace(microsecond=0)
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:
        return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).replace(microsecond=0)


async def setup(bot):
    await bot.add_cog(MessageBridge(bot))
