"""!ipn: one alert line plus one of the silly IPN_LINES."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.utility import IPN_LINES, Utility


@pytest.mark.asyncio
async def test_ipn_sounds_the_alert_with_one_of_its_lines():
    cog = Utility.__new__(Utility)
    ctx = MagicMock()
    ctx.send = AsyncMock()
    with patch("bot.store.PuzzleJsonDb"):
        await Utility.ipn.callback(cog, ctx)
    text = ctx.send.await_args.args[0]
    head, line = text.split("\n")
    assert "IPN ALERT" in head
    assert line in IPN_LINES


# ---- 26 in a puzzle channel sounds the alert, once per channel ever (user, 2026-12-09) ----

from bot.cogs.utility import mentions_ipn  # noqa: E402


@pytest.mark.parametrize("text", [
    "26", "it's 26!", "row 26.", "#26", "(26)", "answer is 26, surely", "26?", "count: 26",
])
def test_26_on_its_own_counts(text):
    assert mentions_ipn(text)


@pytest.mark.parametrize("text", [
    "2026", "260", "126", "26th", "A26", "1.26", "26.5", "2,600", "26%",
    "see https://hunt.example/puzzle/26", "<#1234526789>", "<:emoji:2611>", "no number here",
])
def test_26_inside_something_else_does_not(text):
    assert not mentions_ipn(text)


def _message(text, *, bot=False, webhook=False, channel_id=555):
    m = MagicMock()
    m.content = text
    m.author.bot = bot
    m.webhook_id = 99 if webhook else None
    m.channel.id = channel_id
    m.reply = AsyncMock()
    return m


async def _say(*messages, claims=None):
    """Feed *messages* to the listener; the store claims a channel once, if it is a
    puzzle's (*claims*: the puzzle channel ids; default 555)."""
    puzzle_channels = {555} if claims is None else set(claims)
    claimed = set()

    def claim(channel_id):
        if channel_id not in puzzle_channels or channel_id in claimed:
            return False
        claimed.add(channel_id)
        return True

    cog = Utility.__new__(Utility)
    with patch("bot.store.PuzzleJsonDb") as pdb:
        pdb.claim_ipn_alert.side_effect = claim
        for m in messages:
            await cog.on_message(m)
        return pdb


@pytest.mark.asyncio
async def test_26_in_a_puzzle_channel_alerts_once_ever():
    first, second = _message("hmm, 26 letters"), _message("26 again")
    pdb = await _say(first, second)
    first.reply.assert_awaited_once()
    assert "IPN ALERT" in first.reply.await_args.args[0]
    assert first.reply.await_args.kwargs.get("mention_author") is False
    second.reply.assert_not_awaited()
    assert [c.args[0] for c in pdb.claim_ipn_alert.call_args_list] == [555, 555]


@pytest.mark.asyncio
async def test_each_puzzle_channel_gets_its_own_alert_and_other_channels_none():
    a, b, general = _message("26", channel_id=1), _message("26", channel_id=2), _message("26", channel_id=3)
    await _say(a, b, general, claims={1, 2})
    a.reply.assert_awaited_once()
    b.reply.assert_awaited_once()
    general.reply.assert_not_awaited()


@pytest.mark.asyncio
async def test_bots_commands_dms_and_messages_without_26_never_reach_the_store():
    dm = _message("26")
    dm.guild = None
    quiet = [_message("26", bot=True), _message("!solve 26"), dm, _message("2026 hunt")]
    pdb = await _say(*quiet)
    pdb.claim_ipn_alert.assert_not_called()
    for m in quiet:
        m.reply.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_dashboard_relay_counts():
    relayed = _message("26", bot=True, webhook=True)   # sent from the dashboard/extension
    await _say(relayed)
    relayed.reply.assert_awaited_once()


def test_claim_is_true_only_when_a_row_went_in():
    from bot.store.mysqldb import MySQLPuzzleJsonDb
    db = MySQLPuzzleJsonDb.__new__(MySQLPuzzleJsonDb)
    cursor = MagicMock()
    db.mydb = MagicMock()
    db.mydb.cursor.return_value = cursor
    cursor.rowcount = 1
    assert db.claim_ipn_alert("555") is True
    sql, params = cursor.execute.call_args.args
    assert "INSERT IGNORE INTO ipn_alerts" in sql and "FROM puzzles WHERE channel_id" in sql
    assert params == (555,)
    cursor.rowcount = 0
    assert db.claim_ipn_alert(555) is False


# ---- !ipn in a puzzle channel counts as its alert: a later 26 there stays quiet (user, 2026-12-09) ----

def _ctx(channel_id=555, *, guild=True):
    ctx = MagicMock()
    ctx.send = AsyncMock()
    ctx.channel.id = channel_id
    if not guild:
        ctx.guild = None
    return ctx


@pytest.mark.asyncio
async def test_ipn_by_hand_claims_the_channel_so_a_later_26_stays_quiet():
    cog = Utility.__new__(Utility)
    claimed = set()

    def claim(channel_id):
        if channel_id != 555 or channel_id in claimed:
            return False
        claimed.add(channel_id)
        return True

    later, elsewhere = _message("26 again"), _message("26", channel_id=556)
    with patch("bot.store.PuzzleJsonDb") as pdb:
        pdb.claim_ipn_alert.side_effect = claim
        first, second = _ctx(), _ctx()
        await Utility.ipn.callback(cog, first)
        await Utility.ipn.callback(cog, second)       # already claimed: still fires
        await cog.on_message(later)
        await cog.on_message(elsewhere)               # not a puzzle channel here
    first.send.assert_awaited_once()
    second.send.assert_awaited_once()
    later.reply.assert_not_awaited()
    elsewhere.reply.assert_not_awaited()
    assert [c.args[0] for c in pdb.claim_ipn_alert.call_args_list] == [555, 555, 555, 556]


@pytest.mark.asyncio
async def test_ipn_in_a_dm_fires_without_touching_the_store():
    cog = Utility.__new__(Utility)
    ctx = _ctx(guild=False)
    with patch("bot.store.PuzzleJsonDb") as pdb:
        await Utility.ipn.callback(cog, ctx)
    ctx.send.assert_awaited_once()
    pdb.claim_ipn_alert.assert_not_called()
