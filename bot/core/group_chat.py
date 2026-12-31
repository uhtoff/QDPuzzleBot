"""A group's general chat (``<group>-general``).

The id stored on the group (``TagGroupData.chat_channel_id``) is the only record
of which channel is the chat. The name rules in find_existing are for adopting
the chats of groups made before the id was stored, and nothing else.
"""
import logging

import discord

from bot.core import category_layout
from bot.core.discord_channels import (
    SOLVE_DIVIDER, clean_channel_name, free_suffixed_name, text_channel_named,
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


async def make(guild, group, category, *, position: "int | None" = None):
    """Create *group*'s chat in *category* and record it. Always a new channel:
    one already called the same may be a puzzle's. No overwrites are given, so
    it is gated as its category is."""
    name = chat_name(group.name)
    if text_channel_named(category, name) is not None:
        name = free_suffixed_name(category, name)
    options = {} if position is None else {"position": position}
    made = await guild.create_text_channel(name, category=category, **options)
    TagGroupJsonDb.set_chat_channel(group.id, made.id)
    group.chat_channel_id = made.id
    return made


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


def find_existing(guild, group) -> "discord.TextChannel | None":
    """The chat of a group made before chats were stored, by the old name rules.
    For adoption only."""
    primary = category_layout.primary_category(guild, group)
    # A folded group's home is its target's channel: look in that category.
    category = category_layout._home_category(guild, group)
    if category is not None:
        name = clean_channel_name(group.name)
        named = _unowned([ch for ch in category.text_channels if ch.name == name], group)
        if named:
            return named[0]
    if group.has_target:
        return None
    if primary is None:
        # A plain group living in a single channel.
        home = guild.get_channel(group.category_id) if group.category_id else None
        return home if home is not None and _unowned([home], group) else None
    # A chat renamed by hand: the only channel that belongs to nothing else.
    spare = _unowned(primary.text_channels, group)
    return spare[0] if len(spare) == 1 else None


def adopt(guild, hunt) -> list:
    """Record the chat of each of *hunt*'s groups that has none stored, making,
    renaming and deleting nothing. Returns the plain groups with a category for
    which none was found."""
    missing = []
    for group in TagGroupJsonDb.get_all(hunt.id):
        if group.chat_channel_id:
            continue
        found = find_existing(guild, group)
        if found is not None:
            TagGroupJsonDb.set_chat_channel(group.id, found.id)
            group.chat_channel_id = found.id
        elif (not group.has_target
              and category_layout.primary_category(guild, group) is not None):
            missing.append(group)
    return missing


async def has_posts(channel, bot_user_id: int) -> bool:
    """Whether anyone but this bot has posted in *channel* (a relay webhook
    counts). History that cannot be read counts as posted: the cost of deleting
    a used chat is far higher than that of keeping an empty one."""
    try:
        async for message in channel.history(limit=None):
            if message.author.id != bot_user_id:
                return True
    except discord.HTTPException:
        logger.warning("could not read the history of channel %s", channel.id, exc_info=True)
        return True
    return False
