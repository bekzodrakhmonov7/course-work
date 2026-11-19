"""The indexing worker: the wiki's second process, beside the API (docs/adr/0013).

    uv run python -m course_work.worker

It takes the indexing work that saving a page or uploading an attachment writes
and does it, until it is stopped. Several may run at once over the same
database; none is needed for pages to be saved or files uploaded, only for them
to become current and searchable.
"""

import asyncio
import logging
from datetime import UTC, datetime

from course_work.services.indexing import IndexingWorker


async def _run() -> None:
    # Imported here so that importing this module does not build the application's engine.
    from course_work.database import AsyncSessionLocal, engine
    from course_work.services.ai.model_giver import ModelGiver
    from course_work.services.ai.providers import installation_providers
    from course_work.services.maintenance import rebuild_hubs_under_maintenance
    from course_work.services.search_index import DoclingExtractor, SearchIndex
    from course_work.services.storage import get_storage_service

    model_giver = ModelGiver(installation_providers(), AsyncSessionLocal)
    search_index = SearchIndex(
        session_factory=AsyncSessionLocal,
        extractor=DoclingExtractor(),
        model_giver=model_giver,
        storage=get_storage_service(),
    )
    worker = IndexingWorker(
        session_factory=AsyncSessionLocal, search_index=search_index, now=lambda: datetime.now(UTC)
    )
    try:
        # Hubs left with passages by another model than their own, as after the migration to the hub's model policy.
        async with AsyncSessionLocal() as session:
            if hub_ids := await rebuild_hubs_under_maintenance(session, model_giver, datetime.now(UTC)):
                logging.getLogger(__name__).info("Indexing: rebuilding %d hubs under maintenance", len(hub_ids))
            await session.commit()
        await worker.run()
    finally:
        await engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
