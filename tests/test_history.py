from datetime import date

from app.domains.history.adapter import (
    build_entity,
    merge_detail_rows,
    parse_wd_date,
    pick_top,
    qid_of,
    relation_triples,
)


def b(**kw):
    return {k: {"value": v} for k, v in kw.items()}


E = "http://www.wikidata.org/entity/"
P = "http://www.wikidata.org/prop/direct/"


def test_parse_wd_date_ce_bce_and_garbage():
    assert parse_wd_date("1815-06-18T00:00:00Z") == (1815, date(1815, 6, 18))
    assert parse_wd_date("-0490-09-12T00:00:00Z") == (-490, None)
    assert parse_wd_date("1815-00-00T00:00:00Z") == (1815, date(1815, 1, 1))
    assert parse_wd_date("http://www.wikidata.org/.well-known/genid/abc") is None
    assert parse_wd_date(None) is None


def test_qid_of():
    assert qid_of(E + "Q42") == "Q42"
    assert qid_of(P + "P31") is None
    assert qid_of(None) is None


def test_pick_top_limits_orders_and_ignores_unknown_properties():
    rows = [b(e=E + "Q1", prop=P + "P276", t=E + f"Q{100 + i}", tl=str(i)) for i in range(10)]
    rows.append(b(e=E + "Q1", prop=P + "P999", t=E + "Q5", tl="999"))
    picked = pick_top(rows)
    assert [t for _, _, t in picked] == ["Q109", "Q108", "Q107"]

def test_relation_triples_reverses_followed_by_and_drops_unknown_nodes():
    picked = [("Q1", "P155", "Q2"), ("Q1", "P710", "Q3"), ("Q1", "P710", "Q4")]
    triples = relation_triples(picked, {"Q1", "Q2", "Q3"})
    assert triples == [("Q1", "Q3", "participant"), ("Q2", "Q1", "followed_by")]


def test_living_people_are_never_imported():
    assert build_entity("Q1", {"tLabel": "Some Person", "human": "true"}, "group") is None


def test_deceased_person():
    d = {"tLabel": "Napoleon", "human": "true", "birth": "1769-08-15T00:00:00Z",
         "death": "1821-05-05T00:00:00Z", "links": "300"}
    row = build_entity("Q2", d, "group")
    assert row["type"] == "person" and row["name"] == "Napoleon"
    assert row["properties"] == {"sitelinks": 300, "year": 1769, "year_end": 1821}
    assert row["date_from"] is None


def test_event_with_dates_and_article():
    d = {"tLabel": "Battle of Waterloo", "start": "1815-06-18T00:00:00Z", "links": "150",
         "article": "https://en.wikipedia.org/wiki/Battle_of_Waterloo"}
    row = build_entity("Q3", d, "event")
    assert row["type"] == "event" and row["date_from"] == date(1815, 6, 18)
    assert row["properties"]["url"].endswith("Battle_of_Waterloo")


def test_bce_event_has_year_but_no_date_from():
    row = build_entity("Q4", {"tLabel": "Battle of Marathon", "pit": "-0490-09-12T00:00:00Z"}, "event")
    assert row["properties"]["year"] == -490 and row["date_from"] is None


def test_unlabeled_entities_are_skipped_and_default_type_is_used():
    assert build_entity("Q5", {"tLabel": "Q12345"}, "event") is None
    assert build_entity("Q5", {}, "event") is None
    assert build_entity("Q6", {"tLabel": "France"}, "group")["type"] == "group"


def test_merge_detail_rows_combines_multiple_rows_per_entity():
    rows = [b(t=E + "Q7", tLabel="War", start="1914-07-28T00:00:00Z"),
            b(t=E + "Q7", end="1918-11-11T00:00:00Z", links="200")]
    d = merge_detail_rows(rows)["Q7"]
    assert d["tLabel"] == "War" and d["start"].startswith("1914") and d["end"].startswith("1918")
