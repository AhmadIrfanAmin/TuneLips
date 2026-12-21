# ADR-0003: Running MuseTalk 1.5 on Colab

Status: **Accepted for Stage 4 step 1.** The owner approved Stage 3 and the recommended tunnel on 2026-12-18. Not yet verified on a real GPU (see "Verification").

| # | Decision | Reason |
|---|----------|--------|
| 1 | **The adapter calls MuseTalk's official script** (`python -m scripts.inference --version v15`) as a subprocess, in MuseTalk's own Python 3.10 environment | MuseTalk pins PyTorch 2.0.1/cu118 and mmcv 2.0.1, which conflict with Colab's default Python. Calling the official script keeps us on the supported path. Cost: the model is reloaded for every job (an estimated 20–40 s, to be measured). Calling it in-process is a later optimisation. |
| 2 | **The wrapper judges success by the output file, not the exit code** | The official script catches errors per task, prints them, and exits 0. |
| 3 | **All paths and options are passed explicitly**, and working paths never contain spaces | Defaults for `--unet_config` and `--inference_config` do not match v1.5. The script uses `os.system` with unquoted paths. |
| 4 | **Weights are downloaded from the original sources** (huggingface.co, pytorch.org, Google Drive), not via `hf-mirror.com` as MuseTalk's `download_weights.sh` does. Each Hugging Face file is checked against its published SHA-256, the torchvision file against the hash in its name, and the Google Drive file is recorded on first download | Avoids trusting a third-party mirror. Integrity is checked, and every download is recorded in `models_manifest.json` (source, revision, SHA-256, licence). |
| 5 | **Only the v1.5 inference weights are downloaded** (about 4 GB). The v1.0 model and the SyncNet checkpoint are skipped | Fits in free Google Drive (15 GB). SyncNet is only needed for training and evaluation, and will be added when the evaluation step needs it. |
| 6 | **Vocal isolation runs on the GPU worker** with Demucs `htdemucs` (`--two-stems vocals`), turned on by default. If it fails, the full song is used and a warning is recorded | Implements ADR-0002 #1. The model listens to the voice, not the instruments. |
| 7 | **The worker uploads video only**, re-encoded at CRF 20, 25 fps | The backend muxes the original song. This keeps uploads below the 100 MB Cloudflare quick-tunnel limit. |
| 8 | **Cloudflare quick tunnel** (`make tunnel`) connects Colab to the Mac. It is free, outbound-only, and needs no router changes | Approved recommendation. The URL changes every run, so links handed to the worker use the address the worker connected through, unless `LIPSYNC_WORKER_BASE_URL` is set. `Host` is validated. |
| 9 | **Peak GPU memory is measured with `nvidia-smi`** (whole GPU, polled every second) | MuseTalk runs in another process, so `torch.cuda.max_memory_allocated` is not available to the worker. The figure is labelled as approximate in reports. |
| 10 | **The worker code reaches Colab as a zip on Drive** (`make colab-bundle`) | The repository is managed by the owner and may be private. The bundle is code only, no secrets (36 KB). |

## Verification
- Tested locally against a **fake** MuseTalk checkout that mimics the script's interface and quirks: explicit arguments, silent failure with exit 0, crash, cancellation, Demucs fallback, video-only output, parameter validation.
- Weight verification tested with a fake Hugging Face API: a good file passes, a tampered file is deleted, nothing is re-downloaded.
- **Not yet verified on a real GPU.** The first real run on Colab is the check for environment install, weights, real inference, speed, VRAM and quality. Problems found there will be fixed and recorded here.
