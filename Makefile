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
# Then: `make down` stops it and keeps its volumes, `make logs` follows its logs. `make up GPU=1` gives the local
# runtime the machine's NVIDIA GPUs (compose.gpu.yaml); without it the runtime works on the processor.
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
COMPOSE = docker compose --env-file $(ENV_FILE) $(COMPOSE_FILES)

.PHONY: help secrets models setup admin up down logs

help:
	@sed -n '3,12p' Makefile | sed 's/^# \{0,1\}//'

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
	$(COMPOSE) down

logs: $(ENV_FILE)
	$(COMPOSE) logs --follow
