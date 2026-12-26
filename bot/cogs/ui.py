"""Reusable discord.ui components for the Puzzles cog (M10)."""
from typing import Optional

import discord


class ConfirmView(discord.ui.View):
    """A Confirm/Cancel gate for irreversible actions.

    `value` is None until resolved: True on Confirm, False on Cancel, and stays
    None on timeout. Only the invoking user (author_id) may click; others get an
    ephemeral notice. Set `view.message` to the prompt message so the buttons can
    be disabled on timeout.
    """

    def __init__(self, author_id, *, timeout=30.0, confirm_label="Confirm delete",
                 cancel_label="Cancel"):
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.value: Optional[bool] = None
        self.message: Optional[discord.Message] = None
        # The confirm button's label is fixed by the decorator below; override it
        # per call so reused prompts (consolidate, archive) don't say "delete".
        self.confirm.label = confirm_label
        # "Cancel" reads wrongly on an OFFER made after the action has already
        # happened (a spreadsheet of its own, after an extract): saying no
        # there cancels nothing.
        self.cancel.label = cancel_label

    async def interaction_check(self, interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "This confirmation isn't for you.", ephemeral=True
            )
            return False
        return True

    def _disable_all(self):
        for child in self.children:
            if isinstance(child, (discord.ui.Button, discord.ui.Select)):
                child.disabled = True

    @discord.ui.button(label="Confirm delete", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button=None):
        self.value = True
        self._disable_all()
        await interaction.response.edit_message(view=self)
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button=None):
        self.value = False
        self._disable_all()
        await interaction.response.edit_message(view=self)
        self.stop()

    async def on_timeout(self):
        self._disable_all()
        if self.message is not None:
            await self.message.edit(view=self)


class ChoiceView(discord.ui.View):
    """An n-button prompt: one button per (key, label, style) choice, in order.

    `value` is None until resolved, then the clicked choice's key; it stays None
    on timeout. Same author gate and timeout disable as ConfirmView. Set
    `view.message` to the prompt message so the buttons can be disabled on
    timeout.
    """

    def __init__(self, author_id, choices: list[tuple[str, str, discord.ButtonStyle]], *,
                 timeout=30.0):
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.value: Optional[str] = None
        self.message: Optional[discord.Message] = None
        for key, label, style in choices:
            button = discord.ui.Button(label=label, style=style, custom_id=key)
            button.callback = self._make_callback(key)
            self.add_item(button)

    def _make_callback(self, key):
        async def _callback(interaction):
            self.value = key
            self._disable_all()
            await interaction.response.edit_message(view=self)
            self.stop()
        return _callback

    async def interaction_check(self, interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "This choice isn't for you.", ephemeral=True
            )
            return False
        return True

    def _disable_all(self):
        for child in self.children:
            if isinstance(child, (discord.ui.Button, discord.ui.Select)):
                child.disabled = True

    async def on_timeout(self):
        self._disable_all()
        if self.message is not None:
            await self.message.edit(view=self)
