"""Конфигурация бота.

Секреты (токен бота и ID администраторов) хранятся отдельно от кода —
в файле .env рядом с этим модулем (шаблон — .env.example).
Любую настройку можно переопределить переменной окружения:
она имеет приоритет над значением из .env.
"""

import os
from pathlib import Path

# Файл с секретами лежит рядом с config.py.
ENV_FILE = Path(__file__).parent / ".env"


def _load_dotenv(path: Path) -> None:
    """Загрузить пары КЛЮЧ=значение из .env в переменные окружения.

    Переменные, уже заданные в окружении, не перезаписываются.
    """
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        # Пропускаем пустые строки и комментарии.
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


_load_dotenv(ENV_FILE)

# Токен бота — получить у @BotFather в Telegram. Задаётся в .env.
BOT_TOKEN = os.getenv("BOT_TOKEN", "ВСТАВЬТЕ_ТОКЕН_ОТ_BOTFATHER")

# Список ID администраторов через запятую, например: "123456789,987654321".
# Свой ID можно узнать у бота @userinfobot. Задаётся в .env.
ADMIN_IDS = {
    int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()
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
    "month": {"title": "1 месяц", "days": 30, "price_stars": 500},
    "quarter": {"title": "3 месяца", "days": 90, "price_stars": 1350},
    "half": {"title": "6 месяцев", "days": 180, "price_stars": 2250},
    "year": {"title": "12 месяцев", "days": 365, "price_stars": 5000},
}

# Максимальное число устройств на одну подписку.
MAX_DEVICES = int(os.getenv("MAX_DEVICES", "5"))

# Название приложения, подписками которого управляет бот.
APP_NAME = os.getenv("APP_NAME", "YouNext VPN")

# Приветственный баннер в стиле дизайн-системы Obsidian Shield.
WELCOME_BANNER = os.getenv("WELCOME_BANNER", "assets/welcome_banner.png")
