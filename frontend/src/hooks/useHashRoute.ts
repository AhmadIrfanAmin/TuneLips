import { useEffect, useState } from "react";

export type Route =
  { page: "new" } | { page: "job"; jobId: string } | { page: "history" } | { page: "system" };

export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#\/?/, "");
  const [first, second] = path.split("/");
  if (first === "jobs" && second) return { page: "job", jobId: second };
  if (first === "history") return { page: "history" };
  if (first === "system") return { page: "system" };
  return { page: "new" };
}

export function routeHref(route: Route): string {
  switch (route.page) {
    case "job":
      return `#/jobs/${route.jobId}`;
    case "history":
      return "#/history";
    case "system":
      return "#/system";
    default:
      return "#/";
  }
}

export function navigate(route: Route): void {
  window.location.hash = routeHref(route);
}

/** Minimal hash router: survives page reloads without a server-side router. */
export function useHashRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
