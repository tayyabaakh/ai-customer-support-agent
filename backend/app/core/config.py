from pathlib import Path

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    app_name: str = "AI Customer Support & Resolution Agent"
    environment: str = "development"
    api_version: str = "1.0.0"
    database_url: SecretStr
    jwt_secret_key: SecretStr | None = None
    jwt_access_token_expire_minutes: int = Field(
        default=30,
        gt=0,
        le=1440,
    )
    n8n_integration_secret: SecretStr | None = None
    # Gemini AI configuration
    gemini_api_key: SecretStr
    gemini_model: str
    gemini_timeout_seconds: float = 90.0
    rag_answer_temperature: float = Field(
        default=0.2,
        ge=0,
        le=1,
        allow_inf_nan=False,
    )
    rag_answer_max_output_tokens: int = Field(default=2048, gt=0, le=4096)
    qdrant_url: AnyHttpUrl | None = None
    qdrant_api_key: SecretStr | None = None
    qdrant_collection_name: str = Field(
        default="support_knowledge_base",
        min_length=1,
        max_length=255,
        pattern=r"^[A-Za-z0-9_-]+$",
    )
    gemini_embedding_model: str = Field(
        default="gemini-embedding-001",
        min_length=1,
    )
    gemini_embedding_dimensions: int = Field(default=768, gt=0)
    rag_chunk_size: int = Field(default=700, gt=0)
    rag_chunk_overlap: int = Field(default=100, ge=0)
    rag_retrieval_top_k: int = Field(default=5, gt=0)
    rag_max_upload_size_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    rag_ingestion_timeout_seconds: float = Field(
        default=300.0,
        gt=0,
        allow_inf_nan=False,
    )

    @field_validator("qdrant_api_key")
    @classmethod
    def validate_qdrant_api_key(
        cls,
        value: SecretStr | None,
    ) -> SecretStr | None:
        if value is not None and not value.get_secret_value().strip():
            raise ValueError("qdrant_api_key must not be empty.")
        return value

    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_rag_chunk_settings(self) -> "Settings":
        if self.rag_chunk_overlap >= self.rag_chunk_size:
            raise ValueError("rag_chunk_overlap must be less than rag_chunk_size.")
        return self


settings = Settings()
