"""Audio extraction (16 kHz mono WAV), energy peaks, silence boundaries, and scene-change signals."""

from __future__ import annotations

import math
import re
import struct
import subprocess
import wave
from pathlib import Path
from typing import Callable, Optional

from app.pipeline.binaries import require_ffmpeg
from app.pipeline.ingest import run_command_cancellable

_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)")
_PTS_TIME_RE = re.compile(r"pts_time:\s*([0-9.]+)")


def extract_wav_16k(
    video_path: Path,
    wav_path: Path,
    *,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> Path:
    """Extract 16 kHz mono 16-bit PCM WAV optimized for faster-whisper."""
    ffmpeg = require_ffmpeg()
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    code, out = run_command_cancellable(cmd, cancel_check=cancel_check, timeout_sec=600)
    if code != 0 or not wav_path.exists():
        raise RuntimeError(f"FFmpeg audio extraction failed: {out[:240]}")
    return wav_path


def compute_energy_peaks(wav_path: Path, window_sec: float = 1.0) -> list[dict]:
    """Compute per-second RMS loudness energy and return normalized energy curve + top peaks."""
    if not wav_path.exists():
        return []
    bins: list[tuple[float, float]] = []
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        if sampwidth != 2 or sr <= 0:
            return []
        frames_per_bin = max(1, int(sr * window_sec))
        idx = 0
        while True:
            raw = wf.readframes(frames_per_bin)
            if not raw:
                break
            count = len(raw) // 2
            if count == 0:
                break
            # Fast subsampled RMS for long videos so Python stays instant
            step = max(1, count // 800)
            samples = struct.unpack(f"<{count}h", raw)
            sq_sum = 0.0
            n = 0
            for s in samples[::step * max(1, n_channels)]:
                sq_sum += s * s
                n += 1
            rms = math.sqrt(sq_sum / max(1, n)) / 32768.0
            bins.append((round(idx * window_sec, 2), rms))
            idx += 1

    if not bins:
        return []
    peak_val = max(r for _, r in bins) or 1.0
    mean_val = sum(r for _, r in bins) / len(bins)
    threshold = mean_val * 1.45

    peaks: list[dict] = []
    for t, rms in bins:
        norm = round(rms / peak_val, 3)
        if rms >= threshold and norm >= 0.45:
            peaks.append({"time": t, "energy": norm})
    # Cap peak list for prompt size safety while preserving strongest moments
    peaks.sort(key=lambda p: p["energy"], reverse=True)
    top_peaks = sorted(peaks[:60], key=lambda p: p["time"])
    return top_peaks


def detect_silences(
    wav_path: Path,
    *,
    noise_db: float = -35.0,
    min_silence_sec: float = 0.45,
) -> list[dict]:
    """Detect pause/silence intervals using FFmpeg silencedetect."""
    ffmpeg = require_ffmpeg()
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-i",
        str(wav_path),
        "-af",
        f"silencedetect=noise={noise_db}dB:d={min_silence_sec}",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    output = (res.stdout or "") + "\n" + (res.stderr or "")
    silences: list[dict] = []
    current_start: Optional[float] = None
    for line in output.splitlines():
        ms = _SILENCE_START_RE.search(line)
        if ms:
            current_start = float(ms.group(1))
            continue
        me = _SILENCE_END_RE.search(line)
        if me and current_start is not None:
            end_t = float(me.group(1))
            if end_t > current_start:
                silences.append({"start": round(current_start, 3), "end": round(end_t, 3)})
            current_start = None
    return silences[:250]


def detect_scene_changes(
    video_path: Path,
    *,
    threshold: float = 0.32,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> list[float]:
    """Detect hard visual cuts/scene changes using FFmpeg select filter (sampled at 2 fps for speed)."""
    ffmpeg = require_ffmpeg()
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-i",
        str(video_path),
        "-vf",
        f"fps=2,select='gt(scene,{threshold})',showinfo",
        "-an",
        "-f",
        "null",
        "-",
    ]
    _, out = run_command_cancellable(cmd, cancel_check=cancel_check, timeout_sec=300)
    times: list[float] = []
    for line in out.splitlines():
        if "Parsed_showinfo" in line:
            m = _PTS_TIME_RE.search(line)
            if m:
                t = round(float(m.group(1)), 2)
                if not times or (t - times[-1]) >= 0.75:
                    times.append(t)
    return times[:200]


def extract_all_signals(
    video_path: Path,
    wav_path: Path,
    *,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> dict:
    energy_peaks = compute_energy_peaks(wav_path)
    silences = detect_silences(wav_path)
    scene_changes = detect_scene_changes(video_path, cancel_check=cancel_check)
    return {
        "energy_peaks": energy_peaks,
        "silences": silences,
        "scene_changes": scene_changes,
    }
