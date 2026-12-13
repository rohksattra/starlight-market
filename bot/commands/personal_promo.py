"""Personal Promo context menu (personal owner only)."""
from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.ui.personal_promo import PersonalPromoView
from core.tenant import get_context
from utils.discord_safe import safe_respond
from utils.permissions import is_personal_owner

log = logging.getLogger("bot.commands.personal_promo")


class PersonalPromoCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

        self.personal_promo_ctx = app_commands.ContextMenu(
            name="Personal Promo",
            callback=self.personal_promo,
        )
        old = self.bot.tree.get_command(
            "Personal Promo",
            type=discord.AppCommandType.message,
        )
        if old is not None:
            self.bot.tree.remove_command(
                "Personal Promo",
                type=discord.AppCommandType.message,
            )
        self.bot.tree.add_command(self.personal_promo_ctx)

    async def cog_unload(self) -> None:
        self.bot.tree.remove_command(
            self.personal_promo_ctx.name,
            type=self.personal_promo_ctx.type,
        )

    async def personal_promo(
        self,
        interaction: discord.Interaction,
        message: discord.Message,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        if not is_personal_owner(interaction.user.id):
            await safe_respond(interaction, content="❌ Hanya owner yang dapat menggunakan ini.", ephemeral=True)
            return
        if interaction.guild is None:
            await safe_respond(interaction, content="❌ Server tidak dikenal.", ephemeral=True)
            return
        ctx = get_context(interaction.guild.id)
        if ctx is None:
            await safe_respond(interaction, content="❌ Unknown game server.", ephemeral=True)
            return
        view = PersonalPromoView(ctx, interaction.user.id)
        await view.load()
        if not view.all_items:
            await safe_respond(interaction, content="❌ Tidak ada item di Personal Bank dengan stock > 0.", ephemeral=True)
            return
        await safe_respond(
            interaction,
            content="Personal Promo — pilih item, atur quantity, set IGN, lalu Generate.",
            view=view,
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PersonalPromoCommands(bot))