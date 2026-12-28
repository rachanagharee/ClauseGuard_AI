"""Entry point for the ClauseGuard AI API."""

from fastapi import FastAPI

from backend.api_routes import router


# Create the FastAPI application and provide its descriptive API metadata.
app = FastAPI(
    title="ClauseGuard AI",
    description="AI-powered contract risk detection and review system",
    version="1.0.0",
)

# Add the contract risk analysis endpoints to the application.
app.include_router(router)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Report that the API process is healthy."""
    return {"status": "healthy", "application": "ClauseGuard AI"}
