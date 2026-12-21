import { useMemo } from "react";

import { createApiClient, type ApiClient } from "./api/client";
import { TokenGate } from "./auth/TokenGate";
import type { AppConfig } from "./config";
import { HistoryPage } from "./features/jobs/HistoryPage";
import { JobPage } from "./features/jobs/JobPage";
import { BackendStatus } from "./features/system/BackendStatus";
import { NewVideoPage } from "./features/upload/NewVideoPage";
import { routeHref, useHashRoute, type Route } from "./hooks/useHashRoute";

function Shell({ client, onSignOut }: { client: ApiClient; onSignOut: () => void }) {
  const route = useHashRoute();
  const link = (target: Route, label: string) => (
    <a
      href={routeHref(target)}
      className={`nav__link ${route.page === target.page ? "nav__link--active" : ""}`}
      aria-current={route.page === target.page ? "page" : undefined}
    >
      {label}
    </a>
  );

  return (
    <>
      <header className="app-header">
        <h1>Singing Lip-Sync</h1>
        <nav className="nav" aria-label="Main">
          {link({ page: "new" }, "New video")}
          {link({ page: "history" }, "History")}
          {link({ page: "system" }, "System")}
          <button type="button" className="button button--ghost" onClick={onSignOut}>
            Sign out
          </button>
        </nav>
      </header>
      <main className="app-main app-main--single">
        {route.page === "new" && <NewVideoPage client={client} />}
        {route.page === "job" && <JobPage key={route.jobId} client={client} jobId={route.jobId} />}
        {route.page === "history" && <HistoryPage client={client} />}
        {route.page === "system" && <BackendStatus client={client} />}
      </main>
    </>
  );
}

function AuthenticatedApp({
  config,
  token,
  onSignOut,
}: {
  config: AppConfig;
  token: string;
  onSignOut: () => void;
}) {
  const client = useMemo(
    () => createApiClient({ baseUrl: config.apiBaseUrl, getToken: () => token }),
    [config, token],
  );
  return <Shell client={client} onSignOut={onSignOut} />;
}

export function App({ config }: { config: AppConfig }) {
  return (
    <TokenGate apiBaseUrl={config.apiBaseUrl}>
      {(token, signOut) => <AuthenticatedApp config={config} token={token} onSignOut={signOut} />}
    </TokenGate>
  );
}
