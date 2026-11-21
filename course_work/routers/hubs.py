import logging
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_current_user, get_db, get_hub_access, get_model_giver, get_now, require_admin
from course_work.hub_access import HubAccess
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import Choice, ModelGiver, ModelRefused, stored_choice, switched_off
from course_work.services.ai.providers import default
from course_work.services.indexing import write_rebuild_work
from course_work.services.maintenance import under_maintenance
from course_work.hub_administrators import (
    get_user_to_add_by_email,
    get_user_to_name_hub_administrator,
    give_hub_role,
    remove_member,
)
from course_work.models import Hub, HubMembership, HubRole, User
from course_work.schemas import (
    AnsweringModel,
    HubCreate,
    HubMemberPublic,
    HubMembershipAssign,
    HubModels,
    HubModelsChange,
    MaintenanceProgress,
    ModelChoice,
    RegisteredModel,
    HubPublic,
    HubRead,
    MyHubRoleResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/hubs", tags=["hubs"])


@router.post("", response_model=HubPublic, status_code=status.HTTP_201_CREATED)
async def create_hub(
    payload: HubCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> Hub:
    """Create a hub together with its first hub administrator.

    The creator becomes a member only by naming themselves.
    """
    hub_administrator = await get_user_to_name_hub_administrator(session, payload.hub_administrator_id)

    hub = Hub(name=payload.name, description=payload.description)
    session.add(hub)
    await session.flush()
    session.add(HubMembership(hub_id=hub.id, user_id=hub_administrator.id, role=HubRole.admin))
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
    """The hub, for every member: with whether it is under maintenance, so that the question box can say so."""
    hub = (await hub_access.read(hub_id)).hub
    return HubRead(
        **HubPublic.model_validate(hub).model_dump(), under_maintenance=await hub_access.is_under_maintenance(hub.id)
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
    """The hub's model policy and models, the models it may choose among, and how far the rebuild of a hub under
    maintenance has come: for its hub administrators, archived hub or not."""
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
    now: Callable[[], datetime] = Depends(get_now),
) -> HubModels:
    """Change the hub's model policy, its answering model or its embedding model: a hub administrator, in a hub that
    is not archived. A model the policy does not permit, or not registered for the use, is refused with 400. A change
    of the answering model takes effect with the next question and the next scan, and an answer that is arriving finishes. A change of the embedding model, by choosing another or by
    returning to "local only" from a cloud one, writes rebuild work for every current version of the hub, which puts
    it under maintenance, in the same act; so does another one chosen during the maintenance. Only a setting whose
    stored value the change changed is recorded, once it is committed; a refused or failed change records nothing."""
    hub = (await hub_access.attend_to(hub_id)).hub
    # Locked before the switched-off providers are read: a provider switched off meanwhile resets the hub after this
    # change is committed, or is read here and refused.
    await session.refresh(hub, with_for_update=True)
    off = await switched_off(session)
    embedding = model_giver.chosen(hub, Use.embedding)
    before = _stored_settings(hub)
    try:
        if payload.policy is not None:
            model_giver.set_policy(hub, payload.policy)
        if payload.answering_model == "installation_default":
            model_giver.choose(hub, Use.answering, None, off)
        elif payload.answering_model is not None:
            chosen = payload.answering_model
            model_giver.choose(hub, Use.answering, Choice(chosen.provider, chosen.name), off)
        if (chosen := payload.embedding_model) is not None:
            model_giver.choose(hub, Use.embedding, Choice(chosen.provider, chosen.name), off)
    except ModelRefused as refused:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(refused)) from refused
    if model_giver.chosen(hub, Use.embedding) != embedding:
        # The hub's row first: a worker making passages by the old model holds it until they are committed, and the
        # versions read after it include whatever that worker made current.
        await session.flush()
        await write_rebuild_work(session, now(), hub_id)
    models = await _hub_models(session, hub, model_giver)
    after = _stored_settings(hub)
    by, at = current_user.email, now().isoformat()  # read before the commit
    await session.commit()
    # A security event for each stored value the change changed, written once the change is committed, as the others
    # are until the wiki keeps a record of them (SR-14).
    for setting in after:
        if before[setting] == after[setting]:
            continue
        change = {"hub_id": str(hub_id), "setting": setting, "before": before[setting], "after": after[setting]}
        logger.warning(
            "Model settings of hub %s: %s changed from %s to %s by %r at %s",
            *change.values(),
            by,
            at,
            extra={"model_change": {**change, "by": by, "at": at}},
        )
    return models


def _stored_settings(hub: Hub) -> dict[str, str]:
    """The hub's model settings as its row stores them, each named for the record of a change: a model by provider
    and name, or "installation_default" where the row names none."""

    def stored(use: Use) -> str:
        choice = stored_choice(hub, use)
        return "installation_default" if choice is None else f"{choice.provider}/{choice.name}"

    return {
        "policy": hub.model_policy.value,
        "answering_model": stored(Use.answering),
        "embedding_model": stored(Use.embedding),
    }


async def _hub_models(session: AsyncSession, hub: Hub, model_giver: ModelGiver) -> HubModels:
    """The hub's model policy and models as its hub administrator reads them."""

    def named(use: Use) -> ModelChoice:
        return ModelChoice(**model_giver.chosen(hub, use)._asdict())

    maintenance = (await under_maintenance(session, model_giver, [hub.id])).get(hub.id)
    default_answering = default(model_giver.providers, "answering")
    return HubModels(
        policy=hub.model_policy,
        answering_model=AnsweringModel(
            **named(Use.answering).model_dump(), installation_default=stored_choice(hub, Use.answering) is None
        ),
        default_answering_model=ModelChoice(provider=default_answering[0].name, name=default_answering[1].name),
        embedding_model=named(Use.embedding),
        models=[
            RegisteredModel(provider=p.name, name=m.name, purpose=m.purpose, location=p.location)
            for p, m in model_giver.choosable(hub.model_policy, await switched_off(session))
        ],
        maintenance=maintenance and MaintenanceProgress(rebuilt=maintenance.rebuilt, left=maintenance.left),
    )


@router.post("/{hub_id}/members", response_model=HubMemberPublic)
async def assign_hub_member(
    hub_id: UUID,
    payload: HubMembershipAssign,
    session: AsyncSession = Depends(get_db),
    hub_access: HubAccess = Depends(get_hub_access),
) -> HubMemberPublic:
    """Give a hub role to a user: a new member by exact email address, or anyone by user id.

    A hub administrator needs no list of users to add a member (ADR 0008).
    """
    await hub_access.administer(hub_id)
    if payload.email is not None:
        user = await get_user_to_add_by_email(session, payload.email)
    else:
        user = await session.get(User, payload.user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return HubMemberPublic.of(await give_hub_role(session, hub_id, user.id, payload.role), user)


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
    remover_id = current_user.id  # read before the commit expires the loaded user
    await remove_member(session, hub_id, user_id)
    # A warning, as the start of a lockout is: the application sets up no logging, so INFO is never written.
    logger.warning("Member removed: user %s from hub %s by user %s", user_id, hub_id, remover_id)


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
