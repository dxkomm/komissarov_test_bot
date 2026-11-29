"""Обработчики пользовательских команд и кнопок.

Оформление — в стиле дизайн-системы приложения (Obsidian Shield):
щит и молния как метафоры защиты, зелёный — активные состояния.
"""

from datetime import datetime
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, LabeledPrice, Message

from config import APP_NAME, MAX_DEVICES, TARIFFS, TRIAL_DAYS, WELCOME_BANNER
from database import Database
from keyboards import back_to_menu, main_menu, renew_keyboard, tariffs_keyboard

router = Router()

# Путь к баннеру считаем от папки бота — так бот запускается из любой директории.
BANNER_PATH = Path(__file__).parent / WELCOME_BANNER

WELCOME_TEXT = (
    "🛡 <b>{app}</b> — ваш доступ под защитой.\n\n"
    "Здесь можно оформить, продлить и проверить подписку.\n"
    "Выберите раздел:"
)

HELP_TEXT = (
    "❓ <b>Помощь</b>\n\n"
    "⚡ <b>Тарифы</b> — выбор и покупка подписки за Telegram Stars.\n"
    "🛡 <b>Моя подписка</b> — статус и дата окончания.\n"
    f"🎁 <b>Пробный период</b> — бесплатный доступ на {TRIAL_DAYS} дн. (один раз).\n"
    "🆘 <b>Поддержка</b> — связаться с техподдержкой.\n\n"
    "Если что-то пошло не так — напишите в поддержку, мы ответим прямо в боте."
)


async def _show(message: Message, text: str, reply_markup) -> None:
    """Отрисовать экран бота.

    Меню живёт на сообщении с баннером, поэтому для фото меняем подпись,
    а для обычных сообщений — текст.
    """
    if message.photo:
        await message.edit_caption(caption=text, reply_markup=reply_markup)
    else:
        await message.edit_text(text, reply_markup=reply_markup)


async def _can_add_device(db: Database, user_id: int) -> bool:
    """Можно ли добавить ещё устройство (лимит не исчерпан)."""
    return await db.devices_count(user_id) < MAX_DEVICES


@router.message(CommandStart())
async def cmd_start(message: Message, db: Database) -> None:
    """Команда /start: регистрируем пользователя и показываем баннер с меню."""
    await db.add_user(message.from_user.id, message.from_user.username, message.from_user.first_name)
    menu = main_menu(can_add_device=await _can_add_device(db, message.from_user.id))
    if BANNER_PATH.exists():
        await message.answer_photo(
            photo=FSInputFile(BANNER_PATH),
            caption=WELCOME_TEXT.format(app=APP_NAME),
            reply_markup=menu,
        )
    else:
        # Если файл баннера потеряли — бот всё равно работает.
        await message.answer(WELCOME_TEXT.format(app=APP_NAME), reply_markup=menu)


@router.callback_query(F.data == "menu")
async def back_to_main_menu(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    """Возврат в главное меню. Заодно сбрасываем незавершённые диалоги
    (например, ввод обращения в поддержку или названия устройства)."""
    await state.clear()
    menu = main_menu(can_add_device=await _can_add_device(db, callback.from_user.id))
    await _show(callback.message, WELCOME_TEXT.format(app=APP_NAME), menu)
    await callback.answer()


@router.callback_query(F.data == "help")
async def show_help(callback: CallbackQuery) -> None:
    await _show(callback.message, HELP_TEXT, back_to_menu())
    await callback.answer()


@router.callback_query(F.data == "tariffs")
async def show_tariffs(callback: CallbackQuery) -> None:
    """Показать список тарифов."""
    lines = ["⚡ <b>Тарифы {app}</b>\n".format(app=APP_NAME)]
    for t in TARIFFS.values():
        lines.append(f"• {t['title']} — <b>{t['price_stars']} ⭐️</b>")
    lines.append("\nНажмите на тариф, чтобы оплатить.")
    await _show(callback.message, "\n".join(lines), tariffs_keyboard())
    await callback.answer()


@router.callback_query(F.data == "my_subscription")
async def my_subscription(callback: CallbackQuery, db: Database) -> None:
    """Запись о подписке: номер, сроки, сумма и подключённые устройства."""
    sub = await db.subscription_details(callback.from_user.id)
    if sub:
        now = datetime.utcnow()
        days_left = (sub["ends_at"] - now).days + 1
        lines = [
            "🛡 <b>Ваша подписка</b>\n",
            "Статус: 🟢 защита активна",
            f"Номер: <code>{sub['special_id']}</code>",
            f"Начало: <b>{sub['started_at']:%d.%m.%Y}</b>",
            f"Действует до: <b>{sub['ends_at']:%d.%m.%Y %H:%M} UTC</b>",
            f"Осталось дней: <b>{days_left}</b>",
        ]
        # Полученная сумма: у пробного периода она нулевая — так и пишем.
        if sub["tariff"] == "trial":
            lines.append("Оплачено: бесплатный пробный период")
        else:
            lines.append(f"Оплачено: <b>{sub['amount_stars']} ⭐️</b>")
        # Подключённые устройства с временем подключения.
        if sub["devices"]:
            lines.append(f"\n📱 Устройства ({len(sub['devices'])} из {MAX_DEVICES}):")
            for i, d in enumerate(sub["devices"], 1):
                connected = (
                    f"{d['connected_at']:%d.%m.%Y %H:%M}" if d["connected_at"] else "—"
                )
                lines.append(f"{i}. {d['name']} — подключено {connected}")
        text = "\n".join(lines)
    else:
        text = (
            "🛡 <b>Ваша подписка</b>\n\n"
            "Статус: ⚪ защита отключена.\n"
            "Оформите подписку, чтобы снова пользоваться {app} без ограничений.".format(app=APP_NAME)
        )
    await _show(callback.message, text, renew_keyboard())
    await callback.answer()


@router.callback_query(F.data == "trial")
async def activate_trial(callback: CallbackQuery, db: Database) -> None:
    """Активация бесплатного пробного периода (один раз на пользователя)."""
    until = await db.activate_trial(callback.from_user.id, TRIAL_DAYS)
    if until is None:
        text = "🎁 Пробный период уже был использован ранее.\nВыберите подходящий тариф:"
        await _show(callback.message, text, tariffs_keyboard())
    else:
        text = (
            "🎁 <b>Пробный период активирован!</b>\n\n"
            f"Защита включена до <b>{until:%d.%m.%Y %H:%M} UTC</b>.\n"
            f"Это {TRIAL_DAYS} дн. полного доступа — успевайте настроить приложение."
        )
        await _show(callback.message, text, back_to_menu())
    await callback.answer()


@router.callback_query(F.data.startswith("buy:"))
async def buy_tariff(callback: CallbackQuery) -> None:
    """Выставить счёт на оплату выбранного тарифа через Telegram Stars."""
    tariff_key = callback.data.split(":", 1)[1]
    tariff = TARIFFS.get(tariff_key)
    if not tariff:
        await callback.answer("Тариф не найден", show_alert=True)
        return

    await callback.message.answer_invoice(
        title=f"Подписка {APP_NAME}: {tariff['title']}",
        description=f"Доступ к {APP_NAME} на {tariff['days']} дней.",
        # В payload зашиваем ключ тарифа — понадобится после оплаты.
        payload=f"tariff:{tariff_key}",
        currency="XTR",  # Telegram Stars; provider_token не нужен
        prices=[LabeledPrice(label=tariff["title"], amount=tariff["price_stars"])],
    )
    await callback.answer()
