"""Wikidata importer for the history domain (events, deceased people, places, states).

Usage:
    uv run python -m app.domains.history.adapter --check
    uv run python -m app.domains.history.adapter --classes battle war --limit 50
    uv run python -m app.domains.history.adapter --classes all --limit 150
"""
import argparse
import asyncio
import re
from datetime import date

import httpx
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import SessionLocal, engine
from app.models.graph import Entity
from app.services.importing import (
    db_size_mb,
    entity_row,
    get_source,
    insert_relations,
    relation_row,
    upsert_entities,
)

DOMAIN = "history"
SPARQL_URL = "https://query.wikidata.org/sparql"
MAX_RETRIES = 3
REL_BATCH = 100
DETAIL_BATCH = 150

CLASSES = {
    "war": "Q198",
    "civil_war": "Q8465",
    "battle": "Q178561",
    "siege": "Q188055",
    "revolution": "Q10931",
    "coup": "Q45382",
    "treaty": "Q131569",
    "historical_event": "Q13418847",
}

PROPS = {
    "P361": ("part_of", False),
    "P155": ("followed_by", True),
    "P156": ("followed_by", False),
    "P710": ("participant", False),
    "P276": ("location", False),
    "P17": ("location", False),
    "P828": ("caused_by", False),
    "P1542": ("caused_by", True),
}
LIMITS = {"P710": 12, "P276": 3, "P17": 2, "P361": 3, "P155": 2, "P156": 2, "P828": 4, "P1542": 4}
DEFAULT_TARGET_TYPE = {"participant": "group", "location": "place"}

_DATE_RE = re.compile(r"^([+-]?\d+)-(\d{2})-(\d{2})")
_ENTITY_RE = re.compile(r"/entity/(Q\d+)$")
_BARE_QID_RE = re.compile(r"Q\d+")


class SparqlError(Exception):
    pass



def val(binding: dict, key: str) -> str | None:
    v = binding.get(key)
    return v.get("value") if v else None


def qid_of(uri: str | None) -> str | None:
    if not uri:
        return None
    m = _ENTITY_RE.search(uri)
    return m.group(1) if m else None


def parse_wd_date(value: str | None) -> tuple[int, date | None] | None:
    """-> (год, точная дата или None). Для дат до н. э. и неполных дат точной даты нет:
    Python и столбец Date не хранят год меньше 1."""
    if not value:
        return None
    m = _DATE_RE.match(value)
    if not m:
        return None
    year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
    exact = None
    if 1 <= year <= 9999:
        try:
            exact = date(year, max(month, 1), max(day, 1))
        except ValueError:
            exact = date(year, 1, 1)
    return year, exact


def merge_detail_rows(bindings: list[dict]) -> dict[str, dict]:
    keys = ("tLabel", "tDescription", "start", "end", "pit", "birth", "death", "links", "article", "human")
    out: dict[str, dict] = {}
    for b in bindings:
        qid = qid_of(val(b, "t"))
        if not qid:
            continue
        d = out.setdefault(qid, {})
        for key in keys:
            if d.get(key) is None and val(b, key) is not None:
                d[key] = val(b, key)
    return out


def build_entity(qid: str, d: dict, default_type: str) -> dict | None:
    label = d.get("tLabel")
    if not label or _BARE_QID_RE.fullmatch(label):
        return None
    human = d.get("human") == "true"
    if human and not d.get("death"):
        return None
    type_ = "person" if human else default_type

    props: dict = {}
    if d.get("links"):
        props["sitelinks"] = int(d["links"])
    if d.get("tDescription"):
        props["description"] = d["tDescription"]
    if d.get("article"):
        props["url"] = d["article"]

    date_from = None
    if type_ == "person":
        born, died = parse_wd_date(d.get("birth")), parse_wd_date(d.get("death"))
        if born:
            props["year"] = born[0]
        if died:
            props["year_end"] = died[0]
    elif type_ == "event":
        start = parse_wd_date(d.get("start")) or parse_wd_date(d.get("pit"))
        end = parse_wd_date(d.get("end"))
        if start:
            props["year"], date_from = start[0], start[1]
        if end:
            props["year_end"] = end[0]
    return entity_row(DOMAIN, type_, label, qid, props, date_from)


def pick_top(bindings: list[dict]) -> list[tuple[str, str, str]]:
    """(событие, свойство, цель): для каждой пары оставляем самые известные цели."""
    grouped: dict[tuple[str, str], dict[str, int]] = {}
    for b in bindings:
        e, t, prop = qid_of(val(b, "e")), qid_of(val(b, "t")), val(b, "prop")
        if not (e and t and prop) or e == t:
            continue
        pid = prop.rsplit("/", 1)[-1]
        if pid not in PROPS:
            continue
        grouped.setdefault((e, pid), {})[t] = int(val(b, "tl") or 0)
    picked: list[tuple[str, str, str]] = []
    for (e, pid), targets in grouped.items():
        top = sorted(targets.items(), key=lambda kv: (-kv[1], kv[0]))[:LIMITS[pid]]
        picked += [(e, pid, t) for t, _ in top]
    return picked


def relation_triples(picked: list[tuple[str, str, str]], known: set[str]) -> list[tuple[str, str, str]]:
    out: set[tuple[str, str, str]] = set()
    for e, pid, t in picked:
        rel, reverse = PROPS[pid]
        a, b = (t, e) if reverse else (e, t)
        if a in known and b in known:
            out.add((a, b, rel))
    return sorted(out)


def chunks(items: list, n: int):
    for i in range(0, len(items), n):
        yield items[i:i + n]



def top_events_query(class_qid: str, limit: int) -> str:
    return f"""
SELECT ?t ?links WHERE {{
  ?t wdt:P31 wd:{class_qid} .
  ?t wikibase:sitelinks ?links .
}}
ORDER BY DESC(?links)
LIMIT {int(limit)}
"""


def relations_query(qids: list[str]) -> str:
    events = " ".join(f"wd:{q}" for q in qids)
    props = " ".join(f"wdt:{p}" for p in PROPS)
    return f"""
SELECT ?e ?prop ?t ?tl WHERE {{
  VALUES ?e {{ {events} }}
  VALUES ?prop {{ {props} }}
  ?e ?prop ?t .
  FILTER(STRSTARTS(STR(?t), "http://www.wikidata.org/entity/Q"))
  OPTIONAL {{ ?t wikibase:sitelinks ?tl }}
}}
"""


def details_query(qids: list[str]) -> str:
    values = " ".join(f"wd:{q}" for q in qids)
    return f"""
SELECT ?t ?tLabel ?tDescription ?start ?end ?pit ?birth ?death ?human ?links ?article WHERE {{
  VALUES ?t {{ {values} }}
  OPTIONAL {{ ?t wikibase:sitelinks ?links }}
  OPTIONAL {{ ?t wdt:P580 ?start }}
  OPTIONAL {{ ?t wdt:P582 ?end }}
  OPTIONAL {{ ?t wdt:P585 ?pit }}
  OPTIONAL {{ ?t wdt:P569 ?birth }}
  OPTIONAL {{ ?t wdt:P570 ?death }}
  BIND(EXISTS {{ ?t wdt:P31 wd:Q5 }} AS ?human)
  OPTIONAL {{ ?article schema:about ?t ; schema:isPartOf <https://en.wikipedia.org/> }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}
"""


def check_query() -> str:
    values = " ".join(f"wd:{q}" for q in CLASSES.values())
    return f"""
SELECT ?t ?tLabel WHERE {{
  VALUES ?t {{ {values} }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}
"""


async def sparql(client: httpx.AsyncClient, query: str, pause: float) -> list[dict]:
    delay = 5.0
    for attempt in range(MAX_RETRIES + 1):
        resp = await client.post(SPARQL_URL, data={"query": query})
        if resp.status_code == 200:
            await asyncio.sleep(pause)
            return resp.json()["results"]["bindings"]
        if resp.status_code in (429, 502, 503, 504) and attempt < MAX_RETRIES:
            try:
                wait = float(resp.headers.get("Retry-After", ""))
            except ValueError:
                wait = delay
            await asyncio.sleep(min(wait, 60))
            delay *= 2
            continue
        raise SparqlError(f"HTTP {resp.status_code}")
    raise SparqlError("retries exhausted")


def make_client() -> httpx.AsyncClient:
    if not settings.wikidata_contact:
        raise SystemExit("WIKIDATA_CONTACT is empty: add your email or site URL to .env")
    headers = {
        "User-Agent": f"GraphBot/0.1 (history importer; {settings.wikidata_contact})",
        "Accept": "application/sparql-results+json",
    }
    return httpx.AsyncClient(timeout=75, headers=headers)



async def check(pause: float) -> None:
    async with make_client() as client:
        rows = await sparql(client, check_query(), pause)
    labels = {qid_of(val(b, "t")): val(b, "tLabel") for b in rows}
    for name, qid in CLASSES.items():
        print(f"{name:18} {qid:10} -> {labels.get(qid)}")


async def print_totals() -> None:
    async with SessionLocal() as session:
        rows = (await session.execute(
            select(Entity.type, func.count()).where(Entity.domain == DOMAIN).group_by(Entity.type)
        )).all()
    parts = ", ".join(f"{t}: {n}" for t, n in rows) or "пусто"
    print(f"В базе (history): {parts}; размер базы {await db_size_mb():.0f} МБ")


async def run(class_names: list[str], limit: int, max_db_mb: float, pause: float) -> None:
    size = await db_size_mb()
    if size >= max_db_mb:
        raise SystemExit(f"База занимает {size:.0f} МБ (лимит {max_db_mb:.0f}). Остановлено.")

    async with make_client() as client:
        events: dict[str, int] = {}
        for name in class_names:
            try:
                rows = await sparql(client, top_events_query(CLASSES[name], limit), pause)
            except (SparqlError, httpx.HTTPError) as e:
                print(f"{name}: ошибка ({e if isinstance(e, SparqlError) else type(e).__name__}), пропускаю")
                continue
            for b in rows:
                qid = qid_of(val(b, "t"))
                if qid:
                    events[qid] = int(val(b, "links") or 0)
            print(f"{name}: событий {len(rows)}")
        if not events:
            raise SystemExit("Событий не найдено: проверьте --check и подключение.")

        raw: list[dict] = []
        event_ids = list(events)
        for batch in chunks(event_ids, REL_BATCH):
            try:
                raw += await sparql(client, relations_query(batch), pause)
            except (SparqlError, httpx.HTTPError) as e:
                print(f"связи: пакет пропущен ({e if isinstance(e, SparqlError) else type(e).__name__})")
        picked = pick_top(raw)

        target_type: dict[str, str] = {}
        for _, pid, t in picked:
            target_type.setdefault(t, DEFAULT_TARGET_TYPE.get(PROPS[pid][0], "event"))
        all_ids = list(dict.fromkeys(event_ids + list(target_type)))
        details: dict[str, dict] = {}
        for batch in chunks(all_ids, DETAIL_BATCH):
            try:
                details.update(merge_detail_rows(await sparql(client, details_query(batch), pause)))
            except (SparqlError, httpx.HTTPError) as e:
                print(f"подробности: пакет пропущен ({e if isinstance(e, SparqlError) else type(e).__name__}); "
                      "если это HTTP 500, уменьшите --limit")

    rows_by_qid: dict[str, dict] = {}
    for qid in event_ids:
        row = build_entity(qid, details.get(qid, {}), "event")
        if row:
            rows_by_qid[qid] = row
    for qid, default in target_type.items():
        if qid not in rows_by_qid:
            row = build_entity(qid, details.get(qid, {}), default)
            if row:
                rows_by_qid[qid] = row

    async with SessionLocal() as session:
        async with session.begin():
            source_id = await get_source(session, "Wikidata", "https://www.wikidata.org", "CC0")
            ids = await upsert_entities(session, list(rows_by_qid.values()))
            triples = relation_triples(picked, set(ids))
            rel_rows = [relation_row(ids[a], ids[b], rel, source_id) for a, b, rel in triples]
            added = await insert_relations(session, rel_rows)
    print(f"Записано узлов {len(ids)}, новых связей {added}")

    await print_totals()
    await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="показать подписи классов событий и выйти")
    parser.add_argument("--classes", nargs="+", default=["all"], help=f"из: {', '.join(CLASSES)} или all")
    parser.add_argument("--limit", type=int, default=150, help="событий на класс")
    parser.add_argument("--max-db-mb", type=float, default=800)
    parser.add_argument("--pause", type=float, default=1.0, help="пауза между запросами, сек")
    args = parser.parse_args()

    if args.check:
        asyncio.run(check(args.pause))
        return
    names = list(CLASSES) if "all" in args.classes else args.classes
    unknown = [n for n in names if n not in CLASSES]
    if unknown:
        parser.error(f"неизвестные классы: {', '.join(unknown)}")
    asyncio.run(run(names, args.limit, args.max_db_mb, args.pause))


if __name__ == "__main__":
    main()
