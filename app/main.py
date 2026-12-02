from fastapi import FastAPI
from app.core.config import settings

app = FastAPI(title="graphbot")

@app.get("/health")
async def health():
    return {"status": "ok"}


if settings.debug:
    from app.api.debug import router as debug_router
    app.include_router(debug_router)