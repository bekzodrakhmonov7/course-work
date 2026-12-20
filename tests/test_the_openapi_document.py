"""The API's OpenAPI 3 document is published in every installation, not only in development, under the API's normal
access rules: a signed-in person reads it, a client that is not signed in is refused (NFR-08). It names the version of
the wiki."""

import tomllib
from pathlib import Path

import pytest
from openapi_spec_validator import validate

from course_work.config import get_settings
from course_work.openapi_document import SNAPSHOT, as_text, document
from tests.api import add_user, signed_in, wiki_client


@pytest.fixture
async def production(sessions, monkeypatch):
    """The wiki as a production installation builds it."""
    monkeypatch.setenv("WIKI_ENVIRONMENT", "production")
    # A production installation does not start without its malware scanner (docs/adr/0031); none is asked here.
    monkeypatch.setenv("WIKI_MALWARE_SCANNER", "clamav:3310")
    get_settings.cache_clear()
    try:
        async with wiki_client(sessions) as client:
            yield client
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


async def test_a_production_installation_serves_a_valid_openapi_3_document_with_a_version(production):
    headers = await signed_in(production, await add_user(production, "reader@example.com"))

    response = await production.get("/openapi.json", headers=headers)

    assert response.status_code == 200, response.text
    document = response.json()
    validate(document)
    assert document["openapi"].startswith("3.")
    # The version of the wiki, as its project file names it.
    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8"))
    assert document["info"]["version"] == project["project"]["version"]
    assert "/auth/token" in document["paths"]


async def test_a_client_that_is_not_signed_in_is_refused_the_document(production):
    assert (await production.get("/openapi.json")).status_code == 401


def test_the_frontends_copy_of_the_document_is_the_document_now():
    """The frontend's types are generated from a copy of the document kept in the repository (docs/adr/0025): a change
    of the API that would leave them behind fails here until the copy is written again."""
    assert SNAPSHOT.read_text(encoding="utf-8") == as_text(document()), (
        "The API has changed since frontend/lib/api/openapi.json was written: run `npm run api:types` in frontend/."
    )
