import type { BadgeTone } from "../../components/StatusBadge";
import type { JobStatus } from "../../api/types";

/** Plain-English labels for job statuses. */
export const STATUS_LABEL: Record<JobStatus, string> = {
  created: "Created",
  validating: "Finding faces",
  awaiting_face_selection: "Choose the singer",
  preprocessing: "Preparing video",
  queued: "Waiting for GPU worker",
  generating: "Generating lip-sync",
  reconstructing: "Building final video",
  completed: "Done",
  failed: "Failed",
  cancelled: "Cancelled",
};

export function statusTone(status: JobStatus): BadgeTone {
  if (status === "completed") return "ok";
  if (status === "failed") return "fail";
  if (status === "cancelled" || status === "awaiting_face_selection") return "pending";
  return "active";
}

export const QUALITY_FLAG_LABEL: Record<string, string> = {
  small_face: "Face is small: results may be blurry",
  partly_visible: "Face is hidden for part of the video",
};

export function formatSeconds(seconds: number): string {
  const s = Math.round(seconds);
  return s >= 60 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} min` : `${s} s`;
}
