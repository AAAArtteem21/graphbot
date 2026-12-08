"""Что показывать в заметках Obsidian для домена history."""
from app.services.schemas import NodeOut

HIDDEN_PROPS = {"description"}


def _year(y: int, lang: str) -> str:
    if y < 0:
        return f"{abs(y)} до н. э." if lang == "ru" else f"{abs(y)} BCE"
    return str(y)


def facts(node: NodeOut, lang: str) -> list[str]:
    """Для событий нашей эры год уже выводит ядро (из date_from): здесь остальное."""
    ru = lang == "ru"
    year, end = node.properties.get("year"), node.properties.get("year_end")
    out: list[str] = []
    if node.type == "person":
        if isinstance(year, int) or isinstance(end, int):
            a = _year(year, lang) if isinstance(year, int) else "?"
            b = _year(end, lang) if isinstance(end, int) else "?"
            out.append(f"{'Годы жизни' if ru else 'Lived'}: {a} \u2013 {b}")
    elif node.type == "event":
        if isinstance(year, int) and node.date_from is None:
            out.append(f"{'Год' if ru else 'Year'}: {_year(year, lang)}")
        if isinstance(end, int) and end != year:
            out.append(f"{'Окончание' if ru else 'Ended'}: {_year(end, lang)}")
    return out


def blurb(node: NodeOut, lang: str, incoming_total: int) -> str | None:
    """Короткое описание из Wikidata (на английском)."""
    desc = node.properties.get("description")
    if not isinstance(desc, str) or not desc.strip():
        return None
    desc = desc.strip()
    return desc[:1].upper() + desc[1:]


def source_text(node: NodeOut) -> str | None:
    return None
