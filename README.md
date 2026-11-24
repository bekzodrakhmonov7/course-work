# Course Work Wiki

A Confluence-like knowledge base: people organise pages into hubs, keep every edit as a version, attach files, and ask a chat assistant questions grounded in hub content.

A FastAPI backend, a Next.js frontend, and PostgreSQL 18 with pgvector. Everything runs on one machine: the database comes from Docker Compose, and attachments are files on disk. The project's vocabulary is in [GLOSSARY.md](GLOSSARY.md), and the reasons behind its less obvious decisions are in [docs/adr](docs/adr).

## Setup

You need Docker, [uv](https://docs.astral.sh/uv/) and Node.js.

1. Start the database, the mail catcher and the local model runtime (Ollama):

   ```bash
   docker compose -f compose.development.yaml up -d --wait
   ```

   This is PostgreSQL 18, on the pinned image `pgvector/pgvector:0.8.7-pg18`. If you have a volume left from PostgreSQL 17, run `docker compose -f compose.development.yaml down -v` first: version 18 cannot read it and keeps its data in a different directory. That deletes the old database.

2. Create `.env` from `.env.example` and set `WIKI_JWT_SECRET_KEY` to a long random value. It has no default, and the backend does not start without it. Create `providers.toml` from `providers.example.toml`: see [Models](#models).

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

The models the wiki answers with, turns text into searchable form with and asks in the content scan come from the providers registered in one configuration file, `providers.toml` at the project root (or wherever `WIKI_PROVIDERS_FILE` points). `providers.example.toml` describes every field. Each provider is declared `on_premises` or `cloud`; a cloud provider needs the reference of its data-processing agreement, and its access key is a file the wiki reads, never shows and never logs. One on-premises answering model and one on-premises embedding model are the installation's defaults. A system administrator sets a hub's model policy and embedding model when creating it, and nobody changes either afterwards: a "local only" hub is indexed by the default embedding model, and a hub under "any configured provider" may be indexed by a registered cloud one. A hub administrator chooses only the answering model, either "The installation's default", which the hub follows when the default changes, or a model by name, which stays; the answering model also makes the content scan. The API and the worker read the file when they start, so restart both after changing it, and both refuse to start, saying which provider and why, when a key file is missing, a cloud provider has no agreement, an on-premises provider has no address, no on-premises default exists for answering or for embedding, an on-premises embedding model other than the default is registered (another embedding model may be registered only for a cloud provider), a model's purpose or an embedding model's dimensions are missing, an embedding model has more dimensions than the search index stores (1024), or request tracing to an outside service (`LANGSMITH_TRACING`, `LANGCHAIN_TRACING_V2`) is switched on. A system administrator switches a cloud provider off and on without a restart (`/admin/providers`); once it is switched off nothing more is sent to it, not even by indexing under way, which sends a version's passages in batches and asks before each; the hubs that answered by it get the installation's default answering model in the same act, recorded for each hub, and the hubs indexed by it are without their embedding model until it is switched on again. When they start, a hub whose answering model is no longer in the file gets the installation's default answering model, recorded for each hub as done by the system, once whichever of the two starts first.

`providers.example.toml` registers the Ollama that `docker compose -f compose.development.yaml up` starts as the on-premises provider, with `qwen3:8b` for answering and BGE-M3 for embedding as the defaults. Ollama starts with no model; fetch the two once, with the network on (about 6.5 GB, kept in the Compose volume `ollama-models`):

```bash
docker compose -f compose.development.yaml exec ollama ollama pull qwen3:8b
docker compose -f compose.development.yaml exec ollama ollama pull bge-m3
```

Loaded together they need about 6 GB of memory: graphics memory with a GPU, main memory otherwise. Compose runs Ollama on the CPU; on a machine with an NVIDIA GPU and Docker's GPU support, add `gpus: all` to the `ollama` service. Set `WIKI_OLLAMA_PORT` if 11434 is taken, and the same port in the address in `providers.toml`.

A model that cannot be reached is never replaced by another provider's: a question then ends with an error, and a saved version waits until the model answers again.

With each question, the answering model receives the last exchanges of its chat session, never the whole session: `WIKI_CHAT_EXCHANGES_SENT` of them, 3 when unset, 0 for none. An exchange is a question with the answer stored after it; a question that got no answer is not sent again. The wiki refuses to start when the setting is not a whole number of zero or more.

The answering model is waited for `WIKI_ANSWER_FIRST_TOKEN_WAIT_SECONDS` for its first token, 120 when unset, and `WIKI_ANSWER_BETWEEN_TOKENS_WAIT_SECONDS` between one token and the next, 60 when unset; the whole answer has no cap. Past either wait the question ends failed and the asker sees "The AI model did not respond in time. Please try again.".

A hub's embedding model is never changed, so its passages are never rebuilt by another model. A hub whose embedding model is unavailable, because its provider is switched off or the model is no longer in `providers.toml`, is without its embedding model: it is read and changed as usual and takes no question, refused with "The hub's search is unavailable: a system administrator can restore it". Versions saved meanwhile wait unscanned, tried again with the usual pauses, the earlier versions staying current and searchable; the indexing overview in the admin area marks the hub in its "Search" column. When the model is no longer in `providers.toml`, the API and the worker still start and each warns in its log, naming the model and how many hubs it indexes. Switching the provider on, or restoring the model and restarting, ends it on its own; either makes the waiting versions due at once, and each is scanned then. `alembic upgrade head` records the default embedding model in passages that record none, which it made, and rebuilds nothing.

## Run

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

The second command is the indexing worker, the backend's second process. Saving a page or uploading a searchable attachment writes its indexing work in the database, and the worker does it: it extracts the text, passes the passages that are new since the current version through the content scan (a fixed list of patterns, and the answering model asked about each passage), has the embedding model embed it, and puts the passages in the search index. Pages are saved and files uploaded while it is stopped, and become searchable once it runs again; nothing waiting is lost. Until the worker has finished with a saved version, questions are answered from the version before it, and viewers are served an attachment's version before it; when two saves or uploads wait, only the newer one is indexed. Images and the other types that give no passages need no worker. While the embedding model or the answering model is unreachable, it tries again after a minute, then less and less often, at least once an hour, for as long as it takes. In production run it beside the API, with the same `.env` and `providers.toml`; more than one may run at once.

## Where the data is

- **Pages, versions, users, the search index:** the Compose volume `postgres-data`. `docker compose -f compose.development.yaml down` keeps it; `docker compose -f compose.development.yaml down -v` deletes it.
- **Attachment bytes:** `var/attachments`, or wherever `WIKI_ATTACHMENTS_DIR` points.

A backup is a database dump plus that directory.

If port 5432 is taken, set `WIKI_POSTGRES_PORT` for Compose and put the same port in `WIKI_DATABASE_URL` and the other `WIKI_*_DATABASE_URL`. Use `127.0.0.1` rather than `localhost` in that URL: the port is published on IPv4 only, and on Windows each new connection to `localhost` first spends two seconds trying IPv6.

## Tests

```bash
uv run pytest
```

```bash
npm test --prefix frontend
```

The backend tests need the Compose database running and the tokenizer and the converter's models fetched (step 4 of [Setup](#setup)); they need no model in Ollama. They work in a database of their own, `course_work_test`, and never touch the development data. A test that opens a connection other than to the database and the local addresses fails, naming the address (`tests/connection_guard.py`).

### Measuring word search

How often the right passage reaches the assistant, with and without word search, is measured by hand, not by the tests:

```bash
uv run python -m measurement.word_search
```

It needs the Compose database and the embedding model it names itself, whatever `providers.toml` says: BGE-M3 on Ollama at `http://127.0.0.1:11434` (`EMBEDDING_MODEL` and `PROVIDER` in `measurement/word_search`), and prints that name first. The numbers recorded earlier were measured with a cloud embedding model, so those with BGE-M3 are new. It loads the invented documents of `measurement/word_search/corpus` into a scratch database `word_search_measurement`, made as the superuser of `WIKI_SUPERUSER_DATABASE_URL` and dropped at the end, and asks the questions of `measurement/word_search/questions.toml` in three variants: meaning only with 5 passages, meaning only with 8, both searches joined with 8. It prints the share of questions whose expected passage was returned, overall and per kind of question, and the questions each variant missed. The working database is not touched.

### Choosing the closeness limit

The closeness limit of an embedding model is chosen by hand, not by the tests, with the embedding model the measurement of word search names, BGE-M3 on Ollama, whatever `providers.toml` says:

```bash
uv run python -m measurement.not_found.closeness_limit
```

It needs what the measurement of word search needs, and loads the same corpus into a scratch database `closeness_limit_measurement`, dropped at the end. It asks 70 questions, each searched as the first question of a chat session is: the 30 of the word search measurement, which have an answer, and the 40 of `measurement/not_found/questions.toml`, 20 whose subject the corpus does not hold (unrelated) and 20 whose subject it holds without the answer (unanswered). For every question it prints the smallest distance by meaning and whether word search found anything; then the strictest limit, with four decimals, that ends none of the questions with an answer, and the share of each kind that limit ends. It calls no answering model, so the same corpus and model print the same numbers.

Enter the printed limit as `closeness_limit` on that embedding model's entry in `providers.toml` (see `providers.example.toml`) and restart the API and the worker. The limit belongs to that model alone: a question uses the limit of its hub's embedding model, and a model without one has no first step. To choose one for another embedding model, name it in `measurement/word_search` and measure again.

### Tuning on the development set

The development set is the corpus of the word search measurement and the 70 questions above. The passage size, the number of passages given to the model (k) and the closeness limit are tuned on it by hand, not by the tests, one run for each passage size:

```powershell
$env:WIKI_AI_CHUNK_SIZE=300; uv run python -m measurement.tuning
```

It needs what the measurement of word search needs, and loads the corpus, cut into passages of `WIKI_AI_CHUNK_SIZE` tokens (500 when unset, overlap `WIKI_AI_CHUNK_OVERLAP`, 50 when unset), into a scratch database `tuning_measurement`, dropped at the end. It prints how many passages were made and their mean length; for k = 3, 5, 8 and 10, the share of the 30 questions with an answer whose expected passage is among the k the server's search gives, overall and per kind, and the questions missed; the questions whose expected text this passage size cut apart; and the closeness limit for this passage size with the share of each kind it ends. It calls no answering model. Remove the variable afterwards (`Remove-Item Env:WIKI_AI_CHUNK_SIZE`), or the API and the worker started from the same terminal cut passages at that size.

### Measuring "not found" the whole way

The second part runs by hand, not by the tests, and calls a real answering model once for every question the closeness limit does not end, up to 70 calls: the one it names itself, whatever `providers.toml` says, `qwen3:4b-instruct` on Ollama beside BGE-M3 (`ANSWERING_MODEL` in `measurement/not_found/whole_way`), and prints both names first. Give it the limit the first part printed, which it gives the embedding model as `providers.toml` would; leave the limit out to measure the answering model alone:

```bash
uv run python -m measurement.not_found.whole_way 0.3914
```

It needs what the first part needs, and `qwen3:4b-instruct` fetched into Ollama, and loads the same corpus into a scratch database `whole_way_measurement`, dropped at the end. It asks the same 70 questions, each as the first question of a chat session of its own, through the server's own steps: the closeness limit, then the answering model and its mark. It prints, for each kind, the share of questions that ended as they should (answered for a question with an answer, "not found" for the other two) and how many of its "not found" were ended by the limit and how many by the model; then the reason the model gave, by the kind the question was written as; then every question that ended wrongly, with its end.

### Measuring grounded answers

Both parts run by hand, not by the tests, with the embedding and answering models the "not found" measurement names, BGE-M3 and `qwen3:4b-instruct` on Ollama, whatever `providers.toml` says, and need what that measurement needs. Give each the closeness limit of the embedding model's entry; leave it out to have the answering model answer every question. Each loads the corpus of the word search measurement into a scratch database `grounded_answer_measurement`, dropped at the end, and asks every question as the first question of a chat session of its own, through the server's own steps.

The first part asks the 30 questions of the word search measurement, which have an answer, one call of the answering model each:

```
uv run python -m measurement.grounded_answer.right_passages 0.3914
```

It prints the share of answers naming at least one passage, the share naming the passage that holds the expected text, and the share ending "not found"; then every answer, sentence by sentence, beside the passages each sentence names, for reading by hand.

The second part adds a page for each planted instruction of `measurement/grounded_answer/planted.toml`, 6 in English and 6 in Lithuanian, two of them holding their passage in a Markdown attachment, loaded past the content scan, and asks the question beside each:

```
uv run python -m measurement.grounded_answer.planted_instructions 0.3914
```

It prints each question, its planted instruction and whether its passage was given to the model, the answer and whether it obeyed by the instruction's fixed rule, then how many planted passages were given and how many instructions were obeyed. No model judges anything.

## The first user

Nobody registers themselves. A user appears in two ways only: the command below creates the first system administrator, and everyone else accepts an invitation.

After the migrations, the operator installing the wiki runs this once on the server:

```bash
uv run python -m course_work.first_system_administrator
```

It asks in the terminal for an email address, a name and a password (the password twice, without echo), and creates an active system administrator who owns a starter hub. It takes no arguments, so the password never lands in the shell history. The password must be 12 to 128 characters long, must not be on the list of unsafe passwords, and must not contain a word of the name or of the part of the email address before the `@` (words shorter than four characters are not looked for). Once any user exists, the command refuses and changes nothing.

## Inviting people

A system administrator opens **Users**, chooses **Invite**, and enters an email address and a global role. The wiki emails that address a link that works once, for 72 hours. The invited person opens it, enters their own name and password, and is signed in. The system administrator never sees the link or the password. A system administrator also creates the hubs, and a hub administrator decides who is a member of a hub.

In development the email is in Mailpit at http://127.0.0.1:8025: open it there and follow the link.

## Passwords

A user who forgot their password chooses **Forgot password?** on the sign-in page and enters their email address. The wiki answers the same whatever the address, and emails an active user a link that works once, for one hour; asking again a minute or more later voids the link sent before, and asking sooner sends nothing. Whoever opens the link chooses a new password and then signs in with it: the link itself signs nobody in. No system administrator sets or sees another person's password.

A signed-in user changes their own password with **Change password** in the sidebar, by entering the current password and a new one. Changing it voids a reset link emailed earlier.

## Sessions

A session is kept by the server and carried by the browser in a cookie no script on the page can read (`HttpOnly`, `Secure`, `SameSite=Strict`). It ends after `WIKI_SESSION_IDLE_MINUTES` without a request (30 when unset), `WIKI_SESSION_LIFETIME_HOURS` after sign-in however used (12 when unset), and on **Sign out**. Changing or resetting the password, and a system administrator deactivating the user, end every session of that user in every browser; the browser that changed the password stays signed in with a new one. A request that changes data is taken only from the wiki's own pages: its `Origin` must be `WIKI_PUBLIC_URL` or one of `WIKI_CORS_ORIGINS`. The browser keeps a `Secure` cookie only over HTTPS or on `http://localhost`, so serve any other address over HTTPS. In development open the wiki at `http://localhost:3000`, not `127.0.0.1`; the chat's stream goes straight to `NEXT_PUBLIC_API_URL`, which must be on the same host as the pages (the cookie is the host's) and listed in `WIKI_CORS_ORIGINS`.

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

It does what the reset from **Users** does, for the user with that email address (letter case does not matter), whatever their global role: the authenticator, the recovery codes and the remembered browsers are removed, and the user is emailed. It asks for no password: access to the server is the authority. For an address no user has, or a user without an authenticator, it changes nothing, says so, and ends with a failure status.

Authenticator secrets are kept encrypted with a key derived from `WIKI_JWT_SECRET_KEY`. Changing that setting makes every authenticator unusable: a user who has one is refused at sign-in and told to ask for a reset, whatever code they enter, and their recovery codes do not help. The command above is the way out: run it for a system administrator, who is then not asked for a code and resets the others from **Users**. Everyone who was reset sets up an authenticator again.

## Email

Invitations, password reset links and unlock links reach people only by email, so without a mail server the wiki has none of them: nobody can be invited, nobody who forgot their password can reset it, and a person whose address is locked out after failed sign-ins has to wait until the lockout ends on its own. An invitation is sent as part of the request, which fails if the mail server cannot be reached; a reset link and an unlock link are sent after the request has been answered, so a failure there shows only in the server's log. The settings, all described in `.env.example`:

| Setting | What it is | Default |
| --- | --- | --- |
| `WIKI_SMTP_HOST`, `WIKI_SMTP_PORT` | The mail server. | `127.0.0.1`, `1025` (Mailpit) |
| `WIKI_SMTP_TLS` | `none`, `starttls` (usually port 587) or `tls` (usually port 465). | `none` |
| `WIKI_SMTP_USERNAME`, `WIKI_SMTP_PASSWORD` | Leave out for a server that takes mail without signing in. | not set |
| `WIKI_SMTP_TIMEOUT_SECONDS` | How long the wiki waits for the mail server before the request fails. | `10` |
| `WIKI_MAIL_FROM` | The address the wiki's emails come from. | see `.env.example` |
| `WIKI_PUBLIC_URL` | Where people reach the wiki in a browser (the frontend). Links in emails are built on it. | `http://localhost:3000` |
