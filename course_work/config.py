from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="WIKI_", extra="ignore")

    app_name: str = "Course Work Wiki"
    environment: str = "development"
    # The Postgres started by `docker compose up` (see compose.yaml). 127.0.0.1 and not
    # localhost: the port is published on IPv4 only, and on Windows every new connection
    # to "localhost" first spends two seconds trying IPv6.
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/course_work"
    )
    # No default — app refuses to start without a real secret.
    jwt_secret_key: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    allow_public_registration: bool = False
    # Comma-separated list of allowed CORS origins. Defaults to local dev origins.
    cors_origins: str = "http://localhost:3000,http://localhost:8000"

    # Where the bytes of attachments are kept on disk. A relative path is taken
    # from the project root.
    attachments_dir: str = "var/attachments"

    # AI Configuration (env-only — no DB settings tables)
    ai_llm_provider: str | None = None
    ai_llm_model: str | None = None
    ai_llm_api_key: str | None = None
    ai_llm_base_url: str | None = None
    ai_embedding_provider: str | None = None
    ai_embedding_model: str | None = None
    ai_embedding_api_key: str | None = None
    ai_embedding_base_url: str | None = None
    ai_chunk_tokenizer: str = "sentence-transformers/all-MiniLM-L6-v2"
    ai_chunk_size: int = 500
    ai_chunk_overlap: int = 50

    @property
    def sqlalchemy_database_url(self) -> str:
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return self.database_url

    def validate_runtime_security(self) -> None:
        if len(self.jwt_secret_key) < 32:
            raise RuntimeError(
                "WIKI_JWT_SECRET_KEY must be at least 32 characters. "
                "Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(48))\""
            )
        weak_secrets = {
            # The placeholder in .env.example: copying that file is not enough.
            "replace-with-a-long-random-secret",
            "change-me-before-deploying-use-env-secret",
            "secret", "password", "changeme", "default",
        }
        if self.jwt_secret_key.lower() in weak_secrets:
            raise RuntimeError(
                "WIKI_JWT_SECRET_KEY is set to a known weak value. "
                "Generate a strong random secret."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
