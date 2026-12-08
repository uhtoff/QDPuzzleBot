"""Files mode: keep a puzzle's extra sheets in step with the tabs in its own file.

Solvers add tabs to a puzzle's spreadsheet by hand. The sheet-activity poller
(bot/cogs/sheet_activity.py) reads the tab list of each file a solver edited, and
this module works out what to change (user, 2026-12-06):

  * a tab the bot does not know becomes an extra sheet of the file's owner -- the
    puzzle whose file it is (for a minimeta's file, which also holds its minis'
    tabs, the minimeta). It is a solver tab: the bot never writes its cells
    (user, 2026-12-08). Tabs in *never_add* are not listed: ones removed from the
    list, hidden ones and template tabs (the caller says which);
  * an extra sheet whose tab is gone is dropped (the row only: the tab is gone);
  * an extra whose tab title changed takes the new title as its name. A title
    never seen before (tab_title None) is only recorded: a bot-made tab's title
    ("name (Puzzle)") is not its stored name.

Pure: no I/O. The caller applies the plan under the owner's puzzle lock.
"""
from dataclasses import dataclass, field

from bot.store.puzzle_data import AdditionalSheetData, PuzzleData


@dataclass
class TabSyncPlan:
    add: list[tuple[str, str]] = field(default_factory=list)          # (page id, title)
    drop: list[tuple[PuzzleData, AdditionalSheetData]] = field(default_factory=list)
    # (puzzle, sheet, title, renamed): renamed False only records a first sight.
    retitle: list[tuple[PuzzleData, AdditionalSheetData, str, bool]] = field(default_factory=list)

    @property
    def pins_change(self) -> bool:
        return bool(self.add or self.drop or any(r for *_, r in self.retitle))


def plan_tab_sync(file_id: str, tabs: list[tuple[str, str]], owner: PuzzleData,
                  minis: list[PuzzleData], never_add: frozenset[str] | set[str] = frozenset()) -> TabSyncPlan:
    """*tabs*: the file's (sheetId, title) pairs. *owner*: the puzzle whose file it
    is; *minis*: its minis (their tabs and extras may live in it). *never_add*:
    page ids never to list (an extra already listed is still followed)."""
    plan = TabSyncPlan()
    title_of = {str(sid): title for sid, title in tabs}
    puzzles = [owner, *minis]
    known = {str(p.google_page_id) for p in puzzles if p.google_page_id}
    for p in puzzles:
        for sheet in p.additional_sheets:
            if sheet.google_sheet_id != file_id or sheet.on_solved_sheet:
                continue
            page = str(sheet.google_page_id)
            known.add(page)
            if page not in title_of:
                plan.drop.append((p, sheet))
            elif sheet.tab_title != title_of[page]:
                plan.retitle.append((p, sheet, title_of[page], sheet.tab_title is not None))
    plan.add = [(sid, title) for sid, title in title_of.items()
                if sid not in known and sid not in never_add]
    return plan
