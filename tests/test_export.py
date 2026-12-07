import io
import uuid
import zipfile
from datetime import date

from app.services.export import build_vault
from app.services.schemas import EdgeOut, GraphResult, NodeOut, SourceOut

SRC = SourceOut(id=uuid.uuid4(), name="OpenAlex", url="https://openalex.org")


def node(name, type_="paper", date_from=None, **props):
    return NodeOut(id=uuid.uuid4(), domain="science", type=type_, name=name,
                   properties=props, date_from=date_from)


def edge(a, b, type_="cites"):
    return EdgeOut(from_id=a.id, to_id=b.id, type=type_, confidence=1.0, source=SRC, score=1.0)


def vault(graph, query="q", **kwargs) -> dict[str, str]:
    zf = zipfile.ZipFile(io.BytesIO(build_vault(graph, query, **kwargs)))
    return {name: zf.read(name).decode("utf-8") for name in zf.namelist()}


def test_files_wikilinks_and_source():
    a, b = node("Paper A"), node("Paper B")
    g = GraphResult(start_ids=[a.id], nodes=[a, b], edges=[edge(a, b)])
    files = vault(g)
    assert set(files) == {"_index.md", "paper/Paper A.md", "paper/Paper B.md"}
    assert "[[Paper B]]" in files["paper/Paper A.md"]
    assert "[OpenAlex](https://openalex.org)" in files["paper/Paper A.md"]
    assert "[[Paper A]]" in files["_index.md"]


def test_topic_note_is_not_empty_it_lists_papers():
    p, t = node("Paper A"), node("Topic X", "topic", field="CS")
    g = GraphResult(start_ids=[p.id], nodes=[p, t], edges=[edge(p, t, "has_topic")])
    topic_note = vault(g)["topic/Topic X.md"]
    assert "## Статьи по теме" in topic_note
    assert "[[Paper A]]" in topic_note
    assert "Тема из области «CS»" in topic_note


def test_english_labels_when_lang_is_en():
    p, t = node("Paper A"), node("Topic X", "topic")
    g = GraphResult(start_ids=[p.id], nodes=[p, t], edges=[edge(p, t, "has_topic")])
    files = vault(g, lang="en")
    assert "## Papers on this topic" in files["topic/Topic X.md"]
    assert "## Topics" in files["paper/Paper A.md"]


def test_summary_callout_is_marked_as_automatic():
    a = node("A", abstract="Some abstract.")
    g = GraphResult(start_ids=[a.id], nodes=[a], edges=[])
    text = vault(g, summaries={a.id: "Короткая\nсуть."})["paper/A.md"]
    assert "> [!summary] Кратко" in text
    assert "> Короткая суть." in text
    assert "автоматически" in text


def test_abstract_excerpt_when_no_summary_and_not_in_frontmatter():
    a = node("A", abstract="First sentence. " * 40)
    text = vault(GraphResult(start_ids=[a.id], nodes=[a], edges=[]))["paper/A.md"]
    assert "> [!quote] Из аннотации" in text
    assert "First sentence." in text
    assert "abstract:" not in text


def test_facts_line_has_year_and_citations():
    a = node("A", date_from=date(2023, 12, 1), cited_by_count=13618)
    text = vault(GraphResult(start_ids=[a.id], nodes=[a], edges=[]))["paper/A.md"]
    assert "Год: 2023 · Цитирований: 13 618" in text


def test_h1_only_when_title_differs_from_filename():
    plain, colon = node("Plain Title"), node("Mamba: Linear-Time")
    g = GraphResult(start_ids=[], nodes=[plain, colon], edges=[])
    files = vault(g)
    assert "# Plain Title" not in files["paper/Plain Title.md"]
    assert "# Mamba: Linear-Time" in files["paper/Mamba Linear-Time.md"]


def test_duplicates_are_merged_and_edges_moved_to_the_kept_record():
    best = node("Same Title", cited_by_count=100)
    dup = node("same  title", cited_by_count=1)
    other = node("Other")
    g = GraphResult(start_ids=[dup.id], nodes=[best, dup, other], edges=[edge(dup, other)])
    files = vault(g)
    assert len([n for n in files if n.startswith("paper/")]) == 2
    assert "[[Other]]" in files["paper/Same Title.md"]
    assert "[[Same Title]]" in files["_index.md"]


def test_same_filename_gets_year_then_number():
    a = node("Same", date_from=date(2020, 1, 1))
    b = node("same", "topic")
    c = node("SAME", "venue")
    g = GraphResult(start_ids=[], nodes=[a, b, c], edges=[])
    names = [n.split("/")[1].removesuffix(".md") for n in vault(g) if n != "_index.md"]
    assert len({n.lower() for n in names}) == 3


def test_forbidden_characters_are_sanitized():
    a = node('What: is "attention"? [v2] #1 / b|c')
    names = [n for n in vault(GraphResult(start_ids=[a.id], nodes=[a], edges=[])) if n != "_index.md"]
    filename = names[0].split("/")[1]
    assert not any(ch in filename for ch in '\\/:*?"<>|#^[]')


def test_edges_to_unknown_nodes_are_skipped():
    a, ghost = node("A"), node("Ghost")
    g = GraphResult(start_ids=[a.id], nodes=[a], edges=[edge(a, ghost)])
    assert "Ghost" not in vault(g)["paper/A.md"]
