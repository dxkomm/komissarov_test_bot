"""Работа с базой данных SQLite (через aiosqlite).

Храним пользователей, сроки их подписок и историю платежей.
"""

from datetime import datetime, timedelta, timezone

import aiosqlite

from config import DB_PATH


def _now() -> datetime:
    """Текущее время в UTC (наивное, для единообразного хранения в БД)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Database:
    """Асинхронная обёртка над SQLite."""

    def __init__(self, path: str = DB_PATH):
        self.path = path
        self._db: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        """Открыть соединение и создать таблицы, если их ещё нет."""
        self._db = await aiosqlite.connect(self.path)
        await self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id          INTEGER PRIMARY KEY,
                username         TEXT,
                first_name       TEXT,
                subscribed_until TEXT,          -- дата окончания подписки (ISO)
                trial_used       INTEGER DEFAULT 0,  -- использован ли пробный период
                reminded_stage   INTEGER DEFAULT 0,  -- порог (в днях) последнего
                                                     -- отправленного напоминания,
                                                     -- 0 = напоминаний не было
                created_at       TEXT
            );

            CREATE TABLE IF NOT EXISTS payments (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id      INTEGER,
                tariff       TEXT,              -- ключ тарифа из config.TARIFFS
                amount_stars INTEGER,           -- сумма в Telegram Stars
                charge_id    TEXT,              -- ID платежа в Telegram
                paid_at      TEXT
            );

            CREATE TABLE IF NOT EXISTS support_tickets (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER,
                message    TEXT,                -- текст обращения
                answered   INTEGER DEFAULT 0,   -- ответила ли поддержка
                created_at TEXT
            );
            """
        )
        await self._db.commit()

    async def close(self) -> None:
        if self._db:
            await self._db.close()

    # ---------- Пользователи ----------

    async def add_user(self, user_id: int, username: str | None, first_name: str | None) -> None:
        """Зарегистрировать пользователя (если уже есть — обновить имя)."""
        await self._db.execute(
            """
            INSERT INTO users (user_id, username, first_name, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET username = excluded.username,
                                               first_name = excluded.first_name
            """,
            (user_id, username, first_name, _now().isoformat()),
        )
        await self._db.commit()

    async def get_user(self, user_id: int) -> dict | None:
        """Получить пользователя по ID или None."""
        self._db.row_factory = aiosqlite.Row
        async with self._db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def subscription_until(self, user_id: int) -> datetime | None:
        """Дата окончания подписки или None, если подписки не было."""
        user = await self.get_user(user_id)
        if user and user["subscribed_until"]:
            return datetime.fromisoformat(user["subscribed_until"])
        return None

    # ---------- Подписки ----------

    async def extend_subscription(self, user_id: int, days: int) -> datetime:
        """Продлить подписку на days дней.

        Если подписка ещё активна — прибавляем дни к текущей дате окончания,
        иначе отсчитываем от сейчас. Возвращает новую дату окончания.
        """
        current = await self.subscription_until(user_id)
        base = max(current, _now()) if current else _now()
        new_until = base + timedelta(days=days)
        await self._db.execute(
            "UPDATE users SET subscribed_until = ?, reminded_stage = 0 WHERE user_id = ?",
            (new_until.isoformat(), user_id),
        )
        await self._db.commit()
        return new_until

    async def activate_trial(self, user_id: int, days: int) -> datetime | None:
        """Активировать пробный период (один раз). None — если уже использован."""
        user = await self.get_user(user_id)
        if not user or user["trial_used"]:
            return None
        until = await self.extend_subscription(user_id, days)
        await self._db.execute("UPDATE users SET trial_used = 1 WHERE user_id = ?", (user_id,))
        await self._db.commit()
        return until

    # ---------- Платежи ----------

    async def add_payment(self, user_id: int, tariff: str, amount_stars: int, charge_id: str) -> None:
        """Сохранить успешный платёж в историю."""
        await self._db.execute(
            "INSERT INTO payments (user_id, tariff, amount_stars, charge_id, paid_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, tariff, amount_stars, charge_id, _now().isoformat()),
        )
        await self._db.commit()

    # ---------- Обращения в поддержку ----------

    async def add_ticket(self, user_id: int, message: str) -> int:
        """Сохранить обращение в поддержку. Возвращает номер обращения."""
        async with self._db.execute(
            "INSERT INTO support_tickets (user_id, message, created_at) VALUES (?, ?, ?)",
            (user_id, message, _now().isoformat()),
        ) as cur:
            ticket_id = cur.lastrowid
        await self._db.commit()
        return ticket_id

    async def mark_ticket_answered(self, ticket_id: int) -> None:
        """Отметить обращение как отвеченное."""
        await self._db.execute(
            "UPDATE support_tickets SET answered = 1 WHERE id = ?", (ticket_id,)
        )
        await self._db.commit()

    # ---------- Статистика и напоминания ----------

    async def stats(self) -> dict:
        """Сводная статистика для админ-панели."""
        now = _now().isoformat()
        async with self._db.execute("SELECT COUNT(*) FROM users") as cur:
            total = (await cur.fetchone())[0]
        async with self._db.execute(
            "SELECT COUNT(*) FROM users WHERE subscribed_until > ?", (now,)
        ) as cur:
            active = (await cur.fetchone())[0]
        async with self._db.execute(
            "SELECT COUNT(*), COALESCE(SUM(amount_stars), 0) FROM payments"
        ) as cur:
            payments_count, revenue = await cur.fetchone()
        async with self._db.execute(
            "SELECT COUNT(*) FROM support_tickets WHERE answered = 0"
        ) as cur:
            open_tickets = (await cur.fetchone())[0]
        return {
            "total_users": total,
            "active_subscriptions": active,
            "payments_count": payments_count,
            "revenue_stars": revenue,
            "open_tickets": open_tickets,
        }

    async def active_subscriptions(self) -> list[dict]:
        """Все пользователи с действующей подпиской.

        Возвращает user_id, дату окончания и порог последнего напоминания —
        логика порогов (за 3 дня, за 1 день) живёт в reminders.py.
        """
        async with self._db.execute(
            "SELECT user_id, subscribed_until, reminded_stage FROM users WHERE subscribed_until > ?",
            (_now().isoformat(),),
        ) as cur:
            rows = await cur.fetchall()
        return [
            {
                "user_id": r[0],
                "until": datetime.fromisoformat(r[1]),
                "reminded_stage": r[2],
            }
            for r in rows
        ]

    async def mark_reminded(self, user_id: int, threshold_days: int) -> None:
        """Запомнить, какое напоминание (за сколько дней) уже отправлено."""
        await self._db.execute(
            "UPDATE users SET reminded_stage = ? WHERE user_id = ?",
            (threshold_days, user_id),
        )
        await self._db.commit()

    async def users_just_expired(self) -> list[int]:
        """ID пользователей, чья подписка истекла в последние сутки
        (им отправим уведомление об окончании)."""
        now = _now()
        yesterday = now - timedelta(days=1)
        async with self._db.execute(
            "SELECT user_id FROM users WHERE subscribed_until BETWEEN ? AND ?",
            (yesterday.isoformat(), now.isoformat()),
        ) as cur:
            rows = await cur.fetchall()
        return [r[0] for r in rows]

    async def all_user_ids(self) -> list[int]:
        """ID всех пользователей (для рассылки)."""
        async with self._db.execute("SELECT user_id FROM users") as cur:
            rows = await cur.fetchall()
        return [r[0] for r in rows]
