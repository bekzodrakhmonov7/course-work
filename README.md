# Course Work Wiki

FastAPI backend foundation for a Confluence-like knowledge management system with project spaces, RBAC, page versioning, and persistent audit logs.

## Setup

1. Create a `.env` file from `.env.example` and set `WIKI_DATABASE_URL` to the Supabase Postgres connection string.
2. Set `WIKI_JWT_SECRET_KEY` to a long random value before sharing or deploying the app.
3. Install dependencies with `uv sync`.

## Database

Run migrations against the configured Postgres database:

```bash
alembic upgrade head
```

Supabase connection strings should include `?sslmode=require`; this encrypts the connection without requiring a local CA file. If you use `sslmode=verify-ca` or `sslmode=verify-full`, set `WIKI_DATABASE_CA_CERT_PATH` to the downloaded Supabase certificate path.

## Run

```bash
fastapi dev course_work/main.py
```

The legacy entrypoint also starts the API server:

```bash
python main.py
```

## Tests

```bash
uv run pytest
```

## Auth Bootstrap

The first registered user becomes a global administrator. Public registration is disabled after bootstrap unless `WIKI_ALLOW_PUBLIC_REGISTRATION=true`. Global administrators can create users, create projects, list users, and read global audit logs. Project administrators can assign users to projects and read project audit logs.
