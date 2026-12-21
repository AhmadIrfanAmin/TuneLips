from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import ConflictError


@pytest.fixture
def error_client(app: FastAPI) -> TestClient:
    @app.get("/test/boom")
    def boom() -> None:
        raise RuntimeError("secret internal detail /srv/storage/abc.mp4")

    @app.get("/test/conflict")
    def conflict() -> None:
        raise ConflictError("Job is already running.")

    @app.get("/test/typed")
    def typed(count: int) -> dict[str, int]:
        return {"count": count}

    return TestClient(app, raise_server_exceptions=False)


def test_unknown_route_is_problem_json(error_client: TestClient) -> None:
    response = error_client.get("/api/v1/nope")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["code"] == "not_found"
    assert body["type"] == "/problems/not_found"
    assert body["request_id"] == response.headers["X-Request-ID"]


def test_unhandled_error_hides_internals(error_client: TestClient) -> None:
    response = error_client.get("/test/boom")
    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert "secret" not in response.text
    assert "/srv/storage" not in response.text


def test_app_error_maps_to_status_and_detail(error_client: TestClient) -> None:
    response = error_client.get("/test/conflict")
    assert response.status_code == 409
    assert response.json()["detail"] == "Job is already running."


def test_validation_error_does_not_echo_input(error_client: TestClient) -> None:
    response = error_client.get("/test/typed", params={"count": "<script>x</script>"})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_error"
    assert body["errors"][0]["loc"] == ["query", "count"]
    assert "<script>" not in response.text


def test_method_not_allowed(error_client: TestClient) -> None:
    response = error_client.post("/api/v1/health")
    assert response.status_code == 405
    assert response.json()["code"] == "method_not_allowed"
