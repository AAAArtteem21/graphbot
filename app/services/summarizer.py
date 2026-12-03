"""Короткие пересказы для заметок. LLM только сжимает уже найденный в базе текст
(аннотацию из OpenAlex) и не добавляет фактов; в заметке пересказ помечен как автоматический."""
import json
import logging
import re
import uuid

from app.services.llm import complete_json, llm_enabled
from app.services.plugins import domain_module
from app.services.schemas import NodeOut

log = logging.getLogger(__name__)

TOP_N = 15
MAX_SOURCE_CHARS = 1200
MAX_SUMMARY_CHARS = 400
TIMEOUT = 30.0
LANG_NAMES = {"ru": "Russian", "en": "English"}


def parse_summaries(raw: str, valid_keys: set[str]) -> dict[str, str]:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    items = data.get("summaries") if isinstance(data, dict) else None
    if not isinstance(items, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in items.items():
        if key in valid_keys and isinstance(value, str):
            value = " ".join(value.split())
            if value:
                out[key] = value if len(value) <= MAX_SUMMARY_CHARS else value[: MAX_SUMMARY_CHARS - 1].rstrip() + "…"
    return out


async def summarize_nodes(nodes: list[NodeOut], domain: str, lang: str) -> dict[uuid.UUID, str]:
    """nodes должны идти от самых важных к менее важным. При любой проблеме возвращает {}."""
    if not llm_enabled():
        return {}
    source_text = getattr(domain_module(domain, "export"), "source_text", None)
    system = getattr(domain_module(domain, "prompts"), "SUMMARY_SYSTEM", None)
    if not source_text or not system:
        return {}

    picked: list[tuple[NodeOut, str]] = []
    for n in nodes:
        text = source_text(n)
        if text:
            picked.append((n, " ".join(text.split())[:MAX_SOURCE_CHARS]))
        if len(picked) >= TOP_N:
            break
    if not picked:
        return {}

    payload = {str(i): {"title": n.name, "abstract": text} for i, (n, text) in enumerate(picked, 1)}
    system = system.replace("{language}", LANG_NAMES.get(lang, "English"))
    try:
        raw = await complete_json(system, json.dumps(payload, ensure_ascii=False), timeout=TIMEOUT)
    except Exception as e:
        log.warning("LLM summarize failed: %s", e)
        return {}

    parsed = parse_summaries(raw, set(payload))
    return {picked[int(k) - 1][0].id: v for k, v in parsed.items()}
