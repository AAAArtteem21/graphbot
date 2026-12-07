"""Экспорт графа в Obsidian vault: zip из .md-файлов с [[wikilinks]].

Чистые функции без БД, Telegram и сети: сейчас их вызывает бот в отдельном потоке,
позже их вызовет фоновая задача Celery. Пересказы приходят готовыми (summaries)."""
import io
import json
import re
import uuid
import zipfile
from collections import defaultdict
from datetime import date

from app.services.i18n import t
from app.services.labels import relation_heading
from app.services.plugins import domain_module
from app.services.schemas import EdgeOut, GraphResult, NodeOut

# символы, недопустимые в именах файлов Windows и в wikilinks Obsidian
_BAD_CHARS = re.compile(r'[\\/:*?"<>|#^\[\]]')
MAX_FILENAME = 80
INDEX_TOP = 20
MAX_BACKLINKS = 25
EXCERPT_LEN = 300


def _norm(name: str) -> str:
    return " ".join(name.lower().split())


def _clean(name: str) -> str:
    name = _BAD_CHARS.sub(" ", name)
    name = " ".join(name.split()).strip(". ")
    return name[:MAX_FILENAME].rstrip(". ") or "untitled"


def _excerpt(text: str, limit: int = EXCERPT_LEN) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = cut.rfind(". ")
    if end >= limit // 3:
        return cut[: end + 1]
    return cut.rsplit(" ", 1)[0] + "…"


def merge_duplicates(graph: GraphResult) -> GraphResult:
    """Склеивает записи с одинаковым типом и названием (в OpenAlex у работы бывает несколько
    записей). Остаётся самая важная (узлы уже отсортированы), связи переносятся на неё."""
    canon: dict[tuple[str, str], NodeOut] = {}
    remap: dict[uuid.UUID, uuid.UUID] = {}
    for n in graph.nodes:
        keep = canon.setdefault((n.type, _norm(n.name)), n)
        remap[n.id] = keep.id

    seen: set[tuple[uuid.UUID, uuid.UUID, str]] = set()
    edges: list[EdgeOut] = []
    for e in graph.edges:
        a, b = remap.get(e.from_id), remap.get(e.to_id)
        if a is None or b is None or a == b or (a, b, e.type) in seen:
            continue
        seen.add((a, b, e.type))
        edges.append(e.model_copy(update={"from_id": a, "to_id": b}))

    start_ids = list(dict.fromkeys(remap[i] for i in graph.start_ids if i in remap))
    return GraphResult(start_ids=start_ids, nodes=list(canon.values()), edges=edges, truncated=graph.truncated)


def _assign_filenames(nodes: list[NodeOut]) -> dict[uuid.UUID, str]:
    """Имя файла = название узла. Уникальность без учёта регистра (Windows и macOS);
    при совпадении добавляем год, потом номер."""
    used: set[str] = set()
    names: dict[uuid.UUID, str] = {}
    for n in nodes:
        base = _clean(n.name)
        name = base
        if name.lower() in used and n.date_from:
            name = f"{base} ({n.date_from.year})"
        i = 2
        while name.lower() in used:
            name = f"{base} ({i})"
            i += 1
        used.add(name.lower())
        names[n.id] = name
    return names


def _key(key: str) -> str:
    return re.sub(r"\W", "_", key)


def _source_md(edge: EdgeOut) -> str:
    if edge.source.url and edge.source.url.startswith(("http://", "https://")):
        return f"[{edge.source.name}]({edge.source.url})"
    return edge.source.name


def _note(
    node: NodeOut,
    out_edges: dict[str, list[EdgeOut]],
    in_edges: dict[str, list[EdgeOut]],
    names: dict[uuid.UUID, str],
    lang: str,
    summary: str | None,
) -> str:
    mod = domain_module(node.domain, "export")
    hidden = getattr(mod, "HIDDEN_PROPS", set())

    lines = [
        "---",
        f"id: {json.dumps(str(node.id))}",
        f"type: {json.dumps(node.type, ensure_ascii=False)}",
        f"domain: {json.dumps(node.domain, ensure_ascii=False)}",
    ]
    if node.date_from:
        lines.append(f"date: {node.date_from.isoformat()}")
    for k, v in node.properties.items():
        if v is not None and k not in hidden:
            lines.append(f"{_key(k)}: {json.dumps(v, ensure_ascii=False, default=str)}")
    lines += ["---", ""]

    title = " ".join(node.name.split())
    if title != names[node.id]:
        lines += [f"# {title}", ""]

    source_text = getattr(mod, "source_text", None)
    abstract = source_text(node) if source_text else None
    if summary:
        lines += [
            f"> [!summary] {t(lang, 'summary')}",
            f"> {' '.join(summary.split())}",
            f"> *{t(lang, 'ai_note')}*",
            "",
        ]
    elif abstract:
        lines += [f"> [!quote] {t(lang, 'abstract')}", f"> {_excerpt(abstract)}", ""]

    facts: list[str] = []
    if node.date_from:
        facts.append(f"{t(lang, 'year')}: {node.date_from.year}")
    domain_facts = getattr(mod, "facts", None)
    if domain_facts:
        facts += domain_facts(node, lang)
    if facts:
        lines += [" · ".join(facts), ""]

    blurb = getattr(mod, "blurb", None)
    if blurb:
        text = blurb(node, lang, sum(len(v) for v in in_edges.values()))
        if text:
            lines += [text, ""]

    url = node.properties.get("url") or node.properties.get("doi")
    if isinstance(url, str) and url.startswith(("http://", "https://")):
        lines += [f"{t(lang, 'link')}: {url}", ""]

    for type_, edges in sorted(out_edges.items()):
        lines.append(f"## {relation_heading(node.domain, type_, False, lang)}")
        for e in edges:
            lines.append(f"- [[{names[e.to_id]}]] ({t(lang, 'source')}: {_source_md(e)})")
        lines.append("")

    for type_, edges in sorted(in_edges.items()):
        lines.append(f"## {relation_heading(node.domain, type_, True, lang)}")
        for e in edges[:MAX_BACKLINKS]:
            lines.append(f"- [[{names[e.from_id]}]] ({t(lang, 'source')}: {_source_md(e)})")
        if len(edges) > MAX_BACKLINKS:
            lines.append(f"- {t(lang, 'more', n=len(edges) - MAX_BACKLINKS)}")
        lines.append("")
    return "\n".join(lines)


def _index(graph: GraphResult, names: dict[uuid.UUID, str], query: str, lang: str) -> str:
    lines = [
        f"# GraphBot: {' '.join(query.split())}",
        "",
        t(lang, "index_created", date=date.today().isoformat(), nodes=len(graph.nodes), edges=len(graph.edges)),
        "",
    ]
    starts = [i for i in graph.start_ids if i in names]
    if starts:
        lines += [f"## {t(lang, 'index_found')}", *[f"- [[{names[i]}]]" for i in starts], ""]
    lines += [f"## {t(lang, 'index_top')}", *[f"- [[{names[n.id]}]]" for n in graph.nodes[:INDEX_TOP]], ""]
    return "\n".join(lines)


def build_vault(
    graph: GraphResult,
    query: str,
    *,
    lang: str = "ru",
    summaries: dict[uuid.UUID, str] | None = None,
) -> bytes:
    graph = merge_duplicates(graph)
    summaries = summaries or {}
    names = _assign_filenames(graph.nodes)

    outgoing: dict[uuid.UUID, dict[str, list[EdgeOut]]] = defaultdict(lambda: defaultdict(list))
    incoming: dict[uuid.UUID, dict[str, list[EdgeOut]]] = defaultdict(lambda: defaultdict(list))
    for e in graph.edges:
        outgoing[e.from_id][e.type].append(e)
        incoming[e.to_id][e.type].append(e)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("_index.md", _index(graph, names, query, lang))
        for n in graph.nodes:
            note = _note(n, outgoing.get(n.id, {}), incoming.get(n.id, {}), names, lang, summaries.get(n.id))
            zf.writestr(f"{_clean(n.type)}/{names[n.id]}.md", note)
    return buf.getvalue()
