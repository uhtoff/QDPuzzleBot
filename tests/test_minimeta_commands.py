"""Tests for M8 minimeta bang commands."""
from unittest.mock import AsyncMock, MagicMock, patch
import discord
import pytest

from tests.conftest import make_cog, make_ctx, make_puzzle
from bot.cogs.puzzles import Puzzles
from bot.core.answers import AnswerCountShort


def _make_cog_with_info(puzzle, hunt=None):
    """Like make_cog but also stubs cog.info (used in TestPinRefresh)."""
    cog = make_cog(puzzle, hunt)
    cog.info = AsyncMock()
    return cog


def _numbered_mini(cog, mini=None):
    """Wire *cog* so `!solve_mini` / `!unsolve_mini` find *mini* by its number
    (service.mini_by_number) and re-read it under its own lock (_relock_puzzle
    reads the cog's PuzzleJsonDb; stopped by _stop_patches). Returns the mini."""
    if mini is None:
        mini = make_puzzle(id=11, name="Mini", mini_of=1, solved=False)
    cog.service.mini_by_number = MagicMock(return_value=mini)
    cog.service.solve = AsyncMock(return_value=True)
    cog.service.unsolve = AsyncMock()
    patch("bot.cogs.puzzles.PuzzleJsonDb",
          MagicMock(**{"get_by_attr.return_value": mini})).start()
    return mini


def _serve(*puzzles):
    """Serve *puzzles* by id from the cog's PuzzleJsonDb (None for any other id):
    `!delete_mini` re-reads the mini under its lock. Stopped by _stop_patches.
    Returns the mock, so a test can take a row away mid-command."""
    by_id = {p.id: p for p in puzzles}
    dao = MagicMock()
    dao.get_by_attr.side_effect = lambda **kw: by_id.get(kw.get("id"))
    dao.rows = by_id
    patch("bot.cogs.puzzles.PuzzleJsonDb", dao).start()
    return dao


def _delete_minis_setup(count=3, *, confirm=True):
    puzzle = make_puzzle(id=1, name="Parent")
    hunt = MagicMock()
    cog = _make_cog_with_info(puzzle, hunt)
    ctx = make_ctx()
    cog.service.get_minis = MagicMock(
        return_value=[make_puzzle(id=10 + i, mini_of=1) for i in range(count)])
    cog.service.delete_minis = AsyncMock(return_value=count)
    cog._confirm_destructive = AsyncMock(return_value=confirm)
    # The delete re-reads the puzzle under its lock (_relock_puzzle): serve the
    # same object from the cog's import site; stopped by _stop_patches.
    patch("bot.cogs.puzzles.PuzzleJsonDb",
          MagicMock(**{"get_by_attr.return_value": puzzle})).start()
    return cog, ctx, puzzle, hunt


@pytest.fixture(autouse=True)
def _stop_patches():
    yield
    patch.stopall()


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

    def test_the_old_minimeta_commands_are_gone(self):
        """Stage 3: `!make_minimeta` (it only replied it was not needed) and the
        `!remove_minimeta` alias were kept until now."""
        assert Puzzles.delete_minis.aliases == []
        assert Puzzles.delete_minis.qualified_name == "delete_minis"
        assert not hasattr(Puzzles, "make_minimeta")

    def test_add_mini_help_says_any_puzzles_channel(self):
        assert "Run in any puzzle's channel." in Puzzles.add_mini.help


class TestDeleteMinisLock:
    """!delete_minis holds the parent's puzzle lock for the delete, as the
    dashboard's DELETE /puzzles/<id>/minis does -- and NOT across the prompt."""

    @staticmethod
    def _setup(*, confirm=True):
        from unittest.mock import patch
        from bot.core.locks import _PUZZLE_LOCKS
        cog, ctx, puzzle, hunt = _delete_minis_setup(2, confirm=confirm)
        # with_puzzle_mutex reads ctx.env first (a MagicMock on a bare ctx).
        ctx.env = cog.environment[ctx.message.id] = {"puzzle": puzzle}
        lock = _PUZZLE_LOCKS[puzzle.id]
        pdb = patch("bot.cogs.puzzles.PuzzleJsonDb",
                    MagicMock(**{"get_by_attr.return_value": puzzle}))
        return cog, ctx, puzzle, lock, pdb

    @pytest.mark.asyncio
    async def test_the_service_runs_under_the_parents_lock_and_frees_it(self):
        cog, ctx, puzzle, lock, pdb = self._setup()
        held = []

        async def delete(*a):
            held.append(lock.locked())
            return 2
        cog.service.delete_minis = AsyncMock(side_effect=delete)

        with pdb:
            await Puzzles.delete_minis.callback(cog, ctx)

        assert held == [True]
        assert not lock.locked()
        ctx.send.assert_called_once_with(":white_check_mark: Deleted 2 minis of **Parent**.")

    @pytest.mark.asyncio
    async def test_the_delete_holds_every_minis_lock_as_well(self):
        """Whatever deletes a mini holds its lock (user, 2026-12-13): the parent's
        and each mini's, in one acquisition, and none of them across the prompt."""
        from bot.core.locks import _PUZZLE_LOCKS
        cog, ctx, puzzle, lock, pdb = self._setup()
        minis = cog.service.get_minis.return_value            # ids 10 and 11
        mini_locks = [_PUZZLE_LOCKS[m.id] for m in minis]
        held, at_prompt = [], []

        async def confirm(*a, **k):
            at_prompt.append([lock.locked(), *(m.locked() for m in mini_locks)])
            return True
        cog._confirm_destructive = AsyncMock(side_effect=confirm)

        async def delete(*a):
            held.append([lock.locked(), *(m.locked() for m in mini_locks)])
            return 2
        cog.service.delete_minis = AsyncMock(side_effect=delete)

        with pdb, patch("bot.store.PuzzleJsonDb.get_minis", MagicMock(return_value=minis)):
            await Puzzles.delete_minis.callback(cog, ctx)

        assert at_prompt == [[False, False, False]]
        assert held == [[True, True, True]]
        assert not lock.locked() and not any(m.locked() for m in mini_locks)

    @pytest.mark.asyncio
    async def test_the_lock_is_freed_when_the_sheet_refresh_fails(self):
        from bot.core.errors import SheetRefreshError
        cog, ctx, puzzle, lock, pdb = self._setup()
        held = []
        error = SheetRefreshError(failed_group_ids=[5])
        error.deleted = 2

        async def delete(*a):
            held.append(lock.locked())
            raise error
        cog.service.delete_minis = AsyncMock(side_effect=delete)

        with pdb:
            await Puzzles.delete_minis.callback(cog, ctx)

        assert held == [True]
        assert not lock.locked()

    @pytest.mark.asyncio
    async def test_the_lock_is_not_held_while_the_confirmation_is_open(self):
        cog, ctx, puzzle, lock, pdb = self._setup()
        held = []

        async def confirm(*a, **k):
            held.append(lock.locked())
            return True
        cog._confirm_destructive = AsyncMock(side_effect=confirm)

        with pdb:
            await Puzzles.delete_minis.callback(cog, ctx)

        assert held == [False]
        cog.service.delete_minis.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_a_puzzle_deleted_while_the_prompt_is_open_deletes_nothing(self):
        cog, ctx, puzzle, lock, pdb = self._setup()

        with pdb as dao:
            async def confirm(*a, **k):
                dao.get_by_attr.return_value = None      # the row goes meanwhile
                return True
            cog._confirm_destructive = AsyncMock(side_effect=confirm)
            await Puzzles.delete_minis.callback(cog, ctx)

        ctx.send.assert_called_once_with(
            ":x: This puzzle no longer exists \u2014 nothing was deleted.")
        cog.service.delete_minis.assert_not_awaited()
        cog.info.assert_not_awaited()
        assert not lock.locked()

    @pytest.mark.asyncio
    async def test_a_busy_puzzle_is_refused_without_prompting(self):
        cog, ctx, puzzle, lock, pdb = self._setup()

        with pdb:
            async with lock:
                await Puzzles.delete_minis.callback(cog, ctx)

        cog._confirm_destructive.assert_not_awaited()
        cog.service.delete_minis.assert_not_awaited()
        assert "busy" in ctx.send.call_args.args[0]


class TestListMinis:
    @pytest.mark.asyncio
    async def test_empty_list(self):
        puzzle = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = make_cog(puzzle)
        ctx = make_ctx()
        cog.service.get_minis = MagicMock(return_value=[])

        await Puzzles.list_minis.callback(cog, ctx)

        ctx.send.assert_called_once_with(
            ":x: This puzzle has no minis. Use `!add_mini name` to add one.")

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
        mini = _numbered_mini(cog)

        await Puzzles.solve_mini.callback(cog, ctx, 2, "ANSWER")

        cog.service.mini_by_number.assert_called_once_with(1, 2)
        cog.service.solve.assert_awaited_once()
        args = cog.service.solve.await_args.args
        assert args[2] is mini
        assert args[3] == "ANSWER"
        ctx.send.assert_called_once()
        assert "#2" in ctx.send.call_args[0][0]

    @pytest.mark.asyncio
    async def test_bad_number_sends_error(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = make_cog(parent)
        ctx = make_ctx()
        _numbered_mini(cog)
        cog.service.mini_by_number = MagicMock(side_effect=ValueError("No mini #9"))

        await Puzzles.solve_mini.callback(cog, ctx, 9, "X")

        ctx.send.assert_called_once()
        assert ":x:" in ctx.send.call_args[0][0]
        cog.service.solve.assert_not_awaited()


class TestUnsolveMiniCommand:
    @pytest.mark.asyncio
    async def test_delegates_to_service(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = _make_cog_with_info(parent)
        ctx = make_ctx()
        mini = _numbered_mini(cog)

        await Puzzles.unsolve_mini.callback(cog, ctx, 1)

        cog.service.mini_by_number.assert_called_once_with(1, 1)
        cog.service.unsolve.assert_awaited_once()
        assert cog.service.unsolve.await_args.args[2] is mini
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
        _numbered_mini(cog)
        cog.service.solve = AsyncMock(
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
        _numbered_mini(cog)
        cog.service.unsolve = AsyncMock(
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
        _numbered_mini(cog)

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
        _numbered_mini(cog)
        cog.service.mini_by_number = MagicMock(side_effect=ValueError("No mini #9"))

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

        await Puzzles.add_mini.callback(cog, ctx, name="Mini A")

        cog.info.assert_awaited_once()
        assert cog.info.call_args.kwargs.get("update") is True

    @pytest.mark.asyncio
    async def test_solve_mini_refreshes_pin(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = _make_cog_with_info(parent)
        ctx = make_ctx()
        _numbered_mini(cog)

        await Puzzles.solve_mini.callback(cog, ctx, 1, "ANS")

        cog.info.assert_awaited_once()
        assert cog.info.call_args.kwargs.get("update") is True

    @pytest.mark.asyncio
    async def test_unsolve_mini_refreshes_pin(self):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        cog = _make_cog_with_info(parent)
        ctx = make_ctx()
        _numbered_mini(cog)

        await Puzzles.unsolve_mini.callback(cog, ctx, 1)

        cog.info.assert_awaited_once()
        assert cog.info.call_args.kwargs.get("update") is True


class TestDeleteMiniLock:
    """!delete_mini asks outside any lock, as !delete_minis does, then deletes
    under the MINI's lock. (The dashboard's delete of a mini holds the PARENT's:
    the two differ until the lock rule for deleting a mini is settled, review
    2026-12-13 finding 3.)"""

    @staticmethod
    def _setup(*, in_thread):
        from bot.core.locks import _PUZZLE_LOCKS
        parent = make_puzzle(id=1, name="Parent", channel_id=111)
        mini = make_puzzle(id=10, name="Kid", mini_of=1, channel_id=901)
        here = mini if in_thread else parent
        cog = make_cog(here)
        cog._confirm_destructive = AsyncMock(return_value=True)
        cog.web_refresh_info = AsyncMock()
        cog.service.delete_mini = AsyncMock(return_value=parent)
        cog.service.get_minis.return_value = [mini]
        dao = _serve(parent, mini)
        ctx = make_ctx(channel_id=here.channel_id)
        ctx.channel.parent.send = AsyncMock()
        ctx.env = cog.environment[ctx.message.id] = {"puzzle": here}
        number = None if in_thread else 1
        return cog, ctx, mini, number, dao, _PUZZLE_LOCKS[parent.id], _PUZZLE_LOCKS[mini.id]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("in_thread", [False, True])
    async def test_no_lock_is_held_while_the_confirmation_is_open(self, in_thread):
        cog, ctx, mini, number, dao, parent_lock, mini_lock = self._setup(in_thread=in_thread)
        held = []

        async def confirm(*a, **k):
            held.append((parent_lock.locked(), mini_lock.locked()))
            return True
        cog._confirm_destructive = AsyncMock(side_effect=confirm)

        await Puzzles.delete_mini(cog, ctx, number)

        assert held == [(False, False)]
        cog.service.delete_mini.assert_awaited_once()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("in_thread", [False, True])
    async def test_the_delete_holds_the_minis_lock_only_and_frees_it(self, in_thread):
        cog, ctx, mini, number, dao, parent_lock, mini_lock = self._setup(in_thread=in_thread)
        held = []

        async def delete(*a):
            held.append((parent_lock.locked(), mini_lock.locked()))
            return dao.rows[1]
        cog.service.delete_mini = AsyncMock(side_effect=delete)

        await Puzzles.delete_mini(cog, ctx, number)

        assert held == [(False, True)]
        assert cog.service.delete_mini.await_args.args[2] is mini
        assert not parent_lock.locked() and not mini_lock.locked()

    @pytest.mark.asyncio
    async def test_a_mini_deleted_while_the_prompt_is_open_deletes_nothing(self):
        cog, ctx, mini, number, dao, parent_lock, mini_lock = self._setup(in_thread=False)

        async def confirm(*a, **k):
            del dao.rows[10]                    # the row goes meanwhile
            return True
        cog._confirm_destructive = AsyncMock(side_effect=confirm)

        await Puzzles.delete_mini(cog, ctx, number)

        cog.service.delete_mini.assert_not_awaited()
        cog.web_refresh_info.assert_not_awaited()
        ctx.send.assert_called_once_with(
            ":x: This mini no longer exists \u2014 nothing was deleted.")
        assert not mini_lock.locked()

    @pytest.mark.asyncio
    async def test_cancelling_deletes_nothing_and_takes_no_lock(self):
        cog, ctx, mini, number, dao, parent_lock, mini_lock = self._setup(in_thread=False)
        cog._confirm_destructive = AsyncMock(return_value=False)

        await Puzzles.delete_mini(cog, ctx, number)

        cog.service.delete_mini.assert_not_awaited()
        assert not parent_lock.locked() and not mini_lock.locked()


class TestNumberedMiniLock:
    """`!solve_mini` / `!unsolve_mini` write the mini under the MINI's lock, as the
    dashboard and `!solve` in its thread do, and never hold the parent's with it."""

    @staticmethod
    def _setup():
        from bot.core.locks import _PUZZLE_LOCKS
        parent = make_puzzle(id=1, name="Parent")
        cog = _make_cog_with_info(parent)
        ctx = make_ctx()
        mini = _numbered_mini(cog)
        # with_puzzle_mutex reads ctx.env first (a MagicMock on a bare ctx).
        ctx.env = cog.environment[ctx.message.id] = {"puzzle": parent}
        return cog, ctx, mini, _PUZZLE_LOCKS[parent.id], _PUZZLE_LOCKS[mini.id]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("command", ["solve_mini", "unsolve_mini"])
    async def test_the_write_holds_the_minis_lock_and_not_the_parents(self, command):
        cog, ctx, mini, parent_lock, mini_lock = self._setup()
        held = []

        async def write(*a, **k):
            held.append((parent_lock.locked(), mini_lock.locked()))
        cog.service.solve = AsyncMock(side_effect=write)
        cog.service.unsolve = AsyncMock(side_effect=write)

        if command == "solve_mini":
            await Puzzles.solve_mini(cog, ctx, 1, "ANSWER")
        else:
            await Puzzles.unsolve_mini(cog, ctx, 1)

        assert held == [(False, True)]
        assert not parent_lock.locked() and not mini_lock.locked()

    @pytest.mark.asyncio
    async def test_the_number_is_resolved_under_the_parents_lock(self):
        cog, ctx, mini, parent_lock, mini_lock = self._setup()
        held = []

        def resolve(parent_id, number):
            held.append((parent_lock.locked(), mini_lock.locked()))
            return mini
        cog.service.mini_by_number = MagicMock(side_effect=resolve)

        await Puzzles.solve_mini(cog, ctx, 1, "ANSWER")

        assert held == [(True, False)]

    @pytest.mark.asyncio
    async def test_a_mini_deleted_before_its_lock_is_taken_records_nothing(self):
        cog, ctx, mini, parent_lock, mini_lock = self._setup()
        patch.stopall()
        patch("bot.cogs.puzzles.PuzzleJsonDb",
              MagicMock(**{"get_by_attr.return_value": None})).start()

        await Puzzles.solve_mini(cog, ctx, 1, "ANSWER")

        cog.service.solve.assert_not_awaited()
        cog.info.assert_not_awaited()
        assert ctx.send.call_args_list[-1].args[0] == (
            ":x: Mini #1 no longer exists \u2014 nothing recorded.")
        assert not mini_lock.locked()

    @pytest.mark.asyncio
    async def test_the_cut_short_prompt_opens_with_no_lock_held(self):
        cog, ctx, mini, parent_lock, mini_lock = self._setup()
        cog.service.solve = AsyncMock(side_effect=AnswerCountShort(1, 3))
        held = []

        async def prompt(*a, **k):
            held.append((parent_lock.locked(), mini_lock.locked()))
        cog._solve_cut_short = AsyncMock(side_effect=prompt)

        await Puzzles.solve_mini(cog, ctx, 1, "BETA")

        assert held == [(False, False)]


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
        _serve(parent, m1, m2)
        ctx = make_ctx(channel_id=111)

        await Puzzles.delete_mini.callback(cog, ctx, 2)

        # 1-indexed against !list_minis; picking the first would be off-by-one.
        assert cog.service.delete_mini.await_args[0][2] is m2

    @pytest.mark.asyncio
    async def test_in_mini_thread_deletes_that_mini_without_a_number(self):
        mini = make_puzzle(id=10, name="Word Search", mini_of=1, channel_id=901)
        cog = self._cog(mini)
        _serve(mini)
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
        _serve(mini)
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
        _serve(parent, mini)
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
        _serve(parent, mini)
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
        _serve(mini)
        ctx = make_ctx(channel_id=901)

        await Puzzles.delete_mini.callback(cog, ctx, 2)

        cog.service.delete_mini.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_not_a_puzzle_channel_is_rejected(self):
        cog = self._cog(None)
        ctx = make_ctx(channel_id=555)

        await Puzzles.delete_mini.callback(cog, ctx, 1)

        cog.service.delete_mini.assert_not_awaited()


class TestSolveMiniOnACompleteMini:
    """`!solve_mini n BETA` on a mini that is already complete says what `!solve BETA`
    says in a solved ordinary puzzle's channel, and records nothing."""

    @pytest.mark.asyncio
    async def test_same_reply_as_solve_and_alpha_is_kept(self):
        from unittest.mock import patch
        from bot.store.answer_data import AnswerData

        solved = make_puzzle(id=11, name="Mini", mini_of=1, solved=True, solution="ALPHA")
        solved.answers = [AnswerData(id=1, answer="ALPHA", position=1)]
        parent = make_puzzle(id=1)

        cog = _make_cog_with_info(solved)
        cog.get_hunt = lambda ctx: MagicMock()
        ctx = make_ctx()
        await Puzzles.solve.callback(cog, ctx, solution="BETA")
        solve_reply = ctx.send.call_args_list[-1].args[0]

        cog = _make_cog_with_info(parent)
        from bot.core.puzzle_service import PuzzleService
        cog.service = PuzzleService(MagicMock())
        cog.service.solve = AsyncMock()
        ctx = make_ctx()
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
                patch("bot.cogs.puzzles.PuzzleJsonDb",
                      MagicMock(**{"get_by_attr.return_value": solved})):
            pdb.get_minis.return_value = [solved]
            await Puzzles.solve_mini.callback(cog, ctx, 1, "BETA")
        assert ctx.send.call_args_list[-1].args[0] == solve_reply
        assert solve_reply == ":x: This puzzle appears to already be solved"
        cog.service.solve.assert_not_awaited()
        assert [a.answer for a in solved.answers] == ["ALPHA"]
        cog.info.assert_not_awaited()


class TestSolveMiniCutShort:
    """A mini expecting more answers than this would leave gets `!solve`'s
    Solve / Just add / Cancel prompt instead of a traceback."""

    @pytest.mark.asyncio
    async def test_short_solve_prompts_like_solve(self):
        parent = make_puzzle(id=1)
        mini = make_puzzle(id=11, name="Mini", mini_of=1, solved=False)
        cog = _make_cog_with_info(parent)
        _numbered_mini(cog, mini)
        cog.service.solve = AsyncMock(side_effect=AnswerCountShort(1, 3))
        cog._solve_cut_short = AsyncMock()
        ctx = make_ctx()

        await Puzzles.solve_mini.callback(cog, ctx, 1, "BETA")

        cog._solve_cut_short.assert_awaited_once()
        args = cog._solve_cut_short.await_args.args
        assert args[0] is ctx and args[1] is mini and args[3] == "BETA"
        cog.info.assert_not_awaited()


class TestPInAMiniThread:
    """`!p Extra` typed in Mini Two's thread (a mini of Parent, in group Round One)
    asks whether a new mini or a puzzle in the group was meant."""

    PROMPT = "Did you mean a new mini of **Parent**, or a puzzle in **Round One**?"

    @staticmethod
    def _fake_view(value):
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

    @staticmethod
    def _setup(*, in_mini=True, group_name="Round One"):
        from bot.cogs.puzzles import Puzzles as _P
        from tests.conftest import make_hunt, make_round

        cog = _P(MagicMock())
        cog.check_available_space = AsyncMock(return_value=True)
        hunt = make_hunt(id=1)
        parent = make_puzzle(id=1, name="Parent", channel_id=5001)
        mini = make_puzzle(id=2, name="Mini Two", mini_of=1)
        group = make_round(id=7, name=group_name) if group_name else None
        here = mini if in_mini else parent
        # The group comes from the PARENT's channel, never from the thread's own
        # environment (None there, as for a real mini whose tags hold no group).
        parent_channel = MagicMock(name="parent_channel")
        cog._tag_group_for_channel = lambda ch: group if ch is parent_channel else None
        cog.parent_channel = parent_channel
        if in_mini:
            group_in_env = None
        else:
            group_in_env = group
        ctx = make_ctx(message_id=4242)
        ctx.env = None
        ctx.guild.get_channel = lambda cid: cog.parent_channel if cid == parent.channel_id else None
        cog.environment[4242] = {"channel_type": "Puzzle", "hunt": hunt, "tag_group": group_in_env,
                                 "puzzle": here, "guild": ctx.guild, "guild_data": None,
                                 "gsheet_cog": None}
        cog.service.create_puzzle = AsyncMock(return_value=None)
        cog.service.create_mini = AsyncMock(
            return_value=make_puzzle(id=3, name="Extra", channel_id=9001, mini_of=1))
        cog.info = AsyncMock()
        cog.web_refresh_info = AsyncMock()
        return cog, ctx, hunt, parent, group

    async def _run(self, cog, ctx, parent, view_cls, arg="Extra", target_group=None):
        from unittest.mock import patch
        with patch("bot.cogs.puzzles.ChoiceView", view_cls), \
             patch("bot.cogs.puzzles.TagGroupJsonDb") as gdb, \
             patch("bot.cogs.puzzles.PuzzleJsonDb") as pdb, \
             patch("bot.core.notifier.DiscordNotifier", MagicMock()):
            pdb.check_duplicates_in_hunt.return_value = False
            gdb.get_by_attr.side_effect = (
                lambda **kw: target_group if kw.get("target_puzzle_id") == parent.id else None)
            here = cog.environment[ctx.message.id]["puzzle"]
            rows = {parent.id: parent, here.id: here}
            pdb.get_by_attr.side_effect = lambda **kw: rows.get(kw.get("id"))
            await Puzzles.puzzle.callback(cog, ctx, arg=arg)

    @pytest.mark.asyncio
    async def test_asks_with_three_buttons_and_creates_nothing_yet(self):
        cog, ctx, _hunt, parent, _g = self._setup()
        view_cls, made = self._fake_view(None)
        await self._run(cog, ctx, parent, view_cls)
        assert ctx.send.call_args_list[0].args[0] == self.PROMPT
        assert [(k, label) for k, label, _s in made[0].choices] == [
            ("mini", "New mini"), ("group", "Puzzle in the group"), ("cancel", "Cancel")]
        cog.service.create_mini.assert_not_awaited()
        cog.service.create_puzzle.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_new_mini_runs_add_minis_code_on_the_parent(self):
        cog, ctx, hunt, parent, _g = self._setup()
        view_cls, _made = self._fake_view("mini")
        await self._run(cog, ctx, parent, view_cls)
        cog.service.create_mini.assert_awaited_once_with(ctx.guild, hunt, parent, "Extra")
        cog.service.create_puzzle.assert_not_awaited()
        assert ctx.send.call_args_list[-1].args[0] == (
            ":white_check_mark: Created mini **Extra**. Thread: <#9001>")
        # the PARENT's pin is the one refreshed, not the mini thread's own
        cog.web_refresh_info.assert_awaited_once()
        assert cog.web_refresh_info.await_args.args[2] is parent
        cog.info.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_new_mini_refusal_is_add_minis_refusal(self):
        cog, ctx, _hunt, parent, _g = self._setup()
        cog.service.create_mini = AsyncMock(side_effect=RuntimeError("mini_of_a_mini"))
        view_cls, _made = self._fake_view("mini")
        await self._run(cog, ctx, parent, view_cls)
        from bot.core.refusals import MINI_REFUSALS
        assert ctx.send.call_args_list[-1].args[0] == f":x: {MINI_REFUSALS['mini_of_a_mini']}"
        cog.web_refresh_info.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_puzzle_in_the_group_is_todays_creation(self):
        cog, ctx, hunt, parent, group = self._setup()
        view_cls, _made = self._fake_view("group")
        await self._run(cog, ctx, parent, view_cls)
        cog.service.create_mini.assert_not_awaited()
        cog.service.create_puzzle.assert_awaited_once()
        args = cog.service.create_puzzle.await_args
        assert args.args[1:4] == (hunt, group, "Extra")
        assert args.kwargs["is_meta"] is False and args.kwargs["on_channel_clash"] == "ask"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("choice", ["cancel", None])
    async def test_cancel_or_timeout_creates_nothing(self, choice):
        cog, ctx, _hunt, parent, _g = self._setup()
        view_cls, _made = self._fake_view(choice)
        await self._run(cog, ctx, parent, view_cls)
        cog.service.create_mini.assert_not_awaited()
        cog.service.create_puzzle.assert_not_awaited()
        assert ctx.send.call_args_list[-1].args[0] == ":x: Cancelled."

    @pytest.mark.asyncio
    async def test_only_the_author_can_press(self):
        cog, ctx, _hunt, parent, _g = self._setup()
        view_cls, made = self._fake_view("cancel")
        await self._run(cog, ctx, parent, view_cls)
        assert made[0].author_id == ctx.author.id

    @pytest.mark.asyncio
    async def test_no_prompt_in_the_parents_or_an_ordinary_puzzles_channel(self):
        cog, ctx, _hunt, parent, group = self._setup(in_mini=False)
        view_cls, made = self._fake_view("cancel")
        await self._run(cog, ctx, parent, view_cls)
        assert made == []
        cog.service.create_puzzle.assert_awaited_once()
        cog.service.create_mini.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_no_group_asks_about_an_ordinary_puzzle(self):
        cog, ctx, _hunt, parent, _g = self._setup(group_name=None)
        view_cls, made = self._fake_view("group")
        await self._run(cog, ctx, parent, view_cls)
        assert ctx.send.call_args_list[0].args[0] == (
            "Did you mean a new mini of **Parent**, or an ordinary puzzle?")
        assert [label for _k, label, _s in made[0].choices] == [
            "New mini", "Ordinary puzzle", "Cancel"]
        assert cog.service.create_puzzle.await_args.args[2] is None

    @pytest.mark.asyncio
    async def test_group_comes_from_the_parents_channel_category(self):
        cog, ctx, hunt, parent, group = self._setup()
        view_cls, _made = self._fake_view("group")
        await self._run(cog, ctx, parent, view_cls)
        assert ctx.send.call_args_list[0].args[0] == self.PROMPT
        assert cog.service.create_puzzle.await_args.args[2] is group

    @pytest.mark.asyncio
    async def test_a_promoted_parent_gives_what_p_gives_in_its_own_channel(self):
        from tests.conftest import make_round
        cog, ctx, hunt, parent, _cat = self._setup()
        target = make_round(id=8, name="Parent Group", target_puzzle_id=1)
        target.type = "Metapuzzle"
        view_cls, _made = self._fake_view("group")
        await self._run(cog, ctx, parent, view_cls, target_group=target)
        from unittest.mock import patch
        with patch("bot.cogs.puzzles.TagGroupJsonDb") as gdb:
            gdb.get_by_attr.return_value = target
            expected = cog._group_for_puzzle_channel(parent, cog.parent_channel)
        assert expected is target
        assert cog.service.create_puzzle.await_args.args[2] is expected
        assert ctx.send.call_args_list[0].args[0] == (
            "Did you mean a new mini of **Parent**, or a puzzle in **Parent Group**?")

    @pytest.mark.asyncio
    async def test_a_parent_channel_with_no_group_asks_about_an_ordinary_puzzle(self):
        cog, ctx, _hunt, parent, _g = self._setup(group_name=None)
        view_cls, _made = self._fake_view("group")
        await self._run(cog, ctx, parent, view_cls)
        assert ctx.send.call_args_list[0].args[0].endswith("or an ordinary puzzle?")
        assert cog.service.create_puzzle.await_args.args[2] is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("category_group", ["Round One", None])
    async def test_a_hidden_minimeta_group_is_never_the_destination(self, category_group):
        from tests.conftest import make_round
        from bot.store import MINIMETA_GROUP_TYPE
        cog, ctx, _hunt, parent, round_one = self._setup(group_name=category_group)
        hidden = make_round(id=9, name="Parent", target_puzzle_id=1)
        hidden.type = MINIMETA_GROUP_TYPE
        view_cls, made = self._fake_view("group")
        await self._run(cog, ctx, parent, view_cls, target_group=hidden)
        destination = cog.service.create_puzzle.await_args.args[2]
        assert destination is round_one  # the category's group, or None
        assert destination is None or destination.type != MINIMETA_GROUP_TYPE
        assert "Parent**, or a puzzle in **Parent**" not in ctx.send.call_args_list[0].args[0]


class TestDeleteMiniSheetWarning:
    """!delete_mini: the mini is gone even when the parent's sheet could not be
    settled; that is a warning, not "deletion failed", and the parent's pin is
    still refreshed."""

    @pytest.mark.asyncio
    async def test_a_stale_parent_sheet_is_a_warning_after_the_delete_report(self):
        from bot.core.errors import SheetRefreshError
        parent = make_puzzle(id=1, name="Parent")
        mini = make_puzzle(id=10, name="Kid", mini_of=1, channel_id=424242)
        cog = _make_cog_with_info(parent, MagicMock())
        ctx = make_ctx()
        cog.get_puzzle = MagicMock(return_value=mini)
        cog._confirm_destructive = AsyncMock(return_value=True)
        cog.web_refresh_info = AsyncMock()
        cog.service.delete_mini = AsyncMock(
            side_effect=SheetRefreshError(stale_target_tab_ids=[1]))

        _serve(parent, mini)
        await Puzzles.delete_mini.callback(cog, ctx)

        cog.web_refresh_info.assert_awaited_once_with(ctx.guild, cog.get_hunt(ctx), parent)
        sent = [c.args[0] for c in ctx.send.call_args_list]
        assert sent[0] == ":white_check_mark: Deleted mini-puzzle **Kid**."
        assert sent[1].startswith(":warning:") and "[1]" in sent[1]
