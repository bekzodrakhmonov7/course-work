from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.deps import get_current_user, get_db, require_superuser
from course_work.models import Page, SystemAISettings, User, UserAISettings
from course_work.schemas import (
    AISettingsResponse,
    AdminAISettingsResponse,
    ProviderModelInfo,
    ProviderPublic,
    ReindexResponse,
    ReindexResult,
    SystemAISettingsPublic,
    SystemAISettingsUpdate,
    UserAISettingsPublic,
    UserAISettingsUpdate,
)
from course_work.services.ai.crypto import decrypt, encrypt
from course_work.services.ai.providers import EMBEDDING_PROVIDERS, LLM_PROVIDERS, get_provider
from course_work.services.ai.validator import ProviderValidationError, validate_embedding, validate_llm
from course_work.services.rag.indexer import reindex_page

router = APIRouter(tags=["ai-settings"])


def _build_providers(providers: list) -> list[ProviderPublic]:
    return [
        ProviderPublic(
            id=p.id,
            label=p.label,
            requires_key=p.requires_key,
            supports_base_url=p.supports_base_url,
            key_env_hint=p.key_env_hint,
            default_base_url=p.default_base_url,
            default_temperature=p.default_temperature,
            llm_models=p.llm_models or [],
            embedding_models=[
                ProviderModelInfo(name=m["name"], dim=m.get("dim"))
                for m in (p.embedding_models or [])
            ],
            has_llm=p.llm_class_path is not None,
            has_embedding=p.embedding_class_path is not None,
        )
        for p in providers
    ]


@router.get("/me/ai-settings", response_model=AISettingsResponse)
async def get_my_ai_settings(
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    user_settings = await session.get(UserAISettings, current_user.id)
    if user_settings is None:
        user_settings = UserAISettings(user_id=current_user.id)

    return {
        "providers": _build_providers(LLM_PROVIDERS),
        "settings": UserAISettingsPublic(
            llm_provider=user_settings.llm_provider,
            llm_model=user_settings.llm_model,
            has_llm_api_key=bool(user_settings.llm_api_key_enc),
        ),
        "is_superuser": current_user.is_superuser,
    }


@router.put("/me/ai-settings", response_model=UserAISettingsPublic)
async def update_my_ai_settings(
    payload: UserAISettingsUpdate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserAISettingsPublic:
    if payload.llm_provider is not None:
        try:
            provider = get_provider(payload.llm_provider)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unknown provider",
            )
        if not provider.has_llm:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provider does not support LLMs",
            )
        if provider.requires_key and not payload.llm_api_key:
            existing = await session.get(UserAISettings, current_user.id)
            if existing is None or not existing.llm_api_key_enc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="API key required for this provider",
                )

    user_settings = await session.get(UserAISettings, current_user.id)
    if user_settings is None:
        user_settings = UserAISettings(user_id=current_user.id)
        session.add(user_settings)

    if payload.llm_provider is not None:
        user_settings.llm_provider = payload.llm_provider or None
    if payload.llm_model is not None:
        user_settings.llm_model = payload.llm_model or None
    if payload.llm_api_key is not None:
        user_settings.llm_api_key_enc = encrypt(payload.llm_api_key) if payload.llm_api_key else None

    # Validate connectivity before committing.
    if (
        user_settings.llm_provider
        and user_settings.llm_model
        and (not get_provider(user_settings.llm_provider).requires_key or user_settings.llm_api_key_enc)
    ):
        effective_key = None
        if user_settings.llm_api_key_enc:
            effective_key = decrypt(user_settings.llm_api_key_enc)
        try:
            await validate_llm(
                user_settings.llm_provider,
                user_settings.llm_model,
                api_key=effective_key,
            )
        except ProviderValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            )

    await session.commit()
    await session.refresh(user_settings)

    return UserAISettingsPublic(
        llm_provider=user_settings.llm_provider,
        llm_model=user_settings.llm_model,
        has_llm_api_key=bool(user_settings.llm_api_key_enc),
    )


@router.get("/admin/ai-settings", response_model=AdminAISettingsResponse)
async def get_admin_ai_settings(
    _: User = Depends(require_superuser),
    session: AsyncSession = Depends(get_db),
) -> dict:
    row = await session.scalar(select(SystemAISettings).where(SystemAISettings.id == 1))
    if row is None:
        row = SystemAISettings(id=1)

    return {
        "providers": _build_providers(EMBEDDING_PROVIDERS),
        "settings": SystemAISettingsPublic(
            embedding_provider=row.embedding_provider,
            embedding_model=row.embedding_model,
            has_embedding_api_key=bool(row.embedding_api_key_enc),
        ),
    }


@router.put("/admin/ai-settings", response_model=SystemAISettingsPublic)
async def update_admin_ai_settings(
    payload: SystemAISettingsUpdate,
    _: User = Depends(require_superuser),
    session: AsyncSession = Depends(get_db),
) -> SystemAISettingsPublic:
    if payload.embedding_provider is not None:
        try:
            provider = get_provider(payload.embedding_provider)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unknown provider",
            )
        if not provider.has_embedding:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provider does not support embeddings",
            )
        if provider.requires_key and not payload.embedding_api_key:
            existing = await session.scalar(
                select(SystemAISettings).where(SystemAISettings.id == 1)
            )
            if existing is None or not existing.embedding_api_key_enc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="API key required for this provider",
                )

    row = await session.scalar(select(SystemAISettings).where(SystemAISettings.id == 1))
    if row is None:
        row = SystemAISettings(id=1)
        session.add(row)

    # "Configured once" guard: reject provider/model changes after initial setup.
    if row.embedding_provider is not None:
        if payload.embedding_provider is not None and payload.embedding_provider != row.embedding_provider:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Embedding provider cannot be changed after initial configuration",
            )
        if payload.embedding_model is not None and payload.embedding_model != row.embedding_model:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Embedding model cannot be changed after initial configuration",
            )

    if payload.embedding_provider is not None:
        row.embedding_provider = payload.embedding_provider or None
    if payload.embedding_model is not None:
        row.embedding_model = payload.embedding_model or None
    if payload.embedding_api_key is not None:
        row.embedding_api_key_enc = encrypt(payload.embedding_api_key) if payload.embedding_api_key else None

    # Validate connectivity before committing.
    if (
        row.embedding_provider
        and row.embedding_model
        and (not get_provider(row.embedding_provider).requires_key or row.embedding_api_key_enc)
    ):
        effective_key = None
        if row.embedding_api_key_enc:
            effective_key = decrypt(row.embedding_api_key_enc)
        try:
            await validate_embedding(
                row.embedding_provider,
                row.embedding_model,
                api_key=effective_key,
            )
        except ProviderValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            )

    await session.commit()
    await session.refresh(row)

    return SystemAISettingsPublic(
        embedding_provider=row.embedding_provider,
        embedding_model=row.embedding_model,
        has_embedding_api_key=bool(row.embedding_api_key_enc),
    )


@router.post("/admin/reindex", response_model=ReindexResponse)
async def admin_reindex(
    _: User = Depends(require_superuser),
    session: AsyncSession = Depends(get_db),
) -> ReindexResponse:
    """Reindex all page content + attachments with the current embedding model.

    Iterates every page and calls reindex_page in a fresh session per page
    so that each page's commit does not affect the endpoint session.
    """
    pages = await session.scalars(select(Page))
    page_list = list(pages)

    results: list[ReindexResult] = []
    reindexed = 0
    failed = 0

    for page in page_list:
        # Use the same engine as the endpoint session so tests that override
        # get_db stay within the test database.
        page_session_factory = async_sessionmaker(session.bind, expire_on_commit=False)
        async with page_session_factory() as page_session:
            try:
                chunks = await reindex_page(page_session, page.id)
                results.append(
                    ReindexResult(
                        page_id=page.id,
                        status="ok",
                        chunks=chunks,
                    )
                )
                reindexed += 1
            except Exception as exc:
                results.append(
                    ReindexResult(
                        page_id=page.id,
                        status="error",
                        error=str(exc),
                    )
                )
                failed += 1

    return ReindexResponse(
        total_pages=len(page_list),
        reindexed=reindexed,
        failed=failed,
        results=results,
    )
