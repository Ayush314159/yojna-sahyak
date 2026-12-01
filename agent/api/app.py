"""FastAPI application entrypoint for the Yojana Sahayak Python agent."""

from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from agent.api.settings import AgentSettings


class HealthResponse(BaseModel):
    """Typed health check response for the Python agent service."""

    status: Literal["ok"]
    service: Literal["agent"]
    version: str
    llm_mode: Literal["free_api", "local"]


def create_app(settings: AgentSettings | None = None) -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    resolved_settings = settings or AgentSettings()
    application = FastAPI(
        title="Yojana Sahayak Agent",
        version=resolved_settings.app_version,
    )

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        """Return service health and active LLM routing mode."""
        return HealthResponse(
            status="ok",
            service="agent",
            version=resolved_settings.app_version,
            llm_mode=resolved_settings.llm_mode,
        )

    return application


app = create_app()
