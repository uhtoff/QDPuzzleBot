# Task 2 report

Built: MatchingLayout, HUNT_LAYOUT, GIVEN_LAYOUT, given_minis_rows, given_answers_rows in bot/core/matching.py; given_minis_table_name, given_answers_table_name, page_table_renames in bot/core/sheet_tables.py. Tests: tests/test_given_matching_rows.py, tests/test_matching_layout.py.
lower_key_pattern is a property derived from lower_key_prefixes (("a","p") -> ^[ap]:, ("a",) -> ^a:).

Formulas
HUNT: =SUMIFS(G3:G,A3:A,"m:*",G3:G,">0")
=COUNTIFS(A3:A,"a:*",E3:E,"")+COUNTIFS(A3:A,"p:*",E3:E,"")
=IFERROR(LET(h,E1-SUM(MAP(A3:A,B3:B,E3:E,LAMBDA(k,p,a,IF(REGEXMATCH(k&"","^[ap]:"),SUBTOTAL(103,p)*(a=""),0)))),IF(h>0,"⚠ "&h&" unassigned hidden by a filter - reapply it","")),"")
GIVEN: =SUMIFS(F3:F,A3:A,"m:*",F3:F,">0")
=COUNTIFS(A3:A,"a:*",D3:D,"")
=IFERROR(LET(h,E1-SUM(MAP(A3:A,B3:B,D3:D,LAMBDA(k,p,a,IF(REGEXMATCH(k&"","^a:"),SUBTOTAL(103,p)*(a=""),0)))),IF(h>0,"⚠ "&h&" unassigned hidden by a filter - reapply it","")),"")

RED: collection ImportError (cannot import GIVEN_LAYOUT), 2 errors.
GREEN: 65 passed (5 test files).
Mutations: (1) mini names ordered by descending id, (2) given layout prefixes ("a","p") -> 2 failed (names-in-mini-order test, given formulas test); restored, 11 passed.
Note: given answers text is upper-cased (as feeders do); my first test expectation of lowercase was my error, fixed.
ruff clean; basedpyright 0 errors.
