
from fastapi import FastAPI

from app.api import api_router
from app.core.config import settings

app = FastAPI(
    title=settings.app_name,
    description="Backend API for an intelligent customer support platform.",
    version=settings.api_version,
)
app.include_router(api_router)


@app.get("/")
async def root():
    return {
        "message": "AI Customer Support & Resolution Agent API",
        "status": "running",
    }


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "application": "AI Customer Support Agent",
    }
