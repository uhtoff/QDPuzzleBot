"""The service keeps a mini's subpuzzle tag and its parent's hidden Minimeta group:
the only record of whose mini it is (reads go through mini_of, from the tag)."""
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from tests.conftest import make_hunt, make_puzzle, make_round


def _service(guild_channel_thread_id=9001):
    from bot.core.puzzle_service import PuzzleService
    guild = MagicMock()
    thread = MagicMock(spec=discord.Thread)
    thread.id = guild_channel_thread_id
    thread.name = "child-one"
    channel = MagicMock()
    channel.create_thread = AsyncMock(return_value=thread)
    guild.get_channel.return_value = channel
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot)
    svc.refresh_parent_rollup = AsyncMock()
    svc.refresh_header_links = AsyncMock()
    return svc, guild


def _mini_commit_sets_id(pdb, mini_id=9):
    def commit(p):
        if not p.id:
            p.id = mini_id
    pdb.commit.side_effect = commit
    pdb.get_minis.return_value = []


async def test_first_mini_creates_group_target_tag_and_subpuzzle_tag():
    svc, guild = _service()
    hunt = make_hunt(id=10)
    parent = make_puzzle(id=3, name="Parent", hunt_id=10, channel_id=555)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        _mini_commit_sets_id(pdb)
        gdb.get_by_attr.return_value = None
        gdb.get_minimeta_group.return_value = None
        gdb.create_minimeta_group.return_value = make_round(id=70)
        mini = await svc.create_mini(guild, hunt, parent, "Child One")

    # The hidden group has no home: the store inserts it with category_id NULL.
    gdb.create_minimeta_group.assert_called_once_with("Parent", 10, 3)
    gdb.commit.assert_not_called()
    assert [c.args for c in pdb.tag_puzzle_with_edge.call_args_list] == [
        (3, 70, "target"), (9, 70, "subpuzzle")]
    assert mini.mini_of == 3


async def test_second_mini_reuses_the_group():
    svc, guild = _service()
    parent = make_puzzle(id=3, name="Parent", channel_id=555)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        _mini_commit_sets_id(pdb)
        gdb.get_by_attr.return_value = None
        gdb.get_minimeta_group.return_value = make_round(id=70)
        await svc.create_mini(guild, make_hunt(id=10), parent, "Child Two")

    gdb.commit.assert_not_called()
    gdb.create_minimeta_group.assert_not_called()
    assert [c.args for c in pdb.tag_puzzle_with_edge.call_args_list] == [(9, 70, "subpuzzle")]


async def test_mini_of_a_target_puzzle_tags_into_its_visible_group():
    svc, guild = _service()
    parent = make_puzzle(id=3, name="Parent", channel_id=555, is_target=True)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        _mini_commit_sets_id(pdb)
        gdb.get_by_attr.return_value = make_round(id=5, target_puzzle_id=3)
        gdb.get_minimeta_group.return_value = None
        await svc.create_mini(guild, make_hunt(id=10), parent, "Child")

    gdb.get_by_attr.assert_called_with(target_puzzle_id=3)
    gdb.commit.assert_not_called()
    gdb.create_minimeta_group.assert_not_called()
    assert [c.args for c in pdb.tag_puzzle_with_edge.call_args_list] == [(9, 5, "subpuzzle")]


async def _delete_mini_via_service(count):
    svc, guild = _service()
    svc._gsheet_cog = MagicMock(return_value=None)
    svc.refresh_targets = AsyncMock(return_value=[])
    parent = make_puzzle(id=3)
    mini = make_puzzle(id=9, mini_of=3, channel_id=0)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_by_attr.return_value = parent
        pdb.get_minis.return_value = []
        # By id: the mini (9) is also asked for its own hidden group (given answers).
        gdb.get_minimeta_group.side_effect = lambda pid: make_round(id=70) if pid == 3 else None
        pdb.count_subpuzzles.return_value = count
        await svc.delete_mini(guild, make_hunt(), mini)
    return gdb


async def test_deleting_the_last_mini_drops_the_minimeta_group():
    gdb = await _delete_mini_via_service(0)
    gdb.delete.assert_called_once_with(70)
    gdb = await _delete_mini_via_service(1)
    gdb.delete.assert_not_called()


async def test_remove_minimeta_and_parent_delete_drop_the_group():
    parent = make_puzzle(id=3, puzzle_type="Minimeta")
    child = make_puzzle(id=9, mini_of=3, channel_id=0)
    svc, _ = _service()
    svc.get_minis = MagicMock(return_value=[child])
    svc._gsheet_cog = MagicMock(return_value=None)
    svc.refresh_targets = AsyncMock(return_value=[])
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb, \
         patch("bot.core.puzzle_service.RollupsJsonDb") as rdb:
        rdb.get_by_attr.return_value = None
        pdb.get_minis.return_value = []
        gdb.get_minimeta_group.side_effect = lambda pid: make_round(id=70) if pid == 3 else None
        pdb.count_subpuzzles.return_value = 0
        await svc.delete_minis(None, make_hunt(), parent)
        gdb.delete.assert_called_once_with(70)

    # delete_puzzle of a parent with a Minimeta group
    svc, _ = _service()
    svc._gsheet_cog = MagicMock(return_value=None)
    svc.refresh_targets = AsyncMock(return_value=[])
    parent = make_puzzle(id=3, channel_id=0)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_minis.return_value = []
        gdb.get_minimeta_group.return_value = make_round(id=70)
        pdb.count_subpuzzles.return_value = 0
        order = MagicMock()
        order.attach_mock(gdb.delete, "group_delete")
        order.attach_mock(pdb.delete, "puzzle_delete")
        await svc.delete_puzzle(None, make_hunt(), parent)
        gdb.delete.assert_called_once_with(70)
        names = [c[0] for c in order.mock_calls]
        assert names.index("group_delete") < names.index("puzzle_delete")

    # an ordinary puzzle: nothing to drop
    svc, _ = _service()
    svc._gsheet_cog = MagicMock(return_value=None)
    svc.refresh_targets = AsyncMock(return_value=[])
    ordinary = make_puzzle(id=4, channel_id=0)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_minis.return_value = []
        gdb.get_minimeta_group.return_value = None
        await svc.delete_puzzle(None, make_hunt(), ordinary)
        gdb.delete.assert_not_called()


async def test_a_visible_group_is_never_dropped():
    svc, guild = _service()
    svc._gsheet_cog = MagicMock(return_value=None)
    svc.refresh_targets = AsyncMock(return_value=[])
    parent = make_puzzle(id=3, is_target=True)
    mini = make_puzzle(id=9, mini_of=3, channel_id=0)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_by_attr.return_value = parent
        pdb.get_minis.return_value = []
        gdb.get_by_attr.return_value = make_round(id=5, target_puzzle_id=3)
        gdb.get_minimeta_group.return_value = None
        pdb.count_subpuzzles.return_value = 0
        await svc.delete_mini(guild, make_hunt(), mini)
        gdb.delete.assert_not_called()


async def test_delete_hunt_drops_minimeta_groups():
    svc, _ = _service()
    svc._gsheet_cog = MagicMock(return_value=None)
    parent_a = make_puzzle(id=3, channel_id=0)
    parent_b = make_puzzle(id=4, channel_id=0)
    mini_a = make_puzzle(id=9, channel_id=0, mini_of=3)
    mini_b = make_puzzle(id=10, channel_id=0, mini_of=4)
    ordinary = make_puzzle(id=11, channel_id=0)
    visible = make_round(id=5, category_id=0, target_puzzle_id=4)
    hunt = make_hunt(id=10, channel_id=0)

    def minimeta_of(pid):
        return make_round(id=70) if pid == 3 else None

    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb, \
         patch("bot.core.puzzle_service.HuntJsonDb"):
        pdb.get_all_from_hunt.return_value = [parent_a, parent_b, mini_a, mini_b, ordinary]
        gdb.get_all.return_value = [visible]
        gdb.get_minimeta_group.side_effect = minimeta_of
        await svc.delete_hunt(None, hunt)

    # 3 and 4 as parents; 9 and 10 for their own hidden groups (given answers).
    assert sorted(c.args for c in gdb.get_minimeta_group.call_args_list) == [
        (3,), (4,), (9,), (10,)]
    assert sorted(c.args for c in gdb.delete.call_args_list) == [(5,), (70,)]


async def _delete_mini_directly(count, refresh_raises=False):
    from bot.core.errors import SheetRefreshError
    svc, _ = _service()
    svc._gsheet_cog = MagicMock(return_value=None)
    svc.refresh_targets = AsyncMock(
        side_effect=SheetRefreshError(failed_group_ids=[1]) if refresh_raises else None,
        return_value=[])
    mini = make_puzzle(id=9, mini_of=3, channel_id=0)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        pdb.get_minis.return_value = []
        # By id: the mini (9) is also asked for its own hidden group (given answers).
        gdb.get_minimeta_group.side_effect = lambda pid: make_round(id=70) if pid == 3 else None
        pdb.count_subpuzzles.return_value = count
        try:
            await svc.delete_puzzle(None, make_hunt(), mini)
        except SheetRefreshError:
            pass
    return gdb, pdb


async def test_delete_puzzle_on_a_mini_drops_the_parents_group():
    gdb, pdb = await _delete_mini_directly(0)
    # The mini's own hidden group (given answers), then its parent's.
    assert [c.args for c in gdb.get_minimeta_group.call_args_list] == [(9,), (3,)]
    gdb.delete.assert_called_once_with(70)
    gdb, _ = await _delete_mini_directly(1)
    gdb.delete.assert_not_called()


async def test_group_is_dropped_even_when_the_refresh_after_the_delete_raises():
    gdb, _ = await _delete_mini_directly(0, refresh_raises=True)
    gdb.delete.assert_called_once_with(70)


async def test_full_round_delete_drops_a_deleted_parents_hidden_group():
    """delete_round deletes puzzles directly, not through delete_puzzle (F2). Member 2
    is a parent with mini 3 and hidden group 70; the target 1 has no hidden group.
    Only 70 is dropped (and the round's own group 5 is deleted as before); the mini
    is looked up once, for its own hidden group (given answers), never as a parent."""
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot)
    tag_group = make_round(id=5, category_id=100, target_puzzle_id=1)
    target = make_puzzle(id=1, is_target=True, channel_id=None, tags=[5])
    member = make_puzzle(id=2, channel_id=None, tags=[5])
    mini = make_puzzle(id=3, channel_id=None, tags=[], mini_of=2)
    round_cat = MagicMock(id=100)
    round_cat.channels = []
    round_cat.delete = AsyncMock()
    guild = MagicMock()
    guild.categories = [round_cat]
    guild.get_channel = MagicMock(return_value=None)
    guild.get_channel_or_thread = guild.get_channel
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb, \
         patch("bot.core.puzzle_service.TagGroupCategoryDb") as tgcdb, \
         patch("bot.core.puzzle_service.HuntCategoryDb") as hcdb, \
         patch.object(svc, "_gsheet_cog", return_value=None), \
         patch("bot.core.puzzle_service.category_layout.delete_group_categories",
               AsyncMock(return_value=False)):
        pdb.get_all_from_tag_group.return_value = [target, member]
        pdb.get_by_attr.return_value = None
        pdb.get_minis.side_effect = lambda pid: [mini] if pid == 2 else []
        pdb.count_subpuzzles.return_value = 0
        gdb.get_minimeta_group.side_effect = lambda pid: make_round(id=70) if pid == 2 else None
        tgcdb.get_for_group.return_value = []
        hcdb.get_for_group.return_value = []
        await svc.delete_round(guild, make_hunt(category_id=500), tag_group, keep_puzzles=False)

    assert sorted(c.args[0] for c in pdb.delete.call_args_list) == [1, 2, 3]
    assert sorted(c.args[0] for c in gdb.get_minimeta_group.call_args_list) == [1, 2, 3]
    assert [c.args for c in gdb.delete.call_args_list] == [(70,), (5,)]
