"""Точка входа: запуск бота.

Запуск: python bot.py
"""

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from config import BOT_TOKEN
from database import Database
import handlers_admin
import handlers_devices
import handlers_payments
import handlers_support
import handlers_user
from reminders import reminder_loop

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def main() -> None:
    if BOT_TOKEN.startswith("ВСТАВЬТЕ"):
        raise RuntimeError(
            "Не задан токен бота! Укажите его в переменной окружения BOT_TOKEN "
            "или в config.py (токен берётся у @BotFather)."
        )

    # База данных.
    db = Database()
    await db.connect()

    # HTML-разметка по умолчанию для всех сообщений.
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))

    # Роутеры: сначала админские (у них фильтр по ID), затем пользовательские.
    dp = Dispatcher(db=db)  # db автоматически попадёт в аргументы хендлеров
    dp.include_router(handlers_admin.router)
    dp.include_router(handlers_support.router)
    dp.include_router(handlers_devices.router)
    dp.include_router(handlers_user.router)
    dp.include_router(handlers_payments.router)

    # Фоновая задача с напоминаниями об окончании подписки.
    reminder_task = asyncio.create_task(reminder_loop(bot, db))

    logger.info("Бот запущен")
    try:
        # Пропускаем накопившиеся обновления и начинаем опрос Telegram.
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)
    finally:
        reminder_task.cancel()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
