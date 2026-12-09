import logging
from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)
from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.models.product import Payment
from app.services.billing import (
    daily_limit,
    get_or_create_user,
    grant_premium,
    is_premium,
    make_payload,
    parse_payload,
    queries_today,
    utcnow,
)

log = logging.getLogger(__name__)
router = Router()


def _is_admin(user_id: int) -> bool:
    return user_id in settings.admin_ids


def buy_keyboard(renew: bool = False) -> InlineKeyboardMarkup:
    label = "Продлить" if renew else "Купить премиум"
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"{label} · {settings.premium_price_stars} ⭐", callback_data="buy")
    ]])


async def send_premium_invoice(bot, chat_id: int, user_id: int) -> None:
    await bot.send_invoice(
        chat_id=chat_id,
        title="GraphBot Премиум",
        description=(
            f"{settings.premium_days} дней: {settings.premium_daily_queries} запросов в сутки "
            "и экспорт полного графа в Obsidian."
        ),
        payload=make_payload(user_id, settings.premium_days),
        currency="XTR",
        prices=[LabeledPrice(label=f"Премиум на {settings.premium_days} дней", amount=settings.premium_price_stars)],
    )

async def _load_user(user_id :int, username: str | None):
    async with SessionLocal() as session:
        async with session.begin():
            user = await get_or_create_user(session, user_id, username)
            used = await queries_today(session, user_id)
        return user, used


def _status_line(user, used: int) -> str:
    now = utcnow()
    limit = daily_limit(user, now)
    if is_premium(user, now):
        return f"Ваш тариф: премиум до {user.premium_until:%d.%m.%Y}. Сегодня использовано {used} из {limit} запросов."
    return f"Ваш тариф: бесплатный. Сегодня использовано {used} из {limit} запросов."


@router.message(Command("plans"))
async def on_plans(message: Message) -> None:
    user, used = await _load_user(message.from_user.id, message.from_user.username)
    text = (
        "<b>Тарифы</b>\n\n"
        f"Бесплатно: {settings.free_daily_queries} запросов в сутки, мини-ответ со связями и источниками.\n"
        f"Премиум ({settings.premium_price_stars} ⭐ на {settings.premium_days} дней): "
        f"{settings.premium_daily_queries} запросов в сутки и экспорт полного графа в Obsidian.\n\n"
        "Лимит обновляется в 00:00 UTC.\n"
        f"{_status_line(user, used)}"
    )
    await message.answer(text, reply_markup=buy_keyboard(renew=is_premium(user)))


@router.message(Command("status"))
async def on_status(message: Message) -> None:
    user, used = await _load_user(message.from_user.id, message.from_user.username)
    await message.answer(f"{_status_line(user, used)}\nВаш ID: <code>{user.id}</code>")


@router.message(Command("paysupport"))
async def on_paysupport(message: Message) -> None:
    contact = settings.support_contact or "владельцу бота"
    await message.answer(
        f"Если оплата прошла, а премиум не включился, или нужен возврат Stars, напишите {contact}. "
        "Укажите время платежа и свой @username."
    )


@router.message(Command("payments"))
async def on_admin_payments(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        await message.answer("Команда доступна только администраторам.")
        return

    try:
        async with SessionLocal() as session:
            payments = (
                await session.scalars(
                    select(Payment).order_by(Payment.created_at.desc()).limit(10)
                )
            ).all()
    except Exception:
        log.exception("failed to load payments for admin=%s", message.from_user.id)
        await message.answer("Не удалось загрузить платежи.")
        return

    if not payments:
        await message.answer("Платежей пока нет.")
        return

    lines = ["<b>Последние платежи</b>"]
    for payment in payments:
        status = "возвращён" if payment.refunded_at else "оплачен"
        lines.append(
            f"{payment.stars} ⭐ · пользователь <code>{payment.user_id}</code> · {status}\n"
            f"charge ID: <code>{escape(payment.charge_id)}</code>"
        )
    await message.answer("\n\n".join(lines))


@router.message(Command("refund"))
async def on_admin_refund(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        await message.answer("Команда доступна только администраторам.")
        return

    args = (message.text or "").split()
    if len(args) != 2:
        await message.answer("Использование: <code>/refund &lt;charge_id&gt;</code>")
        return
    charge_id = args[1]

    try:
        async with SessionLocal() as session, session.begin():
            payment = await session.scalar(
                select(Payment)
                .where(Payment.charge_id == charge_id)
                .with_for_update()
            )
            if payment is None:
                result = "Платёж с таким charge ID не найден."
            elif payment.refunded_at is not None:
                result = "Этот платёж уже возвращён."
            else:
                refunded = await message.bot.refund_star_payment(
                    user_id=payment.user_id,
                    telegram_payment_charge_id=payment.charge_id,
                )
                if not refunded:
                    raise RuntimeError("Telegram did not confirm the Stars refund")
                payment.refunded_at = utcnow()
                result = (
                    f"Возврат {payment.stars} ⭐ пользователю "
                    f"<code>{payment.user_id}</code> выполнен."
                )
    except Exception:
        log.exception("Stars refund failed: charge=%s admin=%s", charge_id, message.from_user.id)
        await message.answer("Не удалось выполнить возврат. Проверьте платежи и попробуйте позже.")
        return

    await message.answer(result)


@router.callback_query(F.data == "buy")
async def on_buy(cb: CallbackQuery) -> None:
    await cb.answer()
    await send_premium_invoice(cb.bot, cb.from_user.id, cb.from_user.id)


@router.pre_checkout_query()
async def on_pre_checkout(q: PreCheckoutQuery) -> None:
    """Отвечаем быстро и без базы: у Telegram на ответ 10 секунд."""
    parsed = parse_payload(q.invoice_payload)
    ok = (
        q.currency == "XTR"
        and parsed is not None
        and parsed[0] == q.from_user.id
        and parsed[1] == settings.premium_days
        and q.total_amount == settings.premium_price_stars
    )
    if ok:
        await q.answer(ok=True)
    else:
        await q.answer(ok=False, error_message="Предложение устарело. Откройте /plans и попробуйте снова.")

@router.message(F.successful_payment)
async def on_paid(message: Message) -> None:
    sp = message.successful_payment
    user_id = message.from_user.id
    parsed = parse_payload(sp.invoice_payload)
    if sp.currency != "XTR" or parsed is None or parsed[0] != user_id:
        log.error("unexpected payment: charge=%s payload=%r", sp.telegram_payment_charge_id, sp.invoice_payload)
        await message.answer("Платёж получен, но я не смог его сопоставить. Напишите в поддержку: /paysupport")
        return

    try:
        async with SessionLocal() as session:
            async with session.begin():
                await get_or_create_user(session, user_id, message.from_user.username)
                until = await grant_premium(
                    session, user_id, parsed[1], sp.total_amount,
                    sp.telegram_payment_charge_id, sp.invoice_payload,
                )
    except Exception:
        log.exception("grant_premium failed: charge=%s user=%s", sp.telegram_payment_charge_id, user_id)
        await message.answer("Платёж получен, но доступ включить не удалось. Напишите в поддержку: /paysupport")
        return

    if until is None:
        return
    await message.answer(
        f"Спасибо! Премиум активен до {until:%d.%m.%Y}. "
        "Чтобы скачать граф, нажмите кнопку «Скачать полный граф» под ответом ещё раз."
    )
