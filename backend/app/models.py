"""SQLAlchemy ORM models for ClipAgent (8 tables)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return uuid.uuid4().hex


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(255), default="Untitled Video")
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    prompt: Mapped[str] = mapped_column(Text, default="Turn this video into viral clips for YouTube Shorts.")
    source_type: Mapped[str] = mapped_column(String(16))  # "url" | "upload"
    platform: Mapped[str] = mapped_column(String(64), default="YouTube Shorts")
    language: Mapped[str] = mapped_column(String(32), default="Auto")
    focus_preset: Mapped[str] = mapped_column(String(64), default="Viral moments")
    target_clip_count: Mapped[int] = mapped_column(Integer, default=9)
    min_duration_sec: Mapped[int] = mapped_column(Integer, default=15)
    max_duration_sec: Mapped[int] = mapped_column(Integer, default=60)
    framing_mode: Mapped[str] = mapped_column(String(32), default="smart_crop")
    caption_style: Mapped[str] = mapped_column(String(32), default="hormozi")
    rights_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    analysis_mode: Mapped[str | None] = mapped_column(String(32), nullable=True)  # "gemini" | "heuristic"
    analysis_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    source: Mapped["Source | None"] = relationship(
        back_populates="project", uselist=False, cascade="all, delete-orphan"
    )
    segments: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    words: Mapped[list["TranscriptWord"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    clips: Mapped[list["ClipCandidate"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    jobs: Mapped[list["RenderJob"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    exports: Mapped[list["Export"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE"), unique=True, index=True
    )
    original_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    detected_platform: Mapped[str | None] = mapped_column(String(32), nullable=True)  # youtube|twitch|direct|upload
    local_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fps: Mapped[float | None] = mapped_column(Float, nullable=True)
    codec: Mapped[str | None] = mapped_column(String(64), nullable=True)
    audio_codec: Mapped[str | None] = mapped_column(String(64), nullable=True)
    has_audio: Mapped[bool] = mapped_column(Boolean, default=True)
    file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    signals_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    project: Mapped[Project] = relationship(back_populates="source")


class TranscriptSegment(Base):
    __tablename__ = "transcript_segments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    segment_index: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[float] = mapped_column(Float)
    end_time: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(32), nullable=True)

    project: Mapped[Project] = relationship(back_populates="segments")
    words: Mapped[list["TranscriptWord"]] = relationship(
        back_populates="segment", cascade="all, delete-orphan"
    )


class TranscriptWord(Base):
    __tablename__ = "transcript_words"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    segment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("transcript_segments.id", ondelete="CASCADE"), index=True
    )
    word_index: Mapped[int] = mapped_column(Integer)
    word: Mapped[str] = mapped_column(String(128))
    start_time: Mapped[float] = mapped_column(Float)
    end_time: Mapped[float] = mapped_column(Float)
    probability: Mapped[float] = mapped_column(Float, default=1.0)

    project: Mapped[Project] = relationship(back_populates="words")
    segment: Mapped[TranscriptSegment] = relationship(back_populates="words")


class ClipCandidate(Base):
    __tablename__ = "clip_candidates"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    rank: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(255))
    title_options_json: Mapped[str] = mapped_column(Text, default="[]")
    description: Mapped[str] = mapped_column(Text, default="")
    hashtags_json: Mapped[str] = mapped_column(Text, default="[]")
    start_time: Mapped[float] = mapped_column(Float)
    end_time: Mapped[float] = mapped_column(Float)
    duration_sec: Mapped[float] = mapped_column(Float)
    overall_score: Mapped[int] = mapped_column(Integer, default=70)
    hook_score: Mapped[int] = mapped_column(Integer, default=70)
    flow_score: Mapped[int] = mapped_column(Integer, default=70)
    value_score: Mapped[int] = mapped_column(Integer, default=70)
    hook_grade: Mapped[str] = mapped_column(String(4), default="B")
    flow_grade: Mapped[str] = mapped_column(String(4), default="B")
    value_grade: Mapped[str] = mapped_column(String(4), default="B")
    hook_sentence: Mapped[str] = mapped_column(Text, default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="candidate", index=True)
    thumbnail_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    captions_json: Mapped[str] = mapped_column(Text, default="[]")
    caption_style: Mapped[str] = mapped_column(String(32), default="hormozi")
    caption_size: Mapped[int] = mapped_column(Integer, default=72)
    caption_position_y: Mapped[int] = mapped_column(Integer, default=280)
    framing_mode: Mapped[str] = mapped_column(String(32), default="smart_crop")
    render_progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    render_step: Mapped[str | None] = mapped_column(String(128), nullable=True)
    render_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    latest_export_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    project: Mapped[Project] = relationship(back_populates="clips")
    exports: Mapped[list["Export"]] = relationship(
        back_populates="clip", cascade="all, delete-orphan"
    )


class RenderJob(Base):
    __tablename__ = "render_jobs"
    __table_args__ = (Index("ix_render_jobs_status_created", "status", "created_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    clip_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("clip_candidates.id", ondelete="CASCADE"), nullable=True, index=True
    )
    job_type: Mapped[str] = mapped_column(String(32))  # "ingest_analyze" | "render_clip"
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    current_step: Mapped[str] = mapped_column(String(64), default="Queued")
    step_message: Mapped[str] = mapped_column(Text, default="Waiting for worker…")
    logs_json: Mapped[str] = mapped_column(Text, default="[]")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    project: Mapped[Project] = relationship(back_populates="jobs")


class Export(Base):
    __tablename__ = "exports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    clip_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("clip_candidates.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer, default=1)
    captioned_mp4_path: Mapped[str] = mapped_column(Text)
    clean_mp4_path: Mapped[str] = mapped_column(Text)
    ass_path: Mapped[str] = mapped_column(Text)
    srt_path: Mapped[str] = mapped_column(Text)
    thumbnail_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    width: Mapped[int] = mapped_column(Integer, default=1080)
    height: Mapped[int] = mapped_column(Integer, default=1920)
    duration_sec: Mapped[float] = mapped_column(Float)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    framing_mode: Mapped[str] = mapped_column(String(32), default="smart_crop")
    caption_style: Mapped[str] = mapped_column(String(32), default="hormozi")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    project: Mapped[Project] = relationship(back_populates="exports")
    clip: Mapped[ClipCandidate] = relationship(back_populates="exports")


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
