# Development Roadmap

Status: Draft v1 (Stage 1). Every stage ends with an approval gate. Nothing moves to the next stage without your explicit approval.

```mermaid
flowchart LR
  S1[Stage 1<br/>Planning ✅ approved] --> G1{Gate}
  G1 --> S2[Stage 2<br/>Standards + skeleton ✅ approved]
  S2 --> G2{Gate}
  G2 --> S3[Stage 3<br/>MVP app with mock + CPU pipeline ✅ approved]
  S3 --> G3{Gate}
  G3 --> S4[Stage 4<br/>Colab worker + model benchmarks<br/>+ dataset + first fine-tune]
  S4 --> G4{Gate}
  G4 --> S5[Stage 5<br/>Integration, QA, security, licensing, release]
```

## Stage 2 — Coding standards and foundation (about 1–2 weeks)
| Milestone | Output | Done when |
|-----------|--------|-----------|
| M2.1 Project files | `.gitignore` (media, weights, `.env`) and `.env.example`. Git itself is managed by you, and I run no git commands. | Files present and reviewed |
| M2.2 Standards docs | CODING_STANDARDS, CONTRIBUTING, API_SPECIFICATION, TESTING_STRATEGY, REPOSITORY_STRUCTURE | Reviewed |
| M2.3 Backend skeleton | FastAPI app, config, structured logging, error model, `/api/v1/health`, OpenAPI docs | `pytest` green |
| M2.4 Database foundation | SQLAlchemy models (jobs, files, face tracks, events, workers), Alembic, SQLite | Migration test green |
| M2.5 Contracts | `shared/` job contract v1, `LipSyncAdapter` protocol, a `MockAdapter` (CPU, returns the input crop with simple mouth motion) | Contract tests green |
| M2.6 Frontend skeleton | Vite, React, TypeScript, routing, design tokens, API client from env | Builds, lint clean |
| M2.7 CI | GitHub Actions: Ruff, mypy, pytest, frontend lint and build, gitleaks | CI green |

## Stage 3 — MVP application, end to end without a real model (about 3–5 weeks)
Built against the **MockAdapter**, so the full journey works on the MacBook before any GPU spend.
| Milestone | Output |
|-----------|--------|
| M3.1 Upload & validation | Streamed uploads, ffprobe validation, limits, error codes, tests with valid and invalid fixtures |
| M3.2 Jobs | Create, start, cancel, retry, delete. State machine. Event history. Retention cleanup task |
| M3.3 Face detection & selection | Detector plus tracker, thumbnails, selection API and UI |
| M3.4 Audio pipeline | Resample, vocal isolation (configurable), singing features (energy, onsets, F0, sustained notes) |
| M3.5 Worker protocol | Lease, heartbeat, complete and fail endpoints. Signed URLs. A local "mock GPU worker" process that uses the same `ai.worker` code |
| M3.6 Reconstruction | Crop blending, encoding, muxing the original audio, sync check |
| M3.7 Frontend features | Dashboard, uploads with previews, face picker, model and preset selection, progress, errors and retry, output preview and download, history |
| M3.8 Tests | Unit and API tests, manual QA checklist (invalid files, duration mismatch, multiple faces) |

## Stage 4 — Colab GPU and model experiments (about 3–6 weeks, GPU availability permitting)
| Milestone | Output |
|-----------|--------|
| M4.1 Notebooks 01–02 | Environment setup with GPU detection. MuseTalk 1.5 adapter, with SHA-256-checked weights cached in Drive. Notebook 03 (a second model) only if approved later. |
| M4.2 Live integration | Colab worker leases real jobs from the MacBook backend through Cloudflare Tunnel. **Status 2026-12-18:** code, notebook and tunnel tooling done and tested locally (fake MuseTalk). Awaiting the first real Colab run. |
| M4.3 Benchmark set | About 30 rights-cleared clips plus a registry |
| M4.4 Notebook 04: MuseTalk evaluation | MuseTalk variants (MODEL_COMPARISON §5.4), metrics and human ratings. `MODEL_COMPARISON.md` updated with **measured** numbers. Baseline-preset ADR, and a recommendation on whether a second model is needed |
| M4.5 Notebook 05: dataset pipeline | Manifests split by performer |
| M4.6 Notebook 06: fine-tune (only if justified and approved) | GPU and cost proposal first. Then a baseline-vs-fine-tune report |

## Stage 5 — Integration, QA and release (about 3–4 weeks)
Full journey testing. Multi-user authentication. PostgreSQL, S3 storage and multi-worker load tests. Monitoring and alerts. Security hardening. The licensing checklist closed (or an explicit decision to stay non-commercial). Final documentation set and README.

## Timeline note
These are rough estimates for one developer working with me. The largest uncertainties are Colab GPU availability in Stage 4 and how well the models handle singing.
