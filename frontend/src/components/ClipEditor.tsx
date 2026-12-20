"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  Check,
  Copy,
  Download,
  FileText,
  Loader2,
  Pause,
  Play,
  RefreshCw,
  Repeat,
  Save,
} from "lucide-react";
import { api, mediaUrl } from "@/lib/api";
import { formatTimePrecise, formatTimestamp, gradeColorClass } from "@/lib/format";
import type { CaptionCue, CaptionStyle, ClipInfo, FramingMode, ProjectInfo } from "@/lib/types";
import { Badge, Button, Card, Input, Progress, Select } from "@/components/ui/primitives";

export function ClipEditor({
  initialClip,
  project,
  onToast,
}: {
  initialClip: ClipInfo;
  project: ProjectInfo;
  onToast: (msg: string) => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [clip, setClip] = useState<ClipInfo>(initialClip);
  const [startTime, setStartTime] = useState(initialClip.start_time);
  const [endTime, setEndTime] = useState(initialClip.end_time);
  const [captions, setCaptions] = useState<CaptionCue[]>(initialClip.captions || []);
  const [captionStyle, setCaptionStyle] = useState<CaptionStyle>(initialClip.caption_style);
  const [captionSize, setCaptionSize] = useState(initialClip.caption_size || 72);
  const [captionPosY, setCaptionPosY] = useState(initialClip.caption_position_y || 280);
  const [framingMode, setFramingMode] = useState<FramingMode>(initialClip.framing_mode);
  const [title, setTitle] = useState(initialClip.title);
  const [description, setDescription] = useState(initialClip.description);
  const [hashtagsText, setHashtagsText] = useState((initialClip.hashtags || []).join(" "));

  const [playing, setPlaying] = useState(false);
  const [loop, setLoop] = useState(true);
  const [currentTime, setCurrentTime] = useState(0);
  const [saving, setSaving] = useState(false);
  const [rerendering, setRerendering] = useState(false);
  const [useExportVideo, setUseExportVideo] = useState(Boolean(initialClip.latest_export));

  const srcDur = project.source?.duration_sec || Math.max(endTime + 10, 60);
  const clipDur = Math.max(0.5, endTime - startTime);

  // Poll while rendering
  useEffect(() => {
    if (clip.status !== "queued" && clip.status !== "rendering") return;
    const id = setInterval(async () => {
      try {
        const fresh = await api.getClip(clip.id);
        setClip(fresh);
        if (fresh.status === "rendered") {
          setRerendering(false);
          setUseExportVideo(true);
          onToast(`Rendered v${fresh.latest_export?.version ?? ""} ready!`);
        } else if (fresh.status === "failed") {
          setRerendering(false);
          onToast(`Render failed: ${fresh.render_error || "unknown error"}`);
        }
      } catch {
        // ignore transient poll error
      }
    }, 1500);
    return () => clearInterval(id);
  }, [clip.id, clip.status, onToast]);

  const activeVideoSrc = useMemo(() => {
    if (useExportVideo && clip.latest_export) {
      return mediaUrl(clip.latest_export.clean_url);
    }
    return mediaUrl(project.source?.stream_url);
  }, [useExportVideo, clip.latest_export, project.source?.stream_url]);

  // Relative playback position (0..clipDur)
  const relTime = useExportVideo && clip.latest_export ? currentTime : Math.max(0, currentTime - startTime);

  const activeCue = useMemo(
    () => captions.find((c) => relTime >= c.start && relTime <= c.end + 0.08) || null,
    [captions, relTime]
  );

  const activeWordIdx = useMemo(() => {
    if (!activeCue) return -1;
    const words = activeCue.words || [];
    const idx = words.findIndex((w) => relTime >= w.start && relTime <= w.end + 0.05);
    return idx;
  }, [activeCue, relTime]);

  const handleTimeUpdate = () => {
    const v = videoRef.current;
    if (!v) return;
    setCurrentTime(v.currentTime);
    if (!(useExportVideo && clip.latest_export) && v.currentTime >= endTime) {
      if (loop) {
        v.currentTime = startTime;
        v.play().catch(() => {});
      } else {
        v.pause();
        setPlaying(false);
      }
    }
  };

  const togglePlay = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) {
      if (!(useExportVideo && clip.latest_export) && (v.currentTime < startTime || v.currentTime >= endTime)) {
        v.currentTime = startTime;
      }
      v.play().then(() => setPlaying(true)).catch(() => {});
    } else {
      v.pause();
      setPlaying(false);
    }
  };

  const seekRelative = (targetRel: number) => {
    const v = videoRef.current;
    if (!v) return;
    const clamped = Math.max(0, Math.min(clipDur, targetRel));
    v.currentTime = useExportVideo && clip.latest_export ? clamped : startTime + clamped;
    setCurrentTime(v.currentTime);
  };

  const handleCaptionEdit = (idx: number, newText: string) => {
    setCaptions((prev) =>
      prev.map((c, i) => {
        if (i !== idx) return c;
        const tokens = newText.trim().split(/\s+/).filter(Boolean);
        const span = Math.max(0.15, c.end - c.start);
        const step = tokens.length ? span / tokens.length : span;
        return {
          ...c,
          text: newText,
          words: tokens.map((tok, wi) => ({
            word: tok,
            start: Number((c.start + wi * step).toFixed(3)),
            end: Number((c.start + (wi + 1) * step).toFixed(3)),
          })),
        };
      })
    );
  };

  const saveChanges = async (andRerender: boolean) => {
    setSaving(true);
    try {
      const hashtags = hashtagsText
        .split(/\s+/)
        .map((t) => t.trim())
        .filter(Boolean)
        .map((t) => (t.startsWith("#") ? t : `#${t}`));
      const updated = await api.updateClip(clip.id, {
        title,
        description,
        hashtags,
        start_time: startTime,
        end_time: endTime,
        captions,
        caption_style: captionStyle,
        caption_size: captionSize,
        caption_position_y: captionPosY,
        framing_mode: framingMode,
      });
      setClip(updated);
      setCaptions(updated.captions);
      if (andRerender) {
        setRerendering(true);
        const queued = await api.rerenderClip(clip.id);
        setClip(queued);
        onToast("Saved edits and queued a new export version.");
      } else {
        onToast("Changes saved.");
      }
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to save edits.");
    } finally {
      setSaving(false);
    }
  };

  const copyText = async (text: string, label: string) => {
    try {
      await navigator.clipboard.writeText(text);
      onToast(`Copied ${label}.`);
    } catch {
      onToast("Clipboard access unavailable.");
    }
  };

  const bottomOffsetPct = Math.max(6, Math.min(48, (captionPosY / 1920) * 100));
  const scaledFontPx = Math.max(13, Math.round(captionSize * 0.27));

  return (
    <div className="mx-auto max-w-[1440px] px-4 py-6 sm:px-6">
      {/* Top bar */}
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <Link
            href={`/projects/${project.id}`}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-white/12 bg-white/5 px-3 text-xs font-semibold text-zinc-200 hover:bg-white/10"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Picker
          </Link>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Badge variant="accent">Score {clip.overall_score}</Badge>
              <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${gradeColorClass(clip.hook_grade)}`}>
                Hook {clip.hook_grade}
              </span>
              {clip.latest_export && (
                <Badge variant="success">Export v{clip.latest_export.version}</Badge>
              )}
            </div>
            <h1 className="truncate text-lg font-bold text-white">{title}</h1>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" onClick={() => saveChanges(false)} disabled={saving}>
            <Save className="h-3.5 w-3.5" /> Save
          </Button>
          <Button size="sm" onClick={() => saveChanges(true)} disabled={saving || rerendering}>
            {rerendering ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" /> Rendering…
              </>
            ) : (
              <>
                <RefreshCw className="h-3.5 w-3.5" /> Re-render New Version
              </>
            )}
          </Button>
          {clip.latest_export && (
            <>
              <a
                href={`${mediaUrl(clip.latest_export.captioned_url)}?download=true`}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-emerald-500/20 px-3 text-xs font-semibold text-emerald-300 border border-emerald-500/35 hover:bg-emerald-500/30"
              >
                <Download className="h-3.5 w-3.5" /> MP4
              </a>
              <a
                href={`${mediaUrl(clip.latest_export.clean_url)}?download=true`}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/12 bg-white/5 px-3 text-xs font-semibold text-zinc-200 hover:bg-white/10"
              >
                Clean
              </a>
              <a
                href={`${mediaUrl(clip.latest_export.srt_url)}?download=true`}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/12 bg-white/5 px-3 text-xs font-semibold text-zinc-200 hover:bg-white/10"
              >
                <FileText className="h-3.5 w-3.5" /> SRT
              </a>
            </>
          )}
        </div>
      </div>

      {(clip.status === "queued" || clip.status === "rendering") && (
        <div className="mb-4 rounded-xl border border-[#f5c518]/30 bg-[#f5c518]/10 p-3.5">
          <div className="mb-1.5 flex items-center justify-between text-xs font-semibold text-[#ffd84d]">
            <span className="flex items-center gap-2">
              <Loader2 className="h-3.5 w-3.5 animate-spin" /> {clip.render_step || "Rendering…"}
            </span>
            <span>{clip.render_progress_pct}%</span>
          </div>
          <Progress value={clip.render_progress_pct} />
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[320px_minmax(0,1fr)_360px]">
        {/* Left: Style, Framing, Trim & Metadata */}
        <div className="space-y-4">
          <Card className="p-4 space-y-3.5">
            <div className="text-xs font-bold uppercase tracking-wider text-zinc-400">
              Caption &amp; Framing
            </div>
            <div>
              <label className="mb-1 block text-xs text-zinc-400">Caption style preset</label>
              <Select value={captionStyle} onChange={(e) => setCaptionStyle(e.target.value as CaptionStyle)}>
                <option value="hormozi">Hormozi (Bold Yellow Pop)</option>
                <option value="minimal_white">Minimal White</option>
                <option value="karaoke">Karaoke Fill</option>
              </Select>
            </div>
            <div>
              <label className="mb-1 flex justify-between text-xs text-zinc-400">
                <span>Caption size</span>
                <span className="text-white font-semibold">{captionSize}px</span>
              </label>
              <input
                type="range"
                min={42}
                max={108}
                value={captionSize}
                onChange={(e) => setCaptionSize(Number(e.target.value))}
                className="w-full accent-[#f5c518]"
              />
            </div>
            <div>
              <label className="mb-1 flex justify-between text-xs text-zinc-400">
                <span>Vertical position (bottom offset)</span>
                <span className="text-white font-semibold">{captionPosY}px</span>
              </label>
              <input
                type="range"
                min={100}
                max={820}
                value={captionPosY}
                onChange={(e) => setCaptionPosY(Number(e.target.value))}
                className="w-full accent-[#f5c518]"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-zinc-400">Framing mode</label>
              <Select value={framingMode} onChange={(e) => setFramingMode(e.target.value as FramingMode)}>
                <option value="smart_crop">Smart Crop (Face Track)</option>
                <option value="center_crop">Center Crop</option>
                <option value="blur_fit">Blur Fit (Full Frame)</option>
              </Select>
            </div>
          </Card>

          <Card className="p-4 space-y-3">
            <div className="text-xs font-bold uppercase tracking-wider text-zinc-400">
              Trim Segment ({clipDur.toFixed(1)}s)
            </div>
            <div>
              <label className="mb-1 flex justify-between text-xs text-zinc-400">
                <span>Start time</span>
                <span className="text-white tabular-nums">{formatTimePrecise(startTime)}</span>
              </label>
              <input
                type="range"
                min={0}
                max={Math.max(0.5, endTime - 1.5)}
                step={0.1}
                value={startTime}
                onChange={(e) => {
                  const v = Number(e.target.value);
                  setStartTime(v);
                  setUseExportVideo(false);
                }}
                className="w-full accent-[#f5c518]"
              />
              <Input
                type="number"
                step="0.1"
                value={startTime}
                onChange={(e) => {
                  setStartTime(Math.max(0, Number(e.target.value)));
                  setUseExportVideo(false);
                }}
                className="mt-1.5 h-8 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 flex justify-between text-xs text-zinc-400">
                <span>End time</span>
                <span className="text-white tabular-nums">{formatTimePrecise(endTime)}</span>
              </label>
              <input
                type="range"
                min={Math.min(srcDur, startTime + 1.5)}
                max={srcDur}
                step={0.1}
                value={endTime}
                onChange={(e) => {
                  setEndTime(Number(e.target.value));
                  setUseExportVideo(false);
                }}
                className="w-full accent-[#f5c518]"
              />
              <Input
                type="number"
                step="0.1"
                value={endTime}
                onChange={(e) => {
                  setEndTime(Math.min(srcDur, Number(e.target.value)));
                  setUseExportVideo(false);
                }}
                className="mt-1.5 h-8 text-xs"
              />
            </div>
          </Card>

          <Card className="p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-zinc-400">
                Post Metadata
              </span>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => copyText(`${title}\n\n${description}\n\n${hashtagsText}`, "all metadata")}
              >
                <Copy className="h-3 w-3" /> Copy All
              </Button>
            </div>
            <div>
              <div className="mb-1 flex justify-between text-xs text-zinc-400">
                <span>Title</span>
                <button type="button" onClick={() => copyText(title, "title")} className="hover:text-white cursor-pointer">
                  Copy
                </button>
              </div>
              <Input value={title} onChange={(e) => setTitle(e.target.value)} className="h-9 text-xs" />
              {clip.title_options?.length > 1 && (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {clip.title_options.map((opt, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => setTitle(opt)}
                      className="rounded border border-white/10 bg-white/4 px-2 py-0.5 text-[10px] text-zinc-400 hover:text-white cursor-pointer"
                    >
                      Option {i + 1}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div>
              <div className="mb-1 flex justify-between text-xs text-zinc-400">
                <span>Description</span>
                <button type="button" onClick={() => copyText(description, "description")} className="hover:text-white cursor-pointer">
                  Copy
                </button>
              </div>
              <textarea
                rows={3}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full rounded-lg border border-white/12 bg-[#0c0f16] p-2.5 text-xs text-zinc-100 focus:border-[#f5c518]/60 focus:outline-none"
              />
            </div>
            <div>
              <div className="mb-1 flex justify-between text-xs text-zinc-400">
                <span>Hashtags</span>
                <button type="button" onClick={() => copyText(hashtagsText, "hashtags")} className="hover:text-white cursor-pointer">
                  Copy
                </button>
              </div>
              <Input value={hashtagsText} onChange={(e) => setHashtagsText(e.target.value)} className="h-9 text-xs" />
            </div>
          </Card>
        </div>

        {/* Center: 9:16 Live Preview + Synced Caption Overlay */}
        <Card className="flex flex-col items-center justify-between p-5">
          <div className="mb-3 flex w-full items-center justify-between text-xs text-zinc-400">
            <span>9:16 Vertical Preview</span>
            {clip.latest_export && (
              <div className="flex rounded-lg border border-white/10 bg-[#0b0e15] p-0.5">
                <button
                  type="button"
                  onClick={() => setUseExportVideo(true)}
                  className={`rounded-md px-2.5 py-1 font-semibold cursor-pointer ${useExportVideo ? "bg-white/12 text-white" : "text-zinc-500"}`}
                >
                  Rendered v{clip.latest_export.version}
                </button>
                <button
                  type="button"
                  onClick={() => setUseExportVideo(false)}
                  className={`rounded-md px-2.5 py-1 font-semibold cursor-pointer ${!useExportVideo ? "bg-white/12 text-white" : "text-zinc-500"}`}
                >
                  Source Trim
                </button>
              </div>
            )}
          </div>

          <div className="relative aspect-[9/16] w-full max-w-[330px] overflow-hidden rounded-2xl border border-white/15 bg-black shadow-2xl">
            <video
              ref={videoRef}
              key={activeVideoSrc}
              src={activeVideoSrc}
              poster={clip.latest_export?.thumbnail_url ? mediaUrl(clip.latest_export.thumbnail_url) : undefined}
              preload="metadata"
              loop={loop && useExportVideo && Boolean(clip.latest_export)}
              playsInline
              onTimeUpdate={handleTimeUpdate}
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onClick={togglePlay}
              className="h-full w-full cursor-pointer object-cover"
            />

            {/* Live synced caption overlay */}
            {activeCue && (
              <div
                className="pointer-events-none absolute inset-x-4 text-center leading-tight"
                style={{ bottom: `${bottomOffsetPct}%` }}
              >
                <span
                  className={
                    captionStyle === "minimal_white"
                      ? "font-semibold text-white drop-shadow-[0_2px_6px_rgba(0,0,0,0.95)]"
                      : "font-black uppercase tracking-tight text-white [text-shadow:_-2px_-2px_0_#000,_2px_-2px_0_#000,_-2px_2px_0_#000,_2px_2px_0_#000,_0_4px_10px_rgba(0,0,0,0.85)]"
                  }
                  style={{ fontSize: `${scaledFontPx}px` }}
                >
                  {(activeCue.words?.length ? activeCue.words.map((w) => w.word) : activeCue.text.split(" ")).map(
                    (tok, wi) => (
                      <span
                        key={wi}
                        className={
                          wi === activeWordIdx && captionStyle !== "minimal_white"
                            ? "text-[#ffd84d] inline-block scale-105 transition-transform"
                            : wi <= activeWordIdx && captionStyle === "karaoke"
                            ? "text-[#ffd84d]"
                            : ""
                        }
                      >
                        {tok}{" "}
                      </span>
                    )
                  )}
                </span>
              </div>
            )}
          </div>

          {/* Controls */}
          <div className="mt-4 w-full max-w-[360px] space-y-2.5">
            <input
              type="range"
              min={0}
              max={clipDur}
              step={0.05}
              value={Math.min(clipDur, relTime)}
              onChange={(e) => seekRelative(Number(e.target.value))}
              className="w-full accent-[#f5c518]"
            />
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Button variant="secondary" size="sm" onClick={togglePlay}>
                  {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                  {playing ? "Pause" : "Play"}
                </Button>
                <Button
                  variant={loop ? "default" : "outline"}
                  size="sm"
                  onClick={() => setLoop(!loop)}
                >
                  <Repeat className="h-3.5 w-3.5" /> Loop
                </Button>
              </div>
              <span className="font-mono text-xs text-zinc-400 tabular-nums">
                {formatTimePrecise(relTime)} / {formatTimePrecise(clipDur)}
              </span>
            </div>
          </div>

          {/* Version history */}
          {clip.exports && clip.exports.length > 0 && (
            <div className="mt-4 w-full border-t border-white/8 pt-3">
              <div className="mb-1.5 text-[10px] font-bold uppercase tracking-wider text-zinc-500">
                Export Versions ({clip.exports.length})
              </div>
              <div className="flex flex-wrap gap-1.5">
                {clip.exports.map((exp) => (
                  <a
                    key={exp.id}
                    href={`${mediaUrl(exp.captioned_url)}?download=true`}
                    className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/4 px-2 py-1 text-[11px] text-zinc-300 hover:bg-white/10"
                  >
                    <Check className="h-3 w-3 text-emerald-400" /> v{exp.version} ({exp.caption_style})
                  </a>
                ))}
              </div>
            </div>
          )}
        </Card>

        {/* Right: Timestamped editable captions */}
        <Card className="flex max-h-[82vh] flex-col overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/8 px-4 py-3">
            <span className="text-xs font-bold uppercase tracking-wider text-zinc-400">
              Captions ({captions.length} cues)
            </span>
            <span className="text-[11px] text-zinc-500">Click time to seek</span>
          </div>
          <div className="flex-1 space-y-2 overflow-y-auto p-3">
            {captions.map((cue, idx) => {
              const isActive = activeCue === cue;
              return (
                <div
                  key={idx}
                  className={`rounded-xl border p-2.5 transition-colors ${
                    isActive
                      ? "border-[#f5c518]/50 bg-[#f5c518]/8"
                      : "border-white/8 bg-[#0c1017] hover:border-white/15"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => seekRelative(cue.start)}
                    className="mb-1.5 text-[11px] font-mono font-semibold text-[#ffd84d] hover:underline cursor-pointer"
                  >
                    {formatTimestamp(startTime + cue.start)} ({cue.start.toFixed(1)}s)
                  </button>
                  <textarea
                    rows={2}
                    value={cue.text}
                    onChange={(e) => handleCaptionEdit(idx, e.target.value)}
                    className="w-full resize-none rounded-lg border border-white/10 bg-black/30 px-2.5 py-1.5 text-xs text-zinc-100 focus:border-[#f5c518]/50 focus:outline-none"
                  />
                </div>
              );
            })}
            {captions.length === 0 && (
              <div className="py-8 text-center text-xs text-zinc-500">
                No captions in this trim window.
              </div>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
