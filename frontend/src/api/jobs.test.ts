import { describe, expect, it, vi } from "vitest";

import { parseRoute, routeHref } from "../hooks/useHashRoute";
import { ApiError, createApiClient } from "./client";

function json(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("job endpoints", () => {
  it("creates and starts jobs with JSON bodies and the token", async () => {
    const fetchFn = vi.fn<typeof fetch>(async () => json({ id: "j1", status: "validating" }, 201));
    const client = createApiClient({ baseUrl: "http://api.test", fetchFn, getToken: () => "t" });
    await client.createJob("v1", "a1");
    await client.startJob("j1", "f1", "mock");
    const [createUrl, createInit] = fetchFn.mock.calls[0]!;
    expect(createUrl).toBe("http://api.test/api/v1/jobs");
    expect(createInit?.method).toBe("POST");
    expect(JSON.parse(String(createInit?.body))).toEqual({ video_id: "v1", audio_id: "a1" });
    const headers = new Headers(createInit?.headers);
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(headers.get("Authorization")).toBe("Bearer t");
    expect(JSON.parse(String(fetchFn.mock.calls[1]![1]?.body))).toEqual({
      track_id: "f1",
      model_name: "mock",
    });
  });

  it("handles 204 No Content on delete", async () => {
    const fetchFn = vi.fn<typeof fetch>(async () => json(null, 204));
    const client = createApiClient({ baseUrl: "http://api.test", fetchFn });
    await expect(client.deleteJob("j1")).resolves.toBeUndefined();
    expect(fetchFn.mock.calls[0]![1]?.method).toBe("DELETE");
  });
});

class FakeXhr {
  static last: FakeXhr | null = null;
  status = 0;
  responseText = "";
  headers: Record<string, string> = {};
  method = "";
  url = "";
  sent: FormData | null = null;
  upload: { onprogress: ((e: ProgressEvent) => void) | null } = { onprogress: null };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;

  constructor() {
    FakeXhr.last = this;
  }
  open(method: string, url: string) {
    this.method = method;
    this.url = url;
  }
  setRequestHeader(name: string, value: string) {
    this.headers[name] = value;
  }
  send(body: FormData) {
    this.sent = body;
  }
  abort() {
    this.onabort?.();
  }
  respond(status: number, body: unknown) {
    this.status = status;
    this.responseText = JSON.stringify(body);
    this.onload?.();
  }
}

describe("uploadFile", () => {
  const file = new File(["data"], "clip.mp4", { type: "video/mp4" });
  const make = () =>
    createApiClient({
      baseUrl: "http://api.test",
      getToken: () => "tok",
      xhrFactory: () => new FakeXhr() as unknown as XMLHttpRequest,
    });

  it("sends multipart form data with progress and returns the summary", async () => {
    const progress: number[] = [];
    const promise = make().uploadFile("video", file, (p) => progress.push(p));
    const xhr = FakeXhr.last!;
    expect(xhr.method).toBe("POST");
    expect(xhr.url).toBe("http://api.test/api/v1/uploads");
    expect(xhr.headers.Authorization).toBe("Bearer tok");
    expect(xhr.sent?.get("kind")).toBe("video");
    xhr.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 } as ProgressEvent);
    xhr.respond(201, { id: "m1", kind: "video" });
    await expect(promise).resolves.toMatchObject({ id: "m1" });
    expect(progress).toEqual([0.5]);
  });

  it("turns validation problems into ApiError", async () => {
    const promise = make().uploadFile("video", file);
    FakeXhr.last!.respond(422, {
      type: "/problems/media_too_long",
      title: "Invalid media file",
      status: 422,
      code: "media_too_long",
      detail: "The file is 400 s long. The limit is 180 s.",
    });
    const error = await promise.catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("media_too_long");
    expect((error as ApiError).message).toContain("180 s");
  });

  it("can be cancelled", async () => {
    const controller = new AbortController();
    const promise = make().uploadFile("audio", file, undefined, controller.signal);
    controller.abort();
    await expect(promise).rejects.toMatchObject({ name: "AbortError" });
  });
});

describe("hash routes", () => {
  it.each([
    ["", { page: "new" }],
    ["#/", { page: "new" }],
    ["#/history", { page: "history" }],
    ["#/system", { page: "system" }],
    ["#/jobs/abc-123", { page: "job", jobId: "abc-123" }],
    ["#/unknown", { page: "new" }],
  ])("parses %s", (hash, route) => {
    expect(parseRoute(hash)).toEqual(route);
  });

  it("round-trips job routes", () => {
    expect(parseRoute(routeHref({ page: "job", jobId: "x" }))).toEqual({ page: "job", jobId: "x" });
  });
});
