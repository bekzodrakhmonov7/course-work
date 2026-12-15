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

The network `internal` has no way out of the server; `outside` has one, for cloud providers, the mail server and a publicly trusted certificate. So the runtime, the database and the web client open no connection to the outside whatever they do, and only the reverse proxy publishes ports. A third network, `proxy-api`, has no way out either and holds the reverse proxy and the API alone: the reverse proxy reaches the API on it, and the API believes what a request says about the address it came from (`X-Forwarded-For`) only when the request comes from that network. A request sent to the API by any other container counts as that container's, so no container can pass a made-up address for a client's to sign-in lockout or to the limits of requests. The network's addresses are fixed (`PROXY_SUBNET`, see [The settings](#the-settings)). Pages, the API and streamed answers are under one address, `https://` and `WIKI_DOMAIN`.

No container may gain privileges and each has limits of memory, processor and processes. The wiki's own containers (`web`, `api`, `worker` and the commands run once) also run as a user other than root (1000 for the web client, 10001 for the Python image; the fetching of the TEI models by `make models`, run once and removed, runs as root, the owner of the volume TEI reads), on a read-only file system with temporary space in memory, with every capability dropped. The third-party containers (`proxy`, `postgres`, `ollama`, `reranking`, `checking`, and the mail catcher of the demonstration) run as their images ship them: as root at start, on a writable file system, with the default capabilities. `tests/test_deployment.py` keeps these rules: it reads the configuration Docker Compose renders and starts nothing.

Not part of the project: a scan of the libraries and images, and written steps for replacing a secret. Encrypting the disk is the operator's: see [Encrypting the disk](#encrypting-the-disk).

### What the server needs

- Linux with Docker Engine, its Compose plugin and `make`. The `Makefile` is for Linux; each command is a few `docker compose` commands, which `make -n <command>` prints.
- Ports 80 and 443 free.
- Internet access while the images are built and the models fetched. A running installation needs none, unless it uses cloud providers, an outside mail server or a publicly trusted certificate.
- Disk: about 4.5 GB for the two images of the wiki and about 6 GB for the two default models.
- Memory and processors for the limits below, or lower limits. The limits are ceilings, not reservations: with both default models loaded on the processor the runtime was seen to hold about 9 GB, the worker under 1 GB and the rest under 300 MB each.

### A first installation

In the folder of the repository, in this order:

1. Write the settings:

   ```bash
   cp production.env.example production.env
   cp providers.example.toml providers.toml
   ```

   In `production.env` set `WIKI_DOMAIN` to the name people will type (leave `localhost` to try the wiki on the machine itself); see [The settings](#the-settings). The mail server is set later, on the **Mail** page: see [Email](#email). Lower `OLLAMA_CPUS` if the server has fewer than 8 processors: Docker refuses to start a container that asks for more than the machine has. In `providers.toml` change the address of the on-premises provider to `http://ollama:11434`, the runtime's name on the internal network, and those of the reranking and checking providers to `http://reranking:80` and `http://checking:80`; see [Models](#models) for the rest of that file.

2. `make secrets` writes every secret file into `./secrets`, each with a random value.
3. `make models` fetches the default answering and embedding models (about 6 GB for the example registry). The first command that needs an image builds it, so this one also builds the Python image (several minutes).
4. `make setup` makes the database accounts and runs the migrations.
5. `make admin` creates the first system administrator: it asks in the terminal for an email address, a name and a password (twice, without echo). See [The first user](#the-first-user).
6. `make up` starts the eight containers and waits until they answer.

Every command from step 3 on first looks for the secret files and `providers.toml`, and stops, starting nothing, with the name of the one that is missing and the command that writes it. Nothing looks whether `make setup` was run: `make up` before it starts the containers, the API cannot sign in to the database and is reported unhealthy, and `make logs` says why.

The wiki is at `https://localhost`, or `https://` and your `WIKI_DOMAIN`. Sign in as the system administrator of step 5. Until the certificate is one the browser trusts, the browser warns first: see [The certificate](#the-certificate).

### The commands

Run in the folder of the repository. `make` alone prints this list.

| Command | What it does and changes | When |
| --- | --- | --- |
| `make secrets` | Writes the secret files of [The secrets](#the-secrets) into `./secrets` with random values. It never overwrites a file that exists, so a second run changes nothing. | Once, first. Again after deleting a file, to get a new one; see the note under [The secrets](#the-secrets). |
| `make models` | Asks the wiki itself which answering and embedding model `providers.toml` marks as defaults (a container on no network), then fetches them into the volume `wiki_ollama-models` with a container of the runtime's image that is run once, alone on a network with a way out, and removed. A default of a provider that is not the project's runtime (an Ollama at `http://ollama:11434`) is not fetched, and the command says which. Then fetches the reranking model and the checking model (`RERANKING_MODEL`, `CHECKING_MODEL` in `production.env`, the names `providers.toml` gives them) from Hugging Face into the volume `wiki_tei-models` the same way, with a container run once. Changes those volumes only. It needs the secret files and `providers.toml`. | Once, before `make up`; again after changing a default in `providers.toml`. |
| `make embedding-on-processor MODEL=<name>` | Gives the embedding model it is named, in the volume `wiki_ollama-models`, the runtime's parameter that keeps it on the processor. The wiki must be running. Changes that volume only; fetching the model again undoes it. | With `GPU=runtime`, after `make models`. See [A GPU](#a-gpu). |
| `make setup` | Starts the database if it is not running, makes the wiki's database accounts as the superuser and hands the database to `wiki_owner`, then runs the migrations as the owner. Both are containers run once and removed. | Once, before `make admin`; again after changing an account's password file. |
| `make admin` | Creates the first system administrator and their starter hub, asked in the terminal. Refuses, changing nothing, once any user exists. It works as the API's database account, not the owner's. | Once, after `make setup`. |
| `make up` | First checks whether Docker's data lies on an encrypted device (see [Encrypting the disk](#encrypting-the-disk)); warns when it does not and never refuses. Then starts the eight containers, or recreates those whose configuration changed, and waits for them. It builds an image only when there is none. It never changes the database's structure. | To start the wiki; after changing `production.env` or `providers.toml` (for `providers.toml` also restart: `docker compose --env-file production.env -f compose.production.yaml restart api worker`). |
| `make down` | Stops and removes the containers and networks, the mail catcher and its network too. Keeps every volume: the data stays. | To stop the wiki. |
| `make logs` | Follows the logs of the eight containers until stopped with Ctrl+C. Changes nothing. | To see why something fails. |
| `make upgrade` | Rebuilds the two images, migrates, restarts, in that order, so that new code never meets an old database. When the migration fails nothing is restarted and the old version keeps running. | After fetching a new version of the repository. See [An upgrade](#an-upgrade). |
| `make backup` | Writes one encrypted backup of the database and the attachments into `./backups`, as a container run once and removed. Asks nothing. Refuses, writing nothing, without `secrets/backup_recipient`. Changes nothing in the wiki. | Daily, scheduled. See [Backups](#backups). |
| `make restore BACKUP=<file> KEY=<private key file>` | Stops `api` and `worker`, brings the database and the attachments back to those of the backup, together, and starts the wiki again. Fails naming the data keys the backup needs that `secrets/data_keys` does not hold. | After losing the server or the data. See [Restoring a backup](#restoring-a-backup). |
| `make data-key` | Appends to `secrets/data_keys` a data key with the next number and a fresh random value. Changes no line there and prints no key. | To rotate the data keys. See [Rotating the data keys](#rotating-the-data-keys). |
| `make demo` | `make up` with a mail catcher beside the wiki; the wiki's mail goes to it. | For showing the wiki, never for an installation. See [The demonstration](#the-demonstration). |
| `make test-build` | `make demo` whose API and worker are the test build, built anew, which takes the settings for tests only. | For the evaluation of the thesis, never for an installation. See [The test build](#the-test-build). |
| `make scan` | Builds the wiki's images, then scans `uv.lock`, `frontend/package-lock.json` and every image an installation runs for known vulnerabilities (Trivy, in a container). Fails on a high or critical finding that has a fix, unless `.trivyignore.yaml` writes it down as one in a third-party image that has no fixed release yet, with a date it expires on. Starts nothing. | Before every release; after a failure, upgrade the library or image it names, or renew or add an entry with its reason. |
| `make trust` | Writes the reverse proxy's root certificate to `wiki-root.crt`. The wiki must be running. **For demonstration only, not for production.** | For showing the wiki on one's own machine. See [The demonstration](#the-demonstration). |

`GPU=1` after `make up` or `make demo` gives the runtime the machine's NVIDIA GPUs, and `GPU=runtime` gives them to the runtime alone: see [A GPU](#a-gpu).

### The settings

Ordinary settings are in `production.env`, which `make` copies from `production.env.example` when it is missing. No secret belongs in it: the file is given whole to the containers of the Python image as environment variables.

| Setting | What it is | Default |
| --- | --- | --- |
| `WIKI_DOMAIN` | The wiki's one address, without `https://`. The certificate, the API's allowed origins and the links in emails follow it. | `localhost` |
| `WIKI_PROVIDERS_FILE` | The registry of providers on the server, mounted read-only into the API and the worker. | `./providers.toml` |
| any other ordinary `WIKI_*` setting of `.env.example` | Not a limit or a wait: those are set on the pages under Settings. Not `WIKI_AI_CHUNK_TOKENIZER`: the image holds only the tokenizer fetched when it was built and fetches nothing while the wiki runs, so another named here cannot be loaded. | as in `.env.example` |
| `PROXY_SUBNET` | The addresses of the network between the reverse proxy and the API, the only ones the API believes about where a request came from. Change it only where the server or its network already uses these addresses; then `make down` and `make up`. | `192.168.255.248/29` |

The Compose file sets these itself, whatever `production.env` says: `WIKI_ENVIRONMENT` (`production`), `WIKI_PUBLIC_URL` and `WIKI_CORS_ORIGINS` (`https://` and `WIKI_DOMAIN`), and where each secret file is.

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
| `provider_keys/` | A folder for the access keys of cloud providers, empty at first. A key file put here is named in `providers.toml` as `/run/secrets/provider_keys/<file>`. | `api`, `worker`, `make admin`, `make models` |
| `backup_recipient` | The public key backups are encrypted to. Not written by `make secrets`: the operator puts it here; see [Backups](#backups). | `make backup` only |

`web`, `proxy` and `ollama` are given none. No container that keeps running holds the owner's or the superuser's address.

To give a database account of the wiki a new password: delete its address file, `make secrets` (writes that file only), `make setup` (gives the account the new password), then restart the part that uses it, for instance `docker compose --env-file production.env -f compose.production.yaml restart api`. Never replace or delete `data_keys`, nor a key in it but as [Rotating the data keys](#rotating-the-data-keys) says: whatever was encrypted with a key that is gone cannot be read again, so every attachment kept under it no longer opens and every authenticator kept under it becomes unusable (see [A lost authenticator](#a-lost-authenticator)). Keep a copy of the file away from the server and away from the backups of the data. Do not delete `postgres_password` or `database_url_superuser` on an installation that has data: the database keeps the password it was first started with.

### The certificate

HTTPS ends at the reverse proxy, TLS 1.2 or higher. Port 80 only redirects to HTTPS, and every answer tells the browser to use only HTTPS for the address for a year (`Strict-Transport-Security: max-age=31536000`, without `includeSubDomains` and `preload`). Where the certificate comes from is one line of the `Caddyfile`, `tls internal`. After changing it, restart the reverse proxy:

```bash
docker compose --env-file production.env -f compose.production.yaml restart proxy
```

**1. The reverse proxy's internal authority (the default).** Nothing to do, and no outside service is needed, so an installation with no internet access is complete. The certificate is trusted by nobody until the authority's root certificate is handed to the browsers: until then each browser warns. Handing it out is the act of the organisation's administrator, by the organisation's own means. The root is in the volume `wiki_caddy-data`, at `/data/caddy/pki/authorities/local/root.crt` in the container `proxy`; whoever holds that volume holds the authority's key and can pass for any site to a browser that trusts the root. Removing the volume makes a new authority.

**2. A publicly trusted certificate (ACME).**

1. Give the server a public name and point its DNS record at the server; ports 80 and 443 must reach it from the internet.
2. Set `WIKI_DOMAIN` to that name in `production.env`.
3. Remove the line `tls internal` from the `Caddyfile`.
4. `make up`, and restart the reverse proxy as above if it was already running under that name. It asks a public authority (Let's Encrypt) for a certificate and renews it on its own.

**3. A certificate supplied as files.**

1. Put the certificate with its chain and its key into the folder `certificates` of the installation, as `wiki.crt` and `wiki.key` (PEM). The folder is in the repository, empty, and mounted read-only into the reverse proxy; git ignores what is put into it.
2. Set `WIKI_DOMAIN` in `production.env` to the name the certificate is for.
3. Replace the line `tls internal` in the `Caddyfile` with `tls /certificates/wiki.crt /certificates/wiki.key`.
4. `make up`, and restart the reverse proxy as above; restart it again after replacing the files.

### An upgrade

Fetch the new version of the repository, then:

```bash
make upgrade
```

It rebuilds the images, runs the migrations and restarts the containers whose image changed, in that order. make stops at the first step that fails: a failed migration leaves the containers that were running as they were, on the old version. Starting the wiki never migrates, so `make up` alone is not an upgrade.

An upgrade rebuilds nothing of the search index: every current version keeps the passages it was indexed with. So a page indexed before the wiki kept the text that stands before a page's first heading (an opening paragraph, list or table) gains that text only when a version of it is next made current, or when a system administrator rebuilds the search index (`POST /admin/reindex`; the indexing overview in the admin area shows how far the rebuild has come). The two differ for the content scan. A version made current is scanned, its opening text with the rest, unless it was held before the upgrade and is approved after it: an approved version is not scanned again. A rebuild scans nothing: the text a page gains by a rebuild has passed no content scan, and as the scan reads only the passages that are new since the current version, a later version is scanned for that text only where a passage that holds it has changed, the passage after it included, which begins with its end.

An upgrade keeps answer memory too: the first question of a chat session that ended answered is remembered, and the same first question asked again in its hub is answered by replaying it while the passages found for it, the sentences given from them in the order of their quote numbers, the neighbours to each side, the models and the prompt are the same, for as long as its question record is kept. So an answer remembered before the wiki read a quote number written right after a sentence's full stop (`… days.[1]`) is replayed as it was shown then, without the sentences that were dropped for it, until a page or attachment it was found in changes, other sentences are given (as after a change of the sentences given, the neighbours, the prompt's limit or the passage overlap) or its question record's time passes; the operator ends it at once by emptying the table `answer_memory` as the database's owner (`DELETE FROM answer_memory`), which removes no question record.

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

`make models` fetches only the on-premises defaults of `providers.toml` that belong to the project's own runtime: the provider of kind `ollama` whose address is `http://ollama:11434`. A default of any other on-premises provider (another server, or an Ollama elsewhere) is not fetched: the command names the model and its provider and goes on, and making the model available there is that server's matter. Another model of the runtime registered there is fetched by name:

```bash
docker compose --env-file production.env -f compose.production.yaml run --rm models <name>
```

The running runtime fetches nothing: it has no way out. On a server with no internet access, fill the volume `wiki_ollama-models` on another machine and copy it.

### The demonstration

```bash
make demo
```

starts the wiki as `make up` does, with `compose.demo.yaml` laid over the production file: one container more, a mail catcher (Mailpit). Nothing else differs from production. For the wiki's mail to reach it, a system administrator sets on the **Mail** page the host `mailpit`, the port `1025`, the TLS mode `none` and no user name. Invitations and reset links are then read at http://127.0.0.1:8025, on the machine itself only; the port the mail catcher takes mail on is published nowhere. `make down` stops it too. Not for an installation: the mail catcher keeps every message for whoever opens its screen.

The mail catcher is on `internal` and on a network of its own, `demo`, which has a way out and holds no other container: Docker publishes no port of a container that is on internal networks only. `make down` removes it with the rest.

To show the wiki in a browser without a warning:

```bash
make trust
```

writes the reverse proxy's root certificate to `wiki-root.crt`; adding it to the browser's trusted authorities is done by hand (on Windows `certmgr.msc`, "Trusted Root Certification Authorities", for Chrome and Edge; Firefox keeps its own list). **This is for demonstration only, not for production**, and the command ends by saying so in red capitals: whoever holds the authority's key can pass for any site to a browser that trusts it. Remove the root from the browser afterwards.

On `https://localhost` browsers do not apply the "HTTPS only" instruction: the header is in every answer, but its effect can only be seen under a real name.

A demonstration that answers with cloud models needs, before `make demo`: each provider's access key as a file in `secrets/provider_keys`, the provider registered in `providers.toml` with that key file, and hubs created under "any configured provider" with the cloud models chosen. Fetching the local models is then optional. The runtime still starts, since the registry demands on-premises defaults; a "local only" hub does not answer without its models.

### Where an installation keeps its data

Six volumes, all kept by `make down`:

- `wiki_postgres-data`: pages, versions, users, the search index.
- `wiki_attachments`: attachment bytes, written by the API and read-only for the worker.
- `wiki_ollama-models`: the local models.
- `wiki_tei-models`: the reranking model and the checking model.
- `wiki_caddy-data`: the reverse proxy's authority and certificates; `wiki_caddy-config`: what it keeps for itself.

The names start with the project's name, so on one machine nothing is shared with the development project.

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

6. **Secrets.** `C exec api ls /run/secrets`, the same for `worker`, list what [The secrets](#the-secrets) says; `web`, `proxy` and `ollama` have no such folder; `docker inspect --format '{{json .Config.Env}}' $(C ps -q)` holds no password.
7. **The wiki itself.** Sign in at the address; save a page; upload a PDF and wait until both are indexed; ask a question the PDF answers: the answer arrives word by word and names the attachment as its source. The first answer after a start also waits for the model to load, a minute or more on the processor. `C exec ollama ollama list` shows the two default models, and under an answer of a "local only" hub the model label says on premises.
8. **The demonstration.** After `make demo`, invite an address: the message is at http://127.0.0.1:8025, and port 8025 does not answer on the machine's other addresses.

## Tests

```bash
uv run pytest
```

```bash
npm test --prefix frontend
```

The backend tests need the Compose database running and the tokenizer and the converter's models fetched (step 4 of [Development setup](#development-setup)); they need no model in Ollama. They work in a database of their own, `course_work_test`, and never touch the development data. A test that opens a connection other than to the database and the local addresses fails, naming the address (`tests/connection_guard.py`).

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

Firefox is Playwright's Linux build in Microsoft's Playwright image (`mcr.microsoft.com/playwright`, tagged with the version of `@playwright/test` in `package.json`) on Docker on the same computer: the tests start the container `wiki-e2e-firefox` with Playwright's browser server, reach the wiki from it through their own network, so at the same address, and remove it at the end; the report says so. Playwright's Windows build of Firefox did not open the demonstration. `WIKI_E2E_FIREFOX=local` runs Playwright's own Firefox where the tests run instead (`npx playwright install firefox` first).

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
| TLS mode | `none`, `starttls` (usually port 587) or `tls` (usually port 465). | `none` |
| User name, password | Leave out for a server that takes mail without signing in. The password is stored encrypted with the data keys, shown afterwards only as set or not set, can be cleared, and is re-encrypted by the re-encrypt command. | not set |
| Timeout | How many seconds, 1 to 300, the wiki waits for the mail server before the request fails. | `10` |
| Sender address | The address the wiki's emails come from. | `Wiki <wiki@localhost>` |

**Send test mail** on the same page sends a mail to the system administrator's own address with the settings in force, and shows whether the server took it or the error it gave; it is a security event too. `WIKI_SMTP_HOST`, `WIKI_SMTP_PORT`, `WIKI_SMTP_TLS`, `WIKI_SMTP_USERNAME`, `WIKI_SMTP_PASSWORD`, `WIKI_SMTP_PASSWORD_FILE`, `WIKI_SMTP_TIMEOUT_SECONDS` and `WIKI_MAIL_FROM` are no longer read: one still set in the environment is ignored, and named in a warning at start-up. The file `secrets/smtp_password` is not read either and may be deleted.

`WIKI_PUBLIC_URL`, where people reach the wiki in a browser (the frontend), stays a setting of the installation: links in emails are built on it. It is `http://localhost:3000` until set, and in an installation `https://` and `WIKI_DOMAIN`: see [Deployment](#deployment).
