"""Builds the client of a registered model. Only the module that gives a model calls it (`model_giver`)."""

from __future__ import annotations

import enum
import importlib
from functools import cache
from typing import Any

from course_work.services.assistant_settings import PROMPT_MAX_TOKENS

from .internal_authority import verification
from .providers import KINDS, Provider
from .tei import CheckingClient, RerankingClient

# The tokens left beside the longest prompt for the answer, where a provider must be told how many its model holds,
# and the most tokens every answering model is asked to write of one answer.
ANSWER_ROOM_TOKENS = 4096


class Use(enum.Enum):
    """What a model is asked for."""

    # Answering a question, and the content scan.
    answering = "answering"
    # Turning text into searchable form.
    embedding = "embedding"


class InstallationUse(enum.Enum):
    """What a model of the whole installation is asked for, by no hub's choice (`providers.INSTALLATION_PURPOSES`)."""

    # Judging how well each sentence found fits a question: the reranking model.
    reranking = "reranking"
    # Judging whether a sentence of an answer follows from its quotes: the checking model.
    checking = "verification"


def _resolve_class(path: str) -> Any:
    module_name, _, attr = path.partition(":")
    return getattr(importlib.import_module(module_name), attr)


@cache
def build_client(provider: Provider, model: str, use: Use | InstallationUse) -> Any:
    """The client of `provider`'s `model` for `use`, built once and reused: it holds nothing of a hub."""
    if use is InstallationUse.reranking:
        return RerankingClient(provider.address, model)
    if use is InstallationUse.checking:
        return CheckingClient(provider.address, model)
    kind = KINDS[provider.kind]
    if use is Use.embedding:
        class_path, model_kwarg = kind.embedding_class_path, kind.embedding_model_kwarg
        key_kwarg, base_url_kwarg = kind.embedding_key_kwarg, kind.embedding_base_url_kwarg
    else:
        class_path, model_kwarg = kind.llm_class_path, kind.llm_model_kwarg
        key_kwarg, base_url_kwarg = kind.llm_key_kwarg, kind.llm_base_url_kwarg
    if not class_path:
        raise ValueError(f"Provider {provider.name} has no client for {use.value}")
    kwargs: dict[str, Any] = {model_kwarg: model}
    if key_kwarg and provider.key:
        kwargs[key_kwarg] = provider.key
    if base_url_kwarg and (address := provider.address or kind.default_base_url):
        kwargs[base_url_kwarg] = address
    # 0, so the same question over the same sources is answered, and the same passage judged, the same way each time;
    # none for a model registered as refusing one (`takes_no_temperature`), for answering and the scan alike.
    if use is not Use.embedding and not any(
        m.name == model and m.purpose == "answering" and m.takes_no_temperature for m in provider.models
    ):
        kwargs["temperature"] = 0
    # An Ollama model registered as no_thinking answers at once instead of reasoning first (Ollama's `think: false`),
    # answering and scanning alike; any other is left as its runtime has it.
    if use is not Use.embedding and provider.kind == "ollama" and any(
        m.name == model and m.purpose == "answering" and m.no_thinking for m in provider.models
    ):
        kwargs["reasoning"] = False
    # A runtime inside the installation answers over TLS with a certificate of the internal authority
    # (docs/adr/0030), which the client believes beside the public ones.
    if provider.kind == "ollama" and (verify := verification()) is not True:
        kwargs["client_kwargs"] = {"verify": verify}
    if use is not Use.embedding and kind.llm_asked_for_usage:
        kwargs["stream_usage"] = True
    # The answer ends within the room the prompt leaves it, whatever the provider: without a cap a model may write
    # on for an hour, and an Ollama model past its context shifts it, losing the prompt. The content scan's verdict,
    # written by the same client, is held to it too; a model's reasoning, where its provider counts it as written
    # tokens, is part of it.
    if use is not Use.embedding:
        kwargs[kind.llm_answer_cap_kwarg] = ANSWER_ROOM_TOKENS
    if use is not Use.embedding and kind.llm_context_kwarg:
        kwargs[kind.llm_context_kwarg] = (provider.prompt_max_tokens or PROMPT_MAX_TOKENS) + ANSWER_ROOM_TOKENS
    return _resolve_class(class_path)(**kwargs)
