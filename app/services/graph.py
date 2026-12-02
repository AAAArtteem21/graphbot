"""Обход графа вокруг стартовых узлов.

BFS по уровням (один SQL-запрос на уровень) с множеством посещённых узлов, а не
рекурсивный CTE: CTE перебирает пути, и на графе цитирований их число взрывается,
а BFS перебирает узлы и позволяет ограничить уровень (fanout) и итог (max_nodes).
"""
import uuid
from collections.abc import Sequence
from typing import Literal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.graph import Entity, Relation, Source
from app.services.ranking import edge_score, node_score
from app.services.schemas import EdgeOut, GraphResult, NodeOut, SourceOut


Direction = Literal["out", "in", "both"]
EDGE_HARD_LIMIT = 5000


async def _neighbors(session, frontier: set[uuid.UUID], relation_types, direction, fanout):
    ids = list(frontier)
    conds = []
    if direction in ("out", "both"):
        conds.append(Relation.from_id.in_(ids))
    if direction in ("in", "both"):
        conds.append(Relation.to_id.in_(ids))
    stmt = select(Relation.from_id, Relation.to_id).where(or_(*conds))
    if relation_types:
        stmt = stmt.where(Relation.type.in_(relation_types))
    stmt = stmt.order_by(Relation.confidence.desc()).limit(fanout)
    rows = (await session.execute(stmt)).all()

    found: dict[uuid.UUID, None] = {}
    for a, b in rows:
        if direction != "in" and a in frontier:
            found[b] = None
        if direction != "out" and b in frontier:
            found[a] = None
    return list(found), len(rows) >= fanout


async def _degrees(session, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    deg: dict[uuid.UUID, int] = {}
    for col in (Relation.from_id, Relation.to_id):
        rows = await session.execute(select(col, func.count()).where(col.in_(ids)).group_by(col))
        for id_, n in rows.all():
            deg[id_] = deg.get(id_, 0) + n
    return deg


async def expand(
        session: AsyncSession,
        start_ids: Sequence[uuid.UUID],
        *,
        depth: int = 2,
        relation_types: list[str] | None = None,
        direction: Direction = "both",
        max_nodes: int = 200,
        max_edges: int = 500,
        fanout: int = 1000,
) -> GraphResult:
    start = list(dict.fromkeys(start_ids))
    if not start:
        return GraphResult(start_ids=[], nodes=[], edges=[])

    depths: dict[uuid.UUID, int] = {sid: 0 for sid in start}
    frontier = set(start)
    truncated = False

    for level in range(1, depth + 1):
        if not frontier or len(depths) >= max_nodes:
            break
        neighbors, hit_fanout = await _neighbors(session, frontier, relation_types, direction, fanout)
        truncated |= hit_fanout
        new = [n for n in neighbors if n not in depths]
        room = max_nodes - len(depths)
        if len(new) > room:
            new, truncated = new[:room], True
        for n in new:
            depths[n] = level
        frontier = set(new)

    ids = list(depths)
    entities = (await session.execute(select(Entity).where(Entity.id.in_(ids)))).scalars().all()
    degrees = await _degrees(session, ids)

    nodes: dict[uuid.UUID, NodeOut] = {}
    for e in entities:
        n = NodeOut.model_validate(e)
        n.depth, n.degree = depths[e.id], degrees.get(e.id, 0)
        n.score = node_score(n)
        nodes[e.id] = n

    stmt = (
        select(Relation, Source)
        .join(Source, Source.id == Relation.source_id)
        .where(Relation.from_id.in_(ids), Relation.to_id.in_(ids))
        .limit(EDGE_HARD_LIMIT)
    )
    if relation_types:
        stmt = stmt.where(Relation.type.in_(relation_types))
    edges = [
        EdgeOut(
            from_id=r.from_id, to_id=r.to_id, type=r.type, confidence=r.confidence,
            source=SourceOut.model_validate(s),
            score=edge_score(r.confidence, nodes[r.from_id], nodes[r.to_id]),
        )
        for r,s in (await session.execute(stmt)).all()
        if r.from_id in nodes and r.to_id in nodes
    ]
    edges.sort(key=lambda e: e.score, reverse=True)
    if len(edges) > max_edges:
        edges, truncated = edges[:max_edges], True

    return GraphResult(
        start_ids=[s for s in start if s in nodes],
        nodes=sorted(nodes.values(), key=lambda n: n.score, reverse=True),
        edges=edges,
        truncated=truncated
    )
