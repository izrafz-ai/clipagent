"""Local CPU transcription via faster-whisper with word-level timestamps and VAD."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from app.pipeline.ingest import CancelledError

_MODEL_CACHE: dict[tuple[str, str, str], object] = {}

LANGUAGE_MAP = {
    "Auto": None,
    "English": "en",
    "Malay": "ms",
    "Indonesian": "id",
}


@dataclass
class WordResult:
    word: str
    start: float
    end: float
    probability: float


@dataclass
class SegmentResult:
    index: int
    start: float
    end: float
    text: str
    words: list[WordResult]


@dataclass
class TranscriptResult:
    language: str
    segments: list[SegmentResult]
    all_words: list[WordResult]


def _get_whisper_model(model_name: str, device: str, compute_type: str):
    key = (model_name, device, compute_type)
    if key not in _MODEL_CACHE:
        from faster_whisper import WhisperModel

        _MODEL_CACHE[key] = WhisperModel(model_name, device=device, compute_type=compute_type)
    return _MODEL_CACHE[key]


def _load_wav_float32(wav_path: Path):
    """Load 16 kHz mono 16-bit PCM WAV directly into a float32 numpy array (avoids PyAV version quirks)."""
    import wave

    import numpy as np

    with wave.open(str(wav_path), "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
            raise RuntimeError(
                f"Expected 16-bit mono WAV for transcription, got {wf.getnchannels()}ch / {wf.getsampwidth()*8}-bit."
            )
        pcm = wf.readframes(wf.getnframes())
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe_audio(
    wav_path: Path,
    *,
    model_name: str = "small",
    device: str = "cpu",
    compute_type: str = "int8",
    language: str = "Auto",
    duration_sec: float = 0.0,
    on_progress: Optional[Callable[[int, str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> TranscriptResult:
    """Transcribe 16 kHz mono WAV with faster-whisper word timestamps and VAD filtering."""
    if not wav_path.exists():
        raise RuntimeError("Audio WAV file is missing — cannot transcribe.")

    if on_progress:
        on_progress(2, f"Loading faster-whisper '{model_name}' model ({device}/{compute_type})…")
    model = _get_whisper_model(model_name, device, compute_type)

    lang_code = LANGUAGE_MAP.get(language, None)
    if lang_code is None and language not in {"Auto", "", None} and len(language) == 2:
        lang_code = language.lower()

    if on_progress:
        on_progress(8, "Transcribing speech with word-level timestamps…")

    audio_array = _load_wav_float32(wav_path)
    segments_iter, info = model.transcribe(
        audio_array,
        language=lang_code,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400},
    )

    segments: list[SegmentResult] = []
    all_words: list[WordResult] = []
    total_dur = max(duration_sec, float(getattr(info, "duration", 0.0) or 1.0))

    for idx, seg in enumerate(segments_iter):
        if cancel_check and cancel_check():
            raise CancelledError("Transcription cancelled by user.")
        seg_words: list[WordResult] = []
        for w in getattr(seg, "words", None) or []:
            token = (w.word or "").strip()
            if not token:
                continue
            wr = WordResult(
                word=token,
                start=round(float(w.start), 3),
                end=round(max(float(w.end), float(w.start) + 0.02), 3),
                probability=round(float(getattr(w, "probability", 1.0) or 1.0), 3),
            )
            seg_words.append(wr)
            all_words.append(wr)
        text = (seg.text or "").strip()
        if text:
            segments.append(
                SegmentResult(
                    index=idx,
                    start=round(float(seg.start), 3),
                    end=round(float(seg.end), 3),
                    text=text,
                    words=seg_words,
                )
            )
        if on_progress:
            pct = min(98, int((float(seg.end) / total_dur) * 90) + 8)
            on_progress(pct, f"Transcribed {seg.end:.1f}s / {total_dur:.1f}s ({len(all_words)} words)")

    if not segments or not all_words:
        raise RuntimeError(
            "No detectable speech found in this video. ClipAgent requires spoken dialogue to generate "
            "AI clip candidates and synced captions. Try a talking-head, podcast, or interview video."
        )

    detected_lang = str(getattr(info, "language", lang_code or "en"))
    return TranscriptResult(language=detected_lang, segments=segments, all_words=all_words)
