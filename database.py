"""Работа с базой данных SQLite (через aiosqlite).

Храним пользователей, сроки их подписок и историю платежей.
"""

import secrets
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

            CREATE TABLE IF NOT EXISTS subscriptions (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                special_id   TEXT UNIQUE,        -- публичный номер подписки (YN-XXXXXXXX)
                user_id      INTEGER,
                tariff       TEXT,               -- ключ тарифа из config.TARIFFS или 'trial'
                amount_stars INTEGER DEFAULT 0,  -- полученная сумма в Telegram Stars
                started_at   TEXT,               -- начало подписки (ISO)
                ends_at      TEXT,               -- конец подписки (ISO)
                created_at   TEXT
            );

            CREATE TABLE IF NOT EXISTS devices (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id         INTEGER,
                name            TEXT,     -- название устройства, как ввёл пользователь
                subscription_id INTEGER,  -- к какой подписке подключено
                connected_at    TEXT,     -- когда подключено к подписке
                created_at      TEXT
            );
            """
        )
        await self._db.commit()
        await self._migrate()

    async def _migrate(self) -> None:
        """Добавить недостающие колонки в старых базах (если бот уже запускался)."""
        async with self._db.execute("PRAGMA table_info(devices)") as cur:
            columns = {row[1] for row in await cur.fetchall()}
        if "subscription_id" not in columns:
            await self._db.execute("ALTER TABLE devices ADD COLUMN subscription_id INTEGER")
        if "connected_at" not in columns:
            await self._db.execute("ALTER TABLE devices ADD COLUMN connected_at TEXT")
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

    # ---------- Подписки ----------

    async def _create_subscription(
        self,
        user_id: int,
        tariff: str,
        amount_stars: int,
        started_at: datetime,
        ends_at: datetime,
    ) -> tuple[int, str]:
        """Создать запись о подписке с уникальным публичным номером.

        Возвращает (id записи, special_id вида YN-XXXXXXXX).
        """
        for _ in range(5):  # на случай редкого совпадения номера — пробуем снова
            special_id = "YN-" + secrets.token_hex(4).upper()
            try:
                async with self._db.execute(
                    """
                    INSERT INTO subscriptions
                        (special_id, user_id, tariff, amount_stars, started_at, ends_at, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        special_id,
                        user_id,
                        tariff,
                        amount_stars,
                        started_at.isoformat(),
                        ends_at.isoformat(),
                        _now().isoformat(),
                    ),
                ) as cur:
                    row_id = cur.lastrowid
                await self._db.commit()
                return row_id, special_id
            except aiosqlite.IntegrityError:
                continue
        raise RuntimeError("Не удалось сгенерировать уникальный номер подписки")

    async def extend_subscription(
        self, user_id: int, days: int, tariff: str, amount_stars: int = 0
    ) -> tuple[datetime, str]:
        """Продлить подписку на days дней и создать запись о ней.

        Если подписка ещё активна — прибавляем дни к текущей дате окончания,
        иначе отсчитываем от сейчас. Каждая покупка (и триал) — отдельная
        запись со своим special_id, датами и полученной суммой.
        Возвращает (новая дата окончания, special_id записи).
        """
        current = await self.subscription_until(user_id)
        base = max(current, _now()) if current else _now()
        new_until = base + timedelta(days=days)
        await self._db.execute(
            "UPDATE users SET subscribed_until = ?, reminded_stage = 0 WHERE user_id = ?",
            (new_until.isoformat(), user_id),
        )
        await self._db.commit()
        sub_id, special_id = await self._create_subscription(
            user_id, tariff, amount_stars, base, new_until
        )
        # Устройства, добавленные без подписки, подключаем к новой записи.
        await self.attach_devices_to_subscription(user_id, sub_id)
        return new_until, special_id

    async def activate_trial(self, user_id: int, days: int) -> datetime | None:
        """Активировать пробный период (один раз). None — если уже использован."""
        user = await self.get_user(user_id)
        if not user or user["trial_used"]:
            return None
        # Триал — тоже запись о подписке, с нулевой суммой.
        until, _ = await self.extend_subscription(user_id, days, tariff="trial", amount_stars=0)
        await self._db.execute("UPDATE users SET trial_used = 1 WHERE user_id = ?", (user_id,))
        await self._db.commit()
        return until

    async def active_subscription(self, user_id: int) -> dict | None:
        """Активная запись о подписке (самая поздняя из действующих)."""
        async with self._db.execute(
            """
            SELECT id, special_id, tariff, amount_stars, started_at, ends_at
            FROM subscriptions
            WHERE user_id = ? AND ends_at > ?
            ORDER BY ends_at DESC LIMIT 1
            """,
            (user_id, _now().isoformat()),
        ) as cur:
            row = await cur.fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "special_id": row[1],
            "tariff": row[2],
            "amount_stars": row[3],
            "started_at": datetime.fromisoformat(row[4]),
            "ends_at": datetime.fromisoformat(row[5]),
        }

    async def subscription_details(self, user_id: int) -> dict | None:
        """Запись о подписке вместе со списком подключённых устройств."""
        sub = await self.active_subscription(user_id)
        if not sub:
            return None
        async with self._db.execute(
            """
            SELECT name, connected_at FROM devices
            WHERE subscription_id = ? ORDER BY connected_at
            """,
            (sub["id"],),
        ) as cur:
            rows = await cur.fetchall()
        sub["devices"] = [
            {
                "name": r[0],
                "connected_at": datetime.fromisoformat(r[1]) if r[1] else None,
            }
            for r in rows
        ]
        return sub

    # ---------- Платежи ----------

    async def add_payment(self, user_id: int, tariff: str, amount_stars: int, charge_id: str) -> None:
        """Сохранить успешный платёж в историю."""
        await self._db.execute(
            "INSERT INTO payments (user_id, tariff, amount_stars, charge_id, paid_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, tariff, amount_stars, charge_id, _now().isoformat()),
        )
        await self._db.commit()

    # ---------- Устройства ----------

    async def devices(self, user_id: int) -> list[dict]:
        """Список устройств пользователя (сначала старые)."""
        async with self._db.execute(
            """
            SELECT id, name, subscription_id, connected_at, created_at
            FROM devices WHERE user_id = ? ORDER BY id
            """,
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [
            {
                "id": r[0],
                "name": r[1],
                "subscription_id": r[2],
                "connected_at": r[3],
                "created_at": r[4],
            }
            for r in rows
        ]

    async def devices_count(self, user_id: int) -> int:
        """Сколько устройств уже добавлено."""
        async with self._db.execute(
            "SELECT COUNT(*) FROM devices WHERE user_id = ?", (user_id,)
        ) as cur:
            return (await cur.fetchone())[0]

    async def device_name_exists(self, user_id: int, name: str) -> bool:
        """Есть ли у пользователя устройство с таким названием."""
        async with self._db.execute(
            "SELECT 1 FROM devices WHERE user_id = ? AND name = ? LIMIT 1",
            (user_id, name),
        ) as cur:
            return await cur.fetchone() is not None

    async def add_device(self, user_id: int, name: str, max_devices: int) -> bool:
        """Добавить устройство и подключить его к активной подписке.

        Если подписки сейчас нет, устройство сохраняется без привязки —
        подключится при появлении подписки (см. attach_devices_to_subscription).
        False — если лимит уже исчерпан.
        """
        if await self.devices_count(user_id) >= max_devices:
            return False
        sub = await self.active_subscription(user_id)
        now = _now().isoformat()
        await self._db.execute(
            """
            INSERT INTO devices (user_id, name, subscription_id, connected_at, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, name, sub["id"] if sub else None, now if sub else None, now),
        )
        await self._db.commit()
        return True

    async def attach_devices_to_subscription(self, user_id: int, subscription_id: int) -> None:
        """Перепривязать все устройства пользователя к новой записи о подписке.

        Время первого подключения сохраняется: меняется только привязка,
        connected_at у уже подключённых устройств не трогаем.
        """
        await self._db.execute(
            """
            UPDATE devices
            SET subscription_id = ?, connected_at = COALESCE(connected_at, ?)
            WHERE user_id = ?
            """,
            (subscription_id, _now().isoformat(), user_id),
        )
        await self._db.commit()

    async def remove_device(self, user_id: int, device_id: int) -> bool:
        """Удалить устройство (только своё). False — если не найдено."""
        async with self._db.execute(
            "DELETE FROM devices WHERE id = ? AND user_id = ?", (device_id, user_id)
        ) as cur:
            removed = cur.rowcount > 0
        await self._db.commit()
        return removed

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
