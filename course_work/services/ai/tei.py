"""The clients of the reranking model and the checking model, each served by Hugging Face Text Embeddings Inference
(TEI, 1.10 or later) at the address of its provider, of kind `tei`.

The reranking model scores how well each text fits a query on `POST /rerank`; the checking model gives, on
`POST /predict`, the probability of each label of a premise and a hypothesis, read by the label `entailment`, never by
position. TEI refuses a request with more than `MAX_INPUTS` inputs, so longer lists are sent in batches and put back
in their order.
"""

from __future__ import annotations

from collections.abc import Sequence

import httpx

from .internal_authority import verification

# The inputs TEI takes in one request by default (`--max-client-batch-size`).
MAX_INPUTS = 32
TIMEOUT_SECONDS = 30.0


class ModelUnreachable(Exception):
    """The service of the model did not answer, or answered with something other than scores. `str()` names the
    model."""


class _Client:
    def __init__(self, address: str, model: str, *, transport: httpx.AsyncBaseTransport | None = None):
        self.address = address.rstrip("/")
        self.model = model
        self._transport = transport

    async def _post(self, path: str, body: dict) -> object:
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=TIMEOUT_SECONDS, verify=verification()
            ) as client:
                response = await client.post(f"{self.address}{path}", json=body)
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise ModelUnreachable(f"The model {self.model} at {self.address} did not answer: {error}") from None


def _batches(items: Sequence, size: int = MAX_INPUTS):
    for start in range(0, len(items), size):
        yield start, items[start : start + size]


class RerankingClient(_Client):
    """The reranking model: how well each text fits a query, from 0 to 1."""

    async def scores(self, query: str, texts: Sequence[str]) -> list[float]:
        """The score of each of `texts` against `query`, in the order of `texts`; `ModelUnreachable` without them."""
        scores: list[float] = [0.0] * len(texts)
        for start, batch in _batches(texts):
            try:
                for result in await self._post("/rerank", {"query": query, "texts": list(batch)}):
                    scores[start + result["index"]] = float(result["score"])
            except (KeyError, TypeError, IndexError) as error:
                raise ModelUnreachable(f"The model {self.model} answered no scores: {error!r}") from None
        return scores


class CheckingClient(_Client):
    """The checking model: the probability that a hypothesis follows from a premise."""

    async def entailment(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
        """The entailment probability of each (premise, hypothesis) of `pairs`, in their order; `ModelUnreachable`
        without them."""
        probabilities: list[float] = []
        for _, batch in _batches(pairs):
            answer = await self._post("/predict", {"inputs": [[premise, hypothesis] for premise, hypothesis in batch]})
            try:
                if len(answer) != len(batch):
                    raise ValueError(f"{len(answer)} answers to {len(batch)} pairs")
                probabilities += [
                    next(float(label["score"]) for label in labels if label["label"].lower() == "entailment")
                    for labels in answer
                ]
            except (KeyError, TypeError, StopIteration, AttributeError, ValueError) as error:
                raise ModelUnreachable(f"The model {self.model} answered no entailment: {error!r}") from None
        return probabilities
