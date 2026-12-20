"""Standalone SQLite-polling background worker for ClipAgent (zero Redis required)."""

from __future__ import annotations

import json
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_session_factory, init_db
from app.models import (
    AppSetting,
    ClipCandidate,
    Export,
    Project,
    RenderJob,
    Source,
    TranscriptSegment,
    TranscriptWord,
)
from app.pipeline.audio_signals import extract_all_signals, extract_wav_16k
from app.pipeline.captions import group_words_into_cues
from app.pipeline.clipping import detect_clips_with_gemini
from app.pipeline.ingest import (
    CancelledError,
    cleanup_partial_downloads,
    cleanup_temp_file,
    download_url,
    generate_thumbnail,
    probe_video,
)
from app.pipeline.render import render_clip
from app.pipeline.transcribe import transcribe_audio

_STOP_REQUESTED = False


def _handle_stop(_signum, _frame) -> None:
    global _STOP_REQUESTED
    _STOP_REQUESTED = True


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _append_log(db: Session, job: RenderJob, message: str) -> None:
    ts = _utcnow().strftime("%H:%M:%S")
    try:
        logs = json.loads(job.logs_json or "[]")
    except Exception:
        logs = []
    logs.append(f"[{ts}] {message}")
    job.logs_json = json.dumps(logs[-150:])
    db.commit()


def _update_job(
    db: Session,
    job: RenderJob,
    *,
    progress: int | None = None,
    step: str | None = None,
    message: str | None = None,
    log: bool = False,
) -> None:
    if progress is not None:
        job.progress_pct = max(0, min(100, int(progress)))
    if step is not None:
        job.current_step = step
    if message is not None:
        job.step_message = message
    job.updated_at = _utcnow()
    if log and message:
        _append_log(db, job, message)
    else:
        db.commit()


def _load_cleanup_prefs(db: Session) -> tuple[bool, bool]:
    """Return (auto_delete_audio_wav, auto_delete_source_when_done) from app_settings."""
    row = db.query(AppSetting).filter(AppSetting.key == "defaults").first()
    if not row:
        return True, False
    try:
        data = json.loads(row.value_json or "{}")
    except Exception:
        return True, False
    return bool(data.get("auto_delete_audio_wav", True)), bool(data.get("auto_delete_source_when_done", False))


def _is_cancelled(job_id: str) -> bool:
    SessionLocal = get_session_factory()
    with SessionLocal() as check_db:
        row = check_db.query(RenderJob.cancel_requested).filter(RenderJob.id == job_id).first()
        return bool(row and row[0])


def _process_ingest_analyze(db: Session, job: RenderJob) -> None:
    settings = get_settings()
    project = db.query(Project).filter(Project.id == job.project_id).first()
    if not project or not project.source:
        raise RuntimeError("Project or source record missing.")
    source: Source = project.source
    pdir = settings.project_dir(project.id)
    src_dir = pdir / "source"
    previews_dir = pdir / "previews"
    src_dir.mkdir(parents=True, exist_ok=True)
    previews_dir.mkdir(parents=True, exist_ok=True)

    project.status = "processing"
    project.error_message = None
    db.commit()

    cancel_check = lambda: _is_cancelled(job.id)

    # 1. Ingest (download URL or verify uploaded file)
    if project.source_type == "url":
        _update_job(db, job, progress=8, step="Downloading", message=f"Fetching video from {source.detected_platform}…", log=True)
        local_path, dl_title, platform = download_url(
            source.original_url or "",
            src_dir,
            max_duration_sec=settings.max_duration_sec,
            max_size_bytes=settings.max_upload_bytes,
            cancel_check=cancel_check,
            log_fn=lambda ln: _append_log(db, job, ln),
        )
        source.local_path = str(local_path)
        source.detected_platform = platform
        if (
            project.title in {"", "Untitled Video"}
            or project.title.startswith("http")
            or project.title.startswith("Importing from")
        ):
            project.title = dl_title
        db.commit()
    else:
        _update_job(db, job, progress=10, step="Downloading", message="Reading uploaded video metadata…", log=True)
        if not source.local_path or not Path(source.local_path).exists():
            raise RuntimeError("Uploaded source file could not be found on disk.")
        local_path = Path(source.local_path)

    if cancel_check():
        raise CancelledError("Job cancelled by user.")

    # 2. Metadata & source thumbnail
    meta = probe_video(local_path)
    if meta.duration_sec > settings.max_duration_sec:
        raise RuntimeError(
            f"Video duration ({int(meta.duration_sec)}s) exceeds MAX_DURATION_SEC ({settings.max_duration_sec}s)."
        )
    source.duration_sec = meta.duration_sec
    source.width = meta.width
    source.height = meta.height
    source.fps = meta.fps
    source.codec = meta.codec
    source.audio_codec = meta.audio_codec
    source.has_audio = meta.has_audio
    source.file_size_bytes = meta.file_size_bytes

    src_thumb = src_dir / "source_thumb.jpg"
    generate_thumbnail(local_path, src_thumb, timestamp_sec=min(2.0, meta.duration_sec * 0.15))
    source.thumbnail_path = str(src_thumb)
    db.commit()

    if not meta.has_audio:
        raise RuntimeError(
            "This video has no audio track. ClipAgent needs spoken audio to transcribe and find viral clips."
        )

    # 3. Extract 16 kHz mono WAV + signals
    _update_job(db, job, progress=20, step="Extracting audio", message="Extracting 16 kHz mono audio & analyzing loudness/silences…", log=True)
    wav_path = src_dir / "audio_16k.wav"
    extract_wav_16k(local_path, wav_path, cancel_check=cancel_check)
    source.audio_path = str(wav_path)
    db.commit()

    signals = extract_all_signals(local_path, wav_path, cancel_check=cancel_check)
    source.signals_json = json.dumps(signals)
    _append_log(
        db,
        job,
        f"Detected {len(signals['energy_peaks'])} loudness peaks, {len(signals['silences'])} pauses, and {len(signals['scene_changes'])} scene cuts.",
    )

    # 4. Local faster-whisper transcription
    _update_job(
        db,
        job,
        progress=32,
        step="Transcribing",
        message=f"Transcribing audio locally with faster-whisper ({settings.whisper_model})…",
        log=True,
    )

    def _on_tx(pct: int, msg: str) -> None:
        mapped = 32 + int((pct / 100.0) * 34)
        _update_job(db, job, progress=mapped, step="Transcribing", message=msg)

    tx = transcribe_audio(
        wav_path,
        model_name=settings.whisper_model,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
        language=project.language,
        duration_sec=meta.duration_sec,
        on_progress=_on_tx,
        cancel_check=cancel_check,
    )

    # Clear any old transcript/candidates on retry
    db.query(TranscriptWord).filter(TranscriptWord.project_id == project.id).delete()
    db.query(TranscriptSegment).filter(TranscriptSegment.project_id == project.id).delete()
    db.query(ClipCandidate).filter(ClipCandidate.project_id == project.id).delete()
    db.commit()

    seg_dicts: list[dict] = []
    word_dicts: list[dict] = []
    global_word_idx = 0
    for seg in tx.segments:
        db_seg = TranscriptSegment(
            project_id=project.id,
            segment_index=seg.index,
            start_time=seg.start,
            end_time=seg.end,
            text=seg.text,
            language=tx.language,
        )
        db.add(db_seg)
        db.flush()
        seg_dicts.append({"start": seg.start, "end": seg.end, "text": seg.text})
        for w in seg.words:
            db.add(
                TranscriptWord(
                    project_id=project.id,
                    segment_id=db_seg.id,
                    word_index=global_word_idx,
                    word=w.word,
                    start_time=w.start,
                    end_time=w.end,
                    probability=w.probability,
                )
            )
            word_dicts.append({"word": w.word, "start": w.start, "end": w.end})
            global_word_idx += 1
    db.commit()
    _append_log(db, job, f"Saved {len(seg_dicts)} segments and {len(word_dicts)} words (lang={tx.language}).")

    # Free the large temporary 16 kHz WAV right after transcription + signals are stored in SQLite
    auto_del_wav, _ = _load_cleanup_prefs(db)
    if auto_del_wav:
        freed_wav = cleanup_temp_file(wav_path)
        source.audio_path = None
        db.commit()
        if freed_wav > 0:
            _append_log(db, job, f"Auto-deleted temporary audio_16k.wav ({freed_wav / (1024 * 1024):.1f} MB freed).")

    if cancel_check():
        raise CancelledError("Job cancelled by user.")

    # 5. AI moment detection & scoring
    mode_label = "Gemini API" if settings.gemini_api_key else "heuristic fallback (no GEMINI_API_KEY)"
    _update_job(
        db,
        job,
        progress=72,
        step="Analyzing moments",
        message=f"Finding best self-contained clips using {mode_label}…",
        log=True,
    )
    clips, analysis_mode, model_used = detect_clips_with_gemini(
        seg_dicts,
        word_dicts,
        signals,
        settings,
        video_duration=meta.duration_sec,
        prompt=project.prompt,
        platform=project.platform,
        focus_preset=project.focus_preset,
        min_duration=project.min_duration_sec,
        max_duration=project.max_duration_sec,
        target_count=project.target_clip_count,
    )
    if not clips:
        raise RuntimeError(
            "Could not find any clip candidates matching the selected duration range. "
            "Try lowering the minimum clip duration or using a longer video with continuous speech."
        )

    project.analysis_mode = analysis_mode
    project.analysis_model = model_used
    _append_log(db, job, f"Selected {len(clips)} validated clips via {analysis_mode} ({model_used}).")

    # 6. Generate per-candidate thumbnails & caption cues
    _update_job(db, job, progress=86, step="Generating previews", message="Generating candidate thumbnails & caption cues…", log=True)
    for idx, c in enumerate(clips, start=1):
        if cancel_check():
            raise CancelledError("Job cancelled by user.")
        c_thumb = previews_dir / f"clip_{idx:02d}.jpg"
        thumb_ts = c.start_time + min(2.0, c.duration_sec * 0.25)
        generate_thumbnail(local_path, c_thumb, timestamp_sec=thumb_ts)

        cues = group_words_into_cues(word_dicts, c.start_time, c.end_time)
        db.add(
            ClipCandidate(
                project_id=project.id,
                rank=c.rank,
                title=c.title,
                title_options_json=json.dumps(c.title_options),
                description=c.description,
                hashtags_json=json.dumps(c.hashtags),
                start_time=c.start_time,
                end_time=c.end_time,
                duration_sec=c.duration_sec,
                overall_score=c.overall_score,
                hook_score=c.hook_score,
                flow_score=c.flow_score,
                value_score=c.value_score,
                hook_grade=c.hook_grade,
                flow_grade=c.flow_grade,
                value_grade=c.value_grade,
                hook_sentence=c.hook_sentence,
                reason=c.reason,
                selected=False,
                status="candidate",
                thumbnail_path=str(c_thumb),
                captions_json=json.dumps(cues),
                caption_style=project.caption_style,
                framing_mode=project.framing_mode,
            )
        )
        pct = 86 + int((idx / len(clips)) * 12)
        _update_job(db, job, progress=pct, step="Generating previews", message=f"Generated preview {idx}/{len(clips)}…")

    project.status = "ready"
    project.error_message = None
    job.status = "completed"
    job.progress_pct = 100
    job.current_step = "Ready"
    job.step_message = f"Ready — {len(clips)} clip candidates found."
    job.completed_at = _utcnow()
    _append_log(db, job, f"Completed! {len(clips)} clips ready in Clip Picker.")


def _process_render_clip(db: Session, job: RenderJob) -> None:
    settings = get_settings()
    clip = db.query(ClipCandidate).filter(ClipCandidate.id == job.clip_id).first()
    project = db.query(Project).filter(Project.id == job.project_id).first()
    if not clip or not project or not project.source or not project.source.local_path:
        raise RuntimeError("Clip or source media missing — cannot render.")

    src = project.source
    source_path = Path(src.local_path)
    if not source_path.exists():
        raise RuntimeError("Source video file is missing on disk.")

    existing_versions = db.query(Export).filter(Export.clip_id == clip.id).count()
    next_version = existing_versions + 1
    export_dir = settings.project_dir(project.id) / "exports" / clip.id / f"v{next_version}"

    clip.status = "rendering"
    clip.render_progress_pct = 5
    clip.render_step = "Starting render…"
    clip.render_error = None
    db.commit()

    try:
        cues = json.loads(clip.captions_json or "[]")
    except Exception:
        cues = []

    cancel_check = lambda: _is_cancelled(job.id)

    def _on_prog(pct: int, msg: str) -> None:
        clip.render_progress_pct = pct
        clip.render_step = msg
        _update_job(db, job, progress=pct, step="Rendering clip", message=msg)

    _append_log(
        db,
        job,
        f"Rendering clip '{clip.title}' v{next_version} ({clip.start_time:.1f}s–{clip.end_time:.1f}s, {clip.framing_mode}, {clip.caption_style})",
    )

    res = render_clip(
        source_path,
        export_dir,
        start_sec=clip.start_time,
        end_sec=clip.end_time,
        src_width=src.width or 1920,
        src_height=src.height or 1080,
        has_audio=src.has_audio,
        cues=cues,
        framing_mode=clip.framing_mode,
        caption_style=clip.caption_style,
        caption_size=clip.caption_size,
        caption_position_y=clip.caption_position_y,
        on_progress=_on_prog,
        cancel_check=cancel_check,
    )

    exp = Export(
        project_id=project.id,
        clip_id=clip.id,
        version=next_version,
        captioned_mp4_path=str(res.captioned_mp4),
        clean_mp4_path=str(res.clean_mp4),
        ass_path=str(res.ass_path),
        srt_path=str(res.srt_path),
        thumbnail_path=str(res.thumbnail_path),
        width=res.width,
        height=res.height,
        duration_sec=res.duration_sec,
        file_size_bytes=res.file_size_bytes,
        framing_mode=res.framing_used,
        caption_style=clip.caption_style,
    )
    db.add(exp)
    db.flush()

    clip.status = "rendered"
    clip.latest_export_id = exp.id
    clip.render_progress_pct = 100
    clip.render_step = f"Finished v{next_version}"
    clip.render_error = None

    job.status = "completed"
    job.progress_pct = 100
    job.current_step = "Ready"
    job.step_message = f"Rendered v{next_version} ({res.width}x{res.height}, {res.duration_sec:.1f}s)."
    job.completed_at = _utcnow()
    _append_log(db, job, f"Export v{next_version} saved ({res.file_size_bytes // 1024} KB).")

    # Optional space-saver: delete large raw source video once all queued renders for this project finish
    _, auto_del_src = _load_cleanup_prefs(db)
    if auto_del_src:
        remaining = (
            db.query(RenderJob)
            .filter(
                RenderJob.project_id == project.id,
                RenderJob.job_type == "render_clip",
                RenderJob.id != job.id,
                RenderJob.status.in_(["queued", "running"]),
            )
            .count()
        )
        if remaining == 0 and source_path.exists():
            freed_src = cleanup_temp_file(source_path)
            src.local_path = None
            db.commit()
            if freed_src > 0:
                _append_log(
                    db,
                    job,
                    f"Auto-deleted source video ({freed_src / (1024 * 1024):.1f} MB freed) — rendered exports preserved.",
                )


def process_one_job(job_id: str) -> None:
    SessionLocal = get_session_factory()
    with SessionLocal() as db:
        job = db.query(RenderJob).filter(RenderJob.id == job_id).first()
        if not job or job.status != "queued":
            return
        if job.cancel_requested:
            job.status = "cancelled"
            job.current_step = "Cancelled"
            job.step_message = "Job cancelled before start."
            job.completed_at = _utcnow()
            db.commit()
            return

        job.status = "running"
        job.started_at = _utcnow()
        job.attempts += 1
        job.error_message = None
        db.commit()

        try:
            if job.job_type == "ingest_analyze":
                _process_ingest_analyze(db, job)
            elif job.job_type == "render_clip":
                _process_render_clip(db, job)
            else:
                raise RuntimeError(f"Unknown job_type: {job.job_type}")
        except CancelledError as exc:
            job.status = "cancelled"
            job.current_step = "Cancelled"
            job.step_message = str(exc)
            job.completed_at = _utcnow()
            if job.job_type == "ingest_analyze":
                proj = db.query(Project).filter(Project.id == job.project_id).first()
                if proj:
                    proj.status = "cancelled"
                    proj.error_message = str(exc)
                    src_dir = get_settings().project_dir(proj.id) / "source"
                    keep = Path(proj.source.local_path) if (proj.source_type == "upload" and proj.source and proj.source.local_path) else None
                    freed = cleanup_partial_downloads(src_dir, keep_path=keep) + cleanup_temp_file(src_dir / "audio_16k.wav")
                    if proj.source:
                        proj.source.audio_path = None
                    if freed > 0:
                        _append_log(db, job, f"Auto-deleted {freed / (1024 * 1024):.1f} MB of temp media after cancel.")
            elif job.clip_id:
                clip = db.query(ClipCandidate).filter(ClipCandidate.id == job.clip_id).first()
                if clip:
                    clip.status = "candidate"
                    clip.render_step = "Cancelled"
            _append_log(db, job, f"CANCELLED: {exc}")
        except Exception as exc:
            err_msg = str(exc)
            job.status = "failed"
            job.current_step = "Failed"
            job.step_message = err_msg[:240]
            job.error_message = err_msg
            job.completed_at = _utcnow()
            if job.job_type == "ingest_analyze":
                proj = db.query(Project).filter(Project.id == job.project_id).first()
                if proj:
                    proj.status = "failed"
                    proj.error_message = err_msg
                    src_dir = get_settings().project_dir(proj.id) / "source"
                    keep = Path(proj.source.local_path) if (proj.source_type == "upload" and proj.source and proj.source.local_path) else None
                    freed = cleanup_partial_downloads(src_dir, keep_path=keep) + cleanup_temp_file(src_dir / "audio_16k.wav")
                    if proj.source:
                        proj.source.audio_path = None
                    if freed > 0:
                        _append_log(db, job, f"Auto-deleted {freed / (1024 * 1024):.1f} MB of temp media after failure.")
            elif job.clip_id:
                clip = db.query(ClipCandidate).filter(ClipCandidate.id == job.clip_id).first()
                if clip:
                    clip.status = "failed"
                    clip.render_error = err_msg
                    clip.render_step = "Failed"
            _append_log(db, job, f"ERROR: {err_msg}")


def run_worker() -> None:
    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)
    settings = get_settings()
    init_db()
    print(f"[ClipAgent Worker] Started — polling {settings.db_path} every {settings.worker_poll_interval_sec}s", flush=True)

    SessionLocal = get_session_factory()
    # Recover any jobs orphaned as "running" after an abrupt crash/restart
    with SessionLocal() as db:
        stuck = db.query(RenderJob).filter(RenderJob.status == "running").all()
        for j in stuck:
            j.status = "queued"
            j.step_message = "Recovered after restart — retrying…"
        if stuck:
            db.commit()

    while not _STOP_REQUESTED:
        job_id = None
        with SessionLocal() as db:
            next_job = (
                db.query(RenderJob)
                .filter(RenderJob.status == "queued")
                .order_by(RenderJob.created_at.asc())
                .first()
            )
            if next_job:
                job_id = next_job.id
        if job_id:
            print(f"[ClipAgent Worker] Processing job {job_id}", flush=True)
            process_one_job(job_id)
        else:
            time.sleep(settings.worker_poll_interval_sec)

    print("[ClipAgent Worker] Stopped cleanly.", flush=True)


if __name__ == "__main__":
    run_worker()
