"""Projects REST endpoints: create (URL / upload), list, detail, status, cancel, retry, delete."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Project, RenderJob, Source
from app.schemas import CreateFromUrlRequest, ProjectOut
from app.security import (
    detect_url_source,
    sanitize_filename,
    validate_upload_extension,
    validate_video_url,
)
from app.serializers import serialize_job, serialize_project

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.post("/from-url", response_model=ProjectOut)
def create_project_from_url(payload: CreateFromUrlRequest, db: Session = Depends(get_db)):
    if not payload.rights_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Please confirm that you own this video or have permission to clip it.",
        )
    if payload.min_duration_sec > payload.max_duration_sec:
        raise HTTPException(
            status_code=400,
            detail="Minimum clip duration cannot be greater than maximum clip duration.",
        )
    try:
        safe_url = validate_video_url(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    platform = detect_url_source(safe_url)
    project = Project(
        title=f"Importing from {platform.capitalize()}…",
        status="queued",
        prompt=payload.prompt.strip() or "Turn this video into viral clips for YouTube Shorts.",
        source_type="url",
        platform=payload.platform,
        language=payload.language,
        focus_preset=payload.focus_preset,
        target_clip_count=payload.target_clip_count,
        min_duration_sec=payload.min_duration_sec,
        max_duration_sec=payload.max_duration_sec,
        framing_mode=payload.framing_mode,
        caption_style=payload.caption_style,
        rights_confirmed=payload.rights_confirmed,
    )
    db.add(project)
    db.flush()

    db.add(
        Source(
            project_id=project.id,
            original_url=safe_url,
            detected_platform=platform,
        )
    )
    db.add(
        RenderJob(
            project_id=project.id,
            job_type="ingest_analyze",
            status="queued",
            progress_pct=0,
            current_step="Queued",
            step_message="Queued for download and analysis…",
        )
    )
    db.commit()
    db.refresh(project)
    return serialize_project(project, db)


@router.post("/from-upload", response_model=ProjectOut)
async def create_project_from_upload(
    file: UploadFile = File(...),
    prompt: str = Form(default="Turn this video into viral clips for YouTube Shorts."),
    platform: str = Form(default="YouTube Shorts"),
    language: str = Form(default="Auto"),
    focus_preset: str = Form(default="Viral moments"),
    target_clip_count: int = Form(default=9),
    min_duration_sec: int = Form(default=15),
    max_duration_sec: int = Form(default=60),
    framing_mode: str = Form(default="smart_crop"),
    caption_style: str = Form(default="hormozi"),
    rights_confirmed: bool = Form(default=False),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    if not rights_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Please confirm that you own this video or have permission to clip it.",
        )
    if target_clip_count < 3 or target_clip_count > 16:
        raise HTTPException(status_code=400, detail="Number of clips must be between 3 and 16.")
    if min_duration_sec < 15 or max_duration_sec > 90 or min_duration_sec > max_duration_sec:
        raise HTTPException(
            status_code=400,
            detail="Clip durations must be between 15 and 90 seconds, with min <= max.",
        )

    raw_filename = file.filename or "upload.mp4"
    try:
        ext = validate_upload_extension(raw_filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    safe_name = sanitize_filename(raw_filename, fallback="uploaded_video")
    display_title = Path(raw_filename).stem.replace("_", " ").replace("-", " ").strip()[:120] or "Uploaded Video"

    project = Project(
        title=display_title,
        status="queued",
        prompt=prompt.strip() or "Turn this video into viral clips for YouTube Shorts.",
        source_type="upload",
        platform=platform,
        language=language,
        focus_preset=focus_preset,
        target_clip_count=target_clip_count,
        min_duration_sec=min_duration_sec,
        max_duration_sec=max_duration_sec,
        framing_mode=framing_mode,
        caption_style=caption_style,
        rights_confirmed=rights_confirmed,
    )
    db.add(project)
    db.flush()

    src_dir = settings.project_dir(project.id) / "source"
    src_dir.mkdir(parents=True, exist_ok=True)
    dest_path = src_dir / f"source{ext}"

    total_written = 0
    chunk_size = 4 * 1024 * 1024
    try:
        with dest_path.open("wb") as out_fh:
            while True:
                chunk = await file.read(chunk_size)
                if not chunk:
                    break
                total_written += len(chunk)
                if total_written > settings.max_upload_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds the maximum upload size of {settings.max_upload_mb} MB.",
                    )
                out_fh.write(chunk)
    except HTTPException:
        shutil.rmtree(settings.project_dir(project.id), ignore_errors=True)
        db.rollback()
        raise
    except Exception as exc:
        shutil.rmtree(settings.project_dir(project.id), ignore_errors=True)
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save upload: {exc}") from exc

    if total_written == 0:
        shutil.rmtree(settings.project_dir(project.id), ignore_errors=True)
        db.rollback()
        raise HTTPException(status_code=400, detail="Uploaded video file is empty.")

    db.add(
        Source(
            project_id=project.id,
            original_filename=safe_name,
            detected_platform="upload",
            local_path=str(dest_path),
            file_size_bytes=total_written,
        )
    )
    db.add(
        RenderJob(
            project_id=project.id,
            job_type="ingest_analyze",
            status="queued",
            progress_pct=0,
            current_step="Queued",
            step_message="Upload complete — queued for processing…",
        )
    )
    db.commit()
    db.refresh(project)
    return serialize_project(project, db)


@router.get("", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    projects = db.query(Project).order_by(Project.created_at.desc()).all()
    return [serialize_project(p, db) for p in projects]


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    return serialize_project(project, db)


@router.get("/{project_id}/status")
def get_project_status(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    ingest_job = (
        db.query(RenderJob)
        .filter(RenderJob.project_id == project_id, RenderJob.job_type == "ingest_analyze")
        .order_by(RenderJob.created_at.desc())
        .first()
    )
    render_jobs = (
        db.query(RenderJob)
        .filter(RenderJob.project_id == project_id, RenderJob.job_type == "render_clip")
        .order_by(RenderJob.created_at.desc())
        .all()
    )
    return {
        "project_id": project.id,
        "status": project.status,
        "analysis_mode": project.analysis_mode,
        "analysis_model": project.analysis_model,
        "error_message": project.error_message,
        "active_job": serialize_job(ingest_job),
        "render_jobs": [serialize_job(j) for j in render_jobs],
    }


@router.post("/{project_id}/cancel")
def cancel_project(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    jobs = (
        db.query(RenderJob)
        .filter(RenderJob.project_id == project_id, RenderJob.status.in_(["queued", "running"]))
        .all()
    )
    for j in jobs:
        j.cancel_requested = True
        if j.status == "queued":
            j.status = "cancelled"
            j.current_step = "Cancelled"
            j.step_message = "Cancelled before starting."
    if jobs and project.status in {"queued", "processing"}:
        project.status = "cancelled"
    db.commit()
    return {"cancelled_jobs": len(jobs)}


@router.post("/{project_id}/retry", response_model=ProjectOut)
def retry_project(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    project.status = "queued"
    project.error_message = None
    db.add(
        RenderJob(
            project_id=project.id,
            job_type="ingest_analyze",
            status="queued",
            progress_pct=0,
            current_step="Queued",
            step_message="Retrying processing pipeline…",
        )
    )
    db.commit()
    db.refresh(project)
    return serialize_project(project, db)


@router.delete("/{project_id}")
def delete_project(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    settings = get_settings()
    pdir = settings.project_dir(project_id)
    db.delete(project)
    db.commit()
    if pdir.exists():
        shutil.rmtree(pdir, ignore_errors=True)
    return {"deleted": True, "project_id": project_id}
