"""In-memory sheet presence: distinct users per puzzle channel."""
import pytest

from bot.core import sheet_presence


@pytest.fixture(autouse=True)
def _reset():
    sheet_presence.reset()
    yield
    sheet_presence.reset()


def test_one_user_two_connections_same_puzzle_counts_once():
    sheet_presence.set_channels("a", 1, {10: 7})
    sheet_presence.set_channels("b", 1, {10: 7})
    assert sheet_presence.count(10) == 1
    sheet_presence.drop("a")
    assert sheet_presence.count(10) == 1
    sheet_presence.drop("b")
    assert sheet_presence.count(10) == 0


def test_two_users_count_two_and_change_lists():
    assert sheet_presence.set_channels("a", 1, {10: 7}) == [10]
    assert sheet_presence.set_channels("b", 2, {10: 7}) == [10]
    assert sheet_presence.count(10) == 2
    assert sheet_presence.set_channels("b", 2, {10: 7}) == []


def test_replacing_a_set_moves_the_user():
    sheet_presence.set_channels("a", 1, {10: 7})
    assert sorted(sheet_presence.set_channels("a", 1, {11: 7})) == [10, 11]
    assert sheet_presence.count(10) == 0
    assert sheet_presence.count(11) == 1


def test_same_user_second_connection_adds_no_change():
    sheet_presence.set_channels("a", 1, {10: 7})
    assert sheet_presence.set_channels("b", 1, {10: 7}) == []
    assert sheet_presence.count(10) == 1


def test_event_for_shape():
    sheet_presence.set_channels("a", 1, {10: 7})
    assert sheet_presence.event_for(10) == {
        "type": "presence", "guild_id": 7, "channel_id": "10", "presence_count": 1}
    sheet_presence.drop("a")
    assert sheet_presence.event_for(10)["presence_count"] == 0
    assert sheet_presence.event_for(999) is None


def test_users_and_claimed():
    sheet_presence.set_channels("a", 1, {10: 7})
    sheet_presence.set_channels("b", 2, {10: 7})
    assert sheet_presence.users(10) == {1, 2}
    assert sheet_presence.claimed("a") == {10}
    assert sheet_presence.claimed("zzz") == set()
