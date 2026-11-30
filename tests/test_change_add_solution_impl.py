"""!change_solution and !add_answer (was !add_solution) share one implementation (#80): both were
independently-copied ~30-line tails that had already drifted (add_solution's
embed was missing the Follow-up field the other three solve variants include).
Also covers #79: the "PUZZLE SOLVED!" embed is now built by one shared
bot.core.notifier.build_solved_embed formula instead of three independent
copies (bang !solve, web_post_solved_embed, and the notifier fallback).
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.notifier import build_solved_embed
from tests.conftest import make_cog, make_ctx, make_puzzle, wire_answer_notifier


def _wire_for_embed(cog):
    cog.get_guild = lambda ctx: MagicMock()
    cog.get_guild_data = lambda ctx: MagicMock(discord_bot_emoji=":x:")
    cog.service.refresh_matching_tab_safe = AsyncMock()
    wire_answer_notifier(cog)   # S3: the presentation is Notifier.answer_written
    cog._warn_stale_sheets = AsyncMock()
    return cog


class TestChangeOrAddSolutionImpl:
    @pytest.mark.asyncio
    async def test_change_mode_posts_updated_embed_with_follow_up(self):
        puzzle = make_puzzle(id=1, solved=True, solution="NEW")
        cog = _wire_for_embed(make_cog(puzzle=puzzle))
        cog.service.change_solution = AsyncMock()
        ctx = make_ctx()

        ctx.author.display_name = "Ann"

        await cog._change_or_add_solution_impl(ctx, "new answer", mode="change")

        cog.service.change_solution.assert_awaited_once()
        assert cog.service.change_solution.await_args.kwargs["by"] == "Ann"
        embed = ctx.send.call_args.kwargs["embed"]
        assert embed.title == "PUZZLE SOLUTION UPDATED!"
        assert any(f.name == "Follow-up" for f in embed.fields)
        cog.service.notifier.refresh_info.assert_awaited_once()
        assert cog.service.notifier.refresh_info.await_args.args[2] is puzzle

    @pytest.mark.asyncio
    async def test_add_mode_posts_added_embed_with_follow_up(self):
        """Regression for #80: add_solution's embed previously omitted the
        Follow-up field that change_solution/_solve_impl/_partial_impl all have."""
        puzzle = make_puzzle(id=1, solved=True, solution="OLD/EXTRA")
        cog = _wire_for_embed(make_cog(puzzle=puzzle))
        cog.service.add_solution = AsyncMock()
        ctx = make_ctx()

        await cog._change_or_add_solution_impl(ctx, "extra answer", mode="add")

        cog.service.add_solution.assert_awaited_once()
        embed = ctx.send.call_args.kwargs["embed"]
        assert embed.title == "EXTRA PUZZLE SOLUTION ADDED!"
        assert any(f.name == "Follow-up" for f in embed.fields)
        cog.service.notifier.refresh_info.assert_awaited_once()
        assert cog.service.notifier.refresh_info.await_args.args[2] is puzzle

    @pytest.mark.asyncio
    async def test_change_mode_on_several_answers_explains_and_writes_nothing(self):
        """One entry, one answer: !change_solution replaces a one-answer
        puzzle's answer; with several it says how to fix one instead."""
        from bot.store.answer_data import AnswerData
        puzzle = make_puzzle(id=1, solved=True, solution="A/B", status="solved")
        puzzle.answers = [AnswerData(id=1, answer="A", position=1),
                          AnswerData(id=2, answer="B", position=2)]
        puzzle.expected_answers = 2
        cog = _wire_for_embed(make_cog(puzzle=puzzle))
        cog.service.change_solution = AsyncMock()
        ctx = make_ctx()

        await cog._change_or_add_solution_impl(ctx, "c", mode="change")

        cog.service.change_solution.assert_not_awaited()
        ctx.send.assert_awaited_once_with(
            ":x: This puzzle has 2 answers — take one back with `!remove_answer` and add "
            "the right one with `!add_answer`, or edit it on the dashboard.")

    @pytest.mark.asyncio
    async def test_change_mode_falls_back_to_solve_impl_when_unsolved(self):
        puzzle = make_puzzle(id=1, solved=False)
        cog = _wire_for_embed(make_cog(puzzle=puzzle))
        cog._solve_impl = AsyncMock()
        cog._partial_impl = AsyncMock()
        ctx = make_ctx()

        await cog._change_or_add_solution_impl(ctx, "answer", mode="change")

        cog._solve_impl.assert_awaited_once()
        cog._partial_impl.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_change_mode_on_unsolved_one_answer_replaces_it(self):
        """!change_solution only ever replaces: an unsolved puzzle with one
        answer has it replaced through service.change_solution (count kept,
        solved derived by the seam), never a solve that adds a second."""
        from bot.store.answer_data import AnswerData
        puzzle = make_puzzle(id=1, solved=False, solution="FIG")
        puzzle.answers = [AnswerData(id=1, answer="FIG", position=1)]
        puzzle.expected_answers = 2
        cog = _wire_for_embed(make_cog(puzzle=puzzle))
        cog._solve_impl = AsyncMock()
        cog.service.change_solution = AsyncMock()
        ctx = make_ctx()

        await cog._change_or_add_solution_impl(ctx, "unique", mode="change")

        cog._solve_impl.assert_not_awaited()
        cog.service.change_solution.assert_awaited_once()
        assert cog.service.change_solution.await_args.args[3] == "unique"   # the seam upper-cases

    @pytest.mark.asyncio
    async def test_change_mode_on_unsolved_several_answers_is_refused(self):
        """The user's case: unsolved with partials AC/DC and FIG,
        !change_solution UNIQUE added a third answer and solved. Now refused
        with the several-answers message, nothing written."""
        from bot.store.answer_data import AnswerData
        puzzle = make_puzzle(id=1, solved=False, solution="AC/DC / FIG")
        puzzle.answers = [AnswerData(id=1, answer="AC/DC", position=1),
                          AnswerData(id=2, answer="FIG", position=2)]
        puzzle.expected_answers = 3
        cog = _wire_for_embed(make_cog(puzzle=puzzle))
        cog._solve_impl = AsyncMock()
        cog.service.change_solution = AsyncMock()
        cog.service.solve = AsyncMock()
        ctx = make_ctx()

        await cog._change_or_add_solution_impl(ctx, "unique", mode="change")

        cog._solve_impl.assert_not_awaited()
        cog.service.solve.assert_not_awaited()
        cog.service.change_solution.assert_not_awaited()
        ctx.send.assert_awaited_once_with(
            ":x: This puzzle has 2 answers — take one back with `!remove_answer` and add "
            "the right one with `!add_answer`, or edit it on the dashboard.")

    @pytest.mark.asyncio
    async def test_add_mode_on_unsolved_adds_instead_of_falling_back(self):
        """Stage 2 (Decision 4): !add_answer on an unsolved puzzle adds the
        answer through service.add_solution, no longer routing to !partial."""
        puzzle = make_puzzle(id=1, solved=False)
        cog = _wire_for_embed(make_cog(puzzle=puzzle))
        cog._solve_impl = AsyncMock()
        cog._partial_impl = AsyncMock()
        cog.service.add_solution = AsyncMock()
        ctx = make_ctx()

        await cog._change_or_add_solution_impl(ctx, "answer", mode="add")

        cog.service.add_solution.assert_awaited_once()
        assert cog.service.add_solution.await_args.args[3] == "answer"
        cog._partial_impl.assert_not_awaited()
        cog._solve_impl.assert_not_awaited()


class TestBuildSolvedEmbedShared:
    def test_title_and_description(self):
        puzzle = make_puzzle(id=1, solution="BLUE WHALE")
        embed = build_solved_embed(":tada:", puzzle, "custom follow-up")
        assert embed.title == "PUZZLE SOLVED!"
        assert "BLUE WHALE" in embed.description
        assert ":tada:" in embed.description
        assert embed.fields[0].name == "Follow-up"
        assert embed.fields[0].value == "custom follow-up"
        assert "solved by" not in embed.description   # no solver recorded

    def test_names_the_solver_when_recorded(self):
        """A dashboard solve has no !s message above it: the embed says who solved."""
        puzzle = make_puzzle(id=1, solution="MINE")
        puzzle.solved_by = "Uhtoff"
        embed = build_solved_embed(":tada:", puzzle, "f")
        assert embed.description.endswith("\nMarked solved by **Uhtoff**")

    def test_solver_name_is_markdown_escaped(self):
        puzzle = make_puzzle(id=1, solution="MINE")
        puzzle.solved_by = "_under_*star*"
        embed = build_solved_embed(":tada:", puzzle, "f")
        assert "Marked solved by **\\_under\\_\\*star\\***" in embed.description

    @pytest.mark.asyncio
    async def test_dashboard_solved_embed_uses_shared_builder(self):
        # S3: was web_post_solved_embed; now Notifier.answer_written.
        from bot.core.notifier import DiscordNotifier

        puzzle = make_puzzle(id=2, channel_id=111, solution="ANS")
        channel = MagicMock()
        channel.send = AsyncMock()
        channel.category = None
        guild = MagicMock()
        guild.get_channel_or_thread.return_value = channel

        n = DiscordNotifier(MagicMock())
        n.refresh_info = AsyncMock()
        puzzle.solved = True

        with patch("bot.store.GuildSettingsDb") as gsdb:
            gsdb.get.return_value = MagicMock(discord_bot_emoji="")
            await n.answer_written(guild, MagicMock(), puzzle, was_solved=False, mode="full",
                                   origin="dashboard")

        embed = channel.send.call_args.kwargs["embed"]
        assert embed.title == "PUZZLE SOLVED!"
        assert embed.fields[0].value == "Solved from the dashboard. Tidying up the sheets…"
