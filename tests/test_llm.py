import logging

import httpx

from app.services import llm, parser


def test_parser_keeps_only_relations_allowed_by_domain():
    parsed = parser.parse_llm_json(
        '{"search_terms":["a book"],"relation_types":["written_by","unknown"],"depth":2}',
        {"written_by"},
    )

    assert parsed is not None
    assert parsed.relation_types == ["written_by"]
    assert parsed.depth == 2


async def test_complete_json_reads_gemini_candidates(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '{"search_terms":["attention"]}'}]}}]}

    class Client:
        def __init__(self, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def post(self, url, *, headers, json):
            return Response()

    monkeypatch.setattr(llm, "llm_enabled", lambda: True)
    monkeypatch.setattr(llm.settings, "llm_model", "test-model")
    monkeypatch.setattr(llm.httpx, "AsyncClient", Client)

    assert await llm.complete_json("system", "механизм внимания") == '{"search_terms":["attention"]}'


async def test_parse_query_logs_llm_error_type(monkeypatch, caplog):
    async def fail(*args):
        raise httpx.ReadTimeout("request timed out")

    monkeypatch.setattr(parser, "llm_enabled", lambda: True)
    monkeypatch.setattr(parser, "complete_json", fail)

    with caplog.at_level(logging.WARNING, logger="app.services.parser"):
        parsed = await parser.parse_query("unique timeout logging check", "science")

    assert parsed is None
    assert "LLM call failed (ReadTimeout)" in caplog.text
