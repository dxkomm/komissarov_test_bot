"""Техническая поддержка.

Пользователь описывает проблему → обращение сохраняется в базу и
пересылается всем администраторам с кнопкой «Ответить» → ответ админа
возвращается пользователю от имени бота.
"""

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from config import ADMIN_IDS, APP_NAME
from database import Database
from keyboards import back_to_menu

logger = logging.getLogger(__name__)
router = Router()

# Хендлеры ответа на обращения — только для администраторов.
ADMIN_FILTER = F.from_user.id.in_(ADMIN_IDS)


class SupportForm(StatesGroup):
    """Состояния диалога поддержки."""

    waiting_message = State()  # пользователь пишет обращение
    waiting_reply = State()    # администратор пишет ответ


def _reply_keyboard(ticket_id: int, user_id: int) -> InlineKeyboardMarkup:
    """Кнопка «Ответить» под обращением у администратора."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✉️ Ответить",
                    callback_data=f"sup_reply:{ticket_id}:{user_id}",
                )
            ]
        ]
    )


# ---------- Сторона пользователя ----------

@router.callback_query(F.data == "support")
async def support_start(callback: CallbackQuery, state: FSMContext) -> None:
    """Кнопка «Поддержка»: просим описать проблему."""
    await state.set_state(SupportForm.waiting_message)
    text = (
        "🆘 <b>Техническая поддержка</b>\n\n"
        "Опишите проблему одним сообщением — можно приложить скриншот.\n"
        "Мы ответим прямо здесь, в боте.\n\n"
        "Для отмены — /cancel."
    )
    if callback.message.photo:
        await callback.message.edit_caption(caption=text, reply_markup=back_to_menu())
    else:
        await callback.message.edit_text(text, reply_markup=back_to_menu())
    await callback.answer()


@router.message(Command("cancel"))
async def support_cancel(message: Message, state: FSMContext) -> None:
    """Отмена ввода обращения или ответа."""
    await state.clear()
    await message.answer("Действие отменено.")


@router.message(SupportForm.waiting_message)
async def support_receive(message: Message, state: FSMContext, db: Database) -> None:
    """Принять обращение, сохранить и разослать администраторам."""
    await state.clear()

    # Текст обращения для базы; для вложений — пометка о типе.
    content = message.text or message.caption or f"[вложение: {message.content_type}]"
    ticket_id = await db.add_ticket(message.from_user.id, content)

    # Карточка обращения для администраторов.
    user = message.from_user
    header = (
        f"🆘 <b>Обращение #{ticket_id}</b>\n\n"
        f"От: {user.full_name} (@{user.username or '—'}, id <code>{user.id}</code>)\n"
    )
    if message.text or message.caption:
        header += f"Текст: {content}"
    else:
        header += "Сообщение ниже 👇"

    delivered = 0
    for admin_id in ADMIN_IDS:
        try:
            if not (message.text or message.caption):
                # Вложение — пересылаем как есть, чтобы админ увидел скриншот.
                await message.copy_to(admin_id)
            await message.bot.send_message(
                admin_id, header, reply_markup=_reply_keyboard(ticket_id, user.id)
            )
            delivered += 1
        except Exception as e:
            logger.warning("Не удалось отправить обращение админу %s: %s", admin_id, e)

    if delivered:
        await message.answer(
            f"✅ Обращение <b>#{ticket_id}</b> отправлено в поддержку.\n"
            "Как только ответим — сообщение придёт в этот чат.",
            reply_markup=back_to_menu(),
        )
    else:
        # Админы ещё ни разу не запускали бота — Telegram не даёт им писать.
        await message.answer(
            "⚠️ Сейчас не получается доставить обращение в поддержку. "
            "Попробуйте позже.",
            reply_markup=back_to_menu(),
        )


# ---------- Сторона администратора ----------

@router.callback_query(F.data.startswith("sup_reply:"), ADMIN_FILTER)
async def support_reply_start(callback: CallbackQuery, state: FSMContext) -> None:
    """Админ нажал «Ответить»: запоминаем обращение и ждём текст ответа."""
    _, ticket_id, user_id = callback.data.split(":")
    await state.set_state(SupportForm.waiting_reply)
    await state.update_data(ticket_id=int(ticket_id), user_id=int(user_id))
    await callback.message.answer(
        f"✉️ Ответ на обращение <b>#{ticket_id}</b>.\n"
        "Напишите текст — пользователь получит его от имени бота.\n"
        "Для отмены — /cancel."
    )
    await callback.answer()


@router.message(SupportForm.waiting_reply, ADMIN_FILTER)
async def support_reply_send(message: Message, state: FSMContext, db: Database) -> None:
    """Доставить ответ поддержки пользователю."""
    data = await state.get_data()
    await state.clear()
    ticket_id, user_id = data["ticket_id"], data["user_id"]

    try:
        await message.bot.send_message(
            user_id,
            f"🛠 <b>Ответ поддержки {APP_NAME}</b> (обращение #{ticket_id})\n\n"
            f"{message.text}",
            reply_markup=back_to_menu(),
        )
        await db.mark_ticket_answered(ticket_id)
        await message.answer(f"✅ Ответ на обращение #{ticket_id} доставлен.")
    except Exception as e:
        logger.warning("Не удалось доставить ответ пользователю %s: %s", user_id, e)
        await message.answer(
            "⚠️ Не удалось доставить ответ — возможно, пользователь заблокировал бота."
        )
