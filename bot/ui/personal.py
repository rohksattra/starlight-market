# Personal bank embeds and paginated views.
"""Personal bank embeds and paginated views."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import discord
from discord import ui

from bot.ui.shared import set_starlight_footer
from core.tenant import GameContext
from services.personal_bank import (
    BANK_PAGE_SIZE,
    LOG_PAGE_SIZE,
    PersonalBankService,
    VIEW_TIMEOUT_SECONDS,
)

log = logging.getLogger("bot.ui.personal")

_COLOR = 0xFFD700


def _fmt(value: int | float | None) -> str:
    return f"{int(value or 0):,}"


def _when(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%b %d, %Y %H:%M")
    return str(value or "—")


def _item_label(item: dict[str, Any]) -> str:
    emoji = item.get("item_emoji") or "🌟"
    name = item.get("item_name") or "Unknown Item"
    return f"{emoji} {name}"


def _side_meta(side: str) -> dict[str, str]:
    if side == "buy":
        return {"label": "Buy", "emoji": "📥", "color": "🟢"}
    if side == "sell":
        return {"label": "Sell", "emoji": "📤", "color": "🔴"}
    return {"label": "All", "emoji": "📜", "color": "⚪"}


def personal_stats_embed(
    ctx: GameContext, stats: dict[str, Any], period: str
) -> discord.Embed:
    period_label = {"7d": "Last 7 days", "30d": "Last 30 days", "all": "All time"}.get(
        period, "All time"
    )
    embed = discord.Embed(
        title="📊 Personal Statistics",
        color=_COLOR,
    )
    embed.add_field(
        name="🏦 Stock",
        value=(
            f"Items: **{stats['bank_count']}**\n"
            f"Units: **{stats['stock_units']:,}**\n"
            f"Value: **{stats['stock_value']:,}**"
        ),
        inline=True,
    )
    embed.add_field(
        name="📥 Buy",
        value=(
            f"Qty: **{stats['buy_qty']:,}**\n"
            f"Total: **{stats['buy_total']:,}**\n"
            f"Tx: **{stats['buy_count']}**"
        ),
        inline=True,
    )
    embed.add_field(
        name="📤 Sell",
        value=(
            f"Qty: **{stats['sell_qty']:,}**\n"
            f"Total: **{stats['sell_total']:,}**\n"
            f"Tx: **{stats['sell_count']}**"
        ),
        inline=True,
    )
    embed.add_field(
        name="📈 Net Gold",
        value=f"**{stats['net_gold']:,}**",
        inline=True,
    )
    embed.add_field(
        name="📊 Average Price",
        value=f"Buy: **{stats['avg_buy']:,}**\nSell: **{stats['avg_sell']:,}**",
        inline=True,
    )
    last = stats.get("last_tx")
    embed.add_field(
        name="🕒 Last Transaction",
        value=(
            f"{_side_meta(last['side'])['emoji']} **{last['item_name']}** 🏷 {last['quantity']}\n"
            f"{_when(last['created_at'])}"
            if last
            else "—"
        ),
        inline=True,
    )
    top = stats.get("top_items") or []
    if top:
        embed.add_field(
            name="🏅 Top Items",
            value="\n".join(f"• {name} — {qty:,}" for name, qty in top),
            inline=False,
        )
    set_starlight_footer(
        embed, ctx=ctx, detail=f"Period: {period_label}", include_button_notice=False
    )
    return embed


def personal_log_embed(
    ctx: GameContext,
    rows: list[dict[str, Any]],
    side: str | None,
    page: int,
    total: int,
) -> discord.Embed:
    meta = _side_meta(side or "all")
    lines: list[str] = []
    for tx in rows:
        s = tx.get("side")
        sm = _side_meta(s)
        name = tx.get("item_name") or "Unknown"
        emoji = "🌟"
        qty = int(tx.get("quantity") or 0)
        unit = int(tx.get("unit_price") or 0)
        total_v = int(tx.get("total") or 0)
        lines.append(
            f"{sm['emoji']} **{name}** 🏷 {qty:,} @ {unit:,} = {total_v:,}  "
            f"· {_when(tx.get('created_at'))}"
        )
    embed = discord.Embed(
        title=f"📜 Personal Transaction Log — {meta['label']}",
        description="\n".join(lines) if lines else "⚠️ No transactions.",
        color=_COLOR,
    )
    pages = max(1, (total + LOG_PAGE_SIZE - 1) // LOG_PAGE_SIZE)
    set_starlight_footer(
        embed,
        ctx=ctx,
        detail=f"Page {page + 1}/{pages}",
        include_button_notice=False,
    )
    return embed


def personal_bank_embed(
    ctx: GameContext,
    rows: list[dict[str, Any]],
    page: int,
    total: int,
) -> discord.Embed:
    # group current page by category, following price_embed style
    start = page * BANK_PAGE_SIZE
    end = start + BANK_PAGE_SIZE
    sliced = rows[start:end]

    # group by category
    groups: dict[str, list[str]] = {}
    for item in sliced:
        cat = str(item.get("item_category") or "Uncategorized")
        emoji = item.get("item_emoji") or "🌟"
        name = item.get("item_name") or "Unknown Item"
        price = int(item.get("item_price") or 0)
        stock = int(item.get("item_stock") or 0)
        price_text = "***Unavailable***" if price <= 0 else f"🪙 ***{price:,}***"
        line = f"***{emoji} {name}*** — {price_text} · 🏷 ***{stock}***"
        groups.setdefault(cat, []).append(line)

    lines: list[str] = []
    for cat in sorted(groups):
        lines.append(f"**📂 {cat}**")
        lines.extend(groups[cat])
        lines.append("")

    embed = discord.Embed(
        title="🏦 Personal Bank",
        description="\n".join(lines).strip() if lines else "⚠️ No items.",
        color=_COLOR,
    )
    pages = max(1, (total + BANK_PAGE_SIZE - 1) // BANK_PAGE_SIZE)
    set_starlight_footer(
        embed,
        ctx=ctx,
        detail=f"Page {page + 1}/{pages}",
        include_button_notice=False,
    )
    return embed


def personal_stock_preview_embed(
    ctx: GameContext, result: dict[str, Any], *, mode: str
) -> discord.Embed:
    meta = result.get("item") or {}
    name = meta.get("item_name") or "Unknown Item"
    emoji = meta.get("item_emoji") or "🌟"
    price = int(meta.get("item_price") or 0)
    new_stock = result.get("new_stock", 0)
    qty = result.get("quantity", 0)
    label = "Increase" if mode == "increase" else "Reduce"
    embed = discord.Embed(
        title=f"{'➕' if mode == 'increase' else '➖'} Personal Stock — {label}",
        color=_COLOR,
    )
    embed.add_field(name="Item", value=f"{emoji} {name}", inline=True)
    embed.add_field(name="Price", value=f"🪙 ***{price:,}***", inline=True)
    embed.add_field(name="Quantity", value=f"🏷 {qty:,}", inline=True)
    embed.add_field(name="New Stock", value=f"🏷 {new_stock:,}", inline=True)
    set_starlight_footer(embed, ctx=ctx, include_button_notice=False)
    return embed


def personal_transaction_preview_embed(
    ctx: GameContext, result: dict[str, Any], *, side: str
) -> discord.Embed:
    meta = result.get("item") or {}
    name = meta.get("item_name") or "Unknown Item"
    emoji = meta.get("item_emoji") or "🌟"
    unit = result.get("unit_price", 0)
    qty = 0
    tx = result.get("tx") or {}
    qty = int(tx.get("quantity") or 0)
    total = result.get("total", 0)
    label = "Buy" if side == "buy" else "Sell"
    icon = "📥" if side == "buy" else "📤"
    embed = discord.Embed(
        title=f"{icon} Personal Transaction — {label}",
        color=_COLOR,
    )
    embed.add_field(name="Item", value=f"{emoji} {name}", inline=True)
    embed.add_field(name="Unit Price", value=f"🪙 ***{unit:,}***", inline=True)
    embed.add_field(name="Quantity", value=f"🏷 {qty:,}", inline=True)
    embed.add_field(name="Total", value=f"🪙 ***{total:,}***", inline=True)
    set_starlight_footer(embed, ctx=ctx, include_button_notice=False)
    return embed


def personal_add_item_embed(ctx: GameContext, result: dict[str, Any]) -> discord.Embed:
    meta = result.get("item") or {}
    name = meta.get("item_name") or "Unknown Item"
    emoji = meta.get("item_emoji") or "🌟"
    price = int(meta.get("item_price") or 0)
    embed = discord.Embed(
        title="➕ Added to Personal Bank",
        color=_COLOR,
    )
    embed.add_field(name="Item", value=f"{emoji} {name}", inline=True)
    embed.add_field(name="Price", value=f"🪙 ***{price:,}***", inline=True)
    embed.add_field(name="Stock", value="🏷 0", inline=True)
    set_starlight_footer(embed, ctx=ctx, include_button_notice=False)
    return embed


def personal_update_price_embed(ctx: GameContext, result: dict[str, Any]) -> discord.Embed:
    meta = result.get("item") or {}
    name = meta.get("item_name") or "Unknown Item"
    emoji = meta.get("item_emoji") or "🌟"
    new_price = result.get("new_price", 0)
    embed = discord.Embed(
        title="💰 Price Updated",
        color=_COLOR,
    )
    embed.add_field(name="Item", value=f"{emoji} {name}", inline=True)
    embed.add_field(name="New Price", value=f"🪙 ***{new_price:,}***", inline=True)
    set_starlight_footer(embed, ctx=ctx, include_button_notice=False)
    return embed


class PersonalConfirmView(ui.View):
    def __init__(self, *, timeout: int = VIEW_TIMEOUT_SECONDS) -> None:
        super().__init__(timeout=timeout)
        self.confirmed: bool | None = None
        self._future: Any = None

    @ui.button(label="Confirm", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: ui.Button) -> None:
        self.confirmed = True
        self.stop()
        await interaction.response.defer()

    @ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: ui.Button) -> None:
        self.confirmed = False
        self.stop()
        await interaction.response.defer()


class PersonalStatsView(ui.View):
    def __init__(
        self,
        *,
        ctx: GameContext,
        service: PersonalBankService,
        user_id: str,
        period: str = "all",
    ) -> None:
        super().__init__(timeout=VIEW_TIMEOUT_SECONDS)
        self.ctx = ctx
        self.service = service
        self.user_id = user_id
        self.period = period
        self.message: discord.Message | None = None
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        for child in self.children:
            if isinstance(child, ui.Button) and child.label in ("7D", "30D", "All time"):
                child.style = (
                    discord.ButtonStyle.primary
                    if child.label == {"7d": "7D", "30d": "30D", "all": "All time"}[self.period]
                    else discord.ButtonStyle.secondary
                )

    async def _switch(self, interaction: discord.Interaction, period: str) -> None:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        self.period = period
        stats = await self.service.stats(user_id=self.user_id, period=period)
        embed = personal_stats_embed(self.ctx, stats, period)
        self._sync_buttons()
        await interaction.response.edit_message(embed=embed, view=self)

    @ui.button(label="7D", style=discord.ButtonStyle.secondary)
    async def b7(self, interaction: discord.Interaction, button: ui.Button) -> None:
        await self._switch(interaction, "7d")

    @ui.button(label="30D", style=discord.ButtonStyle.secondary)
    async def b30(self, interaction: discord.Interaction, button: ui.Button) -> None:
        await self._switch(interaction, "30d")

    @ui.button(label="All time", style=discord.ButtonStyle.secondary)
    async def ball(self, interaction: discord.Interaction, button: ui.Button) -> None:
        await self._switch(interaction, "all")

    @ui.button(label="✕", style=discord.ButtonStyle.danger)
    async def close(self, interaction: discord.Interaction, button: ui.Button) -> None:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        await interaction.response.edit_message(view=None)
        self.stop()


class PersonalLogView(ui.View):
    def __init__(
        self,
        *,
        ctx: GameContext,
        service: PersonalBankService,
        user_id: str,
        side: str | None,
        page: int,
    ) -> None:
        super().__init__(timeout=VIEW_TIMEOUT_SECONDS)
        self.ctx = ctx
        self.service = service
        self.user_id = user_id
        self.side = side
        self.page = page
        self.rows: list[dict[str, Any]] = []
        self.total = 0
        self.message: discord.Message | None = None

    @property
    def total_pages(self) -> int:
        return max(1, (self.total + LOG_PAGE_SIZE - 1) // LOG_PAGE_SIZE)

    async def load(self) -> None:
        self.rows, self.total = await self.service.list_transactions(
            user_id=self.user_id, side=self.side, page=self.page
        )
        self._sync_buttons()

    def build(self) -> discord.Embed:
        return personal_log_embed(self.ctx, self.rows, self.side, self.page, self.total)

    def _sync_buttons(self) -> None:
        for child in self.children:
            if isinstance(child, ui.Button) and child.label == "◀":
                child.disabled = self.page <= 0
            elif isinstance(child, ui.Button) and child.label == "▶":
                child.disabled = self.page >= self.total_pages - 1

    async def _refresh(self, interaction: discord.Interaction) -> None:
        await self.load()
        embed = self.build()
        await interaction.response.edit_message(embed=embed, view=self)

    @ui.button(label="◀", style=discord.ButtonStyle.secondary)
    async def prev(self, interaction: discord.Interaction, button: ui.Button) -> None:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        if self.page <= 0:
            await interaction.response.defer()
            return
        self.page -= 1
        await self._refresh(interaction)

    @ui.button(label="▶", style=discord.ButtonStyle.secondary)
    async def next(self, interaction: discord.Interaction, button: ui.Button) -> None:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        if self.page >= self.total_pages - 1:
            await interaction.response.defer()
            return
        self.page += 1
        await self._refresh(interaction)

    @ui.button(label="✕", style=discord.ButtonStyle.danger)
    async def close(self, interaction: discord.Interaction, button: ui.Button) -> None:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        await interaction.response.edit_message(view=None)
        self.stop()


class PersonalBankView(ui.View):
    def __init__(
        self,
        *,
        ctx: GameContext,
        service: PersonalBankService,
        user_id: str,
        page: int = 0,
    ) -> None:
        super().__init__(timeout=VIEW_TIMEOUT_SECONDS)
        self.ctx = ctx
        self.service = service
        self.user_id = user_id
        self.page = page
        self.rows: list[dict[str, Any]] = []
        self.total = 0
        self.message: discord.Message | None = None

    @property
    def total_pages(self) -> int:
        return max(1, (self.total + BANK_PAGE_SIZE - 1) // BANK_PAGE_SIZE)

    async def load(self) -> None:
        self.rows = await self.service.list_bank(user_id=self.user_id)
        self.total = len(self.rows)
        self._sync_buttons()

    def build(self) -> discord.Embed:
        return personal_bank_embed(self.ctx, self.rows, self.page, self.total)

    def _sync_buttons(self) -> None:
        for child in self.children:
            if isinstance(child, ui.Button) and child.label == "◀":
                child.disabled = self.page <= 0
            elif isinstance(child, ui.Button) and child.label == "▶":
                child.disabled = self.page >= self.total_pages - 1

    async def _refresh(self, interaction: discord.Interaction) -> None:
        await self.load()
        embed = self.build()
        await interaction.response.edit_message(embed=embed, view=self)

    @ui.button(label="◀", style=discord.ButtonStyle.secondary)
    async def prev(self, interaction: discord.Interaction, button: ui.Button) -> None:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        if self.page <= 0:
            await interaction.response.defer()
            return
        self.page -= 1
        await self._refresh(interaction)

    @ui.button(label="▶", style=discord.ButtonStyle.secondary)
    async def next(self, interaction: discord.Interaction, button: ui.Button) -> None:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        if self.page >= self.total_pages - 1:
            await interaction.response.defer()
            return
        self.page += 1
        await self._refresh(interaction)

    @ui.button(label="✕", style=discord.ButtonStyle.danger)
    async def close(self, interaction: discord.Interaction, button: ui.Button) -> None:
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        await interaction.response.edit_message(view=None)
        self.stop()
