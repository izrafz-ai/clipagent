"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import type { ClipInfo, ProjectInfo } from "@/lib/types";
import { ClipEditor } from "@/components/ClipEditor";
import { Toast } from "@/components/ui/primitives";

export default function EditorPage() {
  const params = useParams<{ clipId: string }>();
  const [clip, setClip] = useState<ClipInfo | null>(null);
  const [project, setProject] = useState<ProjectInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const c = await api.getClip(params.clipId);
        const p = await api.getProject(c.project_id);
        setClip(c);
        setProject(p);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load clip editor.");
      }
    })();
  }, [params.clipId]);

  if (error) {
    return (
      <div className="mx-auto max-w-2xl px-6 py-16">
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-5 text-sm text-rose-200">
          {error}
        </div>
      </div>
    );
  }

  if (!clip || !project) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center text-zinc-400">
        <Loader2 className="mr-2 h-5 w-5 animate-spin" /> Opening Clip Editor…
      </div>
    );
  }

  return (
    <>
      <ClipEditor initialClip={clip} project={project} onToast={setToast} />
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
