# TuneLips

*Singing lip-sync: make the person in a video sing your song.*

Upload a video and a song, choose which person should sing, and get back a video where that person's mouth follows the song. It is built for **singing**, not just speech.

> **Status: Stage 3 (MVP app, awaiting review).** The full journey works on a MacBook: upload → find faces → choose the singer → generate → progress/cancel → preview → download → history → delete. Generation currently uses a **mock model** that leaves the mouth unchanged. The real **MuseTalk 1.5** GPU worker on Colab is Stage 4. See [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md).

## How it fits together

```
Browser (React) ──► Backend API (FastAPI, on your Mac, no GPU)
                        │  SQLite/PostgreSQL · local file storage · CPU media work
                        ▲
                        │  HTTPS pull: lease → heartbeat → upload result
                GPU worker (Colab now, GPU server later) ──► MuseTalk 1.5 adapter
```

The backend never imports any AI model code. GPU workers talk to it only through the versioned contract in `shared/`. See [docs/SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md).

## Requirements (local machine)
- macOS or Linux, Python **3.11**, Node **20+**, `ffmpeg` (`brew install ffmpeg`), `make`.
- No GPU, CUDA or PyTorch is needed locally.
- Docker is optional. It is only needed to test against PostgreSQL.

## Setup

```bash
cd lipsync-project
cp .env.example .env
cp frontend/.env.example frontend/.env.local

make setup        # creates .venv, installs Python + npm dependencies (~550 MB)
```

## Run

```bash
make dev
```

`make dev` starts four processes in one terminal. Press Ctrl+C to stop them all.

| Process | What it does |
|---------|--------------|
| API | http://localhost:8000 (docs at `/api/docs`) |
| CPU worker | Face detection, preparation, final video rendering |
| Mock GPU worker | Stands in for the Colab MuseTalk worker. Talks to the API over HTTP |
| Frontend | http://localhost:5173 |

The first run also applies database migrations, downloads the face detection model (232 KB, checksum verified), and generates any missing secrets in `.env`. Sign in with the `LIPSYNC_API_TOKEN` value from `.env`.

Individual processes: `make dev-backend`, `make dev-worker`, `make dev-frontend`.

Check it is working:
```bash
curl http://localhost:8000/api/v1/health/ready
curl -H "Authorization: Bearer $YOUR_TOKEN" http://localhost:8000/api/v1/models
```

Manual test checklist: [docs/MANUAL_TEST_CHECKLIST.md](docs/MANUAL_TEST_CHECKLIST.md).

## Checks

```bash
make lint            # Ruff
make typecheck       # mypy --strict
make test            # pytest (backend, shared, ai), including a real-ffmpeg end-to-end test
make cov             # tests + coverage (minimum 85%)
make frontend-check  # ESLint, Prettier, tsc, Vitest, build
make check           # all of the above, as CI runs it
```

Optional PostgreSQL stack: `make docker-up`. This needs `POSTGRES_PASSWORD` and `LIPSYNC_API_TOKEN` in `.env`.

## Repository layout
`backend/` API · `shared/` worker contract · `ai/` model adapters and worker · `frontend/` web UI · `colab/` notebooks · `docker/` · `docs/`. See [docs/REPOSITORY_STRUCTURE.md](docs/REPOSITORY_STRUCTURE.md).

## Rules that matter
- Never commit model weights, media, datasets or `.env`. `.gitignore` blocks them.
- Each model gets its own adapter and its own environment. The backend stays CPU-only.
- Nothing here is cleared for commercial use yet. See [docs/LICENSING_REVIEW.md](docs/LICENSING_REVIEW.md).

## Documentation
[Requirements](docs/PRODUCT_REQUIREMENTS.md) · [Architecture](docs/SYSTEM_ARCHITECTURE.md) · [API](docs/API_SPECIFICATION.md) · [Coding standards](docs/CODING_STANDARDS.md) · [Testing](docs/TESTING_STRATEGY.md) · [Contributing](docs/CONTRIBUTING.md) · [Model comparison](docs/MODEL_COMPARISON.md) · [Security](docs/SECURITY_AND_PRIVACY.md) · [Licensing](docs/LICENSING_REVIEW.md) · [Deployment](docs/DEPLOYMENT_STRATEGY.md) · [Roadmap](docs/DEVELOPMENT_ROADMAP.md)
