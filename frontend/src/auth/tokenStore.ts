/** The API token for this browser tab only (sessionStorage), never stored in code. */
const STORAGE_KEY = "lipsync.token";

export function readToken(): string | null {
  return sessionStorage.getItem(STORAGE_KEY);
}

export function saveToken(token: string): void {
  sessionStorage.setItem(STORAGE_KEY, token);
}

export function clearToken(): void {
  sessionStorage.removeItem(STORAGE_KEY);
}
