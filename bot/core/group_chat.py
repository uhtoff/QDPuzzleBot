"""A group's general chat (``<group>-general``).

The id stored on the group (``TagGroupData.chat_channel_id``) is the only record
of which channel is the chat. The name rules in find_existing are for adopting
the chats of groups made before the id was stored, and nothing else.
"""
import logging
import re
from collections.abc import Set as AbstractSet

import discord

from bot.core import category_layout
from bot.core.discord_channels import (
    DELETE_REASON, SOLVE_DIVIDER, clean_channel_name, free_suffixed_name, text_channel_named,
)
from bot.store import HuntJsonDb, PuzzleJsonDb, TagGroupJsonDb

logger = logging.getLogger(__name__)

_SUFFIX = "-general"


def chat_name(group_name: str) -> str:
    """``<group>-general``, within Discord's 100 characters (the group's part
    is trimmed, never the suffix)."""
    base = clean_channel_name(group_name)[:100 - len(_SUFFIX)].rstrip("-")
    return f"{base}{_SUFFIX}"


def channel(guild, group) -> "discord.TextChannel | None":
    """*group*'s chat: the stored channel, or None when nothing is stored or the
    channel has gone."""
    channel_id = getattr(group, "chat_channel_id", 0)
    return guild.get_channel(channel_id) if channel_id else None


def channel_id(guild, group) -> "int | None":
    """The id of *group*'s chat, or None when it has none."""
    chat = channel(guild, group)
    return chat.id if chat is not None else None


def new_name(category, group_name: str) -> str:
    """The name a chat made now in *category* takes."""
    name = chat_name(group_name)
    if text_channel_named(category, name) is not None:
        name = free_suffixed_name(category, name)
    return name


def name_for(chat, group_name: str, category=None) -> str:
    """The name *chat* should have, in the category it sits in (or *category*,
    the one it is going to), as the chat of a group called *group_name*: its
    current name if that is already right, which a numbered one is while
    another channel holds the plain name."""
    want = chat_name(group_name)
    category = category or getattr(chat, "category", None)
    if text_channel_named(category, want, exclude_id=chat.id) is None:
        return want
    number = re.search(r"-\d+$", chat.name)
    # As free_suffixed_name builds it: the base is trimmed to fit the number.
    if number and chat.name == want[:100 - len(number[0])] + number[0]:
        return chat.name
    return free_suffixed_name(category, want)


async def make(guild, group, category, *, position: "int | None" = None):
    """Create *group*'s chat in *category* and record it. Always a new channel:
    one already called the same may be a puzzle's. No overwrites are given, so
    it is gated as its category is."""
    name = new_name(category, group.name)
    options = {} if position is None else {"position": position}
    made = await guild.create_text_channel(name, category=category, **options)
    try:
        TagGroupJsonDb.set_chat_channel(group.id, made.id)
    except Exception:
        # Unrecorded, nothing would ever find it again.
        try:
            await made.delete(reason=DELETE_REASON)
        except Exception:
            logger.exception("could not delete the unrecorded chat channel %s", made.id)
        raise
    group.chat_channel_id = made.id
    return made


def other_groups_chats(category, group) -> list:
    """The chats in *category* that belong to any group but *group*: chats people
    had used when their group was folded in here. Whatever takes the category
    away moves these out first."""
    chats = []
    for ch in category.text_channels:
        owner = TagGroupJsonDb.get_by_chat_channel(ch.id)
        if owner is not None and owner.id != group.id:
            chats.append(ch)
    return chats


def _unowned(channels, group) -> list:
    """Those of *channels* that could be *group*'s chat: not the solved divider,
    and not a puzzle's, the hunt's general, or another group's chat or home. A
    channel is never both a puzzle's and a group's chat."""
    candidates = [ch for ch in channels if ch.name != SOLVE_DIVIDER]
    if not candidates:
        return []
    puzzle_channels = PuzzleJsonDb.get_solved_by_channel_ids(ch.id for ch in candidates)

    def owned_elsewhere(channel_id):
        if HuntJsonDb.get_by_attr(channel_id=channel_id) is not None:
            return True
        owners = (TagGroupJsonDb.get_by_chat_channel(channel_id),
                  TagGroupJsonDb.get_by_attr(category_id=channel_id))
        return any(owner is not None and owner.id != group.id for owner in owners)

    return [ch for ch in candidates
            if ch.id not in puzzle_channels and not owned_elsewhere(ch.id)]


def spare_channels(guild, group, taken: "AbstractSet[int]" = frozenset()) -> list:
    """The channels of *group*'s own category that belong to nothing else and
    are not in *taken*. For a plain group with no chat, one of them may be it."""
    primary = category_layout.primary_category(guild, group)
    if primary is None:
        return []
    return [ch for ch in _unowned(primary.text_channels, group) if ch.id not in taken]


def find_existing(guild, group, taken: "AbstractSet[int]" = frozenset()) -> "discord.TextChannel | None":
    """The chat of a group made before chats were stored, by the old name rules.
    For adoption only. *taken*: channel ids already given to another group."""
    primary = category_layout.primary_category(guild, group)
    # A folded group's home is its target's channel: look in that category.
    category = category_layout._home_category(guild, group)
    if category is not None:
        name = clean_channel_name(group.name)
        named = _unowned([ch for ch in category.text_channels
                          if ch.name == name and ch.id not in taken], group)
        if named:
            return named[0]
    if group.has_target:
        return None
    if primary is None:
        # A plain group living in a single channel.
        home = guild.get_channel(group.category_id) if group.category_id else None
        if home is None or home.id in taken or not _unowned([home], group):
            return None
        return home
    # A chat renamed by hand: the only channel that belongs to nothing else.
    spare = spare_channels(guild, group, taken)
    return spare[0] if len(spare) == 1 else None


def adoptable(guild, groups) -> dict:
    """``{group id: channel}``: the chats found for those of *groups* with none
    stored, no channel given to two of them. Writes nothing."""
    found = {}
    for group in groups:
        if group.chat_channel_id:
            continue
        chat = find_existing(guild, group, {ch.id for ch in found.values()})
        if chat is not None:
            found[group.id] = chat
    return found


def adopt(guild, hunt, recorded: "list | None" = None) -> list:
    """Record the chat of each of *hunt*'s groups that has none stored, making,
    renaming and deleting nothing. Returns the plain groups with a category for
    which none was found. *recorded*: a list each chat is added to as it is
    recorded, so the caller has them even if a later one fails."""
    missing = []
    groups = TagGroupJsonDb.get_all(hunt.id)
    chats = adoptable(guild, groups)
    for group in groups:
        if group.chat_channel_id:
            continue
        found = chats.get(group.id)
        if found is not None:
            TagGroupJsonDb.set_chat_channel(group.id, found.id)
            group.chat_channel_id = found.id
            if recorded is not None:
                recorded.append(found)
        elif (not group.has_target
              and category_layout.primary_category(guild, group) is not None):
            missing.append(group)
    return missing


async def has_posts(channel, bot_user_id: int, *, ignore_message_id=None) -> bool:
    """Whether anyone but this bot has posted in *channel* (a relay webhook
    counts). History that cannot be read counts as posted: the cost of deleting
    a used chat is far higher than that of keeping an empty one.
    *ignore_message_id*: a message not to count (the command that asks)."""
    try:
        async for message in channel.history(limit=None):
            if message.author.id != bot_user_id and message.id != ignore_message_id:
                return True
    except Exception:   # not just HTTP: a dropped connection, RateLimited
        logger.warning("could not read the history of channel %s", channel.id, exc_info=True)
        return True
    return False


async def delete(chat) -> bool:
    """Delete a chat channel. True when it has gone; False (logged) when Discord
    refused."""
    try:
        await chat.delete(reason=DELETE_REASON)
    except discord.NotFound:
        pass
    except Exception:
        logger.exception("could not delete the chat channel %s", chat.id)
        return False
    return True


async def delete_if_unused(chat, group, bot_user_id: int) -> bool:
    """Delete *chat* and clear it from *group*, unless people have posted in it
    (read here, just before the delete). True when it has gone. False when it is
    still there, used or refusing to be deleted: it is still the group's chat."""
    if await has_posts(chat, bot_user_id) or not await delete(chat):
        return False
    TagGroupJsonDb.set_chat_channel(group.id, None)
    group.chat_channel_id = 0
    return True
