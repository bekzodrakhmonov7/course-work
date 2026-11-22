"""What the wiki does when it starts, after the configuration is loaded (FR-17, docs/adr/0017).

Every hub whose answering model is no longer in the configuration gets the installation's default, recorded for each
hub as done by the system. The wiki refuses to start while a hub, archived or not, is indexed by an embedding model the
configuration no longer registers, the default's former one included: its passages are never rebuilt by another
model, so the model is put back. Changing the default embedding model after deployment is not supported. The API and the worker both start by calling
`at_start` over the same database; the hubs are locked while replaced, so a hub is replaced and recorded once.
"""

from collections.abc import Callable
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from course_work.models import Hub

from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import (
    ANSWERING_MODEL,
    INSTALLATION_DEFAULT,
    Choice,
    ModelGiver,
    record_change,
)
from course_work.services.ai.providers import ProvidersRefused
from course_work.services.switching_providers import give_the_default


async def at_start(sessions: async_sessionmaker, model_giver: ModelGiver, now: Callable[[], datetime]) -> None:
    """Give the installation's default answering model to every hub whose answering model `model_giver`'s
    configuration no longer registers, each a security event done by the system. Raises `ProvidersRefused`, changing
    nothing, while a hub is indexed by an embedding model the configuration no longer registers."""
    async with sessions() as session:
        indexing = await session.execute(
            select(Hub.embedding_provider, Hub.embedding_model, func.count())
            .where(Hub.embedding_model.is_not(None))
            .group_by(Hub.embedding_provider, Hub.embedding_model)
            .order_by(Hub.embedding_provider, Hub.embedding_model)
        )
        for provider, name, hubs in indexing:
            if not model_giver.is_registered(Choice(provider, name), Use.embedding):
                raise ProvidersRefused(
                    f'The embedding model "{name}" of provider "{provider}" indexes {hubs} hub{"s" if hubs > 1 else ""} '
                    "and is not in the configuration of providers; a hub's passages are never rebuilt by another "
                    "model, so put it back (docs/adr/0017)."
                )
        given_the_default = await give_the_default(
            session, lambda chosen: not model_giver.is_registered(chosen, Use.answering)
        )
        for hub_id, before in given_the_default:
            await record_change(session, hub_id, ANSWERING_MODEL, before, INSTALLATION_DEFAULT, by=None)
        await session.commit()
