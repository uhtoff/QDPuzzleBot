from dataclasses import dataclass
import datetime
import json
from typing import Optional
from dataclasses_json import dataclass_json


@dataclass_json
@dataclass
class GuildSettings:
    guild_id: int = 0
    id: int = 0
    guild_name: str = ""
    website_url: str = ""
    discord_bot_channel: str = ""   # Channel to listen for bot commands
    discord_bot_emoji: str = ":biohazard: :mag_right:"  # Short description string or emoji for bot messages
    discord_use_voice_channels: bool = False  # Whether to create voice channels for puzzles
    drive_parent_id: str = ""
    # Comma-separated Discord role snowflakes granting each authorisation tier
    # (M8). Empty/NULL means NOT CONFIGURED, and the tier falls back to matching
    # the role NAMES in bot.core.constants — the pre-M8 behaviour, and the state
    # every guild starts in.
    admin_role_ids: str = ""
    organiser_role_ids: str = ""
    # !setup_server's run-once lock (migration 047). Set ONLY by
    # GuildSettingsDb.mark_setup_complete -- commit() deliberately never writes
    # it, so no ordinary settings write can clear it.
    setup_complete_time: Optional[datetime.datetime] = None
    # The hub's Discord server-template link, canonical https://discord.new/<code>
    # (migration 050). Empty means none set.
    template_link: str = ""
    # Hub only: the category multi-team hunts' hub channels are made in, created
    # if missing (migration 055). Empty means top level.
    multi_team_category: str = "general"
    # The category archive channels go at the top of, created if missing
    # (migration 056). Empty means top level.
    archive_category: str = ""
    # Hub only (migration 093, rule in bot/core/setup_emoji.py): the custom emoji
    # pinned for each new team server, as names, comma-separated. None means
    # never set: the bot's default list. "" is a cleared list.
    setup_emoji: Optional[str] = None
    # Hub only: how many still emoji a team server is filled up to with the
    # hub's newest, after the pinned ones (0 = pinned only).
    setup_emoji_fill: int = 40

    @classmethod
    def import_dict(cls, settings: dict):
        r = GuildSettings()
        for attr, value in r.__dict__.items():
            if attr == "notes":
                setattr(r, attr, json.loads(settings.get(attr) or "null"))
            elif attr.endswith("_time"):
                db_date = settings.get(attr,None)
                if db_date is not None:
                    utc_date = db_date.replace(tzinfo=datetime.timezone.utc)
                    setattr(r,attr,utc_date)
            elif attr == "template_link":
                setattr(r, attr, settings.get(attr) or "")
            elif attr == "setup_emoji_fill":
                value = settings.get(attr)
                setattr(r, attr, 40 if value is None else int(value))
            elif attr == "archive_category":
                setattr(r, attr, settings.get(attr) or "")
            elif attr == "multi_team_category":
                value = settings.get(attr)
                setattr(r, attr, "general" if value is None else value)
            else:
                setattr(r, attr, settings.get(attr, None))

        return r

