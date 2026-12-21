# Manual Test Checklist (repeatable)

Run this after every significant change, with `make dev` running. Record the date, commit, model and result for each row. Use only media you have the rights to (DATASET_STRATEGY.md).

Model for Stage 3: **Mock (development only)**. It checks the pipeline, not lip quality. From Stage 4, repeat with MuseTalk and also rate sync quality (MODEL_COMPARISON.md §5).

## A. Happy path
| # | Steps | Expected |
|---|-------|----------|
| A1 | Sign in with the token from `.env` | The New video page opens |
| A2 | Choose a 10–30 s MP4 with one clear face, and a song | Both previews play in the browser |
| A3 | Tick the consent box, then click **Upload and find faces** | Upload progress shows, then the job page opens with "Finding faces" |
| A4 | Wait | "Choose the singer" appears with one face thumbnail, already selected |
| A5 | Click **Generate** | The progress bar moves through Preparing → Waiting for GPU worker → Generating → Building final video |
| A6 | Wait for **Done** | The result plays and you can seek. Its length equals the song's. You hear the song |
| A7 | Click **Download MP4** | The file downloads and plays in QuickTime. Its comment field says "AI-generated" |
| A8 | Open **History** | The job is listed with a thumbnail and "Done" |
| A9 | Click **Delete job and files** | The job disappears from History, and its links stop working |

## B. Faces
| # | Case | Expected |
|---|------|----------|
| B1 | Video with 2–3 people | One thumbnail per person. The selected person is the one composited |
| B2 | The target face is small (far from the camera) | The "Face is small" warning shows |
| B3 | The face leaves the frame for a while | The "hidden for part of the video" warning shows. Those frames stay unchanged |
| B4 | Video with no face (landscape) | Fails with "No face was found…". There is no retry button |
| B5 | Portrait phone video (rotation metadata) | Thumbnails and the result are the right way up |

## C. Duration and format
| # | Case | Expected |
|---|------|----------|
| C1 | Song longer than the video | A warning says the video repeats. The result is as long as the song |
| C2 | Song shorter than the video | A warning says the video is trimmed. The result is as long as the song |
| C3 | Song over 3 min | Upload rejected: "The limit is 180 s" |
| C4 | 4K video | Accepted. A notice says it will be returned at 1920x1080. The result is 1080p |
| C4b | Video above 4K (for example 5K or 8K) | Upload rejected: resolution too high |
| C5 | Video under 15 fps | Upload rejected: frame rate too low |
| C6 | MP3, FLAC, M4A, AAC songs | All accepted |
| C7 | Variable-frame-rate phone video | Accepted. The result plays smoothly at 25 fps |

## D. Invalid input
| # | Case | Expected |
|---|------|----------|
| D1 | A `.txt` or `.avi` file as the video | "Unsupported video file type" |
| D2 | A renamed file (for example `.exe` → `.mp4`) | "The file content is not a valid video file" |
| D3 | A damaged MP4 (truncated) | "The file could not be read" |
| D4 | An audio file chosen as the video | Rejected |
| D5 | Over 500 MB | "larger than … MB", rejected before the upload finishes |

## E. Control and errors
| # | Case | Expected |
|---|------|----------|
| E1 | Cancel while "Generating" | Status becomes Cancelled within a few seconds |
| E2 | Cancel while "Waiting for GPU worker" | Cancelled immediately |
| E3 | Choose **MuseTalk** in Stage 3 | The job waits in "Waiting for GPU worker", with a note that the Colab worker comes in Stage 4. You can cancel it |
| E4 | Stop the GPU worker (Ctrl+C) during generation, then restart `make dev` | After about 2 minutes the job is re-queued and finishes (up to 3 attempts) |
| E5 | Stop the backend while the page is open | The page shows "Cannot reach the server" |
| E6 | Wrong token at sign-in | "That token is not valid" |
| E7 | Reload the browser on a job page | The same job page opens |

## F. Privacy
| # | Check | Expected |
|---|-------|----------|
| F1 | Copy a video link from the page and change one character of its `token` | 403 |
| F2 | Look through the backend logs after a run | No tokens, no `?token=`, no user filenames |
| F3 | After a job completes, check `var/storage/jobs/<id>/` | Only `face_thumbnail` and `output_video` remain |
