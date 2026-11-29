"""Конфигурация бота.

Все настройки можно переопределить через переменные окружения,
чтобы не хранить секреты в коде.
"""

import os

# Токен бота — получить у @BotFather в Telegram.
# Лучше задать через переменную окружения BOT_TOKEN.
BOT_TOKEN = os.getenv("BOT_TOKEN", "9043443034:AAFhkFmuNErefnMmSjYX00EZo5bJGn6SrvI")

# Список ID администраторов через запятую, например: "123456789,987654321".
# Свой ID можно узнать у бота @userinfobot.
ADMIN_IDS = {
    int(x) for x in os.getenv("35457441", "").split(",") if x.strip().isdigit()
}

# Путь к файлу базы данных SQLite.
DB_PATH = os.getenv("DB_PATH", "bot_database.db")

# Длительность бесплатного пробного периода (в днях).
TRIAL_DAYS = int(os.getenv("TRIAL_DAYS", "7"))

# За сколько дней до окончания подписки напоминать пользователю
# (несколько порогов через запятую; напоминания уходят за 3 и за 1 день).
REMIND_DAYS = tuple(
    sorted((int(x) for x in os.getenv("REMIND_DAYS", "3,1").split(",")), reverse=True)
)

# Как часто (в часах) проверять подписки для отправки напоминаний.
REMINDER_INTERVAL_HOURS = int(os.getenv("REMINDER_INTERVAL_HOURS", "12"))

# Тарифные планы. Цена указывается в Telegram Stars (XTR).
# days — сколько дней добавляется к подписке при покупке.
TARIFFS = {
    "month": {"title": "1 месяц", "days": 30, "price_stars": 100},
    "quarter": {"title": "3 месяца", "days": 90, "price_stars": 270},
    "year": {"title": "12 месяцев", "days": 365, "price_stars": 990},
}

# Название приложения, подписками которого управляет бот.
APP_NAME = os.getenv("APP_NAME", "YouNext VPN")

# Приветственный баннер в стиле дизайн-системы Obsidian Shield.
WELCOME_BANNER = os.getenv("WELCOME_BANNER", "assets/welcome_banner.png")
