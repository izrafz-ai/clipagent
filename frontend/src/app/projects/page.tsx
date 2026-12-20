"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Clock, FolderKanban, Loader2, Plus, Trash2 } from "lucide-react";
import { api, mediaUrl } from "@/lib/api";
import { formatTimestamp } from "@/lib/format";
import type { ProjectInfo } from "@/lib/types";
import { Badge, Button, Card, Toast } from "@/components/ui/primitives";

export default function ProjectsPage() {
  const [projects, setProjects] = useState<ProjectInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const load = async () => {
    try {
      const data = await api.listProjects();
      setProjects(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load projects.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleDelete = async (p: ProjectInfo) => {
    if (!window.confirm(`Delete "${p.title}" and all its stored videos and exports?`)) return;
    try {
      await api.deleteProject(p.id);
      setToast(`Deleted "${p.title}".`);
      await load();
    } catch (err) {
      setToast(err instanceof Error ? err.message : "Delete failed.");
    }
  };

  const badgeVariant = (status: string) => {
    if (status === "ready") return "success";
    if (status === "failed") return "danger";
    if (status === "cancelled") return "warn";
    return "accent";
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-8">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-extrabold tracking-tight text-white">My Projects</h1>
          <p className="mt-1 text-sm text-zinc-400">
            All ingested videos, clip candidates, and rendered exports persist locally in SQLite.
          </p>
        </div>
        <Link
          href="/"
          className="inline-flex h-10 items-center gap-2 rounded-lg bg-[#f5c518] px-4 text-sm font-semibold text-[#0b0e14] hover:bg-[#ffd43b]"
        >
          <Plus className="h-4 w-4" /> New Project
        </Link>
      </div>

      {error && (
        <div className="mb-5 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center py-20 text-zinc-400">
          <Loader2 className="mr-2 h-5 w-5 animate-spin" /> Loading projects…
        </div>
      ) : projects.length === 0 ? (
        <Card className="flex flex-col items-center justify-center py-16 text-center">
          <FolderKanban className="mb-3 h-10 w-10 text-zinc-600" />
          <h2 className="text-lg font-bold text-white">No projects yet</h2>
          <p className="mt-1 max-w-sm text-sm text-zinc-400">
            Paste a YouTube/Twitch link or upload a video on the Home page to generate your first batch of viral clips.
          </p>
          <Link
            href="/"
            className="mt-5 inline-flex h-10 items-center gap-2 rounded-lg bg-[#f5c518] px-4 text-sm font-semibold text-[#0b0e14]"
          >
            <Plus className="h-4 w-4" /> Create First Project
          </Link>
        </Card>
      ) : (
        <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
          {projects.map((p) => (
            <Card key={p.id} className="flex flex-col overflow-hidden">
              <div className="relative aspect-video bg-[#0a0d13]">
                {p.source?.thumbnail_url ? (
                  <img
                    src={mediaUrl(p.source.thumbnail_url)}
                    alt={p.title}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <div className="flex h-full items-center justify-center text-zinc-600">
                    <FolderKanban className="h-8 w-8" />
                  </div>
                )}
                <div className="absolute left-3 top-3 rounded-full bg-black/75 backdrop-blur">
                  <Badge variant={badgeVariant(p.status)}>{p.status}</Badge>
                </div>
                {p.source?.duration_sec ? (
                  <div className="absolute bottom-2.5 right-3 rounded bg-black/75 px-2 py-0.5 text-[11px] font-semibold text-white tabular-nums">
                    <Clock className="mr-1 inline h-3 w-3" />
                    {formatTimestamp(p.source.duration_sec)}
                  </div>
                ) : null}
              </div>

              <div className="flex flex-1 flex-col p-4">
                <h3 className="line-clamp-2 text-base font-bold text-white">{p.title}</h3>
                <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-zinc-400">
                  <span>{new Date(p.created_at).toLocaleDateString()}</span>
                  <span>•</span>
                  <span>{p.clip_count} clips</span>
                  {p.rendered_count > 0 && (
                    <>
                      <span>•</span>
                      <span className="text-emerald-400">{p.rendered_count} rendered</span>
                    </>
                  )}
                </div>
                <div className="mt-auto flex items-center gap-2 pt-4">
                  <Link
                    href={`/projects/${p.id}`}
                    className="inline-flex h-9 flex-1 items-center justify-center rounded-lg bg-[#1a2030] px-3 text-xs font-semibold text-white border border-white/10 hover:bg-[#242c40]"
                  >
                    Open
                  </Link>
                  <Button
                    variant="danger"
                    size="icon"
                    onClick={() => handleDelete(p)}
                    aria-label={`Delete ${p.title}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      <Toast message={toast} onClose={() => setToast(null)} />
    </div>
  );
}
