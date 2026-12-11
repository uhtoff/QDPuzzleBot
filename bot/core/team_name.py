"""A hunt's team name: the one cleaner every write goes through.

Stored stripped; blank means "not set" (NULL). Longer than the column is refused,
never cut short, so what an admin typed is what they get."""
from typing import Optional

TEAM_NAME_MAX = 150   # hunts.team_name is VARCHAR(150)


class TeamNameTooLong(ValueError):
    """A team name longer than TEAM_NAME_MAX characters."""


def clean_team_name(raw: Optional[str]) -> Optional[str]:
    """*raw* stripped, None when blank; raises TeamNameTooLong past TEAM_NAME_MAX."""
    name = (raw or "").strip()
    if not name:
        return None
    if len(name) > TEAM_NAME_MAX:
        raise TeamNameTooLong(f"team names can be at most {TEAM_NAME_MAX} characters")
    return name
