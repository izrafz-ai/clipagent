"""ORM-to-Pydantic serialization helpers for ClipAgent API responses."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import ClipCandidate, Export, Project, RenderJob, Source
from app.schemas import CaptionCue, ClipOut, ExportOut, JobOut, ProjectOut, SourceOut


def _safe_json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        val = json.loads(raw)
        return val if isinstance(val, list) else []
    except Exception:
        return []


def serialize_source(src: Source | None, project_id: str) -> SourceOut | None:
    if src is None:
        return None
    return SourceOut(
        id=src.id,
        original_url=src.original_url,
        original_filename=src.original_filename,
        detected_platform=src.detected_platform,
        duration_sec=src.duration_sec,
        width=src.width,
        height=src.height,
        fps=src.fps,
        codec=src.codec,
        audio_codec=src.audio_codec,
        has_audio=src.has_audio,
        file_size_bytes=src.file_size_bytes,
        thumbnail_url=f"/api/media/projects/{project_id}/thumbnail" if src.thumbnail_path else None,
        stream_url=f"/api/media/projects/{project_id}/source" if src.local_path else None,
    )


def serialize_job(job: RenderJob | None) -> JobOut | None:
    if job is None:
        return None
    now = datetime.now(timezone.utc)
    started = job.started_at or job.created_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    ended = job.completed_at or now
    if ended.tzinfo is None:
        ended = ended.replace(tzinfo=timezone.utc)
    elapsed = max(0.0, round((ended - started).total_seconds(), 1))
    return JobOut(
        id=job.id,
        project_id=job.project_id,
        clip_id=job.clip_id,
        job_type=job.job_type,
        status=job.status,
        progress_pct=job.progress_pct,
        current_step=job.current_step,
        step_message=job.step_message,
        logs=_safe_json_list(job.logs_json),
        error_message=job.error_message,
        cancel_requested=job.cancel_requested,
        attempts=job.attempts,
        elapsed_sec=elapsed,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def serialize_export(exp: Export, clip_title: str | None = None, project_title: str | None = None) -> ExportOut:
    return ExportOut(
        id=exp.id,
        project_id=exp.project_id,
        clip_id=exp.clip_id,
        clip_title=clip_title,
        project_title=project_title,
        version=exp.version,
        width=exp.width,
        height=exp.height,
        duration_sec=exp.duration_sec,
        file_size_bytes=exp.file_size_bytes,
        framing_mode=exp.framing_mode,
        caption_style=exp.caption_style,
        captioned_url=f"/api/media/exports/{exp.id}/captioned",
        clean_url=f"/api/media/exports/{exp.id}/clean",
        srt_url=f"/api/media/exports/{exp.id}/srt",
        ass_url=f"/api/media/exports/{exp.id}/ass",
        thumbnail_url=f"/api/media/exports/{exp.id}/thumbnail" if exp.thumbnail_path else None,
        created_at=exp.created_at,
    )


def serialize_clip(clip: ClipCandidate, db: Session) -> ClipOut:
    exports = (
        db.query(Export)
        .filter(Export.clip_id == clip.id)
        .order_by(Export.version.desc())
        .all()
    )
    exp_outs = [serialize_export(e, clip_title=clip.title) for e in exports]
    latest = exp_outs[0] if exp_outs else None
    raw_cues = _safe_json_list(clip.captions_json)
    cues = [CaptionCue(**c) for c in raw_cues if isinstance(c, dict)]

    return ClipOut(
        id=clip.id,
        project_id=clip.project_id,
        rank=clip.rank,
        title=clip.title,
        title_options=[str(t) for t in _safe_json_list(clip.title_options_json)],
        description=clip.description,
        hashtags=[str(h) for h in _safe_json_list(clip.hashtags_json)],
        start_time=clip.start_time,
        end_time=clip.end_time,
        duration_sec=clip.duration_sec,
        overall_score=clip.overall_score,
        hook_score=clip.hook_score,
        flow_score=clip.flow_score,
        value_score=clip.value_score,
        hook_grade=clip.hook_grade,
        flow_grade=clip.flow_grade,
        value_grade=clip.value_grade,
        hook_sentence=clip.hook_sentence,
        reason=clip.reason,
        selected=clip.selected,
        status=clip.status,
        thumbnail_url=f"/api/media/clips/{clip.id}/thumbnail" if clip.thumbnail_path else None,
        captions=cues,
        caption_style=clip.caption_style,
        caption_size=clip.caption_size,
        caption_position_y=clip.caption_position_y,
        framing_mode=clip.framing_mode,
        render_progress_pct=clip.render_progress_pct,
        render_step=clip.render_step,
        render_error=clip.render_error,
        latest_export_id=clip.latest_export_id,
        latest_export=latest,
        exports=exp_outs,
        created_at=clip.created_at,
        updated_at=clip.updated_at,
    )


def serialize_project(project: Project, db: Session) -> ProjectOut:
    clips = db.query(ClipCandidate).filter(ClipCandidate.project_id == project.id).all()
    clip_count = len(clips)
    rendered_count = sum(1 for c in clips if c.status == "rendered" and c.latest_export_id)
    active_job = (
        db.query(RenderJob)
        .filter(RenderJob.project_id == project.id, RenderJob.job_type == "ingest_analyze")
        .order_by(RenderJob.created_at.desc())
        .first()
    )
    return ProjectOut(
        id=project.id,
        title=project.title,
        status=project.status,
        prompt=project.prompt,
        source_type=project.source_type,
        platform=project.platform,
        language=project.language,
        focus_preset=project.focus_preset,
        target_clip_count=project.target_clip_count,
        min_duration_sec=project.min_duration_sec,
        max_duration_sec=project.max_duration_sec,
        framing_mode=project.framing_mode,
        caption_style=project.caption_style,
        rights_confirmed=project.rights_confirmed,
        analysis_mode=project.analysis_mode,
        analysis_model=project.analysis_model,
        error_message=project.error_message,
        clip_count=clip_count,
        rendered_count=rendered_count,
        source=serialize_source(project.source, project.id),
        active_job=serialize_job(active_job),
        created_at=project.created_at,
        updated_at=project.updated_at,
    )
