"""!make_target [meta|capstone|runaround] [group_code]: make the puzzle in this
channel its group's target (promote a bare Group, or swap out the current
target). The edge picks the host group, asks keep/remove on a swap BEFORE any
lock is taken, then calls service.make_group_target under run_group_locked
(the group's members + group_lock + this puzzle, one acquisition) with the
puzzle re-read under the locks.

Helpers are local to this file (the parallel runner shards by file).
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.errors import SheetRefreshError
from tests.conftest import make_ctx, make_hunt, make_puzzle, make_round


def _round(*, type, **kw):
    r = make_round(**kw)
    r.type = type
    return r


def _ctx():
    ctx = make_ctx()
    ctx.channel.send = AsyncMock()
    ctx.interaction = None      # a bang invocation unless a test says otherwise
    return ctx


def _cog(*, puzzle):
    from bot.cogs.puzzles import Puzzles

    bot = MagicMock()
    bot.get_cog.return_value = None
    cog = Puzzles(bot)
    hunt = make_hunt()
    env = {"puzzle": puzzle, "tag_group": None, "channel_type": None}
    cog.get_puzzle = lambda ctx: env["puzzle"]
    cog.get_tag_group = lambda ctx: env["tag_group"]
    cog.get_hunt = lambda ctx: hunt
    cog.get_guild = lambda ctx: ctx.guild
    cog.set_tag_group = lambda ctx, tg: env.__setitem__("tag_group", tg)
    cog.set_puzzle = lambda ctx, p: env.__setitem__("puzzle", p)
    cog.set_channel_type = lambda ctx, t: env.__setitem__("channel_type", t)
    cog.info = AsyncMock()
    cog._warn_stale_sheets = AsyncMock()
    cog.service = MagicMock()
    cog.service.make_group_target = AsyncMock()
    cog.service.refresh_matching_tab_safe = AsyncMock()
    return cog, hunt, env


def _dbs(groups, puzzles):
    """Fake TagGroupJsonDb / PuzzleJsonDb over {id: row} dicts."""
    def group_by(**kw):
        if "id" in kw:
            return groups.get(kw["id"])
        if "target_puzzle_id" in kw:
            return next((g for g in groups.values()
                         if g.target_puzzle_id == kw["target_puzzle_id"]), None)
        return None

    rdb = MagicMock(); rdb.get_by_attr.side_effect = group_by
    pdb = MagicMock(); pdb.get_by_attr.side_effect = lambda **kw: puzzles.get(kw.get("id"))
    pdb.get_all_from_tag_group.return_value = []
    return rdb, pdb


async def _run(cog, ctx, rdb, pdb, *args, view_cls=None, confirm_cls=None):
    from bot.cogs.puzzles import Puzzles

    patches = [patch("bot.store.TagGroupJsonDb", rdb), patch("bot.store.PuzzleJsonDb", pdb),
               patch("bot.cogs.puzzles.TagGroupJsonDb", rdb),
               patch("bot.cogs.puzzles.PuzzleJsonDb", pdb)]
    if view_cls is not None:
        patches.append(patch("bot.cogs.puzzles.ChoiceView", view_cls))
    if confirm_cls is not None:
        patches.append(patch("bot.cogs.puzzles.ConfirmView", confirm_cls))
    for p in patches:
        p.start()
    try:
        await asyncio.wait_for(Puzzles.make_target.callback(cog, ctx, *args), timeout=5)
    finally:
        for p in patches:
            p.stop()


def _sent(ctx):
    texts = [c.args[0] for c in ctx.send.await_args_list if c.args]
    texts += [c.args[0] for c in ctx.channel.send.await_args_list if c.args]
    return texts


def _held_puzzles(*ids):
    from bot.core.locks import _PUZZLE_LOCKS
    return {pid for pid in ids if _PUZZLE_LOCKS[pid].locked()}


def _group_held(gid):
    from bot.core.locks import _GROUP_LOCKS
    return _GROUP_LOCKS[gid].locked()


def _fake_choice_view(value):
    """A ChoiceView stand-in whose wait() resolves to `value` (None = timeout)."""
    made = []

    class _View:
        def __init__(self, author_id, choices, *, timeout=30.0):
            self.author_id = author_id
            self.choices = choices
            self.value = None
            self.message = None
            made.append(self)

        async def wait(self):
            self.value = value

    return _View, made


def _fake_confirm_view(value):
    """A ConfirmView stand-in whose wait() resolves to `value` (True confirm,
    False cancel, None timeout)."""
    made = []

    class _View:
        def __init__(self, author_id, *, timeout=30.0, confirm_label="Confirm delete"):
            self.author_id = author_id
            self.confirm_label = confirm_label
            self.value = None
            self.message = None
            made.append(self)

        async def wait(self):
            self.value = value

    return _View, made


@pytest.mark.asyncio
@pytest.mark.parametrize("args, new_type", [
    ((), "Metapuzzle"),
    (("META",), "Metapuzzle"),
    (("capstone",), "Capstone"),
    (("BOG001", "Runaround"), "Runaround"),     # code first, type second
    (("runaround", "bog001"), "Runaround"),     # type first, code any case
])
async def test_make_target_cmd_promotes_bare_group(args, new_type):
    stale_puzzle = make_puzzle(id=50, name="Lily", tags=[7001])
    fresh_puzzle = make_puzzle(id=50, name="Lily", tags=[7001])
    group = _round(id=7001, name="Bog", type="Group", target_puzzle_id=0, group_code="BOG001")
    done = _round(id=7001, name="Bog", type=new_type, target_puzzle_id=50, group_code="BOG001")
    cog, hunt, env = _cog(puzzle=stale_puzzle)
    seen = {}

    async def fake_make(guild, h, tg, p, *, new_type=None, old_target="keep"):
        seen["held"] = _held_puzzles(50)
        seen["group_held"] = _group_held(7001)
        return done, "2 puzzles now feed it.", None

    cog.service.make_group_target = AsyncMock(side_effect=fake_make)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {50: fresh_puzzle})
    await _run(cog, ctx, rdb, pdb, *args)

    cog.service.make_group_target.assert_awaited_once_with(
        ctx.guild, hunt, group, fresh_puzzle, new_type=new_type, old_target="keep")
    # The puzzle passed is the one re-read under the locks, not the stale copy.
    assert cog.service.make_group_target.await_args.args[3] is fresh_puzzle
    assert seen == {"held": {50}, "group_held": True}
    kind = {"Metapuzzle": "meta", "Capstone": "capstone", "Runaround": "runaround"}[new_type]
    assert (f":white_check_mark: Lily is now the {kind} of Bog. 2 puzzles now feed it."
            in _sent(ctx))
    assert env["tag_group"] is done and env["channel_type"] == new_type
    assert env["puzzle"] is fresh_puzzle
    # Changed 2026-11-30 (S3): the pin is make_group_target's to refresh (its
    # step 7, which the web route relies on too); the edge refreshed it again.
    cog.info.assert_not_awaited()
    cog.service.refresh_matching_tab_safe.assert_not_called()   # the seam's job (S1)


@pytest.mark.asyncio
async def test_make_target_cmd_needs_code_with_two_groups():
    puzzle = make_puzzle(id=51, name="Reed", tags=[7001, 7002])
    bog = _round(id=7001, name="Bog", type="Group", target_puzzle_id=0, group_code="BOG001")
    fen = _round(id=7002, name="Fen", type="Group", target_puzzle_id=0, group_code="FEN002")
    groups = {7001: bog, 7002: fen}

    # No code: list the choices and stop.
    cog, hunt, env = _cog(puzzle=puzzle)
    ctx = _ctx()
    rdb, pdb = _dbs(groups, {51: puzzle})
    await _run(cog, ctx, rdb, pdb)
    cog.service.make_group_target.assert_not_awaited()
    [text] = _sent(ctx)
    assert text.startswith(":x:") and "Bog (BOG001)" in text and "Fen (FEN002)" in text

    # A code that isn't one of its groups: say so.
    cog, hunt, env = _cog(puzzle=puzzle)
    ctx = _ctx()
    await _run(cog, ctx, rdb, pdb, "NOPE99")
    cog.service.make_group_target.assert_not_awaited()
    [text] = _sent(ctx)
    assert text.startswith(":x:") and "NOPE99" in text

    # The right code picks that group (the second, so "first group" can't pass).
    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.make_group_target = AsyncMock(return_value=(fen, "", None))
    ctx = _ctx()
    await _run(cog, ctx, rdb, pdb, "fen002")
    cog.service.make_group_target.assert_awaited_once()
    assert cog.service.make_group_target.await_args.args[2] is fen


@pytest.mark.asyncio
async def test_make_target_cmd_excludes_a_group_it_already_targets():
    """A meta that also feeds one other group. Changed 2026-11-29 (item 4b): in
    its own channel with NO code, the group it targets is the one meant (the
    other group was always refused, target_elsewhere: a puzzle targets one
    group), so it says it already is the target. A code for the other group
    still picks that group, which the service then judges."""
    puzzle = make_puzzle(id=52, name="Moss", tags=[7001, 7003], is_target=True)
    own = _round(id=7003, name="Mossy", type="Metapuzzle", target_puzzle_id=52,
                 group_code="MOS003")
    bog = _round(id=7001, name="Bog", type="Group", target_puzzle_id=0, group_code="BOG001")
    rdb, pdb = _dbs({7001: bog, 7003: own}, {52: puzzle})

    cog, hunt, env = _cog(puzzle=puzzle)
    ctx = _ctx()
    await _run(cog, ctx, rdb, pdb)
    cog.service.make_group_target.assert_not_awaited()
    assert _sent(ctx) == [":x: This puzzle is already the meta of Mossy."]

    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.make_group_target = AsyncMock(return_value=(bog, "", None))
    ctx = _ctx()
    await _run(cog, ctx, rdb, pdb, "BOG001")
    assert cog.service.make_group_target.await_args.args[2] is bog

    # Naming its own group says it already is the target.
    cog, hunt, env = _cog(puzzle=puzzle)
    ctx = _ctx()
    await _run(cog, ctx, rdb, pdb, "MOS003")
    cog.service.make_group_target.assert_not_awaited()
    assert ":x: This puzzle is already the meta of Mossy." in _sent(ctx)


@pytest.mark.asyncio
@pytest.mark.parametrize("group_type, choice", [
    ("Metapuzzle", "keep"),
    ("Metapuzzle", "remove"),
    ("Capstone", "keep"),
])
async def test_make_target_cmd_swap_prompts_and_passes_choice(group_type, choice):
    puzzle = make_puzzle(id=53, name="New", tags=[7001])
    old = make_puzzle(id=60, name="Old", tags=[7001], is_target=True)
    group = _round(id=7001, name="Bog", type=group_type, target_puzzle_id=60,
                   group_code="BOG001")
    done = _round(id=7001, name="Bog", type=group_type, target_puzzle_id=53,
                  group_code="BOG001")
    cog, hunt, env = _cog(puzzle=puzzle)
    seen = {}

    async def fake_make(guild, h, tg, p, *, new_type=None, old_target="keep"):
        seen["held"] = _held_puzzles(53)
        return done, "", None

    cog.service.make_group_target = AsyncMock(side_effect=fake_make)
    view_cls, made = _fake_choice_view(choice)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {53: puzzle, 60: old})
    await _run(cog, ctx, rdb, pdb, view_cls=view_cls)

    [view] = made
    assert [(k, label) for k, label, _ in view.choices] == [
        ("keep", "Keep Old in Bog"), ("remove", "Remove Old from Bog"),
        ("delete", "Delete Old"), ("cancel", "Cancel")]
    assert view.author_id == ctx.author.id
    # A swap with no type change keeps the other puzzles' tags, and says so.
    assert _sent(ctx)[0].endswith("The other puzzles in Bog keep their tags.")
    assert "reset" not in _sent(ctx)[0]
    # Swap keeps the type: no new_type unless a word was given.
    cog.service.make_group_target.assert_awaited_once_with(
        ctx.guild, hunt, group, puzzle, new_type=None, old_target=choice)
    assert seen == {"held": {53}}
    kind = {"Metapuzzle": "meta", "Capstone": "capstone"}[group_type]
    assert f":white_check_mark: New is now the {kind} of Bog." in _sent(ctx)


@pytest.mark.asyncio
async def test_make_target_cmd_swap_with_type_word_retypes():
    puzzle = make_puzzle(id=54, name="New", tags=[7001])
    old = make_puzzle(id=60, name="Old", tags=[7001], is_target=True)
    group = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=60)
    done = _round(id=7001, name="Bog", type="Capstone", target_puzzle_id=54)
    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.make_group_target = AsyncMock(return_value=(done, "", None))
    view_cls, made = _fake_choice_view("keep")
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {54: puzzle, 60: old})
    await _run(cog, ctx, rdb, pdb, "capstone", view_cls=view_cls)
    # A retype does reset the tags: the prompt names the new type's default.
    assert made[0].choices[0][1] == "Keep Old in Bog"
    assert _sent(ctx)[0].endswith(
        "Changing it to a capstone also resets every puzzle in Bog to the informs tag "
        "(the default for a capstone).")
    cog.service.make_group_target.assert_awaited_once_with(
        ctx.guild, hunt, group, puzzle, new_type="Capstone", old_target="keep")


@pytest.mark.asyncio
async def test_make_target_cmd_target_changed_while_choosing():
    """The user chose about Old; under the locks the group's target is now
    someone else: don't act on the stale choice."""
    puzzle = make_puzzle(id=55, name="New", tags=[7001])
    old = make_puzzle(id=60, name="Old", tags=[7001], is_target=True)
    stale = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=60)
    fresh = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=61)
    cog, hunt, env = _cog(puzzle=puzzle)
    view_cls, made = _fake_choice_view("remove")
    ctx = _ctx()
    reads = {"n": 0}
    rdb, pdb = _dbs({7001: stale}, {55: puzzle, 60: old})

    def group_by(**kw):   # pre-lock read sees Old, every later read sees 61
        reads["n"] += 1
        return stale if reads["n"] == 1 else fresh

    rdb.get_by_attr.side_effect = group_by
    await _run(cog, ctx, rdb, pdb, view_cls=view_cls)
    cog.service.make_group_target.assert_not_awaited()
    assert (":x: Bog's target changed while you were choosing — run `!make_target` again."
            in _sent(ctx))
    cog.info.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", ["cancel", None])   # None = the prompt timed out
async def test_make_target_cmd_cancel_does_nothing(choice):
    puzzle = make_puzzle(id=56, name="New", tags=[7001])
    old = make_puzzle(id=60, name="Old", tags=[7001], is_target=True)
    group = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=60)
    cog, hunt, env = _cog(puzzle=puzzle)
    view_cls, made = _fake_choice_view(choice)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {56: puzzle, 60: old})
    with patch("bot.cogs.puzzles.run_group_locked", AsyncMock()) as locked:
        await _run(cog, ctx, rdb, pdb, view_cls=view_cls)
    assert len(made) == 1
    locked.assert_not_awaited()                      # no locks taken at all
    cog.service.make_group_target.assert_not_awaited()
    cog.info.assert_not_awaited()
    assert ":x: Cancelled — nothing changed." in _sent(ctx)


@pytest.mark.asyncio
@pytest.mark.parametrize("code, expected", [
    ("already_target", ":x: This puzzle is already the meta of Bog."),
    ("not_member", ":x: This puzzle isn't tagged to Bog."),
    ("target_elsewhere", ":x: This puzzle is already another group's target"),
    ("is_mini", ":x: This puzzle is part of a minimeta"),
    ("is_minimeta", ":x: This puzzle is a minimeta"),
    ("type_needed", ":x: Bog has no target yet"),
    ("bad_type", ":x: That isn't a target type"),
    ("target_missing", ":x: Bog's current target can't be found"),
])
async def test_make_target_cmd_maps_refusal_codes(code, expected):
    puzzle = make_puzzle(id=57, name="New", tags=[7001])
    old = make_puzzle(id=60, name="Old", tags=[7001], is_target=True)
    group = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=60)
    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.make_group_target = AsyncMock(side_effect=RuntimeError(code))
    view_cls, _ = _fake_choice_view("keep")
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {57: puzzle, 60: old})
    await _run(cog, ctx, rdb, pdb, view_cls=view_cls)

    prompt, text = _sent(ctx)                        # the swap prompt, then the reply
    assert prompt.startswith("Old is currently the meta of Bog.")
    assert text.startswith(expected)
    assert code not in text                          # never the raw code
    cog.info.assert_not_awaited()
    cog.service.refresh_matching_tab_safe.assert_not_called()
    assert env["tag_group"] is None


@pytest.mark.asyncio
async def test_make_target_cmd_unknown_error_is_shown_as_is():
    puzzle = make_puzzle(id=58, name="New", tags=[7001])
    group = _round(id=7001, name="Bog", type="Group", target_puzzle_id=0)
    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.make_group_target = AsyncMock(side_effect=RuntimeError("something odd"))
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {58: puzzle})
    await _run(cog, ctx, rdb, pdb)
    assert _sent(ctx) == [":x: something odd"]


@pytest.mark.asyncio
async def test_make_target_cmd_sheet_warning_still_succeeds():
    puzzle = make_puzzle(id=59, name="Lily", tags=[7001])
    group = _round(id=7001, name="Bog", type="Group", target_puzzle_id=0)
    done = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=59)
    cog, hunt, env = _cog(puzzle=puzzle)
    exc = SheetRefreshError([7001])
    groups = {7001: group}

    async def fake_make(*a, **kw):
        groups[7001] = done           # committed before the sheet step failed
        raise exc

    cog.service.make_group_target = AsyncMock(side_effect=fake_make)
    ctx = _ctx()
    rdb, pdb = _dbs(groups, {59: puzzle})
    await _run(cog, ctx, rdb, pdb)

    assert ":white_check_mark: Lily is now the meta of Bog." in _sent(ctx)
    assert env["tag_group"] is done
    cog.info.assert_not_awaited()   # S3: the service's step 7 refreshed it, before raising
    cog._warn_stale_sheets.assert_awaited_once_with(ctx, exc)
    cog.service.refresh_matching_tab_safe.assert_not_called()   # the seam's job (S1)


@pytest.mark.asyncio
async def test_make_target_cmd_outside_a_puzzle_channel():
    cog, hunt, env = _cog(puzzle=None)
    ctx = _ctx()
    rdb, pdb = _dbs({}, {})
    await _run(cog, ctx, rdb, pdb)
    assert _sent(ctx) == [":x: This doesn't appear to be a puzzle."]
    cog.service.make_group_target.assert_not_awaited()


@pytest.mark.asyncio
async def test_make_target_cmd_swap_labels_fit_discord_limit():
    """Discord rejects a button label over 80 chars: long names are cut with an
    ellipsis, while the prompt text still names both puzzles in full."""
    long_old = "O" * 95
    long_group = "G" * 95
    puzzle = make_puzzle(id=70, name="New", tags=[7001])
    old = make_puzzle(id=60, name=long_old, tags=[7001], is_target=True)
    group = _round(id=7001, name=long_group, type="Capstone", target_puzzle_id=60)
    cog, hunt, env = _cog(puzzle=puzzle)
    view_cls, made = _fake_choice_view("cancel")
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {70: puzzle, 60: old})
    await _run(cog, ctx, rdb, pdb, view_cls=view_cls)

    # Changed 2026-11-29: names are cut per name (puzzle 25, group 20, each
    # ending "…" when cut), not just the whole label at Discord's 80.
    labels = [label for _, label, _ in made[0].choices]
    assert all(len(label) <= 80 for label in labels)
    old_cut, group_cut = "O" * 24 + "…", "G" * 19 + "…"
    assert labels == [f"Keep {old_cut} in {group_cut}", f"Remove {old_cut} from {group_cut}",
                      f"Delete {old_cut}", "Cancel"]
    assert long_old in _sent(ctx)[0] and long_group in _sent(ctx)[0]


@pytest.mark.asyncio
async def test_make_target_cmd_swap_labels_keep_names_at_the_cap_whole():
    """A puzzle name of exactly 25 and a group name of exactly 20 are not cut;
    one character more is."""
    puzzle = make_puzzle(id=72, name="New", tags=[7001])
    old = make_puzzle(id=60, name="P" * 25, tags=[7001], is_target=True)
    group = _round(id=7001, name="G" * 21, type="Capstone", target_puzzle_id=60)
    cog, hunt, env = _cog(puzzle=puzzle)
    view_cls, made = _fake_choice_view("cancel")
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {72: puzzle, 60: old})
    await _run(cog, ctx, rdb, pdb, view_cls=view_cls)
    assert made[0].choices[0][1] == f"Keep {'P' * 25} in {'G' * 19}…"


@pytest.mark.asyncio
async def test_make_target_cmd_retypes_the_group_it_targets():
    """Changed 2026-11-29 (item 4b): naming a different type for the group it
    already targets retypes the group (the !convert_to_<type> path: the
    puzzle-keyed convert under the convert locks), instead of pointing at
    that command. The same type, or no word, still says it already is."""
    puzzle = make_puzzle(id=71, name="Moss", tags=[7003], is_target=True)
    own = _round(id=7003, name="Mossy", type="Metapuzzle", target_puzzle_id=71,
                 group_code="MOS003")
    retyped = _round(id=7003, name="Mossy", type="Capstone", target_puzzle_id=71,
                     group_code="MOS003")
    rdb, pdb = _dbs({7003: own}, {71: puzzle})

    cog, hunt, env = _cog(puzzle=puzzle)
    seen = {}

    async def fake_convert(guild, h, p, new_type):
        seen["held"] = _held_puzzles(71)
        return retyped, "flipped 2 feeds → informs"

    cog.service.convert_to_type = AsyncMock(side_effect=fake_convert)
    ctx = _ctx()
    await _run(cog, ctx, rdb, pdb, "capstone")
    cog.service.convert_to_type.assert_awaited_once_with(ctx.guild, hunt, puzzle, "Capstone")
    assert seen == {"held": {71}}
    cog.service.make_group_target.assert_not_awaited()
    assert _sent(ctx) == [":white_check_mark: Moss is now the capstone of Mossy. "
                          "flipped 2 feeds → informs"]
    assert env["tag_group"] is retyped and env["channel_type"] == "Capstone"
    cog.info.assert_awaited_once_with(ctx, update=True)

    for args in (("meta", "MOS003"), ()):
        cog, hunt, env = _cog(puzzle=puzzle)
        cog.service.convert_to_type = AsyncMock()
        ctx = _ctx()
        await _run(cog, ctx, rdb, pdb, *args)
        cog.service.convert_to_type.assert_not_awaited()
        assert _sent(ctx) == [":x: This puzzle is already the meta of Mossy."]


@pytest.mark.asyncio
async def test_make_target_cmd_delete_confirms_then_passes_delete():
    puzzle = make_puzzle(id=57, name="New", tags=[7001])
    old = make_puzzle(id=60, name="Old", tags=[7001], is_target=True)
    group = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=60)
    done = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=57)
    cog, hunt, env = _cog(puzzle=puzzle)
    puzzles = {57: puzzle, 60: old}

    async def fake_make(guild, h, tg, p, *, new_type=None, old_target="keep"):
        from bot.core.puzzle_service import OldTargetDeletion
        return done, "", OldTargetDeletion(True, "Old was deleted.")

    cog.service.make_group_target = AsyncMock(side_effect=fake_make)
    view_cls, made = _fake_choice_view("delete")
    confirm_cls, confirms = _fake_confirm_view(True)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, puzzles)
    await _run(cog, ctx, rdb, pdb, view_cls=view_cls, confirm_cls=confirm_cls)

    # Two prompts: the choice, then a confirmation naming what is deleted.
    assert len(made) == 1 and len(confirms) == 1
    assert confirms[0].author_id == ctx.author.id
    assert confirms[0].confirm_label == "Delete Old"
    sent = _sent(ctx)
    assert ("This deletes Old: its channel (and chat history), its sheet, and its record. "
            "This can't be undone.") in sent
    cog.service.make_group_target.assert_awaited_once_with(
        ctx.guild, hunt, group, puzzle, new_type=None, old_target="delete")
    assert ":white_check_mark: New is now the meta of Bog. Old was deleted." in sent


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [False, None])   # None = the confirmation timed out
async def test_make_target_cmd_delete_cancelled_at_confirm_does_nothing(answer):
    puzzle = make_puzzle(id=58, name="New", tags=[7001])
    old = make_puzzle(id=60, name="Old", tags=[7001], is_target=True)
    group = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=60)
    cog, hunt, env = _cog(puzzle=puzzle)
    view_cls, made = _fake_choice_view("delete")
    confirm_cls, confirms = _fake_confirm_view(answer)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {58: puzzle, 60: old})
    with patch("bot.cogs.puzzles.run_group_locked", AsyncMock()) as locked:
        await _run(cog, ctx, rdb, pdb, view_cls=view_cls, confirm_cls=confirm_cls)
    assert len(confirms) == 1
    locked.assert_not_awaited()                      # no locks taken at all
    cog.service.make_group_target.assert_not_awaited()
    cog.info.assert_not_awaited()
    assert ":x: Cancelled — nothing changed." in _sent(ctx)


@pytest.mark.asyncio
async def test_make_target_cmd_keep_and_remove_skip_the_confirmation():
    puzzle = make_puzzle(id=59, name="New", tags=[7001])
    old = make_puzzle(id=60, name="Old", tags=[7001], is_target=True)
    group = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=60)
    done = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=59)
    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.make_group_target = AsyncMock(return_value=(done, "", None))
    view_cls, _made = _fake_choice_view("remove")
    confirm_cls, confirms = _fake_confirm_view(True)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {59: puzzle, 60: old})
    await _run(cog, ctx, rdb, pdb, view_cls=view_cls, confirm_cls=confirm_cls)
    assert confirms == []
    assert not any("was deleted" in t for t in _sent(ctx))


@pytest.mark.asyncio
async def test_make_target_cmd_delete_stale_choice_is_refused():
    """The user confirmed deleting Old; under the locks the target is someone
    else: nothing is deleted."""
    puzzle = make_puzzle(id=61, name="New", tags=[7001])
    old = make_puzzle(id=60, name="Old", tags=[7001], is_target=True)
    stale = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=60)
    fresh = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=62)
    cog, hunt, env = _cog(puzzle=puzzle)
    view_cls, _made = _fake_choice_view("delete")
    confirm_cls, _confirms = _fake_confirm_view(True)
    ctx = _ctx()
    reads = {"n": 0}
    rdb, pdb = _dbs({7001: stale}, {61: puzzle, 60: old})

    def group_by(**kw):
        reads["n"] += 1
        return stale if reads["n"] == 1 else fresh

    rdb.get_by_attr.side_effect = group_by
    await _run(cog, ctx, rdb, pdb, view_cls=view_cls, confirm_cls=confirm_cls)
    cog.service.make_group_target.assert_not_awaited()
    assert (":x: Bog's target changed while you were choosing — run `!make_target` again."
            in _sent(ctx))


def _delete_setup(pid):
    puzzle = make_puzzle(id=pid, name="New", tags=[7001])
    old = make_puzzle(id=60, name="Old", tags=[7001], is_target=True)
    group = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=60)
    done = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=pid)
    return puzzle, old, group, done


NOT_DELETED = ("Old could not be deleted (its sheet delete failed); it is now a loose "
               "puzzle — run `!delete_puzzle` in its channel to retry.")


@pytest.mark.asyncio
async def test_make_target_cmd_failed_delete_reports_success_and_how_to_retry():
    """The swap committed but the old target survived: report the swap, never
    claim the deletion, and say how to retry."""
    from bot.core.puzzle_service import OldTargetDeletion
    puzzle, old, group, done = _delete_setup(63)
    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.make_group_target = AsyncMock(
        return_value=(done, "", OldTargetDeletion(False, NOT_DELETED)))
    view_cls, _made = _fake_choice_view("delete")
    confirm_cls, _confirms = _fake_confirm_view(True)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {63: puzzle, 60: old})
    await _run(cog, ctx, rdb, pdb, view_cls=view_cls, confirm_cls=confirm_cls)
    sent = _sent(ctx)
    assert ":white_check_mark: New is now the meta of Bog." in sent
    assert f":warning: {NOT_DELETED}" in sent
    assert not any("was deleted" in t for t in sent)


@pytest.mark.asyncio
async def test_make_target_cmd_delete_outcome_rides_on_sheet_refresh_error():
    from bot.core.puzzle_service import OldTargetDeletion
    puzzle, old, group, done = _delete_setup(64)
    cog, hunt, env = _cog(puzzle=puzzle)
    groups = {7001: group}
    exc = SheetRefreshError([9])
    exc.old_target_deletion = OldTargetDeletion(True, "Old was deleted.")

    async def fake_make(*a, **kw):
        groups[7001] = done
        raise exc

    cog.service.make_group_target = AsyncMock(side_effect=fake_make)
    view_cls, _made = _fake_choice_view("delete")
    confirm_cls, _confirms = _fake_confirm_view(True)
    ctx = _ctx()
    rdb, pdb = _dbs(groups, {64: puzzle, 60: old})
    await _run(cog, ctx, rdb, pdb, view_cls=view_cls, confirm_cls=confirm_cls)
    assert ":white_check_mark: New is now the meta of Bog. Old was deleted." in _sent(ctx)
    cog._warn_stale_sheets.assert_awaited_once()


# --- Refuse before prompting (2026-11-29 feedback) -----------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("code, expected", [
    ("is_minimeta", ":x: This puzzle is a minimeta, so it can't be a group's target."),
    ("is_mini", ":x: This puzzle is part of a minimeta"),
    ("target_elsewhere", ":x: This puzzle is already another group's target"),
])
async def test_make_target_cmd_refuses_before_any_prompt(code, expected):
    """Seen live: the Keep/Remove/Delete buttons appeared, then the minimeta
    refusal. The side-effect-free check runs first, so no ChoiceView is shown."""
    puzzle = make_puzzle(id=80, name="New", tags=[7001])
    old = make_puzzle(id=60, name="Old", tags=[7001], is_target=True)
    group = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=60)
    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.check_group_target = MagicMock(side_effect=RuntimeError(code))
    view_cls, made = _fake_choice_view("keep")
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {80: puzzle, 60: old})
    with patch("bot.cogs.puzzles.run_group_locked", AsyncMock()) as locked:
        await _run(cog, ctx, rdb, pdb, view_cls=view_cls)
    assert made == []
    locked.assert_not_awaited()
    cog.service.make_group_target.assert_not_awaited()
    [text] = _sent(ctx)
    assert text.startswith(expected)
    cog.service.check_group_target.assert_called_once_with(
        group, puzzle, new_type=None, old_target="keep")


@pytest.mark.asyncio
async def test_make_target_cmd_promote_check_gets_the_default_type():
    puzzle = make_puzzle(id=81, name="Lily", tags=[7001])
    group = _round(id=7001, name="Bog", type="Group", target_puzzle_id=0)
    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.check_group_target = MagicMock(side_effect=RuntimeError("is_mini"))
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {81: puzzle})
    await _run(cog, ctx, rdb, pdb)
    cog.service.check_group_target.assert_called_once_with(
        group, puzzle, new_type="Metapuzzle", old_target="keep")
    cog.service.make_group_target.assert_not_awaited()


# --- !make_target in a group's chat channel (2026-11-29, item 4a/4c) ---------


def _chat_cog(group):
    cog, hunt, env = _cog(puzzle=None)
    env["tag_group"] = group
    cog._promote_plain_group = AsyncMock()
    return cog, hunt, env


@pytest.mark.asyncio
@pytest.mark.parametrize("args, new_type", [
    ((), "Metapuzzle"), (("capstone",), "Capstone"), (("runaround", "BOG001"), "Runaround")])
async def test_make_target_cmd_in_plain_group_chat_promotes_the_group(args, new_type):
    group = _round(id=7001, name="Bog", type="Group", target_puzzle_id=0, group_code="BOG001")
    cog, hunt, env = _chat_cog(group)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {})
    await _run(cog, ctx, rdb, pdb, *args)
    # The same path !convert_to_metapuzzle takes in a plain Group's chat.
    cog._promote_plain_group.assert_awaited_once_with(ctx, group, new_type)
    cog.service.make_group_target.assert_not_awaited()


@pytest.mark.asyncio
async def test_make_target_cmd_in_group_chat_with_another_groups_code_refuses():
    group = _round(id=7001, name="Bog", type="Group", target_puzzle_id=0, group_code="BOG001")
    cog, hunt, env = _chat_cog(group)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {})
    await _run(cog, ctx, rdb, pdb, "FEN002")
    cog._promote_plain_group.assert_not_awaited()
    [text] = _sent(ctx)
    assert text.startswith(":x: This is Bog's channel.")


@pytest.mark.asyncio
@pytest.mark.parametrize("args", [(), ("meta",)])
async def test_make_target_cmd_in_kept_chat_explains(args):
    target = make_puzzle(id=90, name="Real Meta", tags=[7001], is_target=True)
    target.channel_mention = "<#90>"
    group = _round(id=7001, name="Beta", type="Metapuzzle", target_puzzle_id=90)
    cog, hunt, env = _chat_cog(group)
    cog.service.convert_to_type = AsyncMock()
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {90: target})
    await _run(cog, ctx, rdb, pdb, *args)
    assert _sent(ctx) == [
        ":information_source: This is Beta's general channel; its meta is <#90>. Run "
        "`!make_target` in a puzzle's channel to make that puzzle the meta instead."]
    cog.service.convert_to_type.assert_not_awaited()
    cog._promote_plain_group.assert_not_awaited()
    cog.service.make_group_target.assert_not_awaited()


@pytest.mark.asyncio
async def test_make_target_cmd_in_kept_chat_with_new_type_retypes():
    target = make_puzzle(id=91, name="Real Meta", tags=[7001], is_target=True)
    group = _round(id=7001, name="Beta", type="Metapuzzle", target_puzzle_id=91)
    retyped = _round(id=7001, name="Beta", type="Runaround", target_puzzle_id=91)
    cog, hunt, env = _chat_cog(group)
    seen = {}

    async def fake_convert(guild, h, p, new_type):
        seen["held"] = _held_puzzles(91)
        return retyped, ""

    cog.service.convert_to_type = AsyncMock(side_effect=fake_convert)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {91: target})
    await _run(cog, ctx, rdb, pdb, "runaround")
    cog.service.convert_to_type.assert_awaited_once_with(ctx.guild, hunt, target, "Runaround")
    assert seen == {"held": {91}}
    assert _sent(ctx) == [":white_check_mark: Real Meta is now the runaround of Beta."]
    # This chat's pin (the group welcome) is refreshed for the new kind.
    cog.info.assert_awaited_once_with(ctx, update=True)
    # The re-edge may have placed answers: Meta Matching is refreshed once.
    cog.service.refresh_matching_tab_safe.assert_not_called()   # the seam's job (S1)


@pytest.mark.asyncio
async def test_make_target_cmd_retype_refuses_when_target_moved_under_the_lock():
    target = make_puzzle(id=92, name="Real Meta", tags=[7001], is_target=True)
    group = _round(id=7001, name="Beta", type="Metapuzzle", target_puzzle_id=92)
    cog, hunt, env = _chat_cog(group)
    cog.service.convert_to_type = AsyncMock()
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {92: target})
    rdb.get_by_attr.side_effect = lambda **kw: None if "target_puzzle_id" in kw else group
    await _run(cog, ctx, rdb, pdb, "capstone")
    cog.service.convert_to_type.assert_not_awaited()
    assert _sent(ctx) == [":x: Beta's target changed — run `!make_target` again."]
    cog.service.refresh_matching_tab_safe.assert_not_called()


@pytest.mark.asyncio
async def test_make_target_cmd_retype_sheet_warning_still_succeeds():
    target = make_puzzle(id=93, name="Real Meta", tags=[7001], is_target=True)
    group = _round(id=7001, name="Beta", type="Metapuzzle", target_puzzle_id=93)
    cog, hunt, env = _chat_cog(group)
    exc = SheetRefreshError([7001])
    cog.service.convert_to_type = AsyncMock(side_effect=exc)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {93: target})
    await _run(cog, ctx, rdb, pdb, "capstone")
    assert ":white_check_mark: Real Meta is now the meta of Beta." in _sent(ctx)
    cog._warn_stale_sheets.assert_awaited_once_with(ctx, exc)
    cog.service.refresh_matching_tab_safe.assert_not_called()   # the seam's job (S1)


@pytest.mark.asyncio
async def test_retype_refuses_when_the_puzzle_now_targets_a_different_group():
    """The retype re-check is keyed on THE group: if, while waiting for the
    locks, the puzzle stopped being this group's target and became another
    group's, the retype must not go ahead on the other group."""
    target = make_puzzle(id=71, is_target=True, tags=[7003])
    cog, _hunt, _env = _cog(puzzle=target)
    cog.service.convert_to_type = AsyncMock()
    other = _round(id=9999, name="Elsewhere", type="Metapuzzle", target_puzzle_id=71)

    with patch("bot.cogs.puzzles.PuzzleJsonDb") as pdb, \
         patch("bot.cogs.puzzles.TagGroupJsonDb") as rdb, \
         patch("bot.cogs.puzzles.convert_lock_ids", return_value={71}), \
         patch("bot.cogs.puzzles.puzzles_lock") as plock:
        plock.return_value.__aenter__ = AsyncMock(return_value=None)
        plock.return_value.__aexit__ = AsyncMock(return_value=False)
        pdb.get_by_attr.return_value = target
        rdb.get_by_attr.return_value = other
        with pytest.raises(RuntimeError, match="target_changed"):
            await cog._convert_to_type_locked(_ctx(), target, "Capstone", require_target=7003)
    cog.service.convert_to_type.assert_not_awaited()


@pytest.mark.asyncio
async def test_make_target_cmd_typed_targetless_group_keeps_its_type():
    # Review 2026-11-29 G2: a Capstone left targetless by an aborted swap
    # must not be retyped to Metapuzzle by a bare !make_target.
    puzzle = make_puzzle(id=82, name="Lily", tags=[7001])
    group = _round(id=7001, name="Bog", type="Capstone", target_puzzle_id=0)
    done = _round(id=7001, name="Bog", type="Capstone", target_puzzle_id=82)
    cog, hunt, env = _cog(puzzle=puzzle)
    cog.service.check_group_target = MagicMock(return_value=("Capstone", None))
    cog.service.make_group_target = AsyncMock(return_value=(done, "", None))
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {82: puzzle})
    await _run(cog, ctx, rdb, pdb)
    cog.service.check_group_target.assert_called_once_with(
        group, puzzle, new_type=None, old_target="keep")
    cog.service.make_group_target.assert_awaited_once_with(
        ctx.guild, hunt, group, puzzle, new_type=None, old_target="keep")


@pytest.mark.asyncio
@pytest.mark.parametrize("args, new_type", [((), "Capstone"), (("meta",), "Metapuzzle")])
async def test_make_target_cmd_in_typed_targetless_chat_keeps_the_type(args, new_type):
    # G2 (group-chat path): a Capstone left targetless by a failed swap is
    # promoted as a Capstone, not defaulted to Metapuzzle; a type word still
    # changes it.
    group = _round(id=7001, name="Bog", type="Capstone", target_puzzle_id=0, group_code="BOG001")
    cog, hunt, env = _chat_cog(group)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {})
    await _run(cog, ctx, rdb, pdb, *args)
    cog._promote_plain_group.assert_awaited_once_with(ctx, group, new_type)


@pytest.mark.asyncio
async def test_make_target_cmd_refreshes_the_pin_once():
    """S3: !make_target refreshed this channel's pin twice, once in the service
    (make_group_target step 7) and again at the edge. The service's stays."""
    puzzle = make_puzzle(id=50, name="Lily", tags=[7001])
    group = _round(id=7001, name="Bog", type="Group", target_puzzle_id=0, group_code="BOG001")
    done = _round(id=7001, name="Bog", type="Metapuzzle", target_puzzle_id=50,
                  group_code="BOG001")
    cog, hunt, _env = _cog(puzzle=puzzle)
    cog.service.notifier.refresh_info = AsyncMock()

    async def fake_make(guild, h, tg, p, *, new_type=None, old_target="keep"):
        await cog.service.notifier.refresh_info(guild, h, p)   # stands in for step 7
        return done, "", None

    cog.service.make_group_target = AsyncMock(side_effect=fake_make)
    ctx = _ctx()
    rdb, pdb = _dbs({7001: group}, {50: puzzle})
    await _run(cog, ctx, rdb, pdb)

    assert cog.service.notifier.refresh_info.await_count + cog.info.await_count == 1


async def test_a_slash_invocation_defers_before_answering():
    """As a slash command the swap can take longer than Discord's 3-second
    interaction window (sheet work, a confirm prompt), so it defers first."""
    p = make_puzzle(id=5, name="Foo", tags=[])
    cog, _hunt, _env = _cog(puzzle=p)
    ctx = _ctx()
    ctx.interaction = MagicMock()
    order = []
    ctx.defer = AsyncMock(side_effect=lambda *a, **k: order.append("defer"))
    ctx.send = AsyncMock(side_effect=lambda *a, **k: order.append("send"))
    rdb, pdb = _dbs({}, {5: p})
    await _run(cog, ctx, rdb, pdb)
    ctx.defer.assert_awaited_once()
    assert order[0] == "defer" and "send" in order


async def test_a_bang_invocation_does_not_defer():
    p = make_puzzle(id=5, name="Foo", tags=[])
    cog, _hunt, _env = _cog(puzzle=p)
    ctx = _ctx()
    ctx.defer = AsyncMock()
    rdb, pdb = _dbs({}, {5: p})
    await _run(cog, ctx, rdb, pdb)
    ctx.defer.assert_not_awaited()


def test_slash_options_have_meaningful_names_and_descriptions():
    """The bang keeps its two positional words (either order); the slash
    options are named for what they take, not `first` / `second`."""
    from bot.cogs.puzzles import Puzzles
    params = Puzzles.make_target.app_command.parameters
    assert [p.display_name for p in params] == ["type", "group_code"]
    assert all(p.description and p.description != "…" for p in params)
    assert not any(p.required for p in params)
