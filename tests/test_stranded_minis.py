"""When the bot starts it carries home minis whose tab is in the other
spreadsheet from their parent's (PuzzleService.sync_stranded_minis): a restart
in the middle of sync_minis_side, which every push causes, would otherwise
leave them there until the next solve or unsolve in that family.

The query is checked on LIVE MySQL (puzzlebot_test), the real store; the
service and the start-up hook with mocks.
"""
import itertools
import time
from unittest.mock import AsyncMock, MagicMock, patch

from bot.store import PuzzleJsonDb, mydb
from bot.store.tag_group_data import MINIMETA_GROUP_TYPE, SUBPUZZLE_EDGE
from tests.conftest import make_hunt

GUILD_SNOW = 990000000000000091
_channels = itertools.count(9_600_000_000_000 + int(time.time()) % 1_000_000 * 1000)


def _exec(sql, params=()):
    cur = mydb.cursor()
    cur.execute(sql, params)
    last = cur.lastrowid
    cur.close()
    mydb.commit()
    return last


def _hunt(guild, name, *, solved_sheet="SOLVED", archived=0):
    return _exec("INSERT INTO hunts (name, guild_id, solved_sheet_id, archived) VALUES (%s,%s,%s,%s)",
                 (name, guild, solved_sheet, archived))


def _puzzle(hunt, name, *, page="1", on_solved=0, sheet=""):
    return _exec(
        "INSERT INTO puzzles (hunt_id, name, channel_id, google_page_id, on_solved_sheet,"
        " google_sheet_id) VALUES (%s,%s,%s,%s,%s,%s)",
        (hunt, name, next(_channels), page, on_solved, sheet))


def _family(hunt, name, *, parent_side=0, mini_sides=(0,), sheet="", mini_page="2"):
    """A parent and its minis, each on the given side; returns the parent's id."""
    parent = _puzzle(hunt, name, on_solved=parent_side, sheet=sheet)
    group = _exec(
        "INSERT INTO tag_group (name, hunt_id, target_puzzle_id, type, category_id, status)"
        " VALUES (%s,%s,%s,%s,%s,'active')",
        (name, hunt, parent, MINIMETA_GROUP_TYPE, next(_channels)))
    for i, side in enumerate(mini_sides):
        mini = _puzzle(hunt, f"{name} mini {i}", page=mini_page, on_solved=side, sheet=sheet)
        _exec("INSERT INTO tags (tag_group_id, puzzle_id, edge_type) VALUES (%s,%s,%s)",
              (group, mini, SUBPUZZLE_EDGE))
    return parent


def _cleanup(guild):
    hunts = "SELECT id FROM hunts WHERE guild_id = %s"
    _exec(f"DELETE FROM tags WHERE puzzle_id IN (SELECT id FROM puzzles WHERE hunt_id IN ({hunts}))",
          (guild,))
    _exec(f"DELETE FROM tag_group WHERE hunt_id IN ({hunts})", (guild,))
    _exec(f"DELETE FROM puzzles WHERE hunt_id IN ({hunts})", (guild,))
    _exec("DELETE FROM hunts WHERE guild_id = %s", (guild,))
    _exec("DELETE FROM guilds WHERE id = %s", (guild,))


def test_the_query_finds_only_parents_with_a_mini_on_the_other_side_in_a_live_tabs_hunt():
    guild = _exec("INSERT INTO guilds (guild_id, guild_name) VALUES (%s, %s)",
                  (GUILD_SNOW, "stranded minis"))
    try:
        tabs = _hunt(guild, "sm tabs")
        together_live = _family(tabs, "together live", parent_side=0, mini_sides=(0, 0))
        together_solved = _family(tabs, "together solved", parent_side=1, mini_sides=(1,))
        left_behind = _family(tabs, "left behind", parent_side=0, mini_sides=(0, 1))   # restart mid-carry
        crossed_alone = _family(tabs, "all away", parent_side=1, mini_sides=(0, 0))    # one row, not two
        no_tab = _family(tabs, "mini with no tab", parent_side=1, mini_sides=(0,), mini_page="")
        files = _family(tabs, "files family", parent_side=0, mini_sides=(1,), sheet="FILE")
        no_solved = _family(_hunt(guild, "sm none", solved_sheet=""), "no solved sheet",
                            parent_side=0, mini_sides=(1,))
        archived = _family(_hunt(guild, "sm old", archived=1), "archived hunt",
                           parent_side=0, mini_sides=(1,))
        found = [row for row in PuzzleJsonDb.get_stranded_mini_parents() if row[0] == tabs]
        assert found == [(tabs, left_behind), (tabs, crossed_alone)]
        every = {parent for _, parent in PuzzleJsonDb.get_stranded_mini_parents()}
        assert not every & {together_live, together_solved, no_tab, files, no_solved, archived}
    finally:
        _cleanup(guild)


def _service():
    from bot.core.puzzle_service import PuzzleService
    return PuzzleService(MagicMock())


async def test_start_up_syncs_each_stranded_family_once_in_its_own_hunt_and_counts_what_moved():
    svc = _service()
    hunts = {10: make_hunt(id=10), 20: make_hunt(id=20)}
    svc.sync_minis_side = AsyncMock(side_effect=[["m1", "m2"], [], ["m3"]])
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        pdb.get_stranded_mini_parents.return_value = [(10, 1), (10, 5), (20, 9), (30, 4)]
        hdb.get_by_attr.side_effect = lambda id: hunts.get(id)     # hunt 30 has gone
        assert await svc.sync_stranded_minis() == 3
    assert [(c.args[0].id, c.args[1]) for c in svc.sync_minis_side.await_args_list] == \
        [(10, 1), (10, 5), (20, 9)]


async def test_start_up_never_raises():
    svc = _service()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb:
        pdb.get_stranded_mini_parents.side_effect = RuntimeError("db down")
        assert await svc.sync_stranded_minis() == 0


async def test_the_check_is_scheduled_once_however_often_the_bot_reconnects():
    from bot.cogs.puzzles import Puzzles
    cog = Puzzles.__new__(Puzzles)
    cog.service = MagicMock()
    cog.service.sync_stranded_minis = AsyncMock(return_value=0)
    # on_ready also schedules the sheet_files start-up sync (sheet engine stage
    # 1), under the same once-per-process rule.
    cog.service.sync_all_sheet_files = AsyncMock(return_value=0)
    cog.service.record_reference_pages = AsyncMock(return_value=0)
    cog.priority_pins = MagicMock(seed=AsyncMock())
    await Puzzles.on_ready(cog)
    await Puzzles.on_ready(cog)          # a gateway reconnect fires it again
    await cog._stranded_minis_task
    await cog._sheet_files_task
    await cog._reference_tabs_task
    await cog._priority_pins_task
    cog.service.sync_stranded_minis.assert_awaited_once()
    cog.service.sync_all_sheet_files.assert_awaited_once()
    cog.service.record_reference_pages.assert_awaited_once()
    cog.priority_pins.seed.assert_awaited_once()
