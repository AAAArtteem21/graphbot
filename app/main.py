from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    bot = None
    if settings.bot_token and settings.webhook_url:
        from app.bot.factory import get_bot

        bot = get_bot()
        await bot.set_webhook(
            f"{settings.webhook_url.rstrip('/')}/telegram/webhook",
            secret_token=settings.webhook_secret or None,
            allowed_updates=["message", "callback_query", "pre_checkout_query"],
        )
    yield
    if bot:
        await bot.session.close()


app = FastAPI(title="GraphBot", lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


if settings.bot_token:
    from app.api.webhook import router as webhook_router

    app.include_router(webhook_router)

if settings.debug:
    from app.api.debug import router as debug_router

    app.include_router(debug_router)
