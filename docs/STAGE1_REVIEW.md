# Stage 1 Review — Summary for Approval

Status: **Awaiting approval.** Nothing has been implemented.
Date: 2026-12-18

This file is the Stage 1 approval-gate summary. Details live in the linked documents.

| # | Gate item | Where |
|---|-----------|-------|
| 1 | Existing application assessment | Section 1 below |
| 2 | Proposed architecture | [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) |
| 3 | Technology stack | [SYSTEM_ARCHITECTURE.md §6](SYSTEM_ARCHITECTURE.md#6-technology-stack) |
| 4 | Model selection strategy | [MODEL_COMPARISON.md](MODEL_COMPARISON.md) |
| 5 | Estimated infrastructure costs | [DEPLOYMENT_STRATEGY.md §5](DEPLOYMENT_STRATEGY.md#5-cost-estimate) |
| 6 | Risks and limitations | Section 4 below, [LICENSING_REVIEW.md](LICENSING_REVIEW.md), [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) |
| 7 | Implementation milestones | [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) |
| – | Requirements | [PRODUCT_REQUIREMENTS.md](PRODUCT_REQUIREMENTS.md) |
| – | Dataset strategy | [DATASET_STRATEGY.md](DATASET_STRATEGY.md) |
| – | Repository plan and coding standards proposal | Sections 2 and 3 below |

---

## 1. Existing application assessment

### What was inspected
- `/Users/ahmad/Development/github/lipsync-project/`: the full folder, including hidden files.
- Git configuration for that folder.
- Neighbouring folders that might hold an earlier lip-sync app, read-only, names and a keyword search only: `voice-singing/`, `my-ai-platform/`.

### Findings

| Area | Finding |
|------|---------|
| Frontend | **None exists.** |
| Backend | **None exists.** |
| Video upload | None. |
| Audio upload | None. |
| Lip-sync processing | None. |
| Dependencies | None (no `requirements.txt`, `package.json`, `pyproject.toml`). |
| Config / env vars | None. |
| Tests | None. |
| Duplicated / unnecessary code | None (no code). |
| Only file present | `PROJECT_MASTER_PLAN.md` |

**Conclusion: this is a greenfield project.** Nothing needs to be reused, modified or replaced. Every component in the architecture is "add".

### Related folders found (not part of this project)
- `../voice-singing/seed-vc/` is a checkout of Seed-VC, a singing **voice conversion** project, not lip-sync. It contains a `vocal_separator.py` that may be a useful reference later, because singing lip-sync needs vocals isolated from the music (see MODEL_COMPARISON.md). **We will not copy code from it without checking its licence first.**
- `../my-ai-platform/` is an unrelated TypeScript monorepo ("Switchline"). No lip-sync code.
- If an existing lip-sync application exists somewhere else, **please tell me its location**. I found none.

### Git
You manage git and the repository setup yourself (decision recorded 2026-12-18). I will not run any git commands. One note for your own setup: git currently reports `/Users/ahmad` as the repository root, so take care which folder you run `git add` from. The project will include a `.gitignore` that blocks media, model weights and `.env` files.

---

## 2. Repository plan (proposed)

This follows the master plan's suggested structure, with changes for a greenfield repository. The folder stays `lipsync-project/` unless you want it renamed.

```
lipsync-project/
├── frontend/                 # React + Vite + TypeScript SPA
│   ├── src/{components,features,pages,api,hooks,styles}/
│   └── package.json
├── backend/                  # FastAPI app — NO torch, NO CUDA deps
│   ├── app/
│   │   ├── api/v1/           # routers only
│   │   ├── core/             # config, logging, security, errors
│   │   ├── db/               # SQLAlchemy models + Alembic migrations
│   │   ├── schemas/          # Pydantic request/response models
│   │   ├── services/         # business logic (jobs, uploads, faces)
│   │   ├── repositories/     # DB access
│   │   ├── workers/          # local CPU worker (validation, face detect, ffmpeg)
│   │   ├── storage/          # StorageBackend interface + local impl
│   │   ├── media/            # ffprobe/ffmpeg wrappers, audio analysis
│   │   └── worker_api/       # endpoints the remote GPU worker talks to
│   ├── tests/
│   └── pyproject.toml
├── ai/                       # GPU side — runs on Colab / GPU server only
│   ├── worker/               # pull-based GPU worker (lease → run → upload)
│   ├── adapters/
│   │   ├── base.py           # LipSyncAdapter interface
│   │   ├── musetalk/
│   │   └── (latentsync/ — later, only if approved)
│   ├── common/               # crop/composite, chunking, audio prep
│   ├── evaluation/           # metrics + benchmark runner
│   ├── training/             # fine-tuning (Stage 4+)
│   └── requirements/         # one requirements file per model (isolated envs)
├── shared/                   # job/contract JSON schemas shared by backend & ai
├── colab/                    # 01_…06_ notebooks (thin: they call ai/ code)
├── datasets/README.md        # dataset registry rules; no media in Git
├── checkpoints/README.md     # where weights live; no weights in Git
├── scripts/
├── docker/
├── docs/
├── .github/workflows/ci.yml
├── .env.example
├── .gitignore                # blocks media, weights, .env, datasets
└── README.md
```

Changes from the master plan's structure, and why:
- The model adapters live in `ai/adapters/`, not `backend/app/adapters/`. The backend must never import MuseTalk (or any future model) code. The backend only knows a model *name* and *version*. The GPU worker owns the adapters.
- `shared/` is added. It holds the job contract (JSON schema) between the backend and the GPU worker, so either side can be replaced on its own.
- `backend/app/media/` is added. It holds the CPU-only ffmpeg and audio utilities.
- `backend/app/models/` is renamed to `db/`. The word "models" would be ambiguous with AI models.

---

## 3. Coding standards proposal (finalised in Stage 2 as `docs/CODING_STANDARDS.md`)

| Area | Proposal |
|------|----------|
| Python version | Backend: **3.11**. AI worker: **3.10** (MuseTalk and InfiniteTalk document 3.10; MuseTalk uses PyTorch 2.0.1 with cu118). Each model gets its own environment. |
| Lint / format | Ruff (lint + format), line length 100. mypy in `--strict` mode for `backend/app/core`, `services` and `shared`; relaxed elsewhere. |
| Types / validation | Type hints required. Pydantic v2 for every API schema and the worker contract. |
| Structure | Layering: router → service → repository. Routers contain no logic. Services contain no SQL. |
| Errors | One domain exception hierarchy, mapped to RFC 7807 problem+json. Never return a stack trace or a storage path to clients. |
| Logging | Structured JSON logs (structlog) with `job_id` and `request_id`. Never log file contents, signed URLs or tokens. |
| Config | `pydantic-settings`. All secrets come from env vars. `.env.example` is committed; `.env` never is. |
| Tests | pytest, with coverage required on the backend. Media fixtures are tiny generated clips. GPU tests are marked and skipped in CI. |
| Frontend | TypeScript strict mode, ESLint + Prettier, feature folders, API base URL from `VITE_API_BASE_URL`. |
| Git | Small PRs, Conventional Commits, CI must pass. Model weights, media and datasets are blocked by `.gitignore` and a pre-commit size check. |
| Docs | Docstrings on public interfaces. Every major technical decision is recorded in `docs/decisions/` (short ADRs). |

---

## 4. Top risks and limitations

1. **Licensing is the biggest commercial risk.** The model code licences look permissive (MIT and Apache-2.0). Several *weights and dependencies* are not cleared for commercial use: MuseTalk's HDTF caveat, face-parsing weights trained on CelebAMask-HQ, possible InsightFace use, and LatentSync's OpenRAIL++ use restrictions. See [LICENSING_REVIEW.md](LICENSING_REVIEW.md). **Nothing is commercially cleared yet.**
2. **MuseTalk was not trained on singing.** Published sync scores are for speech. Singing quality is unknown until we test it ourselves (Stage 4).
3. **GPU limits on Colab.** MuseTalk 1.5 inference is documented to run on a 4 GB GPU, so a free Colab T4 should be enough. We will confirm this by testing. MuseTalk *fine-tuning* is much heavier: about 32 GB per GPU for stage 1 and about 54 GB or more for stage 2 (README figures). That needs an A100 or H100, which is paid. Fine-tuning will be costed before anything is run.
3a. **MuseTalk-only risk.** With one model there is no fallback if MuseTalk handles singing poorly. It has documented weaknesses: a 256 px face, frame-by-frame jitter, and weak identity detail. The adapter interface keeps a second model easy to add later.
4. **Colab is not a server.** Sessions disconnect, GPUs are not guaranteed, and Colab cannot accept incoming connections. The design therefore uses a *pull-based* worker. Colab's terms restrict some kinds of long-running or remote-controlled use, so Colab is for experiments only, not production.
5. **Reaching the MacBook from Colab.** The Colab worker must reach the backend on your MacBook. That needs a free tunnel (Cloudflare Tunnel) or a small hosted relay. The tunnel is an internet-facing surface and must use token authentication.
6. **Misuse risk.** Lip-sync of real people can be used for non-consensual impersonation. Consent confirmation, a synthetic-media disclosure and watermarking are planned. See [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md).
7. **Model facts can go out of date.** The facts here come from the official README and model-card pages, checked on 2026-12-18. Newer model releases should be checked again before Stage 4.

---

## 5. Decisions requiring your approval

| # | Decision | My recommendation |
|---|----------|-------------------|
| D1 | Build from scratch in `lipsync-project/`, with no existing code | ✅ **Decided by you** |
| D2 | Git and repository setup | ✅ **Decided: you manage git.** I run no git commands. |
| D3 | Job queue for the MVP | **Database-backed queue + pull-based HTTP worker.** Add Redis/Celery only when we have several workers (Stage 5). See SYSTEM_ARCHITECTURE §5. |
| D4 | Database | **SQLite locally, PostgreSQL in Docker/production.** Same SQLAlchemy code for both. |
| D5 | Frontend | **React + Vite + TypeScript** |
| D6 | Models | ✅ **Decided: MuseTalk 1.5 only for now.** LatentSync and InfiniteTalk are deferred. A second adapter is added later only with your approval. |
| D7 | Face detection library | A permissively licensed detector (**MediaPipe or OpenCV YuNet**), **not InsightFace** (its pretrained weights are non-commercial) |
| D8 | GPU budget for Stage 4 | MuseTalk inference: **about US$0** on a free T4, or about US$10 for pay-as-you-go units if T4s are unavailable. Fine-tuning is costed separately and approved before it runs. |
| D9 | Authentication for the MVP | Single local user plus an API-token design. Full user accounts in Stage 5. |

## 6. Files created in Stage 1
- `docs/STAGE1_REVIEW.md` (this file)
- `docs/PRODUCT_REQUIREMENTS.md`
- `docs/SYSTEM_ARCHITECTURE.md`
- `docs/MODEL_COMPARISON.md`
- `docs/DATASET_STRATEGY.md`
- `docs/DEPLOYMENT_STRATEGY.md`
- `docs/SECURITY_AND_PRIVACY.md`
- `docs/LICENSING_REVIEW.md`
- `docs/DEVELOPMENT_ROADMAP.md`

No source code was written or changed. No packages were installed. No model weights were downloaded. No GPU jobs were run. Tests executed: none (there is no code yet). Additional cost so far: US$0.

## 7. Next step
Reply with **"Stage 1 approved"**, with any changes to D3, D4, D5, D7 or D9. Stage 2 will start with the coding standards and the project skeleton. It will not include git commands, which you handle yourself.
