# 02: Hardening and scans (SR-16)

**Status:** ready-for-agent
**Blocked by:** 01
**Installation:** V0, read only. May run beside 03.
**Table 15 row:** authentication and web security (the SR-16 clauses)

## Procedure

1. **Containers**, on the running V0, by `docker inspect` of every container of project `wikiverify`: the wiki's
   own containers (API, worker, web client) run as a non-root user and with a read-only root file system; every
   container (proxy, database, runtime and the others included) has no-new-privileges and limits on memory and
   processors; debug modes off (API, web client: environment and start command). Then run
   `tests/test_deployment.py`.
2. **Libraries**: `npm audit --audit-level=high` in `frontend/`; `pip-audit` over the locked Python dependencies;
   keep both outputs whole.
3. **Images and libraries by the repository's own scanner**: `make scan` (Trivy); keep the output. Every entry of
   `.trivyignore.yaml`: its reason, its expiry date, whether it has expired today.
4. **Pipeline**: is there an automated build pipeline that runs the tests and the scans on every change
   (`.github/`, any other continuous-integration file, git hooks in the repository)? Report what exists.
5. **Inputs and queries** (SR-16's first clauses, by inspection plus the existing tests, run only these): every
   API input declared by a schema; no query text built from user input (search the code for string-built SQL);
   CORS restricted to the application's origin (also one request with a foreign `Origin` against V0).

## Criteria (verbatim clauses of Table 15; one row each in the report)

- container configuration as specified: own containers without administrator rights; their own files cannot be
  changed; no container can gain privileges; limits on the resources each container may use; debug modes off
- no critical or high-severity vulnerability in the JavaScript dependencies (npm audit, high threshold) or in the
  base images open for longer than 14 days, and none open at the time of the evaluation
- every known vulnerability in the Python dependencies fixed or covered by a documented exception
- dependency and image scans run on every change (SR-16); report beside it the result under the repository's
  later wording "before every release" (`docs/sr-16-report.md`)
- SR-16 itself: schema validation, parameterised queries, CORS restricted; exact versions of libraries and images
  fixed (lock files, image tags or digests)

ZAP is ticket 08's.

## Report

`evaluation/runs/V02-hardening_<commit>_<date>/`, as the spec requires. Proposes SR-16.
