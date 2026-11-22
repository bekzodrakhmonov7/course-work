"""What the wiki does when it starts, after the configuration is loaded (FR-17, docs/adr/0017).

Every hub whose answering model is no longer in the configuration gets the installation's default, recorded for each
hub as done by the system. A hub whose embedding model is no longer in it is left as it is: it is without its embedding
model until the model is back, and is never rebuilt by another. The API and the worker both start by calling
`at_start` over the same database; the hubs are locked while replaced, so a hub is replaced and recorded once.
"""

from collections.abc import Callable
from datetime import datetime

from sqlalchemy.ext.asyncio import async_sessionmaker

from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ANSWERING_MODEL, INSTALLATION_DEFAULT, ModelGiver, record_change
from course_work.services.switching_providers import give_the_default


async def at_start(sessions: async_sessionmaker, model_giver: ModelGiver, now: Callable[[], datetime]) -> None:
    """Give the installation's default answering model to every hub whose answering model `model_giver`'s
    configuration no longer registers, each a security event done by the system."""
    async with sessions() as session:
        given_the_default = await give_the_default(
            session, lambda chosen: not model_giver.is_registered(chosen, Use.answering)
        )
        for hub_id, before in given_the_default:
            await record_change(session, hub_id, ANSWERING_MODEL, before, INSTALLATION_DEFAULT, by=None)
        await session.commit()
