import datetime

from bot.core.activity_sparkline import (
    DEFAULT_FULL_CHAT,
    MIN_SCALE_SAMPLES,
    hunt_full_chat,
    squash,
)

D = datetime.datetime
M = datetime.timedelta(minutes=1)
START = D(2026, 11, 1, 12, 0)


def test_three_minute_old_puzzle_gets_one_bar():
    out = squash([(START, 2, False)], START, START + 3 * M)
    assert out["bars"] == [{"chat": 2, "peak": 2, "edited": False}]
    assert out["bar_minutes"] == 3
    assert out["last_sheet_edit_at"] is None


def test_twenty_minute_puzzle_gets_one_bar_per_slot():
    slots = [(START, 1, False), (START + 15 * M, 4, False)]
    out = squash(slots, START, START + 20 * M)
    assert [b["chat"] for b in out["bars"]] == [1, 0, 0, 4]


def test_thirty_hour_puzzle_gets_36_bars_and_conserves_counts():
    now = START + 30 * 60 * M
    slots = [(START, 3, False), (START + 600 * M, 5, False),
             (START + 1200 * M, 7, True), (now - 5 * M, 11, False)]
    out = squash(slots, START, now)
    bars = out["bars"]
    assert len(bars) == 36
    assert sum(b["chat"] for b in bars) == 26
    assert bars[0]["chat"] == 3
    assert bars[35]["chat"] == 11
    assert out["bar_minutes"] == 50


def test_shape_given_up():
    slots = [(START + i * 5 * M, 4, False) for i in range(12)]  # first hour only
    out = squash(slots, START, START + 6 * 60 * M)
    chats = [b["chat"] for b in out["bars"]]
    assert len(chats) == 36
    assert all(c > 0 for c in chats[:6])
    assert all(c == 0 for c in chats[6:])


def test_edited_flag_and_last_edit():
    early, late = START + 10 * M, START + 100 * M
    slots = [(early, 0, True), (START + 50 * M, 2, False), (late, 1, True)]
    out = squash(slots, START, START + 180 * M)
    edited = [i for i, b in enumerate(out["bars"]) if b["edited"]]
    assert edited == [2, 20]
    assert out["last_sheet_edit_at"] == late


def test_slot_before_start_clamps_to_first_bar():
    out = squash([(START, 2, False)], START + 2 * M, START + 60 * M)
    assert out["bars"][0]["chat"] == 2
    assert sum(b["chat"] for b in out["bars"]) == 2


# --- busiest five minutes per bar, on the hunt's own scale ---------------------

def test_bar_peak_is_its_busiest_slot_not_its_total():
    # 30 hours: one bar is 50 minutes, so these three slots share bar 0.
    slots = [(START, 2, False), (START + 10 * M, 9, False), (START + 20 * M, 3, False)]
    out = squash(slots, START, START + 30 * 60 * M)
    assert out["bars"][0]["chat"] == 14
    assert out["bars"][0]["peak"] == 9
    assert out["bars"][1]["peak"] == 0


def test_hunt_scale_is_the_busiest_tenth_of_its_chat_slots():
    # 100 slots with chat: 1..100 messages. Nearest rank: the 90th value.
    assert hunt_full_chat(list(range(1, 101))) == 90
    # Order does not matter.
    assert hunt_full_chat(list(range(100, 0, -1))) == 90


def test_hunt_scale_ignores_slots_without_chat():
    counts = [0] * 500 + [4] * 40
    assert hunt_full_chat(counts) == 4


def test_quiet_hunt_scales_below_the_early_default():
    assert hunt_full_chat([1] * 20 + [3] * 20) == 3


def test_too_little_chat_uses_the_early_default():
    assert hunt_full_chat([40] * (MIN_SCALE_SAMPLES - 1)) == DEFAULT_FULL_CHAT
    assert hunt_full_chat([]) == DEFAULT_FULL_CHAT


def test_scale_never_drops_below_two():
    assert hunt_full_chat([1] * 100) == 2
