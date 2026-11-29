"""Раздел «Мои устройства»: добавление и удаление устройств.

Лимит — MAX_DEVICES устройств на пользователя (по умолчанию 5).
"""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from config import MAX_DEVICES
from database import Database
from handlers_user import _show
from keyboards import back_to_menu, devices_keyboard

router = Router()

# Ограничения на название устройства.
NAME_MIN_LEN = 1
NAME_MAX_LEN = 40


class DeviceForm(StatesGroup):
    """Состояния добавления устройства."""

    waiting_name = State()  # ждём название устройства


def _devices_text(devices: list[dict]) -> str:
    """Текст экрана «Мои устройства»."""
    text = f"📱 <b>Мои устройства</b> — {len(devices)} из {MAX_DEVICES}\n\n"
    if devices:
        for i, d in enumerate(devices, 1):
            text += f"{i}. {d['name']}\n"
        text += "\nНажмите на устройство, чтобы удалить его."
    else:
        text += "Пока ни одного устройства.\nДобавьте первое, чтобы подключить его к VPN."
    return text


async def _render_devices(message: Message, db: Database, user_id: int) -> None:
    """Перерисовать экран «Мои устройства» с актуальным списком."""
    devices = await db.devices(user_id)
    await _show(
        message,
        _devices_text(devices),
        devices_keyboard(devices, can_add=len(devices) < MAX_DEVICES),
    )


@router.callback_query(F.data == "devices")
async def show_devices(callback: CallbackQuery, db: Database) -> None:
    """Открыть раздел «Мои устройства»."""
    await _render_devices(callback.message, db, callback.from_user.id)
    await callback.answer()


@router.callback_query(F.data == "device_limit")
async def device_limit_alert(callback: CallbackQuery) -> None:
    """Лимит исчерпан — кнопка добавления показывает предупреждение."""
    await callback.answer(
        f"Лимит исчерпан: максимум {MAX_DEVICES} устройств. "
        "Удалите лишнее в разделе «Мои устройства».",
        show_alert=True,
    )


@router.callback_query(F.data == "device_add")
async def device_add_start(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    """Начать добавление: просим название устройства."""
    count = await db.devices_count(callback.from_user.id)
    if count >= MAX_DEVICES:
        # На случай гонки: лимит мог исчерпаться с другого устройства пользователя.
        await device_limit_alert(callback)
        return
    await state.set_state(DeviceForm.waiting_name)
    await _show(
        callback.message,
        f"📱 <b>Новое устройство</b> ({count + 1} из {MAX_DEVICES})\n\n"
        "Придумайте название, чтобы отличать устройства друг от друга.\n"
        "Например: <i>iPhone 15, Ноутбук, Планшет дома</i>.\n\n"
        "Для отмены — /cancel.",
        back_to_menu(),
    )
    await callback.answer()


@router.message(DeviceForm.waiting_name)
async def device_add_finish(message: Message, state: FSMContext, db: Database) -> None:
    """Сохранить устройство с введённым названием."""
    name = (message.text or "").strip()

    # Проверки названия: длина и дубликаты.
    if not (NAME_MIN_LEN <= len(name) <= NAME_MAX_LEN):
        await message.answer(
            f"Название должно быть от {NAME_MIN_LEN} до {NAME_MAX_LEN} символов. "
            "Попробуйте ещё раз или /cancel."
        )
        return
    if await db.device_name_exists(message.from_user.id, name):
        await message.answer(
            f"Устройство «{name}» уже есть в списке. Придумайте другое название или /cancel."
        )
        return

    await state.clear()
    if not await db.add_device(message.from_user.id, name, MAX_DEVICES):
        await message.answer(f"⚠️ Лимит исчерпан: максимум {MAX_DEVICES} устройств.")
        return

    await message.answer(f"✅ Устройство <b>«{name}»</b> добавлено.")
    # Показываем обновлённый список отдельным сообщением.
    devices = await db.devices(message.from_user.id)
    await message.answer(
        _devices_text(devices),
        reply_markup=devices_keyboard(devices, can_add=len(devices) < MAX_DEVICES),
    )


@router.callback_query(F.data.startswith("device_del:"))
async def device_remove(callback: CallbackQuery, db: Database) -> None:
    """Удалить устройство и обновить список."""
    device_id = int(callback.data.split(":", 1)[1])
    if await db.remove_device(callback.from_user.id, device_id):
        await callback.answer("Устройство удалено")
    else:
        await callback.answer("Устройство не найдено — возможно, уже удалено")
    await _render_devices(callback.message, db, callback.from_user.id)
