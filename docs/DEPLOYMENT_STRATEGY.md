# Deployment Strategy

Status: Draft v1 (Stage 1).

## 1. Environments

| Env | Where | Contents | GPU |
|-----|-------|----------|-----|
| **Local dev** | MacBook Pro 2017 (macOS Ventura, 16 GB) | Frontend dev server, FastAPI, CPU worker, SQLite, local storage, ffmpeg | None |
| **GPU experiment** | Google Colab notebook | `ai/` package, one model environment per notebook, Drive-mounted weight cache | T4 (free) / L4 or A100 (Pro). Detected at runtime. |
| **GPU worker (MVP)** | The same Colab runtime, running `ai.worker` | Pulls jobs from the local backend through a tunnel | As above |
| **Future server** | A VPS for the backend, plus a rented GPU (RunPod, Vast.ai, Lambda or similar) or an owned GPU box | Docker Compose: backend, PostgreSQL, S3-compatible storage. CUDA worker image | Dedicated |

## 2. Local setup (lightweight)
- Python 3.11 via `uv` (fast, no conda). Node 20 LTS for the frontend.
- `brew install ffmpeg`.
- Docker is **optional** locally. Docker Desktop is heavy on a 2017 MacBook with 16 GB. The default is a native virtualenv plus SQLite. A Compose file is provided for PostgreSQL parity tests.
- No PyTorch or CUDA packages in the backend's requirements. CI checks this with an import-guard test.
- About 1–2 GB of disk for dependencies, plus media storage (cleaned up automatically).

## 3. Colab GPU worker

```mermaid
sequenceDiagram
  participant NB as Colab notebook
  participant DR as Google Drive
  participant CF as Cloudflare Tunnel
  participant BE as Backend (MacBook)
  NB->>NB: detect GPU + VRAM (nvidia-smi, torch.cuda)
  NB->>DR: mount, use cached weights (download once, verify SHA-256)
  NB->>NB: select adapters whose min_vram ≤ available
  loop until stopped / disconnected
    NB->>CF: POST /worker/lease (worker token)
    CF->>BE: forward
    BE-->>NB: job + signed URLs | 204
    NB->>BE: heartbeats, then complete/fail
  end
```

- **The GPU is never assumed.** The worker reads the GPU name and total VRAM, then advertises only the adapters that fit. MuseTalk 1.5 is documented to run on 4 GB, so any Colab GPU, including a free T4, should qualify. This will be confirmed by testing.
- **Disconnects are expected.** Leases expire after 120 s without a heartbeat, and the backend re-queues the job. Weights are cached in Drive, so a restart only reinstalls the environment (about 5–10 min, to be measured).
- **Secrets:** the worker token and tunnel URL are stored in Colab Secrets (`userdata.get`), never in notebook cells, outputs or Git. The frontend never sees worker credentials or Drive credentials.
- **Colab's terms:** Colab is meant for interactive notebooks. Its FAQ restricts some uses, such as remote control, and the free tier has usage limits. We use it only for development and experiments, with the notebook open, and **not** as a production service.

## 4. Network path MacBook ⇄ Colab
- **Cloudflare Tunnel** (free, outbound-only `cloudflared`) exposes only the `/api/v1/worker/*` routes and the signed file-transfer routes. Nothing is opened on your router.
- Alternative if no domain is available: Cloudflare quick tunnels give a temporary URL, which changes every run. That is fine for experiments.
- Everything goes over HTTPS. The worker token and the signed URLs (HMAC, expire in 15 min, scoped to one job and one file) are both required.

## 5. Cost estimate

Prices change. **Check the current Colab compute-unit rates before buying.** The numbers below are approximate, as of late 2026.

| Item | Option | Approx. cost | Notes |
|------|--------|--------------|-------|
| Local dev | MacBook | US$0 | |
| Source control + CI | GitHub Free + Actions | US$0 | CPU-only CI |
| Tunnel | Cloudflare Tunnel | US$0 | Optional domain about US$10/yr; quick tunnels are free |
| GPU (MuseTalk inference and evaluation) | Colab free T4 | US$0 | Availability not guaranteed |
| GPU fallback when no free T4 is available | Colab pay-as-you-go (100 compute units for about US$10) | **About US$0–10 for Stage 4 inference** | A T4 or L4 uses roughly a few units per hour |
| Weight and artifact storage | Google Drive (15 GB free) | US$0–3/mo | Google One 100 GB is about US$2/mo if needed |
| First MuseTalk fine-tune experiment | Rented A100 80 GB or H100 (about US$1–3/h). MuseTalk training needs about 32 GB (stage 1) and 54 GB or more (stage 2) per GPU, so Colab's A100 40 GB may only fit stage 1 | **About US$20–60** (estimate, to be approved before running) | Only after the dataset is cleared |
| **Total Stages 1–4** | | **About US$0–10 without fine-tuning, about US$30–70 with it**, within the US$100 budget | |

Future production (not approved, for planning only): a small VPS at about US$5–20/mo, plus on-demand GPU at about US$0.4–2/h depending on the card, plus object storage at about US$0–5/mo. Cost per job depends on the measured speed (Stage 4).

## 6. Future production topology

```mermaid
flowchart LR
  U[Users] --> CDN[CDN / reverse proxy<br/>TLS]
  CDN --> FE[Static frontend]
  CDN --> API[Backend containers]
  API --> PG[(PostgreSQL)]
  API --> S3[(Object storage)]
  API --> CPU[CPU workers]
  G1[GPU worker 1] -->|lease| API
  G2[GPU worker N] -->|lease| API
  G1 & G2 --> S3
  API --> MON[Logs / metrics / alerts]
```

The GPU workers use the same pull protocol as on Colab. Adding workers needs no code change. That is not production-ready until it has been load-tested (Stage 5).
