"""ChoiceView: an n-button prompt for the invoking user only (stage 2 cut-short warning)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from bot.cogs.ui import ChoiceView

CHOICES = [
    ("solve", "Solve with 2 answers", discord.ButtonStyle.success),
    ("add", "Just add the answer", discord.ButtonStyle.primary),
    ("cancel", "Cancel", discord.ButtonStyle.secondary),
]


def _interaction(user_id):
    return SimpleNamespace(
        user=SimpleNamespace(id=user_id),
        response=SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock()),
    )


def _button(view, key):
    return next(b for b in view.children if getattr(b, "custom_id", None) == key)


@pytest.mark.asyncio
async def test_choice_view_rejects_other_user():
    view = ChoiceView(42, CHOICES)
    interaction = _interaction(99)
    assert await view.interaction_check(interaction) is False
    interaction.response.send_message.assert_awaited_once()
    assert interaction.response.send_message.call_args.kwargs.get("ephemeral") is True
    assert view.value is None
    assert await view.interaction_check(_interaction(42)) is True


@pytest.mark.asyncio
async def test_choice_view_buttons_in_order_with_labels_and_styles():
    view = ChoiceView(42, CHOICES)
    buttons = [b for b in view.children if isinstance(b, discord.ui.Button)]
    assert [(b.custom_id, b.label, b.style) for b in buttons] == CHOICES


@pytest.mark.asyncio
async def test_choice_view_click_sets_value_and_stops():
    view = ChoiceView(42, CHOICES)
    interaction = _interaction(42)
    await _button(view, "add").callback(interaction)
    assert view.value == "add"
    assert view.is_finished()
    assert all(child.disabled for child in view.children)
    interaction.response.edit_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_choice_view_timeout_leaves_value_none_and_disables():
    view = ChoiceView(42, CHOICES)
    view.message = SimpleNamespace(edit=AsyncMock())
    await view.on_timeout()
    assert view.value is None
    assert all(child.disabled for child in view.children)
    view.message.edit.assert_awaited_once()
