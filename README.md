# Course Work Wiki

A Confluence-like knowledge base: people organise pages into hubs, keep every edit as a version, attach files, and ask a chat assistant questions grounded in hub content.

A FastAPI backend, a Next.js frontend, and PostgreSQL 18 with pgvector. Everything runs on one machine: the database comes from Docker Compose, and attachments are files on disk. The project's vocabulary is in [GLOSSARY.md](GLOSSARY.md), and the reasons behind its less obvious decisions are in [docs/adr](docs/adr).

## Setup

You need Docker, [uv](https://docs.astral.sh/uv/) and Node.js.

1. Start the database and the mail catcher:

   ```bash
   docker compose up -d --wait
   ```

   This is PostgreSQL 18, on the pinned image `pgvector/pgvector:0.8.7-pg18`. If you have a volume left from PostgreSQL 17, run `docker compose down -v` first: version 18 cannot read it and keeps its data in a different directory. That deletes the old database.

2. Create `.env` from `.env.example` and set `WIKI_JWT_SECRET_KEY` to a long random value. It has no default, and the backend does not start without it.

3. Install the dependencies and create the tables:

   ```bash
   uv sync
   uv run alembic upgrade head
   npm install --prefix frontend
   ```

4. Create the first system administrator:

   ```bash
   uv run python -m course_work.first_system_administrator
   ```

   The command asks in the terminal for an email address, a name and a password, typed twice without echo. See [The first user](#the-first-user).

Nothing else needs configuring for development. The default `WIKI_DATABASE_URL` is the Compose database, and attachments go to `var/attachments`. Email goes to Mailpit, the mail catcher Compose starts: it delivers nothing, and shows every email the wiki sent at http://127.0.0.1:8025. See [Email](#email) for sending real email.

The chat assistant and search need an AI provider, set through the `WIKI_AI_*` variables in `.env.example`. Without one, pages and attachments work, search finds nothing, and the assistant does not answer.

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

The second command is the indexing worker, the backend's second process. Saving a page or uploading a searchable attachment writes its indexing work in the database, and the worker does it: it extracts the text, passes the passages that are new since the current version through the content scan (a fixed list of patterns, and a chat model asked about each passage: `WIKI_AI_SCAN_MODEL` of the answering provider, or else the model that answers), has the embedding model embed it, and puts the passages in the search index. Pages are saved and files uploaded while it is stopped, and become searchable once it runs again; nothing waiting is lost. Until the worker has finished with a saved version, questions are answered from the version before it, and viewers are served an attachment's version before it; when two saves or uploads wait, only the newer one is indexed. Images and the other types that give no passages need no worker. While the AI provider or the scan's model is unreachable, it tries again after a minute, then less and less often, at least once an hour, for as long as it takes. In production run it beside the API, with the same `.env`; more than one may run at once.

## Where the data is

- **Pages, versions, users, the search index:** the Compose volume `postgres-data`. `docker compose down` keeps it; `docker compose down -v` deletes it.
- **Attachment bytes:** `var/attachments`, or wherever `WIKI_ATTACHMENTS_DIR` points.

A backup is a database dump plus that directory.

If port 5432 is taken, set `WIKI_POSTGRES_PORT` for Compose and put the same port in `WIKI_DATABASE_URL`. Use `127.0.0.1` rather than `localhost` in that URL: the port is published on IPv4 only, and on Windows each new connection to `localhost` first spends two seconds trying IPv6.

## Tests

```bash
uv run pytest
```

```bash
npm test --prefix frontend
```

The backend tests need the Compose database running. They work in a database of their own, `course_work_test`, and never touch the development data.

### Measuring word search

How often the right passage reaches the assistant, with and without word search, is measured by hand, not by the tests:

```bash
uv run python -m measurement.word_search
```

It needs the Compose database and the embedding model from `.env`, and stops with a sentence saying so when none is configured. It loads the invented documents of `measurement/word_search/corpus` into a scratch database `word_search_measurement`, made on the Postgres of `WIKI_DATABASE_URL` and dropped at the end, and asks the questions of `measurement/word_search/questions.toml` in three variants: meaning only with 5 passages, meaning only with 8, both searches joined with 8. It prints the share of questions whose expected passage was returned, overall and per kind of question, and the questions each variant missed. The working database is not touched.

### Choosing the closeness limit

The closeness limit of an embedding model is chosen by hand, not by the tests, with the embedding model from `.env`:

```bash
uv run python -m measurement.not_found.closeness_limit
```

It needs what the measurement of word search needs, and loads the same corpus into a scratch database `closeness_limit_measurement`, dropped at the end. It asks 70 questions, each searched as the first question of a chat session is: the 30 of the word search measurement, which have an answer, and the 40 of `measurement/not_found/questions.toml`, 20 whose subject the corpus does not hold (unrelated) and 20 whose subject it holds without the answer (unanswered). For every question it prints the smallest distance by meaning and whether word search found anything; then the strictest limit, with four decimals, that ends none of the questions with an answer, and the share of each kind that limit ends. It calls no answering model, so the same corpus and model print the same numbers.

Enter the printed limit as `WIKI_AI_EMBEDDING_CLOSENESS_LIMIT` in `.env`, beside `WIKI_AI_EMBEDDING_MODEL`, and measure again whenever the embedding model changes.

### Measuring "not found" the whole way

The second part runs by hand, not by the tests, and **calls the paid answering model** of `.env` (`WIKI_AI_LLM_*`) once for every question the closeness limit does not end, up to 70 calls. Give it the limit the first part printed; leave the limit out to measure the answering model alone:

```bash
uv run python -m measurement.not_found.whole_way 0.4237
```

It needs what the first part needs, and an answering model, and loads the same corpus into a scratch database `whole_way_measurement`, dropped at the end. It asks the same 70 questions, each as the first question of a chat session of its own, through the server's own steps: the closeness limit, then the answering model and its mark. It prints, for each kind, the share of questions that ended as they should (answered for a question with an answer, "not found" for the other two) and how many of its "not found" were ended by the limit and how many by the model; then the reason the model gave, by the kind the question was written as; then every question that ended wrongly, with its end.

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
