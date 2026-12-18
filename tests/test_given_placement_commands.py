"""Discord side of placing given answers on minis (stage 2): !feeds, !feeds_only,
!remove_from, !feeds_nothing / !feeds_something, !given and !feeders."""
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

from bot.core.matching import MetaCount
from bot.store.answer_data import AnswerData
from tests.conftest import make_cog, make_ctx, make_puzzle

GONE = ":x: That mini or given answer is no longer there. Nothing changed."


def _given(*texts):
    return [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]


def _setup(given=("ARIEL", "BAKER"), own=()):
    puzzle = make_puzzle(id=1, name="Soup")
    puzzle.given_answers = _given(*given)
    puzzle.answers = [AnswerData(id=100 + i, answer=t, position=i + 1)
                      for i, t in enumerate(own)]
    split_pea = make_puzzle(id=11, name="Split Pea", mini_of=1)
    oxtail = make_puzzle(id=12, name="Oxtail", mini_of=1)
    minis = [split_pea, oxtail]
    # The parent as re-read under the lock: a different object from the one the
    # command saw before it.
    fresh = make_puzzle(id=1, name="Soup")
    fresh.given_answers = _given(*given)
    fresh.answers = list(puzzle.answers)
    fresh_minis = [make_puzzle(id=11, name="Split Pea", mini_of=1),
                   make_puzzle(id=12, name="Oxtail", mini_of=1)]
    hunt = MagicMock()
    cog = make_cog(puzzle=puzzle, hunt=hunt)
    cog.get_channel_type = lambda ctx: "Puzzle"
    cog.get_guild = lambda ctx: "GUILD"
    cog._hunt_groups = lambda ctx: []
    cog.resolve_target_group = AsyncMock()
    cog.service.get_minis = MagicMock(side_effect=lambda pid: (
        fresh_minis if getattr(cog, "_inside", False) else minis))
    for name in ("place_given_answer", "unplace_given_answer", "set_given_feeds_nothing",
                 "set_given_expected", "place_answer", "tag_with_edge", "tag_edge_only",
                 "untag_from", "set_feeds_nothing", "unplace_answer"):
        setattr(cog.service, name, AsyncMock())
    cog.service.place_given_answer.return_value = True
    cog.service.given_counts = MagicMock(return_value=[])
    cog.service.given_placed_on = MagicMock(return_value={})
    ctx = make_ctx()
    ctx.interaction = None
    ctx.author.display_name = "Alice"
    return cog, ctx, puzzle, fresh, fresh_minis, hunt


def _under_lock(cog, fresh):
    """Patch the store read and the locks: the puzzle re-read under the lock is
    *fresh*; the lock ids asked for are recorded."""
    taken = []

    @asynccontextmanager
    async def fake_lock(ids):
        taken.append(list(ids))
        cog._inside = True
        try:
            yield
        finally:
            cog._inside = False

    patches = (
        patch("bot.cogs.puzzles.PuzzleJsonDb",
              MagicMock(**{"get_by_attr.return_value": fresh})),
        patch("bot.cogs.puzzles.puzzles_lock", fake_lock),
        patch("bot.cogs.puzzles.with_minis_lock_ids", lambda pid: [pid, 11, 12]),
    )
    return patches, taken


class _Locked:
    def __init__(self, cog, fresh):
        self.patches, self.taken = _under_lock(cog, fresh)

    def __enter__(self):
        for p in self.patches:
            p.start()
        return self.taken

    def __exit__(self, *exc):
        for p in self.patches:
            p.stop()


def _sent(ctx):
    return [str(c.args[0]) for c in ctx.send.call_args_list if c.args]


def _mc(assigned=0, expected=None, confirmed=True):
    need = None if expected is None else expected - assigned
    return MetaCount(5, assigned, 0, expected, confirmed, need)


def _fake_choice_view(value):
    made = []

    class _View:
        def __init__(self, author_id, choices, *, timeout=30.0):
            self.choices = choices
            self.value = None
            self.message = None
            made.append(self)

        async def wait(self):
            self.value = value

    return _View, made


async def test_feeds_mini_given_places_on_that_mini():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    with _Locked(cog, fresh):
        await cog.feeds.callback(cog, ctx, "Oxtail", answer="ARIEL")
    ariel = fresh.given_answers[0]
    cog.service.place_given_answer.assert_awaited_once_with(
        hunt, fresh, fresh_minis[1], ariel.id, only=False)
    args = cog.service.place_given_answer.await_args.args
    assert args[1] is fresh and args[2] is fresh_minis[1]      # re-read, not pre-lock
    cog.service.place_answer.assert_not_awaited()
    cog.service.tag_with_edge.assert_not_awaited()
    assert _sent(ctx) == [":white_check_mark: `ARIEL` is now on Oxtail."]


async def test_feeds_only_says_only_and_passes_only():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    with _Locked(cog, fresh):
        await cog.feeds_only.callback(cog, ctx, "Split", answer="Pea BAKER")
    cog.service.place_given_answer.assert_awaited_once_with(
        hunt, fresh, fresh_minis[0], fresh.given_answers[1].id, only=True)
    assert _sent(ctx) == [":white_check_mark: `BAKER` is now on Split Pea only."]


async def test_feeds_by_mini_number():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    with _Locked(cog, fresh):
        await cog.feeds.callback(cog, ctx, "2", answer="ARIEL")
    assert cog.service.place_given_answer.await_args.args[2] is fresh_minis[1]


async def test_slash_feeds_takes_whole_fields():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    ctx.interaction = MagicMock()
    with _Locked(cog, fresh):
        await cog.feeds.callback(cog, ctx, "Split Pea", answer="ARIEL")
    assert cog.service.place_given_answer.await_args.args[2] is fresh_minis[0]


async def test_feeds_already_there_says_so():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    cog.service.place_given_answer.return_value = False
    with _Locked(cog, fresh):
        await cog.feeds.callback(cog, ctx, "Oxtail", answer="ARIEL")
        await cog.feeds_only.callback(cog, ctx, "Oxtail", answer="ARIEL")
    assert _sent(ctx) == [":information_source: `ARIEL` is already on Oxtail.",
                          ":information_source: `ARIEL` is already on Oxtail only."]


async def test_feeds_with_a_group_code_is_unchanged_when_the_rest_is_not_a_given_answer():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(own=("PLUM",))
    group = MagicMock()
    group.name = "Animals"
    group.target_puzzle_id = 99
    cog.resolve_target_group = AsyncMock(return_value=group)
    cog._resolve_answer = AsyncMock(return_value=puzzle.answers[0])
    cog._feeding_counts_for = AsyncMock(return_value=None)
    cog._warn_stale_sheets = AsyncMock()
    await cog.feeds.callback(cog, ctx, "TROUND", answer="PLUM")
    cog.service.place_given_answer.assert_not_awaited()
    cog.service.place_answer.assert_awaited_once()
    # Also a mini name followed by something that is not a given answer.
    await cog.feeds.callback(cog, ctx, "Oxtail", answer="PLUM")
    cog.service.place_given_answer.assert_not_awaited()


async def test_feeds_takes_the_parent_and_minis_locks_after_releasing_its_own():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    events = []

    @asynccontextmanager
    async def fake_lock(ids):
        events.append(("lock", list(ids)))
        yield

    from bot.cogs import puzzles as module
    cog.environment = {ctx.message.id: {"puzzle": puzzle, "hunt": None,
                                        "channel_type": "Puzzle"}}

    def write(*a, **k):
        events.append(("write", module._PUZZLE_LOCKS[1].locked()))
        return True

    cog.service.place_given_answer.side_effect = write
    with patch("bot.cogs.puzzles.PuzzleJsonDb",
               MagicMock(**{"get_by_attr.return_value": fresh})), \
            patch("bot.cogs.puzzles.puzzles_lock", fake_lock), \
            patch("bot.cogs.puzzles.with_minis_lock_ids", lambda pid: [pid, 11, 12]):
        await cog.feeds.callback(cog, ctx, "Oxtail", answer="ARIEL")
    # the parent's and minis' locks in one acquisition, then the write, with the
    # command's own lock no longer held
    assert events == [("lock", [1, 11, 12]), ("write", False)]


async def test_a_mini_or_answer_gone_under_the_lock_writes_nothing():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    fresh_minis.pop(1)                            # Oxtail went while we waited
    with _Locked(cog, fresh):
        await cog.feeds.callback(cog, ctx, "Oxtail", answer="ARIEL")
    assert _sent(ctx) == [GONE]
    cog.service.place_given_answer.assert_not_awaited()

    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    fresh.given_answers = _given("BAKER")          # ARIEL (id 1) removed; ids shift
    fresh.given_answers[0].id = 2
    with _Locked(cog, fresh):
        await cog.remove_from.callback(cog, ctx, "Oxtail", answer="ARIEL")
    assert _sent(ctx) == [GONE]
    cog.service.unplace_given_answer.assert_not_awaited()

    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    with _Locked(cog, None):                       # the puzzle itself deleted
        await cog.feeds.callback(cog, ctx, "Oxtail", answer="ARIEL")
    assert _sent(ctx) == [GONE]


async def test_overfill_line_follows_a_placement_past_a_confirmed_count():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    cog.service.given_counts.side_effect = [
        [(fresh_minis[1], _mc(assigned=9, expected=9))],
        [(fresh_minis[1], _mc(assigned=10, expected=9))],
    ]
    with _Locked(cog, fresh):
        await cog.feeds.callback(cog, ctx, "Oxtail", answer="ARIEL")
    assert _sent(ctx) == [":white_check_mark: `ARIEL` is now on Oxtail.\n"
                          "⚠ Oxtail now has 10 of an expected 9."]


async def test_no_overfill_line_for_a_guess_or_when_not_over():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    cog.service.given_counts.side_effect = [
        [(fresh_minis[1], _mc(assigned=9, expected=9, confirmed=False))],
        [(fresh_minis[1], _mc(assigned=10, expected=9, confirmed=False))],
    ]
    with _Locked(cog, fresh):
        await cog.feeds.callback(cog, ctx, "Oxtail", answer="ARIEL")
    assert _sent(ctx) == [":white_check_mark: `ARIEL` is now on Oxtail."]


async def test_remove_from_mini_given():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    with _Locked(cog, fresh):
        await cog.remove_from.callback(cog, ctx, "Oxtail", answer="ARIEL")
    cog.service.unplace_given_answer.assert_awaited_once_with(
        hunt, fresh, fresh_minis[1], fresh.given_answers[0].id)
    assert _sent(ctx) == [":white_check_mark: `ARIEL` is off Oxtail."]


async def test_remove_from_when_not_there():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup()
    cog.service.unplace_given_answer.side_effect = ValueError("not placed")
    with _Locked(cog, fresh):
        await cog.remove_from.callback(cog, ctx, "Oxtail", answer="ARIEL")
    assert _sent(ctx) == [":x: `ARIEL` isn't on Oxtail."]


async def test_feeds_nothing_given_only_marks_the_given_answer():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(own=("PLUM",))
    with _Locked(cog, fresh) as taken:
        await cog.feeds_nothing.callback(cog, ctx, answer="ariel")
        await cog.feeds_something.callback(cog, ctx, answer="ARIEL")
    assert cog.service.set_given_feeds_nothing.await_args_list[0].args == (
        hunt, fresh, fresh.given_answers[0].id, True)
    assert cog.service.set_given_feeds_nothing.await_args_list[1].args[3] is False
    assert taken == [[1, 11, 12]] * 2
    cog.service.set_feeds_nothing.assert_not_awaited()
    assert _sent(ctx) == [":white_check_mark: Given answer `ARIEL` feeds nothing.",
                          ":white_check_mark: Given answer `ARIEL` can be placed again."]


async def test_feeds_nothing_number_is_always_an_own_answer():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(own=("PLUM",))
    await cog.feeds_nothing.callback(cog, ctx, answer="1")
    cog.service.set_given_feeds_nothing.assert_not_awaited()
    assert cog.service.set_feeds_nothing.await_args.args[1] == 100


async def test_feeds_nothing_own_only_or_neither_is_today_path():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(own=("PLUM",))
    await cog.feeds_nothing.callback(cog, ctx, answer="PLUM")
    cog.service.set_feeds_nothing.assert_awaited_once()
    cog.service.set_given_feeds_nothing.assert_not_awaited()
    ctx.send.reset_mock()
    await cog.feeds_nothing.callback(cog, ctx, answer="NOPE")
    assert _sent(ctx)[0].startswith(":x: No answer matches `NOPE`.")
    cog.service.set_given_feeds_nothing.assert_not_awaited()
    cog.service.set_feeds_nothing.assert_awaited_once()


async def test_feeds_nothing_whole_puzzle_is_today_path():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(own=("PLUM",))
    await cog.feeds_nothing.callback(cog, ctx, answer="")
    cog.service.set_feeds_nothing.assert_awaited_once()
    assert cog.service.set_feeds_nothing.await_args.args[1] is None
    cog.service.set_given_feeds_nothing.assert_not_awaited()


async def test_feeds_nothing_text_in_both_asks_and_never_picks():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(given=("PLUM", "BAKER"), own=("PLUM",))
    view_cls, made = _fake_choice_view("cancel")
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _Locked(cog, fresh):
        await cog.feeds_nothing.callback(cog, ctx, answer="plum")
    assert made[0].choices == [
        ("own", "Own answer", made[0].choices[0][2]),
        ("given", "Given answer", made[0].choices[1][2]),
        ("cancel", "Cancel", made[0].choices[2][2]),
    ]
    assert _sent(ctx) == ["Is `PLUM` this puzzle's own answer, or the given answer?",
                          "Nothing changed."]
    cog.service.set_feeds_nothing.assert_not_awaited()
    cog.service.set_given_feeds_nothing.assert_not_awaited()


async def test_feeds_nothing_both_own_choice_and_given_choice():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(given=("PLUM", "BAKER"), own=("PLUM",))
    cog._warn_stale_sheets = AsyncMock()
    view_cls, made = _fake_choice_view("own")
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _Locked(cog, fresh):
        await cog.feeds_nothing.callback(cog, ctx, answer="PLUM")
    cog.service.set_feeds_nothing.assert_awaited_once()
    assert cog.service.set_feeds_nothing.await_args.args[0] is fresh
    cog.service.set_given_feeds_nothing.assert_not_awaited()

    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(given=("PLUM", "BAKER"), own=("PLUM",))
    view_cls, made = _fake_choice_view("given")
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _Locked(cog, fresh):
        await cog.feeds_nothing.callback(cog, ctx, answer="PLUM")
    cog.service.set_given_feeds_nothing.assert_awaited_once()
    cog.service.set_feeds_nothing.assert_not_awaited()
    assert _sent(ctx)[-1] == ":white_check_mark: Given answer `PLUM` feeds nothing."


async def test_feeds_nothing_timeout_changes_nothing():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(given=("PLUM",), own=("PLUM",))
    view_cls, made = _fake_choice_view(None)
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _Locked(cog, fresh):
        await cog.feeds_nothing.callback(cog, ctx, answer="PLUM")
    assert _sent(ctx)[-1] == "Nothing changed."
    cog.service.set_feeds_nothing.assert_not_awaited()
    cog.service.set_given_feeds_nothing.assert_not_awaited()


async def test_given_lists_where_each_is_placed_in_mini_order():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(given=("ARIEL", "BAKER", "CAROL"))
    puzzle.given_answers[1].feeds_nothing = True
    cog.service.given_placed_on.return_value = {1: [11, 12], 2: [], 3: []}
    await cog.given.callback(cog, ctx)
    assert _sent(ctx) == ["Given answers (3):\n1. `ARIEL` → Split Pea, Oxtail\n"
                          "2. `BAKER` (feeds nothing)\n3. `CAROL`"]


async def test_given_without_minis_is_as_stage_one():
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(given=("ARIEL",))
    cog.service.get_minis = MagicMock(return_value=[])
    await cog.given.callback(cog, ctx)
    assert _sent(ctx) == ["Given answers (1):\n1. `ARIEL`"]


async def test_given_paging_stays_under_the_limit():
    names = [f"ANSWER NUMBER {i:03d} " + "X" * 30 for i in range(100)]
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(given=tuple(names))
    cog.service.given_placed_on.return_value = {
        a.id: [11, 12] for a in puzzle.given_answers}
    await cog.given.callback(cog, ctx)
    sent = _sent(ctx)
    assert len(sent) > 1 and all(len(m) <= 2000 for m in sent)
    assert sum(m.count("→ Split Pea, Oxtail") for m in sent) == 100


def _feeders_setup(counts=None, given=("ARIEL",)):
    parent = make_puzzle(id=1, name="Soup")
    parent.given_answers = _given(*given)
    mini = make_puzzle(id=12, name="Oxtail", mini_of=1)
    cog = make_cog(puzzle=mini, hunt=MagicMock())
    cog.service.given_counts = MagicMock(
        return_value=[] if counts is None else [(mini, counts)])
    cog.service.set_given_expected = AsyncMock()
    cog.service.target_group_kind = MagicMock(return_value=(None, None))
    ctx = make_ctx()
    return cog, ctx, mini, parent


async def _feeders(cog, ctx, parent, text):
    with patch("bot.cogs.puzzles.PuzzleJsonDb",
               MagicMock(**{"get_by_attr.return_value": parent})):
        await cog.feeders.callback(cog, ctx, count=text)


async def test_feeders_reports_in_a_minis_thread():
    cases = [
        (_mc(3, 9), "Oxtail: 3 given answers placed, expecting 9 — 6 still needed."),
        (_mc(3, None), "Oxtail: 3 given answers placed, no expected count set."),
        (_mc(3, 3), "Oxtail: 3 given answers placed, expecting 3 — all placed."),
        (_mc(3, 2), "Oxtail: 3 given answers placed, expecting 2 — 1 over."),
        (_mc(3, 9, False), "Oxtail: 3 given answers placed, expecting 9? — 6 still needed."),
        (_mc(1, 9), "Oxtail: 1 given answer placed, expecting 9 — 8 still needed."),
    ]
    for count, line in cases:
        cog, ctx, mini, parent = _feeders_setup(count)
        await _feeders(cog, ctx, parent, "")
        assert _sent(ctx) == [line]
        cog.service.target_group_kind.assert_not_called()


async def test_feeders_sets_and_clears_in_a_minis_thread():
    cog, ctx, mini, parent = _feeders_setup(_mc(0))
    await _feeders(cog, ctx, parent, "9")
    await _feeders(cog, ctx, parent, "9?")
    await _feeders(cog, ctx, parent, "200")
    await _feeders(cog, ctx, parent, "clear")
    hunt = cog.get_hunt(ctx)
    calls = cog.service.set_given_expected.await_args_list
    assert [(c.args, c.kwargs) for c in calls] == [
        ((hunt, mini, 9), {"confirmed": True}),
        ((hunt, mini, 9), {"confirmed": False}),
        ((hunt, mini, 200), {"confirmed": True}),
        ((hunt, mini, None), {"confirmed": True}),
    ]
    assert _sent(ctx) == [
        ":white_check_mark: Oxtail now expects 9 given answers.",
        ":white_check_mark: Oxtail now expects 9? given answers.",
        ":white_check_mark: Oxtail now expects 200 given answers.",
        ":white_check_mark: Oxtail's expected count is cleared.",
    ]


async def test_feeders_bad_counts_in_a_minis_thread_say_usage():
    usage = (":x: Give a number from 1 to 200, optionally with a ? for a guess, "
             "or clear.")
    for text in ("0", "201", "lots", "-3", "9??", "\u00b2", "\u00b2?"):
        cog, ctx, mini, parent = _feeders_setup(_mc(0))
        await _feeders(cog, ctx, parent, text)
        assert _sent(ctx) == [usage], text
        cog.service.set_given_expected.assert_not_awaited()


async def test_feeders_in_a_minis_thread_says_so_when_the_mini_is_gone():
    cog, ctx, mini, parent = _feeders_setup(_mc(0))
    cog.service.set_given_expected = AsyncMock(side_effect=ValueError("not a mini"))
    await _feeders(cog, ctx, parent, "9")
    assert _sent(ctx) == [":x: That mini is no longer there. Nothing changed."]


async def test_feeders_in_a_minis_thread_whose_parent_has_no_given_answers_is_unchanged():
    cog, ctx, mini, parent = _feeders_setup(given=())
    await _feeders(cog, ctx, parent, "9")
    cog.service.set_given_expected.assert_not_awaited()
    cog.service.target_group_kind.assert_called_once()
    assert _sent(ctx) == [":x: `!feeders` runs in a metapuzzle's own channel."]


async def test_feeders_outside_a_mini_is_unchanged_even_with_given_answers():
    parent = make_puzzle(id=1, name="Soup")
    parent.given_answers = _given("ARIEL")
    cog = make_cog(puzzle=parent, hunt=MagicMock())
    cog.service.target_group_kind = MagicMock(return_value=(None, None))
    cog.service.set_given_expected = AsyncMock()
    ctx = make_ctx()
    await cog.feeders.callback(cog, ctx, count="9")
    cog.service.set_given_expected.assert_not_awaited()
    assert _sent(ctx) == [":x: `!feeders` runs in a metapuzzle's own channel."]


async def test_an_answer_on_the_list_twice_is_named_and_never_tried_as_a_group():
    # "Add all" let ARIEL in twice. Discord names a given answer by its text, so
    # it cannot say which: each placing form says so and writes nothing.
    said = (":x: **ARIEL** is on the given list more than once, so I can't tell which you "
            "mean. Nothing changed. Place it from the dashboard (**Sort onto minis**), or "
            "take the extra one off the list with `!remove_given` and its number from `!given`.")
    for command, kwargs in (("feeds", {}), ("feeds_only", {}), ("remove_from", {})):
        cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(given=("ARIEL", "ARIEL", "BAKER"))
        await getattr(cog, command).callback(cog, ctx, "Oxtail", answer="ariel", **kwargs)
        assert _sent(ctx) == [said], command
        cog.resolve_target_group.assert_not_awaited()
        for name in ("place_given_answer", "unplace_given_answer", "place_answer",
                     "tag_with_edge", "tag_edge_only", "untag_from", "unplace_answer"):
            getattr(cog.service, name).assert_not_awaited()
    # The answer that is there once is still placed as before.
    cog, ctx, puzzle, fresh, fresh_minis, hunt = _setup(given=("ARIEL", "ARIEL", "BAKER"))
    with _Locked(cog, fresh):
        await cog.feeds.callback(cog, ctx, "Oxtail", answer="BAKER")
    cog.service.place_given_answer.assert_awaited_once()
