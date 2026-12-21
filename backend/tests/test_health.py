import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_endpoint(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["app"] == "NEXUS AI"


@pytest.mark.asyncio
async def test_health_ready_endpoint(client: AsyncClient) -> None:
    response = await client.get("/health/ready")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert data["database"] == "connected"
    assert data["privacy_mode"] == "local_only"


@pytest.mark.asyncio
async def test_system_status_requires_auth_and_hides_secrets(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/system/status")).status_code == 401
    await client.post(
        "/api/v1/auth/register",
        json={"email": "sys@example.com", "username": "sys_u", "password": "StrongPassword123!"},
    )
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "sys@example.com", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    res = await client.get("/api/v1/system/status", headers={"Authorization": f"Bearer {tok}"})
    assert res.status_code == 200
    body = res.json()
    assert body["privacy_mode"] == "local_only"
    assert body["answer_mode"] == "extractive"
    assert body["answer_engine"] == "extractive_engine"
    assert body["retrieval_fusion"] == "rrf"
    assert "llm_provider" not in body
    assert "llm_model" not in body
    assert "secret_key" not in body
    assert "embedding_api_key" not in body
    assert "qdrant_api_key" not in body
