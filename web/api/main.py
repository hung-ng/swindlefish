"""FastAPI application for the swindlefish research frontend."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from web.api.deps import lifespan
from web.api.routes import analysis, games, import_, runs

app = FastAPI(title="swindlefish research frontend", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(import_.router)
app.include_router(games.router)
app.include_router(analysis.router)
app.include_router(runs.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    """Report whether the HTTP service is running."""
    return {"status": "ok"}
