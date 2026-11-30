"""The bot's !help: discord.py's default help, minus legacy command aliases.

LEGACY_ALIASES are old command names kept only so existing muscle memory still
works (e.g. `!delete_round` after the command became `!delete_group`). They
stay registered as aliases, so they still invoke the command, but !help never
shows them. To retire a name the same way, add it here; the docstring and
docs/commands.md should then stop mentioning it too.
"""
from discord.ext import commands

LEGACY_ALIASES: frozenset[str] = frozenset({
    # 2026-11: "group" replaced "round" as the generic name.
    "round",              # now !new_group
    "delete_round",       # now !delete_group
    "archive_round",      # now !archive_group
    "rename_round",       # now !rename_group
    "sync_round",         # now !sync
    "add_to_round",       # now !feeds
    "move_to_round",      # now !feeds_only
    "remove_from_round",  # now !remove_from
})


def visible_aliases(command) -> list[str]:
    """The command's aliases that help may show."""
    return [a for a in command.aliases if a not in LEGACY_ALIASES]


class PuzzleHelpCommand(commands.DefaultHelpCommand):
    """DefaultHelpCommand whose signature line leaves out LEGACY_ALIASES.

    The signature (`![name|alias|...]`) is the only place the default help
    renders aliases; the command list in `!help` shows names only."""

    def get_command_signature(self, command, /) -> str:
        aliases = visible_aliases(command)
        name = f"[{command.name}|{'|'.join(aliases)}]" if aliases else command.name
        if self.show_parameter_descriptions:
            return f"{self.context.clean_prefix}{name}"
        parent = command.full_parent_name
        prefix = f"{self.context.clean_prefix}{parent + ' ' if parent else ''}"
        return f"{prefix}{name} {command.signature}".rstrip()
