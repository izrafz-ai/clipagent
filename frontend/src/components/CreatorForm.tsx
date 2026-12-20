"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  Film,
  Link2,
  Loader2,
  Sparkles,
  Upload,
  Video,
} from "lucide-react";
import { api } from "@/lib/api";
import { detectSourceFromUrl, formatBytes } from "@/lib/format";
import type { CaptionStyle, FramingMode, HealthInfo } from "@/lib/types";
import { Badge, Button, Card, Input, Select } from "@/components/ui/primitives";

const FOCUS_PRESETS = [
  "Viral moments",
  "Funniest",
  "Arguments",
  "Educational",
  "Emotional",
  "Quotable",
];

const PLATFORMS = ["YouTube Shorts", "TikTok", "Instagram Reels"];
const LANGUAGES = ["Auto", "English", "Malay", "Indonesian"];

export function CreatorForm() {
  const router = useRouter();
  const fileRef = useRef<HTMLInputElement>(null);

  const [prompt, setPrompt] = useState("Turn this video into viral clips for YouTube Shorts.");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);

  const [clipCount, setClipCount] = useState(9);
  const [minDur, setMinDur] = useState(15);
  const [maxDur, setMaxDur] = useState(60);
  const [platform, setPlatform] = useState("YouTube Shorts");
  const [language, setLanguage] = useState("Auto");
  const [focusPreset, setFocusPreset] = useState("Viral moments");
  const [framingMode, setFramingMode] = useState<FramingMode>("smart_crop");
  const [captionStyle, setCaptionStyle] = useState<CaptionStyle>("hormozi");
  const [rightsConfirmed, setRightsConfirmed] = useState(false);

  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.health().then(setHealth).catch(() => {});
    api
      .getSettings()
      .then((s) => {
        setPlatform(s.default_platform);
        setLanguage(s.default_language);
        setFocusPreset(s.default_focus_preset);
        setClipCount(s.default_clip_count);
        setMinDur(s.default_min_duration_sec);
        setMaxDur(s.default_max_duration_sec);
        setFramingMode(s.default_framing_mode);
        setCaptionStyle(s.default_caption_style);
      })
      .catch(() => {});
  }, []);

  const detected = detectSourceFromUrl(url);

  const handleFilePick = (picked: File | null) => {
    if (!picked) return;
    const ext = picked.name.split(".").pop()?.toLowerCase() || "";
    if (!["mp4", "mov", "webm"].includes(ext)) {
      setError("Unsupported file type. Please choose an MP4, MOV, or WebM video.");
      return;
    }
    setError(null);
    setFile(picked);
    setUrl("");
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!file && !url.trim()) {
      setError("Paste a video URL or upload an MP4, MOV, or WebM file first.");
      return;
    }
    if (!rightsConfirmed) {
      setError('Please tick "I own this video or have permission to clip it." to continue.');
      return;
    }
    if (minDur > maxDur) {
      setError("Minimum clip duration cannot exceed maximum clip duration.");
      return;
    }

    setSubmitting(true);
    try {
      let project;
      if (file) {
        const fd = new FormData();
        fd.append("file", file);
        fd.append("prompt", prompt);
        fd.append("platform", platform);
        fd.append("language", language);
        fd.append("focus_preset", focusPreset);
        fd.append("target_clip_count", String(clipCount));
        fd.append("min_duration_sec", String(minDur));
        fd.append("max_duration_sec", String(maxDur));
        fd.append("framing_mode", framingMode);
        fd.append("caption_style", captionStyle);
        fd.append("rights_confirmed", "true");
        project = await api.createFromUpload(fd);
      } else {
        project = await api.createFromUrl({
          url: url.trim(),
          prompt,
          platform,
          language,
          focus_preset: focusPreset,
          target_clip_count: clipCount,
          min_duration_sec: minDur,
          max_duration_sec: maxDur,
          framing_mode: framingMode,
          caption_style: captionStyle,
          rights_confirmed: true,
        });
      }
      router.push(`/projects/${project.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start project.");
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-8 sm:py-10">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="mb-2 flex items-center gap-2">
            <Badge variant="accent">
              <Sparkles className="h-3 w-3" /> Creator Agent
            </Badge>
            {health && !health.gemini_configured && (
              <Badge variant="warn">
                <AlertTriangle className="h-3 w-3" /> Heuristic Mode (No Gemini Key)
              </Badge>
            )}
            {health && health.gemini_configured && (
              <Badge variant="success">
                <CheckCircle2 className="h-3 w-3" /> Gemini Connected
              </Badge>
            )}
          </div>
          <h1 className="text-3xl font-extrabold tracking-tight text-white sm:text-4xl">
            Make something today
          </h1>
          <p className="mt-1.5 text-sm text-zinc-400">
            Paste a link or drop a video. ClipAgent transcribes, scores the strongest moments, reframes to 9:16, and burns animated word-by-word captions.
          </p>
        </div>
      </div>

      {health && !health.gemini_configured && (
        <div className="mb-5 flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
          <div>
            <strong>Heuristic mode is active.</strong> Add <code>GEMINI_API_KEY</code> to <code>.env</code> to unlock Gemini AI moment analysis &amp; titles. Without a key, clips are ranked using transcript density, questions/exclamations, loudness peaks, and scene changes.
          </div>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-5">
        <Card className="p-5 sm:p-6">
          <label className="mb-2 block text-xs font-semibold uppercase tracking-wider text-zinc-400">
            Creative Instruction
          </label>
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            rows={3}
            placeholder="Turn this video into viral clips for YouTube Shorts. Focus on the funniest and most surprising moments."
            className="w-full resize-none rounded-xl border border-white/12 bg-[#0b0e15] px-4 py-3 text-sm leading-relaxed text-zinc-100 placeholder:text-zinc-500 focus:border-[#f5c518]/60 focus:outline-none focus:ring-2 focus:ring-[#f5c518]/20"
          />

          <div className="mt-4 flex flex-wrap gap-2">
            {FOCUS_PRESETS.map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => setFocusPreset(preset)}
                className={`rounded-full border px-3 py-1 text-xs font-semibold transition-all cursor-pointer ${
                  focusPreset === preset
                    ? "border-[#f5c518]/50 bg-[#f5c518]/15 text-[#ffd84d]"
                    : "border-white/10 bg-white/4 text-zinc-400 hover:border-white/20 hover:text-zinc-200"
                }`}
              >
                {preset}
              </button>
            ))}
          </div>

          <div className="mt-6 grid gap-4 md:grid-cols-2">
            {/* URL input */}
            <div className="rounded-xl border border-white/10 bg-[#0c1017] p-4">
              <div className="mb-2 flex items-center justify-between">
                <label className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-zinc-400">
                  <Link2 className="h-3.5 w-3.5" /> Paste Video URL
                </label>
                {detected && (
                  <Badge variant="info">
                    {detected === "youtube"
                      ? "YouTube detected"
                      : detected === "twitch"
                      ? "Twitch detected"
                      : "Direct video URL"}
                  </Badge>
                )}
              </div>
              <Input
                value={url}
                onChange={(e) => {
                  setUrl(e.target.value);
                  if (e.target.value.trim()) setFile(null);
                }}
                placeholder="https://youtube.com/watch?v=... or Twitch VOD / .mp4"
              />
              <p className="mt-2 text-[11px] text-zinc-500">
                Supports YouTube, Twitch VODs, and direct MP4/MOV/WebM URLs via yt-dlp.
              </p>
            </div>

            {/* Drag & drop upload */}
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                handleFilePick(e.dataTransfer.files?.[0] || null);
              }}
              onClick={() => fileRef.current?.click()}
              className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed p-4 text-center transition-colors ${
                dragging
                  ? "border-[#f5c518] bg-[#f5c518]/10"
                  : file
                  ? "border-emerald-500/40 bg-emerald-500/8"
                  : "border-white/14 bg-[#0c1017] hover:border-white/25 hover:bg-white/3"
              }`}
            >
              <input
                ref={fileRef}
                type="file"
                accept=".mp4,.mov,.webm,video/mp4,video/quicktime,video/webm"
                className="hidden"
                onChange={(e) => handleFilePick(e.target.files?.[0] || null)}
              />
              {file ? (
                <>
                  <Film className="mb-1.5 h-6 w-6 text-emerald-400" />
                  <div className="max-w-full truncate text-sm font-semibold text-white">
                    {file.name}
                  </div>
                  <div className="mt-0.5 text-xs text-zinc-400">
                    {formatBytes(file.size)} • Click to replace
                  </div>
                </>
              ) : (
                <>
                  <Upload className="mb-1.5 h-6 w-6 text-zinc-400" />
                  <div className="text-sm font-semibold text-zinc-200">
                    Upload video (drag &amp; drop)
                  </div>
                  <div className="mt-0.5 text-[11px] text-zinc-500">
                    MP4, MOV, or WebM • up to {health?.max_upload_mb ?? 500} MB
                  </div>
                </>
              )}
            </div>
          </div>
        </Card>

        {/* Settings panel */}
        <Card className="p-5 sm:p-6">
          <div className="mb-4 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-zinc-400">
            <Video className="h-3.5 w-3.5" /> Clip &amp; Render Settings
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label className="mb-1.5 block text-xs text-zinc-400">
                Number of clips: <span className="font-bold text-white">{clipCount}</span>
              </label>
              <input
                type="range"
                min={3}
                max={16}
                value={clipCount}
                onChange={(e) => setClipCount(Number(e.target.value))}
                className="mt-2 w-full accent-[#f5c518]"
              />
              <div className="flex justify-between text-[10px] text-zinc-500">
                <span>3</span>
                <span>16</span>
              </div>
            </div>

            <div>
              <label className="mb-1.5 block text-xs text-zinc-400">Min duration (sec)</label>
              <Input
                type="number"
                min={15}
                max={90}
                value={minDur}
                onChange={(e) => setMinDur(Number(e.target.value))}
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs text-zinc-400">Max duration (sec)</label>
              <Input
                type="number"
                min={15}
                max={90}
                value={maxDur}
                onChange={(e) => setMaxDur(Number(e.target.value))}
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs text-zinc-400">Platform</label>
              <Select value={platform} onChange={(e) => setPlatform(e.target.value)}>
                {PLATFORMS.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </Select>
            </div>

            <div>
              <label className="mb-1.5 block text-xs text-zinc-400">Language</label>
              <Select value={language} onChange={(e) => setLanguage(e.target.value)}>
                {LANGUAGES.map((l) => (
                  <option key={l} value={l}>
                    {l}
                  </option>
                ))}
              </Select>
            </div>

            <div>
              <label className="mb-1.5 block text-xs text-zinc-400">Focus preset</label>
              <Select value={focusPreset} onChange={(e) => setFocusPreset(e.target.value)}>
                {FOCUS_PRESETS.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </Select>
            </div>

            <div>
              <label className="mb-1.5 block text-xs text-zinc-400">Framing mode</label>
              <Select
                value={framingMode}
                onChange={(e) => setFramingMode(e.target.value as FramingMode)}
              >
                <option value="smart_crop">Smart Crop (Face Track)</option>
                <option value="center_crop">Center Crop</option>
                <option value="blur_fit">Blur Fit (Full Frame)</option>
              </Select>
            </div>

            <div>
              <label className="mb-1.5 block text-xs text-zinc-400">Caption style</label>
              <Select
                value={captionStyle}
                onChange={(e) => setCaptionStyle(e.target.value as CaptionStyle)}
              >
                <option value="hormozi">Hormozi (Bold Yellow Pop)</option>
                <option value="minimal_white">Minimal White</option>
                <option value="karaoke">Karaoke Fill</option>
              </Select>
            </div>
          </div>

          <div className="mt-6 flex flex-col gap-4 border-t border-white/8 pt-5 sm:flex-row sm:items-center sm:justify-between">
            <label className="flex cursor-pointer items-center gap-2.5 text-sm text-zinc-300">
              <input
                type="checkbox"
                checked={rightsConfirmed}
                onChange={(e) => setRightsConfirmed(e.target.checked)}
                className="h-4 w-4 rounded accent-[#f5c518]"
              />
              <span>I own this video or have permission to clip it.</span>
            </label>

            <Button type="submit" size="lg" disabled={submitting}>
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" /> Starting…
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" /> Generate Clips
                </>
              )}
            </Button>
          </div>

          {error && (
            <div className="mt-4 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
              {error}
            </div>
          )}
        </Card>
      </form>
    </div>
  );
}
