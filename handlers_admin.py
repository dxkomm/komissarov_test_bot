"""Админ-панель: статистика и рассылка.

Доступ только для пользователей из ADMIN_IDS в config.py.
"""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from config import ADMIN_IDS
from database import Database
from keyboards import back_to_menu

router = Router()

# Пропускаем только администраторов; остальным — вежливый отказ.
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))


class Broadcast(StatesGroup):
    """Состояния рассылки: ждём текст сообщения."""

    waiting_text = State()


@router.message(Command("admin"))
async def admin_panel(message: Message, db: Database) -> None:
    """Команда /admin — статистика по пользователям и платежам."""
    s = await db.stats()
    await message.answer(
        "🛠 <b>Админ-панель</b>\n\n"
        f"Всего пользователей: <b>{s['total_users']}</b>\n"
        f"Активных подписок: <b>{s['active_subscriptions']}</b>\n"
        f"Платежей: <b>{s['payments_count']}</b>\n"
        f"Выручка: <b>{s['revenue_stars']} ⭐️</b>\n"
        f"Открытых обращений: <b>{s['open_tickets']}</b>\n\n"
        "Команды:\n"
        "/broadcast — рассылка всем пользователям",
        reply_markup=back_to_menu(),
    )


@router.message(Command("broadcast"))
async def broadcast_start(message: Message, state: FSMContext) -> None:
    """Начать рассылку: просим текст сообщения."""
    await state.set_state(Broadcast.waiting_text)
    await message.answer(
        "✉️ Отправьте текст рассылки.\n"
        "Поддерживается HTML-разметка. Для отмены — /cancel."
    )


@router.message(Command("cancel"))
async def broadcast_cancel(message: Message, state: FSMContext) -> None:
    """Отмена рассылки."""
    await state.clear()
    await message.answer("Рассылка отменена.")


@router.message(Broadcast.waiting_text)
async def broadcast_send(message: Message, state: FSMContext, db: Database) -> None:
    """Разослать сообщение всем пользователям."""
    await state.clear()
    user_ids = await db.all_user_ids()
    sent, failed = 0, 0
    for uid in user_ids:
        try:
            await message.bot.send_message(uid, message.text)
            sent += 1
        except Exception:
            # Пользователь заблокировал бота или недоступен — пропускаем.
            failed += 1
    await message.answer(f"✉️ Рассылка завершена: доставлено {sent}, не доставлено {failed}.")
