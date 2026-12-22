---
status: accepted
date: 2026-12-18
---

# The database takes connections over TLS only, under a certificate of the installation's own; an installation sends no mail in the clear

The verification against ASVS 5.0.0 rated V12.3.1 (an encrypted protocol for every connection, with no fallback to clear text) not met. Two of its findings are not HTTP between services: every connection to PostgreSQL went unencrypted over the Docker network `internal`, and the mail server could be set to the TLS mode `none`. This decision closes those two. The HTTP hops between the reverse proxy, the API, the web client, the local model runtime and the two TEI services are decided under V12.3.3, not here.

**The database.** `make secrets` makes, beside the other secret files, one self-signed certificate for `postgres`, the name the database answers on inside the project, and its private key (`database-certificate.sh`, with the host's `openssl`; valid for ten years). The database is started with TLS on, TLS 1.3 at least, and with `pg_hba.conf` from the repository, which admits a network connection only as `hostssl` and refuses `hostnossl` by name. Both are given on the database's command, so they hold whatever configuration lies in the data volume. Every container that is given a database address is also given the certificate and two environment variables, `PGSSLMODE=verify-full` and `PGSSLROOTCERT`, which asyncpg (the API, the worker, the expirer, the migrations, the accounts and administrator commands) and libpq (`pg_dump`, `pg_restore`) both read. So each side refuses on its own: a client that would connect without TLS is refused by the database, and a client told to verify connects to nothing that does not show this certificate under this name.

**Mail.** Anywhere but in development the TLS mode `none` is refused twice: when a system administrator sets it (422), and each time a mail is to be sent, before a connection is opened, in the one method all of the wiki's mail leaves through. The second catches what the first cannot: a setting saved before the rule, and the values in force until one is set. The one exception is the mail catcher of the demonstration: the host `mailpit` on port `1025`, and only where the API is given `WIKI_MAIL_CATCHER=true`, which `compose.demo.yaml` alone does; the API warns of it at each start.

## Considered options

- **TLS in each database address (`?sslmode=verify-full&sslrootcert=...`).** It would put the rule where the verification looked for it. Rejected: SQLAlchemy hands the query of an address to asyncpg as arguments, and asyncpg takes `ssl`, not `sslmode`, while libpq takes `sslmode`, not `ssl`; one address cannot serve both. And the addresses are secret files `make secrets` never overwrites, so an existing installation would have to rewrite five of them by hand.
- **A setting of the wiki's own that builds the TLS context in code.** Rejected: it would cover the engine and leave out whatever connects another way (the accounts command's own connections, `pg_dump`, `pg_restore`, a later command), each needing the same care again. The two `PG...` variables are read by every client there is, in one place of the Compose file, and a test holds every service with a database address to them.
- **An authority of the installation's own that signs the database's certificate.** Rejected for now: with one server and one name there is nothing a second certificate would add, and the authority's key would be one more secret to guard. The certificate is its own authority; the clients trust that one file.
- **TLS configured in the data volume (`postgresql.conf`, `pg_hba.conf` there).** Rejected: the volume of an existing installation was initialised without it, and a file there is changed by hand and survives no check. On the command it is the same for a new installation and an upgraded one, and the deployment tests read it.
- **Mail: keeping `none` with a warning,** as the verification found it (an accepted gap). Rejected: invitations and reset links are credentials in transit.
- **Mail: a setting that names any host allowed in the clear.** Rejected as wider than needed: it would be a way to send to a real server unencrypted. The exception names one host and port in code, which resolve only inside the demonstration's project.
- **Mail: giving the mail catcher a certificate** so that the demonstration sends over TLS too. Possible (Mailpit can take one), and it would remove the exception; left out because it changes how the evaluation's installation is set up (host `mailpit`, port `1025`, TLS mode `none`), which is frozen.

## Consequences

- The host needs `openssl` for `make secrets`.
- An installation from before this decision is upgraded by `make upgrade` alone, which writes the two missing files and no other secret. The database is started anew with TLS by the migration's container, so the old version's API and worker, which cannot connect any more, are out until the last step restarts them: this one upgrade interrupts the wiki for the time its migrations take. Until the files are written, every other command stops naming the missing one.
- After that upgrade an installation whose mail settings say `none` sends no mail until a system administrator sets `starttls` or `tls`. This is meant: the alternative is to keep sending links in the clear without anyone having decided to.
- The certificate ends after ten years, and is replaced by deleting the pair and running `make secrets`, `make down`, `make up`. Nothing warns before it ends.
- The private key is readable by all inside `./secrets` (0444, in a folder that is the operator's alone), as the database addresses with their passwords are: a container is handed the file, not the folder. PostgreSQL takes a key only from a file of its own user's, so the database's container copies it, as root, into memory before the image's own start-up runs.
- The socket inside the database's container stays without a password (`local ... trust`), as the image ships it: it is not a network connection, and the health check and the image's start-up use it.
- The Python containers are given `production.env` whole, and PostgreSQL's clients read every `PG...` variable. The two the project sets win over the file; another one set there (`PGSSLCERT`, `PGHOST`) would change how they connect, and the documentation says to set none.
- The development project and the tests still connect to 127.0.0.1 without TLS.
- An operator who sets `WIKI_MAIL_CATCHER=true` in `production.env` and has a host called `mailpit` on the wiki's networks has made the exception their own; the start-up warning is what shows it.
