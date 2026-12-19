from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import BACKEND_ENV_FILE, Settings


def test_settings_read_config_values_from_environment(monkeypatch) -> None:
    monkeypatch.setenv("APP_NAME", "Test Support API")
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("API_VERSION", "2.0.0")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("GEMINI_API_KEY", "test-api-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-gemini-model")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-jwt-signing-secret-not-for-production")
    monkeypatch.setenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "45")

    settings = Settings(_env_file=None)

    assert settings.app_name == "Test Support API"
    assert settings.environment == "test"
    assert settings.api_version == "2.0.0"
    assert settings.database_url.get_secret_value() == "sqlite+pysqlite:///:memory:"
    assert settings.gemini_api_key.get_secret_value() == "test-api-key"
    assert settings.gemini_model == "test-gemini-model"
    assert (
        settings.jwt_secret_key.get_secret_value()
        == "test-jwt-signing-secret-not-for-production"
    )
    assert settings.jwt_access_token_expire_minutes == 45
    assert "test-jwt-signing-secret" not in repr(settings)


def test_settings_read_n8n_integration_secret_without_exposing_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "test-n8n-integration-secret-at-least-32-bytes"
    monkeypatch.setenv("N8N_INTEGRATION_SECRET", secret)

    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
        gemini_api_key="test-api-key",
        gemini_model="test-gemini-model",
    )

    assert settings.n8n_integration_secret == SecretStr(secret)
    assert secret not in repr(settings)


def test_settings_use_backend_env_file_without_exposing_database_url() -> None:
    assert BACKEND_ENV_FILE == Path(__file__).resolve().parents[1] / ".env"
    settings = Settings(
        _env_file=None,
        database_url="postgresql://test:test@localhost/support",
        gemini_api_key="test-api-key",
        gemini_model="test-gemini-model",
    )

    assert "test:test" not in repr(settings)
    assert "test-api-key" not in repr(settings)


def test_settings_provide_validated_rag_defaults() -> None:
    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
        gemini_api_key="test-api-key",
        gemini_model="test-gemini-model",
    )

    assert settings.qdrant_url is None
    assert settings.qdrant_api_key is None
    assert settings.qdrant_collection_name == "support_knowledge_base"
    assert settings.gemini_embedding_model == "gemini-embedding-001"
    assert settings.gemini_embedding_dimensions == 768
    assert settings.rag_chunk_size == 700
    assert settings.rag_chunk_overlap == 100
    assert settings.rag_retrieval_top_k == 5
    assert settings.rag_answer_temperature == 0.2
    assert settings.rag_answer_max_output_tokens == 2048
    assert settings.rag_max_upload_size_bytes == 10 * 1024 * 1024
    assert settings.rag_ingestion_timeout_seconds == 300.0


def test_settings_read_qdrant_values_and_redact_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QDRANT_URL", "https://qdrant.example.test")
    monkeypatch.setenv("QDRANT_API_KEY", "qdrant-test-secret")

    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
        gemini_api_key="test-api-key",
        gemini_model="test-gemini-model",
    )

    assert str(settings.qdrant_url) == "https://qdrant.example.test/"
    assert settings.qdrant_api_key == SecretStr("qdrant-test-secret")
    assert "qdrant-test-secret" not in repr(settings)


def test_settings_read_upload_limit_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RAG_MAX_UPLOAD_SIZE_BYTES", "2048")
    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
        gemini_api_key="test-api-key",
        gemini_model="test-gemini-model",
    )

    assert settings.rag_max_upload_size_bytes == 2048


def test_settings_read_ingestion_timeout_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RAG_INGESTION_TIMEOUT_SECONDS", "45")
    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
        gemini_api_key="test-api-key",
        gemini_model="test-gemini-model",
    )

    assert settings.rag_ingestion_timeout_seconds == 45.0


def test_settings_read_answer_generation_parameters_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RAG_ANSWER_TEMPERATURE", "0.35")
    monkeypatch.setenv("RAG_ANSWER_MAX_OUTPUT_TOKENS", "768")
    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
        gemini_api_key="test-api-key",
        gemini_model="test-gemini-model",
    )

    assert settings.rag_answer_temperature == 0.35
    assert settings.rag_answer_max_output_tokens == 768


@pytest.mark.parametrize(
    "values",
    [
        {"qdrant_url": "file://local"},
        {"qdrant_api_key": "  "},
        {"gemini_embedding_dimensions": 0},
        {"rag_chunk_size": 100, "rag_chunk_overlap": 100},
        {"rag_retrieval_top_k": 0},
        {"rag_answer_temperature": -0.1},
        {"rag_answer_temperature": 1.1},
        {"rag_answer_max_output_tokens": 0},
        {"rag_answer_max_output_tokens": 4097},
        {"rag_max_upload_size_bytes": 0},
        {"rag_ingestion_timeout_seconds": 0},
        {"rag_ingestion_timeout_seconds": float("inf")},
    ],
)
def test_settings_reject_invalid_rag_configuration(
    values: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url="sqlite+pysqlite:///:memory:",
            gemini_api_key="test-api-key",
            gemini_model="test-gemini-model",
            **values,
        )
