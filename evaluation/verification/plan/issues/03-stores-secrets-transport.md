# 03: Stores at rest, secrets, transport (SR-09, SR-10, SR-11)

**Status:** ready-for-agent
**Blocked by:** 01
**Installation:** V0, read only. May run beside 02. The refused start-ups use a project of their own,
`wikiverify-secrets`, that publishes no ports, and are removed afterwards.
**Table 15 rows:** stores, secrets, error handling, confidentiality (SR-09, SR-10 clauses); authentication and
web security (TLS clauses)

## Procedure

**SR-09**
1. Compose inspection and a port scan of this computer from outside the Compose networks (all TCP ports of the
   host's addresses): only the proxy's 80 and 443 answer (the demonstration's mail catcher on 127.0.0.1:8025 is
   the demonstration's, say so); the database and the attachment store are reachable from no address of the host.
2. Database roles as the database itself reports them (`pg_roles`, table owners, grants, `rolbypassrls`,
   `rolsuper`): separate roles for API, worker and retention job, each with only the rights it needs; no role used
   by a running component owns tables; which secret file each running container is given, and that none is given
   the owner's or the superuser's address.
3. Encryption: the host's disk (LUKS: `lsblk`, and the repository's own check, `disk-check.sh`); an attachment
   file read straight from the volume is not its plaintext; authenticator secrets in the database are not
   plaintext; state exactly what is encrypted by what (ADR on encryption at rest) and what relies on the disk.
   Earlier evidence: `evaluation/runs/SR09_8b383b6_2026-12-06/` (cite, and run again on this commit).
4. Every API response type that carries passages, search results, references or records, fetched from V0 as each
   role: no embedding vector in any (also search the OpenAPI document for a vector field).

**SR-10**
5. In the running containers: each secret is a file, mounted read-only, not an environment variable
   (`docker inspect` environment and mounts; try to write the file from inside).
6. Start-up refused: for every secret of the Makefile's `SECRET_FILES` and the provider key, start once with the
   file missing and once with a default or empty value; each must refuse to start and name the secret.
7. No secret in: the image layers (`docker history --no-trunc`, and a search of the exported file systems for the
   values of the installation's secrets), the repository's history (search git for the values and for key
   patterns), the logs of every container of V0, error responses (provoke errors, see what comes back).
8. The administration interface stores only references to the secret files (API responses and database rows of
   provider settings). Rotation is documented (operator guide).

**SR-11**
9. At the proxy: protocol versions accepted and refused (TLS 1.0 and 1.1 refused, 1.2 and 1.3 accepted, 1.3
   preferred), by `openssl s_client` per version; HSTS on a page and on an API response; plain HTTP redirected.
10. Cloud provider connections: certificate validation on and TLS 1.2 or higher, by inspection of the client code
    and settings and by one live test: point the provider's host at a server with a certificate the container does
    not trust (inside project `wikiverify-secrets` only) and show the call fails.
11. Internal network: which networks are internal, which containers are on which; no service but the proxy is
    reachable from outside (step 1).

## Criteria (verbatim clauses of Table 15)

- neither the database nor the attachment store reachable from outside the internal network
- separate least-privilege roles, none used by a running component owning the tables
- volumes encrypted
- no embedding in any API response
- start-up refused (missing or default secret)
- no secret in images, repository, logs or error responses
- TLS configuration as specified, including the validation of cloud providers' certificates
- SR-10's own clauses not named in Table 15: secrets as files the application cannot change; references only in
  the administration; rotation documented

## Report

`evaluation/runs/V03-stores-secrets-transport_<commit>_<date>/`. Proposes SR-09, SR-10, SR-11 (SR-11 without
the ZAP part, which is 08's).
