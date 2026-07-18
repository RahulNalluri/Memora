from functools import lru_cache
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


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
    database_pool_pre_ping: bool = True
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_max_overflow: int = Field(default=10, ge=0, le=100)
    default_user_id: int = 1
    default_timezone: str = "Asia/Kolkata"

    auth_required: bool = False
    jwt_secret_key: str = (
        "memora-development-secret-change-before-production"
    )
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "memora-api"
    jwt_audience: str = "memora-client"
    jwt_access_token_minutes: int = Field(
        default=30,
        ge=5,
        le=1440,
    )

    scheduler_enabled: bool = False
    notification_delivery_interval_seconds: int = Field(
        default=60,
        ge=1,
        le=3600,
    )
    habit_maintenance_interval_minutes: int = Field(
        default=60,
        ge=1,
        le=1440,
    )
    habit_maintenance_batch_size: int = Field(
        default=100,
        ge=1,
        le=1000,
    )
    habit_maintenance_max_batches: int = Field(
        default=100,
        ge=1,
        le=1000,
    )
    task_notification_interval_minutes: int = Field(
        default=60,
        ge=1,
        le=1440,
    )
    task_notification_batch_size: int = Field(
        default=100,
        ge=1,
        le=1000,
    )
    task_notification_max_batches: int = Field(
        default=100,
        ge=1,
        le=1000,
    )

    chroma_persist_dir: str = "./chroma"
    upload_dir: str = "./uploads"

    llm_provider: str = "openrouter"
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "google/gemma-4"
    llm_api_key: str | None = None
    llm_fallback_models: Annotated[list[str], NoDecode] = Field(
        default_factory=list
    )
    llm_public_only_models: Annotated[list[str], NoDecode] = Field(
        default_factory=list
    )
    llm_request_timeout_seconds: float = Field(
        default=60.0,
        ge=5.0,
        le=300.0,
    )
    llm_interactive_request_timeout_seconds: float = Field(
        default=15.0,
        ge=5.0,
        le=120.0,
    )
    llm_interactive_total_timeout_seconds: float = Field(
        default=30.0,
        ge=5.0,
        le=180.0,
    )
    llm_background_total_timeout_seconds: float = Field(
        default=240.0,
        ge=30.0,
        le=900.0,
    )
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_interactive_max_retries: int = Field(default=0, ge=0, le=1)
    llm_retry_base_delay_seconds: float = Field(
        default=1.0,
        ge=0.0,
        le=30.0,
    )
    llm_retry_max_delay_seconds: float = Field(
        default=8.0,
        ge=0.0,
        le=60.0,
    )

    gmail_oauth_client_id: str | None = None
    gmail_oauth_client_secret: str | None = None
    gmail_oauth_redirect_uri: str = (
        "http://127.0.0.1:8000/emails/accounts/gmail/callback"
    )
    gmail_oauth_scopes: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/userinfo.email",
        ]
    )
    gmail_oauth_token_url: str = "https://oauth2.googleapis.com/token"
    gmail_oauth_revoke_url: str = "https://oauth2.googleapis.com/revoke"
    gmail_oauth_authorize_url: str = (
        "https://accounts.google.com/o/oauth2/v2/auth"
    )
    gmail_oauth_userinfo_url: str = (
        "https://www.googleapis.com/oauth2/v2/userinfo"
    )
    gmail_oauth_persist_tokens: bool = False
    gmail_oauth_token_dir: str = "./data/oauth_tokens"
    gmail_oauth_token_encryption_key: str | None = None

    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    backend_cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]
    )

    @field_validator("default_timezone")
    @classmethod
    def validate_default_timezone(cls, value: str) -> str:
        timezone_name = value.strip()

        if not timezone_name:
            raise ValueError("default_timezone cannot be empty")

        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise ValueError(
                f"Unknown default_timezone: {timezone_name}"
            ) from error

        return timezone_name

    @field_validator("backend_cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(
        cls,
        value: str | list[str],
    ) -> list[str]:
        if isinstance(value, str):
            return [
                origin.strip()
                for origin in value.split(",")
                if origin.strip()
            ]

        return value

    @field_validator("gmail_oauth_scopes", mode="before")
    @classmethod
    def parse_gmail_oauth_scopes(
        cls,
        value: str | list[str],
    ) -> list[str]:
        if isinstance(value, str):
            return [
                scope.strip()
                for scope in value.split(",")
                if scope.strip()
            ]

        return value

    @field_validator(
        "llm_fallback_models",
        "llm_public_only_models",
        mode="before",
    )
    @classmethod
    def parse_llm_model_lists(
        cls,
        value: str | list[str],
    ) -> list[str]:
        if isinstance(value, str):
            return [
                model.strip()
                for model in value.split(",")
                if model.strip()
            ]

        return value

    @model_validator(mode="after")
    def validate_jwt_configuration(self) -> "Settings":
        if len(self.jwt_secret_key) < 32:
            raise ValueError(
                "jwt_secret_key must contain at least 32 characters"
            )

        if (
            self.environment.strip().lower() == "production"
            and self.jwt_secret_key
            == "memora-development-secret-change-before-production"
        ):
            raise ValueError(
                "Production requires a unique JWT_SECRET_KEY"
            )

        configured_models = {
            model.strip().removesuffix(":free")
            for model in [
                self.llm_model,
                *self.llm_fallback_models,
            ]
            if model.strip()
        }
        public_only_models = {
            model.strip().removesuffix(":free")
            for model in self.llm_public_only_models
            if model.strip()
        }
        unknown_public_only_models = (
            public_only_models - configured_models
        )

        if unknown_public_only_models:
            unknown_models = ", ".join(
                sorted(unknown_public_only_models)
            )
            raise ValueError(
                "llm_public_only_models must also be configured as the "
                f"primary or a fallback model: {unknown_models}"
            )

        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
