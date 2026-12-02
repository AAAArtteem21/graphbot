import asyncio
import logging

from app.bot.factory import dp, get_bot


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    bot = get_bot()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot, allowed_updates=["message"])


if __name__ == "__main__":
    asyncio.run(main())
