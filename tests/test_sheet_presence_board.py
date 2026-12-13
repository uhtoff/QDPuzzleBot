"""The hunt board payload carries each puzzle's live sheet-presence count."""
from unittest.mock import patch

import pytest

from bot.web import data
from tests.test_hunt_puzzles_payload import _Dispatcher, _row


@pytest.mark.asyncio
async def test_board_puzzles_carry_presence_count():
    fake = _Dispatcher(main=[_row(id=1, channel_id=500),
                             _row(id=2, name="Beta", channel_id=None)])
    with patch.object(data, "fetch_all", fake), \
         patch("bot.web.data.sheet_presence.count", side_effect=lambda cid: {500: 2}.get(cid, 0)):
        out = await data.get_hunt_puzzles(
            {"id": 10, "google_sheet_id": "", "solved_sheet_id": ""}, "123")
    by_id = {p["id"]: p for p in out}
    assert by_id[1]["presence_count"] == 2
    assert by_id[2]["presence_count"] == 0
