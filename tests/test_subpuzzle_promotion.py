"""Stage 1: a parent's group follows it through promote and demote. Promoting a
puzzle with minis retypes its hidden Minimeta group (no second group); when it stops
being a visible group's target, its minis get a hidden group of their own again."""
from unittest.mock import AsyncMock, MagicMock, patch

from tests.conftest import make_hunt, make_puzzle, make_round


def _service():
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = None
    svc = PuzzleService(bot)
    svc.notifier = MagicMock()
    svc.notifier.board_changed = AsyncMock()
    svc.notifier.refresh_info = AsyncMock()
    svc.notifier.refresh_group_info = AsyncMock()
    svc.set_source_mode = AsyncMock()
    svc.bulk_re_edge = AsyncMock(return_value="flipped")
    svc.refresh_header_links = AsyncMock()
    svc._refresh_channel_glyph = AsyncMock()
    svc._refresh_host_target_glyphs = AsyncMock()
    svc._demote_tab_if_promoted = AsyncMock()
    return svc


def _hidden_group(id_=70, target=3):
    g = make_round(id=id_, name="Old Name", target_puzzle_id=target, group_code=None)
    g.type = "Minimeta"
    g.category_id = None
    return g


def _subpuzzle_calls(mock):
    return [c.args for c in mock.call_args_list if c.args[2] == "subpuzzle"]


def _children_as_the_store(pdb, minis, linked):
    """get_children as the store answers it: parent 3's minis are found while
    *linked()* (their visible group 5 still exists and targets 3) or once they
    are tagged `subpuzzle` into hidden group 71 (which targets 3); otherwise
    not. A mocked get_children that ignored this hid F1 (minis read after the
    link was broken)."""
    def children(pid):
        if pid != 3:
            return []
        rehomed = {c.args[0] for c in pdb.tag_puzzle_with_edge.call_args_list
                   if c.args[1:] == (71, "subpuzzle")}
        return [m for m in minis if linked() or m.id in rehomed]
    pdb.get_children.side_effect = children


async def test_promoting_a_parent_retypes_its_hidden_group():
    svc = _service()
    parent = make_puzzle(id=3, name="Parent", channel_id=555)
    hidden = _hidden_group()
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_by_attr.return_value = None
        gdb.get_minimeta_group.return_value = hidden
        gdb.generate_uid.return_value = "GCODE1"
        group, _ = await svc.convert_to_type(None, make_hunt(id=10), parent, "Metapuzzle")

    assert gdb.commit.call_args_list
    assert all(c.args[0] is hidden for c in gdb.commit.call_args_list)
    assert group is hidden and group.id == 70
    assert (group.type, group.name, group.category_id, group.group_code) == (
        "Metapuzzle", "Parent", 555, "GCODE1")
    assert group.target_puzzle_id == 3
    gdb.generate_uid.assert_called_once_with("group_code", 6, "Parent")
    gdb.create_minimeta_group.assert_not_called()
    assert _subpuzzle_calls(pdb.tag_puzzle_with_edge) == []
    pdb.delete_tag_edge.assert_not_called()
    assert (3, 70, "target") in [c.args for c in pdb.tag_puzzle_with_edge.call_args_list]


async def test_promoting_a_puzzle_without_minis_still_makes_a_new_group():
    svc = _service()
    parent = make_puzzle(id=3, name="Parent", channel_id=555)
    with patch("bot.core.puzzle_service.PuzzleJsonDb"), \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_by_attr.return_value = None
        gdb.get_minimeta_group.return_value = None
        gdb.generate_uid.return_value = "GCODE1"
        gdb.commit.side_effect = lambda g: setattr(g, "id", g.id or 71)
        group, _ = await svc.convert_to_type(None, make_hunt(id=10), parent, "Metapuzzle")

    committed = {id(c.args[0]) for c in gdb.commit.call_args_list}
    assert committed == {id(group)}
    assert (group.id, group.type, group.category_id, group.group_code) == (
        71, "Metapuzzle", 555, "GCODE1")
    gdb.create_minimeta_group.assert_not_called()


def _convert_back_mocks(pdb, gdb, children):
    """Parent 3 targets Metapuzzle group 5 until TagGroupJsonDb.delete(5) runs."""
    visible = make_round(id=5, target_puzzle_id=3)
    visible.type = "Metapuzzle"
    deleted = []
    gdb.delete.side_effect = deleted.append
    gdb.get_by_attr.side_effect = lambda **kw: (
        visible if kw == {"target_puzzle_id": 3} and not deleted else None)
    gdb.get_minimeta_group.return_value = None
    gdb.create_minimeta_group.return_value = _hidden_group(71)
    _children_as_the_store(pdb, children, lambda: not deleted)
    pdb.get_subpuzzle_group_id.return_value = None
    pdb.get_all_from_tag_group.return_value = []


async def test_convert_back_gives_the_minis_a_new_hidden_group():
    svc = _service()
    parent = make_puzzle(id=3, name="Parent", channel_id=555, is_target=True, tags=[5])
    parent.tag_edges = {5: {"target"}}
    minis = [make_puzzle(id=9, mini_of=3), make_puzzle(id=10, mini_of=3)]
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        _convert_back_mocks(pdb, gdb, minis)
        await svc.convert_to_puzzle(None, make_hunt(id=10), parent)

    gdb.delete.assert_called_once_with(5)
    names = [c[0] for c in gdb.mock_calls]
    assert names.index("delete") < names.index("create_minimeta_group")
    gdb.create_minimeta_group.assert_called_once_with("Parent", 10, 3)
    calls = [c.args for c in pdb.tag_puzzle_with_edge.call_args_list]
    for expected in [(3, 71, "target"), (9, 71, "subpuzzle"), (10, 71, "subpuzzle")]:
        assert expected in calls
    assert _subpuzzle_calls(pdb.tag_puzzle_with_edge) == [(9, 71, "subpuzzle"), (10, 71, "subpuzzle")]
    assert 5 not in parent.tags


async def test_convert_back_without_minis_makes_no_group():
    svc = _service()
    parent = make_puzzle(id=3, name="Parent", channel_id=555, is_target=True, tags=[5])
    parent.tag_edges = {5: {"target"}}
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        _convert_back_mocks(pdb, gdb, [])
        await svc.convert_to_puzzle(None, make_hunt(id=10), parent)

    gdb.delete.assert_called_once_with(5)
    gdb.commit.assert_not_called()
    gdb.create_minimeta_group.assert_not_called()
    assert _subpuzzle_calls(pdb.tag_puzzle_with_edge) == []


async def _demote(deleting):
    svc = _service()
    svc._clear_target_status = AsyncMock()
    group = make_round(id=5, target_puzzle_id=3)
    group.type = "Metapuzzle"
    target = make_puzzle(id=3, name="Parent", channel_id=555, is_target=True, tags=[5])
    target.tag_edges = {5: {"target"}}
    minis = [make_puzzle(id=9, mini_of=3), make_puzzle(id=10, mini_of=3)]
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
         patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
        gdb.get_by_attr.return_value = None
        gdb.get_minimeta_group.return_value = None
        gdb.create_minimeta_group.return_value = _hidden_group(71)
        _children_as_the_store(pdb, minis, lambda: group.target_puzzle_id == 3)
        pdb.get_subpuzzle_group_id.return_value = 5
        await svc._demote_group_target(None, make_hunt(id=10), group, target, "none",
                                       deleting=deleting)
    return pdb, gdb, group


async def test_demoted_target_keeps_its_minis_in_a_hidden_group():
    pdb, gdb, group = await _demote(deleting=False)
    assert group.target_puzzle_id == 0
    gdb.create_minimeta_group.assert_called_once_with("Parent", 10, 3)
    assert _subpuzzle_calls(pdb.delete_tag_edge) == [(9, 5, "subpuzzle"), (10, 5, "subpuzzle")]
    assert _subpuzzle_calls(pdb.tag_puzzle_with_edge) == [(9, 71, "subpuzzle"), (10, 71, "subpuzzle")]
    # The old tag goes before the new one, mini by mini.
    names = [(c[0], c.args) for c in pdb.mock_calls if c[0] in ("delete_tag_edge", "tag_puzzle_with_edge")]
    assert names.index(("delete_tag_edge", (9, 5, "subpuzzle"))) < names.index(
        ("tag_puzzle_with_edge", (9, 71, "subpuzzle")))

    # About to be deleted: the minis still move to a hidden group of the old
    # target's, so delete_puzzle finds them there, deletes them and drops it
    # (left in group 5 they would become the new target's minis).
    pdb, gdb, group = await _demote(deleting=True)
    assert group.target_puzzle_id == 0
    gdb.create_minimeta_group.assert_called_once_with("Parent", 10, 3)
    assert _subpuzzle_calls(pdb.delete_tag_edge) == [(9, 5, "subpuzzle"), (10, 5, "subpuzzle")]
    assert _subpuzzle_calls(pdb.tag_puzzle_with_edge) == [(9, 71, "subpuzzle"), (10, 71, "subpuzzle")]


# --- stage 2a: the table is back straight after a convert back / demote -------

async def test_convert_back_renders_the_minis_table_after_the_demote():
    order = []
    hunt = make_hunt(id=10)
    for children, raises in (([make_puzzle(id=9, mini_of=3)], None),
                             ([make_puzzle(id=9, mini_of=3)], RuntimeError("sheets down")),
                             ([], None)):
        order.clear()
        svc = _service()
        svc._demote_tab_if_promoted = AsyncMock(side_effect=lambda *a: order.append("demote"))

        async def refresh(*a):
            order.append(("refresh",) + a)
            if raises is not None:
                raise raises
        svc.refresh_parent_rollup = AsyncMock(side_effect=refresh)
        parent = make_puzzle(id=3, name="Parent", channel_id=555, is_target=True, tags=[5])
        parent.tag_edges = {5: {"target"}}
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
            _convert_back_mocks(pdb, gdb, children)
            await svc.convert_to_puzzle(None, hunt, parent)   # a failure does not raise
        if children:
            assert order == ["demote", ("refresh", hunt, parent)]
        else:
            assert order == ["demote"]


async def test_a_demoted_target_has_its_minis_table_after_the_tab_demote():
    order = []
    hunt = make_hunt(id=10)
    for deleting in (False, True):
        order.clear()
        svc = _service()
        svc._clear_target_status = AsyncMock()
        svc._demote_tab_if_promoted = AsyncMock(side_effect=lambda *a: order.append("demote"))
        svc.refresh_parent_rollup = AsyncMock(
            side_effect=lambda *a: order.append(("refresh",) + a))
        group = make_round(id=5, target_puzzle_id=3)
        group.type = "Metapuzzle"
        target = make_puzzle(id=3, name="Parent", channel_id=555, is_target=True, tags=[5])
        target.tag_edges = {5: {"target"}}
        with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
             patch("bot.core.puzzle_service.TagGroupJsonDb") as gdb:
            gdb.get_by_attr.return_value = None
            gdb.get_minimeta_group.return_value = None
            gdb.create_minimeta_group.return_value = _hidden_group(71)
            _children_as_the_store(pdb, [make_puzzle(id=9, mini_of=3)],
                                   lambda g=group: g.target_puzzle_id == 3)
            pdb.get_subpuzzle_group_id.return_value = 5
            await svc._demote_group_target(None, hunt, group, target, "none",
                                           deleting=deleting)
        if deleting:
            assert order == []
        else:
            assert order == ["demote", ("refresh", hunt, target)]
