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
        (
            "bestvideo[height<=1080][vcodec^=avc][ext=mp4]+bestaudio[ext=m4a]/"
            "bestvideo[height<=1080][vcodec^=avc]+bestaudio/"
            "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/"
            "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best"
        ),
        "--merge-output-format",
        "mp4",
        "-o",
        out_template,
        safe_url,
    ]
    if log_fn:
        log_fn(f"Downloading from {platform} using yt-dlp…")

    code, dl_out = run_command_cancellable(
        dl_cmd,
        cancel_check=cancel_check,
        on_line=(lambda ln: log_fn(ln) if log_fn and "[download]" in ln else None),
        timeout_sec=900,
    )
    if code != 0:
        raise RuntimeError(_friendly_ytdlp_error(dl_out))

    candidates = [
        p for p in dest_dir.glob("source.*") if p.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}
    ]
    if not candidates:
        raise RuntimeError("yt-dlp completed but no playable video file was found on disk.")
    local_path = max(candidates, key=lambda p: p.stat().st_size)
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
