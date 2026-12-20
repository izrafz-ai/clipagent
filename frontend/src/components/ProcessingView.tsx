"use client";

import React, { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Loader2,
  RotateCcw,
  Square,
} from "lucide-react";
import { mediaUrl } from "@/lib/api";
import { formatTimestamp } from "@/lib/format";
import type { JobInfo, ProjectInfo } from "@/lib/types";
import { Badge, Button, Card, Progress } from "@/components/ui/primitives";

const STEPS = [
  "Queued",
  "Downloading",
  "Extracting audio",
  "Transcribing",
  "Analyzing moments",
  "Generating previews",
  "Ready",
];

export function ProcessingView({
  project,
  job,
  onCancel,
  onRetry,
}: {
  project: ProjectInfo;
  job: JobInfo | null;
  onCancel: () => void;
  onRetry: () => void;
}) {
  const [logsOpen, setLogsOpen] = useState(true);

  const currentStep = job?.current_step || "Queued";
  const pct = job?.progress_pct ?? 0;
  const isFailed = project.status === "failed" || job?.status === "failed";
  const isCancelled = project.status === "cancelled" || job?.status === "cancelled";
  const currentIdx = STEPS.indexOf(currentStep);

  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-8">
      <Card className="overflow-hidden">
        <div className="flex flex-col gap-5 border-b border-white/8 p-6 sm:flex-row sm:items-center">
          <div className="h-28 w-48 shrink-0 overflow-hidden rounded-xl border border-white/10 bg-[#0b0e15] flex items-center justify-center">
            {project.source?.thumbnail_url ? (
              <img
                src={mediaUrl(project.source.thumbnail_url)}
                alt={project.title}
                className="h-full w-full object-cover"
              />
            ) : (
              <Loader2 className="h-6 w-6 animate-spin text-zinc-500" />
            )}
          </div>
          <div className="min-w-0 flex-1">
            <div className="mb-1.5 flex flex-wrap items-center gap-2">
              <Badge variant={isFailed ? "danger" : isCancelled ? "warn" : "accent"}>
                {isFailed ? "Failed" : isCancelled ? "Cancelled" : currentStep}
              </Badge>
              {project.source?.duration_sec ? (
                <Badge variant="default">
                  <Clock className="h-3 w-3" /> {formatTimestamp(project.source.duration_sec)}
                </Badge>
              ) : null}
              <Badge variant="info">{project.platform}</Badge>
            </div>
            <h1 className="truncate text-2xl font-bold text-white">{project.title}</h1>
            <p className="mt-1 truncate text-xs text-zinc-400">
              {project.source?.original_url || project.source?.original_filename || "Source video"}
            </p>
          </div>
        </div>

        <div className="p-6 space-y-6">
          {/* Progress header */}
          <div>
            <div className="mb-2 flex items-center justify-between text-sm">
              <span className="font-semibold text-zinc-100">
                {job?.step_message || "Preparing pipeline…"}
              </span>
              <div className="flex items-center gap-3 text-xs text-zinc-400 tabular-nums">
                <span>Elapsed: {Math.round(job?.elapsed_sec ?? 0)}s</span>
                <span className="font-bold text-[#ffd84d]">{pct}%</span>
              </div>
            </div>
            <Progress value={pct} />
          </div>

          {/* Real pipeline steps */}
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map((step, idx) => {
              const done = !isFailed && !isCancelled && currentIdx > idx;
              const active = !isFailed && !isCancelled && currentIdx === idx;
              return (
                <div
                  key={step}
                  className={`flex items-center gap-2 rounded-xl border px-3 py-2.5 text-xs font-medium ${
                    done
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                      : active
                      ? "border-[#f5c518]/45 bg-[#f5c518]/12 text-[#ffd84d]"
                      : "border-white/8 bg-[#0c1017] text-zinc-500"
                  }`}
                >
                  {done ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                  ) : active ? (
                    <Loader2 className="h-4 w-4 shrink-0 animate-spin" />
                  ) : (
                    <span className="h-2 w-2 shrink-0 rounded-full bg-zinc-600" />
                  )}
                  <span className="truncate">{step}</span>
                </div>
              );
            })}
          </div>

          {/* Error banner */}
          {(isFailed || isCancelled) && (
            <div className="flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
              <div className="flex-1">
                <div className="font-semibold">
                  {isCancelled ? "Processing cancelled" : "Processing failed"}
                </div>
                <p className="mt-1 text-xs leading-relaxed text-rose-200/90">
                  {project.error_message || job?.error_message || "An error occurred during processing."}
                </p>
              </div>
            </div>
          )}

          {/* Action buttons */}
          <div className="flex flex-wrap items-center gap-3">
            {!isFailed && !isCancelled && (
              <Button variant="danger" onClick={onCancel}>
                <Square className="h-3.5 w-3.5" /> Cancel Job
              </Button>
            )}
            {(isFailed || isCancelled) && (
              <Button onClick={onRetry}>
                <RotateCcw className="h-4 w-4" /> Retry Processing
              </Button>
            )}
          </div>

          {/* Expandable live logs */}
          <div className="rounded-xl border border-white/10 bg-[#0a0d13]">
            <button
              type="button"
              onClick={() => setLogsOpen(!logsOpen)}
              className="flex w-full items-center justify-between px-4 py-3 text-xs font-semibold uppercase tracking-wider text-zinc-400 hover:text-zinc-200 cursor-pointer"
            >
              <span>Processing Logs ({job?.logs?.length ?? 0})</span>
              {logsOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
            </button>
            {logsOpen && (
              <div className="max-h-56 overflow-y-auto border-t border-white/8 px-4 py-3 font-mono text-[11.5px] leading-relaxed text-zinc-400">
                {job?.logs && job.logs.length > 0 ? (
                  job.logs.map((line, i) => (
                    <div key={i} className="whitespace-pre-wrap break-words">
                      {line}
                    </div>
                  ))
                ) : (
                  <div className="text-zinc-600">Waiting for worker output…</div>
                )}
              </div>
            )}
          </div>
        </div>
      </Card>
    </div>
  );
}
