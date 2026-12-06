"""The API's OpenAPI document as the frontend's types are generated from (docs/adr/0025).

`python -m course_work.openapi_document` writes it to `frontend/lib/api/openapi.json`, which is kept in the repository;
the frontend's `npm run api:types` runs this and then generates `schema.gen.ts` from it. The document is built from
the routes alone: no database, provider or running server is asked.
"""

import base64
import json
import os
from pathlib import Path

ROOT = Path(__file__).parents[1]
SNAPSHOT = ROOT / "frontend" / "lib" / "api" / "openapi.json"


def document() -> dict:
    """The document of the API as it is built now. Its settings must be given, as for any start of the API."""
    from course_work.main import create_app

    return create_app().openapi()


def as_text(document: dict) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    # Settings the document does not depend on, but without which the API does not build; given ones win.
    os.environ.setdefault("WIKI_DATA_KEYS", "1 " + base64.b64encode(os.urandom(32)).decode())
    os.environ.setdefault("WIKI_PUBLIC_URL", "https://wiki.example.test")
    os.environ.setdefault("WIKI_PROVIDERS_FILE", str(ROOT / "providers.example.toml"))
    SNAPSHOT.write_text(as_text(document()), encoding="utf-8", newline="\n")
    print(f"Wrote {SNAPSHOT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
