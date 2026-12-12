"""What the wiki does when it starts, after the configuration is loaded (FR-17, docs/adr/0017).

Every hub whose answering model is no longer in the configuration gets the installation's default, recorded for each
hub as done by the system. A hub, archived or not, indexed by an embedding model the configuration no longer registers,
the default's former one included, is without its embedding model: the wiki starts, logs a warning naming the model and
how many hubs it indexes, and the hub takes no question until the model is put back, its passages never rebuilt by
another model. Changing the default embedding model after deployment is not supported. The API and the worker both start
by calling `at_start` over the same database; the hubs are locked while replaced, so a hub is replaced and recorded
once.
"""

import logging
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from course_work import security_events
from course_work.data_keys import DataKeys
from course_work.database import upkeep
from course_work.security_events import EventType
from course_work.models import Hub

from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import (
    ANSWERING_MODEL,
    INSTALLATION_DEFAULT,
    Choice,
    ModelGiver,
    record_change,
)
from course_work.services.indexing import hurry_delayed_work
from course_work.services.switching_providers import give_the_default

logger = logging.getLogger(__name__)


async def at_start(sessions: async_sessionmaker, model_giver: ModelGiver, now: Callable[[], datetime]) -> None:
    """Give the installation's default answering model to every hub whose answering model `model_giver`'s
    configuration no longer registers, each a security event done by the system, and make delayed indexing work due.
    Logs a warning for each embedding model
    the configuration no longer registers that still indexes hubs, which are without their embedding model. With no
    model registered, no hub is changed: the wiki waits for a system administrator to register them."""
    await model_giver.refresh()
    async with sessions() as session:
        if not model_giver.providers:
            async with upkeep(session):
                await hurry_delayed_work(session, now())
            return
        indexing = await session.execute(
            select(Hub.embedding_provider, Hub.embedding_model, func.count())
            .where(Hub.embedding_model.is_not(None))
            .group_by(Hub.embedding_provider, Hub.embedding_model)
            .order_by(Hub.embedding_provider, Hub.embedding_model)
        )
        for provider, name, hubs in indexing:
            if not model_giver.is_registered(Choice(provider, name), Use.embedding):
                logger.warning(
                    'The embedding model "%s" of provider "%s" indexes %d hub%s and is not in the configuration of '
                    "providers: no question is taken in them until it is put back, their passages never rebuilt by "
                    "another model (docs/adr/0017).",
                    name,
                    provider,
                    hubs,
                    "s" if hubs > 1 else "",
                )
        # No one asks: the API does this as upkeep, the worker under its own account.
        async with upkeep(session):
            given_the_default = await give_the_default(
                session, lambda chosen: not model_giver.is_registered(chosen, Use.answering)
            )
            for hub_id, before in given_the_default:
                await record_change(session, hub_id, ANSWERING_MODEL, before, INSTALLATION_DEFAULT, by=None)
        await session.commit()
        # A restart may have put a missing model back: delayed work is tried again without waiting out its pause.
        async with upkeep(session):
            await hurry_delayed_work(session, now())


# One api starting at a time records the newest data key: two at once would both see it unrecorded.
_DATA_KEY_LOCK = text("SELECT pg_advisory_xact_lock(hashtext('wiki: data key added'))")


async def record_a_newer_data_key(sessions: async_sessionmaker, data_keys: DataKeys) -> None:
    """Record the security event "data key added", the operator's, when the newest of `data_keys` is newer than any
    recorded (ADR-0026). Only the api calls it, never the worker, so the event is recorded once."""
    async with sessions() as session:
        await session.execute(_DATA_KEY_LOCK)
        recorded = await session.scalar(text("SELECT wiki_newest_recorded_data_key()"))
        if recorded is None or data_keys.newest > recorded:
            await security_events.record(
                session, EventType.data_key_added, by_operator=True, details={"key_number": data_keys.newest}
            )
        await session.commit()
