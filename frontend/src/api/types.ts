/** Response types for the backend API (/api/v1). Keep in sync with backend/app/schemas. */

export interface HealthResponse {
  status: "ok";
  version: string;
  environment: string;
}

export interface ReadinessResponse {
  status: "ok" | "unavailable";
  checks: Record<string, "ok" | "fail">;
}

export interface ModelInfo {
  name: string;
  version: string;
  display_name: string;
  description: string;
  is_default: boolean;
}

export interface ModelListResponse {
  items: ModelInfo[];
}

/** RFC 9457 problem details, returned by every backend error. */
export interface ProblemDetail {
  type: string;
  title: string;
  status: number;
  code: string;
  detail?: string;
  request_id?: string;
}

export type MediaKind = "video" | "audio";

export interface MediaSummary {
  id: string;
  kind: MediaKind;
  original_filename: string | null;
  size_bytes: number;
  duration_seconds: number;
  width: number | null;
  height: number | null;
  fps: number | null;
}

export type JobStatus =
  | "created"
  | "validating"
  | "awaiting_face_selection"
  | "preprocessing"
  | "queued"
  | "generating"
  | "reconstructing"
  | "completed"
  | "failed"
  | "cancelled";

export interface FaceTrack {
  id: string;
  track_index: number;
  thumbnail_url: string | null;
  max_face_px: number;
  visible_seconds: number;
  quality_flags: string[];
}

export interface JobPlan {
  duration_seconds: number;
  fps: number;
  frame_count: number;
  video_looped: boolean;
  warnings: string[];
}

export interface Job {
  id: string;
  status: JobStatus;
  stage: string | null;
  progress: number;
  cancel_requested: boolean;
  model_name: string;
  model_version: string | null;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
  video: MediaSummary | null;
  audio: MediaSummary | null;
  faces: FaceTrack[];
  selected_track_id: string | null;
  plan: JobPlan | null;
  error: { code: string; message: string; retryable: boolean } | null;
  output: {
    url: string;
    download_url: string;
    duration_seconds: number | null;
    size_bytes: number;
  } | null;
}

export interface JobListItem {
  id: string;
  status: JobStatus;
  progress: number;
  model_name: string;
  created_at: string;
  finished_at: string | null;
  video_filename: string | null;
  audio_filename: string | null;
  thumbnail_url: string | null;
}

export interface JobListResponse {
  items: JobListItem[];
  total: number;
}

export const FINAL_STATUSES: ReadonlySet<JobStatus> = new Set(["completed", "failed", "cancelled"]);
