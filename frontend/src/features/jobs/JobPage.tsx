import { useCallback, useEffect, useState } from "react";

import { ApiError, type ApiClient } from "../../api/client";
import { FINAL_STATUSES, type Job, type ModelInfo } from "../../api/types";
import { ProgressBar } from "../../components/ProgressBar";
import { StatusBadge } from "../../components/StatusBadge";
import { navigate } from "../../hooks/useHashRoute";
import { QUALITY_FLAG_LABEL, STATUS_LABEL, formatSeconds, statusTone } from "./status";

const POLL_MS = 2000;
// CPU steps report progress every second. No update for this long means no worker is running.
const STALE_MS = 30_000;
const CPU_STATUSES = new Set(["validating", "preprocessing", "reconstructing"]);

/** Polls a job every 2 s until it reaches a final state. */
function useJob(client: ApiClient, jobId: string) {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stalled, setStalled] = useState(false);

  const refresh = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const next = await client.getJob(jobId, signal);
        setJob(next);
        setStalled(
          CPU_STATUSES.has(next.status) && Date.now() - Date.parse(next.updated_at) > STALE_MS,
        );
        setError(null);
        return next;
      } catch (e) {
        if (e instanceof DOMException && e.name === "AbortError") return null;
        setError(e instanceof ApiError ? e.message : "Could not load the job.");
        return null;
      }
    },
    [client, jobId],
  );

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    const tick = async () => {
      const next = await refresh(controller.signal);
      if (!controller.signal.aborted && (!next || !FINAL_STATUSES.has(next.status))) {
        timer = window.setTimeout(tick, POLL_MS);
      }
    };
    void tick();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [refresh]);

  return { job, setJob, error, stalled, refresh };
}

export function JobPage({ client, jobId }: { client: ApiClient; jobId: string }) {
  const { job, setJob, error, stalled, refresh } = useJob(client, jobId);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [trackId, setTrackId] = useState<string | null>(null);
  const [modelName, setModelName] = useState<string>("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    client
      .listModels()
      .then((r) => {
        setModels(r.items);
        setModelName(
          (current) => current || (r.items.find((m) => m.is_default) ?? r.items[0])?.name || "",
        );
      })
      .catch(() => setModels([]));
  }, [client]);

  const selectedTrack = trackId ?? job?.selected_track_id ?? null;

  async function act(action: () => Promise<Job | void>) {
    setBusy(true);
    setActionError(null);
    try {
      const result = await action();
      if (result) setJob(result);
      else await refresh();
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!window.confirm("Delete this job and all its files? This cannot be undone.")) return;
    setBusy(true);
    try {
      await client.deleteJob(jobId);
      navigate({ page: "history" });
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : "Could not delete the job.");
      setBusy(false);
    }
  }

  if (!job) {
    return (
      <section className="card">
        {error ? (
          <p className="alert" role="alert">
            {error}
          </p>
        ) : (
          <p className="muted">Loading…</p>
        )}
      </section>
    );
  }

  const running = !FINAL_STATUSES.has(job.status) && job.status !== "awaiting_face_selection";
  const model = models.find((m) => m.name === job.model_name);

  return (
    <section className="card stack" aria-labelledby="job-title">
      <header className="row">
        <div>
          <h2 id="job-title">{job.video?.original_filename ?? "Lip-sync job"}</h2>
          <p className="muted">
            Song: {job.audio?.original_filename ?? "—"}
            {job.plan && ` · ${formatSeconds(job.plan.duration_seconds)}`}
            {model && ` · ${model.display_name}`}
          </p>
        </div>
        <StatusBadge tone={statusTone(job.status)} label={STATUS_LABEL[job.status]} />
      </header>

      {error && <p className="alert">{error}</p>}
      {job.plan?.warnings.map((w) => (
        <p key={w} className="notice">
          {w}
        </p>
      ))}

      {job.status === "awaiting_face_selection" && (
        <div className="stack">
          <h3>Who should sing?</h3>
          <div className="faces" role="radiogroup" aria-label="Detected faces">
            {job.faces.map((face) => (
              <button
                key={face.id}
                type="button"
                role="radio"
                aria-checked={selectedTrack === face.id}
                className={`face ${selectedTrack === face.id ? "face--selected" : ""}`}
                onClick={() => setTrackId(face.id)}
              >
                {face.thumbnail_url ? (
                  <img src={face.thumbnail_url} alt={`Face ${face.track_index + 1}`} />
                ) : (
                  <span className="face__placeholder">Face {face.track_index + 1}</span>
                )}
                <span className="face__meta">
                  Face {face.track_index + 1} · visible {formatSeconds(face.visible_seconds)}
                </span>
                {face.quality_flags.map((flag) => (
                  <span key={flag} className="face__flag">
                    {QUALITY_FLAG_LABEL[flag] ?? flag}
                  </span>
                ))}
              </button>
            ))}
          </div>
          <label className="field">
            <span>Model</span>
            <select value={modelName} onChange={(e) => setModelName(e.target.value)}>
              {models.map((m) => (
                <option key={m.name} value={m.name}>
                  {m.display_name}
                </option>
              ))}
            </select>
            <span className="muted">{models.find((m) => m.name === modelName)?.description}</span>
          </label>
          <div className="actions">
            <button
              className="button button--primary"
              type="button"
              disabled={!selectedTrack || !modelName || busy}
              onClick={() =>
                selectedTrack && act(() => client.startJob(job.id, selectedTrack, modelName))
              }
            >
              Generate
            </button>
          </div>
        </div>
      )}

      {running && (
        <div className="stack">
          <ProgressBar value={job.progress} label={STATUS_LABEL[job.status]} />
          {stalled && (
            <p className="notice" role="status">
              Nothing has happened for a while. The background worker may not be running: start the
              app with <code>make dev</code> (it runs the API, workers and website together). The
              job continues automatically once the worker starts.
            </p>
          )}
          {job.status === "queued" && (
            <p className="muted">
              Waiting for a GPU worker that runs {model?.display_name ?? job.model_name}.
              {job.model_name === "musetalk" &&
                " The MuseTalk worker on Colab arrives in Stage 4. Until then, use the Mock model to test."}
            </p>
          )}
          {job.cancel_requested && <p className="muted">Stopping…</p>}
          <div className="actions">
            <button
              className="button"
              type="button"
              disabled={busy || job.cancel_requested}
              onClick={() => act(() => client.cancelJob(job.id))}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {job.status === "completed" && job.output && (
        <div className="stack">
          <video className="result" src={job.output.url} controls playsInline />
          <p className="muted">
            This video was generated with AI. Label it as such when you share it.
            {job.model_name === "mock" && " (Mock model: the mouth is not changed.)"}
          </p>
          <div className="actions">
            <a className="button button--primary" href={job.output.download_url}>
              Download MP4
            </a>
            <button className="button" type="button" onClick={() => navigate({ page: "new" })}>
              Make another
            </button>
          </div>
        </div>
      )}

      {job.status === "failed" && job.error && (
        <div className="stack">
          <p className="alert" role="alert">
            {job.error.message}
          </p>
          {job.error.retryable && (
            <div className="actions">
              <button
                className="button button--primary"
                type="button"
                disabled={busy}
                onClick={() => act(() => client.retryJob(job.id))}
              >
                Try again
              </button>
            </div>
          )}
        </div>
      )}

      {actionError && (
        <p className="alert" role="alert">
          {actionError}
        </p>
      )}

      <footer className="row row--end">
        <button className="button button--danger" type="button" disabled={busy} onClick={remove}>
          Delete job and files
        </button>
      </footer>
    </section>
  );
}
