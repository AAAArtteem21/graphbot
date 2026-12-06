from functools import lru_cache

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.bot.billing_handlers import router as billing_router
from app.bot.handlers import router
from app.core.config import settings

ALLOWED_UPDATES = ["message", "callback_query", "pre_checkout_query"]


@lru_cache
def get_bot() -> Bot:
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is empty: add it to .env")
    return Bot(token=settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))


dp = Dispatcher()
dp.include_router(billing_router)
dp.include_router(router)
