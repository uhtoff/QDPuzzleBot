"""Tests for M8 minimeta cluster service methods."""
from unittest.mock import ANY, AsyncMock, MagicMock, patch
import pytest

from bot.core.errors import SheetRefreshError
from bot.store.puzzle_data import PuzzleData
from tests.conftest import make_hunt, make_puzzle, make_round


def _make_cog():
    from bot.cogs.puzzles import Puzzles
    bot = MagicMock()
    bot.get_cog.return_value = None
    return Puzzles(bot)


class TestPuzzleDataParentField:
    def test_there_is_no_parent_puzzle_id_field(self):
        """Stage 3a: the old record of a mini's parent is neither read nor
        written. commit writes every field in __dict__, so absent here means
        absent from the UPDATE."""
        assert "parent_puzzle_id" not in PuzzleData().__dict__

    def test_mini_of_defaults_none(self):
        p = PuzzleData()
        assert p.mini_of is None
        assert p.mini_group_id is None

    def test_make_puzzle_accepts_mini_of(self):
        p = make_puzzle(id=2, mini_of=1)
        assert p.mini_of == 1

    def test_import_dict_ignores_the_parent_puzzle_id_column(self):
        """The column stays in the table until 3b's migration: a row that still
        carries it loads, and the value goes nowhere."""
        row = {
            "id": 5, "name": "Mini", "hunt_id": 10,
            "parent_puzzle_id": 3,
            "channel_id": 999, "solved": False, "solution": None,
            "status": "", "priority": "",
            "puzzle_type": "Mini", "notes": None, "url": "", "google_page_id": "",
            "on_solved_sheet": False, "voice_channel_id": 0, "channel_mention": "",
            "channel_name": "", "start_time": None, "solve_time": None,
            "tag_edges": None,
        }
        p = PuzzleData.import_dict(row)
        assert p.id == 5 and p.name == "Mini"
        assert "parent_puzzle_id" not in p.__dict__
        assert p.mini_of is None    # only the subpuzzle tag says whose mini it is


class TestCogBeforeInvokeThread:
    """cog_before_invoke must route thread messages to the mini-puzzle row."""

    def _make_thread_ctx(self, channel_id):
        import discord
        thread = MagicMock(spec=discord.Thread)
        thread.id = channel_id
        ctx = MagicMock()
        ctx.channel = thread
        ctx.guild.id = 1
        ctx.message.id = 999
        return ctx

    @patch("bot.cogs.puzzles.GuildSettingsDb")
    @patch("bot.cogs.puzzles.PuzzleJsonDb")
    @patch("bot.cogs.puzzles.HuntJsonDb")
    @patch("bot.cogs.puzzles.TagGroupJsonDb")
    def test_thread_routes_to_mini_puzzle(self, RoundDb, HuntDb, PuzzleDb, GuildDb):
        from bot.cogs.puzzles import Puzzles
        import asyncio

        mini = make_puzzle(id=5, hunt_id=10, channel_id=777, mini_of=3, tags=[1])
        hunt = make_hunt(id=10)
        round_ = make_round(id=1)

        GuildDb.get.return_value = MagicMock()
        GuildDb.get_channel_type.return_value = None  # thread not in GuildSettings
        PuzzleDb.get_by_attr.return_value = mini
        HuntDb.get_by_attr.return_value = hunt
        # A mini is a feeder, not a group target: the target_puzzle_id lookup must
        # miss (so channel_type stays 'Puzzle'); the tag-membership lookup hits.
        def _round_lookup(**kwargs):
            return None if kwargs.get("target_puzzle_id") else round_
        RoundDb.get_by_attr.side_effect = _round_lookup

        bot = MagicMock()
        bot.get_cog.return_value = None
        cog = Puzzles(bot)

        ctx = self._make_thread_ctx(777)

        asyncio.run(cog.cog_before_invoke(ctx))

        env = cog.environment[999]
        assert env["channel_type"] == "Puzzle"
        assert env["puzzle"] is mini
        assert env["hunt"] is hunt

    @patch("bot.cogs.puzzles.GuildSettingsDb")
    @patch("bot.cogs.puzzles.PuzzleJsonDb")
    @patch("bot.cogs.puzzles.HuntJsonDb")
    @patch("bot.cogs.puzzles.TagGroupJsonDb")
    def test_unknown_thread_becomes_guild(self, RoundDb, HuntDb, PuzzleDb, GuildDb):
        from bot.cogs.puzzles import Puzzles
        import asyncio

        GuildDb.get.return_value = MagicMock()
        GuildDb.get_channel_type.return_value = None
        PuzzleDb.get_by_attr.return_value = None  # no mini found

        bot = MagicMock()
        bot.get_cog.return_value = None
        cog = Puzzles(bot)

        ctx = self._make_thread_ctx(888)
        asyncio.run(cog.cog_before_invoke(ctx))

        assert cog.environment[999]["channel_type"] == "Guild"


class TestGetMinis:
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    def test_returns_children(self, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(MagicMock())
        children = [make_puzzle(id=2), make_puzzle(id=3)]
        PuzzleDb.get_minis.return_value = children
        result = svc.get_minis(1)
        PuzzleDb.get_minis.assert_called_once_with(1)
        assert result == children

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    def test_empty(self, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(MagicMock())
        PuzzleDb.get_minis.return_value = []
        assert svc.get_minis(1) == []


class TestCreateMini:
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    def test_creates_puzzle_row_with_parent(self, RoundDb, PuzzleDb):
        """create_mini makes the mini a child of its parent (mini_of), leaves its
        puzzle_type empty for the solvers, and gives it no VISIBLE tag (it rolls up
        onto its parent through its hidden subpuzzle tag, not a round)."""
        import asyncio, discord
        from bot.core.puzzle_service import PuzzleService

        minimeta = make_puzzle(id=3, hunt_id=10, channel_id=555, tags=[1])
        hunt = make_hunt(id=10)
        round_ = make_round(id=1)
        RoundDb.get_by_attr.return_value = round_

        # Discord stubs
        guild = MagicMock()
        thread = MagicMock(spec=discord.Thread)
        thread.id = 9001
        thread.name = "tiny-puzzle"
        channel = MagicMock(spec=discord.TextChannel)

        async def fake_create_thread(**kwargs):
            return thread
        channel.create_thread = fake_create_thread
        guild.get_channel.return_value = channel

        # Sheet stub
        gsheet = MagicMock()
        async def fake_create_sheet(p, **kwargs):
            return None
        gsheet.create_puzzle_spreadsheet = fake_create_sheet
        gsheet.compute_insert_index = AsyncMock(return_value=0)
        bot = MagicMock()
        bot.get_cog.return_value = gsheet

        svc = PuzzleService(bot)
        mini = asyncio.run(
            svc.create_mini(guild, hunt, minimeta, "Tiny Puzzle")
        )

        assert mini.mini_of == 3
        assert mini.puzzle_type == ""
        assert mini.channel_id == 9001
        assert mini.tags == []   # minis are children, not round feeders
        PuzzleDb.commit.assert_called()

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    def test_posts_welcome_message_with_sheet_link(self, RoundDb, PuzzleDb):
        """create_mini posts a welcome message in the thread naming the minimeta
        and linking to the mini's Google sheet tab."""
        import asyncio, discord
        from unittest.mock import AsyncMock
        from bot.core.puzzle_service import PuzzleService

        minimeta = make_puzzle(id=3, name="Big Meta", hunt_id=10, channel_id=555, tags=[1])
        hunt = make_hunt(id=10)  # google_sheet_id == "SHEET1"
        RoundDb.get_by_attr.return_value = make_round(id=1)

        guild = MagicMock()
        thread = MagicMock(spec=discord.Thread)
        thread.id = 9003
        thread.name = "tiny-puzzle"
        thread.send = AsyncMock()
        channel = MagicMock(spec=discord.TextChannel)

        async def fake_create_thread(**kwargs):
            return thread
        channel.create_thread = fake_create_thread
        guild.get_channel.return_value = channel

        gsheet = MagicMock()
        async def fake_create_sheet(p, **kwargs):
            p.google_page_id = "PAGE7"
            return None
        gsheet.create_puzzle_spreadsheet = fake_create_sheet
        gsheet.compute_insert_index = AsyncMock(return_value=0)
        bot = MagicMock()
        bot.get_cog.return_value = gsheet

        svc = PuzzleService(bot)
        asyncio.run(svc.create_mini(guild, hunt, minimeta, "Tiny Puzzle"))

        thread.send.assert_awaited_once()
        msg = thread.send.call_args[0][0]
        assert "Tiny Puzzle" in msg      # mini name
        assert "Big Meta" in msg          # minimeta name
        assert "SHEET1" in msg            # spreadsheet id in the link
        assert "PAGE7" in msg             # mini's tab/page id in the link

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    def test_the_parents_puzzle_type_is_left_alone(self, RoundDb, PuzzleDb):
        """create_mini no longer writes 'Minimeta' over the parent's puzzle_type
        (stage 3a): the solvers' own label survives."""
        import asyncio, discord
        from bot.core.puzzle_service import PuzzleService

        minimeta = make_puzzle(id=3, hunt_id=10, channel_id=555, tags=[1], puzzle_type="Logic")
        hunt = make_hunt()
        RoundDb.get_by_attr.return_value = make_round(id=1)

        guild = MagicMock()
        thread = MagicMock(spec=discord.Thread)
        thread.id = 9002
        thread.name = "another-mini"
        channel = MagicMock(spec=discord.TextChannel)

        async def fake_create_thread(**kwargs):
            return thread
        channel.create_thread = fake_create_thread
        guild.get_channel.return_value = channel

        gsheet = MagicMock()
        async def fake_create_sheet(p, **kwargs):
            return None
        gsheet.create_puzzle_spreadsheet = fake_create_sheet
        gsheet.compute_insert_index = AsyncMock(return_value=0)
        bot = MagicMock()
        bot.get_cog.return_value = gsheet

        svc = PuzzleService(bot)
        asyncio.run(
            svc.create_mini(guild, hunt, minimeta, "Another Mini")
        )

        assert minimeta.puzzle_type == "Logic"


class TestSolveArchivesThread:
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    def test_mini_solve_archives_thread(self, RoundDb, PuzzleDb):
        """Solving a mini-puzzle archives its Discord thread."""
        import asyncio, discord
        from bot.core.puzzle_service import PuzzleService

        mini = make_puzzle(id=5, hunt_id=10, channel_id=9001, tags=[], mini_of=3)
        hunt = make_hunt()
        RoundDb.get_by_attr.return_value = None

        thread = MagicMock(spec=discord.Thread)
        async def fake_edit(**kw):
            return None
        thread.edit = fake_edit
        guild = MagicMock()
        guild.get_channel_or_thread.return_value = thread

        bot = MagicMock()
        bot.get_cog.return_value = None
        svc = PuzzleService(bot)

        asyncio.run(svc.solve(guild, hunt, mini, "ANSWER"))

        guild.get_channel_or_thread.assert_called_once_with(9001)

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    def test_regular_puzzle_solve_no_thread_archive(self, RoundDb, PuzzleDb):
        """Solving a regular puzzle does not attempt thread archive."""
        import asyncio
        from bot.core.puzzle_service import PuzzleService

        puzzle = make_puzzle(id=1, hunt_id=10, tags=[])
        hunt = make_hunt()
        RoundDb.get_by_attr.return_value = None

        guild = MagicMock()
        bot = MagicMock()
        bot.get_cog.return_value = None
        svc = PuzzleService(bot)

        asyncio.run(svc.solve(guild, hunt, puzzle, "ANSWER"))

        guild.get_channel_or_thread.assert_not_called()


class TestUnsolveService:
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    def test_unsolve_clears_fields(self, RoundDb, PuzzleDb):
        """unsolve resets solved/solution/solve_time."""
        import asyncio
        from bot.core.puzzle_service import PuzzleService

        puzzle = make_puzzle(id=1, hunt_id=10, solved=True, solution="ANS", tags=[])
        puzzle.solve_time = "sometime"
        hunt = make_hunt()
        RoundDb.get_by_attr.return_value = None

        bot = MagicMock()
        bot.get_cog.return_value = None
        svc = PuzzleService(bot)

        asyncio.run(svc.unsolve(None, hunt, puzzle))

        assert puzzle.solved is False
        assert puzzle.solution == ""
        assert puzzle.solve_time is None
        # Canonical lowercase since the status-vocabulary tranche: "Unsolved" was
        # not in STATUSES at all, and the column held both spellings.
        assert puzzle.status == "unsolved"
        PuzzleDb.commit.assert_called()

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    def test_mini_unsolve_unarchives_thread(self, RoundDb, PuzzleDb):
        """unsolve on a mini-puzzle unarchives its thread."""
        import asyncio, discord
        from bot.core.puzzle_service import PuzzleService

        mini = make_puzzle(id=5, solved=True, solution="X", tags=[], mini_of=3, channel_id=9001)
        mini.solve_time = "t"
        hunt = make_hunt()
        RoundDb.get_by_attr.return_value = None

        thread = MagicMock(spec=discord.Thread)
        async def fake_edit(**kw):
            return None
        thread.edit = fake_edit
        guild = MagicMock()
        guild.get_channel_or_thread.return_value = thread

        bot = MagicMock()
        bot.get_cog.return_value = None
        svc = PuzzleService(bot)

        asyncio.run(svc.unsolve(guild, hunt, mini))

        guild.get_channel_or_thread.assert_called_once_with(9001)

    @patch("bot.core.puzzle_service.SheetsJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    def test_commits_after_sheet_restore(self, RoundDb, PuzzleDb, SheetsDb):
        """The DB commit must happen AFTER restore_puzzle_from_solved_sheet mutates
        puzzle.on_solved_sheet/google_page_id, else those fields never persist (#4)."""
        import asyncio
        from bot.core.puzzle_service import PuzzleService
        from bot.store.puzzle_data import AdditionalSheetData

        puzzle = make_puzzle(id=1, hunt_id=10, solved=True, solution="ANS", tags=[])
        puzzle.additional_sheets = [AdditionalSheetData(google_page_id="extra-1")]
        hunt = make_hunt()
        RoundDb.get_by_attr.return_value = None
        PuzzleDb.get_all_from_hunt.return_value = []

        order = []
        gsheet_cog = MagicMock()
        gsheet_cog.compute_insert_index = AsyncMock(return_value=3)

        async def fake_restore(puzzle_data, restore_index=None):
            order.append("restore")

        gsheet_cog.restore_puzzle_from_solved_sheet = fake_restore
        PuzzleDb.commit.side_effect = lambda *a, **kw: order.append("commit_puzzle")
        SheetsDb.commit.side_effect = lambda *a, **kw: order.append("commit_sheet")

        bot = MagicMock()
        bot.get_cog.return_value = gsheet_cog
        svc = PuzzleService(bot)

        asyncio.run(svc.unsolve(None, hunt, puzzle))

        assert order == ["restore", "commit_puzzle", "commit_sheet"]


class TestSolveMiniByNumber:
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    def test_resolves_by_number_and_delegates(self, RoundDb, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService

        mini1 = make_puzzle(id=10, mini_of=3, tags=[])
        mini2 = make_puzzle(id=11, mini_of=3, tags=[])
        PuzzleDb.get_minis.return_value = [mini1, mini2]
        RoundDb.get_by_attr.return_value = None

        bot = MagicMock()
        bot.get_cog.return_value = None
        svc = PuzzleService(bot)

        assert svc.mini_by_number(3, 2).id == 11  # 1-indexed: number 2 → index 1
        PuzzleDb.get_minis.assert_called_once_with(3)

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    def test_raises_on_bad_number(self, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService

        PuzzleDb.get_minis.return_value = [make_puzzle(id=10, mini_of=3)]
        bot = MagicMock()
        bot.get_cog.return_value = None
        svc = PuzzleService(bot)

        with pytest.raises(ValueError, match="No mini #5"):
            svc.mini_by_number(3, 5)


class TestUnsolveMiniByNumber:
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    def test_resolves_and_delegates(self, RoundDb, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService

        mini = make_puzzle(id=10, mini_of=3, solved=True, solution="ANS", tags=[])
        PuzzleDb.get_minis.return_value = [mini]
        RoundDb.get_by_attr.return_value = None

        bot = MagicMock()
        bot.get_cog.return_value = None
        svc = PuzzleService(bot)

        assert svc.mini_by_number(3, 1).id == 10
        with pytest.raises(ValueError, match="No mini #0"):
            svc.mini_by_number(3, 0)


# TestWebDataMinisPayload lived here and asserted substrings of
# inspect.getsource(data.get_hunt_puzzles). Replaced by behavioural coverage in
# tests/test_hunt_puzzles_payload.py, which executes the function (M33).


class TestRefreshMiniMetaUsesStandardPath:
    @patch("bot.core.puzzle_service.EvidenceJsonDb")
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    @patch("bot.core.puzzle_service.RollupsJsonDb")
    @patch("bot.core.puzzle_service.rollup_lock")
    async def test_calls_render_contribution(self, lock_cm, RollupsDb, PuzzleDb, TagDb, EvDb):
        """refresh_parent_rollup must render through the standard group path
        (render_contribution on the hidden group the minis are tagged into)."""
        from unittest.mock import AsyncMock, MagicMock
        from bot.core.puzzle_service import PuzzleService
        from tests.conftest import make_round

        minimeta = make_puzzle(id=1, hunt_id=10)
        hunt = make_hunt(id=10)
        children = [make_puzzle(id=2, mini_of=1, mini_group_id=4)]
        hidden = make_round(id=4, target_puzzle_id=1, category_id=None)
        TagDb.get_by_attr.return_value = None
        TagDb.get_minimeta_group.return_value = hidden
        PuzzleDb.get_by_attr.return_value = minimeta
        PuzzleDb.get_subpuzzle_members.return_value = children
        PuzzleDb.get_all_from_tag_group.return_value = []
        EvDb.get_all.return_value = []
        RollupsDb.get_by_attr.return_value = None

        gsheet = MagicMock()
        gsheet.render_contribution = AsyncMock()
        gsheet.stamp_rollup_metadata = AsyncMock(return_value=(None, None))
        bot = MagicMock()
        bot.get_cog.return_value = gsheet

        # rollup_lock must be an async context manager
        from contextlib import asynccontextmanager
        @asynccontextmanager
        async def _noop(*a):
            yield
        lock_cm.side_effect = _noop

        svc = PuzzleService(bot)
        await svc.refresh_parent_rollup(hunt, minimeta)

        gsheet.render_contribution.assert_awaited_once_with(
            minimeta, 4, children, evidence=[], link_for=ANY)


def _delete_minis_service(minis):
    """A service whose minis are `minis`, with delete_puzzle, the demote and the
    group's render stubbed."""
    from bot.core.puzzle_service import PuzzleService
    svc = PuzzleService(MagicMock())
    svc.get_minis = MagicMock(return_value=minis)
    svc.delete_puzzle = AsyncMock()
    svc._demote_tab_if_promoted = AsyncMock()
    svc.refresh_target = AsyncMock()
    return svc


class TestDeleteMinis:
    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_deletes_every_mini_and_demotes_an_unpromoted_tab_once(self, PuzzleDb, TagDb):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        minis = [make_puzzle(id=i, mini_of=1) for i in (2, 3, 4)]
        svc = _delete_minis_service(minis)
        PuzzleDb.get_minis.return_value = []        # all gone after the loop
        TagDb.get_by_attr.return_value = None       # no visible group targets it
        hunt = make_hunt()

        deleted = await svc.delete_minis(None, hunt, parent)

        assert deleted == 3
        assert [c.args[2] for c in svc.delete_puzzle.await_args_list] == minis
        # The parent is settled once, after the loop, not once per mini.
        assert all(c.kwargs["refresh_parent"] is False
                   for c in svc.delete_puzzle.await_args_list)
        # ...and one shared clue_targets collector, so the tables the minis' clues
        # were on are redrawn once for the batch (see test_delete_puzzle_clue_targets).
        collectors = [c.kwargs["clue_targets"] for c in svc.delete_puzzle.await_args_list]
        assert all(x is collectors[0] for x in collectors)
        svc._demote_tab_if_promoted.assert_awaited_once_with(hunt, parent)
        svc.refresh_target.assert_not_awaited()

    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_a_promoted_parent_keeps_its_tab_and_its_group_is_rendered_once(
            self, PuzzleDb, TagDb):
        """The parent is the target of visible group G: its tab is G's table and
        stays promoted; G's roll-up is re-rendered once, whatever the mini count."""
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        minis = [make_puzzle(id=2, mini_of=1), make_puzzle(id=3, mini_of=1)]
        svc = _delete_minis_service(minis)
        PuzzleDb.get_minis.return_value = []
        group = MagicMock(id=6, target_puzzle_id=1)
        TagDb.get_by_attr.return_value = group
        hunt = make_hunt()

        assert await svc.delete_minis(None, hunt, parent) == 2

        svc._demote_tab_if_promoted.assert_not_awaited()
        svc.refresh_target.assert_awaited_once_with(hunt, group)

    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_a_puzzle_with_no_minis_is_refused_whatever_its_type(self, PuzzleDb, TagDb):
        """The type marker alone no longer qualifies (nothing reads it)."""
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        svc = _delete_minis_service([])

        with pytest.raises(RuntimeError, match="no_minis"):
            await svc.delete_minis(None, make_hunt(), parent)

        svc.delete_puzzle.assert_not_awaited()
        svc._demote_tab_if_promoted.assert_not_awaited()
        PuzzleDb.commit.assert_not_called()
        TagDb.commit.assert_not_called()
        assert parent.puzzle_type == "Minimeta"

    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_mini_delete_failure_is_isolated(self, PuzzleDb, TagDb):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        minis = [make_puzzle(id=i, mini_of=1) for i in (2, 3, 4)]
        svc = _delete_minis_service(minis)
        svc.delete_puzzle = AsyncMock(side_effect=[None, RuntimeError("boom"), None])
        PuzzleDb.get_minis.return_value = [minis[1]]   # the failed one is still there
        TagDb.get_by_attr.return_value = None

        deleted = await svc.delete_minis(None, make_hunt(), parent)

        assert svc.delete_puzzle.await_count == 3
        assert deleted == 2
        # One mini is left, so it is a table still: rendered, not demoted.
        svc._demote_tab_if_promoted.assert_not_awaited()

    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_a_stale_sheet_still_counts_the_mini_and_surfaces_once(self, PuzzleDb, TagDb):
        """delete_puzzle raises SheetRefreshError AFTER the mini's row and thread
        are gone: that mini was deleted. All three are attempted, the parent is
        settled, then one error carries the union of the failed groups and the
        true count."""
        from bot.core.errors import SheetRefreshError
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        minis = [make_puzzle(id=i, mini_of=1) for i in (2, 3, 4)]
        svc = _delete_minis_service(minis)
        svc.delete_puzzle = AsyncMock(side_effect=[
            None, SheetRefreshError(failed_group_ids=[5]),
            SheetRefreshError(failed_group_ids=[5, 6])])
        PuzzleDb.get_minis.return_value = []
        TagDb.get_by_attr.return_value = None

        with pytest.raises(SheetRefreshError) as caught:
            await svc.delete_minis(None, make_hunt(), parent)

        assert svc.delete_puzzle.await_count == 3
        assert caught.value.deleted == 3
        assert caught.value.failed_group_ids == [5, 6]
        # The parent was settled before the error went up.
        svc._demote_tab_if_promoted.assert_awaited_once()

    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_a_plain_failure_is_not_counted_and_raises_nothing(self, PuzzleDb, TagDb):
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        minis = [make_puzzle(id=i, mini_of=1) for i in (2, 3, 4)]
        svc = _delete_minis_service(minis)
        svc.delete_puzzle = AsyncMock(side_effect=[None, ValueError("boom"), None])
        PuzzleDb.get_minis.return_value = [minis[1]]
        TagDb.get_by_attr.return_value = None

        assert await svc.delete_minis(None, make_hunt(), parent) == 2

    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_deletes_no_rollup_row_itself(self, PuzzleDb, TagDb):
        """The rollup row is the hidden group's, removed by the rollups foreign key
        cascade when the last mini's delete drops the group (proved live in
        tests/test_parent_rollup_live_db.py). delete_minis deletes no row itself,
        or a promoted parent would lose its visible group's row."""
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(MagicMock())
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        mini = make_puzzle(id=2, mini_of=1)
        svc.get_minis = MagicMock(return_value=[mini])
        svc.delete_puzzle = AsyncMock()
        svc._gsheet_cog = MagicMock(return_value=None)
        PuzzleDb.get_minis.return_value = []
        TagDb.get_by_attr.return_value = None

        with patch("bot.core.puzzle_service.RollupsJsonDb") as RollupDb:
            await svc.delete_minis(None, make_hunt(), parent)

        svc.delete_puzzle.assert_awaited_once_with(
            None, ANY, mini, refresh_parent=False, clue_targets=ANY)
        RollupDb.delete.assert_not_called()

    @staticmethod
    def _gsheet_with_tables(tables):
        """A GoogleSheets stub whose sheet 99 holds `tables` (None = no key)."""
        gsheet = MagicMock()
        gsheet.get_spreadsheet_id.return_value = "SS"
        sheet = {"properties": {"sheetId": 99}}
        if tables is not None:
            sheet["tables"] = tables
        gsheet.sheet_list = AsyncMock(return_value={"sheets": [sheet]})
        gsheet.demote_tab_to_puzzle = AsyncMock()
        # A Table under another name is judged by the cog's real rule (is it
        # the bot's, renamed?), over a tab whose cells read back empty.
        from bot.cogs.puzzles_gsheet import GoogleSheets
        real = GoogleSheets.__new__(GoogleSheets)
        real._values_get = AsyncMock(return_value={})
        real.batch_update = AsyncMock()
        gsheet._find_own_table = real._find_own_table
        return gsheet

    async def _delete_one_mini(self, gsheet):
        """delete_minis on a parent with one mini and the given sheet; the real
        _demote_tab_if_promoted runs against *gsheet*."""
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(MagicMock())
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        parent.google_page_id = "99"
        svc.get_minis = MagicMock(return_value=[make_puzzle(id=2, mini_of=1)])
        svc.delete_puzzle = AsyncMock()
        svc._gsheet_cog = MagicMock(return_value=gsheet)
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as PuzzleDb, \
                patch("bot.core.puzzle_service.TagGroupJsonDb") as TagDb:
            PuzzleDb.get_minis.return_value = []
            TagDb.get_by_attr.return_value = None
            await svc.delete_minis(None, make_hunt(), parent)
        return parent

    async def test_demotes_tab_when_rollup_table_present(self):
        # OUR rollup table, named the way the roll-up render creates it.
        gsheet = self._gsheet_with_tables([{"tableId": "t", "name": "Contributions 99"}])
        parent = await self._delete_one_mini(gsheet)
        gsheet.demote_tab_to_puzzle.assert_awaited_once_with(parent)

    async def test_skips_demote_when_the_only_table_is_a_solver_s(self):
        """M16: "any native Table" is not "our rollup Table". A parent made but
        never rendered has no Table of ours; if a solver has added one of their
        own, demoting deletes columns A-D of an unpromoted tab — their data, no
        undo. Only the bot's own named table licenses the demote."""
        gsheet = self._gsheet_with_tables([{"tableId": "x", "name": "Table5"}])
        await self._delete_one_mini(gsheet)
        gsheet.demote_tab_to_puzzle.assert_not_awaited()

    async def test_skips_demote_when_no_table(self):
        gsheet = self._gsheet_with_tables(None)
        await self._delete_one_mini(gsheet)
        gsheet.demote_tab_to_puzzle.assert_not_awaited()


class TestDeleteMini:
    """delete_mini is the single-mini seam: delete_puzzle settles the parent's
    sheet (see TestMiniParentRefresh); delete_mini returns the parent."""

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_deletes_and_returns_the_parent(self, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService

        minimeta = make_puzzle(id=1, puzzle_type="Minimeta")
        mini = make_puzzle(id=2, mini_of=1, tags=[])
        PuzzleDb.get_by_attr.return_value = minimeta
        svc = PuzzleService(MagicMock())
        svc.delete_puzzle = AsyncMock()
        hunt = make_hunt(id=10)
        guild = MagicMock()

        returned = await svc.delete_mini(guild, hunt, mini)

        svc.delete_puzzle.assert_awaited_once_with(guild, hunt, mini)
        assert returned is minimeta

    async def test_rejects_a_non_mini(self):
        from bot.core.puzzle_service import PuzzleService

        svc = PuzzleService(MagicMock())
        svc.delete_puzzle = AsyncMock()

        with pytest.raises(ValueError, match="not a mini-puzzle"):
            await svc.delete_mini(None, make_hunt(), make_puzzle(id=2, mini_of=None))

        svc.delete_puzzle.assert_not_awaited()


def _survivor_unless_a_mini(parent_id):
    """get_minis for parent 1, which still has mini 9 after the deletes; a mini
    (any other id) has no minis of its own."""
    return [make_puzzle(id=9, mini_of=1)] if parent_id == 1 else []


class TestMiniParentRefresh:
    """Whatever deletes a mini -- delete_mini, !delete_puzzle in its thread, the
    web delete -- reaches the same parent refresh, once; delete_minis once in total."""

    def _service(self):
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(MagicMock())
        svc._gsheet_cog = MagicMock(return_value=None)
        svc.refresh_targets = AsyncMock(return_value=[])
        svc.refresh_parent_rollup = AsyncMock()
        svc._demote_tab_if_promoted = AsyncMock()
        return svc

    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_delete_puzzle_of_a_mini_rerenders_the_parent_once_after_the_row_goes(
            self, PuzzleDb, TagDb):
        parent = make_puzzle(id=1)
        mini = make_puzzle(id=2, mini_of=1, channel_id=0)
        PuzzleDb.get_by_attr.return_value = parent
        PuzzleDb.get_minis.side_effect = _survivor_unless_a_mini
        svc = self._service()
        calls = []
        PuzzleDb.delete.side_effect = lambda *a: calls.append("delete")
        svc.refresh_parent_rollup = AsyncMock(side_effect=lambda *a: calls.append("refresh"))
        hunt = make_hunt()

        await svc.delete_puzzle(None, hunt, mini)

        svc.refresh_parent_rollup.assert_awaited_once_with(hunt, parent)
        svc._demote_tab_if_promoted.assert_not_awaited()
        # Order matters: refreshing before the row is gone re-renders the doomed
        # mini straight back onto the parent's sheet.
        assert calls == ["delete", "refresh"]

    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_the_last_mini_puts_the_tab_back(self, PuzzleDb, TagDb):
        """The last mini of an unpromoted parent: its hidden group went with it, so
        there is no table to render; the tab is demoted (spec: the puzzle is an
        ordinary puzzle again). A promoted parent keeps its visible group's table,
        which is re-rendered."""
        parent = make_puzzle(id=1, puzzle_type="Minimeta")
        PuzzleDb.get_by_attr.return_value = parent
        PuzzleDb.get_minis.return_value = []
        TagDb.get_by_attr.return_value = None
        svc = self._service()
        hunt = make_hunt(id=10)

        await svc.delete_puzzle(None, hunt, make_puzzle(id=2, mini_of=1, channel_id=0))
        svc._demote_tab_if_promoted.assert_awaited_once_with(hunt, parent)
        svc.refresh_parent_rollup.assert_not_awaited()

        svc._demote_tab_if_promoted.reset_mock()
        TagDb.get_by_attr.return_value = MagicMock(id=6)   # a visible group targets it
        await svc.delete_puzzle(None, hunt, make_puzzle(id=2, mini_of=1, channel_id=0))
        svc._demote_tab_if_promoted.assert_not_awaited()
        svc.refresh_parent_rollup.assert_awaited_once_with(hunt, parent)

    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_delete_minis_of_three_renders_once_in_total(self, PuzzleDb, TagDb):
        parent = make_puzzle(id=1)
        minis = [make_puzzle(id=i, mini_of=1, channel_id=0) for i in (2, 3, 4)]
        PuzzleDb.get_by_attr.return_value = parent
        PuzzleDb.get_minis.side_effect = _survivor_unless_a_mini   # a survivor, so a render
        svc = self._service()
        svc.get_minis = MagicMock(return_value=minis)

        assert await svc.delete_minis(None, make_hunt(), parent) == 3

        assert PuzzleDb.delete.call_count == 3
        assert svc.refresh_parent_rollup.await_count == 1

    @patch("bot.core.puzzle_service.TagGroupJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_a_refresh_failure_still_deletes_and_is_raised_last(self, PuzzleDb, TagDb):
        parent = make_puzzle(id=1)
        PuzzleDb.get_by_attr.return_value = parent
        PuzzleDb.get_minis.side_effect = _survivor_unless_a_mini
        svc = self._service()
        svc.refresh_parent_rollup = AsyncMock(side_effect=RuntimeError("sheets down"))

        with pytest.raises(SheetRefreshError):
            await svc.delete_puzzle(None, make_hunt(), make_puzzle(id=2, mini_of=1, channel_id=0))

        PuzzleDb.delete.assert_called_once_with(2)


# --- files mode (Task 7): a mini is a tab in its minimeta's file -------------

def _files_mini_setup(minimeta_file="MMFILE"):
    import discord
    from bot.core.puzzle_service import PuzzleService
    minimeta = make_puzzle(id=3, hunt_id=10, channel_id=555, puzzle_type="Minimeta")
    minimeta.google_sheet_id = minimeta_file
    minimeta.google_page_id = 300
    hunt = make_hunt(id=10, google_sheet_id="REF", solved_sheet_id="",
                     sheet_mode="files", drive_folder_id="FOLDER")
    guild = MagicMock()
    thread = MagicMock(spec=discord.Thread)
    thread.id = 9001
    thread.name = "mini"
    channel = MagicMock()
    channel.create_thread = AsyncMock(return_value=thread)
    guild.get_channel.return_value = channel
    gsheet = MagicMock()
    gsheet.create_puzzle_spreadsheet = AsyncMock()
    gsheet.compute_insert_index = AsyncMock(return_value=0)
    gsheet.mini_insert_index = AsyncMock(return_value=4)
    bot = MagicMock()
    bot.get_cog.return_value = gsheet
    svc = PuzzleService(bot)
    svc.refresh_parent_rollup = AsyncMock()
    svc.refresh_header_links = AsyncMock()
    return svc, gsheet, guild, hunt, minimeta


@pytest.mark.asyncio
async def test_files_mini_goes_into_the_minimetas_file_at_the_mini_index():
    svc, gsheet, guild, hunt, minimeta = _files_mini_setup()
    siblings = [make_puzzle(id=7, mini_of=3)]
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as tgdb:
        tgdb.get_by_attr.return_value.expected_feeding_answers = None  # nothing hand-set
        pdb.get_minis.return_value = siblings
        mini = await svc.create_mini(guild, hunt, minimeta, "Tiny")

    assert mini.google_sheet_id == "MMFILE"
    gsheet.compute_insert_index.assert_not_awaited()
    gsheet.mini_insert_index.assert_awaited_once_with(minimeta, siblings)
    args, kwargs = gsheet.create_puzzle_spreadsheet.await_args
    assert args[0] is mini
    assert kwargs["index"] == 4
    assert kwargs["hunt"] is hunt


@pytest.mark.asyncio
async def test_files_mini_with_no_minimeta_file_is_refused_before_any_side_effect():
    svc, gsheet, guild, hunt, minimeta = _files_mini_setup(minimeta_file="")
    # Stage 2 (2026-12-24): a puzzle is a missing FILE when it has no sheet at all (no
    # file id and no tab); with a tab it is a tab of the hunt's spreadsheet, in any mode.
    minimeta.google_page_id = ""
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb"):
        with pytest.raises(RuntimeError, match="parent_sheet_missing"):
            await svc.create_mini(guild, hunt, minimeta, "Tiny")
    pdb.commit.assert_not_called()           # not even _mark_has_minis's commit
    gsheet.create_puzzle_spreadsheet.assert_not_awaited()
    gsheet.mini_insert_index.assert_not_awaited()
    guild.get_channel.assert_not_called()
    assert minimeta.puzzle_type == "Minimeta"


@pytest.mark.asyncio
async def test_tabs_mini_goes_beside_its_parent_and_has_no_file_id():
    # Was "keeps today's index" (compute_insert_index, after the last unsolved
    # puzzle's tab): a mini's tab is now made beside its parent's in a tabs hunt
    # too (user, 2026-12-20), by the rule a files hunt already used.
    svc, gsheet, guild, _hunt, minimeta = _files_mini_setup()
    hunt = make_hunt(id=10)
    minimeta.google_sheet_id = ""
    minimeta.google_page_id = "500"
    gsheet.compute_insert_index = AsyncMock(return_value=8)
    gsheet.mini_insert_index = AsyncMock(return_value=3)
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as tgdb:
        tgdb.get_by_attr.return_value.expected_feeding_answers = None  # nothing hand-set
        mini = await svc.create_mini(guild, hunt, minimeta, "Tiny")
    assert mini.google_sheet_id == ""
    gsheet.mini_insert_index.assert_awaited_once()
    assert gsheet.mini_insert_index.await_args.args[0] is minimeta
    gsheet.compute_insert_index.assert_not_awaited()
    assert gsheet.create_puzzle_spreadsheet.await_args.kwargs["index"] == 3


async def test_a_mini_of_a_tab_parent_in_a_files_mode_hunt_is_made_as_a_tab():
    """The mixed hunt (sheet engine stage 2): the hunt's mode gives NEW puzzles
    files, but this parent is a tab of the hunt's spreadsheet from before. Its
    mini goes beside it, as a tab; the sheet code must not be told to make (or
    demand) a file. The real cog refuses a mini with no file id when it is
    handed a files-mode hunt, so the hunt is withheld from that call."""
    from bot.cogs.puzzles_gsheet import GoogleSheets
    svc, gsheet, guild, hunt, minimeta = _files_mini_setup()      # hunt: mode "files"
    minimeta.google_sheet_id = ""
    minimeta.google_page_id = "500"
    gsheet.mini_insert_index = AsyncMock(return_value=3)
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as tgdb:
        tgdb.get_by_attr.return_value.expected_feeding_answers = None
        mini = await svc.create_mini(guild, hunt, minimeta, "Tiny")
    assert mini.google_sheet_id == ""
    call = gsheet.create_puzzle_spreadsheet.await_args
    assert call.kwargs["index"] == 3
    # What the service passed must not trip the real cog's refusal.
    real = GoogleSheets.__new__(GoogleSheets)
    real.add_new_puzzle_sheet = AsyncMock()
    real.update_puzzle_info = AsyncMock()
    await GoogleSheets.create_puzzle_spreadsheet(real, *call.args, **call.kwargs)
    real.add_new_puzzle_sheet.assert_awaited_once()


async def test_a_files_hunt_mini_is_still_handed_the_hunt():
    svc, gsheet, guild, hunt, minimeta = _files_mini_setup()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as tgdb:
        tgdb.get_by_attr.return_value.expected_feeding_answers = None
        await svc.create_mini(guild, hunt, minimeta, "Tiny")
    assert gsheet.create_puzzle_spreadsheet.await_args.kwargs["hunt"] is hunt


async def test_tabs_mini_of_a_parent_on_the_solved_spreadsheet_is_made_live_then_sent_after_it():
    svc, gsheet, guild, _hunt, minimeta = _files_mini_setup()
    hunt = make_hunt(id=10)
    minimeta.google_sheet_id = ""
    minimeta.google_page_id = "900"
    minimeta.on_solved_sheet = True
    gsheet.compute_insert_index = AsyncMock(return_value=8)
    gsheet.mini_insert_index = AsyncMock(return_value=3)
    svc.schedule_minis_side = MagicMock()
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as tgdb:
        tgdb.get_by_attr.return_value.expected_feeding_answers = None
        await svc.create_mini(guild, hunt, minimeta, "Tiny")
    gsheet.mini_insert_index.assert_not_awaited()     # that index is for the other spreadsheet
    assert gsheet.create_puzzle_spreadsheet.await_args.kwargs["index"] == 8
    svc.schedule_minis_side.assert_called_once_with(hunt, minimeta.id)
