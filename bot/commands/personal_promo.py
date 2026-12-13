"""Personal Promo context menu (personal owner only)."""
from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.ui.personal_promo import PersonalPromoView
from core.tenant import all_contexts, get_context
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

        # Register per-guild so the menu propagates instantly (global
        # commands can take up to an hour to show up in clients).
        guild_ids: list[int] = []
        try:
            for ctx in all_contexts():
                guild_ids.append(int(ctx.guild_id))
        except Exception:
            log.exception("Failed to enumerate tenants for Personal Promo registration")

        if guild_ids:
            try:
                self.bot.tree.add_command(
                    self.personal_promo_ctx,
                    guilds=[discord.Object(id=g) for g in guild_ids],
                    override=True,
                )
                log.info("Personal Promo context menu registered for guilds: %s", guild_ids)
            except Exception:
                log.exception("Failed to register Personal Promo context menu per-guild")
                # Fallback: register globally.
                try:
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
                except Exception:
                    log.exception("Failed to register Personal Promo context menu globally")
        else:
            # No tenants loaded yet: register globally as fallback.
            try:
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
            except Exception:
                log.exception("Failed to register Personal Promo context menu globally")

    async def cog_unload(self) -> None:
        for ctx in all_contexts():
            try:
                self.bot.tree.remove_command(
                    self.personal_promo_ctx.name,
                    guild=discord.Object(id=int(ctx.guild_id)),
                    type=self.personal_promo_ctx.type,
                )
            except Exception:
                pass

    async def personal_promo(
        self,
        interaction: discord.Interaction,
        message: discord.Message,
    ) -> None:
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            pass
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
        try:
            view = PersonalPromoView(ctx, interaction.user.id)
            await view.load()
        except Exception as exc:
            log.exception("Failed to load Personal Promo view: %s", exc)
            await safe_respond(interaction, content=f"❌ Gagal memuat data: {exc}", ephemeral=True)
            return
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