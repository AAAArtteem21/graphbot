"""Запуск для локальной разработки (публичный адрес не нужен):
    uv run python -m app.bot.polling
Пока он работает, WEBHOOK_URL в .env задавать не нужно."""
import asyncio
import logging

from app.bot.factory import ALLOWED_UPDATES, dp, get_bot
from app.core.config import settings
from app.services.llm import llm_enabled


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    log = logging.getLogger("graphbot")
    log.info("LLM enabled: %s (model=%r)", llm_enabled(), settings.llm_model)
    bot = get_bot()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot, allowed_updates=ALLOWED_UPDATES)


if __name__ == "__main__":
    asyncio.run(main())