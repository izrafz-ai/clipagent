"""Pydantic v2 API request and response schemas for ClipAgent."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

FramingMode = Literal["smart_crop", "center_crop", "blur_fit"]
CaptionStyle = Literal["hormozi", "minimal_white", "karaoke"]


class CreateFromUrlRequest(BaseModel):
    url: str = Field(min_length=4, max_length=2048)
    prompt: str = Field(default="Turn this video into viral clips for YouTube Shorts.")
    platform: str = Field(default="YouTube Shorts")
    language: str = Field(default="Auto")
    focus_preset: str = Field(default="Viral moments")
    target_clip_count: int = Field(default=9, ge=3, le=16)
    min_duration_sec: int = Field(default=15, ge=15, le=90)
    max_duration_sec: int = Field(default=60, ge=15, le=90)
    framing_mode: FramingMode = "smart_crop"
    caption_style: CaptionStyle = "hormozi"
    rights_confirmed: bool = True


class SelectClipsRequest(BaseModel):
    clip_ids: Optional[list[str]] = None
    selected: bool = True
    select_all: bool = False


class CaptionCue(BaseModel):
    start: float
    end: float
    text: str
    words: list[dict] = Field(default_factory=list)


class UpdateClipRequest(BaseModel):
    title: Optional[str] = None
    title_options: Optional[list[str]] = None
    description: Optional[str] = None
    hashtags: Optional[list[str]] = None
    start_time: Optional[float] = Field(default=None, ge=0.0)
    end_time: Optional[float] = Field(default=None, gt=0.0)
    selected: Optional[bool] = None
    captions: Optional[list[CaptionCue]] = None
    caption_style: Optional[CaptionStyle] = None
    caption_size: Optional[int] = Field(default=None, ge=36, le=120)
    caption_position_y: Optional[int] = Field(default=None, ge=80, le=900)
    framing_mode: Optional[FramingMode] = None


class SourceOut(BaseModel):
    id: str
    original_url: Optional[str] = None
    original_filename: Optional[str] = None
    detected_platform: Optional[str] = None
    duration_sec: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[float] = None
    codec: Optional[str] = None
    audio_codec: Optional[str] = None
    has_audio: bool = True
    file_size_bytes: Optional[int] = None
    thumbnail_url: Optional[str] = None
    stream_url: Optional[str] = None


class JobOut(BaseModel):
    id: str
    project_id: str
    clip_id: Optional[str] = None
    job_type: str
    status: str
    progress_pct: int
    current_step: str
    step_message: str
    logs: list[str]
    error_message: Optional[str] = None
    cancel_requested: bool = False
    attempts: int = 0
    elapsed_sec: float = 0.0
    created_at: datetime
    updated_at: datetime


class ExportOut(BaseModel):
    id: str
    project_id: str
    clip_id: str
    clip_title: Optional[str] = None
    project_title: Optional[str] = None
    version: int
    width: int
    height: int
    duration_sec: float
    file_size_bytes: int
    framing_mode: str
    caption_style: str
    captioned_url: str
    clean_url: str
    srt_url: str
    ass_url: str
    thumbnail_url: Optional[str] = None
    created_at: datetime


class ClipOut(BaseModel):
    id: str
    project_id: str
    rank: int
    title: str
    title_options: list[str]
    description: str
    hashtags: list[str]
    start_time: float
    end_time: float
    duration_sec: float
    overall_score: int
    hook_score: int
    flow_score: int
    value_score: int
    hook_grade: str
    flow_grade: str
    value_grade: str
    hook_sentence: str
    reason: str
    selected: bool
    status: str
    thumbnail_url: Optional[str] = None
    captions: list[CaptionCue]
    caption_style: str
    caption_size: int
    caption_position_y: int
    framing_mode: str
    render_progress_pct: int = 0
    render_step: Optional[str] = None
    render_error: Optional[str] = None
    latest_export_id: Optional[str] = None
    latest_export: Optional[ExportOut] = None
    exports: list[ExportOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ProjectOut(BaseModel):
    id: str
    title: str
    status: str
    prompt: str
    source_type: str
    platform: str
    language: str
    focus_preset: str
    target_clip_count: int
    min_duration_sec: int
    max_duration_sec: int
    framing_mode: str
    caption_style: str
    rights_confirmed: bool
    analysis_mode: Optional[str] = None
    analysis_model: Optional[str] = None
    error_message: Optional[str] = None
    clip_count: int = 0
    rendered_count: int = 0
    source: Optional[SourceOut] = None
    active_job: Optional[JobOut] = None
    created_at: datetime
    updated_at: datetime


class AppSettingsPayload(BaseModel):
    default_platform: str = "YouTube Shorts"
    default_language: str = "Auto"
    default_focus_preset: str = "Viral moments"
    default_clip_count: int = Field(default=9, ge=3, le=16)
    default_min_duration_sec: int = Field(default=15, ge=15, le=90)
    default_max_duration_sec: int = Field(default=60, ge=15, le=90)
    default_framing_mode: FramingMode = "smart_crop"
    default_caption_style: CaptionStyle = "hormozi"
    default_caption_size: int = Field(default=72, ge=36, le=120)
    default_caption_position_y: int = Field(default=280, ge=80, le=900)
    auto_delete_audio_wav: bool = True
    auto_delete_source_when_done: bool = False
