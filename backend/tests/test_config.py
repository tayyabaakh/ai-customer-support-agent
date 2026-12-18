from pathlib import Path

from app.core.config import BACKEND_ENV_FILE, Settings


def test_settings_read_config_values_from_environment(monkeypatch) -> None:
    monkeypatch.setenv("APP_NAME", "Test Support API")
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("API_VERSION", "2.0.0")
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")

    settings = Settings(_env_file=None)

    assert settings.app_name == "Test Support API"
    assert settings.environment == "test"
    assert settings.api_version == "2.0.0"
    assert settings.database_url.get_secret_value() == "sqlite+pysqlite:///:memory:"


def test_settings_use_backend_env_file_without_exposing_database_url() -> None:
    assert BACKEND_ENV_FILE == Path(__file__).resolve().parents[1] / ".env"
    settings = Settings(
        _env_file=None,
        database_url="postgresql://test:test@localhost/support",
    )

    assert "test:test" not in repr(settings)
