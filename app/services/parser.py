"""LLM -> структурированный фильтр поиска. LLM не выдумывает факты: её ответ
используется только как поисковые термины и фильтр, и всё валидируется."""
import importlib
import json
import logging
import re
from functools import lru_cache

import httpx
from pydantic import BaseModel, Field

from app.services.llm import LLMUnavailable, complete_json, llm_enabled

log = logging.getLogger(__name__)

MAX_TERMS = 4
MAX_TERM_LEN = 100
CACHE_SIZE = 500
_cache: dict[tuple[str, str], "ParsedQuery"] = {}


class ParsedQuery(BaseModel):
    search_terms: list[str] = Field(min_length=1)
    relation_types: list[str] = Field(default_factory=list)
    depth: int = 1


def parse_llm_json(raw: str, allowed_relations: set[str]) -> "ParsedQuery | None":
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None

    raw_terms = data.get("search_terms")
    terms = [
        t.strip()[:MAX_TERM_LEN]
        for t in (raw_terms if isinstance(raw_terms, list) else [])
        if isinstance(t, str) and t.strip()
    ][:MAX_TERMS]
    if not terms:
        return None

    raw_rels = data.get("relation_types")
    rels = [r for r in (raw_rels if isinstance(raw_rels, list) else []) if r in allowed_relations]

    depth = data.get("depth")
    depth = depth if isinstance(depth, int) and 1 <= depth <= 3 else 1
    return ParsedQuery(search_terms=terms, relation_types=rels, depth=depth)


@lru_cache
def _domain_prompts(domain: str):
    if not domain.isidentifier():
        return None
    module_name = f"app.domains.{domain}.prompts"
    try:
        return importlib.import_module(module_name)
    except ModuleNotFoundError as e:
        if e.name and module_name.startswith(e.name):
            return None
        raise


async def parse_query(text: str, domain: str) -> ParsedQuery | None:
    """None означает: LLM недоступна или ответила мусором, нужен запасной вариант."""
    if not llm_enabled():
        return None
    prompts = _domain_prompts(domain)
    if prompts is None:
        return None

    key = (domain, " ".join(text.lower().split()))
    if key in _cache:
        return _cache[key]

    try:
        raw = await complete_json(prompts.PARSE_SYSTEM, text)
    except (LLMUnavailable, httpx.HTTPError, json.JSONDecodeError) as e:
        log.warning("LLM call failed (%s): %s", type(e).__name__, e)
        return None

    parsed = parse_llm_json(raw, set(prompts.RELATION_TYPES))
    if parsed is None:
        log.warning("LLM returned unusable output: %r", raw[:200])
        return None

    if len(_cache) >= CACHE_SIZE:
        _cache.clear()
    _cache[key] = parsed
    return parsed
