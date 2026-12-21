import { useEffect, useState } from "react";

import { ApiError, type ApiClient } from "../../api/client";
import type { HealthResponse, ReadinessResponse } from "../../api/types";
import { StatusBadge } from "../../components/StatusBadge";

type State =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; health: HealthResponse; readiness: ReadinessResponse };

const CHECK_LABELS: Record<string, string> = {
  database: "Database",
  storage: "File storage",
  ffmpeg: "FFmpeg",
  ffprobe: "FFprobe",
};

/** Shows whether the backend and its dependencies are reachable. */
export function BackendStatus({ client }: { client: ApiClient }) {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([client.getHealth(controller.signal), client.getReadiness(controller.signal)])
      .then(([health, readiness]) => setState({ kind: "ready", health, readiness }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const message = error instanceof ApiError ? error.message : "Unexpected error.";
        setState({ kind: "error", message });
      });
    return () => controller.abort();
  }, [client]);

  return (
    <section className="card" aria-labelledby="backend-status-title">
      <h2 id="backend-status-title">System status</h2>
      {state.kind === "loading" && <p className="muted">Checking the backend…</p>}
      {state.kind === "error" && (
        <p className="alert" role="alert">
          {state.message}
        </p>
      )}
      {state.kind === "ready" && (
        <>
          <p className="muted">
            Backend v{state.health.version} ({state.health.environment})
          </p>
          <ul className="check-list">
            {Object.entries(state.readiness.checks).map(([name, result]) => (
              <li key={name}>
                <span>{CHECK_LABELS[name] ?? name}</span>
                <StatusBadge
                  tone={result === "ok" ? "ok" : "fail"}
                  label={result === "ok" ? "OK" : "Unavailable"}
                />
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
