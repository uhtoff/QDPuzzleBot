"""`!update_settings voice_per_puzzle …` must actually store the flag.

The voice columns are written only by narrow setters (the generic commit skips
them so stale objects can't clear them), so the command's generic path used to
reply "Updated" while saving nothing (user report, 2026-11-08)."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.puzzles import Puzzles
from bot.store import HuntData
from tests.conftest import make_cog, make_ctx


@pytest.fixture
def env():
    cog = make_cog()
    hunt = HuntData(name="H", id=10)
    hunt.voice_per_puzzle = 0  # reads back from MySQL as int
    cog.get_settings = lambda ctx: hunt
    cog.save_settings = MagicMock()
    cog.service.notifier.board_changed = AsyncMock()
    ctx = make_ctx()
    ctx.send = AsyncMock()
    ctx.invoked_with = "update_settings"
    with patch("bot.cogs.puzzles.HuntJsonDb") as hdb:
        yield MagicMock(cog=cog, ctx=ctx, hunt=hunt, hdb=hdb)


@pytest.mark.parametrize("raw,expected", [("on", True), ("true", True), ("1", True),
                                          ("off", False), ("0", False)])
async def test_update_settings_stores_voice_per_puzzle_through_its_setter(env, raw, expected):
    await Puzzles.update_settings.callback(env.cog, env.ctx, "voice_per_puzzle", raw)
    env.hdb.set_voice_per_puzzle.assert_called_once_with(10, expected)
    assert env.hunt.voice_per_puzzle is expected
    env.cog.save_settings.assert_not_called()
    assert env.ctx.send.await_args.args[0].startswith(
        f":white_check_mark: Updated `voice_per_puzzle={expected}`")


async def test_update_settings_rejects_a_non_boolean_voice_value(env):
    await Puzzles.update_settings.callback(env.cog, env.ctx, "voice_per_puzzle", "maybe")
    env.hdb.set_voice_per_puzzle.assert_not_called()
    assert env.ctx.send.await_args.args[0].startswith(":x:")


async def test_update_settings_refuses_voice_channel_id(env):
    await Puzzles.update_settings.callback(env.cog, env.ctx, "voice_channel_id", "123")
    env.hdb.set_voice_channel.assert_not_called()
    env.cog.save_settings.assert_not_called()
    assert "`!voice`" in env.ctx.send.await_args.args[0]


def test_every_field_the_generic_commit_skips_is_refused_with_a_pointer():
    """Guard against the next narrow-only column: each store's SPECIAL_ATTR must be
    listed, except voice_per_puzzle, header_style and shared_unassigned_sheet, which
    update_settings stores itself (each by its own narrow setter)."""
    from bot.cogs.puzzles import _UNSTORED_SETTING_KEYS
    from bot.store import HuntJsonDb, PuzzleData, PuzzleJsonDb, TagGroupData, TagGroupJsonDb
    assert set(PuzzleJsonDb.SPECIAL_ATTR) <= set(_UNSTORED_SETTING_KEYS[PuzzleData])
    assert set(HuntJsonDb.SPECIAL_ATTR) - {"voice_per_puzzle", "header_style",
                                           "shared_unassigned_sheet"} \
        <= set(_UNSTORED_SETTING_KEYS[HuntData])
    assert set(TagGroupJsonDb.SPECIAL_ATTR) <= set(_UNSTORED_SETTING_KEYS[TagGroupData])


async def test_update_puzzle_settings_refuses_is_target():
    from bot.store import PuzzleData
    cog = make_cog()
    puzzle = PuzzleData(name="P", id=3)
    cog.get_puzzle = lambda ctx: puzzle
    ctx = make_ctx()
    ctx.send = AsyncMock()
    ctx.invoked_with = "update_puzzle_settings"
    with patch("bot.cogs.puzzles.PuzzleJsonDb") as pdb:
        await Puzzles.update_settings.callback(cog, ctx, "is_target", "true")
    pdb.commit.assert_not_called()
    assert puzzle.is_target is False
    assert "`!convert_to_meta`" in ctx.send.await_args.args[0]


@pytest.mark.parametrize("key,pointer", [
    ("solution", "`!solve` / `!partial` / `!add_answer` / `!unsolve`"),
    ("solved", "`!solve` / `!partial` / `!add_answer` / `!unsolve`"),
    ("expected_answers", "`!answers N`"),
    ("expected_answers_confirmed", "`!answers N`"),
])
async def test_update_settings_refuses_answer_fields(key, pointer):
    from bot.store import PuzzleData
    cog = make_cog()
    puzzle = PuzzleData(name="P", id=3)
    cog.get_puzzle = lambda ctx: puzzle
    cog.get_channel_type = lambda ctx: "Puzzle"
    ctx = make_ctx()
    ctx.send = AsyncMock()
    ctx.invoked_with = "update_puzzle_settings"
    with patch("bot.cogs.puzzles.PuzzleJsonDb") as pdb:
        await Puzzles.update_settings.callback(cog, ctx, key, "1")
    pdb.commit.assert_not_called()
    assert ctx.send.await_args.args[0].startswith(f":x: `{key}` can't be set")
    assert pointer in ctx.send.await_args.args[0]


# --- shared_unassigned_sheet: a narrow-setter column too (migration 091) --------

@pytest.mark.parametrize("raw,expected", [("off", False), ("false", False), ("on", True)])
async def test_update_settings_stores_shared_unassigned_sheet_through_its_setter(
        env, raw, expected):
    env.hunt.sheet_mode = "groups"
    env.hunt.shared_unassigned_sheet = not expected
    await Puzzles.update_settings.callback(env.cog, env.ctx, "shared_unassigned_sheet", raw)
    env.hdb.set_shared_unassigned_sheet.assert_called_once_with(10, expected)
    assert env.hunt.shared_unassigned_sheet is expected
    env.cog.save_settings.assert_not_called()
    said = env.ctx.send.await_args.args[0]
    assert said.startswith(f":white_check_mark: Updated `shared_unassigned_sheet={expected}`")
    assert "stay where they are" in said and "only applies" not in said


async def test_update_settings_says_when_the_setting_does_not_apply_to_this_hunt(env):
    env.hunt.sheet_mode = "files"
    await Puzzles.update_settings.callback(env.cog, env.ctx, "shared_unassigned_sheet", "off")
    assert "only applies while the sheet mode is `groups`" in env.ctx.send.await_args.args[0]


async def test_update_settings_rejects_a_non_boolean_shared_value(env):
    await Puzzles.update_settings.callback(env.cog, env.ctx, "shared_unassigned_sheet", "maybe")
    env.hdb.set_shared_unassigned_sheet.assert_not_called()
    assert env.ctx.send.await_args.args[0].startswith(":x:")
