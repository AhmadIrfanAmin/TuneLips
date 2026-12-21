# API Specification — v1

Base path: `/api/v1`. The interactive docs are at `/api/docs` and the OpenAPI JSON is at `/api/v1/openapi.json`. Both are disabled when `LIPSYNC_ENVIRONMENT=production`. The live OpenAPI document is the source of truth. This file gives an overview and the conventions.

## Conventions
- **Auth:** `Authorization: Bearer <LIPSYNC_API_TOKEN>` on every endpoint except `/health*`. GPU workers use separate worker tokens (`make worker-token`). Signed file links (`?token=`) need no header.
- **Request ID:** every response carries `X-Request-ID`. A well-formed incoming value (8–64 characters from `[A-Za-z0-9._-]`) is reused.
- **JSON** request and response bodies. Uploads will use streamed `multipart/form-data` (Stage 3).
- **Errors** use `application/problem+json` (RFC 9457):

```json
{
  "type": "/problems/unauthorized",
  "title": "Authentication required",
  "status": 401,
  "code": "unauthorized",
  "detail": "Missing bearer token.",
  "request_id": "f31d7d60f6d14202a0e1e3aa8f9dda12"
}
```
Validation errors (422) add `errors: [{loc, message, type}]`. The submitted values are **not** echoed back. 500 errors never include internal details.

| `code` | HTTP | Meaning |
|--------|------|---------|
| `bad_request` | 400 | Input is understood but invalid |
| `unauthorized` | 401 | Missing or invalid token (`WWW-Authenticate: Bearer`) |
| `forbidden` | 403 | Authenticated but not allowed |
| `not_found` | 404 | Unknown resource or route |
| `method_not_allowed` | 405 | |
| `conflict` / `invalid_job_transition` | 409 | Action not allowed in the current state |
| `payload_too_large` | 413 | Over the size limit |
| `unsupported_media_type` | 415 | Wrong file type |
| `validation_error` | 422 | Schema validation failed |
| `internal_error` | 500 | Unexpected. Quote `request_id` when reporting it |
| `service_unavailable` | 503 | A dependency is down |

## Endpoints (implemented in Stages 2–3)

### `GET /api/v1/health` (public)
Liveness. `200 {"status":"ok","version":"0.1.0","environment":"development"}`

### `GET /api/v1/health/ready` (public)
Readiness. `200` when everything passes, `503` otherwise, with the same body shape:
`{"status":"ok"|"unavailable","checks":{"database":"ok","storage":"ok","ffmpeg":"ok","ffprobe":"ok"}}`. Checks report pass or fail only and never expose paths.

### `GET /api/v1/models` (auth)
Enabled lip-sync models: MuseTalk 1.5, plus the development-only `mock` model when it is enabled (it is refused in production).
```json
{"items":[{"name":"musetalk","version":"1.5","display_name":"MuseTalk 1.5",
           "description":"…","is_default":true}]}
```

### Uploads (auth)
| Method & path | Purpose |
|---------------|---------|
| `POST /uploads` | `multipart/form-data` with `kind` (`video` or `audio`) and `file`. Returns `201` with a `MediaSummary` (`id`, `duration_seconds`, `width`, `height`, `fps`). |
| `DELETE /uploads/{id}` | `204`. Returns `409` if an unfinished job uses the file. |

Upload checks: extension, magic bytes, then ffprobe. Limits are configurable: video ≤ 500 MB, ≤ 3840×2160 (scaled down to 1080p for processing), ≥ 15 fps, H.264/H.265/MPEG-4. Audio ≤ 100 MB, WAV/MP3/FLAC/M4A/AAC. Both ≤ 180 s. `Content-Length` is required.

| `code` | HTTP |
|--------|------|
| `length_required` | 411 |
| `file_too_large` | 413 |
| `unsupported_file_type` | 415 |
| `unreadable_media`, `media_too_long`, `media_too_short`, `no_video_stream`, `no_audio_stream`, `unsupported_codec`, `resolution_too_high`, `frame_rate_too_low` | 422 |

### Jobs (auth, owner only)
| Method & path | Purpose |
|---------------|---------|
| `POST /jobs` | `{video_id, audio_id}` → `201` `Job` (status `validating`). Face detection runs in the background. |
| `GET /jobs?limit=&offset=` | History: `{items: [JobListItem], total}`, newest first. |
| `GET /jobs/{id}` | Full `Job`: status, stage, progress (0–1), faces (with signed thumbnail URLs), plan (duration, fps, loop, warnings), error, output (signed `url` and `download_url`). |
| `POST /jobs/{id}/start` | `{track_id, model_name?}`. Only valid in `awaiting_face_selection`. Errors: `unknown_face`, `unknown_model`. |
| `POST /jobs/{id}/cancel` | Cancels immediately, or (during `generating`) sets `cancel_requested` and the GPU worker stops at its next heartbeat. |
| `POST /jobs/{id}/retry` | Only for `failed` jobs whose error can be retried and whose prepared files still exist. |
| `DELETE /jobs/{id}` | `204`. Deletes the job, all its files, and its uploads (unless another job uses them). |

Job statuses: `created → validating → awaiting_face_selection → preprocessing → queued → generating → reconstructing → completed`, plus `failed` and `cancelled` (see `backend/app/domain/jobs.py`). Failure codes include `no_face_found`, `input_missing`, `processing_failed`, `output_invalid`, `worker_lost`, `gpu_out_of_memory`, `model_error`, `internal_error`.

### Files (signed link, no auth header)
`GET /media/{id}?token=…` streams a thumbnail, upload or result. It supports `Range` (seeking). The token is scoped to one file and expires after 1 hour by default (`LIPSYNC_SIGNED_URL_TTL_SECONDS`). Download links add `Content-Disposition: attachment`. A bad or expired token returns `403 invalid_file_link`.

### Worker API (worker token, except signed links)
Message bodies are defined by `shared/lipsync_contracts/worker_v1.py`, with a JSON Schema in `shared/schemas/worker_v1.schema.json`.

| Method & path | Body → Response |
|---------------|-----------------|
| `POST /worker/lease` | `LeaseRequest` → `JobSpec`, or `204` when there is no work. Only jobs whose model name and version match an advertised adapter are leased. |
| `POST /worker/jobs/{id}/heartbeat` | `Heartbeat` → `HeartbeatResponse` (`cancel` flag, new lease expiry). Returns `409 lease_lost` if the lease was lost. |
| `GET /worker/files/{media_id}?token=` | Download an input (signed). |
| `PUT /worker/uploads/{job_id}?token=` | Raw body: the generated crop video. The link is tied to this lease attempt. Returns `UploadedOutput` (sha256, size). |
| `POST /worker/jobs/{id}/complete` | `CompleteRequest` → `204`. The uploaded checksum must match. |
| `POST /worker/jobs/{id}/fail` | `FailRequest` → `204`. A retryable failure re-queues the job (up to 3 attempts). |

A lease expires after 120 s without a heartbeat. The CPU worker then re-queues the job, or fails it with `worker_lost` after 3 attempts.
