import uuid

from sqlalchemy import delete

from app.models.graph import Entity
from app.services.graph import expand
from app.services.search import search_nodes, tokenize
from tests.conftest import TEST_DOMAIN


def test_tokenize_drops_stopwords():
    assert tokenize("how did transformers evolve") == ["transformers", "evolve"]
    assert tokenize("how did") == ["how", "did"]


async def test_fts_and_with_prefix(session, graph):
    hits = await search_nodes(session, "attention sequence", domain=TEST_DOMAIN)
    assert [h.node.id for h in hits] == [graph["p1"]]
    assert hits[0].match == "fts_and"


async def test_fts_or_fallback(session, graph):
    hits = await search_nodes(session, "how did attention evolve", domain=TEST_DOMAIN)
    assert graph["p1"] in {h.node.id for h in hits}
    assert hits[0].match == "fts_or"


async def test_trigram_handles_typo(session, graph):
    hits = await search_nodes(session, "transfromers", domain=TEST_DOMAIN)
    assert hits and hits[0].match == "trigram"
    assert graph["t"] in {h.node.id for h in hits}


async def test_type_filter_and_no_match(session, graph):
    hits = await search_nodes(session, "transformers", domain=TEST_DOMAIN, types=["paper"])
    assert all(h.node.type == "paper" for h in hits)
    assert await search_nodes(session, "zzzqqq", domain=TEST_DOMAIN) == []


async def test_search_is_scoped_to_the_selected_domain(session, graph):
    other = Entity(
        id=uuid.uuid4(),
        domain="_test_other",
        type="paper",
        name="Attention mechanisms for sequence modelling",
        external_id=uuid.uuid4().hex,
        properties={},
    )
    other_id = other.id
    try:
        session.add(other)
        await session.commit()

        hits = await search_nodes(session, "attention sequence", domain=TEST_DOMAIN)

        assert graph["p1"] in {hit.node.id for hit in hits}
        assert other_id not in {hit.node.id for hit in hits}
        assert all(hit.node.domain == TEST_DOMAIN for hit in hits)
    finally:
        await session.rollback()
        await session.execute(delete(Entity).where(Entity.id == other_id))
        await session.commit()


async def test_depth_one_both_directions(session, graph):
    res = await expand(session, [graph["p1"]], depth=1)
    assert {n.id for n in res.nodes} == {graph["p1"], graph["p2"], graph["p3"], graph["t"]}
    assert {n.id: n.depth for n in res.nodes}[graph["p1"]] == 0
    assert graph["p4"] not in {n.id for n in res.nodes}


async def test_direction_out_only_follows_arrows(session, graph):
    res = await expand(session, [graph["p3"]], depth=1, direction="out")
    assert {n.id for n in res.nodes} == {graph["p3"], graph["p1"], graph["p2"]}


async def test_relation_type_filter(session, graph):
    res = await expand(session, [graph["p1"]], depth=2, relation_types=["cites"])
    assert graph["t"] not in {n.id for n in res.nodes}
    assert all(e.type == "cites" for e in res.edges)


async def test_cycles_do_not_duplicate_nodes(session, graph):
    res = await expand(session, [graph["p1"]], depth=3)
    ids = [n.id for n in res.nodes]
    assert len(ids) == len(set(ids))
    assert len(res.edges) == 5


async def test_edges_carry_source_and_ranking(session, graph):
    res = await expand(session, [graph["p1"]], depth=1)
    assert all(e.source.name for e in res.edges)
    assert res.nodes[0].id == graph["p1"]


async def test_max_nodes_truncates(session, graph):
    res = await expand(session, [graph["p1"]], depth=2, max_nodes=2)
    assert len(res.nodes) == 2 and res.truncated
