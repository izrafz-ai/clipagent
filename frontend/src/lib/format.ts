export function formatTimestamp(sec: number | null | undefined): string {
  if (sec == null || Number.isNaN(sec) || sec < 0) return "0:00";
  const total = Math.floor(sec);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) {
    return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function formatTimePrecise(sec: number): string {
  const safe = Math.max(0, sec);
  const m = Math.floor(safe / 60);
  const s = Math.floor(safe % 60);
  const tenths = Math.floor((safe - Math.floor(safe)) * 10);
  return `${m}:${String(s).padStart(2, "0")}.${tenths}`;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (!bytes || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let val = bytes;
  let i = 0;
  while (val >= 1024 && i < units.length - 1) {
    val /= 1024;
    i += 1;
  }
  return `${val.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

export function gradeColorClass(grade: string): string {
  if (grade.startsWith("A")) return "text-emerald-300 bg-emerald-500/15 border-emerald-500/30";
  if (grade.startsWith("B")) return "text-sky-300 bg-sky-500/15 border-sky-500/30";
  if (grade.startsWith("C")) return "text-amber-300 bg-amber-500/15 border-amber-500/30";
  return "text-rose-300 bg-rose-500/15 border-rose-500/30";
}

export function detectSourceFromUrl(url: string): "youtube" | "twitch" | "direct" | null {
  const trimmed = url.trim();
  if (!trimmed) return null;
  try {
    const u = new URL(trimmed);
    const host = u.hostname.toLowerCase().replace(/^www\./, "").replace(/^m\./, "");
    if (host === "youtube.com" || host === "youtu.be" || host.endsWith(".youtube.com")) return "youtube";
    if (host === "twitch.tv" || host.endsWith(".twitch.tv")) return "twitch";
    if (u.protocol === "http:" || u.protocol === "https:") return "direct";
  } catch {
    return null;
  }
  return null;
}
