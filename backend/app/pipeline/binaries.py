"""Cross-platform resolver for ffmpeg and ffprobe (system PATH, .tools/, or static-ffmpeg)."""

from __future__ import annotations

import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from app.config import get_settings


def _candidate_dirs() -> list[Path]:
    root = get_settings().repo_root
    return [
        root / ".tools" / "ffmpeg" / "bin",
        root / ".tools" / "ffmpeg",
        root / ".tools" / "bin",
    ]


def _exe_name(base: str) -> str:
    return f"{base}.exe" if os.name == "nt" else base


def find_binary(name: str) -> str | None:
    """Locate ffmpeg or ffprobe across PATH, project .tools/, and static_ffmpeg."""
    env_override = os.getenv(f"{name.upper()}_PATH")
    if env_override and Path(env_override).is_file():
        return env_override

    on_path = shutil.which(name)
    if on_path:
        return on_path

    exe = _exe_name(name)
    for folder in _candidate_dirs():
        candidate = folder / exe
        if candidate.is_file():
            return str(candidate)

    try:
        import static_ffmpeg  # type: ignore

        ff, fp = static_ffmpeg.run.get_or_fetch_platform_executables_else_raise()
        if name == "ffmpeg" and Path(ff).is_file():
            return ff
        if name == "ffprobe" and Path(fp).is_file():
            return fp
    except Exception:
        pass

    return None


def require_ffmpeg() -> str:
    path = find_binary("ffmpeg")
    if not path:
        raise RuntimeError(
            "FFmpeg was not found. Install FFmpeg (macOS: brew install ffmpeg, Windows: winget install Gyan.FFmpeg) "
            "or place it in .tools/ffmpeg/bin."
        )
    return path


def require_ffprobe() -> str:
    path = find_binary("ffprobe")
    if not path:
        raise RuntimeError(
            "ffprobe was not found. It is normally bundled with FFmpeg — please reinstall FFmpeg and try again."
        )
    return path


@lru_cache(maxsize=1)
def check_ffmpeg_capabilities() -> dict[str, bool]:
    ffmpeg = find_binary("ffmpeg")
    ffprobe = find_binary("ffprobe")
    caps = {
        "ffmpeg": bool(ffmpeg),
        "ffprobe": bool(ffprobe),
        "libass": False,
        "libx264": False,
        "aac": False,
    }
    if not ffmpeg:
        return caps
    try:
        filt = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=15)
        caps["libass"] = (" ass " in filt.stdout) or (" subtitles " in filt.stdout)
        enc = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=15)
        caps["libx264"] = "libx264" in enc.stdout
        caps["aac"] = " aac " in enc.stdout
    except Exception:
        pass
    return caps
