"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Download, Edit3, FileText, Library, Loader2 } from "lucide-react";
import { api, mediaUrl } from "@/lib/api";
import { formatBytes, formatTimestamp } from "@/lib/format";
import type { ExportInfo } from "@/lib/types";
import { Badge, Card } from "@/components/ui/primitives";

export default function LibraryPage() {
  const [exports, setExports] = useState<ExportInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listLibrary()
      .then(setExports)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load library."))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-8">
      <div className="mb-6">
        <h1 className="text-3xl font-extrabold tracking-tight text-white">Library</h1>
        <p className="mt-1 text-sm text-zinc-400">
          Every rendered 1080×1920 vertical export, clean copy, and SRT file across all projects.
        </p>
      </div>

      {error && (
        <div className="mb-5 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center py-20 text-zinc-400">
          <Loader2 className="mr-2 h-5 w-5 animate-spin" /> Loading exports…
        </div>
      ) : exports.length === 0 ? (
        <Card className="flex flex-col items-center justify-center py-16 text-center">
          <Library className="mb-3 h-10 w-10 text-zinc-600" />
          <h2 className="text-lg font-bold text-white">No rendered clips yet</h2>
          <p className="mt-1 max-w-sm text-sm text-zinc-400">
            Open a project, tick the clips you like, and click &ldquo;Make selected clips&rdquo; to populate your Library.
          </p>
        </Card>
      ) : (
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {exports.map((exp) => (
            <Card key={exp.id} className="flex flex-col overflow-hidden">
              <div className="relative aspect-[9/16] max-h-80 w-full overflow-hidden bg-black">
                {exp.thumbnail_url ? (
                  <img
                    src={mediaUrl(exp.thumbnail_url)}
                    alt={exp.clip_title || "Rendered clip"}
                    className="h-full w-full object-cover"
                  />
                ) : null}
              </div>
              <div className="flex flex-1 flex-col p-3.5">
                <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                  <Badge variant="accent">v{exp.version}</Badge>
                  <Badge variant="default">
                    {exp.width}×{exp.height}
                  </Badge>
                  <Badge variant="default">{formatTimestamp(exp.duration_sec)}</Badge>
                </div>
                <h3 className="line-clamp-2 text-sm font-bold text-white">
                  {exp.clip_title || "Clip"}
                </h3>
                <div className="mt-1 text-[11px] text-zinc-400">
                  {exp.project_title} • {formatBytes(exp.file_size_bytes)}
                </div>
                <div className="mt-1 flex flex-wrap gap-1.5 text-[10px] text-zinc-400">
                  <Badge variant="info">{exp.framing_mode}</Badge>
                  <Badge variant="default">{exp.caption_style}</Badge>
                </div>
                <div className="mt-auto flex gap-1.5 pt-3.5">
                  <a
                    href={`${mediaUrl(exp.captioned_url)}?download=true`}
                    className="inline-flex h-8 flex-1 items-center justify-center gap-1 rounded-lg bg-emerald-500/20 text-xs font-semibold text-emerald-300 border border-emerald-500/35 hover:bg-emerald-500/30"
                  >
                    <Download className="h-3.5 w-3.5" /> MP4
                  </a>
                  <a
                    href={`${mediaUrl(exp.srt_url)}?download=true`}
                    className="inline-flex h-8 items-center justify-center rounded-lg border border-white/12 bg-white/5 px-2.5 text-xs text-zinc-200 hover:bg-white/10"
                    title="Download SRT"
                  >
                    <FileText className="h-3.5 w-3.5" />
                  </a>
                  <Link
                    href={`/editor/${exp.clip_id}`}
                    className="inline-flex h-8 items-center justify-center rounded-lg border border-white/12 bg-white/5 px-2.5 text-xs text-zinc-200 hover:bg-white/10"
                    title="Edit Clip"
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
