export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface WordTimestamp {
  idx: number;
  word: string;
  start: number;
  end: number;
  highlight: boolean;
  confidence?: number | null;
  alignment_source: "wav2vec2_forced" | "dtw_fallback";
}

export interface BRollCue {
  timestamp_offset: number;
  duration: number;
  queries: string[];
  selected_asset_url?: string | null;
  relevance_score?: number | null;
  sfx?: string | null;
  enabled: boolean;
}

export interface ClipCandidateEDL {
  clip_index: number;
  viral_score: number;
  opening_3s_score: number;
  viral_reason: string;
  hook_sentence: string;
  start_time: number;
  end_time: number;
  alignment_source: string;
  proofread_status: string;
  aspect_ratio: "9:16" | "4:5" | "1:1" | "16:9";
  burned_in_captions: boolean;
  framing_mode: "active_speaker_cut" | "split_screen" | "center_crop";
  shot_cuts: number[];
  proofread_words: WordTimestamp[];
  broll_cues: BRollCue[];
  suggested_title: string;
  social_caption: string;
  hashtags: string[];
}

export interface ClipDraft {
  clip_id: string;
  project_id: string;
  clip_index: number;
  is_selected: boolean;
  status: string;
  draft_video_url?: string | null;
  final_video_url?: string | null;
  edl: ClipCandidateEDL;
}

export interface ProjectStatus {
  project_id: string;
  video_id: string;
  status: "queued" | "analyzing" | "draft_ready" | "rendering" | "completed" | "failed";
  progress: number;
  current_stage: string;
  cache_hit: boolean;
  error_message?: string | null;
  created_at?: string;
}

export async function fetchProjects(): Promise<ProjectStatus[]> {
  const res = await fetch(`${API_BASE}/api/v1/projects`, { cache: "no-store" });
  if (!res.ok) throw new Error("Gagal memuat riwayat proyek");
  return res.json();
}

export async function deleteProject(projectId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/v1/projects/${projectId}`, { method: "DELETE" });
  if (!res.ok) throw new Error("Gagal menghapus proyek");
}

export interface QuotaInfo {
  user_id: string;
  total_minutes: number;
  used_minutes: number;
  remaining_minutes: number;
}

export async function fetchQuota(userId = "default_user"): Promise<QuotaInfo> {
  const res = await fetch(`${API_BASE}/api/v1/quota/${userId}`, { cache: "no-store" });
  if (!res.ok) throw new Error("Gagal memuat kuota pengguna");
  return res.json();
}

export interface CreateProjectOptions {
  youtubeUrl: string;
  languageHint?: string;
  maxClips?: number;
  minDuration?: number;
  maxDuration?: number;
  aspectRatio?: "9:16" | "4:5" | "1:1" | "16:9";
  framingMode?: "active_speaker_cut" | "center_crop" | "split_screen";
  burnedInCaptions?: boolean;
  fastMode?: boolean;
}

export async function createProject(opts: CreateProjectOptions): Promise<ProjectStatus> {
  const res = await fetch(`${API_BASE}/api/v1/projects`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      youtube_url: opts.youtubeUrl,
      language_hint: opts.languageHint ?? "id",
      max_clips: opts.maxClips ?? 5,
      min_duration: opts.minDuration ?? 20,
      max_duration: opts.maxDuration ?? 60,
      aspect_ratio: opts.aspectRatio ?? "9:16",
      framing_mode: opts.framingMode ?? "active_speaker_cut",
      burned_in_captions: opts.burnedInCaptions ?? true,
      fast_mode: opts.fastMode ?? true,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Gagal membuat proyek");
  }
  return res.json();
}

export async function fetchProjectStatus(projectId: string): Promise<ProjectStatus> {
  const res = await fetch(`${API_BASE}/api/v1/projects/${projectId}`, { cache: "no-store" });
  if (!res.ok) throw new Error("Proyek tidak ditemukan");
  return res.json();
}

export async function fetchProjectClips(projectId: string): Promise<ClipDraft[]> {
  const res = await fetch(`${API_BASE}/api/v1/projects/${projectId}/clips`, { cache: "no-store" });
  if (!res.ok) throw new Error("Gagal memuat daftar klip");
  return res.json();
}

export async function updateClipDraft(clipId: string, patch: Partial<ClipCandidateEDL>): Promise<ClipDraft> {
  const res = await fetch(`${API_BASE}/api/v1/clips/${clipId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  if (!res.ok) throw new Error("Gagal menyimpan perubahan draf");
  return res.json();
}

export async function triggerFinalRender(clipId: string): Promise<ClipDraft> {
  const res = await fetch(`${API_BASE}/api/v1/clips/${clipId}/render`, { method: "POST" });
  if (!res.ok) throw new Error("Gagal memicu render HD");
  return res.json();
}

export async function getDownloadMetadata(clipId: string): Promise<{ download_url: string; filename: string }> {
  const res = await fetch(`${API_BASE}/api/v1/clips/${clipId}/download`, { cache: "no-store" });
  if (!res.ok) throw new Error("Gagal mengambil tautan unduhan");
  return res.json();
}

