# The wiki's Python image: the API and the indexing worker, told apart by the command it is started with.
#
#   docker build -t wiki-backend .
#   API (the default):  uvicorn course_work.main:app --host 0.0.0.0 --port 8000
#   worker:             python -m course_work.worker
#   database accounts:  python -m course_work.database_accounts
#   migrations:         alembic upgrade head
#   backup, restore:    the scripts of the services backup and restore (compose.production.yaml)
#
# It holds the tokenizer and the document converter's layout and table models, fetched while it is built and read
# offline, so indexing needs nothing from outside while the wiki runs. It holds no secret, no environment file and
# no providers.toml: all three are given when a container is started.
#
# It runs as the user 10001 and writes to two places only: the attachments (WIKI_ATTACHMENTS_DIR, a volume) and
# /tmp. With a read-only file system, give it temporary space at /tmp.

FROM python:3.13.18-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3 AS base


# The libraries, exactly as uv.lock names them, without the development ones.
FROM base AS libraries
COPY --from=ghcr.io/astral-sh/uv:0.13.17@sha256:8378047194bd6f361220fb1a9af9cebb3f348ae967f2c7d5997d47fc3dd64fe9 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project


# The tokenizer that cuts text into passages and the converter's layout and table models (README, "Setup").
FROM libraries AS models
ARG WIKI_AI_CHUNK_TOKENIZER=sentence-transformers/all-MiniLM-L6-v2
RUN HF_HOME=/opt/models/huggingface /app/.venv/bin/hf download "$WIKI_AI_CHUNK_TOKENIZER" \
        config.json special_tokens_map.json tokenizer.json tokenizer_config.json vocab.txt \
    && HF_HOME=/tmp/huggingface /app/.venv/bin/docling-tools models download layout tableformer -o /opt/models/docling


FROM base AS runtime
# What the document converter's image library (OpenCV) loads from the system to read a PDF, and the fixes Debian has
# published since the base image was built (SR-16, `make scan`). The base image's pip goes: the libraries are in
# /app/.venv, and nothing installs anything while the wiki runs.
RUN apt-get update \
    && apt-get upgrade --yes \
    && apt-get install --yes --no-install-recommends libgl1 libglib2.0-0 \
    && python -m pip uninstall --yes --root-user-action=ignore pip \
    && rm -rf /var/lib/apt/lists/*
# What `make backup` and `make restore` run (the services backup and restore): age, which encrypts a backup to the
# operator's public key, and the client of PostgreSQL 18, from PostgreSQL's own repository, whose pg_dump matches the
# server. The tool that fetched the repository's key goes again.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates curl \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install --yes --no-install-recommends age postgresql-client-18 \
    && apt-get purge --yes --auto-remove curl \
    && rm -rf /var/lib/apt/lists/*
RUN groupadd --gid 10001 wiki \
    && useradd --uid 10001 --gid wiki --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin wiki \
    && install -d -o wiki -g wiki /var/lib/wiki/attachments
WORKDIR /app
COPY --from=libraries /app/.venv /app/.venv
COPY --from=models /opt/models /opt/models
COPY alembic.ini ./
COPY migrations ./migrations
COPY course_work ./course_work

# The libraries are told they are offline; a model that is not in the image is an error, never a download.
ARG WIKI_AI_CHUNK_TOKENIZER=sentence-transformers/all-MiniLM-L6-v2
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp \
    HF_HOME=/opt/models/huggingface \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    DOCLING_ARTIFACTS_PATH=/opt/models/docling \
    WIKI_AI_CHUNK_TOKENIZER=$WIKI_AI_CHUNK_TOKENIZER \
    WIKI_ENVIRONMENT=production \
    WIKI_ATTACHMENTS_DIR=/var/lib/wiki/attachments

USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "course_work.main:app", "--host", "0.0.0.0", "--port", "8000"]


# The test build (compose.test.yaml, `make test-build`): the same image with the marker file without which the four
# settings for tests only make the wiki refuse to start (course_work/settings_for_tests.py). Never installed.
FROM runtime AS test-build
USER root
RUN touch /app/course_work/TEST_BUILD
USER 10001:10001


# The image of an installation, without the marker: the last stage, the one built when no stage is named.
FROM runtime AS installed
