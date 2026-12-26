"""The lines a full solve or a backsolve is announced with: the two pools, the
chooser, the lines for particular people (config) and the shared embed builder
that uses them (bot/core/notifier.py), so the bang and dashboard paths agree."""
import json
import random
import re
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from bot.core import notifier, solve_lines
from bot.core.notifier import (
    BACKSOLVED_FALLBACK_EMOJI, backsolved_emoji, build_answer_embed, build_solved_embed,
    choose_solve_line, solve_line,
)
from bot.core.solve_lines import BACKSOLVE_LINES, SOLVE_LINES, choose_line
from bot.utils.config import Config
from tests.conftest import make_puzzle

first = lambda pool: pool[0]   # noqa: E731
last = lambda pool: pool[-1]   # noqa: E731


# ------------------------------------------------------------------ the pools
@pytest.mark.parametrize("pool", [SOLVE_LINES, BACKSOLVE_LINES])
def test_pool_lines_are_plain_text(pool):
    assert len(pool) >= 8
    assert len(set(pool)) == len(pool)
    for line in pool:
        assert line == line.strip() and line
        assert "—" not in line and "–" not in line
        # No Discord shortcode or markdown: the same line is a dashboard toast.
        assert not re.search(r":[a-z0-9_]+:|[*_`<>]", line), line


def test_the_pools_do_not_share_lines():
    assert not set(SOLVE_LINES) & set(BACKSOLVE_LINES)


# ------------------------------------------------------------------ the chooser
def test_choose_line_picks_from_the_pool_for_the_kind():
    assert choose_line(False, picker=first) == SOLVE_LINES[0]
    assert choose_line(False, picker=last) == SOLVE_LINES[-1]
    assert choose_line(True, picker=first) == BACKSOLVE_LINES[0]
    assert choose_line(True, picker=last) == BACKSOLVE_LINES[-1]


def test_a_person_with_lines_gets_one_of_theirs_a_quarter_of_the_time():
    # Changed 2026-12-26 (user: "a 25/75 of personalised response if one
    # exists"). This used to assert that a person's lines were offered beside
    # the pool, which made each come up about one time in eleven. Now the share
    # is fixed: below PERSONAL_SHARE the choice is among their lines only, at or
    # above it among the pool only.
    own = ["Invented line one.", "Invented line two."]
    offered = []
    seen = lambda pool: offered.extend(pool) or pool[0]                 # noqa: E731
    assert solve_lines.PERSONAL_SHARE == 0.25
    assert choose_line(False, extra=own, picker=seen, roll=lambda: 0.2499) == "Invented line one."
    assert offered == own
    offered.clear()
    assert choose_line(False, extra=own, picker=seen, roll=lambda: 0.25) == SOLVE_LINES[0]
    assert offered == list(SOLVE_LINES)
    offered.clear()
    # Nobody's lines: the pool, and the share is never rolled for.
    def never():
        raise AssertionError("rolled with no lines of their own")
    choose_line(True, picker=seen, roll=never)
    assert offered == list(BACKSOLVE_LINES)


def test_the_share_holds_over_many_solves():
    rng = random.Random(3)
    own = ["Invented line."]
    picks = [choose_line(False, extra=own, picker=rng.choice, roll=rng.random) for _ in range(4000)]
    share = picks.count("Invented line.") / len(picks)
    assert 0.22 < share < 0.28


def test_choose_line_with_a_seeded_random_is_repeatable():
    a = choose_line(True, picker=random.Random(7).choice)
    assert a == choose_line(True, picker=random.Random(7).choice)
    assert a in BACKSOLVE_LINES


# ------------------------------------------------------------------ config
def _config(tmp_path, body):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(body))
    return Config(str(path))


def test_config_has_nobody_by_default(tmp_path):
    assert _config(tmp_path, {}).solve_lines_by_user == {}


def test_config_reads_lines_by_discord_user_id(tmp_path):
    # Was: {111: ["Invented line."]}. Since 2026-12-26 each person has two
    # lists, so a backsolve can have lines of its own; a plain list is still
    # read, as that person's lines for an ordinary solve only.
    cfg = _config(tmp_path, {"solve_lines_by_user": {
        "111": ["Invented line.", "  ", 5], "222": "not a list", "abc": ["x"], "333": [],
        "444": {"solve": ["For a solve."], "backsolve": ["For a backsolve.", 7]},
        "555": {"backsolve": ["Only backsolves."]},
        "666": {"solve": [], "backsolve": "nope"}}})
    assert cfg.solve_lines_by_user == {
        111: {"solve": ["Invented line."], "backsolve": []},
        444: {"solve": ["For a solve."], "backsolve": ["For a backsolve."]},
        555: {"solve": [], "backsolve": ["Only backsolves."]},
    }


def test_the_template_configures_nobody():
    with open("config.json.dist") as fh:
        assert json.load(fh)["solve_lines_by_user"] == {}


# ------------------------------------------------------------------ the line for one solve
def test_choose_solve_line_goes_by_the_puzzle_status_and_keeps_the_line():
    solved = make_puzzle(solved=True, status="solved")
    back = make_puzzle(solved=True, status="backsolved")
    assert choose_solve_line(solved, picker=last) == SOLVE_LINES[-1]
    assert choose_solve_line(back, picker=last) == BACKSOLVE_LINES[-1]
    # Kept on the puzzle: the embed and the dashboard toast show the same one.
    assert solve_line(solved) == SOLVE_LINES[-1]
    assert solve_line(back) == BACKSOLVE_LINES[-1]


def test_choose_solve_line_uses_that_persons_lines_for_that_kind_of_solve():
    # The picks are forced with roll=lambda: 0 (always inside the personal
    # share) since 2026-12-26; before, the person's line was the last of one
    # combined pool.
    p = make_puzzle(solved=True, status="solved")
    back = make_puzzle(solved=True, status="backsolved")
    own = {42: {"solve": ["Invented for 42."], "backsolve": ["42 went backwards."]},
           44: {"solve": ["Only solves for 44."], "backsolve": []}}
    always = lambda: 0.0                                                # noqa: E731
    with patch.object(notifier.config, "solve_lines_by_user", own, create=True):
        assert choose_solve_line(p, solver_id=42, picker=last, roll=always) == "Invented for 42."
        assert choose_solve_line(p, solver_id="42", picker=last, roll=always) == "Invented for 42."
        assert choose_solve_line(back, solver_id=42, picker=last, roll=always) == "42 went backwards."
        # No backsolve lines of their own: the backsolve pool, never their solve lines.
        assert choose_solve_line(back, solver_id=44, picker=last, roll=always) == BACKSOLVE_LINES[-1]
        assert choose_solve_line(p, solver_id=43, picker=last, roll=always) == SOLVE_LINES[-1]
        assert choose_solve_line(p, picker=last, roll=always) == SOLVE_LINES[-1]
        # Outside the share, the pool even for someone with lines.
        assert choose_solve_line(p, solver_id=42, picker=last, roll=lambda: 0.9) == SOLVE_LINES[-1]


def test_solve_line_chooses_one_when_none_was_kept():
    p = make_puzzle(solved=True, status="backsolved")
    with patch.object(solve_lines.random, "choice", first):
        assert solve_line(p) == BACKSOLVE_LINES[0]
    assert p.solve_line == BACKSOLVE_LINES[0]


def test_the_kept_line_is_never_written_to_the_database():
    from bot.store.mysqldb import MySQLPuzzleJsonDb
    assert "solve_line" in MySQLPuzzleJsonDb.SPECIAL_ATTR


# ------------------------------------------------------------------ the embed
def test_solved_embed_uses_the_chosen_line():
    p = make_puzzle(solved=True, solution="BLUE", status="solved")
    p.solved_by = "Ann"
    choose_solve_line(p, picker=lambda pool: pool[2])
    embed = build_solved_embed(":e:", p, "follow")
    assert embed.title == "PUZZLE SOLVED!"
    assert embed.description == (
        f":e: :partying_face: {SOLVE_LINES[2]} Marked the solution as `BLUE`"
        "\nMarked solved by **Ann**")
    assert embed.fields[0].value == "follow"


def test_backsolved_embed_has_its_own_title_emoji_and_pool():
    p = make_puzzle(solved=True, solution="BLUE", status="backsolved")
    p.solved_by = "Ann"
    choose_solve_line(p, picker=first)
    embed = build_solved_embed(":e:", p, "follow", backsolved_emoji="<:backsolved:99>")
    assert embed.title == "PUZZLE BACKSOLVED!"
    assert embed.description == (
        f":e: <:backsolved:99> {BACKSOLVE_LINES[0]} Marked the solution as `BLUE`"
        "\nMarked backsolved by **Ann**")
    assert ":partying_face:" not in embed.description


def test_backsolved_embed_falls_back_to_a_standard_emoji():
    p = make_puzzle(solved=True, solution="BLUE", status="backsolved")
    choose_solve_line(p, picker=first)
    embed = build_answer_embed(":e:", p, "solved", "full", "discord")
    assert embed.description.startswith(f":e: {BACKSOLVED_FALLBACK_EMOJI} {BACKSOLVE_LINES[0]} ")


def test_answer_embed_passes_the_servers_emoji_through():
    p = make_puzzle(solved=True, solution="BLUE", status="backsolved")
    choose_solve_line(p, picker=first)
    embed = build_answer_embed(":e:", p, "solved", "full", "dashboard",
                               backsolved_emoji="<:backsolved:99>")
    assert "<:backsolved:99>" in embed.description


@pytest.mark.parametrize("mode, title, description", [
    ("partial", "Partially SOLVED!", ":e: :partying_face: Great work! Added the solution `BLUE`"),
    ("change", "PUZZLE SOLUTION UPDATED!",
     ":e: :partying_face: Great work! I've updated the solution to `BLUE`"),
    ("add", "EXTRA PUZZLE SOLUTION ADDED!",
     ":e: :partying_face: Great work! I've updated the solution to `BLUE`"),
])
def test_the_other_answer_messages_keep_their_fixed_wording(mode, title, description):
    embed = notifier.build_solution_update_embed(mode, ":e:", "BLUE", "follow")
    assert (embed.title, embed.description) == (title, description)


# ------------------------------------------------------------------ the server's emoji
def _emoji(name, text):
    e = MagicMock()
    e.name = name
    e.__str__ = lambda self: text
    return e


def test_backsolved_emoji_is_found_in_the_guild_by_name():
    guild = SimpleNamespace(emojis=[_emoji("other", "<:other:1>"),
                                    _emoji("backsolved", "<:backsolved:2>")])
    assert backsolved_emoji(guild) == "<:backsolved:2>"


def test_backsolved_emoji_falls_back_without_one():
    assert backsolved_emoji(SimpleNamespace(emojis=[_emoji("other", "<:other:1>")])) \
        == BACKSOLVED_FALLBACK_EMOJI
    assert backsolved_emoji(None) == BACKSOLVED_FALLBACK_EMOJI
    assert backsolved_emoji(MagicMock()) == BACKSOLVED_FALLBACK_EMOJI
