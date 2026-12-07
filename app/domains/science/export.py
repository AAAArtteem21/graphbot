"""Что показывать в заметках Obsidian для домена science."""
from app.services.schemas import NodeOut

HIDDEN_PROPS = {"abstract"}

def facts(node: NodeOut, lang: str) -> list[str]:
    cited = node.properties.get("cited_by_count")
    if node.type == "paper" and isinstance(cited, int):
        num = f"{cited:,}".replace(",", " ") if lang == "ru" else f"{cited:,}"
        return [f"{'Цитирований' if lang == 'ru' else 'Citations'}: {num}"]
    return []


def blurb(node: NodeOut, lang: str, incoming_total: int) -> str | None:
    """Короткое описание из фактов базы (без LLM). Сейчас только для тем."""
    if node.type != "topic":
        return None
    field = node.properties.get("field")
    if lang == "ru":
        head = f"Тема из области «{field}»." if field else "Тема."
        return f"{head} Связанных статей в этом графе: {incoming_total}."
    head = f"Topic in the field of {field}." if field else "Topic."
    return f"{head} Related papers in this graph: {incoming_total}."


def source_text(node: NodeOut) -> str | None:
    """Текст, из которого можно сделать краткий пересказ."""
    if node.type == "paper":
        return node.properties.get("abstract")
    return None
