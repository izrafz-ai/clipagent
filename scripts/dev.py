"""Cross-platform development supervisor for ClipAgent (starts FastAPI + worker + Next.js).

Works identically on macOS, Windows, and Linux without bash-only scripts.
Usage:
    python scripts/dev.py
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"


def _find_backend_python() -> str:
    if os.name == "nt":
        venv_py = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
    else:
        venv_py = BACKEND_DIR / ".venv" / "bin" / "python"
    return str(venv_py) if venv_py.exists() else sys.executable


def _find_npm() -> tuple[str, dict[str, str]]:
    env = os.environ.copy()
    local_node_bin = ROOT / ".tools" / "node" / ("Scripts" if os.name == "nt" else "bin")
    if not (local_node_bin / ("npm.cmd" if os.name == "nt" else "npm")).exists():
        local_node_bin = ROOT / ".tools" / "node" / "bin"
    if local_node_bin.is_dir():
        env["PATH"] = str(local_node_bin) + os.pathsep + env.get("PATH", "")

    npm = shutil.which("npm", path=env.get("PATH"))
    if not npm:
        raise RuntimeError(
            "npm was not found. Install Node.js 20+ (https://nodejs.org) or place portable Node in .tools/node."
        )
    return npm, env


def main() -> int:
    py = _find_backend_python()
    npm, node_env = _find_npm()
    backend_env = os.environ.copy()
    backend_env["PYTHONPATH"] = str(BACKEND_DIR)

    # Read optional ports from .env
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            k, v = stripped.split("=", 1)
            k = k.strip()
            v = v.strip()
            backend_env.setdefault(k, v)
            node_env.setdefault(k, v)

    backend_port = backend_env.get("BACKEND_PORT", "8000")
    frontend_port = node_env.get("FRONTEND_PORT", "3000")

    procs: list[tuple[str, subprocess.Popen]] = []

    def _shutdown(*_args) -> None:
        print("\n[ClipAgent] Shutting down services…", flush=True)
        for name, proc in procs:
            if proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
        deadline = time.time() + 5
        for _name, proc in procs:
            while proc.poll() is None and time.time() < deadline:
                time.sleep(0.1)
            if proc.poll() is None:
                try:
                    proc.kill()
                except Exception:
                    pass

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    print(f"[ClipAgent] Starting FastAPI backend on http://127.0.0.1:{backend_port}", flush=True)
    procs.append(
        (
            "backend",
            subprocess.Popen(
                [py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", backend_port],
                cwd=str(BACKEND_DIR),
                env=backend_env,
            ),
        )
    )

    print("[ClipAgent] Starting SQLite background worker…", flush=True)
    procs.append(
        (
            "worker",
            subprocess.Popen([py, "-m", "app.worker"], cwd=str(BACKEND_DIR), env=backend_env),
        )
    )

    print(f"[ClipAgent] Starting Next.js frontend on http://localhost:{frontend_port}", flush=True)
    procs.append(
        (
            "frontend",
            subprocess.Popen(
                [npm, "run", "dev", "--", "-p", frontend_port],
                cwd=str(FRONTEND_DIR),
                env=node_env,
            ),
        )
    )

    try:
        while True:
            for name, proc in procs:
                code = proc.poll()
                if code is not None:
                    print(f"[ClipAgent] Process '{name}' exited with code {code}.", flush=True)
                    _shutdown()
                    return code
            time.sleep(0.5)
    except KeyboardInterrupt:
        _shutdown()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
