import { useState, type FormEvent, type ReactNode } from "react";

import { ApiError, createApiClient } from "../api/client";
import { clearToken, readToken, saveToken } from "./tokenStore";

interface TokenGateProps {
  apiBaseUrl: string;
  children: (token: string, signOut: () => void) => ReactNode;
}

/**
 * Asks for the API access token (single-user MVP) and checks it with the backend.
 * The token is kept for this browser tab only (sessionStorage), never in the code.
 */
export function TokenGate({ apiBaseUrl, children }: TokenGateProps) {
  const [token, setToken] = useState<string | null>(readToken);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const candidate = draft.trim();
    if (!candidate) return;
    setChecking(true);
    setError(null);
    try {
      await createApiClient({ baseUrl: apiBaseUrl, getToken: () => candidate }).listModels();
      saveToken(candidate);
      setToken(candidate);
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 401
          ? "That token is not valid. Copy LIPSYNC_API_TOKEN from your .env file."
          : e instanceof Error
            ? e.message
            : "Could not sign in.",
      );
    } finally {
      setChecking(false);
    }
  }

  if (token) {
    return (
      <>
        {children(token, () => {
          clearToken();
          setToken(null);
          setDraft("");
        })}
      </>
    );
  }

  return (
    <main className="auth">
      <form className="card auth__card" onSubmit={submit}>
        <h1>Singing Lip-Sync</h1>
        <p className="muted">
          Enter your access token. It is the <code>LIPSYNC_API_TOKEN</code> value in the project's{" "}
          <code>.env</code> file.
        </p>
        <label className="field">
          <span>Access token</span>
          <input
            type="password"
            autoComplete="off"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            autoFocus
          />
        </label>
        {error && (
          <p className="alert" role="alert">
            {error}
          </p>
        )}
        <button className="button button--primary" type="submit" disabled={checking || !draft}>
          {checking ? "Checking…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
