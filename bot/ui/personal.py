# Personal bank embeds and paginated views.
"""Personal bank embeds and paginated views."""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, Dict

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
_REFRESH_COOLDOWN = 60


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
            f"Items: 📦 ***{stats['bank_count']:,}***\n"
            f"Units: 🏷 ***{stats['stock_units']:,}x***\n"
            f"Value: 🪙 ***{stats['stock_value']:,}***"
        ),
        inline=True,
    )
    embed.add_field(
        name="📥 Buy",
        value=(
            f"Quantity: 🏷 ***{stats['buy_qty']:,}x***\n"
            f"Total: 🪙 ***{stats['buy_total']:,}***\n"
            f"Transactions: 📜 ***{stats['buy_count']:,}***"
        ),
        inline=True,
    )
    embed.add_field(
        name="📤 Sell",
        value=(
            f"Quantity: 🏷 ***{stats['sell_qty']:,}x***\n"
            f"Total: 🪙 ***{stats['sell_total']:,}***\n"
            f"Transactions: 📜 ***{stats['sell_count']:,}***"
        ),
        inline=True,
    )
    embed.add_field(
        name="🪙 Gold",
        value=(
            f"***{stats['gold']:,}***"
        ),
        inline=True,
    )
    top_bought = stats.get("top_bought") or []
    embed.add_field(
        name="📥 Top 5 Items Bought",
        value=(
            "\n".join(
                f"{i}. {emoji} ***{name}*** — 🏷 ***{qty:,}x***"
                for i, (name, emoji, qty) in enumerate(top_bought, start=1)
            )
            or "- No data"
        ),
        inline=False,
    )
    top_sold = stats.get("top_sold") or []
    embed.add_field(
        name="📤 Top 5 Items Sold",
        value=(
            "\n".join(
                f"{i}. {emoji} ***{name}*** — 🏷 ***{qty:,}x***"
                for i, (name, emoji, qty) in enumerate(top_sold, start=1)
            )
            or "- No data"
        ),
        inline=False,
    )
    last_5 = stats.get("last_5") or []
    if last_5:
        embed.add_field(
            name="🕒 Last 5 Transactions",
            value="\n".join(
                f"{_side_meta(tx.get('side', '')).get('emoji', '📜')} "
                f"{tx.get('item_emoji') or '🌟'} ***{tx.get('item_name', '?')}*** 🏷 ***{int(tx.get('quantity') or 0):,}x*** — "
                f"{_when(tx.get('created_at'))}"
                for tx in last_5
            ),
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
        emoji = tx.get("item_emoji") or "🌟"
        qty = int(tx.get("quantity") or 0)
        unit = int(tx.get("unit_price") or 0)
        total_v = int(tx.get("total") or 0)
        lines.append(
            f"{sm['emoji']} {_when(tx.get('created_at'))} — {emoji} ***{name}*** 🏷 ***{qty:,}x*** @ 🪙 ***{unit:,}*** = 🪙 ***{total_v:,}***"
        )
    if side in (None, "all"):
        title = "📜 Personal Transaction Log"
    else:
        title = f"📜 Personal Transaction Log — ***{meta['label']}***"
    embed = discord.Embed(
        title=title,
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
        line = f"***{emoji} {name}*** — {price_text} — 🏷 ***{stock:,}x***"
        groups.setdefault(cat, []).append(line)

    lines: list[str] = []
    for cat in sorted(groups):
        lines.append(f"**📂 {cat}**")
        lines.extend(groups[cat])
        lines.append("")

    embed = discord.Embed(
        title="🏦 Personal Bank",
        description="\n".join(lines).strip() if lines else "⚠️ No items available.",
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
        title=f"{'➕' if mode == 'increase' else '➖'} Personal Stock — ***{label}***",
        color=_COLOR,
    )
    embed.add_field(name="Item", value=f"***{emoji} {name}***", inline=True)
    embed.add_field(name="Price", value=f"🪙 ***{price:,}***", inline=True)
    embed.add_field(name="Quantity", value=f"🏷 ***{qty:,}x***", inline=True)
    embed.add_field(name="New Stock", value=f"🏷 ***{new_stock:,}x***", inline=True)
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
        title=f"{icon} Personal Transaction — ***{label}***",
        color=_COLOR,
    )
    embed.add_field(name="Item", value=f"***{emoji} {name}***", inline=True)
    embed.add_field(name="Unit Price", value=f"🪙 ***{unit:,}***", inline=True)
    embed.add_field(name="Quantity", value=f"🏷 ***{qty:,}x***", inline=True)
    embed.add_field(name="Total", value=f"🪙 ***{total:,}***", inline=True)
    new_stock = result.get("new_stock")
    if new_stock is not None:
        embed.add_field(name="New Stock", value=f"🏷 ***{int(new_stock):,}x***", inline=True)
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
    embed.add_field(name="Item", value=f"***{emoji} {name}***", inline=True)
    embed.add_field(name="Price", value=f"🪙 ***{price:,}***", inline=True)
    embed.add_field(name="Stock", value="🏷 ***0x***", inline=True)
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
    embed.add_field(name="Item", value=f"***{emoji} {name}***", inline=True)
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


PERSONAL_OWNER_ID = 1385082137186930728


def _resolve_ctx(interaction: discord.Interaction) -> GameContext | None:
    if interaction.guild is None:
        return None
    from core.tenant import get_context

    return get_context(interaction.guild.id)


def _is_owner(interaction: discord.Interaction) -> bool:
    return int(interaction.user.id) == PERSONAL_OWNER_ID


class PersonalStatsView(ui.View):
    def __init__(
        self,
        *,
        ctx: GameContext | None = None,
        service: PersonalBankService | None = None,
        user_id: str | None = None,
        period: str = "all",
    ) -> None:
        super().__init__(timeout=None)
        self.ctx = ctx
        self.service = service
        self.user_id = user_id or str(PERSONAL_OWNER_ID)
        self.period = period
        self._period_btns: dict[str, discord.ui.Button] = {}
        self._attach_period_buttons()
        self._sync_buttons()

    def _ensure(self, interaction: discord.Interaction) -> bool:
        if not _is_owner(interaction):
            return False
        if self.ctx is None:
            self.ctx = _resolve_ctx(interaction)
        if self.ctx is None:
            return False
        if self.service is None:
            self.service = PersonalBankService(self.ctx)
        return True

    def _attach_period_buttons(self) -> None:
        self._period_btns = {}
        mapping = {"7d": "7D", "30d": "30D", "all": "All time"}
        for key, label in mapping.items():
            btn = discord.ui.Button(
                label=label,
                style=discord.ButtonStyle.secondary,
                custom_id=f"personal:stats:{key}",
            )
            btn.callback = self._make_callback(key)
            self._period_btns[key] = btn
            self.add_item(btn)

    def _make_callback(self, key: str):
        async def cb(interaction: discord.Interaction) -> None:
            await self._switch(interaction, key)

        return cb

    def _sync_buttons(self) -> None:
        mapping = {"7d": "7D", "30d": "30D", "all": "All time"}
        target = mapping[self.period]
        for key, btn in self._period_btns.items():
            btn.style = (
                discord.ButtonStyle.primary if btn.label == target else discord.ButtonStyle.secondary
            )

    async def _switch(self, interaction: discord.Interaction, period: str) -> None:
        if not _is_owner(interaction):
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        if not self._ensure(interaction):
            await interaction.response.send_message("❌ Context unavailable.", ephemeral=True)
            return
        self.period = period
        stats = await self.service.stats(user_id=self.user_id, period=period)
        embed = personal_stats_embed(self.ctx, stats, period)
        self._sync_buttons()
        await interaction.response.edit_message(embed=embed, view=self)


class PersonalLogView(ui.View):
    def __init__(
        self,
        *,
        ctx: GameContext | None = None,
        service: PersonalBankService | None = None,
        user_id: str | None = None,
        side: str | None = None,
        page: int = 0,
    ) -> None:
        super().__init__(timeout=None)
        self.ctx = ctx
        self.service = service
        self.user_id = user_id or str(PERSONAL_OWNER_ID)
        self.side = side
        self.page = page
        self.rows: list[dict[str, Any]] = []
        self.total = 0
        self._cooldowns: Dict[int, float] = {}
        side_key = side or "all"
        prefix = f"personal:log:{side_key}"

        self.prev_btn = discord.ui.Button(label="◀", style=discord.ButtonStyle.secondary, custom_id=f"{prefix}:prev")
        self.refresh_btn = discord.ui.Button(label="🔄", style=discord.ButtonStyle.success, custom_id=f"{prefix}:refresh")
        self.next_btn = discord.ui.Button(label="▶", style=discord.ButtonStyle.secondary, custom_id=f"{prefix}:next")
        self.prev_btn.callback = self.prev
        self.refresh_btn.callback = self.refresh
        self.next_btn.callback = self.next
        self.add_item(self.prev_btn)
        self.add_item(self.refresh_btn)
        self.add_item(self.next_btn)
        self._sync_buttons()

    def _ensure(self, interaction: discord.Interaction) -> bool:
        if not _is_owner(interaction):
            return False
        if self.ctx is None:
            self.ctx = _resolve_ctx(interaction)
        if self.ctx is None:
            return False
        if self.service is None:
            self.service = PersonalBankService(self.ctx)
        return True

    @property
    def total_pages(self) -> int:
        return max(1, (self.total + LOG_PAGE_SIZE - 1) // LOG_PAGE_SIZE)

    async def load(self) -> None:
        if self.service is None or self.ctx is None:
            return
        self.rows, self.total = await self.service.list_transactions(
            user_id=self.user_id, side=self.side, page=self.page
        )
        self._sync_buttons()

    def build(self) -> discord.Embed:
        return personal_log_embed(self.ctx, self.rows, self.side, self.page, self.total)

    def _sync_buttons(self) -> None:
        self.prev_btn.disabled = self.page <= 0
        self.next_btn.disabled = self.page >= self.total_pages - 1

    async def prev(self, interaction: discord.Interaction) -> None:
        if not _is_owner(interaction):
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        if not self._ensure(interaction):
            await interaction.response.send_message("❌ Context unavailable.", ephemeral=True)
            return
        if self.page <= 0:
            await interaction.response.defer()
            return
        self.page -= 1
        await self.load()
        embed = self.build()
        await interaction.response.edit_message(embed=embed, view=self)

    async def next(self, interaction: discord.Interaction) -> None:
        if not _is_owner(interaction):
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        if not self._ensure(interaction):
            await interaction.response.send_message("❌ Context unavailable.", ephemeral=True)
            return
        if self.page >= self.total_pages - 1:
            await interaction.response.defer()
            return
        self.page += 1
        await self.load()
        embed = self.build()
        await interaction.response.edit_message(embed=embed, view=self)

    async def refresh(self, interaction: discord.Interaction) -> None:
        if not _is_owner(interaction):
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        if not self._ensure(interaction):
            await interaction.response.send_message("❌ Context unavailable.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        user_id = int(self.user_id)
        now = time.time()
        last = self._cooldowns.get(user_id)
        if last is not None and now - last < _REFRESH_COOLDOWN:
            remaining = int(_REFRESH_COOLDOWN - (now - last))
            await interaction.followup.send(
                f"⏳ Please wait **{remaining} seconds** before refreshing again.",
                ephemeral=True,
            )
            return
        self._cooldowns[user_id] = now
        try:
            self.page = 0
            await self.load()
            embed = self.build()
            await interaction.message.edit(embed=embed, view=self)
        except Exception:
            log.exception("Failed to refresh personal transaction log")
            self._cooldowns.pop(user_id, None)
            await interaction.followup.send("❌ Failed to refresh transaction log.", ephemeral=True)


class PersonalBankView(ui.View):
    def __init__(
        self,
        *,
        ctx: GameContext | None = None,
        service: PersonalBankService | None = None,
        user_id: str | None = None,
        page: int = 0,
    ) -> None:
        super().__init__(timeout=None)
        self.ctx = ctx
        self.service = service
        self.user_id = user_id or str(PERSONAL_OWNER_ID)
        self.page = page
        self.rows: list[dict[str, Any]] = []
        self.total = 0
        self._cooldowns: Dict[int, float] = {}
        prefix = "personal:bank"

        self.prev_btn = discord.ui.Button(label="◀", style=discord.ButtonStyle.secondary, custom_id=f"{prefix}:prev")
        self.refresh_btn = discord.ui.Button(label="🔄", style=discord.ButtonStyle.success, custom_id=f"{prefix}:refresh")
        self.next_btn = discord.ui.Button(label="▶", style=discord.ButtonStyle.secondary, custom_id=f"{prefix}:next")
        self.prev_btn.callback = self.prev
        self.refresh_btn.callback = self.refresh
        self.next_btn.callback = self.next
        self.add_item(self.prev_btn)
        self.add_item(self.refresh_btn)
        self.add_item(self.next_btn)
        self._sync_buttons()

    def _ensure(self, interaction: discord.Interaction) -> bool:
        if not _is_owner(interaction):
            return False
        if self.ctx is None:
            self.ctx = _resolve_ctx(interaction)
        if self.ctx is None:
            return False
        if self.service is None:
            self.service = PersonalBankService(self.ctx)
        return True

    @property
    def total_pages(self) -> int:
        return max(1, (self.total + BANK_PAGE_SIZE - 1) // BANK_PAGE_SIZE)

    async def load(self) -> None:
        if self.service is None or self.ctx is None:
            return
        rows = await self.service.list_bank(user_id=self.user_id)
        self.rows = [r for r in rows if int(r.get("item_stock") or 0) > 0]
        self.total = len(self.rows)
        self._sync_buttons()

    def build(self) -> discord.Embed:
        return personal_bank_embed(self.ctx, self.rows, self.page, self.total)

    def _sync_buttons(self) -> None:
        self.prev_btn.disabled = self.page <= 0
        self.next_btn.disabled = self.page >= self.total_pages - 1

    async def prev(self, interaction: discord.Interaction) -> None:
        if not _is_owner(interaction):
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        if not self._ensure(interaction):
            await interaction.response.send_message("❌ Context unavailable.", ephemeral=True)
            return
        if self.page <= 0:
            await interaction.response.defer()
            return
        self.page -= 1
        await self.load()
        embed = self.build()
        await interaction.response.edit_message(embed=embed, view=self)

    async def next(self, interaction: discord.Interaction) -> None:
        if not _is_owner(interaction):
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        if not self._ensure(interaction):
            await interaction.response.send_message("❌ Context unavailable.", ephemeral=True)
            return
        if self.page >= self.total_pages - 1:
            await interaction.response.defer()
            return
        self.page += 1
        await self.load()
        embed = self.build()
        await interaction.response.edit_message(embed=embed, view=self)

    async def refresh(self, interaction: discord.Interaction) -> None:
        if not _is_owner(interaction):
            await interaction.response.send_message("❌ Not your panel.", ephemeral=True)
            return
        if not self._ensure(interaction):
            await interaction.response.send_message("❌ Context unavailable.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        user_id = int(self.user_id)
        now = time.time()
        last = self._cooldowns.get(user_id)
        if last is not None and now - last < _REFRESH_COOLDOWN:
            remaining = int(_REFRESH_COOLDOWN - (now - last))
            await interaction.followup.send(
                f"⏳ Please wait **{remaining} seconds** before refreshing again.",
                ephemeral=True,
            )
            return
        self._cooldowns[user_id] = now
        try:
            self.page = 0
            await self.load()
            embed = self.build()
            await interaction.message.edit(embed=embed, view=self)
        except Exception:
            log.exception("Failed to refresh personal bank")
            self._cooldowns.pop(user_id, None)
            await interaction.followup.send("❌ Failed to refresh personal bank.", ephemeral=True)
