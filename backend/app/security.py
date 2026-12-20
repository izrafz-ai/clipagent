"""URL validation, SSRF protection, and filename sanitization."""

from __future__ import annotations

import ipaddress
import re
import socket
from pathlib import Path
from urllib.parse import urlparse

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm"}
BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "metadata.google.internal"}


def detect_url_source(url: str) -> str:
    """Identify source platform for display and ingestion."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    if host in {"youtube.com", "youtu.be", "music.youtube.com"} or host.endswith(".youtube.com"):
        return "youtube"
    if host == "twitch.tv" or host.endswith(".twitch.tv"):
        return "twitch"
    return "direct"


def _is_forbidden_ip(addr_str: str) -> bool:
    ip = ipaddress.ip_address(addr_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_video_url(url: str, *, resolve_dns: bool = True) -> str:
    """Validate URL scheme/host and reject localhost, link-local, or private network targets."""
    cleaned = url.strip()
    if not cleaned:
        raise ValueError("Please paste a video URL.")

    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Only http:// and https:// video URLs are supported.")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise ValueError("Invalid URL: missing hostname.")

    if hostname in BLOCKED_HOSTNAMES or hostname.endswith(".local") or hostname.endswith(".internal"):
        raise ValueError("Localhost and internal network URLs are blocked for security.")

    # Direct IP literal check
    try:
        if _is_forbidden_ip(hostname):
            raise ValueError("Private, loopback, or reserved IP URLs are blocked for security.")
        return cleaned
    except ValueError as exc:
        if "blocked for security" in str(exc):
            raise

    # Resolve DNS to prevent DNS-rebinding/literal-bypass SSRF
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
        except socket.gaierror as exc:
            raise ValueError(
                f"Could not resolve host '{hostname}'. Check your internet connection and verify the link."
            ) from exc
        for info in infos:
            ip_str = info[4][0]
            if _is_forbidden_ip(ip_str):
                raise ValueError(
                    f"URL host '{hostname}' resolves to a private or local IP ({ip_str}), which is blocked."
                )

    return cleaned


def sanitize_filename(raw_name: str, fallback: str = "video") -> str:
    """Strip path segments and unsafe characters, preserving lowercase extension."""
    base = Path(raw_name or fallback).name
    stem = Path(base).stem
    ext = Path(base).suffix.lower()
    safe_stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", stem).strip("._-") or fallback
    safe_stem = safe_stem[:80]
    safe_ext = re.sub(r"[^a-z0-9.]", "", ext)[:10]
    return f"{safe_stem}{safe_ext}"


def validate_upload_extension(filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        allowed = ", ".join(sorted(e.upper().lstrip(".") for e in ALLOWED_VIDEO_EXTENSIONS))
        raise ValueError(
            f"Unsupported file type '{ext or 'unknown'}'. Please upload an {allowed} video file."
        )
    return ext
