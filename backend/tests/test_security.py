"""Unit tests for SSRF protection, URL detection, and filename sanitization."""

import pytest

from app.security import (
    detect_url_source,
    sanitize_filename,
    validate_upload_extension,
    validate_video_url,
)


def test_detect_url_source():
    assert detect_url_source("https://www.youtube.com/watch?v=abc") == "youtube"
    assert detect_url_source("https://youtu.be/abc") == "youtube"
    assert detect_url_source("https://www.twitch.tv/videos/12345") == "twitch"
    assert detect_url_source("https://cdn.example.com/video.mp4") == "direct"


def test_blocks_localhost_private_and_non_http_urls():
    for bad in (
        "http://localhost:8000/video.mp4",
        "http://127.0.0.1/secret.mp4",
        "http://169.254.169.254/latest/meta-data/",
        "http://192.168.1.5/cam.mp4",
        "http://10.0.0.2/internal.mp4",
        "file:///etc/passwd",
        "ftp://example.com/video.mp4",
    ):
        with pytest.raises(ValueError):
            validate_video_url(bad, resolve_dns=False)

    assert validate_video_url("https://example.com/clip.mp4", resolve_dns=False) == "https://example.com/clip.mp4"


def test_sanitize_filename_and_extension_validation():
    assert sanitize_filename("../../evil name?.MP4") == "evil_name.mp4"
    assert validate_upload_extension("podcast.MOV") == ".mov"
    with pytest.raises(ValueError):
        validate_upload_extension("malware.exe")
