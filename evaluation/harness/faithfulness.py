"""Faithfulness with Ragas, the judge being Claude Opus 5.5 (decision A2): of the first run's answers that did not end
"not found", how far each answer's claims are supported by the passages given to the model (the author,
25 November 2026).

Ragas is not a dependency of the project: its libraries would change those of the wiki's runtime (it holds `rich` and
`jiter` below the versions the wiki locks). The command that judges is run with it added for that run alone:
`uv run --with ragas==0.4.4 --with anthropic python -m evaluation.harness ...`; the API key is read from
ANTHROPIC_API_KEY, never from a file."""

from __future__ import annotations

from collections.abc import Callable

from evaluation.harness.measures import first_run

JUDGE = "claude-opus-5-5"

# (question, answer, the texts of the passages given) -> the answer's faithfulness, 0 to 1.
Judge = Callable[[str, str, list[str]], float]


def faithfulness_scores(
    answers: list[dict], *, contexts_of: Callable[[dict], list[str]], judge: Judge
) -> list[dict]:
    """Each first-run answer that did not end "not found", judged against the texts of its passages."""
    return [
        {
            "id": answer["id"],
            "record_id": answer.get("record_id"),
            "end": answer["end"],
            "faithfulness": judge(answer["question"], answer.get("answer") or "", contexts_of(answer)),
        }
        for answer in first_run(answers)
        if answer["end"] != "not_found"
    ]


def ragas_judge(model: str = JUDGE) -> tuple[Judge, dict]:
    """The judge of Ragas's faithfulness metric with Claude `model`, and what names it in the output: the Ragas
    version and the judge. Imports Ragas only here: the harness's other commands and its tests run without it."""
    import asyncio

    import ragas
    from anthropic import AsyncAnthropic
    from ragas.llms import llm_factory
    from ragas.metrics.collections import Faithfulness

    metric = Faithfulness(llm=llm_factory(model, provider="anthropic", client=AsyncAnthropic()))

    def judge(question: str, response: str, contexts: list[str]) -> float:
        found = asyncio.run(metric.ascore(user_input=question, response=response, retrieved_contexts=contexts))
        return found.value

    return judge, {"ragas": ragas.__version__, "judge": model, "metric": metric.name}
