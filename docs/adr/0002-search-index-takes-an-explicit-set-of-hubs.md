---
status: accepted
date: 2026-11-09
---

# The search index searches the hubs it is given; the caller decides access

The search index (`course_work/services/search_index`) finds passages inside an explicit set of hub ids and does not know about users, global roles or hub roles. Whoever asks for a search first works out which hubs the user may read and passes exactly those; the argument is required and there is no "all hubs" default. We chose this so the index has no dependency on the request-level access helpers in `deps.py` (which raise `HTTPException`), and so a database error during an access check can no longer be mistaken for "no access" and silently return nothing.

## Considered options

- **The index takes a `User` and checks access itself.** This is how the retriever worked before. It imported `deps.require_hub_access` and wrapped it in `except Exception: return []`, hiding real failures, and it tied a storage-and-ranking module to FastAPI error types.
- **Chosen: the index takes hub ids.** Access is resolved once, in the caller, in domain terms.

## Consequences

- Every caller of `search` is responsible for narrowing the hub set. Today there is one (`retrieve_context` in `services/rag/ai_retrieval.py`). A new caller that passes hub ids it has not checked leaks content across hubs, so review any new call site for this.
- An empty hub set returns no passages without calling the embedding provider.
