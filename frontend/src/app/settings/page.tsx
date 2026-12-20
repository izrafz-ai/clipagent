"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, Loader2, Save, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import type { AppSettings, CaptionStyle, FramingMode, HealthInfo } from "@/lib/types";
import { Badge, Button, Card, Input, Select, Toast } from "@/components/ui/primitives";

export default function SettingsPage() {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.getSettings(), api.health()])
      .then(([s, h]) => {
        setSettings(s);
        setHealth(h);
      })
      .catch(() => {});
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    try {
      const saved = await api.saveSettings(settings);
      setSettings(saved);
      setToast("Default preferences saved.");
    } catch (err) {
      setToast(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  const StatusRow = ({ label, ok, detail }: { label: string; ok: boolean; detail?: string }) => (
    <div className="flex items-center justify-between border-b border-white/6 py-2.5 last:border-b-0 text-sm">
      <span className="text-zinc-300">{label}</span>
      <div className="flex items-center gap-2">
        {detail && <span className="text-xs text-zinc-500">{detail}</span>}
        {ok ? (
          <Badge variant="success">
            <CheckCircle2 className="h-3 w-3" /> Ready
          </Badge>
        ) : (
          <Badge variant="danger">
            <XCircle className="h-3 w-3" /> Missing
          </Badge>
        )}
      </div>
    </div>
  );

  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-8 space-y-6">
      <div>
        <h1 className="text-3xl font-extrabold tracking-tight text-white">Settings</h1>
        <p className="mt-1 text-sm text-zinc-400">
          Configure default clipping preferences and inspect local tool diagnostics.
        </p>
      </div>

      {/* System Diagnostics */}
      <Card className="p-5 sm:p-6">
        <h2 className="mb-3 text-xs font-bold uppercase tracking-wider text-zinc-400">
          Local Pipeline Diagnostics
        </h2>
        {!health ? (
          <div className="flex items-center py-6 text-sm text-zinc-400">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Checking backend health…
          </div>
        ) : (
          <div>
            <StatusRow label="FFmpeg & ffprobe" ok={health.ffmpeg && health.ffprobe} detail={`libass=${health.libass ? "yes" : "no"}, x264=${health.libx264 ? "yes" : "no"}`} />
            <StatusRow label="Burn-in Captions (libass)" ok={health.libass} />
            <StatusRow label="yt-dlp (URL ingestion)" ok={health.yt_dlp} />
            <StatusRow label="OpenCV (Face Tracking)" ok={health.opencv} />
            <StatusRow label="faster-whisper (Local ASR)" ok={health.faster_whisper} detail={`model=${health.whisper_model}`} />
            <StatusRow label="Gemini API Key" ok={health.gemini_configured} detail={health.gemini_configured ? health.gemini_model : "Heuristic fallback active"} />
            <div className="pt-3 text-xs text-zinc-500">
              Storage path: <code>{health.storage_dir}</code> • Max upload: {health.max_upload_mb} MB • Max duration: {Math.round(health.max_duration_sec / 60)} min
            </div>
          </div>
        )}
      </Card>

      {/* Default Preferences */}
      {settings && (
        <Card className="p-5 sm:p-6">
          <form onSubmit={handleSave} className="space-y-4">
            <h2 className="text-xs font-bold uppercase tracking-wider text-zinc-400">
              Default Clipping Presets
            </h2>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs text-zinc-400">Default Platform</label>
                <Select
                  value={settings.default_platform}
                  onChange={(e) => setSettings({ ...settings, default_platform: e.target.value })}
                >
                  <option>YouTube Shorts</option>
                  <option>TikTok</option>
                  <option>Instagram Reels</option>
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-zinc-400">Default Language</label>
                <Select
                  value={settings.default_language}
                  onChange={(e) => setSettings({ ...settings, default_language: e.target.value })}
                >
                  <option>Auto</option>
                  <option>English</option>
                  <option>Malay</option>
                  <option>Indonesian</option>
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-zinc-400">Default Clip Count (3–16)</label>
                <Input
                  type="number"
                  min={3}
                  max={16}
                  value={settings.default_clip_count}
                  onChange={(e) => setSettings({ ...settings, default_clip_count: Number(e.target.value) })}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-zinc-400">Default Focus Preset</label>
                <Select
                  value={settings.default_focus_preset}
                  onChange={(e) => setSettings({ ...settings, default_focus_preset: e.target.value })}
                >
                  <option>Viral moments</option>
                  <option>Funniest</option>
                  <option>Arguments</option>
                  <option>Educational</option>
                  <option>Emotional</option>
                  <option>Quotable</option>
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-zinc-400">Default Framing Mode</label>
                <Select
                  value={settings.default_framing_mode}
                  onChange={(e) => setSettings({ ...settings, default_framing_mode: e.target.value as FramingMode })}
                >
                  <option value="smart_crop">Smart Crop (Face Track)</option>
                  <option value="center_crop">Center Crop</option>
                  <option value="blur_fit">Blur Fit</option>
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-zinc-400">Default Caption Style</label>
                <Select
                  value={settings.default_caption_style}
                  onChange={(e) => setSettings({ ...settings, default_caption_style: e.target.value as CaptionStyle })}
                >
                  <option value="hormozi">Hormozi</option>
                  <option value="minimal_white">Minimal White</option>
                  <option value="karaoke">Karaoke</option>
                </Select>
              </div>
            </div>

            <div className="space-y-2.5 border-t border-white/6 pt-4">
              <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-400">
                Storage &amp; Auto-Cleanup
              </h3>
              <label className="flex items-start gap-2.5 text-sm text-zinc-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.auto_delete_audio_wav}
                  onChange={(e) => setSettings({ ...settings, auto_delete_audio_wav: e.target.checked })}
                  className="mt-1 h-4 w-4 accent-amber-400"
                />
                <span>
                  Auto-delete temporary <code className="text-xs text-zinc-400">audio_16k.wav</code> after transcription
                  <span className="block text-xs text-zinc-500">
                    Recommended — saves ~150 MB per hour of video with no impact on previews or rendering.
                  </span>
                </span>
              </label>
              <label className="flex items-start gap-2.5 text-sm text-zinc-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.auto_delete_source_when_done}
                  onChange={(e) => setSettings({ ...settings, auto_delete_source_when_done: e.target.checked })}
                  className="mt-1 h-4 w-4 accent-amber-400"
                />
                <span>
                  Auto-delete raw source video after all queued clips finish rendering
                  <span className="block text-xs text-zinc-500">
                    Keeps only rendered clips, SRT/ASS files, and thumbnails. Re-editing or rendering more clips later requires re-importing the video.
                  </span>
                </span>
              </label>
            </div>

            <div className="pt-2">
              <Button type="submit" disabled={saving}>
                <Save className="h-4 w-4" /> {saving ? "Saving…" : "Save Defaults"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      <Toast message={toast} onClose={() => setToast(null)} />
    </div>
  );
}
