"""`!p A, B, C` and `!add_mini A, B, C`: a typed list is shown back and confirmed
before anything is created, and the whole line is always offered as one name.

Design: docs/superpowers/specs/2026-12-13-name-lists-design.md.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.puzzles import Puzzles
from bot.core.errors import ChannelNameClash
from bot.core.locks import _PUZZLE_LOCKS
from tests.conftest import make_ctx, make_hunt, make_puzzle, make_round


def _fake_view(value):
    """A ChoiceView stand-in that resolves to *value* (None: timed out)."""
    made = []

    class _View:
        def __init__(self, author_id, choices, *, timeout=30.0):
            self.choices = choices
            self.value = None
            self.message = None
            made.append(self)

        async def wait(self):
            self.value = value

    return _View, made


def _sent(ctx):
    return [c.args[0] for c in ctx.send.call_args_list if c.args]


def _cog(*, here=None, group=None):
    """A real Puzzles cog in a hunt channel (here=None), a group's channel
    (here = its target) or a mini's thread (here = the mini)."""
    cog = Puzzles(MagicMock())
    cog.check_available_space = AsyncMock(return_value=True)
    hunt = make_hunt(id=1)
    ctx = make_ctx(message_id=4242)
    ctx.env = None
    cog.environment[4242] = {"channel_type": "Hunt" if here is None else "Puzzle",
                             "hunt": hunt, "tag_group": group, "puzzle": here,
                             "guild": ctx.guild, "guild_data": None, "gsheet_cog": None}
    counter = iter(range(9001, 9100))

    async def create_puzzle(guild, hunt_, round_data, name, **kw):
        return make_puzzle(id=next(counter), name=name, channel_id=next(counter))
    cog.service.create_puzzle = AsyncMock(side_effect=create_puzzle)

    async def create_mini(guild, hunt_, parent, name):
        return make_puzzle(id=next(counter), name=name, channel_id=next(counter), mini_of=parent.id)
    cog.service.create_mini = AsyncMock(side_effect=create_mini)
    cog.service.channel_clash_for = MagicMock(return_value=None)
    cog.service.mini_name_taken = MagicMock(return_value=False)
    cog.info = AsyncMock()
    cog.web_refresh_info = AsyncMock()
    return cog, ctx, hunt


async def _p(cog, ctx, arg, choice, *, duplicates=(), rows=None):
    """Run `!p <arg>` with the prompt resolving to *choice*. *duplicates*: names
    the hunt already has, or a callable(name) for a hunt that changes."""
    view_cls, made = _fake_view(choice)
    is_dup = duplicates if callable(duplicates) else (lambda name: name in duplicates)
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), \
         patch("bot.cogs.puzzles.PuzzleJsonDb") as pdb, \
         patch("bot.core.notifier.DiscordNotifier", MagicMock()):
        pdb.check_duplicates_in_hunt.side_effect = lambda name, hunt_id: is_dup(name)
        pdb.get_by_attr.side_effect = lambda **kw: (rows or {}).get(kw.get("id"))
        await Puzzles.puzzle.callback(cog, ctx, arg=arg)
    return made


def _created(cog):
    return [(c.args[3], c.kwargs["on_channel_clash"]) for c in cog.service.create_puzzle.await_args_list]


# --- !p ------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_a_single_name_is_created_at_once_with_no_prompt():
    cog, ctx, _ = _cog()
    made = await _p(cog, ctx, "Alpha", "list")
    assert made == []                                    # no prompt was built
    assert _created(cog) == [("Alpha", "ask")]


@pytest.mark.asyncio
async def test_a_list_is_shown_back_and_nothing_is_created_until_a_choice():
    cog, ctx, _ = _cog()
    made = await _p(cog, ctx, "Alpha, Beta, Gamma", None)      # the prompt times out
    assert len(made) == 1
    assert [(k, label) for k, label, _style in made[0].choices] == [
        ("list", "Create 3"), ("one", "One puzzle with the whole name"), ("cancel", "Cancel")]
    prompt = _sent(ctx)[0]
    assert prompt.splitlines()[0] == "Create 3 puzzles?"
    assert [line for line in prompt.splitlines() if line.startswith("•")] == [
        "• **Alpha**", "• **Beta**", "• **Gamma**"]
    assert "Or is the whole line one name? **Alpha, Beta, Gamma**" in prompt
    cog.service.create_puzzle.assert_not_awaited()
    assert _sent(ctx)[-1] == ":x: Cancelled. Nothing was created."


@pytest.mark.asyncio
async def test_create_n_makes_each_in_the_order_typed_and_reports_once():
    cog, ctx, _ = _cog()
    await _p(cog, ctx, "Gamma, Alpha, Beta", "list")
    assert _created(cog) == [("Gamma", "suffix"), ("Alpha", "suffix"), ("Beta", "suffix")]
    report = _sent(ctx)[-1]
    assert report.startswith(":white_check_mark: Created 3 puzzles: **Gamma** <#")
    assert report.index("**Gamma**") < report.index("**Alpha**") < report.index("**Beta**")
    assert "Not created" not in report
    assert len(_sent(ctx)) == 2                          # the prompt and one report


@pytest.mark.asyncio
async def test_the_whole_line_can_be_one_name():
    cog, ctx, _ = _cog()
    await _p(cog, ctx, "Hello, World", "one")
    assert _created(cog) == [("Hello, World", "ask")]


@pytest.mark.asyncio
async def test_quotes_keep_a_name_with_a_comma_together():
    """User, 2026-12-14. Alone, it is created at once with no prompt and no quotes;
    in a list it is one of the names."""
    cog, ctx, _ = _cog()
    made = await _p(cog, ctx, '"Hello, World"', "list")
    assert made == []
    assert _created(cog) == [("Hello, World", "ask")]

    cog, ctx, _ = _cog()
    await _p(cog, ctx, '"Hello, World", Alpha', "list")
    assert _created(cog) == [("Hello, World", "suffix"), ("Alpha", "suffix")]


@pytest.mark.asyncio
async def test_a_name_in_quotes_with_no_comma_keeps_its_quotes_as_before():
    cog, ctx, _ = _cog()
    await _p(cog, ctx, '"Heroes"', "list")
    assert _created(cog) == [('"Heroes"', "ask")]


@pytest.mark.asyncio
async def test_cancel_creates_nothing():
    cog, ctx, _ = _cog()
    await _p(cog, ctx, "Alpha, Beta", "cancel")
    cog.service.create_puzzle.assert_not_awaited()
    assert _sent(ctx)[-1] == ":x: Cancelled. Nothing was created."


@pytest.mark.asyncio
async def test_a_name_the_hunt_already_has_is_shown_and_skipped():
    cog, ctx, _ = _cog()
    made = await _p(cog, ctx, "Alpha, Beta, Gamma", "list", duplicates={"Beta"})
    prompt = _sent(ctx)[0]
    assert prompt.splitlines()[0] == "Create 2 puzzles?"
    assert "• **Beta** — already exists, will be skipped" in prompt
    assert made[0].choices[0][:2] == ("list", "Create 2")
    assert [name for name, _mode in _created(cog)] == ["Alpha", "Gamma"]


@pytest.mark.asyncio
async def test_when_every_name_exists_only_the_whole_name_and_cancel_are_offered():
    cog, ctx, _ = _cog()
    made = await _p(cog, ctx, "Alpha, Beta", None, duplicates={"Alpha", "Beta"})
    assert [k for k, _label, _style in made[0].choices] == ["one", "cancel"]


@pytest.mark.asyncio
async def test_a_channel_name_already_taken_is_shown_with_the_name_it_will_get():
    cog, ctx, _ = _cog()
    cog.service.channel_clash_for = MagicMock(
        side_effect=lambda guild, hunt, group, name:
        ChannelNameClash("gamma", "gamma-2") if name == "Gamma" else None)
    await _p(cog, ctx, "Alpha, Gamma", "list")
    prompt = _sent(ctx)[0]
    assert "• **Gamma** — its channel will be named `gamma-2`" in prompt
    assert "• **Alpha**\n" in prompt                  # no note on the other
    assert _created(cog) == [("Alpha", "suffix"), ("Gamma", "suffix")]      # still created


@pytest.mark.asyncio
async def test_a_failure_part_way_does_not_stop_the_rest_and_is_reported():
    """Beta became a duplicate while the prompt was open; Delta's sheet fails."""
    from googleapiclient.errors import HttpError
    cog, ctx, _ = _cog()
    checks = {"Beta": 0}

    def is_dup(name):
        if name != "Beta":
            return False
        checks["Beta"] += 1
        return checks["Beta"] > 1                         # clear in the preview, taken at create

    real = cog.service.create_puzzle.side_effect

    async def create(guild, hunt, round_data, name, **kw):
        if name == "Delta":
            raise HttpError(MagicMock(status=500), b"boom")
        return await real(guild, hunt, round_data, name, **kw)
    cog.service.create_puzzle = AsyncMock(side_effect=create)
    await _p(cog, ctx, "Alpha, Beta, Delta, Gamma", "list", duplicates=is_dup)
    report = _sent(ctx)[-1].splitlines()
    assert report[0].startswith(":white_check_mark: Created 2 puzzles: **Alpha** <#")
    assert "**Gamma**" in report[0]
    assert report[1] == (":x: Not created: **Beta** (already exists); "
                         "**Delta** (its Google sheet could not be created).")


@pytest.mark.asyncio
async def test_a_name_listed_twice_is_made_once_and_said_so():
    cog, ctx, _ = _cog()
    await _p(cog, ctx, "Alpha, Beta, alpha", "list")
    assert "Listed twice, kept once: **Alpha**." in _sent(ctx)[0]
    assert [name for name, _mode in _created(cog)] == ["Alpha", "Beta"]


@pytest.mark.asyncio
async def test_more_names_than_the_cap_creates_nothing():
    from bot.core.name_list import MAX_NAMES
    cog, ctx, _ = _cog()
    made = await _p(cog, ctx, ", ".join(f"P{i}" for i in range(MAX_NAMES + 1)), "list")
    assert made == []
    assert _sent(ctx) == [f":x: That is {MAX_NAMES + 1} names, and I create at most {MAX_NAMES} "
                          "from one line. Nothing was created."]
    cog.service.create_puzzle.assert_not_awaited()


@pytest.mark.asyncio
async def test_in_a_groups_channel_the_puzzles_go_into_that_group():
    group = make_round(id=7, name="Round One")
    target = make_puzzle(id=1, name="Round One", is_target=True)
    cog, ctx, _ = _cog(here=target, group=group)
    await _p(cog, ctx, "Alpha, Beta", "list", rows={1: target})
    assert [c.args[2] for c in cog.service.create_puzzle.await_args_list] == [group, group]


# --- !p in a mini's thread -------------------------------------------------------

def _mini_thread():
    parent = make_puzzle(id=1, name="Parent", channel_id=5001)
    mini = make_puzzle(id=2, name="Mini Two", mini_of=1)
    group = make_round(id=7, name="Round One")
    cog, ctx, hunt = _cog(here=mini)
    parent_channel = MagicMock(name="parent_channel")
    cog._tag_group_for_channel = lambda ch: group if ch is parent_channel else None
    ctx.guild.get_channel = lambda cid: parent_channel if cid == 5001 else None
    return cog, ctx, parent, mini, group


@pytest.mark.asyncio
async def test_a_list_in_a_minis_thread_asks_minis_or_puzzles_once_for_all():
    cog, ctx, parent, mini, group = _mini_thread()
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as gdb:
        gdb.get_by_attr.return_value = None
        made = await _p(cog, ctx, "Alpha, Beta", None, rows={1: parent, 2: mini})
    assert [(k, label) for k, label, _style in made[0].choices] == [
        ("minis", "2 new minis of Parent"), ("list", "2 puzzles in Round One"),
        ("one", "One puzzle with the whole name"), ("cancel", "Cancel")]
    assert len(made) == 1                                 # one prompt, not one per name
    cog.service.create_puzzle.assert_not_awaited()
    cog.service.create_mini.assert_not_awaited()


@pytest.mark.asyncio
async def test_new_minis_makes_each_a_mini_of_the_parent_and_refreshes_its_pin_once():
    cog, ctx, parent, mini, group = _mini_thread()
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as gdb:
        gdb.get_by_attr.return_value = None
        await _p(cog, ctx, "Alpha, Beta", "minis", rows={1: parent, 2: mini})
    assert [(c.args[2], c.args[3]) for c in cog.service.create_mini.await_args_list] == [
        (parent, "Alpha"), (parent, "Beta")]
    cog.service.create_puzzle.assert_not_awaited()
    cog.web_refresh_info.assert_awaited_once()
    assert _sent(ctx)[-1].startswith(":white_check_mark: Created 2 minis: **Alpha** <#")
    assert not _PUZZLE_LOCKS[parent.id].locked()


@pytest.mark.asyncio
async def test_puzzles_in_the_group_makes_each_an_ordinary_puzzle_there():
    cog, ctx, parent, mini, group = _mini_thread()
    with patch("bot.cogs.puzzles.TagGroupJsonDb") as gdb:
        gdb.get_by_attr.return_value = None
        await _p(cog, ctx, "Alpha, Beta", "list", rows={1: parent, 2: mini})
    assert [(c.args[2], c.args[3]) for c in cog.service.create_puzzle.await_args_list] == [
        (group, "Alpha"), (group, "Beta")]
    cog.service.create_mini.assert_not_awaited()


# --- !add_mini -------------------------------------------------------------------

async def _add_mini(cog, ctx, parent, text, choice, *, decorated=False):
    view_cls, made = _fake_view(choice)
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), \
         patch("bot.cogs.puzzles.PuzzleJsonDb", MagicMock(**{"get_by_attr.return_value": parent})):
        if decorated:
            await Puzzles.add_mini(cog, ctx, name=text)
        else:
            await Puzzles.add_mini.callback(cog, ctx, name=text)
    return made


def _parent_channel():
    parent = make_puzzle(id=1, name="Parent", channel_id=5001)
    cog, ctx, _hunt = _cog(here=parent)
    return cog, ctx, parent


def _minis_made(cog):
    return [c.args[3] for c in cog.service.create_mini.await_args_list]


@pytest.mark.asyncio
async def test_add_mini_with_one_name_is_as_before_with_no_prompt():
    cog, ctx, parent = _parent_channel()
    made = await _add_mini(cog, ctx, parent, "Hidden Words", "list")
    assert made == []
    assert _minis_made(cog) == ["Hidden Words"]
    assert _sent(ctx)[-1].startswith(":white_check_mark: Created mini **Hidden Words**. Thread: <#")


@pytest.mark.asyncio
async def test_add_mini_list_is_confirmed_then_each_is_made_with_one_pin_refresh():
    cog, ctx, parent = _parent_channel()
    made = await _add_mini(cog, ctx, parent, "One, Two, Three", "list")
    assert [(k, label) for k, label, _style in made[0].choices] == [
        ("list", "Create 3"), ("one", "One mini with the whole name"), ("cancel", "Cancel")]
    assert _sent(ctx)[0].splitlines()[0] == "Create 3 minis?"
    assert _minis_made(cog) == ["One", "Two", "Three"]
    cog.info.assert_awaited_once()
    assert _sent(ctx)[-1].startswith(":white_check_mark: Created 3 minis: **One** <#")
    assert len(_sent(ctx)) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", [None, "cancel"])
async def test_add_mini_list_cancelled_or_timed_out_makes_nothing(choice):
    cog, ctx, parent = _parent_channel()
    await _add_mini(cog, ctx, parent, "One, Two", choice)
    cog.service.create_mini.assert_not_awaited()
    cog.info.assert_not_awaited()
    assert _sent(ctx)[-1] == ":x: Cancelled. Nothing was created."


@pytest.mark.asyncio
async def test_add_mini_whole_line_as_one_name():
    cog, ctx, parent = _parent_channel()
    await _add_mini(cog, ctx, parent, "Salt, Pepper", "one")
    assert _minis_made(cog) == ["Salt, Pepper"]


@pytest.mark.asyncio
async def test_add_mini_quoted_name_with_a_comma_is_one_mini():
    cog, ctx, parent = _parent_channel()
    made = await _add_mini(cog, ctx, parent, '"Salt, Pepper"', "list")
    assert made == []
    assert _minis_made(cog) == ["Salt, Pepper"]


@pytest.mark.asyncio
async def test_add_mini_list_marks_and_skips_a_name_a_sibling_already_has():
    """User, 2026-12-14: two minis called "One" under one puzzle must not happen."""
    cog, ctx, parent = _parent_channel()
    cog.service.mini_name_taken = MagicMock(side_effect=lambda pid, name, **kw: name == "Two")
    made = await _add_mini(cog, ctx, parent, "One, Two, Three", "list")
    prompt = _sent(ctx)[0]
    assert prompt.splitlines()[0] == "Create 2 minis?"
    assert "\u2022 **Two** \u2014 already exists, will be skipped" in prompt
    assert made[0].choices[0][:2] == ("list", "Create 2")
    assert _minis_made(cog) == ["One", "Three"]


@pytest.mark.asyncio
async def test_add_mini_with_a_name_a_sibling_has_is_refused_with_the_reason():
    cog, ctx, parent = _parent_channel()
    cog.service.create_mini = AsyncMock(side_effect=RuntimeError("mini_exists"))
    await _add_mini(cog, ctx, parent, "One", "list")
    assert _sent(ctx)[-1] == ":x: This puzzle already has a mini with that name."


@pytest.mark.asyncio
async def test_add_mini_list_carries_on_past_a_failure_and_says_why():
    cog, ctx, parent = _parent_channel()
    real = cog.service.create_mini.side_effect

    async def create(guild, hunt, parent_, name):
        if name == "Two":
            raise RuntimeError("parent_sheet_missing")
        return await real(guild, hunt, parent_, name)
    cog.service.create_mini = AsyncMock(side_effect=create)
    await _add_mini(cog, ctx, parent, "One, Two, Three", "list")
    assert _minis_made(cog) == ["One", "Two", "Three"]       # Three was still tried
    report = _sent(ctx)[-1].splitlines()
    assert report[0].startswith(":white_check_mark: Created 2 minis: **One** <#")
    assert report[1].startswith(":x: Not created: **Two** (This puzzle has no spreadsheet of its own")
    cog.info.assert_awaited_once()


@pytest.mark.asyncio
async def test_add_mini_list_prompts_with_no_lock_and_creates_under_the_parents():
    cog, ctx, parent = _parent_channel()
    ctx.env = cog.environment[ctx.message.id]
    lock = _PUZZLE_LOCKS[parent.id]
    held = {"create": []}
    real = cog.service.create_mini.side_effect

    async def create(*a):
        held["create"].append(lock.locked())
        return await real(*a)
    cog.service.create_mini = AsyncMock(side_effect=create)
    send = ctx.send

    async def sending(*a, **k):
        if k.get("view") is not None:
            held["prompt"] = lock.locked()
        return await send(*a, **k)
    ctx.send = AsyncMock(side_effect=sending)
    await _add_mini(cog, ctx, parent, "One, Two", "list", decorated=True)
    assert held == {"prompt": False, "create": [True, True]}
    assert not lock.locked()


# --- groups: !new_group and its aliases --------------------------------------------

def _group_cog(*, channels=10, categories=3):
    """A real cog in a hunt's main channel. The guild holds *channels* channels and
    *categories* categories (the caps are 500 and 50)."""
    cog, ctx, hunt = _cog()
    cog.get_channel_type = lambda c: "Hunt"
    cog.check_available_space = AsyncMock(return_value=True)
    ctx.guild.channels = [MagicMock() for _ in range(channels)]
    ctx.guild.categories = [MagicMock() for _ in range(categories)]
    counter = iter(range(7001, 7100))

    async def create_tag_group(guild, hunt_, name, **kw):
        target = (make_puzzle(id=next(counter), name=kw["meta_puzzle_name"], channel_id=next(counter))
                  if kw.get("meta_puzzle_name") else None)
        return make_round(id=next(counter), name=name), target
    cog.service.create_tag_group = AsyncMock(side_effect=create_tag_group)
    cog.service.set_source_mode = AsyncMock()
    return cog, ctx, hunt


async def _group(cog, ctx, alias, arg, choice, *, groups=(), puzzles=()):
    view_cls, made = _fake_view(choice)
    ctx.invoked_with = alias
    with patch("bot.cogs.puzzles.ChoiceView", view_cls), \
         patch("bot.cogs.puzzles.PuzzleJsonDb") as pdb, \
         patch("bot.cogs.puzzles.TagGroupJsonDb") as gdb, \
         patch("bot.core.notifier.DiscordNotifier", MagicMock()):
        gdb.check_duplicates_in_hunt.side_effect = lambda name, hunt: name in groups
        pdb.check_duplicates_in_hunt.side_effect = lambda name, hunt_id: name in puzzles
        await Puzzles.round.callback(cog, ctx, arg=arg)
    return made


def _groups_made(cog):
    return [(c.args[2], c.kwargs["round_type"], c.kwargs["meta_puzzle_name"])
            for c in cog.service.create_tag_group.await_args_list]


@pytest.mark.asyncio
async def test_one_group_name_is_created_at_once_as_before():
    cog, ctx, hunt = _group_cog()
    made = await _group(cog, ctx, "mp", "Alpha", "list")
    assert made == []
    assert _groups_made(cog) == [("Alpha", "Metapuzzle", "Alpha")]
    assert _sent(ctx)[-1].startswith(":white_check_mark: I've created a new Alpha category and channel")


@pytest.mark.asyncio
async def test_a_group_list_is_confirmed_and_nothing_is_made_until_a_choice():
    cog, ctx, hunt = _group_cog()
    made = await _group(cog, ctx, "mp", "Alpha, Beta, Gamma", None)
    assert [(k, label) for k, label, _style in made[0].choices] == [
        ("list", "Create 3"), ("one", "One metapuzzle with the whole name"), ("cancel", "Cancel")]
    assert _sent(ctx)[0].splitlines()[0] == "Create 3 metapuzzles?"
    cog.service.create_tag_group.assert_not_awaited()
    assert _sent(ctx)[-1] == ":x: Cancelled. Nothing was created."


@pytest.mark.asyncio
@pytest.mark.parametrize("alias,stored,target_of", [
    ("mp", "Metapuzzle", lambda n: n),
    ("r", "Metapuzzle", lambda n: f"{n} - meta"),      # same stored type, different target name
    ("g", "Group", lambda n: False),                   # a bare group has no target puzzle
])
async def test_each_group_in_a_list_gets_the_type_and_target_name_of_the_alias(alias, stored, target_of):
    cog, ctx, hunt = _group_cog()
    await _group(cog, ctx, alias, "Beta, Alpha", "list")
    assert _groups_made(cog) == [("Beta", stored, target_of("Beta")), ("Alpha", stored, target_of("Alpha"))]
    report = _sent(ctx)[-1]
    assert report.startswith(":white_check_mark: Created 2 ")
    assert report.index("**Beta**") < report.index("**Alpha**")
    assert len(_sent(ctx)) == 2


@pytest.mark.asyncio
async def test_a_runaround_list_sets_each_ones_source_mode():
    cog, ctx, hunt = _group_cog()
    await _group(cog, ctx, "ra", "Alpha, Beta", "list")
    assert [c.args[2] for c in cog.service.set_source_mode.await_args_list] == ["subtree", "subtree"]


@pytest.mark.asyncio
async def test_a_group_or_target_name_already_taken_is_shown_and_skipped():
    cog, ctx, hunt = _group_cog()
    made = await _group(cog, ctx, "r", "Alpha, Beta, Gamma", "list",
                        groups={"Alpha"}, puzzles={"Beta - meta"})
    prompt = _sent(ctx)[0]
    assert prompt.splitlines()[0] == "Create 1 round?"
    assert "• **Alpha** — already exists, will be skipped" in prompt
    assert "• **Beta** — a puzzle named **Beta - meta** already exists, will be skipped" in prompt
    assert made[0].choices[0][:2] == ("list", "Create 1")
    assert [name for name, _t, _m in _groups_made(cog)] == ["Gamma"]


@pytest.mark.asyncio
async def test_the_prompt_warns_when_the_list_will_not_fit_the_server():
    """Five channels and a category each: 488 channels of 500 leaves room for two."""
    cog, ctx, hunt = _group_cog(channels=488)
    await _group(cog, ctx, "mp", "Alpha, Beta, Gamma", None)
    assert (":warning: The server has room for about 2 more groups (five channels and a "
            "category each). The rest will not be created.") in _sent(ctx)[0]

    cog, ctx, hunt = _group_cog(channels=485)                 # room for three: no warning
    await _group(cog, ctx, "mp", "Alpha, Beta, Gamma", None)
    assert ":warning:" not in _sent(ctx)[0]

    cog, ctx, hunt = _group_cog(categories=49)                # one category left
    await _group(cog, ctx, "mp", "Alpha, Beta", None)
    assert "room for about 1 more group (" in _sent(ctx)[0]


@pytest.mark.asyncio
async def test_a_group_that_fails_does_not_stop_the_rest():
    cog, ctx, hunt = _group_cog()
    real = cog.service.create_tag_group.side_effect

    async def create(guild, hunt_, name, **kw):
        if name == "Beta":
            raise RuntimeError("round_exists")                # taken while the prompt was open
        return await real(guild, hunt_, name, **kw)
    cog.service.create_tag_group = AsyncMock(side_effect=create)
    space = iter([True, True, False])                         # no room left by the third
    cog.check_available_space = AsyncMock(side_effect=lambda *a: next(space))
    await _group(cog, ctx, "mp", "Alpha, Beta, Gamma", "list")
    report = _sent(ctx)[-1].splitlines()
    assert report[0].startswith(":white_check_mark: Created 1 metapuzzle: **Alpha** <#")
    assert report[1] == (":x: Not created: **Beta** (already exists, or would duplicate a channel "
                         "name); **Gamma** (not enough room on the server).")


@pytest.mark.asyncio
async def test_a_quoted_group_name_with_a_comma_is_one_group():
    cog, ctx, hunt = _group_cog()
    made = await _group(cog, ctx, "g", '"Salt, Pepper"', "list")
    assert made == []
    assert _groups_made(cog) == [("Salt, Pepper", "Group", False)]


@pytest.mark.asyncio
async def test_the_whole_line_can_be_one_group_name():
    cog, ctx, hunt = _group_cog()
    await _group(cog, ctx, "g", "Salt, Pepper", "one")
    assert _groups_made(cog) == [("Salt, Pepper", "Group", False)]
    assert _sent(ctx)[-1] == ":white_check_mark: Created 1 group: **Salt, Pepper**."
