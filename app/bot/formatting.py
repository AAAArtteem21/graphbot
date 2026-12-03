"""Мини-ответ для Telegram (HTML). Чистые функции без БД, их легко тестировать."""
from html import escape

from app.services.schemas import EdgeOut, GraphResult, NodeOut, SearchHit

NOT_FOUND = "Ничего не нашёл. Попробуйте уточнить запрос или переформулировать его."

RELATION_LABELS = {
    "cites": "цитирует",
    "has_topic": "относится к теме",
}
MAX_EDGES = 5
MAX_STARTS = 3
MAX_NAME = 90

def _short(text: str, limit: int = MAX_NAME) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit -1].rstrip() + "..."


def _node_html(node: NodeOut) -> str:
    name = escape(_short(node.name))
    url = node.properties.get("url") or node.properties.get("doi")
    if isinstance(url, str) and url.startswith(("http://", "https://")):
        return f'<a href="{escape(url, quote=True)}">{name}</a>'
    return name


def _source_html(edge: EdgeOut) -> str:
    name = escape(edge.source.name)
    if edge.source.url and edge.source.url.startswith(("http://", "https://")):
        return f'<a href="{escape(edge.source.url, quote=True)}">{name}</a>'
    return name

def _pick_edges(edges: list[EdgeOut], limit: int) -> list[EdgeOut]:
    """Лучшие связи, но по кругу по типам, чтобы цитирования не тонули среди связей с темами."""
    groups: dict[str, list[EdgeOut]] = {}
    for e in edges:
        groups.setdefault(e.type, []).append(e)
    queues = list(groups.values())
    picked: list[EdgeOut] = []
    while len(picked) < limit and any(queues):
        for q in queues:
            if q and len(picked) < limit:
                picked.append(q.pop(0))
    return picked


def format_mini_answer(
    hits: list[SearchHit],
    graph: GraphResult,
    searched_for: list[str] | None = None,
) -> str:
    if not hits or not graph.nodes:
        return NOT_FOUND

    by_id = {n.id: n for n in graph.nodes}
    start_set = set(graph.start_ids)
    starts = [by_id[i] for i in graph.start_ids if i in by_id][:MAX_STARTS]
    edges = _pick_edges(
        [e for e in graph.edges if e.from_id in start_set or e.to_id in start_set],
        MAX_EDGES,
    )

    lines: list[str] = []
    if searched_for:
        lines += [f"<i>Искал:</i> {escape(', '.join(searched_for))}", ""]
    lines.append("<b>Нашёл:</b>")
    lines += [f"• {_node_html(n)}" for n in starts]

    if edges:
        lines += ["", "<b>Связи:</b>"]
        for i, e in enumerate(edges, 1):
            label = escape(RELATION_LABELS.get(e.type, e.type.replace("_", " ")))
            a, b = by_id[e.from_id], by_id[e.to_id]
            lines.append(f"{i}. {_node_html(a)} — {label} → {_node_html(b)}")
            lines.append(f"    источник: {_source_html(e)}")
    else:
        lines += ["", "У найденного пока нет связей в базе."]

    footer = f"В графе вокруг запроса: {len(graph.nodes)} узлов, {len(graph.edges)} связей."
    if graph.truncated:
        footer += " (результат ограничен лимитами)"
    lines += ["", footer]
    return "\n".join(lines)