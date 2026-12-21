# Licensing Review (preliminary)

Status: Draft v1 (Stage 1). **This is an engineering risk assessment, not legal advice.** Nothing in this project is commercially cleared. A lawyer should review this before any commercial release.

Legend: 🟢 low risk · 🟡 needs verification · 🔴 known restriction or likely blocker for commercial use.

## 1. Lip-sync models

| Item | Licence (as stated) | Commercial status | Risk |
|------|--------------------|-------------------|------|
| MuseTalk code | MIT ("no limitation for both academic and commercial usage") | Allowed | 🟢 |
| MuseTalk weights | MIT on HF. README: "available for any purpose, even commercially". **However**, the README also says to "communicate with the HDTF owner about commercialization issues", and its FAQ says 1.5 commercial use needs to be "confirmed with HDTF" | Unclear. It depends on the HDTF training-data terms | 🟡/🔴 |
| LatentSync code | Apache-2.0 | Allowed (keep the notices) | 🟢 |
| LatentSync weights | OpenRAIL++ (HF card) | OpenRAIL licences usually allow commercial use **with use-based restrictions** that must be passed on to users. The full text must be read. | 🟡 |
| LatentSync training data | Not documented in detail on the README (VoxCeleb2 and HDTF are mentioned for the SyncNet evaluation) | VoxCeleb2 and HDTF are collected from YouTube for research | 🟡 |
| InfiniteTalk code + weights | Apache-2.0 | Allowed per its licence. Users are responsible for content | 🟡 (dependencies) |
| Wan2.1-I2V-14B (InfiniteTalk base) | Not checked (reported elsewhere as Apache-2.0, to be verified) | | 🟡 |
| chinese-wav2vec2-base | Not checked | | 🟡 |

## 2. Third-party weights and libraries used by the models

| Component | Used by | Concern | Risk |
|-----------|---------|---------|------|
| Whisper tiny (OpenAI) | MuseTalk, LatentSync | MIT (code and weights), to be verified | 🟢 |
| sd-vae-ft-mse (Stability AI) | MuseTalk | Licence to be verified from the HF card | 🟡 |
| Stable Diffusion / AnimateDiff derived weights | LatentSync | The SD 1.x lineage is covered by CreativeML OpenRAIL-M use restrictions | 🟡 |
| face-parse-bisent (`79999_iter.pth`) | MuseTalk | Commonly trained on **CelebAMask-HQ, which is non-commercial research only** | 🔴 likely; replace or retrain |
| DWPose (`dw-ll_ucoco_384.pth`) | MuseTalk | Code Apache-2.0. The weights come from COCO-WholeBody training data, to be verified | 🟡 |
| S3FD / face-alignment | MuseTalk | face-alignment is BSD-3. The S3FD weights need checking | 🟡 |
| InsightFace (detection or recognition) | LatentSync data pipeline, possibly inference (to be verified) | **InsightFace pretrained models are non-commercial research only** | 🔴 if it is used at inference |
| SyncNet (`stable_syncnet.pt`, `latentsync_syncnet.pt`) | Evaluation, training | Comes with the LatentSync repo licence | 🟡 |
| mmcv / mmdet / mmpose | MuseTalk | Apache-2.0 | 🟢 |

## 3. Our own application stack

| Component | Licence | Risk |
|-----------|---------|------|
| FastAPI, Pydantic, SQLAlchemy, httpx | MIT / BSD | 🟢 |
| OpenCV (4.5+) | Apache-2.0 | 🟢 |
| OpenCV YuNet face detector | Model released as MIT in opencv_zoo, to be verified | 🟢/🟡 |
| MediaPipe | Apache-2.0 | 🟢 |
| librosa | ISC | 🟢 |
| Demucs (htdemucs) | MIT code and weights, to be verified | 🟢/🟡 |
| PyTorch | BSD-3 | 🟢 |
| FFmpeg | LGPL-2.1+, but **GPL if built with `--enable-gpl`** (for example with libx264). Calling the `ffmpeg` binary as a separate process is the usual safe pattern. If we ship a server image, we must document the build used. | 🟡 |
| x264 (H.264 encoder) | GPL-2.0 | 🟡 Separate process use. For distribution, consider licensing or an alternative encoder. |
| H.264 / AAC patents | Patent pools (MPEG LA / Via LA) | 🟡 Usually covered by platform or OS encoders. Review before commercial distribution. |
| React, Vite | MIT | 🟢 |

## 4. Data and content rights
- **Training data:** see DATASET_STRATEGY.md. No celebrity or YouTube scraping. A research-only dataset is never assumed to allow commercial use.
- **User uploads:** the user must confirm rights and consent (FR-17). The terms of service must give us only the licence needed to process their files, and only for the retention period.
- **Song recordings:** the user uploads songs that are usually copyrighted. Our output is a derivative video that contains that audio. The terms of service must make the user responsible for music rights. Publishing outputs is the user's responsibility.
- **Likeness / publicity rights:** generating a real person singing words they never sang may need that person's consent in many places. EU AI Act Article 50 requires deepfake disclosure, and US states have laws on digital replicas. A disclosure and a watermark are planned (SECURITY_AND_PRIVACY.md).

## 4a. Weights actually downloaded (Stage 4)
`lipsync_ai/colab/setup_musetalk.py` downloads exactly these files and records the source, revision, SHA-256 and licence of each in `My Drive/lipsync/models_manifest.json`:
| File | Source | Licence noted | Risk |
|------|--------|---------------|------|
| `musetalkV15/unet.pth`, `musetalk.json` | huggingface.co/TMElyralab/MuseTalk | MIT, with the HDTF caveat | 🟡/🔴 |
| `sd-vae/*` | huggingface.co/stabilityai/sd-vae-ft-mse | MIT (HF card) | 🟢 |
| `whisper/*` (tiny) | huggingface.co/openai/whisper-tiny | Apache-2.0 (HF card) | 🟢 |
| `dwpose/dw-ll_ucoco_384.pth` | huggingface.co/yzd-v/DWPose | Apache-2.0 code; COCO-WholeBody data | 🟡 |
| `face-parse-bisent/79999_iter.pth` | Google Drive (from MuseTalk's script) | Unclear, likely CelebAMask-HQ (non-commercial) | 🔴 |
| `face-parse-bisent/resnet18-5c106cde.pth` | download.pytorch.org | BSD-3 (torchvision) | 🟢 |
| Demucs `htdemucs` (downloaded by demucs at first use) | dl.fbaipublicfiles.com | MIT (Demucs) | 🟢, to be verified |

## 5. Commercial-readiness checklist (to complete before Stage 5 release)
- [ ] Read and archive the full licence text of every weight file we load. Store each file's SHA-256 next to its licence in `checkpoints/LICENSES.md`.
- [ ] Get a written answer on HDTF commercial use (MuseTalk), or retrain or fine-tune MuseTalk on cleared data.
- [ ] Replace face parsing that was trained on CelebAMask-HQ with a commercially usable alternative, or retrain it.
- [ ] Confirm whether LatentSync inference uses InsightFace weights. If yes, replace the detector with our own permissively licensed one (our adapter already does the cropping).
- [ ] Copy the OpenRAIL++ use restrictions into our terms of service, if we ship LatentSync.
- [ ] Document the FFmpeg build and its licence obligations.
- [ ] Run an automatic dependency licence scan (`pip-licenses`, `license-checker`) in CI.
- [ ] Get a lawyer's review of the terms of service, the disclosure, and the likeness and music rights.

## 6. Conclusion
- **For private research and experiments (Stages 2–4):** MuseTalk 1.5 and LatentSync 1.6 are acceptable to use.
- **For commercial use:** both have **open issues with weights and dependencies** (🔴 and 🟡 items above) that must be resolved first. The realistic commercial path is likely:
  1. Our own permissively licensed face detection and parsing.
  2. A model whose weights are cleared, or our own fine-tune on consented, cleared singing data, starting from a base model whose licence allows that.
