# The log inventory

Everything an installation of the wiki (`compose.production.yaml`, started through the `Makefile`) writes down about
what happened in it: what is written, in which format, where it goes, who can read it, how long it is kept and what
ends it, and what must never be in it. Nothing in the project writes a log anywhere this document does not name;
`tests/test_log_inventory.py` fails when a service is missing here, when a service's log is not bounded, or when a
part of the wiki is given a log file, so a change of the deployment that forgets this document does not pass.

There are two kinds, and they are kept apart on purpose:

- **The wiki's own records**, rows of the database: security events and question records, with the usage counted
  from them. They are what an investigation reads. The wiki decides who reads them, and no running part can change
  them.
- **The containers' logs**: what each process writes to its standard output and standard error, kept by Docker. They
  say why something fails. The wiki gives them no protection of its own beyond what is below.

## The wiki's own records

| Record | What it holds | Format | Where it is | Who reads it | Kept | Never in it |
| --- | --- | --- | --- | --- | --- | --- |
| Security events (table `security_events`) | One row for each act that matters to the wiki's security (GLOSSARY, "Security event"): the kind of act, who acted, what it was about, the hub, how it ended, the network address, the time by the database's clock, and a few short values of its kind. | Typed columns; the time is `timestamptz`; the values of its kind are a closed set per kind, checked by `course_work/security_events.py`. | The database, volume `wiki_postgres-data`. Each committed event is also written as one line to the log of the container that recorded it (`api`, or the command run by the operator). | System administrators, on the page Security events (`/admin/security-events`); reading them is not itself an event. The operator, as the database's owner or superuser. | For ever: nothing removes an event, and the database refuses to change or remove one, whatever the account. The table grows without bound. | A question, an answer, or any text a user wrote; a password, a code, a token of a link, a key. |
| Question records (table `question_records`) | One row for each question asked of the assistant (GLOSSARY, "Question record"): who asked, where, the question and the answer, what was found, how long it took, how much text went to the model and came back, and how it ended. | Typed columns. | The database, volume `wiki_postgres-data`. | A hub's administrators, its records, without who asked; its editors, only the questions that ended "not found" (the gap report); a system administrator, no text of any question. The operator, as the database's owner or superuser. | For the period a system administrator sets for the whole wiki (365 days until set), counted from when the question was asked. The worker removes those past it, once an hour, as the account `wiki_expirer`; until then no account changes or removes one. | The text of the passages found (the versions they came from are named instead); a password, a token, a key. |
| Usage | The questions asked and the tokens that went in and out, per hub and per person over a period (GLOSSARY, "Usage"). | Counted from the question records when asked for; not stored. | Nowhere of its own. | System administrators, on the page Usage (`/admin/usage`), as numbers and names. | As long as the question records it is counted from. | A question or an answer. |

Both tables are in every backup (`make backup`), which is encrypted to the backup recipient before it leaves its
container and is kept in `./backups` for as long as the operator keeps the file. A restored backup brings back the
records as they were when it was made.

## The containers' logs

### Where they go, for every container

- **Destination.** The standard output and standard error of the container's process, taken by Docker's `json-file`
  logging driver, which every service of `compose.production.yaml` and of the demonstration's `compose.demo.yaml`
  names for itself (the one exception is `backup`, below). No service is left to the Docker daemon's default driver,
  so the setting of the server's Docker does not decide where the wiki's logs go.
- **The files.** `<Docker's data>/containers/<container id>/<container id>-json.log` on the server, `/var/lib/docker`
  unless the server's Docker is told another folder. One JSON object a line: the text (`log`), which of the two
  streams it came on (`stream`), and the time Docker received it, in UTC (`time`). `make logs` shows them
  (`docker compose logs --timestamps` adds that time to each line).
- **Bounded.** A file is closed at `LOG_MAX_SIZE` (10 MB until set in `production.env`) and the oldest is removed
  once there are `LOG_MAX_FILES` (5): a container keeps at most 50 MB of its output, the latest. Before this document
  the services named no logging configuration at all: the daemon's default applied, which keeps everything in one
  file without limit.
- **Kept until.** By size only, as above; no period of time is promised. The files are removed with their container:
  `make down` removes every container and so every container's log, and `make up` or `make upgrade` removes the log
  of each container it makes anew (one whose image or configuration changed). A log that must outlive its container
  has to be shipped (below).
- **Who reads them.** The server's root, and whoever on the server may use Docker (which is root in effect). The files
  are root's alone. No user of the wiki reaches them, and no page or route of the wiki shows them.
- **Not changed by the wiki.** No container is given Docker's files or its socket, so no part of the wiki can read,
  change or remove a container's log, its own included. Whoever is root on the server can.
- **Shipped to.** The log destination, where the installation names one: see
  [Shipped to a separate system](#shipped-to-a-separate-system).

No container writes a log file inside itself or into a volume. The wiki's own containers run on a read-only file
system; their only writable places are in memory (`/tmp`, the web client's image cache) and the attachments volume,
and nothing in `course_work/` gives the logging a file, a socket or an outside service. Requests are not traced to
an outside service: the API refuses to start when `LANGSMITH_TRACING` or `LANGCHAIN_TRACING_V2` is switched on. The
web client sends no telemetry (`NEXT_TELEMETRY_DISABLED`).

### The containers that stay

| Service | What it writes | Format | Never in it |
| --- | --- | --- | --- |
| `proxy` | The reverse proxy (Caddy): its start, its certificates being issued and renewed, and each request that fails at it (the API or the web client not answering), with the request's address, method, headers and the client's network address. It keeps no log of the requests it serves: the `Caddyfile` has no access log. | JSON, one object a line, the time as seconds since 1970 (`ts`). | The session cookie and the `Authorization` header (Caddy writes `REDACTED` for them); the token of an emailed link (the `Caddyfile` writes `REDACTED` for the `token` of an address and leaves out the `Referer` header). |
| `web` | The web client (Next.js): its start, and the errors of rendering a page on the server. No line for a request. | Plain text, as Node writes it; no time of its own. | It holds no secret and no setting, and is sent none it could write. |
| `api` | The API (uvicorn, with its default logging configuration). On standard output one line for each request: the client's address as the reverse proxy reports it, the method, the path with its query, the status. On standard error: the server's start and stop, an error that was not handled with its traceback, and the wiki's own lines of level warning and above, which are each committed security event as one line (kind, outcome, object, hub, actor, address, time with offset, values) and the warnings and errors named in the code (a model that cannot be reached, a mail that could not be sent, a setting that is ignored). | Plain text. A request line: `INFO:     <address>:<port> - "<method> <path> HTTP/1.1" <status>`. The wiki's own lines: the message alone. No time of its own except inside a security event's line; Docker's time stands for it. | A question, an answer or any text a user wrote (`tests/test_no_question_text_in_the_log.py`); a password, a code, a session, a token of a link, an access key or a data key. These travel in the body, in a cookie or in a header of a request, none of which is logged; a path and its query hold ids, dates, values of enumerations and the names of providers and models. |
| `worker` | The indexing worker: its start, the indexing work that failed and will be tried again, question records being removed that failed, and the lines of level info and above of the libraries it uses (the document converter among them), with a traceback where something failed. | Plain text: `<date and time> <level> <logger>: <message>`. The time is the container's clock, which is UTC, written without an offset. | The text of a page or an attachment; an access key or a data key; the address a provider was asked at (the HTTP client's line for each request is switched off in `course_work/worker.py`). |
| `postgres` | The database: its start and stop, checkpoints, a sign-in that failed (the account's name), and every statement that failed, with its text and the detail of the refusal. It logs no statement that succeeded, no connection and no slow statement (the image's defaults: `log_statement` none, `log_min_duration_statement` off, the logging collector off, so everything goes to standard error and no file under the data folder). | Plain text: `<date and time> UTC [<process>] <level>:  <message>`. | A password: the only statements that hold one are those of `make setup` that give the wiki's accounts their passwords, and `course_work/database_accounts.py` tells the database to write no statement while they run. The values of the wiki's other statements are sent beside the statement and are not logged with it. |
| `ollama` | The local model runtime: its settings at start, the loading and unloading of a model, and one line for each request with its path, status and duration. | Plain text, as the runtime writes it, with its own time. | The text sent to a model or the text it gave back. The runtime writes them only when told to debug (`OLLAMA_DEBUG`), which no file of the project sets and the test refuses. |
| `reranking` | The reranking model's service (TEI): its arguments at start, the model being loaded, and one line for each request with its durations. | Plain text, as TEI writes it, with its own time. | The sentences it was sent to score. |
| `checking` | The checking model's service (TEI): as `reranking`. | As `reranking`. | The sentences it was sent to check. |
| `clamav` | The malware scanner (ClamAV's `clamd`): its start, the signatures loaded and reloaded, and a line for each file it reports, with the signature's name. | Plain text, as ClamAV writes it, with its own time. | The bytes or the name of a file: it is sent bytes alone and knows no attachment, page or person. |
| `signatures` | The fetching of the scanner's signatures (ClamAV's `freshclam`): each check of the mirror and each database fetched. | Plain text, as ClamAV writes it, with its own time. | Nothing of the wiki's reaches it: it is given no secret and no data. |
| `log-shipper` | Only where a log destination is named (profile `logs`). The log shipper (Fluent Bit): its start, each connection to the log destination that failed and each retry. | Plain text, as Fluent Bit writes it, with its own time. | A line of another container's log, which it sends and does not repeat; the key of its client certificate. |
| `mailpit` | The demonstration only (`compose.demo.yaml`), never an installation. The mail catcher: its start, and a line for each message it received. The messages themselves are not a log: it keeps them, in the container, for whoever opens its screen on the server. | Plain text, as Mailpit writes it, with its own time. | Nothing is promised of it: it is for showing the wiki, and the links in the mail it catches open accounts. |

### The commands run once

Each is a container started by a command of the `Makefile` with `docker compose run --rm`: what it writes goes to
the terminal of the operator who ran it, and to the same bounded `json-file` log, which is removed with the
container when the command ends. So nothing of it is kept on the server afterwards, unless the operator keeps the
terminal's output.

| Service | Run by | What it writes | Never in it |
| --- | --- | --- | --- |
| `tls-front` | every start of the wiki | Nothing, unless the copying of the TLS front into its volume fails: then the refusal. | A certificate's key: it is given none. |
| `accounts` | `make setup` | That the accounts are ready and who owns the database, or the refusal. | A password of an account, in its own output or in the database's log (above, `postgres`). |
| `migrate` | `make setup`, `make upgrade` | The migrations run, one line each: `<level> [<logger>] <message>`, to standard error (`alembic.ini`). | A row of the database. |
| `admin` | `make admin` | Its questions in the terminal, then the new system administrator's email address, or the refusal. | The password typed, which is not shown. |
| `default-models` | `make models` | On standard output the names of the default models, which `make` reads; on standard error which default is another provider's and so not fetched. | An access key. |
| `models` | `make models` | The fetching of each model, as the runtime's command shows it. The runtime started beside it for the fetching writes nowhere (`/dev/null`). | Nothing of the wiki's reaches it: it is given no secret and no data. |
| `tei-models` | `make models` | The fetching of the two models from Hugging Face, as its client shows it. | Nothing of the wiki's reaches it: it is given no secret and no data. |
| `backup` | `make backup` | Its standard output is the backup itself, encrypted, which `make` writes to `./backups`: it is not a log, and the service's logging driver is `none`, so Docker keeps no copy of it. A refusal goes to standard error, to the terminal or to whatever scheduled the command. | Anything unencrypted of the database or the attachments; a data key. |
| `restore` | `make restore` | That the database and the attachments are those of the backup, or the refusal. | The private key, which it is handed on its standard input and never writes out. |

The commands run inside the running `api` container (`docker compose exec api python -m course_work.re_encrypt`,
`... course_work.reset_authenticator`) write to the operator's terminal only: Docker keeps the output of an `exec`
in no log. What they did is kept as a security event, recorded as the operator's.

## Shipped to a separate system

Nowhere, unless the installation names a log destination (`WIKI_LOG_DESTINATION_HOST` in `production.env`; README,
"Sending the logs away"; `docs/adr/0032`): a log system the organisation runs on another machine, which takes syslog
over TLS (RFC 5424 and 5425) and asks the sender for a certificate. Without one neither the wiki's own records nor
the containers' logs leave the server, except inside a backup, and whoever is root on the server can remove the
containers' logs, and the security events too by removing the database.

| Log | Shipped to | How | Kept there |
| --- | --- | --- | --- |
| The containers' logs | the log destination, where one is named; otherwise nowhere | By `log-shipper`, which reads the `json-file` driver's files read-only: facility 16, message id `process-log`, the container's name as the application. Lines read and not yet sent wait in the volume `log-shipper-state`, 256 MB at most. Sent at least once; lines the destination refused after they were written can be lost (README). | As long as the log destination keeps them: the wiki does not decide it. |
| Security events | the log destination, where one is named; otherwise nowhere | By `worker`, each event as JSON with the columns of its row, in the order of their ids: facility 13, message id `security-event`. An event not yet sent waits as a row of the table `unsent_security_events`, which holds its id alone; sent at least once. | As above. |
| Question records | nowhere, and not meant to be: they hold what people asked | - | - |

Every container stays on the `json-file` driver: the log shipper reads its files, so another driver would send
nothing. The bounds of a log (`LOG_MAX_SIZE` times `LOG_MAX_FILES`) are also how much of a container's log outlasts
a time the shipper is not running.

## What this inventory does not promise

- **No period of time for the containers' logs.** They are kept by size and end with their container (above).
- **No common format.** Each process writes its own; only Docker's time and stream are the same for all. The
  security events are the only records with a fixed structure.
- **The text of an error is not screened.** A traceback (`api`, `worker`) carries the message of the library that
  failed, and the database's log carries the detail of a refused row, which can name the value that broke a rule (an
  email address already taken, for one). The rules above are kept for what the wiki itself writes; nothing reads the
  logs afterwards to look for what should not be there.
- **What the third-party images write** (`ollama`, `reranking`, `checking`, `mailpit`, the fetching of models) is
  described as their releases named in the compose files behave with the settings given; no test reads their output.
- **Outside the project.** The Docker daemon's own log and the server's journal are the operator's, as are the
  terminal and the mail of whatever schedules `make backup`.
- **The development project** (`compose.development.yaml`) is not an installation and is outside this inventory: its
  containers take the Docker daemon's default logging, and the API and the worker write to the terminal they were
  started in.
