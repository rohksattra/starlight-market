# Mongo queries for the personal bank collections.
"""Mongo queries for the personal bank collections."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from bson.int64 import Int64

from core.time import utc_now
from database.connection import get_db

Session = Any


class PersonalBankRepo:
    def __init__(self, db_name: str) -> None:
        self.db = get_db(db_name)
        self.banks = self.db.personal_banks
        self.transactions = self.db.personal_transactions
        self.statistics = self.db.personal_statistics

    async def get(self, *, user_id: str, item_id: str) -> dict[str, Any] | None:
        return await self.banks.find_one(
            {"user_id": user_id, "item_id": item_id}, {"_id": 0}
        )

    async def upsert(
        self,
        *,
        user_id: str,
        item_id: str,
        item_name: str,
        item_category: str,
        item_emoji: str,
        item_price: int,
        item_stock: int,
    ) -> dict[str, Any]:
        now = utc_now()
        doc = {
            "user_id": user_id,
            "item_id": item_id,
            "item_name": item_name,
            "item_category": item_category,
            "item_emoji": item_emoji or "🌟",
            "item_price": Int64(item_price),
            "item_stock": Int64(item_stock),
            "updated_at": now,
        }
        await self.banks.update_one(
            {"user_id": user_id, "item_id": item_id},
            {"$set": doc, "$setOnInsert": {"created_at": now}},
            upsert=True,
        )
        return await self.get(user_id=user_id, item_id=item_id) or doc

    async def set_stock(
        self, *, user_id: str, item_id: str, new_stock: int
    ) -> dict[str, Any] | None:
        await self.banks.update_one(
            {"user_id": user_id, "item_id": item_id},
            {"$set": {"item_stock": Int64(new_stock), "updated_at": utc_now()}},
        )
        return await self.get(user_id=user_id, item_id=item_id)

    async def set_price(
        self, *, user_id: str, item_id: str, new_price: int
    ) -> dict[str, Any] | None:
        await self.banks.update_one(
            {"user_id": user_id, "item_id": item_id},
            {"$set": {"item_price": Int64(new_price), "updated_at": utc_now()}},
        )
        return await self.get(user_id=user_id, item_id=item_id)

    async def list_for_user(self, *, user_id: str) -> list[dict[str, Any]]:
        cursor = self.banks.find({"user_id": user_id}, {"_id": 0}).sort(
            [("item_category", 1), ("item_name", 1)]
        )
        return await cursor.to_list(None)

    async def delete(self, *, user_id: str, item_id: str) -> bool:
        res = await self.banks.delete_one({"user_id": user_id, "item_id": item_id})
        return res.deleted_count > 0

    async def add_transaction(
        self,
        *,
        user_id: str,
        side: str,
        item_id: str,
        item_name: str,
        item_emoji: str = "🌟",
        quantity: int,
        unit_price: int,
        total: int,
    ) -> dict[str, Any]:
        tx_id = uuid.uuid4().hex
        doc = {
            "transaction_id": tx_id,
            "user_id": user_id,
            "side": side,
            "item_id": item_id,
            "item_name": item_name,
            "item_emoji": item_emoji or "🌟",
            "quantity": Int64(quantity),
            "unit_price": Int64(unit_price),
            "total": Int64(total),
            "created_at": utc_now(),
        }
        await self.transactions.insert_one(doc)
        return doc

    async def list_transactions(
        self,
        *,
        user_id: str,
        side: str | None = None,
        page: int = 0,
        page_size: int = 25,
    ) -> tuple[list[dict[str, Any]], int]:
        match: dict[str, Any] = {"user_id": user_id}
        if side in ("buy", "sell"):
            match["side"] = side
        total = await self.transactions.count_documents(match)
        cursor = (
            self.transactions.find(match, {"_id": 0})
            .sort("created_at", -1)
            .skip(page * page_size)
            .limit(page_size)
        )
        rows = await cursor.to_list(None)
        return rows, total

    async def stats(
        self,
        *,
        user_id: str,
        since: datetime | None,
    ) -> dict[str, Any]:
        bank_rows = await self.list_for_user(user_id=user_id)
        tx_match: dict[str, Any] = {"user_id": user_id}
        if since is not None:
            tx_match["created_at"] = {"$gte": since}
        txs = await self.transactions.find(tx_match, {"_id": 0}).to_list(None)

        stock_units = 0
        stock_value = 0
        for row in bank_rows:
            qty = int(row.get("item_stock") or 0)
            price = int(row.get("item_price") or 0)
            stock_units += qty
            stock_value += qty * price

        buy_qty = 0
        buy_total = 0
        buy_count = 0
        sell_qty = 0
        sell_total = 0
        sell_count = 0
        buy_top: dict[str, list[Any]] = {}
        sell_top: dict[str, list[Any]] = {}
        last_tx = None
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
                if name in buy_top:
                    buy_top[name][1] += qty
                else:
                    buy_top[name] = [emoji, qty]
            elif side == "sell":
                sell_qty += qty
                sell_total += total
                sell_count += 1
                if name in sell_top:
                    sell_top[name][1] += qty
                else:
                    sell_top[name] = [emoji, qty]
            if last_tx is None or tx.get("created_at", datetime.min) > last_tx.get(
                "created_at", datetime.min
            ):
                last_tx = tx

        top_bought = sorted(
            ((name, info[0], info[1]) for name, info in buy_top.items()),
            key=lambda kv: kv[2],
            reverse=True,
        )[:5]
        top_sold = sorted(
            ((name, info[0], info[1]) for name, info in sell_top.items()),
            key=lambda kv: kv[2],
            reverse=True,
        )[:5]
        last_5 = sorted(
            txs, key=lambda t: t.get("created_at", datetime.min), reverse=True
        )[:5]

        # gold = net earned (sell total - buy total) for the period
        gold = sell_total - buy_total
        return {
            "stock_units": stock_units,
            "stock_value": stock_value,
            "bank_count": len(bank_rows),
            "buy_qty": buy_qty,
            "buy_total": buy_total,
            "buy_count": buy_count,
            "sell_qty": sell_qty,
            "sell_total": sell_total,
            "sell_count": sell_count,
            "top_bought": top_bought,
            "top_sold": top_sold,
            "last_5": last_5,
            "last_tx": last_tx,
            "gold": gold,
        }

    async def get_personal_stats(self, *, user_id: str) -> dict[str, Any] | None:
        return await self.statistics.find_one({"user_id": user_id}, {"_id": 0})

    async def set_personal_stats(self, *, user_id: str, doc: dict[str, Any]) -> None:
        payload = dict(doc)
        payload["user_id"] = user_id
        payload["updated_at"] = utc_now()
        await self.statistics.update_one(
            {"user_id": user_id}, {"$set": payload}, upsert=True
        )

    async def list_all_transactions(self, *, user_id: str) -> list[dict[str, Any]]:
        cursor = self.transactions.find({"user_id": user_id}, {"_id": 0}).sort(
            "created_at", 1
        )
        return await cursor.to_list(None)

    async def distinct_transaction_users(self) -> list[str]:
        return await self.transactions.distinct("user_id")

    async def delete_transactions_older_than(
        self, *, days: int, user_id: str | None = None
    ) -> int:
        from datetime import timedelta

        cutoff = utc_now() - timedelta(days=days)
        match: dict[str, Any] = {"created_at": {"$lt": cutoff}}
        if user_id is not None:
            match["user_id"] = user_id
        res = await self.transactions.delete_many(match)
        return int(res.deleted_count or 0)
