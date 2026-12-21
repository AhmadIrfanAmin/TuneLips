# ADR-0004: Product name "TuneLips"

Status: **Accepted** (chosen by the project owner on 2026-12-21)

- Product name: **TuneLips**. It is used in the website title and header, the API docs title, download file names (`tunelips-<id>.mp4`), the synthetic-media notice inside each output video, and the docs.
- **Unchanged on purpose:** internal technical names (`lipsync_*` Python packages, `LIPSYNC_*` settings, folder names, the database). Renaming them would break existing `.env` files, the Colab bundle and the registered workers, with no visible benefit. They can be renamed later in one planned change if needed.
- Before public use: confirm trademark availability, domains and app-store names. "LipTune" is already taken; check that TuneLips is clearly distinct from it.
