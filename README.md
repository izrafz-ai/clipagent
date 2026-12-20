# ClipAgent

**Local AI video-clipping studio** that turns long talking-head videos, podcasts, or VODs into scored, reframed **1080×1920 vertical clips** with **animated word-by-word captions** — running locally on Windows and macOS with Next.js, FastAPI, SQLite, FFmpeg, `yt-dlp`, `faster-whisper`, OpenCV, and Google Gemini.

---

## Features

- **URL & File Ingest:** Paste a YouTube, Twitch VOD, or direct MP4/MOV/WebM link (via `yt-dlp` with budget-aware H.264/MP4 selection that fits within `MAX_UPLOAD_MB`, automatic `.part`/orphan cleanup on failure or cancel, and SSRF protection) or drag-and-drop a local video file.
- **Storage & Auto-Cleanup:** Automatically deletes the large temporary `audio_16k.wav` right after transcription (configurable in **Settings**), plus an optional toggle to auto-delete the raw source video once all queued clips finish rendering. Deleting a project from **My Projects** removes both DB rows and stored files on disk.
- **Local Word-Level Transcription:** `faster-whisper` (`small`, CPU `int8`, VAD filtering) extracts segments and exact word timestamps locally inside SQLite.
- **Audio & Visual Signal Extraction:** FFmpeg computes RMS loudness energy peaks, silence/pause intervals, and scene-change timestamps.
- **AI Clip Detection & Scoring:** Google Gemini API (`google-genai`) analyzes overlapping transcript windows + signals to return ranked, self-contained moments with **Score /100**, **Hook / Flow / Value letter grades**, verbatim opening hook, and *"Why this clip"*. Automatically snaps boundaries to sentence/word/pause edges and removes overlapping duplicates. Falls back transparently to a labeled **Heuristic Mode** when `GEMINI_API_KEY` is missing.
- **Clip Picker & Preview:** Sort by Score, Hook, or Timestamp; preview any segment directly from the source video via HTTP Range streaming (`206 Partial Content`).
- **Selective 1080×1920 Rendering:** Only selected clips render sequentially in a SQLite-polling Python worker (no Redis required). Exports **captioned MP4**, **clean MP4**, **ASS**, **SRT**, and **ZIP** bundles with loudness normalization (`loudnorm`) and `faststart`.
- **Framing Modes:** **Smart Crop** (bundled OpenCV YuNet ONNX face detector + multi-face active-speaker mouth-motion tracking with hysteresis, Haar cascade fallback, and smoothed EMA crop trajectory falling back to Center Crop when no face is found), **Center Crop**, and **Blur Fit**.
- **Animated Captions:** 3–5 word cues in **Hormozi** (bold uppercase + yellow active word highlight), **Minimal White**, and **Karaoke** (`\kf` progressive fill).
- **Clip Editor & Persistence:** 9:16 preview with synced caption overlay, trim sliders/inputs, editable timestamped captions, style/size/vertical offset controls, title/description/hashtags copy buttons, and **versioned re-renders** (`v2`, `v3`, …).

---

## Prerequisites

- **Python 3.11+** (recommended: [uv](https://docs.astral.sh/uv/))
- **Node.js 20+** and `npm`
- **FFmpeg & `ffprobe` compiled with `libass` and `libx264`**
  - **Automatic fallback:** `static-ffmpeg` is installed in the backend venv and downloads a `libass`+`libx264` binary automatically on first use if FFmpeg isn't on your system `PATH`.
  - **macOS (recommended):** `brew install ffmpeg`
  - **Windows (recommended):** `winget install Gyan.FFmpeg` (restart your terminal after installing)

---

## Quick Setup

### 1. Backend Environment
```bash
cd backend
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows (PowerShell):
# .venv\Scripts\Activate.ps1

pip install -e ".[dev]"
```

### 2. Frontend Dependencies
```bash
cd frontend
npm install
```

### 3. Configure `.env`
Copy `.env.example` to `.env` in the repository root:

- **macOS/Linux:** `cp .env.example .env`
- **Windows:** `copy .env.example .env`

#### Getting a Gemini API Key (Free Tier Works)
1. Go to https://aistudio.google.com/apikey and sign in.
2. Click **Create API key** and copy it.
3. Paste it into `.env` as `GEMINI_API_KEY=your_key_here` (never commit `.env`).
4. Optional overrides in `.env`:
   - `GEMINI_MODEL=gemini-4-hydrogen`
   - `GEMINI_FALLBACK_MODELS=gemini-3.5-flash-lite,gemini-3.1-flash-lite`
   - `WHISPER_MODEL=small` (`tiny` / `base` for even faster CPU transcription, `medium` for higher accuracy)
   - `MAX_UPLOAD_MB=500`, `MAX_DURATION_SEC=7200`

*(If `GEMINI_API_KEY` is blank, ClipAgent still works using the clearly labeled heuristic analyzer.)*

---

## Running ClipAgent (One Command)

From the repository root, run the cross-platform Python supervisor (starts **FastAPI `:8000`**, **SQLite worker**, and **Next.js `:3000`** together):

```bash
python scripts/dev.py
```

*(If using the backend venv directly: `backend/.venv/bin/python scripts/dev.py` on macOS/Linux or `backend\.venv\Scripts\python.exe scripts\dev.py` on Windows.)*

Open **http://localhost:3000**. Press `Ctrl+C` to stop all three processes cleanly.

---

## Updating `yt-dlp`

YouTube and Twitch change extraction formats frequently. Update `yt-dlp` inside the backend venv anytime downloads fail:

```bash
pip install -U yt-dlp
```

---

## Running Tests & Checks

```bash
# Backend unit & integration tests
cd backend
pytest -v

# Frontend type check, lint & production build
cd ../frontend
npm run typecheck
npm run lint
npm run build
```

A ready-to-enable GitHub Actions workflow template lives at [`docs/ci-workflow.yml`](docs/ci-workflow.yml); copy it to `.github/workflows/ci.yml` to run backend `pytest` and frontend checks automatically on push/PR.

---

## Troubleshooting

- **FFmpeg / `libass` missing:** Open **Settings** in the UI to inspect live diagnostics (`/api/health`). Install full FFmpeg (`brew install ffmpeg` or `winget install Gyan.FFmpeg`) or let `static-ffmpeg` download it automatically.
- **First Whisper run feels slow:** `faster-whisper` downloads the `small` model (~460 MB) once and caches it locally. Subsequent runs load in a few seconds. Use `WHISPER_MODEL=base` in `.env` on low-RAM laptops.
- **YouTube/Twitch sign-in or bot block:** Update `yt-dlp` (`pip install -U yt-dlp`) or download the file manually and drag-and-drop it into ClipAgent.
- **Gemini `503` high demand:** ClipAgent automatically fails over to `GEMINI_FALLBACK_MODELS` (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`), and falls back to labeled heuristic mode if all models are unavailable.
- **Port 3000 or 8000 already in use:** Override `BACKEND_PORT` / `FRONTEND_PORT` and `NEXT_PUBLIC_API_URL` in `.env`.
- **Re-starting cleanly:** All projects, transcripts, and exports live under `/storage` (`storage/clipagent.db` and `storage/projects/`). Restarting preserves everything. Deleting a project from **My Projects** removes both DB rows and stored files.

---

## Architecture & Future Extensions

The codebase keeps processing decoupled behind a SQLite `render_jobs` queue and local `/storage` folder so future versions can cleanly swap in user auth, cloud object storage (S3/R2), Redis/Celery workers, credit billing, and direct YouTube/TikTok posting.
