import io
import uuid
import zipfile

from app.domains.history import export as hx
from app.domains.history.ranking import node_score
from app.services.export import build_vault
from app.services.labels import relation_heading, relation_label
from app.services.schemas import EdgeOut, GraphResult, NodeOut, SourceOut

SRC = SourceOut(id=uuid.uuid4(), name="Wikidata", url="https://www.wikidata.org")


def node(name, type_="event", **props):
    return NodeOut(id=uuid.uuid4(), domain="history", type=type_, name=name, properties=props)


def test_relation_labels_with_fallbacks():
    assert relation_label("history", "followed_by") == "после этого"
    assert relation_label("history", "followed_by", "en") == "followed by"
    assert relation_label("history", "some_new_type") == "some new type"
    assert relation_label("no_such_domain", "cites") == "cites"
    assert relation_label("science", "cites") == "цитирует"


def test_relation_headings_with_fallbacks():
    assert relation_heading("history", "caused_by", True, "ru") == "Последствия"
    assert relation_heading("history", "caused_by", False, "en") == "Caused by"
    assert relation_heading("history", "foo_bar", True, "ru") == "← foo bar"
    assert relation_heading("science", "cites", True, "en") == "Cited by"


def test_facts_for_bce_event_and_person():
    ev = node("Battle of Marathon", year=-490)
    assert hx.facts(ev, "ru") == ["Год: 490 до н. э."]
    assert hx.facts(ev, "en") == ["Year: 490 BCE"]
    person = node("Napoleon", "person", year=1769, year_end=1821)
    assert hx.facts(person, "ru") == ["Годы жизни: 1769 \u2013 1821"]


def test_ranking_prefers_widely_covered_entities():
    assert node_score(node("A", sitelinks=200)) > node_score(node("B", sitelinks=2))


def test_history_vault_uses_domain_labels_and_description_not_llm_summary():
    a = node("Battle X", year=-490, description="battle in antiquity")
    b = node("War Y")
    edge = EdgeOut(from_id=a.id, to_id=b.id, type="caused_by", confidence=1.0, source=SRC, score=1.0)
    g = GraphResult(start_ids=[a.id], nodes=[a, b], edges=[edge])
    files = {n: zipfile.ZipFile(io.BytesIO(build_vault(g, "q"))).read(n).decode("utf-8")
             for n in zipfile.ZipFile(io.BytesIO(build_vault(g, "q"))).namelist()}
    note_a, note_b = files["event/Battle X.md"], files["event/War Y.md"]
    assert "## Причины" in note_a and "[[War Y]]" in note_a
    assert "## Последствия" in note_b and "[[Battle X]]" in note_b
    assert "Год: 490 до н. э." in note_a
    assert "Battle in antiquity" in note_a
    assert "Кратко" not in note_a
    assert "description:" not in note_a
