"use client";

import React, { useEffect, useRef } from "react";
import { Pause, Play, X } from "lucide-react";
import { mediaUrl } from "@/lib/api";
import { formatTimestamp, gradeColorClass } from "@/lib/format";
import type { ClipInfo } from "@/lib/types";
import { Badge, Button } from "@/components/ui/primitives";

export function ClipPreviewModal({
  clip,
  sourceStreamUrl,
  onClose,
}: {
  clip: ClipInfo | null;
  sourceStreamUrl: string | null;
  onClose: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = React.useState(false);

  useEffect(() => {
    const v = videoRef.current;
    if (!clip || !v) return;
    const seekToStart = () => {
      v.currentTime = clip.start_time;
      v.play().then(() => setPlaying(true)).catch(() => setPlaying(false));
    };
    if (v.readyState >= 1) {
      seekToStart();
    } else {
      v.addEventListener("loadedmetadata", seekToStart, { once: true });
    }
    return () => {
      v.removeEventListener("loadedmetadata", seekToStart);
    };
  }, [clip]);

  if (!clip || !sourceStreamUrl) return null;

  const handleTimeUpdate = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.currentTime >= clip.end_time) {
      v.pause();
      v.currentTime = clip.start_time;
      setPlaying(false);
    }
  };

  const togglePlay = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) {
      if (v.currentTime < clip.start_time || v.currentTime >= clip.end_time) {
        v.currentTime = clip.start_time;
      }
      v.play().then(() => setPlaying(true)).catch(() => {});
    } else {
      v.pause();
      setPlaying(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
      <div className="w-full max-w-3xl overflow-hidden rounded-2xl border border-white/15 bg-[#11151d] shadow-2xl">
        <div className="flex items-center justify-between border-b border-white/10 px-5 py-3.5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Badge variant="accent">Score {clip.overall_score}/100</Badge>
              <span className="text-xs text-zinc-400">
                {formatTimestamp(clip.start_time)} – {formatTimestamp(clip.end_time)} ({clip.duration_sec.toFixed(0)}s)
              </span>
            </div>
            <h3 className="mt-1 truncate text-base font-bold text-white">{clip.title}</h3>
          </div>
          <Button variant="ghost" size="icon" onClick={onClose} aria-label="Close preview">
            <X className="h-5 w-5" />
          </Button>
        </div>

        <div className="bg-black">
          <video
            ref={videoRef}
            src={mediaUrl(sourceStreamUrl)}
            controls
            playsInline
            onTimeUpdate={handleTimeUpdate}
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            className="max-h-[60vh] w-full object-contain"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-white/10 px-5 py-3.5">
          <div className="flex items-center gap-2 text-xs">
            <span className={`rounded border px-2 py-0.5 font-bold ${gradeColorClass(clip.hook_grade)}`}>
              Hook {clip.hook_grade}
            </span>
            <span className={`rounded border px-2 py-0.5 font-bold ${gradeColorClass(clip.flow_grade)}`}>
              Flow {clip.flow_grade}
            </span>
            <span className={`rounded border px-2 py-0.5 font-bold ${gradeColorClass(clip.value_grade)}`}>
              Value {clip.value_grade}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="secondary" size="sm" onClick={togglePlay}>
              {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              {playing ? "Pause Segment" : "Replay Segment"}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
