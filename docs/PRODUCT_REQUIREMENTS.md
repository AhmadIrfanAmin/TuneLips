# Product Requirements

Product: **TuneLips**, a singing-focused AI lip-sync platform.
Status: Draft v1 (Stage 1). Priority labels: **MVP** = required for the first usable release. **Future** = planned later.

## 1. Goal
A user uploads a video and a song. The user picks which visible person should sing. The system produces a video in which that person's mouth follows the song, and the user can preview and download it. **The quality target is singing**: sustained vowels, fast phrases, wide mouth openings. Ordinary speech is not the target.

## 2. Users
- **MVP:** a single operator (you), running locally, possibly with a few invited testers.
- **Future:** many registered users with separate, private job histories.

## 3. Functional requirements

### FR-1 Video upload — MVP
- Accept MP4 (H.264/H.265) and MOV. WebM is Future.
- Limits (configurable): **≤ 500 MB, ≤ 3 min, ≤ 3840×2160 (4K), ≥ 15 fps**. Videos above 1080p are scaled down to fit 1920×1080 for processing, and the result is 1080p (changed 2026-12-18, ADR-0002 #11).
- The upload is chunked or streamed to disk. It is never held fully in memory.
- Validation uses `ffprobe`, never only the filename extension: container, codec, duration, resolution, fps, rotation metadata, and presence of a video stream.
- The user sees a clear error for every rejected file, saying what was wrong and what the limit is.
- Future: resumable uploads (tus), direct-to-object-storage uploads.

### FR-2 Audio upload — MVP
- Accept WAV, MP3, FLAC, M4A/AAC.
- Limits: **≤ 100 MB, ≤ 3 min** for the MVP. Longer tracks are Future (FR-6.6).
- The file is validated with `ffprobe`: it must have an audio stream, and its duration and sample rate are checked.
- The original file is kept untouched, so it can be used in the final output.

### FR-3 Face detection — MVP
- Faces are detected on sampled frames (for example 2 fps) on the CPU.
- Faces are tracked across frames, so each person gets a stable **track ID**.
- For each track the system returns a thumbnail, its time ranges of visibility, an average bounding box and a quality flag (too small, profile view, often occluded).
- A warning is shown if the selected face is smaller than the model's minimum (for example under 96 px) or is visible for less than the audio duration.

### FR-4 Face selection — MVP
- If one face is found, it is selected automatically. The user can still confirm or change it.
- If several faces are found, the user picks a thumbnail.
- If no face is found, the job cannot be started, and the user sees an explanation.
- Future: picking a face per time segment (the singer changes), and manual box correction.

### FR-5 Audio preprocessing — MVP
- Decode and resample to the model's required rate (16 kHz mono for Whisper-based models).
- **Vocal isolation** (MVP, configurable on/off): separate the vocals from the music. The model is conditioned on the *vocals only*. The *original mix* is kept for the output. Music in the mix can confuse speech-trained audio encoders.
- Loudness normalisation of the conditioning audio.
- Singing analysis, used for diagnostics first and conditioning later: energy envelope, onsets, F0/pitch, detection of sustained notes (MVP stores these; conditioning use is Future).

### FR-6 Singing lip-sync generation — MVP
1. MVP model: **MuseTalk 1.5 only.** The API and UI still carry a model field, fixed to `musetalk`, so more models can be added later without changing the API.
2. Processing options, each with a safe default and limited ranges: quality preset (fast or quality), and model-specific parameters exposed only as presets.
3. Processing runs asynchronously on a GPU worker and never inside an API request.
4. Only the selected face region is changed. The rest of the frame is kept, using a crop → generate → blend-back approach.
5. **Duration mismatch policy (MVP):**
   - Audio shorter than the video: the output is trimmed to the audio length (default) or the remaining frames are left unchanged (option).
   - Audio longer than the video: the video is looped back-and-forth (default) or the job is rejected (option).
   - *Implemented in Stage 3 (ADR-0002 #7):* the output always follows the song length. A longer video is trimmed. A shorter video is looped **forward**, with a warning in the UI. The back-and-forth loop and the trim/keep options are deferred.
6. Long audio (Future beyond 3 min): chunked processing with overlap and blending at chunk boundaries.

### FR-7 Video reconstruction — MVP
- Frames are re-encoded to H.264 MP4 (yuv420p, the original fps) and muxed with the **original audio** (FR-2).
- The output must keep audio/video sync within ±1 frame. A check is run after encoding (FR-14).
- The original resolution and aspect ratio are preserved. Rotation metadata is handled.

### FR-8 Video preview — MVP
- An in-browser player for the input video, the input audio and the output video.
- A side-by-side or toggle comparison of input and output (Should-have).

### FR-9 Download — MVP
- Download the output MP4 through an access-checked endpoint.
- Future: export presets (resolution or bitrate) and an optional visible watermark.

### FR-10 Job progress — MVP
- States: `created → validating → awaiting_face_selection → preprocessing → queued → generating → reconstructing → completed` | `failed` | `cancelled`. CPU preprocessing (vocals, face crop) runs *before* the job is queued for the GPU. The allowed transitions are in `backend/app/domain/jobs.py`.
- A percentage plus the current stage. The worker reports progress at least every 10 s while running.
- The frontend polls every 2–3 s in the MVP. Server-sent events are Future.
- A job whose worker stops reporting (no heartbeat for 2 min) is marked `stalled` and becomes eligible for retry.

### FR-11 Job cancellation — MVP
- The user can cancel in any non-final state.
- A queued job is cancelled immediately. A running job is marked `cancel_requested`, and the worker checks for this between chunks and stops within about 30 s.
- Partial outputs are deleted.

### FR-12 Error handling — MVP
- Every failure has a machine-readable code (for example `VIDEO_TOO_LONG`, `NO_FACE_FOUND`, `GPU_OOM`, `WORKER_LOST`) and a plain-English message.
- Failures that may be temporary (worker lost, out of memory) can be retried. Failures caused by the input cannot.
- Internal details (paths, stack traces) are never shown to users.

### FR-13 Authentication architecture — MVP (minimal) / Future (full)
- **MVP:** single-user mode protected by a configured access token, plus a separate **worker token** for GPU workers.
- **Future:** user accounts (email + password with Argon2, or OAuth), per-user ownership on every job and file, role-based access (user, admin).
- The design must be ready for multiple users from day one: every job and file row has an `owner_id`.

### FR-14 Output validation — MVP
- `ffprobe` the output: the duration matches the expected duration, the audio stream is present, the frame count is correct.
- Optional automatic sync score (for example a SyncNet confidence) is recorded for diagnostics.

### FR-15 Processing history — MVP
- A list of past jobs with status, date, model, model version, input thumbnails and duration.
- Re-running a job with a different model is Should-have. It is useful for comparing models.

### FR-16 File retention and deletion — MVP
- The user can delete a job and all its files at any time. Deletion is a hard delete of the media.
- Automatic retention (configurable): uploads and intermediate files are deleted **24 h** after the job finishes, outputs after **7 days**.
- Intermediate files (frames, crops, chunks) are deleted as soon as the job finishes.
- Files copied to the GPU worker are deleted from the worker after upload.

### FR-17 Consent and disclosure — MVP
- Before upload, the user must confirm that they have the rights to the video and audio and the consent of the people shown.
- Output files carry a synthetic-media disclosure in the container metadata. An optional visible label is a configuration setting.

### FR-18 Multi-user support — Future
- Per-user quotas (minutes per month, concurrent jobs), queue fairness, priority tiers, multiple GPU workers, admin dashboard.

## 4. Non-functional requirements

| ID | Requirement | MVP target |
|----|-------------|-----------|
| NFR-1 | Local footprint | The backend and frontend run on a 2017 MacBook Pro (16 GB RAM, no CUDA). No PyTorch in the backend environment. |
| NFR-2 | API responsiveness | Non-upload API calls answer in under 300 ms locally. Inference never blocks a request. |
| NFR-3 | Portability | Moving the GPU worker from Colab to a GPU server needs config changes only, not code changes. |
| NFR-4 | Model independence | Adding a model means adding one adapter and its environment, with no change to the frontend or backend. |
| NFR-5 | Reproducibility | Every output records the model name, model version, checkpoint hash, parameters, worker GPU type and code commit. |
| NFR-6 | Reliability | The worker can disappear at any time. Jobs are leased and retried. No job stays "running" forever. |
| NFR-7 | Security | Files are validated, names are generated by the server, no path traversal, secrets only in env vars, worker endpoints authenticated. See SECURITY_AND_PRIVACY.md. |
| NFR-8 | Privacy | Media is never logged. User deletion is honoured on all storage. |
| NFR-9 | Observability | Structured logs, job event history, and basic metrics (queue length, job duration, failure rate). |
| NFR-10 | Throughput | MVP: one GPU job at a time. The design allows N workers later. |
| NFR-11 | Cost | Stage 1–4 spending stays under US$100. Paid services only with approval. |
| NFR-12 | Accessibility / UX | Responsive layout, keyboard-usable upload and selection, clear empty, loading and error states. |

## 5. Out of scope for the MVP
Real-time or live lip-sync. Full-body or head-motion generation. Voice cloning or singing voice conversion. Mobile apps. Payments. Public sign-up.

## 6. Acceptance criteria (MVP)
The full user journey (upload video → upload song → select face → generate → monitor → preview → download) works end to end with the GPU worker on Colab. The user never has to touch the Colab internals beyond starting the worker notebook. It is tested with the manual singing test suite in DATASET_STRATEGY.md §5.
