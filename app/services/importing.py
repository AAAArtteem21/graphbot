"""Общие помощники импорта для адаптеров доменов."""
import uuid
from datetime import date

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from app.core.db import SessionLocal
from app.models.graph import Entity, Relation, Source

CHUNK = 1000


async def get_source(session, name: str, url: str, license_: str) -> uuid.UUID:
    existing = await session.scalar(select(Source.id).where(Source.name == name))
    if existing:
        return existing
    src = Source(name=name, url=url, license=license_)
    session.add(src)
    await session.flush()
    return src.id


async def upsert_entities(session, rows: list[dict]) -> dict[str, uuid.UUID]:
    result: dict[str, uuid.UUID] = {}
    for i in range(0, len(rows), CHUNK):
        stmt = insert(Entity).values(rows[i:i + CHUNK])
        stmt = stmt.on_conflict_do_update(
            constraint="uq_entity_domain_external",
            set_={
                "name": stmt.excluded.name,
                "properties": stmt.excluded.properties,
                "date_from": stmt.excluded.date_from,
            },
        ).returning(Entity.external_id, Entity.id)
        for ext_id, id_ in (await session.execute(stmt)).all():
            result[ext_id] = id_
    return result


async def insert_relations(session, rows: list[dict]) -> int:
    added = 0
    for i in range(0, len(rows), CHUNK):
        stmt = insert(Relation).values(rows[i:i + CHUNK])
        stmt = stmt.on_conflict_do_nothing(constraint="uq_relation_triplet")
        result = await session.execute(stmt)
        added += max(result.rowcount or 0, 0)
    return added


def entity_row(domain: str, type_: str, name: str, external_id: str, properties: dict,
               date_from: date | None = None) -> dict:
    return {
        "id": uuid.uuid4(),
        "domain": domain,
        "type": type_,
        "name": name or "(untilted)",
        "external_id": external_id,
        "properties": properties,
        "date_from": date_from,
    }


def relation_row(from_id, to_id, type_: str, source_id) -> dict:
    return {
        "id": uuid.uuid4(),
        "from_id": from_id,
        "to_id": to_id,
        "type": type_,
        "source_id": source_id,
        "confidence": 1.0,
    }


async def db_size_mb() -> float:
    async with SessionLocal() as session:
        size = await session.scalar(text("select pg_database_size(current_database())"))
    return size / 1024 / 1024
