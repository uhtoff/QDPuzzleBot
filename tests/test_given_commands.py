"""Discord side of given answers (stage 1): !add_given, !edit_given,
!remove_given and !given."""
from unittest.mock import AsyncMock, MagicMock, patch

from bot.store.answer_data import AnswerData
from tests.conftest import make_cog, make_ctx, make_puzzle

MINI_TEXT = ":x: Given answers go on the main puzzle, not a mini. Run this in the puzzle's channel."


def _given(*texts):
    return [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]


def _setup(*given, mini_of=None):
    puzzle = make_puzzle(id=1)
    puzzle.given_answers = _given(*given)
    puzzle.mini_of = mini_of
    hunt = MagicMock()
    cog = make_cog(puzzle=puzzle, hunt=hunt)
    cog.service.add_given_answers = AsyncMock()
    cog.service.edit_given_answer = AsyncMock()
    cog.service.remove_given_answer = AsyncMock(return_value="ARIEL")
    ctx = make_ctx()
    ctx.author.display_name = "Alice"
    return cog, ctx, puzzle, hunt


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


def _reread(puzzle):
    return patch("bot.cogs.puzzles.PuzzleJsonDb",
                 MagicMock(**{"get_by_attr.return_value": puzzle}))


def _sent(ctx):
    return [str(c.args[0]) for c in ctx.send.call_args_list if c.args]


async def test_not_a_puzzle_channel():
    cog, ctx, puzzle, hunt = _setup()
    cog.get_puzzle = lambda c: None
    cog.send_not_puzzle_channel = AsyncMock()
    await cog.add_given.callback(cog, ctx, text="a")
    cog.send_not_puzzle_channel.assert_awaited_once_with(ctx)
    cog.service.add_given_answers.assert_not_awaited()


async def test_refused_in_a_minis_thread_by_all_four():
    cog, ctx, puzzle, hunt = _setup(mini_of=7)
    await cog.add_given.callback(cog, ctx, text="a")
    await cog.edit_given.callback(cog, ctx, text="a = b")
    await cog.remove_given.callback(cog, ctx, ref="a")
    await cog.given.callback(cog, ctx)
    assert _sent(ctx) == [MINI_TEXT] * 4
    cog.service.add_given_answers.assert_not_awaited()
    cog.service.edit_given_answer.assert_not_awaited()
    cog.service.remove_given_answer.assert_not_awaited()


async def test_add_given_with_nothing_says_usage():
    cog, ctx, puzzle, hunt = _setup()
    await cog.add_given.callback(cog, ctx, text="  ")
    ctx.send.assert_awaited_with(
        ":x: Usage: `!add_given` then the answers, one per line or separated by commas.")
    cog.service.add_given_answers.assert_not_awaited()


async def test_add_given_with_no_duplicates_adds_straight_away():
    cog, ctx, puzzle, hunt = _setup()
    await cog.add_given.callback(cog, ctx, text="ariel\nbaker")
    cog.service.add_given_answers.assert_awaited_once_with(
        hunt, puzzle, ["ARIEL", "BAKER"], by="Alice")
    ctx.send.assert_awaited_with("Added 2 given answers.")


async def test_add_one_given_is_singular():
    cog, ctx, puzzle, hunt = _setup()
    await cog.add_given.callback(cog, ctx, text="ariel")
    ctx.send.assert_awaited_with("Added 1 given answer.")


async def test_duplicates_ask_with_three_buttons_in_order():
    cog, ctx, puzzle, hunt = _setup("ARIEL")
    view_cls, made = _fake_choice_view("cancel")
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _reread(puzzle):
        await cog.add_given.callback(cog, ctx, text="ariel\nbaker\nbaker")
    assert "These are already on the list or repeated: `ARIEL`, `BAKER`. Are you sure?" in _sent(ctx)
    assert [(k, label) for k, label, _ in made[0].choices] == [
        ("all", "Add all"), ("skip", "Add without duplicates"), ("cancel", "Cancel")]


async def test_duplicates_add_without_duplicates_drops_them():
    cog, ctx, puzzle, hunt = _setup("ARIEL")
    view_cls, _ = _fake_choice_view("skip")
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _reread(puzzle):
        await cog.add_given.callback(cog, ctx, text="ARIEL\nBAKER\nBAKER")
    cog.service.add_given_answers.assert_awaited_once_with(
        hunt, puzzle, ["BAKER"], by="Alice")
    ctx.send.assert_awaited_with("Added 1 given answer.")


async def test_duplicates_add_all_adds_every_item_typed():
    cog, ctx, puzzle, hunt = _setup("ARIEL")
    view_cls, _ = _fake_choice_view("all")
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _reread(puzzle):
        await cog.add_given.callback(cog, ctx, text="ARIEL\nBAKER\nBAKER")
    cog.service.add_given_answers.assert_awaited_once_with(
        hunt, puzzle, ["ARIEL", "BAKER", "BAKER"], by="Alice")
    ctx.send.assert_awaited_with("Added 3 given answers.")


async def test_duplicates_timeout_writes_nothing():
    cog, ctx, puzzle, hunt = _setup("ARIEL")
    view_cls, _ = _fake_choice_view(None)
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _reread(puzzle):
        await cog.add_given.callback(cog, ctx, text="ARIEL")
    cog.service.add_given_answers.assert_not_awaited()
    ctx.send.assert_awaited_with("Nothing added.")


async def test_duplicates_cancel_writes_nothing():
    cog, ctx, puzzle, hunt = _setup("ARIEL")
    view_cls, _ = _fake_choice_view("cancel")
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _reread(puzzle):
        await cog.add_given.callback(cog, ctx, text="ARIEL")
    cog.service.add_given_answers.assert_not_awaited()
    ctx.send.assert_awaited_with("Nothing added.")


async def test_all_duplicates_then_skip_says_nothing_added():
    cog, ctx, puzzle, hunt = _setup("ARIEL", "BAKER")
    view_cls, _ = _fake_choice_view("skip")
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _reread(puzzle):
        await cog.add_given.callback(cog, ctx, text="ARIEL\nBAKER")
    ctx.send.assert_awaited_with("Nothing added: every one is already on the list.")
    cog.service.add_given_answers.assert_not_awaited()


async def test_skip_is_worked_out_against_the_list_as_it_is_after_the_question():
    cog, ctx, puzzle, hunt = _setup("ARIEL")
    view_cls, _ = _fake_choice_view("skip")
    # Another solver pasted BAKER while the question was open.
    fresh = make_puzzle(id=1)
    fresh.given_answers = _given("ARIEL", "BAKER")
    fresh.mini_of = None
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _reread(fresh):
        await cog.add_given.callback(cog, ctx, text="ARIEL\nBAKER\nCHARLIE")
    cog.service.add_given_answers.assert_awaited_once_with(
        hunt, fresh, ["CHARLIE"], by="Alice")


async def test_too_long_item_writes_nothing():
    cog, ctx, puzzle, hunt = _setup()
    await cog.add_given.callback(cog, ctx, text="OK\n" + "X" * 251)
    ctx.send.assert_awaited_with(
        ":x: `XXXXXXXXXXXXXXXXXXXX…` is longer than 250 characters. Nothing added.")
    cog.service.add_given_answers.assert_not_awaited()


async def test_over_the_cap_writes_nothing():
    cog, ctx, puzzle, hunt = _setup()
    await cog.add_given.callback(cog, ctx, text="\n".join(f"a{i}" for i in range(201)))
    ctx.send.assert_awaited_with(
        ":x: That is 201 answers; the most in one go is 200. Nothing added.")
    cog.service.add_given_answers.assert_not_awaited()


async def test_given_with_none():
    cog, ctx, puzzle, hunt = _setup()
    await cog.given.callback(cog, ctx)
    ctx.send.assert_awaited_with("No given answers. Add them with `!add_given`.")


async def test_given_lists_in_position_order():
    cog, ctx, puzzle, hunt = _setup()
    puzzle.given_answers = [AnswerData(id=2, answer="BAKER", position=2),
                            AnswerData(id=1, answer="ARIEL", position=1)]
    await cog.given.callback(cog, ctx)
    ctx.send.assert_awaited_once_with("Given answers (2):\n1. `ARIEL`\n2. `BAKER`")


async def test_given_splits_a_long_list_under_the_message_limit():
    cog, ctx, puzzle, hunt = _setup(*[f"{'W' * 40}{i}" for i in range(100)])
    await cog.given.callback(cog, ctx)
    sent = _sent(ctx)
    assert len(sent) > 1
    assert all(len(s) <= 2000 for s in sent)
    assert sent[0].startswith("Given answers (100):\n1. ")
    assert "100. `" + "W" * 40 + "99`" in sent[-1]


async def test_remove_given_by_position():
    cog, ctx, puzzle, hunt = _setup("ARIEL", "BAKER")
    await cog.remove_given.callback(cog, ctx, ref="1")
    cog.service.remove_given_answer.assert_awaited_once_with(hunt, puzzle, 1)
    ctx.send.assert_awaited_with("Removed given answer `ARIEL`.")


async def test_remove_given_with_nothing_says_usage():
    cog, ctx, puzzle, hunt = _setup("ARIEL")
    await cog.remove_given.callback(cog, ctx, ref=" ")
    ctx.send.assert_awaited_with(
        ":x: Usage: `!remove_given answer` or `!remove_given position`")


async def test_remove_given_ambiguous_asks_for_a_position_and_lists():
    cog, ctx, puzzle, hunt = _setup("ARIEL", "ARIEL")
    await cog.remove_given.callback(cog, ctx, ref="ariel")
    sent = _sent(ctx)
    assert sent[0] == ":x: `ARIEL` matches more than one given answer — give its position instead."
    assert sent[1] == "Given answers (2):\n1. `ARIEL`\n2. `ARIEL`"
    cog.service.remove_given_answer.assert_not_awaited()


async def test_remove_given_no_match_lists():
    cog, ctx, puzzle, hunt = _setup("ARIEL")
    await cog.remove_given.callback(cog, ctx, ref="zebra")
    sent = _sent(ctx)
    assert sent[0] == ":x: No given answer matches `ZEBRA`."
    assert sent[1] == "Given answers (1):\n1. `ARIEL`"
    cog.service.remove_given_answer.assert_not_awaited()


async def test_edit_given_changes_by_text():
    cog, ctx, puzzle, hunt = _setup("ARIEL", "BAKER")
    await cog.edit_given.callback(cog, ctx, text="ariel = ariel b")
    cog.service.edit_given_answer.assert_awaited_once_with(hunt, puzzle, 1, "ARIEL B")
    ctx.send.assert_awaited_with("Changed given answer `ARIEL` to `ARIEL B`.")


async def test_edit_given_splits_on_the_first_equals_only():
    cog, ctx, puzzle, hunt = _setup("ARIEL")
    await cog.edit_given.callback(cog, ctx, text="1 = a=b")
    cog.service.edit_given_answer.assert_awaited_once_with(hunt, puzzle, 1, "A=B")


async def test_edit_given_missing_a_side_says_usage():
    cog, ctx, puzzle, hunt = _setup("ARIEL")
    usage = (":x: Usage: `!edit_given answer = new answer` "
             "(or a position in place of the answer).")
    for text in ("", "ariel", "ariel =", "= new"):
        ctx.send.reset_mock()
        await cog.edit_given.callback(cog, ctx, text=text)
        ctx.send.assert_awaited_once_with(usage)
    cog.service.edit_given_answer.assert_not_awaited()


async def test_edit_given_ambiguous_and_no_match():
    cog, ctx, puzzle, hunt = _setup("ARIEL", "ARIEL")
    await cog.edit_given.callback(cog, ctx, text="ariel = x")
    assert _sent(ctx)[0] == (
        ":x: `ARIEL` matches more than one given answer — give its position instead.")
    ctx.send.reset_mock()
    await cog.edit_given.callback(cog, ctx, text="zebra = x")
    assert _sent(ctx)[0] == ":x: No given answer matches `ZEBRA`."
    cog.service.edit_given_answer.assert_not_awaited()


async def test_edit_given_that_would_duplicate_asks_and_changes_on_yes():
    cog, ctx, puzzle, hunt = _setup("ARIEL", "ARIEL B")
    view_cls, made = _fake_choice_view("all")
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _reread(puzzle):
        await cog.edit_given.callback(cog, ctx, text="1 = ariel b")
    assert "`ARIEL B` is already on the list. Are you sure?" in _sent(ctx)
    assert [(k, label) for k, label, _ in made[0].choices] == [
        ("all", "Change"), ("cancel", "Cancel")]
    cog.service.edit_given_answer.assert_awaited_once_with(hunt, puzzle, 1, "ARIEL B")
    ctx.send.assert_awaited_with("Changed given answer `ARIEL` to `ARIEL B`.")


async def test_edit_given_duplicate_cancel_changes_nothing():
    cog, ctx, puzzle, hunt = _setup("ARIEL", "ARIEL B")
    view_cls, _ = _fake_choice_view("cancel")
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), _reread(puzzle):
        await cog.edit_given.callback(cog, ctx, text="1 = ARIEL B")
    cog.service.edit_given_answer.assert_not_awaited()
    ctx.send.assert_awaited_with("Nothing changed.")


async def test_edit_given_to_its_own_text_in_another_case_is_not_a_duplicate():
    cog, ctx, puzzle, hunt = _setup("ARIEL", "BAKER")
    await cog.edit_given.callback(cog, ctx, text="1 = ariel")
    cog.service.edit_given_answer.assert_awaited_once_with(hunt, puzzle, 1, "ARIEL")


async def test_edit_given_too_long():
    cog, ctx, puzzle, hunt = _setup("ARIEL")
    await cog.edit_given.callback(cog, ctx, text="1 = " + "Y" * 251)
    ctx.send.assert_awaited_with(
        ":x: `YYYYYYYYYYYYYYYYYYYY…` is longer than 250 characters. Nothing changed.")
    cog.service.edit_given_answer.assert_not_awaited()


def test_givens_is_an_alias_of_given_and_of_nothing_else():
    from bot.cogs.puzzles import Puzzles
    assert Puzzles.given.aliases == ["givens"]
    taken = [c.name for c in Puzzles.__cog_commands__ if "givens" in (c.name, *c.aliases)]
    assert taken == ["given"]
