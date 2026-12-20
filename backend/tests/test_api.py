"""Integration tests for FastAPI endpoints, persistence, settings, and cascading delete."""

from pathlib import Path

from fastapi.testclient import TestClient

from app import config, database
from app.main import create_app


def test_project_upload_settings_and_delete_removes_media(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("STORAGE_PATH", str(tmp_path / "storage"))
    config.reset_settings_cache()
    database.reset_db_globals()

    app = create_app()
    database.init_db()
    client = TestClient(app)

    # Health check
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["ffmpeg"] is True
    assert health["ffprobe"] is True

    # Settings roundtrip
    put_res = client.put("/api/settings", json={"default_clip_count": 12, "default_caption_style": "karaoke"})
    assert put_res.status_code == 200
    assert client.get("/api/settings").json()["default_clip_count"] == 12

    # Missing rights confirmation must fail cleanly
    no_rights = client.post(
        "/api/projects/from-upload",
        files={"file": ("sample.mp4", b"fake-mp4-bytes", "video/mp4")},
        data={"rights_confirmed": "false"},
    )
    assert no_rights.status_code == 400

    # SSRF URL must fail cleanly
    ssrf = client.post(
        "/api/projects/from-url",
        json={"url": "http://127.0.0.1:8000/internal.mp4", "rights_confirmed": True},
    )
    assert ssrf.status_code == 400

    # Valid upload creates project + stored file + queued job
    up = client.post(
        "/api/projects/from-upload",
        files={"file": ("my_talk.mp4", b"0" * 1024, "video/mp4")},
        data={
            "prompt": "Find funniest moments",
            "target_clip_count": "6",
            "min_duration_sec": "15",
            "max_duration_sec": "60",
            "rights_confirmed": "true",
        },
    )
    assert up.status_code == 200
    proj = up.json()
    pid = proj["id"]
    pdir = tmp_path / "storage" / "projects" / pid
    assert (pdir / "source" / "source.mp4").exists()

    # Delete removes DB row AND stored media directory
    deleted = client.delete(f"/api/projects/{pid}")
    assert deleted.status_code == 200
    assert not pdir.exists()
    assert client.get(f"/api/projects/{pid}").status_code == 404

    database.reset_db_globals()
    config.reset_settings_cache()
