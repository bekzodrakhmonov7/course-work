"""Faithfulness with Ragas, the judge being Claude Opus 5.5 (decision A2): of the first run's answers that did not end
"not found", how far each answer's claims are supported by the texts of the passages given to the model (passages.py),
and their mean (Table 12: mean faithfulness >= 0.85; the author, 25 November 2026). The claims of an answer built from
quotes are its verified sentences alone: its quotes are the documentation's words and its notes the wiki's.

Not judged, listed and counted: answers that ended failed or stopped, answers without a question record (no
contexts), answers a passage text of which was not read, and answers without a verified sentence. A NaN of the judge is left out of the mean and listed.

Ragas is not a dependency of the project: its libraries would change those of the wiki's runtime (it holds `rich` and
`jiter` below the versions the wiki locks). The command that judges is run with it added for that run alone:
`uv run --with ragas==0.4.4 python -m evaluation.harness faithfulness ...`; the API key is read from
ANTHROPIC_API_KEY, never from a file. The judge's environment, its exact package list, is written beside the result."""

from __future__ import annotations

import math
from collections.abc import Callable
from importlib import metadata

from evaluation.harness.measures import first_run, record_state
from evaluation.harness.passages import contexts_of

JUDGE = "claude-opus-5-5"
CRITERION = 0.85
NOT_JUDGED = ("failed", "stopped", "record_missing", "refused", "error", "passages_not_read", "no_verified_sentence")

# (question, answer, the texts of the passages given) -> the answer's faithfulness, 0 to 1.
Judge = Callable[[str, str, list[str]], float]


def faithfulness(
    answers: list[dict], texts: dict[str, dict[str, str]], *, judge: Judge, named: dict
) -> tuple[list[dict], dict]:
    """The rows, one per first-run answer other than "not found", and the summary: the mean, the number of answers it
    is over, those not judged and the NaNs, the criterion and the verdict; `named` names the judge and Ragas."""
    rows = []
    for answer in first_run(answers):
        if answer.get("end") == "not_found":
            continue
        contexts, not_read = contexts_of(answer, texts)
        claims = _claims(answer)
        reason = _not_judged(answer, not_read) or (None if claims else "no_verified_sentence")
        score = None if reason else judge(answer["question"], claims, contexts)
        rows.append(
            {
                "id": answer["id"],
                "record_id": answer.get("record_id"),
                "end": answer.get("end") or record_state(answer),
                "not_judged": reason or "",
                "passages_not_read": " ".join(not_read),
                "faithfulness": score,
            }
        )
    judged = [r for r in rows if not r["not_judged"]]
    scores = [r["faithfulness"] for r in judged if not math.isnan(r["faithfulness"])]
    value = sum(scores) / len(scores) if scores else None
    nan = [r["id"] for r in judged if math.isnan(r["faithfulness"])]
    not_judged = {reason: [r["id"] for r in rows if r["not_judged"] == reason] for reason in NOT_JUDGED}
    summary = {
        **named,
        "value": value,
        "n": len(scores),
        "counts": {"answers": len(rows), "not_judged": sum(map(len, not_judged.values())), "nan": len(nan)},
        "not_judged": {reason: ids for reason, ids in not_judged.items() if ids},
        "nan": nan,
        "criterion": f">= {CRITERION:.2f}",
        "verdict": "no answers" if value is None else "met" if value >= CRITERION else "not met",
    }
    return rows, summary


def _claims(answer: dict) -> str:
    """What of `answer` is judged: its verified sentences joined; the answer as streamed for one kept before answers
    were built from quotes."""
    if "parts" not in answer:
        return answer.get("answer") or ""
    return " ".join(part["text"] for part in answer["parts"] if part["kind"] == "verified")


def _not_judged(answer: dict, not_read: list[str]) -> str | None:
    state = record_state(answer)
    if state != "kept":
        return state.replace(" ", "_")
    if answer["end"] in ("failed", "stopped"):
        return answer["end"]
    if not_read:
        return "passages_not_read"
    return None


def judge_environment(model: str = JUDGE) -> str:
    """The judge and the exact package list of the environment that judges, as `pip freeze` writes it."""
    packages = sorted(
        {f"{d.metadata['Name']}=={d.version}" for d in metadata.distributions() if d.metadata["Name"]},
        key=str.lower,
    )
    return f"judge = {model}\n" + "\n".join(packages) + "\n"


def ragas_judge(model: str = JUDGE) -> tuple[Judge, dict]:
    """The judge of Ragas's faithfulness metric with Claude `model`, and what names it in the output: the Ragas
    version and the judge. Imports Ragas only here: the harness's other commands and its tests run without it."""
    import asyncio

    import ragas
    from anthropic import AsyncAnthropic
    from ragas.llms import llm_factory
    from ragas.metrics.collections import Faithfulness

    # Ragas 0.4.4 gives Anthropic 1,024 output tokens unless told otherwise, which can cut its structured output short
    # (its own note: "Consider increasing to 4096+"); no temperature is sent.
    metric = Faithfulness(llm=llm_factory(model, provider="anthropic", client=AsyncAnthropic(), max_tokens=4096))

    def judge(question: str, response: str, contexts: list[str]) -> float:
        found = asyncio.run(metric.ascore(user_input=question, response=response, retrieved_contexts=contexts))
        return float(found.value)

    return judge, {"judge": model, "ragas": ragas.__version__, "metric": metric.name}
