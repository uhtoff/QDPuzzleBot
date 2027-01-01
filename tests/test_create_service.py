"""M3.5: PuzzleService.create_puzzle/create_round orchestration + cleanup.

These mirror the existing tests/test_create_orphan_cleanup.py wiring but target the
SERVICE, which calls the *module* function bot.core.discord_channels.get_or_create_channel
(not a cog attribute) and the relocated bot.core.puzzle_service.PuzzleJsonDb / TagGroupJsonDb.
Helpers are uniquely named and local to this file (parallel gate shards by file).
"""
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.core.puzzle_service import PuzzleService
from bot.store.hunt_data import HuntData
from tests.conftest import make_round, make_puzzle


def _svc_hunt():
    h = HuntData()
    h.id = 10
    h.google_sheet_id = "S1"
    h.solved_sheet_id = "A1"
    h.sheet_mode = "tabs"
    h.url = None
    h.category_id = 1
    h.name = "H"
    return h


def _service_with_sheets():
    gsheet = MagicMock()
    gsheet.create_puzzle_spreadsheet = AsyncMock()
    gsheet.delete_puzzle_spreadsheet = AsyncMock()
    gsheet.compute_insert_index = AsyncMock(return_value=0)
    bot = MagicMock()
    bot.get_cog.return_value = gsheet
    return PuzzleService(bot), gsheet


@pytest.mark.asyncio
async def test_create_puzzle_commits_row_creates_sheet_and_notifies():
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    cat = MagicMock(id=999)
    guild.categories = [cat]
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    round_data = make_round(id=5, category_id=999)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(return_value=MagicMock(id=999, channels=[]))), \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=222, mention="<#222>", name="newpuz"), True))):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 1)
        await svc.create_puzzle(guild, _svc_hunt(), round_data, "Newpuz", is_meta=False, notifier=notifier)
    gsheet.create_puzzle_spreadsheet.assert_awaited_once()
    notifier.welcome.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_puzzle_repicks_category_after_sheet_awaits():
    """The first category pick happens before seconds-long Google Sheets
    awaits, during which concurrent creates can fill the picked category past
    the cap — or background consolidation can delete it entirely. The channel
    must be created in a category re-picked AFTER the sheet work."""
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    stale = MagicMock(id=888, channels=[])
    fresh = MagicMock(id=999, channels=[])
    guild.categories = [stale, fresh]
    notifier = MagicMock(); notifier.welcome = AsyncMock()
    round_data = make_round(id=5, category_id=888)
    goc = AsyncMock(return_value=(MagicMock(id=222, mention="<#222>", name="newpuz"), True))
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(side_effect=[stale, fresh])) as pick, \
         patch("bot.core.puzzle_service.get_or_create_channel", goc):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 1)
        await svc.create_puzzle(guild, _svc_hunt(), round_data, "Newpuz",
                                is_meta=False, notifier=notifier)
    assert pick.await_count == 2
    assert goc.await_args.kwargs["category"] is fresh


@pytest.mark.asyncio
async def test_create_puzzle_url_gets_scheme_even_if_hunt_url_lacks_one():
    """A bare hunt.url hostname (no https://) breaks Discord's [text](url)
    markdown on the puzzle's own link — it silently shows the raw brackets
    instead of rendering a link — so the built puzzle.url must always carry
    a scheme, even for hunts whose stored url predates/omits one."""
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    cat = MagicMock(id=999)
    guild.categories = [cat]
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    round_data = make_round(id=5, category_id=999)
    hunt = _svc_hunt()
    hunt.url = "h.example.com"
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(return_value=MagicMock(id=999, channels=[]))), \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=222, mention="<#222>", name="newpuz"), True))):
        committed = {}
        pdb.commit.side_effect = lambda p: (committed.setdefault("puzzle", p), setattr(p, "id", 1))
        await svc.create_puzzle(guild, hunt, round_data, "Newpuz", is_meta=False, notifier=notifier)
    assert committed["puzzle"].url.startswith("https://h.example.com/")


@pytest.mark.asyncio
async def test_create_puzzle_orphan_cleanup_on_channel_failure():
    # Relocated from test_create_orphan_cleanup.py — now targets the SERVICE.
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    guild.categories = [MagicMock(id=999)]
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    round_data = make_round(id=5, category_id=999)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(return_value=MagicMock(id=999, channels=[]))), \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(side_effect=discord.HTTPException(MagicMock(), "boom"))):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 1)
        with pytest.raises(discord.HTTPException):
            await svc.create_puzzle(guild, _svc_hunt(), round_data, "Newpuz", is_meta=False, notifier=notifier)
    gsheet.delete_puzzle_spreadsheet.assert_awaited_once()
    pdb.delete.assert_called_once_with(1)
    notifier.welcome.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_puzzle_uses_layout_picker_for_round():
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    target_cat = MagicMock(id=777)
    target_cat.channels = []
    guild.categories = [target_cat]
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    round_data = make_round(id=5, category_id=999)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(return_value=target_cat)) as pick, \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=222, mention="<#222>", name="newpuz"), True))):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 1)
        await svc.create_puzzle(guild, _svc_hunt(), round_data, "Newpuz", is_meta=False, notifier=notifier)
    # Picked twice: fail-fast probe up front, authoritative re-pick right
    # before channel creation (after the seconds-long sheet awaits).
    assert pick.await_count == 2


@pytest.mark.parametrize("group_type, target_puzzle_id, expected_edge", [
    ("Metapuzzle", 9, "feeds"),    # feeds the meta target
    ("Capstone", 9, "informs"),    # informs the capstone target
    ("Runaround", 9, "feeds"),     # runaround feeds like a meta
    ("Group", 0, "none"),          # bare group: no target puzzle to feed/inform
])
@pytest.mark.asyncio
async def test_create_puzzle_sets_edge_by_group_type(group_type, target_puzzle_id, expected_edge):
    """A new puzzle assigned to a group gets the edge that matches the group's
    type — not an unconditional 'feeds'. Regression: create_puzzle used to only
    append the tag, leaving the DB default ('feeds') for every group type."""
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    cat = MagicMock(id=999, channels=[])
    guild.categories = [cat]
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    round_data = make_round(id=5, category_id=999, target_puzzle_id=target_puzzle_id)
    round_data.type = group_type
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(return_value=cat)), \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=222, mention="<#222>", name="newpuz"), True))):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 1)
        puzzle = await svc.create_puzzle(
            guild, _svc_hunt(), round_data, "Newpuz", is_meta=False, notifier=notifier)
    pdb.tag_puzzle_with_edge.assert_called_once_with(1, 5, expected_edge)
    assert puzzle.has_edge(5, expected_edge)


@pytest.mark.asyncio
async def test_create_meta_target_gets_target_edge():
    """A group's own target puzzle (is_meta) is a member but neither feeds nor
    informs its group, so it is tagged with a 'none' self-edge — not 'feeds'."""
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    cat = MagicMock(id=999, channels=[])
    guild.categories = [cat]
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    round_data = make_round(id=5, category_id=999, target_puzzle_id=0)
    round_data.type = "Metapuzzle"
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(return_value=cat)), \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=222, mention="<#222>", name="newpuz"), True))):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 1)
        puzzle = await svc.create_puzzle(
            guild, _svc_hunt(), round_data, "TheMeta", is_meta=True, notifier=notifier)
    pdb.tag_puzzle_with_edge.assert_called_once_with(1, 5, "target")
    assert puzzle.has_edge(5, "target")


@pytest.mark.asyncio
async def test_create_unassigned_puzzle_sets_no_edge():
    """An unassigned puzzle (no round_data) has no group, so no edge is written."""
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    cat = MagicMock(id=1, channels=[])
    guild.categories = [cat]
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.HuntCategoryDb") as hcdb, \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=222, mention="<#222>", name="newpuz"), True))):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 1)
        hcdb.get_for_group.return_value = []
        await svc.create_puzzle(
            guild, _svc_hunt(), None, "Newpuz", is_meta=False, notifier=notifier)
    pdb.tag_puzzle_with_edge.assert_not_called()


@pytest.mark.asyncio
async def test_create_group_stores_category_id_not_text_channel():
    """A channel-mode Group stores its cloned CATEGORY id (so new puzzles land
    under it), not the group's text-channel id. Regression: create_tag_group
    stored group_text_channel.id for every Group, breaking category placement."""
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    ref_cat = MagicMock(id=1, position=0)
    guild.categories = [ref_cat]
    new_cat = MagicMock(id=2, channels=[])
    ref_cat.clone = AsyncMock(return_value=new_cat)
    new_cat.edit = AsyncMock()
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    guild.create_text_channel = AsyncMock(return_value=MagicMock(id=333, position=3))

    with patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.group_chat.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=444), True))):
        rdb.check_duplicates_in_hunt.return_value = False
        pdb.check_duplicates_in_hunt.return_value = False
        rdb.commit.side_effect = lambda r: setattr(r, "id", 5)
        rdb.generate_uid.return_value = "GRP001"
        new_round, puzzle = await svc.create_tag_group(
            guild, _svc_hunt(), "New Group",
            notifier=notifier, meta_puzzle_name=False, round_type="Group")

    assert puzzle is None
    assert new_round.category_id == new_cat.id   # the cloned category, not text channel 333
    notifier.welcome.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_group_makes_its_chat_channel_and_a_solved_divider():
    """A Group gets its chat channel AND the solved divider, like every other
    round category, so its solved puzzles sort below the divider."""
    from bot.core.discord_channels import SOLVE_DIVIDER
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    ref_cat = MagicMock(id=1, position=0)
    guild.categories = [ref_cat]
    new_cat = MagicMock(id=2, channels=[])
    ref_cat.clone = AsyncMock(return_value=new_cat)
    new_cat.edit = AsyncMock()
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    # The chat channel's real position (731) is past the old hard-coded 500,
    # and the brand-new channel is not in new_cat's cache yet (channels=[]).
    chat = MagicMock(id=333, position=731)
    guild.create_text_channel = AsyncMock(return_value=chat)
    made = AsyncMock(return_value=(MagicMock(id=444), True))
    order = MagicMock()
    order.attach_mock(guild.create_text_channel, "chat")
    order.attach_mock(made, "other")

    with patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.group_chat.TagGroupJsonDb") as chat_db, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.get_or_create_channel", made):
        rdb.check_duplicates_in_hunt.return_value = False
        pdb.check_duplicates_in_hunt.return_value = False
        rdb.commit.side_effect = lambda r: setattr(r, "id", 5)
        rdb.generate_uid.return_value = "GRP001"
        await svc.create_tag_group(
            guild, _svc_hunt(), "New Group",
            notifier=notifier, meta_puzzle_name=False, round_type="Group")

    guild.create_text_channel.assert_awaited_once_with("new-group-general", category=new_cat)
    chat_db.set_chat_channel.assert_called_once_with(5, 333)
    assert [c.kwargs["channel_name"] for c in made.await_args_list] == [SOLVE_DIVIDER]
    assert [c[0] for c in order.mock_calls] == ["chat", "other"]   # chat first, divider after
    assert notifier.welcome.await_args.kwargs["channel"] is chat
    divider = made.await_args_list[0].kwargs
    assert (divider["category"], divider["position"]) == (new_cat, 732)


@pytest.mark.asyncio
async def test_create_round_divider_goes_below_the_category_channels():
    """A target round's divider goes at 1 + the max position in its category
    (Discord positions are not category-relative, so 500 can land above)."""
    from bot.core.discord_channels import SOLVE_DIVIDER
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    ref_cat = MagicMock(id=1, position=0)
    guild.categories = [ref_cat]
    new_cat = MagicMock(id=2, channels=[MagicMock(position=512), MagicMock(position=515)])
    ref_cat.clone = AsyncMock(return_value=new_cat)
    new_cat.edit = AsyncMock()
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    guild.create_text_channel = AsyncMock(return_value=MagicMock(id=444, position=3))
    meta_puzzle = make_puzzle(id=77, name="New Round", is_target=True, channel_id=222)
    guild.get_channel = MagicMock(return_value=MagicMock(id=222))
    made = AsyncMock(return_value=(MagicMock(id=333), True))

    with patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.group_chat.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.get_or_create_channel", made), \
         patch.object(svc, "create_puzzle", AsyncMock(return_value=meta_puzzle)):
        rdb.check_duplicates_in_hunt.return_value = False
        pdb.check_duplicates_in_hunt.return_value = False
        rdb.commit.side_effect = lambda r: setattr(r, "id", 5)
        rdb.generate_uid.return_value = "META01"
        await svc.create_tag_group(guild, _svc_hunt(), "New Round", notifier=notifier)

    divider = made.await_args_list[0].kwargs
    assert (divider["channel_name"], divider["position"]) == (SOLVE_DIVIDER, 516)


@pytest.mark.asyncio
async def test_create_round_creates_round_and_meta_puzzle():
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    ref_cat = MagicMock(id=1, position=0)
    guild.categories = [ref_cat]
    new_cat = MagicMock(id=2, channels=[])
    ref_cat.clone = AsyncMock(return_value=new_cat)
    new_cat.edit = AsyncMock()
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    guild.create_text_channel = AsyncMock(return_value=MagicMock(id=444, position=3))

    # The service makes the meta puzzle via its own create_puzzle; stub that seam so
    # this test isolates the round/meta orchestration (mirrors web_create_round :820).
    meta_puzzle = make_puzzle(id=77, name="New Round", is_target=True, channel_id=222)
    guild.get_channel = MagicMock(return_value=MagicMock(id=222))

    with patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.group_chat.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=333), True))), \
         patch.object(svc, "create_puzzle", AsyncMock(return_value=meta_puzzle)):
        rdb.check_duplicates_in_hunt.return_value = False
        pdb.check_duplicates_in_hunt.return_value = False
        rdb.commit.side_effect = lambda r: setattr(r, "id", 5)
        rdb.generate_uid.return_value = "META01"
        result = await svc.create_tag_group(guild, _svc_hunt(), "New Round", notifier=notifier)

    new_round, puzzle = result
    assert puzzle is meta_puzzle
    assert new_round.target_puzzle_id == meta_puzzle.id
    assert new_round.group_code == "META01"


@pytest.mark.asyncio
async def test_create_round_rolls_back_on_failure():
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    guild.channels = []
    ref_cat = MagicMock(id=1, position=0)
    guild.categories = [ref_cat]
    new_cat = MagicMock(id=2, channels=[])
    ref_cat.clone = AsyncMock(return_value=new_cat)
    new_cat.edit = AsyncMock()
    new_cat.delete = AsyncMock()
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    chat = MagicMock(id=444, position=3, delete=AsyncMock())
    guild.create_text_channel = AsyncMock(return_value=chat)

    cleanup_mock = AsyncMock()

    with patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.group_chat.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=333), True))), \
         patch.object(svc, "create_puzzle", AsyncMock(side_effect=RuntimeError("late failure"))), \
         patch.object(svc, "_cleanup_orphan_puzzle", cleanup_mock):
        rdb.check_duplicates_in_hunt.return_value = False
        pdb.check_duplicates_in_hunt.return_value = False
        rdb.commit.side_effect = lambda r: setattr(r, "id", 5)
        # The failure is injected at create_puzzle, not generate_uid. Minting
        # moved into the TagGroupData constructor with migration 042, so a
        # generate_uid failure now happens BEFORE the row is committed — there
        # would be no row to roll back, which is not what this test is about.
        with pytest.raises(RuntimeError):
            await svc.create_tag_group(guild, _svc_hunt(), "New Round", notifier=notifier)

    # Row was committed, then create_puzzle failed → puzzle=None.
    # Round row deleted, no orphan to clean, cloned category removed.
    rdb.delete.assert_called_once_with(5)
    cleanup_mock.assert_not_awaited()
    new_cat.delete.assert_awaited_once()
    chat.delete.assert_awaited_once()     # not yet listed in the category


@pytest.mark.asyncio
async def test_delete_round_uses_layout_teardown_for_split():
    """A split round routes category teardown through delete_group_categories
    (deleting all its categories + join rows) instead of the legacy single path."""
    svc, gsheet = _service_with_sheets()
    guild = MagicMock(); guild.categories = []
    round_data = make_round(id=5, category_id=999)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb"), \
         patch("bot.core.puzzle_service.category_layout.delete_group_categories",
               AsyncMock(return_value=True)) as teardown:
        pdb.get_all_from_tag_group.return_value = []
        await svc.delete_round(guild, _svc_hunt(), round_data)
    teardown.assert_awaited_once()


@pytest.mark.asyncio
async def test_delete_puzzle_triggers_consolidation():
    """Deleting a puzzle out of a split/overflow category is the most common
    shrink event — it must trigger consolidation of the vacated category's
    owner (reclaim/fold/un-split), resolved across both join tables."""
    svc, gsheet = _service_with_sheets()
    guild = MagicMock()
    source_cat = MagicMock(id=201)
    channel = MagicMock(); channel.category = source_cat
    guild.get_channel.return_value = channel
    puzzle = make_puzzle(id=7, name="P", channel_id=555)
    puzzle.tags = []
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.category_layout.maybe_consolidate_category",
               MagicMock(), create=True) as trigger, \
         patch.object(svc, "_safe_delete_channel", AsyncMock(return_value=True)):
        await svc.delete_puzzle(guild, _svc_hunt(), puzzle)
    trigger.assert_called_once_with(guild, source_cat)


@pytest.mark.parametrize("deleted", [True, False])
@pytest.mark.asyncio
async def test_delete_puzzle_reports_whether_its_channel_went(deleted):
    """_safe_delete_channel swallows a failed channel delete; delete_puzzle
    passes its answer on so a caller can say the channel may still be there."""
    from bot.core.errors import SheetRefreshError
    svc, _gsheet = _service_with_sheets()
    guild = MagicMock()
    puzzle = make_puzzle(id=7, name="P", channel_id=555)
    puzzle.tags = []
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.maybe_consolidate_category"), \
         patch.object(svc, "_safe_delete_channel", AsyncMock(return_value=deleted)):
        pdb.get_minis.return_value = []
        assert await svc.delete_puzzle(guild, _svc_hunt(), puzzle) is deleted
        # On a failed parent refresh the answer rides on the raised error.
        svc.refresh_targets = AsyncMock(return_value=[9])
        with pytest.raises(SheetRefreshError) as err:
            await svc.delete_puzzle(guild, _svc_hunt(), puzzle)
        assert err.value.channel_deleted is deleted


@pytest.mark.asyncio
async def test_delete_puzzle_with_no_channel_counts_as_channel_gone():
    svc, _gsheet = _service_with_sheets()
    puzzle = make_puzzle(id=7, name="P", channel_id=0)
    puzzle.tags = []
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.maybe_consolidate_category"):
        pdb.get_minis.return_value = []
        assert await svc.delete_puzzle(MagicMock(), _svc_hunt(), puzzle) is True


# --- files mode (Task 7): the hunt reaches the cog's dispatch point ---------

def _files_hunt():
    h = _svc_hunt()
    h.google_sheet_id = "REF"
    h.solved_sheet_id = ""
    h.sheet_mode = "files"
    h.drive_folder_id = "FOLDER"
    return h


async def _create(svc, hunt, goc=None):
    guild = MagicMock()
    guild.channels = []
    guild.categories = [MagicMock(id=999)]
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    goc = goc or AsyncMock(return_value=(MagicMock(id=222, mention="<#222>", name="np"), True))
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(return_value=MagicMock(id=999, channels=[]))), \
         patch("bot.core.puzzle_service.get_or_create_channel", goc):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 1)
        await svc.create_puzzle(guild, hunt, None, "Newpuz", notifier=notifier)
    return pdb, goc


@pytest.mark.asyncio
async def test_files_create_passes_the_hunt_and_reads_no_tab_index():
    """A puzzle file has no tab order to fit into, so the live-spreadsheet
    index read is skipped; the hunt goes to the dispatch point."""
    svc, gsheet = _service_with_sheets()
    hunt = _files_hunt()
    await _create(svc, hunt)
    gsheet.compute_insert_index.assert_not_awaited()
    kwargs = gsheet.create_puzzle_spreadsheet.await_args.kwargs
    assert kwargs["hunt"] is hunt
    assert kwargs["index"] is None


def _groups_hunt(shared):
    h = _files_hunt()
    h.sheet_mode = "groups"
    h.shared_unassigned_sheet = shared
    return h


@pytest.mark.asyncio
async def test_groups_create_with_no_group_is_a_tab_in_the_hunts_spreadsheet_by_default():
    """The hunt keeps ungrouped puzzles together (user, 2026-12-25): a tab, so
    its place among the tabs is worked out, and the cog is called WITHOUT the
    hunt, which is how it is told to make a tab and not a file."""
    svc, gsheet = _service_with_sheets()
    gsheet.compute_insert_index = AsyncMock(return_value=4)
    await _create(svc, _groups_hunt(shared=True))
    gsheet.compute_insert_index.assert_awaited_once()
    kwargs = gsheet.create_puzzle_spreadsheet.await_args.kwargs
    assert kwargs["hunt"] is None
    assert kwargs["index"] == 4


@pytest.mark.asyncio
async def test_groups_create_with_no_group_is_its_own_file_when_the_hunt_says_so():
    svc, gsheet = _service_with_sheets()
    hunt = _groups_hunt(shared=False)
    await _create(svc, hunt)
    gsheet.compute_insert_index.assert_not_awaited()
    kwargs = gsheet.create_puzzle_spreadsheet.await_args.kwargs
    assert kwargs["hunt"] is hunt and kwargs["index"] is None


@pytest.mark.asyncio
async def test_files_create_is_not_changed_by_the_shared_setting():
    """The setting is a groups-hunt default only: a files hunt's puzzle still
    gets its own file even though the column defaults to shared."""
    svc, gsheet = _service_with_sheets()
    hunt = _files_hunt()
    hunt.shared_unassigned_sheet = True
    await _create(svc, hunt)
    gsheet.compute_insert_index.assert_not_awaited()
    assert gsheet.create_puzzle_spreadsheet.await_args.kwargs["hunt"] is hunt


@pytest.mark.asyncio
async def test_tabs_create_still_computes_the_index_and_passes_the_hunt():
    svc, gsheet = _service_with_sheets()
    gsheet.compute_insert_index = AsyncMock(return_value=11)
    hunt = _svc_hunt()
    await _create(svc, hunt)
    gsheet.compute_insert_index.assert_awaited_once()
    assert gsheet.compute_insert_index.await_args.kwargs["spreadsheet_id"] \
        is gsheet.spreadsheet_of.return_value
    kwargs = gsheet.create_puzzle_spreadsheet.await_args.kwargs
    assert kwargs["index"] == 11
    assert kwargs["hunt"] is hunt


@pytest.mark.asyncio
async def test_files_create_failed_copy_leaves_no_row_and_no_channel():
    from googleapiclient.errors import HttpError
    svc, gsheet = _service_with_sheets()
    gsheet.create_puzzle_spreadsheet = AsyncMock(
        side_effect=HttpError(MagicMock(status=500), b"copy failed"))
    svc._maybe_relieve_overflow = AsyncMock()
    guild = MagicMock()
    guild.channels = []
    goc = AsyncMock()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(return_value=MagicMock(id=999, channels=[]))), \
         patch("bot.core.puzzle_service.get_or_create_channel", goc):
        with pytest.raises(HttpError):
            await svc.create_puzzle(guild, _files_hunt(), None, "Newpuz")
    pdb.commit.assert_not_called()
    goc.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_puzzle_url_uses_shared_guess():
    from bot.utils.urls import guess_puzzle_url
    svc, gsheet = _service_with_sheets()
    hunt = _svc_hunt()
    hunt.url = "hunt.example.com/"
    hunt.puzzle_prefix = "puzzles"
    hunt.url_sep = "_"
    guild = MagicMock()
    guild.channels = []
    guild.categories = [MagicMock(id=999)]
    notifier = MagicMock()
    notifier.welcome = AsyncMock()
    round_data = make_round(id=5, category_id=999)
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.category_layout.pick_unsolved_category",
               AsyncMock(return_value=MagicMock(id=999, channels=[]))), \
         patch("bot.core.puzzle_service.get_or_create_channel",
               AsyncMock(return_value=(MagicMock(id=222, mention="<#222>", name="newpuz"), True))):
        pdb.commit.side_effect = lambda p: setattr(p, "id", 1)
        await svc.create_puzzle(guild, hunt, round_data, "Crème Brûlée", is_meta=False, notifier=notifier)
    committed = pdb.commit.call_args.args[0]
    assert committed.url == guess_puzzle_url(hunt.url, "puzzles", "_", "Crème Brûlée")
    assert committed.url == "https://hunt.example.com/puzzles/creme_brulee"


# Every group with its own category gets a general chat (user, 2026-12-31). These
# run the real create_puzzle against a guild that keeps track of where channels
# end up, so the order in the category is what is asserted.

class _FakeGuild:
    """Just enough of a guild to make a group in. Positions behave as Discord's
    do for this: a new channel goes to the bottom, and an order sent for a
    category sets its channels' positions."""

    id = 1

    def __init__(self, *, existing=1, cached=True):
        self.cached = cached
        self.template = MagicMock(id=1, position=0)
        self.template.clone = AsyncMock(side_effect=self._clone)
        self.categories = [self.template]
        self.channels = [MagicMock(id=9000 + i) for i in range(existing)]
        self.made = []      # the text channels that exist now, in creation order
        self.category = None
        self.create_text_channel = AsyncMock(side_effect=self._create)
        self._next = 100
        self._state = MagicMock()
        self._state.http.bulk_channel_update = AsyncMock(side_effect=self._bulk)

    async def _bulk(self, _guild_id, payload, *, reason=None):
        for entry in payload:
            next(c for c in self.made if c.id == entry["id"]).position = entry["position"]

    def _clone(self, name):
        category = MagicMock(id=2, channels=[])
        category.name = name
        category.text_channels = category.channels
        category.edit = AsyncMock()

        async def delete(**_):
            self.categories.remove(category)
        category.delete = AsyncMock(side_effect=delete)
        self.categories.append(category)
        if self.cached:
            self.channels.append(category)      # Discord counts categories too
        self.category = category
        return category

    def _create(self, name, category=None, position=None, **_):
        self._next += 1
        channel = MagicMock(id=self._next, category=category, type=discord.ChannelType.text,
                            category_id=getattr(category, "id", None))
        channel.name = name
        channel.mention = f"<#{self._next}>"
        channel.position = self._next if position is None else position

        async def delete(**_):
            if channel not in self.made:
                raise discord.HTTPException(MagicMock(), "already gone")
            self.made.remove(channel)
            if channel in category.channels:
                category.channels.remove(channel)
        channel.edit = AsyncMock()
        channel.delete = AsyncMock(side_effect=delete)
        self.made.append(channel)
        if self.cached:
            category.channels.append(channel)
            self.channels.append(channel)
        return channel

    def ordered(self):
        return sorted(self.made, key=lambda c: c.position)

    def names(self):
        return [c.name for c in self.ordered()]

    def named(self, name):
        return next(c for c in self.made if c.name == name)


async def _make_group(guild, group_type, *, notifier=None, svc=None):
    """create_tag_group over *guild*. Returns (group, target, row DAO, puzzle DAO)."""
    if svc is None:
        svc, _ = _service_with_sheets()
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as rdb, \
         patch("bot.core.group_chat.TagGroupJsonDb") as chat_db, \
         patch("bot.core.puzzle_service.TagGroupCategoryDb") as cdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        rdb.check_duplicates_in_hunt.return_value = False
        pdb.check_duplicates_in_hunt.return_value = False
        cdb.get_for_group.return_value = []
        rdb.commit.side_effect = lambda r: setattr(r, "id", 5)
        rdb.generate_uid.return_value = "GRP001"
        rdb.get_by_attr.return_value = None
        pdb.commit.side_effect = lambda p: setattr(p, "id", 77)
        pdb.get_all_from_hunt.return_value = []
        _make_group.daos = (rdb, pdb, chat_db)
        new_round, puzzle = await svc.create_tag_group(
            guild, _svc_hunt(), "Plum", notifier=notifier,
            meta_puzzle_name=False if group_type == "Group" else "Plum",
            round_type=group_type)
    return new_round, puzzle, rdb, chat_db


@pytest.mark.parametrize("group_type", ["Metapuzzle", "Capstone", "Runaround", "Group"])
async def test_every_new_group_gets_one_chat_above_its_target_and_divider(group_type):
    from bot.core.discord_channels import SOLVE_DIVIDER
    guild = _FakeGuild()
    notifier = MagicMock(welcome=AsyncMock())

    new_round, puzzle, rdb, chat_db = await _make_group(guild, group_type, notifier=notifier)

    names = guild.names()
    chat = guild.named("plum-general")
    assert names.count("plum-general") == 1
    assert new_round.chat_channel_id == chat.id
    chat_db.set_chat_channel.assert_called_once_with(5, chat.id)
    welcomes = {call.kwargs["channel"].id: call.kwargs.get("puzzle")
                for call in notifier.welcome.await_args_list}
    if group_type == "Group":
        assert puzzle is None
        assert names == ["plum-general", SOLVE_DIVIDER]
        assert notifier.welcome.await_count == 1
        assert welcomes == {chat.id: None}
    else:
        assert len(names) == 3
        assert names[0] == "plum-general" and names[2] == SOLVE_DIVIDER
        target = guild.named(names[1])
        assert puzzle.channel_id == target.id != chat.id
        # Two welcomes in two channels: the group's in the chat, the target's in its own.
        assert notifier.welcome.await_count == 2
        assert welcomes == {chat.id: None, target.id: puzzle}
        # The group welcome is posted once the group knows its target, so it can name it.
        group_call = notifier.welcome.await_args_list[-1].kwargs
        assert group_call["channel"] is chat
        assert group_call["tag_group"].target_puzzle_id == puzzle.id


@pytest.mark.parametrize("cached", [True, False])
async def test_a_failed_target_channel_takes_the_chat_divider_category_and_row(cached):
    """`cached=False`: Discord has not yet shown the new channels to the bot, so
    the category looks empty when the create is rolled back."""
    from bot.core.discord_channels import SOLVE_DIVIDER

    guild = _FakeGuild(cached=cached)
    # Only the chat and the divider may be made: the third channel is the target's.
    real_create = guild._create

    def create(name, **kwargs):
        if name not in ("plum-general", SOLVE_DIVIDER):
            raise discord.HTTPException(MagicMock(), "boom")
        return real_create(name, **kwargs)
    guild.create_text_channel.side_effect = create

    with pytest.raises(discord.HTTPException):
        await _make_group(guild, "Metapuzzle")

    rdb = _make_group.daos[0]
    assert guild.create_text_channel.await_count == 3    # chat and divider had been made
    assert guild.names() == []
    assert guild.categories == [guild.template]
    rdb.delete.assert_called_once_with(5)


@pytest.mark.parametrize("group_type, existing, refused", [
    ("Metapuzzle", 496, False),     # category, chat, target, divider
    ("Metapuzzle", 497, True),
    ("Group", 497, False),          # category, chat, divider
    ("Group", 498, True),
])
async def test_a_group_is_refused_before_anything_when_its_channels_will_not_fit(
        group_type, existing, refused):
    guild = _FakeGuild(existing=existing)
    if not refused:
        new_round, _, _, _ = await _make_group(guild, group_type)
        assert new_round.chat_channel_id
        assert len(guild.channels) == 500       # it took exactly the last slots
        return

    with pytest.raises(RuntimeError, match="guild_full"):
        await _make_group(guild, group_type)

    rdb = _make_group.daos[0]
    guild.template.clone.assert_not_awaited()
    guild.create_text_channel.assert_not_awaited()
    rdb.commit.assert_not_called()
