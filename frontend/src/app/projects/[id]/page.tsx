"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import type { ClipInfo, JobInfo, ProjectInfo } from "@/lib/types";
import { ProcessingView } from "@/components/ProcessingView";
import { ClipPicker } from "@/components/ClipPicker";
import { Toast } from "@/components/ui/primitives";

export default function ProjectDetailPage() {
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const [project, setProject] = useState<ProjectInfo | null>(null);
  const [job, setJob] = useState<JobInfo | null>(null);
  const [clips, setClips] = useState<ClipInfo[]>([]);
  const [sort, setSort] = useState<"score" | "hook" | "timestamp">("score");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const loadFull = useCallback(async () => {
    try {
      const proj = await api.getProject(projectId);
      setProject(proj);
      setJob(proj.active_job);
      if (proj.status === "ready") {
        const list = await api.listClips(projectId, sort);
        setClips(list);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load project.");
    } finally {
      setLoading(false);
    }
  }, [projectId, sort]);

  useEffect(() => {
    loadFull();
  }, [loadFull]);

  // Real backend polling while ingesting OR while any clip is queued/rendering
  useEffect(() => {
    if (!project) return;
    const isIngesting = project.status === "queued" || project.status === "processing";
    const isRenderingAny = clips.some((c) => c.status === "queued" || c.status === "rendering");
    if (!isIngesting && !isRenderingAny) return;

    const timer = setInterval(async () => {
      try {
        if (isIngesting) {
          const status = await api.getProjectStatus(projectId);
          setJob(status.active_job);
          if (status.status !== project.status) {
            await loadFull();
          } else {
            setProject((prev) =>
              prev ? { ...prev, status: status.status, error_message: status.error_message } : prev
            );
          }
        } else if (isRenderingAny) {
          const list = await api.listClips(projectId, sort);
          setClips(list);
        }
      } catch {
        // ignore transient poll glitch
      }
    }, 1500);

    return () => clearInterval(timer);
  }, [project, clips, projectId, sort, loadFull]);

  const handleCancel = async () => {
    try {
      await api.cancelProject(projectId);
      setToast("Cancellation requested.");
      await loadFull();
    } catch (err) {
      setToast(err instanceof Error ? err.message : "Cancel failed.");
    }
  };

  const handleRetry = async () => {
    try {
      await api.retryProject(projectId);
      setToast("Re-queued processing.");
      await loadFull();
    } catch (err) {
      setToast(err instanceof Error ? err.message : "Retry failed.");
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center text-zinc-400">
        <Loader2 className="mr-2 h-5 w-5 animate-spin" /> Loading project…
      </div>
    );
  }

  if (error || !project) {
    return (
      <div className="mx-auto max-w-2xl px-6 py-16">
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-5 text-sm text-rose-200">
          {error || "Project not found."}
        </div>
      </div>
    );
  }

  return (
    <>
      {project.status === "ready" ? (
        <ClipPicker
          project={project}
          clips={clips}
          sort={sort}
          onSortChange={setSort}
          onRefresh={loadFull}
          onToast={setToast}
        />
      ) : (
        <ProcessingView
          project={project}
          job={job}
          onCancel={handleCancel}
          onRetry={handleRetry}
        />
      )}
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
