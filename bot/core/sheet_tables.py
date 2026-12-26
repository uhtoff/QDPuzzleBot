"""Locating the bot's own native Table on a spreadsheet tab.

A tab may hold more than one native Table: the bot writes one, and a solver is
free to add their own beside it. The Sheets API returns `Sheet.tables` in an
order it does not document — and reordering is not even user-visible, since
moving a table around the tab is enough to change it. Picking `tables[0]` was
therefore a coin flip, and when it came up wrong the reconciler wrote a target's
feeder rows into a solver's table (and resized that table to cover them).

Every Table the bot creates is given a name it chooses, so the name is the
deterministic handle: match on it, and otherwise return nothing so the caller
can create its own Table (or refuse to write) rather than guess.

Matching is STRICT — there is deliberately no "lone table on the tab must be
ours" fallback. That fallback existed for tabs whose Table predated the naming,
and it silently re-created the bug it was meant to fix: a tab whose own Table
creation was deferred (generate_puzzle_tab tolerates a transient Sheets 500)
holds no Table of ours, so a solver's table is the lone one and was handed the
target's rollup. It also made "any Table is ours" the demote guard in
delete_minis/convert_to_puzzle, which deletes columns A-D of an unpromoted
tab. A name miss now means "we have no Table here", which is what lets
_ensure_contribution_table actually create one.

Legacy names, for the record: contribution Tables were created unnamed
(095faaa), then "Contributions" (4cdd7e7), then named after the tab itself
(7532c15), and have been `f"Contributions {page_id}"` since 8c69ba7. The owner
confirmed no live spreadsheet still carries one of the older forms. If a rollup
ever does come back blank on an old sheet, the one-line remedy is an allowlist
of those legacy names here — not a return of the positional fallback.

A renamed Table (2026-12-26). Sheets' Table toolbar offers Rename, and a renamed
Table misses the name match. That is healed, without bringing the fallback back:
when no Table carries the bot's name, a Table is adopted (renamed back, nothing
else) only when it is BOTH anchored where the bot puts that kind of Table
(`anchored_tables`: column A, at an expected header row) AND its header row
starts with the column names the bot writes for that kind (`header_matches`:
solver columns after the bot's are fine). Exactly one such Table is adopted;
two are `AmbiguousTables` and neither is touched. The reads and the rename are
GoogleSheets._adopt_renamed_table; a solver's own table fails one test or the
other, so it is still never taken for the bot's.
"""

EVIDENCE_TABLE_NAME = "Evidence"
MATCHING_METAS_TABLE_NAME = "MatchingMetas"
MATCHING_FEEDERS_TABLE_NAME = "MatchingFeeders"


def contribution_table_name(page_id):
    """The name of a target tab's contribution Table.

    Derived from page_id because Table names must be unique within the whole
    spreadsheet and Google rejects '-' and apostrophes — a tab-derived name
    breaks addTable for a "X - meta" round tab. Creation and lookup both come
    through here so the two cannot drift.
    """
    return f"Contributions {page_id}"


def given_minis_table_name(page_id):
    """The name of the upper (minis) Table on a puzzle's given-answers matching tab."""
    return f"GivenMinis {page_id}"


def given_answers_table_name(page_id):
    """The name of the lower (given answers) Table on a puzzle's matching tab."""
    return f"GivenAnswers {page_id}"


def page_table_renames(old_page, new_page):
    """Old name -> new name for every Table name derived from a page id, for a tab
    whose page id changes (its Tables must follow, or lookup by name misses)."""
    return {fn(old_page): fn(new_page)
            for fn in (contribution_table_name, given_minis_table_name,
                       given_answers_table_name)}


def select_table(tables, name=None):
    """The bot's Table among `tables` (a Sheet's `tables` list), or None.

    None means "the bot has no Table on this tab": either there is no Table at
    all, or none of the ones present carries the name the bot gave its own. Any
    other pick would be a guess at a solver's table — see the module docstring
    for why the lone-table fallback is gone.
    """
    for t in tables or []:
        if name is not None and t.get("name") == name:
            return t
    return None


class AmbiguousTables(RuntimeError):
    """More than one Table on a tab looks like the bot's renamed one: none is
    adopted, and the tab is left as it is."""


class UnrecognisedTable(RuntimeError):
    """A Table sits where the bot's own belongs, under another name and with
    other headings: it is not adopted, and nothing is built over it. The text
    is shown to people (the roll-up's warning on the dashboard), so it is plain."""


def anchored_tables(tables, header_rows):
    """The Tables among `tables` anchored where the bot puts its own: starting
    in column A, with their header on one of `header_rows` (0-based)."""
    return [t for t in tables or []
            if t.get("range", {}).get("startColumnIndex", 0) == 0
            and t.get("range", {}).get("startRowIndex", 0) in header_rows]


def header_matches(cells, headers):
    """Whether a Table's header row `cells` starts with exactly one of the
    bot's `headers` (lists of column names). A prefix, so columns a solver
    added after the bot's still match; anything before or between them does not."""
    cells = [str(c) for c in cells or []]
    return any(cells[:len(h)] == list(h) for h in headers)
