"""sheet_files is kept in step (sheet engine stage 1): the service syncs a hunt's
rows after anything that creates or removes one of its spreadsheets, and once
for every live hunt when the bot starts. The sync itself is
tests/test_sheet_files_store.py."""
from unittest.mock import MagicMock, patch

import pytest

from bot.core.errors import SheetRefreshError
from bot.core.puzzle_service import PuzzleService, syncs_sheet_files
from tests.conftest import make_hunt

SERVICE = "bot.core.puzzle_service"


class _Thing:
    def __init__(self, outcome=None):
        self.outcome = outcome

    @syncs_sheet_files()
    async def act(self, guild, hunt, extra=None):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return "done"


async def test_the_decorator_syncs_the_hunt_after_a_success():
    with patch(f"{SERVICE}.SheetFilesDb") as files:
        assert await _Thing().act(None, make_hunt(id=42)) == "done"
    files.sync_hunt.assert_called_once_with(42)


async def test_the_decorator_finds_the_hunt_passed_by_keyword():
    with patch(f"{SERVICE}.SheetFilesDb") as files:
        await _Thing().act(guild=None, hunt=make_hunt(id=43))
    files.sync_hunt.assert_called_once_with(43)


async def test_the_decorator_syncs_when_only_a_sheet_refresh_failed():
    """SheetRefreshError means the change WAS applied (as @pushes_board treats it)."""
    with patch(f"{SERVICE}.SheetFilesDb") as files:
        with pytest.raises(SheetRefreshError):
            await _Thing(SheetRefreshError(failed_group_ids=[1])).act(None, make_hunt(id=42))
    files.sync_hunt.assert_called_once_with(42)


async def test_the_decorator_does_not_sync_after_any_other_failure():
    with patch(f"{SERVICE}.SheetFilesDb") as files:
        with pytest.raises(RuntimeError):
            await _Thing(RuntimeError("refused")).act(None, make_hunt(id=42))
    files.sync_hunt.assert_not_called()


async def test_a_failed_sync_never_fails_the_action():
    with patch(f"{SERVICE}.SheetFilesDb") as files:
        files.sync_hunt.side_effect = RuntimeError("db down")
        assert await _Thing().act(None, make_hunt(id=42)) == "done"


async def test_a_missing_hunt_is_not_synced():
    with patch(f"{SERVICE}.SheetFilesDb") as files:
        assert await _Thing().act(None, None) == "done"
    files.sync_hunt.assert_not_called()


@pytest.mark.parametrize("method", ["create_puzzle", "delete_puzzle", "set_sheet_mode",
                                    "reconcile", "create_hunt_solved_sheet",
                                    # these delete a puzzle's own file without delete_puzzle:
                                    "delete_round", "convert_to_type"])
def test_everything_that_makes_or_removes_a_spreadsheet_syncs(method):
    assert getattr(getattr(PuzzleService, method), "__syncs_sheet_files__", False) is True


def test_an_unrelated_method_is_not_marked():
    assert not getattr(PuzzleService.solve, "__syncs_sheet_files__", False)


def _service():
    svc = PuzzleService(MagicMock())
    return svc


async def test_sync_all_syncs_every_live_hunt_and_keeps_going_past_a_failure():
    with patch(f"{SERVICE}.SheetFilesDb") as files:
        files.live_hunt_ids.return_value = [1, 2, 3]
        files.sync_hunt.side_effect = [(1, 0), RuntimeError("boom"), (0, 0)]

        assert await _service().sync_all_sheet_files() == 2

    assert [c.args for c in files.sync_hunt.call_args_list] == [(1,), (2,), (3,)]


async def test_sync_all_never_raises():
    with patch(f"{SERVICE}.SheetFilesDb") as files:
        files.live_hunt_ids.side_effect = RuntimeError("db down")
        assert await _service().sync_all_sheet_files() == 0


async def test_create_hunt_syncs_the_hunt_it_made():
    """create_hunt has no `hunt` argument to bind the decorator to: it syncs the
    hunt it made, after the row is committed (so the row has its id)."""
    from unittest.mock import AsyncMock

    guild = MagicMock()
    guild.id = 999
    guild.categories, guild.roles = [], []
    made = MagicMock()
    made.id = 111
    guild.create_category = AsyncMock(return_value=made)
    guild.create_text_channel = AsyncMock(return_value=made)
    bot = MagicMock()
    bot.get_cog.return_value = None
    seen = []
    with patch(f"{SERVICE}.HuntJsonDb") as hdb, patch(f"{SERVICE}.SheetFilesDb") as files:
        hdb.check_duplicates.return_value = False
        hdb.generate_uid.return_value = "abc123"
        hdb.commit.side_effect = lambda h: setattr(h, "id", 55)
        files.sync_hunt.side_effect = lambda hunt_id: seen.append((hunt_id, hdb.commit.call_count))
        await PuzzleService(bot).create_hunt(guild, name="H", url="https://h/", start_timestamp=0)

    assert seen == [(55, 1)]


def test_the_decorator_refuses_a_method_with_no_hunt_to_sync():
    """Otherwise it would never sync, silently, and the marker would still be set."""
    with pytest.raises(TypeError, match="hunt"):
        @syncs_sheet_files()
        async def no_hunt(self, guild, puzzle):
            return None


async def test_sync_all_logs_what_it_changed(caplog):
    import logging
    with patch(f"{SERVICE}.SheetFilesDb") as files:
        files.live_hunt_ids.return_value = [1, 2]
        files.sync_hunt.side_effect = [(2, 0), (0, 1)]
        with caplog.at_level(logging.INFO, logger="bot.core.puzzle_service"):
            await _service().sync_all_sheet_files()
    assert any("added 2" in r.getMessage() and "removed 1" in r.getMessage()
               for r in caplog.records)


async def test_sync_all_is_quiet_when_nothing_was_out_of_step(caplog):
    import logging
    with patch(f"{SERVICE}.SheetFilesDb") as files:
        files.live_hunt_ids.return_value = [1]
        files.sync_hunt.side_effect = [(0, 0)]
        with caplog.at_level(logging.INFO, logger="bot.core.puzzle_service"):
            await _service().sync_all_sheet_files()
    assert not [r for r in caplog.records if "sheet_files" in r.getMessage()]
