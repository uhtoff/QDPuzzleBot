"""Behavioural coverage for get_hunt_puzzles, the SPA's whole puzzle payload (M33).

This ~130-line SQL-join-plus-row-folding function had exactly three tests, and
all three did:

    src = inspect.getsource(data.get_hunt_puzzles)
    assert "<some substring>" in src

A substring assert on source text passes if the string appears in a comment, in
dead code, or inverted. Nothing executed the function, so every fold below --
the multi-round collapse, the mini attachment, the sheet attachment, the rollup
badge -- could regress silently while the suite stayed green.

Faking the DB: the function issues FOUR separate `fetch_all` calls, so a single
patched return value cannot drive it. An ordered `side_effect` list would work
until someone adds a fifth query, then silently mis-feed every fold. This
dispatches on a distinctive fragment of each query instead, which survives
reordering and fails loudly on an unrecognised query rather than quietly
returning the wrong rows.

One test does still assert on SQL text -- but on the query actually PASSED to
fetch_all, not on the function's source. That is the difference between "the
query the code issues contains this filter" and "this string appears somewhere
in the file".
"""
from unittest.mock import patch

import pytest

from bot.store import is_mini_sql
from bot.web import data


def _row(**kw):
    """A main-query row with every column the fold reads, overridable."""
    base = {
        "id": 1, "name": "Alpha", "url": None, "channel_id": 900,
        "google_page_id": "P1", "google_sheet_id": "", "is_target": 0, "status": "Unstarted",
        "solved": 0, "on_solved_sheet": 0, "solution": None, "priority": None,
        "puzzle_type": None, "notes": None, "start_time": None, "solve_time": None,
        "tag_group_id": None, "tag_group_name": None,
        "tag_group_target_puzzle_id": None, "tag_group_group_code": None,
        "tag_group_type": None, "tag_edge_type": None,
        "last_human_message_at": None, "last_author_name": None,
    }
    base.update(kw)
    return base


class _Dispatcher:
    """Answers each of get_hunt_puzzles' six queries by matching its SQL."""

    def __init__(self, main=(), sheets=(), minis=(), rollups=(), slots=(), answers=(), placements=(),
                 images=(), given=(), given_placements=(), hidden_groups=()):
        self.main, self.sheets, self.minis, self.rollups = main, sheets, minis, rollups
        self.images = images
        self.slots = slots
        self.answers = answers
        self.given = given
        self.given_placements = given_placements
        self.hidden_groups = hidden_groups
        self.placements = placements
        self.queries = []

    async def __call__(self, sql, params=()):
        self.queries.append(sql)
        if sql.startswith("SELECT pi.puzzle_id, pi.media_id"):
            return list(self.images)
        if "FROM puzzle_activity_slots" in sql:
            return list(self.slots)
        if "FROM answer_placements" in sql and "`given` = 1" in sql:
            return list(self.given_placements)
        if "FROM tag_group g WHERE" in sql:
            return list(self.hidden_groups)
        if "FROM answer_placements" in sql:
            return list(self.placements)
        if "FROM puzzle_answers" in sql and "`given` = 1" in sql:
            return list(self.given)
        if "FROM puzzle_answers" in sql:
            return list(self.answers)
        if "FROM additional_sheets" in sql:
            return list(self.sheets)
        if "FROM rollups" in sql:
            return list(self.rollups)
        if f"AND {is_mini_sql('p')}" in sql:
            return list(self.minis)
        if "FROM puzzles " in sql:
            return list(self.main)
        raise AssertionError(f"unrecognised query, fake needs updating:\n{sql}")


HUNT = {"id": 10, "google_sheet_id": "LIVE", "solved_sheet_id": "SOLVED"}


async def _run(hunt=HUNT, **kw):
    fake = _Dispatcher(**kw)
    with patch.object(data, "fetch_all", fake):
        return await data.get_hunt_puzzles(hunt, "123"), fake


# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_a_puzzle_in_two_rounds_appears_once_carrying_both():
    """The join returns one ROW PER ROUND. Two rounds, so a fold that overwrites
    instead of appending disagrees -- with one round it cannot."""
    out, _ = await _run(main=[
        _row(tag_group_id=5, tag_group_name="Round A", tag_edge_type="feeds"),
        _row(tag_group_id=6, tag_group_name="Round B", tag_edge_type="feeds"),
    ])

    assert len(out) == 1, out
    assert [r["name"] for r in out[0]["rounds"]] == ["Round A", "Round B"]


@pytest.mark.asyncio
async def test_minis_attach_to_their_parent_and_are_not_top_level():
    out, _ = await _run(
        main=[_row(id=1, name="Minimeta")],
        minis=[{"id": 2, "name": "Mini one", "solved": 1, "solution": "AAA",
                "channel_id": 901, "mini_of": 1},
               {"id": 3, "name": "Mini two", "solved": 0, "solution": None,
                "channel_id": 902, "mini_of": 1}],
    )

    assert [p["id"] for p in out] == [1], "minis must not be top-level puzzles"
    assert [m["name"] for m in out[0]["mini_puzzles"]] == ["Mini one", "Mini two"]
    assert out[0]["mini_puzzles"][0]["solved"] is True
    assert out[0]["mini_puzzles"][1]["solved"] is False


@pytest.mark.asyncio
async def test_a_mini_carries_the_ids_of_its_own_images():
    """The board checks an image-only link (the form a mini's links take)
    against these; without them a mini's own image reads as deleted."""
    # Rows, not a GROUP_CONCAT column (which truncates at 1,024 bytes): each
    # row lands on its own mini, interleaved rows included.
    out, _ = await _run(
        main=[_row(id=1, name="Minimeta")],
        minis=[{"id": 2, "name": "Mini one", "solved": 0, "solution": None,
                "channel_id": 901, "mini_of": 1},
               {"id": 3, "name": "Mini two", "solved": 0, "solution": None,
                "channel_id": 902, "mini_of": 1},
               {"id": 4, "name": "Mini three", "solved": 0, "solution": None,
                "channel_id": 903, "mini_of": 1}],
        images=[{"puzzle_id": 2, "media_id": 71}, {"puzzle_id": 4, "media_id": 73},
                {"puzzle_id": 2, "media_id": 72}],
    )

    assert [m["image_media_ids"] for m in out[0]["mini_puzzles"]] == [[71, 72], [], [73]]


@pytest.mark.asyncio
async def test_a_mini_with_many_images_carries_every_id():
    """About 170 ids overflow GROUP_CONCAT's default 1,024 bytes and were cut
    off silently; the ids are fetched as rows, so all of them arrive."""
    ids = list(range(100000, 100400))
    out, fake = await _run(
        main=[_row(id=1, name="Minimeta")],
        minis=[{"id": 2, "name": "Mini", "solved": 0, "solution": None,
                "channel_id": 901, "mini_of": 1}],
        images=[{"puzzle_id": 2, "media_id": i} for i in ids],
    )
    assert out[0]["mini_puzzles"][0]["image_media_ids"] == ids
    assert not any("GROUP_CONCAT" in q for q in fake.queries)


@pytest.mark.asyncio
async def test_additional_sheets_attach_to_their_own_puzzle():
    """Two puzzles, one sheet each: a fold that attaches to the wrong puzzle,
    or to all of them, disagrees."""
    out, _ = await _run(
        main=[_row(id=1, name="Alpha"), _row(id=2, name="Beta")],
        sheets=[{"id": 7, "puzzle_id": 2, "puzzle_name": "grid", "google_page_id": "P9",
                "google_sheet_id": "", "on_solved_sheet": 0, "solver_tab": 0, "given_matching": 0, "tab_title": None}],
    )

    by_id = {p["id"]: p for p in out}
    assert by_id[1]["sheets"] == []
    assert [s["name"] for s in by_id[2]["sheets"]] == ["grid"]


@pytest.mark.asyncio
async def test_a_tab_a_solver_made_is_marked_manual():
    """The drawer hides Remove for a hand-made tab (user, 2026-12-09): one of each,
    so a flag read off the wrong row, or always set, disagrees."""
    out, fake = await _run(
        main=[_row(id=1, name="Alpha")],
        sheets=[{"id": 7, "puzzle_id": 1, "puzzle_name": "grid", "google_page_id": "P9",
                 "google_sheet_id": "", "on_solved_sheet": 0, "solver_tab": 0, "given_matching": 0, "tab_title": None},
                {"id": 8, "puzzle_id": 1, "puzzle_name": "Scratch", "google_page_id": "P10",
                 "google_sheet_id": "", "on_solved_sheet": 0, "solver_tab": 1, "given_matching": 0, "tab_title": None}],
    )
    assert [(s["name"], s["manual"]) for s in out[0]["sheets"]] == [("grid", False), ("Scratch", True)]
    assert any("s.solver_tab" in q for q in fake.queries)


@pytest.mark.asyncio
async def test_the_given_matching_tab_is_flagged_and_only_it():
    """Three tabs: ordinary, solver-made, matching. A flag read from solver_tab
    (or always set) disagrees; manual stays false for the matching tab."""
    out, fake = await _run(
        main=[_row(id=1, name="Alpha")],
        sheets=[{"id": 7, "puzzle_id": 1, "puzzle_name": "grid", "google_page_id": "P9",
                 "google_sheet_id": "", "on_solved_sheet": 0, "solver_tab": 0, "given_matching": 0, "tab_title": None},
                {"id": 8, "puzzle_id": 1, "puzzle_name": "Scratch", "google_page_id": "P10",
                 "google_sheet_id": "", "on_solved_sheet": 0, "solver_tab": 1, "given_matching": 0, "tab_title": None},
                {"id": 9, "puzzle_id": 1, "puzzle_name": "Matching", "google_page_id": "P11",
                 "google_sheet_id": "", "on_solved_sheet": 0, "solver_tab": 0, "given_matching": 1, "tab_title": None}],
    )
    assert [(s["name"], s["matching"], s["manual"]) for s in out[0]["sheets"]] == [
        ("grid", False, False), ("Scratch", False, True), ("Matching", True, False)]
    assert any("s.given_matching" in q for q in fake.queries)


@pytest.mark.asyncio
async def test_a_failed_rollup_marks_only_its_own_minimeta_stale():
    """Two rollups with opposite last_ok, so "always stale" and "stale on
    failure" disagree."""
    out, _ = await _run(
        main=[_row(id=1), _row(id=2)],
        rollups=[{"target_puzzle_id": 1, "last_ok": 0, "last_error": "boom"},
                 {"target_puzzle_id": 2, "last_ok": 1, "last_error": None}],
    )

    by_id = {p["id"]: p for p in out}
    assert by_id[1]["rollup_stale"] is True
    assert by_id[1]["rollup_error"] == "boom"
    assert by_id[2]["rollup_stale"] is False


@pytest.mark.asyncio
async def test_a_row_referencing_an_absent_puzzle_is_ignored():
    """Every fold guards on `is not None`. A mini or sheet whose parent is not
    in the payload must be skipped, not crash the whole dashboard."""
    out, _ = await _run(
        main=[_row(id=1)],
        minis=[{"id": 2, "name": "Orphan", "solved": 0, "solution": None,
                "channel_id": None, "mini_of": 999}],
        sheets=[{"id": 7, "puzzle_id": 999, "puzzle_name": "x", "google_page_id": "P",
                "google_sheet_id": "", "on_solved_sheet": 0, "solver_tab": 0, "given_matching": 0, "tab_title": None}],
        rollups=[{"target_puzzle_id": 999, "last_ok": 0, "last_error": "e"}],
    )

    assert len(out) == 1
    assert out[0]["mini_puzzles"] == []
    assert out[0]["sheets"] == []


@pytest.mark.asyncio
async def test_the_queries_issued_carry_the_filters_the_payload_depends_on():
    """The one text assertion left, and it is on the SQL actually PASSED to
    fetch_all rather than on the function's source. A source grep matches
    comments and dead code; this cannot.
    """
    _, fake = await _run(main=[_row()])
    joined = "\n".join(fake.queries)

    # Minis are excluded from the main list (checked on the main query itself:
    # the activity-slots query carries the same filter)...
    main_sql = next(q for q in fake.queries if "LEFT JOIN tags" in q)
    assert f"AND NOT {is_mini_sql('puzzles')}" in main_sql
    # ...and fetched separately.
    assert f"AND {is_mini_sql('p')}" in joined
    # Hidden-group rollups only, attached to the group's target puzzle: visible
    # group badges come from get_rollups_by_tag_group.
    rollup_sql = next(q for q in fake.queries if "FROM rollups" in q)
    assert "JOIN tag_group g ON g.id = r.tag_group_id" in rollup_sql
    assert "g.type = 'Minimeta'" in rollup_sql
    assert rollup_sql.startswith("SELECT g.target_puzzle_id")
    # The minis' image ids are scoped to this hunt's minis.
    image_sql = next(q for q in fake.queries if q.startswith("SELECT pi.puzzle_id, pi.media_id"))
    assert "p.hunt_id = %s" in image_sql and is_mini_sql("p") in image_sql
    # Eleven: main, additional sheets, minis, the minis' images (rows, replacing a
    # truncating GROUP_CONCAT column), answers, placements, given answers (081),
    # the minis' hidden groups, the given answers' placements, rollups, activity slots.
    assert len(fake.queries) == 11, fake.queries


# --- server-built sheet URLs (files mode task 3) ----------------------------

def _gid(sheet_id, page):
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit#gid={page}"


@pytest.mark.asyncio
async def test_each_puzzle_carries_the_url_its_location_rule_gives():
    """Three puzzles, three different spreadsheets: live, solved, own file. A
    builder that ignores on_solved_sheet or google_sheet_id disagrees on one."""
    out, _ = await _run(main=[
        _row(id=1, google_page_id="P1"),
        _row(id=2, google_page_id="P2", on_solved_sheet=1),
        _row(id=3, google_page_id="P3", google_sheet_id="OWN"),
    ])
    by_id = {p["id"]: p for p in out}
    assert by_id[1]["sheet_url"] == _gid("LIVE", "P1")
    assert by_id[2]["sheet_url"] == _gid("SOLVED", "P2")
    assert by_id[3]["sheet_url"] == _gid("OWN", "P3")


@pytest.mark.asyncio
async def test_an_extra_sheet_uses_its_own_solved_flag_not_its_puzzles():
    """Fixes the drawer mismatch: the puzzle is live, the extra is on the solved
    sheet (and a second extra is live on a solved puzzle)."""
    out, _ = await _run(
        main=[_row(id=1), _row(id=2, on_solved_sheet=1)],
        sheets=[
            {"id": 7, "puzzle_id": 1, "puzzle_name": "a", "google_page_id": "X1",
             "google_sheet_id": "", "on_solved_sheet": 1, "solver_tab": 0, "given_matching": 0, "tab_title": None},
            {"id": 8, "puzzle_id": 2, "puzzle_name": "b", "google_page_id": "X2",
             "google_sheet_id": "", "on_solved_sheet": 0, "solver_tab": 0, "given_matching": 0, "tab_title": None},
        ],
    )
    by_id = {p["id"]: p for p in out}
    assert by_id[1]["sheets"][0]["url"] == _gid("SOLVED", "X1")
    assert by_id[2]["sheets"][0]["url"] == _gid("LIVE", "X2")
    assert by_id[1]["sheets"][0]["page_id"] == "X1"


# --- activity sparkline -------------------------------------------------------

@pytest.mark.asyncio
async def test_unsolved_puzzle_carries_activity_bars():
    import datetime
    start = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) \
        - datetime.timedelta(minutes=119)  # not exactly 2h: ceil would flip 24 -> 25
    edited_at = start + datetime.timedelta(minutes=30)
    out, fake = await _run(
        main=[_row(id=1, start_time=start)],
        slots=[{"puzzle_id": 1, "slot_start": start, "chat_count": 1, "sheet_edited": 0},
               {"puzzle_id": 1, "slot_start": edited_at, "chat_count": 2, "sheet_edited": 1},
               {"puzzle_id": 99, "slot_start": start, "chat_count": 50, "sheet_edited": 0}],
    )
    act = out[0]["activity"]
    assert len(act["bars"]) == 24
    assert sum(b["chat"] for b in act["bars"]) == 3  # puzzle 99's slot not mixed in
    assert [i for i, b in enumerate(act["bars"]) if b["edited"]] == [6]
    assert act["last_sheet_edit_at"] == data._iso(edited_at)
    assert act["full_chat"] == 5  # too little chat yet: the early default
    slots_sql = next(q for q in fake.queries if "puzzle_activity_slots" in q)
    assert f"NOT {is_mini_sql('p')}" in slots_sql
    assert "solved = 0" not in slots_sql  # solved puzzles' chat sets the scale


@pytest.mark.asyncio
async def test_solved_puzzle_has_no_activity():
    import datetime
    start = datetime.datetime(2026, 11, 1, 12, 0)
    out, _ = await _run(
        main=[_row(id=1, solved=1, start_time=start)],
        slots=[{"puzzle_id": 1, "slot_start": start, "chat_count": 1, "sheet_edited": 0}],
    )
    assert out[0]["activity"] is None


@pytest.mark.asyncio
async def test_solved_puzzles_chat_sets_the_scale_for_unsolved_ones():
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    start = now - datetime.timedelta(hours=3)
    solved_slots = [{"puzzle_id": 1, "slot_start": start + datetime.timedelta(minutes=5 * i),
                     "chat_count": 7 if i < 27 else 20, "sheet_edited": 0} for i in range(30)]
    out, _ = await _run(
        main=[_row(id=1, solved=1, start_time=start), _row(id=2, name="Beta", start_time=start)],
        slots=solved_slots + [{"puzzle_id": 2, "slot_start": start, "chat_count": 3, "sheet_edited": 0}],
    )
    by_id = {p["id"]: p for p in out}
    assert by_id[1]["activity"] is None
    # 31 slots with chat: 27 of 7 from the solved puzzle, one of 3, three of 20.
    # Nearest-rank 90th is the 28th: 7. Without the solved puzzle's slots it
    # would be the early default, 5.
    assert by_id[2]["activity"]["full_chat"] == 7
    assert by_id[2]["activity"]["bars"][0]["peak"] == 3


@pytest.mark.asyncio
async def test_no_start_no_slots_is_none_but_slots_alone_use_earliest_slot():
    import datetime
    first = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) \
        - datetime.timedelta(minutes=12)
    out, _ = await _run(
        main=[_row(id=1), _row(id=2, name="Beta")],
        slots=[{"puzzle_id": 2, "slot_start": first, "chat_count": 4, "sheet_edited": 0}],
    )
    by_id = {p["id"]: p for p in out}
    assert by_id[1]["activity"] is None
    assert sum(b["chat"] for b in by_id[2]["activity"]["bars"]) == 4
    assert len(by_id[2]["activity"]["bars"]) == 3


@pytest.mark.asyncio
async def test_a_failing_slots_query_costs_only_the_sparklines():
    """The sparkline is decoration: if its query fails (say migration 052 is not
    applied yet) the puzzle list must still load, just without activity."""
    import datetime

    class _SlotsDown(_Dispatcher):
        async def __call__(self, sql, params=()):
            if "FROM puzzle_activity_slots" in sql:
                raise RuntimeError("Table 'puzzle_activity_slots' doesn't exist")
            return await super().__call__(sql, params)

    fake = _SlotsDown(main=[_row(id=1, start_time=datetime.datetime(2026, 11, 1, 12, 0))])
    with patch.object(data, "fetch_all", fake):
        out = await data.get_hunt_puzzles(HUNT, "123")
    assert [p["id"] for p in out] == [1]
    assert out[0]["activity"] is None


@pytest.mark.asyncio
async def test_payload_answers_carry_effective_placements():
    """Placements reach the payload only through a feeds edge to a group that has
    a target. Answer 11 is placed on three groups: 5 (feeds, targeted -> kept),
    6 (informs only -> dropped), 7 (feeds but targetless -> dropped). Answer 12
    shows feeds_nothing passes through and a minis answer never carries placements."""
    out, _ = await _run(
        main=[
            _row(id=1, tag_group_id=5, tag_group_name="A", tag_edge_type="feeds",
                 tag_group_target_puzzle_id=90, feeds_nothing=1),
            _row(id=1, tag_group_id=6, tag_group_name="B", tag_edge_type="informs",
                 tag_group_target_puzzle_id=91),
            _row(id=1, tag_group_id=7, tag_group_name="C", tag_edge_type="feeds",
                 tag_group_target_puzzle_id=None),
        ],
        minis=[{"id": 2, "name": "Mini", "solved": 0, "solution": None,
                "channel_id": 901, "mini_of": 1}],
        answers=[
            {"id": 11, "puzzle_id": 1, "answer": "AAA", "position": 0, "feeds_nothing": 0},
            {"id": 12, "puzzle_id": 1, "answer": "BBB", "position": 1, "feeds_nothing": 1},
            {"id": 13, "puzzle_id": 2, "answer": "CCC", "position": 0, "feeds_nothing": 0},
        ],
        placements=[{"answer_id": 11, "tag_group_id": 5},
                    {"answer_id": 11, "tag_group_id": 6},
                    {"answer_id": 11, "tag_group_id": 7},
                    {"answer_id": 13, "tag_group_id": 5}],
    )

    puz = out[0]
    assert puz["feeds_nothing"] is True
    by_id = {a["id"]: a for a in puz["answers"]}
    assert by_id[11]["placements"] == [5]
    assert by_id[11]["feeds_nothing"] is False
    assert by_id[12]["feeds_nothing"] is True and by_id[12]["placements"] == []
    mini_ans = puz["mini_puzzles"][0]["answers"][0]
    assert mini_ans["placements"] == [] and mini_ans["feeds_nothing"] is False
    assert puz["mini_puzzles"][0]["feeds_nothing"] is False


# --- point 5: a child comes in the full puzzle shape -------------------------

def _child(**kw):
    """A child row as the child query returns it: the puzzle columns of the main
    query (no tag columns) plus mini_of."""
    base = {
        "id": 2, "name": "Child", "url": None, "channel_id": 901,
        "google_page_id": "C1", "google_sheet_id": "", "status": "Unstarted",
        "solved": 0, "on_solved_sheet": 0, "solution": None, "priority": None,
        "puzzle_type": "Mini", "notes": None, "start_time": None, "solve_time": None,
        "last_human_message_at": None, "last_author_name": None, "mini_of": 1,
    }
    base.update(kw)
    return base


@pytest.mark.asyncio
async def test_a_child_carries_what_the_ordinary_drawer_shows():
    """Two children with different values in every field, so a fold that reads
    the parent's row, or the other child's, disagrees."""
    import datetime
    spoke = datetime.datetime(2026, 12, 11, 9, 30, 0)
    out, _ = await _run(
        main=[_row(id=1, name="Parent", status="In progress", priority="low",
                   url="https://hunt.example/parent", notes='["parent note"]')],
        minis=[_child(id=2, name="One", status="Stuck", priority="high",
                      url="https://hunt.example/one", notes='["first", "second"]',
                      google_page_id="C1", channel_id=901,
                      last_human_message_at=spoke, last_author_name="Juno"),
               _child(id=3, name="Two", status="Unstarted", priority=None,
                      google_page_id="C2", channel_id=902)],
    )

    one, two = out[0]["mini_puzzles"]
    assert (one["status"], one["priority"], one["url"]) == ("Stuck", "high", "https://hunt.example/one")
    assert (two["status"], two["priority"], two["url"]) == ("Unstarted", None, None)
    assert one["notes"] == ["first", "second"] and two["notes"] == []
    assert one["last_activity"]["author"] == "Juno" and two["last_activity"] is None
    # Each child's own tab and thread, not the parent's.
    assert one["sheet_url"].endswith("#gid=C1") and "/LIVE/" in one["sheet_url"]
    assert two["sheet_url"].endswith("#gid=C2")
    assert one["discord_url"] == "https://discord.com/channels/123/901"
    assert two["discord_url"] == "https://discord.com/channels/123/902"
    assert one["mini_of"] == 1
    # What a child never is or has.
    for child in (one, two):
        assert child["is_meta"] is False and child["is_minimeta"] is False
        assert child["meta_kind"] is None and child["activity"] is None
        assert child["mini_puzzles"] == [] and child["rounds"] == []
        assert child["voice_url"] is None and child["feeds_nothing"] is False


@pytest.mark.asyncio
async def test_a_files_hunt_childs_sheet_is_its_tab_in_the_parents_file():
    hunt = {"id": 10, "google_sheet_id": "REF", "solved_sheet_id": "", "sheet_mode": "files"}
    out, _ = await _run(
        hunt=hunt,
        main=[_row(id=1, name="Parent", google_sheet_id="PARENTFILE", google_page_id="0")],
        minis=[_child(id=2, google_sheet_id="PARENTFILE", google_page_id="C7")],
    )
    url = out[0]["mini_puzzles"][0]["sheet_url"]
    assert "/PARENTFILE/" in url and url.endswith("#gid=C7")


@pytest.mark.asyncio
async def test_an_extra_sheet_attaches_to_the_child_it_belongs_to():
    """One sheet on the parent and one on the second child: attaching by the
    wrong id, or to top-level puzzles only, disagrees."""
    out, _ = await _run(
        main=[_row(id=1, name="Parent")],
        minis=[_child(id=2, name="One"), _child(id=3, name="Two")],
        sheets=[{"id": 7, "puzzle_id": 1, "puzzle_name": "parent scratch", "google_page_id": "P9",
                 "google_sheet_id": "", "on_solved_sheet": 0, "solver_tab": 0, "given_matching": 0, "tab_title": None},
                {"id": 8, "puzzle_id": 3, "puzzle_name": "child scratch", "google_page_id": "P10",
                 "google_sheet_id": "", "on_solved_sheet": 0, "solver_tab": 0, "given_matching": 0, "tab_title": None}],
    )
    one, two = out[0]["mini_puzzles"]
    assert [s["name"] for s in out[0]["sheets"]] == ["parent scratch"]
    assert one["sheets"] == []
    assert [(s["name"], s["id"]) for s in two["sheets"]] == [("child scratch", 8)]
