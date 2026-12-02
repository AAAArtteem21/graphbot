import uuid 
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    url: str | None = None
    license: str | None = None


class NodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    domain: str
    type: str
    name: str
    external_id: str | None = None
    properties: dict[str, Any] = Field(default_factory=dict)
    date_from: date | None = None
    depth: int | None = None
    degree: int = 0
    score: float = 0.0


class EdgeOut(BaseModel):
    from_id: uuid.UUID
    to_id: uuid.UUID
    type: str
    confidence: float
    source: SourceOut
    score: float = 0.0

MatchKind = Literal["fts_and", "fts_or", "trigram"]


class SearchHit(BaseModel):
    node: NodeOut
    score: float
    match: MatchKind


class GraphResult(BaseModel):
    start_ids: list[uuid.UUID]
    nodes: list[NodeOut]
    edges: list[EdgeOut]
    truncated: bool = False
