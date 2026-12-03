from app.services.i18n import detect_lang
from app.services.summarizer import parse_summaries


def test_detect_lang():
    assert detect_lang("механизм внимания") == "ru"
    assert detect_lang("transformer attention") == "en"
    assert detect_lang("BERT модель") == "ru"
    assert detect_lang("123") == "en"


def test_parse_summaries_keeps_only_valid_text_for_known_keys():
    raw = '{"summaries": {"1": "Идея A.", "2": "   ", "9": "лишнее", "3": 5}}'
    assert parse_summaries(raw, {"1", "2", "3"}) == {"1": "Идея A."}


def test_parse_summaries_handles_fences_and_garbage():
    assert parse_summaries('```json\n{"summaries": {"1": "ok"}}\n```', {"1"}) == {"1": "ok"}
    assert parse_summaries("не JSON", {"1"}) == {}
    assert parse_summaries('["1"]', {"1"}) == {}
    assert parse_summaries('{"summaries": []}', {"1"}) == {}


def test_long_summary_is_truncated():
    out = parse_summaries('{"summaries": {"1": "' + "слово " * 200 + '"}}', {"1"})
    assert len(out["1"]) <= 400
