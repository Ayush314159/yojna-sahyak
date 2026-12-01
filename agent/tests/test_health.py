"""Health endpoint tests for the Python agent FastAPI app."""

from fastapi.testclient import TestClient

from agent.api.app import create_app
from agent.api.settings import AgentSettings


def test_health_default_settings() -> None:
    """GET /health returns 200 OK and expected schema offline without API keys."""
    client = TestClient(create_app(AgentSettings()))
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "agent",
        "version": "0.1.0",
        "llm_mode": "free_api",
    }


def test_health_local_mode_setting() -> None:
    """GET /health reflects LLM_MODE=local when configured."""
    client = TestClient(create_app(AgentSettings(llm_mode="local")))
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["llm_mode"] == "local"
