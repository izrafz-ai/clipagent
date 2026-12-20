export type FramingMode = "smart_crop" | "center_crop" | "blur_fit";
export type CaptionStyle = "hormozi" | "minimal_white" | "karaoke";

export interface SourceInfo {
  id: string;
  original_url: string | null;
  original_filename: string | null;
  detected_platform: string | null;
  duration_sec: number | null;
  width: number | null;
  height: number | null;
  fps: number | null;
  codec: string | null;
  audio_codec: string | null;
  has_audio: boolean;
  file_size_bytes: number | null;
  thumbnail_url: string | null;
  stream_url: string | null;
}

export interface JobInfo {
  id: string;
  project_id: string;
  clip_id: string | null;
  job_type: string;
  status: string;
  progress_pct: number;
  current_step: string;
  step_message: string;
  logs: string[];
  error_message: string | null;
  cancel_requested: boolean;
  attempts: number;
  elapsed_sec: number;
  created_at: string;
  updated_at: string;
}

export interface ExportInfo {
  id: string;
  project_id: string;
  clip_id: string;
  clip_title: string | null;
  project_title: string | null;
  version: number;
  width: number;
  height: number;
  duration_sec: number;
  file_size_bytes: number;
  framing_mode: FramingMode;
  caption_style: CaptionStyle;
  captioned_url: string;
  clean_url: string;
  srt_url: string;
  ass_url: string;
  thumbnail_url: string | null;
  created_at: string;
}

export interface CaptionWord {
  word: string;
  start: number;
  end: number;
}

export interface CaptionCue {
  start: number;
  end: number;
  text: string;
  words: CaptionWord[];
}

export interface ClipInfo {
  id: string;
  project_id: string;
  rank: number;
  title: string;
  title_options: string[];
  description: string;
  hashtags: string[];
  start_time: number;
  end_time: number;
  duration_sec: number;
  overall_score: number;
  hook_score: number;
  flow_score: number;
  value_score: number;
  hook_grade: string;
  flow_grade: string;
  value_grade: string;
  hook_sentence: string;
  reason: string;
  selected: boolean;
  status: string;
  thumbnail_url: string | null;
  captions: CaptionCue[];
  caption_style: CaptionStyle;
  caption_size: number;
  caption_position_y: number;
  framing_mode: FramingMode;
  render_progress_pct: number;
  render_step: string | null;
  render_error: string | null;
  latest_export_id: string | null;
  latest_export: ExportInfo | null;
  exports: ExportInfo[];
  created_at: string;
  updated_at: string;
}

export interface ProjectInfo {
  id: string;
  title: string;
  status: string;
  prompt: string;
  source_type: string;
  platform: string;
  language: string;
  focus_preset: string;
  target_clip_count: number;
  min_duration_sec: number;
  max_duration_sec: number;
  framing_mode: FramingMode;
  caption_style: CaptionStyle;
  rights_confirmed: boolean;
  analysis_mode: string | null;
  analysis_model: string | null;
  error_message: string | null;
  clip_count: number;
  rendered_count: number;
  source: SourceInfo | null;
  active_job: JobInfo | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectStatusResponse {
  project_id: string;
  status: string;
  analysis_mode: string | null;
  analysis_model: string | null;
  error_message: string | null;
  active_job: JobInfo | null;
  render_jobs: JobInfo[];
}

export interface AppSettings {
  default_platform: string;
  default_language: string;
  default_focus_preset: string;
  default_clip_count: number;
  default_min_duration_sec: number;
  default_max_duration_sec: number;
  default_framing_mode: FramingMode;
  default_caption_style: CaptionStyle;
  default_caption_size: number;
  default_caption_position_y: number;
  auto_delete_audio_wav: boolean;
  auto_delete_source_when_done: boolean;
}

export interface HealthInfo {
  status: string;
  python: string;
  ffmpeg: boolean;
  ffprobe: boolean;
  libass: boolean;
  libx264: boolean;
  aac: boolean;
  yt_dlp: boolean;
  opencv: boolean;
  faster_whisper: boolean;
  whisper_model: string;
  gemini_configured: boolean;
  gemini_model: string;
  max_upload_mb: number;
  max_duration_sec: number;
  storage_dir: string;
}
