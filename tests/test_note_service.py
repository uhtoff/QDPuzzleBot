"""Tests for PuzzleService.add_note / erase_note."""
from unittest.mock import patch

from tests.conftest import make_hunt, make_puzzle


class TestAddNote:
    """PuzzleService.add_note — appends formatted note and commits."""

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_appends_note_with_attribution(self, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(None)
        hunt = make_hunt()
        puzzle = make_puzzle(id=5, hunt_id=10)
        puzzle.notes = []

        await svc.add_note(hunt, puzzle, "This is a clue", "https://discord.com/msg/123")

        assert len(puzzle.notes) == 1
        assert "This is a clue" in puzzle.notes[0]
        assert "https://discord.com/msg/123" in puzzle.notes[0]
        PuzzleDb.commit.assert_called_once_with(puzzle)

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_appends_to_existing_notes(self, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(None)
        hunt = make_hunt()
        puzzle = make_puzzle(id=5, hunt_id=10)
        puzzle.notes = ["first note - https://discord.com/msg/1"]

        await svc.add_note(hunt, puzzle, "second note", "https://discord.com/msg/2")

        assert len(puzzle.notes) == 2
        assert "second note" in puzzle.notes[1]
        PuzzleDb.commit.assert_called_once_with(puzzle)

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_web_attribution_format(self, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(None)
        hunt = make_hunt()
        puzzle = make_puzzle(id=5, hunt_id=10)
        puzzle.notes = []

        await svc.add_note(hunt, puzzle, "web clue", "Alice (web)")

        assert "web clue" in puzzle.notes[0]
        assert "Alice (web)" in puzzle.notes[0]
        PuzzleDb.commit.assert_called_once_with(puzzle)


class TestEraseNote:
    """PuzzleService.erase_note — removes note by 1-based index and commits."""

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_removes_note_by_index(self, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(None)
        hunt = make_hunt()
        puzzle = make_puzzle(id=5, hunt_id=10)
        puzzle.notes = ["note A - url1", "note B - url2", "note C - url3"]

        result = await svc.erase_note(hunt, puzzle, 2)

        assert result is True
        assert puzzle.notes == ["note A - url1", "note C - url3"]
        PuzzleDb.commit.assert_called_once_with(puzzle)

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_removes_first_note(self, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(None)
        hunt = make_hunt()
        puzzle = make_puzzle(id=5, hunt_id=10)
        puzzle.notes = ["note A - url1", "note B - url2"]

        result = await svc.erase_note(hunt, puzzle, 1)

        assert result is True
        assert puzzle.notes == ["note B - url2"]
        PuzzleDb.commit.assert_called_once_with(puzzle)

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_bad_index_returns_false_no_commit(self, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(None)
        hunt = make_hunt()
        puzzle = make_puzzle(id=5, hunt_id=10)
        puzzle.notes = ["note A - url1"]

        result = await svc.erase_note(hunt, puzzle, 5)

        assert result is False
        assert puzzle.notes == ["note A - url1"]
        PuzzleDb.commit.assert_not_called()

    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_zero_index_returns_false(self, PuzzleDb):
        from bot.core.puzzle_service import PuzzleService
        svc = PuzzleService(None)
        hunt = make_hunt()
        puzzle = make_puzzle(id=5, hunt_id=10)
        puzzle.notes = ["note A - url1"]

        result = await svc.erase_note(hunt, puzzle, 0)

        assert result is False
        PuzzleDb.commit.assert_not_called()


class TestAnnounceNote:
    """PuzzleService.announce_note — a note added on the dashboard is posted in
    the puzzle's channel (user, 2026-12-12), best-effort."""

    def _svc(self, channel):
        from unittest.mock import MagicMock
        from bot.core.puzzle_service import PuzzleService
        bot = MagicMock()
        bot.get_channel.side_effect = lambda cid: channel if cid == 777 else None
        return PuzzleService(bot)

    async def test_posts_the_note_and_who_added_it_in_the_puzzles_channel(self):
        from unittest.mock import AsyncMock, MagicMock
        channel = MagicMock(); channel.send = AsyncMock()
        puzzle = make_puzzle(id=5, hunt_id=10, channel_id=777)

        await self._svc(channel).announce_note(puzzle, "try the first letters @everyone", "Alice")

        channel.send.assert_awaited_once()
        text = channel.send.await_args.args[0]
        assert text == "📝 **Alice** added a note: try the first letters @everyone"
        mentions = channel.send.await_args.kwargs["allowed_mentions"]
        assert not mentions.everyone and not mentions.users and not mentions.roles

    async def test_a_long_note_is_cut_to_fit_one_message(self):
        from unittest.mock import AsyncMock, MagicMock
        channel = MagicMock(); channel.send = AsyncMock()
        puzzle = make_puzzle(id=5, hunt_id=10, channel_id=777)

        await self._svc(channel).announce_note(puzzle, "x" * 3000, "Alice")

        text = channel.send.await_args.args[0]
        assert len(text) <= 2000 and text.endswith("…")

    async def test_no_channel_or_a_failed_send_is_swallowed(self):
        from unittest.mock import AsyncMock, MagicMock
        channel = MagicMock(); channel.send = AsyncMock(side_effect=RuntimeError("discord down"))
        await self._svc(channel).announce_note(make_puzzle(id=5, channel_id=777), "n", "Alice")
        await self._svc(channel).announce_note(make_puzzle(id=6, channel_id=0), "n", "Alice")
        channel.send.assert_awaited_once()
