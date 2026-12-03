import uuid

from app.bot.formatting import NOT_FOUND, format_mini_answer
from app.services.schemas import EdgeOut, GraphResult, NodeOut, SearchHit, SourceOut

SRC = SourceOut(id=uuid.uuid4(), name="OpenAlex", url="https://openalex.org")


def node(name, **props):
    return NodeOut(id=uuid.uuid4(), domain="science", type="paper", name=name, properties=props)


def edge(a, b, type_="cites"):
    return EdgeOut(from_id=a.id, to_id=b.id, type=type_, confidence=1.0, source=SRC, score=1.0)


def hit(n):
    return SearchHit(node=n, score=1.0, match="fts_and")


def test_nothing_found():
    assert format_mini_answer([], GraphResult(start_ids=[], nodes=[], edges=[])) == NOT_FOUND


def test_edge_has_label_and_source():
    a, b = node("Paper A"), node("Paper B")
    g = GraphResult(start_ids=[a.id], nodes=[a, b], edges=[edge(a, b)])
    text = format_mini_answer([hit(a)], g)
    assert "Paper A — цитирует → Paper B" in text
    assert "OpenAlex" in text


def test_html_is_escaped():
    a, b = node("<script>alert(1)</script>"), node("B")
    g = GraphResult(start_ids=[a.id], nodes=[a, b], edges=[edge(a, b)])
    text = format_mini_answer([hit(a)], g)
    assert "<script>" not in text and "&lt;script&gt;" in text


def test_only_edges_touching_start_nodes_and_limit():
    a = node("Start")
    others = [node(f"N{i}") for i in range(8)]
    x, y = others[0], others[1]
    g = GraphResult(
        start_ids=[a.id],
        nodes=[a, *others],
        edges=[edge(a, o) for o in others] + [edge(x, y)],
    )
    text = format_mini_answer([hit(a)], g)
    assert text.count("источник:") == 5
    assert "N0 — цитирует → N1" not in text


def test_link_for_node_with_doi_and_long_message_fits():
    a = node("Linked", doi="https://doi.org/10.1/x")
    others = [node("x" * 200) for _ in range(5)]
    g = GraphResult(start_ids=[a.id], nodes=[a, *others], edges=[edge(a, o) for o in others])
    text = format_mini_answer([hit(a)], g)
    assert '<a href="https://doi.org/10.1/x">Linked</a>' in text
    assert len(text) < 4096

def test_edge_types_are_interleaved():
    a = node("Start")
    topics = [node(f"T{i}") for i in range(6)]
    cited = node("Cited")
    g = GraphResult(
        start_ids=[a.id],
        nodes=[a, cited, *topics],
        edges=[edge(a, t, "has_topic") for t in topics] + [edge(a, cited, "cites")],
    )
    text = format_mini_answer([hit(a)], g)
    assert "цитирует → Cited" in text
