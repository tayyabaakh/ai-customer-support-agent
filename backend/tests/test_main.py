from fastapi.testclient import TestClient

from app.api.v1 import router
from app.core.config import settings
from app.main import app

client = TestClient(app)


def test_existing_root_and_health_endpoints() -> None:
    root_response = client.get("/")
    health_response = client.get("/health")

    assert root_response.status_code == 200
    assert root_response.json() == {
        "message": "AI Customer Support & Resolution Agent API",
        "status": "running",
    }
    assert health_response.status_code == 200
    assert health_response.json() == {
        "status": "healthy",
        "application": "AI Customer Support Agent",
    }


def test_swagger_docs_and_openapi_metadata_remain_available() -> None:
    docs_response = client.get("/docs")
    openapi_response = client.get("/openapi.json")

    assert docs_response.status_code == 200
    assert "swagger-ui" in docs_response.text
    assert openapi_response.status_code == 200
    assert openapi_response.json()["info"]["title"] == settings.app_name
    assert openapi_response.json()["info"]["version"] == settings.api_version


def test_v1_router_has_central_version_prefix() -> None:
    assert router.prefix == "/api/v1"
