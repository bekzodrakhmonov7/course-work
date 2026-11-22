from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.deps import get_current_user, get_db, get_hub_access, get_model_giver, require_admin
from course_work.hub_access import HubAccess
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import (
    ANSWERING_MODEL,
    INSTALLATION_DEFAULT,
    Choice,
    ModelGiver,
    ModelRefused,
    default_choice,
    record_change,
    stored_choice,
    stored_name,
    switched_off,
)
from course_work.hub_administrators import (
    get_user_to_add,
    get_user_to_add_by_email,
    get_user_to_name_hub_administrator,
    give_hub_role,
    remove_member,
)
from course_work.models import Hub, HubMembership, HubRole, User
from course_work.security_events import EventType, ObjectType
from course_work.schemas import (
    AnsweringModel,
    HubCreate,
    HubMemberPublic,
    HubMembershipAssign,
    HubModels,
    HubModelsChange,
    ModelChoice,
    RegisteredModel,
    HubPublic,
    HubRead,
    MyHubRoleResponse,
)


router = APIRouter(prefix="/hubs", tags=["hubs"])


@router.post("", response_model=HubPublic, status_code=status.HTTP_201_CREATED)
async def create_hub(
    payload: HubCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
    model_giver: ModelGiver = Depends(get_model_giver),
) -> Hub:
    """Create a hub together with its first hub administrator, with its model policy and embedding model, which
    nothing changes afterwards (docs/adr/0017). An embedding model the policy does not permit, or not registered for
    embedding, is refused with 400. The creation is recorded once it is committed.

    The creator becomes a member only by naming themselves.
    """
    hub_administrator = await get_user_to_name_hub_administrator(session, payload.hub_administrator_id)

    hub = Hub(name=payload.name, description=payload.description)
    embedding = payload.embedding_model and Choice(payload.embedding_model.provider, payload.embedding_model.name)
    try:
        model_giver.set_at_creation(hub, payload.policy, embedding, await switched_off(session))
    except ModelRefused as refused:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(refused)) from refused
    session.add(hub)
    await session.flush()
    session.add(
        HubMembership(hub_id=hub.id, user_id=hub_administrator.id, role=HubRole.admin, granted_by=current_user.id)
    )
    # Security events, kept with the creation (SR-14).
    await security_events.record(
        session,
        EventType.hub_created,
        actor=current_user,
        target=(ObjectType.hub, hub.id),
        hub=hub,
        details={"policy": hub.model_policy, "embedding_model": stored_name(hub, Use.embedding)},
    )
    await security_events.record(
        session,
        EventType.hub_role_given,
        actor=current_user,
        target=(ObjectType.user, hub_administrator.id),
        hub=hub,
        details={"role": HubRole.admin, "by_system_administrator": True},
    )
    await session.commit()
    await session.refresh(hub)
    return hub


@router.get("", response_model=list[HubPublic])
async def list_hubs(
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Hub]:
    """The hubs the caller is a member of, whatever their global role."""
    result = await session.scalars(
        select(Hub)
        .join(HubMembership, HubMembership.hub_id == Hub.id)
        .where(HubMembership.user_id == current_user.id)
        .order_by(Hub.created_at.desc())
    )
    return list(result)


@router.get("/{hub_id}", response_model=HubRead)
async def read_hub(
    hub_id: UUID,
    hub_access: HubAccess = Depends(get_hub_access),
) -> HubRead:
    """The hub, for every member: with whether it is without its embedding model, so that the question box can say
    so, and its model policy, so that every member knows whether its questions may leave the organisation (FR-18)."""
    hub = (await hub_access.read(hub_id)).hub
    return HubRead(
        **HubPublic.model_validate(hub).model_dump(),
        without_embedding_model=await hub_access.is_without_embedding_model(hub.id),
        policy=hub.model_policy,
    )


@router.get("/{hub_id}/my-role", response_model=MyHubRoleResponse)
async def my_hub_role(
    hub_id: UUID,
    hub_access: HubAccess = Depends(get_hub_access),
) -> dict:
    return {"role": (await hub_access.read(hub_id)).hub_role}


@router.get("/{hub_id}/models", response_model=HubModels)
async def read_hub_models(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    hub_access: HubAccess = Depends(get_hub_access),
    model_giver: ModelGiver = Depends(get_model_giver),
) -> HubModels:
    """The hub's model policy and models and the answering models it may choose among: for its hub administrators,
    archived hub or not."""
    hub = (await hub_access.administer(hub_id)).hub
    return await _hub_models(session, hub, model_giver)


@router.patch("/{hub_id}/models", response_model=HubModels)
async def change_hub_models(
    hub_id: UUID,
    payload: HubModelsChange,
    session: AsyncSession = Depends(get_db),
    hub_access: HubAccess = Depends(get_hub_access),
    model_giver: ModelGiver = Depends(get_model_giver),
    current_user: User = Depends(get_current_user),
) -> HubModels:
    """Change the hub's answering model: a hub administrator, in a hub that is not archived. A model the policy does
    not permit, or not registered for answering, is refused with 400. The change takes effect with the next question
    and the next scan, and an answer that is arriving finishes. The policy and the embedding model are set when the
    hub is created and never changed: either is refused with 422 (`HubModelsChange`). The change is recorded only when
    it changed the stored value, once it is committed; a refused or failed change records nothing."""
    hub = (await hub_access.attend_to(hub_id)).hub
    # Locked before the switched-off providers are read: a provider switched off meanwhile resets the hub after this
    # change is committed, or is read here and refused.
    await session.refresh(hub, with_for_update=True)
    off = await switched_off(session)
    before = stored_name(hub, Use.answering)
    try:
        if payload.answering_model == INSTALLATION_DEFAULT:
            model_giver.choose(hub, None, off)
        elif (chosen := payload.answering_model) is not None:
            model_giver.choose(hub, Choice(chosen.provider, chosen.name), off)
    except ModelRefused as refused:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(refused)) from refused
    models = await _hub_models(session, hub, model_giver)
    after = stored_name(hub, Use.answering)
    # A security event when the change changed the stored value, kept with the change.
    if before != after:
        await record_change(session, hub_id, ANSWERING_MODEL, before, after, by=current_user)
    await session.commit()
    return models


async def _hub_models(session: AsyncSession, hub: Hub, model_giver: ModelGiver) -> HubModels:
    """The hub's model policy and models as its hub administrator reads them."""

    def named(use: Use) -> ModelChoice:
        return ModelChoice(**model_giver.chosen(hub, use)._asdict())

    return HubModels(
        policy=hub.model_policy,
        answering_model=AnsweringModel(
            **named(Use.answering).model_dump(), installation_default=stored_choice(hub, Use.answering) is None
        ),
        default_answering_model=ModelChoice(**default_choice(model_giver.providers, Use.answering)._asdict()),
        embedding_model=named(Use.embedding),
        models=[
            RegisteredModel(provider=p.name, name=m.name, purpose=m.purpose, location=p.location)
            for p, m in model_giver.choosable(hub.model_policy, await switched_off(session))
            if m.purpose == "answering"
        ],
    )


@router.post("/{hub_id}/members", response_model=HubMemberPublic)
async def assign_hub_member(
    hub_id: UUID,
    payload: HubMembershipAssign,
    session: AsyncSession = Depends(get_db),
    hub_access: HubAccess = Depends(get_hub_access),
    current_user: User = Depends(get_current_user),
) -> HubMemberPublic:
    """Give a hub role to a user who is not deactivated: a new member by exact email address, or anyone by user id.

    A hub administrator needs no list of users to add a member (ADR 0008).
    """
    await hub_access.administer(hub_id)
    if payload.email is not None:
        user = await get_user_to_add_by_email(session, payload.email)
    else:
        user = await get_user_to_add(session, payload.user_id)
    return HubMemberPublic.of(await give_hub_role(session, hub_id, user.id, payload.role, by=current_user), user)


@router.delete("/{hub_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_hub_member(
    hub_id: UUID,
    user_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    hub_access: HubAccess = Depends(get_hub_access),
) -> None:
    """Remove a member from the hub, the caller themselves included: the access ends, nothing is erased."""
    await hub_access.administer(hub_id)
    await remove_member(session, hub_id, user_id, by=current_user)


@router.get("/{hub_id}/members", response_model=list[HubMemberPublic])
async def list_hub_members(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    hub_access: HubAccess = Depends(get_hub_access),
) -> list[HubMemberPublic]:
    """The hub's members with their names and email addresses, for its hub administrators."""
    await hub_access.administer(hub_id)
    rows = await session.execute(
        select(HubMembership, User)
        .join(User, User.id == HubMembership.user_id)
        .where(HubMembership.hub_id == hub_id)
        .order_by(HubMembership.created_at.desc())
    )
    return [HubMemberPublic.of(membership, user) for membership, user in rows]
