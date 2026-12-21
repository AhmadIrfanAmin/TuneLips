# MuseTalk 1.5 adapter

`adapter.py` contains `MuseTalkAdapter`, which implements `LipSyncAdapter` (`../base.py`). It runs MuseTalk's official inference script in MuseTalk's own Python 3.10 environment, as a subprocess. See `docs/decisions/ADR-0003-stage4-musetalk-colab.md`.

- **Environment and weights:** built and downloaded by `lipsync_ai.colab.setup_musetalk` (Colab notebook cell 4). Weights are checksum-verified and listed with their licences in `models_manifest.json`.
- **Configuration:** `LIPSYNC_MUSETALK_DIR` (checkout with `models/`) and `LIPSYNC_MUSETALK_PYTHON` (the environment's python).
- **Parameters** (job `params`, defaults in `DEFAULT_PARAMS`): `use_float16`, `batch_size`, `extra_margin`, `parsing_mode`, `left_cheek_width`, `right_cheek_width`, `vocal_isolation`.
- **Tests:** `ai/tests/test_musetalk_adapter.py` uses a fake MuseTalk checkout. The real model runs only on a GPU.

Open licence questions for the weights: `docs/LICENSING_REVIEW.md`.
