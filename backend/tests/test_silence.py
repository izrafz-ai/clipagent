"""Unit tests for no-speech rejection and WAV loading validation."""

import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.pipeline import transcribe as transcribe_mod


def _write_pcm_wav(path: Path, *, channels: int = 1, sampwidth: int = 2, rate: int = 16000, seconds: int = 2) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(rate)
        wf.writeframes(b"\x00" * (rate * channels * sampwidth * seconds))


def test_transcribe_audio_raises_clear_error_on_silent_wav(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    wav_path = tmp_path / "silent.wav"
    _write_pcm_wav(wav_path, seconds=2)

    class _EmptyWhisperStub:
        def transcribe(self, audio_array, **kwargs):
            return iter([]), SimpleNamespace(duration=2.0, language="en")

    monkeypatch.setattr(transcribe_mod, "_get_whisper_model", lambda *args, **kwargs: _EmptyWhisperStub())

    with pytest.raises(RuntimeError, match="No detectable speech"):
        transcribe_mod.transcribe_audio(wav_path, duration_sec=2.0)


def test_load_wav_float32_rejects_stereo(tmp_path: Path):
    stereo_path = tmp_path / "stereo.wav"
    _write_pcm_wav(stereo_path, channels=2, seconds=1)

    with pytest.raises(RuntimeError, match="16-bit mono WAV"):
        transcribe_mod._load_wav_float32(stereo_path)
