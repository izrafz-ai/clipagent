"""Media streaming with HTTP Range support, thumbnails, single downloads, and ZIP export."""

from __future__ import annotations

import io
import json
import mimetypes
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ClipCandidate, Export, Project
from app.security import sanitize_filename

router = APIRouter(tags=["media"])


def _stream_file_with_range(request: Request, file_path: Path, media_type: str | None = None):
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Media file not found.")
    file_size = file_path.stat().st_size
    content_type = media_type or mimetypes.guess_type(str(file_path))[0] or "video/mp4"
    range_header = request.headers.get("range")

    if not range_header:
        return FileResponse(
            file_path,
            media_type=content_type,
            headers={"Accept-Ranges": "bytes"},
        )

    # Parse "bytes=start-end"
    try:
        unit, range_spec = range_header.strip().split("=", 1)
        if unit.lower() != "bytes":
            raise ValueError("Unsupported range unit")
        start_str, end_str = range_spec.split("-", 1)
        start = int(start_str) if start_str else 0
        end = int(end_str) if end_str else file_size - 1
        start = max(0, min(start, file_size - 1))
        end = max(start, min(end, file_size - 1))
    except Exception:
        raise HTTPException(status_code=416, detail="Invalid Range header.")

    chunk_len = end - start + 1

    def _iter_file(path: Path, offset: int, length: int, buf_size: int = 1024 * 1024):
        remaining = length
        with path.open("rb") as fh:
            fh.seek(offset)
            while remaining > 0:
                data = fh.read(min(buf_size, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    return StreamingResponse(
        _iter_file(file_path, start, chunk_len),
        status_code=206,
        media_type=content_type,
        headers={
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(chunk_len),
        },
    )


@router.get("/api/media/projects/{project_id}/source")
def stream_source_video(project_id: str, request: Request, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project or not project.source or not project.source.local_path:
        raise HTTPException(status_code=404, detail="Source video not available.")
    return _stream_file_with_range(request, Path(project.source.local_path))


@router.get("/api/media/projects/{project_id}/thumbnail")
def get_source_thumbnail(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project or not project.source or not project.source.thumbnail_path:
        raise HTTPException(status_code=404, detail="Source thumbnail not available.")
    path = Path(project.source.thumbnail_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Source thumbnail missing on disk.")
    return FileResponse(path, media_type="image/jpeg")


@router.get("/api/media/clips/{clip_id}/thumbnail")
def get_clip_thumbnail(clip_id: str, db: Session = Depends(get_db)):
    clip = db.query(ClipCandidate).filter(ClipCandidate.id == clip_id).first()
    if not clip or not clip.thumbnail_path:
        raise HTTPException(status_code=404, detail="Clip thumbnail not available.")
    path = Path(clip.thumbnail_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Clip thumbnail missing on disk.")
    return FileResponse(path, media_type="image/jpeg")


@router.get("/api/media/exports/{export_id}/{kind}")
def get_export_file(
    export_id: str,
    kind: str,
    request: Request,
    download: bool = False,
    db: Session = Depends(get_db),
):
    exp = db.query(Export).filter(Export.id == export_id).first()
    if not exp:
        raise HTTPException(status_code=404, detail="Export not found.")
    clip = db.query(ClipCandidate).filter(ClipCandidate.id == exp.clip_id).first()
    stem = sanitize_filename(clip.title if clip else exp.clip_id, fallback="clip").rsplit(".", 1)[0]

    mapping = {
        "captioned": (exp.captioned_mp4_path, "video/mp4", f"{stem}_v{exp.version}_captioned.mp4"),
        "clean": (exp.clean_mp4_path, "video/mp4", f"{stem}_v{exp.version}_clean.mp4"),
        "srt": (exp.srt_path, "application/x-subrip", f"{stem}_v{exp.version}.srt"),
        "ass": (exp.ass_path, "text/plain; charset=utf-8", f"{stem}_v{exp.version}.ass"),
        "thumbnail": (exp.thumbnail_path or "", "image/jpeg", f"{stem}_v{exp.version}.jpg"),
    }
    if kind not in mapping:
        raise HTTPException(status_code=400, detail="Unsupported export asset kind.")
    raw_path, mime, filename = mapping[kind]
    path = Path(raw_path)
    if not raw_path or not path.exists():
        raise HTTPException(status_code=404, detail=f"Export '{kind}' file not found on disk.")

    if kind in {"captioned", "clean"} and not download:
        return _stream_file_with_range(request, path, media_type=mime)

    return FileResponse(path, media_type=mime, filename=filename)


@router.get("/api/projects/{project_id}/download-zip")
def download_project_zip(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    clips = (
        db.query(ClipCandidate)
        .filter(ClipCandidate.project_id == project_id, ClipCandidate.latest_export_id.isnot(None))
        .order_by(ClipCandidate.rank.asc())
        .all()
    )
    if not clips:
        raise HTTPException(status_code=400, detail="No rendered clips available yet. Render selected clips first.")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        for clip in clips:
            exp = db.query(Export).filter(Export.id == clip.latest_export_id).first()
            if not exp:
                continue
            folder = f"{clip.rank:02d}_{sanitize_filename(clip.title, fallback='clip').rsplit('.', 1)[0]}"
            for src_path, name in (
                (exp.captioned_mp4_path, f"{folder}_v{exp.version}_captioned.mp4"),
                (exp.clean_mp4_path, f"{folder}_v{exp.version}_clean.mp4"),
                (exp.srt_path, f"{folder}_v{exp.version}.srt"),
            ):
                p = Path(src_path)
                if p.exists():
                    zf.write(p, arcname=f"{folder}/{name}")
            meta = {
                "title": clip.title,
                "title_options": json.loads(clip.title_options_json or "[]"),
                "description": clip.description,
                "hashtags": json.loads(clip.hashtags_json or "[]"),
                "score": clip.overall_score,
                "grades": {"hook": clip.hook_grade, "flow": clip.flow_grade, "value": clip.value_grade},
                "start_time": clip.start_time,
                "end_time": clip.end_time,
            }
            zf.writestr(f"{folder}/metadata.json", json.dumps(meta, indent=2))

    buf.seek(0)
    zip_name = f"{sanitize_filename(project.title, fallback='clipagent_clips').rsplit('.', 1)[0]}_clips.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_name}"'},
    )
