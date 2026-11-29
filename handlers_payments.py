"""Обработка платежей Telegram Stars."""

from aiogram import F, Router
from aiogram.types import Message, PreCheckoutQuery

from config import APP_NAME, TARIFFS
from database import Database
from keyboards import back_to_menu

router = Router()


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery) -> None:
    """Предварительная проверка платежа.

    Telegram ждёт ответ в течение 10 секунд — здесь можно проверить
    наличие товара, лимиты и т.п. У нас цифровая подписка, поэтому
    просто подтверждаем.
    """
    tariff_key = query.invoice_payload.removeprefix("tariff:")
    if tariff_key in TARIFFS:
        await query.answer(ok=True)
    else:
        await query.answer(ok=False, error_message="Неизвестный тариф. Попробуйте ещё раз.")


@router.message(F.successful_payment)
async def successful_payment(message: Message, db: Database) -> None:
    """Платёж прошёл — активируем/продлеваем подписку."""
    payment = message.successful_payment
    tariff_key = payment.invoice_payload.removeprefix("tariff:")
    tariff = TARIFFS.get(tariff_key)
    if not tariff:
        await message.answer("⚠️ Платёж получен, но тариф не опознан. Обратитесь в поддержку.")
        return

    # Создаём запись о подписке и сохраняем платёж в историю.
    until, special_id = await db.extend_subscription(
        message.from_user.id,
        tariff["days"],
        tariff=tariff_key,
        amount_stars=payment.total_amount,
    )
    await db.add_payment(
        user_id=message.from_user.id,
        tariff=tariff_key,
        amount_stars=payment.total_amount,
        charge_id=payment.telegram_payment_charge_id,
    )

    await message.answer(
        f"✅ Оплата прошла!\n\n"
        f"Тариф: <b>{tariff['title']}</b>\n"
        f"Номер подписки: <code>{special_id}</code>\n"
        f"Получено: <b>{payment.total_amount} ⭐️</b>\n"
        f"🛡 Защита {APP_NAME} активна до <b>{until:%d.%m.%Y %H:%M} UTC</b>.\n\n"
        f"Спасибо, что с нами!",
        reply_markup=back_to_menu(),
    )
