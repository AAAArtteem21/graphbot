"""OpenAlex importer for the science domain.

Usage:
    uv run python -m app.domains.science.adapter "transformer attention" --limit 300
"""
import argparse
import asyncio
import uuid
from datetime import date

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from app.core.config import settings
from app.core.db import SessionLocal, engine
from app.models.graph import Entity, Relation, Source

DOMAIN = "science"
API = "https://api.openalex.org/works"
FIELDS = "id,display_name,publication_date,doi,cited_by_count,referenced_works,topics,abstract_inverted_index"
PER_PAGE = 100
CHUNK = 1000

def short_id(url: str) -> str:
    return url.rsplit("/", 1)[-1]


def abstract_from_index(index: dict | None, limit: int = 1500) -> str | None:
    """OpenAlex отдаёт аннотацию как {слово: [позиции]}: собираем обратно в текст."""
    if not index:
        return None
    words: list[tuple[int, str]] = []
    for word, positions in index.items():
        words.extend((p, word) for p in positions)
    text = " ".join(w for _, w in sorted(words))
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0]


async def fetch_works(query: str, limit: int) -> list[dict]:
    works: dict[str, dict] = {}
    page = 1
    async with httpx.AsyncClient(timeout=30) as client:
        while len(works) < limit:
            resp = await client.get(API, params={
                "search": query,
                "sort": "cited_by_count:desc",
                "per_page": PER_PAGE,
                "page": page,
                "select": FIELDS,
                "api_key": settings.openalex_api_key,
            })
            resp.raise_for_status()
            batch = resp.json()["results"]
            if not batch:
                break
            for w in batch:
                works[short_id(w["id"])] = w
            page += 1
    return list(works.values())[:limit]


async def get_sources(session) -> uuid.UUID:
    existing = await session.scalar(select(Source.id).where(Source.name == "OpenAlex"))
    if existing:
        return existing
    src = Source(name="OpenAlex", url="https://openalex.org", license="CC0")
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


async def insert_relations(session, rows: list[dict]) -> None:
    for i in range(0, len(rows), CHUNK):
        stmt = insert(Relation).values(rows[i:i + CHUNK])
        stmt = stmt.on_conflict_do_nothing(constraint="uq_relation_triplet")
        await session.execute(stmt)

def entity_row(type_: str, name: str, external_id: str, properties: dict,
               date_from: date | None = None) -> dict:
    return {
        "id": uuid.uuid4(),
        "domain": DOMAIN,
        "type": type_,
        "name": name or "(untitled)",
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


async def run(query: str, limit: int) -> None:
    if not settings.openalex_api_key:
        raise SystemExit("OPENALEX_API_KEY is empty: add it to .env")

    works = await fetch_works(query, limit)
    print(f"fetched {len(works)} works")

    paper_rows: dict[str, dict] = {}
    topic_rows: dict[str, dict] = {}
    for w in works:
        wid = short_id(w["id"])
        pub = w.get("publication_date")
        paper_rows[wid] = entity_row(
            "paper", w.get("display_name"), wid,
            {
                "doi": w.get("doi"),
                "cited_by_count": w.get("cited_by_count"),
                "abstract": abstract_from_index(w.get("abstract_inverted_index")),
            },
            date.fromisoformat(pub) if pub else None,
        )
        for t in w.get("topics") or []:
            tid = short_id(t["id"])
            topic_rows[tid] = entity_row(
                "topic", t.get("display_name"), tid,
                {"field": (t.get("field") or {}).get("display_name")},
            )

    async with SessionLocal() as session:
        async with session.begin():
            source_id = await get_sources(session)
            paper_ids = await upsert_entities(session, list(paper_rows.values()))
            topic_ids = await upsert_entities(session, list(topic_rows.values()))

            relations: list[dict] = []
            for w in works:
                src = paper_ids[short_id(w["id"])]
                for ref in w.get("referenced_works") or []:
                    ref_id = short_id(ref)
                    if ref_id in paper_ids:
                        relations.append(relation_row(src, paper_ids[ref_id], "cites", source_id))
                for t in w.get("topics") or []:
                    relations.append(
                        relation_row(src, topic_ids[short_id(t["id"])], "has_topic", source_id)
                    )
            await insert_relations(session, relations)

    print(f"papers: {len(paper_ids)}, topics: {len(topic_ids)}, relations: {len(relations)}")
    await engine.dispose()

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("query")
    parser.add_argument("--limit", type=int, default=300)
    args = parser.parse_args()
    asyncio.run(run(args.query, args.limit))

if __name__ == "__main__":
    main()
