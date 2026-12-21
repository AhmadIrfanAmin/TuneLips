import { useEffect, useState } from "react";

import { ApiError, type ApiClient } from "../../api/client";
import type { JobListItem } from "../../api/types";
import { StatusBadge } from "../../components/StatusBadge";
import { routeHref } from "../../hooks/useHashRoute";
import { STATUS_LABEL, statusTone } from "./status";

type State =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; items: JobListItem[] };

export function HistoryPage({ client }: { client: ApiClient }) {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    client
      .listJobs(controller.signal)
      .then((r) => setState({ kind: "ready", items: r.items }))
      .catch((e: unknown) => {
        if (controller.signal.aborted) return;
        setState({ kind: "error", message: e instanceof ApiError ? e.message : "Could not load." });
      });
    return () => controller.abort();
  }, [client]);

  return (
    <section className="card stack" aria-labelledby="history-title">
      <h2 id="history-title">History</h2>
      {state.kind === "loading" && <p className="muted">Loading…</p>}
      {state.kind === "error" && (
        <p className="alert" role="alert">
          {state.message}
        </p>
      )}
      {state.kind === "ready" && state.items.length === 0 && (
        <p className="muted">
          No jobs yet. <a href={routeHref({ page: "new" })}>Create your first video.</a>
        </p>
      )}
      {state.kind === "ready" && state.items.length > 0 && (
        <ul className="history">
          {state.items.map((job) => (
            <li key={job.id}>
              <a className="history__item" href={routeHref({ page: "job", jobId: job.id })}>
                {job.thumbnail_url ? (
                  <img src={job.thumbnail_url} alt="" />
                ) : (
                  <span className="history__thumb" aria-hidden />
                )}
                <span className="history__text">
                  <strong>{job.video_filename ?? "Video"}</strong>
                  <span className="muted">
                    {job.audio_filename ?? "Song"} · {new Date(job.created_at).toLocaleString()}
                  </span>
                </span>
                <StatusBadge tone={statusTone(job.status)} label={STATUS_LABEL[job.status]} />
              </a>
            </li>
          ))}
        </ul>
      )}
      <p className="muted">
        Files are deleted automatically: uploads after 24 hours, results after 7 days.
      </p>
    </section>
  );
}
