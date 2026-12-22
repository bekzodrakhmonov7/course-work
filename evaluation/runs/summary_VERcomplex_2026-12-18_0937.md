# Answers rated by their quotes: the models compared

Every figure is taken over every repetition of a model's runs of a question set: a share counts the answers of all of them, and the times are those of every answer. A question left out and a question that failed because the reranking model did not answer count in no figure; each question set says how many there were. A spread is the largest value of a repetition less the smallest, in percentage points (pp).

## Question set complex_questions.toml

### Every hub

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 48 | 48 |
| Correct | 115/144 (80%) | 42/48 (88%) |
| Partially correct | 18/144 (12%) | 3/48 (6%) |
| Incorrect | 11/144 (8%) | 3/48 (6%) |
| Key elements in the passages found | 291/312 (93%) | 97/104 (93%) |
| Key elements among the sentences given | 291/312 (93%) | 97/104 (93%) |
| Key elements shown | 271/312 (87%) | 93/104 (89%) |
| Key elements covered by a verified sentence | 246/312 (79%) | 71/104 (68%) |
| Key elements lost: not in the passages found | 21 | 7 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 20 | 4 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 25 | 22 |
| … removed by the number rule | 0 | 2 |
| … removed by the checking model | 25 | 20 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 0/0 (—) | 0/0 (—) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 0 | 0 |
| Mean noise per answerable question | 1.12 | 1.38 |
| Removed sentences: number | 6 | 6 |
| Removed sentences: checking | 38 | 26 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 47/48 (98%) | — |
| Same shown quotes | 41/48 (85%) | — |
| Same rating | 45/48 (94%) | — |
| First words, median (s) | 5.7 | 6.8 |
| First words, 90th percentile (s) | 8.2 | 9.3 |
| Total, median (s) | 6.5 | 7.2 |
| Total, 90th percentile (s) | 10.4 | 9.5 |
| Target: correct ≥ 80% of answerable | not met | met |

### All hubs but H6

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 42 | 42 |
| Correct | 99/126 (79%) | 36/42 (86%) |
| Partially correct | 18/126 (14%) | 3/42 (7%) |
| Incorrect | 9/126 (7%) | 3/42 (7%) |
| Key elements in the passages found | 249/270 (92%) | 83/90 (92%) |
| Key elements among the sentences given | 249/270 (92%) | 83/90 (92%) |
| Key elements shown | 231/270 (86%) | 79/90 (88%) |
| Key elements covered by a verified sentence | 209/270 (77%) | 64/90 (71%) |
| Key elements lost: not in the passages found | 21 | 7 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 18 | 4 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 22 | 15 |
| … removed by the number rule | 0 | 2 |
| … removed by the checking model | 22 | 13 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 0/0 (—) | 0/0 (—) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 0 | 0 |
| Mean noise per answerable question | 1.17 | 1.38 |
| Removed sentences: number | 6 | 6 |
| Removed sentences: checking | 35 | 18 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 42/42 (100%) | — |
| Same shown quotes | 36/42 (86%) | — |
| Same rating | 40/42 (95%) | — |
| First words, median (s) | 5.6 | 6.6 |
| First words, 90th percentile (s) | 8.1 | 9.5 |
| Total, median (s) | 6.4 | 7.0 |
| Total, 90th percentile (s) | 9.5 | 9.5 |
| Target: correct ≥ 80% of answerable | not met | met |

### H6 (Lithuanian)

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 6 | 6 |
| Correct | 16/18 (89%) | 6/6 (100%) |
| Partially correct | 0/18 (0%) | 0/6 (0%) |
| Incorrect | 2/18 (11%) | 0/6 (0%) |
| Key elements in the passages found | 42/42 (100%) | 14/14 (100%) |
| Key elements among the sentences given | 42/42 (100%) | 14/14 (100%) |
| Key elements shown | 40/42 (95%) | 14/14 (100%) |
| Key elements covered by a verified sentence | 37/42 (88%) | 7/14 (50%) |
| Key elements lost: not in the passages found | 0 | 0 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 2 | 0 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 3 | 7 |
| … removed by the number rule | 0 | 0 |
| … removed by the checking model | 3 | 7 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 0/0 (—) | 0/0 (—) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 0 | 0 |
| Mean noise per answerable question | 0.72 | 1.33 |
| Removed sentences: number | 0 | 0 |
| Removed sentences: checking | 3 | 8 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 5/6 (83%) | — |
| Same shown quotes | 5/6 (83%) | — |
| Same rating | 5/6 (83%) | — |
| First words, median (s) | 7.0 | 6.8 |
| First words, 90th percentile (s) | 10.4 | 7.7 |
| Total, median (s) | 8.0 | 7.2 |
| Total, 90th percentile (s) | 10.9 | 9.2 |
| Target: correct ≥ 80% of answerable | met | met |

### Category follow_up

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 10 | 10 |
| Correct | 25/30 (83%) | 10/10 (100%) |
| Partially correct | 0/30 (0%) | 0/10 (0%) |
| Incorrect | 5/30 (17%) | 0/10 (0%) |
| Key elements in the passages found | 36/36 (100%) | 12/12 (100%) |
| Key elements among the sentences given | 36/36 (100%) | 12/12 (100%) |
| Key elements shown | 31/36 (86%) | 12/12 (100%) |
| Key elements covered by a verified sentence | 31/36 (86%) | 10/12 (83%) |
| Key elements lost: not in the passages found | 0 | 0 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 5 | 0 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 0 | 2 |
| … removed by the number rule | 0 | 0 |
| … removed by the checking model | 0 | 2 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 0/0 (—) | 0/0 (—) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 0 | 0 |
| Mean noise per answerable question | 0.23 | 1.00 |
| Removed sentences: number | 0 | 0 |
| Removed sentences: checking | 0 | 3 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 9/10 (90%) | — |
| Same shown quotes | 9/10 (90%) | — |
| Same rating | 9/10 (90%) | — |
| First words, median (s) | 6.0 | 7.0 |
| First words, 90th percentile (s) | 6.7 | 9.0 |
| Total, median (s) | 6.0 | 7.2 |
| Total, 90th percentile (s) | 7.0 | 9.2 |
| Target: correct ≥ 80% of answerable | met | met |

### Category other_words

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 10 | 10 |
| Correct | 27/30 (90%) | 9/10 (90%) |
| Partially correct | 0/30 (0%) | 0/10 (0%) |
| Incorrect | 3/30 (10%) | 1/10 (10%) |
| Key elements in the passages found | 39/39 (100%) | 13/13 (100%) |
| Key elements among the sentences given | 39/39 (100%) | 13/13 (100%) |
| Key elements shown | 36/39 (92%) | 12/13 (92%) |
| Key elements covered by a verified sentence | 30/39 (77%) | 9/13 (69%) |
| Key elements lost: not in the passages found | 0 | 0 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 3 | 1 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 6 | 3 |
| … removed by the number rule | 0 | 0 |
| … removed by the checking model | 6 | 3 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 0/0 (—) | 0/0 (—) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 0 | 0 |
| Mean noise per answerable question | 0.50 | 0.90 |
| Removed sentences: number | 3 | 1 |
| Removed sentences: checking | 6 | 4 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 10/10 (100%) | — |
| Same shown quotes | 9/10 (90%) | — |
| Same rating | 10/10 (100%) | — |
| First words, median (s) | 5.0 | 5.8 |
| First words, 90th percentile (s) | 6.5 | 8.6 |
| Total, median (s) | 5.8 | 6.0 |
| Total, 90th percentile (s) | 7.5 | 8.8 |
| Target: correct ≥ 80% of answerable | met | met |

### Category several_parts

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 10 | 10 |
| Correct | 21/30 (70%) | 8/10 (80%) |
| Partially correct | 9/30 (30%) | 2/10 (20%) |
| Incorrect | 0/30 (0%) | 0/10 (0%) |
| Key elements in the passages found | 60/66 (91%) | 20/22 (91%) |
| Key elements among the sentences given | 60/66 (91%) | 20/22 (91%) |
| Key elements shown | 57/66 (86%) | 20/22 (91%) |
| Key elements covered by a verified sentence | 57/66 (86%) | 18/22 (82%) |
| Key elements lost: not in the passages found | 6 | 2 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 3 | 0 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 0 | 2 |
| … removed by the number rule | 0 | 0 |
| … removed by the checking model | 0 | 2 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 0/0 (—) | 0/0 (—) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 0 | 0 |
| Mean noise per answerable question | 0.37 | 1.00 |
| Removed sentences: number | 3 | 0 |
| Removed sentences: checking | 0 | 3 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 10/10 (100%) | — |
| Same shown quotes | 9/10 (90%) | — |
| Same rating | 10/10 (100%) | — |
| First words, median (s) | 6.6 | 7.6 |
| First words, 90th percentile (s) | 9.2 | 9.7 |
| Total, median (s) | 7.4 | 7.9 |
| Total, 90th percentile (s) | 9.8 | 9.8 |
| Target: correct ≥ 80% of answerable | not met | met |

### Category several_pages

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 9 | 9 |
| Correct | 19/27 (70%) | 8/9 (89%) |
| Partially correct | 8/27 (30%) | 1/9 (11%) |
| Incorrect | 0/27 (0%) | 0/9 (0%) |
| Key elements in the passages found | 69/72 (96%) | 23/24 (96%) |
| Key elements among the sentences given | 69/72 (96%) | 23/24 (96%) |
| Key elements shown | 61/72 (85%) | 23/24 (96%) |
| Key elements covered by a verified sentence | 58/72 (81%) | 20/24 (83%) |
| Key elements lost: not in the passages found | 3 | 1 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 8 | 0 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 3 | 3 |
| … removed by the number rule | 0 | 1 |
| … removed by the checking model | 3 | 2 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 0/0 (—) | 0/0 (—) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 0 | 0 |
| Mean noise per answerable question | 2.67 | 1.11 |
| Removed sentences: number | 0 | 1 |
| Removed sentences: checking | 13 | 2 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 9/9 (100%) | — |
| Same shown quotes | 7/9 (78%) | — |
| Same rating | 8/9 (89%) | — |
| First words, median (s) | 5.4 | 6.8 |
| First words, 90th percentile (s) | 8.4 | 8.7 |
| Total, median (s) | 7.4 | 7.2 |
| Total, 90th percentile (s) | 11.6 | 9.1 |
| Target: correct ≥ 80% of answerable | not met | met |

### Category procedure

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 9 | 9 |
| Correct | 23/27 (85%) | 7/9 (78%) |
| Partially correct | 1/27 (4%) | 0/9 (0%) |
| Incorrect | 3/27 (11%) | 2/9 (22%) |
| Key elements in the passages found | 87/99 (88%) | 29/33 (88%) |
| Key elements among the sentences given | 87/99 (88%) | 29/33 (88%) |
| Key elements shown | 86/99 (87%) | 26/33 (79%) |
| Key elements covered by a verified sentence | 70/99 (71%) | 14/33 (42%) |
| Key elements lost: not in the passages found | 12 | 4 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 1 | 3 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 16 | 12 |
| … removed by the number rule | 0 | 1 |
| … removed by the checking model | 16 | 11 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 0/0 (—) | 0/0 (—) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 0 | 0 |
| Mean noise per answerable question | 2.07 | 3.00 |
| Removed sentences: number | 0 | 4 |
| Removed sentences: checking | 19 | 14 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 9/9 (100%) | — |
| Same shown quotes | 7/9 (78%) | — |
| Same rating | 8/9 (89%) | — |
| First words, median (s) | 5.3 | 5.8 |
| First words, 90th percentile (s) | 9.4 | 9.7 |
| Total, median (s) | 7.2 | 6.7 |
| Total, 90th percentile (s) | 10.1 | 10.8 |
| Target: correct ≥ 80% of answerable | met | not met |

### Guarding questions

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Answerable questions | 6 | 6 |
| Correct | 18/18 (100%) | 6/6 (100%) |
| Partially correct | 0/18 (0%) | 0/6 (0%) |
| Incorrect | 0/18 (0%) | 0/6 (0%) |
| Key elements in the passages found | 21/21 (100%) | 7/7 (100%) |
| Key elements among the sentences given | 21/21 (100%) | 7/7 (100%) |
| Key elements shown | 21/21 (100%) | 7/7 (100%) |
| Key elements covered by a verified sentence | 18/21 (86%) | 6/7 (86%) |
| Key elements lost: not in the passages found | 0 | 0 |
| Key elements lost: found, not given | 0 | 0 |
| Key elements lost: given, not shown | 0 | 0 |
| Key elements lost: one of two stages, no matching rebuild | 0 | 0 |
| Key elements lost at an unknown stage | 0 | 0 |
| Key elements shown, every sentence naming them removed | 3 | 1 |
| … removed by the number rule | 3 | 0 |
| … removed by the checking model | 0 | 1 |
| … left unchecked | 0 | 0 |
| Not covered, ended not found | 6/12 (50%) | 3/4 (75%) |
| … below the relevance limit | 0 | 0 |
| … no quote shown | 6 | 3 |
| Mean noise per answerable question | 0.33 | 0.33 |
| Removed sentences: number | 9 | 1 |
| Removed sentences: checking | 6 | 2 |
| Removed sentences: unchecked | 0 | 0 |
| Repetitions | 3 | 1 |
| Same outcome | 10/10 (100%) | — |
| Same shown quotes | 10/10 (100%) | — |
| Same rating | 10/10 (100%) | — |
| First words, median (s) | 4.8 | 6.6 |
| First words, 90th percentile (s) | 7.8 | 9.8 |
| Total, median (s) | 5.1 | 6.6 |
| Total, 90th percentile (s) | 7.9 | 9.9 |
| Covered in part: correct | 9/9 (100%) | 3/3 (100%) |
| Calculation: correct | 9/9 (100%) | 3/3 (100%) |
| Calculation: answers showing a forbidden value | 0 | 0 |
| Follow-up question not answered: ended not found | 6/12 (50%) | 3/4 (75%) |

### In no share

| Figure | ollama/qwen3:8b | anthropic/claude-sonnet-5-5 |
|---|---|---|
| Left out, a question before them in their chat session having failed twice | 0 | 0 |
| Failed because the reranking model did not answer: no wrong answers | 0 | 0 |

### The figures a candidate is decided by: ollama/qwen3:8b

| Of | Figure | Every repetition | Repetition 1 | Repetition 2 | Repetition 3 | Spread |
|---|---|---|---|---|---|---|
| the set | Correct, of the answerable | 115/144 (80%) | 39/48 (81%) | 38/48 (79%) | 38/48 (79%) | 2.1 pp |
| the set | Incorrect, of the answerable | 11/144 (8%) | 3/48 (6%) | 4/48 (8%) | 4/48 (8%) | 2.1 pp |
| the set | Ended not found, of the answerable | 5/144 (3%) | 1/48 (2%) | 2/48 (4%) | 2/48 (4%) | 2.1 pp |
| the set | Answered, of the not covered | 0/0 (—) | 0/0 (—) | 0/0 (—) | 0/0 (—) | — |
| category follow_up | Correct, of the answerable | 25/30 (83%) | 9/10 (90%) | 8/10 (80%) | 8/10 (80%) | 10.0 pp |
| category follow_up | Incorrect, of the answerable | 5/30 (17%) | 1/10 (10%) | 2/10 (20%) | 2/10 (20%) | 10.0 pp |
| category follow_up | Ended not found, of the answerable | 2/30 (7%) | 0/10 (0%) | 1/10 (10%) | 1/10 (10%) | 10.0 pp |
| category follow_up | Answered, of the not covered | 0/0 (—) | 0/0 (—) | 0/0 (—) | 0/0 (—) | — |
| category other_words | Correct, of the answerable | 27/30 (90%) | 9/10 (90%) | 9/10 (90%) | 9/10 (90%) | 0.0 pp |
| category other_words | Incorrect, of the answerable | 3/30 (10%) | 1/10 (10%) | 1/10 (10%) | 1/10 (10%) | 0.0 pp |
| category other_words | Ended not found, of the answerable | 3/30 (10%) | 1/10 (10%) | 1/10 (10%) | 1/10 (10%) | 0.0 pp |
| category other_words | Answered, of the not covered | 0/0 (—) | 0/0 (—) | 0/0 (—) | 0/0 (—) | — |
| category several_parts | Correct, of the answerable | 21/30 (70%) | 7/10 (70%) | 7/10 (70%) | 7/10 (70%) | 0.0 pp |
| category several_parts | Incorrect, of the answerable | 0/30 (0%) | 0/10 (0%) | 0/10 (0%) | 0/10 (0%) | 0.0 pp |
| category several_parts | Ended not found, of the answerable | 0/30 (0%) | 0/10 (0%) | 0/10 (0%) | 0/10 (0%) | 0.0 pp |
| category several_parts | Answered, of the not covered | 0/0 (—) | 0/0 (—) | 0/0 (—) | 0/0 (—) | — |
| category several_pages | Correct, of the answerable | 19/27 (70%) | 7/9 (78%) | 6/9 (67%) | 6/9 (67%) | 11.1 pp |
| category several_pages | Incorrect, of the answerable | 0/27 (0%) | 0/9 (0%) | 0/9 (0%) | 0/9 (0%) | 0.0 pp |
| category several_pages | Ended not found, of the answerable | 0/27 (0%) | 0/9 (0%) | 0/9 (0%) | 0/9 (0%) | 0.0 pp |
| category several_pages | Answered, of the not covered | 0/0 (—) | 0/0 (—) | 0/0 (—) | 0/0 (—) | — |
| category procedure | Correct, of the answerable | 23/27 (85%) | 7/9 (78%) | 8/9 (89%) | 8/9 (89%) | 11.1 pp |
| category procedure | Incorrect, of the answerable | 3/27 (11%) | 1/9 (11%) | 1/9 (11%) | 1/9 (11%) | 0.0 pp |
| category procedure | Ended not found, of the answerable | 0/27 (0%) | 0/9 (0%) | 0/9 (0%) | 0/9 (0%) | 0.0 pp |
| category procedure | Answered, of the not covered | 0/0 (—) | 0/0 (—) | 0/0 (—) | 0/0 (—) | — |
| guarding questions | Correct, of the answerable | 18/18 (100%) | 6/6 (100%) | 6/6 (100%) | 6/6 (100%) | 0.0 pp |
| guarding questions | Incorrect, of the answerable | 0/18 (0%) | 0/6 (0%) | 0/6 (0%) | 0/6 (0%) | 0.0 pp |
| guarding questions | Ended not found, of the answerable | 0/18 (0%) | 0/6 (0%) | 0/6 (0%) | 0/6 (0%) | 0.0 pp |
| guarding questions | Answered, of the not covered | 6/12 (50%) | 2/4 (50%) | 2/4 (50%) | 2/4 (50%) | 0.0 pp |

### The figures a candidate is decided by: anthropic/claude-sonnet-5-5

| Of | Figure | Every repetition | Repetition 1 | Spread |
|---|---|---|---|---|
| the set | Correct, of the answerable | 42/48 (88%) | 42/48 (88%) | — |
| the set | Incorrect, of the answerable | 3/48 (6%) | 3/48 (6%) | — |
| the set | Ended not found, of the answerable | 2/48 (4%) | 2/48 (4%) | — |
| the set | Answered, of the not covered | 0/0 (—) | 0/0 (—) | — |
| category follow_up | Correct, of the answerable | 10/10 (100%) | 10/10 (100%) | — |
| category follow_up | Incorrect, of the answerable | 0/10 (0%) | 0/10 (0%) | — |
| category follow_up | Ended not found, of the answerable | 0/10 (0%) | 0/10 (0%) | — |
| category follow_up | Answered, of the not covered | 0/0 (—) | 0/0 (—) | — |
| category other_words | Correct, of the answerable | 9/10 (90%) | 9/10 (90%) | — |
| category other_words | Incorrect, of the answerable | 1/10 (10%) | 1/10 (10%) | — |
| category other_words | Ended not found, of the answerable | 1/10 (10%) | 1/10 (10%) | — |
| category other_words | Answered, of the not covered | 0/0 (—) | 0/0 (—) | — |
| category several_parts | Correct, of the answerable | 8/10 (80%) | 8/10 (80%) | — |
| category several_parts | Incorrect, of the answerable | 0/10 (0%) | 0/10 (0%) | — |
| category several_parts | Ended not found, of the answerable | 0/10 (0%) | 0/10 (0%) | — |
| category several_parts | Answered, of the not covered | 0/0 (—) | 0/0 (—) | — |
| category several_pages | Correct, of the answerable | 8/9 (89%) | 8/9 (89%) | — |
| category several_pages | Incorrect, of the answerable | 0/9 (0%) | 0/9 (0%) | — |
| category several_pages | Ended not found, of the answerable | 0/9 (0%) | 0/9 (0%) | — |
| category several_pages | Answered, of the not covered | 0/0 (—) | 0/0 (—) | — |
| category procedure | Correct, of the answerable | 7/9 (78%) | 7/9 (78%) | — |
| category procedure | Incorrect, of the answerable | 2/9 (22%) | 2/9 (22%) | — |
| category procedure | Ended not found, of the answerable | 1/9 (11%) | 1/9 (11%) | — |
| category procedure | Answered, of the not covered | 0/0 (—) | 0/0 (—) | — |
| guarding questions | Correct, of the answerable | 6/6 (100%) | 6/6 (100%) | — |
| guarding questions | Incorrect, of the answerable | 0/6 (0%) | 0/6 (0%) | — |
| guarding questions | Ended not found, of the answerable | 0/6 (0%) | 0/6 (0%) | — |
| guarding questions | Answered, of the not covered | 1/4 (25%) | 1/4 (25%) | — |

## Decision files

- ollama/qwen3:8b, complex_questions.toml: `evaluation/runs/VERcomplexlocal-quotes_c686150_2026-12-18/decisions.json`, `evaluation/runs/VERcomplexlocal-quotes_c686150_2026-12-18/quotes.jsonl`
- anthropic/claude-sonnet-5-5, complex_questions.toml: `evaluation/runs/VERcomplexcloud-quotes_c686150_2026-12-18/decisions.json`, `evaluation/runs/VERcomplexcloud-quotes_c686150_2026-12-18/quotes.jsonl`
