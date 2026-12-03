import asyncio
import logging
import uuid
from collections import OrderedDict
from dataclasses import dataclass

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
)

from app.bot.formatting import format_mini_answer
from app.core.config import settings
from app.core.db import SessionLocal
from app.services.export import build_vault, merge_duplicates
from app.services.graph import expand
from app.services.i18n import detect_lang
from app.services.llm import llm_enabled
from app.services.pipeline import run_query
from app.services.summarizer import summarize_nodes

log = logging.getLogger(__name__)
router = Router()

MAX_QUERY_LEN = 200
MAX_REMEMBERED = 1000
START_TEXT = (
    "Привет! Отправьте запрос обычным текстом, например: <code>transformer attention</code>.\n"
    "Я найду связанные факты в базе и покажу самые важные связи с источниками."
)
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


@dataclass
class ExportRequest:
    query: str
    start_ids: list[uuid.UUID]
    relation_types: list[str] | None

_EXPORTS: "OrderedDict[str, ExportRequest]" = OrderedDict()


def _remember(req: ExportRequest) -> str:
    token = uuid.uuid4().hex[:12]
    _EXPORTS[token] = req
    while len(_EXPORTS) > MAX_REMEMBERED:
        _EXPORTS.popitem(last=False)
    return token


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
    keyboard = None
    try:
        async with SessionLocal() as session:
            result = await run_query(session, query, settings.default_domain)
        searched_for = result.parsed.search_terms if result.used_llm else None
        text = format_mini_answer(result.hits, result.graph, searched_for)
        if result.hits and result.graph.nodes:
            relation_types = (result.parsed.relation_types or None) if result.used_llm else None
            token = _remember(ExportRequest(query, [h.node.id for h in result.hits[:3]], relation_types))
            keyboard = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="Скачать полный граф (Obsidian)", callback_data=f"export:{token}")
            ]])
    except Exception:
        log.exception("query failed: %r", query)
        text = "Что-то пошло не так, попробуйте ещё раз чуть позже."
    await message.answer(text, link_preview_options=NO_PREVIEW, reply_markup=keyboard)


@router.callback_query(F.data.startswith("export:"))
async def on_export(cb: CallbackQuery) -> None:
    req = _EXPORTS.get(cb.data.split(":", 1)[1])
    if req is None:
        await cb.answer("Запрос устарел, отправьте его заново.", show_alert=True)
        return

    await cb.answer("Собираю архив…")
    await cb.bot.send_chat_action(cb.message.chat.id, "upload_document")
    lang = detect_lang(req.query)
    try:
        async with SessionLocal() as session:
            graph = await expand(
                session, req.start_ids, depth=2, relation_types=req.relation_types,
                max_nodes=100, max_edges=500,
            )
        graph = merge_duplicates(graph)
        summaries = await summarize_nodes(graph.nodes, settings.default_domain, lang)
        data = await asyncio.to_thread(build_vault, graph, req.query, lang=lang, summaries=summaries)
    except Exception:
        log.exception("export failed: %r", req.query)
        await cb.message.answer("Не удалось собрать архив, попробуйте ещё раз чуть позже.")
        return

    if lang == "ru":
        caption = (
            f"Граф: {len(graph.nodes)} узлов, {len(graph.edges)} связей, "
            f"кратких пересказов: {len(summaries)}. "
            "Распакуйте архив в папку и откройте её как vault в Obsidian."
        )
    else:
        caption = (
            f"Graph: {len(graph.nodes)} nodes, {len(graph.edges)} links, "
            f"summaries: {len(summaries)}. Unzip the archive and open the folder as an Obsidian vault."
        )
    await cb.message.answer_document(BufferedInputFile(data, filename="graphbot_vault.zip"), caption=caption)
