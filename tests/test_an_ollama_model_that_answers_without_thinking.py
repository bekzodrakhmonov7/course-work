"""An Ollama answering model registered as no_thinking is asked to answer at once, without reasoning first (Ollama's
`think: false`), answering and scanning alike; any other model is left as its runtime has it (providers.example.toml)."""

from course_work.services.ai.factory import Use, build_client
from course_work.services.ai.providers import load_providers
from tests.fakes import TEI_PROVIDERS

REGISTRY = """
[[providers]]
name = "ollama"
kind = "ollama"
address = "http://127.0.0.1:11434"
location = "on_premises"
models = [
    { name = "qwen3:8b", purpose = "answering", default = true, no_thinking = true },
    { name = "qwen3:4b-instruct", purpose = "answering" },
    { name = "bge-m3", purpose = "embedding", dimensions = 1024, default = true },
]
"""


def _ollama(tmp_path):
    path = tmp_path / "providers.toml"
    path.write_text(REGISTRY + TEI_PROVIDERS, encoding="utf-8")
    [provider] = [p for p in load_providers(path) if p.kind == "ollama"]
    return provider


def test_a_model_registered_as_no_thinking_is_asked_not_to_reason(tmp_path):
    provider = _ollama(tmp_path)
    assert provider.models[0].no_thinking is True
    assert build_client.__wrapped__(provider, "qwen3:8b", Use.answering).reasoning is False


def test_a_model_not_so_registered_is_left_as_its_runtime_has_it(tmp_path):
    provider = _ollama(tmp_path)
    assert provider.models[1].no_thinking is False
    assert build_client.__wrapped__(provider, "qwen3:4b-instruct", Use.answering).reasoning is None
