import uuid
from datetime import date, datetime

from sqlalchemy import (Computed, Date, DateTime, Float, ForeignKey, Index,
                        String, Text, UniqueConstraint, func)

from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Source(Base):
    __tablename__ = "source"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(String(500))
    license: Mapped[str | None] = mapped_column(String(100))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Entity(Base):
    __tablename__ = "entity"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    domain: Mapped[str] = mapped_column(String(50))
    type: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(String(200))
    properties: Mapped[dict] = mapped_column(JSONB, default=dict)
    date_from: Mapped[date | None] = mapped_column(Date)
    search_vec: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', name)", persisted=True)
    )

    __table_args__ = (
        UniqueConstraint("domain", "external_id", name="uq_entity_domain_external"),
        Index("ix_entity_type", "type"),
        Index("ix_entity_search_vec", "search_vec", postgresql_using="gin"),
        Index("ix_entity_name_trgm", "name", postgresql_using="gin",
              postgresql_ops={"name": "gin_trgm_ops"}),
    )


class Relation(Base):
    __tablename__ = "relation"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    from_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id", ondelete="CASCADE"))
    to_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(50))
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source.id"))
    confidence: Mapped[float] = mapped_column(Float, default=1.0)

    __table_args__ = (
        UniqueConstraint("from_id", "to_id", "type", name="uq_relation_triplet"),
        Index("ix_relation_from", "from_id", "type"),
        Index("ix_relation_to", "to_id", "type"),
    )

