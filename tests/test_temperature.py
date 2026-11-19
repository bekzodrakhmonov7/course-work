"""The answering model runs at temperature 0 whatever its provider, as the content scan's model does, so the same question
over the same sources is answered the same way. WIKI_AI_LLM_TAKES_NO_TEMPERATURE says the model refuses a request that
names one; then neither model is given any. The wiki does not guess it from the model's name."""

import pytest

from course_work.config import get_settings
from course_work.services.ai.factory import get_llm, get_scan_model

PROVIDERS = ["openai", "anthropic", "google", "ollama"]


@pytest.fixture
def installation(monkeypatch):
    """Configure the installation's models as `.env` does."""

    def configure(provider: str = "openai", model: str = "o3-mini", takes_no_temperature: str | None = None) -> None:
        monkeypatch.setenv("WIKI_AI_LLM_PROVIDER", provider)
        monkeypatch.setenv("WIKI_AI_LLM_MODEL", model)
        monkeypatch.setenv("WIKI_AI_LLM_API_KEY", "sk-test")
        monkeypatch.delenv("WIKI_AI_SCAN_MODEL", raising=False)
        if takes_no_temperature is None:
            monkeypatch.delenv("WIKI_AI_LLM_TAKES_NO_TEMPERATURE", raising=False)
        else:
            monkeypatch.setenv("WIKI_AI_LLM_TAKES_NO_TEMPERATURE", takes_no_temperature)
        get_settings.cache_clear()

    yield configure
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.mark.parametrize("provider", PROVIDERS)
def test_the_answering_model_runs_at_temperature_0_whatever_its_provider(installation, provider):
    installation(provider, model=f"{provider}-answering")
    assert get_llm().temperature == 0


# shortcut: langchain_google_genai cannot leave the temperature out (its own default, 0.7, or 1.0 for Gemini 3, is sent);
# Gemini takes one, so no installation turns the setting on for it. Test it here if the library ever allows None.
@pytest.mark.parametrize("provider", ["openai", "anthropic", "ollama"])
def test_with_the_setting_on_neither_model_is_given_a_temperature(installation, provider):
    installation(provider, model=f"{provider}-answering", takes_no_temperature="true")
    assert get_llm().temperature is None
    assert get_scan_model().temperature is None


@pytest.mark.parametrize("setting", [None, "false"])
def test_with_the_setting_off_or_absent_both_models_are_given_0(installation, setting):
    installation(takes_no_temperature=setting)
    assert get_llm().temperature == 0
    assert get_scan_model().temperature == 0
