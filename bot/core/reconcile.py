"""Pure data model for the !reconcile feature (no Discord/Sheets imports).

A ReconcileReport accumulates the actions reconcile took (or would take, in
report-only mode), plus orphan candidates and per-item failures, so the cog edge
can render a summary and gate destructive deletes behind a confirmation.
"""
from collections import Counter
from dataclasses import dataclass, field
from typing import List, Tuple


# Which half of the work a run does. "all" (the default) is both; "discord" is
# channels and categories only, with no Google call; "sheets" is tabs, files
# and the apply-step refreshes only, with no Discord read or write.
PART_ALL = "all"
PART_DISCORD = "discord"
PART_SHEETS = "sheets"
RECONCILE_PARTS = (PART_ALL, PART_DISCORD, PART_SHEETS)

# Kinds of action that change nothing: they ask someone to look. The dashboard
# keeps the same list (ReconcilePanel.tsx).
NEEDS_A_PERSON = ("group_chat_unclear", "round_category_broken")


@dataclass
class ReconcileAction:
    kind: str          # e.g. "channel_create", "channel_relink", "channel_move",
                       # "channel_rename", "tab_create", "tab_rename",
                       # "round_category_broken", "category_order"; files mode: "file_create",
                       # "file_move", "file_rename"; group chats:
                       # "group_chat_create", "group_chat_rename",
                       # "group_chat_move", "group_chat_unclear"
    target: str        # human label (puzzle/round name)
    detail: str = ""   # extra context for the report line


@dataclass
class ReconcileReport:
    actions: List[ReconcileAction] = field(default_factory=list)
    orphan_channels: List[Tuple[int, str]] = field(default_factory=list)  # (channel_id, name)
    orphan_tabs: List[Tuple[int, str]] = field(default_factory=list)      # (sheet_id, title)
    failures: List[Tuple[str, str]] = field(default_factory=list)         # (target, error)
    # Files mode: files in the hunt's Drive folders that match no puzzle (and
    # are not the reference spreadsheet). Reported only -- never deleted, and
    # not orphans (has_orphans ignores them), so `apply orphans` leaves them.
    stray_files: List[Tuple[str, str]] = field(default_factory=list)      # (file_id, name)
    # The orphan delete (delete_orphans) takes what it deletes off the two orphan
    # lists above, so what stays there is still there. It also takes off channels and
    # tabs that turned out to be in use by then, and records them here; and whether it
    # stopped because it could not read what is in use.
    in_use_channels: List[Tuple[int, str]] = field(default_factory=list)  # (channel_id, name)
    in_use_tabs: List[Tuple[int, str]] = field(default_factory=list)      # (sheet_id, title)
    in_use_unknown: bool = False
    # The half the run did (RECONCILE_PARTS), so the report can say so.
    part: str = PART_ALL

    def add(self, kind, target, detail=""):
        self.actions.append(ReconcileAction(kind, target, detail))

    def add_orphan_channel(self, channel_id, name):
        self.orphan_channels.append((channel_id, name))

    def add_orphan_tab(self, sheet_id, title):
        self.orphan_tabs.append((sheet_id, title))

    def add_stray_file(self, file_id, name):
        self.stray_files.append((file_id, name))

    def add_failure(self, target, error):
        self.failures.append((target, str(error)))

    def counts(self):
        return dict(Counter(a.kind for a in self.actions))

    def has_orphans(self):
        return bool(self.orphan_channels or self.orphan_tabs)
