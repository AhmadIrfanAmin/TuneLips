# ADR-0002: Stage 3 pipeline decisions

Status: **Accepted.** The owner approved "use the recommendations" on 2026-12-18. Items 3–8 below are implementation choices made during Stage 3. They are recorded here for review.

| # | Decision | Reason |
|---|----------|--------|
| 1 | **Vocal isolation runs on the GPU worker** (Stage 4), not on the MacBook | Demucs needs PyTorch, and the backend must stay PyTorch-free. It is much faster on a GPU. Until then the conditioning audio is the full mix, resampled to 16 kHz mono and loudness-normalised. |
| 2 | **Face detection: OpenCV YuNet** (`face_detection_yunet_2023mar.onnx`, MIT licence, 232 KB, SHA-256 `8f2383e4…2552fa4`) | Permissive licence. CPU-fast (2.4 s for a 30 s 1080p clip on the dev MacBook). OpenCV is needed anyway for compositing. |
| 3 | **OpenCV is pinned below 4.13** | 4.13+ has no wheels for Intel macOS 13 (the dev MacBook). |
| 4 | **OpenCV and numpy are imported only by the CPU worker process.** The API process never loads them | Keeps the API light. Enforced by `test_architecture.py`. |
| 5 | **A "mock" model, marked development-only, is refused in production** | Lets the whole pipeline be built and tested without a GPU. It returns the face unchanged and is clearly labelled in the UI, so no model is silently replaced. |
| 6 | **Crop → generate → composite.** The model sees a stable 512×512 crop of the selected face. The output is blended back with a feathered square mask | Supports multiple faces and any frame size. Everything outside the face is left untouched. |
| 7 | **Output length = song length** (up to 3 min). A longer video is trimmed. A shorter video is **looped forward** (`-stream_loop`) | A forward loop is cheap and streams. The "back-and-forth" loop in the requirements needs the whole video in memory and was deferred. The UI warns the user when looping happens. |
| 8 | **Signed URLs carry the token in the query string** (`?token=`), like S3 presigned URLs | The access log never records query strings, so tokens never reach the logs. Browsers can play `<video>` without an `Authorization` header. |
| 9 | **CPU work uses atomic database claims** (`cpu_claim_token`, `cpu_claim_expires_at`). GPU work uses leases with heartbeats | Several CPU workers and GPU workers can run safely. A crashed worker's job is picked up again when its claim or lease expires. |
| 10 | **Timestamps are always UTC-aware** (`UTCDateTime` column type) | SQLite drops timezones and PostgreSQL keeps them. This makes both behave the same. |
| 11 | **Uploads up to 4K are accepted and scaled down to 1080p for processing** (aspect ratio kept). The result is 1080p | Phones record 4K by default. MuseTalk generates the face at 256 px, so processing above 1080p adds cost but no quality. Measured on the dev MacBook: the extra 4K decode costs about 0.35 s per second of video. |
