"""Discord side of multiple answers (stage 2): !answers, !add_answer,
!remove_answer, the !solve cut-short warning, and "k of n" in the pinned info."""
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.core.answers import AnswerCountShort
from bot.store.answer_data import AnswerData
from tests.conftest import make_cog, make_ctx, make_puzzle, wire_answer_notifier


def _wire(cog):
    cog.get_guild = lambda ctx: MagicMock()
    cog.get_guild_data = lambda ctx: MagicMock(discord_bot_emoji=":x:")
    # The presentation is Notifier.answer_written's: moves on the cog's
    # _apply_*_move, pins on the notifier's refresh_info (S3).
    wire_answer_notifier(cog)
    cog._warn_stale_sheets = AsyncMock()
    cog.service.refresh_matching_tab_safe = AsyncMock()
    return cog


def _rows(*texts):
    return [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]


def _fake_choice_view(value):
    """A ChoiceView stand-in whose wait() resolves to `value` (None = timeout)."""
    made = []

    class _View:
        def __init__(self, author_id, choices, *, timeout=30.0):
            self.author_id = author_id
            self.choices = choices
            self.value = None
            self.message = None
            made.append(self)

        async def wait(self):
            self.value = value

    return _View, made


def _fake_confirm_view(value):
    """A ConfirmView stand-in whose wait() resolves to `value` (None = timeout)."""
    made = []

    class _View:
        def __init__(self, author_id, *, timeout=30.0, confirm_label="Confirm delete"):
            self.author_id = author_id
            self.confirm_label = confirm_label
            self.value = None
            self.message = None
            made.append(self)

        async def wait(self):
            self.value = value

    return _View, made


def _reread(puzzle):
    """The cog's PuzzleJsonDb, for the re-read a prompt's write does once it
    takes the puzzle lock again (L1): the row is unchanged, so it is *puzzle*."""
    return patch("bot.cogs.puzzles.PuzzleJsonDb",
                 MagicMock(**{"get_by_attr.return_value": puzzle}))


def _sent_texts(ctx):
    out = []
    for call in ctx.send.call_args_list:
        if call.args:
            out.append(str(call.args[0]))
    return out


def _short_puzzle():
    p = make_puzzle(id=1, solved=False, solution="APPLE", status="partially solved")
    p.answers = _rows("APPLE")
    p.expected_answers = 3
    p.expected_answers_confirmed = True
    return p


class TestSolveCutShort:
    @pytest.mark.asyncio
    async def test_solve_cut_short_timeout_writes_nothing(self):
        puzzle = _short_puzzle()
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.solve = AsyncMock(side_effect=AnswerCountShort(2, 3))
        cog.service.add_solution = AsyncMock()
        ctx = make_ctx()
        view_cls, made = _fake_choice_view(None)

        with patch("bot.cogs.puzzles.ChoiceView", view_cls):
            await cog.solve.callback(cog, ctx, solution="kiwi")

        cog.service.solve.assert_awaited_once()
        for call in cog.service.solve.await_args_list:
            assert call.kwargs.get("allow_short") is not True
        cog.service.add_solution.assert_not_awaited()
        cog._apply_solved_move.assert_not_awaited()
        assert ":x: Cancelled — nothing recorded." in _sent_texts(ctx)
        assert "This puzzle is expecting 3 answers and this would only be the 2nd." in _sent_texts(ctx)
        assert [c[0] for c in made[0].choices] == ["solve", "add", "cancel"]

    @pytest.mark.asyncio
    async def test_solve_cut_short_cancel_writes_nothing(self):
        puzzle = _short_puzzle()
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.solve = AsyncMock(side_effect=AnswerCountShort(2, 3))
        cog.service.add_solution = AsyncMock()
        ctx = make_ctx()
        view_cls, _ = _fake_choice_view("cancel")

        with patch("bot.cogs.puzzles.ChoiceView", view_cls):
            await cog.solve.callback(cog, ctx, solution="kiwi")

        cog.service.solve.assert_awaited_once()
        cog.service.add_solution.assert_not_awaited()
        assert ":x: Cancelled — nothing recorded." in _sent_texts(ctx)

    @pytest.mark.asyncio
    async def test_solve_cut_short_choose_solve(self):
        puzzle = _short_puzzle()
        cog = _wire(make_cog(puzzle=puzzle))

        async def _solve(guild, hunt, p, solution, *, solved_by=None, allow_short=False):
            if not allow_short:
                raise AnswerCountShort(2, 3)
            p.solved = True
            p.solution = "APPLE/KIWI"
            p.answers = _rows("APPLE", "KIWI")
            p.expected_answers = 2
            return True

        cog.service.solve = AsyncMock(side_effect=_solve)
        cog.service.add_solution = AsyncMock()
        ctx = make_ctx()
        ctx.author.display_name = "Ann"
        view_cls, made = _fake_choice_view("solve")

        with patch("bot.cogs.puzzles.ChoiceView", view_cls), _reread(puzzle):
            await cog.solve.callback(cog, ctx, solution="kiwi")

        assert cog.service.solve.await_count == 2
        second = cog.service.solve.await_args_list[1]
        assert second.kwargs["allow_short"] is True
        assert second.kwargs["solved_by"] == "Ann"
        cog.service.add_solution.assert_not_awaited()
        cog._apply_solved_move.assert_awaited_once()
        assert made[0].choices[0][1] == "Solve with 2 answers"
        assert made[0].choices[0][2] == discord.ButtonStyle.success
        assert made[0].choices[1] == ("add", "Just add the answer", discord.ButtonStyle.primary)
        embeds = [c.kwargs["embed"] for c in ctx.send.call_args_list if "embed" in c.kwargs]
        assert embeds[0].title == "PUZZLE SOLVED!"

    @pytest.mark.asyncio
    async def test_solve_cut_short_choose_add(self):
        puzzle = _short_puzzle()
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.solve = AsyncMock(side_effect=AnswerCountShort(2, 3))

        async def _add(guild, hunt, p, solution, *, by=None):
            p.solution = "APPLE/KIWI"
            p.answers = _rows("APPLE", "KIWI")

        cog.service.add_solution = AsyncMock(side_effect=_add)
        ctx = make_ctx()
        ctx.author.display_name = "Ann"
        view_cls, _ = _fake_choice_view("add")

        with patch("bot.cogs.puzzles.ChoiceView", view_cls), _reread(puzzle):
            await cog.solve.callback(cog, ctx, solution="kiwi")

        cog.service.solve.assert_awaited_once()
        cog.service.add_solution.assert_awaited_once()
        assert cog.service.add_solution.await_args.args[3] == "kiwi"
        assert cog.service.add_solution.await_args.kwargs["by"] == "Ann"
        cog._apply_solved_move.assert_not_awaited()
        embed = ctx.send.call_args_list[-1].kwargs.get("embed")
        # Still open: an "answer added" note with progress, not the solved-
        # puzzle "EXTRA PUZZLE SOLUTION ADDED!" wording.
        assert embed is not None and embed.title == "ANSWER ADDED"
        assert embed.description == ":x: Added `KIWI` — 2 of 3"
        follow_up = embed.fields[0].value
        assert "!unsolve" not in follow_up
        assert "!remove_answer" in follow_up
        cog.service.notifier.refresh_info.assert_awaited_once()
        assert cog.service.notifier.refresh_info.await_args.args[2] is puzzle


class TestSolveLowersGuess:
    @pytest.mark.asyncio
    async def test_solve_that_lowers_a_guessed_count_says_so(self):
        puzzle = make_puzzle(id=1, solved=False, solution="APPLE", status="partially solved")
        puzzle.answers = _rows("APPLE")
        puzzle.expected_answers = 3
        puzzle.expected_answers_confirmed = False
        cog = _wire(make_cog(puzzle=puzzle))

        async def _solve(guild, hunt, p, solution, *, solved_by=None, allow_short=False):
            p.solved = True
            p.solution = "APPLE/KIWI"
            p.answers = _rows("APPLE", "KIWI")
            p.expected_answers = 2
            p.expected_answers_confirmed = True
            return True

        cog.service.solve = AsyncMock(side_effect=_solve)
        ctx = make_ctx()
        await cog.solve.callback(cog, ctx, solution="kiwi")

        embed = ctx.send.call_args_list[0].kwargs["embed"]
        assert "Answer count set to 2." in embed.description

    @pytest.mark.asyncio
    async def test_fresh_solve_says_nothing_about_the_count(self):
        puzzle = make_puzzle(id=1, solved=False)
        cog = _wire(make_cog(puzzle=puzzle))

        async def _solve(guild, hunt, p, solution, *, solved_by=None, allow_short=False):
            p.solved = True
            p.solution = "KIWI"
            p.answers = _rows("KIWI")
            return True

        cog.service.solve = AsyncMock(side_effect=_solve)
        ctx = make_ctx()
        await cog.solve.callback(cog, ctx, solution="kiwi")

        embed = ctx.send.call_args_list[0].kwargs["embed"]
        assert "Answer count" not in embed.description
        assert "(" not in embed.description.split("`KIWI`")[1].split("\n")[0]


class TestAnswersCommand:
    @pytest.mark.asyncio
    async def test_answers_command_parses_and_rejects(self):
        puzzle = make_puzzle(id=1, solved=False)
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.set_expected_answers = AsyncMock()
        ctx = make_ctx()
        ctx.author.display_name = "Ann"

        await cog.answers.callback(cog, ctx, count="3?")
        cog.service.set_expected_answers.assert_awaited_once()
        call = cog.service.set_expected_answers.await_args
        assert call.args[3] == 3
        assert call.kwargs["confirmed"] is False
        assert call.kwargs["by"] == "Ann"

        for bad in ("0", "abc", "51"):
            cog.service.set_expected_answers.reset_mock()
            ctx = make_ctx()
            await cog.answers.callback(cog, ctx, count=bad)
            cog.service.set_expected_answers.assert_not_awaited()
            assert any("Usage" in t and "!answers" in t for t in _sent_texts(ctx)), bad

    @pytest.mark.asyncio
    async def test_answers_confirmed_count(self):
        puzzle = make_puzzle(id=1, solved=False)
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.set_expected_answers = AsyncMock()
        ctx = make_ctx()
        await cog.answers.callback(cog, ctx, count="4")
        call = cog.service.set_expected_answers.await_args
        assert call.args[3] == 4 and call.kwargs["confirmed"] is True
        embed = ctx.send.call_args_list[-1].kwargs["embed"]
        assert embed.title == "ANSWER COUNT UPDATED"

    @pytest.mark.asyncio
    async def test_answers_raising_count_reopens(self):
        puzzle = make_puzzle(id=1, solved=True, solution="APPLE/KIWI", status="solved")
        puzzle.answers = _rows("APPLE", "KIWI")
        puzzle.expected_answers = 2
        cog = _wire(make_cog(puzzle=puzzle))

        async def _set(guild, hunt, p, count, *, confirmed, by=None):
            p.expected_answers = count
            p.expected_answers_confirmed = confirmed
            p.solved = False
            p.status = "partially solved"

        cog.service.set_expected_answers = AsyncMock(side_effect=_set)
        ctx = make_ctx()
        await cog.answers.callback(cog, ctx, count="3")

        cog._apply_unsolved_move.assert_awaited_once()
        cog._apply_solved_move.assert_not_awaited()
        embed = [c.kwargs["embed"] for c in ctx.send.call_args_list if "embed" in c.kwargs][0]
        assert embed.title == "PUZZLE REOPENED"
        assert "2 of 3" in embed.description


    @staticmethod
    def _setter():
        async def _set(guild, hunt, p, count, *, confirmed, by=None):
            p.expected_answers = count
            p.expected_answers_confirmed = confirmed
        return AsyncMock(side_effect=_set)

    @pytest.mark.asyncio
    async def test_answers_one_on_empty_puzzle_says_one(self):
        puzzle = make_puzzle(id=1, solved=False)
        puzzle.answers = []
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.set_expected_answers = self._setter()
        ctx = make_ctx()
        await cog.answers.callback(cog, ctx, count="1")
        desc = ctx.send.call_args_list[-1].kwargs["embed"].description
        assert "expects 1 answer." in desc
        assert "0" not in desc

    @pytest.mark.asyncio
    async def test_answers_one_guess_keeps_mark(self):
        puzzle = make_puzzle(id=1, solved=False)
        puzzle.answers = []
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.set_expected_answers = self._setter()
        ctx = make_ctx()
        await cog.answers.callback(cog, ctx, count="1?")
        desc = ctx.send.call_args_list[-1].kwargs["embed"].description
        assert "expects 1 answer?" in desc


class TestAddAnswer:
    def test_add_answer_is_the_command_name_with_old_aliases(self):
        from bot.cogs.puzzles import Puzzles
        cmd = Puzzles.add_answer
        assert cmd.name == "add_answer"
        assert set(cmd.aliases) >= {"add_solution", "add_to_solution"}

    @pytest.mark.asyncio
    async def test_add_answer_on_unsolved_presents_solve(self):
        puzzle = make_puzzle(id=1, solved=False)
        cog = _wire(make_cog(puzzle=puzzle))
        cog._partial_impl = AsyncMock()

        async def _add(guild, hunt, p, solution, *, by=None):
            p.solved = True
            p.solution = "KIWI"
            p.answers = _rows("KIWI")
            p.status = "solved"

        cog.service.add_solution = AsyncMock(side_effect=_add)
        ctx = make_ctx()
        ctx.author.display_name = "Ann"
        await cog.add_answer.callback(cog, ctx, answer="kiwi")

        cog._partial_impl.assert_not_awaited()
        cog.service.add_solution.assert_awaited_once()
        assert cog.service.add_solution.await_args.kwargs["by"] == "Ann"
        cog._apply_solved_move.assert_awaited_once()
        embed = ctx.send.call_args_list[0].kwargs["embed"]
        assert embed.title == "PUZZLE SOLVED!"

    @pytest.mark.asyncio
    async def test_add_answer_on_unsolved_below_count_stays_open(self):
        puzzle = make_puzzle(id=1, solved=False)
        puzzle.answers = []
        puzzle.expected_answers = 3
        cog = _wire(make_cog(puzzle=puzzle))

        async def _add(guild, hunt, p, solution, *, by=None):
            p.solution = "KIWI"
            p.answers = _rows("KIWI")

        cog.service.add_solution = AsyncMock(side_effect=_add)
        ctx = make_ctx()
        await cog.add_answer.callback(cog, ctx, answer="kiwi")

        cog._apply_solved_move.assert_not_awaited()
        cog._apply_unsolved_move.assert_not_awaited()
        embed = ctx.send.call_args_list[0].kwargs["embed"]
        assert embed.title == "ANSWER ADDED"
        assert embed.description == ":x: Added `KIWI` — 1 of 3"
        assert "!unsolve" not in embed.fields[0].value


class TestRemoveAnswer:
    @pytest.mark.asyncio
    async def test_remove_answer_ambiguous_lists_positions(self):
        puzzle = make_puzzle(id=1, solved=True, solution="KIWI/KIWI", status="solved")
        puzzle.answers = _rows("KIWI", "KIWI")
        puzzle.expected_answers = 2
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.remove_answer = AsyncMock()
        ctx = make_ctx()

        await cog.remove_answer.callback(cog, ctx, ref="kiwi")

        cog.service.remove_answer.assert_not_awaited()
        text = "\n".join(_sent_texts(ctx))
        assert "1. `KIWI`" in text and "2. `KIWI`" in text

    @pytest.mark.asyncio
    async def test_remove_answer_unknown_lists_positions(self):
        puzzle = make_puzzle(id=1, solved=False, solution="APPLE/KIWI", status="partially solved")
        puzzle.answers = _rows("APPLE", "KIWI")
        puzzle.expected_answers = 3
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.remove_answer = AsyncMock()
        ctx = make_ctx()

        await cog.remove_answer.callback(cog, ctx, ref="pear")

        cog.service.remove_answer.assert_not_awaited()
        text = "\n".join(_sent_texts(ctx))
        assert "1. `APPLE`" in text and "2. `KIWI`" in text

    @pytest.mark.asyncio
    async def test_remove_answer_by_position_reopens_solved(self):
        puzzle = make_puzzle(id=1, solved=True, solution="APPLE/KIWI", status="solved")
        puzzle.answers = _rows("APPLE", "KIWI")
        puzzle.expected_answers = 2
        cog = _wire(make_cog(puzzle=puzzle))

        async def _remove(guild, hunt, p, answer_id):
            p.answers = [a for a in p.answers if a.id != answer_id]
            p.solution = "/".join(a.answer for a in p.answers)
            p.solved = False

        cog.service.remove_answer = AsyncMock(side_effect=_remove)
        ctx = make_ctx()
        view_cls, _made = _fake_confirm_view(True)      # this take-back reopens: confirm it
        with patch("bot.cogs.puzzles.ConfirmView", view_cls), _reread(puzzle):
            await cog.remove_answer.callback(cog, ctx, ref="2")

        assert cog.service.remove_answer.await_args.args[3] == 2
        cog._apply_unsolved_move.assert_awaited_once()
        embed = [c.kwargs["embed"] for c in ctx.send.call_args_list if "embed" in c.kwargs][0]
        assert embed.title == "PUZZLE REOPENED"
        assert "1 of 2" in embed.description

    def _reopening(self):
        puzzle = make_puzzle(id=1, solved=True, solution="APPLE/KIWI", status="solved")
        puzzle.answers = _rows("APPLE", "KIWI")
        puzzle.expected_answers = 2
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.remove_answer = AsyncMock()
        cog._present_answer_write = AsyncMock()
        return puzzle, cog

    @pytest.mark.asyncio
    async def test_remove_that_would_reopen_asks_and_proceeds_on_confirm(self):
        puzzle, cog = self._reopening()
        ctx = make_ctx()
        view_cls, made = _fake_confirm_view(True)
        with patch("bot.cogs.puzzles.ConfirmView", view_cls), _reread(puzzle):
            await cog.remove_answer.callback(cog, ctx, ref="kiwi")

        assert len(made) == 1
        assert made[0].author_id == ctx.author.id
        assert made[0].confirm_label == "Take back and reopen"
        prompt = ctx.send.call_args_list[0]
        assert prompt.args[0] == (
            "Taking back `KIWI` leaves 1 of 2 answers, so this puzzle reopens: "
            "its channel and sheet go back to unsolved.")
        assert prompt.kwargs["view"] is made[0]
        assert made[0].message is ctx.send.return_value
        cog.service.remove_answer.assert_awaited_once()
        assert cog.service.remove_answer.await_args.args[3] == 2
        cog._present_answer_write.assert_awaited_once()

    @pytest.mark.parametrize("value", [None, False])     # timeout, cancel
    @pytest.mark.asyncio
    async def test_remove_that_would_reopen_changes_nothing_unless_confirmed(self, value):
        puzzle, cog = self._reopening()
        ctx = make_ctx()
        view_cls, made = _fake_confirm_view(value)
        with patch("bot.cogs.puzzles.ConfirmView", view_cls):
            await cog.remove_answer.callback(cog, ctx, ref="1")

        assert len(made) == 1
        assert "Taking back `APPLE` leaves 1 of 2 answers" in ctx.send.call_args_list[0].args[0]
        cog.service.remove_answer.assert_not_awaited()
        cog._present_answer_write.assert_not_awaited()
        assert ctx.send.call_args_list[-1].args == (":x: Cancelled — nothing changed.",)
        assert puzzle.solved is True and puzzle.solution == "APPLE/KIWI"

    @pytest.mark.asyncio
    async def test_remove_that_keeps_it_solved_does_not_ask(self):
        puzzle = make_puzzle(id=1, solved=True, solution="APPLE/KIWI/LIME", status="solved")
        puzzle.answers = _rows("APPLE", "KIWI", "LIME")
        puzzle.expected_answers = 2
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.remove_answer = AsyncMock()
        cog._present_answer_write = AsyncMock()
        view_cls, made = _fake_confirm_view(False)
        with patch("bot.cogs.puzzles.ConfirmView", view_cls):
            await cog.remove_answer.callback(cog, make_ctx(), ref="lime")
        assert made == []
        cog.service.remove_answer.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_remove_on_an_unsolved_puzzle_does_not_ask(self):
        puzzle = make_puzzle(id=1, solved=False, solution="APPLE/KIWI", status="partially solved")
        puzzle.answers = _rows("APPLE", "KIWI")
        puzzle.expected_answers = 3
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.remove_answer = AsyncMock()
        cog._present_answer_write = AsyncMock()
        view_cls, made = _fake_confirm_view(False)
        with patch("bot.cogs.puzzles.ConfirmView", view_cls):
            await cog.remove_answer.callback(cog, make_ctx(), ref="kiwi")
        assert made == []
        cog.service.remove_answer.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_remove_answer_on_unsolved_shows_removed(self):
        puzzle = make_puzzle(id=1, solved=False, solution="APPLE/KIWI", status="partially solved")
        puzzle.answers = _rows("APPLE", "KIWI")
        puzzle.expected_answers = 3
        cog = _wire(make_cog(puzzle=puzzle))

        async def _remove(guild, hunt, p, answer_id):
            p.answers = [a for a in p.answers if a.id != answer_id]
            p.solution = "/".join(a.answer for a in p.answers)

        cog.service.remove_answer = AsyncMock(side_effect=_remove)
        ctx = make_ctx()
        await cog.remove_answer.callback(cog, ctx, ref="apple")

        assert cog.service.remove_answer.await_args.args[3] == 1
        cog._apply_unsolved_move.assert_not_awaited()
        embed = ctx.send.call_args_list[-1].kwargs["embed"]
        assert embed.title == "ANSWER REMOVED"
        assert "`KIWI`" in embed.description


class TestPartial:
    @pytest.mark.asyncio
    async def test_partial_still_refuses_solved(self):
        puzzle = make_puzzle(id=1, solved=True, solution="KIWI")
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.add_partial = AsyncMock()
        ctx = make_ctx()
        await cog.partial.callback(cog, ctx, answer="lime")
        cog.service.add_partial.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_partial_passes_by_and_presents_solve_when_count_met(self):
        puzzle = make_puzzle(id=1, solved=False, solution="APPLE")
        puzzle.answers = _rows("APPLE")
        puzzle.expected_answers = 2
        cog = _wire(make_cog(puzzle=puzzle))

        async def _partial(guild, hunt, p, solution, *, by=None):
            p.solved = True
            p.solution = "APPLE/KIWI"
            p.answers = _rows("APPLE", "KIWI")

        cog.service.add_partial = AsyncMock(side_effect=_partial)
        ctx = make_ctx()
        ctx.author.display_name = "Ann"
        await cog.partial.callback(cog, ctx, answer="kiwi")

        assert cog.service.add_partial.await_args.kwargs["by"] == "Ann"
        cog._apply_solved_move.assert_awaited_once()


class TestDiscordAnswerWritesLeaveTheMatchingRefreshToTheSeam:
    """Answer writes change the Meta Matching tab; the service seam schedules
    the refresh (tests/test_matching_tab_triggers.py), so the Discord edge
    schedules none, solving or not (S1, review 2026-11-29)."""

    @pytest.mark.asyncio
    async def test_partial_that_stays_open_schedules_no_edge_refresh(self):
        puzzle = make_puzzle(id=1, solved=False, solution="APPLE")
        puzzle.answers = _rows("APPLE")
        puzzle.expected_answers = 3
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.add_partial = AsyncMock()
        await cog.partial.callback(cog, make_ctx(), answer="kiwi")
        cog.service.refresh_matching_tab_safe.assert_not_called()

    @pytest.mark.asyncio
    async def test_partial_that_solves_schedules_no_edge_refresh(self):
        puzzle = make_puzzle(id=1, solved=False, solution="APPLE")
        puzzle.answers = _rows("APPLE")
        puzzle.expected_answers = 2
        cog = _wire(make_cog(puzzle=puzzle))

        async def _partial(guild, hunt, p, solution, *, by=None):
            p.solved = True
            p.answers = _rows("APPLE", "KIWI")

        cog.service.add_partial = AsyncMock(side_effect=_partial)
        await cog.partial.callback(cog, make_ctx(), answer="kiwi")
        cog.service.refresh_matching_tab_safe.assert_not_called()

    @pytest.mark.asyncio
    async def test_unsolve_schedules_no_edge_refresh(self):
        puzzle = make_puzzle(id=1, solved=True, solution="APPLE")
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.unsolve = AsyncMock()
        await cog.unsolve.callback(cog, make_ctx())
        cog.service.refresh_matching_tab_safe.assert_not_called()


class TestInfoAnswersField:
    def test_info_shows_answers_field_only_when_progress(self):
        from bot.cogs.puzzles import Puzzles

        fresh = make_puzzle(id=1)
        embed = discord.Embed()
        Puzzles._add_puzzle_status_fields(embed, fresh)
        assert "Answers" not in [f.name for f in embed.fields]

        partial = make_puzzle(id=2, solution="APPLE", status="partially solved")
        partial.answers = _rows("APPLE")
        partial.expected_answers = 2
        partial.expected_answers_confirmed = False
        embed = discord.Embed()
        Puzzles._add_puzzle_status_fields(embed, partial)
        fields = {f.name: f.value for f in embed.fields}
        assert fields["Answers"] == "1 of 2?"


class TestEmbeds:
    def test_solved_embed_shows_progress_only_for_multi(self):
        from bot.core.notifier import build_solved_embed

        single = make_puzzle(id=1, solution="KIWI", solved=True)
        single.answers = _rows("KIWI")
        assert "(" not in build_solved_embed(":t:", single, "f").description

        multi = make_puzzle(id=2, solution="APPLE/KIWI", solved=True)
        multi.answers = _rows("APPLE", "KIWI")
        multi.expected_answers = 2
        assert "`APPLE/KIWI` (2 of 2)" in build_solved_embed(":t:", multi, "f").description

    def test_new_update_wordings(self):
        from bot.core.notifier import build_solution_update_embed

        e = build_solution_update_embed("answers", ":t:", "2 of 3", "f")
        assert e.title == "ANSWER COUNT UPDATED"
        assert e.description == ":t: This puzzle now expects 2 of 3."
        e = build_solution_update_embed("removed", ":t:", "KIWI", "f")
        assert e.title == "ANSWER REMOVED"
        assert e.description == ":t: The answers are now `KIWI`"
        e = build_solution_update_embed("reopened", ":t:", "2 of 3", "f")
        assert e.title == "PUZZLE REOPENED"
        assert e.description == ":t: More answers to come: 2 of 3."


class TestFinalReviewMinors:
    @pytest.mark.asyncio
    async def test_partial_refuses_empty_answer(self):
        puzzle = make_puzzle(id=1, solved=False)
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.add_partial = AsyncMock()
        ctx = make_ctx()
        await cog.partial.callback(cog, ctx, answer="   ")
        cog.service.add_partial.assert_not_awaited()
        assert _sent_texts(ctx) == [":x: Give the partial answer, e.g. `!partial BLUE`"]

    @pytest.mark.asyncio
    async def test_answers_names_the_count_and_answers_in(self):
        puzzle = make_puzzle(id=1, solved=False, solution="APPLE/KIWI", status="partially solved")
        puzzle.answers = _rows("APPLE", "KIWI")
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.set_expected_answers = TestAnswersCommand._setter()
        ctx = make_ctx()
        await cog.answers.callback(cog, ctx, count="3")
        desc = ctx.send.call_args_list[-1].kwargs["embed"].description
        assert desc == ":x: This puzzle now expects 3 answers (2 in)."

        ctx = make_ctx()
        await cog.answers.callback(cog, ctx, count="4?")
        desc = ctx.send.call_args_list[-1].kwargs["embed"].description
        assert desc == ":x: This puzzle now expects 4 answers? (2 in)."

    @pytest.mark.asyncio
    async def test_answers_on_mini_replies_with_the_refusal(self):
        puzzle = make_puzzle(id=1, solved=False, parent_puzzle_id=5)
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.set_expected_answers = AsyncMock(
            side_effect=ValueError("Mini puzzles have one answer"))
        ctx = make_ctx()
        await cog.answers.callback(cog, ctx, count="3")
        assert _sent_texts(ctx) == [":x: Mini puzzles have one answer."]
        assert not [c for c in ctx.send.call_args_list if "embed" in c.kwargs]

    @pytest.mark.asyncio
    async def test_remove_answer_empty_sends_usage(self):
        puzzle = make_puzzle(id=1, solved=False, solution="APPLE", status="partially solved")
        puzzle.answers = _rows("APPLE")
        cog = _wire(make_cog(puzzle=puzzle))
        cog.service.remove_answer = AsyncMock()
        ctx = make_ctx()
        await cog.remove_answer.callback(cog, ctx, ref="  ")
        cog.service.remove_answer.assert_not_awaited()
        texts = _sent_texts(ctx)
        assert texts == [":x: Usage: `!remove_answer answer` or `!remove_answer position`"]
