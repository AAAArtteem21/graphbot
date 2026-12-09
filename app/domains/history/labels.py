RELATION_LABELS = {
    "part_of": {"ru": "входит в", "en": "part of"},
    "followed_by": {"ru": "после этого", "en": "followed by"},
    "participant": {"ru": "с участием", "en": "with participant"},
    "location": {"ru": "место", "en": "location"},
    "caused_by": {"ru": "вызвано", "en": "caused by"},
}

RELATION_HEADINGS = {
    ("part_of", False): {"ru": "Входит в", "en": "Part of"},
    ("part_of", True): {"ru": "Включает", "en": "Includes"},
    ("followed_by", False): {"ru": "Затем", "en": "Followed by"},
    ("followed_by", True): {"ru": "Предшествующее", "en": "Preceded by"},
    ("participant", False): {"ru": "Участники", "en": "Participants"},
    ("participant", True): {"ru": "Участвовал в", "en": "Took part in"},
    ("location", False): {"ru": "Место", "en": "Location"},
    ("location", True): {"ru": "События здесь", "en": "Events here"},
    ("caused_by", False): {"ru": "Причины", "en": "Caused by"},
    ("caused_by", True): {"ru": "Последствия", "en": "Led to"},
}

EXAMPLE_QUERY = "French Revolution"
ABOUT = {
    "ru": "База демо-историческая (Wikidata): события, умершие исторические деятели, места и государства.",
    "en": "Demo history database (Wikidata): events, deceased historical figures, places and states.",
}
TITLE = {"ru": "История", "en": "History"}
