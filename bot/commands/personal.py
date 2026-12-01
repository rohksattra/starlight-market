# Personal bank commands (prefix + slash).
"""Personal bank commands (prefix + slash)."""
from __future__ import annotations

import logging
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from bot.ui.personal import (
    PersonalBankView,
    PersonalLogView,
    PersonalStatsView,
    personal_add_item_embed,
    personal_bank_embed,
    personal_log_embed,
    personal_stats_embed,
    personal_stock_preview_embed,
    personal_transaction_preview_embed,
    personal_update_price_embed,
)
from core.tenant import GameContext, get_context
from services.items import ItemService
from services.personal_bank import PersonalBankService
from utils.cooldown import check_cooldown
from utils.permissions import is_personal_owner
from utils.prefix_feedback import failed, success

log = logging.getLogger("bot.commands.personal")

NOT_OWNER = "❌ Hanya owner yang dapat menggunakan command ini."
STOCK_MODES = [
    app_commands.Choice(name="Increase", value="increase"),
    app_commands.Choice(name="Reduce", value="reduce"),
]
TRANSACTION_MODES = [
    app_commands.Choice(name="Buy", value="buy"),
    app_commands.Choice(name="Sell", value="sell"),
]


async def _item_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    tenant = get_context(interaction.guild_id) if interaction.guild_id else None
    if tenant is None:
        return []
    svc = ItemService(tenant)
    items = await svc.search_items(current, limit=25)
    return [
        app_commands.Choice(name=str(it.get("item_name", "?")), value=str(it.get("item_id")))
        for it in items
    ]


async def _bank_item_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    tenant = get_context(interaction.guild_id) if interaction.guild_id else None
    if tenant is None:
        return []
    svc = PersonalBankService(tenant)
    rows = await svc.list_bank(user_id=str(interaction.user.id))
    needle = current.strip().lower()
    filtered = []
    for r in rows:
        name = str(r.get("item_name") or "")
        if needle and needle not in name.lower():
            continue
        filtered.append(r)
    filtered.sort(key=lambda r: str(r.get("item_name") or "").casefold())
    out = []
    for r in filtered:
        name = str(r.get("item_name") or "")
        out.append(
            app_commands.Choice(
                name=name, value=str(r.get("item_id"))
            )
        )
        if len(out) >= 25:
            break
    return out


class PersonalCommands(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @staticmethod
    def _owner_gate(user_id: int, tenant: GameContext | None) -> str | None:
        if tenant is None:
            return "❌ Server not configured."
        if not is_personal_owner(user_id):
            return NOT_OWNER
        return None

    # ------------------------------------------------------------- prefix: stats
    @commands.command(name="pstat")
    async def pstat(self, ctx: commands.Context) -> None:
        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            return
        tenant = get_context(ctx.guild.id)
        denied = self._owner_gate(ctx.author.id, tenant)
        if denied is not None or tenant is None:
            await ctx.send(denied or NOT_OWNER, delete_after=8)
            await failed(ctx)
            return
        try:
            check_cooldown(user_id=ctx.author.id, key="pstat", seconds=5)
        except ValueError as exc:
            await ctx.send(str(exc), delete_after=8)
            await failed(ctx)
            return
        service = PersonalBankService(tenant)
        view = PersonalStatsView(
            ctx=tenant, service=service, user_id=str(ctx.author.id), period="all"
        )
        stats = await service.stats(user_id=str(ctx.author.id), period="all")
        embed = personal_stats_embed(tenant, stats, "all")
        await ctx.send(embed=embed, view=view)
        await success(ctx)

    # --------------------------------------------------------------- prefix: log
    @commands.command(name="plog")
    async def plog(self, ctx: commands.Context) -> None:
        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            return
        tenant = get_context(ctx.guild.id)
        denied = self._owner_gate(ctx.author.id, tenant)
        if denied is not None or tenant is None:
            await ctx.send(denied or NOT_OWNER, delete_after=8)
            await failed(ctx)
            return
        try:
            check_cooldown(user_id=ctx.author.id, key="plog", seconds=5)
        except ValueError as exc:
            await ctx.send(str(exc), delete_after=8)
            await failed(ctx)
            return
        service = PersonalBankService(tenant)
        view = PersonalLogView(
            ctx=tenant,
            service=service,
            user_id=str(ctx.author.id),
            side=None,
            page=0,
        )
        await view.load()
        embed = view.build()
        await ctx.send(embed=embed, view=view)
        await success(ctx)

    # -------------------------------------------------------------- prefix: bank
    @commands.command(name="pbank")
    async def pbank(self, ctx: commands.Context) -> None:
        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            return
        tenant = get_context(ctx.guild.id)
        denied = self._owner_gate(ctx.author.id, tenant)
        if denied is not None or tenant is None:
            await ctx.send(denied or NOT_OWNER, delete_after=8)
            await failed(ctx)
            return
        try:
            check_cooldown(user_id=ctx.author.id, key="pbank", seconds=5)
        except ValueError as exc:
            await ctx.send(str(exc), delete_after=8)
            await failed(ctx)
            return
        service = PersonalBankService(tenant)
        view = PersonalBankView(
            ctx=tenant, service=service, user_id=str(ctx.author.id), page=0
        )
        await view.load()
        embed = view.build()
        await ctx.send(embed=embed, view=view)
        await success(ctx)

    # -------------------------------------------------------------- prefix: clear
    @commands.command(name="pclear")
    async def pclear(self, ctx: commands.Context) -> None:
        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            return
        tenant = get_context(ctx.guild.id)
        if not is_personal_owner(ctx.author.id, tenant):
            await ctx.send(NOT_OWNER, delete_after=8)
            await failed(ctx)
            return
        try:
            check_cooldown(user_id=ctx.author.id, key="pclear", seconds=10)
        except ValueError as exc:
            await ctx.send(str(exc), delete_after=8)
            await failed(ctx)
            return
        service = PersonalBankService(tenant)
        deleted = await service.clear_old_transactions(days=365)
        await ctx.send(
            f"🗑️ Deleted **{deleted}** transaction(s) older than 365 days. "
            "Statistics preserved in personal_statistics."
        )
        await success(ctx)

    # ------------------------------------------------------------- slash: stock
    @app_commands.command(name="p-stock", description="(Owner) Increase or reduce personal stock")
    @app_commands.describe(mode="Increase or Reduce", item="Item name", quantity="How many units")
    @app_commands.choices(mode=STOCK_MODES)
    @app_commands.autocomplete(item=_bank_item_autocomplete)
    async def p_stock(
        self, interaction: discord.Interaction, mode: str, item: str, quantity: int
    ) -> None:
        await self._handle_stock(interaction, mode, item, quantity)

    async def _handle_stock(
        self, interaction: discord.Interaction, mode: str, item: str, quantity: int
    ) -> None:
        tenant = get_context(interaction.guild_id) if interaction.guild_id else None
        denied = self._owner_gate(interaction.user.id, tenant)
        if denied is not None or tenant is None:
            await interaction.response.send_message(denied or NOT_OWNER, ephemeral=True)
            return
        if quantity <= 0:
            await interaction.response.send_message("❌ Quantity must be positive.", ephemeral=True)
            return
        service = PersonalBankService(tenant)
        try:
            check_cooldown(user_id=interaction.user.id, key="pstock", seconds=5)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        try:
            if mode == "increase":
                result = await service.add_stock(
                    user_id=str(interaction.user.id), item_id=item, quantity=quantity
                )
            else:
                result = await service.reduce_stock(
                    user_id=str(interaction.user.id), item_id=item, quantity=quantity
                )
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        embed = personal_stock_preview_embed(tenant, result, mode=mode)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # -------------------------------------------------------- slash: transaction
    @app_commands.command(name="p-transaction", description="(Owner) Record a personal Buy or Sell transaction")
    @app_commands.describe(mode="Buy or Sell", item="Item name", quantity="How many units")
    @app_commands.choices(mode=TRANSACTION_MODES)
    @app_commands.autocomplete(item=_bank_item_autocomplete)
    async def p_transaction(
        self, interaction: discord.Interaction, mode: str, item: str, quantity: int
    ) -> None:
        await self._handle_transaction(interaction, mode, item, quantity)

    async def _handle_transaction(
        self, interaction: discord.Interaction, mode: str, item: str, quantity: int
    ) -> None:
        tenant = get_context(interaction.guild_id) if interaction.guild_id else None
        denied = self._owner_gate(interaction.user.id, tenant)
        if denied is not None or tenant is None:
            await interaction.response.send_message(denied or NOT_OWNER, ephemeral=True)
            return
        if quantity <= 0:
            await interaction.response.send_message("❌ Quantity must be positive.", ephemeral=True)
            return
        service = PersonalBankService(tenant)
        try:
            check_cooldown(user_id=interaction.user.id, key="ptransaction", seconds=5)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        try:
            result = await service.record_transaction(
                user_id=str(interaction.user.id), side=mode, item_id=item, quantity=quantity
            )
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        embed = personal_transaction_preview_embed(tenant, result, side=mode)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ---------------------------------------------------------- slash: add item
    @app_commands.command(name="p-add-item", description="(Owner) Add an item from the catalog to your Personal Bank")
    @app_commands.describe(item="Item name")
    @app_commands.autocomplete(item=_item_autocomplete)
    async def p_add_item(self, interaction: discord.Interaction, item: str) -> None:
        tenant = get_context(interaction.guild_id) if interaction.guild_id else None
        denied = self._owner_gate(interaction.user.id, tenant)
        if denied is not None or tenant is None:
            await interaction.response.send_message(denied or NOT_OWNER, ephemeral=True)
            return
        service = PersonalBankService(tenant)
        try:
            check_cooldown(user_id=interaction.user.id, key="padditem", seconds=5)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        try:
            result = await service.add_item(
                user_id=str(interaction.user.id), item_id=item
            )
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        embed = personal_add_item_embed(tenant, result)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ----------------------------------------------------- slash: update price
    @app_commands.command(name="p-update-item-price", description="(Owner) Change an item's unit price in your Personal Bank")
    @app_commands.describe(item="Item already in your Personal Bank", new_price="New unit price")
    @app_commands.autocomplete(item=_bank_item_autocomplete)
    async def p_update_item_price(
        self, interaction: discord.Interaction, item: str, new_price: int
    ) -> None:
        tenant = get_context(interaction.guild_id) if interaction.guild_id else None
        denied = self._owner_gate(interaction.user.id, tenant)
        if denied is not None or tenant is None:
            await interaction.response.send_message(denied or NOT_OWNER, ephemeral=True)
            return
        if new_price < 0:
            await interaction.response.send_message("❌ Price cannot be negative.", ephemeral=True)
            return
        service = PersonalBankService(tenant)
        try:
            check_cooldown(user_id=interaction.user.id, key="pupdateitemprice", seconds=5)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        try:
            result = await service.update_item_price(
                user_id=str(interaction.user.id), item_id=item, new_price=new_price
            )
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        embed = personal_update_price_embed(tenant, result)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # --------------------------------------------------------- slash: modify gold
    @app_commands.command(name="p-modify-gold", description="(Owner) Add or subtract personal gold balance")
    @app_commands.choices(mode=STOCK_MODES)
    @app_commands.describe(amount="Amount to add (positive) or subtract (negative)", mode="Increase or Reduce")
    async def p_modify_gold(
        self, interaction: discord.Interaction, mode: str, amount: int
    ) -> None:
        tenant = get_context(interaction.guild_id) if interaction.guild_id else None
        denied = self._owner_gate(interaction.user.id, tenant)
        if denied is not None or tenant is None:
            await interaction.response.send_message(denied or NOT_OWNER, ephemeral=True)
            return
        service = PersonalBankService(tenant)
        try:
            check_cooldown(user_id=interaction.user.id, key="pmodifygold", seconds=5)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        # jika mode reduce, amount dibalik jadi negatif
        if mode == "reduce":
            amount = -amount
        try:
            await service.modify_gold(user_id=str(interaction.user.id), amount=amount)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        new_stats = await service.stats(user_id=str(interaction.user.id), period="all")
        new_gold = new_stats.get("gold", 0)
        action = "dikurangi" if mode == "reduce" else "ditambahkan"
        await interaction.response.send_message(
            f"✅ Gold **{abs(amount):,}** {action}. New balance: **{max(0, int(new_gold)):,}**",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(PersonalCommands(bot))
