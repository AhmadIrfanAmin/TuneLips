# Contributing

## First-time setup
Follow the README "Setup" section (`make setup`, `make db-upgrade`).

## Making a change
1. Read the relevant design doc (architecture, API spec, coding standards).
2. Keep the change small and focused on one module or feature.
3. Add or update tests together with the code.
4. Database model changed? Create a migration:
   ```bash
   cd backend && ../.venv/bin/alembic revision --autogenerate -m "describe change"
   ```
   Review the generated file. Autogenerate is not always right.
5. Worker contract changed? Run `make schema`. A breaking change needs a new `worker_v2` module.
6. Run `make check` before committing. It must pass.

## Commit hygiene
- Never commit `.env`, tokens, model weights, media files or datasets. `.gitignore` blocks the common cases, but check `git status` anyway.
- Do not commit generated folders (`.venv`, `node_modules`, `dist`, `var`).

## Adding a dependency
- Backend: only if it is CPU-only and small. Add it to `backend/pyproject.toml` with a version range, explain why in your change, and refresh `backend/requirements.lock.txt` (`.venv/bin/pip freeze --exclude-editable > backend/requirements.lock.txt`).
- Model or GPU dependencies: put them in `ai/requirements/<model>.txt`, never in the backend.
- Check the licence first (see LICENSING_REVIEW.md).

## Adding a model (later stages; needs approval)
1. Add `ai/lipsync_ai/adapters/<model>/adapter.py` implementing `LipSyncAdapter`.
2. Add `ai/requirements/<model>.txt`.
3. Register it in `ai/lipsync_ai/adapters/registry.py`.
4. Add a `ModelSpec` to `backend/app/core/model_catalog.py`, then enable it with `LIPSYNC_ENABLED_MODELS`.
5. Record the weights' licence and SHA-256 in `checkpoints/LICENSES.md`.
6. Run the evaluation from MODEL_COMPARISON.md §5 before making it the default.
