from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="WIKI_", extra="ignore")

    app_name: str = "Course Work Wiki"
    environment: str = "development"
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/course_work"
    )
    jwt_secret_key: str = "change-me-before-deploying-use-env-secret"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    allow_public_registration: bool = False
    database_ca_cert_path: str | None = None
    
    # Storage Configuration
    storage_backend: str = "local"  # "local" or "supabase"
    supabase_url: str | None = None
    supabase_key: str | None = None
    supabase_bucket: str = "attachments"
    local_storage_dir: str = "uploads"

    # AI Configuration
    ai_settings_enc_key: str | None = None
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
        if self.environment.lower() == "production" and self.jwt_secret_key == "change-me-before-deploying-use-env-secret":
            raise RuntimeError("Set WIKI_JWT_SECRET_KEY before running in production.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
