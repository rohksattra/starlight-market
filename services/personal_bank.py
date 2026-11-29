# Personal bank service: stock, price, transactions, stats.
"""Personal bank service: stock, price, transactions, stats."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from core.period import period_cutoff
from core.tenant import GameContext
from database.personal import PersonalBankRepo
from services.items import ItemService

log = logging.getLogger("services.personal_bank")

BANK_PAGE_SIZE = 25
LOG_PAGE_SIZE = 25
VIEW_TIMEOUT_SECONDS = 180


class PersonalBankService:
    def __init__(self, ctx: GameContext) -> None:
        self.ctx = ctx
        self.banks = PersonalBankRepo(ctx.db_name)
        self.items = ItemService(ctx)

    async def item_meta(self, item_id: str) -> dict[str, Any] | None:
        return await self.items.get_by_id(item_id)

    async def get_stock(self, *, user_id: str, item_id: str) -> int:
        doc = await self.banks.get(user_id=user_id, item_id=item_id)
        return int((doc or {}).get("item_stock") or 0)

    async def add_stock(
        self, *, user_id: str, item_id: str, quantity: int
    ) -> dict[str, Any]:
        meta = await self.item_meta(item_id)
        if meta is None:
            raise ValueError("Item not found in catalog")
        doc = await self.banks.get(user_id=user_id, item_id=item_id)
        if doc is None:
            raise ValueError(
                f"**{meta['item_name']}** is not in your personal bank yet. "
                "Use `/p-add-item` first."
            )
        new_stock = int(doc.get("item_stock") or 0) + quantity
        if new_stock < 0:
            raise ValueError("Stock cannot go below 0")
        updated = await self.banks.set_stock(
            user_id=user_id, item_id=item_id, new_stock=new_stock
        )
        return {"item": meta, "quantity": quantity, "new_stock": new_stock, "doc": updated}

    async def reduce_stock(
        self, *, user_id: str, item_id: str, quantity: int
    ) -> dict[str, Any]:
        meta = await self.item_meta(item_id)
        if meta is None:
            raise ValueError("Item not found in catalog")
        doc = await self.banks.get(user_id=user_id, item_id=item_id)
        if doc is None:
            raise ValueError(
                f"**{meta['item_name']}** is not in your personal bank yet. "
                "Use `/p-add-item` first."
            )
        current = int(doc.get("item_stock") or 0)
        if quantity > current:
            raise ValueError(
                f"Cannot reduce {quantity}; only {current} in stock."
            )
        new_stock = current - quantity
        updated = await self.banks.set_stock(
            user_id=user_id, item_id=item_id, new_stock=new_stock
        )
        return {"item": meta, "quantity": quantity, "new_stock": new_stock, "doc": updated}

    async def add_item(
        self,
        *,
        user_id: str,
        item_id: str,
    ) -> dict[str, Any]:
        meta = await self.item_meta(item_id)
        if meta is None:
            raise ValueError("Item not found in catalog")
        existing = await self.banks.get(user_id=user_id, item_id=item_id)
        if existing is not None:
            raise ValueError(
                f"**{meta['item_name']}** is already in your personal bank. "
                "Use `/p-stock` to adjust stock or `/p-update-item-price` to change price."
            )
        price = int(meta.get("item_price") or 0)
        doc = await self.banks.upsert(
            user_id=user_id,
            item_id=item_id,
            item_name=str(meta.get("item_name") or "Unknown Item"),
            item_category=str(meta.get("item_category") or ""),
            item_emoji=str(meta.get("item_emoji") or "🌟"),
            item_price=price,
            item_stock=0,
        )
        return {"item": meta, "doc": doc}

    async def update_item_price(
        self, *, user_id: str, item_id: str, new_price: int
    ) -> dict[str, Any]:
        if new_price < 0:
            raise ValueError("Price cannot be negative")
        meta = await self.item_meta(item_id)
        if meta is None:
            raise ValueError("Item not found in catalog")
        doc = await self.banks.get(user_id=user_id, item_id=item_id)
        if doc is None:
            raise ValueError(
                f"**{meta['item_name']}** is not in your personal bank yet. "
                "Use `/p-add-item` first."
            )
        updated = await self.banks.set_price(
            user_id=user_id, item_id=item_id, new_price=new_price
        )
        return {"item": meta, "doc": updated, "new_price": new_price}

    async def record_transaction(
        self,
        *,
        user_id: str,
        side: str,
        item_id: str,
        quantity: int,
        unit_price: int | None = None,
    ) -> dict[str, Any]:
        if side not in ("buy", "sell"):
            raise ValueError("side must be buy or sell")
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        meta = await self.item_meta(item_id)
        if meta is None:
            raise ValueError("Item not found in catalog")
        doc = await self.banks.get(user_id=user_id, item_id=item_id)
        if doc is None:
            raise ValueError(
                f"**{meta['item_name']}** is not in your personal bank yet. "
                "Use `/p-add-item` first."
            )
        price = unit_price if unit_price is not None else int(doc.get("item_price") or 0)
        if price < 0:
            raise ValueError("Price cannot be negative")
        current_stock = int(doc.get("item_stock") or 0)
        if side == "buy":
            new_stock = current_stock + quantity
        else:
            if quantity > current_stock:
                raise ValueError(
                    f"Cannot sell {quantity}; only {current_stock} in stock."
                )
            new_stock = current_stock - quantity
        await self.banks.set_stock(
            user_id=user_id, item_id=item_id, new_stock=new_stock
        )
        total = price * quantity
        tx = await self.banks.add_transaction(
            user_id=user_id,
            side=side,
            item_id=item_id,
            item_name=str(meta.get("item_name") or "Unknown Item"),
            item_emoji=str(meta.get("item_emoji") or "🌟"),
            quantity=quantity,
            unit_price=price,
            total=total,
        )
        return {
            "item": meta,
            "tx": tx,
            "unit_price": price,
            "total": total,
            "new_stock": new_stock,
        }

    async def list_bank(self, *, user_id: str) -> list[dict[str, Any]]:
        return await self.banks.list_for_user(user_id=user_id)

    async def stats(self, *, user_id: str, period: str) -> dict[str, Any]:
        since = period_cutoff(period)
        return await self.banks.stats(user_id=user_id, since=since)

    async def list_transactions(
        self,
        *,
        user_id: str,
        side: str | None,
        page: int,
        page_size: int = LOG_PAGE_SIZE,
    ) -> tuple[list[dict[str, Any]], int]:
        return await self.banks.list_transactions(
            user_id=user_id, side=side, page=page, page_size=page_size
        )
