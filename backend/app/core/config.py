from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Memora"
    environment: str = "development"
    debug: bool = True

    database_url: str = "sqlite:///./data/memora.db"
    default_user_id: int = 1
    
    scheduler_enabled: bool = False
    notification_delivery_interval_seconds: int = 60

    chroma_persist_dir: str = "./chroma"
    upload_dir: str = "./uploads"

    llm_provider: str = "openrouter"
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "google/gemma-4"
    llm_api_key: str | None = None

    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    backend_cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    @field_validator("backend_cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
