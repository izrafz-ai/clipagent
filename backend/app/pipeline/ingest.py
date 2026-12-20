"""URL ingestion (yt-dlp), upload metadata probing (ffprobe), and FFmpeg thumbnail extraction."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from app.pipeline.binaries import require_ffmpeg, require_ffprobe
from app.security import detect_url_source, sanitize_filename, validate_video_url


class CancelledError(RuntimeError):
    """Raised when a job receives a cancellation request."""


@dataclass
class VideoMetadata:
    duration_sec: float
    width: int
    height: int
    fps: float
    codec: str
    audio_codec: Optional[str]
    has_audio: bool
    file_size_bytes: int


def run_command_cancellable(
    args: list[str],
    *,
    cancel_check: Optional[Callable[[], bool]] = None,
    cwd: Optional[Path] = None,
    on_line: Optional[Callable[[str], None]] = None,
    timeout_sec: Optional[int] = None,
) -> tuple[int, str]:
    """Run a subprocess using argument arrays (never shell=True) with cancellation polling."""
    import time

    proc = subprocess.Popen(
        args,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    collected: list[str] = []
    start = time.monotonic()

    try:
        assert proc.stdout is not None
        import selectors

        # On Windows selectors only works with sockets; fall back to threaded reader.
        import threading

        lines_queue: list[str] = []
        lock = threading.Lock()

        def _reader() -> None:
            for line in proc.stdout:  # type: ignore[union-attr]
                with lock:
                    lines_queue.append(line.rstrip("\r\n"))

        t = threading.Thread(target=_reader, daemon=True)
        t.start()

        while proc.poll() is None:
            if cancel_check and cancel_check():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise CancelledError("Job cancelled by user.")
            if timeout_sec and (time.monotonic() - start) > timeout_sec:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise RuntimeError(f"Command timed out after {timeout_sec}s.")
            with lock:
                batch = lines_queue[:]
                lines_queue.clear()
            for ln in batch:
                collected.append(ln)
                if on_line:
                    on_line(ln)
            time.sleep(0.15)

        t.join(timeout=2.0)
        with lock:
            batch = lines_queue[:]
            lines_queue.clear()
        for ln in batch:
            collected.append(ln)
            if on_line:
                on_line(ln)
        return proc.returncode, "\n".join(collected[-200:])
    except CancelledError:
        raise
    except Exception:
        if proc.poll() is None:
            proc.kill()
        raise


def build_ytdlp_format_selector(max_size_bytes: int) -> str:
    """Choose the sharpest MP4/H.264 stream that fits inside the size budget (reserving ~20% for audio)."""
    video_budget = max(50_000_000, int(max_size_bytes * 0.80))
    return (
        f"bestvideo[height<=1080][vcodec^=avc][ext=mp4][filesize<={video_budget}]+bestaudio[ext=m4a]/"
        f"bestvideo[height<=720][vcodec^=avc][ext=mp4][filesize<={video_budget}]+bestaudio[ext=m4a]/"
        f"bestvideo[height<=720][ext=mp4][filesize<={video_budget}]+bestaudio[ext=m4a]/"
        f"bestvideo[height<=480][vcodec^=avc][ext=mp4][filesize<={video_budget}]+bestaudio[ext=m4a]/"
        f"bestvideo[height<=480][ext=mp4][filesize<={video_budget}]+bestaudio[ext=m4a]/"
        f"bestvideo[height<=360][vcodec^=avc][ext=mp4]+bestaudio[ext=m4a]/"
        f"bestvideo[height<=1080][vcodec^=avc][ext=mp4]+bestaudio[ext=m4a]/"
        "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best"
    )


def cleanup_temp_file(path: Path | None) -> int:
    """Remove a single temporary media file safely and return bytes freed."""
    if not path:
        return 0
    try:
        if path.is_file():
            size = path.stat().st_size
            path.unlink()
            return size
    except OSError:
        return 0
    return 0


def cleanup_partial_downloads(dest_dir: Path, *, keep_path: Path | None = None) -> int:
    """Delete leftover .part, .ytdl, .temp, and unmerged yt-dlp fragments in dest_dir. Return bytes freed."""
    freed = 0
    if not dest_dir.is_dir():
        return 0
    keep_resolved = keep_path.resolve() if keep_path else None
    temp_exts = {".part", ".ytdl", ".temp"}
    media_exts = {".mp4", ".mov", ".webm", ".mkv", ".m4a", ".opus", ".aac"}
    for p in list(dest_dir.glob("source*")):
        if not p.is_file():
            continue
        if p.name == "source_thumb.jpg":
            continue
        if keep_resolved and p.resolve() == keep_resolved:
            continue
        is_fragment = p.name.startswith("source.f") or any(s.lower() in temp_exts for s in p.suffixes)
        is_unmerged_media = keep_resolved is None and p.suffix.lower() in media_exts
        if is_fragment or is_unmerged_media:
            freed += cleanup_temp_file(p)
    return freed


def download_url(
    url: str,
    dest_dir: Path,
    *,
    max_duration_sec: int,
    max_size_bytes: int,
    cancel_check: Optional[Callable[[], bool]] = None,
    log_fn: Optional[Callable[[str], None]] = None,
) -> tuple[Path, str, str]:
    """Download video via yt-dlp as MP4 into dest_dir.

    Returns (local_path, title, detected_platform).
    """
    safe_url = validate_video_url(url)
    platform = detect_url_source(safe_url)
    dest_dir.mkdir(parents=True, exist_ok=True)
    # Remove stale orphan fragments from any earlier failed attempt before retrying
    stale_freed = cleanup_partial_downloads(dest_dir)
    if stale_freed > 0 and log_fn:
        log_fn(f"Cleaned up {stale_freed / (1024 * 1024):.1f} MB of stale partial download files.")

    ffmpeg_bin = require_ffmpeg()
    ffmpeg_dir = str(Path(ffmpeg_bin).parent)

    # First fetch metadata to enforce duration limit before pulling huge files
    info_cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--dump-single-json",
        "--no-playlist",
        "--no-warnings",
        safe_url,
    ]
    code, out = run_command_cancellable(info_cmd, cancel_check=cancel_check, timeout_sec=60)
    if code != 0:
        msg = _friendly_ytdlp_error(out)
        raise RuntimeError(msg)

    try:
        info = json.loads(out.splitlines()[-1])
    except Exception:
        info = {}

    title = str(info.get("title") or "Downloaded Video").strip()[:200]
    duration = info.get("duration")
    if duration and float(duration) > max_duration_sec:
        raise RuntimeError(
            f"Video duration ({int(duration)}s) exceeds the configured limit ({max_duration_sec}s). "
            "Increase MAX_DURATION_SEC in .env or choose a shorter video."
        )

    out_template = str(dest_dir / "source.%(ext)s")
    dl_cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "--newline",
        "--ffmpeg-location",
        ffmpeg_dir,
        "--max-filesize",
        str(max_size_bytes),
        "-f",
        build_ytdlp_format_selector(max_size_bytes),
        "--merge-output-format",
        "mp4",
        "-o",
        out_template,
        safe_url,
    ]
    if log_fn:
        log_fn(f"Downloading from {platform} using yt-dlp (size budget: {max_size_bytes // (1024 * 1024)} MB)…")

    try:
        code, dl_out = run_command_cancellable(
            dl_cmd,
            cancel_check=cancel_check,
            on_line=(lambda ln: log_fn(ln) if log_fn and "[download]" in ln else None),
            timeout_sec=900,
        )
    except Exception:
        freed = cleanup_partial_downloads(dest_dir)
        if freed > 0 and log_fn:
            log_fn(f"Auto-deleted {freed / (1024 * 1024):.1f} MB of partial download files.")
        raise

    if code != 0:
        freed = cleanup_partial_downloads(dest_dir)
        if freed > 0 and log_fn:
            log_fn(f"Auto-deleted {freed / (1024 * 1024):.1f} MB of partial download files.")
        raise RuntimeError(_friendly_ytdlp_error(dl_out))

    # yt-dlp can exit 0 after aborting a video stream that hit --max-filesize while finishing audio only
    has_part = any(dest_dir.glob("source*.part"))
    hit_filesize_cap = "larger than max-filesize" in dl_out.lower() or "aborting" in dl_out.lower()
    candidates = [
        p
        for p in dest_dir.glob("source.*")
        if p.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"} and not p.name.startswith("source.f")
    ]
    if not candidates or has_part:
        freed = cleanup_partial_downloads(dest_dir)
        freed_mb = freed / (1024 * 1024)
        if has_part or hit_filesize_cap:
            raise RuntimeError(
                f"Video stream exceeded MAX_UPLOAD_MB ({max_size_bytes // (1024 * 1024)} MB) and could not finish merging. "
                f"Auto-deleted {freed_mb:.1f} MB of partial files. Increase MAX_UPLOAD_MB in .env or try a shorter video."
            )
        raise RuntimeError(
            f"yt-dlp finished without creating a playable merged video file. Auto-deleted {freed_mb:.1f} MB of temporary files."
        )

    local_path = max(candidates, key=lambda p: p.stat().st_size)
    leftover_freed = cleanup_partial_downloads(dest_dir, keep_path=local_path)
    if leftover_freed > 0 and log_fn:
        log_fn(f"Cleaned up {leftover_freed / (1024 * 1024):.1f} MB of temporary download fragments.")
    return local_path, title, platform


def _friendly_ytdlp_error(raw: str) -> str:
    low = raw.lower()
    if "private video" in low:
        return "This video is private and cannot be downloaded. Use a public URL or upload the file directly."
    if "unavailable" in low or "has been removed" in low or "404" in low:
        return "This video is unavailable or removed. Double-check the URL or try uploading an MP4 file."
    if "sign in" in low or "age" in low or "bot" in low:
        return "The platform blocked automated download (sign-in or anti-bot check). Please upload the video file directly."
    if "max-filesize" in low or "file is larger" in low:
        return "Video exceeds the configured MAX_UPLOAD_MB download limit. Increase it in .env or use a shorter video."
    if "unsupported url" in low:
        return "Unsupported video URL. Paste a public YouTube, Twitch VOD, or direct MP4/MOV/WebM link."
    tail = raw.strip().splitlines()[-1] if raw.strip() else "unknown error"
    return f"Failed to download video with yt-dlp: {tail[:260]}. Try updating yt-dlp (pip install -U yt-dlp) or uploading the file."


def probe_video(video_path: Path) -> VideoMetadata:
    """Inspect video metadata using ffprobe JSON output."""
    ffprobe = require_ffprobe()
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if res.returncode != 0:
        raise RuntimeError(
            f"Could not read video metadata with ffprobe. Ensure the file is a valid MP4, MOV, or WebM. Detail: {res.stderr[:240]}"
        )
    data = json.loads(res.stdout)
    streams = data.get("streams") or []
    fmt = data.get("format") or {}

    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if v_stream is None:
        raise RuntimeError("This file does not contain a valid video stream.")

    fps = 30.0
    rate_str = str(v_stream.get("r_frame_rate") or v_stream.get("avg_frame_rate") or "30/1")
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            if float(den) > 0:
                fps = round(float(num) / float(den), 3)
        except ValueError:
            fps = 30.0

    duration = float(fmt.get("duration") or v_stream.get("duration") or 0.0)
    if duration <= 0:
        raise RuntimeError("Video duration could not be determined or file is empty.")

    return VideoMetadata(
        duration_sec=duration,
        width=int(v_stream.get("width") or 0),
        height=int(v_stream.get("height") or 0),
        fps=fps,
        codec=str(v_stream.get("codec_name") or "unknown"),
        audio_codec=str(a_stream.get("codec_name")) if a_stream else None,
        has_audio=a_stream is not None,
        file_size_bytes=int(fmt.get("size") or video_path.stat().st_size),
    )


def generate_thumbnail(video_path: Path, out_path: Path, timestamp_sec: float = 1.0) -> Path:
    """Capture a crisp JPEG thumbnail at timestamp_sec using FFmpeg."""
    ffmpeg = require_ffmpeg()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, timestamp_sec):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "3",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if res.returncode != 0 or not out_path.exists():
        # Retry at frame 0 if timestamp was slightly past end
        cmd[6] = "0.000"
        res2 = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if res2.returncode != 0 or not out_path.exists():
            raise RuntimeError(f"Failed to generate thumbnail: {res2.stderr[:240]}")
    return out_path
