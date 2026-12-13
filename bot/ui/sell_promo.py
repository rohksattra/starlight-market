import discord
import logging
from datetime import datetime
from services.personal_bank import PersonalBankService


def format_k(value: int) -> str:
    if value >= 1_000_000_000:
        return f"{value / 1_000_000_000:.1f}G"
    elif value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    elif value >= 1_000:
        return f"{value / 1_000:.1f}K"
    return str(value)


class SellPromoView(discord.ui.View):
    def __init__(self, ctx: GameContext, user_id: int, *, timeout: float = 180.0) -> None:
        super().__init__(timeout=timeout)
        self.ctx = ctx
        self.user_id = user_id
        self.selected_items: dict[int, int] = {}  # item_id -> qty
        self.ign: str | None = None
        self._load_items()

    def _load_items(self) -> None:
        bank = PersonalBankService(self.ctx)
        items = bank.list_bank(user_id=str(self.user_id))
        # Filter items with qty > 0 (stock > 0)
        usable = [it for it in items if int(it.get("item_stock") or 0) > 0]
        if not usable:
            return
        # Group by category for selection
        categories: dict[str, list[dict]] = {}
        for it in usable:
            cat = it.get("category", "Other")
            categories.setdefault(cat, []).append(it)
        self.categories = list(categories.keys())
        self.category_items = categories
        # Build category select options
        cat_options = [discord.SelectOption(label=cat, value=cat) for cat in self.categories]
        self.category_select = self.CategorySelect(self, self.categories)
        self.category_select.options = cat_options
        # Build initial item select
        first_cat = self.categories[0] if self.categories else "Other"
        self._build_item_select(first_cat)

    def _build_item_select(self, category: str) -> None:
        items = self.category_items.get(category, [])
        self.item_select = self.ItemSelect(self)
        options = []
        for it in items:
            iid = it.get("item_id")
            name = it.get("name", "Unknown")
            stock = int(it.get("item_stock") or 0)
            options.append(discord.SelectOption(
                label=f"{name} (x{stock})",
                value=str(iid) if iid else "-1",
                description=f"Stock: {stock}"
            ))
        if not options:
            options.append(discord.SelectOption(label="Tidak ada item", value="-1"))
        self.item_select.options = options
        # Re-add to view if not already
        if self.item_select not in self.children:
            self.add_item(self.item_select)
        if self.category_select not in self.children:
            self.add_item(self.category_select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await super().interaction_check(interaction) and interaction.user.id == self.user_id

    @discord.ui.select(
        placeholder="Pilih kategori item...",
        options=[]
    )
    class CategorySelect(discord.ui.Select):
        def __init__(self, view: "SellPromoView", categories: list[str]) -> None:
            super().__init__(placeholder="Pilih kategori item...", min_values=1, max_values=1)
            self._view = view
            for cat in categories:
                self.options.append(discord.SelectOption(label=cat, value=cat))

        async def callback(self, interaction: discord.Interaction) -> None:
            category = self.values[0]
            await self._view._build_item_select(category)
            await interaction.response.edit_message(view=self._view)

    @discord.ui.select(
        placeholder="Pilih item...",
        options=[]
    )
    class ItemSelect(discord.ui.Select):
        def __init__(self, view: "SellPromoView") -> None:
            super().__init__(placeholder="Pilih item...", min_values=1, max_values=1)
            self._view = view

        async def callback(self, interaction: discord.Interaction) -> None:
            item_id = int(self.values[0])
            # Open quantity modal
            modal = QtyPriceModal(self._view, item_id=item_id)
            await interaction.response.send_modal(modal)

    @discord.ui.button(label="Set IGN", style=discord.ButtonStyle.secondary)
    async def IgnButton(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        modal = IgnModal(self._view)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Generate Message", style=discord.ButtonStyle.success)
    async def SubmitButton(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not self.ign:
            await interaction.response.send_message("⚠ Silakan set IGK terlebih dahulu.", ephemeral=True)
            return
        if not self.selected_items:
            await interaction.response.send_message("⚠ Pilih item terlebih dahulu.", ephemeral=True)
            return
        msg = self._build_message()
        await interaction.response.send_message(f"**Hasil:**\n```\n{msg}```", ephemeral=True)

    def _get_item_by_id(self, item_id: int) -> dict[str, Any]:
        # Search through categories
        for cat_items in self.category_items.values():
            for it in cat_items:
                if it.get("item_id") == item_id:
                    return it
        return {}

    def _build_message(self) -> str:
        lines = []
        for item_id, qty in self.selected_items.items():
            it = self._get_item_by_id(item_id)
            name = it.get("name", "Unknown")
            price = it.get("suggested_price") or it.get("price") or 0
            lines.append(f"({format_k(qty)}) {name} / {format_k(price)} each")
        footer = "***Interested or want to negotiate, PM or add IGN: {}***".format(self.ign)
        return "\n".join(lines) + "\n" + footer


class QtyPriceModal(discord.ui.Modal, title="Set Quantity & Price"):
    def __init__(self, view: "SellPromoView", item_id: int) -> None:
        super().__init__(timeout=60.0)
        self.view = view
        self.item_id = item_id
        item = view._get_item_by_id(item_id)
        init_qty = int(item.get("item_stock") or 1)
        init_price = int(item.get("suggested_price") or item.get("price") or 0)
        self.add_item(discord.ui.InputText(label="Kuantitas", style=discord.InputTextStyle.short,
                                          value=str(init_qty), required=True))
        self.add_item(discord.ui.InputText(label="Harga per item", style=discord.InputTextStyle.short,
                                          value=str(init_price), required=True))

    async def callback(self, interaction: discord.Interaction) -> None:
        qty = int(self.children[0].value)
        price = int(self.children[1].value)
        item_id = self.item_id
        # Store selection
        if item_id in self.view.selected_items:
            self.view.selected_items[item_id] = qty
        else:
            self.view.selected_items[item_id] = qty
        # Rebuild item select with updated qty display
        # Find the category for this item
        cat = next((c for c, items in self.view.category_items.items()
                     if any(ii.get("item_id") == item_id for ii in items)), self.view.categories[0] if self.view.categories else "Other")
        await self.view._build_item_select(cat)
        await interaction.response.edit_message(view=self.view)


class IgnModal(discord.ui.Modal, title="Set Your IGN"):
    def __init__(self, view: "SellPromoView") -> None:
        super().__init__(timeout=60.0)
        self.view = view
        self.add_item(discord.ui.InputText(label="IGN Anda", style=discord.InputTextStyle.short, required=True))

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.ign = self.children[0].value
        await interaction.response.edit_message(view=self.view)


class PrevPageButton(discord.ui.Button):
    def __init__(self, view: "SellPromoView") -> None:
        super().__init__(label="Prev", style=discord.ButtonStyle.gray)
        self._view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()


class NextPageButton(discord.ui.Button):
    def __init__(view: "SellPromoView") -> None:
        super().__init__(label="Next", style=discord.ButtonStyle.gray)
        self._view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()