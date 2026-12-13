"""Tests for M8 minimeta bang commands."""
from unittest.mock import AsyncMock, MagicMock
import discord
import pytest

from tests.conftest import make_cog, make_ctx, make_puzzle
from bot.cogs.puzzles import Puzzles


def _make_cog_with_info(puzzle, hunt=None):
    """Like make_cog but also stubs cog.info (used in TestPinRefresh)."""
    cog = make_cog(puzzle, hunt)
    cog.info = AsyncMock()
    return cog


class TestMakeMiniMeta:
    """!make_minimeta is no longer a step: it writes nothing and says why."""

    @pytest.mark.asyncio
    async def test_writes_nothing_and_points_at_add_mini(self):
        puzzle = make_puzzle(id=1)
        cog = _make_cog_with_info(puzzle)
        ctx = make_ctx()
        cog.service._mark_has_minis = AsyncMock()

        await Puzzles.make_minimeta.callback(cog, ctx)

        cog.service._mark_has_minis.assert_not_called()
        cog.info.assert_not_awaited()
        ctx.send.assert_called_once_with(
            "You don't need this any more: `!add_mini name` works in any puzzle's channel.")
        assert puzzle.puzzle_type == ""


def _delete_minis_setup(count=3, *, confirm=True):
    puzzle = make_puzzle(id=1, name="Parent")
    hunt = MagicMock()
    cog = _make_cog_with_info(puzzle, hunt)
    ctx = make_ctx()
    cog.service.get_minis = MagicMock(
        return_value=[make_puzzle(id=10 + i, mini_of=1) for i in range(count)])
    cog.service.delete_minis = AsyncMock(return_value=count)
    cog._confirm_destructive = AsyncMock(return_value=confirm)
    return cog, ctx, puzzle, hunt


class TestDeleteMinis:
    @pytest.mark.asyncio
    async def test_asks_to_confirm_then_deletes_and_reports_the_count(self):
        cog, ctx, puzzle, hunt = _delete_minis_setup(3)

        await Puzzles.delete_minis.callback(cog, ctx)

        cog._confirm_destructive.assert_awaited_once_with(
            ctx, "Delete all 3 minis of **Parent** (threads and sheet tabs)? "
                 "This can't be undone.")
        cog.service.delete_minis.assert_awaited_once_with(ctx.guild, hunt, puzzle)
        ctx.send.assert_called_once_with(":white_check_mark: Deleted 3 minis of **Parent**.")

    @pytest.mark.asyncio
    async def test_refreshes_pinned_info(self):
        """#12: the pin must refresh, or it keeps showing dead mini links."""
        cog, ctx, *_ = _delete_minis_setup()

        await Puzzles.delete_minis.callback(cog, ctx)

        cog.info.assert_awaited_once_with(ctx, update=True)

    @pytest.mark.asyncio
    async def test_cancelling_the_confirmation_deletes_nothing(self):
        """This deletes EVERY mini (threads + sheet tabs). Its single-item sibling
        !delete_mini asks first; deleting the lot must too."""
        cog, ctx, *_ = _delete_minis_setup(confirm=False)

        await Puzzles.delete_minis.callback(cog, ctx)

        cog._confirm_destructive.assert_awaited_once()
        cog.service.delete_minis.assert_not_awaited()
        cog.info.assert_not_awaited()
        ctx.send.assert_not_called()

    @pytest.mark.asyncio
    async def test_a_puzzle_with_no_minis_is_told_so_without_a_prompt(self):
        cog, ctx, *_ = _delete_minis_setup(0)

        await Puzzles.delete_minis.callback(cog, ctx)

        ctx.send.assert_called_once_with(":x: This puzzle has no minis.")
        cog._confirm_destructive.assert_not_awaited()
        cog.service.delete_minis.assert_not_awaited()
        cog.info.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_no_minis_from_the_service_reports_the_same(self):
        """The minis can go between the prompt and the confirm click."""
        cog, ctx, *_ = _delete_minis_setup(2)
        cog.service.delete_minis = AsyncMock(side_effect=RuntimeError("no_minis"))

        await Puzzles.delete_minis.callback(cog, ctx)

        ctx.send.assert_called_once_with(":x: This puzzle has no minis.")
        cog.info.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_stale_sheet_reports_the_true_count_and_the_warning(self):
        from bot.core.errors import SheetRefreshError
        cog, ctx, *_ = _delete_minis_setup(3)
        error = SheetRefreshError(failed_group_ids=[5])
        error.deleted = 3
        cog.service.delete_minis = AsyncMock(side_effect=error)

        await Puzzles.delete_minis.callback(cog, ctx)

        sent = [c.args[0] for c in ctx.send.call_args_list]
        assert sent[0] == ":white_check_mark: Deleted 3 minis of **Parent**."
        assert sent[1].startswith(":warning:") and "5" in sent[1]
        cog.info.assert_awaited_once_with(ctx, update=True)

    def test_remove_minimeta_is_an_alias_of_the_same_command(self):
        assert Puzzles.delete_minis.aliases == ["remove_minimeta"]
        assert Puzzles.delete_minis.qualified_name == "delete_minis"

    def test_add_mini_help_says_any_puzzles_channel(self):
        assert "Run in any puzzle's channel." in Puzzles.add_mini.help


class TestListMinis:
    @pytest.mark.asyncio
    async def test_empty_list(self):
        puzzle = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = make_cog(puzzle)
        ctx = make_ctx()
        cog.service.get_minis = MagicMock(return_value=[])

        await Puzzles.list_minis.callback(cog, ctx)

        ctx.send.assert_called_once()
        assert "no mini" in ctx.send.call_args[0][0].lower()

    @pytest.mark.asyncio
    async def test_shows_minis_with_solve_state(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        mini1 = make_puzzle(id=2, name="Mini A", solved=False)
        mini2 = make_puzzle(id=3, name="Mini B", solved=True, solution="ANS")
        cog = make_cog(parent)
        ctx = make_ctx()
        cog.service.get_minis = MagicMock(return_value=[mini1, mini2])

        await Puzzles.list_minis.callback(cog, ctx)

        ctx.send.assert_called_once()
        # The embed should mention both mini names in its description
        embed = ctx.send.call_args.kwargs["embed"]
        assert "Mini A" in embed.description
        assert "Mini B" in embed.description


class TestSolveMiniCommand:
    @pytest.mark.asyncio
    async def test_delegates_to_service(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = _make_cog_with_info(parent)
        ctx = make_ctx()
        cog.service.solve_mini_by_number = AsyncMock(return_value=True)

        await Puzzles.solve_mini.callback(cog, ctx, 2, "ANSWER")

        cog.service.solve_mini_by_number.assert_called_once()
        args = cog.service.solve_mini_by_number.call_args[0]
        assert args[3] == 2
        assert args[4] == "ANSWER"
        ctx.send.assert_called_once()
        assert "#2" in ctx.send.call_args[0][0]

    @pytest.mark.asyncio
    async def test_bad_number_sends_error(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = make_cog(parent)
        ctx = make_ctx()
        cog.service.solve_mini_by_number = AsyncMock(side_effect=ValueError("No mini #9"))

        await Puzzles.solve_mini.callback(cog, ctx, 9, "X")

        ctx.send.assert_called_once()
        assert ":x:" in ctx.send.call_args[0][0]


class TestUnsolveMiniCommand:
    @pytest.mark.asyncio
    async def test_delegates_to_service(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = _make_cog_with_info(parent)
        ctx = make_ctx()
        cog.service.unsolve_mini_by_number = AsyncMock()

        await Puzzles.unsolve_mini.callback(cog, ctx, 1)

        cog.service.unsolve_mini_by_number.assert_called_once()
        ctx.send.assert_called_once()


class TestMiniCommandsSurfaceStaleSheets:
    """A failed meta refresh must not swallow the confirmation (M27 follow-up).

    service.solve has raised SheetRefreshError since M5, and service.unsolve
    started raising it with M27. Both !solve_mini and !unsolve_mini caught only
    ValueError, so the error escaped the command as a generic failure -- for an
    operation whose DB mutation was already committed and whose board push had
    already fired. The operator was told it failed when it had not.

    That is the same misreporting M27 set out to fix, one level up: !unsolve_mini
    is the gap M27 introduced, !solve_mini is the identical one it exposed.
    """

    @pytest.mark.asyncio
    async def test_solve_mini_reports_the_result_and_warns(self):
        from bot.core.errors import SheetRefreshError
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = _make_cog_with_info(parent)
        cog._warn_stale_sheets = AsyncMock()
        ctx = make_ctx()
        cog.service.solve_mini_by_number = AsyncMock(
            side_effect=SheetRefreshError(failed_group_ids=[5]))

        await Puzzles.solve_mini.callback(cog, ctx, 2, "ANSWER")

        cog._warn_stale_sheets.assert_awaited_once()
        sent = " ".join(str(c[0][0]) for c in ctx.send.call_args_list if c[0])
        assert "#2" in sent, sent
        assert ":x:" not in sent, sent

    @pytest.mark.asyncio
    async def test_unsolve_mini_reports_the_result_and_warns(self):
        from bot.core.errors import SheetRefreshError
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = _make_cog_with_info(parent)
        cog._warn_stale_sheets = AsyncMock()
        ctx = make_ctx()
        cog.service.unsolve_mini_by_number = AsyncMock(
            side_effect=SheetRefreshError(failed_group_ids=[5]))

        await Puzzles.unsolve_mini.callback(cog, ctx, 1)

        cog._warn_stale_sheets.assert_awaited_once()
        sent = " ".join(str(c[0][0]) for c in ctx.send.call_args_list if c[0])
        assert "#1" in sent, sent
        assert ":x:" not in sent, sent

    @pytest.mark.asyncio
    async def test_a_clean_mini_solve_warns_about_nothing(self):
        """The keeper, so "always warn" and "warn on failure" disagree."""
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = _make_cog_with_info(parent)
        cog._warn_stale_sheets = AsyncMock()
        ctx = make_ctx()
        cog.service.solve_mini_by_number = AsyncMock(return_value=True)

        await Puzzles.solve_mini.callback(cog, ctx, 2, "ANSWER")

        cog._warn_stale_sheets.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_bad_number_is_still_a_plain_refusal(self):
        """ValueError handling must survive: it is a user error, not a stale
        sheet, and must not be reported as one."""
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = make_cog(parent)
        cog._warn_stale_sheets = AsyncMock()
        ctx = make_ctx()
        cog.service.solve_mini_by_number = AsyncMock(side_effect=ValueError("No mini #9"))

        await Puzzles.solve_mini.callback(cog, ctx, 9, "X")

        cog._warn_stale_sheets.assert_not_awaited()
        assert ":x:" in ctx.send.call_args[0][0]


class TestPinRefresh:
    """add_mini / solve_mini / unsolve_mini must refresh the minimeta's pinned
    info (mirroring add_sheet) so the mini list in the pin stays current."""

    @pytest.mark.asyncio
    async def test_add_mini_refreshes_pin(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = _make_cog_with_info(parent)
        ctx = make_ctx()
        mini = make_puzzle(id=2, name="Mini A", channel_id=9001)
        cog.service.create_mini = AsyncMock(return_value=mini)

        await Puzzles.add_mini.callback(cog, ctx, "Mini A")

        cog.info.assert_awaited_once()
        assert cog.info.call_args.kwargs.get("update") is True

    @pytest.mark.asyncio
    async def test_solve_mini_refreshes_pin(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = _make_cog_with_info(parent)
        ctx = make_ctx()
        cog.service.solve_mini_by_number = AsyncMock(return_value=True)

        await Puzzles.solve_mini.callback(cog, ctx, 1, "ANS")

        cog.info.assert_awaited_once()
        assert cog.info.call_args.kwargs.get("update") is True

    @pytest.mark.asyncio
    async def test_unsolve_mini_refreshes_pin(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = _make_cog_with_info(parent)
        ctx = make_ctx()
        cog.service.unsolve_mini_by_number = AsyncMock()

        await Puzzles.unsolve_mini.callback(cog, ctx, 1)

        cog.info.assert_awaited_once()
        assert cog.info.call_args.kwargs.get("update") is True


class TestBuildEmbedListMinis:
    """_build_embed_list must append a Mini-puzzles embed when the puzzle has minis."""

    def _cog_with_minis(self, minis):
        cog = Puzzles.__new__(Puzzles)
        cog.service = MagicMock()
        cog.service.get_minis = MagicMock(return_value=minis)
        return cog

    def test_includes_minis_embed_when_present(self):
        import discord
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        mini1 = make_puzzle(id=2, name="Mini A", solved=False)
        mini2 = make_puzzle(id=3, name="Mini B", solved=True, solution="ANS")
        cog = self._cog_with_minis([mini1, mini2])

        embeds = cog._build_embed_list(None, discord.Embed(title="x"), parent, MagicMock())

        # The list lives in the description (4096) and spills into "(cont.)"
        # fields (1024 each), so look at both surfaces.
        text = " ".join(
            [e.description or "" for e in embeds]
            + [f.value for e in embeds for f in e.fields]
        )
        assert "Mini A" in text
        assert "Mini B" in text

    def test_no_minis_embed_when_none(self):
        import discord
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = self._cog_with_minis([])

        embeds = cog._build_embed_list(None, discord.Embed(title="x"), parent, MagicMock())

        assert len(embeds) == 1  # just the main embed


class TestCreateMiniListLinks:
    """create_mini_list rows should link to both the mini's thread and its sheet."""

    def _cog(self):
        cog = Puzzles.__new__(Puzzles)
        cog.service = MagicMock()
        return cog

    def test_links_thread_and_sheet_when_hunt_given(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        mini = make_puzzle(id=2, name="Mini A", channel_id=9001)
        mini.google_page_id = "777"
        hunt = MagicMock()
        hunt.google_sheet_id = "SHEETID"

        text = self._cog().create_mini_list(parent, [mini], hunt)

        # Thread jump-link (channel mention) and a hyperlinked sheet tab.
        assert "<#9001>" in text
        assert "gid=777" in text
        assert "[sheet]" in text

    def test_no_sheet_link_without_hunt(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        mini = make_puzzle(id=2, name="Mini A", channel_id=9001)
        mini.google_page_id = "777"

        text = self._cog().create_mini_list(parent, [mini])

        assert "<#9001>" in text  # thread link needs no hunt
        assert "[sheet]" not in text  # sheet link omitted when hunt absent


class TestMoveToSolvedThread:
    """move_to_solved must not crash on a thread (Thread.edit has no position=);
    a mini-puzzle thread is archived instead of repositioned."""

    @pytest.mark.asyncio
    async def test_thread_archived_not_repositioned(self):
        cog = Puzzles.__new__(Puzzles)
        ctx = MagicMock()
        ctx.channel = MagicMock(spec=discord.Thread)
        ctx.channel.edit = AsyncMock()
        ctx.send = AsyncMock()

        await Puzzles.move_to_solved.callback(cog, ctx)

        ctx.channel.edit.assert_awaited_once_with(archived=True)
        # The crashing call passed position=...; it must never be used on a thread.
        assert "position" not in ctx.channel.edit.call_args.kwargs


class TestDashboardSolvedEmbedThread:
    """Dashboard solve of a mini must post the SOLVED embed in its thread
    (resolved via get_channel_or_thread) and never try to reposition it."""

    @pytest.mark.asyncio
    async def test_posts_embed_to_thread_and_skips_reposition(self):
        puzzle = make_puzzle(id=2, name="Mini A", channel_id=9001, solved=True, solution="ANS")
        thread = MagicMock(spec=discord.Thread)
        thread.send = AsyncMock()
        thread.edit = AsyncMock()
        guild = MagicMock()
        guild.get_channel_or_thread = MagicMock(return_value=thread)

        # S3: was web_post_solved_embed; the dashboard presents through
        # Notifier.answer_written now.
        from bot.core.notifier import DiscordNotifier
        cog = MagicMock()
        cog._apply_solved_move = AsyncMock()
        n = DiscordNotifier(MagicMock(**{"get_cog.return_value": cog}))
        n._emoji = lambda guild: ""
        n.refresh_info = AsyncMock()

        await n.answer_written(guild, MagicMock(), puzzle, was_solved=False, mode="full",
                               origin="dashboard")

        # Thread resolved via get_channel_or_thread, embed posted into it.
        guild.get_channel_or_thread.assert_called_once_with(9001)
        thread.send.assert_awaited_once()
        # Never repositions a thread (Thread.edit has no position=).
        for call in thread.edit.await_args_list:
            assert "position" not in call.kwargs
        cog._apply_solved_move.assert_not_awaited()


class TestDeleteMiniCommand:
    """`!delete_mini` works from two contexts: the minimeta's channel (with a
    number) and the mini's own thread (without one)."""

    def _cog(self, puzzle, hunt=None):
        cog = make_cog(puzzle, hunt)
        cog._confirm_destructive = AsyncMock(return_value=True)
        cog.web_refresh_info = AsyncMock()
        cog.service.delete_mini = AsyncMock(return_value=MagicMock())
        return cog

    @pytest.mark.asyncio
    async def test_number_in_minimeta_channel_picks_that_mini(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta", channel_id=111)
        m1 = make_puzzle(id=10, name="First", mini_of=1, channel_id=901)
        m2 = make_puzzle(id=11, name="Second", mini_of=1, channel_id=902)
        cog = self._cog(parent)
        cog.service.get_minis.return_value = [m1, m2]
        ctx = make_ctx(channel_id=111)

        await Puzzles.delete_mini.callback(cog, ctx, 2)

        # 1-indexed against !list_minis; picking the first would be off-by-one.
        assert cog.service.delete_mini.await_args[0][2] is m2

    @pytest.mark.asyncio
    async def test_in_mini_thread_deletes_that_mini_without_a_number(self):
        mini = make_puzzle(id=10, name="Word Search", mini_of=1, channel_id=901)
        cog = self._cog(mini)
        ctx = make_ctx(channel_id=901)
        ctx.channel.parent.send = AsyncMock()

        await Puzzles.delete_mini.callback(cog, ctx, None)

        assert cog.service.delete_mini.await_args[0][2] is mini
        cog.service.get_minis.assert_not_called()

    @pytest.mark.asyncio
    async def test_thread_report_goes_to_the_parent_channel(self):
        """The thread is deleted with the mini, so a ctx.send confirmation would
        be posted into a dead channel."""
        mini = make_puzzle(id=10, mini_of=1, channel_id=901)
        cog = self._cog(mini)
        ctx = make_ctx(channel_id=901)
        parent_channel = MagicMock()
        parent_channel.send = AsyncMock()
        ctx.channel.parent = parent_channel

        await Puzzles.delete_mini.callback(cog, ctx, None)

        parent_channel.send.assert_awaited_once()
        assert "Deleted mini-puzzle" in parent_channel.send.call_args[0][0]
        # ctx.send only carried the confirm prompt, which is stubbed out here.
        ctx.send.assert_not_called()

    @pytest.mark.asyncio
    async def test_minimeta_channel_report_stays_in_that_channel(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta", channel_id=111)
        mini = make_puzzle(id=10, mini_of=1, channel_id=901)
        cog = self._cog(parent)
        cog.service.get_minis.return_value = [mini]
        ctx = make_ctx(channel_id=111)

        await Puzzles.delete_mini.callback(cog, ctx, 1)

        ctx.send.assert_awaited_once()
        assert "Deleted mini-puzzle" in ctx.send.call_args[0][0]

    @pytest.mark.asyncio
    async def test_refreshes_the_parent_pin(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta", channel_id=111)
        mini = make_puzzle(id=10, mini_of=1, channel_id=901)
        minimeta_returned = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = self._cog(parent)
        cog.service.get_minis.return_value = [mini]
        cog.service.delete_mini = AsyncMock(return_value=minimeta_returned)
        ctx = make_ctx(channel_id=111)

        await Puzzles.delete_mini.callback(cog, ctx, 1)

        # The pin lives on the MINIMETA, not the deleted mini.
        assert cog.web_refresh_info.await_args[0][2] is minimeta_returned

    @pytest.mark.asyncio
    async def test_cancelled_confirmation_deletes_nothing(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta", channel_id=111)
        cog = self._cog(parent)
        cog.service.get_minis.return_value = [make_puzzle(id=10, mini_of=1)]
        cog._confirm_destructive = AsyncMock(return_value=False)
        ctx = make_ctx(channel_id=111)

        await Puzzles.delete_mini.callback(cog, ctx, 1)

        cog.service.delete_mini.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_out_of_range_number_is_rejected(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta", channel_id=111)
        cog = self._cog(parent)
        cog.service.get_minis.return_value = [make_puzzle(id=10, mini_of=1)]
        ctx = make_ctx(channel_id=111)

        await Puzzles.delete_mini.callback(cog, ctx, 5)

        cog.service.delete_mini.assert_not_awaited()
        assert "No mini #5" in ctx.send.call_args[0][0]

    @pytest.mark.asyncio
    async def test_missing_number_in_minimeta_channel_is_rejected(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta", channel_id=111)
        cog = self._cog(parent)
        ctx = make_ctx(channel_id=111)

        await Puzzles.delete_mini.callback(cog, ctx, None)

        cog.service.delete_mini.assert_not_awaited()
        assert "list_minis" in ctx.send.call_args[0][0]

    @pytest.mark.asyncio
    async def test_number_inside_a_mini_thread_is_rejected(self):
        """Ambiguous: a number there could mean a sibling. Refuse rather than guess."""
        mini = make_puzzle(id=10, mini_of=1, channel_id=901)
        cog = self._cog(mini)
        ctx = make_ctx(channel_id=901)

        await Puzzles.delete_mini.callback(cog, ctx, 2)

        cog.service.delete_mini.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_not_a_puzzle_channel_is_rejected(self):
        cog = self._cog(None)
        ctx = make_ctx(channel_id=555)

        await Puzzles.delete_mini.callback(cog, ctx, 1)

        cog.service.delete_mini.assert_not_awaited()
