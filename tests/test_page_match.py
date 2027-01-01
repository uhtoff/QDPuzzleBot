from bot.core.page_match import (
    HuntCandidate, detect_hunt, host_of, hunt_sites, rank_groups, rank_puzzles,
)


def test_detect_longest_prefix_wins():  # PB island10 vs a hunt at the site root
    root = HuntCandidate("R", "Root", "https://www.pb.com/", frozenset({"pb.com"}))
    isl = HuntCandidate("I", "Isl", "https://pb.com/island10/index.php", frozenset({"pb.com"}))
    assert detect_hunt("https://pb.com/island10/index.php?f=showPuzzle&id=RMPLV", [root, isl], None)[0] is isl


def test_detect_unique_host_outside_hunt_path():  # CMU
    cmu = HuntCandidate("C", "CMU", "https://cmu.ex/hunt/current/view/", frozenset({"cmu.ex"}))
    other = HuntCandidate("O", "O", "https://o.ex/", frozenset({"o.ex"}))
    assert detect_hunt("https://cmu.ex/puzzle/31007/view/", [cmu, other], None)[0] is cmu


def test_detect_tie_is_no_match():
    a = HuntCandidate("A", "Team A", "https://h.ex/", frozenset({"h.ex"}))
    b = HuntCandidate("B", "Team B", "https://h.ex/", frozenset({"h.ex"}))
    chosen, tied = detect_hunt("https://h.ex/puzzle/x", [a, b], None)
    assert chosen is None and {t.uid for t in tied} == {"A", "B"}
    assert detect_hunt("https://h.ex/puzzle/x", [a, b], "B")[0] is b   # hint among tied


def test_tie_hint_outside_tied_is_ignored():
    a = HuntCandidate("A", "A", "https://h.ex/", frozenset({"h.ex"}))
    b = HuntCandidate("B", "B", "https://h.ex/", frozenset({"h.ex"}))
    c = HuntCandidate("C", "C", "https://c.ex/", frozenset({"c.ex"}))
    chosen, tied = detect_hunt("https://h.ex/p", [a, b, c], "C")
    assert chosen is None and {t.uid for t in tied} == {"A", "B"}


def test_prefix_is_path_boundary_safe():
    isl = HuntCandidate("I", "I", "https://pb.com/island10/", frozenset())
    assert detect_hunt("https://pb.com/island100/x", [isl], None) == (None, [])
    assert detect_hunt("https://pb.com/island10/x", [isl], None)[0] is isl


def test_shared_hosts_never_match():
    a = HuntCandidate("A", "A", "https://h.ex/", hunt_sites("https://h.ex/", ["https://docs.google.com/x"]))
    assert "docs.google.com" not in a.sites
    assert detect_hunt("https://docs.google.com/document/d/1", [a], None) == (None, [])


def test_hint_used_when_nothing_matches():
    a = HuntCandidate("A", "A", "https://h.ex/", frozenset({"h.ex"}))
    assert detect_hunt("https://elsewhere.ex/p", [a], "A")[0] is a


def test_host_of_never_raises():
    assert host_of("https://www.Foo.ex/a") == "foo.ex"
    assert host_of("http://[bad/x") == ""
    assert host_of("") == ""


def test_rank_guess_first_then_title_match():
    hunt = {"url": "https://h.ex", "puzzle_prefix": None, "url_sep": "-"}
    ps = [
        {"id": 1, "name": "Flight Risks", "url": "https://h.ex/x/flight", "solved": False, "sheet_url": "s1"},
        {"id": 2, "name": "Alpha", "url": "https://h.ex/puzzle/alpha", "solved": False, "sheet_url": "s2"},
        {"id": 3, "name": "Flight Plan", "url": "", "solved": False, "sheet_url": "s3"},
        {"id": 4, "name": "Zed", "url": "https://h.ex/puzzle/zed", "solved": True, "sheet_url": "s4"},
    ]
    ids = [p.id for p in rank_puzzles(ps, hunt, "Flight Plan - Puzzle Boat", "https://h.ex/p?id=Q")]
    assert ids[:3] == [3, 2, 4] and ids[3] == 1   # guesses first (title best, then unsolved, then solved), hand-set last


def test_hint_wins_when_the_hinted_hunt_lists_the_pages_site():
    # 2026-12-02 (user): the picker follows the hunt last selected in the window. One team's
    # hunt sits at the site's directory; another team's hunt has a hand-set link on the site.
    isl = HuntCandidate("I", "Island", "https://pb.com/island10/", frozenset({"pb.com"}))
    other = HuntCandidate("M", "Multi", "https://example.com/multi", frozenset({"example.com", "pb.com"}))
    away = HuntCandidate("Z", "Away", "https://z.ex/", frozenset({"z.ex"}))
    page = "https://pb.com/island10/index.php?f=showPuzzle&id=RMPLV"
    assert detect_hunt(page, [isl, other, away], "M") == (other, [])
    assert detect_hunt(page, [isl, other, away], "I")[0] is isl
    # A hint that does not list the site, or no hint, leaves it to the closest address.
    assert detect_hunt(page, [isl, other, away], "Z")[0] is isl
    assert detect_hunt(page, [isl, other, away], None)[0] is isl


def test_rank_groups_order_link_score_solved_name():
    def g(gid, name, url="", solved=False):
        return {"id": gid, "name": name, "url": url, "solved": solved}

    # Given in the reverse of the right order, so no tie can pass by luck.
    groups = [g(6, "Nowhere"), g(5, "Linked", "https://h.ex/linked"), g(4, "Plum!", solved=True),
              g(3, "Plum?", solved=False), g(2, "Plum", solved=False)]
    ranked = rank_groups(groups, "Plum", "https://h.ex/plum")
    assert len({r["score"] for r in ranked if r["id"] in (2, 3, 4)}) == 1
    assert [r["id"] for r in ranked] == [2, 3, 4, 6, 5]
