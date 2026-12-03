import uuid

from app.services import pipeline
from app.services.parser import ParsedQuery
from app.services.pipeline import _rank_and_dedupe
from app.services.schemas import NodeOut, SearchHit
from tests.conftest import TEST_DOMAIN


def _hit(name, score, type_="paper", **props):
    n = NodeOut(id=uuid.uuid4(), domain="science", type=type_, name=name, properties=props)
    return SearchHit(node=n, score=score, match="fts_and")


def test_duplicates_by_name_are_merged():
    hits = [_hit("Same Title", 0.5), _hit("same  title", 0.4), _hit("Other", 0.3)]
    out = _rank_and_dedupe(hits)
    assert [h.node.name for h in out] == ["Same Title", "Other"]


def test_cited_papers_rank_above_barely_cited():
    hits = [_hit("A", 0.5, cited_by_count=1), _hit("B", 0.5, cited_by_count=50000)]
    assert _rank_and_dedupe(hits)[0].node.name == "B"


async def test_llm_terms_find_nodes_for_foreign_query(session, graph, monkeypatch):
    async def fake_parse(text, domain):
        return ParsedQuery(search_terms=["attention"], relation_types=["cites"], depth=1)

    monkeypatch.setattr(pipeline, "parse_query", fake_parse)
    res = await pipeline.run_query(session, "механизм внимания", TEST_DOMAIN)

    assert res.used_llm
    assert graph["p1"] in {h.node.id for h in res.hits}
    assert res.graph.edges and all(e.type == "cites" for e in res.graph.edges)


async def test_fallback_when_llm_unavailable(session, graph, monkeypatch):
    async def fake_parse(text, domain):
        return None

    monkeypatch.setattr(pipeline, "parse_query", fake_parse)
    res = await pipeline.run_query(session, "attention sequence", TEST_DOMAIN)

    assert not res.used_llm
    assert graph["p1"] in {h.node.id for h in res.hits}


async def test_fallback_when_llm_terms_find_nothing(session, graph, monkeypatch):
    async def fake_parse(text, domain):
        return ParsedQuery(search_terms=["zzzqqq"], relation_types=["cites"], depth=2)

    monkeypatch.setattr(pipeline, "parse_query", fake_parse)
    res = await pipeline.run_query(session, "attention sequence", TEST_DOMAIN)

    assert not res.used_llm
    assert graph["p1"] in {h.node.id for h in res.hits}
