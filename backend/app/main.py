"""FastAPI entry point for ClipAgent."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import clips, media, projects, settings
from app.config import get_settings
from app.database import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    cfg = get_settings()
    app = FastAPI(
        title="ClipAgent API",
        version="0.1.0",
        description="Local AI video-clipping backend powered by FFmpeg, faster-whisper, OpenCV, and Gemini API.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins) + ["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(settings.router)
    app.include_router(projects.router)
    app.include_router(clips.router)
    app.include_router(media.router)
    return app


app = create_app()
