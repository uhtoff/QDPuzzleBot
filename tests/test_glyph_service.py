from unittest.mock import AsyncMock, MagicMock, patch

from bot.core.puzzle_service import PuzzleService
from bot.store.puzzle_data import PuzzleData
from bot.store.tag_group_data import TagGroupData


def _svc():
    return PuzzleService(MagicMock())


def _puzzle(pid, name, is_target=False):
    p = PuzzleData(name=name)
    p.id = pid
    p.is_target = is_target
    return p


def _group(gid, gtype, target_id):
    g = TagGroupData(name="grp")
    g.id = gid
    g.type = gtype
    g.target_puzzle_id = target_id
    return g


def test_desired_channel_name_feeder_has_no_glyph():
    svc = _svc()
    guild = MagicMock(); hunt = MagicMock(); hunt.id = 1
    feeder = _puzzle(2, "Plain Feeder")
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb:
        mrdb.get_by_attr.return_value = None
        assert svc.desired_channel_name(guild, hunt, feeder) == "plain-feeder"


def test_desired_channel_name_meta_gets_meta_glyph():
    svc = _svc()
    guild = MagicMock(); hunt = MagicMock(); hunt.id = 1
    meta = _puzzle(2, "Spooky Meta", is_target=True)
    grp = _group(10, "Metapuzzle", 2)
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch("bot.core.puzzle_service.category_layout") as mcl:
        mrdb.get_by_attr.return_value = grp
        mrdb.get_all.return_value = [grp]
        mpdb.get_all_from_tag_group.return_value = [meta]
        mcl.primary_category.return_value = MagicMock()
        assert svc.desired_channel_name(guild, hunt, meta) == "⭐🧩-spooky-meta"


def test_desired_channel_name_meta_nested_no_star():
    """A channel-home meta (owning group doesn't own a real category) keeps
    just its kind glyph -- no primary marker."""
    svc = _svc()
    guild = MagicMock(); hunt = MagicMock(); hunt.id = 1
    meta = _puzzle(2, "Spooky Submeta", is_target=True)
    grp = _group(10, "Metapuzzle", 2)
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch("bot.core.puzzle_service.category_layout") as mcl:
        mrdb.get_by_attr.return_value = grp
        mrdb.get_all.return_value = [grp]
        mpdb.get_all_from_tag_group.return_value = [meta]
        mcl.primary_category.return_value = None
        assert svc.desired_channel_name(guild, hunt, meta) == "🧩-spooky-submeta"


def test_desired_channel_name_capstone_gets_crown():
    svc = _svc()
    guild = MagicMock(); hunt = MagicMock(); hunt.id = 1
    cap = _puzzle(2, "The End", is_target=True)
    grp = _group(10, "Capstone", 2)
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch("bot.core.puzzle_service.category_layout") as mcl:
        mrdb.get_by_attr.return_value = grp
        mrdb.get_all.return_value = [grp]
        mpdb.get_all_from_tag_group.return_value = [cap]
        mcl.primary_category.return_value = MagicMock()
        assert svc.desired_channel_name(guild, hunt, cap) == "⭐👑-the-end"


def test_desired_channel_name_metameta_gets_double_glyph():
    svc = _svc()
    guild = MagicMock(); hunt = MagicMock(); hunt.id = 1
    meta = _puzzle(2, "Big Meta", is_target=True)
    grp = _group(10, "Metapuzzle", 2)
    sub = _puzzle(3, "Sub Meta", is_target=True)   # the target of group 11
    sub.add_edge(10, "feeds")
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch("bot.core.puzzle_service.category_layout") as mcl:
        mrdb.get_by_attr.return_value = grp
        mrdb.get_all.return_value = [grp, _group(11, "Metapuzzle", 3)]
        mpdb.get_all_from_tag_group.return_value = [meta, sub]
        mcl.primary_category.return_value = MagicMock()
        assert svc.desired_channel_name(guild, hunt, meta) == "⭐🧩🧩-big-meta"


def test_desired_channel_name_uses_passed_group_without_db_lookup():
    svc = _svc()
    guild = MagicMock(); hunt = MagicMock(); hunt.id = 1
    meta = _puzzle(2, "Fresh Meta", is_target=True)
    grp = _group(10, "Runaround", 2)
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch("bot.core.puzzle_service.category_layout") as mcl:
        mpdb.get_all_from_tag_group.return_value = [meta]
        mrdb.get_all.return_value = [grp]
        mcl.primary_category.return_value = MagicMock()
        assert svc.desired_channel_name(guild, hunt, meta, group=grp) == "⭐🏃-fresh-meta"
        mrdb.get_by_attr.assert_not_called()


def test_target_kind_metameta_beats_capstone():
    svc = _svc()
    hunt = MagicMock(); hunt.id = 1
    cap = _puzzle(2, "cap", is_target=True)
    grp = _group(10, "Capstone", 2)
    sub = _puzzle(3, "sub", is_target=True)   # the target of group 11
    sub.add_edge(10, "feeds")
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb:
        mrdb.get_by_attr.return_value = grp
        mrdb.get_all.return_value = [grp, _group(11, "Metapuzzle", 3)]
        mpdb.get_all_from_tag_group.return_value = [cap, sub]
        assert svc._target_kind(hunt, cap) == "metameta"


def test_target_kind_runaround():
    svc = _svc()
    hunt = MagicMock(); hunt.id = 1
    ra = _puzzle(2, "run", is_target=True)
    grp = _group(10, "Runaround", 2)
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb:
        mrdb.get_by_attr.return_value = grp
        mpdb.get_all_from_tag_group.return_value = [ra]
        assert svc._target_kind(hunt, ra) == "runaround"


async def test_refresh_glyph_renames_when_name_differs():
    svc = _svc()
    guild = MagicMock(); hunt = MagicMock(); hunt.id = 1
    meta = _puzzle(2, "Spooky Meta", is_target=True); meta.channel_id = 55
    channel = MagicMock(); channel.name = "spooky-meta"
    guild.get_channel_or_thread.return_value = channel
    svc.safe_rename = AsyncMock()
    with patch.object(PuzzleService, "desired_channel_name", return_value="🧩-spooky-meta"):
        await svc._refresh_channel_glyph(guild, hunt, meta)
    svc.safe_rename.assert_awaited_once_with(channel, "🧩-spooky-meta")


async def test_refresh_glyph_noop_when_already_correct():
    svc = _svc()
    guild = MagicMock(); hunt = MagicMock()
    meta = _puzzle(2, "Spooky Meta", is_target=True); meta.channel_id = 55
    channel = MagicMock(); channel.name = "🧩-spooky-meta"
    guild.get_channel_or_thread.return_value = channel
    svc.safe_rename = AsyncMock()
    with patch.object(PuzzleService, "desired_channel_name", return_value="🧩-spooky-meta"):
        await svc._refresh_channel_glyph(guild, hunt, meta)
    svc.safe_rename.assert_not_awaited()


async def test_backfill_glyphs_renames_each_target():
    svc = _svc()
    guild = MagicMock(); hunt = MagicMock(); hunt.id = 1
    g1 = _group(10, "Metapuzzle", 100)
    g2 = _group(11, "Capstone", 101)
    g_notarget = _group(12, "Group", 0)
    t1 = _puzzle(100, "Meta One", is_target=True); t1.channel_id = 500
    t2 = _puzzle(101, "Cap", is_target=True); t2.channel_id = 501
    ch1 = MagicMock(); ch1.name = "meta-one"       # needs glyph
    ch2 = MagicMock(); ch2.name = "👑-cap"          # already correct
    guild.get_channel_or_thread = MagicMock(side_effect=lambda cid: {500: ch1, 501: ch2}.get(cid))
    svc.safe_rename = AsyncMock()
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch.object(PuzzleService, "desired_channel_name",
                      side_effect=lambda g, h, p, group=None: {100: "🧩-meta-one", 101: "👑-cap"}[p.id]):
        mrdb.get_all.return_value = [g1, g2, g_notarget]
        mpdb.get_by_attr.side_effect = lambda id: {100: t1, 101: t2}.get(id)
        renamed = await svc.backfill_glyphs(guild, hunt)
    assert renamed == 1
    svc.safe_rename.assert_awaited_once_with(ch1, "🧩-meta-one")


async def test_backfill_glyphs_continues_past_a_failure():
    svc = _svc()
    guild = MagicMock(); hunt = MagicMock(); hunt.id = 1
    g1 = _group(10, "Metapuzzle", 100)
    g2 = _group(11, "Metapuzzle", 101)
    t1 = _puzzle(100, "One", is_target=True); t1.channel_id = 500
    t2 = _puzzle(101, "Two", is_target=True); t2.channel_id = 501
    ch1 = MagicMock(); ch1.name = "one"
    ch2 = MagicMock(); ch2.name = "two"
    guild.get_channel_or_thread = MagicMock(side_effect=lambda cid: {500: ch1, 501: ch2}.get(cid))
    svc.safe_rename = AsyncMock(side_effect=[RuntimeError("boom"), None])  # first fails
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch.object(PuzzleService, "desired_channel_name",
                      side_effect=lambda g, h, p, group=None: {100: "🧩-one", 101: "🧩-two"}[p.id]):
        mrdb.get_all.return_value = [g1, g2]
        mpdb.get_by_attr.side_effect = lambda id: {100: t1, 101: t2}.get(id)
        renamed = await svc.backfill_glyphs(guild, hunt)
    assert renamed == 1                      # second succeeded despite first failing
    assert svc.safe_rename.await_count == 2  # both attempted


# --- the glyph follows the derived kind (S2/M6) -----------------------------

def _kind_of(gtype, members, all_groups):
    """_target_kind for the target (id 2) of group 10, with *members* tagged in."""
    svc = _svc()
    hunt = MagicMock(); hunt.id = 1
    target = next(p for p in members if p.id == 2)
    grp = _group(10, gtype, 2)
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb:
        mrdb.get_by_attr.return_value = grp
        mrdb.get_all.return_value = [grp, *all_groups]
        mpdb.get_all_from_tag_group.return_value = members
        return svc._target_kind(hunt, target)


def test_target_kind_mixed_feeders_is_meta():
    """Ordinary feeders plus one sub-meta: a meta, as on the board. (The old
    "any feeds member is a target" rule gave it the metameta glyph.)"""
    target = _puzzle(2, "t", is_target=True)
    target.add_edge(10, "target")
    plain = _puzzle(3, "plain")
    plain.add_edge(10, "feeds")
    sub = _puzzle(4, "sub", is_target=True)
    sub.add_edge(10, "feeds")
    assert _kind_of("Metapuzzle", [target, plain, sub], [_group(11, "Metapuzzle", 4)]) == "meta"


def test_target_kind_self_feed_alone_is_meta():
    """M6: a target that self-feeds is not its own feeds member, so it is no metameta."""
    target = _puzzle(2, "t", is_target=True)
    target.add_edge(10, "feeds")
    assert _kind_of("Metapuzzle", [target], []) == "meta"


def test_target_kind_informs_only_metapuzzle_is_capstone():
    """The stored type no longer picks the glyph: informs-only members make a capstone."""
    target = _puzzle(2, "t", is_target=True)
    target.add_edge(10, "target")
    info = _puzzle(3, "info")
    info.add_edge(10, "informs")
    assert _kind_of("Metapuzzle", [target, info], []) == "capstone"


def test_target_kind_feeds_into_capstone_type_is_meta():
    target = _puzzle(2, "t", is_target=True)
    target.add_edge(10, "target")
    f = _puzzle(3, "f")
    f.add_edge(10, "feeds")
    assert _kind_of("Capstone", [target, f], []) == "meta"


def test_desired_channel_name_mixed_feeders_single_glyph():
    svc = _svc()
    guild = MagicMock(); hunt = MagicMock(); hunt.id = 1
    meta = _puzzle(2, "Mixed Meta", is_target=True)
    meta.add_edge(10, "target")
    plain = _puzzle(3, "plain")
    plain.add_edge(10, "feeds")
    sub = _puzzle(4, "sub", is_target=True)
    sub.add_edge(10, "feeds")
    grp = _group(10, "Metapuzzle", 2)
    with patch("bot.core.puzzle_service.TagGroupJsonDb") as mrdb, \
         patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb, \
         patch("bot.core.puzzle_service.category_layout") as mcl:
        mrdb.get_by_attr.return_value = grp
        mrdb.get_all.return_value = [grp, _group(11, "Metapuzzle", 4)]
        mpdb.get_all_from_tag_group.return_value = [meta, plain, sub]
        mcl.primary_category.return_value = MagicMock()
        assert svc.desired_channel_name(guild, hunt, meta) == "⭐🧩-mixed-meta"


def test_group_meta_kind_reads_the_members():
    """The service's kind for !feeds' over-fill warning: the shared rule, on the
    group's members; None for a group with no target."""
    svc = _svc()
    target = _puzzle(2, "t", is_target=True)
    target.add_edge(10, "target")
    plain = _puzzle(3, "plain")
    plain.add_edge(10, "feeds")
    sub = _puzzle(4, "sub", is_target=True)
    sub.add_edge(10, "feeds")
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as mpdb:
        mpdb.get_all_from_tag_group.return_value = [target, plain, sub]
        assert svc.group_meta_kind(_group(10, "Metapuzzle", 2)) == "meta"
        mpdb.get_all_from_tag_group.return_value = [target, sub]
        assert svc.group_meta_kind(_group(10, "Metapuzzle", 2)) == "metameta"
        assert svc.group_meta_kind(_group(10, "Metapuzzle", 0)) is None
