"""Pure tests for the contribution table row model (Milestone D).

Tasks 3 + 4 of docs/superpowers/plans/2026-06-25-milestone-d-sheet-generation.md.
No Google, no DB — contribution_rows is a pure function. Authored test-first (Opus); implementation lands separately.
"""
from bot.core.contribution import contribution_has_image
from bot.core.contribution import contribution_rows as _contribution_rows
from bot.core.sheet_location import Link
from bot.store.answer_data import AnswerData
from bot.store.puzzle_data import PuzzleData
from bot.core.table_reconcile import plan_rows


def contribution_rows(*args, **kwargs):
    """The pre-Image-column layout (4 cells, evidence "content"): every test
    below that predates the Image column keeps its exact expectations."""
    kwargs.setdefault("image_column", False)
    return _contribution_rows(*args, **kwargs)


def _p(id, name, solution=None, tag_edges=None):
    p = PuzzleData()
    p.id = id
    p.name = name
    p.solution = solution
    p.tag_edges = tag_edges or {}
    return p


# --- Task 3: contribution_rows (feeds / informs / none + evidence) ---------

def test_feeds_member_makes_feeder_row():
    feeder = _p(2, "Alpha", solution="WORD", tag_edges={5: {"feeds"}})
    rows = contribution_rows(tag_group_id=5, members=[feeder], evidence=[])
    assert rows == [["feeds:2", "Alpha", "Feeder", "WORD"]]


def test_none_member_makes_group_row_no_answer():
    grp = _p(3, "Beta", solution="X", tag_edges={5: {"none"}})
    rows = contribution_rows(tag_group_id=5, members=[grp], evidence=[])
    assert rows == [["none:3", "Beta", "Group", ""]]


def test_bare_informs_edge_makes_one_keyless_information_row():
    inf = _p(4, "Gamma", tag_edges={5: {"informs"}})
    rows = contribution_rows(tag_group_id=5, members=[inf], evidence=[])
    assert rows == [["informs:4", "Gamma", "Information", ""]]


def test_informs_with_evidence_makes_one_row_per_datum_and_drops_bare():
    inf = _p(4, "Gamma", tag_edges={5: {"informs"}})
    ev = [{"id": 11, "source_puzzle_id": 4, "content": "is blue"},
          {"id": 12, "source_puzzle_id": 4, "content": "near water"}]
    rows = contribution_rows(tag_group_id=5, members=[inf], evidence=ev)
    assert rows == [
        ["informs:4:11", "Gamma", "Information", "is blue"],
        ["informs:4:12", "Gamma", "Information", "near water"],
    ]


def test_unsolved_feeder_has_blank_answer():
    feeder = _p(2, "Alpha", solution=None, tag_edges={5: {"feeds"}})
    rows = contribution_rows(tag_group_id=5, members=[feeder], evidence=[])
    assert rows == [["feeds:2", "Alpha", "Feeder", ""]]


def test_transitive_subtree_member_with_no_edge_renders_as_feeder():
    # A runaround ('subtree') member reached via a 'feeds' chain through sub-metas
    # carries NO edge to THIS group (its feeds edge points at the sub-meta). It is
    # still a feeder answer and must render as one — otherwise the runaround sheet
    # shows only its direct feeders.
    deep = _p(2, "OldTestament", solution="FABRICATION", tag_edges={1396: {"feeds"}})
    rows = contribution_rows(tag_group_id=1400, members=[deep], evidence=[])
    assert rows == [["feeds:2", "OldTestament", "Feeder", "FABRICATION"]]


def test_transitive_unsolved_subtree_member_renders_blank_feeder():
    deep = _p(7, "Paul", solution=None, tag_edges={1397: {"feeds"}})
    rows = contribution_rows(tag_group_id=1400, members=[deep], evidence=[])
    assert rows == [["feeds:7", "Paul", "Feeder", ""]]


def test_feeds_and_informs_member_emits_both_rows():
    p = _p(8, "Octo", solution="ANSWER", tag_edges={5: {"feeds", "informs"}})
    evidence = [{"id": 1, "source_puzzle_id": 8, "content": "a clue"}]
    rows = contribution_rows(tag_group_id=5, members=[p], evidence=evidence)
    keys = {r[0] for r in rows}
    assert "feeds:8" in keys
    assert "informs:8:1" in keys


def test_bare_informs_with_no_evidence_still_renders():
    p = _p(9, "Nine", tag_edges={5: {"informs"}})
    rows = contribution_rows(tag_group_id=5, members=[p], evidence=[])
    assert rows == [["informs:9", "Nine", "Information", ""]]


# --- Sourceless evidence (Plan A) -----------------------------------------
# Evidence with no source puzzle has no member row to hang from, so it is
# appended under its own key namespace after the member loop.

def test_sourceless_evidence_gets_its_own_row():
    rows = contribution_rows(
        tag_group_id=5, members=[],
        evidence=[{"id": 9, "source_puzzle_id": None,
                   "source_label": "Harbour map", "content": "three anchors"}],
    )
    assert rows == [["informs:free:9", "Harbour map", "Information", "three anchors"]]


def test_sourceless_rows_come_after_member_rows():
    feeder = _p(2, "Alpha", solution="WORD", tag_edges={5: {"feeds"}})
    rows = contribution_rows(
        tag_group_id=5, members=[feeder],
        evidence=[{"id": 9, "source_puzzle_id": None,
                   "source_label": "Harbour map", "content": "three anchors"}],
    )
    assert rows[0][0] == "feeds:2"
    assert rows[-1][0] == "informs:free:9"


def test_multiple_sourceless_items_keep_their_given_order():
    """The docstring promises "sourceless evidence last, in the given order".
    With a single item that clause is unfalsifiable — reversing the list changes
    nothing observable — so it takes two to pin it. The ids descend so that a
    stray sort by id would fail rather than accidentally agree.
    """
    rows = contribution_rows(
        tag_group_id=5, members=[],
        evidence=[
            {"id": 9, "source_puzzle_id": None, "content": "first"},
            {"id": 3, "source_puzzle_id": None, "content": "second"},
        ],
    )
    assert [r[0] for r in rows] == ["informs:free:9", "informs:free:3"]
    assert [r[3] for r in rows] == ["first", "second"]


def test_sourceless_label_falls_back_to_an_em_dash():
    """Evidence with neither a source puzzle nor a label still renders."""
    rows = contribution_rows(
        tag_group_id=5, members=[],
        evidence=[{"id": 9, "source_puzzle_id": None, "content": "a fact"}],
    )
    assert rows[0][1] == "—"


def test_sourced_evidence_is_unaffected():
    """Rows with a source_puzzle_id keep their existing key and grouping."""
    inf = _p(4, "Gamma", tag_edges={5: {"informs"}})
    rows = contribution_rows(
        tag_group_id=5, members=[inf],
        evidence=[{"id": 4, "source_puzzle_id": 4, "content": "a datum"}],
    )
    assert rows == [["informs:4:4", "Gamma", "Information", "a datum"]]


def test_sourceless_evidence_does_not_leak_into_member_grouping():
    """A sourceless item must not be grouped under a member with no evidence,
    which would blank that member's own bare-edge row."""
    inf = _p(4, "Gamma", tag_edges={5: {"informs"}})
    rows = contribution_rows(
        tag_group_id=5, members=[inf],
        evidence=[{"id": 9, "source_puzzle_id": None, "content": "a fact"}],
    )
    assert rows[0] == ["informs:4", "Gamma", "Information", ""]
    assert rows[1][0] == "informs:free:9"


def test_link_for_wraps_every_member_name_in_row_order_and_leaves_free_evidence_plain():
    live = _p(2, "Live", tag_edges={5: {"feeds"}})
    done = _p(3, "Done", solution="WORD", tag_edges={5: {"feeds"}})
    inf = _p(4, "Inf", tag_edges={5: {"informs"}})
    pooled = _p(6, "Pool", tag_edges={5: {"none"}})
    sub = _p(7, "Sub")
    evidence = [{"id": 9, "source_puzzle_id": None, "source_label": "Canvas",
                 "content": "fact"}]
    rows = contribution_rows(5, [live, done, inf, pooled, sub], evidence,
                             link_for=lambda p: f"url/{p.id}")
    assert [(r[0], r[1]) for r in rows] == [
        ("feeds:2", Link("Live", "url/2")),
        ("feeds:3", Link("Done", "url/3")),
        ("informs:4", Link("Inf", "url/4")),
        ("none:6", Link("Pool", "url/6")),
        ("feeds:7", Link("Sub", "url/7")),
        ("informs:free:9", "Canvas"),
    ]


def test_link_for_wraps_each_informs_evidence_row_name():
    inf = _p(4, "Inf", tag_edges={5: {"informs"}})
    ev = [{"id": 1, "source_puzzle_id": 4, "content": "a"},
          {"id": 2, "source_puzzle_id": 4, "content": "b"}]
    rows = contribution_rows(5, [inf], ev, link_for=lambda p: None)
    assert [r[1] for r in rows] == [Link("Inf", None), Link("Inf", None)]


# --- Stage 3 Task 5: one row per placed answer ------------------------------

def _a(id, text, position, placements):
    return AnswerData(id=id, answer=text, position=position, placements=list(placements))


def _pa(id, answers, solution=None, edges=None):
    p = _p(id, "Alpha", solution=solution, tag_edges=edges if edges is not None else {5: {"feeds"}})
    p.answers = answers
    return p


def test_feeds_row_per_placed_answer():
    # position order deliberately differs from id order
    p = _pa(2, [_a(11, "SECOND", 1, [5]), _a(10, "FIRST", 0, [5])])
    rows = contribution_rows(5, [p], [])
    assert rows == [["feeds:2:a10", "Alpha (1 of 2)", "Feeder", "FIRST"],
                    ["feeds:2:a11", "Alpha (2 of 2)", "Feeder", "SECOND"]]


def test_feeds_only_answers_placed_here_get_rows():
    p = _pa(2, [_a(10, "HERE", 0, [5]), _a(11, "ELSEWHERE", 1, [9])])
    assert contribution_rows(5, [p], []) == [["feeds:2:a10", "Alpha (1 of 2)", "Feeder", "HERE"]]


def test_feeds_no_row_when_solved_with_answers_elsewhere():
    # A solved puzzle has nothing to come here (user, 2026-12-06; 2026-11-29 had
    # dropped the row for every puzzle).
    p = _pa(2, [_a(10, "X", 0, [9]), _a(11, "Y", 1, [])], solution="X/Y")
    p.solved = True
    assert contribution_rows(5, [p], []) == []


def test_feeds_pending_row_when_unsolved_with_no_answer_here():
    # Tagged here with answers still to come: a blank pending row, like any
    # unsolved feeder (user, 2026-12-06, reversing 2026-11-29's "no row"), named
    # "? of n" for a multi-answer puzzle (user, 2026-12-09).
    p = _pa(2, [_a(10, "X", 0, [9])], solution="X")
    p.expected_answers = 3
    assert contribution_rows(5, [p], []) == [["feeds:2", "Alpha (? of 3)", "Feeder", ""]]


# --- the pending row's "? of n" (user, 2026-12-09) ---------------------------

def test_pending_row_unconfirmed_count_is_one_more_than_the_answers_so_far():
    # Case 1: two answers on another meta, count never set: the one to come is the third.
    p = _pa(2, [_a(10, "ONE", 0, [9]), _a(11, "TWO", 1, [9])], solution="ONE/TWO")
    p.expected_answers, p.expected_answers_confirmed = 2, False
    assert contribution_rows(5, [p], []) == [["feeds:2", "Alpha (? of 3?)", "Feeder", ""]]


def test_answer_rows_of_an_unsolved_unconfirmed_puzzle_agree_with_its_pending_row():
    # The Tailor: FIRST and SECOND on Puzzles (9), tagged to Test (5), no count set. Both
    # sheets tell the same story: "1 of 3?", "2 of 3?" there and "? of 3?" here.
    p = _pa(2, [_a(10, "FIRST", 0, [9]), _a(11, "SECOND", 1, [9])], solution="FIRST/SECOND")
    p.expected_answers, p.expected_answers_confirmed = 2, False
    p.tag_edges = {5: {"feeds"}, 9: {"feeds"}}
    assert [r[1] for r in contribution_rows(9, [p], [])] == ["Alpha (1 of 3?)", "Alpha (2 of 3?)"]
    assert [r[1] for r in contribution_rows(5, [p], [])] == ["Alpha (? of 3?)"]


def test_answer_rows_once_solved_count_only_the_answers_it_has():
    p = _pa(2, [_a(10, "FIRST", 0, [9]), _a(11, "SECOND", 1, [9])], solution="FIRST/SECOND",
            edges={9: {"feeds"}})
    p.expected_answers, p.expected_answers_confirmed = 2, False
    p.solved = True
    assert [r[1] for r in contribution_rows(9, [p], [])] == ["Alpha (1 of 2)", "Alpha (2 of 2)"]


def test_pending_row_unconfirmed_count_above_the_answers_wins():
    p = _pa(2, [_a(10, "ONE", 0, [9])], solution="ONE")
    p.expected_answers, p.expected_answers_confirmed = 4, False
    assert contribution_rows(5, [p], []) == [["feeds:2", "Alpha (? of 4?)", "Feeder", ""]]


def test_pending_row_with_no_answers_yet_uses_the_confirmed_count():
    # Case 2: unsolved, no answers anywhere, expects 3.
    p = _pa(2, [])
    p.expected_answers = 3
    assert contribution_rows(5, [p], []) == [["feeds:2", "Alpha (? of 3)", "Feeder", ""]]


def test_pending_row_with_no_answers_yet_and_an_unconfirmed_count():
    p = _pa(2, [])
    p.expected_answers, p.expected_answers_confirmed = 3, False
    assert contribution_rows(5, [p], []) == [["feeds:2", "Alpha (? of 3?)", "Feeder", ""]]


def test_pending_row_of_a_single_answer_puzzle_is_the_plain_name():
    # Case 3: an ordinary unsolved feeder, confirmed or not.
    for confirmed in (True, False):
        p = _pa(2, [])
        p.expected_answers_confirmed = confirmed
        assert contribution_rows(5, [p], []) == [["feeds:2", "Alpha", "Feeder", ""]]


def test_pending_row_suffix_rides_inside_the_link():
    p = _pa(2, [])
    p.expected_answers = 3
    rows = contribution_rows(5, [p], [], link_for=lambda q: "u")
    assert rows[0][1] == Link("Alpha (? of 3)", "u")


def test_solved_puzzle_with_no_answers_keeps_its_plain_placeholder():
    p = _pa(2, [], solution="DONE")
    p.solved = True
    p.expected_answers = 3
    assert contribution_rows(5, [p], []) == [["feeds:2", "Alpha", "Feeder", "DONE"]]


def test_feeds_pending_row_rekeys_in_place_when_an_answer_lands():
    plan = plan_rows([(5, ["feeds:2", "Alpha", "Feeder", ""])],
                     [["feeds:2:a11", "Alpha (2 of 3)", "Feeder", "TWO"]], header_row=4)
    assert plan.updates == [(5, ["feeds:2:a11", "Alpha (2 of 3)", "Feeder", "TWO"])]
    assert plan.deletes == [] and plan.appends == []


def test_k_of_n_only_second_placed_here():
    p = _pa(2, [_a(10, "ONE", 0, [9]), _a(11, "TWO", 1, [5])])
    assert contribution_rows(5, [p], []) == [["feeds:2:a11", "Alpha (2 of 2)", "Feeder", "TWO"]]


def test_k_of_n_unconfirmed_expected_shows_question_mark():
    p = _pa(2, [_a(10, "ONE", 0, [5]), _a(11, "TWO", 1, [5])])
    p.expected_answers = 3
    p.expected_answers_confirmed = False
    names = [r[1] for r in contribution_rows(5, [p], [])]
    assert names == ["Alpha (1 of 3?)", "Alpha (2 of 3?)"]


def test_k_of_n_confirmed_expected_no_question_mark():
    p = _pa(2, [_a(10, "ONE", 0, [5])])
    p.expected_answers = 3
    names = [r[1] for r in contribution_rows(5, [p], [])]
    assert names == ["Alpha (1 of 3)"]


def test_k_of_n_link_text_carries_suffix():
    p = _pa(2, [_a(10, "ONE", 0, [5]), _a(11, "TWO", 1, [5])])
    rows = contribution_rows(5, [p], [], link_for=lambda q: "u")
    assert rows[0][1] == Link("Alpha (1 of 2)", "u")


def test_single_answer_plain_name():
    p = _pa(2, [_a(10, "ONE", 0, [5])])
    assert contribution_rows(5, [p], []) == [["feeds:2:a10", "Alpha", "Feeder", "ONE"]]


def test_feeds_placeholder_unsolved_and_completed():
    unsolved = _pa(2, [])
    done = _pa(3, [], solution="\u2705")
    assert contribution_rows(5, [unsolved], []) == [["feeds:2", "Alpha", "Feeder", ""]]
    assert contribution_rows(5, [done], []) == [["feeds:3", "Alpha", "Feeder", "\u2705"]]


def test_subtree_member_rows_per_answer():
    p = _pa(2, [_a(10, "ONE", 0, []), _a(11, "TWO", 1, [9])], edges={})
    assert contribution_rows(5, [p], []) == [["feeds:2:a10", "Alpha (1 of 2)", "Feeder", "ONE"],
                                             ["feeds:2:a11", "Alpha (2 of 2)", "Feeder", "TWO"]]


def test_single_answer_row_rekeys_in_place():
    plan = plan_rows([(5, ["feeds:2", "Alpha", "Feeder", ""])],
                     [["feeds:2:a10", "Alpha", "Feeder", "ONE"]], header_row=4)
    assert plan.updates == [(5, ["feeds:2:a10", "Alpha", "Feeder", "ONE"])]
    assert plan.deletes == [] and plan.appends == []


# --- Subpuzzle stage 2a: a parent's minis on its group's table --------------

def _mini(id, name, group_id, answers=(), solved=False, expected=1, confirmed=True):
    p = _p(id, name)
    p.mini_group_id = group_id
    p.answers = list(answers)
    p.solved = solved
    p.expected_answers = expected
    p.expected_answers_confirmed = confirmed
    return p


def test_a_mini_shows_every_answer_without_placements():
    # No placements on either answer: a feeder would show a pending row; a mini
    # shows every answer.
    m = _mini(7, "M", 3, [_a(11, "A", 0, []), _a(12, "B", 1, [])], solved=True, expected=2)
    assert contribution_rows(3, [m], []) == [
        ["subpuzzle:7:a11", "M (1 of 2)", "Subpuzzle", "A"],
        ["subpuzzle:7:a12", "M (2 of 2)", "Subpuzzle", "B"],
    ]


def test_an_unsolved_mini_shows_a_pending_row():
    n = _mini(8, "N", 3)
    assert contribution_rows(3, [n], []) == [["subpuzzle:8", "N", "Subpuzzle", ""]]
    o = _mini(9, "O", 3, expected=3)
    assert contribution_rows(3, [o], []) == [["subpuzzle:9", "O (? of 3)", "Subpuzzle", ""]]


def test_a_solved_mini_with_no_answers_shows_its_legacy_solution():
    m = _mini(10, "L", 3, solved=True)
    m.solution = "word"
    assert contribution_rows(3, [m], []) == [["subpuzzle:10", "L", "Subpuzzle", "WORD"]]


def test_minis_and_feeders_share_the_table():
    m = _mini(7, "M", 3, [_a(11, "A", 0, [])], solved=True)
    f = _p(2, "F", tag_edges={3: {"feeds"}})
    f.answers = [_a(20, "FA", 0, [3])]
    f.solved = True
    rows = contribution_rows(3, [m, f], [])
    assert [r[2] for r in rows] == ["Subpuzzle", "Feeder"]
    assert [r[0] for r in rows] == ["subpuzzle:7:a11", "feeds:2:a20"]


def test_a_mini_with_an_edge_to_its_own_group_yields_only_mini_rows():
    # A stray visible edge to the mini's own group (never refused in a mini's
    # thread) must not add a Feeder row beside its Subpuzzle row.
    m = _mini(7, "M", 3, [_a(11, "A", 0, [3])], solved=True)
    m.tag_edges = {3: {"feeds", "none"}}
    assert contribution_rows(3, [m], []) == [["subpuzzle:7:a11", "M", "Subpuzzle", "A"]]


def test_a_mini_of_another_group_gets_no_row_here():
    # A mini's answers go only in its own target's roll-up (user, 2026-12-12):
    # a mini whose subpuzzle tag points at group 4 yields nothing on group 3's
    # table, with no edge here (the subtree branch) or with a stray edge here.
    m = _mini(7, "M", 4, [_a(11, "A", 0, [3])], solved=True)
    assert contribution_rows(3, [m], []) == []
    m.tag_edges = {3: {"feeds", "none", "informs"}}
    assert contribution_rows(3, [m], [{"id": 9, "source_puzzle_id": 7, "content": "c"}]) == []


def test_old_mini_rows_are_rekeyed_in_place():
    a11 = ["subpuzzle:7:a11", "M (1 of 2)", "Subpuzzle", "A"]
    a12 = ["subpuzzle:7:a12", "M (2 of 2)", "Subpuzzle", "B"]
    n = ["subpuzzle:8", "N", "Subpuzzle", ""]
    plan = plan_rows([(5, ["feeds:7", "M", "Feeder", "A", "solver note"]),
                      (6, ["feeds:8", "N", "Feeder", ""])],
                     [a11, a12, n], header_row=4)
    assert plan.updates == [(5, a11), (6, n)]
    assert plan.deletes == []
    assert plan.appends == [a12]


# --- Image column (evidence note and image link in separate cells) ----------

def test_image_column_evidence_row_has_note_and_link():
    inf = _p(4, "Gamma", tag_edges={5: {"informs"}})
    ev = [{"id": 11, "source_puzzle_id": 4, "content": "is blue\nhttp://x/api/media/3",
           "note": "is blue", "image_url": "http://x/api/media/3"}]
    rows = _contribution_rows(tag_group_id=5, members=[inf], evidence=ev)
    assert rows == [["informs:4:11", "Gamma", "Information", "is blue",
                     Link("image", "http://x/api/media/3")]]


def test_image_column_evidence_without_image_has_blank_fifth_cell():
    inf = _p(4, "Gamma", tag_edges={5: {"informs"}})
    ev = [{"id": 12, "source_puzzle_id": 4, "content": "near water",
           "note": "near water", "image_url": ""}]
    rows = _contribution_rows(tag_group_id=5, members=[inf], evidence=ev)
    assert rows == [["informs:4:12", "Gamma", "Information", "near water", ""]]


def test_image_column_sourceless_evidence_row_has_link():
    ev = [{"id": 9, "source_puzzle_id": None, "source_label": "Harbour map",
           "content": "x", "note": "three anchors", "image_url": "http://x/api/media/7"}]
    rows = _contribution_rows(tag_group_id=5, members=[], evidence=ev)
    assert rows == [["informs:free:9", "Harbour map", "Information", "three anchors",
                     Link("image", "http://x/api/media/7")]]


def test_image_column_other_rows_are_five_cells_blank_at_index_four():
    feeder = _p(2, "Alpha", solution="WORD", tag_edges={5: {"feeds"}})
    grp = _p(3, "Beta", tag_edges={5: {"none"}})
    bare = _p(4, "Gamma", tag_edges={5: {"informs"}})
    rows = _contribution_rows(tag_group_id=5, members=[feeder, grp, bare], evidence=[])
    assert rows == [["feeds:2", "Alpha", "Feeder", "WORD", ""],
                    ["none:3", "Beta", "Group", "", ""],
                    ["informs:4", "Gamma", "Information", "", ""]]


def test_legacy_layout_keeps_four_cells_and_content():
    inf = _p(4, "Gamma", tag_edges={5: {"informs"}})
    ev = [{"id": 11, "source_puzzle_id": 4, "content": "is blue\nhttp://x/api/media/3",
           "note": "is blue", "image_url": "http://x/api/media/3"}]
    rows = _contribution_rows(tag_group_id=5, members=[inf], evidence=ev,
                              image_column=False)
    assert rows == [["informs:4:11", "Gamma", "Information",
                     "is blue\nhttp://x/api/media/3"]]


def test_contribution_has_image():
    assert contribution_has_image(["key", "Source", "Type", "Content", "Image", "Theory"])
    assert not contribution_has_image(["key", "Source", "Type", "Content", "Theory"])
    assert not contribution_has_image(["key", "Answer", "Length", "Notes"])
    assert not contribution_has_image(["key", "Source", "Type", "Content"])
