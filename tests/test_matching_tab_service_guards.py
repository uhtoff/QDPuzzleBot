"""Tests for meta-matching service layer + HuntData fields."""
from unittest.mock import MagicMock, patch

from tests.conftest import make_hunt


class TestHuntDataFields:
    def test_defaults(self):
        from bot.store.hunt_data import HuntData
        h = HuntData()
        assert h.unassigned_sheet_page_id is None
        assert h.unassigned_table_id is None
        assert h.evidence_table_id is None


class TestRefreshMatchingTabGuards:
    @patch("bot.core.puzzle_service.HuntJsonDb")
    @patch("bot.core.puzzle_service.PuzzleJsonDb")
    async def test_no_gsheet_cog_is_noop(self, PuzzleDb, HuntDb):
        from bot.core.puzzle_service import PuzzleService
        bot = MagicMock()
        bot.get_cog.return_value = None
        svc = PuzzleService(bot)
        await svc.refresh_matching_tab(make_hunt())   # must not raise
