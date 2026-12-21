# Repository Structure

```
lipsync-project/
├── backend/                     FastAPI app (Python 3.11, CPU-only)
│   ├── app/
│   │   ├── main.py              create_app() factory (uvicorn --factory)
│   │   ├── api/
│   │   │   ├── deps.py          DI: settings, engine, db session, storage
│   │   │   └── v1/              routers: health, models, uploads, jobs, media, worker
│   │   ├── core/                config, logging, middleware, errors, security, model_catalog
│   │   ├── domain/              pure rules: jobs.py (state machine, progress mapping)
│   │   ├── db/                  base.py, models.py, session.py
│   │   ├── schemas/             Pydantic API models (health, models, errors)
│   │   ├── services/            uploads, jobs, artifacts, worker_jobs (GPU protocol),
│   │   │                        file_urls (signed links), maintenance, users, health
│   │   ├── repositories/        DB queries (jobs incl. atomic claims, media)
│   │   ├── storage/             StorageBackend interface + LocalStorage
│   │   ├── media/               probe, sniff, ffmpeg pipes, faces (YuNet + tracker),
│   │   │                        crop planning, compositing  (OpenCV: CPU worker only)
│   │   ├── workers/             cpu.py (CPU worker process), pipeline.py (detect,
│   │   │                        prepare, reconstruct), context.py
│   │   └── cli.py               create-worker, download-models
│   ├── migrations/              Alembic (versions/0001 = initial schema)
│   ├── tests/
│   ├── alembic.ini
│   └── pyproject.toml
├── shared/                      lipsync-contracts (Python ≥3.10)
│   ├── lipsync_contracts/worker_v1.py   backend ⇄ GPU worker messages
│   ├── schemas/worker_v1.schema.json    generated JSON Schema (make schema)
│   └── tests/
├── ai/                          lipsync-ai (Python ≥3.10, GPU side)
│   ├── lipsync_ai/
│   │   ├── adapters/            base.py (interface), mock.py, registry.py, musetalk/ (Stage 4)
│   │   ├── common/device.py     GPU/CPU + VRAM detection
│   │   ├── worker/              GPU worker: client.py, runner.py, __main__.py
│   │   ├── evaluation/          (Stage 4) metrics + benchmark runner
│   │   └── training/            (Stage 4+) fine-tuning
│   ├── requirements/            per-model GPU environments (Stage 4)
│   └── tests/
├── frontend/                    React 19 + Vite + TypeScript
│   └── src/{api,auth,components,features/{upload,jobs,system},hooks,styles}/
├── colab/                       notebooks (Stage 4)
├── datasets/README.md           rights registry rules; no media tracked
├── checkpoints/README.md        weight storage rules; no weights tracked
├── scripts/dev.sh               starts API + CPU worker + mock GPU worker + frontend
├── docker/                      backend.Dockerfile, compose.dev.yml (with PostgreSQL)
├── docs/                        all design and engineering documents
├── .github/workflows/ci.yml
├── Makefile · pyproject.toml (tool config) · .env.example · .gitignore · README.md
```

## Differences from the master plan's suggested layout
| Master plan | Here | Why |
|-------------|------|-----|
| `backend/app/adapters/` | `ai/lipsync_ai/adapters/` | The backend must not import model code. Adapters run only on GPU workers. |
| `backend/app/models/` | `backend/app/db/` | Avoids confusion between database models and AI models. |
| `ai/models/musetalk/` | `ai/lipsync_ai/adapters/musetalk/` | Python packages need an importable name. |
| none | `shared/` | One versioned contract, so backend and worker can change independently. |
| none | `backend/app/domain/` | Pure business rules, easy to test. |
| `backend/requirements.txt` | `backend/pyproject.toml` | Standard packaging with `dev` and `postgres` extras. Exact versions installed are listed in `backend/requirements.lock.txt`. |
| `colab/0x_*.ipynb` | Stage 4 | Created when the GPU work starts. |
| `backend/app/worker_api/` | `backend/app/api/v1/worker.py` | The worker API is an ordinary v1 router. Its logic is in `services/worker_jobs.py`. |

Folders marked (Stage N) are created when that stage needs them. Empty placeholder packages are avoided on purpose.
