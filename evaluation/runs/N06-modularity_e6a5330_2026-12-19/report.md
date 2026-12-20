# N06 Dummy provider adapter, module boundaries, tests, public API (NFR-08)

Commit: `verification` at e6a5330 (branched there; `verification` moved on to a8d356d meanwhile, no file of this
ticket touched). Adapter: branch `nfr-08-dummy-provider`, one commit 00e518a, **not merged**. Date 19 December 2026.
Models: none (the dummy provider and the tests' fakes). Build: none; a git worktree, `uv run pytest` against a
throwaway `pgvector/pgvector:0.8.7-pg18` container (`n06-pgvector`, no published port, removed at the end).
Installation: none. Duration: about 1 hour.

## Criteria

| # | Criterion (verbatim clause) | NFR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| N06-C1 | Table 15: "One adapter added and no other module changed." | NFR-08 | no | **not met** | `diff-stat.txt`, `adapter.diff`: 2 files added (the adapter `course_work/services/ai/dummy.py`, its tests `tests/test_a_dummy_provider.py`), **1 other module changed** (`course_work/services/ai/providers.py`, +9 lines, the kind's entry in `KINDS`). Strict reading (any other file changed): not met. Lenient reading (a registration entry only, no logic changed): met. The adapter itself works: `openapi-and-dummy-tests.txt`, 2 tests passed |
| N06-C2 | Table 4: "automated tests cover authorisation and the retrieval filter" | NFR-08 | no | **met** | `authz-retrieval-tests.txt`: 12 test files, 267 tests, 267 passed (authorisation 166, retrieval 101) |
| N06-C3 | Table 4: "every chat, retrieval and record function is available through the public API" | NFR-08 | no | **met** | `public-api.txt`: 114 calls of the web client, 114 in the OpenAPI document; 70 distinct calls of the harness to the wiki, 70 in the document; no fetch of the web client outside its API client; `openapi-and-dummy-tests.txt`: the document in the repository is the document the API builds now (3 tests passed) |

## Proposed rating per requirement (this ticket's criteria only)

| NFR | Rating | Reason |
|---|---|---|
| NFR-08 | **partially met** | The procedure was carried out; tests and public API are met, but adding the provider changed one module beside the adapter (the registry entry in `providers.py`), and three further places that know concrete kinds were left unchanged at a cost (finding F2). Under the lenient reading of C1 the rating would be fully met |

## The code change (C1)

`git diff --stat verification...nfr-08-dummy-provider`: 3 files, 176 insertions, 0 deletions.

| File | | Why |
|---|---|---|
| `course_work/services/ai/dummy.py` | added, 67 lines | the adapter: `DummyChatModel` (one fixed sentence naming quote 1; a request in a fixed structure, the content scan's verdict, answered with the structure's emptiest value) and `DummyEmbeddings` (16 numbers from the text's SHA-256). No network |
| `tests/test_a_dummy_provider.py` | added, 100 lines | its tests (below) |
| `course_work/services/ai/providers.py` | **changed, +9** | the entry `"dummy": Kind(...)` in `KINDS`: the class paths, and no key and no address handed to the clients. `KINDS` is the only way a kind becomes known: `check_provider` refuses a kind not in it, `factory.build_client` builds from it. It is code of the module that also holds the registry's rules, not a configuration file |

Usable: (1) a providers file with `kind = "dummy"` is accepted by `load_providers` (the import of the first start) and
`build_client` gives its clients, which answer, embed and pass the content scan; (2) over HTTP a system
administrator registers the provider and its two models (`POST /admin/providers`, `.../models`), a hub is created
with its embedding model and chooses its answering model (`PATCH /hubs/{id}/models`), a page is indexed by the
worker with the dummy's vectors and scanned by the dummy, a question gets the dummy's sentence as a verified sentence
with the page's text as its quote, and no other provider's model receives anything. Neighbouring files still pass
(importing the providers file, registering providers and models, temperature, every model asked of one module,
no test file imports another: 62 passed with the two new ones).

The earlier attempt (`origin/evaluation-09-dummy-provider`, 746a25d) had the same shape: adapter, `KINDS` entry,
test. Its adapter would not serve the current build: its answer names no quote (every sentence would be dropped) and
it cannot answer the content scan's structure.

## Module boundaries (`imports.txt`, by `imports.py`)

110 modules. Packages: top (`course_work/*.py`), `routers`, `services.*` (single files), `services.ai`,
`services.attachments`, `services.pages`, `services.rag`, `services.search_index`.

- `services.ai` imports only the top level and single service files; nothing in `course_work/` imports a provider's
  library: the four LangChain provider packages are named only as class paths in `providers.KINDS` and loaded by
  `importlib` in `factory._resolve_class`.
- **The seam**: `model_giver.ModelGiver.model(hub_id, use)` / `.reranking_model()` / `.checking_model()` give a
  client; `factory.build_client(provider, model, use)` builds it from `KINDS`. Callers (`rag.answering`,
  `rag.ai_retrieval`, `search_index._index`, `content_scan`, routers) use the LangChain core interface only
  (`astream`, `with_structured_output`, `aembed_documents`, `aembed_query`). `rag` and `search_index` import
  `factory` for the enum `Use`, never `build_client`.
- **Modules that name a concrete kind in code**: `services.ai.providers` (all, the registry),
  `services.ai.factory` (`"ollama"`: `reasoning=False`, the internal authority's certificate),
  `services.ai.serving` (`ollama`, `tei`, `openai`, `anthropic`, `google`: how each lists its models),
  `services.ai.registering` (`"tei"`: its address never changes), `default_models` (`"ollama"`: `make models`).
  Outside Python: `frontend/app/(wiki)/admin/providers/page.tsx:201` (`KINDS`, the options of the kind field), and
  prose in `providers.example.toml` and `README.md`.
- No package outside `services.ai` and `default_models` knows a concrete provider.

## Tests of authorisation and the retrieval filter (C2)

Run of these files only, on the adapter's branch: 267 passed, 0 failed, 230 s.

| Authorisation | Tests |
|---|---|
| `test_hub_access.py` (the hub access module, every role) | 44 |
| `test_the_permission_table.py` (every cell of the permission table over HTTP) | 42 |
| `test_auth_hubs_pages.py` | 34 |
| `test_who_moves_and_deletes_a_page.py` | 17 |
| `test_not_found.py` (another hub's objects answer as absent) | 11 |
| `test_another_persons_chat_session.py` | 7 |
| `test_who_sees_which_version.py` | 7 |
| `test_every_route_under_a_hub_asks.py` (walks the application's own routes: a non-member is refused by each) | 2 |
| `test_another_hubs_attachment.py` | 2 |

| Retrieval filter | Tests |
|---|---|
| `test_search_index.py` (among them: search stays inside the hubs it is given, by meaning and by words; no hubs, nothing found and no provider called; passages of another embedding model never candidates; current versions only; deleted pages skipped) | 71 |
| `test_chat.py` (a message searches the session's hub only; never draws on hubs the user cannot read; a session follows its owner's membership) | 17 |
| `test_what_the_answering_model_is_given.py` (every search told who asks and looks in the hub alone) | 13 |

## Public API (C3, `public-api.txt`, by `public_api.py`)

OpenAPI 3.1.0, title "Wiki", version 0.1.0, 118 operations (`frontend/lib/api/openapi.json`, equal to the document
the API builds: `test_the_frontends_copy_of_the_document_is_the_document_now` passed). Routes outside the document:
`/openapi.json`, `/docs`, `/redoc` only.

Web client: every request goes through `frontend/lib/api/client.ts` (no other `fetch`, `EventSource` or `/api/`
address in `app`, `components`, `lib`): 114 calls, all operations of the document. Chat, retrieval and records:

| Function of the web client | Operation | Also the harness |
|---|---|---|
| `chat.limits` | `GET /chat/limits` | |
| `chat.listSessions` | `GET /chat/sessions` | |
| `chat.createSession` | `POST /chat/sessions` | yes |
| `chat.getSession` | `GET /chat/sessions/{session_id}` | |
| `chat.renameSession` | `PATCH /chat/sessions/{session_id}` | |
| `chat.deleteSession` | `DELETE /chat/sessions/{session_id}` | |
| `chat.sendMessage` (retrieval and answer; the quotes arrive in the stream) | `POST /chat/sessions/{session_id}/messages` | yes |
| question records: list | `GET /hubs/{hub_id}/question-records` | yes |
| question records: export | `GET /hubs/{hub_id}/question-records/export` | yes |
| gap report | `GET /hubs/{hub_id}/gap-report` | yes |
| question-records period | `GET`, `PUT /admin/question-records-period` | yes |
| security events | `GET /admin/security-events` | yes |
| usage | `GET /admin/usage` | yes |
| attachment and source download | `GET /hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}/download`, `.../versions/{version_number}/download` | |

The other calls of the web client and the 70 distinct calls of the harness, each with its operation, are in
`public-api.txt`. Operations of the document no client calls: `POST /admin/reindex`, `GET /health`,
`GET /users/{user_id}/personal-data`; `POST /users/{user_id}/pseudonymise` is called by the harness only. The
harness's one address outside the document, `GET /api/v1/search`, is Mailpit's, not the wiki's. Nothing the web
client does is outside the public API.

## Findings

- **F1 (C1). A new kind cannot be added without changing `providers.py`.** `KINDS` is a literal dictionary; nothing
  discovers an adapter. Steps: add `dummy.py` alone, register a provider with `kind = "dummy"`: refused by
  `check_provider` ("its kind 'dummy' is none of openai, anthropic, google, ollama, tei"; read from the code, not
  run). The change needed is 9 lines and no logic. `adapter.diff`.
- **F2 (C1). Three more places know the kinds; left unchanged, each costs something for a new kind:**
  - `services/ai/serving.py:_served`: no way to ask a kind it does not list; every model of the dummy provider is
    saved with the warning "could not be asked whether it serves the model ... (ValueError)". Asserted in
    `tests/test_a_dummy_provider.py`. A kind that should be asked needs a branch there: a second changed module.
  - `frontend/app/(wiki)/admin/providers/page.tsx:201`: the kind field offers `ollama, openai, anthropic, google,
    tei`. A provider of a new kind cannot be registered on the administration page, only by the providers file of
    the first start or by the API directly (read from the code; the page was not run). Offering it needs a changed
    file of the web client.
  - `services/ai/factory.py`: what is special to a kind beyond the fields of `Kind` is written as
    `provider.kind == "ollama"`; an adapter with such a need changes `factory.py` too.
- **F3. No developer documentation says how a provider is added.** `guides/` (operator's and user's guide; in the
  main checkout, not in the branch's tree) does not; `docs/adr/` holds 0001 to 0003 and 0029 to 0032, while the code
  refers to `docs/adr/0014` and `0027` (models and the registry), which are absent; `course_work/services/ai/` has
  no README. The way was read from the module docstring of `providers.py` and the class `Kind`.
- **F4 (note, C3).** There is no retrieval operation of its own: retrieval is reachable only as part of
  `POST /chat/sessions/{session_id}/messages`. The web client has none either, so the clause holds as worded.

## Decisions

- C1 is rated by the strict reading, the closest to Table 15's words ("no other module changed"); the lenient
  reading and its result stand beside it.
- The adapter was written against the current interfaces, not copied from 746a25d (see above). Its embedding
  dimensions are fixed at 16, which the registration must state; `factory` hands a client no dimensions.
- The frontend's list of kinds and `serving.py` were **not** changed: the point of the procedure is what the
  smallest working change is. The cost is F2.
- In the HTTP test the tests' fake registry (`tests/fakes.py`, unchanged) builds a fake per known provider name; the
  test wraps its `build` so the dummy's clients are built by the wiki's own `build_client`.
- Authorisation and retrieval-filter tests were chosen by name and docstring; the whole suite was not run (rule 4).
- "Function of the harness" is taken as every HTTP call to the wiki in `evaluation/harness/*.py` (tests left out),
  found by pattern; a call whose path is built in a variable is not seen by the script.
- `run.toml` is not written: nothing was measured.
- **Deviation: the subagent could not commit on `verification` nor write this file.** Its worktree isolation refused
  every write and git command in the main checkout. `verdict.toml` is committed alone on branch `n06-report`
  (d482ccd, from `verification` at a8d356d); this report was handed to the orchestrator as text.

## Changes to the wiki / to the harness

- None on `verification`. Branch `nfr-08-dummy-provider`: 00e518a `feat: a provider kind "dummy" ...` (the subject
  of the inspection, not merged).
- Harness: none. The two scripts of this report (`imports.py`, `public_api.py`) lie in this folder, uncommitted.

## Commands

    git checkout -b nfr-08-dummy-provider verification          # e6a5330, in the worktree
    docker run -d --name n06-pgvector -e POSTGRES_PASSWORD=postgres pgvector/pgvector:0.8.7-pg18
    docker exec n06-pgvector psql -U postgres -c 'create database course_work_test'
    export WIKI_TEST_DATABASE_URL=postgresql://postgres:postgres@<container address>:5432/course_work_test
    uv run pytest tests/test_a_dummy_provider.py tests/test_importing_the_providers_file.py \
      tests/test_registering_providers_and_models.py tests/test_temperature.py \
      tests/test_no_test_file_imports_another.py tests/test_every_model_is_asked_of_one_module.py     # 62 passed
    git commit                                                   # 00e518a
    git diff --stat verification...nfr-08-dummy-provider         # diff-stat.txt, adapter.diff
    python3 imports.py .                                         # imports.txt
    uv run pytest tests/test_hub_access.py tests/test_every_route_under_a_hub_asks.py \
      tests/test_the_permission_table.py tests/test_auth_hubs_pages.py tests/test_another_hubs_attachment.py \
      tests/test_another_persons_chat_session.py tests/test_not_found.py tests/test_who_sees_which_version.py \
      tests/test_who_moves_and_deletes_a_page.py tests/test_search_index.py tests/test_chat.py \
      tests/test_what_the_answering_model_is_given.py -q -rA     # authz-retrieval-tests.txt, 267 passed
    python3 public_api.py .                                      # public-api.txt
    uv run pytest tests/test_the_openapi_document.py tests/test_a_dummy_provider.py -q -rA   # 5 passed
    docker rm -f n06-pgvector
