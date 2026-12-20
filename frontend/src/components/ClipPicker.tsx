"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Archive,
  Check,
  Copy,
  Download,
  Edit3,
  Loader2,
  Play,
  Sparkles,
} from "lucide-react";
import { api, mediaUrl } from "@/lib/api";
import { formatTimestamp, gradeColorClass } from "@/lib/format";
import type { ClipInfo, ProjectInfo } from "@/lib/types";
import { Badge, Button, Card, Progress, Select } from "@/components/ui/primitives";
import { ClipPreviewModal } from "./ClipPreviewModal";

export function ClipPicker({
  project,
  clips,
  sort,
  onSortChange,
  onRefresh,
  onToast,
}: {
  project: ProjectInfo;
  clips: ClipInfo[];
  sort: "score" | "hook" | "timestamp";
  onSortChange: (s: "score" | "hook" | "timestamp") => void;
  onRefresh: () => Promise<void>;
  onToast: (msg: string) => void;
}) {
  const [previewClip, setPreviewClip] = useState<ClipInfo | null>(null);
  const [renderingSubmit, setRenderingSubmit] = useState(false);

  const selectedCount = clips.filter((c) => c.selected).length;
  const allSelected = clips.length > 0 && selectedCount === clips.length;
  const renderedCount = clips.filter((c) => c.status === "rendered" && c.latest_export).length;

  const toggleClip = async (clip: ClipInfo) => {
    await api.selectClips(project.id, { clip_ids: [clip.id], selected: !clip.selected });
    await onRefresh();
  };

  const toggleAll = async () => {
    await api.selectClips(project.id, { selected: !allSelected, select_all: true });
    await onRefresh();
  };

  const handleMakeSelected = async () => {
    setRenderingSubmit(true);
    try {
      const res = await api.renderSelected(project.id);
      onToast(`Queued ${res.queued_count} clip(s) for 1080x1920 rendering.`);
      await onRefresh();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to start rendering.");
    } finally {
      setRenderingSubmit(false);
    }
  };

  const copyCaption = async (clip: ClipInfo) => {
    const text = `${clip.title}\n\n${clip.description}\n\n${clip.hashtags.join(" ")}`.trim();
    try {
      await navigator.clipboard.writeText(text);
      onToast("Copied title, description, and hashtags.");
    } catch {
      onToast("Could not access clipboard.");
    }
  };

  return (
    <div className="mx-auto max-w-7xl px-4 pb-28 pt-8 sm:px-8">
      {/* Header */}
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <Badge variant="accent">
              <Sparkles className="h-3 w-3" /> {project.platform}
            </Badge>
            <Badge variant={project.analysis_mode === "gemini" ? "success" : "warn"}>
              {project.analysis_mode === "gemini"
                ? `Gemini AI (${project.analysis_model || "live"})`
                : "Heuristic Mode"}
            </Badge>
            {project.source?.duration_sec ? (
              <Badge variant="default">
                Source {formatTimestamp(project.source.duration_sec)}
              </Badge>
            ) : null}
          </div>
          <h1 className="text-3xl font-extrabold tracking-tight text-white">
            {clips.length} clips found from this video
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Tick the ones to make or download. Best clips are ranked first.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <Button variant="secondary" size="sm" onClick={toggleAll}>
            <Check className="h-3.5 w-3.5" />
            {allSelected ? "Deselect All" : "Select All"}
          </Button>
          <div className="w-44">
            <Select
              value={sort}
              onChange={(e) => onSortChange(e.target.value as "score" | "hook" | "timestamp")}
              aria-label="Sort clips"
            >
              <option value="score">Sort: Best Score</option>
              <option value="hook">Sort: Strongest Hook</option>
              <option value="timestamp">Sort: Timestamp</option>
            </Select>
          </div>
          {renderedCount > 0 && (
            <a
              href={api.zipUrl(project.id)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/15 bg-white/6 px-3 text-xs font-semibold text-white hover:bg-white/12"
            >
              <Archive className="h-3.5 w-3.5" /> Download ZIP ({renderedCount})
            </a>
          )}
        </div>
      </div>

      {project.analysis_mode === "heuristic" && (
        <div className="mb-5 flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
          <div>
            <strong>Heuristic mode is active.</strong> These candidates were scored from speaking density, hook punctuation, audio energy peaks, and scene changes because <code>GEMINI_API_KEY</code> was missing or unavailable.
          </div>
        </div>
      )}

      {/* Grid of clip cards */}
      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        {clips.map((clip) => {
          const isRendering = clip.status === "queued" || clip.status === "rendering";
          const isRendered = clip.status === "rendered" && clip.latest_export;
          const isFailed = clip.status === "failed";

          return (
            <Card
              key={clip.id}
              className={`group flex flex-col overflow-hidden transition-all ${
                clip.selected ? "border-[#f5c518]/60 ring-1 ring-[#f5c518]/30" : "hover:border-white/20"
              }`}
            >
              {/* Thumbnail + overlay controls */}
              <div className="relative aspect-video w-full overflow-hidden bg-[#0a0d13]">
                {clip.thumbnail_url ? (
                  <img
                    src={mediaUrl(clip.thumbnail_url)}
                    alt={clip.title}
                    className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]"
                  />
                ) : null}
                <div className="absolute inset-0 bg-gradient-to-t from-black/75 via-transparent to-black/40" />

                {/* Checkbox */}
                <label
                  onClick={(e) => e.stopPropagation()}
                  className="absolute left-3 top-3 flex h-7 w-7 cursor-pointer items-center justify-center rounded-lg border border-white/25 bg-black/60 backdrop-blur"
                >
                  <input
                    type="checkbox"
                    checked={clip.selected}
                    onChange={() => toggleClip(clip)}
                    className="h-4 w-4 accent-[#f5c518]"
                  />
                </label>

                {/* Score badge */}
                <div className="absolute right-3 top-3 flex items-center gap-1.5 rounded-full border border-[#f5c518]/40 bg-black/75 px-2.5 py-1 text-xs font-extrabold text-[#ffd84d] backdrop-blur">
                  <span>{clip.overall_score}</span>
                  <span className="text-[10px] font-medium text-zinc-400">/100</span>
                </div>

                {/* Play preview button */}
                <button
                  type="button"
                  onClick={() => setPreviewClip(clip)}
                  className="absolute inset-0 flex items-center justify-center cursor-pointer"
                  aria-label={`Preview ${clip.title}`}
                >
                  <span className="flex h-12 w-12 items-center justify-center rounded-full border border-white/30 bg-black/65 text-white shadow-xl backdrop-blur transition-transform group-hover:scale-110">
                    <Play className="ml-0.5 h-5 w-5 fill-white" />
                  </span>
                </button>

                {/* Timestamp & duration */}
                <div className="absolute bottom-2.5 left-3 right-3 flex items-center justify-between text-[11px] font-semibold text-white">
                  <span className="rounded bg-black/70 px-2 py-0.5 tabular-nums backdrop-blur">
                    {formatTimestamp(clip.start_time)} – {formatTimestamp(clip.end_time)}
                  </span>
                  <span className="rounded bg-black/70 px-2 py-0.5 tabular-nums backdrop-blur">
                    {Math.round(clip.duration_sec)}s
                  </span>
                </div>
              </div>

              {/* Body */}
              <div className="flex flex-1 flex-col p-4">
                <h3 className="line-clamp-2 text-[15px] font-bold leading-snug text-white">
                  {clip.title}
                </h3>

                {/* Letter grades */}
                <div className="mt-2.5 flex flex-wrap gap-1.5 text-[11px]">
                  <span className={`rounded-md border px-2 py-0.5 font-bold ${gradeColorClass(clip.hook_grade)}`}>
                    Hook {clip.hook_grade}
                  </span>
                  <span className={`rounded-md border px-2 py-0.5 font-bold ${gradeColorClass(clip.flow_grade)}`}>
                    Flow {clip.flow_grade}
                  </span>
                  <span className={`rounded-md border px-2 py-0.5 font-bold ${gradeColorClass(clip.value_grade)}`}>
                    Value {clip.value_grade}
                  </span>
                </div>

                {/* Hook sentence */}
                <div className="mt-3 rounded-lg border border-white/6 bg-[#0b0e15] px-3 py-2 text-xs italic text-zinc-200">
                  “{clip.hook_sentence}”
                </div>

                {/* Why this clip */}
                <p className="mt-2.5 line-clamp-2 text-xs leading-relaxed text-zinc-400">
                  <strong className="font-semibold text-zinc-300">Why this clip:</strong>{" "}
                  {clip.reason}
                </p>

                {/* Render progress or finished actions */}
                <div className="mt-auto pt-4">
                  {isRendering && (
                    <div className="space-y-1.5 rounded-xl border border-[#f5c518]/25 bg-[#f5c518]/8 p-3">
                      <div className="flex items-center justify-between text-[11px] font-semibold text-[#ffd84d]">
                        <span className="flex items-center gap-1.5">
                          <Loader2 className="h-3 w-3 animate-spin" />
                          {clip.render_step || "Queued…"}
                        </span>
                        <span>{clip.render_progress_pct}%</span>
                      </div>
                      <Progress value={clip.render_progress_pct} className="h-1.5" />
                    </div>
                  )}

                  {isFailed && (
                    <div className="mb-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-[11px] text-rose-200">
                      Render failed: {clip.render_error || "Check logs and retry."}
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-2">
                    {isRendered && clip.latest_export && (
                      <a
                        href={`${mediaUrl(clip.latest_export.captioned_url)}?download=true`}
                        className="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg bg-emerald-500/20 px-3 text-xs font-semibold text-emerald-300 border border-emerald-500/35 hover:bg-emerald-500/30"
                      >
                        <Download className="h-3.5 w-3.5" /> Download
                      </a>
                    )}
                    <Link
                      href={`/editor/${clip.id}`}
                      className="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg border border-white/12 bg-white/6 px-3 text-xs font-semibold text-zinc-100 hover:bg-white/12"
                    >
                      <Edit3 className="h-3.5 w-3.5" /> Edit
                    </Link>
                    <Button variant="outline" size="sm" onClick={() => copyCaption(clip)} title="Copy Caption">
                      <Copy className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              </div>
            </Card>
          );
        })}
      </div>

      {/* Sticky bottom action bar */}
      <div className="fixed bottom-0 left-0 right-0 z-20 border-t border-white/10 bg-[#0b0e14]/95 px-4 py-3.5 backdrop-blur lg:left-60 sm:px-8">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3">
          <div className="text-sm text-zinc-300">
            <span className="font-extrabold text-[#ffd84d]">{selectedCount}</span> of{" "}
            {clips.length} clips selected
          </div>
          <div className="flex items-center gap-2.5">
            <Button
              size="md"
              disabled={selectedCount === 0 || renderingSubmit}
              onClick={handleMakeSelected}
            >
              {renderingSubmit ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" /> Queuing…
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" /> Make selected clips ({selectedCount})
                </>
              )}
            </Button>
          </div>
        </div>
      </div>

      <ClipPreviewModal
        clip={previewClip}
        sourceStreamUrl={project.source?.stream_url || null}
        onClose={() => setPreviewClip(null)}
      />
    </div>
  );
}
