"""FFmpeg clip rendering pipeline producing 1080x1920 captioned MP4, clean MP4, ASS, SRT, and thumbnail."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from app.pipeline.binaries import require_ffmpeg
from app.pipeline.captions import write_caption_files
from app.pipeline.framing import build_video_filter, compute_smart_crop_keyframes
from app.pipeline.ingest import generate_thumbnail, probe_video, run_command_cancellable


@dataclass
class RenderOutput:
    captioned_mp4: Path
    clean_mp4: Path
    ass_path: Path
    srt_path: Path
    thumbnail_path: Path
    width: int
    height: int
    duration_sec: float
    file_size_bytes: int
    framing_used: str


def render_clip(
    source_path: Path,
    export_dir: Path,
    *,
    start_sec: float,
    end_sec: float,
    src_width: int,
    src_height: int,
    has_audio: bool,
    cues: list[dict],
    framing_mode: str = "smart_crop",
    caption_style: str = "hormozi",
    caption_size: int = 72,
    caption_position_y: int = 280,
    on_progress: Optional[Callable[[int, str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> RenderOutput:
    """Render one clip sequentially into clean.mp4 + captioned.mp4 + captions.ass + captions.srt + thumbnail.jpg."""
    ffmpeg = require_ffmpeg()
    export_dir.mkdir(parents=True, exist_ok=True)
    duration = max(0.5, round(end_sec - start_sec, 3))

    ass_path = export_dir / "captions.ass"
    srt_path = export_dir / "captions.srt"
    clean_mp4 = export_dir / "clean.mp4"
    captioned_mp4 = export_dir / "captioned.mp4"
    thumb_path = export_dir / "thumbnail.jpg"

    if on_progress:
        on_progress(10, "Generating animated ASS & SRT subtitles…")
    write_caption_files(
        cues,
        ass_path,
        srt_path,
        style=caption_style,
        font_size=caption_size,
        margin_v=caption_position_y,
    )

    keyframes: list[tuple[float, float]] = []
    framing_used = framing_mode
    if framing_mode == "smart_crop":
        if on_progress:
            on_progress(25, "Tracking main speaker face for Smart Crop…")
        try:
            keyframes = compute_smart_crop_keyframes(source_path, start_sec, end_sec)
        except Exception:
            keyframes = []
        if not keyframes:
            framing_used = "center_crop"
            if on_progress:
                on_progress(35, "No face detected — falling back smoothly to Center Crop…")

    vf_graph, is_complex = build_video_filter(
        framing_used,
        src_width,
        src_height,
        keyframes=keyframes,
        out_w=1080,
        out_h=1920,
    )

    # Step 1: Render clean 1080x1920 MP4 (no burned-in captions, original audio loudness-normalized)
    if on_progress:
        on_progress(45, f"Rendering clean 1080x1920 MP4 ({framing_used})…")

    base_cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, start_sec):.3f}",
        "-i",
        str(source_path.resolve()),
        "-t",
        f"{duration:.3f}",
    ]
    if is_complex:
        base_cmd.extend(["-filter_complex", vf_graph, "-map", "[vout]"])
    else:
        base_cmd.extend(["-vf", vf_graph, "-map", "0:v:0"])

    if has_audio:
        base_cmd.extend([
            "-map", "0:a:0?",
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", "48000",
        ])
    else:
        base_cmd.append("-an")

    clean_cmd = base_cmd + [
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(clean_mp4.resolve()),
    ]
    code, out = run_command_cancellable(clean_cmd, cancel_check=cancel_check, timeout_sec=600)
    if code != 0 or not clean_mp4.exists():
        raise RuntimeError(f"FFmpeg clean clip render failed: {out[:300]}")

    # Step 2: Burn animated captions.ass using cwd=export_dir + relative filename (Windows & macOS safe!)
    if on_progress:
        on_progress(75, f"Burning {caption_style} animated word-by-word captions…")

    if cues:
        burn_cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            clean_mp4.name,
            "-vf",
            "ass=captions.ass",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-c:a", "copy",
            "-movflags", "+faststart",
            captioned_mp4.name,
        ]
        code, out = run_command_cancellable(
            burn_cmd,
            cwd=export_dir,
            cancel_check=cancel_check,
            timeout_sec=600,
        )
        if code != 0 or not captioned_mp4.exists():
            raise RuntimeError(
                f"FFmpeg caption burn-in failed (ensure FFmpeg includes libass). Detail: {out[:300]}"
            )
    else:
        import shutil

        shutil.copyfile(clean_mp4, captioned_mp4)

    if on_progress:
        on_progress(92, "Generating vertical export thumbnail…")
    generate_thumbnail(captioned_mp4, thumb_path, timestamp_sec=min(1.5, duration * 0.25))

    meta = probe_video(captioned_mp4)
    if on_progress:
        on_progress(100, "Render complete.")

    return RenderOutput(
        captioned_mp4=captioned_mp4,
        clean_mp4=clean_mp4,
        ass_path=ass_path,
        srt_path=srt_path,
        thumbnail_path=thumb_path,
        width=meta.width,
        height=meta.height,
        duration_sec=meta.duration_sec,
        file_size_bytes=meta.file_size_bytes,
        framing_used=framing_used,
    )
