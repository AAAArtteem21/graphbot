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

from app.bot.billing_handlers import buy_keyboard, send_premium_invoice
from app.bot.formatting import format_mini_answer
from app.core.config import settings
from app.core.db import SessionLocal
from app.services.billing import (
    daily_limit,
    get_or_create_user,
    is_premium,
    queries_today,
    record_export,
    record_query,
    set_user_domain,
)
from app.services.domains import enabled_domains, user_domain
from app.services.export import build_vault, merge_duplicates
from app.services.graph import expand
from app.services.i18n import detect_lang
from app.services.labels import about, domain_title, example_query
from app.services.llm import llm_enabled
from app.services.pipeline import run_query
from app.services.summarizer import summarize_nodes

log = logging.getLogger(__name__)
router = Router()

MAX_QUERY_LEN = 200
MAX_REMEMBERED = 1000
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


@dataclass
class ExportRequest:
    query: str
    start_ids: list[uuid.UUID]
    relation_types: list[str] | None
    domain: str


_EXPORTS: "OrderedDict[str, ExportRequest]" = OrderedDict()


def _remember(req: ExportRequest) -> str:
    token = uuid.uuid4().hex[:12]
    _EXPORTS[token] = req
    while len(_EXPORTS) > MAX_REMEMBERED:
        _EXPORTS.popitem(last=False)
    return token


async def _load_user(tg):
    async with SessionLocal() as session:
        async with session.begin():
            return await get_or_create_user(session, tg.id, tg.username)


async def _domain_of(tg) -> str:
    try:
        return user_domain((await _load_user(tg)).domain)
    except Exception:
        log.exception("failed to load user domain")
        return settings.default_domain


def _start_text(domain: str) -> str:
    example = example_query(domain)
    hint = f", например: <code>{example}</code>" if example else ""
    return (
        f"Привет! Отправьте запрос обычным текстом{hint}.\n"
        "Я найду связанные факты в базе и покажу самые важные связи с источниками.\n"
        f"Сейчас выбрана тема: <b>{domain_title(domain)}</b>. Сменить: /domain\n"
        "Тарифы и лимиты: /plans"
    )


def _help_text(domain: str) -> str:
    lang = (
        "Запросы можно писать на русском или английском."
        if llm_enabled()
        else "Пока запросы лучше писать по-английски."
    )
    return (
        "Просто напишите, что вас интересует. Я ищу по названиям в базе и показываю связи вокруг найденного.\n"
        f"{lang} {about(domain, 'ru')}\n"
        "Тема: /domain, тарифы и лимиты: /plans, ваш статус: /status"
    )


def _domain_keyboard(current: str) -> InlineKeyboardMarkup:
    rows = []
    for d in enabled_domains():
        mark = "✓ " if d == current else ""
        rows.append([InlineKeyboardButton(text=f"{mark}{domain_title(d)}", callback_data=f"domain:{d}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(CommandStart())
async def on_start(message: Message) -> None:
    await message.answer(_start_text(await _domain_of(message.from_user)))


@router.message(Command("help"))
async def on_help(message: Message) -> None:
    await message.answer(_help_text(await _domain_of(message.from_user)))


@router.message(Command("domain"))
async def on_domain(message: Message) -> None:
    current = await _domain_of(message.from_user)
    lines = ["<b>Выберите тему</b>", ""]
    lines += [f"• <b>{domain_title(d)}</b>: {about(d, 'ru')}" for d in enabled_domains()]
    await message.answer("\n".join(lines), reply_markup=_domain_keyboard(current))


@router.callback_query(F.data.startswith("domain:"))
async def on_domain_chosen(cb: CallbackQuery) -> None:
    chosen = cb.data.split(":", 1)[1]
    if chosen not in enabled_domains():
        await cb.answer("Такой темы нет.", show_alert=True)
        return
    tg = cb.from_user
    try:
        async with SessionLocal() as session:
            async with session.begin():
                await get_or_create_user(session, tg.id, tg.username)
                await set_user_domain(session, tg.id, chosen)
    except Exception:
        log.exception("set domain failed")
        await cb.answer("Что-то пошло не так, попробуйте позже.", show_alert=True)
        return

    await cb.answer(f"Тема: {domain_title(chosen)}")
    try:
        await cb.message.edit_reply_markup(reply_markup=_domain_keyboard(chosen))
    except Exception:
        pass
    example = example_query(chosen)
    hint = f" Например: <code>{example}</code>" if example else ""
    await cb.bot.send_message(tg.id, f"Выбрана тема <b>{domain_title(chosen)}</b>.{hint}")


@router.message(F.text & ~F.text.startswith("/"))
async def on_query(message: Message) -> None:
    query = message.text.strip()
    if len(query) < 2:
        await message.answer("Запрос слишком короткий.")
        return
    if len(query) > MAX_QUERY_LEN:
        await message.answer(f"Запрос слишком длинный (максимум {MAX_QUERY_LEN} символов).")
        return

    tg = message.from_user
    try:
        async with SessionLocal() as session:
            async with session.begin():
                user = await get_or_create_user(session, tg.id, tg.username)
                used = await queries_today(session, tg.id)
                limit = daily_limit(user)
                premium = is_premium(user)
                domain = user_domain(user.domain)
    except Exception:
        log.exception("quota check failed")
        await message.answer("Что-то пошло не так, попробуйте ещё раз чуть позже.")
        return

    if used >= limit:
        if premium:
            await message.answer(f"Дневной лимит исчерпан ({limit} запросов). Он обновится в 00:00 UTC.")
        else:
            await message.answer(
                f"Бесплатный лимит на сегодня исчерпан ({limit} запросов), он обновится в 00:00 UTC.\n"
                f"С премиумом: {settings.premium_daily_queries} запросов в сутки и экспорт полного графа.",
                reply_markup=buy_keyboard(),
            )
        return

    await message.bot.send_chat_action(message.chat.id, "typing")
    keyboard = None
    try:
        async with SessionLocal() as session:
            result = await run_query(session, query, domain)
        async with SessionLocal() as session:
            async with session.begin():
                await record_query(session, tg.id, found=bool(result.hits))
        searched_for = result.parsed.search_terms if result.used_llm else None
        text = format_mini_answer(result.hits, result.graph, searched_for)
        if not result.hits:
            text += f"\n\nСейчас выбрана тема: {domain_title(domain)}. Сменить: /domain"
        if result.hits and result.graph.nodes:
            relation_types = (result.parsed.relation_types or None) if result.used_llm else None
            token = _remember(ExportRequest(query, [h.node.id for h in result.hits[:3]], relation_types, domain))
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

    tg = cb.from_user
    try:
        async with SessionLocal() as session:
            async with session.begin():
                user = await get_or_create_user(session, tg.id, tg.username)
                premium = is_premium(user)
    except Exception:
        log.exception("premium check failed")
        await cb.answer("Что-то пошло не так, попробуйте позже.", show_alert=True)
        return

    if not premium:
        await cb.answer()
        await cb.bot.send_message(
            tg.id,
            "Полный граф в Obsidian доступен по премиум-подписке. "
            "После оплаты нажмите кнопку «Скачать полный граф» ещё раз.",
        )
        await send_premium_invoice(cb.bot, tg.id, tg.id)
        return

    await cb.answer("Собираю архив…")
    await cb.bot.send_chat_action(tg.id, "upload_document")
    lang = detect_lang(req.query)
    try:
        async with SessionLocal() as session:
            graph = await expand(
                session, req.start_ids, depth=2, relation_types=req.relation_types,
                max_nodes=300, max_edges=3000,
            )
        graph = merge_duplicates(graph)
        summaries = await summarize_nodes(graph.nodes, req.domain, lang)
        data = await asyncio.to_thread(build_vault, graph, req.query, lang=lang, summaries=summaries)
        async with SessionLocal() as session:
            async with session.begin():
                await record_export(session, tg.id, len(graph.nodes), len(graph.edges))
    except Exception:
        log.exception("export failed: %r", req.query)
        await cb.bot.send_message(tg.id, "Не удалось собрать архив, попробуйте ещё раз чуть позже.")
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
    await cb.bot.send_document(tg.id, BufferedInputFile(data, filename="graphbot_vault.zip"), caption=caption)
