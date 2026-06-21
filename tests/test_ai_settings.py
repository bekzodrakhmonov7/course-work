import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from unittest.mock import AsyncMock, patch

from course_work.database import Base
from course_work.deps import get_db
from course_work.main import create_app
from course_work.services.ai.crypto import decrypt, encrypt, get_fernet
from course_work.services.ai.factory import build_embedding, build_llm
from course_work.services.ai.providers import (
    ALL_PROVIDERS,
    EMBEDDING_PROVIDERS,
    LLM_PROVIDERS,
    get_provider,
)
from course_work.services.ai.validator import ProviderValidationError, validate_embedding


@pytest.fixture
async def client():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    testing_session = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_db():
        async with testing_session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        yield test_client

    await engine.dispose()


async def register(client: AsyncClient, email: str, password: str = "long-secure-password") -> dict:
    response = await client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": email.split("@")[0]},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def login(client: AsyncClient, email: str, password: str = "long-secure-password") -> str:
    response = await client.post("/auth/token", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------- Crypto ----------


def test_crypto_round_trip():
    ciphertext = encrypt("my-secret-key")
    assert ciphertext is not None
    assert ciphertext != "my-secret-key"
    plaintext = decrypt(ciphertext)
    assert plaintext == "my-secret-key"


def test_crypto_none():
    assert encrypt(None) is None
    assert decrypt(None) is None


def test_crypto_wrong_key_fails():
    ciphertext = encrypt("secret")
    # Tamper with the Fernet key source to simulate a different deployment
    from course_work.config import get_settings

    original = get_settings().ai_settings_enc_key
    try:
        get_settings().ai_settings_enc_key = "totally-different-passphrase"
        get_fernet.cache_clear()
        with pytest.raises(Exception):
            decrypt(ciphertext)
    finally:
        get_settings().ai_settings_enc_key = original
        get_fernet.cache_clear()


# ---------- Providers ----------


def test_get_provider_known():
    p = get_provider("openai")
    assert p.id == "openai"
    assert p.has_llm
    assert p.has_embedding


def test_get_provider_unknown():
    with pytest.raises(ValueError):
        get_provider("nonexistent")


def test_provider_lists():
    assert "openai" in [p.id for p in LLM_PROVIDERS]
    assert "anthropic" in [p.id for p in LLM_PROVIDERS]
    assert "google" in [p.id for p in LLM_PROVIDERS]
    assert "ollama" in [p.id for p in LLM_PROVIDERS]
    assert "anthropic" not in [p.id for p in EMBEDDING_PROVIDERS]
    assert len(ALL_PROVIDERS) == 4
    assert len(LLM_PROVIDERS) == 4
    assert len(EMBEDDING_PROVIDERS) == 3


# ---------- Factory ----------


def test_build_llm_openai():
    llm = build_llm("openai", "gpt-5.5", api_key="sk-test")
    assert llm.__class__.__name__ == "ChatOpenAI"


def test_build_llm_anthropic():
    llm = build_llm("anthropic", "claude-sonnet-4-6", api_key="sk-test")
    assert llm.__class__.__name__ == "ChatAnthropic"


def test_build_llm_ollama():
    llm = build_llm("ollama", "llama3.1", base_url="http://localhost:11434")
    assert llm.__class__.__name__ == "ChatOllama"


def test_build_embedding_openai():
    emb = build_embedding("openai", "text-embedding-3-small", api_key="sk-test")
    assert emb.__class__.__name__ == "OpenAIEmbeddings"


def test_build_llm_caching():
    llm1 = build_llm("openai", "gpt-5.5", api_key="sk-test")
    llm2 = build_llm("openai", "gpt-5.5", api_key="sk-test")
    assert llm1 is llm2


def test_build_llm_unknown_provider():
    with pytest.raises(ValueError):
        build_llm("nonexistent", "model")


def test_build_embedding_provider_without_embedding():
    with pytest.raises(ValueError):
        build_embedding("anthropic", "model")


# ---------- Router: me ----------


async def test_get_me_ai_settings_unauthenticated(client: AsyncClient):
    response = await client.get("/me/ai-settings")
    assert response.status_code == 401


async def test_get_me_ai_settings_default(client: AsyncClient):
    await register(client, "user1@test.com")
    token = await login(client, "user1@test.com")
    response = await client.get("/me/ai-settings", headers=auth_header(token))
    assert response.status_code == 200
    data = response.json()
    assert data["is_superuser"] is True  # first user
    assert data["settings"]["llm_provider"] is None
    assert data["settings"]["has_llm_api_key"] is False
    assert len(data["providers"]) == len(LLM_PROVIDERS)
    provider_ids = {p["id"] for p in data["providers"]}
    assert "openai" in provider_ids
    assert "anthropic" in provider_ids
    # Verify default_temperature is exposed
    openai_p = next(p for p in data["providers"] if p["id"] == "openai")
    assert openai_p["default_temperature"] == 0.7
    assert openai_p["default_base_url"] == "https://api.openai.com/v1"


async def test_put_me_ai_settings_save_and_mask(client: AsyncClient):
    await register(client, "user2@test.com")
    token = await login(client, "user2@test.com")

    with patch("course_work.routers.ai_settings.validate_llm", new_callable=AsyncMock):
        response = await client.put(
            "/me/ai-settings",
            headers=auth_header(token),
            json={"llm_provider": "openai", "llm_model": "gpt-5.4-mini", "llm_api_key": "sk-real-key"},
        )
    assert response.status_code == 200
    data = response.json()
    assert data["llm_provider"] == "openai"
    assert data["llm_model"] == "gpt-5.4-mini"
    assert data["has_llm_api_key"] is True
    assert "llm_api_key" not in data

    # Verify GET reflects saved state
    response = await client.get("/me/ai-settings", headers=auth_header(token))
    assert response.json()["settings"]["has_llm_api_key"] is True


async def test_put_me_ai_settings_missing_key(client: AsyncClient):
    await register(client, "user4@test.com")
    token = await login(client, "user4@test.com")
    response = await client.put(
        "/me/ai-settings",
        headers=auth_header(token),
        json={"llm_provider": "openai", "llm_model": "gpt-5.5"},
    )
    assert response.status_code == 400
    assert "API key required" in response.json()["detail"]


async def test_put_me_ai_settings_clear_key(client: AsyncClient):
    await register(client, "user5@test.com")
    token = await login(client, "user5@test.com")
    # Set key first
    with patch("course_work.routers.ai_settings.validate_llm", new_callable=AsyncMock):
        await client.put(
            "/me/ai-settings",
            headers=auth_header(token),
            json={"llm_provider": "openai", "llm_model": "gpt-5.5", "llm_api_key": "sk-key"},
        )
    # Clear key
    response = await client.put(
        "/me/ai-settings",
        headers=auth_header(token),
        json={"llm_api_key": ""},
    )
    assert response.status_code == 200
    assert response.json()["has_llm_api_key"] is False


async def test_put_me_ai_settings_validation_fails(client: AsyncClient):
    await register(client, "user-val@test.com")
    token = await login(client, "user-val@test.com")

    with patch(
        "course_work.routers.ai_settings.validate_llm",
        new_callable=AsyncMock,
        side_effect=ProviderValidationError("Invalid API key"),
    ):
        response = await client.put(
            "/me/ai-settings",
            headers=auth_header(token),
            json={"llm_provider": "openai", "llm_model": "gpt-5.5", "llm_api_key": "bad-key"},
        )
    assert response.status_code == 400
    assert "Invalid API key" in response.json()["detail"]


# ---------- Router: admin ----------


async def test_admin_ai_settings_forbidden_for_normal_user(client: AsyncClient):
    # Register first superuser
    await register(client, "admin@test.com")
    admin_token = await login(client, "admin@test.com")

    # Create a normal user via admin endpoint
    response = await client.post(
        "/users",
        headers=auth_header(admin_token),
        json={"email": "normal@test.com", "password": "long-secure-password", "full_name": "Normal"},
    )
    assert response.status_code == 201
    normal_token = await login(client, "normal@test.com")

    response = await client.get("/admin/ai-settings", headers=auth_header(normal_token))
    assert response.status_code == 403

    response = await client.put(
        "/admin/ai-settings",
        headers=auth_header(normal_token),
        json={"embedding_provider": "openai", "embedding_model": "text-embedding-3-small", "embedding_api_key": "sk-key"},
    )
    assert response.status_code == 403


async def test_admin_ai_settings_crud(client: AsyncClient):
    await register(client, "admin2@test.com")
    token = await login(client, "admin2@test.com")

    response = await client.get("/admin/ai-settings", headers=auth_header(token))
    assert response.status_code == 200
    data = response.json()
    assert data["settings"]["has_embedding_api_key"] is False
    assert len(data["providers"]) == len(EMBEDDING_PROVIDERS)

    with patch("course_work.routers.ai_settings.validate_embedding", new_callable=AsyncMock):
        response = await client.put(
            "/admin/ai-settings",
            headers=auth_header(token),
            json={
                "embedding_provider": "google",
                "embedding_model": "gemini-embedding-2",
                "embedding_api_key": "sk-emb",
            },
        )
    assert response.status_code == 200
    data = response.json()
    assert data["embedding_provider"] == "google"
    assert data["embedding_model"] == "gemini-embedding-2"
    assert data["has_embedding_api_key"] is True

    # Re-fetch confirms persistence
    response = await client.get("/admin/ai-settings", headers=auth_header(token))
    assert response.json()["settings"]["embedding_provider"] == "google"


async def test_admin_ai_settings_invalid_provider(client: AsyncClient):
    await register(client, "admin3@test.com")
    token = await login(client, "admin3@test.com")
    response = await client.put(
        "/admin/ai-settings",
        headers=auth_header(token),
        json={"embedding_provider": "anthropic", "embedding_model": "claude"},
    )
    assert response.status_code == 400
    assert "embeddings" in response.json()["detail"].lower()


async def test_admin_ai_settings_missing_key(client: AsyncClient):
    await register(client, "admin4@test.com")
    token = await login(client, "admin4@test.com")
    response = await client.put(
        "/admin/ai-settings",
        headers=auth_header(token),
        json={"embedding_provider": "openai", "embedding_model": "text-embedding-3-small"},
    )
    assert response.status_code == 400
    assert "API key required" in response.json()["detail"]


async def test_admin_ai_settings_validation_fails(client: AsyncClient):
    await register(client, "admin-val@test.com")
    token = await login(client, "admin-val@test.com")

    with patch(
        "course_work.routers.ai_settings.validate_embedding",
        new_callable=AsyncMock,
        side_effect=ProviderValidationError("Invalid API key"),
    ):
        response = await client.put(
            "/admin/ai-settings",
            headers=auth_header(token),
            json={
                "embedding_provider": "openai",
                "embedding_model": "text-embedding-3-small",
                "embedding_api_key": "bad-key",
            },
        )
    assert response.status_code == 400
    assert "Invalid API key" in response.json()["detail"]


async def test_admin_ai_settings_configured_once_guard(client: AsyncClient):
    """Embedding provider/model cannot be changed after initial config."""
    await register(client, "admin-lock@test.com")
    token = await login(client, "admin-lock@test.com")

    # First-time setup succeeds
    with patch("course_work.routers.ai_settings.validate_embedding", new_callable=AsyncMock):
        response = await client.put(
            "/admin/ai-settings",
            headers=auth_header(token),
            json={
                "embedding_provider": "openai",
                "embedding_model": "text-embedding-3-small",
                "embedding_api_key": "sk-first",
            },
        )
    assert response.status_code == 200

    # Changing provider is rejected
    with patch("course_work.routers.ai_settings.validate_embedding", new_callable=AsyncMock):
        response = await client.put(
            "/admin/ai-settings",
            headers=auth_header(token),
            json={
                "embedding_provider": "google",
                "embedding_model": "gemini-embedding-2",
                "embedding_api_key": "sk-second",
            },
        )
    assert response.status_code == 400
    assert "cannot be changed" in response.json()["detail"]

    # Changing model is rejected
    with patch("course_work.routers.ai_settings.validate_embedding", new_callable=AsyncMock):
        response = await client.put(
            "/admin/ai-settings",
            headers=auth_header(token),
            json={"embedding_model": "text-embedding-3-large"},
        )
    assert response.status_code == 400
    assert "cannot be changed" in response.json()["detail"]

    # Same provider and model (no change) still works
    with patch("course_work.routers.ai_settings.validate_embedding", new_callable=AsyncMock):
        response = await client.put(
            "/admin/ai-settings",
            headers=auth_header(token),
            json={
                "embedding_provider": "openai",
                "embedding_model": "text-embedding-3-small",
                "embedding_api_key": "sk-updated",
            },
        )
    assert response.status_code == 200
    assert response.json()["has_embedding_api_key"] is True


# ---------- Validator dimension tests ----------


async def test_validate_embedding_accepts_3072_dim():
    """A 3072-dim model should be accepted (<= MAX_EMBEDDING_DIM)."""
    with patch("course_work.services.ai.validator.build_embedding") as mock_build:
        mock_emb = AsyncMock()
        mock_emb.aembed_query = AsyncMock(return_value=[0.0] * 3072)
        mock_build.return_value = mock_emb

        dim = await validate_embedding("openai", "text-embedding-3-large", "sk-test")
        assert dim == 3072


async def test_validate_embedding_rejects_over_4096_dim():
    """A model with > 4096 dims should be rejected."""
    with patch("course_work.services.ai.validator.build_embedding") as mock_build:
        mock_emb = AsyncMock()
        mock_emb.aembed_query = AsyncMock(return_value=[0.0] * 5000)
        mock_build.return_value = mock_emb

        with pytest.raises(ProviderValidationError, match="exceeds the maximum"):
            await validate_embedding("openai", "hypothetical-5k-model", "sk-test")


# ---------- Reindex endpoint tests ----------


async def test_admin_reindex_endpoint(client: AsyncClient):
    """Superuser can trigger a full reindex and gets a summary."""
    await register(client, "admin-reindex@test.com")
    token = await login(client, "admin-reindex@test.com")

    # Bootstrap creates a default hub + page for the first user.
    # Create an additional hub + page so we have 2 total pages.
    hub_resp = await client.post(
        "/hubs",
        headers=auth_header(token),
        json={"name": "Reindex Hub", "description": "test"},
    )
    assert hub_resp.status_code == 201
    hub_id = hub_resp.json()["id"]

    await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(token),
        json={"title": "Reindex Page", "content": "<p>Hello world</p>"},
    )

    with patch("course_work.routers.ai_settings.reindex_page", new_callable=AsyncMock) as mock_reindex:
        mock_reindex.return_value = 3

        response = await client.post("/admin/reindex", headers=auth_header(token))
        assert response.status_code == 200
        data = response.json()
        assert data["total_pages"] == 2
        assert data["reindexed"] == 2
        assert data["failed"] == 0
        assert len(data["results"]) == 2
        for r in data["results"]:
            assert r["status"] == "ok"
            assert r["chunks"] == 3


async def test_admin_reindex_with_error(client: AsyncClient):
    """Reindex endpoint handles per-page errors gracefully."""
    await register(client, "admin-reindex-err@test.com")
    token = await login(client, "admin-reindex-err@test.com")

    hub_resp = await client.post(
        "/hubs",
        headers=auth_header(token),
        json={"name": "Reindex Err Hub", "description": "test"},
    )
    assert hub_resp.status_code == 201
    hub_id = hub_resp.json()["id"]

    await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(token),
        json={"title": "Reindex Err Page", "content": "<p>Hello</p>"},
    )

    with patch("course_work.routers.ai_settings.reindex_page", new_callable=AsyncMock) as mock_reindex:
        mock_reindex.side_effect = RuntimeError("No embedding model configured")

        response = await client.post("/admin/reindex", headers=auth_header(token))
        assert response.status_code == 200
        data = response.json()
        assert data["total_pages"] == 2
        assert data["reindexed"] == 0
        assert data["failed"] == 2
        for r in data["results"]:
            assert r["status"] == "error"
            assert "No embedding model configured" in r["error"]


async def test_admin_reindex_non_superuser(client: AsyncClient):
    """Non-superuser cannot trigger reindex."""
    await register(client, "admin-reindex-ns@test.com")
    admin_token = await login(client, "admin-reindex-ns@test.com")

    # Admin creates a normal user
    await client.post(
        "/users",
        headers=auth_header(admin_token),
        json={"email": "normal-reindex@test.com", "password": "long-secure-password", "full_name": "Normal"},
    )
    normal_token = await login(client, "normal-reindex@test.com")

    response = await client.post("/admin/reindex", headers=auth_header(normal_token))
    assert response.status_code == 403
