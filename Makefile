# The commands of an installation of the wiki (compose.production.yaml). For Linux.
#
# A first installation, in this order:
#
#   make secrets   write every secret file with a random value; none that exists is overwritten
#   make models    fetch the default answering and embedding models into the local runtime's volume
#   make setup     make the database accounts (as the superuser) and migrate (as the owner)
#   make admin     create the first system administrator, asked in the terminal
#   make up        start the wiki: https://localhost, or https://$WIKI_DOMAIN
#
# Then: `make down` stops it and keeps its volumes, `make logs` follows its logs.
#
#   make upgrade   a new version: rebuild the images, migrate, restart, in that order
#   make demo      the demonstration: the wiki and a mail catcher, its screen at http://127.0.0.1:8025
#   make trust     write the reverse proxy's root certificate to a file; for the demonstration only
#
# GPU=1 gives the local model runtime the machine's NVIDIA GPUs (compose.gpu.yaml): `make up GPU=1`,
# `make demo GPU=1`. Without it the runtime works on the processor.
#
# Ordinary settings are in production.env, made from production.env.example when missing; providers.toml (from
# providers.example.toml) registers the providers of models.

SHELL := /bin/sh
.DEFAULT_GOAL := help

ENV_FILE := production.env
SECRETS := secrets
# The name of the database and the host the database answers on inside the project.
DATABASE := wiki
DATABASE_HOST := postgres:5432

COMPOSE_FILES := -f compose.production.yaml
ifeq ($(GPU),1)
COMPOSE_FILES += -f compose.gpu.yaml
endif
# Where `make trust` writes the reverse proxy's root certificate.
ROOT_CERTIFICATE := wiki-root.crt
COMPOSE = docker compose --env-file $(ENV_FILE) $(COMPOSE_FILES)

.PHONY: help secrets models setup admin up down logs upgrade demo trust

help:
	@sed -n '3,18p' Makefile | sed 's/^# \{0,1\}//'

$(ENV_FILE):
	cp production.env.example $@

# The folder is the operator's alone (0700), so no other user of the server reaches a file in it. Each file is
# readable by all (0444): a container is handed the file itself, not the folder, and the wiki's containers do not
# run as the operator. Each database address holds its account's password; the superuser's is the password the
# database container is started with. The mail server's password is left empty: write it into the file by hand.
secrets:
	@set -eu; \
	random() { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; }; \
	secret() { \
		if [ -e "$(SECRETS)/$$1" ]; then echo "kept     $(SECRETS)/$$1"; return; fi; \
		printf '%s\n' "$$2" > "$(SECRETS)/$$1"; chmod "$${3:-444}" "$(SECRETS)/$$1"; echo "written  $(SECRETS)/$$1"; \
	}; \
	address() { echo "postgresql://$$1:$$2@$(DATABASE_HOST)/$(DATABASE)"; }; \
	mkdir -p "$(SECRETS)/provider_keys"; chmod 700 "$(SECRETS)"; chmod 755 "$(SECRETS)/provider_keys"; \
	secret wiki_secret "$$(random)"; \
	secret postgres_password "$$(random)"; \
	secret database_url_superuser "$$(address postgres "$$(cat "$(SECRETS)/postgres_password")")"; \
	for account in owner api worker expirer; do \
		secret "database_url_$$account" "$$(address "wiki_$$account" "$$(random)")"; \
	done; \
	if [ -e "$(SECRETS)/smtp_password" ]; then echo "kept     $(SECRETS)/smtp_password"; \
	else : > "$(SECRETS)/smtp_password"; chmod 644 "$(SECRETS)/smtp_password"; echo "written  $(SECRETS)/smtp_password (empty)"; fi

# The models are the two the configuration of providers marks as defaults, asked of the wiki itself, so no second
# list of them exists. A one-off container with a way out fetches them and is removed; the runtime that `make up`
# starts has none.
models: $(ENV_FILE)
	@set -eu; \
	models=$$($(COMPOSE) run --rm -T default-models); \
	echo "fetching:" $$models; \
	$(COMPOSE) run --rm models $$models

# One-off containers, removed when done. Starting the wiki never changes the database's structure.
setup: $(ENV_FILE)
	$(COMPOSE) run --rm accounts
	$(COMPOSE) run --rm migrate

admin: $(ENV_FILE)
	$(COMPOSE) run --rm admin

up: $(ENV_FILE)
	$(COMPOSE) up --detach --wait

down: $(ENV_FILE)
	$(COMPOSE) down --remove-orphans

logs: $(ENV_FILE)
	$(COMPOSE) logs --follow

# In this order, so that new code never meets an old database. make stops at the first step that fails: when the
# migration fails nothing is restarted and the containers that were running keep running, as the old version.
upgrade: $(ENV_FILE)
	$(COMPOSE) build
	$(COMPOSE) run --rm migrate
	$(COMPOSE) up --detach --wait

# The wiki as `make up` starts it, with the mail catcher of compose.demo.yaml. `make down` stops it too.
demo: COMPOSE_FILES += -f compose.demo.yaml
demo: $(ENV_FILE)
	$(COMPOSE) up --detach --wait

# The reverse proxy's internal authority is trusted by nobody until its root certificate is handed out. In an
# organisation that is the administrator's act; this is for showing the wiki on one's own machine.
trust: $(ENV_FILE)
	@$(COMPOSE) exec -T proxy cat /data/caddy/pki/authorities/local/root.crt > $(ROOT_CERTIFICATE) \
		|| { rm -f $(ROOT_CERTIFICATE); exit 1; }
	@echo "The reverse proxy's root certificate is in $(ROOT_CERTIFICATE): add it to the browser's trusted authorities."
	@printf '\033[1;31m%s\033[0m\n' "FOR DEMONSTRATION ONLY, NOT FOR PRODUCTION: WHOEVER HOLDS THIS AUTHORITY'S KEY CAN PASS FOR ANY SITE TO A BROWSER THAT TRUSTS IT."
