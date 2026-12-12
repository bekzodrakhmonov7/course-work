"""A system administrator names the installation's default answering and embedding model and sets the relevance and
checking limits (FR-17, docs/adr/0027, GLOSSARY "Installation's default").

A hub whose row names no answering model follows the default, so a new default answers its next question; a hub that
chose one by name keeps it. Every hub keeps the embedding model it was created with: in the act that names a new
default embedding model, a hub whose row names none is first given the former default by name, so nothing is rebuilt
and only hubs created afterwards start with the new one. A default is an on-premises model of its purpose. The
reranking and checking models are the operator's; only their limits, numbers from 0 to 1, are set here. Each change is
a security event naming the old and new value.
"""

from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.models import Hub, RegisteredModel, RegisteredProvider, User
from course_work.security_events import EventType, ObjectType

from . import registry
from .factory import Use
from .model_giver import (
    EMBEDDING_MODEL,
    INSTALLATION_DEFAULT,
    Choice,
    record_change,
    store_choice,
    stored_choice,
    stored_name,
)
from .providers import Purpose

DefaultPurpose = Literal["answering", "embedding"]
# Which limit, and the purpose of the model that holds it.
LimitName = Literal["relevance", "checking"]
LIMIT_OF: dict[LimitName, Purpose] = {"relevance": "reranking", "checking": "verification"}


class DefaultRefused(Exception):
    """The model named is not an on-premises model of the purpose, or no model holds the limit. `str()` says why."""


async def name_default(session: AsyncSession, purpose: DefaultPurpose, choice: Choice, *, by: User) -> None:
    """Make the registered model `choice` the installation's default `purpose` model; `DefaultRefused` unless it is an
    on-premises model of that purpose. For embedding, the hubs that named no embedding model keep the former default
    by name. A security event. Committed by the caller."""
    providers = await registry.read(session)
    found = next(
        (
            (provider, model)
            for provider in providers
            for model in provider.models
            if (provider.name, model.name) == choice and model.purpose == purpose
        ),
        None,
    )
    if found is None:
        raise DefaultRefused(f'"{choice.name}" of provider "{choice.provider}" is not a registered {purpose} model.')
    if found[0].location != "on_premises":
        raise DefaultRefused(
            f'The default {purpose} model must be at an on-premises provider; "{choice.name}" of provider '
            f'"{choice.provider}" is at a cloud provider.'
        )
    former = next(
        (Choice(p.name, m.name) for p in providers for m in p.models if m.purpose == purpose and m.default), None
    )
    if former == choice:
        return
    pinned = 0
    if purpose == "embedding" and former is not None:
        for hub in await session.scalars(select(Hub).order_by(Hub.id).with_for_update()):
            if stored_choice(hub, Use.embedding) is None:
                store_choice(hub, Use.embedding, former)
                await record_change(
                    session, hub.id, EMBEDDING_MODEL, INSTALLATION_DEFAULT, stored_name(hub, Use.embedding), by=by
                )
                pinned += 1
    # One default per purpose: the former is unmarked before the new one is marked.
    await session.execute(
        update(RegisteredModel).where(RegisteredModel.purpose == purpose).values(is_default=False)
    )
    await session.execute(
        update(RegisteredModel)
        .where(
            RegisteredModel.purpose == purpose,
            RegisteredModel.name == choice.name,
            RegisteredModel.provider_id
            == select(RegisteredProvider.id).where(RegisteredProvider.name == choice.provider).scalar_subquery(),
        )
        .values(is_default=True)
    )
    await security_events.record(
        session,
        EventType.default_model_set,
        actor=by,
        target=(ObjectType.provider, choice.provider),
        details={
            "purpose": purpose,
            "model_before": None if former is None else f"{former.provider}/{former.name}",
            "model_after": f"{choice.provider}/{choice.name}",
            "hubs_pinned": pinned if purpose == "embedding" else None,
        },
    )


async def set_limit(session: AsyncSession, which: LimitName, limit: float, *, by: User) -> None:
    """Set the relevance or checking limit, `limit` from 0 to 1, on the installation's reranking or checking model;
    `DefaultRefused` while none is registered. A security event. Committed by the caller."""
    purpose = LIMIT_OF[which]
    row = await session.scalar(
        select(RegisteredModel).where(RegisteredModel.purpose == purpose, RegisteredModel.is_default).with_for_update()
    )
    if row is None:
        raise DefaultRefused(f"No {purpose} model is registered to hold the {which} limit.")
    before, row.score_limit = row.score_limit, float(limit)
    provider = await session.get(RegisteredProvider, row.provider_id)
    await security_events.record(
        session,
        EventType.model_limit_set,
        actor=by,
        target=(ObjectType.provider, provider.name),
        details={"limit": which, "limit_before": before, "limit_after": float(limit)},
    )
