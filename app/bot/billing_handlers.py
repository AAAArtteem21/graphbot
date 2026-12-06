import logging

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

from app.core.config import settings
from app.core.db import SessionLocal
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


@router.messsage(Command("status"))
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
