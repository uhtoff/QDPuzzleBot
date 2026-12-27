from bot.core import matching as m
from bot.core.sheet_location import Link
from bot.store.answer_data import AnswerData
from bot.core.table_reconcile import plan_rows
from tests.conftest import make_puzzle, make_round
from tests.test_matching import EARTH, FIRE, M1_ID, SKY, SUN, WATER, _fixture, _pid


def _fx():
    groups, puzzles = _fixture()
    for p in puzzles:  # the fixture's answers carry no ids; give each a stable one
        for i, a in enumerate(p.answers or [], start=1):
            a.id = p.id * 10 + i
            a.position = i
    return groups, puzzles


def _key(puzzles, name, text):
    p = _pid(puzzles, name)
    a = next(a for a in p.answers if a.answer == text)
    return f"a:{p.id}:{a.id}"


def _link(p):
    return f"http://x/{p.id}"


def test_feeders_rows_assigned_to():
    groups, puzzles = _fx()
    rows = m.feeders_rows(groups, puzzles, _link)
    got = {r[0]: r[4] for r in rows}
    assert got == {
        _key(puzzles, "P1", "KIWI"): "Fire",
        "p:2": "Fire",
        _key(puzzles, "P3", "FIG"): "Fire",
        _key(puzzles, "P4", "LEMON"): "Fire",
        _key(puzzles, "P4", "LIME"): "",
        _key(puzzles, "P5", "PEAR"): "Water",
        "p:6": "",
        _key(puzzles, "P7", "PLUM"): "",
        _key(puzzles, "P8", "DATE"): "Feeds nothing",
        "p:9": "Feeds nothing",
        "p:10": "No answer",
        _key(puzzles, "P11", "GRAPE"): "Earth",
        _key(puzzles, "P12", "OLIVE"): "Earth",
        _key(puzzles, "P13", "MELON"): "Earth",
        _key(puzzles, "P14", "PEACH"): "",
        # A target puzzle's answer is a row like any other (ruling 1b, 2026-12-11).
        _key(puzzles, "M1", "EMBER"): "Sun",
    }
    by_key = {r[0]: r for r in rows}
    assert by_key["p:10"][2] == "✅"
    assert by_key["p:2"][2] == ""
    assert by_key["p:2"][3] == ""
    assert by_key[_key(puzzles, "P4", "LEMON")][2:4] == ["LEMON", 5]
    assert by_key[_key(puzzles, "P4", "LEMON")][1] == Link("P4", "http://x/4")
    # sorted by puzzle id
    pids = [int(r[0].split(":")[1]) for r in rows]
    assert pids == sorted(pids)


def test_feeders_rows_answers_in_position_order_and_length():
    groups, puzzles = _fx()
    p = _pid(puzzles, "P4")
    p.answers[0].position, p.answers[1].position = 2, 1
    p.answers[0].answer = "TWO WORDS"
    rows = [r for r in m.feeders_rows(groups, puzzles, None) if r[0].startswith("a:4:")]
    assert [r[2] for r in rows] == ["LIME", "TWO WORDS"]
    assert rows[1][3] == 8
    assert rows[0][1] == Link("P4", None)


def test_feeders_rows_list_a_target_puzzle_like_any_puzzle():
    """Ruling 1c (user, 2026-12-11), fully the same: an unsolved target puzzle is a
    placeholder row (tagged feeds: the group it feeds), and one assigned nowhere says
    so by name, answer or not, so "Is empty" finds ordinary puzzles only (user,
    2026-12-27; blank before). A child puzzle (P15) is still no row."""
    groups, puzzles = _fx()
    tagged = make_puzzle(id=102, name="M2", is_target=True)
    tagged.add_edge(SUN, "feeds")
    loose = make_puzzle(id=103, name="M3", is_target=True)
    _pid(puzzles, "M1").answers.append(AnswerData(id=77, answer="ASH", placements=[]))
    rows = {r[0]: r for r in m.feeders_rows(groups, puzzles + [tagged, loose], _link)}
    assert rows["p:102"][4] == "Sun"
    assert rows["p:103"][4] == "Meta answer"
    assert rows[f"a:{M1_ID}:77"][2:5] == ["ASH", 3, "Meta answer"]
    assert not any(k.split(":")[1] == "15" for k in rows)


def test_blank_assigned_to_count_equals_unassigned():
    groups, puzzles = _fx()
    rows = m.feeders_rows(groups, puzzles, _link)
    # The fixture has four unassigned feeding answers, each a blank Assigned to.
    assert sum(1 for r in rows if r[4] == "") == 4


def test_metas_rows():
    groups, puzzles = _fx()
    _pid(puzzles, "M1").solved = True
    _pid(puzzles, "M1").solution = "ember"
    rows = m.metas_rows(groups, puzzles, _link)
    # Sun, fed only by the target puzzle M1, is a row too (ruling 1e, 2026-12-11),
    # with M1's EMBER counted on it (ruling 1a).
    assert [r[0] for r in rows] == [f"m:{g}" for g in (FIRE, WATER, SKY, EARTH, SUN)]
    assert [r[3:] for r in rows] == [
        [3, 1, "5", 1], [1, "", "6?", 5], [0, 1, "", ""], [3, "", "2", -1], [1, "", "3", 2]]
    assert rows[0][1] == Link("Fire", f"http://x/{M1_ID}")
    assert rows[0][2] == "EMBER"
    assert rows[1][1] == Link("Water", None)  # target not among puzzles
    assert rows[1][2] == ""


def test_assigned_to_text_excluded_vs_plain_unassigned():
    groups, puzzles = _fx()
    target_of = {g.id: g.target_puzzle_id for g in groups}
    name_of = {g.id: g.name for g in groups}
    p = _pid(puzzles, "P8")
    assert m.assigned_to_text(p, p.answers[0], name_of, target_of) == "Feeds nothing"
    p.answers[0].feeds_nothing = False
    assert m.assigned_to_text(p, p.answers[0], name_of, target_of) == ""


def _in_round3(puzzle, edge="none"):
    """Put *puzzle* in Round 3, a plain group (no target)."""
    puzzle.add_edge(9, edge)
    return make_round(id=9, name="Round 3")


def test_a_plain_group_is_named_for_what_feeds_no_meta():
    groups, puzzles = _fx()
    for name in ("P4", "P6", "P7", "P8", "P10"):
        plain = _in_round3(_pid(puzzles, name))
    got = {r[0]: r[4] for r in m.feeders_rows(groups + [plain], puzzles, _link)}
    assert got[_key(puzzles, "P7", "PLUM")] == "Round 3"
    assert got["p:6"] == "Round 3"                               # unsolved
    assert got[_key(puzzles, "P4", "LIME")] == "Round 3"         # unplaced: the group
    assert got[_key(puzzles, "P4", "LEMON")] == "Fire"           # placed: the meta alone
    assert got[_key(puzzles, "P8", "DATE")] == "Feeds nothing"   # a choice, kept
    assert got["p:10"] == "No answer"
    assert got[_key(puzzles, "P14", "PEACH")] == ""              # in no group


def test_a_group_with_a_target_is_not_a_plain_group():
    groups, puzzles = _fx()
    _pid(puzzles, "P6").add_edge(FIRE, "none")
    _pid(puzzles, "P7").add_edge(FIRE, "informs")
    got = {r[0]: r[4] for r in m.feeders_rows(groups, puzzles, _link)}
    assert got["p:6"] == "" and got[_key(puzzles, "P7", "PLUM")] == ""


def test_a_loose_meta_in_a_plain_group_names_the_group():
    groups, puzzles = _fx()
    loose = make_puzzle(id=103, name="M3", is_target=True)
    plain = _in_round3(loose)
    rows = {r[0]: r for r in m.feeders_rows(groups + [plain], puzzles + [loose], _link)}
    assert rows["p:103"][4] == "Round 3"


def _row(n, key):
    return (n, [key, "x", "note"])


def test_rekey_via_plan_rows():
    # (a) placeholder gains answers
    plan = plan_rows([_row(5, "p:7")], [["a:7:31"], ["a:7:32"]], 4)
    assert plan.updates == [(5, ["a:7:31"])]
    assert plan.appends == [["a:7:32"]]
    assert plan.deletes == []
    # (b) answers collapse to a placeholder
    plan = plan_rows([_row(5, "a:7:31"), _row(6, "a:7:32")], [["p:7"]], 4)
    assert plan.updates == [(5, ["p:7"])]
    assert plan.deletes == [6]
    assert plan.appends == []
    # (c) one of two answers removed
    plan = plan_rows([_row(5, "a:7:31"), _row(6, "a:7:32")], [["a:7:31"]], 4)
    assert plan.updates == [(5, ["a:7:31"])]
    assert plan.deletes == [6]
    assert plan.appends == []


# --- the "Target of" column (ruling 1c, 2026-12-11): new tabs only -----------------

WIDE = ["key", "Puzzle", "Answer", "Length", "Assigned to", "Target of", "Notes"]
NARROW = ["key", "Puzzle", "Answer", "Length", "Assigned to", "Notes"]


def test_feeders_has_target_of_reads_the_tables_own_header():
    assert m.feeders_has_target_of(WIDE) is True
    assert m.feeders_has_target_of(NARROW) is False       # a tab made before the column
    assert m.feeders_has_target_of(NARROW + ["Target of"]) is False  # a solver's own column
    assert m.feeders_has_target_of([]) is False


def test_feeders_rows_target_of_names_the_group_a_puzzle_is_the_target_of():
    groups, puzzles = _fx()
    narrow = {r[0]: r for r in m.feeders_rows(groups, puzzles, _link)}
    wide = {r[0]: r for r in m.feeders_rows(groups, puzzles, _link, target_of=True)}
    assert all(len(r) == 5 for r in narrow.values())
    assert all(len(r) == 6 for r in wide.values())
    assert wide[_key(puzzles, "M1", "EMBER")][5] == "Fire"   # M1 is Fire's target puzzle
    assert wide[_key(puzzles, "P1", "KIWI")][5] == ""
    assert wide["p:2"][5] == ""
    # The first five columns are the same either way.
    assert {k: r[:5] for k, r in wide.items()} == narrow
