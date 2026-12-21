import { useRef, useState } from "react";

import { ApiError, type ApiClient } from "../../api/client";
import { FileDrop } from "../../components/FileDrop";
import { ProgressBar } from "../../components/ProgressBar";
import { navigate } from "../../hooks/useHashRoute";

type Phase =
  | { kind: "idle" }
  | { kind: "uploading"; what: string; progress: number }
  | { kind: "error"; message: string };

const VIDEO_ACCEPT = ".mp4,.mov,.m4v,video/mp4,video/quicktime";
const AUDIO_ACCEPT = ".wav,.mp3,.flac,.m4a,.aac,audio/*";

/** Step 1: choose a video and a song, confirm rights, upload, and start face detection. */
export function NewVideoPage({ client }: { client: ApiClient }) {
  const [video, setVideo] = useState<File | null>(null);
  const [song, setSong] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [phase, setPhase] = useState<Phase>({ kind: "idle" });
  const abortRef = useRef<AbortController | null>(null);

  const busy = phase.kind === "uploading";
  const ready = Boolean(video && song && consent) && !busy;

  async function submit() {
    if (!video || !song) return;
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      setPhase({ kind: "uploading", what: "Uploading video", progress: 0 });
      const uploadedVideo = await client.uploadFile(
        "video",
        video,
        (p) => setPhase({ kind: "uploading", what: "Uploading video", progress: p }),
        controller.signal,
      );
      setPhase({ kind: "uploading", what: "Uploading song", progress: 0 });
      const uploadedSong = await client.uploadFile(
        "audio",
        song,
        (p) => setPhase({ kind: "uploading", what: "Uploading song", progress: p }),
        controller.signal,
      );
      const job = await client.createJob(uploadedVideo.id, uploadedSong.id);
      navigate({ page: "job", jobId: job.id });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        setPhase({ kind: "idle" });
        return;
      }
      setPhase({
        kind: "error",
        message: error instanceof ApiError ? error.message : "Upload failed. Please try again.",
      });
    } finally {
      abortRef.current = null;
    }
  }

  return (
    <section className="card stack" aria-labelledby="new-title">
      <div>
        <h2 id="new-title">Create a lip-sync video</h2>
        <p className="muted">
          Choose a video with the singer's face visible, and the song they should sing. Up to 3
          minutes and 500 MB of video (up to 4K; results are 1080p) and 100 MB of audio.
        </p>
      </div>
      <div className="grid-2">
        <FileDrop
          label="1. Video"
          hint="MP4 or MOV, drag it here or click to choose"
          accept={VIDEO_ACCEPT}
          kind="video"
          file={video}
          onChange={setVideo}
          disabled={busy}
        />
        <FileDrop
          label="2. Song"
          hint="WAV, MP3, FLAC, M4A or AAC"
          accept={AUDIO_ACCEPT}
          kind="audio"
          file={song}
          onChange={setSong}
          disabled={busy}
        />
      </div>
      <label className="checkbox">
        <input
          type="checkbox"
          checked={consent}
          onChange={(e) => setConsent(e.target.checked)}
          disabled={busy}
        />
        <span>
          I have the rights to this video and song, and the people shown have agreed to have their
          likeness changed. The result will be labelled as AI-generated.
        </span>
      </label>
      {phase.kind === "uploading" && <ProgressBar value={phase.progress} label={phase.what} />}
      {phase.kind === "error" && (
        <p className="alert" role="alert">
          {phase.message}
        </p>
      )}
      <div className="actions">
        {busy ? (
          <button className="button" type="button" onClick={() => abortRef.current?.abort()}>
            Cancel upload
          </button>
        ) : (
          <button
            className="button button--primary"
            type="button"
            disabled={!ready}
            onClick={submit}
          >
            Upload and find faces
          </button>
        )}
      </div>
    </section>
  );
}
