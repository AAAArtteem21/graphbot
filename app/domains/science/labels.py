RELATION_LABELS = {
    "cites": {"ru": "цитирует", "en": "cites"},
    "has_topic": {"ru": "относится к теме", "en": "has topic"},
}

RELATION_HEADINGS = {
    ("cites", False): {"ru": "Цитирует", "en": "Cites"},
    ("cites", True): {"ru": "Цитируется в", "en": "Cited by"},
    ("has_topic", False): {"ru": "Темы", "en": "Topics"},
    ("has_topic", True): {"ru": "Статьи по теме", "en": "Papers on this topic"},
}

EXAMPLE_QUERY = "transformer attention"
ABOUT = {
    "ru": "База демо-научная (OpenAlex).",
    "en": "Demo science database (OpenAlex).",
}
TITLE = {"ru": "Наука", "en": "Science"}