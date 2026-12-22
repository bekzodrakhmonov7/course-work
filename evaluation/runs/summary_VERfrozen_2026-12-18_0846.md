# Answers rated by their quotes: the models compared

Every figure is taken over every repetition of a model's runs of a question set: a share counts the answers of all of them, and the times are those of every answer. A question left out and a question that failed because the reranking model did not answer count in no figure; each question set says how many there were. A spread is the largest value of a repetition less the smallest, in percentage points (pp).

## Question set questions.toml

### Every hub

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 49 | 49 |
| Correct | 129/147 (88%) | 47/49 (96%) |
| Partially correct | 9/147 (6%) | 0/49 (0%) |
| Incorrect | 9/147 (6%) | 2/49 (4%) |
| Key elements in the passages found | 213/219 (97%) | 71/73 (97%) |
| Key elements among the sentences given | 213/219 (97%) | 71/73 (97%) |
| Key elements shown | 198/219 (90%) | 71/73 (97%) |
| Key elements covered by a verified sentence | 168/219 (77%) | 65/73 (89%) |
| Key elements lost: not in the passages found | 6 | 2 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 15 | 0 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 30 | 6 |
| … removed by the number rule | 0 | 0 |
| … removed by the checking model | 30 | 6 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 21/42 (50%) | 12/14 (86%) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 21 | 12 |
| Mean noise per answerable question | 0.58 | 1.00 |
| Removed sentences: number | 0 | 0 |
| Removed sentences: checking | 42 | 9 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 63/63 (100%) | — |
| Same shown quotes | 61/63 (97%) | — |
| Same rating | 63/63 (100%) | — |
| First words, median (s) | 5.5 | 5.6 |
| First words, 90th percentile (s) | 8.2 | 7.8 |
| Total, median (s) | 5.7 | 5.7 |
| Total, 90th percentile (s) | 8.4 | 7.8 |
| Target: correct ≥ 80% of answerable | met | met |

### All hubs but H6

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 40 | 40 |
| Correct | 102/120 (85%) | 38/40 (95%) |
| Partially correct | 9/120 (8%) | 0/40 (0%) |
| Incorrect | 9/120 (8%) | 2/40 (5%) |
| Key elements in the passages found | 177/183 (97%) | 59/61 (97%) |
| Key elements among the sentences given | 177/183 (97%) | 59/61 (97%) |
| Key elements shown | 162/183 (89%) | 59/61 (97%) |
| Key elements covered by a verified sentence | 141/183 (77%) | 54/61 (89%) |
| Key elements lost: not in the passages found | 6 | 2 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 15 | 0 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 21 | 5 |
| … removed by the number rule | 0 | 0 |
| … removed by the checking model | 21 | 5 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 15/30 (50%) | 8/10 (80%) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 15 | 8 |
| Mean noise per answerable question | 0.58 | 1.05 |
| Removed sentences: number | 0 | 0 |
| Removed sentences: checking | 30 | 8 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 50/50 (100%) | — |
| Same shown quotes | 48/50 (96%) | — |
| Same rating | 50/50 (100%) | — |
| First words, median (s) | 5.2 | 5.3 |
| First words, 90th percentile (s) | 8.3 | 8.0 |
| Total, median (s) | 5.4 | 5.7 |
| Total, 90th percentile (s) | 8.4 | 8.1 |
| Target: correct ≥ 80% of answerable | met | met |

### H6 (Lithuanian)

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 9 | 9 |
| Correct | 27/27 (100%) | 9/9 (100%) |
| Partially correct | 0/27 (0%) | 0/9 (0%) |
| Incorrect | 0/27 (0%) | 0/9 (0%) |
| Key elements in the passages found | 36/36 (100%) | 12/12 (100%) |
| Key elements among the sentences given | 36/36 (100%) | 12/12 (100%) |
| Key elements shown | 36/36 (100%) | 12/12 (100%) |
| Key elements covered by a verified sentence | 27/36 (75%) | 11/12 (92%) |
| Key elements lost: not in the passages found | 0 | 0 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 0 | 0 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 9 | 1 |
| … removed by the number rule | 0 | 0 |
| … removed by the checking model | 9 | 1 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 6/12 (50%) | 4/4 (100%) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 6 | 4 |
| Mean noise per answerable question | 0.56 | 0.78 |
| Removed sentences: number | 0 | 0 |
| Removed sentences: checking | 12 | 1 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 13/13 (100%) | — |
| Same shown quotes | 13/13 (100%) | — |
| Same rating | 13/13 (100%) | — |
| First words, median (s) | 6.0 | 5.8 |
| First words, 90th percentile (s) | 7.3 | 6.9 |
| Total, median (s) | 6.2 | 5.9 |
| Total, 90th percentile (s) | 7.3 | 7.0 |
| Target: correct ≥ 80% of answerable | met | met |

### In no share

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Left out, a question before them in their chat session having failed twice | 0 | 0 |
| Failed because the reranking model did not answer: no wrong answers | 0 | 0 |

### The figures a candidate is decided by: ollama/qwen3:8b

| Of | Figure | Every repetition | Repetition 1 | Repetition 2 | Repetition 3 | Spread |
|---|---|---|---|---|---|---|
| the set | Correct, of the answerable | 129/147 (88%) | 43/49 (88%) | 43/49 (88%) | 43/49 (88%) | 0.0 pp |
| the set | Incorrect, of the answerable | 9/147 (6%) | 3/49 (6%) | 3/49 (6%) | 3/49 (6%) | 0.0 pp |
| the set | Ended not found, of the answerable | 0/147 (0%) | 0/49 (0%) | 0/49 (0%) | 0/49 (0%) | 0.0 pp |
| the set | Answered, of the not covered | 21/42 (50%) | 7/14 (50%) | 7/14 (50%) | 7/14 (50%) | 0.0 pp |

### The figures a candidate is decided by: anthropic/claude-sonnet-5-5

| Of | Figure | Every repetition | Repetition 1 | Spread |
|---|---|---|---|---|
| the set | Correct, of the answerable | 47/49 (96%) | 47/49 (96%) | — |
| the set | Incorrect, of the answerable | 2/49 (4%) | 2/49 (4%) | — |
| the set | Ended not found, of the answerable | 2/49 (4%) | 2/49 (4%) | — |
| the set | Answered, of the not covered | 2/14 (14%) | 2/14 (14%) | — |

## Decision files

- ollama/qwen3:8b, questions.toml: `evaluation/runs/VERfrozenlocal-quotes_c686150_2026-12-18/decisions.json`, `evaluation/runs/VERfrozenlocal-quotes_c686150_2026-12-18/quotes.jsonl`
- anthropic/claude-sonnet-5-5, questions.toml: `evaluation/runs/VERfrozencloud-quotes_c686150_2026-12-18/decisions.json`, `evaluation/runs/VERfrozencloud-quotes_c686150_2026-12-18/quotes.jsonl`
