"""Health diagnostics and persisted app_settings endpoints."""

from __future__ import annotations

import json
import sys

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import AppSetting
from app.pipeline.binaries import check_ffmpeg_capabilities
from app.schemas import AppSettingsPayload

router = APIRouter(tags=["settings"])

SETTINGS_KEY = "defaults"


@router.get("/api/health")
def health():
    settings = get_settings()
    ff_caps = check_ffmpeg_capabilities()
    has_ytdlp = True
    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        has_ytdlp = False
    has_cv2 = True
    try:
        import cv2  # noqa: F401
    except ImportError:
        has_cv2 = False
    has_whisper = True
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        has_whisper = False

    return {
        "status": "ok",
        "python": sys.version.split()[0],
        "ffmpeg": ff_caps["ffmpeg"],
        "ffprobe": ff_caps["ffprobe"],
        "libass": ff_caps["libass"],
        "libx264": ff_caps["libx264"],
        "aac": ff_caps["aac"],
        "yt_dlp": has_ytdlp,
        "opencv": has_cv2,
        "faster_whisper": has_whisper,
        "whisper_model": settings.whisper_model,
        "gemini_configured": bool(settings.gemini_api_key),
        "gemini_model": settings.gemini_model,
        "max_upload_mb": settings.max_upload_mb,
        "max_duration_sec": settings.max_duration_sec,
        "storage_dir": str(settings.storage_dir),
    }


@router.get("/api/settings", response_model=AppSettingsPayload)
def get_app_settings(db: Session = Depends(get_db)):
    row = db.query(AppSetting).filter(AppSetting.key == SETTINGS_KEY).first()
    if not row:
        return AppSettingsPayload()
    try:
        return AppSettingsPayload(**json.loads(row.value_json))
    except Exception:
        return AppSettingsPayload()


@router.put("/api/settings", response_model=AppSettingsPayload)
def save_app_settings(payload: AppSettingsPayload, db: Session = Depends(get_db)):
    row = db.query(AppSetting).filter(AppSetting.key == SETTINGS_KEY).first()
    serialized = payload.model_dump_json()
    if row:
        row.value_json = serialized
    else:
        db.add(AppSetting(key=SETTINGS_KEY, value_json=serialized))
    db.commit()
    return payload
