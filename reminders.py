"""Фоновые напоминания об окончании подписки.

Периодически проверяет базу и отправляет пользователям:
- напоминания по порогам из REMIND_DAYS (по умолчанию за 3 и за 1 день);
- уведомление в день окончания подписки.
"""

import asyncio
import logging
from datetime import datetime, timezone

from aiogram import Bot

from config import REMIND_DAYS, REMINDER_INTERVAL_HOURS
from database import Database
from keyboards import renew_keyboard

logger = logging.getLogger(__name__)


def _now() -> datetime:
    """Текущее время в UTC (наивное, как в БД)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _days_word(n: int) -> str:
    """Правильная форма слова «день»: 1 день, 3 дня, 5 дней."""
    if 11 <= n % 100 <= 14:
        return "дней"
    return {1: "день", 2: "дня", 3: "дня", 4: "дня"}.get(n % 10, "дней")


async def _notify_expiring(bot: Bot, db: Database) -> None:
    """Напомнить тем, у кого подписка подходит к очередному порогу.

    Для каждой активной подписки выбираем самый срочный применимый порог
    (например, при остатке 2,5 дня — «за 3 дня», при остатке 20 часов —
    «за 1 день») и отправляем напоминание, если его ещё не было.
    """
    now = _now()
    for sub in await db.active_subscriptions():
        days_left = (sub["until"] - now).total_seconds() / 86400

        # Подходящие пороги: те, до которых осталось меньше времени,
        # и которые ещё не отправлялись (пороги убывают: 3 → 1).
        due = [
            t
            for t in REMIND_DAYS
            if days_left <= t and (sub["reminded_stage"] == 0 or t < sub["reminded_stage"])
        ]
        if not due:
            continue
        threshold = min(due)  # самый срочный из применимых

        # Округляем остаток вверх: 2,5 дня показываем как «3 дня».
        n = max(1, int(days_left) + (1 if days_left % 1 else 0))
        try:
            await bot.send_message(
                sub["user_id"],
                f"⏳ До окончания подписки осталось <b>{n} {_days_word(n)}</b>.\n"
                "Продлите её, чтобы защита не прервалась.",
                reply_markup=renew_keyboard(),
            )
            await db.mark_reminded(sub["user_id"], threshold)
        except Exception as e:
            logger.warning("Не удалось отправить напоминание %s: %s", sub["user_id"], e)


async def _notify_expired(bot: Bot, db: Database) -> None:
    """Уведомить тех, у кого подписка только что закончилась."""
    for user_id in await db.users_just_expired():
        try:
            await bot.send_message(
                user_id,
                "❌ Ваша подписка закончилась.\n"
                "Оформите продление, чтобы снова включить защиту.",
                reply_markup=renew_keyboard(),
            )
        except Exception as e:
            logger.warning("Не удалось отправить уведомление %s: %s", user_id, e)


async def reminder_loop(bot: Bot, db: Database) -> None:
    """Бесконечный цикл проверки подписок (запускается фоновой задачей)."""
    while True:
        try:
            await _notify_expiring(bot, db)
            await _notify_expired(bot, db)
        except Exception as e:
            logger.exception("Ошибка в цикле напоминаний: %s", e)
        # Спим до следующей проверки.
        await asyncio.sleep(REMINDER_INTERVAL_HOURS * 3600)
