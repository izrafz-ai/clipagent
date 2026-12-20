"""Cross-platform configuration for ClipAgent backend and worker."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


def find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "backend").is_dir() and (parent / ".env.example").is_file():
            return parent
    return Path.cwd()


@dataclass
class Settings:
    repo_root: Path = field(default_factory=find_repo_root)
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-4-hydrogen"
    gemini_fallback_models: tuple[str, ...] = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    storage_dir: Path = field(default_factory=lambda: Path("storage"))
    max_upload_mb: int = 500
    max_duration_sec: int = 7200
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    cors_origins: tuple[str, ...] = ("http://localhost:3000", "http://127.0.0.1:3000")
    worker_poll_interval_sec: float = 1.0

    def __post_init__(self) -> None:
        if not self.storage_dir.is_absolute():
            self.storage_dir = (self.repo_root / self.storage_dir).resolve()
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        (self.storage_dir / "projects").mkdir(parents=True, exist_ok=True)

    @property
    def db_path(self) -> Path:
        return self.storage_dir / "clipagent.db"

    @property
    def db_url(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def project_dir(self, project_id: str) -> Path:
        path = (self.storage_dir / "projects" / project_id).resolve()
        if self.storage_dir not in path.parents:
            raise ValueError("Invalid project path traversal detected.")
        return path

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> "Settings":
        root = find_repo_root()
        target = env_file or (root / ".env")
        if target.exists():
            load_dotenv(target, override=False)

        raw_key = (os.getenv("GEMINI_API_KEY") or "").strip()
        if raw_key in {"", "your_gemini_api_key_here"}:
            api_key = None
        else:
            api_key = raw_key

        fallbacks = tuple(
            m.strip()
            for m in os.getenv(
                "GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite"
            ).split(",")
            if m.strip()
        )
        origins = tuple(
            o.strip()
            for o in os.getenv(
                "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
            ).split(",")
            if o.strip()
        )

        return cls(
            repo_root=root,
            gemini_api_key=api_key,
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").strip(),
            gemini_fallback_models=fallbacks,
            whisper_model=os.getenv("WHISPER_MODEL", "small").strip(),
            whisper_device=os.getenv("WHISPER_DEVICE", "cpu").strip(),
            whisper_compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip(),
            storage_dir=Path(os.getenv("STORAGE_PATH", "storage")),
            max_upload_mb=int(os.getenv("MAX_UPLOAD_MB", "500")),
            max_duration_sec=int(os.getenv("MAX_DURATION_SEC", "7200")),
            backend_host=os.getenv("BACKEND_HOST", "127.0.0.1").strip(),
            backend_port=int(os.getenv("BACKEND_PORT", "8000")),
            cors_origins=origins,
            worker_poll_interval_sec=float(os.getenv("WORKER_POLL_INTERVAL_SEC", "1.0")),
        )


_SETTINGS_CACHE: Settings | None = None


def get_settings() -> Settings:
    global _SETTINGS_CACHE
    if _SETTINGS_CACHE is None:
        _SETTINGS_CACHE = Settings.from_env()
    return _SETTINGS_CACHE


def reset_settings_cache() -> None:
    global _SETTINGS_CACHE
    _SETTINGS_CACHE = None
