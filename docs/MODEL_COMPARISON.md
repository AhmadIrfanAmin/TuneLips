# Model Comparison and Selection Strategy

Status: Draft v2 (Stage 1). **Decision: MuseTalk 1.5 only, for now (see §3).** The comparison table is kept as the record of why. **No model has been run yet. Every quality judgement below is a hypothesis to test, not a result.**
Sources: the official GitHub README and Hugging Face model card of each model, read on 2026-12-18. A "not stated" entry means the official pages do not say.

## 1. Candidates — documented facts

| | **MuseTalk 1.5** | **LatentSync 1.6** | **InfiniteTalk** |
|---|---|---|---|
| Maker | TMElyralab (Tencent Music) | ByteDance | MeiGen-AI |
| Released | 1.5: 2025-03-28. Training code: 2025-04-05 | 1.6: 2025-06-11 (1.5: 2025-03-14) | 2025-08-19 |
| Approach | Single-step latent inpainting of the mouth region (VAE latent, Whisper audio features). Not diffusion sampling. | Audio-conditioned latent diffusion (Stable Diffusion / AnimateDiff based), Whisper audio, SyncNet supervision | Audio-driven video generation built on Wan2.1-I2V-14B, with wav2vec2 audio. Regenerates the **whole frame**, including head and body motion. |
| Face / output resolution | 256×256 face region | 512×512 (1.6). 256 in 1.5 | 480p / 720p full frame |
| Inference VRAM (stated) | Works on a **4 GB** laptop GPU in fp16 | **18 GB (1.6)**, 8 GB (1.5) | Not stated. Has a "very low VRAM" offload mode and fp8. 14B parameters, so a large GPU is expected. |
| Inference speed (stated) | "30fps+ on V100" (real-time mode). About 5 min for an 8 s clip on a 4 GB laptop GPU | Not stated. 20–50 diffusion steps; more steps are slower | Not stated. 40 steps by default (4–8 with LoRA accelerators) |
| Training code | ✅ Released | ✅ Released | ❌ Not released |
| Training VRAM (stated) | Stage 1: about 32 GB (batch 8). Stage 2: about 54 GB+ per GPU (tested on 8×H20) | 20 GB (`stage2_efficient`) to 55 GB (`stage2_512`) | Not stated |
| Stated limitations | 256 px cap. Weak preservation of identity details (moustache, lip shape and colour). Jitter from frame-by-frame generation | 1.5 had blurry teeth and lips (fixed in 1.6). A high guidance scale can cause distortion and jitter | Colour shift on clips over about 1 min. Camera motion is not copied exactly. Long-video control is "planned" |
| Singing claims | Not stated | Not stated | Not stated |
| Environment | Python 3.10, PyTorch 2.0.1 (cu118), mmcv / mmpose stack | Not stated on the README (see `requirements.txt`, to be checked in Stage 4) | Python 3.10, PyTorch 2.4.1 (cu121), flash-attn |
| Code licence | MIT | Apache-2.0 | Apache-2.0 |
| Weights licence | MIT, with an HDTF commercialisation caveat (see LICENSING_REVIEW) | OpenRAIL++ (use-based restrictions) | Apache-2.0 (plus Wan2.1 and wav2vec2 dependencies) |

## 2. Assessment against our criteria

Ratings in *italics* are **expected** from the architecture and the documentation, not measured. Stage 4 replaces them with real numbers.

| Criterion | MuseTalk 1.5 | LatentSync 1.6 | InfiniteTalk |
|---|---|---|---|
| Singing performance | *Unknown.* A single-step model may respond quickly to fast phrases but may under-open on loud, sustained vowels. | *Unknown.* Diffusion with a temporal module may handle sustained shapes more smoothly. | *Unknown.* The demos look expressive, but it changes more than the mouth. |
| Mouth sync | *Good on speech (reported by the authors)* | *Strong on speech (SyncNet-supervised)* | *Not comparable: whole-frame generation* |
| Sustained vowels | *Risk: frame-by-frame generation means no temporal memory, so jitter is possible* | *Likely better (temporal layers)* | *Unknown* |
| Identity preservation | *Weaker (documented)* | *Better expected at 512 px* | *Risk of drift and colour shift* |
| Visual quality | 256 px face, so blurrier on large or HD faces | 512 px face, sharper teeth and lips (documented aim of 1.6) | High, but regenerated |
| Temporal consistency | Documented jitter | Expected to be better | Good short-term, colour shift after about 1 min |
| Inference speed | **Fastest** | Slower (diffusion steps) | **Slowest** (14B) |
| VRAM | **Lowest (fits a free T4)** | 18 GB, so **does not fit a free T4 (about 15 GB)** and needs an L4 or A100. 1.5 fits a T4. | Highest |
| Training needs | Heavy (more than 32 GB per GPU) but code exists | Moderate to heavy (20–55 GB), code exists | No training code |
| Licence / commercial | Permissive code. Weights have a dataset caveat. | Permissive code. Weights carry OpenRAIL use restrictions. | Permissive, but large dependency chain |
| Fit for "change only the selected mouth" | ✅ Designed for it | ✅ Designed for it | ❌ Generates the whole frame and moves head and body |

## 3. Decision (2026-12-18): MuseTalk 1.5 only, for now

You decided to **start with MuseTalk 1.5 as the only model.**
- It is the lightest option. It runs on a free Colab T4. It has an MIT code licence and released training code.
- **LatentSync is deferred.** It is the first candidate for a second adapter if MuseTalk's singing results fall short (see §5.4), and it is added only with your approval.
- **InfiniteTalk is deferred.** It regenerates the whole frame, has no training code, needs a 14B model, and drifts on long clips.
- The adapter interface stays in place, so adding a model later changes neither the frontend nor the backend. Per working rule 7, a model is never replaced silently.

Known MuseTalk weaknesses to watch for in singing tests (from its README): the 256 px face limit, which makes large or HD faces blurrier; jitter from frame-by-frame generation; and weak identity detail (moustache, lip shape and colour). Options inside MuseTalk itself: fp32 instead of fp16 (better quality, more VRAM), an optional face upscaler (for example GFPGAN, licence to be checked), and the `bbox_shift` / mouth-openness settings.

## 4. Why speech benchmarks are not enough
Published scores (LSE-C/LSE-D, FID, FVD) come from speech datasets such as HDTF and VoxCeleb2. Singing is different:
- Long held vowels, where the mouth should stay open and stable instead of "chattering".
- Wider mouth openings and jaw drops at loud, high notes.
- Melisma (several notes on one syllable), where the mouth shape barely changes while the pitch changes.
- Music in the audio track. Speech-trained Whisper features may react to drums and instruments, so **vocal isolation before conditioning is part of the pipeline**.
- Faster consonant runs (rap, patter) and slower phrases (ballads).
- Lyrics in many languages.

## 5. Experiment-based selection strategy (run in Stage 4)

### 5.1 Benchmark set (version-controlled list; media stored outside Git)
About 30 clips of 10–20 s, all with documented rights (see DATASET_STRATEGY.md). The grid:

| Axis | Values |
|------|--------|
| Tempo | slow ballad · mid · fast / rap |
| Vocal content | sustained vowels · melisma · staccato |
| Language | ≥ 3 languages (for example English, Urdu/Hindi, Spanish) |
| Singer | ≥ 6 performers, across gender, age and skin tone |
| Face | small (<150 px), medium, large / close-up, 3/4 view |
| Resolution | 720p, 1080p |
| Scene | single face, multiple faces |
| Audio | a cappella, full mix (to test vocal isolation) |

### 5.2 Controlled conditions
The same input clips, the same seeds, the same preprocessing (crop, 25 fps, 16 kHz vocals). Default parameters first, then one tuned preset per model. The GPU type is recorded, and **all models are compared on the same GPU type** whenever VRAM allows.

### 5.3 Metrics

| Metric | What it measures | Notes |
|--------|------------------|-------|
| LSE-C / LSE-D (SyncNet) | Audio–lip sync confidence and distance | Speech-trained. Used for reference, **not** as the deciding metric. |
| **Mouth-opening vs. vocal-energy correlation** | Does the mouth open with loudness | Custom metric. Mouth aperture from face landmarks (MediaPipe) vs. the RMS of the isolated vocals. |
| **Sustained-note stability** | Mouth-shape variance inside detected held notes | Held notes are detected from stable F0 plus continuous energy. Lower variance is better, but the mouth must still be open. |
| **Onset alignment offset** | Lag between vocal onsets and mouth-opening velocity peaks | Cross-correlation. Target within ±1 frame. |
| Identity similarity | Face embedding cosine similarity, input vs. output | Use a permissively licensed embedding model (to be confirmed). |
| Sharpness / quality | Mouth-region sharpness, FID (optional) | |
| Temporal flicker | Frame-to-frame difference in the mouth region, compared with the input | |
| Speed | Seconds of compute per second of video, and total time | |
| Peak VRAM | `torch.cuda.max_memory_allocated` | |
| Failure rate | Crashes, out-of-memory, no-face errors | |
| **Human rating (deciding metric)** | Blind A/B preference and a 1–5 score for sync, naturalness and identity | At least 3 raters, randomised order, models hidden. |

### 5.4 MuseTalk-only evaluation plan
With one model, the experiments compare **MuseTalk configurations** against each other and against fixed quality targets:

| Variant | What it tests |
|---------|---------------|
| fp16 vs fp32 | Quality vs. VRAM and speed |
| Full song mix vs. isolated vocals as conditioning | Whether vocal isolation helps singing sync (expected: yes) |
| `bbox_shift` / mouth-openness settings | Wide singing mouth shapes |
| With or without a face upscaler | Sharpness on large faces |
| Temporal smoothing of the generated crops (our post-processing) | Jitter on sustained notes |

Decision rule:
1. Each variant must run reliably on a free T4 or another GPU we can afford.
2. The best variant becomes the **MuseTalk baseline preset**, recorded with its exact settings and checkpoint hash.
3. Primary score: the human 1–5 ratings for sync, naturalness and identity on singing clips.
4. Licence risk is a **gate** for commercial use (LICENSING_REVIEW.md), not a score.
5. **When to consider a second model:** the baseline is rated below 3/5 for sync on any singing category (for example sustained vowels or fast songs), and post-processing doesn't fix it. Then I propose adding LatentSync, with costs, for your approval.
6. The results go into `docs/decisions/ADR-xxx-musetalk-baseline.md`, with the raw numbers.

### 5.5 When to fine-tune
Only if the baseline fails clearly and repeatedly on a singing category (for example sustained vowels) **and** a cleared dataset exists. Fine-tuning targets the winning model, keeps the pretrained checkpoint as a baseline, and is compared on the same benchmark set. GPU and cost needs are presented for approval first.
