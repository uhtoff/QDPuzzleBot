from unittest.mock import AsyncMock, MagicMock

from bot.cogs.puzzles import Puzzles
from bot.store.tag_group_data import TagGroupData


def _cog_and_ctx(tag_group, hunt, puzzle=None):
    cog = MagicMock()  # not spec=Puzzles: `service` is an instance attr, not on the class
    cog.get_hunt = MagicMock(return_value=hunt)
    cog.get_tag_group = MagicMock(return_value=tag_group)
    cog.get_puzzle = MagicMock(return_value=puzzle)
    cog.service = MagicMock()
    ctx = MagicMock()
    ctx.guild = MagicMock()
    ctx.send = AsyncMock()
    return cog, ctx


async def test_extract_command_calls_service_and_acks():
    meta = TagGroupData(name="spooky-meta")
    meta.id = 10
    meta.target_puzzle_id = 1
    target = MagicMock(); target.id = 1  # standing in the meta's own target channel
    hunt = MagicMock()
    cog, ctx = _cog_and_ctx(meta, hunt, puzzle=target)
    new_cat = MagicMock(); new_cat.name = "spooky-meta"
    cog.service.extract_target_to_category = AsyncMock(return_value=new_cat)

    await Puzzles.extract_target_to_category.callback(cog, ctx)

    cog.service.extract_target_to_category.assert_awaited_once_with(
        ctx.guild, hunt, meta, warnings=[])
    ctx.send.assert_awaited()
    assert "spooky-meta" in ctx.send.await_args.args[0]


async def test_extract_says_when_the_chat_was_not_finished():
    meta = TagGroupData(name="spooky-meta"); meta.id = 10; meta.target_puzzle_id = 1
    target = MagicMock(); target.id = 1
    cog, ctx = _cog_and_ctx(meta, MagicMock(), puzzle=target)

    async def extract(*_args, warnings):
        warnings.append("no chat yet")
        return MagicMock()
    cog.service.extract_target_to_category = extract
    await Puzzles.extract_target_to_category.callback(cog, ctx)
    assert ":warning: no chat yet" in [c.args[0] for c in ctx.send.await_args_list]


async def test_extract_command_refuses_outside_a_meta():
    hunt = MagicMock()
    cog, ctx = _cog_and_ctx(None, hunt)  # no tag_group in context
    cog.service.extract_target_to_category = AsyncMock()

    await Puzzles.extract_target_to_category.callback(cog, ctx)

    cog.service.extract_target_to_category.assert_not_awaited()
    ctx.send.assert_awaited()


async def test_extract_command_maps_runtime_error():
    meta = TagGroupData(name="m"); meta.id = 10; meta.target_puzzle_id = 1
    target = MagicMock(); target.id = 1
    hunt = MagicMock()
    cog, ctx = _cog_and_ctx(meta, hunt, puzzle=target)
    cog.service.extract_target_to_category = AsyncMock(
        side_effect=RuntimeError("no_category_space"))

    await Puzzles.extract_target_to_category.callback(cog, ctx)

    ctx.send.assert_awaited()
    assert "category" in ctx.send.await_args.args[0].lower()


async def test_extract_command_refuses_in_feeder_channel():
    # Resolved group is the host round (has a target), but we're standing in a
    # feeder whose id != the round's target — must refuse, not extract the round.
    meta = TagGroupData(name="round"); meta.id = 10; meta.target_puzzle_id = 1
    feeder = MagicMock(); feeder.id = 2
    hunt = MagicMock()
    cog, ctx = _cog_and_ctx(meta, hunt, puzzle=feeder)
    cog.service.extract_target_to_category = AsyncMock()

    await Puzzles.extract_target_to_category.callback(cog, ctx)

    cog.service.extract_target_to_category.assert_not_awaited()
    ctx.send.assert_awaited()


# --- a file of its own too (13 December rule 1's offer) ------------------------

def _extracted(sharing, confirm=True):
    meta = TagGroupData(name="Big Top")
    meta.id = 10
    meta.target_puzzle_id = 1
    target = MagicMock(); target.id = 1
    hunt = MagicMock()
    cog, ctx = _cog_and_ctx(meta, hunt, puzzle=target)
    new_cat = MagicMock(); new_cat.name = "Big Top"
    cog.service.extract_target_to_category = AsyncMock(return_value=new_cat)
    others = []
    for name in sharing:
        g = TagGroupData(name=name)
        others.append(g)
    cog.service.groups_sharing_file = MagicMock(return_value=others)
    cog._confirm_destructive = AsyncMock(return_value=confirm)
    return cog, ctx, hunt, meta


async def test_extract_offers_a_file_of_its_own_when_the_sheet_is_in_a_shared_file():
    from unittest.mock import patch

    from bot.cogs import puzzles as cog_module
    cog, ctx, hunt, meta = _extracted(["Plum"])
    moved = AsyncMock(return_value={"ok": True, "url": "NEWURL", "moved": [1]})
    with patch.object(cog_module.sheet_ops, "group_own_file", moved):
        await Puzzles.extract_target_to_category.callback(cog, ctx)

    asked = cog._confirm_destructive.await_args
    assert "shares with Plum" in asked.args[1] and "its link changes" in asked.args[1]
    moved.assert_awaited_once_with(cog.service, hunt, 10)
    assert "NEWURL" in ctx.send.await_args.args[0]


async def test_declining_the_offer_moves_nothing():
    from unittest.mock import patch

    from bot.cogs import puzzles as cog_module
    cog, ctx, *_ = _extracted(["Plum"], confirm=False)
    with patch.object(cog_module.sheet_ops, "group_own_file", AsyncMock()) as moved:
        await Puzzles.extract_target_to_category.callback(cog, ctx)
    moved.assert_not_awaited()
    assert "stays where it is" in ctx.send.await_args.args[0]


async def test_no_offer_when_the_groups_file_is_its_alone_or_it_has_none():
    from unittest.mock import patch

    from bot.cogs import puzzles as cog_module
    cog, ctx, *_ = _extracted([])
    with patch.object(cog_module.sheet_ops, "group_own_file", AsyncMock()) as moved:
        await Puzzles.extract_target_to_category.callback(cog, ctx)
    cog._confirm_destructive.assert_not_awaited()
    moved.assert_not_awaited()


async def test_extract_offers_a_file_of_its_own_to_a_target_that_is_a_tab_in_the_hunts_sheet():
    """Promoted where it was, it stays a tab in the hunt's spreadsheet (user,
    2026-12-25); a file of its own is this offer."""
    from unittest.mock import patch

    from bot.cogs import puzzles as cog_module
    cog, ctx, hunt, meta = _extracted([])
    cog.service.target_is_a_hunt_tab = MagicMock(return_value=True)
    moved = AsyncMock(return_value={"ok": True, "url": "NEWURL", "moved": [1]})
    with patch.object(cog_module.sheet_ops, "group_own_file", moved):
        await Puzzles.extract_target_to_category.callback(cog, ctx)

    assert "is a tab in the hunt's own spreadsheet" in cog._confirm_destructive.await_args.args[1]
    moved.assert_awaited_once_with(cog.service, hunt, 10)
