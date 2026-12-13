"""A run with a rebuild of the search index counts the versions the rebuild failed for (spec: complex questions,
"The run as one command on Linux"): the statement the harness gives to psql before the start of a rebuild and once its
work is done, run here on the wiki's own tables. The rebuild is asked for over HTTP (`/admin/reindex`) and read in the
indexing overview (`/admin/indexing`), as the harness does; the worker is stepped by the test.
"""

from sqlalchemy import text

from evaluation.harness import search_index_rebuild
from tests.api import WikiClient, add_first_system_administrator, auth_header, login, run_the_worker, wiki_client
from tests.fakes import FakeExtractor
from tests.hubs import create_hub
from tests.pages import create_page


async def failed_rebuilds(client: WikiClient) -> int:
    async with client.sessions() as session:
        return (await session.execute(text(search_index_rebuild.FAILED))).scalar_one()


async def test_the_harness_counts_a_rebuild_that_failed_for_the_last_version_left_which_the_overview_does_not_show(
    sessions,
):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        await add_first_system_administrator(client, "admin@example.com")
        token = await login(client, "admin@example.com")
        tea = (await create_hub(client, token, "Tea"))["id"]
        for content in ("oolong", "sencha"):
            await create_page(client, token, tea, content.title(), content=content)
        await run_the_worker(client)
        before = await failed_rebuilds(client)
        started = await client.post("/admin/reindex", headers=auth_header(token))
        assert started.status_code == 202, started.text

        # Every version but the last is rebuilt; the text of the last cannot be read now, and its rebuild fails.
        for _ in range(started.json()["versions"] - 1):
            assert await client.worker.step() is not None
        extractor.fail = True
        await run_the_worker(client)

        # The overview shows no hub with a rebuild, as after a rebuild that failed for no version.
        overview = await client.get("/admin/indexing", headers=auth_header(token))
        assert [hub["rebuild"] for hub in overview.json()["hubs"]] == [None] * len(overview.json()["hubs"])
        # The versions rebuilt are not counted, the one that failed is.
        assert started.json()["versions"] >= 2
        assert (before, await failed_rebuilds(client)) == (0, 1)
