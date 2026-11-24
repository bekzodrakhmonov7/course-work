"""The command that names the installation's default models, which `make models` fetches into the local runtime
(SR-08): the names come from the configuration of providers, so the models fetched are the ones the wiki asks."""

from pathlib import Path

import pytest

from course_work import default_models as command
from course_work.config import get_settings

PROVIDERS = """
[[providers]]
name = "ollama"
kind = "ollama"
address = "http://ollama:11434"
location = "on_premises"
models = [
    { name = "qwen3:4b", purpose = "answering" },
    { name = "gemma3:12b", purpose = "answering", default = true },
    { name = "bge-m3", purpose = "embedding", dimensions = 1024, default = true },
]

[[providers]]
name = "openai"
kind = "openai"
address = "https://api.openai.com/v1"
location = "cloud"
agreement = "DPA-2026-001"
models = [
    { name = "gpt-4o-mini", purpose = "answering" },
    { name = "text-embedding-3-small", purpose = "embedding", dimensions = 1024 },
]
"""


@pytest.fixture
def configured(monkeypatch, tmp_path):
    """Points the installation at the providers written to a configuration file."""

    def write(providers: str) -> Path:
        path = tmp_path / "providers.toml"
        path.write_text(providers, encoding="utf-8")
        monkeypatch.setenv("WIKI_PROVIDERS_FILE", str(path))
        get_settings.cache_clear()
        return path

    yield write
    monkeypatch.undo()
    get_settings.cache_clear()


def test_the_command_prints_the_default_answering_and_embedding_models_and_no_other(configured, capsys):
    configured(PROVIDERS)

    assert command.main() == 0

    assert capsys.readouterr().out.split() == ["gemma3:12b", "bge-m3"]


def test_the_command_fails_and_prints_no_model_when_the_wiki_would_refuse_the_providers(configured, capsys):
    configured(PROVIDERS.replace(", default = true", ""))

    assert command.main() == 1

    printed = capsys.readouterr()
    assert printed.out == ""
    assert "No on-premises default" in printed.err
