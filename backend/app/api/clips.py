"""Clip candidate, selection, editing, rendering, re-rendering, and library REST endpoints."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ClipCandidate, Export, Project, RenderJob, TranscriptWord
from app.pipeline.captions import group_words_into_cues
from app.schemas import ClipOut, ExportOut, SelectClipsRequest, UpdateClipRequest
from app.serializers import serialize_clip, serialize_export

router = APIRouter(tags=["clips"])


@router.get("/api/projects/{project_id}/clips", response_model=list[ClipOut])
def list_clips(
    project_id: str,
    sort: str = Query(default="score", pattern="^(score|hook|timestamp)$"),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    q = db.query(ClipCandidate).filter(ClipCandidate.project_id == project_id)
    if sort == "hook":
        q = q.order_by(ClipCandidate.hook_score.desc(), ClipCandidate.overall_score.desc())
    elif sort == "timestamp":
        q = q.order_by(ClipCandidate.start_time.asc())
    else:
        q = q.order_by(ClipCandidate.overall_score.desc(), ClipCandidate.hook_score.desc())
    return [serialize_clip(c, db) for c in q.all()]


@router.post("/api/projects/{project_id}/clips/select")
def select_clips(project_id: str, payload: SelectClipsRequest, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    q = db.query(ClipCandidate).filter(ClipCandidate.project_id == project_id)
    if not payload.select_all:
        if not payload.clip_ids:
            return {"updated": 0}
        q = q.filter(ClipCandidate.id.in_(payload.clip_ids))
    updated = q.update({ClipCandidate.selected: payload.selected}, synchronize_session=False)
    db.commit()
    selected_count = (
        db.query(ClipCandidate)
        .filter(ClipCandidate.project_id == project_id, ClipCandidate.selected.is_(True))
        .count()
    )
    return {"updated": updated, "selected_count": selected_count}


@router.post("/api/projects/{project_id}/render")
def render_selected_clips(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    selected = (
        db.query(ClipCandidate)
        .filter(ClipCandidate.project_id == project_id, ClipCandidate.selected.is_(True))
        .order_by(ClipCandidate.overall_score.desc())
        .all()
    )
    if not selected:
        raise HTTPException(status_code=400, detail="Please tick at least one clip before rendering.")

    queued_ids: list[str] = []
    for clip in selected:
        # Skip if already actively queued/rendering
        existing_active = (
            db.query(RenderJob)
            .filter(
                RenderJob.clip_id == clip.id,
                RenderJob.job_type == "render_clip",
                RenderJob.status.in_(["queued", "running"]),
            )
            .first()
        )
        if existing_active:
            continue
        clip.status = "queued"
        clip.render_progress_pct = 0
        clip.render_step = "Queued"
        clip.render_error = None
        db.add(
            RenderJob(
                project_id=project_id,
                clip_id=clip.id,
                job_type="render_clip",
                status="queued",
                progress_pct=0,
                current_step="Queued",
                step_message=f"Queued to render '{clip.title}'…",
            )
        )
        queued_ids.append(clip.id)
    db.commit()
    return {"queued_count": len(queued_ids), "clip_ids": queued_ids}


@router.get("/api/clips/{clip_id}", response_model=ClipOut)
def get_clip(clip_id: str, db: Session = Depends(get_db)):
    clip = db.query(ClipCandidate).filter(ClipCandidate.id == clip_id).first()
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found.")
    return serialize_clip(clip, db)


@router.patch("/api/clips/{clip_id}", response_model=ClipOut)
def update_clip(clip_id: str, payload: UpdateClipRequest, db: Session = Depends(get_db)):
    clip = db.query(ClipCandidate).filter(ClipCandidate.id == clip_id).first()
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found.")
    project = db.query(Project).filter(Project.id == clip.project_id).first()
    src_dur = project.source.duration_sec if (project and project.source and project.source.duration_sec) else 99999.0

    new_start = payload.start_time if payload.start_time is not None else clip.start_time
    new_end = payload.end_time if payload.end_time is not None else clip.end_time
    if new_end <= new_start + 1.0:
        raise HTTPException(status_code=400, detail="End time must be at least 1 second after start time.")
    if new_end > src_dur + 0.1:
        raise HTTPException(status_code=400, detail="End time exceeds source video duration.")

    trim_changed = (payload.start_time is not None and abs(payload.start_time - clip.start_time) > 0.05) or (
        payload.end_time is not None and abs(payload.end_time - clip.end_time) > 0.05
    )

    clip.start_time = round(new_start, 3)
    clip.end_time = round(new_end, 3)
    clip.duration_sec = round(new_end - new_start, 2)

    if payload.title is not None:
        clip.title = payload.title.strip()[:120] or clip.title
    if payload.title_options is not None:
        clip.title_options_json = json.dumps(payload.title_options[:5])
    if payload.description is not None:
        clip.description = payload.description
    if payload.hashtags is not None:
        clip.hashtags_json = json.dumps(payload.hashtags[:15])
    if payload.selected is not None:
        clip.selected = payload.selected
    if payload.caption_style is not None:
        clip.caption_style = payload.caption_style
    if payload.caption_size is not None:
        clip.caption_size = payload.caption_size
    if payload.caption_position_y is not None:
        clip.caption_position_y = payload.caption_position_y
    if payload.framing_mode is not None:
        clip.framing_mode = payload.framing_mode

    if payload.captions is not None:
        clip.captions_json = json.dumps([c.model_dump() for c in payload.captions])
    elif trim_changed:
        # Regenerate captions from stored word timestamps when trim window changes and user didn't pass custom cues
        words = (
            db.query(TranscriptWord)
            .filter(
                TranscriptWord.project_id == clip.project_id,
                TranscriptWord.end_time >= clip.start_time,
                TranscriptWord.start_time <= clip.end_time,
            )
            .order_by(TranscriptWord.word_index.asc())
            .all()
        )
        word_dicts = [{"word": w.word, "start": w.start_time, "end": w.end_time} for w in words]
        cues = group_words_into_cues(word_dicts, clip.start_time, clip.end_time)
        clip.captions_json = json.dumps(cues)

    db.commit()
    db.refresh(clip)
    return serialize_clip(clip, db)


@router.post("/api/clips/{clip_id}/render", response_model=ClipOut)
def rerender_clip(clip_id: str, db: Session = Depends(get_db)):
    clip = db.query(ClipCandidate).filter(ClipCandidate.id == clip_id).first()
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found.")
    clip.status = "queued"
    clip.render_progress_pct = 0
    clip.render_step = "Queued"
    clip.render_error = None
    db.add(
        RenderJob(
            project_id=clip.project_id,
            clip_id=clip.id,
            job_type="render_clip",
            status="queued",
            progress_pct=0,
            current_step="Queued",
            step_message=f"Queued re-render for '{clip.title}'…",
        )
    )
    db.commit()
    db.refresh(clip)
    return serialize_clip(clip, db)


@router.get("/api/library", response_model=list[ExportOut])
def list_library(db: Session = Depends(get_db)):
    rows = (
        db.query(Export, ClipCandidate.title, Project.title)
        .join(ClipCandidate, Export.clip_id == ClipCandidate.id)
        .join(Project, Export.project_id == Project.id)
        .order_by(Export.created_at.desc())
        .all()
    )
    return [serialize_export(exp, clip_title=c_title, project_title=p_title) for exp, c_title, p_title in rows]
