"""Shared service-layer exceptions (M5)."""
from typing import TYPE_CHECKING, Sequence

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
        # The outcome (an OldTargetDeletion) of a delete the user chose for a
        # group's old target (make_group_target, convert_to_type), carried on the
        # raised error so the edges can report it; None otherwise.
        self.old_target_deletion: "OldTargetDeletion | None" = None
        # delete_puzzle's raise: whether the puzzle's Discord channel went (the
        # delete itself committed); None from every other raiser.
        self.channel_deleted: "bool | None" = None
        # delete_minis's raise: how many minis went (all attempted); None elsewhere.
        self.deleted: "int | None" = None
        super().__init__(self._describe())

    def _describe(self) -> str:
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


class OldTargetNotDeleted(SheetRefreshError):
    """convert_to_type's type change is saved, but the target the user chose to
    delete was not, or not fully. The text is the deletion's own sentence, then
    whatever *sheet_error* (the same action's stale sheets, or None) says."""

    def __init__(self, deletion: "OldTargetDeletion",
                 sheet_error: "SheetRefreshError | None" = None):
        self._deletion_note = deletion.note
        super().__init__(
            sheet_error.failed_group_ids if sheet_error else (),
            sheet_error.failed_puzzle_ids if sheet_error else (),
            sheet_error.stale_target_tab_ids if sheet_error else ())
        self.old_target_deletion = deletion
        self.channel_deleted = False

    def _describe(self) -> str:
        stale = self.failed_group_ids or self.failed_puzzle_ids or self.stale_target_tab_ids
        return f"{self._deletion_note} {super()._describe()}" if stale else self._deletion_note


class FoldRefused(RuntimeError):
    """consolidate_to refuses this destination, before anything is changed.
    ``str()`` is the *code*, as for the service's other refusals; *message* is
    the sentence for people: why, and what to do."""

    def __init__(self, code: str, message: str):
        self.message = message
        super().__init__(code)


class ChannelNameClash(Exception):
    """A puzzle create/rename would give its Discord channel the same name as
    an existing channel in that category. Raised only in ``on_channel_clash="ask"``
    mode, BEFORE anything is written, so the caller can ask the user and retry
    with ``"suffix"`` (the channel then becomes *suggested*)."""

    def __init__(self, channel_name, suggested):
        self.channel_name = channel_name
        self.suggested = suggested
        super().__init__(f"#{channel_name} already exists here; would use #{suggested}")


class PriorityRefused(ValueError):
    """A priority that may not be set. `code`: "bad_priority" (not one of
    PRIORITIES), "puzzle_solved", or "priority_too_low", with the lowest allowed in
    `floor` and the names of what holds it there in `floor_from`."""

    def __init__(self, code: str, floor: str | None = None, floor_from: Sequence[str] = ()):
        super().__init__(f"priority refused: {code}")
        self.code, self.floor, self.floor_from = code, floor, tuple(floor_from)
