import re

_CYR = re.compile(r"[а-яёіїєґ]", re.I)
_LAT = re.compile(r"[a-z]", re.I)


def detect_lang(text: str) -> str:
    """'ru', если кириллицы в запросе больше, чем латиницы, иначе 'en'."""
    return "ru" if len(_CYR.findall(text)) > len(_LAT.findall(text)) else "en"


LABELS = {
    "ru": {
        "summary": "Кратко",
        "ai_note": "Краткий пересказ аннотации, сделан автоматически.",
        "abstract": "Из аннотации (оригинал, на английском)",
        "year": "Год",
        "link": "Ссылка",
        "source": "источник",
        "more": "…и ещё {n}",
        "rel_cites_out": "Цитирует",
        "rel_cites_in": "Цитируется в",
        "rel_has_topic_out": "Темы",
        "rel_has_topic_in": "Статьи по теме",
        "index_created": "Создано: {date}. Узлов: {nodes}, связей: {edges}.",
        "index_found": "Найденное по запросу",
        "index_top": "Самое важное",
    },
    "en": {
        "summary": "Summary",
        "ai_note": "Condensed from the abstract automatically.",
        "abstract": "From the abstract",
        "year": "Year",
        "link": "Link",
        "source": "source",
        "more": "…and {n} more",
        "rel_cites_out": "Cites",
        "rel_cites_in": "Cited by",
        "rel_has_topic_out": "Topics",
        "rel_has_topic_in": "Papers on this topic",
        "index_created": "Created: {date}. Nodes: {nodes}, links: {edges}.",
        "index_found": "Found for your query",
        "index_top": "Most important",
    },
}


def t(lang: str, key: str, **kwargs) -> str:
    return LABELS.get(lang, LABELS["en"])[key].format(**kwargs)


def rel_title(lang: str, type_: str, incoming: bool) -> str:
    key = f"rel_{type_}_{'in' if incoming else 'out'}"
    labels = LABELS.get(lang, LABELS["en"])
    return labels.get(key) or (f"← {type_}" if incoming else type_)
