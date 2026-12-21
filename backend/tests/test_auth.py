from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer wrong-token"},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer "},
    ],
)
def test_models_require_valid_token(client: TestClient, headers: dict[str, str]) -> None:
    response = client.get("/api/v1/models", headers=headers)
    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["code"] == "unauthorized"


def test_models_lists_musetalk_as_default(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.get("/api/v1/models", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "name": "musetalk",
                "version": "1.5",
                "display_name": "MuseTalk 1.5",
                "description": "Single-step latent inpainting of the mouth region (256 px face).",
                "is_default": True,
            }
        ]
    }


def test_cors_allows_configured_origin_only(client: TestClient) -> None:
    allowed = client.options(
        "/api/v1/models",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    denied = client.options(
        "/api/v1/models",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in denied.headers
