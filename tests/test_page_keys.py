import json
from pathlib import Path

import pytest

from bot.core.page_match import (
    KeySource, PageKeys, derive_keys, feedback_detail, hand_set_urls, url_tokens,
)

VECTORS = json.loads((Path(__file__).resolve().parents[1]
                      / "extension/test/fixtures/url-token-vectors.json").read_text())


def _ks(id, url, groups=(), guess=False, name=""):
    return KeySource(id, url, frozenset(groups), guess, name)


@pytest.mark.parametrize("v", VECTORS, ids=lambda v: v["url"])
def test_url_tokens_shared_vectors(v):
    assert url_tokens(v["url"]) == v["tokens"]


def test_url_tokens_path_only_and_schemeless():
    assert url_tokens("https://h.ex/hunt/2026/?x=abcd", with_query=False) == ["hunt", "2026"]
    assert url_tokens("puzzlepeak.net/Puzzle/Tvqhjt") == ["puzzle", "tvqhjt"]


BOAT = "https://puzzleboat.com/index.php?f=showPuzzle&id="


def _boat(n=3):
    ids = ["RMPLV", "QWERT", "ZXCVB", "ASDFG"][:n]
    return [_ks(i + 1, BOAT + t) for i, t in enumerate(ids)]


def test_puzzle_keys_puzzle_boat():
    k = derive_keys("https://puzzleboat.com/index.php", frozenset({"puzzleboat.com"}),
                    _boat(), {})
    assert k == PageKeys({1: ["rmplv"], 2: ["qwert"], 3: ["zxcvb"]}, {})


def test_no_keys_below_three_usable_urls():
    sites = frozenset({"puzzleboat.com"})
    assert derive_keys("https://puzzleboat.com/index.php", sites, _boat(2), {}) == PageKeys({}, {})
    extra = _boat(2) + [_ks(3, "https://docs.google.com/document/d/ZXCVB")]
    assert derive_keys("https://puzzleboat.com/index.php", sites, extra, {}) == PageKeys({}, {})


def test_digit_keys_cmu():
    ps = [_ks(i, f"https://pz.cmu.edu/puzzle/3100{n}/view/")
          for i, n in ((1, 7), (2, 8), (3, 9))]
    k = derive_keys("https://pz.cmu.edu/", frozenset({"pz.cmu.edu"}), ps, {})
    assert k.puzzles == {1: ["31007"], 2: ["31008"], 3: ["31009"]}


def test_hunt_path_tokens_are_never_keys():
    ps = [_ks(1, "https://h.ex/winter-wonderland"), _ks(2, "https://h.ex/other"),
          _ks(3, "https://h.ex/third")]
    k = derive_keys("https://h.ex/hunt/winter/", frozenset({"h.ex"}), ps, {})
    assert k.puzzles[1] == ["wonderland"]


def test_short_tokens_are_never_keys():
    ps = [_ks(1, "https://h.ex/p/abc"), _ks(2, "https://h.ex/p/abd"), _ks(3, "https://h.ex/p/abe")]
    assert derive_keys("https://h.ex/", frozenset({"h.ex"}), ps, {}) == PageKeys({}, {})


def test_token_in_any_other_stored_url_is_not_a_key():
    ps = [_ks(1, "https://h.ex/rmplv"), _ks(2, "https://h.ex/qwert"),
          _ks(3, "https://h.ex/zxcvb"), _ks(4, "https://elsewhere.ex/rmplv-notes")]
    k = derive_keys("https://h.ex/", frozenset({"h.ex"}), ps, {})
    assert 1 not in k.puzzles
    assert k.puzzles[2] == ["qwert"]


def _oot(extra=(), tag=lambda g: g):
    return [
        _ks(1, "https://oot.ex/oot/younglink/forest", tag((10,))),
        _ks(2, "https://oot.ex/oot/younglink/water", tag((10,))),
        _ks(3, "https://oot.ex/oot/younglink/meta", tag((10,))),
        _ks(4, "https://oot.ex/oot/adultlink/fire", (11,)),
        _ks(5, "https://oot.ex/oot/adultlink/shadow", (11,)),
        _ks(6, "https://oot.ex/oot/adultlink/meta", (11,)),
        *extra,
    ]


OOT_SITES = frozenset({"oot.ex"})


def test_group_key_oot():
    k = derive_keys("https://oot.ex/", OOT_SITES, _oot(), {10: 3, 11: 6})
    assert k.groups == {10: ["younglink"], 11: ["adultlink"]}
    assert k.puzzles == {1: ["forest"], 2: ["water"], 4: ["fire"], 5: ["shadow"]}


def test_group_without_target_gets_no_key():
    k = derive_keys("https://oot.ex/", OOT_SITES, _oot(), {10: None, 11: 0})
    assert k.groups == {}


def test_group_needs_two_members_with_usable_urls():
    ps = _oot(tag=lambda g: g)
    ps[1] = _ks(2, "https://oot.ex/oot/younglink/water")  # untagged
    ps[2] = _ks(3, "https://oot.ex/oot/younglink/meta")   # untagged
    ps[0] = _ks(1, "https://oot.ex/oot/younglink/forest", (10,))
    k = derive_keys("https://oot.ex/", OOT_SITES, ps, {10: 1, 11: 6})
    assert 10 not in k.groups
    assert k.groups == {11: ["adultlink"]}


def test_group_token_in_outside_puzzle_disqualifies():
    extra = [_ks(7, "https://oot.ex/oot/younglink/extra")]
    k = derive_keys("https://oot.ex/", OOT_SITES, _oot(extra), {10: 3, 11: 6})
    assert 10 not in k.groups
    assert k.groups[11] == ["adultlink"]


def test_group_key_qualifying_for_two_groups_is_dropped():
    ps = [_ks(1, "https://oot.ex/oot/younglink/forest", (10, 12)),
          _ks(2, "https://oot.ex/oot/younglink/water", (10, 12)),
          _ks(3, "https://oot.ex/oot/younglink/meta", (10, 12))]
    k = derive_keys("https://oot.ex/", OOT_SITES, ps, {10: 3, 12: 2})
    assert k.groups == {}


def test_guessed_urls_block_but_never_key():
    # Five hand-set PDFs plus a guessed "Puzzles" page: the guess gets no key
    # (it used to get "puzzle"), and each PDF keeps its own id key.
    pdfs = [_ks(i, f"https://h.ex/files/{t}.pdf") for i, t in
            enumerate(["alpha1", "bravo2", "charl3", "delta4", "echo55"], 1)]
    guess = _ks(9, "https://h.ex/island10/puzzle/puzzles", guess=True)
    k = derive_keys("https://h.ex/", frozenset({"h.ex"}), pdfs + [guess], {})
    assert 9 not in k.puzzles
    assert k.puzzles == {1: ["alpha1"], 2: ["bravo2"], 3: ["charl3"], 4: ["delta4"], 5: ["echo55"]}


def test_guessed_token_still_blocks_a_hand_set_key():
    ps = [_ks(1, "https://h.ex/rmplv"), _ks(2, "https://h.ex/qwert"), _ks(3, "https://h.ex/zxcvb"),
          _ks(4, "https://h.ex/puzzle/rmplv", guess=True)]
    k = derive_keys("https://h.ex/", frozenset({"h.ex"}), ps, {})
    assert 1 not in k.puzzles
    assert k.puzzles[2] == ["qwert"]


def test_lone_hand_set_among_guesses_is_below_threshold():
    ps = [_ks(1, BOAT + "RMPLV")] + [
        _ks(i, f"https://puzzleboat.com/puzzle/name{i}", guess=True) for i in (2, 3, 4)]
    k = derive_keys("https://puzzleboat.com/", frozenset({"puzzleboat.com"}), ps, {})
    assert k == PageKeys({}, {})


def test_guessed_group_members_do_not_count():
    ps = _oot()
    ps[1] = _ks(2, "https://oot.ex/oot/younglink/water", (10,), guess=True)
    ps[2] = _ks(3, "https://oot.ex/oot/younglink/meta", (10,), guess=True)
    ps[0] = _ks(1, "https://oot.ex/oot/younglink/forest", (10,))
    k = derive_keys("https://oot.ex/", OOT_SITES, ps, {10: 1, 11: 6})
    assert 10 not in k.groups
    assert k.groups == {11: ["adultlink"]}


def test_hand_set_urls_skips_guesses():
    hunt = {"url": "https://h.ex/", "puzzle_prefix": None, "url_sep": None}
    rows = [{"name": "Apple Tart", "url": "https://h.ex/puzzle/apple-tart"},
            {"name": "B", "url": "https://other.ex/b"},
            {"name": "C", "url": ""}]
    assert hand_set_urls(hunt, rows) == ["https://other.ex/b"]


def test_feedback_detail_fits_the_column():
    long_url = "https://h.example/" + "a" * 1982
    out = feedback_detail(long_url, "t" * 500, {"kind": "puzzle", "puzzle_id": 3}, "make_page")
    d = json.loads(out)
    assert len(out) <= 255
    assert d["action"] == "make_page"
    assert d["matched"] == {"kind": "puzzle", "puzzle_id": 3}
    assert d["title"] == ""
    assert d["page_url"] and long_url.startswith(d["page_url"])

    short = json.loads(feedback_detail("https://h.example/x", "Title", None, "show_here"))
    assert short["title"] == "Title" and short["matched"] is None

    junk = json.loads(feedback_detail(
        "https://h.example/x", "T", {"kind": "puzzle", "puzzle_id": 3, "junk": "x" * 300},
        "show_here"))
    assert junk["matched"] == {"kind": "puzzle", "puzzle_id": 3}


def test_feedback_detail_drops_or_cuts_bad_matched_fields():
    out = feedback_detail(
        "https://h.example/x", "T",
        {"kind": "k" * 500, "puzzle_id": True, "group_id": "7", "key": "x" * 500}, "show_here")
    m = json.loads(out)["matched"]
    assert len(out) <= 255
    assert m == {"kind": "k" * 16, "key": "x" * 64}
    assert json.loads(feedback_detail("https://h.example/x", "T", {"kind": 5}, "make_page"))[
        "matched"] == {}


@pytest.mark.parametrize("matched,expect", [
    ({"kind": "puzzle", "puzzle_id": 10**300}, {"kind": "puzzle"}),
    ({"kind": "puzzle", "key": "\x01" * 64}, None),
])
def test_feedback_detail_always_fits_and_is_json(matched, expect):
    out = feedback_detail("https://h.example/" + "a" * 400, "T" * 400, matched, "show_here")
    d = json.loads(out)
    assert len(out) <= 255
    if expect is not None:
        assert d["matched"] == expect


# Finding 23 (2026-12-02): one puzzle stored as the site's HTML page while the rest are PDFs. Nothing
# else in the hunt holds "index" or "showpuzzle", so uniqueness alone made them that puzzle's keys and
# every other index.php page matched it.
PM = "https://pm.ex/island10"


def _mixed():
    return [
        _ks(1, f"{PM}/index.php?f=showPuzzle&id=RMPLV", name="Flight Risks"),
        _ks(2, f"{PM}/files/pba_two_face_wkgnk.pdf", name="Two Face"),
        _ks(3, f"{PM}/files/pba_cherchez_la_vache_gfvzi.pdf", name="Cherchez La Vache"),
    ]


def test_generic_url_words_are_never_keys():
    k = derive_keys(PM + "/", frozenset({"pm.ex"}), _mixed(), {})
    assert k.puzzles == {1: ["rmplv"], 2: ["face", "wkgnk"],
                         3: ["cherchez", "gfvzi", "vache"]}


def test_generic_word_is_a_key_when_it_is_a_word_of_the_puzzles_name():
    sites = frozenset({"pm.ex"})
    link = f"{PM}/files/pba_index_cards_abcde.pdf"
    named = _mixed()[1:] + [_ks(4, link, name="Index Cards")]
    other = _mixed()[1:] + [_ks(4, link, name="Something Else")]
    assert derive_keys(PM + "/", sites, named, {}).puzzles[4] == ["abcde", "cards", "index"]
    assert derive_keys(PM + "/", sites, other, {}).puzzles[4] == ["abcde", "cards"]


def test_solve_is_never_a_key_even_in_the_puzzles_name():
    # GPH answers at /solve/<slug>: a "solve" key made every solve page that puzzle's.
    sites = frozenset({"gph.ex"})
    ps = [_ks(1, "https://gph.ex/puzzles/big-fish", name="Big Fish"),
          _ks(2, "https://gph.ex/puzzles/small-fry", name="Small Fry"),
          _ks(3, "https://gph.ex/puzzles/solve-these", name="Solve These")]
    k = derive_keys("https://gph.ex/", sites, ps, {})
    assert k.puzzles[1] == ["fish"]
    assert "solve" not in k.puzzles.get(3, [])


def test_generic_url_words_are_never_group_keys():
    ps = [
        _ks(1, f"{PM}/index.php?f=showPuzzle&id=RMPLV", groups=(5,)),
        _ks(2, f"{PM}/index.php?f=showPuzzle&id=QWERT", groups=(5,)),
        _ks(3, f"{PM}/roundtwo/two_face_wkgnk.pdf", groups=(6,)),
        _ks(4, f"{PM}/roundtwo/bad_leads_fzghg.pdf", groups=(6,)),
    ]
    k = derive_keys(PM + "/", frozenset({"pm.ex"}), ps, {5: 1, 6: 3})
    # Group 6's shared folder word still singles it out; group 5's only shared words are generic.
    assert k.groups == {6: ["roundtwo"]}


# 2026-12-02 (seen on the test server): a hunt whose only link on pandamagazine.com was one PDF gave
# that puzzle the key "island10", so every page under /island10/ showed its chat.
PEAK = "https://puzzlepeak.net/pdf/3"


def test_a_site_with_too_few_links_keys_nothing_however_many_the_hunt_has():
    sites = frozenset({"puzzlepeak.net", "pm.ex"})
    lone = _ks(9, f"{PM}/files/pba_necklaces_id4f2.pdf", name="Necklaces")
    two = [_ks(1, f"{PEAK}/vuxwke.pdf"), _ks(2, f"{PEAK}/tvqhjt.pdf")]
    # Three hand-set links in the hunt, but no site has three: no word has anything to be unique against.
    assert derive_keys("https://example.com/multi", sites, two + [lone], {}).puzzles == {}
    # A third link on puzzlepeak keys that site's puzzles; the lone pandamagazine link still keys nothing.
    three = two + [_ks(3, f"{PEAK}/zxcvbn.pdf")]
    assert derive_keys("https://example.com/multi", sites, three + [lone], {}).puzzles == {
        1: ["vuxwke"], 2: ["tvqhjt"], 3: ["zxcvbn"]}
