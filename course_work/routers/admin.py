"""Admin router — admin-only operations."""

from collections.abc import Callable, Iterable
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from course_work.database import upkeep
from course_work import archived_hubs, security_events
from course_work.data_keys import DataKeys
from course_work.deps import (
    get_data_keys,
    get_db,
    get_hub_or_404,
    get_model_asker,
    get_model_giver,
    get_now,
    get_two_step_sign_in,
    require_admin,
)
from course_work.hub_administrators import (
    active_hub_administrator_exists,
    get_user_to_name_hub_administrator,
    has_active_hub_administrator,
    lock_hub,
    make_hub_administrator,
)
from course_work.models import Hub, HubMembership, User
from course_work.password_rule import PASSWORD_RULE
from course_work.rate_limit import REQUEST_LIMIT, limiter
from course_work.schemas import (
    HubAdministratorNomination,
    HubDirectoryEntry,
    HubMembershipPublic,
    HubsByUse,
    HurryResponse,
    IndexingDelayReason,
    IndexingOverview,
    IndexingOverviewHub,
    IndexingRebuildProgress,
    LimitChange,
    LinkLifetimesPublic,
    AttachmentLimitsPublic,
    IndexingSettingsPublic,
    AssistantSettingsPublic,
    UsageLimitsPublic,
    LockoutPublic,
    PasswordRulePublic,
    RequestLimitPublic,
    LinkIntervalPublic,
    ModelChoice,
    ModelRegistration,
    ModelSaved,
    PeriodOfRestoringPublic,
    ProviderChange,
    ProviderModelPublic,
    ProviderPublic,
    ProviderRegistration,
    QuestionRecordsPeriodPublic,
    SessionTimesPublic,
    ReindexResponse,
    TwoStepSignInSettingsChange,
    TwoStepSignInSettingsPublic,
)
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import (
    ANSWERING_MODEL,
    INSTALLATION_DEFAULT,
    Choice,
    ModelGiver,
    record_change,
    switched_off,
)
from course_work.security_events import EventType
from course_work.services.ai import registering, registry
from course_work.services.ai.providers import Model, Provider, Purpose
from course_work.services.email_links import LINK_INTERVAL
from course_work.services.ai.serving import ModelAsker
from course_work.services.ai import defaults_and_limits
from course_work.services.ai.defaults_and_limits import DefaultPurpose, DefaultRefused, LimitName
from course_work.services.indexing import (
    HubIndexing,
    delayed_too_long,
    hurry_delayed_work,
    indexing_by_hub,
    write_rebuild_work,
)
from course_work.services.attachments import AttachmentLimits, attachment_limits, set_attachment_limits
from course_work.services.indexing_settings import IndexingTuning, indexing_tuning, set_indexing_tuning
from course_work.services.assistant_settings import ASSISTANT
from course_work.services.usage_limits import USAGE_LIMITS
from course_work.services.link_lifetimes import LinkLifetimes, link_lifetimes, set_link_lifetimes
from course_work.services.session_times import SessionTimes, session_times, set_session_times
from course_work.services.lockouts import LOCKOUT
from course_work.services.pages import restorable_days, set_restorable_days
from course_work.services.question_records import kept_days, set_kept_days
from course_work.services.switching_providers import hubs_by_provider, switch_off, switch_on
from course_work.services.two_step_sign_in import TwoStepSignIn

router = APIRouter(tags=["admin"])


@router.post("/admin/reindex", response_model=ReindexResponse, status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("1/10minute")
async def admin_reindex(
    request: Request,
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now: Callable[[], datetime] = Depends(get_now),
) -> ReindexResponse:
    """Rebuild the passages of every current version of a searchable type, archived hubs and deleted pages
    included, with the current embedding model.

    Answers at once: the worker does the rebuild, and each version stays current, answering from its old
    passages until its new ones replace them.
    """
    async with upkeep(session):
        versions = await write_rebuild_work(session, now())
    await session.commit()
    return ReindexResponse(versions=versions)


@router.get("/admin/indexing", response_model=IndexingOverview)
async def indexing_overview(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now: Callable[[], datetime] = Depends(get_now),
    model_giver: ModelGiver = Depends(get_model_giver),
) -> IndexingOverview:
    """The indexing overview: for every hub, in the order of the hub directory, how many versions wait, how many
    are delayed and why, how far a rebuild has come, whether the hub is without its embedding model, and how many
    versions wait for it.
    Numbers and causes only, nothing of a hub's content (ADR 0008); and whether a version has been delayed for longer
    than the wiki-wide setting since its save."""
    async with upkeep(session):
        by_hub = await indexing_by_hub(session)
    off = await switched_off(session)
    notice_minutes = (await indexing_tuning(session)).delay_notice_minutes
    hubs = []
    for hub in await session.scalars(select(Hub).order_by(Hub.name, Hub.id)):
        indexing = by_hub.get(hub.id, HubIndexing())
        hubs.append(
            IndexingOverviewHub(
                id=hub.id,
                name=hub.name,
                waiting=indexing.waiting,
                delayed=indexing.delayed,
                delay_reasons=[
                    IndexingDelayReason(reason=reason, versions=versions)
                    for reason, versions in sorted(indexing.delay_reasons.items(), key=lambda item: (-item[1], item[0]))
                ],
                oldest_delayed_saved_at=indexing.oldest_delayed_saved_at,
                rebuild=IndexingRebuildProgress(done=indexing.rebuild_done, left=indexing.rebuild_left)
                if indexing.rebuild_left
                else None,
                without_embedding_model=model_giver.is_without_embedding_model(hub, off),
            )
        )
    return IndexingOverview(
        hubs=hubs,
        delayed_too_long=delayed_too_long(by_hub, now(), notice_minutes),
        delay_notice_minutes=notice_minutes,
    )


@router.post("/admin/indexing/hurry", response_model=HurryResponse)
async def hurry_indexing(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now: Callable[[], datetime] = Depends(get_now),
) -> HurryResponse:
    """Make every delayed row of indexing work across the wiki due now, so that once the cause of the delays is
    repaired the worker tries it again without waiting out its pause."""
    async with upkeep(session):
        hurried = await hurry_delayed_work(session, now())
    return HurryResponse(hurried=hurried)


@router.get("/admin/hubs", response_model=list[HubDirectoryEntry])
async def hub_directory(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    model_giver: ModelGiver = Depends(get_model_giver),
) -> list[HubDirectoryEntry]:
    """The hub directory: every hub with its model policy and embedding model, with nothing of its content and
    nothing of who its members are."""
    return await _hub_directory_entries(session, model_giver)


@router.post("/admin/hubs/{hub_id}/archive", response_model=HubDirectoryEntry)
async def archive_hub(
    hub_id: UUID,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now: Callable[[], datetime] = Depends(get_now),
    model_giver: ModelGiver = Depends(get_model_giver),
) -> HubDirectoryEntry:
    """Archive a hub. Its membership is not needed: the act is on the hub as a whole, as creating is (ADR 0008).
    A security event."""
    await archived_hubs.archive_hub(session, await get_hub_or_404(session, hub_id), by=current_user, at=now())
    return await _hub_directory_entry(session, model_giver, hub_id)


@router.post("/admin/hubs/{hub_id}/bring-back", response_model=HubDirectoryEntry)
async def bring_hub_back(
    hub_id: UUID,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now: Callable[[], datetime] = Depends(get_now),
    model_giver: ModelGiver = Depends(get_model_giver),
) -> HubDirectoryEntry:
    """Bring an archived hub back, whoever archived it. Its pages and attachments are indexed again by the worker.
    A security event."""
    await archived_hubs.bring_hub_back(session, await get_hub_or_404(session, hub_id), by=current_user, now=now)
    return await _hub_directory_entry(session, model_giver, hub_id)


async def _hub_directory_entries(
    session: AsyncSession, model_giver: ModelGiver, hub_id: UUID | None = None
) -> list[HubDirectoryEntry]:
    """The entries of the hub directory in its order, or the one entry of the hub `hub_id`."""
    archived_by = aliased(User)
    query = (
        select(
            Hub,
            active_hub_administrator_exists(Hub.id),
            func.coalesce(archived_by.full_name, archived_by.email),
        )
        .outerjoin(archived_by, archived_by.id == Hub.archived_by_id)
        .order_by(Hub.name, Hub.id)
    )
    if hub_id is not None:
        query = query.where(Hub.id == hub_id)
    return [
        HubDirectoryEntry(
            id=hub.id,
            name=hub.name,
            description=hub.description,
            has_active_hub_administrator=has_administrator,
            archived_at=hub.archived_at,
            archived_by_name=archived_by_name,
            policy=hub.model_policy,
            embedding_model=ModelChoice(**model_giver.chosen(hub, Use.embedding)._asdict()),
        )
        for hub, has_administrator, archived_by_name in await session.execute(query)
    ]


async def _hub_directory_entry(session: AsyncSession, model_giver: ModelGiver, hub_id: UUID) -> HubDirectoryEntry:
    (entry,) = await _hub_directory_entries(session, model_giver, hub_id)
    return entry


@router.post("/admin/hubs/{hub_id}/hub-administrator", response_model=HubMembershipPublic)
async def name_hub_administrator(
    hub_id: UUID,
    payload: HubAdministratorNomination,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> HubMembership:
    """Name a hub administrator for a hub that has no active one.

    The only way the global role reaches into a hub (ADR 0008).
    """
    await get_hub_or_404(session, hub_id)
    await lock_hub(session, hub_id)
    if await has_active_hub_administrator(session, hub_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This hub already has an active hub administrator. Hub roles in it are given by its hub administrators.",
        )
    user = await get_user_to_name_hub_administrator(session, payload.user_id)
    return await make_hub_administrator(session, hub_id, user.id, by=current_user)


@router.get("/admin/two-step-sign-in", response_model=TwoStepSignInSettingsPublic)
async def read_two_step_sign_in_settings(
    _: User = Depends(require_admin),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
) -> TwoStepSignInSettingsPublic:
    """The wiki-wide settings of two-step sign-in."""
    return await _settings_in_force(two_step_sign_in)


@router.put("/admin/two-step-sign-in", response_model=TwoStepSignInSettingsPublic)
async def change_two_step_sign_in_settings(
    payload: TwoStepSignInSettingsChange,
    current_user: User = Depends(require_admin),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
) -> TwoStepSignInSettingsPublic:
    """Sets the two-step sign-in requirement for every user, the period of remembered browsers, or both.

    What the request leaves out stays as it is. Sessions already open keep working.

    `required` is refused unless the system administrator has an authenticator
    of their own, so that they are not the first person the rule stops.

    The period is 1 to 30 days, or null to switch remembering off. It holds
    from now for browsers already remembered too.
    """
    if payload.requirement is not None:
        await two_step_sign_in.set_requirement(payload.requirement, by=current_user)
    if "remembered_browser_days" in payload.model_fields_set:
        await two_step_sign_in.set_remembered_browser_days(payload.remembered_browser_days, by=current_user)
    return await _settings_in_force(two_step_sign_in)


async def _settings_in_force(two_step_sign_in: TwoStepSignIn) -> TwoStepSignInSettingsPublic:
    return TwoStepSignInSettingsPublic(
        requirement=await two_step_sign_in.requirement(),
        remembered_browser_days=await two_step_sign_in.remembered_browser_days(),
    )


@router.get("/admin/providers", response_model=list[ProviderPublic])
async def list_providers(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    model_giver: ModelGiver = Depends(get_model_giver),
) -> list[ProviderPublic]:
    """The registry, in the order registered: each provider's kind, address, location, whether it has an access key
    (never the key), its models, whether switched on, and how many hubs answer by it, scan by it and are indexed by
    it. Counts only, nothing of a hub (ADR 0008). Empty while no model is registered, when no question is answered."""
    return await _provider_entries(session, model_giver, model_giver.providers)


@router.get("/admin/providers/{name}/switching-off", response_model=HubsByUse)
async def what_switching_off_does(
    name: str,
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    model_giver: ModelGiver = Depends(get_model_giver),
) -> HubsByUse:
    """What switching the provider off would do now: how many hubs get the installation's default answering model
    and how many are indexed by it, which are without their embedding model while it is off."""
    _provider(model_giver, name)
    return HubsByUse.of((await hubs_by_provider(session, model_giver))[name])


@router.post("/admin/providers/{name}/switch-off", response_model=ProviderPublic)
async def switch_provider_off(
    name: str,
    request: Request,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    model_giver: ModelGiver = Depends(get_model_giver),
    now: Callable[[], datetime] = Depends(get_now),
) -> ProviderPublic:
    """Switch a cloud provider off: from the next request no hub uses it, nor any work begun before, a large document
    being sent in batches. In the same act every hub that answers, and so scans, by it gets the installation's default
    answering model, recorded for each hub; a hub indexed by it keeps its embedding model and is without it while the
    provider is off. The on-premises provider is refused with 400."""
    provider = _provider(model_giver, name)
    if provider.location != "cloud":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="An on-premises provider cannot be switched off"
        )
    given_the_default = await switch_off(session, model_giver, provider, current_user, now())
    # Each hub given the default is a change of its answering model, recorded with the switch.
    for hub_id, before in given_the_default:
        await record_change(session, hub_id, ANSWERING_MODEL, before, INSTALLATION_DEFAULT, by=current_user)
    await security_events.record(
        session,
        security_events.EventType.provider_switched_off,
        actor=current_user,
        target=provider,
        source_address=security_events.source_address(request),
        details={"hubs_given_the_default": len(given_the_default)},
    )
    await session.commit()
    return await _provider_entry(session, model_giver, name)


@router.post("/admin/providers/{name}/switch-on", response_model=ProviderPublic)
async def switch_provider_on(
    name: str,
    request: Request,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    model_giver: ModelGiver = Depends(get_model_giver),
    now: Callable[[], datetime] = Depends(get_now),
) -> ProviderPublic:
    """Switch a provider on again: hub administrators may choose its models again. No hub changes; the work waiting
    in the hubs indexed by it is due at once."""
    provider = _provider(model_giver, name)
    await switch_on(session, model_giver, provider, now())
    await security_events.record(
        session,
        security_events.EventType.provider_switched_on,
        actor=current_user,
        target=provider,
        source_address=security_events.source_address(request),
    )
    await session.commit()
    return await _provider_entry(session, model_giver, name)


@router.post("/admin/providers", response_model=ProviderPublic, status_code=status.HTTP_201_CREATED)
async def register_provider(
    payload: ProviderRegistration,
    request: Request,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    model_giver: ModelGiver = Depends(get_model_giver),
    data_keys: DataKeys = Depends(get_data_keys),
) -> ProviderPublic:
    """Register a provider, with no models yet, under the rules of the registry (422 with the rule's sentence). Its
    kind and location never change afterwards. The access key is kept encrypted and never shown again."""
    provider = Provider(
        name=payload.name,
        kind=payload.kind,
        address=payload.address or None,
        location=payload.location,
        models=(),
        key=payload.access_key or None,
    )
    async with _registry_refusals():
        await registering.register_provider(session, data_keys, provider)
    await _record_registry_change(session, request, current_user, EventType.provider_registered, payload.name)
    return await _saved(session, model_giver, payload.name)


@router.patch("/admin/providers/{name}", response_model=ProviderPublic)
async def change_provider(
    name: str,
    payload: ProviderChange,
    request: Request,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    model_giver: ModelGiver = Depends(get_model_giver),
    data_keys: DataKeys = Depends(get_data_keys),
) -> ProviderPublic:
    """Change a provider's address, access key, or both; a null access key removes it. Its kind and location are
    refused with 422, whatever they name, and so is the address of the reranking or checking model's provider."""
    given = payload.model_fields_set
    if given & {"kind", "location"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=registering.NOT_CHANGEABLE)
    changes = {}
    if "address" in given:
        changes["address"] = payload.address or None
    if "access_key" in given:
        changes["key"] = payload.access_key or None
    before = _provider(model_giver, name).address
    async with _registry_refusals():
        await registering.change_provider(session, data_keys, name, **changes)
    moved = "address" in changes and changes["address"] != before
    await _record_registry_change(
        session,
        request,
        current_user,
        EventType.provider_changed,
        name,
        **({"address_before": before, "address_after": changes["address"]} if moved else {}),
        access_key_changed="access_key" in given,
    )
    return await _saved(session, model_giver, name)


@router.delete("/admin/providers/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_provider(
    name: str,
    request: Request,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> None:
    """Remove a provider with its models; refused with 409, naming the hubs, while a hub uses any of them, archived
    hubs included."""
    async with _registry_refusals():
        await registering.remove_provider(session, name)
    await _record_registry_change(session, request, current_user, EventType.provider_removed, name)
    await session.commit()


@router.post("/admin/providers/{name}/models", response_model=ModelSaved, status_code=status.HTTP_201_CREATED)
async def add_model(
    name: str,
    payload: ModelRegistration,
    request: Request,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    model_giver: ModelGiver = Depends(get_model_giver),
    data_keys: DataKeys = Depends(get_data_keys),
    model_asker: ModelAsker = Depends(get_model_asker),
) -> ModelSaved:
    """Add a model to a provider under the rules of the registry (422 with the rule's sentence). The provider is asked
    whether it serves the model: when it does not, or cannot be asked, the answer warns, and the model is saved all
    the same."""
    model = Model(
        payload.name,
        payload.purpose,
        payload.dimensions if payload.purpose == "embedding" else None,
        takes_no_temperature=payload.takes_no_temperature,
        no_thinking=payload.no_thinking,
    )
    async with _registry_refusals():
        await registering.add_model(session, name, model)
    await _record_registry_change(
        session, request, current_user, EventType.model_added, name, model=payload.name, purpose=payload.purpose
    )
    provider = await _saved(session, model_giver, name)
    [registered] = [p for p in model_giver.providers if p.name == name]
    warning = await model_asker.warning(registered, payload.name, registry.key_of(registered, data_keys))
    return ModelSaved(provider=provider, warning=warning)


@router.delete("/admin/providers/{name}/models", status_code=status.HTTP_204_NO_CONTENT)
async def remove_model(
    name: str,
    model: str,
    purpose: Purpose,
    request: Request,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> None:
    """Remove the model `model` of `purpose` from a provider; refused with 409, naming the hubs, while a hub uses it,
    archived hubs included."""
    async with _registry_refusals():
        await registering.remove_model(session, name, model, purpose)
    await _record_registry_change(
        session, request, current_user, EventType.model_removed, name, model=model, purpose=purpose
    )
    await session.commit()


@asynccontextmanager
async def _registry_refusals():
    try:
        yield
    except registering.NotFound as missing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(missing)) from None
    except registering.InUse as used:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(used)) from None
    except registering.Refused as refused:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(refused)) from None


async def _record_registry_change(
    session: AsyncSession, request: Request, by: User, event_type: EventType, name: str, **details
) -> None:
    await security_events.record(
        session,
        event_type,
        actor=by,
        target=(security_events.ObjectType.provider, name),
        source_address=security_events.source_address(request),
        details=details,
    )


async def _saved(session: AsyncSession, model_giver: ModelGiver, name: str) -> ProviderPublic:
    """Commit, and the provider `name` as the registry now holds it."""
    await session.commit()
    await model_giver.refresh(session)
    return await _provider_entry(session, model_giver, name)


@router.put("/admin/default-models/{purpose}", response_model=list[ProviderPublic])
async def name_default_model(
    purpose: DefaultPurpose,
    payload: ModelChoice,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    model_giver: ModelGiver = Depends(get_model_giver),
) -> list[ProviderPublic]:
    """Name the installation's default answering or embedding model, an on-premises model of that purpose; anything
    else is refused with 422. Hubs that follow the default answering model answer by the new one from their next
    question; a hub that chose one by name keeps it. Every hub keeps the embedding model it was created with, and only
    hubs created afterwards start with the new default; nothing is rebuilt. A security event. The registry as listed."""
    try:
        await defaults_and_limits.name_default(
            session, purpose, Choice(payload.provider, payload.name), by=current_user
        )
    except DefaultRefused as refused:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(refused)) from None
    await session.commit()
    return await _registry_entries(session, model_giver)


@router.put("/admin/limits/{which}", response_model=list[ProviderPublic])
async def set_model_limit(
    which: LimitName,
    payload: LimitChange,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    model_giver: ModelGiver = Depends(get_model_giver),
) -> list[ProviderPublic]:
    """Set the relevance limit or the checking limit, a number from 0 to 1. The reranking and checking models are
    otherwise the operator's. It holds from the next question, the relevance limit for the first question of a chat
    session. A security event. The registry as listed."""
    try:
        await defaults_and_limits.set_limit(session, which, payload.limit, by=current_user)
    except DefaultRefused as refused:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(refused)) from None
    await session.commit()
    return await _registry_entries(session, model_giver)


async def _registry_entries(session: AsyncSession, model_giver: ModelGiver) -> list[ProviderPublic]:
    """The registry as listed, read afresh after a change."""
    await model_giver.refresh(session)
    return await _provider_entries(session, model_giver, model_giver.providers)


def _provider(model_giver: ModelGiver, name: str) -> Provider:
    provider = next((provider for provider in model_giver.providers if provider.name == name), None)
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
    return provider


async def _provider_entry(session: AsyncSession, model_giver: ModelGiver, name: str) -> ProviderPublic:
    [entry] = await _provider_entries(session, model_giver, [_provider(model_giver, name)])
    return entry


async def _provider_entries(
    session: AsyncSession, model_giver: ModelGiver, providers: Iterable[Provider]
) -> list[ProviderPublic]:
    off = await switched_off(session)
    hubs = await hubs_by_provider(session, model_giver)
    return [
        ProviderPublic(
            name=provider.name,
            location=provider.location,
            kind=provider.kind,
            address=provider.address,
            access_key_set=provider.has_key,
            models=[
                ProviderModelPublic(
                    name=model.name,
                    purpose=model.purpose,
                    dimensions=model.dimensions,
                    default=model.default,
                    limit=model.limit,
                    takes_no_temperature=model.takes_no_temperature,
                    no_thinking=model.no_thinking,
                )
                for model in provider.models
            ],
            switched_on=provider.name not in off,
            hubs=HubsByUse.of(hubs[provider.name]),
        )
        for provider in providers
    ]


@router.get("/admin/period-of-restoring", response_model=PeriodOfRestoringPublic)
async def read_period_of_restoring(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> PeriodOfRestoringPublic:
    """The period of restoring: for how many days a deleted page can be restored."""
    return PeriodOfRestoringPublic(restorable_days=await restorable_days(session))


@router.put("/admin/period-of-restoring", response_model=PeriodOfRestoringPublic)
async def set_period_of_restoring(
    payload: PeriodOfRestoringPublic,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> PeriodOfRestoringPublic:
    """Sets the period of restoring, 1 to 365 days; it cannot be switched off.

    It applies to deletions made from now on: a page deleted before keeps the date it was given.
    """
    await set_restorable_days(session, payload.restorable_days, by=current_user)
    return PeriodOfRestoringPublic(restorable_days=await restorable_days(session))


@router.get("/admin/question-records-period", response_model=QuestionRecordsPeriodPublic)
async def read_question_records_period(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> QuestionRecordsPeriodPublic:
    """For how many days a question record is kept."""
    return QuestionRecordsPeriodPublic(kept_days=await kept_days(session))


@router.put("/admin/question-records-period", response_model=QuestionRecordsPeriodPublic)
async def set_question_records_period(
    payload: QuestionRecordsPeriodPublic,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> QuestionRecordsPeriodPublic:
    """Sets for how many days a question record is kept, 1 to 3650 days; it cannot be switched off.

    It applies to records made from now on: a record made before keeps the time it was given.
    """
    await set_kept_days(session, payload.kept_days, by=current_user)
    return QuestionRecordsPeriodPublic(kept_days=await kept_days(session))


@router.get("/admin/link-lifetimes", response_model=LinkLifetimesPublic)
async def read_link_lifetimes(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> LinkLifetimesPublic:
    """For how many hours an invitation link and a reset link work."""
    return await _lifetimes_in_force(session)


@router.put("/admin/link-lifetimes", response_model=LinkLifetimesPublic)
async def change_link_lifetimes(
    payload: LinkLifetimesPublic,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> LinkLifetimesPublic:
    """Sets for how many hours an invitation link (1 to 720) and a reset link (1 to 24) work.

    They apply to links sent from now on, an invitation sent again included: a link sent before keeps its expiry.
    """
    await set_link_lifetimes(
        session, LinkLifetimes(payload.invitation_hours, payload.reset_link_hours), by=current_user
    )
    return await _lifetimes_in_force(session)


async def _lifetimes_in_force(session: AsyncSession) -> LinkLifetimesPublic:
    lifetimes = await link_lifetimes(session)
    return LinkLifetimesPublic(invitation_hours=lifetimes.invitation_hours, reset_link_hours=lifetimes.reset_link_hours)


@router.get("/admin/sessions", response_model=SessionTimesPublic)
async def read_session_times(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> SessionTimesPublic:
    """How long a session lasts without a request, in minutes, and at most, in hours."""
    return SessionTimesPublic(**vars(await session_times(session)))


@router.put("/admin/sessions", response_model=SessionTimesPublic)
async def change_session_times(
    payload: SessionTimesPublic,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> SessionTimesPublic:
    """Sets how long a session lasts without a request (1 to 1440 minutes) and at most (1 to 168 hours).

    Every session already open is judged by them at its next request.
    """
    await set_session_times(session, SessionTimes(payload.idle_minutes, payload.lifetime_hours), by=current_user)
    return SessionTimesPublic(**vars(await session_times(session)))


@router.get("/admin/attachment-limits", response_model=AttachmentLimitsPublic)
async def read_attachment_limits(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> AttachmentLimitsPublic:
    """The largest attachment and the largest an Office file may unpack to, in MB."""
    return await _attachment_limits_in_force(session)


@router.put("/admin/attachment-limits", response_model=AttachmentLimitsPublic)
async def change_attachment_limits(
    payload: AttachmentLimitsPublic,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> AttachmentLimitsPublic:
    """Sets the largest attachment (1 to 1024 MB) and the largest an Office file may unpack to (1 to 4096 MB).

    They apply to uploads from now on: an attachment already uploaded stays as it is.
    """
    await set_attachment_limits(
        session,
        AttachmentLimits(payload.largest_attachment_mb, payload.largest_unpacked_attachment_mb),
        by=current_user,
    )
    return await _attachment_limits_in_force(session)


async def _attachment_limits_in_force(session: AsyncSession) -> AttachmentLimitsPublic:
    limits = await attachment_limits(session)
    return AttachmentLimitsPublic(
        largest_attachment_mb=limits.largest_mb, largest_unpacked_attachment_mb=limits.largest_unpacked_mb
    )


@router.get("/admin/indexing-settings", response_model=IndexingSettingsPublic)
async def read_indexing_settings(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> IndexingSettingsPublic:
    """After how many minutes a delayed version is noticed, how many versions of a hub may wait, and the passage size
    and overlap in tokens."""
    return IndexingSettingsPublic(**(await indexing_tuning(session)).__dict__)


@router.put("/admin/indexing-settings", response_model=IndexingSettingsPublic)
async def change_indexing_settings(
    payload: IndexingSettingsPublic,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> IndexingSettingsPublic:
    """Sets after how many minutes a delayed version is noticed (1 to 1440), how many versions of a hub may wait (1 to
    10000), and the passage size (100 to 1000 tokens) and overlap (0 to 500, smaller than the size).

    The passage size and overlap apply to versions indexed from now on: passages already made stay, and nothing is
    rebuilt.
    """
    await set_indexing_tuning(session, IndexingTuning(**payload.model_dump()), by=current_user)
    return IndexingSettingsPublic(**(await indexing_tuning(session)).__dict__)


@router.get("/admin/assistant", response_model=AssistantSettingsPublic)
async def read_assistant_settings(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> AssistantSettingsPublic:
    """What the assistant is given and waits for."""
    return AssistantSettingsPublic(**await ASSISTANT.get(session))


@router.put("/admin/assistant", response_model=AssistantSettingsPublic)
async def set_assistant_settings(
    payload: AssistantSettingsPublic,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> AssistantSettingsPublic:
    """Sets what the assistant is given and waits for, each within its bounds; it holds from the next question."""
    await ASSISTANT.set(session, payload.model_dump(), by=current_user)
    return AssistantSettingsPublic(**await ASSISTANT.get(session))


@router.get("/admin/usage-limits", response_model=UsageLimitsPublic)
async def read_usage_limits(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> UsageLimitsPublic:
    """The questions per minute, a person's daily token quota and a hub's daily token budget."""
    return UsageLimitsPublic(**await USAGE_LIMITS.get(session))


@router.put("/admin/usage-limits", response_model=UsageLimitsPublic)
async def set_usage_limits(
    payload: UsageLimitsPublic,
    current_user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> UsageLimitsPublic:
    """Sets the questions per minute, a person's daily token quota and a hub's daily token budget, each within its
    bounds; they hold from the next question."""
    await USAGE_LIMITS.set(session, payload.model_dump(), by=current_user)
    return UsageLimitsPublic(**await USAGE_LIMITS.get(session))


@router.get("/admin/lockout", response_model=LockoutPublic)
async def read_lockout(_: User = Depends(require_admin), session: AsyncSession = Depends(get_db)) -> LockoutPublic:
    """How many failed sign-ins in a row, inside which window, close sign-in for an address, for how long, and how
    many unlock links one lockout allows."""
    return LockoutPublic(**await LOCKOUT.get(session))


@router.put("/admin/lockout", response_model=LockoutPublic)
async def change_lockout(
    payload: LockoutPublic, current_user: User = Depends(require_admin), session: AsyncSession = Depends(get_db)
) -> LockoutPublic:
    """Sets the lockout: 3 to 20 failed sign-ins inside 1 to 1440 minutes close sign-in for 1 to 1440 minutes, with 1
    to 10 unlock links. A lockout already started keeps its end."""
    await LOCKOUT.set(session, payload.model_dump(), by=current_user)
    return LockoutPublic(**await LOCKOUT.get(session))


@router.get("/admin/password-rule", response_model=PasswordRulePublic)
async def read_password_rule(
    _: User = Depends(require_admin), session: AsyncSession = Depends(get_db)
) -> PasswordRulePublic:
    """The shortest and the longest password that may be set, in characters."""
    return PasswordRulePublic(**await PASSWORD_RULE.get(session))


@router.put("/admin/password-rule", response_model=PasswordRulePublic)
async def change_password_rule(
    payload: PasswordRulePublic, current_user: User = Depends(require_admin), session: AsyncSession = Depends(get_db)
) -> PasswordRulePublic:
    """Sets the shortest (8 to 64 characters) and the longest (64 to 1024) password that may be set. They apply when a
    password is set from now on: a password set before keeps signing in."""
    await PASSWORD_RULE.set(session, payload.model_dump(), by=current_user)
    return PasswordRulePublic(**await PASSWORD_RULE.get(session))


@router.get("/admin/request-limit", response_model=RequestLimitPublic)
async def read_request_limit(
    _: User = Depends(require_admin), session: AsyncSession = Depends(get_db)
) -> RequestLimitPublic:
    """How many requests one network address may send a minute."""
    return RequestLimitPublic(**await REQUEST_LIMIT.get(session))


@router.put("/admin/request-limit", response_model=RequestLimitPublic)
async def change_request_limit(
    payload: RequestLimitPublic, current_user: User = Depends(require_admin), session: AsyncSession = Depends(get_db)
) -> RequestLimitPublic:
    """Sets how many requests one network address may send a minute, 10 to 10000; it holds from the next request."""
    await REQUEST_LIMIT.set(session, payload.model_dump(), by=current_user)
    return RequestLimitPublic(**await REQUEST_LIMIT.get(session))


@router.get("/admin/link-interval", response_model=LinkIntervalPublic)
async def read_link_interval(
    _: User = Depends(require_admin), session: AsyncSession = Depends(get_db)
) -> LinkIntervalPublic:
    """The shortest time, in minutes, between two reset links or two unlock links emailed to one user."""
    return LinkIntervalPublic(**await LINK_INTERVAL.get(session))


@router.put("/admin/link-interval", response_model=LinkIntervalPublic)
async def change_link_interval(
    payload: LinkIntervalPublic, current_user: User = Depends(require_admin), session: AsyncSession = Depends(get_db)
) -> LinkIntervalPublic:
    """Sets the shortest time between two reset links or two unlock links emailed to one user, 1 to 60 minutes."""
    await LINK_INTERVAL.set(session, payload.model_dump(), by=current_user)
    return LinkIntervalPublic(**await LINK_INTERVAL.get(session))
