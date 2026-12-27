from bot.cogs.puzzles_gsheet import GoogleSheets as G
from bot.core.matching import GIVEN_LAYOUT, HUNT_LAYOUT
from bot.core.sheet_tables import (
    contribution_table_name, given_answers_table_name, given_minis_table_name,
    page_table_renames,
)


def test_hunt_layout_formulas_equal_todays_constants():
    assert HUNT_LAYOUT.needed_formula() == G.MATCHING_NEEDED_FORMULA
    assert HUNT_LAYOUT.unassigned_formula() == G.MATCHING_UNASSIGNED_FORMULA
    assert HUNT_LAYOUT.warning_formula() == G.MATCHING_WARNING_FORMULA
    # A meta's own unassigned answer greys only while the tick box leaves it out.
    assert HUNT_LAYOUT.grey_rule_formula() == '=AND($E8<>"",OR($E8<>"Meta answer",$E$3<>TRUE))'
    assert HUNT_LAYOUT.header_rows() == [
        ["Answers still needed:", G.MATCHING_NEEDED_FORMULA, "Unassigned:",
         G.MATCHING_UNASSIGNED_FORMULA, "", G.MATCHING_WARNING_FORMULA],
        [G.MATCHING_FILTER_TIP, "", "", "", "", ""]]


def test_hunt_layout_matches_the_cogs_constants():
    assert list(HUNT_LAYOUT.upper_header) == G.MATCHING_METAS_HEADER
    assert list(HUNT_LAYOUT.lower_header) == G.MATCHING_FEEDERS_HEADER
    assert HUNT_LAYOUT.upper_row == G.MATCHING_METAS_ROW
    assert HUNT_LAYOUT.lower_row == G.MATCHING_FEEDERS_ROW
    assert HUNT_LAYOUT.tip == G.MATCHING_FILTER_TIP
    assert HUNT_LAYOUT.pin_first is True


def test_grey_rule_row_knows_both_versions_and_nobody_elses():
    row = HUNT_LAYOUT.grey_rule_row
    assert row('=$E8<>""') == 8
    assert row('=$E21<>""') == 21                       # rows were added above it
    assert row(HUNT_LAYOUT.grey_rule_formula(21)) == 21
    assert row('=$D8<>""') is None                      # another column: a solver's rule
    assert row('=$E8="FIRE"') is None
    assert row('') is None


def test_given_layout_formulas():
    assert GIVEN_LAYOUT.needed_formula() == '=SUMIFS(F3:F,A3:A,"m:*",F3:F,">0")'
    assert GIVEN_LAYOUT.unassigned_formula() == '=COUNTIFS(A3:A,"a:*",D3:D,"")'
    assert GIVEN_LAYOUT.grey_rule_formula() == '=$D8<>""'
    warning = GIVEN_LAYOUT.warning_formula()
    assert '"^a:"' in warning and "D3:D" in warning and "E1-SUM" in warning
    assert warning == (
        '=IFERROR(LET(h,E1-SUM(MAP(A3:A,B3:B,D3:D,LAMBDA(k,p,a,'
        'IF(REGEXMATCH(k&"","^a:"),SUBTOTAL(103,p)*(a=""),0)))),'
        'IF(h>0,"⚠ "&h&" unassigned hidden by a filter - reapply it","")),"")')
    assert GIVEN_LAYOUT.pin_first is False


def test_given_layout_header_rows():
    rows = GIVEN_LAYOUT.header_rows()
    assert rows[0] == ["Answers still needed:", GIVEN_LAYOUT.needed_formula(), "Unplaced:",
                       GIVEN_LAYOUT.unassigned_formula(), "", GIVEN_LAYOUT.warning_formula()]
    assert rows[1] == [GIVEN_LAYOUT.tip, "", "", "", "", ""]
    assert GIVEN_LAYOUT.tip.startswith('To hide placed rows: filter "Assigned to"')


def test_table_names():
    assert given_minis_table_name(5) == "GivenMinis 5"
    assert given_answers_table_name("7") == "GivenAnswers 7"


def test_page_table_renames_covers_all_three_names():
    assert page_table_renames(5, 9) == {
        "Contributions 5": "Contributions 9",
        "GivenMinis 5": "GivenMinis 9", "GivenAnswers 5": "GivenAnswers 9"}
    assert page_table_renames(5, 9)[contribution_table_name(5)] == contribution_table_name(9)
