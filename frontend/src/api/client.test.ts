import { describe, expect, it, vi } from "vitest";

import { loadConfig } from "../config";
import { ApiError, createApiClient } from "./client";

function jsonResponse(body: unknown, status = 200, contentType = "application/json"): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": contentType } });
}

describe("createApiClient", () => {
  it("calls the configured base URL without a double slash", async () => {
    const fetchFn = vi.fn(async () => jsonResponse({ status: "ok", version: "0.1.0" }));
    const client = createApiClient({ baseUrl: "http://api.test/", fetchFn });
    await client.getHealth();
    expect(fetchFn).toHaveBeenCalledWith("http://api.test/api/v1/health", expect.anything());
  });

  it("sends the bearer token when one is available", async () => {
    const fetchFn = vi.fn<typeof fetch>(async () => jsonResponse({ items: [] }));
    const client = createApiClient({ baseUrl: "http://api.test", fetchFn, getToken: () => "t0k" });
    await client.listModels();
    const headers = new Headers(fetchFn.mock.calls[0]?.[1]?.headers);
    expect(headers.get("Authorization")).toBe("Bearer t0k");
  });

  it("turns problem+json errors into ApiError", async () => {
    const fetchFn = vi.fn(async () =>
      jsonResponse(
        {
          type: "/problems/unauthorized",
          title: "Authentication required",
          status: 401,
          code: "unauthorized",
          detail: "Missing bearer token.",
          request_id: "req-123",
        },
        401,
        "application/problem+json",
      ),
    );
    const client = createApiClient({ baseUrl: "http://api.test", fetchFn });
    await expect(client.listModels()).rejects.toMatchObject({
      status: 401,
      code: "unauthorized",
      message: "Missing bearer token.",
      requestId: "req-123",
    });
  });

  it("handles non-JSON error bodies", async () => {
    const fetchFn = vi.fn(async () => new Response("<html>bad gateway</html>", { status: 502 }));
    const client = createApiClient({ baseUrl: "http://api.test", fetchFn });
    await expect(client.getHealth()).rejects.toMatchObject({ status: 502, code: "http_error" });
  });

  it("reports network failures clearly", async () => {
    const fetchFn = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    const client = createApiClient({ baseUrl: "http://api.test", fetchFn });
    const error = await client.getHealth().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("network_error");
  });

  it("returns the readiness body even when the backend says 503", async () => {
    const body = { status: "unavailable", checks: { database: "fail" } };
    const fetchFn = vi.fn(async () => jsonResponse(body, 503));
    const client = createApiClient({ baseUrl: "http://api.test", fetchFn });
    await expect(client.getReadiness()).resolves.toEqual(body);
  });
});

describe("loadConfig", () => {
  it("requires VITE_API_BASE_URL", () => {
    expect(() => loadConfig({})).toThrow(/VITE_API_BASE_URL/);
  });

  it("strips trailing slashes", () => {
    expect(loadConfig({ VITE_API_BASE_URL: " http://x.test/ " })).toEqual({
      apiBaseUrl: "http://x.test",
    });
  });
});
