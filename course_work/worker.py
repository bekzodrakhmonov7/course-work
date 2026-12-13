"""The indexing worker: the wiki's second process, beside the API (docs/adr/0013).

    uv run python -m course_work.worker

It takes the indexing work that saving a page or uploading an attachment writes
and does it, until it is stopped. Several may run at once over the same
database; none is needed for pages to be saved or files uploaded, only for them
to become current and searchable. Beside it, every hour, it removes the question
records whose time to be kept has passed.
"""

import asyncio
import logging
from datetime import UTC, datetime
from functools import partial

from course_work.services.indexing import IndexingWorker
from course_work.services.question_records import keep_removing


async def _run() -> None:
    # Imported here so that importing this module does not build the application's engine.
    from course_work.config import get_settings, warn_of_moved_settings
    from course_work.database import refuse_an_unbound_account, sessions_of
    from course_work.services.ai.model_giver import ModelGiver
    from course_work.services.ai.providers import refuse_tracing
    from course_work.services.at_start import at_start
    from course_work.services.search_index import DoclingExtractor, SearchIndex
    from course_work.services.storage import get_storage_service
    from course_work.settings_for_tests import settings_for_tests

    warn_of_moved_settings()
    # Without the data keys the worker does not start: it would meet data it cannot read (ADR-0026).
    data_keys = get_settings().required_data_keys()
    refuse_tracing()
    # A normal installation with a setting for tests only refuses to start here, naming it.
    for_tests = settings_for_tests(get_settings())

    # Under the worker's database account; the removal of expired records under the expirer's (docs/adr/0021).
    sessions, expirer_sessions = sessions_of("worker"), sessions_of("expirer")
    # The registry is read from the database, imported by the api on its first start (docs/adr/0027).
    model_giver = ModelGiver(sessions, data_keys=data_keys)
    search_index = SearchIndex(
        session_factory=sessions,
        extractor=DoclingExtractor(),
        model_giver=model_giver,
        storage=get_storage_service(),
        settings_for_tests=for_tests,
    )
    now = partial(datetime.now, UTC)
    worker = IndexingWorker(session_factory=sessions, search_index=search_index, now=now)
    try:
        for factory in (sessions, expirer_sessions):
            await refuse_an_unbound_account(factory)
        # As the API does when it starts; whichever starts second finds nothing left to replace.
        await at_start(sessions, model_giver, now)
        logging.getLogger(__name__).info("The worker is running: it waits for indexing work and logs only what it does.")
        await asyncio.gather(worker.run(), keep_removing(expirer_sessions, now))
    finally:
        for factory in (sessions, expirer_sessions):
            await factory.kw["bind"].dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
