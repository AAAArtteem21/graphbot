from fastapi import FastAPI

app = FastAPI(title="graphbot")

@app.get("/health")
async def health():
    return {"status": "ok"}
