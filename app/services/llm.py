"""Тонкий клиент LLM (Gemini REST через httpx). Чтобы сменить провайдера,
достаточно переписать complete_json: остальной код о провайдере не знает."""
import httpx

from app.core.config import settings

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMUnavailable(Exception):
    pass


def llm_enabled() -> bool:
    return bool(settings.llm_api_key and settings.llm_model)


async def complete_json(system: str, user: str, timeout: float | None = None) -> str:
    """Возвращает сырой текст оответа модели (ожидается JSON)."""
    if not llm_enabled():
        raise LLMUnavailable("LLM_API_KEY / LLM_MODEL are not set")

    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
    }
    async with httpx.AsyncClient(timeout=timeout or settings.llm_timeout) as client:
        resp = await client.post(
            GEMINI_URL.format(model=settings.llm_model),
            headers={"x-goog-api-key": settings.llm_api_key},
            json=body,
        )
    resp.raise_for_status()
    data = resp.json()
    try:
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)
    except (KeyError, IndexError, TypeError) as e:
        raise LLMUnavailable("unexpected response shape from Gemini") from e
