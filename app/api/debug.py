"""Временный эндпоинт, чтобы проверить поиск и обход до появления бота."""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.services.graph import Direction, expand
from app.services.schemas import GraphResult, SearchHit
from app.services.search import search_nodes

router = APIRouter(prefix="/debug", tags=["debug"])


class DebugResponse(BaseModel):
    query: str
    hits: list[SearchHit]
    graph: GraphResult


def _csv(value: str | None) -> list[str] | None:
    items = [v.strip() for v in (value or "").split(",") if v.strip()]
    return items or None


@router.get("/search", response_model=DebugResponse)
async def debug_search(
    q: str,
    domain: str | None = None,
    types: str | None = Query(None, description="типы узлов через запятую"),
    relations: str | None = Query(None, description="типы узлов через запятую"),
    direction: Direction = "both",
    depth: int = Query(1, ge=0, le=3),
    start: int = Query(3, ge=1, le=10, description="сколько лучших находок раскрывать"),
    max_nodes: int = Query(100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
) -> DebugResponse:
    hits = await search_nodes(session, q, domain=domain, types=_csv(types), limit=10)
    graph = await expand(
        session, [h.node.id for h in hits[:start]],
        depth=depth, relation_types=_csv(relations), direction=direction, max_nodes=max_nodes,
    )
    return DebugResponse(query=q, hits=hits, graph=graph)
