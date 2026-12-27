"""LIVE MySQL (puzzlebot_test): which files had a tab taken off a puzzle's list,
so Unregistered tabs reads those too (SheetsJsonDb.files_with_ignored_tabs)."""
from bot.store import SheetsJsonDb, mydb

A, B, C = "zz-ignored-A", "zz-ignored-B", "zz-ignored-C"


def _clear():
    cur = mydb.cursor()
    cur.execute("DELETE FROM ignored_file_tabs WHERE google_sheet_id IN (%s, %s, %s)", (A, B, C))
    cur.close()
    mydb.commit()


def test_only_the_asked_files_with_an_ignored_tab_come_back():
    _clear()
    try:
        SheetsJsonDb.ignore_file_tab(A, "1")
        SheetsJsonDb.ignore_file_tab(A, "2")
        SheetsJsonDb.ignore_file_tab(C, "1")
        assert SheetsJsonDb.files_with_ignored_tabs([A, B]) == {A}
        assert SheetsJsonDb.files_with_ignored_tabs({A: "a dict", C: "of files"}) == {A, C}
        assert SheetsJsonDb.files_with_ignored_tabs([]) == set()
    finally:
        _clear()
