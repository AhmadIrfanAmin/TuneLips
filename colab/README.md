# Colab: TuneLips MuseTalk GPU worker

`01_musetalk_gpu_worker.ipynb` makes a free Colab T4 GPU the lip-sync worker for the app running on your Mac.

## How it connects

```
Browser ─► Mac: make dev (API + CPU worker + frontend)
                 ▲
                 │  HTTPS through `make tunnel` (Cloudflare, free, outbound-only)
                 │  worker pulls jobs: lease → download → generate → upload → complete
Colab T4: notebook cell 6 (python -m lipsync_ai.worker, adapter = MuseTalk 1.5)
```

## One-time preparation (Mac)
```bash
brew install cloudflared            # tunnel program (free)
make worker-token NAME=colab        # copy the token; it is shown only once
make colab-bundle                   # creates dist/lipsync-worker.zip
```
Upload `dist/lipsync-worker.zip` to Google Drive as **My Drive/lipsync/lipsync-worker.zip**. Run `make colab-bundle` again and re-upload whenever the worker code changes.

## Every session
1. Mac: `make dev`, and in a second terminal `make tunnel`. Copy the `https://….trycloudflare.com` URL. It changes every time you restart the tunnel.
   *If `make tunnel` fails with "failed to request quick Tunnel … Timeout"* (Cloudflare is slow or blocked on some networks), use `make tunnel-ssh` instead. It uses localhost.run over SSH, needs nothing installed, and gives a `https://….lhr.life` URL.
2. Colab: open the notebook, set the runtime to **T4 GPU**, and put the tunnel URL in Secrets as `LIPSYNC_BACKEND_URL`. The `LIPSYNC_WORKER_TOKEN` secret stays the same.
3. Run cells 1–4 (setup), optionally 5 (quick test), then 6 (worker).
4. In the app, choose **MuseTalk 1.5** and click Generate.

## What gets stored where
| Item | Where | Notes |
|------|-------|-------|
| Model weights (about 4 GB) | `My Drive/lipsync/models/` | Downloaded once and checksum-verified. See `models_manifest.json` for sources, revisions, SHA-256 and licences |
| MuseTalk code | `/content/MuseTalk` (temporary) | Commit recorded in `My Drive/lipsync/musetalk_env.json` |
| MuseTalk Python 3.10 environment | `/content/musetalk-env` (temporary) | Rebuilt each session (about 10 min) |
| User media | `/tmp/lipsync-job-*` (temporary) | Deleted after every job |
| Secrets | Colab Secrets | Never in cells or outputs |

## Limits and tips
- Free Colab GPUs are not guaranteed and sessions end after idle time or a few hours. A job that is running when Colab disconnects is re-queued automatically after about 2 minutes, up to 3 attempts.
- Cloudflare quick tunnels limit uploads to 100 MB. The worker re-encodes its output (512×512, CRF 20) to stay well below that.
- Colab's terms are aimed at interactive use. Keep the notebook open while the worker runs. This setup is for development and experiments, not production.

## Later notebooks (Stage 4, after MuseTalk runs)
| Notebook | Purpose |
|----------|---------|
| `04_model_comparison.ipynb` | MuseTalk variant evaluation (MODEL_COMPARISON.md §5.4) |
| `05_dataset_preparation.ipynb` | Dataset pipeline, split by performer (needs cleared data) |
| `06_finetuning_experiments.ipynb` | Only after approval, with a cost estimate |
