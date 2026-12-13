"""The installation's reranking model and checking model, each at a TEI service of its own (docs/adr/0023): the
module that gives a model gives them for the whole installation, and their clients speak TEI's `/rerank` and
`/predict`.

The TEI service is played by a fake transport that answers as TEI 1.10 does, refusing more than 32 inputs in one
request.
"""

import json

import httpx
import pytest

from course_work.services.ai.factory import InstallationUse, build_client
from course_work.services.ai.tei import CheckingClient, ModelUnreachable, RerankingClient
from tests.fakes import FakeCheckingModel, FakeProviders, FakeRerankingModel

ADDRESS = "http://127.0.0.1:8081"
MAX_INPUTS = 32


class Tei:
    """A TEI service: `/rerank` scores a text by its length (a sigmoid-like score in 0–1), sorted best first, as TEI
    sorts; `/predict` answers each pair with three labels, entailment where the hypothesis is in the premise. It
    keeps every request's inputs in `requests`."""

    def __init__(self, *, status: int = 200):
        self.status = status
        self.requests: list[list] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "loading", "error_type": "Unhealthy"})
        if request.url.path == "/rerank":
            texts = body["texts"]
            self.requests.append(texts)
            if len(texts) > MAX_INPUTS:
                return httpx.Response(413, json={"error": "batch size too large", "error_type": "Validation"})
            scored = [{"index": i, "score": len(text) / 100} for i, text in enumerate(texts)]
            return httpx.Response(200, json=sorted(scored, key=lambda s: -s["score"]))
        if request.url.path == "/predict":
            pairs = body["inputs"]
            self.requests.append(pairs)
            if len(pairs) > MAX_INPUTS:
                return httpx.Response(413, json={"error": "batch size too large", "error_type": "Validation"})
            answers = []
            for premise, hypothesis in pairs:
                entails = hypothesis in premise
                labels = [
                    {"label": "entailment", "score": 0.9 if entails else 0.05},
                    {"label": "neutral", "score": 0.08 if entails else 0.15},
                    {"label": "contradiction", "score": 0.02 if entails else 0.8},
                ]
                # Sorted by score, highest first: the entailment score is never read by its position.
                answers.append(sorted(labels, key=lambda label: -label["score"]))
            return httpx.Response(200, json=answers)
        return httpx.Response(404)


async def test_the_reranking_model_scores_every_text_in_its_order_though_tei_takes_32_at_a_time():
    tei = Tei()
    texts = [f"sentence {'x' * (i % 50)}" for i in range(70)]

    scores = await RerankingClient(ADDRESS, "bge", transport=httpx.MockTransport(tei)).scores("How long?", texts)

    assert scores == [len(text) / 100 for text in texts]
    assert [len(request) for request in tei.requests] == [32, 32, 6]


async def test_the_checking_model_gives_the_entailment_probability_of_each_pair_by_its_label():
    tei = Tei()
    pairs = [("Leave is 20 days.", "Leave is 20 days."), ("Leave is 20 days.", "Leave is 30 days.")] * 20

    probabilities = await CheckingClient(ADDRESS, "nli", transport=httpx.MockTransport(tei)).entailment(pairs)

    assert probabilities == [0.9, 0.05] * 20
    assert [len(request) for request in tei.requests] == [32, 8]
    assert tei.requests[0][0] == ["Leave is 20 days.", "Leave is 20 days."]


@pytest.mark.parametrize("client", [RerankingClient, CheckingClient])
async def test_a_model_whose_service_does_not_answer_is_unreachable(client):
    transport = httpx.MockTransport(Tei(status=503))

    with pytest.raises(ModelUnreachable):
        if client is RerankingClient:
            await client(ADDRESS, "m", transport=transport).scores("q", ["t"])
        else:
            await client(ADDRESS, "m", transport=transport).entailment([("p", "h")])


def test_the_clients_are_built_for_the_address_of_their_tei_provider():
    providers = FakeProviders(sessions=None).model_giver.providers
    [reranking] = [p for p in providers if p.name == "reranking"]
    [checking] = [p for p in providers if p.name == "checking"]

    reranking_client = build_client(reranking, "fake-reranking", InstallationUse.reranking)
    checking_client = build_client(checking, "fake-checking", InstallationUse.checking)

    assert (type(reranking_client), reranking_client.address) == (RerankingClient, "http://127.0.0.1:8081")
    assert (type(checking_client), checking_client.address) == (CheckingClient, "http://127.0.0.1:8082")


def test_the_fakes_of_both_models_are_given_by_the_module_and_may_be_swapped():
    providers = FakeProviders(sessions=None)
    reranking, checking = FakeRerankingModel({"a": 0.1}), FakeCheckingModel({("p", "h"): 0.2})

    providers.reranking, providers.checking = reranking, checking

    given_reranking, given_checking = providers.model_giver.reranking_model(), providers.model_giver.checking_model()
    assert (given_reranking.model, given_reranking.name, given_reranking.limit) == (reranking, "fake-reranking", 0.5)
    assert (given_checking.model, given_checking.name, given_checking.limit) == (checking, "fake-checking", 0.5)
    assert {given_reranking.location, given_checking.location} == {"on_premises"}
