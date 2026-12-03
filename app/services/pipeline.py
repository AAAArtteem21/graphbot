"""Весь путь запроса: LLM-разбор -> поиск -> обход графа, с запасным вариантом."""
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.graph import expand
from app.services.parser import ParsedQuery, parse_query
from app.services.ranking import node_score
from app.services.schemas import GraphResult, SearchHit
from app.services.search import search_nodes

CANDIDATES = 10
MAX_HITS = 5
IMPORTANCE_WEIGHT = 0.15


@dataclass
class QueryResult:
    hits: list[SearchHit]
    graph: GraphResult
    parsed: ParsedQuery | None
    used_llm: bool


def _norm(name: str) -> str:
    return " ".join(name.lower().split())


def _rank_and_dedupe(hits) -> list[SearchHit]:
    """Сортирует по текстовому совпадению плюс важности узла (хук домена) и склеивает
    записи с одинаковым названием: в OpenAlex у одной работы бывает несколько записей."""
    ranked = sorted(
        hits,
        key=lambda h: h.score + IMPORTANCE_WEIGHT * node_score(h.node),
        reverse=True,
    )
    seen: set[tuple[str, str]] = set()
    out: list[SearchHit] = []
    for h in ranked:
        key = (h.node.type, _norm(h.node.name))
        if key in seen:
            continue
        seen.add(key)
        out.append(h)
    return out[:MAX_HITS]


async def _search_by_terms(session: AsyncSession, terms: list[str], domain: str) -> list[SearchHit]:
    best: dict = {}
    for term in terms:
        for hit in await search_nodes(session, term, domain=domain, limit=CANDIDATES):
            old = best.get(hit.node.id)
            if old is None or hit.score > old.score:
                best[hit.node.id] = hit
    return _rank_and_dedupe(best.values())


async def run_query(session: AsyncSession, query: str, domain: str) -> QueryResult:
    parsed = await parse_query(query, domain)

    hits: list[SearchHit] = []
    if parsed:
        hits = await _search_by_terms(session, parsed.search_terms, domain)
    used_llm = bool(hits)

    if not hits:
        found = await search_nodes(session, query, domain=domain, limit=CANDIDATES)
        hits = _rank_and_dedupe(found)

    depth = parsed.depth if used_llm else 1
    relation_types = (parsed.relation_types or None) if used_llm else None
    graph = await expand(
        session, [h.node.id for h in hits[:3]],
        depth=depth, relation_types=relation_types, max_nodes=100,
    )
    return QueryResult(hits=hits, graph=graph, parsed=parsed, used_llm=used_llm)