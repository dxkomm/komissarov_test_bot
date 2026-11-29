"""Inline-клавиатуры бота."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import TARIFFS, TRIAL_DAYS


def main_menu(can_add_device: bool = True) -> InlineKeyboardMarkup:
    """Главное меню, которое видит пользователь после /start.

    Кнопка «Добавить устройство» — всегда наверху, но когда лимит
    устройств исчерпан, она ведёт на предупреждение вместо добавления.
    """
    builder = InlineKeyboardBuilder()
    add_callback = "device_add" if can_add_device else "device_limit"
    builder.row(InlineKeyboardButton(text="📱➕ Добавить устройство", callback_data=add_callback))
    builder.row(InlineKeyboardButton(text="📱 Мои устройства", callback_data="devices"))
    builder.row(InlineKeyboardButton(text="⚡ Тарифы", callback_data="tariffs"))
    builder.row(InlineKeyboardButton(text="🛡 Моя подписка", callback_data="my_subscription"))
    builder.row(InlineKeyboardButton(text=f"🎁 Пробные {TRIAL_DAYS} дней", callback_data="trial"))
    builder.row(InlineKeyboardButton(text="🆘 Поддержка", callback_data="support"))
    builder.row(InlineKeyboardButton(text="❓ Помощь", callback_data="help"))
    return builder.as_markup()


def tariffs_keyboard() -> InlineKeyboardMarkup:
    """Список тарифов с ценами."""
    builder = InlineKeyboardBuilder()
    for key, t in TARIFFS.items():
        builder.row(
            InlineKeyboardButton(
                text=f"{t['title']} — {t['price_stars']} ⭐️",
                callback_data=f"buy:{key}",
            )
        )
    builder.row(InlineKeyboardButton(text="⬅️ Назад", callback_data="menu"))
    return builder.as_markup()


def devices_keyboard(devices: list[dict], can_add: bool) -> InlineKeyboardMarkup:
    """Экран «Мои устройства»: список с кнопками удаления и добавление."""
    builder = InlineKeyboardBuilder()
    for d in devices:
        builder.row(
            InlineKeyboardButton(text=f"🗑 {d['name']}", callback_data=f"device_del:{d['id']}")
        )
    if can_add:
        builder.row(InlineKeyboardButton(text="➕ Добавить устройство", callback_data="device_add"))
    builder.row(InlineKeyboardButton(text="⬅️ Назад", callback_data="menu"))
    return builder.as_markup()


def back_to_menu() -> InlineKeyboardMarkup:
    """Одна кнопка «Назад» в главное меню."""
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]]
    )


def renew_keyboard() -> InlineKeyboardMarkup:
    """Кнопка «Продлить» — показываем в напоминаниях и статусе подписки."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="💳 Продлить подписку", callback_data="tariffs"))
    builder.row(InlineKeyboardButton(text="⬅️ В меню", callback_data="menu"))
    return builder.as_markup()
