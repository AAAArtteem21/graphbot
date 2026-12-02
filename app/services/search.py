"""Поиск стартовых узлов: сначала полнотекстовый, потом pg_trgm для опечаток.

Стратегия (останавливается на первом шаге, который что-то нашёл):
  1. FTS, все слова обязательны (с префиксом: "transformer" найдёт "transformers")
  2. FTS, достаточно любого слова (если в запросе больше одного слова)
  3. trigram word_similarity (опечатки, неточные названия)
"""
import re

from sqlalchemy import func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.graph import Entity
from app.services.schemas import MatchKind, NodeOut, SearchHit

STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "to", "and", "or", "for", "with", "is", "are",
    "was", "were", "how", "what", "why", "did", "do", "does", "who", "when", "where",
    "и", "в", "на", "с", "по", "как", "что", "почему", "где", "когда", "кто", "о", "об",
    "для", "из", "от", "к", "у", "или",
}
MAX_TOKENS = 8
TRIGRAM_THRESHOLD = 0.4


def tokenize(query: str) -> list[str]:
    tokens = [t for t in re.findall(r"\w+", query.lower()) if t not in STOPWORDS]
    if not tokens:
        tokens = re.findall(r"\w+", query.lower())
    return list(dict.fromkeys(tokens))[:MAX_TOKENS]


def _filters(stmt, domain: str | None, types: list[str] | None):
    if domain:
        stmt = stmt.where(Entity.domain == domain)
    if types:
        stmt = stmt.where(Entity.type.in_(types))
    return stmt


async def _fts(session, tokens, op, kind: MatchKind, domain, types, limit) -> list[SearchHit]:
    expr = f" {op} ".join(f"{t}:*" for t in tokens)
    tsq = func.to_tsquery("simple", expr)
    score = func.ts_rank_cd(Entity.search_vec, tsq, 32)
    stmt = select(Entity, score.label("score")).where(Entity.search_vec.op("@@")(tsq))
    stmt = _filters(stmt, domain, types).order_by(score.desc(), Entity.name).limit(limit)
    rows = (await session.execute(stmt)).all()
    return [SearchHit(node=NodeOut.model_validate(e), score=float(s), match=kind) for e,s in rows]


async def _trigram(session, query, domain, types, limit) -> list[SearchHit]:
    await session.execute(
        select(func.set_config("pg_trgm.word_similarity_threshold", str(TRIGRAM_THRESHOLD), True))
    )
    q = literal(query)
    score = func.word_similarity(query, Entity.name)
    stmt = select(Entity, score.label("score")).where(q.op("<%")(Entity.name))
    stmt = _filters(stmt, domain, types).order_by(score.desc(), Entity.name).limit(limit)
    rows = (await session.execute(stmt)).all()
    return [SearchHit(node=NodeOut.model_validate(e), score=float(s), match="trigram") for e, s in rows]


async def search_nodes(
    session: AsyncSession,
    query: str,
    *,
    domain: str | None = None,
    types: list[str] | None = None,
    limit: int = 10
) -> list[SearchHit]:
    tokens = tokenize(query)
    if not tokens:
        return []
    hits = await _fts(session, tokens, "&", "fts_and", domain, types, limit)
    if not hits and len(tokens) > 1:
        hits = await _fts(session, tokens, "|", "fts_or", domain, types, limit)
    if not hits:
        hits = await _trigram(session, query.strip(), domain, types, limit)
    return hits
