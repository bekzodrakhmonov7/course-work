"""Print the names of the installation's default models, the answering one and the embedding one, a line each.

    uv run python -m course_work.default_models

They are read from the configuration of providers (`WIKI_PROVIDERS_FILE`), as the wiki reads it, so what fetches the
local models (`make models`) keeps no list of its own. On a configuration the wiki would refuse to start with, the
reason is printed and no name.
"""

import sys

from course_work.services.ai.providers import PURPOSES, ProvidersRefused, default, installation_providers


def main() -> int:
    try:
        providers = installation_providers()
    except ProvidersRefused as refused:
        print(refused, file=sys.stderr)
        return 1
    for purpose in PURPOSES:
        print(default(providers, purpose)[1].name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
