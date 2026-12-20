import type {
  AppSettings,
  ClipInfo,
  ExportInfo,
  HealthInfo,
  ProjectInfo,
  ProjectStatusResponse,
} from "./types";

export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export function mediaUrl(path: string | null | undefined): string {
  if (!path) return "";
  if (path.startsWith("http")) return path;
  return `${API_BASE}${path}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      cache: "no-store",
    });
  } catch {
    throw new Error(
      "Cannot reach the ClipAgent backend at " +
        API_BASE +
        ". Make sure the backend server is running."
    );
  }
  if (!res.ok) {
    let detail = res.statusText || "Request failed";
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string") detail = body.detail;
    } catch {
      // ignore non-JSON error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthInfo>("/api/health"),
  getSettings: () => request<AppSettings>("/api/settings"),
  saveSettings: (data: AppSettings) =>
    request<AppSettings>("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),
  listProjects: () => request<ProjectInfo[]>("/api/projects"),
  getProject: (id: string) => request<ProjectInfo>(`/api/projects/${id}`),
  getProjectStatus: (id: string) => request<ProjectStatusResponse>(`/api/projects/${id}/status`),
  createFromUrl: (payload: Record<string, unknown>) =>
    request<ProjectInfo>("/api/projects/from-url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  createFromUpload: (formData: FormData) =>
    request<ProjectInfo>("/api/projects/from-upload", {
      method: "POST",
      body: formData,
    }),
  cancelProject: (id: string) =>
    request<{ cancelled_jobs: number }>(`/api/projects/${id}/cancel`, { method: "POST" }),
  retryProject: (id: string) =>
    request<ProjectInfo>(`/api/projects/${id}/retry`, { method: "POST" }),
  deleteProject: (id: string) =>
    request<{ deleted: boolean }>(`/api/projects/${id}`, { method: "DELETE" }),
  listClips: (projectId: string, sort: "score" | "hook" | "timestamp" = "score") =>
    request<ClipInfo[]>(`/api/projects/${projectId}/clips?sort=${sort}`),
  selectClips: (
    projectId: string,
    payload: { clip_ids?: string[]; selected: boolean; select_all?: boolean }
  ) =>
    request<{ updated: number; selected_count: number }>(
      `/api/projects/${projectId}/clips/select`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  renderSelected: (projectId: string) =>
    request<{ queued_count: number; clip_ids: string[] }>(`/api/projects/${projectId}/render`, {
      method: "POST",
    }),
  getClip: (clipId: string) => request<ClipInfo>(`/api/clips/${clipId}`),
  updateClip: (clipId: string, payload: Record<string, unknown>) =>
    request<ClipInfo>(`/api/clips/${clipId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  rerenderClip: (clipId: string) =>
    request<ClipInfo>(`/api/clips/${clipId}/render`, { method: "POST" }),
  listLibrary: () => request<ExportInfo[]>("/api/library"),
  zipUrl: (projectId: string) => `${API_BASE}/api/projects/${projectId}/download-zip`,
};
