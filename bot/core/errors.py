"""Shared service-layer exceptions (M5)."""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bot.core.puzzle_service import OldTargetDeletion


class SheetRefreshError(RuntimeError):
    """Raised when a sheet-side step failed after the DB change was committed.

    Two id spaces, deliberately separate (D9):

      failed_group_ids  -- tag_group ids whose meta/rollup sheet failed to
                           refresh. !rebuild re-renders those, so retrying is
                           the right advice.
      failed_puzzle_ids -- puzzle ids whose move to the solved spreadsheet
                           failed. !rebuild never touches tab location, so it
                           cannot retry this one; the tab is simply still on
                           the main spreadsheet.

      stale_target_tab_ids -- puzzle ids that stopped being a group's target
                           but whose tab could not be turned back into a plain
                           puzzle tab (it keeps the meta's contribution
                           table). !rebuild only renders CURRENT targets, so it
                           cannot retry this one either.

    This replaces one combined list whose message told every caller to rebuild
    -- advice that was wrong for the puzzle case and named the wrong id space
    for it too.
    """

    def __init__(self, failed_group_ids=(), failed_puzzle_ids=(), stale_target_tab_ids=()):
        self.failed_group_ids = list(failed_group_ids)
        self.failed_puzzle_ids = list(failed_puzzle_ids)
        self.stale_target_tab_ids = list(stale_target_tab_ids)
        # make_group_target's old_target="delete" outcome (an OldTargetDeletion),
        # carried on the raised error so the edges can report it; None otherwise.
        self.old_target_deletion: "OldTargetDeletion | None" = None
        # delete_puzzle's raise: whether the puzzle's Discord channel went (the
        # delete itself committed); None from every other raiser.
        self.channel_deleted: "bool | None" = None
        # delete_minis's raise: how many minis went (all attempted); None elsewhere.
        self.deleted: "int | None" = None
        super().__init__(self._describe())

    def _describe(self):
        parts = []
        if self.failed_group_ids:
            n = len(self.failed_group_ids)
            parts.append(
                f"{n} meta sheet{'s' if n != 1 else ''} failed to refresh "
                f"(group ids: {self.failed_group_ids}); the change is saved -- rebuild to retry."
            )
        if self.failed_puzzle_ids:
            n = len(self.failed_puzzle_ids)
            parts.append(
                f"{n} puzzle sheet{'s' if n != 1 else ''} failed to move to the solved "
                f"spreadsheet (puzzle ids: {self.failed_puzzle_ids}); the change is saved "
                f"and the tab is still on the main spreadsheet."
            )
        if self.stale_target_tab_ids:
            n = len(self.stale_target_tab_ids)
            parts.append(
                f"{n} former meta tab{'s' if n != 1 else ''} could not be turned back into a "
                f"plain puzzle tab (puzzle ids: {self.stale_target_tab_ids}); the change is "
                f"saved and the puzzle works as normal, but its tab still shows the meta's "
                f"contribution table, which rebuild does not remove."
            )
        if not parts:
            return "A sheet update failed; the change is saved."
        return " ".join(parts)


class ChannelNameClash(Exception):
    """A puzzle create/rename would give its Discord channel the same name as
    an existing channel in that category. Raised only in ``on_channel_clash="ask"``
    mode, BEFORE anything is written, so the caller can ask the user and retry
    with ``"suffix"`` (the channel then becomes *suggested*)."""

    def __init__(self, channel_name, suggested):
        self.channel_name = channel_name
        self.suggested = suggested
        super().__init__(f"#{channel_name} already exists here; would use #{suggested}")
