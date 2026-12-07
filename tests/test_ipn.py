"""!ipn: one alert line plus one of the silly IPN_LINES."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs.utility import IPN_LINES, Utility


@pytest.mark.asyncio
async def test_ipn_sounds_the_alert_with_one_of_its_lines():
    cog = Utility.__new__(Utility)
    ctx = MagicMock()
    ctx.send = AsyncMock()
    await Utility.ipn.callback(cog, ctx)
    text = ctx.send.await_args.args[0]
    head, line = text.split("\n")
    assert "IPN ALERT" in head
    assert line in IPN_LINES
