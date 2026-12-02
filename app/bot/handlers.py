import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import LinkPreviewOptions, Message

from app.bot.formatting import format_mini_answer
from app.core.config import settings
from app.core.db import SessionLocal
from app.services.graph import expand
from app.services.search import search_nodes

log = logging.getLogger(__name__)
router = Router()

MAX_QUERY_LEN = 200
START_TEXT = (
    "Привет! Отправьте запрос обычным текстом, например: <code>transformer attention</code>.\n"
    "Я найду связанные факты в базе и покажу самые важные связи с источниками."
)
HELP_TEXT = (
    "Просто напишите, что вас интересует. Я ищу по названиям в базе и показываю связи вокруг найденного.\n"
    "Пока база демо-научная (OpenAlex), поэтому запросы лучше писать по-английски."
)
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)

@router.message(CommandStart())
async def on_start(message: Message) -> None:
    await message.answer(START_TEXT)


@router.message(Command("help"))
async def on_help(message: Message) -> None:
    await message.answer(HELP_TEXT)

@router.message(F.text & ~F.text.startswish("/"))
async def on_query(message: Message) -> str:
    query = message.text.strip()
    if len(query) < 2:
        await message.answer("Запрос слишком короткий")
        return
    if len(query) > MAX_QUERY_LEN:
        await message.answer(f"Запрос слишком длинный (максимум {MAX_QUERY_LEN} символов)")

    await message.bot.send_chat_action(message.chat.id, "typing")
    try:
        async with SessionLocal() as session:
            hits = await search_nodes(session, query, domain=settings.default_domain, limit=5)
            graph = await expand(session, [h.node.id for h in hits[:3]], depth=1, max_nodes=100)
        text = format_mini_answer(hits, graph)
    except Exception:
        log.exception("query failed: %r", query)
        text = "Что-то пошло не так, попробуйте еще раз чуть позже."
    await message.answer(text, link_preview_options=NO_PREVIEW)
