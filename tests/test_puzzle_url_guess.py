from bot.utils.urls import guess_puzzle_url, comparable_url, url_is_guess


def test_guess_matches_create_puzzle_format():
    assert guess_puzzle_url("hunt.example.com/", "puzzles", "_", "Crème Brûlée") == \
        "https://hunt.example.com/puzzles/creme_brulee"
    assert guess_puzzle_url("https://h.org", None, "-", "A B") == "https://h.org/puzzle/a-b"
    assert guess_puzzle_url("", "p", "-", "A") == ""
    assert guess_puzzle_url(None, "p", "-", "A") == ""


def test_url_is_guess_ignores_noise():
    assert url_is_guess("http://www.h.org/puzzle/a-b/?x=1#top", "https://h.org", None, "-", "A B")
    assert url_is_guess("", "https://h.org", None, "-", "A B")
    assert url_is_guess(None, "https://h.org", None, "-", "A B")
    assert not url_is_guess("https://h.org/puzzles/31007/view", "https://h.org", None, "-", "A B")


def test_comparable_url_keeps_path_case_insensitive_host():
    assert comparable_url("HTTPS://WWW.H.org/X/") == "h.org/X"
    assert comparable_url("") == ""
    assert comparable_url(None) == ""


def test_comparable_url_bad_port_does_not_raise():
    assert comparable_url("http://host:abc/x/") == "host:abc/x"
    assert comparable_url("http://[bad/x") == ""
    assert comparable_url("https://user:pw@WWW.h.org:8080/x") == "h.org:8080/x"
