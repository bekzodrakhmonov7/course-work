"""Print the names of the installation's default models, the answering one and the embedding one, a line each.

    uv run python -m course_work.default_models
    uv run python -m course_work.default_models --local-runtime http://ollama:11434

They are read from the configuration of providers (`WIKI_PROVIDERS_FILE`), as the wiki reads it, so what fetches the
local models (`make models`) keeps no list of its own. On a configuration the wiki would refuse to start with, the
reason is printed and no name.

With `--local-runtime` and the address of an Ollama, only the defaults of the provider that is that Ollama are
printed: the others cannot be fetched into it. Each of those is said on the error output, with its provider.
"""

import argparse
import sys

from course_work.services.ai.providers import PURPOSES, Provider, ProvidersRefused, default, installation_providers


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print the names of the installation's default models.")
    parser.add_argument("--local-runtime", metavar="ADDRESS", help="name only the defaults of the Ollama at ADDRESS")
    local_runtime = parser.parse_args(arguments).local_runtime
    try:
        providers = installation_providers()
    except ProvidersRefused as refused:
        print(refused, file=sys.stderr)
        return 1
    for purpose in PURPOSES:
        provider, model = default(providers, purpose)
        if local_runtime is None or _is_the_ollama_at(provider, local_runtime):
            print(model.name)
        else:
            print(
                f"The default {purpose} model {model.name} is not fetched: its provider {provider.name!r} "
                f"({provider.kind}, {provider.address}) is not the local runtime at {local_runtime}. "
                "Make the model available at that provider.",
                file=sys.stderr,
            )
    return 0


def _is_the_ollama_at(provider: Provider, address: str) -> bool:
    return provider.kind == "ollama" and (provider.address or "").rstrip("/") == address.rstrip("/")


if __name__ == "__main__":
    sys.exit(main())
