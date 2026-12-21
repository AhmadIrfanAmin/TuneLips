# ADR-0001: Stage 1 decisions

Status: **Accepted** (approved by the project owner on 2026-12-18)

| # | Decision | Reason |
|---|----------|--------|
| D1 | Build from scratch in `lipsync-project/` | There was no existing code |
| D2 | The project owner manages git | Owner's preference |
| D3 | Database-backed job queue + pull-based HTTP GPU worker. No Redis/Celery in the MVP | Colab cannot accept incoming connections and disconnects often. Avoids extra infrastructure |
| D4 | SQLite locally, PostgreSQL for Docker and production, same SQLAlchemy code | Lightweight on the MacBook. The schema is tested on both |
| D5 | React + Vite + TypeScript frontend | Simple, fast, widely known |
| D6 | **MuseTalk 1.5 only** for now. LatentSync and InfiniteTalk deferred | Lightest model (runs on a free T4), MIT code licence, training code released |
| D7 | Permissively licensed face detection (MediaPipe or OpenCV YuNet), not InsightFace | InsightFace pretrained weights are non-commercial |
| D8 | Stage 4 GPU: free Colab T4 first, up to about US$10 of pay-as-you-go units. Fine-tuning costed separately | Budget under US$100 |
| D9 | MVP authentication: a single bearer token. Every row has `owner_id` | Ready for multiple users without a schema change |

Consequences: one model means no fallback if MuseTalk handles singing poorly. The trigger for proposing a second model is in MODEL_COMPARISON.md §5.4.
