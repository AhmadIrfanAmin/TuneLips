# System Architecture

Status: Draft v1 (Stage 1). Diagrams are in Mermaid, which renders on GitHub and in most IDEs.

## 1. Principles
1. **The app and the AI are separate.** The backend never imports PyTorch or MuseTalk (or any future model). It knows a model only as `{name, version}`.
2. **The GPU worker pulls work.** Colab cannot accept incoming connections and can disappear at any time. Workers therefore *ask* the backend for work, *lease* a job, send heartbeats, and upload the result. The same worker code runs unchanged on a dedicated GPU server.
3. **One contract.** Backend and worker talk only through a versioned job contract (`shared/contracts/job_v1.json`) over HTTPS.
4. **Light at the core.** The MVP uses SQLite, local disk and a database-backed queue. PostgreSQL, S3 and Redis can be swapped in through interfaces, without rewrites.
5. **CPU work stays local.** Validation, face detection, audio analysis and the final ffmpeg encoding run on the MacBook. Only generation needs a GPU.

## 2. Component diagram

```mermaid
flowchart LR
  subgraph Browser
    FE[Frontend SPA<br/>React + Vite]
  end

  subgraph Local["Local machine (MacBook) — no GPU"]
    API[Backend API<br/>FastAPI /api/v1]
    AUTH[Auth module]
    UPL[Upload & validation]
    SVC[Job service /<br/>orchestrator]
    CPUW[CPU worker<br/>validation · face detect ·<br/>audio prep · reconstruction]
    DB[(SQLite → PostgreSQL<br/>jobs · files · events)]
    ST[(Storage backend<br/>local disk → S3/R2)]
    WAPI[Worker API<br/>/api/v1/worker/*]
    LOG[Structured logs<br/>+ metrics]
  end

  TUN{{Tunnel<br/>Cloudflare Tunnel}}

  subgraph GPU["GPU environment — Colab now, GPU server later"]
    GW[GPU worker loop<br/>lease · heartbeat · upload]
    REG[Adapter registry]
    MT[MuseTalk adapter]
    LS[Future adapter<br/>e.g. LatentSync — not in MVP]
    EVAL[Evaluation framework]
    W[(Model weights<br/>Google Drive cache)]
  end

  FE -->|HTTPS + token| API
  API --> AUTH
  API --> UPL --> ST
  API --> SVC --> DB
  SVC --> CPUW
  CPUW --> ST
  CPUW --> DB
  GW -->|pull: lease / heartbeat / result| TUN --> WAPI --> SVC
  WAPI -->|signed short-lived URLs| ST
  GW --> REG --> MT
  REG -.-> LS
  MT --> W
  EVAL --> REG
  API & CPUW & WAPI --> LOG
```

## 3. Components

| # | Component | Responsibility | Runs on | MVP technology |
|---|-----------|----------------|---------|----------------|
| 1 | Frontend | Upload, preview, face picker, job progress, history, download | Browser | React, Vite, TypeScript, TanStack Query |
| 2 | Backend API | REST `/api/v1`, request validation, auth, routing to services | Local | FastAPI, Pydantic v2 |
| 3 | Authentication | MVP: user access token and worker tokens (hashed in the DB). Future: accounts with OAuth or password plus JWT sessions | Local | FastAPI dependencies |
| 4 | Upload & validation | Streamed upload, size limits, `ffprobe` checks, safe file names, MIME sniffing | Local | python-multipart, ffprobe |
| 5 | Audio preprocessing | Resample, vocal isolation, loudness normalisation, singing features (energy, onsets, F0, sustained notes) | Local CPU (vocal isolation on GPU if slow) | FFmpeg, librosa, Demucs (CPU is acceptable for ≤3 min, to be measured) |
| 6 | Video preprocessing | Probe, normalise fps and rotation, extract keyframes for face detection | Local CPU | FFmpeg, OpenCV |
| 7 | Face detection & selection | Detect faces on sampled frames, track identities, create thumbnails, store the track of the chosen face | Local CPU | MediaPipe Face Detector or OpenCV YuNet, plus IoU or Kalman tracking |
| 8 | Model adapter layer | One interface, one adapter per model, each in its own environment | GPU | Python, PyTorch |
| 9 | GPU worker interface | Lease jobs, download inputs, run the adapter, report progress, upload output, honour cancellation | GPU | httpx, a plain loop |
| 10 | Job queue | Job states, leasing, retries, priorities | Local | DB table with lease columns (see §5) |
| 11 | Video reconstruction | Blend the generated face crops back into the full frames, encode, mux the original audio, verify sync | Local CPU (or GPU worker, configurable) | FFmpeg, OpenCV |
| 12 | Output storage | Inputs, intermediates and outputs, plus retention cleanup | Local | `StorageBackend` interface: local disk now, S3-compatible later |
| 13 | Logging & monitoring | JSON logs, job event table, `/health`, `/metrics` | Local + GPU | structlog, Prometheus text format (optional) |
| 14 | Evaluation framework | Run models on a fixed benchmark set and compute metrics and reports | GPU (Colab) | `ai/evaluation` |

## 4. Model adapter interface

The GPU worker calls only this interface. The backend never sees it. The source of truth is `ai/lipsync_ai/adapters/base.py`, implemented in Stage 2:

```python
class LipSyncAdapter(Protocol):
    def capabilities(self) -> AdapterCapabilities: ...  # name, version, face_resolution,
    #                                                     min_vram_gb, requires_gpu, defaults
    @property
    def is_loaded(self) -> bool: ...
    def load(self, device: DeviceInfo, weights_dir: Path | None) -> None: ...
    def generate(
        self, request: GenerationRequest, progress: ProgressCallback, should_cancel: CancelCheck
    ) -> GenerationResult: ...  # request: face-crop video, 16 kHz vocals, crop boxes, params, seed
    def unload(self) -> None: ...
```

Key design decision: **crop → generate → composite.** The worker gives the model a video of *only the selected face*, cropped and stabilised from the stored face track. The model's output crop is blended back into the original frames. Because of this:
- Multiple faces in a video work, even though MuseTalk expects one face.
- Models added later at other resolutions (for example 512 px) are handled the same way.
- Everything outside the face region is unchanged.

Model weights load once per worker process and stay loaded between jobs of the same model. Switching models unloads the previous one first (`torch.cuda.empty_cache()`).

## 5. Job queue decision (D3)

| Option | Pros | Cons |
|--------|------|------|
| **A. DB-backed queue + HTTP pull worker (recommended for MVP)** | No new infrastructure. Works through a single HTTPS tunnel. Leasing and heartbeats are easy to reason about. Survives restarts. | The worker must poll. At scale it needs `SELECT … FOR UPDATE SKIP LOCKED` (PostgreSQL). |
| B. Celery + Redis | Mature, with retries and scheduling | Colab would need to reach Redis over the internet (insecure and fragile). Celery's model ("worker is always connected") fits Colab's disconnections badly. Heavy for one GPU. |
| C. Hosted queue (SQS, Cloud Tasks) | Reliable | Paid or vendor lock-in. Not needed yet. |

**Recommendation: A for the MVP.** The `JobQueue` interface lets us add Redis (for example RQ or arq) for the *local CPU tasks* if load requires it. The GPU workers keep the HTTP pull contract, which already supports several workers on different machines.

Lease protocol:
1. `POST /worker/lease {capabilities}` returns a job (with signed input URLs) or `204`.
2. `POST /worker/jobs/{id}/heartbeat {progress, stage}` returns `{cancel: bool}`.
3. `PUT` the output to the signed upload URL, then `POST /worker/jobs/{id}/complete {metrics}`.
4. If there is no heartbeat for more than 120 s, the lease expires, the job returns to the queue (at most N retries), and then it is marked `failed: WORKER_LOST`.

## 6. Technology stack

| Technology | Verdict | Why / where |
|------------|---------|-------------|
| Python | ✅ MVP | Backend 3.11. GPU environments 3.10, because model dependencies are pinned there. |
| FastAPI | ✅ MVP | Async I/O for uploads, automatic OpenAPI docs, Pydantic validation. |
| PyTorch | ✅ GPU side only | Required by the models. **Not installed in the backend.** |
| OpenCV | ✅ MVP | Frame I/O, face detection (YuNet), blending. Use `opencv-python-headless` locally. |
| FFmpeg | ✅ MVP | Probing, decoding, encoding, muxing. The most reliable tool for timestamps and sync. |
| Librosa | ✅ MVP | Onsets, energy, F0 (`pyin`) for singing diagnostics. CPU-only and light. |
| Demucs | ✅ MVP (configurable) | Vocal isolation for conditioning audio. MIT licence (to be verified in Stage 2). |
| SQLite | ✅ MVP local | No setup. Fine for one user. |
| PostgreSQL | 🔜 Docker or production | Needed for concurrent writers and `SKIP LOCKED` leasing. The same SQLAlchemy and Alembic code works for both. |
| Redis | ❌ Not in MVP | Added only if needed for caching, rate limits or a CPU task queue at scale. |
| Celery | ❌ Not in MVP | See §5. |
| Docker | ✅ Optional locally, required for the server | A Compose file for backend + PostgreSQL. Docker Desktop on a 2017 MacBook with 16 GB is heavy, so native `uv` or `venv` stays the default local setup. A separate CUDA image for the GPU worker on a future server. |
| Google Colab | ✅ Experiments + MVP GPU worker | Free T4, with Pro for L4 or A100. Not production. |
| Google Drive | ✅ Weights and experiment artifacts | Mounted in Colab for weight caching, checkpoints and benchmark outputs. **Not** used for user media transfer, which goes through signed URLs from the backend. |
| S3-compatible storage (Cloudflare R2 or MinIO) | 🔜 Future | Behind `StorageBackend`. R2 has a free tier and no egress fees, but needs approval before use. |
| Cloudflare Tunnel | ✅ MVP | Free and outbound-only. Exposes **only** the worker API (and optionally the app) from the MacBook to Colab. |
| GitHub + Actions | ✅ MVP | Source control. CI runs lint and tests on CPU only. |

## 7. Data flow — full job

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant FE as Frontend
  participant API as Backend API
  participant CPU as CPU worker
  participant ST as Storage
  participant DB as DB / queue
  participant GW as GPU worker (Colab)

  U->>FE: choose video + song, confirm consent
  FE->>API: POST /uploads (stream)
  API->>ST: save with generated id
  API->>DB: file rows
  FE->>API: POST /jobs {video_id, audio_id}
  API->>DB: job = validating
  API-->>CPU: enqueue validate+detect
  CPU->>ST: ffprobe, sample frames, detect + track faces
  CPU->>DB: face tracks, job = awaiting_face_selection
  FE->>API: GET /jobs/{id} (poll) → faces + thumbnails
  U->>FE: pick face
  FE->>API: POST /jobs/{id}/start {track_id, model, preset}
  API-->>CPU: audio prep (vocals 16k, features) + face crop video
  CPU->>ST: conditioning audio, crop video, crop boxes
  CPU->>DB: job = queued
  loop poll
    GW->>API: POST /worker/lease
  end
  API->>GW: job + signed GET URLs
  GW->>ST: download inputs
  GW->>GW: adapter.generate() (+heartbeats, cancel check)
  GW->>ST: PUT generated crop video (signed URL)
  GW->>API: complete {metrics}
  API-->>CPU: reconstruct
  CPU->>ST: composite into frames, encode, mux ORIGINAL audio, verify sync
  CPU->>DB: job = completed
  FE->>API: GET /jobs/{id}/output (auth) → stream MP4
```

## 8. Data flow — media transformations

```mermaid
flowchart TD
  V[Original video] --> P1[ffprobe validate] --> N[Normalise fps/rotation]
  N --> FD[Face detect + track]
  FD --> SEL{User selects track}
  SEL --> CROP[Stabilised face-crop video + crop boxes]
  A[Original song] --> P2[ffprobe validate]
  P2 --> SEP[Vocal isolation]
  SEP --> R16[16 kHz mono, loudness-normalised vocals]
  P2 --> FEAT[Energy · onsets · F0 · sustained notes]
  CROP & R16 --> GEN[Model adapter: generate crop]
  GEN --> COMP[Blend crop back into original frames]
  COMP --> ENC[Encode H.264]
  A --> MUX
  ENC --> MUX[Mux with ORIGINAL song] --> CHK[Sync + duration check] --> OUT[Output MP4]
  FEAT -. diagnostics / future conditioning .-> GEN
```

## 9. Core data model (MVP)

```mermaid
erDiagram
  USER ||--o{ JOB : owns
  USER ||--o{ MEDIA_FILE : owns
  JOB ||--|| MEDIA_FILE : video
  JOB ||--|| MEDIA_FILE : audio
  JOB ||--o{ FACE_TRACK : detected
  JOB ||--o{ JOB_EVENT : history
  JOB ||--o| MEDIA_FILE : output
  WORKER ||--o{ JOB : leases
  JOB {
    uuid id
    string status
    string model_name
    string model_version
    json params
    uuid selected_track_id
    int attempt
    uuid lease_worker_id
    datetime lease_expires_at
    bool cancel_requested
    json metrics
    string error_code
  }
  MEDIA_FILE {
    uuid id
    string kind
    string storage_key
    string sha256
    json probe
    datetime expires_at
  }
```

## 10. API outline (detailed in Stage 2 `API_SPECIFICATION.md`)
- `GET /api/v1/health`, `GET /api/v1/models`
- `POST /api/v1/uploads`, `DELETE /api/v1/uploads/{id}`
- `POST /api/v1/jobs`, `GET /api/v1/jobs`, `GET /api/v1/jobs/{id}`, `POST /api/v1/jobs/{id}/start`, `POST /api/v1/jobs/{id}/cancel`, `POST /api/v1/jobs/{id}/retry`, `DELETE /api/v1/jobs/{id}`
- `GET /api/v1/jobs/{id}/faces/{track_id}/thumbnail`, `GET /api/v1/jobs/{id}/output`
- Worker (worker token only): `POST /api/v1/worker/lease`, `POST /api/v1/worker/jobs/{id}/heartbeat`, `POST /api/v1/worker/jobs/{id}/complete`, `POST /api/v1/worker/jobs/{id}/fail`

## 11. Replacing Colab later
A dedicated GPU server runs the **same** `ai/worker` package in a CUDA Docker image, with the same env vars (`BACKEND_URL`, `WORKER_TOKEN`, `MODELS=musetalk`). Several workers can lease from the same queue. Only the backend's database (PostgreSQL) and storage (S3) need upgrading. The application code does not change.
