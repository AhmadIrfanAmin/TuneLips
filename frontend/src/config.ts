/** Runtime configuration, read from Vite environment variables. Nothing is hard-coded. */
export interface AppConfig {
  apiBaseUrl: string;
}

export class ConfigError extends Error {}

export function loadConfig(env: { VITE_API_BASE_URL?: string } = import.meta.env): AppConfig {
  const apiBaseUrl = env.VITE_API_BASE_URL?.trim();
  if (!apiBaseUrl) {
    throw new ConfigError(
      "VITE_API_BASE_URL is not set. Copy frontend/.env.example to frontend/.env.local.",
    );
  }
  return { apiBaseUrl: apiBaseUrl.replace(/\/+$/, "") };
}
