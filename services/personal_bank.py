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

BANK_PAGE_SIZE = 15
LOG_PAGE_SIZE = 20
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
        try:
            await self._increment_personal_stats(
                user_id=user_id,
                side=side,
                item_name=str(meta.get("item_name") or "Unknown Item"),
                item_emoji=str(meta.get("item_emoji") or "🌟"),
                quantity=quantity,
                total=total,
            )
        except Exception:
            log.exception("Failed to update personal statistics")
        return {
            "item": meta,
            "tx": tx,
            "unit_price": price,
            "total": total,
            "new_stock": new_stock,
        }

    async def list_bank(self, *, user_id: str) -> list[dict[str, Any]]:
        rows = await self.banks.list_for_user(user_id=user_id)
        await self._enrich_emoji_rows(rows)
        return rows

    async def stats(self, *, user_id: str, period: str) -> dict[str, Any]:
        since = period_cutoff(period)
        if since is None:
            data = await self._stats_from_personal(user_id=user_id)
        else:
            data = await self.banks.stats(user_id=user_id, since=since)
        await self._enrich_stats(data)
        return data

    async def list_transactions(
        self,
        *,
        user_id: str,
        side: str | None,
        page: int,
        page_size: int = LOG_PAGE_SIZE,
    ) -> tuple[list[dict[str, Any]], int]:
        rows, total = await self.banks.list_transactions(
            user_id=user_id, side=side, page=page, page_size=page_size
        )
        await self._enrich_emoji_rows(rows)
        return rows, total

    async def _enrich_emoji_rows(self, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        try:
            imap = await self.items.item_map if hasattr(self.items, "item_map") else None
        except Exception:
            imap = None
        # use catalog cache via ItemService helper
        try:
            catalog = await self.items.list_items()
        except Exception:
            catalog = []
        by_id = {str(it.get("item_id")): (it.get("item_emoji") or "🌟") for it in catalog if it.get("item_id")}
        by_name = {str(it.get("item_name") or "").casefold(): (it.get("item_emoji") or "🌟") for it in catalog if it.get("item_name")}
        for row in rows:
            eid = str(row.get("item_id") or "")
            nm = str(row.get("item_name") or "").casefold()
            resolved = by_id.get(eid) or by_name.get(nm)
            if resolved:
                row["item_emoji"] = resolved

    async def _enrich_stats(self, data: dict[str, Any]) -> None:
        try:
            catalog = await self.items.list_items()
        except Exception:
            catalog = []
        by_id = {str(it.get("item_id")): (it.get("item_emoji") or "🌟") for it in catalog if it.get("item_id")}
        by_name = {str(it.get("item_name") or "").casefold(): (it.get("item_emoji") or "🌟") for it in catalog if it.get("item_name")}

        # last_5
        for tx in data.get("last_5") or []:
            eid = str(tx.get("item_id") or "")
            nm = str(tx.get("item_name") or "").casefold()
            resolved = by_id.get(eid) or by_name.get(nm)
            if resolved:
                tx["item_emoji"] = resolved

        for key in ("top_bought", "top_sold"):
            rebuilt = []
            for tup in data.get(key) or []:
                if len(tup) == 3:
                    name, emoji, qty = tup
                elif len(tup) == 2:
                    name, qty = tup
                    emoji = None
                else:
                    continue
                nm = str(name or "").casefold()
                resolved = by_name.get(nm)
                if resolved:
                    emoji = resolved
                if not emoji:
                    emoji = "🌟"
                rebuilt.append((name, emoji, qty))
            data[key] = rebuilt

    async def _ensure_personal_stats(self, user_id: str) -> None:
        doc = await self.banks.get_personal_stats(user_id=user_id)
        if doc is None:
            await self._rebuild_personal_stats(user_id=user_id)

    async def _rebuild_personal_stats(self, user_id: str) -> None:
        txs = await self.banks.list_all_transactions(user_id=user_id)
        buy_qty = buy_total = buy_count = 0
        sell_qty = sell_total = sell_count = 0
        buy_top: dict[str, dict[str, Any]] = {}
        sell_top: dict[str, dict[str, Any]] = {}
        for tx in txs:
            side = tx.get("side")
            qty = int(tx.get("quantity") or 0)
            total = int(tx.get("total") or 0)
            name = str(tx.get("item_name") or "")
            emoji = str(tx.get("item_emoji") or "🌟")
            if side == "buy":
                buy_qty += qty
                buy_total += total
                buy_count += 1
                entry = buy_top.get(name, {"emoji": emoji, "qty": 0})
                entry["emoji"] = emoji
                entry["qty"] = int(entry.get("qty") or 0) + qty
                buy_top[name] = entry
            elif side == "sell":
                sell_qty += qty
                sell_total += total
                sell_count += 1
                entry = sell_top.get(name, {"emoji": emoji, "qty": 0})
                entry["emoji"] = emoji
                entry["qty"] = int(entry.get("qty") or 0) + qty
                sell_top[name] = entry
        # gold = net earned (sell total - buy total)
        gold = sell_total - buy_total
        doc = {
            "buy_qty": buy_qty,
            "buy_total": buy_total,
            "buy_count": buy_count,
            "sell_qty": sell_qty,
            "sell_total": sell_total,
            "sell_count": sell_count,
            "buy_top": buy_top,
            "sell_top": sell_top,
            "gold": gold,
        }
        await self.banks.set_personal_stats(user_id=user_id, doc=doc)

    async def _increment_personal_stats(
        self,
        *,
        user_id: str,
        side: str,
        item_name: str,
        item_emoji: str,
        quantity: int,
        total: int,
    ) -> None:
        await self._ensure_personal_stats(user_id=user_id)
        doc = await self.banks.get_personal_stats(user_id=user_id) or {}
        if side == "buy":
            doc["buy_qty"] = int(doc.get("buy_qty") or 0) + quantity
            doc["buy_total"] = int(doc.get("buy_total") or 0) + total
            doc["buy_count"] = int(doc.get("buy_count") or 0) + 1
            # Gold decreases on buy (spending)
            doc["gold"] = int(doc.get("gold") or 0) - total
            top = doc.get("buy_top") or {}
            if not isinstance(top, dict):
                top = {}
            entry = top.get(item_name, {"emoji": item_emoji, "qty": 0})
            if not isinstance(entry, dict):
                entry = {"emoji": item_emoji, "qty": 0}
            entry["emoji"] = item_emoji or entry.get("emoji") or "🌟"
            entry["qty"] = int(entry.get("qty") or 0) + quantity
            top[item_name] = entry
            doc["buy_top"] = top
        else:
            doc["sell_qty"] = int(doc.get("sell_qty") or 0) + quantity
            doc["sell_total"] = int(doc.get("sell_total") or 0) + total
            doc["sell_count"] = int(doc.get("sell_count") or 0) + 1
            # Gold increases on sell (earning)
            doc["gold"] = int(doc.get("gold") or 0) + total
            top = doc.get("sell_top") or {}
            if not isinstance(top, dict):
                top = {}
            entry = top.get(item_name, {"emoji": item_emoji, "qty": 0})
            if not isinstance(entry, dict):
                entry = {"emoji": item_emoji, "qty": 0}
            entry["emoji"] = item_emoji or entry.get("emoji") or "🌟"
            entry["qty"] = int(entry.get("qty") or 0) + quantity
            top[item_name] = entry
            doc["sell_top"] = top
        # strip meta keys not needed
        for k in ("user_id", "updated_at", "_id"):
            doc.pop(k, None)
        await self.banks.set_personal_stats(user_id=user_id, doc=doc)

    async def modify_gold(self, *, user_id: str, amount: int) -> None:
        """Add or subtract gold from a user's personal balance.

        Positive `amount` adds gold; negative `amount` removes gold.
        The user's gold balance will never go below 0.
        """
        await self._ensure_personal_stats(user_id=user_id)
        doc = await self.banks.get_personal_stats(user_id=user_id) or {}
        current = int(doc.get("gold") or 0)
        new_balance = max(0, current + amount)
        doc["gold"] = new_balance
        await self.banks.set_personal_stats(user_id=user_id, doc=doc)

    async def _stats_from_personal(self, *, user_id: str) -> dict[str, Any]:
        await self._ensure_personal_stats(user_id=user_id)
        pstats = await self.banks.get_personal_stats(user_id=user_id) or {}
        bank_rows = await self.list_bank(user_id=user_id)
        stock_units = 0
        stock_value = 0
        for row in bank_rows:
            qty = int(row.get("item_stock") or 0)
            price = int(row.get("item_price") or 0)
            stock_units += qty
            stock_value += qty * price

        gold = int(pstats.get("gold") or 0)

        def _top(raw: Any) -> list[tuple[Any, ...]]:
            out: list[tuple[Any, ...]] = []
            if isinstance(raw, dict):
                for name, info in raw.items():
                    if isinstance(info, dict):
                        emoji = info.get("emoji") or "🌟"
                        qty = int(info.get("qty") or 0)
                    elif isinstance(info, (list, tuple)):
                        emoji = info[0] if len(info) > 1 else "🌟"
                        qty = int(info[-1]) if info else 0
                    else:
                        emoji = "🌟"
                        qty = 0
                    out.append((name, emoji, qty))
            return sorted(out, key=lambda kv: kv[2], reverse=True)[:5]

        top_bought = _top(pstats.get("buy_top"))
        top_sold = _top(pstats.get("sell_top"))

        rows, _ = await self.banks.list_transactions(
            user_id=user_id, side=None, page=0, page_size=5
        )
        await self._enrich_emoji_rows(rows)
        last_5 = rows

        return {
            "stock_units": stock_units,
            "stock_value": stock_value,
            "bank_count": len(bank_rows),
            "buy_qty": int(pstats.get("buy_qty") or 0),
            "buy_total": int(pstats.get("buy_total") or 0),
            "buy_count": int(pstats.get("buy_count") or 0),
            "sell_qty": int(pstats.get("sell_qty") or 0),
            "sell_total": int(pstats.get("sell_total") or 0),
            "sell_count": int(pstats.get("sell_count") or 0),
            "top_bought": top_bought,
            "top_sold": top_sold,
            "last_5": last_5,
            "last_tx": None,
            "gold": gold,
        }

    async def clear_old_transactions(self, *, days: int = 365) -> int:
        # Backfill statistics for all users who have transactions first.
        try:
            user_ids = await self.banks.distinct_transaction_users()
        except Exception:
            user_ids = []
        for uid in user_ids or []:
            try:
                await self._ensure_personal_stats(str(uid))
                await self._rebuild_personal_stats(str(uid))
            except Exception:
                log.exception("Failed to rebuild personal stats for %s", uid)
        deleted = await self.banks.delete_transactions_older_than(days=days)
        return int(deleted or 0)
