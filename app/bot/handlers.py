import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import LinkPreviewOptions, Message

from app.bot.formatting import format_mini_answer
from app.core.config import settings
from app.core.db import SessionLocal
from app.services.llm import llm_enabled
from app.services.pipeline import run_query

log = logging.getLogger(__name__)
router = Router()

MAX_QUERY_LEN = 200
START_TEXT = (
    "Привет! Отправьте запрос обычным текстом, например: <code>transformer attention</code>.\n"
    "Я найду связанные факты в базе и покажу самые важные связи с источниками."
)
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def _help_text() -> str:
    lang = (
        "Запросы можно писать на русском или английском."
        if llm_enabled()
        else "Пока запросы лучше писать по-английски."
    )
    return (
        "Просто напишите, что вас интересует. Я ищу по названиям в базе и показываю связи вокруг найденного.\n"
        f"{lang} База демо-научная (OpenAlex)."
    )


@router.message(CommandStart())
async def on_start(message: Message) -> None:
    await message.answer(START_TEXT)


@router.message(Command("help"))
async def on_help(message: Message) -> None:
    await message.answer(_help_text())


@router.message(F.text & ~F.text.startswith("/"))
async def on_query(message: Message) -> None:
    query = message.text.strip()
    if len(query) < 2:
        await message.answer("Запрос слишком короткий.")
        return
    if len(query) > MAX_QUERY_LEN:
        await message.answer(f"Запрос слишком длинный (максимум {MAX_QUERY_LEN} символов).")
        return

    await message.bot.send_chat_action(message.chat.id, "typing")
    try:
        async with SessionLocal() as session:
            result = await run_query(session, query, settings.default_domain)
        searched_for = result.parsed.search_terms if result.used_llm else None
        text = format_mini_answer(result.hits, result.graph, searched_for)
    except Exception:
        log.exception("query failed: %r", query)
        text = "Что-то пошло не так, попробуйте ещё раз чуть позже."
    await message.answer(text, link_preview_options=NO_PREVIEW)
