"""Unit tests for yt-dlp budget-aware format selection and automatic temporary media cleanup."""

from pathlib import Path

from app.pipeline.ingest import (
    build_ytdlp_format_selector,
    cleanup_partial_downloads,
    cleanup_temp_file,
)


def test_build_ytdlp_format_selector_reserves_audio_budget():
    max_bytes = 500 * 1024 * 1024
    selector = build_ytdlp_format_selector(max_bytes)
    budget = int(max_bytes * 0.80)
    assert f"filesize<={budget}" in selector
    assert "height<=1080" in selector
    assert "height<=720" in selector
    assert "height<=480" in selector
    assert "height<=360" in selector
    assert "vcodec^=avc" in selector


def test_cleanup_partial_downloads_removes_orphans_and_preserves_thumb_and_keep(tmp_path: Path):
    thumb = tmp_path / "source_thumb.jpg"
    merged = tmp_path / "source.mp4"
    part = tmp_path / "source.f137.mp4.part"
    audio_frag = tmp_path / "source.f140-15.m4a"
    ytdl = tmp_path / "source.f137.mp4.ytdl"

    thumb.write_bytes(b"jpgdata")
    merged.write_bytes(b"1" * 100)
    part.write_bytes(b"2" * 200)
    audio_frag.write_bytes(b"3" * 50)
    ytdl.write_bytes(b"4" * 25)

    # Keep merged MP4 -> deletes only fragments/part/ytdl, preserves thumb and merged MP4
    freed = cleanup_partial_downloads(tmp_path, keep_path=merged)
    assert freed == 275
    assert thumb.exists()
    assert merged.exists()
    assert not part.exists()
    assert not audio_frag.exists()
    assert not ytdl.exists()

    # Failure cleanup (keep_path=None) -> deletes merged/unmerged media too, keeps thumb
    freed2 = cleanup_partial_downloads(tmp_path, keep_path=None)
    assert freed2 == 100
    assert thumb.exists()
    assert not merged.exists()


def test_cleanup_temp_file_handles_missing_and_existing(tmp_path: Path):
    wav = tmp_path / "audio_16k.wav"
    wav.write_bytes(b"x" * 128)
    assert cleanup_temp_file(wav) == 128
    assert not wav.exists()
    assert cleanup_temp_file(wav) == 0
    assert cleanup_temp_file(None) == 0
