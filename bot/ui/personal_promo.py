"""Ephemeral UI for Personal Promo (sell message generator)."""
from __future__ import annotations

from typing import Any

import discord

from core.tenant import GameContext
from services.personal_bank import PersonalBankService
from utils.discord_safe import safe_respond

PAGE_SIZE = 25


def format_qty(value: int) -> str:
    if value >= 1000:
        v = value / 1000
        if v == int(v):
            return f"{int(v)}K"
        return f"{v:.1f}K"
    return str(value)


def format_price(value: int) -> str:
    if value >= 1000:
        v = value / 1000
        if v == int(v):
            return f"{int(v)}k"
        return f"{v:.1f}k"
    return str(value)


class CategorySelect(discord.ui.Select):
    def __init__(self, view: "PersonalPromoView", categories: list[str]) -> None:
        self.view_ref = view
        options = [discord.SelectOption(label=c or "Uncategorized", value=c) for c in categories[:25]]
        if not options:
            options = [discord.SelectOption(label="No categories", value="__none__")]
        super().__init__(
            placeholder="Select a category",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="personal_promo:category",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view_ref
        await interaction.response.defer(ephemeral=True)
        view.current_category = self.values[0] if self.values else None
        view._rebuild_item_select()
        await view.refresh_message(interaction)


class ItemSelect(discord.ui.Select):
    def __init__(self, view: "PersonalPromoView") -> None:
        self.view_ref = view
        super().__init__(
            placeholder="Select items to include",
            min_values=0,
            max_values=25,
            options=[discord.SelectOption(label="Load a category first", value="__none__")],
            custom_id="personal_promo:item",
            disabled=True,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view_ref
        await interaction.response.defer(ephemeral=True)
        values = [v for v in (self.values or []) if v != "__none__"]
        selected_set = set(values)
        # Items shown in current category
        cat_items = {str(r.get("item_id")) for r in view._items_for_category(view.current_category)}
        # Remove deselected items that are in current category
        for iid in list(view.selected.keys()):
            if iid in cat_items and iid not in selected_set:
                del view.selected[iid]
        # Add newly selected items (default qty 0)
        for item_id in values:
            if item_id in view.selected:
                continue
            meta = view.item_map.get(item_id)
            if meta is None:
                continue
            stock = int(meta.get("item_stock") or 0)
            if stock <= 0:
                continue
            view.selected[item_id] = {
                "item_id": item_id,
                "name": str(meta.get("item_name") or "Unknown Item"),
                "emoji": str(meta.get("item_emoji") or "🌟"),
                "price": int(meta.get("item_price") or 0),
                "stock": stock,
                "qty": 0,
            }
        if view.qty_target is not None and view.qty_target not in view.selected:
            view.qty_target = None
        await view.refresh_submit_state()
        await view.refresh_message(interaction)


class QtyItemSelect(discord.ui.Select):
    def __init__(self, view: "PersonalPromoView") -> None:
        self.view_ref = view
        super().__init__(
            placeholder="Select an item to set quantity",
            min_values=1,
            max_values=1,
            options=[discord.SelectOption(label="No selected items", value="__none__")],
            custom_id="personal_promo:qty_item",
            disabled=True,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view_ref
        await interaction.response.defer(ephemeral=True)
        val = self.values[0] if self.values else None
        if val and val != "__none__":
            view.qty_target = val
        await view.refresh_message(interaction)


class QuantityModal(discord.ui.Modal, title="Set Quantity"):
    def __init__(self, view: "PersonalPromoView") -> None:
        super().__init__()
        self.view_ref = view
        self.qty_input = discord.ui.TextInput(
            label="Quantity to sell",
            placeholder="e.g. 6000",
            required=True,
            max_length=12,
        )
        self.add_item(self.qty_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        view = self.view_ref
        try:
            qty = int(str(self.qty_input.value).strip().replace(",", ""))
        except ValueError:
            await safe_respond(interaction, content="❌ Quantity must be a number.", ephemeral=True)
            return
        if qty <= 0:
            await safe_respond(interaction, content="❌ Quantity must be greater than 0.", ephemeral=True)
            return
        target = view.qty_target
        if target is None or target not in view.selected:
            await safe_respond(interaction, content="❌ Select an item first.", ephemeral=True)
            return
        stock = int(view.selected[target].get("stock") or 0)
        if qty > stock:
            await safe_respond(interaction, content=f"❌ Only {stock} in stock.", ephemeral=True)
            return
        view.selected[target]["qty"] = qty
        await view.refresh_submit_state()
        await safe_respond(interaction, content=f"✅ Quantity set to {format_qty(qty)}.", ephemeral=True)
        try:
            if interaction.message is not None:
                await interaction.message.edit(view=view)
        except Exception:
            pass


class SetQtyButton(discord.ui.Button):
    def __init__(self, view: "PersonalPromoView") -> None:
        super().__init__(label="Set Qty", style=discord.ButtonStyle.secondary, custom_id="personal_promo:set_qty")

    async def callback(self, interaction: discord.Interaction) -> None:
        v = self.view
        if v.qty_target is None:
            await safe_respond(interaction, content="❌ Select an item to set quantity first.", ephemeral=True)
            return
        await interaction.response.send_modal(QuantityModal(v))


# Fix: buttons need view reference; discord.ui.Button.view is set by framework.
# We'll instead use a mixin approach below.


class IgnModal(discord.ui.Modal, title="Set Your IGN"):
    def __init__(self, view: "PersonalPromoView") -> None:
        super().__init__()
        self.view_ref = view
        self.ign_input = discord.ui.TextInput(
            label="Your IGN",
            placeholder="e.g. t62 Rohk",
            required=True,
            max_length=64,
            default=view.ign,
        )
        self.add_item(self.ign_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        view = self.view_ref
        view.ign = str(self.ign_input.value).strip()
        await view.refresh_submit_state()
        await safe_respond(interaction, content=f"✅ IGN set to **{view.ign}**.", ephemeral=True)
        try:
            if interaction.message is not None:
                await interaction.message.edit(view=view)
        except Exception:
            pass


class SetIgnButton(discord.ui.Button):
    def __init__(self, view: "PersonalPromoView") -> None:
        super().__init__(label="Set IGN", style=discord.ButtonStyle.secondary, custom_id="personal_promo:set_ign")

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        await interaction.response.send_modal(IgnModal(view))


class GenerateButton(discord.ui.Button):
    def __init__(self, view: "PersonalPromoView") -> None:
        super().__init__(label="Generate Message", style=discord.ButtonStyle.success, custom_id="personal_promo:generate", disabled=True)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        await interaction.response.defer(ephemeral=True)
        msg = view.build_message()
        if msg is None:
            await safe_respond(interaction, content="❌ Select at least one item with quantity > 0 and set IGN.", ephemeral=True)
            return
        await safe_respond(interaction, content=msg, ephemeral=True)


class PersonalPromoView(discord.ui.View):
    def __init__(self, ctx: GameContext, user_id: int, *, timeout: float = 300.0) -> None:
        super().__init__(timeout=timeout)
        self.ctx = ctx
        self.user_id = user_id
        self.bank_svc = PersonalBankService(ctx)
        self.selected: dict[str, dict[str, Any]] = {}
        self.ign: str = ""
        self.current_category: str | None = None
        self.qty_target: str | None = None

        self.all_items: list[dict[str, Any]] = []
        self.item_map: dict[str, dict[str, Any]] = {}
        self.categories: list[str] = []

        # Build components
        self.category_select = CategorySelect(self, [])
        self.item_select = ItemSelect(self)
        self.qty_item_select = QtyItemSelect(self)
        self.set_qty_button = SetQtyButton(self)
        self.set_ign_button = SetIgnButton(self)
        self.generate_button = GenerateButton(self)

        self.add_item(self.category_select)
        self.add_item(self.item_select)
        self.add_item(self.qty_item_select)
        self.add_item(self.set_qty_button)
        self.add_item(self.set_ign_button)
        self.add_item(self.generate_button)

        # Load items synchronously-ish via constructor scheduling? We'll load lazily.
        self._loaded = False

    async def load(self) -> None:
        rows = await self.bank_svc.list_bank(user_id=str(self.user_id))
        # only stock > 0
        self.all_items = [r for r in rows if int(r.get("item_stock") or 0) > 0]
        self.item_map = {str(r.get("item_id")): r for r in self.all_items}
        cats = sorted({str(r.get("item_category") or "Uncategorized") for r in self.all_items})
        self.categories = cats
        self.category_select.options = [discord.SelectOption(label=c or "Uncategorized", value=c) for c in cats[:25]] or [
            discord.SelectOption(label="No items", value="__none__")
        ]
        if not cats:
            self.category_select.disabled = True
        self._loaded = True
        self._rebuild_item_select()

    def _items_for_category(self, category: str | None) -> list[dict[str, Any]]:
        if category is None:
            return []
        return [r for r in self.all_items if str(r.get("item_category") or "Uncategorized") == category]

    def _rebuild_item_select(self) -> None:
        items = self._items_for_category(self.current_category)
        opts = []
        for r in items[:25]:
            iid = str(r.get("item_id"))
            name = str(r.get("item_name") or "Unknown")
            stock = int(r.get("item_stock") or 0)
            label = f"{name} (stock {format_qty(stock)})"
            opt = discord.SelectOption(label=label[:100], value=iid, default=(iid in self.selected))
            opts.append(opt)
        if not opts:
            opts = [discord.SelectOption(label="No items in category", value="__none__")]
            self.item_select.disabled = True
        else:
            self.item_select.disabled = False
        self.item_select.options = opts
        # rebuild qty select
        self._rebuild_qty_select()

    def _rebuild_qty_select(self) -> None:
        opts = []
        for iid, info in self.selected.items():
            opts.append(discord.SelectOption(label=f"{info['name']} (qty {format_qty(info['qty'])})", value=iid))
        if not opts:
            opts = [discord.SelectOption(label="No selected items", value="__none__")]
            self.qty_item_select.disabled = True
        else:
            self.qty_item_select.disabled = False
        self.qty_item_select.options = opts

    async def refresh_submit_state(self) -> None:
        has_qty = any(int(info.get("qty") or 0) > 0 for info in self.selected.values())
        self.generate_button.disabled = not (has_qty and self.ign)
        self._rebuild_qty_select()

    async def refresh_message(self, interaction: discord.Interaction) -> None:
        await self.refresh_submit_state()
        try:
            if interaction.message is not None:
                await interaction.message.edit(view=self)
        except Exception:
            pass

    def build_message(self) -> str | None:
        lines_items = []
        for info in self.selected.values():
            qty = int(info.get("qty") or 0)
            if qty <= 0:
                continue
            lines_items.append(f"({format_qty(qty)}) {info['name']} / {format_price(info['price'])}")
        if not lines_items or not self.ign:
            return None
        body = "\n".join(lines_items)
        return (
            "## 📤 Sell\n"
            "```\n"
            "(Stock) Item Name / Price Each\n"
            + body
            + "\n```\n"
            f"***Interested or want to negotiate, PM or add IGN: {self.ign}***"
        )

    async def on_timeout(self) -> None:
        for child in self.children:
            child.disabled = True