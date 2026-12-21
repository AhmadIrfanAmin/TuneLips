import type {
  HealthResponse,
  Job,
  JobListResponse,
  MediaKind,
  MediaSummary,
  ModelListResponse,
  ProblemDetail,
  ReadinessResponse,
} from "./types";

/** An API failure with a user-readable message and the backend's error code. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | undefined;

  constructor(status: number, code: string, message: string, requestId?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

export interface ApiClientOptions {
  baseUrl: string;
  /** Returns the current access token, or null when signed out. */
  getToken?: () => string | null;
  fetchFn?: typeof fetch;
  /** XMLHttpRequest constructor, used for uploads (fetch cannot report upload progress). */
  xhrFactory?: () => XMLHttpRequest;
}

function isProblem(value: unknown): value is ProblemDetail {
  return typeof value === "object" && value !== null && "code" in value && "title" in value;
}

function problemToError(status: number, body: unknown): ApiError {
  if (isProblem(body)) {
    return new ApiError(status, body.code, body.detail ?? body.title, body.request_id);
  }
  return new ApiError(status, "http_error", `Request failed (${status}).`);
}

async function toApiError(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // Not JSON: fall through to the generic message.
  }
  return problemToError(response.status, body);
}

const NETWORK_ERROR = "Cannot reach the server. Check that the backend is running.";

export function createApiClient(options: ApiClientOptions) {
  const baseUrl = options.baseUrl.replace(/\/+$/, "");
  const fetchFn = options.fetchFn ?? globalThis.fetch.bind(globalThis);

  async function send(path: string, init: RequestInit = {}): Promise<Response> {
    const headers = new Headers(init.headers);
    headers.set("Accept", "application/json, application/problem+json");
    if (init.body && typeof init.body === "string") headers.set("Content-Type", "application/json");
    const token = options.getToken?.();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    try {
      return await fetchFn(`${baseUrl}${path}`, { ...init, headers });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") throw error;
      throw new ApiError(0, "network_error", NETWORK_ERROR);
    }
  }

  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await send(path, init);
    if (!response.ok) throw await toApiError(response);
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  const post = <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: "POST",
      body: body === undefined ? undefined : JSON.stringify(body),
    });

  /** Upload with progress reporting (0..1). */
  function uploadFile(
    kind: MediaKind,
    file: File,
    onProgress?: (fraction: number) => void,
    signal?: AbortSignal,
  ): Promise<MediaSummary> {
    return new Promise((resolve, reject) => {
      const xhr = options.xhrFactory?.() ?? new XMLHttpRequest();
      xhr.open("POST", `${baseUrl}/api/v1/uploads`);
      const token = options.getToken?.();
      if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable) onProgress?.(event.loaded / event.total);
      };
      xhr.onload = () => {
        let body: unknown = null;
        try {
          body = JSON.parse(xhr.responseText);
        } catch {
          // ignore
        }
        if (xhr.status === 201) resolve(body as MediaSummary);
        else reject(problemToError(xhr.status, body));
      };
      xhr.onerror = () => reject(new ApiError(0, "network_error", NETWORK_ERROR));
      xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
      signal?.addEventListener("abort", () => xhr.abort());
      const form = new FormData();
      form.append("kind", kind);
      form.append("file", file);
      xhr.send(form);
    });
  }

  return {
    getHealth: (signal?: AbortSignal) => request<HealthResponse>("/api/v1/health", { signal }),

    /** Readiness returns 503 with a normal body when a dependency is down. */
    async getReadiness(signal?: AbortSignal): Promise<ReadinessResponse> {
      const response = await send("/api/v1/health/ready", { signal });
      if (response.ok || response.status === 503) {
        return (await response.json()) as ReadinessResponse;
      }
      throw await toApiError(response);
    },

    listModels: (signal?: AbortSignal) => request<ModelListResponse>("/api/v1/models", { signal }),

    uploadFile,

    createJob: (videoId: string, audioId: string) =>
      post<Job>("/api/v1/jobs", { video_id: videoId, audio_id: audioId }),
    getJob: (id: string, signal?: AbortSignal) => request<Job>(`/api/v1/jobs/${id}`, { signal }),
    listJobs: (signal?: AbortSignal) =>
      request<JobListResponse>("/api/v1/jobs?limit=50", { signal }),
    startJob: (id: string, trackId: string, modelName: string) =>
      post<Job>(`/api/v1/jobs/${id}/start`, { track_id: trackId, model_name: modelName }),
    cancelJob: (id: string) => post<Job>(`/api/v1/jobs/${id}/cancel`),
    retryJob: (id: string) => post<Job>(`/api/v1/jobs/${id}/retry`),
    deleteJob: (id: string) => request<void>(`/api/v1/jobs/${id}`, { method: "DELETE" }),
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;
