"""After a board change, the pins of the puzzles that now show something else."""
import asyncio
import contextlib
from unittest.mock import AsyncMock, MagicMock, patch

from bot.core.notifier import DiscordNotifier
from bot.core.priority_pins import PriorityPins
from tests.conftest import make_hunt, make_puzzle


@contextlib.contextmanager
def _pins(shown):
    """*shown*: {puzzle id: priority}, changed by the test as it goes."""
    looks = []

    def look(hunt_id):
        looks.append(hunt_id)
        return dict(shown)
    pins = PriorityPins(MagicMock(wait_until_ready=AsyncMock()), wait=0)
    with patch("bot.core.priority_pins._shown", look), \
         patch("bot.core.priority_pins.HuntJsonDb") as hdb, \
         patch("bot.core.priority_pins.PuzzleJsonDb") as pdb, \
         patch("bot.core.priority_pins.voice") as voice:
        hdb.get_all_active_with_guild.return_value = [(make_hunt(id=10), 1)]
        pdb.get_by_attr.side_effect = lambda id: make_puzzle(id=id)
        voice.refresh_pin = AsyncMock()
        pins.looks = looks
        pins.refreshed = lambda: [c.args[3].id for c in voice.refresh_pin.await_args_list]
        yield pins


async def _settle(pins):
    while pins._running:
        await asyncio.gather(*list(pins._running.values()))


async def test_only_the_puzzles_that_show_something_else():
    shown = {1: "medium", 2: "medium", 3: "high"}
    with _pins(shown) as pins:
        await pins.seed()
        shown.update({1: "high", 2: "high"})
        pins.board_changed(make_hunt(id=10))
        await _settle(pins)
        assert pins.refreshed() == [1, 2]
        pins.board_changed(make_hunt(id=10))        # nothing new
        await _settle(pins)
        assert pins.refreshed() == [1, 2]


async def test_a_new_a_solved_and_a_reopened_puzzle_already_have_a_right_pin():
    shown = {1: "medium", 2: "solved", 3: "low"}
    with _pins(shown) as pins:
        await pins.seed()
        shown.update({1: "solved", 2: "high", 3: "medium", 4: "high"})
        pins.board_changed(make_hunt(id=10))
        await _settle(pins)
        assert pins.refreshed() == [3]


async def test_a_burst_of_changes_is_looked_at_once():
    with _pins({1: "medium"}) as pins:
        for _ in range(5):
            pins.board_changed(make_hunt(id=10))
        await _settle(pins)
        assert pins.looks == [10]


async def test_a_change_during_a_look_gets_another():
    shown = {1: "medium"}
    with _pins(shown) as pins:
        await pins.seed()
        pins.looks.clear()
        refresh = pins._refresh

        async def and_again(hunt_id):
            await refresh(hunt_id)
            if len(pins.looks) == 1:
                shown[1] = "high"
                pins.board_changed(make_hunt(id=10))
        pins._refresh = and_again
        pins.board_changed(make_hunt(id=10))
        await _settle(pins)
        assert pins.looks == [10, 10] and pins.refreshed() == [1]


async def test_a_hunt_not_noted_at_start_up_is_only_noted():
    shown = {1: "medium"}
    with _pins(shown) as pins:
        pins.board_changed(make_hunt(id=11))
        await _settle(pins)
        assert pins.refreshed() == []
        shown[1] = "high"
        pins.board_changed(make_hunt(id=11))
        await _settle(pins)
        assert pins.refreshed() == [1]


async def test_a_failed_look_is_not_the_last():
    with _pins({1: "medium"}) as pins:
        await pins.seed()
        with patch("bot.core.priority_pins._shown", side_effect=RuntimeError("db")):
            pins.board_changed(make_hunt(id=10))
            await _settle(pins)
        assert pins._running == {}


async def test_the_hunts_are_noted_before_anything_can_change_them():
    """Extensions load before the dashboard opens and before Discord connects
    (bot.setup_hook); on_ready would be too late."""
    from bot.cogs.puzzles import Puzzles
    shown = {1: "medium"}
    with _pins(shown) as pins:
        cog = Puzzles.__new__(Puzzles)
        cog.priority_pins = pins
        await cog.cog_load()
        shown[1] = "high"
        pins.board_changed(make_hunt(id=10))
        await _settle(pins)
        assert pins.refreshed() == [1]


async def test_a_change_before_discord_is_connected_waits_for_it():
    shown, connected = {1: "medium"}, asyncio.Event()
    with _pins(shown) as pins:
        await pins.seed()
        pins.bot.wait_until_ready.side_effect = connected.wait
        shown[1] = "high"
        pins.board_changed(make_hunt(id=10))
        for _ in range(20):
            await asyncio.sleep(0)
        assert pins.looks == [10] and pins.refreshed() == []    # the note at start-up only
        connected.set()
        await _settle(pins)
        assert pins.refreshed() == [1]


async def test_a_failure_to_note_them_does_not_stop_the_bot():
    with _pins({}) as pins, \
         patch("bot.core.priority_pins.HuntJsonDb.get_all_active_with_guild", side_effect=RuntimeError("db")):
        await pins.seed()


async def test_the_notifier_passes_board_changes_on():
    pins, hunt = MagicMock(), make_hunt(id=10)
    await DiscordNotifier(MagicMock(), priority_pins=pins).board_changed(hunt, solved={"x": 1})
    pins.board_changed.assert_called_once_with(hunt)
    await DiscordNotifier(MagicMock()).board_changed(hunt)      # one with no pins to keep
