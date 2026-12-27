"""_confirm_destructive: archive callers get accurate (non-'sheets deleted') copy."""
import discord
from unittest.mock import AsyncMock, patch


from bot.cogs.puzzles import Puzzles
from tests.conftest import make_ctx


async def test_archive_confirm_omits_sheets_warning():
    cog = Puzzles.__new__(Puzzles)
    ctx = make_ctx()
    with patch("bot.cogs.puzzles.ConfirmView") as CV:
        view = CV.return_value
        view.value = True
        view.wait = AsyncMock()
        result = await cog._confirm_destructive(ctx, "Archive hunt H?", sheets_deleted=False)
    assert result is True
    embed = ctx.send.await_args.kwargs["embed"]
    assert embed.title == "⚠️ Confirm archive"
    assert "Google sheets will be permanently deleted" not in embed.description


async def test_confirm_destructive_passes_confirm_label_to_view():
    cog = Puzzles.__new__(Puzzles)
    ctx = make_ctx()
    with patch("bot.cogs.puzzles.ConfirmView") as CV:
        view = CV.return_value
        view.value = True
        view.wait = AsyncMock()
        await cog._confirm_destructive(
            ctx, "Consolidate meta into round?",
            sheets_deleted=False, confirm_label="Confirm consolidate")
    assert CV.call_args.kwargs.get("confirm_label") == "Confirm consolidate"


async def test_confirm_destructive_defaults_confirm_label_to_delete():
    cog = Puzzles.__new__(Puzzles)
    ctx = make_ctx()
    with patch("bot.cogs.puzzles.ConfirmView") as CV:
        view = CV.return_value
        view.value = True
        view.wait = AsyncMock()
        await cog._confirm_destructive(ctx, "Delete puzzle X?")
    assert CV.call_args.kwargs.get("confirm_label") == "Confirm delete"


async def test_delete_confirm_keeps_sheets_warning_by_default():
    cog = Puzzles.__new__(Puzzles)
    ctx = make_ctx()
    with patch("bot.cogs.puzzles.ConfirmView") as CV:
        view = CV.return_value
        view.value = False
        view.wait = AsyncMock()
        result = await cog._confirm_destructive(ctx, "Delete puzzle X?")
    assert result is False
    embed = ctx.send.await_args.kwargs["embed"]
    assert embed.title == "⚠️ Confirm deletion"
    assert "Google sheets will be permanently deleted" in embed.description


async def _button_shown(ask):
    """The confirm button's (label, style) on the prompt *ask(cog, ctx)* sends."""
    cog, ctx, shown = Puzzles.__new__(Puzzles), make_ctx(), []

    async def answered(view):
        shown.append((view.confirm.label, view.confirm.style))
        view.value = True
    with patch("bot.cogs.puzzles.ConfirmView.wait", new=answered):
        assert await ask(cog, ctx) is True
    return shown[0]


async def test_reusing_a_role_is_not_offered_as_a_delete():
    """User, 2026-12-27: the button said "Confirm delete", in red."""
    assert await _button_shown(lambda cog, ctx: cog._confirm_reuse_role(ctx, "Wrong")) == (
        "Use this role", discord.ButtonStyle.primary)


async def test_an_archive_prompt_has_an_archive_button():
    label, style = await _button_shown(
        lambda cog, ctx: cog._confirm_destructive(ctx, "Archive hunt X?", sheets_deleted=False))
    assert (label, style) == ("Confirm archive", discord.ButtonStyle.danger)
    label, _ = await _button_shown(
        lambda cog, ctx: cog._confirm_destructive(ctx, "Delete group X?", sheets_deleted=False,
                                                  title="⚠️ Confirm deletion"))
    assert label == "Confirm delete"
