# Dataset Strategy

Status: Draft v1 (Stage 1). No data has been collected or downloaded.

## 1. Purposes (kept separate)

| Set | Use | Size target | Rights needed |
|-----|-----|-------------|---------------|
| **Benchmark set** | Compare models and track regressions (never trained on) | About 30 clips of 10–20 s | Evaluation use. Commercial-use rights preferred, so results can be shown publicly. |
| **Manual QA suite** | Repeatable visual checks of the product | About 15 clips (can overlap with the benchmark set) | Same as above |
| **Fine-tuning set** | Stage 4+ singing fine-tune | Starts at 2–5 h of singing video from ≥ 20 performers | **Explicit training and commercial rights plus performer consent** |
| **Validation split** | Fine-tune validation | 10–15 % of performers, held out | Same as fine-tuning |

## 2. Allowed sources
1. **Recordings we collect ourselves** with signed performer consent: friends, hired singers, or local musicians. This is the preferred source for fine-tuning.
2. **Commercially licensed stock footage or audio** whose licence explicitly allows ML training. Many stock licences forbid this, so each licence must be checked.
3. **Public datasets** only after their licence is checked. Most audio-visual talking-face datasets (HDTF, VoxCeleb2, LRS3, CelebV-HQ) are research-only or have unclear YouTube rights. They are **not** used for commercial training. At most they are used for internal research comparisons, if their terms allow even that.
4. **Synthetic tests:** generated tones or vowels over our own consented faces, for unit and regression tests.

**Forbidden:** random YouTube or social-media clips, celebrity footage, music videos, and anything without traceable rights.

## 3. Dataset registry (required for every source)
A file `datasets/registry.yaml` is committed. Media stays outside Git, in Drive or object storage.

```yaml
- id: own-2027-001
  source: "Self-recorded session, studio A"
  owner: "<rights holder>"
  license: "Custom consent + training licence v1"
  consent_status: signed          # signed | pending | none
  consent_doc_ref: "consent/own-2027-001.pdf"   # stored privately, not in Git
  commercial_use: true
  performer_permissions: "likeness for training; no public display of raw clips"
  audio_rights: "performer-owned original vocals"
  video_rights: "owned"
  allowed_purposes: [evaluation, training]
  restrictions: "delete on performer request"
  languages: [en, ur]
  performers: 3
  hours: 0.6
  added: 2027-01-10
```

Rules:
- A clip without a complete registry entry cannot enter any training pipeline. This is enforced in code by the dataset builder.
- Permissions are never invented. If a field is unknown, its value is `unknown`, and the clip is excluded from training.
- Performer withdrawal: we can locate and delete all of a performer's clips and record which checkpoints were trained on them.

## 4. Preparation pipeline (Stage 4)
1. Ingest the raw clip and check it has a registry entry.
2. Detect scene cuts and split into single-shot segments.
3. Keep segments with one dominant frontal or 3/4 face larger than 256 px and with stable tracking.
4. Separate vocals (Demucs), so the model learns from vocals but we keep the mix for tests.
5. Check audio–video sync (SyncNet offset) and discard or shift clips that are off by more than 1 frame.
6. Analyse singing: F0, energy, onsets, and tags for sustained notes. Store these per segment.
7. Run a quality filter (blur, compression, lighting).
8. **Split by performer** (no performer appears in both train and validation).
9. Write versioned manifests (`manifest_vN.jsonl`) with the hash of every file.

## 5. Manual QA and benchmark coverage
The grid from MODEL_COMPARISON.md §5.1, plus these product edge cases:
- Two or three faces, where the target is not the largest face.
- The face leaves the frame or is partly covered (microphone, hand).
- Audio longer than the video, and audio shorter than the video.
- Variable frame rate phone video. Portrait (rotated) video.
- Invalid files: wrong extension, corrupted file, audio only, video only, too long, too large.

## 6. Storage and retention
- Raw consented media: in a private Drive folder or private bucket, with access limited to the project owner.
- Consent documents: stored separately from the media, never in Git.
- Derived training caches can be regenerated. Delete them after experiments.
