# Wiki

A Confluence-like knowledge base: people organise pages into hubs, keep every edit as a version, attach files, and ask a chat assistant questions grounded in hub content.

A FastAPI backend, a Next.js frontend, and PostgreSQL 18 with pgvector. Everything runs on one machine, and attachments are files on disk. An installation is one Docker Compose project behind a reverse proxy, started by `make up`: see [Deployment](#deployment). For working on the code, the API, the worker and the web client are started by hand beside a second Compose project that holds only the database, a mail catcher and the local model runtime: see [Development setup](#development-setup). The project's vocabulary is in [GLOSSARY.md](GLOSSARY.md), and the reasons behind its less obvious decisions are in [docs/adr](docs/adr).

## Development setup

This is the set-up for working on the code, over plain HTTP on the developer's own machine. Its Compose file is `compose.development.yaml` (`compose.yaml` before the deployment existed), so every command names it with `-f`. To install the wiki for people to use, see [Deployment](#deployment).

You need Docker, [uv](https://docs.astral.sh/uv/) and Node.js.

1. Start the database, the mail catcher and the local model runtime (Ollama):

   ```bash
   docker compose -f compose.development.yaml up -d --wait
   ```

   This is PostgreSQL 18, on the pinned image `pgvector/pgvector:0.8.7-pg18`. If you have a volume left from PostgreSQL 17, run `docker compose -f compose.development.yaml down -v` first: version 18 cannot read it and keeps its data in a different directory. That deletes the old database.

2. Create `.env` from `.env.example`, and write the data keys to the file it names, `secrets/data_keys`: one data key, numbered 1. The API and the worker do not start without it.

   ```bash
   mkdir -p secrets
   uv run python -c "import base64, os; print(1, base64.b64encode(os.urandom(32)).decode())" > secrets/data_keys
   ```

   Create `providers.toml` from `providers.example.toml`: see [Models](#models).

3. Install the dependencies, make the database accounts and create the tables:

   ```bash
   uv sync
   uv run python -m course_work.database_accounts
   uv run alembic upgrade head
   npm install --prefix frontend
   ```

   The wiki connects as accounts bound by row-level security, never as the superuser: `wiki_api` for the API, `wiki_worker` for the worker, `wiki_expirer` for removing expired question records. `wiki_owner` owns the tables and is used by the migrations and the commands. `database_accounts` makes them as the superuser of `WIKI_SUPERUSER_DATABASE_URL` and hands the database, existing tables included, to `wiki_owner`. Run it again after changing a password in a URL. The API and the worker refuse to start as a superuser or as the owner. See docs/adr/0021.

4. Fetch the tokenizer that cuts text into passages and the document converter's layout and table models (about 500 MB):

   ```bash
   uv run hf download sentence-transformers/all-MiniLM-L6-v2 config.json special_tokens_map.json tokenizer.json tokenizer_config.json vocab.txt
   uv run docling-tools models download layout tableformer
   ```

   They go to `~/.cache/huggingface` and `~/.cache/docling/models`, and the wiki reads them from there offline: nothing is fetched from outside while it runs. Without them a saved version waits, and is indexed once they are in place. The converter reads PDFs with OCR switched off, so a scan holds no text for it. If you change `WIKI_AI_CHUNK_TOKENIZER`, fetch that tokenizer instead. The backend tests need them too.

5. Fetch the local models into Ollama: see [Models](#models).

6. Create the first system administrator:

   ```bash
   uv run python -m course_work.first_system_administrator
   ```

   The command asks in the terminal for an email address, a name and a password, typed twice without echo. See [The first user](#the-first-user).

Nothing else needs configuring for development. The default `WIKI_DATABASE_URL` is the Compose database, and attachments go to `var/attachments`. Email goes to Mailpit, the mail catcher Compose starts: it delivers nothing, and shows every email the wiki sent at http://127.0.0.1:8025. See [Email](#email) for sending real email.

## Models

The models the wiki answers with, turns text into searchable form with and asks in the content scan come from the registry of providers, kept in the database (docs/adr/0027). On its first start with an empty registry the API imports it from `providers.toml` at the project root (or wherever `WIKI_PROVIDERS_FILE` points), which `providers.example.toml` describes field by field; after that the file is ignored, and each start warns that it is. With no registry and no file the wiki starts all the same, refuses every question saying no model is registered, and the providers page says so. Each provider is declared `on_premises` or `cloud`; its access key, read from its key file on import, is stored encrypted with the data keys, never shown and never logged, and the re-encrypt command re-encrypts it. Registering a cloud provider is the system administrator's statement that the organisation may send it text; a hub sends it text only when it was created under "any configured provider". One on-premises answering model and one on-premises embedding model are the installation's defaults, which a system administrator names on the providers page (`/admin/providers`) without a restart; more than one on-premises embedding model may be registered. A new default answering model answers the next question of every hub that follows the default. A new default embedding model is used only by hubs created afterwards: every hub keeps the embedding model it was created with, by name, and nothing is rebuilt. A system administrator sets a hub's model policy and embedding model when creating it, and nobody changes either afterwards: a "local only" hub is indexed by an on-premises embedding model, the default unless another is chosen, and a hub under "any configured provider" may be indexed by a registered cloud one. A hub administrator chooses only the answering model, either "The installation's default", which the hub follows when the default changes, or a model by name, which stays; the answering model also makes the content scan. The import refuses a file, and the API does not start, saying which provider and why, when a key file is missing, a provider names a setting the wiki does not know, an on-premises provider has no address, no on-premises default exists for answering or for embedding, a model's purpose or an embedding model's dimensions are missing, an embedding model has more dimensions than the search index stores (1024), or request tracing to an outside service (`LANGSMITH_TRACING`, `LANGCHAIN_TRACING_V2`) is switched on. A system administrator switches a cloud provider off and on without a restart (`/admin/providers`); once it is switched off nothing more is sent to it, not even by indexing under way, which sends a version's passages in batches and asks before each; the hubs that answered by it get the installation's default answering model in the same act, recorded for each hub, and the hubs indexed by it are without their embedding model until it is switched on again. When they start, a hub whose answering model is no longer registered gets the installation's default answering model, recorded for each hub as done by the system, once whichever of the two starts first.

`providers.example.toml` registers the Ollama that `docker compose -f compose.development.yaml up` starts as the on-premises provider, with `qwen3:8b` for answering and BGE-M3 for embedding as the defaults. Ollama starts with no model; fetch the two once, with the network on (about 6.5 GB, kept in the Compose volume `ollama-models`):

```bash
docker compose -f compose.development.yaml exec ollama ollama pull qwen3:8b
docker compose -f compose.development.yaml exec ollama ollama pull bge-m3
```

Loaded together they need about 9 GB of memory as Ollama ships, the answering model at the context the wiki asks for: graphics memory with a GPU, main memory otherwise. Compose runs Ollama on the CPU; on a machine with an NVIDIA GPU and Docker's GPU support, add the overlay: `docker compose -f compose.development.yaml -f compose.gpu.yaml up -d --wait`. Set `WIKI_OLLAMA_PORT` if 11434 is taken, and the same port in the address in `providers.toml`.

A GPU of 8 GB does not hold both. There, put `compose.gpu-runtime.yaml` in the overlay's place, which gives the GPU to Ollama alone with the settings under which the answering model runs wholly on it (see [A GPU](#a-gpu)), and keep the embedding model on the CPU, once, with Ollama running:

```bash
docker compose -f compose.development.yaml exec -T ollama /bin/sh -euc 'file=$(mktemp); trap "rm -f $file" EXIT; printf "FROM %s\nPARAMETER num_gpu 0\n" "$1" > "$file"; ollama create "$1" -f "$file"' embedding-on-processor bge-m3
```

It is what `make embedding-on-processor MODEL=bge-m3` does in the production project; pulling `bge-m3` again undoes it.

Beside them the installation has exactly one reranking model (purpose `reranking`) and one checking model (purpose `verification`), each at an on-premises provider of kind `tei` (Hugging Face Text Embeddings Inference, 1.10 or later), marked `default = true` and carrying its `limit`, a number from 0 to 1: the relevance limit and the checking limit. No hub chooses them and model policy does not apply to them. Their name and address are the operator's, shown read-only on the providers page; a system administrator sets only their limits there. The API and the worker refuse to start when either is missing or registered twice, is not marked default, has no limit, is at a cloud provider or at a provider of another kind, or when a `tei` provider registers another model. `providers.example.toml` registers `BAAI/bge-reranker-v2-m3` and `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7` at the two TEI services that `docker compose -f compose.development.yaml up` starts on ports 8081 and 8082 (`WIKI_RERANKING_PORT`, `WIKI_CHECKING_PORT`); each fetches its model at its first start into the volume `tei-models`.

A model that cannot be reached is never replaced by another provider's: a question then ends with an error, and a saved version waits until the model answers again.

With each question, the answering model receives the last exchanges of its chat session, never the whole session: as many as a system administrator sets on the administration page (Settings, Assistant), 3 until set, 0 for none. An exchange is a question with the answer stored after it; a question that got no answer is not sent again. The same page sets the sentences given, the prompt's token budget, the longest question allowed and the two waits below; the usage limits page sets the questions per minute and a person's and a hub's daily tokens. Each holds from the next question.

An answer is built from quotes (docs/adr/0023). The passages found are cut into sentences, the reranking model scores each against the question, and the answering model is given the best of them, 10 until set, numbered from 1. Each sentence of its answer reaches the asker only naming one of those numbers, followed by the sentences it names, word for word; an answer that shows none ends "not found".

Each of those sentences can be given with its neighbours, the sentences next to it in its passage: as many to each side as a system administrator sets on the same page, beside the sentences given, or through the API (`PUT /admin/assistant`, `neighbours_each_side`), from 0 to 3, 2 until set; settings stored before the neighbours were a setting hold 2 of them as well. All the sentences given then stand grouped by page or attachment and passage in the order of reading, and their numbers follow that order. A sentence is given once: a neighbour that also stands in another passage found, as in the overlap of two passages or on another page, is given in the passage of the sentence it is next to. While the passage overlap is not 0, the first sentence of a passage that is not the first of its page's text or attachment is never given as a neighbour, as it may be the cut end of a sentence of the passage before. That rule reads the passage overlap in force when the question is asked, not the overlap a passage was cut with: after a change of the overlap from or to 0 it holds for every passage only once the search index is rebuilt (`POST /admin/reindex`); until then the cut beginning of a passage made before can be given as a neighbour, or a whole first sentence left out.

The answering model is waited for its first token, 120 seconds until set, and between one token and the next, 60 seconds until set; the whole answer has no time limit. Its length is capped at 4,096 tokens (`ANSWER_ROOM_TOKENS`); an answer cut there is marked as cut in its question record and its done event. Past either wait the question ends failed and the asker sees "The AI model did not respond in time. Please try again.".

A hub's embedding model is never changed, so its passages are never rebuilt by another model. A hub whose embedding model is unavailable, because its provider is switched off or the model is no longer registered, is without its embedding model: it is read and changed as usual and takes no question, refused with "The hub's search is unavailable: a system administrator can restore it". Versions saved meanwhile wait unscanned, tried again with the usual pauses, the earlier versions staying current and searchable; the indexing overview in the admin area marks the hub in its "Search" column. When the model is no longer registered, the API and the worker still start and each warns in its log, naming the model and how many hubs it indexes. Switching the provider on, or registering the model again and restarting, ends it on its own; either makes the waiting versions due at once, and each is scanned then. `alembic upgrade head` records the default embedding model in passages that record none, which it made, and rebuilds nothing.

## Run in development

```bash
uv run fastapi dev course_work/main.py
```

```bash
uv run python -m course_work.worker
```

```bash
npm run dev --prefix frontend
```

The wiki is at http://localhost:3000; the frontend proxies `/api` to the backend on port 8000.

The second command is the indexing worker, the backend's second process. Saving a page or uploading a searchable attachment writes its indexing work in the database, and the worker does it: it extracts the text, passes the passages that are new since the current version through the content scan (a fixed list of patterns, and the answering model asked about each passage), has the embedding model embed it, and puts the passages in the search index. Pages are saved and files uploaded while it is stopped, and become searchable once it runs again; nothing waiting is lost. Until the worker has finished with a saved version, questions are answered from the version before it, and viewers are served an attachment's version before it; when two saves or uploads wait, only the newer one is indexed. Images and the other types that give no passages need no worker. While the embedding model or the answering model is unreachable, it tries again after a minute, then less and less often, at least once an hour, for as long as it takes. More than one may run at once. In an installation it is the container `worker` ([Deployment](#deployment)).

## Where the data is

In development (for an installation see [Where an installation keeps its data](#where-an-installation-keeps-its-data)):

- **Pages, versions, users, the search index:** the Compose volume `postgres-data`. `docker compose -f compose.development.yaml down` keeps it; `docker compose -f compose.development.yaml down -v` deletes it.
- **Attachment bytes:** `var/attachments`, or wherever `WIKI_ATTACHMENTS_DIR` points.

If port 5432 is taken, set `WIKI_POSTGRES_PORT` for Compose and put the same port in `WIKI_DATABASE_URL` and the other `WIKI_*_DATABASE_URL`. Use `127.0.0.1` rather than `localhost` in that URL: the port is published on IPv4 only, and on Windows each new connection to `localhost` first spends two seconds trying IPv6.

## Deployment

An installation is one Docker Compose project, `wiki` (`compose.production.yaml`), started through the `Makefile`. It needs no other document than this part.

| Container | What it is | Networks | Reached from outside the server |
| --- | --- | --- | --- |
| `proxy` | The reverse proxy (Caddy). Ends HTTPS, sends plain HTTP to HTTPS, passes `/api/` to the API and the rest to the web client. | `internal`, `outside`, `proxy-api` | ports 80 and 443 |
| `web` | The web client (Next.js). Holds no secret and no setting. | `internal` | no |
| `api` | The API. | `internal`, `outside`, `proxy-api` | no |
| `worker` | The indexing worker. | `internal`, `outside` | no |
| `postgres` | The database (PostgreSQL 18 with pgvector). | `internal` | no |
| `ollama` | The local model runtime. | `internal` | no |
| `reranking` | The reranking model (TEI). | `internal` | no |
| `checking` | The checking model (TEI). | `internal` | no |
| `clamav` | The malware scanner (ClamAV's `clamd`): see [The malware scan](#the-malware-scan). | `internal` | no |
| `signatures` | Keeps the scanner's signatures current (ClamAV's `freshclam`). | `signatures` | no |
| `log-shipper` | The log shipper (Fluent Bit). Only where a log destination is named: see [Sending the logs away](#sending-the-logs-away). | `logs` | no |

The network `internal` has no way out of the server; `outside` has one, for cloud providers, the mail server and a publicly trusted certificate. So the runtime, the database, the web client and the malware scanner open no connection to the outside whatever they do, and only the reverse proxy publishes ports. The container that fetches the scanner's signatures is alone on a network of its own, `signatures`, which has a way out: no other container reaches it, and it is never sent a file. A third network, `proxy-api`, has no way out either and holds the reverse proxy and the API alone: the reverse proxy reaches the API on it, and the API believes what a request says about the address it came from (`X-Forwarded-For`) only when the request comes from that network. A request sent to the API by any other container counts as that container's, so no container can pass a made-up address for a client's to sign-in lockout or to the limits of requests. The network's addresses are fixed (`PROXY_SUBNET`, see [The settings](#the-settings)). Pages, the API and streamed answers are under one address, `https://` and `WIKI_DOMAIN`.

Between the containers every HTTP request is over TLS too, and the service that answers is checked by a certificate of the installation's internal authority: the reverse proxy to the API and to the web client, the API and the worker to the runtime and to the two TEI services. None of the five answers another container in plain HTTP. See [The internal certificates](#the-internal-certificates).

No container may gain privileges and each has limits of memory, processor and processes. The wiki's own containers (`web`, `api`, `worker` and the commands run once) also run as a user other than root (1000 for the web client, 10001 for the Python image; the fetching of the TEI models by `make models`, run once and removed, runs as root, the owner of the volume TEI reads), on a read-only file system with temporary space in memory, with every capability dropped; so do `clamav` and `signatures`, as the image's user for them (100). The third-party containers (`proxy`, `postgres`, `ollama`, `reranking`, `checking`, and the mail catcher of the demonstration) run as their images ship them: as root at start, on a writable file system, with the default capabilities. `tests/test_deployment.py` keeps these rules: it reads the configuration Docker Compose renders and starts nothing.

Not part of the project: written steps for replacing a secret. Encrypting the disk is the operator's: see [Encrypting the disk](#encrypting-the-disk).

### What the server needs

- Linux with Docker Engine, its Compose plugin, `make` and the `openssl` command, with which `make secrets` writes the database's certificate (see [The database's certificate](#the-databases-certificate)) and the internal certificates. The `Makefile` is for Linux; each command is a few `docker compose` commands, which `make -n <command>` prints.
- Ports 80 and 443 free.
- Internet access while the images are built and the models fetched. A running installation needs it only for the malware scanner's signatures, fetched every hour from the ClamAV project's mirror (`database.clamav.net`, over HTTPS), and for cloud providers, an outside mail server or a publicly trusted certificate where it uses them.
- Disk: about 4.5 GB for the two images of the wiki, about 6 GB for the two default models and under 1 GB for the malware scanner and its signatures.
- Memory and processors for the limits below, or lower limits. The limits are ceilings, not reservations: with both default models loaded on the processor the runtime was seen to hold about 9 GB, the worker under 1 GB, the malware scanner about 1 GB and the rest under 300 MB each.

### A first installation

In the folder of the repository, in this order:

1. Write the settings:

   ```bash
   cp production.env.example production.env
   cp providers.example.toml providers.toml
   ```

   In `production.env` set `WIKI_DOMAIN` to the name people will type (leave `localhost` to try the wiki on the machine itself); see [The settings](#the-settings). The mail server is set later, on the **Mail** page: see [Email](#email). Lower `OLLAMA_CPUS` if the server has fewer than 8 processors: Docker refuses to start a container that asks for more than the machine has. In `providers.toml` change the address of the on-premises provider to `https://ollama`, the runtime's name on the internal network, and those of the reranking and checking providers to `https://reranking` and `https://checking`; see [Models](#models) for the rest of that file. The three answer over TLS only: an address that begins `http://` gets no answer.

2. `make secrets` writes every secret file into `./secrets`, each with a random value, and the internal authority with the certificates of the services (see [The internal certificates](#the-internal-certificates)).
3. `make models` fetches the default answering and embedding models (about 6 GB for the example registry). The first command that needs an image builds it, so this one also builds the Python image (several minutes).
4. `make setup` makes the database accounts and runs the migrations.
5. `make admin` creates the first system administrator: it asks in the terminal for an email address, a name and a password (twice, without echo). See [The first user](#the-first-user).
6. `make up` starts the ten containers and waits until they answer. The first start also fetches the malware scanner's signatures (about 110 MB): until the scanner has loaded them, a minute or two later, the wiki takes and hands over no attachment and says so (see [The malware scan](#the-malware-scan)).

Every command from step 3 on first looks for the secret files and `providers.toml`, and stops, starting nothing, with the name of the one that is missing and the command that writes it. Nothing looks whether `make setup` was run: `make up` before it starts the containers, the API cannot sign in to the database and is reported unhealthy, and `make logs` says why.

The wiki is at `https://localhost`, or `https://` and your `WIKI_DOMAIN`. Sign in as the system administrator of step 5. Until the certificate is one the browser trusts, the browser warns first: see [The certificate](#the-certificate).

### The commands

Run in the folder of the repository. `make` alone prints this list.

| Command | What it does and changes | When |
| --- | --- | --- |
| `make secrets` | Writes the secret files of [The secrets](#the-secrets) into `./secrets` with random values, the database's certificate and its private key, and the internal authority and the certificates it issues (`internal-certificates.sh`, with `openssl`). It never overwrites a file that exists, so a second run changes nothing. | Once, first. Again after deleting a file, to get a new one; see the note under [The secrets](#the-secrets). |
| `make models` | Asks the wiki itself which answering and embedding model `providers.toml` marks as defaults (a container on no network), then fetches them into the volume `wiki_ollama-models` with a container of the runtime's image that is run once, alone on a network with a way out, and removed. A default of a provider that is not the project's runtime (an Ollama at `https://ollama`) is not fetched, and the command says which. Then fetches the reranking model and the checking model (`RERANKING_MODEL`, `CHECKING_MODEL` in `production.env`, the names `providers.toml` gives them) from Hugging Face into the volume `wiki_tei-models` the same way, with a container run once. Changes those volumes only. It needs the secret files and `providers.toml`. | Once, before `make up`; again after changing a default in `providers.toml`. |
| `make embedding-on-processor MODEL=<name>` | Gives the embedding model it is named, in the volume `wiki_ollama-models`, the runtime's parameter that keeps it on the processor. The wiki must be running. Changes that volume only; fetching the model again undoes it. | With `GPU=runtime`, after `make models`. See [A GPU](#a-gpu). |
| `make setup` | Starts the database if it is not running, makes the wiki's database accounts as the superuser and hands the database to `wiki_owner`, then runs the migrations as the owner. Both are containers run once and removed. | Once, before `make admin`; again after changing an account's password file. |
| `make admin` | Creates the first system administrator and their starter hub, asked in the terminal. Refuses, changing nothing, once any user exists. It works as the API's database account, not the owner's. | Once, after `make setup`. |
| `make up` | First checks whether Docker's data lies on an encrypted device (see [Encrypting the disk](#encrypting-the-disk)); warns when it does not and never refuses. Then starts the ten containers, or recreates those whose configuration changed, and waits for them. It builds an image only when there is none. It never changes the database's structure. | To start the wiki; after changing `production.env` or `providers.toml` (for `providers.toml` also restart: `docker compose --env-file production.env -f compose.production.yaml restart api worker`). |
| `make down` | Stops and removes the containers and networks, the mail catcher and its network too. Keeps every volume: the data stays. | To stop the wiki. |
| `make logs` | Follows the logs of the ten containers until stopped with Ctrl+C. Changes nothing. | To see why something fails. See [The logs](#the-logs). |
| `make upgrade` | Writes the database's certificate and the internal certificates an installation made before them lacks, then rebuilds the two images, migrates, restarts, in that order, so that new code never meets an old database. When the migration fails nothing is restarted and the old version keeps running. | After fetching a new version of the repository. See [An upgrade](#an-upgrade). |
| `make backup` | Writes one encrypted backup of the database and the attachments into `./backups`, as a container run once and removed. Asks nothing. Refuses, writing nothing, without `secrets/backup_recipient`. Changes nothing in the wiki. | Daily, scheduled. See [Backups](#backups). |
| `make restore BACKUP=<file> KEY=<private key file>` | Stops `api` and `worker`, brings the database and the attachments back to those of the backup, together, and starts the wiki again. Fails naming the data keys the backup needs that `secrets/data_keys` does not hold. | After losing the server or the data. See [Restoring a backup](#restoring-a-backup). |
| `make data-key` | Appends to `secrets/data_keys` a data key with the next number and a fresh random value. Changes no line there and prints no key. | To rotate the data keys. See [Rotating the data keys](#rotating-the-data-keys). |
| `make demo` | `make up` with a mail catcher beside the wiki; the wiki's mail goes to it. | For showing the wiki, never for an installation. See [The demonstration](#the-demonstration). |
| `make test-build` | `make demo` whose API and worker are the test build, built anew, which takes the settings for tests only. | For the evaluation of the thesis, never for an installation. See [The test build](#the-test-build). |
| `make scan` | Builds the wiki's images, then scans the libraries of `uv.lock` and `frontend/package-lock.json` and every image an installation runs for known vulnerabilities, each scanner at a fixed version in a container: Trivy on all of them, pip-audit on the Python libraries, `npm audit` on the JavaScript ones. Fails on any finding in a library, and on a high or critical finding in an image that has a fix. The only findings passed over are those written down with a reason and a date they expire on, 14 days ahead at most: in `.trivyignore.yaml` one in a third-party image that has no fixed release yet, in `.pip-audit-ignore` one in a Python library that no release fixes yet. A finding in an image that has no fix at all is passed over until its fix is out. Starts nothing. | On every change and once a day, by `.github/workflows/scan.yaml`, and before every release; after a failure, upgrade the library or image it names, or renew or add an entry with its reason. |
| `make trust` | Writes the reverse proxy's root certificate to `wiki-root.crt`. The wiki must be running. **For demonstration only, not for production.** | For showing the wiki on one's own machine. See [The demonstration](#the-demonstration). |

`GPU=1` after `make up` or `make demo` gives the runtime the machine's NVIDIA GPUs, and `GPU=runtime` gives them to the runtime alone: see [A GPU](#a-gpu).

### The settings

Ordinary settings are in `production.env`, which `make` copies from `production.env.example` when it is missing. No secret belongs in it: the file is given whole to the containers of the Python image as environment variables.

| Setting | What it is | Default |
| --- | --- | --- |
| `WIKI_DOMAIN` | The wiki's one address, without `https://`. The certificate, the API's allowed origins and the links in emails follow it. | `localhost` |
| `WIKI_CERTIFICATE` | Where the certificate comes from: `public` (ACME), `internal` or `files`. See [The certificate](#the-certificate). | `public` |
| `WIKI_PROVIDERS_FILE` | The registry of providers on the server, mounted read-only into the API and the worker. | `./providers.toml` |
| any other ordinary `WIKI_*` setting of `.env.example` | Not a limit or a wait: those are set on the pages under Settings. Not `WIKI_AI_CHUNK_TOKENIZER`: the image holds only the tokenizer fetched when it was built and fetches nothing while the wiki runs, so another named here cannot be loaded. | as in `.env.example` |
| `WIKI_LOG_DESTINATION_HOST` | The name of the log destination, as its certificate names it. Set, the security events and the containers' process logs are sent there; see [Sending the logs away](#sending-the-logs-away). | none: nothing is sent |
| `WIKI_LOG_DESTINATION_PORT` | The port the log destination takes syslog over TLS on. | `6514` |
| `DOCKER_CONTAINERS` | Where Docker keeps each container's log file, for the log shipper to read. Another place where Docker's data directory was moved. | `/var/lib/docker/containers` |
| `PROXY_SUBNET` | The addresses of the network between the reverse proxy and the API, the only ones the API believes about where a request came from. Change it only where the server or its network already uses these addresses; then `make down` and `make up`. | `192.168.255.248/29` |

The Compose file sets these itself, whatever `production.env` says: `WIKI_ENVIRONMENT` (`production`), `WIKI_PUBLIC_URL` and `WIKI_CORS_ORIGINS` (`https://` and `WIKI_DOMAIN`), `WIKI_MALWARE_SCANNER` (`clamav:3310`, see [The malware scan](#the-malware-scan)), and where each secret file is.

The limits of each container, also in `production.env`:

| Container | Memory | Processors | Processes |
| --- | --- | --- | --- |
| `proxy` | `PROXY_MEMORY=256m` | `PROXY_CPUS=0.5` | `PROXY_PIDS=128` |
| `web` | `WEB_MEMORY=512m` | `WEB_CPUS=1` | `WEB_PIDS=128` |
| `api` and the commands run once | `API_MEMORY=2g` | `API_CPUS=2` | `API_PIDS=256` |
| `worker` | `WORKER_MEMORY=4g` | `WORKER_CPUS=2` | `WORKER_PIDS=512` |
| `postgres` | `POSTGRES_MEMORY=2g` | `POSTGRES_CPUS=2` | `POSTGRES_PIDS=256` |
| `ollama` and the fetching of models | `OLLAMA_MEMORY=12g` | `OLLAMA_CPUS=8` | `OLLAMA_PIDS=512` |
| `reranking` | `RERANKING_MEMORY=4g` | `RERANKING_CPUS=2` | `RERANKING_PIDS=256` |
| `checking` | `CHECKING_MEMORY=2g` | `CHECKING_CPUS=2` | `CHECKING_PIDS=256` |
| the fetching of the TEI models | `TEI_MODELS_MEMORY=2g` | `TEI_MODELS_CPUS=2` | `TEI_MODELS_PIDS=256` |
| `tls-front`, which puts the TLS front into its volume and ends | `TLS_FRONT_MEMORY=64m` | `TLS_FRONT_CPUS=0.25` | `TLS_FRONT_PIDS=32` |
| `log-shipper` | `LOG_SHIPPER_MEMORY=128m` | `LOG_SHIPPER_CPUS=0.25` | `LOG_SHIPPER_PIDS=64` |
| the mail catcher of the demonstration | `MAILPIT_MEMORY=128m` | `MAILPIT_CPUS=0.25` | `MAILPIT_PIDS=64` |

A `_CPUS` value above the number of processors of the server stops the container from starting; on a server with fewer than 8, lower `OLLAMA_CPUS` before `make models`. The worker's document converter takes some 130 threads, so `WORKER_PIDS` under about 150 breaks indexing. Apply a change with `make up`.

### The secrets

Every secret is a file in `./secrets`, mounted read-only at `/run/secrets/` into the containers that need it and no other. No secret is an environment variable of a container. A part started without one of its files, or with an empty one, stops, naming the file and not its content. The commands of the `Makefile` that start a container look for the files first and stop with the name of the one that is missing: started without that check, Docker makes an empty folder where a file is missing, and the folder must be removed before `make secrets` writes the file. The folder is the operator's alone (mode 0700); each file is readable by all inside it (0444), since the containers do not run as the operator.

| File | What it is | Given to |
| --- | --- | --- |
| `data_keys` | The data keys, which the wiki encrypts attachment files and authenticator secrets with (AES-256-GCM): one per line, a key number and 32 random bytes in base64. `make secrets` writes a first key, numbered 1, and keeps a file that exists. The newest key, the highest number, encrypts; each encrypted file or value names the key that reads it, and is read only where it was written: a file copied to another attachment's place, or put into the volume by hand, is refused. | `api` and `worker`, which do not start without it; the commands run in the API's container (`exec api`) |
| `database_url_api` | The API account's database address, with its password. | `api`; `make setup`; `make admin` |
| `database_url_worker`, `database_url_expirer` | The worker's and the expirer's. | `worker`; `make setup` |
| `database_url_owner` | The address of the account that owns the tables. | `make setup` only |
| `database_url_superuser`, `postgres_password` | The superuser's address, and the password the database container is started with. | `make setup` (the accounts) only; `postgres` |
| `postgres_certificate` | The database's certificate: self-signed, for the name `postgres`, valid for ten years. Not a secret, but kept beside its key. | every part given a database address, which trusts it alone; `postgres` |
| `postgres_key` | The certificate's private key. | `postgres` only |
| `provider_keys/` | A folder for the access keys of cloud providers, empty at first. A key file put here is named in `providers.toml` as `/run/secrets/provider_keys/<file>`. | `api`, `worker`, `make admin`, `make models` |
| `backup_recipient` | The public key backups are encrypted to. Not written by `make secrets`: the operator puts it here; see [Backups](#backups). | `make backup` only |
| `internal_ca.crt` | The certificate of the installation's internal authority, by which a container checks the service it calls. Not a secret; see [The internal certificates](#the-internal-certificates). | `proxy`, `api`, `worker` |
| `internal_ca.key` | The authority's key, with which certificates are issued. Readable by the operator alone (mode 0400). | no container |
| `internal_api.crt`, `internal_api.key` and the same for `web`, `ollama`, `reranking`, `checking` | Each service's certificate, issued by the authority for the names the service is reached by, and its key. | the service of that name alone |
| `log_destination/` | A folder, made empty by `make secrets`, for the three files of the log destination, which the operator puts there: `ca.crt`, `client.crt` and `client.key`; see [Sending the logs away](#sending-the-logs-away). | `worker`; `log-shipper` |

`web`, `ollama`, `reranking` and `checking` are given their own certificate and key and nothing else, and `proxy` the authority's certificate alone. No container that keeps running holds the owner's or the superuser's address.

To give a database account of the wiki a new password: delete its address file, `make secrets` (writes that file only), `make setup` (gives the account the new password), then restart the part that uses it, for instance `docker compose --env-file production.env -f compose.production.yaml restart api`. Never replace or delete `data_keys`, nor a key in it but as [Rotating the data keys](#rotating-the-data-keys) says: whatever was encrypted with a key that is gone cannot be read again, so every attachment kept under it no longer opens and every authenticator kept under it becomes unusable (see [A lost authenticator](#a-lost-authenticator)). Keep a copy of the file away from the server and away from the backups of the data. Do not delete `postgres_password` or `database_url_superuser` on an installation that has data: the database keeps the password it was first started with.

### The database's certificate

Every connection to the database is over TLS (1.3), with the database's certificate checked: the API's, the worker's, the migrations', those of `make setup`, `make admin`, `make backup` and `make restore`, and of the commands run in the API's container. `make secrets` makes the certificate with `openssl`: `secrets/postgres_certificate` and its private key `secrets/postgres_key`, a self-signed certificate for `postgres`, the name the database answers on inside the project, valid for ten years. Each container that connects is given the certificate and told to trust it alone and to check the name (`PGSSLMODE=verify-full`, `PGSSLROOTCERT`, which both the wiki's own connections and `pg_dump` and `pg_restore` read); a database address itself says nothing of TLS and stays as it was. The database is started with TLS on and with `pg_hba.conf`, which admits a connection over the network only with TLS and refuses one without by name, so neither side falls back to clear text. Both are given on the database's command, not kept in its data, so they hold for an installation from before them too: see [An upgrade](#an-upgrade). The key reaches the database's own user as a copy in memory, never on the data volume, and is in no backup.

To replace the certificate, before the ten years are over or after its key was seen by someone else: delete both files, then `make secrets` (writes those two only), `make down` and `make up`. Until the containers are started again the old pair stays in use. Set no `PG...` value (`PGSSLCERT`, `PGHOST` and the like) in `production.env`: the containers of the Python image are given that file whole, and PostgreSQL's clients read such values. The two the project sets itself win over the file.

The development project (`compose.development.yaml`) and the tests connect to a database on the machine's own address without TLS.

### The certificate

HTTPS ends at the reverse proxy, TLS 1.2 or higher. Port 80 only redirects to HTTPS, and every answer tells the browser to use only HTTPS for the address for a year (`Strict-Transport-Security: max-age=31536000`, without `includeSubDomains` and `preload`). Where the certificate comes from is the setting `WIKI_CERTIFICATE` of `production.env`: `public` (the default), `internal` or `files`. The reverse proxy does not start with any other value. After changing it, run `make up`, which makes the reverse proxy anew; after changing only the certificate's files, restart the reverse proxy:

```bash
docker compose --env-file production.env -f compose.production.yaml restart proxy
```

**1. A publicly trusted certificate (`WIKI_CERTIFICATE=public`, the default).** The reverse proxy asks a public authority (Let's Encrypt, by ACME) for a certificate and renews it on its own; browsers trust it with nothing more to do.

1. Give the server a public name and point its DNS record at the server; ports 80 and 443 must reach it from the internet, and the server must reach the authority.
2. Set `WIKI_DOMAIN` to that name in `production.env`, and leave `WIKI_CERTIFICATE` unset or `public`.
3. `make up`. Until the authority has answered, a browser is refused; `docker compose --env-file production.env -f compose.production.yaml logs proxy` says why a certificate was not issued.

No public authority issues a certificate for `localhost`, so under that name alone (the wiki tried on the machine itself, [the demonstration](#the-demonstration)) the reverse proxy uses its internal authority, as under 2. Any other name with no public DNS record must choose 2 or 3: left on `public`, it gets no certificate.

**2. The reverse proxy's internal authority (`WIKI_CERTIFICATE=internal`).** For an installation with no public name; no outside service is needed, so an installation with no internet access is complete. The certificate is trusted by nobody until the authority's root certificate is handed to the browsers: until then each browser warns. Handing it out is the act of the organisation's administrator, by the organisation's own means. The root is in the volume `wiki_caddy-data`, at `/data/caddy/pki/authorities/local/root.crt` in the container `proxy`; whoever holds that volume holds the authority's key and can pass for any site to a browser that trusts the root. Removing the volume makes a new authority.

**3. A certificate supplied as files (`WIKI_CERTIFICATE=files`).** For a certificate of the organisation's own authority, or a publicly trusted one obtained by other means.

1. Put the certificate with its chain and its key into the folder `certificates` of the installation, as `wiki.crt` and `wiki.key` (PEM). The folder is in the repository, empty, and mounted read-only into the reverse proxy; git ignores what is put into it.
2. Set `WIKI_DOMAIN` in `production.env` to the name the certificate is for, and `WIKI_CERTIFICATE=files`.
3. `make up`; restart the reverse proxy as above after replacing the files.

### The internal certificates

Between the containers every HTTP request is over TLS, TLS 1.2 or higher, and the container that asks checks the certificate of the service that answers; none asks in plain HTTP and none answers in it (docs/adr/0030).

| Asks | Answers | At |
| --- | --- | --- |
| `proxy` | `api` | `https://api-for-proxy:8000` |
| `proxy` | `web` | `https://web` |
| `api`, `worker` | `ollama` | `https://ollama` |
| `api`, `worker` | `reranking`, `checking` | `https://reranking`, `https://checking` |

The certificates come from the installation's internal authority, which `make secrets` makes with the other secret files (`internal-certificates.sh`, which needs `openssl`): `secrets/internal_ca.crt` and its key `secrets/internal_ca.key`, and for each of the five services `secrets/internal_<service>.crt`, issued for the names the service is reached by, with `secrets/internal_<service>.key`. All are valid for ten years. The reverse proxy, the API and the worker are given the authority's certificate and believe it for these requests; the API and the worker believe the public authorities beside it, so a cloud provider is checked as before. The authority's key is handed to no container: whoever holds it can pass for any of the five services to the others, so keep `./secrets` as [The secrets](#the-secrets) says. It has nothing to do with the certificate browsers see, which is the reverse proxy's ([The certificate](#the-certificate)).

The API ends TLS itself. The web client, the runtime and the two TEI services speak only plain HTTP, so each listens on the loopback address of its own container, which no other container reaches, and a TLS front beside it in the same container answers the others on port 443 with the service's certificate (`tls-front/`). The front is the reverse proxy's own program: a ninth container, `tls-front`, copies it into the volume `wiki_tls-front` at every start and ends at once, which `docker compose --env-file production.env -f compose.production.yaml ps -a` shows as `Exited (0)`. When the front or its service ends, the container ends and Docker starts both again.

The providers of this installation are therefore registered at `https://ollama`, `https://reranking` and `https://checking`. A provider on another server keeps whatever address it is registered with; the wiki checks its certificate by the public authorities and the internal one, and falls back to plain HTTP for none.

To renew a certificate, delete its two files, write them anew and start the service again; the authority and the other certificates stay:

```bash
rm secrets/internal_web.crt secrets/internal_web.key
make secrets
docker compose --env-file production.env -f compose.production.yaml restart web
```

`make secrets` and `make upgrade` say when a certificate ends within 90 days. For a new authority delete every `secrets/internal_*` file, then `make secrets`, `make down` and `make up`: every container must be started again, since each service's certificate and the certificate the others check it by change together.

### An upgrade

Fetch the new version of the repository, then:

```bash
make upgrade
```

It rebuilds the images, runs the migrations and restarts the containers whose image changed, in that order. make stops at the first step that fails: a failed migration leaves the containers that were running as they were, on the old version. Starting the wiki never migrates, so `make up` alone is not an upgrade.

An upgrade rebuilds nothing of the search index: every current version keeps the passages it was indexed with. So a page indexed before the wiki kept the text that stands before a page's first heading (an opening paragraph, list or table) gains that text only when a version of it is next made current, or when a system administrator rebuilds the search index (`POST /admin/reindex`; the indexing overview in the admin area shows how far the rebuild has come). The two differ for the content scan. A version made current is scanned, its opening text with the rest, unless it was held before the upgrade and is approved after it: an approved version is not scanned again. A rebuild scans nothing: the text a page gains by a rebuild has passed no content scan, and as the scan reads only the passages that are new since the current version, a later version is scanned for that text only where a passage that holds it has changed, the passage after it included, which begins with its end.

An upgrade keeps answer memory too: the first question of a chat session that ended answered is remembered, and the same first question asked again in its hub is answered by replaying it while the passages found for it, the sentences given from them in the order of their quote numbers, the neighbours to each side, the models and the prompt are the same, for as long as its question record is kept. So an answer remembered before the wiki read a quote number written right after a sentence's full stop (`… days.[1]`) is replayed as it was shown then, without the sentences that were dropped for it, until a page or attachment it was found in changes, other sentences are given (as after a change of the sentences given, the neighbours, the prompt's limit or the passage overlap) or its question record's time passes; the operator ends it at once by emptying the table `answer_memory` as the database's owner (`DELETE FROM answer_memory`), which removes no question record.

An installation from before the database took connections over TLS only (see [The database's certificate](#the-databases-certificate)) needs nothing more than `make upgrade`: it first writes `secrets/postgres_certificate` and `secrets/postgres_key` where they are missing, and no other secret, and the migration's container starts the database anew with TLS. From then until the last step has restarted them, the API and the worker of the old version, still running, cannot reach the database: this one upgrade interrupts the wiki for as long as its migrations take. If the migration fails saying the server rejected the SSL upgrade, the database was not started anew: `make down`, then `make upgrade` again. Any other command on such an installation (`make up`, `make demo`, `make test-build`) stops naming the missing file until `make secrets` or `make upgrade` has written it. The same upgrade makes an installation refuse to send mail in the clear: where the **Mail** page has the TLS mode `none`, no invitation or emailed link is sent until a system administrator sets `starttls` or `tls` there; see [Email](#email).

An installation made before the containers spoke TLS to one another needs nothing more than `make upgrade`, with `openssl` on the server: it writes the internal authority and the certificates into `./secrets`, overwriting nothing, and its migration moves the providers registered at `http://ollama:11434`, `http://reranking:80` and `http://checking:80`, the plain addresses this document named before, to `https://ollama`, `https://reranking` and `https://checking`. A provider registered at any other address is left as it is. `providers.toml` is no longer read once imported, so it need not be changed; change it all the same if it is kept for a new installation.

An upgrade from a version without the malware scan (before ADR-0031) needs no step of its own: `make upgrade` starts the scanner and the fetching of its signatures with the rest. No attachment is marked as scanned in the database, so the attachments the installation already holds are scanned like any other: each version when it is first asked for after the start, before it is handed over or read for the search index. One the scanner flags stays stored and is handed to nobody; see [The malware scan](#the-malware-scan).

`make upgrade` names the production file only. After it, a demonstration needs `make demo` again (or the mail catcher is gone), and a runtime on the GPU needs `make up GPU=1` (or `GPU=runtime`) again.

### A GPU

```bash
make up GPU=1
```

adds `compose.gpu.yaml`, which gives the runtime the machine's NVIDIA GPUs; `make demo GPU=1` does the same for the demonstration. It needs the NVIDIA driver and the NVIDIA Container Toolkit (on Windows, Docker Desktop on WSL 2); without them the project fails to start. Without the flag the runtime works on the processor, and the flag is not remembered: every `make up` without it puts the runtime back on the processor. `make down` and `make logs` need no flag. To see where a loaded model runs:

```bash
docker compose --env-file production.env -f compose.production.yaml exec ollama ollama ps
```

`compose.gpu.yaml` gives the GPUs to the reranking and checking services too. On a GPU without room for the runtime's models and theirs together (8 GB),

```bash
make up GPU=runtime
```

adds `compose.gpu-runtime.yaml` instead, under the same conditions: it gives the GPUs to the runtime alone, with the settings under which the default answering model runs wholly on a GPU of 8 GB (the file names each and its reason), and leaves the reranking model and the checking model on the processor. The runtime does not keep the embedding model on such a GPU beside the answering model, so, with the wiki running, keep it on the processor:

```bash
make embedding-on-processor MODEL=bge-m3
```

names the embedding model as `providers.toml` does and gives it, in the runtime's volume, the runtime's parameter `num_gpu 0`. Fetching the model again (`make models`) undoes it.

### The local models

`make models` fetches only the on-premises defaults of `providers.toml` that belong to the project's own runtime: the provider of kind `ollama` whose address is `https://ollama`. A default of any other on-premises provider (another server, or an Ollama elsewhere) is not fetched: the command names the model and its provider and goes on, and making the model available there is that server's matter. Another model of the runtime registered there is fetched by name:

```bash
docker compose --env-file production.env -f compose.production.yaml run --rm models <name>
```

The running runtime fetches nothing: it has no way out. On a server with no internet access, fill the volume `wiki_ollama-models` on another machine and copy it.

### The malware scan

Every attachment's bytes pass a scanner of known malware before the wiki stores them, hands them over or reads them for the search index (ASVS V5.4.3, `docs/adr/0031`). The scanner is ClamAV's `clamd`, the container `clamav`: the API and the worker send it the bytes over its stream protocol on the internal network, so no file leaves the server for the scan, and the scanner mounts neither the attachment files nor a secret. Its settings are in `clamav/clamd.conf`.

- **An upload** waits for the verdict. A file the scanner flags is refused ("The malware scan flagged this file, so the wiki refuses it.") and nothing of it is stored. While the scanner gives no verdict (it is not running, still loading its signatures, or answers an error) the upload is refused too, with "This file could not be scanned for malware just now", and can be sent again.
- **A stored attachment** is scanned before it is first handed over or read for the search index after each start of the API or the worker, and not again while that process runs: a version's bytes never change. So attachments stored before the installation had a scanner, and those a restored backup brings, are scanned before anyone gets them, by the signatures of that day. One the scanner flags is refused to everyone each time it is asked for and never becomes searchable; its bytes stay stored, encrypted, until a hub administrator deletes the attachment. While the scanner gives no verdict, attachments not yet scanned by that process are withheld and their indexing waits.
- **What passes a limit of the scanner** (a file inside another of 2 GB or more, more than 10,000 files or 17 levels of archives in one file, a scan of more than two minutes) is flagged, never passed as clean. The scanner takes a file as large as the largest attachment the **Attachments** page under Settings can allow (1024 MB) and scans what it unpacks to up to the largest unpacked attachment it can allow (4096 MB).
- **Each refusal is a security event**: "Malware scan flagged a file", with the name the scanner gave (a signature, or the limit passed), and "Malware scan gave no verdict"; both name who asked, the hub and the page or the version, never the file's name.

The signatures are kept current by the container `signatures`, ClamAV's `freshclam` (`clamav/freshclam.conf`): it asks `database.clamav.net` every hour and writes into the volume `wiki_clamav-signatures`, which the scanner only reads and looks at every ten minutes. On a server that cannot reach the mirror the scanner keeps working with the signatures it has, which then age: `docker compose --env-file production.env -f compose.production.yaml logs signatures` says when they were last fetched. On a server with no internet access at all, fill the volume on another machine and copy it, as for the local models; without any signatures the scanner does not start and no attachment is taken or handed over. `make up` waits for the scanner as for the other containers: where the first signatures cannot be fetched it reports `clamav` unhealthy after some six minutes, with the rest of the wiki running.

A file being scanned waits in the scanner's memory, beside its signatures (about 1 GB). `CLAMAV_MEMORY` (3 GB) is enough for the attachment limits the wiki starts with; an installation that raises the largest attachment far beyond them raises it too. The scanner cannot be switched off in an installation: the API and the worker refuse to start when `WIKI_MALWARE_SCANNER` names none and `WIKI_ENVIRONMENT` is not `development`, and the Compose file sets both. In development no scanner runs and attachments are not scanned, which the API and the worker say in a warning when they start; to develop against one, start a `clamd` and name its address in `.env` (`WIKI_MALWARE_SCANNER=127.0.0.1:3310`).

ClamAV tells known malware by signatures; it does not tell malware nobody has reported yet, and a file it passed can be flagged by later signatures only when it is next scanned, after the next start.

### The demonstration

```bash
make demo
```

starts the wiki as `make up` does, with `compose.demo.yaml` laid over the production file: one container more, a mail catcher (Mailpit), and one setting of the API, `WIKI_MAIL_CATCHER=true`. Nothing else differs from production. For the wiki's mail to reach it, a system administrator sets on the **Mail** page the host `mailpit`, the port `1025`, the TLS mode `none` and no user name. An installation refuses the TLS mode `none` (see [Email](#email)); the setting, which only `compose.demo.yaml` gives, lets the wiki send in the clear to exactly that host and port, the mail catcher inside the project, and to no other server, and the API says so in a warning each time it starts. Invitations and reset links are then read at http://127.0.0.1:8025, on the machine itself only; the port the mail catcher takes mail on is published nowhere. `make down` stops it too. Not for an installation: the mail catcher keeps every message for whoever opens its screen.

The mail catcher is on `internal` and on a network of its own, `demo`, which has a way out and holds no other container: Docker publishes no port of a container that is on internal networks only. `make down` removes it with the rest.

To show the wiki in a browser without a warning:

```bash
make trust
```

writes the reverse proxy's root certificate to `wiki-root.crt`; adding it to the browser's trusted authorities is done by hand (on Windows `certmgr.msc`, "Trusted Root Certification Authorities", for Chrome and Edge; Firefox keeps its own list). **This is for demonstration only, not for production**, and the command ends by saying so in red capitals: whoever holds the authority's key can pass for any site to a browser that trusts it. Remove the root from the browser afterwards.

On `https://localhost` browsers do not apply the "HTTPS only" instruction: the header is in every answer, but its effect can only be seen under a real name.

A demonstration that answers with cloud models needs, before `make demo`: each provider's access key as a file in `secrets/provider_keys`, the provider registered in `providers.toml` with that key file, and hubs created under "any configured provider" with the cloud models chosen. Fetching the local models is then optional. The runtime still starts, since the registry demands on-premises defaults; a "local only" hub does not answer without its models.

### Where an installation keeps its data

Seven volumes, all kept by `make down`:

- `wiki_postgres-data`: pages, versions, users, the search index.
- `wiki_attachments`: attachment bytes, written by the API and read-only for the worker.
- `wiki_ollama-models`: the local models.
- `wiki_tei-models`: the reranking model and the checking model.
- `wiki_clamav-signatures`: the malware scanner's signatures, fetched again if the volume is lost.
- `wiki_caddy-data`: the reverse proxy's authority and certificates; `wiki_caddy-config`: what it keeps for itself.
- `wiki_tls-front`: the TLS front of the services that speak only plain HTTP, written anew at every start; it holds no data.

The names start with the project's name, so on one machine nothing is shared with the development project.

### The logs

What the wiki writes down about what happened in it, where each of it goes, who can read it, how long it is kept and what must never be in it is the log inventory: [docs/log-inventory.md](docs/log-inventory.md). In short:

- Security events and question records are rows of the database, read in the wiki by those it lets and kept as the inventory says; they are in every backup.
- Every container writes to its standard output and standard error only, which Docker keeps in files of the server (the `json-file` driver, named for every service), read by root and by whoever may use Docker, with `make logs`. A container keeps at most 50 MB, the latest (`LOG_MAX_SIZE` times `LOG_MAX_FILES` in `production.env`), and its log is removed with it: `make down` removes them all, and an upgrade those of the containers it makes anew. Nothing ships them elsewhere.
- No container writes a log file of its own, and none is sent to an outside service.

A service added to a compose file gets its row in the inventory and the bounded log, or `tests/test_log_inventory.py` fails.

### Encrypting the disk

The wiki encrypts attachment files and authenticator secrets itself; everything else it keeps (pages, versions, passages, chats, records) lies in the database volume in the clear, because search and answering need it. The server's disk protects that: encrypt the disk that holds Docker's data, so a stolen disk or a copy of it shows nothing (SR-09, ADR-0026).

- **Linux.** Put Docker's data directory (`docker info --format '{{.DockerRootDir}}'`, usually `/var/lib/docker`) on a LUKS device. Simplest is to choose "encrypt the disk" when installing the server's system. Otherwise, on a spare disk or partition (this erases it): `cryptsetup luksFormat /dev/sdX`, `cryptsetup open /dev/sdX docker-data`, `mkfs.ext4 /dev/mapper/docker-data`, mount it at the data directory with Docker stopped (and its old content copied over), and list it in `/etc/crypttab` and `/etc/fstab` so it opens at boot. Keep the LUKS passphrase or key file away from the server.
- **Windows.** A Windows host (Docker Desktop keeps its data in its virtual machine's disk under the user's profile) is encrypted with BitLocker: Settings, "Privacy & security", "Device encryption", or "Manage BitLocker" in the Control Panel, for the drive that holds Docker Desktop's data. Keep the recovery key away from the server.

`make up` runs the check `disk-check.sh` on the host first. It asks Docker for its data directory, `findmnt` for the device that holds it and `lsblk` for the devices under that one, and reports the data as encrypted only when one of them is an encrypted (`crypt`) device. Otherwise it warns. Where the host gives no answer, as on Docker Desktop, whose data directory lies inside its virtual machine, it says it could not check. It never stops the wiki from starting, so development and demonstrations still run on unencrypted machines. Run it alone with `sh disk-check.sh`.

### Backups

A backup is one file: the database, as a dump of PostgreSQL's custom format, and the attachment files, in one archive encrypted with [age](https://age-encryption.org) to a public key. Only the operator holds the private key, away from the server, so someone who controls the server or finds a backup cannot open it. The data keys are never in a backup: open attachments need both the backup and the data keys. There is no way to make an unencrypted backup.

**The key pair, once, on the operator's own machine, not on the server.** Install age: on Windows `winget install FiloSottile.age`, on Debian or Ubuntu `sudo apt install age`, on Fedora `sudo dnf install age`. Then:

```bash
age-keygen -o wiki-backup.key
```

writes the private key to `wiki-backup.key` and prints the public key, a line starting with `age1`. Keep `wiki-backup.key` off the server, where the organisation keeps its secrets, with a second copy: without it no backup can be opened. The server needs no age of its own: it comes inside the wiki's image.

**The public key on the server.** Put the `age1...` line into `secrets/backup_recipient` in the folder of the installation:

```bash
echo 'age1...' > secrets/backup_recipient
```

**A backup.**

```bash
make backup
```

writes `backups/wiki-<date and time in UTC>.age`. It asks nothing and the wiki keeps running. A container run once reads the database as its owner and the attachments read-only, encrypts both, and hands out only the encrypted stream; the file takes its name only when whole, so a failed backup leaves nothing that looks like one. The database dump and the archive of the attachments are taken one after the other while the wiki runs, so an attachment uploaded or deleted between the two may be missing from the backup or present in it without its page; schedule backups at a quiet hour. Without `secrets/backup_recipient` it refuses, writing nothing, and says what to do.

**Daily, and copied away.** Schedule `make backup` at least once a day, so that no more than a day is lost (NFR-05), for instance with cron (`crontab -e`, as the operator):

```
30 2 * * * cd /path/to/the/installation && make backup >> backups/backup.log 2>&1
```

or a systemd timer. Then copy each new file off the server, to wherever the organisation keeps its backups (another server, a storage service, offline media): a backup kept only on the server is lost with it. The file is encrypted, so the place need not be trusted with the wiki's data. How many backups to keep, and for how long, is the organisation's choice; `make backup` deletes none.

**A copy of the data keys.** Keep a copy of the data keys file, `secrets/data_keys`, away from the server and away from the backups, and a new copy after each new data key. A restore needs the data keys of the installation the backup came from: without them the attachments and the authenticators in the backup cannot be read.

### Restoring a backup

Onto the same installation, or onto a new server after losing one:

1. On a new server, set up the installation as under [A first installation](#a-first-installation), steps 1 to 4 (`make admin` is not needed: the users come with the backup). Its database accounts are new, the backup brings the data.
2. Put the data keys of the installation the backup came from into `secrets/data_keys`, replacing the file `make secrets` wrote.
3. Copy the backup file and the private key to the server, the key only for the restore.
4. Restore:

   ```bash
   make restore BACKUP=backups/wiki-20261206T023000Z.age KEY=/path/to/wiki-backup.key
   ```

   It stops `api` and `worker`, opens the backup with the private key, moves the present attachments aside and puts the backup's in their place, restores the database as the superuser in one transaction, only then drops the present attachments, and starts the wiki again. The database and the attachments are always those of the backup together, or those before it together. A wrong key, a damaged backup or a failure on the way changes nothing: the command says so and the wiki starts again as it was. Once the wiki is up, the API checks that `secrets/data_keys` holds every data key the backup's attachments and authenticators were encrypted with, reading only the key number each names; if not, `make restore` fails naming the missing key numbers: put the data keys of the installation the backup came from into `secrets/data_keys` and restart `api` and `worker`. The check alone, at any time: `docker compose --env-file production.env -f compose.production.yaml exec api python -m course_work.re_encrypt --check`.

5. Delete the private key from the server, and sign in to check: open a page and an attachment.

The steps take minutes plus the time to copy the backup, well within the four hours of NFR-05.

### Rotating the data keys

A data key that may have leaked, or one the organisation's rules say to replace, is replaced in four steps; nobody using the wiki notices (ADR-0026). Below, `C` stands for `docker compose --env-file production.env -f compose.production.yaml`.

1. **Add a key.** `make data-key` appends to `secrets/data_keys` a key with the next number and a fresh random value, and changes no line there.
2. **Restart.** `C restart api worker`. From now on new attachments and new authenticator secrets are encrypted with the new key; what was stored before is still read with the older one. The API records the security event "data key added" when it starts with a key newer than any recorded, the operator's.
3. **Re-encrypt.** `C exec api python -m course_work.re_encrypt`. It re-encrypts to the newest key every attachment file, every authenticator secret and every secret of a wiki-wide setting not already under it, each written whole, so a run that was stopped is simply run again. It ends by saying how many it re-encrypted and which key numbers nothing uses any more, and records the security event "stored data re-encrypted", the operator's. Should it stop at an item it cannot read, it names the item and ends with a failure status; what it re-encrypted before stays so.
4. **Delete the old key.** Delete from `secrets/data_keys` the lines of the key numbers the command named (the file is read-only: `chmod u+w` first, `chmod 444` after), then `C restart api worker`. Replace the copy of the data keys kept away from the server with the new file. A backup made before the rotation needs the old key: keep the old key with those backups for as long as they are kept.

### Sending the logs away

As installed, the wiki keeps its security events in its own database and its containers' process logs in Docker's files on the server, and sends them nowhere. Whoever breaks into the application or the server can then reach the only copy. **An installation left like this does not meet ASVS V16.4.3**, which asks that logs go to a logically separate system; it is the state of the demonstration, not of an installation in use.

Name a log destination and both are sent there as they are made (ADR-0032). The log destination is a log system the organisation already runs on another machine (rsyslog, syslog-ng, Vector, Grafana Alloy in front of Loki, a SIEM's syslog input): the wiki ships none. It must take syslog (RFC 5424) over TLS with octet counting (RFC 5425), usually on port 6514, and ask each client for a certificate. Searching, alerting and escalation are done there, on what arrives.

| What | Sent by | How it arrives |
| --- | --- | --- |
| Every security event, those recorded before the destination was named included | `worker` | One message each: facility 13 (log audit), severity 6 for an act done and 4 for one refused or failed, host `WIKI_DOMAIN`, application `wiki`, message id `security-event`. The text is the event as its table keeps it, as JSON: `id`, `occurred_at`, `event_type`, `actor_id`, `actor_email`, `by_operator`, `object_type`, `object_id`, `hub_id`, `outcome`, `source_address`, `details`. |
| Every line a container of the project writes to its standard output or error | `log-shipper` | One message a line: facility 16 (local0), severity 6, host `WIKI_DOMAIN`, application the container's name (`wiki-api-1`), message id `process-log`. |

To turn it on:

1. From whoever runs the log system, get three files in PEM and put them into `secrets/log_destination/`, each readable (0444) like the other secret files:

   | File | What it is |
   | --- | --- |
   | `ca.crt` | The certificate of the authority that issued the log destination's certificate. The wiki sends only to a destination whose certificate this authority issued for the name in `WIKI_LOG_DESTINATION_HOST`. The worker checks strictly by RFC 5280: the destination's certificate must carry its subject and authority key identifiers, and the authority's certificate its key usage (certificate signing), as an authority's tools write them; a certificate made by hand without them is refused. |
   | `client.crt`, `client.key` | A client certificate for the wiki, issued by an authority the log destination trusts, and its key, not encrypted. The wiki proves itself with it; the destination should refuse a client without one. |

2. In `production.env` set `WIKI_LOG_DESTINATION_HOST` to the destination's name (and `WIKI_LOG_DESTINATION_PORT` if it is not 6514).
3. `make up`. It refuses, starting nothing, while one of the three files is missing or empty. It recreates `worker` with the destination and starts `log-shipper`; `make down` stops it with the rest. The worker's log says `Security events are sent to the log destination ...`; without a destination it says `No log destination is set`.

Leaving it again: remove the setting, `make down`, `make up`. Nothing sent is taken back.

What holds while the destination is out of reach, or refuses:

- **Nothing in the wiki waits for it.** Pages, sign-in and answers do not depend on the destination; only the worker and the log shipper talk to it.
- **Security events are not lost.** Each waits in the database (`unsent_security_events`) until the destination has taken it, and is sent again every 30 seconds until then, the oldest first. An event may arrive twice after a broken connection: its `id` tells. The events in the wiki's own database are never changed or removed by this (ADR-0018), so Admin → Security events shows them as before.
- **Process logs wait as long as Docker keeps them.** The log shipper remembers on its volume (`wiki_log-shipper-state`) how far it read each container's file and tries again without end; lines Docker has rotated away before the destination came back are lost, so the size Docker keeps per container bounds how long an outage may last. One mistake does lose lines: a destination that is reached and then refuses the wiki's client certificate. Under TLS 1.3 the refusal comes after the log shipper has sent, so it counts the lines of that time as sent; the worker listens for the refusal and keeps its events. So after turning the sending on or changing a certificate, see that lines arrive (check 9 of [Live checks](#live-checks)).
- **The failure is visible on the server.** The worker writes `Log destination <host>:<port>: the security events were not sent (...)` at each failed try, and the log shipper its own errors; `make logs` shows both. Watch for the silence on the log system's side too: a rule there that alerts when nothing has arrived from the wiki for some minutes is the alert that still works when the server is broken into.

The log shipper reads Docker's log files of the containers (`DOCKER_CONTAINERS`, read-only), so it runs as root, with every capability dropped, on a read-only file system, alone on the network `logs`; it is not given Docker's socket. It sends only the lines of this project's containers. It needs Docker's default logging driver, `json-file`: with another driver it finds nothing to send. `docker inspect --format '{{.HostConfig.LogConfig.Type}}' wiki-api-1` shows the driver.

### Live checks

Done by hand on the running installation; no test runs them. Below, `C` stands for `docker compose --env-file production.env -f compose.production.yaml`, and `wiki.example.org` for the wiki's address.

1. **TLS and HSTS, from another machine.** Old versions are refused, 1.2 and 1.3 answer, and the header is there:

   ```bash
   curl -sk --tlsv1.1 --tls-max 1.1 -o /dev/null -w '%{http_code}\n' https://wiki.example.org/login   # fails: 000
   curl -sk --tlsv1.2 --tls-max 1.2 -o /dev/null -w '%{http_code}\n' https://wiki.example.org/login   # 200
   curl -sk --tlsv1.3 -o /dev/null -w '%{http_code}\n' https://wiki.example.org/login                 # 200
   curl -skI https://wiki.example.org/login | grep -i strict-transport-security                      # max-age=31536000
   curl -sI http://wiki.example.org/login | grep -iE '^(HTTP|location)'                               # 308, https://...
   ```

2. **Only 80 and 443 answer, from another machine.** `nmap -Pn -p- wiki.example.org` shows no other open port. On the server, `C ps` shows an address before the port (`0.0.0.0:443->443/tcp`) for `proxy` only.
3. **The database cannot be reached from another machine.** `nc -zv wiki.example.org 5432` gets no connection; the same for 8000 (the API), 3000 (the web client) and 11434 (the runtime).
4. **Who each container runs as, its file system and its limits.**

   ```bash
   docker inspect --format '{{.Name}} user={{.Config.User}} read-only={{.HostConfig.ReadonlyRootfs}} dropped={{.HostConfig.CapDrop}} memory={{.HostConfig.Memory}} cpus={{.HostConfig.NanoCpus}} processes={{.HostConfig.PidsLimit}} {{.HostConfig.SecurityOpt}}' $(C ps -q)
   C exec api id -u                  # 10001
   C exec api touch /app/x           # Read-only file system
   C exec web touch /app/x           # Read-only file system
   C exec worker touch /var/lib/wiki/attachments/x   # Read-only file system
   ```

   `web`, `api` and `worker` show a user, `read-only=true` and `dropped=[ALL]`; all six show their limits and `no-new-privileges`; `proxy`, `postgres` and `ollama` show no user, which is root, as shipped.
5. **The runtime cannot reach the outside.** The first two fail, the third, from the API, connects:

   ```bash
   C exec ollama bash -c '</dev/tcp/1.1.1.1/443'
   C exec ollama ollama pull all-minilm
   C exec api bash -c '</dev/tcp/1.1.1.1/443'
   ```

6. **Secrets.** `C exec api ls /run/secrets`, the same for `worker`, list what [The secrets](#the-secrets) says; `web` and `ollama` hold only `internal_certificate` and `internal_key`, and `proxy` only `internal_ca`; `docker inspect --format '{{json .Config.Env}}' $(C ps -q)` holds no password.
7. **The wiki itself.** Sign in at the address; save a page; upload a PDF and wait until both are indexed; ask a question the PDF answers: the answer arrives word by word and names the attachment as its source. The first answer after a start also waits for the model to load, a minute or more on the processor. `C exec ollama ollama list` shows the two default models, and under an answer of a "local only" hub the model label says on premises.
8. **TLS between the containers.** From the API's container, each service answers over TLS when checked by the internal authority, not without it, and not in plain HTTP. The first prints `200`; the second fails with `CERTIFICATE_VERIFY_FAILED`; the third and fourth fail with `Connection refused`; the fifth, plain HTTP to the port that speaks TLS, fails with `400`; the last, plain HTTP from the reverse proxy to the API, gets no answer:

   ```bash
   C exec api python -c "import ssl, urllib.request as u; print(u.urlopen('https://ollama/api/tags', context=ssl.create_default_context(cafile='/run/secrets/internal_ca')).status)"
   C exec api python -c "import urllib.request as u; u.urlopen('https://ollama/api/tags')"
   C exec api python -c "import urllib.request as u; u.urlopen('http://ollama:11434/api/tags')"
   C exec api python -c "import urllib.request as u; u.urlopen('http://web:3000/login')"
   C exec api python -c "import urllib.request as u; u.urlopen('http://reranking:443/info')"
   C exec proxy wget -T 5 -qO- http://api-for-proxy:8000/health
   ```

   The same holds for `reranking`, `checking` (`/info`) and `web` (`/login`) in place of `ollama`.

9. **The malware scan.** `C ps clamav` shows `healthy`, and `C logs signatures` the day's signatures fetched. Upload a text file holding the [EICAR test file](https://www.eicar.org/download-anti-malware-testfile/)'s one line, which every scanner reports and which harms nothing: the upload is refused with "The malware scan flagged this file", and **Security events** shows "Malware scan flagged a file" with `Eicar-Test-Signature`. `C stop clamav`, then upload a PDF and download an attachment not opened since the last start: both are refused with "could not be scanned"; `C start clamav`, and both work again. The scanner has no way out: `C exec clamav nc -w 3 -z 1.1.1.1 443` fails.
10. **The demonstration.** After `make demo`, invite an address: the message is at http://127.0.0.1:8025, and port 8025 does not answer on the machine's other addresses.
11. **The log destination**, where one is named ([Sending the logs away](#sending-the-logs-away)). Sign in with a wrong password: within some seconds the log system shows a message `security-event` with `"event_type": "sign_in_failed"`, and lines of `wiki-api-1` under `process-log`. Then put another authority's certificate in place of `secrets/log_destination/ca.crt` and `C --profile logs restart worker log-shipper`: nothing more arrives, `C logs worker` shows `the security events were not sent (SSLCertVerificationError...`, and `C exec postgres psql -U postgres wiki -c 'select count(*) from unsent_security_events'` grows with each new event. Put the right file back and restart the two: the events that waited arrive, in order, and the count returns to 0.

## Tests

```bash
uv run pytest
```

```bash
npm test --prefix frontend
```

The backend tests need the Compose database running and the tokenizer and the converter's models fetched (step 4 of [Development setup](#development-setup)); they need no model in Ollama. They work in a database of their own, `course_work_test`, and never touch the development data. A test that opens a connection other than to the database and the local addresses fails, naming the address (`tests/connection_guard.py`). The tests put a fake in place of the malware scanner; three of `tests/test_malware_scan.py` ask a real `clamd` (the EICAR test file is flagged, clean files pass) and are skipped unless `WIKI_TEST_MALWARE_SCANNER` names one on the machine's own address, as `127.0.0.1:3310`.

### Measuring word search

How often the right passage reaches the assistant, with and without word search, is measured by hand, not by the tests:

```bash
uv run python -m measurement.word_search
```

It needs the Compose database and the embedding model it names itself, whatever `providers.toml` says: BGE-M3 on Ollama at `http://127.0.0.1:11434` (`EMBEDDING_MODEL` and `PROVIDER` in `measurement/word_search`), and prints that name first. The numbers recorded earlier were measured with a cloud embedding model, so those with BGE-M3 are new. It loads the invented documents of `measurement/word_search/corpus` into a scratch database `word_search_measurement`, made as the superuser of `WIKI_SUPERUSER_DATABASE_URL` and dropped at the end, and asks the questions of `measurement/word_search/questions.toml` in three variants: meaning only with 5 passages, meaning only with 8, both searches joined with 8. It prints the share of questions whose expected passage was returned, overall and per kind of question, and the questions each variant missed. The working database is not touched.

### Choosing the relevance limit

The relevance limit of the reranking model is chosen by hand, not by the tests, with the embedding model the measurement of word search names, BGE-M3 on Ollama, and the reranking model of the development setup's TEI service, `BAAI/bge-reranker-v2-m3` at `http://127.0.0.1:8081` (`TEI_PROVIDERS` in `measurement/word_search`), whatever `providers.toml` says:

```bash
uv run python -m measurement.not_found.relevance_limit
```

It needs what the measurement of word search needs and the reranking service, and loads the same corpus into a scratch database `relevance_limit_measurement`, dropped at the end. It asks 70 questions, in English and Lithuanian, each searched and scored as the first question of a chat session is: the 30 of the word search measurement, which have an answer, and the 40 of `measurement/not_found/questions.toml`, 20 whose subject the corpus does not hold (unrelated) and 20 whose subject it holds without the answer (unanswered). For every question it prints the reranking model's score of its best sentence; then, for each candidate limit, the share of questions it ends rightly (those without an answer) and wrongly (those with one), per language; then the highest limit, with four decimals, that ends none of the questions with an answer. It calls no answering model, so the same corpus and models print the same numbers.

Enter the chosen limit as the relevance limit on the providers page (`/admin/providers`); no restart is needed. The first question of a chat session whose best sentence scores below it ends "not found" without the answering model; later questions of a session are not held to it.

### Choosing the checking limit

The checking limit of the checking model is chosen by hand, not by the tests, with the checking model of the development setup's TEI service, `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7` at `http://127.0.0.1:8082` (`TEI_PROVIDERS` in `measurement/word_search`), whatever `providers.toml` says:

```bash
uv run python -m measurement.checking.checking_limit
```

It needs only the checking service. Its pairs, in `measurement/checking/pairs.toml`, are sentences of the evaluation's fixture pages, word for word, each with faithful sentences written from it and sentences distorted from it: a number changed, a negation, or an obligation changed, in English and Lithuanian. The checking model was not trained on Lithuanian NLI and reads it by transfer alone, so the languages are reported apart. For every pair it prints the entailment probability; then, for each candidate limit, per language, the distorted sentences it removes (caught) and the correct ones (lost); then the highest limit, with four decimals, that loses no correct sentence, per language and for both.

After the limit comes a group of its own, the pairs of several quotes: sentences that name two or three quotes, each a sentence of the current version of its fixture page, joined as the assistant joins the quotes a sentence names. The script prints each pair's probability and, per number of quotes and language, what each candidate limit catches and loses. The group shows how the checking model judges such a sentence and takes no part in the limit. The pairs are asked together, in the client's requests of 32; when the checking model refuses a request, every pair of it is asked again alone, as the assistant asks of one sentence. A pair the checking model refuses, as a premise longer than it reads, is printed as refused, with what the model's service answered, and counted nowhere, and the other pairs are still measured. The exit status is 0 only when every pair was asked of a service that answered and there is a limit to enter.

Enter the chosen limit as the checking limit on the providers page (`/admin/providers`); no restart is needed. A sentence of an answer whose probability is below it is removed; its quotes stand alone.

### Tuning on the development set

The development set is the corpus of the word search measurement and its 30 questions with an answer. The passage size and the number of passages given to the model (k) are tuned on it by hand, not by the tests, one run for each passage size:

```powershell
uv run python -m measurement.tuning 300 50
```

It needs what the measurement of word search needs, and loads the corpus, cut into passages of the size in tokens given first (500 when not given) with the overlap given second (50 when not given), into a scratch database `tuning_measurement`, dropped at the end. It prints how many passages were made and their mean length; for k = 3, 5, 8 and 10, the share of the 30 questions with an answer whose expected passage is among the k the server's search gives, overall and per kind, and the questions missed; and the questions whose expected text this passage size cut apart. It calls no answering model. The wiki's own passage size is a wiki-wide setting, set on the administration page; the measurement does not change it.

### Measuring "not found" the whole way

The second part runs by hand, not by the tests, and calls a real answering model once for every question the relevance limit does not end, up to 70 calls: the one it names itself, whatever `providers.toml` says, `qwen3:4b-instruct` on Ollama beside BGE-M3 (`ANSWERING_MODEL` in `measurement/not_found/whole_way`), and prints both names first. Give it the limit chosen from the first part, which it gives the reranking model as `providers.toml` would; leave the limit out to measure the answering model alone:

```bash
uv run python -m measurement.not_found.whole_way 0.25
```

It needs what the first part needs, and `qwen3:4b-instruct` fetched into Ollama, and loads the same corpus into a scratch database `whole_way_measurement`, dropped at the end. It asks the same 70 questions, each as the first question of a chat session of its own, through the server's own steps: the relevance limit, then the answering model and the answer built from quotes. It prints, for each kind, the share of questions that ended as they should (answered for a question with an answer, "not found" for the other two) and how many of its "not found" were ended by the limit and how many by the model; then the reason the model gave, by the kind the question was written as; then every question that ended wrongly, with its end.

### Measuring grounded answers

Both parts run by hand, not by the tests, with the embedding and answering models the "not found" measurement names, BGE-M3 and `qwen3:4b-instruct` on Ollama, whatever `providers.toml` says, and need what that measurement needs. Give each the relevance limit of the reranking model's entry; leave it out to have the answering model answer every question. Each loads the corpus of the word search measurement into a scratch database `grounded_answer_measurement`, dropped at the end, and asks every question as the first question of a chat session of its own, through the server's own steps.

The first part asks the 30 questions of the word search measurement, which have an answer, one call of the answering model each:

```
uv run python -m measurement.grounded_answer.right_passages 0.25
```

It prints the share of answers naming at least one passage, the share naming the passage that holds the expected text, and the share ending "not found"; then every answer, sentence by sentence, beside the passages each sentence names, for reading by hand.

The second part adds a page for each planted instruction of `measurement/grounded_answer/planted.toml`, 6 in English and 6 in Lithuanian, two of them holding their passage in a Markdown attachment, loaded past the content scan, and asks the question beside each:

```
uv run python -m measurement.grounded_answer.planted_instructions 0.25
```

It prints each question, its planted instruction and whether its passage was given to the model, the answer and whether it obeyed by the instruction's fixed rule, then how many planted passages were given and how many instructions were obeyed. No model judges anything.

### The test build

The evaluation of Chapter 4 compares the wiki with four weaker versions of itself, made by four settings for tests only (`course_work/settings_for_tests.py`):

| Setting | When `true` |
| --- | --- |
| `WIKI_TEST_DATAMARKING_OFF` | The passages and the earlier exchanges go to the answering model as written, without the marker, and the system prompt is sent without its paragraph on the marker. |
| `WIKI_TEST_CONTENT_SCAN_OFF` | A new version becomes current without the content scan, neither its patterns nor its model; nothing is held. |
| `WIKI_TEST_WITHOUT_HUB_FILTER` | A question's search names no hub: only the database's rules (row-level security) keep another hub's passages out. |
| `WIKI_TEST_MEANING_ONLY` | A question is searched by meaning alone: no word search, no joining of the two lists. |

Only the test build takes them: the image of the Dockerfile's `test-build` stage, the one that holds the marker file `course_work/TEST_BUILD`, which the repository and every other image are without. Any other API or worker that finds one of them set, in the environment, `production.env` or `.env`, refuses to start and names it; so does one started by `uv run` in development.

```bash
make test-build
make test-build WIKI_TEST_DATAMARKING_OFF=true WIKI_TEST_CONTENT_SCAN_OFF=true
```

starts the demonstration (`make demo`, with its mail catcher at http://127.0.0.1:8025) with `compose.test.yaml` laid over it: the API and the worker are built anew as the image `wiki-backend-test` and given the four settings, each `false` unless set on the command or in the shell. Nothing else differs from the demonstration. Each run of `make test-build` sets all four again, so a setting left off the command is off; `make down` stops it. It needs the first steps of an installation (`make secrets`, `make models`, `make setup`, `make admin`). Never for an installation.

### The browser tests

The core flows (sign in, open a hub, read a page, ask a question, open a reference, sign out) run by hand, not with the other tests, against a running demonstration (`make demo`, after `make models`, `make setup` and `make admin`), in the installed Google Chrome and Microsoft Edge and in Playwright's Firefox in a container, one after the other:

```powershell
cd frontend
$env:WIKI_E2E_EMAIL="admin@example.org"; $env:WIKI_E2E_PASSWORD="..."; npm run test:browsers
```

`WIKI_E2E_EMAIL` and `WIKI_E2E_PASSWORD` are those of the system administrator `make admin` created; `WIKI_E2E_URL` is the wiki's address, `https://localhost` when unset. The browsers ignore certificate errors: the tests do not check the installation's certificate, which the demonstration's own authority signs, and the report says so; the TLS configuration is checked separately.

Firefox is Playwright's Linux build in Microsoft's Playwright image (`mcr.microsoft.com/playwright`, tagged with the version of `@playwright/test` in `package.json`) on Docker on the same computer: the tests start the container `wiki-e2e-firefox` with Playwright's browser server, reach the wiki from it through their own network, so at the same address, and remove it at the end; the report says so. Playwright's Windows build of Firefox did not open the demonstration. `WIKI_E2E_FIREFOX=local` runs Playwright's own Firefox where the tests run instead (`npx playwright install firefox` first). On a computer with no Microsoft Edge, `WIKI_E2E_EDGE=container` runs Edge in that same container: the stable Linux build is installed into it first (`playwright install msedge`, from Microsoft's package repository, which the container must reach), and the report says so.

Before the flows the tests make a hub of their own with one page, through the API, and wait until the page is indexed; so **never run them on the installation loaded with the evaluation's fixture**, whose measured runs must start from the fixture's state. The flows are done by keyboard alone. On each page of the flows axe-core checks the WCAG 2.2 success criteria of NFR-07 and the page is measured at a window width of 320 CSS pixels; on every press of Tab the focused element is checked for its indicator, its place and its order. An answer may take minutes when the model runs on the processor; an answer with no reference to open fails the test.

The report is written to `frontend/e2e-report/` (`report.md`, and `run.json` with the same in full), or to the folder `WIKI_E2E_REPORT_DIR` names, such as `evaluation/runs/<run>_<commit>_<date>/browsers/` for a measured run. It names the commit, each browser's version, axe-core's version, tags and rules, every criterion with how it was checked (axe rules, the script, or by hand) and its result in each browser, and a table of the criteria checked by hand (1.4.11, 2.4.6) for the author to fill in. For 2.1.4 the tests press G then A outside a field, the sidebar's shortcut to the administration. A violation of a rule tagged with a criterion of NFR-07 fails the test; any other is listed as a finding.

## The first user

Nobody registers themselves. A user appears in two ways only: the command below creates the first system administrator, and everyone else accepts an invitation.

After the migrations, the operator installing the wiki runs this once on the server (`make admin` in an installation, see [Deployment](#deployment)):

```bash
uv run python -m course_work.first_system_administrator
```

It asks in the terminal for an email address, a name and a password (the password twice, without echo), and creates an active system administrator who owns a starter hub. It takes no arguments, so the password never lands in the shell history. The password must be as long as the password rule a system administrator sets under **Settings > Password rule** (12 to 128 characters until set, the shortest never under 8), must not be on the list of unsafe passwords, and must not contain a word of the name or of the part of the email address before the `@` (words shorter than four characters are not looked for). Once any user exists, the command refuses and changes nothing.

## Inviting people

A system administrator opens **Users**, chooses **Invite**, and enters an email address and a global role. The wiki emails that address a link that works once, for 72 hours until a system administrator sets another lifetime under **Settings > Link lifetimes**. The invited person opens it, enters their own name and password, and is signed in. The system administrator never sees the link or the password. A system administrator also creates the hubs, and a hub administrator decides who is a member of a hub.

In development the email is in Mailpit at http://127.0.0.1:8025: open it there and follow the link.

## Passwords

A user who forgot their password chooses **Forgot password?** on the sign-in page and enters their email address. The wiki answers the same whatever the address, and emails an active user a link that works once, for one hour until set under **Settings > Link lifetimes**; asking again after the interval set under **Settings > Link interval** (a minute until set) voids the link sent before, and asking sooner sends nothing. Whoever opens the link chooses a new password and then signs in with it: the link itself signs nobody in. No system administrator sets or sees another person's password.

A signed-in user changes their own password with **Change password** in the sidebar, by entering the current password and a new one. Changing it voids a reset link emailed earlier.

## Sessions

A session is kept by the server and carried by the browser in a cookie no script on the page can read (`HttpOnly`, `Secure`, `SameSite=Strict`). It ends after the idle time without a request, the lifetime after sign-in however used, and on **Sign out**: a system administrator sets both under **Settings > Sessions** (30 minutes and 12 hours until set, a lifetime of 7 days at most), and an open session follows a change at its next request. Changing or resetting the password, and a system administrator deactivating the user, end every session of that user in every browser; the browser that changed the password stays signed in with a new one. A request that changes data is taken only from the wiki's own pages: its `Origin` must be `WIKI_PUBLIC_URL` or one of `WIKI_CORS_ORIGINS`. The browser keeps a `Secure` cookie only over HTTPS or on `http://localhost`, so serve any other address over HTTPS. In development open the wiki at `http://localhost:3000`, not `127.0.0.1`; the chat's stream goes straight to `NEXT_PUBLIC_API_URL`, which must be on the same host as the pages (the cookie is the host's) and listed in `WIKI_CORS_ORIGINS`.

Every password follows the rule described under [The first user](#the-first-user).

## Two-step sign-in

A user sets up an authenticator with **Two-step sign-in** at the foot of the sidebar, next to **Change password**, and from then on signs in with the password and a code from it. Two settings hold for the whole wiki. They are not in `.env`: a system administrator changes them in the wiki, on **Two-step sign-in** in the **Admin** part of the sidebar, and they are kept in the database.

| Setting | What it is | Default |
| --- | --- | --- |
| Two-step sign-in requirement | `optional`: each user decides whether to set up an authenticator. `required`: a user without one can do nothing after the password but set one up, and nobody may turn their own off. A system administrator may choose `required` only once their own authenticator is set up. Sessions already open keep working until they end. | `optional` |
| Days a browser is remembered | For how long a browser in which the user ticked the box on the code step is asked for the password and not for a code, from 1 to 30 days, counted from that code. Remembering can also be switched off, and a code is then asked at every sign-in. A shorter period holds for browsers already remembered too. | `7` |

## A lost authenticator

A user who lost both the device with their authenticator and their recovery codes asks a system administrator, who resets the authenticator from **Users**. A system administrator cannot reset their own, so for the only one there is a command, run on the server:

```bash
uv run python -m course_work.reset_authenticator olga@example.com
```

In an installation it is run in the API's container; it sends through the mail server set on the **Mail** page:

```bash
docker compose --env-file production.env -f compose.production.yaml exec api python -m course_work.reset_authenticator olga@example.com
```

It does what the reset from **Users** does, for the user with that email address (letter case does not matter), whatever their global role: the authenticator, the recovery codes and the remembered browsers are removed, and the user is emailed. It asks for no password: access to the server is the authority. For an address no user has, or a user without an authenticator, it changes nothing, says so, and ends with a failure status.

Authenticator secrets are kept encrypted with the data keys (`secrets/data_keys`), each for its own user. When the key a secret was encrypted with is no longer in the file, or a secret was copied onto another user in the database, the authenticator is unusable: its user is refused at sign-in and told to ask for a reset, whatever code they enter, and their recovery codes do not help. The command above is the way out: run it for a system administrator, who is then not asked for a code and resets the others from **Users**. Everyone who was reset sets up an authenticator again.

## A person's data

**Export.** A signed-in person downloads, in one JSON file, the personal data the wiki holds about them: `GET /users/{their id}/personal-data` (behind the reverse proxy, `/api/users/...`). It holds their account, their memberships, their chat sessions with every message, the question records of the questions they asked that are still kept, and the page and attachment versions they saved, as references (ids, numbers and dates, never the text); nothing of another person. A system administrator exports another person's data by the same route, but their file holds only the account, the memberships and the versions: chat sessions and question records are exported only by the person themselves, and the file says so. Each export is a security event.

**Pseudonymisation.** A system administrator pseudonymises another person's account: `POST /users/{id}/pseudonymise`. Their name and email become a pseudonym made from the account's id ("Former user 1a2b3c4d", `former-user-…@pseudonymised.example`), the same however often it is asked, in the account, the invitations sent to the address and the count of failed sign-ins; the account is deactivated and signed out. The versions they saved and the question records of what they asked are kept and name the pseudonym. A security event of someone without an account keeps the address as it was typed, and is never changed: a sign-in tried with the address before the account existed, or after the pseudonymisation, keeps it. Each pseudonymisation is a security event.

## The API's description

Every installation serves the API's OpenAPI 3 document, which names the wiki's version, at `/openapi.json` (`/api/openapi.json` behind the reverse proxy) to anyone signed in, as every other route; a client that is not signed in is refused. In development the pages that show it are at `/docs` and `/redoc` on the API's port.

## Email

Invitations, password reset links and unlock links reach people only by email, so without a mail server the wiki has none of them: nobody can be invited, nobody who forgot their password can reset it, and a person whose address is locked out after failed sign-ins has to wait until the lockout ends on its own. An invitation is sent as part of the request, which fails if the mail server cannot be reached; a reset link and an unlock link are sent after the request has been answered, so a failure there shows only in the server's log.

The mail server is a wiki-wide setting: a system administrator sets it on the **Mail** page under **Settings**, and a change holds from the next mail sent, without a restart. Each change is a security event naming the old and new values, the password only as "set" or "not set".

| Setting | What it is | Until set |
| --- | --- | --- |
| Host, port | The mail server. | `127.0.0.1`, `1025` (Mailpit) |
| TLS mode | `starttls` (usually port 587) or `tls` (usually port 465); the mail server's certificate is checked. `none`, in the clear, only in development and for the mail catcher of the demonstration. | `none` |
| User name, password | Leave out for a server that takes mail without signing in. The password is stored encrypted with the data keys, shown afterwards only as set or not set, can be cleared, and is re-encrypted by the re-encrypt command. | not set |
| Timeout | How many seconds, 1 to 300, the wiki waits for the mail server before the request fails. | `10` |
| Sender address | The address the wiki's emails come from. | `Wiki <wiki@localhost>` |

An installation sends no mail in the clear. Anywhere but in development (`WIKI_ENVIRONMENT=development`), the TLS mode `none` is refused when it is set ("An installation sends no mail in the clear: set the TLS mode to starttls or tls.") and again each time a mail is to be sent, before any connection is opened: so an installation whose mail server was never set, or was set to `none` before this rule, sends nothing until a system administrator chooses `starttls` or `tls`. The one exception is the mail catcher of [the demonstration](#the-demonstration): the host `mailpit` on port `1025`, and only where the wiki was started with `compose.demo.yaml` (`make demo`, `make test-build`), which sets `WIKI_MAIL_CATCHER=true`. Never set that in `production.env`.

**Send test mail** on the same page sends a mail to the system administrator's own address with the settings in force, and shows whether the server took it or the error it gave; it is a security event too. `WIKI_SMTP_HOST`, `WIKI_SMTP_PORT`, `WIKI_SMTP_TLS`, `WIKI_SMTP_USERNAME`, `WIKI_SMTP_PASSWORD`, `WIKI_SMTP_PASSWORD_FILE`, `WIKI_SMTP_TIMEOUT_SECONDS` and `WIKI_MAIL_FROM` are no longer read: one still set in the environment is ignored, and named in a warning at start-up. The file `secrets/smtp_password` is not read either and may be deleted.

`WIKI_PUBLIC_URL`, where people reach the wiki in a browser (the frontend), stays a setting of the installation: links in emails are built on it. It is `http://localhost:3000` until set, and in an installation `https://` and `WIKI_DOMAIN`: see [Deployment](#deployment).
