import asyncio

import pytest
from unittest.mock import AsyncMock, MagicMock

from bot.store.tag_group_category_data import (
    TagGroupCategoryData, ROLE_UNSOLVED, ROLE_SOLVED,
)
from bot.core.discord_channels import SOLVE_DIVIDER
from tests.channel_orders import listen, sent


def test_tag_group_category_defaults():
    row = TagGroupCategoryData(group_id=5, category_id=999)
    assert row.role == ROLE_UNSOLVED
    assert row.seq == 0
    assert row.id == 0


def test_role_constants():
    assert ROLE_UNSOLVED == "unsolved"
    assert ROLE_SOLVED == "solved"


from bot.core import category_layout as layout


@pytest.fixture(autouse=True)
def _fresh_layout_lock(monkeypatch):
    """layout_lock is module-level, and an asyncio.Lock binds to the event loop
    of its first *contended* acquire — but pytest-asyncio gives every test its
    own loop, so a lock contended in one test raises 'bound to a different
    event loop' in the next. Give each test a fresh lock."""
    monkeypatch.setattr(layout, "layout_lock", asyncio.Lock())


@pytest.fixture(autouse=True)
def _no_store_claims(monkeypatch):
    """Stub the lazily-imported bot.store lookups (claim checks, source-category
    resolution) to miss by default so no unit test here touches MySQL; tests
    that care override via _patch_no_claims / their own monkeypatching."""
    import bot.store as store
    for name in ("TagGroupCategoryDb", "HuntCategoryDb"):
        stub = MagicMock()
        stub.get_by_category.return_value = None
        monkeypatch.setattr(store, name, stub)
    for name in ("TagGroupJsonDb", "HuntJsonDb"):
        stub = MagicMock()
        stub.get_by_attr.return_value = None
        monkeypatch.setattr(store, name, stub)


def test_solved_category_name():
    assert layout.solved_category_name("round-1") == "round-1 — solved"


def test_overflow_category_name_unsolved():
    assert layout.overflow_category_name("round-1", "unsolved", 0) == "round-1"
    assert layout.overflow_category_name("round-1", "unsolved", 1) == "round-1 (2)"
    assert layout.overflow_category_name("round-1", "unsolved", 2) == "round-1 (3)"


def test_overflow_category_name_solved():
    assert layout.overflow_category_name("round-1", "solved", 0) == "round-1 — solved"
    assert layout.overflow_category_name("round-1", "solved", 1) == "round-1 — solved (2)"


def test_puzzle_count_excludes_divider():
    div = MagicMock(); div.name = SOLVE_DIVIDER
    a = MagicMock(); a.name = "puz-a"
    b = MagicMock(); b.name = "puz-b"
    cat = MagicMock(); cat.channels = [div, a, b]
    assert layout.puzzle_count(cat) == 2


def test_is_split_false_when_no_rows():
    dao = MagicMock()
    dao.get_for_group.return_value = []
    tag_group = MagicMock(id=5)
    assert layout.is_split(tag_group, dao) is False


def test_is_split_true_when_rows_present():
    dao = MagicMock()
    dao.get_for_group.return_value = [TagGroupCategoryData(group_id=5, category_id=9)]
    tag_group = MagicMock(id=5)
    assert layout.is_split(tag_group, dao) is True


def test_soft_limit_below_hard_cap():
    from bot.core.discord_channels import MAX_CHANNELS_PER_CATEGORY
    assert layout.CATEGORY_SOFT_LIMIT < MAX_CHANNELS_PER_CATEGORY


def test_soft_limit_is_cap_minus_small_fixed_headroom():
    """The headroom is a small fixed number (2: room to delete the solve
    divider and land the new channel), not a large or proportional buffer —
    a hunt server already tends to have a lot of categories, so splitting
    earlier than necessary just means more categories than needed."""
    from bot.core.discord_channels import MAX_CHANNELS_PER_CATEGORY
    assert layout.CATEGORY_SOFT_LIMIT == max(1, MAX_CHANNELS_PER_CATEGORY - 2)


def _split_fixtures(divider_pos=2):
    """Build a guild + a primary category with 1 divider, 2 unsolved (pos<divider)
    and 1 solved (pos>divider) channel."""
    div = MagicMock(); div.name = SOLVE_DIVIDER; div.position = divider_pos
    div.delete = AsyncMock()
    u1 = MagicMock(); u1.name = "u1"; u1.position = 0; u1.edit = AsyncMock()
    u2 = MagicMock(); u2.name = "u2"; u2.position = 1; u2.edit = AsyncMock()
    s1 = MagicMock(); s1.name = "s1"; s1.position = 3; s1.edit = AsyncMock()
    primary = MagicMock(id=100, position=5)
    primary.name = "round-1"
    primary.channels = [u1, div, u2, s1]
    # Same objects: everything in this fixture is a text channel, and split's
    # mover selection reads the text-only view (voice positions live in a
    # separate Discord sorting bucket and must not be compared).
    primary.text_channels = primary.channels
    solved_cat = MagicMock(id=200)
    solved_cat.channels = []
    solved_cat.text_channels = solved_cat.channels
    solved_cat.edit = AsyncMock()
    primary.clone = AsyncMock(return_value=solved_cat)
    guild = listen(MagicMock())
    guild.categories = [primary]
    return guild, primary, solved_cat, div, [u1, u2], [s1]


@pytest.mark.asyncio
async def test_split_group_moves_solved_deletes_divider_writes_rows():
    guild, primary, solved_cat, div, unsolved, solved = _split_fixtures()
    dao = MagicMock()
    dao.get_for_group.return_value = []           # not yet split
    dao.make_row.side_effect = lambda owner_id, category_id, role, seq: TagGroupCategoryData(
        group_id=owner_id, category_id=category_id, role=role, seq=seq)
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    await layout.split_group(guild, tag_group, dao)

    # The solved channel moved into the new solved category; unsolved untouched.
    assert sent(guild) == [([solved[0].id], {solved[0].id: 200})]
    # Divider deleted.
    div.delete.assert_awaited_once()
    # Two rows written: unsolved seq0 -> primary, solved seq0 -> solved_cat.
    assert dao.commit.call_count == 2
    written = [c.args[0] for c in dao.commit.call_args_list]
    roles = {(r.role, r.seq, r.category_id) for r in written}
    assert ("unsolved", 0, 100) in roles
    assert ("solved", 0, 200) in roles


@pytest.mark.asyncio
async def test_split_group_leaves_voice_channels_alone():
    """CategoryChannel.channels includes voice channels, but Discord numbers
    voice positions in a SEPARATE sorting bucket from text — comparing a voice
    position against the divider's text position is meaningless and could drag
    a lobby/voice channel into the '— solved' category. Only text channels are
    mover candidates."""
    guild, primary, solved_cat, div, unsolved, solved = _split_fixtures()
    voice = MagicMock(); voice.name = "lobby"; voice.position = 30   # voice bucket
    voice.edit = AsyncMock()
    primary.channels = primary.channels + [voice]    # in .channels ...
    # ... but NOT in .text_channels (discord.py's text-only view)
    dao = MagicMock()
    dao.get_for_group.return_value = []
    dao.make_row.side_effect = lambda owner_id, category_id, role, seq: TagGroupCategoryData(
        group_id=owner_id, category_id=category_id, role=role, seq=seq)
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    await layout.split_group(guild, tag_group, dao)

    # The voice channel stays in the unsolved category; the solved text channel moves.
    assert sent(guild) == [([solved[0].id], {solved[0].id: 200})]


@pytest.mark.asyncio
async def test_split_group_idempotent_when_already_split():
    guild, primary, solved_cat, div, unsolved, solved = _split_fixtures()
    dao = MagicMock()
    dao.get_for_group.return_value = [TagGroupCategoryData(group_id=5, category_id=100)]
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    await layout.split_group(guild, tag_group, dao)

    primary.clone.assert_not_called()
    dao.commit.assert_not_called()


# ----------------------------------------------------------------- picker/allocation tests

def _cat(cid, position, n_channels, name="round-1"):
    chans = []
    for i in range(n_channels):
        ch = MagicMock(); ch.name = f"p{cid}-{i}"; chans.append(ch)
    cat = MagicMock(id=cid, position=position)
    cat.name = name
    cat.channels = chans
    cat.text_channels = chans
    cat.edit = AsyncMock()
    return cat


@pytest.mark.asyncio
async def test_pick_unsolved_single_with_room_returns_primary():
    primary = _cat(100, 5, n_channels=3)
    guild = MagicMock(); guild.categories = [primary]
    dao = MagicMock(); dao.get_for_group.return_value = []
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    result = await layout.pick_unsolved_category(guild, tag_group, dao)
    assert result is primary
    dao.commit.assert_not_called()


@pytest.mark.asyncio
async def test_pick_unsolved_in_place_group_uses_channel_parent_category():
    # An in-place-converted group stores its target's CHANNEL id in category_id,
    # which isn't in guild.categories. New puzzles must land in that channel's
    # parent category rather than nowhere.
    parent = _cat(100, 5, n_channels=3)
    home_channel = MagicMock(id=555)
    home_channel.category = parent
    guild = MagicMock()
    guild.categories = [parent]                 # 555 is NOT a category
    guild.get_channel.return_value = home_channel
    dao = MagicMock(); dao.get_for_group.return_value = []
    tag_group = MagicMock(id=5, category_id=555, name="Meta")

    result = await layout.pick_unsolved_category(guild, tag_group, dao)
    assert result is parent


@pytest.mark.asyncio
async def test_pick_unsolved_split_picks_lowest_seq_with_room():
    u0 = _cat(100, 5, n_channels=layout.CATEGORY_SOFT_LIMIT)   # full
    u1 = _cat(101, 6, n_channels=3)                            # has room
    guild = MagicMock(); guild.categories = [u0, u1]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(group_id=5, category_id=101, role="unsolved", seq=1),
    ]
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    result = await layout.pick_unsolved_category(guild, tag_group, dao)
    assert result is u1


@pytest.mark.asyncio
async def test_pick_unsolved_allocates_when_all_full():
    u0 = _cat(100, 5, n_channels=layout.CATEGORY_SOFT_LIMIT)   # full
    new_cat = _cat(101, 6, n_channels=0)
    u0.clone = AsyncMock(return_value=new_cat)
    guild = MagicMock(); guild.categories = [u0]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
    ]
    dao.make_row.side_effect = lambda owner_id, category_id, role, seq: TagGroupCategoryData(
        group_id=owner_id, category_id=category_id, role=role, seq=seq)
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    result = await layout.pick_unsolved_category(guild, tag_group, dao)
    assert result is new_cat
    # New row written for unsolved seq=1.
    row = dao.commit.call_args.args[0]
    assert (row.role, row.seq, row.category_id) == ("unsolved", 1, 101)


def _patch_no_claims(monkeypatch):
    """Make the lazy bot.store claim lookups all miss (nothing claims any
    category). Returns the four mocks for per-test overrides."""
    import bot.store as store
    tgc = MagicMock(); tgc.get_by_category.return_value = None
    hc = MagicMock(); hc.get_by_category.return_value = None
    tgj = MagicMock(); tgj.get_by_attr.return_value = None
    hj = MagicMock(); hj.get_by_attr.return_value = None
    monkeypatch.setattr(store, "TagGroupCategoryDb", tgc)
    monkeypatch.setattr(store, "HuntCategoryDb", hc)
    monkeypatch.setattr(store, "TagGroupJsonDb", tgj)
    monkeypatch.setattr(store, "HuntJsonDb", hj)
    return tgc, hc, tgj, hj


@pytest.mark.asyncio
async def test_allocate_does_not_adopt_foreign_category_by_name(monkeypatch):
    """A guild category that merely SHARES the computed overflow name (e.g. a
    round literally named 'round-1 (2)' created before round 'round-1' ever
    overflowed) must not be adopted: adoption commits a join row claiming it,
    and delete_round would later delete the foreign round's channels. A fresh
    clone is created instead — Discord permits duplicate category names."""
    _, _, tgj, _ = _patch_no_claims(monkeypatch)
    foreign_round = MagicMock(id=77)
    tgj.get_by_attr.return_value = foreign_round      # 'round-1 (2)' is another round's home

    u0 = _cat(100, 5, n_channels=layout.CATEGORY_SOFT_LIMIT)   # full
    foreign = _cat(300, 9, n_channels=2, name="round-1 (2)")
    new_cat = _cat(101, 6, n_channels=0)
    u0.clone = AsyncMock(return_value=new_cat)
    guild = MagicMock(); guild.categories = [u0, foreign]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
    ]
    dao.make_row.side_effect = lambda owner_id, category_id, role, seq: TagGroupCategoryData(
        group_id=owner_id, category_id=category_id, role=role, seq=seq)
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    result = await layout.pick_unsolved_category(guild, tag_group, dao)

    assert result is new_cat
    u0.clone.assert_awaited_once()
    row = dao.commit.call_args.args[0]
    assert row.category_id == 101                     # never the foreign 300


@pytest.mark.asyncio
async def test_allocate_still_adopts_unclaimed_same_name_category(monkeypatch):
    """Crash-resume: a same-name category claimed by NOBODY (our own clone from
    a run that died before committing the row) is still adopted, not re-cloned."""
    _patch_no_claims(monkeypatch)

    u0 = _cat(100, 5, n_channels=layout.CATEGORY_SOFT_LIMIT)   # full
    orphan = _cat(300, 9, n_channels=0, name="round-1 (2)")
    u0.clone = AsyncMock()
    guild = MagicMock(); guild.categories = [u0, orphan]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
    ]
    dao.make_row.side_effect = lambda owner_id, category_id, role, seq: TagGroupCategoryData(
        group_id=owner_id, category_id=category_id, role=role, seq=seq)
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    result = await layout.pick_unsolved_category(guild, tag_group, dao)

    assert result is orphan
    u0.clone.assert_not_awaited()
    row = dao.commit.call_args.args[0]
    assert row.category_id == 300


@pytest.mark.asyncio
async def test_split_group_does_not_adopt_claimed_solved_category(monkeypatch):
    """Same ownership rule at split time: an existing 'round-1 — solved'
    category owned by another group's join row is not reused as this group's
    solved category."""
    tgc, _, _, _ = _patch_no_claims(monkeypatch)
    guild, primary, solved_cat, div, unsolved, solved = _split_fixtures()
    foreign_solved = MagicMock(id=999)
    foreign_solved.name = layout.solved_category_name("round-1")
    guild.categories = [primary, foreign_solved]
    tgc.get_by_category.side_effect = lambda cid: (
        TagGroupCategoryData(group_id=88, category_id=999, role="solved", seq=0)
        if cid == 999 else None)

    dao = MagicMock()
    dao.get_for_group.return_value = []
    dao.make_row.side_effect = lambda owner_id, category_id, role, seq: TagGroupCategoryData(
        group_id=owner_id, category_id=category_id, role=role, seq=seq)
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    await layout.split_group(guild, tag_group, dao)

    primary.clone.assert_awaited_once()               # fresh clone, no adoption
    written = {(r.role, r.category_id) for r in
               (c.args[0] for c in dao.commit.call_args_list)}
    assert ("solved", 200) in written                 # the clone (id 200)
    assert ("solved", 999) not in written             # never the foreign one


@pytest.mark.asyncio
async def test_pick_unsolved_reuses_primary_when_split_alone_frees_enough_room(monkeypatch):
    """A single (not yet split) category crossing the soft limit splits into
    unsolved/solved — it must NOT also allocate a numbered overflow category
    if moving the solved channels out already leaves the primary with room."""
    monkeypatch.setattr(layout, "CATEGORY_SOFT_LIMIT", 2)
    div = MagicMock(); div.name = SOLVE_DIVIDER; div.position = 3
    u1 = MagicMock(); u1.name = "u1"; u1.position = 0
    s1 = MagicMock(); s1.name = "s1"; s1.position = 4
    s2 = MagicMock(); s2.name = "s2"; s2.position = 5
    primary = MagicMock(id=100, position=5)
    primary.name = "round-1"
    primary.channels = [u1, div, s1, s2]   # 3 puzzles total -> crosses limit of 2
    primary.text_channels = primary.channels   # same list: all text, stays in sync
    solved_cat = MagicMock(id=200)
    solved_cat.channels = []
    solved_cat.text_channels = solved_cat.channels
    solved_cat.edit = AsyncMock()
    primary.clone = AsyncMock(return_value=solved_cat)

    # MagicMocks don't simulate Discord's own effect of a category move/delete
    # on the category's live .channels list, so reproduce it: moving/deleting
    # a channel removes it from primary (and, for a move, appends it to its
    # new home) exactly as the real guild cache would after a successful edit.
    async def _move(_guild_id, payload, **_):
        for ch in [c for c in (s1, s2) for e in payload
                   if e["id"] == c.id and e.get("parent_id") == 200]:
            primary.channels.remove(ch)
            solved_cat.channels.append(ch)
    div.delete = AsyncMock(side_effect=lambda **kw: primary.channels.remove(div))

    guild = listen(MagicMock(), fails=_move); guild.categories = [primary]
    dao = MagicMock()
    dao.get_for_group.side_effect = [
        [],  # pick_unsolved_category's initial not-split check
        [],  # split_group's fast-path already-split check
        [],  # split_group's TOCTOU re-check under the lock
        [TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0)],  # post-split
    ]
    dao.make_row.side_effect = lambda owner_id, category_id, role, seq: TagGroupCategoryData(
        group_id=owner_id, category_id=category_id, role=role, seq=seq)
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    result = await layout.pick_unsolved_category(guild, tag_group, dao)

    assert result is primary                      # reused, not a numbered overflow
    assert primary.channels == [u1]                # solved + divider left; unsolved untouched
    primary.clone.assert_awaited_once()            # only the solved-category clone from splitting


def test_group_id_for_category_uses_dao_row():
    dao = MagicMock()
    dao.get_by_category.return_value = TagGroupCategoryData(
        group_id=42, category_id=200, role="solved", seq=0)
    assert layout.group_id_for_category(200, dao) == 42


def test_group_id_for_category_none_when_unknown():
    dao = MagicMock()
    dao.get_by_category.return_value = None
    assert layout.group_id_for_category(999, dao) is None


def test_group_id_for_category_works_with_hunt_rows():
    """The duck-typed DAO contract must hold for BOTH join tables:
    HuntCategoryData stores its owner as hunt_id, but generic code reads
    row.group_id — the hunt row has to answer to it too."""
    from bot.store.hunt_category_data import HuntCategoryData
    dao = MagicMock()
    dao.get_by_category.return_value = HuntCategoryData(
        hunt_id=7, category_id=300, role="solved", seq=0)
    assert layout.group_id_for_category(300, dao) == 7


@pytest.mark.asyncio
async def test_move_channel_to_solved_moves_into_solved_category():
    solved_cat = _cat(200, 6, n_channels=0)
    guild = listen(MagicMock()); guild.categories = [solved_cat]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(group_id=5, category_id=200, role="solved", seq=0),
    ]
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")
    source = MagicMock(id=100)
    channel = MagicMock(); channel.category = source; channel.edit = AsyncMock()

    returned_source = await layout.move_channel_to_solved(guild, tag_group, dao, channel)
    assert sent(guild) == [([channel.id], {channel.id: 200})]
    assert returned_source is source


@pytest.mark.asyncio
async def test_move_channel_to_solved_appends_after_existing_channels():
    """Regression: a channel moved without a position keeps its OLD absolute
    position number, and can land above an existing one (e.g. the round's own
    target puzzle) instead of after it."""
    target_puzzle = MagicMock(); target_puzzle.name = "target"; target_puzzle.position = 0
    other = MagicMock(); other.name = "other"; other.position = 1
    solved_cat = MagicMock(id=200, position=6)
    solved_cat.name = "round-1 — solved"
    solved_cat.channels = [target_puzzle, other]   # already there before the move
    solved_cat.text_channels = solved_cat.channels
    solved_cat.edit = AsyncMock()
    guild = listen(MagicMock()); guild.categories = [solved_cat]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(group_id=5, category_id=200, role="solved", seq=0),
    ]
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")
    source = MagicMock(id=100)
    # A stale, unrelated LOW position from the channel's previous (unsolved)
    # category — if this leaked through unchanged, it would land above
    # target_puzzle (position 0) instead of after it.
    channel = MagicMock(position=0); channel.category = source; channel.edit = AsyncMock()

    await layout.move_channel_to_solved(guild, tag_group, dao, channel)

    assert sent(guild) == [
        ([target_puzzle.id, other.id, channel.id], {channel.id: 200})]


@pytest.mark.asyncio
async def test_move_channel_to_solved_noop_if_already_there():
    solved_cat = _cat(200, 6, n_channels=0)
    guild = listen(MagicMock()); guild.categories = [solved_cat]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=200, role="solved", seq=0),
    ]
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")
    channel = MagicMock(); channel.category = solved_cat; channel.edit = AsyncMock()

    returned = await layout.move_channel_to_solved(guild, tag_group, dao, channel)
    assert sent(guild) == []
    assert returned is None


@pytest.mark.asyncio
async def test_move_channel_to_unsolved_appends_after_existing_channels():
    """Same explicit-position requirement as move_channel_to_solved: a stale
    absolute position from the channel's old category must not land it above
    an existing channel (e.g. the round's own target puzzle) in the new one."""
    target_puzzle = MagicMock(); target_puzzle.name = "target"; target_puzzle.position = 0
    unsolved_cat = MagicMock(id=100, position=5)
    unsolved_cat.name = "round-1"
    unsolved_cat.channels = [target_puzzle]
    unsolved_cat.text_channels = unsolved_cat.channels
    unsolved_cat.edit = AsyncMock()
    guild = listen(MagicMock()); guild.categories = [unsolved_cat]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(group_id=5, category_id=200, role="solved", seq=0),
    ]
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")
    source = MagicMock(id=200)
    channel = MagicMock(position=0); channel.category = source; channel.edit = AsyncMock()

    await layout.move_channel_to_unsolved(guild, tag_group, dao, channel)

    assert sent(guild) == [([target_puzzle.id, channel.id], {channel.id: 100})]


@pytest.mark.asyncio
async def test_allocate_rechecks_category_ceiling_under_the_lock():
    """Two concurrent allocations at 49 guild categories must not both pass the
    MAX_CATEGORIES gate: the check has to run inside layout_lock so the loser
    raises the structured no_category_space error callers map to a friendly
    message, not a raw HTTPException from Discord's cap."""
    from bot.core.discord_channels import MAX_CATEGORIES
    u0 = _cat(100, 5, n_channels=layout.CATEGORY_SOFT_LIMIT)   # full
    u0.clone = AsyncMock()
    guild = MagicMock(); guild.categories = [u0]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
    ]
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    async with layout.layout_lock:
        task = asyncio.ensure_future(
            layout.pick_unsolved_category(guild, tag_group, dao))
        await asyncio.sleep(0)                      # run allocation up to the lock
        guild.categories = [u0] * MAX_CATEGORIES    # a rival filled the guild
    with pytest.raises(RuntimeError, match="no_category_space"):
        await task
    u0.clone.assert_not_awaited()


@pytest.mark.asyncio
async def test_move_channel_to_owner_legacy_destination_cleans_vacated_source(monkeypatch):
    """Moving a channel into a NOT-split owner (legacy divider layout) still
    vacates its previous category — if that source was an overflow category
    (of either table), it must be reclaimed just like the split-destination
    branch does."""
    other = MagicMock(); other.name = "general"; other.position = 3
    primary = MagicMock(id=500)
    primary.channels = [other]
    guild = listen(MagicMock()); guild.categories = [primary]
    owner = MagicMock(id=5, category_id=500, name="General")
    dao = MagicMock(); dao.get_for_group.return_value = []
    source_cat = MagicMock(id=201)
    channel = MagicMock(); channel.category_id = 999; channel.category = source_cat
    channel.edit = AsyncMock()
    trigger = MagicMock()
    monkeypatch.setattr(layout, "maybe_consolidate_category", trigger, raising=False)

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, False)

    assert result is True
    trigger.assert_called_once_with(guild, source_cat)


# ----------------------------------------------------------------- consolidation

def _filled_cat(cid, pos, n, name="round-1"):
    """A category whose channels carry real positions and async edit/delete."""
    cat = _cat(cid, pos, n_channels=n, name=name)
    for i, ch in enumerate(cat.channels):
        ch.position = i
        ch.edit = AsyncMock()
    cat.text_channels = cat.channels
    cat.delete = AsyncMock()
    return cat


def _dao_with_rows(rows):
    """A dao over a mutable row list: get_for_group re-reads it, delete removes
    by row id — so consolidate's re-read-after-acting loop sees real state."""
    store = list(rows)
    dao = MagicMock()
    dao.get_for_group.side_effect = lambda gid: list(store)
    dao.delete.side_effect = lambda rid: store.remove(
        next(r for r in store if r.id == rid))
    return dao, store


@pytest.mark.asyncio
async def test_consolidate_folds_top_overflow_into_lower(monkeypatch):
    """Enough aggregate free space (with margin): the highest-seq overflow's
    channels move into the lower category with explicit positions, and the
    emptied category + its row are deleted. Nothing is ever renamed (loose
    seq — Discord's name bucket is 2 edits / 10 min per channel)."""
    monkeypatch.setattr(layout, "CATEGORY_SOFT_LIMIT", 8)
    u0 = _filled_cat(100, 5, n=2)
    u1 = _filled_cat(101, 6, n=2)          # movers=2 <= free(6) - margin(4)
    guild = listen(MagicMock()); guild.categories = [u0, u1]
    dao, store = _dao_with_rows([
        TagGroupCategoryData(id=1, group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(id=2, group_id=5, category_id=101, role="unsolved", seq=1),
    ])

    await layout.consolidate(guild, 5, dao)

    m1, m2 = u1.channels
    there = [ch.id for ch in u0.channels]
    assert sent(guild) == [(there + [m1.id], {m1.id: 100}),
                           (there + [m1.id, m2.id], {m2.id: 100})]
    u1.delete.assert_awaited_once()
    assert [r.id for r in store] == [1]    # only the seq=0 row survives
    u0.edit.assert_not_called()            # no rename, no reposition of survivors


@pytest.mark.asyncio
async def test_consolidate_respects_margin(monkeypatch):
    """movers > free - CONSOLIDATE_MARGIN: folding now would sit too close to
    the split threshold and oscillate — leave the overflow alone."""
    monkeypatch.setattr(layout, "CATEGORY_SOFT_LIMIT", 8)
    u0 = _filled_cat(100, 5, n=6)          # free = 2
    u1 = _filled_cat(101, 6, n=2)          # movers=2 > free(2) - margin(1) -> would leave 0 free
    guild = listen(MagicMock()); guild.categories = [u0, u1]
    dao, store = _dao_with_rows([
        TagGroupCategoryData(id=1, group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(id=2, group_id=5, category_id=101, role="unsolved", seq=1),
    ])

    await layout.consolidate(guild, 5, dao)

    assert sent(guild) == []
    u1.delete.assert_not_awaited()
    assert len(store) == 2


@pytest.mark.asyncio
async def test_consolidate_always_reclaims_empty_overflow(monkeypatch):
    """An EMPTY seq>=1 category is reclaimed unconditionally — no margin gate."""
    monkeypatch.setattr(layout, "CATEGORY_SOFT_LIMIT", 8)
    u0 = _filled_cat(100, 5, n=7)          # nearly full: free(1) < margin
    u1 = _filled_cat(101, 6, n=0)          # empty overflow
    guild = MagicMock(); guild.categories = [u0, u1]
    dao, store = _dao_with_rows([
        TagGroupCategoryData(id=1, group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(id=2, group_id=5, category_id=101, role="unsolved", seq=1),
    ])

    await layout.consolidate(guild, 5, dao)

    u1.delete.assert_awaited_once()
    assert [r.id for r in store] == [1]


@pytest.mark.asyncio
async def test_consolidate_reaps_dangling_rows():
    """A row whose category no longer resolves (out-of-band delete, crashed
    cleanup) is dropped — previously these accumulated forever."""
    u0 = _filled_cat(100, 5, n=2)
    guild = MagicMock(); guild.categories = [u0]      # 101 is GONE
    dao, store = _dao_with_rows([
        TagGroupCategoryData(id=1, group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(id=2, group_id=5, category_id=101, role="unsolved", seq=1),
    ])

    await layout.consolidate(guild, 5, dao)

    assert [r.id for r in store] == [1]


@pytest.mark.asyncio
async def test_consolidate_never_touches_seq0(monkeypatch):
    """seq=0 rows are structural (category_id home, clone template, unsuffixed
    name) — consolidation must only ever delete seq>=1 rows/categories."""
    monkeypatch.setattr(layout, "CATEGORY_SOFT_LIMIT", 8)
    u0 = _filled_cat(100, 5, n=0)          # empty, but PRIMARY
    s0 = _filled_cat(200, 6, n=0)          # empty, but solved seq=0
    guild = MagicMock(); guild.categories = [u0, s0]
    dao, store = _dao_with_rows([
        TagGroupCategoryData(id=1, group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(id=2, group_id=5, category_id=200, role="solved", seq=0),
    ])
    monkeypatch.setattr(layout, "_maybe_unsplit", AsyncMock(), raising=False)

    await layout.consolidate(guild, 5, dao)

    u0.delete.assert_not_awaited()
    s0.delete.assert_not_awaited()
    assert len(store) == 2


@pytest.mark.asyncio
async def test_consolidate_unsolved_before_solved(monkeypatch):
    """Unsolved-side folds run before solved-side ones (unsolved is the side
    normal play keeps changing; do it first so solved work isn't wasted)."""
    monkeypatch.setattr(layout, "CATEGORY_SOFT_LIMIT", 8)
    order = []
    u0 = _filled_cat(100, 5, n=0); u1 = _filled_cat(101, 6, n=0)
    s0 = _filled_cat(200, 7, n=0); s1 = _filled_cat(201, 8, n=0)
    u1.delete = AsyncMock(side_effect=lambda **kw: order.append("unsolved"))
    s1.delete = AsyncMock(side_effect=lambda **kw: order.append("solved"))
    guild = MagicMock(); guild.categories = [u0, u1, s0, s1]
    dao, store = _dao_with_rows([
        TagGroupCategoryData(id=1, group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(id=2, group_id=5, category_id=101, role="unsolved", seq=1),
        TagGroupCategoryData(id=3, group_id=5, category_id=200, role="solved", seq=0),
        TagGroupCategoryData(id=4, group_id=5, category_id=201, role="solved", seq=1),
    ])
    # This test asserts fold ordering only; the post-fold state is a valid
    # un-split candidate, which has its own tests below.
    monkeypatch.setattr(layout, "_maybe_unsplit", AsyncMock(), raising=False)

    await layout.consolidate(guild, 5, dao)

    assert order == ["unsolved", "solved"]


@pytest.mark.asyncio
async def test_consolidate_tracks_capacity_across_moves_in_one_run(monkeypatch):
    """The guild cache does NOT reflect this run's own moves (it updates on
    gateway events) — consolidate must track what it already added to each
    target, or two successive folds could overfill one category."""
    monkeypatch.setattr(layout, "CATEGORY_SOFT_LIMIT", 8)
    u0 = _filled_cat(100, 5, n=4)          # cached free = 4
    u1 = _filled_cat(101, 6, n=3)
    u2 = _filled_cat(102, 7, n=2)
    guild = listen(MagicMock()); guild.categories = [u0, u1, u2]
    dao, store = _dao_with_rows([
        TagGroupCategoryData(id=1, group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(id=2, group_id=5, category_id=101, role="unsolved", seq=1),
        TagGroupCategoryData(id=3, group_id=5, category_id=102, role="unsolved", seq=2),
    ])

    await layout.consolidate(guild, 5, dao)

    # Fold #1 (seq=2, movers=2) lands in u0 (cached 4). After it, u0 effectively
    # holds 6 via the `added` tracker: fold #2 (seq=1, movers=3) sees free =
    # 8-6 = 2, and 3 > 2 - margin(1) -> must NOT fold (proves capacity tracking;
    # without `added`, cached free would be 4 and it would wrongly fold).
    u2.delete.assert_awaited_once()
    u1.delete.assert_not_awaited()
    assert {r.id for r in store} == {1, 2}
    # And the fold-#1 movers landed after u0's cached channels, in order.
    m1, m2 = u2.channels
    there = [ch.id for ch in u0.channels]
    assert sent(guild) == [(there + [m1.id], {m1.id: 100}),
                           (there + [m1.id, m2.id], {m2.id: 100})]


# ----------------------------------------------------------------- triggers

@pytest.mark.asyncio
async def test_maybe_consolidate_schedules_background_run(monkeypatch):
    """Eager detection, background execution: with overflow rows present, a
    consolidate task is spawned (callers never block a solve / web request on
    channel moves)."""
    ran = AsyncMock()
    monkeypatch.setattr(layout, "consolidate", ran)
    guild = MagicMock()
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(id=1, group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(id=2, group_id=5, category_id=101, role="unsolved", seq=1),
    ]

    task = layout.maybe_consolidate(guild, 5, dao)

    assert task is not None
    await task
    ran.assert_awaited_once_with(guild, 5, dao)


def test_maybe_consolidate_skips_legacy_owner():
    dao = MagicMock(); dao.get_for_group.return_value = []
    assert layout.maybe_consolidate(MagicMock(), 5, dao) is None


def test_maybe_consolidate_skips_fully_folded_fat_owner(monkeypatch):
    """1+1 seq=0 rows but too big to un-split: nothing consolidate could do —
    don't even spawn the task."""
    monkeypatch.setattr(layout, "CATEGORY_SOFT_LIMIT", 8)
    u0 = _filled_cat(100, 5, n=5)
    s0 = _filled_cat(200, 6, n=2)          # 5+2+1 = 8 > 8-1
    guild = MagicMock(); guild.categories = [u0, s0]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(id=1, group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(id=2, group_id=5, category_id=200, role="solved", seq=0),
    ]
    assert layout.maybe_consolidate(guild, 5, dao) is None


@pytest.mark.asyncio
async def test_maybe_consolidate_category_resolves_owning_table(monkeypatch):
    """A vacated source category can belong to EITHER join table — the trigger
    resolves the owning table itself and schedules for that owner."""
    import bot.store as store
    from bot.store.hunt_category_data import HuntCategoryData
    ran = AsyncMock()
    monkeypatch.setattr(layout, "consolidate", ran)
    source = MagicMock(id=201)
    guild = MagicMock()
    hunt_row = HuntCategoryData(id=9, hunt_id=7, category_id=201, role="solved", seq=1)
    tgc = MagicMock(); tgc.get_by_category.return_value = None
    hc = MagicMock(); hc.get_by_category.return_value = hunt_row
    hc.get_for_group.return_value = [hunt_row]      # seq>=1 -> candidate
    monkeypatch.setattr(store, "TagGroupCategoryDb", tgc)
    monkeypatch.setattr(store, "HuntCategoryDb", hc)

    task = layout.maybe_consolidate_category(guild, source)

    assert task is not None
    await task
    ran.assert_awaited_once_with(guild, 7, hc)


def test_maybe_consolidate_category_noop_when_untracked(monkeypatch):
    import bot.store as store
    tgc = MagicMock(); tgc.get_by_category.return_value = None
    hc = MagicMock(); hc.get_by_category.return_value = None
    monkeypatch.setattr(store, "TagGroupCategoryDb", tgc)
    monkeypatch.setattr(store, "HuntCategoryDb", hc)
    assert layout.maybe_consolidate_category(MagicMock(), MagicMock(id=300)) is None


# ----------------------------------------------------------------- un-split

def _unsplit_fixture(monkeypatch, n_unsolved=3, n_solved=2, divider_reaches_cache=True):
    """Owner split into exactly u0/s0 (seq=0 each). get_or_create_channel is
    patched: it 'creates' the divider and (by default) makes it appear in
    u0's cached channel list, the way the gateway event would."""
    monkeypatch.setattr(layout, "CATEGORY_SOFT_LIMIT", 10)
    u0 = _filled_cat(100, 5, n=n_unsolved)
    s0 = _filled_cat(200, 6, n=n_solved, name="round-1 — solved")
    guild = MagicMock(); guild.categories = [u0, s0]
    dao, store = _dao_with_rows([
        TagGroupCategoryData(id=1, group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(id=2, group_id=5, category_id=200, role="solved", seq=0),
    ])
    dao.delete_for_group.side_effect = lambda gid: store.clear()

    divider = MagicMock(); divider.name = SOLVE_DIVIDER
    divider.position = n_unsolved          # lands after the unsolved block

    async def _fake_get_or_create(guild, category, channel_name, channel_type, **kw):
        if divider_reaches_cache:
            category.channels.append(divider)
        return divider, True

    goc = AsyncMock(side_effect=_fake_get_or_create)
    monkeypatch.setattr(layout, "get_or_create_channel", goc)
    guild.id = 42
    guild._state.http.bulk_channel_update = AsyncMock()
    # Don't really sleep while polling for the cache in the timeout test.
    monkeypatch.setattr(layout, "_DIVIDER_WAIT_TRIES", 3)
    monkeypatch.setattr(layout, "_DIVIDER_WAIT_DELAY", 0)
    return guild, u0, s0, dao, store, divider, goc


@pytest.mark.asyncio
async def test_unsplit_merges_solved_back_under_divider(monkeypatch):
    """Both sides at seq=0 and small enough: recreate the divider at the bottom
    of the unsolved category, move the solved channels below it, delete the
    solved category, and delete the rows LAST.

    The move is bulk position updates scoped to the unsolved category (one per
    incoming channel), built
    from a single snapshot of its order: per-channel edit(position=...) calls
    each renumber the whole guild from the cache, which goes stale between
    calls, so later movers landed above the divider / above general (live bug
    2026-11-23)."""
    guild, u0, s0, dao, store, divider, goc = _unsplit_fixture(monkeypatch)
    for i, ch in enumerate(u0.channels):
        ch.id = 1000 + i
    # Unsolved channels out of list order by position, to prove we sort.
    u0.channels[0].position, u0.channels[2].position = 2, 0
    s0.channels[0].id, s0.channels[1].id = 2000, 2001
    s0.channels[0].position, s0.channels[1].position = 7, 3   # 2001 comes first
    divider.id = 999

    await layout.consolidate(guild, 5, dao)

    goc.assert_awaited_once_with(
        guild=guild, category=u0, channel_name=SOLVE_DIVIDER,
        channel_type="text", position=3)    # 1 + max position (2) in u0
    # Changed 2026-12-26: this used to expect ONE request naming both solved
    # channels' new parent, which is the request Discord refuses (code 40009,
    # one parent change per request; seen on the test server). Same final
    # positions, same order, still worked out from one snapshot: now one
    # request per incoming channel.
    calls = guild._state.http.bulk_channel_update.await_args_list
    assert [c.args[0] for c in calls] == [42, 42]
    staying = [
        {"id": 1002, "position": 0},
        {"id": 1001, "position": 1},
        {"id": 1000, "position": 2},
        {"id": 999, "position": 3},                      # divider
    ]
    assert [c.args[1] for c in calls] == [
        staying + [{"id": 2001, "position": 4, "parent_id": 100}],   # solved, original order
        staying + [{"id": 2001, "position": 4},
                   {"id": 2000, "position": 5, "parent_id": 100}],
    ]
    for ch in s0.channels:
        ch.edit.assert_not_awaited()
    s0.delete.assert_awaited_once()
    dao.delete_for_group.assert_called_once_with(5)
    assert store == []                     # owner is single-category again


@pytest.mark.asyncio
async def test_unsplit_blocked_when_total_exceeds_margin(monkeypatch):
    """unsolved + solved + divider must fit under SOFT_LIMIT - margin, or the
    next few creates would just re-split — leave the split alone."""
    guild, u0, s0, dao, store, divider, goc = _unsplit_fixture(
        monkeypatch, n_unsolved=6, n_solved=3)   # 6+3+1=10 > 10-1

    await layout.consolidate(guild, 5, dao)

    goc.assert_not_awaited()
    s0.delete.assert_not_awaited()
    assert len(store) == 2


@pytest.mark.asyncio
async def test_unsplit_blocked_while_overflow_rows_remain(monkeypatch):
    """Un-split only from the fully-folded position: one row per role."""
    guild, u0, s0, dao, store, divider, goc = _unsplit_fixture(
        monkeypatch, n_unsolved=1, n_solved=1)
    u1 = _filled_cat(101, 7, n=9)          # margin-blocked: 9 > free(9) - 1
    guild.categories.append(u1)
    store.append(TagGroupCategoryData(
        id=3, group_id=5, category_id=101, role="unsolved", seq=1))

    await layout.consolidate(guild, 5, dao)

    goc.assert_not_awaited()
    s0.delete.assert_not_awaited()
    assert len(store) == 3


@pytest.mark.asyncio
async def test_unsplit_aborts_when_divider_never_reaches_cache(monkeypatch):
    """Moves compute positions from the guild cache; if the created divider
    never shows up there, a bulk renumber could land solved channels ABOVE it.
    Abort instead — split state is kept (an extra divider in a split category
    is inert) and the next trigger retries."""
    guild, u0, s0, dao, store, divider, goc = _unsplit_fixture(
        monkeypatch, divider_reaches_cache=False)

    await layout.consolidate(guild, 5, dao)

    goc.assert_awaited_once()
    guild._state.http.bulk_channel_update.assert_not_awaited()
    s0.delete.assert_not_awaited()
    assert len(store) == 2                 # rows survive -> resumable


@pytest.mark.asyncio
async def test_unsplit_completes_when_solved_category_gone(monkeypatch):
    """A dangling solved seq=0 row (category deleted out-of-band) still
    finishes the un-split: divider recreated, rows dropped, nothing to move."""
    guild, u0, s0, dao, store, divider, goc = _unsplit_fixture(monkeypatch)
    guild.categories.remove(s0)            # solved category vanished

    await layout.consolidate(guild, 5, dao)

    goc.assert_awaited_once()
    s0.delete.assert_not_awaited()
    dao.delete_for_group.assert_called_once_with(5)
    assert store == []


# ----------------------------------------------------------------- teardown tests

@pytest.fixture
def nothing_in_use(monkeypatch):
    """What the teardown reads: no channel is a puzzle's or a group's chat."""
    import bot.store as store
    monkeypatch.setattr(store, "PuzzleJsonDb", MagicMock(get_solved_by_channel_ids=lambda ids: {}))
    monkeypatch.setattr(store, "TagGroupJsonDb", MagicMock(get_chat_owners=lambda ids: {}))


@pytest.mark.asyncio
async def test_delete_group_categories_removes_all_and_rows():
    primary = _cat(100, 5, n_channels=0); primary.delete = AsyncMock()
    solved = _cat(200, 6, n_channels=0); solved.delete = AsyncMock()
    overflow = _cat(201, 7, n_channels=0); overflow.delete = AsyncMock()
    guild = MagicMock(); guild.categories = [primary, solved, overflow]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
        TagGroupCategoryData(group_id=5, category_id=200, role="solved", seq=0),
        TagGroupCategoryData(group_id=5, category_id=201, role="solved", seq=1),
    ]
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    result = await layout.delete_group_categories(guild, tag_group, dao)

    assert result is True
    primary.delete.assert_awaited_once()
    solved.delete.assert_awaited_once()
    overflow.delete.assert_awaited_once()
    dao.delete_for_group.assert_called_once_with(5)


@pytest.mark.asyncio
async def test_delete_group_categories_single_state_uses_legacy_only():
    # No join rows → returns False so the caller runs its legacy single-category path.
    guild = MagicMock(); guild.categories = []
    dao = MagicMock(); dao.get_for_group.return_value = []
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")
    assert await layout.delete_group_categories(guild, tag_group, dao) is False


@pytest.mark.asyncio
async def test_delete_group_categories_deletes_child_channels(nothing_in_use):
    primary = _cat(100, 5, n_channels=2); primary.delete = AsyncMock()
    for ch in primary.channels:
        ch.delete = AsyncMock()
    guild = MagicMock(); guild.categories = [primary]
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
    ]
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")

    await layout.delete_group_categories(guild, tag_group, dao)
    for ch in primary.channels:
        ch.delete.assert_awaited_once()
    primary.delete.assert_awaited_once()


@pytest.mark.asyncio
async def test_allocate_raises_when_no_category_budget():
    from bot.core.discord_channels import MAX_CATEGORIES
    u0 = _cat(100, 5, n_channels=layout.CATEGORY_SOFT_LIMIT)
    guild = MagicMock()
    guild.categories = [u0] * MAX_CATEGORIES   # at the ceiling
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
    ]
    tag_group = MagicMock(id=5, category_id=100, name="Round 1")
    with pytest.raises(RuntimeError, match="no_category_space"):
        await layout.pick_unsolved_category(guild, tag_group, dao)


# --------------------------------------------------------------- primary_category
def test_primary_category_resolves_category_home():
    """A channel-layout group's category_id IS a Discord category -> resolved."""
    cat = MagicMock(id=999)
    guild = MagicMock(categories=[cat])
    tag_group = MagicMock(category_id=999)
    assert layout.primary_category(guild, tag_group) is cat


def test_primary_category_none_for_non_category_home():
    """Group/in-place homes store a non-category channel id, which is not
    among guild.categories -> None (the caller then skips category placement)."""
    cat = MagicMock(id=999)
    guild = MagicMock(categories=[cat])
    tag_group = MagicMock(category_id=12345)  # a text/puzzle channel id
    assert layout.primary_category(guild, tag_group) is None


def test_primary_category_none_for_unset_home():
    """A channel-less group (category_id == 0) -> None."""
    guild = MagicMock(categories=[MagicMock(id=999)])
    assert layout.primary_category(guild, MagicMock(category_id=0)) is None


# ----------------------------------------------------------------- move_channel_to_owner
#
# move_channel_to_owner(guild, owner, dao, channel, solved) is generic over any
# owner (tag_group OR hunt) — used when a puzzle's channel must move to a
# DIFFERENT owner entirely (e.g. delete_round's keep_puzzles relocation, either
# into a sibling group or the hunt's own general container), as opposed to
# move_channel_to_solved/_unsolved's same-owner solve/unsolve reposition.

@pytest.mark.asyncio
async def test_move_channel_to_owner_no_category_returns_false():
    guild = MagicMock()
    guild.categories = []
    owner = MagicMock(id=5, category_id=0, name="General")
    dao = MagicMock()
    dao.get_for_group.return_value = []
    channel = MagicMock()
    channel.edit = AsyncMock()

    assert await layout.move_channel_to_owner(guild, owner, dao, channel, False) is False
    channel.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_move_channel_to_owner_already_in_place_returns_true_without_edit():
    primary = MagicMock(id=100)
    primary.channels = []
    guild = MagicMock(); guild.categories = [primary]
    owner = MagicMock(id=5, category_id=100, name="General")
    dao = MagicMock(); dao.get_for_group.return_value = []
    channel = MagicMock(); channel.category_id = 100
    channel.edit = AsyncMock()

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, False)

    assert result is True
    channel.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_move_channel_to_owner_not_split_unsolved_positions_above_divider():
    div = MagicMock(); div.name = SOLVE_DIVIDER; div.position = 5
    other = MagicMock(); other.name = "general"; other.position = 0
    primary = MagicMock(id=500)
    primary.channels = [div, other]
    primary.text_channels = primary.channels
    guild = listen(MagicMock()); guild.categories = [primary]
    owner = MagicMock(id=5, category_id=500, name="General")
    dao = MagicMock(); dao.get_for_group.return_value = []
    channel = MagicMock(); channel.category_id = 999
    channel.edit = AsyncMock()

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, False)

    assert result is True
    assert sent(guild) == [([other.id, channel.id, div.id], {channel.id: 500})]


@pytest.mark.asyncio
async def test_move_channel_to_owner_not_split_solved_positions_after_divider():
    div = MagicMock(); div.name = SOLVE_DIVIDER; div.position = 5
    other = MagicMock(); other.name = "general"; other.position = 0
    primary = MagicMock(id=500)
    primary.channels = [div, other]
    primary.text_channels = primary.channels
    guild = listen(MagicMock()); guild.categories = [primary]
    owner = MagicMock(id=5, category_id=500, name="General")
    dao = MagicMock(); dao.get_for_group.return_value = []
    channel = MagicMock(); channel.category_id = 999
    channel.edit = AsyncMock()

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, True)

    assert result is True
    assert sent(guild) == [([other.id, div.id, channel.id], {channel.id: 500})]


@pytest.mark.asyncio
async def test_move_channel_to_owner_not_split_no_divider_appends_at_end():
    other = MagicMock(); other.name = "general"; other.position = 3
    primary = MagicMock(id=500)
    primary.channels = [other]           # no SOLVE_DIVIDER channel present
    primary.text_channels = primary.channels
    guild = listen(MagicMock()); guild.categories = [primary]
    owner = MagicMock(id=5, category_id=500, name="General")
    dao = MagicMock(); dao.get_for_group.return_value = []
    channel = MagicMock(); channel.category_id = 999
    channel.edit = AsyncMock()

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, False)

    assert result is True
    assert sent(guild) == [([other.id, channel.id], {channel.id: 500})]


@pytest.mark.asyncio
async def test_move_channel_to_owner_not_split_edit_failure_returns_false():
    primary = MagicMock(id=500)
    primary.channels = []
    guild = listen(MagicMock(), fails=RuntimeError("boom")); guild.categories = [primary]
    owner = MagicMock(id=5, category_id=500, name="General")
    dao = MagicMock(); dao.get_for_group.return_value = []
    channel = MagicMock(); channel.category_id = 999

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, False)

    assert result is False
    assert len(sent(guild)) == 1        # it was Discord that refused


@pytest.mark.asyncio
async def test_move_channel_to_owner_over_soft_limit_splits_then_places(monkeypatch):
    """A not-yet-split owner whose primary is already at the soft limit gets
    proactively split (mirroring pick_unsolved_category's own proactive
    split) instead of being force-appended past the limit."""
    primary = MagicMock(id=100)
    primary.channels = [MagicMock() for _ in range(layout.CATEGORY_SOFT_LIMIT)]  # full
    guild = MagicMock(); guild.categories = [primary]
    owner = MagicMock(id=5, category_id=100, name="General")
    dao = MagicMock()
    split_rows = [TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0)]
    dao.get_for_group.side_effect = [
        [],           # not split (initial check)
        split_rows,   # post-split progress check
        split_rows,   # the retry's own is_split check
    ]
    split_mock = AsyncMock()
    monkeypatch.setattr(layout, "split_group", split_mock)
    unsolved_mock = AsyncMock(return_value=None)
    monkeypatch.setattr(layout, "move_channel_to_unsolved", unsolved_mock)
    channel = MagicMock(); channel.category_id = 999

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, False)

    split_mock.assert_awaited_once_with(guild, owner, dao)
    unsolved_mock.assert_awaited_once_with(guild, owner, dao, channel)
    assert result is True


@pytest.mark.asyncio
async def test_move_channel_to_owner_in_place_home_full_skips_without_recursion():
    """An in-place-promoted meta's category_id is a TEXT CHANNEL; _home_category
    falls back to its parent category, but that host category is NOT ours to
    split (split_group resolves via _category_by_id, silently no-ops, and the
    old code recursed forever on identical state). When the host is full the
    move must simply be skipped."""
    parent = _cat(100, 5, n_channels=layout.CATEGORY_SOFT_LIMIT)   # full host
    home_channel = MagicMock(id=555)
    home_channel.category = parent
    guild = listen(MagicMock())
    guild.categories = [parent]                  # 555 is NOT a category
    guild.get_channel.return_value = home_channel
    owner = MagicMock(id=5, category_id=555, name="Meta")
    dao = MagicMock(); dao.get_for_group.return_value = []
    channel = MagicMock(); channel.category_id = 999
    channel.edit = AsyncMock()

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, False)

    assert result is False
    assert sent(guild) == []
    dao.commit.assert_not_called()               # never tried to split the host


@pytest.mark.asyncio
async def test_move_channel_to_owner_in_place_home_with_room_still_places():
    """Below the limit the in-place fallback keeps working: the feeder lands in
    the meta's host category."""
    parent = _cat(100, 5, n_channels=3)
    for i, ch in enumerate(parent.channels):
        ch.position = i
    home_channel = MagicMock(id=555)
    home_channel.category = parent
    guild = listen(MagicMock())
    guild.categories = [parent]
    guild.get_channel.return_value = home_channel
    owner = MagicMock(id=5, category_id=555, name="Meta")
    dao = MagicMock(); dao.get_for_group.return_value = []
    channel = MagicMock(); channel.category_id = 999
    channel.edit = AsyncMock()

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, False)

    assert result is True
    assert sent(guild) == [
        ([ch.id for ch in parent.channels] + [channel.id], {channel.id: 100})]


@pytest.mark.asyncio
async def test_move_channel_to_owner_returns_false_when_split_makes_no_progress(monkeypatch):
    """If split_group runs but the owner still is not split afterwards, the
    retry recursion would re-enter with byte-identical state forever — it must
    bail out with False instead."""
    primary = MagicMock(id=100)
    primary.channels = [MagicMock() for _ in range(layout.CATEGORY_SOFT_LIMIT)]  # full
    guild = listen(MagicMock()); guild.categories = [primary]
    owner = MagicMock(id=5, category_id=100, name="General")
    dao = MagicMock(); dao.get_for_group.return_value = []   # never becomes split
    monkeypatch.setattr(layout, "split_group", AsyncMock())  # silently no-ops
    channel = MagicMock(); channel.category_id = 999
    channel.edit = AsyncMock()

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, False)

    assert result is False
    assert sent(guild) == []


@pytest.mark.asyncio
async def test_move_channel_to_owner_split_failure_returns_false(monkeypatch):
    """A Discord-side failure while proactively splitting (e.g. clone raises)
    must be isolated as a per-puzzle failure, not propagate out of
    delete_round and abort the whole run."""
    primary = MagicMock(id=100)
    primary.channels = [MagicMock() for _ in range(layout.CATEGORY_SOFT_LIMIT)]  # full
    guild = MagicMock(); guild.categories = [primary]
    owner = MagicMock(id=5, category_id=100, name="General")
    dao = MagicMock(); dao.get_for_group.return_value = []
    monkeypatch.setattr(layout, "split_group", AsyncMock(side_effect=RuntimeError("boom")))
    channel = MagicMock(); channel.category_id = 999

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, False)

    assert result is False


@pytest.mark.asyncio
async def test_move_channel_to_owner_split_state_delegates_and_cleans_overflow(monkeypatch):
    guild = MagicMock()
    owner = MagicMock(id=5, category_id=100, name="General")
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
    ]
    channel = MagicMock()
    source_cat = MagicMock()
    solved_mock = AsyncMock(return_value=source_cat)
    monkeypatch.setattr(layout, "move_channel_to_solved", solved_mock)
    # Source consolidation goes through the table-agnostic trigger: the vacated
    # category may belong to the OTHER join table (cross-owner relocation).
    trigger = MagicMock()
    monkeypatch.setattr(layout, "maybe_consolidate_category", trigger, raising=False)

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, True)

    solved_mock.assert_awaited_once_with(guild, owner, dao, channel)
    trigger.assert_called_once_with(guild, source_cat)
    assert result is True


@pytest.mark.asyncio
async def test_move_channel_to_owner_split_state_exception_returns_false(monkeypatch):
    guild = MagicMock()
    owner = MagicMock(id=5, category_id=100, name="General")
    dao = MagicMock()
    dao.get_for_group.return_value = [
        TagGroupCategoryData(group_id=5, category_id=100, role="unsolved", seq=0),
    ]
    channel = MagicMock()
    monkeypatch.setattr(
        layout, "move_channel_to_unsolved", AsyncMock(side_effect=RuntimeError("boom")))

    result = await layout.move_channel_to_owner(guild, owner, dao, channel, False)

    assert result is False


# ----------------------------------------------------------------- delete_group_categories keep_channel_ids

@pytest.mark.asyncio
async def test_delete_group_categories_keeps_protected_channel(nothing_in_use):
    keep = MagicMock(id=42); keep.delete = AsyncMock()
    doomed = MagicMock(id=43); doomed.delete = AsyncMock()
    cat = MagicMock(id=100); cat.channels = [keep, doomed]; cat.delete = AsyncMock()
    guild = MagicMock(); guild.categories = [cat]
    dao = MagicMock()
    dao.get_for_group.return_value = [TagGroupCategoryData(group_id=5, category_id=100)]
    tag_group = MagicMock(id=5)

    result = await layout.delete_group_categories(guild, tag_group, dao, keep_channel_ids={42})

    assert result is True
    keep.delete.assert_not_called()
    doomed.delete.assert_awaited_once()
    cat.delete.assert_awaited_once()
    dao.delete_for_group.assert_called_once_with(5)


# ----------------------------------------------------------------- tidy

def _tidy_cat(names_ids):
    """A category whose text channels are (name, id) pairs at positions in
    list order — i.e. the list IS the current sidebar order."""
    chans = []
    for pos, (name, cid) in enumerate(names_ids):
        ch = MagicMock(); ch.name = name; ch.id = cid; ch.position = pos
        chans.append(ch)
    cat = MagicMock(id=100)
    cat.channels = chans
    cat.text_channels = chans
    return cat


def _ids(channels):
    return [ch.id for ch in channels]


# The live bug's layout (2026-11-23): solved puzzles above general, and solved
# puzzles between the unsolved block and the divider.
_SCRAMBLED = [("s-a", 11), ("s-b", 12), ("general", 1), ("u-a", 21), ("u-b", 22),
              ("s-c", 13), (SOLVE_DIVIDER, 99), ("s-d", 14)]
_PUZZLES = {11, 12, 13, 14, 21, 22, 31}
_SOLVED = {11, 12, 13, 14, 31}


def test_tidy_order_general_on_top_then_unsolved_divider_solved():
    """Group / hunt category: general first, unsolved next, divider, then
    solved — each block keeping its existing relative order."""
    cat = _tidy_cat(_SCRAMBLED)
    order = layout.tidy_order(cat, _PUZZLES, _SOLVED)
    assert _ids(order) == [1, 21, 22, 99, 11, 12, 13, 14]


def test_tidy_order_pins_unsolved_meta_target_on_top():
    """Round category: an unsolved meta target is pinned above everything,
    including non-puzzle channels, wherever it currently sits."""
    cat = _tidy_cat([("general", 1), ("u-a", 21), (SOLVE_DIVIDER, 99),
                     ("meta", 32), ("s-a", 11)])
    order = layout.tidy_order(cat, _PUZZLES | {32}, _SOLVED, pinned_channel_id=32)
    assert _ids(order) == [32, 1, 21, 99, 11]


def test_tidy_order_solved_meta_target_heads_solved_section():
    """A solved target is not pinned on top: it heads the solved block,
    directly under the divider, even if it currently sits below other solved
    puzzles (or above everything)."""
    cat = _tidy_cat([("meta", 31), ("general", 1), ("u-a", 21),
                     (SOLVE_DIVIDER, 99), ("s-a", 11), ("s-b", 12)])
    order = layout.tidy_order(cat, _PUZZLES, _SOLVED, pinned_channel_id=31)
    assert _ids(order) == [1, 21, 99, 31, 11, 12]
    cat = _tidy_cat([("general", 1), (SOLVE_DIVIDER, 99), ("s-a", 11),
                     ("meta", 31), ("s-b", 12)])
    order = layout.tidy_order(cat, _PUZZLES, _SOLVED, pinned_channel_id=31)
    assert _ids(order) == [1, 99, 31, 11, 12]


def test_tidy_order_none_without_divider():
    cat = _tidy_cat([("u-a", 21), ("s-a", 11)])
    assert layout.tidy_order(cat, _PUZZLES, _SOLVED) is None


@pytest.mark.asyncio
async def test_tidy_category_sends_one_bulk_update_scoped_to_category():
    cat = _tidy_cat(_SCRAMBLED)
    guild = MagicMock(id=42)
    guild._state.http.bulk_channel_update = AsyncMock()

    moved = await layout.tidy_category(guild, cat, _PUZZLES, _SOLVED)

    assert moved == 7                       # every slot except the last (s-d)
    guild._state.http.bulk_channel_update.assert_awaited_once()
    args, kwargs = guild._state.http.bulk_channel_update.await_args
    assert args[0] == 42
    assert args[1] == [{"id": i, "position": p}
                       for p, i in enumerate([1, 21, 22, 99, 11, 12, 13, 14])]
    for ch in cat.channels:
        ch.edit.assert_not_called()


@pytest.mark.asyncio
async def test_tidy_category_already_tidy_makes_no_call():
    cat = _tidy_cat([("general", 1), ("u-a", 21), (SOLVE_DIVIDER, 99), ("s-a", 11)])
    guild = MagicMock(id=42)
    guild._state.http.bulk_channel_update = AsyncMock()

    assert await layout.tidy_category(guild, cat, _PUZZLES, _SOLVED) == 0
    guild._state.http.bulk_channel_update.assert_not_awaited()


# ----------------------------------------------------------------- missing divider

def _owner_lookups(monkeypatch, *, group_home=False, hunt_home=False, split=False):
    import bot.store as store
    store.TagGroupJsonDb.get_by_attr.return_value = MagicMock() if group_home else None
    store.HuntJsonDb.get_by_attr.return_value = MagicMock() if hunt_home else None
    store.TagGroupCategoryDb.get_by_category.return_value = MagicMock() if split else None


def _creates_divider(monkeypatch, cat, reaches_cache=True):
    """Patch get_or_create_channel to make the divider, landing it in the
    category's cached channels as the gateway would (unless told not to)."""
    async def make(**kw):
        div = MagicMock(); div.name = kw["channel_name"]; div.id = 99
        div.position = len(cat.text_channels)
        if reaches_cache:
            cat.text_channels.append(div)
        return div, True
    mock = AsyncMock(side_effect=make)
    monkeypatch.setattr(layout, "get_or_create_channel", mock)
    return mock


@pytest.mark.asyncio
@pytest.mark.parametrize("owner", ["group_home", "hunt_home"])
async def test_add_missing_divider_adds_one_to_a_home_category(monkeypatch, owner):
    cat = _tidy_cat([("my-group", 3), ("p", 21)])
    _owner_lookups(monkeypatch, **{owner: True})
    made = _creates_divider(monkeypatch, cat)

    assert await layout.add_missing_divider(MagicMock(), cat) is True
    kw = made.await_args.kwargs
    assert (kw["category"], kw["channel_name"], kw["position"]) == (cat, SOLVE_DIVIDER, 2)


@pytest.mark.asyncio
async def test_add_missing_divider_goes_below_channels_positioned_past_500(monkeypatch):
    """Discord positions are not category-relative: with channels at 512/515 a
    hard-coded position=500 put the divider ABOVE them. It must get 516."""
    cat = _tidy_cat([("my-group", 3), ("p", 21)])
    cat.channels[0].position, cat.channels[1].position = 512, 515
    _owner_lookups(monkeypatch, group_home=True)
    made = _creates_divider(monkeypatch, cat)

    assert await layout.add_missing_divider(MagicMock(), cat) is True
    assert made.await_args.kwargs["position"] == 516


@pytest.mark.asyncio
async def test_unsplit_divider_goes_below_channels_positioned_past_500(monkeypatch):
    guild, u0, s0, dao, store, divider, goc = _unsplit_fixture(monkeypatch)
    for ch, pos in zip(u0.channels, (512, 515, 513)):
        ch.position = pos
    await layout.consolidate(guild, 5, dao)
    assert goc.await_args_list[0].kwargs["position"] == 516


@pytest.mark.asyncio
async def test_add_missing_divider_leaves_a_category_that_has_one(monkeypatch):
    cat = _tidy_cat([("p", 21), (SOLVE_DIVIDER, 99)])
    _owner_lookups(monkeypatch, group_home=True)
    made = _creates_divider(monkeypatch, cat)
    assert await layout.add_missing_divider(MagicMock(), cat) is False
    made.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_missing_divider_never_adds_to_a_split_category(monkeypatch):
    """A split group's categories hold only unsolved or only solved puzzles:
    no divider belongs there, even in the group's own (first) category."""
    cat = _tidy_cat([("p", 21)])
    _owner_lookups(monkeypatch, group_home=True, split=True)
    made = _creates_divider(monkeypatch, cat)
    assert await layout.add_missing_divider(MagicMock(), cat) is False
    made.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_missing_divider_never_adds_to_a_hand_made_category(monkeypatch):
    cat = _tidy_cat([("p", 21)])
    _owner_lookups(monkeypatch)
    made = _creates_divider(monkeypatch, cat)
    assert await layout.add_missing_divider(MagicMock(), cat) is False
    made.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_missing_divider_reports_none_if_it_never_reaches_the_cache(monkeypatch):
    cat = _tidy_cat([("p", 21)])
    _owner_lookups(monkeypatch, group_home=True)
    _creates_divider(monkeypatch, cat, reaches_cache=False)
    monkeypatch.setattr(layout, "_DIVIDER_WAIT_DELAY", 0)
    assert await layout.add_missing_divider(MagicMock(), cat) is None


# Discord changes one channel's parent per request (code 40009; test server
# 2026-12-25, hand-test D13: a fold of several channels was refused whole).

def _outsider(name, cid):
    ch = MagicMock(); ch.name = name; ch.id = cid
    return ch


@pytest.mark.asyncio
async def test_several_incoming_channels_go_one_parent_change_per_request():
    cat = _tidy_cat([("general", 1), (SOLVE_DIVIDER, 99), ("s-a", 11)])
    a, b = _outsider("kid", 31), _outsider("extra", 32)
    general, divider, solved = cat.text_channels
    guild = MagicMock(id=42)
    guild._state.http.bulk_channel_update = AsyncMock()

    await layout.apply_category_order(guild, cat, [general, a, b, divider, solved],
                                      reason="fold")

    calls = [c.args[1] for c in guild._state.http.bulk_channel_update.await_args_list]
    # Every request names exactly one parent change, and the final positions
    # of everything in the category by then.
    assert calls == [
        [{"id": 1, "position": 0}, {"id": 31, "position": 1, "parent_id": 100},
         {"id": 99, "position": 3}, {"id": 11, "position": 4}],
        [{"id": 1, "position": 0}, {"id": 31, "position": 1},
         {"id": 32, "position": 2, "parent_id": 100},
         {"id": 99, "position": 3}, {"id": 11, "position": 4}],
    ]


@pytest.mark.asyncio
async def test_one_incoming_channel_is_still_one_request():
    cat = _tidy_cat([("general", 1), (SOLVE_DIVIDER, 99)])
    a = _outsider("kid", 31)
    general, divider = cat.text_channels
    guild = MagicMock(id=42)
    guild._state.http.bulk_channel_update = AsyncMock()

    await layout.apply_category_order(guild, cat, [general, a, divider], reason="move")

    guild._state.http.bulk_channel_update.assert_awaited_once()
    assert guild._state.http.bulk_channel_update.await_args.args[1] == [
        {"id": 1, "position": 0}, {"id": 31, "position": 1, "parent_id": 100},
        {"id": 99, "position": 2}]


@pytest.mark.asyncio
async def test_splitting_a_full_category_leaves_the_group_chat_in_the_first():
    """The chat sits above the divider and is not a solved puzzle, so a split,
    which only moves what is below the divider, leaves it where it is."""
    guild, primary, solved_cat, div, unsolved, solved = _split_fixtures()
    chat = MagicMock(position=0)
    chat.name = "round-1-general"
    chat.edit = AsyncMock()
    primary.channels.insert(0, chat)
    dao = MagicMock()
    dao.get_for_group.return_value = []

    await layout.split_group(guild, MagicMock(id=5, category_id=100, name="Round 1"), dao)

    assert sent(guild) == [([solved[0].id], {solved[0].id: 200})]
