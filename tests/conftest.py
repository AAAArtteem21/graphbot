"""Тесты идут в реальный Postgres (нужен pg_trgm), но трогают только строки домена "_test"
и удаляют их после себя."""
import uuid

import pytest_asyncio
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.models.graph import Entity, Relation, Source

TEST_DOMAIN = "_test"
TEST_SOURCE = "_test_source"


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(settings.database_url)
    async with async_sessionmaker(engine, expire_on_commit=False)() as s:
        yield s
    await engine.dispose()


@pytest_asyncio.fixture
async def graph(session):
    """
    P2 cites P1, P3 cites P1, P3 cites P2   (треугольник: проверка на дубли и циклы)
    P1 has_topic T, P2 has_topic T
    P4 изолирован.
    """
    src = Source(name=TEST_SOURCE)
    session.add(src)
    await session.flush()

    def ent(type_, name, **props):
        return Entity(id=uuid.uuid4(), domain=TEST_DOMAIN, type=type_, name=name,
                      external_id=uuid.uuid4().hex, properties=props)

    p1 = ent("paper", "Attention mechanisms for sequence modelling", cited_by_count=1000)
    p2 = ent("paper", "Bidirectional pretraining of deep transformers", cited_by_count=500)
    p3 = ent("paper", "Generative language models at scale", cited_by_count=50)
    p4 = ent("paper", "Unrelated study of glacier retreat", cited_by_count=5)
    t = ent("topic", "Transformers")
    session.add_all([p1, p2, p3, p4, t])
    await session.flush()

    def rel(a, b, type_):
        return Relation(from_id=a.id, to_id=b.id, type=type_, source_id=src.id, confidence=1.0)

    session.add_all([
        rel(p2, p1, "cites"), rel(p3, p1, "cites"), rel(p3, p2, "cites"),
        rel(p1, t, "has_topic"), rel(p2, t, "has_topic"),
    ])
    await session.commit()

    yield {"p1": p1.id, "p2": p2.id, "p3": p3.id, "p4": p4.id, "t": t.id}

    await session.rollback()
    await session.execute(delete(Entity).where(Entity.domain == TEST_DOMAIN))
    await session.execute(delete(Source).where(Source.name == TEST_SOURCE))
    await session.commit()
