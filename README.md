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

Nothing else needs configuring for development. The default `WIKI_DATABASE_URL` is the Compose database, and attachments go to `var/attachments`. Email goes to Mailpit, the mail catcher Compose starts: it delivers nothing, and shows every email the wiki sent at http://127.0.0.1:8025. To send real email, set the `WIKI_SMTP_*` settings, `WIKI_MAIL_FROM` and `WIKI_PUBLIC_URL` described in `.env.example`.

The chat assistant and search need an AI provider, set through the `WIKI_AI_*` variables in `.env.example`. Without one, pages and attachments work, search finds nothing, and the assistant does not answer.

## Run

```bash
uv run fastapi dev course_work/main.py
```

```bash
npm run dev --prefix frontend
```

The wiki is at http://localhost:3000; the frontend proxies `/api` to the backend on port 8000.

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

## The first user

The first person to register becomes a system administrator and gets a starter hub. After that registration is closed unless `WIKI_ALLOW_PUBLIC_REGISTRATION=true`; a system administrator creates the other users and the hubs, and a hub administrator decides who is a member of a hub.
