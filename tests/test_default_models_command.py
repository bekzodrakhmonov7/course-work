"""The command that names the installation's default models, which `make models` fetches into the local runtime
(SR-08): the names come from the configuration of providers, so the models fetched are the ones the wiki asks."""

from pathlib import Path

import pytest

from course_work import default_models as command
from course_work.config import get_settings
from tests.fakes import TEI_PROVIDERS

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
""" + TEI_PROVIDERS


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

    assert command.main([]) == 0

    assert capsys.readouterr().out.split() == ["gemma3:12b", "bge-m3"]


def test_the_command_fails_and_prints_no_model_when_the_wiki_would_refuse_the_providers(configured, capsys):
    configured(PROVIDERS.replace(", default = true", ""))

    assert command.main([]) == 1

    printed = capsys.readouterr()
    assert printed.out == ""
    assert "No on-premises default" in printed.err


def test_only_the_defaults_of_the_local_runtime_are_named_for_fetching_and_the_others_are_said(configured, capsys):
    # The embedding default stays the local runtime's; the answering default is another on-premises server's.
    configured(
        PROVIDERS.replace(', purpose = "answering", default = true', ', purpose = "answering"')
        + """
[[providers]]
name = "the GPU server"
kind = "openai"
address = "http://gpu.example.internal:8000/v1"
location = "on_premises"
models = [{ name = "served-model", purpose = "answering", default = true }]
"""
    )

    assert command.main(["--local-runtime", "http://ollama:11434/"]) == 0

    printed = capsys.readouterr()
    assert printed.out.split() == ["bge-m3"]
    assert "served-model" in printed.err
    assert "the GPU server" in printed.err
    assert "http://gpu.example.internal:8000/v1" in printed.err
    assert "not fetched" in printed.err


def test_an_ollama_at_another_address_is_not_the_local_runtime(configured, capsys):
    configured(PROVIDERS.replace("http://ollama:11434", "http://ollama.example.internal:11434"))

    assert command.main(["--local-runtime", "http://ollama:11434"]) == 0

    printed = capsys.readouterr()
    assert printed.out == ""
    assert "gemma3:12b" in printed.err and "bge-m3" in printed.err


def test_with_the_local_runtime_named_its_defaults_are_printed_and_nothing_is_said(configured, capsys):
    configured(PROVIDERS)

    assert command.main(["--local-runtime", "http://ollama:11434"]) == 0

    printed = capsys.readouterr()
    assert printed.out.split() == ["gemma3:12b", "bge-m3"]
    assert printed.err == ""
