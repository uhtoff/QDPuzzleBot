"""A category teardown never deletes a channel the database still gives to
something that is staying (review, 2026-12-31).

Two ways it used to. The bot's cache shows a channel in its old category for a
moment after it has moved, and the teardown deletes what the cache lists. And a
group folded into the category while the delete was busy with sheets arrived
after its channels had been looked for.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import category_layout
from bot.core.puzzle_service import PuzzleService
from tests.fake_guild import World

SOMEONE = 7
PLUM, OLIVE, FERN = 1, 2, 3
PLUM_CHAT, FERN_CHAT = 100, 300
LAG = 0.02


def _category(w, name):
    return next(c for c in w.guild.categories if c.name == name)


def _plum_target(w):
    return next(p for p in w.puzzles if p.id == PLUM * 10)


async def _delete_keeping(w):
    return await w.svc.delete_round(w.guild, w.hunt, w.plum, keep_puzzles=True)


async def _delete_fully(w):
    return await w.svc.delete_round(w.guild, w.hunt, w.plum, keep_puzzles=False)


async def _convert(w):
    return await w.svc.convert_to_puzzle(w.guild, w.hunt, _plum_target(w))


ACTIONS = [_delete_keeping, _delete_fully, _convert]


@pytest.fixture(params=["clean-up on", "clean-up off"])
def world(request):
    w = World()
    w.plum = w.group(PLUM, "Plum", posts=[SOMEONE])
    w.olive = w.group(OLIVE, "Olive")
    with w.patched():
        if request.param == "clean-up off":
            with patch.object(category_layout, "maybe_consolidate", return_value=None):
                yield w
        else:
            yield w


def _plum_categories(w):
    return [c.name for c in w.guild.categories if c.name.startswith("Plum")]


# ------------------------------------------------------------ the cache is behind

@pytest.mark.parametrize("count", [1, 2, 4])
@pytest.mark.parametrize("action", ACTIONS)
async def test_puzzles_just_moved_out_are_not_deleted(world, action, count):
    """Feeders of Plum that also feed Olive, and puzzles that are only Fern's."""
    w = world
    plum = _category(w, "Plum")
    shared = [w.puzzle(40 + i, f"Shared {i}", plum, {PLUM: "feeds", OLIVE: "feeds"})
              for i in range(count)]
    w.group(FERN, "Fern", home=plum, chat=False)
    ferns = [w.puzzle(50 + i, f"Frond {i}", plum, {FERN: "feeds"}) for i in range(count)]
    w.split(w.plum)
    w.guild.lag = LAG
    await action(w)
    await w.settle()

    alive = {c.id for c in w.guild.channels}
    assert [p.name for p in shared + ferns if p.channel_id not in alive] == []
    assert {w.category_of(p.channel_id) for p in shared} == {"Olive"}
    assert {w.category_of(p.channel_id) for p in ferns} == {"General"}
    assert _plum_categories(w) == []


@pytest.mark.parametrize("count", [1, 2, 4])
@pytest.mark.parametrize("action", ACTIONS)
async def test_chats_just_moved_out_are_not_deleted(world, action, count):
    w = world
    plum = _category(w, "Plum")
    folded = [w.group(FERN + i, f"Fern{i}", home=plum, posts=[SOMEONE]) for i in range(count)]
    w.split(w.plum)
    w.guild.lag = LAG
    # The cache is still behind when the wait for it gives up.
    with patch.object(PuzzleService, "_MOVE_WAIT_TRIES", 1):
        await action(w)
    await w.settle()

    for group in folded:
        chat = w.guild.get_channel((group.id) * 100)
        assert chat is not None, group.name
        assert group.chat_channel_id == chat.id
        assert w.category_of(chat.id) == "General"
    assert _plum_categories(w) == []


@pytest.mark.parametrize("action", ACTIONS)
async def test_what_should_go_still_goes(world, action):
    w = world
    damson = w.puzzle(11, "Damson", _category(w, "Plum"), {PLUM: "feeds"})
    stray = w.guild.channel("stray", _category(w, "Plum"))
    w.split(w.plum)
    w.guild.lag = LAG
    await action(w)
    await w.settle()

    assert w.guild.get_channel(PLUM_CHAT) is None
    assert w.guild.get_channel(stray.id) is None
    assert (w.guild.get_channel(damson.channel_id) is None) is (action is _delete_fully)
    assert _plum_categories(w) == []


# ------------------------------------------- a fold lands while the host is going

@pytest.mark.parametrize("lag", [0, LAG])
@pytest.mark.parametrize("feeders", [0, 1])
@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("action", ACTIONS)
async def test_a_chat_folded_in_during_the_delete_survives(world, action, split, feeders, lag):
    w = world
    fern = w.group(FERN, "Fern", posts=[SOMEONE])
    fronds = [w.puzzle(31, "Frond", _category(w, "Fern"), {FERN: "feeds"})][:feeders]
    if split:
        w.split(w.plum)
    folded = []

    async def fold():
        if not folded:
            folded.append(True)
            await w.svc.consolidate_to(w.guild, w.hunt, fern, w.plum, force=True)
            # From here the cache is still behind when a wait for it gives up.
            PuzzleService._MOVE_WAIT_TRIES = 1

    # The slow part: the sheets for a delete, moving the puzzles out for a convert.
    slow = "_relocate_kept_puzzle" if action is _convert else "_settle_clue_targets"
    real = getattr(w.svc, slow)

    async def slowly(*args, **kwargs):
        done = await real(*args, **kwargs)
        await fold()
        return done
    if action is _convert and not split:
        # Nothing is moved: the category stays when its group goes.
        slow, real = "_clear_target_status", w.svc._clear_target_status
    w.guild.lag = lag
    with patch.object(w.svc, slow, slowly), \
            patch.object(PuzzleService, "_MOVE_WAIT_TRIES", PuzzleService._MOVE_WAIT_TRIES):
        await action(w)
    await w.settle()

    assert folded
    assert w.guild.get_channel(FERN_CHAT) is not None
    assert fern.chat_channel_id == FERN_CHAT
    where = "Plum" if action is _convert and not split else "General"
    assert w.category_of(FERN_CHAT) == where
    for puzzle in [p for p in w.puzzles if p.id == FERN * 10] + fronds:
        assert w.guild.get_channel(puzzle.channel_id) is not None, puzzle.name
        assert w.category_of(puzzle.channel_id) == where, puzzle.name


# ----------------------------------------------------------- the teardown itself

def _split_world():
    w = World()
    w.plum = w.group(PLUM, "Plum")
    w.split(w.plum)
    return w


async def _tear_down(w, **kw):
    left = []
    await category_layout.delete_group_categories(w.guild, w.plum, w.group_rows, left=left, **kw)
    return left


async def test_a_category_that_really_holds_a_live_channel_is_left_standing():
    w = _split_world()
    stray = w.guild.channel("stray", _category(w, "Plum"))
    with w.patched():
        assert await _tear_down(w) == ["Plum"]
    assert w.guild.get_channel(_plum_target(w).channel_id) is not None
    assert w.guild.get_channel(stray.id) is None
    assert w.guild.get_channel(PLUM_CHAT) is None          # its own chat
    assert _plum_categories(w) == ["Plum"]
    assert w.group_rows.rows == []


async def test_a_channel_the_cache_does_not_show_yet_keeps_the_category():
    w = _split_world()
    w.group(FERN, "Fern", posts=[SOMEONE])
    w.guild.get_channel(_plum_target(w).channel_id).put_in(w.general.id)
    w.guild.get_channel(FERN_CHAT).really_in = _category(w, "Plum").id
    with w.patched():
        assert await _tear_down(w) == ["Plum"]
    assert w.category_of(FERN_CHAT) == "Plum"


async def test_channels_named_as_going_go_though_the_database_has_them():
    w = _split_world()
    channel_id = _plum_target(w).channel_id
    with w.patched():
        assert await _tear_down(w, going=frozenset({channel_id})) == []
    assert w.guild.get_channel(channel_id) is None
    assert _plum_categories(w) == []


async def test_when_the_database_cannot_be_read_nothing_is_deleted():
    w = _split_world()
    before = [c.id for c in w.guild.channels]
    w.group_db.get_chat_owners.side_effect = RuntimeError("database gone")
    with w.patched():
        assert sorted(await _tear_down(w)) == ["Plum", "Plum — solved"]
    assert [c.id for c in w.guild.channels] == before
    assert len(_plum_categories(w)) == 2


async def test_when_discord_cannot_list_the_channels_the_cache_decides():
    w = _split_world()
    w.guild.unlistable = True
    with w.patched():
        assert await _tear_down(w) == ["Plum"]
    assert w.guild.get_channel(_plum_target(w).channel_id) is not None


async def test_an_unsplit_category_is_left_standing_under_a_live_channel():
    w = World()
    w.plum = w.group(PLUM, "Plum")
    left = []
    with w.patched():
        await category_layout.delete_single_category(
            w.guild, w.plum, w.plum.category_id, left=left)
    assert left == ["Plum"]
    assert w.category_of(_plum_target(w).channel_id) == "Plum"


@pytest.mark.parametrize("split", [False, True])
async def test_whoever_deletes_a_group_is_told_of_a_category_left_standing(split):
    w = World()
    w.plum = w.group(PLUM, "Plum")
    w.guild.channel("stray", _category(w, "Plum"))
    if split:
        w.split(w.plum)
    w.group_db.get_chat_owners.side_effect = RuntimeError("database gone")
    with w.patched():
        assert "the category Plum" in await _delete_fully(w)


async def test_deleting_the_hunt_still_deletes_a_folded_groups_chat():
    """Every group of the hunt is going, so none of their chats is protected."""
    w = World()
    w.plum = w.group(PLUM, "Plum")
    w.group(FERN, "Fern", home=_category(w, "Plum"), posts=[SOMEONE])
    w.split(w.plum)
    with w.patched(), patch("bot.core.puzzle_service.media_gc"), \
            patch("bot.core.puzzle_service.voice.hunt_voice_categories", return_value=[]):
        assert await w.svc.delete_hunt(w.guild, w.hunt) == []
    assert w.guild.channels == []
    assert w.guild.categories == []


async def test_a_hunt_that_leaves_both_a_file_and_a_category_names_only_the_category():
    """A permission that can't be revoked on a surviving Drive file is logged; it
    is not a category."""
    w = World()
    w.plum = w.group(PLUM, "Plum")
    w.guild.channel("stray", _category(w, "Plum"))
    w.split(w.plum)
    w.group_db.get_chat_owners.side_effect = RuntimeError("database gone")
    w.hunt.drive_folder_id = "FOLDER"
    drive = MagicMock(delete_file=AsyncMock(side_effect=RuntimeError("Drive said no")))
    revoke = AsyncMock(return_value=["permission-1"])
    with w.patched(), patch("bot.core.puzzle_service.media_gc"), \
            patch("bot.core.puzzle_service.voice.hunt_voice_categories", return_value=[]), \
            patch("bot.core.puzzle_service.drive_sharing.revoke_file_shares", revoke), \
            patch.object(w.svc, "_gsheet_cog", return_value=drive):
        failed = await w.svc.delete_hunt(w.guild, w.hunt)
    revoke.assert_awaited_once()
    assert failed == ["the category Plum", "the category Plum — solved"]


async def test_a_groups_own_chat_is_known_by_the_group_not_a_stale_copy():
    """The chat was made after this copy of the group was read."""
    w = _split_world()
    w.guild.channels.remove(w.guild.get_channel(_plum_target(w).channel_id))
    stale = MagicMock(id=PLUM, category_id=w.plum.category_id, chat_channel_id=0)
    left = []
    with w.patched():
        await category_layout.delete_group_categories(w.guild, stale, w.group_rows, left=left)
    assert left == []
    assert w.guild.get_channel(PLUM_CHAT) is None


async def test_a_hunt_does_not_own_the_chat_of_the_group_with_its_number():
    w = World()
    w.hunt.id = FERN
    w.group(FERN, "Fern", home=w.general, posts=[SOMEONE])
    left = []
    with w.patched():
        await category_layout.delete_single_category(
            w.guild, w.hunt, w.general.id, left=left)
        assert category_layout._live_channel_ids(w.hunt, [FERN_CHAT], ()) == {FERN_CHAT}
    assert left == ["General"]
